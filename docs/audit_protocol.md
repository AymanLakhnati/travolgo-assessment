# Manual audit of gold-absent fills

Written before any sampled item was read.

**Population.** Every (turn, slot) of the LLM's condition A run 1 on all 399 test
turns where the model predicted a value and gold leaves the slot absent. Turns
that failed to parse predict nothing and are not in the population.

**Sample.** 60 items drawn uniformly without replacement with
`random.Random(20261205)` (`scripts/make_audit_sample.py`). The sample file shows
the dialogue up to the turn and the predicted slot and value, not whether the
grounding check flagged it.

**Labels.**

| label | meaning |
|---|---|
| `unsupported` | Nothing the user said or accepted supports this value as a booking constraint. |
| `supported_label_gap` | The user stated the value, clearly referred to it ("the same price range"), or accepted an offer that is that value (for example, books a hotel the system named), and gold omits it. |
| `debatable` | A reasonable annotator could go either way: a generic "a hotel" read as type=hotel; asking whether a place has a feature; asking about, but not accepting, a named place. |

Two rules fixed in advance: features of an offered hotel that the user did not ask
for are `unsupported`, even if the user books that hotel; a value the system
mentioned and the user did not take up is `unsupported`.

Each item also gets a short `reason` category.

**One revision after review.** An independent review sub-agent read part of the
sample after the results were computed. It pointed out that item 33 (type "b and
b", from "city centre north b and b") had been labelled `unsupported` while the
same kind of name-derived evidence in items 11, 48 and 53 was `debatable`. Item
33 was changed to `debatable` for consistency, moving the count from 45 to 44
unsupported and from 12 to 13 debatable.

**Who labelled.** The labels were assigned by the AI assistant that built this
repository, reading each dialogue. They have not been checked by a second
annotator or a human, so treat the audit estimate as one rater's judgement and
re-label `results/audit/fill_audit_sample.jsonl` to verify it.
