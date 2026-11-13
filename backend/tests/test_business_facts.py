import json

from app.config import settings
from app.main import app
from app.pipeline import edit
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient


def test_phone_and_email_are_picked_up_from_the_message():
    found = edit.facts_in_text("Call us on +970 59 000 1234 or write to info@zeitouna.ps")
    assert found == {"phone": "+970 59 000 1234", "email": "info@zeitouna.ps"}


def test_dates_prices_and_years_are_not_taken_for_phone_numbers():
    assert edit.facts_in_text("Open since 2019-04-12, cushions from 120 shekels, 10am to 8pm") == {}


def test_model_facts_are_cleaned_and_limited_to_known_keys():
    raw = {"phone": " 059 000  1234 ", "hours": "Sat-Thu 10am-8pm", "password": "x", "address": 5, "email": ""}
    assert edit.clean_facts(raw) == {"phone": "059 000 1234", "hours": "Sat-Thu 10am-8pm", "address": "5"}
    assert edit.clean_facts("phone") == {}


def test_new_facts_replace_old_ones_and_keep_the_rest():
    known = {"phone": "059 000 1234", "address": "Al-Irsal Street, Ramallah"}
    merged = edit.remember_facts(known, "our new number is 0598 765 432", {"hours": "Daily 9am-9pm"})
    assert merged == {"phone": "0598 765 432", "address": "Al-Irsal Street, Ramallah", "hours": "Daily 9am-9pm"}
    assert edit.remember_facts(known, "make the title bigger", {}) is known


def test_saved_facts_are_sent_with_every_request():
    tree = LayoutNode(id="page", type="page", children=[])
    facts = {"phone": "+970 59 000 1234", "hours": "Sat-Thu 10am-8pm"}
    request = edit.build_messages(tree, PageStyle(), "clean", [], "add a contact section", facts=facts)[-1]["content"]
    assert "- phone: +970 59 000 1234" in request and "- hours: Sat-Thu 10am-8pm" in request
    assert request.index("Business facts") < request.index("User: add a contact section")
    plain = edit.build_messages(tree, PageStyle(), "clean", [], "hi")[-1]["content"]
    assert "Business facts" not in plain


class FactsLLM:
    def __init__(self):
        self.requests = []

    async def stream(self, task, messages, info, **kw):
        self.requests.append(messages[-1]["content"])
        if len(self.requests) == 1:
            text = json.dumps({"reply": "Noted.", "is_question": False, "edits": [],
                               "facts": {"address": "Al-Irsal Street, Ramallah"}})
        else:
            text = json.dumps({"reply": "Added a contact section.", "is_question": False, "edits": [
                {"op": "add", "node": {"type": "section", "children": [
                    {"type": "paragraph", "text": "Al-Irsal Street, Ramallah"}]}}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        raise AssertionError("no second call expected")

    def free_limit_until(self):
        return None


def test_facts_from_one_message_reach_the_next_and_survive_a_reload(monkeypatch):
    import app.realtime.ai_scheduler as sched
    fake = FactsLLM()
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            for text in ("We are on Al-Irsal Street in Ramallah, phone 059 000 1234", "add a contact section"):
                ws.send_json({"type": "chat.message", "text": text})
                while ws.receive_json()["type"] != "chat.reply":
                    pass
        from app.realtime.session import ProjectSession
        from app.db.database import db_session
        from app.db.models import Project
        with db_session() as db:
            saved = ProjectSession(db.get(Project, pid)).facts
    assert "- address: Al-Irsal Street, Ramallah" in fake.requests[1]
    assert "- phone: 059 000 1234" in fake.requests[1]
    assert saved == {"phone": "059 000 1234", "address": "Al-Irsal Street, Ramallah"}
