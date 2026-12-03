import json
from types import SimpleNamespace

from app.config import settings
from app.main import app
from app.ml import photo_match
from app.pipeline import edit
from app.realtime.session import manager
from app.schemas import LayoutNode, Overlay
from tests.helpers import OwnerClient as TestClient

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PHOTO = "/api/public/images/p1/knafeh.jpg"


def card(id, name, price, html=False, photo=None):
    if html:
        img = f'<img src="{photo}" alt="">' if photo else ""
        return LayoutNode(id=id, type="card", html=f'<div class="item">{img}<h3>{name}</h3><p>{price}</p></div>')
    children = [LayoutNode(id=f"{id}:h", type="heading", text=name), LayoutNode(id=f"{id}:p", type="paragraph", text=price)]
    if photo:
        children.insert(0, LayoutNode(id=f"{id}:img", type="image", html=f'<img src="{photo}" alt="">'))
    return LayoutNode(id=id, type="card", children=children)


def test_each_photo_gets_its_own_card_best_fits_first():
    scores = [[0.31, 0.20, 0.18], [0.22, 0.24, 0.30]]
    assert photo_match.assign([1, 2], ["Knafeh", "Manakish", "Date cake"], scorer=lambda p, t: scores) == [(0, 0), (1, 2)]
    assert photo_match.assign([], ["Knafeh"], scorer=lambda p, t: []) is None


def test_cards_without_photos_are_grouped_by_name_across_pages():
    tree = LayoutNode(id="page", type="page", children=[
        card("u:home-knafeh", "Knafeh", "18 ₪"),
        card("u:home-latte", "Spanish latte", "16 ₪", photo=PHOTO),
        card("u:menu-knafeh", "Knafeh", "18 ₪", html=True),
        card("u:menu-manakish", "Manakish", "10 ₪", html=True, photo=PHOTO),
        LayoutNode(id="u:review", type="card", children=[LayoutNode(id="u:q", type="quote", text="Lovely place")]),
    ])
    assert edit.cards_without_photos(tree) == [(["u:home-knafeh", "u:menu-knafeh"], "Knafeh")]


def test_a_photo_goes_on_plain_and_html_cards_alike():
    tree = LayoutNode(id="page", type="page", children=[
        card("u:home-knafeh", "Knafeh", "18 ₪"), card("u:menu-knafeh", "Knafeh", "18 ₪", html=True)])
    user = Overlay()
    assert edit.put_photo_on_cards(PHOTO, ["u:home-knafeh", "u:menu-knafeh"], user, tree) == 2
    from app.pipeline.compose import compose
    composed, _ = compose(tree, Overlay(), user)
    home, menu = composed.find("u:home-knafeh"), composed.find("u:menu-knafeh")
    assert any(n.type == "image" and PHOTO in (n.html or "") for n in home.walk())
    assert menu.html.startswith("<img") and PHOTO in menu.html and "<h3>Knafeh</h3>" in menu.html


class GuessingLLM:
    """Sends each photo to a part id it made up, as the free model did."""

    def __init__(self, photos):
        self.photos = photos

    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "Added the photos to the sweet cards.", "is_question": False, "edits": [
            {"op": "text", "target": f"u:sweet{i}-img", "text": address} for i, address in enumerate(self.photos, 1)]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        return {"reply": "", "edits": [{"op": "text", "target": "u:still-wrong", "text": self.photos[0]}]}, \
            SimpleNamespace(model="fake")

    def free_limit_until(self):
        return None


def test_photos_sent_to_made_up_parts_land_on_the_cards_they_show(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        session = manager.get(pid)
        tree, _ = session.composed()
        edit.apply_edits([{"op": "add", "node": {"type": "section", "children": [
            {"type": "heading", "text": "Sweets"},
            {"type": "card", "children": [{"type": "heading", "text": "Knafeh"}, {"type": "paragraph", "text": "18 ₪"}]},
            {"type": "card", "children": [{"type": "heading", "text": "Manakish"}, {"type": "paragraph", "text": "10 ₪"}]}]}}],
            session.user_overlay, tree)
        manakish = client.post(f"/api/projects/{pid}/images", content=PNG + b"\x01").json()["url"]
        knafeh = client.post(f"/api/projects/{pid}/images", content=PNG + b"\x02").json()["url"]
        monkeypatch.setattr(sched, "llm", GuessingLLM([manakish, knafeh]))
        monkeypatch.setattr(photo_match, "available", lambda: True)
        monkeypatch.setattr(photo_match, "clip_scores", lambda photos, texts: [
            [0.20, 0.31] if photo.name in manakish else [0.30, 0.21] for photo in photos])
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "Put these photos on the sweet cards", "images": [manakish, knafeh]})
            while (reply := ws.receive_json())["type"] != "chat.reply":
                pass
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert html.index(knafeh) < html.index("Knafeh") < html.index(manakish) < html.index("Manakish")
    assert reply["text"] == "Added the photos to the sweet cards."


MENU = "/api/public/images/p1/drinks-menu.jpg"


def drinks_from_a_menu_photo(count, html=False):
    cards = []
    for i, (name, price) in enumerate([("Turkish coffee", "9 ₪"), ("Americano", "12 ₪"), ("Flat white", "15 ₪"),
                                       ("Hot chocolate", "14 ₪")][:count]):
        cards.append(card(f"u:d{i}", name, price, html=html, photo=MENU))
    return LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:latte", type="image", html=f'<img src="{MENU}" alt="">'),
        LayoutNode(id="u:drinks", type="section", children=cards)])


def test_a_menu_photo_copied_onto_every_new_card_is_taken_off():
    from app.pipeline.compose import compose
    tree, user = drinks_from_a_menu_photo(4), Overlay()
    assert edit.drop_repeated_photos(user, tree, {"page", "u:latte"}, [MENU], "Add these drinks to the menu page") == 4
    composed, _ = compose(tree, Overlay(), user)
    assert [n.id for n in composed.walk() if n.type == "image"] == ["u:latte"]
    assert composed.find("u:d0:h").text == "Turkish coffee"


def test_html_cards_lose_only_the_copied_photo():
    from app.pipeline.compose import compose
    tree, user = drinks_from_a_menu_photo(3, html=True), Overlay()
    assert edit.drop_repeated_photos(user, tree, {"page", "u:latte"}, [MENU], "Add these drinks as cards") == 3
    composed, _ = compose(tree, Overlay(), user)
    assert MENU not in composed.find("u:d1").html and "<h3>Americano</h3>" in composed.find("u:d1").html


def test_a_photo_on_two_cards_or_asked_for_everywhere_stays():
    user = Overlay()
    assert edit.drop_repeated_photos(user, drinks_from_a_menu_photo(2), {"page", "u:latte"}, [MENU], "Add these drinks") == 0
    assert edit.drop_repeated_photos(user, drinks_from_a_menu_photo(4), {"page"}, [MENU],
                                     "Use this photo on all the drink cards") == 0
    assert user.nodes == {}
