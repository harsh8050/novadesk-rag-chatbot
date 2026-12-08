"""Hybrid retrieval (vector + BM25, fused with reciprocal rank fusion) and the grounding check.

The grounding check decides whether the knowledge base actually covers the question.
If it does not, the assistant says so and offers a human handoff instead of guessing.
"""
from __future__ import annotations

import math
import threading
from collections import Counter
from dataclasses import dataclass, field

from .. import db
from ..config import settings
from ..stores import get_store
from .embeddings import get_embeddings, is_semantic
from .indexer import index_version
from .text import terms

RRF_K = 60


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    title: str
    category: str
    section_num: str | None
    section_title: str | None
    page: int | None
    content: str
    vector_score: float = 0.0
    bm25_score: float = 0.0
    fused: float = 0.0
    coverage: float = 0.0
    matched_terms: list[str] = field(default_factory=list)

    @property
    def section_label(self) -> str:
        if self.section_num and self.section_title:
            return f"Section {self.section_num}"
        return "Overview"

    def as_source(self, n: int) -> dict:
        return {
            "n": n,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "title": self.title,
            "category": self.category,
            "section": self.section_label,
            "section_title": self.section_title or "",
            "page": self.page,
            "snippet": self.content,
            "score": round(self.coverage, 3),
            "vector_score": round(self.vector_score, 3),
        }


@dataclass
class Retrieval:
    query: str
    hits: list[Hit]
    grounded: bool
    confidence: float


class _Corpus:
    """In-memory BM25 over all chunks, rebuilt when the index version changes."""

    def __init__(self) -> None:
        self.version = -1
        self.lock = threading.Lock()
        self.meta: dict[str, dict] = {}
        self.tf: dict[str, Counter] = {}
        self.term_sets: dict[str, set[str]] = {}
        self.df: Counter = Counter()
        self.lengths: dict[str, int] = {}
        self.avgdl = 1.0

    def refresh(self) -> None:
        v = index_version()
        if v == self.version:
            return
        with self.lock:
            if v == self.version:
                return
            rs = db.rows(
                "SELECT c.id, c.document_id, c.section_num, c.section_title, c.page, c.content, "
                "d.title, d.category FROM chunks c JOIN documents d ON d.id = c.document_id "
                "WHERE d.status = 'indexed'")
            self.meta = {r["id"]: r for r in rs}
            self.tf, self.term_sets, self.lengths, self.df = {}, {}, {}, Counter()
            for r in rs:
                toks = terms(f"{r['title']} {r['section_title'] or ''} {r['content']}")
                c = Counter(toks)
                self.tf[r["id"]] = c
                self.term_sets[r["id"]] = set(c)
                self.lengths[r["id"]] = len(toks)
                self.df.update(c.keys())
            self.avgdl = (sum(self.lengths.values()) / len(self.lengths)) if self.lengths else 1.0
            self.version = v

    @property
    def n(self) -> int:
        return len(self.meta)

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log((self.n - df + 0.5) / (df + 0.5) + 1.0)

    def bm25(self, q_terms: list[str], k: int, k1: float = 1.4, b: float = 0.75) -> list[tuple[str, float]]:
        scores: dict[str, float] = {}
        uniq = set(q_terms)
        for cid, tf in self.tf.items():
            s = 0.0
            dl = self.lengths[cid]
            for t in uniq:
                f = tf.get(t)
                if f:
                    s += self.idf(t) * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / self.avgdl))
            if s > 0:
                scores[cid] = s
        return sorted(scores.items(), key=lambda kv: -kv[1])[:k]

    def coverage(self, q_terms: list[str], cid: str) -> tuple[float, list[str]]:
        """IDF-weighted share of the question's terms that appear in the chunk (0..1)."""
        uniq = set(q_terms)
        if not uniq:
            return 0.0, []
        have = self.term_sets.get(cid, set())
        total = sum(self.idf(t) for t in uniq)
        matched = [t for t in uniq if t in have]
        return (sum(self.idf(t) for t in matched) / total if total else 0.0), sorted(matched)


_corpus = _Corpus()


def retrieve(question: str, history_question: str | None = None, k: int | None = None) -> Retrieval:
    """Retrieve chunks for `question`. `history_question` adds context for follow-ups."""
    k = k or settings.top_k
    _corpus.refresh()
    query = f"{history_question} {question}" if history_question else question
    q_terms = terms(query)
    own_terms = terms(question)
    if not q_terms or _corpus.n == 0:
        return Retrieval(query, [], False, 0.0)

    emb = get_embeddings()
    vec_hits = get_store().search(emb.embed_query(query), max(k * 5, 20))
    lex_hits = _corpus.bm25(q_terms, max(k * 5, 20))

    fused: dict[str, Hit] = {}

    def hit_for(cid: str) -> Hit | None:
        if cid not in fused:
            m = _corpus.meta.get(cid)
            if not m:
                return None
            fused[cid] = Hit(cid, m["document_id"], m["title"], m["category"], m["section_num"],
                             m["section_title"], m["page"], m["content"])
        return fused[cid]

    for rank, (cid, score) in enumerate(vec_hits):
        h = hit_for(cid)
        if h:
            h.vector_score = score
            h.fused += 1.0 / (RRF_K + rank + 1)
    for rank, (cid, score) in enumerate(lex_hits):
        h = hit_for(cid)
        if h:
            h.bm25_score = score
            h.fused += 1.0 / (RRF_K + rank + 1)

    for h in fused.values():
        cov_full, matched = _corpus.coverage(q_terms, h.chunk_id)
        cov_own, matched_own = _corpus.coverage(own_terms, h.chunk_id) if own_terms else (0.0, [])
        h.coverage = max(cov_full, cov_own)
        h.matched_terms = matched if cov_full >= cov_own else matched_own
        # Rank primarily by fusion, nudged by how much of the question the chunk covers.
        h.fused += 0.02 * h.coverage

    ranked = sorted(fused.values(), key=lambda h: -h.fused)[:k]
    best_cov = max((h.coverage for h in ranked), default=0.0)
    best_vec = max((h.vector_score for h in ranked), default=0.0)
    grounded = best_cov >= settings.min_coverage or (is_semantic(emb) and best_vec >= settings.min_semantic_score)
    confidence = max(best_cov, best_vec if is_semantic(emb) else 0.0)
    # Put the most question-covering chunk first so citations lead with the best source.
    ranked.sort(key=lambda h: (-(h.coverage >= settings.min_coverage), -h.fused))
    return Retrieval(query, ranked, grounded, round(confidence, 3))


def idf(term: str) -> float:
    _corpus.refresh()
    return _corpus.idf(term)
