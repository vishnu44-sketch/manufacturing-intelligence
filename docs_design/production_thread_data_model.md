# Production digital thread - raw material to finished product (stage 1: data model and collection plan)

14-Dec-2026. Design note for the production analytics work. Stage 1 is this note only: the records, their links,
how the pilot data is made and checked, and the six analytics views. No code, no tables written yet.
*14-Dec: stage 2 (the generator) is built and written; where it differs from the note, the text says so, marked
"14-Dec". The key formats are in section 10.*
*15-Dec: frozen order requirements, serial numbers and as-built per finished pump, deviations, labelled inspection
limits with calibrated instruments, and a release gate per pump were added: section 12.*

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

*18-Dec: the Production page is gone; the views live on in the Product Lifecycle and Analytics & ML Insights pages
(section 13.5). 19-Dec: Analytics & ML Insights is removed too - the Product Lifecycle's stage popups carry its
numbers.*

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

## 12. 15-Dec: frozen requirements, serials and as-built, deviations, quality controls, release gate

Built in `ml/production_demo.py` (tests in `portal/tests/test_production_demo.py`). Everything here is simulated
like the rest of the thread (`sim_` tables, `synthetic = 'Y'`, a MySQL comment on every column, a `source` column
and one event time column). The existing tables, columns and keys of section 10 are unchanged; new columns were only
added. The generator now writes 17 tables.

### 12.1 Production-order BOM (frozen requirements)

