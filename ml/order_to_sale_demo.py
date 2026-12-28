"""order_to_sale_demo.py - the customer-order-to-sale chain of the products with simulated serials (16-Dec: the
trochoid pumps; 18-Dec: every sold product of every family), with the handoff gates between the roles: SYNTHETIC
records built on REAL sales orders, invoices and credit notes.

SS Manufacturing's real data has the customer side only: sales order lines (fact_sales_order_lines, with the PROMISED
delivery date) and invoice / credit note lines (fact_invoice_lines). It has no configuration check, no allocation of
pumps to orders, no packing, no shipment or delivery records, no returns handling, no maintenance work orders and no
capacity plan. This command makes those records for the finished pumps that have simulated serials (sim_serials of
ml/production_demo.py), as sim_* tables in ss_gold (the prefix says: simulated). Every row has synthetic = 'Y'. Real
rows are never copied or changed: the sim_ rows only REFERENCE real keys (sales_order_line_id, invoice_line_id,
invoice_number, customer_id) and use real dates and values as inputs. The design: docs_design/order_to_sale_model.md.

    venv\\Scripts\\python.exe ml\\order_to_sale_demo.py --dry-run     build and check, write nothing
    venv\\Scripts\\python.exe ml\\order_to_sale_demo.py               written into ss_gold
    docker compose --profile load run --rm --entrypoint python loader ml/order_to_sale_demo.py      (office Docker)
    ... order_to_sale_demo.py --work-orders-only      24-Dec: only sim_maintenance_work_orders (seconds), after a new
                                                      run_ml step maintenance when nothing else changed

It needs the BOM demo (sim_product_variants, sim_bom_headers), the production demo (sim_serials, sim_production_orders,
sim_operation_logs, sim_work_centres, ...) and the Machine Health demo (sim_machines, sim_machine_events,
sim_production_runs); the supply demo (sim_purchase_order_lines, sim_goods_receipts, ...) only for the example. It
reads them and never changes them. It writes ONLY its own 11 tables (TABLES) - dropped, created and filled again on
every run - and nothing into ml_run_log. Fixed seed: the same input gives exactly the same rows.

The chain (sim_process_handoffs holds it as data; each step names its tables, its gate and how the data proves it)
  customer order -> configuration -> released EBOM / MBOM -> material & capacity plan -> purchase / outside-processing
  / work orders -> receipts & inspections -> fabrication & assembly -> as-built -> final test & release -> finished
  stock -> allocation & packing -> shipment & delivery -> customer invoice -> returns / warranty feedback
  (+ a support loop: machine fault -> maintenance work order -> machine back to production)

verify() checks the rules (docs_design/order_to_sale_model.md, section 6) before anything is written; one problem
stops the run.
"""
import argparse
import bisect
import random
import re
import sys
import time as clock
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/order_to_sale_demo.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

SEED = 20261216
EXAMPLE_PRODUCT = "FG00849"
RELEASED = "Released"
NO_SERIAL = "From stock before the simulated records (no serial)"
SERIAL_KIND = "Released serial"
PASSED, BLOCKED = "Passed", "Blocked"
DELIVERED, IN_TRANSIT = "Delivered", "In transit"
NOT_APPROVED = ("Proposed", "Draft", "Rejected", "Withdrawn")
EPS = 1e-6
TOL = 0.011                      # money rounding tolerance, INR

PACK_START = time(9)             # packing starts 09:00 on the invoice day ...
PACK_WINDOW_MIN = 300            # ... within 5 hours, never before the last allocated pump was released
SHIP_DAYS = ((0, 0.6), (1, 0.3), (2, 0.1))   # shipped on the invoice day, or 1 - 2 days after it (weights)
DOMESTIC_TRANSIT = ((1, 0.25), (2, 0.3), (3, 0.25), (4, 0.12), (5, 0.08))  # road, days (weights)
EXPORT_TO_PORT = (2, 5)          # export: handed to the forwarder at the Indian port (FOB) 2 - 5 days after shipping
CARRIERS = ("Synthetic Road Carrier 01", "Synthetic Road Carrier 02", "Synthetic Road Carrier 03")
FORWARDER = "Synthetic Freight Forwarder 01"
AFFECTED_DAYS = 7                # production affected by a machine fault: operations on that machine in 7 days
AFFECTED_IDS_MAX = 20            # the WO lists at most 20 operation log ids (the counts cover all)
FULL_CREDIT_PCT = 90.0           # a credit of >= 90 % of the unit price = the units were credited in full
ECR_REPEAT = 2                   # a suspected item named in 2 quality claims within 180 days -> an ECR
ECR_WINDOW_DAYS = 180
COST_SHARE_OF_PRICE = 0.70       # calibrated cost of a pump = 70 % of its average real selling price (OTS-13)
CALIBRATION_TOL_PP = 0.5         # verify: per pump calibrated cost / covered revenue = 70 % within 0.5 points
FACTOR_FLAG = (0.2, 5.0)         # the summary names pumps whose factor is below 0.2 or above 5

# the words that make a credit note reason a quality claim, and the words of a commercial reason
QUALITY_WORDS = ("warranty", "defect", "damage", "leak", "fail", "noise", "vibration", "broken", "not working",
                 "quality", "complaint", "seized", "burnt", "burned", "insulation", "rejected")
COMMERCIAL_WORDS = ("return", "rate difference", "price", "discount", "excess", "short supply", "wrong item")
# quality claim reason word -> the as-built role suspected first (else the pump head; 18-Dec: the unit's
# subassembly - SUBASSEMBLY_ROLES - when it has no pump head)
SUSPECT_ROLE_WORDS = (
    (("motor", "burnt", "burned", "insulation", "electrical", "winding"), "Motor"),
    (("coupling", "misalign", "run-out", "runout"), "Coupling"),
    (("leak", "seal", "pressure", "flow", "noise", "vibration", "seized"), "Pump head"),
)

# synthetic spare parts per corrective action of sim_machine_events: (code, name, qty, price INR)
SPARE_PARTS = {
    "Tool replacement": (("SP-INS-01", "Turning / milling insert set (synthetic spare)", 1, 1800.0),),
    "Feed reduction": (("SP-INS-01", "Turning / milling insert set (synthetic spare)", 1, 1800.0),),
    "Drive service": (("SP-DRV-01", "Spindle drive fuse and contactor kit (synthetic spare)", 1, 2600.0),
                      ("SP-FLT-02", "Drive cabinet fan filter (synthetic spare)", 1, 450.0)),
    "Cooling service": (("SP-CLT-01", "Coolant filter element (synthetic spare)", 1, 900.0),
                        ("SP-CLT-02", "Coolant concentrate 5 L (synthetic spare)", 1, 1500.0)),
}
FAULT = "Fault flagged"
SUBASSEMBLY_ROLES = ("Pump head", "Pump end", "Pump module", "Rotating group")   # 18-Dec: the subassembly of each family

# ---------- the 12 roles and the handoffs ----------

ROLES = [   # code, name, what it owns, tables it owns
    ("SALES", "Sales / customer team",
     "Customer orders, promised dates, the order's configuration request, customer contact on delivery and claims",
     "fact_sales_order_lines, sim_order_configurations"),
    ("PRODENG", "Product engineering",
     "The design (EBOM), engineering changes and engineering change requests from field feedback",
     "sim_bom_headers, sim_ebom_lines, sim_engineering_changes, sim_field_feedback"),
    ("MFGENG", "Manufacturing engineering",
     "The production BOM (MBOM), routes, work instructions, allowed substitutes and substitute deviations",
     "sim_mbom_lines, sim_mbom_substitutes, sim_ebom_mbom_map, sim_routings, sim_routing_operations, sim_deviations"),
    ("PLANNING", "Planning",
     "Material and capacity plan, frozen order requirements, release of production orders",
     "sim_order_requirements, sim_capacity_plan, sim_production_orders, sim_item_planning, ml_reorder_plan"),
    ("PROCUREMENT", "Procurement",
     "Purchase orders, approved supplier parts, outside-processing orders at subcontractors, supplier invoices",
     "sim_purchase_orders, sim_purchase_order_lines, sim_supplier_parts, sim_suppliers, sim_subcontractors, "
     "sim_outside_process_orders, sim_supplier_invoices"),
    ("WAREHOUSE", "Warehouse",
     "Goods receipts, material lots, issues to production, finished stock, picking (allocation) and packing",
     "sim_goods_receipts, sim_material_lots, sim_material_issues, sim_vendor_stock_moves, sim_production_receipts, "
     "sim_serial_allocations"),
    ("PRODUCTION", "Production",
     "Fabrication and assembly operations, the as-built record of each pump, the production receipt",
     "sim_operation_logs, sim_serials, sim_as_built_lines"),
    ("MAINTENANCE", "Maintenance",
     "Machines, their faults and the maintenance work orders that bring them back",
     "sim_machines, sim_machine_events, sim_production_runs, sim_maintenance_work_orders"),
    ("QUALITY", "Quality",
     "Incoming inspection, inspection plans and results, non-conformances, concessions, instruments, the release "
     "gate of each pump, the quality review of claims",
     "sim_incoming_inspections, sim_inspection_plans, sim_inspection_results, sim_nonconformances, sim_instruments, "
     "sim_instrument_calibrations"),
    ("FINANCE", "Finance",
     "Customer invoices and credit notes, costs and margins, supplier invoice payment",
     "fact_invoice_lines, sim_order_margins, sim_cost_calibration"),
    ("LOGISTICS", "Logistics",
     "Carriers, shipments, packing lists on the truck, proof of delivery",
     "sim_shipments"),
    ("SERVICE", "Service",
     "Returns and warranty claims from customers, the link of a claim to its serial",
     "sim_returns_warranty"),
]
ROLE_NAMES = [r[1] for r in ROLES]

# the role texts the other generators write -> the role they belong to (where they are written)
ROLE_TEXT_MAP = {
    "Design engineer (synthetic)": ("Product engineering", "sim_bom_headers.approved_by (EBOM)"),
    "Engineering manager (synthetic)": ("Product engineering", "sim_engineering_changes.approved_by"),
    "Manufacturing engineer (synthetic)": ("Manufacturing engineering", "sim_bom_headers.approved_by (MBOM)"),
    "Production engineer (synthetic role)": ("Manufacturing engineering", "sim_deviations.approved_by (Substitute)"),
    "Quality manager (synthetic role)": ("Quality", "sim_deviations.approved_by (Concession)"),
    "Incoming quality inspector": ("Quality", "sim_incoming_inspections.inspector_role"),
    "Subcontractor receiving check (for SS Manufacturing)": (
        "Quality", "sim_incoming_inspections.inspector_role (done by the subcontractor for our Quality)"),
    "OPR-": ("Production", "sim_operation_logs.operator_code 'OPR-..' (operators)"),
    "QC-": ("Quality", "sim_operation_logs.operator_code 'QC-..' (inspectors)"),
}

# step, name, from, to, trigger, input tables, output tables, gate, gate check, next role, data basis, real-data gap
HANDOFFS = [
    (1, "Customer order -> configuration", "Sales / customer team", "Product engineering",
     "A customer order line for a pump is booked (real sales order line).",
     "fact_sales_order_lines, dim_products, sim_product_variants",
     "sim_order_configurations",
     "The pump is a known variant (series, frame, kW, voltage) and an APPROVED production BOM revision is effective "
     "on the order date.",
     "sim_order_configurations.gate_status = 'Passed' exactly when bom_revision names an MBOM with approval_status "
     "'Approved' and effective_from <= order_date <= effective_to (rule 2).",
     "Manufacturing engineering", "Real + simulated",
     "Real: order line, order date, promised date, quantity, price, customer. Missing: order acknowledgement, "
     "configuration options (voltage only inside the description), credit check."),
    (2, "Configuration -> released EBOM / MBOM", "Product engineering", "Manufacturing engineering",
     "The configured variant needs its design and production structure.",
     "sim_bom_headers, sim_ebom_lines, sim_engineering_changes",
     "sim_bom_headers, sim_mbom_lines, sim_ebom_mbom_map",
     "EBOM and MBOM revisions are approved before they are effective; a proposed revision is never used.",
     "sim_bom_headers.approval_status = 'Approved', approved_by a named role, approved_at <= effective_from; "
     "sim_production_orders.bom_id is such a revision (production demo rule 5 / 7).",
     "Planning", "Simulated", "Real: none - there is no BOM, drawing or change record in the data."),
    (3, "Released MBOM -> material & capacity plan", "Manufacturing engineering", "Planning",
     "A released production BOM and route exist for the item.",
     "sim_mbom_lines, sim_routings, sim_routing_operations, sim_work_centres, sim_item_planning",
     "sim_order_requirements, sim_capacity_plan",
     "Requirements are frozen from the MBOM at order release; planned load per work centre and month fits the "
     "available hours.",
     "sim_order_requirements = the MBOM lines (production demo rule 7); sim_capacity_plan.over_capacity = 'N' "
     "(planned_load_hours <= available_hours) (rule 3).",
     "Procurement", "Simulated",
     "Real: demand history (invoices) and the stock ledger. Missing: MRP run, capacity data, shift calendar."),
    (4, "Plan -> purchase / outside-processing / work orders", "Planning", "Procurement",
     "Requirements exceed free stock; a production order is released.",
     "sim_order_requirements, sim_item_planning, sim_supplier_parts",
     "sim_purchase_orders, sim_purchase_order_lines, sim_outside_process_orders, sim_production_orders",
     "Only approved supplier parts are ordered; a work order uses the approved BOM and route of its order date.",
     "sim_supplier_parts.approved_at <= sim_purchase_order_lines.order_date (supply demo rule 9); "
     "sim_production_orders.bom_id / routing_id effective on order_date (production demo rule 5).",
     "Warehouse", "Simulated", "Real: none - no purchase orders, subcontract orders or work orders exist."),
    (5, "Receipts & inspections", "Procurement", "Quality",
     "A supplier or subcontractor delivers.",
     "sim_purchase_order_lines, sim_outside_process_orders",
     "sim_goods_receipts, sim_incoming_inspections, sim_material_lots, sim_vendor_stock_moves",
     "Only the accepted quantity becomes a lot; rejected pieces go back to the supplier.",
     "sim_goods_receipts.accepted_qty = sim_material_lots.received_qty; rejected_qty has an RTV move "
     "(supply demo rules 2 and 8).",
     "Warehouse", "Simulated",
     "Real: receipts only as totals in fact_stock_ledger. Missing: lots, inspection, supplier, PO link."),
    (6, "Fabrication & assembly", "Warehouse", "Production",
     "Material is issued to a released production order.",
     "sim_material_lots, sim_order_requirements, sim_production_orders",
     "sim_material_issues, sim_operation_logs, sim_inspection_results, sim_nonconformances, sim_production_receipts",
     "Issues only from received lots on a requirement line; each operation's input = the good output before it; "
     "every NC has a disposition.",
     "Production demo rules 1 - 4 and 7 (material balance, lot balance, operation times, requirement lines).",
     "Production", "Real + simulated",
     "Real: MR issues and SI receipts per day as stock ledger totals (anchors: one order per real SI line). "
     "Missing: order link between issue and receipt, operations, times, scrap."),
    (7, "As-built", "Production", "Quality",
     "A pump is assembled at final assembly.",
     "sim_material_issues, sim_production_orders",
     "sim_serials, sim_as_built_lines, sim_deviations",
     "Each pump has every requirement line it reached; substitutes and concessions are approved.",
     "Production demo rules 8 - 9 (one serial per pump, as-built = issued, approved deviations).",
     "Quality", "Simulated", "Real: none - no serial numbers or as-built records."),
    (8, "Final test & release", "Quality", "Warehouse",
     "Run test, insulation check and final inspection of a pump are done.",
     "sim_inspection_results, sim_nonconformances, sim_serials",
     "sim_serials",
     "A pump is 'Released' only with a final Pass of every check, a passed pump head lot and no open NC of its order; "
     "otherwise 'Held'.",
     "sim_serials.status / released_at / release_note (production demo rule 10).",
     "Warehouse", "Simulated", "Real: none - no test or release records."),
    (9, "Finished stock", "Warehouse", "Sales / customer team",
     "A released pump is received into the finished-goods warehouse.",
     "sim_production_receipts, sim_serials",
     "sim_serials",
     "Only 'Released' serials are stock that can be sold; held and scrapped pumps never are.",
     "sim_serials.status = 'Released', location_code = the receipt warehouse; receipts = the real SI lines "
     "(production demo rule 6).",
     "Warehouse", "Real + simulated",
     "Real: SI receipt quantity and date per finished product. Missing: serial or lot of the finished stock."),
    (10, "Allocation & packing", "Sales / customer team", "Warehouse",
     "An invoice line of a pump is raised against the sales order (real invoice line).",
     "fact_invoice_lines, fact_sales_order_lines, sim_serials",
     "sim_serial_allocations, sim_shipments",
     "Released serials only, released on or before the invoice date, first released first allocated, never one "
     "serial twice; units without a released serial are recorded as stock from before the simulated records.",
     "Rule 4: serial status 'Released', released_at <= allocated_at and its date <= invoice_date; serial unique; "
     "invoiced net qty = serial units + no-serial units per invoice line.",
     "Logistics", "Real + simulated",
     "Real: invoice line, quantity, date, SO link. Missing: which unit (serial / lot) was shipped, packing list."),
    (11, "Shipment & delivery", "Warehouse", "Logistics",
     "The packed invoice is handed to a carrier.",
     "sim_serial_allocations, fact_sales_order_lines",
     "sim_shipments",
     "Only allocated units ship; shipped on the invoice day or up to 2 days after it; delivered after shipped, "
     "with a proof of delivery.",
     "Rule 5: shipment units = the invoice's allocations; invoice_date <= shipped_at <= invoice_date + 2 days; "
     "delivered_at > shipped_at and a POD document; on_time = delivered by the promised date.",
     "Finance", "Simulated",
     "Real: only the PROMISED date on the order and the invoice date. Missing: dispatch date, carrier, actual "
     "delivery date, proof of delivery."),
    (12, "Customer invoice", "Logistics", "Finance",
     "The goods leave with their tax invoice (real invoice).",
     "fact_invoice_lines, sim_shipments, sim_serial_allocations, sim_production_orders",
     "sim_cost_calibration, sim_order_margins",
     "Every invoice line belongs to one sales order line; margin = real revenue - calibrated cost of the shipped "
     "serials (simulated cost scaled to 70 % of the real price, OTS-13).",
     "Each invoice line links to one SO line by so_number + so_date + product; rule 9: margin_inr = "
     "covered_revenue_inr - calibrated_cost_inr (simulated cost of the allocated serials x the pump's factor of "
     "sim_cost_calibration).",
     "Service", "Real + simulated",
     "Real: invoice value before GST and freight, credit notes. Missing: actual product cost (cost is simulated)."),
    (13, "Returns / warranty feedback", "Service", "Quality",
     "A credit note is issued against an invoice of a pump (real credit note).",
     "fact_invoice_lines, sim_serial_allocations, sim_as_built_lines",
     "sim_returns_warranty, sim_field_feedback",
     "Credited units <= the units shipped to that customer on the original invoice; a quality claim gets a quality "
     "review, a repeated suspect item an engineering change request.",
     "Rule 6: returned qty per original invoice and product <= allocated qty, a serial returned once, same customer; "
     "rule 7: every quality claim with a serial has field feedback.",
     "Product engineering", "Real + simulated",
     "Real: credit note number, date, quantity, value, original invoice and a reason text that cannot tell a price "
     "correction from a physical return. Missing: return receipt, serial, failure description."),
    (14, "Support loop: machine fault -> maintenance work order", "Production", "Maintenance",
     "A machine raises a fault (simulated Machine Health event).",
     "sim_machine_events, sim_machines, sim_production_runs, sim_operation_logs",
     "sim_maintenance_work_orders",
     "The machine goes back to production only after the corrective action is done and recorded.",
     "Rule 8: finished_at > started_at, downtime = the minutes between; the production operations of the 7 days "
     "after are linked.",
     "Production", "Simulated", "Real: none - no maintenance records."),
]

