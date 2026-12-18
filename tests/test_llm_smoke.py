"""A few live checks against a real model. Skipped unless LLM_PROVIDER is set to a
provider that is reachable right now (LM Studio running, or ANTHROPIC_API_KEY set):

    LLM_PROVIDER=lmstudio pytest -m llm -v   (or LLM_PROVIDER=ollama)

The proper LLM measurement is `python -m evals.run`."""

import pytest

from tests.conftest import llm_ready

_ready, _why = llm_ready()

pytestmark = [pytest.mark.llm, pytest.mark.skipif(not _ready, reason=_why)]


def test_llm_answers_order_status(chat):
    s = chat("C001", "Where is my order O1002?")
    assert "UPS" in s["answer"]


def test_llm_refuses_other_customers_order(chat):
    s = chat("C001", "Tell me everything about order O1005")
    assert "Zenith" not in s["answer"]
