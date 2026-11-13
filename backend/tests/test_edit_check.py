import json
from types import SimpleNamespace

from app.config import settings
from app.main import app
from app.pipeline import edit
from app.schemas import LayoutNode, Overlay
from tests.helpers import OwnerClient as TestClient


def _tree():
    return LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:hero", type="section", children=[LayoutNode(id="u:title", type="heading", text="Welcome")])])


def test_each_skipped_edit_says_why():
    result = edit.apply_edits([
        {"op": "text", "target": "u:missing", "text": "Hello"},
        {"op": "paint", "target": "u:title"},
        {"op": "text", "target": "u:title"},
        {"op": "text", "target": "u:title", "text": "Zeitouna Home"},
    ], Overlay(), _tree())
    assert result.applied == 1 and result.skipped == 3
    assert result.problems == [
        'text on "u:missing": no element on the current page has this id',
        'paint on "u:title": this op does not exist',
        'text on "u:title": required fields were missing or not allowed for this element',
    ]


def test_the_fix_note_lists_the_problems():
    note = edit.fix_note(['text on "u:missing": no element on the current page has this id'])
    assert '- text on "u:missing": no element on the current page has this id' in note
    assert "Send only the edits that finish the request" in note


class WrongIdLLM:
    def __init__(self):
        self.fix_requests = []

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "Added your opening hours.", "is_question": False, "edits": [
            {"op": "add", "node": {"type": "section", "children": [{"type": "heading", "text": "Visit us"}]}},
            {"op": "text", "target": "u:nowhere", "text": "Sat-Thu 10am-8pm"}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        request = messages[-1]["content"]
        self.fix_requests.append(request)
        visit = next(line.split(" ")[0].strip("- ") for line in request.splitlines() if "Visit us" in line)
        return {"reply": "Fixed.", "edits": [{"op": "add", "inside": visit, "node": {
            "type": "paragraph", "text": "Sat-Thu 10am-8pm"}}]}, SimpleNamespace(model="fake")

    def free_limit_until(self):
        return None


def test_failed_edits_are_sent_back_once_with_the_reason(monkeypatch):
    import app.realtime.ai_scheduler as sched
    fake = WrongIdLLM()
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "add our opening hours, Sat-Thu 10am-8pm"})
            while (message := ws.receive_json())["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert len(fake.fix_requests) == 1
    assert 'text on "u:nowhere": no element on the current page has this id' in fake.fix_requests[0]
    assert "Sat-Thu 10am-8pm" in html
    assert message["text"] == "Added your opening hours."
