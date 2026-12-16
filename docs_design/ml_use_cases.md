# Machine-learning use cases for the production digital thread - a proposal (no training)

16-Dec-2026. Design note. It lives in `docs_design/`, NOT in `docs/`, so it is not put into the AI's document store.
Nothing here is trained or built yet: for each use case it says what would be predicted, from what, how it would be
checked, and whether the data we have today can support it.

## 1. Ground rules for every use case

- **Synthetic data proves the pipeline, never the accuracy.** The `sim_` tables (BOM, production, supply, order to
  sale, machine readings) were generated from rules and random draws with a fixed seed. A model trained on them
  learns those rules back. Its error on `sim_` data says nothing about the plant and must never be shown as "the
  model is X % accurate". It may only be used to test that the code runs end to end (features, split, scoring,
  writing the results).
- **Real data in ss_gold** (loaded from the company's reports): invoice and credit-note lines (`fact_invoice_lines`),
  sales order lines with the promised delivery date (`fact_sales_order_lines`), the stock ledger
  (`fact_stock_ledger`: production issues `MR`, production receipts `SI`, purchase receipts `PD`, sales `IN`,
  transfers, landed cost, opening / closing balances), products, customers, calendar. No purchase orders, no
  supplier key on receipts, no inspection results, no machine events, no work orders, no routings, no BOM.
- **Observation date.** Every training row has one cutoff day t. Features use only facts dated on or before t (an
  invoice date, a posting date, an order date - never a status that is "as of today"). The target is what happens
  after t.
- **Leakage checks** (the same for every use case): (1) every feature column is computed from rows with an event date
  <= t, and a test rebuilds the features with all later rows deleted and gets the same values; (2) no column that is
  filled in only after the outcome (closed date, final status, received quantity, actual cost) is a feature; (3) no
  identifier that encodes the outcome (for example a serial status, a lot that only exists because of a rejection);
  (4) for `sim_` data, no feature that the generator used to draw the target directly (that is the rule itself).
- **Evaluation split.** Time-based only: train on cutoffs up to a date, test on the later cutoffs (rolling origin when
  there are enough months). Never a random row split - neighbouring months are nearly the same.
- **Baseline first.** A model is kept only if it beats a simple rule on the same test months.
- **What exists already** (`ml/run_ml.py`, written to `ml_*` tables, run history in `ml_run_log`):
  `sales_forecast` (units and net sales per sales month), `customer_risk`, `customer_segments`, `cross_sell`,
  `reorder_plan` (raw-material use 1-3 months ahead and the reorder plan, real stock ledger), `demand_forecast`
  (finished-product units per calendar month for material planning, real invoices), and `maintenance` (machine
  health on SIMULATED readings). `ml/material_plan.py` explodes the demand forecast through the synthetic BOM.
  The Cost Estimator has its own machining-cost model (`portal/cost_model.py`, `manage.py train_cost_model`), which
  reproduces a costing rule.

## 2. Material demand forecasting

- **Target:** units of each raw material, purchased part and consumable needed per calendar month, 1-6 months after
  the cutoff.
- **Observation date:** the last day of a complete calendar month.
- **Allowed inputs:** for the direct route, the material's own past use from the real stock ledger (`MR` issues);
  for the BOM route, the finished-product demand forecast (`demand_forecast`, real invoices and open orders at the
  cutoff) exploded through the APPROVED BOM revision effective in the target month; season; open sales orders
  rebuilt as of the cutoff (order date <= t, minus what was invoiced by t).
- **Leakage checks:** open orders rebuilt from dates, never today's order status; the BOM revision is the one
  effective in the target month and approved before t (a later engineering change must not be used for an earlier
  cutoff); stock on hand only from stock reports dated <= t.
- **Evaluation split:** rolling origin over the last 6 complete months (the same as `reorder_plan` uses for its last
  3).
- **Baseline:** the average use of the last 6 months (already the rule `reorder_plan` compares against), and for the
  BOM route the demand forecast x the BOM without any model on top.
- **Operational action:** the reorder plan (order date, order quantity, risk priority) that `reorder_plan` already
  writes; with the BOM route, a per-order material plan.
- **Does the current data support it?** **Partly, yes.** The direct route runs on real data today (`reorder_plan`,
  backtest WAPE about 10 % on raw-material use, last 3 months). The BOM route works technically, but the BOM is
  synthetic: a material plan from it is a demonstration, not a plan, until a real BOM is loaded. The finished-product
  demand forecast itself is weak per product-month (`demand_forecast` final test WAPE about 83 %, many intermittent
  products), so the BOM route should be judged on totals per material, not per product.

## 3. Supplier lead-time and incoming rejection risk

- **Target:** (a) the days from purchase order to goods receipt for a new order line; (b) whether a delivery will
  have a rejection at incoming inspection (yes / no), or the rejected share.
- **Observation date:** the purchase order date (for lead time) or the delivery date before inspection (for
  rejection).
- **Allowed inputs:** supplier, item and material type, order quantity, the supplier's lead times and rejections on
  orders received before t, season, supply path (buy, outside processing, direct to subcontractor), open orders with
  the same supplier at t.
- **Leakage checks:** the supplier's history counts only receipts and inspections dated before t; no field of the
  receipt being predicted (received date, accepted quantity, invoice) is a feature.
- **Evaluation split:** by order date; the last 6 months of orders as the test set.
- **Baseline:** the supplier's median lead time so far (or the planned lead time in the item master); for rejection,
  the supplier's past rejection rate.
- **Operational action:** expedite or order earlier for a supplier / item that runs late; tighter incoming inspection
  (larger sample) for a high-risk delivery.
- **Does the current data support it?** **No.** The real data has purchase receipts (`PD` in the stock ledger) but no
  purchase orders, no order date, no supplier key and no inspection records, so a real lead time or rejection cannot
  be measured. The `sim_` purchasing records (`sim_purchase_order_lines`, `sim_goods_receipts`,
  `sim_incoming_inspections`) have both, but their lead times and the 3 % rejection share were drawn by
  `ml/supply_demo.py` (SUP-04, SUP-05): a model would only learn those draws. Needed first: purchase orders with order
  date, promised date, supplier and receipt link, and incoming inspection results.

## 4. Production delay risk

- **Target:** whether a released production order will finish after its planned finish date (yes / no), or the days
  late.
- **Observation date:** the order's release time.
- **Allowed inputs:** item, order level, planned quantity, route (number of operations, planned minutes), work centre
  load at release (planned hours of the open orders on the same work centres), material availability at release
  (lots on hand for each requirement line), the item's past delays (orders finished before t), shift calendar.
- **Leakage checks:** no actual start / finish, operation log, scrap or NC of the order itself; load and stock
  computed from orders and lots as they stood at release.
- **Evaluation split:** by release date, the last 6 months as the test set.
- **Baseline:** "late if the work centre load at release is above its capacity", or the item's past late share.
- **Operational action:** re-sequence or split the order, move it to the alternate work centre (the CNC lathes), or
  warn sales before the promised date is missed.
- **Does the current data support it?** **No.** The real data has only the finished-goods receipt (`SI`: quantity and
  date). There are no real production orders, planned dates, operation times or work-centre load. The simulated
  orders in `sim_production_orders` are anchored on those receipts and finish when the receipt happened, so they are
  never late by construction. Needed first: real production orders with release, planned and actual dates, and
  operation confirmations.

## 5. Cost estimation

- **Target:** the cost of a new production order or a new part: material (per BOM line), operations (minutes x
  work-centre rate) and scrap, per unit.
- **Observation date:** the estimate date (before the order is released or the part is quoted).
- **Allowed inputs:** the approved BOM revision and standard costs at the estimate date, route and planned minutes,
  batch size, material prices from lots received before the estimate date, part geometry (Cost Estimator: STEP
  features, weight, material).
- **Leakage checks:** no actual cost, actual minutes, scrap or lot price after the estimate date; prices from lots
  received after it are not features.
- **Evaluation split:** by order date (or held-out whole designs for new parts, as the Cost Estimator already does with
  GroupKFold by part).
- **Baseline:** the standard-cost roll-up of the BOM and the route (what `portal/bom.py` and the production records
  already compute).
- **Operational action:** quote prices, make-or-buy decisions, flagging orders whose actual cost runs far from the
  estimate.
- **Does the current data support it?** **Not as a real model.** The real data has the stock ledger's unit costs of
  materials and finished goods and the real sales prices, which support a material-cost check per finished product.
  But there are no real routes, operation times or labour costs; the simulated operation costs and the Cost
  Estimator's rates are project assumptions, and the order-to-sale margin is calibrated to 70 % of the real price
  (OTS-13). The existing Cost Estimator model reproduces a costing rule and says so. Needed first: real job records
  (actual hours per operation and the real cost of finished jobs).

## 6. Machine failure and maintenance prediction

- **Target:** whether a machine will have a failure of a given kind in the next N hours of running (yes / no), or the
  remaining time to the next failure.
- **Observation date:** a time point during operation (for example the start of each shift).
- **Allowed inputs:** sensor readings up to t (temperature, speed, torque, power, vibration), running hours and tool
  wear since the last maintenance, the maintenance history before t (what was done, when, parts replaced), the
  product and operation running.
- **Leakage checks:** no reading, event or work order after t; no maintenance action that was triggered by the
  failure being predicted; the label window starts after t.
- **Evaluation split:** by time, and also by machine (a machine never seen in training) to check that it carries over.
- **Baseline:** a fixed maintenance interval (every N running hours), or the rule thresholds a technician uses.
- **Operational action:** plan maintenance before the failure, order spare parts, move work to another machine.
- **Does the current data support it?** **No.** This needs real machine events, maintenance history, operating hours
  and an agreed failure definition (what counts as a failure, of which kind, from which record). BOM or production
  records alone are not enough. The existing `maintenance` step runs on SIMULATED readings shaped like the public
  AI4I 2020 sample: it judges the condition AT a reading (normal or one of four faults) and does not forecast when a
  machine breaks down; its fault recall (about 99 % on held-out runs) only shows that the model finds the rules the
  generator used. `sim_maintenance_work_orders` are also simulated. Needed first: a machine register, running hours,
  breakdown and repair records with dates and causes, and sensor data if available.

## 7. Order of work when real data arrives

1. Keep `reorder_plan` and `demand_forecast` on real data as they are; add the BOM route only with a real BOM.
2. Purchase orders and incoming inspection records -> lead-time and rejection risk (section 3).
3. Real production orders and operation confirmations -> delay risk (section 4) and cost estimation (section 5).
4. Machine events and maintenance history -> failure prediction (section 6).

Each step starts with the baseline and a time split, and the leakage test of section 1 runs before any number is
shown.
