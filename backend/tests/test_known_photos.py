import json
from types import SimpleNamespace

from app.config import settings
from app.main import app
from app.pipeline import edit
from app.realtime.session import manager
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient

PHOTO = "https://upload.wikimedia.org/wikipedia/commons/a/a5/Knafeh_khishneh.jpg"
OTHER = "https://example.com/stock-cake.jpg"


def card_html(name: str, price: str, photo: str = PHOTO) -> str:
    return f'<div class="sweet"><img src="{photo}" alt="{name}"><h3>{name}</h3><p>{price}</p></div>'


def test_photos_already_on_the_page_are_known_and_new_ones_are_not():
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:k", type="card", html=card_html("Knafeh", "18 ₪")),
        LayoutNode(id="u:hero", type="section", css={"background-image": "url(https://example.com/hero.jpg)"}),
    ])
    known = edit.page_media(tree, PageStyle())
    kept, removed = edit.strip_invented_images(
        {"op": "html", "target": "u:k", "html": card_html("كنافة", "18 ₪")}, known)
    assert removed == 0 and PHOTO in kept["html"]
    assert "https://example.com/hero.jpg" in known
    _, removed = edit.strip_invented_images(
        {"op": "html", "target": "u:k", "html": card_html("كنافة", "18 ₪", OTHER)}, known)
    assert removed == 1


class TranslatingLLM:
    def __init__(self, target):
        self.target = target

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "ترجمت الموقع.", "is_question": False, "edits": [
            {"op": "html", "target": self.target, "html": card_html("كنافة", "18 ₪")}]}, ensure_ascii=False)
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        return {"reply": "", "edits": []}, SimpleNamespace(model="fake")

    def free_limit_until(self):
        return None


def test_translating_a_card_keeps_a_linked_photo_that_left_the_chat_long_ago(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        session = manager.get(pid)
        tree, _ = session.composed()
        edit.apply_edits([{"op": "add", "node": {"type": "card", "html": card_html("Knafeh", "18 ₪")}}],
                         session.user_overlay, tree)
        target = session.user_overlay.additions[-1].node.id
        monkeypatch.setattr(sched, "llm", TranslatingLLM(target))
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "ترجم الموقع كله للعربي"})
            while (reply := ws.receive_json())["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert "كنافة" in html and PHOTO in html
    assert "لسا ما عندي هاي الصورة" not in reply["text"]
