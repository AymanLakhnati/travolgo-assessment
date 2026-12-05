# Independent methodology review: hotel-only DST, MultiWOZ 2.2

Scope: pinned commit `fe0c8e65` (MIT). Prompt/rule evidence below is from TRAIN+DEV only. TEST was read only for counts, format,
value inventory and duplicate checks: **do not derive aliases, prompt rules or checker lexicons from section 3's TEST lines.**
Counts marked (h) come from regex heuristics: indicative, not exact.

## 1. Filtering, counts, hashes (verified independently)
| split | dialogues | `services==["hotel"]` | USER turns | empty gold turns | slot-turns with >1 gold value |
|---|---|---|---|---|---|
| train | 8437 | 657 | 3464 | 43 | 260 |
| dev | 1000 | 61 | 313 | 2 | 21 |
| test | 1000 | 71 | 399 | 1 | 30 |

- `data/eval/{dev,test}_hotel.jsonl` match my own extraction exactly (keys, history, gold); history holds only speaker+text.
- A looser filter ("contains hotel") gives 395 test / 418 dev dialogues. No duplicate IDs, no ID overlap between test and train/dev.
- SHA-256 (local files; equal to the pins in `scripts/prepare_data.py`; not re-downloaded by me):
  - test/dialogues_001 `d6f43876cf130fdb2dfa8f96bc056b0995354137f02122e004925d01264ed386`
  - test/dialogues_002 `89af95d8f596a448e733d59b31be78f1dd1632eddd99d5cb298a3fcb1ac9d185`
  - dev/dialogues_001 `e7ddb563e4da5766ea820cc826dead77e7ca219c19b761e218d62d9c999a252e`
  - dev/dialogues_002 `ede6a2c17fd6c5846214b8cabc1ef8f7cc8be01cfbacaa162bcafec9e87724e9`
  - schema.json `ae9e2390f38fb967af64623c2f4f7e0c636fb377ad523b582a03161d3ddbdf68`; db/hotel_db.json `7f7d0fa564f6735b6a168a3ab72c7ca6f1180c49fa8a285bd9ebf7dac10e5e45`
  - train is not pinned in the script; SHA-256 of its 17 files concatenated in name order: `47f149175abf3bff2520cc4d625ed46444dfe11d5ab292ed8939daa6b88b3886`

## 2. Format pitfalls
- Every USER turn has 8 service frames (all domains): select `service=="hotel"`. Other domains' states are empty here.
- State is cumulative; values are lists; absent = key missing (no empty lists). Slots can change or vanish later (train: name removed 105 times, type 29, area 22), so never force monotonic accumulation or union with earlier predictions.
- `turn_id` is a string; USER = even. SYSTEM frames are mostly empty, but 44 test system turns carry hotel spans: pass utterance text only.
- `schema.json` lists parking/internet as `free/no/yes` and omits `dontcare`; gold uses `yes/no/dontcare`, never `free`. A grammar copied from schema would be wrong (`schema.py` correctly adds `dontcare`).
- `dontcare` can appear for `name` (train, test). It never appears for bookday in train/dev.

## 3. Value inventory (slot-turn counts)
Categoricals, DEV: area east60 south29 dontcare23 west18 north15 centre5; pricerange moderate88 cheap55 expensive36 dontcare16; type guesthouse109 hotel56 dontcare3; stars 4:69 2:28 3:18 0:5 dontcare4; parking yes120 dontcare10 no9; internet yes156 no3; bookday all 7 days; bookpeople 1-8; bookstay 1,2,3,4,5.
Categoricals, TEST: area dontcare55 centre55 north46 east23 south16 west7; pricerange cheap87 moderate78 expensive47 dontcare29; type guesthouse135 hotel93 dontcare7; stars 4:100 3:56 dontcare28 0:16 2:11 5:3 1:3; parking yes166 no14; internet yes175; bookday all 7 days; bookpeople 1-8; bookstay 1-5.

DEV names (34 strings): ashley hotel13, allenbell12, autumn house9, a and b guest house8, huntingdon marriott hotel8, acorn guest house7, avalon7, lensfield hotel7, carolina bed and breakfast6, finches6, ashley5, city centre north b and b5, city centre north b&b5, home from home4, express by holiday inn cambridge4, cambridge belfry4, archway house4, university arms hotel4, arbury lodge guesthouse4, kirkwood house4, alpha-milton guest house4, rosas bed and breakfast3, rosa's3, finches b and b3, lovell lodge3, cityroomz3, finches bed and breakfast3, alexander bed and breakfast3, el shaddai2, carolina b&b2, the lensfield hotel2, super 5:2, limehouse2, gonville hotel1.

