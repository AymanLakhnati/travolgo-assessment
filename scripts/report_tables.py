"""The report's tables, booktabs style, built from the replayed summary."""

from report_format import interval, latency, num, pct, short, usd
from report_layout import COLUMN, NOTE, WIDTH, Block, booktabs, caption, para
from travolgo.schema import SLOTS


def overall(s, number: int) -> Block:
    base, llm, empty = (s["approaches"][k] for k in ("baseline_rules", "llm", "always_empty"))
    n = s["data"]["test_user_turns"]
    rows = [["System", "Joint goal\naccuracy, %", "95% CI", "Turns\ncorrect", "Mean slot\naccuracy, %",
             "Parse\nfails", "Latency\nmedian / p95", "Assumed\npower", "Energy\nper turn",
             "Electricity\nper 1M turns", "API\ncharge"]]
    rows.append(["Always empty (reference)", num(empty["jga"]), "–", f"{empty['jga_correct']}/{n}",
                 num(empty["mean_slot_accuracy"]), empty["parse_failures"], "–", "–", "–", "–", "–"])
    for name, m in (("Rules baseline", base), ("LLM (condition A, run 1)", llm)):
        cost = m["cost"]
        energy = cost["energy_wh_per_turn"] * 1000
        rows.append([name, num(m["jga"]), interval(m["jga_ci"]["ci95"]), f"{m['jga_correct']}/{n}",
                     num(m["mean_slot_accuracy"]), m["parse_failures"], latency(m["latency"]),
                     f"{cost['assumed_total_w']:.0f} W", f"{energy:.3f} mWh" if energy < 1 else f"{energy:.1f} mWh",
                     usd(cost["estimated_electricity_usd_per_million_turns"]),
                     f"${cost['api_charge_usd_per_turn']:.0f}"])
    cost, power, tokens = s["cost_assumptions"], s["power"], llm["tokens"]
    note = (f"Latency is per turn, one at a time (LLM: client-side), n = {n}. Cost is estimated, not metered: mean GPU "
            f"board power {power['gpu_power_mean_w']:.1f} W (sampled, {power['samples']} samples) plus an assumed "
            f"{cost['assumed_rest_of_system_w_llm']:.0f} W for the rest of the laptop; "
            f"{cost['assumed_system_w_baseline']:.0f} W assumed in total for the rules; "
            f"${cost['electricity_usd_per_kwh']:.2f}/kWh assumed on {cost['assumed_date']}. Scope: one Windows "
            "laptop (Ryzen 5 4600H, GTX 1650 Ti 4 GB), excluding hardware, idle time and engineering. Mean LLM "
            f"tokens per turn: {tokens['prompt_tokens']:.0f} prompt ({tokens['prompt_tokens_evaluated']:.0f} "
            f"evaluated, the rest cached) and {tokens['completion_tokens']:.0f} output.")
    return Block(
        caption(f"Table {number}", f"Overall results on all {n} test turns. Intervals resample whole dialogues."),
        booktabs(rows, [93, 43, 50, 35, 44, 24, 66, 37, 43, 49, 29], WIDTH, pad=2.0),
        para(note, NOTE))


