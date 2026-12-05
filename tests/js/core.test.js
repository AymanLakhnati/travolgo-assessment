"use strict";
// Pure logic of the explorer, on a tiny hand-written fixture.
const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../../explorer/dist/core.js");

function output(state, verdicts, jga = false) {
  return { ok: state !== null, state, verdicts: verdicts || {}, jga, flags: [], raw: null,
    failure: state === null ? "unknown key" : null };
}

function turn(dialogue, turnId, userTurn, upto, extra) {
  return Object.assign({
    key: `${dialogue}#${turnId}`, dialogue, turn_id: turnId, user_turn: userTurn, upto,
    gold: { area: ["east"] }, kinds: {}, repeat: null, audit: [], tags: [],
    rules: output({ area: "east" }, { area: "correct" }, true),
    llm: output({}, { area: "missing" }),
  }, extra);
}

const data = {
  schema_version: 1,
  slots: ["area", "stars"],
  conditions: [{ id: "A" }, { id: "B" }, { id: "C" }],
  scope: { turns: 10, repeat_turns: 4, runs_per_condition: 5 },
  tags: [{ id: "t1", label: "Tag one", count: 1 }],
  summary: {
    by_depth: {
      llm: { "user turn 1": { n: 2, jga: 0.5 }, "user turns 2-3": { n: 1, jga: 0 }, "user turns 6+": { n: 0, jga: 0 } },
      baseline_rules: { "user turn 1": { n: 2, jga: 1 }, "user turns 2-3": { n: 1, jga: 1 }, "user turns 6+": { n: 0, jga: 0 } },
    },
  },
  dialogues: [
    { id: "X1.json", utterances: [
      { speaker: "USER", text: "first request in the east" },
      { speaker: "SYSTEM", text: "there are two" },
      { speaker: "USER", text: "later secret words" },
    ] },
    { id: "X2.json", utterances: [{ speaker: "USER", text: "another East one" }] },
  ],
  turns: [
    turn("X1.json", 0, 1, 1, { tags: ["t1"] }),
    turn("X1.json", 2, 2, 3, { llm: output(null) }),
    turn("X2.json", 0, 1, 1, { llm: output({ area: "east" }, { area: "correct" }, true) }),
  ],
};
const index = C.buildIndex(data);
const state = (patch) => Object.assign(C.defaultState(), patch);

test("URL state survives a round trip", () => {
  const full = state({ view: "evidence", case: "X1.json#2", panel: "seeds", cond: "B", hl: "area",
    tag: "t1", slot: "area", err: "false_fill", who: "rules", depth: "2-3", rep: true, q: "a & b = #c +d" });
  const hash = C.serializeState(full);
  assert.ok(hash.startsWith("#view=evidence&case=X1.json~2"));
  assert.deepEqual(C.parseHash(hash), full);
  assert.deepEqual(C.parseHash(C.serializeState(state({ view: "compare", present: true, slot: "stars" }))),
    state({ view: "compare", present: true, slot: "stars" }));
  assert.deepEqual(C.parseHash(""), C.defaultState());
  assert.equal(C.serializeState(C.defaultState()), "#view=finding");
});

test("a hand-edited URL cannot select things that do not exist", () => {
  const parsed = C.parseHash("#view=nowhere&case=%E0%A4%A&tag=zzz&slot=zzz&err=zzz&depth=99&junk");
  assert.equal(parsed.view, "finding");
  const clean = C.normalizeState(state({ view: "evidence", case: "no#1", tag: "zzz", slot: "zzz",
    depth: "99", cond: "Z", who: "rules" }), index);
  assert.deepEqual(clean, state({ view: "evidence" }));
  assert.equal(C.normalizeState(state({ case: "X1.json#0", panel: "seeds" }), index).panel, "turn");
});

test("the transcript and result snippets stop at the open turn", () => {
  const [first, later, other] = data.turns;
  assert.deepEqual(C.visibleUtterances(index, first).map((u) => u.text), ["first request in the east"]);
  assert.equal(C.newUtterances(index, later).length, 2);
  const hidden = C.resultSnippet(index, later, first, "secret");
  assert.equal(hidden.hidden, true);
  assert.equal(hidden.before + hidden.match + hidden.after, "");
  const shown = C.resultSnippet(index, later, later, "secret");
  assert.equal(shown.match, "secret");
  assert.equal(C.resultSnippet(index, other, first, "").hidden, false);
});

