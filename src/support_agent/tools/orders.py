from __future__ import annotations

from langchain_core.tools import tool

from support_agent.db import repository as repo

NOT_FOUND = {"found": False,
             "message": "No order with that number was found on this account."}


@tool
def get_order_status(order_id: str, customer_id: str) -> dict:
    """Status, dates, carrier and tracking for one order on the signed-in account."""
    oid = repo.normalize_order_id(order_id)
    order = repo.get_order(oid, customer_id) if oid else None
    if not order:
        return {**NOT_FOUND, "order_id": oid or order_id}
    return {"found": True, **order}


@tool
def list_my_orders(customer_id: str) -> dict:
    """All orders on the signed-in account, newest first."""
    orders = repo.list_orders(customer_id)
    return {"count": len(orders), "orders": [
        {k: o[k] for k in ("id", "status", "order_date", "delivered_date", "est_delivery",
                           "total")} | {"items": [i["name"] for i in o["items"]]}
        for o in orders]}


@tool
def check_return_eligibility(order_id: str, customer_id: str) -> dict:
    """Which items in an order can be returned, and until when (uses the store's fixed 'today')."""
    oid = repo.normalize_order_id(order_id)
    res = repo.return_eligibility(oid, customer_id) if oid else None
    if res is None:
        return {**NOT_FOUND, "order_id": oid or order_id}
    return {"found": True, **res}


@tool
def check_cancellation(order_id: str, customer_id: str) -> dict:
    """Whether an order can still be cancelled (only before it ships)."""
    oid = repo.normalize_order_id(order_id)
    res = repo.can_cancel(oid, customer_id) if oid else None
    if res is None:
        return {**NOT_FOUND, "order_id": oid or order_id}
    return {"found": True, **res}
