"""Build report/report.pdf from results/summary.json.

    python scripts/make_tables.py && python scripts/build_report.py

All numbers are read from the replayed summary; only the prose lives here and in
scripts/report_text.py.
"""

import json
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_text import PART3  # noqa: E402
from travolgo import baseline  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.schema import SLOTS  # noqa: E402
from travolgo.score import evaluate  # noqa: E402

ACCENT = colors.HexColor("#0F5C63")
RULE = colors.HexColor("#B8CDD0")
TINT = colors.HexColor("#EEF4F5")
INK = colors.HexColor("#1B1F23")
MUTED = colors.HexColor("#5A646C")
WIDTH = A4[0] - 28 * mm

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=8.6, leading=10.9, textColor=INK,
                      spaceAfter=3.2, alignment=TA_LEFT)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=9, bulletIndent=1, spaceAfter=1.4)
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=15.5, leading=18.5,
                       textColor=ACCENT, spaceAfter=1)
SUB = ParagraphStyle("sub", parent=BODY, fontSize=8, textColor=MUTED, spaceAfter=5)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=13.5,
                    textColor=ACCENT, spaceBefore=4, spaceAfter=3)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=8.9, leading=11,
                    spaceBefore=2, spaceAfter=2)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=7.4, leading=9, spaceAfter=0)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold", textColor=ACCENT)
CAPTION = ParagraphStyle("caption", parent=BODY, fontSize=7.1, leading=8.8, textColor=MUTED,
                         spaceBefore=1.5, spaceAfter=4.5)


def pct(value, digits=1):
    return "n/a" if value is None else f"{100 * value:.{digits}f}%"


def pts(difference):
    low, high = difference["ci95"]
    return f"{100 * difference['estimate']:+.1f} points (95% CI {100 * low:+.1f} to {100 * high:+.1f})"


def table(rows, widths, caption=None, bold_first_column=False):
    data = [[Paragraph(str(c), HEAD) for c in rows[0]]]
    for row in rows[1:]:
        data.append([Paragraph(f"<b>{c}</b>" if bold_first_column and i == 0 else str(c), CELL)
                     for i, c in enumerate(row)])
    grid = Table(data, colWidths=[w * WIDTH for w in widths], repeatRows=1)
    grid.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, ACCENT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, ACCENT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.2),
    ]))
    return [grid, Paragraph(caption, CAPTION)] if caption else [grid, Spacer(1, 4)]


def bullets(items):
    return [Paragraph(item, BULLET, bulletText="•") for item in items]


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 6.8)
    canvas.setFillColor(MUTED)
    canvas.drawString(14 * mm, 8 * mm, "Hotel dialogue state tracking · MultiWOZ 2.2 · all numbers replayable "
                                       "from saved predictions")
    canvas.drawRightString(A4[0] - 14 * mm, 8 * mm, f"{doc.page}")
    canvas.restoreState()


def context() -> dict:
    s = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
    dev = read_jsonl(ROOT / "data" / "eval" / "dev_hotel.jsonl")
    s["rules_dev_jga"] = evaluate(dev, {t["key"]: baseline.predict(t["history"]) for t in dev})["jga"]
    return s


