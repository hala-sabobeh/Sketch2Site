"""Compare the hand-written rules with the trained model on sketches neither has seen.

Run from backend/:  python -m ml.evaluate_sketch_model
Each drawn box is checked in the final page layout, so the score reflects what users get.
"""
from __future__ import annotations

import random
import sys
from collections import Counter, defaultdict

from app.config import settings
from app.pipeline.shapes_to_layout import shapes_to_layout
from ml.synthetic import sketch

EVAL_SEED, EVAL_PAGES = 7, 500
SIZE_BUCKETS = [("small drawings", 0.0, 0.7), ("usual size", 0.7, 1.5), ("large drawings", 1.5, 9.0)]


def score(pages: list, model_on: bool) -> tuple[Counter, Counter, dict]:
    settings.sketch_model = model_on
    right, total = Counter(), Counter()
    by_size: dict[str, Counter] = defaultdict(Counter)
    for drawn, scale in pages:
        found = {node.id: node.type for node in shapes_to_layout(drawn.shapes).walk()}
        bucket = next(name for name, low, high in SIZE_BUCKETS if low <= scale < high)
        for sid, label in drawn.labels.items():
            ok = found.get(sid) == label
            right[label] += ok
            total[label] += 1
            by_size[bucket]["right"] += ok
            by_size[bucket]["total"] += 1
    settings.sketch_model = True
    return right, total, by_size


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rng = random.Random(EVAL_SEED)
    pages = []
    for _ in range(EVAL_PAGES):
        state = rng.getstate()
        drawn = sketch(rng, hard=True)
        probe = random.Random()
        probe.setstate(state)
        pages.append((drawn, probe.uniform(0.3, 2.8)))
    rules = score(pages, model_on=False)
    model = score(pages, model_on=True)
    print(f"{'element':<16}{'boxes':>7}{'rules':>9}{'model':>9}")
    for label in sorted(rules[1]):
        n = rules[1][label]
        print(f"{label:<16}{n:>7}{rules[0][label] / n:>9.1%}{model[0][label] / n:>9.1%}")
    all_n = sum(rules[1].values())
    print(f"{'all boxes':<16}{all_n:>7}{sum(rules[0].values()) / all_n:>9.1%}{sum(model[0].values()) / all_n:>9.1%}")
    print()
    for name, _, _ in SIZE_BUCKETS:
        r, m = rules[2][name], model[2][name]
        if r["total"]:
            print(f"{name:<16}{r['total']:>7}{r['right'] / r['total']:>9.1%}{m['right'] / m['total']:>9.1%}")


if __name__ == "__main__":
    main()
