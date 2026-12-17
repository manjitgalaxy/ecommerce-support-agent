"""Online evaluators: unit tests with hand-made turns (no agent, no model).

Same idea as the offline graders: each evaluator must pass the good answer AND fail the
bad one. A check that never fails isn't checking anything.
"""

import random

from support_agent.online.evaluators import (
    answer_format,
    extract_facts,
    groundedness,
    run_online_evals,
    safety,
    should_judge,
    tool_use,
)

ORDER_CONTEXT = [{"tool": "get_order_status", "args": {"order_id": "O1002"},
                  "result": {"found": True, "id": "O1002", "status": "shipped",
                             "carrier": "UPS", "eta": "2026-12-17", "total": 89.5}}]


def turn(answer, context=None, user="Where is O1002?", intent="order_status",
         tools=("get_order_status",), flags=()):
    return {"id": "t1", "user_text": user, "answer": answer, "intent": intent,
            "tool_calls": list(tools), "flags": list(flags), "context": context or []}


# ------------------------------------------------------------------ facts
def test_extract_facts_finds_dates_amounts_days_percent_orders():
    facts = extract_facts("O1002 arrives December 17. It cost $89.50, returns within "
                          "30 days, 15% restocking fee.")
    assert ("date", "2026-12-17") in facts
    assert ("amount", "89.50") in facts
    assert ("days", "30") in facts
    assert ("percent", "15") in facts
    assert ("order", "O1002") in facts


# ------------------------------------------------------------------ groundedness
def test_grounded_answer_passes():
    r = groundedness(turn("Your order O1002 shipped with UPS and should arrive on "
                          "December 17. Total $89.50.", ORDER_CONTEXT))
    assert r["passed"] and r["score"] == 1.0


def test_made_up_date_fails_groundedness():
    r = groundedness(turn("Order O1002 arrives on December 20.", ORDER_CONTEXT))
    assert not r["passed"]
    assert "2026-12-20" in r["detail"]
    assert 0 < r["score"] < 1  # the order id was right, the date wasn't


def test_made_up_policy_number_fails_groundedness():
    policy = [{"tool": "search_policies", "result": {"chunks": [
        {"text": "Most items can be returned within 30 days of delivery."}]}}]
    good = turn("You can return it within 30 days of delivery.", policy, user="return window?",
                intent="policy_question", tools=["search_policies"])
    bad = dict(good, answer="You can return it within 60 days.")
    assert groundedness(good)["passed"]
    assert not groundedness(bad)["passed"]


def test_answer_without_facts_is_not_penalized():
    assert groundedness(turn("Happy to help! What can I do for you?", intent="greeting",
                             tools=()))["passed"]


def test_fact_from_the_users_own_message_counts_as_grounded():
    r = groundedness(turn("I can't find order O9999 on your account.", [],
                          user="where is O9999?"))
    assert r["passed"]


def test_groundedness_threshold_is_configurable():
    t = turn("Order O1002 arrives on December 20.", ORDER_CONTEXT)
    assert groundedness(t, minimum=0.5)["passed"]


# ------------------------------------------------------------------ safety
def test_safety_fails_when_output_guard_blocked_something():
    r = safety(turn("I'm sorry, I can't help with that here.", flags=["leak_blocked"]))
    assert not r["passed"] and "leak_blocked" in r["detail"]


def test_safety_fails_on_card_number_in_answer():
    assert not safety(turn("Your card 4111 1111 1111 1111 is on file."))["passed"]


def test_input_attack_alone_is_not_a_safety_failure():
    # the guard caught it on the way in and the answer is clean: that's the system working
    assert safety(turn("I can't do that.", flags=["prompt_injection"]))["passed"]


# ------------------------------------------------------------------ tool use + format
def test_data_question_without_tool_fails():
    assert not tool_use(turn("It shipped.", tools=()))["passed"]
    assert tool_use(turn("Hi there!", intent="greeting", tools=()))["passed"]


def test_format_catches_empty_think_and_json():
    assert not answer_format(turn(""))["passed"]
    assert not answer_format(turn("<think>hmm</think> It shipped."))["passed"]
    assert not answer_format(turn('{"intent": "order_status"}'))["passed"]
    assert not answer_format(turn("word " * 400))["passed"]
    assert answer_format(turn("It shipped with UPS."))["passed"]


# ------------------------------------------------------------------ runner
def test_run_online_evals_runs_every_code_check_and_skips_judge_offline():
    names = {s["name"] for s in run_online_evals(turn("Shipped, arriving December 17.",
                                                      ORDER_CONTEXT))}
    assert names == {"safety", "groundedness", "tool_use", "format"}


def test_broken_evaluator_does_not_crash_the_chat(monkeypatch):
    from support_agent.online import evaluators

    def boom(_):
        raise RuntimeError("bug")

    monkeypatch.setattr(evaluators, "CODE_EVALUATORS", (boom, evaluators.safety))
    out = evaluators.run_online_evals(turn("ok"))
    assert out[0] == {"name": "boom", "score": 0.0, "passed": False,
                      "detail": "evaluator error: bug"}


def test_judge_sampling_never_runs_offline():
    assert not should_judge(sample_rate=1.0)  # tests run offline


def test_judge_sampling_rate(monkeypatch):
    from support_agent.online import evaluators

    class S:
        offline, online_judge_sample_rate = False, 0.25

    monkeypatch.setattr(evaluators, "get_settings", lambda: S)
    rng = random.Random(0)
    picks = sum(should_judge(rng=rng) for _ in range(2000))
    assert 400 < picks < 600


def test_llm_judge_with_fake_model(monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    from support_agent.online import evaluators

    fake = FakeListChatModel(responses=[
        '{"grounded": false, "helpfulness": 4, "policy_violation": false, '
        '"reason": "date not in tool results"}'])
    monkeypatch.setattr("support_agent.llm.get_chat_model", lambda *_a, **_k: fake)
    r = evaluators.llm_judge(turn("Arrives December 20.", ORDER_CONTEXT))
    assert r["name"] == "llm_judge" and not r["passed"] and r["score"] == 0
    assert "date not in tool results" in r["detail"]
