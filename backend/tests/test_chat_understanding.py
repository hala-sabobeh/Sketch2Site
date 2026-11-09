import json

from tests.helpers import OwnerClient as TestClient

from app.main import app
from tests.helpers import publish_site
from app.pipeline.ai_enrich import validate_additions, validate_patches
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.llm.prompts import CHAT_SYSTEM, WIDGET_EXAMPLE
from app.pipeline.compose import compose
from app.api.widgets import WIDGET_POLICY
from app.pipeline.custom_html import render_custom
from app.pipeline.layout_to_html import render_html
from app.pipeline.sanitize import sanitize_html
from app.pipeline.edit import apply_edits, build_messages, fallback_text, recover_reply, strip_invented_images
from app.schemas import LayoutNode, Overlay, PageStyle, Shape, looks_like_card_number


def page() -> LayoutNode:
    return LayoutNode(id="page", type="page")


def add_section(overlay: Overlay, text: str) -> str:
    tree, _ = compose(page(), Overlay(), overlay)
    apply_edits([{"op": "add", "position": "bottom", "node": {"type": "section", "children": [
        {"type": "heading", "text": text}]}}], overlay, tree)
    return overlay.additions[-1].node.id


def headings(overlay: Overlay) -> list[str]:
    tree, _ = compose(page(), Overlay(), overlay)
    return [n.text for n in tree.walk() if n.type == "heading"]


def test_vision_pass_can_fill_a_drawn_box_with_a_real_feature():
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="shape:1", type="section", children=[LayoutNode(id="shape:1:label", type="heading", text="Cart")])])
    raw = {"add": [
        {"inside": "shape:1", "node": {"type": "widget", "height": 400, "html": "<p>cart</p>"}},
        {"inside": "shape:9", "node": {"type": "paragraph", "text": "Unknown box"}},
        {"inside": "page", "node": {"type": "paragraph", "text": "Not a drawn box"}},
        {"inside": "shape:1", "node": {"type": "input", "text": "Card number"}},
    ]}
    additions = validate_additions(raw, tree, {"shape:1", "shape:1:label", "shape:9", "page"}, "")
    assert [(a.inside, a.node.type) for a in additions] == [("shape:1", "widget")]


def test_vision_pass_removes_invented_photos_from_additions():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="shape:1", type="section")])
    raw = {"add": [{"inside": "shape:1", "node": {"type": "html", "html": '<p>Hi</p><img src="https://x.example/a.jpg">'}}]}
    additions = validate_additions(raw, tree, {"shape:1"}, "")
    assert "<img" not in additions[0].node.html


def test_vision_pass_cannot_turn_a_form_into_a_group_or_label_a_container():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="shape:1", type="form")])
    result = validate_patches({"nodes": {"shape:1": {"type": "group", "text": "Form Group"}}}, tree, {"shape:1"})
    assert result.patches == {}


def freehand_loop(shape_id: str, x: float, y: float, w: float, h: float) -> Shape:
    points = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.02)]
    return Shape(id=shape_id, kind="draw", x=x, y=y, w=w, h=h, points=points)


def test_wide_freehand_loop_is_a_container_not_a_paragraph():
    tree = shapes_to_layout([freehand_loop("a", 0, 0, 1000, 80), freehand_loop("b", 0, 100, 1000, 300)])
    assert [c.type for c in tree.children] == ["navbar", "section"]


def test_cross_on_a_wide_box_is_an_image():
    box = Shape(id="a", kind="geo", geo="rectangle", x=0, y=0, w=1000, h=300)
    one = Shape(id="b", kind="draw", x=0, y=0, w=1000, h=300, points=[(0.0, 0.0), (0.5, 0.5), (1.0, 1.0)])
    two = Shape(id="c", kind="draw", x=0, y=0, w=1000, h=300, points=[(1.0, 0.0), (0.5, 0.5), (0.0, 1.0)])
    assert shapes_to_layout([box, one, two]).children[0].type == "image"


def test_label_wider_than_its_box_still_belongs_to_it():
    tree = shapes_to_layout([
        Shape(id="a", kind="geo", geo="rectangle", x=0, y=0, w=180, h=130),
        Shape(id="b", kind="text", x=25, y=20, w=254, h=59, text="Cold Drinks"),
        Shape(id="c", kind="geo", geo="rectangle", x=200, y=0, w=180, h=130),
        Shape(id="d", kind="text", x=225, y=20, w=198, h=59, text="Desserts"),
    ])
    assert tree.find("a").children[0].text == "Cold Drinks"
    assert tree.find("c").children[0].text == "Desserts"


