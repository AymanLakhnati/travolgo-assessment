"""Result interpretation for the report, written after the runs.

The sentences state conclusions; every number inside them is read from the
replayed summary so that text and tables cannot drift apart.
"""


def reliability(s, Paragraph, BODY, bullets, pct, pts) -> list:
    a, b, c = (s["repeat"][k] for k in ("A_sampled", "B_greedy", "C_grammar"))
    order = s["grammar_order_diagnostic"]
    inside, outside = order["free_output_in_grammar_order"], order["free_output_out_of_grammar_order"]
    cache = s["greedy_cache_diagnostic"]
    same, differed = cache["same_cache_reuse_in_all_runs"], cache["cache_reuse_differed"]
    inter = s["interventions"]
    return bullets([
        f"<b>Temperature 0 worked.</b> Changed turns fell from {pct(a['any_change_fraction'])} to "
        f"{pct(b['any_change_fraction'])}, and accuracy did not drop: B minus A is "
        f"{pts(inter['B_greedy_minus_A_sampled_jga'])}, so no gain can be claimed either. It is not fully "
        f"deterministic: all {differed['raw_text_changed']} turns whose raw text varied were among the "
        f"{differed['turns']} where the prompt cache reused a different number of tokens between runs; the "
        f"other {same['turns']} never changed. Cache-dependent batching is my hypothesis; I did not run with "
        "the cache off to confirm it.",
        f"<b>The grammar did not work.</b> It removed parse failures ({sum(a['per_run_parse_failures'])} to "
        f"{sum(c['per_run_parse_failures'])} of 1000) but changed turns <i>rose</i> to "
        f"{pct(c['any_change_fraction'])} and accuracy fell: C minus A is {pts(inter['C_grammar_minus_A_sampled_jga'])}.",
        f"<b>Why (post-hoc).</b> The grammar fixes one key order, but {pct(a['key_order']['share_not_in_grammar_order'])} "
        "of parsed free outputs use another, often writing the name first; the grammar then forbids the earlier "
        "keys. Paired by run and turn: where A already used the grammar's order, JGA is "
        f"{pct(inside['free_jga'])} (A) and {pct(inside['grammar_jga'])} (C); where it did not, "
        f"{pct(outside['free_jga'])} falls to {pct(outside['grammar_jga'])}. So this is a flaw in how the "
        "grammar was written, not evidence against constrained decoding. It was not patched after seeing test "
        "results; the next step is an order-free grammar validated on dev.",
        f"<b>Parser strictness is not the explanation.</b> Failures are extra keys (address, phone) or "
        f"duplicates. A lenient re-parse leaves mean JGA at {pct(a['lenient_parser']['jga_mean'])} (A) and "
        f"{pct(b['lenient_parser']['jga_mean'])} (B), and A's changed turns at "
        f"{pct(a['lenient_parser']['any_change_fraction'])}. The variation is in the values.",
        f"<b>Recommendation:</b> run greedy. Stable is not the same as right: B still gets about "
        f"{pct(1 - b['jga_mean'], 0)} of these turns wrong in every run, and the rules score "
        f"{pct(a['baseline_jga_on_sample'])} on the same 200 with no variation at all.",
    ])


