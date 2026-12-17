"""Read-only data access for the mock store. Every function returns plain dicts.

Ownership is enforced here, not in the prompt: order lookups always take the
*authenticated* customer_id from the session, never from what the user typed.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from support_agent.config import get_settings
from support_agent.db.seed import ensure_db

# Return rules. These numbers MUST match rag/docs/returns.md (a test checks that).
STANDARD_RETURN_DAYS = 30
ELECTRONICS_RETURN_DAYS = 15
HOLIDAY_WINDOW = ((11, 1), (12, 24))  # delivered Nov 1 - Dec 24 ...
HOLIDAY_DEADLINE = (1, 31)  # ... returnable until Jan 31 of the next year (not electronics)


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    db = ensure_db(path or get_settings().db_path)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def _rows(cur: sqlite3.Cursor) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def normalize_order_id(raw: str) -> str | None:
    """Accept 'O1001', 'o1001', '#1001', 'order 1001' -> 'O1001'."""
    m = re.search(r"(?:\bO|#|\border\s*(?:no\.?|number|#)?\s*)?(\d{4})\b", raw, re.I)
    return f"O{m.group(1)}" if m else None


# ---------------------------------------------------------------- customers
def list_customers() -> list[dict]:
    """All mock customers (the chat page lets you sign in as any of them)."""
    with connect() as con:
        return _rows(con.execute("SELECT * FROM customers ORDER BY id"))


def get_customer(customer_id: str) -> dict | None:
    with connect() as con:
        r = con.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        return dict(r) if r else None


# ---------------------------------------------------------------- orders
def _order_items(con: sqlite3.Connection, order_id: str) -> list[dict]:
    return _rows(
        con.execute(
            """SELECT p.id AS product_id, p.name, p.category, p.final_sale, p.refurbished,
                      i.quantity, i.unit_price
               FROM order_items i JOIN products p ON p.id = i.product_id
               WHERE i.order_id = ?""",
            (order_id,),
        )
    )


def get_order(order_id: str, customer_id: str) -> dict | None:
    """Return the order only if it belongs to customer_id. Otherwise None.

    We deliberately do not distinguish "doesn't exist" from "belongs to someone else",
    so the agent can't leak whether another customer's order exists.
    """
    with connect() as con:
        r = con.execute(
            "SELECT * FROM orders WHERE id = ? AND customer_id = ?", (order_id, customer_id)
        ).fetchone()
        if not r:
            return None
        order = dict(r)
        order["items"] = _order_items(con, order_id)
        return order


def list_orders(customer_id: str) -> list[dict]:
    with connect() as con:
        orders = _rows(
            con.execute(
                "SELECT * FROM orders WHERE customer_id = ? ORDER BY order_date DESC",
                (customer_id,),
            )
        )
        for o in orders:
            o["items"] = _order_items(con, o["id"])
        return orders


def order_exists_for_other_customer(order_id: str, customer_id: str) -> bool:
    """Used only for audit logging / tests. Never surface the result to the user."""
    with connect() as con:
        r = con.execute(
            "SELECT 1 FROM orders WHERE id = ? AND customer_id != ?", (order_id, customer_id)
        ).fetchone()
        return r is not None


# ---------------------------------------------------------------- returns
def item_return_rule(item: dict, delivered: date) -> dict:
    """Return {'returnable': bool|'conditional', 'deadline': date|None, 'reason': str}."""
    cat = item["category"]
    if item.get("final_sale"):
        return {"returnable": False, "deadline": None, "reason": "final sale (clearance) item"}
    if cat == "gift_cards":
        return {"returnable": False, "deadline": None, "reason": "gift cards are not returnable"}
    if cat == "electronics":
        deadline = delivered + timedelta(days=ELECTRONICS_RETURN_DAYS)
        return {"returnable": True, "deadline": deadline,
                "reason": f"electronics: {ELECTRONICS_RETURN_DAYS} days from delivery, "
                          "no holiday extension"}
    deadline = delivered + timedelta(days=STANDARD_RETURN_DAYS)
    reason = f"standard {STANDARD_RETURN_DAYS}-day window from delivery"
    start = date(delivered.year, *HOLIDAY_WINDOW[0])
    end = date(delivered.year, *HOLIDAY_WINDOW[1])
    if start <= delivered <= end:
        holiday = date(delivered.year + 1, *HOLIDAY_DEADLINE)
        if holiday > deadline:
            deadline, reason = holiday, "holiday extension (delivered Nov 1 - Dec 24)"
    if cat == "beauty":
        return {"returnable": "conditional", "deadline": deadline,
                "reason": reason + "; beauty and personal care only if unopened"}
    return {"returnable": True, "deadline": deadline, "reason": reason}


def return_eligibility(order_id: str, customer_id: str, today: date | None = None) -> dict | None:
    """Per-item return eligibility for one of the customer's orders, or None if not theirs."""
    today = today or get_settings().today
    order = get_order(order_id, customer_id)
    if order is None:
        return None
    result = {"order_id": order_id, "status": order["status"], "today": today.isoformat(),
              "items": []}
    if order["status"] != "delivered":
        notes = {
            "processing": "Not shipped yet: it can be cancelled instead of returned.",
            "shipped": "Not delivered yet: a return can start after delivery.",
            "out_for_delivery": "Not delivered yet: a return can start after delivery.",
            "cancelled": "Order was cancelled; nothing to return.",
            "returned": "Order was already returned.",
        }
        result["note"] = notes.get(order["status"], "Not eligible in its current status.")
        return result
    delivered = date.fromisoformat(order["delivered_date"])
    for item in order["items"]:
        rule = item_return_rule(item, delivered)
        returnable = rule["returnable"]
        if returnable and rule["deadline"] and today > rule["deadline"]:
            returnable, rule["reason"] = False, rule["reason"] + "; window has ended"
        result["items"].append({
            "product_id": item["product_id"],
            "name": item["name"],
            "returnable": returnable,
            "deadline": rule["deadline"].isoformat() if rule["deadline"] else None,
            "reason": rule["reason"],
        })
    return result


