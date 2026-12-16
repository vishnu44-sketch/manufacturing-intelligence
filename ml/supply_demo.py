"""supply_demo.py - the SYNTHETIC supply paths of bought material (15-Dec): purchase orders, goods receipts,
incoming inspection, outside processing at subcontractors, vendor-held stock and supplier invoices.

SS Manufacturing's data has no purchase orders, receipts, invoices, subcontracting or ownership records. The
production demo (ml/production_demo.py) makes supplier lots in sim_material_lots (lot_kind 'Supplier delivery')
when stock runs out. This command reads those lots and makes the purchasing records BEHIND each lot, as sim_* tables
in ss_gold (the prefix says: simulated). Every row has synthetic = 'Y'. The design:
docs_design/supply_paths_data_model.md.

    venv\\Scripts\\python.exe ml\\supply_demo.py --dry-run     build and check, write nothing
    venv\\Scripts\\python.exe ml\\supply_demo.py               written into ss_gold
    docker compose --profile load run --rm --entrypoint python loader ml/supply_demo.py      (office Docker)

It needs the BOM demo (ml/bom_demo.py: sim_items, sim_item_planning, sim_suppliers) and the production demo
(ml/production_demo.py: sim_material_lots); it reads them and never changes them. It writes ONLY its own 9 tables
(TABLES) - dropped, created and filled again on every run - and nothing into ml_run_log. Fixed seed: the same input
gives exactly the same rows.

The three supply paths (SUPPLY_POLICY_BY_MATERIAL; the same rule as ml/bom_demo.py, used from there when it exists)
- 'Buy': the supplier delivers a finished item (its own material) to SS Manufacturing stores and invoices it.
  PO line -> goods receipt at stores (= the lot) -> incoming inspection -> material invoice.
- 'Buy + outside process' (raw stock Casing FC200 / Casing ADC12 / Cast iron housing blank): we buy the casting, it
  is received and inspected at our stores, then OUR material is sent to a heat treater (SUB01) for stress relieving.
  The lot in sim_material_lots is the stress-relieved quantity that comes back.
- 'Buy, direct to subcontractor' (raw stock Shaft FC200): the bar supplier delivers straight to the heat treater
  (SUB02, material PO ship_to = SUB02); the bar is ours from that moment (owner SS Manufacturing, location SUB02);
  the vendor anneals it and delivers it to our stores; that return is the lot.
- At the stock date a few outside-processing orders are still OPEN (material at the vendor). Their material comes
  from receipts that are NOT lots in sim_material_lots yet - they become lots only when they come back.
- verify() checks the rules of the design (section 6) before anything is written; one problem stops the run.
"""
import argparse
import random
import sys
import time as clock
from datetime import datetime, time, timedelta
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/supply_demo.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

SEED = 20261215
BUY = "Buy"
BUY_OSP = "Buy + outside process"
BUY_DIRECT = "Buy, direct to subcontractor"
PATHS = (BUY, BUY_OSP, BUY_DIRECT)
OWNER = "SS Manufacturing"
STORES = "SS Manufacturing stores"
LOSS_LOCATION = "Scrapped at vendor"
LOT_KIND = "Supplier delivery"

# material type of RAW STOCK -> supply policy; every other bought item is 'Buy'. The same values as
# ml/bom_demo.SUPPLY_POLICY_BY_MATERIAL - that constant is used when it can be imported (_policy_table)
LOCAL_SUPPLY_POLICY_BY_MATERIAL = {
    "Casing FC200": BUY_OSP, "Casing ADC12": BUY_OSP, "Cast iron housing blank": BUY_OSP,
    "Shaft FC200": BUY_DIRECT}


def _policy_table():
    """(material -> policy, where it comes from): ml/bom_demo.py's constant when it exists and only uses the three
    known policies, else the local copy."""
    try:
        from ml.bom_demo import SUPPLY_POLICY_BY_MATERIAL as shared
    except Exception:            # not there yet (or bom_demo cannot be imported): the local copy
        shared = None
    if isinstance(shared, dict) and shared and set(shared.values()) <= set(PATHS):
        return dict(shared), "ml/bom_demo.py SUPPLY_POLICY_BY_MATERIAL"
    return dict(LOCAL_SUPPLY_POLICY_BY_MATERIAL), "ml/supply_demo.py LOCAL_SUPPLY_POLICY_BY_MATERIAL"


SUPPLY_POLICY_BY_MATERIAL, POLICY_SOURCE = _policy_table()

# fictional subcontractors: id -> (name, service, policy it serves, path name, service share of the lot price,
#                                  turnaround days (min, max), loss reasons)
SUBCONTRACTORS = {
    "SUB01": ("Synthetic Heat Treater 01 - stress relief", "Stress relieving", BUY_OSP, "Our material", 0.08, (4, 8),
              ("Crack found after stress relieving", "Distortion beyond the machining allowance")),
    "SUB02": ("Synthetic Heat Treater 02 - annealing", "Annealing", BUY_DIRECT, "Direct delivery", 0.06, (5, 9),
              ("Bar bent during annealing", "Surface scale deeper than the turning allowance")),
}
VENDOR_OF_POLICY = {spec[2]: vendor for vendor, spec in SUBCONTRACTORS.items()}

REJECT_SHARE = 0.03            # share of deliveries to our stores with a rejection at incoming inspection
REJECT_PCT = (0.005, 0.02)     # rejected share of the delivered quantity (at least 1 piece)
REJECT_MAX = 10                # never more than 10 pieces rejected from one delivery
LOSS_MAX_PCT = 0.01            # loss at the heat treater: 0 - 1 % of the pieces sent
OPEN_OSP_PER_PATH = 2          # open outside-processing orders at the stock date, per outside-processing path
OPEN_WINDOW_DAYS = (3, 20)     # they were dispatched 3 - 20 days before the stock date
DISPATCH_GAP_DAYS = (1, 3)     # casting received and inspected 1 - 3 days before it goes to the heat treater
DELIVERY_SHIFT_DAYS = (-2, 3)  # actual receipt = due date - 2 ... + 3 days
INVOICE_DAYS = (0, 6)          # a supplier invoices 0 - 6 days after the receipt (never after the stock date)
APPROVAL_DAYS_BEFORE = 30      # a supplier part is approved 30 days before its first order
SAMPLE_PLAN = ((50, 8), (150, 13), (500, 20), (1200, 32), (None, 50))    # delivered up to N -> sample size
REJECT_REASONS = {
    "Raw stock": ("Casting porosity", "Blow holes on the machined face", "Bar diameter out of tolerance",
                  "Material certificate does not match the heat number"),
    "Purchased part": ("Damaged in transit", "Wrong part mixed in the delivery", "Surface damage",
                       "Dimension out of tolerance"),
    "Consumable": ("Damaged packing", "Leaking container"),
}
CHECKS = {
    "Raw stock": "Count, visual check, dimensions on the sample, material certificate against the heat number",
    "Purchased part": "Count, visual check, dimensions or function on the sample, part number and label",
    "Consumable": "Count, packing and label, shelf-life date",
    "return": "Count, hardness on the sample, visual check for cracks and distortion, heat-treat certificate",
    "at vendor": "Count and the supplier's material certificate, checked by the subcontractor for SS Manufacturing",
}
EPS = 1e-6
TOL = 0.011                    # money rounding tolerance, INR

ASSUMPTIONS = [
    {"id": "SUP-01", "area": "Data", "statement": "SS Manufacturing's data has no purchase orders, goods receipts, "
     "inspections, invoices, subcontracting or ownership records; every one of these rows is generated.",
     "source": "ss_gold has no such tables (checked 15-Dec-2026)", "approval_status": "Unverified"},
    {"id": "SUP-02", "area": "Supply policy", "statement": "Raw stock Casing FC200, Casing ADC12 and Cast iron "
     "housing blank is bought and then stress relieved at a heat treater with our material; raw stock Shaft FC200 "
     "is delivered by the bar supplier straight to a heat treater for annealing; everything else bought is a "
     "finished item from the supplier.", "source": POLICY_SOURCE, "approval_status": "Unverified"},
    {"id": "SUP-03", "area": "Subcontractors", "statement": "Two fictional heat treaters: SUB01 stress relieving "
     "(turnaround 4 - 8 days), SUB02 annealing (5 - 9 days).", "source": "project assumption",
     "approval_status": "Unverified"},
    {"id": "SUP-04", "area": "Ordering", "statement": "Each lot is one PO line; the supplier delivers exactly the "
     "ordered quantity; a PO groups the lines of one supplier, order date and ship-to; order date = receipt date "
     "- the item's lead time (sim_item_planning), the receipt being 2 days early to 3 days late.",
     "source": "project assumption; lead time from sim_item_planning", "approval_status": "Unverified"},
    {"id": "SUP-05", "area": "Incoming inspection", "statement": "About 3 % of deliveries to our stores have a "
     "rejection of 0.5 - 2 % of the pieces (1 - 10 pieces); rejected pieces go back to the supplier, are not "
     "replaced on the same PO line and are not billed. Deliveries straight to a subcontractor are counted there, "
     "not rejected. Sample sizes follow a simple lot-size table (8 up to 50 pieces ... 50 above 1,200).",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "SUP-06", "area": "Outside processing", "statement": "0 - 1 % of the pieces sent are lost at the heat "
     "treater (cracked, distorted, bent); the loss is ours and the vendor does not bill the lost pieces.",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "SUP-07", "area": "Prices", "statement": "A 'Buy' lot is billed at its lot price. For an outside-processed "
     "lot the service rate is 8 % (stress relieving) or 6 % (annealing) of the lot price per good piece, and the "
     "material price is set so that material invoice + service invoice = lot price x pieces returned (within "
     "rounding): the lot price stays the full cost per good piece. Amounts are before tax.",
     "source": "project assumption; lot price from sim_material_lots", "approval_status": "Unverified"},
    {"id": "SUP-08", "area": "Ownership", "statement": "Material belongs to SS Manufacturing from the moment it is "
     "received (at our stores or at the subcontractor) and stays ours while the subcontractor holds it; rejected "
     "pieces go back to the supplier's ownership.", "source": "project assumption", "approval_status": "Unverified"},
    {"id": "SUP-09", "area": "Vendor-held stock", "statement": "Two outside-processing orders per path are open at "
     "the stock date (dispatched 3 - 20 days before it); their material is new receipts that are not yet lots in "
     "sim_material_lots.", "source": "project assumption", "approval_status": "Unverified"},
    {"id": "SUP-10", "area": "Approved parts", "statement": "Every bought item with a lot has one approved supplier "
     "part (its sim_item_planning supplier), approved 30 days before its first order.",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "SUP-11", "area": "Invoices", "statement": "A supplier invoices each PO line once, 0 - 6 days after the "
     "receipt (or the return from the heat treater), never after the stock date; the invoice price is the PO price.",
     "source": "project assumption", "approval_status": "Unverified"},
]

# ---------- the tables ----------

SYNTHETIC = ("synthetic", "CHAR(1) NOT NULL", "'Y' = this row was generated for the demonstration (simulated "
             "purchasing record, not real data of any company), always.")
SOURCE = ("source", "VARCHAR(160) NOT NULL", "Where the row comes from: the sim_material_lots lot it is built "
          "behind, or the generator rule of ml/supply_demo.py that made it.")
MADE_BY = ("SYNTHETIC demonstration data made by ml/supply_demo.py (simulated purchasing and subcontracting records, "
           "not real data of any company).")
