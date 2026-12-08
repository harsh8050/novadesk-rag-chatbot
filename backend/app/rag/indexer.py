"""Indexing pipeline: document -> sections -> chunks -> embeddings -> vector store.

Also handles folder sync (new / changed / removed files, detected by content hash),
so an n8n schedule or a file-watcher can keep the knowledge base current.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
from pathlib import Path

from .. import db
from ..config import settings
from ..stores import get_store
from .embeddings import get_embeddings
from .loaders import SUPPORTED_EXTENSIONS, UnsupportedFile, chunk_sections, load_sections, title_from_filename

log = logging.getLogger("novadesk.indexer")
_index_lock = threading.Lock()
_version = 0  # bumped on every index change; retriever caches key off it


def index_version() -> int:
    return _version


def _bump() -> None:
    global _version
    _version += 1


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def embed_text(title: str, section_title: str | None, content: str) -> str:
    """What gets embedded: document + section context, then the chunk itself."""
    head = f"{title} - {section_title}" if section_title else title
    return f"{head}\n{content}"


def _index_document(doc: dict) -> dict:
    """(Re)build chunks + vectors for one document row. Returns the updated row."""
    path = Path(doc["path"])
    store, emb = get_store(), get_embeddings()
    db.execute("UPDATE documents SET status='processing', error=NULL, updated_at=? WHERE id=?",
               (db.utcnow(), doc["id"]))
    try:
        declared_title, sections = load_sections(path)
        chunks = chunk_sections(sections, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            raise ValueError("No text could be extracted from this file (is it a scanned image?).")
        title = doc["title"] or declared_title or title_from_filename(doc["filename"])
        if declared_title and doc["source"] == "folder":
            title = declared_title

        store.ensure(emb.dim)
        store.delete_document(doc["id"])
        db.execute("DELETE FROM chunks WHERE document_id = ?", (doc["id"],))
        rows = [(db.new_id("chk"), doc["id"], c.ord, c.section_num, c.section_title, c.page, c.content)
                for c in chunks]
        db.executemany("INSERT INTO chunks(id, document_id, ord, section_num, section_title, page, content) "
                       "VALUES(?,?,?,?,?,?,?)", rows)
        vectors = emb.embed_documents([embed_text(title, c.section_title, c.content) for c in chunks])
        store.upsert(
            doc["id"], [r[0] for r in rows], vectors, [c.content for c in chunks],
            [{"document_id": doc["id"], "title": title, "category": doc["category"],
              "section_num": c.section_num, "section_title": c.section_title, "page": c.page} for c in chunks],
        )
        now = db.utcnow()
        db.execute("UPDATE documents SET title=?, status='indexed', chunk_count=?, indexed_at=?, updated_at=? "
                   "WHERE id=?", (title, len(chunks), now, now, doc["id"]))
    except Exception as exc:  # keep the row, show the error in the library
        log.exception("indexing failed for %s", doc["filename"])
        db.execute("UPDATE documents SET status='failed', error=?, chunk_count=0, updated_at=? WHERE id=?",
                   (str(exc)[:500], db.utcnow(), doc["id"]))
    finally:
        _bump()
    return db.one("SELECT * FROM documents WHERE id = ?", (doc["id"],))


def _catalog(folder: Path) -> dict[str, str]:
    f = folder / "catalog.json"
    if f.exists():
        try:
            return {k: str(v) for k, v in json.loads(f.read_text(encoding="utf-8")).items()}
        except (ValueError, AttributeError):
            log.warning("knowledge/catalog.json is not valid JSON; ignoring")
    return {}


def add_upload(filename: str, data: bytes, category: str) -> dict:
    safe = Path(filename).name
    if Path(safe).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFile(f"Unsupported file type. Upload PDF, Markdown or TXT files.")
    doc_id = db.new_id("doc")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.upload_dir / f"{doc_id}_{safe}"
    dest.write_bytes(data)
    now = db.utcnow()
    db.execute(
        "INSERT INTO documents(id, filename, title, category, source, path, content_hash, size_bytes, status, "
        "created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (doc_id, safe, title_from_filename(safe), category or "General", "upload", str(dest),
         hashlib.sha256(data).hexdigest(), len(data), "processing", now, now),
    )
    with _index_lock:
        return _index_document(db.one("SELECT * FROM documents WHERE id = ?", (doc_id,)))


def reindex(doc_id: str) -> dict | None:
    doc = db.one("SELECT * FROM documents WHERE id = ?", (doc_id,))
    if not doc:
        return None
    with _index_lock:
        return _index_document(doc)


def delete_document(doc_id: str) -> bool:
    doc = db.one("SELECT * FROM documents WHERE id = ?", (doc_id,))
    if not doc:
        return False
    with _index_lock:
        get_store().delete_document(doc_id)
        db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        if doc["source"] == "upload":
            Path(doc["path"]).unlink(missing_ok=True)
        _bump()
    return True


def sync_folder(folder: Path | None = None) -> dict:
    """Index new/changed files in the knowledge folder and drop removed ones."""
    folder = folder or settings.knowledge_dir
    summary = {"added": [], "updated": [], "removed": [], "unchanged": 0, "failed": []}
    if not folder.exists():
        return summary
    catalog = _catalog(folder)
    with _index_lock:
        seen: set[str] = set()
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS or path.name.startswith("."):
                continue
            key = str(path.resolve())
            seen.add(key)
            digest = file_hash(path)
            rel = path.relative_to(folder).as_posix()
            category = catalog.get(rel) or catalog.get(path.name) or (
                path.parent.name.title() if path.parent != folder else "General")
            existing = db.one("SELECT * FROM documents WHERE source='folder' AND path = ?", (key,))
            now = db.utcnow()
            if existing and existing["content_hash"] == digest and existing["status"] == "indexed":
                if existing["category"] != category:
                    db.execute("UPDATE documents SET category=? WHERE id=?", (category, existing["id"]))
                summary["unchanged"] += 1
                continue
            if existing:
                db.execute("UPDATE documents SET content_hash=?, size_bytes=?, category=?, updated_at=? WHERE id=?",
                           (digest, path.stat().st_size, category, now, existing["id"]))
                doc = db.one("SELECT * FROM documents WHERE id=?", (existing["id"],))
                bucket = "updated"
            else:
                doc_id = db.new_id("doc")
                db.execute(
                    "INSERT INTO documents(id, filename, title, category, source, path, content_hash, size_bytes, "
                    "status, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (doc_id, path.name, "", category, "folder", key, digest, path.stat().st_size,
                     "processing", now, now),
                )
                doc = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
                bucket = "added"
            result = _index_document(doc)
            (summary[bucket] if result["status"] == "indexed" else summary["failed"]).append(path.name)
        for doc in db.rows("SELECT id, filename, path FROM documents WHERE source='folder'"):
            if doc["path"] not in seen:
                get_store().delete_document(doc["id"])
                db.execute("DELETE FROM documents WHERE id = ?", (doc["id"],))
                summary["removed"].append(doc["filename"])
                _bump()
    return summary


def ensure_index_matches_embeddings() -> bool:
    """If the embedding model changed since the last run, re-embed everything. Returns True if it did."""
    emb = get_embeddings()
    key = f"{emb.id}|{get_store().name}"
    if db.get_meta("embedding_key") == key:
        return False
    docs = db.rows("SELECT * FROM documents")
    if docs:
        log.info("embedding model/store changed to %s - re-indexing %d documents", key, len(docs))
        get_store().ensure(emb.dim)
        get_store().clear()
        with _index_lock:
            for doc in docs:
                _index_document(doc)
    db.set_meta("embedding_key", key)
    return bool(docs)


def reset_all() -> None:
    """Remove every document and upload (used by the demo reset)."""
    with _index_lock:
        try:
            get_store().clear()
        except Exception:  # store may not exist yet
            pass
        db.execute("DELETE FROM documents")
        if settings.upload_dir.exists():
            shutil.rmtree(settings.upload_dir, ignore_errors=True)
        _bump()
