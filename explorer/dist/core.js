/*
 * Pure logic of the explorer: URL state, filtering, search, navigation,
 * aggregation helpers and formatting. No DOM access. Loads as a classic script
 * (global ExplorerCore) and with require() in node.
 *
 * Verdicts, flags, tags and aggregates come from the exporter; nothing here
 * normalises or re-scores a prediction.
 */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ExplorerCore = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /* The one global data.js assigns (data contract v1). */
  var DATA_GLOBAL = "EXPLORER_DATA";

  var VIEWS = ["finding", "compare", "evidence", "method"];
  var PANELS = ["turn", "seeds"];
  var ERRS = ["any", "missing", "wrong", "false_fill", "present"];
  var WHOS = ["llm", "rules"];
  var ERROR_CODES = { missing: true, wrong: true, false_fill: true, parse: true };

  var VERDICTS = {
    correct: { glyph: "✓", label: "correct" },
    missing: { glyph: "○", label: "missing" },
    wrong: { glyph: "✕", label: "wrong" },
    false_fill: { glyph: "+", label: "false fill" },
    empty: { glyph: "·", label: "correctly empty" },
    parse: { glyph: "!", label: "parse failure" }
  };

  var SLOT_LABELS = {
    area: "Area", pricerange: "Price range", type: "Type", stars: "Stars",
    parking: "Parking", internet: "Internet", name: "Name", bookday: "Booking day",
    bookpeople: "People", bookstay: "Nights"
  };

  function findData(scope) { return (scope && scope[DATA_GLOBAL]) || null; }

  /* ---------- URL state ---------- */

  function defaultState() {
    return {
      view: "finding", case: null, panel: "turn", cond: null, hl: null,
      q: "", tag: null, slot: null, err: null, who: "llm", depth: null, rep: false,
      present: false
    };
  }

  function encodeKey(key) { return String(key).replace("#", "~"); }
  function decodeKey(key) { return String(key).replace("~", "#"); }

  function safeDecode(text) {
    try { return decodeURIComponent(text.replace(/\+/g, " ")); } catch (e) { return ""; }
  }

  function parseHash(hash) {
    var state = defaultState();
    var body = String(hash || "").replace(/^#/, "");
    if (!body) return state;
    body.split("&").forEach(function (pair) {
      var eq = pair.indexOf("=");
      if (eq < 1) return;
      var name = safeDecode(pair.slice(0, eq));
      var value = safeDecode(pair.slice(eq + 1));
      if (!value) return;
      if (name === "view" && VIEWS.indexOf(value) >= 0) state.view = value;
      else if (name === "case") state.case = decodeKey(value);
      else if (name === "panel" && PANELS.indexOf(value) >= 0) state.panel = value;
      else if (name === "cond") state.cond = value;
      else if (name === "hl") state.hl = value;
      else if (name === "q") state.q = value.slice(0, 120);
      else if (name === "tag") state.tag = value;
      else if (name === "slot") state.slot = value;
      else if (name === "err" && ERRS.indexOf(value) >= 0) state.err = value;
      else if (name === "who" && WHOS.indexOf(value) >= 0) state.who = value;
      else if (name === "depth") state.depth = value;
      else if (name === "rep") state.rep = value === "1";
      else if (name === "present") state.present = value === "1";
    });
    return state;
  }

  function serializeState(state) {
    var s = Object.assign(defaultState(), state);
    var parts = ["view=" + s.view];
    function add(name, value) { parts.push(name + "=" + encodeURIComponent(value)); }
    if (s.view === "evidence") {
      if (s.case) add("case", encodeKey(s.case));
      if (s.panel !== "turn") add("panel", s.panel);
      if (s.cond) add("cond", s.cond);
      if (s.hl) add("hl", s.hl);
      if (s.tag) add("tag", s.tag);
      if (s.slot) add("slot", s.slot);
      if (s.err) add("err", s.err);
      if (s.who !== "llm") add("who", s.who);
      if (s.depth) add("depth", s.depth);
      if (s.rep) add("rep", "1");
      if (s.q) add("q", s.q);
    } else if (s.view === "compare") {
      if (s.present) add("present", "1");
      if (s.slot) add("slot", s.slot);
    }
    return "#" + parts.join("&");
  }

  function link(patch) { return serializeState(Object.assign(defaultState(), patch)); }

  /* Drop anything the data does not know about, so a hand-edited URL cannot break a view. */
  function normalizeState(state, index) {
    var s = Object.assign(defaultState(), state);
    if (s.case && !index.byKey.has(s.case)) s.case = null;
    if (s.tag && !index.tagById.has(s.tag)) s.tag = null;
    if (s.slot && index.data.slots.indexOf(s.slot) < 0) s.slot = null;
    if (s.hl && index.data.slots.indexOf(s.hl) < 0) s.hl = null;
    if (s.cond && !index.data.conditions.some(function (c) { return c.id === s.cond; })) s.cond = null;
    if (s.depth && !index.buckets.some(function (b) { return b.id === s.depth; })) s.depth = null;
    if (s.who !== "llm" && !s.slot && !s.err) s.who = "llm";
    if (s.panel === "seeds" && s.case && !index.byKey.get(s.case).repeat) s.panel = "turn";
    return s;
  }

  /* ---------- index ---------- */

  function buildIndex(data) {
    var index = {
      data: data,
      byKey: new Map(),
      order: new Map(),
      dialogueById: new Map(),
      turnsByDialogue: new Map(),
      tagById: new Map(),
      buckets: depthBuckets(data.summary)
    };
    data.dialogues.forEach(function (d) { index.dialogueById.set(d.id, d); });
    data.tags.forEach(function (t) { index.tagById.set(t.id, t); });
    data.turns.forEach(function (turn, position) {
      index.byKey.set(turn.key, turn);
      index.order.set(turn.key, position);
      if (!index.turnsByDialogue.has(turn.dialogue)) index.turnsByDialogue.set(turn.dialogue, []);
      index.turnsByDialogue.get(turn.dialogue).push(turn);
    });
    index.turnsByDialogue.forEach(function (list) {
      list.sort(function (a, b) { return a.turn_id - b.turn_id; });
    });
    return index;
  }

  /* The only transcript a turn may show: everything up to and including its user utterance. */
  function visibleUtterances(index, turn) {
    return index.dialogueById.get(turn.dialogue).utterances.slice(0, turn.upto);
  }

  /* The utterances this turn added: the system reply (if any) and the user message. */
  function newUtterances(index, turn) {
    var list = index.turnsByDialogue.get(turn.dialogue);
    var at = list.indexOf(turn);
    var from = at > 0 ? list[at - 1].upto : 0;
    return index.dialogueById.get(turn.dialogue).utterances.slice(from, turn.upto);
  }

  function userUtterance(index, turn) {
    return index.dialogueById.get(turn.dialogue).utterances[turn.upto - 1];
  }

  /* ---------- search and filtering ---------- */

  function searchTurn(index, turn, query) {
    var q = String(query || "").trim().toLowerCase();
    if (!q) return { utterance: userUtterance(index, turn), at: -1, length: 0 };
    var fresh = newUtterances(index, turn);
    for (var i = fresh.length - 1; i >= 0; i--) {
      var at = fresh[i].text.toLowerCase().indexOf(q);
      if (at >= 0) return { utterance: fresh[i], at: at, length: q.length };
    }
    if (turn.key.toLowerCase().indexOf(q.replace("~", "#")) >= 0) {
      return { utterance: userUtterance(index, turn), at: -1, length: 0 };
    }
    return null;
  }

  /*
   * Text shown for a search result. While a turn is open, results that are later
   * turns of the same dialogue carry no text: the transcript never runs ahead.
   */
  function resultSnippet(index, turn, current, query) {
    if (current && current.dialogue === turn.dialogue && turn.turn_id > current.turn_id) {
      return { hidden: true, speaker: null, before: "", match: "", after: "" };
    }
    var found = searchTurn(index, turn, query) || { utterance: userUtterance(index, turn), at: -1, length: 0 };
    var text = found.utterance.text.replace(/\s+/g, " ").trim();
    var at = found.at >= 0 ? text.toLowerCase().indexOf(String(query).trim().toLowerCase()) : -1;
    var width = 96;
    if (at < 0) {
      return { hidden: false, speaker: found.utterance.speaker, match: "", after: "",
        before: text.length > width ? text.slice(0, width - 1) + "…" : text };
    }
    var start = Math.max(0, at - 36);
    var end = Math.min(text.length, at + found.length + 56);
    return {
      hidden: false,
      speaker: found.utterance.speaker,
      before: (start > 0 ? "…" : "") + text.slice(start, at),
      match: text.slice(at, at + found.length),
      after: text.slice(at + found.length, end) + (end < text.length ? "…" : "")
    };
  }

  function cellCode(output, slot) {
    if (!output.ok) return "parse";
    return output.verdicts[slot] || "empty";
  }

  function slotVerdict(turn, output, slot) {
    var code = cellCode(output, slot);
    return {
      code: code,
      value: output.ok && output.state && Object.prototype.hasOwnProperty.call(output.state, slot)
        ? output.state[slot] : null,
      flagged: output.flags.indexOf(slot) >= 0,
      isError: !!ERROR_CODES[code]
    };
  }

  function errorSlots(index, output) {
    return index.data.slots.filter(function (slot) { return !!ERROR_CODES[cellCode(output, slot)]; });
  }

  function matchesError(index, turn, who, slot, err) {
    var output = turn[who];
    var slots = slot ? [slot] : index.data.slots;
    return slots.some(function (name) {
      var code = cellCode(output, name);
      if (!err || err === "any") return !!ERROR_CODES[code];
      if (err === "present") {
        return !!turn.gold[name] && (code === "missing" || code === "wrong" || code === "parse");
      }
      return code === err;
    });
  }

  function inBucket(turn, bucket) {
    return turn.user_turn >= bucket.min && turn.user_turn <= bucket.max;
  }

  function hasFilters(state) {
    return !!(state.q.trim() || state.tag || state.slot || state.err || state.depth || state.rep);
  }

  function filterTurns(index, state) {
    var bucket = state.depth
      ? index.buckets.find(function (b) { return b.id === state.depth; }) : null;
    return index.data.turns.filter(function (turn) {
      if (state.tag && turn.tags.indexOf(state.tag) < 0) return false;
      if ((state.slot || state.err) && !matchesError(index, turn, state.who, state.slot, state.err)) return false;
      if (bucket && !inBucket(turn, bucket)) return false;
      if (state.rep && !turn.repeat) return false;
      if (state.q.trim() && !searchTurn(index, turn, state.q)) return false;
      return true;
    });
  }

  /* A depth marker opens exactly the turns that system did not get fully right there. */
  function depthErrorPatch(who, bucketId) {
    return { view: "evidence", depth: bucketId, who: who, err: "any" };
  }

  function describeFilters(index, state) {
    var parts = [];
    var who = state.who === "rules" ? "rules" : "LLM";
    if (state.tag) parts.push(index.tagById.get(state.tag).label);
    if (state.slot || state.err) {
      var kind = !state.err || state.err === "any" ? "any error"
        : state.err === "present" ? "error where gold has a value" : VERDICTS[state.err].label;
      parts.push(who + " " + kind + (state.slot ? " on " + slotLabel(state.slot).toLowerCase() : ""));
    }
    if (state.depth) {
      var bucket = index.buckets.find(function (b) { return b.id === state.depth; });
      if (bucket) parts.push(bucket.label);
    }
    if (state.rep) parts.push("repeated across seeds");
    if (state.q.trim()) parts.push("text “" + state.q.trim() + "”");
    return parts.length ? parts.join(" · ") : "all turns";
  }

  /* ---------- navigation ---------- */

  /* Next (+1) or previous (-1) match relative to a turn that need not be a match itself. */
  function stepMatch(index, matches, currentKey, direction) {
    if (!matches.length) return null;
    var here = currentKey && index.order.has(currentKey) ? index.order.get(currentKey) : -1;
    if (direction > 0) {
      for (var i = 0; i < matches.length; i++) {
        if (index.order.get(matches[i].key) > here) return matches[i].key;
      }
      return matches[0].key;
    }
    for (var j = matches.length - 1; j >= 0; j--) {
      if (index.order.get(matches[j].key) < here) return matches[j].key;
    }
    return matches[matches.length - 1].key;
  }

  function matchPosition(matches, key) {
    for (var i = 0; i < matches.length; i++) if (matches[i].key === key) return i + 1;
    return 0;
  }

  function siblingTurn(index, key, direction) {
    var turn = index.byKey.get(key);
    if (!turn) return null;
    var list = index.turnsByDialogue.get(turn.dialogue);
    var next = list[list.indexOf(turn) + direction];
    return next ? next.key : null;
  }

  /* ---------- repeated runs ---------- */

  /* Two parse failures count as the same output, as in the published variation numbers. */
  function stateSignature(output) {
    if (!output.ok) return "parse";
    return JSON.stringify(Object.keys(output.state).sort().map(function (k) { return [k, output.state[k]]; }));
  }

  function distinctStates(outputs) {
    return new Set(outputs.map(stateSignature)).size;
  }

  /* Groups the runs of one slot by what they said; runs are 1-based. */
  function slotVariants(turn, outputs, slot) {
    var groups = [];
    var byId = new Map();
    outputs.forEach(function (output, i) {
      var cell = slotVerdict(turn, output, slot);
      var id = cell.code === "parse" ? "parse" : cell.value === null ? "empty" : "v:" + cell.value;
      if (!byId.has(id)) {
        var group = { id: id, value: cell.value, code: cell.code, flagged: cell.flagged, runs: [] };
        byId.set(id, group);
        groups.push(group);
      }
      byId.get(id).runs.push(i + 1);
      if (cell.flagged) byId.get(id).flagged = true;
    });
    return groups;
  }

  function jointCorrectRuns(outputs) {
    return outputs.filter(function (o) { return o.jga; }).length;
  }

  /* ---------- aggregates read from the summary ---------- */

  function approachKey(who) { return who === "rules" ? "baseline_rules" : "llm"; }

  function errorBreakdown(summary, who, slot) {
    var approach = summary.approaches[approachKey(who)];
    var row = approach.per_slot["hotel-" + slot];
    var errors = Math.round((1 - row.accuracy) * approach.n_turns);
    return {
      accuracy: row.accuracy,
      activeAccuracy: row.active_accuracy,
      support: row.support,
      turns: approach.n_turns,
      missing: row.missed,
      wrong: row.wrong_value,
      false_fill: row.false_fill,
      parse: errors - row.missed - row.wrong_value - row.false_fill,
      errors: errors,
      presentErrors: Math.round((1 - row.active_accuracy) * row.support)
    };
  }

  function depthBuckets(summary) {
    return Object.keys(summary.by_depth.llm).map(function (name) {
      var m = /(\d+)(?:\s*-\s*(\d+)|(\+))?\s*$/.exec(name);
      var min = Number(m[1]);
      var max = m[3] ? Infinity : m[2] ? Number(m[2]) : min;
      var id = m[3] ? min + "+" : m[2] ? min + "-" + max : String(min);
      return {
        id: id, min: min, max: max,
        label: (min === max ? "user turn " : "user turns ") + id.replace("-", "–"),
        short: id.replace("-", "–"),
        llm: summary.by_depth.llm[name],
        rules: summary.by_depth.baseline_rules[name]
      };
    }).sort(function (a, b) { return a.min - b.min; });
  }

  /* One full pass plus the further runs on the repeated turns. */
  function callBreakdown(data) {
    var runs = data.conditions.length * data.scope.runs_per_condition;
    return {
      full: data.scope.turns,
      extraRuns: runs - 1,
      repeatTurns: data.scope.repeat_turns,
      total: data.scope.turns + (runs - 1) * data.scope.repeat_turns,
      allRuns: runs
    };
  }

  function sum(list) { return list.reduce(function (a, b) { return a + b; }, 0); }

  /* ---------- formatting ---------- */

  function pct(fraction, digits) {
    return (fraction * 100).toFixed(digits === undefined ? 1 : digits) + "%";
  }

  function ciText(ci) {
    return (ci[0] * 100).toFixed(1) + " to " + (ci[1] * 100).toFixed(1) + "%";
  }

  function points(fraction, signed) {
    var v = fraction * 100;
    var text = Math.abs(v).toFixed(1);
    if (!signed) return text;
    return (v < 0 ? "−" : "+") + text;
  }

  function count(n) {
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function duration(seconds) {
    if (seconds < 0.1) return (seconds * 1000).toFixed(2) + " ms";
    return seconds.toFixed(2) + " s";
  }

  function slotLabel(slot) {
    var short = String(slot).replace(/^hotel-/, "");
    return SLOT_LABELS[short] || short;
  }

  function shortHash(hash) { return String(hash).slice(0, 12); }

  return {
    DATA_GLOBAL: DATA_GLOBAL,
    VIEWS: VIEWS,
    ERRS: ERRS,
    VERDICTS: VERDICTS,
    findData: findData,
    defaultState: defaultState,
    parseHash: parseHash,
    serializeState: serializeState,
    normalizeState: normalizeState,
    link: link,
    encodeKey: encodeKey,
    decodeKey: decodeKey,
    buildIndex: buildIndex,
    visibleUtterances: visibleUtterances,
    newUtterances: newUtterances,
    userUtterance: userUtterance,
    searchTurn: searchTurn,
    resultSnippet: resultSnippet,
    cellCode: cellCode,
    slotVerdict: slotVerdict,
    errorSlots: errorSlots,
    matchesError: matchesError,
    inBucket: inBucket,
    hasFilters: hasFilters,
    filterTurns: filterTurns,
    depthErrorPatch: depthErrorPatch,
    describeFilters: describeFilters,
    stepMatch: stepMatch,
    matchPosition: matchPosition,
    siblingTurn: siblingTurn,
    stateSignature: stateSignature,
    distinctStates: distinctStates,
    slotVariants: slotVariants,
    jointCorrectRuns: jointCorrectRuns,
    approachKey: approachKey,
    errorBreakdown: errorBreakdown,
    depthBuckets: depthBuckets,
    callBreakdown: callBreakdown,
    sum: sum,
    pct: pct,
    ciText: ciText,
    points: points,
    count: count,
    duration: duration,
    slotLabel: slotLabel,
    shortHash: shortHash
  };
});
