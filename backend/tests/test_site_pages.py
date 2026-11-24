import json

from app.config import settings
from app.main import app
from app.pipeline import edit, site_pages
from app.pipeline.layout_to_html import render_html
from app.schemas import LayoutNode, Overlay, PageStyle, SitePage
from tests.helpers import OwnerClient as TestClient


def _node(id, type, text=None, children=()):
    return LayoutNode(id=id, type=type, text=text, children=list(children))


def _site():
    return _node("page", "page", children=[
        _node("u:nav", "navbar", children=[_node("u:logo", "logo", "Zeitouna Home"),
                                           _node("u:l1", "link", "Home"), _node("u:l2", "link", "About us"),
                                           _node("u:l3", "link", "Visit")]),
        _node("u:hero", "section", children=[_node("u:h1", "heading", "Handmade in Palestine")]),
        _node("u:story", "section", children=[_node("u:h2", "heading", "Our story")]),
        _node("u:team", "section", children=[_node("u:h3", "heading", "Our team")]),
        _node("u:visit", "section", children=[_node("u:h4", "heading", "Visit")]),
        _node("u:foot", "footer", children=[_node("u:f", "paragraph", "Al-Irsal Street, Ramallah")]),
    ])


def _pages():
    return PageStyle(pages=site_pages.clean_pages([
        {"name": "Home", "sections": ["u:hero"]},
        {"name": "About us", "slug": "about", "sections": ["u:story"]},
        {"name": "Contact", "sections": ["u:visit"]},
    ]))


def test_pages_get_safe_unique_addresses():
    pages = site_pages.clean_pages([{"name": "Home"}, {"name": "من نحن"}, {"name": "API"}, {"name": "api"},
                                    {"name": " "}, "x"])
    assert [(p.name, p.slug) for p in pages] == [("Home", ""), ("من نحن", "about"), ("API", "api-page"),
                                                 ("api", "api-page-2")]
    assert site_pages.clean_pages([{"name": "Home"}]) is None
    assert site_pages.clean_pages([]) is None


def test_arabic_page_names_get_readable_addresses():
    pages = site_pages.clean_pages([{"name": "الرئيسية"}, {"name": "تواصل معنا"}, {"name": "خدمات التوصيل"},
                                    {"name": "المعرض", "slug": "Our Gallery"}])
    assert [p.slug for p in pages] == ["", "contact", "khdmat-al-twsyl", "our-gallery"]


def test_each_page_has_its_own_description():
    style = PageStyle(description="Home décor from Ramallah", pages=site_pages.clean_pages([
        {"name": "Home", "sections": ["u:hero"]},
        {"name": "About us", "slug": "about", "sections": ["u:story"], "description": "How Zeitouna Home began"}]))
    assert 'content="Home décor from Ramallah"' in render_html(_site(), "clean", style, current="")
    assert 'content="How Zeitouna Home began"' in render_html(_site(), "clean", style, current="about")


def test_each_page_shows_its_sections_with_the_shared_navbar_and_footer():
    home = render_html(_site(), "clean", _pages(), current="")
    about = render_html(_site(), "clean", _pages(), current="about")
    assert "Handmade in Palestine" in home and "Our story" not in home
    assert "Our story" in about and "Our team" in about and "Handmade in Palestine" not in about
    for html in (home, about):
        assert "Zeitouna Home" in html and "Al-Irsal Street, Ramallah" in html
    assert "<title>About us | My site</title>" in about


def test_navbar_links_open_the_pages_and_mark_the_current_one():
    about = render_html(_site(), "clean", _pages(), current="about")
    assert '<a href="./"' in about and '<a href="about" aria-current="page"' in about
    assert 'href="contact#visit"' in about


def test_one_page_sites_render_as_before():
    single = render_html(_site(), "clean", PageStyle())
    assert all(text in single for text in ("Handmade in Palestine", "Our story", "Visit"))
    assert 'href="#' in single and 'aria-current="page"' not in single


def test_the_model_can_split_the_site_and_add_to_a_page():
    user = Overlay()
    result = edit.apply_edits([
        {"op": "pages", "pages": [{"name": "Home", "sections": ["u:hero"]}, {"name": "Gallery", "sections": []}]},
        {"op": "add", "page": "Gallery", "node": {"type": "section", "children": [{"type": "heading", "text": "Hebron glass"}]}},
    ], user, _site())
    assert result.applied == 2
    added = user.additions[0].node.id
    assert [p.name for p in user.page.pages] == ["Home", "Gallery"] and user.page.pages[1].sections == [added]
    edit.apply_edits([{"op": "pages", "pages": []}], user, _site())
    assert user.page.pages is None


def test_the_request_lists_each_page_and_its_sections():
    request = edit.build_messages(_site(), _pages(), "clean", [], "move the team to contact")[-1]["content"]
    assert "- Home (./): u:hero" in request
    assert "- About us (about): u:story, u:team" in request
    assert "- Contact (contact): u:visit" in request


