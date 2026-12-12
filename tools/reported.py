#!/usr/bin/env python3
"""Reported prices for products with no published price (spec.reported_prices). Not scored.

    python3 tools/reported.py collect   # read saved source pages, write data/reported_prices.json
    python3 tools/reported.py verify    # check every quote and number against the saved pages

Source pages are saved under data/snapshots_reported/ before collect is run. Nothing here is read by score.py.
"""
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(HERE, "data", "snapshots_reported")
OUT = os.path.join(HERE, "data", "reported_prices.json")
READ_DATE = "2026-12-09"
SOURCE = {"name": "Vendr", "url": "https://www.vendr.com/",
          "basis": "Vendr is a software buying service. It says its figures come from purchases made through its platform."}

MEDIAN = r"Median buyer pays \$([\d,]+) per year"
RANGE = r"Median: \$[\d,]+ \$([\d,]+) \$([\d,]+) Low High"
# (vendor, snapshot, url, scope, scope_note, [(metric, pattern, fields)])
PLAN = [
    ("Datasite", "vendr_marketplace_datasite.html", "https://www.vendr.com/marketplace/datasite", "product", "", [
        ("median annual contract value", MEDIAN, ("value",)), ("lowest and highest annual contract value", RANGE, ("low", "high"))]),
    ("Datasite", "vendr_buyer-guides_datasite.html", "https://www.vendr.com/buyer-guides/datasite", "product", "", [
        ("average annual cost", r"The average cost for Datasite software is about \$([\d,]+) annually\.", ("value",)),
        ("highest price", r"The maximum price for Datasite software is around \$([\d,]+)\.", ("high",))]),
    ("DealRoom", "vendr_marketplace_dealroom.html", "https://www.vendr.com/marketplace/dealroom", "product", "", [
        ("median annual contract value", MEDIAN, ("value",)), ("lowest and highest annual contract value", RANGE, ("low", "high"))]),
    ("DFIN", "vendr_marketplace_donnelley-financial-solutions.html", "https://www.vendr.com/marketplace/donnelley-financial-solutions", "company",
     "All Donnelley Financial Solutions products, not the Venue data room alone.", [
        ("median annual contract value", MEDIAN, ("value",)), ("lowest and highest annual contract value", RANGE, ("low", "high"))]),
    ("DFIN", "vendr_marketplace_donnelley-financial-solutions.html", "https://www.vendr.com/marketplace/donnelley-financial-solutions", "product", "", [
        ("starting range for a data room subscription, per year", r"Subscription models \(for buyers with ongoing data room needs\) typically start around \$([\d,]+)\S\$([\d,]+) annually", ("low", "high"))]),
    ("Diligent", "vendr_marketplace_diligent.html", "https://www.vendr.com/marketplace/diligent", "company",
     "All Diligent products. Most of them are board and governance software, not data rooms.", [
        ("median annual contract value", MEDIAN + r" Based on data from (\d+) purchases", ("value", "sample"))]),
    ("Firmex", "vendr_buyer-guides_firmex.html", "https://www.vendr.com/buyer-guides/firmex", "product", "", [
        ("average annual cost", r"the average cost for Firmex software is about \$([\d,]+) annually\.", ("value",)),
        ("highest price", r"the maximum price for Firmex software is around \$([\d,]+)\.", ("high",))]),
    ("Intralinks", "vendr_marketplace_intralinks.html", "https://www.vendr.com/marketplace/intralinks", "product", "", [
        ("median annual contract value", MEDIAN, ("value",)), ("lowest and highest annual contract value", RANGE, ("low", "high"))]),
]


def page_text(path):
    t = open(path, errors="ignore").read()
    t = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def to_int(s):
    return int(s.replace(",", ""))


def collect():
    entries, problems = [], []
    for vendor, snap, url, scope, note, items in PLAN:
        text = page_text(os.path.join(SNAP, snap))
        upd = re.search(r"Last updated: ([A-Z][a-z]+ \d{4})", text)
        e = {"vendor": vendor, "source": SOURCE["name"], "url": url, "snapshot": "data/snapshots_reported/" + snap, "read_date": READ_DATE,
             "source_updated": upd.group(1) if upd else "", "scope": scope, "scope_note": note, "figures": []}
        for metric, pat, fields in items:
            m = re.search(pat, text, flags=re.I)
            if not m:
                problems.append((vendor, snap, metric))
                continue
            fig = {"metric": metric, "quote": m.group(0)}
            for f, g in zip(fields, m.groups()):
                fig[f + ("" if f == "sample" else "_usd")] = to_int(g)
            e["figures"].append(fig)
        if e["figures"]:
            entries.append(e)
    doc = {"note": "Third-party reported contract prices for products that publish no price. Not scored. See spec.reported_prices.",
           "read_date": READ_DATE, "sources": [SOURCE], "entries": entries}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return entries, problems


def load(verify=True):
    """Entries from data/reported_prices.json. With verify, each figure gets verified = quote found word for word
    in the saved page and every number in the figure appears in the quote."""
    doc = json.load(open(OUT, encoding="utf-8"))
    cache = {}
    for e in doc["entries"]:
        if verify and e.get("snapshot"):
            path = os.path.join(HERE, e["snapshot"])
            if path not in cache:
                cache[path] = page_text(path) if os.path.exists(path) else ""
            for fig in e["figures"]:
                nums = [fig[k] for k in ("value_usd", "low_usd", "high_usd", "sample") if k in fig]
                fig["verified"] = bool(cache[path]) and fig["quote"] in cache[path] and all(
                    (format(n, ",") in fig["quote"]) or (str(n) in fig["quote"]) for n in nums)
    return doc


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if cmd == "collect":
        entries, problems = collect()
        print("%d entries, %d figures written; %d patterns not found" % (len(entries), sum(len(e["figures"]) for e in entries), len(problems)))
        for p in problems:
            print("  not found:", p)
    doc = load()
    bad = [(e["vendor"], f["metric"]) for e in doc["entries"] for f in e["figures"] if not f["verified"]]
    for e in doc["entries"]:
        for f in e["figures"]:
            print("%-10s %-8s %-52s %s" % (e["vendor"], e["scope"], f["metric"], {k: v for k, v in f.items() if k not in ("metric", "quote", "verified")}))
    print("verified %d of %d figures" % (sum(f["verified"] for e in doc["entries"] for f in e["figures"]), sum(len(e["figures"]) for e in doc["entries"])))
    sys.exit(1 if bad else 0)
