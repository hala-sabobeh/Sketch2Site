from app.pipeline import edit
from app.pipeline.compose import compose
from app.schemas import LayoutNode, Overlay


def node(id, type, text=None, children=()):
    return LayoutNode(id=id, type=type, text=text, children=list(children))


def built_on_drawing(drawn_button="View the menu", added_button="View the menu", added_map=True):
    added_hero = node("u:hero", "section", children=[
        node("u:h", "heading", "Hala's Café"), node("u:p", "paragraph", "Specialty coffee and warm sweets"),
        node("u:b1", "button", added_button), node("u:b2", "button", "Visit us"), node("u:img", "image")])
    visit = node("u:visit", "section", children=[node("u:vh", "heading", "Visit us")]
                 + ([node("u:map", "map", "Al-Irsal Street, Ramallah")] if added_map else []))
    return node("page", "page", children=[
        node("grp:shape:nav", "group", children=[node("shape:nav", "navbar", children=[node("u:l", "link", "Menu")])]),
        node("shape:hero", "section", children=[node("shape:hero:label", "heading", "More than coffee"),
                                               node("u:sub", "button", drawn_button)]),
        node("shape:map", "map", "Al-Irsal Street, Ramallah"),
        added_hero,
        node("u:drinks", "section", children=[node("u:dh", "heading", "Drinks")]),
        visit,
    ])


def test_a_drawn_hero_and_map_repeated_by_new_sections_are_hidden():
    tree = built_on_drawing()
    assert edit.drawn_duplicates(tree) == ["shape:hero", "shape:map"]
    user = Overlay()
    edit.hide_drawn_duplicates(user, tree)
    page, _ = compose(tree, Overlay(), user)
    assert [c.id for c in edit._drawn_top(page)] == ["shape:nav", "u:hero", "u:drinks", "u:visit"]


def test_a_drawn_section_with_its_own_content_stays():
    assert "shape:hero" not in edit.drawn_duplicates(built_on_drawing(drawn_button="Book a table",
                                                                     added_button="See prices"))


def test_the_only_map_on_the_page_stays():
    assert "shape:map" not in edit.drawn_duplicates(built_on_drawing(added_map=False))


def test_a_richer_drawn_section_is_not_replaced_by_a_smaller_one():
    tree = node("page", "page", children=[
        node("shape:hero", "section", children=[node("a", "heading", "Welcome"), node("b", "button", "Order"),
                                               node("c", "paragraph", "Fresh bread"), node("d", "image")]),
        node("u:small", "section", children=[node("e", "button", "Order")]),
    ])
    assert edit.drawn_duplicates(tree) == []


def test_sections_added_by_the_chat_are_never_hidden():
    tree = node("page", "page", children=[
        node("u:one", "section", children=[node("a", "button", "Order")]),
        node("u:two", "section", children=[node("b", "button", "Order"), node("c", "heading", "More")]),
    ])
    assert edit.drawn_duplicates(tree) == []


def test_rows_of_cards_keep_equal_widths_when_they_wrap():
    from app.pipeline.layout_to_html import render_html
    from app.schemas import PageStyle
    row = node("u:row", "group", children=[node(f"u:c{i}", "card", children=[node(f"u:t{i}", "heading", "Tea")])
                                           for i in range(4)])
    row.layout = "row"
    html = render_html(node("page", "page", children=[node("u:s", "section", children=[row])]), "clean", PageStyle())
    assert 'has(>[data-type="card"])' in html and "repeat(auto-fit,minmax(min(200px,100%),1fr))" in html
    assert 'class="group row" data-id="u:row"' in html or 'data-id="u:row"' in html
