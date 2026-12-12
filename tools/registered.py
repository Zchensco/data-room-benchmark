#!/usr/bin/env python3
"""The registered methods of spec.methods.registered: M7 worst case, M8 rank intervals, M9 disclosure rate, M10 team growth.

The rule of each method was published and saved in a public web archive before this program was run on the published data
(benchmark/registrations.json is the record). Deterministic, no network. Reads benchmark/spec.json, data/vendors.json,
data/profile.json and the results written by score.py, robustness.py and methods.py. Changes none of them.

    python3 tools/registered.py [--root .]

The guard: on the published data the program stops before the time in spec.methods.registered.procedure.run_not_before, and
when benchmark/registrations.json lists no archived copy of the spec. On a directory made by tools/blind.py it runs at any time.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import methods as MT  # noqa: E402
import robustness as RB  # noqa: E402
import score as S  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKER = "BLINDED"
DISCARD = 64                 # outputs of the generator thrown away before the first draw
PERMILLE = (25, 500, 975)    # the 2.5th, 50th and 97.5th percentile
LIMITS = ("seats", "storage", "viewers")
KEYS = ("M7_worst_case", "M8_rank_intervals", "M9_disclosure_rate", "M10_team_growth")


def r6(x):
    """Six decimal places, a half rounded up. Written with plain arithmetic so that registered.js gives the same number."""
    return math.floor(x * 1e6 + 0.5) / 1e6


def cents(x):
    return int(math.floor(x * 100 + 0.5))


def shared_positions(keys):
    """name -> position. keys: name -> a value where smaller is better. Equal keys share the better position."""
    return {v: 1 + sum(1 for q in keys.values() if q < k) for v, k in keys.items()}


def ordered(pos):
    return sorted(pos, key=lambda v: (pos[v], v.lower()))


def indexed_names(tab, ids):
    return sorted([v for v, t in tab.items() if any(t.get(i) is not None for i in ids)], key=str.lower)


# ---- M7: worst case ------------------------------------------------------------------------------------------------

def worst_case(tab, ids, sections, names):
    sub = {v: tab[v] for v in names}
    pts = MT.cost_points(sub, ids, "ratio")
    low = {}
    for i in ids:
        got = [sub[v][i] for v in names if sub[v].get(i) is not None]
        if got:
            low[i] = min(got)
    scopes = [("all", "The whole benchmark", list(ids))] + [(sec["id"], sec["title"], [i for i in ids if i in set(sec["scenarios"])]) for sec in sections]
    out = []
    for sid, title, sids in scopes:
        score, rows, rest = {}, {}, []
        for v in names:
            cov = [i for i in sids if sub[v].get(i) is not None]
            p = {i: r6(pts[v][i]) for i in cov}
            worst = min(p.values()) if p else None
            at = next((i for i in cov if p[i] == worst), None)
            if len(cov) == len(sids) and sids:
                gaps = {i: cents(sub[v][i]) - cents(low[i]) for i in sids}
                big = max(gaps.values())
                score[v] = worst
                rows[v] = {"vendor": v, "score": worst, "scenario": at, "largest_gap_usd": big / 100.0, "gap_scenario": next(i for i in sids if gaps[i] == big)}
            else:
                rest.append({"vendor": v, "covered": len(cov), "of": len(sids), "lowest_points": worst, "scenario": at})
        pos = shared_positions({v: -s for v, s in score.items()})
        out.append({"id": sid, "title": title, "scenarios": len(sids),
                    "eligible": [dict(rows[v], position=pos[v]) for v in ordered(pos)],
                    "not_eligible": sorted(rest, key=lambda r: (-r["covered"], r["vendor"].lower()))})
    return {"scopes": out}


# ---- M8: rank intervals ---------------------------------------------------------------------------------------------

def xorshift32(seed):
    """Marsaglia's 32-bit xorshift with the shifts 13, 17 and 5."""
    x = seed & 0xFFFFFFFF
    if x == 0:
        raise ValueError("the seed of an xorshift generator cannot be 0")
    while True:
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        yield x