def per_slot(s, number: int) -> Block:
    base, llm = s["approaches"]["baseline_rules"], s["approaches"]["llm"]
    n = s["data"]["test_user_turns"]
    rows = [["", "Gold", "Rules baseline", "", "", "", "", "LLM (condition A, run 1)", "", "", "", ""],
            ["Slot", "present", "all turns", "present", "fill", "miss", "wrong",
             "all turns", "present", "fill", "miss", "wrong"]]
    totals = {"support": 0, "r": [0, 0, 0], "m": [0, 0, 0]}
    kinds = ("false_fill", "missed", "wrong_value")
    for slot in SLOTS:
        r, m = base["per_slot"][slot], llm["per_slot"][slot]
        totals["support"] += r["support"]
        for key, cell in (("r", r), ("m", m)):
            totals[key] = [total + cell[kind] for total, kind in zip(totals[key], kinds)]
        rows.append([short(slot), r["support"], num(r["accuracy"]), num(r["active_accuracy"]),
                     *(r[k] for k in kinds), num(m["accuracy"]), num(m["active_accuracy"]), *(m[k] for k in kinds)])
    rows.append(["All ten slots", totals["support"], num(base["mean_slot_accuracy"]), "–", *totals["r"],
                 num(llm["mean_slot_accuracy"]), "–", *totals["m"]])
    return Block(
        caption(f"Table {number}", f"Per-slot results, all {n} turns. Accuracy (%) over <i>all turns</i> "
                "(correct absences count) and where gold has the slot <i>present</i>. <i>Fill</i>: predicted "
                "though gold is empty; <i>miss</i>: empty though gold has a value; <i>wrong</i>: other value. "
                "Parse failures count as wrong in both accuracies but in none of the counts."),
        booktabs(rows, [64, 36, 45, 41, 30, 30, 32, 45, 41, 30, 30, 32], WIDTH, header_rows=2,
                 spans=((0, 2, 6), (0, 7, 11)), rules_after=(len(rows) - 2,)))


def transitions(s, number: int) -> Block:
    base, llm = s["transitions"]["baseline_rules"], s["transitions"]["llm"]
    rows = [["", "", "Rules", "", "LLM", ""],
            ["Gold at this turn", "Slots", "right, %", "drop/wrong", "right, %", "drop/wrong"]]
    for label, kind in (("newly present", "new"), ("carried over", "carried"), ("changed (correction)", "changed"),
                        ("removed", "removed"), ("absent before and now", "never")):
        r, m = base[kind], llm[kind]
        lost = lambda cell: "–" if kind in ("removed", "never") else f"{cell['dropped']} / {cell['wrong_value']}"
        rows.append([label, m["n"], num(r["accuracy"]), lost(r), num(m["accuracy"]), lost(m)])
    return Block(
        caption(f"Table {number}", "Slot accuracy by what gold does at the turn. <i>Drop</i>: gold has a value "
                "and the output omits the slot."),
        booktabs(rows, [75, 27, 33, 43, 33, 43], COLUMN, header_rows=2, spans=((0, 2, 3), (0, 4, 5)), pad=2.0))


CONDITIONS = (("A_sampled", "A: sampled, T = 0.7, free text"), ("B_greedy", "B: greedy, T = 0"),
              ("C_grammar", "C: T = 0.7 + grammar"))


def reliability(s, number: int) -> Block:
    sample = s["data"]["repeat_sample_turns"]
    calls = s["repeat"]["A_sampled"]["latency"]["n"]
    rows = [["Condition (one change from A)", "Turns with\nany change", "Pairwise\ndisagr., %",
             "JGA, %: mean\n(min to max)", "JGA, % per run\n(seeds in order)", f"Parse fails\nof {calls}",
             "Change, %:\nall 5 parsed (n)", "Latency (s)\nmedian / p95"]]
    for key, label in CONDITIONS:
        r = s["repeat"][key]
        parsed = r["parsed_in_all_runs"]
        rows.append([label, f"{r['turns_with_any_change']}/{r['n_turns']} = {pct(r['any_change_fraction'])}",
                     num(r["pairwise_disagreement"]),
                     f"{num(r['jga_mean'])} ({num(r['jga_min'])} to {num(r['jga_max'])})",
                     " / ".join(num(v) for v in r["per_run_jga"]), sum(r["per_run_parse_failures"]),
                     f"{num(parsed['any_change_fraction'])} ({parsed['n_turns']})",
                     f"{r['latency']['median_s']:.2f} / {r['latency']['p95_s']:.2f}"])
    return Block(
        caption(f"Table {number}", f"Repeated runs on the same {sample} turns, five seeds per condition. A turn "
                "<i>changes</i> if its five normalised states are not identical; all parse failures count as one "
                "state. <i>Pairwise disagreement</i>: share of (run pair, turn) combinations that differ. Latency "
                f"is over all {calls} calls of a condition."),
        booktabs(rows, [111, 63, 41, 70, 105, 40, 57, 50], WIDTH, pad=2.0))