def test_wide_box_at_the_bottom_with_real_height_is_not_a_footer():
    tree = shapes_to_layout([Shape(id="a", kind="geo", geo="rectangle", x=0, y=0, w=590, h=60),
                             Shape(id="b", kind="geo", geo="rectangle", x=0, y=200, w=590, h=100, text="Order cart")])
    assert tree.find("b").type == "section"


def test_tall_named_boxes_are_not_navbars_or_footers():
    tree = shapes_to_layout([Shape(id="a", kind="geo", geo="rectangle", x=0, y=0, w=1000, h=200, text="cart"),
                             Shape(id="b", kind="geo", geo="rectangle", x=0, y=220, w=1000, h=500, text="gallery"),
                             Shape(id="c", kind="geo", geo="rectangle", x=0, y=740, w=1000, h=200, text="pricing")])
    assert [c.type for c in tree.children] == ["section", "section", "section"]


def test_box_named_after_its_role_becomes_that_role_without_literal_text():
    tree = shapes_to_layout([Shape(id="a", kind="geo", geo="rectangle", x=0, y=0, w=1000, h=300, text="Hero"),
                             Shape(id="b", kind="geo", geo="rectangle", x=0, y=320, w=1000, h=70, text="Footer")])
    assert tree.children[1].type == "footer"
    assert not any(n.text in {"Hero", "Footer"} for n in tree.walk())


def widget_page(code: str = "<script>let a=1</script>", height: object = 300) -> str:
    overlay = Overlay()
    apply_edits([{"op": "add", "position": "bottom",
                  "node": {"type": "widget", "text": "Cart", "height": height, "html": code}}], overlay, page())
    tree, style = compose(page(), Overlay(), overlay)
    return render_html(tree, "clean", style, "abc123")


def test_widget_code_only_appears_inside_the_isolated_frame():
    html = widget_page("<script>secretCode()</script>")
    assert 'sandbox="allow-scripts allow-forms" src="/api/public/widget/abc123#' in html
    assert "secretCode" not in html
    assert "allow-same-origin" not in html
    assert "height:300px" in html


def test_widget_height_stays_in_range():
    assert "height:1200px" in widget_page(height=99999)
    assert "height:120px" in widget_page(height=1)


def test_publishing_keeps_the_widget_frame():
    html = widget_page()
    frame = html[html.index("<iframe"):html.index("</iframe>") + 9]
    assert frame in sanitize_html(html)


def test_publishing_removes_other_frames_and_scripts():
    for bad in ('<iframe src="https://evil.example"></iframe>',
                '<iframe sandbox="allow-scripts allow-forms allow-same-origin" src="/api/public/widget/a#b"></iframe>',
                '<iframe sandbox="allow-scripts allow-forms" src="https://evil.example/api/public/widget/a#b"></iframe>'):
        assert "<iframe" not in sanitize_html(bad)
    forged = '<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/a#b" onload="x()"></iframe>'
    assert "onload" not in sanitize_html(forged)
    assert "<script" not in sanitize_html("<script>x()</script>")


def test_custom_html_still_cannot_run_scripts_or_add_frames():
    html = render_custom('<script>x()</script><iframe src="https://a.example"></iframe><p onclick="x()">Hi</p>', "s")
    assert "<script" not in html and "<iframe" not in html and "onclick" not in html


def test_widget_loader_is_locked_down():
    with TestClient(app) as client:
        response = client.get("/api/public/widget/abc123")
    policy = response.headers["content-security-policy"]
    assert response.status_code == 200
    assert policy == WIDGET_POLICY
    assert "allow-same-origin" not in policy
    assert "default-src 'none'" in policy


def test_styling_a_widget_from_outside_is_refused_except_its_box():
    overlay = Overlay()
    apply_edits([{"op": "add", "position": "bottom",
                  "node": {"type": "widget", "html": "<p>Timer</p>"}}], overlay, page())
    widget = overlay.additions[0].node.id
    tree, _ = compose(page(), Overlay(), overlay)
    refused = apply_edits([{"op": "css", "target": widget, "css": {"--accent": "red"}}], overlay, tree)
    assert (refused.applied, refused.skipped, refused.widget_style_refused) == (0, 0, 1)
    assert apply_edits([{"op": "style", "target": widget, "style": {"bg": "red"}}], overlay, tree).applied == 0
    assert apply_edits([{"op": "css", "target": widget, "css": {"height": "600px"}}], overlay, tree).applied == 1


