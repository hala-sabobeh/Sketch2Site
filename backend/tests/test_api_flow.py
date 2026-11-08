import json

import pytest
from tests.helpers import OwnerClient as TestClient

from fastapi.testclient import TestClient as FastAPITestClient

from app.config import settings
from app.llm.client import LLMResult
from app.main import app
from tests.helpers import publish_site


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


class CrashingLLM:
    async def stream(self, task, messages, info, **kw):
        raise RuntimeError("unexpected failure")
        yield ""


def test_unexpected_chat_failure_reports_an_error_instead_of_hanging(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", CrashingLLM())
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "add a menu"})
            assert recv_until(ws, "chat.reply")["error"] is True
            assert recv_until(ws, "ai.status")["state"] == "error"


class SlowLLM(FakeLLM):
    async def stream(self, task, messages, info, **kw):
        import asyncio
        await asyncio.sleep(0.2)
        async for delta in super().stream(task, messages, info, **kw):
            yield delta


def test_a_second_chat_message_waits_for_the_first(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", SlowLLM())
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "first"})
            ws.send_json({"type": "chat.message", "text": "second"})
            assert recv_until(ws, "error")["code"] == "busy"


def test_only_the_latest_tab_can_edit_and_it_can_be_taken_back():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as first:
            assert first.receive_json()["editing"] is True
            with client.websocket_connect(f"/ws/projects/{pid}") as second:
                assert second.receive_json()["editing"] is True
                assert first.receive_json() == {"type": "editor.status", "active": False}

                first.send_json({"type": "shapes.snapshot", "seq": 5, "shapes": []})
                assert first.receive_json() == {"type": "editor.status", "active": False}

                second.send_json({"type": "shapes.snapshot", "seq": 6, "shapes": SHAPES})
                assert "Order" in recv_until(second, "preview.instant")["html"]
                assert "Order" in recv_until(first, "preview.instant")["html"]

                first.send_json({"type": "editor.claim"})
                assert recv_until(first, "editor.status")["active"] is True
                assert recv_until(second, "editor.status")["active"] is False
            assert len(client.owner_tokens) == 1


def test_a_reconnecting_tab_does_not_take_over():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        token = client.owner_tokens[pid]
        with client.websocket_connect(f"/ws/projects/{pid}") as active:
            assert active.receive_json()["editing"] is True
            with FastAPITestClient(app) as other, other.websocket_connect(f"/ws/projects/{pid}") as ws:
                ws.send_json({"type": "auth", "token": token, "claim": False})
                assert ws.receive_json()["editing"] is False


BROKEN_REPLY = '{"reply": "Built it.", "is_question": false, "edits": [{"op": "title", "text": "Partial"}, {"op": "add", "node": {"type": "heading", "text": "Lost'
GOOD_REPLY = json.dumps({"reply": "Built the page.", "is_question": False, "edits": [
    {"op": "title", "text": "Complete"},
    {"op": "add", "position": "bottom", "node": {"type": "heading", "text": "Fresh bread"}},
]})


class BrokenStreamLLM:
    def __init__(self, retry_text=GOOD_REPLY, retry_error=None, broken=BROKEN_REPLY):
        self.retry_text, self.retry_error, self.broken = retry_text, retry_error, broken

    async def stream(self, task, messages, info, **kw):
        info.model = "broken"
        info.chunks.append(self.broken)
        info.text = self.broken
        yield self.broken

    async def complete_json(self, task, messages, **kw):
        if self.retry_error:
            raise self.retry_error
        return json.loads(self.retry_text), LLMResult(text=self.retry_text, model="retry", latency_ms=1)


def run_turn(monkeypatch, fake, text="build a bakery site"):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": text.replace("PID", pid)})
            reply = recv_until(ws, "chat.reply", limit=40)
            html = client.get(f"/api/projects/{pid}").json()["html"]
    return reply, html


def test_broken_reply_is_asked_again_and_replaced_by_the_full_result(monkeypatch):
    reply, html = run_turn(monkeypatch, BrokenStreamLLM())
    assert reply["text"] == "Built the page."
    assert "<title>Complete</title>" in html and "Fresh bread" in html


def test_broken_reply_that_cannot_be_retried_says_it_is_incomplete(monkeypatch):
    from app.llm.client import LLMError
    reply, html = run_turn(monkeypatch, BrokenStreamLLM(retry_error=LLMError("network", "down")))
    assert "only part" in reply["text"] and "Built it" not in reply["text"]
    assert "<title>Partial</title>" in html


def test_a_shorter_second_reply_does_not_replace_a_longer_partial_page(monkeypatch):
    broken = ('{"reply": "Built it.", "edits": [{"op": "title", "text": "Partial"}, '
              '{"op": "add", "node": {"type": "heading", "text": "Menu"}}, '
              '{"op": "add", "node": {"type": "heading", "text": "Hours"}}, {"op": "add", "node": {"type": "head')
    footer_only = json.dumps({"reply": "Built the page.", "edits": [
        {"op": "add", "node": {"type": "footer", "children": [{"type": "paragraph", "text": "Only footer"}]}}]})
    reply, html = run_turn(monkeypatch, BrokenStreamLLM(retry_text=footer_only, broken=broken))
    assert "only part" in reply["text"]
    assert "Menu" in html and "Hours" in html and "Only footer" not in html


def test_uploaded_photo_reaches_the_page_even_if_the_model_forgets_it(monkeypatch):
    address = "/api/public/images/PID/0123456789abcdef0123456789abcdef.png"
    fake = FakeLLM()

    async def forgetful(task, messages, **kw):
        return LLMResult(text=json.dumps({"reply": "Added it.", "is_question": False, "edits": []}),
                         model="fake", latency_ms=1)

    fake.complete = forgetful
    _, html = run_turn(monkeypatch, fake, f"Add this photo to the page: {address}")
    assert 'src="/api/public/images/' in html


def test_unknown_project_ws_closes():
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/projects/missing") as ws:
                ws.receive_json()


def test_public_order_form_saves_submission_and_owner_token_protects_inbox():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Cafe"}).json()
        publish_site(client, project["id"])
        pid = project["id"]
        response = client.post(
            f"/api/public/orders/{pid}",
            headers={"host": "cafe.localhost:8000"},
            data={"customer-name": "Sam", "phone": "555-0100", "coffee-quantity": "2"},
        )
        assert response.status_code == 201 and "Thank you!" in response.text

        assert client.get(f"/api/projects/{pid}").json().get("owner_token") is None
        assert client.get(f"/api/projects/{pid}/orders", headers={"X-Owner-Token": "wrong"}).status_code == 403
        inbox = client.get(
            f"/api/projects/{pid}/orders",
            headers={"X-Owner-Token": project["owner_token"]},
        )
        assert inbox.status_code == 200
        assert inbox.json()[0]["payload"] == {
            "customer-name": "Sam",
            "phone": "555-0100",
            "coffee-quantity": "2",
        }


def test_logo_upload_is_validated_and_saved_as_a_version():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={"name": "Cafe"}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            assert ws.receive_json()["type"] == "session.state"
            ws.send_json({"type": "brand.logo", "image": "data:image/png;base64,iVBORw0KGgo="})
            saved = recv_until(ws, "brand.logo.saved")
            assert saved["type"] == "brand.logo.saved"

        assert client.get(f"/api/projects/{pid}/versions").json()[0]["label"] == "Brand logo"
