# Production digital thread - raw material to finished product (stage 1: data model and collection plan)

14-Dec-2026. Design note for the production analytics work. Stage 1 is this note only: the records, their links,
how the pilot data is made and checked, and the six analytics views. No code, no tables written yet.
*14-Dec: stage 2 (the generator) is built and written; where it differs from the note, the text says so, marked
"14-Dec". The key formats are in section 10.*

## 1. What this is, and what it is not

- **It is** a traceable record of production at SS Manufacturing, from the raw material received to the finished
  product received into stock, with descriptive analytics on top (material, yield, time, quality, cost, traceability).
- **It is not** robotics, machine control, shop-floor automation or a new ML model. Prediction (scrap, completion
  time, machine failure, actual cost) comes later, only when the recorded outcomes are many and consistent enough to
  train and to test honestly.
- **Synthetic records.** SS Manufacturing's data has no production orders, operations, inspections or lots (section
  3). The pilot's production records are therefore simulated, like the BOM demo (`docs_design/bom_demo_data_model.md`):
  every table is a `sim_` table with `synthetic = 'Y'`, and every page and chat answer that uses them says so. They
  are never presented as real engineering or production data of any company.

## 2. The digital thread, as NIST describes it, and where each part lives here

Source: D. Kinard, "Digital Thread and Industry 4.0", NIST Model-Based Enterprise (MBE) Summit, March 2018
(slides 14-18). The points this design takes from it:

1. **The BOM is the golden thread.** One product structure seen in four views along the life cycle, each kept in its
   own system and connected, never merged into one:
   - **EBOM - as designed** (PDM / PLM): CAD models, drawings, analysis reports.
   - **MBOM - as planned** (PLM, CAPP or MRP): routings, work instructions, visual aids, tool lists.
   - **OBOM - order view** (MRP / ERP): shop orders, purchase orders, cost and schedule, financial data.
   - **As-built BOM** (MES): non-conformances, deviations, serial / lot numbers, change incorporations.
   - As-maintained BOM (sustainment, service data): **out of scope** for this phase.
2. **Data silos are the problem.** Data is "functionally siloed and not well integrated for enterprise accessibility
   and analysis"; the answer is shared identifiers across the systems, not one big table.
3. **Floor data collection, traceability and quality data capture** (MES) are the bridge between information
   technology and operational technology. In this phase that bridge is the recorded transaction, not a machine
   connection.
