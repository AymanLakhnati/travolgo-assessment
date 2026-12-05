"""Vector figures for the report, in black and grey only.

Series are told apart by marker shape, filled against open marks and line style,
with direct labels, so every figure reads in monochrome print.
"""

from reportlab.lib import colors
from reportlab.platypus import Flowable

from report_format import MINUS, num, pct, signed
from report_layout import BOLD, ITALIC, SERIF

INK = colors.black
GRID = colors.Color(0.80, 0.80, 0.80)
PAPER = colors.white
LABEL, SMALL = 7.5, 7.1


class Figure(Flowable):
    def __init__(self, height: float, painter):
        super().__init__()
        self.height, self.painter = height, painter

    def wrap(self, available_width, available_height):
        self.width = available_width
        return available_width, self.height

    def draw(self):
        self.canv.saveState()
        self.painter(self.canv, self.width, self.height)
        self.canv.restoreState()


def text(c, x, y, value, size=LABEL, font=SERIF, anchor="start"):
    c.setFillColor(INK)
    c.setFont(font, size)
    draw = {"start": c.drawString, "middle": c.drawCentredString, "end": c.drawRightString}[anchor]
    draw(x, y, value)


def boxed(c, x, y, value, size=LABEL, font=SERIF, anchor="start"):
    """Text on a white patch, so that gridlines do not strike through it."""
    span = c.stringWidth(value, font, size)
    left = x - {"start": 0, "middle": span / 2, "end": span}[anchor]
    c.setFillColor(PAPER)
    c.rect(left - 1.0, y - 2.0, span + 2.0, size + 1.4, stroke=0, fill=1)
    text(c, x, y, value, size, font, anchor)


def line(c, x1, y1, x2, y2, weight=0.5, color=INK, dash=None):
    c.setStrokeColor(color)
    c.setLineWidth(weight)
    c.setDash(*(dash or ([],)))
    c.line(x1, y1, x2, y2)
    c.setDash([])


def marker(c, x, y, shape: str, filled: bool, size: float = 2.5):
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.setFillColor(INK if filled else PAPER)
    if shape == "circle":
        c.circle(x, y, size, stroke=1, fill=1)
        return
    if shape == "square":
        c.rect(x - size * 0.92, y - size * 0.92, 1.84 * size, 1.84 * size, stroke=1, fill=1)
        return
    path = c.beginPath()
    if shape == "diamond":
        r = size * 1.3
        points = [(x - r, y), (x, y + r), (x + r, y), (x, y - r)]
    else:  # triangle
        r = size * 1.35
        points = [(x - r, y - r * 0.7), (x + r, y - r * 0.7), (x, y + r * 0.95)]
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    c.drawPath(path, stroke=1, fill=1)


def whisker(c, scale, low, high, y, cap=2.6):
    line(c, scale(low), y, scale(high), y, 0.9)
    for end in (low, high):
        line(c, scale(end), y - cap, scale(end), y + cap, 0.9)


def _forest_panel(c, x, width, height, title, rows, domain, ticks, axis_title, label_width, value_width, zero):
    left, right = x + label_width, x + width - value_width
    scale = lambda v: left + (v - domain[0]) / (domain[1] - domain[0]) * (right - left)
    text(c, x, height - 8, title, 7.8, BOLD)
    line(c, x, height - 12, x + width, height - 12, 0.4)
    top, step, axis = height - 22.0, 13.0, 21.0
    for tick in ticks:
        line(c, scale(tick), axis, scale(tick), height - 15, 0.4, GRID)
        text(c, scale(tick), axis - 9.5, f"{tick:.0f}".replace("-", MINUS), SMALL, anchor="middle")
        line(c, scale(tick), axis, scale(tick), axis - 2.2, 0.5)
    if zero:
        line(c, scale(0), axis, scale(0), height - 15, 0.8, INK, ([2.2, 1.8],))
    line(c, left, axis, right, axis, 0.6)
    text(c, (left + right) / 2, axis - 19, axis_title, SMALL, ITALIC, "middle")
    for index, row in enumerate(rows):
        y = top - index * step
        text(c, x, y - 2.4, row["label"])
        if row.get("ci"):
            whisker(c, scale, row["ci"][0], row["ci"][1], y)
        marker(c, scale(row["value"]), y, row["shape"], row["filled"], 2.7)
        text(c, x + width, y - 2.4, row["shown"], LABEL, anchor="end")


