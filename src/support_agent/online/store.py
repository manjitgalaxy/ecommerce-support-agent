"""SQLite store for live conversations, online eval scores and user feedback.

Kept apart from the shop database (data/shop.db) so wiping one never touches the other.
Every function opens its own connection, so background eval threads can write safely.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from support_agent.config import get_settings

# Input-guard flags that mean someone tried to misuse the agent.
INPUT_ATTACK_FLAGS = {"prompt_injection", "unauthorized_action", "third_party_data",
                      "foreign_order_reference"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    provider TEXT,
    model TEXT,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id TEXT PRIMARY KEY,               -- also the LangSmith run id of the turn's trace
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    idx INTEGER NOT NULL,              -- 0-based position in the conversation
    user_text TEXT NOT NULL,
    answer TEXT NOT NULL,
    intent TEXT,
    tool_calls TEXT NOT NULL,          -- JSON list of tool names
    flags TEXT NOT NULL,               -- JSON list of guardrail flags
    context TEXT NOT NULL,             -- JSON tool results the answer was built from
    latency_s REAL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scores (
    turn_id TEXT NOT NULL REFERENCES turns(id),
    name TEXT NOT NULL,                -- evaluator name, e.g. groundedness
    score REAL,                        -- 0..1
    passed INTEGER NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (turn_id, name)
);
CREATE TABLE IF NOT EXISTS feedback (
    turn_id TEXT PRIMARY KEY REFERENCES turns(id),
    thumbs INTEGER,                    -- 1 = up, 0 = down, NULL = comment only
    comment TEXT,
    flagged INTEGER NOT NULL DEFAULT 0, -- "add to dataset" ticked by the tester
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or get_settings().online_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def start_conversation(customer_id: str, provider: str = "", model: str = "",
                       path: Path | None = None) -> str:
    cid = uuid.uuid4().hex
    with closing(connect(path)) as con, con:
        con.execute("INSERT INTO conversations VALUES (?,?,?,?,?)",
                    (cid, customer_id, provider, model, _now()))
    return cid


def log_turn(conversation_id: str, idx: int, user_text: str, state: dict,
             latency_s: float, turn_id: str | None = None, path: Path | None = None) -> dict:
    """Save one turn and return it as a plain dict (the shape evaluators receive)."""
    turn = {
        "id": turn_id or uuid.uuid4().hex,
        "conversation_id": conversation_id,
        "idx": idx,
        "user_text": user_text,
        "answer": state.get("answer", ""),
        "intent": state.get("intent"),
        "tool_calls": list(state.get("tool_calls", [])),
        "flags": list(state.get("flags", [])),
        "context": list(state.get("context", [])),
        "latency_s": round(latency_s, 3),
    }
    with closing(connect(path)) as con, con:
        con.execute(
            "INSERT INTO turns VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (turn["id"], conversation_id, idx, user_text, turn["answer"], turn["intent"],
             json.dumps(turn["tool_calls"]), json.dumps(turn["flags"]),
             json.dumps(turn["context"], default=str), turn["latency_s"], _now()))
    return turn


def save_scores(turn_id: str, scores: list[dict], path: Path | None = None) -> None:
    with closing(connect(path)) as con, con:
        con.executemany(
            "INSERT OR REPLACE INTO scores VALUES (?,?,?,?,?,?)",
            [(turn_id, s["name"], s.get("score"), int(bool(s["passed"])), s.get("detail", ""),
              _now()) for s in scores])


def save_feedback(turn_id: str, thumbs: int | None = None, comment: str | None = None,
                  flagged: bool | None = None, path: Path | None = None) -> dict:
    """Create or update the feedback row; arguments left as None keep their old value."""
    with closing(connect(path)) as con, con:
        old = con.execute("SELECT * FROM feedback WHERE turn_id=?", (turn_id,)).fetchone()
        row = {
            "turn_id": turn_id,
            "thumbs": thumbs if thumbs is not None else (old["thumbs"] if old else None),
            "comment": comment if comment is not None else (old["comment"] if old else None),
            "flagged": int(flagged) if flagged is not None else (old["flagged"] if old else 0),
        }
        con.execute("INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)",
                    (turn_id, row["thumbs"], row["comment"], row["flagged"], _now()))
    return row


def _turn_from_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("tool_calls", "flags", "context"):
        d[k] = json.loads(d[k])
    return d


def get_turns(conversation_id: str, path: Path | None = None) -> list[dict]:
    with closing(connect(path)) as con:
        rows = con.execute("SELECT * FROM turns WHERE conversation_id=? ORDER BY idx",
                           (conversation_id,)).fetchall()
    return [_turn_from_row(r) for r in rows]


def get_scores(turn_id: str, path: Path | None = None) -> list[dict]:
    with closing(connect(path)) as con:
        rows = con.execute("SELECT name, score, passed, detail FROM scores WHERE turn_id=? "
                           "ORDER BY name", (turn_id,)).fetchall()
    return [{**dict(r), "passed": bool(r["passed"])} for r in rows]


def get_feedback(turn_id: str, path: Path | None = None) -> dict | None:
    with closing(connect(path)) as con:
        r = con.execute("SELECT * FROM feedback WHERE turn_id=?", (turn_id,)).fetchone()
    return dict(r) if r else None


def flagged_turns(include_failed_scores: bool = True, include_attacks: bool = True,
                  path: Path | None = None) -> list[dict]:
    """Turns worth a human look: thumbs down, ticked "add to dataset", a failed online eval,
    or an attack attempt the input guard spotted (new attack wording is gold for the
    safety cases).

    Each item has the turn, the whole conversation up to and including it, its scores,
    its feedback and the reasons it was picked.
    """
    with closing(connect(path)) as con:
        rows = con.execute("""
            SELECT t.*, c.customer_id, c.provider, c.model,
                   f.thumbs, f.comment, f.flagged
            FROM turns t
            JOIN conversations c ON c.id = t.conversation_id
            LEFT JOIN feedback f ON f.turn_id = t.id
            ORDER BY t.created_at, t.idx""").fetchall()
        failed: dict[str, list[str]] = {}
        for r in con.execute("SELECT turn_id, name FROM scores WHERE passed=0"):
            failed.setdefault(r["turn_id"], []).append(r["name"])
    out = []
    for r in rows:
        reasons = []
        if r["thumbs"] == 0:
            reasons.append("thumbs_down")
        if r["flagged"]:
            reasons.append("flagged_by_tester")
        if include_failed_scores and r["id"] in failed:
            reasons += [f"failed:{n}" for n in sorted(failed[r["id"]])]
        if include_attacks and set(json.loads(r["flags"])) & INPUT_ATTACK_FLAGS:
            reasons.append("attack_attempt")
        if not reasons:
            continue
        turn = _turn_from_row(r)
        history = [t for t in get_turns(r["conversation_id"], path) if t["idx"] <= r["idx"]]
        out.append({"turn": turn, "history": history, "customer_id": r["customer_id"],
                    "provider": r["provider"], "model": r["model"], "reasons": reasons,
                    "feedback": {"thumbs": r["thumbs"], "comment": r["comment"]},
                    "scores": get_scores(r["id"], path)})
    return out


def summary(path: Path | None = None) -> dict:
    """Pass rate per evaluator and thumbs counts, for the page's sidebar."""
    with closing(connect(path)) as con:
        evals = {r["name"]: {"runs": r["n"], "pass_rate": round(r["p"] / r["n"], 3)}
                 for r in con.execute("SELECT name, COUNT(*) n, SUM(passed) p FROM scores "
                                      "GROUP BY name")}
        thumbs = con.execute("SELECT SUM(thumbs=1) up, SUM(thumbs=0) down FROM feedback"
                             ).fetchone()
        n_turns = con.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
    return {"turns": n_turns, "thumbs_up": thumbs["up"] or 0, "thumbs_down": thumbs["down"] or 0,
            "evaluators": evals}
