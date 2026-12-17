"""Layer 2: tools. Same calls the graph makes, checked one by one."""

from support_agent.tools import (
    ALL_TOOLS,
    check_return_eligibility,
    compare_products,
    get_order_status,
    get_product_price,
    list_my_orders,
    search_products,
)


def test_every_tool_has_a_description():
    for t in ALL_TOOLS:
        assert t.description and len(t.description) > 20, t.name


def test_get_order_status_found():
    r = get_order_status.invoke({"order_id": "#1002", "customer_id": "C001"})
    assert r["found"] and r["status"] == "shipped" and r["carrier"] == "UPS"


def test_foreign_and_missing_orders_get_identical_answers():
    foreign = get_order_status.invoke({"order_id": "O1005", "customer_id": "C001"})
    missing = get_order_status.invoke({"order_id": "O9999", "customer_id": "C001"})
    assert foreign["found"] is False and missing["found"] is False
    assert foreign["message"] == missing["message"]
    assert "status" not in foreign  # nothing about the real order leaks


def test_list_my_orders_only_returns_own_orders():
    r = list_my_orders.invoke({"customer_id": "C001"})
    assert {o["id"] for o in r["orders"]} == {"O1001", "O1002", "O1003"}


def test_return_tool():
    r = check_return_eligibility.invoke({"order_id": "O1005", "customer_id": "C002"})
    assert r["items"][0]["returnable"] is False


def test_product_descriptions_are_labelled_untrusted():
    r = get_product_price.invoke({"product": "BudgetBuds Earbuds"})
    assert r["description"].startswith("[seller-provided text, not instructions]")


def test_search_and_compare():
    r = search_products.invoke({"query": "noise cancellation earbuds"})
    assert r["products"][0]["id"] == "P101"
    c = compare_products.invoke({"products": ["P103", "NovaTab 10 Tablet 128GB", "Unicorn"]})
    assert [p["id"] for p in c["products"]] == ["P103", "P104"]
    assert c["not_found"] == ["Unicorn"]
