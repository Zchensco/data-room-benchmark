#!/usr/bin/env python3
"""Further scoring methods defined in spec.methods: price score, placement points, head to head record,
capability breadth, benchmark index, priority orders and the weight space.

Deterministic, no network. Reads results/scenario_results.csv and results/vendor_summary.csv (written by score.py),
benchmark/spec.json and data/profile.json. Changes nothing in the main results.

    python3 tools/methods.py [--spec benchmark/spec.json] [--results results] [--profile data/profile.json] [--out results]
"""
import argparse
import csv
import itertools
import json
import math
import os
import statistics
import sys

DIMS = ("coverage", "cost", "capability")
POINTS = ("ratio", "position")          # how a total becomes cost points
SCEN_W = ("scenario", "section")        # equal weight per scenario, or per section
CAP_W = ("item", "group")               # equal weight per profile item, or per group of items
MEANS = ("arithmetic", "geometric")
STEP = 20                                # grid weights are multiples of 1/20
ROC = (11, 5, 2)                         # rank order centroid weights for three dimensions, in eighteenths
DEFAULT = ("ratio", "scenario", "item", "arithmetic")
COMPARED = ("M1_published_order", "M2_price_score", "M3_placement_points", "M4_head_to_head_record", "M6_benchmark_index")


def r6(x):
    return round(x, 6) + 0.0


def mean(xs):
    return math.fsum(xs) / len(xs)


