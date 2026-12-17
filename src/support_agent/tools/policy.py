from __future__ import annotations

from langchain_core.tools import tool

from support_agent.rag.store import retrieve


@tool
def search_policies(query: str) -> dict:
    """Search ShopNest's policy documents (returns, refunds, shipping, cancellation, warranty)."""
    docs = retrieve(query)
    return {"chunks": [{"source": d.metadata.get("source"), "section": d.metadata.get("section"),
                        "text": d.page_content} for d in docs]}
