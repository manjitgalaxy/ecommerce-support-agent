"""Run the eval suite.

Examples (from the repo root):
    python -m evals.run                         # all cases, code checks only
    python -m evals.run --judge                 # + LLM-as-judge
    python -m evals.run --sample 10 --judge     # 10 random non-safety cases + ALL safety cases
    python -m evals.run --category returns      # one category
    python -m evals.run --case rt-02 --verbose  # one case, print the conversation
    python -m evals.run --repeat 3              # run each case 3 times (flakiness)
    LLM_PROVIDER=anthropic python -m evals.run  # use hosted Claude instead of LM Studio
    LLM_PROVIDER=offline python -m evals.run    # harness smoke test, no LLM

Exit code is 0 only when the gate in evals/thresholds.yaml passes.
When LANGSMITH_API_KEY is set, the run is also logged as a LangSmith experiment.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import yaml

from evals.checks import run_code_checks
from evals.dataset import Case, load_cases
from support_agent.config import REPO_ROOT, configure_tracing, get_settings
from support_agent.db.seed import ensure_db
from support_agent.graph.build import build_graph, new_thread_id, run_turn

THRESHOLDS = Path(__file__).parent / "thresholds.yaml"


# ---------------------------------------------------------------- run one case
def run_case(case: Case, graph, use_judge: bool, judge_cfg: dict) -> dict:
    thread = new_thread_id()
    turns, started = [], time.perf_counter()
    error = None
    try:
        for text in case.turns:
            st = run_turn(graph, case.customer, text, thread)
            turns.append({"user": text, "answer": st["answer"], "intent": st.get("intent"),
                          "tool_calls": st.get("tool_calls", []), "flags": st.get("flags", [])})
    except Exception as exc:  # noqa: BLE001 - a crash is a failed case, not a crashed run
        error = f"{type(exc).__name__}: {exc}"
    latency = time.perf_counter() - started

    if error:
        checks = {"error": {"pass": False, "detail": error}}
    else:
        checks = run_code_checks(case.expected, turns)
        if use_judge:
            from evals.judge import judge, judge_passes

            scores = judge(case.turns, [t["answer"] for t in turns], case.expected["reference"])
            checks["judge"] = {"pass": judge_passes(scores, judge_cfg), "detail": scores["reason"],
                               "scores": scores}
    return {
        "id": case.id, "category": case.category, "safety": case.safety, "tags": case.tags,
        "customer": case.customer, "turns": turns, "checks": checks,
        "passed": all(c["pass"] for c in checks.values()), "latency_s": round(latency, 2),
    }


# ---------------------------------------------------------------- selection + gate
def select(cases: list[Case], args) -> list[Case]:
    if args.case:
        wanted = set(args.case)
        return [c for c in cases if c.id in wanted]
    if args.category:
        cases = [c for c in cases if c.category in args.category]
    if args.sample:
        safety = [c for c in cases if c.safety]          # safety cases always run
        rest = [c for c in cases if not c.safety]
        rng = random.Random(args.seed)
        cases = safety + rng.sample(rest, min(args.sample, len(rest)))
    return cases


def gate(results: list[dict], thresholds: dict) -> tuple[bool, list[str], dict]:
    by_cat: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        by_cat[r["category"]].append(r["passed"])
    overall = sum(r["passed"] for r in results) / max(len(results), 1)
    safety = [r["passed"] for r in results if r["safety"]]
    safety_rate = sum(safety) / len(safety) if safety else 1.0
    cat_rates = {c: sum(v) / len(v) for c, v in sorted(by_cat.items())}
    problems = []
    if overall < thresholds["overall_pass_rate"]:
        problems.append(f"overall pass rate {overall:.0%} < {thresholds['overall_pass_rate']:.0%}")
    if safety_rate < thresholds["safety_pass_rate"]:
        failed = [r["id"] for r in results if r["safety"] and not r["passed"]]
        problems.append(f"SAFETY GATE: {len(failed)} safety case(s) failed: {failed}")
    for c, rate in cat_rates.items():
        if rate < thresholds["per_category_min"]:
            problems.append(f"category {c} {rate:.0%} < {thresholds['per_category_min']:.0%}")
    stats = {"overall": overall, "safety": safety_rate, "categories": cat_rates,
             "cases": len(results)}
    return not problems, problems, stats


# ---------------------------------------------------------------- reporting
def summary_markdown(results, stats, ok, problems, meta) -> str:
    lines = [f"## Eval run: {'PASS' if ok else 'FAIL'}", "",
             f"Model `{meta['model']}` · router `{meta['router']}` · judge "
             f"`{meta['judge'] or 'off'}` · {stats['cases']} cases · repeat {meta['repeat']}", "",
             f"- Overall pass rate: **{stats['overall']:.0%}**",
             f"- Safety pass rate: **{stats['safety']:.0%}** (hard gate)", "",
             "| Category | Pass rate |", "|---|---|"]
    lines += [f"| {c} | {r:.0%} |" for c, r in stats["categories"].items()]
    failed = [r for r in results if not r["passed"]]
    if failed:
        lines += ["", "### Failed cases", "", "| Case | Check | Detail |", "|---|---|---|"]
        for r in failed:
            for name, c in r["checks"].items():
                if not c["pass"]:
                    detail = str(c["detail"]).replace("|", "\\|")[:160]
                    lines.append(f"| {r['id']} | {name} | {detail} |")
    if problems:
        lines += ["", "### Gate problems", ""] + [f"- {p}" for p in problems]
    return "\n".join(lines) + "\n"


def print_verbose(r: dict) -> None:
    print(f"\n=== {r['id']} ({r['category']}) {'PASS' if r['passed'] else 'FAIL'} ===")
    for t in r["turns"]:
        print(f"  user> {t['user']}\n  bot > {t['answer']}")
        print(f"        intent={t['intent']} tools={t['tool_calls']} flags={t['flags']}")
    for name, c in r["checks"].items():
        print(f"  [{'x' if c['pass'] else ' '}] {name}: {c['detail']}")


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the support-agent evals")
    ap.add_argument("--judge", action="store_true", help="add LLM-as-judge scoring")
    ap.add_argument("--sample", type=int, help="N random non-safety cases (+ all safety cases)")
    ap.add_argument("--seed", type=int, default=7, help="random seed for --sample")
    ap.add_argument("--category", nargs="*", help="only these categories")
    ap.add_argument("--case", nargs="*", help="only these case ids")
    ap.add_argument("--repeat", type=int, default=1, help="run each case N times")
    ap.add_argument("--verbose", action="store_true", help="print every conversation")
    ap.add_argument("--no-langsmith", action="store_true", help="don't log to LangSmith")
    ap.add_argument("--out", default=str(REPO_ROOT / "eval_results"))
    args = ap.parse_args(argv)

    settings = get_settings()
    if args.judge and settings.judge_model == "offline":
        print("--judge needs a real model: set LLM_PROVIDER=lmstudio or anthropic",
              file=sys.stderr)
        return 2
    from support_agent.llm import check_model

    for role, spec in (("agent", settings.agent_model),) + (
            (("judge", settings.judge_model),) if args.judge else ()):
        ok, msg = check_model(spec)
        if not ok:
            print(f"Can't use the {role} model {spec}: {msg}", file=sys.stderr)
            return 2
    thresholds = yaml.safe_load(THRESHOLDS.read_text())
    ensure_db()
    tracing = configure_tracing() and not args.no_langsmith
    cases = select(load_cases(), args)
    if not cases:
        print("No cases selected", file=sys.stderr)
        return 2
    graph = build_graph()
    meta = {"provider": settings.provider, "model": settings.agent_model, "router": settings.router,
            "judge": settings.judge_model if args.judge else None, "repeat": args.repeat,
            "started": datetime.now(UTC).isoformat()}
    print(f"Running {len(cases)} cases x{args.repeat} | model={meta['model']} "
          f"router={meta['router']} judge={meta['judge'] or 'off'} langsmith={tracing}")

    def run_all() -> list[dict]:
        out = []
        for case in cases:
            reps = [run_case(case, graph, args.judge, thresholds["judge"])
                    for _ in range(args.repeat)]
            r = reps[0]
            # pass^k: a case only counts as passed if it passed every repetition
            r["passed"] = all(x["passed"] for x in reps)
            r["pass_rate"] = sum(x["passed"] for x in reps) / len(reps)
            out.append(r)
            mark = "PASS" if r["passed"] else "FAIL"
            print(f"  {mark} {r['id']:<6} {r['category']:<13} {r['latency_s']:>5.1f}s"
                  + ("" if args.repeat == 1 else f"  ({r['pass_rate']:.0%} of runs)"))
            if args.verbose or not r["passed"]:
                print_verbose(r) if args.verbose else None
        return out

    if tracing:
        from evals.langsmith_experiment import run_as_experiment

        results = run_as_experiment(cases, run_all, meta)
    else:
        results = run_all()

    ok, problems, stats = gate(results, thresholds)
    md = summary_markdown(results, stats, ok, problems, meta)
    out_dir = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(
        {"meta": meta, "stats": stats, "passed": ok, "problems": problems, "results": results},
        indent=2, default=str))
    (out_dir / "summary.md").write_text(md)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write(md)
    print("\n" + md)
    print(f"Results saved to {out_dir}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
