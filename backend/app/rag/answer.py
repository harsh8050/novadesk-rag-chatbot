"""Chat orchestration: memory -> retrieval -> grounded answer (or escalation) -> persistence.

`chat_events()` is an async generator of events so the same code powers the
streaming web chat (SSE) and the plain JSON endpoint that n8n calls.
"""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator

from .. import db
from ..config import settings
from ..llm import NO_ANSWER, stream_answer
from .retriever import Hit, idf, retrieve
from .text import STOPWORDS, is_follow_up, sentences, terms, words

NO_ANSWER_TEXT = ("I could not find this in the available documentation. "
                  "I can pass your question to our support team so a person can follow up.")

_GREETINGS = {"hi", "hello", "hey", "hiya", "morning", "afternoon", "evening"}
_THANKS = {"thanks", "thank", "thx", "cheers", "great", "perfect", "awesome", "ok", "okay", "cool"}
_PRICE_WORDS = {"price", "pricing", "cost", "costs", "much", "fee", "charge", "expensive", "cheap"}
_CITATION = re.compile(r"\[(\d+)\]")


def _smalltalk(question: str) -> str | None:
    ws = words(question)
    if not ws or len(ws) > 6:
        return None
    if [w for w in ws if w not in STOPWORDS and w not in _GREETINGS | _THANKS]:
        return None  # has real content, so treat it as a question
    if set(ws) & _GREETINGS:
        return ("Hi! I'm the NovaDesk assistant. Ask me anything about setup, billing, "
                "security or troubleshooting and I'll answer from our documentation.")
    if set(ws) & _THANKS:
        return "You're welcome! Anything else I can help you with?"
    return None


# --- conversation helpers ------------------------------------------------------

def ensure_conversation(conversation_id: str | None, first_message: str, channel: str = "web") -> str:
    if conversation_id and db.one("SELECT id FROM conversations WHERE id = ?", (conversation_id,)):
        return conversation_id
    cid = conversation_id if conversation_id and re.fullmatch(r"[A-Za-z0-9_\-]{6,64}", conversation_id) \
        else db.new_id("conv")
    title = first_message.strip().replace("\n", " ")
    title = title if len(title) <= 60 else title[:57] + "..."
    now = db.utcnow()
    db.execute("INSERT INTO conversations(id, title, channel, created_at, updated_at) VALUES(?,?,?,?,?)",
               (cid, title, channel, now, now))
    return cid


def history_for(conversation_id: str) -> list[dict]:
    """Last N turns as alternating user/assistant messages (oldest first)."""
    msgs = db.rows("SELECT role, content FROM messages WHERE conversation_id = ? "
                   "ORDER BY created_at DESC, rowid DESC LIMIT ?", (conversation_id, settings.memory_turns))
    msgs.reverse()
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def _save_message(conversation_id: str, role: str, content: str, kind: str,
                  sources: list[dict] | None = None, confidence: float | None = None,
                  provider: str | None = None, retrieval: list[dict] | None = None) -> str:
    mid = db.new_id("msg")
    now = db.utcnow()
    db.execute("INSERT INTO messages(id, conversation_id, role, content, kind, sources, retrieval, confidence, "
               "provider, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (mid, conversation_id, role, content, kind, json.dumps(sources or []), json.dumps(retrieval or []),
                confidence, provider, now))
    db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
    return mid


# --- extractive (no-key) answers ----------------------------------------------

def extractive_answer(question: str, hits: list[Hit], context_question: str | None = None) -> tuple[str, list[Hit]]:
    """Pick the most relevant sentences from the best sources, quoted as-is."""
    q_terms = set(terms(question)) or set(terms(context_question or ""))
    if context_question:
        q_terms |= {t for t in terms(context_question)}
    total = sum(idf(t) for t in q_terms) or 1.0
    q_words = set(words(question))
    wants_price = bool(q_words & _PRICE_WORDS)
    wants_duration = "long" in q_words or "days" in q_words

    usable = [h for h in hits[:3] if h.coverage >= settings.min_coverage * 0.8] or hits[:1]
    candidates: list[tuple[float, int, int, str, Hit]] = []
    for rank, h in enumerate(usable):
        context_terms = set(terms(f"{h.title} {h.section_title or ''}"))
        for i, s in enumerate(sentences(h.content)):
            st = set(terms(s))
            own = sum(idf(t) for t in q_terms if t in st) / total
            ctx = sum(idf(t) for t in q_terms if t in context_terms and t not in st) / total
            score = own + 0.35 * ctx + 0.3 * h.coverage - 0.06 * rank - 0.01 * i
            if wants_price and "$" in s:
                score += 0.35
            if wants_duration and re.search(r"\b\d+\s*(day|days|hour|hours|month|months)\b", s):
                score += 0.25
            candidates.append((score, rank, i, s, h))
    if not candidates:
        return NO_ANSWER_TEXT, []
    candidates.sort(key=lambda c: -c[0])
    best = candidates[0]
    chosen = [best]
    # Add the next sentence from the same chunk when it continues the answer.
    same_chunk = sorted((c for c in candidates if c[4] is best[4]), key=lambda c: c[2])
    following = [c for c in same_chunk if c[2] == best[2] + 1]
    if following and (following[0][0] >= best[0] * 0.45 or len(best[3]) < 90):
        chosen.append(following[0])
    chosen.sort(key=lambda c: c[2])
    text = " ".join(c[3] for c in chosen)
    return text, [best[4]]


