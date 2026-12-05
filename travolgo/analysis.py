"""Run-to-run variation and a proxy for unsupported slot fills."""

from itertools import combinations

from .normalize import normalize_state
from .schema import SLOTS
from .score import check_complete, evaluate, gold_present, ratio

PARSE_FAILURE = "<parse failure>"


def _comparable(pred: dict | None):
    """Normalised state, with every parse failure mapped to the same sentinel."""
    return PARSE_FAILURE if pred is None else normalize_state(pred)


def _slot_value(state, slot: str):
    return state if state == PARSE_FAILURE else state.get(slot)


def repeat_variation(runs: list, turns: list) -> dict:
    """How much do repeated runs over the same turns disagree?

    Two failures count as equal; a failure against a parsed state is a change,
    both for the whole state and for each of its slots.
    """
    if len(runs) < 2:
        raise ValueError("need at least two runs to measure variation")
    if not turns:
        raise ValueError("no turns")
    reports = [evaluate(turns, run) for run in runs]  # also checks key sets

    changed_turns = 0
    disagreements = 0
    per_slot = dict.fromkeys(SLOTS, 0)
    pairs = list(combinations(range(len(runs)), 2))
    for turn in turns:
        states = [_comparable(run[turn["key"]]) for run in runs]
        changed_turns += any(state != states[0] for state in states)
        disagreements += sum(states[i] != states[j] for i, j in pairs)
        for slot in SLOTS:
            values = [_slot_value(state, slot) for state in states]
            per_slot[slot] += any(value != values[0] for value in values)

    return {
        "n_turns": len(turns),
        "n_runs": len(runs),
        "turns_with_any_change": changed_turns,
        "any_change_fraction": changed_turns / len(turns),
        "pairwise_disagreement": disagreements / (len(pairs) * len(turns)),
        "per_slot_any_change": per_slot,
        "per_run_jga": [report["jga"] for report in reports],
        "per_run_parse_failures": [report["parse_failures"] for report in reports],
    }


def gold_absent_fill(turns: list, preds: dict) -> dict:
    """Predicted slots that gold leaves absent: a proxy for unsupported fills.

    It is only a proxy: annotation gaps in gold also show up here, and a wrong
    value for a slot that gold does fill does not. Parse-failure turns are left
    out of every count and denominator.
    """
    check_complete(turns, preds)
    per_slot = {slot: {"fills": 0, "absent_opportunities": 0} for slot in SLOTS}
    examples = []
    predicted = scored = failures = turns_with_fill = 0
    for turn in turns:
        pred = preds[turn["key"]]
        if pred is None:
            failures += 1
            continue
        scored += 1
        state = normalize_state(pred)
        predicted += len(state)
        before = len(examples)
        for slot in SLOTS:
            if gold_present(turn["gold"], slot):
                continue
            per_slot[slot]["absent_opportunities"] += 1
            if slot in state:
                per_slot[slot]["fills"] += 1
                examples.append({"key": turn["key"], "slot": slot, "value": state[slot]})
        turns_with_fill += len(examples) > before

    for counts in per_slot.values():
        counts["rate"] = ratio(counts["fills"], counts["absent_opportunities"])
    fills = len(examples)
    opportunities = sum(c["absent_opportunities"] for c in per_slot.values())
    return {
        "fills": fills,
        "absent_opportunities": opportunities,
        "predicted_slots": predicted,
        "rate_per_absent_opportunity": ratio(fills, opportunities),
        "share_of_predicted_slots": ratio(fills, predicted),
        "turns_with_fill": turns_with_fill,
        "turns_scored": scored,
        "parse_failures_excluded": failures,
        "per_slot": per_slot,
        "examples": examples,
    }
