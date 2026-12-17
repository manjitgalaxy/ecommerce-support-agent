"""The code's return rules and the policy text must say the same thing.

If someone edits returns.md (what the model reads) but not repository.py (what the
tools compute), the agent will contradict itself. This test catches that drift.
"""

from support_agent.config import PACKAGE_DIR
from support_agent.db import repository as repo

RETURNS = (PACKAGE_DIR / "rag" / "docs" / "returns.md").read_text()


def test_standard_window_matches():
    assert f"within {repo.STANDARD_RETURN_DAYS} days of the delivery date" in RETURNS


def test_electronics_window_matches():
    assert f"{repo.ELECTRONICS_RETURN_DAYS} days from the delivery date" in RETURNS


def test_holiday_extension_matches():
    assert "between November 1 and December 24" in RETURNS
    assert "until January 31 of the following year" in RETURNS
    assert repo.HOLIDAY_WINDOW == ((11, 1), (12, 24)) and repo.HOLIDAY_DEADLINE == (1, 31)
    assert "does not apply to electronics" in RETURNS
