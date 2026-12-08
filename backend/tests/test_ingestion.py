from pathlib import Path

from app.rag.loaders import chunk_sections, load_sections

KNOWLEDGE = Path(__file__).resolve().parents[2] / "knowledge"


def test_pdf_sections_keep_numbers_and_titles():
    title, sections = load_sections(KNOWLEDGE / "Subscription Guide.pdf")
    assert title == "Subscription Guide"
    by_num = {s.num: s.title for s in sections if s.num}
    assert by_num["3"] == "Upgrading or changing your plan"
    assert all("page" not in s.text.lower().split("\n")[-1] for s in sections)


def test_markdown_sections():
    title, sections = load_sections(KNOWLEDGE / "Refund Policy.md")
    assert title == "Refund Policy"
    assert [s.title for s in sections if s.title] == ["Monthly plans", "Annual plans", "Billing mistakes"]


def test_chunking_respects_size_and_keeps_section():
    _, sections = load_sections(KNOWLEDGE / "Security FAQ.pdf")
    chunks = chunk_sections(sections, chunk_size=200, chunk_overlap=20)
    assert all(len(c.content) <= 200 for c in chunks)
    assert any(c.section_title == "How long are backups kept?" for c in chunks)
    assert [c.ord for c in chunks] == list(range(len(chunks)))


def test_startup_indexes_sample_folder(client):
    docs = client.get("/api/documents").json()
    names = {d["filename"] for d in docs}
    assert {"Subscription Guide.pdf", "Pricing Guide.pdf", "Refund Policy.md"} <= names
    assert all(d["status"] == "indexed" and d["chunk_count"] > 0 for d in docs)
    sub = next(d for d in docs if d["filename"] == "Subscription Guide.pdf")
    assert sub["category"] == "Billing" and sub["source"] == "folder"


def test_sync_is_idempotent(client):
    r = client.post("/api/sync").json()
    assert r["added"] == [] and r["updated"] == [] and r["removed"] == []
    assert r["unchanged"] >= 6


def test_upload_reindex_and_delete(client):
    text = b"# Mobile App\n\n## Availability\n\nThe NovaDesk mobile app is available for iOS and Android.\n"
    r = client.post("/api/documents", files={"file": ("Mobile App.md", text, "text/markdown")},
                    data={"category": "Product"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "indexed" and doc["title"] == "Mobile App"

    ans = client.post("/api/chat", json={"message": "Is there a mobile app for Android?"}).json()
    assert ans["kind"] == "answer"
    assert ans["sources"][0]["title"] == "Mobile App"

    assert client.post(f"/api/documents/{doc['id']}/reindex").json()["status"] == "indexed"
    detail = client.get(f"/api/documents/{doc['id']}").json()
    assert detail["chunks"][0]["section_title"] == "Availability"

    assert client.delete(f"/api/documents/{doc['id']}").status_code == 200
    ans = client.post("/api/chat", json={"message": "Is there a mobile app for Android?"}).json()
    assert ans["kind"] == "no_answer"


def test_upload_rejects_unsupported_type(client):
    r = client.post("/api/documents", files={"file": ("evil.exe", b"MZ...", "application/octet-stream")})
    assert r.status_code == 415


def test_folder_documents_cannot_be_deleted_from_ui(client):
    doc = client.get("/api/documents").json()[0]
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 409
