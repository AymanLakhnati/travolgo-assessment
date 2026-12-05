import pytest

from travolgo.grounding import evaluate_catcher, flag_fills, is_grounded


def talk(*texts):
    """Alternating history that always ends with a user turn."""
    first = 0 if len(texts) % 2 else 1
    speakers = ["USER", "SYSTEM"]
    return [{"speaker": speakers[(i + first) % 2], "text": t} for i, t in enumerate(texts)]


@pytest.mark.parametrize(
    "text, slot, value",
    [
        ("Somewhere in the center please.", "hotel-area", "centre"),
        ("Something inexpensive.", "hotel-pricerange", "cheap"),
        ("A guest house would be nice.", "hotel-type", "guesthouse"),
        ("It should have a four star rating.", "hotel-stars", "4"),
        ("I want a star rating of 2.", "hotel-stars", "2"),
        ("Book it for six people.", "hotel-bookpeople", "6"),
        ("It is just me.", "hotel-bookpeople", "1"),
        ("We will stay for three nights.", "hotel-bookstay", "3"),
        ("Just a night.", "hotel-bookstay", "1"),
        ("Starting Tuesday.", "hotel-bookday", "tuesday"),
        ("I need free parking.", "hotel-parking", "yes"),
        ("I don't need parking.", "hotel-parking", "no"),
        ("No, I need parking.", "hotel-parking", "yes"),
        ("Does it have wi-fi?", "hotel-internet", "yes"),
        ("I won't need wifi.", "hotel-internet", "no"),
        ("The price doesn't matter.", "hotel-pricerange", "dontcare"),
        ("Tell me about the Alexander B&B.", "hotel-name", "alexander bed and breakfast"),
    ],
)
def test_user_wording_grounds_value(text, slot, value):
    assert is_grounded(talk(text), slot, value)


@pytest.mark.parametrize(
    "text, slot, value",
    [
        ("I need a place to stay.", "hotel-area", "north"),
        ("I need a place to stay.", "hotel-area", "dontcare"),
        ("Something inexpensive.", "hotel-pricerange", "expensive"),
        ("A room for 4 people.", "hotel-stars", "4"),
        ("A 4 star place for 2 nights.", "hotel-stars", "2"),
        ("We will stay for 3 nights.", "hotel-bookpeople", "3"),
        ("I don't need parking.", "hotel-parking", "yes"),
        ("I need free parking.", "hotel-internet", "yes"),
        ("I need a guest house.", "hotel-name", "acorn guesthouse"),
        ("The price doesn't matter.", "hotel-area", "dontcare"),
    ],
)
def test_missing_support_is_not_grounded(text, slot, value):
    assert not is_grounded(talk(text), slot, value)


def test_dontcare_answer_to_a_question():
    history = talk("I need a hotel.", "Which area would you like?", "It doesn't matter.")
    assert is_grounded(history, "hotel-area", "dontcare")
    assert not is_grounded(history, "hotel-pricerange", "dontcare")


def test_short_answers_to_questions():
    assert is_grounded(talk("Book it.", "How many nights?", "3"), "hotel-bookstay", "3")
    assert is_grounded(talk("Hi.", "Do you need parking?", "Yes please."), "hotel-parking", "yes")


def test_system_suggestion_needs_the_user_to_take_it_up():
    offer = "How about Avalon, a cheap guesthouse in the north?"
    accepted = talk("I need a room.", offer, "Yes, book it.")
    rejected = talk("I need a room.", offer, "No, something else.")
    assert is_grounded(accepted, "hotel-area", "north")
    assert is_grounded(accepted, "hotel-name", "avalon")
    assert not is_grounded(rejected, "hotel-area", "north")
    assert not is_grounded(rejected, "hotel-name", "avalon")


def test_follow_up_question_takes_up_a_name_only():
    history = talk("I need a room.", "How about Avalon in the north?", "Do they have wifi?")
    assert is_grounded(history, "hotel-name", "avalon")
    assert not is_grounded(history, "hotel-area", "north")


def test_flag_fills():
    history = talk("I want a cheap hotel.")
    pred = {"hotel-pricerange": "cheap", "hotel-area": "north", "hotel-stars": "none"}
    assert flag_fills(history, pred) == ["hotel-area"]
    assert flag_fills(history, None) == []


def test_evaluate_catcher():
    turns = [
        {"key": "a#0", "history": talk("A cheap one in the north."), "gold": {"hotel-pricerange": ["cheap"]}},
        {"key": "a#2", "history": talk("Four stars."), "gold": {"hotel-stars": ["4"]}},
        {"key": "a#4", "history": talk("Hello."), "gold": {}},
    ]
    preds = {
        # north is a gold-absent fill that the wording supports: a miss for the catcher
        "a#0": {"hotel-pricerange": "cheap", "hotel-area": "north", "hotel-type": "guesthouse"},
        # a wrong value that is not a gold-absent fill
        "a#2": {"hotel-stars": "3"},
        "a#4": None,
    }
    report = evaluate_catcher(turns, preds)
    assert report["turns_scored"] == 2
    assert report["parse_failures_excluded"] == 1
    assert report["predicted_slots"] == 4
    assert report["flagged"] == 2
    fills = report["gold_absent_fill"]
    assert (fills["positives"], fills["tp"], fills["fp"], fills["fn"]) == (2, 1, 1, 1)
    assert fills["precision"] == 0.5 and fills["recall"] == 0.5
    wrong = report["incorrect_fill"]
    assert (wrong["positives"], wrong["tp"], wrong["fp"], wrong["fn"]) == (3, 2, 0, 1)
    assert wrong["precision"] == 1 and wrong["recall"] == pytest.approx(2 / 3)


def test_evaluate_catcher_without_flags_or_predictions():
    turns = [{"key": "a#0", "history": talk("Hello."), "gold": {}}]
    report = evaluate_catcher(turns, {"a#0": {}})
    assert report["gold_absent_fill"]["precision"] is None
    assert report["gold_absent_fill"]["recall"] is None
    with pytest.raises(ValueError):
        evaluate_catcher(turns, {})
