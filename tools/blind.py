#!/usr/bin/env python3
"""Make a blinded copy of the benchmark's data, to try the code of the registered methods on before they are run.

In the copy every product keeps its name and is given the plans of a product drawn at random and the profile of a product
drawn at random, every price is multiplied by a random factor between 0.5 and 2, and feature states and limits are moved at
random between plans. The draws come from the operating system's random source and are not stored. A result computed on the
copy says nothing about any product (spec.methods.registered.procedure.blinded_copy).

The copy holds the spec, the blinded data and the results of score.py, robustness.py and methods.py on it, and a file named
BLINDED that tools/registered.py looks for. Nothing in the benchmark's own directory is written.

    python3 tools/blind.py --out /some/empty/directory
"""
import argparse
import copy
import json
import os
import random
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKER = "BLINDED"
KEEP = ("vendor", "id", "product", "website")                      # what stays with the name
PRICES = ("price", "extra_seat_price", "extra_storage_price_per_gb_month", "extra_storage_price_per_gb", "extra_room_price", "extra_room_price_month", "price_per_seat_per_year", "term_total")
LIMITS = ("seats_included", "storage_gb", "max_viewers")


def blind(data, profile, rng):
    data, profile = copy.deepcopy(data), copy.deepcopy(profile)
    vendors = [v for v in data["vendors"] if v.get("in_scope", True)]
    bodies = [{k: x for k, x in v.items() if k not in KEEP} for v in vendors]
    rng.shuffle(bodies)
    for v, body in zip(vendors, bodies):
        for k in [k for k in v if k not in KEEP]:
            del v[k]
        v.update(copy.deepcopy(body))
    plans = [p for v in vendors for p in v.get("plans") or []]
    for p in plans:
        f = rng.uniform(0.5, 2.0)
        for k in PRICES:
            if isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool):
                p[k] = round(p[k] * f, 2)
        pack = p.get("extra_viewers")
        if isinstance(pack, dict) and isinstance(pack.get("price"), (int, float)):
            pack["price"] = round(pack["price"] * f, 2)
        for e in (p.get("features") or {}).values():
            if isinstance(e, dict) and isinstance(e.get("addon_price"), (int, float)):
                e["addon_price"] = round(e["addon_price"] * f, 2)
    feats = [p.get("features") for p in plans]
    rng.shuffle(feats)
    for p, f in zip(plans, feats):
        p["features"] = f
    for k in LIMITS:
        have = [p for p in plans if k in p]
        vals = [p[k] for p in have]
        rng.shuffle(vals)
        for p, x in zip(have, vals):
            p[k] = x
    names = sorted(profile["products"])
    recs = [profile["products"][n]["profile"] for n in names]
    rng.shuffle(recs)
    for n, r in zip(names, recs):
        profile["products"][n]["profile"] = r
    return data, profile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="a directory outside the benchmark's own; it is emptied first if it is an earlier blinded copy")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if out == HERE or out.startswith(HERE + os.sep):
        raise SystemExit("the blinded copy must be made outside the benchmark's own directory")
    if os.path.exists(out):
        if os.listdir(out) and not os.path.exists(os.path.join(out, MARKER)):
            raise SystemExit("%s is not empty and is not an earlier blinded copy" % out)
        shutil.rmtree(out)
    for sub in ("benchmark", "data", "results"):
        os.makedirs(os.path.join(out, sub))
    open(os.path.join(out, MARKER), "w").write("A blinded copy made by tools/blind.py. Products keep their names and are given data drawn at random. A result computed here says nothing about any product. Never publish.\n")
    shutil.copy(os.path.join(HERE, "benchmark", "spec.json"), os.path.join(out, "benchmark", "spec.json"))
    data = json.load(open(os.path.join(HERE, "data", "vendors.json"), encoding="utf-8"))
    profile = json.load(open(os.path.join(HERE, "data", "profile.json"), encoding="utf-8"))
    data, profile = blind(data, profile, random.SystemRandom())
    json.dump(data, open(os.path.join(out, "data", "vendors.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    json.dump(profile, open(os.path.join(out, "data", "profile.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    quiet = dict(stdout=subprocess.DEVNULL)
    tools = os.path.join(HERE, "tools")
    args = ["--spec", os.path.join(out, "benchmark", "spec.json"), "--out", os.path.join(out, "results")]
    subprocess.run([sys.executable, os.path.join(tools, "score.py"), "--data", os.path.join(out, "data", "vendors.json")] + args, check=True, **quiet)
    subprocess.run([sys.executable, os.path.join(tools, "robustness.py"), "--data", os.path.join(out, "data", "vendors.json")] + args, check=True, **quiet)
    subprocess.run([sys.executable, os.path.join(tools, "methods.py"), "--results", os.path.join(out, "results"), "--profile", os.path.join(out, "data", "profile.json")] + args, check=True, **quiet)
    print("blinded copy in %s" % out)


if __name__ == "__main__":
    main()