# --- main entry point -----------------------------------------------------------

async def chat_events(question: str, conversation_id: str | None = None,
                      channel: str = "web") -> AsyncIterator[dict]:
    question = question.strip()
    cid = ensure_conversation(conversation_id, question, channel)
    history = history_for(cid)
    user_mid = _save_message(cid, "user", question, "question")
    yield {"type": "meta", "conversation_id": cid, "user_message_id": user_mid,
           "provider": settings.effective_llm}

    small = _smalltalk(question)
    if small:
        async for ev in _emit_text(small, simulate=False):
            yield ev
        mid = _save_message(cid, "assistant", small, "smalltalk", provider="rules")
        yield {"type": "done", "message_id": mid, "kind": "smalltalk", "content": small, "sources": [],
               "confidence": None, "handoff_offered": False}
        return

    prev_q = next((m["content"] for m in reversed(history) if m["role"] == "user"), None)
    context_q = prev_q if prev_q and is_follow_up(question) else None
    retrieval = await asyncio.to_thread(retrieve, question, context_q)
    candidates = [h.as_source(i + 1) for i, h in enumerate(retrieval.hits)]
    yield {"type": "retrieval", "query": retrieval.query, "grounded": retrieval.grounded,
           "confidence": retrieval.confidence, "candidates": candidates}

    if not retrieval.grounded:
        async for ev in _finish_no_answer(cid, candidates):
            yield ev
        return

    provider = settings.effective_llm
    if provider == "extractive":
        text, used = await asyncio.to_thread(extractive_answer, question, retrieval.hits, context_q)
        sources = [h.as_source(i + 1) for i, h in enumerate(used)]
        yield {"type": "sources", "sources": sources}
        async for ev in _emit_text(text, simulate=True):
            yield ev
        mid = _save_message(cid, "assistant", text, "answer", sources, retrieval.confidence, "extractive", candidates)
        yield {"type": "done", "message_id": mid, "kind": "answer", "content": text, "sources": sources,
               "confidence": retrieval.confidence, "handoff_offered": False}
        return

    buffer, released = "", False
    try:
        async for delta in stream_answer(question, candidates, history):
            buffer += delta
            if not released:
                probe = buffer.lstrip()
                if NO_ANSWER.startswith(probe[: len(NO_ANSWER)]) and len(probe) < len(NO_ANSWER) + 2:
                    continue  # might still be the NO_ANSWER sentinel
                released = True
                yield {"type": "token", "text": buffer}
            else:
                yield {"type": "token", "text": delta}
    except Exception as exc:  # provider/network error: degrade to an extractive answer
        text, used = await asyncio.to_thread(extractive_answer, question, retrieval.hits, context_q)
        sources = [h.as_source(i + 1) for i, h in enumerate(used)]
        yield {"type": "notice", "text": f"LLM unavailable ({type(exc).__name__}); showing a quoted answer."}
        yield {"type": "sources", "sources": sources}
        async for ev in _emit_text(text, simulate=False):
            yield ev
        mid = _save_message(cid, "assistant", text, "answer", sources, retrieval.confidence, "extractive", candidates)
        yield {"type": "done", "message_id": mid, "kind": "answer", "content": text, "sources": sources,
               "confidence": retrieval.confidence, "handoff_offered": False}
        return

    answer = buffer.strip()
    if not answer or answer.startswith(NO_ANSWER):
        async for ev in _finish_no_answer(cid, candidates):
            yield ev
        return
    cited = sorted({int(n) for n in _CITATION.findall(answer)})
    sources = [s for s in candidates if s["n"] in cited] or candidates[:1]
    yield {"type": "sources", "sources": sources}
    mid = _save_message(cid, "assistant", answer, "answer", sources, retrieval.confidence, provider, candidates)
    yield {"type": "done", "message_id": mid, "kind": "answer", "content": answer, "sources": sources,
           "confidence": retrieval.confidence, "handoff_offered": False}


async def _finish_no_answer(cid: str, candidates: list[dict] | None = None) -> AsyncIterator[dict]:
    async for ev in _emit_text(NO_ANSWER_TEXT, simulate=False):
        yield ev
    mid = _save_message(cid, "assistant", NO_ANSWER_TEXT, "no_answer", [], None, settings.effective_llm, candidates)
    yield {"type": "done", "message_id": mid, "kind": "no_answer", "content": NO_ANSWER_TEXT, "sources": [],
           "confidence": None, "handoff_offered": True}


async def _emit_text(text: str, simulate: bool) -> AsyncIterator[dict]:
    """Emit text as token events; `simulate` paces it like a streamed LLM reply."""
    if not simulate:
        yield {"type": "token", "text": text}
        return
    parts = re.findall(r"\S+\s*", text)
    for i in range(0, len(parts), 3):
        yield {"type": "token", "text": "".join(parts[i:i + 3])}
        await asyncio.sleep(0.03)


async def chat_once(question: str, conversation_id: str | None = None, channel: str = "api") -> dict:
    """Non-streaming wrapper (used by the n8n chat webhook and tests)."""
    result: dict = {}
    async for ev in chat_events(question, conversation_id, channel):
        if ev["type"] == "meta":
            result["conversation_id"] = ev["conversation_id"]
        elif ev["type"] == "done":
            result.update({k: ev[k] for k in ("message_id", "kind", "content", "sources", "confidence",
                                               "handoff_offered")})
    result["answer"] = result.pop("content", "")
    return result
