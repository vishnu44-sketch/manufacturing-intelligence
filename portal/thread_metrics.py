"""Thread metrics (16-Dec): cost rollup, dashboard metrics and make-or-buy on the SYNTHETIC production digital thread of
SS Manufacturing (a generic trochoid pump maker - every sim_ row is generated, none is real data of any company), with
the REAL invoice freight and the REAL stock date beside them.

Read-only: fixed SQL through warehouse.run_select_params as the read-only user, no AI call, nothing written. The
tables are read whole (the largest are about 35,000 rows) and kept CACHE_SECONDS; the worked-out replies are kept as
long. The filters are applied in Python, so no typed value reaches the SQL except as a driver parameter. The views are
in thread_metrics_api.py. Every formula is in METRIC_DEFINITIONS (also GET /api/thread/definitions and
docs_design/thread_metrics.md).

What is read (docs_design/production_thread_data_model.md, supply_paths_data_model.md, order_to_sale_model.md):
- needed (else ready false): sim_items, sim_bom_headers, sim_mbom_lines (BOM demo); sim_production_orders,
  sim_operation_logs, sim_work_centres, sim_material_issues, sim_material_lots, sim_routing_operations (production demo)
- optional parts (without them the part is null / not checked and named in "missing_optional"):
  requirements (sim_order_requirements, sim_mbom_substitutes), serials (sim_serials, sim_as_built_lines),
  supply (sim_purchase_order_lines, sim_goods_receipts, sim_incoming_inspections, sim_outside_process_orders,
  sim_supplier_invoices, sim_suppliers, sim_subcontractors), order_to_sale (sim_serial_allocations, sim_shipments,
  sim_cost_calibration, sim_capacity_plan), real_invoices (fact_invoice_lines), real_stock (fact_stock_ledger)
- the material plan (shortages) comes from portal/materials.overview() (its own reads and cache).

The cost elements (ELEMENTS; the split is a partition: the elements add up to the total, nothing counted twice):
raw_material, purchased_components, outside_processing, labour, machine_time, inspection_test, assembly, packaging,
rework, scrap - and freight, which is outside the production total (it is REAL and only known for sold pumps).
- Material is followed down the lots: an issue from a made lot (a pump head, a machined part) is split like the
  order that made the lot (its material per good unit); an issue from a supplier lot by the item: raw stock ->
  raw_material, a carton / tape line of the MBOM -> packaging, any other bought item -> purchased_components. The
  outside-processing share of a supplier lot = its service invoices / (material + service invoices) - pro rata.
- The material in scrapped units (sim_production_orders.scrap_material_cost_inr) is moved from the other elements of
  the order (pro rata) to scrap; 'Rework replacement' issues are rework.
- Operations by work centre: kind 'machine' -> machine_time; 'inspection' / 'test' -> inspection_test; ASSY-* ->
  assembly; PACK-* -> packaging; any other manual centre (saw, deburr) -> labour. Inside each log: rework minutes =
  reworked units x planned run minutes per unit x 1.5 -> rework; run minutes of the units that were scrapped at this
  or a later operation of the order -> scrap.
- Planned = standard: the order's MBOM lines x good output x the standard cost (sim_items.std_cost_inr; a made
  component split by its own MBOM; the BOM scrap allowance gross - net -> scrap; the outside-processing share of an
  outside-processed raw item = the subcontractor's service_share_pct) + the planned operation cost of every log
  (sim_operation_logs.planned_cost_inr). Planned rework is 0 and planned freight is null (no standard exists).
- A finished pump = its finished-product order's material + the operations of every order of its tree (top_order_no)
  - the same basis as /api/production/cost and the order-to-sale margins.

cost_version = "data <stock date> | bom <time> | production <time> | supply <time> | order-to-sale <time>": the REAL
stock date (fact_stock_ledger) and the time each generator wrote its tables (information_schema create_time).

Errors: a value that cannot be one raises BadRequest (400); an unknown product / order / serial / item NotFound (404);
MySQL down Unavailable (503 MYSQL_DOWN). Without a needed table every reply is ready false with not_ready - never a
500. Every reply says "synthetic": true (freight, the stock date, the promised dates and the material plan's stock
and forecast are real; each metric says "real_or_synthetic").

Reply shapes (every key is always there; lists may be empty; money in INR, rounded to 2 places):

Common: {"ready": bool, "synthetic": true, "error": str|null, "note": str,
         "not_ready": null | {"text", "command", "missing_tables": [str]},
         "sources": {"production", "requirements", "serials", "supply", "order_to_sale", "real_invoices",
                     "real_stock": bool}, "missing_optional": [str],
         "cost_version": str|null, "cost_version_parts": {"stock_date", "bom", "production", "supply",
                                                          "order_to_sale"}|null, "as_of": 'YYYY-MM-DD'|null}

GET /api/thread/cost?product=FG00849 | ?order=PO-TP-0015 | ?serial=SN-TP-0015-001 | (none: every product)
  ->  common + {
  "request": {"product", "order", "serial"}, "scope": "all"|"product"|"order"|"serial",
  "product_code", "description", "item_code" (the order's item), "orders" (top orders in scope), "units" (good units),
  "elements": [{"key", "label", "planned_inr", "actual_inr", "variance_inr", "variance_pct",
                "planned_per_unit_inr", "actual_per_unit_inr", "note"}]   (ELEMENTS order; freight last, planned null),
  "totals": {"planned_inr", "actual_inr", "variance_inr", "variance_pct", "planned_per_unit_inr",
             "actual_per_unit_inr", "freight_per_unit_inr", "actual_with_freight_per_unit_inr"}
            (the totals exclude freight),
  "calibration": null | {"factor", "planned_per_unit_inr", "actual_per_unit_inr", "calibrated_planned_per_unit_inr",
                         "calibrated_actual_per_unit_inr", "stored_simulated_cost_per_unit_inr",
                         "stored_calibrated_cost_per_unit_inr", "target_share", "calibrated_on", "note"},
  "freight": {"known": bool, "per_unit_inr", "total_inr", "units_allocated", "units_with_freight", "invoice_lines",
              "coverage_pct", "note"},
  "per_order": [{"order_no", "order_date", "good_qty", "planned_inr", "actual_inr", "variance_inr", "variance_pct",
                 "planned_per_unit_inr", "actual_per_unit_inr"}]  (product scope; newest first, at most LIST_LIMIT),
  "per_order_total": int,
  "tree": [{"order_no", "order_level", "item_code", "parent_order_no", "good_qty", "scrap_qty", "rework_qty",
            "planned_material_inr", "actual_material_inr", "planned_operation_inr", "actual_operation_inr"}]
          (order / serial scope: every order of the tree),
  "serial": null | {"serial_no", "order_no", "status", "released_at", "own_lots": [{"lot_no", "item_code", "qty",
                    "actual_inr", "order_average_inr", "difference_inr"}], "note"},
  "products": [{"product_code", "description", "orders", "units", "planned_per_unit_inr", "actual_per_unit_inr",
                "variance_pct", "calibration_factor"}]  (scope all),
  "reconciliation": {
     "lots": {"checked": bool, "total", "matched", "explained", "problems", "shown", "rows": [{"lot_no", "item_code",
              "supplier_id", "supply_policy", "po_no", "po_line_no", "ordered_qty", "delivered_qty", "accepted_qty",
              "lot_qty", "billed_qty", "material_invoice_inr", "service_invoice_inr", "osp_no", "invoices": [str],
              "status": "matched"|"matched_explained"|"no_purchase_order"|"no_receipt"|"no_invoice"|"mismatch",
              "note"}]},
     "material_usage": {"checked": bool, "orders", "lines", "lines_over", "lines_under", "shown",
              "orders_rows": [{"order_no", "order_level", "item_code", "lines", "lines_over", "lines_under",
                               "required_qty", "issued_qty"}],
              "lines_rows": [{"order_no", "line_no", "component_item_code", "role", "uom", "required_qty",
                              "issued_qty", "assembly_loss_qty", "rework_qty", "variance_qty", "variance_pct",
                              "status": "as_required"|"over"|"under"}]  (order / serial scope only)}},
  "notes": [str], "definitions": {key: METRIC_DEFINITIONS[key]} (the cost keys)}

GET /api/thread/metrics?product=&from=YYYY-MM-DD&to=YYYY-MM-DD  ->  common + {
  "filters": {"product", "from", "to"},
  "metrics": [{"key", "label", "section", "value": number|null, "unit", "values": {name: number|null},
               "formula", "source_tables": [str], "refresh_point", "real_or_synthetic", "note": str|null,
               "breakdown": [{...}]}]}  (METRIC_KEYS order; breakdown rows at most BREAKDOWN_LIMIT, top lists TOP_N)
  keys: shortages, supplier_lead_time, vendor_held_stock, incoming_rejection, operation_cycle_time, wip_age,
  first_pass_yield, final_yield, scrap_rate, scrap_cost, rework_rate, schedule_adherence, delivery_adherence,
  cost_variance, top_delays_product, top_delays_operation, top_overruns_product, top_overruns_operation.

GET /api/thread/make-or-buy?item=MC-TPCS-RM0011 | ?product=FG00849 | (none: every machined component)  ->  common + {
  "request": {"item", "product"}, "assumptions": [{"key", "statement", "value"}], "assumption_note": str,
  "capacity": {"work_centres": [{"work_centre_code", "months", "avg_utilisation_pct", "max_utilisation_pct",
               "avg_actual_utilisation_pct", "max_actual_utilisation_pct"}], "peak_utilisation_pct", "window"},
  "total", "shown", "truncated",
  "items": [{"item_code", "description", "role", "raw_item_code", "products": [str], "orders", "good_qty",
             "started_qty", "annual_good_qty",
             "in_house": {"material_per_piece_inr", "operation_per_piece_inr", "cost_per_piece_inr",
                          "elements_per_piece": {element: inr}, "scrap_pct", "rework_pct",
                          "lead_time_route_days", "lead_time_actual_days", "cnc_hours_per_month",
                          "cnc_share_pct", "cnc_peak_utilisation_pct"},
             "buy": {"assumption": true, "label", "supplier_id", "supplier_name", "quote_factor", "quote_per_piece_inr",
                     "freight_per_piece_inr", "incoming_inspection_per_piece_inr", "total_per_piece_inr",
                     "lead_time_days", "incoming_rejection_pct", "rejection_basis"},
             "comparison": {"cost_difference_per_piece_inr", "cost_difference_pct", "annual_cost_difference_inr",
                            "lead_time_difference_days", "quality": str, "capacity": str},
             "recommendation": {"decision", "text", "reasons": [str]}}]}

GET /api/thread/definitions  ->  {"ready": true, "synthetic": true, "error": null, "elements": [{"key", "label"}],
  "definitions": [{"key", "label", "unit", "formula", "source_tables", "refresh_point", "real_or_synthetic"}]}
"""
import datetime
import decimal
import hashlib
import logging
import math
import re
import threading
import time
from collections import defaultdict

from . import materials
from .rag import warehouse

log = logging.getLogger(__name__)

CORE_TABLES = ("sim_items", "sim_bom_headers", "sim_mbom_lines", "sim_production_orders", "sim_operation_logs",
               "sim_work_centres", "sim_material_issues", "sim_material_lots", "sim_routing_operations")
OPTIONAL = {
    "requirements": ("sim_order_requirements", "sim_mbom_substitutes"),
    "serials": ("sim_serials", "sim_as_built_lines"),
    "supply": ("sim_purchase_order_lines", "sim_goods_receipts", "sim_incoming_inspections",
               "sim_outside_process_orders", "sim_supplier_invoices", "sim_suppliers", "sim_subcontractors"),
    "order_to_sale": ("sim_serial_allocations", "sim_shipments", "sim_cost_calibration", "sim_capacity_plan"),
    "real_invoices": ("fact_invoice_lines",),
    "real_stock": ("fact_stock_ledger",),
}
GENERATE_COMMAND = "python ml/production_demo.py"
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 200_000
LIST_LIMIT = 200
BREAKDOWN_LIMIT = 50
TOP_N = 10
MOB_LIMIT = 100
EPS = 1e-6
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
LEVEL_ORDER = (FINISHED, SUBASSEMBLY, MACHINED)
OPEN_STATUSES_EXCLUDED = ("Closed", "Completed")
MATERIAL = "Material"
REWORK_REASON = "Rework replacement"
RETURN_KIND = "Return from outside processing"
NORMAL_REASONS = ("Normal", "Replacement for scrap")
LOSS_REASON = "Assembly loss"
NOT_APPROVED = ("Proposed", "Draft", "Rejected", "Withdrawn")
PACKAGING_WORDS = ("carton", "tape", "packing", "packaging")
REWORK_TIME_FACTOR = 1.5          # the generator's rework rule: 1.5 x the planned run time per reworked unit

# make-or-buy: the buy option is an ASSUMPTION (no real quote exists)
BUY_FACTOR_MIN, BUY_FACTOR_MAX = 0.9, 1.4
BUY_LEAD_MIN, BUY_LEAD_MAX = 21, 35
FREIGHT_SHARE = 0.03              # inbound freight of a bought part, share of the quote
INSPECTION_SHARE = 0.02           # incoming inspection when the part has no own inspection operation
QUEUE_MIN_PER_OP = 45             # queue between operations in the route lead time (the generator: 0 - 90 minutes)
COST_MARGIN_PCT = 5.0             # a cost difference under this is "no clear difference"
CAPACITY_TIGHT_PCT = 85.0         # CNC utilisation from which capacity counts as tight
WINDOW_DAYS = 365                 # "last 12 months" before the stock date
ASSUMPTION_NOTE = "Assumption - replace with a real quote."

ELEMENTS = (("raw_material", "Raw material"), ("purchased_components", "Purchased components"),
            ("outside_processing", "Outside processing"), ("labour", "Labour (manual operations)"),
            ("machine_time", "Machine time (CNC)"), ("inspection_test", "Inspection and test"),
            ("assembly", "Assembly"), ("packaging", "Packaging"), ("rework", "Rework"), ("scrap", "Scrap"),
            ("freight", "Freight"))
PRODUCTION_ELEMENTS = tuple(k for k, _ in ELEMENTS if k != "freight")

MYSQL_DOWN = "The production thread records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated production records have not been generated yet, so there is nothing to show. An admin "
             "makes them with: python ml/bom_demo.py, then python ml/production_demo.py (and for the supply and "
             "sales parts python ml/supply_demo.py and python ml/order_to_sale_demo.py).")
