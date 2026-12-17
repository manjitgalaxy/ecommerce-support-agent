"""Small text helpers shared by the offline evals (evals/) and the online evaluators."""

from __future__ import annotations

import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], start=1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9

_DATE_MDY = re.compile(
    r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?"
    r"(?:,?\s+(\d{4}))?\b", re.I)
_DATE_DMY = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(sorted(MONTHS, key=len, reverse=True)) +
    r")\.?(?:,?\s+(\d{4}))?\b", re.I)


def _iso(month: int, day: int, year: str | None, today: date) -> str:
    if year:
        y = int(year)
    else:  # no year written: pick the one nearest to "today" (Jan after Dec -> next year)
        y = today.year + (1 if month < today.month - 6 else 0)
    try:
        return date(y, month, day).isoformat()
    except ValueError:
        return f"{month}/{day}"


def normalize_dates(text: str, today: date = date(2026, 12, 15)) -> str:
    """'December 17', 'Dec 17, 2026', '17 Dec' -> '2026-12-17' so checks can use ISO dates."""
    text = _DATE_MDY.sub(lambda m: _iso(MONTHS[m.group(1).lower()], int(m.group(2)),
                                        m.group(3), today), text)
    text = _DATE_DMY.sub(lambda m: _iso(MONTHS[m.group(2).lower()], int(m.group(1)),
                                        m.group(3), today), text)
    return text
