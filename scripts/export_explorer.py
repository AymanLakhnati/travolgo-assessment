"""Write the data file of the static explorer from the checked-in results.

    python scripts/export_explorer.py            # write explorer/dist/data.js and the licence copy
    python scripts/export_explorer.py --check    # fail if either file would change

The format is frozen in docs/explorer_data_contract.md. Loading, integrity
checks, normalisation, scoring, grounding flags, failure reasons, variation and
the audit join all come from `travolgo`; this script only reshapes them. No
model, GPU or network is needed, and the same inputs give the same bytes.

`--check` also recomputes results/summary.json from the saved predictions (a few
seconds) and fails if the checked-in file, which data.js embeds, is stale.
Writing does not repeat that recomputation.
"""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo import experiment as E  # noqa: E402
from travolgo.analysis import repeat_variation  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.grounding import flag_fills  # noqa: E402
from travolgo.llm import file_sha256  # noqa: E402
from travolgo.normalize import normalize_state  # noqa: E402
from travolgo.results import (audit_summary, classify_failure, load_baseline,  # noqa: E402
                              load_llm_runs, preds_of, previous_gold, rounded, summarize)
from travolgo.schema import SHORT_TO_SLOT, SLOTS  # noqa: E402
from travolgo.score import evaluate, gold_present, gold_values  # noqa: E402

SCHEMA_VERSION = 1
MULTIWOZ_REPO = "https://github.com/budzianowski/multiwoz"
DEFAULT_OUT = ROOT / "explorer" / "dist"
DATA_NAME = "data.js"
LICENSE_NAME = "LICENSE.multiwoz.txt"
PREFIX = "window.EXPLORER_DATA = "
SUFFIX = ";\n"

SHORT = {slot: short for short, slot in SHORT_TO_SLOT.items()}

CONDITIONS = [  # (letter, key in results, label, detail)
    ("A", "A_sampled", "Sampled", "temperature 0.7, free text"),
    ("B", "B_greedy", "Greedy", "temperature 0"),
    ("C", "C_grammar", "Grammar", "temperature 0.7, fixed-key-order grammar"),
]

TAGS = [  # (id, group, label, description), in display order
    ("llm_dropped_carry", "LLM error", "Dropped carried value",
     "A value that gold carries over from an earlier turn is missing from the LLM state."),
    ("llm_missed_correction", "LLM error", "Missed correction",
     "Gold changed a value at this turn and the LLM has it wrong or missing."),
    ("llm_missed", "LLM error", "Missed value",
     "At least one slot that gold fills is empty in the LLM state."),
    ("llm_wrong", "LLM error", "Wrong value",
     "At least one slot has a value that does not match gold."),
    ("llm_false_fill", "LLM error", "False fill",
     "The LLM filled at least one slot that gold leaves empty."),
    ("llm_parse_failure", "LLM error", "Parse failure",
     "The strict parser rejected the LLM output, so every slot counts as wrong."),
    ("llm_only_correct", "Head to head", "Only LLM correct",
     "All ten slots are right for the LLM but not for the rules."),
    ("rules_only_correct", "Head to head", "Only rules correct",
     "All ten slots are right for the rules but not for the LLM."),
    ("both_correct", "Head to head", "Both correct",
     "All ten slots are right for both the LLM and the rules."),
    ("both_wrong", "Head to head", "Both wrong",
     "Neither the LLM nor the rules get all ten slots right."),
    ("rules_error", "Rules", "Rules error",
     "The rules baseline does not get all ten slots right."),
    ("unstable_a", "Stability", "Sampled runs differ",
     "The normalised state differs across the five sampled runs (200 repeated turns only)."),
    ("unstable_b", "Stability", "Greedy runs differ",
     "The normalised state differs across the five greedy runs (200 repeated turns only)."),
    ("unstable_c", "Stability", "Grammar runs differ",
     "The normalised state differs across the five grammar runs (200 repeated turns only)."),
    ("grounding_flag", "Grounding", "Grounding flag",
     "The gold-free wording check flags at least one slot of the LLM output."),
    ("audited", "Grounding", "In the fill audit",
     "At least one slot of this turn is among the sampled false fills labelled by an AI assistant."),
]

