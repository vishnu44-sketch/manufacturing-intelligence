# Supply paths of bought material - data model and assumptions

15-Dec-2026. Design note for the purchasing and subcontracting records behind the supplier lots of the production
demo. It lives in `docs_design/`, NOT in `docs/`, so it is not put into the AI's document store.

Code: `ml/supply_demo.py` (the generator and its checks), `portal/tests/test_supply_demo.py` (the tests).

## 1. What this is, and what it is not

- **Synthetic records only.** SS Manufacturing's data has no purchase orders, goods receipts, incoming inspections,
  supplier invoices, subcontracting or ownership records. The production demo (`ml/production_demo.py`) makes supplier
  lots in `sim_material_lots` (lot_kind `Supplier delivery`) when stock runs out. This generator makes the purchasing
  records BEHIND each of those lots. Nothing here is real data of any company, supplier or subcontractor.
- Every table is a `sim_` table in `ss_gold`, its table comment starts with "SYNTHETIC", every row has
  `synthetic = 'Y'` and a `source` column that says where it comes from. Every table has an event-time column.
- The generator READS `sim_items`, `sim_item_planning`, `sim_suppliers` (BOM demo) and `sim_material_lots`
  (production demo) and never changes them. It drops, creates and fills only its own 9 tables. Fixed seed: the same
  input gives exactly the same rows.
- Suppliers `SUP01` - `SUP06` are the fictional suppliers of the BOM demo. The two subcontractors `SUB01` and `SUB02`
  are fictional heat treaters made here.

## 2. The three supply paths

The path of an item is its supply policy. Raw stock is looked up by its material type in
`SUPPLY_POLICY_BY_MATERIAL` (the constant of `ml/bom_demo.py`; the generator keeps a local copy with the same values
for when that constant cannot be imported); every other bought item is `Buy`.

- `Casing FC200`, `Casing ADC12`, `Cast iron housing blank` (raw stock) -> `Buy + outside process`
- `Shaft FC200` (raw stock) -> `Buy, direct to subcontractor`
- everything else bought (other raw stock, purchased parts, consumables) -> `Buy`

### Path 1 - Buy

The supplier makes the item from its own material, delivers it to our stores and invoices it.

    Supplier SUPxx --(material PO line, ship to SS Manufacturing stores)--> goods receipt at our stores (GRN)
        -> incoming inspection (IQC) -> accepted qty = the lot in sim_material_lots
        -> rejected pieces (rare) -> returned to the supplier (RTV), not billed
        -> material invoice (SINV) for the accepted qty

### Path 2 - Buy + outside process ("Our material")

We buy the casting, receive and inspect it at our stores, then send OUR material to a heat treater for stress
relieving before machining. The lot is the stress-relieved quantity that comes back.

    Supplier SUP01 --(material PO line, ship to our stores)--> GRN at our stores -> IQC (rejections go back)
        -> outside-processing order OSP, delivery challan DC: our stores --> SUB01 (owner stays SS Manufacturing)
        -> stress relieving at SUB01 (0 - 1 % of the pieces may be lost; recorded)
        -> return challan RDC: SUB01 --> our stores -> return GRN + IQC = the lot in sim_material_lots
        -> material invoice from SUP01 (pieces accepted) + service invoice from SUB01 (good pieces returned)

### Path 3 - Buy, direct to subcontractor ("Direct delivery")

The bar supplier delivers straight to the heat treater, who anneals the bar and delivers it to us. The bar is ours
from the moment it reaches the heat treater (owner SS Manufacturing, location SUB02).

    Supplier SUP02 --(material PO line, ship to SUB02)--> GRN "at subcontractor" (location SUB02, receiving check by SUB02)
        -> outside-processing order OSP (path Direct delivery), DC books the material to SUB02
        -> annealing at SUB02 (0 - 1 % loss, recorded)
        -> return challan RDC: SUB02 --> our stores -> return GRN + IQC = the lot in sim_material_lots
        -> material invoice from SUP02 + service invoice from SUB02

### Vendor-held stock at the stock date

The stock date is the last data date (`MAX(report_date)` of `fact_stock_ledger` up to today: 31-Oct-2026). For each
outside-processing path the two items with the newest lots get one OPEN outside-processing order, dispatched 3 - 20
days before the stock date and not yet returned (`status = 'At vendor'`, `held_qty = sent_qty`). Their material comes
from NEW material receipts that are NOT lots in `sim_material_lots` (`lot_no` is NULL on their PO line, receipt,
order, moves and invoice): a lot is made only when processed material comes back. The material of an open order is
received and invoiced; its service PO line is `Open` and has no service invoice yet.