TEST names (38 strings): alexander bed and breakfast20, gonville hotel18, warkworth house13, acorn guest house12, bridge guest house9, el shaddai9, el shaddia guesthouse9, archway house9, cambridge belfry8, alpha-milton guest house8, ashley hotel7, allenbell6, a and b guest house6, cityroomz6, university arms hotel6, lensfield hotel5, arbury lodge guesthouse5, worth house5, hamilton lodge5, alexander5, gonville4, lovell lodge4, autumn house3, city centre north b and b3, limehouse3, alexander b&b3, apha-milton3, holiday inn3, huntingdon marriott2, huntingdon marriott hotel2, dontcare2, kirkwood house2, express by holiday inn cambridge2, hobsons house2, rosas bed and breakfast2, rosa's2, university arms2, the lensfield hotel1.

Multi-alternative cases (all are `hotel-name`; order varies, so match the set):
- DEV (21): ashley | ashley hotel (5); city centre north b and b | city centre north b&b (5); finches b and b | finches (3); finches bed and breakfast | finches (3); rosas bed and breakfast | rosa's (3); carolina b&b | carolina bed and breakfast (2).
- TEST (30): alexander bed and breakfast | alexander (5); same | alexander b&b (3); el shaddai | el shaddia guesthouse (9); gonville | gonville hotel (4); alpha-milton guest house | apha-milton (3); huntingdon marriott | huntingdon marriott hotel (2); rosas bed and breakfast | rosa's (2); university arms hotel | university arms (2).
- TRAIN alternatives include errors joining different hotels: ashley hotel|lovell lodge, cambridge belfry|huntingdon marriott, autumn house|warkworth house, alexander bed and breakfast|el shaddai, acorn guest house|guest houses.

