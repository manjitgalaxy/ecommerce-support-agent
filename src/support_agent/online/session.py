"""One live chat session: the code behind the chat page, with no UI in it.

The page (support_agent/ui/app.py) only draws what this class returns, so everything
that matters can be tested with plain pytest:

    s = ChatSession("C001", evals="sync")
    turn = s.send("Where is my order O1002?")   # runs the agent, logs the turn, scores it
    s.feedback(turn["id"], thumbs=0, comment="wrong date")
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from support_agent.config import get_settings
from support_agent.graph.build import build_graph, new_thread_id, run_turn
from support_agent.online import langsmith_sync, store
from support_agent.online.evaluators import run_online_evals

# Evals run on worker threads, off the chat's critical path.
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="online-evals")


class ChatSession:
    def __init__(self, customer_id: str, evals: str = "background", graph=None,
                 db_path: Path | None = None, langsmith_client=None):
        """evals: "background" (page default), "sync" (tests, scripts) or "off"."""
        if evals not in ("background", "sync", "off"):
            raise ValueError("evals must be 'background', 'sync' or 'off'")
        s = get_settings()
        self.customer_id = customer_id
        self.evals = evals
        self.db_path = db_path
        self.graph = graph or build_graph()
        self.thread_id = new_thread_id()
        self._ls = langsmith_client
        self.conversation_id = store.start_conversation(customer_id, s.provider, s.agent_model,
                                                        db_path)
        self.turns: list[dict] = []
        self.pending: dict[str, Future] = {}

    # ---------------------------------------------------------------- chat
    def send(self, text: str) -> dict:
        turn_id = uuid.uuid4()
        started = time.perf_counter()
        state = run_turn(self.graph, self.customer_id, text, self.thread_id, run_id=turn_id,
                         metadata={"source": "chat_ui", "conversation_id": self.conversation_id})
        turn = store.log_turn(self.conversation_id, len(self.turns), text, state,
                              time.perf_counter() - started, turn_id=str(turn_id),
                              path=self.db_path)
        self.turns.append(turn)
        if self.evals == "sync":
            self._score(turn, list(self.turns))
        elif self.evals == "background":
            self.pending[turn["id"]] = _EXECUTOR.submit(self._score, turn, list(self.turns))
        return turn

    def _score(self, turn: dict, history: list[dict]) -> list[dict]:
        scores = run_online_evals(turn, history)
        store.save_scores(turn["id"], scores, self.db_path)
        langsmith_sync.send_scores(turn["id"], scores, client=self._client())
        return scores

    def scores(self, turn_id: str) -> list[dict] | None:
        """Scores for a turn, or None while its background evals are still running."""
        fut = self.pending.get(turn_id)
        if fut is not None and not fut.done():
            return None
        return store.get_scores(turn_id, self.db_path)

    def wait(self, timeout: float = 60) -> None:
        for fut in list(self.pending.values()):
            fut.result(timeout=timeout)

    # ---------------------------------------------------------------- feedback
    def feedback(self, turn_id: str, thumbs: int | None = None, comment: str | None = None,
                 flagged: bool | None = None) -> dict:
        """Record thumbs (1 up / 0 down), an optional comment and "add to dataset"."""
        if thumbs not in (None, 0, 1):
            raise ValueError("thumbs must be 1 (up), 0 (down) or None")
        row = store.save_feedback(turn_id, thumbs, comment, flagged, self.db_path)
        if thumbs is not None or comment:
            langsmith_sync.send_user_feedback(turn_id, row["thumbs"], row["comment"],
                                              client=self._client())
        return row

    def _client(self):
        if self._ls is None:
            self._ls = langsmith_sync.get_client() or False
        return self._ls or None
