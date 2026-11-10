import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.database import migrate
from app.main import app
from tests.helpers import OwnerClient, publish_site


@pytest.fixture()
def shop():
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        publish_site(client, pid)
        for name in ("Lina", "Omar", "Sara"):
            client.post(f"/api/public/orders/{pid}", content=f"name={name}",
                        headers={"content-type": "application/x-www-form-urlencoded"})
        yield client, pid


def test_new_orders_start_as_new(shop):
    client, pid = shop
    orders = client.get(f"/api/projects/{pid}/orders").json()
    assert [o["status"] for o in orders] == ["new", "new", "new"]
    assert client.get(f"/api/projects/{pid}/orders/summary").json() == {"new": 3, "done": 0, "cancelled": 0}


def test_owner_can_mark_orders_done_or_cancelled_and_reopen_them(shop):
    client, pid = shop
    first, second, _ = client.get(f"/api/projects/{pid}/orders").json()
    assert client.patch(f"/api/projects/{pid}/orders/{first['id']}", json={"status": "done"}).json()["status"] == "done"
    client.patch(f"/api/projects/{pid}/orders/{second['id']}", json={"status": "cancelled"})
    assert client.get(f"/api/projects/{pid}/orders/summary").json() == {"new": 1, "done": 1, "cancelled": 1}
    assert [o["id"] for o in client.get(f"/api/projects/{pid}/orders", params={"status": "done"}).json()] == [first["id"]]
    client.patch(f"/api/projects/{pid}/orders/{first['id']}", json={"status": "new"})
    assert client.get(f"/api/projects/{pid}/orders/summary").json()["new"] == 2


def test_status_changes_are_announced_without_counting_as_a_new_order(shop):
    client, pid = shop
    order = client.get(f"/api/projects/{pid}/orders").json()[0]
    with client.websocket_connect(f"/ws/projects/{pid}") as ws:
        ws.receive_json()
        client.patch(f"/api/projects/{pid}/orders/{order['id']}", json={"status": "done"})
        assert ws.receive_json() == {"type": "orders.changed", "reason": "status"}


@pytest.mark.parametrize("body", [{"status": "shipped"}, {"status": ""}, {}])
def test_unknown_statuses_are_refused(shop, body):
    client, pid = shop
    order = client.get(f"/api/projects/{pid}/orders").json()[0]
    assert client.patch(f"/api/projects/{pid}/orders/{order['id']}", json=body).status_code == 422
    assert client.get(f"/api/projects/{pid}/orders", params={"status": "shipped"}).status_code == 422


def test_orders_of_another_site_cannot_be_changed(shop):
    client, pid = shop
    order = client.get(f"/api/projects/{pid}/orders").json()[0]
    other = client.post("/api/projects", json={}).json()["id"]
    assert client.patch(f"/api/projects/{other}/orders/{order['id']}", json={"status": "done"}).status_code == 404
    with TestClient(app) as stranger:
        assert stranger.patch(f"/api/projects/{pid}/orders/{order['id']}", json={"status": "done"}).status_code == 403
        assert stranger.get(f"/api/projects/{pid}/orders/summary").status_code == 403


def test_orders_saved_before_this_change_become_new(tmp_path):
    path = tmp_path / "old.db"
    url = f"sqlite:///{path.as_posix()}"
    connection = sqlite3.connect(path)
    connection.execute("create table projects (id text primary key, name text)")
    connection.execute("create table site_orders (id integer primary key, project_id text, payload json, created_at text)")
    connection.execute("insert into site_orders (project_id, payload) values ('a', '{}')")
    connection.commit()
    connection.close()
    migrate(url)
    connection = sqlite3.connect(path)
    assert connection.execute("select status from site_orders").fetchone() == ("new",)
    connection.close()
