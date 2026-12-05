"use strict";
// The explorer's filtering and helpers against the real exported data.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const C = require("../../explorer/dist/core.js");

const dist = path.join(__dirname, "..", "..", "explorer", "dist");
const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(dist, "data.js"), "utf8"), sandbox);
// Round trip so that arrays belong to this realm and compare strictly.
const data = JSON.parse(JSON.stringify(C.findData(sandbox.window)));
const index = C.buildIndex(data);
const summary = data.summary;
const filtered = (patch) => C.filterTurns(index, Object.assign(C.defaultState(), patch));

test("data.js has the expected shape", () => {
  assert.equal(data.schema_version, 1);
  assert.equal(data.turns.length, data.scope.turns);
  assert.equal(data.dialogues.length, data.scope.dialogues);
  assert.equal(data.turns.filter((t) => t.repeat).length, data.scope.repeat_turns);
});

test("the call breakdown shown on the first screen adds up", () => {
  const calls = C.callBreakdown(data);
  assert.equal(calls.total, data.scope.llm_calls);
  assert.equal(calls.total, summary.llm_predictions);
});

test("filtering by each tag returns exactly its count", () => {
  for (const tag of data.tags) assert.equal(filtered({ tag: tag.id }).length, tag.count, tag.id);
});

test("headline counts match the turns behind them", () => {
  for (const who of ["rules", "llm"]) {
    assert.equal(data.turns.filter((t) => t[who].jga).length, summary.approaches[C.approachKey(who)].jga_correct, who);
  }
});

test("slot filters reproduce every per-slot error count a chart links to", () => {
  for (const who of ["rules", "llm"]) {
    const approach = summary.approaches[C.approachKey(who)];
    for (const slot of data.slots) {
      const expected = C.errorBreakdown(summary, who, slot);
      const label = `${who} ${slot}`;
      for (const err of ["missing", "wrong", "false_fill"]) {
        assert.equal(filtered({ who, slot, err }).length, expected[err], `${label} ${err}`);
      }
      assert.equal(filtered({ who, slot }).length, expected.errors, `${label} any`);
      assert.equal(filtered({ who, slot, err: "present" }).length, expected.presentErrors, `${label} present`);
      assert.equal(expected.parse, approach.parse_failures, `${label} parse`);
      const fills = summary.fills[C.approachKey(who)].per_slot["hotel-" + slot];
      assert.equal(filtered({ who, slot, err: "false_fill" }).length, fills.fills, `${label} fills`);
    }
  }
});

test("depth filters match the depth chart", () => {
  for (const bucket of index.buckets) {
    const turns = filtered({ depth: bucket.id });
    for (const who of ["llm", "rules"]) {
      assert.equal(turns.length, bucket[who].n, bucket.id);
      assert.ok(Math.abs(turns.filter((t) => t[who].jga).length / turns.length - bucket[who].jga) < 5e-7, bucket.id);
    }
  }
  assert.equal(index.buckets.reduce((n, b) => n + b.llm.n, 0), data.scope.turns);
});

test("every depth marker opens exactly that depth's turns that were not fully right", () => {
  for (const bucket of index.buckets) {
    for (const who of ["llm", "rules"]) {
      const patch = C.depthErrorPatch(who, bucket.id);
      const restored = C.normalizeState(C.parseHash(C.link(patch)), index);
      const turns = C.filterTurns(index, restored);
      const expected = bucket[who].n - Math.round(bucket[who].jga * bucket[who].n);
      assert.ok(expected > 0, `${who} ${bucket.id}`);
      assert.equal(turns.length, expected, `${who} ${bucket.id}`);
      assert.ok(turns.every((t) => !t[who].jga && C.inBucket(t, bucket)), `${who} ${bucket.id}`);
    }
  }
  // The documented first-turn case: 71 turns, 39 fully right for the model.
  assert.equal(filtered(C.depthErrorPatch("llm", "1")).length, 32);
});

test("the five-seed view agrees with the published variation counts", () => {
  for (const condition of data.conditions) {
    const varying = data.turns.filter((t) => t.repeat && C.distinctStates(t.repeat[condition.id]) > 1);
    assert.equal(varying.length, summary.repeat[condition.key].turns_with_any_change, condition.id);
    assert.deepEqual(varying.map((t) => t.key),
      filtered({ tag: "unstable_" + condition.id.toLowerCase() }).map((t) => t.key));
  }
});

test("featured cases and highlighted slots resolve", () => {
  assert.ok(data.featured.length > 0);
  for (const item of data.featured) {
    const turn = index.byKey.get(item.key);
    assert.ok(turn, item.key);
    if (item.view === "seeds") assert.ok(turn.repeat, item.key);
    if (item.slot) assert.ok(data.slots.includes(item.slot), item.key);
  }
});

test("no turn can show an utterance later than itself", () => {
  for (const turn of data.turns) {
    const said = C.visibleUtterances(index, turn);
    assert.equal(said.length, turn.upto, turn.key);
    assert.equal(said[said.length - 1].speaker, "USER", turn.key);
    for (const other of index.turnsByDialogue.get(turn.dialogue)) {
      if (other.turn_id <= turn.turn_id) continue;
      const snippet = C.resultSnippet(index, other, turn, "");
      assert.equal(snippet.hidden, true, `${turn.key} -> ${other.key}`);
      assert.equal(snippet.before + snippet.match + snippet.after, "");
    }
  }
});

test("every case has a link that restores it", () => {
  for (const turn of data.turns) {
    const hash = C.link({ view: "evidence", case: turn.key });
    assert.equal(C.normalizeState(C.parseHash(hash), index).case, turn.key);
    assert.ok(filtered({ q: turn.key }).some((t) => t.key === turn.key));
  }
});

test("every verdict code in the data has a glyph and a word", () => {
  for (const turn of data.turns) {
    const outputs = [turn.rules, turn.llm, ...(turn.repeat ? Object.values(turn.repeat).flat() : [])];
    for (const o of outputs) {
      for (const slot of data.slots) assert.ok(C.VERDICTS[C.cellCode(o, slot)], `${turn.key} ${slot}`);
    }
  }
});
