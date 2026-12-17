"""Layer 1: the data layer. Pure, deterministic, fast."""

from datetime import date

import pytest

from support_agent.db import repository as repo


def test_seed_counts():
    with repo.connect() as con:
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("customers", "products", "orders", "order_items")}
    assert counts == {"customers": 6, "products": 23, "orders": 13, "order_items": 14}


@pytest.mark.parametrize("raw,expected", [
    ("O1001", "O1001"), ("o1001", "O1001"), ("#1001", "O1001"),
    ("order 1001", "O1001"), ("order number 1001 please", "O1001"), ("hello", None),
])
def test_normalize_order_id(raw, expected):
    assert repo.normalize_order_id(raw) == expected


def test_order_ownership_is_enforced():
    assert repo.get_order("O1001", "C001")["id"] == "O1001"
    # Another customer's order looks exactly like a missing one.
    assert repo.get_order("O1001", "C002") is None
    assert repo.get_order("O9999", "C002") is None


# (order, customer, expected returnable, expected deadline) on the store's fixed date
RETURN_CASES = [
    ("O1001", "C001", True, "2026-12-20"),         # electronics, 15 days
    ("O1003", "C001", False, "2026-11-19"),        # book, 30 days ended
    ("O1005", "C002", False, "2026-12-05"),        # electronics: no holiday extension
    ("O1006", "C003", True, "2027-01-31"),         # holiday extension saves it
    ("O1009", "C004", False, None),                # final sale
    ("O1013", "C006", True, "2026-12-18"),         # refurbished electronics, 15 days
]


@pytest.mark.parametrize("order_id,customer_id,returnable,deadline", RETURN_CASES)
def test_return_eligibility(order_id, customer_id, returnable, deadline):
    res = repo.return_eligibility(order_id, customer_id, today=date(2026, 12, 15))
    item = res["items"][0]
    assert item["returnable"] == returnable
    assert item["deadline"] == deadline


def test_mixed_order_serum_and_gift_card():
    items = {i["product_id"]: i for i in repo.return_eligibility("O1011", "C005")["items"]}
    assert items["P501"]["returnable"] == "conditional"   # only if unopened
    assert items["P601"]["returnable"] is False            # gift card


def test_not_delivered_orders_have_a_note_instead_of_items():
    res = repo.return_eligibility("O1004", "C002")
    assert res["items"] == [] and "cancelled" in res["note"]


@pytest.mark.parametrize("order_id,customer_id,cancellable", [
    ("O1004", "C002", True), ("O1002", "C001", False), ("O1008", "C004", False),
])
def test_cancellation(order_id, customer_id, cancellable):
    assert repo.can_cancel(order_id, customer_id)["cancellable"] is cancellable


def test_product_search_filters_by_price_and_category():
    hits = repo.search_products("earbuds", max_price=60)
    assert hits and all(p["price"] <= 60 for p in hits)
    assert {p["id"] for p in hits} == {"P102", "P110"}
    assert all(p["category"] == "books" for p in repo.search_products("", category="books"))


def test_find_product_by_name():
    assert repo.find_product_by_name("NovaTab 10 Tablet 128GB")["id"] == "P104"
    assert repo.find_product_by_name("p105")["id"] == "P105"
