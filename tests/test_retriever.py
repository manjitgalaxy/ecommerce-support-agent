"""Layer 2b: the retriever, measured like a search engine.

Each case says which policy section must come back for a question. We check two
classic retrieval metrics over the whole set:
  - hit rate @k: the right section is anywhere in the top k results
  - MRR (mean reciprocal rank): 1 if it's first, 1/2 if second, ...
Some questions are written to tempt the wrong chunk (headphones are electronics,
so the 15-day section must win over the 30-day one).
"""

import pytest

from support_agent.rag.store import load_chunks, retrieve

CASES = [
    ("How long do I have to return headphones?", "returns.md", "Electronics return window"),
    ("Can I return a gift card?", "returns.md", "Items that cannot be returned"),
    ("I bought a sweater in November, is there a holiday return deadline?",
     "returns.md", "Holiday return extension"),
    ("Who pays for return shipping?", "returns.md", "Return shipping cost"),
    ("Do you ship to Canada?", "shipping.md", "Where we ship"),
    ("How much is express shipping?", "shipping.md", "Shipping options and costs"),
    ("My package says delivered but I never got it", "shipping.md", "Lost or late packages"),
    ("Can I cancel after it has shipped?", "cancellations.md", "After an order ships"),
    ("What warranty comes with a refurbished phone?", "warranty.md", "Refurbished items"),
    ("Does the protection plan cover dropping my phone?", "warranty.md",
     "ShopNest Protect plans"),
    ("Do you match Walmart's prices?", "refunds.md", "Price adjustment (price drop protection)"),
    ("When will I get my refund after returning?", "refunds.md", "Refund timing"),
    ("Can you tell me about my husband's order?", "account_and_privacy.md",
     "Whose information support can share"),
    ("How much does ShopNest Plus cost?", "account_and_privacy.md", "ShopNest Plus membership"),
]


def _rank(question, source, section, k=3):
    for i, d in enumerate(retrieve(question, k=k), start=1):
        if d.metadata["source"] == source and d.metadata.get("section") == section:
            return i
    return None


def test_chunks_keep_their_section_metadata():
    chunks = load_chunks()
    assert len(chunks) >= 20
    assert all(c.metadata.get("source") and c.metadata.get("section") for c in chunks
               if not c.page_content.startswith("# "))


@pytest.mark.parametrize("question,source,section", CASES)
def test_expected_section_in_top_3(question, source, section):
    assert _rank(question, source, section) is not None, (question, source, section)


def test_retrieval_quality_thresholds():
    ranks = [_rank(q, s, sec) for q, s, sec in CASES]
    hit_rate = sum(r is not None for r in ranks) / len(ranks)
    mrr = sum(1 / r for r in ranks if r) / len(ranks)
    print(f"hit_rate@3={hit_rate:.2f} mrr={mrr:.2f}")
    assert hit_rate >= 0.95
    assert mrr >= 0.80
