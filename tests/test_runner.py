"""Offline tests for the experiment plan and the resumable runner (no model, no server)."""

import json
import urllib.error
from pathlib import Path

import pytest

from travolgo import experiment as E
from travolgo import llm
from travolgo.data import read_jsonl
from travolgo.llm import append_row, config_hash, load_done, predict_one
from travolgo.prompt import build_grammar, build_messages

EVAL = Path(__file__).resolve().parents[1] / "data" / "eval"


@pytest.fixture(scope="module")
def keys():
    all_keys = [r["key"] for r in read_jsonl(EVAL / "test_hotel.jsonl")]
    sample = json.loads((EVAL / "repeat_sample_200.json").read_text(encoding="utf-8"))["keys"]
    return all_keys, sample


# --- server wrapper --------------------------------------------------------


def test_server_paths_are_absolute_when_given_relative_ones(tmp_path, monkeypatch):
    """Popen runs with cwd=binary.parent, so relative paths must be resolved up front."""
    for name in ("bin/llama-server", "models/model.gguf"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"")
    monkeypatch.chdir(tmp_path)
    server = llm.LlamaServer(Path("bin"), Path("models/model.gguf"), [], 8151, Path("server.log"))
    monkeypatch.chdir(tmp_path / "bin")
    assert server.binary.is_absolute() and server.binary.is_file()
    assert server.model.is_absolute() and server.model.is_file()


# --- experiment plan -------------------------------------------------------


def test_five_distinct_seeds_and_every_condition_in_every_run():
    assert len(E.SEEDS) == len(set(E.SEEDS)) == 5
    plan = E.run_plan()
    assert len(plan) == len(set(plan)) == 5 * len(E.CONDITIONS) == 15
    for run, seed in enumerate(E.SEEDS, start=1):
        assert {(c, s) for c, r, s in plan if r == run} == {(c, seed) for c in E.CONDITIONS}


def test_planned_total_over_checked_in_data(keys):
    assert E.planned_total(*keys) == 3199


def test_full_run_covers_all_turns_and_runs_share_the_sample(keys):
    all_keys, sample = keys
    for condition, run, _ in E.run_plan():
        planned = E.keys_for(condition, run, all_keys, sample)
        assert len(planned) == len(set(planned))
        if (condition, run) == ("A_sampled", 1):
            assert len(planned) == 399
            assert set(planned) == set(all_keys)
            assert set(sample) <= set(planned)
        else:
            assert len(planned) == 200
            assert set(planned) == set(sample)


def test_request_order_is_deterministic_and_set_by_the_run(keys):
    all_keys, sample = keys
    for condition, run, _ in E.run_plan():
        order = E.keys_for(condition, run, all_keys, sample)
        assert E.keys_for(condition, run, all_keys[::-1], sample[::-1]) == order
        assert order != sorted(order)
    for run in range(1, 6):
        assert E.keys_for("B_greedy", run, all_keys, sample) == E.keys_for("C_grammar", run, all_keys, sample)
        if run > 1:
            assert E.keys_for("A_sampled", run, all_keys, sample) == E.keys_for("B_greedy", run, all_keys, sample)
    assert len({tuple(E.keys_for("B_greedy", run, all_keys, sample)) for run in range(1, 6)}) == 5


def test_each_intervention_changes_one_setting():
    base, greedy, grammar = (E.sampling_for(c, 101) for c in ("A_sampled", "B_greedy", "C_grammar"))
    assert greedy == {**base, "temperature": 0.0}
    assert grammar == {**base, "grammar": build_grammar()}
    assert base["seed"] == 101 and "grammar" not in base


# --- saved predictions -----------------------------------------------------


def saved(key, digest="abc"):
    return {"key": key, "config_hash": digest, "raw": "{}", "parsed": {}}


def test_config_hash_ignores_order_and_sees_changes():
    assert config_hash({"a": 1, "b": 2}) == config_hash({"b": 2, "a": 1})
    assert config_hash({"a": 1, "b": 2}) != config_hash({"a": 1, "b": 3})


def test_missing_file_means_nothing_done(tmp_path):
    assert load_done(tmp_path / "none.jsonl", "abc") == {}


def test_append_then_load(tmp_path):
    path = tmp_path / "new" / "run.jsonl"
    append_row(path, saved("a#0"))
    append_row(path, saved("a#2"))
    assert list(load_done(path, "abc")) == ["a#0", "a#2"]
    assert b"\r\n" not in path.read_bytes()


def test_partial_last_line_is_dropped_and_appending_resumes(tmp_path):
    path = tmp_path / "run.jsonl"
    append_row(path, saved("a#0"))
    complete = path.read_bytes()
    with path.open("ab") as handle:
        handle.write(b'{"config_hash": "abc", "key": "a#2", "ra')
    assert list(load_done(path, "abc")) == ["a#0"]
    assert path.read_bytes() == complete
    append_row(path, saved("a#2"))
    assert list(load_done(path, "abc")) == ["a#0", "a#2"]


