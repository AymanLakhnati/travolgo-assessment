"""A transparent lexical check for catching unsupported slot fills.

A predicted value is "grounded" when the words for it appear in something the
user said, or in a system utterance that the user's next turn accepts. It never
sees gold. It checks wording only: it does not know whether a mention is about
the hotel booking, so it cannot catch every wrong or unsupported value.
Patterns were written against dev dialogues and hand-made examples.
"""

import re
from difflib import get_close_matches

from .normalize import normalize_name, normalize_state, normalize_value
from .score import check_complete, gold_present, ratio, score_turn

NUMBERS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]

# One pattern per closed value, searched in cleaned text.
VALUE_PATTERNS = {
    "hotel-area": {
        "north": r"\bnorth(ern)?\b",
        "south": r"\bsouth(ern)?\b",
        "east": r"\beast(ern)?\b",
        "west": r"\bwest(ern)?\b",
        "centre": r"\b(centre|center|central|downtown|middle of (the )?(town|city))\b",
    },
    "hotel-pricerange": {
        "cheap": r"\b(cheap\w*|inexpensive\w*|budget|affordable|low (price|cost)\w*)\b",
        "moderate": r"\b(moderat\w*|medium|reasonabl\w*|mid(dle)? (range|price\w*))\b",
        "expensive": r"\b(expensive|upscale|high end|luxur\w*|pricey|fancy)\b",
    },
    "hotel-type": {
        "hotel": r"\bhotels?\b",
        "guesthouse": r"\b(gu?e?st ?houses?|gueshouse|bed and breakfast|b and b|b ?& ?b)\b",
    },
}

# {n} is the digit being checked.
NUMBER_PATTERNS = {
    "hotel-stars": [
        r"\b{n} (or \d )?stars?\b",
        r"\b(stars?|rating|rated)( (rating|of|is|be|should|at|least|a|an))* {n}\b",
    ],
    "hotel-bookpeople": [
        r"\b{n} (\w+ )?(people|persons?|guests?|adults?|of us)\b",
        r"\b(people|persons?|guests|party|group) (of )?{n}\b",
        r"\bfor {n}\b(?! (nights?|days?|stars?))",
    ],
    "hotel-bookstay": [
        r"\b{n} (\w+ )?(nights?|days?)\b",
        r"\bstay(ing)? (for )?{n}\b(?! (people|persons?|guests?|stars?))",
    ],
}

SOLO = r"\b(just me|only me|myself|just 1|only 1 person)\b"

# Words showing that an utterance is talking about a slot.
TOPICS = {
    "hotel-area": r"\b(area|part|side|location|where)\b",
    "hotel-pricerange": r"\b(price\w*|cost|budget|cheap|expensive)\b",
    "hotel-type": r"\b(type|kind|hotels?|guest ?houses?)\b",
    "hotel-stars": r"\b(stars?|rating)\b",
    "hotel-parking": r"\bpark(ing|ed)?\b",
    "hotel-internet": r"\b(internet|wi ?fi|wireless)\b",
    "hotel-name": r"\b(which|name|one)\b",
    "hotel-bookday": r"\b(day|when)\b",
    "hotel-bookpeople": r"\b(people|persons?|guests|how many of)\b",
    "hotel-bookstay": r"\b(nights?|days|how long)\b",
}

DONTCARE_CUE = (
    r"\b((don't|dont|do not|doesn't|doesnt|does not) (really |particularly )?(care|mind|matter)"
    r"|no (particular |real )?preference|(don't|do not) (really )?have (a |any )?preference"
    r"|not (really )?(picky|particular|important|fussy|bothered)|isn't (really )?(important|necessary)"
    r"|any(thing| one)? (is|will|would)( be)? (fine|ok|okay|good|work|do)|any (will|is) "
    r"|any (\w+ ){1,2}(is|will be|would be) (fine|ok|okay)|either|whatever|up to you|surprise me)"
)

NEGATION = r"\b(no|not|without|don't|dont|doesn't|doesnt|isn't|won't|needn't)\b"