def part1(s) -> list:
    base, llm, empty = (s["approaches"][k] for k in ("baseline_rules", "llm", "always_empty"))
    a, b, c = (s["repeat"][k] for k in ("A_sampled", "B_greedy", "C_grammar"))
    audit = s["audit"]
    fill = s["fills"]["llm"]
    catch = s["catcher"]["llm"]
    flow = [
        Paragraph("Hotel booking constraints: rules vs a small local LLM", TITLE),
        Paragraph("TravolGo AI/ML intern take-home · Ayman Lakhnati · 5 December 2026 · MultiWOZ 2.2, "
                  f"hotel-only test: {s['data']['test_dialogues']} dialogues, {s['data']['test_user_turns']} "
                  "user turns, 10 slots", SUB),
        Paragraph("Headline findings", H1),
    ]
    flow += bullets([
        f"<b>The rules beat the LLM clearly:</b> joint goal accuracy (JGA) {pct(base['jga'])} against "
        f"{pct(llm['jga'])}, a difference of {pts(s['llm_minus_baseline_jga'])} for LLM minus rules. I would "
        "not ship this LLM setup. The model is a 1.5B that fits a 4 GB GPU; the result says nothing about large "
        "LLMs.",
        f"<b>Sampling is unstable:</b> across five runs, {pct(a['any_change_fraction'])} of 200 turns changed "
        f"their predicted state. Temperature 0 gave {pct(b['any_change_fraction'])}; a grammar at temperature "
        f"0.7, flawed by its fixed key order, gave {pct(c['any_change_fraction'])}.",
        f"<b>The LLM invents constraints:</b> it filled {pct(fill['rate_per_absent_opportunity'])} of slots gold "
        f"leaves empty. In a 60-item audit (AI-labelled, not human-checked), "
        f"{pct(audit['unsupported_share_of_fills'], 0)} of such fills were judged unsupported. A gold-free wording check catches {pct(catch['gold_absent_fill']['recall'], 0)} of "
        f"gold-absent fills at {pct(catch['gold_absent_fill']['precision'], 0)} precision.",
    ])
    flow.append(Paragraph("1. Approach", H1))
    flow += bullets([
        "<b>Data and scoring.</b> MultiWOZ 2.2 pinned at commit fe0c8e65 with checksums; dialogues whose only "
        "service is hotel; every user turn kept, including the one with empty state. Normalisation merges only "
        "surface forms; any gold alternative counts; absent differs from <i>dontcare</i>. Models see speaker "
        "and text up to the current user turn, nothing else.",
        "<b>Baseline.</b> Regex and keyword rules with state carried across turns, correction and acceptance "
        "handling, and a hotel-name list from the database and train. Written on dev and train.",
        f"<b>LLM.</b> {s['model']['repo'].split('/')[1].replace('-GGUF', '')} Q4_K_M (Apache-2.0) in llama.cpp "
        "b5046 (CUDA 11.7) on a GTX 1650 Ti. Short instructions plus five invented examples as chat turns; "
        "output is one compact JSON object with only the present slots; an unknown or duplicate key is a parse "
        "failure and scores all ten slots wrong. Model and prompt were chosen on dev, where every variant "
        "landed between 12% and 19% JGA; a 3.8B model ran at only 8 turns/min on this GPU.",
    ])
    flow.append(Paragraph("2. Results on all 399 turns (Part 1)", H1))
    rows = [["Approach", "Joint goal accuracy (95% CI)", "Mean slot acc.", "Parse fails",
             "Latency median / p95 (n=399)", "API cost / turn", "Est. electricity per 1M turns"]]
    rows.append(["Always empty", f"{pct(empty['jga'])}", pct(empty["mean_slot_accuracy"]), "0", "-", "-", "-"])
    for name, m in (("Rules", base), ("LLM (sampled, run 1)", llm)):
        low, high = m["jga_ci"]["ci95"]
        lat = m["latency"]
        speed = (f"{1000 * lat['median_s']:.2f} / {1000 * lat['p95_s']:.2f} ms" if lat["median_s"] < 0.05
                 else f"{lat['median_s']:.2f} / {lat['p95_s']:.2f} s")
        cost = m["cost"]["estimated_electricity_usd_per_million_turns"]
        rows.append([name, f"{pct(m['jga'])} = {m['jga_correct']}/399 ({pct(low)} to {pct(high)})",
                     pct(m["mean_slot_accuracy"]), m["parse_failures"], speed, "$0",
                     f"${cost:.4f}" if cost < 0.1 else f"${cost:.2f}"])
    cost = s["cost_assumptions"]
    power = s["power"]
    flow += table(rows, [0.17, 0.23, 0.09, 0.07, 0.17, 0.09, 0.18],
                  "Intervals resample whole dialogues. Latency is measured client-side, one request at a time. "
                  f"Cost is an estimate, not metered: mean GPU board power {power['gpu_power_mean_w']:.0f} W "
                  f"(sampled) plus an assumed {cost['assumed_rest_of_system_w_llm']:.0f} W for the rest of the "
                  f"laptop (rules: {cost['assumed_system_w_baseline']:.0f} W), at an assumed "
                  f"${cost['electricity_usd_per_kwh']:.2f}/kWh ({cost['assumed_date']}). Hardware, idle time and "
                  "engineering are excluded. Per-turn cost is the last column divided by a million. LLM tokens per turn (mean): "
                  f"{llm['tokens']['prompt_tokens']:.0f} prompt, of which {llm['tokens']['prompt_tokens_evaluated']:.0f} "
                  f"not served from cache (latency benefits from this), and "
                  f"{llm['tokens']['completion_tokens']:.0f} output.", bold_first_column=True)
    rows = [["Slot", "Gold present (of 399)", "Rules: all turns", "Rules: present", "LLM: all turns",
             "LLM: present", "Rules fill / miss / wrong", "LLM fill / miss / wrong"]]
    for slot in SLOTS:
        r, m = base["per_slot"][slot], llm["per_slot"][slot]
        rows.append([slot.removeprefix("hotel-"), r["support"], pct(r["accuracy"]), pct(r["active_accuracy"]),
                     pct(m["accuracy"]), pct(m["active_accuracy"]),
                     f"{r['false_fill']} / {r['missed']} / {r['wrong_value']}",
                     f"{m['false_fill']} / {m['missed']} / {m['wrong_value']}"])
    flow += table(rows, [0.12, 0.11, 0.11, 0.11, 0.11, 0.10, 0.17, 0.17],
                  "\"All turns\" counts correctly absent slots as correct, which is why the empty predictor scores "
                  "about half; \"present\" is accuracy where gold has a value. Fill = predicted although gold is "
                  "empty; miss = left empty although gold has a value. Parse failures count as wrong in both "
                  "accuracies but are not in these three counts.", bold_first_column=True)
    flow.append(Paragraph("3. Error analysis (all 399 turns)", H1))
    rows = [["What gold did at this turn", "Slot-turns", "Rules correct", "LLM correct",
             "Position in dialogue", "Turns", "Rules JGA", "LLM JGA"]]
    kinds = [("new value", "new"), ("carried over", "carried"), ("changed (correction)", "changed"),
             ("removed", "removed"), ("empty before and now", "never")]
    depth = list(s["by_depth"]["llm"])
    for index, (label, kind) in enumerate(kinds):
        left = [label, s["transitions"]["llm"][kind]["n"], pct(s["transitions"]["baseline_rules"][kind]["accuracy"]),
                pct(s["transitions"]["llm"][kind]["accuracy"])]
        if index < len(depth):
            name = depth[index]
            right = [name, s["by_depth"]["llm"][name]["n"], pct(s["by_depth"]["baseline_rules"][name]["jga"]),
                     pct(s["by_depth"]["llm"][name]["jga"])]
        else:
            right = ["", "", "", ""]
        rows.append(left + right)
    flow += table(rows, [0.18, 0.09, 0.1, 0.1, 0.2, 0.1, 0.115, 0.115])
    flow += s["narrative_errors"]
    return flow


