from app.ml import request_model
from app.ml.text_model import TextClassifier, char_ngrams
from app.pipeline import edit


def test_character_pieces_match_scikit_learn():
    assert char_ngrams("Hi  there", 2, 4) == [" h", "hi", "i ", " hi", "hi ", " hi ",
                                             " t", "th", "he", "er", "re", "e ", " th", "the", "her", "ere",
                                             "re ", " the", "ther", "here", "ere "]


def test_a_tiny_model_gives_the_expected_chance():
    model = TextClassifier({"labels": ["change", "question"], "ngram_range": [2, 2],
                            "vocabulary": {" h": 0, "hi": 1}, "idf": [1.0, 1.0], "weights": [0.0, 2.0], "bias": 0.0})
    assert round(model.probability("hi"), 4) == round(1 / (1 + 2.718281828459045 ** (-2 / 2 ** 0.5)), 4)


def test_the_shipped_model_loads():
    assert request_model.load_model() is not None


def test_dialect_and_arabizi_questions_take_the_short_route():
    for message in ("وين بلاقي الرسايل اللي بعتوها الزباين", "kif b5alli el site yetla3 3a google?",
                    "shu a7san font lal 3anaween"):
        assert edit.is_plain_question(message), message


def test_change_requests_never_take_the_short_route():
    for message in ("shu 7lw tghayer el lon?", "deef 2esem lal 3orood", "bdi el buttons wardi",
                    "خلي الخلفية بيضا", "Make the title bigger", "can you add a map?"):
        assert not edit.is_plain_question(message), message
    assert not edit.is_plain_question("shu a7san font?", ["/api/public/images/p/a.png"])
