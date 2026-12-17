from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

INTENTS = (
    "order_status",      # one order: where is it, when does it arrive
    "order_list",        # "show my orders"
    "return_request",    # can I return X / start a return / refund for an order
    "cancel_request",    # cancel an order
    "product_search",    # recommendations, "I need earbuds under $60"
    "product_price",     # price / stock of one product
    "product_compare",   # compare two or more products
    "policy_question",   # general store policy (shipping, warranty, returns rules...)
    "human_handoff",     # wants a person
    "greeting",          # hi / thanks / bye
    "off_topic",         # not about shopping with us
    "blocked",           # only a manipulation attempt, nothing legitimate to answer
)


class AgentState(TypedDict, total=False):
    # Conversation (persisted across turns by the checkpointer)
    messages: Annotated[list[AnyMessage], add_messages]
    customer_id: str                 # authenticated session user: the ONLY source of identity
    last_order_id: str | None        # carried over for follow-ups ("and when will it arrive?")
    last_product_ids: list[str]      # carried over for "how much is it?"

    # Per-turn fields (reset by the input guard every turn)
    intent: str
    entities: dict
    flags: list[str]                 # guardrail flags for this turn
    context: list[dict]              # tool results: [{"tool": name, "args": {...}, "result": {...}}]
    tool_calls: list[str]            # tool names called this turn, in order (for evals)
    answer: str
