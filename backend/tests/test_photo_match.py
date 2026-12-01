import json

from app.config import settings
from app.main import app
from app.ml import photo_match
from app.pipeline import edit
from app.schemas import LayoutNode, Overlay
from tests.helpers import OwnerClient as TestClient

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_a_clear_mix_up_is_put_right():
    scores = [[0.20, 0.31],
              [0.30, 0.21]]
    assert photo_match.better_order(scores) == [1, 0]


def test_a_close_call_is_left_to_the_chat():
    scores = [[0.284, 0.276],
              [0.266, 0.268]]
    assert photo_match.better_order(scores) is None


def test_photos_already_in_place_stay():
    assert photo_match.better_order([[0.3, 0.1], [0.1, 0.3]]) is None
    assert photo_match.better_order([[0.3]]) is None


def _card(cid, name, address):
    return LayoutNode(id=cid, type="card", children=[
        LayoutNode(id=f"{cid}:img", type="image", html=f'<img src="{address}">'),
        LayoutNode(id=f"{cid}:h", type="heading", text=name)])


def test_each_photo_is_found_in_its_card_and_can_be_swapped():
    a, b = "/api/public/images/p/" + "a" * 32 + ".jpg", "/api/public/images/p/" + "b" * 32 + ".jpg"
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="u:s", type="section", children=[
        _card("u:c1", "Spanish latte", a), _card("u:c2", "Fresh lemon and mint", b)])])
    assert edit.photo_slots(tree, [a, b]) == [(a, "Spanish latte"), (b, "Fresh lemon and mint")]
    user = Overlay()
    assert edit.swap_photos(user, tree, {a: b, b: a}) == 2
    assert b in user.nodes["u:c1:img"].html and a in user.nodes["u:c2:img"].html


class CardsLLM:
    def __init__(self, first, second):
        self.cards = [("Spanish latte", first), ("Fresh lemon and mint", second)]

    async def stream(self, task, messages, info, **kw):
        cards = [{"type": "card", "children": [{"type": "image", "src": address}, {"type": "heading", "text": name}]}
                 for name, address in self.cards]
        text = json.dumps({"reply": "Added the drink cards.", "is_question": False,
                           "edits": [{"op": "add", "node": {"type": "section", "children": cards}}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        raise AssertionError("no second call expected")

    def free_limit_until(self):
        return None


def test_photos_on_the_wrong_cards_are_moved_after_the_reply(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        lemonade = client.post(f"/api/projects/{pid}/images", content=PNG + b"\x01").json()["url"]
        latte = client.post(f"/api/projects/{pid}/images", content=PNG + b"\x02").json()["url"]
        monkeypatch.setattr(sched, "llm", CardsLLM(lemonade, latte))
        monkeypatch.setattr(photo_match, "available", lambda: True)
        monkeypatch.setattr(photo_match, "clip_scores", lambda photos, texts: [
            [0.20, 0.31] if photo.name in lemonade else [0.30, 0.21] for photo in photos])
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "Put these on the drink cards", "images": [lemonade, latte]})
            while ws.receive_json()["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert html.index(latte) < html.index("Spanish latte") < html.index(lemonade) < html.index("Fresh lemon and mint")


def test_a_photo_address_sent_as_card_text_becomes_the_card_photo():
    from app.pipeline.compose import compose
    a, b = "/api/public/images/p/" + "a" * 32 + ".jpg", "/api/public/images/p/" + "b" * 32 + ".jpg"
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:c1", type="card", children=[LayoutNode(id="u:h", type="heading", text="Spanish latte")])])
    user = Overlay()
    assert edit.apply_edits([{"op": "text", "target": "u:c1", "text": a}], user, tree).applied == 1
    card, _ = compose(tree, Overlay(), user)
    first = card.find("u:c1").children[0]
    assert first.type == "image" and a in first.html and card.find("u:c1").text is None
    assert edit.apply_edits([{"op": "text", "target": "u:c1", "text": b}], user, card).applied == 1
    again, _ = compose(tree, Overlay(), user)
    photos = [n for n in again.find("u:c1").walk() if n.type == "image"]
    assert len(photos) == 1 and b in photos[0].html


def test_several_sections_put_on_top_of_a_box_keep_the_order_they_were_sent():
    from app.pipeline.compose import compose
    from app.schemas import Addition
    drawn = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="shape:box", type="section", children=[LayoutNode(id="shape:label", type="heading", text="Drawn")])])
    user = Overlay(additions=[Addition(node=LayoutNode(id=f"u:{name}", type="section"), position="top", inside="shape:box")
                              for name in ("hero", "drinks", "reviews")])
    page, _ = compose(drawn, Overlay(), user)
    assert [c.id for c in page.find("shape:box").children] == ["u:hero", "u:drinks", "u:reviews", "shape:label"]


def test_several_sections_sent_after_the_same_box_keep_the_order_they_were_sent():
    from app.pipeline.compose import compose
    from app.schemas import Addition
    drawn = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="shape:hero", type="section"), LayoutNode(id="shape:map", type="map", text="Ramallah")])
    user = Overlay(additions=[Addition(node=LayoutNode(id=f"u:{name}", type="section"), after="shape:hero")
                              for name in ("highlights", "drinks", "sweets", "reviews")])
    page, _ = compose(drawn, Overlay(), user)
    assert [c.id for c in page.children] == ["shape:hero", "u:highlights", "u:drinks", "u:sweets", "u:reviews",
                                             "shape:map"]


def test_a_photo_sent_to_a_cards_img_with_a_space_still_reaches_the_card():
    from app.pipeline.compose import compose
    a = "/api/public/images/p/" + "a" * 32 + ".jpg"
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:c1", type="card", children=[LayoutNode(id="u:h", type="heading", text="Knafeh")])])
    user = Overlay()
    for target in ("u:c1 img", "u:c1:image"):
        assert edit.apply_edits([{"op": "text", "target": target, "text": a}], Overlay(), tree).applied == 1
    assert edit.apply_edits([{"op": "text", "target": "u:c1 img", "text": a}], user, tree).applied == 1
    card, _ = compose(tree, Overlay(), user)
    assert a in card.find("u:c1").children[0].html
