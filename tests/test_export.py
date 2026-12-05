"""Offline checks of the explorer export against the saved results.

Counts are recomputed from the committed explorer/dist/data.js, not from the
exporter's internals, and compared with results/summary.json.
"""

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import export_explorer as X  # noqa: E402

from travolgo.data import read_jsonl  # noqa: E402
from travolgo.grounding import accepts, clean, is_grounded  # noqa: E402
from travolgo.llm import prompt_fingerprint  # noqa: E402
from travolgo.normalize import normalize_state  # noqa: E402
from travolgo.schema import SHORT_TO_SLOT, SLOTS  # noqa: E402

DIST = ROOT / "explorer" / "dist"
SHORT = [slot.removeprefix("hotel-") for slot in SLOTS]
CONDITIONS = {"A": "A_sampled", "B": "B_greedy", "C": "C_grammar"}
APPROACHES = {"llm": "llm", "rules": "baseline_rules"}
TAG_IDS = ["llm_dropped_carry", "llm_missed_correction", "llm_missed", "llm_wrong", "llm_false_fill",
           "llm_parse_failure", "llm_only_correct", "rules_only_correct", "both_correct", "both_wrong",
           "rules_error", "unstable_a", "unstable_b", "unstable_c", "grounding_flag", "audited"]
TURN_FIELDS = {"key", "dialogue", "turn_id", "user_turn", "upto", "gold", "kinds", "rules", "llm", "repeat",
               "audit", "tags"}
OUTPUT_FIELDS = {"ok", "state", "verdicts", "jga", "flags", "raw", "failure"}


@pytest.fixture(scope="module")
def text():
    return (DIST / "data.js").read_bytes().decode("ascii")


@pytest.fixture(scope="module")
def data(text):
    return json.loads(text.removeprefix("window.EXPLORER_DATA = ").removesuffix(";\n"))


@pytest.fixture(scope="module")
def turns(data):
    return {t["key"]: t for t in data["turns"]}


@pytest.fixture(scope="module")
def dialogues(data):
    return {d["id"]: d["utterances"] for d in data["dialogues"]}


@pytest.fixture(scope="module")
def source():
    return {t["key"]: t for t in read_jsonl(ROOT / "data" / "eval" / "test_hotel.jsonl")}


@pytest.fixture(scope="module")
def sample():
    return json.loads((ROOT / "data" / "eval" / "repeat_sample_200.json").read_text(encoding="utf-8"))["keys"]


@pytest.fixture(scope="module")
def summary():
    return json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fresh():
    return X.outputs()


def non_correct(output):
    return {slot: v for slot, v in output["verdicts"].items() if v != "correct"}


def repeated(data, letter):
    """The five runs of one condition, each a list of outputs over the 200 repeated turns."""
    return [[t["repeat"][letter][run] for t in data["turns"] if t["repeat"]] for run in range(5)]


# --- file form and freshness -----------------------------------------------


def test_committed_files_match_a_fresh_export(fresh):
    for name, content in fresh.items():
        committed = (DIST / name).read_bytes()
        assert len(committed) == len(content) and committed == content, f"{name} is stale"


def test_one_statement_ascii_lf_and_escaped(text, data):
    assert text.startswith("window.EXPLORER_DATA = {") and text.endswith("};\n")
    assert text.count("\n") == 1 and "\r" not in text
    assert not any(char in text for char in "<>&")
    assert X.render(data) == text  # sorted keys, compact separators, same escaping


def test_escaping_round_trips():
    value = {"b": "</script> a<b>c & d", "a": "é’ \u2028"}
    out = X.render(value)
    assert not any(char in out for char in "<>&") and out.isascii()
    assert "\\u003c/script\\u003e" in out and "\\u0026" in out and out.index('"a"') < out.index('"b"')
    assert json.loads(out[len(X.PREFIX):-len(X.SUFFIX)]) == value


def test_licence_copy_is_the_multiwoz_licence():
    assert (DIST / "LICENSE.multiwoz.txt").read_bytes() == (ROOT / "data" / "LICENSE.multiwoz").read_bytes()


