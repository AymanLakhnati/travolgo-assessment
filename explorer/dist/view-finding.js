/* First screen: the conclusion, the trade-off, what the counts mean, ways in. */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h;

  function featuredLink(item) {
    return C.link({ view: "evidence", case: item.key, panel: item.view === "seeds" ? "seeds" : "turn",
      hl: item.slot || null });
  }

  function figure(who, name, approach, turns) {
    return h("div", { class: "hero-figure figure-" + who },
      h("p", { class: "figure-name" }, h("span", { class: "swatch swatch-" + who, "aria-hidden": "true" }), name),
      h("p", { class: "figure-value", id: "headline-" + who, text: C.pct(approach.jga) }),
      h("p", { class: "figure-detail", text: approach.jga_correct + " of " + turns + " turns exactly right" }),
      h("p", { class: "figure-detail muted", text: "95% CI " + C.ciText(approach.jga_ci.ci95) }));
  }

  function stability(ctx) {
    var data = ctx.data, summary = data.summary;
    var unstableTag = { A: "unstable_a", B: "unstable_b", C: "unstable_c" };
    var seedsCase = data.featured.find(function (f) { return f.view === "seeds"; });
    return h("aside", { class: "stability", "aria-labelledby": "stability-title", id: "stability" },
      h("p", { class: "kicker", text: "Second finding" }),
      h("h2", { id: "stability-title", text: "Run it again and the answer moves." }),
      h("p", { class: "stability-sub", text: "Share of turns whose predicted state changes across " +
        data.scope.runs_per_condition + " seeds, beside mean joint goal accuracy." }),
      h("div", { class: "stab-head", "aria-hidden": "true" },
        h("span", { text: "Language model decoding" }), h("span", { text: "Turns that change" }),
        h("span", { text: "Mean accuracy" })),
      h("ul", { class: "stab-list" }, data.conditions.map(function (c) {
        var r = summary.repeat[c.key];
        return h("li", null,
          h("a", { class: "stab-row", "data-cond": c.id,
            href: C.link({ view: "evidence", tag: unstableTag[c.id], panel: "seeds" }),
            "aria-label": c.id + " " + c.label + ", " + c.detail + ": " + C.pct(r.any_change_fraction) +
              " of turns change, mean joint goal accuracy " + C.pct(r.jga_mean) +
              ". Open the " + r.turns_with_any_change + " changing turns." },
          h("span", { class: "stab-name" }, h("b", { text: c.id + " " + c.label }),
            h("span", { class: "muted", text: c.detail })),
          h("span", { class: "stab-change" },
            h("span", { class: "stab-big", text: C.pct(r.any_change_fraction) }),
            h("span", { class: "meter", "aria-hidden": "true" },
              h("span", { class: "meter-fill", vars: { w: r.any_change_fraction * 100 + "%" } }))),
          h("span", { class: "stab-acc", text: C.pct(r.jga_mean) })));
      })),
      h("p", { class: "basis", id: "basis-note" },
        h("strong", { text: "Different base from the headline. " }),
        "These are " + data.scope.repeat_turns + " repeated turns, averaged over " +
        data.scope.runs_per_condition + " runs. The headline is one run on all " + data.scope.turns +
        ". On the same " + data.scope.repeat_turns + " turns the rules score " +
        C.pct(summary.repeat.A_sampled.baseline_jga_on_sample) + "."),
      seedsCase ? h("p", null, h("a", { class: "more", href: featuredLink(seedsCase), id: "seeds-entry" },
        "See one turn answered differently by five seeds")) : null);
  }

  function counts(ctx) {
    var data = ctx.data, scope = data.scope, calls = C.callBreakdown(data);
    function item(id, value, title, body) {
      return h("div", { class: "count", id: id },
        h("p", { class: "count-value", text: C.count(value) }),
        h("h3", { text: title }), h("p", { text: body }));
    }
    return h("section", { class: "band", "aria-labelledby": "counts-title" },
      h("h2", { id: "counts-title", class: "section-title", text: "Three counts, three meanings" }),
      h("div", { class: "counts" },
        item("count-turns", scope.turns, "test user turns",
          "Every user message in the " + scope.dialogues + " hotel-only MultiWOZ 2.2 test conversations. " +
          "Headline accuracy is measured on all of them."),
        item("count-repeat", scope.repeat_turns, "turns repeated",
          "A seeded sample of those turns, from " + scope.repeat_dialogues + " conversations, run " +
          scope.runs_per_condition + " times under each of " + data.conditions.length +
          " decoding settings. Stability is measured here."),
        item("count-calls", calls.total, "separate model requests",
          calls.full + " + " + calls.extraRuns + " × " + calls.repeatTurns +
          ": one full pass of sampled decoding, then the other " + calls.extraRuns +
          " runs on the repeated turns. Each was sent on its own; they revisit the same turns, " +
          "so they are not statistically independent samples.")));
  }

  function why(ctx) {
    var data = ctx.data, index = ctx.index, summary = data.summary;
    var first = index.buckets[0], last = index.buckets[index.buckets.length - 1];
    var carried = summary.transitions.llm.carried, rulesCarried = summary.transitions.baseline_rules.carried;
    var tag = index.tagById.get("llm_dropped_carry");
    return h("section", { class: "split", "aria-labelledby": "why-title" },
      h("div", { class: "prose" },
        h("p", { class: "kicker", text: "Why" }),
        h("h2", { id: "why-title", text: "The model often forgets what it was already told." }),
        h("p", { text: "In sampled run 1, on the first user turn the model gets " + C.pct(first.llm.jga) + " of turns exactly right; at " +
          last.label + ", " + C.pct(last.llm.jga) + ". The rules decline too, from " + C.pct(first.rules.jga) +
          " to " + C.pct(last.rules.jga) + "." }),
        h("p", { id: "history-note", text: "The two implementations treat history differently. The model is given the " +
          "dialogue up to the current turn and writes the whole state again. The rules replay the same utterances " +
          "in order and update a running state." }),
        h("p", { text: "Of " + C.count(carried.n) + " slot values that gold carries over from an earlier turn, the model dropped " +
          C.count(carried.dropped) + " and the rules " + C.count(rulesCarried.dropped) + "." }),
        h("p", { class: "actions" },
          h("a", { class: "button", href: C.link({ view: "evidence", tag: tag.id }) },
            "Open the " + tag.count + " turns with a dropped value"),
          h("a", { class: "more", href: C.link({ view: "compare" }) }, "Full comparison"))),
      h("div", { class: "chart-block" },
        h("h3", { class: "chart-title", text: "Joint goal accuracy by user turn" }),
        UI.legend(),
        UI.depthChart(index, { height: 280 }),
        UI.depthTable(index)));
  }

  function cases(ctx) {
    var data = ctx.data;
    return h("section", { class: "band", "aria-labelledby": "featured-title" },
      h("h2", { id: "featured-title", class: "section-title", text: "Turns worth opening" }),
      h("ol", { class: "featured", id: "featured-list" }, data.featured.map(function (item, i) {
        return h("li", null,
          h("a", { class: "featured-item", href: featuredLink(item), "data-featured": item.key },
            h("span", { class: "featured-no", "aria-hidden": "true", text: String(i + 1) }),
            h("span", { class: "featured-text" },
              h("span", { class: "featured-title", text: item.title }),
              h("span", { class: "featured-note", text: item.note }),
              h("span", { class: "featured-meta" },
                h("code", { text: item.key }),
                h("span", { text: item.view === "seeds" ? "same turn, five seeds" : "rules against model" })))));
      })));
  }

  function render(ctx, state, root) {
    var data = ctx.data, summary = data.summary;
    var rules = summary.approaches.baseline_rules, llm = summary.approaches.llm;
    var gap = summary.llm_minus_baseline_jga;
    var onlyRules = ctx.index.tagById.get("rules_only_correct");
    var onlyLlm = ctx.index.tagById.get("llm_only_correct");
    var first = data.featured[0];

    UI.fill(root,
      h("div", { class: "hero" },
        h("section", { class: "headline", "aria-labelledby": "page-title" },
          h("p", { class: "kicker", text: "Hotel dialogue state tracking · MultiWOZ 2.2 test set" }),
          h("h1", { id: "page-title", tabindex: "-1" }, "A page of regex rules beat a small ",
            h("em", { text: "language model." })),
          h("p", { class: "lede" }, "After every user message, each system lists the hotel constraints asked for so far. ",
            h("strong", { text: "Joint goal accuracy" }), " counts a turn only if all " + data.slots.length +
            " slots are exactly right."),
          h("div", { class: "hero-figures" },
            figure("rules", "Rules baseline", rules, data.scope.turns),
            figure("llm", "Qwen2.5 1.5B, sampled", llm, data.scope.turns)),
          UI.intervalStrip([
            { series: "rules", short: "Rules", label: "Rules baseline", value: rules.jga, ci: rules.jga_ci.ci95 },
            { series: "llm", short: "Model", label: "Language model", value: llm.jga, ci: llm.jga_ci.ci95 }
          ], 0.7, [0, 0.2, 0.4, 0.6]),
          h("p", { class: "gap-note", id: "gap-note", text: "Gap: " + C.points(gap.estimate) + " points (95% CI " +
            C.points(gap.ci95[1]) + " to " + C.points(gap.ci95[0]) + "), resampling whole conversations. All " +
            data.scope.turns + " test turns." }),
          h("p", { class: "actions" },
            first ? h("a", { class: "button", id: "cta-first", href: featuredLink(first) }, "Open a case: " + first.title.charAt(0).toLowerCase() + first.title.slice(1)) : null,
            h("a", { class: "more", id: "cta-rules-only", href: C.link({ view: "evidence", tag: onlyRules.id }) },
              onlyRules.count + " turns only the rules got right"),
            h("a", { class: "more", id: "cta-llm-only", href: C.link({ view: "evidence", tag: onlyLlm.id }) },
              onlyLlm.count + " only the model did"))),
        stability(ctx)),
      counts(ctx),
      why(ctx),
      cases(ctx));
  }

  UI.views = UI.views || {};
  UI.views.finding = { title: "Finding", render: render };
  UI.featuredLink = featuredLink;
})();