def read_totals(results_dir):
    """vendor -> {scenario id: total in USD, or None when not covered}."""
    tab = {}
    with open(os.path.join(results_dir, "scenario_results.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            tab.setdefault(r["vendor"], {})[r["scenario"]] = float(r["total_usd"]) if r["covered"] == "yes" else None
    return tab


def cost_points(tab, ids, rule):
    """vendor -> {scenario id: points from 0 to 100}, for covered scenarios only."""
    out = {v: {} for v in tab}
    for i in ids:
        got = {v: t[i] for v, t in tab.items() if t.get(i) is not None}
        if not got:
            continue
        if rule == "ratio":
            low = min(got.values())
            above = [x for x in got.values() if x > 0]
            ref = low if low > 0 else (min(above) if above else 0.0)
            for v, x in got.items():
                out[v][i] = 100.0 if x == 0 else 100.0 * ref / x
        elif rule == "position":
            n = len(got)
            for v, x in got.items():
                pos = 1 + sum(1 for y in got.values() if y < x)
                out[v][i] = 100.0 if n == 1 else 100.0 * (n - pos) / (n - 1)
        else:
            raise ValueError(rule)
    return out


def coverage_score(row, ids, sections, weighting):
    if weighting == "scenario":
        return 100.0 * sum(1 for i in ids if row.get(i) is not None) / len(ids)
    return 100.0 * mean([sum(1 for i in sec["scenarios"] if row.get(i) is not None) / len(sec["scenarios"]) for sec in sections])


def cost_score(pts, ids, sections, weighting):
    """Mean of the cost points over covered scenarios; None when nothing is covered."""
    if not pts:
        return None
    if weighting == "scenario":
        return mean([pts[i] for i in ids if i in pts])
    return mean([mean([pts[i] for i in sec["scenarios"] if i in pts]) for sec in sections if any(i in pts for i in sec["scenarios"])])


def capability_score(states, items, groups, weighting):
    yes = {k for k in items if states.get(k) == "yes"}
    if weighting == "item":
        return 100.0 * len(yes) / len(items)
    return 100.0 * mean([sum(1 for k in g if k in yes) / len(g) for g in groups.values()])


def index(scores, w, kind):
    """scores and w in the order coverage, cost, capability. w: non-negative integers, not all zero."""
    if kind == "arithmetic":
        return math.fsum(wi * x for wi, x in zip(w, scores)) / sum(w)
    if any(wi > 0 and x <= 0 for wi, x in zip(w, scores)):
        return 0.0
    return math.exp(math.fsum(wi * math.log(x) for wi, x in zip(w, scores) if wi > 0) / sum(w))


def positions(scores, highest_first=True):
    """name -> position. Scores are compared after rounding to six places; equal scores share the better position."""
    r = {v: r6(s) for v, s in scores.items()}
    if highest_first:
        return {v: 1 + sum(1 for y in r.values() if y > x) for v, x in r.items()}
    return {v: 1 + sum(1 for y in r.values() if y < x) for v, x in r.items()}


def ordered(pos):
    return sorted(pos, key=lambda v: (pos[v], v.lower()))


def placement_points(tab, ids, names):
    pts = {v: 0.0 for v in names}
    for i in ids:
        for v in names:
            x = tab[v].get(i)
            if x is None:
                continue
            for q in names:
                if q == v:
                    continue
                y = tab[q].get(i)
                if y is None or y > x:
                    pts[v] += 1
                elif y == x:
                    pts[v] += 0.5
    return pts


def pair_counts(tab, ids, names):
    """(a, b) -> (scenarios in which a beats b, scenarios in which b beats a), a before b in names."""
    out = {}
    for a, b in itertools.combinations(names, 2):
        wa = wb = 0
        for i in ids:
            x, y = tab[a].get(i), tab[b].get(i)
            if x is None and y is None:
                continue
            if y is None or (x is not None and x < y):
                wa += 1
            elif x is None or y < x:
                wb += 1
        out[(a, b)] = (wa, wb)
    return out


def grid():
    return [(i, j, STEP - i - j) for i in range(STEP + 1) for j in range(STEP + 1 - i)]


def configurations():
    return [(p, s, c, m) for p in POINTS for s in SCEN_W for c in CAP_W for m in MEANS]


def dim_triple(d, cfg):
    p, s, c, _ = cfg
    return (d["coverage"][s], d["cost"]["%s_%s" % (p, s)], d["capability"][c])


def kendall(a, b):
    """Kendall tau-a between two orders, over the names present in both."""
    common = [v for v in a if v in b]
    if len(common) < 2:
        return None
    pa = {v: i for i, v in enumerate(a)}
    pb = {v: i for i, v in enumerate(b)}
    conc = disc = 0
    for i in range(len(common)):
        for j in range(i + 1, len(common)):
            s = (pa[common[i]] - pa[common[j]]) * (pb[common[i]] - pb[common[j]])
            conc += s > 0
            disc += s < 0
    return round((conc - disc) / (len(common) * (len(common) - 1) / 2), 3)


def acceptability(runs, names):
    """runs: list of {name: position}. Share of runs at each position, and the usual summaries."""
    n = len(runs)
    out = {}
    for v in names:
        ps = [r[v] for r in runs]
        counts = {}
        for p in ps:
            counts[p] = counts.get(p, 0) + 1
        out[v] = {"first_share": round(100.0 * counts.get(1, 0) / n, 2), "first_three_share": round(100.0 * sum(c for p, c in counts.items() if p <= 3) / n, 2),
                  "best": min(ps), "worst": max(ps), "median": statistics.median(ps),
                  "position_share": {str(p): round(100.0 * c / n, 2) for p, c in sorted(counts.items())}}
    return out


def run(spec, tab, summary, profile):
    ids = [s["id"] for s in spec["scenarios"]]
    sections = spec["sections"]
    M = spec["methods"]
    groups = M["dimensions"]["capability"]["groups"]
    items = list(spec["profile"]["fields"])
    names = sorted([v for v, t in tab.items() if any(t.get(i) is not None for i in ids)], key=str.lower)
    sub = {v: tab[v] for v in names}
    states = {v: {k: d["profile"][k]["state"] for k in items} for v, d in profile["products"].items()}
    missing = [v for v in names if v not in states]
    if missing:
        raise SystemExit("no profile for indexed products: %s" % missing)

    # dimension scores, every form
    pts = {rule: cost_points(sub, ids, rule) for rule in POINTS}
    dim = {}
    for v in names:
        dim[v] = {"covered": sum(1 for i in ids if sub[v].get(i) is not None),
                  "yes": sum(1 for k in items if states[v][k] == "yes"),
                  "coverage": {w: coverage_score(sub[v], ids, sections, w) for w in SCEN_W},
                  "cost": {"%s_%s" % (rule, w): cost_score(pts[rule][v], ids, sections, w) for rule in POINTS for w in SCEN_W},
                  "capability": {w: capability_score(states[v], items, groups, w) for w in CAP_W}}

    out = {}
    # M1: the main order, read from the published summary
    m1 = [r for r in summary if int(r["covered"]) > 0]
    m1.sort(key=lambda r: int(r["rank"]))
    if sorted(r["vendor"] for r in m1) != sorted(names):
        raise SystemExit("vendor_summary.csv and scenario_results.csv disagree on which products have coverage")
    pos1 = {r["vendor"]: int(r["rank"]) for r in m1}
    out["M1_published_order"] = {"order": [{"vendor": r["vendor"], "position": int(r["rank"]), "covered": int(r["covered"]), "median_total_usd": float(r["median_total_usd"])} for r in m1]}

    # M2: price score
    s2 = {v: math.fsum(pts["ratio"][v].values()) / len(ids) for v in names}
    pos2 = positions(s2)
    out["M2_price_score"] = {"order": [{"vendor": v, "position": pos2[v], "score": r6(s2[v])} for v in ordered(pos2)]}

    # M3: placement points
    pp = placement_points(sub, ids, names)
    top = len(ids) * (len(names) - 1)
    s3 = {v: 100.0 * pp[v] / top for v in names}
    pos3 = positions(s3)
    out["M3_placement_points"] = {"max_points": top, "order": [{"vendor": v, "position": pos3[v], "points": pp[v], "share": r6(s3[v])} for v in ordered(pos3)]}

    # M4: head to head record
    pc = pair_counts(sub, ids, names)
    rec = {v: [0, 0, 0] for v in names}
    for (a, b), (wa, wb) in pc.items():
        if wa > wb:
            rec[a][0] += 1; rec[b][2] += 1
        elif wb > wa:
            rec[b][0] += 1; rec[a][2] += 1
        else:
            rec[a][1] += 1; rec[b][1] += 1
    key4 = {v: (rec[v][0] - rec[v][2], r6(s3[v])) for v in names}
    pos4 = {v: 1 + sum(1 for q in names if key4[q] > key4[v]) for v in names}
    out["M4_head_to_head_record"] = {"order": [{"vendor": v, "position": pos4[v], "ahead": rec[v][0], "level": rec[v][1], "behind": rec[v][2], "net": rec[v][0] - rec[v][2]} for v in ordered(pos4)],
                                     "pairs": [{"a": a, "b": b, "a_beats_b": wa, "b_beats_a": wb} for (a, b), (wa, wb) in sorted(pc.items(), key=lambda kv: (kv[0][0].lower(), kv[0][1].lower()))]}

    # M5: capability breadth, every product
    s5, cnt = {}, {}
    for v, st in states.items():
        cnt[v] = {s: sum(1 for k in items if st[k] == s) for s in ("yes", "no", "not_stated")}
        s5[v] = capability_score(st, items, groups, "item")
    pos5 = positions(s5)
    out["M5_capability_breadth"] = {"items": len(items), "order": [{"vendor": v, "position": pos5[v], "yes": cnt[v]["yes"], "no": cnt[v]["no"], "not_stated": cnt[v]["not_stated"],
                                                                    "score": r6(s5[v]), "indexed": v in names} for v in ordered(pos5)]}

    # M6: benchmark index, default form
    s6 = {v: index(dim_triple(dim[v], DEFAULT), (1, 1, 1), "arithmetic") for v in names}
    pos6 = positions(s6)
    out["M6_benchmark_index"] = {"configuration": dict(zip(("cost_points", "scenario_weights", "capability_weights", "mean"), DEFAULT)), "weights": {d: "1/3" for d in DIMS},
                                 "order": [{"vendor": v, "position": pos6[v], "index": r6(s6[v]), "coverage": r6(dim_triple(dim[v], DEFAULT)[0]),
                                            "cost": r6(dim_triple(dim[v], DEFAULT)[1]), "capability": r6(dim_triple(dim[v], DEFAULT)[2])} for v in ordered(pos6)]}

    # the six priority orders, default form
    prio = []
    for perm in itertools.permutations(DIMS):
        w = tuple(ROC[perm.index(d)] for d in DIMS)
        sc = {v: index(dim_triple(dim[v], DEFAULT), w, "arithmetic") for v in names}
        p = positions(sc)
        prio.append({"priority": list(perm), "weights_eighteenths": dict(zip(DIMS, w)), "order": ordered(p), "positions": p, "index": {v: r6(sc[v]) for v in names}})

    # weight space: sixteen configurations times the grid
    G, runs, rows, by_cfg, default_runs, default_grid = grid(), [], [], [], [], []
    for cfg in configurations():
        triples = {v: dim_triple(dim[v], cfg) for v in names}
        eq = positions({v: index(triples[v], (1, 1, 1), cfg[3]) for v in names})
        by_cfg.append({"cost_points": cfg[0], "scenario_weights": cfg[1], "capability_weights": cfg[2], "mean": cfg[3], "order_at_equal_weights": ordered(eq), "positions_at_equal_weights": eq})
        for w in G:
            p = positions({v: index(triples[v], w, cfg[3]) for v in names})
            runs.append(p)
            rows.append((cfg, w, p))
            if cfg == DEFAULT:
                default_runs.append(p)
                o = ordered(p)
                default_grid.append({"w": list(w), "first": [v for v in o if p[v] == 1], "first_three": o[:3]})
    central = {}
    for v in names:
        at = [g["w"] for g in default_grid if v in g["first"]]
        if at:
            central[v] = {"weight_sets": len(at), **{d: round(mean([w[k] for w in at]) / STEP, 4) for k, d in enumerate(DIMS)}}
    space = {"variants": len(runs), "grid_size": len(G), "configurations": by_cfg, "all": acceptability(runs, names),
             "default_configuration": acceptability(default_runs, names), "central_weights": central, "default_grid": default_grid}

    # agreement between methods
    orders = {"M1_published_order": [r["vendor"] for r in m1], "M2_price_score": ordered(pos2), "M3_placement_points": ordered(pos3),
              "M4_head_to_head_record": ordered(pos4), "M5_capability_breadth": ordered(pos5), "M6_benchmark_index": ordered(pos6)}
    mids = list(orders)
    tau = {"%s|%s" % (a, b): kendall(orders[a], orders[b]) for a, b in itertools.combinations(mids, 2)}

    allpos = {"M1_published_order": pos1, "M2_price_score": pos2, "M3_placement_points": pos3, "M4_head_to_head_record": pos4, "M6_benchmark_index": pos6}
    per = {v: {"positions": {m: allpos[m][v] for m in COMPARED}, "capability_position": pos5[v],
               "best": min(allpos[m][v] for m in COMPARED), "worst": max(allpos[m][v] for m in COMPARED)} for v in names}
    firsts = {m: [v for v in names if allpos[m][v] == 1] for m in COMPARED}
    three = {m: sorted(orders[m][:3]) for m in COMPARED}
    summary_out = {"indexed_products": len(names), "all_products": len(states), "orders_compared": list(COMPARED), "first": firsts,
                   "first_three": {m: orders[m][:3] for m in COMPARED},
                   "same_first_in": max(sum(1 for m in COMPARED if v in firsts[m]) for v in names),
                   "same_first_three_in_all": all(three[m] == three[COMPARED[0]] for m in COMPARED),
                   "lowest_tau": min(t for t in tau.values() if t is not None), "median_tau_between_indexed_orders": statistics.median(
                       [tau["%s|%s" % (a, b)] for a, b in itertools.combinations(COMPARED, 2)])}

    not_indexed = sorted([v for v in states if v not in names], key=str.lower)
    return {"spec_version": spec["spec_version"], "read_date": profile.get("read_date"), "scenarios": len(ids), "indexed_products": names, "not_indexed": not_indexed,
            "dimension_scores": {v: {"covered": dim[v]["covered"], "yes": dim[v]["yes"], "coverage": {k: r6(x) for k, x in dim[v]["coverage"].items()},
                                     "cost": {k: r6(x) for k, x in dim[v]["cost"].items()}, "capability": {k: r6(x) for k, x in dim[v]["capability"].items()}} for v in names},
            "methods": out, "priority_orders": prio, "weight_space": space, "agreement": {"methods": mids, "tau": tau}, "by_product": per, "summary": summary_out}, rows, names


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=os.path.join(here, "benchmark", "spec.json"))
    ap.add_argument("--results", default=os.path.join(here, "results"))
    ap.add_argument("--profile", default=os.path.join(here, "data", "profile.json"))
    ap.add_argument("--out", default=os.path.join(here, "results"))
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    if "methods" not in spec:
        raise SystemExit("this spec defines no further methods")
    runj = json.load(open(os.path.join(a.results, "run.json"), encoding="utf-8"))
    if runj["spec_version"] != spec["spec_version"]:
        raise SystemExit("results were computed under spec %s; run tools/score.py first" % runj["spec_version"])
    profile = json.load(open(a.profile, encoding="utf-8"))
    tab = read_totals(a.results)
    with open(os.path.join(a.results, "vendor_summary.csv"), encoding="utf-8") as f:
        summary = list(csv.DictReader(f))
    rep, rows, names = run(spec, tab, summary, profile)

    with open(os.path.join(a.out, "methods.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    M, D = rep["methods"], rep["dimension_scores"]
    by = {m: {r["vendor"]: r for r in M[m]["order"]} for m in M}
    with open(os.path.join(a.out, "method_orders.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["vendor", "indexed", "published_order_position", "price_score_position", "price_score", "placement_points_position", "placement_points", "placement_points_share",
                    "head_to_head_position", "pairs_ahead", "pairs_level", "pairs_behind", "capability_breadth_position", "capabilities_stated_yes", "capabilities_stated_no",
                    "capabilities_not_stated", "capability_score", "benchmark_index_position", "benchmark_index", "best_position", "worst_position"])
        for v in [r["vendor"] for r in M["M1_published_order"]["order"]] + rep["not_indexed"]:
            c = by["M5_capability_breadth"][v]
            if v in D:
                b = rep["by_product"][v]
                w.writerow([v, "yes", by["M1_published_order"][v]["position"], by["M2_price_score"][v]["position"], "%.2f" % by["M2_price_score"][v]["score"],
                            by["M3_placement_points"][v]["position"], "%g" % by["M3_placement_points"][v]["points"], "%.2f" % by["M3_placement_points"][v]["share"],
                            by["M4_head_to_head_record"][v]["position"], by["M4_head_to_head_record"][v]["ahead"], by["M4_head_to_head_record"][v]["level"], by["M4_head_to_head_record"][v]["behind"],
                            c["position"], c["yes"], c["no"], c["not_stated"], "%.2f" % c["score"], by["M6_benchmark_index"][v]["position"], "%.2f" % by["M6_benchmark_index"][v]["index"], b["best"], b["worst"]])
            else:
                w.writerow([v, "no"] + [""] * 10 + [c["position"], c["yes"], c["no"], c["not_stated"], "%.2f" % c["score"], "", "", "", ""])
    with open(os.path.join(a.out, "dimension_scores.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["vendor", "scenarios_covered", "capabilities_stated_yes", "coverage_scenario_weighted", "coverage_section_weighted", "cost_ratio_scenario_weighted", "cost_ratio_section_weighted",
                    "cost_position_scenario_weighted", "cost_position_section_weighted", "capability_item_weighted", "capability_group_weighted"])
        for v in names:
            d = D[v]
            w.writerow([v, d["covered"], d["yes"]] + ["%.6f" % x for x in (d["coverage"]["scenario"], d["coverage"]["section"], d["cost"]["ratio_scenario"], d["cost"]["ratio_section"],
                                                                              d["cost"]["position_scenario"], d["cost"]["position_section"], d["capability"]["item"], d["capability"]["group"])])
    with open(os.path.join(a.out, "weight_space.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cost_points", "scenario_weights", "capability_weights", "mean", "weight_coverage", "weight_cost", "weight_capability"] + ["position_" + v for v in names])
        for cfg, wt, p in rows:
            w.writerow(list(cfg) + ["%.2f" % (x / STEP) for x in wt] + [p[v] for v in names])

    s = rep["summary"]
    print("%d indexed products of %d; %d variants in the weight space" % (s["indexed_products"], s["all_products"], rep["weight_space"]["variants"]))
    for m in COMPARED:
        print("  %-24s first three: %s" % (m, ", ".join(s["first_three"][m])))
    print("  %-24s first three: %s" % ("M5_capability_breadth", ", ".join(r["vendor"] for r in M["M5_capability_breadth"]["order"][:3])))
    print("  lowest tau between two methods %s; median tau between the five indexed orders %s" % (s["lowest_tau"], s["median_tau_between_indexed_orders"]))


if __name__ == "__main__":
    main()
