# Thread metrics - cost rollup, dashboard metrics and make-or-buy

16-Dec-2026. Design note for the metrics on top of the production digital thread of SS Manufacturing (a generic
trochoid pump maker). It lives in `docs_design/`, NOT in `docs/`, so it is not put into the AI's document store.

Code: `portal/thread_metrics.py` (the reads, the sums and `METRIC_DEFINITIONS`), `portal/thread_metrics_api.py` (the
views), tests `portal/tests/test_thread_metrics.py`. Related notes: `production_thread_data_model.md`,
`supply_paths_data_model.md`, `order_to_sale_model.md`.

**Exit rule of this phase:** every displayed metric has a documented formula, data source and refresh point. They are
all in one place in the code (`METRIC_DEFINITIONS`), served at `GET /api/thread/definitions`, repeated in every metric
of `GET /api/thread/metrics`, and listed below (this list is printed from the same dictionary).

## 1. What this is, and what it is not

- **Read-only.** Fixed SQL as the read-only user; nothing is written; no AI call. The tables are read whole and kept
  300 seconds; the worked-out replies are kept as long.
  *18-Dec (full simulated data, about 146,000 orders, 550,000 operation logs, 660,000 material issues):* the big
  tables are no longer read whole. A product's metrics read only its order trees, the lots their issues used and the
  orders of other trees that made those lots (down to the supplier lots) and its MBOM tree, by key; the all-products
  metrics are worked out by MySQL, one GROUP BY / SUM query per metric family, on the covering indexes of
  `sim_operation_logs` and `sim_material_issues` (`production_thread_data_model.md` section 13.5). Small tables (work
  centres, supply paths, subcontractors) are still read whole. At most 4 heavy sums run at a time; the 30 s limit per
  SELECT is unchanged; reads and replies are still kept 300 s.
- **Mostly synthetic.** Orders, operations, lots, purchasing, shipments and standard costs are generated (`sim_`
  tables). Real: the stock date (`fact_stock_ledger`), the invoice freight (`fact_invoice_lines.freight_amount`), the
  promised dates behind the shipments and the stock and demand behind the material plan. Every metric says
  `real_or_synthetic`.
- **Not a costing system.** The standard costs are the BOM demo's made-up numbers; a calibrated cost (70 % of the
  real price, rule OTS-13) is shown beside the element split, never inside it.
- **The buy option of make-or-buy is an assumption.** There is no real supplier quote. Every buy figure is labelled
  "Assumption - replace with a real quote".

## 2. The endpoints

*18-Dec: `thread_metrics_api.py` and the `/api/thread/*` routes are gone; the Analytics & ML Insights page
(`portal/analytics.py`) called `metrics()` and read `METRIC_DEFINITIONS` - 19-Dec: that page is removed too, so no
page calls `metrics()` now (only the tests). The list below is the 16-Dec design.*

- `GET /api/thread/cost?product=FG00849` | `?order=PO-TP-0015` | `?serial=SN-TP-0015-001` (none: every product) -
  planned and actual cost by element, totals and per unit, calibration beside it, REAL freight, the three-way match
  of the supplier lots used and the work-order material usage.
- `GET /api/thread/metrics?product=&from=&to=` - the dashboard metrics, each with key, label, value, unit, formula,
  source tables, refresh point, real or synthetic and a breakdown; the top delays and top cost overruns are metrics
  too (ranked lists).
- `GET /api/thread/make-or-buy?item=` | `?product=` (none: every machined component with orders).
- `GET /api/thread/definitions` - every formula.

Every signed-in user, GET only (401 / 405 otherwise). 400 for a value that cannot be one, 404 for an unknown
product / order / serial / item, 503 when MySQL cannot be read, ready false with the command when a needed table is
missing - never a 500. The reply shapes are in the module text of `portal/thread_metrics.py`.

## 3. How the cost split works

- **Cost elements:** raw material, purchased components, outside processing, labour (manual operations), machine
  time (CNC), inspection and test, assembly, packaging, rework, scrap - and freight beside them. The ten production
  elements are a partition: they add up to the production total and nothing is counted twice.
