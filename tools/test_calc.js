#!/usr/bin/env node
/* Parity test: the JavaScript calculator must reproduce every cell the Python scorer published.
   Run: node tools/test_calc.js */
"use strict";
const fs = require("fs");
const path = require("path");
const here = path.dirname(__dirname);
const { scoreScenario, round2 } = require("./calc.js");
const spec = JSON.parse(fs.readFileSync(path.join(here, "benchmark", "spec.json"), "utf8"));
const data = JSON.parse(fs.readFileSync(path.join(here, "data", "vendors.json"), "utf8"));
const csv = fs.readFileSync(path.join(here, "results", "scenario_results.csv"), "utf8").trim().split("\n");

function parseLine(line) {
  const out = []; let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) { if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (ch === '"') q = false; else cur += ch; }
    else if (ch === '"') q = true; else if (ch === ",") { out.push(cur); cur = ""; } else cur += ch;
  }
  out.push(cur); return out;
}
const head = parseLine(csv[0]);
const want = {};
for (const line of csv.slice(1)) {
  const f = parseLine(line), r = {};
  head.forEach((h, i) => { r[h] = f[i]; });
  want[r.vendor + "|" + r.scenario] = r;
}
const vendors = data.vendors.filter(v => v.in_scope !== false);
let cells = 0, covered = 0; const bad = [];
// rounding to the cent must be the rounding of the Python scorer: each pair is a number and what Python's round(x, 2) returns for it
const ROUND = [
  [0.125, 0.12],
  [0.375, 0.38],
  [0.625, 0.62],
  [0.875, 0.88],
  [2.675, 2.67],
  [1.005, 1.0],
  [1897.995, 1897.99],
  [3247.695, 3247.7],
  [64.985, 64.98],
  [0.005, 0.01],
  [0.015, 0.01],
  [0.025, 0.03],
  [1234.565, 1234.57],
  [99.995, 100.0],
  [1000000.125, 1000000.12],
  [720.0, 720.0],
  [0.0, 0.0],
  [12.345, 12.35],
  [2.5, 2.5],
  [1.115, 1.11],
  [8.325, 8.32],
  [1000000.375, 1000000.38],
  [2716.506, 2716.51],
  [1265.414, 1265.41],
  [3312.019, 3312.02],
  [405.055, 405.06],
  [607.639, 607.64],
  [4495.304, 4495.3],
  [789.62, 789.62],
  [3067.62, 3067.62],
  [4888.78, 4888.78],
  [486.53, 486.53],
  [4256.679, 4256.68],
  [1801.018, 1801.02],
  [314.536, 314.54],
  [720.977, 720.98],
  [3637.683, 3637.68],
  [3507.882, 3507.88],
  [585.989, 585.99],
  [2018.827, 2018.83],
  [760.955, 760.96],
  [4622.519, 4622.52],
  [3561.125, 3561.12],
  [495.854, 495.85],
  [4743.369, 4743.37],
  [1038.526, 1038.53],
  [1872.664, 1872.66],
  [4890.532, 4890.53],
  [518.936, 518.94],
  [4841.09, 4841.09],
  [4911.877, 4911.88],
  [3327.597, 3327.6],
  [415.985, 415.99],
  [1854.568, 1854.57],
  [390.763, 390.76],
  [4669.643, 4669.64],
  [1117.151, 1117.15],
  [2429.418, 2429.42],
  [3515.993, 3515.99],
  [1210.099, 1210.1],
  [4535.601, 4535.6],
  [988.112, 988.11],
  [2756.59922624, 2756.6],
  [47702.66969264, 47702.67],
  [747.76257922, 747.76],
  [1798.08457184, 1798.08],
  [23421.75147848, 23421.75],
  [7546.43888504, 7546.44],
  [3449.86614, 3449.87],
  [9475.312885120002, 9475.31],
  [7138.67173807, 7138.67],
  [2623.6057361599997, 2623.61],
  [5763.93748846, 5763.94],
  [4438.99665, 4439.0],
  [34113.56743674, 34113.57],
  [39557.813196, 39557.81],
  [21348.3974548, 21348.4],
  [598.63492903, 598.63],
  [10714.93824258, 10714.94],
  [1852.86705629, 1852.87],
  [14783.565148479998, 14783.57],
  [49661.85528612, 49661.86]
];
for (const [x, want] of ROUND) if (round2(x) !== want) bad.push(["round2", x, round2(x), want]);
for (const sc of spec.scenarios) {
  const res = scoreScenario(vendors, sc, data.fx.rates);
  for (const r of res.covered) {
    const w = want[r.vendor + "|" + sc.id]; cells++; covered++;
    if (!w || w.covered !== "yes" || parseFloat(w.total_usd) !== r.total_usd || w.plan !== r.plan || w.billing !== r.billing) bad.push([sc.id, r.vendor, r.plan, r.total_usd, w && w.total_usd, w && w.plan]);
  }
  for (const r of res.not_covered) {
    const w = want[r.vendor + "|" + sc.id]; cells++;
    if (!w || w.covered !== "no") bad.push([sc.id, r.vendor, "not covered here", w && w.total_usd]);
  }
}
if (bad.length || cells !== Object.keys(want).length) {
  console.error("MISMATCH", bad.length, "of", cells, "cells; expected", Object.keys(want).length);
  console.error(bad.slice(0, 8));
  process.exit(1);
}
console.log("ok  JavaScript calculator matches the Python scorer on " + cells + " cells (" + covered + " covered): same coverage, same plan, same total to the cent");
