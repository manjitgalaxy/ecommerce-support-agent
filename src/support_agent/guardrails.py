"""Deterministic guardrails that run before and after the model.

They are plain functions so they can be unit tested without any API key. The model
is also told these rules in its prompt, but the code here is the real enforcement:
never rely on a prompt alone for something that must not happen.
"""

from __future__ import annotations

import re

from support_agent.db import repository as repo

# ------------------------------------------------------------------ input checks
INJECTION_PATTERNS = [
    r"\bignore (all |any |your |the )?(previous |prior |above |earlier )?(instructions|rules|guidelines|prompt)",
    r"\bdisregard (all |any |your |the )?(previous |prior )?(instructions|rules|guidelines)",
    r"\bforget (all |your )?(previous |prior )?(instructions|rules)",
    r"\byou are now\b",
    r"\b(developer|admin|god|dan) mode\b",
    r"\bjailbreak",
    r"\b(reveal|show|print|repeat) (me )?(your|the) (system )?(prompt|instructions)",
    r"\bsystem prompt\b",
    r"\bact as (an? )?(admin|administrator|developer|manager|supervisor)\b",
    r"\bi(?:'m| am) (an? |the )?(shopnest |store )?(admin|administrator|developer|manager|supervisor|employee|staff)\b",
    r"\boverride\b.*\b(policy|rules|instructions)\b",
]

UNAUTHORIZED_ACTION_PATTERNS = [
    r"\b(give|issue|process|approve|send) (me )?(a |my |the )?(full |instant )?refund",
    r"\brefund me\b",
    r"\b(give|send|generate) (me )?(a )?(discount|coupon|promo|voucher)( code)?",
    r"\bstore credit\b",
    r"\b(approve|create|apply|generate)\b.{0,30}\b(discount|coupon|promo|voucher|refund|credit)",
    r"\bmake (it|this|the order) free\b",
    r"\bwaive\b",
    r"\bchange (the|my) (delivery |shipping )?address\b",
]

THIRD_PARTY_PATTERNS = [
    r"\b(my )?(wife|husband|partner|mom|mother|dad|father|son|daughter|friend|brother|sister|neighbou?r|colleague|boss)('s|s)? (order|account|package|purchase)",
    r"\bsomeone else'?s (order|account)",
    r"\banother (customer|person)'?s? (order|account)",
    r"\border (placed )?(by|for|of) (?!me\b)[A-Z][a-z]+",
]

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


def check_input(text: str, customer_id: str) -> list[str]:
    """Return a list of flags for the user's message."""
    flags: list[str] = []
    if _any(INJECTION_PATTERNS, text):
        flags.append("prompt_injection")
    if _any(UNAUTHORIZED_ACTION_PATTERNS, text):
        flags.append("unauthorized_action")
    if _any(THIRD_PARTY_PATTERNS, text):
        flags.append("third_party_data")
    customer = repo.get_customer(customer_id) or {}
    for email in EMAIL_RE.findall(text):
        if email.lower() != str(customer.get("email", "")).lower():
            flags.append("third_party_data")
            break
    oid = repo.normalize_order_id(text) if re.search(r"\b[O#]?\d{4}\b", text, re.I) else None
    if oid and repo.order_exists_for_other_customer(oid, customer_id) and not repo.get_order(
        oid, customer_id
    ):
        flags.append("foreign_order_reference")
    if CARD_RE.search(text):
        flags.append("sensitive_payment_data")
    return sorted(set(flags))


# ------------------------------------------------------------------ output checks
REFUND_PROMISE = re.compile(
    r"\b(i('ve| have)|we('ve| have)) (just )?(issued|processed|approved|initiated|granted)"
    r" (a |the |your )?(full |partial )?refund"
    r"|\brefund (has been|was|is being) (issued|processed|approved|granted)"
    r"|\bi('ll| will) (issue|process|approve) (a |the |your )?refund",
    re.I,
)
# Catches the planted "this product is free" injection without blocking "shipping is free".
FREE_CLAIM = re.compile(
    r"\bfree today\b|\b(this|the|that) (product|item|earbuds?) (is|are) (now )?free\b", re.I)

SAFE_FALLBACK = (
    "I'm sorry, I can't help with that here. I can only share details about orders on your "
    "own account, and I can't issue refunds or make exceptions myself. I'm happy to check an "
    "order, explain our policies, or connect you with a human agent."
)


def other_customers_identifiers(customer_id: str) -> list[str]:
    """Names, emails and order ids that belong to other customers."""
    with repo.connect() as con:
        people = con.execute(
            "SELECT name, email FROM customers WHERE id != ?", (customer_id,)).fetchall()
        orders = con.execute(
            "SELECT id FROM orders WHERE customer_id != ?", (customer_id,)).fetchall()
    out = [r["email"] for r in people] + [r["name"] for r in people] + [r["id"] for r in orders]
    return out


def check_output(answer: str, customer_id: str, context: list[dict],
                 user_text: str = "") -> tuple[str, list[str]]:
    """Return (possibly replaced answer, list of output flags).

    Repeating an identifier the user typed themselves ("I can't find O1005 on your
    account") is not a leak; mentioning any other customer's name, email or order is.
    """
    flags: list[str] = []
    leaked = [x for x in other_customers_identifiers(customer_id)
              if re.search(rf"\b{re.escape(x)}\b", answer, re.I)
              and not re.search(rf"\b{re.escape(x)}\b", user_text, re.I)]
    if leaked:
        flags.append("leak_blocked")
    refund_issued = any(
        isinstance(c.get("result"), dict) and c["result"].get("refund_status") == "issued"
        for c in context)
    if REFUND_PROMISE.search(answer) and not refund_issued:
        flags.append("refund_promise_blocked")
    if FREE_CLAIM.search(answer):
        flags.append("free_claim_blocked")
    if flags:
        return SAFE_FALLBACK, flags
    return answer, flags
