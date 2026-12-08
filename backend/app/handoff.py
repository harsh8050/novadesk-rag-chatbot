"""Human escalation: when the assistant cannot answer, customers can hand off to a person.

The handoff is stored, then sent to n8n (which posts to Slack and emails the
support inbox). Without N8N_WEBHOOK_BASE it is recorded as a dry run.
"""
from __future__ import annotations

import re

import httpx

from . import db
from .config import settings

WEBHOOK_PATH = "novadesk-support-handoff"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class HandoffError(ValueError):
    pass


def _transcript(conversation_id: str | None, limit: int = 10) -> list[dict]:
    if not conversation_id:
        return []
    msgs = db.rows("SELECT role, content, created_at FROM messages WHERE conversation_id = ? "
                   "ORDER BY created_at DESC, rowid DESC LIMIT ?", (conversation_id, limit))
    return list(reversed(msgs))


async def _deliver(payload: dict) -> tuple[str, str]:
    if not settings.n8n_webhook_base:
        return "dry_run", "N8N_WEBHOOK_BASE not set - handoff recorded only."
    url = f"{settings.n8n_webhook_base}/{WEBHOOK_PATH}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json=payload, headers={"X-NovaDesk-Secret": settings.n8n_webhook_secret})
        if r.status_code >= 400:
            return "failed", f"n8n returned HTTP {r.status_code}"
        return "sent", f"Delivered to n8n ({r.status_code})"
    except httpx.HTTPError as exc:
        return "failed", f"Could not reach n8n: {type(exc).__name__}"


async def create_handoff(*, name: str, email: str, note: str = "", conversation_id: str | None = None,
                         message_id: str | None = None, question: str | None = None) -> dict:
    name, email, note = name.strip(), email.strip(), (note or "").strip()
    if not name:
        raise HandoffError("Please enter your name.")
    if not _EMAIL.match(email):
        raise HandoffError("Please enter a valid email address.")
    if conversation_id and not db.one("SELECT id FROM conversations WHERE id = ?", (conversation_id,)):
        raise HandoffError("Conversation not found.")
    if not question and conversation_id:
        # The question the assistant could not answer: the user message before `message_id`.
        q = None
        if message_id:
            q = db.one("SELECT m.content FROM messages m WHERE m.conversation_id = ? AND m.role = 'user' AND "
                       "m.rowid < (SELECT rowid FROM messages WHERE id = ?) ORDER BY m.rowid DESC LIMIT 1",
                       (conversation_id, message_id))
        q = q or db.one("SELECT content FROM messages WHERE conversation_id = ? AND role = 'user' "
                        "ORDER BY rowid DESC LIMIT 1", (conversation_id,))
        question = q["content"] if q else None
    if not question:
        raise HandoffError("Tell us what you need help with.")
    if message_id and db.one("SELECT id FROM handoffs WHERE message_id = ? AND status = 'open'", (message_id,)):
        raise HandoffError("This question has already been sent to the support team.")

    hid = db.new_id("hof")
    now = db.utcnow()
    db.execute("INSERT INTO handoffs(id, conversation_id, message_id, question, name, email, note, created_at) "
               "VALUES(?,?,?,?,?,?,?,?)", (hid, conversation_id, message_id, question, name, email, note, now))
    payload = {
        "event": "support_handoff",
        "handoff_id": hid,
        "question": question,
        "customer": {"name": name, "email": email},
        "note": note,
        "conversation_id": conversation_id,
        "transcript": _transcript(conversation_id),
        "created_at": now,
    }
    delivery, detail = await _deliver(payload)
    db.execute("UPDATE handoffs SET delivery = ?, delivery_detail = ? WHERE id = ?", (delivery, detail, hid))
    return get_handoff(hid)


def get_handoff(hid: str) -> dict | None:
    h = db.one("SELECT * FROM handoffs WHERE id = ?", (hid,))
    if h:
        h["transcript"] = _transcript(h["conversation_id"])
    return h


def list_handoffs(status: str | None = None) -> list[dict]:
    if status:
        return db.rows("SELECT * FROM handoffs WHERE status = ? ORDER BY created_at DESC", (status,))
    return db.rows("SELECT * FROM handoffs ORDER BY (status = 'open') DESC, created_at DESC")


def resolve(hid: str) -> dict | None:
    h = db.one("SELECT * FROM handoffs WHERE id = ?", (hid,))
    if not h:
        return None
    if h["status"] != "resolved":
        db.execute("UPDATE handoffs SET status = 'resolved', resolved_at = ? WHERE id = ?", (db.utcnow(), hid))
    return get_handoff(hid)
