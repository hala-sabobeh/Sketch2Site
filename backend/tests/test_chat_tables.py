import json

from app.config import settings
from app.llm.client import LLMResult
from app.llm.prompts import outline
from app.main import app
from app.pipeline import edit
from app.schemas import LayoutNode, Overlay
from app.site_setup import table_from_chat, tables_note
from tests.helpers import OwnerClient as TestClient

FORM = {"content-type": "application/x-www-form-urlencoded"}
CAPACITY = {"capacity": {"per": ["date", "time"], "limit": 6, "sum_field": "guests"}}
BOOKING_FORM = {"op": "add", "node": {"type": "form", "table": "bookings", "children": [
    {"type": "heading", "text": "احجز طاولة"},
    {"type": "input", "text": "الاسم", "props": {"name": "name", "required": True}},
    {"type": "input", "text": "رقم الهاتف", "props": {"name": "phone", "input_type": "tel"}},
    {"type": "input", "text": "التاريخ", "props": {"name": "date", "input_type": "date"}},
    {"type": "input", "text": "الوقت", "props": {"name": "time", "input_type": "time"}},
    {"type": "input", "text": "عدد الأشخاص", "props": {"name": "guests", "input_type": "number"}},
    {"type": "button", "text": "احجز"}]}}
SLOT_TEXT = {"op": "add", "node": {"type": "paragraph", "text": "ليلة رأس السنة: باقي {left} أماكن",
                                   "live": {"table": "bookings", "slot": {"date": "2026-12-31", "time": "20:00"}}}}


class TableChatLLM:
    """Answers one chat message with the given edits, as the model would."""

    def __init__(self, edits, reply="جهزتلك نموذج الحجز."):
        self.edits = edits
        self.reply = reply

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": self.reply, "is_question": False, "edits": self.edits, "suggestions": []},
                          ensure_ascii=False)
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        raw = {"reply": self.reply, "is_question": False, "edits": [], "suggestions": []}
        return raw, LLMResult(text=json.dumps(raw), model="fake", latency_ms=1)


def chat(monkeypatch, client, pid, fake, text):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", fake)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    with client.websocket_connect(f"/ws/projects/{pid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "chat.message", "text": text})
        while (message := ws.receive_json())["type"] != "chat.reply":
            pass
    return message


def test_the_chat_sets_up_bookings_with_a_form_and_live_places(monkeypatch):
    fake = TableChatLLM([{"op": "table", "template": "bookings", "rules": CAPACITY}, BOOKING_FORM, SLOT_TEXT])
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        reply = chat(monkeypatch, client, pid, fake, "بدي نموذج حجز، 6 أشخاص كحد أقصى لكل موعد")
        assert reply["applied"] == 3
        [table] = client.get(f"/api/projects/{pid}/tables").json()
        assert table["title"] == "الحجوزات" and table["rules"]["capacity"]["limit"] == 6
        assert {f["name"]: f["label"] for f in table["fields"]}["guests"] == "عدد الأشخاص"

        client.post(f"/api/projects/{pid}/approve")
        client.post(f"/api/projects/{pid}/publish", json={"site_name": "chat-bookings"})
        html = client.get("/sites/chat-bookings/").text
        assert f'action="/api/public/records/{pid}/bookings"' in html
        assert 'type="date" name="date"' in html and 'type="time" name="time"' in html
        assert "ليلة رأس السنة: باقي 6 أماكن" in html

        booking = {"name": "ريم خليل", "phone": "0599 123 456", "date": "2026-12-31", "time": "20:00", "guests": "4"}
        assert client.post(f"/api/public/records/{pid}/bookings", data=booking, headers=FORM).status_code == 201
        assert "ليلة رأس السنة: باقي 2 أماكن" in client.get("/sites/chat-bookings/").text


def test_a_failed_table_op_is_reported_back_to_the_chat(monkeypatch):
    bad = {"op": "table", "template": "bookings", "rules": {"capacity": {"per": ["day"], "limit": 6}}}
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        reply = chat(monkeypatch, client, pid, TableChatLLM([bad], reply="Done."), "Limit bookings to 6 a day")
        assert reply["applied"] == 0
        assert client.get(f"/api/projects/{pid}/tables").json() == []