4. **Descriptive analytics first** ("task level / program level performance that crosses functional boundaries and
   early warning"), predictive analytics and machine learning after.
5. **As-designed versus as-built validation** is the key check: what the order actually consumed and produced,
   compared with what the approved BOM and route planned.

How that maps onto this application (one application, the views kept apart):

- **As designed (EBOM):** `sim_bom_headers` (bom_type EBOM) + `sim_ebom_lines` - exists (BOM demo stage 1).
- **As planned (MBOM + route):** `sim_bom_headers` (MBOM) + `sim_mbom_lines` + `sim_mbom_substitutes` - exist;
  `sim_work_centres`, `sim_routings`, `sim_routing_operations`, `sim_inspection_plans` - **new**.
- **Order view (OBOM):** `sim_production_orders` - **new**; purchase side already in `sim_incoming_supply`,
  `sim_suppliers`.
- **As built:** `sim_material_lots`, `sim_material_issues`, `sim_operation_logs`, `sim_inspection_results`,
  `sim_nonconformances`, `sim_production_receipts` - **new**.
- **Documents:** the file store + a document registry (section 6) - **new**.
- **Analytics:** the Production page and the chat over all of the above (section 8).

## 3. What the real data gives, and what it cannot

Checked on ss_gold (data to 31-Oct-2026), `fact_stock_ledger`, movement type 'Production':

- Raw-material issues to production: documents `MR`, 534 documents, 14,415 raw-material lines, about 19.3 lakh units
  out; plus 274 documents / 4,160 lines of consumables.
- Finished-goods receipts from production: documents `SI`, 803 documents, 14,024 lines, about 2.3 lakh units in.
  No line appears twice across the 11 stock reports.
- **No document holds both an issue and a receipt**, and no order number links them. The real data can therefore say
  how much raw material was issued and how much finished product was received per day or month, but not which
  material went into which finished product. Per-order traceability does not exist in the source.
- No routings, operation times, inspections, defects, scrap bookings or lot numbers exist at all.

Consequences:

- The **real** stock ledger gives one honest, real view: issued material value versus finished output value per month
  (the "real-data check" in view 1). It stays separate from the simulated thread.
- The **simulated** thread is anchored on real events: one production order per real finished-goods receipt line of a
  pilot product (`SI` document + line), with its real date and real quantity. Everything inside the order (issues,
  lots, operations, inspections, scrap) is simulated.

## 4. The pilot: one family, one route, one machine type

- **Family: TP Trochoid pump**, the two pilot products of the BOM demo:
  - `FG00849` Trochoid pump PR-123-2C 7.5kW (size L): 26 real production receipts, 1,819 units, Apr 2024 - Oct 2026.
  - `FG01241` Trochoid pump VT-368-2C 0.75kW (size S): 22 real production receipts, 618 units, Apr 2024 - Sep 2026.
  - So 48 production orders. All are before 21-Dec-2026, so all use BOM revision A; revision B (from 21-Dec-2026)
    shows in the trace only as "not yet used". A later run with new receipts will show the switch.
    *14-Dec (as built):* in the BOM demo tables revision B of FG00849 / FG01241 is effective from **1-Jan-2027**
    (`ml/bom_demo.py`), not 21-Dec-2026. The result is the same: all 48 orders use revision A.
- **Route: one route per made item of the family**, same shape for both sizes (times scale with size):
  - Machined components (rotor set, shaft, casing, cover plate): op 10 saw / cut blank (manual), op 20 CNC turning,
    op 30 deburr and wash, op 40 dimensional inspection.
  - Pump head subassembly: op 10 kit the parts, op 20 assemble, op 30 leak test.
  - Finished pump: op 10 mount the pump head and motor with the coupling, op 20 run test (flow and pressure),
    op 30 final inspection, op 40 pack.
- **Machine type: CNC lathe** (`MC01`, `MC02` of `sim_machines`, the Machine Health demo). Only the CNC turning
  operations run on a machine; every other operation is at a manual work centre. This lets the Machine Health runs
  link to the turning operations later without changing this model.
- Expansion later: the other two families and `--scope all`, the same way the BOM demo grows.
- *14-Dec (expanded to the whole family):* `ml/production_demo.py` now covers every TP trochoid pump of the BOM demo
  that has real `SI` receipts: 77 of the 383 trochoid pumps, 1,316 receipt lines, 20,913 units (the other 306 were
  never produced in the data). `--scope pilot` still builds only FG00849 and FG01241. A medium-frame pump (size M,
  1.5 - 2.2 kW) takes the middle of the large and small run times and inspection limits. The order numbers run over
  all pumps in date order, so PO-TP-0001 is no longer the pilot's first order; seed_production_documents moves its
  own order and lot links to the right drawing when run again.

## 5. The records and their links

All new tables are in ss_gold with the `sim_` prefix and `synthetic CHAR(1) = 'Y'`. Every transaction row carries
its **event time** and its **source** (which generator rule or which real `SI` line it comes from).

The chain (each arrow is a stored key, never a name match):

```
dim_products.product_code (finished product)
  -> sim_bom_headers (MBOM revision effective on the order date)  -> sim_mbom_lines
  -> sim_routings (route revision effective on the order date)     -> sim_routing_operations -> sim_work_centres
  -> sim_production_orders  (one per real SI receipt line: source_document_no, source_doc_row)
       -> sim_material_issues  -> sim_material_lots  -> sim_incoming_supply / sim_suppliers (raw material received)
       -> sim_operation_logs   -> sim_work_centres, sim_machines (CNC turning only)
       -> sim_inspection_results -> sim_inspection_plans ; sim_nonconformances
       -> sim_production_receipts (finished lot)
documents: document registry -> any of: item, BOM revision, route revision, order, material lot, finished lot
```

### New tables

- **sim_work_centres** (work_centre_code): name, kind (machine / manual / test / inspection), machine_id ->
  `sim_machines` for CNC turning, hourly_rate_inr, available hours per day.
- **sim_routings** (routing_id): item_code, revision, effective_from, effective_to, status (approved), source.
  Keyed like a BOM: item + revision + effective dates.
- **sim_routing_operations** (routing_id, op_no): work_centre_code, description, planned setup minutes per order,
  planned run minutes per unit, planned scrap %, work_instruction_doc (-> registry).
- **sim_inspection_plans** (plan_id): item_code, op_no, characteristic (e.g. bore diameter, leak rate, flow), unit,
  lower / upper limit, sample size per order.
- **sim_production_orders** (order_no): item_code, bom_id (MBOM used), routing_id, planned_qty, planned start /
  finish, actual start / finish, status (released / in progress / completed / closed), source_document_no,
  source_doc_row (the real `SI` line), order level (finished product / subassembly / machined component) and
  parent_order_no (a machined-component order feeds a subassembly order, that one the finished-product order).
- **sim_material_lots** (lot_no): item_code, supplier_id, received date, received qty, material certificate doc
  (-> registry).
- **sim_material_issues** (issue_id): order_no, item_code, lot_no, qty, issue time, bom_line_no (which MBOM line it
  fulfils), substitute_used (Y/N), reason (normal / replacement for scrap / extra).
- **sim_operation_logs** (log_id): order_no, op_no, work_centre_code, machine_id (CNC only), operator code
  (synthetic), setup start / end, run start / end, good qty, scrap qty, scrap reason, downtime minutes and reason.
- **sim_inspection_results** (result_id): order_no, plan_id, sample no, measured value, pass / fail, time.
- **sim_nonconformances** (nc_no): order_no, op_no, lot_no, defect code and description, qty affected,
  disposition (rework / scrap / use as is), closed date.
- **sim_production_receipts** (finished_lot_no): order_no, item_code, qty received, receipt time, receipt doc. For
  a finished-product order the quantity and date equal the real `SI` line.

*14-Dec (as built) - what the tables have beyond the list above* (every column has a MySQL comment in
`ml/production_demo.py`; `table_definitions()` returns them for the stage 4 docs):

- Every table has `source` and `synthetic`, and one **event time** column: work centres `valid_from`; routings,
  route operations and inspection plans `effective_from`; orders `released_at`; lots `received_at`; issues
  `issued_at`; operation logs `run_end`; results `measured_at`; NCs `detected_at`; receipts `received_at`.
- `sim_work_centres`: `rate_source` (Cost Estimator rate or assumption). `sim_routing_operations`:
  `alternate_work_centre_code` (CNC turning may run on either lathe), `defect_codes`. `sim_inspection_plans`:
  `routing_id`, `nominal`, `sampling` ('Every unit' / 'Sample'; `sample_size` NULL for every unit).
- `sim_production_orders`: **`order_date`** = the date the BOM and route revisions are taken at. It is the date of
  the tree's finished-product order (its real `SI` posting date) for every order of the tree, not each order's
  release date: the first `SI` line (8-Apr-2024) is one week after the BOM demo's first revision date
  (1-Apr-2024), so the feeding orders of that tree start before any BOM revision exists. Also `top_order_no`,
  `started_qty`, `good_qty`, `scrap_qty`, `rework_qty`, and the costs `planned_material_cost_inr`,
  `actual_material_cost_inr`, `planned_operation_cost_inr`, `actual_operation_cost_inr`, `scrap_material_cost_inr`.
  Status is 'Closed' or 'Completed' only (every anchored order has been received; the pilot has no work in
  progress, so view 3's "orders in progress" is empty until unanchored orders are added).
- `sim_material_lots` holds the supplier deliveries AND the lots made in the plant (`lot_kind` 'Supplier delivery'
  / 'Production receipt'; a made lot's `lot_no` = its order's `finished_lot_no`, `source_order_no` names the order),
  so one table answers "which lots went into this order" at every level. Plus `unit_price_inr`, `supplier_batch`,
  `certificate_doc`.
- `sim_material_issues`: `op_no` (the operation that uses it), `nc_no`, `uom`, `std_unit_cost_inr`,
  `unit_cost_inr`, `cost_inr`. Reasons: 'Normal', 'Replacement for scrap', 'Assembly loss' (the MBOM line's scrap %
  happening: a lost fastener kit, wasted grease) and 'Rework replacement' (a seal replaced after a seal leak; names
  its NC). There is no 'extra' reason.
- `sim_operation_logs`: `routing_id`, planned and actual setup / run minutes, `input_qty`, `rework_qty`, costs.
  `sim_inspection_results`: `op_no`, `attempt` (2 = tested again after rework). `sim_nonconformances`: `item_code`,
  `detected_at`, `status`. `sim_production_receipts`: `order_level`, `receipt_doc_row`, `warehouse_code`,
  `unit_material_cost_inr`.

### Rules that the data must always meet (reconciliation)

The generator checks these before anything is written and stops if one fails; the page shows them as checks:

1. Per order: good output of the last operation = qty received; received + total scrap = started quantity.
   *14-Dec (as built), also:* each operation's input = the good output of the one before, input = good + scrap;
   the scrap and rework of an operation = its Scrap and Rework NCs; at an every-unit test every unit has a first
   result and the units that failed = scrap + rework there; an assembly order ends exactly on its planned quantity.
2. Per order and BOM line: issued qty = good output x gross BOM qty per unit + scrap replacement issues
   (as-planned versus as-built: the difference is the material variance, never hidden).
   *14-Dec (as built):* the check is a material balance, because a machined part's raw kit is a whole number of
   pieces (planned qty x 1.04 rounded up) and actual scrap differs from the planned %:
   **'Normal' + 'Replacement for scrap' = units that reached the operation using the line x qty_per** (a substitute
   divided by its ratio); 'Assembly loss' and 'Rework replacement' (with a Rework NC of the order) come on top;
   nothing is issued outside the order's BOM revision; the order's material costs equal its issues.
   **Material variance = issued - good output x gross_qty_per** (stored rows, never netted); in INR it is split
   into quantity (at the standard price) and price (lot price - standard price).
3. Per lot: issued from the lot <= received into the lot; no issue before the lot was received.
   *14-Dec, also:* every issue is priced at its lot's price; a made lot equals its order's receipt.
4. Per order: operation times lie between the order's actual start and finish, in operation order; a CNC operation
   does not overlap another order on the same machine.
   *14-Dec, also:* nor a Machine Health run of `sim_production_runs` on that machine; released before started;
   received after the last operation.
5. Every key resolves (order -> BOM revision effective on its date, route revision, items, lots, work centres).
   *14-Dec:* "its date" = `order_date` (above); also parent orders (one level up, the item in the parent's BOM),
   machines (`sim_machines`), inspection plans, results (Fail <=> an NC of the order; Pass / Fail fits the limits),
   NCs, receipts (one per order).
6. Finished-product orders: qty and date match the real `SI` line they come from, exactly.
   *14-Dec, also:* one order per line (none missing, none twice), receipt document = the `SI` document and row.

*14-Dec:* a rule 0 comes first: every row marked synthetic, only known columns, no primary key twice.

## 6. Where the documents live

- **Files** (drawings, STEP files, specifications, work instructions, material certificates, inspection reports):
  in the app's data folder (`APP_DATA_DIR`, the same place the Cost Estimator keeps STEP files), one folder per
  document id and version. Files are never overwritten: a new version is a new file.
- **Document registry** in the app database (mi_app, Django models, because users upload and approve):
  - document: id, type (drawing / STEP / specification / work instruction / material certificate / inspection
    report), title, status (draft / approved / superseded), created by, created at.
  - document version: document id, version no, file path, file size, checksum, uploaded by / at, approved by / at.
  - document link: document id, version (or "latest approved"), and what it belongs to: item code, BOM revision,
    route revision + op no, production order, material lot or finished lot.
- The relationship is always the link row, never the file name. The existing STEP files of the Cost Estimator
  become registry entries linked to their item.
- Pilot documents: generated placeholders (a one-page PDF per drawing, work instruction and certificate, marked
  "Synthetic document - demo"), so the traceability view has something to open.
- Built 14-Dec (stage 3). Models Document / DocumentVersion / DocumentLink in mi_app (migration 0024); files at
  `<APP_DATA_DIR>/documents/<doc id>/v<no>/<safe name>`, sha256 per version, never overwritten. API `/api/registry/...`
  (`portal/registry_api.py`): every signed-in user reads and downloads; staff upload, add versions, approve and link.
  A link without a version means "the latest approved version"; a link with a version is pinned. route_operation =
  routing_id + op_no (no op_no = the whole route). `POST /api/registry/for-targets` returns the documents of many
  targets in one call (for the traceability view). Seed: `manage.py seed_production_documents` copies the Cost
  Estimator STEP files in as STEP documents linked to their item (draft until engineering confirms the part) and makes
  approved synthetic one-page PDFs: DRG-<item> per made item, the work_instruction_doc of each route operation, and
  the certificate_doc of each supplier lot. Production orders and finished lots are linked to their item's drawing,
  pinned to the version current at seed time. Re-run safe; skips sim_ tables that are missing.

## 7. How the pilot data is made

- One generator, `ml/production_demo.py` (later stage), fixed seed, the same output on every run, re-run safe
  (drops and rewrites only its own `sim_` tables), with `--dry-run`.
- Orders: one finished-product order per real `SI` receipt line of the pilot products, plus the subassembly and
  machined-component orders that feed it (made just in time, a few days earlier).
- Materials: issued from lots of `sim_incoming_supply` / new receipts of the raw items, first-in first-out; a lot is
  a supplier delivery.
- Times: actual = planned x a factor drawn per operation (mostly 0.9 - 1.2, some long tails); setup once per order.
- Scrap and defects: per operation, a rate around the MBOM's planned scrap with variation; each scrapped piece gets
  a defect code from a short list per operation (e.g. turning: oversize bore, chatter marks; leak test: seal leak).
- Inspection: the planned characteristics measured per sample around the nominal, a few out of limits, which raise
  a non-conformance.
- Costs: material at `sim_items.std_cost_inr` (planned) and at the lot's price (actual); operation cost = time x the
  work centre rate.

*14-Dec - how stage 2 was built* (`ml/production_demo.py`, its module text has every rule; numbers are assumptions):

- **Tree.** A finished-product order needs one pump head per unit it starts; the subassembly order makes that
  minus free stock; each machined-component order makes what the subassembly order starts minus free stock. A
  machined part's kit = planned qty x the raw line's gross quantity, rounded up, so it can end a few pieces over
  plan; they stay in its lot and the next order uses them first. An assembly order ends exactly on plan: a
  scrapped unit is replaced (new parts issued, 'Replacement for scrap').
- **Scrap and rework.** Per operation each unit is scrapped with probability planned % x a factor drawn per order
  (about 8 % of orders are "bad" ones, 2 - 3.5 x). Machined parts: the MBOM's machining scrap is split over the
  route (saw 15 %, turning 60 %, inspection 25 %). Pump head: assemble 0.3 %, leak test 0.5 % scrap + 3 % rework;
  pump: run test 0.3 % scrap + 3 % rework, final inspection 0.2 %, mounting 0.8 % rework. Defect codes per
  operation (`DEFECTS`): e.g. TRN-01 oversize bore, TRN-02 chatter marks, CST-01 casting defect, LKT-01 seal leak
  (seal replaced), RUN-01 low flow, RUN-04 seized rotor; DIM-09 / FIN-09 = a sampled piece just out of limits,
  accepted by concession ('Use as is').
- **Times.** Working time Monday - Saturday 06:00 - 22:00 (two shifts). Orders are scheduled backwards from the
  real receipt (booked 18:00 on the `SI` date); a child is received before its parent starts; queues of 0 - 90
  minutes between operations. Actual = planned x 0.9 - 1.2 (8 % of operations 1.25 - 2.0); rework adds 1.5 x the
  run time per unit; downtime on 20 % of CNC operations (10 - 120 min) and 6 % of others (5 - 45 min). A CNC
  operation takes the latest free slot on MC01 or MC02, clear of other orders and of the Machine Health runs.
- **Lots.** `sim_incoming_supply` is NOT used: its open orders are due Nov - Dec 2026, after the last production
  order (2-Oct-2026), so none of them can be a lot yet. A supplier lot is made when the stock runs out: the item's
  supplier (`sim_item_planning.supplier_id`), received 2 - 6 days before the issue, sized by the item's lot rule
  for 45 days of use. Price = `std_cost_inr` x (1 + 3 % per year from the stock date, so older lots are cheaper) x
  0.97 - 1.04. A made lot's price = its order's actual material cost per good unit (material only, the same basis
  as `sim_items.std_cost_inr` of a made item). The finished-product cost of the whole tree = its order's material
  + the operation costs of every order of the tree (`top_order_no`).
- **Planned operation cost** = (setup + run per unit x good output) x rate; the log's planned run minutes are
  per unit x the units that reached the operation (so time efficiency compares like with like).
- **Inspection.** Leak test and run test measure every unit (failures = that operation's scrap + rework, reworked
  units tested again); dimensional inspection measures 5 pieces per order on 2 characteristics, final inspection 3
  (coupling run-out). NCs of the last 35 days before the stock date may still be open.
- **Work centre rates** (assumption 9.4 settled): saw 450 INR/h and CNC turning 700 INR/h = the Cost Estimator's
  demo rates (`portal/cost_demo.py` ROUTES: Bar sawing, Bandsaw BS-1; CNC turning, CNC lathe L-1 / L-2), read from
  its seed data, not from the app database (an admin who edits a rate there is not followed). No Cost Estimator
  operation matches the rest; assumed: deburr 350, kitting 300, assembly benches 450, leak test 550, run test 600,
  inspection 500, packing 300.

## 8. The six analytics views (Production page and chat)

1. **Material variance** - per order and product: planned (good output x BOM qty) versus issued, qty and INR, by
   component; plus the real-data check: real `MR` issue value versus real `SI` receipt value per month.
2. **Yield and scrap** - per operation and product: first-pass yield, scrap %, top scrap reasons.
3. **Production time** - planned versus actual setup and run per operation; slowest operations; orders in progress
   (work in progress) and their age.
4. **Quality** - first-pass acceptance per characteristic and operation; recurring defect codes; open
   non-conformances.
5. **Cost variance** - planned versus actual cost per order and per unit, split material / operations / scrap.
6. **Traceability** - pick a finished lot (or a material lot, backwards): its order, BOM and route revisions,
   material lots and suppliers, operations with times and machine, inspection results, non-conformances and the
   linked documents.

Every view says "Simulated production records (demo)" when it shows `sim_` data.

## 9. Assumptions and open questions (to confirm before stage 2)

1. Pilot = TP family (FG00849, FG01241); 48 finished-product orders anchored on the real `SI` lines.
2. Order quantity = the real receipt quantity; one receipt line = one order.
3. Route and times above are typical machining and assembly steps chosen for the demo, not measured.
4. Work centre hourly rates: to be aligned with the Cost Estimator's rates so both pages use the same numbers.
   *14-Dec: done for saw and CNC turning (section 7, "how stage 2 was built").*
5. The registry lives in the app database; the production records in ss_gold. The traceability view joins them in
   the application.
6. Machine Health runs are not linked to operation logs in this phase (only the machine id is shared).
   *14-Dec: still not linked, but the scheduler treats them as busy time, so a machine is never in two places.*

## 10. Key names and formats (stage 2, 14-Dec) - the contract for the registry and the Production page

These keys are stable: later stages (document registry, Production page, chat) may rely on them. All are strings.

- **Item codes:** those of `sim_items` (existing `FG00849`, `RM0008`, `CO00007`; synthetic `SA-TPH-123L`,
  `MC-TPRT-RM0008`, `PP-MOT-0750`). Unchanged from the BOM demo.
- **BOM revision:** `sim_bom_headers.bom_id`, e.g. `MBOM-FG00849-A` (unchanged).
- **Route revision:** `sim_routings.routing_id` = `RT-<item_code>-<revision>`, e.g. `RT-MC-TPRT-RM0008-A`,
  `RT-FG00849-A`. An operation = `routing_id` + `op_no` (integer 10, 20, 30, 40).
- **Work centre:** `sim_work_centres.work_centre_code`, e.g. `SAW-01`, `CNC-MC01`, `CNC-MC02`, `DEBURR-01`,
  `INSP-DIM`, `ASSY-KIT`, `ASSY-PH`, `TEST-LEAK`, `ASSY-FIN`, `TEST-RUN`, `INSP-FIN`, `PACK-01`.
- **Production order:** `order_no`. Finished product: `PO-TP-0001` ... `PO-TP-0048`, numbered in the order of the
  real `SI` lines (posting date, then document number, then row). Its subassembly order: `PO-TP-0001-SA`. Its
  machined-component orders: `PO-TP-0001-CS` (casing), `-RT` (rotor set), `-SH` (shaft), `-CV` (cover plate).
  `parent_order_no` links each to the order it feeds; `top_order_no` names the finished-product order of the tree.
- **Material lot:** `lot_no`. A supplier delivery: `LOT-<item_code>-<NNN>` (numbered per item in receipt order),
  e.g. `LOT-RM0008-003`, `LOT-PP-MOT-0750-012`. A lot made in the plant (subassembly or machined component) is the
  finished lot of its order (below) and is also a row of `sim_material_lots` (lot_kind 'Production receipt').
- **Finished lot:** `finished_lot_no` = `FL-` + the order number without `PO-`: `FL-TP-0001` (finished product),
  `FL-TP-0001-SA`, `FL-TP-0001-RT`. One receipt (one lot) per order.
- **Other ids:** issue `MI-000001`, operation log `OL-000001`, inspection plan `IP-<item_code>-<op_no>-<n>`,
  inspection result `IR-000001`, non-conformance `NC-00001`, internal receipt document `SIM-GR-00001` (a finished
  product's receipt document is the real `SI` document and row).
- **Document numbers the registry should use for the placeholders:** work instruction of an operation
  `WI-<routing_id without RT->-<op_no 3 digits>`, e.g. `WI-MC-TPRT-RM0008-A-020`
  (`sim_routing_operations.work_instruction_doc`); material certificate of a supplier lot of raw stock or seals
  `MTC-<lot_no>` (`sim_material_lots.certificate_doc`).

## 11. Stages

1. This note (data model and collection plan).
2. The generator for the pilot with the reconciliation checks (dry run first, then written).
   *14-Dec: done.* `ml/production_demo.py`, tests `portal/tests/test_production_demo.py`. It needs the BOM demo
   (`ml/bom_demo.py`) and `sim_machines` (run_ml step `maintenance`); it writes only its 11 tables:

       venv\Scripts\python.exe ml\production_demo.py --dry-run      build and check, write nothing
       venv\Scripts\python.exe ml\production_demo.py                written into ss_gold
       docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py

   First run on the laptop (data to 31-Oct-2026), about 1 s: 288 orders (48 finished product, 48 pump head, 192
   machined component), 490 lots (250 supplier deliveries, 240 made), 1,668 issues, 1,104 operation logs (192 CNC
   turning: MC01 89, MC02 103), 26 inspection plans, 12,240 results (234 failed), 457 NCs (313 scrap, 123 rework,
   21 use as is; 3 open), 288 receipts; 12 work centres, 12 routes, 46 route operations. Scrap: pumps 0.85 %, pump
   heads 0.85 %, machined parts 3.88 %; first-pass yield 94.7 % / 95.7 % / 96.1 %. All six rules hold.
3. The document registry with upload, versions and links.
4. The six views on a Production page, the chat registration and docs.
5. Later: expansion to the other families; ML only when the recorded outcomes support it.
   *14-Dec: the whole TP family is done* (77 pumps with receipts). Laptop run (data to 31-Oct-2026), about 2.5
   minutes: 7,856 orders (1,316 finished product, 1,316 pump head, 5,224 machined component), 7,258 lots (718
   supplier deliveries, 6,540 made), 35,584 issues, 30,108 operation logs (5,224 CNC turning: MC01 2,696, MC02
   2,528), 401 inspection plans, 139,976 results (2,481 failed), 4,777 NCs (57 open), 162 routes, 571 route
   operations. Scrap: pumps 0.75 %, pump heads 1.12 %, machined parts 3.61 %; first-pass yield 95.1 % / 95.4 % /
   96.4 %. All six rules hold. Long tables on the Production page grow 100 rows at a time.
