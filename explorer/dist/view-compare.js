/* Rules against the model, slot by slot; then decoding settings and fills. */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h;
  var NAMES = { rules: "Rules", llm: "Model" };
  var UNSTABLE = { A: "unstable_a", B: "unstable_b", C: "unstable_c" };

  function evidence(patch) { return C.link(Object.assign({ view: "evidence" }, patch)); }

  function section(id, number, title, intro, body) {
    return h("section", { class: "chapter", id: id, "aria-labelledby": id + "-title" },
      h("header", { class: "chapter-head" },
        h("p", { class: "chapter-no", "aria-hidden": "true", text: number }),
        h("h2", { id: id + "-title", tabindex: "-1", text: title }),
        intro),
      h("div", { class: "chapter-body" }, body));
  }

  /* ---- 1. accuracy by slot ---- */
  function accuracy(ctx, state) {
    var data = ctx.data, summary = data.summary, present = state.present;
    var err = present ? "present" : null;
    var rows = data.slots.map(function (slot) {
      var r = C.errorBreakdown(summary, "rules", slot), m = C.errorBreakdown(summary, "llm", slot);
      function bar(who, b) {
        var value = present ? b.activeAccuracy : b.accuracy;
        var errors = present ? b.presentErrors : b.errors;
        return {
          series: who, who: NAMES[who], share: value, text: C.pct(value),
          href: evidence({ slot: slot, who: who, err: err, hl: slot }),
          aria: NAMES[who] + ", " + C.slotLabel(slot) + ": " + C.pct(value) + " accurate, " + errors +
            " turns in error. Open those turns.",
          tip: { title: C.slotLabel(slot), rows: [
            { series: who, value: C.pct(value), label: NAMES[who] + " accuracy" },
            { value: String(errors), label: "turns in error, open them" }] }
        };
      }
      return {
        id: slot, label: C.slotLabel(slot), current: state.slot === slot,
        href: evidence({ slot: slot, err: err, hl: slot }),
        note: "gold has a value on " + r.support + (present ? "" : " of " + r.turns) + " turns",
        bars: [bar("rules", r), bar("llm", m)]
      };
    });
    var floor = summary.approaches.always_empty;
    var intro = [
      h("p", { text: present
        ? "Only turns where gold has a value for the slot: can the system find what was asked for?"
        : "All " + data.scope.turns + " turns. A slot left empty counts as right when gold is empty too, so read these against the floor: predicting nothing at all already scores " +
          C.pct(floor.mean_slot_accuracy) + " of slot decisions, and " + C.pct(floor.jga) + " of whole turns." }),
      h("p", { class: "means" }, "Mean slot accuracy: ",
        h("b", { text: "rules " + C.pct(summary.approaches.baseline_rules.mean_slot_accuracy) }), ", ",
        h("b", { class: "ink-llm", text: "model " + C.pct(summary.approaches.llm.mean_slot_accuracy) }),
        " (all turns).")
    ];
    return section("accuracy", "01", "Accuracy, slot by slot", intro, [
      h("div", { class: "controls" },
        h("div", { class: "segmented", role: "group", "aria-label": "Which turns count" },
          h("button", { type: "button", id: "toggle-all", "data-fk": "toggle-all", "aria-pressed": String(!present),
            on: { click: function () { ctx.patch({ present: false }, true); } } }, "All turns"),
          h("button", { type: "button", id: "toggle-present", "data-fk": "toggle-present", "aria-pressed": String(present),
            on: { click: function () { ctx.patch({ present: true }, true); } } }, "Only where gold has a value")),
        UI.legend("Rules baseline", "Language model, run 1")),
      UI.pairRows(rows, "slot-accuracy"),
      h("p", { class: "hint", text: "Select a bar to open the turns that system got wrong on that slot." }),
      UI.tableTwin("Accuracy by slot", ["Slot", "Gold has value", "Rules, all", "Model, all", "Rules, gold present", "Model, gold present"],
        data.slots.map(function (slot) {
          var r = C.errorBreakdown(summary, "rules", slot), m = C.errorBreakdown(summary, "llm", slot);
          return [C.slotLabel(slot), String(r.support), C.pct(r.accuracy), C.pct(m.accuracy),
            C.pct(r.activeAccuracy), C.pct(m.activeAccuracy)];
        }))
    ]);
  }

  /* ---- 2. kinds of error ---- */
  function errorKinds(ctx, state) {
    var data = ctx.data, summary = data.summary;
    var kinds = [
      { id: "missing", title: "Missed", body: "Gold has a value; the system says nothing." },
      { id: "wrong", title: "Wrong value", body: "Both have a value; they do not match." },
      { id: "false_fill", title: "False fill", body: "Gold is empty; the system filled it." }
    ];
    var table = data.slots.map(function (slot) {
      return { slot: slot, rules: C.errorBreakdown(summary, "rules", slot), llm: C.errorBreakdown(summary, "llm", slot) };
    });
    var max = Math.max.apply(null, table.map(function (t) {
      return Math.max.apply(null, kinds.map(function (k) { return Math.max(t.rules[k.id], t.llm[k.id]); }));
    }));
    var panels = h("div", { class: "triptych" }, kinds.map(function (kind) {
      var totals = {
        rules: C.sum(table.map(function (t) { return t.rules[kind.id]; })),
        llm: C.sum(table.map(function (t) { return t.llm[kind.id]; }))
      };
      return h("div", { class: "panel", "data-kind": kind.id },
        h("h3", null, h("span", { class: "glyph v-" + kind.id, "aria-hidden": "true", text: C.VERDICTS[kind.id].glyph }), kind.title),
        h("p", { class: "panel-body", text: kind.body }),
        h("p", { class: "panel-total" }, h("b", { text: "rules " + C.count(totals.rules) }), " ",
          h("b", { class: "ink-llm", text: "model " + C.count(totals.llm) }), " slot errors"),
        UI.pairRows(table.map(function (t) {
          return {
            id: t.slot, label: C.slotLabel(t.slot), current: state.slot === t.slot,
            bars: ["rules", "llm"].map(function (who) {
              var n = t[who][kind.id];
              var words = NAMES[who] + ", " + C.slotLabel(t.slot) + ": " + n + " " + C.VERDICTS[kind.id].label;
              return {
                series: who, who: NAMES[who], share: n / max, text: String(n),
                href: n ? evidence({ slot: t.slot, who: who, err: kind.id, hl: t.slot }) : null,
                aria: words + (n ? ". Open those turns." : ""),
                tip: { title: C.slotLabel(t.slot) + ", " + C.VERDICTS[kind.id].label,
                  rows: [{ series: who, value: String(n), label: NAMES[who] + " turns" }] }
              };
            })
          };
        }), "compact"));
    }));
    var failures = ctx.index.tagById.get("llm_parse_failure");
    return section("errors", "02", "Three ways to be wrong", [
      h("p", { text: "Counts of turns per slot, on one shared scale. The model both drops values it was told and invents ones it was not." }),
      h("p", null, "Not shown in the bars: ",
        h("a", { href: evidence({ tag: failures.id }), id: "parse-failures-link",
          text: failures.count + " model outputs the strict parser rejected" }),
        ", each scored wrong on every slot. The rules have " + summary.approaches.baseline_rules.parse_failures + ".")
    ], [
      UI.legend("Rules baseline", "Language model, run 1"),
      panels,
      UI.tableTwin("Errors by slot and kind",
        ["Slot", "Rules missed", "Rules wrong", "Rules false fill", "Model missed", "Model wrong", "Model false fill", "Model parse failure"],
        table.map(function (t) {
          return [C.slotLabel(t.slot), String(t.rules.missing), String(t.rules.wrong), String(t.rules.false_fill),
            String(t.llm.missing), String(t.llm.wrong), String(t.llm.false_fill), String(t.llm.parse)];
        }))
    ]);
  }

  /* ---- 3. forgetting ---- */
  function forgetting(ctx) {
    var data = ctx.data, summary = data.summary, index = ctx.index;
    var kinds = [
      { id: "new", label: "Newly stated", tag: null },
      { id: "changed", label: "Corrected", tag: "llm_missed_correction" },
      { id: "carried", label: "Carried over", tag: "llm_dropped_carry" },
      { id: "removed", label: "Withdrawn", tag: null }
    ];
    var rows = kinds.map(function (k) {
      var r = summary.transitions.baseline_rules[k.id], m = summary.transitions.llm[k.id];
      var tagHref = k.tag ? evidence({ tag: k.tag }) : null;
      return {
        id: k.id, label: k.label, href: tagHref, note: C.count(m.n) + " slot values",
        bars: [["rules", r], ["llm", m]].map(function (pair) {
          var who = pair[0], cell = pair[1];
          return {
            series: who, who: NAMES[who], share: cell.accuracy, text: C.pct(cell.accuracy),
            href: who === "llm" ? tagHref : null,
            aria: NAMES[who] + ", " + k.label + ": " + C.pct(cell.accuracy) + " of " + cell.n + " correct",
            tip: { title: k.label, rows: [
              { series: who, value: C.pct(cell.accuracy), label: cell.correct + " of " + cell.n + " correct" },
              { value: String(cell.dropped), label: "dropped" },
              { value: String(cell.wrong_value), label: "wrong value" }] }
          };
        })
      };
    });
    var carried = summary.transitions.llm.carried;
    var dropTag = index.tagById.get("llm_dropped_carry");
    return section("forgetting", "03", "The model forgets", [
      h("p", { text: "Sampled run 1. The two systems treat history differently: the model is given the dialogue up to the current turn and writes the whole state again; the rules replay the same utterances in order and update a running state." }),
      h("p", null, "It dropped ", h("b", { text: C.count(carried.dropped) }), " of " + C.count(carried.n) +
        " carried-over values, against " + C.count(summary.transitions.baseline_rules.carried.dropped) + " for the rules. ",
        h("a", { href: evidence({ tag: dropTag.id }), id: "dropped-link", text: "Open the " + dropTag.count + " turns" }), ".")
    ], [
      h("h3", { class: "chart-title", text: "Joint goal accuracy by position of the user turn" }),
      UI.legend("Rules baseline", "Language model, run 1"),
      UI.depthChart(index, { height: 320 }),
      h("p", { class: "hint", text: "Select a point to open the turns that system did not get exactly right at that depth; select an axis label for every turn at that depth." }),
      UI.depthTable(index),
      h("h3", { class: "chart-title spaced", text: "Slot accuracy by what gold did at that turn" }),
      UI.legend("Rules baseline", "Language model, run 1"),
      UI.pairRows(rows, "transitions"),
      UI.tableTwin("Accuracy by what gold did", ["Gold at this turn", "Slot values", "Rules correct", "Model correct", "Rules dropped", "Model dropped"],
        kinds.map(function (k) {
          var r = summary.transitions.baseline_rules[k.id], m = summary.transitions.llm[k.id];
          return [k.label, String(m.n), C.pct(r.accuracy), C.pct(m.accuracy), String(r.dropped), String(m.dropped)];
        }))
    ]);
  }

  /* ---- 4. decoding conditions ---- */
  function diffText(d) {
    var crosses = d.ci95[0] <= 0 && d.ci95[1] >= 0;
    return C.points(d.estimate, true) + " points (95% CI " + C.points(d.ci95[0], true) + " to " +
      C.points(d.ci95[1], true) + "), " + (crosses ? "an interval that includes zero" : "an interval that excludes zero");
  }

  function conditions(ctx) {
    var data = ctx.data, summary = data.summary;
    var rep = summary.repeat;
    var changeRows = data.conditions.map(function (c) {
      var r = rep[c.key];
      var href = evidence({ tag: UNSTABLE[c.id], panel: "seeds" });
      return {
        id: c.id, label: c.id + " " + c.label, href: href, note: c.detail,
        bars: [{ series: "llm", who: "", share: r.any_change_fraction, text: C.pct(r.any_change_fraction), href: href,
          aria: c.label + ": " + r.turns_with_any_change + " of " + r.n_turns + " turns change across seeds. Open them.",
          tip: { title: c.label, rows: [{ series: "llm", value: r.turns_with_any_change + " of " + r.n_turns, label: "turns change" }] } }]
      };
    });
    function fails(r) { return C.sum(r.per_run_parse_failures); }
    var table = data.conditions.map(function (c) {
      var r = rep[c.key];
      return [c.id + " " + c.label, C.pct(r.any_change_fraction), C.pct(r.pairwise_disagreement),
        C.pct(r.jga_mean), C.pct(r.jga_min) + " to " + C.pct(r.jga_max),
        fails(r) + " of " + C.count(r.n_turns * r.n_runs), C.pct(r.fill.rate_per_absent_opportunity),
        C.duration(r.latency.median_s) + " / " + C.duration(r.latency.p95_s)];
    });
    var order = summary.grammar_order_diagnostic;
    var inOrder = order.free_output_in_grammar_order, out = order.free_output_out_of_grammar_order;
    var cache = summary.greedy_cache_diagnostic;
    var grammarCase = data.featured.filter(function (f) { return f.view === "seeds"; }).slice(-1)[0];

    return section("decoding", "04", "Stable or accurate: three ways to decode", [
      h("p", { text: "One setting changes between conditions. All numbers here are on the " + data.scope.repeat_turns +
        " repeated turns, " + data.scope.runs_per_condition + " runs each; they are not comparable one-to-one with the single run on " +
        data.scope.turns + " turns above." }),
      h("p", null, "Greedy minus sampled: " + diffText(summary.interventions.B_greedy_minus_A_sampled_jga) + "."),
      h("p", null, "Grammar minus sampled: " + diffText(summary.interventions.C_grammar_minus_A_sampled_jga) + ".")
    ], [
      h("div", { class: "duo" },
        h("div", null,
          h("h3", { class: "chart-title", text: "Turns whose state changed across seeds" }),
          UI.pairRows(changeRows, "single")),
        h("div", null,
          h("h3", { class: "chart-title", text: "Joint goal accuracy, one dot per run" }),
          UI.runStrip(data))),
      UI.tableTwin("Decoding conditions side by side",
        ["Condition", "Turns changed", "Pairwise disagreement", "Mean JGA", "Range over runs", "Parse failures", "Fills of gold-empty slots", "Latency median / p95"],
        table, true),
      h("div", { class: "notes" },
        h("div", { class: "note" },
          h("p", { class: "kicker", text: "Why the grammar loses · post-hoc" }),
          h("p", { text: "The grammar fixes the key order. Where the free-text output of the same run already used that order (" +
            inOrder.outputs + " outputs), grammar and free decoding score alike: " + C.pct(inOrder.grammar_jga) + " and " +
            C.pct(inOrder.free_jga) + ". Where it did not (" + out.outputs + "), the grammar run falls to " +
            C.pct(out.grammar_jga) + " against " + C.pct(out.free_jga) + "." }),
          grammarCase ? h("p", null, h("a", { class: "more", href: UI.featuredLink(grammarCase) }, grammarCase.title)) : null),
        h("div", { class: "note" },
          h("p", { class: "kicker", text: "What is left under greedy · post-hoc" }),
          h("p", { text: "Raw text changed on " + cache.cache_reuse_differed.raw_text_changed + " of the " +
            cache.cache_reuse_differed.turns + " turns whose prompt-cache reuse differed between runs, and on " +
            cache.same_cache_reuse_in_all_runs.raw_text_changed + " of the " + cache.same_cache_reuse_in_all_runs.turns +
            " where it did not. At temperature 0 the seed has no role." }),
          h("p", null, h("a", { class: "more", href: evidence({ tag: "unstable_b", panel: "seeds" }) },
            "Open the " + ctx.index.tagById.get("unstable_b").count + " greedy turns that still differ"))))
    ]);
  }

  /* ---- 5. fills nobody asked for ---- */
  function fills(ctx, state) {
    var data = ctx.data, summary = data.summary;
    var llm = summary.fills.llm, rules = summary.fills.baseline_rules;
    var audit = summary.audit, catcher = summary.catcher.llm, after = catcher.if_flagged_slots_were_deleted;
    var max = Math.max.apply(null, data.slots.map(function (slot) {
      return Math.max(llm.per_slot["hotel-" + slot].rate, rules.per_slot["hotel-" + slot].rate);
    }));
    var rows = data.slots.map(function (slot) {
      return {
        id: slot, label: C.slotLabel(slot), current: state.slot === slot,
        bars: [["rules", rules], ["llm", llm]].map(function (pair) {
          var who = pair[0], cell = pair[1].per_slot["hotel-" + slot];
          return {
            series: who, who: NAMES[who], share: cell.rate / max, text: C.pct(cell.rate),
            href: cell.fills ? evidence({ slot: slot, who: who, err: "false_fill", hl: slot }) : null,
            aria: NAMES[who] + ", " + C.slotLabel(slot) + ": filled " + cell.fills + " of " + cell.absent_opportunities +
              " gold-empty cases" + (cell.fills ? ". Open those turns." : ""),
            tip: { title: C.slotLabel(slot), rows: [{ series: who, value: cell.fills + " of " + cell.absent_opportunities, label: "gold-empty cases filled" }] }
          };
        })
      };
    });
    var flagTag = ctx.index.tagById.get("grounding_flag");
    var auditTag = ctx.index.tagById.get("audited");
    return section("fills", "05", "Values nobody asked for", [
      h("p", null, "Of the slot cases gold leaves empty, the model filled ",
        h("b", { class: "ink-llm", text: C.pct(llm.rate_per_absent_opportunity) }),
        " (" + C.count(llm.fills) + " of " + C.count(llm.absent_opportunities) + ") and the rules ",
        h("b", { text: C.pct(rules.rate_per_absent_opportunity) }),
        " (" + C.count(rules.fills) + " of " + C.count(rules.absent_opportunities) + "). Parsed outputs only."),
      h("p", { text: "This is a proxy: it also counts places where the annotation is incomplete." })
    ], [
      UI.legend("Rules baseline", "Language model, run 1"),
      UI.pairRows(rows, "fill-rates"),
      UI.tableTwin("Fills of gold-empty slots", ["Slot", "Rules filled", "Rules cases", "Rules rate", "Model filled", "Model cases", "Model rate"],
        data.slots.map(function (slot) {
          var r = rules.per_slot["hotel-" + slot], m = llm.per_slot["hotel-" + slot];
          return [C.slotLabel(slot), String(r.fills), String(r.absent_opportunities), C.pct(r.rate),
            String(m.fills), String(m.absent_opportunities), C.pct(m.rate)];
        })),
      h("div", { class: "notes" },
        h("div", { class: "note" },
          h("p", { class: "kicker", text: "Audit · labelled by an AI assistant, not by a human" }),
          h("p", { text: "Of " + audit.sampled + " sampled model fills, one AI rater judged " + audit.labels.unsupported +
            " unsupported (" + C.pct(audit.unsupported_share_of_fills) + ", 95% interval " +
            C.ciText(audit.unsupported_share_wilson95) + "), " + audit.labels.debatable + " debatable and " +
            audit.labels.supported_label_gap + " supported but missing from gold." }),
          h("p", null, h("a", { class: "more", href: evidence({ tag: auditTag.id }) }, "Open the " + auditTag.count + " audited turns"))),
        h("div", { class: "note" },
          h("p", { class: "kicker", text: "A grounding check that never sees gold" }),
          h("p", { text: "A wording check flags " + catcher.flagged + " model values. Against gold-empty fills its precision is " +
            C.pct(catcher.gold_absent_fill.precision) + " and recall " + C.pct(catcher.gold_absent_fill.recall) +
            ". Deleting every flagged value would move joint accuracy from " + C.pct(after.jga_before) + " to " +
            C.pct(after.jga_after) + ", and would also delete " + after.correct_values_deleted + " correct values." }),
          h("p", null, h("a", { class: "more", href: evidence({ tag: flagTag.id }) }, "Open the " + flagTag.count + " flagged turns"))))
    ]);
  }

  function render(ctx, state, root) {
    var chapters = [["accuracy", "Slots"], ["errors", "Error kinds"], ["forgetting", "Forgetting"],
      ["decoding", "Decoding"], ["fills", "Invented values"]];
    UI.fill(root,
      h("header", { class: "page-head" },
        h("p", { class: "kicker", text: "Compare" }),
        h("h1", { id: "page-title", tabindex: "-1", text: "Where the gap comes from" }),
        h("nav", { class: "chapters", "aria-label": "Sections on this page" }, chapters.map(function (c, i) {
          return h("button", { type: "button", "data-chapter": c[0], on: { click: function () {
            var target = document.getElementById(c[0]);
            target.scrollIntoView({ block: "start" });
            document.getElementById(c[0] + "-title").focus({ preventScroll: true });
          } } }, h("span", { "aria-hidden": "true", text: "0" + (i + 1) + " " }), c[1]);
        }))),
      accuracy(ctx, state),
      errorKinds(ctx, state),
      forgetting(ctx),
      conditions(ctx),
      fills(ctx, state));
  }

  UI.views.compare = { title: "Compare", render: render };
})();
