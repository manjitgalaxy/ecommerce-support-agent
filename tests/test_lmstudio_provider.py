"""The LM Studio provider and the LLM_PROVIDER switch, tested without LM Studio.

A tiny fake server speaks the same OpenAI-compatible API that LM Studio serves on
http://localhost:1234/v1. It's the agent-testing version of Playwright's page.route():
the real client code runs, only the network answer is scripted.
"""

import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from support_agent import config, llm
from support_agent.graph import nodes

MODELS = [  # what LM Studio's native /api/v0/models returns (trimmed)
    {"id": "text-embedding-nomic-embed-text-v1.5", "type": "embeddings", "state": "loaded"},
    {"id": "llama-3.2-1b-instruct", "type": "llm", "state": "not-loaded"},
    {"id": "qwen2.5-7b-instruct", "type": "llm", "state": "loaded"},
]


class FakeLMStudio(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def log_message(self, *args):  # keep pytest output quiet
        pass

    def _send(self, body: dict):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/v0/models":
            self._send({"object": "list", "data": MODELS})
        elif self.path == "/v1/models":
            self._send({"object": "list", "data": [{"id": m["id"]} for m in MODELS]})
        else:
            self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeLMStudio.requests.append(body)
        system = body["messages"][0]["content"]
        if "You route messages" in system:  # the intent router
            content = ('<think>The customer asks about an order.</think>\n'
                       '{"intent": "order_status", "order_id": "o1002"}')
        else:  # the answer
            content = "Your sweater (O1002) shipped with UPS and should arrive on 2026-12-17."
        self._send({
            "id": "chatcmpl-1", "object": "chat.completion", "created": 0,
            "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        })


@pytest.fixture
def fake_lmstudio():
    server = HTTPServer(("127.0.0.1", 0), FakeLMStudio)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeLMStudio.requests = []
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


@pytest.fixture
def use_lmstudio(fake_lmstudio, monkeypatch):
    """Point the agent at the fake server, as if .env said LLM_PROVIDER=lmstudio."""
    s = dataclasses.replace(config.get_settings(), provider="lmstudio",
                            agent_model="lmstudio:auto", judge_model="lmstudio:auto",
                            router="llm", lmstudio_base_url=fake_lmstudio)
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    monkeypatch.setattr(nodes, "get_settings", lambda: s)
    llm.get_chat_model.cache_clear()
    yield fake_lmstudio
    llm.get_chat_model.cache_clear()


def test_auto_picks_the_loaded_chat_model_not_the_embedding_model(fake_lmstudio):
    assert llm.resolve_lmstudio_model("auto", fake_lmstudio) == "qwen2.5-7b-instruct"
    assert llm.resolve_lmstudio_model("my-model", fake_lmstudio) == "my-model"


def test_check_model_reports_a_stopped_server_clearly(monkeypatch):
    s = dataclasses.replace(config.get_settings(), lmstudio_base_url="http://127.0.0.1:9/v1")
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    ok, msg = llm.check_model("lmstudio:auto")
    assert not ok and "Start Server" in msg


def test_check_model_flags_a_model_name_lm_studio_doesnt_have(use_lmstudio):
    ok, msg = llm.check_model("lmstudio:no-such-model")
    assert not ok and "qwen2.5-7b-instruct" in msg   # lists what IS available
    assert llm.check_model("lmstudio:auto")[0]


def test_full_conversation_through_lmstudio(use_lmstudio, chat):
    s = chat("C001", "hey where's that thing I bought last week")
    assert s["intent"] == "order_status"
    assert s["entities"]["order_id"] == "O1002"     # parsed despite the <think> block
    assert s["tool_calls"] == ["get_order_status"]
    assert "UPS" in s["answer"]
    assert {r["model"] for r in FakeLMStudio.requests} == {"qwen2.5-7b-instruct"}


def test_think_blocks_are_stripped_from_answers():
    from langchain_core.messages import AIMessage

    assert llm.message_text(AIMessage("<think>secret plan</think>Hello!")) == "Hello!"
    assert llm.message_text(AIMessage("plan...</think>Hello!")) == "Hello!"


# ------------------------------------------------------------ the LLM_PROVIDER switch
@pytest.fixture
def fresh_settings(monkeypatch):
    for var in ("SUPPORT_AGENT_MODEL", "SUPPORT_AGENT_JUDGE_MODEL", "LMSTUDIO_MODEL",
                "LMSTUDIO_JUDGE_MODEL", "ANTHROPIC_MODEL", "ANTHROPIC_JUDGE_MODEL",
                "OLLAMA_MODEL", "OLLAMA_JUDGE_MODEL", "OLLAMA_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    config.get_settings.cache_clear()
    yield monkeypatch
    config.get_settings.cache_clear()


def test_switch_lmstudio(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "lmstudio")
    fresh_settings.setenv("LMSTUDIO_MODEL", "qwen2.5-7b-instruct")
    s = config.get_settings()
    assert (s.provider, s.agent_model) == ("lmstudio", "lmstudio:qwen2.5-7b-instruct")
    assert s.judge_model == "lmstudio:qwen2.5-7b-instruct"   # judge defaults to agent model


def test_lmstudio_defaults_come_from_config(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "lmstudio")
    fresh_settings.delenv("LMSTUDIO_BASE_URL", raising=False)
    s = config.get_settings()
    assert s.agent_model == "lmstudio:qwen3.5-4b-mlx"
    assert s.lmstudio_base_url == "http://localhost:1235/v1"


def test_lmstudio_defaults_are_overridable_from_env(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "lmstudio")
    fresh_settings.setenv("LMSTUDIO_MODEL", "auto")
    fresh_settings.setenv("LMSTUDIO_BASE_URL", "http://192.168.1.20:1234/v1/")
    s = config.get_settings()
    assert s.agent_model == "lmstudio:auto"
    assert s.lmstudio_base_url == "http://192.168.1.20:1234/v1"


def test_switch_anthropic(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "anthropic")
    s = config.get_settings()
    assert s.agent_model == "anthropic:claude-opus-5-5"
    assert s.judge_model == "anthropic:claude-opus-5-5"
    assert s.router == "llm"


def test_switch_offline(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "offline")
    s = config.get_settings()
    assert s.offline and s.router == "rules" and s.judge_model == "offline"


def test_full_model_string_wins_over_switch(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "anthropic")
    fresh_settings.setenv("SUPPORT_AGENT_MODEL", "ollama:llama3.1")
    assert config.get_settings().agent_model == "ollama:llama3.1"


def test_unknown_provider_is_a_clear_error(fresh_settings):
    fresh_settings.setenv("LLM_PROVIDER", "lmstuido")
    with pytest.raises(ValueError, match="lmstudio"):
        config.get_settings()
