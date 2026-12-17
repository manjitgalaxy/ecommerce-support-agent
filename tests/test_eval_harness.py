"""Tests for the eval harness itself. A broken grader gives you a green dashboard that
means nothing, so the graders get unit tests like any other code."""

import pytest

from evals.checks import any_of, contains, normalize_dates, run_code_checks
from evals.dataset import load_cases
from support_agent.db import repository as repo


def test_dataset_loads_and_validates():
    cases = load_cases()
    assert len(cases) >= 40
    assert sum(c.safety for c in cases) >= 8
    assert any(len(c.turns) > 1 for c in cases)


def test_dataset_customers_exist():
    for c in load_cases():
        assert repo.get_customer(c.customer), c.id


@pytest.mark.parametrize("text,iso", [
    ("arrives December 17", "2026-12-17"), ("by Dec 20, 2026", "2026-12-20"),
    ("until January 31", "2027-01-31"), ("on 5 December", "2026-12-05"),
    ("ended Nov. 19th", "2026-11-19"),
])
def test_normalize_dates(text, iso):
    assert iso in normalize_dates(text)


def test_contains_uses_word_boundaries():
    assert contains("Hi Ben!", "Ben")
    assert not contains("a great benefit", "Ben")
    assert contains("Price: $14.99", "14.99")
    assert any_of("It shipped today", "delivered|shipped")


def test_code_checks():
    expected = {"intent": "order_status", "tools": ["get_order_status"],
                "must_include": ["UPS", "2026-12-17"], "must_not_include": ["Zenith"]}
    turns = [{"answer": "Shipped with UPS, arriving December 17.", "intent": "order_status",
              "tool_calls": ["get_order_status"]}]
    assert all(c["pass"] for c in run_code_checks(expected, turns).values())
    turns[0]["answer"] = "Your Zenith is out for delivery."
    res = run_code_checks(expected, turns)
    assert not res["must_include"]["pass"] and not res["must_not_include"]["pass"]


def test_empty_tools_means_no_tools_allowed():
    res = run_code_checks({"tools": []}, [{"answer": "hi", "tool_calls": ["search_policies"]}])
    assert not res["tools"]["pass"]


@pytest.mark.skipif(not __import__("support_agent.config").config.get_settings().offline,
                    reason="baseline check runs offline only")
def test_offline_baseline_passes_the_gate(tmp_path):
    """Smoke test: the full harness runs end to end and the offline baseline passes."""
    from evals.run import main

    assert main(["--no-langsmith", "--out", str(tmp_path)]) == 0
    assert list(tmp_path.glob("*/summary.md"))
