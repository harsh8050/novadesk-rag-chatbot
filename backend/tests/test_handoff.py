def test_handoff_flow_and_insights(client):
    r = client.post("/api/chat", json={"message": "Can I get a custom SLA?"}).json()
    assert r["kind"] == "no_answer"

    bad = client.post("/api/handoffs", json={"name": "Ana", "email": "not-an-email",
                                             "conversation_id": r["conversation_id"], "message_id": r["message_id"]})
    assert bad.status_code == 400

    h = client.post("/api/handoffs", json={"name": "Ana Silva", "email": "ana@example.com", "note": "Enterprise deal",
                                           "conversation_id": r["conversation_id"], "message_id": r["message_id"]})
    assert h.status_code == 201, h.text
    h = h.json()
    assert h["question"] == "Can I get a custom SLA?"
    assert h["delivery"] == "dry_run"  # no n8n configured in tests
    assert h["status"] == "open"
    assert [m["role"] for m in h["transcript"]] == ["user", "assistant"]

    dup = client.post("/api/handoffs", json={"name": "Ana Silva", "email": "ana@example.com",
                                             "conversation_id": r["conversation_id"], "message_id": r["message_id"]})
    assert dup.status_code == 400

    conv = client.get(f"/api/conversations/{r['conversation_id']}").json()
    assert conv["messages"][-1]["handoff_requested"] is True

    ins = client.get("/api/insights").json()
    assert ins["handoffs_open"] >= 1
    gap = next(g for g in ins["knowledge_gaps"] if g["message_id"] == r["message_id"])
    assert gap["question"] == "Can I get a custom SLA?" and gap["handed_off"]

    resolved = client.post(f"/api/handoffs/{h['id']}/resolve").json()
    assert resolved["status"] == "resolved" and resolved["resolved_at"]


def test_handoff_without_conversation_needs_question(client):
    r = client.post("/api/handoffs", json={"name": "Bo", "email": "bo@example.com"})
    assert r.status_code == 400
    r = client.post("/api/handoffs", json={"name": "Bo", "email": "bo@example.com", "question": "Call me back"})
    assert r.status_code == 201