ACCEPT = (
    r"\b(yes|yeah|yep|yup|sure|ok|okay|perfect|great|excellent|wonderful"
    r"|sounds (good|great|fine|nice|perfect|lovely)|(that|it) (works|will work|would work)"
    r"|that('s| is| will| would)( be)? (good|great|fine|nice|lovely)"
    r"|book (it|that|this|there|a room|for)|(need|want|like) to book"
    r"|i'll take|let's (do|go|book|try)|that one|there)\b"
)

# A suggested hotel is also taken up when the reply asks about "it" or "them".
FOLLOW_UP = r"\b(it|its|it's|they|their|them)\b"

# "in the same area as ..." points at a value that only someone else has worded.
SAME = {
    "hotel-area": r"\bsame (area|part|side|location)\b",
    "hotel-pricerange": r"\bsame price\b",
    "hotel-bookday": r"\bsame day\b",
    "hotel-bookpeople": r"\bsame (group|party|number of people|people|amount of people)\b",
    "hotel-bookstay": r"\bsame (number of )?(nights|days)\b",
}

GENERIC_NAME_WORDS = {
    "hotel", "guesthouse", "house", "lodge", "inn", "bed", "breakfast", "and", "the", "from",
    "cambridge", "city", "centre", "center", "north", "south", "east", "west",
}


def clean(text: str) -> str:
    """Lowercase, keep sentence punctuation, and write number words as digits."""
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9'&.,;!?]+", " ", text)
    text = re.sub(r"\b(that|this|which|the|any|no|another|each) one\b", r"\1 1x", text)
    text = re.sub(r"\ba couple( of)?\b", "2", text)
    text = re.sub(r"\ba (single )?(night|day|person)\b", r"1 \2", text)
    for digit, word in enumerate(NUMBERS):
        text = re.sub(rf"\b{word}\b", str(digit), text)
    text = text.replace("1x", "one")
    return " ".join(text.split())


def exchanges(history: list) -> list:
    """(preceding system text, user text) for every user utterance, cleaned."""
    pairs, system = [], ""
    for turn in history:
        if turn["speaker"] == "USER":
            pairs.append((system, clean(turn["text"])))
            system = ""
        else:
            system = clean(turn["text"])
    return pairs


def accepts(reply: str) -> bool:
    return bool(re.search(ACCEPT, reply)) and not re.match(r"(no|nope)\b", reply)


def supporting_texts(history: list, slot: str) -> list:
    """User utterances, plus system utterances the user's reply accepts or points to."""
    pairs = exchanges(history)
    refers_back = slot in SAME and any(re.search(SAME[slot], user) for _, user in pairs)
    texts = []
    for system, user in pairs:
        texts.append(user)
        follows_up = slot == "hotel-name" and re.search(FOLLOW_UP, user)
        if system and (refers_back or follows_up or accepts(user)):
            texts.append(system)
    return texts


def mentions(slot: str, value: str, text: str) -> bool:
    if slot in VALUE_PATTERNS:
        pattern = VALUE_PATTERNS[slot].get(value)
        return bool(pattern and re.search(pattern, text))
    if slot == "hotel-bookday":
        return bool(re.search(rf"\b{re.escape(value)}s?\b", text))
    if slot == "hotel-bookpeople" and value == "1" and re.search(SOLO, text):
        return True
    return any(re.search(p.format(n=re.escape(value)), text) for p in NUMBER_PATTERNS[slot])


def short_answer(history: list, slot: str, value: str) -> bool:
    """A bare number replying to a system question about that slot."""
    other_unit = r"(?! (nights?|days?|people|persons?|guests?|stars?))"
    return any(
        "?" in system
        and re.search(TOPICS[slot], system)
        and re.search(rf"\b{re.escape(value)}\b{other_unit}", user)
        for system, user in exchanges(history)
    )


def name_in(name: str, text: str) -> bool:
    """Full name, or at least half of its distinctive words (allowing typos)."""
    text = normalize_name(text)
    if f" {name} " in f" {text} " or name.replace(" ", "") in text.split():
        return True
    wanted = {w for w in name.split() if len(w) > 2 and w not in GENERIC_NAME_WORDS}
    words = text.split()
    found = sum(bool(get_close_matches(w, words, n=1, cutoff=0.85)) for w in wanted)
    return bool(wanted) and 2 * found >= len(wanted)


