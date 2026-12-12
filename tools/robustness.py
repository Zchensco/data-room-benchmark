#!/usr/bin/env python3
"""Stability report: recompute the published order under the variants fixed in spec.robustness.

Deterministic, no network. Changes nothing in results/vendor_summary.csv or results/scenario_results.csv.

    python3 tools/robustness.py [--data data/vendors.json] [--spec benchmark/spec.json] [--out results]
"""
import argparse
import copy
import csv
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S  # noqa: E402

LABEL = {"F1_gated_link": "email or password gate", "F2_viewer_analytics": "per-viewer analytics", "F3_page_analytics": "page-level analytics",
         "F4_nda_gate": "NDA before viewing", "F5_dynamic_watermark": "dynamic watermark", "F6_revoke_expire": "revoke or expire access",
         "F7_folder_permissions": "folder-level permissions"}
PAID_EXTRA = ("addon:", "extra_seats:", "extra_storage_gb:", "seats_bought_for_storage:", "extra_viewers:")


def table(spec, data, reject=None):
    """vendor -> {scenario id: total in USD, or None}. reject(flags) -> True makes a plan not covered."""
    original = S.price_plan
    if reject:
        def wrapped(plan, sc, fx):
            r = original(plan, sc, fx)
            if r["covered"] and reject(r["flags"]):
                r = dict(r, covered=False, total_usd=None, reason="rejected by variant", stage=5)
            return r
        S.price_plan = wrapped
    try:
        _, rows, _ = S.score(spec, data)
    finally:
        S.price_plan = original
    tab = {}
    for r in rows:
        tab.setdefault(r["vendor"], {})[r["scenario"]] = float(r["total_usd"]) if r["covered"] == "yes" else None
    return tab


def positions(tab, ids):
    """scenario id -> {vendor: position}, lowest total first, equal totals share a position."""
    out = {}
    for i in ids:
        got = sorted((t[i], v) for v, t in tab.items() if t.get(i) is not None)
        pos, last, place = {}, None, 0
        for n, (tot, v) in enumerate(got, 1):
            if tot != last:
                place, last = n, tot
            pos[v] = place
        out[i] = pos
    return out


def order(tab, ids, agg="median"):
    """List of (vendor, covered, value) by the variant's order. Products with no coverage are left out."""
    pos = positions(tab, ids)
    lows = {i: min([t[i] for t in tab.values() if t.get(i) is not None] or [None]) for i in ids}
    items = []
    for v, row in tab.items():
        got = {i: row[i] for i in ids if row.get(i) is not None}
        if not got:
            continue
        med = statistics.median(got.values())
        if agg == "median":
            val = med
        elif agg == "mean":
            val = statistics.fmean(got.values())
        elif agg == "cost_index":
            val = math.exp(statistics.fmean(math.log(t / lows[i]) if lows[i] else 0.0 for i, t in got.items()))
        elif agg == "mean_position":
            val = statistics.fmean(pos[i][v] for i in got)
        elif agg == "lowest_three":
            val = -sum(1 for i in got if pos[i][v] <= 3)
        elif agg == "median_only":
            if len(got) * 2 < len(ids):
                continue
            items.append((0, med, med, v.lower(), v, len(got)))
            continue
        else:
            raise ValueError(agg)
        items.append((-len(got), val, med, v.lower(), v, len(got)))
    items.sort()
    return [(x[4], x[5], round(x[1], 4)) for x in items]


def kendall(a, b):
    """Kendall tau-a between two orders, over the products present in both."""
    common = [v for v in a if v in b]
    if len(common) < 2:
        return None
    pa = {v: i for i, v in enumerate(a)}
    pb = {v: i for i, v in enumerate(b)}
    conc = disc = 0
    for i in range(len(common)):
        for j in range(i + 1, len(common)):
            x, y = common[i], common[j]
            s = (pa[x] - pa[y]) * (pb[x] - pb[y])
            conc += s > 0
            disc += s < 0
    n = len(common) * (len(common) - 1) / 2
    return round((conc - disc) / n, 3)


