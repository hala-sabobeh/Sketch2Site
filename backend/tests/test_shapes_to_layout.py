from app.pipeline.layout_to_html import render_html
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.schemas import Shape


def rect(id, x, y, w, h, text=""):
    return Shape(id=id, kind="geo", geo="rectangle", x=x, y=y, w=w, h=h, text=text)


def text(id, x, y, w, h, t, size="m"):
    return Shape(id=id, kind="text", x=x, y=y, w=w, h=h, text=t, size=size)


def types(node):
    return [(c.id, c.type) for c in node.children]


def test_empty_canvas():
    tree = shapes_to_layout([])
    assert tree.type == "page" and tree.children == []
    assert "Describe your website" in render_html(tree)


def test_navbar_with_logo_and_links():
    shapes = [
        rect("nav", 0, 0, 1000, 80),
        text("brand", 20, 25, 100, 30, "Bakery"),
        text("home", 700, 25, 60, 30, "Home"),
        text("about", 800, 25, 60, 30, "About"),
        rect("hero", 0, 120, 1000, 400),
    ]
    tree = shapes_to_layout(shapes)
    nav = tree.children[0]
    assert nav.type == "navbar"
    assert [c.type for c in nav.children] == ["logo", "link", "link"]
    assert tree.children[1].type == "section"


def test_button_from_labelled_box_and_from_inner_text():
    shapes = [
        rect("sec", 0, 0, 1000, 500),
        rect("b1", 100, 100, 160, 50, text="Sign up"),
        rect("b2", 100, 300, 160, 50),
        text("t2", 120, 310, 100, 30, "Login"),
        rect("other", 0, 600, 1000, 300),
    ]
    tree = shapes_to_layout(shapes)
    btns = {n.id: n for n in tree.walk() if n.type == "button"}
    assert btns["b1"].text == "Sign up"
    assert btns["b2"].text == "Login"
    assert tree.find("t2") is None


def test_image_from_crossed_box_and_xbox():
    shapes = [
        rect("img", 0, 0, 300, 200),
        Shape(id="d1", kind="draw", x=0, y=0, w=300, h=200, points=[(0, 0), (1, 1)]),
        Shape(id="d2", kind="draw", x=0, y=0, w=300, h=200, points=[(1, 0), (0, 1)]),
        Shape(id="xb", kind="geo", geo="x-box", x=400, y=0, w=300, h=200),
    ]
    tree = shapes_to_layout(shapes)
    found = {n.id: n.type for n in tree.walk()}
    assert found["img"] == "image" and found["xb"] == "image"
    assert "d1" not in found


def test_row_detection_and_cards():
    shapes = [
        rect("sec", 0, 0, 1000, 500),
        rect("c1", 20, 50, 300, 300),
        rect("c2", 350, 60, 300, 300),
        rect("c3", 680, 55, 300, 300),
        rect("foot", 0, 600, 1000, 100),
    ]
    tree = shapes_to_layout(shapes)
    sec = tree.find("sec")
    assert sec.layout == "row"
    assert [c.type for c in sec.children] == ["card", "card", "card"]


def test_form_from_inputs_and_page_unwrap():
    shapes = [
        rect("border", 0, 0, 1200, 1200),
        rect("form", 100, 100, 600, 400),
        rect("in1", 150, 150, 400, 40),
        rect("in2", 150, 220, 400, 40),
        rect("send", 150, 300, 120, 50, text="Send"),
        text("h", 100, 20, 400, 50, "Contact us", size="xl"),
    ]
    tree = shapes_to_layout(shapes)
    assert tree.find("border") is None
    assert tree.find("form").type == "form"
    assert tree.find("in1").type == "input"
    assert tree.find("h").type == "heading" and tree.find("h").props["level"] == 1


def test_scribble_is_paragraph_and_flat_line_is_divider():
    shapes = [
        Shape(id="s", kind="draw", x=0, y=0, w=400, h=40, points=[(0, .5), (.2, 0), (.4, 1), (1, .5)]),
        Shape(id="l", kind="line", x=0, y=100, w=600, h=2, points=[(0, 0), (1, 0)]),
    ]
    tree = shapes_to_layout(shapes)
    assert tree.find("s").type == "paragraph"
    assert tree.find("l").type == "divider"


def test_render_escapes_text():
    tree = shapes_to_layout([text("t", 0, 0, 100, 30, "<script>alert(1)</script>", size="xl")])
    html = render_html(tree)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_hero_xy_cut_groups_text_column_next_to_image():
    shapes = [
        rect("hero", 0, 0, 1000, 400),
        text("h", 40, 40, 400, 50, "Fresh bread", size="xl"),
        rect("b", 40, 200, 170, 56, text="Order now"),
        Shape(id="img", kind="geo", geo="x-box", x=560, y=40, w=400, h=300),
        rect("other", 0, 500, 1000, 200),
    ]
    tree = shapes_to_layout(shapes)
    hero = tree.find("hero")
    assert hero.layout == "row"
    left, right = hero.children
    assert left.type == "group" and left.layout == "column"
    assert [c.id for c in left.children] == ["h", "b"]
    assert right.id == "img"


def test_open_hand_drawn_box_is_a_container():
    pts = [(0.05, 0), (1, 0.02), (0.98, 1), (0.02, 0.97), (0, 0.4)]
    shapes = [
        Shape(id="a", kind="draw", x=0, y=0, w=300, h=150, points=pts),
        Shape(id="b", kind="draw", x=0, y=250, w=300, h=200, points=pts),
    ]
    tree = shapes_to_layout(shapes)
    assert [c.type for c in tree.children] == ["section", "section"]
    html = render_html(tree)
    assert "dashed" in html


def test_a_drawn_box_with_a_youtube_link_or_an_address_becomes_a_video_or_map():
    page = shapes_to_layout([
        rect("v", 0, 0, 400, 240, "https://youtu.be/aqz-KE-bpKQ"),
        rect("m", 0, 300, 400, 240), text("mt", 20, 320, 300, 30, "Map: Al-Irsal Street, Ramallah"),
        rect("a", 0, 600, 400, 240, "خريطة: شارع الإرسال، رام الله"),
        rect("p", 0, 900, 400, 240, "Address: 12 Main Street"),
    ])
    nodes = {n.id: n for n in page.walk()}
    assert nodes["v"].type == "video" and nodes["v"].text == "https://youtu.be/aqz-KE-bpKQ"
    assert nodes["m"].type == "map" and nodes["m"].text == "Al-Irsal Street, Ramallah"
    assert nodes["a"].type == "map" and nodes["a"].text == "شارع الإرسال، رام الله"
    assert nodes["p"].type not in {"map", "video"}
