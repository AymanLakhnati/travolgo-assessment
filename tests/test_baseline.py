"""Offline tests for the rule baseline, on small hand-written dialogues."""

import copy

import pytest

from travolgo.baseline import predict
from travolgo.schema import SLOTS


def user(text):
    return {"speaker": "USER", "text": text}


def system(text):
    return {"speaker": "SYSTEM", "text": text}


def test_constraints_accumulate_across_turns():
    history = [
        user("I'm looking for a cheap guesthouse in the east."),
        system("There are several. Anything else?"),
        user("It should have free wi-fi and a 4 star rating."),
        system("The Allenbell fits. Shall I book it?"),
        user("Yes, book it for 3 people for 2 nights starting Friday."),
    ]
    assert predict(history) == {
        "hotel-area": "east",
        "hotel-pricerange": "cheap",
        "hotel-type": "guesthouse",
        "hotel-stars": "4",
        "hotel-internet": "yes",
        "hotel-name": "allenbell",
        "hotel-bookday": "friday",
        "hotel-bookpeople": "3",
        "hotel-bookstay": "2",
    }


def test_later_mention_corrects_earlier_value():
    history = [
        user("I need an expensive place in the north for 5 nights from Monday."),
        system("That booking was unsuccessful."),
        user("Actually make it moderate, 2 nights, on Tuesday instead of Monday."),
    ]
    state = predict(history)
    assert state["hotel-pricerange"] == "moderate"
    assert state["hotel-bookstay"] == "2"
    assert state["hotel-bookday"] == "tuesday"
    assert state["hotel-area"] == "north"


def test_negated_value_is_not_taken():
    state = predict([user("I want something in the south, not expensive but cheap.")])
    assert state["hotel-pricerange"] == "cheap"
    assert "hotel-pricerange" not in predict([user("Somewhere that is not expensive.")])


@pytest.mark.parametrize(
    "text, expected",
    [
        ("I need free parking.", "yes"),
        ("I don't need parking.", "no"),
        ("No parking is fine, I won't need parking.", "no"),
        ("It does not have to have free parking.", "dontcare"),
        ("Parking doesn't matter to me.", "dontcare"),
    ],
)
def test_parking_polarity(text, expected):
    assert predict([user(text)])["hotel-parking"] == expected


def test_amenity_negation_stays_in_its_clause():
    state = predict([user("I don't need parking, but I do want free wifi.")])
    assert state["hotel-parking"] == "no"
    assert state["hotel-internet"] == "yes"


def test_dontcare_for_named_slot():
    state = predict([user("The area doesn't matter, but I want a guesthouse.")])
    assert state["hotel-area"] == "dontcare"
    assert state["hotel-type"] == "guesthouse"


def test_dontcare_refers_to_the_system_question():
    history = [
        user("I need a place to stay."),
        system("What price range would you like?"),
        user("It doesn't matter."),
    ]
    assert predict(history) == {"hotel-pricerange": "dontcare"}


def test_hotel_name_is_not_read_as_other_slots():
    state = predict([user("Tell me about the City Centre North B&B.")])
    assert state == {"hotel-name": "city centre north b and b"}
    state = predict([user("Do you know the Bridge Guest House?")])
    assert state == {"hotel-name": "bridge guest house"}


def test_accepting_a_system_suggestion_sets_the_name():
    history = [
        user("A moderate guesthouse please."),
        system("How about the Archway House?"),
    ]
    accepted = history + [user("Yes, please book it for 2 people.")]
    declined = history + [user("No, what else is there?")]
    assert predict(accepted)["hotel-name"] == "archway house"
    assert "hotel-name" not in predict(declined)


def test_ambiguous_offer_is_not_guessed():
    history = [
        user("A place in the north."),
        system("There is the Ashley Hotel and the Lovell Lodge."),
        user("Yes, book one for 4 nights."),
    ]
    assert "hotel-name" not in predict(history)


def test_bare_number_answers_the_system_question():
    history = [user("Book me a room on Sunday."), system("How many nights?"), user("3, please.")]
    assert predict(history)["hotel-bookstay"] == "3"


def test_star_count_is_not_a_party_size():
    assert predict([user("I am looking for a 4 star guesthouse.")]) == {
        "hotel-stars": "4",
        "hotel-type": "guesthouse",
    }


def test_depends_only_on_history_up_to_current_turn():
    dialogue = [
        user("I want a cheap place in the west."),
        system("The Cambridge Belfry is available."),
        user("Book it for 6 people."),
        system("For which day?"),
        user("Actually an expensive one in the east, on Saturday."),
    ]
    prefix = dialogue[:3]
    before = predict(copy.deepcopy(prefix))
    predict(dialogue)  # seeing a longer dialogue must leave no trace
    assert predict(prefix) == before
    assert before["hotel-area"] == "west"
    assert "hotel-bookday" not in before


def test_input_is_not_mutated_and_extra_keys_are_ignored():
    history = [{"speaker": "USER", "text": "A cheap hotel.", "gold": {"hotel-area": ["north"]}}]
    original = copy.deepcopy(history)
    assert predict(history) == {"hotel-pricerange": "cheap"}
    assert history == original


def test_output_uses_only_known_slots():
    assert set(predict([user("A 3 star hotel with wifi and parking.")])) <= set(SLOTS)
    assert predict([]) == {}
