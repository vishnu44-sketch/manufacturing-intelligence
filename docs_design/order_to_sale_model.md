# Customer order to sale - handoffs, gates and the records behind them

16-Dec-2026. Design note for the order-to-sale chain of the in-scope trochoid pumps (since 18-Dec: of every sold
product of the seven families). It lives in `docs_design/`, NOT
in `docs/`, so it is not put into the AI's document store.

Code: `ml/order_to_sale_demo.py` (the generator and its checks), `portal/tests/test_order_to_sale_demo.py` (the tests).
Related notes: `docs_design/production_thread_data_model.md` (production thread, section 12: serials, as-built,
release gate), `docs_design/supply_paths_data_model.md` (purchasing and subcontracting), `docs_design/bom_demo_data_model.md`.

## 1. What this is, and what it is not

- **The chain from a customer order to the sale and back**, for the finished pumps that have simulated serials
  (`sim_serials`: 16-Dec the 77 TP trochoid pumps of the production demo; since 18-Dec every sold product of the
  seven families), with the handoff between the roles at each step
  and the gate (approval or acceptance rule) that must hold before the next role works.
- **Real data stays real.** The sales order lines (`fact_sales_order_lines`), invoice lines and credit notes
  (`fact_invoice_lines`) are read, never copied or changed. The new rows only reference real keys
  (`sales_order_line_id`, `invoice_line_id`, `invoice_number`, `customer_id`) and use real dates and values as inputs.
  Customer names are never written into these tables (only `customer_id`).
- **Everything else is simulated:** every table is a `sim_` table in `ss_gold`, every row has `synthetic = 'Y'` and a
  `source` column, every table has one event-time column. The generator writes only its own 11 tables and reads the
  others (BOM demo, production demo, supply demo, Machine Health demo) without changing them. Fixed seed: the same
  input gives exactly the same rows.
- **It is not** an ERP, a delivery tracker or a cost system. Costs are simulated; delivery dates are simulated; the
  roles are labels, not departments.

## 2. What the real data has, and what it lacks (the gap list)

Checked on ss_gold (data to 31-Oct-2026) for the 77 in-scope pumps:

- **Customer order (step 1):** 6,384 real sales order lines (Closed 6,142, Open 85, Canceled 157), order date,
  PROMISED delivery date (`delivery_date`; 0 before the order date, on average 14 days after it), quantity, price,
  customer. Lacking: an order acknowledgement, configuration options (the voltage is only inside the description), a
  credit check.
- **Configuration and BOM (steps 2 - 3):** nothing real - no BOM, drawing, change record, MRP run, capacity or shift
  data. All from the BOM and production demos.
- **Purchasing, receipts, inspection (steps 4 - 5):** nothing real per order - receipts exist only as totals in the
  stock ledger. All from the supply demo.
- **Fabrication and assembly (step 6):** the real stock ledger has the MR issues and SI receipts per day; the
  production orders are anchored on the real SI receipt lines, everything inside them is simulated. No link between an
  issue and a receipt exists in the data.
- **As-built, test, release (steps 7 - 8):** nothing real - no serials, tests or release records.
- **Finished stock (step 9):** real SI receipt quantity and date per product; no serial or lot of the finished stock.
- **Allocation and packing (step 10):** real invoice lines (6,494 lines on 5,959 invoices, 20,818 units). Every one
  links to exactly one SO line by `so_number + so_date + product`; no SO line is invoiced above its ordered quantity.
  Lacking: which unit (serial or lot) was shipped, a packing list.
- **Shipment and delivery (step 11):** only the PROMISED date on the order and the invoice date. There is no dispatch
  date, carrier, actual delivery date or proof of delivery in ss_gold. The real invoice date is on or before the
  promised date on 82.6 % of the in-scope invoices (a real figure).
- **Customer invoice (step 12):** real value before GST and freight (`net_taxable_value`) and credit notes. Lacking:
  the actual product cost (the cost here is simulated).
