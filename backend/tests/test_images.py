import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.limits import limiter
from app.main import app
from app.pipeline.custom_html import render_custom
from app.pipeline.safe_css import clean_declarations
from tests.helpers import OwnerClient

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    limiter.reset()
    monkeypatch.setattr(settings, "uploads_dir", tmp_path)
    yield


@pytest.fixture()
def owned():
    with OwnerClient(app) as client:
        yield client, client.post("/api/projects", json={}).json()["id"]


def test_uploaded_photo_is_served_publicly_and_safely(owned):
    client, pid = owned
    url = client.post(f"/api/projects/{pid}/images", content=PNG).json()["url"]
    with TestClient(app) as visitor:
        response = visitor.get(url)
    assert response.status_code == 200 and response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_only_the_owner_can_upload(owned):
    _, pid = owned
    with TestClient(app) as stranger:
        assert stranger.post(f"/api/projects/{pid}/images", content=PNG).status_code == 403


@pytest.mark.parametrize("content", [b"<svg onload=alert(1)>", b"<html></html>", b""])
def test_files_that_are_not_images_are_refused(owned, content):
    client, pid = owned
    assert client.post(f"/api/projects/{pid}/images", content=content).status_code == 415


def test_large_photos_are_refused(owned, monkeypatch):
    client, pid = owned
    monkeypatch.setattr(settings, "max_image_bytes", 10)
    assert client.post(f"/api/projects/{pid}/images", content=PNG).status_code == 413


def test_each_site_has_a_photo_limit(owned, monkeypatch):
    client, pid = owned
    monkeypatch.setattr(settings, "max_images_per_project", 1)
    assert client.post(f"/api/projects/{pid}/images", content=PNG).status_code == 201
    assert client.post(f"/api/projects/{pid}/images", content=PNG).status_code == 201
    assert client.post(f"/api/projects/{pid}/images", content=PNG + b"x").status_code == 409


@pytest.mark.parametrize("path", [
    "/api/public/images/..%2F..%2Fconfig/secret.png",
    "/api/public/images/abc/..%2F..%2F.env",
    "/api/public/images/abc/not-a-hash.png",
    "/api/public/images/abc/00000000000000000000000000000000.png",
])
def test_paths_outside_the_store_are_not_served(owned, path):
    client, _ = owned
    assert client.get(path).status_code == 404


def test_deleting_a_site_removes_its_photos(owned):
    client, pid = owned
    url = client.post(f"/api/projects/{pid}/images", content=PNG).json()["url"]
    client.delete(f"/api/projects/{pid}")
    assert client.get(url).status_code == 404


def test_uploaded_photos_can_be_used_in_pages():
    html = render_custom('<img src="/api/public/images/abc/def.png"><img src="/etc/passwd">', "#a")
    assert 'src="/api/public/images/abc/def.png"' in html
    assert "/etc/passwd" not in html
    assert clean_declarations({"background-image": "url(/api/public/images/abc/def.png)"})
    assert not clean_declarations({"background-image": "url(/etc/passwd)"})


def test_add_photo_places_the_attached_photo_without_a_link_in_the_text():
    from app.pipeline.edit import photos_to_place
    photo = "/api/public/images/p1/" + "a" * 32 + ".jpg"
    assert photos_to_place("Add this photo to the page", [photo]) == [photo]
    assert photos_to_place("أضف هذه الصورة إلى الصفحة", [photo]) == [photo]
    assert photos_to_place("What is in this photo?", [photo]) == []


def test_a_photo_with_no_spot_goes_right_under_the_navbar():
    from app.pipeline.compose import compose
    from app.pipeline.edit import place_photo
    from app.schemas import LayoutNode, Overlay
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="sketch", type="section"), LayoutNode(id="nav", type="navbar"),
        LayoutNode(id="hero", type="section")])
    user = Overlay()
    assert place_photo("/api/public/images/p1/" + "b" * 32 + ".png", user, tree)
    order = [child.type for child in compose(tree, Overlay(), user)[0].children]
    assert order == ["section", "navbar", "image", "section"]
