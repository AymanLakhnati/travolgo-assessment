import pytest

from travolgo.schema import SLOTS
from travolgo.score import evaluate, score_turn


def turn(key, gold):
    return {"key": key, "history": [], "gold": gold}


def test_any_gold_alternative_matches():
    gold = {"hotel-name": ["el shaddia guesthouse", "el shaddai"]}
    assert score_turn({"hotel-name": "el shaddai"}, gold)["hotel-name"]
    assert score_turn({"hotel-name": "el shaddia guesthouse"}, gold)["hotel-name"]
    assert not score_turn({"hotel-name": "avalon"}, gold)["hotel-name"]


def test_absent_is_not_dontcare():
    assert not score_turn({}, {"hotel-area": ["dontcare"]})["hotel-area"]
    assert not score_turn({"hotel-area": "dontcare"}, {})["hotel-area"]
    assert score_turn({"hotel-area": "dontcare"}, {"hotel-area": ["dontcare"]})["hotel-area"]
    assert score_turn({}, {})["hotel-area"]


@pytest.mark.parametrize(
    "slot, predicted, gold",
    [
        ("hotel-area", "Center", "centre"),
        ("hotel-type", "guest house", "guesthouse"),
        ("hotel-parking", "free", "yes"),
        ("hotel-bookpeople", "four people", "4"),
        ("hotel-stars", "4 stars", "4"),
        ("hotel-name", "The A & B Guest House", "a and b guesthouse"),
        ("hotel-area", "none", None),
    ],
)
def test_normalisation_equivalences(slot, predicted, gold):
    gold_state = {} if gold is None else {slot: [gold]}
    assert score_turn({slot: predicted}, gold_state)[slot]


def test_parse_failure_is_wrong_everywhere():
    result = score_turn(None, {})
    assert set(result) == set(SLOTS)
    assert not any(result.values())


def test_evaluate_counts():
    turns = [
        turn("a#0", {"hotel-area": ["north"], "hotel-stars": ["4"]}),
        turn("a#2", {"hotel-area": ["north"]}),
        turn("a#4", {"hotel-area": ["north"]}),
        turn("a#6", {}),
    ]
    preds = {
        "a#0": {"hotel-area": "north", "hotel-stars": "4"},
        "a#2": {"hotel-area": "south", "hotel-type": "hotel"},
        "a#4": {},
        "a#6": None,
    }
    report = evaluate(turns, preds)
    assert report["n_turns"] == 4
    assert report["jga_correct"] == 1
    assert report["jga"] == 0.25
    assert report["parse_failures"] == 1
    # turn 0: 10 right, turn 2: 8, turn 4: 9, parse failure: 0
    assert report["mean_slot_accuracy"] == pytest.approx(27 / 40)
    area = report["per_slot"]["hotel-area"]
    assert area["support"] == 3
    assert area["active_accuracy"] == pytest.approx(1 / 3)
    assert area["accuracy"] == 0.25
    assert (area["wrong_value"], area["missed"], area["false_fill"]) == (1, 1, 0)
    assert report["per_slot"]["hotel-type"]["false_fill"] == 1
    assert report["per_slot"]["hotel-type"]["active_accuracy"] is None


def test_parse_failure_is_not_counted_as_miss_or_fill():
    report = evaluate([turn("a#0", {"hotel-area": ["north"]})], {"a#0": None})
    for counts in report["per_slot"].values():
        assert (counts["false_fill"], counts["missed"], counts["wrong_value"]) == (0, 0, 0)
    assert report["per_slot"]["hotel-area"]["active_accuracy"] == 0


@pytest.mark.parametrize(
    "preds, message",
    [({"a#0": {}}, "1 missing"), ({"a#0": {}, "a#2": {}, "b#0": {}}, "1 extra")],
)
def test_incomplete_predictions_raise(preds, message):
    with pytest.raises(ValueError, match=message):
        evaluate([turn("a#0", {}), turn("a#2", {})], preds)


def test_duplicate_turn_keys_raise():
    with pytest.raises(ValueError, match="duplicate"):
        evaluate([turn("a#0", {}), turn("a#0", {})], {"a#0": {}})
