"""Rebuild every reported number from the saved predictions (no model needed)."""

import csv
import json
import random
import statistics
from datetime import datetime
from pathlib import Path

from . import baseline
from . import experiment as E
from .analysis import gold_absent_fill, repeat_variation
from .data import read_jsonl
from .grounding import evaluate_catcher, flag_fills
from .llm import config_hash, file_sha256, prompt_fingerprint, text_sha256
from .normalize import normalize_state
from .prompt import parse_lenient, parse_output
from .schema import SLOTS
from .score import evaluate, gold_present, gold_values, ratio, score_turn

BOOTSTRAP_REPS = 4000
BOOTSTRAP_SEED = 12345

# Test dialogues whose utterances also appear, up to case/punctuation, in train
# (found by the methodology review, docs/methodology_review.md).
TRAIN_DUPLICATES = ("PMUL1853.json", "PMUL1804.json")

# Cost assumptions. Nothing below was metered at the wall.
COST = {
    "assumed_date": "2026-12-05",
    "api_charge_usd": 0.0,
    "electricity_usd_per_kwh": 0.15,
    "assumed_rest_of_system_w_llm": 35.0,
    "assumed_system_w_baseline": 45.0,
}


def quantile(values: list, q: float) -> float:
    """Linear-interpolation quantile (the numpy default)."""
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def latency_summary(rows: list) -> dict:
    values = [row["latency_s"] for row in rows]
    return {"n": len(values), "median_s": statistics.median(values),
            "p95_s": quantile(values, 0.95), "mean_s": statistics.fmean(values),
            "total_s": sum(values)}


def dialogue_bootstrap(turns: list, score: dict) -> dict:
    """Mean of a per-turn score with a 95% interval from resampling whole dialogues."""
    groups = {}
    for turn in turns:
        total, count = groups.get(turn["dialogue_id"], (0.0, 0))
        groups[turn["dialogue_id"]] = (total + score[turn["key"]], count + 1)
    clusters = [groups[name] for name in sorted(groups)]
    rng = random.Random(BOOTSTRAP_SEED)
    means = []
    for _ in range(BOOTSTRAP_REPS):
        picked = rng.choices(clusters, k=len(clusters))
        means.append(sum(c[0] for c in picked) / sum(c[1] for c in picked))
    return {"estimate": sum(c[0] for c in clusters) / sum(c[1] for c in clusters),
            "ci95": [quantile(means, 0.025), quantile(means, 0.975)],
            "dialogues": len(clusters), "turns": len(turns)}


def jga_flags(turns: list, preds: dict) -> dict:
    return {t["key"]: float(all(score_turn(preds[t["key"]], t["gold"]).values())) for t in turns}


def classify_failure(row: dict) -> str | None:
    """Why the strict parser rejected an output (None if it accepted it)."""
    if parse_output(row["raw"]) is not None:
        return None
    if row.get("finish_reason") == "length":
        return "hit token limit"
    text = row["raw"].strip()
    duplicates = []

    def hook(pairs):
        keys = [key for key, _ in pairs]
        duplicates.extend(key for key in set(keys) if keys.count(key) > 1)
        return dict(pairs)

    try:
        data = json.loads(text, object_pairs_hook=hook)
    except json.JSONDecodeError:
        return "not a single JSON value"
    if not isinstance(data, dict):
        return "not an object"
    if duplicates:
        return "duplicate key"
    if any(isinstance(value, (dict, list)) for value in data.values()):
        return "nested value"
    return "unknown key"