def test_custom_html_with_live_code_becomes_a_widget_when_added():
    overlay = Overlay()
    apply_edits([{"op": "add", "position": "bottom", "node": {"type": "html", "html": "<b>0</b><script>go()</script>"}}],
                overlay, page())
    assert overlay.additions[0].node.type == "widget"


def test_replacing_an_element_with_live_code_keeps_the_code_running_in_a_widget():
    overlay = Overlay()
    section = add_section(overlay, "Order cart")
    tree, _ = compose(page(), Overlay(), overlay)
    result = apply_edits([{"op": "html", "target": section, "height": 700,
                           "html": "<button onclick='add()'>+</button>"}], overlay, tree)
    assert result.applied == 1
    composed, _ = compose(page(), Overlay(), overlay)
    assert [c.type for c in composed.children] == ["widget"]
    assert composed.children[0].css["height"] == "700px"


def test_plain_custom_html_stays_in_the_page():
    overlay = Overlay()
    section = add_section(overlay, "Pricing")
    tree, _ = compose(page(), Overlay(), overlay)
    apply_edits([{"op": "html", "target": section, "html": "<h2>Plans</h2><p>one=two</p>"}], overlay, tree)
    composed, _ = compose(page(), Overlay(), overlay)
    assert composed.children[0].type == "section" and composed.children[0].html


def test_widgets_cannot_be_made_by_retyping_an_element():
    overlay = Overlay()
    section = add_section(overlay, "Hero")
    tree, _ = compose(page(), Overlay(), overlay)
    assert apply_edits([{"op": "retype", "target": section, "type": "widget"}], overlay, tree).applied == 0


def test_move_places_a_section_before_a_later_one():
    overlay = Overlay()
    hero = add_section(overlay, "Hero")
    add_section(overlay, "Menu")
    team = add_section(overlay, "Team")
    tree, _ = compose(page(), Overlay(), overlay)
    result = apply_edits([{"op": "move", "target": team, "after": hero}], overlay, tree)
    assert result.applied == 1
    assert headings(overlay) == ["Hero", "Team", "Menu"]


def test_move_keeps_sections_that_were_placed_after_the_moved_one():
    overlay = Overlay()
    add_section(overlay, "Hero")
    menu = add_section(overlay, "Menu")
    tree, _ = compose(page(), Overlay(), overlay)
    apply_edits([{"op": "add", "after": menu, "position": "bottom", "node": {"type": "heading", "text": "Note"}}],
                overlay, tree)
    tree, _ = compose(page(), Overlay(), overlay)
    apply_edits([{"op": "move", "target": menu, "position": "top"}], overlay, tree)
    assert headings(overlay) == ["Menu", "Note", "Hero"]


def test_move_refuses_a_section_into_itself():
    overlay = Overlay()
    section = add_section(overlay, "Hero")
    tree, _ = compose(page(), Overlay(), overlay)
    assert apply_edits([{"op": "move", "target": section, "inside": section}], overlay, tree).applied == 0


def test_widget_example_finds_elements_without_relying_on_ids_as_variables():
    html = json.loads(WIDGET_EXAMPLE)["node"]["html"]
    assert "document.getElementById" in html
    for name in ("items", "total", "order"):
        assert f"{name}." not in html.split("<script>")[1]


def test_starting_a_new_site_keeps_the_logo():
    logo = "data:image/png;base64,iVBORw0KGgo="
    overlay = Overlay(page=PageStyle(logo_image=logo, accent="#112233"))
    apply_edits([{"op": "reset"}], overlay, page())
    assert overlay.page.logo_image == logo
    assert overlay.page.accent is None


def test_chat_never_builds_card_or_password_fields():
    overlay = Overlay()
    apply_edits([{"op": "add", "position": "bottom", "node": {"type": "form", "children": [
        {"type": "input", "text": "Card number"},
        {"type": "input", "text": "كلمة السر"},
        {"type": "input", "text": "Your name"}]}}], overlay, page())
    assert [c.text for c in overlay.additions[0].node.children] == ["Your name"]


