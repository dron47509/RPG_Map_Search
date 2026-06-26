"""FAISS vector index wrapper."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import faiss
import numpy as np

from app.config import settings


class VectorIndex:
    """A thin wrapper around FAISS IndexFlatIP with id mapping."""

    def __init__(self, dim: int, index_path: Path) -> None:
        self.dim = dim
        self.index_path = Path(index_path)
        self.ids_path = self.index_path.with_suffix(".ids.npy")
        self.index: faiss.IndexFlatIP = faiss.IndexFlatIP(self.dim)
        self.ids: List[int] = []

    def load_or_create(self) -> None:
        """Load index from disk or initialize an empty one."""
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        if self.index_path.exists() and self.ids_path.exists():
            loaded_index = faiss.read_index(str(self.index_path))
            if loaded_index.d != self.dim:
                # Dimension mismatch, start fresh
                self.index = faiss.IndexFlatIP(self.dim)
                self.ids = []
                return
            self.index = loaded_index
            ids_arr = np.load(self.ids_path)
            self.ids = [int(x) for x in ids_arr.tolist()]
        else:
            self.index = faiss.IndexFlatIP(self.dim)
            self.ids = []

    def save(self) -> None:
        """Persist index and id mapping."""
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(self.index_path))
        np.save(self.ids_path, np.array(self.ids, dtype=np.int64))

    def rebuild(self, id_vector_pairs: List[Tuple[int, np.ndarray]]) -> None:
        """Recreate the index from scratch."""
        self.index = faiss.IndexFlatIP(self.dim)
        self.ids = []
        if not id_vector_pairs:
            return

        self.ids = [int(map_id) for map_id, _ in id_vector_pairs]
        vectors = np.vstack([np.asarray(vec, dtype="float32") for _, vec in id_vector_pairs])
        vectors = np.ascontiguousarray(vectors, dtype="float32")
        self.index.add(vectors)

    def search(self, query_vec: np.ndarray, top_k: int = 20) -> List[Tuple[int, float]]:
        """Search nearest neighbors and return pairs of (map_id, score)."""
        if self.index is None or self.index.ntotal == 0:
            return []

        query = np.asarray(query_vec, dtype="float32").reshape(1, -1)
        k = min(top_k, len(self.ids))
        scores, indices = self.index.search(query, k)

        results: List[Tuple[int, float]] = []
        for idx, score in zip(indices[0], scores[0]):
            if idx == -1 or idx >= len(self.ids):
                continue
            results.append((self.ids[idx], float(score)))
        return results


index_service = VectorIndex(dim=settings.CLIP_EMBED_DIM, index_path=settings.INDEX_PATH)
