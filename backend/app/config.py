"""Runtime settings, loaded from environment variables (and `.env`)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


@dataclass
class Settings:
    # Providers -------------------------------------------------------------
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "auto").lower())
    anthropic_model: str = field(default_factory=lambda: _env("ANTHROPIC_MODEL", "claude-opus-5-5"))
    openai_chat_model: str = field(default_factory=lambda: _env("OPENAI_CHAT_MODEL", "gpt-5-mini"))
    embeddings_provider: str = field(default_factory=lambda: _env("EMBEDDINGS_PROVIDER", "auto").lower())
    openai_embedding_model: str = field(
        default_factory=lambda: _env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"))

    # Storage ---------------------------------------------------------------
    vector_store: str = field(default_factory=lambda: _env("VECTOR_STORE", "local").lower())
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL"))
    database_path: Path = field(default_factory=lambda: _path(_env("DATABASE_PATH", "data/novadesk.db")))
    upload_dir: Path = field(default_factory=lambda: _path(_env("UPLOAD_DIR", "data/uploads")))
    knowledge_dir: Path = field(default_factory=lambda: _path(_env("KNOWLEDGE_DIR", "knowledge")))

    # Retrieval -------------------------------------------------------------
    chunk_size: int = field(default_factory=lambda: int(_env("CHUNK_SIZE", "900")))
    chunk_overlap: int = field(default_factory=lambda: int(_env("CHUNK_OVERLAP", "120")))
    top_k: int = field(default_factory=lambda: int(_env("TOP_K", "4")))
    min_coverage: float = field(default_factory=lambda: float(_env("MIN_COVERAGE", "0.55")))
    min_semantic_score: float = field(default_factory=lambda: float(_env("MIN_SEMANTIC_SCORE", "0.45")))
    memory_turns: int = field(default_factory=lambda: int(_env("MEMORY_TURNS", "6")))

    # Automation ------------------------------------------------------------
    n8n_webhook_base: str = field(default_factory=lambda: _env("N8N_WEBHOOK_BASE").rstrip("/"))
    n8n_webhook_secret: str = field(default_factory=lambda: _env("N8N_WEBHOOK_SECRET"))
    sync_interval_seconds: int = field(default_factory=lambda: int(_env("SYNC_INTERVAL_SECONDS", "0")))

    # Web -------------------------------------------------------------------
    frontend_dist: Path = field(default_factory=lambda: _path(_env("FRONTEND_DIST", "frontend/dist")))
    cors_origins: list[str] = field(default_factory=lambda: [
        o.strip() for o in _env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()])

    # Derived ---------------------------------------------------------------
    @property
    def has_anthropic(self) -> bool:
        return bool(_env("ANTHROPIC_API_KEY") or _env("ANTHROPIC_AUTH_TOKEN"))

    @property
    def has_openai(self) -> bool:
        return bool(_env("OPENAI_API_KEY"))

    @property
    def effective_llm(self) -> str:
        """anthropic | openai | extractive (no key: answers are quoted straight from sources)."""
        p = self.llm_provider
        if p == "anthropic" and self.has_anthropic:
            return "anthropic"
        if p == "openai" and self.has_openai:
            return "openai"
        if p == "auto":
            if self.has_anthropic:
                return "anthropic"
            if self.has_openai:
                return "openai"
        return "extractive"

    @property
    def effective_embeddings(self) -> str:
        """openai | local."""
        p = self.embeddings_provider
        if p in ("openai", "auto") and self.has_openai:
            return "openai"
        return "local"

    @property
    def llm_model(self) -> str | None:
        return {"anthropic": self.anthropic_model, "openai": self.openai_chat_model}.get(self.effective_llm)


settings = Settings()


def reload_settings() -> Settings:
    """Re-read the environment (used by tests)."""
    global settings
    settings = Settings()
    return settings
