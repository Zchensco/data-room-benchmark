#!/usr/bin/env node
/* Tests for tools/registered.js, the second implementation of the registered methods.
   Worked cases: the made-up benchmark of tools/registered_fixture.json, with answers worked out by hand. These run at any time.
   Parity: when a results/registered.json exists in the directory, every score, position, count, factor and interval of the Python
   output must be found again, all 10,000 resamples included. Before the registered methods have been run there is no such file.
   Run: node tools/test_registered.js [directory] */
"use strict";
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const here = path.dirname(__dirname);
const RG = require("./registered.js");
const { scoreScenario } = require("./calc.js");
const root = path.resolve(process.argv[2] || here);
const bad = [];
let checks = 0;
// compared as JSON with the keys of every object in alphabetical order, as the Python output is written
function canon(x) { return JSON.stringify(x, function (k, v) { return v && typeof v === "object" && !Array.isArray(v) ? Object.keys(v).sort().reduce(function (o, key) { o[key] = v[key]; return o; }, {}) : v; }); }
function eq(name, got, want) { checks++; if (canon(got) !== canon(want)) bad.push([name, canon(got).slice(0, 300), canon(want).slice(0, 300)]); }
function near(name, got, want, tol) { checks++; if (!((got === null && want === null) || (got !== null && want !== null && Math.abs(got - want) <= tol))) bad.push([name, got, want]); }
function lower(a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; }

function table(vendors, scenarios, rates) {
  const tab = {}; vendors.forEach(v => { tab[v.vendor] = scenarios.map(() => null); });
  scenarios.forEach((sc, i) => { scoreScenario(vendors, sc, rates).covered.forEach(r => { tab[r.vendor][i] = r.total_usd; }); });
  return tab;
}
function inputs(spec, vendors, profile, tab) {
  const ids = spec.scenarios.map(s => s.id), items = Object.keys(spec.profile.fields);
  const names = Object.keys(tab).filter(v => tab[v].some(x => x !== null)).sort(lower);
  const states = {}; Object.keys(profile.products).forEach(v => { states[v] = {}; items.forEach(k => { states[v][k] = profile.products[v].profile[k].state; }); });
  const cap = {}; names.forEach(v => { cap[v] = 100 * items.filter(k => states[v][k] === "yes").length / items.length; });
  const totals = {}; names.forEach(v => { totals[v] = tab[v]; });
  return { inp: { ids, sections: spec.sections, names, totals, cap }, states, items };
}

// ---- worked cases
const fx = JSON.parse(fs.readFileSync(path.join(here, "tools", "registered_fixture.json"), "utf8"));
const W = fx.expected;
{
  const vendors = fx.data.vendors, tab = table(vendors, fx.spec.scenarios, fx.data.fx.rates);
  const { inp, states, items } = inputs(fx.spec, vendors, fx.profile, tab);
  eq("fixture: products with a total", inp.names, ["Alpha", "Beta", "Gamma"]);
  eq("fixture: totals", inp.totals, W.totals);
  const pts = RG.costPoints(inp);
  inp.names.forEach(v => pts[v].forEach((p, i) => near("fixture: cost points " + v + " " + i, p, W.cost_points[v][i], 1e-9)));
  RG.worstCase(inp).scopes.forEach(s => {
    eq("M7 worked case " + s.id + ": eligible", s.eligible.map(r => [r.vendor, r.position, r.score, r.scenario, r.largest_gap_usd, r.gap_scenario]), W.worst_case[s.id].eligible);
    eq("M7 worked case " + s.id + ": not eligible", s.not_eligible.map(r => [r.vendor, r.covered, r.of, r.lowest_points, r.scenario]), W.worst_case[s.id].not_eligible);
  });
  eq("fixture: capability", inp.cap, W.capability);
  const rs = RG.Resampler(inp);
  W.resamples.forEach(w => {
    const p = rs.positions(w.drawn);
    eq("M8 worked case " + w.drawn + ": main", p.main, Object.fromEntries(inp.names.map(v => [v, w.main[v]])));
    eq("M8 worked case " + w.drawn + ": index", p.index, Object.fromEntries(inp.names.map(v => [v, w.index[v]])));
    inp.names.forEach(v => {
      eq("M8 worked case " + w.drawn + ": covered " + v, p.scores[v][0], w.covered[v]);
      near("M8 worked case " + w.drawn + ": median " + v, p.scores[v][1] === null ? null : p.scores[v][1] / 200, w.median[v], 1e-9);
      near("M8 worked case " + w.drawn + ": index " + v, p.scores[v][2], w.index_value[v], 1.1e-6);
    });
  });
  const g = RG.xorshift32(1);
  eq("M8 generator: from the seed 1 the first outputs", [g(), g(), g(), g()], [270369, 67634689, 2647435461, 307599695]);
  eq("M8 percentile places among 10,000", [25, 500, 975].map(p => RG.percentilePlace(p, 10000)), [250, 5000, 9750]);
  eq("M8 percentile places among 8", [25, 500, 975].map(p => RG.percentilePlace(p, 8)), [1, 4, 8]);
  const d9 = RG.disclosure(vendors, Object.keys(fx.spec.features), states, items);
  eq("M9 worked case: questions a plan", d9.questions_per_plan, 11);
  eq("M9 worked case: rated", d9.rated.map(r => [r.vendor, r.position, r.rate, r.plans, r.answered, r.asked]), W.disclosure.rated);
  eq("M9 worked case: not rated", d9.not_rated.map(r => [r.vendor, r.reason]), W.disclosure.not_rated);
  eq("M9 worked case: profile items stated", Object.fromEntries(Object.keys(W.disclosure.profile_items_stated).map(v => [v, d9.beside[v].profile_items_stated])), W.disclosure.profile_items_stated);
  eq("M9 worked case: price published", Object.fromEntries(Object.keys(W.disclosure.price_published).map(v => [v, d9.beside[v].price_published])), W.disclosure.price_published);
  const tg = RG.teamGrowth(scoreScenario, vendors, fx.data.fx.rates, fx.spec.scenarios, inp.names, inp.totals, [2, 4]);
  [2, 4].forEach(k => {
    eq("M10 worked case x" + k + ": totals", tg.totals[k], W.team_growth[k].totals);
    eq("M10 worked case x" + k + ": order", tg.orders[k].map(r => [r.vendor, r.position, r.covered, r.median_total_usd, r.growth_factor, r.lost, r.free_now_paid]), W.team_growth[k].order);
  });
}
const worked = checks;

