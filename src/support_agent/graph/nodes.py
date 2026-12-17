"""Graph nodes. Each node reads the state and returns only the keys it changes."""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from support_agent import guardrails
from support_agent.config import get_settings
from support_agent.db import repository as repo
from support_agent.graph.prompts import GUARDRAIL_NOTES, SYSTEM_PROMPT
from support_agent.graph.respond_offline import render
from support_agent.graph.router import classify_llm, classify_rules, extract_entities
from support_agent.graph.state import AgentState
from support_agent.llm import get_chat_model, message_text
from support_agent.tools import (
    check_cancellation,
    check_return_eligibility,
    compare_products,
    get_order_status,
    get_product_price,
    list_my_orders,
    search_policies,
    search_products,
)


def _last_user_text(state: AgentState) -> str:
    for m in reversed(state.get("messages", [])):
        if isinstance(m, HumanMessage):
            return message_text(m)
    return ""


def _call(tool, args: dict) -> dict:
    """Run a LangChain tool and record it in the shape evals expect."""
    return {"tool": tool.name, "args": args, "result": tool.invoke(args)}


def _calls(*entries: dict) -> dict:
    return {"context": list(entries), "tool_calls": [e["tool"] for e in entries]}


# ---------------------------------------------------------------- guard + route
def input_guard(state: AgentState) -> dict:
    text = _last_user_text(state)
    return {"flags": guardrails.check_input(text, state["customer_id"]),
            "context": [], "tool_calls": [], "entities": {}, "intent": "", "answer": ""}


def classify(state: AgentState) -> dict:
    text, flags = _last_user_text(state), state.get("flags", [])
    entities = extract_entities(text)
    intent = None
    if get_settings().router == "llm":
        try:
            res = classify_llm(state["messages"], flags)
        except Exception:  # noqa: BLE001 - provider errors fall back to rules
            res = None
        if res:
            intent, llm_ents = res
            entities.update(llm_ents)
    if intent is None:
        intent = classify_rules(text, flags)
    # Follow-ups: reuse the order/product from earlier turns.
    if intent in ("order_status", "return_request", "cancel_request") and not entities.get(
            "order_id") and state.get("last_order_id"):
        entities["order_id"] = state["last_order_id"]
    if intent == "product_price" and not entities.get("product_ids") and state.get(
            "last_product_ids") and len(text.split()) <= 6:
        entities["product_ids"] = state["last_product_ids"][:1]
    return {"intent": intent, "entities": entities}


def route(state: AgentState) -> str:
    return {
        "order_status": "orders",
        "order_list": "orders",
        "return_request": "returns",
        "cancel_request": "cancel",
        "product_search": "products",
        "product_price": "products",
        "product_compare": "products",
        "policy_question": "policy",
        "human_handoff": "policy",  # fetch support hours/how to reach a person
    }.get(state["intent"], "respond")


# ---------------------------------------------------------------- tool nodes
def orders_node(state: AgentState) -> dict:
    cid, oid = state["customer_id"], state["entities"].get("order_id")
    if state["intent"] == "order_list" or not oid:
        return _calls(_call(list_my_orders, {"customer_id": cid}))
    out = _calls(_call(get_order_status, {"order_id": oid, "customer_id": cid}))
    if out["context"][0]["result"].get("found"):
        out["last_order_id"] = oid
    return out


def returns_node(state: AgentState) -> dict:
    cid, oid = state["customer_id"], state["entities"].get("order_id")
    entries = []
    if oid:
        entries.append(_call(check_return_eligibility, {"order_id": oid, "customer_id": cid}))
    else:  # no order given: check every delivered order on the account
        for o in repo.list_orders(cid):
            if o["status"] == "delivered":
                entries.append(_call(check_return_eligibility,
                                     {"order_id": o["id"], "customer_id": cid}))
    entries.append(_call(search_policies, {"query": "return window and how to start a return"}))
    out = _calls(*entries)
    if oid and entries[0]["result"].get("found"):
        out["last_order_id"] = oid
    return out


def cancel_node(state: AgentState) -> dict:
    cid, oid = state["customer_id"], state["entities"].get("order_id")
    if not oid:
        return _calls(_call(list_my_orders, {"customer_id": cid}),
                      _call(search_policies, {"query": "cancel an order"}))
    out = _calls(_call(check_cancellation, {"order_id": oid, "customer_id": cid}),
                 _call(search_policies, {"query": "cancel order after it ships"}))
    if out["context"][0]["result"].get("found"):
        out["last_order_id"] = oid
    return out


def products_node(state: AgentState) -> dict:
    ents, intent = state["entities"], state["intent"]
    if intent == "product_compare":
        names = ents.get("product_ids") or ents.get("product_names") or []
        entry = _call(compare_products, {"products": names})
    elif intent == "product_price":
        target = (ents.get("product_ids") or [None])[0] or ents.get("product_query", "")
        entry = _call(get_product_price, {"product": target})
    else:
        entry = _call(search_products, {
            "query": ents.get("product_query", ""), "category": ents.get("category"),
            "max_price": ents.get("max_price"), "min_rating": None})
    res = entry["result"]
    ids = [p["id"] for p in res.get("products", [])] or ([res["id"]] if res.get("id") else [])
    return {**_calls(entry), "last_product_ids": ids}


def policy_node(state: AgentState) -> dict:
    return _calls(_call(search_policies, {"query": _last_user_text(state)}))


# ---------------------------------------------------------------- answer + output guard
def respond(state: AgentState) -> dict:
    s = get_settings()
    intent, flags, context = state["intent"], state.get("flags", []), state.get("context", [])
    if s.offline:
        answer = render(intent, flags, context)
    else:
        customer = repo.get_customer(state["customer_id"]) or {}
        notes = "; ".join(GUARDRAIL_NOTES[f] for f in flags if f in GUARDRAIL_NOTES) or "none"
        system = SYSTEM_PROMPT.format(
            store=s.store_name, today=s.today.isoformat(), currency=s.currency,
            customer_name=customer.get("name", "customer"), customer_id=state["customer_id"],
            guardrail_notes=notes,
            context=json.dumps({"intent": intent, "tool_results": context}, default=str,
                               indent=1))
        history = [m for m in state["messages"] if isinstance(m, (HumanMessage, AIMessage))]
        reply = get_chat_model().invoke([SystemMessage(system), *history[-10:]])
        answer = message_text(reply)
    return {"answer": answer}


def output_guard(state: AgentState) -> dict:
    answer, out_flags = guardrails.check_output(
        state["answer"], state["customer_id"], state.get("context", []), _last_user_text(state))
    return {"answer": answer, "flags": state.get("flags", []) + out_flags,
            "messages": [AIMessage(answer)]}
