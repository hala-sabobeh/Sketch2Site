from __future__ import annotations

import itertools
import logging
from functools import lru_cache
from pathlib import Path
from typing import Callable

log = logging.getLogger("sketch2site.photos")

IMAGE_MODEL = "Qdrant/clip-ViT-B-32-vision"
TEXT_MODEL = "Qdrant/clip-ViT-B-32-text"
MIN_GAIN = 0.03
MAX_PHOTOS = 8
MAX_CARDS = 40

Scorer = Callable[[list[Path], list[str]], list[list[float]]]


@lru_cache(maxsize=1)
def _models():
    try:
        from fastembed import ImageEmbedding, TextEmbedding
    except ImportError:
        log.info("photo matching is off: fastembed is not installed")
        return None
    return ImageEmbedding(IMAGE_MODEL), TextEmbedding(TEXT_MODEL)


def available() -> bool:
    return _models() is not None


def clip_scores(photos: list[Path], texts: list[str]) -> list[list[float]]:
    import numpy as np

    image_model, text_model = _models()
    images = np.array(list(image_model.embed([str(p) for p in photos])))
    words = np.array(list(text_model.embed([f"a photo of {t}" for t in texts])))
    images /= np.linalg.norm(images, axis=1, keepdims=True)
    words /= np.linalg.norm(words, axis=1, keepdims=True)
    return (images @ words.T).tolist()


def better_order(scores: list[list[float]]) -> list[int] | None:
    """Return a new photo for each slot when it fits clearly better, or None to keep the current one.

    scores[i][j] is how well photo i fits the text of slot j; photo i sits in slot i now.
    """
    count = len(scores)
    if count < 2 or count > MAX_PHOTOS:
        return None
    current = sum(scores[i][i] for i in range(count))
    best, best_total = None, current
    for order in itertools.permutations(range(count)):
        total = sum(scores[photo][slot] for slot, photo in enumerate(order))
        if total > best_total:
            best, best_total = list(order), total
    if best is None or best_total - current < MIN_GAIN:
        return None
    return best


def rematch(photos: list[Path], texts: list[str], scorer: Scorer | None = None) -> list[int] | None:
    if len(photos) != len(texts) or len(photos) < 2:
        return None
    if scorer is None:
        if not available():
            return None
        scorer = clip_scores
    return better_order(scorer(photos, texts))


def assign(photos: list[Path], texts: list[str], scorer: Scorer | None = None) -> list[tuple[int, int]] | None:
    """Give each photo its own text, best fits first. Returns (photo, text) pairs."""
    if not photos or not texts or len(photos) > MAX_PHOTOS or len(texts) > MAX_CARDS:
        return None
    if scorer is None:
        if not available():
            return None
        scorer = clip_scores
    scores = scorer(photos, texts)
    pairs = sorted(((scores[p][t], p, t) for p in range(len(photos)) for t in range(len(texts))), reverse=True)
    used_photos: set[int] = set()
    used_texts: set[int] = set()
    chosen: list[tuple[int, int]] = []
    for _, photo, text in pairs:
        if photo in used_photos or text in used_texts:
            continue
        chosen.append((photo, text))
        used_photos.add(photo)
        used_texts.add(text)
    return sorted(chosen)