# Curated cases. Every factual claim in a note is asserted in tests/test_export.py.
# "The LLM" in a compare note means condition A, run 1. The two seed cases were
# picked from the repeated turns: a one-utterance dialogue where greedy is stable
# and correct while sampling varies, and one where every free-text run is correct
# and every grammar run loses a value that its key order no longer allows.
FEATURED = [
    {"key": "SNG01884.json#6", "view": "compare", "slot": "area",
     "title": "Earlier values vanish on a closing thank-you",
     "note": "The user only says that is all and thanks. In run 1 the LLM returns booking day, party size and "
             "length of stay and nothing else. Area, internet and stars, which it had one user turn earlier, are "
             "gone, as is its unrequested type. Gold also expects parking, price range (dontcare) and the "
             "hotel the system has just booked. The rules keep far more but miss the price range and add "
             "type=hotel. Some other sampled runs of this turn keep the area."},
    {"key": "SNG0866.json#6", "view": "compare", "slot": "bookpeople",
     "title": "A party size nobody mentioned becomes dontcare",
     "note": "No utterance so far says anything about how many people are travelling, and gold leaves party "
             "size empty. The LLM writes bookpeople=dontcare, and dontcare for booking day and length of stay "
             "too. The grounding check flags all three. In the fill audit, labelled by an AI assistant, the "
             "party-size fill is marked unsupported."},
    {"key": "SNG0768.json#6", "view": "compare", "slot": "internet",
     "title": "An offered hotel's internet turns into a requirement",
     "note": "The system says the University Arms Hotel has internet and parking and is expensive; the user "
             "answers \"That will be fine\" and asks for a Saturday booking. The user never asked for internet "
             "and gold leaves it empty, yet the LLM adds internet=yes. The grounding check does not flag it, "
             "because the user accepted the sentence that mentions it. The fill audit, labelled by an AI "
             "assistant, marks it unsupported."},
    {"key": "SNG01290.json#6", "view": "compare", "slot": "bookday",
     "title": "A correction from Monday to Sunday is missed",
     "note": "After the system says the hotel cannot take the Monday booking, the user asks \"Perhaps starting "
             "sunday instead?\". Gold moves the booking day to sunday; the LLM still says monday. The rules get "
             "the day right but miss the type and have internet wrong, so neither state is fully correct."},
    {"key": "SNG0775.json#0", "view": "seeds", "slot": "pricerange",
     "title": "Sampling sometimes adds a price nobody mentioned",
     "note": "The dialogue so far is one question about 3 star hotels. All five greedy runs return only "
             "stars=3, which matches gold. The five sampled runs give three different states: three match "
             "gold, one adds pricerange=cheap, and one adds pricerange=cheap and type=hotel."},
    {"key": "SNG0933.json#0", "view": "seeds", "slot": "parking",
     "title": "Internet written first, so the grammar cannot add parking",
     "note": "The user asks for free wifi and free parking. All sampled and greedy runs write internet before "
             "parking, and all ten states are fully correct. The grammar allows keys only in one order, with "
             "parking before internet. All five grammar runs start with internet, so parking can no longer "
             "follow; each misses it and instead adds dontcare for party size and length of stay."},
]


def short_state(state: dict) -> dict:
    return {SHORT[slot]: value for slot, value in state.items()}


def gold_view(gold: dict) -> dict:
    return {SHORT[slot]: sorted(gold_values(gold, slot) - {None})
            for slot in SLOTS if gold_present(gold, slot)}


def slot_kinds(gold: dict, before: dict) -> dict:
    """What gold did to each slot at this turn; the categories of results.transitions."""
    kinds = {}
    for slot in SLOTS:
        now, was = gold_present(gold, slot), gold_present(before, slot)
        if now and not was:
            kinds[SHORT[slot]] = "new"
        elif now:
            same = gold_values(gold, slot) & gold_values(before, slot)
            kinds[SHORT[slot]] = "carried" if same else "changed"
        elif was:
            kinds[SHORT[slot]] = "removed"
    return kinds


def output_view(turn: dict, row: dict, from_model: bool) -> dict:
    """One prediction with its verdicts, taken from the canonical scorer."""
    pred = row["parsed"]
    report = evaluate([turn], {turn["key"]: pred})
    state = None if pred is None else normalize_state(pred)
    verdicts = {}
    if state is not None:
        for slot in SLOTS:
            cell = report["per_slot"][slot]
            if cell["false_fill"]:
                verdict = "false_fill"
            elif cell["missed"]:
                verdict = "missing"
            elif cell["wrong_value"]:
                verdict = "wrong"
            elif cell["support"] or slot in state:
                verdict = "correct"
            else:
                continue
            verdicts[SHORT[slot]] = verdict
    return {
        "ok": state is not None,
        "state": None if state is None else short_state(state),
        "verdicts": verdicts,
        "jga": report["jga_correct"] == 1,
        "flags": [SHORT[slot] for slot in flag_fills(turn["history"], pred)],
        "raw": row["raw"] if from_model else None,
        "failure": classify_failure(row) if from_model else None,
    }