ASSUMPTIONS = [
    {"id": "OTS-01", "area": "Data", "statement": "The real data has sales order lines, invoice lines and credit "
     "notes only. Configuration checks, allocations, packing, shipments, deliveries, returns handling, field "
     "feedback, maintenance work orders and the capacity plan are generated.",
     "source": "ss_gold has no such tables (checked 16-Dec-2026)", "approval_status": "Unverified"},
    {"id": "OTS-02", "area": "Scope", "statement": "In scope are the finished products that have simulated serials "
     "(the 77 trochoid pumps of the production demo); every real sales order line, invoice line and credit note "
     "line of those products is used, nothing else.", "source": "sim_serials", "approval_status": "Unverified"},
    {"id": "OTS-03", "area": "Roles", "statement": "The project has no departments, only staff users: the 12 roles "
     "are labels the records use; the role texts of the other generators map to them (ROLE_TEXT_MAP).",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "OTS-04", "area": "Configuration", "statement": "A pump's configuration is its catalogue variant "
     "(series, frame, suffix, kW, size from sim_product_variants; voltage and frequency from the description). "
     "The gate passes when an approved MBOM revision is effective on the real order date.",
     "source": "sim_product_variants, sim_bom_headers", "approval_status": "Unverified"},
    {"id": "OTS-05", "area": "Capacity", "statement": "Available hours = the work centre's hours per day x the "
     "working days Monday - Saturday of the month (no holiday calendar). Planned load = planned setup + run "
     "minutes of the operation logs, counted in the month their setup starts.",
     "source": "sim_work_centres, sim_operation_logs", "approval_status": "Unverified"},
    {"id": "OTS-06", "area": "Allocation", "statement": "Each real invoice line (document_type 'INVOICE', net "
     "quantity > 0) of an in-scope pump gets released serials first released first allocated, only serials released "
     "on or before the invoice date; held and scrapped pumps are never allocated; a serial is allocated once and "
     "never again (also not after a return). Units with no released serial left are recorded as stock from before "
     "the simulated records, with their quantity and no serial. Debit notes carry no goods and are left out.",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "OTS-07", "area": "Shipping", "statement": "One shipment per invoice with in-scope lines. Packed on the "
     "invoice day (from 09:00, never before the last allocated pump was released); shipped on the invoice day "
     "(60 %), 1 day (30 %) or 2 days (10 %) after it - a GST tax invoice is issued at or before the goods leave - "
     "but never after the stock date. Domestic road transit 1 - 5 days; an export is delivered when handed to the "
     "forwarder at the Indian port (FOB), 2 - 5 days after shipping. Sunday deliveries move to Monday. Carriers are "
     "fictional.", "source": "project assumption", "approval_status": "Unverified"},
    {"id": "OTS-08", "area": "Delivery", "statement": "A shipment not delivered by the end of the stock date is 'In "
     "transit' (no delivery time, no proof of delivery, no on-time result yet). On time = delivered on or before "
     "the earliest promised date of the invoice's sales order lines.",
     "source": "fact_sales_order_lines.delivery_date (promised)", "approval_status": "Unverified"},
    {"id": "OTS-09", "area": "Returns", "statement": "A real credit note line of an in-scope pump takes back the "
     "serials allocated to the same product on its original invoice, first shipped first returned, never one "
     "serial twice; units beyond them have no serial. Kind: a reason with a quality word = 'Warranty / quality "
     "claim'; a commercial reason ('return', 'rate difference', ...) credited at >= 90 % of the original unit "
     "price = 'Commercial return'; anything else 'Unclassified'. The real reason text 'Rate difference / return' "
     "cannot tell a price correction from a physical return.", "source": "fact_invoice_lines.issue_reason",
     "approval_status": "Unverified"},
    {"id": "OTS-10", "area": "Field feedback", "statement": "Only quality claims with a serial get field feedback: "
     "the suspected item is the as-built component of the role the reason points at (motor, coupling, else the "
     "pump head lot); the action is a quality review, or an engineering change request when the same item is "
     "suspected in 2 claims within 180 days. No claim is invented.", "source": "project assumption",
     "approval_status": "Unverified"},
    {"id": "OTS-11", "area": "Maintenance", "statement": "Each 'Fault flagged' event of the Machine Health demo is "
     "one maintenance work order: started at the fault, finished at the corrective action event of the same run; "
     "spare parts by action type are fictional with assumed prices; affected production = the operation logs on "
     "that machine's work centre that start within 7 days of the fault.",
     "source": "sim_machine_events; project assumption", "approval_status": "Unverified"},
    {"id": "OTS-12", "area": "Margin", "statement": "Revenue is REAL (net_taxable_value of the invoice line, before "
     "GST and freight). Cost is SIMULATED: per serial, its finished order's actual material cost plus the actual "
     "operation cost of every order of its tree, divided by the order's good units (as ml/production_demo.py "
     "works out the cost per pump). Units without a serial have no cost; the margin is on the revenue of the "
     "units with a cost (covered revenue). Credit notes are shown beside it, not netted.",
     "source": "fact_invoice_lines; sim_production_orders", "approval_status": "Unverified"},
    {"id": "OTS-13", "area": "Cost calibration", "statement": "The calibrated cost of a pump is 70 % of its average "
     "real selling price; a project assumption, not a real cost. Per pump, factor = 0.70 x the average real price of "
     "the units that have a serial cost / their average simulated cost per pump; calibrated cost = simulated cost x "
     "factor. The margin is on the calibrated cost; the simulated cost and margin stay beside it.",
     "source": "project assumption (chosen 16-Dec); prices from fact_invoice_lines", "approval_status": "Unverified"},
]

# ---------- the tables ----------

SYNTHETIC = ("synthetic", "CHAR(1) NOT NULL", "'Y' = this row was generated for the demonstration (simulated "
             "record, not real data of any company), always.")
SOURCE = ("source", "VARCHAR(200) NOT NULL", "Where the row comes from: the real row it is built on (by key), or "
          "the generator rule of ml/order_to_sale_demo.py that made it.")
MADE_BY = ("SYNTHETIC demonstration data made by ml/order_to_sale_demo.py (simulated order-to-sale records, not "
           "real data of any company); real rows are only referenced by their keys.")
QTY = "DECIMAL(15,3)"
MONEY = "DECIMAL(15,2)"
PCT = "DECIMAL(9,2)"

ROLES_TABLE = MlTable("sim_roles", (
    "SYNTHETIC roles of the order-to-sale chain: the 12 labels the records use (the project has no departments, "
    "only staff users). " + MADE_BY), [
    ("role_code", "VARCHAR(12) NOT NULL", "Role code, e.g. 'SALES', 'QUALITY'."),
    ("role_name", "VARCHAR(40) NOT NULL", "Role name, e.g. 'Sales / customer team', 'Product engineering'."),
    ("owns", "VARCHAR(300) NOT NULL", "What the role owns, in words."),
    ("owned_tables", "VARCHAR(400) NOT NULL", "The tables whose rows the role owns (comma separated)."),
    ("maps_from_role_texts", "VARCHAR(400)", "The role texts of the other generators that mean this role ('; ' "
     "separated, with where they are written); NULL when none."),
    ("valid_from", "DATE NOT NULL", "First date of the chain's data (the first in-scope order date) - event time."),
    SOURCE, SYNTHETIC,
], primary_key=["role_code"])

HANDOFFS_TABLE = MlTable("sim_process_handoffs", (
    "SYNTHETIC process handoffs of the order-to-sale chain: one row per handoff, with the role that hands over, "
    "the role that takes over, the records in and out (table names), the gate and how the data proves it. "
    + MADE_BY), [
    ("step_no", "SMALLINT NOT NULL", "Step number 1 ... 13 along the chain; 14 = the maintenance support loop."),
    ("step_name", "VARCHAR(80) NOT NULL", "The handoff, e.g. 'Allocation & packing'."),
    ("from_role", "VARCHAR(40) NOT NULL", "-> sim_roles.role_name that hands over."),
    ("to_role", "VARCHAR(40) NOT NULL", "-> sim_roles.role_name that takes over."),
    ("trigger_event", "VARCHAR(200) NOT NULL", "What starts the handoff."),
    ("input_records", "VARCHAR(300) NOT NULL", "Tables read at the handoff (comma separated, real or sim_)."),
    ("output_records", "VARCHAR(300) NOT NULL", "Tables written at the handoff (comma separated)."),
    ("gate", "VARCHAR(300) NOT NULL", "The approval / acceptance rule that must hold before the next role works."),
    ("gate_check", "VARCHAR(400) NOT NULL", "How the data proves the gate (columns and the rule of verify())."),
    ("next_role", "VARCHAR(40) NOT NULL", "-> sim_roles.role_name of the role after the taking-over one."),
    ("data_basis", "VARCHAR(20) NOT NULL", "'Real', 'Simulated' or 'Real + simulated': what the step's records are."),
    ("real_data_gap", "VARCHAR(300) NOT NULL", "What the real data has and lacks for this step."),
    ("valid_from", "DATE NOT NULL", "First date of the chain's data - event time."),
    SOURCE, SYNTHETIC,
], primary_key=["step_no"])