def test_table_ops_create_once_and_then_only_change_rules():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        assert table_from_chat(pid, {"op": "table", "template": "stock"}, arabic=False) is None
        orders = {"op": "table", "name": "preorders", "title": "Pre-orders", "fields": [
            {"name": "item", "label": "Item", "required": True}, {"name": "quantity", "label": "Quantity", "type": "number"}],
            "rules": {"stock": {"table": "stock", "item_field": "item", "amount_field": "quantity"}}}
        assert table_from_chat(pid, orders, arabic=False) is None
        assert table_from_chat(pid, {"op": "table", "template": "bookings"}, arabic=False) is None
        assert table_from_chat(pid, {"op": "table", "template": "bookings", "rules": CAPACITY}, arabic=False) is None
        tables = {t["name"]: t for t in client.get(f"/api/projects/{pid}/tables").json()}
        assert tables["stock"]["rules"]["visitors"] is False and tables["preorders"]["rules"]["visitors"] is True
        assert tables["bookings"]["rules"]["visitors"] is True and tables["bookings"]["rules"]["capacity"]["limit"] == 6
        assert tables["stock"]["title"] == "Stock"

        note = tables_note(pid)
        assert "bookings" in note and "at most 6 per date+time counting guests" in note
        assert "takes from stock table stock" in note and "owner only" in note


def test_table_ops_that_cannot_work_say_why():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        assert "unknown template" in table_from_chat(pid, {"op": "table", "template": "menu"}, arabic=False)
        assert "name" in table_from_chat(pid, {"op": "table", "name": "الحجوزات", "fields": [
            {"name": "name", "label": "Name"}]}, arabic=True)
        card = {"op": "table", "name": "payments", "fields": [{"name": "card_number", "label": "Card number"}]}
        assert table_from_chat(pid, card, arabic=False) is not None
        stockless = {"op": "table", "name": "preorders", "fields": [{"name": "item", "label": "Item"}],
                     "rules": {"stock": {"table": "stock", "item_field": "item"}}}
        assert "not another table" in table_from_chat(pid, stockless, arabic=False)
        assert client.get(f"/api/projects/{pid}/tables").json() == []


def test_existing_forms_and_text_can_be_connected():
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="shape:f", type="form", children=[LayoutNode(id="shape:i", type="input", text="Name")]),
        LayoutNode(id="shape:p", type="paragraph", text="Knafeh today"),
        LayoutNode(id="shape:c", type="card")])
    user = Overlay()
    result = edit.apply_edits([
        {"op": "connect", "target": "shape:f", "table": "bookings"},
        {"op": "live", "target": "shape:p", "text": "Knafeh: {left} left", "live": {"table": "stock", "item": "Knafeh"}},
        {"op": "connect", "target": "shape:c", "table": "bookings"},
        {"op": "connect", "target": "shape:f", "table": "Bookings!"},
        {"op": "live", "target": "shape:p", "live": {"table": "stock"}}], user, tree)
    assert result.applied == 2 and result.skipped == 3
    assert user.nodes["shape:f"].props == {"table": "bookings"}
    assert user.nodes["shape:p"].text == "Knafeh: {left} left"

    from app.pipeline.compose import compose
    composed, _ = compose(tree, Overlay(), user)
    lines = outline(composed)
    assert "table=bookings" in lines and '"item": "Knafeh"' in lines


def test_new_parts_keep_only_valid_table_and_live_settings():
    budget = [50]
    form = edit._build_node({"type": "form", "table": "no such!", "children": [
        {"type": "input", "text": "Date", "props": {"name": "date", "input_type": "date"}}]}, 1, budget)
    assert "table" not in form.props and form.children[0].props["input_type"] == "date"
    text = edit._build_node({"type": "paragraph", "text": "x", "live": {"table": "stock", "item": ""}}, 1, budget)
    assert "live" not in text.props
    card = edit._build_node({"type": "card", "live": {"table": "stock", "item": "Knafeh"}}, 1, budget)
    assert "live" not in card.props


def test_the_chat_is_told_about_the_site_tables(monkeypatch):
    seen = []

    class Recorder(TableChatLLM):
        async def stream(self, task, messages, info, **kw):
            seen.append(messages[-1]["content"] if isinstance(messages[-1]["content"], str)
                        else json.dumps(messages[-1]["content"]))
            async for chunk in super().stream(task, messages, info, **kw):
                yield chunk

    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        table_from_chat(pid, {"op": "table", "template": "bookings", "rules": CAPACITY}, arabic=False)
        chat(monkeypatch, client, pid, Recorder([], reply="Sure."), "Add a booking form to the page")
    assert seen and "Tables this site already has:" in seen[0] and "bookings" in seen[0]
