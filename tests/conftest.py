"""Shared pytest setup.

Every test runs offline against a fresh temporary database and vector index, so the
suite needs no LLM and never touches your real data/ folder.

To also run the few live-model tests (marked `llm`), pick a provider explicitly:
    LLM_PROVIDER=lmstudio pytest -m llm      # LM Studio running locally
    LLM_PROVIDER=ollama pytest -m llm        # Ollama running locally
    LLM_PROVIDER=anthropic pytest -m llm     # ANTHROPIC_API_KEY set
"""

import os
import tempfile
from pathlib import Path

# Must happen before support_agent.config is imported anywhere (settings are cached).
_TMP = Path(tempfile.mkdtemp(prefix="support-agent-tests-"))
# Offline unless you set LLM_PROVIDER on the command line. (Your .env is loaded later
# and never overrides variables that are already set, so it can't switch tests online.)
if "LLM_PROVIDER" not in os.environ:
    os.environ["LLM_PROVIDER"] = "offline"
    os.environ.setdefault("SUPPORT_AGENT_MODEL", "offline")
    os.environ.setdefault("SUPPORT_AGENT_JUDGE_MODEL", "offline")
os.environ["SUPPORT_AGENT_DB"] = str(_TMP / "shop.db")
os.environ["SUPPORT_AGENT_CHROMA"] = str(_TMP / "chroma")
os.environ["SUPPORT_AGENT_ONLINE_DB"] = str(_TMP / "online.db")
os.environ["LANGSMITH_API_KEY"] = ""  # never send test feedback to a real project (.env can't override)
os.environ["ONLINE_JUDGE_SAMPLE_RATE"] = "0"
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


def llm_ready() -> tuple[bool, str]:
    """Is a real model configured and reachable? (LM Studio running, or a hosted key set.)"""
    from support_agent.config import get_settings
    from support_agent.llm import check_model

    spec = get_settings().agent_model
    if spec == "offline":
        return False, "offline mode (set LLM_PROVIDER=lmstudio, ollama or anthropic to run)"
    return check_model(spec)