- **sim_order_requirements** (order_no, line_no): one row per order and MBOM line of the order's `bom_id`, copied
  when the order is released (`frozen_at` = the order's `released_at`). Columns: bom_id, component_item_code, role,
  qty_per, scrap_pct, gross_qty_per, uom, planned_qty, required_qty, op_no (the operation that uses the line),
  substitute_allowed, substitute_item_code.
- `required_qty` = planned_qty x gross_qty_per. **Rounding rule (unchanged from 14-Dec):** only the raw stock of a
  machined part is rounded UP to whole pieces, because the order starts a whole raw kit (e.g. 30 rotor sets x 1.04 =
  31.2 -> 32 pieces). Every other line keeps its exact value (a fastener kit with 1 % scrap: 30 x 1.01 = 30.3).
- Issued quantities are not stored here: issued per line = the sum of `sim_material_issues` on (order_no,
  bom_line_no) (a substitute divided by its ratio). Variance = issued - required, worked out when it is shown.
- **A later revision never changes these rows.** In the data a released revision is never edited: a change is a
  new revision with a later `effective_from`, and an order keeps the revision of its order date. A revision that is
  not approved for production (`approval_status` or `status` 'Proposed', 'Draft', 'Rejected', 'Withdrawn' in
  `sim_bom_headers`, e.g. the proposed revision C of FG00849) is never used, with or without the approval_status
  column. The test builds the data, adds a proposed revision effective early and an approved one effective after
  the orders, builds again and gets the same requirement rows; and editing revision A in place is reported by rule 7.

### 12.2 Serial numbers and as-built per finished pump

- **sim_serials** (serial_no): one row per pump started at final assembly, `SN-` + the order number without `PO-`
  + the unit number in 3 digits, e.g. `SN-TP-0001-001`. A scrapped pump keeps its serial (status 'Scrapped',
  `scrap_op_no`, `nc_no` = its scrap NC). Columns also: order_no, finished_lot_no, item_code, unit_no, status
  ('Released' / 'Held' / 'Scrapped'), assembled_at (event time), released_at, the check results (below),
  release_note, required_documents, test_report_doc (`TR-<serial_no>`), location_code (the receipt's warehouse).
- Units are numbered 1 ... started; units that replace scrapped ones come after the first batch. No pump is scrapped
  before the run test, so unit k is `sample_no` k of the run test results. `sim_inspection_results.serial_no` names
  the pump of every run test result and of each sampled pump at final inspection (the sample is drawn from the
  pumps that passed it). The pumps scrapped at final inspection (FIN-01) are drawn from the pumps that reached it.
- **sim_as_built_lines** (serial_no, line): what each pump consumed - bom_line_no, role, component_item_code, lot_no,
  qty, uom, issue_id, component_serial, deviation_no, consumed_at (event time). The parts are given out from the
  order's 'Normal' and 'Replacement for scrap' issues first in, first out: pumps in unit order, issues in issue
  order. The pump head is the made lot of its subassembly order (e.g. `FL-TP-0001-SA`). 'Assembly loss' issues
  (lost fastener kits, wasted tape) are in no pump. A scrapped pump has the lines it reached (no carton or tape).
- **Motor serials:** `<lot_no>-<NNN>`, e.g. `LOT-PP-MOT-0750-012-007`: the running number of the motor inside its
  supplier lot, in the order the motors are used (the supplier's own serials are not known).
- Pump heads and machined parts have no serials: they are traced by lot. The documents of a pump reach down the
  tree at lot level (its pump head lot -> that order's lots -> the machined parts' raw lots).
- Per-unit times (assembled_at, consumed_at) are spread over the operation's logged run in working time; the
  operation logs stay one row per order and operation.

### 12.3 Deviations

- **sim_deviations** (deviation_no `DEV-00001`, numbered in time order): order_no, kind ('Substitute' /
  'Concession'), item_code, bom_line_no (substitute), lot_no (concession: the lot the NC points at), nc_no
  (concession), reason, status ('Approved' / 'Pending'), requested_at (event time), approved_by (a synthetic role:
  'Production engineer (synthetic role)' or 'Quality manager (synthetic role)'), approved_at.
- One Substitute deviation per order and line that issued a substitute, approved before its first issue;
  `sim_material_issues.deviation_no` names it on every substitute issue (NULL on the others).
- One Concession per 'Use as is' NC (DIM-09 on machined parts, FIN-09 coupling run-out): approved when the NC is
  closed (`approved_at` = `closed_at`), 'Pending' while the NC is open. A pump whose sampled run-out was accepted by
  concession has the deviation on its coupling as-built line and final_inspection_result 'Pass by concession'.

### 12.4 Quality controls

- `sim_inspection_plans` new columns: `limit_source` = 'Project assumption - not an approved specification' and
  `approval_status` = 'Unverified' on every plan; `spec_doc` `SPEC-<item_code>-<op_no 3 digits>`;
  `test_procedure_doc` `TPR-<item_code>-<op_no 3 digits>` for the test operations (leak test, run test), NULL for
  inspections; `instrument_kind`.
- **Every inspection limit is an unverified project assumption** - not from a drawing, a specification or a
  standard. The numbers of 14-Dec are kept as they were, only labelled.
- **One added check (project assumption):** insulation resistance at 500 V DC of every finished pump at the run test
  (op 20), plan `IP-<item>-020-5`, passes from 1 MOhm; 1000 MOhm is only the top of the tester's range. A failure
  (defect ELT-01, "low insulation resistance - motor terminal box dried and resealed") is reworked and tested again;
  it is one of the run test's rework codes, so the run test's rework rate is unchanged.
- **sim_instruments** (instrument_id): GAU-01 bore gauge, DEP-01 depth gauge, MIC-01 / MIC-02 outside micrometers,
  HGT-01 height gauge, DIAL-01 dial indicator (dimensional inspection), LEAK-01 leak tester, FLOW-01 flow meter,
  PRS-01 pressure gauge, VIB-01 vibration meter, MEG-01 insulation tester (run test), DIAL-02 dial indicator (final
  inspection). Columns: instrument_name, kind, work_centre_code, in_service_from (event time), last_calibrated_on,
  calibration_due, calibration_interval_days (365), status ('In use' / 'Calibration overdue').
- **sim_instrument_calibrations** (calibration_id `CAL-<instrument_id>-<NN>`): instrument_id, calibrated_on (event
  time), valid_until, result, certificate_doc `CC-<instrument_id>-<NN>`. Calibrated every 12 months, the next one a
  few days before the last runs out.
- `sim_inspection_results.instrument_id`: an instrument of the plan's kind at the operation's work centre, with a
  calibration valid on the result date.

### 12.5 Release gate per pump

A pump (serial) is **'Released'** only when all of these hold; otherwise it is **'Held'** (received and in stock,
but not released), and `release_note` says why:

- run test: the last attempt of flow, pressure and vibration passed (`run_test_result`);
- insulation check: the last attempt passed (`insulation_result`);
- final inspection: the pump was not scrapped there, and if it was a sampled pump with run-out out of limits, the
  concession is approved (`final_inspection_result` 'Pass' or 'Pass by concession');
- leak test, **lot level** (`leak_test_result`): pump heads have no serials, and the leak test is recorded per pump
  head unit inside its subassembly order. A pump head lot only holds the units whose last leak test passed (rule 1:
  every failure was scrapped or reworked and tested again). So the check is: in the pump head lot's order, the units
  whose last leak test passed = the units received. It does not say which tested pump head went into which pump;
- no NC of the pump's own order is open.

`released_at` = the receipt time, or later when an NC of the order was closed later. `required_documents` lists what
a release needs: `DRG-<item>`, the four `WI-` documents of the pump's route, the `MTC-` certificates of the lots in
its as-built down to the raw stock, and `TR-<serial_no>`. **Receipts still equal the real SI lines (rule 6
unchanged):** a held pump is received but not released.

*16-Dec:* the registry now holds these documents: `manage.py seed_production_documents` makes an approved synthetic
placeholder for every `SPEC-` (inspection specification, linked to its inspection plans and item), `TPR-` (test
procedure, linked to the route operation) and `CC-` (calibration certificate, linked to the instrument), and a
`TR-<serial_no>` test report for each released pump - by default only for the pilot pump FG00849 (about 1,800
reports); `--test-reports all` makes one for every released pump (about 21,000, several minutes). So the release gate
on the Production page (records AND registry) shows the other pumps' test reports as missing until that option is
run. `manage.py validate_thread` counts the missing documents per kind and reports them as a gap, not a failure.

### 12.6 Lots: owner and location

`sim_material_lots.owner` = 'SS Manufacturing' (every lot); `location_code` = 'RM-STORE' (supplier deliveries) or
'WIP' (made subassemblies and machined parts). Finished lots are not rows of sim_material_lots: their location is
`sim_production_receipts.warehouse_code` (and `sim_serials.location_code` per pump).

### 12.7 Assumptions

`ASSUMPTIONS` in `ml/production_demo.py` lists the production assumptions PRD-01 ... PRD-18 (routes, operation
times, working time, scrap and rework rates, work centre rates, inspection limits and sampling, the insulation
check, instruments, serial and motor serial rules, as-built allocation, release gate, deviations, supplier lots,
substitutes, open NCs), each `{"id", "area", "statement", "source", "approval_status": "Unverified"}`. *16-Dec:*
`ml/assumptions_register.py` collects these and the lists of the BOM, supply and order-to-sale demos into one table,
`sim_assumptions` (read at `/api/thread/assumptions`).

### 12.8 New reconciliation rules (checked before anything is written)

7. Requirement lines = the lines of the order's BOM revision (component, quantities, unit), required_qty by the rule
   above, frozen at release, the allowed substitute = the MBOM's; every issue is on a requirement line of its order,
   of the line's component or its allowed substitute.
8. One serial per pump started (scrapped = the order's scrap, released + held = received); per order, item and lot:
   as-built + assembly losses = issued; each pump has every requirement line it reached; each pump has one pump head
   and one motor, and no motor serial is used twice.
9. Every substitute issue has an approved Substitute deviation of its order, approved before the issue; every 'Use
   as is' NC has exactly one Concession, approved exactly when the NC is closed.
10. Every plan is labelled an unverified project assumption (and a test has its test procedure); every result's
    instrument is of the plan's kind, at the operation's work centre and calibrated on the result date; no released
    pump without a final Pass of each every-unit check, a passed final inspection (or an approved concession), a
    passed pump head lot, no open NC of its order, and its drawing and test report in required_documents.

### 12.9 Dry run (laptop, data to 31-Oct-2026, 15-Dec)

`venv\Scripts\python.exe ml\production_demo.py --dry-run`: all ten rules hold, about 90 s in all (verify got faster:
the MBOM lines are indexed once). Unchanged at 7,856 orders and 20,913 pumps received. New: 24,964 requirement
lines; 21,070 serials (20,841 released, 72 held, 157 scrapped); 147,186 as-built lines (21,070 motor serials); 656
deviations (136 substitute, 520 concession; 4 pending); 12 instruments, 36 calibrations; 478 inspection plans (77
insulation plans added) and 161,720 results. The random draws changed with the added check, so the scrap, rework
and NC numbers differ a little from 14-Dec (4,809 NCs, 44 open).

## 13. 18-Dec: every sold product of the seven families

The owner chose on 18-Dec to build the full set, not a sample. `ml/production_demo.py` (default `--scope all`) now
makes production records for every sold product of the BOM demo: TP trochoid pumps, CP coolant pumps, HM hydraulic
motors, GC gear pumps (GCI), PP vane pumps (Procon Pumps), CU coolant units and YP spare parts (YTH-PARTS).
22-Dec owner decision: GCI and YTH-PARTS are no longer loaded (`loader/load_gold.py` `EXCLUDED_CATEGORIES`) and the BOM
demo has no GC / YP family, so production makes the five families TP, CP, HM, PP, CU; the GC / YP routes and lathe
cells stay in the code but are never used (work centres are listed only when used).
`--scope family` = the 77 trochoid pumps of 14-Dec, `--scope pilot` = FG00849 and FG01241.

### 13.1 Anchors

- **Real SI receipt** (`anchor_kind` 'Real SI receipt'): one finished-product order per real `SI` line of any
  finished product (14,024 lines), as before.
- **Simulated: invoiced quarter**: a sold product with NO real SI receipt (the stock ledger has SI receipts for
  about 820 of the 3,972 sold products) gets one order per calendar quarter it was invoiced in, for the real units
  invoiced in that quarter (document_type 'INVOICE', qty > 0), received 1 - 8 days (a working day) before the
  quarter's first invoice and never before the first invoice day of the data; one anchor per product and day (a day
  earlier if taken). source_document_no / source_doc_row are NULL; the receipt document is 'SIM-FGR-<family>-NNNN'
  (PRD-19). 15,951 such anchors.
- So a simulated unit always exists before the invoice it is shipped on (the order-to-sale rule "never shipped
  before its real invoice" keeps holding).

### 13.2 Routes, cells and checks per family (PRD-20 - PRD-22)

- GC and PP use the trochoid pump's routes. CP and CU: a close-coupled pump run test (no coupling). HM: a torque check
  of the rotating group (TEST-TRQ) and a hydraulic run test (TEST-HYD; no motor, no insulation check). YP: the
  machined part is made like any machined component; the spare part itself gets only final inspection and packing.
- Each family turns its parts in its own cell of 4 CNC lathes (`sim_work_centres.cell_code` 'CNC-<family>'; YP 2
  lathes, kind 'cnc'). The trochoid cell is CNC-MC01, CNC-MC02 (the Machine Health lathes), CNC-TP03, CNC-TP04; the
  14-Dec orders still use MC01 / MC02 only.
- A check a family does not have is 'Not required' on the serial (insulation for HM and YP; the run test and the
  subassembly lot test for YP); every check it has must pass before release.
- New defects and instruments for the new checks (torque meter TQM-01, flow meter FLOW-02, leak tester LEAK-02,
  micrometer MIC-03).

### 13.3 How it is built (scale)

- Order numbers per family: 'PO-<family>-NNNN' (TP first, then CP, HM, GC, PP, CU, YP). Batch 1 = the 1,316 SI lines
  of the 77 trochoid pumps, built exactly as on 14-Dec (PO-TP-0001 ... PO-TP-1316); then chunks of 400 finished
  orders per family. Running numbers (lots, NCs, results, logs, deviations, receipts) continue across chunks.
- Supplier lots after batch 1: an open lot received by the issue time, else a new delivery sized for the next 45
  days of the chunk's demand.
- Each chunk is checked (rules 0 - 10) and written to staging tables (`<table>_stage`); the real tables are swapped in
  with one RENAME only after the last check held, so a failed run leaves the old tables as they were. The checks that
  need the whole set (lot use over all chunks, lathe overlaps, Machine Health runs, anchors without orders) run at
  the end.
- Indexes added: `sim_serials.item_code`, `sim_as_built_lines.component_item_code`.

### 13.4 Numbers (laptop, data to 31-Oct-2026, 18-Dec)

All rules 1 - 10 hold. 3,972 finished products with orders; 29,975 finished-product orders (316,751 units received),
25,243 subassembly orders, 90,964 machined-component orders; 124,707 lots (8,500 supplier deliveries); 659,806
issues; 550,021 operation logs (90,964 CNC turning); 20,700 inspection plans; 2,150,283 inspection results (34,148
failed); 64,215 NCs (983 open); 493,348 requirement lines; 318,645 serials (315,134 released, 1,617 held, 1,894
scrapped); 2,283,264 as-built lines; 12,789 deviations. About 11 minutes to build and check, about 1.1 GB of RAM
at the peak; writing adds a few minutes.

The 77 trochoid pumps: every order, lot, issue, result, NC, serial and as-built row of 15-Dec exists again with the
same keys. 33 machined orders were re-timed, because the Machine Health runs were regenerated after the 15-Dec
production run (the 15-Dec CNC logs overlapped 15 of the current runs - a rule 4 breach the new run removes); that
shifts the running numbers of the later issues, logs and NCs and some lot prices and costs. On the same inputs the
new code gives exactly the old rows.

### 13.5 How the app reads it (18-Dec, speed)

At this size the pages can no longer read the sim_ tables whole (the Production page did; it is gone since 18-Dec -
its views live on in the Product Lifecycle page, which calls `portal/production.py`, `bom.py` and `journey.py`; the
Analytics & ML Insights page that also called `thread_metrics.py` and `order_to_sale.py` was removed on 19-Dec).

- One product / order / serial: only its order trees (`top_order_no` of its finished-product orders), the lots their
  issues used and the orders that made those lots, its serials and as-built lines, by key (WHERE ... IN, chunks of
  400 keys, driver parameters).
- All products: MySQL works out the counts and sums (GROUP BY / COUNT / SUM, one query per KPI family); the reconciliation
  checks are SQL too. At most 4 of these heavy sums run at a time in the process, so they do not push each other's
  pages out of MySQL's buffer pool and each stays under the warehouse's 30 s limit per SELECT (unchanged).
- Short in-process caches as before (`CACHE_SECONDS` 300 s per module, `clear_cache()`).
- Four indexes for these reads, declared in `ml/production_demo.py` (MlTable `indexes`; a tuple = one index over
  several columns, a name over 64 characters becomes `ix_<table>_<first column>_cover`):
  - `sim_material_issues`: `ix_sim_material_issues_lot_no_cover` (lot_no, order_no, reason, cost_inr, item_code,
    qty, issued_at) - the material cost split and lot checks;
  - `sim_operation_logs`: `ix_sim_operation_logs_order_no_cover` (order_no, op_no, routing_id, work_centre_code, the
    quantities, planned / actual minutes and costs) - the operation cost split and cycle times;
  - `sim_inspection_results`: (order_no, attempt, result) - the first-pass sums;
  - `sim_as_built_lines`: deviation_no.
  They are already on the laptop (18-Dec); on the office PC they come with the next generator run (the tables are
  created with them). Without them the all-products sums are slow and may hit the 30 s limit.
