"""Run the frozen LLM experiment (3,199 independent predictions), resumably.

    python scripts/run_experiment.py --runtime <runtime directory>
    python scripts/run_experiment.py --runtime <runtime directory> --preflight

<runtime directory> is what scripts/fetch_runtime.py created. Predictions are
appended one per line to results/predictions/; re-running the command skips
finished (config, turn) pairs and refuses to mix configurations. A heartbeat is
written to logs/experiment_log.md every five minutes.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo import experiment as E  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.llm import (LlamaServer, append_row, config_hash, file_sha256, load_done,  # noqa: E402
                          predict_one, prompt_fingerprint, text_sha256, utc_now)
from travolgo.prompt import build_grammar  # noqa: E402

LOG = ROOT / "logs" / "experiment_log.md"
RESULTS = ROOT / "results"
HEARTBEAT_SECONDS = 300


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"- {utc_now()} {message}"
    with LOG.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
    print(line, flush=True)


class PowerSampler(threading.Thread):
    """Record GPU board power every 10 s for the energy estimate (if available)."""

    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path = path
        self.stop = threading.Event()

    def run(self):
        query = ["nvidia-smi", "--query-gpu=power.draw,utilization.gpu,memory.used",
                 "--format=csv,noheader,nounits"]
        while not self.stop.is_set():
            try:
                out = subprocess.run(query, capture_output=True, text=True, timeout=20).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            if out:
                if not self.path.exists():
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text("utc,power_w,gpu_util_pct,memory_mib\n", encoding="utf-8")
                with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(f"{utc_now()},{out.splitlines()[0].replace(' ', '')}\n")
            self.stop.wait(10)


def build_config(condition: str, run: int, seed: int, data_sha: str) -> dict:
    sampling = E.sampling_for(condition, seed)
    grammar = sampling.pop("grammar", None)
    return {
        "condition": condition, "run": run, "seed": seed,
        "sampling": sampling,
        "grammar_sha256": text_sha256(grammar) if grammar else None,
        "prompt_sha256": prompt_fingerprint(),
        "eval_data_sha256": data_sha,
        "server_args": E.SERVER_ARGS,
        "model": E.MODEL,
        "runtime": E.RUNTIME,
    }


def paths(runtime: Path):
    binary = runtime / f"llama-{E.RUNTIME['tag']}"
    model = runtime / "models" / E.MODEL["file"]
    actual = file_sha256(model)
    if actual != E.MODEL["sha256"]:
        raise SystemExit(f"model checksum mismatch: {actual}")
    return binary, model


def preflight(server: LlamaServer) -> None:
    """Dev-only checks that seeds, greedy decoding and the grammar behave as claimed."""
    turns = read_jsonl(ROOT / "data" / "eval" / "dev_hotel.jsonl")[::40]
    sample = lambda condition, seed: [predict_one(server, t, E.sampling_for(condition, seed))["raw"] for t in turns]
    first, again, other = sample("A_sampled", 101), sample("A_sampled", 101), sample("A_sampled", 202)
    greedy_a, greedy_b = sample("B_greedy", 101), sample("B_greedy", 202)
    constrained = [predict_one(server, t, E.sampling_for("C_grammar", 303)) for t in turns]
    result = {
        "utc": utc_now(), "dev_turns": len(turns),
        "same_seed_identical": sum(a == b for a, b in zip(first, again)),
        "different_seed_identical": sum(a == b for a, b in zip(first, other)),
        "greedy_different_seed_identical": sum(a == b for a, b in zip(greedy_a, greedy_b)),
        "grammar_parsed": sum(r["parsed"] is not None for r in constrained),
        "grammar_compact": sum(": " not in r["raw"] and "\n" not in r["raw"] for r in constrained),
        "grammar_example": constrained[-1]["raw"],
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "preflight.json").write_text(json.dumps(result, indent=2) + "\n",
                                            encoding="utf-8", newline="\n")
    log(f"preflight (dev only): {json.dumps(result)}")


def main() -> None:
    global LOG, RESULTS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8151)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--limit", type=int, help="stop after this many new predictions")
    parser.add_argument("--fresh-dir", type=Path,
                        help="write predictions, configs and log here instead of over the checked-in results")
    args = parser.parse_args()
    if args.fresh_dir:
        RESULTS = args.fresh_dir.resolve()
        LOG = RESULTS / "experiment_log.md"

    data_path = ROOT / "data" / "eval" / "test_hotel.jsonl"
    turns = {t["key"]: t for t in read_jsonl(data_path)}
    sample = json.loads((ROOT / "data" / "eval" / "repeat_sample_200.json").read_text(encoding="utf-8"))["keys"]
    total = E.planned_total(list(turns), sample)
    data_sha = file_sha256(data_path)
    binary, model = paths(args.runtime)
    server_log = args.runtime / "logs" / "experiment-server.log"

    with LlamaServer(binary, model, E.SERVER_ARGS, args.port, server_log) as server:
        if args.preflight:
            preflight(server)
            return

        jobs, done_before = [], 0
        for condition, run, seed in E.run_plan():
            config = build_config(condition, run, seed, data_sha)
            digest = config_hash(config)
            target = RESULTS / "predictions" / f"{condition}_run{run}.jsonl"
            done = load_done(target, digest)
            keys = E.keys_for(condition, run, list(turns), sample)
            if set(done) - set(keys):
                raise SystemExit(f"{target.name} holds keys that are not in its plan")
            config_path = RESULTS / "configs" / f"{condition}_run{run}.json"
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps({"config_hash": digest, **config}, indent=2) + "\n",
                                   encoding="utf-8", newline="\n")
            done_before += len(done)
            jobs.append((condition, run, seed, digest, target, [(i, k) for i, k in enumerate(keys) if k not in done]))

        log(f"START session: {done_before}/{total} already saved; model={E.MODEL['file']} "
            f"runtime=llama.cpp {E.RUNTIME['tag']} cuda-cu11.7 parallel=1 host={platform.system()}")
        power = PowerSampler(RESULTS / "power_samples.csv")
        power.start()
        started = last_beat = time.time()
        made, recent = 0, []
        try:
            for condition, run, seed, digest, target, pending in jobs:
                run_id = f"{condition}-run{run}-seed{seed}-{digest}"
                if not pending:
                    continue
                log(f"run {run_id}: {len(pending)} turns to do")
                run_started, failures = time.time(), 0
                sampling = E.sampling_for(condition, seed)
                for order, key in pending:
                    row = predict_one(server, turns[key], sampling)
                    row.update(condition=condition, run=run, seed=seed, run_id=run_id,
                               config_hash=digest, order_index=order)
                    append_row(target, row)
                    made += 1
                    failures += row["parsed"] is None
                    recent.append(row["latency_s"])
                    if time.time() - last_beat >= HEARTBEAT_SECONDS:
                        rate = made / (time.time() - started) * 60
                        remaining = total - done_before - made
                        log(f"HEARTBEAT {done_before + made}/{total} saved; session throughput "
                            f"{rate:.1f}/min; median latency since last beat {statistics.median(recent):.2f}s; "
                            f"ETA {remaining / rate:.1f} min (estimate); current {run_id}")
                        last_beat, recent = time.time(), []
                    if args.limit and made >= args.limit:
                        log(f"STOP at --limit {args.limit}: {done_before + made}/{total} saved")
                        return
                log(f"run {run_id} complete: {len(pending)} new in {time.time() - run_started:.0f}s "
                    f"(measured), parse failures {failures}; overall {done_before + made}/{total}")
        finally:
            power.stop.set()
            elapsed = time.time() - started
            log(f"END session: {made} new predictions in {elapsed / 60:.1f} min (measured); "
                f"{done_before + made}/{total} saved")


if __name__ == "__main__":
    main()
