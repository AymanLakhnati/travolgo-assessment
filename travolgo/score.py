"""Scoring of parsed predictions against gold hotel states.

Both sides go through the same normaliser. A slot is correct when the predicted
value equals any gold alternative; "absent" (None) is its own value, distinct
from "dontcare". A parse failure (prediction None) gets every slot wrong.
"""

from .normalize import normalize_state, normalize_value
from .schema import SLOTS


def gold_values(gold: dict, slot: str) -> set:
    """Acceptable normalised values for a slot; {None} means gold is absent."""
    return {normalize_value(slot, alt) for alt in gold.get(slot, [])} or {None}


def gold_present(gold: dict, slot: str) -> bool:
    return gold_values(gold, slot) != {None}


def score_turn(pred: dict | None, gold: dict) -> dict:
    """Return {slot: correct?} for all ten slots."""
    if pred is None:
        return {slot: False for slot in SLOTS}
    state = normalize_state(pred)
    return {slot: state.get(slot) in gold_values(gold, slot) for slot in SLOTS}


def check_complete(turns: list, preds: dict) -> None:
    """Require exactly one prediction for every turn and nothing else."""
    keys = [turn["key"] for turn in turns]
    expected = set(keys)
    if len(expected) != len(keys):
        raise ValueError("duplicate turn keys")
    missing = sorted(expected - set(preds))
    extra = sorted(set(preds) - expected)
    if missing or extra:
        raise ValueError(
            f"incomplete predictions: {len(missing)} missing {missing[:5]}, "
            f"{len(extra)} extra {extra[:5]}"
        )


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def evaluate(turns: list, preds: dict) -> dict:
    """Joint goal accuracy and per-slot diagnostics over a complete prediction set.

    Parse failures count as wrong in every accuracy, but not as false fills,
    misses or wrong values; they are reported in `parse_failures`.
    """
    check_complete(turns, preds)
    counts = {
        slot: dict.fromkeys(
            ["correct", "support", "active_correct", "false_fill", "missed", "wrong_value"], 0
        )
        for slot in SLOTS
    }
    jga_correct = 0
    parse_failures = 0
    for turn in turns:
        pred = preds[turn["key"]]
        correct = score_turn(pred, turn["gold"])
        jga_correct += all(correct.values())
        parse_failures += pred is None
        state = None if pred is None else normalize_state(pred)
        for slot in SLOTS:
            c = counts[slot]
            present = gold_present(turn["gold"], slot)
            c["correct"] += correct[slot]
            c["support"] += present
            c["active_correct"] += present and correct[slot]
            if state is None or correct[slot]:
                continue
            if not present:
                c["false_fill"] += 1
            elif slot not in state:
                c["missed"] += 1
            else:
                c["wrong_value"] += 1

    n = len(turns)
    per_slot = {
        slot: {
            "accuracy": ratio(c["correct"], n),
            "support": c["support"],
            "active_accuracy": ratio(c["active_correct"], c["support"]),
            "false_fill": c["false_fill"],
            "missed": c["missed"],
            "wrong_value": c["wrong_value"],
        }
        for slot, c in counts.items()
    }
    return {
        "n_turns": n,
        "jga": ratio(jga_correct, n),
        "jga_correct": jga_correct,
        "parse_failures": parse_failures,
        "mean_slot_accuracy": ratio(sum(c["correct"] for c in counts.values()), n * len(SLOTS)),
        "per_slot": per_slot,
    }
