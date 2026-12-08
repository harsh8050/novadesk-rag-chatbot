"""Run NovaDesk against a throwaway Postgres + pgvector (via the `pgserver` package).

Used by test_pgvector.py in a subprocess so the store settings don't leak into other tests.
Usage: python pgvector_smoke.py <tmp_dir>
"""
import asyncio
import os
import sys
from pathlib import Path

import pgserver

tmp = Path(sys.argv[1])
root = Path(__file__).resolve().parents[2]
srv = pgserver.get_server(str(tmp / "pg"), cleanup_mode="stop")
os.environ.update({
    "VECTOR_STORE": "pgvector", "DATABASE_URL": srv.get_uri(), "DATABASE_PATH": str(tmp / "app.db"),
    "UPLOAD_DIR": str(tmp / "uploads"), "EMBEDDINGS_PROVIDER": "local", "LLM_PROVIDER": "extractive",
    "KNOWLEDGE_DIR": str(root / "knowledge"),
})
sys.path.insert(0, str(root / "backend"))

import psycopg  # noqa: E402

from app.rag.answer import chat_once  # noqa: E402
from app.rag.indexer import ensure_index_matches_embeddings, sync_folder  # noqa: E402
from app.stores import get_store  # noqa: E402

# Start from the Supabase migration (1536 dims) to prove the app resizes the table for its embeddings.
with psycopg.connect(srv.get_uri(), autocommit=True) as c:
    c.execute((root / "supabase/migrations/001_novadesk_chunks.sql").read_text())

ensure_index_matches_embeddings()
summary = sync_folder()
assert not summary["failed"], summary
assert get_store().name == "pgvector" and get_store().count() > 20

r = asyncio.run(chat_once("How do I upgrade my subscription?"))
assert r["kind"] == "answer" and r["sources"][0]["section"] == "Section 3", r
r = asyncio.run(chat_once("Can I get a custom SLA?"))
assert r["kind"] == "no_answer", r

with psycopg.connect(srv.get_uri()) as c:
    rows = c.execute("SELECT * FROM match_novadesk_chunks((SELECT embedding FROM novadesk_chunks LIMIT 1), 3)").fetchall()
    assert len(rows) == 3
print("PGVECTOR_OK")
