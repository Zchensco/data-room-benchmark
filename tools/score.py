#!/usr/bin/env python3
"""Startup Data Room Benchmark scorer.

Reads benchmark/spec.json and data/vendors.json, writes results/*.csv and results/run.json.
Deterministic: the same inputs produce byte-identical outputs. No network, no randomness, no dates
other than the ones stored in the inputs.

    python3 tools/score.py [--data data/vendors.json] [--spec benchmark/spec.json] [--out results]
"""
import argparse
import csv
import hashlib
import json
import math
import os
import statistics

FEATURES = ["F1_gated_link", "F2_viewer_analytics", "F3_page_analytics", "F4_nda_gate",
            "F5_dynamic_watermark", "F6_revoke_expire", "F7_folder_permissions"]


def num(x):
    """A real number or None. Strings such as 'unlimited' and 'not_stated' are not numbers."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def limit_ok(value, need):
    """(passes, flag). A stated number must be >= need. 'unlimited' passes. A limit the vendor does not
    state passes with a flag (spec: evidence_rule.limits)."""
    n = num(value)
    if n is not None:
        return (n >= need, "")
    if isinstance(value, str) and value.strip().lower() == "unlimited":
        return (True, "")
    return (True, "limit_not_stated")


def billed_months(plan, months):
    billing = plan.get("billing")
    if billing == "annual":
        return 12 * math.ceil(months / 12)
    if billing == "one_time":
        return None
    term = num(plan.get("min_term_months")) or 1
    return int(max(months, term))


def price_plan(plan, sc, fx):
    """Return dict(covered, total_usd, reason, stage, flags, ...) for one plan in one scenario.
    stage = how many rule groups the plan passed before failing (used to report the nearest miss)."""
    out = {"plan": plan.get("name", ""), "billing": plan.get("billing", ""), "covered": False,
           "total_usd": None, "flags": [], "reason": "", "stage": 0, "seats": sc["admins"], "billed_months": None,
           "currency": plan.get("currency", "USD"), "total_native": None}
    price = num(plan.get("price"))
    if plan.get("sales_required") or price is None or not plan.get("price_verified", True):
        out["reason"] = "no published price for this plan"
        return out
    out["stage"] = 1
    feats = plan.get("features") or {}
    addon_month = 0.0
    missing = []
    for f in sc["requires"]:
        st = (feats.get(f) or {}).get("state", "not_stated")
        if st == "yes":
            continue
        if st == "addon" and num((feats.get(f) or {}).get("addon_price")) is not None:
            addon_month += num(feats[f]["addon_price"])
            out["flags"].append("addon:" + f)
            continue
        missing.append(f + ("=" + st))
    if missing:
        out["reason"] = "feature not stated for this plan or not included: " + ", ".join(missing)
        return out
    out["stage"] = 2
    # seats
    admins = sc["admins"]
    basis = plan.get("price_basis", "per_plan")
    max_seats = num(plan.get("max_seats"))
    if max_seats is not None and admins > max_seats:
        out["reason"] = "plan allows %d seats, scenario needs %d" % (max_seats, admins)
        return out
    per_month = price
    if basis == "per_seat":
        seats = max(admins, int(num(plan.get("min_seats")) or 1))
        per_month = price * seats
        out["seats"] = seats
    else:
        inc = plan.get("seats_included")
        inc_n = num(inc)
        if inc_n is None and not (isinstance(inc, str) and inc.strip().lower() == "unlimited"):
            if admins > 1:
                out["reason"] = "number of seats in this plan is not stated, scenario needs %d" % admins
                return out
        elif inc_n is not None and admins > inc_n:
            extra = num(plan.get("extra_seat_price"))
            if extra is None:
                out["reason"] = "plan includes %d seats, price for %d is not published" % (inc_n, admins)
                return out
            per_month = price + extra * (admins - inc_n)
            out["flags"].append("extra_seats:%d" % (admins - inc_n))
    out["stage"] = 3
    per_seat_gb = num(plan.get("storage_gb_per_seat"))
    if per_seat_gb and basis == "per_seat":
        # storage comes with each seat: buy enough seats to hold the scenario's storage (spec: price_rule.storage)
        need_seats = int(math.ceil(sc["storage_gb"] / per_seat_gb))
        if need_seats > out["seats"]:
            if max_seats is not None and need_seats > max_seats:
                out["reason"] = "storage is %s GB per seat and the plan allows %d seats, scenario needs %s GB" % (plan.get("storage_gb_per_seat"), max_seats, sc["storage_gb"])
                return out
            out["seats"] = need_seats
            per_month = price * need_seats
            out["flags"].append("seats_bought_for_storage:%d" % need_seats)
    else:
        ok, flag = limit_ok(plan.get("storage_gb"), sc["storage_gb"])
        if not ok:
            extra_gb = num(plan.get("extra_storage_price_per_gb_month"))
            if extra_gb is None:
                out["reason"] = "storage %s GB, scenario needs %s GB" % (plan.get("storage_gb"), sc["storage_gb"])
                return out
            short = sc["storage_gb"] - num(plan.get("storage_gb"))
            per_month += extra_gb * short
            out["flags"].append("extra_storage_gb:%g" % short)
        if flag:
            out["flags"].append("storage_" + flag)
    out["stage"] = 4
    ok, flag = limit_ok(plan.get("max_viewers"), sc["viewers"])
    if not ok:
        pack = plan.get("extra_viewers") or {}
        if num(pack.get("price")) is None or not num(pack.get("size")):
            out["reason"] = "viewer limit %s, scenario needs %s" % (plan.get("max_viewers"), sc["viewers"])
            return out
        packs = int(math.ceil((sc["viewers"] - num(plan.get("max_viewers"))) / num(pack["size"])))
        per_month += packs * num(pack["price"])
        out["flags"].append("extra_viewers:%d" % int(packs * num(pack["size"])))
    if flag:
        out["flags"].append("viewers_" + flag)
    out["stage"] = 5
    if "documents" in sc:
        ok, flag = limit_ok(plan.get("max_documents"), sc["documents"])
        if not ok:
            out["reason"] = "document limit %s, scenario needs %s" % (plan.get("max_documents"), sc["documents"])
            return out
        if flag:
            out["flags"].append("documents_" + flag)
    period = plan.get("price_period", "month")
    bm = billed_months(plan, sc["months"])
    if plan.get("billing") == "one_time" or period == "once":
        term = num(plan.get("term_months"))
        if term is not None and sc["months"] > term:
            out["reason"] = "one-time price covers %d months, scenario needs %d" % (term, sc["months"])
            return out
        total = per_month
        bm = None
    elif period == "year":
        years = math.ceil(sc["months"] / 12)
        total = per_month * years + addon_month * 12 * years
        bm = 12 * years
    else:
        total = (per_month + addon_month) * bm
    cur = plan.get("currency", "USD")
    rate = 1.0 if cur == "USD" else num((fx.get("rates") or {}).get(cur))
    if rate is None:
        out["reason"] = "no exchange rate for " + cur
        return out
    out.update(covered=True, total_native=round(total, 2), total_usd=round(total * rate, 2), billed_months=bm, stage=6)
    return out


def score(spec, data):
    fx = data.get("fx", {})
    rows, summary = [], []
    for v in sorted(data["vendors"], key=lambda x: x["vendor"].lower()):
        if not v.get("in_scope", True):
            continue
        totals, covered_ids = [], []
        for sc in spec["scenarios"]:
            best, nearest = None, None
            not_read = v.get("price_state") == "not_read"
            for p in ([] if not_read else v.get("plans", [])):
                r = price_plan(p, sc, fx)
                if r["covered"]:
                    if best is None or (r["total_usd"], r["plan"], r["billing"]) < (best["total_usd"], best["plan"], best["billing"]):
                        best = r
                elif nearest is None or r["stage"] > nearest["stage"]:
                    nearest = r
            if best is None and nearest is None:
                nearest = {"plan": "", "billing": "", "reason": ("not scored in this run: the vendor's pricing page could not be read on the read date" if not_read
                                                                else "no published price: " + v.get("price_state", "quote_only")),
                           "flags": [], "seats": sc["admins"], "billed_months": None, "currency": "", "total_native": None}
            r = best or nearest
            rows.append({"scenario": sc["id"], "scenario_title": sc["title"], "vendor": v["vendor"],
                         "covered": "yes" if best else "no", "total_usd": ("%.2f" % best["total_usd"]) if best else "",
                         "plan": r["plan"], "billing": r["billing"], "seats": r.get("seats", ""),
                         "billed_months": r.get("billed_months") or "", "currency": r.get("currency", ""),
                         "total_native": ("%.2f" % r["total_native"]) if r.get("total_native") is not None else "",
                         "flags": "; ".join(r.get("flags", [])), "not_covered_reason": "" if best else r["reason"],
                         "pricing_url": v.get("pricing_url", ""), "read_date": v.get("read_date", "")})
            if best:
                totals.append(best["total_usd"])
                covered_ids.append(sc["id"])
        n = len(spec["scenarios"])
        stage_cov = {}
        for stage, ids in spec.get("stages", {}).items():
            if not isinstance(ids, list):
                continue
            got = [float(r["total_usd"]) for r in rows if r["vendor"] == v["vendor"] and r["scenario"] in ids and r["covered"] == "yes"]
            stage_cov[stage] = (len(got), len(ids), min(got) if got else None)
        sect_cov = {}
        for sec in spec.get("sections", []):
            got = [float(r["total_usd"]) for r in rows if r["vendor"] == v["vendor"] and r["scenario"] in sec["scenarios"] and r["covered"] == "yes"]
            sect_cov[sec["id"]] = (len(got), len(sec["scenarios"]), min(got) if got else None, round(statistics.median(got), 2) if got else None)
        summary.append({"vendor": v["vendor"], "covered": len(totals), "scenarios": n,
                        "coverage_rate": round(len(totals) / n, 4),
                        "median_total_usd": round(statistics.median(totals), 2) if totals else None,
                        "min_total_usd": min(totals) if totals else None, "max_total_usd": max(totals) if totals else None,
                        "price_state": v.get("price_state", ""), "pricing_model": v.get("pricing_model", ""),
                        "open_source": v.get("open_source", ""), "free_plan": any(num(p.get("price")) == 0 for p in v.get("plans", [])),
                        "pricing_url": v.get("pricing_url", ""), "read_date": v.get("read_date", ""), "stages": stage_cov, "sections": sect_cov,
                        "covered_ids": covered_ids})
    summary.sort(key=lambda s: (-s["coverage_rate"], s["median_total_usd"] if s["median_total_usd"] is not None else float("inf"), s["vendor"].lower()))
    rank = 0
    for s in summary:
        if s["covered"]:
            rank += 1
            s["rank"] = rank
        else:
            s["rank"] = ""
    order = {s["vendor"]: i for i, s in enumerate(summary)}
    rows.sort(key=lambda r: (r["scenario"], 0 if r["covered"] == "yes" else 1,
                             float(r["total_usd"]) if r["total_usd"] else 0.0, r["vendor"].lower()))
    return summary, rows, order


def write_csv(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def evidence_rows(data):
    out = []
    for v in sorted(data["vendors"], key=lambda x: x["vendor"].lower()):
        e = v.get("price_state_evidence") or {}
        if e.get("quote"):
            out.append({"vendor": v["vendor"], "plan": "", "billing": "", "item": "price_state", "value": v.get("price_state", ""),
                        "quote": e["quote"], "url": e.get("url", ""), "read_date": v.get("read_date", ""), "verified": e.get("verified", "")})
        for p in v.get("plans", []):
            e = p.get("price_evidence") or {}
            if e.get("quote"):
                out.append({"vendor": v["vendor"], "plan": p.get("name", ""), "billing": p.get("billing", ""), "item": "price",
                            "value": "%s %s" % (p.get("price"), p.get("currency", "")), "quote": e["quote"], "url": e.get("url", ""),
                            "read_date": v.get("read_date", ""), "verified": e.get("verified", "")})
            for e in p.get("limits_evidence") or []:
                if e.get("quote"):
                    out.append({"vendor": v["vendor"], "plan": p.get("name", ""), "billing": p.get("billing", ""), "item": "limit:" + str(e.get("field", "")),
                                "value": str(p.get(e.get("field", ""), "")), "quote": e["quote"], "url": e.get("url", ""),
                                "read_date": v.get("read_date", ""), "verified": e.get("verified", "")})
            for f in FEATURES:
                e = (p.get("features") or {}).get(f) or {}
                out.append({"vendor": v["vendor"], "plan": p.get("name", ""), "billing": p.get("billing", ""), "item": f,
                            "value": e.get("state", "not_stated"), "quote": e.get("quote", ""), "url": e.get("url", ""),
                            "read_date": v.get("read_date", ""), "verified": e.get("verified", "")})
    return out


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--data", default=os.path.join(here, "data", "vendors.json"))
    ap.add_argument("--spec", default=os.path.join(here, "benchmark", "spec.json"))
    ap.add_argument("--out", default=os.path.join(here, "results"))
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    data = json.load(open(a.data, encoding="utf-8"))
    summary, rows, _ = score(spec, data)
    os.makedirs(a.out, exist_ok=True)
    flat = []
    for s in summary:
        r = dict(s)
        for stage, (c, n, lo) in s["stages"].items():
            r[stage + "_covered"] = "%d/%d" % (c, n)
            r[stage + "_lowest_usd"] = "" if lo is None else "%.2f" % lo
        for sec, (c, n, lo, med) in s.get("sections", {}).items():
            r[sec + "_covered"] = "%d/%d" % (c, n)
            r[sec + "_median_usd"] = "" if med is None else "%.2f" % med
        for k in ("median_total_usd", "min_total_usd", "max_total_usd"):
            r[k] = "" if r[k] is None else "%.2f" % r[k]
        r["covered_scenarios"] = " ".join(s["covered_ids"])
        flat.append(r)
    stage_cols = []
    for stage, ids in spec.get("stages", {}).items():
        if isinstance(ids, list):
            stage_cols += [stage + "_covered", stage + "_lowest_usd"]
    for sec in spec.get("sections", []):
        stage_cols += [sec["id"] + "_covered", sec["id"] + "_median_usd"]
    write_csv(os.path.join(a.out, "vendor_summary.csv"),
              ["rank", "vendor", "covered", "scenarios", "coverage_rate", "median_total_usd", "min_total_usd", "max_total_usd"] + stage_cols +
              ["price_state", "pricing_model", "open_source", "free_plan", "covered_scenarios", "pricing_url", "read_date"], flat)
    write_csv(os.path.join(a.out, "scenario_results.csv"),
              ["scenario", "scenario_title", "vendor", "covered", "total_usd", "plan", "billing", "seats", "billed_months", "currency",
               "total_native", "flags", "not_covered_reason", "pricing_url", "read_date"], rows)
    write_csv(os.path.join(a.out, "evidence.csv"),
              ["vendor", "plan", "billing", "item", "value", "quote", "url", "read_date", "verified"], evidence_rows(data))
    run = {"benchmark": spec["name"], "spec_version": spec["spec_version"], "data_read_date": data.get("read_date", ""),
           "fx": data.get("fx", {}), "vendors_scored": len(summary), "scenarios": len(spec["scenarios"]),
           "spec_sha256": sha(a.spec), "data_sha256": sha(a.data)}
    with open(os.path.join(a.out, "run.json"), "w", encoding="utf-8") as f:
        json.dump(run, f, indent=2, sort_keys=True)
        f.write("\n")
    for s in summary[:12]:
        print("%-3s %-22s %2d/%d  median %s" % (s["rank"], s["vendor"], s["covered"], s["scenarios"], s["median_total_usd"]))


if __name__ == "__main__":
    main()
