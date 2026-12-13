#!/usr/bin/env python3
"""The record of the registered methods: benchmark/registrations.json.

The record is a log. Entries are added to it and nothing in it is rewritten (spec.methods.registered.record).

    python3 tools/registrations.py open                      write the registration: version, dates and the hashes of the spec, the rules, the code and the inputs
    python3 tools/registrations.py save --origin https://…   ask the Internet Archive's Wayback Machine to save the published files, check each saved copy, and add it
    python3 tools/registrations.py amend --reason "…"        a registered code file had to change before the run: add the new hashes and the reason
    python3 tools/registrations.py ran                       after the run: add the time of the run and the hashes of the results
    python3 tools/registrations.py readback                  read again the copies the archive did not serve yet when they were saved, and add their hashes
    python3 tools/registrations.py note --text "…"           add a dated note that explains something in the record
    python3 tools/registrations.py verify                    no network: the record agrees with the files in this directory

Only "save" and "readback" use the network. "save" sends the public address of each page to web.archive.org and nothing else, and "readback"
only reads copies the archive already holds.
"""
import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import registered as R  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(HERE, "benchmark", "registrations.json")
CODE = ("tools/registered.py", "tools/registered.js", "tools/test_registered.py", "tools/test_registered.js", "tools/registered_fixture.json", "tools/blind.py",
        "tools/score.py", "tools/calc.js", "tools/robustness.py", "tools/methods.py")
PAGES = ("methods/registered.html", "methods/worst-case.html", "methods/rank-intervals.html", "methods/disclosure-rate.html", "methods/team-growth.html")
# the published copy of every registered code file is saved: data/<name> on the site is tools/<name> here, byte for byte
RULE_FILES = ("data/spec.json",) + tuple("data/" + os.path.basename(f) for f in CODE)
INPUT_FILES = ("data/scenario_results.csv", "data/vendors.json", "data/profile.json")
# the working files the methods read. data/vendors.json and data/profile.json here carry working fields that the published copies leave out
# (build_site.py: source_batch, notes, left_out_plans and overrides of a vendor; snapshot, verified and note of a profile entry), so their hashes
# are not the hashes of the published files: the published copies are the ones in the archive, each with its own hash.
INPUTS = ("results/scenario_results.csv", "results/vendor_summary.csv", "results/run.json", "results/robustness.json", "results/methods.json", "data/vendors.json", "data/profile.json")
RESULT_FILES = ("data/registered.json", "data/registered.csv")
UA = "Mozilla/5.0 (compatible; archive-request)"
NOTE = ("The record of the registered methods (spec.methods.registered). A registration is written when the rules are fixed, the archived copies are added when "
        "the Internet Archive has saved them, and the run is added when the methods have been run. Entries are added and nothing is rewritten.")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load():
    return json.load(open(PATH, encoding="utf-8")) if os.path.exists(PATH) else {"note": NOTE, "registrations": []}


def store(rec):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
        f.write("\n")


def spec():
    return json.load(open(os.path.join(HERE, "benchmark", "spec.json"), encoding="utf-8"))


def current(rec, sp):
    rsha = R.rules_sha256(sp)
    return next((r for r in rec["registrations"] if r["rules_sha256"] == rsha), None)


def code_now(r):
    """The hash each registered code file should have now: the registered one, or the one of the latest amendment."""
    return R.code_expected(r)


def hashes(files):
    return {f: R.file_sha256(os.path.join(HERE, f)) for f in files}