- **Returns and warranty (step 13):** 15 real credit note lines for in-scope pumps (38 units), each with its original
  invoice (all 15 found). The reason text is always the generic `Rate difference / return - <invoice>`: it cannot tell
  a price correction from a physical return and never names a quality problem. The credit value is either 100 % or
  5 % of the unit price. Lacking: return receipt, serial, failure description - so there are **no warranty / quality
  claims** in the data and none are invented.
- **Maintenance (support loop):** nothing real - the faults are the simulated Machine Health events.

## 3. The 12 roles (`sim_roles`)

The project has no departments, only staff users. These are labels the records use:

- **Sales / customer team** (SALES): customer orders, promised dates, configuration request, customer contact.
- **Product engineering** (PRODENG): EBOM, engineering changes, engineering change requests from field feedback.
- **Manufacturing engineering** (MFGENG): MBOM, routes, work instructions, substitutes and their deviations.
- **Planning** (PLANNING): material and capacity plan, frozen requirements, release of production orders.
- **Procurement** (PROCUREMENT): purchase orders, approved supplier parts, outside processing, supplier invoices.
- **Warehouse** (WAREHOUSE): goods receipts, lots, issues, finished stock, allocation (picking) and packing.
- **Production** (PRODUCTION): operations, the as-built record, the production receipt.
- **Maintenance** (MAINTENANCE): machines, faults, maintenance work orders.
- **Quality** (QUALITY): incoming inspection, inspection plans and results, NCs, concessions, instruments, the release
  gate, the quality review of claims.
- **Finance** (FINANCE): customer invoices and credit notes, costs and margins.
- **Logistics** (LOGISTICS): carriers, shipments, proof of delivery.
- **Service** (SERVICE): returns and warranty claims, the link of a claim to its serial.

### The role texts already in the data, and their role (`ROLE_TEXT_MAP`)

- `Design engineer (synthetic)` - sim_bom_headers.approved_by (EBOM) -> **Product engineering**
- `Engineering manager (synthetic)` - sim_engineering_changes.approved_by -> **Product engineering**
- `Manufacturing engineer (synthetic)` - sim_bom_headers.approved_by (MBOM) -> **Manufacturing engineering**
- `Production engineer (synthetic role)` - sim_deviations.approved_by (Substitute) -> **Manufacturing engineering**
- `Quality manager (synthetic role)` - sim_deviations.approved_by (Concession) -> **Quality**
- `Incoming quality inspector` - sim_incoming_inspections.inspector_role -> **Quality**
- `Subcontractor receiving check (for SS Manufacturing)` - sim_incoming_inspections.inspector_role -> **Quality**
  (done by the subcontractor for our Quality)
- operator codes `OPR-..` - sim_operation_logs.operator_code -> **Production**; `QC-..` -> **Quality**

verify() reads every distinct role text from those columns and stops when one maps to no role.

## 4. The chain (`sim_process_handoffs`, 14 rows)

Each row: step_no, step_name, from_role, to_role, trigger_event, input_records and output_records (table names),
gate, gate_check (how the data proves the gate), next_role, data_basis (`Real`, `Simulated`, `Real + simulated`),
real_data_gap.

1. Customer order -> configuration: Sales -> Product engineering. Gate: a known variant and an APPROVED MBOM
   effective on the order date (`sim_order_configurations.gate_status`).
2. Configuration -> released EBOM / MBOM: Product engineering -> Manufacturing engineering. Gate: revisions approved
   before they are effective; a proposed revision is never used.
3. Released MBOM -> material & capacity plan: Manufacturing engineering -> Planning. Gate: requirements frozen from
   the MBOM; planned load within the available hours (`sim_capacity_plan.over_capacity`).
4. Plan -> purchase / outside-processing / work orders: Planning -> Procurement. Gate: approved supplier parts only;
   work orders on the approved BOM and route.
5. Receipts & inspections: Procurement -> Quality. Gate: only the accepted quantity becomes a lot; rejects go back.
6. Fabrication & assembly: Warehouse -> Production. Gate: issues only from received lots on a requirement line.
7. As-built: Production -> Quality. Gate: every requirement line reached is in the as-built; deviations approved.
8. Final test & release: Quality -> Warehouse. Gate: the release gate per pump (`sim_serials.status`).
9. Finished stock: Warehouse -> Sales. Gate: only `Released` serials are stock that can be sold.
10. Allocation & packing: Sales -> Warehouse. Gate: released serials, released by the invoice date, first released
    first allocated, never twice (`sim_serial_allocations`).
