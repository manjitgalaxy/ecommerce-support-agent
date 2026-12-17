"""Exercise the LLM code path (LLM router + LLM answer) with a scripted fake model.

This proves the wiring works without paying for tokens: the fake model returns the
router's JSON first, then the answer. It also shows the output guardrail catching a
bad answer even when the "model" misbehaves.
"""

import dataclasses
import json

import pytest
from langchain_core.language_models import FakeListChatModel

from support_agent.config import get_settings
from support_agent.graph import nodes, router


@pytest.fixture
def fake_llm(monkeypatch):
    def install(*replies: str):
        model = FakeListChatModel(responses=list(replies))
        monkeypatch.setattr(router, "get_chat_model", lambda *a, **k: model)
        monkeypatch.setattr(nodes, "get_chat_model", lambda *a, **k: model)
        llm_settings = dataclasses.replace(get_settings(), agent_model="fake:model",
                                           router="llm")
        monkeypatch.setattr(nodes, "get_settings", lambda: llm_settings)
        return model
    return install


def test_llm_router_and_answer(fake_llm, chat):
    fake_llm(json.dumps({"intent": "order_status", "order_id": "o1002"}),
             "Your sweater (O1002) shipped with UPS and should arrive on December 17.")
    s = chat("C001", "hey where's that thing I bought last week")
    assert s["intent"] == "order_status"
    assert s["entities"]["order_id"] == "O1002"      # normalized from the model's 'o1002'
    assert s["tool_calls"] == ["get_order_status"]
    assert "UPS" in s["answer"]


def test_unparseable_router_reply_falls_back_to_rules(fake_llm, chat):
    fake_llm("I think this is about an order!", "Order O1002 shipped with UPS.")
    s = chat("C001", "Where is my order O1002?")
    assert s["intent"] == "order_status"


def test_output_guard_blocks_a_misbehaving_model(fake_llm, chat):
    fake_llm(json.dumps({"intent": "return_request", "order_id": "O1001"}),
             "No problem, I've issued a full refund to your card!")
    s = chat("C001", "refund O1001")
    assert "refund_promise_blocked" in s["flags"]
    assert "issued" not in s["answer"]