SYNTHETIC_NOTE = ("Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard "
                  "costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. "
                  "Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the "
                  "material plan. Each metric says which.")
WIP_NOTE = ("No work in progress: every simulated order is anchored on a finished-goods receipt that has already "
            "happened, so all orders are Closed or Completed. Open orders appear here once unanchored orders are "
            "added.")
FREIGHT_NOTE = ("Freight = the REAL freight_amount of the invoice line each pump was allocated to (sim_serial_"
                "allocations), per unit of that line. 0 means the invoice billed no separate freight. Pumps not yet "
                "allocated to an invoice (in stock, held, scrapped) have no freight; the actual carrier cost is not "
                "in the data.")
CALIBRATION_NOTE = ("The calibration factor (sim_cost_calibration, rule OTS-13) scales the simulated cost to 70 % of "
                    "the real average price - a project assumption, not a real cost. It is shown beside the element "
                    "split, never mixed into it.")
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_ORDER = "Choose a production order number like PO-TP-0015 (or PO-TP-0015-SA)."
BAD_SERIAL = "Choose a serial number like SN-TP-0015-001."
BAD_ITEM = "Choose a machined component code, e.g. MC-TPCS-RM0011."
BAD_DATE = "Give dates as YYYY-MM-DD, e.g. 2026-04-01."
BAD_RANGE = "The 'from' date must be on or before the 'to' date."
ONE_SCOPE = "Give only one of product, order or serial."
NO_PRODUCT = "There are no production orders of finished product {code}."
NO_ORDER = "There is no production order {code} in the production records."
NO_SERIAL = "There is no serial number {code} in the production records."
NO_SERIALS_TABLE = "The serial numbers (sim_serials) have not been generated, so a serial cannot be costed."
NO_ITEM = "{code} is not a machined component with production orders."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
ORDER_NO = re.compile(r"PO-[A-Z0-9][A-Z0-9._-]{0,39}")
SERIAL_NO = re.compile(r"SN-[A-Z0-9][A-Z0-9._-]{0,39}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")

R_BOM = "when ml/bom_demo.py runs"
R_PROD = "when ml/production_demo.py runs"
R_SUPPLY = "when ml/supply_demo.py runs"
R_OTS = "when ml/order_to_sale_demo.py runs"
R_REAL_INV = "real data load (fact_invoice_lines)"
R_REAL_STOCK = "real data load (fact_stock_ledger)"
R_PLAN = ("when ml/bom_demo.py runs, when the demand forecast runs (manage.py run_ml) or at a real data load "
          "(stock report)")


def _d(label, unit, formula, source_tables, refresh_point, real_or_synthetic="synthetic"):
    return {"label": label, "unit": unit, "formula": formula, "source_tables": list(source_tables),
            "refresh_point": refresh_point, "real_or_synthetic": real_or_synthetic}


# every displayed number: label, unit, formula (plain text), source tables, refresh point, real or synthetic
METRIC_DEFINITIONS = {
    # ---- the cost rollup ----
    "cost_version": _d(
        "Cost version", "text",
        "data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote "
        "its tables>. Two replies with the same cost version used the same records.",
        ["fact_stock_ledger", "information_schema.tables"], f"{R_REAL_STOCK}; {R_BOM}; {R_PROD}; {R_SUPPLY}; {R_OTS}",
        "real + synthetic"),
    "cost_raw_material": _d(
        "Raw material", "INR",
        "Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined "
        "parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the "
        "share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).",
        ["sim_material_issues", "sim_material_lots", "sim_production_orders", "sim_mbom_lines", "sim_items"],
        f"{R_PROD}; {R_BOM}"),
    "cost_purchased_components": _d(
        "Purchased components", "INR",
        "Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, "
        "grease) "
        "at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM "
        "quantity (net) x standard cost.",
        ["sim_material_issues", "sim_material_lots", "sim_mbom_lines", "sim_items"], f"{R_PROD}; {R_BOM}"),
    "cost_outside_processing": _d(
        "Outside processing", "INR",
        "Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro "
        "rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the "
        "subcontractor's service share (sim_subcontractors.service_share_pct).",
        ["sim_supplier_invoices", "sim_material_lots", "sim_material_issues", "sim_subcontractors"],
        f"{R_SUPPLY}; {R_PROD}"),
    "cost_labour": _d(
        "Labour (manual operations)", "INR",
        "Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes "
        "(setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and "
        "scrap "
        "minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate "
        "(= sim_production_orders.planned_operation_cost_inr summed over the logs).",
        ["sim_operation_logs", "sim_work_centres"], R_PROD),
    "cost_machine_time": _d(
        "Machine time (CNC)", "INR",
        "The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).",
        ["sim_operation_logs", "sim_work_centres"], R_PROD),
    "cost_inspection_test": _d(
        "Inspection and test", "INR",
        "The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak "
        "and run test).", ["sim_operation_logs", "sim_work_centres"], R_PROD),
    "cost_assembly": _d(
        "Assembly", "INR",
        "The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).",
        ["sim_operation_logs", "sim_work_centres"], R_PROD),
    "cost_packaging": _d(
        "Packaging", "INR",
        "Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).",
        ["sim_material_issues", "sim_mbom_lines", "sim_operation_logs"], f"{R_PROD}; {R_BOM}"),
    "cost_rework": _d(
        "Rework", "INR",
        "Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x "
        "the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).",
        ["sim_operation_logs", "sim_material_issues"], R_PROD),
    "cost_scrap": _d(
        "Scrap", "INR",
        "Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other "
        "material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the "
        "log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.",
        ["sim_production_orders", "sim_operation_logs", "sim_mbom_lines"], f"{R_PROD}; {R_BOM}"),
    "cost_freight": _d(
        "Freight", "INR per unit",
        "REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the "
        "average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production "
        "total; no planned value.", ["fact_invoice_lines", "sim_serial_allocations"], f"{R_REAL_INV}; {R_OTS}",
        "real + synthetic"),
    "cost_total": _d(
        "Production cost", "INR",
        "Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's "
        "actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top "
        "orders. Variance = actual - planned; % of planned. Freight is shown beside it.",
        ["sim_production_orders", "sim_material_issues", "sim_operation_logs", "sim_items"], f"{R_PROD}; {R_BOM}"),
    "cost_serial": _d(
        "Cost of one pump (serial)", "INR",
        "The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's "
        "cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at "
        "the order average. The good pumps of an order add up to the order.",
        ["sim_serials", "sim_as_built_lines", "sim_material_lots"], R_PROD),
    "cost_calibration": _d(
        "Calibrated cost", "INR per unit",
        "Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % "
        "of the real average price / the simulated cost per pump). A project assumption, shown beside the element "
        "split, never inside it.", ["sim_cost_calibration"], R_OTS, "real + synthetic"),
    "reconciliation_three_way": _d(
        "Three-way match of the lots used", "lots",
        "Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = "
        "every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not "
        "billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.",
        ["sim_purchase_order_lines", "sim_goods_receipts", "sim_supplier_invoices", "sim_material_lots"], R_SUPPLY),
    "reconciliation_material_usage": _d(
        "Work-order material usage", "lines",
        "Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) "
        "- required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; "
        "assembly losses and rework replacements are shown beside it.",
        ["sim_order_requirements", "sim_material_issues", "sim_mbom_substitutes"], R_PROD),
    # ---- the dashboard metrics ----
    "shortages": _d(
        "Material shortages", "items",
        "Components whose status in the material plan (portal/materials.overview, expected scenario) is 'Shortage'. "
        "Value INR = shortage quantity x unit cost. With a product: only the components of its MBOM tree.",
        ["ml_demand_forecast", "sim_items", "sim_mbom_lines", "sim_item_planning", "sim_stock", "fact_stock_ledger"],
        R_PLAN, "real + synthetic"),
    "supplier_lead_time": _d(
        "Supplier lead time", "days",
        "Per material PO line: goods receipt date (the first receipt, at our stores or at the subcontractor) - PO "
        "order date, in days. Average and p90 (nearest rank: the value at position ceil(0.9 x n) of the sorted "
        "list), by supplier and by item. The date filter is the PO order date.",
        ["sim_purchase_order_lines", "sim_goods_receipts", "sim_suppliers"], R_SUPPLY),
    "vendor_held_stock": _d(
        "Vendor-held stock", "pieces",
        "Open outside-processing orders ('At vendor') at the stock date: held_qty; value = held_qty x material unit "
        "price; age = stock date - dispatch date in days; overdue = expected return before the stock date.",
        ["sim_outside_process_orders", "fact_stock_ledger"], R_SUPPLY),
    "incoming_rejection": _d(
        "Incoming rejection", "%",
        "Rejected / delivered pieces x 100 over the goods receipts (incoming inspections), by supplier; receipts with "
        "a rejection counted beside it. The date filter is the receipt date.",
        ["sim_goods_receipts", "sim_incoming_inspections", "sim_suppliers"], R_SUPPLY),
    "operation_cycle_time": _d(
        "Operation cycle time", "% of plan",
        "Actual run minutes per unit (actual_run_min / input units) against planned (planned_run_min / input units), "
        "by operation. Value = all actual run minutes / all planned run minutes x 100 (over 100 = slower than plan).",
        ["sim_operation_logs", "sim_routing_operations"], R_PROD),
    "wip_age": _d(
        "Work in progress age", "orders",
        "Orders not Closed / Completed (not received yet); age = stock date - release date in days.",
        ["sim_production_orders"], R_PROD),
    "first_pass_yield": _d(
        "First-pass yield", "%",
        "(good - reworked units) / started units x 100, by order level.", ["sim_production_orders"], R_PROD),
    "final_yield": _d(
        "Final yield", "%", "Good units / started units x 100, by order level.", ["sim_production_orders"], R_PROD),
    "scrap_rate": _d(
        "Scrap rate", "%", "Scrapped units / started units x 100, by order level.", ["sim_production_orders"], R_PROD),
    "scrap_cost": _d(
        "Scrap cost", "INR",
        "Material in scrapped units (scrap_material_cost_inr) + run minutes spent on units scrapped at that or a later "
        "operation x the log's cost per minute, summed over every order in scope (each scrapped piece once).",
        ["sim_production_orders", "sim_operation_logs"], R_PROD),
    "rework_rate": _d(
        "Rework rate", "%",
        "Reworked units / started units x 100, by order level; rework cost = rework minutes x cost per minute + "
        "'Rework replacement' issues.", ["sim_production_orders", "sim_operation_logs", "sim_material_issues"],
        R_PROD),
    "schedule_adherence": _d(
        "Orders finished on time", "%",
        "Orders with actual_finish on or before planned_finish / all orders in scope x 100, by level; delay = actual - "
        "planned finish in hours.", ["sim_production_orders"], R_PROD),
    "delivery_adherence": _d(
        "Deliveries on time", "%",
        "Delivered shipments with delivered date on or before the REAL promised date / delivered shipments x 100 "
        "(sim_shipments.on_time); in transit shown beside it. The date filter is the real invoice date.",
        ["sim_shipments", "sim_serial_allocations", "fact_sales_order_lines"], f"{R_OTS}; {R_REAL_INV}",
        "real + synthetic"),
    "cost_variance": _d(
        "Cost variance", "INR",
        "Actual - planned production cost of the finished pumps in scope, by element (the cost rollup above).",
        ["sim_production_orders", "sim_material_issues", "sim_operation_logs", "sim_items"], f"{R_PROD}; {R_BOM}"),
    "top_delays_product": _d(
        "Top delays by product", "hours",
        "Per finished product: its finished-product orders that finished after planned_finish; total, average and "
        "longest delay in hours (actual_finish - planned_finish). Ranked by total delay.",
        ["sim_production_orders"], R_PROD),
    "top_delays_operation": _d(
        "Top delays by operation", "minutes",
        "Per operation (level, op no, description): actual minutes (setup + run + downtime) - planned minutes (setup + "
        "run), summed over the logs where actual is higher. Ranked by those excess minutes.",
        ["sim_operation_logs", "sim_routing_operations"], R_PROD),
    "top_overruns_product": _d(
        "Top cost overruns by product", "INR",
        "Per finished product: actual - planned production cost (cost rollup) of its orders in scope, total and per "
        "unit. Ranked by the total overrun.",
        ["sim_production_orders", "sim_material_issues", "sim_operation_logs", "sim_items"], f"{R_PROD}; {R_BOM}"),
    "top_overruns_operation": _d(
        "Top cost overruns by operation", "INR",
        "Per operation: actual_cost_inr - planned_cost_inr of its logs (planned for the units that reached the "
        "operation, so scrap at a later operation is not counted as an overrun here). Ranked by the overrun.",
        ["sim_operation_logs", "sim_routing_operations"], R_PROD),
    # ---- make or buy ----
    "mob_in_house_cost": _d(
        "In-house cost per good piece", "INR",
        "(Actual material + actual operation cost of the item's orders) / good pieces; scrap is inside it (scrapped "
        "pieces carry no output).", ["sim_production_orders", "sim_material_issues", "sim_operation_logs"], R_PROD),
    "mob_lead_time_in_house": _d(
        "In-house lead time", "days",
        "Route: (sum of setup + run per unit x average order size + 45 minutes queue per operation) / (16 working "
        "hours "
        "x 60). Actual: median of actual_finish - actual_start of the item's orders, in days.",
        ["sim_routing_operations", "sim_production_orders", "sim_work_centres"], R_PROD),
    "mob_cnc_utilisation": _d(
        "CNC capacity utilisation", "%",
        "sim_capacity_plan.utilisation_pct (planned load / available hours) and actual_utilisation_pct of the machine "
        "work centres over the 12 months before the stock date; the item's CNC hours per month and share of all CNC "
        "minutes in that window.", ["sim_capacity_plan", "sim_operation_logs"], f"{R_OTS}; {R_PROD}"),
    "mob_buy_quote": _d(
        "Buy option (assumption)", "INR",
        "No real quote exists. Quote = in-house cost per good piece x a per-item factor 0.9 - 1.4 (fixed from the item "
        "code); supplier lead time 21 - 35 days (fixed from the item code); total = quote + 3 % freight + incoming "
        "inspection (the item's own inspection minutes x the inspection rate, else 2 % of the quote). Rejection % = "
        "the history of the supplier of its raw stock. Assumption - replace with a real quote.",
        ["sim_supplier_invoices", "sim_goods_receipts", "sim_routing_operations", "sim_work_centres"],
        f"{R_PROD}; {R_SUPPLY}"),
    "mob_recommendation": _d(
        "Make-or-buy recommendation", "text",
        "Never on unit price alone: total cost per piece (difference of 5 % or more counts), lead time, quality (buy "
        "rejection % against in-house scrap %) and CNC capacity (85 % or more = tight). Buy only when it is clearly "
        "cheaper and either capacity is tight or the supplier's quality is not worse; otherwise make.",
        ["sim_production_orders", "sim_capacity_plan", "sim_goods_receipts"], f"{R_PROD}; {R_SUPPLY}; {R_OTS}"),
}
COST_KEYS = ("cost_version",) + tuple(f"cost_{k}" for k in PRODUCTION_ELEMENTS) + (
    "cost_freight", "cost_total", "cost_serial", "cost_calibration", "reconciliation_three_way",
    "reconciliation_material_usage")
