"""Run the rules baseline on the 399 test turns and save predictions with latency.

    python scripts/run_baseline.py

Each turn's latency is the median of 5 timed calls on this machine's CPU.
"""

import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo import baseline  # noqa: E402
from travolgo.data import read_jsonl, write_jsonl  # noqa: E402
from travolgo.llm import utc_now  # noqa: E402


def main() -> None:
    turns = read_jsonl(ROOT / "data" / "eval" / "test_hotel.jsonl")
    baseline.predict(turns[0]["history"])  # load the gazetteer outside the timings
    rows = []
    for turn in turns:
        timings = []
        for _ in range(5):
            started = time.perf_counter()
            parsed = baseline.predict(turn["history"])
            timings.append(time.perf_counter() - started)
        rows.append({"key": turn["key"], "parsed": parsed,
                     "latency_s": round(statistics.median(timings), 7),
                     "finished_at": utc_now(), "python": platform.python_version()})
    write_jsonl(ROOT / "results" / "predictions" / "baseline_rules.jsonl", rows)
    print(f"wrote {len(rows)} baseline predictions")


if __name__ == "__main__":
    main()