def test_cli_check_passes_in_another_process_with_another_hash_seed():
    """Also proves summary.json equals a fresh recomputation (part of --check)."""
    env = {**os.environ, "PYTHONHASHSEED": "12345", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "export_explorer.py"), "--check"],
                          cwd=ROOT / "tests", env=env, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr


def test_check_detects_tampering_and_missing_files(tmp_path, monkeypatch, fresh, capsys):
    monkeypatch.setattr(X, "outputs", lambda: fresh)
    monkeypatch.setattr(X, "check_summary", lambda: None)
    out = tmp_path / "dist"
    X.main(["--out", str(out)])
    X.main(["--check", "--out", str(out)])
    for name in fresh:
        path = out / name
        original = path.read_bytes()
        for damaged in (original + b" ", original.replace(b"\n", b"\r\n")):
            path.write_bytes(damaged)
            with pytest.raises(SystemExit, match=re.escape(name)) as stop:
                X.main(["--check", "--out", str(out)])
            assert stop.value.code not in (0, None)
            assert path.read_bytes() == damaged  # --check never writes
        path.unlink()
        with pytest.raises(SystemExit, match=re.escape(name)):
            X.main(["--check", "--out", str(out)])
        path.write_bytes(original)


def test_check_rejects_a_stale_summary(monkeypatch):
    monkeypatch.setattr(X, "summarize", lambda root: {"stale": True})
    with pytest.raises(SystemExit, match="summary.json"):
        X.check_summary()


# --- structure and source fidelity -----------------------------------------


def test_top_level_and_source(data, summary):
    assert set(data) == {"schema_version", "source", "scope", "slots", "conditions", "summary", "tags",
                         "featured", "dialogues", "turns"}
    assert data["schema_version"] == 1
    assert data["summary"] == summary
    assert data["slots"] == SHORT
    assert [(c["id"], c["key"], c["label"]) for c in data["conditions"]] == [
        ("A", "A_sampled", "Sampled"), ("B", "B_greedy", "Greedy"), ("C", "C_grammar", "Grammar")]
    sha = lambda path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    manifest = json.loads((ROOT / "data" / "eval" / "manifest.json").read_text(encoding="utf-8"))
    assert data["source"] == {
        "summary_sha256": sha("results/summary.json"),
        "eval_data_sha256": sha("data/eval/test_hotel.jsonl"),
        "prompt_sha256": prompt_fingerprint(),
        "multiwoz_repo": "https://github.com/budzianowski/multiwoz",
        "multiwoz_commit": manifest["commit"],
    }


def test_scope_counts(data, sample, summary):
    turns = data["turns"]
    with_repeat = [t for t in turns if t["repeat"]]
    assert len(turns) == 399 and len({t["key"] for t in turns}) == 399
    assert len(data["dialogues"]) == len({t["dialogue"] for t in turns}) == 71
    assert {t["key"] for t in with_repeat} == set(sample) and len(with_repeat) == 200
    assert len({t["dialogue"] for t in with_repeat}) == 69
    assert all(set(t["repeat"]) == set("ABC") and all(len(runs) == 5 for runs in t["repeat"].values())
               for t in with_repeat)
    # 15 runs: the 200 sampled turns of A run 1 are part of the 399-turn run.
    calls = 15 * len(with_repeat) + sum(not t["repeat"] for t in turns)
    assert calls == summary["llm_predictions"] == 3199
    assert data["scope"] == {"dialogues": 71, "turns": 399, "repeat_turns": 200, "repeat_dialogues": 69,
                             "llm_calls": 3199, "runs_per_condition": 5, "seeds": [101, 202, 303, 404, 505],
                             "complete": True}
    assert all(t["repeat"]["A"][0] == t["llm"] for t in with_repeat)