def load_llm_runs(root: Path, turns: dict, sample: list) -> dict:
    """Load all 15 runs and prove they are complete and match the current code."""
    data_sha = file_sha256(root / "data" / "eval" / "test_hotel.jsonl")
    runs = {}
    for condition, run, seed in E.run_plan():
        name = f"{condition}_run{run}"
        saved = json.loads((root / "results" / "configs" / f"{name}.json").read_text(encoding="utf-8"))
        digest = saved.pop("config_hash")
        if config_hash(saved) != digest:
            raise ValueError(f"{name}: config file does not match its hash")
        if saved["prompt_sha256"] != prompt_fingerprint():
            raise ValueError(f"{name}: predictions are stale, the prompt has changed")
        if saved["eval_data_sha256"] != data_sha:
            raise ValueError(f"{name}: predictions are stale, the evaluation data has changed")
        sampling = E.sampling_for(condition, seed)
        sampling.pop("grammar", None)
        if saved["sampling"] != sampling or saved["seed"] != seed:
            raise ValueError(f"{name}: sampling settings differ from the experiment plan")
        grammar = E.sampling_for(condition, seed).get("grammar")
        pins = {"grammar_sha256": text_sha256(grammar) if grammar else None, "model": E.MODEL,
                "runtime": E.RUNTIME, "server_args": E.SERVER_ARGS}
        for field, expected in pins.items():
            if saved[field] != expected:
                raise ValueError(f"{name}: predictions are stale, {field} has changed")
        rows = read_jsonl(root / "results" / "predictions" / f"{name}.jsonl")
        keys = E.keys_for(condition, run, list(turns), sample)
        by_key = {row["key"]: row for row in rows}
        if len(by_key) != len(rows) or set(by_key) != set(keys):
            raise ValueError(f"{name}: expected {len(keys)} unique turns, found {len(rows)} rows")
        for row in rows:
            if row["config_hash"] != digest or row["seed"] != seed:
                raise ValueError(f"{name}: row {row['key']} belongs to another configuration")
            if parse_output(row["raw"]) != row["parsed"]:
                raise ValueError(f"{name}: parser no longer reproduces the saved parse of {row['key']}")
        runs[(condition, run)] = by_key
    return runs


def load_baseline(root: Path, turns: dict) -> dict:
    rows = read_jsonl(root / "results" / "predictions" / "baseline_rules.jsonl")
    by_key = {row["key"]: row for row in rows}
    if len(by_key) != len(rows) or set(by_key) != set(turns):
        raise ValueError("baseline predictions are incomplete")
    for key, row in by_key.items():
        if baseline.predict(turns[key]["history"]) != row["parsed"]:
            raise ValueError(f"baseline code no longer reproduces its saved prediction for {key}")
    return by_key


def preds_of(rows: dict, keys=None) -> dict:
    return {k: rows[k]["parsed"] for k in (rows if keys is None else keys)}


def approach_summary(turns: list, preds: dict) -> dict:
    metrics = evaluate(turns, preds)
    metrics["jga_ci"] = dialogue_bootstrap(turns, jga_flags(turns, preds))
    clean = [t for t in turns if t["dialogue_id"] not in TRAIN_DUPLICATES]
    metrics["jga_excluding_train_duplicates"] = evaluate(clean, {t["key"]: preds[t["key"]] for t in clean})["jga"]
    metrics["excluded_duplicate_turns"] = len(turns) - len(clean)
    return metrics


def previous_gold(turns: list) -> dict:
    ordered = sorted(turns, key=lambda t: (t["dialogue_id"], t["turn_id"]))
    before, last = {}, {}
    for turn in ordered:
        before[turn["key"]] = last.get(turn["dialogue_id"], {})
        last[turn["dialogue_id"]] = turn["gold"]
    return before


