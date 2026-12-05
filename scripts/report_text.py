"""Written answers for Part 3 of the report (kept apart from layout code).

Braced fields are filled from report_narrative.written_values().
"""

PART3 = [
    (
        "92% offline, 70% in production: three likely causes, and how to confirm each",
        [
            "First I would check that both numbers use the same metric and normaliser. The metric gap alone is "
            "large here: the LLM scores {llm_msa} mean slot accuracy but {llm_jga} joint goal accuracy on "
            "identical outputs.",
            "<b>(a) The traffic is different.</b> Longer sessions, typos, speech-to-text, other languages, new "
            "hotel names, topic switches. <i>Confirm:</i> hand-label a few hundred random production turns, score "
            "them offline, and slice by turn depth, channel, language and unseen names. This is the cause if "
            "slices resembling the offline set still score near 92% and the others carry the gap. Depth matters "
            "here: LLM joint accuracy falls from {d1} on first turns to {d6} from the sixth user turn.",
            "<b>(b) Production does not run what was evaluated.</b> A different template or model build, "
            "truncated history, other sampling settings, or offline scoring that feeds the gold previous state "
            "while production feeds its own. <i>Confirm:</i> log the exact request bytes and settings, replay "
            "offline cases through the production path and production logs through the offline harness, and diff. "
            "Identical inputs giving different outputs, or a gap that grows with turn depth, locates it.",
            "<b>(c) The offline number is optimistic.</b> The set was used for tuning, overlaps training data, "
            "has noisy or lenient labels, or under-samples hard cases. <i>Confirm:</i> score a locked, "
            "newer, double-labelled sample; check n-gram overlap with training and prompt examples; measure "
            "annotator agreement. Two such effects exist here: the rules score {rules_dev} on the dev split they "
            "were tuned on and {rules_jga} on test, and two test dialogues repeat train dialogues.",
        ],
    ),
    (
        "Fine-tune a small model, or prompt a large one?",
        [
            "<b>Data.</b> Prompt while the schema is still moving or I have fewer than a few hundred consistently "
            "labelled turns. Fine-tune once there are thousands, covering corrections, refusals and “don’t "
            "care”, with labelling rules people agree on; large-model labels with human spot checks can "
            "bootstrap them. Conventions such as when the word “hotel” sets <i>type</i> are easier to teach "
            "by example than to describe in a prompt.",
            "<b>Cost and latency.</b> Fine-tune when monthly turns × (cost per turn, large minus small) exceeds "
            "labelling, training, hosting and re-evaluation spread over the months the model will live. A small "
            "model also wins when latency has a hard budget or data cannot leave our infrastructure. At low or "
            "spiky volume, an API call to a large model is usually cheaper than an idle GPU.",
            "<b>Maintenance.</b> A prompt is a small diff; a fine-tune is a data pipeline, versioned weights, "
            "serving, and retraining whenever slots or products change. A hosted large model can also change "
            "under you, so both need the regression gate below. My order: prompt a strong model to learn the "
            "task and collect data; fine-tune when volume, latency or privacy justify it and errors are "
            "convention errors. Here a prompted 1.5B reaches only {llm_jga}; fine-tuning it on the {train_turns} "
            "hotel-only train turns is my first model experiment, but I have not measured it.",
        ],
    ),
    (
        "A regression test so a prompt or model change cannot silently make results worse",
        [
            "<b>Pin and fingerprint.</b> Hash the evaluation set, prompt, rendered requests, model file, runtime, "
            "grammar and sampling settings; a change makes saved predictions stale until a fresh run is committed. "
            "Here <i>make_tables.py --check</i> compares those pins, re-parses every saved output and recomputes "
            "every number, a unit test pins the rendered requests, and the CI workflow is configured to run the "
            "tests and this check on every push and pull request. Re-running the model needs a GPU runner.",
            "<b>Compare paired, with a noise allowance.</b> Run old and new on the same turns, greedy or "
            "averaged over several seeds (single sampled runs here span {a_min} to {a_max} joint accuracy on "
            "{n_repeat} turns). Bootstrap the difference by dialogue and block the merge if its lower bound falls "
            "below an agreed non-inferiority margin. Size the locked set so that the interval can resolve that "
            "margin: on {n_repeat} turns the paired intervals here are {half_low} to {half_high} points either "
            "side.",
            "<b>Gate more than one number.</b> Per-slot active accuracy, carried-over and corrected slots, "
            "unsupported fills, parse failures, p95 latency and cost, plus a few must-pass dialogues. Print "
            "every newly broken turn for human review. Keep tuning data apart from a locked holdout that is "
            "refreshed from labelled production traffic, and run on a schedule too, to catch vendor drift.",
        ],
    ),
    (
        "A “missing information” flag: precision or recall?",
        [
            "It depends on what a wrong answer costs at that step. <b>Before committing a booking I favour "
            "recall.</b> A missed flag books the wrong day, length or party size, or books on a value the guest "
            "never gave: money, cancellations, trust. A false alarm costs one confirmation question.",
            "<b>While the guest is still browsing I favour precision.</b> A missing area or price range blocks "
            "nothing, and asking for things already said is what makes people abandon a chat. So I would set "
            "the threshold per field from costs: ask when the probability that the field is missing exceeds "
            "(cost of a question) / (cost of a question + cost of a wrong booking). If a wrong booking is as bad "
            "as 20 needless questions, that is about 5%.",
            "Recall alone is trivially 100% by always asking, so I would fix a recall target on the booking "
            "fields, maximise precision subject to it, and keep a final read-back of the booking. A related "
            "flag, for unsupported rather than missing values, shows the trade-off: on the LLM’s output my "
            "lexical check is {cat_p} precise for wrong values but catches only {cat_r} of wrongly filled "
            "slots, useful as a prompt to confirm and too weak as the only guard.",
        ],
    ),
]
