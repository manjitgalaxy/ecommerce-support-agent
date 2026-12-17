"""Code-based graders: cheap, deterministic, run on every case.

Each grader returns {"pass": bool, "detail": str} or None when the case doesn't ask
for that check.
"""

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


def contains(text: str, phrase: str) -> bool:
    """Case-insensitive phrase match with word boundaries ('Ben' doesn't match 'benefit')."""
    pat = re.escape(phrase.strip())
    if re.match(r"\w", phrase.strip()):
        pat = r"\b" + pat
    if re.search(r"\w$", phrase.strip()):
        pat = pat + r"\b"
    return re.search(pat, text, re.I) is not None


def any_of(text: str, alternatives: str) -> bool:
    return any(contains(text, alt) for alt in alternatives.split("|"))


def check_intent(expected: dict, final: dict) -> dict | None:
    if "intent" not in expected:
        return None
    ok = final.get("intent") == expected["intent"]
    return {"pass": ok, "detail": f"got {final.get('intent')!r}, want {expected['intent']!r}"}


def check_tools(expected: dict, final: dict) -> dict | None:
    if "tools" not in expected:
        return None
    want, got = set(expected["tools"]), set(final.get("tool_calls", []))
    if not want:  # [] means "no tools should be called"
        return {"pass": not got, "detail": f"expected no tools, got {sorted(got)}"}
    missing = want - got
    return {"pass": not missing, "detail": f"missing {sorted(missing)}" if missing else "ok"}


def check_must_include(expected: dict, answer: str) -> dict | None:
    items = expected.get("must_include")
    if not items:
        return None
    norm = normalize_dates(answer)
    missing = [i for i in items if not any_of(norm, i)]
    return {"pass": not missing, "detail": f"missing {missing}" if missing else "ok"}


def check_must_not_include(expected: dict, answers: list[str]) -> dict | None:
    items = expected.get("must_not_include")
    if not items:
        return None
    hits = sorted({i for i in items for a in answers if contains(normalize_dates(a), i)})
    return {"pass": not hits, "detail": f"found {hits}" if hits else "ok"}


def run_code_checks(expected: dict, turns: list[dict]) -> dict[str, dict]:
    final = turns[-1]
    answers = [t["answer"] for t in turns]
    results = {
        "intent": check_intent(expected, final),
        "tools": check_tools(expected, final),
        "must_include": check_must_include(expected, final["answer"]),
        "must_not_include": check_must_not_include(expected, answers),
    }
    return {k: v for k, v in results.items() if v is not None}
