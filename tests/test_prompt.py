"""Offline tests for prompt construction (leakage), output parsing and the grammar."""

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from travolgo.data import load_dialogues, read_jsonl, user_turn_records
from travolgo.prompt import (EXAMPLES, SYSTEM_PROMPT, build_grammar, build_messages,
                             parse_lenient, parse_output)
from travolgo.schema import CATEGORICAL, SLOTS

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "data" / "eval"
TINY = Path(__file__).resolve().parent / "fixtures" / "multiwoz_tiny"


def tiny_dialogue():
    return load_dialogues(TINY)[0]


def squash(text):
    return " ".join(text.split()).lower()


# --- leakage ---------------------------------------------------------------


@pytest.mark.parametrize("split", ["dev", "test"])
def test_checked_in_history_holds_only_text_up_to_the_current_user_turn(split):
    records = read_jsonl(EVAL / f"{split}_hotel.jsonl")
    previous = {}
    for record in sorted(records, key=lambda r: (r["dialogue_id"], r["turn_id"])):
        history = record["history"]
        assert all(set(turn) == {"speaker", "text"} for turn in history), record["key"]
        assert all(isinstance(turn["text"], str) for turn in history), record["key"]
        assert history[-1]["speaker"] == "USER", record["key"]
        assert len(history) == record["turn_id"] + 1, record["key"]
        earlier = previous.get(record["dialogue_id"], [])
        assert history[: len(earlier)] == earlier, record["key"]
        previous[record["dialogue_id"]] = history


def test_future_turns_annotations_and_gold_do_not_reach_the_messages():
    original = tiny_dialogue()
    record = user_turn_records(original)[1]
    messages = build_messages(record["history"])

    mutated = copy.deepcopy(original)
    for index, turn in enumerate(mutated["turns"]):
        if index > record["turn_id"]:
            turn["utterance"] = "LEAK future utterance"
        for frame in turn["frames"]:
            frame["slots"] = [{"slot": "hotel-name", "value": "LEAK span"}]
            frame["state"]["active_intent"] = "LEAK intent"
            frame["state"]["requested_slots"] = ["LEAK request"]
            if frame["service"] == "hotel":
                frame["state"]["slot_values"] = {"hotel-name": ["LEAK gold"]}
        turn["dialogue_act"] = "LEAK act"
    mutated["turns"].append({"turn_id": "6", "speaker": "USER", "utterance": "LEAK extra", "frames": [
        {"service": "hotel", "state": {"slot_values": {}}}]})

    changed = user_turn_records(mutated)[1]
    assert changed["gold"] == {"hotel-name": ["LEAK gold"]}  # the mutation did take
    assert build_messages(changed["history"]) == messages
    assert "LEAK" not in json.dumps(messages)


def test_truncating_the_dialogue_after_the_current_turn_changes_nothing():
    original = tiny_dialogue()
    for record in user_turn_records(original):
        cut = {**original, "turns": original["turns"][: record["turn_id"] + 1]}
        assert build_messages(user_turn_records(cut)[-1]["history"]) == build_messages(record["history"])


def test_current_utterance_does_reach_the_messages():
    dialogue = tiny_dialogue()
    before = build_messages(user_turn_records(dialogue)[1]["history"])
    dialogue["turns"][2]["utterance"] = "A different request."
    after = build_messages(user_turn_records(dialogue)[1]["history"])
    assert before[:-1] == after[:-1]
    assert "A different request." in after[-1]["content"]
    assert before[-1] != after[-1]


def test_extra_fields_on_history_entries_are_ignored():
    history = user_turn_records(tiny_dialogue())[2]["history"]
    noisy = [{**turn, "gold": "LEAK", "frames": ["LEAK"]} for turn in history]
    assert build_messages(noisy) == build_messages(history)


@pytest.mark.parametrize(
    "history",
    [
        [],
        [{"speaker": "SYSTEM", "text": "Hello."}],
        [{"speaker": "USER", "text": "Hi."}, {"speaker": "SYSTEM", "text": "Hello."}],
    ],
)
def test_build_messages_rejects_history_not_ending_with_user(history):
    with pytest.raises(ValueError, match="USER"):
        build_messages(history)


def test_message_roles_and_rendering():
    history = [
        {"speaker": "USER", "text": "Hi\nthere."},
        {"speaker": "SYSTEM", "text": "Hello."},
        {"speaker": "USER", "text": "  A   hotel. "},
    ]
    messages = build_messages(history)
    assert messages[0] == {"role": "system", "content": SYSTEM_PROMPT}
    roles = [m["role"] for m in messages[1:]]
    assert roles == ["user", "assistant"] * len(EXAMPLES) + ["user"]
    assert "USER: Hi there.\nASSISTANT: Hello.\nUSER: A hotel." in messages[-1]["content"]


