from app.pipeline.compose import compose
from app.pipeline.custom_html import render_custom
from app.pipeline.edit import apply_edits
from app.pipeline.layout_to_html import render_html
from app.pipeline.safe_css import clean_declarations, scope_stylesheet
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.schemas import Overlay, Shape


def test_custom_html_is_sanitized_and_scoped():
    out = render_custom(
        '<style>h2{color:red} .x{background:url(javascript:alert(1))} @import url(evil.css);</style>'
        '<h2 onclick="steal()">Plans</h2><script>alert(1)</script><iframe src="https://x"></iframe>'
        '<a href="javascript:alert(1)">a</a><a href="https://ok.com" target="x">b</a>'
        '<img src="http://insecure/x.png"><img src="https://ok.com/x.png" onerror="x()">'
        '<svg viewBox="0 0 10 10"><path d="M0 0L5 5"/></svg>',
        '[data-id="u:1"]')
    assert '[data-id="u:1"] h2{color:red}' in out
    for bad in ("onclick", "<script", "alert", "<iframe", "@import", "javascript", "http://insecure", "onerror"):
        assert bad not in out, bad
    assert 'href="https://ok.com" target="_blank"' in out and "noopener" in out
    assert '<img src="https://ok.com/x.png">' in out and 'viewBox="0 0 10 10"' in out


def test_safe_css_filters_values():
    css = clean_declarations({"backgroundImage": "linear-gradient(red,blue)", "color": "red;}body{x",
                              "behavior": "url(x.htc)", "background": "url(https://ok.com/a.png)",
                              "width": "expression(alert(1))"})
    assert css == {"background-image": "linear-gradient(red,blue)", "background": "url(https://ok.com/a.png)"}
    sheet = scope_stylesheet("body{margin:0} @media (max-width:600px){h1{font-size:2rem}}", ":root")
    assert sheet == ":root{margin:0}@media (max-width:600px){:root h1{font-size:2rem}}"


def test_chat_can_add_custom_html_css_and_sidebar():
    tree = shapes_to_layout([Shape(id="s", kind="geo", geo="rectangle", x=0, y=0, w=800, h=300)])
    user = Overlay()
    res = apply_edits([
        {"op": "css", "target": "s", "css": {"background": "linear-gradient(#fff,#eee)"}},
        {"op": "css", "target": "page", "css": "h1{text-transform:uppercase}"},
        {"op": "add", "position": "bottom", "node": {"type": "html", "html": "<h2>Pricing</h2>"}},
        {"op": "add", "position": "top", "node": {"type": "sidebar", "children": [
            {"type": "logo", "text": "Bakery"}, {"type": "link", "text": "Home"}]}},
        {"op": "add", "node": {"type": "html"}},
    ], user, tree)
    assert res.applied == 4 and res.skipped == 1
    final, page = compose(tree, Overlay(), user)
    html = render_html(final, "clean", page)
    assert "background:linear-gradient(#fff,#eee)" in html
    assert ":root h1{text-transform:uppercase}" in html
    assert "<h2>Pricing</h2>" in html
    assert 'class="with-sidebar"' in html and "<aside" in html


def test_drawn_sidebar_and_bullet_list():
    shapes = [
        Shape(id="side", kind="geo", geo="rectangle", x=0, y=0, w=150, h=800),
        Shape(id="t1", kind="text", x=20, y=20, w=100, h=30, text="Home"),
        Shape(id="t2", kind="text", x=20, y=80, w=100, h=30, text="About"),
        Shape(id="main", kind="geo", geo="rectangle", x=200, y=0, w=800, h=380),
        Shape(id="lst", kind="text", x=230, y=40, w=300, h=90, text="- Bread\n- Cakes\n- Coffee"),
        Shape(id="main2", kind="geo", geo="rectangle", x=200, y=420, w=800, h=380),
    ]
    tree = shapes_to_layout(shapes)
    assert tree.children[0].type == "sidebar"
    assert [c.type for c in tree.children[0].children] == ["logo", "link"]
    assert tree.find("lst").type == "list"
    assert "<li>Cakes</li>" in render_html(tree)


def test_reset_clears_chat_content():
    from app.pipeline.edit import apply_edits as ap
    tree = shapes_to_layout([])
    user = Overlay()
    ap([{"op": "add", "node": {"type": "section", "children": [{"type": "heading", "text": "Old"}]}},
        {"op": "style", "target": "page", "style": {"font": "serif"}}], user, tree)
    ap([{"op": "reset"}, {"op": "add", "node": {"type": "heading", "text": "New"}}], user, tree)
    final, page = compose(tree, Overlay(), user)
    html = render_html(final, "clean", page)
    assert "New" in html and "Old" not in html and page.font is None
