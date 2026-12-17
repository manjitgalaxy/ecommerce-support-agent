"""Shared pytest setup.

Every test runs offline against a fresh temporary database and vector index, so the
suite needs no API key and never touches your real data/ folder.
"""

import os
import tempfile
from pathlib import Path

# Must happen before support_agent.config is imported anywhere (settings are cached).
_TMP = Path(tempfile.mkdtemp(prefix="support-agent-tests-"))
os.environ.setdefault("SUPPORT_AGENT_MODEL", "offline")
os.environ["SUPPORT_AGENT_DB"] = str(_TMP / "shop.db")
os.environ["SUPPORT_AGENT_CHROMA"] = str(_TMP / "chroma")
os.environ["LANGSMITH_TRACING"] = "false"

import pytest  # noqa: E402

from support_agent.db.seed import create_db  # noqa: E402
from support_agent.rag.store import build_index  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def seeded_store():
    create_db()
    build_index()
    yield


@pytest.fixture
def graph():
    from support_agent.graph.build import build_graph

    return build_graph()


@pytest.fixture
def chat(graph):
    """chat('C001', 'hi', 'thread-1') -> final state for that turn."""
    from support_agent.graph.build import run_turn

    def _chat(customer_id: str, text: str, thread_id: str = "t1") -> dict:
        return run_turn(graph, customer_id, text, thread_id)

    return _chat


def has_llm_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("OPENAI_API_KEY"))