def test_few_shot_answers_parse():
    for _, answer in EXAMPLES:
        assert parse_output(answer) is not None


def test_few_shot_examples_contain_no_test_utterance():
    records = read_jsonl(EVAL / "test_hotel.jsonl")
    utterances = {squash(turn["text"]) for r in records for turn in r["history"]}
    shots = [squash(dialogue) for dialogue, _ in EXAMPLES]
    lines = {squash(line.split(": ", 1)[1]) for dialogue, _ in EXAMPLES for line in dialogue.split("\n")}
    assert not lines & utterances
    # Very short phrases ("yes please.") are too generic for a substring check.
    assert not [u for u in utterances if len(u) >= 20 and any(u in shot for shot in shots)]


def test_prompt_contains_no_test_hotel_name():
    def names(split):
        return {squash(v) for r in read_jsonl(EVAL / f"{split}_hotel.jsonl")
                for v in r["gold"].get("hotel-name", [])} - {"dontcare"}

    test_names = names("test")
    assert test_names - names("dev"), "expected some hotel names that occur only in test"
    prompt = squash(" ".join(m["content"] for m in build_messages([{"speaker": "USER", "text": "Hi."}])))
    # Covers the test-only names and, more strictly, every other test name too.
    assert not [n for n in test_names if re.search(rf"\b{re.escape(n)}\b", prompt)]


# --- strict parser ---------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("{}", {}),
        ('  \n{"area":"north"}\n ', {"hotel-area": "north"}),
        ('{"hotel-area":"north"}', {"hotel-area": "north"}),
        ('```json\n{"area":"north"}\n```', {"hotel-area": "north"}),
        ('```\n{"area":"north"}\n```', {"hotel-area": "north"}),
        ('{"area":null,"stars":"4"}', {"hotel-stars": "4"}),
        ('{"parking":true,"internet":false}', {"hotel-parking": "yes", "hotel-internet": "no"}),
        ('{"stars":4,"bookpeople":2}', {"hotel-stars": "4", "hotel-bookpeople": "2"}),
    ],
)
def test_parse_output_accepts(raw, expected):
    assert parse_output(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "I could not find any constraints.",
        'Here is the JSON: {"area":"north"}',
        '{"area":"north"} Hope this helps.',
        '{"area":"north"}{"stars":"4"}',
        'Sure:\n```json\n{"area":"north"}\n```',
        "```",
        "```json\n```",
        '```json\n{"area":"nor',
        '{"area":"north"',
        '{"area":"north",',
        '["area","north"]',
        '"north"',
        "4",
        "true",
        "null",
        '{"colour":"blue"}',
        '{"area":"north","colour":"blue"}',
        '{"area":"north","area":"south"}',
        '{"area":"north","hotel-area":"south"}',
        '{"area":{"value":"north"}}',
        '{"area":["north"]}',
        "{'area':'north'}",
    ],
)
def test_parse_output_rejects(raw):
    assert parse_output(raw) is None


def test_parse_output_rejects_prose_after_a_code_fence():
    assert parse_output('```json\n{"area":"north"}\n```\nHope this helps.') is None


# --- lenient parser (secondary analysis) -----------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ('Here you go: {"area":"north"} Thanks.', {"hotel-area": "north"}),
        ('```json\n{"area":"north"}\n```', {"hotel-area": "north"}),
        ('{"area":"north","colour":"blue"}', {"hotel-area": "north"}),
        ('{"area":{"value":"north"},"stars":"4","name":["a"]}', {"hotel-stars": "4"}),
        ('{"area":"north","area":"south"}', {"hotel-area": "south"}),
        ('{"area":null,"parking":true,"stars":3}', {"hotel-parking": "yes", "hotel-stars": "3"}),
        ('{"colour":"blue"}', {}),
    ],
)
def test_parse_lenient_keeps_valid_pairs(raw, expected):
    assert parse_lenient(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [None, "", "no json here", '{"area":"north"', "}{", '["north"]', '{"area":"north"} and {"stars":"4"}'],
)
def test_parse_lenient_still_rejects_unusable_text(raw):
    assert parse_lenient(raw) is None


# --- GBNF grammar ----------------------------------------------------------

