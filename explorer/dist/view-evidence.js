/*
 * Case browser. The transcript, and every text snippet of the open
 * conversation, stops at the selected user turn.
 */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h, fill = UI.fill;
  var shell = null;
  var CLEAR = { tag: null, slot: null, err: null, who: "llm", depth: null, rep: false, q: "" };

  function shortDialogue(id) { return id.replace(/\.json$/, ""); }

  function chip(code) {
    var v = C.VERDICTS[code];
    return h("span", { class: "chip v-" + code },
      h("span", { class: "glyph", "aria-hidden": "true", text: v.glyph }), h("span", { class: "chip-label", text: v.label }));
  }

  function mark(ok, who) {
    return h("span", { class: "mark " + (ok ? "mark-ok" : "mark-bad") },
      h("span", { class: "swatch swatch-" + who, "aria-hidden": "true" }),
      h("span", { text: (who === "rules" ? "rules " : "model ") }),
      h("b", { "aria-hidden": "true", text: ok ? "✓" : "✕" }),
      h("span", { class: "sr", text: ok ? "all slots right" : "not all slots right" }));
  }

  /* ---------- filter changes ---------- */

  /* A new filter always lands on a case that satisfies it. */
  function applyFilters(ctx, patch, replace) {
    var next = Object.assign({}, ctx.state(), patch);
    if (patch.slot !== undefined) next.hl = patch.slot;
    if (!next.slot && !next.err) next.who = "llm";
    var matches = C.filterTurns(ctx.index, next);
    if (matches.length && !matches.some(function (t) { return t.key === next.case; })) next.case = matches[0].key;
    var turn = next.case && ctx.index.byKey.get(next.case);
    if (next.panel === "seeds" && turn && !turn.repeat) next.panel = "turn";
    ctx.go(next, replace);
  }

  function hrefWith(state, patch) { return C.serializeState(Object.assign({}, state, patch)); }

  /* ---------- sidebar ---------- */

  function option(value, label) { return h("option", { value: value, text: label }); }

  function selectBox(id, label, options, onChange) {
    var select = h("select", { id: id, "data-fk": id, on: { change: function () { onChange(select.value); } } }, options);
    return { select: select, node: h("label", { class: "field", for: id }, h("span", { text: label }), select) };
  }

  function buildShell(ctx) {
    var data = ctx.data, index = ctx.index;
    var search = h("input", { id: "search", type: "search", placeholder: "words, or an id like SNG01884",
      autocomplete: "off", spellcheck: "false", "data-fk": "search",
      on: { input: function () { applyFilters(ctx, { q: search.value }, true); } } });

    var groups = new Map();
    data.tags.forEach(function (t) {
      if (!groups.has(t.group)) groups.set(t.group, []);
      groups.get(t.group).push(t);
    });
    var tag = selectBox("filter-tag", "Error category",
      [option("", "Any category")].concat(Array.from(groups, function (g) {
        return h("optgroup", { label: g[0] }, g[1].map(function (t) { return option(t.id, t.label + " (" + t.count + ")"); }));
      })), function (v) { applyFilters(ctx, { tag: v || null }); });
    var slot = selectBox("filter-slot", "Slot",
      [option("", "Any slot")].concat(data.slots.map(function (s) { return option(s, C.slotLabel(s)); })),
      function (v) { applyFilters(ctx, { slot: v || null, err: v ? ctx.state().err : null }); });
    var err = selectBox("filter-err", "Slot verdict",
      [option("", "Default"), option("any", "Any error"), option("missing", "Missed"), option("wrong", "Wrong value"),
        option("false_fill", "False fill"), option("present", "Error where gold has a value")],
      function (v) { applyFilters(ctx, { err: v || null }); });
    var who = selectBox("filter-who", "By",
      [option("llm", "Model"), option("rules", "Rules")], function (v) {
        applyFilters(ctx, { who: v, err: ctx.state().err || (ctx.state().slot ? null : "any") });
      });
    var depth = selectBox("filter-depth", "Depth",
      [option("", "Any user turn")].concat(index.buckets.map(function (b) {
        return option(b.id, b.label.charAt(0).toUpperCase() + b.label.slice(1));
      })), function (v) { applyFilters(ctx, { depth: v || null }); });
    var rep = h("input", { type: "checkbox", id: "filter-rep", "data-fk": "filter-rep",
      on: { change: function () { applyFilters(ctx, { rep: rep.checked }); } } });

    var count = h("p", { class: "match-count", id: "match-count", role: "status" });
    var clear = h("button", { type: "button", class: "text-button", id: "clear-filters", "data-fk": "clear-filters",
      on: { click: function () { applyFilters(ctx, CLEAR); search.focus(); } } }, "Clear filters");
    var results = h("ol", { class: "results", id: "results", "aria-label": "Matching turns" });
    var body = h("div", { class: "side-body", id: "side-body" },
      h("form", { class: "filters", role: "search", on: { submit: function (e) { e.preventDefault(); } } },
        h("label", { class: "field", for: "search" }, h("span", { text: "Search utterances and ids" }), search),
        tag.node,
        h("div", { class: "field-row three" }, slot.node, err.node, who.node),
        h("div", { class: "field-row" }, depth.node,
          h("label", { class: "check", for: "filter-rep" }, rep, h("span", { text: "Repeated across seeds only" })))),
      h("div", { class: "result-head" }, count, clear),
      results);
    var toggle = h("button", { type: "button", class: "side-toggle", id: "side-toggle", "aria-controls": "side-body",
      "aria-expanded": "false", on: { click: function () {
        var open = !side.classList.contains("is-open");
        side.classList.toggle("is-open", open);
        toggle.setAttribute("aria-expanded", String(open));
        if (open) search.focus();
      } } });
    var featured = h("ol", { class: "quick", id: "quick-featured" }, data.featured.map(function (item, i) {
      return h("li", null, h("a", { href: UI.featuredLink(item), "data-featured": item.key, title: item.title },
        h("span", { "aria-hidden": "true", text: String(i + 1) }), h("span", { class: "sr", text: item.title })));
    }));
    var side = h("aside", { class: "ev-side", "aria-label": "Find a case" },
      h("div", { class: "quick-wrap" }, h("p", { class: "kicker", text: "Featured cases" }), featured),
      toggle, body);
    var main = h("article", { class: "ev-case", id: "case", "aria-labelledby": "case-key" });
    var live = h("p", { class: "sr", role: "status" });

    return {
      root: [h("h1", { class: "sr", id: "page-title", tabindex: "-1", text: "Evidence: recorded cases" }),
        h("div", { class: "ev-layout" }, side, main), live],
      side: side, toggle: toggle, search: search, tag: tag.select, slot: slot.select, err: err.select,
      who: who.select, depth: depth.select, rep: rep, count: count, clear: clear, results: results,
      featured: featured, main: main, live: live, lastKey: null, ear: null
    };
  }

  function updateSidebar(ctx, state, matches, turn) {
    var el = shell;
    if (el.search.value !== state.q) el.search.value = state.q;
    el.tag.value = state.tag || "";
    el.slot.value = state.slot || "";
    el.err.value = state.err || "";
    el.who.value = state.who;
    el.who.disabled = !state.slot && !state.err;
    el.depth.value = state.depth || "";
    el.rep.checked = state.rep;
    el.count.textContent = C.count(matches.length) + " matching " + (matches.length === 1 ? "turn" : "turns");
    el.clear.hidden = !C.hasFilters(state);
    el.toggle.textContent = "Search and filter · " + C.count(matches.length) + " matching";
    el.featured.querySelectorAll("a").forEach(function (a) {
      if (turn && a.getAttribute("data-featured") === turn.key) a.setAttribute("aria-current", "true");
      else a.removeAttribute("aria-current");
    });

    var items = matches.map(function (t) {
      var snippet = C.resultSnippet(ctx.index, t, turn, state.q);
      var selected = turn && t.key === turn.key;
      return h("li", null, h("a", { class: "result", href: hrefWith(state, { case: t.key, hl: state.slot,
        panel: state.panel === "seeds" && t.repeat ? "seeds" : "turn" }), "data-key": t.key,
      "aria-current": selected ? "true" : null },
      h("span", { class: "result-top" }, h("code", { text: t.key }),
        h("span", { class: "marks" }, mark(t.rules.jga, "rules"), mark(t.llm.jga, "llm"))),
      snippet.hidden
        ? h("span", { class: "result-text is-hidden", text: "Later in the open conversation: text withheld." })
        : h("span", { class: "result-text" },
          h("span", { class: "result-speaker", text: snippet.speaker === "USER" ? "User " : "System " }),
          snippet.before, snippet.match ? h("mark", { text: snippet.match }) : null, snippet.after)));
    });
    fill(el.results, items.length ? items
      : h("li", { class: "empty" }, "No turn matches these filters. ",
        h("button", { type: "button", class: "text-button", on: { click: function () { applyFilters(ctx, CLEAR); } } }, "Clear them")));
  }

  function keepSelectedVisible() {
    var list = shell.results, current = list.querySelector("[aria-current=true]");
    if (!current || !list.clientHeight) return;
    var top = current.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
    if (top < list.scrollTop || top + current.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = Math.max(0, top - list.clientHeight / 3);
    }
  }

  /* ---------- case header ---------- */

  function walker(ctx, state, turn) {
    var siblings = ctx.index.turnsByDialogue.get(turn.dialogue);
    function arrow(direction, id, label, glyph) {
      var key = C.siblingTurn(ctx.index, turn.key, direction);
      return h("button", { type: "button", id: id, "data-fk": id, class: "arrow", "aria-label": label,
        "aria-disabled": key ? null : "true",
        on: { click: function () { walk(ctx, direction); } } }, h("span", { "aria-hidden": "true", text: glyph }));
    }
    return h("nav", { class: "walker", "aria-label": "Turns of this conversation" },
      arrow(-1, "prev-turn", "Previous user turn", "←"),
      h("ol", { class: "pips" }, siblings.map(function (t) {
        return h("li", null, h("a", { href: hrefWith(state, { case: t.key, panel: state.panel === "seeds" && t.repeat ? "seeds" : "turn" }),
          "data-fk": "pip-" + t.user_turn, "aria-current": t.key === turn.key ? "step" : null,
          class: t.llm.jga ? "pip" : "pip pip-bad",
          "aria-label": "User turn " + t.user_turn + (t.llm.jga ? ", model fully right" : ", model not fully right") },
        String(t.user_turn)));
      })),
      arrow(1, "next-turn", "Next user turn", "→"));
  }

  function walk(ctx, direction) {
    var state = ctx.state();
    var key = C.siblingTurn(ctx.index, state.case, direction);
    if (!key) return;
    var turn = ctx.index.byKey.get(key);
    ctx.go(Object.assign({}, state, { case: key, panel: state.panel === "seeds" && turn.repeat ? "seeds" : "turn" }));
  }

  function jump(ctx, direction) {
    var state = ctx.state();
    var matches = C.filterTurns(ctx.index, state);
    var key = C.stepMatch(ctx.index, matches, state.case, direction);
    if (!key) return;
    var turn = ctx.index.byKey.get(key);
    ctx.go(Object.assign({}, state, { case: key, panel: state.panel === "seeds" && turn.repeat ? "seeds" : "turn" }));
  }

  function matchBar(ctx, state, turn, matches) {
    var position = C.matchPosition(matches, turn.key);
    var filtered = C.hasFilters(state);
    var text = !matches.length ? "No turn matches"
      : position ? "Match " + position + " of " + C.count(matches.length)
        : "Outside the " + C.count(matches.length) + " matches";
    function step(direction, id, label) {
      return h("button", { type: "button", id: id, "data-fk": id, "aria-disabled": matches.length ? null : "true",
        on: { click: function () { jump(ctx, direction); } } }, label);
    }
    return h("div", { class: "matchbar" },
      h("p", { id: "match-position" }, h("strong", { text: text }), " ",
        h("span", { class: "muted", text: C.describeFilters(ctx.index, state) }),
        filtered ? h("button", { type: "button", class: "text-button", "data-fk": "bar-clear",
          on: { click: function () { applyFilters(ctx, CLEAR); } } }, "clear") : null),
      h("div", { class: "step" }, step(-1, "prev-match", "‹ Previous match"), step(1, "next-match", "Next match ›")));
  }

  function outcome(ctx, turn, who) {
    var output = turn[who];
    var bad = C.errorSlots(ctx.index, output);
    var name = who === "rules" ? "Rules baseline" : "Language model, sampled run 1";
    var verdict = !output.ok ? "Parse failure: all " + ctx.data.slots.length + " slots count as wrong"
      : !bad.length ? "All " + ctx.data.slots.length + " slots right"
        : bad.length + " of " + ctx.data.slots.length + " slots wrong";
    return h("div", { class: "outcome outcome-" + who, id: "outcome-" + who },
      h("p", { class: "outcome-name" }, h("span", { class: "swatch swatch-" + who, "aria-hidden": "true" }), name),
      h("p", { class: "outcome-verdict" },
        h("span", { class: "stamp " + (output.jga ? "stamp-ok" : "stamp-bad"), "aria-hidden": "true", text: output.jga ? "✓" : "✕" }),
        verdict),
      bad.length && output.ok ? h("p", { class: "outcome-slots", text: bad.map(function (s) {
        return C.slotLabel(s) + " (" + C.VERDICTS[C.cellCode(output, s)].label + ")";
      }).join(", ") }) : null);
  }

  /* ---------- transcript ---------- */

  function transcript(ctx, state, turn) {
    var said = C.visibleUtterances(ctx.index, turn);
    var fresh = C.newUtterances(ctx.index, turn).length;
    var q = state.q.trim().toLowerCase();
    function bubble(u, i) {
      var isNow = i === said.length - 1;
      var text = u.text.replace(/\s+/g, " ").trim();
      var at = q ? text.toLowerCase().indexOf(q) : -1;
      return h("li", { class: "msg msg-" + u.speaker.toLowerCase() + (i >= said.length - fresh ? " is-new" : "") + (isNow ? " is-now" : "") },
        h("span", { class: "speaker", text: (u.speaker === "USER" ? "User" : "System") + (isNow ? " · this turn" : "") }),
        h("p", null, at < 0 ? text : [text.slice(0, at), h("mark", { text: text.slice(at, at + q.length) }), text.slice(at + q.length)]));
    }
    var split = Math.max(0, said.length - 3);
    var narrow = window.matchMedia("(max-width: 760px)").matches;
    var earlier = split > 0 ? h("details", { class: "earlier", open: !narrow },
      h("summary", { text: split + " earlier " + (split === 1 ? "message" : "messages") }),
      h("ol", { class: "chat" }, said.slice(0, split).map(bubble))) : null;
    return h("section", { class: "transcript", "aria-labelledby": "transcript-title" },
      h("h3", { id: "transcript-title", text: "Conversation up to this turn" }),
      h("div", { class: "scroll", id: "transcript", tabindex: "0", role: "region", "aria-label": "Transcript up to the selected turn" },
        earlier, h("ol", { class: "chat" }, said.slice(split).map(function (u, i) { return bubble(u, i + split); }))),
      h("p", { class: "muted small", text: "Later turns are not shown: neither system saw them." }));
  }

  /* ---------- comparison table ---------- */

  function valueNode(cell) {
    if (cell.code === "parse") return h("span", { class: "value none", text: "no usable output" });
    if (cell.value === null) return h("span", { class: "value none", text: "—" });
    return h("span", { class: "value", text: cell.value });
  }

  function flagNode() {
    return h("span", { class: "flag", title: "The gold-free wording check did not find support for this value" },
      h("span", { "aria-hidden": "true", text: "⚑ " }), "grounding flag");
  }

  var AUDIT_LABELS = { unsupported: "unsupported", debatable: "debatable", supported_label_gap: "supported, missing from gold" };

  function auditNote(item) {
    return h("span", { class: "audit" },
      h("b", { text: "AI-labelled audit: " + (AUDIT_LABELS[item.label] || item.label) }), " (" + item.reason + ")");
  }

  var KIND_LABELS = { new: "stated this turn", carried: "carried over", changed: "corrected this turn", removed: "withdrawn this turn" };

  function goldCell(turn, slot) {
    var values = turn.gold[slot];
    var kind = turn.kinds[slot];
    return [values
      ? h("span", { class: "value" }, values.map(function (v, i) {
        return [i ? h("span", { class: "or", text: " or " }) : null, v];
      }))
      : h("span", { class: "value none", text: "— empty" }),
    kind ? h("span", { class: "kind", text: KIND_LABELS[kind] || kind }) : null];
  }

  function predictionCell(turn, who, slot) {
    var cell = C.slotVerdict(turn, turn[who], slot);
    var audit = who === "llm" ? turn.audit.filter(function (a) { return a.slot === slot; }) : [];
    return [h("span", { class: "cell-line" }, chip(cell.code),
      cell.code === "empty" || cell.code === "missing" ? null : valueNode(cell)),
    cell.flagged ? flagNode() : null, audit.map(auditNote)];
  }

  function slotTable(ctx, state, turn) {
    var parseBanner = turn.llm.ok ? null : h("p", { class: "banner", id: "parse-banner" },
      h("b", { text: "! Parse failure. " }), "The strict parser rejected the model output (" + turn.llm.failure +
      "), so every slot counts as wrong.");
    function td(role, label, cls, content) {
      return h(role, { class: cls, "data-label": label, role: role === "th" ? "rowheader" : "cell", scope: role === "th" ? "row" : null }, content);
    }
    var table = h("table", { class: "slots", id: "slot-table", role: "table" },
      h("caption", { class: "sr" }, "Gold, rules and model state for " + turn.key),
      h("thead", { role: "rowgroup" }, h("tr", { role: "row" },
        h("th", { scope: "col", role: "columnheader", text: "Slot" }),
        h("th", { scope: "col", role: "columnheader", text: "Gold (any of)" }),
        h("th", { scope: "col", role: "columnheader" }, h("span", { class: "swatch swatch-rules", "aria-hidden": "true" }), "Rules"),
        h("th", { scope: "col", role: "columnheader" }, h("span", { class: "swatch swatch-llm", "aria-hidden": "true" }), "Model, run 1"))),
      h("tbody", { role: "rowgroup" }, ctx.data.slots.map(function (slot) {
        var quiet = !turn.gold[slot] && C.cellCode(turn.rules, slot) === "empty" && C.cellCode(turn.llm, slot) === "empty";
        return h("tr", { role: "row", "data-slot": slot, class: (quiet ? "is-quiet" : "") + (state.hl === slot ? " is-hl" : "") },
          td("th", "Slot", "c-slot", [h("span", { text: C.slotLabel(slot) }),
            state.hl === slot ? h("span", { class: "sr", text: " (highlighted)" }) : null]),
          td("td", "Gold", "c-gold", goldCell(turn, slot)),
          td("td", "Rules", "c-rules", predictionCell(turn, "rules", slot)),
          td("td", "Model", "c-llm", predictionCell(turn, "llm", slot)));
      })));
    return h("section", { class: "verdicts", "aria-labelledby": "verdicts-title" },
      h("h3", { id: "verdicts-title", text: "Slot by slot" }),
      parseBanner, table,
      h("p", { class: "muted small", text: "A grounding flag means a wording check that never sees gold found no support. Audit labels come from one AI rater, not a human." }),
      h("details", { class: "raw", id: "raw-output" }, h("summary", { text: "Raw model output (sampled, run 1)" }),
        h("pre", { tabindex: "0", text: turn.llm.raw === null ? "" : turn.llm.raw })));
  }

  /* ---------- same turn, five seeds ---------- */

  function seedPips(ctx, runs) {
    var seeds = ctx.data.scope.seeds;
    return h("span", { class: "seeds", role: "img", "aria-label": "seeds " + runs.map(function (r) { return seeds[r - 1]; }).join(", ") },
      seeds.map(function (_, i) {
        var on = runs.indexOf(i + 1) >= 0;
        return h("span", { class: on ? "seed on" : "seed", "aria-hidden": "true", text: on ? String(i + 1) : "" });
      }));
  }

  function seedsPanel(ctx, state, turn) {
    var data = ctx.data;
    var shown = data.conditions.filter(function (c) { return !state.cond || c.id === state.cond; });
    var runs = data.scope.runs_per_condition;
    var summaries = h("ul", { class: "cond-summaries" }, data.conditions.map(function (c) {
      var outputs = turn.repeat[c.id];
      var distinct = C.distinctStates(outputs);
      return h("li", { class: "cond-summary" + (distinct > 1 ? " varies" : ""), "data-cond": c.id },
        h("p", { class: "cond-name" }, h("b", { text: c.id + " " + c.label }), h("span", { class: "muted", text: c.detail })),
        h("p", { class: "cond-state" }, distinct > 1
          ? [h("strong", { text: "≠ " + distinct + " different states" }), " in " + runs + " runs"]
          : [h("strong", { text: "= same state" }), " in all " + runs + " runs"]),
        h("p", { class: "muted", text: C.jointCorrectRuns(outputs) + " of " + runs + " runs fully right" }));
    }));
    var choose = h("div", { class: "segmented", role: "group", "aria-label": "Decoding conditions shown" },
      [{ id: null, label: "All three" }].concat(data.conditions.map(function (c) { return { id: c.id, label: c.id + " " + c.label }; }))
        .map(function (c) {
          return h("button", { type: "button", "data-fk": "cond-" + (c.id || "all"), id: "cond-" + (c.id || "all"),
            "aria-pressed": String(state.cond === c.id), on: { click: function () {
              ctx.go(Object.assign({}, ctx.state(), { cond: c.id }), true);
            } } }, c.label);
        }));

    var quiet = [];
    var rows = [];
    data.slots.forEach(function (slot) {
      var variants = shown.map(function (c) { return C.slotVariants(turn, turn.repeat[c.id], slot); });
      var silent = !turn.gold[slot] && variants.every(function (v) {
        return v.every(function (g) { return g.code === "empty" || g.code === "parse"; });
      });
      if (silent && state.hl !== slot) { quiet.push(C.slotLabel(slot)); return; }
      var varies = variants.some(function (v) { return v.length > 1; });
      var between = new Set(variants.map(function (v) {
        return v.map(function (g) { return g.id; }).sort().join("|");
      })).size > 1;
      rows.push(h("tr", { role: "row", "data-slot": slot, class: (varies || between ? "differs" : "") + (state.hl === slot ? " is-hl" : "") },
        h("th", { scope: "row", role: "rowheader", class: "c-slot" }, h("span", { text: C.slotLabel(slot) }),
          varies ? h("span", { class: "diff-note", text: "≠ varies by seed" })
            : between ? h("span", { class: "diff-note", text: "≠ differs by decoding" }) : null),
        h("td", { role: "cell", class: "c-gold", "data-label": "Gold" }, goldCell(turn, slot)),
        shown.map(function (c, i) {
          return h("td", { role: "cell", class: "c-cond" + (variants[i].length > 1 ? " varies" : ""), "data-label": c.id + " " + c.label, "data-cond": c.id },
            variants[i].map(function (group) {
              return h("div", { class: "variant" }, seedPips(ctx, group.runs),
                h("span", { class: "cell-line" }, chip(group.code),
                  group.value !== null ? h("span", { class: "value", text: group.value }) : null),
                group.flagged ? flagNode() : null);
            }));
        })));
    });

    var table = h("table", { class: "slots seeds-table cols-" + shown.length, id: "seeds-table", role: "table" },
      h("caption", { class: "sr" }, "State of each run for " + turn.key),
      h("thead", { role: "rowgroup" }, h("tr", { role: "row" },
        h("th", { scope: "col", role: "columnheader", text: "Slot" }),
        h("th", { scope: "col", role: "columnheader", text: "Gold (any of)" }),
        shown.map(function (c) { return h("th", { scope: "col", role: "columnheader", text: c.id + " " + c.label }); }))),
      h("tbody", { role: "rowgroup" }, rows));

    var raw = h("details", { class: "raw", id: "raw-runs" }, h("summary", { text: "Raw output of each run" }),
      shown.map(function (c) {
        return h("div", null, h("h4", { text: c.id + " " + c.label }), h("ol", { class: "raw-list" },
          turn.repeat[c.id].map(function (o, i) {
            return h("li", null, h("span", { class: "muted", text: "seed " + data.scope.seeds[i] +
              (o.ok ? "" : " · parse failure: " + o.failure) }), h("pre", { tabindex: "0", text: o.raw }));
          })));
      }));

    return h("section", { class: "seedview", "aria-labelledby": "seeds-title" },
      h("h3", { id: "seeds-title", text: "Same turn, five seeds" }),
      summaries, choose,
      h("p", { class: "seed-key" }, "Squares are runs 1 to " + runs + " (seeds " + data.scope.seeds.join(", ") + "). A filled square means that run gave that answer."),
      table,
      quiet.length ? h("p", { class: "muted small", text: "Empty in gold and in every run shown: " + quiet.join(", ") + "." }) : null,
      turn.audit.length ? h("p", { class: "muted small" }, "Sampled run 1 on this turn is in the fill audit: ",
        turn.audit.map(function (a) { return [C.slotLabel(a.slot) + " = " + a.value + ", ", auditNote(a), ". "]; })) : null,
      raw);
  }

  /* ---------- the case ---------- */

  function renderCase(ctx, state, turn, matches) {
    var data = ctx.data;
    var total = ctx.index.turnsByDialogue.get(turn.dialogue).length;
    var featured = data.featured.find(function (f) { return f.key === turn.key; });
    var seeds = state.panel === "seeds" && !!turn.repeat;
    function tab(id, label, disabled) {
      var active = (id === "seeds") === seeds;
      return h("button", { type: "button", id: "panel-" + id, "data-fk": "panel-" + id, "aria-pressed": String(active),
        "aria-disabled": disabled ? "true" : null, on: { click: function () {
          if (!disabled) ctx.go(Object.assign({}, ctx.state(), { panel: id }));
        } } }, label);
    }
    fill(shell.main,
      matchBar(ctx, state, turn, matches),
      h("header", { class: "case-head" },
        h("div", { class: "case-id" },
          h("p", { class: "kicker", text: "Recorded case · conversation " + shortDialogue(turn.dialogue) + " · user turn " +
            turn.user_turn + " of " + total }),
          h("h2", { id: "case-key" }, h("code", { text: turn.key })),
          h("button", { type: "button", class: "text-button", id: "copy-key", "data-fk": "copy-key",
            on: { click: function () { ctx.copy(turn.key, "Case key copied"); } } }, "copy key")),
        walker(ctx, state, turn)),
      featured ? h("aside", { class: "case-note", id: "case-note" },
        h("p", { class: "kicker", text: "Featured" }), h("h3", { text: featured.title }), h("p", { text: featured.note })) : null,
      h("div", { class: "outcomes" }, outcome(ctx, turn, "rules"), outcome(ctx, turn, "llm")),
      turn.tags.length ? h("ul", { class: "tags", "aria-label": "Categories of this turn" }, turn.tags.map(function (id) {
        var t = ctx.index.tagById.get(id);
        return h("li", null, h("a", { href: hrefWith(state, Object.assign({}, CLEAR, { tag: id })), title: t.description,
          "aria-current": state.tag === id ? "true" : null }, t.label));
      })) : null,
      h("div", { class: "segmented panels", role: "group", "aria-label": "What to compare" },
        tab("turn", "Rules against model", false),
        tab("seeds", turn.repeat ? "Same turn, five seeds" : "Five seeds: turn not in the repeat sample", !turn.repeat)),
      seeds ? h("div", { class: "case-grid stacked" }, transcript(ctx, state, turn), seedsPanel(ctx, state, turn))
        : h("div", { class: "case-grid" }, transcript(ctx, state, turn), slotTable(ctx, state, turn)),
      h("p", { class: "muted small keys-hint" }, "Keyboard: ", h("kbd", { text: "←" }), " ", h("kbd", { text: "→" }),
        " walk the conversation, ", h("kbd", { text: "[" }), " ", h("kbd", { text: "]" }), " previous and next match. The key " +
        turn.key + " matches the rows in the repository's prediction files."));
    var box = shell.main.querySelector("#transcript");
    if (box) box.scrollTop = box.scrollHeight;
  }

  function onKey(ctx, e) {
    if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName))) return;
    if (t && t.closest && t.closest("pre, .twin-scroll")) return;
    if (e.key === "ArrowLeft") { e.preventDefault(); walk(ctx, -1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); walk(ctx, 1); }
    else if (e.key === "[" || e.key === "k") { e.preventDefault(); jump(ctx, -1); }
    else if (e.key === "]" || e.key === "j") { e.preventDefault(); jump(ctx, 1); }
  }

  function render(ctx, state, root, fresh) {
    if (fresh || !shell) {
      leave();
      shell = buildShell(ctx);
      shell.ear = function (e) { onKey(ctx, e); };
      document.addEventListener("keydown", shell.ear);
      fill(root, shell.root);
    }
    var turn = state.case ? ctx.index.byKey.get(state.case) : null;
    var matches = C.filterTurns(ctx.index, state);
    updateSidebar(ctx, state, matches, turn);
    var changed = !!turn && shell.lastKey !== turn.key;
    var openBefore = changed ? [] : Array.from(shell.main.querySelectorAll("details.raw[open]"), function (d) { return d.id; });
    if (turn) {
      renderCase(ctx, state, turn, matches);
      openBefore.forEach(function (id) { var d = document.getElementById(id); if (d) d.open = true; });
    } else fill(shell.main, h("p", { text: "No case selected." }));
    keepSelectedVisible();
    if (changed) {
      if (shell.lastKey !== null) {
        shell.live.textContent = "Showing " + turn.key + ", user turn " + turn.user_turn;
        if (shell.side.classList.contains("is-open")) {
          shell.side.classList.remove("is-open");
          shell.toggle.setAttribute("aria-expanded", "false");
          shell.main.scrollIntoView({ block: "start" });
        }
      }
      shell.lastKey = turn.key;
    }
  }

  function leave() {
    if (shell && shell.ear) document.removeEventListener("keydown", shell.ear);
    shell = null;
  }

  UI.views.evidence = { title: "Evidence", render: render, leave: leave };
})();
