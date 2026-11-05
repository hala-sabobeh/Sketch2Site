from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas import LayoutNode


@dataclass(frozen=True)
class NodeSig:
    type: str
    text: str | None
    parent: str | None
    children: tuple[str, ...]
    geometry: tuple


@dataclass
class TreeDiff:
    added: set[str] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)
    modified: set[str] = field(default_factory=set)
    content_changed: set[str] = field(default_factory=set)

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.modified)


def flatten(tree: LayoutNode) -> dict[str, NodeSig]:
    out: dict[str, NodeSig] = {}

    def visit(node: LayoutNode, parent: str | None) -> None:
        geo = (round(float(node.props.get("flex", 0)) / 20), node.props.get("align"),
               round(float(node.props.get("min_h", 0)) / 20))
        out[node.id] = NodeSig(node.type, node.text, parent, tuple(c.id for c in node.children), geo)
        for c in node.children:
            visit(c, node.id)

    visit(tree, None)
    return out


def diff_trees(old: LayoutNode | None, new: LayoutNode) -> TreeDiff:
    new_flat = flatten(new)
    if old is None:
        return TreeDiff(added=set(new_flat) - {"page"})
    old_flat = flatten(old)
    d = TreeDiff()
    d.added = set(new_flat) - set(old_flat)
    d.removed = set(old_flat) - set(new_flat)
    for nid in set(new_flat) & set(old_flat):
        a, b = old_flat[nid], new_flat[nid]
        if a != b:
            d.modified.add(nid)
        if a.type != b.type or a.text != b.text:
            d.content_changed.add(nid)
    return d


def changed_sections(tree: LayoutNode, d: TreeDiff) -> set[str]:
    touched = d.added | d.modified
    result: set[str] = set()
    for top in tree.children:
        ids = {n.id for n in top.walk()}
        if ids & touched:
            result.add(top.id)
    return result
