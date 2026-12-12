#!/usr/bin/env python3
"""Tests for tools/methods.py: worked cases with answers known by hand, then properties on the published data.

    python3 tools/test_methods.py
"""
import csv
import itertools
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import methods as M  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
passed, failed = 0, []


def t(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok  " + name)
    else:
        failed.append(name)
        print("FAIL " + name, detail)


def close(a, b, tol=1e-4):
    return abs(a - b) <= tol


# ---- worked cases: three products, three scenarios in two sections, four profile items in two groups ----
ids = ["X1", "X2", "Y1"]
sections = [{"id": "s1", "scenarios": ["X1", "X2"]}, {"id": "s2", "scenarios": ["Y1"]}]
tab = {"A": {"X1": 100.0, "X2": 200.0, "Y1": None}, "B": {"X1": 200.0, "X2": 200.0, "Y1": 50.0}, "C": {"X1": None, "X2": 400.0, "Y1": 100.0}}
names = ["A", "B", "C"]
items = ["P1", "P2", "P3", "P4"]
groups = {"g1": ["P1"], "g2": ["P2", "P3", "P4"]}
st = {"A": {"P1": "yes", "P2": "no", "P3": "not_stated", "P4": "not_stated"}, "B": {"P1": "not_stated", "P2": "yes", "P3": "yes", "P4": "no"},
      "C": {"P1": "not_stated", "P2": "not_stated", "P3": "not_stated", "P4": "not_stated"}}

pr = M.cost_points(tab, ids, "ratio")
t("ratio points: the lowest total scores 100 and twice the lowest scores 50",
  pr["A"] == {"X1": 100.0, "X2": 100.0} and pr["B"] == {"X1": 50.0, "X2": 100.0, "Y1": 100.0} and pr["C"] == {"X2": 50.0, "Y1": 50.0}, pr)
pp = M.cost_points(tab, ids, "position")
t("position points: equal totals share the better position, the last of n scores 0",
  pp["A"] == {"X1": 100.0, "X2": 100.0} and pp["B"] == {"X1": 0.0, "X2": 100.0, "Y1": 100.0} and pp["C"] == {"X2": 0.0, "Y1": 0.0}, pp)
z = M.cost_points({"A": {"Z": 0.0}, "B": {"Z": 0.0}, "C": {"Z": 10.0}, "D": {"Z": 20.0}, "E": {"Z": None}}, ["Z"], "ratio")
t("ratio points with a total of zero: zero scores 100, others are scored against the lowest total above zero",
  z["A"]["Z"] == 100.0 and z["B"]["Z"] == 100.0 and z["C"]["Z"] == 100.0 and z["D"]["Z"] == 50.0 and z["E"] == {}, z)
one = M.cost_points({"A": {"Z": 70.0}, "B": {"Z": None}}, ["Z"], "position")
t("position points when one product covers the scenario: 100", one["A"]["Z"] == 100.0 and one["B"] == {})

cov = {v: [M.coverage_score(tab[v], ids, sections, w) for w in M.SCEN_W] for v in names}
t("coverage score, per scenario and per section", close(cov["A"][0], 200 / 3) and close(cov["A"][1], 50) and cov["B"] == [100.0, 100.0] and close(cov["C"][0], 200 / 3) and close(cov["C"][1], 75), cov)
cs = {v: [M.cost_score(pr[v], ids, sections, w) for w in M.SCEN_W] for v in names}
t("cost score, per scenario and per section; a section with nothing covered is left out",
  cs["A"] == [100.0, 100.0] and close(cs["B"][0], 250 / 3) and close(cs["B"][1], 87.5) and cs["C"] == [50.0, 50.0], cs)
t("cost score is None when nothing is covered", M.cost_score({}, ids, sections, "scenario") is None)
cap = {v: [M.capability_score(st[v], items, groups, w) for w in M.CAP_W] for v in names}
t("capability score: yes counts 1, no and not stated count 0; per item and per group",
  close(cap["A"][0], 25) and close(cap["A"][1], 50) and close(cap["B"][0], 50) and close(cap["B"][1], 100 / 3) and cap["C"] == [0.0, 0.0], cap)

tri = {v: (cov[v][0], cs[v][0], cap[v][0]) for v in names}
ix = {v: M.index(tri[v], (1, 1, 1), "arithmetic") for v in names}
t("index, arithmetic mean with equal weights", close(ix["A"], 191.6667 / 3) and close(ix["B"], 233.3333 / 3) and close(ix["C"], 116.6667 / 3), ix)
gx = {v: M.index(tri[v], (1, 1, 1), "geometric") for v in names}
t("index, geometric mean: a zero dimension with a weight above zero gives zero", close(gx["A"], (200 / 3 * 100 * 25) ** (1 / 3)) and close(gx["B"], (100 * 250 / 3 * 50) ** (1 / 3)) and gx["C"] == 0.0, gx)
t("index, geometric mean: a dimension with a weight of zero is left out", close(M.index(tri["C"], (10, 10, 0), "geometric"), math.sqrt(200 / 3 * 50)))
t("index with all the weight on one dimension is that dimension's score", all(close(M.index(tri[v], w, k), tri[v][i]) for v in ("A", "B") for i, w in enumerate(((20, 0, 0), (0, 20, 0), (0, 0, 20))) for k in M.MEANS))
p = M.positions({v: tri[v][0] for v in names})
t("positions: equal scores share the better position", p == {"A": 2, "B": 1, "C": 2}, p)
t("positions compare after rounding to six places", M.positions({"A": 50.0000001, "B": 50.0000004, "C": 49.0}) == {"A": 1, "B": 1, "C": 3})

pl = M.placement_points(tab, ids, names)
t("placement points: one per product beaten, half for an equal total, none where not covered", pl == {"A": 3.5, "B": 4.5, "C": 1.0}, pl)
pc = M.pair_counts(tab, ids, names)
t("pair counts: a lower total or covering what the other does not; equal totals count for neither", pc == {("A", "B"): (1, 1), ("A", "C"): (2, 1), ("B", "C"): (3, 0)}, pc)
t("price score equals coverage score times cost score over 100", all(close(sum(pr[v].values()) / len(ids), cov[v][0] * cs[v][0] / 100) for v in names))
t("the grid holds 231 weight sets that each add up to 1", len(M.grid()) == 231 and all(sum(w) == M.STEP and min(w) >= 0 for w in M.grid()) and len(set(M.grid())) == 231)
t("sixteen configurations, the default among them", len(M.configurations()) == 16 and M.DEFAULT in M.configurations() and len(set(M.configurations())) == 16)
t("rank order centroid weights for three dimensions are 11, 5 and 2 eighteenths",
  all(close(x / 18, y) for x, y in zip(M.ROC, ((1 + 1 / 2 + 1 / 3) / 3, (1 / 2 + 1 / 3) / 3, (1 / 3) / 3))) and sum(M.ROC) == 18)
t("Kendall tau: same order 1, reversed order -1", M.kendall(["a", "b", "c", "d"], ["a", "b", "c", "d"]) == 1.0 and M.kendall(["a", "b", "c", "d"], ["d", "c", "b", "a"]) == -1.0)

# the whole run on the worked case
spec0 = {"spec_version": "test", "scenarios": [{"id": i} for i in ids], "sections": sections, "profile": {"fields": {k: "" for k in items}},
         "methods": {"dimensions": {"capability": {"groups": groups}}}}
summary0 = [{"vendor": "B", "rank": "1", "covered": "3", "median_total_usd": "200.00"}, {"vendor": "A", "rank": "2", "covered": "2", "median_total_usd": "150.00"},
            {"vendor": "C", "rank": "3", "covered": "2", "median_total_usd": "250.00"}, {"vendor": "D", "rank": "", "covered": "0", "median_total_usd": ""}]
prof0 = {"read_date": "2026-01-01", "products": {**{v: {"profile": {k: {"state": s} for k, s in st[v].items()}} for v in names},
                                                  "D": {"profile": {k: {"state": "yes"} for k in items}}}}
tab0 = dict(tab, D={i: None for i in ids})
rep, rows, nm = M.run(spec0, tab0, summary0, prof0)
m = rep["methods"]
t("run: a product that covers nothing is not indexed and still has a capability score",
  nm == ["A", "B", "C"] and rep["not_indexed"] == ["D"] and m["M5_capability_breadth"]["order"][0]["vendor"] == "D" and m["M5_capability_breadth"]["order"][0]["indexed"] is False)
t("run: head to head order breaks an equal record by placement points", [(r["vendor"], r["position"], r["ahead"], r["level"], r["behind"]) for r in m["M4_head_to_head_record"]["order"]] ==
  [("B", 1, 1, 1, 0), ("A", 2, 1, 1, 0), ("C", 3, 0, 0, 2)], m["M4_head_to_head_record"]["order"])
t("run: placement points as a share of the most a product could get", [(r["vendor"], round(r["share"], 3)) for r in m["M3_placement_points"]["order"]] == [("B", 75.0), ("A", 58.333), ("C", 16.667)])
t("run: index order and values", [(r["vendor"], round(r["index"], 3)) for r in m["M6_benchmark_index"]["order"]] == [("B", 77.778), ("A", 63.889), ("C", 38.889)], m["M6_benchmark_index"]["order"])
t("run: 3,696 variants, six priority orders", rep["weight_space"]["variants"] == 3696 and len(rows) == 3696 and len(rep["priority_orders"]) == 6)
t("run: shares over positions add up to 100 for every product", all(close(sum(a["position_share"].values()), 100, 0.05) for a in rep["weight_space"]["all"].values()))

# ---- properties on the published data ----
spec = json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))
res = os.path.join(HERE, "results")
if "methods" in spec and os.path.exists(os.path.join(res, "methods.json")):
    profile = json.load(open(os.path.join(HERE, "data", "profile.json"), encoding="utf-8"))
    tabr = M.read_totals(res)
    with open(os.path.join(res, "vendor_summary.csv"), encoding="utf-8") as f:
        summ = list(csv.DictReader(f))
    rep, rows, nm = M.run(spec, tabr, summ, profile)
    pub = json.load(open(os.path.join(res, "methods.json"), encoding="utf-8"))
    t("a rerun reproduces the published methods.json exactly", json.loads(json.dumps(rep, sort_keys=True)) == pub and pub["spec_version"] == spec["spec_version"])
    sid = [s["id"] for s in spec["scenarios"]]
    N = len(nm)
    D = rep["dimension_scores"]
    t("every dimension score lies between 0 and 100", all(0 <= x <= 100 for d in D.values() for k in ("coverage", "cost", "capability") for x in d[k].values()))
    for rule in M.POINTS:
        pts = M.cost_points({v: tabr[v] for v in nm}, sid, rule)
        ok = all(max(pts[v][i] for v in nm if i in pts[v]) == 100.0 and all(0 <= pts[v][i] <= 100 for v in nm if i in pts[v]) for i in sid if any(i in pts[v] for v in nm))
        t("%s points: in every covered scenario the lowest total scores 100 and all points lie between 0 and 100" % rule, ok)
    pl = M.placement_points({v: tabr[v] for v in nm}, sid, nm)
    decided = 0
    for i in sid:
        got = [tabr[v][i] for v in nm if tabr[v].get(i) is not None]
        decided += len(got) * (len(got) - 1) / 2 + len(got) * (N - len(got))
    t("placement points add up to the number of comparisons with a result", close(sum(pl.values()), decided, 1e-9), (sum(pl.values()), decided))
    h = rep["methods"]["M4_head_to_head_record"]["order"]
    t("head to head: pairs ahead equal pairs behind over all products, and every product has N-1 pairs",
      sum(r["ahead"] for r in h) == sum(r["behind"] for r in h) and all(r["ahead"] + r["level"] + r["behind"] == N - 1 for r in h))
    t("head to head: %d pairs listed, each product pair once" % (N * (N - 1) // 2), len(rep["methods"]["M4_head_to_head_record"]["pairs"]) == N * (N - 1) // 2)
    t("price score equals coverage times cost over 100 for every product",
      all(close(r["score"], D[r["vendor"]]["coverage"]["scenario"] * D[r["vendor"]]["cost"]["ratio_scenario"] / 100, 1e-5) for r in rep["methods"]["M2_price_score"]["order"]))
    t("the published order here is the rank column of vendor_summary.csv",
      [(r["vendor"], r["position"]) for r in rep["methods"]["M1_published_order"]["order"]] == [(r["vendor"], int(r["rank"])) for r in summ if int(r["covered"]) > 0])
    t("capability breadth covers every product in the profile and counts add up to the number of items",
      len(rep["methods"]["M5_capability_breadth"]["order"]) == len(profile["products"]) and all(r["yes"] + r["no"] + r["not_stated"] == len(spec["profile"]["fields"]) for r in rep["methods"]["M5_capability_breadth"]["order"]))
    with open(os.path.join(res, "profile.csv"), encoding="utf-8") as f:
        prow = list(csv.DictReader(f))
    name_col = next((c for c in ("vendor", "product") if prow and c in prow[0]), None)
    if name_col and "state" in prow[0]:
        yes = {}
        for r in prow:
            yes[r[name_col]] = yes.get(r[name_col], 0) + (r["state"] == "yes")
        t("capability counts match results/profile.csv", all(yes.get(r["vendor"]) == r["yes"] for r in rep["methods"]["M5_capability_breadth"]["order"]))
    else:
        t("capability counts match results/profile.csv", False, "profile.csv has no product and state columns")
    ok = True
    for cfg, w, p in rows:
        vals = sorted(p.values())
        ok = ok and vals[0] == 1 and all(sum(1 for x in vals if x <= k) >= k for k in range(1, N + 1))
    t("every variant is a valid ranking: someone is first and no position is skipped except after a tie", ok)
    lo_hi = True
    for v in nm:
        for cfg in M.configurations():
            tr = M.dim_triple(D[v], cfg)
            for w in ((1, 1, 1), (11, 5, 2), (7, 7, 6), (1, 0, 19)):
                x = M.index(tr, w, cfg[3])
                act = [s for s, wi in zip(tr, w) if wi > 0]
                lo_hi = lo_hi and (min(act) - 1e-9 <= x <= max(act) + 1e-9 or (cfg[3] == "geometric" and min(act) == 0 and x == 0))
    t("an index always lies between the lowest and the highest of the dimension scores it weighs", lo_hi)
    names_r = list(tabr)
    random.Random(7).shuffle(names_r)
    summ_r = list(summ)
    random.Random(11).shuffle(summ_r)
    rep2, _, _ = M.run(spec, {v: tabr[v] for v in names_r}, summ_r, {"read_date": profile.get("read_date"), "products": dict(reversed(list(profile["products"].items())))})
    t("the order of the input rows changes nothing", json.dumps(rep2, sort_keys=True) == json.dumps(rep, sort_keys=True))
    dbl = {v: {i: (x * 2 if x is not None else None) for i, x in row.items()} for v, row in tabr.items()}
    rep3, _, _ = M.run(spec, dbl, summ, profile)
    t("doubling every total changes no score, position or share", all(json.dumps(rep3[k], sort_keys=True) == json.dumps(rep[k], sort_keys=True) for k in ("dimension_scores", "priority_orders", "weight_space", "agreement", "by_product")) and
      all(json.dumps(rep3["methods"][k], sort_keys=True) == json.dumps(rep["methods"][k], sort_keys=True) for k in rep["methods"] if k != "M1_published_order"))
    with open(os.path.join(res, "weight_space.csv"), encoding="utf-8") as f:
        ws = list(csv.reader(f))
    t("weight_space.csv lists every variant once", len(ws) == 1 + 3696 and len({tuple(r[:7]) for r in ws[1:]}) == 3696 and ws[0][7:] == ["position_" + v for v in nm])
    t("the default index is the weight space's default configuration at equal weights",
      [r["vendor"] for r in rep["methods"]["M6_benchmark_index"]["order"]] == next(c for c in rep["weight_space"]["configurations"] if (c["cost_points"], c["scenario_weights"], c["capability_weights"], c["mean"]) == M.DEFAULT)["order_at_equal_weights"])
    g = spec["methods"]["dimensions"]["capability"]["groups"]
    t("every profile item is in exactly one capability group", sorted(k for v in g.values() for k in v) == sorted(spec["profile"]["fields"]))
    t("every reference in the spec carries a citation, a link and what it is used for", all(r.get("citation") and r.get("url", "").startswith("https://") and r.get("used_for") for r in spec["methods"]["references"]))
    # hand arithmetic, written out with no call into methods.py: the index of the product first in the main order
    first = rep["methods"]["M1_published_order"]["order"][0]["vendor"]
    with open(os.path.join(res, "scenario_results.csv"), encoding="utf-8") as f:
        sr = [r for r in csv.DictReader(f) if r["covered"] == "yes"]
    lows = {}
    for r in sr:
        x = float(r["total_usd"])
        if x > 0:
            lows[r["scenario"]] = min(lows.get(r["scenario"], x), x)
    mine = {r["scenario"]: float(r["total_usd"]) for r in sr if r["vendor"] == first}
    # lows holds the lowest total above zero in each scenario: the lowest total, or the reference when a total of zero exists
    cost_h = sum(100.0 if x == 0 else 100.0 * lows[i] / x for i, x in mine.items()) / len(mine)
    cov_h = 100.0 * len(mine) / len(sid)
    cap_h = 100.0 * sum(1 for e in profile["products"][first]["profile"].values() if e["state"] == "yes") / len(spec["profile"]["fields"])
    got = next(r for r in rep["methods"]["M6_benchmark_index"]["order"] if r["vendor"] == first)
    t("hand arithmetic: the default index of %s, recomputed from the published files with no call into methods.py" % first,
      close(got["index"], (cov_h + cost_h + cap_h) / 3, 1e-5) and close(got["coverage"], cov_h, 1e-5) and close(got["cost"], cost_h, 1e-5) and close(got["capability"], cap_h, 1e-5),
      (got, cov_h, cost_h, cap_h))
else:
    print("note: results/methods.json not found; the tests on published data were skipped")

print("%d tests passed" % passed if not failed else "%d passed, %d FAILED: %s" % (passed, len(failed), failed))
sys.exit(1 if failed else 0)