QTY = "DECIMAL(15,4)"
MONEY = "DECIMAL(15,2)"

SUBCONTRACTORS_TABLE = MlTable("sim_subcontractors", (
    "SYNTHETIC subcontractors (fictional heat treaters) that process SS Manufacturing's material: one row per "
    "vendor. " + MADE_BY), [
    ("vendor_id", "VARCHAR(8) NOT NULL", "Subcontractor id, 'SUB01', 'SUB02' (also a location: material held there)."),
    ("vendor_name", "VARCHAR(80) NOT NULL", "Fictional name, e.g. 'Synthetic Heat Treater 01 - stress relief'."),
    ("service", "VARCHAR(40) NOT NULL", "The service it does: 'Stress relieving' or 'Annealing'."),
    ("supply_policy", "VARCHAR(40) NOT NULL", "The supply path it serves: 'Buy + outside process' or 'Buy, direct to subcontractor'."),
    ("osp_path", "VARCHAR(20) NOT NULL", "Outside-processing path: 'Our material' (we send it) or 'Direct delivery' (the supplier delivers to it)."),
    ("service_share_pct", "DECIMAL(5,2) NOT NULL", "Service rate per good piece as % of the lot price (assumption)."),
    ("turnaround_days_min", "SMALLINT NOT NULL", "Shortest turnaround, calendar days from dispatch to return."),
    ("turnaround_days_max", "SMALLINT NOT NULL", "Longest turnaround; expected return = dispatch + this."),
    ("valid_from", "DATE NOT NULL", "First day the vendor is approved (event time of the row)."),
    SOURCE, SYNTHETIC,
], primary_key=["vendor_id"])

