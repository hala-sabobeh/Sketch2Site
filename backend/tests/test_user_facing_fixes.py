from app.pipeline.layout_to_html import render_html
from app.pipeline.safe_css import clean_declarations
from app.publish.local import site_suffix, site_url
from app.realtime.session import ProjectSession
from app.schemas import Addition, LayoutNode, PageStyle


class FakeProject:
    id = "p1"
    name = "Test"
    theme_id = "warm"
    current_version_id = None
    state = None


def session_with_page_colors() -> ProjectSession:
    session = ProjectSession(FakeProject())
    session.user_overlay.page = PageStyle(bg="#fff8f0", color="#222222", accent="#c4572e", font="serif")
    session.user_overlay.additions.append(
        Addition(node=LayoutNode(id="u:1", type="heading", text="Hello"), position="bottom")
    )
    return session


def test_changing_theme_clears_page_colors_but_keeps_font():
    session = session_with_page_colors()
    session.apply_theme("bold")
    page = session.user_overlay.page
    assert (page.bg, page.color, page.accent) == (None, None, None)
    assert page.font == "serif"
    assert "--bg:#0f1117" in session.render()


def test_reselecting_the_same_theme_keeps_page_colors():
    session = session_with_page_colors()
    session.apply_theme("warm")
    assert session.user_overlay.page.bg == "#fff8f0"


def test_theme_preview_shows_the_real_theme_without_changing_the_page():
    session = session_with_page_colors()
    assert "--bg:#0f1117" in session.render("bold")
    assert session.user_overlay.page.bg == "#fff8f0"
    assert "--bg:#fff8f0" in session.render()


def test_fixed_grids_become_fluid():
    fluid = "repeat(auto-fit,minmax(min(220px,100%),1fr))"
    assert clean_declarations({"grid-template-columns": "repeat(3,1fr)"})["grid-template-columns"] == fluid
    assert clean_declarations({"grid-template-columns": "1fr 1fr 1fr"})["grid-template-columns"] == fluid
    assert clean_declarations({"grid-template-columns": "240px 1fr"})["grid-template-columns"] == fluid
    assert clean_declarations({"grid-template-columns": "1fr"})["grid-template-columns"] == "1fr"


def test_flex_rows_wrap_but_columns_do_not():
    assert clean_declarations({"display": "flex"})["flex-wrap"] == "wrap"
    assert "flex-wrap" not in clean_declarations({"display": "flex", "flex-direction": "column"})
    assert clean_declarations({"display": "flex", "flex-wrap": "nowrap"})["flex-wrap"] == "nowrap"


def render_node(node: LayoutNode) -> str:
    return render_html(LayoutNode(id="page", type="page", children=[node]), "bold", PageStyle())


def test_text_is_readable_on_custom_backgrounds():
    light = render_node(LayoutNode(id="a", type="button", text="Go", style={"bg": "pink"}))
    assert "color:#1a1a1a" in light
    dark = render_node(LayoutNode(id="a", type="section", css={"background": "linear-gradient(#111111,#222222)"}))
    assert "color:#f7f7f7" in dark


def test_explicit_text_color_and_theme_variables_are_left_alone():
    chosen = render_node(LayoutNode(id="a", type="button", text="Go", style={"bg": "pink", "color": "#123456"}))
    assert "color:#1a1a1a" not in chosen
    themed = render_node(LayoutNode(id="a", type="section", css={"background": "var(--surface)"}))
    assert "--text:#" not in themed.split("</style>")[-1]


def test_form_inputs_get_meaningful_placeholders():
    form = LayoutNode(id="f", type="form", children=[
        LayoutNode(id="i1", type="input"),
        LayoutNode(id="i2", type="input"),
        LayoutNode(id="i3", type="input", text="Phone"),
    ])
    html = render_node(form)
    assert 'placeholder="Your name"' in html and 'placeholder="Your email"' in html
    assert 'placeholder="Phone"' in html and "Type here" not in html


def test_publish_address_uses_the_configured_port():
    assert site_suffix() == ".localhost:8000"
    assert site_url("bakery") == "http://bakery.localhost:8000"


