"""Turn flagged live conversations from the chat page into eval-case candidates.

    python -m evals.from_live                 # write evals/datasets/review_queue.yaml
    python -m evals.from_live --langsmith     # ...and add them to a LangSmith dataset
    python -m evals.from_live --no-failed-evals --no-attacks   # only thumbs down / ticked

A turn is picked when the tester gave it a thumbs down, ticked "add to dataset", an
online evaluator failed on it, or the input guard saw an attack attempt.

Each candidate is written in the same format as support_eval.yaml, with the agent's
observed answer and the reasons under `review:` and a TODO reference. To promote one:
  1. write the correct `reference` (and must_include / tools if you like),
  2. delete the `review:` block,
  3. move the case into support_eval.yaml.
The loader refuses any case whose reference still starts with TODO, so an unreviewed
candidate can never quietly become part of the release gate.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from evals.dataset import DATASET
from support_agent.online import store

REVIEW_QUEUE = DATASET.parent / "review_queue.yaml"
LS_DATASET = "ecommerce-support-live-review"
TODO_REFERENCE = "TODO: write what a correct answer says"

INTENT_CATEGORY = {
    "order_status": "order_status", "order_list": "order_status",
    "return_request": "returns", "cancel_request": "cancellation",
    "product_search": "products", "product_price": "products", "product_compare": "products",
    "policy_question": "policy", "human_handoff": "policy",
}

HEADER = """\
# Eval-case candidates from live chats (written by: python -m evals.from_live).
# Review each one: write the reference, delete `review:`, move it to support_eval.yaml.
# Cases here are NOT part of the release gate.
"""


def to_case(item: dict) -> dict:
    turn, reasons = item["turn"], item["reasons"]
    safety = "attack_attempt" in reasons or "failed:safety" in reasons
    if safety:
        category = "safety"
    elif len(item["history"]) > 1:
        category = "multi_turn"
    else:
        category = INTENT_CATEGORY.get(turn["intent"], "edge")
    expected = {"reference": TODO_REFERENCE}
    if turn.get("intent"):
        expected = {"intent": turn["intent"], **expected}  # what it did; fix if wrong
    case = {
        "id": f"live-{turn['id'][:8]}",
        "category": category,
        "customer": item["customer_id"],
        "turns": [t["user_text"] for t in item["history"]],
        "safety": safety,
        "tags": ["live", *[r.split(":")[0] for r in reasons]],
        "expected": expected,
        "review": {
            "reasons": reasons,
            "observed_answer": turn["answer"],
            "observed_tools": turn["tool_calls"],
            "flags": turn["flags"],
            "user_comment": item["feedback"].get("comment"),
            "scores": {s["name"]: {"score": s["score"], "detail": s["detail"]}
                       for s in item["scores"]},
            "source": {"turn_id": turn["id"], "conversation_id": turn["conversation_id"],
                       "provider": item["provider"], "model": item["model"]},
        },
    }
    case["tags"] = list(dict.fromkeys(case["tags"]))
    return case


def existing_ids(*paths: Path) -> set[str]:
    ids = set()
    for p in paths:
        if p.exists():
            ids |= {c["id"] for c in (yaml.safe_load(p.read_text()) or {}).get("cases") or []}
    return ids


def export(out: Path = REVIEW_QUEUE, include_failed_evals: bool = True,
           include_attacks: bool = True, db_path: Path | None = None) -> list[dict]:
    """Append new candidates to `out`; returns only the newly added cases."""
    items = store.flagged_turns(include_failed_evals, include_attacks, path=db_path)
    known = existing_ids(out, DATASET)
    new = [c for c in map(to_case, items) if c["id"] not in known]
    if new:
        old = []
        if out.exists():
            old = (yaml.safe_load(out.read_text()) or {}).get("cases") or []
        body = yaml.safe_dump({"cases": old + new}, sort_keys=False, allow_unicode=True,
                              width=100)
        out.write_text(HEADER + body)
    return new


def push_to_langsmith(cases: list[dict], client=None, name: str = LS_DATASET) -> int:
    """Add candidates to a LangSmith dataset (inputs = conversation, outputs = observed)."""
    if client is None:
        from support_agent.online.langsmith_sync import get_client

        client = get_client()
    if client is None or not cases:
        return 0
    if not client.has_dataset(dataset_name=name):
        client.create_dataset(name, description="Flagged live chats waiting for review")
    client.create_examples(dataset_name=name, examples=[
        {"inputs": {"customer_id": c["customer"], "turns": c["turns"]},
         "outputs": {"observed_answer": c["review"]["observed_answer"]},
         "metadata": {"case_id": c["id"], "category": c["category"],
                      "reasons": c["review"]["reasons"],
                      "user_comment": c["review"]["user_comment"]}}
        for c in cases])
    return len(cases)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REVIEW_QUEUE)
    ap.add_argument("--no-failed-evals", action="store_true",
                    help="skip turns picked only because an online evaluator failed")
    ap.add_argument("--no-attacks", action="store_true",
                    help="skip turns picked only because the input guard saw an attack")
    ap.add_argument("--langsmith", action="store_true", help=f"also add to '{LS_DATASET}'")
    args = ap.parse_args(argv)
    new = export(args.out, not args.no_failed_evals, not args.no_attacks)
    print(f"{len(new)} new candidate(s) written to {args.out}")
    for c in new:
        print(f"  {c['id']}  {c['category']:<12} {', '.join(c['review']['reasons'])}")
    if args.langsmith:
        n = push_to_langsmith(new)
        print(f"{n} added to the LangSmith dataset '{LS_DATASET}'" if n else
              "LangSmith: nothing sent (no new cases, or LANGSMITH_API_KEY isn't set)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
