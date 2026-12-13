#!/usr/bin/env python3
"""Cost of each product on the plans that include a capability (spec profile.cost_with_item). Not scored.

build:  reads data/vendors.json, data/profile.json and data/raw/capability_plans.json, writes results/capability_cost.json and .csv.
verify: checks the file is of this spec version and that, with every plan counted, this tool gives exactly scenario_results.csv.
Prices come from score.price_plan, unchanged. Nothing here feeds coverage, a total or the main order.
"""
import csv, json, os, statistics, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import score as S

RAW = os.path.join(HERE, "data", "raw", "capability_plans.json")
OUT = os.path.join(HERE, "results", "capability_cost.json")
CSVOUT = os.path.join(HERE, "results", "capability_cost.csv")


def inputs():
    spec = json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))
    data = json.load(open(os.path.join(HERE, "data", "vendors.json"), encoding="utf-8"))
    prof = json.load(open(os.path.join(HERE, "data", "profile.json"), encoding="utf-8"))
    return spec, data, prof


def cells(v, plans, spec, fx):
    """scenario id -> the cheapest covering result among the given plans, by the scorer's own tie rule, or None."""
    out = {}
    for sc in spec["scenarios"]:
        best = None
        for p in ([] if v.get("price_state") == "not_read" else plans):
            r = S.price_plan(p, sc, fx)
            if r["covered"] and (best is None or (r["total_usd"], r["plan"], r["billing"]) < (best["total_usd"], best["plan"], best["billing"])):
                best = r
        out[sc["id"]] = best
    return out


def summary(c):
    tot = [r["total_usd"] for r in c.values() if r]
    return len(tot), (round(statistics.median(tot), 2) if tot else None)


def build():
    spec, data, prof = inputs()
    raw = json.load(open(RAW, encoding="utf-8"))
    keys = list(spec["profile"]["fields"])
    short = {k.split("_")[0]: k for k in keys}
    vendors = {v["vendor"]: v for v in data["vendors"] if v.get("in_scope", True)}
    unknown = [n for n in raw if not n.startswith("_") and n not in vendors]
    if unknown:
        raise SystemExit("capability_plans.json names a product that is not in scope: " + ", ".join(unknown))
    doc = {"spec_version": spec["spec_version"], "read_date": data["read_date"], "rule": spec["profile"]["cost_with_item"], "scenarios": len(spec["scenarios"]), "items": {k: {} for k in keys}}
    rows, unread = [], []
    for name, v in sorted(vendors.items(), key=lambda kv: kv[0].lower()):
        P = (prof["products"].get(name) or {}).get("profile") or {}
        names = sorted({p["name"] for p in v.get("plans", [])})
        base = summary(cells(v, v.get("plans", []), spec, data.get("fx", {})))
        for k in keys:
            e = P.get(k) or {}
            if e.get("state") != "yes":
                continue
            note = e.get("plans", "")
            m = (raw.get(name) or {}).get(k.split("_")[0])
            if base[0] == 0:      # no plan of the product covers a scenario at a published price: there is no total to narrow, so the note needs no reading
                if m is not None:
                    raise SystemExit("capability_plans.json reads a note of a product with no published total: %s %s" % (name, k))
                doc["items"][k][name] = {"plans_counted": "all", "covered": 0, "median_total_usd": None}
                rows.append([name, k, "all", 0, len(spec["scenarios"]), "", note, ""])
                continue
            if note and m is None:
                unread.append((name, k))
                continue
            if m is not None and not note:
                raise SystemExit("capability_plans.json reads a plan note that the profile does not have: %s %s" % (name, k))
            which = "all" if m is None else m["plans"]
            if which != "all":
                bad = [x for x in which if x not in names]
                if bad:
                    raise SystemExit("%s %s: no such plan: %s" % (name, k, ", ".join(bad)))
            counted = v.get("plans", []) if which == "all" else [p for p in v.get("plans", []) if p["name"] in which]
            if which == "all":
                cov, med = base
            else:
                cov, med = summary(cells(v, counted, spec, data.get("fx", {})))
            rec = {"plans_counted": "all" if which == "all" else list(which), "covered": cov, "median_total_usd": med}
            if m is not None:
                rec.update({"note": note, "reading": m["reading"]})
            doc["items"][k][name] = rec
            rows.append([name, k, "all" if which == "all" else "; ".join(which), cov, len(spec["scenarios"]), "" if med is None else "%.2f" % med, note, (m or {}).get("reading", "")])
    if unread:
        raise SystemExit("plan notes with no reading in data/raw/capability_plans.json: " + ", ".join("%s %s" % u for u in unread))
    for n, items in raw.items():
        if n.startswith("_"):
            continue
        for sk in items:
            if short[sk] not in doc["items"] or n not in doc["items"][short[sk]]:
                raise SystemExit("capability_plans.json has a reading for an item the product does not state: %s %s" % (n, sk))
    json.dump(doc, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(CSVOUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["product", "item", "plans_counted", "scenarios_covered", "scenarios", "median_total_usd", "plan_note", "reading"])
        w.writerows(rows)
    narrowed = sum(1 for r in rows if r[2] != "all")
    print("%d product and item pairs; %d priced on a subset of the product's plans" % (len(rows), narrowed))


def load():
    spec, data, _ = inputs()
    doc = json.load(open(OUT, encoding="utf-8"))
    if doc["spec_version"] != spec["spec_version"]:
        raise SystemExit("results/capability_cost.json was computed under spec %s, not %s: run tools/capability_cost.py build" % (doc["spec_version"], spec["spec_version"]))
    return doc


def verify():
    spec, data, _ = inputs()
    doc = load()
    pub = {}
    with open(os.path.join(HERE, "results", "scenario_results.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pub[(r["vendor"], r["scenario"])] = (r["covered"], r["total_usd"], r["plan"], r["billing"])
    n = 0
    for v in data["vendors"]:
        if not v.get("in_scope", True):
            continue
        for sid, r in cells(v, v.get("plans", []), spec, data.get("fx", {})).items():
            got = pub[(v["vendor"], sid)]
            want = ("yes", "%.2f" % r["total_usd"], r["plan"], r["billing"]) if r else ("no", "", got[2], got[3])
            if got != want:
                raise SystemExit("with every plan counted this tool does not give the published cell: %s %s %s %s" % (v["vendor"], sid, got, want))
            n += 1
    summ = {r["vendor"]: r for r in csv.DictReader(open(os.path.join(HERE, "results", "vendor_summary.csv"), encoding="utf-8"))}
    for k, prods in doc["items"].items():
        for name, rec in prods.items():
            s = summ[name]
            if rec["covered"] > int(s["covered"]):
                raise SystemExit("a subset of plans covers more than all plans: %s %s" % (name, k))
            if rec["plans_counted"] == "all" and (rec["covered"] != int(s["covered"]) or ("" if rec["median_total_usd"] is None else "%.2f" % rec["median_total_usd"]) != s["median_total_usd"]):
                raise SystemExit("with every plan counted the figures differ from the main results: %s %s" % (name, k))
            if rec["median_total_usd"] is not None and s["median_total_usd"] and rec["covered"] == int(s["covered"]) and rec["median_total_usd"] + 0.005 < float(s["median_total_usd"]):
                raise SystemExit("fewer plans gave a lower median over the same scenarios: %s %s" % (name, k))
    print("ok  with every plan counted the tool gives the %d published cells; %d product and item pairs checked against the main results" % (n, sum(len(p) for p in doc["items"].values())))


if __name__ == "__main__":
    (build if len(sys.argv) > 1 and sys.argv[1] == "build" else verify)()
