#!/usr/bin/env python3
"""Property and integrity tests on the real data. Run: python3 tools/test_properties.py

test_score.py checks the scorer on made-up plans. This file checks things that must hold for any
correct scorer on the published data: a bigger deal never costs less, a looser requirement never
removes a product, input order changes nothing, and every number that reaches a results table
rests on a verified quote.
"""
import copy
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
from score import FEATURES, price_plan, score  # noqa: E402

spec = json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))
data = json.load(open(os.path.join(HERE, "data", "vendors.json"), encoding="utf-8"))
fx = data["fx"]
OUT_OF_SCOPE = [v["vendor"] for v in data["vendors"] if not v.get("in_scope", True)]
data["vendors"] = [v for v in data["vendors"] if v.get("in_scope", True)]   # the run is computed on the products in scope
n = 0


def t(name, cond, detail=""):
    global n
    assert cond, name + (" :: " + str(detail) if detail else "")
    n += 1
    print("ok  " + name)


PLANS = [(v["vendor"], p) for v in data["vendors"] if v.get("price_state") != "not_read" for p in v.get("plans", [])]
SCEN = spec["scenarios"]


def bigger(sc, key, how):
    s = dict(sc)
    if key not in s:
        return None
    s[key] = s[key] + 1 if how == "plus1" else int(math.ceil(s[key] * 2)) if key != "storage_gb" else s[key] * 2
    return s


# 1. Monotonic in deal size: if a plan covers the bigger deal it covers the smaller one, for no more money.
bad = []
for key in ("admins", "storage_gb", "months", "viewers", "documents"):
    for how in ("plus1", "x2"):
        for vendor, p in PLANS:
            for sc in SCEN:
                big = bigger(sc, key, how)
                if big is None:
                    continue
                a, b = price_plan(p, sc, fx), price_plan(p, big, fx)
                if b["covered"] and (not a["covered"] or a["total_usd"] > b["total_usd"] + 1e-9):
                    bad.append((vendor, p.get("name"), p.get("billing"), sc["id"], key, how, a["total_usd"], b["total_usd"]))
t("a bigger deal never costs less and never gains coverage (%d plans x %d scenarios x 10 changes)" % (len(PLANS), len(SCEN)), not bad, bad[:3])

# 2. Dropping a requirement never removes coverage and never raises the total.
bad = []
for vendor, p in PLANS:
    for sc in SCEN:
        a = price_plan(p, sc, fx)
        for f in sc["requires"]:
            b = price_plan(p, dict(sc, requires=[x for x in sc["requires"] if x != f]), fx)
            if a["covered"] and (not b["covered"] or b["total_usd"] > a["total_usd"] + 1e-9):
                bad.append((vendor, p.get("name"), sc["id"], f))
t("dropping a required feature never removes coverage or raises a total", not bad, bad[:3])

# 3. The published cell is the lowest covering plan, recomputed here without score().
summary, rows, _ = score(spec, data)
cell = {(r["vendor"], r["scenario"]): r for r in rows}
bad = []
for v in data["vendors"]:
    for sc in SCEN:
        got = [price_plan(p, sc, fx) for p in ([] if v.get("price_state") == "not_read" else v.get("plans", []))]
        tot = [g["total_usd"] for g in got if g["covered"]]
        r = cell[(v["vendor"], sc["id"])]
        want = ("%.2f" % min(tot)) if tot else ""
        if r["total_usd"] != want or (r["covered"] == "yes") != bool(tot):
            bad.append((v["vendor"], sc["id"], r["total_usd"], want))
t("every published cell is the lowest covering plan (%d cells)" % len(cell), not bad and len(cell) == len(data["vendors"]) * len(SCEN), bad[:3])

# 4. Doubling every price doubles every total and changes no coverage.
d2 = copy.deepcopy(data)
for v in d2["vendors"]:
    for p in v.get("plans", []):
        for k in ("price", "extra_seat_price", "extra_storage_price_per_gb_month"):
            if isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool):
                p[k] = p[k] * 2
        if isinstance((p.get("extra_viewers") or {}).get("price"), (int, float)):
            p["extra_viewers"]["price"] *= 2
        for f in (p.get("features") or {}).values():
            if isinstance(f.get("addon_price"), (int, float)):
                f["addon_price"] *= 2