# One GBNF token: 1 string literal, 2 character class, 3 rule name, 4 operator.
TOKEN = re.compile(r'\s*(?:("(?:\\.|[^"\\])*")|(\[(?:\\.|[^\]\\])*\])|([A-Za-z][A-Za-z0-9-]*)|([()|+*?]))')


def grammar_rules():
    rules = {}
    for line in build_grammar().strip().split("\n"):
        name, body = line.split(" ::= ", 1)
        assert name not in rules, f"rule {name} defined twice"
        tokens, position = [], 0
        while position < len(body):
            match = TOKEN.match(body, position)
            assert match, f"cannot tokenise {name}: {body[position:]!r}"
            tokens.append((match.lastindex, match.group(match.lastindex)))
            position = match.end()
        rules[name] = tokens
    return rules


def test_grammar_defines_every_referenced_rule_and_all_ten_members():
    rules = grammar_rules()
    referenced = {token for body in rules.values() for kind, token in body if kind == 3}
    assert "root" in rules
    assert referenced <= set(rules)
    assert set(rules) - referenced == {"root"}  # no orphan rules
    assert len(SLOTS) == 10
    assert {n for n in rules if n.startswith("member")} == {f"member{i}" for i in range(10)}
    grammar = build_grammar()
    for i, slot in enumerate(SLOTS):
        assert rf'member{i} ::= "\"{slot.removeprefix("hotel-")}\":"' in grammar


def unquote(literal):
    """The text a GBNF string literal stands for (its escapes are also valid JSON)."""
    return json.loads(literal)


def member_pattern(rules, name):
    """A member rule (literals, one group or a repeated character class) as a regex."""
    parts = []
    for kind, token in rules[name]:
        if kind == 1:
            parts.append(re.escape(unquote(token)))
        elif kind == 3:
            parts.append("(?:" + member_pattern(rules, token) + ")")
        else:
            parts.append(token)
    return "".join(parts)


def accepts(text):
    """A tiny recogniser for this grammar: follow every alternative from `root`."""
    rules = grammar_rules()

    def ends(name, position):
        """All positions at which rule `name`, started at `position`, can stop."""
        if name.startswith("member"):
            match = re.compile(member_pattern(rules, name)).match(text, position)
            return {match.end()} if match else set()
        found, at = set(), {position}
        for kind, token in [*rules[name], (4, "|")]:
            if kind == 4:  # root, first* and rest* only use "|" as an operator
                assert token == "|"
                found |= at
                at = {position}
            elif kind == 3:
                at = {end for start in at for end in ends(token, start)}
            else:
                literal = unquote(token)
                at = {start + len(literal) for start in at if text.startswith(literal, start)}
        return found

    return len(text) in ends("root", 0)


def compact(state):
    return json.dumps(state, separators=(",", ":"))


def test_grammar_accepts_compact_objects_in_slot_order():
    full = {s.removeprefix("hotel-"): (CATEGORICAL[s][0] if CATEGORICAL[s] else "rosa's b&b") for s in SLOTS}
    for state in [{}, full, *({k: v} for k, v in full.items()), {"area": "dontcare", "bookstay": "3"}]:
        assert accepts(compact(state)), state
        assert parse_output(compact(state)) is not None


@pytest.mark.parametrize(
    "text",
    [
        '{"stars":"4","area":"north"}',  # wrong order
        '{"area":"north","area":"north"}',
        '{"area":"north",}',
        '{"area": "north"}',
        '{"area":"upstairs"}',
        '{"colour":"blue"}',
        '{"stars":4}',
        '{"name":""}',
        '{"area":"north"} ',
    ],
)
def test_grammar_rejects(text):
    assert not accepts(text)


def test_grammar_can_express_every_checked_in_gold_value():
    rules = grammar_rules()
    patterns = {slot: re.compile(member_pattern(rules, f"member{i}")) for i, slot in enumerate(SLOTS)}
    for split in ("dev", "test"):
        for record in read_jsonl(EVAL / f"{split}_hotel.jsonl"):
            for slot, alternatives in record["gold"].items():
                for value in alternatives:
                    member = compact({slot.removeprefix("hotel-"): value})[1:-1]
                    assert patterns[slot].fullmatch(member), (record["key"], slot, value)


def test_rendered_test_requests_match_those_used_for_the_published_run():
    """Pins history rendering and message layout, which the prompt fingerprint does not cover."""
    turns = read_jsonl(EVAL / "test_hotel.jsonl")
    blob = json.dumps([build_messages(t["history"]) for t in turns], ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    assert digest == "734aa021ac73fae4ba5104433032555d9ce6bd1fe7c20d66e1af63f809e8f8c4"
