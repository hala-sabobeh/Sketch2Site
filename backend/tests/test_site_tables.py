from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient as PlainClient
from sqlalchemy import select

from app.db.database import db_session
from app.db.models import SiteOrder, SiteRecord, SiteTable
from app.main import app
from app.site_data import RecordError, TEMPLATES, TableField, clean_record, purge_expired
from tests.helpers import OwnerClient as TestClient

BOOKING = {"name": "Rana Khalil", "phone": "+970 59 000 4321", "date": "2026-12-12", "time": "20:00", "guests": "4"}


def new_site(client):
    return client.post("/api/projects", json={"name": "Hala's Café"}).json()["id"]


def test_a_booking_row_is_checked_and_tidied():
    fields = TEMPLATES["bookings"].fields
    row = clean_record(fields, {**BOOKING, "time": "8:00", "notes": "  Window table please  "})
    assert row == {"name": "Rana Khalil", "phone": "+970 59 000 4321", "date": "2026-12-12", "time": "08:00",
                   "guests": 4, "notes": "Window table please"}
    for bad, message in [({"guests": "four"}, "Guests is not a number"), ({"date": "12/12/2026"}, "Date is not a date"),
                         ({"phone": "call me"}, "Phone is not a phone number"), ({"name": ""}, "Name is required"),
                         ({"table": "5"}, "unknown field: table"),
                         ({"notes": "4111 1111 1111 1111"}, "Notes looks like a card number")]:
        with pytest.raises(RecordError, match=message):
            clean_record(fields, {**BOOKING, **bad})


def test_choices_and_yes_no_fields():
    fields = [TableField(name="size", label="Size", type="choice", options=["Small", "Large"]),
              TableField(name="iced", label="Iced", type="yes_no")]
    assert clean_record(fields, {"size": "Large", "iced": "نعم"}) == {"size": "Large", "iced": True}
    with pytest.raises(RecordError, match="Size must be one of: Small, Large"):
        clean_record(fields, {"size": "Medium"})


def test_a_table_may_not_ask_for_card_details_or_passwords():
    with TestClient(app) as client:
        pid = new_site(client)
        for label in ["Card number", "Password", "CVV"]:
            spec = {"name": "signups", "title": "Sign ups", "fields": [{"name": "secret", "label": label}]}
            assert client.post(f"/api/projects/{pid}/tables", json={"spec": spec}).status_code == 422


def test_the_owner_keeps_bookings_and_stock_in_their_own_tables():
    with TestClient(app) as client:
        pid = new_site(client)
        assert client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"}).status_code == 201
        assert client.post(f"/api/projects/{pid}/tables", json={"template": "stock"}).status_code == 201
        assert client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"}).status_code == 409
        row = client.post(f"/api/projects/{pid}/tables/bookings/records", json={"data": BOOKING}).json()
        assert row["data"]["guests"] == 4 and row["status"] == "new" and row["source"] == "owner"
        client.post(f"/api/projects/{pid}/tables/stock/records", json={"data": {"item": "Knafeh", "quantity": 12}})

        changed = client.patch(f"/api/projects/{pid}/tables/bookings/records/{row['id']}",
                               json={"data": {"guests": 6}, "status": "done"}).json()
        assert changed["data"]["guests"] == 6 and changed["data"]["name"] == "Rana Khalil" and changed["status"] == "done"
        assert client.patch(f"/api/projects/{pid}/tables/bookings/records/{row['id']}",
                            json={"data": {"guests": "many"}}).status_code == 422

        tables = {t["name"]: t["records"] for t in client.get(f"/api/projects/{pid}/tables").json()}
        assert tables == {"bookings": 1, "stock": 1}
        assert client.delete(f"/api/projects/{pid}/tables/bookings/records/{row['id']}").status_code == 200
        assert client.get(f"/api/projects/{pid}/tables/bookings/records").json() == []
        assert client.delete(f"/api/projects/{pid}/tables/stock").status_code == 200
        assert [t["name"] for t in client.get(f"/api/projects/{pid}/tables").json()] == ["bookings"]


