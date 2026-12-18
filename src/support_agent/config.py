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
PROVIDERS = ("lmstudio", "ollama", "anthropic", "offline")
PACKAGE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    provider: str  # the switch: "lmstudio" | "ollama" | "anthropic" | "offline"
    agent_model: str
    judge_model: str
    max_tokens: int
    router: str  # "llm" | "rules"
    store_name: str
    today: date
    currency: str
    db_path: Path
    chroma_path: Path
    embeddings: str  # "local" | "lmstudio" | "hash"
    collection: str
    chunk_size: int
    chunk_overlap: int
    top_k: int
    langsmith_project: str
    lmstudio_base_url: str = "http://localhost:1235/v1"
    lmstudio_timeout: float = 180.0
    lmstudio_embedding_model: str = "text-embedding-nomic-embed-text-v1.5"
    ollama_base_url: str = "http://localhost:11434"   # Ollama's own address (no /v1)
    ollama_timeout: float = 180.0
    # Online evals (chat page): where live conversations, scores and feedback are kept
    online_db: Path = REPO_ROOT / "data" / "online.db"
    online_judge_sample_rate: float = 0.0  # share of live turns the LLM judge also grades
    online_groundedness_min: float = 1.0

    @property
    def offline(self) -> bool:
        return self.agent_model == "offline"

    @property
    def langsmith_enabled(self) -> bool:
        return bool(os.getenv("LANGSMITH_API_KEY"))


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def _ollama_root(url: str) -> str:
    """Accept http://host:11434, http://host:11434/ or http://host:11434/v1."""
    url = url.strip().rstrip("/")
    return url[: -len("/v1")] if url.endswith("/v1") else url


@lru_cache
def get_settings() -> Settings:
    cfg_path = Path(os.getenv("SUPPORT_AGENT_CONFIG", REPO_ROOT / "config.yaml"))
    cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    model = cfg.get("model", {})
    store = cfg.get("store", {})
    paths = cfg.get("paths", {})
    rag = cfg.get("rag", {})
    online = cfg.get("online_evals", {})
    provider = os.getenv("LLM_PROVIDER", model.get("provider", "lmstudio")).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER/model.provider must be one of {PROVIDERS}, got {provider!r}")
    lmstudio = model.get("lmstudio", {})
    ollama = model.get("ollama", {})
    pcfg = model.get(provider, {}) if provider != "offline" else {}
    # .env can pick the model per provider: LMSTUDIO_MODEL, ANTHROPIC_JUDGE_MODEL, ...
    env_prefix = provider.upper()
    p_agent = os.getenv(f"{env_prefix}_MODEL") or pcfg.get("agent", "auto")
    p_judge = os.getenv(f"{env_prefix}_JUDGE_MODEL") or pcfg.get("judge") or p_agent
    default_agent = "offline" if provider == "offline" else f"{provider}:{p_agent}"
    default_judge = "offline" if provider == "offline" else f"{provider}:{p_judge}"
    agent_model = os.getenv("SUPPORT_AGENT_MODEL", default_agent)
    router = os.getenv("SUPPORT_AGENT_ROUTER", cfg.get("router", "llm"))
    if agent_model == "offline":
        router = "rules"  # no model to classify with
    return Settings(
        agent_model=agent_model,
        provider=provider,
        judge_model=os.getenv("SUPPORT_AGENT_JUDGE_MODEL", default_judge),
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
        lmstudio_base_url=os.getenv(
            "LMSTUDIO_BASE_URL", lmstudio.get("base_url", "http://localhost:1235/v1")
        ).rstrip("/"),
        lmstudio_timeout=float(lmstudio.get("timeout", 180)),
        lmstudio_embedding_model=os.getenv(
            "LMSTUDIO_EMBEDDING_MODEL",
            rag.get("lmstudio_embedding_model", "text-embedding-nomic-embed-text-v1.5"),
        ),
        ollama_base_url=_ollama_root(os.getenv(
            "OLLAMA_BASE_URL", ollama.get("base_url", "http://localhost:11434"))),
        ollama_timeout=float(ollama.get("timeout", 180)),
        online_db=_resolve(os.getenv("SUPPORT_AGENT_ONLINE_DB", paths.get("online_db", "data/online.db"))),
        online_judge_sample_rate=float(
            os.getenv("ONLINE_JUDGE_SAMPLE_RATE", online.get("judge_sample_rate", 0.0))),
        online_groundedness_min=float(online.get("groundedness_min", 1.0)),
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
