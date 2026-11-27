from __future__ import annotations

import json
import math
import re
from pathlib import Path

SPACES = re.compile(r"\s\s+")


def char_ngrams(text: str, low: int, high: int) -> list[str]:
    """The same character pieces scikit-learn's char_wb analyzer makes, word by word."""
    grams: list[str] = []
    for word in SPACES.sub(" ", text.lower()).split():
        word = f" {word} "
        for n in range(low, high + 1):
            offset = 0
            grams.append(word[offset:offset + n])
            while offset + n < len(word):
                offset += 1
                grams.append(word[offset:offset + n])
            if offset == 0:
                break
    return grams


class TextClassifier:
    """A TF-IDF and logistic regression model exported from scikit-learn."""

    def __init__(self, data: dict):
        self.labels: list[str] = data["labels"]
        self.low, self.high = data["ngram_range"]
        self.vocabulary: dict[str, int] = data["vocabulary"]
        self.idf: list[float] = data["idf"]
        self.weights: list[float] = data["weights"]
        self.bias: float = data["bias"]

    @classmethod
    def load(cls, path: Path) -> TextClassifier:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def probability(self, text: str) -> float:
        """Chance that the text belongs to the second label."""
        counts: dict[int, int] = {}
        for gram in char_ngrams(text, self.low, self.high):
            index = self.vocabulary.get(gram)
            if index is not None:
                counts[index] = counts.get(index, 0) + 1
        values = {i: (1 + math.log(c)) * self.idf[i] for i, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in values.values())) or 1.0
        score = self.bias + sum(v / norm * self.weights[i] for i, v in values.items())
        return 1 / (1 + math.exp(-score))
