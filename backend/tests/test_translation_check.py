import json
from types import SimpleNamespace

from app.config import settings
from app.main import app
from app.pipeline import edit
from app.schemas import LayoutNode
from tests.helpers import OwnerClient as TestClient


def test_translation_requests_and_their_language_are_recognised():
    assert edit.translation_target("ترجم الموقع كله للعربي") == "Arabic"
    assert edit.translation_target("Translate the site to English") == "English"
    assert edit.translation_target("tarjem el site 3arabi") == "Arabic"
    assert edit.translation_target("Make the title bigger") is None


def test_parts_left_in_the_other_language_are_found():
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:h", type="heading", text="مقهى هالة"),
        LayoutNode(id="u:c", type="card", html="<div><h3>Spanish latte</h3><p>16 ₪</p></div>"),
        LayoutNode(id="u:p", type="paragraph", text="+970 59 000 4321"),
        LayoutNode(id="u:m", type="map", text="Al-Irsal Street"),
    ])
    assert edit.untranslated(tree, "Arabic") == [("u:c", "Spanish latte 16 ₪")]
    assert [i for i, _ in edit.untranslated(tree, "English")] == ["u:h"]


class HalfTranslatingLLM:
    def __init__(self):
        self.follow_ups = []

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "ترجمت الموقع.", "is_question": False, "edits": [
            {"op": "add", "node": {"type": "section", "children": [
                {"type": "heading", "text": "قائمتنا"}, {"type": "paragraph", "text": "Fresh bread every morning"}]}}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        request = messages[-1]["content"]
        self.follow_ups.append(request)
        note = request[request.index("NOT translated yet"):]
        missed = next(line[3:line.index("]")] for line in note.splitlines()
                      if line.startswith("- [") and "Fresh bread every morning" in line)
        return ({"reply": "تم.", "edits": [{"op": "text", "target": missed, "text": "خبز طازج كل صباح"}]},
                SimpleNamespace(model="fake"))

    def free_limit_until(self):
        return None


def test_missed_parts_are_sent_back_once_to_be_translated(monkeypatch):
    import app.realtime.ai_scheduler as sched
    fake = HalfTranslatingLLM()
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "ترجم الموقع كله للعربي"})
            while ws.receive_json()["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert len(fake.follow_ups) == 1 and "NOT translated yet" in fake.follow_ups[0]
    assert "خبز طازج كل صباح" in html and "Fresh bread every morning" not in html