class PagesLLM:
    async def stream(self, task, messages, info, **kw):
        text = json.dumps({"reply": "Split the site into two pages.", "is_question": False, "edits": [
            {"op": "pages", "pages": [{"name": "Home"}, {"name": "About us", "slug": "about"}]},
            {"op": "add", "page": "Home", "node": {"type": "section", "children": [
                {"type": "heading", "text": "Handmade in Palestine"}]}},
            {"op": "add", "page": "About us", "node": {"type": "section", "children": [
                {"type": "heading", "text": "Our story"}]}}]})
        info.model = "fake"
        info.chunks.append(text)
        yield text
        info.text = text

    async def complete_json(self, task, messages, **kw):
        raise AssertionError("no second call expected")

    def free_limit_until(self):
        return None


def test_published_pages_each_have_their_own_address(monkeypatch):
    import app.realtime.ai_scheduler as sched
    monkeypatch.setattr(sched, "llm", PagesLLM())
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "edit_pace_s", 0)
    with TestClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "chat.message", "text": "make it two pages, home and about us"})
            while (message := ws.receive_json())["type"] != "preview.ai" or len(message.get("pages", [])) < 2 \
                    or "Our story" not in json.dumps(message.get("layout")):
                pass
            assert message["pages"] == [{"slug": "", "name": "Home"}, {"slug": "about", "name": "About us"}]
            ws.send_json({"type": "preview.page", "page": "about"})
            while (shown := ws.receive_json())["type"] != "preview.update":
                pass
            assert shown["page"] == "about" and "Our story" in shown["html"]
            assert "Handmade in Palestine" not in shown["html"]
            while ws.receive_json()["type"] != "chat.reply":
                pass
        client.post(f"/api/projects/{pid}/approve")
        client.post(f"/api/projects/{pid}/publish", json={"site_name": "zeitouna-pages"})
        host = {"host": "zeitouna-pages.localhost:8000"}
        home = client.get("/", headers=host).text
        about = client.get("/about", headers=host)
        assert "Handmade in Palestine" in home and "Our story" not in home
        assert about.status_code == 200 and "Our story" in about.text
        assert 'rel="canonical" href="http://zeitouna-pages.localhost:8000/about/"' in about.text
        assert client.get("/sites/zeitouna-pages/about").status_code == 200
        sitemap = client.get("/sitemap.xml", headers=host)
        assert sitemap.headers["content-type"].startswith("application/xml")
        assert "<loc>http://zeitouna-pages.localhost:8000/about</loc>" in sitemap.text
        robots = client.get("/robots.txt", headers=host).text
        assert "Sitemap: http://zeitouna-pages.localhost:8000/sitemap.xml" in robots
        assert client.get("/missing", headers=host).status_code == 404
        assert client.get("/..%2Fsecret", headers=host).status_code == 404


def test_a_navbar_and_footer_per_page_are_kept_once():
    def add(page, kind, heading=None):
        children = [{"type": "heading", "text": heading}] if heading else [{"type": "paragraph", "text": "Zeitouna Home"}]
        return {"op": "add", "page": page, "node": {"type": kind, "children": children}}

    user = Overlay()
    empty = _node("page", "page")
    ops = [{"op": "pages", "pages": [{"name": "Home"}, {"name": "About us", "slug": "about"}]},
           add("Home", "navbar"), add("Home", "section", "Handmade in Palestine"), add("Home", "footer"),
           add("About us", "navbar"), add("About us", "section", "Our story"), add("About us", "footer")]
    result = edit.apply_edits(ops, user, empty)
    assert result.applied == len(ops) and result.problems == []
    assert [a.node.type for a in user.additions] == ["navbar", "section", "footer", "section"]
    from app.pipeline.compose import compose
    tree, style = compose(empty, Overlay(), user)
    about = render_html(tree, "clean", style, current="about")
    assert about.count("<nav") == 1 and about.count("<footer") == 1 and "Our story" in about
    assert "Handmade in Palestine" in render_html(tree, "clean", style, current="")


def test_a_facts_entry_in_the_edits_is_not_an_error():
    result = edit.apply_edits([{"op": "facts", "facts": {"phone": "059 000 1234"}}], Overlay(), _site())
    assert result.applied == 1 and result.problems == []


def test_translated_navbar_links_still_open_their_pages():
    site = _site()
    for node, text in zip(site.children[0].children[1:], ["الرئيسية", "عنّا", "زورونا"]):
        node.text = text
    style = PageStyle(pages=site_pages.clean_pages([
        {"name": "Home", "sections": ["u:hero"]}, {"name": "About us", "slug": "about", "sections": ["u:story"]},
        {"name": "Contact", "sections": ["u:visit"]}]))
    html = render_html(site, "clean", style, current="about")
    assert '<a href="./"' in html and '<a href="about" aria-current="page"' in html and '<a href="contact"' in html


def test_the_footer_stays_last_when_sections_are_added_after_it():
    site = _site()
    site.children.append(_node("u:menu", "section", children=[_node("u:mh", "heading", "Hot drinks")]))
    style = PageStyle(pages=site_pages.clean_pages([
        {"name": "Home", "sections": ["u:hero"]}, {"name": "Menu", "sections": ["u:menu"]}]))
    html = render_html(site, "clean", style, current="menu")
    assert html.index("Hot drinks") < html.index("<footer")
