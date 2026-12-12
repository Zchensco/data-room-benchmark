#!/usr/bin/env python3
"""Public-sector contract award records for data rooms (spec.public_contracts). Not scored.

    python3 tools/contracts.py collect   # read saved official records, write data/public_contracts.json and results/public_contracts.csv
    python3 tools/contracts.py verify    # check every shown value against the saved records

The official records are saved under data/snapshots_contracts/ before collect is run:
  UK   https://www.contractsfinder.service.gov.uk/api/rest/2/get_published_notice/json/<notice id>
  US   https://api.usaspending.gov/api/v2/awards/<award id>/
  EU   https://ted.europa.eu/en/notice/<publication number>/html
  AU   https://api.tenders.gov.au/ocds/findById/<contract notice number>
Nothing here is read by score.py.
"""
import csv
import datetime
import html
import json
import os
import re
import sys
import zoneinfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(HERE, "data", "snapshots_contracts")
OUT = os.path.join(HERE, "data", "public_contracts.json")
CSV = os.path.join(HERE, "results", "public_contracts.csv")
READ_DATE = "2026-12-09"
SOURCE_READ = {"au": "2026-12-10", "ft": "2026-12-11"}  # sources read on a later day than READ_DATE

SOURCES = {
    "uk": {"name": "UK Contracts Finder", "url": "https://www.contractsfinder.service.gov.uk/", "publisher": "UK Government, Cabinet Office",
           "record_url": "https://www.contractsfinder.service.gov.uk/notice/%s"},
    "us": {"name": "USAspending.gov", "url": "https://www.usaspending.gov/", "publisher": "US Department of the Treasury",
           "record_url": "https://www.usaspending.gov/award/%s"},
    "eu": {"name": "TED, Tenders Electronic Daily", "url": "https://ted.europa.eu/", "publisher": "Publications Office of the European Union",
           "record_url": "https://ted.europa.eu/en/notice/-/detail/%s"},
    "ft": {"name": "UK Find a Tender", "url": "https://www.find-tender.service.gov.uk/", "publisher": "UK Government, Cabinet Office",
           "record_url": "https://www.find-tender.service.gov.uk/Notice/%s"},
    "au": {"name": "AusTender", "url": "https://www.tenders.gov.au/", "publisher": "Australian Government, Department of Finance",
           "record_url": "https://www.tenders.gov.au/Cn/Show/%s"},
}
SEARCHES = [
    {"source": "UK Contracts Finder", "date": READ_DATE, "what": "Awarded contract notices for the phrases virtual data room, data room and VDR, and for the names Brainloop, Datasite, Donnelley Financial, Diligent Boardbooks, EthosData, Firmex, iDeals, Imprima, Intralinks, Merrill Corporation, ShareVault and SmartRoom."},
    {"source": "TED, Tenders Electronic Daily", "date": READ_DATE, "what": "Contract award notices by winner name: Brainloop, Datasite, Diligent, EthosData, Firmex, iDeals, Imprima, Intralinks, Merrill, ShareVault, SmartRoom."},
    {"source": "AusTender", "date": "2026-12-10", "what": "Contract notices returned by the keyword search for the phrases virtual data room, data room and VDR, and for the names Ansarada, Intralinks and Datasite. The names Firmex, iDeals, ShareVault, Imprima and Donnelley Financial returned no contract notice."},
    {"source": "UK Find a Tender", "date": "2026-12-11", "what": "Notices of every type returned by the keyword search for the phrases virtual data room, data room and dataroom: 107 notices. One is a contract for a data room. The others are tenders and awards for other things that mention the data room bidders were given."},
    {"source": "USAspending.gov", "date": READ_DATE, "what": "Federal contract awards from 1 October 2019 by recipient name: Brainloop, Datasite, DealRoom, Diligent, Donnelley Financial, EthosData, Firmex, iDeals, Imprima, Intralinks, Locklizard, Merrill Communications, ShareVault, SmartRoom."},
]
# (source, record id, supplier shown, benchmark product or "", buyer shown, use note)
INCLUDED = [
    ("uk", "f12fc328-a84f-4b60-b079-eee9d957f04d", "Ansarada", "Ansarada", "Ofgem", ""),
    ("uk", "b738b694-6471-45d5-9c13-8cd29927ba22", "Avenca", "", "Department for Transport", "One-year renewal. The notice gives a total contract value of £31,189."),
    ("eu", "580166-2025", "Brainloop", "Brainloop", "Erste Abwicklungsanstalt", "The notice is in German: provision of a Brainloop data room as a web service."),
    ("uk", "1f0f9406-8736-494c-ae90-58bcfd7452cc", "HighQ", "", "Atamis Ltd", "The description calls it a collaboration and document management site."),
    ("uk", "d1f2beba-a128-4e7b-ad8a-a4783e9bc33c", "Imprima", "Imprima", "High Speed Two (HS2) Ltd", "An online deposit site for the documents of a parliamentary bill, not a deal room."),
    ("uk", "f16f828d-0ee8-46ea-93b8-d7bbead4058e", "Intralinks", "Intralinks", "UK Shared Business Services", "For the sale of a student loan book."),
    ("uk", "43bf152f-6e87-408a-8b99-49a3493fe257", "Intralinks", "Intralinks", "Gambling Commission", ""),
    ("uk", "c6466ab8-9f64-42f1-89b3-f125ccac24fc", "Intralinks", "Intralinks", "Bank of England", ""),
    ("uk", "860e4d12-0de3-4f93-99ec-8b78cd1b0d3c", "Intralinks", "Intralinks", "Bank of England", ""),
    ("uk", "3b351082-5c10-4fb0-837b-1e60a2a13ddd", "Knovos", "", "Home Office", ""),
    ("us", "CONT_AWD_FA301623P0115_9700_-NONE-_-NONE-", "Locklizard", "Locklizard", "US Department of the Air Force", "Document security software."),
    ("us", "CONT_AWD_FA301626P0022_9700_-NONE-_-NONE-", "Locklizard", "Locklizard", "US Department of the Air Force", "Document security software: enterprise annual licence with add-ons, training and support."),
    ("ft", "109467-2026", "Datasite", "Datasite", "Department for Transport (UK)", "For the Lower Thames Crossing transaction. Awarded without competition, below the threshold. Value without VAT; the notice gives GBP 132,000 including VAT."),
    ("au", "CN2308411", "Ansarada", "Ansarada", "Department of Health (Australia)", "The notice describes the purchase as IT services."),
    ("au", "CN3414764", "Ansarada", "Ansarada", "Department of Finance (Australia)", ""),
    ("au", "CN3451901", "Ansarada", "Ansarada", "Department of Finance (Australia)", "For the sale of a government building."),
    ("au", "CN3489696", "Ansarada", "Ansarada", "Department of Finance (Australia)", ""),
    ("au", "CN3750583", "Ansarada", "Ansarada", "Department of Finance (Australia)", "The notice describes the purchase as storage."),
    ("au", "CN3922115", "Ansarada", "Ansarada", "Department of Climate Change, Energy, the Environment and Water (Australia)", ""),
    ("au", "CN3981163", "Ansarada", "Ansarada", "Department of Agriculture, Fisheries and Forestry (Australia)", ""),
    ("au", "CN4045893", "Ansarada", "Ansarada", "Department of Agriculture, Fisheries and Forestry (Australia)", "Six-month term."),
    ("au", "CN4091475", "Ansarada", "Ansarada", "Department of Health and Aged Care (Australia)", ""),
    ("au", "CN4116918", "Ansarada", "Ansarada", "Department of Agriculture, Fisheries and Forestry (Australia)", "Six-month term."),
    ("au", "CN4150651", "Ansarada", "Ansarada", "Department of Agriculture, Fisheries and Forestry (Australia)", "Six-month term."),
    ("au", "CN3852194", "Gulanga Group", "", "Australian Taxation Office", "A reseller. The notice names a virtual data room and does not name the product."),
    ("au", "CN3500334", "Intralinks", "Intralinks", "Department of the Treasury (Australia)", "The notice describes the purchase as data services."),
    ("au", "CN3689879", "Intralinks", "Intralinks", "Department of the Treasury (Australia)", "The notice describes the purchase as data services."),
    ("au", "CN3983292", "Intralinks", "Intralinks", "Department of the Treasury (Australia)", "The notice describes the purchase as data services."),
    ("au", "CN4251266", "Intralinks", "Intralinks", "Department of the Treasury (Australia)", "The notice describes the purchase as data services."),
    ("au", "CN3459009", "Minter Ellison", "", "Department of Home Affairs (Australia)", "A law firm. The notice names virtual data room services and does not name the product."),
]
# (source, record id, supplier shown, reason)
LEFT_OUT = [
    ("uk", "6192ec66-4482-4e4d-b77c-5db3c2a8d6c8", "Brainloop", "The notice is for board papers, a different product of the supplier."),
    ("uk", "218da6ed-b690-44cd-b581-cd62cac6193a", "OD Consultancy", "The notice says only that a data room is provided. It cannot be told that an online document room was bought."),
    ("uk", "8eb06d52-4f9b-48e3-9174-d2ec97be2424", "OD Consultancy", "Same contract series as the notice above."),
    ("uk", "fe61c6ef-ae78-47ac-bcda-9db82d39713d", "OD Consultancy", "The description is about making data available to police forces and local authorities, not a document room for a transaction."),
    ("au", "CN3409993", "MBITs", "The notice says only data room services. It cannot be told that an online document room was bought."),
    ("au", "CN3553977", "Minter Ellison", "A law firm, and the notice says only data room services for a project. It cannot be told that an online document room was bought."),
    ("au", "CN3466172", "Minter Ellison", "A law firm, and the notice says only data room for a tender. It cannot be told that an online document room was bought."),
    ("au", "CN3461024", "Commerce Decisions", "The notice says only AWARD data room. It cannot be told that an online document room was bought."),
]
LEFT_OUT_GROUPS = [
    "Board portal and board paper software from Diligent and Admincontrol: 76 UK notices found by the searches. They are a different product.",
    "Physical rooms: building, cooling and maintenance of server and data rooms.",
    "Advisory, property agency and construction contracts that mention a data room in passing.",
    "Four AusTender contract notices from 2008 whose titles name a virtual data room (three to a law firm, one to an IT supplier): the data interface does not serve notices that old, so no copy could be saved.",
]


