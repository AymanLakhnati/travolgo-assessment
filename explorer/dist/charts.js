/*
 * Chart primitives, built from HTML and SVG. Colour carries one meaning:
 * ink is the rules baseline, the signal colour is the language model.
 */
(function () {
  "use strict";
  var UI = window.ExplorerUI;
  var C = window.ExplorerCore;
  var h = UI.h, s = UI.s, fill = UI.fill;

  /* ---------- tooltip: enhances, never the only way to a value ---------- */

  var tip = null;
  function tipNode() {
    if (!tip) {
      tip = h("div", { class: "tip", role: "presentation", hidden: true });
      document.body.appendChild(tip);
    }
    return tip;
  }

  function showTip(title, rows, x, y) {
    var node = tipNode();
    fill(node, h("div", { class: "tip-title", text: title }), rows.map(function (row) {
      return h("div", { class: "tip-row" },
        row.series ? h("span", { class: "key key-" + row.series }) : null,
        h("strong", { text: row.value }), h("span", { text: row.label }));
    }));
    node.hidden = false;
    var box = node.getBoundingClientRect();
    var left = Math.min(Math.max(8, x - box.width / 2), document.documentElement.clientWidth - box.width - 8);
    var top = y - box.height - 12;
    if (top < 8) top = y + 18;
    node.style.left = left + "px";
    node.style.top = top + "px";
  }

  function hideTip() { if (tip) tip.hidden = true; }

  function attachTip(node, title, rows) {
    node.addEventListener("pointermove", function (e) { showTip(title, rows, e.clientX, e.clientY); });
    node.addEventListener("pointerleave", hideTip);
    node.addEventListener("focus", function () {
      var b = node.getBoundingClientRect();
      showTip(title, rows, b.left + b.width / 2, b.top);
    });
    node.addEventListener("blur", hideTip);
    node.addEventListener("click", hideTip);
    return node;
  }

  /* ---------- shared furniture ---------- */

  function legend(rulesLabel, llmLabel) {
    return h("ul", { class: "legend" },
      h("li", null, h("span", { class: "swatch swatch-rules", "aria-hidden": "true" }), rulesLabel || "Rules baseline"),
      h("li", null, h("span", { class: "swatch swatch-llm", "aria-hidden": "true" }), llmLabel || "Small language model"));
  }

  /* Every chart has a table twin. rows: arrays of strings or nodes; first cell heads the row. */
  function tableTwin(caption, headers, rows, open) {
    return h("details", { class: "twin", open: !!open },
      h("summary", null, "Table view"),
      h("div", { class: "twin-scroll", tabindex: "0", role: "region", "aria-label": caption },
        dataTable(caption, headers, rows)));
  }

  function dataTable(caption, headers, rows) {
    return h("table", { class: "data" },
      h("caption", { class: "sr" }, caption),
      h("thead", null, h("tr", null, headers.map(function (t) { return h("th", { scope: "col", text: t }); }))),
      h("tbody", null, rows.map(function (cells) {
        return h("tr", null, cells.map(function (cell, i) {
          return h(i === 0 ? "th" : "td", i === 0 ? { scope: "row" } : null, cell);
        }));
      })));
  }

  /* One horizontal bar with its value beside the tip. */
  function barLine(spec) {
    var inner = [
      h("span", { class: "bar-who", text: spec.who }),
      h("span", { class: "bar-track", "aria-hidden": "true" },
        h("span", { class: "bar bar-" + spec.series, vars: { w: Math.max(0, Math.min(1, spec.share)) * 100 + "%" } })),
      h("span", { class: "bar-value", text: spec.text })
    ];
    var node = spec.href
      ? h("a", { class: "bar-line", href: spec.href, "aria-label": spec.aria }, inner)
      : h("div", { class: "bar-line", role: "img", "aria-label": spec.aria, tabindex: "0" }, inner);
    if (spec.tip) attachTip(node, spec.tip.title, spec.tip.rows);
    return node;
  }

  /* Rows of paired bars: [{label, note, href, current, bars: [barSpec, barSpec]}] */
  function pairRows(rows, extraClass) {
    return h("div", { class: "pairs " + (extraClass || "") }, rows.map(function (row) {
      return h("div", { class: "pair" + (row.current ? " is-current" : ""), "data-row": row.id },
        h("div", { class: "pair-label" },
          row.href ? h("a", { href: row.href, class: "pair-name" }, row.label) : h("span", { class: "pair-name" }, row.label),
          row.note ? h("span", { class: "pair-note", text: row.note }) : null),
        h("div", { class: "pair-bars" }, row.bars.map(barLine)));
    }));
  }

  /* Point estimate with its interval, both approaches on one axis. */
  function intervalStrip(items, max, ticks) {
    function at(v) { return (v / max) * 100 + "%"; }
    return h("div", { class: "interval", role: "img",
      "aria-label": items.map(function (i) {
        return i.label + " " + C.pct(i.value) + ", 95% interval " + C.ciText(i.ci);
      }).join("; ") },
    items.map(function (item) {
      var row = h("div", { class: "interval-row" },
        h("span", { class: "interval-name", text: item.short }),
        h("span", { class: "interval-plot" },
          h("span", { class: "interval-band band-" + item.series, vars: { x: at(item.ci[0]), w: at(item.ci[1] - item.ci[0]) } }),
          h("span", { class: "interval-dot dot-" + item.series, vars: { x: at(item.value) } })));
      attachTip(row, item.label, [
        { series: item.series, value: C.pct(item.value), label: "joint goal accuracy" },
        { value: C.ciText(item.ci), label: "95% interval" }]);
      return row;
    }),
    h("div", { class: "interval-row interval-axis", "aria-hidden": "true" },
      h("span", { class: "interval-name" }),
      h("span", { class: "interval-plot" }, ticks.map(function (t) {
        return h("span", { class: "tick", vars: { x: at(t) }, text: C.pct(t, 0) });
      }))));
  }

  /* ---------- accuracy by turn depth: two lines over ordered buckets ---------- */

  function depthChart(index, options) {
    var buckets = index.buckets;
    var host = h("div", { class: "linechart" });
    var height = (options && options.height) || 300;

    function draw(width) {
      var m = { top: 22, right: 62, bottom: 46, left: 40 };
      var iw = width - m.left - m.right, ih = height - m.top - m.bottom;
      var top = Math.ceil(Math.max.apply(null, buckets.map(function (b) {
        return Math.max(b.llm.jga, b.rules.jga);
      })) * 5) / 5;
      function x(i) { return m.left + 14 + (iw - 28) * (i / (buckets.length - 1)); }
      function y(v) { return m.top + ih * (1 - v / top); }

      var svg = s("svg", { width: width, height: height, viewBox: "0 0 " + width + " " + height,
        role: "group", "aria-label": "Joint goal accuracy by user turn depth, rules baseline and language model" });
      for (var t = 0; t <= top + 1e-9; t += 0.2) {
        svg.appendChild(s("line", { class: t === 0 ? "axis" : "grid", x1: m.left, x2: m.left + iw, y1: y(t), y2: y(t) }));
        svg.appendChild(s("text", { class: "tick-text", x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: C.pct(t, 0) }));
      }
      var cross = s("line", { class: "cross", y1: m.top, y2: m.top + ih, x1: -10, x2: -10 });
      svg.appendChild(cross);

      ["rules", "llm"].forEach(function (who) {
        svg.appendChild(s("polyline", { class: "line line-" + who,
          points: buckets.map(function (b, i) { return x(i) + "," + y(b[who].jga); }).join(" ") }));
      });

      buckets.forEach(function (b, i) {
        var tick = s("a", { href: C.link({ view: "evidence", depth: b.id }), class: "x-link",
          "aria-label": "Open cases at " + b.label });
        tick.appendChild(s("text", { class: "tick-text x-text", x: x(i), y: height - 24, "text-anchor": "middle",
          text: (width < 430 ? "" : "turn ") + b.short }));
        tick.appendChild(s("text", { class: "tick-sub", x: x(i), y: height - 8, "text-anchor": "middle",
          text: "n=" + b.llm.n }));
        svg.appendChild(tick);
        ["rules", "llm"].forEach(function (who) {
          var v = b[who].jga;
          var name = who === "llm" ? "Language model" : "Rules baseline";
          var patch = C.depthErrorPatch(who, b.id);
          var missed = C.filterTurns(index, Object.assign(C.defaultState(), patch)).length;
          var a = s("a", { href: C.link(patch), class: "point", "data-who": who, "data-depth": b.id,
            "aria-label": name + ", " + b.label + ": " + C.pct(v) + " exactly right. Open the " + missed +
              " turns it did not get exactly right" });
          a.appendChild(s("circle", { class: "hit", cx: x(i), cy: y(v), r: 14 }));
          a.appendChild(s("circle", { class: "dot dot-" + who, cx: x(i), cy: y(v), r: 5 }));
          attachTip(a, b.label, [{ series: who, value: C.pct(v), label: name },
            { value: String(missed), label: "turns not exactly right, open them" }]);
          svg.appendChild(a);
          if (i === 0 || i === buckets.length - 1) {
            var last = i !== 0;
            svg.appendChild(s("text", { class: "value-text value-" + who,
              x: x(i) + (last ? 12 : 8), y: y(v) + (last ? 4 : -10),
              "text-anchor": "start", text: C.pct(v) }));
          }
        });
      });

      svg.addEventListener("pointermove", function (e) {
        var box = svg.getBoundingClientRect();
        var px = e.clientX - box.left;
        var best = 0;
        buckets.forEach(function (_, i) { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i; });
        cross.setAttribute("x1", x(best));
        cross.setAttribute("x2", x(best));
        var b = buckets[best];
        showTip(b.label + " (" + b.llm.n + " turns)", [
          { series: "rules", value: C.pct(b.rules.jga), label: "Rules baseline" },
          { series: "llm", value: C.pct(b.llm.jga), label: "Language model" }], e.clientX, e.clientY);
      });
      svg.addEventListener("pointerleave", function () {
        cross.setAttribute("x1", -10);
        cross.setAttribute("x2", -10);
        hideTip();
      });
      fill(host, svg);
    }

    var drawn = 0;
    new ResizeObserver(function (entries) {
      var width = Math.floor(entries[0].contentRect.width);
      if (width > 0 && width !== drawn) { drawn = width; draw(width); }
    }).observe(host);
    host.style.minHeight = height + "px";
    return host;
  }

  function depthTable(index) {
    return tableTwin("Joint goal accuracy by user turn depth",
      ["User turn", "Turns", "Rules baseline", "Language model"],
      index.buckets.map(function (b) {
        return [h("a", { href: C.link({ view: "evidence", depth: b.id }) }, b.short),
          String(b.llm.n), C.pct(b.rules.jga), C.pct(b.llm.jga)];
      }));
  }

  /* ---------- one dot per run, five lanes per condition ---------- */

  function runStrip(data, options) {
    var max = 0.6, ticks = [0, 0.2, 0.4, 0.6];
    var summary = data.summary;
    var reference = summary.repeat.A_sampled.baseline_jga_on_sample;
    function at(v) { return (v / max) * 100 + "%"; }
    return h("div", { class: "strip" },
      data.conditions.map(function (c) {
        var r = summary.repeat[c.key];
        var row = h("div", { class: "strip-row", tabindex: "0", role: "img",
          "aria-label": c.label + ": joint goal accuracy per run " +
            r.per_run_jga.map(function (v) { return C.pct(v); }).join(", ") + "; mean " + C.pct(r.jga_mean) },
        h("span", { class: "strip-name" }, h("b", { text: c.id }), " " + c.label),
        h("span", { class: "strip-plot" },
          ticks.map(function (t) { return h("span", { class: "strip-grid", vars: { x: at(t) } }); }),
          h("span", { class: "strip-ref", vars: { x: at(reference) } }),
          r.per_run_jga.map(function (v, i) {
            return h("span", { class: "strip-dot", vars: { x: at(v), lane: String(i) } });
          }),
          h("span", { class: "strip-mean", vars: { x: at(r.jga_mean) } })),
        h("span", { class: "strip-value", text: C.pct(r.jga_mean) }));
        attachTip(row, c.label + ", " + c.detail, r.per_run_jga.map(function (v, i) {
          return { series: "llm", value: C.pct(v), label: "seed " + data.scope.seeds[i] };
        }).concat([{ value: C.pct(r.jga_mean), label: "mean of runs" }]));
        return row;
      }),
      h("div", { class: "strip-row strip-axis", "aria-hidden": "true" },
        h("span", { class: "strip-name" }),
        h("span", { class: "strip-plot" },
          ticks.map(function (t) { return h("span", { class: "tick", vars: { x: at(t) }, text: C.pct(t, 0) }); }),
          h("span", { class: "tick tick-ref", vars: { x: at(reference) }, text: "rules " + C.pct(reference) })),
        h("span", { class: "strip-value" })),
      options && options.noKey ? null : h("p", { class: "chart-key" },
        h("span", { class: "key-dot" }), " one run (seed) ",
        h("span", { class: "key-mean" }), " mean of runs ",
        h("span", { class: "key-ref" }), " rules baseline on the same turns"));
  }

  UI.legend = legend;
  UI.tableTwin = tableTwin;
  UI.dataTable = dataTable;
  UI.barLine = barLine;
  UI.pairRows = pairRows;
  UI.intervalStrip = intervalStrip;
  UI.depthChart = depthChart;
  UI.depthTable = depthTable;
  UI.runStrip = runStrip;
  UI.attachTip = attachTip;
  UI.hideTip = hideTip;
})();
