from __future__ import annotations

from app.schemas import CONTAINER_TYPES, LayoutNode, NodePatch, Overlay, PageStyle


def _merged_patch(node_id: str, layers: list[Overlay]) -> NodePatch | None:
    patch: NodePatch | None = None
    for layer in layers:
        p = layer.nodes.get(node_id)
        if p is None:
            continue
        if patch is None:
            patch = p.model_copy(deep=True)
            continue
        if p.type is not None:
            patch.type = p.type
        if p.text is not None:
            patch.text = p.text
        patch.style = {**patch.style, **p.style}
        patch.css = {**patch.css, **p.css}
        if p.html is not None:
            patch.html = p.html
        patch.hidden = patch.hidden or p.hidden
        patch.props = {**patch.props, **p.props}
    return patch


def _insert_additions(root: LayoutNode, layers: list[Overlay]) -> None:
    existing = {n.id for n in root.walk()}
    placed_on_top: dict[str, int] = {}
    placed_after: dict[str, str] = {}
    for layer in layers:
        pending = [add for add in layer.additions if add.node.id not in existing]
        while pending:
            ready = [add for add in pending if not _waits_for_another(add, pending)] or pending
            for add in ready:
                if add.node.id in existing:
                    continue
                node = add.node.model_copy(deep=True)
                placed = False
                if add.inside and add.inside != root.id:
                    target = root.find(add.inside)
                    if target is not None and target.type in CONTAINER_TYPES:
                        if add.position == "top":
                            index = placed_on_top.get(target.id, 0)
                            target.children.insert(index, node)
                            placed_on_top[target.id] = index + 1
                        else:
                            target.children.append(node)
                        placed = True
                if not placed and add.after:
                    anchor = placed_after.get(add.after, add.after)
                    placed = _insert_after(root, anchor, node) or _insert_after(root, add.after, node)
                    if placed:
                        placed_after[add.after] = node.id
                if not placed:
                    if add.position == "top":
                        idx = 1 if root.children and root.children[0].type == "navbar" and node.type != "navbar" else 0
                        root.children.insert(idx, node)
                    else:
                        root.children.append(node)
                existing.update(n.id for n in node.walk())
            pending = [add for add in pending if not any(add is done for done in ready)]


def _waits_for_another(add, pending: list) -> bool:
    others = {n.id for other in pending if other is not add for n in other.node.walk()}
    return bool({add.after, add.inside} & others)


def _insert_after(root: LayoutNode, target_id: str, node: LayoutNode) -> bool:
    for parent in root.walk():
        for i, child in enumerate(parent.children):
            if child.id == target_id:
                parent.children.insert(i + 1, node)
                return True
    return False


def _apply_moves(root: LayoutNode, layers: list[Overlay]) -> None:
    for layer in layers:
        for move in layer.moves:
            parent = next((p for p in root.walk() if any(c.id == move.target for c in p.children)), None)
            if parent is None:
                continue
            index = next(i for i, c in enumerate(parent.children) if c.id == move.target)
            node = parent.children[index]
            if {move.after, move.inside} & {n.id for n in node.walk()}:
                continue
            parent.children.pop(index)
            if not _place(root, node, move.position, move.after, move.inside):
                parent.children.insert(index, node)


def _place(root: LayoutNode, node: LayoutNode, position: str, after: str | None, inside: str | None) -> bool:
    if inside and inside != root.id:
        target = root.find(inside)
        if target is None or target.type not in CONTAINER_TYPES:
            return False
        if position == "top":
            target.children.insert(0, node)
        else:
            target.children.append(node)
        return True
    if after:
        return _insert_after(root, after, node)
    if position == "top":
        below_navbar = root.children and root.children[0].type == "navbar" and node.type != "navbar"
        root.children.insert(1 if below_navbar else 0, node)
    else:
        root.children.append(node)
    return True


def _apply_patches(node: LayoutNode, layers: list[Overlay]) -> LayoutNode | None:
    patch = _merged_patch(node.id, layers)
    if patch is not None:
        if patch.hidden:
            return None
        if patch.type is not None and patch.type != "page":
            if (patch.type in CONTAINER_TYPES) == (node.type in CONTAINER_TYPES) or not node.children:
                node.type = patch.type
        if patch.text is not None:
            node.text = patch.text
        node.style = {**node.style, **patch.style}
        node.css = {**node.css, **patch.css}
        if patch.html is not None:
            node.html = patch.html or None
        node.props = {**node.props, **patch.props}
    kept = []
    for child in node.children:
        out = _apply_patches(child, layers)
        if out is not None:
            kept.append(out)
    node.children = kept
    return node


def compose(instant: LayoutNode, ai: Overlay, user: Overlay) -> tuple[LayoutNode, PageStyle]:
    layers = [ai, user]
    root = instant.model_copy(deep=True)
    _insert_additions(root, layers)
    _apply_moves(root, layers)
    root = _apply_patches(root, layers) or LayoutNode(id="page", type="page")

    page = PageStyle()
    for layer in layers:
        for key in PageStyle.model_fields:
            value = getattr(layer.page, key)
            if value is not None:
                setattr(page, key, value)
    sheets = [layer.page.css for layer in layers if layer.page.css]
    page.css = "\n".join(sheets) if sheets else None
    return root, page


def prune_overlay(overlay: Overlay, valid_ids: set[str]) -> Overlay:
    addition_ids = {n.id for a in overlay.additions for n in a.node.walk()}
    keep = valid_ids | addition_ids
    overlay.nodes = {k: v for k, v in overlay.nodes.items() if k in keep}
    overlay.moves = [m for m in overlay.moves if m.target in keep]
    return overlay
