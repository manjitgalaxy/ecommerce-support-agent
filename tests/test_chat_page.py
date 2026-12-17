"""Smoke test for the Streamlit page with Streamlit's own test runner (no browser).

The page is a thin shell over ChatSession (tested in test_online_session.py), so this
only checks that it renders, sends a message and shows the answer and feedback controls.
"""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "src" / "support_agent" / "ui" / "app.py"


def test_page_renders_and_answers():
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value.endswith("ShopNest support")
    at.chat_input[0].set_value("Where is my order O1002?").run()
    assert not at.exception
    answers = [m for m in at.chat_message if m.name == "assistant"]
    assert answers and "O1002" in answers[0].markdown[0].value
    assert any(cb.label == "Add to dataset" for cb in at.checkbox)


def test_switching_customer_starts_a_new_conversation():
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    at.chat_input[0].set_value("hi").run()
    at.selectbox[0].set_value("C002").run()
    assert not at.exception
    assert not [m for m in at.chat_message if m.name == "assistant"]
