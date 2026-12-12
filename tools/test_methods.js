#!/usr/bin/env node
/* Parity test: the JavaScript version of the methods must reproduce the Python output:
   every dimension score in results/dimension_scores.csv and every position in every one of the variants in results/weight_space.csv.
   Run: node tools/test_methods.js */
"use strict";
const fs = require("fs");
const path = require("path");
const here = path.dirname(__dirname);
const DM = require("./methods.js");
const spec = JSON.parse(fs.readFileSync(path.join(here, "benchmark", "spec.json"), "utf8"));
const profile = JSON.parse(fs.readFileSync(path.join(here, "data", "profile.json"), "utf8"));

function parseLine(line) {
  const out = []; let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) { if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (ch === '"') q = false; else cur += ch; }
    else if (ch === '"') q = true; else if (ch === ",") { out.push(cur); cur = ""; } else cur += ch;
  }
  out.push(cur); return out;
}
function readCsv(name) {
  const lines = fs.readFileSync(path.join(here, "results", name), "utf8").trim().split("\n");
  const head = parseLine(lines[0]);
  return { head, rows: lines.slice(1).map(l => { const f = parseLine(l), r = {}; head.forEach((h, i) => { r[h] = f[i]; }); return r; }) };
}

// the same inputs the Python script reads
const ids = spec.scenarios.map(s => s.id);
const at = {}; ids.forEach((id, i) => { at[id] = i; });
const totals = {};
for (const r of readCsv("scenario_results.csv").rows) {
  if (!totals[r.vendor]) totals[r.vendor] = ids.map(() => null);
  if (r.covered === "yes") totals[r.vendor][at[r.scenario]] = parseFloat(r.total_usd);
}
const names = Object.keys(totals).filter(v => totals[v].some(x => x !== null)).sort((a, b) => a.toLowerCase() < b.toLowerCase() ? -1 : 1);
const items = Object.keys(spec.profile.fields);
const yes = {};
names.forEach(v => { yes[v] = items.map(k => profile.products[v].profile[k].state === "yes" ? 1 : 0); });
const data = { ids, sections: spec.sections.map(s => ({ id: s.id, scenarios: s.scenarios })), names, totals, items, groups: spec.methods.dimensions.capability.groups, yes };

const bad = [];
const d = DM.dims(data);
const want = readCsv("dimension_scores.csv");
const cols = { coverage_scenario_weighted: v => d[v].coverage.scenario, coverage_section_weighted: v => d[v].coverage.section,
  cost_ratio_scenario_weighted: v => d[v].cost.ratio_scenario, cost_ratio_section_weighted: v => d[v].cost.ratio_section,
  cost_position_scenario_weighted: v => d[v].cost.position_scenario, cost_position_section_weighted: v => d[v].cost.position_section,
  capability_item_weighted: v => d[v].capability.item, capability_group_weighted: v => d[v].capability.group };
let scores = 0;
if (want.rows.length !== names.length) bad.push(["dimension_scores.csv rows", want.rows.length, names.length]);
for (const r of want.rows) for (const c of Object.keys(cols)) {
  scores++;
  if (!(r.vendor in d) || Math.abs(parseFloat(r[c]) - cols[c](r.vendor)) > 1.5e-6) bad.push([r.vendor, c, r[c], r.vendor in d ? cols[c](r.vendor) : "missing"]);
}

const ws = readCsv("weight_space.csv");
const pcols = ws.head.filter(h => h.startsWith("position_")).map(h => h.slice("position_".length));
if (pcols.join("|") !== names.join("|")) bad.push(["weight_space.csv products", pcols.length, names.length]);
let variants = 0, cells = 0;
for (const r of ws.rows) {
  const cfg = { points: r.cost_points, scenarios: r.scenario_weights, capability: r.capability_weights, mean: r.mean };
  const w = [r.weight_coverage, r.weight_cost, r.weight_capability].map(x => Math.round(parseFloat(x) * DM.STEP));
  const got = {}; DM.rank(d, names, cfg, w).forEach(x => { got[x.vendor] = x.position; });
  variants++;
  for (const v of names) { cells++; if (String(got[v]) !== r["position_" + v]) bad.push([Object.values(cfg).join(" "), w.join("/"), v, r["position_" + v], got[v]]); }
}
if (variants !== 16 * DM.grid().length) bad.push(["variants", variants, 16 * DM.grid().length]);

// the default index, as published
const pub = JSON.parse(fs.readFileSync(path.join(here, "results", "methods.json"), "utf8"));
const def = DM.rank(d, names, { points: "ratio", scenarios: "scenario", capability: "item", mean: "arithmetic" }, [1, 1, 1]);
pub.methods.M6_benchmark_index.order.forEach((r, i) => {
  if (def[i].vendor !== r.vendor || def[i].position !== r.position || Math.abs(def[i].index - r.index) > 1.5e-6) bad.push(["default index", r.vendor, r.index, def[i].vendor, def[i].index]);
});
// counting a subset of the capabilities: all sixteen selected is the published score; one selected is 100 or 0
names.forEach(v => {
  if (Math.abs(DM.capabilityScore(yes[v], data, "item", items) - d[v].capability.item) > 1e-9) bad.push(["all items selected", v]);
  const one = DM.capabilityScore(yes[v], data, "group", [items[0]]);
  if (one !== (yes[v][0] ? 100 : 0)) bad.push(["one item selected", v, one]);
});

if (bad.length) {
  console.error("MISMATCH", bad.length);
  console.error(bad.slice(0, 10));
  process.exit(1);
}
console.log("ok  JavaScript methods match the Python output: " + scores + " dimension scores, " + variants + " variants (" + cells + " positions), and the default index");
