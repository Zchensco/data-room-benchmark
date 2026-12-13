#!/usr/bin/env python3
"""Who provides each product, from the vendor's own legal pages (spec vendor_inclusion.provider_rule).

collect <dir>: reads data/raw/providers.json, finds each quote word for word in the pages saved under <dir> (named <prefix>_<page>.html),
               copies the page it was found on to data/snapshots/<id>/ and writes data/providers.json.
verify:        checks every recorded quote against its saved page again.
A quote that is not found is not recorded: the product's provider is then "not_read". Only type "individual" with a verified quote moves a product out of scope.
"""
import json, os, shutil, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import capabilities as C

RAW = os.path.join(HERE, "data", "raw", "providers.json")
OUT = os.path.join(HERE, "data", "providers.json")
TYPES = ("company", "individual", "not_named", "not_read")
READ_DATE = "2026-12-14"


def find_page(src, prefix, quote):
    for f in sorted(os.listdir(src)):
        if f.startswith(prefix + "_") and f.endswith(".html"):
            raw = open(os.path.join(src, f), encoding="utf-8", errors="ignore").read()
            import re
            vis = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
            text = C.norm(re.sub(r"(?s)<[^>]+>", " ", vis)) + " \n " + C.norm(re.sub(r"(?s)<[^>]+>", " ", raw))
            if C.norm(quote) in text:
                return f
    return None


def collect(src):
    vendors = {v["id"]: v["vendor"] for v in json.load(open(os.path.join(HERE, "data", "vendors.json"), encoding="utf-8"))["vendors"]}
    out, missed = {}, []
    for e in json.load(open(RAW, encoding="utf-8")):
        if e["type"] not in TYPES:
            raise SystemExit("unknown type for " + e["id"])
        name, rec = vendors[e["id"]], {"id": e["id"], "type": e["type"], "provider": e.get("provider", ""), "url": e["url"], "read_date": READ_DATE}
        if e.get("note"):
            rec["note"] = e["note"]
        pairs = [("quote", "snapshot", e.get("quote"), e["url"])] + ([("second_quote", "second_snapshot", e["second_quote"], e["second_url"])] if e.get("second_quote") else [])
        for qk, sk, q, _ in pairs:
            if not q:
                continue
            f = find_page(src, e.get("prefix", e["id"]), q)
            if not f:
                missed.append((name, q[:70]))
                rec.update({"type": "not_read", "provider": "", "note": "a statement was recorded but its quote could not be verified against the saved page"})
                rec.pop("quote", None)
                break
            dst = os.path.join("data", "snapshots", e["id"], "legal-" + f.split("_", 1)[1])
            os.makedirs(os.path.dirname(os.path.join(HERE, dst)), exist_ok=True)
            shutil.copy(os.path.join(src, f), os.path.join(HERE, dst))
            rec[qk], rec[sk] = q, dst
            if qk == "second_quote":
                rec["second_url"] = e["second_url"]
        out[name] = rec
    if set(vendors.values()) - set(out):
        raise SystemExit("no provider entry for: " + ", ".join(sorted(set(vendors.values()) - set(out))))
    json.dump({"read_date": READ_DATE, "products": dict(sorted(out.items(), key=lambda kv: kv[0].lower()))}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    from collections import Counter
    print("%d products: %s" % (len(out), ", ".join("%d %s" % (n, t) for t, n in sorted(Counter(r["type"] for r in out.values()).items()))))
    for m in missed:
        print("  quote not found, recorded as not read:", m)


def load(verify=True):
    doc = json.load(open(OUT, encoding="utf-8"))
    if verify:
        saved = os.path.isdir(C.SNAPROOT)     # the public copy has no saved pages: the quotes are then not re-read
        for n, r in doc["products"].items():
            for qk, sk in (("quote", "snapshot"), ("second_quote", "second_snapshot")):
                if saved and r.get(qk) and not C.found(r[qk], r[sk]):
                    raise SystemExit("provider quote no longer verifies: %s" % n)
            if r["type"] == "individual" and not r.get("quote"):
                raise SystemExit("a product is never moved out of scope without the vendor's words: %s" % n)
    return doc


def out_of_scope(doc):
    """product -> reason, for the products the provider rule moves out of scope."""
    return {n: 'The vendor\'s own site names a private individual as the provider: "%s" (%s). Out of scope from spec 3.3.0 under vendor_inclusion.provider_rule.' % (r["quote"], r["url"])
            for n, r in doc["products"].items() if r["type"] == "individual"}


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "collect":
        collect(sys.argv[2])
    else:
        d = load()
        print("verified %d products; out of scope: %s" % (len(d["products"]), ", ".join(out_of_scope(d)) or "none"))