def test_turns_follow_the_source_and_imply_no_later_utterance(data, dialogues, source):
    assert [t["key"] for t in data["turns"]] == sorted(
        source, key=lambda k: (source[k]["dialogue_id"], source[k]["turn_id"]))
    longest = Counter()
    for turn in data["turns"]:
        original = source[turn["key"]]
        shown = dialogues[turn["dialogue"]][: turn["upto"]]
        assert set(turn) == TURN_FIELDS
        assert shown == original["history"] and shown[-1]["speaker"] == "USER"
        assert turn["upto"] == len(original["history"])
        assert turn["user_turn"] == sum(u["speaker"] == "USER" for u in shown)
        assert (turn["dialogue"], turn["turn_id"]) == (original["dialogue_id"], original["turn_id"])
        longest[turn["dialogue"]] = max(longest[turn["dialogue"]], turn["upto"])
    # Nothing past the last user turn of a dialogue is exported.
    assert {name: len(u) for name, u in dialogues.items()} == dict(longest)
    assert all(set(u) == {"speaker", "text"} for d in dialogues.values() for u in d)


def test_outputs_carry_the_saved_predictions(data):
    def rows(name):
        return {r["key"]: r for r in read_jsonl(ROOT / "results" / "predictions" / f"{name}.jsonl")}

    def same(output, row, raw):
        assert set(output) == OUTPUT_FIELDS
        assert output["ok"] == (row["parsed"] is not None) and output["raw"] == raw
        expected = None if row["parsed"] is None else {
            k.removeprefix("hotel-"): v for k, v in normalize_state(row["parsed"]).items()}
        assert output["state"] == expected
        assert output["flags"] == [s for s in SHORT if s in output["flags"]]
        if output["ok"]:
            assert output["failure"] is None
            assert set(output["verdicts"]) == set(expected) | {
                s for s, v in output["verdicts"].items() if v == "missing"}
            assert output["jga"] == (not non_correct(output))
        else:
            assert output["verdicts"] == {} and output["flags"] == [] and output["jga"] is False
            assert output["failure"]

    base = rows("baseline_rules")
    for turn in data["turns"]:
        same(turn["rules"], base[turn["key"]], None)
    first = rows("A_sampled_run1")
    for turn in data["turns"]:
        same(turn["llm"], first[turn["key"]], first[turn["key"]]["raw"])
    for letter, condition in CONDITIONS.items():
        for run in range(5):
            saved = rows(f"{condition}_run{run + 1}")
            for turn in data["turns"]:
                if turn["repeat"]:
                    same(turn["repeat"][letter][run], saved[turn["key"]], saved[turn["key"]]["raw"])


def test_gold_and_verdicts_agree(data):
    for turn in data["turns"]:
        gold = turn["gold"]
        assert all(values and values == sorted(set(values)) for values in gold.values())
        assert {s for s, kind in turn["kinds"].items() if kind != "removed"} == set(gold)
        for output in [turn["rules"], turn["llm"], *(o for runs in (turn["repeat"] or {}).values() for o in runs)]:
            if not output["ok"]:
                continue
            for slot in SHORT:
                value, verdict = output["state"].get(slot), output["verdicts"].get(slot)
                if slot not in gold:
                    expected = None if value is None else "false_fill"
                elif value is None:
                    expected = "missing"
                else:
                    expected = "correct" if value in gold[slot] else "wrong"
                assert verdict == expected, (turn["key"], slot)


# --- recomputed aggregates against results/summary.json --------------------


def tally(outputs):
    cells = {s: Counter() for s in SHORT}
    for output in outputs:
        for slot in SHORT:
            verdict = output["verdicts"].get(slot)
            cells[slot][verdict] += 1
            cells[slot]["right"] += output["ok"] and verdict in (None, "correct")
    return cells


@pytest.mark.parametrize("field, name", APPROACHES.items())
def test_accuracy_and_per_slot_counts(data, summary, field, name):
    outputs = [t[field] for t in data["turns"]]
    expected = summary["approaches"][name]
    assert sum(o["jga"] for o in outputs) == expected["jga_correct"]
    assert sum(o["jga"] for o in outputs) / 399 == pytest.approx(expected["jga"], abs=1e-6)
    assert sum(not o["ok"] for o in outputs) == expected["parse_failures"]
    for slot, cell in tally(outputs).items():
        want = expected["per_slot"][SHORT_TO_SLOT[slot]]
        assert (cell["false_fill"], cell["missing"], cell["wrong"]) == (
            want["false_fill"], want["missed"], want["wrong_value"]), slot
        assert cell["right"] / 399 == pytest.approx(want["accuracy"], abs=1e-6), slot


