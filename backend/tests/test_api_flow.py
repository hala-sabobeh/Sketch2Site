import json

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.llm.client import LLMResult
from app.main import app


class FakeLLM:
    def __init__(self):
        self.calls = []

    async def stream(self, task, messages, info, **kw):
        res = await self.complete(task, messages)
        info.model = res.model
        for i in range(0, len(res.text), 7):
            chunk = res.text[i:i + 7]
            info.chunks.append(chunk)
            yield chunk
        info.text = res.text

    async def complete_json(self, task, messages, **kw):
        res = await self.complete(task, messages, **kw)
        return json.loads(res.text), res

    async def complete(self, task, messages, **kw):
        self.calls.append(task)
        if task == "vision":
            return LLMResult(text=json.dumps({"title": "Sunny Bakery", "nodes": {
                "hero:img": {"type": "image"},
                "para": {"text": "Fresh bread every morning."},
            }}), model="fake-vision", latency_ms=1)
        return LLMResult(text=json.dumps({"reply": "Made the button pink.", "is_question": False, "edits": [
            {"op": "style", "target": "btn", "style": {"bg": "pink"}},
            {"op": "add", "position": "bottom", "node": {"type": "html", "html": "<h2>Pricing</h2>"}},
        ]}), model="fake-chat", latency_ms=1)


SHAPES = [
    {"id": "nav", "kind": "geo", "geo": "rectangle", "x": 0, "y": 0, "w": 1000, "h": 80},
    {"id": "brand", "kind": "text", "x": 20, "y": 25, "w": 100, "h": 30, "text": "Bakery"},
    {"id": "hero", "kind": "geo", "geo": "rectangle", "x": 0, "y": 120, "w": 1000, "h": 400},
    {"id": "para", "kind": "draw", "x": 50, "y": 200, "w": 400, "h": 40,
     "points": [[0, .5], [.2, 0], [.4, 1], [1, .5]]},
    {"id": "btn", "kind": "geo", "geo": "rectangle", "x": 100, "y": 300, "w": 160, "h": 50, "text": "Order"},
]


@pytest.fixture()
def fake_ai(monkeypatch):
    fake = FakeLLM()
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    return fake


def recv_until(ws, kind, predicate=lambda m: True, limit=20):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind and predicate(msg):
            return msg
    raise AssertionError(f"no {kind} message")


def test_full_flow(fake_ai):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={"name": "Bakery"}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            state = ws.receive_json()
            assert state["type"] == "session.state" and state["ai_available"] is True

            ws.send_json({"type": "shapes.snapshot", "seq": 1, "shapes": SHAPES})
            instant = recv_until(ws, "preview.instant")
            assert "Order" in instant["html"] and instant["ms"] < 200

            ws.send_json({"type": "canvas.idle", "seq": 1, "png": "aGVsbG8=", "doc": {"store": {}}})
            ai = recv_until(ws, "preview.ai")
            assert "Fresh bread every morning." in ai["html"] and "<title>Sunny Bakery</title>" in ai["html"]
            recv_until(ws, "ai.status", lambda m: m["state"] == "done")

            ws.send_json({"type": "shapes.diff", "seq": 2, "added": [
                {"id": "h1", "kind": "text", "x": 50, "y": 140, "w": 300, "h": 50, "text": "Welcome", "size": "xl"}],
                "updated": [], "removed": []})
            instant = recv_until(ws, "preview.instant")
            assert "Welcome" in instant["html"] and "Fresh bread every morning." in instant["html"]

            ws.send_json({"type": "chat.message", "text": "make the button pink"})
            first = recv_until(ws, "preview.ai")
            assert "background:pink" in first["html"] and "Pricing" not in first["html"]
            second = recv_until(ws, "preview.ai")
            assert "<h2>Pricing</h2>" in second["html"]
            reply = recv_until(ws, "chat.reply")
            assert reply["applied"] == 2 and reply["text"] == "Made the button pink."

        versions = client.get(f"/api/projects/{pid}/versions").json()
        assert versions[0]["label"].startswith("Chat:")

        options = client.get(f"/api/projects/{pid}/themes").json()
        assert [o["id"] for o in options] == ["clean", "warm", "bold"]
        client.post(f"/api/projects/{pid}/theme", json={"theme_id": "warm"})

        undone = client.post(f"/api/projects/{pid}/undo").json()
        assert undone["label"].startswith("Chat:")
        assert client.get(f"/api/projects/{pid}").json()["theme_id"] == "clean"

        assert client.post(f"/api/projects/{pid}/publish", json={"site_name": "bakery"}).status_code == 409
        client.post(f"/api/projects/{pid}/approve")
        assert client.post(f"/api/projects/{pid}/publish", json={"site_name": "Bad Name!"}).status_code == 422
        site = client.post(f"/api/projects/{pid}/publish", json={"site_name": "bakery"}).json()
        assert site["url"] == "http://bakery.localhost:8000"

        page = client.get("/", headers={"host": "bakery.localhost:8000"})
        assert page.status_code == 200 and "background:pink" in page.text
        assert client.get("/", headers={"host": "nope.localhost:8000"}).status_code == 404
        assert client.get("/sites/bakery/").status_code == 200

        other = client.post("/api/projects", json={}).json()["id"]
        client.post(f"/api/projects/{other}/approve")
        assert client.post(f"/api/projects/{other}/publish", json={"site_name": "bakery"}).status_code == 409

        assert client.delete(f"/api/projects/{pid}/publish").json() == {"ok": True}
        assert client.get("/", headers={"host": "bakery.localhost:8000"}).status_code == 404


def test_ai_disabled_still_live():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            assert ws.receive_json()["ai_available"] is False
            ws.send_json({"type": "shapes.snapshot", "seq": 1, "shapes": SHAPES})
            assert "Order" in recv_until(ws, "preview.instant")["html"]
            ws.send_json({"type": "canvas.idle", "seq": 1})
            recv_until(ws, "ai.status", lambda m: m["state"] == "disabled")
            ws.send_json({"type": "bogus"})
            assert recv_until(ws, "error")["code"] == "unknown_type"


def test_unknown_project_ws_closes():
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/projects/missing") as ws:
                ws.receive_json()