def cmd_open(a):
    rec, sp = load(), spec()
    if current(rec, sp):
        raise SystemExit("these rules are already registered")
    proc, reg = sp["methods"]["registered"]["procedure"], sp["methods"]["registered"]
    if os.path.exists(os.path.join(HERE, "results", "registered.json")):
        raise SystemExit("results/registered.json exists: a registration is opened before the run, not after it")
    if now()[:10] < proc["registered_on"] and not a.early:
        raise SystemExit("it is %s UTC and the spec gives %s as the day of registration: open the registration on that day" % (now(), proc["registered_on"]))
    if now()[:10] > proc["registered_on"]:
        raise SystemExit("it is %s UTC and the spec gives %s as the day of registration. The rules were not published on that day: register them in a new spec version that carries its own day" % (now(), proc["registered_on"]))
    rec["registrations"].append({
        "id": "R%d" % (len(rec["registrations"]) + 1), "methods": sorted(reg["methods"], key=lambda k: int(re.sub(r"\D", "", k.split("_")[0]))),
        "spec_version": sp["spec_version"], "registered_on": proc["registered_on"], "run_not_before": proc["run_not_before"], "opened_at": now(),
        "spec_sha256": R.file_sha256(os.path.join(HERE, "benchmark", "spec.json")), "rules_sha256": R.rules_sha256(sp),
        "code_sha256": hashes(CODE), "inputs_sha256": hashes(INPUTS),
        "inputs_note": "Hashes of the working files the methods read. data/vendors.json and data/profile.json in the working directory carry working fields that the published copies leave out, so the published copies have other hashes: each is listed under archived.",
        "archived": [], "amendments": [], "run": None})
    store(rec)
    print("registration %s opened for spec %s: %s" % (rec["registrations"][-1]["id"], sp["spec_version"], ", ".join(rec["registrations"][-1]["methods"])))