// ---- parity with the Python output, when there is one
const resPath = path.join(root, "results", "registered.json");
if (!fs.existsSync(resPath)) {
  if (bad.length) { console.error("MISMATCH", bad.length); console.error(bad.slice(0, 10)); process.exit(1); }
  console.log("ok  JavaScript registered methods: " + worked + " worked-case checks");
  console.log("--  no results/registered.json in " + root + ": the registered methods have not been run on this data, so there is no Python output to compare with");
  process.exit(0);
}
const rep = JSON.parse(fs.readFileSync(resPath, "utf8"));
const spec = JSON.parse(fs.readFileSync(path.join(root, "benchmark", "spec.json"), "utf8"));
const data = JSON.parse(fs.readFileSync(path.join(root, "data", "vendors.json"), "utf8"));
const profile = JSON.parse(fs.readFileSync(path.join(root, "data", "profile.json"), "utf8"));
const vendors = data.vendors.filter(v => v.in_scope !== false);
const M = rep.methods;

// totals at the published size: read from the published file, as the Python script does
function parseLine(line) {
  const out = []; let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) { if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (ch === '"') q = false; else cur += ch; }
    else if (ch === '"') q = true; else if (ch === ",") { out.push(cur); cur = ""; } else cur += ch;
  }
  out.push(cur); return out;
}
const lines = fs.readFileSync(path.join(root, "results", "scenario_results.csv"), "utf8").trim().split("\n");
const head = parseLine(lines[0]);
const ids = spec.scenarios.map(s => s.id), at = {}; ids.forEach((id, i) => { at[id] = i; });
const tab = {};
for (const l of lines.slice(1)) {
  const f = parseLine(l), r = {}; head.forEach((h, i) => { r[h] = f[i]; });
  if (!tab[r.vendor]) tab[r.vendor] = ids.map(() => null);
  if (r.covered === "yes") tab[r.vendor][at[r.scenario]] = parseFloat(r.total_usd);
}
const { inp, states, items } = inputs(spec, vendors, profile, tab);
eq("indexed products", inp.names, rep.indexed_products);
const names = inp.names;

// M7
const wc = RG.worstCase(inp).scopes, pwc = M.M7_worst_case.scopes;
eq("M7 scopes", wc.map(s => [s.id, s.scenarios]), pwc.map(s => [s.id, s.scenarios]));
wc.forEach((s, j) => {
  eq("M7 " + s.id + " eligible", s.eligible.map(r => [r.vendor, r.position, r.scenario, r.gap_scenario]), pwc[j].eligible.map(r => [r.vendor, r.position, r.scenario, r.gap_scenario]));
  s.eligible.forEach((r, i) => { near("M7 " + s.id + " score " + r.vendor, r.score, pwc[j].eligible[i].score, 1e-9); near("M7 " + s.id + " gap " + r.vendor, r.largest_gap_usd, pwc[j].eligible[i].largest_gap_usd, 1e-9); });
  eq("M7 " + s.id + " not eligible", s.not_eligible.map(r => [r.vendor, r.covered, r.of, r.lowest_points, r.scenario]), pwc[j].not_eligible.map(r => [r.vendor, r.covered, r.of, r.lowest_points, r.scenario]));
});

