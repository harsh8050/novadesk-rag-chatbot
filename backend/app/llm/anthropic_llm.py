"""Claude answers via the official Anthropic SDK (streaming)."""
from __future__ import annotations

from collections.abc import AsyncIterator

import anthropic

from ..config import settings

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic()
    return _client


async def stream(system: str, history: list[dict], user_prompt: str) -> AsyncIterator[str]:
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": user_prompt})
    async with _get_client().messages.stream(
        model=settings.anthropic_model,
        max_tokens=1024,
        system=system,
        messages=messages,
    ) as s:
        async for text in s.text_stream:
            yield text
