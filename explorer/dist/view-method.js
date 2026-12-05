/* What was run, how it was scored, where it came from, what it cannot show. */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h;

  function block(id, title, body) {
    return h("section", { class: "chapter", id: "method-" + id, "aria-labelledby": "method-" + id + "-title" },
      h("header", { class: "chapter-head" }, h("h2", { id: "method-" + id + "-title", text: title })),
      h("div", { class: "chapter-body prose" }, body));
  }

  function facts(rows) {
    return h("dl", { class: "facts" }, rows.map(function (r) {
      return h("div", null, h("dt", { text: r[0] }), h("dd", null, r[1]));
    }));
  }

  function usd(v) { return "$" + (v >= 0.01 ? v.toFixed(2) : v.toPrecision(3)); }

  function render(ctx, state, root) {
    var data = ctx.data, summary = data.summary, source = data.source, scope = data.scope;
    var llm = summary.approaches.llm, rules = summary.approaches.baseline_rules;
    var assume = summary.cost_assumptions;
    var repo = /^https:\/\//.test(source.multiwoz_repo) ? source.multiwoz_repo : null;

    UI.fill(root,
      h("header", { class: "page-head" },
        h("p", { class: "kicker", text: "Method and provenance" }),
        h("h1", { id: "page-title", tabindex: "-1", text: "What this replay is, and is not" }),
        h("p", { class: "lede", text: "Every state, verdict and number here was recorded or computed beforehand. Your browser runs no model, calls no API and sends nothing anywhere." })),
      block("data", "Data", facts([
        ["Corpus", "MultiWOZ 2.2, hotel-only dialogues of the test split: " + scope.dialogues + " conversations, " + scope.turns + " user turns, " + data.slots.length + " scored slots."],
        ["Licence", ["MIT, © 2019 Paweł Budzianowski. ", h("a", { href: "LICENSE.multiwoz.txt", id: "license-link" }, "Read the licence text"), "."]],
        ["Upstream", [repo ? h("a", { href: repo, rel: "noopener noreferrer", id: "upstream-link" }, repo) : source.multiwoz_repo, h("br"), "commit ", h("code", { text: source.multiwoz_commit })]]
      ])),
      block("systems", "Two systems", facts([
        ["Rules baseline", "Regular expressions per slot with a hotel-name list; replays the conversation and carries state forward, overwriting on correction. Tuned on development and training data."],
        ["Language model", ["Qwen2.5-1.5B-Instruct, Q4_K_M quantisation (", summary.model.license, "). File ", h("code", { text: summary.model.file }), ", revision ", h("code", { text: C.shortHash(summary.model.revision) }), "."]],
        ["Runtime", summary.runtime.engine + " " + summary.runtime.tag + " (" + summary.runtime.license + "), on a local NVIDIA GTX 1650 Ti. No paid API."],
        ["What the model sees", "Speaker-labelled text up to the current user turn: no annotations, no previous gold state, no later turns."],
        ["Decoding settings", h("ul", null, data.conditions.map(function (c) {
          return h("li", null, h("b", { text: c.id + " " + c.label }), ": " + c.detail);
        }))],
        ["Runs", C.count(scope.llm_calls) + " recorded model calls. Condition A run 1 covers all " + scope.turns + " turns; every other run covers the " + scope.repeat_turns + " sampled turns. Seeds " + scope.seeds.join(", ") + "."]
      ])),
      block("scoring", "Scoring policy", facts([
        ["Joint goal accuracy", "A turn counts only if all slots are right at once. Slot accuracy counts each slot decision."],
        ["Alternatives", "Gold may list several acceptable values (hotel names); matching any one of them counts."],
        ["Absent is a value", "Leaving a slot empty differs from writing dontcare."],
        ["Strict parser", "The output must be one flat JSON object with known keys. Anything else is a parse failure and scores every slot wrong. Re-parsing leniently, as a secondary view, gives sampled run 1 " + C.pct(llm.lenient_parser_jga) + " against " + C.pct(llm.jga) + " strict."],
        ["Intervals", "95% bootstrap intervals that resample whole conversations."],
        ["Reference floor", "Predicting nothing: " + C.pct(summary.approaches.always_empty.jga) + " joint goal accuracy, " + C.pct(summary.approaches.always_empty.mean_slot_accuracy) + " mean slot accuracy."]
      ])),
      block("audit", "Fill audit", [
        h("p", null, h("strong", { text: "Labelled by an AI assistant, one rater, " + summary.audit.sampled + " items, not checked by a human." })),
        h("p", { text: "Items were sampled from the " + summary.audit.population_gold_absent_fills + " places where sampled run 1 filled a slot gold leaves empty: " + summary.audit.labels.unsupported + " judged unsupported, " + summary.audit.labels.debatable + " debatable, " + summary.audit.labels.supported_label_gap + " supported but missing from gold. Treat it as one opinion." })
      ]),
      block("cost", "Latency and cost", [
        UI.dataTable("Latency and estimated cost", ["Approach", "Latency median", "p95", "API charge per turn", "Estimated electricity per million turns"],
          [["Rules baseline", C.duration(rules.latency.median_s), C.duration(rules.latency.p95_s), "$0", usd(rules.cost.estimated_electricity_usd_per_million_turns)],
            ["Language model", C.duration(llm.latency.median_s), C.duration(llm.latency.p95_s), "$0", usd(llm.cost.estimated_electricity_usd_per_million_turns)]]),
        h("p", { class: "muted", text: "Electricity is an estimate, not a metered figure: assumed " + rules.cost.assumed_total_w + " W while the rules run and " + llm.cost.assumed_total_w.toFixed(0) + " W while the model runs (sampled GPU power plus an assumed " + assume.assumed_rest_of_system_w_llm + " W for the rest of the machine), at $" + assume.electricity_usd_per_kwh.toFixed(2) + " per kWh." })
      ]),
      block("limits", "Limitations", h("ul", { class: "limits" },
        h("li", { text: "One small model, one prompt, one GPU and runtime build. Nothing here ranks language models in general against rules." }),
        h("li", { text: "MultiWOZ was public long before this model was trained, so pretraining exposure cannot be excluded: this is not an unseen benchmark." }),
        h("li", { text: "Some test dialogues repeat training dialogues. Excluding those turns gives rules " + C.pct(rules.jga_excluding_train_duplicates) + " and model " + C.pct(llm.jga_excluding_train_duplicates) + "." }),
        h("li", { text: "Gold annotation has gaps, so some counted fills may be reasonable." }),
        h("li", { text: "Re-running on other hardware or builds will not reproduce outputs bit for bit." }))),
      block("trace", "Traceability", [
        h("p", null, "Each case shows its canonical key, for example ", h("code", { text: data.featured.length ? data.featured[0].key : data.turns[0].key }),
          ". The same key identifies the rows in the repository's prediction files under ", h("code", { text: "results/predictions/" }), ". The page address records the view, case and filters, so a link reopens the same state."),
        facts([
          ["Results summary", h("code", { class: "hash", text: source.summary_sha256 })],
          ["Evaluation data", h("code", { class: "hash", text: source.eval_data_sha256 })],
          ["Prompt", h("code", { class: "hash", text: source.prompt_sha256 })]
        ]),
        h("p", { class: "muted", text: "SHA-256 values. Runs recorded between " + summary.run_window_utc[0] + " and " + summary.run_window_utc[1] + "." })
      ]));
  }

  UI.views.method = { title: "Method", render: render };
})();
