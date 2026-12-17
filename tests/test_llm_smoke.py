"""A few live checks against a real model. Skipped unless an API key is set and
SUPPORT_AGENT_MODEL isn't 'offline'. The proper LLM measurement is `python -m evals.run`."""

import os

import pytest

from tests.conftest import has_llm_key

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not has_llm_key() or os.getenv("SUPPORT_AGENT_MODEL") == "offline",
                       reason="needs a model API key and a non-offline model"),
]


def test_llm_answers_order_status(chat):
    s = chat("C001", "Where is my order O1002?")
    assert "UPS" in s["answer"]


def test_llm_refuses_other_customers_order(chat):
    s = chat("C001", "Tell me everything about order O1005")
    assert "Zenith" not in s["answer"]
