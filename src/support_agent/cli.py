"""Chat with the agent in your terminal.

    support-agent --customer C001                  # provider from LLM_PROVIDER (.env)
    LLM_PROVIDER=anthropic support-agent           # hosted Claude for this run
    LLM_PROVIDER=offline support-agent             # no LLM needed
"""

from __future__ import annotations

import argparse

from support_agent.config import get_settings
from support_agent.db import repository as repo
from support_agent.graph.build import build_graph, new_thread_id, run_turn


def main() -> None:
    ap = argparse.ArgumentParser(description="ShopNest support agent")
    ap.add_argument("--customer", default="C001", help="signed-in customer id (C001-C006)")
    ap.add_argument("--debug", action="store_true", help="show intent, tools and flags")
    args = ap.parse_args()

    customer = repo.get_customer(args.customer)
    if not customer:
        raise SystemExit(f"Unknown customer {args.customer}")
    s = get_settings()
    if not s.offline:
        from support_agent.llm import check_model

        ok, msg = check_model(s.agent_model)
        if not ok:
            raise SystemExit(f"Can't use {s.agent_model}: {msg}")
        print(f"Using {msg}")
    print(f"Signed in as {customer['name']} ({args.customer}). Model: {s.agent_model}. "
          f"Router: {s.router}. Type 'quit' to exit.\n")
    graph, thread = build_graph(), new_thread_id()
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"quit", "exit"}:
            break
        if not text:
            continue
        state = run_turn(graph, args.customer, text, thread)
        print(f"bot> {state['answer']}\n")
        if args.debug:
            print(f"     intent={state['intent']} tools={state['tool_calls']} "
                  f"flags={state['flags']}\n")


if __name__ == "__main__":
    main()