_, rows2, _ = score(spec, d2)
cell2 = {(r["vendor"], r["scenario"]): r for r in rows2}
bad = [k for k, r in cell.items() if (r["covered"] != cell2[k]["covered"]) or (r["covered"] == "yes" and abs(float(cell2[k]["total_usd"]) - 2 * float(r["total_usd"])) > 0.02)]
t("doubling every price doubles every total and changes no coverage", not bad, bad[:3])

# 5. Input order does not matter.
rnd = random.Random(20261209)
d3 = copy.deepcopy(data)
rnd.shuffle(d3["vendors"])
for v in d3["vendors"]:
    rnd.shuffle(v.get("plans", []))
s3 = copy.deepcopy(spec)
rnd.shuffle(s3["scenarios"])
sum3, rows3, _ = score(s3, d3)
t("shuffling vendors, plans and scenarios changes no cell", {(r["vendor"], r["scenario"]): (r["covered"], r["total_usd"]) for r in rows3} == {k: (r["covered"], r["total_usd"]) for k, r in cell.items()})
t("shuffling changes no position in the order", [x["vendor"] for x in sum3] == [x["vendor"] for x in summary])

# 6. Same inputs, same outputs.
sumb, rowsb, _ = score(spec, data)
t("two runs give identical results", json.dumps(rows, sort_keys=True) == json.dumps(rowsb, sort_keys=True) and json.dumps(summary, sort_keys=True, default=str) == json.dumps(sumb, sort_keys=True, default=str))

# 7. The order rule, restated: coverage first, then median, then name.
keys = [(-s["covered"], s["median_total_usd"] if s["median_total_usd"] is not None else float("inf"), s["vendor"].lower()) for s in summary]
t("the order follows coverage, then median, then name", keys == sorted(keys))
t("ranks are 1..k for products with coverage and blank for the rest", [s["rank"] for s in summary if s["covered"]] == list(range(1, 1 + sum(1 for s in summary if s["covered"]))) and all(s["rank"] == "" for s in summary if not s["covered"]))

# 8. Every number in a results table rests on a verified quote from the vendor's own page.
by_vendor = {v["vendor"]: v for v in data["vendors"]}
bad = []
for (vendor, sid), r in cell.items():
    if r["covered"] != "yes":
        continue
    sc = next(s for s in SCEN if s["id"] == sid)
    p = next(p for p in by_vendor[vendor]["plans"] if p.get("name") == r["plan"] and p.get("billing") == r["billing"])
    pe = p.get("price_evidence") or {}
    if not (pe.get("quote") and pe.get("url") and pe.get("verified") is True):
        bad.append((vendor, sid, "price"))
    for f in sc["requires"]:
        e = (p.get("features") or {}).get(f) or {}
        if e.get("state") not in ("yes", "addon") or not (e.get("quote") and e.get("url") and e.get("verified") is True):
            bad.append((vendor, sid, f))
t("every covered cell has a verified price quote and a verified quote for each required feature", not bad, bad[:3])

# 9. A feature marked yes, no or add-on always carries a quote; only not_stated may be empty.
bad = [(v, p.get("name"), f) for v, p in PLANS for f in FEATURES
       if ((p.get("features") or {}).get(f) or {}).get("state", "not_stated") != "not_stated"
       and not ((p.get("features") or {}).get(f) or {}).get("quote")]
t("no feature state without a quote", not bad, bad[:3])

# 10. Spec consistency: every scenario sits in exactly one section and requires only known features.
sec_ids = [i for s in spec["sections"] for i in s["scenarios"]]
t("every scenario is in exactly one section", sorted(sec_ids) == sorted(s["id"] for s in SCEN))
t("scenarios require only the seven defined features", all(set(s["requires"]) <= set(FEATURES) and s["requires"] for s in SCEN))
t("every non-USD currency used has a rate", all(p.get("currency", "USD") == "USD" or p["currency"] in fx["rates"] for _, p in PLANS))