def amenity_grounded(history: list, slot: str, value: str) -> bool:
    """Parking and internet: the topic must come up with a matching polarity."""
    topic = TOPICS[slot]
    for text in supporting_texts(history, slot):
        for clause in re.split(r"[.,;!?]| but ", text):
            clause = re.sub(r"^ *(no|yes) (?=i )", "", clause)
            found = re.search(topic, clause)
            if not found:
                continue
            negated = bool(
                re.search(NEGATION, clause[: found.start()])
                or re.search(r"\b(not|isn't) (really )?(needed|necessary|required)", clause)
            )
            if negated == (value == "no"):
                return True
    # "Do you need parking?" "Yes please." / "No."
    reply = r"(yes|yeah|yep|sure)\b" if value == "yes" else r"(no|nope)\b"
    return any(
        re.search(topic, system) and re.match(reply, user) for system, user in exchanges(history)
    )


def dontcare_grounded(history: list, slot: str) -> bool:
    """A don't-care phrase tied to the slot, by its own sentence or the question."""
    topic = TOPICS[slot]
    for system, user in exchanges(history):
        for sentence in re.split(r"[.!?]", user):
            cue = re.search(DONTCARE_CUE, sentence + " ")
            if cue and (re.search(topic, sentence) or re.search(topic, system)):
                return True
            # "doesn't need to have free parking" is often annotated dontcare.
            if slot in ("hotel-parking", "hotel-internet"):
                found = re.search(topic, sentence)
                if found and re.search(NEGATION, sentence[: found.start()]):
                    return True
        # A bare "no" / "not really" to "do you have a preference?"
        if (
            re.search(topic, system)
            and re.search(r"\b(preference|prefer\w*|particular)\b", system)
            and re.match(r"(no|nope|not really|i don't|i do not)\b", user)
        ):
            return True
    return False


def is_grounded(history: list, slot: str, value) -> bool:
    """Is there lexical evidence for slot=value in the conversation so far?

    An absent value claims nothing, so it counts as grounded.
    """
    value = normalize_value(slot, value)
    if value is None:
        return True
    if value == "dontcare":
        return dontcare_grounded(history, slot)
    if slot in ("hotel-parking", "hotel-internet"):
        return amenity_grounded(history, slot, value)
    if slot == "hotel-name":
        return any(name_in(value, text) for text in supporting_texts(history, slot))
    if any(mentions(slot, value, text) for text in supporting_texts(history, slot)):
        return True
    return slot in NUMBER_PATTERNS and short_answer(history, slot, value)


def flag_fills(history: list, pred: dict | None) -> list:
    """Slots of a prediction that have no lexical support, in schema order."""
    if pred is None:
        return []
    return [s for s, v in normalize_state(pred).items() if not is_grounded(history, s, v)]


def evaluate_catcher(turns: list, preds: dict) -> dict:
    """Measure flags as a detector of gold-absent fills and of all wrong values.

    The unit is one predicted slot. Parse failures predict nothing and are
    excluded; missed slots cannot be flagged and are not part of either target.
    """
    check_complete(turns, preds)
    rows = []  # (flagged, gold absent, incorrect) per predicted slot
    failures = 0
    for turn in turns:
        pred = preds[turn["key"]]
        if pred is None:
            failures += 1
            continue
        flagged = set(flag_fills(turn["history"], pred))
        correct = score_turn(pred, turn["gold"])
        for slot in normalize_state(pred):
            rows.append((slot in flagged, not gold_present(turn["gold"], slot), not correct[slot]))

    flags = sum(row[0] for row in rows)

    def detector(column: int) -> dict:
        positives = sum(row[column] for row in rows)
        tp = sum(row[0] and row[column] for row in rows)
        return {
            "positives": positives,
            "tp": tp,
            "fp": flags - tp,
            "fn": positives - tp,
            "precision": ratio(tp, flags),
            "recall": ratio(tp, positives),
        }

    return {
        "turns_scored": len(turns) - failures,
        "parse_failures_excluded": failures,
        "predicted_slots": len(rows),
        "flagged": flags,
        "gold_absent_fill": detector(1),
        "incorrect_fill": detector(2),
    }