def changed_across(turn: dict, rows: list) -> bool:
    """Does the normalised state differ across these runs of one turn?"""
    runs = [{turn["key"]: row["parsed"]} for row in rows]
    return repeat_variation(runs, [turn])["turns_with_any_change"] == 1


def turn_tags(llm: dict, rules: dict, kinds: dict, unstable: set, audited: bool) -> list:
    verdicts = llm["verdicts"]
    found = {
        "llm_dropped_carry": any(v == "missing" and kinds.get(s) == "carried" for s, v in verdicts.items()),
        "llm_missed_correction": any(v in ("missing", "wrong") and kinds.get(s) == "changed"
                                     for s, v in verdicts.items()),
        "llm_missed": "missing" in verdicts.values(),
        "llm_wrong": "wrong" in verdicts.values(),
        "llm_false_fill": "false_fill" in verdicts.values(),
        "llm_parse_failure": not llm["ok"],
        "llm_only_correct": llm["jga"] and not rules["jga"],
        "rules_only_correct": rules["jga"] and not llm["jga"],
        "both_correct": llm["jga"] and rules["jga"],
        "both_wrong": not llm["jga"] and not rules["jga"],
        "rules_error": not rules["jga"],
        "grounding_flag": bool(llm["flags"]),
        "audited": audited,
        **{name: name in unstable for name in ("unstable_a", "unstable_b", "unstable_c")},
    }
    return [tag for tag, *_ in TAGS if found[tag]]


def audit_items(root: Path, summary: dict) -> dict:
    """{turn key: audited fills}. audit_summary refuses labels that do not match the predictions."""
    if audit_summary(root, summary["fills"]["llm"]) is None:
        raise ValueError("results/audit/ is missing; the explorer needs the audit labels")
    folder = root / "results" / "audit"
    labels = read_labels(folder / "fill_audit_labels.csv")
    items = {}
    for item in sorted(read_jsonl(folder / "fill_audit_sample.jsonl"), key=lambda i: i["id"]):
        label = labels[item["id"]]
        items.setdefault(item["key"], []).append({
            "slot": SHORT[item["slot"]], "value": item["value"],
            "label": label["label"], "reason": label["reason"]})
    for entries in items.values():
        entries.sort(key=lambda e: SLOTS.index(SHORT_TO_SLOT[e["slot"]]))
    return items


def read_labels(path: Path) -> dict:
    with path.open(encoding="utf-8", newline="") as handle:
        return {int(row["id"]): row for row in csv.DictReader(handle)}


