#!/usr/bin/env python3
"""Tests for tools/registered.py.

Worked cases: the registered methods are run on a made-up benchmark (tools/registered_fixture.json) whose answers were worked
out by hand. These run at any time. Properties: when a results/registered.json exists in the directory, it is checked against
the data it was computed from. Before the registered methods have been run there is no such file, and that part is skipped.

    python3 tools/test_registered.py [--root .]
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import methods as MT  # noqa: E402
import registered as R  # noqa: E402
import robustness as RB  # noqa: E402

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


def close(a, b, tol=1e-6):
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= tol)


# ---- worked cases --------------------------------------------------------------------------------------------------
fx = json.load(open(os.path.join(HERE, "tools", "registered_fixture.json"), encoding="utf-8"))
fspec, fdata, fprof, want = fx["spec"], fx["data"], fx["profile"], fx["expected"]
ids = [s["id"] for s in fspec["scenarios"]]
tab = RB.table(fspec, fdata)
names = R.indexed_names(tab, ids)
t("fixture: three products have a total, two do not", names == ["Alpha", "Beta", "Gamma"], names)
t("fixture: the scorer gives the totals worked out by hand", all([tab[v].get(i) for i in ids] == want["totals"][v] for v in names), {v: [tab[v].get(i) for i in ids] for v in names})
pts = MT.cost_points({v: tab[v] for v in names}, ids, "ratio")
t("fixture: cost points, a free product scores 100 and the others are scored against the lowest total above zero",
  all(close(pts[v].get(i), want["cost_points"][v][k]) for v in names for k, i in enumerate(ids)))

wc = {s["id"]: s for s in R.worst_case(tab, ids, fspec["sections"], names)["scopes"]}
for sid, w in want["worst_case"].items():
    got = [[r["vendor"], r["position"], r["score"], r["scenario"], r["largest_gap_usd"], r["gap_scenario"]] for r in wc[sid]["eligible"]]
    t("M7 worked case, %s: eligible products, score, scenario and largest difference" % sid, got == w["eligible"], got)
    got = [[r["vendor"], r["covered"], r["of"], r["lowest_points"], r["scenario"]] for r in wc[sid]["not_eligible"]]
    t("M7 worked case, %s: products that do not cover every scenario are listed and not ordered" % sid, got == w["not_eligible"], got)

items = list(fspec["profile"]["fields"])
states = {v: {k: d["profile"][k]["state"] for k in items} for v, d in fprof["products"].items()}
cap = {v: 100.0 * sum(1 for k in items if states[v][k] == "yes") / len(items) for v in names}
t("fixture: capability scores", cap == want["capability"], cap)
rs = R.Resampler(tab, ids, names, cap)
for w in want["resamples"]:
    main, idx, sc = rs.positions(w["drawn"])
    t("M8 worked case, scenarios drawn %s: positions under the main rule" % w["drawn"], main == w["main"], main)
    t("M8 worked case, scenarios drawn %s: positions under the index" % w["drawn"], idx == w["index"], idx)
    t("M8 worked case, scenarios drawn %s: covered, median and index" % w["drawn"],
      all(sc[v][0] == w["covered"][v] and close(None if sc[v][1] is None else sc[v][1] / 200.0, w["median"][v]) and close(sc[v][2], w["index_value"][v], 1.1e-6) for v in names), sc)

# the generator: Marsaglia's xorshift with the shifts 13, 17 and 5, written out a second way
def step(x):
    x = (x ^ (x * 8192)) % 4294967296
    x = x ^ (x // 131072)
    return (x ^ (x * 32)) % 4294967296
g = R.xorshift32(1)
first = [next(g) for _ in range(4)]
x, slow = 1, []
for _ in range(4):
    x = step(x)
    slow.append(x)
t("M8 generator: from the seed 1 the first output is 270369", first[0] == 270369, first)
t("M8 generator: the same stream when the shifts are written as multiplications and divisions", first == slow, (first, slow))
x = 20261211
for _ in range(R.DISCARD):
    x = step(x)
exp = []
for _ in range(8):
    x = step(x)
    exp.append(x * 4 // 4294967296)
d = R.draw_resamples(20261211, 4, 2)
t("M8 draws: the first 64 outputs are discarded and a draw is floor(x times n over 2 to the 32)", d[0] + d[1] == exp, (d, exp))
t("M8 draws: every index is a scenario", all(0 <= k < 37 for row in R.draw_resamples(20261211, 37, 50) for k in row))
t("M8 percentile places among 10,000 are 250, 5,000 and 9,750", [R.percentile_place(p, 10000) for p in R.PERMILLE] == [250, 5000, 9750])
t("M8 percentile places among 8 are 1, 4 and 8", [R.percentile_place(p, 8) for p in R.PERMILLE] == [1, 4, 8])
ri = R.rank_intervals(tab, ids, names, cap, 200, 20261211)
t("M8 on the fixture: every product has 200 positions under each order", all(sum(ri[k][v]["counts"].values()) == 200 for k in ("main", "index") for v in names))
t("M8 on the fixture: low, median and high are in order and inside the range of positions",
  all(ri[k][v]["best"] <= ri[k][v]["low"] <= ri[k][v]["median"] <= ri[k][v]["high"] <= ri[k][v]["worst"] for k in ("main", "index") for v in names))
t("M8 on the fixture: the same seed gives the same result", ri == R.rank_intervals(tab, ids, names, cap, 200, 20261211))
t("M8 on the fixture: another seed gives other draws", ri["draws_sha256"] != R.rank_intervals(tab, ids, names, cap, 200, 20261212)["draws_sha256"])

d9 = R.disclosure(fdata, list(fspec["features"]), states, items)
w = want["disclosure"]
got = [[r["vendor"], r["position"], r["rate"], r["plans"], r["answered"], r["asked"]] for r in d9["rated"]]
t("M9 worked case: eleven questions a plan", d9["questions_per_plan"] == 11, d9["questions_per_plan"])
t("M9 worked case: rate, plans and answers", got == w["rated"], got)
t("M9 worked case: a product with no plan and one whose page was not read are not rated", [[r["vendor"], r["reason"]] for r in d9["not_rated"]] == w["not_rated"], d9["not_rated"])
t("M9 worked case: profile items stated either way", {v: b["profile_items_stated"] for v, b in d9["beside"].items()} == w["profile_items_stated"])
t("M9 worked case: whether a price is published", {v: b["price_published"] for v, b in d9["beside"].items()} == w["price_published"])
t("M9 worked case: a stated no counts the same as a stated yes", next(r for r in d9["rated"] if r["vendor"] == "Beta")["features"] == 7)

tg = R.team_growth(fspec, fdata, names, tab, ids, [2, 4])
for k, w in want["team_growth"].items():
    t("M10 worked case, team times %s: totals" % k, tg["totals"][k] == w["totals"], tg["totals"][k])
    got = [[r["vendor"], r["position"], r["covered"], r["median_total_usd"], r["growth_factor"], r["lost"], r["free_now_paid"]] for r in tg["orders"][k]]
    t("M10 worked case, team times %s: order, coverage, median, growth factor" % k, got == w["order"], got)
t("M10 worked case: a product whose price does not move has a growth factor of 1, a per-seat price grows in step with the team",
  [next(r for r in tg["orders"]["4"] if r["vendor"] == v)["growth_factor"] for v in ("Alpha", "Beta")] == [1.0, 4.0])

# ---- the guard -------------------------------------------------------------------------------------------------------
real = json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))
t0 = R.not_before(real)


def stops(fn):
    try:
        fn()
    except SystemExit as e:
        return str(e)
    return None

msg = stops(lambda: R.guard(HERE, real, now=t0 - datetime.timedelta(seconds=1)))
t("guard: one second before the registered time the program stops", bool(msg) and "not to be run" in msg, msg)
# after the registered time the guard still needs a record with an archived copy of the registered spec, and the registered code
later = t0 + datetime.timedelta(seconds=1)
tmp = tempfile.mkdtemp(prefix="guard_")
try:
    os.makedirs(os.path.join(tmp, "benchmark"))
    shutil.copy(os.path.join(HERE, "benchmark", "spec.json"), os.path.join(tmp, "benchmark", "spec.json"))
    sha, rsha = R.file_sha256(os.path.join(tmp, "benchmark", "spec.json")), R.rules_sha256(real)

    def record(**kw):
        r = {"id": "R1", "spec_version": real["spec_version"], "spec_sha256": sha, "rules_sha256": rsha, "code_sha256": {}, "archived": [], "run": None}
        r.update(kw)
        with open(os.path.join(tmp, "benchmark", "registrations.json"), "w", encoding="utf-8") as fh:
            json.dump({"registrations": [r]}, fh)

    saved = {"what": "spec", "archive_url": "https://web.archive.org/web/20261211000500/https://example.org/data/spec.json", "archived_at": "2026-12-11T00:05:00Z", "sha256": sha}
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: after the registered time, no record of the registration stops the program", bool(msg) and "registrations.json is missing" in msg, msg)
    record()
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: a record with no archived copy of the spec stops the program", bool(msg) and "no archived copy" in msg, msg)
    record(archived=[dict(saved, sha256="0" * 64)])
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: an archived copy that is not the registered spec does not count", bool(msg) and "no archived copy" in msg, msg)
    record(archived=[saved], rules_sha256="0" * 64)
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: a record of other rules does not count", bool(msg) and "no archived copy" in msg, msg)
    record(archived=[saved])
    t("guard: with the registered spec archived and the time reached, the program may run", stops(lambda: R.guard(tmp, real, now=later)) is None)
    record(archived=[saved], code_sha256={"tools/registered.py": "0" * 64})
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: code that is not the registered code stops the program", bool(msg) and "not the file that was registered" in msg, msg)
    record(archived=[saved], code_sha256={"tools/registered.py": "0" * 64}, amendments=[{"at": "2026-12-11T10:00:00Z", "reason": "a reason", "files": {"tools/registered.py": R.file_sha256(os.path.join(HERE, "tools", "registered.py"))}}])
    t("guard: a change recorded as an amendment lets the program run", stops(lambda: R.guard(tmp, real, now=later)) is None)
    record(archived=[saved], spec_sha256="1" * 64)
    msg = stops(lambda: R.guard(tmp, real, now=later))
    t("guard: a spec file that is not the registered file stops the program", bool(msg), msg)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
t("guard: the expected hash of a code file is the registered one until an amendment replaces it",
  R.code_expected({"code_sha256": {"a": "1", "b": "2"}, "amendments": [{"files": {"b": "3"}}, {"files": {"b": "4"}}]}) == {"a": "1", "b": "4"})
t("rules: the registered block names four methods, 10,000 resamples, the seed and the two team sizes",
  sorted(real["methods"]["registered"]["methods"]) == sorted(R.KEYS) and real["methods"]["registered"]["methods"]["M8_rank_intervals"]["resamples"] == 10000 and
  real["methods"]["registered"]["methods"]["M8_rank_intervals"]["seed"] == 20261211 and real["methods"]["registered"]["methods"]["M10_team_growth"]["sizes"] == [2, 4])
reg_path = os.path.join(HERE, "benchmark", "registrations.json")
if os.path.exists(reg_path):
    rec = json.load(open(reg_path, encoding="utf-8"))
    mine = [r for r in rec["registrations"] if r["rules_sha256"] == R.rules_sha256(real)]
    t("record: the rules in the spec are the rules that were registered", len(mine) == 1, [r["rules_sha256"] for r in rec["registrations"]])
    if mine and mine[0]["spec_version"] == real["spec_version"]:
        t("record: the spec file is the file that was registered", mine[0]["spec_sha256"] == R.file_sha256(os.path.join(HERE, "benchmark", "spec.json")))
    for r in mine:
        if r.get("run"):
            # after the run the code may move on under a later spec version. What counts is what ran, and the record says it
            t("record: the run was made with the registered code, or with changes recorded as amendments",
              r["run"].get("code_unchanged_since_registration") is True or bool(r.get("amendments")))
            continue
        for f, h in sorted(R.code_expected(r).items()):
            t("record: %s is the file that was registered%s" % (f, " or amended" if r.get("amendments") else ""), R.file_sha256(os.path.join(HERE, f)) == h)

# ---- properties of a run, when there is one -------------------------------------------------------------------------
ap = argparse.ArgumentParser()
ap.add_argument("--root", default=HERE)
root = os.path.abspath(ap.parse_args().root)
res = os.path.join(root, "results", "registered.json")
if not os.path.exists(res):
    print("--  no results/registered.json in %s: the registered methods have not been run on this data, so the properties of a run are not checked" % root)
else:
    rep = json.load(open(res, encoding="utf-8"))
    spec = json.load(open(os.path.join(root, "benchmark", "spec.json"), encoding="utf-8"))
    data = json.load(open(os.path.join(root, "data", "vendors.json"), encoding="utf-8"))
    prof = json.load(open(os.path.join(root, "data", "profile.json"), encoding="utf-8"))
    blinded = os.path.exists(os.path.join(root, R.MARKER))
    ids = [s["id"] for s in spec["scenarios"]]
    tab = MT.read_totals(os.path.join(root, "results"))
    names = R.indexed_names(tab, ids)
    M = rep["methods"]
    t("run: the file says whether it was computed on a blinded copy", rep["blinded"] == blinded, (rep["blinded"], blinded))
    t("run: computed under the spec in this directory, with the registered rules", rep["spec_version"] == spec["spec_version"] and rep["rules_sha256"] == R.rules_sha256(spec))
    t("run: every check against already published numbers holds", all(rep["checks"].values()) and len(rep["checks"]) == 3, rep["checks"])
    t("run: the indexed products are the products with a total", rep["indexed_products"] == names and sorted(rep["published_order"]) == sorted(names))
    if not blinded:
        t("run: not before the registered time", datetime.datetime.now(datetime.timezone.utc) >= R.not_before(spec))
        r = R.guard(root, spec)
        t("run: an archived copy of the registered spec is on record", bool(r))

    # M7
    pts = MT.cost_points({v: tab[v] for v in names}, ids, "ratio")
    scopes = M["M7_worst_case"]["scopes"]
    t("M7: one scope for the whole benchmark and one for each section", [s["id"] for s in scopes] == ["all"] + [sec["id"] for sec in spec["sections"]])
    ok = part = low_ok = top_ok = gap_ok = True
    for s in scopes:
        sids = ids if s["id"] == "all" else [i for i in ids if i in next(sec["scenarios"] for sec in spec["sections"] if sec["id"] == s["id"])]
        el, ne = {r["vendor"]: r for r in s["eligible"]}, {r["vendor"]: r for r in s["not_eligible"]}
        part = part and sorted(list(el) + list(ne)) == sorted(names) and not set(el) & set(ne)
        for v in names:
            full = all(tab[v].get(i) is not None for i in sids)
            part = part and (v in el) == full
            if v in el:
                lo = min(pts[v][i] for i in sids)
                low_ok = low_ok and close(el[v]["score"], lo, 1.1e-6) and close(pts[v][el[v]["scenario"]], lo, 1.1e-6) and 0 < el[v]["score"] <= 100
                gap = max(tab[v][i] - min(tab[q][i] for q in names if tab[q].get(i) is not None) for i in sids)
                gap_ok = gap_ok and close(el[v]["largest_gap_usd"], gap, 0.0051) and el[v]["largest_gap_usd"] >= 0
            else:
                ok = ok and ne[v]["covered"] == sum(1 for i in sids if tab[v].get(i) is not None) < len(sids) == ne[v]["of"]
        sc = [r["score"] for r in s["eligible"]]
        top_ok = top_ok and sc == sorted(sc, reverse=True) and all(r["position"] == 1 + sum(1 for x in sc if x > r["score"]) for r in s["eligible"])
        # a product with the lowest total in every scenario of the scope scores 100 and has no difference in USD
        for r in s["eligible"]:
            if all(tab[r["vendor"]][i] == min(tab[q][i] for q in names if tab[q].get(i) is not None) for i in sids):
                top_ok = top_ok and r["score"] == 100.0 and r["largest_gap_usd"] == 0 and r["position"] == 1
    t("M7: in every scope a product is ordered exactly when it covers every scenario of the scope", part)
    t("M7: a product that is not ordered is listed with the number of scenarios it covers", ok)
    t("M7: the score is the lowest of the product's cost points over the scope, recomputed here", low_ok)
    t("M7: the largest difference in USD is recomputed here and is never negative", gap_ok)
    t("M7: highest score first, equal scores share the better position", top_ok)
    doubled = {v: {i: (None if x is None else x * 2) for i, x in tab[v].items()} for v in names}
    again = R.worst_case(doubled, ids, spec["sections"], names)
    t("M7: doubling every total changes no score and no position",
      all([(r["vendor"], r["position"], r["score"]) for r in a["eligible"]] == [(r["vendor"], r["position"], r["score"]) for r in b["eligible"]] for a, b in zip(again["scopes"], scopes)))

    # M8
    r8 = M["M8_rank_intervals"]
    m8 = spec["methods"]["registered"]["methods"]["M8_rank_intervals"]
    N = r8["resamples"]
    t("M8: 10,000 resamples of all scenarios from the registered seed", N == m8["resamples"] == 10000 and r8["seed"] == m8["seed"] and r8["scenarios_drawn"] == len(ids) and r8["discarded"] == 64)
    draws = R.draw_resamples(r8["seed"], len(ids), N)
    h = hashlib.sha256()
    for d in draws:
        h.update((",".join(str(k) for k in d) + "\n").encode("ascii"))
    t("M8: the draws are the stream of the registered generator", h.hexdigest() == r8["draws_sha256"] and r8["first_resample"] == [ids[k] for k in draws[0]])
    used = set(k for d in draws for k in d)
    t("M8: every scenario is drawn at least once over the resamples", len(used) == len(ids))
    t("M8: every product has a position in every resample, under both orders", all(sum(r8[k][v]["counts"].values()) == N for k in ("main", "index") for v in names))
    t("M8: in every resample one product at least is first", all(sum(r8[k][v]["first"] for v in names) >= N for k in ("main", "index")))
    t("M8: low, median and high are in order and inside the range of positions",
      all(1 <= r8[k][v]["best"] <= r8[k][v]["low"] <= r8[k][v]["median"] <= r8[k][v]["high"] <= r8[k][v]["worst"] <= len(names) for k in ("main", "index") for v in names))
    okp = True
    for k in ("main", "index"):
        for v in names:
            seq = sorted((int(p), c) for p, c in r8[k][v]["counts"].items())
            flat = [p for p, c in seq for _ in range(c)]
            okp = okp and [flat[x - 1] for x in (250, 5000, 9750)] == [r8[k][v]["low"], r8[k][v]["median"], r8[k][v]["high"]]
            okp = okp and r8[k][v]["first"] == dict(seq).get(1, 0) and r8[k][v]["first_three"] == sum(c for p, c in seq if p <= 3)
    t("M8: the percentiles are the positions at places 250, 5,000 and 9,750, recomputed from the counts", okp)
    states = {v: {k: d["profile"][k]["state"] for k in spec["profile"]["fields"]} for v, d in prof["products"].items()}
    cap = {v: 100.0 * sum(1 for k in spec["profile"]["fields"] if states[v][k] == "yes") / len(spec["profile"]["fields"]) for v in names}
    rs = R.Resampler(tab, ids, names, cap)
    # a slow second count of the first 300 resamples, with the median and the index computed the plain way
    import statistics
    okslow = True
    cnt = {k: {v: {} for v in names} for k in ("main", "index")}
    for d in draws[:300]:
        key_m, key_i = {}, {}
        for v in names:
            tot = [tab[v][ids[k]] for k in d if tab[v].get(ids[k]) is not None]
            if tot:
                key_m[v] = (-len(tot), round(statistics.median(tot), 6))
                key_i[v] = -R.r6((100.0 * len(tot) / len(d) + sum(pts[v][ids[k]] for k in sorted(d) if tab[v].get(ids[k]) is not None) / len(tot) + cap[v]) / 3.0)
            else:
                key_m[v] = (0, 0)
        pm = R.shared_positions(key_m)
        pi = {v: (1 + sum(1 for q in key_i.values() if q < key_i[v])) if v in key_i else len(key_i) + 1 for v in names}
        m = [0] * len(ids)
        for k in d:
            m[k] += 1
        fm, fi, _ = rs.positions(m)
        okslow = okslow and fm == pm and all(abs(fi[v] - pi[v]) == 0 for v in names)
    t("M8: the first 300 resamples counted a second, slower way give the same positions", okslow)
    main_now, idx_now, _ = rs.positions([1] * len(ids))
    t("M8: the resample that draws every scenario once is the scenario set as published", all(r8["main"][v]["published"] == main_now[v] and r8["index"][v]["published"] == idx_now[v] for v in names))

    # M9
    d9 = M["M9_disclosure_rate"]
    feats = list(spec["features"])
    t("M9: eleven questions a plan: the price, seven features and three limits", d9["questions_per_plan"] == 11 == 1 + len(feats) + 3)
    by = {v["vendor"]: v for v in data["vendors"] if v.get("in_scope", True)}
    rated = {r["vendor"]: r for r in d9["rated"]}
    okr = okn = True
    for name, v in by.items():
        plans = v.get("plans") or []
        if v.get("price_state") == "not_read" or not plans:
            okn = okn and name not in rated and any(r["vendor"] == name for r in d9["not_rated"])
            continue
        n_ans = 0
        for p in plans:   # counted here field by field, without calling the function under test
            n_ans += 0 if (p.get("sales_required") or not isinstance(p.get("price"), (int, float)) or isinstance(p.get("price"), bool) or not p.get("price_verified", True)) else 1
            n_ans += sum(1 for f in feats if ((p.get("features") or {}).get(f) or {}).get("state") in ("yes", "no", "addon"))
            num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
            unl = lambda x: isinstance(x, str) and x.strip().lower() == "unlimited"
            n_ans += 1 if (p.get("price_basis") == "per_seat" or num(p.get("seats_included")) or unl(p.get("seats_included"))) else 0
            n_ans += 1 if (num(p.get("storage_gb")) or unl(p.get("storage_gb")) or num(p.get("storage_gb_per_seat"))) else 0
            n_ans += 1 if (num(p.get("max_viewers")) or unl(p.get("max_viewers"))) else 0
        r = rated.get(name)
        okr = okr and r is not None and r["plans"] == len(plans) and r["asked"] == 11 * len(plans) and r["answered"] == n_ans and close(r["rate"], 100.0 * n_ans / (11 * len(plans)), 1.1e-6)
        okr = okr and r is not None and r["price"] + r["features"] + r["limits"] == r["answered"] and 0 <= r["rate"] <= 100
    t("M9: plans, answers and rate of every rated product, counted again here field by field", okr)
    t("M9: a product with no plan listed, or whose pricing page was not read, is not rated", okn and len(rated) + len(d9["not_rated"]) == len(by))
    rates = [r["rate"] for r in d9["rated"]]
    t("M9: highest rate first, equal rates share the better position", rates == sorted(rates, reverse=True) and all(r["position"] == 1 + sum(1 for x in rates if x > r["rate"]) for r in d9["rated"]))
    t("M9: beside the rate, every product in the benchmark has its number of profile items stated either way",
      sorted(d9["beside"]) == sorted(by) and all(b["profile_items_stated"] == sum(1 for k in spec["profile"]["fields"] if states[v][k] in ("yes", "no")) for v, b in d9["beside"].items()))
    t("M9: the answers by question add up to the answers by product",
      sum(q["answered"] for q in d9["by_question"].values()) == sum(r["answered"] for r in d9["rated"]) and all(q["asked"] == sum(r["plans"] for r in d9["rated"]) for q in d9["by_question"].values()))

    # M10
    g = M["M10_team_growth"]
    t("M10: the team sizes are twice and four times", g["sizes"] == [2, 4] == spec["methods"]["registered"]["methods"]["M10_team_growth"]["sizes"])
    okt = okg = oko = okl = True
    for k in g["sizes"]:
        again = RB.table(RB.scale(spec, admins=("mul", k)), data)
        rows = {r["vendor"]: r for r in g["orders"][str(k)]}
        okt = okt and all(g["totals"][str(k)][v] == [again[v].get(i) for i in ids] for v in names) and sorted(rows) == sorted(names)
        for v in names:
            got = [again[v][i] for i in ids if again[v].get(i) is not None]
            oko = oko and rows[v]["covered"] == len(got) and close(rows[v]["median_total_usd"], statistics.median(got) if got else None, 0.0051)
            ratios = [again[v][i] / tab[v][i] for i in ids if tab[v].get(i) is not None and again[v].get(i) is not None and tab[v][i] > 0]
            okg = okg and rows[v]["growth_scenarios"] == len(ratios) and close(rows[v]["growth_factor"], statistics.median(ratios) if ratios else None, 1.1e-6)
            okl = okl and rows[v]["lost"] == sum(1 for i in ids if tab[v].get(i) is not None and again[v].get(i) is None) and rows[v]["covered"] + rows[v]["lost"] - rows[v]["gained"] == sum(1 for i in ids if tab[v].get(i) is not None)
        seq = [(-r["covered"], r["median_total_usd"] if r["covered"] else 0) for r in g["orders"][str(k)]]
        oko = oko and seq == sorted(seq) and all(r["position"] == 1 + sum(1 for x in seq if x < (-r["covered"], r["median_total_usd"] if r["covered"] else 0)) for r in g["orders"][str(k)])
    t("M10: every scenario priced again by the scorer at each team size gives the totals in the file", okt)
    t("M10: coverage and median at each size, and the order by the main rule with shared positions", oko)
    t("M10: the growth factor is the median ratio over scenarios covered at both sizes with a total above zero", okg)
    t("M10: scenarios no longer covered at the larger size are counted", okl)
    t("M10: an admin count that is already doubled is the stability report's variant", rep["checks"].get("team_x2_agrees_with_stability_report") is True)
    base = {r["vendor"]: r for r in g["published"]}
    with open(os.path.join(root, "results", "vendor_summary.csv"), encoding="utf-8") as f:
        pub = {r["vendor"]: r for r in csv.DictReader(f) if int(r["covered"]) > 0}
    t("M10: at the published size the same rule gives the published coverage and median", all(base[v]["covered"] == int(pub[v]["covered"]) and close(base[v]["median_total_usd"], float(pub[v]["median_total_usd"]), 0.0051) for v in names))

    # agreement and the csv
    tau = rep["agreement"]["tau"]
    t("agreement: Kendall's tau with the main order for three orders, each between -1 and 1", len(tau) == 3 and all(x is None or -1 <= x <= 1 for x in tau.values()), tau)
    with open(os.path.join(root, "results", "registered.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    t("csv: one row for every product in the benchmark", sorted(r["vendor"] for r in rows) == sorted(by) and len(rows) == len(by))
    okc = True
    for r in rows:
        v = r["vendor"]
        okc = okc and (r["indexed"] == "yes") == (v in names)
        if v in rated:
            okc = okc and r["disclosure_position"] == str(rated[v]["position"]) and r["questions_answered"] == str(rated[v]["answered"])
        if v in names:
            okc = okc and r["rank_main_median"] == str(r8["main"][v]["median"]) and r["team_x2_position"] == str(next(x for x in g["orders"]["2"] if x["vendor"] == v)["position"])
    t("csv: the columns repeat the numbers of registered.json", okc)

print("%d tests passed" % passed if not failed else "%d passed, %d FAILED: %s" % (passed, len(failed), failed))
sys.exit(1 if failed else 0)
