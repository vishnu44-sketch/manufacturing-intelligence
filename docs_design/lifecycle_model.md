# Customer lifecycle - RFQ to warranty claim, and the records behind it

17-Dec-2026. Design note for the customer lifecycle records of the Knowledge graph. It lives in `docs_design/`, NOT in
`docs/`, so it is not put into the AI's document store.

Code: `ml/lifecycle_demo.py` (the generator and its checks), `portal/tests/test_lifecycle_demo.py` (the tests).
Related notes: `docs_design/order_to_sale_model.md` (shipments, allocations, returns, margins),
`docs_design/production_thread_data_model.md` (production orders, serials, as-built), `docs_design/bom_demo_data_model.md`.

## 1. What this is, and what it is not

- **One lifecycle per customer, the same for all customers:** customer -> RFQ / quote -> sales person -> category ->
  product -> BOM -> raw material -> planned vs actual production -> shipment -> invoice -> payment -> service ticket ->
  warranty claim. The Knowledge graph follows it step by step, each step filtered by the steps before.
- **Real data stays real.** Sales order lines (`fact_sales_order_lines`) and invoices (`fact_invoice_lines`) are read,
  never copied or changed. The new rows only reference real keys (`sales_order_line_id`, `so_number`,
  `invoice_number`, `customer_id`, `sales_person_id`, `product_id`) and use real dates, quantities, prices and payment
  terms. Customer names are never written into these tables.
- **The rest is simulated:** 5 `sim_` tables in `ss_gold`, every row `synthetic = 'Y'` and a `source` column. The
  generator writes only its own tables and never `sim_field_feedback` or `sim_returns_warranty` (they belong to
  `ml/order_to_sale_demo.py`) or any real table. Fixed seed (`SEED = 20261217`): the same input gives the same rows.
- **It is not** a CRM, a receivables ledger or a service desk: win rates, payments, tickets and claims are made up
  to show what the lifecycle would look like with that data, labelled "Simulated record" everywhere.

## 2. What the real data has, what is simulated, what is still missing

Along the chain asked for (RFQ -> costing -> order -> procurement -> planning -> production -> shipment -> invoice ->
support -> warranty), checked on ss_gold (data to 31-Oct-2026):

- **RFQ / enquiry:** nothing real. Simulated: `sim_rfqs` (this note).
- **Costing / quote:** nothing real (no cost per product or order). Simulated: the quote price, estimated cost and
  margin of `sim_rfqs`; the calibrated serial cost of `sim_order_margins` (order-to-sale); the Cost Estimator page
  (STEP-based, `portal/cost_demo.py`).
- **Order:** REAL - 99,701 sales order lines of 32,200 orders (order date, promised date, customer, sales person,
  product, quantity, price, discount, payment terms, status).
- **Procurement:** nothing real per order (stock purchase movements only). Simulated: the supply demo
  (`sim_purchase_orders`, `sim_goods_receipts`, ...), for the materials of the 77 trochoid pumps (18-Dec: of every
  sold product of the seven families).
- **Planning and production:** real only as daily stock ledger totals (MR issues, SI receipts). Simulated: production
  orders with planned vs actual start / finish, operations, lots, serials, as-built (`ml/production_demo.py`, 77
  trochoid pumps; 18-Dec: every sold product of the seven families).
- **Shipment:** real only the promised date and the invoice date. Simulated: `sim_shipments`, `sim_serial_allocations`
  (77 trochoid pumps; 18-Dec: every sold product of the seven families).
- **Invoice:** REAL - 32,944 invoices, 242 credit notes.
- **Payment:** nothing real. Simulated: `sim_customer_payments` (all invoices, this note).
- **Support / service:** nothing real. Simulated: `sim_service_tickets` (delivered units with simulated serials; 18-Dec every family, before the trochoid pumps only).
- **Warranty:** real only the credit notes (a reason text that cannot tell a price correction from a return).
  Simulated: `sim_warranty_terms`, `sim_warranty_claims` (this note), `sim_returns_warranty` (order-to-sale).
- **Still missing everywhere (not simulated either):** real competitor names, contact persons and enquiry channels of
  an RFQ; dunning and bank receipts behind a payment; the service engineers, their time sheets and spare parts stock;
  supplier recovery of a warranty cost. (17-Dec also: shipments, serials, tickets and claims of the products outside
  the 77 trochoid pumps - simulated for every sold product since 18-Dec.)

## 3. Tables and key formats