def fill(s, Paragraph, BODY, bullets, pct, pts) -> list:
    audit = s["audit"]
    catch = s["catcher"]["llm"]
    effect = catch["if_flagged_slots_were_deleted"]
    reasons = audit["reasons"]
    offered = reasons.get("offered hotel's attribute, not requested", 0)
    low, high = audit["unsupported_share_wilson95"]
    flagged = audit["grounding_check_flagged_by_label"]
    on_sample = s["repeat"]["A_sampled"]["fill"]["rate_per_absent_opportunity"]
    greedy = s["repeat"]["B_greedy"]["fill"]["rate_per_absent_opportunity"]
    return bullets([
        f"<b>What is measured.</b> \"Never mentioned\" cannot be read off the labels, so the automatic rate is a "
        f"proxy and an audit estimates how much of it is unsupported. Compare conditions on the same 200 turns: "
        f"A {pct(on_sample)} against B {pct(greedy)}, so greedy decoding does not noticeably reduce fills.",
        f"<b>Audit (labelled by an AI assistant, not human-checked).</b> A seeded sample of {audit['sampled']} "
        f"of the {audit['population_gold_absent_fills']} LLM fills, protocol fixed first: "
        f"{audit['labels']['unsupported']} unsupported, "
        f"{audit['labels']['debatable']} debatable (mostly a generic \"a hotel\" read as type), "
        f"{audit['labels']['supported_label_gap']} supported but missing from gold. Unsupported share "
        f"{pct(audit['unsupported_share_of_fills'], 0)} (95% {pct(low, 0)} to {pct(high, 0)}), so roughly "
        f"{pct(audit['estimated_unsupported_rate_per_absent_opportunity'])} of gold-absent slots hold a claim "
        "nothing supports.",
        f"<b>Typical causes:</b> an invented <i>dontcare</i> ({reasons.get('invented dontcare', 0)} of 60; "
        "SNG0866#6: the guest never discusses a party size, yet bookpeople=dontcare appears) and copying features of "
        f"a hotel the system offered ({offered}; SNG0768#6: \"That will be fine\" adds internet=yes).",
        f"<b>How to catch it:</b> flag any value whose wording is absent from what the user said or accepted "
        f"(rules written on dev, no gold used). On the LLM it flags {catch['flagged']} of "
        f"{catch['predicted_slots']} predicted slots: {pct(catch['gold_absent_fill']['precision'])} precision "
        f"and {pct(catch['gold_absent_fill']['recall'])} recall against the proxy, "
        f"{pct(catch['incorrect_fill']['precision'])} precision for any wrong value. In the audit it caught "
        f"{flagged['unsupported']}/{audit['labels']['unsupported']} unsupported fills and only "
        f"{flagged['debatable']}/{audit['labels']['debatable']} debatable ones, so part of its apparent proxy "
        "\"misses\" are generic-word cases it deliberately accepts.",
        f"<b>Trade-off.</b> Deleting flagged slots would raise LLM JGA from {pct(effect['jga_before'])} to "
        f"{pct(effect['jga_after'])} and cut fills from {effect['gold_absent_fills_before']} to "
        f"{effect['gold_absent_fills_after']}, at the price of {effect['correct_values_deleted']} correct values. "
        f"On the rules, which are already lexical, it hurts slightly "
        f"({pct(s['catcher']['baseline_rules']['if_flagged_slots_were_deleted']['jga_before'])} to "
        f"{pct(s['catcher']['baseline_rules']['if_flagged_slots_were_deleted']['jga_after'])}). In a booking "
        "product I would use a flag to ask the guest, not to delete silently.",
    ])


def errors(s, Paragraph, BODY, bullets, pct, pts) -> list:
    llm, base = s["transitions"]["llm"], s["transitions"]["baseline_rules"]
    slots = s["approaches"]["baseline_rules"]["per_slot"].values()
    missed, filled = sum(v["missed"] for v in slots), sum(v["false_fill"] for v in slots)
    return bullets([
        f"<b>The LLM forgets.</b> New and corrected values are nearly on par with the rules "
        f"({pct(llm['new']['accuracy'], 0)} and {pct(llm['changed']['accuracy'], 0)}), but carried-over values "
        f"drop to {pct(llm['carried']['accuracy'], 0)}: {llm['carried']['dropped']} dropped, "
        f"{llm['carried']['wrong_value']} wrong. SNG01884#6, a closing thank-you: only day, people and stay are returned; "
        "area, internet, stars and type, predicted one user turn earlier, vanish, and parking, "
        "pricerange=dontcare and the hotel name are missing too.",
        "<b>It also invents and misses corrections.</b> SNG0840#14 re-states a booking and gains area=dontcare "
        "and name=dontcare nobody said; SNG0840#2 turns an earlier wifi requirement into internet=dontcare. "
        "SNG01290#6, \"Perhaps starting sunday instead?\", keeps monday.",
        f"<b>The rules miss more than they invent</b> ({missed} misses against {filled} false fills). Hotel "
        "<i>type</i> is their weakest slot. Gold treats the generic word \"hotel\" inconsistently (\"hotels and "
        "such\" sets type=hotel in SNG01290; SNG0840#2 has none where the rules add it), and type accounts for "
        f"{base['carried']['dropped_by_slot'].get('hotel-type', 0)} of the {base['carried']['dropped']} carried "
        "values the rules drop.",
    ])
