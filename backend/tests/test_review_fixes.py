import asyncio

from app.config import settings
from app.main import app
from app.pipeline.layout_to_html import render_html
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient


def test_photos_cannot_take_over_the_page():
    page = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:s", type="section", children=[LayoutNode(id="u:p", type="paragraph", text="Hello")])])
    html = render_html(page, "clean", PageStyle())
    assert ".page img:not(.logo-image){max-height:min(560px,75vh)!important" in html


class SlowLLM:
    async def stream(self, task, messages, info, **kw):
        await asyncio.sleep(5)
        yield ""

    async def complete_json(self, task, messages, **kw):
        await asyncio.sleep(5)

    def free_limit_until(self):
        return None


def test_a_slow_model_gets_a_clear_message(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", SlowLLM())
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "chat_timeout_s", 0.2)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "Add a menu section"})
            while (message := ws.receive_json())["type"] != "chat.reply":
                pass
    assert message["error"] is True and message["text"].startswith("The AI took too long to answer")
