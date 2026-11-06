from app.pipeline.compose import compose
from app.pipeline.edit import apply_edits
from app.pipeline.layout_to_html import render_html
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.pipeline.tree_diff import changed_sections, diff_trees
from app.schemas import LayoutNode, NodePatch, Overlay, PageStyle, Shape


def base_shapes():
    return [
        Shape(id="nav", kind="geo", geo="rectangle", x=0, y=0, w=1000, h=80),
        Shape(id="brand", kind="text", x=20, y=25, w=100, h=30, text="Bakery"),
        Shape(id="hero", kind="geo", geo="rectangle", x=0, y=120, w=1000, h=400),
        Shape(id="btn", kind="geo", geo="rectangle", x=100, y=300, w=160, h=50, text="Order"),
    ]


def test_user_edits_style_add_remove_theme():
    tree = shapes_to_layout(base_shapes())
    user = Overlay()
    res = apply_edits([
        {"op": "style", "target": "btn", "style": {"bg": "pink", "radius": "full", "evil": "x"}},
        {"op": "add", "position": "bottom", "node": {"type": "footer", "children": [
            {"type": "paragraph", "text": "(c) 2026 Bakery"}]}},
        {"op": "style", "target": "page", "style": {"font": "serif", "accent": "red;}body{x"}},
        {"op": "theme", "theme_id": "warm"},
        {"op": "text", "target": "missing", "text": "nope"},
        {"op": "add", "node": {"type": "script"}},
    ], user, tree)
    assert res.applied == 4 and res.skipped == 2 and res.theme_id == "warm"
    assert user.nodes["btn"].style == {"bg": "pink", "radius": "full"}
    assert user.page.font == "serif" and user.page.accent is None

    final, page = compose(tree, Overlay(), user)
    html = render_html(final, res.theme_id, page)
    assert "background:pink" in html and "(c) 2026 Bakery" in html and "<footer" in html

    footer_id = final.children[-1].id
    apply_edits([{"op": "remove", "target": footer_id}], user, final)
    final2, _ = compose(tree, Overlay(), user)
    assert final2.find(footer_id) is None


def test_overlays_survive_new_drawing():
    tree = shapes_to_layout(base_shapes())
    ai = Overlay(nodes={"btn": NodePatch(text="Order now")})
    user = Overlay(nodes={"btn": NodePatch(style={"bg": "pink"})})
    tree2 = shapes_to_layout(base_shapes() + [
        Shape(id="new", kind="text", x=100, y=200, w=300, h=50, text="Fresh bread", size="xl")])
    final, _ = compose(tree2, ai, user)
    btn = final.find("btn")
    assert btn.text == "Order now" and btn.style["bg"] == "pink"
    assert final.find("new").type == "heading"


def test_tree_diff_sections():
    old = shapes_to_layout(base_shapes())
    shapes = base_shapes()
    shapes[3] = shapes[3].model_copy(update={"text": "Buy"})
    new = shapes_to_layout(shapes)
    d = diff_trees(old, new)
    assert "btn" in d.content_changed
    assert changed_sections(new, d) == {"hero"}
    assert diff_trees(new, new).empty


def test_navigation_logo_and_order_form_render_as_interactive_elements():
    form = LayoutNode(id="order-form", type="form", children=[
        LayoutNode(id="customer", type="input", text="Customer name",
                   props={"input_type": "text", "required": True}),
        LayoutNode(id="quantity", type="input", text="Coffee quantity",
                   props={"input_type": "number", "name": "coffee", "required": False}),
        LayoutNode(id="submit", type="button", text="Place order"),
    ])
    tree = LayoutNode(id="page", type="page", children=[
        LayoutNode(id="nav", type="navbar", children=[
            LayoutNode(id="brand", type="logo", text="Cafe"),
            LayoutNode(id="menu-link", type="link", text="Menu"),
            LayoutNode(id="order-link", type="link", text="Order online"),
        ]),
        LayoutNode(id="menu", type="section", children=[
            LayoutNode(id="menu-heading", type="heading", text="Our Menu"),
        ]),
        LayoutNode(id="order", type="section", children=[
            LayoutNode(id="order-heading", type="heading", text="Order Online"),
            form,
        ]),
    ])
    logo = "data:image/png;base64,iVBORw0KGgo="
    html = render_html(tree, page=PageStyle(logo_image=logo), project_id="project-123")

    assert 'href="#our-menu"' in html
    assert 'href="#order-online"' in html
    assert 'id="our-menu"' in html and 'id="order-online"' in html
    assert f'src="{logo}"' in html and "logo-image" in html
    assert 'action="/api/public/orders/project-123" method="post"' in html
    assert 'name="customer-name" required' in html
    assert 'type="number" name="coffee" min="0"' in html
    assert '<button type="submit"' in html
