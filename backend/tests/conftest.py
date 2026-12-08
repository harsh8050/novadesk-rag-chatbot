import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="novadesk-test-"))
ROOT = Path(__file__).resolve().parents[2]

# Configure before the app is imported: temp DB, no keys, local store, no n8n.
os.environ.update({
    "DATABASE_PATH": str(TMP / "test.db"),
    "UPLOAD_DIR": str(TMP / "uploads"),
    "KNOWLEDGE_DIR": str(ROOT / "knowledge"),
    "LLM_PROVIDER": "auto",
    "EMBEDDINGS_PROVIDER": "local",
    "VECTOR_STORE": "local",
    "N8N_WEBHOOK_BASE": "",
    "FRONTEND_DIST": str(TMP / "no-dist"),
})
for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"):
    os.environ.pop(key, None)
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
    shutil.rmtree(TMP, ignore_errors=True)
