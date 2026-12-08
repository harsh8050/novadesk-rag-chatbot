"""Vector stores: `local` (SQLite + NumPy) or `pgvector` (Postgres / Supabase)."""
from __future__ import annotations

from typing import Protocol

import numpy as np

from ..config import settings


class VectorStore(Protocol):
    name: str

    def ensure(self, dim: int) -> None: ...
    def upsert(self, document_id: str, chunk_ids: list[str], vectors: np.ndarray,
               contents: list[str], metadata: list[dict]) -> None: ...
    def delete_document(self, document_id: str) -> None: ...
    def clear(self) -> None: ...
    def search(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]: ...
    def count(self) -> int: ...


_store: VectorStore | None = None


def get_store() -> VectorStore:
    global _store
    if _store is None:
        if settings.vector_store == "pgvector":
            from .pgvector import PgVectorStore

            if not settings.database_url:
                raise RuntimeError("VECTOR_STORE=pgvector needs DATABASE_URL (Supabase or Postgres connection string).")
            from ..rag.embeddings import get_embeddings

            store = PgVectorStore(settings.database_url)
            store.ensure(get_embeddings().dim)  # create the table/index before first use
            _store = store
        else:
            from .local import LocalVectorStore

            _store = LocalVectorStore()
    return _store


def reset_store() -> None:
    global _store
    _store = None