def scale(spec, **factors):
    sp = copy.deepcopy(spec)
    for sc in sp["scenarios"]:
        for k, (mode, x) in factors.items():
            if k not in sc:
                continue
            new = sc[k] + x if mode == "add" else sc[k] * x
            sc[k] = max(1, int(math.ceil(new))) if k in ("admins", "months", "viewers", "documents") else new
    return sp


def variants(spec, data):
    """Yield (id, group, description, spec, data, reject, ids, agg). Order matches spec.robustness."""
    ids = [s["id"] for s in spec["scenarios"]]
    rb = spec["robustness"]
    for vid, agg in (("A1_mean", "mean"), ("A2_cost_index", "cost_index"), ("A3_mean_position", "mean_position"),
                     ("A4_lowest_three_count", "lowest_three"), ("A5_median_only", "median_only")):
        yield vid, "aggregation", rb["aggregation"]["variants"][vid], spec, data, None, ids, agg
    for vid, flag in (("B1_strict_storage", "storage_limit_not_stated"), ("B2_strict_viewers", "viewers_limit_not_stated"),
                      ("B3_strict_documents", "documents_limit_not_stated")):
        yield vid, "rules", rb["rules"]["variants"][vid], spec, data, (lambda fl, flag=flag: flag in fl), ids, "median"
    for vid, keep in (("B4_monthly_only", ("monthly", "one_time")), ("B5_annual_only", ("annual", "one_time"))):
        d = copy.deepcopy(data)
        for v in d["vendors"]:
            v["plans"] = [p for p in v.get("plans", []) if p.get("billing") in keep]
        yield vid, "rules", rb["rules"]["variants"][vid], spec, d, None, ids, "median"
    yield ("B6_no_addons", "rules", rb["rules"]["variants"]["B6_no_addons"], spec, data,
           (lambda fl: any(f.startswith(PAID_EXTRA) for f in fl)), ids, "median")
    for f in S.FEATURES:
        sp = copy.deepcopy(spec)
        for sc in sp["scenarios"]:
            sc["requires"] = [x for x in sc["requires"] if x != f]
        yield "C_drop_" + f, "feature_ablation", "%s not required in any scenario" % LABEL[f], sp, data, None, ids, "median"
    sp = copy.deepcopy(spec)
    for sc in sp["scenarios"]:
        sc["requires"] = list(S.FEATURES)
    yield "C_require_all", "feature_ablation", rb["feature_ablation"]["variants"]["C_require_all"], sp, data, None, ids, "median"
    for sc in spec["scenarios"]:
        yield "D_without_" + sc["id"], "jackknife", "without scenario %s: %s" % (sc["id"], sc["title"]), spec, data, None, [i for i in ids if i != sc["id"]], "median"
    for sec in spec.get("sections", []):
        yield "D_without_" + sec["id"], "jackknife", "without the section %s" % sec["title"], spec, data, None, [i for i in ids if i not in sec["scenarios"]], "median"
    E = rb["scenario_size"]["variants"]
    for vid, fac in (("E_admins_plus_1", {"admins": ("add", 1)}), ("E_admins_x2", {"admins": ("mul", 2)}),
                     ("E_storage_x2", {"storage_gb": ("mul", 2)}), ("E_storage_half", {"storage_gb": ("mul", 0.5)}),
                     ("E_months_x2", {"months": ("mul", 2)}), ("E_months_half", {"months": ("mul", 0.5)}),
                     ("E_viewers_x2", {"viewers": ("mul", 2)}), ("E_documents_x2", {"documents": ("mul", 2)})):
        yield vid, "scenario_size", E[vid], scale(spec, **fac), data, None, ids, "median"
    for vid, m in (("F_fx_plus_10", 1.1), ("F_fx_minus_10", 0.9)):
        d = copy.deepcopy(data)
        d.setdefault("fx", {})["rates"] = {k: v * m for k, v in (d.get("fx", {}).get("rates") or {}).items()}
        yield vid, "exchange_rate", rb["exchange_rate"]["variants"][vid], spec, d, None, ids, "median"


