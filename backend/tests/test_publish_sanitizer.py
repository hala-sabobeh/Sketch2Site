from app.pipeline.sanitize import sanitize_html


def test_page_text_that_looks_like_an_attribute_is_unchanged():
    html = '<p class="a">Pay online = save 10%</p><img alt="Order online = now" src="https://x.test/a.png">'
    assert sanitize_html(html) == html


def test_event_handlers_are_removed_in_every_spelling():
    cleaned = sanitize_html("""<img src="x" onerror="a()"><svg/onload=b()><a href="#"onclick='c()'>x</a>""")
    assert "onerror" not in cleaned and "onload" not in cleaned and "onclick" not in cleaned


def test_script_urls_are_neutralised_even_when_obfuscated():
    cleaned = sanitize_html('<a href="java&#10;script:a()">x</a><form action=" JavaScript:b()"></form>')
    assert "script:" not in cleaned.lower()


def test_scripts_and_frames_are_removed_but_widgets_stay():
    frame = '<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/abc#e30" title="Cart"></iframe>'
    cleaned = sanitize_html(f'<script>a()</script><iframe src="https://x.test"></iframe>{frame}')
    assert cleaned == frame


def _document(**node):
    from app.pipeline.layout_to_html import render_html
    from app.schemas import LayoutNode
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="n", **node)])
    return render_html(tree, "clean")


def test_arabic_pages_are_right_to_left():
    assert '<html lang="ar" dir="rtl">' in _document(type="heading", text="قائمة القهوة والحلويات")


def test_english_pages_stay_left_to_right():
    assert '<html lang="en" dir="ltr">' in _document(type="heading", text="Coffee menu")


def test_css_inside_custom_html_does_not_decide_the_direction():
    html = "<style>.a{color:red;background:blue;border:none}</style><p>قهوة</p>"
    assert 'dir="rtl"' in _document(type="html", html=html)


def test_sections_in_a_row_wrap_instead_of_being_squeezed():
    from app.pipeline.layout_to_html import BASE_CSS
    assert ".row:not(.navbar){flex-wrap:wrap}" in BASE_CSS
    assert ".row>.custom,.row>.widget{flex:1 1 320px;min-width:min(320px,100%)}" in BASE_CSS
    assert ".row>.section,.row>.card" in BASE_CSS