- **Material follows the lots.** An issue from a made lot (pump head, machined part) is split like the order that
  made the lot (its material per good unit); an issue from a supplier lot by its item (raw stock, a carton or tape
  line = packaging, any other bought item = purchased component). The outside-processing part of a supplier lot is
  its service invoices / (material + service invoices).
- **Scrap and rework inside the order.** The material in scrapped units moves (pro rata) from the other material
  elements to scrap; 'Rework replacement' issues are rework. In each operation log: rework minutes = reworked units x
  planned run minutes per unit x 1.5 (the generator's rework rule), the run minutes of units scrapped at that or a
  later operation go to scrap; the rest goes to the work centre's element.
- **Planned = standard.** Good output x the MBOM at `sim_items.std_cost_inr` (made components split by their own
  MBOM; the BOM scrap allowance gross - net goes to scrap; an outside-processed raw item carries the subcontractor's
  service share) + (planned setup + planned run per unit x good output) x the rate. No planned rework; no planned
  freight.
- **A finished pump** = its finished-product order's material + the operations of every order of its tree - the same
  basis as `/api/production/cost` and the order-to-sale margins (PO-TP-0015: 32,611.20 INR per pump in both).
- **A serial** = the order's cost per good unit, corrected for the pump's own lots against the average of the order's
  good pumps. The good pumps of an order add up to the order.
- **Cost version** = "data <stock date> | bom <time> | production <time> | supply <time> | order-to-sale <time>"
  (the time each generator wrote its tables).

## 4. Every metric: formula, data source, refresh point

### Cost rollup (/api/thread/cost)

- **Cost version** (`cost_version`, text, real + synthetic)
  - Formula: data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote its tables>. Two replies with the same cost version used the same records.
  - Data source: `fact_stock_ledger`, `information_schema.tables`
  - Refresh point: real data load (fact_stock_ledger); when ml/bom_demo.py runs; when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs

- **Raw material** (`cost_raw_material`, INR, synthetic)
  - Formula: Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).
  - Data source: `sim_material_issues`, `sim_material_lots`, `sim_production_orders`, `sim_mbom_lines`, `sim_items`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Purchased components** (`cost_purchased_components`, INR, synthetic)
  - Formula: Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, grease) at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost.
  - Data source: `sim_material_issues`, `sim_material_lots`, `sim_mbom_lines`, `sim_items`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Outside processing** (`cost_outside_processing`, INR, synthetic)
  - Formula: Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the subcontractor's service share (sim_subcontractors.service_share_pct).
  - Data source: `sim_supplier_invoices`, `sim_material_lots`, `sim_material_issues`, `sim_subcontractors`
  - Refresh point: when ml/supply_demo.py runs; when ml/production_demo.py runs

- **Labour (manual operations)** (`cost_labour`, INR, synthetic)
  - Formula: Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes (setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and scrap minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate (= sim_production_orders.planned_operation_cost_inr summed over the logs).
  - Data source: `sim_operation_logs`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs

- **Machine time (CNC)** (`cost_machine_time`, INR, synthetic)
  - Formula: The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).
  - Data source: `sim_operation_logs`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs

- **Inspection and test** (`cost_inspection_test`, INR, synthetic)
  - Formula: The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak and run test).
  - Data source: `sim_operation_logs`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs

- **Assembly** (`cost_assembly`, INR, synthetic)
  - Formula: The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).
  - Data source: `sim_operation_logs`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs

- **Packaging** (`cost_packaging`, INR, synthetic)
  - Formula: Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).
  - Data source: `sim_material_issues`, `sim_mbom_lines`, `sim_operation_logs`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Rework** (`cost_rework`, INR, synthetic)
  - Formula: Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).
  - Data source: `sim_operation_logs`, `sim_material_issues`
  - Refresh point: when ml/production_demo.py runs

- **Scrap** (`cost_scrap`, INR, synthetic)
  - Formula: Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.
  - Data source: `sim_production_orders`, `sim_operation_logs`, `sim_mbom_lines`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Freight** (`cost_freight`, INR per unit, real + synthetic)
  - Formula: REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production total; no planned value.
  - Data source: `fact_invoice_lines`, `sim_serial_allocations`
  - Refresh point: real data load (fact_invoice_lines); when ml/order_to_sale_demo.py runs