def transitions(turns: list, preds: dict) -> dict:
    """Slot accuracy by what gold did at this turn: new, carried, changed, removed."""
    before = previous_gold(turns)
    table = {name: {"n": 0, "correct": 0, "dropped": 0, "wrong_value": 0, "dropped_by_slot": {}}
             for name in ("new", "carried", "changed", "removed", "never")}
    for turn in turns:
        pred = preds[turn["key"]]
        correct = score_turn(pred, turn["gold"])
        state = None if pred is None else normalize_state(pred)
        for slot in SLOTS:
            now, was = gold_present(turn["gold"], slot), gold_present(before[turn["key"]], slot)
            if now and not was:
                kind = "new"
            elif now:
                same = gold_values(turn["gold"], slot) & gold_values(before[turn["key"]], slot)
                kind = "carried" if same else "changed"
            else:
                kind = "removed" if was else "never"
            cell = table[kind]
            cell["n"] += 1
            cell["correct"] += correct[slot]
            if state is not None and not correct[slot] and now:
                cell["dropped" if slot not in state else "wrong_value"] += 1
                if slot not in state:
                    cell["dropped_by_slot"][slot] = cell["dropped_by_slot"].get(slot, 0) + 1
    for cell in table.values():
        cell["accuracy"] = ratio(cell["correct"], cell["n"])
    return table


def depth_breakdown(turns: list, preds: dict) -> dict:
    """Joint goal accuracy by position of the user turn within its dialogue."""
    flags = jga_flags(turns, preds)
    buckets = {"user turn 1": [], "user turns 2-3": [], "user turns 4-5": [], "user turns 6+": []}
    for turn in turns:
        number = sum(h["speaker"] == "USER" for h in turn["history"])
        name = ("user turn 1" if number == 1 else "user turns 2-3" if number <= 3
                else "user turns 4-5" if number <= 5 else "user turns 6+")
        buckets[name].append(flags[turn["key"]])
    return {name: {"n": len(v), "jga": ratio(sum(v), len(v))} for name, v in buckets.items()}


def fill_summary(turns: list, preds_list: list) -> dict:
    """Gold-absent fills pooled over one or more runs of the same turns."""
    totals = dict.fromkeys(["fills", "absent_opportunities", "predicted_slots", "turns_with_fill",
                            "turns_scored", "parse_failures_excluded"], 0)
    per_slot = {slot: {"fills": 0, "absent_opportunities": 0} for slot in SLOTS}
    type_predicted = 0
    for preds in preds_list:
        report = gold_absent_fill(turns, preds)
        for key in totals:
            totals[key] += report[key]
        for slot in SLOTS:
            per_slot[slot]["fills"] += report["per_slot"][slot]["fills"]
            per_slot[slot]["absent_opportunities"] += report["per_slot"][slot]["absent_opportunities"]
        type_predicted += sum("hotel-type" in normalize_state(p) for p in preds.values() if p is not None)
    for cell in per_slot.values():
        cell["rate"] = ratio(cell["fills"], cell["absent_opportunities"])
    without = {
        "fills": totals["fills"] - per_slot["hotel-type"]["fills"],
        "absent_opportunities": totals["absent_opportunities"] - per_slot["hotel-type"]["absent_opportunities"],
        "predicted_slots": totals["predicted_slots"] - type_predicted,
    }
    for block in (totals, without):
        block["rate_per_absent_opportunity"] = ratio(block["fills"], block["absent_opportunities"])
        block["share_of_predicted_slots"] = ratio(block["fills"], block["predicted_slots"])
    totals["turn_rate"] = ratio(totals["turns_with_fill"], totals["turns_scored"])
    return {**totals, "per_slot": per_slot, "without_type": without}


def filtered(turns: list, preds: dict) -> dict:
    """Effect of silently deleting every slot the grounding check flags."""
    out = {}
    for turn in turns:
        pred = preds[turn["key"]]
        if pred is None:
            out[turn["key"]] = None
            continue
        flagged = set(flag_fills(turn["history"], pred))
        out[turn["key"]] = {s: v for s, v in normalize_state(pred).items() if s not in flagged}
    return out


def catcher_summary(turns: list, preds: dict) -> dict:
    report = evaluate_catcher(turns, preds)
    after = filtered(turns, preds)
    before_metrics, after_metrics = evaluate(turns, preds), evaluate(turns, after)
    fill_before, fill_after = gold_absent_fill(turns, preds), gold_absent_fill(turns, after)
    removed_correct = report["flagged"] - report["incorrect_fill"]["tp"]
    report["if_flagged_slots_were_deleted"] = {
        "jga_before": before_metrics["jga"], "jga_after": after_metrics["jga"],
        "mean_slot_accuracy_before": before_metrics["mean_slot_accuracy"],
        "mean_slot_accuracy_after": after_metrics["mean_slot_accuracy"],
        "gold_absent_fills_before": fill_before["fills"], "gold_absent_fills_after": fill_after["fills"],
        "correct_values_deleted": removed_correct,
    }
    return report


