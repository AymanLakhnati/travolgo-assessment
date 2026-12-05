"""Prose of the report, written after the runs.

The sentences state conclusions; the numbers inside them are read from the
replayed summary (`s`) so that text, tables and figures cannot drift apart.
Dialogue examples (SNG...#turn) were checked against data/eval and
results/predictions; tests/test_report.py re-checks them.
"""

from report_format import listing, pct, points, short
from report_layout import ABSTRACT, H1, H2, REFERENCE, items, para
from travolgo import experiment as E
from travolgo.results import BOOTSTRAP_REPS
from travolgo.schema import SLOTS

SLOT_WORDS = {"hotel-pricerange": "price range", "hotel-bookday": "booking day",
              "hotel-bookpeople": "number of people", "hotel-bookstay": "number of nights"}

# Facts from the project record that the replayed summary does not carry.
PHI_TURNS_PER_MINUTE = 8        # docs/dev_selection.md, logs/experiment_log.md
TRAIN_HOTEL_TURNS = "3,464"     # docs/dev_selection.md, docs/methodology_review.md
DATA_COMMIT = "fe0c8e65"        # data/eval/manifest.json
FREEZE_COMMIT = "8775065"       # README.md
OFFERED = "offered hotel's attribute, not requested"


def word(slot: str) -> str:
    return SLOT_WORDS.get(slot, short(slot))


def abstract(s) -> list:
    base, llm = s["approaches"]["baseline_rules"], s["approaches"]["llm"]
    a, b, c = (s["repeat"][k] for k in ("A_sampled", "B_greedy", "C_grammar"))
    data, audit = s["data"], s["audit"]
    return [para(
        f"<b>Abstract.</b> After each user turn I predict ten hotel booking constraints on the "
        f"{data['test_dialogues']} hotel-only test dialogues of MultiWOZ 2.2 ({data['test_user_turns']} user "
        f"turns), comparing hand-written rules with a prompted 1.5-billion-parameter model run locally. Joint "
        f"goal accuracy (JGA) is {pct(base['jga'])} for the rules and {pct(llm['jga'])} for the model, a "
        f"paired difference of {points(s['llm_minus_baseline_jga'])}. Across five seeds on "
        f"{data['repeat_sample_turns']} turns, sampling at temperature "
        f"{E.CONDITIONS['A_sampled']['temperature']} changed the predicted state on "
        f"{pct(a['any_change_fraction'])} of turns; temperature 0 reduced this to "
        f"{pct(b['any_change_fraction'])} with no resolvable accuracy change. A fixed-key-order grammar removed "
        f"parse failures but raised variation to {pct(c['any_change_fraction'])} and lowered accuracy, which a "
        f"post-hoc analysis traces to the key order. The model filled "
        f"{pct(s['fills']['llm']['rate_per_absent_opportunity'])} of the slots gold leaves empty (rules "
        f"{pct(s['fills']['baseline_rules']['rate_per_absent_opportunity'])}); of {audit['sampled']} such fills "
        f"audited by one AI rater, not checked by a human, {pct(audit['unsupported_share_of_fills'], 0)} were "
        "judged unsupported. I would not ship this setup; the finding concerns one small model on a 4 GB GPU, "
        "not large language models in general.",
        ABSTRACT)]


def introduction(s) -> list:
    return [
        para("1&nbsp;&nbsp;Introduction", H1),
        para("The task is dialogue state tracking [1, 2]: after every user turn, output the constraints stated so "
             "far over ten hotel slots, keeping earlier ones, applying corrections and inventing nothing. Section "
             "3 compares rules with a small local model (Part 1 of the brief), Sections 4 and 5 study variation "
             "and unsupported fills (Part 2) and Section 6 answers the written questions (Part 3)."),
    ]