## 3. Tables

All in `ss_gold`; every table has `source` and `synthetic`. Every column has a MySQL COMMENT (the texts are in
`ml/supply_demo.py`).

| Table | Key | One row is | Event time |
|---|---|---|---|
| `sim_subcontractors` | vendor_id | a fictional heat treater: name, service, path it serves, service share, turnaround | valid_from |
| `sim_supplier_parts` | supplier_id, item_code | an approved supplier part for every bought item with lots | approved_at |
| `sim_purchase_orders` | po_no | an order to a supplier (Material) or subcontractor (Outside processing service) | order_date |
| `sim_purchase_order_lines` | po_no, line_no | a material line per supplier delivery; a service line per outside-processing order | order_date |
| `sim_goods_receipts` | grn_no | a delivery to our stores, a delivery at a subcontractor, or a return from processing | received_at |
| `sim_incoming_inspections` | inspection_no | the inspection of one receipt (sample, result, rejection, return to supplier) | inspected_at |
| `sim_outside_process_orders` | osp_no | our material processed at a subcontractor (sent, returned, loss, held) | dispatched_at |
| `sim_vendor_stock_moves` | move_no | one movement with from / to location and owner before / after | moved_at |
| `sim_supplier_invoices` | invoice_no | a material or service invoice with its three-way match | invoice_date |

Main columns (full list and meanings in the column comments):

- `sim_purchase_order_lines`: po_kind, vendor_id, item_code, supply_policy, ordered_qty, uom, unit_price_inr,
  line_amount_inr, order_date, due_date, ship_to, lot_no, osp_no, received_qty, invoiced_qty, line_status
  (`Closed`, `Closed short`, `Open`).
- `sim_goods_receipts`: grn_kind (`Supplier delivery`, `Supplier delivery at subcontractor`,
  `Return from outside processing`), po_no + po_line_no, vendor_id, item_code, lot_no, creates_lot (`Y` = this
  receipt is the lot), osp_no, delivered_qty, accepted_qty, rejected_qty, received_at, received_at_location,
  owner_after, supplier_batch, certificate_doc, vendor_delivery_note.
- `sim_incoming_inspections`: grn_no, sample_size, checks, result (`Accepted`, `Accepted, part rejected`),
  rejected_qty, reason, disposition (`Returned to supplier`), return_doc (`RTV-...`), returned_to_supplier_at,
  inspector_role.
- `sim_outside_process_orders`: osp_path (`Our material`, `Direct delivery`), vendor_id, item_code, operation
  (`Stress relieving`, `Annealing`), lot_no, material_po_no + material_po_line_no, material_grn_no, service_po_no +
  service_po_line_no, sent_qty, returned_qty, loss_qty, held_qty, loss_reason, dispatch_doc, return_doc,
  return_grn_no, dispatched_at, expected_return_at, returned_at, status (`Returned`, `At vendor`), owner,
  current_location, material_unit_price_inr, service_rate_inr, cost_per_good_unit_inr.
- `sim_vendor_stock_moves`: move_type (`Supplier delivery to us`, `Supplier delivery to subcontractor`,
  `Dispatch to vendor`, `Return from vendor`, `Loss at vendor`, `Rejected - returned to supplier`), item_code, qty,
  lot_no, supplier_batch, from_location, to_location, owner_before, owner, moved_at, document_no, grn_no, osp_no.
  Locations: supplier id, subcontractor id, `SS Manufacturing stores`, `Scrapped at vendor`.
- `sim_supplier_invoices`: vendor_invoice_ref, invoice_kind (`Material`, `Service`), vendor_id, po_no + po_line_no,
  item_code, lot_no, osp_no, invoice_date, po_qty, received_qty, accepted_qty, billed_qty, unit_price_inr,
  amount_inr, match_status (`Matched`, `Matched, difference explained`), match_note.

### Links

    sim_material_lots.lot_no  <- sim_purchase_order_lines.lot_no (po_kind Material, exactly one per supplier lot)
                              <- sim_goods_receipts.lot_no (creates_lot = 'Y': exactly one per supplier lot)
                              <- sim_outside_process_orders.lot_no (one per outside-processed lot)
                              <- sim_vendor_stock_moves.lot_no, sim_supplier_invoices.lot_no
    sim_goods_receipts.grn_no <- sim_incoming_inspections.grn_no (one per receipt), sim_vendor_stock_moves.grn_no
    sim_outside_process_orders -> material PO line, material GRN, service PO line, return GRN
    sim_purchase_order_lines   -> sim_purchase_orders (po_no); vendor_id -> sim_suppliers / sim_subcontractors

