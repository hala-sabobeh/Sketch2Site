from fastapi.testclient import TestClient

from app.main import app
from app.llm.prompts import CHAT_SYSTEM
from app.pipeline.compose import compose
from app.api.widgets import WIDGET_POLICY
from app.pipeline.custom_html import render_custom
from app.pipeline.layout_to_html import render_html
from app.pipeline.sanitize import sanitize_html
from app.pipeline.edit import apply_edits, build_messages, fallback_text, recover_reply, strip_invented_images
from app.schemas import LayoutNode, Overlay, PageStyle, looks_like_card_number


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
    assert apply_edits([{"op": "css", "target": widget, "css": {"--accent": "red"}}], overlay, tree).applied == 0
    assert apply_edits([{"op": "style", "target": widget, "style": {"bg": "red"}}], overlay, tree).applied == 0
    assert apply_edits([{"op": "css", "target": widget, "css": {"height": "600px"}}], overlay, tree).applied == 1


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
        response = client.post(
            f"/api/public/orders/{project['id']}",
            content="name=Sam&password=abc&note=4242+4242+4242+4242&phone=0599123456",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 201
        orders = client.get(f"/api/projects/{project['id']}/orders",
                            headers={"x-orders-token": project["owner_token"]}).json()
    assert orders[0]["payload"] == {"name": "Sam", "phone": "0599123456"}


def test_phone_numbers_are_not_mistaken_for_cards():
    assert looks_like_card_number("4242 4242 4242 4242")
    assert not looks_like_card_number("0599123456")


def test_reply_language_follows_the_latest_message():
    arabic = build_messages(page(), PageStyle(), "clean", [], "غير اللون")[-1]["content"]
    arabizi = build_messages(page(), PageStyle(), "clean", [], "bdi el logo akbar")[-1]["content"]
    english = build_messages(page(), PageStyle(), "clean", [], "add a dark mode button")[-1]["content"]
    assert "Reply language: Arabic" in arabic
    assert "Reply language: Arabic" in arabizi
    assert "Reply language: the same language" in english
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
