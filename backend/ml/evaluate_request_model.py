"""Compare the keyword rules with the trained model on the chat eval cases, which it never saw.

Run from backend/:  python -m ml.evaluate_request_model
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from app.ml import request_model
from app.pipeline import edit

CASES = Path(__file__).resolve().parent.parent / "evals" / "chat_cases.json"

DIALECT = [
    ("شو بتقترح احط بالصفحة الرئيسية؟", "question"), ("كيف بخلي الموقع يطلع بجوجل؟", "question"),
    ("وين بلاقي الرسايل اللي بعتوها الزباين", "question"), ("شو احسن خط للعناوين", "question"),
    ("بتنفع الالوان هاي لمحل ورد؟", "question"), ("قديش بتكلف الاستضافة؟", "question"),
    ("ليش الصور مش طالعة؟", "question"), ("شو بكتب بقسم عنا", "question"),
    ("اكتبلي وصف لكيكة الشوكولاتة", "question"), ("شو الفرق بين الثيمات؟", "question"),
    ("shu bt2tre7 a7ot bel home?", "question"), ("kif b5alli el site yetla3 3a google?", "question"),
    ("wein bla2i el rasayel?", "question"), ("shu a7san font lal 3anaween", "question"),
    ("leh el sowar mesh tal3a?", "question"), ("ektebli wasf la cake el shokolata", "question"),
    ("ضيف قسم للعروض", "change"), ("خلي الخلفية بيضا", "change"), ("كبرلي الصور شوي", "change"),
    ("شيل الخريطة من الصفحة", "change"), ("بدي الازرار وردي", "change"), ("حطلي الاسعار بالشيكل", "change"),
    ("اعملي صفحة للمنيو", "change"), ("غيرلي اسم المحل لمخبز الشمس", "change"),
    ("bdi el 5alfie beda", "change"), ("deef 2esem lal 3orood", "change"), ("kabberli el sowar", "change"),
    ("sheel el map", "change"), ("bdi el buttons wardi", "change"), ("3mali safha lal menu", "change"),
]


def dialect_report(name: str, decide) -> None:
    questions = [m for m, k in DIALECT if k == "question"]
    changes = [m for m, k in DIALECT if k == "change"]
    caught = sum(decide(m, []) for m in questions)
    wrong = sum(decide(m, []) for m in changes)
    print(f"{name:<22} questions sent short {caught}/{len(questions)}   "
          f"changes sent short by mistake {wrong}/{len(changes)}")


def cases() -> list[tuple[str, str, list[str]]]:
    found = []
    for line in CASES.read_text(encoding="utf-8").splitlines():
        line = line.strip().rstrip(",")
        if not line.startswith("{"):
            continue
        case = json.loads(line)
        if case.get("expect") in {"answer", "edit"}:
            kind = "question" if case["expect"] == "answer" else "change"
            found.append((case["message"], kind, case.get("images") or []))
    return found


def report(name: str, decide) -> None:
    rows = cases()
    questions = [(m, i) for m, k, i in rows if k == "question"]
    changes = [(m, i) for m, k, i in rows if k == "change"]
    caught = sum(decide(m, i) for m, i in questions)
    wrong = [m for m, i in changes if decide(m, i)]
    print(f"{name:<22} questions sent short {caught}/{len(questions)}   "
          f"changes sent short by mistake {len(wrong)}/{len(changes)}")
    for message in wrong:
        print(f"{'':<24}mistake: {message[:70]}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    deciders = {"keyword rules": lambda m, i: edit.keyword_question(m, i)}
    for threshold in (0.6, 0.7, 0.8):
        deciders[f"model at {threshold:.0%}"] = lambda m, i, t=threshold: request_model.is_question(m, i, t)
        deciders[f"rules or model {threshold:.0%}"] = (
            lambda m, i, t=threshold: edit.keyword_question(m, i)
            or (not edit.asks_for_change(m) and request_model.is_question(m, i, t)))
    print("Chat eval cases (English and Modern Standard Arabic):")
    for name, decide in deciders.items():
        report(name, decide)
    print("\nDialect and Arabizi messages, not used in training:")
    for name, decide in deciders.items():
        dialect_report(name, decide)


if __name__ == "__main__":
    main()
