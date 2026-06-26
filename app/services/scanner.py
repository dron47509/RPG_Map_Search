"""Utilities for scanning the maps folder and comparing with the database."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Tuple

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Map

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mkv"}


def scan_files(root: Path) -> Dict[str, Tuple[float, int]]:
    """Walk through the root directory and collect image files."""
    files: Dict[str, Tuple[float, int]] = {}
    for dirpath, _, filenames in os.walk(root):
        for filename in filenames:
            if Path(filename).suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            full_path = Path(dirpath) / filename
            rel_path = full_path.relative_to(root)
            stat = full_path.stat()
            files[str(rel_path)] = (stat.st_mtime, stat.st_size)
    return files


def diff_db_and_fs(db: Session):
    """Compare database entries with filesystem state."""
    fs_state = scan_files(settings.MAPS_ROOT)
    db_maps = {m.path: m for m in db.query(Map).all()}

    to_index = []
    to_reindex = []
    to_delete = []

    for path, (mtime, size) in fs_state.items():
        record = db_maps.get(path)
        if record is None:
            to_index.append((path, mtime, size))
        elif record.deleted or record.file_mtime != mtime or record.file_size != size:
            to_reindex.append((path, mtime, size))

    for path, record in db_maps.items():
        if path not in fs_state:
            to_delete.append(record.path)

    return to_index, to_reindex, to_delete