def error_totals(turns: list, runs: list) -> dict:
    """False fills, misses and wrong values summed over runs (parsed turns only)."""
    totals = dict.fromkeys(["false_fill", "missed", "wrong_value", "predicted_slots", "parsed_outputs"], 0)
    for preds in runs:
        metrics = evaluate(turns, preds)
        for kind in ("false_fill", "missed", "wrong_value"):
            totals[kind] += sum(cell[kind] for cell in metrics["per_slot"].values())
        parsed = [normalize_state(p) for p in preds.values() if p is not None]
        totals["predicted_slots"] += sum(map(len, parsed))
        totals["parsed_outputs"] += len(parsed)
    totals["predicted_slots_per_output"] = ratio(totals["predicted_slots"], totals["parsed_outputs"])
    return totals


def key_order(turns: list, runs: list) -> dict:
    """Post-hoc: how often free-text output uses a key order the grammar forbids."""
    flags = []
    for run in runs:
        for turn in turns:
            # Re-parse the raw text: saved rows are written with sorted keys.
            state = parse_output(run[turn["key"]]["raw"])
            if state is None:
                continue
            written = [SLOTS.index(slot) for slot in state]
            flags.append(written != sorted(written))
    return {"parsed_outputs": len(flags), "not_in_grammar_order": sum(flags),
            "share_not_in_grammar_order": ratio(sum(flags), len(flags))}


def grammar_order_diagnostic(turns: list, free_runs: list, grammar_runs: list) -> dict:
    """Post-hoc, not pre-registered: split turns by whether the free-text output of
    the same run used a key order that the fixed-order grammar cannot produce."""
    cells = {name: dict.fromkeys(["outputs", "free_correct", "grammar_correct", "free_missed",
                                  "grammar_missed"], 0)
             for name in ("free_output_in_grammar_order", "free_output_out_of_grammar_order")}
    for free, constrained in zip(free_runs, grammar_runs):
        for turn in turns:
            a, c = free[turn["key"]], constrained[turn["key"]]
            state = parse_output(a["raw"])
            if state is None:
                continue
            written = [SLOTS.index(slot) for slot in state]
            cell = cells["free_output_out_of_grammar_order" if written != sorted(written)
                         else "free_output_in_grammar_order"]
            cell["outputs"] += 1
            for prefix, row in (("free", a), ("grammar", c)):
                correct = score_turn(row["parsed"], turn["gold"])
                cell[f"{prefix}_correct"] += all(correct.values())
                predicted = None if row["parsed"] is None else normalize_state(row["parsed"])
                cell[f"{prefix}_missed"] += sum(
                    predicted is None or slot not in predicted
                    for slot in SLOTS if gold_present(turn["gold"], slot))
    for cell in cells.values():
        cell["free_jga"] = ratio(cell["free_correct"], cell["outputs"])
        cell["grammar_jga"] = ratio(cell["grammar_correct"], cell["outputs"])
    return cells


def cache_diagnostic(turns: list, runs: list) -> dict:
    """Post-hoc: do outputs change only where prompt-cache reuse differed between runs?"""
    cells = {name: {"turns": 0, "raw_text_changed": 0}
             for name in ("same_cache_reuse_in_all_runs", "cache_reuse_differed")}
    for turn in turns:
        evaluated = {run[turn["key"]]["prompt_tokens_evaluated"] for run in runs}
        cell = cells["same_cache_reuse_in_all_runs" if len(evaluated) == 1 else "cache_reuse_differed"]
        cell["turns"] += 1
        cell["raw_text_changed"] += len({run[turn["key"]]["raw"] for run in runs}) > 1
    return cells


