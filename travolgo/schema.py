"""The ten hotel slots that are scored, and their closed value sets."""

SLOTS = [
    "hotel-area",
    "hotel-pricerange",
    "hotel-type",
    "hotel-stars",
    "hotel-parking",
    "hotel-internet",
    "hotel-name",
    "hotel-bookday",
    "hotel-bookpeople",
    "hotel-bookstay",
]

# Short keys are what the model reads and writes; they save output tokens.
SHORT_TO_SLOT = {slot.removeprefix("hotel-"): slot for slot in SLOTS}

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
COUNTS = [str(n) for n in range(1, 9)]

# Closed value sets (without "dontcare"); None means free text.
CATEGORICAL = {
    "hotel-area": ["centre", "east", "north", "south", "west"],
    "hotel-pricerange": ["cheap", "moderate", "expensive"],
    "hotel-type": ["hotel", "guesthouse"],
    "hotel-stars": [str(n) for n in range(0, 6)],
    "hotel-parking": ["yes", "no"],
    "hotel-internet": ["yes", "no"],
    "hotel-name": None,
    "hotel-bookday": DAYS,
    "hotel-bookpeople": COUNTS,
    "hotel-bookstay": COUNTS,
}
