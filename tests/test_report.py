"""The PDF report: shape, reproducibility, content, monochrome print, and the
dialogue examples it cites."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
import reportlab
from pypdf import PdfReader
from pypdf.generic import ContentStream

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_report  # noqa: E402
from report_layout import BODY, CAPTION, FONT_DIR, NOTE, REFERENCE, TABLE_SIZE  # noqa: E402
from report_text import PART3  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.schema import SLOTS  # noqa: E402

REPORT = ROOT / "report" / "report.pdf"
# The environment that produced the committed PDF.
BUILD_REPORTLAB, BUILD_PLATFORM = "4.4.10", "win32"

FONT_SHA256 = {
    "STIXTwoText-Regular.ttf": "0566a1be411c0b2463fad8563b33f1c299442b8882c7fce9ef95e079f43233da",
    "STIXTwoText-Italic.ttf": "5a0ed1c0c1d3d4f83f2d00bcd4a0a991a7b0755beacee0a57b26762327a84c22",
    "STIXTwoText-Bold.ttf": "89adbb9907c40465e061f084598dbebd5a802e30c6e2d38612205b9c87281cae",
    "STIXTwoText-BoldItalic.ttf": "f11eced04bcd8919ad92ccc0251878be9a46fa45fa76c514e3abfbf605a3160f",
}


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    path = tmp_path_factory.mktemp("report") / "report.pdf"
    spare = build_report.build(path)
    assert len(spare) == 3 and min(spare) > -0.5
    return path


def page_texts(path) -> list:
    return [" ".join(page.extract_text().split()) for page in PdfReader(str(path)).pages]


def page_streams(path) -> list:
    return [page.get_contents().get_data() for page in PdfReader(str(path)).pages]


def operations(path):
    reader = PdfReader(str(path))
    for page in reader.pages:
        yield from ContentStream(page.get_contents(), reader).operations


@pytest.fixture(scope="module")
def text():
    return " ".join(page_texts(REPORT))


def test_three_a4_pages():
    pages = PdfReader(str(REPORT)).pages
    assert len(pages) == 3
    for page in pages:
        assert float(page.mediabox.width) == pytest.approx(595.2756, abs=0.01)
        assert float(page.mediabox.height) == pytest.approx(841.8898, abs=0.01)


def test_build_is_deterministic(fresh, tmp_path):
    again = tmp_path / "again.pdf"
    build_report.build(again)
    assert again.read_bytes() == fresh.read_bytes()


def test_committed_report_is_current(fresh):
    """Byte equality in the build environment. Elsewhere the compressed bytes may
    legitimately differ (another zlib), so the decompressed page streams must
    match; under another reportlab release, which may encode the same page
    differently, the text of every page must match."""
    if fresh.read_bytes() == REPORT.read_bytes():
        return
    if reportlab.Version == BUILD_REPORTLAB:
        assert sys.platform != BUILD_PLATFORM, "report/report.pdf is stale: run scripts/build_report.py"
        assert page_streams(fresh) == page_streams(REPORT)
    else:
        assert page_texts(fresh) == page_texts(REPORT)


def test_canonical_numbers(text):
    summary = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
    for key in ("baseline_rules", "llm"):
        assert f"{100 * summary['approaches'][key]['jga']:.1f}%" in text
    for expected in ("49.1%", "16.5%", "−32.6 points", "−40.1 to −25.0", "76.5%", "5.5%", "81.0%", "+1.5 points",
                     "−5.9 points", "19.9%", "4.8%", "401/2020", "99/2077", "153/200", "11/200", "162/200",
                     "75.3%", "62.3%", "94.3%", "23.8%", "Wilson 95% interval 61.0% to 82.9%", "$2.55", "$0.0028",
                     "$0.15/kWh", "44.0 W", "35 W", "45 W", "2026-12-05", "1.33 / 3.24 ms", "0.77 / 1.38 s",
                     "60.4%", "3,199", "3,464"):
        assert expected in text, expected


def test_required_content(text):
    for slot in SLOTS:
        assert slot.removeprefix("hotel-") in text
    assert len(PART3) == 4
    for heading, paragraphs in PART3:
        assert heading in text, heading
        assert len(paragraphs) >= 3
    for phrase in ("Abstract.", "Ayman Lakhnati", "5 December 2026", "post-hoc", "Limitations", "References",
                   "not checked by a human", "One AI labeller", "Re-running the model needs a GPU runner",
                   "10.18653/v1/2020.nlp4convai-1.13", "tag b5046", "Apache-2.0",
                   # hyphens must survive line setting
                   "re-evaluation", "cache-dependent", "Hand-Written"):
        assert phrase in text, phrase
    for number in range(1, 8):
        assert text.count(f"Table {number}") >= 2, f"Table {number} needs a caption and a reference"
    for number in range(1, 4):
        assert text.count(f"Figure {number}") >= 2, f"Figure {number} needs a caption and a reference"
    assert "travolgo-assessment" not in text


def test_black_and_grey_only():
    reader = PdfReader(str(REPORT))
    for page in reader.pages:
        resources = page["/Resources"]
        assert not resources.get("/XObject"), "figures must be vector marks, no images or forms"
        assert not resources.get("/Shading") and not resources.get("/Pattern")
        assert not page.get("/Annots")
    seen = 0
    for operands, operator in operations(REPORT):
        assert operator not in (b"cs", b"CS", b"sc", b"SC", b"scn", b"SCN", b"sh", b"BI", b"INLINE IMAGE")
        if operator in (b"rg", b"RG"):
            red, green, blue = (float(v) for v in operands)
            assert red == green == blue, operands
            seen += 1
        elif operator in (b"k", b"K"):
            assert [float(v) for v in operands[:3]] == [0, 0, 0], operands
    assert seen


def test_fonts_embedded_and_text_not_tiny():
    for name, digest in FONT_SHA256.items():
        assert hashlib.sha256((FONT_DIR / name).read_bytes()).hexdigest() == digest, name
    assert (FONT_DIR / "OFL.txt").exists()
    for page in PdfReader(str(REPORT)).pages:
        for reference in page["/Resources"]["/Font"].values():
            font = reference.get_object()
            assert "STIXTwoText" in font["/BaseFont"], font["/BaseFont"]
            assert "/FontFile2" in font["/FontDescriptor"].get_object()
    sizes = [float(operands[1]) for operands, operator in operations(REPORT) if operator == b"Tf"]
    assert min(sizes) >= 7.0
    assert BODY.fontSize >= 8.5
    assert min(TABLE_SIZE, CAPTION.fontSize, NOTE.fontSize, REFERENCE.fontSize) >= 7.0


def test_cited_dialogue_examples_match_the_records(text):
    turns = {t["key"]: t for t in read_jsonl(ROOT / "data" / "eval" / "test_hotel.jsonl")}

    def saved(name):
        return {r["key"]: r["parsed"] for r in read_jsonl(ROOT / "results" / "predictions" / f"{name}.jsonl")}

    llm, rules = saved("A_sampled_run1"), saved("baseline_rules")

    def gold(key):
        return {slot.removeprefix("hotel-"): values[0] for slot, values in turns[key]["gold"].items()}

    def out(rows, key):
        return {slot.removeprefix("hotel-"): value for slot, value in rows[key].items()}

    for key in ("SNG01884#6", "SNG0840#14", "SNG0840#2", "SNG01290#6", "SNG0866#6", "SNG0768#6"):
        assert key in text

    before, closing = "SNG01884.json#4", "SNG01884.json#6"
    assert set(out(llm, closing)) == {"bookday", "bookpeople", "bookstay"}
    for slot, value in (("area", "east"), ("internet", "yes"), ("stars", "4")):
        assert out(llm, before)[slot] == value == gold(before)[slot] == gold(closing)[slot]
    for key in (before, closing):
        assert gold(key)["parking"] == "yes" and gold(key)["pricerange"] == "dontcare"
        assert not {"parking", "pricerange"} & set(out(llm, key))
    assert "name" not in gold(before) and gold(closing)["name"] == "allenbell"
    assert "type" not in gold(before) and "type" not in gold(closing)
    others = [out(saved(f"A_sampled_run{run}"), closing) for run in range(2, 6)]
    assert sum(len(state) > 3 for state in others) == 3
    for run in range(1, 6):
        assert {"pricerange", "type", "stars", "parking"} <= set(out(saved(f"B_greedy_run{run}"), closing))

    restated = "SNG0840.json#14"
    assert out(llm, restated)["area"] == out(llm, restated)["name"] == "dontcare"
    assert "area" not in gold(restated) and gold(restated)["name"] == "huntingdon marriott"
    assert gold(restated)["bookstay"] == "3" and "bookstay" not in out(llm, restated)
    wifi = "SNG0840.json#2"
    assert gold(wifi)["internet"] == "yes" and out(llm, wifi)["internet"] == "dontcare"
    assert "type" not in gold(wifi) and out(rules, wifi)["type"] == "hotel"
    assert gold("SNG01290.json#0")["type"] == "hotel"
    sunday = "SNG01290.json#6"
    assert turns[sunday]["history"][-1]["text"].strip() == "Perhaps starting sunday instead?"
    assert gold(sunday)["bookday"] == "sunday" and out(llm, sunday)["bookday"] == "monday"
    party = "SNG0866.json#6"
    assert out(llm, party)["bookpeople"] == "dontcare" and "bookpeople" not in gold(party)
    fine = "SNG0768.json#6"
    assert "That will be fine" in turns[fine]["history"][-1]["text"]
    assert out(llm, fine)["internet"] == "yes" and "internet" not in gold(fine)
