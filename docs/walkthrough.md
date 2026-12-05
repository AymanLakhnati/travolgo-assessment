# Walkthrough notes (for review and interview)

Short notes on the choices that matter and where to look. Numbers live in
`results/tables.md`; they are not repeated here.

## 1. Data
- "Hotel-only" means `services == ["hotel"]`, not "contains hotel". The looser
  filter gives 395 test dialogues instead of 71.
- State is cumulative; gold values are lists. Only hotel names have several
  alternatives (30 test slot-turns), and a prediction matching any one counts.
- Absent is a value of its own and differs from `dontcare`.

## 2. Why joint goal accuracy leads
A predictor that always outputs nothing gets about half of all slot decisions
right and almost no turns. Per-slot accuracy alone would flatter any system, so
the tables also give accuracy on gold-present slots, false fills, misses and
wrong values.

## 3. Rules baseline
Replays the dialogue utterance by utterance, applies regex extractors, overwrites
on correction, and resolves "don't care" against the question just asked. Names
come from the hotel database plus spellings seen in train. It was tuned on dev and
train, so its dev score overstates what it does on test.

## 4. LLM
- The model sees the whole dialogue each turn and rewrites the whole state. This
  avoids feeding back its own previous errors, at the price of having to re-read
  and re-extract everything: dropped carry-over slots are the main failure.
- The prompt was picked from a handful of dev runs (`docs/dev_selection.md`).
  All variants landed in the same low range, which suggests, but does not show,
  that the small model limits accuracy more than the wording does.

## 5. Reliability
- A, B and C differ in exactly one setting each.
- At temperature 0 the seed has no role. Any residual variation in B would come
  from the engine, with the prompt cache seeing requests in a different order in
  each run.
- The grammar fixes the key order. When the model "wants" to write `name` first,
  every key that precedes `name` in the grammar becomes unreachable. This was
  found after the test runs, is labelled post-hoc, and was not patched.
  Next step: an order-free grammar, validated on dev before another test run.

## 6. Fill measurement and catching
- Proxy: predicted slot where gold has none. It over-counts (label gaps,
  generic "hotel") and ignores wrong values on slots gold does fill.
- Audit: 60 seeded items, labelled by the assistant (not a human); see
  `docs/audit_protocol.md`.
- Catcher: lexical grounding. Cheap and explainable, but it cannot tell whether a
  word refers to the booking. In production I would use a flag to ask for
  confirmation, not delete silently.

## 7. What I would do next, in order
1. Order-free constrained decoding, validated on dev.
2. Fine-tune the same 1.5B on hotel-only train turns; compare on dev.
3. Hybrid: rules for closed slots, model for references and acceptances, with the
   grounding check as a confirmation trigger.
4. Second-rater audit and a larger sample.

## 8. Reproducibility traps worth knowing
- Config hashes tie every prediction to prompt, data, sampler, model and runtime.
- Saved rows have sorted JSON keys; key-order analysis must re-parse `raw`.
- Two changes after the freeze commit touched shared code while the run was in
  progress (a code-fence parsing bug and a resume bug found by tests). Neither
  alters any saved parse; replay verifies that.

## 9. Showing it live (about two minutes)
Explorer: <https://hotel-state-lab.vercel.app/> (a replay; locally, open
`explorer/dist/index.html`).

1. First screen: the headline gap on all test turns, then the stability panel.
   Say that the two use different bases (one run on every turn; five runs on the
   repeated sample).
2. [Same turn, five seeds](https://hotel-state-lab.vercel.app/#view=evidence&case=SNG0775.json~0&panel=seeds&hl=pricerange):
   greedy repeats one answer, sampling sometimes adds a price nobody mentioned.
3. [Forgetting](https://hotel-state-lab.vercel.app/#view=evidence&case=SNG01884.json~6&hl=area):
   sampled run 1 drops earlier values on a closing thank-you. Other seeds keep
   more, so present it as one run.
4. [Grammar failure](https://hotel-state-lab.vercel.app/#view=evidence&case=SNG0933.json~0&panel=seeds&hl=parking):
   the fixed key order blocks parking once internet is written (post-hoc).
5. Compare view: a point on the turn-depth chart opens the turns that system did
   not get fully right at that depth. Method view: scope, audit and limitations.