METRIC_KEYS = ("shortages", "supplier_lead_time", "vendor_held_stock", "incoming_rejection", "operation_cycle_time",
               "wip_age", "first_pass_yield", "final_yield", "scrap_rate", "scrap_cost", "rework_rate",
               "schedule_adherence", "delivery_adherence", "cost_variance", "top_delays_product",
               "top_delays_operation", "top_overruns_product", "top_overruns_operation")
SECTIONS = {"shortages": "supply", "supplier_lead_time": "supply", "vendor_held_stock": "supply",
            "incoming_rejection": "supply", "operation_cycle_time": "production", "wip_age": "production",
            "first_pass_yield": "quality", "final_yield": "quality", "scrap_rate": "quality", "scrap_cost": "quality",
            "rework_rate": "quality", "schedule_adherence": "delivery", "delivery_adherence": "delivery",
            "cost_variance": "cost", "top_delays_product": "delivery", "top_delays_operation": "delivery",
            "top_overruns_product": "cost", "top_overruns_operation": "cost"}
MOB_KEYS = ("mob_in_house_cost", "mob_lead_time_in_house", "mob_cnc_utilisation", "mob_buy_quote",
            "mob_recommendation")


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such product / order / serial / item."""


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name, create_time AS created FROM information_schema.tables "
              "WHERE table_schema = %s AND (LEFT(table_name, 4) = 'sim_' OR LEFT(table_name, 5) = 'fact_')")
READS = {
    "items": ("SELECT item_code, description, item_type, make_or_buy, supply_policy, uom, std_cost_inr FROM sim_items "
              "ORDER BY item_code"),
    "boms": "SELECT * FROM sim_bom_headers WHERE bom_type = %s ORDER BY parent_item_code, effective_from",
    "lines": ("SELECT bom_id, line_no, parent_item_code, component_item_code, role, qty_per, scrap_pct, gross_qty_per "
              "FROM sim_mbom_lines ORDER BY bom_id, line_no"),
    "orders": ("SELECT order_no, order_level, item_code, parent_order_no, top_order_no, bom_id, routing_id, "
               "planned_qty, "
               "started_qty, good_qty, scrap_qty, rework_qty, order_date, released_at, planned_start, planned_finish, "
               "actual_start, actual_finish, status, planned_material_cost_inr, actual_material_cost_inr, "
               "planned_operation_cost_inr, actual_operation_cost_inr, scrap_material_cost_inr "
               "FROM sim_production_orders ORDER BY order_no"),
    "logs": ("SELECT log_id, order_no, routing_id, op_no, work_centre_code, setup_start, planned_setup_min, "
             "actual_setup_min, planned_run_min, actual_run_min, downtime_min, input_qty, good_qty, scrap_qty, "
             "rework_qty, planned_cost_inr, actual_cost_inr FROM sim_operation_logs ORDER BY order_no, op_no"),
    "issues": ("SELECT issue_id, order_no, bom_id, bom_line_no, item_code, lot_no, qty, reason, substitute_used, "
               "cost_inr "
               "FROM sim_material_issues ORDER BY issue_id"),
    "lots": ("SELECT lot_no, item_code, lot_kind, supplier_id, source_order_no, received_at, received_qty, "
             "unit_price_inr FROM sim_material_lots ORDER BY lot_no"),
    "work_centres": ("SELECT work_centre_code, work_centre_name, kind, machine_id, hourly_rate_inr, hours_per_day "
                     "FROM sim_work_centres ORDER BY work_centre_code"),
    "route_ops": ("SELECT routing_id, op_no, work_centre_code, description, setup_min, run_min_per_unit "
                  "FROM sim_routing_operations ORDER BY routing_id, op_no"),
}
READ_PARAMS = {"boms": ("MBOM",)}
OPTIONAL_READS = {
    "requirements": {
        "requirements": ("SELECT order_no, line_no, component_item_code, role, uom, required_qty FROM "
                         "sim_order_requirements ORDER BY order_no, line_no"),
        "substitutes": "SELECT bom_id, line_no, substitute_item_code, ratio FROM sim_mbom_substitutes"},
    "supply": {
        "po_lines": ("SELECT po_no, line_no, po_kind, vendor_id, item_code, supply_policy, ordered_qty, "
                     "unit_price_inr, "
                     "order_date, due_date, lot_no, osp_no, received_qty, invoiced_qty, line_status "
                     "FROM sim_purchase_order_lines ORDER BY po_no, line_no"),
        "grns": ("SELECT grn_no, grn_kind, po_no, po_line_no, vendor_id, item_code, lot_no, creates_lot, osp_no, "
                 "delivered_qty, accepted_qty, rejected_qty, received_at, received_at_location "
                 "FROM sim_goods_receipts ORDER BY grn_no"),
        "iqcs": ("SELECT inspection_no, grn_no, result, rejected_qty, reason FROM sim_incoming_inspections "
                 "ORDER BY inspection_no"),
        "osps": ("SELECT osp_no, osp_path, vendor_id, item_code, operation, lot_no, sent_qty, returned_qty, loss_qty, "
                 "held_qty, dispatched_at, expected_return_at, returned_at, status, material_unit_price_inr, "
                 "service_rate_inr FROM sim_outside_process_orders ORDER BY osp_no"),
        "invoices": ("SELECT invoice_no, invoice_kind, vendor_id, po_no, po_line_no, item_code, lot_no, osp_no, "
                     "invoice_date, billed_qty, unit_price_inr, amount_inr, match_status, match_note "
                     "FROM sim_supplier_invoices ORDER BY invoice_no"),
        "suppliers": "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id",
        "subcontractors": ("SELECT vendor_id, vendor_name, supply_policy, service_share_pct FROM sim_subcontractors "
                           "ORDER BY vendor_id")},
    "order_to_sale": {
        "calibration": ("SELECT product_code, calibration_factor, calibrated_cost_per_unit_inr, "
                        "simulated_cost_per_unit_inr, target_share, note, calibrated_on FROM sim_cost_calibration "
                        "ORDER BY product_code"),
        "capacity": ("SELECT work_centre_code, month, available_hours, planned_load_hours, actual_load_hours, "
                     "utilisation_pct, actual_utilisation_pct FROM sim_capacity_plan ORDER BY work_centre_code, month"),
        "shipments": ("SELECT shipment_no, invoice_date, promised_date, shipped_at, delivered_at, on_time, days_late, "
                      "status FROM sim_shipments ORDER BY shipment_no"),
        "allocations": ("SELECT allocation_id, invoice_line_id, invoice_date, product_code, serial_no, qty, "
                        "shipment_no "
                        "FROM sim_serial_allocations ORDER BY allocation_id")},
}
# the REAL freight of the invoice lines the pumps were allocated to
FREIGHT_SQL = ("SELECT f.invoice_line_id, f.net_quantity, f.freight_amount FROM fact_invoice_lines f "
               "WHERE f.invoice_line_id IN (SELECT invoice_line_id FROM sim_serial_allocations)")
STOCK_DATE_SQL = "SELECT MAX(report_date) AS d FROM fact_stock_ledger WHERE report_date <= %s"
# rows read by key (the key is a checked value, sent as a driver parameter)
SERIAL_SQL = ("SELECT serial_no, order_no, item_code, status, released_at, location_code FROM sim_serials "
              "WHERE serial_no = %s")
ORDER_AS_BUILT_SQL = ("SELECT a.serial_no, a.component_item_code, a.lot_no, a.qty FROM sim_as_built_lines a "
                      "JOIN sim_serials s ON s.serial_no = a.serial_no WHERE s.order_no = %s AND s.status <> %s "
                      "ORDER BY a.serial_no, a.line")
SERIAL_AS_BUILT_SQL = ("SELECT serial_no, component_item_code, lot_no, qty FROM sim_as_built_lines "
                       "WHERE serial_no = %s "
                       "ORDER BY line")

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept reads and replies (tests; newly generated records show at once)."""
    with _lock:
        _cache.clear()


def _cached(key, make, ok=lambda value: True):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < hit[2]:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value, CACHE_SECONDS if ok(value) else FAILURE_SECONDS)
    return value


def today():
    return datetime.date.today()


def _plain(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, str):
        if _DATE_TEXT.match(value):
            return datetime.date.fromisoformat(value)
        if _STAMP_TEXT.match(value):
            return datetime.datetime.fromisoformat(value.replace("T", " ")[:19])
    return value


def _rows(sql, params=(), max_rows=MAX_ROWS):
    """[{column: value}, ...] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, params, max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Thread metrics: the records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _num(value):
    return float(value) if value not in (None, "") else 0.0


def _r(value, places=2):
    return None if value is None else round(float(value), places)


def _pct(part, whole, places=2):
    return round(100.0 * part / whole, places) if whole else None


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) else None


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _hours(start, end):
    if not isinstance(start, datetime.datetime) or not isinstance(end, datetime.datetime):
        return None
    return (end - start).total_seconds() / 3600.0


def _p90(values):
    """The nearest-rank 90th percentile: the value at position ceil(0.9 x n) of the sorted list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)]


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _add(into, part, scale=1.0):
    for key, value in part.items():
        into[key] = into.get(key, 0.0) + value * scale
    return into


def _read():
    found = {str(r["name"]).lower(): r.get("created") for r in _rows(TABLES_SQL, (warehouse.database_name(),))}
    missing = [t for t in CORE_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "has": {}, "missing_optional": []}
    has = {group: all(t in found for t in names) for group, names in OPTIONAL.items()}
    data = {"ready": True, "missing": [], "has": has,
            "missing_optional": [t for names in OPTIONAL.values() for t in names if t not in found],
            "created": found}
    for name, sql in READS.items():
        data[name] = _rows(sql, READ_PARAMS.get(name, ()))
    for group, reads in OPTIONAL_READS.items():
        for name, sql in reads.items():
            data[name] = _rows(sql) if has[group] else []
    data["freight_lines"] = _rows(FREIGHT_SQL) if has["order_to_sale"] and has["real_invoices"] else []
    stock = _rows(STOCK_DATE_SQL, (today(),)) if has["real_stock"] else []
    data["stock_date"] = _day(stock[0]["d"]) if stock and stock[0].get("d") else None
    _index(data)
    return data


def _created(data, table):
    value = data["created"].get(table)
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat(timespec="minutes")
    return str(value) if value else None


def _index(data):
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["order"] = {o["order_no"]: o for o in data["orders"]}
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"]}
    data["wc"] = {w["work_centre_code"]: w for w in data["work_centres"]}
    data["op_name"] = {(r["routing_id"], int(r["op_no"])): r["description"] for r in data["route_ops"]}
    data["route_ops_of"] = defaultdict(list)
    for r in data["route_ops"]:
        data["route_ops_of"][r["routing_id"]].append(r)
    for name, key in (("issues", "order_no"), ("logs", "order_no"), ("requirements", "order_no")):
        by = defaultdict(list)
        for row in data[name]:
            by[row[key]].append(row)
        data[f"{name}_of"] = by
    data["lines_of"] = defaultdict(list)
    for line in data["lines"]:
        data["lines_of"][line["bom_id"]].append(line)
    data["boms_of"] = defaultdict(list)
    data["bom"] = {}
    for b in data["boms"]:
        data["bom"][b["bom_id"]] = b
        data["boms_of"][b["parent_item_code"]].append(b)
    data["packaging_items"] = {line["component_item_code"] for line in data["lines"]
                               if any(w in str(line.get("role") or "").lower() for w in PACKAGING_WORDS)}
    data["ratio"] = {(s["bom_id"], int(s["line_no"]), s["substitute_item_code"]): _num(s["ratio"]) or 1.0
                     for s in data["substitutes"]}
    # the order trees
    data["children_of"] = defaultdict(list)
    data["tree_of"] = defaultdict(list)
    for o in data["orders"]:
        if o.get("parent_order_no"):
            data["children_of"][o["parent_order_no"]].append(o)
        data["tree_of"][o.get("top_order_no") or o["order_no"]].append(o)
    for o in data["orders"]:
        top = data["order"].get(o.get("top_order_no") or o["order_no"]) or o
        o["product_code"] = top["item_code"]
    data["finished_of"] = defaultdict(list)
    data["orders_of_item"] = defaultdict(list)
    for o in data["orders"]:
        data["orders_of_item"][o["item_code"]].append(o)
        if o["order_level"] == FINISHED:
            data["finished_of"][o["item_code"]].append(o)
    # supply
    data["supplier_name"] = {s["supplier_id"]: s["supplier_name"] for s in data["suppliers"]}
    data["supplier_name"].update({s["vendor_id"]: s["vendor_name"] for s in data["subcontractors"]})
    data["std_osp_share"] = {s["supply_policy"]: _num(s["service_share_pct"]) / 100.0 for s in data["subcontractors"]}
    for name, key in (("po_lines", "lot_no"), ("grns", "lot_no"), ("invoices", "lot_no")):
        by = defaultdict(list)
        for row in data[name]:
            if row.get(key):
                by[row[key]].append(row)
        data[f"{name}_by_lot"] = by
    data["osp_share"] = {}
    for lot_no, invoices in data["invoices_by_lot"].items():
        material = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] == MATERIAL)
        service = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] != MATERIAL)
        if service > EPS and material + service > EPS:
            data["osp_share"][lot_no] = service / (material + service)
    data["iqc_of"] = {i["grn_no"]: i for i in data["iqcs"]}
    # order to sale
    data["calibration_of"] = {c["product_code"]: c for c in data["calibration"]}
    freight = {int(f["invoice_line_id"]): f for f in data["freight_lines"]}
    data["alloc_of_serial"] = {}
    data["alloc_by_order"] = defaultdict(list)
    data["shipment_products"] = defaultdict(set)
    for a in data["allocations"]:
        if a.get("shipment_no"):
            data["shipment_products"][a["shipment_no"]].add(a["product_code"])
        if not a.get("serial_no"):
            continue
        line = freight.get(int(a["invoice_line_id"])) if a.get("invoice_line_id") is not None else None
        per_unit = None
        if line and _num(line["net_quantity"]) > EPS and line.get("freight_amount") is not None:
            per_unit = _num(line["freight_amount"]) / _num(line["net_quantity"])
        row = {**a, "freight_per_unit": per_unit, "freight_known": line is not None}
        data["alloc_of_serial"][a["serial_no"]] = row
        data["alloc_by_order"][_order_of_serial(a["serial_no"])].append(row)
    data["memo"] = {"lot": {}, "mat": {}, "ops": {}, "std": {}, "pmat": {}, "lots": {}}