def part2(s) -> list:
    a, b, c = (s["repeat"][k] for k in ("A_sampled", "B_greedy", "C_grammar"))
    flow = [Paragraph("4. Reliability: same 200 turns, five seeds each (Part 2)", H1)]
    rows = [["Condition (only difference)", "Turns with any change", "Pairwise disagreement",
             "JGA mean (min to max)", "Parse fails of 1000", "Any change, all-5-parsed turns",
             "Latency median / p95"]]
    for name, r in (("A: temperature 0.7, free text", a), ("B: temperature 0", b),
                    ("C: temperature 0.7 + grammar", c)):
        sub = r["parsed_in_all_runs"]
        rows.append([name, f"{r['turns_with_any_change']}/200 = {pct(r['any_change_fraction'])}",
                     pct(r["pairwise_disagreement"]),
                     f"{pct(r['jga_mean'])} ({pct(r['jga_min'])} to {pct(r['jga_max'])})",
                     sum(r["per_run_parse_failures"]),
                     f"{pct(sub['any_change_fraction'])} (n={sub['n_turns']})",
                     f"{r['latency']['median_s']:.2f} / {r['latency']['p95_s']:.2f} s"])
    flow += table(rows, [0.23, 0.14, 0.11, 0.17, 0.09, 0.14, 0.12],
                  "\"Change\" compares normalised states; all parse failures count as one identical state. "
                  "Pairwise = share of (run pair, turn) combinations that differ. 3,199 independent calls: A run 1 "
                  "on 399 turns (its 200 sampled turns are reused as run 1), 14 further runs on 200. Seeds "
                  "101 to 505; request order is reshuffled by seed. Latency is over all 1,000 calls of a condition.",
                  bold_first_column=True)
    flow += s["narrative_reliability"]
    flow.append(Paragraph("5. Filling slots the user never mentioned (Part 2)", H1))
    rows = [["Predictions", "Per gold-absent slot", "Share of all predicted slots", "Turns with at least one",
             "Per gold-absent slot, excluding type"]]
    for name, f in (("Rules, 399 turns", s["fills"]["baseline_rules"]), ("LLM A run 1, 399 turns", s["fills"]["llm"]),
                    ("LLM A, 5 x 200", a["fill"]), ("LLM B, 5 x 200", b["fill"]), ("LLM C, 5 x 200", c["fill"])):
        rows.append([name, f"{f['fills']}/{f['absent_opportunities']} = {pct(f['rate_per_absent_opportunity'])}",
                     f"{f['fills']}/{f['predicted_slots']} = {pct(f['share_of_predicted_slots'])}",
                     f"{f['turns_with_fill']}/{f['turns_scored']} = {pct(f['turn_rate'])}",
                     pct(f["without_type"]["rate_per_absent_opportunity"])])
    flow += table(rows, [0.22, 0.2, 0.21, 0.19, 0.18],
                  "Proxy: predicted where gold is empty. Turns that failed to parse are excluded. It includes label "
                  "gaps and misses wrong values on slots gold does fill.", bold_first_column=True)
    flow += s["narrative_fill"]
    return flow


