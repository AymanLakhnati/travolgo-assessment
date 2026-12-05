# Hotel-domain dialogue state tracking on MultiWOZ 2.2

After every user turn, predict the hotel booking constraints (10 slots) for the 71
hotel-only test conversations (399 user turns). Two approaches are compared: a
rules baseline and a small local LLM, plus a study of how much the LLM's output
changes between runs and how often it fills slots nobody asked for.

- **Interactive replay:** <https://hotel-state-lab.vercel.app/>, for example
  [one turn answered by five seeds](https://hotel-state-lab.vercel.app/#view=evidence&case=SNG0775.json~0&panel=seeds&hl=pricerange).
  It shows recorded results only; no model runs in the page.
- **Report (3 pages):** [`report/report.pdf`](report/report.pdf)
- **All result tables:** [`results/tables.md`](results/tables.md) (generated)
- **No paid APIs.** Inference is Qwen2.5-1.5B-Instruct (Q4_K_M) on a local GTX 1650 Ti.

## Results

All 399 test turns:

| approach | joint goal accuracy (95% CI) | mean slot accuracy | latency median / p95 | API charge |
|---|---|---|---|---|
| predict nothing (reference) | 0.3% | 52.1% | n/a | $0 |
| rules baseline | **49.1%** (40.9 to 57.7) | 92.4% | 1.33 / 3.24 ms | $0 |
| LLM, sampled run 1 | **16.5%** (12.6 to 21.0) | 73.4% | 0.77 / 1.38 s | $0 |

The same 200 turns, five seeds per condition:

| condition | turns whose output changed | mean joint goal accuracy | parse failures (of 1000) |
|---|---|---|---|
| A sampled, T=0.7 | 76.5% | 22.0% | 36 |
| B greedy, T=0 | 5.5% | 23.5% | 40 |
| C grammar, T=0.7 | 81.0% | 16.1% | 0 |

- The rules clearly beat this small LLM. Greedy decoding removed most of the
  variation without a measurable accuracy cost. The grammar did not help: its
  fixed key order conflicts with how the model often writes its answer.
- Of the slots gold leaves empty, the sampled LLM filled 19.9% (401/2020) and the
  rules 4.8% (99/2077). This is a proxy; an AI-labelled audit of 60 of the LLM
  fills judged 44 unsupported.
- Per-slot accuracy, error analysis, the proposed grounding check and the four
  written answers are in the report.


## Reproduce

### 1. Replay every table from saved predictions (any OS, no GPU, offline once dependencies are installed)

```bash
python -m venv .venv && . .venv/bin/activate      # Windows Git Bash: . .venv/Scripts/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/make_tables.py --check             # fails if any number differs
python scripts/export_explorer.py --check         # explorer data matches the results
node --test tests/js/*.test.js                    # explorer logic (Node 22)
python scripts/build_report.py                    # rebuilds report/report.pdf
```

`--check` recomputes everything from `results/predictions/` and refuses stale or
mismatched inputs: it verifies the prompt hash, evaluation-data hash, sampling
settings, run completeness (3,199 LLM predictions), that the parser still
reproduces every saved parse, and that the baseline code still reproduces every
saved baseline prediction. CI (`.github/workflows/ci.yml`) runs the tests and this
check.

CI runs the same commands. The report build uses the vendored STIX Two Text
fonts ([`scripts/report_assets`](scripts/report_assets/README.md)) and no network.

### Run the explorer locally

`explorer/dist/` is plain HTML, CSS and JavaScript with no build step. Open
`explorer/dist/index.html` directly, or serve the folder:

```bash
python -m http.server 8000 --directory explorer/dist     # then http://localhost:8000
```

`python scripts/export_explorer.py` regenerates its only data file, `data.js`
([contract](docs/explorer_data_contract.md)). Hosting settings are in
`vercel.json`, which publishes only that folder.

An optional browser check needs Playwright and is not part of CI:

```bash
python -m pip install playwright && python -m playwright install chromium
python tests/browser/check_explorer.py            # file://; use --url to test a served copy
```

### 2. Rebuild the evaluation sets from upstream (network, no GPU)

```bash
python scripts/prepare_data.py --raw /path/to/empty/download/dir
git status --short data/                          # expect no changes
```

Downloads MultiWOZ 2.2 dev and test files from
[budzianowski/multiwoz](https://github.com/budzianowski/multiwoz) at commit
`fe0c8e65cfcd8462bd33c86e35f21addc84ca82b`, checks each SHA-256, keeps dialogues
whose `services` is exactly `["hotel"]`, and asserts 71 dialogues / 399 user turns
(test) and 61 / 313 (dev). The one test turn with an empty state is kept.

### 3. Re-run the LLM (Windows with an NVIDIA GPU, about 1.6 GB download)

This is the exact path that produced the results: Windows 11, GTX 1650 Ti 4 GB,
driver 531.68, Python 3.13.

```bash
python scripts/fetch_runtime.py --runtime C:/tmp/travolgo-runtime
python scripts/run_experiment.py --runtime C:/tmp/travolgo-runtime --fresh-dir C:/tmp/travolgo-rerun --preflight
python scripts/run_experiment.py --runtime C:/tmp/travolgo-runtime --fresh-dir C:/tmp/travolgo-rerun
python scripts/run_baseline.py                    # optional; overwrites the saved baseline
                                                  # predictions and timings, so --check then differs
```

- `fetch_runtime.py` gets the official llama.cpp **b5046 CUDA 11.7** build and its
  runtime DLLs, and the pinned GGUF; every file is checksum-verified.
- Without `--fresh-dir`, the runner resumes into `results/` and skips finished
  turns. It refuses to append to predictions made under a different configuration.
- Interrupt and re-run the same command to resume.
- Outputs will not be bit-identical on other GPUs, drivers or llama.cpp builds.
- Newer llama.cpp builds did not work on this machine; see
  [`docs/dev_selection.md`](docs/dev_selection.md). Linux and macOS inference is
  untested.

To compare a rerun with the published numbers, copy its `predictions/`,
`configs/` and `power_samples.csv` over `results/` in a scratch copy of the
repository, delete `results/audit/` there (those labels belong to the published
predictions, and the replay refuses the mismatch), and run
`scripts/make_tables.py`.

## How it works

| step | file |
|---|---|
| Filter hotel-only dialogues; one record per user turn; `history` holds only speaker and text up to that turn | `travolgo/data.py` |
| Slot list and conservative normalisation ("center"→"centre", number words, free wifi→yes; absent ≠ dontcare) | `travolgo/schema.py`, `travolgo/normalize.py` |
| Rules baseline: regex per slot, state carried across turns, name gazetteer from the database | `travolgo/baseline.py` |
| Prompt, strict output parser, decoding grammar | `travolgo/prompt.py` |
| llama.cpp server wrapper, resumable runner | `travolgo/llm.py`, `scripts/run_experiment.py` |
| Frozen design: conditions, seeds, run order | `travolgo/experiment.py` |
| Scoring (any gold alternative counts), variation, gold-absent fills | `travolgo/score.py`, `travolgo/analysis.py` |
| Gold-free lexical "is this value grounded?" check | `travolgo/grounding.py` |
| Replay to tables, error breakdowns, audit summary | `travolgo/results.py`, `scripts/make_tables.py` |
| Explorer data export and static replay UI | `scripts/export_explorer.py`, `explorer/dist/` |
| Three-page report | `scripts/build_report.py`, `scripts/report_*.py` |

**Leakage controls.** `build_messages(history)` is the only path to the model and
accepts nothing but speaker-labelled text ending at the current user turn: no
annotations, frames, previous gold state or later turns. Prompt examples are
invented. Model, prompt and rules were chosen on dev (rules also looked at train);
the test run came after a freeze commit (`8775065`). Later changes to code present
in that commit: the parser now rejects text after a closing code fence, resuming
tolerates a half-written line, and the runner gained `--fresh-dir`. The replay
check confirms that every saved output still parses exactly as it did in the run.

**Experiment.** One sequential slot, prompt cache on, `top_k=20`, `top_p=0.8`,
seeds 101, 202, 303, 404, 505. Request order is shuffled by seed, so the cache
history differs between runs.

| condition | change | turns |
|---|---|---|
| A sampled | temperature 0.7, free text | run 1: all 399 (its 200 sampled turns are run 1); runs 2 to 5: 200 |
| B greedy | temperature 0 | 5 × 200 |
| C grammar | temperature 0.7, GBNF grammar (fixed key order, closed value sets, free-text name) | 5 × 200 |

That is 3,199 separate model requests (repeats of the same turns, so not
statistically independent samples). The 200 turns are drawn once with seed
20261205 (`data/eval/repeat_sample_200.json`).

**Scoring policy.** An output that is not a single flat JSON object with known keys
is a parse failure and scores every slot wrong, including absent ones. A lenient
re-parse is reported as a secondary view so parser strictness can be separated
from model behaviour. Two parse failures count as the same output when measuring
variation.

## Repository layout

```
travolgo/        library code
scripts/         data, runtime, experiment, replay, audit, report, explorer export
explorer/dist/   static replay explorer
data/eval/       the derived dev/test turn records, manifest and 200-turn sample
results/         predictions, run configs, tables, audit, dev-selection outputs
logs/            experiment log with heartbeats and run IDs
docs/            methodology review, audit protocol, model selection, walkthrough
tests/           offline unit tests (Python, Node), optional browser check, tiny raw fixture
report/          the PDF
```

## Data, licences, caveats

- MultiWOZ 2.2: MIT licence, © 2019 Paweł Budzianowski
  (`data/LICENSE.multiwoz`). `data/eval/*.jsonl` and the hotel-name list are
  derived from it.
- STIX Two Text fonts used by the report: SIL Open Font License 1.1.
- llama.cpp: MIT. Qwen2.5-1.5B-Instruct: Apache-2.0. Neither binaries nor weights
  are in this repository. The CUDA runtime DLLs are NVIDIA redistributables
  downloaded from the llama.cpp release.
- MultiWOZ was public long before this model was trained, so pretraining exposure
  cannot be excluded: this is not an unseen-benchmark result. Two test dialogues
  (PMUL1853, PMUL1804) repeat train dialogues up to punctuation.
- The code was written with AI coding assistance (Claude Code and sub-agents). The
  fill audit was labelled by the assistant, not by a human; see
  [`docs/audit_protocol.md`](docs/audit_protocol.md).
