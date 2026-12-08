"""SQLite storage for documents, chunks, conversations and support handoffs.

Chunk text always lives here (it is the source of truth). Vectors live in the
configured vector store: the local store keeps them in this database too, the
pgvector store keeps them in Postgres / Supabase.
"""
from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id           TEXT PRIMARY KEY,
    filename     TEXT NOT NULL,
    title        TEXT NOT NULL,
    category     TEXT NOT NULL DEFAULT 'General',
    source       TEXT NOT NULL,              -- folder | upload
    path         TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    size_bytes   INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL,              -- processing | indexed | failed
    error        TEXT,
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    indexed_at   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_folder_path ON documents(path) WHERE source = 'folder';

CREATE TABLE IF NOT EXISTS chunks (
    id            TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord           INTEGER NOT NULL,
    section_num   TEXT,
    section_title TEXT,
    page          INTEGER,
    content       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_chunks_document ON chunks(document_id);

CREATE TABLE IF NOT EXISTS local_vectors (
    chunk_id  TEXT PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
    embedding BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS index_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    channel    TEXT NOT NULL DEFAULT 'web',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,           -- user | assistant
    content         TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'answer',  -- answer | no_answer | smalltalk | question
    sources         TEXT NOT NULL DEFAULT '[]',
    retrieval       TEXT NOT NULL DEFAULT '[]',   -- every chunk retrieved, for auditing
    confidence      REAL,
    provider        TEXT,
    feedback        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS handoffs (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    message_id      TEXT,
    question        TEXT NOT NULL,
    name            TEXT NOT NULL,
    email           TEXT NOT NULL,
    note            TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'open', -- open | resolved
    delivery        TEXT NOT NULL DEFAULT '',     -- sent | dry_run | failed
    delivery_detail TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    resolved_at     TEXT
);
"""

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        with _lock:
            if _conn is None:
                settings.database_path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(settings.database_path, check_same_thread=False, isolation_level=None)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.executescript(SCHEMA)
                _migrate(conn)
                _conn = conn
    return _conn


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    if "retrieval" not in cols:  # databases created before retrieval logging
        conn.execute("ALTER TABLE messages ADD COLUMN retrieval TEXT NOT NULL DEFAULT '[]'")


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def execute(sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
    with _lock:
        return get_conn().execute(sql, params)


def executemany(sql: str, seq: list[tuple]) -> None:
    with _lock:
        conn = get_conn()
        conn.execute("BEGIN")
        try:
            conn.executemany(sql, seq)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise


def rows(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    with _lock:
        return [dict(r) for r in get_conn().execute(sql, params).fetchall()]


def one(sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
    with _lock:
        r = get_conn().execute(sql, params).fetchone()
    return dict(r) if r else None


def get_meta(key: str) -> str | None:
    r = one("SELECT value FROM index_meta WHERE key = ?", (key,))
    return r["value"] if r else None


def set_meta(key: str, value: str) -> None:
    execute("INSERT INTO index_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
