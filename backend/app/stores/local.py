"""Local vector store: embeddings saved as float32 blobs in SQLite, searched with NumPy."""
from __future__ import annotations

import threading

import numpy as np

from .. import db


class LocalVectorStore:
    name = "local"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids: list[str] | None = None
        self._matrix: np.ndarray | None = None

    def _invalidate(self) -> None:
        with self._lock:
            self._ids, self._matrix = None, None

    def _load(self) -> tuple[list[str], np.ndarray | None]:
        with self._lock:
            if self._ids is None:
                rs = db.rows("SELECT chunk_id, embedding FROM local_vectors")
                self._ids = [r["chunk_id"] for r in rs]
                self._matrix = (np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rs])
                                if rs else None)
            return self._ids, self._matrix

    def ensure(self, dim: int) -> None:  # nothing to create; table lives in the app schema
        return None

    def upsert(self, document_id, chunk_ids, vectors, contents, metadata) -> None:
        db.executemany(
            "INSERT INTO local_vectors(chunk_id, embedding) VALUES(?, ?) "
            "ON CONFLICT(chunk_id) DO UPDATE SET embedding = excluded.embedding",
            [(cid, np.asarray(v, dtype=np.float32).tobytes()) for cid, v in zip(chunk_ids, vectors)],
        )
        self._invalidate()

    def delete_document(self, document_id: str) -> None:
        db.execute("DELETE FROM local_vectors WHERE chunk_id IN (SELECT id FROM chunks WHERE document_id = ?)",
                   (document_id,))
        self._invalidate()

    def clear(self) -> None:
        db.execute("DELETE FROM local_vectors")
        self._invalidate()

    def search(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
        ids, matrix = self._load()
        if matrix is None or not ids:
            return []
        if matrix.shape[1] != vector.shape[0]:
            return []  # index built with another embedding model; a re-index is pending
        scores = matrix @ vector.astype(np.float32)
        top = np.argsort(-scores)[:k]
        return [(ids[i], float(scores[i])) for i in top]

    def count(self) -> int:
        r = db.one("SELECT COUNT(*) AS n FROM local_vectors")
        return int(r["n"]) if r else 0