def methods(s) -> list:
    data = s["data"]
    low, high = s["dev_jga_range"]
    return [
        para("2&nbsp;&nbsp;Task, data and methods", H1),
        para("2.1&nbsp;&nbsp;Data and scoring", H2),
        para(f"I use MultiWOZ 2.2 [1], a corrected release of MultiWOZ [2], at pinned commit {DATA_COMMIT}, "
             f"keeping dialogues whose only service is hotel and every user turn (including "
             f"{data['empty_gold_turns']} with an empty gold state): {data['test_dialogues']} test dialogues, "
             f"{data['test_user_turns']} turns; dev has {s['dev_dialogues']} and {s['dev_turns']}. Normalisation "
             "merges only surface forms, any gold alternative counts, and an absent slot differs from "
             "<i>dontcare</i>. Systems see speaker and text up to the current user turn, nothing else. "
             "<i>JGA</i> is the share of turns with all ten slots right; <i>mean slot accuracy</i> averages over "
             f"turns and slots, correctly absent ones included. 95% intervals come from {BOOTSTRAP_REPS:,} "
             "replicates resampling whole dialogues; differences are paired."),
        para("2.2&nbsp;&nbsp;Systems", H2),
        para("<b>Rules.</b> Regular expressions and keyword rules that carry state across turns, handle "
             "corrections and accepted offers, and match hotel names against a database and train list. Written "
             "on dev and train."),
        para(f"<b>LLM.</b> A 4-bit (Q4_K_M) Qwen2.5-1.5B-Instruct [3] in llama.cpp {s['runtime']['tag']} "
             "(CUDA 11.7) [4] on a GTX 1650 Ti (4 GB). Short instructions and five invented examples are sent as chat turns. "
             "At every turn the model rereads the dialogue and writes one compact JSON object of the present "
             "slots. Anything but one flat object with known, unique keys is a parse failure and scores all ten "
             f"slots wrong. Model and prompt were chosen on dev, where every variant tried landed between "
             f"{pct(low, 0)} and {pct(high, 0)} JGA; a 3.8B model (Phi-3-mini) ran at only "
             f"{PHI_TURNS_PER_MINUTE} turns per minute."),
        para("2.3&nbsp;&nbsp;Repeated runs", H2),
        para(f"{data['repeat_sample_turns']} test turns drawn once at random "
             f"({data['repeat_sample_dialogues']} dialogues) are run with five seeds ({E.SEEDS[0]} to "
             f"{E.SEEDS[-1]}) per condition: one sequential slot, prompt cache on, top-k "
             f"{E.BASE_SAMPLING['top_k']}, top-p {E.BASE_SAMPLING['top_p']}, request order shuffled by seed. "
             f"<b>A</b> samples at temperature {E.CONDITIONS['A_sampled']['temperature']}; <b>B</b> changes only "
             "the temperature, to 0; <b>C</b> keeps A's temperature and adds a decoding grammar (fixed key order, "
             f"closed value sets, free-text name). A run 1 covers all {data['test_user_turns']} turns, is the LLM "
             f"of Section 3 and supplies run 1 of A: {s['llm_predictions']:,} separate model requests in total. Data, prompt, scorer "
             f"and baseline were frozen in commit {FREEZE_COMMIT} before the LLM test runs; later parser and "
             "runner fixes leave every saved parse unchanged, as a replay of the saved predictions verifies."),
    ]


def results_overall(s) -> list:
    base, llm, empty = (s["approaches"][k] for k in ("baseline_rules", "llm", "always_empty"))
    b_slots, m_slots = base["per_slot"], llm["per_slot"]
    count = sum(m_slots[k]["accuracy"] < b_slots[k]["accuracy"] for k in SLOTS)
    behind = f"all {len(SLOTS)} slots" if count == len(SLOTS) else f"{count} of {len(SLOTS)} slots"
    ahead = [k for k in SLOTS if m_slots[k]["active_accuracy"] > b_slots[k]["active_accuracy"]]
    gaps = sorted(SLOTS, key=lambda k: m_slots[k]["active_accuracy"] - b_slots[k]["active_accuracy"])[:2]
    leads = listing([f"{word(k)} ({pct(m_slots[k]['active_accuracy'])} against "
                     f"{pct(b_slots[k]['active_accuracy'])})" for k in ahead])
    deficits = listing([f"{word(k)} ({pct(m_slots[k]['active_accuracy'])} against "
                        f"{pct(b_slots[k]['active_accuracy'])})" for k in gaps])
    return [
        para("3&nbsp;&nbsp;Results: rules against the LLM (Part 1)", H1),
        para("3.1&nbsp;&nbsp;Overall and per slot", H2),
        para(f"The rules reach {pct(base['jga'])} JGA and the model {pct(llm['jga'])} (Figure 1, Table 1). Mean "
             "slot accuracy looks far kinder because most decisions are absences: predicting nothing already "
             f"scores {pct(empty['mean_slot_accuracy'])}, with a JGA of {pct(empty['jga'])}. Per slot (Table 2), "
             f"the model trails the rules in all-turns accuracy on {behind}. On "
             f"gold-present turns it leads only on {leads}; its largest deficits there are {deficits}."),
    ]