- **Production cost** (`cost_total`, INR, synthetic)
  - Formula: Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top orders. Variance = actual - planned; % of planned. Freight is shown beside it.
  - Data source: `sim_production_orders`, `sim_material_issues`, `sim_operation_logs`, `sim_items`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Cost of one pump (serial)** (`cost_serial`, INR, synthetic)
  - Formula: The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at the order average. The good pumps of an order add up to the order.
  - Data source: `sim_serials`, `sim_as_built_lines`, `sim_material_lots`
  - Refresh point: when ml/production_demo.py runs

- **Calibrated cost** (`cost_calibration`, INR per unit, real + synthetic)
  - Formula: Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % of the real average price / the simulated cost per pump). A project assumption, shown beside the element split, never inside it.
  - Data source: `sim_cost_calibration`
  - Refresh point: when ml/order_to_sale_demo.py runs

- **Three-way match of the lots used** (`reconciliation_three_way`, lots, synthetic)
  - Formula: Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.
  - Data source: `sim_purchase_order_lines`, `sim_goods_receipts`, `sim_supplier_invoices`, `sim_material_lots`
  - Refresh point: when ml/supply_demo.py runs

- **Work-order material usage** (`reconciliation_material_usage`, lines, synthetic)
  - Formula: Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) - required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; assembly losses and rework replacements are shown beside it.
  - Data source: `sim_order_requirements`, `sim_material_issues`, `sim_mbom_substitutes`
  - Refresh point: when ml/production_demo.py runs

### Dashboard metrics (/api/thread/metrics)

- **Material shortages** (`shortages`, items, real + synthetic)
  - Formula: Components whose status in the material plan (portal/materials.overview, expected scenario) is 'Shortage'. Value INR = shortage quantity x unit cost. With a product: only the components of its MBOM tree.
  - Data source: `ml_demand_forecast`, `sim_items`, `sim_mbom_lines`, `sim_item_planning`, `sim_stock`, `fact_stock_ledger`
  - Refresh point: when ml/bom_demo.py runs, when the demand forecast runs (manage.py run_ml) or at a real data load (stock report)

- **Supplier lead time** (`supplier_lead_time`, days, synthetic)
  - Formula: Per material PO line: goods receipt date (the first receipt, at our stores or at the subcontractor) - PO order date, in days. Average and p90 (nearest rank: the value at position ceil(0.9 x n) of the sorted list), by supplier and by item. The date filter is the PO order date.
  - Data source: `sim_purchase_order_lines`, `sim_goods_receipts`, `sim_suppliers`
  - Refresh point: when ml/supply_demo.py runs

- **Vendor-held stock** (`vendor_held_stock`, pieces, synthetic)
  - Formula: Open outside-processing orders ('At vendor') at the stock date: held_qty; value = held_qty x material unit price; age = stock date - dispatch date in days; overdue = expected return before the stock date.
  - Data source: `sim_outside_process_orders`, `fact_stock_ledger`
  - Refresh point: when ml/supply_demo.py runs

- **Incoming rejection** (`incoming_rejection`, %, synthetic)
  - Formula: Rejected / delivered pieces x 100 over the goods receipts (incoming inspections), by supplier; receipts with a rejection counted beside it. The date filter is the receipt date.
  - Data source: `sim_goods_receipts`, `sim_incoming_inspections`, `sim_suppliers`
  - Refresh point: when ml/supply_demo.py runs

- **Operation cycle time** (`operation_cycle_time`, % of plan, synthetic)
  - Formula: Actual run minutes per unit (actual_run_min / input units) against planned (planned_run_min / input units), by operation. Value = all actual run minutes / all planned run minutes x 100 (over 100 = slower than plan).
  - Data source: `sim_operation_logs`, `sim_routing_operations`
  - Refresh point: when ml/production_demo.py runs

