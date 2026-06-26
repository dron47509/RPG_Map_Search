"""Services to ingest and index map images."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Tuple
import threading

import cv2
import numpy as np
from PIL import Image, ImageSequence
from sqlalchemy.orm import Session
from tqdm import tqdm

from app.config import settings
from app.db import SessionLocal
from app.embeddings import clip_service
from app.index import index_service
from app.models import Map
from app.services.captioner import captioner
from app.services.scanner import scan_files

MAX_SIDE = 1024
INDEX_BATCH_COMMIT = 20
_index_lock = threading.Lock()


def progress_iter(iterable: Iterable, desc: str):
    """Wrap iterable with tqdm progress bar for CLI visibility."""
    try:
        return tqdm(iterable, desc=desc, unit="file")
    except Exception:
        return iterable


def normalize_resize(img: Image.Image) -> Image.Image:
    """Normalize image mode and resize to a maximum side length."""
    image = img.convert("RGB")
    width, height = image.size
    max_dim = max(width, height)
    if max_dim > MAX_SIDE:
        scale = MAX_SIDE / float(max_dim)
        new_size = (int(width * scale), int(height * scale))
        image = image.resize(new_size, Image.LANCZOS)
    return image


def extract_gif_frames(path: Path, max_frames: int = 3) -> List[Image.Image]:
    """Extract up to max_frames from a GIF (first, middle, last)."""
    frames: List[Image.Image] = []
    with Image.open(path) as im:
        all_frames = [frame.copy() for frame in ImageSequence.Iterator(im)]
    if not all_frames:
        return frames

    indices = {0, len(all_frames) - 1}
    if len(all_frames) > 2:
        indices.add(len(all_frames) // 2)

    for idx in sorted(indices):
        frames.append(all_frames[idx].convert("RGB"))
        if len(frames) >= max_frames:
            break
    return frames


def extract_video_frames(path: Path, max_frames: int = 3) -> List[Image.Image]:
    """Extract up to max_frames frames from video (first, middle, last)."""
    frames: List[Image.Image] = []
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return frames
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            return frames

        indices = {0, max(total - 1, 0)}
        if total > 2:
            indices.add(total // 2)

        for idx in sorted(indices):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frames.append(Image.fromarray(rgb))
            if len(frames) >= max_frames:
                break
        return frames
    finally:
        cap.release()


def load_frames_for_embedding(full_path: Path) -> np.ndarray | None:
    """Load frames from image/gif/video and return averaged normalized embedding."""
    suffix = full_path.suffix.lower()
    frames: List[Image.Image] = []

    try:
        if suffix == ".gif":
            frames = extract_gif_frames(full_path)
        elif suffix in {".mp4", ".webm", ".mkv"}:
            frames = extract_video_frames(full_path)
        else:
            with Image.open(full_path) as img:
                frames = [img.copy()]
    except Exception as exc:  # pragma: no cover - runtime safeguard
        print(f"[ingest] Failed to load frames from {full_path}: {exc}")
        return None

    if not frames:
        return None

    vectors = []
    for frame in frames:
        normalized = normalize_resize(frame)
        vec = clip_service.encode_image(normalized)
        vectors.append(vec)

    if len(vectors) == 1:
        return vectors[0]

    stacked = np.stack(vectors).mean(axis=0)
    norm = np.linalg.norm(stacked) + 1e-10
    return (stacked / norm).astype("float32")


def index_single(db: Session, path: str, mtime: float, size: int) -> Tuple[int, np.ndarray]:
    """Index a single media file and update/create its DB entry."""
    rel_path = Path(path)
    full_path = settings.MAPS_ROOT / rel_path
    folder = rel_path.parts[0] if rel_path.parts else ""
    variant_name = rel_path.stem
    title_default = variant_name.replace("_", " ")

    record: Map | None = db.query(Map).filter(Map.path == str(rel_path)).first()
    if record is None:
        record = Map(
            path=str(rel_path),
            folder=folder,
            variant_name=variant_name,
            file_mtime=mtime,
            file_size=size,
            title=title_default,
            deleted=False,
        )
        db.add(record)
        db.flush()
    else:
        record.folder = folder
        record.variant_name = variant_name
        record.file_mtime = mtime
        record.file_size = size
        record.deleted = False
        if not record.title:
            record.title = title_default

    # Autogenerate caption if missing
    if record.caption is None or str(record.caption).strip() == "":
        caption_parts = []
        if folder:
            caption_parts.append(folder)
        if record.title:
            caption_parts.append(record.title)
        elif variant_name:
            caption_parts.append(variant_name)
        try:
            with Image.open(full_path) as img_caption:
                gen_caption = captioner.caption(img_caption.convert("RGB"))
            if gen_caption:
                caption_parts.append(gen_caption)
        except Exception as exc:  # pragma: no cover - runtime safeguard
            print(f"[ingest] Caption generation failed for {full_path}: {exc}")
        caption = " ".join(caption_parts).strip()
        record.caption = caption

    vector = load_frames_for_embedding(full_path)
    if vector is None:
        raise ValueError(f"No frames extracted for {full_path}")

    record.indexed_at = datetime.utcnow()
    db.flush()
    return record.id, vector


def rebuild_index(db: Session) -> None:
    """Rebuild FAISS index from current filesystem state."""
    fs_state = scan_files(settings.MAPS_ROOT)

    # Mark missing files as deleted.
    existing = {m.path: m for m in db.query(Map).all()}
    for path, record in existing.items():
        if path not in fs_state:
            record.deleted = True
            record.indexed_at = None

    # Cache existing vectors from current index to avoid re-encoding unchanged files.
    cached_vectors: dict[int, np.ndarray] = {}
    try:
        if index_service.index is not None and index_service.index.ntotal == len(
            index_service.ids
        ):
            for idx, map_id in enumerate(index_service.ids):
                try:
                    vec = index_service.index.reconstruct(idx)
                    cached_vectors[map_id] = np.asarray(vec, dtype="float32")
                except Exception:
                    continue
    except Exception:
        cached_vectors = {}

    files_items = list(fs_state.items())
    id_vector_pairs = []
    for idx, (path, (mtime, size)) in enumerate(
        progress_iter(files_items, desc="Indexing files")
    ):
        record = existing.get(path)
        unchanged = (
            record is not None
            and not record.deleted
            and record.file_mtime == mtime
            and record.file_size == size
            and record.indexed_at is not None
            and record.id in cached_vectors
        )
        if unchanged:
            id_vector_pairs.append((record.id, cached_vectors[record.id]))
            continue

        try:
            map_id, vector = index_single(db, path, mtime, size)
            id_vector_pairs.append((map_id, vector))
            if idx % INDEX_BATCH_COMMIT == 0:
                db.commit()
        except Exception as exc:  # pragma: no cover - runtime safeguard
            print(f"[ingest] Failed to index {path}: {exc}")
            continue

    db.commit()
    index_service.rebuild(id_vector_pairs)
    index_service.save()
    print(f"[ingest] Indexed {len(id_vector_pairs)} items")


def rebuild_index_async() -> bool:
    """Start index rebuild in a background thread; return False if already running."""
    if _index_lock.locked():
        return False

    def _worker():
        with _index_lock:
            with SessionLocal() as db:
                rebuild_index(db)

    threading.Thread(target=_worker, daemon=True).start()
    return True