def test_hard_coded_low_contrast_colors_are_corrected_in_custom_html():
    html = render_node(LayoutNode(id="c", type="html", html=(
        "<style>.link{color:#3a2a1e}.cta{background:#ffffff;color:#ffffff}"
        ".card{background:#ffffff}.card h3{color:#333333}</style>"
        '<a class="link">Menu</a><p style="color:#222222">Hi</p>'
    )))
    assert "color:var(--text)" in html
    assert "#ffffff;color:#1a1a1a" in html
    assert 'style="color:var(--text)"' in html


def test_colors_with_enough_contrast_are_left_alone():
    html = render_node(LayoutNode(id="c", type="html", html="<style>.a{color:#ffffff}.b{background:#000000;color:#ffffff}</style>"))
    assert ".a{color:#ffffff}" in html
    assert "background:#000000;color:#ffffff" in html


def test_text_is_checked_against_its_parent_background():
    footer = LayoutNode(id="f", type="footer", css={"background": "#2d2d2d", "color": "#f5efe7"}, children=[
        LayoutNode(id="p", type="paragraph", text="Copyright", style={"color": "#7a6f65"}),
    ])
    html = render_html(LayoutNode(id="page", type="page", children=[footer]), "warm", PageStyle())
    assert 'data-id="p" data-type="paragraph" style="color:#7a6f65;color:var(--text)"' in html


def test_a_rule_on_the_accent_color_does_not_change_the_text_variable():
    html = render_node(LayoutNode(id="c", type="html", html=(
        "<style>.b{background:var(--accent);color:white}.b.x{background:var(--text)}</style>"
    )))
    assert "background:var(--accent);color:#1a1a1a}" in html
    assert "background:var(--text);color:#1a1a1a}" in html


def test_custom_sections_are_recolored_for_each_theme_not_cached_from_the_first():
    node = LayoutNode(id="c", type="html", html="<style>.b{background:var(--text);color:#ffffff}</style>")
    page = LayoutNode(id="page", type="page", children=[node])
    warm = render_html(page, "warm", PageStyle())
    bold = render_html(page, "bold", PageStyle())
    assert "background:var(--text);color:#ffffff" in warm
    assert "background:var(--text);color:#1a1a1a" in bold


def css_vars(html: str) -> dict[str, str]:
    block = html.split(":root{", 1)[1].split("}", 1)[0]
    return dict(part.split(":", 1) for part in block.split(";"))


def test_dark_page_background_recolors_cards_borders_and_muted_text():
    html = render_node(LayoutNode(id="a", type="card")).replace("", "")
    page = LayoutNode(id="page", type="page", children=[LayoutNode(id="a", type="card")])
    html = render_html(page, "clean", PageStyle(bg="#1a120b", color="#f5efe4", accent="#c9a96e"))
    v = css_vars(html)
    assert v["--bg"] == "#1a120b" and v["--text"] == "#f5efe4"
    assert v["--surface"] != "#f5f7fb" and v["--muted"] != "#5b6270" and v["--border"] != "#e3e7ef"
    assert v["--accent-text"] == "#1a1a1a"


def test_small_changes_on_a_matching_theme_keep_the_theme_colors():
    page = LayoutNode(id="page", type="page", children=[LayoutNode(id="a", type="card")])
    v = css_vars(render_html(page, "warm", PageStyle(bg="#fff8f0")))
    assert v["--bg"] == "#fff8f0"
    assert v["--surface"] == "#f6ead9" and v["--muted"] == "#7a6250"


def test_unreadable_page_text_color_is_replaced():
    page = LayoutNode(id="page", type="page", children=[LayoutNode(id="a", type="card")])
    v = css_vars(render_html(page, "clean", PageStyle(bg="#111111", color="#222222")))
    assert v["--text"] == "#f7f7f7"


def test_sections_are_not_squeezed_into_a_narrow_column():
    for node_type in ("section", "footer"):
        html = render_node(LayoutNode(id="s", type=node_type, css={"max-width": "800px", "margin": "0 auto"}))
        assert "max-width:800px" not in html and "margin:0 auto" in html
    wide = render_node(LayoutNode(id="s", type="section", css={"max-width": "1100px"}))
    assert "max-width:1100px" in wide
    card = render_node(LayoutNode(id="c", type="form", css={"max-width": "600px"}))
    assert "max-width:600px" in card
