import pytest

from app.pipeline import edit
from app.pipeline.layout_to_html import render_html
from app.schemas import LayoutNode, Overlay

PHOTO = "/api/public/images/abc/0123456789abcdef0123456789abcdef.png"


def build(*ops, tree=None):
    tree = tree or LayoutNode(id="page", type="page")
    overlay = Overlay()
    result = edit.apply_edits(list(ops), overlay, tree)
    from app.pipeline.compose import compose
    composed, page = compose(tree, Overlay(), overlay)
    return result, render_html(composed, "clean", page)


@pytest.mark.parametrize("node", [
    {"type": "logo", "children": [{"type": "text", "text": "Sunny Bakery"}]},
    {"type": "logo", "content": "Sunny Bakery"},
    {"type": "logo", "label": "Sunny Bakery"},
    {"type": "logo", "children": ["Sunny Bakery"]},
    {"type": "logo", "text": "Sunny Bakery"},
])
def test_text_is_found_however_the_model_nests_it(node):
    _, html = build({"op": "add", "node": node})
    assert "Sunny Bakery" in html and "Brand" not in html


def test_loose_text_inside_a_section_becomes_a_paragraph():
    _, html = build({"op": "add", "node": {"type": "section", "children": [{"type": "text", "text": "Fresh daily"}]}})
    assert "<p" in html and "Fresh daily" in html


def test_text_cannot_inject_markup():
    _, html = build({"op": "add", "node": {"type": "heading", "children": [{"type": "text", "text": "<script>a()</script>"}]}})
    assert "<script>a()" not in html


@pytest.mark.parametrize("key", ["src", "url", "image", "text"])
def test_image_node_shows_the_photo_from_any_field(key):
    _, html = build({"op": "add", "node": {"type": "image", key: PHOTO, "alt": "Our shop"}})
    assert f'src="{PHOTO}"' in html and 'alt="Our shop"' in html


def test_photo_can_replace_an_existing_placeholder():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="hero-img", type="image")])
    result, html = build({"op": "text", "target": "hero-img", "text": PHOTO}, tree=tree)
    assert result.applied == 1 and f'src="{PHOTO}"' in html


@pytest.mark.parametrize("address", ["javascript:alert(1)", "http://x.test/a.png", "/etc/passwd"])
def test_unsafe_image_addresses_are_not_used(address):
    _, html = build({"op": "add", "node": {"type": "image", "src": address}})
    assert address not in html.replace("&quot;", "") or "<img" not in html


def test_image_address_invented_by_the_model_is_removed():
    op = {"op": "add", "node": {"type": "image", "src": "https://stock.example/fake.jpg"}}
    cleaned, removed = edit.strip_invented_images(op, "make a hero")
    assert removed == 1 and "src" not in cleaned["node"]


def test_image_address_from_the_user_is_kept():
    op = {"op": "add", "node": {"type": "image", "text": PHOTO}}
    cleaned, removed = edit.strip_invented_images(op, f"Add this photo: {PHOTO}")
    assert removed == 0 and cleaned["node"]["text"] == PHOTO


def test_photo_fills_the_first_empty_placeholder():
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="done", type="image", html="<img>"), LayoutNode(id="hero-img", type="image")])
    overlay = Overlay()
    assert edit.place_photo(PHOTO, overlay, tree)
    assert PHOTO in overlay.nodes["hero-img"].html


def test_photo_is_added_when_there_is_no_placeholder():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="s", type="section")])
    overlay = Overlay()
    assert edit.place_photo(PHOTO, overlay, tree)
    assert PHOTO in overlay.additions[0].node.html and overlay.additions[0].after == "s"


def test_photo_addresses_are_found_in_a_message():
    assert edit.uploaded_photos(f"Add this photo to the page: {PHOTO} Put it on top") == [PHOTO]
    assert edit.uploaded_photos("https://x.test/a.png") == []


def test_input_label_can_come_from_its_placeholder():
    _, html = build({"op": "add", "node": {"type": "form", "children": [
        {"type": "input", "placeholder": "Your phone"}, {"type": "button", "text": "Send"}]}})
    assert "Your phone" in html and "Your answer" not in html


@pytest.mark.parametrize("target", ["u:hero", "hero", "[u:hero]", " hero "])
def test_ids_written_without_their_prefix_still_work(target):
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="u:hero", type="section", children=[LayoutNode(id="u:title", type="heading", text="Old")])])
    result, html = build({"op": "text", "target": target.replace("hero", "title"), "text": "New"}, tree=tree)
    assert result.applied == 1 and "New" in html


def test_after_and_inside_are_resolved_too():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="shape:a", type="section")])
    overlay = Overlay()
    result = edit.apply_edits([{"op": "add", "after": "a", "node": {"type": "heading", "text": "Hi"}}], overlay, tree)
    assert result.applied == 1 and overlay.additions[0].after == "shape:a"


def test_unknown_ids_are_still_refused():
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="u:title", type="heading", text="Old")])
    result, _ = build({"op": "text", "target": "missing", "text": "New"}, tree=tree)
    assert result.applied == 0