def fetch(url, timeout=180):
    """Returns the final address, the body as the server stored it (gzip undone) and the content encoding the archive reported."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body, enc = r.read(), (r.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip" or (not enc and body[:2] == b"\x1f\x8b"):
            body, enc = gzip.decompress(body), ""
        return r.geturl(), body, enc


def stamp(ts):
    return "%s-%s-%sT%s:%s:%sZ" % (ts[:4], ts[4:6], ts[6:8], ts[8:10], ts[10:12], ts[12:14])


def read_back(ts, url, site, path, wait=20):
    """The entry for the copy the archive holds at ts: its address, its time, the hash of the file it holds and whether that is the local file."""
    raw, enc = None, ""
    for attempt in range(3):
        try:
            final, raw, enc = fetch("https://web.archive.org/web/%sid_/%s" % (ts, url))
            got = re.search(r"/web/(\d{14})", final)
            if got:
                ts = got.group(1)      # the archive answers with the capture nearest to the time asked for
            break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print("    reading the saved copy, attempt %d failed: %s" % (attempt + 1, e))
            time.sleep(wait)
    local = os.path.join(site, path)
    lsha = R.file_sha256(local) if os.path.exists(local) else None
    entry = {"url": url, "archive_url": "https://web.archive.org/web/%s/%s" % (ts, url), "archived_at": stamp(ts)}
    if raw is not None and not enc:
        entry["sha256"] = hashlib.sha256(raw).hexdigest()
        entry["same_as_local_build"] = entry["sha256"] == lsha
    elif raw is not None:
        entry["not_hashed"] = "the archive holds the file in the content encoding %s, which this tool does not undo" % enc
    return entry


def save_one(origin, path, site, wait, not_before):
    """Ask the Wayback Machine to save origin/path. Returns the entry to add, or None when no copy newer than not_before was made."""
    url = origin.rstrip("/") + "/" + path
    ts = None
    for attempt in range(3):
        try:
            final, _, _ = fetch("https://web.archive.org/save/" + url)
            got = re.search(r"/web/(\d{14})", final)
            if got and stamp(got.group(1)) >= not_before:
                ts = got.group(1)
                break
            print("    attempt %d: %s" % (attempt + 1, "the archive answered with an older copy" if got else "no copy address in the answer"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print("    attempt %d failed: %s" % (attempt + 1, e))
        time.sleep(wait)
    if not ts:
        return None
    time.sleep(3)
    return read_back(ts, url, site, path, wait)


def cmd_save(a):
    rec, sp = load(), spec()
    r = current(rec, sp)
    if not r:
        raise SystemExit("open the registration first")
    site = os.path.join(HERE, "site")
    after = a.stage == "results"
    if after and not r.get("run"):
        raise SystemExit("the run is not on record: use 'ran' first")
    todo = [("result", p) for p in RESULT_FILES] + [("page", p) for p in PAGES] if after else \
           [("spec" if p == "data/spec.json" else "code", p) for p in RULE_FILES] + [("input", p) for p in INPUT_FILES] + [("page", p) for p in PAGES]
    if a.only:
        todo = [t for t in todo if t[1] in a.only]
    target = r["run"].setdefault("archived", []) if after else r["archived"]
    since = r["run"]["run_at"] if after else r["opened_at"]
    if not after and r.get("run"):
        raise SystemExit("the run is on record: nothing more is added to the copies saved before it")
    done = {e["url"] for e in target}
    failed = 0
    for what, path in todo:
        url = a.origin.rstrip("/") + "/" + path
        if url in done:
            continue
        print("  saving %s" % url)
        e = save_one(a.origin, path, site, a.wait, since)
        if not e:
            failed += 1
            print("    not saved")
            continue
        e = dict(what=what, **e)
        if what == "spec" and e.get("sha256") != r["spec_sha256"]:
            print("    the saved copy is not the registered spec: %s" % e.get("sha256"))
            failed += 1
            continue
        target.append(e)
        store(rec)
        print("    %s  %s" % (e["archive_url"], "same bytes as the local build" if e.get("same_as_local_build") else "saved"))
        time.sleep(a.wait)
    print("%d saved, %d not saved" % (len(target), failed))
    if failed:
        raise SystemExit(1)


def cmd_ran(a):
    rec, sp = load(), spec()
    r = current(rec, sp)
    if not r:
        raise SystemExit("no registration for these rules")
    if r.get("run"):
        raise SystemExit("the run is already on record")
    res = os.path.join(HERE, "results", "registered.json")
    if not os.path.exists(res):
        raise SystemExit("results/registered.json does not exist")
    rep = json.load(open(res, encoding="utf-8"))
    if rep.get("blinded") or rep.get("rules_sha256") != r["rules_sha256"]:
        raise SystemExit("results/registered.json was not computed on the published data with the registered rules")
    at = now()
    if at < r["run_not_before"]:
        raise SystemExit("it is %s: before the registered time %s" % (at, r["run_not_before"]))
    first = min([e["archived_at"] for e in r["archived"] if e["what"] == "spec" and e.get("sha256") == r["spec_sha256"]] or ["9999"])
    if at <= first:
        raise SystemExit("no archived copy of the registered spec is dated before now")
    now_code, now_in = hashes(r["code_sha256"]), hashes(r["inputs_sha256"])
    if now_code != code_now(r):
        raise SystemExit("a registered code file is not the registered or amended file: %s. Use 'amend' with the reason first." % sorted(f for f in now_code if now_code[f] != code_now(r)[f]))
    r["run"] = {"run_at": at, "spec_version": rep["spec_version"], "read_date": rep.get("read_date"),
                "results_sha256": {f: R.file_sha256(os.path.join(HERE, "results", f)) for f in ("registered.json", "registered.csv")},
                "code_unchanged_since_registration": now_code == r["code_sha256"],
                "inputs_unchanged_since_registration": now_in == r["inputs_sha256"],
                "inputs_changed": sorted(f for f in now_in if now_in[f] != r["inputs_sha256"][f]),
                "checks": rep.get("checks", {}), "archived": []}
    store(rec)
    print("run recorded at %s; code unchanged since registration: %s; inputs unchanged: %s" % (
        at, r["run"]["code_unchanged_since_registration"], r["run"]["inputs_unchanged_since_registration"]))


def cmd_amend(a):
    rec, sp = load(), spec()
    r = current(rec, sp)
    if not r:
        raise SystemExit("no registration for these rules")
    if r.get("run"):
        raise SystemExit("the run is on record: the registered code is what ran, and nothing is amended after it")
    want, got = code_now(r), hashes(r["code_sha256"])
    changed = {f: got[f] for f in got if got[f] != want[f]}
    if not changed:
        raise SystemExit("no registered code file differs from the record")
    if len(a.reason.strip()) < 20:
        raise SystemExit("give the reason in a full sentence")
    r.setdefault("amendments", []).append({"at": now(), "reason": a.reason.strip(), "files": changed})
    store(rec)
    print("amendment recorded for %s" % ", ".join(sorted(changed)))


def cmd_readback(a):
    """The hash of each archived copy that has none on record, because the archive did not serve the copy yet when it was saved.

    The entry of the copy stays as it is. The reading is a new entry under read_back: the time of the reading, the address of the copy and the hash
    of the file the archive holds at exactly that address."""
    rec, sp = load(), spec()
    r = current(rec, sp)
    if not r:
        raise SystemExit("open the registration first")
    read = {b["archive_url"] for b in r.get("read_back", [])}
    todo = [e for e in r["archived"] + ((r.get("run") or {}).get("archived") or [])
            if not e.get("sha256") and not e.get("not_hashed") and e["archive_url"] not in read]
    failed = 0
    for e in todo:
        ts = re.search(r"/web/(\d{14})/", e["archive_url"]).group(1)
        print("  reading %s" % e["archive_url"])
        try:
            final, raw, enc = fetch("https://web.archive.org/web/%sid_/%s" % (ts, e["url"]))
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            print("    not read: %s" % err)
            failed += 1
            continue
        got = re.search(r"/web/(\d{14})", final)
        if not got or got.group(1) != ts:
            # the archive answers with the nearest capture when it does not hold the one asked for: that is another copy, not this one
            print("    the archive answered with %s, not with the copy of %s: nothing is added" % (("the copy of " + got.group(1)) if got else "no copy", ts))
            failed += 1
            continue
        if enc:
            print("    the archive holds the file in the content encoding %s, which this tool does not undo: nothing is added" % enc)
            failed += 1
            continue
        b = {"at": now(), "url": e["url"], "archive_url": e["archive_url"], "sha256": hashlib.sha256(raw).hexdigest()}
        r.setdefault("read_back", []).append(b)
        store(rec)
        print("    %s" % b["sha256"])
        time.sleep(a.wait)
    print("%d read, %d not read" % (len(todo) - failed, failed))
    if failed:
        raise SystemExit(1)


def cmd_note(a):
    """A dated note that explains something in the record. It changes no hash, no date and no rule: the entries it speaks of stay as they are."""
    rec, sp = load(), spec()
    r = current(rec, sp)
    if not r:
        raise SystemExit("open the registration first")
    text = " ".join(a.text.split())
    if len(text) < 40:
        raise SystemExit("write the note in full sentences")
    r.setdefault("notes", []).append({"at": now(), "text": text})
    store(rec)
    print("note added to registration %s" % r["id"])


def cmd_verify(a):
    rec, sp = load(), spec()
    bad = []
    r = current(rec, sp)
    if not r:
        bad.append("the rules in the spec are not registered")
    else:
        if r["spec_version"] == sp["spec_version"] and r["spec_sha256"] != R.file_sha256(os.path.join(HERE, "benchmark", "spec.json")):
            bad.append("benchmark/spec.json is not the registered file")
        run = r.get("run")
        if not run:
            # until the run, the code and the inputs are the registered ones (or the code is amended, with a reason)
            for f, h in code_now(r).items():
                if R.file_sha256(os.path.join(HERE, f)) != h:
                    bad.append("%s is not the registered file and no amendment records the change" % f)
            for f, h in r.get("inputs_sha256", {}).items():
                if R.file_sha256(os.path.join(HERE, f)) != h:
                    bad.append("%s changed since registration" % f)
        for e in r["archived"] + ((run or {}).get("archived") or []):
            if not re.match(r"^https://web\.archive\.org/web/\d{14}/https://", e.get("archive_url", "")):
                bad.append("not an archive address: %s" % e.get("archive_url"))
            if e["what"] == "spec" and e.get("sha256") != r["spec_sha256"]:
                bad.append("the archived spec is not the registered spec")
        for e in r["archived"]:
            if e["archived_at"] < r["opened_at"]:
                bad.append("a copy is dated before the registration was opened: %s" % e["archive_url"])
            if run and e["archived_at"] >= run["run_at"]:
                bad.append("a copy listed as saved before the run is dated after it: %s" % e["archive_url"])
        listed = {e["archive_url"]: e for e in r["archived"] + ((run or {}).get("archived") or [])}
        for b in r.get("read_back", []):
            e = listed.get(b.get("archive_url"))
            if not e:
                bad.append("a reading is of a copy that is not listed: %s" % b.get("archive_url"))
                continue
            if not re.match(r"^[0-9a-f]{64}$", b.get("sha256") or ""):
                bad.append("a reading carries no hash: %s" % b["archive_url"])
            if e.get("sha256") and e["sha256"] != b.get("sha256"):
                bad.append("a reading gives another hash than the one taken when the copy was saved: %s" % b["archive_url"])
            if b.get("at", "") < e["archived_at"]:
                bad.append("a reading is dated before its copy: %s" % b["archive_url"])
            if e["what"] == "spec" and b.get("sha256") != r["spec_sha256"]:
                bad.append("the archived spec is not the registered spec")
        for n in r.get("notes", []):
            if not n.get("at") or len(n.get("text") or "") < 40:
                bad.append("a note has no date or no text")
        res = os.path.join(HERE, "results", "registered.json")
        resdir = os.path.join(HERE, "results")
        kept = os.path.join(HERE, "benchmark", "registered_runs", r["id"], "results")
        if not os.path.exists(res) and os.path.exists(os.path.join(kept, "registered.json")):
            # a later spec version changed the product set: the run is kept as a record, with its files unchanged in its own folder
            res, resdir = os.path.join(kept, "registered.json"), kept
        if os.path.exists(res):
            if not run:
                bad.append("results/registered.json exists and the run is not on record")
            else:
                if run["run_at"] < r["run_not_before"]:
                    bad.append("the run is recorded before the registered time")
                first = min([e["archived_at"] for e in r["archived"] if e["what"] == "spec"] or ["9999"])
                if run["run_at"] <= first:
                    bad.append("the run is recorded before the spec was archived")
                same_read = json.load(open(res, encoding="utf-8")).get("read_date") == run.get("read_date")
                for f, h in run["results_sha256"].items():
                    if same_read and R.file_sha256(os.path.join(resdir, f)) != h:
                        bad.append("results/%s is not the file of the recorded run" % f)
        elif run:
            bad.append("a run is on record and results/registered.json is missing")
    if bad:
        for b in bad:
            print("FAIL", b)
        raise SystemExit(1)
    n = len(r["archived"])
    print("registration %s: rules, spec and %d code files as registered%s; %d archived cop%s; run %s" % (
        r["id"], len(r["code_sha256"]), (" (%d amended)" % len(r["amendments"])) if r.get("amendments") else "", n, "y" if n == 1 else "ies",
        ("at " + r["run"]["run_at"]) if r.get("run") else "not yet"))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("open")
    s.add_argument("--early", action="store_true", help="for tests only: open before the day the spec gives")
    s.set_defaults(fn=cmd_open)
    s = sub.add_parser("save")
    s.add_argument("--origin", required=True)
    s.add_argument("--stage", default="rules", choices=["rules", "results"])
    s.add_argument("--wait", type=float, default=20.0, help="seconds between requests to the archive")
    s.add_argument("--only", nargs="*", default=[], help="only these paths, for example data/spec.json")
    s.set_defaults(fn=cmd_save)
    s = sub.add_parser("amend")
    s.add_argument("--reason", required=True)
    s.set_defaults(fn=cmd_amend)
    sub.add_parser("ran").set_defaults(fn=cmd_ran)
    s = sub.add_parser("readback")
    s.add_argument("--wait", type=float, default=5.0, help="seconds between requests to the archive")
    s.set_defaults(fn=cmd_readback)
    s = sub.add_parser("note")
    s.add_argument("--text", required=True)
    s.set_defaults(fn=cmd_note)
    sub.add_parser("verify").set_defaults(fn=cmd_verify)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