- **Work in progress age** (`wip_age`, orders, synthetic)
  - Formula: Orders not Closed / Completed (not received yet); age = stock date - release date in days.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **First-pass yield** (`first_pass_yield`, %, synthetic)
  - Formula: (good - reworked units) / started units x 100, by order level.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **Final yield** (`final_yield`, %, synthetic)
  - Formula: Good units / started units x 100, by order level.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **Scrap rate** (`scrap_rate`, %, synthetic)
  - Formula: Scrapped units / started units x 100, by order level.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **Scrap cost** (`scrap_cost`, INR, synthetic)
  - Formula: Material in scrapped units (scrap_material_cost_inr) + run minutes spent on units scrapped at that or a later operation x the log's cost per minute, summed over every order in scope (each scrapped piece once).
  - Data source: `sim_production_orders`, `sim_operation_logs`
  - Refresh point: when ml/production_demo.py runs

- **Rework rate** (`rework_rate`, %, synthetic)
  - Formula: Reworked units / started units x 100, by order level; rework cost = rework minutes x cost per minute + 'Rework replacement' issues.
  - Data source: `sim_production_orders`, `sim_operation_logs`, `sim_material_issues`
  - Refresh point: when ml/production_demo.py runs

- **Orders finished on time** (`schedule_adherence`, %, synthetic)
  - Formula: Orders with actual_finish on or before planned_finish / all orders in scope x 100, by level; delay = actual - planned finish in hours.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **Deliveries on time** (`delivery_adherence`, %, real + synthetic)
  - Formula: Delivered shipments with delivered date on or before the REAL promised date / delivered shipments x 100 (sim_shipments.on_time); in transit shown beside it. The date filter is the real invoice date.
  - Data source: `sim_shipments`, `sim_serial_allocations`, `fact_sales_order_lines`
  - Refresh point: when ml/order_to_sale_demo.py runs; real data load (fact_invoice_lines)

- **Cost variance** (`cost_variance`, INR, synthetic)
  - Formula: Actual - planned production cost of the finished pumps in scope, by element (the cost rollup above).
  - Data source: `sim_production_orders`, `sim_material_issues`, `sim_operation_logs`, `sim_items`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Top delays by product** (`top_delays_product`, hours, synthetic)
  - Formula: Per finished product: its finished-product orders that finished after planned_finish; total, average and longest delay in hours (actual_finish - planned_finish). Ranked by total delay.
  - Data source: `sim_production_orders`
  - Refresh point: when ml/production_demo.py runs

- **Top delays by operation** (`top_delays_operation`, minutes, synthetic)
  - Formula: Per operation (level, op no, description): actual minutes (setup + run + downtime) - planned minutes (setup + run), summed over the logs where actual is higher. Ranked by those excess minutes.
  - Data source: `sim_operation_logs`, `sim_routing_operations`
  - Refresh point: when ml/production_demo.py runs

- **Top cost overruns by product** (`top_overruns_product`, INR, synthetic)
  - Formula: Per finished product: actual - planned production cost (cost rollup) of its orders in scope, total and per unit. Ranked by the total overrun.
  - Data source: `sim_production_orders`, `sim_material_issues`, `sim_operation_logs`, `sim_items`
  - Refresh point: when ml/production_demo.py runs; when ml/bom_demo.py runs

- **Top cost overruns by operation** (`top_overruns_operation`, INR, synthetic)
  - Formula: Per operation: actual_cost_inr - planned_cost_inr of its logs (planned for the units that reached the operation, so scrap at a later operation is not counted as an overrun here). Ranked by the overrun.
  - Data source: `sim_operation_logs`, `sim_routing_operations`
  - Refresh point: when ml/production_demo.py runs

### Make or buy (/api/thread/make-or-buy)

