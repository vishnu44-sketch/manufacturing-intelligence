# Product journey (17-Dec)

The first tab of the Bill of materials page (`/bom?tab=journey`): one product, production order or pump serial
followed through 9 stages, with a KPI strip, 4 small charts and the data gaps. Backend: `portal/journey.py`
(reads and assembly), `portal/journey_api.py` (views), routes `GET /api/journey` and `GET /api/journey/search`.
Tests: `portal/tests/test_journey.py`.

*18-Dec:* the journey has no page, route or test file of its own any more (`journey_api.py`, `/api/journey` and the
`/bom`, `/production`, `/supply`, `/order-to-sale` pages are gone). `portal/lifecycle.py` (the Product Lifecycle page,
`GET /api/lifecycle`) calls its scope, stage, KPI and chart helpers; the page's own detail panels replace the detail
links below. Tests: `portal/tests/test_lifecycle_view.py`. The section below is kept as the design history.

Design reference only: the Open-MES demo (hadefuwa/open-mes-demo-static, open-mes-demo-server) has no licence, so
no code, markup, CSS or asset of it is used. What was taken is the idea: one screen that follows the work from the
order and its multi-level BOM through material use, operations, quality checks and defects to serial traceability,
with a few KPIs on top, and drill-downs for the detail.

## Open-MES idea -> our pages and APIs

- Work-order progress -> stages Machining / Subassembly / Final assembly; detail: `/production?tab=orders&order=..`
  (`/api/production/order`), `/production?tab=time&product=..&level=..` (`/api/production/time`).
- Multi-level BOM -> stage Design BOM; detail: `/bom?tab=details&product=..` or `&order=..` (`/api/bom`).
- Material use -> stages Raw material and Sourcing; detail: `/production?tab=material&product=..`
  (`/api/production/material-variance`), `/production?tab=trace&lot=..` (`/api/production/trace`),
  `/supply?lot=..` / `/supply?osp=..` (`/api/supply/lot`).
- Operations -> the records of the three production stages (actual / planned hours, work centres, downtime).
- Quality checks and defects -> stage Quality and scrap; detail: `/production?tab=quality&product=..`
  (`/api/production/quality`), one pump `/production?tab=serials&serial=..` (`/api/production/serial`).
- Serial traceability -> scope `?serial=`; stage Released finished product; detail
  `/production?tab=serials&serial=..`.
- Order to sale -> stage Order to sale; detail `/order-to-sale?tab=orders&line=..` or `&product=..`
  (`/api/order-to-sale/order`, `/orders`).
- KPIs -> the strip: first-pass yield, scrap, delivered on time, production time - the same definitions as
  Manufacturing insights (`/api/thread/metrics`).

## Rules

- Every fact, KPI and chart has a source: real (ss_gold facts), simulated (sim_ records), planned (BOM requirements,
  planned hours and cost), ml (ml_demand_forecast). A stage made of several says "mixed".
- No record -> status `no_records` with the reason; a table not generated -> the reason says "not generated yet".
- Production time = actual_start -> actual_finish in hours; an order without both is left out.
- Scope: product = all its orders, serials and sales lines; order = the order tree of its finished-product order;
  serial = the pump's as-built lots, then lot level below the pump head, and its sales line.

## Data gaps (laptop ss_gold, 17-Dec)

- 1,357 units were sold from stock without a serial (made before the simulated production records start): no
  production trace or cost (FG00849: 69 units on 14 sales lines, e.g. line 59307, SO 7752).
- The document registry has approved test reports only for the pumps of FG00849 (demo seed): FG01241 and the other
  pumps show "0 of N released pumps have an approved test report".
- No work in progress: every simulated order is anchored on a real finished-goods receipt, so every order is closed.
- Pump heads and machined parts have no serial numbers: below the pump head the trace is lot level.
- Products of the BOM demo without production records (e.g. FG00001) show the design BOM only; every other stage is
  `no_records`.
- The demand forecast covers only products that were invoiced; the history is real invoiced units.

*18-Dec (full simulated data):* production records, serials, shipments and service exist for every sold product of
the seven families, not only the trochoid pumps. So a product without production records is now only a BOM demo
product that never sold (design BOM only). Units sold from stock without a serial: 16,286 (4,883 invoice lines).

## How the data is read (18-Dec, speed)

The simulated data grew about 15 times (about 146,000 production orders, 2.2 million inspection results, 2.3 million
as-built lines), so no page reads a big table whole any more:

- **Per product / order / serial:** journey.py, production.py, bom.py and thread_metrics.py read only the rows of the
  asked product's order trees, its BOM tree, its serials, allocations and shipments (WHERE ... = / IN by key, in
  chunks of 400 keys), on indexed columns.
- **Company-wide numbers** (the all-products overviews and checks; the Analytics page that read them was removed on
  19-Dec) are worked out by MySQL as
  GROUP BY / COUNT / SUM queries, one per KPI family; only small tables (work centres, roles, capacity plan, returns
  ...) are still read whole. At most 4 such heavy sums run at a time in the process.
- **Indexes** for these reads come with the generators (`ml/production_demo.py`; section 13.5 of
  `production_thread_data_model.md`).
- The warehouse's 30 s limit per SELECT (`warehouse.TIME_LIMIT_MS`) is unchanged.
- Short in-process caches as before: each module keeps its reads and replies `CACHE_SECONDS` (300 s);
  `clear_cache()` empties them.
- A missing sim_ table still gives "not generated yet" - so the generators must have run before this code is used
  (DEPLOY.md section 7).