def errors(s) -> list:
    llm, base = s["transitions"]["llm"], s["transitions"]["baseline_rules"]
    slots = s["approaches"]["baseline_rules"]["per_slot"].values()
    missed, filled = sum(v["missed"] for v in slots), sum(v["false_fill"] for v in slots)
    depth = s["by_depth"]["llm"]
    return [para("3.2&nbsp;&nbsp;Error analysis", H2)] + items([
        f"<b>The model forgets.</b> New and corrected values are close to the rules ({pct(llm['new']['accuracy'], 0)} "
        f"and {pct(llm['changed']['accuracy'], 0)} correct against {pct(base['new']['accuracy'], 0)} and "
        f"{pct(base['changed']['accuracy'], 0)}), but carried-over values fall to "
        f"{pct(llm['carried']['accuracy'], 0)}: {llm['carried']['dropped']} dropped, "
        f"{llm['carried']['wrong_value']} wrong (Table 3). In SNG01884#6, a closing thank-you, sampled run 1 "
        "returns only day, people and stay: area=east, internet=yes and stars=4, correct one user turn earlier, "
        "disappear; parking=yes and pricerange=dontcare are missing at both turns, and the hotel name, new in "
        "gold here, is missed. Three of the other four sampled runs keep more, as do all greedy runs (price "
        "range, type, stars, parking). Whole-state accuracy decays with length, from "
        f"{pct(depth['user turn 1']['jga'], 0)} on first turns to {pct(depth['user turns 6+']['jga'], 0)} from "
        "the sixth (Figure 2).",
        "<b>It also invents and misses corrections.</b> When the guest restates a booking (SNG0840#14), it adds "
        "area=dontcare and name=dontcare, which nobody said (gold has no area and keeps the Huntingdon "
        "Marriott), and loses the three-night stay. At SNG0840#2 an earlier wifi requirement becomes "
        "internet=dontcare. At SNG01290#6, “Perhaps starting sunday instead?”, it keeps monday.",
        f"<b>The rules miss more than they invent</b> ({missed} misses against {filled} false fills). Hotel "
        "<i>type</i> is their weakest slot. Gold treats the generic word “hotel” inconsistently (“hotels and "
        "such” sets type=hotel in SNG01290; SNG0840#2 has no type although the rules add one), and type accounts "
        f"for {base['carried']['dropped_by_slot'].get('hotel-type', 0)} of the {base['carried']['dropped']} "
        "carried values the rules drop.",
    ])


def reliability(s) -> list:
    a, b, c = (s["repeat"][k] for k in ("A_sampled", "B_greedy", "C_grammar"))
    order = s["grammar_order_diagnostic"]
    inside, outside = order["free_output_in_grammar_order"], order["free_output_out_of_grammar_order"]
    cache = s["greedy_cache_diagnostic"]
    same, differed = cache["same_cache_reuse_in_all_runs"], cache["cache_reuse_differed"]
    inter = s["interventions"]
    return [para("4&nbsp;&nbsp;Reliability across runs (Part 2)", H1)] + items([
        f"<b>Temperature 0 worked.</b> Changed turns fell from {pct(a['any_change_fraction'])} to "
        f"{pct(b['any_change_fraction'])} (Table 4, Figure 3), and accuracy did not drop: B minus A is "
        f"{points(inter['B_greedy_minus_A_sampled_jga'])}, so no gain can be claimed either. It is not fully "
        f"deterministic: all {differed['raw_text_changed']} turns whose raw text varied were among the "
        f"{differed['turns']} where the prompt cache reused a different number of tokens between runs; the "
        f"other {same['turns']} never changed. My post-hoc hypothesis is cache-dependent batching; I did not "
        "run with the cache off to confirm it.",
        f"<b>The grammar did not work.</b> It removed parse failures ({sum(a['per_run_parse_failures'])} to "
        f"{sum(c['per_run_parse_failures'])} of {c['latency']['n']}), but changed turns <i>rose</i> to "
        f"{pct(c['any_change_fraction'])} and accuracy fell: C minus A is "
        f"{points(inter['C_grammar_minus_A_sampled_jga'])}.",
        f"<b>Why (post-hoc, not pre-registered).</b> The grammar fixes one key order, but "
        f"{pct(a['key_order']['share_not_in_grammar_order'])} of A's parsed outputs use another, for example "
        "writing price range or name early; the grammar then forbids the keys skipped over. Pairing by run and "
        f"turn: where A already used the grammar's order ({inside['outputs']} outputs), JGA is "
        f"{pct(inside['free_jga'])} (A) and {pct(inside['grammar_jga'])} (C); where it did not "
        f"({outside['outputs']}), {pct(outside['free_jga'])} falls to {pct(outside['grammar_jga'])} and missed "
        f"gold values rise from {outside['free_missed']} to {outside['grammar_missed']}. This points to a flaw "
        "in how the grammar was written, not against constrained decoding; it was not patched after the test "
        "runs.",
        f"<b>Parser strictness is not the explanation.</b> Failures are extra keys (address, postcode, phone, "
        f"reference) or duplicated keys. A lenient re-parse leaves mean JGA at "
        f"{pct(a['lenient_parser']['jga_mean'])} (A) and {pct(b['lenient_parser']['jga_mean'])} (B), and A's "
        f"changed turns at {pct(a['lenient_parser']['any_change_fraction'])}. The variation is in the values.",
        f"<b>Recommendation: run greedy.</b> Stable is not the same as right: B still gets "
        f"{pct(1 - b['jga_mean'])} of these turns wrong, and the rules score "
        f"{pct(a['baseline_jga_on_sample'])} on the same {a['n_turns']} with no run-to-run variation.",
    ])


