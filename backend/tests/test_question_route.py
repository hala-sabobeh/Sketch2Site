import json

from app.config import settings
from app.main import app
from app.pipeline import edit
from tests.helpers import OwnerClient as TestClient


def test_plain_questions_take_the_short_route():
    for message in ("How do I publish my site?", "Which colors work best for a bakery?",
                    "كيف أسعّر منتجاتي؟", "what is 15% of 240?"):
        assert edit.is_plain_question(message), message


def test_requests_to_change_the_site_keep_the_full_route():
    for message in ("can you add a map?", "make it 3 pages", "غير اللون للأزرق؟", "Add a menu",
                    "What is https://example.com about?", "shu 7lw tghayer el lon?"):
        assert not edit.is_plain_question(message), message
    assert not edit.is_plain_question("What is on this photo?", ["/api/public/images/p/a.png"])


def test_the_short_request_lists_sections_not_the_whole_page():
    from app.schemas import LayoutNode
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:s", type="section", children=[LayoutNode(id="u:h", type="heading", text="Our menu"),
                                                        LayoutNode(id="u:p", type="paragraph", text="Fresh bread")])])
    messages = edit.ask_messages(tree, [], "What should I add?", {"phone": "059 000 1234"})
    request = messages[-1]["content"]
    assert '- section: "Our menu" (Fresh bread)' in request and "u:s" not in request
    assert "- phone: 059 000 1234" in request
    assert len(messages[0]["content"]) < 5000


class QuestionLLM:
    def __init__(self, first):
        self.first, self.calls = first, []

    async def stream(self, task, messages, info, **kw):
        self.calls.append(("stream", len(messages[0]["content"])))
        info.model = "fake"
        info.chunks.append(self.first)
        yield self.first
        info.text = self.first

    async def complete_json(self, task, messages, **kw):
        from types import SimpleNamespace
        self.calls.append(("full", len(messages[0]["content"])))
        return {"reply": "Your menu section lists three breads.", "edits": []}, SimpleNamespace(model="fake")

    def free_limit_until(self):
        return None


def _ask(monkeypatch, fake, text):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": text})
            while (message := ws.receive_json())["type"] != "chat.reply":
                pass
    return message


def test_a_question_is_answered_with_one_short_call(monkeypatch):
    answer = json.dumps({"reply": "Approve marks a version ready; Publish puts it online.", "needs_page": False,
                         "edits": [{"op": "theme", "theme_id": "bold"}], "suggestions": []})
    fake = QuestionLLM(answer)
    message = _ask(monkeypatch, fake, "What is the difference between Approve and Publish?")
    assert [kind for kind, _ in fake.calls] == ["stream"] and fake.calls[0][1] < 5000
    assert message["text"].startswith("Approve marks") and message["applied"] == 0


def test_a_question_that_needs_the_page_is_asked_again_in_full(monkeypatch):
    fake = QuestionLLM(json.dumps({"reply": "", "needs_page": True, "edits": [], "suggestions": []}))
    message = _ask(monkeypatch, fake, "What does my menu say?")
    assert [kind for kind, _ in fake.calls] == ["stream", "full"] and fake.calls[1][1] > 20000
    assert message["text"] == "Your menu section lists three breads."


def test_a_complete_answer_in_broken_json_is_kept_without_asking_again(monkeypatch):
    broken = '{"reply": "Messages from the form are in the Orders panel.", "needs_page": false, "edits": [], "suggestions": ["Add'
    fake = QuestionLLM(broken)
    message = _ask(monkeypatch, fake, "Where do messages from the form go?")
    assert [kind for kind, _ in fake.calls] == ["stream"]
    assert message["text"] == "Messages from the form are in the Orders panel."


def test_an_answer_cut_off_midway_is_asked_again_in_full(monkeypatch):
    fake = QuestionLLM('{"reply": "Messages from the form are in')
    message = _ask(monkeypatch, fake, "Where do messages from the form go?")
    assert [kind for kind, _ in fake.calls] == ["stream", "full"]
    assert message["text"] == "Your menu section lists three breads."