def snap_path(source, rid):
    return os.path.join(SNAP, {"uk": "uk_contractsfinder_%s.json", "us": "us_usaspending_%s.json", "eu": "eu_ted_%s.html", "au": "au_austender_%s.json", "ft": "ukft_findatender_%s.json"}[source] % rid)


def html_text(raw):
    t = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def snap_text(source, rid):
    raw = open(snap_path(source, rid), encoding="utf-8", errors="ignore").read()
    if source == "eu":
        return html_text(raw)
    return json.dumps(json.loads(raw), ensure_ascii=False)  # one spacing for every JSON record


def au_date(s):
    """AusTender gives contract dates as UTC instants of a Canberra calendar day."""
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(zoneinfo.ZoneInfo("Australia/Sydney")).date().isoformat()


def au_record_id(rid):
    """The page address of a notice uses the identifier inside the award id of the saved record."""
    d = json.load(open(snap_path("au", rid), encoding="utf-8"))
    h = d["releases"][0]["awards"][0]["id"].split("-", 1)[1]
    return "%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:])


def record_url(source, rid):
    return SOURCES[source]["record_url"] % (au_record_id(rid) if source == "au" else rid)


def eu_date(s):
    d, m, y = s.split("/")
    return "%s-%s-%s" % (y, m, d)


