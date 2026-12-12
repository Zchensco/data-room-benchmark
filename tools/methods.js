/* Data Room Benchmark: the dimension scores and the index of spec.methods, written a second time in JavaScript.
   Same rules as tools/methods.py. Used by the weights page in the browser; tested against the Python output by tools/test_methods.js.

   data = { ids: [scenario id], sections: [{id, scenarios: [id]}], names: [indexed product],
            totals: {product: [total in USD or null, in the order of ids]},
            items: [profile item key], groups: {group: [item key]}, yes: {product: [1 or 0, in the order of items]} } */
(function (root) {
  "use strict";
  var STEP = 20;

  function r6(x) { return Math.round(x * 1e6) / 1e6; }
  function mean(xs) { var s = 0; for (var i = 0; i < xs.length; i++) s += xs[i]; return s / xs.length; }

  // product -> {scenario index: points}, covered scenarios only
  function costPoints(data, rule) {
    var out = {}, names = data.names, k, v;
    for (k = 0; k < names.length; k++) out[names[k]] = {};
    for (var i = 0; i < data.ids.length; i++) {
      var got = [];
      for (k = 0; k < names.length; k++) { v = data.totals[names[k]][i]; if (v !== null && v !== undefined) got.push([names[k], v]); }
      if (!got.length) continue;
      if (rule === "ratio") {
        var low = Infinity, above = Infinity;
        got.forEach(function (g) { if (g[1] < low) low = g[1]; if (g[1] > 0 && g[1] < above) above = g[1]; });
        var ref = low > 0 ? low : (above === Infinity ? 0 : above);
        got.forEach(function (g) { out[g[0]][i] = g[1] === 0 ? 100 : 100 * ref / g[1]; });
      } else if (rule === "position") {
        var n = got.length;
        got.forEach(function (g) {
          var pos = 1; got.forEach(function (h) { if (h[1] < g[1]) pos++; });
          out[g[0]][i] = n === 1 ? 100 : 100 * (n - pos) / (n - 1);
        });
      } else throw new Error("unknown rule " + rule);
    }
    return out;
  }

  function sectionIndexes(data) {
    var at = {}; data.ids.forEach(function (id, i) { at[id] = i; });
    return data.sections.map(function (sec) { return sec.scenarios.map(function (id) { return at[id]; }); });
  }

  function coverageScore(row, data, weighting) {
    var covered = function (i) { return row[i] !== null && row[i] !== undefined; };
    if (weighting === "scenario") return 100 * row.filter(function (x) { return x !== null && x !== undefined; }).length / data.ids.length;
    return 100 * mean(sectionIndexes(data).map(function (ix) { return ix.filter(covered).length / ix.length; }));
  }

  function costScore(pts, data, weighting) {
    var keys = Object.keys(pts);
    if (!keys.length) return null;
    if (weighting === "scenario") return mean(keys.map(function (i) { return pts[i]; }));
    var per = [];
    sectionIndexes(data).forEach(function (ix) {
      var got = ix.filter(function (i) { return pts[i] !== undefined; }).map(function (i) { return pts[i]; });
      if (got.length) per.push(mean(got));
    });
    return mean(per);
  }

  // selected: optional list of item keys to count; the default is every item
  function capabilityScore(yesRow, data, weighting, selected) {
    var on = {}; (selected || data.items).forEach(function (k) { on[k] = true; });
    var has = {}; data.items.forEach(function (k, i) { if (yesRow[i]) has[k] = true; });
    var items = data.items.filter(function (k) { return on[k]; });
    if (!items.length) return 0;
    if (weighting === "item") return 100 * items.filter(function (k) { return has[k]; }).length / items.length;
    var shares = [];
    Object.keys(data.groups).forEach(function (g) {
      var inG = data.groups[g].filter(function (k) { return on[k]; });
      if (inG.length) shares.push(inG.filter(function (k) { return has[k]; }).length / inG.length);
    });
    return 100 * mean(shares);
  }

  // scores and w in the order coverage, cost, capability
  function index(scores, w, kind) {
    var sum = w[0] + w[1] + w[2], i, s = 0;
    if (kind === "arithmetic") { for (i = 0; i < 3; i++) s += w[i] * scores[i]; return s / sum; }
    for (i = 0; i < 3; i++) if (w[i] > 0 && scores[i] <= 0) return 0;
    for (i = 0; i < 3; i++) if (w[i] > 0) s += w[i] * Math.log(scores[i]);
    return Math.exp(s / sum);
  }

  // name -> position; scores compared after rounding to six places; equal scores share the better position
  function positions(scores) {
    var names = Object.keys(scores), r = {}, out = {};
    names.forEach(function (v) { r[v] = r6(scores[v]); });
    names.forEach(function (v) { var p = 1; names.forEach(function (q) { if (r[q] > r[v]) p++; }); out[v] = p; });
    return out;
  }

  // every form of every dimension, for every indexed product
  function dims(data, selected) {
    var pts = { ratio: costPoints(data, "ratio"), position: costPoints(data, "position") }, out = {};
    data.names.forEach(function (v) {
      var row = data.totals[v];
      out[v] = {
        coverage: { scenario: coverageScore(row, data, "scenario"), section: coverageScore(row, data, "section") },
        cost: { ratio_scenario: costScore(pts.ratio[v], data, "scenario"), ratio_section: costScore(pts.ratio[v], data, "section"),
                position_scenario: costScore(pts.position[v], data, "scenario"), position_section: costScore(pts.position[v], data, "section") },
        capability: { item: capabilityScore(data.yes[v], data, "item", selected), group: capabilityScore(data.yes[v], data, "group", selected) }
      };
    });
    return out;
  }

  // cfg = {points: "ratio"|"position", scenarios: "scenario"|"section", capability: "item"|"group", mean: "arithmetic"|"geometric"}; w = three non-negative numbers
  function rank(d, names, cfg, w) {
    var sc = {}, tri = {};
    names.forEach(function (v) {
      tri[v] = [d[v].coverage[cfg.scenarios], d[v].cost[cfg.points + "_" + cfg.scenarios], d[v].capability[cfg.capability]];
      sc[v] = index(tri[v], w, cfg.mean);
    });
    var pos = positions(sc);
    return names.map(function (v) { return { vendor: v, position: pos[v], index: sc[v], coverage: tri[v][0], cost: tri[v][1], capability: tri[v][2] }; })
      .sort(function (a, b) { return a.position - b.position || (a.vendor.toLowerCase() < b.vendor.toLowerCase() ? -1 : 1); });
  }

  function grid() { var g = []; for (var i = 0; i <= STEP; i++) for (var j = 0; j <= STEP - i; j++) g.push([i, j, STEP - i - j]); return g; }

  var api = { STEP: STEP, costPoints: costPoints, coverageScore: coverageScore, costScore: costScore, capabilityScore: capabilityScore, index: index, positions: positions, dims: dims, rank: rank, grid: grid };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.DRBMethods = api;
})(typeof window !== "undefined" ? window : this);
