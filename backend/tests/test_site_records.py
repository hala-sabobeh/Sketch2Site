import itertools

from fastapi.testclient import TestClient as PlainClient
from sqlalchemy import select

from app.api.records import form_to_row
from app.db.database import db_session
from app.db.models import SiteRecord
from app.main import app
from app.pipeline import edit
from app.pipeline.custom_html import render_custom
from app.realtime.session import manager
from app.site_data import TEMPLATES, TableField
from tests.helpers import OwnerClient as TestClient

FORM = {"content-type": "application/x-www-form-urlencoded"}
_names = itertools.count()
BOOKING = {"name": "Rana Khalil", "phone": "0599 123 456", "date": "2026-12-12", "time": "20:00", "guests": "4"}
PREORDERS = {"name": "preorders", "title": "Pre-orders", "fields": [
    {"name": "name", "label": "Name", "required": True},
    {"name": "phone", "label": "Phone", "type": "phone", "required": True},
    {"name": "item", "label": "Item", "required": True},
    {"name": "quantity", "label": "Quantity", "type": "number", "required": True}]}
STOCK_RULE = {"visitors": True, "stock": {"table": "stock", "item_field": "item", "amount_field": "quantity"}}


def published_site(client, *tables):
    pid = client.post("/api/projects", json={"name": "Hala's Café"}).json()["id"]
    for body in tables:
        assert client.post(f"/api/projects/{pid}/tables", json=body).status_code == 201, body
    client.post(f"/api/projects/{pid}/approve")
    client.post(f"/api/projects/{pid}/publish", json={"site_name": f"records-{next(_names)}"})
    return pid


def send(client, pid, table, **fields):
    return client.post(f"/api/public/records/{pid}/{table}", data=fields, headers=FORM)


def rows(client, pid, table):
    return client.get(f"/api/projects/{pid}/tables/{table}/records").json()


def test_a_visitor_books_a_table_from_the_live_site():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings"})
        response = send(client, pid, "bookings", **BOOKING, submit="Book")
        assert response.status_code == 201 and "Request #" in response.text and "Rana Khalil" in response.text
        [row] = rows(client, pid, "bookings")
        assert row["source"] == "public" and row["data"]["guests"] == 4 and row["status"] == "new"


def test_form_inputs_match_fields_by_name_or_label():
    fields = [TableField(name="name", label="الاسم"), TableField(name="guests", label="Number of guests", type="number")]
    assert form_to_row(fields, {"الاسم": "ريم", "number-of-guests": "3", "submit": "Book"}) == {"name": "ريم", "guests": "3"}
    assert form_to_row(fields, {"Name": "Omar", "card-number": "4111"}) == {"name": "Omar"}


def test_only_published_sites_and_open_tables_take_rows():
    with TestClient(app) as client:
        draft = client.post("/api/projects", json={}).json()["id"]
        client.post(f"/api/projects/{draft}/tables", json={"template": "bookings"})
        assert send(client, draft, "bookings", **BOOKING).status_code == 404
        pid = published_site(client, {"template": "bookings"}, {"template": "stock"})
        closed = send(client, pid, "stock", item="Knafeh", quantity="999")
        assert closed.status_code == 404 and "not taking requests" in closed.text
        assert send(client, pid, "missing", **BOOKING).status_code == 404
        bad = send(client, pid, "bookings", **{**BOOKING, "guests": "lots"})
        assert bad.status_code == 422 and "Guests is not a number" in bad.text
        assert rows(client, pid, "stock") == []


def test_a_time_slot_takes_only_as_many_guests_as_the_cafe_has_room_for():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings", "rules": {
            "visitors": True, "capacity": {"per": ["date", "time"], "limit": 6, "sum_field": "guests"}}})
        assert send(client, pid, "bookings", **BOOKING).status_code == 201
        few = send(client, pid, "bookings", **{**BOOKING, "name": "Omar", "guests": "3"})
        assert few.status_code == 409 and "only 2 places are left" in few.text
        assert send(client, pid, "bookings", **{**BOOKING, "name": "Omar", "guests": "2"}).status_code == 201
        full = send(client, pid, "bookings", **{**BOOKING, "name": "ريم خليل", "guests": "1"})
        assert full.status_code == 409 and "محجوز بالكامل" in full.text
        assert send(client, pid, "bookings", **{**BOOKING, "time": "21:00", "guests": "6"}).status_code == 201

        first = next(r for r in rows(client, pid, "bookings")
                     if r["data"]["name"] == "Rana Khalil" and r["data"]["time"] == "20:00")
        client.patch(f"/api/projects/{pid}/tables/bookings/records/{first['id']}", json={"status": "cancelled"})
        assert send(client, pid, "bookings", **{**BOOKING, "name": "Lina", "guests": "4"}).status_code == 201


