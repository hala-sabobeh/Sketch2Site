import json

from app.config import settings
from app.llm.client import LLMResult
from app.main import app
from app.pipeline.edit import MISSING_EDITS_NOTE, claims_change
from tests.helpers import OwnerClient as TestClient

CART = {"op": "add", "node": {"type": "heading", "text": "Your cart"}}


class EmptyClaimLLM:
    def __init__(self, retry_edits):
        self.retry_edits = retry_edits
        self.retries = []

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "Added a cart where people can pick pastries.", "is_question": False,
                           "edits": [], "suggestions": []})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        self.retries.append(messages[-1]["content"])
        raw = {"reply": "Added the cart.", "is_question": False, "edits": self.retry_edits, "suggestions": []}
        return raw, LLMResult(text=json.dumps(raw), model="fake", latency_ms=1)


def _chat(monkeypatch, fake, text="Add a cart"):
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


def test_claims_are_recognised_in_both_languages():
    assert claims_change("Added a cart.") and claims_change("ضفت سلة للموقع")
    assert not claims_change("A cart needs a widget. Want one?")


def test_a_claim_without_edits_is_asked_again_and_applied(monkeypatch):
    fake = EmptyClaimLLM([CART])
    message = _chat(monkeypatch, fake)
    assert message["applied"] == 1 and message["text"] == "Added the cart."
    assert MISSING_EDITS_NOTE in fake.retries[0]


def test_a_claim_that_stays_empty_is_reported_honestly(monkeypatch):
    message = _chat(monkeypatch, EmptyClaimLLM([]))
    assert message["applied"] == 0 and "nothing changed" in message["text"]


def test_an_honest_second_answer_is_kept(monkeypatch):
    class HonestRetry(EmptyClaimLLM):
        async def complete_json(self, task, messages, **kw):
            raw = {"reply": "A cart needs a widget. I can add one if you like.", "is_question": False, "edits": []}
            return raw, LLMResult(text=json.dumps(raw), model="fake", latency_ms=1)

    message = _chat(monkeypatch, HonestRetry([]))
    assert message["applied"] == 0 and message["text"].startswith("A cart needs a widget")