// M8: the draws, then every count
const p8 = M.M8_rank_intervals;
const ri = RG.rankIntervals(inp, p8.resamples, p8.seed);
const h = crypto.createHash("sha256");
ri.draws.forEach(d => h.update(d.join(",") + "\n", "ascii"));
eq("M8 draws", h.digest("hex"), p8.draws_sha256);
eq("M8 first resample", ri.first_resample, p8.first_resample);
eq("M8 percentile places", ri.percentile_places, p8.percentile_places);
let positions = 0;
["main", "index"].forEach(key => names.forEach(v => {
  const a = ri[key][v], b = p8[key][v];
  eq("M8 " + key + " counts " + v, Object.fromEntries(Object.keys(a.counts).map(Number).sort((x, y) => x - y).map(p => [String(p), a.counts[p]])), b.counts);
  eq("M8 " + key + " summary " + v, [a.first, a.first_three, a.low, a.median, a.high, a.best, a.worst, a.published], [b.first, b.first_three, b.low, b.median, b.high, b.best, b.worst, b.published]);
  positions += p8.resamples;
}));
names.forEach(v => { eq("M8 identity covered " + v, ri.identity[v].covered, p8.identity[v].covered); near("M8 identity median " + v, ri.identity[v].median_total_usd, p8.identity[v].median_total_usd, 1e-9); near("M8 identity index " + v, ri.identity[v].index, p8.identity[v].index, 1e-9); });

// M9
const d9 = RG.disclosure(vendors, Object.keys(spec.features), states, items), p9 = M.M9_disclosure_rate;
eq("M9 questions", d9.questions, p9.questions);
eq("M9 rated", d9.rated.map(r => [r.vendor, r.position, r.plans, r.answered, r.asked, r.price, r.features, r.limits]), p9.rated.map(r => [r.vendor, r.position, r.plans, r.answered, r.asked, r.price, r.features, r.limits]));
d9.rated.forEach((r, i) => { near("M9 rate " + r.vendor, r.rate, p9.rated[i].rate, 1e-9); eq("M9 by question " + r.vendor, r.by_question, p9.rated[i].by_question); });
eq("M9 not rated", d9.not_rated, p9.not_rated);
eq("M9 beside", Object.keys(p9.beside).sort().map(v => [v, d9.beside[v].profile_items_stated, d9.beside[v].price_published]), Object.keys(p9.beside).sort().map(v => [v, p9.beside[v].profile_items_stated, p9.beside[v].price_published]));
eq("M9 by question", d9.by_question, p9.by_question);

// M10
const g = M.M10_team_growth;
const tg = RG.teamGrowth(scoreScenario, vendors, data.fx.rates, spec.scenarios, names, inp.totals, g.sizes);
let cells = 0;
g.sizes.forEach(k => {
  names.forEach(v => tg.totals[k][v].forEach((x, i) => { cells++; near("M10 x" + k + " total " + v + " " + ids[i], x, g.totals[String(k)][v][i], 1e-9); }));
  eq("M10 x" + k + " order", tg.orders[k].map(r => [r.vendor, r.position, r.covered, r.lost, r.gained, r.growth_scenarios, r.free_still_free, r.free_now_paid]),
     g.orders[String(k)].map(r => [r.vendor, r.position, r.covered, r.lost, r.gained, r.growth_scenarios, r.free_still_free, r.free_now_paid]));
  tg.orders[k].forEach((r, i) => { const w = g.orders[String(k)][i]; near("M10 x" + k + " median " + r.vendor, r.median_total_usd, w.median_total_usd, 1e-9); near("M10 x" + k + " growth " + r.vendor, r.growth_factor, w.growth_factor, 1e-9); });
  eq("M10 x" + k + " products with coverage", tg.products_with_coverage[k], g.products_with_coverage[String(k)]);
});

if (bad.length) {
  console.error("MISMATCH", bad.length, "of", checks, "checks");
  console.error(bad.slice(0, 12));
  process.exit(1);
}
console.log("ok  JavaScript registered methods match the Python output" + (rep.blinded ? " (a blinded copy)" : "") + ": " + worked + " worked-case checks, " + names.length + " indexed products, " +
  wc.length + " worst-case scopes, " + p8.resamples + " resamples (" + positions + " positions), " + d9.rated.length + " disclosure rates, " + cells + " re-priced totals");
