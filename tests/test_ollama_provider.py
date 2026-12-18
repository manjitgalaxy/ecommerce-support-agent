"""The Ollama provider, tested without Ollama.

Same idea as test_lmstudio_provider.py: a tiny fake server answers like Ollama does
(native /api/tags and /api/ps, plus the OpenAI-compatible /v1 API), and the real client
code runs against it.
"""

import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from support_agent import config, llm
from support_agent.graph import nodes

TAGS = [  # what Ollama's /api/tags returns (trimmed)
    {"name": "nomic-embed-text:latest", "details": {"family": "nomic-bert"}},
    {"name": "llama3.2:1b", "details": {"family": "llama"}},
    {"name": "qwen2.5:7b", "details": {"family": "qwen2"}},
]
RUNNING = [{"name": "qwen2.5:7b"}]  # /api/ps: models in memory right now


class FakeOllama(BaseHTTPRequestHandler):
    requests: list[dict] = []
    running: list[dict] = RUNNING

    def log_message(self, *args):
        pass

    def _send(self, body: dict):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send({"models": TAGS})
        elif self.path == "/api/ps":
            self._send({"models": FakeOllama.running})
        elif self.path == "/v1/models":
            self._send({"object": "list", "data": [{"id": m["name"]} for m in TAGS]})
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.requests.append(body)
        system = body["messages"][0]["content"]
        if "You route messages" in system:
            content = '{"intent": "order_status", "order_id": "o1002"}'
        else:
            content = "Your sweater (O1002) shipped with UPS and should arrive on 2026-12-17."
        self._send({
            "id": "chatcmpl-1", "object": "chat.completion", "created": 0,
            "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        })


@pytest.fixture
def fake_ollama():
    server = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeOllama.requests = []
    FakeOllama.running = RUNNING
    yield f"http://127.0.0.1:{server.server_port}"   # Ollama's root, no /v1
    server.shutdown()


@pytest.fixture
def use_ollama(fake_ollama, monkeypatch):
    """Point the agent at the fake server, as if .env said LLM_PROVIDER=ollama."""
    s = dataclasses.replace(config.get_settings(), provider="ollama",
                            agent_model="ollama:auto", judge_model="ollama:auto",
                            router="llm", ollama_base_url=fake_ollama)
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    monkeypatch.setattr(nodes, "get_settings", lambda: s)
    llm.get_chat_model.cache_clear()
    yield fake_ollama
    llm.get_chat_model.cache_clear()


@pytest.fixture
def fresh_settings(monkeypatch):
    for var in ("SUPPORT_AGENT_MODEL", "SUPPORT_AGENT_JUDGE_MODEL", "LMSTUDIO_MODEL",
                "LMSTUDIO_JUDGE_MODEL", "OLLAMA_MODEL", "OLLAMA_JUDGE_MODEL",
                "OLLAMA_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    config.get_settings.cache_clear()
    yield monkeypatch
    config.get_settings.cache_clear()


# ---------------------------------------------------------------- model discovery
def test_auto_picks_the_model_in_memory_not_the_embedding_model(fake_ollama):
    assert llm.resolve_ollama_model("auto", fake_ollama) == "qwen2.5:7b"
    assert llm.resolve_ollama_model("llama3.1:8b", fake_ollama) == "llama3.1:8b"


def test_auto_falls_back_to_the_first_pulled_chat_model(fake_ollama):
    FakeOllama.running = []
    assert llm.resolve_ollama_model("auto", fake_ollama) == "llama3.2:1b"


def test_ollama_models_marks_what_is_in_memory(fake_ollama):
    states = {m["id"]: m["state"] for m in llm.ollama_models(fake_ollama)}
    assert states["qwen2.5:7b"] == "loaded"
    assert states["llama3.2:1b"] == "not-loaded"


def test_check_model_reports_a_stopped_server_clearly(monkeypatch):
    s = dataclasses.replace(config.get_settings(), ollama_base_url="http://127.0.0.1:9")
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    ok, msg = llm.check_model("ollama:auto")
    assert not ok and "ollama serve" in msg and "http://127.0.0.1:9" in msg


def test_check_model_flags_a_model_ollama_hasnt_pulled(use_ollama):
    ok, msg = llm.check_model("ollama:mistral:7b")
    assert not ok and "ollama pull mistral:7b" in msg and "qwen2.5:7b" in msg
    assert llm.check_model("ollama:auto")[0]
    assert llm.check_model("ollama:qwen2.5:7b")[0]


def test_check_model_accepts_a_name_without_the_latest_tag(use_ollama):
    assert llm.check_model("ollama:nomic-embed-text")[0]   # = nomic-embed-text:latest


# ------------------------------------------------------------- a real conversation
def test_full_conversation_through_ollama(use_ollama, chat):
    s = chat("C001", "hey where's that thing I bought last week")
    assert s["intent"] == "order_status"
    assert s["entities"]["order_id"] == "O1002"
    assert s["tool_calls"] == ["get_order_status"]
    assert "UPS" in s["answer"]
    assert {r["model"] for r in FakeOllama.requests} == {"qwen2.5:7b"}


# ------------------------------------------------------------ settings and the switch
def test_lmstudio_is_still_the_default_provider(fresh_settings):
    fresh_settings.delenv("LLM_PROVIDER", raising=False)
    assert config.get_settings().provider == "lmstudio"


def test_switch_ollama_uses_config_defaults(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "ollama")
    s = config.get_settings()
    assert s.provider == "ollama"
    assert s.agent_model == "ollama:auto"
    assert s.judge_model == "ollama:auto"            # judge defaults to the agent model
    assert s.ollama_base_url == "http://localhost:11434"


def test_ollama_settings_are_overridable_from_env(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "ollama")
    fresh_settings.setenv("OLLAMA_MODEL", "qwen2.5:7b")
    fresh_settings.setenv("OLLAMA_JUDGE_MODEL", "qwen2.5:14b")
    fresh_settings.setenv("OLLAMA_BASE_URL", "http://192.168.1.20:11434/v1/")
    s = config.get_settings()
    assert s.agent_model == "ollama:qwen2.5:7b"
    assert s.judge_model == "ollama:qwen2.5:14b"
    assert s.ollama_base_url == "http://192.168.1.20:11434"   # /v1 and slash trimmed


def test_get_chat_model_points_at_ollamas_openai_api(use_ollama):
    model = llm.get_chat_model("ollama:qwen2.5:7b")
    assert model.model_name == "qwen2.5:7b"
    assert model.openai_api_base == f"{use_ollama}/v1"
