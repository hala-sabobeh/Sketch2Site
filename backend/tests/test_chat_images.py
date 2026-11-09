import json

import pytest

from app.config import settings
from app.limits import limiter
from app.llm.client import LLMResult
from app.main import app
from app.pipeline.edit import build_messages, with_attachments
from app.realtime.session import manager
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
REPLY = json.dumps({"reply": "It is a menu with three items.", "is_question": False, "edits": []})


class RecordingLLM:
    def __init__(self, text=REPLY):
        self.calls = []
        self.text = text

    async def stream(self, task, messages, info, **kw):
        self.calls.append((task, messages))
        info.model = "fake"
        info.chunks.append(self.text)
        info.text = self.text
        yield self.text

    async def complete_json(self, task, messages, **kw):
        self.calls.append((task, messages))
        return json.loads(self.text), LLMResult(text=self.text, model="fake", latency_ms=1)


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    import app.realtime.ai_scheduler as sched
    limiter.reset()
    llm = RecordingLLM()
    monkeypatch.setattr(sched, "llm", llm)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "uploads_dir", tmp_path)
    return llm


def upload(client, pid, content=PNG):
    return client.post(f"/api/projects/{pid}/images", content=content).json()["url"]


def send(client, pid, message):
    with client.websocket_connect(f"/ws/projects/{pid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "chat.message", **message})
        while True:
            reply = ws.receive_json()
            if reply["type"] in {"chat.reply", "error"}:
                return reply


def test_attached_image_is_shown_to_a_vision_model(fake):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, pid)
        reply = send(client, pid, {"text": "make a menu section from this", "images": [url]})
    task, messages = fake.calls[0]
    parts = messages[-1]["content"]
    assert reply["type"] == "chat.reply" and task == "chat_vision"
    assert parts[0]["type"] == "text" and url in parts[0]["text"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_attached_image_is_not_put_on_the_page_unless_asked(fake):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, pid)
        send(client, pid, {"text": "make my site look like this", "images": [url]})
        assert url not in client.get(f"/api/projects/{pid}").json()["html"]


def test_attached_image_stays_in_the_conversation(fake):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, pid)
        send(client, pid, {"text": "what is this?", "images": [url]})
        assert manager.get(pid).history()[0]["text"] == f"what is this?\n[image] {url}"


def test_an_image_can_be_sent_without_text(fake):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, pid)
        reply = send(client, pid, {"text": "", "images": [url]})
    assert reply["type"] == "chat.reply"
    assert "without a message" in fake.calls[0][1][-1]["content"][0]["text"]


def test_text_only_messages_still_use_the_normal_model(fake):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        send(client, pid, {"text": "hello"})
    assert fake.calls[0][0] == "chat" and isinstance(fake.calls[0][1][-1]["content"], str)


@pytest.mark.parametrize("images", [
    ["/api/public/images/other/0123456789abcdef0123456789abcdef.png"],
    ["https://x.test/a.png"],
    ["/etc/passwd"],
    "not a list",
])
def test_images_from_elsewhere_are_refused(fake, images):
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        reply = send(client, pid, {"text": "look", "images": images})
    assert reply["type"] == "error" and fake.calls == []


def test_another_sites_image_is_refused(fake):
    with TestClient(app) as client:
        mine = client.post("/api/projects", json={}).json()["id"]
        theirs = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, theirs)
        reply = send(client, mine, {"text": "look", "images": [url]})
    assert reply["type"] == "error" and "not found" in reply["message"] and fake.calls == []


def test_too_many_images_are_refused(fake, monkeypatch):
    monkeypatch.setattr(settings, "max_chat_images", 1)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        first, second = upload(client, pid), upload(client, pid, PNG + b"x")
        reply = send(client, pid, {"text": "look", "images": [first, second]})
    assert reply["type"] == "error" and "up to 1" in reply["message"]


def test_broken_reply_retry_keeps_the_image(fake):
    fake.text = '{"reply": "Built", "edits": [{"op": "title", "text": "A"}, {"op": "add", "node": {"type": "head'
    good = json.dumps({"reply": "Built the menu.", "edits": [{"op": "title", "text": "Menu"}]})

    async def complete_json(task, messages, **kw):
        fake.calls.append((task, messages))
        return json.loads(good), LLMResult(text=good, model="fake", latency_ms=1)

    fake.complete_json = complete_json
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        url = upload(client, pid)
        send(client, pid, {"text": "build this menu", "images": [url]})
    task, messages = fake.calls[-1]
    assert task == "chat_vision" and messages[-1]["content"][1]["type"] == "image_url"


def test_messages_without_images_are_unchanged():
    messages = build_messages(LayoutNode(id="page", type="page"), PageStyle(), "clean", [], "hi")
    assert isinstance(messages[-1]["content"], str) and "Attached images" not in messages[-1]["content"]
    assert with_attachments("hi", []) == "hi"
    assert with_attachments("", ["/a"]) == "[image] /a"
