"""Turn the upstream MultiWOZ 2.2 files into one record per user turn.

A record keeps the model input (`history`) strictly apart from the labels
(`gold`). `history` is built only from speaker + utterance text of turns up to
and including the current user turn.
"""

import json
from pathlib import Path

from .schema import SLOTS

EXPECTED = {
    "test": {"dialogues": 71, "turns": 399},
    "dev": {"dialogues": 61, "turns": 313},
}


def load_dialogues(split_dir: Path) -> list[dict]:
    dialogues = []
    for path in sorted(Path(split_dir).glob("dialogues_*.json")):
        dialogues.extend(json.loads(path.read_text(encoding="utf-8")))
    return dialogues


def hotel_only(dialogues: list[dict]) -> list[dict]:
    return [d for d in dialogues if d["services"] == ["hotel"]]


def user_turn_records(dialogue: dict) -> list[dict]:
    records = []
    turns = dialogue["turns"]
    for index, turn in enumerate(turns):
        if turn["speaker"] != "USER":
            continue
        history = [
            {"speaker": t["speaker"], "text": t["utterance"]} for t in turns[: index + 1]
        ]
        frames = [f for f in turn["frames"] if f["service"] == "hotel"]
        if len(frames) != 1:
            raise ValueError(f"{dialogue['dialogue_id']}#{turn['turn_id']}: expected one hotel frame")
        values = frames[0]["state"]["slot_values"]
        unknown = set(values) - set(SLOTS)
        if unknown:
            raise ValueError(f"unexpected hotel slots: {unknown}")
        records.append(
            {
                "key": f"{dialogue['dialogue_id']}#{turn['turn_id']}",
                "dialogue_id": dialogue["dialogue_id"],
                "turn_id": int(turn["turn_id"]),
                "history": history,
                "gold": {slot: values[slot] for slot in SLOTS if slot in values},
            }
        )
    return records


def build_split(split_dir: Path, split: str) -> list[dict]:
    dialogues = hotel_only(load_dialogues(split_dir))
    records = [r for d in dialogues for r in user_turn_records(d)]
    expected = EXPECTED[split]
    found = {"dialogues": len(dialogues), "turns": len(records)}
    if found != expected:
        raise ValueError(f"{split}: expected {expected}, found {found}")
    if len({r["key"] for r in records}) != len(records):
        raise ValueError(f"{split}: duplicate turn keys")
    return records


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
