"""OpenAI answers via the official OpenAI SDK (streaming chat completions)."""
from __future__ import annotations

from collections.abc import AsyncIterator

from openai import AsyncOpenAI

from ..config import settings

_client: AsyncOpenAI | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI()
    return _client


async def stream(system: str, history: list[dict], user_prompt: str) -> AsyncIterator[str]:
    messages = [{"role": "system", "content": system}]
    messages += [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": user_prompt})
    resp = await _get_client().chat.completions.create(
        model=settings.openai_chat_model,
        messages=messages,
        stream=True,
    )
    async for chunk in resp:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content
