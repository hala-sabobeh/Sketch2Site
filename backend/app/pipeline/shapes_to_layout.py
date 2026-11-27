from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.config import settings
from app.ml import sketch_model
from app.pipeline.layout_to_html import youtube_id
from app.schemas import LayoutNode, Shape

IGNORED_KINDS = {"arrow", "highlight", "image", "video", "embed", "bookmark", "group"}
TEXT_KINDS = {"text", "note"}
CONTAINER_GEOS = {"rectangle"}
PAGE_WIDTH_PX = 1100
ROLE_LABELS = {
    "footer": "footer", "فوتر": "footer", "تذييل": "footer",
    "navbar": "navbar", "nav": "navbar", "header": "navbar", "هيدر": "navbar", "نافبار": "navbar",
    "sidebar": "sidebar", "سايدبار": "sidebar", "شريط جانبي": "sidebar",
    "hero": "section", "هيرو": "section",
}
CONTAINER_GUESSES = {"navbar", "footer", "sidebar", "section", "card"}


@dataclass(eq=False)
class Item:
    shape: Shape
    children: list[Item] = field(default_factory=list)
    parent: Item | None = None
    role: str = "leaf"
    node_type: str = "placeholder"
    text: str | None = None
    closed: bool = False
    consumed: bool = False
    forced_type: str | None = None
    predicted: tuple[str, float] | None = None

    @property
    def x(self) -> float:
        return self.shape.x

    @property
    def y(self) -> float:
        return self.shape.y

    @property
    def w(self) -> float:
        return max(self.shape.w, 1.0)

    @property
    def h(self) -> float:
        return max(self.shape.h, 1.0)

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2


def _overlap_area(a: Item, b: Item) -> float:
    ox = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    oy = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return max(ox, 0) * max(oy, 0)


def _contains(outer: Item, inner: Item) -> bool:
    if outer is inner:
        return False
    if inner.role == "mark":
        return outer.area >= inner.area * 0.9 and _overlap_area(outer, inner) >= 0.8 * inner.area
    if inner.role == "text":
        return _overlap_area(outer, inner) >= 0.5 * inner.area
    if outer.area <= inner.area * 1.05:
        return False
    return _overlap_area(outer, inner) >= 0.85 * inner.area


def _is_flat(w: float, h: float) -> bool:
    return h < 12 or h < w * 0.05


def _is_closed_stroke(shape: Shape) -> bool:
    pts = shape.points
    w, h = shape.w, shape.h
    if len(pts) < 4 or w < 30 or h < 30:
        return False
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    gap = math.hypot((x1 - x0) * w, (y1 - y0) * h)
    if w > 3 * h:
        return gap < 0.1 * w
    if gap < 0.35 * max(w, h):
        return True
    length = sum(math.hypot((bx - ax) * w, (by - ay) * h) for (ax, ay), (bx, by) in zip(pts, pts[1:]))
    return length >= 1.5 * (w + h)


def _is_diagonal(shape: Shape) -> bool:
    pts = shape.points
    if len(pts) < 2 or shape.h < 30:
        return False
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    return abs(x1 - x0) >= 0.7 and abs(y1 - y0) >= 0.7


def _make_items(shapes: list[Shape]) -> list[Item]:
    items: list[Item] = []
    for s in shapes:
        if s.kind in IGNORED_KINDS or (s.w < 4 and s.h < 4):
            continue
        item = Item(shape=s)
        if s.kind in TEXT_KINDS:
            if not s.text.strip():
                continue
            item.role = "text"
        elif s.kind == "frame" or (s.kind == "geo" and (s.geo or "rectangle") in CONTAINER_GEOS):
            item.role = "container"
        elif s.kind == "draw" and _is_closed_stroke(s):
            item.role = "container"
            item.closed = True
        elif s.kind in {"draw", "line"} and not _is_flat(s.w, s.h) and (s.w < 3 * s.h or _is_diagonal(s)):
            item.role = "mark"
        items.append(item)
    return items


def _assign_parents(items: list[Item]) -> None:
    containers = sorted((i for i in items if i.role == "container"), key=lambda i: i.area)
    for item in items:
        for candidate in containers:
            if _contains(candidate, item):
                item.parent = candidate
                candidate.children.append(item)
                break