def repeat_summary(turns: list, runs: list) -> dict:
    """Variation and accuracy of one condition's five runs on the 200 turns."""
    strict = [preds_of(r, [t["key"] for t in turns]) for r in runs]
    report = repeat_variation(strict, turns)
    jgas = report["per_run_jga"]
    report["jga_mean"], report["jga_min"], report["jga_max"] = statistics.fmean(jgas), min(jgas), max(jgas)
    report["turns_with_raw_text_change"] = sum(len({r[t["key"]]["raw"] for r in runs}) > 1 for t in turns)
    report["raw_text_change_fraction"] = ratio(report["turns_with_raw_text_change"], len(turns))
    parsed = [t for t in turns if all(run[t["key"]] is not None for run in strict)]
    subset = repeat_variation([{t["key"]: run[t["key"]] for t in parsed} for run in strict], parsed)
    report["parsed_in_all_runs"] = {key: subset[key] for key in
                                    ("n_turns", "turns_with_any_change", "any_change_fraction",
                                     "pairwise_disagreement")}
    lenient = [{t["key"]: parse_lenient(r[t["key"]]["raw"]) for t in turns} for r in runs]
    relaxed = repeat_variation(lenient, turns)
    report["lenient_parser"] = {key: relaxed[key] for key in
                                ("turns_with_any_change", "any_change_fraction", "pairwise_disagreement",
                                 "per_run_jga", "per_run_parse_failures")}
    report["lenient_parser"]["jga_mean"] = statistics.fmean(relaxed["per_run_jga"])
    failures = {}
    for run in runs:
        for turn in turns:
            reason = classify_failure(run[turn["key"]])
            if reason:
                failures[reason] = failures.get(reason, 0) + 1
    report["parse_failure_reasons"] = failures
    report["slot_errors"] = error_totals(turns, strict)
    report["key_order"] = key_order(turns, runs)
    rows = [run[t["key"]] for run in runs for t in turns]
    report["latency"] = latency_summary(rows)
    report["completion_tokens_mean"] = statistics.fmean(r["completion_tokens"] for r in rows)
    return report


def power_summary(root: Path, rows: list) -> dict:
    """Mean GPU board power while predictions were being made."""
    path = root / "results" / "power_samples.csv"
    if not path.exists():
        return {"samples": 0}
    stamp = lambda text: datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    first = min(stamp(r["finished_at"]) for r in rows)
    last = max(stamp(r["finished_at"]) for r in rows)
    with path.open(encoding="utf-8") as handle:
        samples = []
        for row in csv.DictReader(handle):
            try:
                if first <= stamp(row["utc"]) <= last:
                    samples.append((float(row["power_w"]), float(row["memory_mib"])))
            except (ValueError, TypeError):
                continue
    if not samples:
        return {"samples": 0}
    return {"samples": len(samples), "gpu_power_mean_w": statistics.fmean(s[0] for s in samples),
            "gpu_memory_max_mib": max(s[1] for s in samples)}


def cost_per_turn(latency: dict, watts: float) -> dict:
    kwh = watts * latency["mean_s"] / 3600 / 1000
    return {"assumed_total_w": watts, "energy_wh_per_turn": kwh * 1000,
            "estimated_electricity_usd_per_turn": kwh * COST["electricity_usd_per_kwh"],
            "estimated_electricity_usd_per_million_turns": kwh * COST["electricity_usd_per_kwh"] * 1e6,
            "api_charge_usd_per_turn": COST["api_charge_usd"]}


