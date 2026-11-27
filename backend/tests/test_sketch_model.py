from app.config import settings
from app.ml.forest import Forest
from app.ml.sketch_features import FEATURES
from app.ml.sketch_model import load_forest
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.schemas import Shape


def rect(id, x, y, w, h, text=""):
    return Shape(id=id, kind="geo", geo="rectangle", x=x, y=y, w=w, h=h, text=text)


def text(id, x, y, w, h, t, size="m"):
    return Shape(id=id, kind="text", x=x, y=y, w=w, h=h, text=t, size=size)


def test_a_tiny_forest_is_read_like_scikit_learn_does():
    forest = Forest({"classes": ["button", "section"], "features": ["height"], "trees": [
        {"left": [1, -1, -1], "right": [2, -1, -1], "feature": [0, -1, -1], "threshold": [0.1, -2, -2],
         "value": [[0.5, 0.5], [0.9, 0.1], [0.2, 0.8]]},
        {"left": [-1], "right": [-1], "feature": [-1], "threshold": [-2], "value": [[0.5, 0.5]]},
    ]})
    assert forest.predict([0.05]) == ("button", 0.7)
    assert forest.predict([0.5]) == ("section", 0.65)


def test_the_shipped_model_matches_the_feature_list():
    forest = load_forest()
    assert forest is not None and forest.features == FEATURES
    assert set(forest.classes) == {"navbar", "footer", "sidebar", "section", "card", "button", "input", "image"}


def big_page(scale):
    s = lambda v: v * scale
    return [
        rect("nav", 0, 0, s(1000), s(70)),
        text("logo", s(20), s(20), s(120), s(30), "Bakery"),
        text("l1", s(800), s(20), s(70), s(30), "Menu"),
        rect("hero", 0, s(110), s(1000), s(330)),
        text("h1", s(40), s(150), s(450), s(50), "Fresh bread every morning", size="xl"),
        rect("cta", s(40), s(340), s(170), s(50), text="Order now"),
        rect("photo", s(600), s(150), s(360), s(250)),
        rect("form", 0, s(480), s(1000), s(300)),
        text("f1", s(30), s(500), s(300), s(40), "Contact us", size="l"),
        rect("name", s(30), s(560), s(420), s(42)),
        rect("phone", s(30), s(620), s(420), s(42)),
        rect("send", s(30), s(700), s(160), s(50), text="Send"),
        rect("foot", 0, s(820), s(1000), s(80)),
        text("c", s(30), s(845), s(200), s(30), "© 2026"),
    ]


def found(shapes):
    return {node.id: node.type for node in shapes_to_layout(shapes).walk()}


def test_a_drawing_made_large_is_still_understood():
    types = found(big_page(2.5))
    assert types["nav"] == "navbar" and types["foot"] == "footer"
    assert types["cta"] == "button" and types["send"] == "button"
    assert types["name"] == "input" and types["phone"] == "input" and types["form"] == "form"
    assert types["photo"] == "image"


def test_the_rules_alone_miss_the_large_drawing(monkeypatch):
    monkeypatch.setattr(settings, "sketch_model", False)
    types = found(big_page(2.5))
    assert types["cta"] != "button" or types["name"] != "input" or types["photo"] != "image"


def test_at_the_usual_size_the_model_keeps_the_rules_and_also_reads_the_empty_photo_box(monkeypatch):
    with_model = found(big_page(1.0))
    monkeypatch.setattr(settings, "sketch_model", False)
    rules = found(big_page(1.0))
    assert rules["photo"] == "card" and with_model["photo"] == "image"
    assert {k: v for k, v in rules.items() if k != "photo"} == {k: v for k, v in with_model.items() if k != "photo"}
