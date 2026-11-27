from __future__ import annotations

import random

from app.ml.sketch_features import bounds, box_features, is_box
from app.pipeline.shapes_to_layout import _assign_parents, _make_items
from ml.synthetic import sketch

TRAINING_LABEL = {"form": "section"}


def rows(seed: int, pages: int) -> tuple[list[list[float]], list[str]]:
    rng = random.Random(seed)
    features: list[list[float]] = []
    labels: list[str] = []
    for _ in range(pages):
        drawn = sketch(rng)
        items = _make_items(drawn.shapes)
        _assign_parents(items)
        frame = bounds(items)
        for item in items:
            label = drawn.labels.get(item.shape.id)
            if label and is_box(item):
                depth_label = "card" if label == "form" and item.parent is not None else label
                features.append(box_features(item, items, frame))
                labels.append(TRAINING_LABEL.get(depth_label, depth_label))
    return features, labels