def test_file_with_only_a_partial_line_becomes_empty(tmp_path):
    path = tmp_path / "run.jsonl"
    path.write_bytes(b'{"key": "a#')
    assert load_done(path, "abc") == {}
    assert path.read_bytes() == b""


def test_partial_line_cut_inside_a_character_is_dropped(tmp_path):
    path = tmp_path / "run.jsonl"
    append_row(path, saved("a#0"))
    with path.open("ab") as handle:
        handle.write('{"raw": "é'.encode("utf-8")[:-1])
    assert list(load_done(path, "abc")) == ["a#0"]


def test_config_hash_mismatch_is_refused(tmp_path):
    path = tmp_path / "run.jsonl"
    append_row(path, saved("a#0", "abc"))
    append_row(path, saved("a#2", "other"))
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="config other"):
        load_done(path, "abc")
    assert path.read_bytes() == before


def test_duplicate_key_is_refused(tmp_path):
    path = tmp_path / "run.jsonl"
    append_row(path, saved("a#0"))
    append_row(path, saved("a#0"))
    with pytest.raises(RuntimeError, match="duplicate key a#0"):
        load_done(path, "abc")


# --- one prediction --------------------------------------------------------

TURN = {"key": "a#0", "history": [{"speaker": "USER", "text": "A hotel in the north."}],
        "gold": {"hotel-area": ["north"]}}


def reply(content):
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 5},
            "timings": {"prompt_n": 3, "prompt_ms": 1.5, "predicted_ms": 2.5}}


class FakeServer:
    """Plays back a script of replies and exceptions through .chat."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    def chat(self, messages, sampling):
        self.calls.append((messages, sampling))
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


@pytest.fixture
def pauses(monkeypatch):
    slept = []
    monkeypatch.setattr(llm.time, "sleep", slept.append)
    return slept


def test_predict_one_builds_the_row_from_the_reply(pauses):
    server = FakeServer(reply('{"area":"north"}'))
    row = predict_one(server, TURN, {"seed": 1})
    assert server.calls == [(build_messages(TURN["history"]), {"seed": 1})]
    assert row["key"] == "a#0"
    assert row["raw"] == '{"area":"north"}'
    assert row["parsed"] == {"hotel-area": "north"}
    assert (row["finish_reason"], row["prompt_tokens"], row["completion_tokens"]) == ("stop", 11, 5)
    assert row["prompt_tokens_evaluated"] == 3
    assert "gold" not in row and not pauses


@pytest.mark.parametrize("content, raw", [("Sorry, I cannot.", "Sorry, I cannot."), (None, "")])
def test_unusable_model_output_is_kept_and_not_retried(pauses, content, raw):
    server = FakeServer(reply(content))
    row = predict_one(server, TURN, {})
    assert (row["raw"], row["parsed"], len(server.calls)) == (raw, None, 1)


@pytest.mark.parametrize("error", [urllib.error.URLError("refused"), ConnectionResetError(), TimeoutError()])
def test_transport_errors_are_retried(pauses, error):
    server = FakeServer(error, error, reply("{}"))
    row = predict_one(server, TURN, {})
    assert (row["raw"], row["parsed"]) == ("{}", {})
    assert len(server.calls) == 3
    assert len(pauses) == 2


def test_persistent_transport_error_raises_and_stores_nothing(pauses, tmp_path):
    path = tmp_path / "run.jsonl"
    server = FakeServer(*[urllib.error.URLError("refused")] * 3)
    with pytest.raises(RuntimeError, match="a#0: request failed"):
        append_row(path, {**predict_one(server, TURN, {}), "config_hash": "abc"})
    assert len(server.calls) == 3
    assert not path.exists()


def test_interrupted_run_resumes_with_only_the_missing_turns(pauses, tmp_path):
    path = tmp_path / "run.jsonl"
    turns = [{**TURN, "key": f"a#{i}"} for i in (0, 2, 4)]

    def run(server):
        done = load_done(path, "abc")
        for turn in turns:
            if turn["key"] not in done:
                append_row(path, {**predict_one(server, turn, {}), "config_hash": "abc"})

    with pytest.raises(RuntimeError):
        run(FakeServer(reply("{}"), *[OSError("down")] * 3))
    assert list(load_done(path, "abc")) == ["a#0"]
    second = FakeServer(reply("{}"), reply("{}"))
    run(second)
    assert len(second.calls) == 2
    assert list(load_done(path, "abc")) == ["a#0", "a#2", "a#4"]