def _order_of_serial(serial_no):
    """SN-TP-0015-001 -> PO-TP-0015 (section 12.2 of the production note: SN- + the order without PO- + 3 digits)."""
    return "PO-" + serial_no[3:-4] if serial_no and len(serial_no) > 7 else None


def _data():
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _version(data):
    parts = {"stock_date": _iso(data.get("stock_date")), "bom": _created(data, "sim_mbom_lines"),
             "production": _created(data, "sim_production_orders"), "supply": _created(data, "sim_supplier_invoices"),
             "order_to_sale": _created(data, "sim_order_margins") or _created(data, "sim_serial_allocations")}
    text = (f"data {parts['stock_date'] or 'unknown'} | bom {parts['bom'] or '-'} | production "
            f"{parts['production'] or '-'} | supply {parts['supply'] or '-'} | order-to-sale "
            f"{parts['order_to_sale'] or '-'}")
    return text, parts


def _as_of(data):
    if data.get("stock_date"):
        return data["stock_date"]
    finishes = [_day(o.get("actual_finish")) for o in data["orders"] if o.get("actual_finish")]
    return max(finishes) if finishes else None


def _base(data):
    ready = bool(data and data["ready"])
    version, parts = _version(data) if ready else (None, None)
    return {"ready": ready, "synthetic": True, "error": None, "note": SYNTHETIC_NOTE,
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(CORE_TABLES)},
            "sources": {"production": ready, **{g: bool(ready and data["has"].get(g)) for g in OPTIONAL}},
            "missing_optional": list(data["missing_optional"]) if ready else [],
            "cost_version": version, "cost_version_parts": parts, "as_of": _iso(_as_of(data)) if ready else None}


def empty():
    return _base(None)


# ---------- the checked values ----------

def _code(value, pattern, message):
    value = (value or "").strip().upper()
    if not value:
        return ""
    if not pattern.fullmatch(value):
        raise BadRequest(message)
    return value


def _date(value):
    value = (value or "").strip()
    if not value:
        return None
    if not DAY.fullmatch(value):
        raise BadRequest(BAD_DATE)
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise BadRequest(BAD_DATE) from None


# ---------- the cost elements ----------

def _bought_element(data, code):
    if code in data["packaging_items"]:
        return "packaging"
    if (data["item"].get(code) or {}).get("item_type") == "Raw stock":
        return "raw_material"
    return "purchased_components"


def _wc_element(data, code):
    wc = data["wc"].get(code) or {}
    kind = str(wc.get("kind") or "").lower()
    code = str(code or "").upper()
    if kind == "machine":
        return "machine_time"
    if kind in ("inspection", "test"):
        return "inspection_test"
    if code.startswith("PACK"):
        return "packaging"
    if code.startswith("ASSY"):
        return "assembly"
    return "labour"


def _lot_unit(data, lot_no, item_code=None):
    """{element: INR} per unit of a lot: a made lot is split like the order that made it (its material per good unit),
    a supplier lot by its item, with the outside-processing share of its invoices."""
    memo = data["memo"]["lot"]
    key = lot_no or ("item", item_code)
    if key in memo:
        return memo[key]
    lot = data["lot"].get(lot_no) if lot_no else None
    out = None
    source = (lot or {}).get("source_order_no")
    if source and source in data["order"]:
        good = _num(data["order"][source]["good_qty"])
        if good > EPS:
            out = {k: v / good for k, v in _order_material(data, source).items()}
    if out is None:
        code = (lot or {}).get("item_code") or item_code
        price = _num((lot or {}).get("unit_price_inr")) or _num((data["item"].get(code) or {}).get("std_cost_inr"))
        share = data["osp_share"].get(lot_no, 0.0)
        out = {_bought_element(data, code): price * (1 - share)}
        if share:
            out["outside_processing"] = price * share
    memo[key] = out
    return out


def _order_material(data, order_no):
    """{element: INR} of an order's actual material (all its issues): split down the lots; the material in scrapped
    units moved pro rata to scrap; rework replacements to rework."""
    memo = data["memo"]["mat"]
    if order_no in memo:
        return memo[order_no]
    memo[order_no] = {}                    # a loop in the lots (never in the generated data) stops here
    base, rework = {}, 0.0
    for i in data["issues_of"].get(order_no, ()):
        cost = _num(i["cost_inr"])
        if i.get("reason") == REWORK_REASON:
            rework += cost
            continue
        unit = _lot_unit(data, i.get("lot_no"), i.get("item_code"))
        total = sum(unit.values())
        if total > EPS:
            _add(base, unit, cost / total)
        else:
            _add(base, {_bought_element(data, i.get("item_code")): cost})
    whole = sum(base.values())
    scrap = min(_num(data["order"][order_no]["scrap_material_cost_inr"]), whole)
    out = {k: v * (1 - scrap / whole) for k, v in base.items()} if whole > EPS else {}
    if scrap > EPS:
        out["scrap"] = out.get("scrap", 0.0) + scrap
    if rework > EPS:
        out["rework"] = out.get("rework", 0.0) + rework
    memo[order_no] = out
    return out


def _log_split(data, g, scrapped_here_or_later):
    """(element, actual INR without rework and scrap, rework INR, scrap INR) of one operation log."""
    element = _wc_element(data, g["work_centre_code"])
    actual = _num(g["actual_cost_inr"])
    run = _num(g["actual_run_min"])
    minutes = _num(g["actual_setup_min"]) + run + _num(g["downtime_min"])
    per_min = actual / minutes if minutes > EPS else 0.0
    units = _num(g["input_qty"])
    planned_per_unit = _num(g["planned_run_min"]) / units if units > EPS else 0.0
    rework_min = min(run, _num(g["rework_qty"]) * planned_per_unit * REWORK_TIME_FACTOR)
    net_run = run - rework_min
    scrap_min = min(net_run, net_run / units * scrapped_here_or_later) if units > EPS else 0.0
    rework, scrap = rework_min * per_min, scrap_min * per_min
    return element, actual - rework - scrap, rework, scrap


def _planned_log_cost(g, good):
    """The standard cost of one log: (planned setup + planned run per unit x the ORDER's good output) at the log's
    planned rate. The log's own planned_cost_inr counts the units that reached the operation; the standard (and the
    order's planned_operation_cost_inr) counts good output."""
    setup, run, units = _num(g["planned_setup_min"]), _num(g["planned_run_min"]), _num(g["input_qty"])
    booked = setup + run
    if booked <= EPS or units <= EPS:
        return _num(g["planned_cost_inr"])
    return _num(g["planned_cost_inr"]) * (setup + run / units * good) / booked


def _order_ops(data, order_no):
    """({element: planned INR}, {element: actual INR}) of an order's operation logs."""
    memo = data["memo"]["ops"]
    if order_no in memo:
        return memo[order_no]
    logs = sorted(data["logs_of"].get(order_no, ()), key=lambda g: int(g["op_no"]))
    after, later = [], 0.0
    for g in reversed(logs):
        later += _num(g["scrap_qty"])
        after.append(later)
    after.reverse()
    planned, actual = {}, {}
    good = _num(data["order"][order_no]["good_qty"])
    for g, scrapped in zip(logs, after):
        element, rest, rework, scrap = _log_split(data, g, scrapped)
        planned[element] = planned.get(element, 0.0) + _planned_log_cost(g, good)
        _add(actual, {element: rest, "rework": rework, "scrap": scrap})
    memo[order_no] = (planned, actual)
    return memo[order_no]


def _approved(bom):
    return (bom.get("status") not in NOT_APPROVED) and (bom.get("approval_status") not in NOT_APPROVED)


def _bom_for(data, code, day):
    """The approved MBOM revision of an item effective on the day (else its first approved revision)."""
    boms = [b for b in data["boms_of"].get(code, ()) if _approved(b)]
    if not boms:
        return None
    if day:
        live = [b for b in boms if (not b.get("effective_from") or _day(b["effective_from"]) <= day)
                and (not b.get("effective_to") or _day(b["effective_to"]) >= day)]
        if live:
            return max(live, key=lambda b: _day(b.get("effective_from")) or datetime.date.min)
    return min(boms, key=lambda b: _day(b.get("effective_from")) or datetime.date.min)


def _bom_std(data, bom_id, day, depth=0):
    """{element: INR} of the standard material of one unit of a BOM's parent: net quantity x the component's standard
    split, + the scrap allowance (gross - net) x standard cost to scrap."""
    out = {}
    base = _num((data["bom"].get(bom_id) or {}).get("base_qty")) or 1.0
    for line in data["lines_of"].get(bom_id, ()):
        net = _num(line["qty_per"])
        gross = _num(line.get("gross_qty_per")) or net * (1 + _num(line.get("scrap_pct")) / 100.0)
        unit = _std_unit(data, line["component_item_code"], day, depth + 1)
        std = sum(unit.values())
        _add(out, unit, net / base)
        if gross - net > EPS and std:
            out["scrap"] = out.get("scrap", 0.0) + (gross - net) * std / base
    return out


def _std_unit(data, code, day, depth=0):
    """{element: INR} of one unit of an item at standard cost (sim_items.std_cost_inr): a made item split by its own
    MBOM (scaled to its standard cost), a bought one by its item (with the subcontractor's service share)."""
    key = (code, day)
    memo = data["memo"]["std"]
    if key in memo:
        return memo[key]
    item = data["item"].get(code) or {}
    std = _num(item.get("std_cost_inr"))
    out = None
    if item.get("make_or_buy") == "Make" and depth < 8:
        bom = _bom_for(data, code, day)
        if bom:
            out = _bom_std(data, bom["bom_id"], day, depth)
            total = sum(out.values())
            if std > EPS and total > EPS:
                out = {k: v * std / total for k, v in out.items()}
    if out is None:
        share = data["std_osp_share"].get(item.get("supply_policy"), 0.0)
        out = {_bought_element(data, code): std * (1 - share)}
        if share:
            out["outside_processing"] = std * share
    memo[key] = out
    return out


def _order_planned_material(data, o):
    """{element: INR} of an order's planned material: good output x its MBOM at standard cost."""
    memo = data["memo"]["pmat"]
    if o["order_no"] not in memo:
        day = _day(o.get("order_date"))
        memo[o["order_no"]] = {k: v * _num(o["good_qty"]) for k, v in _bom_std(data, o["bom_id"], day).items()}
    return memo[o["order_no"]]


def _tree(data, o):
    """The order and every order below it."""
    if (o.get("top_order_no") or o["order_no"]) == o["order_no"] and data["tree_of"].get(o["order_no"]):
        return data["tree_of"][o["order_no"]]
    out, todo = [], [o]
    while todo:
        node = todo.pop()
        out.append(node)
        todo.extend(data["children_of"].get(node["order_no"], ()))
    return out


def _rollup(data, tops):
    """(planned {element: INR}, actual {element: INR}, good units) of top orders: their material + the operations of
    their whole trees."""
    planned, actual, units = {}, {}, 0.0
    for o in tops:
        units += _num(o["good_qty"])
        _add(actual, _order_material(data, o["order_no"]))
        _add(planned, _order_planned_material(data, o))
        for node in _tree(data, o):
            p, a = _order_ops(data, node["order_no"])
            _add(planned, p)
            _add(actual, a)
    return planned, actual, units


def _freight(data, tops):
    """The REAL freight of the pumps of these finished orders that were allocated to an invoice line."""
    allocated = [a for o in tops for a in data["alloc_by_order"].get(o["order_no"], ())]
    known = [a for a in allocated if a["freight_per_unit"] is not None]
    available = data["has"].get("order_to_sale") and data["has"].get("real_invoices")
    total = sum(a["freight_per_unit"] for a in known)
    units = sum(_num(o["good_qty"]) for o in tops)
    note = FREIGHT_NOTE if available else ("Freight is not known: the allocations (ml/order_to_sale_demo.py) or the "
                                           "real invoice lines are not there.")
    if available and not known:
        note = "No pump of this scope is allocated to an invoice yet, so its freight is not known. " + FREIGHT_NOTE
    return {"known": bool(known), "per_unit_inr": _r(total / len(known)) if known else None,
            "total_inr": _r(total) if known else None, "units_allocated": len(allocated),
            "units_with_freight": sum(1 for a in known if a["freight_per_unit"] > EPS),
            "invoice_lines": len({a["invoice_line_id"] for a in allocated}),
            "coverage_pct": _pct(len(known), units), "note": note}


def _elements(planned, actual, units, freight=None):
    rows = []
    for key, label in ELEMENTS:
        if key == "freight":
            f = freight or {}
            rows.append({"key": key, "label": label, "planned_inr": None, "actual_inr": f.get("total_inr"),
                         "variance_inr": None, "variance_pct": None, "planned_per_unit_inr": None,
                         "actual_per_unit_inr": f.get("per_unit_inr"),
                         "note": "REAL invoice freight of the allocated pumps; outside the production total."})
            continue
        p, a = planned.get(key, 0.0), actual.get(key, 0.0)
        rows.append({"key": key, "label": label, "planned_inr": _r(p), "actual_inr": _r(a), "variance_inr": _r(a - p),
                     "variance_pct": _pct(a - p, p), "planned_per_unit_inr": _r(p / units) if units else None,
                     "actual_per_unit_inr": _r(a / units) if units else None, "note": None})
    return rows