def fill(s) -> list:
    audit = s["audit"]
    labels, reasons = audit["labels"], audit["reasons"]
    effect = s["catcher"]["llm"]["if_flagged_slots_were_deleted"]
    detector = s["catcher"]["llm"]["gold_absent_fill"]
    precision, recall = detector["precision"], detector["recall"]
    rules_effect = s["catcher"]["baseline_rules"]["if_flagged_slots_were_deleted"]
    flagged = audit["grounding_check_flagged_by_label"]
    llm = s["fills"]["llm"]
    a, b, c = (s["repeat"][k]["fill"]["rate_per_absent_opportunity"]
               for k in ("A_sampled", "B_greedy", "C_grammar"))
    worst = sorted(SLOTS, key=lambda k: -llm["per_slot"][k]["rate"])[:2]
    most = listing([f"{word(k)} ({pct(llm['per_slot'][k]['rate'])})" for k in worst])
    return [para("5&nbsp;&nbsp;Slots filled without support (Part 2)", H1)] + items([
        "<b>What is measured.</b> “Never mentioned” cannot be read off the labels, so Table 5 uses a proxy, a "
        "predicted slot where gold is empty (Table 6 scores a detector for it). It includes label gaps and ignores wrong values on slots gold does "
        f"fill. The model's fills are most frequent on {most}. Compared on the same "
        f"{s['data']['repeat_sample_turns']} turns, greedy decoding does not noticeably reduce them (A "
        f"{pct(a)}, B {pct(b)}); the grammar gives {pct(c)}.",
        f"<b>Audit.</b> A seeded sample of {audit['sampled']} of the {audit['population_gold_absent_fills']} fills "
        "of A run 1, protocol written first, labelled by an AI assistant, not by a human (Table 7; one label "
        f"later revised for consistency): {labels['unsupported']} unsupported, "
        f"{labels['debatable']} debatable (mostly a generic “a hotel” read as type, or a word inside a hotel "
        f"name), {labels['supported_label_gap']} supported but missing from gold. Taken at face value, about "
        f"{pct(audit['estimated_unsupported_rate_per_absent_opportunity'])} of gold-absent slots hold a claim "
        "nothing supports.",
        f"<b>Typical causes:</b> an invented <i>dontcare</i> ({reasons.get('invented dontcare', 0)} of "
        f"{audit['sampled']}; in SNG0866#6 the guest never discusses a party size, yet bookpeople=dontcare "
        f"appears), features copied from a hotel the system offered ({reasons.get(OFFERED, 0)}; in SNG0768#6 "
        f"“That will be fine” adds internet=yes), a type never requested "
        f"({reasons.get('type never requested', 0)}) and invented values ({reasons.get('invented value', 0)}).",
        "<b>How to catch it.</b> Flag any value whose wording is absent from what the user said or accepted "
        f"(patterns written on dev; no gold used). On the model it catches {pct(recall, 0)} of gold-absent "
        f"fills at {pct(precision, 0)} precision (Table 6). In the audit it caught "
        f"{flagged['unsupported']}/{labels['unsupported']} unsupported fills and only "
        f"{flagged['debatable']}/{labels['debatable']} debatable ones, so part of its apparent proxy misses are "
        "generic-word cases it deliberately accepts.",
        f"<b>Trade-off.</b> Deleting flagged slots would raise the model's JGA from {pct(effect['jga_before'])} "
        f"to {pct(effect['jga_after'])} and cut gold-absent fills from {effect['gold_absent_fills_before']} to "
        f"{effect['gold_absent_fills_after']}, at the price of {effect['correct_values_deleted']} correct "
        f"values; on the rules, already lexical, it hurts slightly ({pct(rules_effect['jga_before'])} to "
        f"{pct(rules_effect['jga_after'])}). In a booking product I would use a flag to ask the guest, not to "
        "delete silently.",
    ])


