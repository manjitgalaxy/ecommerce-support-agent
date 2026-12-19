"""`support-agent-api`: a small web API over the agent, for the shopper chat app.

The React app in customer-ui/ talks to these endpoints. It is the "production" view:
a shopper signs in, sees their orders and chats with support. No tracing, scores or
feedback controls are shown to them.

Behind the scenes every turn still goes through ChatSession, so it is logged and scored
by the online evals exactly like the test bench page (support-agent-ui). Open the test
bench to watch those scores while you chat as a shopper.

    support-agent-api                      # http://localhost:8000, provider from LLM_PROVIDER
    support-agent-api --port 8001
    LLM_PROVIDER=offline support-agent-api # no model needed

Endpoints:
    GET  /api/health                     provider and model in use
    GET  /api/customers                  the mock shoppers you can sign in as
    GET  /api/customers/{id}/orders      that shopper's orders, newest first
    POST /api/chat                       {customer_id, message, conversation_id?}
                                         -> {conversation_id, answer}

If customer-ui/dist exists (after `npm run build`), the API also serves the app itself,
so one command runs everything.
"""

from __future__ import annotations

import argparse
import threading
from collections import OrderedDict

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from support_agent.config import REPO_ROOT, get_settings
from support_agent.db import repository as repo
from support_agent.graph.build import build_graph
from support_agent.online.session import ChatSession

DIST = REPO_ROOT / "customer-ui" / "dist"
MAX_SESSIONS = 200          # oldest conversations are dropped after this many
MAX_MESSAGE_CHARS = 2000


class ChatIn(BaseModel):
    customer_id: str
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    conversation_id: str | None = None


class ChatOut(BaseModel):
    conversation_id: str
    answer: str


class Sessions:
    """Open conversations, kept in memory. One ChatSession per conversation."""

    def __init__(self, graph=None, evals: str = "background", max_sessions: int = MAX_SESSIONS):
        self._graph = graph
        self._evals = evals
        self._max = max_sessions
        self._items: OrderedDict[str, ChatSession] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def graph(self):
        if self._graph is None:
            self._graph = build_graph()
        return self._graph

    def get_or_start(self, customer_id: str, conversation_id: str | None) -> ChatSession:
        with self._lock:
            s = self._items.get(conversation_id) if conversation_id else None
            # A conversation belongs to the shopper who started it: never reuse it for
            # someone else (that would leak their chat history into another account).
            if s is not None and s.customer_id == customer_id:
                self._items.move_to_end(conversation_id)
                return s
            s = ChatSession(customer_id, evals=self._evals, graph=self.graph)
            self._items[s.conversation_id] = s
            while len(self._items) > self._max:
                self._items.popitem(last=False)
            return s


def _public_customer(c: dict) -> dict:
    first = c["name"].split()[0]
    return {"id": c["id"], "name": c["name"], "first_name": first, "city": c["city"],
            "plus_member": bool(c["plus_member"])}


def _public_order(o: dict) -> dict:
    return {
        "id": o["id"], "status": o["status"], "order_date": o["order_date"],
        "est_delivery": o["est_delivery"], "delivered_date": o["delivered_date"],
        "carrier": o["carrier"], "total": o["total"], "refund_status": o["refund_status"],
        "items": [{"product_id": i["product_id"], "name": i["name"], "quantity": i["quantity"],
                   "unit_price": i["unit_price"]} for i in o["items"]],
    }


def create_app(sessions: Sessions | None = None) -> FastAPI:
    app = FastAPI(title="ShopNest support API", version="0.1.0")
    app.state.sessions = sessions or Sessions()

    @app.get("/api/health")
    def health() -> dict:
        s = get_settings()
        return {"ok": True, "provider": s.provider, "model": s.agent_model}

    @app.get("/api/customers")
    def customers() -> list[dict]:
        return [_public_customer(c) for c in repo.list_customers()]

    @app.get("/api/customers/{customer_id}/orders")
    def orders(customer_id: str) -> list[dict]:
        if not repo.get_customer(customer_id):
            raise HTTPException(404, "Unknown customer")
        return [_public_order(o) for o in repo.list_orders(customer_id)]

    @app.post("/api/chat", response_model=ChatOut)
    def chat(body: ChatIn) -> ChatOut:
        if not repo.get_customer(body.customer_id):
            raise HTTPException(404, "Unknown customer")
        text = body.message.strip()
        if not text:
            raise HTTPException(422, "Message is empty")
        session = app.state.sessions.get_or_start(body.customer_id, body.conversation_id)
        try:
            turn = session.send(text)
        except Exception as e:  # model down, bad model id, ...
            raise HTTPException(503, f"The assistant is unavailable right now: {e}") from e
        return ChatOut(conversation_id=session.conversation_id, answer=turn["answer"])

    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True), name="customer-ui")
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description="ShopNest support API for the shopper chat app")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    try:
        import uvicorn
    except ImportError:
        raise SystemExit('The API needs FastAPI and Uvicorn: pip install -e ".[web]"') from None
    s = get_settings()
    if not s.offline:
        from support_agent.llm import check_model

        ok, msg = check_model(s.agent_model)
        print(f"Model: {msg}" if ok else f"Warning, can't use {s.agent_model}: {msg}")
    where = f"http://{args.host}:{args.port}"
    print(f"ShopNest API on {where}  (provider: {s.provider})")
    print(f"Shopper app: {where}" if DIST.is_dir() else
          "Shopper app: run `npm run dev` in customer-ui/ and open http://localhost:5173")
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()