CONFIG_TABLE = MlTable("sim_order_configurations", (
    "SYNTHETIC configuration check of each REAL sales order line of an in-scope pump: the variant and the approved "
    "BOM revision effective on the order date (the gate). " + MADE_BY), [
    ("sales_order_line_id", "INT NOT NULL", "-> fact_sales_order_lines.sales_order_line_id (REAL line)."),
    ("so_number", "INT NOT NULL", "Real sales order number (restarts every financial year)."),
    ("so_financial_year", "CHAR(4) NOT NULL", "Financial year of the order date, e.g. '2526' (with so_number it names the order)."),
    ("order_date", "DATE NOT NULL", "Real order date - event time of the row."),
    ("promised_date", "DATE", "Real PROMISED delivery date of the line (fact_sales_order_lines.delivery_date)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("product_code", "VARCHAR(30) NOT NULL", "-> dim_products.product_code / sim_items.item_code: the pump."),
    ("so_line_status", "VARCHAR(20)", "Real status of the order line: 'Open', 'Closed' or 'Canceled'."),
    ("ordered_qty", QTY, "Real ordered quantity."),
    ("series", "VARCHAR(10)", "Variant series (sim_product_variants), e.g. 'PR'."),
    ("frame_no", "VARCHAR(10)", "Frame number, e.g. '123'."),
    ("suffix", "VARCHAR(10)", "Variant suffix, e.g. '2C'."),
    ("power_kw", "DECIMAL(8,3)", "Motor power, kW."),
    ("voltage", "VARCHAR(10)", "Supply voltage from the description, e.g. '415V'; NULL when not given."),
    ("frequency", "VARCHAR(10)", "Supply frequency from the description, e.g. '50Hz'; NULL when not given."),
    ("size_class", "VARCHAR(4)", "Size class S / M / L."),
    ("configuration", "VARCHAR(160) NOT NULL", "The configuration in words, e.g. 'PR-123-2C, 7.5 kW, 415V 50Hz, size L'."),
    ("ebom_revision", "VARCHAR(40)", "-> sim_bom_headers.bom_id of the approved EBOM effective on the order date; NULL if none."),
    ("bom_revision", "VARCHAR(40)", "-> sim_bom_headers.bom_id of the APPROVED MBOM effective on the order date; NULL if none (gate blocked)."),
    ("bom_approved_by", "VARCHAR(80)", "Who approved that MBOM revision (a synthetic role text)."),
    ("bom_approved_at", "DATE", "When that MBOM revision was approved."),
    ("gate_status", "VARCHAR(10) NOT NULL", "'Passed' (an approved MBOM is effective on the order date) or 'Blocked'."),
    ("gate_note", "VARCHAR(200) NOT NULL", "The gate result in words."),
    SOURCE, SYNTHETIC,
], primary_key=["sales_order_line_id"], indexes=["product_code", "so_number", "customer_id"])

CAPACITY_TABLE = MlTable("sim_capacity_plan", (
    "SYNTHETIC capacity plan per work centre and calendar month: planned load (planned setup + run minutes of the "
    "simulated operation logs) against the available hours (hours per day x working days Monday - Saturday). "
    + MADE_BY), [
    ("work_centre_code", "VARCHAR(12) NOT NULL", "-> sim_work_centres.work_centre_code."),
    ("month", "CHAR(7) NOT NULL", "Calendar month 'YYYY-MM'."),
    ("month_start", "DATE NOT NULL", "First day of the month - event time of the row."),
    ("month_end", "DATE NOT NULL", "Last day of the month."),
    ("working_days", "SMALLINT NOT NULL", "Monday - Saturday days in the month (no holiday calendar)."),
    ("hours_per_day", "DECIMAL(6,2) NOT NULL", "sim_work_centres.hours_per_day."),
    ("available_hours", "DECIMAL(10,2) NOT NULL", "hours_per_day x working_days."),
    ("operations", "INT NOT NULL", "Operation logs counted (setup start in the month)."),
    ("planned_load_min", "DECIMAL(12,2) NOT NULL", "Sum of planned_setup_min + planned_run_min of those logs."),
    ("planned_load_hours", "DECIMAL(10,2) NOT NULL", "planned_load_min / 60."),
    ("actual_load_hours", "DECIMAL(10,2) NOT NULL", "Sum of actual setup + run + downtime minutes / 60."),
    ("utilisation_pct", PCT, "planned_load_hours / available_hours x 100."),
    ("actual_utilisation_pct", PCT, "actual_load_hours / available_hours x 100."),
    ("over_capacity", "CHAR(1) NOT NULL", "'Y' when planned_load_hours > available_hours, else 'N'."),
    SOURCE, SYNTHETIC,
], primary_key=["work_centre_code", "month"])

ALLOCATIONS_TABLE = MlTable("sim_serial_allocations", (
    "SYNTHETIC allocation of released pumps (serials) to the REAL invoice lines of in-scope pumps: one row per "
    "serial, plus one row with the quantity that had no released serial. " + MADE_BY), [
    ("allocation_id", "VARCHAR(12) NOT NULL", "Allocation id 'ALC-000001' (invoice date, invoice, line, serial order)."),
    ("invoice_line_id", "INT NOT NULL", "-> fact_invoice_lines.invoice_line_id (REAL invoice line)."),
    ("invoice_number", "VARCHAR(30) NOT NULL", "Real invoice number."),
    ("invoice_date", "DATE NOT NULL", "Real invoice date."),
    ("so_number", "INT", "Real sales order number of the invoice line."),
    ("so_date", "DATE", "Real date of that sales order (with so_number it names the order)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump (product code)."),
    ("allocation_kind", "VARCHAR(60) NOT NULL", "'Released serial' or 'From stock before the simulated records (no serial)'."),
    ("serial_no", "VARCHAR(30)", "-> sim_serials.serial_no; NULL for the no-serial quantity."),
    ("qty", QTY, "1 for a serial; the units without a serial for the no-serial row."),
    ("serial_released_at", "DATETIME", "When the serial was released (sim_serials.released_at); NULL without a serial."),
    ("allocated_at", "DATETIME NOT NULL", "When the unit was picked and packed (= the shipment's packed_at) - event time."),
    ("shipment_no", "VARCHAR(12) NOT NULL", "-> sim_shipments.shipment_no."),
    SOURCE, SYNTHETIC,
], primary_key=["allocation_id"],
    indexes=["invoice_line_id", "serial_no", "invoice_number", "product_code", "customer_id",
             ("customer_id", "invoice_line_id", "serial_no", "shipment_no")])   # 28-Dec: the graph's customer cards

SHIPMENTS_TABLE = MlTable("sim_shipments", (
    "SYNTHETIC shipments: one per REAL invoice with in-scope pump lines - packing, carrier, dispatch, delivery and "
    "the on-time result against the real PROMISED date. " + MADE_BY), [
    ("shipment_no", "VARCHAR(12) NOT NULL", "Shipment number 'SHP-00001' (invoice date, then invoice number)."),
    ("invoice_number", "VARCHAR(30) NOT NULL", "Real invoice number."),
    ("invoice_date", "DATE NOT NULL", "Real invoice date."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("sale_type", "VARCHAR(10)", "Real sale type of the invoice: 'Domestic' or 'Export' (sets the transit rule)."),
    ("invoice_lines", "SMALLINT NOT NULL", "In-scope invoice lines in the shipment."),
    ("serial_units", "INT NOT NULL", "Units shipped with a serial."),
    ("no_serial_units", "INT NOT NULL", "Units shipped from stock before the simulated records (no serial)."),
    ("total_units", "INT NOT NULL", "serial_units + no_serial_units = the in-scope invoiced quantity."),
    ("packed_at", "DATETIME NOT NULL", "Packing done (on the invoice day, after the last allocated pump was released)."),
    ("shipped_at", "DATETIME NOT NULL", "Handed to the carrier: the invoice day or 1 - 2 days after - event time."),
    ("carrier", "VARCHAR(60) NOT NULL", "Fictional carrier or forwarder."),
    ("transport_mode", "VARCHAR(40) NOT NULL", "'Road' or 'Road to port (export, FOB)'."),
    ("packing_list_doc", "VARCHAR(12) NOT NULL", "Packing list 'PKL-00001' (same number as the shipment)."),
    ("delivery_proof_doc", "VARCHAR(12)", "Proof of delivery 'POD-00001'; NULL while in transit."),
    ("delivered_at", "DATETIME", "Delivered (export: handed to the forwarder at the port); NULL while in transit."),
    ("promised_date", "DATE", "Earliest REAL promised date of the shipment's sales order lines."),
    ("invoiced_by_promised", "CHAR(1)", "'Y' when the REAL invoice date is on or before the promised date (real fact)."),
    ("on_time", "CHAR(1)", "'Y' delivered on or before the promised date, 'N' later; NULL while in transit."),
    ("days_late", "SMALLINT", "Days delivered after the promised date (0 when on time); NULL while in transit."),
    ("status", "VARCHAR(12) NOT NULL", "'Delivered' or 'In transit' (not delivered by the end of the stock date)."),
    SOURCE, SYNTHETIC,
], primary_key=["shipment_no"], indexes=["invoice_number", "customer_id"])

RETURNS_TABLE = MlTable("sim_returns_warranty", (
    "SYNTHETIC returns and warranty claims derived ONLY from REAL credit notes of in-scope pumps: one row per "
    "serial taken back, plus one row with the quantity that has no serial. No claim is invented. " + MADE_BY), [
    ("return_id", "VARCHAR(12) NOT NULL", "Return id 'RET-00001' (note date, note, serial order)."),
    ("credit_note_line_id", "INT NOT NULL", "-> fact_invoice_lines.invoice_line_id of the REAL credit note line."),
    ("note_number", "VARCHAR(30) NOT NULL", "Real credit note number."),
    ("note_date", "DATE NOT NULL", "Real credit note date - event time of the row."),
    ("original_invoice_number", "VARCHAR(30) NOT NULL", "Real invoice the note corrects."),
    ("original_invoice_line_id", "INT", "-> fact_invoice_lines.invoice_line_id of the original line of the same product; NULL if not found."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump."),
    ("serial_no", "VARCHAR(30)", "-> sim_serials.serial_no taken back; NULL for units without a serial."),
    ("qty", QTY, "1 for a serial; the units without a serial for the no-serial row."),
    ("shipment_no", "VARCHAR(12)", "-> sim_shipments.shipment_no of the original invoice."),
    ("reason", "VARCHAR(255)", "The real reason text of the note (issue_reason)."),
    ("credit_share_of_price_pct", PCT, "Credit per unit / the original line's unit value x 100 (evidence for the kind)."),
    ("kind", "VARCHAR(30) NOT NULL", "'Commercial return', 'Warranty / quality claim' or 'Unclassified' (rule OTS-09)."),
    ("kind_rule", "VARCHAR(200) NOT NULL", "Why this kind, in words."),
    ("link_basis", "VARCHAR(160) NOT NULL", "How the unit was linked to a serial (or why it has none)."),
    SOURCE, SYNTHETIC,
], primary_key=["return_id"], indexes=["credit_note_line_id", "serial_no", "original_invoice_number"])

FEEDBACK_TABLE = MlTable("sim_field_feedback", (
    "SYNTHETIC field feedback of quality claims: claim -> serial -> as-built lots -> suspected item -> action "
    "(quality review or engineering change request). Only from real credit notes classified as quality claims. "
    + MADE_BY), [
    ("feedback_no", "VARCHAR(12) NOT NULL", "Feedback number 'FFB-00001'."),
    ("return_id", "VARCHAR(12) NOT NULL", "-> sim_returns_warranty.return_id."),
    ("serial_no", "VARCHAR(30) NOT NULL", "-> sim_serials.serial_no."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump."),
    ("order_no", "VARCHAR(30) NOT NULL", "-> sim_production_orders.order_no that built the pump."),
    ("as_built_lots", "VARCHAR(600) NOT NULL", "Lots of the pump's as-built lines ('; ' separated)."),
    ("suspected_role", "VARCHAR(30) NOT NULL", "As-built role suspected: 'Motor', 'Coupling' or 'Pump head'."),
    ("suspected_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code of that as-built line."),
    ("suspected_lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no of that line."),
    ("suspected_component_serial", "VARCHAR(40)", "Motor serial when the motor is suspected; else NULL."),
    ("suspicion_rule", "VARCHAR(200) NOT NULL", "Why that item, in words."),
    ("action", "VARCHAR(60) NOT NULL", "'Quality review' or 'Engineering change request ECR-0001'."),
    ("ecr_no", "VARCHAR(10)", "Engineering change request 'ECR-0001'; NULL for a quality review."),
    ("raised_at", "DATE NOT NULL", "Day the feedback was raised (the credit note date) - event time."),
    SOURCE, SYNTHETIC,
], primary_key=["feedback_no"], indexes=["serial_no", "return_id"])

MWO_TABLE = MlTable("sim_maintenance_work_orders", (
    "SYNTHETIC maintenance work orders: one per 'Fault flagged' event of the Machine Health demo, with the "
    "corrective action, downtime, spare parts and the production operations of the 7 days after the fault on that "
    "machine. " + MADE_BY), [
    ("wo_no", "VARCHAR(10) NOT NULL", "Work order number 'MWO-00001' (fault time order)."),
    ("machine_id", "VARCHAR(8) NOT NULL", "-> sim_machines.machine_id."),
    ("machine_name", "VARCHAR(60) NOT NULL", "Machine name."),
    ("work_centre_code", "VARCHAR(12)", "-> sim_work_centres.work_centre_code of the machine; NULL when no production route uses it."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id (Machine Health run) the fault happened in."),
    ("run_product_code", "VARCHAR(30)", "Product of that run (sim_production_runs.product_code)."),
    ("fault_event_id", "INT NOT NULL", "-> sim_machine_events.event_id of the fault."),
    ("fault", "VARCHAR(160) NOT NULL", "The fault (the event's outcome text)."),
    ("action_event_id", "INT", "-> sim_machine_events.event_id of the corrective action; NULL if none recorded."),
    ("action", "VARCHAR(40) NOT NULL", "Corrective action (event type), e.g. 'Tool replacement'."),
    ("action_outcome", "VARCHAR(160)", "The action's outcome text."),
    ("started_at", "DATETIME NOT NULL", "Work order start = the fault time - event time."),
    ("finished_at", "DATETIME NOT NULL", "Machine back to production = the action event time."),
    ("downtime_min", "INT NOT NULL", "Minutes from started_at to finished_at."),
    ("spare_parts_used", "VARCHAR(300)", "Fictional spare parts used ('code name x qty; ...'); NULL when none."),
    ("spare_parts_cost_inr", MONEY, "Spare parts cost at assumed prices, INR."),
    ("affected_window_end", "DATETIME NOT NULL", "started_at + 7 days: the end of the affected-production window."),
    ("affected_operations", "INT NOT NULL", "Operation logs on the machine's work centre starting in the window."),
    ("affected_orders", "INT NOT NULL", "Production orders of those logs."),
    ("affected_good_qty", QTY, "Good units of those logs."),
    ("affected_scrap_qty", QTY, "Scrapped units of those logs."),
    ("affected_downtime_min", "INT NOT NULL", "Downtime minutes recorded on those logs."),
    ("affected_log_ids", "VARCHAR(400)", "The first 20 operation log ids ('; ' separated); NULL when none."),
    ("production_note", "VARCHAR(160) NOT NULL", "Whether the machine is used by the production routes."),
    SOURCE, SYNTHETIC,
], primary_key=["wo_no"], indexes=["machine_id", "run_id"])

CALIBRATION_TABLE = MlTable("sim_cost_calibration", (
    "SYNTHETIC cost calibration per in-scope pump: the simulated cost per pump of the production records is scaled "
    "so that the CALIBRATED cost is 70 % (COST_SHARE_OF_PRICE, assumption OTS-13) of the pump's average REAL selling "
    "price. A project assumption, not a real cost. " + MADE_BY), [
    ("product_code", "VARCHAR(30) NOT NULL", "The pump (product code)."),
    ("invoiced_units", QTY, "REAL net units of the positive sale lines (document_type 'INVOICE') in the data."),
    ("avg_real_price_inr", MONEY, "REAL average selling price: SUM(net_taxable_value) / SUM(net_quantity) of those "
     "lines, INR before GST and freight; NULL without sales."),
    ("costed_units", "INT NOT NULL", "Invoiced units that have an allocated serial (and so a simulated cost)."),
    ("costed_avg_price_inr", MONEY, "REAL average price of the costed units (their covered revenue / costed_units) - "
     "the price the factor is taken from, so the calibrated cost is exactly 70 % of the revenue it is compared with."),
    ("simulated_cost_per_unit_inr", MONEY, "SIMULATED average cost per pump: the allocated serials' cost per pump "
     "(order material + tree operations / good units), weighted by the serial units."),
    ("target_share", "DECIMAL(5,4) NOT NULL", "Calibrated cost as a share of the real price: 0.70 (OTS-13)."),
    ("calibration_factor", "DECIMAL(14,6)", "target_share x costed_avg_price_inr / simulated_cost_per_unit_inr; NULL "
     "when the pump has no costed unit (see note)."),
    ("calibrated_cost_per_unit_inr", MONEY, "CALIBRATED cost per pump = simulated_cost_per_unit_inr x calibration_factor; "
     "NULL without a factor."),
    ("note", "VARCHAR(200) NOT NULL", "The calibration in words, or why there is no factor."),
    ("calibrated_on", "DATE NOT NULL", "The stock date the calibration is made on - event time of the row."),
    SOURCE, SYNTHETIC,
], primary_key=["product_code"])

MARGINS_TABLE = MlTable("sim_order_margins", (
    "Order margin per REAL invoice line of an in-scope pump: REVENUE IS REAL (net_taxable_value); the margin is on "
    "the CALIBRATED cost (simulated cost x the pump's factor of sim_cost_calibration, 70 % of the average real price "
    "- an assumption, not a real cost); the uncalibrated SIMULATED cost and margin are kept beside it. " + MADE_BY), [
    ("invoice_line_id", "INT NOT NULL", "-> fact_invoice_lines.invoice_line_id (REAL line)."),
    ("invoice_number", "VARCHAR(30) NOT NULL", "Real invoice number."),
    ("invoice_date", "DATE NOT NULL", "Real invoice date - event time."),
    ("shipment_no", "VARCHAR(12) NOT NULL", "-> sim_shipments.shipment_no."),
    ("so_number", "INT", "Real sales order number."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump."),
    ("qty", QTY, "Real invoiced net quantity."),
    ("serial_units", "INT NOT NULL", "Units with an allocated serial (and so a simulated cost)."),
    ("no_serial_units", "INT NOT NULL", "Units without a serial (no cost)."),
    ("revenue_inr", MONEY, "REAL revenue: the invoice line's net_taxable_value (before GST and freight)."),
    ("covered_revenue_inr", MONEY, "revenue_inr x serial_units / qty: the revenue of the units that have a cost."),
    ("simulated_cost_inr", MONEY, "SIMULATED (uncalibrated) cost of the allocated serials (cost per pump of each "
     "serial's order: material + tree operations / good units)."),
    ("calibration_factor", "DECIMAL(14,6)", "-> sim_cost_calibration.calibration_factor of the pump; NULL when none."),
    ("calibrated_cost_inr", MONEY, "CALIBRATED cost = simulated_cost_inr x calibration_factor (an assumption: 70 % "
     "of the average real price, OTS-13); 0 when no unit has a cost."),
    ("margin_inr", MONEY, "covered_revenue_inr - calibrated_cost_inr (REAL revenue - CALIBRATED cost)."),
    ("margin_pct", PCT, "margin_inr / covered_revenue_inr x 100; NULL when no unit has a cost."),
    ("simulated_margin_inr", MONEY, "covered_revenue_inr - simulated_cost_inr (uncalibrated, for transparency)."),
    ("simulated_margin_pct", PCT, "simulated_margin_inr / covered_revenue_inr x 100; NULL when no unit has a cost."),
    ("cost_coverage_pct", PCT, "serial_units / qty x 100."),
    ("credit_notes_inr", MONEY, "REAL credit notes on this invoice and product (negative), shown beside, not netted."),
    ("revenue_basis", "VARCHAR(80) NOT NULL", "'REAL: fact_invoice_lines.net_taxable_value (before GST and freight)'."),
    ("cost_basis", "VARCHAR(160) NOT NULL", "'CALIBRATED: ...' - how the cost was worked out."),
    SOURCE, SYNTHETIC,
], primary_key=["invoice_line_id"], indexes=["product_code", "invoice_number", "customer_id"])

TABLES = [ROLES_TABLE, HANDOFFS_TABLE, CONFIG_TABLE, CAPACITY_TABLE, ALLOCATIONS_TABLE, SHIPMENTS_TABLE,
          RETURNS_TABLE, FEEDBACK_TABLE, MWO_TABLE, CALIBRATION_TABLE, MARGINS_TABLE]
EVENT_TIME = {"sim_roles": "valid_from", "sim_process_handoffs": "valid_from",
              "sim_order_configurations": "order_date", "sim_capacity_plan": "month_start",
              "sim_serial_allocations": "allocated_at", "sim_shipments": "shipped_at",
              "sim_returns_warranty": "note_date", "sim_field_feedback": "raised_at",
              "sim_maintenance_work_orders": "started_at", "sim_cost_calibration": "calibrated_on",
              "sim_order_margins": "invoice_date"}
READS = ("sim_serials", "sim_production_orders", "sim_operation_logs", "sim_work_centres", "sim_product_variants",
         "sim_bom_headers", "sim_machines", "sim_machine_events", "sim_production_runs")
REAL_READS = ("fact_sales_order_lines", "fact_invoice_lines", "dim_products")


def table_definitions():
    """The definitions of this command's tables for documentation:
    [{"name", "comment", "columns": [(name, MySQL type, comment)], "primary_key", "event_time"}]."""
    return [{"name": t.name, "comment": t.comment, "columns": list(t.columns), "primary_key": list(t.primary_key),
             "event_time": EVENT_TIME[t.name]} for t in TABLES]


# ---------- small helpers ----------

def _rng(*key):
    """A random generator that depends only on SEED and the key: the same numbers on every run."""
    return random.Random(f"{SEED}:" + ":".join(str(k) for k in key))


def _weighted(rng, pairs):
    x, total = rng.random(), 0.0
    for value, weight in pairs:
        total += weight
        if x < total:
            return value
    return pairs[-1][0]


def _num(value):
    return 0.0 if value is None else float(value)


def _pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else None


def _day(value):
    return value.date() if isinstance(value, datetime) else value


def _end_of(day):
    return datetime.combine(day, time(23, 59, 59))


def _monday_if_sunday(moment):
    while moment.weekday() == 6:
        moment = datetime.combine(moment.date() + timedelta(days=1), time(10))
    return moment


def financial_year(day):
    """'2526' for 1-Apr-2025 ... 31-Mar-2026 (the format of dim_calendar.financial_year)."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def working_days(year, month):
    """Monday - Saturday days of the month."""
    return sum(1 for d in range(1, monthrange(year, month)[1] + 1) if date(year, month, d).weekday() != 6)


def _split_tables(value):
    return [t.strip() for t in value.split(",") if t.strip()]


def voltage_of(description):
    """('415V', '50Hz') from '... 7.5kW (415V 50Hz)'; (None, None) when the description has none."""
    found = re.search(r"\((\d+)\s*V\s+(\d+)\s*Hz\)", description or "")
    return (f"{found.group(1)}V", f"{found.group(2)}Hz") if found else (None, None)


def approved_revision(boms, product, bom_type, on_day):
    """The APPROVED revision of a product's BOM (EBOM / MBOM) effective on a day: approval_status 'Approved'
    (or, without that column, a status that is not a proposal), effective_from <= day <= effective_to; the latest
    effective one when two overlap. None when there is none."""
    best = None
    for b in boms:
        if b["parent_item_code"] != product or b["bom_type"] != bom_type:
            continue
        approval = b.get("approval_status")
        ok = approval == "Approved" if approval is not None else b.get("status") not in NOT_APPROVED
        if not ok or b.get("status") in NOT_APPROVED:
            continue
        start, end = _day(b["effective_from"]), _day(b.get("effective_to"))
        if start is None or start > on_day or (end is not None and end < on_day):
            continue
        if best is None or start > _day(best["effective_from"]):
            best = b
    return best


def classify_reason(reason, credit_share_pct):
    """(kind, rule text) of a credit note line from its reason text and its credit share of the unit price."""
    words = (reason or "").lower()
    hit = next((w for w in QUALITY_WORDS if w in words), None)
    if hit:
        return "Warranty / quality claim", f"the reason names a quality problem ('{hit}')"
    commercial = next((w for w in COMMERCIAL_WORDS if w in words), None)
    if commercial and credit_share_pct is not None and credit_share_pct >= FULL_CREDIT_PCT:
        return "Commercial return", (f"commercial reason ('{commercial}'), no quality word, units credited at "
                                     f"{credit_share_pct:.0f} % (>= {FULL_CREDIT_PCT:.0f} %) of the unit price")
    if commercial:
        share = "unknown" if credit_share_pct is None else f"{credit_share_pct:.0f} %"
        return "Unclassified", (f"commercial reason ('{commercial}') credited at {share} of the unit price: a price "
                                f"correction or a part return - the text cannot tell")
    return "Unclassified", "the reason text names neither a quality problem nor a commercial reason"


def suspected_role(reason):
    words = (reason or "").lower()
    for keys, role in SUSPECT_ROLE_WORDS:
        hit = next((k for k in keys if k in words), None)
        if hit:
            return role, f"the reason names '{hit}' -> the {role.lower()} of the as-built"
    return "Pump head", "no component named in the reason -> the pump head lot (the made part of the pump)"


def serial_costs(orders):
    """{finished order_no: cost per good pump}: the order's actual material + the actual operation cost of every
    order of its tree (top_order_no), divided by its good units - the same as ml/production_demo.py."""
    ops = {}
    for o in orders:
        top = o.get("top_order_no") or o["order_no"]
        ops[top] = ops.get(top, 0.0) + _num(o.get("actual_operation_cost_inr"))
    out = {}
    for o in orders:
        if o.get("order_level") == "Finished product" and _num(o.get("good_qty")) > 0:
            out[o["order_no"]] = round((_num(o.get("actual_material_cost_inr")) + ops.get(o["order_no"], 0.0))
                                       / float(o["good_qty"]), 2)
    return out


# ---------- the build ----------

def _roles_and_handoffs(valid_from):
    texts_of = {}
    for role_text, (role, where) in ROLE_TEXT_MAP.items():
        texts_of.setdefault(role, []).append(f"'{role_text}' ({where})")
    roles = [{"role_code": code, "role_name": name, "owns": owns, "owned_tables": tables,
              "maps_from_role_texts": "; ".join(texts_of.get(name, [])) or None, "valid_from": valid_from,
              "source": "order_to_sale_demo: ROLES (project assumption OTS-03)", "synthetic": "Y"}
             for code, name, owns, tables in ROLES]
    handoffs = [{"step_no": s, "step_name": name, "from_role": a, "to_role": b, "trigger_event": trig,
                 "input_records": ins, "output_records": outs, "gate": gate, "gate_check": check, "next_role": nxt,
                 "data_basis": basis, "real_data_gap": gap, "valid_from": valid_from,
                 "source": "order_to_sale_demo: HANDOFFS", "synthetic": "Y"}
                for s, name, a, b, trig, ins, outs, gate, check, nxt, basis, gap in HANDOFFS]
    return roles, handoffs


def _configurations(so_lines, variants, boms, descriptions):
    rows = []
    for s in sorted(so_lines, key=lambda s: s["sales_order_line_id"]):
        code = s["product_code"]
        v = variants.get(code, {})
        volt, freq = voltage_of(s.get("item_description") or descriptions.get(code) or v.get("product_description"))
        frame = v.get("frame_no")
        frame = None if frame is None else str(int(frame)) if isinstance(frame, float) else str(frame)
        kw = None if v.get("power_kw") is None else float(v["power_kw"])
        parts = [f"{v.get('series')}-{frame}-{v.get('suffix')}" if v else code]
        if kw is not None:
            parts.append(f"{kw:g} kW")
        if volt:
            parts.append(f"{volt} {freq}")
        if v.get("size_class"):
            parts.append(f"size {v['size_class']}")
        mbom = approved_revision(boms, code, "MBOM", s["order_date"])
        ebom = approved_revision(boms, code, "EBOM", s["order_date"])
        if mbom is not None:
            status = PASSED
            note = (f"approved MBOM {mbom['bom_id']} effective {_day(mbom['effective_from'])} - "
                    f"{_day(mbom.get('effective_to')) or 'open'} covers the order date")
        else:
            status = BLOCKED
            note = "no approved MBOM revision is effective on the order date - the order cannot be planned"
        rows.append({
            "sales_order_line_id": s["sales_order_line_id"], "so_number": s["so_number"],
            "so_financial_year": financial_year(s["order_date"]), "order_date": s["order_date"],
            "promised_date": s.get("delivery_date"), "customer_id": s["customer_id"], "product_code": code,
            "so_line_status": s.get("status"), "ordered_qty": _num(s.get("quantity")),
            "series": v.get("series"), "frame_no": frame, "suffix": v.get("suffix"), "power_kw": kw,
            "voltage": volt, "frequency": freq, "size_class": v.get("size_class"),
            "configuration": ", ".join(parts)[:160],
            "ebom_revision": ebom["bom_id"] if ebom else None, "bom_revision": mbom["bom_id"] if mbom else None,
            "bom_approved_by": mbom.get("approved_by") if mbom else None,
            "bom_approved_at": _day(mbom.get("approved_at")) if mbom else None,
            "gate_status": status, "gate_note": note,
            "source": f"order_to_sale_demo: real sales order line {s['sales_order_line_id']}", "synthetic": "Y"})
    return rows


def op_load(op_logs):
    """[{work_centre_code, year, month, operations, planned_min, actual_min}] of operation logs (18-Dec: read_inputs
    gets the same grouped by MySQL, not the 700,000 logs)."""
    load = {}
    for log in op_logs:
        start = log["setup_start"] or log.get("run_start")
        cell = load.setdefault((log["work_centre_code"], start.year, start.month), [0, 0.0, 0.0])
        cell[0] += 1
        cell[1] += _num(log.get("planned_setup_min")) + _num(log.get("planned_run_min"))
        cell[2] += _num(log.get("actual_setup_min")) + _num(log.get("actual_run_min")) + _num(log.get("downtime_min"))
    return [{"work_centre_code": k[0], "year": k[1], "month": k[2], "operations": v[0], "planned_min": v[1],
             "actual_min": v[2]} for k, v in sorted(load.items())]


def _capacity(op_logs, work_centres, grouped=None):
    centres = {w["work_centre_code"]: w for w in work_centres}
    load = {}
    months = set()
    for g in (grouped if grouped is not None else op_load(op_logs)):
        key = (g["work_centre_code"], int(g["year"]), int(g["month"]))
        months.add(key[1:])
        load[key] = (int(g["operations"]), _num(g["planned_min"]), _num(g["actual_min"]))
    if not months:
        return []
    first, last = min(months), max(months)
    span = []
    y, m = first
    while (y, m) <= last:
        span.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    rows = []
    for code in sorted(centres):
        per_day = float(centres[code].get("hours_per_day") or 0)
        for y, m in span:
            n, planned_min, actual_min = load.get((code, y, m), (0, 0.0, 0.0))
            days = working_days(y, m)
            available = round(per_day * days, 2)
            planned_h, actual_h = round(planned_min / 60.0, 2), round(actual_min / 60.0, 2)
            rows.append({"work_centre_code": code, "month": f"{y:04d}-{m:02d}", "month_start": date(y, m, 1),
                         "month_end": date(y, m, monthrange(y, m)[1]), "working_days": days,
                         "hours_per_day": per_day, "available_hours": available, "operations": n,
                         "planned_load_min": round(planned_min, 2), "planned_load_hours": planned_h,
                         "actual_load_hours": actual_h, "utilisation_pct": _pct(planned_h, available),
                         "actual_utilisation_pct": _pct(actual_h, available),
                         "over_capacity": "Y" if planned_h > available + EPS else "N",
                         "source": "order_to_sale_demo: sim_operation_logs planned minutes / sim_work_centres hours",
                         "synthetic": "Y"})
    return rows


def _allocate(invoice_lines, serials):
    """FIFO allocation: [(line, [serial rows], no-serial qty)] in invoice order."""
    pool = {}
    for s in serials:
        if s.get("status") == RELEASED and s.get("released_at") is not None:
            pool.setdefault(s["item_code"], []).append(s)
    for code in pool:
        pool[code].sort(key=lambda s: (s["released_at"], s["serial_no"]))
    nxt = {code: 0 for code in pool}
    out = []
    for line in invoice_lines:
        code = line["product_code"]
        qty = int(round(_num(line["net_quantity"])))
        mine, i, got = pool.get(code, []), nxt.get(code, 0), []
        while len(got) < qty and i < len(mine) and mine[i]["released_at"].date() <= line["invoice_date"]:
            got.append(mine[i])
            i += 1
        nxt[code] = i
        out.append((line, got, qty - len(got)))
    return out


def _shipments(allocated, so_of_line, stock_date):
    """{invoice_number: shipment dict} from the allocated lines."""
    by_invoice = {}
    for line, got, rest in allocated:
        by_invoice.setdefault(line["invoice_number"], []).append((line, got, rest))
    order = sorted(by_invoice, key=lambda inv: (by_invoice[inv][0][0]["invoice_date"], inv))
    stock_end = _end_of(stock_date)
    out = {}
    for n, inv in enumerate(order, 1):
        members = by_invoice[inv]
        first = members[0][0]
        day = first["invoice_date"]
        rng = _rng("ship", inv)
        packed = datetime.combine(day, PACK_START) + timedelta(minutes=rng.randint(0, PACK_WINDOW_MIN))
        releases = [s["released_at"] for _, got, _ in members for s in got]
        if releases and max(releases) + timedelta(minutes=20) > packed:
            packed = max(releases) + timedelta(minutes=20)
            if packed.date() > day:
                packed = max(releases) + timedelta(minutes=1)
        k = min(_weighted(rng, SHIP_DAYS), max(0, (stock_date - day).days))
        shipped = datetime.combine(day + timedelta(days=k), time(10)) + timedelta(minutes=rng.randint(0, 420))
        if shipped <= packed:
            shipped = packed + timedelta(minutes=rng.randint(30, 120))
            if shipped.date() > day + timedelta(days=2) or shipped > stock_end:
                shipped = packed + timedelta(minutes=1)
        export = (first.get("sale_type") or "").lower() == "export"
        if export:
            days, carrier, mode = rng.randint(*EXPORT_TO_PORT), FORWARDER, "Road to port (export, FOB)"
        else:
            days, carrier, mode = _weighted(rng, DOMESTIC_TRANSIT), rng.choice(CARRIERS), "Road"
        delivered = _monday_if_sunday(datetime.combine(shipped.date() + timedelta(days=days), time(10))
                                      + timedelta(minutes=rng.randint(0, 480)))
        if delivered <= shipped:
            delivered = shipped + timedelta(hours=4)
        promised = [so_of_line[line["invoice_line_id"]].get("delivery_date") for line, _, _ in members
                    if so_of_line.get(line["invoice_line_id"])]
        promised = min((p for p in promised if p is not None), default=None)
        in_transit = delivered > stock_end
        serial_units = sum(len(got) for _, got, _ in members)
        no_serial = sum(rest for _, _, rest in members)
        out[inv] = {
            "shipment_no": f"SHP-{n:05d}", "invoice_number": inv, "invoice_date": day,
            "customer_id": first["customer_id"], "sale_type": first.get("sale_type"), "invoice_lines": len(members),
            "serial_units": serial_units, "no_serial_units": no_serial, "total_units": serial_units + no_serial,
            "packed_at": packed, "shipped_at": shipped, "carrier": carrier, "transport_mode": mode,
            "packing_list_doc": f"PKL-{n:05d}", "delivery_proof_doc": None if in_transit else f"POD-{n:05d}",
            "delivered_at": None if in_transit else delivered, "promised_date": promised,
            "invoiced_by_promised": None if promised is None else ("Y" if day <= promised else "N"),
            "on_time": None if in_transit or promised is None else ("Y" if delivered.date() <= promised else "N"),
            "days_late": None if in_transit or promised is None else max(0, (delivered.date() - promised).days),
            "status": IN_TRANSIT if in_transit else DELIVERED,
            "source": f"order_to_sale_demo: real invoice {inv} (rule OTS-07)", "synthetic": "Y"}
    return out


def _returns(notes, originals_of, alloc_rows, shipments):
    """Return rows from the real credit note lines; serials taken first shipped first returned."""
    serials_of_line = {}
    for a in alloc_rows:
        if a["serial_no"]:
            serials_of_line.setdefault(a["invoice_line_id"], []).append(a)
    taken = set()
    rows = []
    for note in sorted(notes, key=lambda x: (x["invoice_date"], x.get("note_number") or "", x["invoice_line_id"])):
        original_no = note.get("original_invoice_number") or note["invoice_number"]
        originals = originals_of.get((original_no, note["product_code"]), [])
        qty = int(round(abs(_num(note["net_quantity"]))))
        unit_value = None
        if originals and _num(originals[0]["net_quantity"]):
            unit_value = _num(originals[0]["net_taxable_value"]) / _num(originals[0]["net_quantity"])
        share = None
        if unit_value and qty:
            share = round(100.0 * abs(_num(note["net_taxable_value"])) / qty / unit_value, 2)
        kind, rule = classify_reason(note.get("issue_reason"), share)
        candidates = [a for line in originals for a in serials_of_line.get(line["invoice_line_id"], [])]
        candidates.sort(key=lambda a: a["allocation_id"])
        got = [a for a in candidates if a["serial_no"] not in taken][:qty]
        taken.update(a["serial_no"] for a in got)
        shipment = shipments.get(original_no)
        base = {"credit_note_line_id": note["invoice_line_id"], "note_number": note.get("note_number") or "",
                "note_date": note.get("note_date") or note["invoice_date"], "original_invoice_number": original_no,
                "original_invoice_line_id": originals[0]["invoice_line_id"] if originals else None,
                "customer_id": note["customer_id"], "product_code": note["product_code"],
                "shipment_no": shipment["shipment_no"] if shipment else None, "reason": note.get("issue_reason"),
                "credit_share_of_price_pct": share, "kind": kind, "kind_rule": rule[:200],
                "source": f"order_to_sale_demo: real credit note line {note['invoice_line_id']}", "synthetic": "Y"}
        for a in got:
            link = ("Serial shipped on the original invoice, taken back (first shipped, first returned)"
                    if kind != "Unclassified" else
                    "Serial shipped on the original invoice and named by the credit (first shipped first); "
                    "whether it came back is not known")
            rows.append({**base, "serial_no": a["serial_no"], "qty": 1.0, "link_basis": link})
        rest = qty - len(got)
        if rest > 0:
            why = ("No serial: the units were shipped from stock before the simulated records" if originals else
                   "No serial: the original invoice line of this product was not found")
            rows.append({**base, "serial_no": None, "qty": float(rest), "link_basis": why})
    for n, row in enumerate(rows, 1):
        row["return_id"] = f"RET-{n:05d}"
    return rows


def _feedback(returns, serial_info, as_built):
    lines_of = {}
    for a in as_built:
        lines_of.setdefault(a["serial_no"], []).append(a)
    rows, seen, ecr_of = [], {}, {}
    for r in returns:
        if r["kind"] != "Warranty / quality claim" or not r["serial_no"]:
            continue
        mine = sorted(lines_of.get(r["serial_no"], []), key=lambda a: a.get("line") or 0)
        role, rule = suspected_role(r["reason"])
        line = next((a for a in mine if a.get("role") == role), None) or \
            next((a for a in mine if a.get("role") in SUBASSEMBLY_ROLES), None)
        if line is None and mine:
            line = mine[0]
        if line is not None and line.get("role") != role:
            role, rule = line.get("role") or role, rule + f"; no {role.lower()} line, the {line.get('role')} taken"
        item = line["component_item_code"] if line else serial_info.get(r["serial_no"], {}).get("item_code")
        when = r["note_date"]
        earlier = [d for d in seen.get(item, []) if (when - d).days <= ECR_WINDOW_DAYS]
        seen.setdefault(item, []).append(when)
        ecr = None
        if len(earlier) + 1 >= ECR_REPEAT:
            if item not in ecr_of:
                ecr_of[item] = f"ECR-{len(ecr_of) + 1:04d}"
            ecr = ecr_of[item]
        lots = "; ".join(dict.fromkeys(a["lot_no"] for a in mine if a.get("lot_no")))
        rows.append({"return_id": r["return_id"], "serial_no": r["serial_no"], "product_code": r["product_code"],
                     "order_no": serial_info.get(r["serial_no"], {}).get("order_no") or "",
                     "as_built_lots": lots[:600] or "(as-built not read)", "suspected_role": role,
                     "suspected_item_code": item or r["product_code"],
                     "suspected_lot_no": line.get("lot_no") if line else None,
                     "suspected_component_serial": line.get("component_serial") if line and role == "Motor" else None,
                     "suspicion_rule": rule[:200],
                     "action": f"Engineering change request {ecr}" if ecr else "Quality review", "ecr_no": ecr,
                     "raised_at": when, "source": f"order_to_sale_demo: quality claim {r['return_id']} (rule OTS-10)",
                     "synthetic": "Y"})
    for n, row in enumerate(rows, 1):
        row["feedback_no"] = f"FFB-{n:05d}"
    return rows


def _maintenance(events, machines, runs, work_centres, op_logs):
    machine = {m["machine_id"]: m for m in machines}
    run_of = {r["run_id"]: r for r in runs}
    centre_of = {w["machine_id"]: w["work_centre_code"] for w in work_centres if w.get("machine_id")}
    logs_of = {}
    for log in op_logs:
        logs_of.setdefault(log["work_centre_code"], []).append(log)
    starts_of = {}
    for code, mine in logs_of.items():
        mine.sort(key=lambda g: (g["setup_start"], g["log_id"]))
        starts_of[code] = [g["setup_start"] for g in mine]
    ordered = sorted(events, key=lambda e: (e["event_time"], e["event_id"]))
    rows = []
    for e in ordered:
        if e["event_type"] != FAULT:
            continue
        after = (e["event_time"], e["event_id"])
        action = next((x for x in ordered if x["run_id"] == e["run_id"] and x["machine_id"] == e["machine_id"]
                       and x["event_type"] != FAULT and (x["event_time"], x["event_id"]) > after), None)
        started = e["event_time"]
        finished = action["event_time"] if action else started + timedelta(minutes=30)
        kind = action["event_type"] if action else "Inspection (no action recorded)"
        parts = SPARE_PARTS.get(kind, ())
        code = centre_of.get(e["machine_id"])
        window_end = started + timedelta(days=AFFECTED_DAYS)
        hit = []
        if code:
            starts = starts_of.get(code, [])
            lo, hi = bisect.bisect_left(starts, started), bisect.bisect_left(starts, window_end)
            hit = logs_of[code][lo:hi]
        run = run_of.get(e["run_id"], {})
        rows.append({
            "machine_id": e["machine_id"],
            "machine_name": machine.get(e["machine_id"], {}).get("machine_name") or e["machine_id"],
            "work_centre_code": code, "run_id": e["run_id"], "run_product_code": run.get("product_code"),
            "fault_event_id": int(e["event_id"]), "fault": (e.get("outcome") or "")[:160],
            "action_event_id": int(action["event_id"]) if action else None, "action": kind,
            "action_outcome": (action.get("outcome") or "")[:160] if action else None,
            "started_at": started, "finished_at": finished,
            "downtime_min": int(round((finished - started).total_seconds() / 60.0)),
            "spare_parts_used": "; ".join(f"{c} {n} x {q}" for c, n, q, _ in parts) or None,
            "spare_parts_cost_inr": round(sum(q * p for _, _, q, p in parts), 2),
            "affected_window_end": window_end, "affected_operations": len(hit),
            "affected_orders": len({g["order_no"] for g in hit}),
            "affected_good_qty": float(sum(_num(g.get("good_qty")) for g in hit)),
            "affected_scrap_qty": float(sum(_num(g.get("scrap_qty")) for g in hit)),
            "affected_downtime_min": int(round(sum(_num(g.get("downtime_min")) for g in hit))),
            "affected_log_ids": "; ".join(g["log_id"] for g in hit[:AFFECTED_IDS_MAX]) or None,
            "production_note": (f"Used by the production routes (work centre {code}): CNC turning operations of the "
                                f"{AFFECTED_DAYS} days after the fault are linked" if code else
                                "Not used by the production routes: no production operations affected"),
            "source": f"order_to_sale_demo: sim_machine_events {e['event_id']} (rule OTS-11)", "synthetic": "Y"})
    for n, row in enumerate(rows, 1):
        row["wo_no"] = f"MWO-{n:05d}"
    return rows


def build(inputs):
    """inputs (see read_inputs) -> {table name: rows}."""
    stock_date = inputs["stock_date"]
    serials = inputs["serials"]
    in_scope = {s["item_code"] for s in serials}
    so_lines = [s for s in inputs["so_lines"] if s["product_code"] in in_scope]
    variants = {v["product_code"]: v for v in inputs["variants"]}
    descriptions = {v["product_code"]: v.get("product_description") for v in inputs["variants"]}
    valid_from = min((s["order_date"] for s in so_lines), default=stock_date)
    roles, handoffs = _roles_and_handoffs(valid_from)
    configs = _configurations(so_lines, variants, inputs["boms"], descriptions)
    capacity = _capacity(inputs["op_logs"], inputs["work_centres"], inputs.get("op_load"))

    lines = [line for line in inputs["invoice_lines"] if line["product_code"] in in_scope]
    sales = sorted((line for line in lines if line["document_type"] == "INVOICE" and _num(line["net_quantity"]) > 0),
                   key=lambda x: (x["invoice_date"], x["invoice_number"], x["invoice_line_id"]))
    notes = [line for line in lines if line["document_type"] == "CREDIT_NOTE"]
    so_key = {(s["so_number"], s["order_date"], s["product_code"]): s for s in so_lines}
    so_of_line = {line["invoice_line_id"]: so_key.get((line.get("so_number"), line.get("so_date"), line["product_code"]))
                  for line in sales}
    allocated = _allocate(sales, serials)
    shipments = _shipments(allocated, so_of_line, stock_date)

    alloc_rows = []
    for line, got, rest in allocated:
        ship = shipments[line["invoice_number"]]
        base = {"invoice_line_id": line["invoice_line_id"], "invoice_number": line["invoice_number"],
                "invoice_date": line["invoice_date"], "so_number": line.get("so_number"), "so_date": line.get("so_date"),
                "customer_id": line["customer_id"], "product_code": line["product_code"],
                "allocated_at": ship["packed_at"], "shipment_no": ship["shipment_no"], "synthetic": "Y"}
        src = f"order_to_sale_demo: real invoice line {line['invoice_line_id']}"
        for s in got:
            alloc_rows.append({**base, "allocation_kind": SERIAL_KIND, "serial_no": s["serial_no"], "qty": 1.0,
                               "serial_released_at": s["released_at"], "source": f"{src}, FIFO (OTS-06)"})
        if rest > 0:
            alloc_rows.append({**base, "allocation_kind": NO_SERIAL, "serial_no": None, "qty": float(rest),
                               "serial_released_at": None, "source": f"{src}, no released serial left (OTS-06)"})
    for n, row in enumerate(alloc_rows, 1):
        row["allocation_id"] = f"ALC-{n:06d}"

    originals_of = {}
    for line in sales:
        originals_of.setdefault((line["invoice_number"], line["product_code"]), []).append(line)
    returns = _returns(notes, originals_of, alloc_rows, shipments)
    serial_info = {s["serial_no"]: s for s in serials}
    as_built = inputs.get("as_built", [])
    if callable(as_built):           # 18-Dec: read only the as-built of the serials that came back
        as_built = as_built(sorted({r["serial_no"] for r in returns if r["serial_no"]}))
    feedback = _feedback(returns, serial_info, as_built)
    mwos = _maintenance(inputs["events"], inputs["machines"], inputs["runs"], inputs["work_centres"],
                        inputs["op_logs"])

    cost_of = serial_costs(inputs.get("costs") or inputs["orders"])
    credits = {}
    for note in notes:
        key = (note.get("original_invoice_number") or note["invoice_number"], note["product_code"])
        credits[key] = credits.get(key, 0.0) + _num(note["net_taxable_value"])
    first_line = {}
    for line in sales:
        key = (line["invoice_number"], line["product_code"])
        first_line.setdefault(key, line["invoice_line_id"])
    per_line = []
    for line, got, rest in allocated:
        qty = _num(line["net_quantity"])
        revenue = round(_num(line["net_taxable_value"]), 2)
        simulated = round(sum(cost_of.get(serial_info[s["serial_no"]]["order_no"], 0.0) for s in got), 2)
        covered = round(revenue * len(got) / qty, 2) if qty else 0.0
        per_line.append((line, got, rest, qty, revenue, covered, simulated))
    calibration = _calibration(per_line, sorted(in_scope), stock_date)
    factor_of = {c["product_code"]: c["calibration_factor"] for c in calibration}
    margins = []
    for line, got, rest, qty, revenue, covered, simulated in per_line:
        factor = factor_of.get(line["product_code"])
        calibrated = round(simulated * factor, 2) if got and factor is not None else 0.0
        key = (line["invoice_number"], line["product_code"])
        margins.append({
            "invoice_line_id": line["invoice_line_id"], "invoice_number": line["invoice_number"],
            "invoice_date": line["invoice_date"], "shipment_no": shipments[line["invoice_number"]]["shipment_no"],
            "so_number": line.get("so_number"), "customer_id": line["customer_id"],
            "product_code": line["product_code"], "qty": qty, "serial_units": len(got), "no_serial_units": rest,
            "revenue_inr": revenue, "covered_revenue_inr": covered, "simulated_cost_inr": simulated,
            "calibration_factor": factor, "calibrated_cost_inr": calibrated,
            "margin_inr": round(covered - calibrated, 2),
            "margin_pct": _pct(covered - calibrated, covered) if got else None,
            "simulated_margin_inr": round(covered - simulated, 2),
            "simulated_margin_pct": _pct(covered - simulated, covered) if got else None,
            "cost_coverage_pct": _pct(len(got), qty) or 0.0,
            "credit_notes_inr": (round(credits.get(key, 0.0), 2) if first_line.get(key) == line["invoice_line_id"]
                                 else 0.0),
            "revenue_basis": "REAL: fact_invoice_lines.net_taxable_value (before GST and freight)",
            "cost_basis": "CALIBRATED: simulated cost per serial (order material + tree operations / good units) x "
                          "the pump's factor (70 % of the average real price, OTS-13)",
            "source": f"order_to_sale_demo: real invoice line {line['invoice_line_id']} (rules OTS-12, OTS-13)",
            "synthetic": "Y"})
    margins.sort(key=lambda m: m["invoice_line_id"])
    ship_rows = sorted(shipments.values(), key=lambda s: s["shipment_no"])
    return {ROLES_TABLE.name: roles, HANDOFFS_TABLE.name: handoffs, CONFIG_TABLE.name: configs,
            CAPACITY_TABLE.name: capacity, ALLOCATIONS_TABLE.name: alloc_rows, SHIPMENTS_TABLE.name: ship_rows,
            RETURNS_TABLE.name: returns, FEEDBACK_TABLE.name: feedback, MWO_TABLE.name: mwos,
            CALIBRATION_TABLE.name: calibration, MARGINS_TABLE.name: margins}


def _calibration(per_line, products, stock_date):
    """One row per in-scope pump: real price, simulated cost per pump, the factor that makes the calibrated cost
    COST_SHARE_OF_PRICE of the real price of the costed units (OTS-13)."""
    sums = {code: [0.0, 0.0, 0, 0.0, 0.0] for code in products}   # units, revenue, costed units, covered, simulated
    for line, got, rest, qty, revenue, covered, simulated in per_line:
        s = sums.setdefault(line["product_code"], [0.0, 0.0, 0, 0.0, 0.0])
        s[0] += qty
        s[1] += revenue
        s[2] += len(got)
        s[3] += covered
        s[4] += simulated
    rows = []
    for code in sorted(sums):
        units, revenue, costed, covered, simulated = sums[code]
        price = round(revenue / units, 2) if units else None
        costed_price = round(covered / costed, 2) if costed else None
        sim_unit = round(simulated / costed, 2) if costed else None
        factor, note = None, None
        if not units:
            note = "No factor: the pump has no real sale in the data"
        elif not costed:
            note = "No factor: no invoiced unit has a released serial (all sold from stock before the simulated records)"
        elif not sim_unit:
            note = "No factor: the serials of this pump have no simulated cost"
        else:
            factor = round(COST_SHARE_OF_PRICE * (covered / costed) / (simulated / costed), 6)
            note = (f"Calibrated: {COST_SHARE_OF_PRICE:.0%} of the real price {costed_price:,.2f} INR of "
                    f"{costed} costed units / simulated {sim_unit:,.2f} INR per pump = factor {factor:g}")
        rows.append({"product_code": code, "invoiced_units": units, "avg_real_price_inr": price,
                     "costed_units": costed, "costed_avg_price_inr": costed_price,
                     "simulated_cost_per_unit_inr": sim_unit, "target_share": COST_SHARE_OF_PRICE,
                     "calibration_factor": factor,
                     "calibrated_cost_per_unit_inr": round(sim_unit * factor, 2) if factor is not None else None,
                     "note": note[:200], "calibrated_on": stock_date,
                     "source": "order_to_sale_demo: real invoice lines + simulated serial cost (rule OTS-13)",
                     "synthetic": "Y"})
    return rows


# ---------- the checks ----------

def _verify_maintenance(rows, inputs, bad):
    """Rule 8 of verify(): one work order per fault event, its times, machine and affected operations."""
    faults = [e for e in inputs["events"] if e["event_type"] == FAULT]
    if len(rows) != len(faults) or {w["fault_event_id"] for w in rows} != {int(e["event_id"]) for e in faults}:
        bad(8, f"{len(rows)} work orders for {len(faults)} fault events")
    machines = {m["machine_id"] for m in inputs["machines"]}
    logs = {g["log_id"]: g for g in inputs["op_logs"]}
    for w in rows:
        if w["machine_id"] not in machines:
            bad(8, f"{w['wo_no']}: machine {w['machine_id']} unknown")
        if w["finished_at"] <= w["started_at"] or \
                w["downtime_min"] != int(round((w["finished_at"] - w["started_at"]).total_seconds() / 60.0)):
            bad(8, f"{w['wo_no']}: finished {w['finished_at']} / downtime {w['downtime_min']} does not fit")
        for log_id in (w["affected_log_ids"] or "").split("; "):
            if not log_id:
                continue
            g = logs.get(log_id)
            if g is None or g["work_centre_code"] != w["work_centre_code"] or \
                    not (w["started_at"] <= g["setup_start"] < w["affected_window_end"]):
                bad(8, f"{w['wo_no']}: log {log_id} is not on its work centre inside the window")
        if w["work_centre_code"] is None and w["affected_operations"]:
            bad(8, f"{w['wo_no']}: affected operations on a machine without a work centre")


def verify(tables, inputs):
    """The problems of a dataset as text lines ([] = sound). Each line starts with its rule:
    rule 0  every row is marked synthetic, has exactly the table's columns, a source and a unique key
    rule 1  12 roles; every handoff names known roles and known tables (ss_gold tables or this command's own);
            every role text found in the other generators' data maps to one of the roles
    rule 2  one configuration per real in-scope sales order line; 'Passed' exactly when an approved MBOM revision
            is effective on the order date and bom_revision names it
    rule 3  capacity: per work centre the planned minutes add up to the operation logs; available hours = hours per
            day x Mon - Sat days; utilisation and the over-capacity flag follow
    rule 4  allocations: only 'Released' serials of the same product, released on or before the invoice date and
            before the allocation time; no serial twice; per invoice line net qty = serial units + no-serial units;
            a no-serial unit only when no released serial was left (every serial released by then is allocated)
    rule 5  shipments: one per invoice with allocations; its units = the allocations; packed after the last release;
            shipped on the invoice day or up to 2 days after, not after the stock date; delivered after shipped
            with a POD (else 'In transit' beyond the stock date); on time = delivered by the promised date
    rule 6  returns: rows only from real credit note lines of in-scope pumps, qty = the note's units; a serial was
            allocated to the original invoice for the same product and customer, returned once; returned qty per
            original invoice and product <= the qty shipped on it; kind by the rule
    rule 7  field feedback: one per quality claim with a serial and none else; ECR numbers by the repeat rule
    rule 8  maintenance: one WO per fault event; finished after started; downtime = the minutes between; affected
            logs on the machine's work centre inside the 7-day window
    rule 9  margins: one per allocated invoice line; revenue = the real line value; simulated cost = the serials'
            cost; calibrated cost = simulated cost x the pump's factor; margin = covered revenue - calibrated cost
            (simulated margin = covered revenue - simulated cost); one calibration row per in-scope pump, and per pump
            calibrated cost / covered revenue = COST_SHARE_OF_PRICE within 0.5 points
    """
    problems = []

    def bad(rule, message):
        problems.append(f"rule {rule}: {message}")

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

    stock_date = inputs["stock_date"]
    stock_end = _end_of(stock_date)
    serials = {s["serial_no"]: s for s in inputs["serials"]}
    in_scope = {s["item_code"] for s in inputs["serials"]}

    # rule 1
    roles = tables[ROLES_TABLE.name]
    names = {r["role_name"] for r in roles}
    if len(roles) != 12 or names != set(ROLE_NAMES):
        bad(1, f"{len(roles)} roles, not the 12 named ones")
    known = set(inputs.get("known_tables") or ()) | {t.name for t in TABLES}
    for h in tables[HANDOFFS_TABLE.name]:
        for col in ("from_role", "to_role", "next_role"):
            if h[col] not in names:
                bad(1, f"handoff {h['step_no']}: {col} '{h[col]}' is not a role")
        for col in ("input_records", "output_records"):
            for name in _split_tables(h[col]):
                if name not in known:
                    bad(1, f"handoff {h['step_no']}: table {name} does not exist")
    for r in roles:
        for name in _split_tables(r["owned_tables"]):
            if name not in known:
                bad(1, f"role {r['role_code']}: owned table {name} does not exist")
    for role_text, where in sorted((inputs.get("role_texts") or {}).items()):
        mapped = ROLE_TEXT_MAP.get(role_text) or next(
            (v for k, v in ROLE_TEXT_MAP.items() if k.endswith("-") and role_text.startswith(k)), None)
        if mapped is None or mapped[0] not in names:
            bad(1, f"role text '{role_text}' ({where}) maps to no role")

    # rule 2
    so_ids = {s["sales_order_line_id"] for s in inputs["so_lines"] if s["product_code"] in in_scope}
    got_ids = {c["sales_order_line_id"] for c in tables[CONFIG_TABLE.name]}
    if so_ids != got_ids:
        bad(2, f"configurations {len(got_ids)} != in-scope sales order lines {len(so_ids)}")
    boms = {b["bom_id"]: b for b in inputs["boms"]}
    for c in tables[CONFIG_TABLE.name]:
        want = approved_revision(inputs["boms"], c["product_code"], "MBOM", c["order_date"])
        if (c["gate_status"] == PASSED) != (want is not None):
            bad(2, f"SO line {c['sales_order_line_id']}: gate '{c['gate_status']}' does not fit the BOM revisions")
        elif want is not None and c["bom_revision"] != want["bom_id"]:
            bad(2, f"SO line {c['sales_order_line_id']}: revision {c['bom_revision']} != {want['bom_id']}")
        elif c["bom_revision"] is not None and (boms.get(c["bom_revision"], {}).get("approval_status", "Approved")
                                                != "Approved"):
            bad(2, f"SO line {c['sales_order_line_id']}: revision {c['bom_revision']} is not approved")
        if c["gate_status"] == BLOCKED and c["bom_revision"] is not None:
            bad(2, f"SO line {c['sales_order_line_id']}: blocked but names a revision")

    # rule 3
    per_wc = {}
    for g in (inputs.get("op_load") if inputs.get("op_load") is not None else op_load(inputs["op_logs"])):
        per_wc[g["work_centre_code"]] = per_wc.get(g["work_centre_code"], 0.0) + _num(g["planned_min"])
    got_wc = {}
    centres = {w["work_centre_code"]: w for w in inputs["work_centres"]}
    for c in tables[CAPACITY_TABLE.name]:
        got_wc[c["work_centre_code"]] = got_wc.get(c["work_centre_code"], 0.0) + float(c["planned_load_min"])
        y, m = int(c["month"][:4]), int(c["month"][5:])
        days = working_days(y, m)
        per_day = float(centres.get(c["work_centre_code"], {}).get("hours_per_day") or 0)
        if c["working_days"] != days or abs(float(c["available_hours"]) - per_day * days) > 0.01:
            bad(3, f"{c['work_centre_code']} {c['month']}: available hours {c['available_hours']} != {per_day} x {days}")
        if (c["over_capacity"] == "Y") != (float(c["planned_load_hours"]) > float(c["available_hours"]) + EPS):
            bad(3, f"{c['work_centre_code']} {c['month']}: over_capacity flag does not fit the load")
        if abs(float(c["planned_load_hours"]) - float(c["planned_load_min"]) / 60.0) > 0.01:
            bad(3, f"{c['work_centre_code']} {c['month']}: hours != minutes / 60")
    for code in set(per_wc) | set(got_wc):
        if abs(per_wc.get(code, 0.0) - got_wc.get(code, 0.0)) > 0.05:
            bad(3, f"{code}: capacity plan {got_wc.get(code, 0.0):,.1f} min != operation logs "
                   f"{per_wc.get(code, 0.0):,.1f} min")

    # rule 4
    sales = {line["invoice_line_id"]: line for line in inputs["invoice_lines"]
             if line["product_code"] in in_scope and line["document_type"] == "INVOICE" and _num(line["net_quantity"]) > 0}
    allocs = tables[ALLOCATIONS_TABLE.name]
    used, qty_of = set(), {}
    for a in allocs:
        line = sales.get(a["invoice_line_id"])
        if line is None:
            bad(4, f"{a['allocation_id']}: invoice line {a['invoice_line_id']} is not a real in-scope sale")
            continue
        qty_of[a["invoice_line_id"]] = qty_of.get(a["invoice_line_id"], 0.0) + float(a["qty"])
        if a["serial_no"] is None:
            if a["allocation_kind"] != NO_SERIAL:
                bad(4, f"{a['allocation_id']}: no serial but kind '{a['allocation_kind']}'")
            continue
        s = serials.get(a["serial_no"])
        if s is None or s.get("status") != RELEASED or s.get("released_at") is None:
            bad(4, f"{a['allocation_id']}: serial {a['serial_no']} is not a released serial")
            continue
        if s["item_code"] != line["product_code"]:
            bad(4, f"{a['allocation_id']}: serial {a['serial_no']} is another product")
        if s["released_at"].date() > line["invoice_date"] or s["released_at"] > a["allocated_at"]:
            bad(4, f"{a['allocation_id']}: serial {a['serial_no']} released {s['released_at']} after the "
                   f"invoice / allocation")
        if a["serial_no"] in used:
            bad(4, f"serial {a['serial_no']} allocated twice")
        used.add(a["serial_no"])
        if float(a["qty"]) != 1.0:
            bad(4, f"{a['allocation_id']}: a serial row with qty {a['qty']}")
    for line_id, line in sales.items():
        if abs(qty_of.get(line_id, 0.0) - _num(line["net_quantity"])) > EPS:
            bad(4, f"invoice line {line_id}: net qty {line['net_quantity']} != allocated {qty_of.get(line_id, 0.0):g}")
    released_dates = {}
    for s in inputs["serials"]:
        if s.get("status") == RELEASED and s.get("released_at") is not None:
            released_dates.setdefault(s["item_code"], []).append(s["released_at"].date())
    alloc_dates = {}
    for a in allocs:
        if a["serial_no"]:
            alloc_dates.setdefault(a["product_code"], []).append(a["invoice_date"])
    for v in list(released_dates.values()) + list(alloc_dates.values()):
        v.sort()
    for a in allocs:
        if a["serial_no"] is None:
            day = a["invoice_date"]
            n_rel = bisect.bisect_right(released_dates.get(a["product_code"], []), day)
            n_used = bisect.bisect_right(alloc_dates.get(a["product_code"], []), day)
            if n_rel != n_used:
                bad(4, f"{a['allocation_id']}: no serial, but {n_rel - n_used} released serial(s) of "
                       f"{a['product_code']} were free on {day}")

    # rule 5
    ships = {s["shipment_no"]: s for s in tables[SHIPMENTS_TABLE.name]}
    by_invoice = {}
    for s in ships.values():
        if s["invoice_number"] in by_invoice:
            bad(5, f"invoice {s['invoice_number']}: two shipments")
        by_invoice[s["invoice_number"]] = s
    units = {}
    for a in allocs:
        s = ships.get(a["shipment_no"])
        if s is None or s["invoice_number"] != a["invoice_number"]:
            bad(5, f"{a['allocation_id']}: shipment {a['shipment_no']} is not its invoice's shipment")
            continue
        u = units.setdefault(a["shipment_no"], [0.0, 0.0])
        u[0 if a["serial_no"] else 1] += float(a["qty"])
        if a["serial_released_at"] is not None and a["serial_released_at"] > s["packed_at"]:
            bad(5, f"{a['allocation_id']}: packed before the serial was released")
    for s in ships.values():
        u = units.get(s["shipment_no"], [0.0, 0.0])
        if abs(u[0] - s["serial_units"]) > EPS or abs(u[1] - s["no_serial_units"]) > EPS or \
                s["total_units"] != s["serial_units"] + s["no_serial_units"] or not u[0] + u[1]:
            bad(5, f"{s['shipment_no']}: units {s['serial_units']} + {s['no_serial_units']} != the allocations {u}")
        day = s["invoice_date"]
        if s["packed_at"].date() != day:
            bad(5, f"{s['shipment_no']}: packed {s['packed_at']} not on the invoice day {day}")
        if not (day <= s["shipped_at"].date() <= day + timedelta(days=2)) or s["shipped_at"] <= s["packed_at"] \
                or s["shipped_at"] > stock_end:
            bad(5, f"{s['shipment_no']}: shipped {s['shipped_at']} outside the invoice day + 0 - 2 days / stock date")
        if s["status"] == DELIVERED:
            if s["delivered_at"] is None or s["delivered_at"] <= s["shipped_at"] or s["delivered_at"] > stock_end \
                    or not s["delivery_proof_doc"]:
                bad(5, f"{s['shipment_no']}: delivered {s['delivered_at']} not after shipped, after the stock date "
                       f"or without a POD")
            want = None if s["promised_date"] is None else \
                ("Y" if s["delivered_at"].date() <= s["promised_date"] else "N")
            if s["on_time"] != want:
                bad(5, f"{s['shipment_no']}: on_time {s['on_time']} != {want}")
        elif s["status"] == IN_TRANSIT:
            if s["delivered_at"] is not None or s["delivery_proof_doc"] or s["on_time"] is not None:
                bad(5, f"{s['shipment_no']}: in transit with a delivery")
        else:
            bad(5, f"{s['shipment_no']}: unknown status {s['status']}")
    for inv in {a["invoice_number"] for a in allocs} - set(by_invoice):
        bad(5, f"invoice {inv}: allocations without a shipment")

    # rule 6
    notes = {line["invoice_line_id"]: line for line in inputs["invoice_lines"]
             if line["product_code"] in in_scope and line["document_type"] == "CREDIT_NOTE"}
    alloc_of_serial = {a["serial_no"]: a for a in allocs if a["serial_no"]}
    shipped_qty = {}
    for a in allocs:
        key = (a["invoice_number"], a["product_code"])
        shipped_qty[key] = shipped_qty.get(key, 0.0) + float(a["qty"])
    returned, back, per_note = {}, set(), {}
    for r in tables[RETURNS_TABLE.name]:
        note = notes.get(r["credit_note_line_id"])
        if note is None:
            bad(6, f"{r['return_id']}: credit note line {r['credit_note_line_id']} is not a real in-scope credit note")
            continue
        per_note[r["credit_note_line_id"]] = per_note.get(r["credit_note_line_id"], 0.0) + float(r["qty"])
        key = (r["original_invoice_number"], r["product_code"])
        returned[key] = returned.get(key, 0.0) + float(r["qty"])
        want_kind = classify_reason(r["reason"], None if r["credit_share_of_price_pct"] is None
                                    else float(r["credit_share_of_price_pct"]))[0]
        if r["kind"] != want_kind:
            bad(6, f"{r['return_id']}: kind '{r['kind']}' != the rule's '{want_kind}'")
        if r["serial_no"]:
            a = alloc_of_serial.get(r["serial_no"])
            if a is None or a["invoice_number"] != r["original_invoice_number"] or \
                    a["product_code"] != r["product_code"] or a["customer_id"] != r["customer_id"]:
                bad(6, f"{r['return_id']}: serial {r['serial_no']} was not shipped to that customer on the "
                       f"original invoice")
            if r["serial_no"] in back:
                bad(6, f"serial {r['serial_no']} returned twice")
            back.add(r["serial_no"])
            ship = ships.get(r["shipment_no"])
            if ship is None or ship["shipped_at"].date() > r["note_date"]:
                bad(6, f"{r['return_id']}: credited before it was shipped")
    for line_id, note in notes.items():
        if abs(per_note.get(line_id, 0.0) - abs(_num(note["net_quantity"]))) > EPS:
            bad(6, f"credit note line {line_id}: {abs(_num(note['net_quantity'])):g} units, returns hold "
                   f"{per_note.get(line_id, 0.0):g}")
    for key, qty in returned.items():
        if qty > shipped_qty.get(key, 0.0) + EPS:
            bad(6, f"original invoice {key[0]} {key[1]}: returned {qty:g} > shipped {shipped_qty.get(key, 0.0):g}")

    # rule 7
    claims = {r["return_id"] for r in tables[RETURNS_TABLE.name]
              if r["kind"] == "Warranty / quality claim" and r["serial_no"]}
    fb = tables[FEEDBACK_TABLE.name]
    if {f["return_id"] for f in fb} != claims or len(fb) != len(claims):
        bad(7, f"field feedback rows {len(fb)} != quality claims with a serial {len(claims)}")
    for f in fb:
        if (f["ecr_no"] is None) != (f["action"] == "Quality review") or \
                (f["ecr_no"] and f["action"] != f"Engineering change request {f['ecr_no']}"):
            bad(7, f"{f['feedback_no']}: action '{f['action']}' does not fit ECR {f['ecr_no']}")

    # rule 8
    _verify_maintenance(tables[MWO_TABLE.name], inputs, bad)

    # rule 9
    margins = tables[MARGINS_TABLE.name]
    cost_of = serial_costs(inputs.get("costs") or inputs["orders"])
    serial_cost = {}
    for a in allocs:
        if a["serial_no"]:
            serial_cost[a["invoice_line_id"]] = serial_cost.get(a["invoice_line_id"], 0.0) + \
                cost_of.get(serials[a["serial_no"]]["order_no"], 0.0)
    if {m["invoice_line_id"] for m in margins} != set(sales):
        bad(9, f"margins {len(margins)} != allocated invoice lines {len(sales)}")
    for m in margins:
        line = sales.get(m["invoice_line_id"])
        if line is None:
            continue
        if abs(float(m["revenue_inr"]) - round(_num(line["net_taxable_value"]), 2)) > TOL:
            bad(9, f"line {m['invoice_line_id']}: revenue {m['revenue_inr']} != the real line value")
        tol = TOL + 0.005 * max(1, m["serial_units"])
        if abs(float(m["simulated_cost_inr"]) - serial_cost.get(m["invoice_line_id"], 0.0)) > tol:
            bad(9, f"line {m['invoice_line_id']}: simulated cost {m['simulated_cost_inr']} != the serials' cost")
        factor = m["calibration_factor"]
        want = round(float(m["simulated_cost_inr"]) * float(factor), 2) if m["serial_units"] and factor is not None \
            else 0.0
        if abs(float(m["calibrated_cost_inr"]) - want) > TOL:
            bad(9, f"line {m['invoice_line_id']}: calibrated cost {m['calibrated_cost_inr']} != simulated x factor")
        if abs(float(m["margin_inr"]) - (float(m["covered_revenue_inr"]) - float(m["calibrated_cost_inr"]))) > TOL:
            bad(9, f"line {m['invoice_line_id']}: margin != covered revenue - calibrated cost")
        if abs(float(m["simulated_margin_inr"]) - (float(m["covered_revenue_inr"]) - float(m["simulated_cost_inr"]))) \
                > TOL:
            bad(9, f"line {m['invoice_line_id']}: simulated margin != covered revenue - simulated cost")
        if m["serial_units"] + m["no_serial_units"] != int(round(float(m["qty"]))):
            bad(9, f"line {m['invoice_line_id']}: serial + no-serial units != qty")
    # rule 9 (calibration): one row per in-scope pump; the factor of every margin line is its pump's; per pump the
    # calibrated cost / covered revenue = the target share within CALIBRATION_TOL_PP points
    calibration = {c["product_code"]: c for c in tables[CALIBRATION_TABLE.name]}
    if set(calibration) != in_scope:
        bad(9, f"cost calibration rows {len(calibration)} != in-scope pumps {len(in_scope)}")
    per = {}
    for m in margins:
        c = calibration.get(m["product_code"])
        if c is None or m["calibration_factor"] != c["calibration_factor"]:
            bad(9, f"line {m['invoice_line_id']}: factor {m['calibration_factor']} is not its pump's")
        p = per.setdefault(m["product_code"], [0.0, 0.0, 0])
        p[0] += float(m["calibrated_cost_inr"])
        p[1] += float(m["covered_revenue_inr"])
        p[2] += m["serial_units"]
    for code, c in calibration.items():
        cost, covered, costed = per.get(code, [0.0, 0.0, 0])
        if c["costed_units"] != costed:
            bad(9, f"{code}: costed units {c['costed_units']} != the margin lines' {costed}")
        if (c["calibration_factor"] is None) != (not costed or not c["simulated_cost_per_unit_inr"]):
            bad(9, f"{code}: factor {c['calibration_factor']} does not fit {costed} costed units")
        if c["calibration_factor"] is not None and covered:
            share = 100.0 * cost / covered
            if abs(share - 100.0 * float(c["target_share"])) > CALIBRATION_TOL_PP:
                bad(9, f"{code}: calibrated cost is {share:.2f} % of the covered revenue, not "
                       f"{100.0 * float(c['target_share']):.0f} %")
    return problems


# ---------- the example and the summary ----------

def _index(rows, key):
    out = {}
    for r in rows or ():
        out.setdefault(r.get(key), []).append(r)
    return out


def trace_serial(serial_no, trace):
    """The tree of one pump from the trace inputs: {"as_built", "pump_head_lot", "subassembly_order", "machined":
    [{"lot", "order_no", "item_code", "raw_lots": [lot_no]}], "motor_lot", "motor_serial", "raw_lots"}."""
    as_built = sorted((a for a in trace.get("as_built", []) if a["serial_no"] == serial_no),
                      key=lambda a: a.get("line") or 0)
    lots = {lot["lot_no"]: lot for lot in trace.get("lots", [])}
    issues = _index(trace.get("issues"), "order_no")
    out = {"as_built": as_built, "pump_head_lot": None, "subassembly_order": None, "machined": [],
           "motor_lot": None, "motor_serial": None, "raw_lots": []}
    for a in as_built:
        if a.get("role") == "Motor":
            out["motor_lot"], out["motor_serial"] = a.get("lot_no"), a.get("component_serial")
        if a.get("role") == "Pump head":
            out["pump_head_lot"] = a.get("lot_no")
    head = lots.get(out["pump_head_lot"] or "")
    if head and head.get("source_order_no"):
        out["subassembly_order"] = head["source_order_no"]
        for i in issues.get(head["source_order_no"], []):
            lot = lots.get(i.get("lot_no") or "")
            if lot and lot.get("source_order_no"):
                raw = sorted({j["lot_no"] for j in issues.get(lot["source_order_no"], []) if j.get("lot_no")
                              and not (lots.get(j["lot_no"]) or {}).get("source_order_no")})
                out["machined"].append({"lot": lot["lot_no"], "order_no": lot["source_order_no"],
                                        "item_code": lot["item_code"], "raw_lots": raw})
                out["raw_lots"] += raw
    out["machined"] = list({m["lot"]: m for m in out["machined"]}.values())
    return out


def examples(tables, inputs):
    """ONE complete customer order of EXAMPLE_PRODUCT through the whole chain (a real SO line with an invoice whose
    units all have serials, delivered, whose serial's tree has a supplier-bought motor lot and, if any, a casing lot
    with an outside-processing order). None when there is none."""
    trace = inputs.get("trace") or {}
    configs = {c["sales_order_line_id"]: c for c in tables[CONFIG_TABLE.name]}
    allocs = _index(tables[ALLOCATIONS_TABLE.name], "invoice_line_id")
    ships = {s["shipment_no"]: s for s in tables[SHIPMENTS_TABLE.name]}
    margins = {m["invoice_line_id"]: m for m in tables[MARGINS_TABLE.name]}
    serials = {s["serial_no"]: s for s in inputs["serials"]}
    so_lines = {(s["so_number"], s["order_date"], s["product_code"]): s for s in inputs["so_lines"]}
    osp_of_lot = {o["lot_no"]: o for o in trace.get("osp", []) if o.get("lot_no")}
    po_of_lot = {p["lot_no"]: p for p in trace.get("po_lines", []) if p.get("lot_no") and p.get("po_kind") == "Material"}
    grn_of_lot = {g["lot_no"]: g for g in trace.get("grns", []) if g.get("lot_no") and g.get("creates_lot") == "Y"}
    iqc_of_grn = {i["grn_no"]: i for i in trace.get("iqcs", [])}
    inv_of_lot = _index([i for i in trace.get("supplier_invoices", []) if i.get("invoice_kind") == "Material"], "lot_no")
    lines = sorted((line for line in inputs["invoice_lines"] if line["product_code"] == EXAMPLE_PRODUCT
                    and line["invoice_line_id"] in margins),
                   key=lambda x: (x["invoice_date"], x["invoice_line_id"]))
    fallback = None
    for line in lines:
        mine = allocs.get(line["invoice_line_id"], [])
        if not mine or any(a["serial_no"] is None for a in mine):
            continue
        ship = ships[mine[0]["shipment_no"]]
        so = so_lines.get((line.get("so_number"), line.get("so_date"), line["product_code"]))
        if ship["status"] != DELIVERED or so is None:
            continue
        serial = serials[mine[0]["serial_no"]]
        tree = trace_serial(serial["serial_no"], trace)
        if not tree["as_built"]:
            continue
        osp = next((osp_of_lot[r] for r in tree["raw_lots"] if r in osp_of_lot), None)
        motor_po = po_of_lot.get(tree["motor_lot"])
        found = {"so_line": so, "configuration": configs.get(so["sales_order_line_id"]), "invoice_line": line,
                 "allocations": mine, "shipment": ship, "margin": margins[line["invoice_line_id"]],
                 "serial": serial, "tree": tree, "osp": osp, "motor_po_line": motor_po,
                 "motor_grn": grn_of_lot.get(tree["motor_lot"]),
                 "motor_iqc": iqc_of_grn.get((grn_of_lot.get(tree["motor_lot"]) or {}).get("grn_no")),
                 "motor_invoices": inv_of_lot.get(tree["motor_lot"], []),
                 "order": next((o for o in inputs["orders"] if o["order_no"] == serial["order_no"]), None),
                 "requirements": [r for r in trace.get("requirements", []) if r["order_no"] == serial["order_no"]],
                 "cost_per_pump": serial_costs(inputs.get("costs") or inputs["orders"]).get(serial["order_no"])}
        order = found["order"] or {}
        month = (order.get("released_at") or datetime.combine(line["invoice_date"], time())).strftime("%Y-%m")
        tree_orders = {o["order_no"] for o in inputs["orders"] if o.get("top_order_no") == serial["order_no"]}
        centres = sorted({g["work_centre_code"] for g in inputs["op_logs"] if g["order_no"] in tree_orders})
        found["capacity"] = [c for c in tables[CAPACITY_TABLE.name] if c["month"] == month
                             and c["work_centre_code"] in centres]
        machined = next((m for m in tree["machined"] if "-CS" in m["order_no"]), None) or \
            (tree["machined"][0] if tree["machined"] else None)
        found["machined"] = machined
        found["machined_logs"] = sorted(
            (g for g in inputs["op_logs"] if machined and g["order_no"] == machined["order_no"]),
            key=lambda g: g.get("op_no") or 0)
        if osp and motor_po:
            return found
        fallback = fallback or found
    return fallback


def _d(value):
    return value.strftime("%d-%b-%Y") if hasattr(value, "strftime") else str(value)


def example_lines(ex):
    """The example as short text lines (ids only, no names)."""
    if not ex:
        return [f"  no complete order of {EXAMPLE_PRODUCT} found"]
    so, c, line, ship, m, s = ex["so_line"], ex["configuration"] or {}, ex["invoice_line"], ex["shipment"], \
        ex["margin"], ex["serial"]
    out = [f"  1 order: real SO {so['so_number']} (FY {financial_year(so['order_date'])}) line "
           f"{so['sales_order_line_id']}, customer id {so['customer_id']}, {EXAMPLE_PRODUCT} x {_num(so['quantity']):g}, "
           f"ordered {_d(so['order_date'])}, promised {_d(so.get('delivery_date'))}",
           f"  2 configuration: {c.get('configuration')}; EBOM {c.get('ebom_revision')}, MBOM {c.get('bom_revision')} "
           f"(approved by {c.get('bom_approved_by')} on {_d(c.get('bom_approved_at'))}) -> gate {c.get('gate_status')}"]
    o = ex["order"] or {}
    req = ex["requirements"]
    load = ", ".join(f"{k['work_centre_code']} {float(k['utilisation_pct'] or 0):.0f} %" for k in ex["capacity"][:6])
    out.append(f"  3 plan: serial {s['serial_no']} built on {s['order_no']} (released {_d(o.get('released_at'))}, "
               f"{_num(o.get('planned_qty')):g} planned, {_num(o.get('good_qty')):g} good); {len(req)} frozen "
               f"requirement lines"
               + (f" (e.g. {req[0]['component_item_code']} {float(req[0]['required_qty']):g})" if req else "")
               + "; capacity that month: " + (load or "n/a"))
    mc = ex["machined"]
    if mc:
        ops = ", ".join(f"op {g['op_no']} {g['work_centre_code']}" for g in ex["machined_logs"])
        out.append(f"  4 in-house part: {mc['item_code']} order {mc['order_no']} -> lot {mc['lot']} (raw lot "
                   f"{', '.join(mc['raw_lots']) or 'n/a'}); operations {ops or 'n/a'}")
    t = ex["tree"]
    p, g, i = ex["motor_po_line"], ex["motor_grn"], ex["motor_iqc"]
    if p:
        out.append(f"  5 bought part: motor lot {t['motor_lot']} (motor serial {t['motor_serial']}) <- "
                   f"{p['po_no']}/{p['line_no']} {p['vendor_id']} ordered {_d(p['order_date'])}"
                   + (f" -> {g['grn_no']} {_d(g['received_at'])} accepted {float(g['accepted_qty']):g}" if g else "")
                   + (f" -> {i['inspection_no']} {i['result']}" if i else "")
                   + "".join(f" -> {v['invoice_no']} {float(v['amount_inr']):,.2f} INR ({v['match_status']})"
                             for v in ex["motor_invoices"]))
    else:
        out.append(f"  5 bought part: motor lot {t['motor_lot']} (motor serial {t['motor_serial']}); no supply "
                   f"records for it (run ml/supply_demo.py)")
    osp = ex["osp"]
    if osp:
        out.append(f"  6 subcontracted: {osp['osp_no']} {osp['operation']} of {osp['item_code']} at "
                   f"{osp['vendor_id']} ({osp['dispatch_doc']} {_d(osp['dispatched_at'])} -> {osp['return_doc']} "
                   f"{_d(osp['returned_at'])}) = raw lot {osp['lot_no']} in the casing of this pump")
    else:
        out.append("  6 subcontracted: none in this pump's tree (no raw lot of it has an outside-processing order)")
    out.append(f"  7 as-built: {len(t['as_built'])} lines - pump head lot {t['pump_head_lot']} (order "
               f"{t['subassembly_order']}), motor {t['motor_serial']}; machined lots "
               f"{', '.join(x['lot'] for x in t['machined'])}")
    out.append(f"  8 release: {s['serial_no']} {s['status']} {_d(s.get('released_at'))} at warehouse "
               f"{s.get('location_code')}")
    out.append(f"  9 allocation & shipment: {', '.join(a['allocation_id'] for a in ex['allocations'])} -> "
               f"{ship['shipment_no']} packed {ship['packed_at']:%d-%b-%Y %H:%M}, shipped {ship['shipped_at']:%d-%b-%Y}, "
               f"{ship['carrier']}, {ship['packing_list_doc']}, {ship['status']} {_d(ship['delivered_at'])} "
               f"({ship['delivery_proof_doc']}), promised {_d(ship['promised_date'])}, on time {ship['on_time']}")
    out.append(f"  10 real invoice: {line['invoice_number']} line {line['invoice_line_id']} on {_d(line['invoice_date'])}, "
               f"qty {_num(line['net_quantity']):g}, revenue {float(m['revenue_inr']):,.2f} INR (REAL); simulated cost "
               f"{float(m['simulated_cost_inr']):,.2f} INR (cost per pump {ex['cost_per_pump']:,.2f}, SIMULATED) x factor "
               f"{m['calibration_factor']} = calibrated cost {float(m['calibrated_cost_inr']):,.2f} INR (CALIBRATED, "
               f"OTS-13) -> margin {float(m['margin_inr']):,.2f} INR ({m['margin_pct']} %; uncalibrated "
               f"{float(m['simulated_margin_inr']):,.2f} INR)")
    return out


def real_data_checks(inputs):
    """Checks of the REAL sales data the chain stands on (reported, not rules - real data is never changed):
    {"sale_lines", "linked_to_so_line", "so_lines_over_invoiced", "credit_notes", "credit_notes_with_original"}."""
    in_scope = {s["item_code"] for s in inputs["serials"]}
    so_lines = {(s["so_number"], s["order_date"], s["product_code"]): s for s in inputs["so_lines"]
                if s["product_code"] in in_scope}
    invoiced, linked, sales = {}, 0, 0
    invoice_keys = set()
    for line in inputs["invoice_lines"]:
        if line["product_code"] not in in_scope:
            continue
        if line["document_type"] == "INVOICE":
            sales += 1
            invoice_keys.add((line["invoice_number"], line["product_code"]))
            so = so_lines.get((line.get("so_number"), line.get("so_date"), line["product_code"]))
            if so is not None:
                linked += 1
                key = so["sales_order_line_id"]
                invoiced[key] = invoiced.get(key, 0.0) + _num(line["net_quantity"])
    over = sum(1 for s in so_lines.values() if invoiced.get(s["sales_order_line_id"], 0.0) > _num(s.get("quantity")) + EPS)
    notes = [line for line in inputs["invoice_lines"] if line["product_code"] in in_scope
             and line["document_type"] == "CREDIT_NOTE"]
    with_original = sum(1 for n in notes if ((n.get("original_invoice_number") or n["invoice_number"]),
                                             n["product_code"]) in invoice_keys)
    return {"sale_lines": sales, "linked_to_so_line": linked, "so_lines_over_invoiced": over,
            "credit_notes": len(notes), "credit_notes_with_original": with_original}


def summary(tables, inputs, seconds):
    configs = tables[CONFIG_TABLE.name]
    allocs = tables[ALLOCATIONS_TABLE.name]
    ships = tables[SHIPMENTS_TABLE.name]
    returns = tables[RETURNS_TABLE.name]
    margins = tables[MARGINS_TABLE.name]
    capacity = tables[CAPACITY_TABLE.name]
    mwos = tables[MWO_TABLE.name]
    out = []
    real = real_data_checks(inputs)
    out.append(f"real data: {real['linked_to_so_line']:,} of {real['sale_lines']:,} invoice lines link to one SO line "
               f"(so_number + so_date + product); {real['so_lines_over_invoiced']} SO lines invoiced above the ordered "
               f"qty; {real['credit_notes_with_original']} of {real['credit_notes']} credit note lines find their "
               f"original invoice line")
    blocked = sum(1 for c in configs if c["gate_status"] == BLOCKED)
    by_status = {}
    for c in configs:
        by_status[c["so_line_status"]] = by_status.get(c["so_line_status"], 0) + 1
    out.append(f"configurations: {len(configs)} real SO lines of {len({c['product_code'] for c in configs})} pumps "
               f"({', '.join(f'{k} {v}' for k, v in sorted(by_status.items(), key=lambda kv: str(kv[0])))}); gate "
               f"passed {len(configs) - blocked}, blocked {blocked}; revisions used "
               f"{', '.join(sorted({(c['bom_revision'] or 'none').rsplit('-', 1)[-1] for c in configs}))}")
    over = [c for c in capacity if c["over_capacity"] == "Y"]
    top = max(capacity, key=lambda c: float(c["utilisation_pct"] or 0), default=None)
    out.append(f"capacity: {len(capacity)} work-centre months, {len(over)} over capacity"
               + (f"; highest {top['work_centre_code']} {top['month']} {float(top['utilisation_pct']):.1f} % planned "
                  f"({float(top['actual_utilisation_pct']):.1f} % actual)" if top else ""))
    serial_units = sum(1 for a in allocs if a["serial_no"])
    no_serial = sum(float(a["qty"]) for a in allocs if not a["serial_no"])
    out.append(f"allocations: {len(margins)} real invoice lines on {len(ships)} invoices, "
               f"{serial_units + no_serial:,.0f} units = {serial_units:,} released serials + {no_serial:,.0f} without a "
               f"serial ({sum(1 for a in allocs if not a['serial_no'])} lines); released serials not sold by the stock "
               f"date {sum(1 for s in inputs['serials'] if s.get('status') == RELEASED) - serial_units:,}")
    delivered = [s for s in ships if s["status"] == DELIVERED]
    judged = [s for s in delivered if s["on_time"] is not None]
    on_time = sum(1 for s in judged if s["on_time"] == "Y")
    inv_ok = [s for s in ships if s["invoiced_by_promised"] is not None]
    out.append(f"shipments: {len(ships)} ({len(delivered)} delivered, {len(ships) - len(delivered)} in transit); "
               f"on time {on_time} of {len(judged)} = {_pct(on_time, len(judged))} % (simulated delivery vs real "
               f"promised date); REAL invoice date on or before the promised date "
               f"{_pct(sum(1 for s in inv_ok if s['invoiced_by_promised'] == 'Y'), len(inv_ok))} %")
    kinds = {}
    for r in returns:
        kinds[r["kind"]] = kinds.get(r["kind"], 0.0) + float(r["qty"])
    out.append(f"returns / warranty: {len({r['credit_note_line_id'] for r in returns})} real credit note lines, "
               f"{sum(float(r['qty']) for r in returns):g} units ({sum(1 for r in returns if r['serial_no'])} linked to "
               f"a serial); kinds: {', '.join(f'{k} {v:g}' for k, v in sorted(kinds.items())) or 'none'}; field "
               f"feedback {len(tables[FEEDBACK_TABLE.name])}")
    cnc = [w for w in mwos if w["work_centre_code"]]
    spares = sum(float(w["spare_parts_cost_inr"]) for w in mwos)
    out.append(f"maintenance: {len(mwos)} work orders ({len(cnc)} on the production lathes, downtime "
               f"{sum(w['downtime_min'] for w in mwos):,} min, spare parts {spares:,.0f} INR); production operations "
               f"in the 7 days after a lathe fault {sum(w['affected_operations'] for w in cnc):,}")
    rev = sum(float(m["revenue_inr"]) for m in margins)
    cov = sum(float(m["covered_revenue_inr"]) for m in margins)
    sim = sum(float(m["simulated_cost_inr"]) for m in margins)
    cal = sum(float(m["calibrated_cost_inr"]) for m in margins)
    out.append(f"margins: revenue {rev:,.0f} INR (REAL), of it with a cost {cov:,.0f} INR; calibrated cost {cal:,.0f} "
               f"INR (CALIBRATED, {COST_SHARE_OF_PRICE:.0%} of the real price, OTS-13) -> margin {cov - cal:,.0f} INR = "
               f"{_pct(cov - cal, cov)} %; uncalibrated simulated cost {sim:,.0f} INR -> {cov - sim:,.0f} INR = "
               f"{_pct(cov - sim, cov)} %; real credit notes {sum(float(m['credit_notes_inr']) for m in margins):,.0f} INR")
    calibration = tables[CALIBRATION_TABLE.name]
    factors = sorted((float(c["calibration_factor"]), c["product_code"]) for c in calibration
                     if c["calibration_factor"] is not None)
    if factors:
        median = factors[len(factors) // 2][0] if len(factors) % 2 else \
            (factors[len(factors) // 2 - 1][0] + factors[len(factors) // 2][0]) / 2
        low = [f"{code} {f:.3f}" for f, code in factors if f < FACTOR_FLAG[0]]
        high = [f"{code} {f:.2f}" for f, code in factors if f > FACTOR_FLAG[1]]
        out.append(f"cost calibration: {len(factors)} of {len(calibration)} pumps have a factor; min {factors[0][0]:.3f} "
                   f"({factors[0][1]}), median {median:.3f}, max {factors[-1][0]:.2f} ({factors[-1][1]}); "
                   f"{sum(1 for f, _ in factors if f < 1)} pumps had a simulated cost above 70 % of the real price "
                   f"(factor < 1), {sum(1 for f, _ in factors if f > 1)} below it")
        out.append(f"  factor < {FACTOR_FLAG[0]} (simulated cost more than 5 x the 70 % target): {', '.join(low) or 'none'}")
        out.append(f"  factor > {FACTOR_FLAG[1]:g} (simulated cost less than a fifth of the 70 % target): {', '.join(high) or 'none'}")
    missing = [c for c in calibration if c["calibration_factor"] is None]
    if missing:
        out.append(f"  no factor: {', '.join(c['product_code'] + ' (' + c['note'] + ')' for c in missing)}")
    out.append(f"example ({EXAMPLE_PRODUCT}, one customer order through the chain):")
    out += example_lines(examples(tables, inputs))
    out.append(f"built in {seconds:.1f} s")
    return out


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


def _floats(rows, *columns):
    for row in rows:
        for c in columns:
            if row.get(c) is not None:
                row[c] = float(row[c])
    return rows


def read_inputs(engine):
    """Everything build() needs from ss_gold - read only."""
    have = set(read_frame(engine, "SELECT TABLE_NAME AS t FROM information_schema.TABLES "
                                  "WHERE TABLE_SCHEMA = :db", {"db": GOLD_DB})["t"])
    missing = [t for t in READS + REAL_READS if t not in have]
    if missing:
        raise SystemExit(f"Tables missing ({', '.join(missing)}) - run ml/bom_demo.py, ml/production_demo.py and the "
                         f"Machine Health step first.")
    q = lambda sql, params=None: _records(read_frame(engine, sql, params))   # noqa: E731
    serials = _plain(q("SELECT serial_no, order_no, item_code, status, released_at, location_code FROM sim_serials"),
                     datetimes=("released_at",))
    scope = "(SELECT DISTINCT item_code FROM sim_serials)"
    so_lines = _plain(q(f"""
        SELECT s.sales_order_line_id, s.so_number, s.order_date, s.delivery_date, s.customer_id, s.product_id,
               p.product_code, s.quantity, s.status, s.item_description
        FROM fact_sales_order_lines s JOIN dim_products p ON p.product_id = s.product_id
        WHERE p.product_code IN {scope}"""), dates=("order_date", "delivery_date"))
    _floats(so_lines, "quantity")
    invoice_lines = _plain(q(f"""
        SELECT f.invoice_line_id, f.document_type, f.invoice_number, f.invoice_date, f.so_number, f.so_date,
               f.customer_id, f.product_id, p.product_code, f.net_quantity, f.net_taxable_value, f.sale_type,
               f.note_number, f.note_date, f.original_invoice_number, f.issue_reason
        FROM fact_invoice_lines f JOIN dim_products p ON p.product_id = f.product_id
        WHERE p.product_code IN {scope}"""), dates=("invoice_date", "so_date", "note_date"))
    _floats(invoice_lines, "net_quantity", "net_taxable_value")
    variants = q(f"SELECT * FROM sim_product_variants WHERE product_code IN {scope}")
    boms = _plain(q(f"SELECT * FROM sim_bom_headers WHERE parent_item_code IN {scope}"),
                  dates=("effective_from", "effective_to", "approved_at"))
    # 18-Dec: not every order and operation log (180,000 / 700,000 rows at full size): the orders and logs of the
    # example product's trees, the logs on the Machine Health machines (maintenance), the cost of each finished
    # order's tree and the monthly load per work centre grouped by MySQL
    example_tree = ("(SELECT o.order_no FROM sim_production_orders o JOIN sim_production_orders t "
                    "ON t.order_no = o.top_order_no WHERE t.item_code = :ex)")
    orders = _plain(q(f"""
        SELECT order_no, order_level, item_code, parent_order_no, top_order_no, bom_id, planned_qty, good_qty,
               order_date, released_at, actual_material_cost_inr, actual_operation_cost_inr
        FROM sim_production_orders WHERE order_no IN {example_tree}""", {"ex": EXAMPLE_PRODUCT}),
                    datetimes=("released_at",), dates=("order_date",))
    _floats(orders, "actual_material_cost_inr", "actual_operation_cost_inr", "good_qty")
    costs = q("""
        SELECT f.order_no, f.order_level, f.order_no AS top_order_no, f.good_qty, f.actual_material_cost_inr,
               t.ops AS actual_operation_cost_inr
        FROM sim_production_orders f
        JOIN (SELECT top_order_no, SUM(actual_operation_cost_inr) AS ops FROM sim_production_orders
              GROUP BY top_order_no) t ON t.top_order_no = f.order_no
        WHERE f.order_level = 'Finished product'""")
    _floats(costs, "actual_material_cost_inr", "actual_operation_cost_inr", "good_qty")
    op_logs = _plain(q(f"""
        SELECT log_id, order_no, op_no, work_centre_code, machine_id, setup_start, run_start, run_end,
               planned_setup_min, planned_run_min, actual_setup_min, actual_run_min, downtime_min, good_qty, scrap_qty
        FROM sim_operation_logs WHERE machine_id IS NOT NULL OR order_no IN {example_tree}""",
                       {"ex": EXAMPLE_PRODUCT}), datetimes=("setup_start", "run_start", "run_end"))
    load = q("""
        SELECT work_centre_code, YEAR(COALESCE(setup_start, run_start)) AS year,
               MONTH(COALESCE(setup_start, run_start)) AS month, COUNT(*) AS operations,
               SUM(COALESCE(planned_setup_min, 0) + COALESCE(planned_run_min, 0)) AS planned_min,
               SUM(COALESCE(actual_setup_min, 0) + COALESCE(actual_run_min, 0) + COALESCE(downtime_min, 0))
                   AS actual_min
        FROM sim_operation_logs
        GROUP BY work_centre_code, YEAR(COALESCE(setup_start, run_start)), MONTH(COALESCE(setup_start, run_start))""")
    _floats(load, "planned_min", "actual_min")
    work_centres = q("SELECT * FROM sim_work_centres")
    machines = q("SELECT * FROM sim_machines")
    events = _plain(q("SELECT * FROM sim_machine_events"), datetimes=("event_time",))
    runs = _plain(q("SELECT run_id, machine_id, product_code, run_start, run_end FROM sim_production_runs"),
                  datetimes=("run_start", "run_end"))
    role_texts = {}
    for sql, where in (("SELECT DISTINCT approved_by AS t FROM sim_bom_headers", "sim_bom_headers.approved_by"),
                       ("SELECT DISTINCT approved_by AS t FROM sim_deviations", "sim_deviations.approved_by"),
                       ("SELECT DISTINCT approved_by AS t FROM sim_engineering_changes",
                        "sim_engineering_changes.approved_by"),
                       ("SELECT DISTINCT inspector_role AS t FROM sim_incoming_inspections",
                        "sim_incoming_inspections.inspector_role"),
                       ("SELECT DISTINCT CONCAT(SUBSTRING_INDEX(operator_code, '-', 1), '-') AS t "
                        "FROM sim_operation_logs", "sim_operation_logs.operator_code")):
        table = sql.split("FROM ")[1].split()[0]
        if table in have:
            for t in read_frame(engine, sql)["t"]:
                if t is not None and t == t:
                    role_texts[str(t)] = where
    stock_date = read_frame(engine, "SELECT MAX(report_date) AS d FROM fact_stock_ledger "
                                    "WHERE report_date <= CURDATE()")["d"].iloc[0]
    if hasattr(stock_date, "to_pydatetime"):
        stock_date = stock_date.to_pydatetime()
    stock_date = stock_date.date() if isinstance(stock_date, datetime) else stock_date
    # the example's trace: as-built of the example product, the lots and issues of its trees, the requirements of
    # its orders, and the supply records if the supply demo was run (18-Dec: only the example product's trees; the
    # as-built of the returned serials is read after the returns are known - as_built_of)
    def as_built_of(serial_nos):
        out = []
        for k in range(0, len(serial_nos), 2000):
            part = ", ".join(f"'{s}'" for s in serial_nos[k:k + 2000] if re.fullmatch(r"[A-Za-z0-9_-]+", s))
            if part:
                out += q(f"""SELECT serial_no, line, role, component_item_code, lot_no, qty, component_serial
                             FROM sim_as_built_lines WHERE serial_no IN ({part})""")
        return out
    has_issues = "sim_material_issues" in have
    trace = {
        "as_built": _plain(q("""SELECT a.serial_no, a.line, a.role, a.component_item_code, a.lot_no, a.qty,
                                       a.component_serial
                                FROM sim_as_built_lines a JOIN sim_serials s ON s.serial_no = a.serial_no
                                WHERE s.item_code = :ex""", {"ex": EXAMPLE_PRODUCT}))
        if "sim_as_built_lines" in have else [],
        "lots": q(f"""SELECT lot_no, item_code, lot_kind, source_order_no, supplier_id FROM sim_material_lots
                      WHERE source_order_no IN {example_tree}
                         OR lot_no IN (SELECT lot_no FROM sim_material_issues WHERE order_no IN {example_tree})""",
                  {"ex": EXAMPLE_PRODUCT}) if "sim_material_lots" in have and has_issues else [],
        "issues": q(f"SELECT order_no, item_code, lot_no FROM sim_material_issues WHERE order_no IN {example_tree}",
                    {"ex": EXAMPLE_PRODUCT}) if has_issues else [],
        "requirements": q(f"""SELECT r.order_no, r.line_no, r.component_item_code, r.required_qty
                              FROM sim_order_requirements r JOIN sim_production_orders o ON o.order_no = r.order_no
                              WHERE o.item_code = '{EXAMPLE_PRODUCT}'""") if "sim_order_requirements" in have else [],
    }
    for key, table, sql, dt in (
            ("osp", "sim_outside_process_orders", "SELECT * FROM sim_outside_process_orders",
             ("dispatched_at", "returned_at")),
            ("po_lines", "sim_purchase_order_lines", "SELECT * FROM sim_purchase_order_lines", ()),
            ("grns", "sim_goods_receipts", "SELECT * FROM sim_goods_receipts", ("received_at",)),
            ("iqcs", "sim_incoming_inspections", "SELECT * FROM sim_incoming_inspections", ("inspected_at",)),
            ("supplier_invoices", "sim_supplier_invoices", "SELECT * FROM sim_supplier_invoices", ())):
        trace[key] = _plain(q(sql), datetimes=dt) if table in have else []
    return {"stock_date": stock_date, "serials": serials, "so_lines": so_lines, "invoice_lines": invoice_lines,
            "variants": variants, "boms": boms, "orders": orders, "op_logs": op_logs, "work_centres": work_centres,
            "machines": machines, "events": events, "runs": runs, "role_texts": role_texts, "known_tables": have,
            "as_built": as_built_of if "sim_as_built_lines" in have else [], "trace": trace, "costs": costs,
            "op_load": load}


def write_tables(tables, engine, only=None):
    """DROP + CREATE + INSERT of this command's own sim_* tables (TABLES), only inside ss_gold: every table name
    passes db.check_target first and the connection must really be on ss_gold. Nothing else is touched (no real
    table, no other generator's table, not ml_run_log). only (24-Dec): just these of TABLES. Returns {table name:
    rows in the table}."""
    chosen = [t for t in TABLES if only is None or t in only]
    for table in chosen:
        check_target(GOLD_DB, table.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), chosen[0].name)
        for table in chosen:
            run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, table.create_sql())
            insert_rows(conn, table, tables[table.name])
        return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                for table in chosen}


def run_work_orders(dry_run=False, out=print):
    """24-Dec: only the maintenance work orders (rule OTS-11) from the machine events, runs and operation logs as they
    are now - the same rows a full run makes; checked with rule 8. Returns the rows."""
    engine = gold_engine()
    try:
        q = lambda sql: _records(read_frame(engine, sql))   # noqa: E731
        inputs = {
            "events": _plain(q("SELECT * FROM sim_machine_events"), datetimes=("event_time",)),
            "machines": q("SELECT * FROM sim_machines"),
            "runs": q("SELECT run_id, machine_id, product_code FROM sim_production_runs"),
            "work_centres": q("SELECT * FROM sim_work_centres"),
            "op_logs": _plain(q("SELECT log_id, order_no, work_centre_code, machine_id, setup_start, good_qty, scrap_qty, "
                                "downtime_min FROM sim_operation_logs WHERE machine_id IS NOT NULL"),
                              datetimes=("setup_start",))}
        rows = _maintenance(inputs["events"], inputs["machines"], inputs["runs"], inputs["work_centres"],
                            inputs["op_logs"])
        problems = []
        _verify_maintenance(rows, inputs, lambda rule, message: problems.append(f"rule {rule}: {message}"))
        if problems:
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The checks found {len(problems)} problem(s) - nothing written.")
        out(f"Checks: rule 8 holds; {len(rows)} maintenance work orders for {len(inputs['events'])} machine events.")
        if dry_run:
            out("--dry-run: nothing written to MySQL.")
        else:
            counts = write_tables({MWO_TABLE.name: rows}, engine, only=[MWO_TABLE])
            out(f"Wrote into {GOLD_DB}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        return rows
    finally:
        engine.dispose()


def run(dry_run=False, out=print):
    """Read ss_gold, build the dataset, check it and (unless dry_run) write it. Returns the tables."""
    started = clock.time()
    engine = gold_engine()
    try:
        inputs = read_inputs(engine)
        out(f"Read ss_gold: {len(inputs['serials']):,} serials of {len({s['item_code'] for s in inputs['serials']})} "
            f"products, {len(inputs['so_lines']):,} real SO lines, {len(inputs['invoice_lines']):,} real invoice / note "
            f"lines, {len(inputs['events'])} machine events; stock date {inputs['stock_date']}")
        tables = build(inputs)
        for line in summary(tables, inputs, clock.time() - started):
            out(line)
        problems = verify(tables, inputs)
        if problems:
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The checks found {len(problems)} problem(s) - nothing written.")
        out("Checks: rules 0-9 hold (roles and handoffs, configurations, capacity, allocations, shipments, returns, "
            "field feedback, maintenance, margins).")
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
        description="Make the SYNTHETIC customer-order-to-sale chain of the in-scope pumps (sim_* tables in ss_gold).")
    parser.add_argument("--dry-run", action="store_true", help="build and check, write nothing into MySQL")
    parser.add_argument("--work-orders-only", action="store_true",
                        help="make only sim_maintenance_work_orders again (after a new run_ml step maintenance)")
    args = parser.parse_args()
    (run_work_orders if args.work_orders_only else run)(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
