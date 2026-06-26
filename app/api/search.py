"""API endpoints for searching and rescanning maps."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import List

import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from PIL import Image
from pydantic import BaseModel

from app.config import settings
from app.db import get_db
from app.embeddings import clip_service
from app.index import index_service
from app.models import Map
from app.schemas import MapShort
from app.services import rebuild_index, rebuild_index_async

router = APIRouter(prefix="/api", tags=["search"])
THUMB_MAX_SIDE = 512
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
W_IMAGE = 0.6
W_TEXT = 0.4
DEFAULT_INITIAL_K = 50


class TagsUpdateRequest(BaseModel):
    ids: List[int]
    tag: str


class TagAction(BaseModel):
    tag: str


class AntiTagsUpdateRequest(BaseModel):
    ids: List[int]
    tag: str


def _tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^\w]+", text.lower()) if t}


def compute_text_score(query: str, record: Map) -> float:
    """Lightweight text similarity based on token overlap."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return 0.0
    parts = [
        record.caption or "",
        record.title or "",
        record.variant_name or "",
        record.path or "",
        record.tags or "",
        record.anti_tags or "",
    ]
    text = " ".join(p for p in parts if p)
    if not text:
        return 0.0
    t_tokens = _tokenize(text)
    if not t_tokens:
        return 0.0
    overlap = len(q_tokens & t_tokens) / len(q_tokens)

    anti_tokens = _tokenize(record.anti_tags or "")
    anti_overlap = len(q_tokens & anti_tokens) / len(q_tokens) if anti_tokens else 0.0

    substring_boost = 0.25 if query.lower() in text.lower() else 0.0
    score = overlap + substring_boost - anti_overlap
    return float(max(0.0, min(1.0, score)))


@router.get("/search", response_model=List[MapShort])
def search_maps(
    q: str = "",
    limit: int = 20,
    mode: str = "folder",
    db: Session = Depends(get_db),
):
    """Search maps by text prompt."""
    query = q.strip()
    if not query:
        return []

    mode_normalized = (mode or "folder").lower()
    use_folder_mode = mode_normalized in {"folder", "folders"}
    if mode_normalized not in {
        "folder",
        "folders",
        "image",
        "images",
        "file",
        "files",
        "map",
        "maps",
    }:
        raise HTTPException(status_code=400, detail="Invalid search mode")

    query_vec = clip_service.encode_text(query)
    # fetch all vectors to rank all folders, then chunk on frontend
    total_vectors = (
        index_service.index.ntotal
        if hasattr(index_service, "index") and index_service.index is not None
        else 0
    )
    initial_k = max(DEFAULT_INITIAL_K, limit * 3, len(index_service.ids), total_vectors)
    results = index_service.search(query_vec, top_k=initial_k)
    if not results:
        return []

    ids_ordered = [map_id for map_id, _ in results]
    db_records = (
        db.query(Map).filter(Map.id.in_(ids_ordered), Map.deleted.is_(False)).all()
    )
    record_map = {m.id: m for m in db_records}

    combined_by_id: dict[int, float] = {}
    # aggregate scores per top-level folder weighted by file size (bigger images contribute more)
    folder_scores: dict[str, float] = {}
    for map_id, raw_score in results:
        record = record_map.get(map_id)
        if not record:
            continue
        path_obj = Path(record.path)
        folder = path_obj.parts[0] if path_obj.parts else (record.folder or "")
        text_score = compute_text_score(query, record)
        combined_score = W_IMAGE * raw_score + W_TEXT * text_score
        combined_by_id[map_id] = combined_score
        weight = max(record.file_size, 1) / 1_000_000.0  # weight by size in MB
        folder_scores[folder] = folder_scores.get(folder, 0.0) + combined_score * weight

    ordered_items: List[MapShort] = []
    for map_id, combined_score in combined_by_id.items():
        record = record_map.get(map_id)
        if not record:
            continue
        data = MapShort.model_validate(record, from_attributes=True)
        data.folder = (
            Path(record.path).parts[0] if Path(record.path).parts else (record.folder or "")
        )
        data.score = combined_score
        ordered_items.append(data)

    if not use_folder_mode:
        ordered_items.sort(key=lambda item: item.score, reverse=True)
        return ordered_items[:limit]

    ordered_folders = sorted(
        folder_scores.items(), key=lambda kv: kv[1], reverse=True
    )

    # Load all maps once to include every item in chosen top-level folders.
    all_maps = db.query(Map).filter(Map.deleted.is_(False)).all()
    all_by_folder: dict[str, list[Map]] = {}
    for m in all_maps:
        top_folder = Path(m.path).parts[0] if Path(m.path).parts else (m.folder or "")
        all_by_folder.setdefault(top_folder, []).append(m)

    # Return top N folders, including every file inside these folders/subfolders.
    response: List[MapShort] = []
    for folder, agg_score in ordered_folders:
        items = all_by_folder.get(folder, [])
        # sort by size descending, then by path for stable ordering
        for record in sorted(
            items, key=lambda r: (-r.file_size, r.path)
        ):
            data = MapShort.model_validate(record, from_attributes=True)
            data.folder = folder  # enforce top-level folder for frontend grouping
            text_score = compute_text_score(query, record)
            combined_score = combined_by_id.get(
                record.id, W_IMAGE * 0.0 + W_TEXT * text_score
            )
            data.score = combined_score
            response.append(data)
    return response