def read_record(source, rid):
    """Fields as published. 'found' lists the literal strings that must appear in the saved copy."""
    if source == "uk":
        d = json.load(open(snap_path(source, rid), encoding="utf-8"))
        n, a = d["notice"], d["awards"][0]
        r = {"title": html.unescape(n["title"]), "buyer_as_published": html.unescape(n["organisationName"]), "supplier_as_published": html.unescape(a["supplierName"]),
             "value": float(a["value"]), "currency": "GBP", "start": n["start"][:10], "end": n["end"][:10], "awarded": a["awardedDate"][:10], "reference": n.get("identifier") or ""}
        J = lambda x: json.dumps(x, ensure_ascii=False)[1:-1]
        r["found"] = [J(n["title"]), J(n["organisationName"]), J(a["supplierName"]),
                      '"value": %s' % json.dumps(a["value"]), '"start": "%s' % r["start"], '"end": "%s' % r["end"], '"awardedDate": "%s' % r["awarded"]]
    elif source == "us":
        d = json.load(open(snap_path(source, rid), encoding="utf-8"))
        pp = d["period_of_performance"]
        r = {"title": d["description"], "buyer_as_published": d["awarding_agency"]["subtier_agency"]["name"], "supplier_as_published": d["recipient"]["recipient_name"],
             "value": float(d["total_obligation"]), "currency": "USD", "start": pp["start_date"], "end": pp["end_date"], "awarded": d["date_signed"], "reference": d["piid"]}
        r["found"] = [json.dumps(d["description"], ensure_ascii=False)[1:-1], r["buyer_as_published"], r["supplier_as_published"], '"total_obligation": %s' % json.dumps(d["total_obligation"]),
                      '"start_date": "%s"' % r["start"], '"end_date": "%s"' % r["end"], '"date_signed": "%s"' % r["awarded"], r["reference"]]
    elif source == "ft":
        d = json.load(open(snap_path(source, rid), encoding="utf-8"))
        rel = d["releases"][-1]
        c = rel["contracts"][0]
        party = lambda role: [x["name"] for x in rel["parties"] if role in x["roles"]][0]
        r = {"title": c["title"], "buyer_as_published": party("buyer"), "supplier_as_published": party("supplier"),
             "value": float(c["value"]["amount"]), "currency": c["value"]["currency"], "start": c["period"]["startDate"][:10], "end": c["period"]["endDate"][:10],
             "awarded": c["dateSigned"][:10], "reference": rel["ocid"]}
        J = lambda x: json.dumps(x, ensure_ascii=False)[1:-1]
        r["found"] = [J(c["title"]), J(r["buyer_as_published"]), J(r["supplier_as_published"]), '"amount": %s' % json.dumps(c["value"]["amount"]), '"amountGross": %s' % json.dumps(c["value"]["amountGross"]),
                      '"startDate": "%s' % r["start"], '"endDate": "%s' % r["end"], '"dateSigned": "%s' % r["awarded"], '"id": "%s"' % rid]
    elif source == "au":
        d = json.load(open(snap_path(source, rid), encoding="utf-8"))
        rel = d["releases"]
        first, last = rel[0], rel[-1]  # the notice, then its amendments in order
        c = last["contracts"][0]
        party = lambda role: [x["name"] for x in last["parties"] if role in x["roles"]][0]
        r = {"title": c["description"], "buyer_as_published": party("procuringEntity"), "supplier_as_published": party("supplier"),
             "value": float(c["value"]["amount"]), "currency": c["value"]["currency"], "start": au_date(c["period"]["startDate"]), "end": au_date(c["period"]["endDate"]),
             "awarded": au_date(first["date"]), "reference": c["id"], "amendments": len(rel) - 1}
        J = lambda x: json.dumps(x, ensure_ascii=False)[1:-1]
        r["found"] = [J(c["description"]), J(r["buyer_as_published"]), J(r["supplier_as_published"]), '"amount": "%s"' % c["value"]["amount"],
                      '"startDate": "%s"' % c["period"]["startDate"], '"endDate": "%s"' % c["period"]["endDate"], '"date": "%s"' % first["date"], '"id": "%s"' % rid]
    else:
        t = snap_text(source, rid)
        g = lambda pat: re.search(pat, t)
        title, buyer, winner = g(r"Procedure Title : (.+?) Description :"), g(r"1\.1\. Buyer Official name : (.+?) Email :"), g(r"Winner: Official name : (.+?) Tender:")
        val, start, end, concl = g(r"Value of all contracts awarded in this notice : ([\d ]+),(\d\d) (EUR)"), g(r"Start date : (\d\d/\d\d/\d{4})"), g(r"Duration end date : (\d\d/\d\d/\d{4})"), g(r"Date of the conclusion of the contract : (\d\d/\d\d/\d{4})")
        r = {"title": title.group(1), "buyer_as_published": buyer.group(1), "supplier_as_published": winner.group(1),
             "value": float(val.group(1).replace(" ", "") + "." + val.group(2)), "currency": val.group(3), "start": eu_date(start.group(1)), "end": eu_date(end.group(1)),
             "awarded": eu_date(concl.group(1)), "reference": rid}
        r["found"] = [m.group(0) for m in (title, buyer, winner, val, start, end, concl)]
    return r


