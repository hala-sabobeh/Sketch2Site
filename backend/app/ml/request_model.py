from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.ml.text_model import TextClassifier

MODEL_PATH = Path(__file__).with_name("requests.json")
THRESHOLD = 0.7
MAX_CHARS = 600
LINK_RE = re.compile(r"https?://|www\.", re.IGNORECASE)


@lru_cache(maxsize=1)
def load_model() -> TextClassifier | None:
    if not MODEL_PATH.is_file():
        return None
    model = TextClassifier.load(MODEL_PATH)
    return model if model.labels == ["change", "question"] else None


def question_chance(message: str) -> float | None:
    model = load_model()
    return None if model is None else model.probability(message)


def is_question(message: str, attached: list[str] | tuple[str, ...] = (), threshold: float = THRESHOLD) -> bool:
    text = message.strip()
    if not text or attached or len(text) > MAX_CHARS or LINK_RE.search(text):
        return False
    chance = question_chance(text)
    return chance is not None and chance >= threshold