def _classify_text(item: Item) -> None:
    s = item.shape
    item.text = s.text.strip()
    lines = [ln.strip() for ln in item.text.splitlines() if ln.strip()]
    bullets = sum(1 for ln in lines if ln[:1] in {"-", "*", "\u2022", "\u00b7"} or ln[:2].rstrip(".").isdigit())
    if len(lines) >= 2 and bullets >= len(lines) - 1:
        item.node_type = "list"
    elif s.kind == "note":
        item.node_type = "paragraph"
    elif s.size in {"l", "xl"}:
        item.node_type = "heading"
    else:
        item.node_type = "paragraph"


MAP_LABEL_RE = re.compile(r"^\s*(?:map|location|خريطة|خارطة|موقعنا)\s*[:：\-–]\s*(.{3,200})$",
                          re.IGNORECASE | re.DOTALL)


def _as_media(item: Item, content: str) -> bool:
    if youtube_id(content):
        item.node_type, item.text = "video", content.strip()
        return True
    match = MAP_LABEL_RE.match(content)
    if match:
        item.node_type, item.text = "map", " ".join(match.group(1).split())
        return True
    return False


def _classify_leaf(item: Item) -> None:
    s = item.shape
    if item.role == "text":
        _classify_text(item)
    elif item.role == "mark":
        item.node_type = "mark"
    elif s.kind == "geo" and _as_media(item, s.text):
        return
    elif s.kind == "geo":
        geo = s.geo or "rectangle"
        if geo == "check-box":
            item.node_type = "input"
        else:
            item.node_type = "image"
        if s.text.strip():
            item.text = s.text.strip()
    elif s.kind in {"draw", "line"}:
        if _is_flat(s.w, s.h):
            item.node_type = "divider"
        elif s.kind == "draw" and s.w > 3 * s.h:
            item.node_type = "paragraph"
        else:
            item.node_type = "placeholder"
    else:
        item.node_type = "placeholder"


def _classify_container(item: Item) -> None:
    s = item.shape
    label = s.text.strip()
    live_children = [c for c in item.children if not c.consumed]
    marks = [c for c in live_children if c.role == "mark"]
    others = [c for c in live_children if c.role != "mark"]
    texts = [c for c in others if c.role == "text"]

    if s.kind == "frame":
        item.node_type = "container"
        return

    content = label or (texts[0].shape.text.strip() if len(texts) == 1 and len(others) == 1 else "")
    if content and len(others) <= 1 and _as_media(item, content):
        for c in others:
            c.consumed = True
        return

    role = ROLE_LABELS.get(label.casefold())
    if role:
        item.node_type = "container"
        item.forced_type = role
        return

    if marks and not others and not label:
        if any(m.w > 0.4 * item.w and m.h > 0.4 * item.h for m in marks):
            item.node_type = "image"
            for m in marks:
                m.consumed = True
            return

    button_text = label or (texts[0].shape.text.strip() if len(texts) == 1 and len(others) == 1 else "")
    guess = sketch_model.confident(item)
    if guess == "button" and button_text and len(others) <= 1:
        item.node_type, item.text = "button", button_text
        for c in others:
            c.consumed = True
        return
    if guess in {"input", "image"} and not others and not marks and not label:
        item.node_type = guess
        return
    if guess in CONTAINER_GUESSES:
        item.node_type = "container"
        if label:
            item.text = label
        return

    if button_text and len(others) <= 1 and item.h <= 90 and item.w <= 360:
        item.node_type = "button"
        item.text = button_text
        for c in others:
            c.consumed = True
        return

    if not others and not marks and not label:
        if item.h <= 64 and item.w >= 2.5 * item.h:
            item.node_type = "input"
            return
        if item.w <= 140 and item.h <= 140 and not item.closed:
            item.node_type = "image"
            return

    item.node_type = "container"
    if label:
        item.text = label


def _classify(items: list[Item]) -> None:
    def depth(i: Item) -> int:
        d, p = 0, i.parent
        while p:
            d, p = d + 1, p.parent
        return d

    for item in sorted(items, key=depth, reverse=True):
        if item.role == "container":
            _classify_container(item)
        else:
            _classify_leaf(item)