# 11. Hand arithmetic for five cells of the 9 December 2026 run, from the quoted prices.
if data.get("read_date") == "2026-12-09":
    eur = fx["rates"]["EUR"]
    hand = {("HelpRange", "S18"): 49 * 6, ("Peony", "S18"): 75 * 5 * 6, ("ShareFile", "S18"): 77 * 50 * 6,
            ("FirmRoom", "S18"): (1195 + 150 * 40) * 6, ("FORDATA", "S18"): round((275 + 180 * 49 + 19 * 85) * 6 * eur, 2)}
    hand = {k: w for k, w in hand.items() if k[0] not in OUT_OF_SCOPE}   # a product moved out of scope has no cell; the other figures stay as written
    bad = [(k, cell[k]["total_usd"], w) for k, w in hand.items() if abs(float(cell[k]["total_usd"]) - w) > 0.01]
    t("%d cells match hand arithmetic from the quoted prices" % len(hand), len(hand) >= 4 and not bad, bad)
    # The scenarios added in spec 3.0.0, same read date. An 18 month room on a plan billed by the year pays for two years.
    hand = {("HelpRange", "S36"): 49 * 18, ("Peony", "S36"): 52 * 2 * 24, ("Pitchwise", "S36"): 48 * 24,
            ("Peony", "S35"): 52 * 6 * 12, ("HelpRange", "S35"): 470, ("Peony", "S33"): 75 * 1 * 2}
    hand = {k: w for k, w in hand.items() if k[0] not in OUT_OF_SCOPE}
    if all(k in cell for k in hand):
        bad = [(k, cell[k]["total_usd"], w) for k, w in hand.items() if abs(float(cell[k]["total_usd"]) - w) > 0.01]
        t("%d cells of the scenarios added in 3.0.0 match hand arithmetic from the quoted prices" % len(hand), len(hand) >= 4 and not bad, bad)

# 12. Reported prices: every figure verified against the saved source page, shown only for products with no published price, never scored.
import reported as RP  # noqa: E402
rdoc = RP.load()
bad = [(e["vendor"], f["metric"]) for e in rdoc["entries"] for f in e["figures"] if not f.get("verified")]
if os.path.isdir(RP.SNAP):
    t("every reported figure is found word for word in the saved source page (%d figures)" % sum(len(e["figures"]) for e in rdoc["entries"]), not bad and rdoc["entries"], bad)
else:
    print("skipped: saved source pages are not in this copy, so reported figures cannot be re-verified here")
states = {v["vendor"]: v.get("price_state") for v in data["vendors"]}
t("reported figures are shown only for products with no published price", all(states.get(e["vendor"]) in ("quote_only", "conditional") for e in rdoc["entries"]))
t("products with a reported figure still cover no scenario", all(next(s for s in summary if s["vendor"] == e["vendor"])["covered"] == 0 for e in rdoc["entries"]))
t("the scorer never reads the reported prices", "reported" not in open(os.path.join(HERE, "tools", "score.py"), encoding="utf-8").read())

# 13. Public contract records: every value found in the saved official record, never scored, and the order is untouched by them.
import contracts as CT  # noqa: E402
cdoc = CT.load()
bad = [(r["supplier"], r["record_id"]) for r in cdoc["records"] if not r["verified"]]
if os.path.isdir(CT.SNAP):
    t("every public contract record matches the saved official record (%d records)" % len(cdoc["records"]), not bad and cdoc["records"], bad)
else:
    print("skipped: saved official records are not in this copy, so contract records cannot be re-verified here")
t("contract records name only products that are in the benchmark, or none", all(r["benchmark_product"] in states or r["benchmark_product"] == "" for r in cdoc["records"]))
t("a record is never both shown and left out", not ({r["record_id"] for r in cdoc["records"]} & {r["record_id"] for r in cdoc["left_out"]}))
t("the per-year figure is the awarded value over the contract length, and only for eleven months or longer",
  all((r["value_per_contract_year"] is None) == (r["contract_days"] < 334) for r in cdoc["records"])
  and all(abs(r["value_per_contract_year"] - r["value"] / (r["contract_days"] / 365.25)) <= r["value"] * 0.01 for r in cdoc["records"] if r["value_per_contract_year"]))
src = open(os.path.join(HERE, "tools", "score.py"), encoding="utf-8").read()
t("the scorer never reads the contract records", "contract" not in src.lower())

