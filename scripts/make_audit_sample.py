"""Draw the seeded sample of gold-absent fills for the manual audit.

    python scripts/make_audit_sample.py

See docs/audit_protocol.md. The sample shows no grounding flags.
"""

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo.analysis import gold_absent_fill  # noqa: E402
from travolgo.data import read_jsonl, write_jsonl  # noqa: E402

SIZE = 60
SEED = 20261205


def build_sample(root: Path) -> tuple[list[dict], int]:
    turns = read_jsonl(root / "data" / "eval" / "test_hotel.jsonl")
    rows = read_jsonl(root / "results" / "predictions" / "A_sampled_run1.jsonl")
    report = gold_absent_fill(turns, {r["key"]: r["parsed"] for r in rows})
    fills = sorted(report["examples"], key=lambda f: (f["key"], f["slot"]))
    by_key = {t["key"]: t for t in turns}
    picked = random.Random(SEED).sample(fills, min(SIZE, len(fills)))
    return ([{"id": number, **fill, "history": by_key[fill["key"]]["history"]}
             for number, fill in enumerate(picked, start=1)], len(fills))


def main() -> None:
    sample, population = build_sample(ROOT)
    write_jsonl(ROOT / "results" / "audit" / "fill_audit_sample.jsonl", sample)
    print(f"sampled {len(sample)} of {population} gold-absent fills")


if __name__ == "__main__":
    main()