- **In-house cost per good piece** (`mob_in_house_cost`, INR, synthetic)
  - Formula: (Actual material + actual operation cost of the item's orders) / good pieces; scrap is inside it (scrapped pieces carry no output).
  - Data source: `sim_production_orders`, `sim_material_issues`, `sim_operation_logs`
  - Refresh point: when ml/production_demo.py runs

- **In-house lead time** (`mob_lead_time_in_house`, days, synthetic)
  - Formula: Route: (sum of setup + run per unit x average order size + 45 minutes queue per operation) / (16 working hours x 60). Actual: median of actual_finish - actual_start of the item's orders, in days.
  - Data source: `sim_routing_operations`, `sim_production_orders`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs

- **CNC capacity utilisation** (`mob_cnc_utilisation`, %, synthetic)
  - Formula: sim_capacity_plan.utilisation_pct (planned load / available hours) and actual_utilisation_pct of the machine work centres over the 12 months before the stock date; the item's CNC hours per month and share of all CNC minutes in that window.
  - Data source: `sim_capacity_plan`, `sim_operation_logs`
  - Refresh point: when ml/order_to_sale_demo.py runs; when ml/production_demo.py runs

- **Buy option (assumption)** (`mob_buy_quote`, INR, synthetic)
  - Formula: No real quote exists. Quote = in-house cost per good piece x a per-item factor 0.9 - 1.4 (fixed from the item code); supplier lead time 21 - 35 days (fixed from the item code); total = quote + 3 % freight + incoming inspection (the item's own inspection minutes x the inspection rate, else 2 % of the quote). Rejection % = the history of the supplier of its raw stock. Assumption - replace with a real quote.
  - Data source: `sim_supplier_invoices`, `sim_goods_receipts`, `sim_routing_operations`, `sim_work_centres`
  - Refresh point: when ml/production_demo.py runs; when ml/supply_demo.py runs

- **Make-or-buy recommendation** (`mob_recommendation`, text, synthetic)
  - Formula: Never on unit price alone: total cost per piece (difference of 5 % or more counts), lead time, quality (buy rejection % against in-house scrap %) and CNC capacity (85 % or more = tight). Buy only when it is clearly cheaper and either capacity is tight or the supplier's quality is not worse; otherwise make.
  - Data source: `sim_production_orders`, `sim_capacity_plan`, `sim_goods_receipts`
  - Refresh point: when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs

## 5. First numbers (laptop, data to 31-Oct-2026, cost version "data 2026-10-31 | bom 2026-12-15T12:16 | production 2026-12-15T12:16 | supply 2026-12-15T12:17 | order-to-sale 2026-12-15T12:59")

FG00849 (26 finished-product orders, 1,819 pumps), per pump, planned -> actual INR:

- raw material 2,967.00 -> 2,854.83; purchased components 30,026.00 -> 28,952.01; outside processing 63.00 -> 60.84
- labour 105.80 -> 115.65; machine time 286.33 -> 322.28; inspection and test 251.76 -> 276.23; assembly 321.73 ->
  352.48; packaging 246.71 -> 245.49
- rework 0 -> 46.33; scrap 82.68 -> 523.09
- total 34,351.02 -> 33,749.24 (-1.75 %); calibration factor 0.501722 -> calibrated 17,234.66 -> 16,932.74
- freight (REAL): 1,712 pumps allocated to 481 invoice lines (94.1 % of the pumps made), 46 of them on lines with
  freight billed; 22.20 INR per allocated pump on average
- lots used: 220 supplier lots, 182 matched, 38 matched with an explained difference, 0 problems; material usage:
  156 orders, 494 requirement lines, 176 over and 123 under the frozen requirement (whole raw kits, replaced scrap)

Metrics (all pumps): 43 shortages (144.4 million INR at unit cost); supplier lead time 27.0 days average, p90 44;
vendor-held stock 2,050 pieces (1.13 million INR, 4 open orders, oldest 16 days, 2 overdue); incoming rejection
0.025 %; operation run time 110.6 % of plan; no work in progress; first-pass yield 96.02 %, final 97.26 %, scrap
2.74 % (7.19 million INR), rework 1.24 %; orders on time 72.9 %; deliveries on time 68.1 %; cost variance -6.96
million INR (-1.45 %). Top delay: CNC turning (158,468 excess minutes); top cost overrun: CNC turning (+1.79 million
INR, +19.7 %).

Make-or-buy for the four FG00849 machined parts (CNC peak utilisation 79.9 %): casing, cover plate, rotor set and
shaft are all "Make" - the assumed buy option costs 9.9 % to 46.1 % more per good piece and takes 26 - 35 days
against about half a day in house.

## 6. How to run

    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_thread_metrics.py -q -p no:cacheprovider

The numbers change when one of the generators runs again (`ml/bom_demo.py`, `ml/production_demo.py`,
`ml/supply_demo.py`, `ml/order_to_sale_demo.py`) or at a real data load; the cost version says which records a
reply used.
