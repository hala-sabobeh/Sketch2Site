import itertools

from app.live_values import LiveValue, live_spec, marker
from app.main import app
from app.pipeline import edit
from app.realtime.session import manager
from tests.helpers import OwnerClient as TestClient

FORM = {"content-type": "application/x-www-form-urlencoded"}
BOOKING = {"name": "Rana Khalil", "phone": "0599 123 456", "date": "2026-12-12", "time": "20:00", "guests": "4"}
CAPACITY = {"visitors": True, "capacity": {"per": ["date", "time"], "limit": 6, "sum_field": "guests"}}
_names = itertools.count()


def site_with(client, texts, *tables):
    """A published site whose page holds paragraphs that show live numbers."""
    pid = client.post("/api/projects", json={"name": "Hala's Café"}).json()["id"]
    for body in tables:
        assert client.post(f"/api/projects/{pid}/tables", json=body).status_code == 201, body
    session = manager.get(pid)
    for text, live in texts:
        tree, _ = session.composed()
        edit.apply_edits([{"op": "add", "node": {"type": "paragraph", "text": text}}], session.user_overlay, tree)
        added = next(a for a in session.user_overlay.additions if a.node.text == text)
        added.node.props["live"] = live
    client.post(f"/api/projects/{pid}/approve")
    name = f"live-{next(_names)}"
    assert client.post(f"/api/projects/{pid}/publish", json={"site_name": name}).status_code == 200
    return pid, name


def add_stock(client, pid, item, quantity):
    response = client.post(f"/api/projects/{pid}/tables/stock/records", json={"data": {"item": item, "quantity": quantity}})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def page(client, name):
    response = client.get(f"/sites/{name}/")
    assert response.status_code == 200
    return response


def test_a_menu_shows_how_many_are_left_and_when_an_item_sells_out():
    with TestClient(app) as client:
        pid, name = site_with(client, [
            ("Knafeh: {left} left today", {"table": "stock", "item": "knafeh"}),
            ("كنافة: باقي {left}", {"table": "stock", "item": "Knafeh"}),
            ("Maamoul tray", {"table": "stock", "item": "Maamoul", "none": "Back tomorrow"}),
        ], {"template": "stock"})
        knafeh = add_stock(client, pid, "Knafeh", 3)
        maamoul = add_stock(client, pid, "Maamoul", 0)
        response = page(client, name)
        html = response.text
        assert "Knafeh: 3 left today" in html and "كنافة: باقي 3" in html
        assert "Back tomorrow" in html and "Maamoul tray" not in html
        assert "data-live" not in html and response.headers["cache-control"] == "no-cache"

        client.patch(f"/api/projects/{pid}/tables/stock/records/{knafeh}", json={"data": {"item": "Knafeh", "quantity": 0}})
        client.patch(f"/api/projects/{pid}/tables/stock/records/{maamoul}", json={"data": {"item": "Maamoul", "quantity": 12}})
        html = page(client, name).text
        assert "Sold out" in html and "نفدت الكمية" in html and "Maamoul tray" in html


def test_a_booking_slot_shows_the_places_left_as_visitors_book():
    with TestClient(app) as client:
        slot = {"table": "bookings", "slot": {"date": "2026-12-12", "time": "20:00"}}
        pid, name = site_with(client, [("Friday 8 pm: {left} places left", slot)], {"template": "bookings", "rules": CAPACITY})
        assert "Friday 8 pm: 6 places left" in page(client, name).text
        client.post(f"/api/public/records/{pid}/bookings", data=BOOKING, headers=FORM)
        assert "Friday 8 pm: 2 places left" in page(client, name).text
        client.post(f"/api/public/records/{pid}/bookings", data={**BOOKING, "guests": "2"}, headers=FORM)
        assert "Fully booked" in page(client, name).text


def test_live_text_that_names_nothing_real_shows_a_dash():
    with TestClient(app) as client:
        pid, name = site_with(client, [
            ("Baklava: {left} left", {"table": "stock", "item": "Baklava"}),
            ("Tonight: {left} places", {"table": "bookings", "slot": {"date": "2026-12-12"}}),
        ], {"template": "stock"}, {"template": "bookings", "rules": CAPACITY})
        html = page(client, name).text
        assert "Baklava: — left" in html and "Tonight: — places" in html


def test_pages_without_live_text_are_served_as_published():
    with TestClient(app) as client:
        _, name = site_with(client, [("Fresh every morning", {})])
        response = page(client, name)
        assert "Fresh every morning" in response.text and "cache-control" not in response.headers


def test_the_builder_preview_shows_live_numbers_too():
    with TestClient(app) as client:
        pid, _ = site_with(client, [("Knafeh: {left} left", {"table": "stock", "item": "Knafeh"})], {"template": "stock"})
        add_stock(client, pid, "Knafeh", 5)
        assert "Knafeh: 5 left" in manager.get(pid).preview_payload("preview.update")["html"]


def test_live_settings_are_checked():
    assert live_spec({"live": {"table": "stock", "item": "Knafeh"}}) is not None
    for bad in ({"table": "stock"}, {"table": "Stock!", "item": "x"},
                {"table": "stock", "item": "x", "slot": {"date": "2026-12-12"}}, "stock"):
        assert live_spec({"live": bad}) is None
    shown = marker(LiveValue(table="stock", item="Knafeh"), 'Knafeh "{left}" <b>left</b>')
    assert "<b>" not in shown and "Knafeh &quot;…&quot; &lt;b&gt;left&lt;/b&gt;" in shown
