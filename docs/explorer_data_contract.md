# Explorer data contract (schema_version 1)

The static explorer in `explorer/dist/` is a replay of recorded local results. It
runs no model and calls no API. `scripts/export_explorer.py` writes its only data
file, `explorer/dist/data.js`, from files already checked into this repository.
The UI never re-implements the normaliser or the scorer: every verdict, flag, tag
and aggregate comes from the exporter.

## File form

`explorer/dist/data.js` is exactly one statement, UTF-8, LF, trailing newline:

    window.EXPLORER_DATA = <JSON>;

The JSON is deterministic (sorted keys, compact separators, `ensure_ascii=True`,
and the three characters less-than, greater-than and ampersand written as JSON
unicode escapes, code points 003C, 003E and 0026). It loads with a classic
`<script src="data.js">`, so `index.html` also works from `file://`.
The exporter also copies `data/LICENSE.multiwoz` to
`explorer/dist/LICENSE.multiwoz.txt`.

## Top level

```
{
  "schema_version": 1,
  "source": {
    "summary_sha256": str,            // sha256 of results/summary.json
    "eval_data_sha256": str,          // sha256 of data/eval/test_hotel.jsonl
    "prompt_sha256": str,             // from the run configs
    "multiwoz_repo": "https://github.com/budzianowski/multiwoz",
    "multiwoz_commit": str            // data/eval/manifest.json
  },
  "scope": {
    "dialogues": 71, "turns": 399,
    "repeat_turns": 200, "repeat_dialogues": 69,
    "llm_calls": 3199, "runs_per_condition": 5,
    "seeds": [101, 202, 303, 404, 505],
    "complete": true                  // every turn and every repeat output is included
  },
  "slots": ["area","pricerange","type","stars","parking","internet","name",
            "bookday","bookpeople","bookstay"],      // short names, canonical order
  "conditions": [
    {"id": "A", "key": "A_sampled", "label": "Sampled", "detail": "temperature 0.7, free text"},
    {"id": "B", "key": "B_greedy",  "label": "Greedy",  "detail": "temperature 0"},
    {"id": "C", "key": "C_grammar", "label": "Grammar", "detail": "temperature 0.7, fixed-key-order grammar"}
  ],
  "summary": { ... },                 // results/summary.json, parsed, verbatim
  "tags": [ {"id": str, "label": str, "description": str, "group": str, "count": int} ],
  "featured": [ {"key": str, "title": str, "note": str, "view": "compare"|"seeds", "slot": str|null} ],
  "dialogues": [ {"id": "SNG0840.json", "utterances": [ {"speaker": "USER"|"SYSTEM", "text": str} ]} ],
  "turns": [ Turn ]                   // all 399, ordered by (dialogue id, turn_id)
}
```

`summary.approaches.*.per_slot` and friends use long slot names
(`hotel-area`). Everything outside `summary` uses short names (`area`).

## Turn

```
{
  "key": "SNG0840.json#4",            // canonical key, as in results/predictions
  "dialogue": "SNG0840.json",
  "turn_id": 4,
  "user_turn": 3,                     // 1-based position among user turns
  "upto": 5,                          // show dialogue.utterances[0:upto]; the last one is this user turn
  "gold": {slot: [str, ...]},         // normalised acceptable values; slot omitted when gold is absent
  "kinds": {slot: "new"|"carried"|"changed"|"removed"},   // what gold did; "never" slots omitted
  "rules": Output,
  "llm": Output,                      // condition A, run 1
  "repeat": null | {"A": [Output x5], "B": [Output x5], "C": [Output x5]},  // runs 1..5, only the 200 sampled turns
  "audit": [ {"slot": str, "value": str, "label": "unsupported"|"debatable"|"supported_label_gap", "reason": str} ],
  "tags": [str]                       // ids from top-level "tags", sorted in top-level order
}
```

## Output

```
{
  "ok": bool,                         // false = parse failure under the strict parser
  "state": {slot: str} | null,        // normalised predicted state; null on parse failure
  "verdicts": {slot: V},              // see below; {} on parse failure
  "jga": bool,                        // all ten slots correct
  "flags": [slot],                    // slots the gold-free grounding check flags
  "raw": str | null,                  // raw model text; null for the rules
  "failure": str | null               // strict parser rejection reason, e.g. "unknown key"
}
```

Verdict `V` for each slot where gold or prediction is present:
`"correct"` (present and matches), `"missing"` (gold present, prediction empty),
`"wrong"` (both present, mismatch), `"false_fill"` (gold empty, prediction
present). A slot not listed in `verdicts` on an `ok` output is correctly empty.
On a parse failure every one of the ten slots counts as wrong.

## Tags

Computed by the exporter, from LLM condition A run 1 unless stated. Required ids
(count in brackets must equal the canonical summary; the exporter tests check it):

| id | group | meaning |
|---|---|---|
| `llm_dropped_carry` | LLM error | a carried-over gold value is missing |
| `llm_missed_correction` | LLM error | gold changed a value this turn and the LLM has it wrong or missing |
| `llm_missed` | LLM error | any slot with verdict missing |
| `llm_wrong` | LLM error | any slot with verdict wrong |
| `llm_false_fill` | LLM error | any false fill (= `summary.fills.llm.turns_with_fill`) |
| `llm_parse_failure` | LLM error | parse failure (= `summary.approaches.llm.parse_failures`) |
| `llm_only_correct` | Head to head | LLM joint-correct, rules not |
| `rules_only_correct` | Head to head | rules joint-correct, LLM not |
| `both_correct` | Head to head | both joint-correct |
| `both_wrong` | Head to head | neither joint-correct |
| `rules_error` | Rules | rules not joint-correct |
| `unstable_a` / `unstable_b` / `unstable_c` | Stability | normalised state differs across the five runs (= `summary.repeat.*.turns_with_any_change`) |
| `grounding_flag` | Grounding | LLM output has at least one flagged slot |
| `audited` | Grounding | at least one slot of this turn is in the 60-item audit |

## Featured cases

The exporter curates about six, each checked against the data by a test, covering:
forgetting carried values (SNG01884#6), an invented dontcare (SNG0866#6), copying
an offered hotel's attribute (SNG0768#6), a missed correction (SNG01290#6), a turn
whose sampled state varies across seeds while greedy is stable (`view: "seeds"`),
and a turn where the fixed-order grammar loses information the free output had
(`view: "seeds"`). Notes must state only what the recorded data shows.

## Public-surface rule

`explorer/dist/` holds only public MultiWOZ excerpts, benchmark outputs and
aggregates. No candidate or recruiter names, no hiring company name, no e-mail,
no repository URL of this project, no local paths, no report PDF. Third-party
credits (MultiWOZ, llama.cpp, Qwen) are required.
