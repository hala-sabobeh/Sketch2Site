import json

from app.config import settings
from app.llm.client import LLMResult
from app.llm.prompts import CHAT_SYSTEM
from app.main import app
from app.pipeline.edit import build_messages, partial_reply, recover_reply
from app.schemas import LayoutNode, PageStyle
from tests.helpers import OwnerClient as TestClient

ANSWER = ("Three steps:\n- **Cost**: ingredients and packaging.\n- **Margin**: about 3x.\n"
          "- **Market**: compare nearby shops. Say \"go\" and I'll add prices.")


def test_reply_is_shown_while_it_is_still_arriving():
    assert partial_reply('{"reply": "Hel') == "Hel"
    assert partial_reply('{"reply": "line\\nnext \\"quoted\\" \\u0645') == 'line\nnext "quoted" م'
    assert partial_reply('{"reply": "done", "edits": [') == "done"
    assert partial_reply('{"reply": "cut at \\') == "cut at "
    assert partial_reply('{"reply": "cut at \\u06') == "cut at "
    assert partial_reply('{"edits": []') is None


def test_recovered_reply_keeps_line_breaks_and_quotes():
    broken = '{"reply": "- one\\n- \\"two\\"", "is_question": false, "edits": [{"op": "ti'
    assert recover_reply(broken) == ('- one\n- "two"', False)


def test_prompt_allows_full_answers_and_asks_for_refusals_of_deception():
    assert "Questions and conversation" in CHAT_SYSTEM
    assert "1-2 short sentences to the user" not in CHAT_SYSTEM
    assert "copy a real company, bank or brand" in CHAT_SYSTEM


def test_long_answers_stay_in_the_conversation():
    history = [{"role": "assistant", "text": "x" * 3500}]
    messages = build_messages(LayoutNode(id="page", type="page"), PageStyle(), "clean", history, "and then?")
    assert len(messages[1]["content"]) == 3500


class AnsweringLLM:
    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": ANSWER, "is_question": False, "edits": [], "suggestions": ["Add prices"]})
        info.model = "fake"
        for index in range(0, len(text), 5):
            chunk = text[index:index + 5]
            info.chunks.append(chunk)
            yield chunk
        info.text = text


def test_questions_are_answered_in_full_and_streamed(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", AnsweringLLM())
    monkeypatch.setattr(sched, "DRAFT_INTERVAL_S", 0)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "how do I price my cakes?"})
            drafts = []
            while (message := ws.receive_json())["type"] != "chat.reply":
                if message["type"] == "chat.delta":
                    drafts.append(message["text"])
        versions = client.get(f"/api/projects/{pid}/versions").json()
    assert message["text"] == ANSWER and message["applied"] == 0
    assert len(drafts) > 3 and all(ANSWER.startswith(draft) for draft in drafts)
    assert versions == []


def test_a_page_that_is_only_a_drawing_gets_a_note_to_build_on_it():
    from app.pipeline.edit import DRAWING_NOTE
    drawn = LayoutNode(id="page", type="page", children=[LayoutNode(id="shape:a", type="section")])
    built = LayoutNode(id="page", type="page", children=[LayoutNode(id="shape:a", type="section"),
                                                         LayoutNode(id="u:b", type="section")])
    assert DRAWING_NOTE in build_messages(drawn, PageStyle(), "clean", [], "make a site")[-1]["content"]
    assert DRAWING_NOTE not in build_messages(built, PageStyle(), "clean", [], "make a site")[-1]["content"]
