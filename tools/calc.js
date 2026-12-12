/* Data Room Benchmark calculator: the scoring rules of tools/score.py, written a second time in JavaScript.
   The site's calculator page runs this in the browser. tools/test_calc.js checks that it reproduces
   every cell of results/scenario_results.csv, so the two implementations check each other. */
(function (root) {
  "use strict";
  function num(x) { return (typeof x === "number" && isFinite(x)) ? x : null; }
  /* Two decimal places, as Python's round(x, 2) gives them in tools/score.py: the exact binary value is rounded, and an exact
     half of a cent goes to the even cent. toFixed rounds the exact value as well and sends an exact half up, so only an exact
     half needs its own line. A number is an exact half of a cent only when it is an odd number of eighths. */
  function round2(x) {
    var e = x * 8;
    if (e === Math.floor(e) && Math.abs(e) % 2 === 1) { var c = Math.floor(x * 100); return (c % 2 === 0 ? c : c + 1) / 100; }
    return Number(x.toFixed(2));
  }
  function unlimited(x) { return typeof x === "string" && x.trim().toLowerCase() === "unlimited"; }
  function limitOk(value, need) {
    var n = num(value);
    if (n !== null) return [n >= need, ""];
    if (unlimited(value)) return [true, ""];
    return [true, "limit_not_stated"];
  }
  function billedMonths(plan, months) {
    if (plan.billing === "annual") return 12 * Math.ceil(months / 12);
    if (plan.billing === "one_time") return null;
    var term = num(plan.min_term_months) || 1;
    return Math.floor(Math.max(months, term));
  }
  function pricePlan(plan, sc, rates) {
    var out = { plan: plan.name || "", billing: plan.billing || "", covered: false, total_usd: null, flags: [], reason: "", stage: 0, seats: sc.admins, billed_months: null };
    var price = num(plan.price);
    if (plan.sales_required || price === null || plan.price_verified === false) { out.reason = "no published price for this plan"; return out; }
    out.stage = 1;
    var feats = plan.features || {}, addonMonth = 0, missing = [];
    sc.requires.forEach(function (f) {
      var e = feats[f] || {}, st = e.state || "not_stated";
      if (st === "yes") return;
      if (st === "addon" && num(e.addon_price) !== null) { addonMonth += e.addon_price; out.flags.push("addon:" + f); return; }
      missing.push(f);
    });
    if (missing.length) { out.reason = "feature not stated for this plan or not included: " + missing.join(", "); out.missing = missing; return out; }
    out.stage = 2;
    var admins = sc.admins, basis = plan.price_basis || "per_plan", maxSeats = num(plan.max_seats);
    if (maxSeats !== null && admins > maxSeats) { out.reason = "plan allows " + maxSeats + " seats, scenario needs " + admins; return out; }
    var perMonth = price;
    if (basis === "per_seat") {
      var seats = Math.max(admins, Math.floor(num(plan.min_seats) || 1));
      perMonth = price * seats; out.seats = seats;
    } else {
      var inc = num(plan.seats_included);
      if (inc === null && !unlimited(plan.seats_included)) {
        if (admins > 1) { out.reason = "number of seats in this plan is not stated, scenario needs " + admins; return out; }
      } else if (inc !== null && admins > inc) {
        var extra = num(plan.extra_seat_price);
        if (extra === null) { out.reason = "plan includes " + inc + " seats, price for " + admins + " is not published"; return out; }
        perMonth = price + extra * (admins - inc); out.flags.push("extra_seats:" + (admins - inc));
      }
    }
    out.stage = 3;
    var perSeatGb = num(plan.storage_gb_per_seat), r;
    if (perSeatGb && basis === "per_seat") {
      var needSeats = Math.ceil(sc.storage_gb / perSeatGb);
      if (needSeats > out.seats) {
        if (maxSeats !== null && needSeats > maxSeats) { out.reason = "storage is " + perSeatGb + " GB per seat and the plan allows " + maxSeats + " seats, scenario needs " + sc.storage_gb + " GB"; return out; }
        out.seats = needSeats; perMonth = price * needSeats; out.flags.push("seats_bought_for_storage:" + needSeats);
      }
    } else {
      r = limitOk(plan.storage_gb, sc.storage_gb);
      if (!r[0]) {
        var extraGb = num(plan.extra_storage_price_per_gb_month);
        if (extraGb === null) { out.reason = "storage " + plan.storage_gb + " GB, scenario needs " + sc.storage_gb + " GB"; return out; }
        var short = sc.storage_gb - plan.storage_gb;
        perMonth += extraGb * short; out.flags.push("extra_storage_gb:" + short);
      }
      if (r[1]) out.flags.push("storage_" + r[1]);
    }
    out.stage = 4;
    r = limitOk(plan.max_viewers, sc.viewers);
    if (!r[0]) {
      var pack = plan.extra_viewers || {};
      if (num(pack.price) === null || !num(pack.size)) { out.reason = "viewer limit " + plan.max_viewers + ", scenario needs " + sc.viewers; return out; }
      var packs = Math.ceil((sc.viewers - plan.max_viewers) / pack.size);
      perMonth += packs * pack.price; out.flags.push("extra_viewers:" + (packs * pack.size));
    }
    if (r[1]) out.flags.push("viewers_" + r[1]);
    out.stage = 5;
    if (sc.documents !== undefined && sc.documents !== null) {
      r = limitOk(plan.max_documents, sc.documents);
      if (!r[0]) { out.reason = "document limit " + plan.max_documents + ", scenario needs " + sc.documents; return out; }
      if (r[1]) out.flags.push("documents_" + r[1]);
    }
    var period = plan.price_period || "month", bm = billedMonths(plan, sc.months), total;
    if (plan.billing === "one_time" || period === "once") {
      var term = num(plan.term_months);
      if (term !== null && sc.months > term) { out.reason = "one-time price covers " + term + " months, scenario needs " + sc.months; return out; }
      total = perMonth; bm = null;
    } else if (period === "year") {
      var years = Math.ceil(sc.months / 12);
      total = perMonth * years + addonMonth * 12 * years; bm = 12 * years;
    } else {
      total = (perMonth + addonMonth) * bm;
    }
    var cur = plan.currency || "USD", rate = cur === "USD" ? 1 : num((rates || {})[cur]);
    if (rate === null) { out.reason = "no exchange rate for " + cur; return out; }
    out.covered = true; out.total_usd = round2(total * rate); out.billed_months = bm; out.stage = 6; out.currency = cur;
    return out;
  }
  /* Lowest covering plan per vendor for one scenario. Returns {covered: [...], not_covered: [...]}. */
  function scoreScenario(vendors, sc, rates) {
    var covered = [], not = [];
    vendors.forEach(function (v) {
      var best = null, nearest = null, notRead = v.price_state === "not_read";
      (notRead ? [] : (v.plans || [])).forEach(function (p) {
        var r = pricePlan(p, sc, rates);
        if (r.covered) {
          if (best === null || r.total_usd < best.total_usd || (r.total_usd === best.total_usd && (r.plan + "\u0000" + r.billing) < (best.plan + "\u0000" + best.billing))) best = r;
        } else if (nearest === null || r.stage > nearest.stage) nearest = r;
      });
      if (best) { best.vendor = v.vendor; covered.push(best); }
      else {
        var n = nearest || { plan: "", reason: notRead ? "not scored: the vendor's pricing page could not be read on the read date" : "no price on the vendor's website" };
        n.vendor = v.vendor; not.push(n);
      }
    });
    covered.sort(function (a, b) { return a.total_usd - b.total_usd || (a.vendor.toLowerCase() < b.vendor.toLowerCase() ? -1 : 1); });
    not.sort(function (a, b) { return a.vendor.toLowerCase() < b.vendor.toLowerCase() ? -1 : 1; });
    return { covered: covered, not_covered: not };
  }
  var api = { pricePlan: pricePlan, scoreScenario: scoreScenario, round2: round2 };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.DRB = api;
})(typeof window !== "undefined" ? window : this);
