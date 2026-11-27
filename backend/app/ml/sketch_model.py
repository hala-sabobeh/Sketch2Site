from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from app.ml.forest import Forest
from app.ml.sketch_features import FEATURES, bounds, box_features, is_box

MODEL_PATH = Path(__file__).with_name("sketch_boxes.json")
CONFIDENCE = 0.6


@lru_cache(maxsize=1)
def load_forest() -> Forest | None:
    if not MODEL_PATH.is_file():
        return None
    forest = Forest.load(MODEL_PATH)
    return forest if forest.features == FEATURES else None


def label_boxes(items: list[Any]) -> None:
    forest = load_forest()
    if forest is None or not items:
        return
    frame = bounds(items)
    for item in items:
        if is_box(item):
            item.predicted = forest.predict(box_features(item, items, frame))


def confident(item: Any) -> str | None:
    if item.predicted is None:
        return None
    label, probability = item.predicted
    return label if probability >= CONFIDENCE else None
