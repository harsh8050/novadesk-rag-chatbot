"""Tokenising helpers shared by the local embeddings, BM25 and the grounding check."""
from __future__ import annotations

import re
from functools import lru_cache

import snowballstemmer

_stemmer = snowballstemmer.stemmer("english")
_WORD = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")

STOPWORDS = frozenset("""
a about above after again against all am an and any are aren't as at be because been before being below
between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each
few for from further get gets got had hadn't has hasn't have haven't having he her here hers herself him
himself his how i i'd i'll i'm i've if in into is isn't it it's its itself just let's me more most much my
myself need needs no nor not now of off on once only or other ought our ours ourselves out over own please
same shall she should shouldn't so some such than that that's the their theirs them themselves then there
there's these they they'd they'll they're they've this those through to too under until up us very want
wants was wasn't way we we'd we'll we're we've were weren't what what's when when's where where's which
while who who's whom why why's will with won't would wouldn't you you'd you'll you're you've your yours
yourself yourselves also tell know like one ok okay thanks thank hi hello hey possible yes able using use
novadesk
""".split())

# Words that make a question a follow-up ("how much does *it* cost?")
FOLLOW_UP_CUES = frozenset("it its it's that this those these they them one there same".split())


@lru_cache(maxsize=50_000)
def stem(word: str) -> str:
    return _stemmer.stemWord(word)


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower().replace("’", "'"))


def terms(text: str) -> list[str]:
    """Content terms: lower-cased, stop words removed, stemmed."""
    return [stem(w) for w in words(text) if w not in STOPWORDS and len(w) > 1]


def is_follow_up(text: str) -> bool:
    ws = words(text)
    return bool(ws) and (len(terms(text)) <= 2 or any(w in FOLLOW_UP_CUES for w in ws))


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(" ".join(text.split())) if s.strip()]