@pytest.mark.parametrize("letter, condition", CONDITIONS.items())
def test_repeat_runs(data, summary, letter, condition):
    runs = repeated(data, letter)
    expected = summary["repeat"][condition]
    assert [sum(o["jga"] for o in run) / 200 for run in runs] == pytest.approx(expected["per_run_jga"], abs=1e-6)
    assert [sum(not o["ok"] for o in run) for run in runs] == expected["per_run_parse_failures"]
    pooled = [o for run in runs for o in run]
    cells = tally(pooled)
    for verdict, field in (("false_fill", "false_fill"), ("missing", "missed"), ("wrong", "wrong_value")):
        assert sum(c[verdict] for c in cells.values()) == expected["slot_errors"][field]
    assert sum("false_fill" in o["verdicts"].values() for o in pooled) == expected["fill"]["turns_with_fill"]
    assert Counter(o["failure"] for o in pooled if o["failure"]) == expected["parse_failure_reasons"]
    changed = sum(len({json.dumps(o["state"], sort_keys=True) for o in t["repeat"][letter]}) > 1
                  for t in data["turns"] if t["repeat"])
    assert changed == expected["turns_with_any_change"]
    raw_changed = sum(len({o["raw"] for o in t["repeat"][letter]}) > 1 for t in data["turns"] if t["repeat"])
    assert raw_changed == expected["turns_with_raw_text_change"]


def test_llm_failure_reasons(data, summary):
    reasons = Counter(t["llm"]["failure"] for t in data["turns"] if t["llm"]["failure"])
    assert reasons == summary["approaches"]["llm"]["parse_failure_reasons"]


@pytest.mark.parametrize("field, name", APPROACHES.items())
def test_kinds_reproduce_the_transition_table(data, summary, field, name):
    for kind, expected in summary["transitions"][name].items():
        n = correct = dropped = wrong = 0
        by_slot = Counter()
        for turn in data["turns"]:
            output = turn[field]
            for slot in SHORT:
                if turn["kinds"].get(slot, "never") != kind:
                    continue
                verdict = output["verdicts"].get(slot)
                n += 1
                correct += output["ok"] and verdict in (None, "correct")
                if slot in turn["gold"] and verdict == "missing":
                    dropped += 1
                    by_slot[SHORT_TO_SLOT[slot]] += 1
                wrong += slot in turn["gold"] and verdict == "wrong"
        assert (n, correct, dropped, wrong) == tuple(
            expected[k] for k in ("n", "correct", "dropped", "wrong_value")), kind
        assert by_slot == expected["dropped_by_slot"], kind


@pytest.mark.parametrize("field, name", APPROACHES.items())
def test_grounding_flag_counts(data, summary, field, name):
    outputs = [t[field] for t in data["turns"]]
    expected = summary["catcher"][name]
    assert sum(o["ok"] for o in outputs) == expected["turns_scored"]
    assert sum(len(o["state"] or {}) for o in outputs) == expected["predicted_slots"]
    assert sum(len(o["flags"]) for o in outputs) == expected["flagged"]
    for target, verdicts in (("gold_absent_fill", ("false_fill",)), ("incorrect_fill", ("false_fill", "wrong"))):
        positives = sum(v in verdicts for o in outputs for v in o["verdicts"].values())
        hits = sum(o["verdicts"].get(s) in verdicts for o in outputs for s in o["flags"])
        assert (positives, hits) == (expected[target]["positives"], expected[target]["tp"]), target


# --- tags and audit --------------------------------------------------------


