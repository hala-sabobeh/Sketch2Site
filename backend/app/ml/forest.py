from __future__ import annotations

import json
from pathlib import Path


class Forest:
    """A random forest exported from scikit-learn, evaluated with plain Python."""

    def __init__(self, data: dict):
        self.classes: list[str] = data["classes"]
        self.features: list[str] = data["features"]
        self.trees: list[dict] = data["trees"]

    @classmethod
    def load(cls, path: Path) -> Forest:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def predict_proba(self, row: list[float]) -> list[float]:
        totals = [0.0] * len(self.classes)
        for tree in self.trees:
            left, right = tree["left"], tree["right"]
            feature, threshold = tree["feature"], tree["threshold"]
            node = 0
            while left[node] != -1:
                node = left[node] if row[feature[node]] <= threshold[node] else right[node]
            for index, share in enumerate(tree["value"][node]):
                totals[index] += share
        count = len(self.trees) or 1
        return [total / count for total in totals]

    def predict(self, row: list[float]) -> tuple[str, float]:
        probabilities = self.predict_proba(row)
        best = max(range(len(probabilities)), key=probabilities.__getitem__)
        return self.classes[best], probabilities[best]
