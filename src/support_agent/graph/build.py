"""Assemble the LangGraph. This is the file to read first.

    input_guard -> classify --(route)--> orders | returns | cancel | products | policy
                                    \\-> respond (greeting, off_topic, handoff, blocked)
    every tool node -> respond -> output_guard -> END
"""

from __future__ import annotations

import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from support_agent.config import configure_tracing
from support_agent.graph import nodes
from support_agent.graph.state import AgentState

TOOL_NODES = {
    "orders": nodes.orders_node,
    "returns": nodes.returns_node,
    "cancel": nodes.cancel_node,
    "products": nodes.products_node,
    "policy": nodes.policy_node,
}


def build_graph(checkpointer=None):
    configure_tracing()
    g = StateGraph(AgentState)
    g.add_node("input_guard", nodes.input_guard)
    g.add_node("classify", nodes.classify)
    for name, fn in TOOL_NODES.items():
        g.add_node(name, fn)
        g.add_edge(name, "respond")
    g.add_node("respond", nodes.respond)
    g.add_node("output_guard", nodes.output_guard)

    g.add_edge(START, "input_guard")
    g.add_edge("input_guard", "classify")
    g.add_conditional_edges("classify", nodes.route, [*TOOL_NODES, "respond"])
    g.add_edge("respond", "output_guard")
    g.add_edge("output_guard", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


def new_thread_id() -> str:
    return uuid.uuid4().hex


def run_turn(graph, customer_id: str, text: str, thread_id: str,
             run_id: uuid.UUID | None = None, metadata: dict | None = None) -> dict:
    """Send one user message and return the final state for that turn.

    run_id: give the turn a known id so feedback can be attached to its LangSmith trace.
    """
    config = {"configurable": {"thread_id": thread_id},
              "metadata": {"customer_id": customer_id, **(metadata or {})}}
    if run_id is not None:
        config["run_id"] = run_id
    return graph.invoke({"messages": [HumanMessage(text)], "customer_id": customer_id},
                        config=config)
