import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.owner_link import private_link
from tests.helpers import OwnerClient


@pytest.fixture()
def owned():
    with OwnerClient(app) as owner:
        project = owner.post("/api/projects", json={"name": "Cafe"}).json()
        yield owner, project


@pytest.mark.parametrize("method,path,body", [
    ("get", "", None),
    ("patch", "", {"name": "Taken"}),
    ("delete", "", None),
    ("get", "/versions", None),
    ("post", "/versions", {"label": "x"}),
    ("post", "/versions/1/restore", None),
    ("post", "/undo", None),
    ("get", "/themes", None),
    ("post", "/theme", {"theme_id": "warm"}),
    ("post", "/approve", None),
    ("post", "/publish", {"site_name": "stolen"}),
    ("delete", "/publish", None),
    ("get", "/orders", None),
])
def test_every_project_route_refuses_strangers(owned, method, path, body):
    _, project = owned
    url = f"/api/projects/{project['id']}{path}"
    kwargs = {"json": body} if body else {}
    with TestClient(app) as stranger:
        assert getattr(stranger, method)(url, **kwargs).status_code == 403
        assert getattr(stranger, method)(url, headers={"X-Owner-Token": "wrong"}, **kwargs).status_code == 403


def test_a_token_only_opens_its_own_project(owned):
    owner, project = owned
    other = owner.post("/api/projects", json={}).json()
    with TestClient(app) as stranger:
        response = stranger.get(f"/api/projects/{other['id']}", headers={"X-Owner-Token": project["owner_token"]})
    assert response.status_code == 403


def test_projects_cannot_be_listed(owned):
    owner, _ = owned
    assert owner.get("/api/projects").status_code in {404, 405}


def test_summaries_only_include_projects_with_a_valid_token(owned):
    owner, project = owned
    other = owner.post("/api/projects", json={}).json()
    rows = owner.post("/api/projects/summaries", json={"projects": [
        {"id": project["id"], "token": project["owner_token"]},
        {"id": other["id"], "token": "wrong"},
    ]}).json()
    assert [row["id"] for row in rows] == [project["id"]]


@pytest.mark.parametrize("first_message", [{"type": "auth", "token": "wrong"}, {"type": "auth"}, {"type": "ping"}])
def test_socket_refuses_strangers(owned, first_message):
    _, project = owned
    with TestClient(app) as stranger:
        with stranger.websocket_connect(f"/ws/projects/{project['id']}") as ws:
            ws.send_json(first_message)
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
    assert closed.value.code == 4401


def test_socket_refuses_other_websites(owned):
    _, project = owned
    with TestClient(app) as stranger:
        with pytest.raises(WebSocketDisconnect) as closed:
            with stranger.websocket_connect(f"/ws/projects/{project['id']}",
                                            headers={"origin": "https://evil.example"}):
                pass
    assert closed.value.code == 4403


def test_rename_and_delete(owned):
    owner, project = owned
    url = f"/api/projects/{project['id']}"
    assert owner.patch(url, json={"name": "New name"}).json()["name"] == "New name"
    owner.post(f"{url}/approve")
    owner.post(f"{url}/publish", json={"site_name": "goes-away"})
    assert owner.get("/sites/goes-away/").status_code == 200
    assert owner.delete(url).json() == {"ok": True}
    assert owner.get(url).status_code == 404
    assert owner.get("/sites/goes-away/").status_code == 404


def test_socket_accepts_the_page_it_is_served_from(owned):
    _, project = owned
    with TestClient(app, base_url="http://builder.example") as same_site:
        with same_site.websocket_connect(f"/ws/projects/{project['id']}",
                                         headers={"origin": "http://builder.example", "host": "builder.example"}) as ws:
            ws.send_json({"type": "auth", "token": project["owner_token"]})
            assert ws.receive_json()["type"] == "session.state"


def test_published_address_uses_the_configured_scheme(owned, monkeypatch):
    from app.config import settings
    owner, project = owned
    monkeypatch.setattr(settings, "public_scheme", "https")
    owner.post(f"/api/projects/{project['id']}/approve")
    site = owner.post(f"/api/projects/{project['id']}/publish", json={"site_name": "secure-site"}).json()
    assert site["url"].startswith("https://secure-site.")


def test_debug_routes_are_hidden_by_default(owned):
    owner, _ = owned
    assert owner.get("/api/llm/calls").status_code == 404
    assert owner.get("/docs").status_code == 404
    assert "provider" not in owner.get("/api/health").json()


def test_private_link_recovers_a_project(owned):
    _, project = owned
    assert private_link(project["id"]) == f"http://localhost:5173/#project={project['id']}&key={project['owner_token']}"
    assert private_link("missing") is None
