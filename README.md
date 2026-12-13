# Data Room Benchmark

A reproducible price benchmark of virtual data room software. 39 products are priced for 37 defined deal scenarios in 7 sections (startup fundraising, mergers and acquisitions, private funds, real estate and others) using only prices and limits published on each vendor's own website. Every number carries the vendor's quote, the URL and the read date. The rules are fixed in a versioned spec before scoring, and the scorer is included.

Run read 2026-12-09, spec 3.3.0. Site: https://dealcostindex.com/data-room-benchmark/

Code: https://github.com/Zchensco/data-room-benchmark. Data DOI: [10.5281/zenodo.25126212](https://doi.org/10.5281/zenodo.25126212) (Zenodo)

## What is here

| Path | What it holds |
| --- | --- |
| `benchmark/spec.json` | Scenarios, features, evidence, price and ordering rules, the stability variants, and the change log |
| `data/vendors.json` | The input the scorer reads: plans, prices, limits and feature evidence for each product |
| `data/fx.json` | Exchange rates used for prices published in other currencies |
| `data/reported_prices.json` | Third-party reported contract prices for products that publish no price. Not scored |
| `data/public_contracts.json` | Public-sector contract award records for data rooms. Not scored |
| `data/providers.json` | The party that provides each product, in the vendor's own words, read for the inclusion rule of spec 3.3.0 |
| `data/capability_plans.json` | The reading of each plan note: which plans include a capability. Used only for `results/capability_cost.*` |
| `registered_runs/R1/` | The run of the registered methods M7 to M10, kept unchanged as a record: the spec it was run under, its public data and its results |
| `results/vendor_summary.csv` | One row per product: scenarios covered, median, lowest and highest total, coverage by section and by fundraising stage, pricing model. |
| `results/scenario_results.csv` | One row per product per scenario: covered or not, plan, billing, total, or the first rule missed. |
| `results/evidence.csv` | Every price, limit and feature item with the vendor's quote, URL, read date and whether the quote was found in the saved page. |
| `results/robustness.csv` | The order of products under each of the stability variants. |
| `results/public_contracts.csv` | Public-sector contract award records for data rooms from official procurement data. Not scored. |
| `results/profile.csv` | What each vendor's own pages state about sixteen further capabilities, with the quote and URL. Not part of the main order; counted by the capability breadth method and the benchmark index. |
| `results/methods.json` | The further scoring methods: orders, scores, pair counts, priority orders, the weight space and agreement between methods. |
| `results/method_orders.csv` | One row per product with its position and score under each scoring method. |
| `results/dimension_scores.csv` | Coverage, cost and capability scores of each indexed product, in every form. |
| `results/weight_space.csv` | Every variant of the benchmark index: the form, the three weights and each product's position. |
| `results/capability_cost.csv` | For each product and each capability it states: the scenarios covered and the median total counting only the plans that include the capability, with the plan note and its reading. Not part of the main order. |
| `results/capability_cost.json` | The same, with the rule. Not part of the main order. |
| `results/run.json` | Spec version, exchange rates and SHA-256 hashes of the inputs. |
| `results/robustness.json` | The stability report in full. |
| `tools/score.py` | The scorer. Python 3 standard library only |
| `tools/robustness.py` | Recomputes the order under every stability variant in the spec |
| `tools/calc.js` | The scoring rules written a second time in JavaScript |
| `tools/test_*.py`, `tools/test_calc.js` | The tests the scorer and the second implementation must pass |
| `tools/methods.py`, `tools/methods.js` | The further scoring methods M2 to M6 and the weight space, in Python and again in JavaScript |
| `tools/registered.py`, `tools/registered.js` | The registered methods M7 to M10, in Python and again in JavaScript |
| `tools/test_registered.py`, `tools/test_registered.js`, `tools/registered_fixture.json` | Their tests, and the made-up benchmark the tests use |
| `tools/blind.py` | Makes a blinded copy of the data, to try the code without seeing a result |
| `benchmark/registrations.json`, `tools/registrations.py` | The record of the registration (file hashes, archived copies, the time of the run) and the tool that writes it |

## Reproduce the results

```
python3 tools/score.py
python3 tools/robustness.py
python3 tools/test_score.py
python3 tools/test_properties.py
node tools/test_calc.js
```

`score.py` rewrites the files in `results/` from `benchmark/spec.json`, `data/vendors.json` and `data/fx.json`. Every results file comes out byte for byte the published one except one field: `data_sha256` in `results/run.json` is the hash of the working input, and the `data/vendors.json` here is that input with working fields and local paths removed, so its hash differs.

## Registered methods

Four methods (M7 to M10) were registered before they were run and were run once, on 12 December 2026, under spec 3.2.0 on its 40 products. Spec 3.3.0 moved one product out of scope, and a registered method is not computed again, so that run is kept unchanged in `registered_runs/R1/` (the spec it ran under, its public data, its results). Record on the site: https://dealcostindex.com/data-room-benchmark/methods/registered.html

```
python3 tools/test_registered.py --root registered_runs/R1
node tools/test_registered.js registered_runs/R1
```

The tests check the kept results against the registered code and that run's data. The rules of the four methods are unchanged in `benchmark/spec.json` under `methods.registered`.

## Rules in short

- A product covers a scenario when one plan with a price published on the vendor's website meets every requirement of the scenario.
- The total is what that plan costs for the scenario's seats, storage, viewers and months, including minimum terms and required add-ons.
- Products are ordered by scenarios covered, then by median total, then by name.
- A product with no published price covers no scenario and is listed alphabetically with the reason.
- From spec 3.3.0 a product whose own legal pages name a private individual as the provider is out of scope; `data/providers.json` holds the reading for every product.
- A feature counts only with the vendor's own words for it. When two readings are possible, the one that favours the vendor is taken.
- Rules and analysis definitions are committed to the spec before they are computed. The change log is in `benchmark/spec.json`.

## What is not here

Saved copies of vendor pages and official records are not redistributed. Each evidence item carries the quote and the URL, and `evidence.csv` records whether the quote was found word for word in the saved page on the read date. Two tests that re-read the saved pages are skipped in this copy and say so.

## Corrections

If a price, limit or feature here is wrong or out of date, open an issue with the vendor page that shows it. Corrections are applied in the next run and listed in the change log.

## Licence

Data and results: CC BY 4.0, see `LICENSE-DATA`. Code: MIT, see `LICENSE`. Quotes from vendor pages remain the vendors' own text and are reproduced as short excerpts for verification.

## How to cite

Data Room Benchmark, run read 2026-12-09, spec 3.3.0. https://dealcostindex.com/data-room-benchmark/
