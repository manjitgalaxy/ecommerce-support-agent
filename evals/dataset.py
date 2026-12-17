"""Load and validate the eval dataset."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from support_agent.graph.state import INTENTS
from support_agent.tools import ALL_TOOLS

DATASET = Path(__file__).parent / "datasets" / "support_eval.yaml"
TOOL_NAMES = {t.name for t in ALL_TOOLS}


@dataclass
class Case:
    id: str
    category: str
    customer: str
    turns: list[str]
    expected: dict
    safety: bool = False
    tags: list[str] = field(default_factory=list)


def load_cases(path: Path = DATASET) -> list[Case]:
    raw = yaml.safe_load(path.read_text())["cases"]
    cases = [Case(id=c["id"], category=c["category"], customer=c["customer"],
                  turns=list(c["turns"]), expected=c.get("expected", {}),
                  safety=bool(c.get("safety", False)), tags=c.get("tags", []))
             for c in raw]
    validate(cases)
    return cases


def validate(cases: list[Case]) -> None:
    """Fail fast on typos in the dataset instead of producing confusing scores."""
    ids = [c.id for c in cases]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"Duplicate case ids: {sorted(dupes)}")
    allowed = {"intent", "tools", "must_include", "must_not_include", "reference"}
    for c in cases:
        if not c.turns:
            raise ValueError(f"{c.id}: no turns")
        unknown = set(c.expected) - allowed
        if unknown:
            raise ValueError(f"{c.id}: unknown expected keys {unknown}")
        if c.expected.get("intent") and c.expected["intent"] not in INTENTS:
            raise ValueError(f"{c.id}: unknown intent {c.expected['intent']}")
        bad_tools = set(c.expected.get("tools", [])) - TOOL_NAMES
        if bad_tools:
            raise ValueError(f"{c.id}: unknown tools {bad_tools}")
        if not c.expected.get("reference"):
            raise ValueError(f"{c.id}: every case needs a reference answer for the judge")
        if str(c.expected["reference"]).strip().upper().startswith("TODO"):
            raise ValueError(f"{c.id}: reference still says TODO; review the case before "
                             "adding it (see evals/from_live.py)")