def test_orders_take_from_stock_and_cancelling_gives_it_back():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "stock"})
        client.post(f"/api/projects/{pid}/tables/stock/records", json={"data": {"item": "Knafeh", "quantity": 3}})
        assert client.post(f"/api/projects/{pid}/tables", json={"spec": PREORDERS, "rules": STOCK_RULE}).status_code == 201
        stock = lambda: rows(client, pid, "stock")[0]["data"]["quantity"]  # noqa: E731
        order = {"name": "Omar Haddad", "phone": "0599 123 456"}

        assert send(client, pid, "preorders", **order, item="knafeh ", quantity="2").status_code == 201
        assert stock() == 1
        short = send(client, pid, "preorders", **order, item="Knafeh", quantity="2")
        assert short.status_code == 409 and "only 1 Knafeh left" in short.text
        unknown = send(client, pid, "preorders", **order, item="Ka'ak", quantity="1")
        assert unknown.status_code == 409 and "Ka&#x27;ak is not available" in unknown.text
        assert send(client, pid, "preorders", **order, item="Knafeh", quantity="0").status_code == 409

        placed = rows(client, pid, "preorders")[0]
        change = f"/api/projects/{pid}/tables/preorders/records/{placed['id']}"
        client.patch(change, json={"status": "cancelled"})
        assert stock() == 3
        client.patch(change, json={"status": "new"})
        assert stock() == 1
        client.patch(change, json={"status": "cancelled"})
        client.patch(f"/api/projects/{pid}/tables/stock/records/{rows(client, pid, 'stock')[0]['id']}",
                     json={"data": {"quantity": 1}})
        reopen = client.patch(change, json={"status": "new"})
        assert reopen.status_code == 409 and "only 1 Knafeh left" in reopen.json()["detail"]
        sold_out = send(client, pid, "preorders", **{**order, "name": "ريم"}, item="Knafeh", quantity="1")
        assert sold_out.status_code == 201
        arabic = send(client, pid, "preorders", **{**order, "name": "ريم"}, item="Knafeh", quantity="1")
        assert arabic.status_code == 409 and "نفدت الكمية" in arabic.text


def test_rules_must_name_real_fields_and_tables():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings"}, {"template": "stock"})
        put = lambda table, rules: client.put(f"/api/projects/{pid}/tables/{table}/rules", json=rules)  # noqa: E731
        assert put("bookings", {"visitors": True, "capacity": {"per": ["day"], "limit": 6}}).status_code == 422
        assert put("bookings", {"capacity": {"per": ["date"], "limit": 6, "sum_field": "name"}}).status_code == 422
        assert put("bookings", {"stock": {"table": "bookings", "item_field": "name"}}).status_code == 422
        assert put("bookings", {"stock": {"table": "drinks", "item_field": "name"}}).status_code == 422
        ok = put("bookings", {"visitors": True, "capacity": {"per": ["date", "time"], "limit": 8}})
        assert ok.status_code == 200 and ok.json()["rules"]["capacity"]["limit"] == 8

        client.post(f"/api/projects/{pid}/tables", json={"spec": PREORDERS, "rules": STOCK_RULE})
        client.delete(f"/api/projects/{pid}/tables/stock")
        preorders = next(t for t in client.get(f"/api/projects/{pid}/tables").json() if t["name"] == "preorders")
        assert preorders["rules"]["stock"] is None


def test_a_form_part_sends_to_its_table_and_custom_forms_may_too():
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        session = manager.get(pid)
        tree, _ = session.composed()
        edit.apply_edits([{"op": "add", "node": {"type": "form", "children": [
            {"type": "heading", "text": "Book a table"}, {"type": "input", "text": "Date"}]}}], session.user_overlay, tree)
        form = next(n for n in session.composed()[0].walk() if n.type == "form")
        form_id = form.id
        next(a for a in session.user_overlay.additions if a.node.id == form_id).node.props["table"] = "bookings"
        html = client.get(f"/api/projects/{pid}").json()["html"]
    assert f'action="/api/public/records/{pid}/bookings"' in html
    kept = render_custom(f'<form action="/api/public/records/{pid}/bookings" method="post"><button>Book</button></form>', "s1")
    assert "/api/public/records/" in kept
    assert "action" not in render_custom('<form action="https://evil.example/steal"></form>', "s1")


def test_widgets_send_forms_marked_with_a_table_to_it():
    with PlainClient(app) as client:
        loader = client.get("/api/public/widget/abc").text
    assert "data-table" in loader and "/api/public/records/" in loader


def test_bookings_from_the_site_are_kept_apart_from_the_owners_rows():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings"})
        send(client, pid, "bookings", **BOOKING)
        client.post(f"/api/projects/{pid}/tables/bookings/records", json={"data": {**BOOKING, "name": "Walk-in"}})
    with db_session() as db:
        sources = sorted(r.source for r in db.scalars(select(SiteRecord).where(SiteRecord.project_id == pid)))
    assert sources == ["owner", "public"]
    assert TEMPLATES["bookings"].name == "bookings"


def test_visitors_booking_at_the_same_moment_never_go_over_the_limit():
    from concurrent.futures import ThreadPoolExecutor
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings", "rules": {
            "visitors": True, "capacity": {"per": ["date", "time"], "limit": 6}}})
        with ThreadPoolExecutor(max_workers=10) as pool:
            codes = list(pool.map(lambda i: send(client, pid, "bookings", **{**BOOKING, "name": f"Guest {i}",
                                                                              "guests": "1"}).status_code, range(10)))
        assert sorted(codes) == [201] * 6 + [409] * 4
        assert len(rows(client, pid, "bookings")) == 6


def test_arabic_visitors_see_arabic_labels_on_a_ready_made_table():
    with TestClient(app) as client:
        pid = published_site(client, {"template": "bookings"})
        page = send(client, pid, "bookings", **{**BOOKING, "name": "ريم خليل"}).text
        assert "تم استلام طلبك" in page and "عدد الأشخاص" in page and "Guests" not in page
        assert "Guests" in send(client, pid, "bookings", **BOOKING).text