def run(spec, data):
    ids = [s["id"] for s in spec["scenarios"]]
    base_tab = table(spec, data)
    base = order(base_tab, ids)
    base_names = [v for v, _, _ in base]
    full = [v for v, c, _ in base if c == len(ids)]
    base_cells = sum(1 for t in base_tab.values() for x in t.values() if x is not None)
    out = []
    for vid, group, desc, sp, d, reject, vids, agg in variants(spec, data):
        tab = base_tab if (sp is spec and d is data and reject is None) else table(sp, d, reject)
        o = order(tab, vids, agg)
        names = [v for v, _, _ in o]
        out.append({"variant": vid, "group": group, "description": desc, "scenarios": len(vids),
                    "products_with_coverage": len(o), "covered_cells": sum(1 for t in tab.values() for i in vids if t.get(i) is not None),
                    "first_five": names[:5], "first_unchanged": names[:1] == base_names[:1],
                    "first_three_unchanged": names[:3] == base_names[:3], "first_three_same_set": set(names[:3]) == set(base_names[:3]),
                    "positions": {v: (names.index(v) + 1 if v in names else None) for v in full},
                    "kendall_tau": kendall(base_names, names)})
    n = len(out)
    summary = {"variants": n, "first_unchanged": sum(r["first_unchanged"] for r in out),
               "first_three_unchanged": sum(r["first_three_unchanged"] for r in out),
               "first_three_same_set": sum(r["first_three_same_set"] for r in out),
               "position_range": {v: [min(r["positions"][v] or 10 ** 6 for r in out), max((r["positions"][v] or 0) for r in out),
                                      sum(1 for r in out if r["positions"][v] is None)] for v in full},
               "position_counts": {v: {str(k): sum(1 for r in out if r["positions"][v] == k) for k in range(1, 9)} for v in full},
               "median_kendall_tau": statistics.median([r["kendall_tau"] for r in out if r["kendall_tau"] is not None])}
    return {"spec_version": spec["spec_version"], "published_order": [{"vendor": v, "covered": c, "median_total_usd": m} for v, c, m in base],
            "full_coverage_products": full, "published_covered_cells": base_cells, "summary": summary, "variants": out}


def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--data", default=os.path.join(here, "data", "vendors.json"))
    ap.add_argument("--spec", default=os.path.join(here, "benchmark", "spec.json"))
    ap.add_argument("--out", default=os.path.join(here, "results"))
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    data = json.load(open(a.data, encoding="utf-8"))
    rep = run(spec, data)
    with open(os.path.join(a.out, "robustness.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    full = rep["full_coverage_products"]
    with open(os.path.join(a.out, "robustness.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["variant", "group", "description", "scenarios", "products_with_coverage", "covered_cells", "first_five",
                    "first_unchanged", "first_three_unchanged", "kendall_tau"] + ["position_" + v for v in full])
        for r in rep["variants"]:
            w.writerow([r["variant"], r["group"], r["description"], r["scenarios"], r["products_with_coverage"], r["covered_cells"],
                        " > ".join(r["first_five"]), "yes" if r["first_unchanged"] else "no", "yes" if r["first_three_unchanged"] else "no",
                        "" if r["kendall_tau"] is None else r["kendall_tau"]] + [r["positions"][v] or "" for v in full])
    s = rep["summary"]
    print("%d variants: first unchanged in %d, first three unchanged in %d (same set in %d), median tau %s" % (
        s["variants"], s["first_unchanged"], s["first_three_unchanged"], s["first_three_same_set"], s["median_kendall_tau"]))
    for v in full:
        print("  %-12s positions %s" % (v, {k: n for k, n in s["position_counts"][v].items() if n}), "| no coverage in", s["position_range"][v][2])


if __name__ == "__main__":
    main()