def written_values(s) -> dict:
    """Numbers quoted inside the Part 3 answers."""
    a = s["repeat"]["A_sampled"]
    llm, base = s["approaches"]["llm"], s["approaches"]["baseline_rules"]
    catch = s["catcher"]["llm"]["incorrect_fill"]
    half = sorted(100 * (d["ci95"][1] - d["ci95"][0]) / 2 for d in s["interventions"].values())
    return {
        "llm_msa": pct(llm["mean_slot_accuracy"]), "llm_jga": pct(llm["jga"]),
        "d1": pct(s["by_depth"]["llm"]["user turn 1"]["jga"], 0),
        "d6": pct(s["by_depth"]["llm"]["user turns 6+"]["jga"], 0),
        "rules_dev": pct(s["rules_dev_jga"]), "rules_jga": pct(base["jga"]),
        "a_min": pct(a["jga_min"]), "a_max": pct(a["jga_max"]), "n_repeat": a["n_turns"],
        "half_low": f"{half[0]:.1f}", "half_high": f"{half[-1]:.1f}",
        "train_turns": TRAIN_HOTEL_TURNS,
        "cat_p": pct(catch["precision"], 0), "cat_r": pct(catch["recall"], 0),
    }


def limitations(s) -> list:
    llm, base = s["approaches"]["llm"], s["approaches"]["baseline_rules"]
    return [
        para("7&nbsp;&nbsp;Limitations and recommendations", H1),
        para("<b>Limitations.</b> One small model on one GPU, a prompt chosen from few dev runs, and "
             f"{s['data']['test_dialogues']} dialogues, so intervals are wide. MultiWOZ predates the model, so "
             "pretraining exposure is possible: this is not an unseen benchmark. Two test dialogues repeat train "
             f"dialogues up to case and punctuation (without their {llm['excluded_duplicate_turns']} turns: rules "
             f"{pct(base['jga_excluding_train_duplicates'])}, LLM {pct(llm['jga_excluding_train_duplicates'])}). "
             "Gold labels are noisy, notably for <i>type</i>. The fill audit was labelled by the AI assistant "
             "that helped build this work (Claude Code), not by a human or a second rater. The grammar and cache "
             "explanations are post-hoc, and costs rest on assumed wattage and tariff. Latency was measured on a "
             "laptop also running light development work. Inference ran only on Windows; other GPUs or builds "
             "will not reproduce outputs bit for bit."),
        para("<b>Recommendations.</b> Do not ship this LLM setup; keep the rules as the system to beat, and run "
             "any such model greedy. Next: an order-free grammar validated on dev; fine-tuning on hotel-only train turns; a hybrid with rules "
             "for closed slots and a model for references and acceptances; a human second-rater audit on a "
             "larger sample. None of these has been measured."),
    ]


def references(s) -> list:
    model, runtime = s["model"], s["runtime"]
    entries = [
        "[1]&nbsp;&nbsp;X. Zang, A. Rastogi, S. Sunkara, R. Gupta, J. Zhang and J. Chen. 2020. MultiWOZ 2.2: A "
        "Dialogue Dataset with Additional Annotation Corrections and State Tracking Baselines. In <i>Proceedings "
        "of the 2nd Workshop on Natural Language Processing for Conversational AI (NLP4ConvAI)</i>, at ACL, "
        "pages 109–117. doi:10.18653/v1/2020.nlp4convai-1.13.",
        "[2]&nbsp;&nbsp;P. Budzianowski, T.-H. Wen, B.-H. Tseng, I. Casanueva, S. Ultes, O. Ramadan and M. Gašić. "
        "2018. MultiWOZ – A Large-Scale Multi-Domain Wizard-of-Oz Dataset for Task-Oriented Dialogue Modelling. "
        "In <i>Proceedings of EMNLP 2018</i>, pages 5016–5026. doi:10.18653/v1/D18-1547. Data: "
        f"github.com/budzianowski/multiwoz, commit {DATA_COMMIT}, MIT licence.",
        f"[3]&nbsp;&nbsp;Qwen team. Model files at huggingface.co/{model['repo']}, revision "
        f"{model['revision'][:12]}. {model['license']} licence.",
        f"[4]&nbsp;&nbsp;The ggml authors. llama.cpp, tag {runtime['tag']}, commit {runtime['commit'][:12]}. "
        f"github.com/ggml-org/llama.cpp. {runtime['license']} licence.",
    ]
    return [para("References", H1)] + [para(entry, REFERENCE) for entry in entries]
