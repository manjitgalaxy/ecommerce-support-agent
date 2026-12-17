"""Settings: config.yaml at the repo root, overridden by environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

try:  # .env is optional
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    agent_model: str
    judge_model: str
    max_tokens: int
    router: str  # "llm" | "rules"
    store_name: str
    today: date
    currency: str
    db_path: Path
    chroma_path: Path
    embeddings: str  # "local" | "hash"
    collection: str
    chunk_size: int
    chunk_overlap: int
    top_k: int
    langsmith_project: str

    @property
    def offline(self) -> bool:
        return self.agent_model == "offline"

    @property
    def langsmith_enabled(self) -> bool:
        return bool(os.getenv("LANGSMITH_API_KEY"))


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


@lru_cache
def get_settings() -> Settings:
    cfg_path = Path(os.getenv("SUPPORT_AGENT_CONFIG", REPO_ROOT / "config.yaml"))
    cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    model = cfg.get("model", {})
    store = cfg.get("store", {})
    paths = cfg.get("paths", {})
    rag = cfg.get("rag", {})
    agent_model = os.getenv("SUPPORT_AGENT_MODEL", model.get("agent", "offline"))
    router = os.getenv("SUPPORT_AGENT_ROUTER", cfg.get("router", "llm"))
    if agent_model == "offline":
        router = "rules"  # no model to classify with
    return Settings(
        agent_model=agent_model,
        judge_model=os.getenv("SUPPORT_AGENT_JUDGE_MODEL", model.get("judge", agent_model)),
        max_tokens=int(model.get("max_tokens", 2048)),
        router=router,
        store_name=store.get("name", "ShopNest"),
        today=date.fromisoformat(os.getenv("SUPPORT_AGENT_TODAY", store.get("today", "2026-12-15"))),
        currency=store.get("currency", "USD"),
        db_path=_resolve(os.getenv("SUPPORT_AGENT_DB", paths.get("db", "data/shop.db"))),
        chroma_path=_resolve(os.getenv("SUPPORT_AGENT_CHROMA", paths.get("chroma", "data/chroma"))),
        embeddings=os.getenv("SUPPORT_AGENT_EMBEDDINGS", rag.get("embeddings", "local")),
        collection=rag.get("collection", "store_policies"),
        chunk_size=int(rag.get("chunk_size", 500)),
        chunk_overlap=int(rag.get("chunk_overlap", 80)),
        top_k=int(rag.get("top_k", 3)),
        langsmith_project=os.getenv(
            "LANGSMITH_PROJECT", cfg.get("langsmith", {}).get("project", "ecommerce-support-agent")
        ),
    )


def configure_tracing() -> bool:
    """Turn LangSmith tracing on only when an API key is present. Returns whether it's on."""
    s = get_settings()
    if s.langsmith_enabled:
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", s.langsmith_project)
        return True
    os.environ["LANGSMITH_TRACING"] = "false"
    return False
