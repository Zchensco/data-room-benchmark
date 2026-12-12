/* Data Room Benchmark: the registered methods of spec.methods.registered (M7 worst case, M8 rank intervals, M9 disclosure rate,
   M10 team growth), written a second time in JavaScript. Same rules as tools/registered.py. Tested against the Python output by
   tools/test_registered.js. M10 prices every scenario with the JavaScript scorer, tools/calc.js.

   inp = { ids: [scenario id], sections: [{id, title, scenarios: [id]}], names: [indexed product, in alphabetical order],
           totals: {product: [total in USD or null, in the order of ids]}, cap: {product: capability score} } */
(function (root) {
  "use strict";
  var DISCARD = 64, PERMILLE = [25, 500, 975], LIMITS = ["seats", "storage", "viewers"];

  function r6(x) { return Math.floor(x * 1e6 + 0.5) / 1e6; }
  function cents(x) { return Math.floor(x * 100 + 0.5); }
  function has(x) { return x !== null && x !== undefined; }
  function lower(a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : (a.toLowerCase() > b.toLowerCase() ? 1 : 0); }
  function num(x) { return typeof x === "number" && isFinite(x) ? x : null; }
  function unlimited(x) { return typeof x === "string" && x.trim().toLowerCase() === "unlimited"; }

  // keys: {name: [numbers]} compared left to right, smaller is better; equal keys share the better position
  function sharedPositions(keys) {
    var names = Object.keys(keys), out = {};
    function less(a, b) { for (var i = 0; i < a.length; i++) { if (a[i] < b[i]) return true; if (a[i] > b[i]) return false; } return false; }
    names.forEach(function (v) { var p = 1; names.forEach(function (q) { if (less(keys[q], keys[v])) p++; }); out[v] = p; });
    return out;
  }
  function ordered(pos) { return Object.keys(pos).sort(function (a, b) { return pos[a] - pos[b] || lower(a, b); }); }

  // product -> [points or null], the ratio rule of spec.methods.dimensions.cost.points_ratio
  function costPoints(inp) {
    var out = {}; inp.names.forEach(function (v) { out[v] = inp.ids.map(function () { return null; }); });
    inp.ids.forEach(function (_, i) {
      var low = Infinity, above = Infinity, any = false;
      inp.names.forEach(function (v) { var x = inp.totals[v][i]; if (has(x)) { any = true; if (x < low) low = x; if (x > 0 && x < above) above = x; } });
      if (!any) return;
      var ref = low > 0 ? low : (above === Infinity ? 0 : above);
      inp.names.forEach(function (v) { var x = inp.totals[v][i]; if (has(x)) out[v][i] = x === 0 ? 100 : 100 * ref / x; });
    });
    return out;
  }

  // ---- M7
  function worstCase(inp) {
    var pts = costPoints(inp), low = inp.ids.map(function (_, i) {
      var m = null; inp.names.forEach(function (v) { var x = inp.totals[v][i]; if (has(x) && (m === null || x < m)) m = x; }); return m; });
    var at = {}; inp.ids.forEach(function (id, i) { at[id] = i; });
    var scopes = [{ id: "all", title: "The whole benchmark", ix: inp.ids.map(function (_, i) { return i; }) }].concat(inp.sections.map(function (sec) {
      var on = {}; sec.scenarios.forEach(function (id) { on[id] = true; });
      return { id: sec.id, title: sec.title, ix: inp.ids.map(function (id, i) { return on[id] ? i : -1; }).filter(function (i) { return i >= 0; }) }; }));
    return { scopes: scopes.map(function (sc) {
      var score = {}, rows = {}, rest = [];
      inp.names.forEach(function (v) {
        var cov = sc.ix.filter(function (i) { return has(inp.totals[v][i]); }), worst = null, where = null;
        cov.forEach(function (i) { var p = r6(pts[v][i]); if (worst === null || p < worst) { worst = p; where = i; } });
        if (cov.length === sc.ix.length && sc.ix.length) {
          var big = null, gi = null;
          sc.ix.forEach(function (i) { var g = cents(inp.totals[v][i]) - cents(low[i]); if (big === null || g > big) { big = g; gi = i; } });
          score[v] = [-worst];
          rows[v] = { vendor: v, score: worst, scenario: inp.ids[where], largest_gap_usd: big / 100, gap_scenario: inp.ids[gi] };
        } else rest.push({ vendor: v, covered: cov.length, of: sc.ix.length, lowest_points: worst, scenario: where === null ? null : inp.ids[where] });
      });
      var pos = sharedPositions(score);
      rest.sort(function (a, b) { return b.covered - a.covered || lower(a.vendor, b.vendor); });
      return { id: sc.id, title: sc.title, scenarios: sc.ix.length, eligible: ordered(pos).map(function (v) { rows[v].position = pos[v]; return rows[v]; }), not_eligible: rest };
    }) };
  }

  // ---- M8
  function xorshift32(seed) {
    var x = seed >>> 0;
    if (x === 0) throw new Error("the seed of an xorshift generator cannot be 0");
    return function () { x ^= x << 13; x >>>= 0; x ^= x >>> 17; x ^= x << 5; x >>>= 0; return x; };
  }
  function drawResamples(seed, n, resamples) {
    var next = xorshift32(seed), out = [], i, j, d;
    for (i = 0; i < DISCARD; i++) next();
    for (i = 0; i < resamples; i++) { d = []; for (j = 0; j < n; j++) d.push(Math.floor(next() * n / 4294967296)); out.push(d); }
    return out;
  }
  function percentilePlace(permille, n) { return Math.max(1, Math.ceil(permille * n / 1000)); }

  function Resampler(inp) {
    var pts = costPoints(inp), n = inp.ids.length, cs = {}, byTotal = {};
    inp.names.forEach(function (v) {
      cs[v] = inp.totals[v].map(function (x) { return has(x) ? cents(x) : null; });
      byTotal[v] = cs[v].map(function (c, k) { return [c, k]; }).filter(function (e) { return e[0] !== null; }).sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    });
    // name -> [drawn scenarios covered, twice the median total in cents or null, index or null]
    function scores(m) {
      var out = {};
      inp.names.forEach(function (v) {
        var cv = cs[v], pv = pts[v], cnt = 0, s = 0, k;
        for (k = 0; k < n; k++) if (m[k] && cv[k] !== null) { cnt += m[k]; s = s + m[k] * pv[k]; }
        if (!cnt) { out[v] = [0, null, null]; return; }
        var lo = Math.floor((cnt + 1) / 2), hi = Math.floor(cnt / 2) + 1, acc = 0, a = null, b = null, list = byTotal[v];
        for (k = 0; k < list.length; k++) {
          if (!m[list[k][1]]) continue;
          acc += m[list[k][1]];
          if (a === null && acc >= lo) a = list[k][0];
          if (acc >= hi) { b = list[k][0]; break; }
        }
        out[v] = [cnt, a + b, r6((100 * cnt / n + s / cnt + inp.cap[v]) / 3)];
      });
      return out;
    }
    function positions(m) {
      var sc = scores(m), keys = {}, withCov = 0, idx = {};
      inp.names.forEach(function (v) { keys[v] = [-sc[v][0], sc[v][0] ? sc[v][1] : 0]; if (sc[v][0]) withCov++; });
      inp.names.forEach(function (v) {
        if (!sc[v][0]) { idx[v] = withCov + 1; return; }
        var p = 1; inp.names.forEach(function (q) { if (sc[q][0] && sc[q][2] > sc[v][2]) p++; }); idx[v] = p;
      });
      return { main: sharedPositions(keys), index: idx, scores: sc };
    }
    return { scores: scores, positions: positions };
  }

  function rankIntervals(inp, resamples, seed) {
    var rs = Resampler(inp), n = inp.ids.length, draws = drawResamples(seed, n, resamples), counts = { main: {}, index: {} };
    inp.names.forEach(function (v) { counts.main[v] = {}; counts.index[v] = {}; });
    draws.forEach(function (d) {
      var m = []; for (var k = 0; k < n; k++) m.push(0);
      d.forEach(function (k) { m[k]++; });
      var p = rs.positions(m);
      inp.names.forEach(function (v) { counts.main[v][p.main[v]] = (counts.main[v][p.main[v]] || 0) + 1; counts.index[v][p.index[v]] = (counts.index[v][p.index[v]] || 0) + 1; });
    });
    var ones = inp.ids.map(function () { return 1; }), ident = rs.positions(ones), places = PERMILLE.map(function (p) { return percentilePlace(p, resamples); });
    function summary(cnt, id) {
      var out = {};
      inp.names.forEach(function (v) {
        var seq = Object.keys(cnt[v]).map(Number).sort(function (a, b) { return a - b; }), got = [], acc = 0, j = 0, three = 0;
        seq.forEach(function (pos) { acc += cnt[v][pos]; if (pos <= 3) three += cnt[v][pos]; while (j < places.length && acc >= places[j]) { got.push(pos); j++; } });
        out[v] = { first: cnt[v][1] || 0, first_three: three, low: got[0], median: got[1], high: got[2], best: seq[0], worst: seq[seq.length - 1], published: id[v], counts: cnt[v] };
      });
      return out;
    }
    var identity = {};
    inp.names.forEach(function (v) { var s = ident.scores[v]; identity[v] = { covered: s[0], median_total_usd: s[1] === null ? null : s[1] / 200, index: s[2] }; });
    return { resamples: resamples, seed: seed, discarded: DISCARD, scenarios_drawn: n, percentile_places: places, draws: draws,
             first_resample: draws.length ? draws[0].map(function (k) { return inp.ids[k]; }) : [],
             main: summary(counts.main, ident.main), index: summary(counts.index, ident.index), identity: identity };
  }

  // ---- M9
  function answered(plan, features) {
    var feats = plan.features || {}, a = {}, inc = plan.seats_included;
    a.price = !(plan.sales_required || num(plan.price) === null || plan.price_verified === false);
    features.forEach(function (f) { var st = (feats[f] || {}).state; a[f] = st === "yes" || st === "addon" || st === "no"; });
    a.seats = (plan.price_basis || "per_plan") === "per_seat" || num(inc) !== null || unlimited(inc);
    a.storage = num(plan.storage_gb) !== null || unlimited(plan.storage_gb) || num(plan.storage_gb_per_seat) !== null;
    a.viewers = num(plan.max_viewers) !== null || unlimited(plan.max_viewers);
    return a;
  }
  // vendors: the in-scope products of data/vendors.json; states: {product: {item: state}}
  function disclosure(vendors, features, states, items) {
    var questions = ["price"].concat(features, LIMITS), rated = {}, rest = [], beside = {}, score = {}, byQ = {};
    questions.forEach(function (q) { byQ[q] = { answered: 0, asked: 0 }; });
    vendors.slice().sort(function (a, b) { return lower(a.vendor, b.vendor); }).forEach(function (v) {
      var name = v.vendor, plans = v.plans || [], notRead = v.price_state === "not_read", st = states[name] || {};
      beside[name] = { profile_items_stated: items.filter(function (k) { return st[k] === "yes" || st[k] === "no"; }).length, profile_items: items.length,
                       price_published: notRead ? "not_read" : (plans.some(function (p) { return answered(p, features).price; }) ? "yes" : "no") };
      if (notRead) { rest.push({ vendor: name, reason: "not_read" }); return; }
      if (!plans.length) { rest.push({ vendor: name, reason: "no_plans" }); return; }
      var got = {}; questions.forEach(function (q) { got[q] = 0; });
      plans.forEach(function (p) { var a = answered(p, features); questions.forEach(function (q) { if (a[q]) got[q]++; }); });
      var total = 0; questions.forEach(function (q) { total += got[q]; byQ[q].answered += got[q]; byQ[q].asked += plans.length; });
      var asked = questions.length * plans.length, feat = 0, lim = 0;
      features.forEach(function (f) { feat += got[f]; }); LIMITS.forEach(function (q) { lim += got[q]; });
      score[name] = [-r6(100 * total / asked)];
      rated[name] = { vendor: name, rate: r6(100 * total / asked), plans: plans.length, answered: total, asked: asked, price: got.price, features: feat, limits: lim, by_question: got };
    });
    var pos = sharedPositions(score);
    return { questions_per_plan: questions.length, questions: questions, rated: ordered(pos).map(function (v) { rated[v].position = pos[v]; return rated[v]; }), not_rated: rest, beside: beside, by_question: byQ };
  }

  // ---- M10
  function median(xs) { var s = xs.slice().sort(function (a, b) { return a - b; }), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; }
  function mainRule(totals, names) {
    var keys = {}, info = {};
    names.forEach(function (v) {
      var got = totals[v].filter(has).map(cents).sort(function (a, b) { return a - b; }), n = got.length;
      var twice = n ? (n % 2 ? got[(n - 1) / 2] * 2 : got[n / 2 - 1] + got[n / 2]) : 0;
      keys[v] = [-n, twice]; info[v] = { covered: n, median: n ? twice / 200 : null };
    });
    return { pos: sharedPositions(keys), info: info };
  }
  // scoreScenario: tools/calc.js. vendors: the in-scope products. scenarios: spec.scenarios. base: {product: [total or null]} at the published size
  function teamGrowth(scoreScenario, vendors, rates, scenarios, names, base, sizes) {
    var out = { sizes: sizes, orders: {}, totals: {}, products_with_coverage: {} };
    sizes.forEach(function (k) {
      var tab = {}; vendors.forEach(function (v) { tab[v.vendor] = scenarios.map(function () { return null; }); });
      scenarios.forEach(function (sc, i) {
        var big = {}; Object.keys(sc).forEach(function (key) { big[key] = sc[key]; });
        big.admins = Math.max(1, Math.ceil(sc.admins * k));
        scoreScenario(vendors, big, rates).covered.forEach(function (r) { tab[r.vendor][i] = r.total_usd; });
      });
      var mr = mainRule(tab, names), rows = {};
      names.forEach(function (v) {
        var ratios = [], lost = 0, gained = 0, still = 0, paid = 0;
        scenarios.forEach(function (_, i) {
          var b = base[v][i], t = tab[v][i];
          if (has(b) && !has(t)) lost++;
          if (!has(b) && has(t)) gained++;
          if (has(b) && has(t)) { if (b > 0) ratios.push(t / b); else if (t === 0) still++; else paid++; }
        });
        rows[v] = { vendor: v, position: mr.pos[v], covered: mr.info[v].covered, median_total_usd: mr.info[v].median, lost: lost, gained: gained,
                    growth_factor: ratios.length ? r6(median(ratios)) : null, growth_scenarios: ratios.length, free_still_free: still, free_now_paid: paid };
      });
      out.orders[k] = ordered(mr.pos).map(function (v) { return rows[v]; });
      out.totals[k] = {}; names.forEach(function (v) { out.totals[k][v] = tab[v]; });
      out.products_with_coverage[k] = Object.keys(tab).filter(function (v) { return tab[v].some(has); }).length;
    });
    return out;
  }

  var api = { r6: r6, costPoints: costPoints, sharedPositions: sharedPositions, ordered: ordered, worstCase: worstCase, xorshift32: xorshift32, drawResamples: drawResamples,
              percentilePlace: percentilePlace, Resampler: Resampler, rankIntervals: rankIntervals, answered: answered, disclosure: disclosure, mainRule: mainRule, teamGrowth: teamGrowth };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.DRBRegistered = api;
})(typeof window !== "undefined" ? window : this);
