import json

from app.config import settings
from app.main import app
from app.pipeline import edit
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient


def test_undone_requests_are_listed_in_the_request():
    tree = LayoutNode(id="page", type="page")
    request = edit.build_messages(tree, PageStyle(), "clean", [], "make the title bigger",
                                  undone=["Make the whole site dark"])[-1]["content"]
    assert "The user undid what you did for these recent requests" in request
    assert "- Make the whole site dark" in request
    assert "undid" not in edit.build_messages(tree, PageStyle(), "clean", [], "hi")[-1]["content"]


class DarkThemeLLM:
    def __init__(self):
        self.requests = []

    async def stream(self, task, messages, info, **kw):
        self.requests.append(messages[-1]["content"])
        text = json.dumps({"reply": "Switched to the bold theme.", "is_question": False,
                           "edits": [{"op": "theme", "theme_id": "bold"}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        raise AssertionError("no second call expected")

    def free_limit_until(self):
        return None


def _send(ws, text):
    ws.send_json({"type": "chat.message", "text": text})
    while ws.receive_json()["type"] != "chat.reply":
        pass


def test_an_undone_change_is_remembered_for_the_next_requests(monkeypatch):
    import app.realtime.ai_scheduler as sched
    fake = DarkThemeLLM()
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        client.post(f"/api/projects/{pid}/versions", json={"label": "Starting page"})
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            _send(ws, "Make the whole site dark")
            assert client.post(f"/api/projects/{pid}/undo").status_code == 200
            _send(ws, "Change the look of the buttons")
        assert client.get(f"/api/projects/{pid}").json()["theme_id"] == "bold"
    assert "undid" not in fake.requests[0]
    assert "- Make the whole site dark" in fake.requests[1]


def test_undoing_a_drawing_change_is_not_listed(monkeypatch):
    from app.realtime.session import manager
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        client.post(f"/api/projects/{pid}/versions", json={"label": "Starting page"})
        client.post(f"/api/projects/{pid}/versions", json={"label": "Manual save"})
        assert client.post(f"/api/projects/{pid}/undo").status_code == 200
        assert manager.get(pid).undone == []