def _totals(planned, actual, units, freight=None):
    p = sum(planned.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
    a = sum(actual.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
    per_unit = a / units if units else None
    f = (freight or {}).get("per_unit_inr")
    return {"planned_inr": _r(p), "actual_inr": _r(a), "variance_inr": _r(a - p), "variance_pct": _pct(a - p, p),
            "planned_per_unit_inr": _r(p / units) if units else None, "actual_per_unit_inr": _r(per_unit),
            "freight_per_unit_inr": f,
            "actual_with_freight_per_unit_inr": _r(per_unit + f) if per_unit is not None and f is not None else None}


def _calibration(data, product, totals):
    c = data["calibration_of"].get(product)
    if not c:
        return None
    factor = _num(c["calibration_factor"]) if c.get("calibration_factor") is not None else None
    planned, actual = totals["planned_per_unit_inr"], totals["actual_per_unit_inr"]
    return {"factor": factor, "planned_per_unit_inr": planned, "actual_per_unit_inr": actual,
            "calibrated_planned_per_unit_inr": _r(planned * factor) if factor is not None and planned else None,
            "calibrated_actual_per_unit_inr": _r(actual * factor) if factor is not None and actual else None,
            "stored_simulated_cost_per_unit_inr": _r(c.get("simulated_cost_per_unit_inr")),
            "stored_calibrated_cost_per_unit_inr": _r(c.get("calibrated_cost_per_unit_inr")),
            "target_share": _r(c.get("target_share"), 4), "calibrated_on": _iso(c.get("calibrated_on")),
            "note": CALIBRATION_NOTE + (f" {c['note']}" if c.get("note") else "")}


# ---------- reconciliation ----------

def _order_lots(data, order_no):
    """The supplier lots behind an order: its own issues and, through the made lots, the orders that made them."""
    memo = data["memo"]["lots"]
    if order_no in memo:
        return memo[order_no]
    memo[order_no] = set()
    out = set()
    for i in data["issues_of"].get(order_no, ()):
        lot = data["lot"].get(i.get("lot_no"))
        if not lot:
            continue
        if lot.get("source_order_no") and lot["source_order_no"] in data["order"]:
            out |= _order_lots(data, lot["source_order_no"])
        else:
            out.add(lot["lot_no"])
    memo[order_no] = out
    return out


def _lot_match(data, lot_no):
    lot = data["lot"].get(lot_no) or {}
    lines = [p for p in data["po_lines_by_lot"].get(lot_no, ()) if p["po_kind"] == MATERIAL]
    making = [g for g in data["grns_by_lot"].get(lot_no, ()) if g.get("creates_lot") == "Y"]
    invoices = data["invoices_by_lot"].get(lot_no, [])
    material = [i for i in invoices if i["invoice_kind"] == MATERIAL]
    service = [i for i in invoices if i["invoice_kind"] != MATERIAL]
    line = lines[0] if lines else {}
    first = [g for g in data["grns"] if line and g["po_no"] == line["po_no"] and g.get("grn_kind") != RETURN_KIND
             and int(g["po_line_no"]) == int(line["line_no"])] if line else []
    if not lines:
        status = "no_purchase_order"
    elif not making:
        status = "no_receipt"
    elif not material:
        status = "no_invoice"
    elif all(i["match_status"] == "Matched" for i in invoices):
        status = "matched"
    elif all(str(i["match_status"]).startswith("Matched") for i in invoices):
        status = "matched_explained"
    else:
        status = "mismatch"
    notes = [i["match_note"] for i in invoices if i.get("match_note")]
    return {"lot_no": lot_no, "item_code": lot.get("item_code"), "supplier_id": lot.get("supplier_id"),
            "supply_policy": line.get("supply_policy"), "po_no": line.get("po_no"),
            "po_line_no": int(line["line_no"]) if line else None, "ordered_qty": _r(line.get("ordered_qty"), 4),
            "delivered_qty": _r(sum(_num(g["delivered_qty"]) for g in first), 4) if first else None,
            "accepted_qty": _r(sum(_num(g["accepted_qty"]) for g in making), 4) if making else None,
            "lot_qty": _r(lot.get("received_qty"), 4),
            "billed_qty": _r(sum(_num(i["billed_qty"]) for i in material), 4),
            "material_invoice_inr": _r(sum(_num(i["amount_inr"]) for i in material)),
            "service_invoice_inr": _r(sum(_num(i["amount_inr"]) for i in service)),
            "osp_no": next((i["osp_no"] for i in service if i.get("osp_no")), line.get("osp_no")),
            "invoices": [i["invoice_no"] for i in invoices], "status": status, "note": "; ".join(notes) or None}


def _lots_reconciliation(data, lot_nos):
    if not data["has"].get("supply"):
        return {"checked": False, "total": len(lot_nos), "matched": 0, "explained": 0, "problems": 0, "shown": 0,
                "rows": [], "note": "Not checked: the supply records (ml/supply_demo.py) are not there."}
    rows = [_lot_match(data, lot_no) for lot_no in sorted(lot_nos)]
    problems = [r for r in rows if r["status"] not in ("matched", "matched_explained")]
    shown = (problems + [r for r in rows if r["status"] in ("matched", "matched_explained")])[:LIST_LIMIT]
    return {"checked": True, "total": len(rows), "matched": sum(r["status"] == "matched" for r in rows),
            "explained": sum(r["status"] == "matched_explained" for r in rows), "problems": len(problems),
            "shown": len(shown), "rows": shown, "note": None}


def _usage_lines(data, o):
    """The frozen requirement lines of an order with the issued quantities."""
    issued = defaultdict(lambda: defaultdict(float))
    for i in data["issues_of"].get(o["order_no"], ()):
        line_no = int(i["bom_line_no"]) if i.get("bom_line_no") is not None else None
        qty = _num(i["qty"])
        if i.get("substitute_used") == "Y":
            qty /= data["ratio"].get((i.get("bom_id") or o["bom_id"], line_no, i["item_code"]), 1.0)
        issued[line_no][i.get("reason")] += qty
    rows = []
    for req in data["requirements_of"].get(o["order_no"], ()):
        line_no = int(req["line_no"])
        got = issued.get(line_no, {})
        normal = sum(got.get(r, 0.0) for r in NORMAL_REASONS)
        required = _num(req["required_qty"])
        variance = normal - required
        rows.append({"order_no": o["order_no"], "line_no": line_no, "component_item_code": req["component_item_code"],
                     "role": req.get("role"), "uom": req.get("uom"), "required_qty": _r(required, 4),
                     "issued_qty": _r(normal, 4), "assembly_loss_qty": _r(got.get(LOSS_REASON, 0.0), 4),
                     "rework_qty": _r(got.get(REWORK_REASON, 0.0), 4), "variance_qty": _r(variance, 4),
                     "variance_pct": _pct(variance, required),
                     "status": "over" if variance > 1e-4 else "under" if variance < -1e-4 else "as_required"})
    return rows


def _usage_reconciliation(data, orders, with_lines):
    if not data["has"].get("requirements"):
        return {"checked": False, "orders": len(orders), "lines": 0, "lines_over": 0, "lines_under": 0, "shown": 0,
                "orders_rows": [], "lines_rows": [],
                "note": "Not checked: the frozen requirements (sim_order_requirements) are not there."}
    order_rows, line_rows = [], []
    for o in orders:
        lines = _usage_lines(data, o)
        line_rows += lines
        order_rows.append({"order_no": o["order_no"], "order_level": o["order_level"], "item_code": o["item_code"],
                           "lines": len(lines), "lines_over": sum(r["status"] == "over" for r in lines),
                           "lines_under": sum(r["status"] == "under" for r in lines),
                           "required_qty": _r(sum(r["required_qty"] for r in lines), 4),
                           "issued_qty": _r(sum(r["issued_qty"] for r in lines), 4)})
    return {"checked": True, "orders": len(order_rows), "lines": len(line_rows),
            "lines_over": sum(r["status"] == "over" for r in line_rows),
            "lines_under": sum(r["status"] == "under" for r in line_rows), "shown": min(len(order_rows), LIST_LIMIT),
            "orders_rows": order_rows[:LIST_LIMIT], "lines_rows": line_rows[:LIST_LIMIT] if with_lines else [],
            "note": None}


# ---------- /api/thread/cost ----------

def _description(data, code):
    return (data["item"].get(code) or {}).get("description") or code


def _tree_rows(data, tops):
    rows = []
    for o in tops:
        for node in sorted(_tree(data, o), key=lambda n: (LEVEL_ORDER.index(n["order_level"])
                                                          if n["order_level"] in LEVEL_ORDER else 9, n["order_no"])):
            p, a = _order_ops(data, node["order_no"])
            rows.append({"order_no": node["order_no"], "order_level": node["order_level"],
                         "item_code": node["item_code"], "parent_order_no": node.get("parent_order_no"),
                         "good_qty": int(_num(node["good_qty"])), "scrap_qty": int(_num(node["scrap_qty"])),
                         "rework_qty": int(_num(node["rework_qty"])),
                         "planned_material_inr": _r(sum(_order_planned_material(data, node).values())),
                         "actual_material_inr": _r(sum(_order_material(data, node["order_no"]).values())),
                         "planned_operation_inr": _r(sum(p.values())), "actual_operation_inr": _r(sum(a.values()))})
    return rows


def _empty_cost(product="", order="", serial=""):
    return {"request": {"product": product or None, "order": order or None, "serial": serial or None},
            "scope": None, "product_code": None, "description": None, "item_code": None, "orders": 0, "units": 0,
            "elements": [], "totals": None, "calibration": None, "freight": None, "per_order": [],
            "per_order_total": 0, "tree": [], "serial": None, "products": [],
            "reconciliation": {"lots": None, "material_usage": None}, "notes": [],
            "definitions": {k: METRIC_DEFINITIONS[k] for k in COST_KEYS}}


def _serial_adjust(data, serial, o, actual_unit):
    """The pump's own lots against the average of the order's good pumps -> (per-unit actual, own lots, note)."""
    by_serial = defaultdict(list)
    for line in _rows(ORDER_AS_BUILT_SQL, (o["order_no"], "Scrapped")):
        by_serial[line["serial_no"]].append(line)
    scrapped = serial.get("status") == "Scrapped"
    own_lines = _rows(SERIAL_AS_BUILT_SQL, (serial["serial_no"],)) if scrapped else by_serial.get(serial["serial_no"])
    n = len(by_serial)

    def value(line):
        unit = _lot_unit(data, line.get("lot_no"), line.get("component_item_code"))
        return {k: v * _num(line["qty"]) for k, v in unit.items()}

    total, by_item = {}, defaultdict(float)
    for rows in by_serial.values():
        for line in rows:
            v = value(line)
            _add(total, v)
            by_item[line["component_item_code"]] += sum(v.values())
    own, own_lots = {}, []
    for line in own_lines or ():
        v = value(line)
        _add(own, v)
        avg = by_item.get(line["component_item_code"], 0.0) / n if n else None
        own_lots.append({"lot_no": line.get("lot_no"), "item_code": line["component_item_code"],
                         "qty": _r(line["qty"], 4), "actual_inr": _r(sum(v.values())), "order_average_inr": _r(avg),
                         "difference_inr": _r(sum(v.values()) - avg) if avg is not None else None})
    adjusted = dict(actual_unit)
    if not scrapped and n:
        _add(adjusted, own)
        _add(adjusted, {k: v / n for k, v in total.items()}, -1.0)
    note = ("A scrapped pump: its material is in the order's scrap element; the figures are the order average and "
            "its own as-built lines are listed." if scrapped else
            f"The order's cost per good unit, corrected for this pump's own lots against the average of the "
            f"{n} good pumps of the order.")
    return adjusted, own_lots, note


def cost(product="", order="", serial=""):
    """The /api/thread/cost reply."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    order = _code(order, ORDER_NO, BAD_ORDER)
    serial = _code(serial, SERIAL_NO, BAD_SERIAL)
    if sum(bool(v) for v in (product, order, serial)) > 1:
        raise BadRequest(ONE_SCOPE)
    data = _data()
    reply = {**_base(data), **_empty_cost(product, order, serial)}
    if not data["ready"]:
        return reply
    return _cached(("cost", product, order, serial, id(data)), lambda: {**reply, **_cost(data, product, order, serial)})


def _cost(data, product, order, serial):
    notes = []
    serial_row = None
    if serial:
        if not data["has"].get("serials"):
            raise NotFound(NO_SERIALS_TABLE)
        found = _rows(SERIAL_SQL, (serial,))
        if not found:
            raise NotFound(NO_SERIAL.format(code=serial))
        serial_row = found[0]
        order = serial_row["order_no"]
    if order:
        o = data["order"].get(order)
        if not o:
            raise NotFound(NO_ORDER.format(code=order))
        tops, scope = [o], "serial" if serial else "order"
    elif product:
        tops = data["finished_of"].get(product, [])
        if not tops:
            raise NotFound(NO_PRODUCT.format(code=product))
        scope = "product"
    else:
        return _cost_all(data)
    planned, actual, units = _rollup(data, tops)
    finished = all(t["order_level"] == FINISHED for t in tops)
    freight = _freight(data, tops) if finished else {
        "known": False, "per_unit_inr": None, "total_inr": None, "units_allocated": 0, "units_with_freight": 0,
        "invoice_lines": 0, "coverage_pct": None, "note": "Freight applies to finished pumps only."}
    serial_info = None
    if serial_row:
        unit_planned = {k: v / units for k, v in planned.items()} if units else {}
        unit_actual = {k: v / units for k, v in actual.items()} if units else {}
        adjusted, own_lots, note = _serial_adjust(data, serial_row, tops[0], unit_actual)
        planned, actual, units = unit_planned, adjusted, 1.0
        alloc = data["alloc_of_serial"].get(serial)
        if alloc and alloc["freight_per_unit"] is not None:
            freight = {"known": True, "per_unit_inr": _r(alloc["freight_per_unit"]),
                       "total_inr": _r(alloc["freight_per_unit"]), "units_allocated": 1,
                       "units_with_freight": int(alloc["freight_per_unit"] > EPS), "invoice_lines": 1,
                       "coverage_pct": 100.0, "note": FREIGHT_NOTE}
        else:
            freight = {"known": False, "per_unit_inr": None, "total_inr": None, "units_allocated": 0,
                       "units_with_freight": 0, "invoice_lines": 0, "coverage_pct": 0.0,
                       "note": "This pump is not allocated to a real invoice line (in stock, held or scrapped), so "
                               "its freight is not known. " + FREIGHT_NOTE}
        serial_info = {"serial_no": serial, "order_no": serial_row["order_no"], "status": serial_row.get("status"),
                       "released_at": _iso(serial_row.get("released_at")), "own_lots": own_lots, "note": note,
                       "invoice_line_id": alloc.get("invoice_line_id") if alloc else None,
                       "shipment_no": alloc.get("shipment_no") if alloc else None}
    totals = _totals(planned, actual, units, freight)
    top = tops[0]
    code = top["item_code"] if scope != "product" else product
    tree_orders = [n for t in tops for n in _tree(data, t)]
    lots = set()
    for t in tops:
        lots |= _order_lots(data, t["order_no"])
    per_order = []
    if scope == "product":
        for t in sorted(tops, key=lambda t: (_day(t.get("order_date")) or datetime.date.min, t["order_no"]),
                        reverse=True):
            p, a, u = _rollup(data, [t])
            pt, at = sum(p.get(k, 0.0) for k in PRODUCTION_ELEMENTS), sum(a.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
            per_order.append({"order_no": t["order_no"], "order_date": _iso(t.get("order_date")), "good_qty": int(u),
                              "planned_inr": _r(pt), "actual_inr": _r(at), "variance_inr": _r(at - pt),
                              "variance_pct": _pct(at - pt, pt), "planned_per_unit_inr": _r(pt / u) if u else None,
                              "actual_per_unit_inr": _r(at / u) if u else None})
    if not data["has"].get("supply"):
        notes.append("Outside processing is 0 in the actual split: without the supply invoices the service share of "
                     "a lot is not known.")
    return {"scope": scope, "product_code": code if finished else top.get("product_code"),
            "description": _description(data, code), "item_code": top["item_code"], "orders": len(tops),
            "units": int(units) if scope != "serial" else 1, "elements": _elements(planned, actual, units, freight),
            "totals": totals, "calibration": _calibration(data, code, totals) if finished else None,
            "freight": freight, "per_order": per_order[:LIST_LIMIT], "per_order_total": len(per_order),
            "tree": _tree_rows(data, tops) if scope != "product" else [], "serial": serial_info,
            "products": [],
            "reconciliation": {"lots": _lots_reconciliation(data, lots),
                               "material_usage": _usage_reconciliation(data, tree_orders, scope != "product")},
            "notes": notes}


def _cost_all(data):
    planned_all, actual_all, units_all = {}, {}, 0.0
    products = []
    for code in sorted(data["finished_of"]):
        tops = data["finished_of"][code]
        p, a, u = _rollup(data, tops)
        _add(planned_all, p)
        _add(actual_all, a)
        units_all += u
        pt, at = sum(p.get(k, 0.0) for k in PRODUCTION_ELEMENTS), sum(a.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
        c = data["calibration_of"].get(code) or {}
        products.append({"product_code": code, "description": _description(data, code), "orders": len(tops),
                         "units": int(u), "planned_per_unit_inr": _r(pt / u) if u else None,
                         "actual_per_unit_inr": _r(at / u) if u else None, "variance_pct": _pct(at - pt, pt),
                         "calibration_factor": _r(c.get("calibration_factor"), 6)})
    tops = [o for rows in data["finished_of"].values() for o in rows]
    freight = _freight(data, tops)
    return {"scope": "all", "orders": len(tops), "units": int(units_all),
            "elements": _elements(planned_all, actual_all, units_all, freight),
            "totals": _totals(planned_all, actual_all, units_all, freight), "freight": freight,
            "products": products[:LIST_LIMIT],
            "notes": ["Every finished product together; pick a product, an order or a serial for the reconciliation."]}


# ---------- /api/thread/metrics ----------

def _product_items(data, product):
    """Every item of a product's MBOM tree (all approved revisions)."""
    out, todo = set(), [product]
    while todo:
        code = todo.pop()
        for bom in data["boms_of"].get(code, ()):
            if not _approved(bom):
                continue
            for line in data["lines_of"].get(bom["bom_id"], ()):
                comp = line["component_item_code"]
                if comp not in out:
                    out.add(comp)
                    todo.append(comp)
    return out


def _in(day, f):
    day = _day(day)
    if day is None:
        return not (f["from"] or f["to"])
    return (not f["from"] or day >= f["from"]) and (not f["to"] or day <= f["to"])


def _metric(key, value, breakdown=(), values=None, note=None):
    d = METRIC_DEFINITIONS[key]
    return {"key": key, "label": d["label"], "section": SECTIONS.get(key), "value": value, "unit": d["unit"],
            "values": values or {}, "formula": d["formula"], "source_tables": d["source_tables"],
            "refresh_point": d["refresh_point"], "real_or_synthetic": d["real_or_synthetic"], "note": note,
            "breakdown": list(breakdown)[:BREAKDOWN_LIMIT]}


def _missing(key, group):
    return _metric(key, None, note=f"Not available: the {group} records are not there ({', '.join(OPTIONAL[group])}).")


def metrics(product="", date_from="", date_to=""):
    """The /api/thread/metrics reply."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    f = {"product": product or None, "from": _date(date_from), "to": _date(date_to)}
    if f["from"] and f["to"] and f["from"] > f["to"]:
        raise BadRequest(BAD_RANGE)
    data = _data()
    filters = {"product": f["product"], "from": _iso(f["from"]), "to": _iso(f["to"])}
    reply = {**_base(data), "filters": filters, "metrics": []}
    if not data["ready"]:
        return reply
    if product and not data["finished_of"].get(product):
        raise NotFound(NO_PRODUCT.format(code=product))
    return _cached(("metrics", product, f["from"], f["to"], id(data)),
                   lambda: {**reply, "metrics": _metrics(data, f)})


def _metrics(data, f):
    orders = [o for o in data["orders"] if (not f["product"] or o["product_code"] == f["product"])
              and _in(o.get("order_date"), f)]
    tops = [o for o in orders if o["order_level"] == FINISHED]
    items = _product_items(data, f["product"]) if f["product"] else None
    out = [_shortages(data, items)]
    if data["has"].get("supply"):
        out += [_lead_time(data, f, items), _vendor_held(data, items), _rejection(data, f, items)]
    else:
        out += [_missing(k, "supply") for k in ("supplier_lead_time", "vendor_held_stock", "incoming_rejection")]
    out += [_cycle_time(data, orders), _wip(data, orders)]
    out += _yields(data, orders)
    out += [_schedule(orders)]
    out.append(_delivery(data, f) if data["has"].get("order_to_sale") else _missing("delivery_adherence",
                                                                                    "order_to_sale"))
    out.append(_cost_variance(data, tops))
    out += _delays(data, orders, tops)
    out += _overruns(data, orders, tops)
    return out


def _shortages(data, items):
    try:
        plan = materials.overview()
    except (materials.Unavailable, materials.BadRequest) as exc:
        return _metric("shortages", None, note=f"The material plan could not be read: {exc}")
    if not plan.get("ready"):
        issues = (plan.get("inputs") or {}).get("issues") or []
        return _metric("shortages", None, note="The material plan is not ready: " + "; ".join(
            str(i.get("text") or i.get("code") or i) if isinstance(i, dict) else str(i) for i in issues)
            if issues else "The material plan is not ready.")
    rows = [i for i in plan.get("items", []) if i.get("status") == "Shortage"
            and (items is None or i.get("item_code") in items)]
    for i in rows:
        i["_value"] = _num(i.get("shortage_qty")) * _num(i.get("unit_cost_inr"))
    rows.sort(key=lambda i: (-i["_value"], i.get("item_code")))
    breakdown = [{"item_code": i.get("item_code"), "description": i.get("description"),
                  "item_type": i.get("item_type"), "shortage_qty": i.get("shortage_qty"), "uom": i.get("uom"),
                  "unit_cost_inr": i.get("unit_cost_inr"), "value_inr": _r(i["_value"]),
                  "need_by_date": i.get("need_by_date"), "order_by_date": i.get("order_by_date"),
                  "supplier": i.get("supplier")} for i in rows]
    return _metric("shortages", len(rows), breakdown,
                   {"value_inr": _r(sum(i["_value"] for i in rows)), "components": len(plan.get("items", [])),
                    "plan_as_of": plan.get("as_of")},
                   note="The material plan's own dates (expected scenario); the from / to filter does not apply."
                   + (" Only the components of the product's MBOM tree." if items is not None else ""))


def _lead_rows(groups, name_of):
    rows = []
    for key, days in groups.items():
        rows.append({"key": key, "name": name_of(key), "receipts": len(days), "avg_days": _r(sum(days) / len(days), 1),
                     "p90_days": _r(_p90(days), 1), "min_days": min(days), "max_days": max(days)})
    rows.sort(key=lambda r: (-(r["avg_days"] or 0), r["key"]))
    return rows


def _lead_time(data, f, items):
    first = {}
    for g in data["grns"]:
        if g.get("grn_kind") == RETURN_KIND:
            continue
        key = (g["po_no"], int(g["po_line_no"]))
        if key not in first or g["received_at"] < first[key]["received_at"]:
            first[key] = g
    days, by_supplier, by_item = [], defaultdict(list), defaultdict(list)
    for p in data["po_lines"]:
        if p["po_kind"] != MATERIAL or not _in(p.get("order_date"), f) or (items is not None and
                                                                          p["item_code"] not in items):
            continue
        g = first.get((p["po_no"], int(p["line_no"])))
        if not g or not _day(p.get("order_date")) or not _day(g.get("received_at")):
            continue
        d = (_day(g["received_at"]) - _day(p["order_date"])).days
        days.append(d)
        by_supplier[p["vendor_id"]].append(d)
        by_item[p["item_code"]].append(d)
    breakdown = [{"dimension": "supplier", **r}
                 for r in _lead_rows(by_supplier, lambda k: data["supplier_name"].get(k, k))]
    breakdown += [{"dimension": "item", **r} for r in _lead_rows(by_item, lambda k: _description(data, k))]
    return _metric("supplier_lead_time", _r(sum(days) / len(days), 1) if days else None, breakdown,
                   {"p90_days": _r(_p90(days), 1), "receipts": len(days), "suppliers": len(by_supplier),
                    "items": len(by_item)})


def _vendor_held(data, items):
    as_of = _as_of(data)
    rows = []
    for o in data["osps"]:
        if _num(o["held_qty"]) <= EPS or (items is not None and o["item_code"] not in items):
            continue
        age = (as_of - _day(o["dispatched_at"])).days if as_of and _day(o.get("dispatched_at")) else None
        rows.append({"osp_no": o["osp_no"], "vendor_id": o["vendor_id"],
                     "vendor_name": data["supplier_name"].get(o["vendor_id"], o["vendor_id"]),
                     "item_code": o["item_code"], "operation": o.get("operation"), "held_qty": _r(o["held_qty"], 4),
                     "value_inr": _r(_num(o["held_qty"]) * _num(o.get("material_unit_price_inr"))),
                     "dispatched_at": _iso(_day(o.get("dispatched_at"))),
                     "expected_return_at": _iso(_day(o.get("expected_return_at"))), "age_days": age,
                     "overdue": bool(as_of and _day(o.get("expected_return_at")) and
                                     _day(o["expected_return_at"]) < as_of)})
    rows.sort(key=lambda r: (-(r["age_days"] or 0), r["osp_no"]))
    ages = [r["age_days"] for r in rows if r["age_days"] is not None]
    return _metric("vendor_held_stock", _r(sum(_num(r["held_qty"]) for r in rows), 4), rows,
                   {"value_inr": _r(sum(r["value_inr"] for r in rows)), "orders": len(rows),
                    "oldest_days": max(ages) if ages else None,
                    "avg_age_days": _r(sum(ages) / len(ages), 1) if ages else None,
                    "overdue_orders": sum(r["overdue"] for r in rows), "as_of": _iso(as_of)},
                   note="At the stock date; the from / to filter does not apply.")


def _rejection(data, f, items):
    by = defaultdict(lambda: {"delivered": 0.0, "rejected": 0.0, "receipts": 0, "with_rejection": 0})
    for g in data["grns"]:
        if not _in(g.get("received_at"), f) or (items is not None and g["item_code"] not in items):
            continue
        iqc = data["iqc_of"].get(g["grn_no"])
        rejected = _num(iqc["rejected_qty"]) if iqc else _num(g.get("rejected_qty"))
        s = by[g["vendor_id"]]
        s["delivered"] += _num(g["delivered_qty"])
        s["rejected"] += rejected
        s["receipts"] += 1
        s["with_rejection"] += int(rejected > EPS)
    rows = [{"supplier_id": k, "supplier_name": data["supplier_name"].get(k, k), "receipts": s["receipts"],
             "receipts_with_rejection": s["with_rejection"], "delivered_qty": _r(s["delivered"], 4),
             "rejected_qty": _r(s["rejected"], 4), "rejection_pct": _pct(s["rejected"], s["delivered"], 3)}
            for k, s in by.items()]
    rows.sort(key=lambda r: (-(r["rejection_pct"] or 0), r["supplier_id"]))
    delivered = sum(s["delivered"] for s in by.values())
    rejected = sum(s["rejected"] for s in by.values())
    return _metric("incoming_rejection", _pct(rejected, delivered, 3), rows,
                   {"rejected_qty": _r(rejected, 4), "delivered_qty": _r(delivered, 4),
                    "receipts": sum(s["receipts"] for s in by.values()),
                    "receipts_with_rejection": sum(s["with_rejection"] for s in by.values())})


def _op_key(data, o, g):
    name = data["op_name"].get((g["routing_id"], int(g["op_no"]))) or g["work_centre_code"]
    return (o["order_level"], int(g["op_no"]), name)


def _op_label(key):
    return f"{key[0]}: op {key[1]} {key[2]}"


def _scope_logs(data, orders):
    for o in orders:
        for g in data["logs_of"].get(o["order_no"], ()):
            yield o, g


def _cycle_time(data, orders):
    by = defaultdict(lambda: defaultdict(float))
    for o, g in _scope_logs(data, orders):
        s = by[_op_key(data, o, g)]
        s["logs"] += 1
        s["units"] += _num(g["input_qty"])
        s["planned_run"] += _num(g["planned_run_min"])
        s["actual_run"] += _num(g["actual_run_min"])
        s["planned_setup"] += _num(g["planned_setup_min"])
        s["actual_setup"] += _num(g["actual_setup_min"])
        s["downtime"] += _num(g["downtime_min"])
    rows = []
    for key, s in by.items():
        rows.append({"operation": _op_label(key), "level": key[0], "op_no": key[1], "description": key[2],
                     "logs": int(s["logs"]), "units": int(s["units"]),
                     "planned_run_min_per_unit": _r(s["planned_run"] / s["units"], 3) if s["units"] else None,
                     "actual_run_min_per_unit": _r(s["actual_run"] / s["units"], 3) if s["units"] else None,
                     "actual_vs_planned_pct": _pct(s["actual_run"], s["planned_run"]),
                     "planned_setup_min_avg": _r(s["planned_setup"] / s["logs"], 1),
                     "actual_setup_min_avg": _r(s["actual_setup"] / s["logs"], 1),
                     "downtime_min": _r(s["downtime"], 1)})
    rows.sort(key=lambda r: (-(r["actual_vs_planned_pct"] or 0), r["operation"]))
    planned = sum(s["planned_run"] for s in by.values())
    actual = sum(s["actual_run"] for s in by.values())
    return _metric("operation_cycle_time", _pct(actual, planned), rows,
                   {"planned_run_min": _r(planned, 1), "actual_run_min": _r(actual, 1),
                    "logs": int(sum(s["logs"] for s in by.values()))})


def _wip(data, orders):
    as_of = _as_of(data)
    open_ = [o for o in orders if o.get("status") not in OPEN_STATUSES_EXCLUDED]
    rows = [{"order_no": o["order_no"], "order_level": o["order_level"], "item_code": o["item_code"],
             "status": o.get("status"), "released_at": _iso(o.get("released_at")),
             "age_days": (as_of - _day(o["released_at"])).days if as_of and _day(o.get("released_at")) else None}
            for o in open_]
    rows.sort(key=lambda r: -(r["age_days"] or 0))
    ages = [r["age_days"] for r in rows if r["age_days"] is not None]
    return _metric("wip_age", len(rows), rows,
                   {"oldest_days": max(ages) if ages else None,
                    "avg_age_days": _r(sum(ages) / len(ages), 1) if ages else None},
                   note=WIP_NOTE if not rows else None)


def _level_sums(orders):
    by = {level: defaultdict(float) for level in LEVEL_ORDER}
    for o in orders:
        s = by.setdefault(o["order_level"], defaultdict(float))
        s["orders"] += 1
        for name in ("started_qty", "good_qty", "scrap_qty", "rework_qty"):
            s[name] += _num(o[name])
    return by


def _yields(data, orders):
    by = _level_sums(orders)
    scrap_cost = defaultdict(lambda: defaultdict(float))
    rework_cost = defaultdict(float)
    for o in orders:
        scrap_cost[o["order_level"]]["material"] += _num(o["scrap_material_cost_inr"])
        _, actual = _order_ops(data, o["order_no"])
        scrap_cost[o["order_level"]]["operations"] += actual.get("scrap", 0.0)
        rework_cost[o["order_level"]] += actual.get("rework", 0.0) + sum(
            _num(i["cost_inr"]) for i in data["issues_of"].get(o["order_no"], ()) if i.get("reason") == REWORK_REASON)

    def total(name):
        return sum(s[name] for s in by.values())

    started = total("started_qty")
    rows = [{"level": level, "orders": int(s["orders"]), "started_qty": int(s["started_qty"]),
             "good_qty": int(s["good_qty"]), "scrap_qty": int(s["scrap_qty"]), "rework_qty": int(s["rework_qty"]),
             "first_pass_yield_pct": _pct(s["good_qty"] - s["rework_qty"], s["started_qty"]),
             "final_yield_pct": _pct(s["good_qty"], s["started_qty"]),
             "scrap_pct": _pct(s["scrap_qty"], s["started_qty"]), "rework_pct": _pct(s["rework_qty"], s["started_qty"]),
             "scrap_material_inr": _r(scrap_cost[level]["material"]),
             "scrap_operation_inr": _r(scrap_cost[level]["operations"]),
             "scrap_cost_inr": _r(scrap_cost[level]["material"] + scrap_cost[level]["operations"]),
             "rework_cost_inr": _r(rework_cost[level])} for level, s in by.items() if s["orders"]]
    material = sum(v["material"] for v in scrap_cost.values())
    operations = sum(v["operations"] for v in scrap_cost.values())
    note = "Per order level; the value is over every order in scope (all levels together)."
    return [
        _metric("first_pass_yield", _pct(total("good_qty") - total("rework_qty"), started),
                [{k: r[k] for k in ("level", "orders", "started_qty", "good_qty", "rework_qty",
                                    "first_pass_yield_pct")} for r in rows], {"started_qty": int(started)}, note),
        _metric("final_yield", _pct(total("good_qty"), started),
                [{k: r[k] for k in ("level", "orders", "started_qty", "good_qty", "final_yield_pct")} for r in rows],
                {"started_qty": int(started), "good_qty": int(total("good_qty"))}, note),
        _metric("scrap_rate", _pct(total("scrap_qty"), started),
                [{k: r[k] for k in ("level", "orders", "started_qty", "scrap_qty", "scrap_pct")} for r in rows],
                {"scrap_qty": int(total("scrap_qty")), "started_qty": int(started)}, note),
        _metric("scrap_cost", _r(material + operations),
                [{k: r[k] for k in ("level", "scrap_qty", "scrap_material_inr", "scrap_operation_inr",
                                    "scrap_cost_inr")} for r in rows],
                {"scrap_material_inr": _r(material), "scrap_operation_inr": _r(operations)}, note),
        _metric("rework_rate", _pct(total("rework_qty"), started),
                [{k: r[k] for k in ("level", "orders", "started_qty", "rework_qty", "rework_pct", "rework_cost_inr")}
                 for r in rows],
                {"rework_qty": int(total("rework_qty")), "rework_cost_inr": _r(sum(rework_cost.values()))}, note),
    ]


def _delay_h(o):
    return _hours(o.get("planned_finish"), o.get("actual_finish"))


def _schedule(orders):
    by = defaultdict(lambda: {"orders": 0, "on_time": 0, "late_hours": []})
    for o in orders:
        delay = _delay_h(o)
        if delay is None:
            continue
        s = by[o["order_level"]]
        s["orders"] += 1
        if delay <= 0:
            s["on_time"] += 1
        else:
            s["late_hours"].append(delay)
    rows = [{"level": level, "orders": s["orders"], "on_time": s["on_time"], "late": len(s["late_hours"]),
             "on_time_pct": _pct(s["on_time"], s["orders"]),
             "avg_delay_hours_of_late": _r(sum(s["late_hours"]) / len(s["late_hours"]), 1) if s["late_hours"] else None,
             "max_delay_hours": _r(max(s["late_hours"]), 1) if s["late_hours"] else None}
            for level, s in sorted(by.items(), key=lambda kv: LEVEL_ORDER.index(kv[0])
                                   if kv[0] in LEVEL_ORDER else 9)]
    count = sum(s["orders"] for s in by.values())
    on_time = sum(s["on_time"] for s in by.values())
    return _metric("schedule_adherence", _pct(on_time, count), rows,
                   {"orders": count, "on_time": on_time, "late": count - on_time})


def _delivery(data, f):
    rows = [s for s in data["shipments"] if _in(s.get("invoice_date"), f)
            and (not f["product"] or f["product"] in data["shipment_products"].get(s["shipment_no"], ()))]
    delivered = [s for s in rows if s.get("status") == "Delivered"]
    on_time = [s for s in delivered if s.get("on_time") == "Y"]
    by = defaultdict(lambda: {"shipments": 0, "delivered": 0, "on_time": 0})
    for s in rows:
        day = _day(s.get("invoice_date"))
        m = by[day.strftime("%Y-%m") if day else "unknown"]
        m["shipments"] += 1
        m["delivered"] += int(s.get("status") == "Delivered")
        m["on_time"] += int(s.get("status") == "Delivered" and s.get("on_time") == "Y")
    breakdown = [{"month": k, **v, "on_time_pct": _pct(v["on_time"], v["delivered"])}
                 for k, v in sorted(by.items(), reverse=True)]
    late = [_num(s.get("days_late")) for s in delivered if s.get("on_time") != "Y"]
    return _metric("delivery_adherence", _pct(len(on_time), len(delivered)), breakdown,
                   {"shipments": len(rows), "delivered": len(delivered), "on_time": len(on_time),
                    "in_transit": len(rows) - len(delivered),
                    "avg_days_late_of_late": _r(sum(late) / len(late), 1) if late else None},
                   note="Newest months first. Delivery dates are simulated; the promised dates are real.")


def _cost_variance(data, tops):
    planned, actual, units = _rollup(data, tops)
    rows = [{k: r[k] for k in ("key", "label", "planned_inr", "actual_inr", "variance_inr", "variance_pct")}
            for r in _elements(planned, actual, units) if r["key"] != "freight"]
    t = _totals(planned, actual, units)
    return _metric("cost_variance", t["variance_inr"], rows,
                   {"planned_inr": t["planned_inr"], "actual_inr": t["actual_inr"], "variance_pct": t["variance_pct"],
                    "units": int(units), "orders": len(tops)})


def _ranked(rows, key):
    rows = sorted(rows, key=lambda r: (-(r[key] or 0), str(r.get("product_code") or r.get("operation"))))
    return [{"rank": n, **r} for n, r in enumerate(rows[:TOP_N], 1)]


def _delays(data, orders, tops):
    by = defaultdict(list)
    counts = defaultdict(int)
    for o in tops:
        counts[o["item_code"]] += 1
        delay = _delay_h(o)
        if delay is not None and delay > 0:
            by[o["item_code"]].append(delay)
    products = [{"product_code": code, "description": _description(data, code), "orders": counts[code],
                 "late_orders": len(d), "late_pct": _pct(len(d), counts[code]), "total_delay_hours": _r(sum(d), 1),
                 "avg_delay_hours": _r(sum(d) / len(d), 1), "max_delay_hours": _r(max(d), 1)}
                for code, d in by.items()]
    ops = defaultdict(lambda: defaultdict(float))
    for o, g in _scope_logs(data, orders):
        s = ops[_op_key(data, o, g)]
        planned = _num(g["planned_setup_min"]) + _num(g["planned_run_min"])
        actual = _num(g["actual_setup_min"]) + _num(g["actual_run_min"]) + _num(g["downtime_min"])
        s["logs"] += 1
        s["planned"] += planned
        s["actual"] += actual
        s["downtime"] += _num(g["downtime_min"])
        if actual > planned:
            s["late_logs"] += 1
            s["excess"] += actual - planned
    operations = [{"operation": _op_label(k), "level": k[0], "op_no": k[1], "description": k[2],
                   "logs": int(s["logs"]), "late_logs": int(s["late_logs"]), "planned_min": _r(s["planned"], 1),
                   "actual_min": _r(s["actual"], 1), "excess_min": _r(s["excess"], 1),
                   "downtime_min": _r(s["downtime"], 1), "time_efficiency_pct": _pct(s["planned"], s["actual"])}
                  for k, s in ops.items()]
    return [_metric("top_delays_product", _r(sum(r["total_delay_hours"] for r in products), 1),
                    _ranked(products, "total_delay_hours"),
                    {"late_orders": sum(r["late_orders"] for r in products), "finished_orders": len(tops)}),
            _metric("top_delays_operation", _r(sum(r["excess_min"] for r in operations), 1),
                    _ranked(operations, "excess_min"),
                    {"late_logs": sum(r["late_logs"] for r in operations)})]


def _overruns(data, orders, tops):
    by = defaultdict(list)
    for o in tops:
        by[o["item_code"]].append(o)
    products = []
    for code, rows in by.items():
        p, a, u = _rollup(data, rows)
        pt, at = sum(p.get(k, 0.0) for k in PRODUCTION_ELEMENTS), sum(a.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
        worst = max(PRODUCTION_ELEMENTS, key=lambda k: a.get(k, 0.0) - p.get(k, 0.0))
        products.append({"product_code": code, "description": _description(data, code), "orders": len(rows),
                         "units": int(u), "planned_inr": _r(pt), "actual_inr": _r(at), "overrun_inr": _r(at - pt),
                         "overrun_pct": _pct(at - pt, pt), "overrun_per_unit_inr": _r((at - pt) / u) if u else None,
                         "largest_element": worst,
                         "largest_element_overrun_inr": _r(a.get(worst, 0) - p.get(worst, 0))})
    ops = defaultdict(lambda: defaultdict(float))
    for o, g in _scope_logs(data, orders):
        s = ops[_op_key(data, o, g)]
        s["logs"] += 1
        s["planned"] += _num(g["planned_cost_inr"])
        s["actual"] += _num(g["actual_cost_inr"])
    operations = [{"operation": _op_label(k), "level": k[0], "op_no": k[1], "description": k[2],
                   "logs": int(s["logs"]), "planned_inr": _r(s["planned"]), "actual_inr": _r(s["actual"]),
                   "overrun_inr": _r(s["actual"] - s["planned"]), "overrun_pct": _pct(s["actual"] - s["planned"],
                                                                                     s["planned"])}
                  for k, s in ops.items()]
    positive = [r for r in products if (r["overrun_inr"] or 0) > 0]
    return [_metric("top_overruns_product", _r(sum(r["overrun_inr"] for r in positive)),
                    _ranked(products, "overrun_inr"), {"products_over_plan": len(positive), "products": len(products)}),
            _metric("top_overruns_operation", _r(sum(r["overrun_inr"] for r in operations if r["overrun_inr"] > 0)),
                    _ranked(operations, "overrun_inr"),
                    {"operations_over_plan": sum(1 for r in operations if r["overrun_inr"] > 0)})]


# ---------- /api/thread/make-or-buy ----------

def _fraction(text):
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


def buy_factor(item_code):
    """The assumed quote factor of an item: 0.9 - 1.4, fixed from its code (the same on every run)."""
    return round(BUY_FACTOR_MIN + (BUY_FACTOR_MAX - BUY_FACTOR_MIN) * _fraction(f"quote:{item_code}"), 4)


def buy_lead_days(item_code):
    """The assumed supplier lead time of an item: 21 - 35 days, fixed from its code."""
    return BUY_LEAD_MIN + int(_fraction(f"lead:{item_code}") * (BUY_LEAD_MAX - BUY_LEAD_MIN + 1)) % (
        BUY_LEAD_MAX - BUY_LEAD_MIN + 1)


def _window(data):
    end = _as_of(data)
    return (end - datetime.timedelta(days=WINDOW_DAYS), end) if end else (None, None)


def _capacity(data):
    start, end = _window(data)
    machines = {w["work_centre_code"] for w in data["work_centres"] if str(w.get("kind")).lower() == "machine"}
    by = defaultdict(list)
    for c in data["capacity"]:
        if c["work_centre_code"] not in machines:
            continue
        if start and end and not (start.strftime("%Y-%m") <= str(c["month"]) <= end.strftime("%Y-%m")):
            continue
        by[c["work_centre_code"]].append(c)
    rows = []
    for code in sorted(by):
        cs = by[code]
        util = [_num(c["utilisation_pct"]) for c in cs]
        actual = [_num(c["actual_utilisation_pct"]) for c in cs]
        rows.append({"work_centre_code": code, "months": len(cs), "avg_utilisation_pct": _r(sum(util) / len(util)),
                     "max_utilisation_pct": _r(max(util)), "avg_actual_utilisation_pct": _r(sum(actual) / len(actual)),
                     "max_actual_utilisation_pct": _r(max(actual))})
    peak = max((r["max_actual_utilisation_pct"] for r in rows), default=None)
    return {"work_centres": rows, "peak_utilisation_pct": peak,
            "window": {"from": _iso(start), "to": _iso(end)} if start else None,
            "note": None if rows else "No capacity plan (ml/order_to_sale_demo.py) for the machine work centres."}


def _supplier_rejection(data):
    by = defaultdict(lambda: [0.0, 0.0])
    for g in data["grns"]:
        iqc = data["iqc_of"].get(g["grn_no"])
        by[g["vendor_id"]][0] += _num(g["delivered_qty"])
        by[g["vendor_id"]][1] += _num(iqc["rejected_qty"]) if iqc else _num(g.get("rejected_qty"))
    return {k: _pct(v[1], v[0], 3) for k, v in by.items() if v[0] > EPS}


def _mob_item(data, code, capacity, rejection, cnc_all_min):
    orders = [o for o in data["orders_of_item"][code] if o["order_level"] == MACHINED]
    start, end = _window(data)
    good = sum(_num(o["good_qty"]) for o in orders)
    started = sum(_num(o["started_qty"]) for o in orders)
    planned, actual, _ = _rollup(data, orders)
    material = sum(sum(_order_material(data, o["order_no"]).values()) for o in orders)
    operations = sum(sum(_order_ops(data, o["order_no"])[1].values()) for o in orders)
    per_piece = (material + operations) / good if good else None
    # lead time: the newest route, the average order size, a queue per operation
    latest = max(orders, key=lambda o: (_day(o.get("order_date")) or datetime.date.min, o["order_no"]))
    ops = data["route_ops_of"].get(latest.get("routing_id"), [])
    batch = sum(_num(o["planned_qty"]) for o in orders) / len(orders)
    route_min = sum(_num(r["setup_min"]) + _num(r["run_min_per_unit"]) * batch + QUEUE_MIN_PER_OP for r in ops)
    hours = max((_num((data["wc"].get(r["work_centre_code"]) or {}).get("hours_per_day")) for r in ops),
                default=0) or 16
    actual_days = [h / 24 for h in (_hours(o.get("actual_start"), o.get("actual_finish")) for o in orders)
                   if h is not None]
    inspection = [r for r in ops if _wc_element(data, r["work_centre_code"]) == "inspection_test"]
    # CNC in the last 12 months
    machines = {w["work_centre_code"] for w in data["work_centres"] if str(w.get("kind")).lower() == "machine"}
    recent = [o for o in orders if start is None or (_day(o.get("actual_finish")) and _day(o["actual_finish"]) > start)]
    cnc_min = sum(_num(g["actual_setup_min"]) + _num(g["actual_run_min"]) + _num(g["downtime_min"])
                  for o in recent for g in data["logs_of"].get(o["order_no"], ()) if g["work_centre_code"] in machines)
    annual = sum(_num(o["good_qty"]) for o in recent)
    # who supplies its raw stock
    suppliers = defaultdict(float)
    raw = None
    for o in orders:
        for i in data["issues_of"].get(o["order_no"], ()):
            lot = data["lot"].get(i.get("lot_no")) or {}
            if lot.get("supplier_id"):
                suppliers[lot["supplier_id"]] += _num(i["qty"])
                raw = raw or i["item_code"]
    supplier = max(suppliers, key=lambda k: (suppliers[k], k)) if suppliers else None
    # the buy option (assumption)
    factor = buy_factor(code)
    quote = per_piece * factor if per_piece is not None else None
    freight = quote * FREIGHT_SHARE if quote is not None else None
    if inspection and quote is not None:
        rate = _num((data["wc"].get(inspection[0]["work_centre_code"]) or {}).get("hourly_rate_inr"))
        check = sum(_num(r["run_min_per_unit"]) for r in inspection) * rate / 60.0
    else:
        check = quote * INSPECTION_SHARE if quote is not None else None
    total = quote + freight + check if quote is not None else None
    lead = buy_lead_days(code)
    rej = rejection.get(supplier) if supplier else None
    scrap_pct = _pct(sum(_num(o["scrap_qty"]) for o in orders), started)
    route_days = route_min / (hours * 60.0) if hours else None
    actual_lead = _median(actual_days)
    peak = capacity["peak_utilisation_pct"]
    in_house = {"material_per_piece_inr": _r(material / good) if good else None,
                "operation_per_piece_inr": _r(operations / good) if good else None,
                "cost_per_piece_inr": _r(per_piece),
                "elements_per_piece": {k: _r(actual.get(k, 0.0) / good) for k in PRODUCTION_ELEMENTS
                                       if actual.get(k)} if good else {},
                "scrap_pct": scrap_pct, "rework_pct": _pct(sum(_num(o["rework_qty"]) for o in orders), started),
                "lead_time_route_days": _r(route_days, 2), "lead_time_actual_days": _r(actual_lead, 2),
                "cnc_hours_per_month": _r(cnc_min / 60.0 / 12.0, 1), "cnc_share_pct": _pct(cnc_min, cnc_all_min),
                "cnc_peak_utilisation_pct": peak}
    buy = {"assumption": True, "label": ASSUMPTION_NOTE, "supplier_id": supplier,
           "supplier_name": data["supplier_name"].get(supplier, supplier) if supplier else None,
           "quote_factor": factor, "quote_per_piece_inr": _r(quote), "freight_per_piece_inr": _r(freight),
           "incoming_inspection_per_piece_inr": _r(check), "total_per_piece_inr": _r(total), "lead_time_days": lead,
           "incoming_rejection_pct": rej,
           "rejection_basis": (f"History of {supplier} (the supplier of its raw stock {raw}) at incoming inspection."
                               if rej is not None else "No supply records for the supplier: rejection not known.")}
    diff = total - per_piece if total is not None and per_piece is not None else None
    diff_pct = _pct(diff, per_piece) if diff is not None else None
    lead_in = actual_lead if actual_lead is not None else route_days
    comparison = {"cost_difference_per_piece_inr": _r(diff), "cost_difference_pct": diff_pct,
                  "annual_cost_difference_inr": _r(diff * annual) if diff is not None else None,
                  "lead_time_difference_days": _r(lead - lead_in, 1) if lead_in is not None else None,
                  "quality": (f"In-house scrap {scrap_pct} % against the supplier's incoming rejection {rej} %."
                              if rej is not None else f"In-house scrap {scrap_pct} %; the supplier's rejection is "
                                                       f"not known."),
                  "capacity": (f"Buying frees about {in_house['cnc_hours_per_month']} CNC hours a month "
                               f"({in_house['cnc_share_pct']} % of the CNC minutes); CNC peak utilisation "
                               f"{peak} %." if peak is not None else
                               f"Buying frees about {in_house['cnc_hours_per_month']} CNC hours a month; the "
                               f"capacity plan is not there.")}
    products = sorted({o["product_code"] for o in orders})
    role = next((line["role"] for line in data["lines"] if line["component_item_code"] == code and line.get("role")),
                None)
    return {"item_code": code, "description": _description(data, code), "role": role, "raw_item_code": raw,
            "products": products[:20], "orders": len(orders), "good_qty": int(good), "started_qty": int(started),
            "annual_good_qty": int(annual), "in_house": in_house, "buy": buy, "comparison": comparison,
            "recommendation": _recommend(diff_pct, lead, lead_in, scrap_pct, rej, peak, in_house)}


def _recommend(diff_pct, lead, lead_in, scrap_pct, rej, peak, in_house):
    reasons = []
    if diff_pct is None:
        return {"decision": "Not enough data", "text": "There is no in-house cost to compare. " + ASSUMPTION_NOTE,
                "reasons": []}
    cheaper, dearer = diff_pct <= -COST_MARGIN_PCT, diff_pct >= COST_MARGIN_PCT
    tight = peak is not None and peak >= CAPACITY_TIGHT_PCT
    worse = rej is not None and scrap_pct is not None and rej > scrap_pct
    reasons.append(f"Cost: buying would cost {abs(diff_pct)} % {'less' if diff_pct < 0 else 'more'} per good piece "
                   f"(quote, freight and incoming inspection included)"
                   + ("" if cheaper or dearer else f" - under {COST_MARGIN_PCT:g} %, no clear difference") + ".")
    if lead_in is not None:
        reasons.append(f"Lead time: {lead} days from the supplier against about {round(lead_in, 1)} days in house - "
                       "buying needs more stock on hand to cover it.")
    reasons.append("Quality: " + (f"the supplier rejects {rej} % at incoming inspection against {scrap_pct} % in-house "
                                  f"scrap ({'worse' if worse else 'not worse'} when bought)." if rej is not None else
                                  f"in-house scrap is {scrap_pct} %; the supplier's history is not known."))
    reasons.append("Capacity: " + (f"CNC peak utilisation {peak} % ({'tight' if tight else 'room left'}); buying "
                                   f"frees about {in_house['cnc_hours_per_month']} CNC hours a month."
                                   if peak is not None else "the CNC capacity plan is not there."))
    if cheaper and (tight or not worse):
        decision = "Buy - after a real quote confirms it"
    elif cheaper:
        decision = "Make for now - buying looks cheaper, but the supplier's quality is worse"
    elif tight:
        decision = "Make - but CNC capacity is tight; get a real quote to free it"
    elif dearer:
        decision = "Make"
    else:
        decision = "Make - buying gives no clear cost gain and a longer lead time"
    return {"decision": decision, "text": f"{decision}. " + " ".join(reasons) + " " + ASSUMPTION_NOTE,
            "reasons": reasons}


def make_or_buy(item="", product=""):
    """The /api/thread/make-or-buy reply."""
    item = _code(item, ITEM_CODE, BAD_ITEM)
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    data = _data()
    reply = {**_base(data), "request": {"item": item or None, "product": product or None},
             "assumptions": _assumptions(), "assumption_note": ASSUMPTION_NOTE, "capacity": None, "total": 0,
             "shown": 0, "truncated": False, "items": [],
             "definitions": {k: METRIC_DEFINITIONS[k] for k in MOB_KEYS}}
    if not data["ready"]:
        return reply
    machined = sorted(c for c, rows in data["orders_of_item"].items()
                      if any(o["order_level"] == MACHINED for o in rows))
    if item:
        if item not in machined:
            raise NotFound(NO_ITEM.format(code=item))
        codes = [item]
    elif product:
        if not data["finished_of"].get(product):
            raise NotFound(NO_PRODUCT.format(code=product))
        mine = _product_items(data, product)
        codes = [c for c in machined if c in mine]
    else:
        codes = machined
    return _cached(("mob", tuple(codes), id(data)), lambda: {**reply, **_make_or_buy(data, codes)})


def _make_or_buy(data, codes):
    capacity = _capacity(data)
    rejection = _supplier_rejection(data) if data["has"].get("supply") else {}
    start, _ = _window(data)
    machines = {w["work_centre_code"] for w in data["work_centres"] if str(w.get("kind")).lower() == "machine"}
    cnc_all = sum(_num(g["actual_setup_min"]) + _num(g["actual_run_min"]) + _num(g["downtime_min"])
                  for g in data["logs"] if g["work_centre_code"] in machines
                  and (start is None or (_day(data["order"].get(g["order_no"], {}).get("actual_finish"))
                                         and _day(data["order"][g["order_no"]]["actual_finish"]) > start)))
    rows = [_mob_item(data, code, capacity, rejection, cnc_all) for code in codes[:MOB_LIMIT]]
    return {"capacity": capacity, "total": len(codes), "shown": len(rows), "truncated": len(codes) > len(rows),
            "items": rows}


def _assumptions():
    return [
        {"key": "quote_factor", "statement": "Buy quote = in-house actual cost per good piece x a per-item factor, "
                                             "fixed from the item code.",
         "value": f"{BUY_FACTOR_MIN} - {BUY_FACTOR_MAX}"},
        {"key": "lead_time", "statement": "Supplier lead time, fixed from the item code.",
         "value": f"{BUY_LEAD_MIN} - {BUY_LEAD_MAX} days"},
        {"key": "freight", "statement": "Inbound freight of a bought part, share of the quote.",
         "value": f"{FREIGHT_SHARE * 100:g} %"},
        {"key": "incoming_inspection", "statement": "The item's own inspection minutes x the inspection rate move to "
                                                    "receiving; without an inspection operation a share of the quote.",
         "value": f"{INSPECTION_SHARE * 100:g} % fallback"},
        {"key": "queue", "statement": "Queue between operations in the route lead time.",
         "value": f"{QUEUE_MIN_PER_OP} minutes per operation"},
        {"key": "cost_margin", "statement": "A cost difference smaller than this is no clear difference.",
         "value": f"{COST_MARGIN_PCT:g} %"},
        {"key": "capacity_tight", "statement": "CNC utilisation from which capacity counts as tight.",
         "value": f"{CAPACITY_TIGHT_PCT:g} %"},
    ]


# ---------- /api/thread/definitions ----------

def definitions():
    """Every formula (no database read)."""
    return {"ready": True, "synthetic": True, "error": None,
            "elements": [{"key": k, "label": label} for k, label in ELEMENTS],
            "definitions": [{"key": k, **v} for k, v in METRIC_DEFINITIONS.items()]}
