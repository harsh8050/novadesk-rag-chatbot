"""Postgres + pgvector store (works with Supabase or the docker-compose `pgvector` service).

Table and index match supabase/migrations/001_novadesk_chunks.sql. The table is created
on start-up if missing, sized to the active embedding model.
"""
from __future__ import annotations

import json
import re

import numpy as np

TABLE = "novadesk_chunks"


def _literal(vec: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in np.asarray(vec, dtype=np.float32)) + "]"


class PgVectorStore:
    name = "pgvector"

    def __init__(self, dsn: str):
        import psycopg

        self._psycopg = psycopg
        self.dsn = dsn
        self.dim: int | None = None

    def _connect(self):
        return self._psycopg.connect(self.dsn, autocommit=True)

    def ensure(self, dim: int) -> None:
        with self._connect() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            row = conn.execute(
                "SELECT format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
                "JOIN pg_class c ON c.oid = a.attrelid WHERE c.relname = %s AND a.attname = 'embedding'",
                (TABLE,),
            ).fetchone()
            if row:
                m = re.search(r"vector\((\d+)\)", row[0] or "")
                if m and int(m.group(1)) != dim:
                    # Embedding model changed (e.g. local -> OpenAI): rebuild the table.
                    conn.execute(f"DROP TABLE {TABLE}")
                    row = None
            if not row:
                conn.execute(f"""
                    CREATE TABLE IF NOT EXISTS {TABLE} (
                        chunk_id    text PRIMARY KEY,
                        document_id text NOT NULL,
                        content     text NOT NULL,
                        metadata    jsonb NOT NULL DEFAULT '{{}}'::jsonb,
                        embedding   vector({dim}) NOT NULL,
                        created_at  timestamptz NOT NULL DEFAULT now()
                    )""")
                conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_document_idx ON {TABLE}(document_id)")
                if dim <= 2000:  # HNSW supports up to 2000 dimensions
                    conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_embedding_idx ON {TABLE} "
                                 "USING hnsw (embedding vector_cosine_ops)")
        self.dim = dim

    def upsert(self, document_id, chunk_ids, vectors, contents, metadata) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {TABLE}(chunk_id, document_id, content, metadata, embedding) "
                "VALUES (%s, %s, %s, %s::jsonb, %s::vector) "
                "ON CONFLICT (chunk_id) DO UPDATE SET content = EXCLUDED.content, "
                "metadata = EXCLUDED.metadata, embedding = EXCLUDED.embedding",
                [(cid, document_id, content, json.dumps(meta), _literal(vec))
                 for cid, vec, content, meta in zip(chunk_ids, vectors, contents, metadata)],
            )

    def delete_document(self, document_id: str) -> None:
        with self._connect() as conn:
            conn.execute(f"DELETE FROM {TABLE} WHERE document_id = %s", (document_id,))

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute(f"TRUNCATE {TABLE}")

    def search(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
        with self._connect() as conn:
            rs = conn.execute(
                f"SELECT chunk_id, 1 - (embedding <=> %s::vector) AS score FROM {TABLE} "
                "ORDER BY embedding <=> %s::vector LIMIT %s",
                (_literal(vector), _literal(vector), k),
            ).fetchall()
        return [(r[0], float(r[1])) for r in rs]

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0])
