"""Rule-based (non-LLM) baseline for hotel dialogue state tracking.

``predict(history)`` replays the dialogue from the first utterance, carrying a
slot -> value state across turns. Each user turn is read together with the
system utterance right before it, which is enough to handle:

* explicit constraints (regex / keyword rules, one extractor per slot group),
* corrections (a later mention overwrites; negated values are discarded),
* "dontcare" (named slot, or whatever the system has just asked about),
* acceptance of a hotel the system suggested (or booked).

Nothing is learned and nothing outside ``history`` and the hotel-name gazetteer
is consulted. Rules were written against the train and dev splits only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from travolgo.schema import SLOTS

_NAMES_PATH = Path(__file__).parent / "data_assets" / "hotel_names.json"


def _canon(text: str) -> str:
    """Lower-case and unify spellings; applied to utterances and aliases alike."""
    t = text.lower().replace("\u2019", "'")
    t = re.sub(r"\bguest[\s-]*houses?\b|\bguesthouses?\b|\bgues?houses?\b", "guest house", t)
    t = re.sub(r"\bb ?(?:&|and|n) ?b\b(?! guest)", "bed and breakfast", t)
    t = t.replace("&", " and ")
    t = re.sub(r"\bwi[\s-]+fi\b", "wifi", t)
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", t)
    t = re.sub(r"\brosa's\b", "rosas", t)
    t = re.sub(r"\bhobson's\b", "hobsons", t)
    # The help desk's own name would otherwise look like an area.
    t = re.sub(r"\bcambridge towninfo cent(?:re|er)\b", "towninfo", t)
    return re.sub(r"\s+", " ", t).strip()


def _load_gazetteer() -> list[tuple[re.Pattern, str]]:
    data = json.loads(_NAMES_PATH.read_text(encoding="utf-8"))
    pairs = [
        (_canon(alias), name)
        for name, aliases in data.items()
        if not name.startswith("_")
        for alias in aliases
    ]
    pairs.sort(key=lambda p: -len(p[0]))  # longest alias wins
    return [(re.compile(rf"\b{re.escape(alias)}\b"), name) for alias, name in pairs]


_GAZETTEER = _load_gazetteer()


def _find_names(text: str) -> tuple[list[str], str]:
    """Return hotel names in order of appearance and the text with them masked.

    Masking stops "Bridge Guest House" from setting the type, or "City Centre
    North" from setting the area.
    """
    found: list[tuple[int, str]] = []
    for pattern, name in _GAZETTEER:
        while match := pattern.search(text):
            found.append((match.start(), name))
            filler = "_" * (match.end() - match.start())
            text = text[: match.start()] + filler + text[match.end() :]
    names = list(dict.fromkeys(name for _, name in sorted(found)))
    # A trailing "hotel" / "guest house" belongs to the name, not to the type.
    text = re.sub(r"_+(?: (?:hotel|guest house|bed and breakfast))?", "HOTELNAME", text)
    return names, text


# --------------------------------------------------------------------------
# shared patterns

_NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8",
}
_NUM = r"(?<![\d/:])\b([1-8]|one|two|three|four|five|six|seven|eight)\b(?![\d/:])"
_STAR_NUM = r"\b([0-5]|zero|one|two|three|four|five)\b"

_DONTCARE = re.compile(
    r"\b(?:do ?n[o']?t|does ?n[o']?t|dont|doesnt) (?:\w+ )?(?:matter|care|mind)\b"
    r"|\bno (?:real |particular )?preference\b"
    r"|\b(?:do ?n[o']?t|dont) have (?:a|any) (?:\w+ )?prefer(?:ence|red)\b"
    r"|\bnot? (?:really |very |too |that |so )*(?:important|picky|particular|bothered|fussed)\b"
    r"|\b(?:is|are)(?: not|n't) (?:really |very |too |that |so |an? )*(?:important|issue|necessary)\b"
    r"|\bany(?:thing| one)? (?:is|will be|would be|'s) (?:fine|ok|okay|good)\b"
    r"|\b(?:any|either) (?:one )?(?:is|will|would)\b"
    r"|\b(?:whatever|either way|up to you)\b"
    r"|\bany (?:area|part|side|price|type|kind|star|rating|day)\b"
    r"|\banywhere\b"
)

# Phrases that make parking / internet optional rather than unwanted.
_OPTIONAL = re.compile(
    r"\b(?:does ?n[o']?t|doesnt|do not|don't) (?:necessarily )?have to\b"
    r"|\bnot (?:necessary|required|needed|a must|essential)\b"
    r"|\b(?:ok|okay|fine|alright) if\b.*(?:\bnot\b|n't\b|\bwithout\b|\bno\b)"
)

_ACCEPT_START = re.compile(
    r"^(?:yes|yeah|yea|yep|sure|ok|okay|alright|all right|great|perfect|excellent|"
    r"awesome|sounds|that sounds|that would|that will|that works|that is fine|that's fine|"
    r"let'?s (?:go|do|try)|wonderful|cool|fine)\b"
)
_BOOKING = re.compile(r"\b(?:book|booked|booking|reserve|reservation|reference)\b")
_OTHER_HOTEL = re.compile(
    r"\b(?:another|different|other|else) (?:\w+ ){0,3}?(?:hotel|guest house|place|one|option)\b"
    r"|\banother\b(?= (?:\d|two|three|four))"
    r"|\bsomething else\b"
)
_SYSTEM_BOOKED = re.compile(
    r"\b(?:i have booked|i've booked|i booked|you are booked|you're booked|booked you|"
    r"booking (?:was |is )?successful|reservation (?:is |has been )?(?:made|set)|"
    r"i have made|i've made|you have a reservation|reference)\b"
)
_SYSTEM_FAILED = re.compile(r"\b(?:unsuccessful|not successful|unable|not available|sorry)\b")


def _to_digit(token: str) -> str:
    return "0" if token == "zero" else _NUMBER_WORDS.get(token, token)


def _clauses(text: str) -> list[str]:
    parts = re.split(r"[.!?;,]+| but | although | however | though | as long as ", text)
    return [p.strip() for p in parts if p.strip()]


def _strip_fallback(text: str) -> str:
    """Drop conditional fall-backs ("... if not, then 2 nights")."""
    return re.split(r"\bif (?:that(?:'s| is)? )?(?:not|unavailable)\b|\botherwise\b", text)[0]


def _negated(text: str, start: int) -> bool:
    before = text[max(0, start - 30) : start]
    return bool(
        re.search(
            r"\b(?:not|instead of|rather than|don't want|do not want|other than)"
            r"(?: (?:a|an|the|in|on|be|necessarily))* ?$",
            before,
        )
    )


def _last_value(text: str, patterns: list[tuple[str, str]]) -> tuple[str | None, set[str]]:
    """Latest non-negated value in ``text``, plus every value that was negated."""
    hits, rejected = [], set()
    for regex, value in patterns:
        for match in re.finditer(regex, text):
            if _negated(text, match.start()):
                rejected.add(value)
            else:
                hits.append((match.start(), value))
    return (max(hits)[1] if hits else None), rejected


_AREA_WORDS = {"north": "north", "south": "south", "east": "east", "west": "west", "cent(?:re|er)": "centre"}
_AREA_PATTERNS = []
for _word, _value in _AREA_WORDS.items():
    _AREA_PATTERNS += [
        (rf"\b{_word}(?:ern)?\b(?= (?:side|part|area|end|region|of (?:town|the|cambridge)))", _value),
        (rf"\b(?:in|on|to|prefer|try|about) (?:the )?(?:city |town )?{_word}(?:ern)?\b", _value),
        (rf"\b(?:town|city) {_word}\b", _value),
    ]
    if _value != "centre":
        _AREA_PATTERNS.append((rf"\b{_word}(?:ern)?\b", _value))
_AREA_PATTERNS += [(r"\bcentral(?:ly)?\b", "centre"), (r"^(?:the )?cent(?:re|er)\b", "centre")]

_PRICE_PATTERNS = [
    (r"\b(?:cheap(?:er|ly)?|inexpensive|budget|low[ -]cost|low[ -]priced?)\b", "cheap"),
    (r"\b(?:moderate(?:ly)?|mid(?:dle)?[ -]?(?:range|priced?)|medium[ -]?(?:range|priced?)?|reasonabl[ey] priced)\b", "moderate"),
    (r"\b(?:expensive|pricey|high[ -]end|upscale|luxur(?:y|ious))\b", "expensive"),
]


# --------------------------------------------------------------------------
# per-slot extractors. Each returns updates; a value of None deletes the slot.


def _categorical(slot: str, text: str, patterns, state: dict) -> dict:
    value, rejected = _last_value(text, patterns)
    if value:
        return {slot: value}
    if state.get(slot) in rejected:
        return {slot: None}
    return {}


_VERIFIES_STARS = re.compile(
    r"\b(?:is (?:it|that|this)|does (?:it|that|this|the \w+)|do (?:they|either of them))"
    r" (?:\w+ ){0,3}?(?:\d|two|three|four) ?-?star"
)


def _stars(text: str) -> dict:
    patterns = [
        rf"{_STAR_NUM}[ -]*(?:\+ )?stars?\b",
        rf"\bstar (?:rating )?(?:of |is |should be )?{_STAR_NUM}",
        rf"\brating of {_STAR_NUM}",
        rf"\b(?:rated|rating) (?:at )?{_STAR_NUM}(?= |$|\.)",
    ]
    matches = [m for p in patterns for m in re.finditer(p, text) if not _negated(text, m.start())]
    if not matches:
        return {}
    return {"hotel-stars": _to_digit(max(matches, key=lambda m: m.start()).group(1))}


def _amenities(text: str) -> dict:
    updates = {}
    # "and" only splits when a new verb phrase follows, so that
    # "no parking or wifi" and "free wifi and parking" stay together.
    for clause in re.split(r"[.!?;,]+| but | although | as long as | and (?=i |it |also |does |do )", text):
        for slot, keyword in (("hotel-parking", r"\bparking\b"), ("hotel-internet", r"\b(?:wifi|internet)\b")):
            match = re.search(keyword, clause)
            if not match:
                continue
            before = clause[: match.start()]
            if _DONTCARE.search(clause) or _OPTIONAL.search(clause):
                updates[slot] = "dontcare"
            elif re.search(
                r"\b(?:no|without)(?: (?:free|any))? (?:\w+ (?:or|and) )?$", before
            ) or re.search(r"(?:n't|\bnot|\bdont) (?:really |actually )?(?:need|require|want)", before):
                updates[slot] = "no"
            else:
                updates[slot] = "yes"
    return updates


def _type(text: str, state: dict) -> dict:
    either = r"\bhotels? or (?:a )?guest house\b|\bguest house or (?:a )?hotel\b"
    if re.search(either, text):
        text_without = re.sub(either, " ", text)
        if _DONTCARE.search(text):
            return {"hotel-type": "dontcare"}
        text = text_without
    patterns = [
        (r"\bguest house\b", "guesthouse"),
        # "hotel" is used generically most of the time, so require emphasis.
        (r"\b(?:actual|actually a|prefer a|rather a|rather have a|like it to be a|should be a|needs? to be a) hotel\b", "hotel"),
        (r"\b(?:type|kind) (?:of \w+ )?(?:is |be |should be )?(?:a |of )?hotel\b", "hotel"),
        (r"\bthe hotel should\b", "hotel"),
        (r"\b(?:a|the) hotel(?:,)? (?:please|not (?:a )?guest house)\b", "hotel"),
        (r"\b(?:is|are) (?:it|any of (?:them|those)|that) (?:a )?hotels?\b", "hotel"),
        (r"\b(?:a|an) (?:\w+ )?hotel (?:that|which) (?:is|has|includes|offers)\b", "hotel"),
    ]
    value, rejected = _last_value(text, patterns)
    if value:
        return {"hotel-type": value}
    if "guesthouse" in rejected:
        return {"hotel-type": "hotel"}
    return {}


def _booking(text: str, asked: str) -> dict:
    """Day, party size and length of stay. ``asked`` is the last system turn."""
    updates = {}
    primary = _strip_fallback(text)
    if re.search(rf"{_NUM} (?:nights?|days?|people)", primary):
        text = primary  # keep the first choice, ignore the fall-back

    days = [(rf"\b{d}\b", d) for d in
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")]
    day, _ = _last_value(text, days)
    if day:
        updates["hotel-bookday"] = day

    stay_patterns = [
        rf"{_NUM}[ -](?:more |full |whole )?(?:nights?|days?)\b",
        rf"\b(?:stay(?:ing)?|nights?) (?:is |of |for )?{_NUM}(?! (?:people|person|guests|of))",
    ]
    stays = [m for p in stay_patterns for m in re.finditer(p, text) if not _negated(text, m.start())]
    if stays:
        updates["hotel-bookstay"] = _to_digit(max(stays, key=lambda m: m.start()).group(1))
    elif re.search(r"\b(?:a|single) night\b|\bovernight\b", text):
        updates["hotel-bookstay"] = "1"

    unit = r"(?! ?(?:-|more )?(?:(?:nights?|days?|stars?)\b|of (?:the|them|those|these)))"
    people_patterns = [
        rf"{_NUM} (?:\w+ )?(?:people|persons?|guests?(?! house)|adults?|travell?ers|of us)\b",
        rf"\b(?:party|group|total) of {_NUM}",
        rf"\bfor {_NUM}{unit}(?=$| ?[.,!?]| (?:for|on|starting|beginning|from|and|at|people|please))",
        rf"\b(?:there (?:are|will be|'ll be)|there's|we are|we're|we have) {_NUM}{unit}",
    ]
    people = [m for p in people_patterns for m in re.finditer(p, text) if not _negated(text, m.start())]
    if people:
        updates["hotel-bookpeople"] = _to_digit(max(people, key=lambda m: m.start()).group(1))
    elif re.search(r"\b(?:just|only) (?:me|myself)\b|\bfor (?:myself|me only|just me)\b|\bfor a single (?:person|guest)\b|\bby myself\b", text):
        updates["hotel-bookpeople"] = "1"

    # Bare answers: "How many nights?" -> "Just 2."
    bare = re.fullmatch(rf"(?:just |only |for |there (?:are|will be) )?{_NUM}(?:,? please)?[.!]?", text)
    if bare:
        value = _to_digit(bare.group(1))
        if re.search(r"how many (?:nights|days)|how long", asked):
            updates["hotel-bookstay"] = value
        elif re.search(r"how many", asked):
            updates["hotel-bookpeople"] = value
    return updates


_TOPICS = {
    "hotel-area": r"\b(?:area|location|located|part|side|where|anywhere)\b",
    "hotel-pricerange": r"\b(?:price|pricing|cost|budget)",
    "hotel-stars": r"\b(?:stars?|rating|rated)\b",
    "hotel-type": r"\b(?:type|kind)\b|\bhotel or\b|\bguest house or\b",
    "hotel-bookday": r"\bday\b",
    "hotel-parking": r"\bparking\b",
    "hotel-internet": r"\b(?:wifi|internet)\b",
}


def _asked_slots(system: str) -> list[str]:
    """Slots the system asked about in its last utterance."""
    questions = " ".join(
        s for s in re.split(r"(?<=[.!?])", system)
        if s.strip().endswith("?") or re.search(r"\b(?:preference|prefer|let me know)\b", s)
    )
    return [slot for slot, topic in _TOPICS.items() if re.search(topic, questions)]


def _dontcare(user: str, system: str) -> dict:
    updates, unnamed = {}, False
    for clause in _clauses(user):
        if not _DONTCARE.search(clause):
            continue
        # parking / internet are handled with their own wording in _amenities
        named = [s for s, topic in _TOPICS.items() if re.search(topic, clause)]
        for slot in named:
            if slot not in ("hotel-parking", "hotel-internet"):
                updates[slot] = "dontcare"
        unnamed = unnamed or not named
    if unnamed and not updates:
        for slot in _asked_slots(system):
            updates[slot] = "dontcare"
    return updates


# --------------------------------------------------------------------------
# turn processing


def _wants_alternative(system: str, user: str) -> bool:
    """"Shall I try another hotel?" -> "Yes, one in the same price range"."""
    return bool(
        re.search(r"\b(?:another|different) (?:hotel|guest house)\b", system)
        and re.match(r"(?:yes|yeah|yea|yeas|sure|ok)\b", user)
        and re.search(r"same price|another|different", user)
    )


def _user_turn(state: dict, system: str, user: str, offered: str | None) -> str | None:
    """Update ``state`` in place; return the hotel currently on offer."""
    names, text = _find_names(user)
    # Explicit values below take precedence over a "dontcare" reading.
    updates: dict[str, str | None] = _dontcare(text, system)

    updates.update(_categorical("hotel-area", text, _AREA_PATTERNS, state))
    updates.update(_categorical("hotel-pricerange", text, _PRICE_PATTERNS, state))
    if not _VERIFIES_STARS.search(text):  # "Is that a 4 star place?"
        updates.update(_stars(text))
    updates.update(_type(text, state))
    updates.update(_amenities(text))
    booking = _booking(text, system)
    updates.update(booking)

    if names:
        # "the A or the B" is left unresolved; otherwise take the user's pick.
        wanted = [n for n in names if n != state.get("hotel-name")] or names
        if not re.search(r"HOTELNAME (?:or|and) (?:the )?HOTELNAME", text):
            updates["hotel-name"] = wanted[-1]
            offered = wanted[-1]
    elif _OTHER_HOTEL.search(text) and "anything else" not in text:
        updates["hotel-name"] = None
        offered = None
    elif _wants_alternative(system, text):
        updates["hotel-name"] = None
        offered = None
    elif offered:
        declined = re.match(r"(?:no|nope)\b", text) and not _SYSTEM_BOOKED.search(system)
        searching = any(
            s in updates and updates[s] != state.get(s)
            for s in ("hotel-area", "hotel-pricerange")
        )
        accepted = bool(
            booking
            or _BOOKING.search(text)
            or _ACCEPT_START.match(text)
            or (_SYSTEM_BOOKED.search(system) and not _SYSTEM_FAILED.search(system))
        )
        if accepted and not declined and not searching:
            updates["hotel-name"] = offered

    for slot, value in updates.items():
        if value is None:
            state.pop(slot, None)
        else:
            state[slot] = value
    return offered


def _system_offer(system: str, offered: str | None) -> str | None:
    """The single hotel the system is putting forward, if any."""
    names, _ = _find_names(system)
    if len(names) == 1:
        return names[0]
    if len(names) > 1:
        return None
    return offered


def predict(history: list[dict]) -> dict[str, str]:
    """Cumulative booking constraints after the last user turn of ``history``.

    Only slots with a value are returned. The function is pure: the same history
    always yields the same result.
    """
    state: dict[str, str] = {}
    offered: str | None = None
    system = ""
    for turn in history:
        if turn["speaker"] == "SYSTEM":
            system = _canon(turn["text"])
            offered = _system_offer(system, offered)
        else:
            offered = _user_turn(state, system, _canon(turn["text"]), offered)
            system = ""
    return {slot: state[slot] for slot in SLOTS if slot in state}
