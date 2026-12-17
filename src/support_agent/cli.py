"""Chat with the agent in your terminal.

    support-agent --customer C001
    SUPPORT_AGENT_MODEL=offline support-agent      # no API key needed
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