### Key formats

`PO-SUP-00001` (one series, in order-date order), `GRN-00001` and `IQC-00001` (same number), `OSP-00001` with
`DC-00001`, `RDC-00001` (returns, in return order), `RTV-00001` (rejected pieces returned), `MV-000001` (moves),
`SINV-00001` (our invoice entry) with the vendor's own `SUP01/INV/00001`, supplier part `SUP01-PN-0001`.

## 4. How the records are made

- **Time line, backwards from the lot.** Buy: the receipt is the lot (same time). Our material: return = the lot's
  received_at; dispatch to SUB01 4 - 8 days before; receipt of the casting at our stores 1 - 3 days before the
  dispatch (after its inspection). Direct delivery: return = the lot's received_at; delivery at SUB02 5 - 9 days
  before (= the dispatch time of the order).
- **Order date** = material receipt date - lead time (`sim_item_planning.lead_time_days`) - a delivery shift of -2
  to +3 days (receipt 2 days early to 3 days late); due date = order date + lead time. A PO groups the material lines
  of one supplier, order date and ship-to. A service PO (one line) is placed when the casting is received (Our
  material) or together with the material PO (Direct delivery).
- **Quantities.** Lot qty L. Buy: delivered = L + rejected, accepted = L. Our material: sent = L + loss, delivered =
  sent + rejected, accepted = sent. Direct delivery: delivered = accepted = sent = L + loss. PO ordered qty =
  delivered qty. Loss = 0 - 1 % of L (whole pieces, rounded down). Rejection: about 3 % of the deliveries to our
  stores, 0.5 - 2 % of the pieces (1 - 10).
- **Prices.** Buy: PO price = invoice price = the lot's unit_price_inr. Outside processed: service rate s = lot price
  x 8 % (stress relieving) or 6 % (annealing) per good piece returned; material price m = (lot price x L - s x L) /
  sent. So material invoice (m x sent) + service invoice (s x L) = lot price x L within rounding, and the production
  cost that uses the lot price stays the same. Amounts are before tax.
- **Invoices** 0 - 6 days after the receipt (material) or the return (service), never after the stock date. Billed
  qty = accepted (material) or returned good pieces (service). Rejected and lost pieces are not billed; the
  difference is written in match_note.
- **Ownership.** Material is SS Manufacturing's from its receipt (at our stores or at the subcontractor) and stays
  ours while a subcontractor holds it. A delivery move goes from the supplier (owner_before = supplier) to
  `SS Manufacturing`; rejected pieces go back to the supplier's ownership.

## 5. Dry-run numbers (15-Dec-2026, 718 supplier lots, stock date 31-Oct-2026)

- Buy: 643 lots, 643 material PO lines on 584 POs, 643 receipts, 16 with a rejection (2.5 %, 77 pieces returned).
- Buy + outside process: 37 lots + 2 open orders; 39 material lines, 39 service POs; 39 receipts + 37 returns;
  1 rejection; loss 110 of 23,660 pieces sent; held at SUB01 1,250 pieces.
- Buy, direct to subcontractor: 38 lots + 2 open orders; 40 material lines, 40 service POs; 40 receipts at SUB02 +
  38 returns; loss 91 of 22,841; held at SUB02 800 pieces.
- 797 invoices (80 with an explained difference), 916 moves, 137 approved supplier parts. Run time under 1 second.

*18-Dec (every sold product of the seven families, 8,500 supplier lots of 719 bought items):* Buy 5,983 lots (3,160
material POs, 191 rejections, 3.19 %); Buy + outside process 2,056 lots + 2 open orders (2,058 service POs, loss 811
of 300,461 pieces sent); Buy, direct to subcontractor 461 lots + 2 open orders (loss 1,205 of 284,405). 6,398 POs,
11,025 PO lines, 11,021 receipts, inspections and invoices (810 with an explained difference), 2,521 outside-process
orders, 13,889 moves, 719 approved supplier parts. All rules 0 - 9 hold. About 75 s in all (the build itself 2 s;
the rest is reading the lots and writing). The generator needed no change: it works per supplier lot.

## 6. Rules (verify(); one problem stops the run, nothing is written)

0. Every row is marked synthetic, has exactly the table's columns, a source and a unique key.
1. Every supplier lot has exactly one supply path and exactly one material PO line (same item and supplier); an
   outside-processed lot has exactly one outside-processing order at the path's subcontractor, a Buy lot none. If
   `sim_items.supply_policy` exists, it agrees with the rule.
2. Per receipt delivered = accepted + rejected; the receipt that makes the lot has accepted = the lot's received_qty,
   at the lot's received_at, at our stores; material PO qty = delivered; one inspection per receipt with the same
   rejected qty.