11. Shipment & delivery: Warehouse -> Logistics. Gate: only allocated units ship; shipped invoice day + 0 - 2 days;
    delivered after shipped with a POD (`sim_shipments`).
12. Customer invoice: Logistics -> Finance. Gate: each invoice line belongs to one SO line; margin = real revenue -
    calibrated cost (`sim_cost_calibration`, `sim_order_margins`).
13. Returns / warranty feedback: Service -> Quality (next: Product engineering). Gate: credited units <= units shipped
    on the original invoice; quality claims reviewed, a repeated suspect item gets an ECR (`sim_returns_warranty`,
    `sim_field_feedback`).
14. Support loop - machine fault -> maintenance work order: Production -> Maintenance. Gate: back to production only
    after the corrective action is recorded (`sim_maintenance_work_orders`).

## 5. Tables and key formats

All in `ss_gold`; every column has a MySQL COMMENT (the texts are in `ml/order_to_sale_demo.py`,
`table_definitions()` returns them).

- **sim_roles** (role_code): role_name, owns, owned_tables, maps_from_role_texts, valid_from (event time).
- **sim_process_handoffs** (step_no): the columns of section 4, valid_from (event time).
- **sim_order_configurations** (sales_order_line_id): so_number, so_financial_year (e.g. `2425`), order_date (event
  time), promised_date, customer_id, product_code, so_line_status, ordered_qty, series, frame_no, suffix, power_kw,
  voltage, frequency, size_class, configuration (e.g. `PR-123-2C, 7.5 kW, 415V 50Hz, size L`), ebom_revision,
  bom_revision (the approved MBOM, e.g. `MBOM-FG00849-A`), bom_approved_by, bom_approved_at, gate_status (`Passed` /
  `Blocked`), gate_note.
- **sim_capacity_plan** (work_centre_code, month `YYYY-MM`): month_start (event time), month_end, working_days,
  hours_per_day, available_hours, operations, planned_load_min, planned_load_hours, actual_load_hours,
  utilisation_pct, actual_utilisation_pct, over_capacity (`Y` / `N`).
- **sim_serial_allocations** (allocation_id `ALC-000001`): invoice_line_id, invoice_number, invoice_date, so_number,
  so_date, customer_id, product_code, allocation_kind (`Released serial` / `From stock before the simulated records
  (no serial)`), serial_no (NULL for the no-serial part), qty, serial_released_at, allocated_at (event time),
  shipment_no.
- **sim_shipments** (shipment_no `SHP-00001`, one per invoice with in-scope lines): invoice_number, invoice_date,
  customer_id, sale_type, invoice_lines, serial_units, no_serial_units, total_units, packed_at, shipped_at (event
  time), carrier (fictional), transport_mode, packing_list_doc `PKL-00001`, delivery_proof_doc `POD-00001`,
  delivered_at, promised_date, invoiced_by_promised (real fact), on_time, days_late, status (`Delivered` /
  `In transit`).
- **sim_returns_warranty** (return_id `RET-00001`): credit_note_line_id, note_number, note_date (event time),
  original_invoice_number, original_invoice_line_id, customer_id, product_code, serial_no, qty, shipment_no, reason,
  credit_share_of_price_pct, kind (`Commercial return` / `Warranty / quality claim` / `Unclassified`), kind_rule,
  link_basis.
- **sim_field_feedback** (feedback_no `FFB-00001`): return_id, serial_no, product_code, order_no, as_built_lots,
  suspected_role, suspected_item_code, suspected_lot_no, suspected_component_serial, suspicion_rule, action
  (`Quality review` / `Engineering change request ECR-0001`), ecr_no, raised_at (event time). Empty today (no quality
  claims in the real data) but defined.
