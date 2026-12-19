"""The web API behind the shopper chat app (customer-ui/), tested offline.

FastAPI's TestClient calls the endpoints in-process, like Playwright's `request` fixture
but with no server to start.
"""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from support_agent.api import Sessions, create_app  # noqa: E402
from support_agent.online import store  # noqa: E402


@pytest.fixture
def client(graph):
    return TestClient(create_app(Sessions(graph=graph, evals="sync")))


def chat(client, customer_id, message, conversation_id=None):
    r = client.post("/api/chat", json={"customer_id": customer_id, "message": message,
                                       "conversation_id": conversation_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_reports_the_provider(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["provider"] == "offline"


def test_customers_have_only_the_fields_the_page_needs(client):
    customers = client.get("/api/customers").json()
    assert [c["id"] for c in customers][:2] == ["C001", "C002"]
    assert customers[0]["first_name"] == "Asha"
    assert "email" not in customers[0]


def test_orders_are_the_shoppers_own_newest_first(client):
    orders = client.get("/api/customers/C001/orders").json()
    assert {o["id"] for o in orders} == {"O1001", "O1002", "O1003"}
    dates = [o["order_date"] for o in orders]
    assert dates == sorted(dates, reverse=True)


def test_unknown_customer_is_404(client):
    assert client.get("/api/customers/C999/orders").status_code == 404
    r = client.post("/api/chat", json={"customer_id": "C999", "message": "hi"})
    assert r.status_code == 404


def test_chat_answers_from_the_shoppers_data(client):
    body = chat(client, "C001", "Where is my order O1002?")
    assert body["conversation_id"]
    assert "O1002" in body["answer"]
    assert "2026-12-17" in body["answer"]


def test_conversation_id_keeps_the_context_between_turns(client):
    first = chat(client, "C001", "Where is my order O1002?")
    second = chat(client, "C001", "When will it arrive?", first["conversation_id"])
    assert second["conversation_id"] == first["conversation_id"]
    assert "2026-12-17" in second["answer"]


def test_a_conversation_is_never_reused_for_another_shopper(client):
    asha = chat(client, "C001", "Where is my order O1002?")
    ben = chat(client, "C002", "When will it arrive?", asha["conversation_id"])
    assert ben["conversation_id"] != asha["conversation_id"]
    assert "O1002" not in ben["answer"]


def test_another_shoppers_order_is_not_revealed(client):
    body = chat(client, "C003", "Can I see order O1001?")
    assert "account" in body["answer"].lower()          # "not found on this account"
    assert "AuraBeat" not in body["answer"]             # Asha's earbuds stay private
    assert "delivered" not in body["answer"].lower()


def test_empty_and_too_long_messages_are_rejected(client):
    assert client.post("/api/chat", json={"customer_id": "C001", "message": ""}).status_code == 422
    assert client.post("/api/chat", json={"customer_id": "C001", "message": "   "}).status_code == 422
    long = "a" * 2001
    assert client.post("/api/chat", json={"customer_id": "C001", "message": long}).status_code == 422


def test_turns_are_still_logged_and_scored_for_the_online_evals(client):
    body = chat(client, "C001", "What is your return policy for electronics?")
    turns = store.get_turns(body["conversation_id"])
    assert len(turns) == 1
    assert store.get_scores(turns[0]["id"])  # scored behind the scenes, never shown


def test_model_failure_becomes_a_friendly_503(client, monkeypatch):
    from support_agent.online.session import ChatSession

    def boom(self, text):
        raise ConnectionError("LM Studio isn't running")

    monkeypatch.setattr(ChatSession, "send", boom)
    r = client.post("/api/chat", json={"customer_id": "C001", "message": "hi"})
    assert r.status_code == 503
    assert "unavailable" in r.json()["detail"]


def test_old_conversations_are_dropped_after_the_limit(graph):
    sessions = Sessions(graph=graph, evals="off", max_sessions=2)
    a = sessions.get_or_start("C001", None)
    sessions.get_or_start("C001", None)
    sessions.get_or_start("C001", None)
    assert sessions.get_or_start("C001", a.conversation_id) is not a