def per_year(value, start, end):
    days = (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)).days + 1
    if days < 334:
        return days, None
    years = days / 365.25
    if abs(years - round(years)) * 365.25 <= 2:  # a whole number of years, give or take a leap day
        years = round(years)
    return days, round(value / years)


def collect():
    recs = []
    for source, rid, supplier, product, buyer, note in INCLUDED:
        r = read_record(source, rid)
        days, py = per_year(r["value"], r["start"], r["end"])
        if r.get("amendments"):
            note = ("%s Value after %d published amendment%s." % (note, r["amendments"], "" if r["amendments"] == 1 else "s")).strip()
        recs.append({"supplier": supplier, "benchmark_product": product, "buyer": buyer, "title": r["title"], "value": r["value"], "currency": r["currency"],
                     "start": r["start"], "end": r["end"], "contract_days": days, "value_per_contract_year": py, "awarded": r["awarded"], "note": note,
                     "source": SOURCES[source]["name"], "record_id": rid, "reference": r["reference"], "url": record_url(source, rid),
                     "buyer_as_published": r["buyer_as_published"], "supplier_as_published": r["supplier_as_published"],
                     "snapshot": os.path.relpath(snap_path(source, rid), HERE), "read_date": SOURCE_READ.get(source, READ_DATE), "found": r["found"]})
    recs.sort(key=lambda x: (x["supplier"].lower(), x["start"]))
    left = []
    for source, rid, supplier, reason in LEFT_OUT:
        r = read_record(source, rid)
        left.append({"supplier": supplier, "buyer_as_published": r["buyer_as_published"], "title": r["title"], "value": r["value"], "currency": r["currency"], "start": r["start"], "end": r["end"],
                     "reason": reason, "source": SOURCES[source]["name"], "record_id": rid, "url": record_url(source, rid)})
    doc = {"note": "Public-sector contract award records for data rooms. Not scored. See spec.public_contracts.", "read_date": READ_DATE,
           "sources": [{k: v for k, v in s.items() if k != "record_url"} for s in SOURCES.values()], "searches": SEARCHES,
           "records": recs, "left_out": left, "left_out_groups": LEFT_OUT_GROUPS}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    cols = ["supplier", "benchmark_product", "buyer", "title", "value", "currency", "start", "end", "contract_days", "value_per_contract_year", "awarded", "source", "reference", "url", "note"]
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in recs:
            w.writerow(["" if r[k] is None else r[k] for k in cols])
    return doc