def accuracy_figure(s) -> Figure:
    """Joint goal accuracy with intervals, and the three paired differences."""
    base, llm, empty = (s["approaches"][k] for k in ("baseline_rules", "llm", "always_empty"))
    levels = []
    for label, m, shape, filled in (("Rules", base, "circle", True), ("LLM (A, run 1)", llm, "square", False),
                                    ("Always empty", empty, "triangle", False)):
        ci = m.get("jga_ci", {}).get("ci95")
        shown = f"{num(m['jga'])}  [{num(ci[0])}, {num(ci[1])}]" if ci else num(m["jga"])
        levels.append({"label": label, "value": 100 * m["jga"], "ci": ci and [100 * v for v in ci],
                       "shape": shape, "filled": filled, "shown": shown})
    differences = []
    sample = s["data"]["repeat_sample_turns"]
    total = s["data"]["test_user_turns"]
    for label, d in ((f"LLM {MINUS} rules ({total})", s["llm_minus_baseline_jga"]),
                     (f"B greedy {MINUS} A ({sample})", s["interventions"]["B_greedy_minus_A_sampled_jga"]),
                     (f"C grammar {MINUS} A ({sample})", s["interventions"]["C_grammar_minus_A_sampled_jga"])):
        low, high = d["ci95"]
        differences.append({"label": label, "value": 100 * d["estimate"], "ci": [100 * low, 100 * high],
                            "shape": "diamond", "filled": low > 0 or high < 0,
                            "shown": f"{signed(d['estimate'])}  [{signed(low)}, {signed(high)}]"})
    data = s["data"]

    def paint(c, width, height):
        half = (width - 18) / 2
        _forest_panel(c, 0, half - 3, height,
                      f"(a) JGA, all {total} turns ({data['test_dialogues']} dialogues)", levels,
                      (0, 60), (0, 20, 40, 60), "joint goal accuracy, %", 62, 69, False)
        _forest_panel(c, half + 15, width - half - 15, height,
                      "(b) Paired differences in JGA (turns)", differences,
                      (-45, 10), (-40, -20, 0), "difference, percentage points", 88, 76, True)

    return Figure(76, paint)


def depth_figure(s) -> Figure:
    """Joint goal accuracy by position of the user turn in its dialogue."""
    base, llm = s["by_depth"]["baseline_rules"], s["by_depth"]["llm"]
    names = list(llm)

    def paint(c, width, height):
        left, right, bottom, top = 24.0, width - 31.0, 25.0, height - 5.0
        xs = [left + 16 + i * (right - left - 28) / (len(names) - 1) for i in range(len(names))]
        scale = lambda v: bottom + v / 80 * (top - bottom)
        for tick in (0, 20, 40, 60, 80):
            line(c, left, scale(tick), right, scale(tick), 0.4 if tick else 0.6, GRID if tick else INK)
            text(c, left - 4, scale(tick) - 2.4, f"{tick}", SMALL, anchor="end")
        c.saveState()
        c.translate(6.5, (bottom + top) / 2)
        c.rotate(90)
        text(c, 0, 0, "JGA, %", SMALL, ITALIC, "middle")
        c.restoreState()
        for x, name in zip(xs, names):
            label = name.removeprefix("user turns ").removeprefix("user turn ").replace("-", "–")
            text(c, x, bottom - 9.5, label, SMALL, anchor="middle")
            text(c, x, bottom - 18, f"n = {llm[name]['n']}", SMALL, anchor="middle")
        text(c, 0, bottom - 9.5, "user turn", SMALL, ITALIC)
        for series, shape, filled, dash, label, above in (
                (base, "circle", True, None, "Rules", True),
                (llm, "square", False, ([3.2, 2.0],), "LLM", False)):
            ys = [scale(100 * series[name]["jga"]) for name in names]
            for i in range(len(names) - 1):
                line(c, xs[i], ys[i], xs[i + 1], ys[i + 1], 1.2, INK, dash)
            for i, (x, y) in enumerate(zip(xs, ys)):
                marker(c, x, y, shape, filled, 2.7)
                shown = num(series[names[i]]["jga"])
                if above:
                    text(c, x + (4 if i == 0 else 0), y + 5.0, shown, SMALL, anchor="start" if i == 0 else "middle")
                elif i == 0:
                    text(c, x - 5, y - 4.5, shown, SMALL, anchor="end")
                elif i == len(names) - 1:
                    text(c, x, y + 5.2, shown, SMALL, anchor="middle")
                else:
                    text(c, x + 5, y + 4.4, shown, SMALL)
            text(c, xs[-1] + 9, ys[-1] + (-2.4 if above else 1.8), label, LABEL, BOLD)

    return Figure(94, paint)


