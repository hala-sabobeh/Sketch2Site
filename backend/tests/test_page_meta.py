from app.main import app
from app.pipeline import edit
from app.pipeline.layout_to_html import render_html
from app.realtime.session import manager
from app.schemas import LayoutNode, Overlay, PageStyle
from tests.helpers import OwnerClient

PHOTO = "/api/public/images/abc/0123456789abcdef0123456789abcdef.png"


def page(*children, **style):
    tree = LayoutNode(id="page", type="page", children=list(children))
    return render_html(tree, "clean", PageStyle(**style))


def test_description_comes_from_the_first_real_paragraph():
    html = page(LayoutNode(id="a", type="heading", text="Rosa Café"),
                LayoutNode(id="b", type="paragraph", text="Fresh coffee and pastries every morning in Amman."))
    assert '<meta name="description" content="Fresh coffee and pastries every morning in Amman.">' in html
    assert '<meta property="og:description" content="Fresh coffee and pastries every morning in Amman.">' in html


def test_a_written_description_wins_and_is_escaped():
    html = page(LayoutNode(id="b", type="paragraph", text="Some other long paragraph text here."),
                title="Rosa", description='Best "coffee" <in> town')
    assert 'content="Best &quot;coffee&quot; &lt;in&gt; town"' in html
    assert '<meta property="og:title" content="Rosa">' in html


def test_long_descriptions_are_shortened_at_a_word():
    html = page(LayoutNode(id="b", type="paragraph", text="word " * 80))
    start = html.index('name="description" content="') + len('name="description" content="')
    text = html[start:html.index('"', start)]
    assert len(text) <= 163 and text.endswith("...")


def test_first_photo_is_the_link_preview_image():
    html = page(LayoutNode(id="i", type="image", html=f'<img src="{PHOTO}" alt="">'))
    assert f'<meta property="og:image" content="{PHOTO}">' in html
    assert 'content="summary_large_image"' in html


def test_logo_becomes_the_tab_icon():
    logo = "data:image/png;base64,iVBORw0KGgo="
    assert f'<link rel="icon" href="{logo}">' in page(logo_image=logo)


def test_chat_can_set_the_description():
    overlay = Overlay()
    result = edit.apply_edits([{"op": "description", "text": "  Cozy  café   in Amman. "}], overlay,
                              LayoutNode(id="page", type="page"))
    assert result.applied == 1 and overlay.page.description == "Cozy café in Amman."


def test_published_page_has_full_addresses_for_previews():
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        session = manager.get(pid)
        tree, _ = session.composed()
        edit.apply_edits([{"op": "add", "node": {"type": "image", "src": PHOTO}},
                          {"op": "description", "text": "A cozy café."}], session.user_overlay, tree)
        client.post(f"/api/projects/{pid}/approve")
        client.post(f"/api/projects/{pid}/publish", json={"site_name": "meta-site"})
        html = client.get("/sites/meta-site/").text
    assert '<meta property="og:url" content="http://meta-site.localhost:8000/">' in html
    assert '<link rel="canonical" href="http://meta-site.localhost:8000/">' in html
    assert f'<meta property="og:image" content="http://meta-site.localhost:8000{PHOTO}">' in html