- `sim_rfqs` - one row per RFQ LINE. Key (`rfq_no`, `rfq_line_no`). `rfq_no` 'RFQ-2526-000001' (financial year of
  the enquiry date + running number in enquiry-date order), `quote_no` 'QT-2526-000001' (the same number; NULL when
  'No quote'). Columns: rfq_no, rfq_line_no, customer_id, sales_person_id, product_id, product_code, category, qty,
  enquiry_date, quote_no, quote_date, quoted_unit_price_inr, estimated_unit_cost_inr, cost_basis, quoted_margin_pct,
  status, lost_reason, decision_date, so_number, sales_order_line_id, source, synthetic.
- `sim_customer_payments` - one row per real invoice (document_type 'INVOICE'). Key `invoice_number`. Columns:
  invoice_number, customer_id, invoice_date, invoice_amount_inr, payment_terms, terms_days (added: the days read from
  the terms text), due_date, paid_date, paid_amount_inr, days_late, status, source, synthetic.
- `sim_warranty_terms` - one row per product family (17-Dec: TP, CP, HM; 18-Dec: all seven - TP, CP, HM, GC, PP,
  CU, YP). Key `family_code`. Columns: family_code, category,
  warranty_months, starts_from, source, synthetic.
- `sim_service_tickets` - key `ticket_no` 'TKT-00001' (opened_at order). Columns: ticket_no, serial_no, product_code,
  customer_id, shipment_no, invoice_number, opened_at, channel, category, severity, first_response_hours,
  visit_required, visit_date, closed_at, resolution, in_warranty, claim_no, source, synthetic.
- `sim_warranty_claims` - key `claim_no` 'CLM-00001' (claim date order). Columns: claim_no, ticket_no, serial_no,
  product_code, customer_id, claim_date, failure_mode, suspected_item_code, suspected_lot_no, decision,
  reject_reason, repair_action, claim_cost_inr, return_id, source, synthetic.

- `sim_service_visits` (18-Dec) - key `visit_no` 'SV-0000001' (serial_no order, then visit date order). Columns:
  visit_no, serial_no, product_code, customer_id, shipment_no, invoice_number, visit_type, status, visit_date,
  engineer, result, running_hours, next_due_date, ticket_no, in_warranty, source, synthetic. Indexes: serial_no,
  shipment_no, customer_id, product_code.

Indexes on the join columns: sim_rfqs (customer_id, sales_person_id, product_id, product_code, category, so_number,
sales_order_line_id, status); payments (customer_id, status, invoice_date); tickets (serial_no, product_code,
customer_id, shipment_no, invoice_number, claim_no); claims (ticket_no, serial_no, product_code, customer_id,
suspected_item_code, return_id).

### Links

- won RFQ line -> `fact_sales_order_lines.sales_order_line_id` (1:1); an RFQ's `so_number` + its decision date (= the
  order date) name the real order.
- payment -> `fact_invoice_lines.invoice_number`; its terms come from the order of the invoice (so_number + so_date).
- ticket -> `sim_serials.serial_no` -> `sim_production_orders.order_no` (planned vs actual), `sim_shipments.shipment_no`,
  the real invoice; claim -> ticket, `sim_items.item_code` (suspected item), `sim_material_lots.lot_no`,
  `sim_returns_warranty.return_id`.

## 4. How the records are made

- **Category** = the Knowledge graph's rule: COALESCE(product_category, sap_segment, 'Not classified').
- **Won RFQ lines:** every real SO line, grouped by order (so_number + financial year; one order has one date,
  customer, sales person and terms in the data). Enquiry 3 - 30 days before the order date, quote 1 - 7 days after the
  enquiry (never after the order date), decision = the order date. Quantity and price = the real line (price before
  discount).
- **Cost of a quote:** 'Simulated order cost' when the won line's order and product have calibrated serial costs in
  `sim_order_margins` (cost per serial unit = SUM(calibrated_cost_inr) / SUM(serial_units) of its invoice lines,
  matched by so_number + so_date + product); otherwise 'Assumed margin by category': the product's reference price
  (average real unit price before discount over all its SO lines) x (1 - the category's assumed margin, 18 - 34 %
  by fixed seed). Lost and open lines always use the assumed basis. Margin % = (price - cost) / price x 100.