@router.post("/rescan")
def rescan_index(db: Session = Depends(get_db)):
    """Trigger full rescan and index rebuild."""
    try:
        started = rebuild_index_async()
        if not started:
            return {"status": "busy"}
        return {"status": "started"}
    except Exception as exc:  # pragma: no cover - runtime path
        return {"status": "error", "detail": str(exc)}


@router.get("/maps/{map_id}/file")
def get_map_file(map_id: int, db: Session = Depends(get_db)):
    """Return the image file for a map by id."""
    record: Map | None = (
        db.query(Map).filter(Map.id == map_id, Map.deleted.is_(False)).first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Map not found")

    file_path = Path(settings.MAPS_ROOT) / record.path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File is missing on disk")

    return FileResponse(path=file_path)


@router.get("/maps/{map_id}/thumb")
def get_map_thumb(map_id: int, db: Session = Depends(get_db)):
    """Return a resized thumbnail for a map; falls back to original if not an image type."""
    record: Map | None = (
        db.query(Map).filter(Map.id == map_id, Map.deleted.is_(False)).first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Map not found")

    file_path = Path(settings.MAPS_ROOT) / record.path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File is missing on disk")

    if file_path.suffix.lower() not in IMAGE_EXTS:
        return FileResponse(path=file_path)

    try:
        with Image.open(file_path) as img:
            img = img.convert("RGB")
            w, h = img.size
            max_dim = max(w, h)
            if max_dim > THUMB_MAX_SIDE:
                scale = THUMB_MAX_SIDE / float(max_dim)
                new_size = (int(w * scale), int(h * scale))
                img = img.resize(new_size, Image.LANCZOS)

            buffer = BytesIO()
            img.save(buffer, format="JPEG", quality=85)
            buffer.seek(0)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Thumbnail error: {exc}")

    return StreamingResponse(buffer, media_type="image/jpeg")


@router.post("/maps/tags")
def add_tags(request: TagsUpdateRequest, db: Session = Depends(get_db)):
    """Append a tag to selected maps if not already present."""
    tag = request.tag.strip()
    if not tag:
        raise HTTPException(status_code=400, detail="Tag cannot be empty")
    if not request.ids:
        return {"updated": 0}

    records = (
        db.query(Map)
        .filter(Map.id.in_(request.ids), Map.deleted.is_(False))
        .all()
    )
    updated = 0
    for record in records:
        existing = record.tags.split(",") if record.tags else []
        normalized = [t.strip() for t in existing if t.strip()]
        if tag not in normalized:
            normalized.append(tag)
            record.tags = ", ".join(normalized)
            updated += 1
    db.commit()
    return {"updated": updated}


@router.post("/maps/antitags")
def add_antitags(request: AntiTagsUpdateRequest, db: Session = Depends(get_db)):
    """Append an anti-tag to selected maps if not already present."""
    tag = request.tag.strip()
    if not tag:
        raise HTTPException(status_code=400, detail="Tag cannot be empty")
    if not request.ids:
        return {"updated": 0}

    records = (
        db.query(Map)
        .filter(Map.id.in_(request.ids), Map.deleted.is_(False))
        .all()
    )
    updated = 0
    for record in records:
        existing = record.anti_tags.split(",") if record.anti_tags else []
        normalized = [t.strip() for t in existing if t.strip()]
        if tag not in normalized:
            normalized.append(tag)
            record.anti_tags = ", ".join(normalized)
            updated += 1
    db.commit()
    return {"updated": updated}


@router.post("/maps/{map_id}/tags/remove")
def remove_tag(map_id: int, request: TagAction, db: Session = Depends(get_db)):
    """Remove a tag from a single map."""
    tag = request.tag.strip()
    if not tag:
        raise HTTPException(status_code=400, detail="Tag cannot be empty")

    record: Map | None = (
        db.query(Map).filter(Map.id == map_id, Map.deleted.is_(False)).first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Map not found")

    existing = [t.strip() for t in (record.tags or "").split(",") if t.strip()]
    if tag in existing:
        existing = [t for t in existing if t != tag]
        record.tags = ", ".join(existing) if existing else None
        db.commit()
        return {"removed": True, "tags": record.tags or ""}
    return {"removed": False, "tags": record.tags or ""}


@router.post("/maps/{map_id}/antitags/remove")
def remove_antitag(map_id: int, request: TagAction, db: Session = Depends(get_db)):
    """Remove an anti-tag from a single map."""
    tag = request.tag.strip()
    if not tag:
        raise HTTPException(status_code=400, detail="Tag cannot be empty")

    record: Map | None = (
        db.query(Map).filter(Map.id == map_id, Map.deleted.is_(False)).first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Map not found")

    existing = [t.strip() for t in (record.anti_tags or "").split(",") if t.strip()]
    if tag in existing:
        existing = [t for t in existing if t != tag]
        record.anti_tags = ", ".join(existing) if existing else None
        db.commit()
        return {"removed": True, "tags": record.anti_tags or ""}
    return {"removed": False, "tags": record.anti_tags or ""}