def draw_resamples(seed, n, resamples):
    """resamples lists of n scenario indexes, drawn one after another from the same stream."""
    g = xorshift32(seed)
    for _ in range(DISCARD):
        next(g)
    return [[(next(g) * n) >> 32 for _ in range(n)] for _ in range(resamples)]


def percentile_place(permille, n):
    """The place, counting from 1, of the percentile in n sorted values: ceil(p times n over 100)."""
    return max(1, -(-permille * n // 1000))


class Resampler:
    """Positions of the indexed products under the main rule and under the default index, for a resample given as the number
    of times each scenario was drawn."""

    def __init__(self, tab, ids, names, cap):
        self.names, self.n = list(names), len(ids)
        pts = MT.cost_points({v: tab[v] for v in names}, ids, "ratio")
        self.cents = {v: [None if tab[v].get(i) is None else cents(tab[v][i]) for i in ids] for v in names}
        self.pts = {v: [pts[v].get(i) for i in ids] for v in names}
        self.by_total = {v: sorted((c, k) for k, c in enumerate(self.cents[v]) if c is not None) for v in names}
        self.cap = {v: cap[v] for v in names}

    def scores(self, m):
        """name -> (drawn scenarios covered, twice the median total in cents, index), the last two None with no coverage."""
        out = {}
        for v in self.names:
            cv, pv, cnt, s = self.cents[v], self.pts[v], 0, 0.0
            for k in range(self.n):
                if m[k] and cv[k] is not None:
                    cnt += m[k]
                    s = s + m[k] * pv[k]
            if not cnt:
                out[v] = (0, None, None)
                continue
            lo, hi, acc, a, b = (cnt + 1) // 2, cnt // 2 + 1, 0, None, None
            for c, k in self.by_total[v]:
                if not m[k]:
                    continue
                acc += m[k]
                if a is None and acc >= lo:
                    a = c
                if acc >= hi:
                    b = c
                    break
            out[v] = (cnt, a + b, r6((100.0 * cnt / self.n + s / cnt + self.cap[v]) / 3.0))
        return out

    def positions(self, m):
        sc = self.scores(m)
        main = shared_positions({v: (-c, med if c else 0) for v, (c, med, _) in sc.items()})
        with_cov = sum(1 for c, _, _ in sc.values() if c)
        idx = {v: (1 + sum(1 for q, (cq, _, xq) in sc.items() if cq and xq > x)) if c else with_cov + 1 for v, (c, _, x) in sc.items()}
        return main, idx, sc


def rank_intervals(tab, ids, names, cap, resamples, seed):
    rs = Resampler(tab, ids, names, cap)
    n = len(ids)
    draws = draw_resamples(seed, n, resamples)
    digest = hashlib.sha256()
    counts = {"main": {v: {} for v in names}, "index": {v: {} for v in names}}
    for d in draws:
        digest.update((",".join(str(k) for k in d) + "\n").encode("ascii"))
        m = [0] * n
        for k in d:
            m[k] += 1
        main, idx, _ = rs.positions(m)
        for key, pos in (("main", main), ("index", idx)):
            for v in names:
                counts[key][v][pos[v]] = counts[key][v].get(pos[v], 0) + 1
    ident_main, ident_idx, ident_sc = rs.positions([1] * n)
    places = [percentile_place(p, resamples) for p in PERMILLE]

    def summary(cnt, ident):
        out = {}
        for v in names:
            seq = sorted(cnt[v].items())
            got, acc, j = [], 0, 0
            for pos, c in seq:
                acc += c
                while j < len(places) and acc >= places[j]:
                    got.append(pos)
                    j += 1
            out[v] = {"first": cnt[v].get(1, 0), "first_three": sum(c for p, c in seq if p <= 3),
                      "first_share": round(100.0 * cnt[v].get(1, 0) / resamples, 2), "first_three_share": round(100.0 * sum(c for p, c in seq if p <= 3) / resamples, 2),
                      "low": got[0], "median": got[1], "high": got[2], "best": seq[0][0], "worst": seq[-1][0], "published": ident[v], "counts": {str(p): c for p, c in seq}}
        return out

    return {"resamples": resamples, "seed": seed, "discarded": DISCARD, "scenarios_drawn": n, "percentile_places": places,
            "draws_sha256": digest.hexdigest(), "first_resample": [ids[k] for k in draws[0]] if draws else [],
            "main": summary(counts["main"], ident_main), "index": summary(counts["index"], ident_idx),
            "identity": {v: {"covered": ident_sc[v][0], "median_total_usd": None if ident_sc[v][1] is None else ident_sc[v][1] / 200.0, "index": ident_sc[v][2]} for v in names}}


# ---- M9: disclosure rate -------------------------------------------------------------------------------------------

def is_unlimited(x):
    return isinstance(x, str) and x.strip().lower() == "unlimited"


def answered(plan, features):
    """question -> True when the data records an answer taken from the vendor's pages."""
    feats = plan.get("features") or {}
    a = {"price": not (plan.get("sales_required") or S.num(plan.get("price")) is None or not plan.get("price_verified", True))}
    for f in features:
        a[f] = (feats.get(f) or {}).get("state", "not_stated") in ("yes", "addon", "no")
    inc = plan.get("seats_included")
    a["seats"] = plan.get("price_basis", "per_plan") == "per_seat" or S.num(inc) is not None or is_unlimited(inc)
    a["storage"] = S.num(plan.get("storage_gb")) is not None or is_unlimited(plan.get("storage_gb")) or S.num(plan.get("storage_gb_per_seat")) is not None
    a["viewers"] = S.num(plan.get("max_viewers")) is not None or is_unlimited(plan.get("max_viewers"))
    return a


def disclosure(data, features, states, items):
    questions = ["price"] + list(features) + list(LIMITS)
    rated, rest, beside, score = {}, [], {}, {}
    by_q = {q: [0, 0] for q in questions}
    for v in sorted(data["vendors"], key=lambda x: x["vendor"].lower()):
        if not v.get("in_scope", True):
            continue
        name, plans, not_read = v["vendor"], v.get("plans") or [], v.get("price_state") == "not_read"
        st = states.get(name) or {}
        beside[name] = {"profile_items_stated": sum(1 for k in items if st.get(k) in ("yes", "no")), "profile_items": len(items),
                        "price_published": "not_read" if not_read else ("yes" if any(answered(p, features)["price"] for p in plans) else "no")}
        if not_read:
            rest.append({"vendor": name, "reason": "not_read"})
            continue
        if not plans:
            rest.append({"vendor": name, "reason": "no_plans"})
            continue
        got = {q: 0 for q in questions}
        for p in plans:
            for q, yes in answered(p, features).items():
                got[q] += 1 if yes else 0
        for q in questions:
            by_q[q][0] += got[q]
            by_q[q][1] += len(plans)
        total, asked = sum(got.values()), len(questions) * len(plans)
        score[name] = r6(100.0 * total / asked)
        rated[name] = {"vendor": name, "rate": score[name], "plans": len(plans), "answered": total, "asked": asked, "price": got["price"],
                       "features": sum(got[f] for f in features), "limits": sum(got[q] for q in LIMITS), "by_question": got}
    pos = shared_positions({v: -s for v, s in score.items()})
    return {"questions_per_plan": len(questions), "questions": questions, "rated": [dict(rated[v], position=pos[v]) for v in ordered(pos)],
            "not_rated": rest, "beside": beside, "by_question": {q: {"answered": a, "asked": n} for q, (a, n) in by_q.items()}}


# ---- M10: team growth ----------------------------------------------------------------------------------------------

def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def main_rule_positions(tab, ids, names):
    """Positions by the main rule with shared places, and each product's (covered, median)."""
    key, info = {}, {}
    for v in names:
        got = sorted(cents(tab[v][i]) for i in ids if tab[v].get(i) is not None)
        n = len(got)
        twice = (got[n // 2] * 2 if n % 2 else got[n // 2 - 1] + got[n // 2]) if n else 0
        key[v] = (-n, twice)
        info[v] = (n, twice / 200.0 if n else None)
    return shared_positions(key), info


def team_growth(spec, data, names, base, ids, sizes):
    base_pos, base_info = main_rule_positions(base, ids, names)
    out = {"sizes": list(sizes), "published": [{"vendor": v, "position": base_pos[v], "covered": base_info[v][0], "median_total_usd": base_info[v][1]} for v in ordered(base_pos)],
           "orders": {}, "totals": {}, "products_with_coverage": {}, "covered_only_at_larger_size": {}}
    for k in sizes:
        tab = RB.table(RB.scale(spec, admins=("mul", k)), data)
        pos, info = main_rule_positions(tab, ids, names)
        rows = {}
        for v in names:
            both = [i for i in ids if base[v].get(i) is not None and tab[v].get(i) is not None]
            ratios = [tab[v][i] / base[v][i] for i in both if base[v][i] > 0]
            rows[v] = {"vendor": v, "position": pos[v], "covered": info[v][0], "median_total_usd": info[v][1],
                       "lost": sum(1 for i in ids if base[v].get(i) is not None and tab[v].get(i) is None),
                       "gained": sum(1 for i in ids if base[v].get(i) is None and tab[v].get(i) is not None),
                       "growth_factor": r6(median(ratios)) if ratios else None, "growth_scenarios": len(ratios),
                       "free_still_free": sum(1 for i in both if base[v][i] == 0 and tab[v][i] == 0),
                       "free_now_paid": sum(1 for i in both if base[v][i] == 0 and tab[v][i] > 0),
                       "published_position": base_pos[v]}
        out["orders"][str(k)] = [rows[v] for v in ordered(pos)]
        out["totals"][str(k)] = {v: [tab[v].get(i) for i in ids] for v in names}
        out["products_with_coverage"][str(k)] = sum(1 for t in tab.values() if any(t.get(i) is not None for i in ids))
        out["covered_only_at_larger_size"][str(k)] = sorted([v for v, t in tab.items() if v not in names and any(t.get(i) is not None for i in ids)], key=str.lower)
    return out


# ---- the run -------------------------------------------------------------------------------------------------------

def same_direction(names, published, mine):
    """True when every two products that differ on the published key stand the same way round in mine. Keys: smaller is better."""
    names = list(names)
    return all((published[a] < published[b]) == (mine[a] < mine[b]) for i, a in enumerate(names) for b in names[i + 1:] if published[a] != published[b])


def run(spec, data, profile, tab, main_rows, robustness=None, published_index=None, blinded=False):
    """main_rows: the indexed products in the published order, each with vendor, covered and median_total_usd (results/vendor_summary.csv).
    robustness: results/robustness.json. published_index: the M6 order of results/methods.json."""
    reg = spec["methods"]["registered"]
    ids = [s["id"] for s in spec["scenarios"]]
    sections = spec["sections"]
    items = list(spec["profile"]["fields"])
    features = list(spec["features"])
    main_order = [r["vendor"] for r in main_rows]
    names = indexed_names(tab, ids)
    if sorted(names) != sorted(main_order):
        raise SystemExit("the published order and scenario_results.csv disagree on which products have coverage")
    states = {v: {k: d["profile"][k]["state"] for k in items} for v, d in profile["products"].items()}
    missing = [v for v in names if v not in states]
    if missing:
        raise SystemExit("no profile for indexed products: %s" % missing)
    cap = {v: 100.0 * sum(1 for k in items if states[v][k] == "yes") / len(items) for v in names}
    m8, m10 = reg["methods"]["M8_rank_intervals"], reg["methods"]["M10_team_growth"]

    out = {"M7_worst_case": worst_case(tab, ids, sections, names),
           "M8_rank_intervals": rank_intervals(tab, ids, names, cap, int(m8["resamples"]), int(m8["seed"])),
           "M9_disclosure_rate": disclosure(data, features, states, items),
           "M10_team_growth": team_growth(spec, data, names, tab, ids, [int(k) for k in m10["sizes"]])}

    # agreement with the main order
    g, d9 = out["M10_team_growth"], out["M9_disclosure_rate"]
    tau = {"M1_published_order|M10_team_growth_x%d" % k: MT.kendall(main_order, [r["vendor"] for r in g["orders"][str(k)]]) for k in g["sizes"]}
    tau["M1_published_order|M9_disclosure_rate"] = MT.kendall(main_order, [r["vendor"] for r in d9["rated"]])

    # checks against numbers that were already published
    # (the published summary rounds a median to the cent and breaks ties by name; the comparison allows for both)
    r8 = out["M8_rank_intervals"]
    pub = {r["vendor"]: (-int(r["covered"]), float(r["median_total_usd"])) for r in main_rows}
    checks = {"identity_resample_gives_the_published_order": (
        all(r8["identity"][v]["covered"] == -pub[v][0] and abs(r8["identity"][v]["median_total_usd"] - pub[v][1]) < 0.0051 for v in names) and
        same_direction(names, pub, {v: r8["main"][v]["published"] for v in names}))}
    if published_index is not None:
        want = {r["vendor"]: r for r in published_index}
        checks["identity_resample_gives_the_published_index"] = (
            sorted(want) == sorted(names) and all(abs(want[v]["index"] - r8["identity"][v]["index"]) < 2e-6 for v in names) and
            same_direction([v for v in names], {v: -round(want[v]["index"], 5) for v in names}, {v: r8["index"][v]["published"] for v in names}))
    if robustness is not None and 2 in g["sizes"]:
        e = next((r for r in robustness["variants"] if r["variant"] == "E_admins_x2"), None)
        if e is not None:
            mine = [r["vendor"] for r in g["orders"]["2"] if r["covered"]]
            checks["team_x2_agrees_with_stability_report"] = g["products_with_coverage"]["2"] == e["products_with_coverage"] and mine[:5] == e["first_five"]
    return {"spec_version": spec["spec_version"], "blinded": bool(blinded), "registered_on": reg["procedure"]["registered_on"], "run_not_before": reg["procedure"]["run_not_before"],
            "rules_sha256": rules_sha256(spec), "read_date": profile.get("read_date"), "scenarios": len(ids), "indexed_products": names,
            "published_order": list(main_order), "not_indexed": sorted([v for v in states if v not in names], key=str.lower),
            "methods": out, "agreement": {"tau": tau}, "checks": checks}


def write(rep, out_dir):
    with open(os.path.join(out_dir, "registered.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    M = rep["methods"]
    wc = {s["id"]: s for s in M["M7_worst_case"]["scopes"]}
    el = {sid: {r["vendor"]: r for r in s["eligible"]} for sid, s in wc.items()}
    ne = {sid: {r["vendor"]: r for r in s["not_eligible"]} for sid, s in wc.items()}
    r8, d9, g = M["M8_rank_intervals"], M["M9_disclosure_rate"], M["M10_team_growth"]
    rated = {r["vendor"]: r for r in d9["rated"]}
    why = {r["vendor"]: r["reason"] for r in d9["not_rated"]}
    grow = {k: {r["vendor"]: r for r in rows} for k, rows in g["orders"].items()}
    sect = [sid for sid in wc if sid != "all"]
    head = ["vendor", "indexed", "published_order_position", "worst_case_position", "worst_case_score", "worst_case_scenario", "worst_case_largest_gap_usd",
            "worst_case_gap_scenario", "worst_case_scenarios_covered"] + ["worst_case_%s" % s for s in sect] + [
        "rank_main_first_share", "rank_main_first_three_share", "rank_main_low", "rank_main_median", "rank_main_high",
        "rank_index_first_share", "rank_index_first_three_share", "rank_index_low", "rank_index_median", "rank_index_high",
        "disclosure_rated", "disclosure_position", "disclosure_rate", "plans", "questions_answered", "questions_asked", "price_answered", "features_answered", "limits_answered",
        "profile_items_stated", "price_published"]
    for k in g["sizes"]:
        head += ["team_x%d_position" % k, "team_x%d_scenarios_covered" % k, "team_x%d_scenarios_lost" % k, "team_x%d_median_total_usd" % k, "team_x%d_growth_factor" % k]
    pub = {v: i + 1 for i, v in enumerate(rep["published_order"])}

    def num(x, fmt="%.2f"):
        return "" if x is None else fmt % x
    with open(os.path.join(out_dir, "registered.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        for v in rep["published_order"] + rep["not_indexed"]:
            ix = v in pub
            row = [v, "yes" if ix else "no", pub.get(v, "")]
            if ix:
                e, n_ = el["all"].get(v), ne["all"].get(v)
                row += [e["position"], num(e["score"]), e["scenario"], num(e["largest_gap_usd"]), e["gap_scenario"], wc["all"]["scenarios"]] if e else ["", "", "", "", "", n_["covered"]]
                row += [num(el[s][v]["score"]) if v in el[s] else "" for s in sect]
                for key in ("main", "index"):
                    x = r8[key][v]
                    row += [num(x["first_share"]), num(x["first_three_share"]), x["low"], x["median"], x["high"]]
            else:
                row += [""] * (6 + len(sect) + 10)
            b = d9["beside"].get(v, {})
            if v in rated:
                r = rated[v]
                row += ["yes", r["position"], num(r["rate"]), r["plans"], r["answered"], r["asked"], r["price"], r["features"], r["limits"]]
            else:
                row += [why.get(v, "no"), "", "", "", "", "", "", "", ""]
            row += [b.get("profile_items_stated", ""), b.get("price_published", "")]
            for k in g["sizes"]:
                x = grow[str(k)].get(v)
                row += [x["position"], x["covered"], x["lost"], num(x["median_total_usd"]), num(x["growth_factor"], "%.4f")] if x else ["", "", "", "", ""]
            w.writerow(row)


# ---- the guard and the command line --------------------------------------------------------------------------------

def file_sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def rules_sha256(spec):
    """Hash of the registered block alone, so a later spec version that leaves the rules unchanged can be recognised."""
    return hashlib.sha256(json.dumps(spec["methods"]["registered"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def code_expected(r):
    """The hash each registered code file should have: the registered one, or the one of the latest amendment on record."""
    want = dict(r.get("code_sha256", {}))
    for a in r.get("amendments", []):
        want.update(a["files"])
    return want


def not_before(spec):
    return datetime.datetime.strptime(spec["methods"]["registered"]["procedure"]["run_not_before"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def guard(root, spec, now=None):
    """Stop unless the registered methods may be run on the data in root. Returns the registration that allows it."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    t0 = not_before(spec)
    if now < t0:
        raise SystemExit("registered methods: not to be run on the published data before %s (it is %s). tools/blind.py makes a blinded copy to try the code on." % (
            t0.strftime("%Y-%m-%d %H:%M UTC"), now.strftime("%Y-%m-%d %H:%M UTC")))
    path = os.path.join(root, "benchmark", "registrations.json")
    if not os.path.exists(path):
        raise SystemExit("registered methods: benchmark/registrations.json is missing, so no archived copy of the spec is on record")
    rec = json.load(open(path, encoding="utf-8"))
    sha, rsha = file_sha256(os.path.join(root, "benchmark", "spec.json")), rules_sha256(spec)
    for r in rec.get("registrations", []):
        if r.get("rules_sha256") != rsha:
            continue
        if not any(a.get("what") == "spec" and a.get("archive_url") and a.get("sha256") == r.get("spec_sha256") for a in r.get("archived", [])):
            continue
        if r.get("spec_version") == spec["spec_version"] and r.get("spec_sha256") != sha:
            raise SystemExit("registered methods: benchmark/spec.json is not the file that was registered as version %s" % spec["spec_version"])
        if not r.get("run"):
            # the first run is made with the code that was registered. A change before it is recorded with its reason (tools/registrations.py amend)
            for f, h in sorted(code_expected(r).items()):
                fp = os.path.join(HERE, f)
                if not os.path.exists(fp) or file_sha256(fp) != h:
                    raise SystemExit("registered methods: %s is not the file that was registered, and no amendment records the change" % f)
        return r
    raise SystemExit("registered methods: benchmark/registrations.json lists no archived copy of a spec with these rules")


def load_spec(root):
    spec = json.load(open(os.path.join(root, "benchmark", "spec.json"), encoding="utf-8"))
    if "registered" not in spec.get("methods", {}):
        raise SystemExit("this spec registers no methods")
    return spec


def load(root, spec):
    res = os.path.join(root, "results")
    runj = json.load(open(os.path.join(res, "run.json"), encoding="utf-8"))
    if runj["spec_version"] != spec["spec_version"]:
        raise SystemExit("results were computed under spec %s; run tools/score.py first" % runj["spec_version"])
    data = json.load(open(os.path.join(root, "data", "vendors.json"), encoding="utf-8"))
    profile = json.load(open(os.path.join(root, "data", "profile.json"), encoding="utf-8"))
    tab = MT.read_totals(res)
    with open(os.path.join(res, "vendor_summary.csv"), encoding="utf-8") as f:
        summary = [r for r in csv.DictReader(f) if int(r["covered"]) > 0]
    summary.sort(key=lambda r: int(r["rank"]))
    summary = [{"vendor": r["vendor"], "covered": int(r["covered"]), "median_total_usd": float(r["median_total_usd"])} for r in summary]
    rb = json.load(open(os.path.join(res, "robustness.json"), encoding="utf-8")) if os.path.exists(os.path.join(res, "robustness.json")) else None
    mj = json.load(open(os.path.join(res, "methods.json"), encoding="utf-8")) if os.path.exists(os.path.join(res, "methods.json")) else None
    return data, profile, tab, summary, rb, (mj["methods"]["M6_benchmark_index"]["order"] if mj else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=HERE, help="the benchmark directory, or a blinded copy made by tools/blind.py")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    blinded = os.path.exists(os.path.join(root, MARKER))
    if blinded and os.path.samefile(root, HERE):
        raise SystemExit("registered methods: this is the benchmark's own directory and it carries a %s marker. A blinded copy is a separate directory made by tools/blind.py." % MARKER)
    spec = load_spec(root)
    if not blinded:
        guard(root, spec)          # before any published result is read
    data, profile, tab, main_rows, rb, m6 = load(root, spec)
    rep = run(spec, data, profile, tab, main_rows, rb, m6, blinded)
    write(rep, os.path.join(root, "results"))
    M = rep["methods"]
    print("%s%d indexed products; M7 %d scopes; M8 %d resamples; M9 %d rated, %d not rated; M10 sizes %s" % (
        "BLINDED COPY, says nothing about any product. " if blinded else "", len(rep["indexed_products"]), len(M["M7_worst_case"]["scopes"]), M["M8_rank_intervals"]["resamples"],
        len(M["M9_disclosure_rate"]["rated"]), len(M["M9_disclosure_rate"]["not_rated"]), M["M10_team_growth"]["sizes"]))
    print("  checks:", ", ".join("%s %s" % (k, "ok" if v else "FAILED") for k, v in sorted(rep["checks"].items())))
    if not all(rep["checks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
