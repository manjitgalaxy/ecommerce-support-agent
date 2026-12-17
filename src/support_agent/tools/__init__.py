"""LangChain tools. Each one is a thin, typed wrapper over db.repository / rag.store.

Order tools take customer_id as an argument, but the graph always fills it from the
authenticated session (state["customer_id"]), never from the model or the user.
"""

from support_agent.tools.orders import (
    check_cancellation,
    check_return_eligibility,
    get_order_status,
    list_my_orders,
)
from support_agent.tools.policy import search_policies
from support_agent.tools.products import compare_products, get_product_price, search_products

ALL_TOOLS = [
    get_order_status,
    list_my_orders,
    check_return_eligibility,
    check_cancellation,
    search_products,
    get_product_price,
    compare_products,
    search_policies,
]

__all__ = [t.name for t in ALL_TOOLS] + ["ALL_TOOLS"]