def audit_summary(root: Path, fills: dict) -> dict | None:
    """Combine the hand labels of the sampled gold-absent fills with the totals."""
    folder = root / "results" / "audit"
    labels_path = folder / "fill_audit_labels.csv"
    if not labels_path.exists():
        return None
    sample = read_jsonl(folder / "fill_audit_sample.jsonl")
    with labels_path.open(encoding="utf-8", newline="") as handle:
        labels = {int(row["id"]): row for row in csv.DictReader(handle)}
    if set(labels) != {item["id"] for item in sample}:
        raise ValueError("audit labels do not match the audit sample")
    allowed = ("unsupported", "supported_label_gap", "debatable")
    counts = dict.fromkeys(allowed, 0)
    flagged = {name: 0 for name in allowed}
    by_type = {}
    turns = {t["key"]: t for t in read_jsonl(root / "data" / "eval" / "test_hotel.jsonl")}
    answers = {row["key"]: normalize_state(row["parsed"] or {})
               for row in read_jsonl(root / "results" / "predictions" / "A_sampled_run1.jsonl")}
    for item in sample:
        if answers[item["key"]].get(item["slot"]) != item["value"]:
            raise ValueError("the audit sample was drawn from different predictions; remove results/audit/")
        label = labels[item["id"]]["label"]
        if label not in allowed:
            raise ValueError(f"unknown audit label {label!r}")
        counts[label] += 1
        is_flagged = item["slot"] in flag_fills(turns[item["key"]]["history"], {item["slot"]: item["value"]})
        flagged[label] += is_flagged
        reason = labels[item["id"]]["reason"]
        by_type[reason] = by_type.get(reason, 0) + 1
    n = len(sample)
    share = counts["unsupported"] / n
    z = 1.959964
    centre = (share + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((share * (1 - share) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    total_flagged = sum(flagged.values())
    return {
        "sampled": n, "population_gold_absent_fills": fills["fills"], "labels": counts,
        "reasons": dict(sorted(by_type.items())),
        "unsupported_share_of_fills": share, "unsupported_share_wilson95": [centre - half, centre + half],
        "estimated_unsupported_fills": share * fills["fills"],
        "estimated_unsupported_rate_per_absent_opportunity": share * fills["fills"] / fills["absent_opportunities"],
        "estimated_unsupported_share_of_predicted_slots": share * fills["fills"] / fills["predicted_slots"],
        "grounding_check_flagged_by_label": flagged,
        "grounding_check_recall_on_unsupported": ratio(flagged["unsupported"], counts["unsupported"]),
        "grounding_check_precision_for_unsupported_within_sample": ratio(flagged["unsupported"], total_flagged),
    }


def summarize(root: Path) -> dict:
    root = Path(root)
    turn_list = read_jsonl(root / "data" / "eval" / "test_hotel.jsonl")
    turns = {t["key"]: t for t in turn_list}
    sample = json.loads((root / "data" / "eval" / "repeat_sample_200.json").read_text(encoding="utf-8"))["keys"]
    sample_turns = [turns[k] for k in sample]
    runs = load_llm_runs(root, turns, sample)
    base = load_baseline(root, turns)

    base_preds = preds_of(base)
    llm_rows = runs[E.FULL_RUN]
    llm_preds = preds_of(llm_rows)
    empty = {k: {} for k in turns}
    all_rows = [row for run in runs.values() for row in run.values()]
    power = power_summary(root, all_rows)
    llm_watts = power.get("gpu_power_mean_w", 50.0) + COST["assumed_rest_of_system_w_llm"]

    approaches = {
        "always_empty": evaluate(turn_list, empty),
        "baseline_rules": approach_summary(turn_list, base_preds),
        "llm": approach_summary(turn_list, llm_preds),
    }
    approaches["baseline_rules"]["latency"] = latency_summary(list(base.values()))
    approaches["baseline_rules"]["cost"] = cost_per_turn(approaches["baseline_rules"]["latency"],
                                                         COST["assumed_system_w_baseline"])
    approaches["llm"]["latency"] = latency_summary(list(llm_rows.values()))
    approaches["llm"]["cost"] = cost_per_turn(approaches["llm"]["latency"], llm_watts)
    approaches["llm"]["tokens"] = {
        name: statistics.fmean(r[name] for r in llm_rows.values())
        for name in ("prompt_tokens", "prompt_tokens_evaluated", "completion_tokens")
    }
    approaches["llm"]["parse_failure_reasons"] = {}
    for row in llm_rows.values():
        reason = classify_failure(row)
        if reason:
            bucket = approaches["llm"]["parse_failure_reasons"]
            bucket[reason] = bucket.get(reason, 0) + 1
    lenient = {k: parse_lenient(r["raw"]) for k, r in llm_rows.items()}
    approaches["llm"]["lenient_parser_jga"] = evaluate(turn_list, lenient)["jga"]

    flags_llm, flags_base = jga_flags(turn_list, llm_preds), jga_flags(turn_list, base_preds)
    paired = dialogue_bootstrap(turn_list, {k: flags_llm[k] - flags_base[k] for k in turns})

    repeat, mean_flags = {}, {}
    for condition in E.CONDITIONS:
        condition_runs = [runs[(condition, run)] for run in range(1, len(E.SEEDS) + 1)]
        repeat[condition] = repeat_summary(sample_turns, condition_runs)
        per_run = [jga_flags(sample_turns, preds_of(r, sample)) for r in condition_runs]
        mean_flags[condition] = {k: statistics.fmean(f[k] for f in per_run) for k in sample}
        repeat[condition]["fill"] = fill_summary(sample_turns, [preds_of(r, sample) for r in condition_runs])
    interventions = {
        f"{condition}_minus_A_sampled_jga": dialogue_bootstrap(
            sample_turns, {k: mean_flags[condition][k] - mean_flags["A_sampled"][k] for k in sample})
        for condition in E.CONDITIONS if condition != "A_sampled"
    }
    for condition in repeat:
        repeat[condition]["baseline_jga_on_sample"] = evaluate(sample_turns, {k: base_preds[k] for k in sample})["jga"]

    order_diagnostic = grammar_order_diagnostic(
        sample_turns,
        [runs[("A_sampled", run)] for run in range(1, len(E.SEEDS) + 1)],
        [runs[("C_grammar", run)] for run in range(1, len(E.SEEDS) + 1)])

    fills = {"llm": fill_summary(turn_list, [llm_preds]),
             "baseline_rules": fill_summary(turn_list, [base_preds])}
    return {
        "data": {"test_dialogues": len({t["dialogue_id"] for t in turn_list}), "test_user_turns": len(turn_list),
                 "empty_gold_turns": sum(not t["gold"] for t in turn_list),
                 "repeat_sample_turns": len(sample),
                 "repeat_sample_dialogues": len({turns[k]["dialogue_id"] for k in sample})},
        "model": E.MODEL, "runtime": E.RUNTIME,
        "llm_predictions": len(all_rows),
        "run_ids": sorted({r["run_id"] for r in all_rows}),
        "run_window_utc": [min(r["finished_at"] for r in all_rows), max(r["finished_at"] for r in all_rows)],
        "summed_request_latency_min": sum(r["latency_s"] for r in all_rows) / 60,
        "power": power, "cost_assumptions": COST,
        "approaches": approaches,
        "llm_minus_baseline_jga": paired,
        "repeat": repeat,
        "interventions": interventions,
        "grammar_order_diagnostic": order_diagnostic,
        "greedy_cache_diagnostic": cache_diagnostic(
            sample_turns, [runs[("B_greedy", run)] for run in range(1, len(E.SEEDS) + 1)]),
        "fills": fills,
        "catcher": {"llm": catcher_summary(turn_list, llm_preds),
                    "baseline_rules": catcher_summary(turn_list, base_preds)},
        "transitions": {"llm": transitions(turn_list, llm_preds),
                        "baseline_rules": transitions(turn_list, base_preds)},
        "by_depth": {"llm": depth_breakdown(turn_list, llm_preds),
                     "baseline_rules": depth_breakdown(turn_list, base_preds)},
        "audit": audit_summary(root, fills["llm"]),
    }


def rounded(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    return value
