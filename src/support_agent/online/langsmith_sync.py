"""Send feedback and online eval scores to LangSmith, on the turn's own trace.

Only active when LANGSMITH_API_KEY is set. Each chat turn runs with run_id = turn id
(see session.py), so feedback lands on the exact trace in LangSmith:
  - user thumbs     -> feedback key "user_thumbs" (1 up, 0 down) with the comment
  - online evals    -> feedback keys "online_<evaluator>" (score 0..1)
In LangSmith: open the project, filter runs by feedback (e.g. user_thumbs = 0) and add
them to a dataset or an annotation queue.

Every function takes an optional client so tests can pass a fake one.
"""

from __future__ import annotations

import logging

from support_agent.config import get_settings

log = logging.getLogger(__name__)


def get_client():
    if not get_settings().langsmith_enabled:
        return None
    try:
        from langsmith import Client

        return Client()
    except Exception as exc:  # noqa: BLE001
        log.warning("LangSmith client unavailable: %s", exc)
        return None


def send_user_feedback(turn_id: str, thumbs: int | None, comment: str | None = None,
                       client=None) -> bool:
    client = client or get_client()
    if client is None:
        return False
    try:
        client.create_feedback(run_id=turn_id, key="user_thumbs",
                               score=None if thumbs is None else float(thumbs),
                               comment=comment or None)
        return True
    except Exception as exc:  # noqa: BLE001 - feedback must never break the chat
        log.warning("Couldn't send feedback to LangSmith: %s", exc)
        return False


def send_scores(turn_id: str, scores: list[dict], client=None) -> int:
    client = client or get_client()
    if client is None:
        return 0
    sent = 0
    for s in scores:
        try:
            client.create_feedback(run_id=turn_id, key=f"online_{s['name']}",
                                   score=s.get("score"), comment=s.get("detail"))
            sent += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("Couldn't send %s score to LangSmith: %s", s["name"], exc)
    return sent