def _split(items: list[Item], axis: str) -> list[list[Item]]:
    def start(i: Item) -> float:
        return i.y if axis == "y" else i.x

    def size(i: Item) -> float:
        return i.h if axis == "y" else i.w

    groups: list[list[Item]] = []
    end = 0.0
    for it in sorted(items, key=start):
        tolerance = min(10.0, 0.2 * size(it))
        if groups and start(it) < end - tolerance:
            groups[-1].append(it)
            end = max(end, start(it) + size(it))
        else:
            groups.append([it])
            end = start(it) + size(it)
    return groups


class _Builder:
    def __init__(self, items: list[Item]):
        self.items = items
        xs = [i.x for i in items] + [i.x + i.w for i in items]
        ys = [i.y for i in items] + [i.y + i.h for i in items]
        self.min_x, self.max_x = min(xs), max(xs)
        self.min_y, self.max_y = min(ys), max(ys)
        content_w = max(self.max_x - self.min_x, 600.0)
        self.scale = min(max(PAGE_WIDTH_PX / content_w, 0.5), 4.0)

    def px(self, v: float, lo: float, hi: float) -> int:
        return int(min(max(v * self.scale, lo), hi))


    def container_type(self, item: Item, depth: int, top_level: list[Item]) -> str:
        if item.forced_type:
            return item.forced_type
        kids = [c for c in item.children if not c.consumed and c.node_type != "mark"]
        if any(c.node_type == "input" for c in kids):
            return "form"
        if depth > 0:
            return "card"
        guess = sketch_model.confident(item)
        if guess in {"navbar", "footer", "section"} or (guess == "sidebar" and len(top_level) >= 2):
            return guess
        content_h = self.max_y - self.min_y
        content_w = self.max_x - self.min_x
        at_edge = item.x <= self.min_x + 0.1 * content_w or item.x + item.w >= self.max_x - 0.1 * content_w
        if item.h >= 2.2 * item.w and item.h >= 0.5 * content_h and at_edge and len(top_level) >= 2:
            return "sidebar"
        wide = item.w >= 4 * item.h and item.h <= max(80, 0.12 * content_h)
        if wide and len(top_level) >= 1:
            if item.y <= min(i.y for i in top_level) + 5:
                return "navbar"
            if len(top_level) >= 2 and item.y + item.h >= max(i.y + i.h for i in top_level) - 5:
                return "footer"
        return "section"


    def node(self, item: Item, depth: int, parent_box: tuple[float, float], siblings: list[Item],
             parent_type: str) -> LayoutNode:
        t = item.node_type
        if t == "container":
            t = self.container_type(item, depth, siblings)
            node = LayoutNode(id=item.shape.id, type=t)
            props = node.props
            kids = [c for c in item.children if not c.consumed and c.node_type != "mark"]
            if t not in {"navbar", "sidebar"}:
                props["min_h"] = self.px(item.h * 0.9, 48, 640)
            if item.text:
                node.children.append(LayoutNode(
                    id=f"{item.shape.id}:label", type="heading", text=item.text,
                    props={"level": 3 if depth else 2}))
            self.fill(node, kids, depth + 1, (item.w, item.x), t)
        else:
            node = LayoutNode(id=item.shape.id, type=t, text=item.text)
            props = node.props
            if t == "heading":
                level = 1 if item.shape.size == "xl" else 2
                props["level"] = min(level + (1 if depth > 1 else 0), 4)
            if t == "image":
                props["min_h"] = self.px(item.h, 40, 520)
                if item.shape.kind == "geo" and item.shape.geo == "ellipse":
                    props["round"] = True
            if t == "input" and item.shape.kind == "geo" and item.shape.geo == "check-box":
                props["checkbox"] = True

        if parent_type in {"navbar", "sidebar"} and t in {"heading", "paragraph"}:
            node.type = "link"
        if parent_type in {"navbar", "sidebar"} and t == "image":
            node.type = "logo"
        if parent_type == "footer" and t in {"heading", "paragraph"} and len((item.text or "").split()) <= 3:
            node.type = "link"

        self.geometry(node, item, parent_box)
        return node

    @staticmethod
    def geometry(node: LayoutNode, item: Item, parent_box: tuple[float, float]) -> None:
        px_w, px_x = parent_box
        ratio = item.w / max(px_w, 1)
        if ratio < 0.92 and node.type not in {"link", "logo"}:
            node.props["wp"] = round(ratio * 100, 1)
        offset = (item.cx - px_x) / max(px_w, 1)
        node.props["align"] = "left" if offset < 0.38 else "right" if offset > 0.62 else "center"
        node.props["flex"] = round(item.w, 1)

    def group(self, part: list[Item], depth: int, parent_box: tuple[float, float],
              parent_type: str) -> LayoutNode:
        x0 = min(i.x for i in part)
        y0 = min(i.y for i in part)
        x1 = max(i.x + i.w for i in part)
        y1 = max(i.y + i.h for i in part)
        first = min(part, key=lambda i: (i.y, i.x))
        gid = f"grp:{first.shape.id}"
        pseudo = Item(shape=Shape(id=gid, kind="group", x=x0, y=y0, w=x1 - x0, h=y1 - y0))
        node = LayoutNode(id=gid, type="group")
        self.arrange(node, part, depth, (pseudo.w, pseudo.x), parent_type)
        self.geometry(node, pseudo, parent_box)
        return node

    def fill(self, node: LayoutNode, kids: list[Item], depth: int,
             box: tuple[float, float], node_type: str) -> None:
        if not kids:
            return
        if node_type in {"navbar", "sidebar"}:
            node.layout = "row" if node_type == "navbar" else "column"
            for k in sorted(kids, key=lambda i: (i.x, i.y) if node_type == "navbar" else (i.y, i.x)):
                node.children.append(self.node(k, depth, box, kids, node_type))
            first = node.children[0] if node.children else None
            if first and first.type == "link" and len(node.children) >= 2:
                first.type = "logo"
            return

        self.arrange(node, kids, depth, box, node_type)

    def arrange(self, node: LayoutNode, kids: list[Item], depth: int,
                box: tuple[float, float], parent_type: str) -> None:
        rows = _split(kids, "y")
        if len(rows) > 1:
            layout, parts = "column", rows
        else:
            cols = _split(kids, "x")
            if len(cols) > 1:
                layout, parts = "row", cols
            else:
                layout, parts = "column", [[k] for k in sorted(kids, key=lambda i: (i.y, i.x))]

        if layout == "row" and (node.type == "page" or node.children):
            node.layout = "column"
            node.children.append(self.group(kids, depth, box, parent_type))
            return

        node.layout = layout
        for part in parts:
            if len(part) == 1:
                node.children.append(self.node(part[0], depth, box, kids, parent_type))
            else:
                node.children.append(self.group(part, depth, box, parent_type))


