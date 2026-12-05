"""Prompt, output parser and decoding grammar for the LLM tracker.

The model reads only speaker-labelled utterances up to the current user turn and
writes one compact JSON object that holds the constraints known so far.
"""

import json
import re

from .schema import CATEGORICAL, SHORT_TO_SLOT, SLOTS

SYSTEM_PROMPT = """You are a dialogue state tracker for hotel booking. Read the whole dialogue and list the search and booking constraints the USER has asked for so far, as one compact JSON object. Output only JSON.

Keys: "area" (centre/north/south/east/west), "pricerange" (cheap/moderate/expensive), "type" (hotel/guesthouse), "stars" (0-5), "parking" (yes/no), "internet" (yes/no), "name" (hotel name), "bookday" (weekday), "bookpeople" (number), "bookstay" (nights). All values are strings.

Include a key only if the user asked for it or accepted it, in this turn or any earlier turn. Omit everything else. Use "dontcare" only when the user says it does not matter. "free wifi" means internet "yes"; "free parking" means parking "yes"."""

# Hand-written, synthetic examples (invented hotel names), sent as earlier chat turns.
EXAMPLES = [
    ("USER: Hi, I need somewhere to stay in the north.", '{"area":"north"}'),
    ("USER: I am looking for a hotel called the Maple Lodge.", '{"name":"maple lodge"}'),
    ("USER: Is there a cheap guesthouse with free wifi?\nASSISTANT: Yes, several. Any preference on the area or star rating?\nUSER: The area does not matter, but it should have 4 stars.",
     '{"area":"dontcare","pricerange":"cheap","type":"guesthouse","stars":"4","internet":"yes"}'),
    ("USER: I want an expensive hotel with parking.\nASSISTANT: The Grand Elm in the west matches. It also has wifi. Shall I book it?\nUSER: Yes please, for two people, three nights from Friday.",
     '{"pricerange":"expensive","type":"hotel","parking":"yes","name":"grand elm","bookday":"friday","bookpeople":"2","bookstay":"3"}'),
    ("USER: I need a moderately priced place in the east.\nASSISTANT: I found three. Do you need parking?\nUSER: No preference on that. Can you tell me their star ratings?",
     '{"area":"east","pricerange":"moderate","parking":"dontcare"}'),
]

USER_TEMPLATE = """Dialogue so far:
{dialogue}

JSON after the latest USER turn:"""

ROLE_LABEL = {"USER": "USER", "SYSTEM": "ASSISTANT"}


def render_dialogue(history: list[dict]) -> str:
    lines = []
    for turn in history:
        text = " ".join(turn["text"].split())
        lines.append(f"{ROLE_LABEL[turn['speaker']]}: {text}")
    return "\n".join(lines)


def build_messages(history: list[dict]) -> list[dict]:
    """Build chat messages. Only `history` is accepted, so labels cannot leak in."""
    if not history or history[-1]["speaker"] != "USER":
        raise ValueError("history must end with the current USER turn")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for dialogue, answer in EXAMPLES:
        messages.append({"role": "user", "content": USER_TEMPLATE.format(dialogue=dialogue)})
        messages.append({"role": "assistant", "content": answer})
    messages.append({"role": "user", "content": USER_TEMPLATE.format(dialogue=render_dialogue(history))})
    return messages


def parse_output(raw: str) -> dict | None:
    """Parse model text into {full slot name: string value}; None means unusable.

    Tolerated: surrounding whitespace and one markdown code fence. Rejected:
    prose around the object, truncated JSON, non-objects, unknown keys, nested
    values. JSON null is treated as "key absent".
    """
    text = (raw or "").strip()
    if text.startswith("```"):
        fenced = re.fullmatch(r"```[A-Za-z]*\n(.*?)\n?```", text, flags=re.DOTALL)
        text = fenced.group(1).strip() if fenced else ""
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    out = {}
    for key, value in data.items():
        slot = SHORT_TO_SLOT.get(key, key if key in SLOTS else None)
        if slot is None or slot in out or isinstance(value, (dict, list)):
            return None
        if value is None:
            continue
        if isinstance(value, bool):
            value = "yes" if value else "no"
        out[slot] = str(value)
    return out


def parse_lenient(raw: str) -> dict | None:
    """Secondary analysis only: keep the valid pairs of an otherwise usable object.

    Drops unknown keys and nested values and lets the last duplicate key win. The
    headline results always use the strict `parse_output`; comparing the two shows
    how much of a difference between decoding settings is the parser's doing.
    """
    text = (raw or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    kept = {key: value for key, value in data.items()
            if (key in SHORT_TO_SLOT or key in SLOTS) and not isinstance(value, (dict, list))}
    return parse_output(json.dumps(kept))


def _no_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def build_grammar() -> str:
    """GBNF grammar: compact JSON, keys optional but in fixed order, enum values."""
    names = [slot.removeprefix("hotel-") for slot in SLOTS]
    count = len(names)
    rules = ['root ::= "{" first0 "}"']
    for i in range(count):
        rules.append(f"first{i} ::= member{i} rest{i + 1} | first{i + 1}")
    for i in range(1, count):
        rules.append(f'rest{i} ::= "," member{i} rest{i + 1} | rest{i + 1}')
    rules.append(f'first{count} ::= ""')
    rules.append(f'rest{count} ::= ""')
    for i, slot in enumerate(SLOTS):
        values = CATEGORICAL[slot]
        if values is None:
            value_rule = r'"\"" namechar+ "\""'
        else:
            options = " | ".join(f'"{v}"' for v in [*values, "dontcare"])
            value_rule = rf'"\"" ({options}) "\""'
        rules.append(rf'member{i} ::= "\"{names[i]}\":" {value_rule}')
    rules.append(r"namechar ::= [a-zA-Z0-9 '&.-]")
    return "\n".join(rules) + "\n"