def test_tag_counts_match_the_summary(data, summary):
    count = {tag["id"]: tag["count"] for tag in data["tags"]}
    assert [tag["id"] for tag in data["tags"]] == TAG_IDS
    assert all(set(tag) == {"id", "label", "description", "group", "count"} for tag in data["tags"])
    for turn in data["turns"]:
        assert turn["tags"] == [tag for tag in TAG_IDS if tag in turn["tags"]]
    assert count == {tag: sum(tag in t["tags"] for t in data["turns"]) for tag in TAG_IDS}
    assert count["llm_false_fill"] == summary["fills"]["llm"]["turns_with_fill"]
    assert count["llm_parse_failure"] == summary["approaches"]["llm"]["parse_failures"] == 12
    assert count["llm_only_correct"] + count["both_correct"] == summary["approaches"]["llm"]["jga_correct"] == 66
    assert (count["rules_only_correct"] + count["both_correct"]
            == summary["approaches"]["baseline_rules"]["jga_correct"] == 196)
    assert count["rules_error"] == 399 - 196
    assert sum(count[t] for t in ("llm_only_correct", "rules_only_correct", "both_correct", "both_wrong")) == 399
    for letter, condition, value in (("a", "A_sampled", 153), ("b", "B_greedy", 11), ("c", "C_grammar", 162)):
        assert count[f"unstable_{letter}"] == summary["repeat"][condition]["turns_with_any_change"] == value


def test_each_tag_follows_its_definition(data):
    for turn in data["turns"]:
        llm, rules, kinds = turn["llm"], turn["rules"], turn["kinds"]
        verdicts = llm["verdicts"]
        expected = {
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
            "both_wrong": not (llm["jga"] or rules["jga"]),
            "rules_error": not rules["jga"],
            "grounding_flag": bool(llm["flags"]),
            "audited": bool(turn["audit"]),
        }
        for letter in "ABC":
            runs = (turn["repeat"] or {}).get(letter, [])
            expected[f"unstable_{letter.lower()}"] = len(
                {json.dumps(o["state"], sort_keys=True) for o in runs}) > 1
        assert set(turn["tags"]) == {tag for tag, found in expected.items() if found}, turn["key"]


def test_audit_covers_all_sixty_items(data, summary):
    with (ROOT / "results" / "audit" / "fill_audit_labels.csv").open(encoding="utf-8", newline="") as handle:
        labels = {int(r["id"]): (r["label"], r["reason"]) for r in csv.DictReader(handle)}
    wanted = Counter((i["key"], i["slot"].removeprefix("hotel-"), i["value"], *labels[i["id"]])
                     for i in read_jsonl(ROOT / "results" / "audit" / "fill_audit_sample.jsonl"))
    found = Counter((t["key"], a["slot"], a["value"], a["label"], a["reason"])
                    for t in data["turns"] for a in t["audit"])
    assert found == wanted and sum(found.values()) == 60
    items = [(t["llm"], a) for t in data["turns"] for a in t["audit"]]
    assert all(o["state"][a["slot"]] == a["value"] and o["verdicts"][a["slot"]] == "false_fill" for o, a in items)
    assert Counter(a["label"] for _, a in items) == summary["audit"]["labels"]
    flagged = Counter(a["label"] for o, a in items if a["slot"] in o["flags"])
    assert flagged == summary["audit"]["grounding_check_flagged_by_label"]


# --- public surface --------------------------------------------------------


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


@pytest.fixture(scope="module")
def public_text(data):
    """Every decoded string that is published: the data and the licence copy."""
    licence = (DIST / "LICENSE.multiwoz.txt").read_text(encoding="utf-8")
    return "\n".join([*strings(data), licence])


def test_no_company_name_email_path_or_foreign_url(data, public_text):
    # The contract fixes the global's name; only the data behind it is searched here.
    assert "travolgo" not in public_text.lower()
    assert not re.search(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}", public_text)
    assert not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]|/(home|Users|mnt|tmp)/|\\Users\\|OneDrive|AppData|file://",
                         public_text)
    ours = "\n".join(strings({k: v for k, v in data.items() if k != "dialogues" and k != "turns"}))
    assert set(re.findall(r"https?://\S+", ours)) == {"https://github.com/budzianowski/multiwoz"}
    assert not re.search(r"github\.com/(?!budzianowski/multiwoz)", public_text)


def git_lines(*args):
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in done.stdout.splitlines() if line.strip()] if done.returncode == 0 else []