def load(verify=True):
    """Records from data/public_contracts.json. With verify, a record gets verified = every literal in 'found' is in the saved copy
    and the record re-read from the saved copy gives the same title, value, currency and dates."""
    doc = json.load(open(OUT, encoding="utf-8"))
    if verify:
        key = {SOURCES[k]["name"]: k for k in SOURCES}
        for r in doc["records"]:
            src = key[r["source"]]
            ok = os.path.exists(snap_path(src, r["record_id"]))
            if ok:
                text = snap_text(src, r["record_id"])
                again = read_record(src, r["record_id"])
                ok = all(s in text for s in r["found"]) and all(again[k] == r[k] for k in ("title", "value", "currency", "start", "end", "awarded"))
                ok = ok and per_year(r["value"], r["start"], r["end"]) == (r["contract_days"], r["value_per_contract_year"])
            r["verified"] = ok
    return doc


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if cmd == "collect":
        collect()
    doc = load()
    for r in doc["records"]:
        print("%-11s %-32s %10s %s  %s to %s  per year %-8s %s" % (r["supplier"], r["buyer"][:32], format(r["value"], ",.0f"), r["currency"], r["start"], r["end"], r["value_per_contract_year"], "ok" if r["verified"] else "NOT VERIFIED"))
    bad = [r for r in doc["records"] if not r["verified"]]
    print("verified %d of %d records; %d left out with a reason" % (len(doc["records"]) - len(bad), len(doc["records"]), len(doc["left_out"])))
    sys.exit(1 if bad else 0)
