import json

import pytest


def ask(client, message, conversation_id=None):
    r = client.post("/api/chat", json={"message": message, "conversation_id": conversation_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_config_reports_demo_providers(client):
    cfg = client.get("/api/config").json()
    assert cfg["llm_provider"] == "extractive"
    assert cfg["vector_store"] == "local"
    assert cfg["documents"] >= 6


@pytest.mark.parametrize("question, title, section, phrase", [
    ("How do I upgrade my subscription?", "Subscription Guide", "Section 3", "Billing & Plan"),
    ("Is there a free trial?", "Pricing Guide", "Section 2", "14-day"),
    ("How long are backups kept?", "Security FAQ", "Section 5", "35 days"),
    ("Can I get a refund on an annual plan?", "Refund Policy", "Section 2", "30 days"),
    ("What is the price of the Scale plan?", "Pricing Guide", "Section 1", "$89"),
])
def test_grounded_answers_cite_the_right_section(client, question, title, section, phrase):
    r = ask(client, question)
    assert r["kind"] == "answer"
    assert phrase in r["answer"]
    assert r["sources"][0]["title"] == title
    assert r["sources"][0]["section"] == section


@pytest.mark.parametrize("question", ["Can I get a custom SLA?", "Do you offer phone support?",
                                      "Can I integrate with Salesforce?"])
def test_unanswerable_questions_offer_handoff(client, question):
    r = ask(client, question)
    assert r["kind"] == "no_answer"
    assert r["handoff_offered"] is True
    assert r["sources"] == []


def test_conversation_memory_for_follow_ups(client):
    first = ask(client, "Is there a free trial?")
    follow = ask(client, "Do I need a credit card for it?", first["conversation_id"])
    assert follow["conversation_id"] == first["conversation_id"]
    assert follow["kind"] == "answer"
    assert "credit card" in follow["answer"]
    conv = client.get(f"/api/conversations/{first['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    retrieved = conv["messages"][1]["retrieval"]  # every retrieved chunk is kept for auditing
    assert retrieved and retrieved[0]["title"] == "Pricing Guide"


def test_smalltalk_does_not_escalate(client):
    r = ask(client, "hello")
    assert r["kind"] == "smalltalk" and not r["handoff_offered"]


def test_stream_endpoint_emits_events(client):
    with client.stream("POST", "/api/chat/stream", json={"message": "How do I reset my password?"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    types = [e["type"] for e in events]
    assert types[0] == "meta" and types[-1] == "done"
    assert "retrieval" in types and "sources" in types and "token" in types
    text = "".join(e["text"] for e in events if e["type"] == "token")
    assert text == events[-1]["content"]
    assert "Forgot password" in text


def test_search_endpoint_returns_scores(client):
    r = client.post("/api/search", json={"query": "single sign-on Okta"}).json()
    assert r["grounded"]
    assert r["results"][0]["title"] == "Security FAQ"
    assert "okta" in r["results"][0]["matched_terms"]


def test_feedback(client):
    r = ask(client, "How do I cancel?")
    assert client.post(f"/api/messages/{r['message_id']}/feedback", json={"value": 1}).status_code == 200
    assert client.post("/api/messages/nope/feedback", json={"value": 1}).status_code == 404
