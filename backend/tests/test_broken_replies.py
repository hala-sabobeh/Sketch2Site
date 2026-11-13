import json

from app.config import settings
from app.main import app
from app.pipeline.edit import salvage_edits
from tests.helpers import OwnerClient as TestClient

NAV = '{"op": "add", "node": {"type": "navbar", "children": [{"type": "logo", "text": "Iron House"}]}'
HERO = '{"op": "add", "node": {"type": "section", "children": [{"type": "heading", "text": "Train hard"}]}}'
FOOT = '{"op": "add", "node": {"type": "footer", "children": [{"type": "paragraph", "text": "© 2026"}]}}'


def test_each_edit_is_repaired_on_its_own():
    missing_brace = '{"reply": "Built it.", "edits": [' + NAV + ', ' + HERO + ', ' + FOOT + ']}'
    extra_bracket = '{"reply": "Built it.", "edits": [' + HERO + ']}, ' + FOOT + ']}'
    trailing_comma = '{"edits": [{"op": "add", "node": {"type": "list", "children": [{"type": "link", "text": "a"}, ]}}]}'
    assert [op["node"]["type"] for op in salvage_edits(missing_brace)] == ["navbar", "section", "footer"]
    assert [op["node"]["type"] for op in salvage_edits(extra_bracket)] == ["section", "footer"]
    assert salvage_edits(trailing_comma)[0]["node"]["children"] == [{"type": "link", "text": "a"}]


def test_a_cut_off_edit_is_dropped_rather_than_guessed():
    cut = '{"edits": [' + HERO + ', {"op": "add", "node": {"type": "section", "text": "half'
    assert [op["node"]["type"] for op in salvage_edits(cut)] == ["section"]


class BrokenJsonLLM:
    def __init__(self):
        self.calls = 0

    async def stream(self, task, messages, info, **kw):
        self.calls += 1
        text = '{"reply": "Built your gym site.", "is_question": false, "edits": [' + NAV + ', ' + HERO + ', ' + FOOT + ']}'
        info.model = "fake"
        for index in range(0, len(text), 40):
            info.chunks.append(text[index:index + 40])
            yield text[index:index + 40]
        info.text = text

    async def complete_json(self, task, messages, **kw):
        self.calls += 1
        raise AssertionError("the model should not be asked again")


def test_a_reply_with_broken_brackets_is_repaired_without_asking_again(monkeypatch):
    import app.realtime.ai_scheduler as sched
    fake = BrokenJsonLLM()
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "a site for my gym"})
            while (message := ws.receive_json())["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert fake.calls == 1
    assert message["applied"] == 3 and message["text"] == "Built your gym site."
    assert "Iron House" in html and "Train hard" in html and "© 2026" in html