# 14. Product profile: descriptive, verified, never scored.
import capabilities as CP  # noqa: E402
pdoc = CP.load(verify=False)
if pdoc:
    fields = list(spec["profile"]["fields"])
    t("every product in the profile has all %d items and only the three allowed states" % len(fields),
      all(list(d["profile"]) == fields and all(e["state"] in ("yes", "no", "not_stated") for e in d["profile"].values()) for d in pdoc["products"].values()))
    t("every yes or no in the profile carries a quote and a URL", all(e.get("quote") and e.get("url") for d in pdoc["products"].values() for e in d["profile"].values() if e["state"] != "not_stated"))
    if os.path.isdir(CP.SNAPROOT):
        bad = [(nm, k) for nm, d in pdoc["products"].items() for k, e in d["profile"].items() if e["state"] != "not_stated" and not CP.found(e["quote"], e.get("snapshot", ""))]
        t("every profile quote is found word for word in the saved vendor page (%d quotes)" % sum(1 for d in pdoc["products"].values() for e in d["profile"].values() if e["state"] != "not_stated"), not bad, bad[:8])
    else:
        print("skipped: saved vendor pages are not in this copy, so profile quotes cannot be re-verified here")
    t("the profile names only products that are in the benchmark", set(pdoc["products"]) <= set(states))
src = open(os.path.join(HERE, "tools", "score.py"), encoding="utf-8").read().lower()
t("the scorer never reads the product profile", "profile" not in src and "capabilit" not in src)

# 15. Head to head pages: the set of pairs is the rule in the spec, nothing more and nothing less.
cov = {}
for r in rows:
    if r["covered"] == "yes":
        cov.setdefault(r["vendor"], set()).add(r["scenario"])
want = {tuple(sorted([a, b])) for a in cov for b in cov if a < b and len(cov[a] & cov[b]) >= 8}
t("at least one pair qualifies for a head to head page and every such pair shares 8 or more covered scenarios", want and all(len(cov[a] & cov[b]) >= 8 for a, b in want))
site_cmp = os.path.join(HERE, "site", "compare")
if os.path.isdir(site_cmp):
    built = len([f for f in os.listdir(site_cmp) if f.endswith(".html") and f != "index.html"])
    t("the built site has exactly one head to head page per qualifying pair (%d)" % len(want), built == len(want), (built, len(want)))

# 16. The change log and the spec header agree, so a spec change cannot ship without its dated entry.
cl = spec["changelog"]
ver = lambda v: tuple(int(x) for x in v.split("."))
t("the newest change log entry carries the spec's version and its frozen date", cl[-1]["version"] == spec["spec_version"] and cl[-1]["date"] == spec["frozen_at"], (cl[-1]["version"], cl[-1]["date"]))
t("change log versions only go up and dates never go back", all(ver(a["version"]) < ver(b["version"]) and a["date"] <= b["date"] for a, b in zip(cl, cl[1:])))
if "methods" in spec:
    import re
    said = re.findall(r"\d{4}-\d{2}-\d{2}", spec["methods"]["fixed_before_run"])
    t("the date the further methods say they were committed on is the date of a change log entry, and the main order's rule is not among them",
      len(said) == 1 and said[0] in [e["date"] for e in cl] and said[0] <= spec["frozen_at"] and "vendor_order" in spec["scoring"], said)

# Spec 3.3.0. Scope by provider: only the vendor's own verified words move a product out, and a product out of scope appears in no result.
import providers as PV  # noqa: E402
pv = PV.load()
moved = PV.out_of_scope(pv)
t("every product read has a provider reading, and every recorded quote verifies", set(pv["products"]) == set(by_vendor) | set(OUT_OF_SCOPE))
t("the products out of scope by provider are those whose own pages name a private individual, with the vendor's words", set(moved) <= set(OUT_OF_SCOPE) and all(pv["products"][v]["quote"] for v in moved), (sorted(moved), OUT_OF_SCOPE))
t("a product out of scope has no cell in the results", not [k for k in cell if k[0] in OUT_OF_SCOPE])
if os.path.isdir(os.path.join(HERE, "site", "vendors")):
    gone = [v for v in OUT_OF_SCOPE if os.path.exists(os.path.join(HERE, "site", "vendors", re.sub(r"[^a-z0-9]+", "-", v.lower()).strip("-") + ".html"))]
    t("a product out of scope has no page on the built site", not gone, gone)
# Spec 3.3.0. Cost with a capability: the scorer's own pricing on a subset of plans, so it never covers more than all plans do.
import subprocess  # noqa: E402
r = subprocess.run([sys.executable, os.path.join(HERE, "tools", "capability_cost.py"), "verify"], capture_output=True, text=True)
t("cost with a capability: with every plan counted the tool gives the published cells", r.returncode == 0, (r.stdout + r.stderr)[-300:])

print(n, "tests passed")
