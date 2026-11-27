from __future__ import annotations

import math
from typing import Any

BOX_KINDS = {"geo", "frame", "draw"}

FEATURES = [
    "rel_x", "rel_right", "rel_top", "rel_bottom",
    "rel_w", "rel_h", "log_aspect", "rel_area",
    "depth", "parent_rel_w", "parent_rel_h",
    "child_boxes", "child_texts", "child_marks", "big_text_child",
    "has_label", "label_words", "inner_words",
    "is_topmost", "is_bottommost", "touches_left", "touches_right",
    "same_row_siblings", "sibling_boxes", "top_rank", "hand_drawn",
]


def is_box(item: Any) -> bool:
    return item.role == "container" and item.shape.kind in BOX_KINDS


def bounds(items: list[Any]) -> tuple[float, float, float, float]:
    min_x = min(i.x for i in items)
    min_y = min(i.y for i in items)
    width = max(max(i.x + i.w for i in items) - min_x, 1.0)
    height = max(max(i.y + i.h for i in items) - min_y, 1.0)
    return min_x, min_y, width, height


def _depth(item: Any) -> int:
    depth, parent = 0, item.parent
    while parent is not None:
        depth, parent = depth + 1, parent.parent
    return depth


def _words(text: str) -> int:
    return len(text.split())


def box_features(item: Any, items: list[Any], frame: tuple[float, float, float, float]) -> list[float]:
    min_x, min_y, width, height = frame
    parent = item.parent
    children = item.children
    texts = [c for c in children if c.role == "text"]
    boxes = [c for c in children if c.role == "container"]
    marks = [c for c in children if c.role == "mark"]
    siblings = [i for i in items if i is not item and i.parent is parent and i.role == "container"]
    level = [i for i in items if i.parent is parent and i.role == "container"]
    same_row = [s for s in siblings
                if min(s.y + s.h, item.y + item.h) - max(s.y, item.y) > 0.5 * min(s.h, item.h)]
    tops = sorted({round(i.y, 1) for i in level})
    rank = tops.index(round(item.y, 1)) / max(len(tops) - 1, 1) if round(item.y, 1) in tops else 0.0
    top_y = min(i.y for i in level)
    bottom_y = max(i.y + i.h for i in level)
    label = item.shape.text.strip()
    inner = " ".join(t.shape.text.strip() for t in texts)
    return [
        (item.x - min_x) / width,
        (min_x + width - item.x - item.w) / width,
        (item.y - min_y) / height,
        (min_y + height - item.y - item.h) / height,
        item.w / width,
        item.h / width,
        math.log(item.w / item.h),
        item.area / (width * height),
        float(min(_depth(item), 3)),
        item.w / parent.w if parent else 1.0,
        item.h / parent.h if parent else 1.0,
        float(len(boxes)),
        float(len(texts)),
        float(len(marks)),
        1.0 if any(t.shape.size in {"l", "xl"} for t in texts) else 0.0,
        1.0 if label else 0.0,
        float(min(_words(label), 12)),
        float(min(_words(inner), 30)),
        1.0 if item.y <= top_y + 0.02 * height else 0.0,
        1.0 if item.y + item.h >= bottom_y - 0.02 * height else 0.0,
        1.0 if item.x <= min_x + 0.04 * width else 0.0,
        1.0 if item.x + item.w >= min_x + 0.96 * width else 0.0,
        float(len(same_row)),
        float(len(siblings)),
        rank,
        1.0 if item.shape.kind == "draw" else 0.0,
    ]
