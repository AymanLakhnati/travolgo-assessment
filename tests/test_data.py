"""Offline tests for data preparation: a tiny raw fixture plus the checked-in eval files."""

import hashlib
import importlib.util
import json
import random
from pathlib import Path

import pytest

from travolgo import data
from travolgo.data import (build_split, hotel_only, load_dialogues, read_jsonl,
                           user_turn_records, write_jsonl)
from travolgo.schema import SLOTS

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "data" / "eval"
TINY = Path(__file__).resolve().parent / "fixtures" / "multiwoz_tiny"
TINY_COUNTS = {"dialogues": 2, "turns": 4}


def load_prepare_data():
    """Import the script for its pinned constants; its main() is never called."""
    spec = importlib.util.spec_from_file_location("prepare_data", ROOT / "scripts" / "prepare_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest():
    return json.loads((EVAL / "manifest.json").read_text(encoding="utf-8"))


def test_load_dialogues_reads_files_in_name_order():
    ids = [d["dialogue_id"] for d in load_dialogues(TINY)]
    assert ids == [f"TINY000{i}.json" for i in range(1, 6)]


def test_hotel_only_requires_exactly_the_hotel_service():
    kept = hotel_only(load_dialogues(TINY))
    assert [d["dialogue_id"] for d in kept] == ["TINY0001.json", "TINY0004.json"]


def test_user_turn_records_from_raw_dialogue():
    records = user_turn_records(load_dialogues(TINY)[0])
    assert [r["key"] for r in records] == ["TINY0001.json#0", "TINY0001.json#2", "TINY0001.json#4"]
    assert [r["turn_id"] for r in records] == [0, 2, 4]
    assert [len(r["history"]) for r in records] == [1, 3, 5]
    assert records[0]["gold"] == {}
    assert records[1]["gold"] == {"hotel-area": ["east"], "hotel-pricerange": ["cheap"]}
    assert list(records[2]["gold"]) == [s for s in SLOTS if s in records[2]["gold"]]
    assert records[2]["gold"]["hotel-name"] == ["paper lantern", "the paper lantern"]


@pytest.mark.parametrize("fault", ["no hotel frame", "two hotel frames", "unknown slot"])
def test_user_turn_records_rejects_unexpected_frames(fault):
    dialogue = load_dialogues(TINY)[0]
    frames = dialogue["turns"][0]["frames"]
    hotel = next(f for f in frames if f["service"] == "hotel")
    if fault == "no hotel frame":
        frames.remove(hotel)
    elif fault == "two hotel frames":
        frames.append(hotel)
    else:
        hotel["state"]["slot_values"] = {"hotel-colour": ["blue"]}
    with pytest.raises(ValueError):
        user_turn_records(dialogue)


def test_build_split_accepts_matching_counts(monkeypatch):
    monkeypatch.setitem(data.EXPECTED, "test", TINY_COUNTS)
    records = build_split(TINY, "test")
    assert len(records) == 4
    assert {r["dialogue_id"] for r in records} == {"TINY0001.json", "TINY0004.json"}


@pytest.mark.parametrize("expected", [{"dialogues": 3, "turns": 4}, {"dialogues": 2, "turns": 5}])
def test_build_split_raises_on_count_mismatch(monkeypatch, expected):
    monkeypatch.setitem(data.EXPECTED, "test", expected)
    with pytest.raises(ValueError, match="expected"):
        build_split(TINY, "test")


@pytest.mark.parametrize("split", ["dev", "test"])
def test_build_split_does_not_accept_the_tiny_fixture_as_a_real_split(split):
    with pytest.raises(ValueError, match="expected"):
        build_split(TINY, split)


def test_build_split_raises_on_duplicate_keys(monkeypatch, tmp_path):
    first = load_dialogues(TINY)[0]
    (tmp_path / "dialogues_001.json").write_text(json.dumps([first, first]), encoding="utf-8")
    monkeypatch.setitem(data.EXPECTED, "test", {"dialogues": 2, "turns": 6})
    with pytest.raises(ValueError, match="duplicate"):
        build_split(tmp_path, "test")


def test_jsonl_round_trip(tmp_path):
    rows = [{"a": 1, "b": "café"}, {"a": 2, "b": "line\nbreak"}]
    path = tmp_path / "sub" / "rows.jsonl"
    write_jsonl(path, rows)
    assert b"\r\n" not in path.read_bytes()
    assert read_jsonl(path) == rows


@pytest.mark.parametrize("split, dialogues, turns, empty", [("test", 71, 399, 1), ("dev", 61, 313, 2)])
def test_checked_in_split_counts(split, dialogues, turns, empty):
    records = read_jsonl(EVAL / f"{split}_hotel.jsonl")
    assert len(records) == turns
    assert len({r["dialogue_id"] for r in records}) == dialogues
    assert len({r["key"] for r in records}) == turns
    assert sum(not r["gold"] for r in records) == empty
    assert data.EXPECTED[split] == {"dialogues": dialogues, "turns": turns}
    entry = manifest()["splits"][split]
    assert (entry["dialogues"], entry["user_turns"], entry["empty_state_turns"]) == (dialogues, turns, empty)


def test_checked_in_empty_gold_test_turn_is_kept():
    empty = [r["key"] for r in read_jsonl(EVAL / "test_hotel.jsonl") if not r["gold"]]
    assert empty == ["SNG0830.json#0"]


@pytest.mark.parametrize("split", ["dev", "test"])
def test_manifest_sha256_matches_file(split):
    # Raw bytes on purpose: a line-ending conversion on checkout must be noticed.
    digest = hashlib.sha256((EVAL / f"{split}_hotel.jsonl").read_bytes()).hexdigest()
    assert digest == manifest()["splits"][split]["sha256"]


def test_manifest_pins_match_the_preparation_script():
    script, recorded = load_prepare_data(), manifest()
    assert recorded["commit"] == script.COMMIT
    assert recorded["source_sha256"] == script.FILES
    assert recorded["repeat_sample"] == {"seed": script.SAMPLE_SEED, "size": script.SAMPLE_SIZE}


def test_repeat_sample_is_reproducible_and_unique():
    script = load_prepare_data()
    sample = json.loads((EVAL / "repeat_sample_200.json").read_text(encoding="utf-8"))
    keys = sorted(r["key"] for r in read_jsonl(EVAL / "test_hotel.jsonl"))
    assert sample["seed"] == script.SAMPLE_SEED
    assert sample["population"] == len(keys) == 399
    assert len(sample["keys"]) == len(set(sample["keys"])) == 200
    assert set(sample["keys"]) <= set(keys)
    assert sample["keys"] == sorted(random.Random(sample["seed"]).sample(keys, 200))