def fills(s, number: int) -> Block:
    sample = s["data"]["repeat_sample_turns"]
    rows = [["Predictions", "Fills per\ngold-absent slot", "Fills as share\nof predicted slots",
             "Turns with\nat least one fill", "Per gold-absent slot,\nexcluding type"]]
    sources = [("Rules, all 399 turns", s["fills"]["baseline_rules"]), ("LLM A run 1, all 399 turns", s["fills"]["llm"])]
    sources += [(f"LLM {key[0]}, 5 runs × {sample} turns", s["repeat"][key]["fill"]) for key, _ in CONDITIONS]
    for label, f in sources:
        label = label.replace("399", str(s["data"]["test_user_turns"]))
        rows.append([label, f"{f['fills']}/{f['absent_opportunities']} = {pct(f['rate_per_absent_opportunity'])}",
                     f"{f['fills']}/{f['predicted_slots']} = {pct(f['share_of_predicted_slots'])}",
                     f"{f['turns_with_fill']}/{f['turns_scored']} = {pct(f['turn_rate'])}",
                     pct(f["without_type"]["rate_per_absent_opportunity"])])
    return Block(
        caption(f"Table {number}", "Slots filled where gold is empty (a proxy for unsupported fills). Turns that "
                "failed to parse are excluded from every count."),
        booktabs(rows, [128, 100, 108, 100, 75], WIDTH, rules_after=(2,)))


def grounding(s, number: int) -> Block:
    rows = [["", "Flagged /", "Gold-absent fill", "", "Any wrong value", "", "If flagged slots were deleted", "", ""],
            ["Predictions", "predicted slots", "precision", "recall", "precision", "recall", "JGA, %",
             "gold-absent fills", "correct values lost"]]
    for label, key in (("Rules baseline", "baseline_rules"), ("LLM (A, run 1)", "llm")):
        c = s["catcher"][key]
        effect = c["if_flagged_slots_were_deleted"]
        rows.append([label, f"{c['flagged']} / {c['predicted_slots']}",
                     pct(c["gold_absent_fill"]["precision"]), pct(c["gold_absent_fill"]["recall"]),
                     pct(c["incorrect_fill"]["precision"]), pct(c["incorrect_fill"]["recall"]),
                     f"{num(effect['jga_before'])} to {num(effect['jga_after'])}",
                     f"{effect['gold_absent_fills_before']} to {effect['gold_absent_fills_after']}",
                     effect["correct_values_deleted"]])
    return Block(
        caption(f"Table {number}", f"The gold-free wording check as a detector over predicted slots, all "
                f"{s['data']['test_user_turns']} turns."),
        booktabs(rows, [74, 66, 44, 40, 44, 40, 62, 69, 72], WIDTH, header_rows=2,
                 spans=((0, 2, 3), (0, 4, 5), (0, 6, 8))))


def audit(s, number: int) -> Block:
    a = s["audit"]
    labels, flagged, n = a["labels"], a["grounding_check_flagged_by_label"], a["sampled"]
    rows = [["Audit label", "Fills", "Share", "Flagged by check"]]
    for label, key in (("unsupported", "unsupported"), ("debatable", "debatable"),
                       ("supported, missing from gold", "supported_label_gap")):
        rows.append([label, labels[key], pct(labels[key] / n, 0), f"{flagged[key]}/{labels[key]}"])
    rows.append(["total sampled", n, pct(1, 0), f"{sum(flagged.values())}/{n}"])
    low, high = a["unsupported_share_wilson95"]
    return Block(
        caption(f"Table {number}", f"Audit of {n} sampled LLM gold-absent fills. <b>One AI labeller, not "
                f"checked by a human.</b> Unsupported {pct(a['unsupported_share_of_fills'])}, Wilson 95% interval "
                f"{pct(low)} to {pct(high)}."),
        booktabs(rows, [104, 32, 36, 66], COLUMN, rules_after=(3,)))
