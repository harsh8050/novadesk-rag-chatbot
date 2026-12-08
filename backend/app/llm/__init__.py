"""LLM answer generators. Each yields text deltas for a grounded answer."""
from __future__ import annotations

from collections.abc import AsyncIterator

from ..config import settings

NO_ANSWER = "NO_ANSWER"

SYSTEM_PROMPT = """You are the NovaDesk knowledge assistant. You answer customer questions about NovaDesk, a help-desk software product.

Rules:
- Use ONLY the numbered sources provided with the question. Do not use outside knowledge.
- Cite every fact with its source number in square brackets, for example [1] or [2].
- If the sources do not contain the answer, reply with exactly NO_ANSWER and nothing else. Do not guess prices, dates, policies or features.
- Be concise: at most 120 words. Use short numbered steps for how-to answers.
- Earlier turns of the conversation are context for follow-up questions only; sources are the only evidence."""


def build_user_prompt(question: str, sources: list[dict]) -> str:
    blocks = []
    for s in sources:
        head = f"[{s['n']}] {s['title']} / {s['section']}"
        if s.get("section_title"):
            head += f" ({s['section_title']})"
        blocks.append(f"{head}\n{s['snippet']}")
    return "<sources>\n" + "\n\n".join(blocks) + "\n</sources>\n\nQuestion: " + question


def stream_answer(question: str, sources: list[dict], history: list[dict]) -> AsyncIterator[str]:
    provider = settings.effective_llm
    if provider == "anthropic":
        from .anthropic_llm import stream
    elif provider == "openai":
        from .openai_llm import stream
    else:  # pragma: no cover - extractive answers are produced in rag/answer.py
        raise RuntimeError("No LLM provider configured")
    return stream(SYSTEM_PROMPT, history, build_user_prompt(question, sources))
