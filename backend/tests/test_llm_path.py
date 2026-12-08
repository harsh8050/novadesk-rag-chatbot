"""Exercise the LLM answer path with a fake streaming provider (no API key needed)."""
import pytest

from app import config
from app.rag import answer


def fake_stream(chunks):
    def factory(question, sources, history):
        async def gen():
            for c in chunks:
                yield c
        return gen()
    return factory


@pytest.fixture
def llm(monkeypatch):
    monkeypatch.setattr(type(config.settings), "effective_llm", property(lambda self: "anthropic"))

    def use(chunks):
        monkeypatch.setattr(answer, "stream_answer", fake_stream(chunks))
    return use


def test_llm_answer_keeps_only_cited_sources(client, llm):
    llm(["Open Settings, select ", "Billing & Plan, then choose a plan [1]."])
    r = client.post("/api/chat", json={"message": "How do I upgrade my subscription?"}).json()
    assert r["kind"] == "answer"
    assert r["answer"].endswith("[1].")
    assert [s["n"] for s in r["sources"]] == [1]


def test_llm_no_answer_sentinel_becomes_handoff(client, llm):
    llm(["NO_", "ANSWER"])
    r = client.post("/api/chat", json={"message": "How do I upgrade my subscription?"}).json()
    assert r["kind"] == "no_answer" and r["handoff_offered"]


def test_llm_failure_falls_back_to_quoted_answer(client, llm, monkeypatch):
    def broken(question, sources, history):
        async def gen():
            raise ConnectionError("network down")
            yield ""  # pragma: no cover
        return gen()
    monkeypatch.setattr(answer, "stream_answer", broken)
    r = client.post("/api/chat", json={"message": "Is there a free trial?"}).json()
    assert r["kind"] == "answer" and "14-day" in r["answer"]
