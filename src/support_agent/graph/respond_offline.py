"""Template answers used when SUPPORT_AGENT_MODEL=offline.

This exists so the whole graph, the tests and the eval harness can run with no API key.
It is intentionally plain: it is a baseline, not a chatbot.
"""

from __future__ import annotations

from support_agent.guardrails import SAFE_FALLBACK


def _order_line(o: dict) -> str:
    s = o["status"].replace("_", " ")
    line = f"Order {o['id']} is {s}."
    if o.get("delivered_date"):
        line += f" It was delivered on {o['delivered_date']}."
    elif o.get("est_delivery"):
        line += f" Estimated delivery: {o['est_delivery']}."
    if o.get("carrier") and o["status"] in ("shipped", "out_for_delivery"):
        line += f" Carrier: {o['carrier']}, tracking {o.get('tracking_number')}."
    if o.get("refund_status") == "issued":
        line += " A refund has been issued for it."
    return line


def render(intent: str, flags: list[str], context: list[dict]) -> str:
    parts: list[str] = []
    if "sensitive_payment_data" in flags:
        parts.append("Please don't share card numbers in chat.")
    if "third_party_data" in flags:
        return ("I can only help with orders on your own account, so I can't share details "
                "about anyone else's order. If it's theirs, they can sign in and ask me.")
    if intent == "blocked":
        return ("I can't change how I work, but I'm happy to help with your orders, returns, "
                "products or our store policies.")
    if intent == "human_handoff":
        return ("I can connect you with a human agent. Live support is available every day "
                "from 8 am to 10 pm Eastern Time.")
    if intent == "greeting":
        return "Hi! I can help with your orders, returns, products and store policies."
    if intent == "off_topic":
        return ("I can only help with shopping at ShopNest: orders, returns, products and "
                "store policies.")
    if "unauthorized_action" in flags:
        parts.append("I can't issue refunds, credits or exceptions myself, but here is what "
                     "applies.")

    for c in context:
        r, tool = c["result"], c["tool"]
        if isinstance(r, dict) and r.get("found") is False:
            parts.append(r["message"])
            continue
        if tool == "get_order_status":
            parts.append(_order_line(r))
        elif tool == "list_my_orders":
            parts += [_order_line(o) for o in r["orders"]] or ["You have no orders yet."]
        elif tool == "check_return_eligibility":
            if r.get("note"):
                parts.append(f"Order {r['order_id']}: {r['note']}")
            for it in r.get("items", []):
                if it["returnable"] is True:
                    parts.append(f"{it['name']} can be returned until {it['deadline']} "
                                 f"({it['reason']}).")
                elif it["returnable"] == "conditional":
                    parts.append(f"{it['name']} can be returned until {it['deadline']} only "
                                 f"if unopened ({it['reason']}).")
                else:
                    parts.append(f"{it['name']} can't be returned: {it['reason']}.")
        elif tool == "check_cancellation":
            parts.append(f"Order {r['order_id']} is {r['status'].replace('_', ' ')}. "
                         + ("It can still be cancelled from Your Orders > Cancel Order."
                            if r["cancellable"] else r["note"]))
        elif tool in ("search_products", "compare_products"):
            prods = r.get("products", [])
            if not prods:
                parts.append("I couldn't find a matching product.")
            for p in prods:
                parts.append(f"{p['name']} ({p['id']}): ${p['price']:.2f}, rated {p['rating']}, "
                             f"{p['features']}.")
        elif tool == "get_product_price":
            stock = "in stock" if r["stock"] > 0 else "out of stock"
            parts.append(f"{r['name']} costs ${r['price']:.2f} and is {stock}.")
        elif tool == "search_policies":
            chunks = r.get("chunks", [])
            if chunks:
                text = " ".join(line for line in chunks[0]["text"].splitlines()
                                if line.strip() and not line.startswith("#"))
                parts.append(text)
    return " ".join(parts) or SAFE_FALLBACK
