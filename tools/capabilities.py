#!/usr/bin/env python3
"""Product profile (spec 2.4.0): sixteen further capabilities per product, from the vendor's own pages. Not scored.

    python3 tools/capabilities.py collect     # merge data/raw/profile-*.json, verify every quote, write data/profile.json and results/profile.csv
    python3 tools/capabilities.py verify      # re-check the quotes in data/profile.json against the saved pages

A yes or no is kept only when its quote is found word for word in the saved copy of the vendor's page. Anything else is
published as not_stated. score.py does not read this file.
"""
import csv, glob, html, json, os, re, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT, CSVOUT = os.path.join(HERE, "data", "profile.json"), os.path.join(HERE, "results", "profile.csv")
SNAPROOT = os.path.join(HERE, "data", "snapshots")


def keys():
    spec = json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))
    return list(spec["profile"]["fields"]), spec


def norm(s):
    s = html.unescape(s)
    for a, b in ((" ", " "), ("​", ""), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"')):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip().lower()


def plain(x):
    """Value and plan notes are the reader's summary, not quotes: keep them free of long dashes."""
    x = re.sub(r"(?<=\d)\s*[\u2013\u2014]\s*(?=\d)", " to ", str(x or "").strip())
    return re.sub(r"\s*[\u2013\u2014]\s*", ": ", x)


CERT = re.compile(r"certif|attest|audit|accredit|\breport", re.I)
_cache = {}


def page_text(rel):
    if rel not in _cache:
        full = os.path.join(HERE, rel)
        if not rel or not os.path.isfile(full) or not os.path.realpath(full).startswith(os.path.realpath(SNAPROOT)):
            _cache[rel] = None
        else:
            raw = open(full, encoding="utf-8", errors="ignore").read()
            visible = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
            _cache[rel] = norm(re.sub(r"(?s)<[^>]+>", " ", visible)) + " \n " + norm(re.sub(r"(?s)<[^>]+>", " ", raw))
    return _cache[rel]


def found(quote, rel):
    t = page_text(rel)
    return bool(t) and bool(quote) and norm(quote) in t


def collect():
    ks, spec = keys()
    data = json.load(open(os.path.join(HERE, "data", "vendors.json"), encoding="utf-8"))
    names = {v["id"]: v["vendor"] for v in data["vendors"] if v.get("in_scope", True)}   # a product out of scope has no profile
    got, dropped, recast = {}, [], []
    for f in sorted(glob.glob(os.path.join(HERE, "data", "raw", "profile-*.json"))):
        for v in json.load(open(f, encoding="utf-8")):
            if v.get("id") not in names:
                continue
            prof = {}
            for k in ks:
                e = dict((v.get("profile") or {}).get(k) or {})
                st = e.get("state", "not_stated")
                if st not in ("yes", "no"):
                    prof[k] = {"state": "not_stated", "note": str(e.get("note", ""))[:240]}
                    continue
                dom = re.sub(r"^https?://", "", str(e.get("url", ""))).split("/")[0]
                if not dom or len(e.get("quote", "")) > 300 or not found(e.get("quote", ""), e.get("snapshot", "")):
                    dropped.append((names[v["id"]], k, st))
                    prof[k] = {"state": "not_stated", "note": "a statement was recorded but its quote could not be verified against the saved page"}
                    continue
                if k == "P11_certifications" and st == "yes" and not CERT.search(e["quote"]):
                    # spec.profile.P11_reading: compliance or readiness wording is not a certification; the wording is kept and shown
                    recast.append(names[v["id"]])
                    prof[k] = {"state": "not_stated", "related_quote": e["quote"].strip(), "url": e["url"], "snapshot": e["snapshot"],
                               "note": "the page words this as compliance with a standard, not as a certification or audit of the vendor"}
                    continue
                prof[k] = {"state": st, "value": plain(e.get("value", "")), "plans": plain(e.get("plans", "")), "quote": e["quote"].strip(), "url": e["url"],
                           "snapshot": e["snapshot"], "method": e.get("method", "curl"), "verified": True}
            got[names[v["id"]]] = {"id": v["id"], "read_date": v.get("read_date", data["read_date"]), "pages_read": v.get("pages_read", []), "profile": prof}
    doc = {"spec_version": spec["spec_version"], "read_date": data["read_date"], "fields": spec["profile"]["fields"], "products": dict(sorted(got.items(), key=lambda kv: kv[0].lower()))}
    json.dump(doc, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(CSVOUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["product", "item", "state", "value", "plans", "quote", "url", "read_date"])
        for n, d in doc["products"].items():
            for k in ks:
                e = d["profile"][k]
                w.writerow([n, k, e["state"], e.get("value", ""), e.get("plans", ""), e.get("quote", ""), e.get("url", ""), d["read_date"]])
    total = len(got) * len(ks)
    yes = sum(1 for d in got.values() for e in d["profile"].values() if e["state"] == "yes")
    no = sum(1 for d in got.values() for e in d["profile"].values() if e["state"] == "no")
    print("%d products, %d items: %d yes, %d no, %d not stated; %d statements dropped for an unverified quote" % (len(got), total, yes, no, total - yes - no, len(dropped)))
    for d in dropped[:60]:
        print("  dropped:", d)
    if recast:
        print("  P11 recorded as not stated because the quote is compliance wording:", ", ".join(sorted(recast)))
    missing = sorted(set(names.values()) - set(got))
    if missing:
        print("  no profile yet for:", ", ".join(missing))


def load(verify=True):
    if not os.path.exists(OUT):
        return None
    doc = json.load(open(OUT, encoding="utf-8"))
    if verify and os.path.isdir(SNAPROOT):
        for n, d in doc["products"].items():
            for k, e in d["profile"].items():
                if e["state"] in ("yes", "no") and not found(e.get("quote", ""), e.get("snapshot", "")):
                    raise SystemExit("profile quote no longer verifies: %s %s" % (n, k))
    return doc


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        collect()
    else:
        d = load()
        print("no data/profile.json yet" if d is None else "verified %d products" % len(d["products"]))