## 4. Normalisation
Safe (symmetric, per slot): lowercase/whitespace; center→centre; "guest house"→guesthouse; number words and digit strings; `&`→and; "b and b"→"bed and breakfast"; drop apostrophes, hyphen→space, leading "the"; parking/internet free→yes; spelling variants of dontcare.
Unsafe: fuzzy/edit-distance or substring names (**worth house vs warkworth house** are different DB hotels); stripping hotel/house/lodge/guesthouse suffixes; typo maps (especially from TEST); DB snapping of gold; transitive merging of TRAIN alternatives; absent↔dontcare, dontcare↔no, free↔pricerange cheap; inferring type/area/stars from the DB entry for a name.
`normalize.py` check: no collisions over the 33 DB names; it adds no unsafe merge. Truncated golds (ashley, finches, rosa's) match only via listed alternatives; leave strict. `ABSENT`/"any" leniency is acceptable but should be disclosed.

## 5. Labelling conventions (TRAIN+DEV) and what belongs in the prompt
| convention | evidence | prompt recommendation |
|---|---|---|
| Explicit "want free parking/wifi" → yes | (h) parking 160/160, internet 144/146 | Include: free parking/wifi → "yes" |
| Asking "does it have free parking/wifi?" often → yes | (h) filled yes 28/40 parking, 22/32 internet; yes: SNG1211#2, SNG1157#6; absent: SNG0955, SNG0946#8 | Include. The current "does the user need parking" does not say this |
| "Don't need parking/wifi" is inconsistent | (h) parking dontcare16/no11/absent7; internet dontcare18/no4/absent6. no: PMUL3017#0; dontcare: SNG1043#0, SNG1027#0 | Choose on DEV; expect irreducible error |
| Generic "hotel" usually does NOT set type | (h) turns where user said hotel, never guest*: absent878, hotel564, guesthouse55, dontcare14. SNG0783#0 "find a hotel in the North" → hotel; SNG0889#0 "need a hotel on the west side" → absent | Include: set type=hotel only when type is deliberately chosen ("type of hotel", hotel rather than guesthouse). Confirm on DEV |
| "guesthouse" usually sets type | (h) first turn: 117/147 guesthouse, 25 absent | Include |
| dontcare = explicit indifference, often answering a system question | SNG1049#6 area, SNG0829#2 price, SSNG0378#6 internet | Include: resolve "that doesn't matter" to the slot just asked |
| Accepted system-offered hotel → name | (h) gold has name in 143/188 yes/book replies after a single offer; SNG1382#4, SSNG0245#4. Counter: SNG1025#2 | Include: add accepted hotel's name |
| Offered hotel's attributes are mostly not copied | (h) among those 143: newly added parking8, internet4, type2, stars2 | Include: do not copy attributes the user did not ask for |
| "Same price range/area as X" copies X's value | SSNG0246#4, SSNG0233#8 | Include |
| Corrections replace; other booking details persist | SNG1013#8 nights 4→3; SNG0818#8; SNG0851#12 | Include (partly present) |
| Asking for a different hotel after failure drops name | SSNG0229#8, SSNG0335#4, SSNG0214#6 | Include: remove stale name |
| Number/day forms | schema value sets | Include: digits; "just me"→1; bookday = arrival weekday; "0 star" is a real value |

Gold noise sets a ceiling: SNG0911#0 labels parking=no with only wifi mentioned. (h) Of about 3.6k newly added non-name, non-dontcare values, about 100 have lexical evidence only in system text and about 44 none at all.
Check the prompt's example is synthetic, and draw any few-shot examples from TRAIN only (excluding the two duplicates in section 8).

## 6. Leakage
- Forbidden model inputs: USER frames (state, active_intent, requested_slots, slots), SYSTEM spans, dialog acts, `services`, the system reply following the current user turn, previous-turn gold.
- A name list in prompt/grammar is extra knowledge. Test-derived is leakage; DB/TRAIN-derived must be declared as an added resource. The current free-text name avoids this.
- Tune prompt, parser, normaliser and checker on DEV, freeze (commit hash), then run TEST once per condition/seed. Any post-test change must be disclosed.

## 7. Metrics and experiment pitfalls
- Per-slot accuracy is dominated by absences: an always-empty predictor gets 54.8% mean slot accuracy on DEV and 52.1% on TEST, but JGA 0.6% / 0.25%. Lead with JGA; show active accuracy, false fill, miss, wrong value.
- Turns cluster in 71 dialogues and early errors persist: bootstrap CIs by dialogue; compare conditions paired. Do not treat 399 turns as independent.
- Parse failure = all 10 wrong, including absent slots (as implemented). `parse_output` rejects a whole turn for one unknown key or list value, which favours C: report failure rate and cause; any lenient re-score must be secondary.
- Variation: define as (a) share of the 200 turns whose 5 normalised states are not identical, (b) pairwise disagreement, (c) per-slot change, (d) JGA mean/range. Also give raw-string variation, since normalisation hides differences.
- `repeat_variation` counts one parse failure as a change in all 10 slots: also report on turns parsed in all runs. Fixing JSON validity can look like a large stability gain without more stable values.
- At temperature 0, seeds normally have no effect: B near zero shows engine determinism, not accuracy. If B is "low" but non-zero, say so. C constrains syntax and enums, not sampling, so values can still vary.
- Same five seeds, backend (CPU vs Vulkan), threads, parallel slots and prompt-cache setting across A/B/C. Set `min_p`, `repeat_penalty`, `top_k`, `top_p` explicitly (llama.cpp defaults are not neutral). Disable Qwen3 thinking if that model is used. Log stop reason: token-limit or context truncation must be visible. The grammar's name rule is unbounded, and its fixed key order/compact form also differs from A.
- 200-turn sample (seed 20261205) covers 69 dialogues, drawn at turn level; histories must still be complete. Its metrics are not the full-test metrics.
- Gold-absent fill is a proxy, not "never mentioned": it counts annotation gaps (type=hotel, parking/internet questions, offered names), misses unsupported wrong values on gold-present slots, and excludes parse failures (show denominators). Report per slot, with and without `type`, and both denominators.
- Manual audit: pre-register "supported" = stated by user, or system-offered and accepted. Label each flagged fill unsupported / supported-but-unannotated / debatable. Audit all, or a seeded stratified sample, plus some gold-present fills.
- Catcher: gold-free grounding check per predicted slot (lexicon from TRAIN/DEV; evidence span in user turns, or accepted system offer; dontcare needs an indifference cue near that slot or its question). Flag rather than silently delete; report precision/recall against the audit and JGA effect if filtered. Mere lexical presence does not prove intent ("hotel").

## 8. Contamination and overlap
- MultiWOZ and its corrections were public well before current open LLMs; pretraining exposure cannot be ruled out or measured here. Do not claim an unseen-data result.
- Test PMUL1853 = train PMUL3916 and test PMUL1804 = train PMUL3375 (all utterances equal after removing case/punctuation); PMUL1853's final gold has area and pricerange that its train twin lacks. Five of the 200 repeat turns come from these two. 63/399 test user utterances also occur verbatim (same normalisation) in train.
- Keep the official split, disclose this, and optionally report JGA without the two duplicates. DEV is small (61 dialogues): do not over-read few-point prompt differences.