test("search covers the new utterances of a turn and ids", () => {
  const find = (q) => C.filterTurns(index, state({ q })).map((t) => t.key);
  assert.deepEqual(find("EAST"), ["X1.json#0", "X2.json#0"]);
  assert.deepEqual(find("there are"), ["X1.json#2"]);
  assert.deepEqual(find("x2"), ["X2.json#0"]);
  assert.deepEqual(find("X1.json~2"), ["X1.json#2"]);
  assert.deepEqual(find("nothing like this"), []);
});

test("slot, verdict, approach and depth filters", () => {
  const keys = (patch) => C.filterTurns(index, state(patch)).map((t) => t.key);
  assert.deepEqual(keys({ slot: "area" }), ["X1.json#0", "X1.json#2"]);
  assert.deepEqual(keys({ slot: "area", err: "missing" }), ["X1.json#0"]);
  assert.deepEqual(keys({ slot: "area", err: "present" }), ["X1.json#0", "X1.json#2"]);
  assert.deepEqual(keys({ slot: "stars", err: "present" }), []);
  assert.deepEqual(keys({ slot: "area", who: "rules" }), []);
  assert.deepEqual(keys({ depth: "2-3" }), ["X1.json#2"]);
  assert.deepEqual(keys({ tag: "t1" }), ["X1.json#0"]);
  assert.deepEqual(keys({ rep: true }), []);
});

test("next and previous match work from any turn and wrap", () => {
  const matches = [data.turns[0], data.turns[2]];
  assert.equal(C.stepMatch(index, matches, "X1.json#0", 1), "X2.json#0");
  assert.equal(C.stepMatch(index, matches, "X1.json#2", 1), "X2.json#0");
  assert.equal(C.stepMatch(index, matches, "X1.json#2", -1), "X1.json#0");
  assert.equal(C.stepMatch(index, matches, "X2.json#0", 1), "X1.json#0");
  assert.equal(C.stepMatch(index, matches, "X1.json#0", -1), "X2.json#0");
  assert.equal(C.stepMatch(index, [], "X1.json#0", 1), null);
  assert.equal(C.matchPosition(matches, "X2.json#0"), 2);
  assert.equal(C.matchPosition(matches, "X1.json#2"), 0);
  assert.equal(C.siblingTurn(index, "X1.json#0", 1), "X1.json#2");
  assert.equal(C.siblingTurn(index, "X1.json#2", 1), null);
});

test("repeated runs are grouped; two parse failures are the same output", () => {
  const runs = [output({ area: "east" }, { area: "correct" }), output(null), output(null),
    output({}, { area: "missing" }), output({ area: "east" }, { area: "correct" })];
  assert.equal(C.distinctStates(runs), 3);
  assert.equal(C.distinctStates([output({ a: "1", b: "2" }), output({ b: "2", a: "1" })]), 1);
  const groups = C.slotVariants(data.turns[0], runs, "area");
  assert.deepEqual(groups.map((g) => [g.code, g.value, g.runs]),
    [["correct", "east", [1, 5]], ["parse", null, [2, 3]], ["missing", null, [4]]]);
});

test("depth buckets are read from the summary labels", () => {
  assert.deepEqual(index.buckets.map((b) => [b.id, b.min, b.max]),
    [["1", 1, 1], ["2-3", 2, 3], ["6+", 6, Infinity]]);
});

test("formatting and the call count", () => {
  assert.equal(C.pct(0.165414), "16.5%");
  assert.equal(C.pct(0.22), "22.0%");
  assert.equal(C.ciText([0.408627, 0.577119]), "40.9 to 57.7%");
  assert.equal(C.points(-0.059, true), "−5.9");
  assert.equal(C.points(0.015, true), "+1.5");
  assert.equal(C.count(1234567), "1,234,567");
  assert.equal(C.duration(0.001329), "1.33 ms");
  assert.equal(C.duration(0.7744), "0.77 s");
  assert.equal(C.callBreakdown(data).total, 10 + 14 * 4);
});