def narrative(s) -> None:
    """Prose that interprets the tables. Written after the runs; numbers come from `s`."""
    from report_narrative import errors, fill, reliability
    s["narrative_reliability"] = reliability(s, Paragraph, BODY, bullets, pct, pts)
    s["narrative_fill"] = fill(s, Paragraph, BODY, bullets, pct, pts)
    s["narrative_errors"] = errors(s, Paragraph, BODY, bullets, pct, pts)


def part3(s) -> list:
    a = s["repeat"]["A_sampled"]
    llm, base = s["approaches"]["llm"], s["approaches"]["baseline_rules"]
    catch = s["catcher"]["llm"]["incorrect_fill"]
    values = {
        "llm_msa": pct(llm["mean_slot_accuracy"]), "llm_jga": pct(llm["jga"]),
        "d1": pct(s["by_depth"]["llm"]["user turn 1"]["jga"], 0),
        "d6": pct(s["by_depth"]["llm"]["user turns 6+"]["jga"], 0),
        "rules_dev": pct(s["rules_dev_jga"]), "rules_jga": pct(base["jga"]),
        "a_min": pct(a["jga_min"]), "a_max": pct(a["jga_max"]),
        "cat_p": pct(catch["precision"], 0), "cat_r": pct(catch["recall"], 0),
    }
    flow = [Paragraph("6. Written questions (Part 3)", H1)]
    for heading, paragraphs in PART3:
        block = [Paragraph(heading, H2)]
        block += [Paragraph(text.format(**values), BODY) for text in paragraphs]
        flow += block
    flow.append(Paragraph("Limitations", H2))
    flow.append(Paragraph(
        "One small model on one GPU; prompt chosen from few dev runs; 71 dialogues, so intervals are wide. "
        "MultiWOZ predates the model, so pretraining exposure is possible and this is not an unseen benchmark; "
        f"two test dialogues repeat train dialogues (without their {llm['excluded_duplicate_turns']} turns: rules "
        f"{pct(base['jga_excluding_train_duplicates'])}, LLM {pct(llm['jga_excluding_train_duplicates'])}). "
        "Gold labels are noisy, notably for <i>type</i>. The fill audit was labelled by the AI assistant that "
        "helped build this work (Claude Code), not by a human or a second rater. Rules latency and LLM latency "
        "were measured on a laptop that was also running light development work.", BODY))
    return flow


def build(path: Path) -> None:
    s = context()
    narrative(s)
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm,
                          topMargin=11 * mm, bottomMargin=13 * mm,
                          title="Hotel dialogue state tracking on MultiWOZ 2.2", author="Ayman Lakhnati",
                          invariant=True)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, 0, 0, 0, 0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=footer)])
    doc.build(part1(s) + [PageBreak()] + part2(s) + [PageBreak()] + part3(s))


def main() -> None:
    target = ROOT / "report" / "report.pdf"
    target.parent.mkdir(exist_ok=True)
    build(target)
    from pypdf import PdfReader
    pages = len(PdfReader(str(target)).pages)
    print(f"wrote {target.relative_to(ROOT)} ({pages} pages)")
    if not 2 <= pages <= 3:
        raise SystemExit(f"report must be 2 to 3 pages, got {pages}")


if __name__ == "__main__":
    main()