def test_one_site_cannot_reach_another_sites_rows():
    with TestClient(app) as client:
        first, second = new_site(client), new_site(client)
        for pid in (first, second):
            client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"})
        row = client.post(f"/api/projects/{first}/tables/bookings/records", json={"data": BOOKING}).json()
        assert client.patch(f"/api/projects/{second}/tables/bookings/records/{row['id']}",
                            json={"status": "done"}).status_code == 404
        assert client.delete(f"/api/projects/{second}/tables/bookings/records/{row['id']}").status_code == 404
        assert client.get(f"/api/projects/{second}/tables/bookings/records").json() == []
    with PlainClient(app) as stranger:
        assert stranger.get(f"/api/projects/{first}/tables/bookings/records").status_code == 403


def test_tables_and_rows_have_limits(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "max_tables_per_site", 1)
    monkeypatch.setattr(settings, "max_records_per_table", 1)
    with TestClient(app) as client:
        pid = new_site(client)
        client.post(f"/api/projects/{pid}/tables", json={"template": "stock"})
        assert client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"}).status_code == 409
        client.post(f"/api/projects/{pid}/tables/stock/records", json={"data": {"item": "Knafeh", "quantity": 12}})
        assert client.post(f"/api/projects/{pid}/tables/stock/records",
                           json={"data": {"item": "Ka'ak", "quantity": 30}}).status_code == 409


def test_the_csv_download_opens_safely_in_a_spreadsheet():
    with TestClient(app) as client:
        pid = new_site(client)
        client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"})
        client.post(f"/api/projects/{pid}/tables/bookings/records",
                    json={"data": {**BOOKING, "name": "=HYPERLINK(\"http://evil.example\")"}})
        response = client.get(f"/api/projects/{pid}/tables/bookings/export.csv")
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.lstrip("﻿").splitlines()
    assert lines[0] == "Name,Phone,Date,Time,Guests,Notes,Status,Added"
    assert lines[1].startswith("\"'=HYPERLINK") and ",2026-12-12,20:00,4,,new," in lines[1]


def test_visitor_details_go_after_90_days_but_the_owners_rows_stay():
    with TestClient(app) as client:
        pid = new_site(client)
        client.post(f"/api/projects/{pid}/tables", json={"template": "bookings"})
        old = datetime.now(timezone.utc) - timedelta(days=91)
        recent = datetime.now(timezone.utc) - timedelta(days=89)
        with db_session() as db:
            table = db.scalar(select(SiteTable).where(SiteTable.project_id == pid))
            db.add_all([
                SiteRecord(project_id=pid, table_id=table.id, data={"name": "Old visitor"}, source="public", created_at=old),
                SiteRecord(project_id=pid, table_id=table.id, data={"name": "New visitor"}, source="public", created_at=recent),
                SiteRecord(project_id=pid, table_id=table.id, data={"name": "Owner row"}, source="owner", created_at=old),
                SiteOrder(project_id=pid, payload={"name": "Old order"}, created_at=old),
                SiteOrder(project_id=pid, payload={"name": "New order"}, created_at=recent),
            ])
        names = [r["data"]["name"] for r in client.get(f"/api/projects/{pid}/tables/bookings/records").json()]
        assert sorted(names) == ["New visitor", "Owner row"]
        with db_session() as db:
            assert purge_expired(db) == 0
            orders = [o.payload["name"] for o in db.scalars(select(SiteOrder).where(SiteOrder.project_id == pid))]
        assert orders == ["New order"]


def test_deleting_a_site_removes_its_tables_and_rows():
    with TestClient(app) as client:
        pid = new_site(client)
        client.post(f"/api/projects/{pid}/tables", json={"template": "stock"})
        client.post(f"/api/projects/{pid}/tables/stock/records", json={"data": {"item": "Knafeh", "quantity": 12}})
        assert client.delete(f"/api/projects/{pid}").status_code == 200
    with db_session() as db:
        assert db.scalars(select(SiteRecord).where(SiteRecord.project_id == pid)).all() == []
        assert db.scalars(select(SiteTable).where(SiteTable.project_id == pid)).all() == []
