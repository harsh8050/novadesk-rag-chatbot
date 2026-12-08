"""Embedding providers.

* `openai`  - OpenAI embeddings (text-embedding-3-small by default), used when OPENAI_API_KEY is set.
* `local`   - a dependency-free hashed bag-of-words embedding (stemmed unigrams + bigrams).
              It needs no model download and no key, so the project runs anywhere. It is
              lexical, not semantic: retrieval quality improves with OpenAI embeddings.
"""
from __future__ import annotations

import hashlib
import math
from typing import Protocol

import numpy as np

from ..config import settings
from .text import terms


class Embeddings(Protocol):
    id: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


class LocalHashEmbeddings:
    def __init__(self, dim: int = 1024):
        self.dim = dim
        self.id = f"local-hash-v1-{dim}"

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "little")
        return h % self.dim, (1.0 if (h >> 63) & 1 else -1.0)

    def _embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        toks = terms(text)
        counts: dict[str, float] = {}
        for t in toks:
            counts[t] = counts.get(t, 0.0) + 1.0
        for a, b in zip(toks, toks[1:]):
            key = f"{a}_{b}"
            counts[key] = counts.get(key, 0.0) + 0.5
        for feat, c in counts.items():
            i, sign = self._bucket(feat)
            vec[i] += sign * (1.0 + math.log(c)) if c >= 1 else sign * c
        n = float(np.linalg.norm(vec))
        return vec / n if n else vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._embed(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed(text)


class OpenAIEmbeddings:
    def __init__(self, model: str):
        from openai import OpenAI

        self.client = OpenAI()
        self.model = model
        self.dim = 3072 if model.endswith("-large") else 1536
        self.id = f"openai-{model}"

    def _call(self, texts: list[str]) -> np.ndarray:
        out: list[list[float]] = []
        for i in range(0, len(texts), 96):
            resp = self.client.embeddings.create(model=self.model, input=texts[i:i + 96])
            out.extend(d.embedding for d in resp.data)
        arr = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return arr / norms

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return self._call(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._call([text])[0]


_instance: Embeddings | None = None


def get_embeddings() -> Embeddings:
    global _instance
    if _instance is None:
        if settings.effective_embeddings == "openai":
            _instance = OpenAIEmbeddings(settings.openai_embedding_model)
        else:
            _instance = LocalHashEmbeddings()
    return _instance


def is_semantic(emb: Embeddings) -> bool:
    return not isinstance(emb, LocalHashEmbeddings)
