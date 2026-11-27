"""Train the sketch box classifier and export it for app/ml/sketch_boxes.json.

Run from backend/:  python -m ml.train_sketch_model
Needs the packages in requirements-ml.txt. The app itself only reads the JSON.
"""
from __future__ import annotations

import json
import sys
from collections import Counter

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report

from app.ml.sketch_features import FEATURES
from app.ml.sketch_model import MODEL_PATH
from ml.dataset import rows

TRAIN_SEED, TRAIN_PAGES = 1, 3000
CHECK_SEED, CHECK_PAGES = 2, 600


def export(model: RandomForestClassifier) -> dict:
    trees = []
    for estimator in model.estimators_:
        tree = estimator.tree_
        values = []
        for counts in tree.value[:, 0, :]:
            total = counts.sum() or 1.0
            values.append([round(float(v / total), 4) for v in counts])
        trees.append({
            "left": tree.children_left.tolist(),
            "right": tree.children_right.tolist(),
            "feature": [int(f) if f >= 0 else -1 for f in tree.feature],
            "threshold": [round(float(t), 5) for t in tree.threshold],
            "value": values,
        })
    return {"classes": [str(c) for c in model.classes_], "features": FEATURES, "trees": trees}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    x_train, y_train = rows(TRAIN_SEED, TRAIN_PAGES)
    x_check, y_check = rows(CHECK_SEED, CHECK_PAGES)
    print(f"training boxes: {len(y_train)} {dict(Counter(y_train))}")
    model = RandomForestClassifier(n_estimators=40, max_depth=10, min_samples_leaf=4,
                                   class_weight="balanced", random_state=0, n_jobs=-1)
    model.fit(x_train, y_train)
    print(classification_report(y_check, model.predict(x_check), digits=3))
    ranked = sorted(zip(model.feature_importances_, FEATURES), reverse=True)[:8]
    print("most useful features:", ", ".join(f"{name} {weight:.2f}" for weight, name in ranked))
    MODEL_PATH.write_text(json.dumps(export(model), separators=(",", ":")), encoding="utf-8")
    print(f"saved {MODEL_PATH.name} ({MODEL_PATH.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