- **Not-won lines:** per category and sales person a target win rate p = 37.5 % +- up to 5 points (category) +- up to
  7 points (sales person), kept within 22 - 60 %. Each won line brings (1 - p) / p not-won lines on average (whole
  part plus a random extra). They are grouped into made-up enquiries of 1 - 3 lines of the same customer and sales
  person, products drawn from the same category (weighted by how often they were ordered), quantity 0.5 - 2 x the
  won line's. Enquiry date within 150 days of the customer's real order, never in the last 7 days of the data. 12 %
  get 'No quote' (decided 1 - 5 days later, no quote, no price); the rest are quoted 1 - 7 days later at the
  reference price x 0.97 - 1.10 and decided 7 - 45 days after the quote: 'Lost' with a reason (Price 34 %, Lead time
  20 %, No response 16 %, Lost to competitor 16 %, Specification 14 %; a price loss was quoted at 1.06 - 1.20 x), or
  'Open' when the decision would fall after the newest order date (so only enquiries of the last 52 days).
- **Win rate** = Won lines / decided lines (status <> 'Open').
- **Payments:** amount = SUM(net_line_total_incl_gst) of the invoice (net_taxable_value where missing). Terms days:
  'Net-N' = N, '100% ADVANCE' = 0 (paid 0 - 7 days before the invoice, not before the order: always on time),
  'Immediate Against Supply' = 0, no terms / not found = 30. Each customer has a payer profile (fixed seed): prompt
  60 % (12 % of payments late by 1 - 12 days), slow 30 % (55 %, 5 - 50 days), poor 10 % (80 %, 15 - 120 days); on-time
  payments come 0 - 10 days before the due date. A payment that would come after the as-of date (the newest invoice
  date, 31-Oct-2026) is not made yet: 'Outstanding', or 'Part paid' (25 %) with 30 - 80 % paid. A few older invoices
  stay part paid (1 - 6 % by profile) or never paid (0 / 0.4 / 3 %).
- **Warranty terms:** TP 18 months, CP and HM 12 months, from the delivery date (assumption).
- **Tickets:** on serials of `sim_serial_allocations` whose shipment is 'Delivered' by the as-of date. 7 % of them
  (60 % of a serial returned on a real credit note) draw a ticket 1 - 60 days (35 %), 61 - 365 days (40 %) or 366 -
  760 days (25 %) after delivery (a returned serial: 3 - 20 days before its credit note); 12 % a second one 20 - 300
  days later. Tickets after the as-of date are dropped, so about 5 % of delivered pumps have one. Category: within 30
  days of delivery 40 % installation queries, otherwise by weight (Leak 20 %, Installation 18 %, Noise 15 %, Spares
  13 %, Low flow 12 %, Motor trip 12 %, Overheating 10 %); severity, response hours and a site visit by category and
  severity; closed 1 - 20 days later (not before the visit and the claim decision); still open when that is after the
  as-of date. in_warranty = opened on or before delivery date + warranty months.
