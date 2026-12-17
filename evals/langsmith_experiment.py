"""Log an eval run to LangSmith as an experiment (only used when LANGSMITH_API_KEY is set).

How it works:
1. The dataset is uploaded once under a name that includes a hash of its contents, so
   editing the YAML creates a new dataset version instead of silently mixing results.
2. langsmith.evaluate() calls our target for each selected example. The target runs the
   agent (its trace is nested under the experiment) and scores it with the same graders
   the local run uses. LangSmith evaluators just read those scores, so the LLM judge
   runs once per case, not twice.
3. In the LangSmith UI open Datasets > <dataset> > Experiments to compare runs side by
   side (e.g. two models, or before/after a prompt change).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from evals.dataset import DATASET, Case
from support_agent.config import get_settings


def _dataset_name() -> str:
    digest = hashlib.sha256(DATASET.read_bytes()).hexdigest()[:8]
    return f"ecommerce-support-evals-{digest}"


def _ensure_dataset(client, all_cases: list[Case]) -> str:
    name = _dataset_name()
    if not client.has_dataset(dataset_name=name):
        client.create_dataset(name, description="ShopNest support agent eval cases")
        client.create_examples(dataset_name=name, examples=[
            {"inputs": {"case_id": c.id, "customer": c.customer, "turns": c.turns},
             "outputs": c.expected,
             "metadata": {"case_id": c.id, "category": c.category, "safety": c.safety,
                          "tags": c.tags}}
            for c in all_cases])
    return name


def run_as_experiment(cases: list[Case], run_all: Callable[[], list[dict]], meta: dict):
    from langsmith import Client, evaluate

    from evals.dataset import load_cases
    from evals.run import run_case  # noqa: F401 - imported for clarity of the flow

    client = Client()
    name = _ensure_dataset(client, load_cases())
    selected = {c.id for c in cases}
    examples = [ex for ex in client.list_examples(dataset_name=name)
                if ex.metadata.get("case_id") in selected]

    # Run everything locally first (one pass), then hand the results to LangSmith.
    results = {r["id"]: r for r in run_all()}

    def target(inputs: dict) -> dict:
        r = results[inputs["case_id"]]
        return {"answer": r["turns"][-1]["answer"] if r["turns"] else "",
                "turns": r["turns"], "checks": r["checks"], "passed": r["passed"]}

    def make_evaluator(key: str):
        def _ev(outputs: dict) -> dict:
            c = outputs["checks"].get(key)
            if c is None:
                return {"key": key, "score": None, "comment": "not checked"}
            return {"key": key, "score": int(c["pass"]), "comment": str(c["detail"])[:500]}
        _ev.__name__ = key
        return _ev

    def overall(outputs: dict) -> dict:
        return {"key": "passed", "score": int(outputs["passed"])}

    keys = ["intent", "tools", "must_include", "must_not_include", "judge", "error"]
    evaluate(
        target,
        data=examples,
        evaluators=[overall, *[make_evaluator(k) for k in keys]],
        experiment_prefix=f"{meta['model'].replace(':', '-')}",
        metadata={**meta, "dataset_file_hash": name.rsplit("-", 1)[-1],
                  "embeddings": get_settings().embeddings},
        max_concurrency=4,
    )
    print(f"Logged experiment to LangSmith dataset {name!r}: {json.dumps(meta)}")
    return list(results.values())