- **sim_maintenance_work_orders** (wo_no `MWO-00001`): machine_id, machine_name, work_centre_code, run_id (the linked
  Machine Health run), run_product_code, fault_event_id, fault, action_event_id, action, action_outcome, started_at
  (event time), finished_at, downtime_min, spare_parts_used (fictional `SP-..` items), spare_parts_cost_inr,
  affected_window_end, affected_operations, affected_orders, affected_good_qty, affected_scrap_qty,
  affected_downtime_min, affected_log_ids (first 20), production_note.
- **sim_cost_calibration** (product_code, one row per in-scope pump): invoiced_units (real net units of the positive
  sale lines), avg_real_price_inr (**REAL**: SUM(net_taxable_value) / SUM(net_quantity), before GST),
  costed_units (units with a serial cost), costed_avg_price_inr (real average price of those units),
  simulated_cost_per_unit_inr (**SIMULATED**, weighted by the serial units), target_share (0.70),
  calibration_factor, calibrated_cost_per_unit_inr (**CALIBRATED**), note (the calibration in words, or why there is
  no factor), calibrated_on (= the stock date, event time).
- **sim_order_margins** (invoice_line_id): invoice_number, invoice_date (event time), shipment_no, so_number,
  customer_id, product_code, qty, serial_units, no_serial_units, revenue_inr (**REAL**), covered_revenue_inr,
  simulated_cost_inr (**SIMULATED**), calibration_factor, calibrated_cost_inr (**CALIBRATED**), margin_inr and
  margin_pct (on the calibrated cost), simulated_margin_inr and simulated_margin_pct (on the uncalibrated cost, for
  transparency), cost_coverage_pct, credit_notes_inr (real, shown beside), revenue_basis, cost_basis.

### Links

    fact_sales_order_lines.sales_order_line_id <- sim_order_configurations.sales_order_line_id
    fact_invoice_lines.invoice_line_id         <- sim_serial_allocations, sim_order_margins (sales),
                                                  sim_returns_warranty.credit_note_line_id (credit notes)
    fact_invoice_lines (so_number, so_date, product) -> fact_sales_order_lines (so_number, order_date, product)
    sim_serials.serial_no      <- sim_serial_allocations.serial_no, sim_returns_warranty.serial_no, sim_field_feedback
    sim_shipments.shipment_no  <- sim_serial_allocations, sim_order_margins, sim_returns_warranty
    sim_bom_headers.bom_id     <- sim_order_configurations.bom_revision / ebom_revision
    sim_machine_events.event_id <- sim_maintenance_work_orders.fault_event_id / action_event_id
    sim_operation_logs.log_id  <- sim_maintenance_work_orders.affected_log_ids; work centre + month -> sim_capacity_plan

## 6. Rules (verify(); one problem stops the run, nothing is written)

