"""NovaDesk API: chat, knowledge library, sync, handoffs and insights."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections import Counter

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import db, handoff
from .config import settings
from .rag import indexer
from .rag.answer import chat_events, chat_once
from .rag.embeddings import get_embeddings
from .rag.loaders import UnsupportedFile
from .rag.retriever import retrieve
from .stores import get_store

log = logging.getLogger("novadesk")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

MAX_UPLOAD_BYTES = 15 * 1024 * 1024


async def _periodic_sync() -> None:
    while True:
        await asyncio.sleep(settings.sync_interval_seconds)
        try:
            summary = await asyncio.to_thread(indexer.sync_folder)
            if summary["added"] or summary["updated"] or summary["removed"]:
                log.info("folder sync: %s", summary)
        except Exception:
            log.exception("periodic sync failed")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    db.get_conn()
    await asyncio.to_thread(indexer.ensure_index_matches_embeddings)
    summary = await asyncio.to_thread(indexer.sync_folder)
    log.info("knowledge sync on start-up: %d added, %d updated, %d unchanged",
             len(summary["added"]), len(summary["updated"]), summary["unchanged"])
    task = asyncio.create_task(_periodic_sync()) if settings.sync_interval_seconds > 0 else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="NovaDesk RAG Assistant", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])


# --- models ---------------------------------------------------------------------

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    channel: str = Field(default="web", max_length=20)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)


class HandoffIn(BaseModel):
    name: str = Field(max_length=120)
    email: str = Field(max_length=200)
    note: str = Field(default="", max_length=2000)
    conversation_id: str | None = None
    message_id: str | None = None
    question: str | None = Field(default=None, max_length=2000)


class FeedbackIn(BaseModel):
    value: int = Field(ge=-1, le=1)


# --- system ---------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/config")
def config() -> dict:
    emb = get_embeddings()
    store = get_store()
    docs = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(chunk_count),0) AS chunks FROM documents "
                  "WHERE status='indexed'")
    return {
        "llm_provider": settings.effective_llm,
        "llm_model": settings.llm_model,
        "embeddings": emb.id,
        "semantic_embeddings": settings.effective_embeddings == "openai",
        "vector_store": store.name,
        "top_k": settings.top_k,
        "min_coverage": settings.min_coverage,
        "memory_turns": settings.memory_turns,
        "n8n_configured": bool(settings.n8n_webhook_base),
        "sync_interval_seconds": settings.sync_interval_seconds,
        "documents": docs["n"],
        "chunks": docs["chunks"],
    }


# --- chat -----------------------------------------------------------------------

def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


@app.post("/api/chat/stream")
async def chat_stream(body: ChatIn) -> StreamingResponse:
    async def gen():
        try:
            async for ev in chat_events(body.message, body.conversation_id, body.channel):
                yield _sse(ev)
        except Exception as exc:  # surface errors to the UI instead of a broken stream
            log.exception("chat failed")
            yield _sse({"type": "error", "message": f"Something went wrong: {type(exc).__name__}"})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/chat")
async def chat(body: ChatIn) -> dict:
    """Non-streaming chat. This is what the n8n chat webhook (or Slack/WhatsApp bots) call."""
    return await chat_once(body.message, body.conversation_id, body.channel or "api")


@app.get("/api/conversations")
def conversations() -> list[dict]:
    return db.rows(
        "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count "
        "FROM conversations c ORDER BY c.updated_at DESC LIMIT 100")


def _message_out(m: dict) -> dict:
    m = dict(m)
    m["sources"] = json.loads(m["sources"] or "[]")
    m["retrieval"] = json.loads(m.get("retrieval") or "[]")
    return m


@app.get("/api/conversations/{cid}")
def conversation(cid: str) -> dict:
    conv = db.one("SELECT * FROM conversations WHERE id = ?", (cid,))
    if not conv:
        raise HTTPException(404, "Conversation not found")
    msgs = db.rows("SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid", (cid,))
    handed = {h["message_id"] for h in db.rows("SELECT message_id FROM handoffs WHERE conversation_id = ?", (cid,))}
    out = []
    for m in msgs:
        mo = _message_out(m)
        mo["handoff_requested"] = m["id"] in handed
        out.append(mo)
    return {**conv, "messages": out}


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str) -> dict:
    if not db.one("SELECT id FROM conversations WHERE id = ?", (cid,)):
        raise HTTPException(404, "Conversation not found")
    db.execute("DELETE FROM conversations WHERE id = ?", (cid,))
    return {"deleted": cid}


@app.post("/api/messages/{mid}/feedback")
def feedback(mid: str, body: FeedbackIn) -> dict:
    m = db.one("SELECT id, role FROM messages WHERE id = ?", (mid,))
    if not m or m["role"] != "assistant":
        raise HTTPException(404, "Assistant message not found")
    db.execute("UPDATE messages SET feedback = ? WHERE id = ?", (body.value, mid))
    return {"id": mid, "feedback": body.value}


@app.post("/api/search")
async def search(body: SearchIn) -> dict:
    r = await asyncio.to_thread(retrieve, body.query, None, body.k)
    return {"query": r.query, "grounded": r.grounded, "confidence": r.confidence,
            "results": [{**h.as_source(i + 1), "bm25_score": round(h.bm25_score, 3),
                         "matched_terms": h.matched_terms} for i, h in enumerate(r.hits)]}


# --- knowledge library ----------------------------------------------------------

DOC_COLUMNS = ("id, filename, title, category, source, size_bytes, status, error, chunk_count, "
               "created_at, updated_at, indexed_at")


@app.get("/api/documents")
def documents() -> list[dict]:
    return db.rows(f"SELECT {DOC_COLUMNS} FROM documents ORDER BY category, title")


@app.get("/api/documents/{doc_id}")
def document(doc_id: str) -> dict:
    d = db.one(f"SELECT {DOC_COLUMNS} FROM documents WHERE id = ?", (doc_id,))
    if not d:
        raise HTTPException(404, "Document not found")
    d["chunks"] = db.rows("SELECT id, ord, section_num, section_title, page, content FROM chunks "
                          "WHERE document_id = ? ORDER BY ord", (doc_id,))
    return d


@app.post("/api/documents", status_code=201)
async def upload(file: UploadFile = File(...), category: str = Form("General")) -> dict:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 15 MB")
    if not data:
        raise HTTPException(400, "File is empty")
    try:
        doc = await asyncio.to_thread(indexer.add_upload, file.filename or "upload.txt", data,
                                      category.strip()[:40] or "General")
    except UnsupportedFile as exc:
        raise HTTPException(415, str(exc)) from exc
    return {k: doc[k] for k in DOC_COLUMNS.split(", ")}


@app.post("/api/documents/{doc_id}/reindex")
async def reindex(doc_id: str) -> dict:
    doc = await asyncio.to_thread(indexer.reindex, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return {k: doc[k] for k in DOC_COLUMNS.split(", ")}


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str) -> dict:
    d = db.one("SELECT source FROM documents WHERE id = ?", (doc_id,))
    if not d:
        raise HTTPException(404, "Document not found")
    if d["source"] == "folder":
        raise HTTPException(409, "This file comes from the synced knowledge folder. Remove it there and run a sync.")
    await asyncio.to_thread(indexer.delete_document, doc_id)
    return {"deleted": doc_id}


@app.post("/api/sync")
async def sync() -> dict:
    """Re-scan the knowledge folder (called by the n8n document-sync workflow or the UI)."""
    return await asyncio.to_thread(indexer.sync_folder)


# --- handoffs -------------------------------------------------------------------

@app.post("/api/handoffs", status_code=201)
async def create_handoff(body: HandoffIn) -> dict:
    try:
        return await handoff.create_handoff(**body.model_dump())
    except handoff.HandoffError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/handoffs")
def handoffs(status: str | None = None) -> list[dict]:
    return handoff.list_handoffs(status)


@app.post("/api/handoffs/{hid}/resolve")
def resolve_handoff(hid: str) -> dict:
    h = handoff.resolve(hid)
    if not h:
        raise HTTPException(404, "Handoff not found")
    return h


# --- insights -------------------------------------------------------------------

@app.get("/api/insights")
def insights() -> dict:
    answers = db.rows("SELECT m.kind, m.sources, m.feedback, m.provider FROM messages m WHERE m.role='assistant'")
    questions = [a for a in answers if a["kind"] in ("answer", "no_answer")]
    answered = sum(1 for a in questions if a["kind"] == "answer")
    cited: Counter = Counter()
    for a in questions:
        for s in json.loads(a["sources"] or "[]"):
            cited[(s["title"], s["section"], s.get("section_title", ""))] += 1
    gaps = db.rows(
        "SELECT u.content AS question, a.created_at, a.conversation_id, a.id AS message_id, "
        "EXISTS(SELECT 1 FROM handoffs h WHERE h.message_id = a.id) AS handed_off "
        "FROM messages a JOIN messages u ON u.conversation_id = a.conversation_id AND u.role = 'user' "
        "AND u.rowid = (SELECT MAX(rowid) FROM messages x WHERE x.conversation_id = a.conversation_id "
        "AND x.role='user' AND x.rowid < a.rowid) "
        "WHERE a.role='assistant' AND a.kind='no_answer' ORDER BY a.created_at DESC, a.rowid DESC LIMIT 20")
    hand = db.one("SELECT COUNT(*) AS total, SUM(status='open') AS open FROM handoffs")
    return {
        "questions": len(questions),
        "answered": answered,
        "unanswered": len(questions) - answered,
        "answer_rate": round(answered / len(questions), 3) if questions else None,
        "conversations": db.one("SELECT COUNT(*) AS n FROM conversations")["n"],
        "handoffs_total": hand["total"] or 0,
        "handoffs_open": hand["open"] or 0,
        "feedback_up": sum(1 for a in answers if a["feedback"] == 1),
        "feedback_down": sum(1 for a in answers if a["feedback"] == -1),
        "top_sources": [{"title": t, "section": s, "section_title": st, "count": n}
                        for (t, s, st), n in cited.most_common(6)],
        "knowledge_gaps": gaps,
    }


@app.post("/api/admin/reset-demo")
async def reset_demo() -> dict:
    """Clear conversations, handoffs and uploads, then re-sync the sample knowledge folder."""
    db.execute("DELETE FROM handoffs")
    db.execute("DELETE FROM conversations")
    await asyncio.to_thread(indexer.reset_all)
    return await asyncio.to_thread(indexer.sync_folder)


# --- frontend (production build) ------------------------------------------------

_dist = settings.frontend_dist.resolve()
if _dist.is_dir():
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        target = (_dist / full_path).resolve()
        if full_path and target.is_file() and target.is_relative_to(_dist):
            return FileResponse(target)
        return FileResponse(_dist / "index.html")