3. Per outside-processing order sent = returned + loss + held; sent = accepted at the material receipt; returned =
   the lot's received_qty; open (`At vendor`) exactly when held > 0 and there is no lot yet; service line qty = sent.
4. Vendor-held stock per (vendor, item) from the moves (into a vendor - out of it) = the sum of held_qty; per order
   the moves into the vendor = sent and out of it = returned + loss.
5. Times: order date <= receipt <= inspection; nothing dispatched before it was received (and inspected, for our
   material); nothing returned before it was dispatched; return receipt = returned_at = the lot's received_at;
   invoices after the receipt and not after the stock date; nothing after the stock date.
6. Invoices: one per material PO line (billed = accepted at the PO price), one per returned order (billed =
   returned); amount = qty x price; a Buy lot's invoice = lot qty x lot price; an outside-processed lot's material +
   service invoices = lot price x qty within rounding; every difference between PO, receipt and invoice is explained.
7. Every external quantity has a known owner, location, quantity and status (moves and outside-processing orders).
8. Every rejected quantity went back to the supplier (an RTV move to the supplier, owner the supplier, and the
   inspection says `Returned to supplier` with its RTV document).
9. Every key resolves (items, suppliers, subcontractors, PO lines, receipts, orders, lots) and every material PO line
   has a supplier part approved before the order.

## 7. Assumptions (all `Unverified`; `ASSUMPTIONS` in the code)

- SUP-01 Data: there are no real purchasing, receipt, inspection, invoice, subcontracting or ownership records;
  every row is generated.
- SUP-02 Supply policy: casings / housing blanks are bought and stress relieved with our material; shaft bar goes
  from the supplier straight to a heat treater; everything else bought is a finished item from the supplier.
- SUP-03 Subcontractors: two fictional heat treaters (SUB01 stress relieving 4 - 8 days, SUB02 annealing 5 - 9 days).
- SUP-04 Ordering: one PO line per lot; the supplier delivers the ordered qty; POs grouped by supplier, date and
  ship-to; order date from the lead time, receipt 2 days early to 3 days late.
- SUP-05 Incoming inspection: about 3 % of deliveries to our stores have a small rejection that goes back to the
  supplier and is not supplied again or billed; deliveries at a subcontractor are counted there, not rejected;
  simple sample-size table.
- SUP-06 Outside processing: 0 - 1 % lost at the vendor; the loss is ours; lost pieces are not billed.
- SUP-07 Prices: Buy at the lot price; outside processed: service 8 % / 6 % of the lot price, material price set
  so both invoices together = lot price x pieces returned; before tax.
- SUP-08 Ownership: ours from receipt (at our stores or at the subcontractor), also while a subcontractor holds it.
- SUP-09 Vendor-held stock: two open orders per path at the stock date; their material is not a lot yet.
- SUP-10 Approved parts: one approved supplier part per bought item, approved 30 days before its first order.
- SUP-11 Invoices: one per PO line, 0 - 6 days after the receipt or return, never after the stock date, at the PO
  price.

## 8. How to run

Needs the BOM demo and the production demo in `ss_gold` first.

    venv\Scripts\python.exe ml\supply_demo.py --dry-run     build and check, write nothing (prints the numbers and
                                                            one example transaction per path)
    venv\Scripts\python.exe ml\supply_demo.py               build, check and write the 9 tables
    docker compose --profile load run --rm --entrypoint python loader ml/supply_demo.py      (office Docker)
    python -m pytest -q portal/tests/test_supply_demo.py    tests on small fake inputs, no MySQL

Run it again after `ml/production_demo.py`: the lots it reads change when the production demo is run again.

## 9. Useful questions for the API

- Vendor-held stock: `sim_outside_process_orders WHERE status = 'At vendor'` (vendor_id, item_code, held_qty,
  dispatched_at, expected_return_at), or `ml.supply_demo.vendor_held_stock(moves)` from `sim_vendor_stock_moves`.
- The story of a lot: its material PO line (`sim_purchase_order_lines.lot_no`, po_kind `Material`), its receipts
  (`sim_goods_receipts.lot_no`, creates_lot `Y` is the lot), inspections by grn_no, the outside-processing order
  (`sim_outside_process_orders.lot_no`), moves and invoices by lot_no. `ml.supply_demo.examples(tables)` returns one
  such chain per path.
- Rejections: `sim_incoming_inspections WHERE rejected_qty > 0` (reason, return_doc).
- Three-way match differences: `sim_supplier_invoices WHERE match_note IS NOT NULL`.
