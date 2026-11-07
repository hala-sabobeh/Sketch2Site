import asyncio

import pytest

from app.config import settings
from app.limits import limiter
from app.llm.client import LLMClient, LLMError
from app.main import app
from tests.helpers import OwnerClient


@pytest.fixture(autouse=True)
def fresh_limits():
    limiter.reset()
    yield
    limiter.reset()


def publish(client, pid, name):
    client.post(f"/api/projects/{pid}/approve")
    assert client.post(f"/api/projects/{pid}/publish", json={"site_name": name}).status_code == 200


def send_order(client, pid, body="name=Lina"):
    return client.post(f"/api/public/orders/{pid}", content=body,
                       headers={"content-type": "application/x-www-form-urlencoded"})


def test_orders_are_limited_per_visitor(monkeypatch):
    monkeypatch.setattr(settings, "orders_per_minute", 3)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        publish(client, pid, "limited-orders")
        assert [send_order(client, pid).status_code for _ in range(4)] == [201, 201, 201, 429]


def test_orders_have_a_daily_limit_per_site(monkeypatch):
    monkeypatch.setattr(settings, "orders_per_day", 2)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        publish(client, pid, "daily-orders")
        assert [send_order(client, pid).status_code for _ in range(3)] == [201, 201, 429]


def test_orders_need_a_published_site():
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        assert send_order(client, pid).status_code == 404


def test_order_inbox_can_page_through_every_order(monkeypatch):
    monkeypatch.setattr(settings, "orders_per_minute", 1000)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        publish(client, pid, "paged-orders")
        for index in range(120):
            send_order(client, pid, f"name=n{index}")
        first = client.get(f"/api/projects/{pid}/orders").json()
        second = client.get(f"/api/projects/{pid}/orders", params={"before": first[-1]["id"]}).json()
    assert len(first) == 100 and len(second) == 20
    assert {order["id"] for order in first}.isdisjoint(order["id"] for order in second)


def test_project_creation_is_limited(monkeypatch):
    monkeypatch.setattr(settings, "projects_per_hour", 2)
    with OwnerClient(app) as client:
        codes = [client.post("/api/projects", json={}).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_chat_is_limited_per_project(monkeypatch):
    monkeypatch.setattr(settings, "chats_per_minute", 1)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "first"})
            while ws.receive_json()["type"] != "chat.reply":
                pass
            ws.send_json({"type": "chat.message", "text": "second"})
            while (message := ws.receive_json())["type"] != "error":
                pass
    assert message["code"] == "rate_limited"


def test_too_many_shapes_are_refused_without_changing_the_page(monkeypatch):
    monkeypatch.setattr(settings, "max_shapes", 2)
    shape = {"kind": "geo", "geo": "rectangle", "x": 0, "y": 0, "w": 10, "h": 10}
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "shapes.snapshot", "seq": 1,
                          "shapes": [{**shape, "id": str(index)} for index in range(3)]})
            assert ws.receive_json()["code"] == "too_many_shapes"


def test_oversized_socket_messages_are_refused(monkeypatch):
    monkeypatch.setattr(settings, "max_socket_message_bytes", 100)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "ping", "padding": "x" * 200})
            assert ws.receive_json()["code"] == "too_large"
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"


def test_daily_model_budget_stops_calls(monkeypatch):
    client = LLMClient()
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_calls_per_day", 0)
    with pytest.raises(LLMError) as error:
        asyncio.run(client.complete("chat", [{"role": "user", "content": "hi"}], use_cache=False))
    assert error.value.code == "daily_limit"