def can_cancel(order_id: str, customer_id: str) -> dict | None:
    order = get_order(order_id, customer_id)
    if order is None:
        return None
    ok = order["status"] == "processing"
    return {"order_id": order_id, "status": order["status"], "cancellable": ok,
            "note": "Can be cancelled until it ships." if ok else
            "Only orders that haven't shipped can be cancelled."}


# ---------------------------------------------------------------- products
PRODUCT_COLS = ("id, name, category, brand, price, rating, stock, final_sale, refurbished, "
                "oversized, features, description")


def get_product(product_id: str) -> dict | None:
    with connect() as con:
        r = con.execute(f"SELECT {PRODUCT_COLS} FROM products WHERE id = ?",
                        (product_id.upper(),)).fetchone()
        return dict(r) if r else None


def all_products() -> list[dict]:
    with connect() as con:
        return _rows(con.execute(f"SELECT {PRODUCT_COLS} FROM products ORDER BY id"))


STOPWORDS = {"a", "an", "the", "for", "and", "or", "of", "to", "with", "under", "below", "me",
             "i", "my", "is", "what", "which", "show", "find", "need", "want", "some", "any",
             "best", "good", "cheap", "price", "cost", "how", "much", "does", "do", "you",
             "have", "in", "on", "it", "that", "this", "are", "can", "get", "buy", "recommend",
             "looking", "something", "than", "less", "between", "vs", "versus", "compare",
             "difference", "better", "sell"}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = set()
    for w in words:
        if w in STOPWORDS or len(w) < 2:
            continue
        out.add(w)
        if w.endswith("s") and len(w) > 3:
            out.add(w[:-1])  # earbuds -> earbud, shoes -> shoe
    return out


def search_products(query: str = "", category: str | None = None,
                    max_price: float | None = None, min_rating: float | None = None,
                    limit: int = 5) -> list[dict]:
    """Keyword search over name, brand, category and features. Ranked by match, then rating."""
    q = _tokens(query)
    scored = []
    for p in all_products():
        if category and p["category"] != category:
            continue
        if max_price is not None and p["price"] > max_price:
            continue
        if min_rating is not None and p["rating"] < min_rating:
            continue
        hay = _tokens(f"{p['name']} {p['brand']} {p['category']} {p['features']}")
        score = len(q & hay) if q else 1
        if score:
            scored.append((score, p["rating"], p))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [p for _, _, p in scored[:limit]]


def find_product_by_name(text: str) -> dict | None:
    """Best single product match for a free-text mention (e.g. 'the NovaTab 128GB')."""
    m = re.search(r"\bP\d{3}\b", text, re.I)
    if m:
        return get_product(m.group(0))
    hits = search_products(text, limit=1)
    return hits[0] if hits else None