def test_card_numbers_and_passwords_are_not_stored_from_submissions():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Shop"}).json()
        publish_site(client, project["id"])
        response = client.post(
            f"/api/public/orders/{project['id']}",
            content="name=Sam&password=abc&note=4242+4242+4242+4242&phone=0599123456",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 201
        orders = client.get(f"/api/projects/{project['id']}/orders",
                            headers={"x-owner-token": project["owner_token"]}).json()
    assert orders[0]["payload"] == {"name": "Sam", "phone": "0599123456"}


def test_order_confirmation_shows_the_number_and_details_safely():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Shop"}).json()
        publish_site(client, project["id"])
        response = client.post(
            f"/api/public/orders/{project['id']}?embedded=1&bg=%231a120b&text=red;}}&accent=%23c9a96e",
            content="order=2+x+Latte&name=%3Cb%3ESam%3C%2Fb%3E",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
    assert response.status_code == 201
    assert "Order #" in response.text and "2 x Latte" in response.text
    assert "<b>Sam" not in response.text and "&lt;b&gt;Sam" in response.text
    assert "background:#1a120b" in response.text
    assert "red;" not in response.text
    assert "No payment was taken" in response.text


def test_arabic_orders_get_an_arabic_confirmation():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Shop"}).json()
        publish_site(client, project["id"])
        response = client.post(
            f"/api/public/orders/{project['id']}?embedded=1",
            content="name=%D8%B3%D8%A7%D9%85".encode(),
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
    assert "تم استلام طلبك" in response.text


def test_phone_numbers_are_not_mistaken_for_cards():
    assert looks_like_card_number("4242 4242 4242 4242")
    assert not looks_like_card_number("0599123456")


def test_reply_language_follows_the_latest_message():
    arabic = build_messages(page(), PageStyle(), "clean", [], "غير اللون")[-1]["content"]
    arabizi = build_messages(page(), PageStyle(), "clean", [], "bdi el logo akbar")[-1]["content"]
    english = build_messages(page(), PageStyle(), "clean", [], "add a dark mode button")[-1]["content"]
    assert "Reply language: Arabic" in arabic
    assert "Reply language: Arabic" in arabizi
    assert "Reply language: English" in english
    accented = build_messages(page(), PageStyle(), "clean", [], "Make a menu for my café")[-1]["content"]
    assert "Reply language: English" in accented
    greek = build_messages(page(), PageStyle(), "clean", [], "πρόσθεσε ένα μενού")[-1]["content"]
    assert "Reply language: the same language" in greek
    assert fallback_text("done", "غير اللون").startswith("تم")
    assert fallback_text("done", "change it").startswith("Done")


def test_invented_photo_links_are_removed_but_given_ones_stay():
    given = "https://example.com/my-cup.jpg"
    op = {"op": "add", "node": {"type": "html", "html": f'<img src="{given}"><img src="https://images.unsplash.com/x.jpg">'}}
    cleaned, removed = strip_invented_images(op, f"use this photo {given}")
    assert removed == 1
    assert given in cleaned["node"]["html"]
    assert "unsplash" not in cleaned["node"]["html"]


def test_invented_photo_in_css_leaves_nothing_to_apply():
    op = {"op": "css", "target": "u:1", "css": {"content": "url('https://images.unsplash.com/x.jpg')"}}
    cleaned, removed = strip_invented_images(op, "put a real photo here")
    assert removed == 1
    assert cleaned["css"] == {}


def test_reply_survives_broken_json_from_the_model():
    broken = '{"reply": "ضفت خيار "الدفع عند الاستلام" للفورم.", "is_question": false, "edits": [{"op": "text"'
    assert recover_reply(broken) == ('ضفت خيار "الدفع عند الاستلام" للفورم.', False)
    assert recover_reply("not json at all") == ("", False)


def test_youtube_thumbnails_are_allowed():
    html = '<a href="https://youtu.be/a"><img src="https://i.ytimg.com/vi/a/hqdefault.jpg"></a>'
    cleaned, removed = strip_invented_images({"op": "html", "target": "u:1", "html": html}, "")
    assert removed == 0
    assert cleaned["html"] == html


def test_long_conversations_stay_in_context():
    history = [{"role": "user", "text": f"request {i}"} for i in range(40)]
    messages = build_messages(page(), PageStyle(), "clean", history, "next")
    assert messages[1]["content"] == "request 0"


def test_prompt_is_honest_about_what_pages_cannot_do():
    assert "JavaScript runs only inside" in CHAT_SYSTEM
    assert "Never ask visitors for card numbers" in CHAT_SYSTEM
