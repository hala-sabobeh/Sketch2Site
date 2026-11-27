"""Train the question-or-change model and export it for app/ml/requests.json.

Run from backend/:  python -m ml.train_request_model
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import make_pipeline

from app.ml.text_model import TextClassifier
from ml.request_examples import CHANGES, QUESTIONS

OUT = Path(__file__).resolve().parent.parent / "app" / "ml" / "requests.json"
NGRAMS = (2, 4)


def build() -> tuple:
    texts = QUESTIONS + CHANGES
    labels = ["question"] * len(QUESTIONS) + ["change"] * len(CHANGES)
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=NGRAMS, sublinear_tf=True, min_df=2)
    model = LogisticRegression(C=4.0, max_iter=2000, class_weight="balanced")
    return make_pipeline(vectorizer, model), texts, labels


def export(pipeline) -> dict:
    vectorizer, model = pipeline.steps[0][1], pipeline.steps[1][1]
    return {
        "labels": [str(c) for c in model.classes_],
        "ngram_range": list(NGRAMS),
        "vocabulary": {gram: int(i) for gram, i in vectorizer.vocabulary_.items()},
        "idf": [round(float(v), 6) for v in vectorizer.idf_],
        "weights": [round(float(v), 6) for v in model.coef_[0]],
        "bias": round(float(model.intercept_[0]), 6),
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    pipeline, texts, labels = build()
    order = list(range(len(texts)))
    random.Random(0).shuffle(order)
    texts, labels = [texts[i] for i in order], [labels[i] for i in order]
    folds = cross_val_score(pipeline, texts, labels, cv=5)
    print(f"{labels.count('question')} questions, {labels.count('change')} changes")
    print(f"5-fold accuracy on the examples: {folds.mean():.1%} (each fold {', '.join(f'{f:.0%}' for f in folds)})")
    pipeline.fit(texts, labels)
    data = export(pipeline)
    exported = TextClassifier(data)
    gap = max(abs(exported.probability(t) - pipeline.predict_proba([t])[0][1]) for t in texts)
    print(f"plain Python matches scikit-learn to within {gap:.1e}")
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"saved {OUT.name} ({OUT.stat().st_size // 1024} KB, {len(data['vocabulary'])} character pieces)")


if __name__ == "__main__":
    main()
