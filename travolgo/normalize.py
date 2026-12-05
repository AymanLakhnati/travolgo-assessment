"""Conservative value normalisation, applied identically to gold and predictions.

Only surface-form equivalences are merged (spelling, number words, "center" vs
"centre", "free" wifi meaning wifi is available). Nothing here guesses a value,
and "absent" (None) is always kept distinct from "dontcare".
"""

import re

from .schema import SLOTS

ABSENT = {"", "none", "null", "n/a", "na", "unknown", "not mentioned", "not specified", "not given"}

DONTCARE = {
    "dontcare", "dont care", "don't care", "do not care", "doesnt care", "doesn't care",
    "doesnt matter", "doesn't matter", "does not matter", "any", "no preference",
}

NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
}

ALIASES = {
    "hotel-area": {
        "center": "centre", "city centre": "centre", "city center": "centre",
        "town centre": "centre", "town center": "centre", "central": "centre",
        "northern": "north", "southern": "south", "eastern": "east", "western": "west",
    },
    "hotel-pricerange": {
        "inexpensive": "cheap", "moderately priced": "moderate", "moderately": "moderate",
    },
    "hotel-type": {"guest house": "guesthouse", "guest-house": "guesthouse"},
    "hotel-parking": {"free": "yes", "true": "yes", "false": "no"},
    "hotel-internet": {"free": "yes", "true": "yes", "false": "no"},
}

# Trailing unit words that models sometimes copy along with a number.
UNIT_SUFFIX = {
    "hotel-stars": r"[\s-]*stars?",
    "hotel-bookpeople": r"\s*(people|persons?|guests?)",
    "hotel-bookstay": r"\s*(nights?|days?)",
}


def normalize_name(text: str) -> str:
    text = text.replace("&", " and ").replace("’", "'")
    text = text.replace("'", "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\bb and b\b", "bed and breakfast", text)
    text = re.sub(r"\bguest house\b", "guesthouse", text)
    text = " ".join(text.split())
    return text.removeprefix("the ")


def normalize_value(slot: str, value) -> str | None:
    """Return the canonical string for a slot value, or None if the slot is absent."""
    if value is None:
        return None
    if isinstance(value, bool):
        value = "yes" if value else "no"
    text = " ".join(str(value).strip().lower().split())
    if text in ABSENT:
        return None
    if text in DONTCARE:
        return "dontcare"
    if slot in UNIT_SUFFIX:
        text = re.sub(UNIT_SUFFIX[slot] + "$", "", text).strip()
        text = NUMBER_WORDS.get(text, text)
        if re.fullmatch(r"\d+\.0+", text):
            text = text.split(".")[0]
    text = ALIASES.get(slot, {}).get(text, text)
    if slot == "hotel-name":
        text = normalize_name(text)
    return text or None


def normalize_state(state: dict) -> dict:
    """Normalise a {slot: value} mapping, keeping only present, scored slots."""
    out = {}
    for slot in SLOTS:
        value = normalize_value(slot, state.get(slot))
        if value is not None:
            out[slot] = value
    return out