def private_identifiers():
    """Author names, addresses and remote of this checkout, read at run time and never written down."""
    generic = {"github", "actions", "noreply", "users", "claude", "anthropic", "dependabot", "budzianowski"}
    found = {}
    people = (git_lines("config", "user.name") + git_lines("config", "user.email")
              + git_lines("log", "--format=%an%n%ae%n%cn%n%ce"))
    for entry in people:
        entry = entry.lower()
        words = [entry] if "@" in entry else [entry, *re.split(r"[^\w]+", entry)]
        for word in words:
            if len(word) >= 4 and word not in generic and not word.startswith("noreply@"):
                found[word] = "a git author or committer"
    for url in git_lines("config", "--get-regexp", r"^remote\..*\.url$"):
        path = re.sub(r"\.git$", "", url.split()[-1].lower().rstrip("/"))
        parts = [p for p in re.split(r"[/:\\]", path) if p]
        if len(parts) >= 2:
            for word in ("/".join(parts[-2:]), parts[-2], parts[-1]):
                if len(word) >= 4 and word not in generic:
                    found[word] = "this checkout's git remote"
    return found


def test_no_author_or_repository_identifier(public_text):
    identifiers = private_identifiers()
    if not identifiers:
        pytest.skip("no git metadata to compare against")
    haystack = public_text.lower()
    sources = sorted({why for word, why in identifiers.items()
                      if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", haystack)})
    if sources:  # the matched value itself is deliberately not printed
        pytest.fail(f"published data contains an identifier from: {', '.join(sources)}")


# --- featured cases: every claim in a note ---------------------------------


@pytest.fixture(scope="module")
def case(turns, dialogues):
    def get(key):
        turn = turns[key]
        return turn, dialogues[turn["dialogue"]][: turn["upto"]]
    return get


def state_of(output):
    return json.dumps(output["state"], sort_keys=True)


def test_featured_list(data, turns):
    featured = data["featured"]
    assert [(f["key"], f["view"]) for f in featured] == [
        ("SNG01884.json#6", "compare"), ("SNG0866.json#6", "compare"), ("SNG0768.json#6", "compare"),
        ("SNG01290.json#6", "compare"), ("SNG0775.json#0", "seeds"), ("SNG0933.json#0", "seeds")]
    for item in featured:
        assert set(item) == {"key", "title", "note", "view", "slot"} and item["slot"] in SHORT
        assert item["view"] == "compare" or turns[item["key"]]["repeat"]


def test_featured_forgetting(case, turns):
    turn, history = case("SNG01884.json#6")
    llm, rules = turn["llm"], turn["rules"]
    earlier = turns["SNG01884.json#4"]
    assert history[-1]["text"] == "That's all I need, thank you!"
    assert llm["state"] == {"bookday": "wednesday", "bookpeople": "1", "bookstay": "5"}
    assert turn["repeat"]["A"][0] == llm
    assert 0 < sum("area" in o["state"] for o in turn["repeat"]["A"][1:]) < 4
    assert earlier["user_turn"] == turn["user_turn"] - 1
    assert {"area", "internet", "stars", "type"} <= set(earlier["llm"]["state"])
    assert earlier["llm"]["verdicts"]["type"] == "false_fill" and "type" not in turn["gold"]
    assert all(earlier["llm"]["verdicts"][s] == "correct" for s in ("area", "internet", "stars"))
    assert non_correct(llm) == dict.fromkeys(
        ["area", "pricerange", "stars", "parking", "internet", "name"], "missing")
    assert turn["gold"]["pricerange"] == ["dontcare"] and turn["gold"]["name"] == ["allenbell"]
    assert turn["kinds"]["name"] == "new" and "booked at allenbell" in history[-2]["text"]
    assert non_correct(rules) == {"pricerange": "missing", "type": "false_fill"}
    assert rules["state"]["type"] == "hotel" and len(rules["state"]) > len(llm["state"])


def test_featured_invented_dontcare(case):
    turn, history = case("SNG0866.json#6")
    llm = turn["llm"]
    said = " ".join(u["text"] for u in history).lower()
    assert not re.search(r"\b(people|persons?|guests?(?! ?house)|adults?|party|myself|just me|us|we|couple|family)\b", said)
    assert "bookpeople" not in turn["gold"]
    for slot in ("bookday", "bookpeople", "bookstay"):
        assert llm["state"][slot] == "dontcare" and llm["verdicts"][slot] == "false_fill"
    assert llm["flags"] == ["bookday", "bookpeople", "bookstay"]
    assert [(a["slot"], a["label"]) for a in turn["audit"]] == [("bookpeople", "unsupported")]


def test_featured_offered_attribute(case):
    turn, history = case("SNG0768.json#6")
    llm = turn["llm"]
    offer, reply = history[-2]["text"], history[-1]["text"]
    assert all(part in offer for part in ("University Arms Hotel", "internet and parking", "expensive"))
    assert reply.startswith("That will be fine") and "Saturday" in reply
    assert not any(re.search(r"internet|wi-?fi", u["text"], re.I) for u in history if u["speaker"] == "USER")
    assert "internet" not in turn["gold"]
    assert llm["state"]["internet"] == "yes" and llm["verdicts"]["internet"] == "false_fill"
    assert "internet" not in llm["flags"]
    # The acceptance is what grounds it: without it the same value would be flagged.
    assert accepts(clean(reply)) and is_grounded(history, "hotel-internet", "yes")
    unaccepted = [*history[:-1], {"speaker": "USER", "text": "Can you tell me more?"}]
    assert not is_grounded(unaccepted, "hotel-internet", "yes")
    assert [(a["slot"], a["label"]) for a in turn["audit"]] == [("internet", "unsupported")]


def test_featured_missed_correction(case):
    turn, history = case("SNG01290.json#6")
    llm, rules = turn["llm"], turn["rules"]
    assert history[-1]["text"] == "Perhaps starting sunday instead?"
    assert "can't accommodate" in history[-2]["text"] and "starting from monday" in history[-3]["text"]
    assert turn["kinds"]["bookday"] == "changed" and turn["gold"]["bookday"] == ["sunday"]
    assert llm["state"]["bookday"] == "monday" and llm["verdicts"]["bookday"] == "wrong"
    assert rules["verdicts"]["bookday"] == "correct"
    assert non_correct(rules) == {"type": "missing", "internet": "wrong"}
    assert not llm["jga"] and not rules["jga"] and "llm_missed_correction" in turn["tags"]


def test_featured_sampling_adds_a_price(case):
    turn, history = case("SNG0775.json#0")
    assert history == [{"speaker": "USER", "text": "Do you know of any 3 star hotels to stay in?"}]
    assert turn["gold"] == {"stars": ["3"]}
    greedy, sampled = turn["repeat"]["B"], turn["repeat"]["A"]
    assert all(o["state"] == {"stars": "3"} and o["jga"] for o in greedy)
    assert Counter(state_of(o) for o in sampled) == {
        json.dumps({"stars": "3"}): 3,
        json.dumps({"pricerange": "cheap", "stars": "3"}, sort_keys=True): 1,
        json.dumps({"pricerange": "cheap", "stars": "3", "type": "hotel"}, sort_keys=True): 1}
    assert sum(o["jga"] for o in sampled) == 3
    assert "unstable_a" in turn["tags"] and "unstable_b" not in turn["tags"]


def test_featured_grammar_loses_parking(case):
    turn, history = case("SNG0933.json#0")
    assert len(history) == 1 and "free wifi and free parking" in history[0]["text"]
    free = turn["repeat"]["A"] + turn["repeat"]["B"]
    assert len(free) == 10 and all(o["jga"] for o in free)
    assert all(0 <= o["raw"].index('"internet"') < o["raw"].index('"parking"') for o in free)
    assert SHORT.index("parking") < SHORT.index("internet")  # the grammar's only order
    for output in turn["repeat"]["C"]:
        assert output["raw"].startswith('{"internet":') and output["verdicts"]["parking"] == "missing"
        for slot in ("bookpeople", "bookstay"):
            assert output["state"][slot] == "dontcare" and output["verdicts"][slot] == "false_fill"