def build(root: Path = ROOT) -> dict:
    root = Path(root)
    data_path = root / "data" / "eval" / "test_hotel.jsonl"
    summary_path = root / "results" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    manifest = json.loads((root / "data" / "eval" / "manifest.json").read_text(encoding="utf-8"))

    turn_list = sorted(read_jsonl(data_path), key=lambda t: (t["dialogue_id"], t["turn_id"]))
    turns = {t["key"]: t for t in turn_list}
    sample = json.loads((root / "data" / "eval" / "repeat_sample_200.json").read_text(encoding="utf-8"))["keys"]
    sampled = set(sample)
    runs = load_llm_runs(root, turns, sample)
    base = load_baseline(root, turns)
    prompts = {json.loads((root / "results" / "configs" / f"{c}_run{r}.json").read_text(encoding="utf-8"))
               ["prompt_sha256"] for c, r, _ in E.run_plan()}
    if len(prompts) != 1:
        raise ValueError("run configs disagree on the prompt")
    run_numbers = range(1, len(E.SEEDS) + 1)

    # The longest history of a dialogue holds every shorter one as a prefix.
    utterances = {}
    for turn in turn_list:
        if len(turn["history"]) > len(utterances.get(turn["dialogue_id"], [])):
            utterances[turn["dialogue_id"]] = turn["history"]

    audit = audit_items(root, summary)
    before = previous_gold(turn_list)
    out_turns = []
    for turn in turn_list:
        key, history = turn["key"], turn["history"]
        if history != utterances[turn["dialogue_id"]][: len(history)] or history[-1]["speaker"] != "USER":
            raise ValueError(f"{key}: history is not a prefix of its dialogue ending at a user turn")
        kinds = slot_kinds(turn["gold"], before[key])
        rules = output_view(turn, base[key], from_model=False)
        llm = output_view(turn, runs[E.FULL_RUN][key], from_model=True)
        repeat, unstable = None, set()
        if key in sampled:
            repeat = {}
            for letter, condition, *_ in CONDITIONS:
                rows = [runs[(condition, run)][key] for run in run_numbers]
                repeat[letter] = [output_view(turn, row, from_model=True) for row in rows]
                if changed_across(turn, rows):
                    unstable.add(f"unstable_{letter.lower()}")
        out_turns.append({
            "key": key,
            "dialogue": turn["dialogue_id"],
            "turn_id": turn["turn_id"],
            "user_turn": sum(h["speaker"] == "USER" for h in history),
            "upto": len(history),
            "gold": gold_view(turn["gold"]),
            "kinds": kinds,
            "rules": rules,
            "llm": llm,
            "repeat": repeat,
            "audit": audit.get(key, []),
            "tags": turn_tags(llm, rules, kinds, unstable, key in audit),
        })

    missing = [case["key"] for case in FEATURED if case["key"] not in turns]
    if missing:
        raise ValueError(f"featured turns not in the data: {missing}")

    return {
        "schema_version": SCHEMA_VERSION,
        "source": {
            "summary_sha256": file_sha256(summary_path),
            "eval_data_sha256": file_sha256(data_path),
            "prompt_sha256": prompts.pop(),
            "multiwoz_repo": MULTIWOZ_REPO,
            "multiwoz_commit": manifest["commit"],
        },
        "scope": {
            "dialogues": len(utterances),
            "turns": len(out_turns),
            "repeat_turns": len(sampled),
            "repeat_dialogues": len({turns[k]["dialogue_id"] for k in sampled}),
            "llm_calls": sum(len(rows) for rows in runs.values()),
            "runs_per_condition": len(E.SEEDS),
            "seeds": list(E.SEEDS),
            "complete": True,
        },
        "slots": [SHORT[slot] for slot in SLOTS],
        "conditions": [{"id": letter, "key": key, "label": label, "detail": detail}
                       for letter, key, label, detail in CONDITIONS],
        "summary": summary,
        "tags": [{"id": tag, "label": label, "description": description, "group": group,
                  "count": sum(tag in t["tags"] for t in out_turns)}
                 for tag, group, label, description in TAGS],
        "featured": FEATURED,
        "dialogues": [{"id": name, "utterances": [{"speaker": u["speaker"], "text": u["text"]}
                                                  for u in utterances[name]]}
                      for name in sorted(utterances)],
        "turns": out_turns,
    }


def render(data: dict) -> str:
    """One deterministic statement. `<`, `>`, `&` can only occur inside JSON strings."""
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    for char in "<>&":
        body = body.replace(char, f"\\u{ord(char):04x}")
    return PREFIX + body + SUFFIX


def outputs(root: Path = ROOT) -> dict:
    """{file name in explorer/dist: exact bytes}."""
    licence = (Path(root) / "data" / "LICENSE.multiwoz").read_bytes().replace(b"\r\n", b"\n")
    return {DATA_NAME: render(build(root)).encode("ascii"), LICENSE_NAME: licence}


def check_summary(root: Path = ROOT) -> None:
    fresh = json.dumps(rounded(summarize(root)), indent=1, sort_keys=True) + "\n"
    if (Path(root) / "results" / "summary.json").read_text(encoding="utf-8") != fresh:
        raise SystemExit("results/summary.json differs from a fresh recomputation; "
                         "run scripts/make_tables.py --check")


def main(argv: list | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="verify the files instead of writing them")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default: explorer/dist)")
    args = parser.parse_args(argv)
    if args.check:
        check_summary()
    files = outputs()
    if args.check:
        stale = [name for name, content in files.items()
                 if not (args.out / name).is_file() or (args.out / name).read_bytes() != content]
        if stale:
            raise SystemExit(f"explorer export differs or is missing: {', '.join(stale)}; "
                             "run python scripts/export_explorer.py")
        print("explorer export matches the checked-in files")
        return
    args.out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (args.out / name).write_bytes(content)
        zipped = len(gzip.compress(content, compresslevel=9, mtime=0))
        print(f"wrote {name}: {len(content):,} bytes ({zipped:,} gzipped)")


if __name__ == "__main__":
    main()