def reliability_figure(s) -> Figure:
    """Share of turns that change across seeds against accuracy of each run."""
    repeat = s["repeat"]
    a, b, c_ = (repeat[k] for k in ("A_sampled", "B_greedy", "C_grammar"))

    def paint(c, width, height):
        left, right, bottom, top = 26.0, width - 6.0, 25.0, height - 5.0
        low, high = 10.0, 30.0
        zero = left + 8.0  # inset so the spread markers of a low-variation condition clear the axis
        sx = lambda v: zero + v / 100 * (right - zero)
        sy = lambda v: bottom + (v - low) / (high - low) * (top - bottom)
        for tick in (10, 15, 20, 25, 30):
            line(c, left, sy(tick), right, sy(tick), 0.4, GRID)
            text(c, left - 4, sy(tick) - 2.4, f"{tick}", SMALL, anchor="end")
        line(c, left, bottom, right, bottom, 0.6)
        for tick in (0, 20, 40, 60, 80, 100):
            line(c, sx(tick), bottom, sx(tick), bottom - 2.2, 0.5)
            text(c, sx(tick), bottom - 10, f"{tick}", SMALL, anchor="middle")
        text(c, (left + right) / 2, bottom - 20, "turns whose state changed across the five seeds, %", SMALL,
             ITALIC, "middle")
        c.saveState()
        c.translate(6.5, (bottom + top) / 2)
        c.rotate(90)
        text(c, 0, 0, "JGA of each run, %", SMALL, ITALIC, "middle")
        c.restoreState()
        for run, shape, filled, spread in ((a, "circle", True, 3.7), (b, "square", False, 6.2),
                                           (c_, "triangle", False, 3.7)):
            centre = sx(100 * run["any_change_fraction"])
            reach = 2 * spread + 3.5
            line(c, max(left, centre - reach), sy(100 * run["jga_mean"]), centre + reach, sy(100 * run["jga_mean"]), 0.5)
            for index, value in enumerate(run["per_run_jga"]):
                marker(c, centre + (index - 2) * spread, sy(100 * value), shape, filled, 2.2)

        def label(x, y, name, run, anchor):
            boxed(c, x, y, name, LABEL, BOLD, anchor)
            boxed(c, x, y - 9, f"{pct(run['any_change_fraction'])} changed, mean {pct(run['jga_mean'])}", SMALL,
                  anchor=anchor)

        label(sx(0) + 3, sy(23.5) + 16.5, "B greedy (squares)", b, "start")
        label(sx(76.5) - 17, sy(22.0) + 5, "A sampled (circles)", a, "end")
        label(sx(81.0) - 17, sy(16.1) - 1, "C grammar (triangles)", c_, "end")
        boxed(c, right, sy(28.9), f"Rules on the same {a['n_turns']} turns: {pct(a['baseline_jga_on_sample'])},",
              SMALL, ITALIC, "end")
        boxed(c, right, sy(28.9) - 8.8, "deterministic code (above this scale)", SMALL, ITALIC, "end")

    return Figure(102, paint)