- **Claims:** half of the in-warranty fault tickets (Noise, Leak, Low flow, Motor trip, Overheating; every first
  ticket of a returned serial), raised 0 - 3 days after the ticket. Suspected item by failure: leak -> seal; noise ->
  bearing (60 %) or coupling; low flow -> rotor set; motor trip -> motor; overheating -> motor (60 %) or bearing. Motor
  and coupling come from the pump's as-built line (with its lot); seal, bearing and rotor set from the issues of the
  pump head's subassembly order (the as-built pump head lot -> sim_production_receipts -> sim_material_issues), with
  the lot only when exactly one lot of that item was issued to that order (else NULL: not traceable to one lot).
  Decision: claims of the last 30 days 70 % 'Under review'; otherwise 30 % 'Rejected' (dry running, installation,
  contaminated fluid, overload, handling damage) and the rest 'Accepted' with repair on site (35 %), replace part
  (55 %) or replace unit (10 %, at the pump's calibrated cost of sim_cost_calibration). return_id = the
  sim_returns_warranty row of the same serial.

### After-sale visits (18-Dec, sim_service_visits)

Built from the existing records only: every serial of sim_serial_allocations whose sim_shipments row has delivered_at
(297,371 units; the 1,307 in transit get none), the tickets and claims of this generator and the warranty terms.
- 'Installation and commissioning' 1 - 10 days after the delivery day (no later than the unit's first ticket visit);
  after the data end (31-Oct-2026, the newest invoice date) it is 'Scheduled'. For YP spare parts it is the fitment
  check and their only routine visit.
- 'Preventive maintenance' due every 6 months after commissioning; a done visit lies 5 days before to 10 days after
  its due day (never after the data end); the first due day after the data end is one 'Scheduled' row.
- 'Warranty inspection' 7 - 21 days before the warranty end (delivery + warranty_months) when that end is on or
  before the data end.
- 'Complaint visit' = one per ticket with visit_required 'Y': its ticket_no and visit_date ('Done'); a visit still to
  come (ticket visit_date NULL) is 'Scheduled' on the planned day (the tickets table is unchanged).
- Results of routine visits: OK 85 %, Adjusted 12 %, Part replaced 3 % (fixed seed); a complaint visit follows its
  ticket and claim (accepted claim: repair on site -> Adjusted, replace part / unit -> Part replaced).
- Engineer 'Service engineer 01' ... '36' (made-up labels; 80 % the customer's regular one). Running hours = days
  since commissioning x an assumed duty of 4 - 16 h a day per unit. next_due_date = the next maintenance due after
  the visit (NULL for spare parts). in_warranty by sim_warranty_terms.
- About 1.1 million rows, so they are streamed: built per unit, checked (rule 7) and inserted in chunks of 20,000
  into sim_service_visits_build, which replaces sim_service_visits only after every check holds and the other 5
  tables are written; on a problem the build table is dropped and nothing is written.

## 5. Rules (verify(); one problem stops the run, nothing is written)

- rule 0: every row synthetic, exactly the table's columns, a source, unique keys.
- rule 1: one Won line per real SO line and none else (1:1: customer, sales person, product, qty, price before
  discount); won value = real ordered value before discount; enquiry 3 - 30 days before the order, quote 1 - 7 days
  after the enquiry and not after the decision, decision = order date; category = the product's; cost basis and
  margin by the rule; lost reason only when Lost; Open only within 60 days of the newest order date and undecided;
  'No quote' has no quote; one RFQ's lines share customer, sales person, dates, status; a won RFQ = one order.
- rule 2: one payment per real invoice, amounts = the real amounts and the totals reconcile; due = invoice + the terms'
  days; paid amount, paid date and days late fit the status; only an advance is paid before its invoice.
- rule 3: one warranty term per product family; every ticket's pump has terms.
- rule 4: tickets on delivered serials only, with the delivery's product, customer, shipment and invoice; opened after
  delivery, closed after opened, a visit inside the ticket, closed only after a planned visit; in_warranty consistent
  with the terms; claim_no names a claim of this ticket.
- rule 5: claims from an in-warranty fault ticket of the same serial, on or after the ticket's day; suspected item in
  the pump's as-built or pump head (and in sim_items), the lot one of that item's lots in the pump; decision, reason,
  action and cost fit; return_id = a return of the same serial (and filled when there is one).
- rule 6: no date after the as-of date (payments, tickets, claims) or the newest order date (RFQs), none after today.

- rule 7 (18-Dec, visits): on a delivered unit with its product, customer, shipment and invoice; no visit on or before
  the delivery day; 'Done' never after the data end, 'Scheduled' always after it; result and running hours only when
  Done; exactly one installation visit per delivered unit, 1 - 10 days after delivery, and every delivered unit has
  a visit; spare parts have no maintenance or warranty inspection; in_warranty by the terms; next due after the
  visit; one complaint visit per ticket with a visit, on its visit day; ticket_no only on complaint visits; unique
  visit_no; synthetic = 'Y'.

## 6. Assumptions (unverified, project choices)

- The win rate (about 35 - 40 %), the share of 'No quote', the lost reasons and their weights.
- The assumed margin per category (18 - 34 %) and the quote price bands.
- The payer profiles and their lateness; payments are as of the newest invoice date, not today.
- Warranty 18 months (trochoid pumps) / 12 months from delivery; the ticket rate, categories, claim share, rejection
  share and claim costs.
- Invoice amounts are taken as INR (as in every other money column of ss_gold).

- After-sale visits (18-Dec, assumptions LCY-01 - LCY-05 in sim_assumptions): commissioning 1 - 10 days after
  delivery, maintenance every 6 months, a warranty inspection before the warranty end, the result shares and the duty
  hours a day are project choices, not company rules.

## 7. Live run (laptop, data to 31-Oct-2026, 17-Dec)

- Read 99,701 SO lines, 32,944 invoices, 19,461 allocated serials (19,424 delivered); whole run 56 - 58 s (read about
  6 - 10 s, build about 20 s, write about 25 s).
- sim_rfqs 262,565 lines on 138,434 RFQs: Won 99,701, Lost 140,970, Open 2,521, No quote 19,373; win rate 38.34 %;
  by category Coolant pumps 34.6 %, Coolant Units 36.0 %, Trochoid pumps 36.6 %, Not classified 37.9 %, Hydraulic
  motors 39.6 %, Procon Pumps 40.3 %, GCI 40.8 %, YTH-PARTS 40.9 %; by sales person 33.0 - 46.4 %. 5,884 won lines have
  a simulated order cost.
- sim_customer_payments 32,944: Paid on time 24,437, Paid late 6,638 (30.8 days late on average), Part paid 823,
  Outstanding 1,046; outstanding 674.5 million INR as of 31-Oct-2026.
- sim_warranty_terms 3; sim_service_tickets 1,145 on 1,049 of 19,424 delivered pumps (5.4 %), 39 open, 1,088 in
  warranty; sim_warranty_claims 369 of 694 in-warranty fault tickets (53 %): Accepted 245 (2.39 million INR),
  Rejected 102, Under review 22; 26 on a credit-note return; 30 without one traceable lot.

### The example: one FG00849 pump from RFQ to warranty claim (ids only)

RFQ-2425-002078 line 2 (enquiry 27-Apr-2024, quote QT-2425-002078 on 03-May-2024, Won 09-May-2024) -> real SO 1087
of 09-May-2024 (line 3398) -> production order PO-TP-0065 -> serial SN-TP-0065-007 -> shipment SHP-00246 (delivered
24-May-2024) -> real invoice SSMI/D/2425/897 (paid on time) -> ticket TKT-00013 (27-Jun-2024, Low flow, in warranty)
-> claim CLM-00003 (Rotor set wear, suspected MC-TPRT-RM0008, Accepted, replace part).

### 18-Dec run: every sold product (data to 31-Oct-2026)

Service tickets and claims now cover the delivered units of all seven families. Changes in `ml/lifecycle_demo.py`:
warranty months TP / GC / PP 18, CP / HM / CU 12, YP spare parts 6 (assumed); the suspected part of a claim is looked
for in the unit's own as-built first (a hydraulic motor's seal, a spare part), then in its subassembly (pump head,
pump end, pump module or rotating group); a unit without the part (a hydraulic motor has no electric motor, a spare
part no seal) gets no claim for that fault. The as-built and subassembly part rows are read only for the claimed
serials (not for all 300,000 delivered units).

All rules 0 - 6 hold. 262,565 RFQ lines (win rate 38.3 %), 32,944 payments, 7 warranty terms, 16,720 service tickets
on 15,369 of 297,371 delivered units, 3,915 warranty claims (2,611 accepted). About 80 s, about 1.2 GB of RAM at the
peak.

### 18-Dec run: after-sale visits (sim_service_visits)

1,122,223 visits on all 297,371 delivered units (rule 7 holds): Installation and commissioning Done 295,140 /
Scheduled 2,231; Preventive maintenance Done 457,365 / Scheduled 245,254; Warranty inspection Done 114,038; Complaint
visit Done 8,134 / Scheduled 61. Results of done visits: OK 84.2 %, Adjusted 12.6 %, Part replaced 3.2 %. The other 5
tables came out identical (same row counts and CHECKSUM TABLE values). Whole run about 6.5 min (visits built, checked
and staged about 3.7 min; dry run about 1.5 min), at most about 1 GB of RAM; sim_service_visits about 0.4 GB with its
indexes (ss_gold about 3.4 -> 3.8 GB).

## 8. How to run

    venv\Scripts\python.exe ml\lifecycle_demo.py --dry-run
    venv\Scripts\python.exe ml\lifecycle_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/lifecycle_demo.py      (office Docker)

Order: `ml/bom_demo.py` -> `ml/production_demo.py` -> `ml/supply_demo.py` -> `ml/order_to_sale_demo.py` ->
`ml/lifecycle_demo.py`. Run it again after every data load.

## 9. Open points

- Real enquiry, payment or service data would replace these tables one by one; the key columns are chosen so a real
  source can fill the same columns.
- The win rate is per line; a value-based win rate (quoted value won / quoted value) is not computed yet.
- Done 18-Dec: tickets and claims cover the delivered units of every family (before: only the 77 trochoid pumps).
- Done 18-Dec: every delivered unit has after-sale visits (sim_service_visits); real service visit records would
  replace them.
