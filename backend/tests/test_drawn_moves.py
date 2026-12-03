from app.pipeline import edit
from app.pipeline.compose import compose, prune_overlay
from app.schemas import LayoutNode, Overlay


def node(id, type, text=None, children=()):
    return LayoutNode(id=id, type=type, text=text, children=list(children))


def drawing():
    return node("page", "page", children=[
        node("shape:nav", "navbar", children=[node("shape:brand", "logo", "Hala's Café")]),
        node("shape:hero", "section", children=[node("shape:title", "heading", "More than coffee")]),
        node("shape:map", "map", "Al-Irsal Street, Ramallah"),
        node("shape:footer", "footer", children=[node("shape:phone", "paragraph", "+970 59 000 4321")]),
    ])


def order(tree):
    return [child.id for child in tree.children]


def test_a_drawn_part_moves_after_another_drawn_part():
    base, user = drawing(), Overlay()
    result = edit.apply_edits([{"op": "move", "target": "shape:map", "after": "shape:nav"}], user, base)
    assert result.applied == 1 and not result.skipped
    tree, _ = compose(base, Overlay(), user)
    assert order(tree) == ["shape:nav", "shape:map", "shape:hero", "shape:footer"]


def test_a_drawn_map_moves_into_a_section_the_chat_added_in_the_same_reply():
    base, user = drawing(), Overlay()
    edits = [
        {"op": "add", "after": "shape:hero", "node": {"type": "section", "children": [
            {"type": "heading", "text": "Visit us"}]}},
    ]
    edit.apply_edits(edits, user, base)
    visit = user.additions[-1].node.id
    tree, _ = compose(base, Overlay(), user)
    result = edit.apply_edits([{"op": "move", "target": "shape:map", "inside": visit}], user, tree)
    assert result.applied == 1
    tree, _ = compose(base, Overlay(), user)
    assert [c.id for c in tree.find(visit).children][-1] == "shape:map"
    assert "shape:map" not in order(tree)


def test_moving_the_same_drawn_part_again_keeps_only_the_last_place():
    base, user = drawing(), Overlay()
    edit.apply_edits([{"op": "move", "target": "shape:map", "position": "top"}], user, base)
    edit.apply_edits([{"op": "move", "target": "shape:map", "after": "shape:hero"}], user, base)
    assert len(user.moves) == 1
    tree, _ = compose(base, Overlay(), user)
    assert order(tree) == ["shape:nav", "shape:hero", "shape:map", "shape:footer"]


def test_a_part_cannot_move_inside_itself_and_a_missing_place_changes_nothing():
    base, user = drawing(), Overlay()
    inside_itself = edit.apply_edits([{"op": "move", "target": "shape:hero", "after": "shape:title"}], user, base)
    nowhere = edit.apply_edits([{"op": "move", "target": "shape:map"}], user, base)
    assert inside_itself.applied == 0 and nowhere.applied == 0 and user.moves == []


def test_a_move_waits_quietly_when_its_drawn_anchor_is_erased():
    base, user = drawing(), Overlay()
    edit.apply_edits([{"op": "move", "target": "shape:map", "after": "shape:footer"}], user, base)
    base.children = [c for c in base.children if c.id != "shape:footer"]
    tree, _ = compose(base, Overlay(), user)
    assert order(tree) == ["shape:nav", "shape:hero", "shape:map"]


def test_moves_of_erased_parts_are_pruned_and_reset_clears_them():
    base, user = drawing(), Overlay()
    edit.apply_edits([{"op": "move", "target": "shape:map", "position": "top"}], user, base)
    prune_overlay(user, {"page", "shape:nav", "shape:hero"})
    assert user.moves == []
    edit.apply_edits([{"op": "move", "target": "shape:hero", "position": "bottom"}], user, base)
    edit.apply_edits([{"op": "reset"}], user, base)
    assert user.moves == []


def test_an_overlay_saved_before_moves_existed_still_loads():
    old = Overlay.model_validate({"nodes": {}, "additions": [], "page": {}})
    assert old.moves == []