def shapes_to_layout(shapes: list[Shape]) -> LayoutNode:
    page = LayoutNode(id="page", type="page", layout="column")
    items = _make_items(shapes)
    if not items:
        return page

    _assign_parents(items)
    if settings.sketch_model:
        sketch_model.label_boxes(items)
    _classify(items)

    top = [i for i in items if i.parent is None and not i.consumed and i.node_type != "mark"]
    builder = _Builder(items)

    content_area = (builder.max_x - builder.min_x) * (builder.max_y - builder.min_y)
    if (len(top) == 1 and top[0].node_type == "container" and top[0].area >= 0.6 * content_area
            and any(not c.consumed and c.node_type != "mark" for c in top[0].children)):
        wrapper = top[0]
        top = [c for c in wrapper.children if not c.consumed and c.node_type != "mark"]
        for c in top:
            c.parent = None
        if wrapper.text:
            page.children.append(LayoutNode(id=f"{wrapper.shape.id}:label", type="heading",
                                             text=wrapper.text, props={"level": 1}))
        box = (wrapper.w, wrapper.x)
    else:
        box = (builder.max_x - builder.min_x, builder.min_x)

    builder.fill(page, top, 0, box, "page")
    _hoist_sidebars(page)
    return page


def _hoist_sidebars(page: LayoutNode) -> None:
    sidebars: list[LayoutNode] = []
    rest: list[LayoutNode] = []
    for child in page.children:
        if child.type == "sidebar":
            sidebars.append(child)
        elif child.type == "group" and child.layout == "row" and any(k.type == "sidebar" for k in child.children):
            for k in child.children:
                if k.type == "sidebar":
                    sidebars.append(k)
                elif k.type == "group" and k.layout != "row":
                    rest.extend(k.children)
                else:
                    rest.append(k)
        else:
            rest.append(child)
    if sidebars:
        for node in rest:
            node.props.pop("wp", None)
        page.children = sidebars + rest
