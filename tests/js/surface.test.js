"use strict";
// Static guarantees about what the published folder contains and does.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const dist = path.join(__dirname, "..", "..", "explorer", "dist");
const names = fs.readdirSync(dist);
const read = (name) => fs.readFileSync(path.join(dist, name), "utf8");
const code = names.filter((n) => n.endsWith(".js") && n !== "data.js");
const html = read("index.html");

test("no markup strings are ever parsed and no code is evaluated", () => {
  const banned = /innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|DOMParser|srcdoc|\beval\s*\(|new Function/;
  for (const name of code) assert.doesNotMatch(read(name), banned, name);
});

test("nothing in the page can reach the network", () => {
  const calls = /\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|\bimport\s*\(|importScripts|serviceWorker/;
  for (const name of code) {
    assert.doesNotMatch(read(name), calls, name);
    const urls = read(name).match(/https?:\/\/[^\s"')]+/g) || [];
    assert.deepEqual(urls.filter((u) => u !== "http://www.w3.org/2000/svg"), [], name);
  }
  assert.doesNotMatch(read("styles.css"), /url\s*\(|@import|https?:/);
  assert.doesNotMatch(html, /https?:\/\//);
});

test("index.html loads only local files that exist, under a content policy", () => {
  assert.match(html, /http-equiv="Content-Security-Policy"/);
  assert.match(html, /default-src 'none'/);
  const refs = [...html.matchAll(/(?:src|href)="([^"#][^"]*)"/g)].map((m) => m[1]);
  assert.ok(refs.includes("data.js"));
  for (const ref of refs) {
    assert.doesNotMatch(ref, /^(\/|[a-z]+:)/i, ref);
    assert.ok(names.includes(ref), ref);
  }
  assert.doesNotMatch(html, /\son[a-z]+=|\sstyle=|<style/i);
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) {
    assert.match(m[1], /src=/);
    assert.doesNotMatch(m[1], /type="module"/);
    assert.equal(m[2].trim(), "");
  }
});

test("static fallback text carries no numbers", () => {
  const text = html.replace(/<head>[\s\S]*<\/head>/, "").replace(/<[^>]+>/g, " ").replace(/&#?\w+;/g, " ")
    .replace(/Apache-2\.0/g, "");
  assert.doesNotMatch(text, /\d/);
});

test("result figures are read from the data, never typed into the page", () => {
  const sandbox = { window: {} };
  vm.runInNewContext(read("data.js"), sandbox);
  const data = sandbox.window.EXPLORER_DATA;
  const s = data.summary;
  const fraction = [s.approaches.baseline_rules.jga, s.approaches.llm.jga,
    ...data.conditions.flatMap((c) => [s.repeat[c.key].any_change_fraction, s.repeat[c.key].jga_mean])];
  const typed = fraction.map((v) => new RegExp(`(?<![\\d.])${(v * 100).toFixed(1).replace(".", "\\.")}\\s?%`));
  const counts = [data.scope.turns, data.scope.llm_calls].map((n) => new RegExp(`\\b${n.toLocaleString("en-US")}\\b|\\b${n}\\b`));
  for (const name of [...code, "index.html"]) {
    for (const pattern of [...typed, ...counts]) assert.doesNotMatch(read(name), pattern, `${name} ${pattern}`);
  }
});

test("the published folder names no private party, address or local path", () => {
  // The hiring company name is assembled so that this file does not carry it either.
  const company = new RegExp(["travol", "go"].join(""), "i");
  const localPath = /[A-Za-z]:\\\\?Users|\/Users\/|\/home\/[a-z]|OneDrive|AppData/;
  const email = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}/;
  for (const name of names) {
    const body = read(name);
    assert.doesNotMatch(body, company, name);
    assert.doesNotMatch(body, localPath, name);
    assert.doesNotMatch(body, email, name);
    assert.doesNotMatch(body, /report\.pdf/i, name);
  }
});
