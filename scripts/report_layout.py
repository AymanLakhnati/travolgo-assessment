"""Typography and a small deterministic page composer for the report.

A page is a list of bands: full-width blocks, or windows onto a two-column text
stream. Every page is composed explicitly, so content that does not fit raises
an error instead of silently spilling onto a fourth page.
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, Table, TableStyle

FONT_DIR = Path(__file__).resolve().parent / "report_assets" / "fonts"
SERIF, ITALIC, BOLD, BOLDITALIC = ("STIXTwoText", "STIXTwoText-Italic", "STIXTwoText-Bold",
                                   "STIXTwoText-BoldItalic")


def register_fonts() -> None:
    """Register the vendored STIX Two Text faces (SIL OFL); see report_assets/README.md."""
    if SERIF in pdfmetrics.getRegisteredFontNames():
        return
    for name, style in ((SERIF, "Regular"), (ITALIC, "Italic"), (BOLD, "Bold"), (BOLDITALIC, "BoldItalic")):
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / f"STIXTwoText-{style}.ttf")))
    pdfmetrics.registerFontFamily(SERIF, normal=SERIF, bold=BOLD, italic=ITALIC, boldItalic=BOLDITALIC)


register_fonts()

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 37.0, 34.0, 36.0
WIDTH = PAGE_WIDTH - 2 * MARGIN_X
GUTTER = 14.0
COLUMN = (WIDTH - GUTTER) / 2
INK = colors.black

BODY = ParagraphStyle("body", fontName=SERIF, fontSize=8.5, leading=9.9, textColor=INK, alignment=TA_JUSTIFY,
                      allowWidows=0, allowOrphans=0, spaceAfter=2.2, spaceShrinkage=0.06,
                      hyphenationLang="")
INDENTED = ParagraphStyle("indented", parent=BODY, firstLineIndent=10)
ITEM = ParagraphStyle("item", parent=BODY, leftIndent=9, bulletIndent=0, bulletFontName=SERIF,
                      bulletFontSize=8.5, spaceAfter=1.4)
H1 = ParagraphStyle("h1", parent=BODY, fontName=BOLD, fontSize=10.0, leading=11.8, alignment=TA_LEFT,
                    spaceBefore=4.5, spaceAfter=2.6)
H1.keepWithNext = 1
H2 = ParagraphStyle("h2", parent=BODY, fontName=BOLDITALIC, fontSize=8.7, leading=10.3, alignment=TA_LEFT,
                    spaceBefore=2.2, spaceAfter=1.5)
H2.keepWithNext = 1
TITLE = ParagraphStyle("title", parent=BODY, fontName=BOLD, fontSize=16.0, leading=18.6, alignment=TA_CENTER,
                       spaceAfter=4)
AUTHOR = ParagraphStyle("author", parent=BODY, fontSize=10, leading=12.5, alignment=TA_CENTER, spaceAfter=1)
AFFILIATION = ParagraphStyle("affiliation", parent=BODY, fontName=ITALIC, fontSize=8.6, leading=10.6,
                             alignment=TA_CENTER, spaceAfter=0)
ABSTRACT = ParagraphStyle("abstract", parent=BODY, fontSize=8.6, leading=10.3, leftIndent=24, rightIndent=24,
                          spaceAfter=0)
CAPTION = ParagraphStyle("caption", parent=BODY, fontSize=7.5, leading=8.8, spaceAfter=0)
NOTE = ParagraphStyle("note", parent=CAPTION, fontSize=7.1, leading=8.4)
REFERENCE = ParagraphStyle("reference", parent=BODY, fontSize=7.2, leading=8.5, alignment=TA_LEFT,
                           leftIndent=13, firstLineIndent=-13, spaceAfter=1.0, uriWasteReduce=0.3)

TABLE_SIZE, TABLE_LEADING = 7.3, 8.4


def para(text: str, style=BODY) -> Paragraph:
    return Paragraph(text, style)


def items(texts: list) -> list:
    return [Paragraph(text, ITEM, bulletText="•") for text in texts]


class Rule(Flowable):
    def __init__(self, weight: float = 0.5, before: float = 0.0, after: float = 0.0, inset: float = 0.0):
        super().__init__()
        self.weight, self.before, self.after, self.inset = weight, before, after, inset

    def wrap(self, available_width, available_height):
        self.width, self.height = available_width, self.before + self.after + self.weight
        return self.width, self.height

    def draw(self):
        self.canv.setStrokeColor(INK)
        self.canv.setLineWidth(self.weight)
        y = self.after + self.weight / 2
        self.canv.line(self.inset, y, self.width - self.inset, y)


class Block(Flowable):
    """Children that stay together (a table or figure with its caption)."""

    def __init__(self, *children, gap: float = 2.4, before: float = 2.0, after: float = 4.0):
        super().__init__()
        self.children, self.gap = list(children), gap
        self.spaceBefore, self.spaceAfter = before, after

    def wrap(self, available_width, available_height):
        self.sizes = [child.wrap(available_width, 10000)[1] for child in self.children]
        self.width = available_width
        self.height = sum(self.sizes) + self.gap * (len(self.children) - 1)
        return self.width, self.height

    def draw(self):
        y = self.height
        for child, height in zip(self.children, self.sizes):
            y -= height
            child.drawOn(self.canv, 0, y)
            y -= self.gap


def caption(label: str, text: str, style=CAPTION) -> Paragraph:
    return Paragraph(f"<b>{label}.</b> {text}", style)


def booktabs(rows: list, widths: list, width: float, header_rows: int = 1, spans: tuple = (),
             align: str = "R", rules_after: tuple = (), left_columns: int = 1, pad: float = 2.6) -> Table:
    """A table with three horizontal rules and no vertical lines or fills.

    `widths` are relative. `spans` are (row, first column, last column) header
    spans, each underlined. `rules_after` lists body rows followed by a thin rule.
    """
    total = sum(widths)
    table = Table(rows, colWidths=[width * w / total for w in widths],
                  rowHeights=[TABLE_LEADING * max(str(c).count("\n") + 1 for c in row) + 1.9 for row in rows])
    last_header = header_rows - 1
    style = [
        ("FONT", (0, 0), (-1, -1), SERIF, TABLE_SIZE, TABLE_LEADING),
        ("FONT", (0, 0), (-1, last_header), BOLD, TABLE_SIZE, TABLE_LEADING),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("ALIGN", (0, 0), (-1, -1), {"R": "RIGHT", "C": "CENTER"}[align]),
        ("ALIGN", (0, 0), (left_columns - 1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, last_header), "BOTTOM"),
        ("VALIGN", (0, header_rows), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 0.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.3),
        ("LEFTPADDING", (0, 0), (-1, -1), pad),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (0, -1), 1.0),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 1.0),
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, INK),
        ("LINEBELOW", (0, last_header), (-1, last_header), 0.45, INK),
        ("LINEBELOW", (0, -1), (-1, -1), 0.9, INK),
    ]
    for row, first, last in spans:
        style += [("SPAN", (first, row), (last, row)), ("ALIGN", (first, row), (last, row), "CENTER"),
                  ("LINEBELOW", (first, row), (last, row), 0.35, INK)]
    for row in rules_after:
        style.append(("LINEBELOW", (0, row), (-1, row), 0.35, INK))
    table.setStyle(TableStyle(style))
    return table


# --- composition --------------------------------------------------------------


class LayoutError(RuntimeError):
    pass


class Full:
    """Blocks set across the full text width."""

    def __init__(self, *flowables):
        self.flowables = list(flowables)


class Window:
    """A two-column window onto the running text.

    The text is one stream that continues from window to window, across pages.
    A window takes `height` points, or all the room the page has left. The last
    window of the document is balanced and must hold everything that remains.
    """

    def __init__(self, height: float | None = None, last: bool = False, lead: tuple = ()):
        self.height, self.last, self.lead = height, last, list(lead)


def _is_heading(item) -> bool:
    return bool(getattr(getattr(item, "style", None), "keepWithNext", 0))


def _strands_heading(queue: list, width: float, room: float) -> bool:
    """Would placing the heading queue[0] leave it, or the headings under it,
    without at least two lines of the text they introduce?"""
    index = 1
    while index < len(queue) and _is_heading(queue[index]):
        item = queue[index]
        room -= item.getSpaceBefore() + item.wrap(width, 10000)[1] + item.getSpaceAfter()
        index += 1
    if room < 0:
        return True
    if index == len(queue):
        return False
    follower = queue[index]
    if follower.wrap(width, 10000)[1] <= room:
        return False
    return not isinstance(follower, Paragraph) or len(follower.split(width, room)) < 2


def _fill(flowables: list, width: float, height: float):
    """Place flowables into one column. Returns (placed, remaining, used height).

    A Block (figure or table) that does not fit is floated: the text after it
    moves up and the block leads the next column.
    """
    queue, placed, floated, used, pending = list(flowables), [], [], 0.0, 0.0
    while queue:
        item = queue[0]
        before = max(item.getSpaceBefore() - pending, 0) if placed else 0.0
        offset = used + pending + before
        item_height = item.wrap(width, 10000)[1]
        if offset + item_height <= height + 0.01:
            if _is_heading(item) and _strands_heading(queue, width, height - offset - item_height
                                                     - item.getSpaceAfter()):
                break
            placed.append((item, offset, item_height))
            used, pending = offset + item_height, item.getSpaceAfter()
            queue.pop(0)
            continue
        if isinstance(item, Block) and len(floated) < 2:
            floated.append(queue.pop(0))
            continue
        parts = item.split(width, height - offset) if isinstance(item, Paragraph) else []
        if len(parts) == 2:
            head_height = parts[0].wrap(width, 10000)[1]
            placed.append((parts[0], offset, head_height))
            used, pending = offset + head_height, 0.0
            queue[0] = parts[1]
        break
    return placed, floated + queue, used


def _two_columns(flowables: list, height: float):
    left, rest, left_used = _fill(flowables, COLUMN, height)
    right, rest, right_used = _fill(rest, COLUMN, height)
    return left, right, rest, max(left_used, right_used)


def _balance(flowables: list, available: float):
    """Shortest two-column setting of the remaining text, or None if too long."""
    if _two_columns(flowables, available)[2]:
        return None
    low, high = 0.0, available
    while high - low > 0.25:
        middle = (low + high) / 2
        if _two_columns(flowables, middle)[2]:
            low = middle
        else:
            high = middle
    return _two_columns(flowables, high)


def compose_page(canvas, bands: list, stream: list, name: str, max_stretch: float = 8.0):
    """Draw one page. Returns (rest of the text stream, unused height in points)."""
    available = PAGE_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM
    fixed = {}
    for index, band in enumerate(bands):
        if isinstance(band, Full):
            placed, over, height = _fill(band.flowables, WIDTH, 10000)
            fixed[index] = (placed, height, band.flowables[-1].getSpaceAfter())
    plan, used = [], 0.0
    for index, band in enumerate(bands):
        if isinstance(band, Full):
            placed, height, after = fixed[index]
            plan.append(([(MARGIN_X, placed)], height, after))
        else:
            below = sum(h + a for i, (_, h, a) in fixed.items() if i > index)
            gap = 5.0 if index < len(bands) - 1 else 0.0
            room = available - used - below - gap
            if band.height is not None:
                room = min(room, band.height)
            if room < 20:
                raise LayoutError(f"{name}: no room left for the text window ({room:.0f} pt)")
            stream = band.lead + stream
            if band.last:
                result = _balance(stream, room)
                if result is None:
                    over = _two_columns(stream, room)[2]
                    need = sum(f.wrap(COLUMN, 10000)[1] + f.getSpaceAfter() for f in over)
                    raise LayoutError(f"{name}: text overflows by about {need:.0f} column points")
            else:
                result = _two_columns(stream, room)
            left, right, stream, height = result
            plan.append(([(MARGIN_X, left), (MARGIN_X + COLUMN + GUTTER, right)], height, 5.0))
        used += plan[-1][1] + (plan[-1][2] if index < len(bands) - 1 else 0.0)
    spare = available - used
    if spare < -0.5:
        raise LayoutError(f"{name}: full-width material overflows by {-spare:.0f} pt")
    stretch = min(max_stretch, max(spare, 0) / (len(plan) - 1)) if len(plan) > 1 else 0.0
    top = PAGE_HEIGHT - MARGIN_TOP
    for columns, height, after in plan:
        for x, column in columns:
            for item, offset, item_height in column:
                item.drawOn(canvas, x, top - offset - item_height)
        top -= height + after + stretch
    return stream, spare - stretch * (len(plan) - 1)
