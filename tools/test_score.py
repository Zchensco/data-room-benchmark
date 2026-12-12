#!/usr/bin/env python3
"""Regression tests for tools/score.py. Run: python3 tools/test_score.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score import price_plan, score

ALL = {f: {"state": "yes"} for f in ["F1_gated_link", "F2_viewer_analytics", "F3_page_analytics", "F4_nda_gate",
                                     "F5_dynamic_watermark", "F6_revoke_expire", "F7_folder_permissions"]}
SC = {"id": "T", "title": "t", "admins": 2, "storage_gb": 20, "months": 6, "viewers": 30, "requires": list(ALL)}
FX = {"rates": {"EUR": 1.1}}
n = 0
def t(name, cond):
    global n
    assert cond, name
    n += 1
    print("ok  " + name)

def P(**k):
    d = {"name": "X", "billing": "monthly", "price": 50, "price_period": "month", "currency": "USD", "price_basis": "per_seat",
         "storage_gb": "unlimited", "max_viewers": "unlimited", "features": dict(ALL)}
    d.update(k); return d

r = price_plan(P(), SC, FX); t("per seat monthly: 2 x 50 x 6 = 600", r["covered"] and r["total_usd"] == 600)
r = price_plan(P(billing="annual", price=30), SC, FX); t("annual charged in full: 2 x 30 x 12 = 720", r["total_usd"] == 720 and r["billed_months"] == 12)
r = price_plan(P(billing="annual", price=720, price_period="year", price_basis="per_plan", seats_included=3), SC, FX); t("yearly total price", r["total_usd"] == 720)
r = price_plan(P(min_seats=4), SC, FX); t("minimum seats applied", r["total_usd"] == 1200 and r["seats"] == 4)
r = price_plan(P(price_basis="per_plan", seats_included=1), SC, FX); t("extra seat price missing: not covered", not r["covered"] and "not published" in r["reason"])
r = price_plan(P(price_basis="per_plan", seats_included=1, extra_seat_price=10), SC, FX); t("extra seat priced: (50+10) x 6", r["total_usd"] == 360)
r = price_plan(P(price_basis="per_plan"), SC, FX); t("seat count not stated and 2 admins: not covered", not r["covered"])
r = price_plan(P(price_basis="per_plan"), dict(SC, admins=1), FX); t("seat count not stated and 1 admin: covered", r["covered"])
r = price_plan(P(storage_gb=5), SC, FX); t("storage too small", not r["covered"] and "storage" in r["reason"])
r = price_plan(P(storage_gb="not_stated"), SC, FX); t("storage not stated passes with flag", r["covered"] and "storage_limit_not_stated" in r["flags"])
r = price_plan(P(max_viewers=10), SC, FX); t("viewer limit too small", not r["covered"])
f = dict(ALL); f["F4_nda_gate"] = {"state": "not_stated"}
r = price_plan(P(features=f), SC, FX); t("feature not stated: not covered", not r["covered"] and "F4_nda_gate" in r["reason"])
f = dict(ALL); f["F5_dynamic_watermark"] = {"state": "addon", "addon_price": 20}
r = price_plan(P(features=f), SC, FX); t("priced add-on added per month: (100+20) x 6", r["total_usd"] == 720)
f = dict(ALL); f["F5_dynamic_watermark"] = {"state": "addon"}
r = price_plan(P(features=f), SC, FX); t("unpriced add-on: not covered", not r["covered"])
r = price_plan(P(sales_required=True), SC, FX); t("sales required: not covered", not r["covered"])
r = price_plan(P(currency="EUR"), SC, FX); t("EUR converted", r["total_usd"] == 660)
r = price_plan(P(min_term_months=12), SC, FX); t("minimum term billed", r["total_usd"] == 1200)
r = price_plan(P(billing="one_time", price_period="once", price=299, price_basis="per_plan", seats_included="unlimited", term_months=12), SC, FX); t("one-time price", r["total_usd"] == 299)
r = price_plan(P(storage_gb=2, price_basis="per_plan", seats_included="unlimited", price=395, extra_storage_price_per_gb_month=150), SC, FX); t("published storage add-on: (395 + 18 x 150) x 6", r["covered"] and r["total_usd"] == (395 + 18 * 150) * 6)
r = price_plan(P(price=77, min_seats=5, storage_gb=5, storage_gb_per_seat=1), SC, FX); t("storage per seat: 20 seats x 77 x 6", r["covered"] and r["seats"] == 20 and r["total_usd"] == 20 * 77 * 6)
r = price_plan(P(price=77, min_seats=5, storage_gb=5, storage_gb_per_seat=1), dict(SC, storage_gb=2), FX); t("storage per seat below minimum seats: 5 seats", r["seats"] == 5 and r["total_usd"] == 5 * 77 * 6)
r = price_plan(P(max_documents=5), dict(SC, documents=40), FX); t("document limit too small", not r["covered"] and "document limit" in r["reason"])
r = price_plan(P(max_documents=50), dict(SC, documents=40), FX); t("document limit large enough", r["covered"])
r = price_plan(P(), dict(SC, documents=40), FX); t("document limit not stated passes with flag", r["covered"] and "documents_limit_not_stated" in r["flags"])
r = price_plan(P(max_viewers=50, extra_viewers={"size": 25, "price": 25}), dict(SC, viewers=120), FX); t("published viewer packs: 3 packs added", r["covered"] and "extra_viewers:75" in r["flags"])
r = price_plan(P(max_viewers=50), dict(SC, viewers=120), FX); t("viewer limit without a published add-on", not r["covered"] and "viewer limit" in r["reason"])
spec = {"scenarios": [SC, dict(SC, id="U", admins=1)], "stages": {}}
data = {"fx": FX, "vendors": [{"vendor": "B", "plans": [P(price=60)]}, {"vendor": "A", "plans": [P(price=50)]},
                              {"vendor": "C", "plans": [P(price=1, price_basis="per_plan")]}, {"vendor": "Q", "price_state": "quote_only", "plans": []}]}
s, rows, _ = score(spec, data)
t("order: coverage first, then median, quote-only last", [x["vendor"] for x in s] == ["A", "B", "C", "Q"] and s[2]["covered"] == 1 and s[3]["rank"] == "")
print(n, "tests passed")
