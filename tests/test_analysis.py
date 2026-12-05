import pytest

from travolgo.analysis import gold_absent_fill, repeat_variation

TURNS = [
    {"key": "a#0", "history": [], "gold": {"hotel-area": ["north"]}},
    {"key": "a#2", "history": [], "gold": {}},
    {"key": "a#4", "history": [], "gold": {}},
]


def run(first, second, third):
    return {"a#0": first, "a#2": second, "a#4": third}


def test_identical_runs_do_not_vary():
    one = run({"hotel-area": "north"}, {}, None)
    report = repeat_variation([one, dict(one)], TURNS)
    assert report["turns_with_any_change"] == 0
    assert report["pairwise_disagreement"] == 0
    assert report["per_run_parse_failures"] == [1, 1]


def test_surface_forms_are_not_a_change():
    runs = [run({"hotel-area": "north"}, {}, {}), run({"hotel-area": "North"}, {}, {})]
    assert repeat_variation(runs, TURNS)["turns_with_any_change"] == 0


def test_variation_with_failures():
    runs = [
        run({"hotel-area": "north"}, {}, None),
        run({"hotel-area": "south"}, {}, None),
        run({"hotel-area": "north"}, None, None),
    ]
    report = repeat_variation(runs, TURNS)
    assert report["n_runs"] == 3
    assert report["n_turns"] == 3
    assert report["turns_with_any_change"] == 2
    assert report["any_change_fraction"] == pytest.approx(2 / 3)
    # turn 0 and turn 2 each differ in 2 of 3 pairs; the all-failed turn in none
    assert report["pairwise_disagreement"] == pytest.approx(4 / 9)
    assert report["per_slot_any_change"]["hotel-area"] == 2
    # success against failure changes every slot of that turn
    assert report["per_slot_any_change"]["hotel-stars"] == 1
    assert report["per_run_jga"] == pytest.approx([2 / 3, 1 / 3, 1 / 3])
    assert report["per_run_parse_failures"] == [1, 1, 2]


def test_variation_requires_same_keys_and_two_runs():
    full = run({}, {}, {})
    with pytest.raises(ValueError):
        repeat_variation([full, {"a#0": {}}], TURNS)
    with pytest.raises(ValueError):
        repeat_variation([full], TURNS)


def test_fill_proxy_denominators():
    preds = run(
        {"hotel-area": "south", "hotel-stars": "4"},  # wrong area is not a fill
        {"hotel-parking": "yes", "hotel-internet": "none"},  # "none" is absent
        None,
    )
    report = gold_absent_fill(TURNS, preds)
    assert report["fills"] == 2
    assert report["absent_opportunities"] == 9 + 10
    assert report["predicted_slots"] == 3
    assert report["rate_per_absent_opportunity"] == pytest.approx(2 / 19)
    assert report["share_of_predicted_slots"] == pytest.approx(2 / 3)
    assert report["turns_with_fill"] == 2
    assert report["turns_scored"] == 2
    assert report["parse_failures_excluded"] == 1
    assert report["per_slot"]["hotel-area"] == {"fills": 0, "absent_opportunities": 1, "rate": 0}
    assert report["examples"] == [
        {"key": "a#0", "slot": "hotel-stars", "value": "4"},
        {"key": "a#2", "slot": "hotel-parking", "value": "yes"},
    ]


def test_fill_proxy_with_nothing_to_score():
    report = gold_absent_fill(TURNS, run(None, None, None))
    assert report["rate_per_absent_opportunity"] is None
    assert report["share_of_predicted_slots"] is None
    with pytest.raises(ValueError):
        gold_absent_fill(TURNS, {})