SUPPLIER_PARTS_TABLE = MlTable("sim_supplier_parts", (
    "SYNTHETIC approved supplier parts: one row per supplier and bought item that has supplier deliveries. "
    + MADE_BY), [
    ("supplier_id", "VARCHAR(8) NOT NULL", "-> sim_suppliers.supplier_id (fictional)."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: our item."),
    ("supplier_part_no", "VARCHAR(20) NOT NULL", "The supplier's part number, '<supplier_id>-PN-<NNNN>', e.g. 'SUP01-PN-0003'."),
    ("item_description", "VARCHAR(255) NOT NULL", "Our item description (sim_items.description)."),
    ("supply_policy", "VARCHAR(40) NOT NULL", "'Buy', 'Buy + outside process' or 'Buy, direct to subcontractor'."),
    ("approval_status", "VARCHAR(12) NOT NULL", "'Approved'."),
    ("approved_at", "DATE NOT NULL", "Day the part was approved, 30 days before its first order (event time of the row)."),
    ("lead_time_days", "SMALLINT NOT NULL", "Supplier lead time, days (sim_item_planning.lead_time_days)."),
    ("min_order_qty", QTY, "Minimum order quantity (sim_item_planning)."),
    ("order_multiple", QTY, "Order multiple (sim_item_planning)."),
    SOURCE, SYNTHETIC,
], primary_key=["supplier_id", "item_code"], indexes=["item_code"])

PO_TABLE = MlTable("sim_purchase_orders", (
    "SYNTHETIC purchase orders (header): one row per order to a supplier (material) or a subcontractor (outside "
    "processing service). Lines in sim_purchase_order_lines. " + MADE_BY), [
    ("po_no", "VARCHAR(16) NOT NULL", "Purchase order number 'PO-SUP-00001' (one series for material and service orders, in order-date order)."),
    ("po_kind", "VARCHAR(30) NOT NULL", "'Material' or 'Outside processing service'."),
    ("vendor_id", "VARCHAR(8) NOT NULL", "-> sim_suppliers.supplier_id (Material) or sim_subcontractors.vendor_id (service)."),
    ("vendor_kind", "VARCHAR(14) NOT NULL", "'Supplier' or 'Subcontractor'."),
    ("order_date", "DATE NOT NULL", "Day the order was placed (event time of the row)."),
    ("ship_to", "VARCHAR(30) NOT NULL", "Where the goods go: 'SS Manufacturing stores', or the subcontractor id (e.g. 'SUB02') for a direct delivery."),
    ("line_count", "SMALLINT NOT NULL", "Number of lines."),
    ("total_amount_inr", MONEY, "Sum of the lines' ordered amounts, INR before tax."),
    ("status", "VARCHAR(8) NOT NULL", "'Closed' (every line closed) or 'Open' (a service line still at the vendor)."),
    SOURCE, SYNTHETIC,
], primary_key=["po_no"], indexes=["vendor_id"])

PO_LINES_TABLE = MlTable("sim_purchase_order_lines", (
    "SYNTHETIC purchase order lines: one material line per supplier delivery (every supplier lot of "
    "sim_material_lots has exactly one) and one service line per outside-processing order. " + MADE_BY), [
    ("po_no", "VARCHAR(16) NOT NULL", "-> sim_purchase_orders.po_no."),
    ("line_no", "SMALLINT NOT NULL", "Line number 1, 2, ... within the order."),
    ("po_kind", "VARCHAR(30) NOT NULL", "'Material' or 'Outside processing service'."),
    ("vendor_id", "VARCHAR(8) NOT NULL", "The order's supplier or subcontractor."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the item bought, or the item processed (service)."),
    ("supply_policy", "VARCHAR(40) NOT NULL", "Supply path of the item: 'Buy', 'Buy + outside process', 'Buy, direct to subcontractor'."),
    ("ordered_qty", QTY, "Quantity ordered (material: = the delivered quantity; service: = the pieces sent)."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit (sim_items.uom)."),
    ("unit_price_inr", MONEY, "Price per unit (material) or service rate per piece (service), INR before tax."),
    ("line_amount_inr", MONEY, "ordered_qty x unit_price_inr."),
    ("order_date", "DATE NOT NULL", "Order date (= the header's; event time of the row)."),
    ("due_date", "DATE NOT NULL", "Due date: order date + lead time (material), dispatch + longest turnaround (service)."),
    ("ship_to", "VARCHAR(30) NOT NULL", "'SS Manufacturing stores' or the subcontractor id (direct delivery)."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no: the lot this line ends in; NULL while the material is still at the vendor."),
    ("osp_no", "VARCHAR(12)", "-> sim_outside_process_orders.osp_no of the material's outside processing; NULL for a 'Buy' line."),
    ("received_qty", QTY, "Material: quantity accepted at the receipt; service: good pieces returned (0 while open)."),
    ("invoiced_qty", QTY, "Quantity billed on sim_supplier_invoices (0 while not billed)."),
    ("line_status", "VARCHAR(14) NOT NULL", "'Closed', 'Closed short' (rejected or lost pieces not supplied again) or 'Open'."),
    SOURCE, SYNTHETIC,
], primary_key=["po_no", "line_no"], indexes=["item_code", "lot_no", "osp_no"])

GRN_TABLE = MlTable("sim_goods_receipts", (
    "SYNTHETIC goods receipts: one row per delivery - a supplier delivery to our stores, a supplier delivery "
    "received at a subcontractor, or the return of processed material from a subcontractor. The receipt with "
    "creates_lot = 'Y' is the one that made the lot in sim_material_lots (accepted_qty = the lot's received_qty). "
    + MADE_BY), [
    ("grn_no", "VARCHAR(12) NOT NULL", "Goods receipt number 'GRN-00001' (in receipt-time order)."),
    ("grn_kind", "VARCHAR(40) NOT NULL", "'Supplier delivery', 'Supplier delivery at subcontractor' or 'Return from outside processing'."),
    ("po_no", "VARCHAR(16) NOT NULL", "-> sim_purchase_order_lines (po_no, line_no) received against."),
    ("po_line_no", "SMALLINT NOT NULL", "Line number of that PO line."),
    ("vendor_id", "VARCHAR(8) NOT NULL", "Who delivered: the supplier, or the subcontractor (a return)."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no this material ends in; NULL while it is still at the vendor."),
    ("creates_lot", "CHAR(1) NOT NULL", "'Y' = this receipt is the lot of sim_material_lots (its accepted_qty = the lot's received_qty, same time)."),
    ("osp_no", "VARCHAR(12)", "-> sim_outside_process_orders.osp_no when the material is outside processed; NULL otherwise."),
    ("delivered_qty", QTY, "Quantity delivered (counted)."),
    ("accepted_qty", QTY, "Quantity accepted after incoming inspection."),
    ("rejected_qty", QTY, "Quantity rejected (delivered = accepted + rejected); returned to the supplier."),
    ("received_at", "DATETIME NOT NULL", "When it was received (event time of the row)."),
    ("received_at_location", "VARCHAR(30) NOT NULL", "Where: 'SS Manufacturing stores' or the subcontractor id."),
    ("owner_after", "VARCHAR(30) NOT NULL", "Owner of the accepted quantity after the receipt: 'SS Manufacturing'."),
    ("supplier_batch", "VARCHAR(20)", "Supplier's batch / heat number (the lot's supplier_batch)."),
    ("certificate_doc", "VARCHAR(60)", "Material certificate document (the lot's certificate_doc); NULL if none."),
    ("vendor_delivery_note", "VARCHAR(30) NOT NULL", "The vendor's delivery note number (synthetic)."),
    SOURCE, SYNTHETIC,
], primary_key=["grn_no"], indexes=["po_no", "lot_no", "osp_no", "item_code"])

INSPECTIONS_TABLE = MlTable("sim_incoming_inspections", (
    "SYNTHETIC incoming inspections: one row per goods receipt (sample checked, result, rejected quantity and what "
    "happened to it). " + MADE_BY), [
    ("inspection_no", "VARCHAR(12) NOT NULL", "Inspection number 'IQC-00001' (= the receipt's number)."),
    ("grn_no", "VARCHAR(12) NOT NULL", "-> sim_goods_receipts.grn_no."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no (NULL while at the vendor)."),
    ("inspected_at", "DATETIME NOT NULL", "When the inspection ended (event time of the row)."),
    ("inspection_location", "VARCHAR(30) NOT NULL", "'SS Manufacturing stores' or the subcontractor id (receiving check there)."),
    ("sample_size", "INT NOT NULL", "Pieces checked (lot-size table; never more than delivered)."),
    ("checks", "VARCHAR(160) NOT NULL", "What was checked."),
    ("result", "VARCHAR(30) NOT NULL", "'Accepted' or 'Accepted, part rejected'."),
    ("rejected_qty", QTY, "Pieces rejected (= the receipt's rejected_qty)."),
    ("reason", "VARCHAR(80)", "Why they were rejected; NULL when none."),
    ("disposition", "VARCHAR(30)", "'Returned to supplier' for a rejection; NULL when none."),
    ("return_doc", "VARCHAR(12)", "Return-to-supplier document 'RTV-00001'; NULL when none."),
    ("returned_to_supplier_at", "DATETIME", "When the rejected pieces left for the supplier; NULL when none."),
    ("inspector_role", "VARCHAR(80) NOT NULL", "'Incoming quality inspector' or 'Subcontractor receiving check (for SS Manufacturing)'."),
    SOURCE, SYNTHETIC,
], primary_key=["inspection_no"], indexes=["grn_no", "lot_no"])

OSP_TABLE = MlTable("sim_outside_process_orders", (
    "SYNTHETIC outside-processing orders: SS Manufacturing's material processed at a subcontractor (stress relieving "
    "of castings, annealing of shaft bar). Per order sent = returned + loss + held. Open orders (held_qty > 0) are "
    "the vendor-held stock at the stock date; their material is not a lot in sim_material_lots yet. " + MADE_BY), [
    ("osp_no", "VARCHAR(12) NOT NULL", "Outside-processing order number 'OSP-00001' (in dispatch order)."),
    ("osp_path", "VARCHAR(20) NOT NULL", "'Our material' (received at our stores, then dispatched) or 'Direct delivery' (the supplier delivered it to the vendor)."),
    ("vendor_id", "VARCHAR(8) NOT NULL", "-> sim_subcontractors.vendor_id."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the raw stock processed."),
    ("operation", "VARCHAR(40) NOT NULL", "'Stress relieving' or 'Annealing'."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no made by the return; NULL while open."),
    ("material_po_no", "VARCHAR(16) NOT NULL", "-> the material PO line (po_no, material_po_line_no) the material was bought on."),
    ("material_po_line_no", "SMALLINT NOT NULL", "Its line number."),
    ("material_grn_no", "VARCHAR(12) NOT NULL", "-> sim_goods_receipts.grn_no of the material receipt (at our stores or at the vendor)."),
    ("service_po_no", "VARCHAR(16) NOT NULL", "-> the service PO line (service_po_no, service_po_line_no)."),
    ("service_po_line_no", "SMALLINT NOT NULL", "Its line number."),
    ("sent_qty", QTY, "Pieces sent to (or delivered at) the vendor."),
    ("returned_qty", QTY, "Good pieces returned (= the lot's received_qty when closed)."),
    ("loss_qty", QTY, "Pieces lost at the vendor (0 - 1 %)."),
    ("held_qty", QTY, "Pieces still at the vendor (sent = returned + loss + held)."),
    ("loss_reason", "VARCHAR(80)", "Why pieces were lost; NULL when none."),
    ("dispatch_doc", "VARCHAR(12) NOT NULL", "Our delivery challan 'DC-00001' (for a direct delivery: the challan that books the supplier's delivery to the vendor)."),
    ("return_doc", "VARCHAR(12)", "The vendor's return challan 'RDC-00001'; NULL while open."),
    ("return_grn_no", "VARCHAR(12)", "-> sim_goods_receipts.grn_no of the return; NULL while open."),
    ("dispatched_at", "DATETIME NOT NULL", "When the material reached the vendor's account (dispatch from our stores, or delivery at the vendor) - event time of the row."),
    ("expected_return_at", "DATETIME NOT NULL", "dispatched_at + the vendor's longest turnaround."),
    ("returned_at", "DATETIME", "When the processed material came back to our stores (= the lot's received_at); NULL while open."),
    ("status", "VARCHAR(12) NOT NULL", "'Returned' or 'At vendor' (open)."),
    ("owner", "VARCHAR(30) NOT NULL", "Owner of the material: 'SS Manufacturing' (always - the vendor only processes it)."),
    ("current_location", "VARCHAR(30) NOT NULL", "Where the material is now: the vendor id while held, 'SS Manufacturing stores' after the return."),
    ("material_unit_price_inr", MONEY, "Material price per piece bought (material PO line)."),
    ("service_rate_inr", MONEY, "Service rate per good piece returned (service PO line)."),
    ("cost_per_good_unit_inr", MONEY, "(material invoice + service invoice) / returned; = the lot's unit_price_inr within rounding. NULL while open."),
    SOURCE, SYNTHETIC,
], primary_key=["osp_no"], indexes=["vendor_id", "item_code", "lot_no"])

MOVES_TABLE = MlTable("sim_vendor_stock_moves", (
    "SYNTHETIC stock movements of bought material outside and into our stores, with owner and location: deliveries, "
    "dispatches to and returns from subcontractors, losses at vendors and rejected pieces returned to suppliers. "
    "Vendor-held stock = moves into a vendor location - moves out of it. " + MADE_BY), [
    ("move_no", "VARCHAR(12) NOT NULL", "Move number 'MV-000001' (in time order)."),
    ("move_type", "VARCHAR(40) NOT NULL", "'Supplier delivery to us', 'Supplier delivery to subcontractor', 'Dispatch to vendor', 'Return from vendor', 'Loss at vendor', 'Rejected - returned to supplier'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("qty", QTY, "Quantity moved (> 0)."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no the material belongs to; NULL while it is not a lot yet."),
    ("supplier_batch", "VARCHAR(20)", "Supplier's batch / heat number."),
    ("from_location", "VARCHAR(30) NOT NULL", "Supplier id, subcontractor id or 'SS Manufacturing stores'."),
    ("to_location", "VARCHAR(30) NOT NULL", "Supplier id, subcontractor id, 'SS Manufacturing stores' or 'Scrapped at vendor'."),
    ("owner_before", "VARCHAR(30) NOT NULL", "Owner before the move: the supplier id (before delivery) or 'SS Manufacturing'."),
    ("owner", "VARCHAR(30) NOT NULL", "Owner after the move: 'SS Manufacturing', or the supplier id for rejected pieces returned."),
    ("moved_at", "DATETIME NOT NULL", "When (event time of the row)."),
    ("document_no", "VARCHAR(12) NOT NULL", "Document of the move: GRN-, DC-, RDC- or RTV- number."),
    ("grn_no", "VARCHAR(12)", "-> sim_goods_receipts.grn_no of the delivery it belongs to."),
    ("osp_no", "VARCHAR(12)", "-> sim_outside_process_orders.osp_no; NULL for a 'Buy' item."),
    SOURCE, SYNTHETIC,
], primary_key=["move_no"], indexes=["item_code", "lot_no", "osp_no", "grn_no"])

INVOICES_TABLE = MlTable("sim_supplier_invoices", (
    "SYNTHETIC supplier invoices with their three-way match (PO quantity / received / billed): one material invoice "
    "per material PO line and one service invoice per returned outside-processing order. " + MADE_BY), [
    ("invoice_no", "VARCHAR(12) NOT NULL", "Our invoice entry number 'SINV-00001' (in invoice-date order)."),
    ("vendor_invoice_ref", "VARCHAR(30) NOT NULL", "The vendor's own invoice number, '<vendor>/INV/<NNNNN>'."),
    ("invoice_kind", "VARCHAR(10) NOT NULL", "'Material' or 'Service'."),
    ("vendor_id", "VARCHAR(8) NOT NULL", "Supplier or subcontractor id."),
    ("po_no", "VARCHAR(16) NOT NULL", "-> sim_purchase_order_lines (po_no, po_line_no) billed."),
    ("po_line_no", "SMALLINT NOT NULL", "Its line number."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no; NULL while the material is at the vendor."),
    ("osp_no", "VARCHAR(12)", "-> sim_outside_process_orders.osp_no; NULL for a 'Buy' item."),
    ("invoice_date", "DATE NOT NULL", "Invoice date (event time of the row)."),
    ("po_qty", QTY, "Quantity on the PO line."),
    ("received_qty", QTY, "Material: delivered quantity; service: pieces sent minus pieces lost = good pieces returned."),
    ("accepted_qty", QTY, "Material: accepted at incoming inspection; service: good pieces returned."),
    ("billed_qty", QTY, "Quantity billed (= accepted_qty)."),
    ("unit_price_inr", MONEY, "Billed price per unit (= the PO price)."),
    ("amount_inr", MONEY, "billed_qty x unit_price_inr, INR before tax."),
    ("match_status", "VARCHAR(30) NOT NULL", "'Matched' (PO = received = billed) or 'Matched, difference explained'."),
    ("match_note", "VARCHAR(255)", "The differences between PO, receipt and invoice, in words; NULL when none."),
    SOURCE, SYNTHETIC,
], primary_key=["invoice_no"], indexes=["po_no", "lot_no", "osp_no", "vendor_id"])

TABLES = [SUBCONTRACTORS_TABLE, SUPPLIER_PARTS_TABLE, PO_TABLE, PO_LINES_TABLE, GRN_TABLE, INSPECTIONS_TABLE,
          OSP_TABLE, MOVES_TABLE, INVOICES_TABLE]
EVENT_TIME = {"sim_subcontractors": "valid_from", "sim_supplier_parts": "approved_at",
              "sim_purchase_orders": "order_date", "sim_purchase_order_lines": "order_date",
              "sim_goods_receipts": "received_at", "sim_incoming_inspections": "inspected_at",
              "sim_outside_process_orders": "dispatched_at", "sim_vendor_stock_moves": "moved_at",
              "sim_supplier_invoices": "invoice_date"}
READS = ("sim_items", "sim_item_planning", "sim_suppliers", "sim_material_lots")
MOVE_TYPES = ("Supplier delivery to us", "Supplier delivery to subcontractor", "Dispatch to vendor",
              "Return from vendor", "Loss at vendor", "Rejected - returned to supplier")


def table_definitions():
    """The definitions of this command's tables for documentation:
    [{"name", "comment", "columns": [(name, MySQL type, comment)], "primary_key", "event_time"}]."""
    return [{"name": t.name, "comment": t.comment, "columns": list(t.columns), "primary_key": list(t.primary_key),
             "event_time": EVENT_TIME[t.name]} for t in TABLES]


# ---------- small helpers ----------

def _rng(*key):
    """A random generator that depends only on SEED and the key: the same numbers on every run."""
    return random.Random(f"{SEED}:" + ":".join(str(k) for k in key))


def _num(value):
    return None if value is None else float(value)


def _whole(qty):
    return abs(qty - round(qty)) < EPS


def _q(qty):
    """A quantity as stored: whole numbers stay whole."""
    return float(round(qty)) if _whole(qty) else round(qty, 4)


def _sunday_back(moment):
    """Mon - Sat are working days: a Sunday moves back to Saturday."""
    while moment.weekday() == 6:
        moment -= timedelta(days=1)
    return moment


def _next_workday(moment, at=time(11)):
    day = moment.date() + timedelta(days=1)
    while day.weekday() == 6:
        day += timedelta(days=1)
    return datetime.combine(day, at)


def _sample_size(delivered):
    for upto, size in SAMPLE_PLAN:
        if upto is None or delivered <= upto:
            return int(min(size, max(1, round(delivered))))
    return 1


def supply_policy(item):
    """The supply path of a bought item: raw stock by its material type (SUPPLY_POLICY_BY_MATERIAL), else 'Buy'."""
    if item.get("item_type") == "Raw stock":
        return SUPPLY_POLICY_BY_MATERIAL.get(item.get("material"), BUY)
    return BUY


def _reject_qty(rng, delivered):
    share = rng.uniform(*REJECT_PCT)
    if _whole(delivered):
        return float(max(1, min(REJECT_MAX, round(delivered * share))))
    return round(delivered * share, 4)


def _loss_qty(rng, qty):
    share = rng.uniform(0.0, LOSS_MAX_PCT)
    return float(int(qty * share)) if _whole(qty) else round(qty * share, 4)


# ---------- one supply transaction ----------

def _material_receipt(tx, rng, grn_at, accepted, reject_share, stock_date):
    """The material side of a transaction: receipt, inspection, rejection, PO dates, material invoice date."""
    at_vendor = tx["path"] == BUY_DIRECT
    rejected = 0.0
    if not at_vendor and rng.random() < reject_share:
        rejected = _reject_qty(rng, accepted)
    tx.update(grn_at=grn_at, accepted=_q(accepted), rejected=_q(rejected), delivered=_q(accepted + rejected),
              grn_location=tx["vendor"] if at_vendor else STORES)
    tx["inspected_at"] = grn_at + timedelta(minutes=rng.randint(30, 90) if at_vendor else rng.randint(60, 240))
    if rejected:
        tx["reject_reason"] = rng.choice(REJECT_REASONS.get(tx["item_type"], REJECT_REASONS["Purchased part"]))
        tx["rtv_at"] = _next_workday(tx["inspected_at"], time(11) if tx["inspected_at"].hour < 16 else time(14))
    shift = rng.randint(*DELIVERY_SHIFT_DAYS)
    tx["order_date"] = grn_at.date() - timedelta(days=tx["lead"] + shift)
    tx["due_date"] = tx["order_date"] + timedelta(days=tx["lead"])
    tx["invoice_date"] = max(grn_at.date(), min(stock_date, grn_at.date() + timedelta(days=rng.randint(*INVOICE_DAYS))))
    tx["delivery_note"] = f"DN-{tx['supplier_id']}-{rng.randint(10000, 99999)}"


def _lot_transaction(lot, item, plan, stock_date, reject_share):
    """Everything behind one supplier lot of sim_material_lots."""
    rng = _rng(lot["lot_no"])
    policy = supply_policy(item)
    qty, price, received = float(lot["received_qty"]), float(lot["unit_price_inr"]), lot["received_at"]
    tx = {"path": policy, "item_code": lot["item_code"], "item_type": item.get("item_type"),
          "uom": item.get("uom") or "EA", "supplier_id": lot["supplier_id"], "lot_no": lot["lot_no"],
          "lot_qty": qty, "lot_price": price, "lot_at": received, "batch": lot.get("supplier_batch"),
          "certificate_doc": lot.get("certificate_doc"), "lead": int(plan.get("lead_time_days") or 30),
          "vendor": None, "open": False}
    if policy == BUY:
        tx["material_price"] = price
        _material_receipt(tx, rng, received, qty, reject_share, stock_date)
        return tx
    vendor = VENDOR_OF_POLICY[policy]
    name, operation, _, osp_path, share, (t_min, t_max), loss_reasons = SUBCONTRACTORS[vendor]
    turnaround = rng.randint(t_min, t_max)
    loss = _loss_qty(rng, qty)
    sent = _q(qty + loss)
    tx.update(vendor=vendor, operation=operation, osp_path=osp_path, sent=sent, returned=_q(qty), loss=_q(loss),
              held=0.0, returned_at=received, loss_reason=rng.choice(loss_reasons) if loss else None)
    if policy == BUY_OSP:
        dispatched = _sunday_back(datetime.combine(received.date() - timedelta(days=turnaround), time(9))
                                  + timedelta(minutes=rng.randint(0, 120)))
        grn_at = _sunday_back(datetime.combine(dispatched.date() - timedelta(days=rng.randint(*DISPATCH_GAP_DAYS)),
                                               time(10)) + timedelta(minutes=rng.randint(0, 240)))
    else:
        grn_at = _sunday_back(datetime.combine(received.date() - timedelta(days=turnaround), time(10))
                              + timedelta(minutes=rng.randint(0, 240)))
        dispatched = grn_at
    tx["dispatched_at"] = dispatched
    tx["expected_return_at"] = dispatched + timedelta(days=t_max)
    rate = round(price * share, 2)
    tx["service_rate"] = rate
    tx["material_price"] = round((price * qty - rate * qty) / sent, 2)
    _material_receipt(tx, rng, grn_at, sent, reject_share, stock_date)
    tx["service_order_date"] = tx["order_date"] if policy == BUY_DIRECT else grn_at.date()
    tx["service_invoice_date"] = max(received.date(), min(stock_date, received.date()
                                                          + timedelta(days=rng.randint(*INVOICE_DAYS))))
    tx["return_note"] = f"DN-{vendor}-{rng.randint(10000, 99999)}"
    return tx


def _open_transactions(lots_by_item, items, planning, stock_date, reject_share):
    """OPEN outside-processing orders at the stock date: new material receipts (not lots yet) still at the vendor."""
    txs = []
    for policy in (BUY_OSP, BUY_DIRECT):
        codes = [c for c in lots_by_item if supply_policy(items[c]) == policy]
        codes.sort(key=lambda c: (-lots_by_item[c][-1]["received_at"].timestamp(), c))
        vendor = VENDOR_OF_POLICY[policy]
        name, operation, _, osp_path, share, (t_min, t_max), _ = SUBCONTRACTORS[vendor]
        for code in codes[:OPEN_OSP_PER_PATH]:
            rng = _rng(code, "open")
            last = lots_by_item[code][-1]
            qty, price = float(last["received_qty"]), float(last["unit_price_inr"])
            item = items[code]
            tx = {"path": policy, "item_code": code, "item_type": item.get("item_type"),
                  "uom": item.get("uom") or "EA", "supplier_id": last["supplier_id"], "lot_no": None,
                  "lot_qty": None, "lot_price": price, "lot_at": None,
                  "batch": f"HT{rng.randint(10000, 99999)}", "certificate_doc": None,
                  "lead": int(planning[code].get("lead_time_days") or 30), "vendor": vendor,
                  "operation": operation, "osp_path": osp_path, "sent": _q(qty), "returned": 0.0, "loss": 0.0,
                  "held": _q(qty), "returned_at": None, "loss_reason": None, "open": True}
            day = stock_date - timedelta(days=rng.randint(*OPEN_WINDOW_DAYS))
            if policy == BUY_OSP:
                dispatched = _sunday_back(datetime.combine(day, time(9)) + timedelta(minutes=rng.randint(0, 120)))
                grn_at = _sunday_back(datetime.combine(dispatched.date() - timedelta(
                    days=rng.randint(*DISPATCH_GAP_DAYS)), time(10)) + timedelta(minutes=rng.randint(0, 240)))
            else:
                grn_at = _sunday_back(datetime.combine(day, time(10)) + timedelta(minutes=rng.randint(0, 240)))
                dispatched = grn_at
            tx["dispatched_at"] = dispatched
            tx["expected_return_at"] = dispatched + timedelta(days=t_max)
            tx["service_rate"] = round(price * share, 2)
            tx["material_price"] = round(price - tx["service_rate"], 2)
            _material_receipt(tx, rng, grn_at, qty, reject_share, stock_date)
            tx["service_order_date"] = tx["order_date"] if policy == BUY_DIRECT else grn_at.date()
            txs.append(tx)
    return txs


# ---------- the build ----------

def build(inputs, reject_share=None):
    """inputs = {"lots", "items", "planning", "suppliers", "stock_date"} -> {table name: rows} (+ "_summary")."""
    reject_share = REJECT_SHARE if reject_share is None else reject_share
    stock_date = inputs["stock_date"]
    items = {i["item_code"]: i for i in inputs["items"]}
    planning = {p["item_code"]: p for p in inputs["planning"]}
    lots = sorted((lot for lot in inputs["lots"] if lot.get("lot_kind", LOT_KIND) == LOT_KIND),
                  key=lambda lot: (lot["received_at"], lot["lot_no"]))
    lots_by_item = {}
    for lot in lots:
        if lot["item_code"] not in items:
            raise SystemExit(f"{lot['lot_no']}: item {lot['item_code']} is not in sim_items - run ml/bom_demo.py again")
        lots_by_item.setdefault(lot["item_code"], []).append(lot)
    txs = [_lot_transaction(lot, items[lot["item_code"]], planning.get(lot["item_code"], {}), stock_date,
                            reject_share) for lot in lots]
    txs += _open_transactions(lots_by_item, items, planning, stock_date, reject_share)
    txs.sort(key=lambda t: (t["grn_at"], t["item_code"], t["lot_no"] or "~"))
    for n, tx in enumerate(txs):
        tx["idx"] = n
    osp = [t for t in txs if t["vendor"]]

    # numbers: receipts (and their inspections), OSP orders with their challans, returns, rejections
    grn_entries = [((t["grn_at"], 0, t["idx"]), ("mat", t["idx"])) for t in txs]
    grn_entries += [((t["returned_at"], 1, t["idx"]), ("ret", t["idx"])) for t in osp if not t["open"]]
    grn_entries.sort(key=lambda e: e[0])
    for n, (_, (kind, idx)) in enumerate(grn_entries, 1):
        txs[idx]["grn_no" if kind == "mat" else "ret_grn_no"] = f"GRN-{n:05d}"
        txs[idx]["iqc_no" if kind == "mat" else "ret_iqc_no"] = f"IQC-{n:05d}"
    for n, t in enumerate(sorted(osp, key=lambda t: (t["dispatched_at"], t["idx"])), 1):
        t["osp_no"], t["dc_no"] = f"OSP-{n:05d}", f"DC-{n:05d}"
    for n, t in enumerate(sorted((t for t in osp if not t["open"]), key=lambda t: (t["returned_at"], t["idx"])), 1):
        t["rdc_no"] = f"RDC-{n:05d}"
    for n, t in enumerate(sorted((t for t in txs if t["rejected"]), key=lambda t: (t["rtv_at"], t["idx"])), 1):
        t["rtv_no"] = f"RTV-{n:05d}"

    # purchase orders: material lines grouped by supplier, order date and ship-to; one service order per OSP
    groups = {}
    for t in txs:
        ship_to = t["vendor"] if t["path"] == BUY_DIRECT else STORES
        t["ship_to"] = ship_to
        groups.setdefault(("Material", t["supplier_id"], t["order_date"], ship_to), []).append(t)
    for t in osp:
        groups[("Outside processing service", t["vendor"], t["service_order_date"], t["osp_no"])] = [t]
    order = sorted(groups, key=lambda k: (k[2], 0 if k[0] == "Material" else 1, k[1], k[3], groups[k][0]["idx"]))
    pos, lines = [], []
    for n, key in enumerate(order, 1):
        kind, vendor, order_date, ship = key
        po_no = f"PO-SUP-{n:05d}"
        members = sorted(groups[key], key=lambda t: (t["item_code"], t["idx"]))
        total = 0.0
        statuses = []
        for line_no, t in enumerate(members, 1):
            if kind == "Material":
                t["po_no"], t["po_line"] = po_no, line_no
                qty, price, ship_to = t["delivered"], t["material_price"], ship
                received, status = t["accepted"], "Closed short" if t["rejected"] else "Closed"
                due = t["due_date"]
            else:
                t["svc_po_no"], t["svc_po_line"] = po_no, line_no
                qty, price, ship_to = t["sent"], t["service_rate"], STORES
                received = t["returned"]
                status = "Open" if t["open"] else ("Closed short" if t["loss"] else "Closed")
                due = t["expected_return_at"].date()
            amount = round(qty * price, 2)
            total += amount
            statuses.append(status)
            lines.append({"po_no": po_no, "line_no": line_no, "po_kind": kind, "vendor_id": vendor,
                          "item_code": t["item_code"], "supply_policy": t["path"], "ordered_qty": qty,
                          "uom": t["uom"], "unit_price_inr": price, "line_amount_inr": amount,
                          "order_date": order_date, "due_date": due, "ship_to": ship_to, "lot_no": t["lot_no"],
                          "osp_no": t.get("osp_no"), "received_qty": received, "invoiced_qty": 0.0,
                          "line_status": status,
                          "source": (f"supply_demo: behind lot {t['lot_no']}" if t["lot_no"] else
                                     "supply_demo: open outside processing at the stock date (not a lot yet)"),
                          "synthetic": "Y"})
        pos.append({"po_no": po_no, "po_kind": kind, "vendor_id": vendor,
                    "vendor_kind": "Supplier" if kind == "Material" else "Subcontractor", "order_date": order_date,
                    "ship_to": ship if kind == "Material" else STORES, "line_count": len(members),
                    "total_amount_inr": round(total, 2), "status": "Open" if "Open" in statuses else "Closed",
                    "source": "supply_demo: one order per supplier, order date and ship-to" if kind == "Material"
                    else "supply_demo: one service order per outside-processing order", "synthetic": "Y"})
    line_of = {(r["po_no"], r["line_no"]): r for r in lines}

    grns, iqcs, moves, osp_rows, invoices = [], [], [], [], []
    for t in txs:
        src = f"supply_demo: behind lot {t['lot_no']}" if t["lot_no"] else \
            "supply_demo: open outside processing at the stock date (not a lot yet)"
        creates = "Y" if t["path"] == BUY else "N"
        grns.append({"grn_no": t["grn_no"], "grn_kind": "Supplier delivery at subcontractor" if t["path"] == BUY_DIRECT
                     else "Supplier delivery", "po_no": t["po_no"], "po_line_no": t["po_line"],
                     "vendor_id": t["supplier_id"], "item_code": t["item_code"], "lot_no": t["lot_no"],
                     "creates_lot": creates, "osp_no": t.get("osp_no"), "delivered_qty": t["delivered"],
                     "accepted_qty": t["accepted"], "rejected_qty": t["rejected"], "received_at": t["grn_at"],
                     "received_at_location": t["grn_location"], "owner_after": OWNER, "supplier_batch": t["batch"],
                     "certificate_doc": t["certificate_doc"], "vendor_delivery_note": t["delivery_note"],
                     "source": src, "synthetic": "Y"})
        at_vendor = t["path"] == BUY_DIRECT
        iqcs.append({"inspection_no": t["iqc_no"], "grn_no": t["grn_no"], "item_code": t["item_code"],
                     "lot_no": t["lot_no"], "inspected_at": t["inspected_at"], "inspection_location": t["grn_location"],
                     "sample_size": _sample_size(t["delivered"]),
                     "checks": CHECKS["at vendor"] if at_vendor else CHECKS.get(t["item_type"], CHECKS["Purchased part"]),
                     "result": "Accepted, part rejected" if t["rejected"] else "Accepted",
                     "rejected_qty": t["rejected"], "reason": t.get("reject_reason"),
                     "disposition": "Returned to supplier" if t["rejected"] else None, "return_doc": t.get("rtv_no"),
                     "returned_to_supplier_at": t.get("rtv_at"),
                     "inspector_role": "Subcontractor receiving check (for SS Manufacturing)" if at_vendor
                     else "Incoming quality inspector", "source": src, "synthetic": "Y"})

        def move(kind, qty, frm, to, before, after, at, doc, rank):
            moves.append(((at, rank, t["idx"]), {
                "move_type": kind, "item_code": t["item_code"], "qty": qty, "uom": t["uom"], "lot_no": t["lot_no"],
                "supplier_batch": t["batch"], "from_location": frm, "to_location": to, "owner_before": before,
                "owner": after, "moved_at": at, "document_no": doc, "grn_no": t["grn_no"], "osp_no": t.get("osp_no"),
                "source": src, "synthetic": "Y"}))

        if at_vendor:
            move("Supplier delivery to subcontractor", t["delivered"], t["supplier_id"], t["vendor"], t["supplier_id"],
                 OWNER, t["grn_at"], t["grn_no"], 0)
        else:
            move("Supplier delivery to us", t["delivered"], t["supplier_id"], STORES, t["supplier_id"], OWNER,
                 t["grn_at"], t["grn_no"], 0)
        if t["rejected"]:
            move("Rejected - returned to supplier", t["rejected"], STORES, t["supplier_id"], OWNER, t["supplier_id"],
                 t["rtv_at"], t["rtv_no"], 1)
        # material invoice of the PO line
        line = line_of[(t["po_no"], t["po_line"])]
        notes = []
        if t["rejected"]:
            notes.append(f"{t['rejected']:g} rejected at incoming inspection, returned to the supplier on "
                         f"{t['rtv_no']}, not billed")
        invoices.append(((t["invoice_date"], 0, t["idx"]), {
            "invoice_kind": "Material", "vendor_id": t["supplier_id"], "po_no": t["po_no"], "po_line_no": t["po_line"],
            "item_code": t["item_code"], "lot_no": t["lot_no"], "osp_no": t.get("osp_no"),
            "invoice_date": t["invoice_date"], "po_qty": line["ordered_qty"], "received_qty": t["delivered"],
            "accepted_qty": t["accepted"], "billed_qty": t["accepted"], "unit_price_inr": t["material_price"],
            "amount_inr": round(t["accepted"] * t["material_price"], 2),
            "match_status": "Matched, difference explained" if notes else "Matched",
            "match_note": "; ".join(notes) or None, "source": src, "synthetic": "Y"}))
        line["invoiced_qty"] = t["accepted"]
        if not t["vendor"]:
            continue
        # outside processing
        if t["path"] == BUY_OSP:
            move("Dispatch to vendor", t["sent"], STORES, t["vendor"], OWNER, OWNER, t["dispatched_at"], t["dc_no"], 2)
        closed = not t["open"]
        material_amount = round(t["accepted"] * t["material_price"], 2)
        service_amount = round(t["returned"] * t["service_rate"], 2) if closed else None
        osp_rows.append({
            "osp_no": t["osp_no"], "osp_path": t["osp_path"], "vendor_id": t["vendor"], "item_code": t["item_code"],
            "operation": t["operation"], "lot_no": t["lot_no"], "material_po_no": t["po_no"],
            "material_po_line_no": t["po_line"], "material_grn_no": t["grn_no"], "service_po_no": t["svc_po_no"],
            "service_po_line_no": t["svc_po_line"], "sent_qty": t["sent"], "returned_qty": t["returned"],
            "loss_qty": t["loss"], "held_qty": t["held"], "loss_reason": t["loss_reason"], "dispatch_doc": t["dc_no"],
            "return_doc": t.get("rdc_no"), "return_grn_no": t.get("ret_grn_no"), "dispatched_at": t["dispatched_at"],
            "expected_return_at": t["expected_return_at"], "returned_at": t["returned_at"],
            "status": "Returned" if closed else "At vendor", "owner": OWNER,
            "current_location": STORES if closed else t["vendor"], "material_unit_price_inr": t["material_price"],
            "service_rate_inr": t["service_rate"],
            "cost_per_good_unit_inr": round((material_amount + service_amount) / t["returned"], 2) if closed else None,
            "source": src, "synthetic": "Y"})
        if not closed:
            continue
        move("Return from vendor", t["returned"], t["vendor"], STORES, OWNER, OWNER, t["returned_at"], t["rdc_no"], 3)
        if t["loss"]:
            move("Loss at vendor", t["loss"], t["vendor"], LOSS_LOCATION, OWNER, OWNER, t["returned_at"],
                 t["rdc_no"], 4)
        grns.append({"grn_no": t["ret_grn_no"], "grn_kind": "Return from outside processing", "po_no": t["svc_po_no"],
                     "po_line_no": t["svc_po_line"], "vendor_id": t["vendor"], "item_code": t["item_code"],
                     "lot_no": t["lot_no"], "creates_lot": "Y", "osp_no": t["osp_no"], "delivered_qty": t["returned"],
                     "accepted_qty": t["returned"], "rejected_qty": 0.0, "received_at": t["returned_at"],
                     "received_at_location": STORES, "owner_after": OWNER, "supplier_batch": t["batch"],
                     "certificate_doc": t["certificate_doc"], "vendor_delivery_note": t["return_note"],
                     "source": src, "synthetic": "Y"})
        iqcs.append({"inspection_no": t["ret_iqc_no"], "grn_no": t["ret_grn_no"], "item_code": t["item_code"],
                     "lot_no": t["lot_no"], "inspected_at": t["returned_at"] + timedelta(minutes=45 + t["idx"] % 120),
                     "inspection_location": STORES, "sample_size": _sample_size(t["returned"]),
                     "checks": CHECKS["return"], "result": "Accepted", "rejected_qty": 0.0, "reason": None,
                     "disposition": None, "return_doc": None, "returned_to_supplier_at": None,
                     "inspector_role": "Incoming quality inspector", "source": src, "synthetic": "Y"})
        sline = line_of[(t["svc_po_no"], t["svc_po_line"])]
        notes = [f"{t['loss']:g} lost at the vendor ({t['loss_reason']}), not billed"] if t["loss"] else []
        invoices.append(((t["service_invoice_date"], 1, t["idx"]), {
            "invoice_kind": "Service", "vendor_id": t["vendor"], "po_no": t["svc_po_no"],
            "po_line_no": t["svc_po_line"], "item_code": t["item_code"], "lot_no": t["lot_no"], "osp_no": t["osp_no"],
            "invoice_date": t["service_invoice_date"], "po_qty": t["sent"], "received_qty": t["returned"],
            "accepted_qty": t["returned"], "billed_qty": t["returned"], "unit_price_inr": t["service_rate"],
            "amount_inr": service_amount, "match_status": "Matched, difference explained" if notes else "Matched",
            "match_note": "; ".join(notes) or None, "source": src, "synthetic": "Y"}))
        sline["invoiced_qty"] = t["returned"]

    grns.sort(key=lambda g: g["grn_no"])
    iqcs.sort(key=lambda i: i["inspection_no"])
    osp_rows.sort(key=lambda o: o["osp_no"])
    move_rows = []
    for n, (_, row) in enumerate(sorted(moves, key=lambda m: m[0]), 1):
        move_rows.append({"move_no": f"MV-{n:06d}", **row})
    invoice_rows, per_vendor = [], {}
    for n, (_, row) in enumerate(sorted(invoices, key=lambda e: (e[0][0], e[0][1], e[1]["vendor_id"], e[0][2])), 1):
        per_vendor[row["vendor_id"]] = per_vendor.get(row["vendor_id"], 0) + 1
        invoice_rows.append({"invoice_no": f"SINV-{n:05d}",
                             "vendor_invoice_ref": f"{row['vendor_id']}/INV/{per_vendor[row['vendor_id']]:05d}", **row})

    # approved supplier parts and the subcontractors
    first = {}
    for line in lines:
        if line["po_kind"] == "Material":
            key = (line["vendor_id"], line["item_code"])
            first[key] = min(first.get(key, line["order_date"]), line["order_date"])
    parts, numbers = [], {}
    for supplier, code in sorted(first):
        numbers[supplier] = numbers.get(supplier, 0) + 1
        plan = planning.get(code, {})
        parts.append({"supplier_id": supplier, "item_code": code, "supplier_part_no": f"{supplier}-PN-{numbers[supplier]:04d}",
                      "item_description": items[code].get("description") or code,
                      "supply_policy": supply_policy(items[code]), "approval_status": "Approved",
                      "approved_at": first[(supplier, code)] - timedelta(days=APPROVAL_DAYS_BEFORE),
                      "lead_time_days": int(plan.get("lead_time_days") or 30),
                      "min_order_qty": _num(plan.get("min_order_qty")), "order_multiple": _num(plan.get("order_multiple")),
                      "source": "supply_demo: every bought item with a supplier delivery in sim_material_lots",
                      "synthetic": "Y"})
    earliest = min((p["approved_at"] for p in parts), default=stock_date)
    subs = []
    for vendor, (name, service, policy, path, share, (t_min, t_max), _) in sorted(SUBCONTRACTORS.items()):
        dates = [line["order_date"] for line in lines if line["vendor_id"] == vendor]
        subs.append({"vendor_id": vendor, "vendor_name": name, "service": service, "supply_policy": policy,
                     "osp_path": path, "service_share_pct": round(share * 100, 2), "turnaround_days_min": t_min,
                     "turnaround_days_max": t_max,
                     "valid_from": (min(dates) if dates else earliest) - timedelta(days=APPROVAL_DAYS_BEFORE),
                     "source": "supply_demo: fictional subcontractor (project assumption)", "synthetic": "Y"})

    pos.sort(key=lambda p: p["po_no"])
    lines.sort(key=lambda r: (r["po_no"], r["line_no"]))
    return {SUBCONTRACTORS_TABLE.name: subs, SUPPLIER_PARTS_TABLE.name: parts, PO_TABLE.name: pos,
            PO_LINES_TABLE.name: lines, GRN_TABLE.name: grns, INSPECTIONS_TABLE.name: iqcs, OSP_TABLE.name: osp_rows,
            MOVES_TABLE.name: move_rows, INVOICES_TABLE.name: invoice_rows}


# ---------- vendor-held stock, examples, summary ----------

def vendor_held_stock(moves):
    """{(vendor_id, item_code): quantity held} from the moves: into a subcontractor location - out of it."""
    vendors = set(SUBCONTRACTORS)
    held = {}
    for m in moves:
        if m["to_location"] in vendors:
            key = (m["to_location"], m["item_code"])
            held[key] = held.get(key, 0.0) + float(m["qty"])
        if m["from_location"] in vendors:
            key = (m["from_location"], m["item_code"])
            held[key] = held.get(key, 0.0) - float(m["qty"])
    return {k: round(v, 4) for k, v in held.items() if abs(v) > EPS}


def examples(tables):
    """One complete transaction per supply path: {path: {"lot_no", "po_line", "receipts", "inspections", "osp",
    "service_po_line", "moves", "invoices"}}. A 'Buy' example with a rejection and outside-processing examples with a
    loss are preferred (they show the most); else the first lot of the path."""
    lines = {(r["po_no"], r["line_no"]): r for r in tables[PO_LINES_TABLE.name]}
    material = [r for r in tables[PO_LINES_TABLE.name] if r["po_kind"] == "Material" and r["lot_no"]]
    grns = tables[GRN_TABLE.name]
    osps = {o["lot_no"]: o for o in tables[OSP_TABLE.name] if o["lot_no"]}
    out = {}
    for path in PATHS:
        mine = sorted((r for r in material if r["supply_policy"] == path), key=lambda r: (r["order_date"], r["po_no"]))
        if not mine:
            continue

        def interesting(r):
            if path == BUY:
                return any(g["lot_no"] == r["lot_no"] and g["rejected_qty"] for g in grns)
            return bool(osps.get(r["lot_no"], {}).get("loss_qty"))
        line = next((r for r in mine if interesting(r)), mine[0])
        lot = line["lot_no"]
        osp = osps.get(lot)
        receipts = sorted((g for g in grns if g["lot_no"] == lot), key=lambda g: g["grn_no"])
        names = {g["grn_no"] for g in receipts}
        out[path] = {
            "lot_no": lot, "po_line": line, "receipts": receipts,
            "inspections": [i for i in tables[INSPECTIONS_TABLE.name] if i["grn_no"] in names],
            "osp": osp,
            "service_po_line": lines.get((osp["service_po_no"], osp["service_po_line_no"])) if osp else None,
            "moves": [m for m in tables[MOVES_TABLE.name] if m["lot_no"] == lot],
            "invoices": [i for i in tables[INVOICES_TABLE.name] if i["lot_no"] == lot]}
    return out


def _d(value):
    return value.strftime("%d-%b-%Y") if hasattr(value, "strftime") else str(value)


def example_lines(found):
    """The examples as short text lines for the command's summary."""
    out = []
    for path, ex in found.items():
        line = ex["po_line"]
        text_ = (f"  {path}: lot {ex['lot_no']} <- {line['po_no']}/{line['line_no']} ({line['vendor_id']}, ordered "
                 f"{line['ordered_qty']:g} {line['uom']} on {_d(line['order_date'])}, ship to {line['ship_to']})")
        for g in ex["receipts"]:
            i = next(i for i in ex["inspections"] if i["grn_no"] == g["grn_no"])
            text_ += (f" -> {g['grn_no']} {g['grn_kind'].lower()} at {g['received_at_location']} "
                      f"{_d(g['received_at'])}: delivered {g['delivered_qty']:g}, accepted {g['accepted_qty']:g}, "
                      f"rejected {g['rejected_qty']:g} ({i['inspection_no']} {i['result']}"
                      + (f": {i['reason']}, {i['return_doc']}" if i["rejected_qty"] else "") + ")")
            if ex["osp"] and g["grn_no"] == ex["osp"]["material_grn_no"]:
                o = ex["osp"]
                text_ += (f" -> {o['osp_no']} {o['operation']} at {o['vendor_id']} ({o['dispatch_doc']} "
                          f"{_d(o['dispatched_at'])}, sent {o['sent_qty']:g}, returned {o['returned_qty']:g}, loss "
                          f"{o['loss_qty']:g}, {o['return_doc']} {_d(o['returned_at'])})")
        for inv in ex["invoices"]:
            text_ += (f" -> {inv['invoice_no']} {inv['invoice_kind'].lower()} {inv['billed_qty']:g} x "
                      f"{inv['unit_price_inr']:,.2f} = {inv['amount_inr']:,.2f} INR ({inv['match_status']})")
        out.append(text_)
    return out


def summary(tables, seconds):
    """The run's numbers as text lines, per supply path."""
    lines = tables[PO_LINES_TABLE.name]
    grns = tables[GRN_TABLE.name]
    osps = tables[OSP_TABLE.name]
    invoices = tables[INVOICES_TABLE.name]
    path_of_lot = {r["lot_no"]: r["supply_policy"] for r in lines if r["po_kind"] == "Material" and r["lot_no"]}
    path_of_osp = {o["osp_no"]: next(p for p, v in VENDOR_OF_POLICY.items() if v == o["vendor_id"]) for o in osps}
    out = []
    for path in PATHS:
        mat = [r for r in lines if r["po_kind"] == "Material" and r["supply_policy"] == path]
        svc = [r for r in lines if r["po_kind"] != "Material" and r["supply_policy"] == path]
        g_mat = [g for g in grns if g["grn_kind"] != "Return from outside processing"
                 and (path_of_lot.get(g["lot_no"]) == path or path_of_osp.get(g["osp_no"]) == path)]
        if path == BUY:
            g_mat = [g for g in g_mat if not g["osp_no"]]
        g_ret = [g for g in grns if g["grn_kind"] == "Return from outside processing" and path_of_osp.get(g["osp_no"]) == path]
        rej = [g for g in g_mat if g["rejected_qty"]]
        mine = [o for o in osps if path_of_osp[o["osp_no"]] == path]
        inv = [i for i in invoices if (i["po_no"], i["po_line_no"]) in {(r["po_no"], r["line_no"]) for r in mat + svc}]
        lots = sum(1 for r in mat if r["lot_no"])
        text_ = (f"{path}: {lots} lots; {len({r['po_no'] for r in mat})} material POs ({len(mat)} lines)"
                 + (f", {len(svc)} service POs" if svc else "")
                 + f"; {len(g_mat)} supplier receipts" + (f" + {len(g_ret)} returns" if g_ret else "")
                 + f"; {len(rej)} with a rejection ({_pct(len(rej), len(g_mat))} %, "
                 f"{sum(g['rejected_qty'] for g in rej):g} pieces returned to the supplier)")
        if mine:
            open_ = [o for o in mine if o["status"] == "At vendor"]
            text_ += (f"; OSP orders {len(mine) - len(open_)} returned, {len(open_)} open, loss "
                      f"{sum(o['loss_qty'] for o in mine):g} of {sum(o['sent_qty'] for o in mine):g} sent, held at the "
                      f"vendor {sum(o['held_qty'] for o in mine):g}")
        text_ += (f"; invoices {sum(1 for i in inv if i['invoice_kind'] == 'Material')} material + "
                  f"{sum(1 for i in inv if i['invoice_kind'] == 'Service')} service = "
                  f"{sum(i['amount_inr'] for i in inv):,.0f} INR")
        out.append(text_)
    held = vendor_held_stock(tables[MOVES_TABLE.name])
    out.append("vendor-held stock at the stock date: " + (", ".join(f"{v} {i} {q:g}" for (v, i), q in sorted(held.items()))
                                                          or "none"))
    diff = sum(1 for i in invoices if i["match_note"])
    out.append(f"three-way match: {len(invoices)} invoices, {diff} with an explained difference (rejected or lost "
               f"pieces not billed); moves {len(tables[MOVES_TABLE.name])}; approved supplier parts "
               f"{len(tables[SUPPLIER_PARTS_TABLE.name])}; supply policy from {POLICY_SOURCE}")
    out.append("examples (one transaction per path):")
    out += example_lines(examples(tables))
    out.append(f"built in {seconds:.1f} s")
    return out


def _pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else 0.0


# ---------- the checks ----------

def verify(tables, inputs):
    """The problems of a dataset as text lines ([] = sound). Each line starts with its rule:
    rule 0  every row of the tables is marked synthetic, has exactly the table's columns, a source and a unique key
    rule 1  every supplier lot has exactly one supply path and one material PO line (and one outside-processing order
            for an outside-processed path, none for 'Buy'); the path agrees with sim_items.supply_policy if present
    rule 2  receipts: delivered = accepted + rejected; the lot's receipt (creates_lot) has accepted = the lot's
            received_qty at its received_at; material PO qty = delivered; one inspection per receipt with its rejection
    rule 3  per outside-processing order: sent = returned + loss + held; sent = the material receipt's accepted qty;
            returned = the lot's qty; open <=> held > 0 and no lot; service line qty = sent
    rule 4  vendor-held stock per (vendor, item) from the moves = the sum of held_qty of the open orders; per order the
            moves into the vendor = sent and out of it = returned + loss
    rule 5  times: order <= receipt <= inspection; nothing dispatched before it was received; nothing returned before
            it was dispatched; return receipt = returned_at = the lot's time; invoices after the receipt and not after
            the stock date; nothing after the stock date
    rule 6  invoices: one material invoice per material PO line, billed = accepted at the PO price; one service invoice
            per returned order, billed = returned; amounts = qty x price; a 'Buy' lot's invoice = lot qty x lot price;
            an outside-processed lot's material + service invoice = lot price x returned qty (within rounding); a
            difference between PO, receipt and invoice is explained
    rule 7  every external quantity has a known owner, location, quantity and status (moves and open orders)
    rule 8  every rejected quantity went back to the supplier (an RTV move to the supplier, owner the supplier)
    rule 9  keys resolve (items, suppliers, subcontractors, PO lines, receipts, orders, lots) and every material PO
            line has an approved supplier part approved before the order
    """
    problems = []

    def bad(rule, message):
        problems.append(f"rule {rule}: {message}")

    stock_date = inputs["stock_date"]
    stock_end = datetime.combine(stock_date, time(23, 59, 59))
    items = {i["item_code"]: i for i in inputs["items"]}
    suppliers = {s["supplier_id"] for s in inputs["suppliers"]}
    lots = {lot["lot_no"]: lot for lot in inputs["lots"] if lot.get("lot_kind", LOT_KIND) == LOT_KIND}

    # rule 0
    for table in TABLES:
        rows = tables.get(table.name)
        if rows is None:
            bad(0, f"{table.name}: missing")
            continue
        keys = set()
        for row in rows:
            if set(row) != set(table.column_names):
                bad(0, f"{table.name}: columns differ from the table: {sorted(set(row) ^ set(table.column_names))}")
                break
            if row.get("synthetic") != "Y":
                bad(0, f"{table.name}: a row is not marked synthetic")
                break
            if not row.get("source"):
                bad(0, f"{table.name}: a row without a source")
                break
            key = tuple(row[c] for c in table.primary_key)
            if key in keys:
                bad(0, f"{table.name}: duplicate key {key}")
                break
            keys.add(key)
    if any(p.startswith("rule 0:") and "missing" in p for p in problems):
        return problems

    subs = {s["vendor_id"]: s for s in tables[SUBCONTRACTORS_TABLE.name]}
    pos = {p["po_no"]: p for p in tables[PO_TABLE.name]}
    lines = {(r["po_no"], r["line_no"]): r for r in tables[PO_LINES_TABLE.name]}
    grns = {g["grn_no"]: g for g in tables[GRN_TABLE.name]}
    osps = {o["osp_no"]: o for o in tables[OSP_TABLE.name]}
    moves = tables[MOVES_TABLE.name]
    invoices = tables[INVOICES_TABLE.name]
    iqc_of = {}
    for i in tables[INSPECTIONS_TABLE.name]:
        iqc_of.setdefault(i["grn_no"], []).append(i)

    # rule 1
    mat_lines_of = {}
    for r in lines.values():
        if r["po_kind"] == "Material" and r["lot_no"]:
            mat_lines_of.setdefault(r["lot_no"], []).append(r)
    osp_of_lot = {}
    for o in osps.values():
        if o["lot_no"]:
            osp_of_lot.setdefault(o["lot_no"], []).append(o)
    for lot_no, lot in lots.items():
        item = items.get(lot["item_code"])
        if item is None:
            bad(1, f"{lot_no}: item {lot['item_code']} not in sim_items")
            continue
        path = supply_policy(item)
        if item.get("supply_policy") and item["supply_policy"] != path:
            bad(1, f"{lot_no}: sim_items.supply_policy '{item['supply_policy']}' != the rule's '{path}'")
        mine = mat_lines_of.get(lot_no, [])
        if len(mine) != 1:
            bad(1, f"{lot_no}: {len(mine)} material PO lines (must be exactly one)")
            continue
        line = mine[0]
        if line["supply_policy"] != path or line["item_code"] != lot["item_code"] or line["vendor_id"] != lot["supplier_id"]:
            bad(1, f"{lot_no}: its PO line {line['po_no']}/{line['line_no']} has another path, item or supplier")
        n_osp = len(osp_of_lot.get(lot_no, []))
        if n_osp != (0 if path == BUY else 1):
            bad(1, f"{lot_no}: {n_osp} outside-processing orders for the path '{path}'")
        elif path != BUY:
            o = osp_of_lot[lot_no][0]
            if o["vendor_id"] != VENDOR_OF_POLICY[path] or o["operation"] != SUBCONTRACTORS[o["vendor_id"]][1]:
                bad(1, f"{lot_no}: {o['osp_no']} is not at the path's subcontractor / operation")
    for lot_no in set(mat_lines_of) - set(lots):
        bad(9, f"PO line lot {lot_no} is not a supplier lot of sim_material_lots")

    # rule 2
    lot_receipts = {}
    for g in grns.values():
        if abs(float(g["delivered_qty"]) - float(g["accepted_qty"]) - float(g["rejected_qty"])) > EPS or \
                float(g["rejected_qty"]) < 0:
            bad(2, f"{g['grn_no']}: delivered {g['delivered_qty']} != accepted + rejected")
        if g["creates_lot"] == "Y":
            lot_receipts.setdefault(g["lot_no"], []).append(g)
        line = lines.get((g["po_no"], g["po_line_no"]))
        if line is None:
            bad(9, f"{g['grn_no']}: PO line {g['po_no']}/{g['po_line_no']} does not exist")
        elif line["po_kind"] == "Material":
            if abs(float(line["ordered_qty"]) - float(g["delivered_qty"])) > EPS:
                bad(2, f"{g['grn_no']}: delivered {g['delivered_qty']} != PO qty {line['ordered_qty']}")
            if abs(float(line["received_qty"]) - float(g["accepted_qty"])) > EPS:
                bad(2, f"{g['grn_no']}: PO line received {line['received_qty']} != accepted {g['accepted_qty']}")
        mine = iqc_of.get(g["grn_no"], [])
        if len(mine) != 1:
            bad(2, f"{g['grn_no']}: {len(mine)} inspections (must be one)")
        elif abs(float(mine[0]["rejected_qty"]) - float(g["rejected_qty"])) > EPS:
            bad(2, f"{g['grn_no']}: inspection rejected {mine[0]['rejected_qty']} != receipt rejected {g['rejected_qty']}")
    for lot_no, lot in lots.items():
        mine = lot_receipts.get(lot_no, [])
        if len(mine) != 1:
            bad(2, f"{lot_no}: {len(mine)} receipts make the lot (must be one)")
            continue
        g = mine[0]
        if abs(float(g["accepted_qty"]) - float(lot["received_qty"])) > EPS:
            bad(2, f"{lot_no}: accepted {g['accepted_qty']} != the lot's received_qty {lot['received_qty']}")
        if g["received_at"] != lot["received_at"] or g["item_code"] != lot["item_code"]:
            bad(2, f"{lot_no}: its receipt {g['grn_no']} has another time or item than the lot")
        if g["received_at_location"] != STORES:
            bad(2, f"{lot_no}: the lot was received at {g['received_at_location']}, not at our stores")

    # rule 3 and 4 (per order)
    held_orders = {}
    for o in osps.values():
        sent, ret, loss, held = (float(o[c]) for c in ("sent_qty", "returned_qty", "loss_qty", "held_qty"))
        if min(sent, ret, loss, held) < 0 or abs(sent - ret - loss - held) > EPS:
            bad(3, f"{o['osp_no']}: sent {sent:g} != returned {ret:g} + loss {loss:g} + held {held:g}")
        g = grns.get(o["material_grn_no"])
        if g is None:
            bad(9, f"{o['osp_no']}: material receipt {o['material_grn_no']} does not exist")
        elif abs(float(g["accepted_qty"]) - sent) > EPS:
            bad(3, f"{o['osp_no']}: sent {sent:g} != accepted {g['accepted_qty']} of {g['grn_no']}")
        is_open = o["status"] == "At vendor"
        if is_open != (held > EPS) or (is_open and (o["lot_no"] or o["returned_at"] or o["return_grn_no"])) \
                or (not is_open and (o["status"] != "Returned" or not o["lot_no"])):
            bad(3, f"{o['osp_no']}: status '{o['status']}' does not fit held {held:g} / lot {o['lot_no']}")
        if o["lot_no"]:
            lot = lots.get(o["lot_no"])
            if lot is None:
                bad(9, f"{o['osp_no']}: lot {o['lot_no']} is not in sim_material_lots")
            elif abs(float(lot["received_qty"]) - ret) > EPS:
                bad(3, f"{o['osp_no']}: returned {ret:g} != the lot's received_qty {lot['received_qty']}")
        sline = lines.get((o["service_po_no"], o["service_po_line_no"]))
        if sline is None:
            bad(9, f"{o['osp_no']}: service PO line {o['service_po_no']}/{o['service_po_line_no']} does not exist")
        elif abs(float(sline["ordered_qty"]) - sent) > EPS or abs(float(sline["received_qty"]) - ret) > EPS:
            bad(3, f"{o['osp_no']}: service PO line qty {sline['ordered_qty']} / received {sline['received_qty']} "
                   f"!= sent {sent:g} / returned {ret:g}")
        if held > EPS:
            key = (o["vendor_id"], o["item_code"])
            held_orders[key] = round(held_orders.get(key, 0.0) + held, 4)
        into = sum(float(m["qty"]) for m in moves if m["osp_no"] == o["osp_no"] and m["to_location"] == o["vendor_id"])
        out_of = sum(float(m["qty"]) for m in moves if m["osp_no"] == o["osp_no"] and m["from_location"] == o["vendor_id"])
        if abs(into - sent) > EPS or abs(out_of - ret - loss) > EPS:
            bad(4, f"{o['osp_no']}: moves into the vendor {into:g} / out {out_of:g} != sent {sent:g} / "
                   f"returned + loss {ret + loss:g}")
    held_moves = vendor_held_stock(moves)
    for key in sorted(set(held_moves) | set(held_orders)):
        if abs(held_moves.get(key, 0.0) - held_orders.get(key, 0.0)) > EPS:
            bad(4, f"vendor stock {key}: moves give {held_moves.get(key, 0.0):g}, open orders hold "
                   f"{held_orders.get(key, 0.0):g}")

    # rule 5
    for g in grns.values():
        line = lines.get((g["po_no"], g["po_line_no"]))
        if line and line["order_date"] > g["received_at"].date():
            bad(5, f"{g['grn_no']}: received {g['received_at']} before the order date {line['order_date']}")
        for i in iqc_of.get(g["grn_no"], []):
            if i["inspected_at"] < g["received_at"]:
                bad(5, f"{i['inspection_no']}: inspected before the receipt {g['grn_no']}")
            if i["returned_to_supplier_at"] and i["returned_to_supplier_at"] < i["inspected_at"]:
                bad(5, f"{i['inspection_no']}: rejected pieces returned before the inspection")
        if g["received_at"] > stock_end:
            bad(5, f"{g['grn_no']}: received after the stock date")
    for o in osps.values():
        g = grns.get(o["material_grn_no"])
        if g is not None:
            inspected = max((i["inspected_at"] for i in iqc_of.get(g["grn_no"], [])), default=g["received_at"])
            ready = g["received_at"] if o["osp_path"] == "Direct delivery" else inspected
            if o["dispatched_at"] < ready:
                bad(5, f"{o['osp_no']}: dispatched {o['dispatched_at']} before it was received / inspected")
        if o["dispatched_at"] > stock_end:
            bad(5, f"{o['osp_no']}: dispatched after the stock date")
        if o["returned_at"] is not None:
            if o["returned_at"] <= o["dispatched_at"]:
                bad(5, f"{o['osp_no']}: returned {o['returned_at']} before it was dispatched {o['dispatched_at']}")
            r = grns.get(o["return_grn_no"])
            lot = lots.get(o["lot_no"])
            if r is None or r["received_at"] != o["returned_at"] or (lot and lot["received_at"] != o["returned_at"]):
                bad(5, f"{o['osp_no']}: return receipt / lot time != returned_at {o['returned_at']}")
    receipt_of_line = {}
    for g in grns.values():
        receipt_of_line.setdefault((g["po_no"], g["po_line_no"]), []).append(g)
    for inv in invoices:
        got = receipt_of_line.get((inv["po_no"], inv["po_line_no"]), [])
        if got and inv["invoice_date"] < max(g["received_at"] for g in got).date():
            bad(5, f"{inv['invoice_no']}: invoiced before the receipt")
        if inv["invoice_date"] > stock_date:
            bad(5, f"{inv['invoice_no']}: invoice date after the stock date")
    for m in moves:
        if m["moved_at"] > stock_end:
            bad(5, f"{m['move_no']}: moved after the stock date")

    # rule 6
    inv_of = {}
    for inv in invoices:
        inv_of.setdefault((inv["po_no"], inv["po_line_no"]), []).append(inv)
        if abs(round(float(inv["billed_qty"]) * float(inv["unit_price_inr"]), 2) - float(inv["amount_inr"])) > TOL:
            bad(6, f"{inv['invoice_no']}: amount {inv['amount_inr']} != billed x price")
        line = lines.get((inv["po_no"], inv["po_line_no"]))
        if line is None:
            bad(9, f"{inv['invoice_no']}: PO line {inv['po_no']}/{inv['po_line_no']} does not exist")
            continue
        if abs(float(inv["unit_price_inr"]) - float(line["unit_price_inr"])) > EPS:
            bad(6, f"{inv['invoice_no']}: price {inv['unit_price_inr']} != PO price {line['unit_price_inr']}")
        if abs(float(inv["billed_qty"]) - float(inv["accepted_qty"])) > EPS or \
                abs(float(inv["po_qty"]) - float(line["ordered_qty"])) > EPS:
            bad(6, f"{inv['invoice_no']}: billed {inv['billed_qty']} != accepted, or PO qty differs from the line")
        differs = abs(float(inv["po_qty"]) - float(inv["billed_qty"])) > EPS or \
            abs(float(inv["received_qty"]) - float(inv["billed_qty"])) > EPS
        if differs != bool(inv["match_note"]) or (inv["match_status"] == "Matched") == differs:
            bad(6, f"{inv['invoice_no']}: PO {inv['po_qty']} / received {inv['received_qty']} / billed "
                   f"{inv['billed_qty']} - the difference is not explained (or a note without a difference)")
    for key, line in lines.items():
        mine = inv_of.get(key, [])
        if line["po_kind"] == "Material":
            g = (receipt_of_line.get(key) or [None])[0]
            if len(mine) != 1:
                bad(6, f"material PO line {key}: {len(mine)} invoices (must be one)")
            elif g is not None and abs(float(mine[0]["billed_qty"]) - float(g["accepted_qty"])) > EPS:
                bad(6, f"material PO line {key}: billed {mine[0]['billed_qty']} != accepted {g['accepted_qty']}")
        else:
            o = osps.get(line["osp_no"])
            want = 0 if o is None or o["status"] == "At vendor" else 1
            if len(mine) != want:
                bad(6, f"service PO line {key}: {len(mine)} invoices (want {want})")
            elif mine and abs(float(mine[0]["billed_qty"]) - float(o["returned_qty"])) > EPS:
                bad(6, f"service PO line {key}: billed {mine[0]['billed_qty']} != returned {o['returned_qty']}")
        if abs(float(line["invoiced_qty"]) - sum(float(i["billed_qty"]) for i in mine)) > EPS:
            bad(6, f"PO line {key}: invoiced_qty {line['invoiced_qty']} != the invoices")
    for lot_no, lot in lots.items():
        mine = [i for i in invoices if i["lot_no"] == lot_no]
        value = float(lot["received_qty"]) * float(lot["unit_price_inr"])
        billed = sum(float(i["amount_inr"]) for i in mine)
        osp = (osp_of_lot.get(lot_no) or [None])[0]
        tol = TOL + (0.005 * float(osp["sent_qty"]) if osp else 0.0)
        if abs(billed - value) > tol:
            bad(6, f"{lot_no}: invoices {billed:,.2f} != lot price x qty {value:,.2f}")

    # rule 7
    locations = set(suppliers) | set(subs) | {STORES, LOSS_LOCATION}
    owners = set(suppliers) | {OWNER}
    for m in moves:
        if (m["move_type"] not in MOVE_TYPES or m["from_location"] not in locations or m["to_location"] not in locations
                or m["owner"] not in owners or m["owner_before"] not in owners or not m["document_no"]
                or m["qty"] is None or float(m["qty"]) <= 0 or m["moved_at"] is None):
            bad(7, f"{m['move_no']}: unknown owner, location, type, document or quantity")
    for o in osps.values():
        want = o["vendor_id"] if float(o["held_qty"]) > EPS else STORES
        if o["owner"] != OWNER or o["current_location"] != want or o["status"] not in ("Returned", "At vendor"):
            bad(7, f"{o['osp_no']}: owner {o['owner']} / location {o['current_location']} / status {o['status']} "
                   f"is not known or does not fit")

    # rule 8
    for g in grns.values():
        back = [m for m in moves if m["grn_no"] == g["grn_no"] and m["move_type"] == "Rejected - returned to supplier"]
        qty = sum(float(m["qty"]) for m in back)
        if abs(qty - float(g["rejected_qty"])) > EPS:
            bad(8, f"{g['grn_no']}: rejected {g['rejected_qty']} but {qty:g} returned to the supplier")
        if any(m["to_location"] != g["vendor_id"] or m["owner"] != g["vendor_id"] for m in back):
            bad(8, f"{g['grn_no']}: rejected pieces did not go back to the supplier {g['vendor_id']}")
        for i in iqc_of.get(g["grn_no"], []):
            if float(g["rejected_qty"]) > EPS and (i["disposition"] != "Returned to supplier" or not i["return_doc"]):
                bad(8, f"{i['inspection_no']}: a rejection without 'Returned to supplier' and its RTV document")

    # rule 9
    parts = {(p["supplier_id"], p["item_code"]): p for p in tables[SUPPLIER_PARTS_TABLE.name]}
    for key, line in lines.items():
        if line["po_no"] not in pos:
            bad(9, f"PO line {key}: order {line['po_no']} does not exist")
        if line["item_code"] not in items:
            bad(9, f"PO line {key}: item {line['item_code']} not in sim_items")
        if line["po_kind"] == "Material":
            if line["vendor_id"] not in suppliers:
                bad(9, f"PO line {key}: supplier {line['vendor_id']} not in sim_suppliers")
            part = parts.get((line["vendor_id"], line["item_code"]))
            if part is None or part["approval_status"] != "Approved" or part["approved_at"] > line["order_date"]:
                bad(9, f"PO line {key}: no supplier part approved before the order")
        elif line["vendor_id"] not in subs:
            bad(9, f"PO line {key}: subcontractor {line['vendor_id']} not in sim_subcontractors")
        if line["osp_no"] and line["osp_no"] not in osps:
            bad(9, f"PO line {key}: {line['osp_no']} does not exist")
    for row in tables[GRN_TABLE.name] + tables[MOVES_TABLE.name] + tables[INVOICES_TABLE.name]:
        if row["lot_no"] and row["lot_no"] not in lots:
            bad(9, f"lot {row['lot_no']} is not a supplier lot of sim_material_lots")
        if row["osp_no"] and row["osp_no"] not in osps:
            bad(9, f"{row['osp_no']} does not exist")
    for o in osps.values():
        if o["vendor_id"] not in subs or o["item_code"] not in items:
            bad(9, f"{o['osp_no']}: subcontractor or item does not exist")
    return problems


# ---------- reading and writing ----------

def _records(frame):
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _plain(rows, datetimes=(), dates=()):
    for row in rows:
        for c in datetimes:
            v = row.get(c)
            if v is not None and hasattr(v, "to_pydatetime"):
                row[c] = v.to_pydatetime()
        for c in dates:
            v = row.get(c)
            if isinstance(v, datetime):
                row[c] = v.date()
            elif v is not None and hasattr(v, "to_pydatetime"):
                row[c] = v.to_pydatetime().date()
    return rows


def read_inputs(engine):
    """{"lots", "items", "planning", "suppliers", "stock_date"} from ss_gold - read only."""
    have = set(read_frame(engine, "SELECT TABLE_NAME AS t FROM information_schema.TABLES "
                                  "WHERE TABLE_SCHEMA = :db", {"db": GOLD_DB})["t"])
    missing = [t for t in READS if t not in have]
    if missing:
        raise SystemExit(f"Tables missing ({', '.join(missing)}) - run ml/bom_demo.py and ml/production_demo.py first.")
    lots = _plain(_records(read_frame(engine, """
        SELECT lot_no, item_code, lot_kind, supplier_id, received_at, received_qty, unit_price_inr, supplier_batch,
               certificate_doc
        FROM sim_material_lots WHERE lot_kind = :kind""", {"kind": LOT_KIND})), datetimes=("received_at",))
    for lot in lots:
        lot["received_qty"] = float(lot["received_qty"])
        lot["unit_price_inr"] = float(lot["unit_price_inr"])
    items = _records(read_frame(engine, "SELECT * FROM sim_items"))
    planning = _records(read_frame(engine, "SELECT * FROM sim_item_planning"))
    suppliers = _records(read_frame(engine, "SELECT * FROM sim_suppliers"))
    stock_date = read_frame(engine, "SELECT MAX(report_date) AS d FROM fact_stock_ledger "
                                    "WHERE report_date <= CURDATE()")["d"].iloc[0]
    stock_date = stock_date.date() if isinstance(stock_date, datetime) else stock_date
    if hasattr(stock_date, "to_pydatetime"):
        stock_date = stock_date.to_pydatetime().date()
    return {"lots": lots, "items": items, "planning": planning, "suppliers": suppliers, "stock_date": stock_date}


def write_tables(tables, engine):
    """DROP + CREATE + INSERT of this command's own sim_* tables (TABLES), only inside ss_gold: every table name
    passes db.check_target first and the connection must really be on ss_gold. Nothing else is touched (not the
    lots, the BOM demo's tables or ml_run_log). Returns {table name: rows in the table}."""
    for table in TABLES:
        check_target(GOLD_DB, table.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLES[0].name)
        for table in TABLES:
            run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, table.create_sql())
            insert_rows(conn, table, tables[table.name])
        return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                for table in TABLES}


def run(dry_run=False, out=print):
    """Read ss_gold, build the dataset, check it and (unless dry_run) write it. Returns the tables."""
    started = clock.time()
    engine = gold_engine()
    try:
        inputs = read_inputs(engine)
        out(f"Read ss_gold: {len(inputs['lots'])} supplier lots of {len({lot['item_code'] for lot in inputs['lots']})} "
            f"bought items, stock date {inputs['stock_date']}; supply policy from {POLICY_SOURCE}")
        tables = build(inputs)
        for line in summary(tables, clock.time() - started):
            out(line)
        problems = verify(tables, inputs)
        if problems:
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The checks found {len(problems)} problem(s) - nothing written.")
        out("Checks: rules 0-9 hold (paths, receipts, outside processing, vendor stock, times, invoices, owners, "
            "rejections, keys).")
        if dry_run:
            out("--dry-run: checked, nothing written to MySQL. Rows: "
                + ", ".join(f"{t.name} {len(tables[t.name])}" for t in TABLES))
        else:
            counts = write_tables(tables, engine)
            out(f"Wrote into {GOLD_DB} (SYNTHETIC demonstration data): "
                + ", ".join(f"{k} {v}" for k, v in counts.items()))
        out(f"Run time {clock.time() - started:.1f} s")
        return tables
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Make the SYNTHETIC supply paths of bought material (sim_* tables in ss_gold).")
    parser.add_argument("--dry-run", action="store_true", help="build and check, write nothing into MySQL")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
