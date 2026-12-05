"""Build report/report.pdf from results/summary.json.

    python scripts/make_tables.py && python scripts/build_report.py

Three A4 pages, black and white, with vector figures. Measured numbers are read
from the replayed summary; the prose lives in scripts/report_narrative.py and
scripts/report_text.py, layout in scripts/report_layout.py, figures in
scripts/report_figures.py and tables in scripts/report_tables.py. The build is
offline and byte-stable (reportlab invariant mode, vendored fonts).
"""

import json
import sys
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import report_narrative as prose  # noqa: E402
import report_tables as tables  # noqa: E402
from report_figures import accuracy_figure, depth_figure, reliability_figure  # noqa: E402
from report_layout import (AFFILIATION, AUTHOR, BODY, H1, H2, ITALIC, MARGIN_BOTTOM, MARGIN_TOP,  # noqa: E402
                           MARGIN_X, PAGE_HEIGHT, PAGE_WIDTH, SERIF, TITLE, Block, Full, Rule, Window,
                           caption, compose_page, para)
from report_text import PART3  # noqa: E402
from travolgo import baseline  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.prompt import parse_output  # noqa: E402
from travolgo.score import evaluate  # noqa: E402

AUTHOR_NAME = "Ayman Lakhnati"
DATE = "5 December 2026"
TITLE_TEXT = "Tracking Hotel Booking Constraints:<br/>Hand-Written Rules against a Small Local Language Model"
SHORT_TITLE = "Tracking hotel booking constraints: rules against a small local language model"
PAGES = 3
SECOND_PAGE_UPPER = 222.0  # height of the text window between Tables 2 and 4


def dev_scores() -> dict:
    """Dev-split facts quoted in the text, recomputed offline from saved files."""
    dev = read_jsonl(ROOT / "data" / "eval" / "dev_hotel.jsonl")
    by_key = {t["key"]: t for t in dev}
    variants = []
    for path in sorted((ROOT / "results" / "dev_selection").glob("*.jsonl")):
        rows = read_jsonl(path)
        preds = {r["key"]: parse_output(r["raw"]) if "raw" in r else r["parsed"] for r in rows}
        variants.append(evaluate([by_key[k] for k in preds], preds)["jga"])
    return {
        "rules_dev_jga": evaluate(dev, {t["key"]: baseline.predict(t["history"]) for t in dev})["jga"],
        "dev_jga_range": (min(variants), max(variants)),
        "dev_turns": len(dev),
        "dev_dialogues": len({t["dialogue_id"] for t in dev}),
    }


def context() -> dict:
    summary = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
    summary.update(dev_scores())
    return summary


def figure(number: int, drawing, text: str) -> Block:
    return Block(drawing, caption(f"Figure {number}", text), gap=3.0)


def written(s) -> list:
    values = prose.written_values(s)
    flow = [para("6&nbsp;&nbsp;Written answers (Part 3)", H1)]
    for number, (heading, paragraphs) in enumerate(PART3, start=1):
        flow.append(para(f"6.{number}&nbsp;&nbsp;{heading}", H2))
        flow += [para(text.format(**values), BODY) for text in paragraphs]
    return flow


def pages(s) -> list:
    data = s["data"]
    total, sample = data["test_user_turns"], data["repeat_sample_turns"]
    fig1 = figure(1, accuracy_figure(s),
                  f"Joint goal accuracy (JGA) with 95% dialogue-bootstrap intervals. (b) uses all {total} turns "
                  f"for the model against the rules, and the {sample} repeated turns (five-seed means) for B and C "
                  "against A. Filled diamonds: interval excludes zero.")
    fig2 = figure(2, depth_figure(s),
                  f"Joint goal accuracy by position of the user turn in its dialogue, all {total} turns. Rules: "
                  "solid line, filled circles. LLM (A, run 1): dashed line, open squares.")
    fig3 = figure(3, reliability_figure(s),
                  f"Variation against accuracy on the same {sample} turns. Each marker is one run, offset "
                  "sideways around its condition's value so that equal results stay visible; the thin line is "
                  "the mean of five runs. The vertical axis starts at 10%.")

    title = [para(TITLE_TEXT, TITLE),
             para(AUTHOR_NAME, AUTHOR),
             para(f"TravolGo AI/ML intern take-home&nbsp;&nbsp;·&nbsp;&nbsp;{DATE}", AFFILIATION),
             Rule(0.9, before=3.5, after=4)]
    first = [Full(*title, *prose.abstract(s), Rule(0.45, before=4, after=0)), Window(), Full(fig1),
             Full(tables.overall(s, 1))]
    second = [Full(tables.per_slot(s, 2)), Window(height=SECOND_PAGE_UPPER), Full(tables.reliability(s, 4)),
              Window()]
    third = [Full(tables.fills(s, 5), tables.grounding(s, 6)), Window(last=True, lead=(tables.audit(s, 7),))]
    stream = [*prose.introduction(s), *prose.methods(s), *prose.results_overall(s), *prose.errors(s), fig2,
              tables.transitions(s, 3), *prose.reliability(s), fig3, *prose.fill(s),
              *written(s), *prose.limitations(s), *prose.references(s)]
    return [first, second, third], stream


def furniture(canvas, number: int) -> None:
    canvas.setFillColorRGB(0, 0, 0)
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setFont(SERIF, 8)
    canvas.drawCentredString(PAGE_WIDTH / 2, MARGIN_BOTTOM - 18, str(number))
    if number > 1:
        top = PAGE_HEIGHT - MARGIN_TOP + 13
        canvas.setFont(ITALIC, 7.6)
        canvas.drawString(MARGIN_X, top, SHORT_TITLE)
        canvas.drawRightString(PAGE_WIDTH - MARGIN_X, top, f"{AUTHOR_NAME}, {DATE}")
        canvas.setLineWidth(0.35)
        canvas.line(MARGIN_X, top - 4.5, PAGE_WIDTH - MARGIN_X, top - 4.5)


def build(path: Path) -> list:
    """Write the report to `path`; returns the unused height of each page."""
    s = context()
    layout, stream = pages(s)
    if len(layout) != PAGES:
        raise RuntimeError(f"report must have {PAGES} pages")
    canvas = Canvas(str(path), pagesize=(PAGE_WIDTH, PAGE_HEIGHT), invariant=1, pageCompression=1,
                    initialFontName=SERIF, initialFontSize=8.7, lang="en")
    canvas.setTitle("Tracking hotel booking constraints: rules against a small local language model")
    canvas.setAuthor(AUTHOR_NAME)
    canvas.setSubject("Hotel-domain dialogue state tracking on MultiWOZ 2.2")
    canvas.setCreator("scripts/build_report.py")
    spare = []
    for number, bands in enumerate(layout, start=1):
        furniture(canvas, number)
        stream, unused = compose_page(canvas, bands, stream, f"page {number}")
        spare.append(unused)
        canvas.showPage()
    if stream:
        raise RuntimeError(f"{len(stream)} text elements were left unplaced")
    canvas.save()
    return spare


def main() -> None:
    target = ROOT / "report" / "report.pdf"
    target.parent.mkdir(exist_ok=True)
    spare = build(target)
    from pypdf import PdfReader
    count = len(PdfReader(str(target)).pages)
    unused = ", ".join(f"{value:.0f}" for value in spare)
    print(f"wrote {target.relative_to(ROOT)} ({count} pages; unused height per page: {unused} pt)")
    if count != PAGES:
        raise SystemExit(f"report must be exactly {PAGES} pages, got {count}")


if __name__ == "__main__":
    main()