0. Every row is marked synthetic, has exactly the table's columns, a source and a unique key.
1. 12 roles; every handoff names known roles and known tables (ss_gold tables or this command's own); every role text
   found in the other generators' data maps to one role.
2. One configuration per real in-scope SO line; `Passed` exactly when an approved MBOM revision is effective on the
   order date, and bom_revision names it.
3. Capacity: per work centre the planned minutes add up to the operation logs; available hours = hours per day x
   Monday - Saturday days; utilisation and the over-capacity flag follow.
4. Allocations: only `Released` serials of the same product, released on or before the invoice date and before the
   allocation time; no serial twice; per invoice line net qty = serial units + no-serial units; a no-serial unit only
   when no released serial was left (every serial released by then is already allocated).
5. Shipments: one per invoice with allocations; units = the allocations; packed on the invoice day after the last
   release; shipped on the invoice day or up to 2 days after, never after the stock date; delivered after shipped
   with a POD, else `In transit` beyond the stock date; on time = delivered by the promised date.
6. Returns: only from real credit note lines of in-scope pumps, qty = the note's units; a serial was allocated to the
   original invoice for the same product and customer, is returned once and was shipped before the note; returned
   qty per original invoice and product <= the qty shipped on it; kind by the rule.
7. Field feedback: one per quality claim with a serial, none else; the action fits the ECR number.
8. Maintenance: one WO per fault event; finished after started; downtime = the minutes between; affected logs on
   the machine's work centre inside the 7-day window.
9. Margins and calibration: one margin row per allocated invoice line; revenue = the real line value; simulated
   cost = the serials' cost; calibrated cost = simulated cost x the pump's factor; margin = covered revenue -
   calibrated cost (simulated margin = covered revenue - simulated cost); serial + no-serial units = qty. One
   calibration row per in-scope pump; every line carries its pump's factor; per pump the sum of calibrated cost /
   the sum of covered revenue = 70 % within 0.5 percentage points; no factor exactly when the pump has no costed unit.

## 7. How the records are made

- **Configuration:** the variant from `sim_product_variants` (series, frame, suffix, kW, size) and the voltage and
  frequency from the description (`(415V 50Hz)`). The MBOM revision is the approved one effective on the real order
  date (`approval_status = 'Approved'`, `effective_from <= order_date <= effective_to`); a `Proposed` revision (like
  revision C of FG00849) is never taken.
- **Capacity:** planned load = planned setup + run minutes of `sim_operation_logs`, counted in the calendar month of
  `setup_start`; available hours = `sim_work_centres.hours_per_day` (16) x Monday - Saturday days of the month. Every
  work centre gets a row for every month of the span, also months without load.
- **Allocation (FIFO):** the real invoice lines (`document_type = 'INVOICE'`, net quantity > 0) are taken in
  invoice-date, invoice-number, line order. Per product the released serials are sorted by released_at; each line
  takes the earliest unallocated ones released on or before its invoice date. When none is left, the rest of the line
  is one row `From stock before the simulated records (no serial)` with its quantity. Held and scrapped pumps are never
  allocated; debit notes carry no goods and are left out; a returned serial is never allocated again.
- **Shipment:** packed on the invoice day from 09:00 (within 5 hours), never before the last allocated pump was
  released. Shipped on the invoice day (60 %), 1 day (30 %) or 2 days (10 %) after it - a GST tax invoice is issued at
  or before the goods leave - but never after the stock date. Domestic: road, 1 - 5 days, one of three fictional
  carriers. Export: delivered when handed to the fictional forwarder at the Indian port (FOB), 2 - 5 days after
  shipping. A Sunday delivery moves to Monday. Not delivered by the end of the stock date = `In transit`. Promised
  date = the earliest promised date of the invoice's SO lines.
- **Returns:** each real credit note line of an in-scope pump finds its original invoice line (same invoice number
  and product). It takes the serials allocated to that line in allocation order (first shipped, first returned),
  never one twice; units beyond them get one no-serial row. Kind rule: a reason with a quality word (warranty,
  defect, damage, leak, fail, noise, vibration, seized, burnt, insulation, ...) = `Warranty / quality claim`; a
  commercial reason (return, rate difference, price, discount, ...) credited at >= 90 % of the original unit value =
  `Commercial return` (the units were credited in full); anything else = `Unclassified` (a commercial reason at 5 %
  is a price correction or a part return - the text cannot tell; the link text says whether it came back is not known).
- **Field feedback:** only for quality claims with a serial. The suspected item is the as-built line of the role the
  reason points at (motor words -> Motor, coupling words -> Coupling, else the pump head lot); the action is
  `Quality review`, or `Engineering change request ECR-0001` (one ECR number per item) when the same item is suspected
  in 2 claims within 180 days.
- **Maintenance:** one work order per `Fault flagged` event, in fault-time order; finished = the next corrective event
  of the same run (Tool replacement, Feed reduction, Drive service, Cooling service). Spare parts by action, fictional:
  SP-INS-01 insert set (1,800 INR), SP-DRV-01 drive fuse and contactor kit (2,600), SP-FLT-02 cabinet fan filter
  (450), SP-CLT-01 coolant filter (900), SP-CLT-02 coolant concentrate 5 L (1,500). Affected production = the operation
  logs on the machine's work centre (CNC-MC01 / CNC-MC02) that start within 7 days of the fault; the machining centres
  MC03 / MC04 are in no production route, so nothing is affected there.
- **Margins:** simulated cost per pump = (finished order's actual material cost + the actual operation cost of every
  order of its tree) / the order's good units - the same as `ml/production_demo.py`. Line simulated cost = the sum
  over its allocated serials. Covered revenue = revenue x serial units / qty. Units without a serial have no cost and
  are left out of the margin (cost_coverage_pct says how much is covered). Credit notes on the invoice and product are
  shown on its first line (`credit_notes_inr`), not netted.
- **Cost calibration (chosen 16-Dec, OTS-13):** the simulated costs (standard costs of the BOM demo) are not tied to
  real prices, so per pump they are scaled: factor = `COST_SHARE_OF_PRICE` (0.70) x the average real price of the
  costed units / their average simulated cost per pump; calibrated cost = simulated cost x factor; margin = covered
  revenue - calibrated cost. The factor uses the price of the costed units (`costed_avg_price_inr`), not the average
  over all invoiced units (`avg_real_price_inr`, also stored), so that per pump the calibrated cost is exactly 70 % of
  the revenue it is compared with. The 70 % is a project assumption, not a real cost: the calibrated margin is about
  30 % on every pump by construction; what varies is the line-to-line spread (price per customer, the cost of the
  serial's order). The uncalibrated simulated cost and margin stay in the table for transparency.

## 8. Assumptions (all `Unverified`; `ASSUMPTIONS` in the code)

- OTS-01 Data: only orders, invoices and credit notes are real; every other record here is generated.
- OTS-02 Scope: the finished products with simulated serials (16-Dec: 77 trochoid pumps; 18-Dec: every sold product
  of the seven families, 3,972 products); all their real lines, nothing else.
- OTS-03 Roles: 12 labels, no departments; the existing role texts map to them.
- OTS-04 Configuration: catalogue variant + voltage from the description; gate = approved MBOM on the order date.
- OTS-05 Capacity: hours per day x Monday - Saturday days, no holidays; load in the month the setup starts.
- OTS-06 Allocation: FIFO released serials released by the invoice date, never twice; no serial invented.
- OTS-07 Shipping: packed on the invoice day; shipped day 0 / 1 / 2 (60 / 30 / 10 %); road 1 - 5 days; export FOB at
  the port 2 - 5 days; fictional carriers.
- OTS-08 Delivery: in transit when not delivered by the stock date; on time against the earliest promised date.
- OTS-09 Returns: first shipped first returned; the kind rule above.
- OTS-10 Field feedback: only real quality claims; suspect by reason words; ECR on 2 claims in 180 days.
- OTS-11 Maintenance: one WO per fault; finished at the corrective event; fictional spares; 7-day affected window.
- OTS-12 Margin: revenue REAL, cost SIMULATED, margin on the covered revenue; credit notes beside it.
- OTS-13 Cost calibration: the calibrated cost of a pump is 70 % of its average real selling price - a project
  assumption, not a real cost; margin on the calibrated cost, the simulated one beside it.

## 9. Dry run (laptop, data to 31-Oct-2026, 16-Dec)

`venv\Scripts\python.exe ml\order_to_sale_demo.py --dry-run`: all ten rules hold, about 10 - 40 s (mostly reading).

- Real data checks: 6,494 of 6,494 invoice lines link to one SO line; 0 SO lines invoiced above the ordered quantity;
  15 of 15 credit note lines find their original invoice line.
- Configurations: 6,384 SO lines of 77 pumps; gate passed 6,384, blocked 0; all on revision A (revision B starts
  1-Jan-2027).
- Capacity: 384 work-centre months (12 x 32), 0 over capacity; highest ASSY-FIN Sep 2026, 68.5 % planned (72.3 %
  actual incl. downtime).
- Allocations: 6,494 invoice lines on 5,959 invoices, 20,818 units = 19,461 released serials + 1,357 units without a
  serial (406 lines, most in Apr - Jul 2024, when sales came from stock made before the simulated records start);
  1,380 released serials are still in stock at the stock date.
- Shipments: 5,959 (5,943 delivered, 16 in transit); on time 4,047 of 5,943 = 68.1 % (simulated delivery against the
  real promised date).
- Returns: 15 credit note lines, 38 units (36 linked to a serial); 11 units `Commercial return` (credited in full), 27
  `Unclassified` (5 % credits); 0 quality claims, so `sim_field_feedback` is empty.
- Maintenance: 52 work orders (25 on the production lathes MC01 / MC02), 2,494 minutes downtime, 117,650 INR of
  fictional spares; 395 production operations in the 7 days after a lathe fault.
- Margins: revenue 783,963,704 INR (real), of it 738,780,590 INR with a cost. Calibrated cost 517,146,446 INR ->
  margin 221,634,143 INR = 30.0 %. Uncalibrated simulated cost 439,828,045 INR -> 298,952,545 INR = 40.5 %, with the
  margin per pump code running from -1,381 % (FG01324) to +95 % (FG00057) before calibration.
- Cost calibration: all 77 pumps have a factor; min 0.047 (FG01324), median 1.148, max 13.81 (FG00057). 35 pumps had
  a simulated cost above 70 % of the real price (factor < 1), 42 below it. Factor < 0.2 (simulated cost more than
  5 x the target): FG01324, FG00331, FG02588, FG02948, FG00102, FG00893, FG00629, FG01900. Factor > 5 (less than a
  fifth of the target): FG00202, FG02239, FG00022, FG02945, FG01133, FG01330, FG01462, FG00121, FG03528, FG01193,
  FG02459, FG01693, FG00027, FG00154, FG00097, FG02026, FG00032, FG00057. So the made-up standard costs were off by
  up to about 20 x in either direction against the real prices.
- Rows: sim_roles 12, sim_process_handoffs 14, sim_order_configurations 6,384, sim_capacity_plan 384,
  sim_serial_allocations 19,867, sim_shipments 5,959, sim_returns_warranty 38, sim_field_feedback 0,
  sim_maintenance_work_orders 52, sim_cost_calibration 77, sim_order_margins 6,494.

### 18-Dec run: every sold product (data to 31-Oct-2026)

`ml/order_to_sale_demo.py` needed only scale changes (the production demo now covers all seven families): it reads
the full production orders only for the example product's trees, one cost row per finished-product order, the
operation load grouped by MySQL, and the as-built rows only of the example. All rules 0 - 9 hold, including "a
simulated shipment is never dated before its real invoice". About 5 minutes (3 to build and check), about 1.3 GB of
RAM at the peak.

- Real data checks: 99,515 of 99,515 invoice lines link to one SO line; 242 of 242 credit note lines find their
  original invoice line.
- Configurations: 98,643 SO lines of 3,972 products (all passed the gate).
- Allocations: 99,515 invoice lines on 32,003 invoices, 314,964 units = 298,678 released serials + 16,286 units without
  a serial (4,883 lines, sold from stock made before the simulated records start); 16,456 released serials still in
  stock at the stock date. 303,561 allocation rows.
- Shipments: 32,003 (31,859 delivered, 144 in transit); on time 66.75 %.
- Returns: 242 credit note lines, 624 units (590 linked to a serial); 601 rows. Field feedback still 0 (no quality
  claim among the credit notes).
- Maintenance: 62 work orders. Cost calibration: 3,965 of 3,972 products have a factor (median 1.75; 7 have none -
  no invoiced unit has a released serial); calibrated margin 30.0 % by construction (OTS-13).
- Capacity: 1,248 work-centre months, 338 over capacity (highest ASSY-PH Apr 2026, 691 % planned). The manual
  benches and test rigs are still one per work centre and shared by every family, so the plan shows them far over
  capacity at the new volume (open point below).

### 18-Dec: how the app reads it (speed)

The order-to-sale page and `/api/order-to-sale/*` are gone since 18-Dec; `portal/order_to_sale.py` is called by the
Product Lifecycle page (journey.py: a product's sales order lines) and `manage.py validate_thread` (overview). The
Analytics & ML Insights page that also read the overview was removed on 19-Dec.
With about 99,000 order lines, invoice lines and margin rows the big tables are no longer read whole:

- The KPIs and gate checks are worked out by MySQL (GROUP BY / COUNT / SUM, one query per KPI family: configurations,
  order lines, margins, invoice links, shipments, as-built counts). Only the small tables (roles, handoffs, capacity
  plan, returns, feedback, work orders, calibration, credit notes) and the few shipment columns the shipping rules
  need are read. `overview(checks=False)` leaves the gate checks out (the removed Analytics page asked for it that way).
- One product: its allocations (`sim_serial_allocations.product_code`) and the shipments they name, by key.
- The 30 s limit per SELECT is unchanged; reads and replies are kept `CACHE_SECONDS` (300 s).

### The example: one order of FG00849 through the whole chain (ids only)

`examples()` picks the first FG00849 invoice line whose units all have serials, that is delivered, and whose serial's
tree has a bought motor lot with supply records and a casing lot with an outside-processing order:

1. Real SO 125 (FY 2425), SO line 382, customer id 14, FG00849 x 1, ordered 04-Apr-2024, promised 15-Apr-2024.
2. Configuration `PR-123-2C, 7.5 kW, 415V 50Hz, size L`; EBOM-FG00849-A, MBOM-FG00849-A (approved 25-Mar-2024) ->
   gate Passed.
3. Serial SN-TP-0015-001 built on PO-TP-0015 (67 good); 7 frozen requirement lines; capacity that month 8 - 52 % per
   work centre.
4. In-house part: casing MC-TPCS-RM0011 on PO-TP-0015-CS -> lot FL-TP-0015-CS (raw lot LOT-RM0011-001), op 10
   SAW-01, op 20 CNC-MC02, op 30 DEBURR-01, op 40 INSP-DIM.
5. Bought part: motor lot LOT-PP-MOT-0750-001 (motor serial LOT-PP-MOT-0750-001-019) <- PO-SUP-00002/1 (SUP03)
   -> GRN-00040 -> IQC-00040 Accepted -> SINV-00036 Matched.
6. Subcontracted: OSP-00001 stress relieving of RM0011 at SUB01 (DC-00001 -> RDC-00001) = raw lot LOT-RM0011-001 in
   this pump's casing.
7. As-built: 7 lines, pump head lot FL-TP-0015-SA, machined lots FL-TP-0015-CS / -RT / -SH / -CV.
8. Released 11-Apr-2024 at warehouse 03.
9. ALC-000045 -> SHP-00020 packed and shipped 11-Apr-2024, PKL-00020, delivered 13-Apr-2024 (POD-00020), on time.
10. Real invoice SSMI/D/2425/84 line 322: revenue 23,920 INR (real); simulated cost 32,611.20 INR x factor 0.501722
    = calibrated cost 16,361.76 INR -> margin 7,558.24 INR (31.6 %; uncalibrated -8,691.20 INR).

## 10. How to run

Needs the BOM demo, the production demo and the Machine Health step in `ss_gold` first (the supply demo only for the
example's purchasing records).

    venv\Scripts\python.exe ml\order_to_sale_demo.py --dry-run     build and check, write nothing (prints the
                                                                   numbers and the FG00849 example)
    venv\Scripts\python.exe ml\order_to_sale_demo.py               build, check and write the 11 tables
    docker compose --profile load run --rm --entrypoint python loader ml/order_to_sale_demo.py      (office Docker)
    python -m pytest -q portal/tests/test_order_to_sale_demo.py    tests on small fake inputs, no MySQL

Run it again after `ml/production_demo.py` (the serials and costs change) and after a data load (new orders,
invoices and credit notes).

## 11. Open points

- 18-Dec: the shared manual benches and test rigs (ASSY-PH, ASSY-FIN, TEST-RUN ...) are far over capacity now that
  every family is made. Either give each family its own benches (a production demo change) or a number of stations
  per work centre; until then the capacity plan of the manual centres is not meaningful.

- The calibrated margin is about 30 % by construction (OTS-13). A real cost (or a real target margin per product
  family) would replace the 70 % assumption; until then a margin is never a business number.
- Ask the business for real dispatch and delivery dates and for the meaning of each credit note (price correction,
  commercial return or quality claim); the kind rule then becomes a lookup.
- The capacity plan shows no overloaded month at 16 hours a day; a shift calendar with holidays would lower the
  available hours.
