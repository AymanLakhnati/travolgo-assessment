"""Number formatting shared by the report modules. Every figure shown comes from
the replayed summary and passes through one of these."""

MINUS = "−"


def pct(value, digits: int = 1) -> str:
    return "n/a" if value is None else f"{100 * value:.{digits}f}%"


def num(value, digits: int = 1) -> str:
    """A percentage-point number without the percent sign."""
    return f"{100 * value:.{digits}f}"


def signed(value, digits: int = 1) -> str:
    """A signed difference of two proportions, in percentage points."""
    text = f"{100 * value:+.{digits}f}"
    return text.replace("-", MINUS)


def interval(ci, digits: int = 1) -> str:
    return f"{num(ci[0], digits)} to {num(ci[1], digits)}"


def points(difference: dict) -> str:
    low, high = difference["ci95"]
    return f"{signed(difference['estimate'])} points (95% CI {signed(low)} to {signed(high)})"


def usd(value) -> str:
    return f"${value:.4f}" if value < 0.1 else f"${value:.2f}"


def latency(summary: dict) -> str:
    """Median / p95 in the unit that suits the size."""
    median, p95 = summary["median_s"], summary["p95_s"]
    if median < 0.05:
        return f"{1000 * median:.2f} / {1000 * p95:.2f} ms"
    return f"{median:.2f} / {p95:.2f} s"


def short(slot: str) -> str:
    return slot.removeprefix("hotel-")


def listing(words: list) -> str:
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]
