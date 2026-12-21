"""Thread metrics (16-Dec): the dashboard metrics (with their cost rollup by element) on the SYNTHETIC production
digital thread of SS Manufacturing (a generic trochoid pump maker - every sim_ row is generated, none is real data of any company), with
the REAL invoice freight and the REAL stock date beside them.

Read-only: fixed SQL through warehouse.run_select_params as the read-only user, no AI call, nothing written; a
typed value reaches the SQL only as a driver parameter. Since 18-Dec (every sold product: ~146,000 orders, ~550,000
operation logs, ~660,000 material issues) nothing big is read whole:
- metrics(product): that product's order trees, the lots their issues used (and the orders of other trees that made
  them, down to the supplier lots), its MBOM tree and its shipments - the same rules worked out in Python.
- metrics() without a product: MySQL works the sums out (GROUP BY / SUM, one query per metric family, side by side).
  The operation-log split, the operation times and the material split run one product family at a time (PARTS_SQL;
  an order tree and its made lots never cross a family), so each query stays far under the 30 s query limit, and at
  most production.HEAVY_AT_ONCE of them run at once. The scrap part of a log uses "units scrapped at this or a later
  operation = the log's input - the order's good output", the same as summing the later logs' scrap.
- the small tables (work centres, supply paths, subcontractors) are read whole.
Reads and worked-out replies are kept CACHE_SECONDS. No page or address of its own since 18-Dec; 19-Dec: the Analytics &
ML Insights page that called metrics() is removed too (only the tests call it now). Every formula is in METRIC_DEFINITIONS (also docs_design/thread_metrics.md).

What is read (docs_design/production_thread_data_model.md, supply_paths_data_model.md, order_to_sale_model.md):
- needed (else ready false): sim_items, sim_bom_headers, sim_mbom_lines (BOM demo); sim_production_orders,
  sim_operation_logs, sim_work_centres, sim_material_issues, sim_material_lots, sim_routing_operations (production demo)
- optional parts (without them the part is null / not checked and named in "missing_optional"):
  requirements (sim_order_requirements, sim_mbom_substitutes), serials (sim_serials, sim_as_built_lines),
  supply (sim_purchase_order_lines, sim_goods_receipts, sim_incoming_inspections, sim_outside_process_orders,
  sim_supplier_invoices, sim_suppliers, sim_subcontractors), order_to_sale (sim_serial_allocations, sim_shipments,
  sim_cost_calibration, sim_capacity_plan), real_invoices (fact_invoice_lines), real_stock (fact_stock_ledger)
- the material plan (shortages) comes from portal/materials.overview() (its own reads and cache; read side by side).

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
  - the same basis as the order-to-sale margins.

cost_version = "data <stock date> | bom <time> | production <time> | supply <time> | order-to-sale <time>": the REAL
stock date (fact_stock_ledger) and the time each generator wrote its tables (information_schema create_time).

Errors: a value that cannot be one raises BadRequest; an unknown product NotFound; MySQL down Unavailable
(MYSQL_DOWN). Without a needed table every reply is ready false with not_ready - never an error. Every reply says "synthetic": true (freight, the stock date, the promised dates and the material plan's stock
and forecast are real; each metric says "real_or_synthetic").

Reply shapes (every key is always there; lists may be empty; money in INR, rounded to 2 places):

Common: {"ready": bool, "synthetic": true, "error": str|null, "note": str,
         "not_ready": null | {"text", "command", "missing_tables": [str]},
         "sources": {"production", "requirements", "serials", "supply", "order_to_sale", "real_invoices",
                     "real_stock": bool}, "missing_optional": [str],
         "cost_version": str|null, "cost_version_parts": {"stock_date", "bom", "production", "supply",
                                                          "order_to_sale"}|null, "as_of": 'YYYY-MM-DD'|null}


metrics(product, date_from, date_to)  ->  common + {
  "filters": {"product", "from", "to"},
  "metrics": [{"key", "label", "section", "value": number|null, "unit", "values": {name: number|null},
               "formula", "source_tables": [str], "refresh_point", "real_or_synthetic", "note": str|null,
               "breakdown": [{...}]}]}  (the order of the keys below; breakdown rows at most BREAKDOWN_LIMIT, top lists TOP_N)
  keys: shortages, supplier_lead_time, vendor_held_stock, incoming_rejection, operation_cycle_time, wip_age,
  first_pass_yield, final_yield, scrap_rate, scrap_cost, rework_rate, schedule_adherence, delivery_adherence,
  cost_variance, top_delays_product, top_delays_operation, top_overruns_product, top_overruns_operation.
"""
import datetime
import decimal
import logging
import math
import re
import threading
import time
from collections import defaultdict

from . import materials, production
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
BREAKDOWN_LIMIT = 50
TOP_N = 10
EPS = 1e-6
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
LEVEL_ORDER = (FINISHED, SUBASSEMBLY, MACHINED)
OPEN_STATUSES_EXCLUDED = ("Closed", "Completed")
MATERIAL = "Material"
REWORK_REASON = "Rework replacement"
RETURN_KIND = "Return from outside processing"
NOT_APPROVED = ("Proposed", "Draft", "Rejected", "Withdrawn")
PACKAGING_WORDS = ("carton", "tape", "packing", "packaging")
REWORK_TIME_FACTOR = 1.5          # the generator's rework rule: 1.5 x the planned run time per reworked unit


ELEMENTS = (("raw_material", "Raw material"), ("purchased_components", "Purchased components"),
            ("outside_processing", "Outside processing"), ("labour", "Labour (manual operations)"),
            ("machine_time", "Machine time (CNC)"), ("inspection_test", "Inspection and test"),
            ("assembly", "Assembly"), ("packaging", "Packaging"), ("rework", "Rework"), ("scrap", "Scrap"),
            ("freight", "Freight"))
PRODUCTION_ELEMENTS = tuple(k for k, _ in ELEMENTS if k != "freight")

MYSQL_DOWN = "The production thread records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The production records have not been generated yet, so there is nothing to show. An admin makes "
             "them with the data generators (DEPLOY.md section 7).")
SYNTHETIC_NOTE = ("Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard "
                  "costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. "
                  "Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the "
                  "material plan. Each metric says which.")
WIP_NOTE = ("No work in progress: every production order is anchored on a finished-goods receipt that has already "
            "happened, so all orders are Closed or Completed. Open orders appear here once unanchored orders are "
            "added.")
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_DATE = "Give dates as YYYY-MM-DD, e.g. 2026-04-01."
BAD_RANGE = "The 'from' date must be on or before the 'to' date."
NO_PRODUCT = "There are no production orders of finished product {code}."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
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
SECTIONS = {"shortages": "supply", "supplier_lead_time": "supply", "vendor_held_stock": "supply",
            "incoming_rejection": "supply", "operation_cycle_time": "production", "wip_age": "production",
            "first_pass_yield": "quality", "final_yield": "quality", "scrap_rate": "quality", "scrap_cost": "quality",
            "rework_rate": "quality", "schedule_adherence": "delivery", "delivery_adherence": "delivery",
            "cost_variance": "cost", "top_delays_product": "delivery", "top_delays_operation": "delivery",
            "top_overruns_product": "cost", "top_overruns_operation": "cost"}


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such product / order / serial / item."""


# ---------- reading (fixed SQL, kept a while) ----------
# 18-Dec (speed): every sold product gives ~146,000 orders, ~550,000 operation logs and ~660,000 material issues, so
# nothing big is read whole any more. A product's metrics read only its order trees, the lots their issues used and
# the orders of other trees that made those lots (down to the supplier lots), and its MBOM tree (_read_product); the
# all-products metrics are worked out by MySQL - one GROUP BY / SUM query per metric family (_facts_all). The small
# tables (work centres, supply paths, subcontractors) are still read whole (_common).

TABLES_SQL = ("SELECT table_name AS name, create_time AS created FROM information_schema.tables "
              "WHERE table_schema = %s AND (LEFT(table_name, 4) = 'sim_' OR LEFT(table_name, 5) = 'fact_')")
ORDER_COLUMNS = ("order_no, order_level, item_code, parent_order_no, top_order_no, bom_id, routing_id, planned_qty, "
                 "started_qty, good_qty, scrap_qty, rework_qty, order_date, released_at, planned_start, "
                 "planned_finish, actual_start, actual_finish, status, planned_material_cost_inr, "
                 "actual_material_cost_inr, planned_operation_cost_inr, actual_operation_cost_inr, "
                 "scrap_material_cost_inr")
LOG_COLUMNS = ("log_id, order_no, routing_id, op_no, work_centre_code, setup_start, planned_setup_min, "
               "actual_setup_min, planned_run_min, actual_run_min, downtime_min, input_qty, good_qty, scrap_qty, "
               "rework_qty, planned_cost_inr, actual_cost_inr")
ISSUE_COLUMNS = "issue_id, order_no, bom_id, bom_line_no, item_code, lot_no, qty, reason, substitute_used, cost_inr"
LOT_COLUMNS = "lot_no, item_code, lot_kind, supplier_id, source_order_no, received_at, received_qty, unit_price_inr"
ITEM_COLUMNS = "item_code, description, item_type, make_or_buy, supply_policy, uom, std_cost_inr"
LINE_COLUMNS = "bom_id, line_no, parent_item_code, component_item_code, role, qty_per, scrap_pct, gross_qty_per"
# one finished product's order trees (params: product, FINISHED)
_TREE = "SELECT order_no FROM sim_production_orders WHERE item_code = %s AND order_level = %s"
_IN_TREE = "SELECT order_no FROM sim_production_orders WHERE top_order_no IN (" + _TREE + ")"
SCOPE_READS = {
    "orders": f"SELECT {ORDER_COLUMNS} FROM sim_production_orders WHERE top_order_no IN ({_TREE}) ORDER BY order_no",
    "logs": f"SELECT {LOG_COLUMNS} FROM sim_operation_logs WHERE order_no IN ({_IN_TREE}) ORDER BY order_no, op_no",
    "issues": f"SELECT {ISSUE_COLUMNS} FROM sim_material_issues WHERE order_no IN ({_IN_TREE}) ORDER BY issue_id",
}
# the rows of these keys ({marks}: one %s per key, IN_CHUNK keys a query)
IN_CHUNK = 400
CLOSURE_DEPTH = 8
IN_READS = {
    "orders": f"SELECT {ORDER_COLUMNS} FROM sim_production_orders WHERE order_no IN ({{marks}}) ORDER BY order_no",
    "issues": f"SELECT {ISSUE_COLUMNS} FROM sim_material_issues WHERE order_no IN ({{marks}}) ORDER BY issue_id",
    "lots": f"SELECT {LOT_COLUMNS} FROM sim_material_lots WHERE lot_no IN ({{marks}}) ORDER BY lot_no",
    "items": f"SELECT {ITEM_COLUMNS} FROM sim_items WHERE item_code IN ({{marks}}) ORDER BY item_code",
    "boms": ("SELECT * FROM sim_bom_headers WHERE bom_type = %s AND parent_item_code IN ({marks}) "
             "ORDER BY parent_item_code, effective_from"),
    "lines": f"SELECT {LINE_COLUMNS} FROM sim_mbom_lines WHERE bom_id IN ({{marks}}) ORDER BY bom_id, line_no",
    "route_ops": ("SELECT routing_id, op_no, work_centre_code, description FROM sim_routing_operations "
                  "WHERE routing_id IN ({marks}) ORDER BY routing_id, op_no"),
    "shipments": ("SELECT shipment_no, invoice_date, promised_date, shipped_at, delivered_at, on_time, days_late, "
                  "status FROM sim_shipments WHERE shipment_no IN ({marks}) ORDER BY shipment_no"),
}
PRODUCT_SHIPMENTS_SQL = ("SELECT DISTINCT shipment_no FROM sim_serial_allocations WHERE product_code = %s "
                         "AND shipment_no IS NOT NULL")
# the whole MBOM (the all-products standard cost; ~60,000 lines)
BOM_READS = {
    "items": f"SELECT {ITEM_COLUMNS} FROM sim_items ORDER BY item_code",
    "boms": "SELECT * FROM sim_bom_headers WHERE bom_type = %s ORDER BY parent_item_code, effective_from",
    "lines": f"SELECT {LINE_COLUMNS} FROM sim_mbom_lines ORDER BY bom_id, line_no",
}
WORK_CENTRES_SQL = ("SELECT work_centre_code, work_centre_name, kind, machine_id, hourly_rate_inr, hours_per_day "
                    "FROM sim_work_centres ORDER BY work_centre_code")
# the MBOM components on a carton / tape / packing line (PACKAGING_WORDS)
PACKAGING_SQL = ("SELECT DISTINCT component_item_code AS item_code FROM sim_mbom_lines "
                 "WHERE INSTR(LOWER(role), 'carton') > 0 OR INSTR(LOWER(role), 'tape') > 0 "
                 "OR INSTR(LOWER(role), 'packing') > 0 OR INSTR(LOWER(role), 'packaging') > 0")
SUPPLY_READS = {
    "po_lines": ("SELECT po_no, line_no, po_kind, vendor_id, item_code, supply_policy, ordered_qty, unit_price_inr, "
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
                       "ORDER BY vendor_id"),
}
STOCK_DATE_SQL = "SELECT MAX(report_date) AS d FROM fact_stock_ledger WHERE report_date <= %s"
LAST_FINISH_SQL = "SELECT MAX(actual_finish) AS d FROM sim_production_orders"

# ---- the all-products sums (MySQL works them out). _F = the orders whose order date is in the from / to filter
# (params: from, from, to, to - None = open); every order of a tree has its finished order's date.
_F = "(%s IS NULL OR o.order_date >= %s) AND (%s IS NULL OR o.order_date <= %s)"
_EPS = "0.000001"
_REWORK = "'" + REWORK_REASON + "'"
_DONE = "('" + "', '".join(OPEN_STATUSES_EXCLUDED) + "')"
LEVEL_SQL = ("SELECT o.order_level AS order_level, COUNT(*) AS orders, SUM(o.started_qty) AS started_qty, "
             "SUM(o.good_qty) AS good_qty, SUM(o.scrap_qty) AS scrap_qty, SUM(o.rework_qty) AS rework_qty, "
             "SUM(o.scrap_material_cost_inr) AS scrap_material FROM sim_production_orders o WHERE " + _F +
             " GROUP BY o.order_level")
WIP_SQL = ("SELECT o.order_no AS order_no, o.order_level AS order_level, o.item_code AS item_code, o.status AS status, "
           "o.released_at AS released_at FROM sim_production_orders o WHERE (o.status IS NULL OR o.status NOT IN "
           + _DONE + ") AND " + _F + " ORDER BY o.order_no")
# the delay in hours of each order (actual - planned finish)
_DELAY = ("CASE WHEN o.planned_finish IS NOT NULL AND o.actual_finish IS NOT NULL THEN "
          "(UNIX_TIMESTAMP(o.actual_finish) - UNIX_TIMESTAMP(o.planned_finish)) / 3600.0 END")
SCHEDULE_SQL = ("SELECT d.order_level AS order_level, COUNT(*) AS orders, "
                "SUM(CASE WHEN d.h <= 0 THEN 1 ELSE 0 END) AS on_time, "
                "SUM(CASE WHEN d.h > 0 THEN 1 ELSE 0 END) AS late, SUM(CASE WHEN d.h > 0 THEN d.h ELSE 0 END) AS late_sum, "
                "MAX(CASE WHEN d.h > 0 THEN d.h END) AS late_max FROM (SELECT o.order_level AS order_level, "
                + _DELAY + " AS h FROM sim_production_orders o WHERE o.planned_finish IS NOT NULL "
                "AND o.actual_finish IS NOT NULL AND " + _F + ") d GROUP BY d.order_level")
# the finished products with a late order (params: FINISHED, then _F)
DELAYS_SQL = ("SELECT d.item_code AS product_code, COUNT(*) AS orders, "
              "SUM(CASE WHEN d.h > 0 THEN 1 ELSE 0 END) AS late, SUM(CASE WHEN d.h > 0 THEN d.h ELSE 0 END) AS late_sum, "
              "MAX(CASE WHEN d.h > 0 THEN d.h END) AS late_max FROM (SELECT o.item_code AS item_code, " + _DELAY +
              " AS h FROM sim_production_orders o WHERE o.order_level = %s AND " + _F + ") d GROUP BY d.item_code "
              "HAVING SUM(CASE WHEN d.h > 0 THEN 1 ELSE 0 END) > 0")
# the operation logs by (level, operation, its route description): times, costs, late logs (over planned minutes).
# Summed first by (level, routing, operation, work centre), then named (a route lookup per group, not per log).
# One product family (part, see PARTS_SQL) a query: params _F, then _part_params.
_PART = "(o.order_no = %s OR o.order_no LIKE %s)"
_PLANNED_MIN = "(COALESCE(g.planned_setup_min, 0) + COALESCE(g.planned_run_min, 0) + 0E0)"
_ACTUAL_MIN = "(COALESCE(g.actual_setup_min, 0) + COALESCE(g.actual_run_min, 0) + COALESCE(g.downtime_min, 0) + 0E0)"
_LOGS = ("FROM sim_production_orders o JOIN sim_operation_logs g ON g.order_no = o.order_no")
_OP_SUMS = ("logs", "units", "planned_run", "actual_run", "planned_setup", "actual_setup", "downtime", "planned",
            "actual", "late_logs", "excess", "planned_cost", "actual_cost")
_OP_NAME = "COALESCE(NULLIF(r.description, ''), x.work_centre_code)"
OPS_SQL = (
    "SELECT /*+ NO_MERGE(x) */ x.order_level AS order_level, x.op_no AS op_no, " + _OP_NAME + " AS name, "
    + ", ".join(f"SUM(x.{c}) AS {c}" for c in _OP_SUMS) + " FROM (SELECT /*+ INDEX(g "
    "ix_sim_operation_logs_order_no_cover) */ o.order_level AS order_level, g.routing_id AS routing_id, "
    "g.op_no AS op_no, g.work_centre_code AS work_centre_code, COUNT(*) AS logs, SUM(g.input_qty) AS units, "
    "SUM(g.planned_run_min) AS planned_run, SUM(g.actual_run_min) AS actual_run, "
    "SUM(g.planned_setup_min) AS planned_setup, SUM(g.actual_setup_min) AS actual_setup, "
    "SUM(g.downtime_min) AS downtime, SUM(" + _PLANNED_MIN + ") AS planned, SUM(" + _ACTUAL_MIN + ") AS actual, "
    "SUM(CASE WHEN " + _ACTUAL_MIN + " > " + _PLANNED_MIN + " THEN 1 ELSE 0 END) AS late_logs, "
    "SUM(CASE WHEN " + _ACTUAL_MIN + " > " + _PLANNED_MIN + " THEN " + _ACTUAL_MIN + " - " + _PLANNED_MIN +
    " ELSE 0 END) AS excess, SUM(g.planned_cost_inr) AS planned_cost, SUM(g.actual_cost_inr) AS actual_cost "
    + _LOGS + " WHERE " + _F + " AND " + _PART + " GROUP BY o.order_level, g.routing_id, g.op_no, g.work_centre_code) x "
    "LEFT JOIN sim_routing_operations r ON r.routing_id = x.routing_id AND r.op_no = x.op_no "
    "GROUP BY x.order_level, x.op_no, " + _OP_NAME)
# the operation cost split of every log (_log_split / _planned_log_cost in SQL), summed by (product, level, work
# centre), then by the work centre's element. The units scrapped at this or a later operation = input - the order's
# good output (units flow from one operation to the next: the same as summing the scrap of the later logs, on every
# generated record). Only a log with rework units has a rework part and only a log with input over the order's good
# output a scrap part (the CASE guards skip the arithmetic on the other ~90 % of the logs).
_WC_ELEMENT = ("CASE WHEN LOWER(COALESCE(w.kind, '')) = 'machine' THEN 'machine_time' "
               "WHEN LOWER(COALESCE(w.kind, '')) IN ('inspection', 'test') THEN 'inspection_test' "
               "WHEN SUBSTR(UPPER(x.work_centre_code), 1, 4) = 'PACK' THEN 'packaging' "
               "WHEN SUBSTR(UPPER(x.work_centre_code), 1, 4) = 'ASSY' THEN 'assembly' ELSE 'labour' END")
_RUN = "(COALESCE(g.actual_run_min, 0) + 0E0)"
_UNITS = "(COALESCE(g.input_qty, 0) + 0E0)"
_RW = ("(CASE WHEN " + _UNITS + " > " + _EPS + " THEN COALESCE(g.rework_qty, 0) * COALESCE(g.planned_run_min, 0) / "
       + _UNITS + " * " + str(REWORK_TIME_FACTOR) + " ELSE 0 END)")
_PER_MIN = ("(CASE WHEN " + _ACTUAL_MIN + " > " + _EPS + " THEN COALESCE(g.actual_cost_inr, 0) / " + _ACTUAL_MIN +
            " ELSE 0 END)")
_REWORK_MIN = "(CASE WHEN " + _RUN + " < " + _RW + " THEN " + _RUN + " ELSE " + _RW + " END)"
_NET_MIN = "(" + _RUN + " - (CASE WHEN g.rework_qty > 0 THEN " + _REWORK_MIN + " ELSE 0 END))"
_LATER_MIN = "(" + _NET_MIN + " / " + _UNITS + " * (COALESCE(g.input_qty, 0) - COALESCE(o.good_qty, 0) + 0E0))"
_LOG_SCRAP = ("CASE WHEN g.input_qty > o.good_qty AND " + _UNITS + " > " + _EPS + " THEN (CASE WHEN " + _NET_MIN +
              " < " + _LATER_MIN + " THEN " + _NET_MIN + " ELSE " + _LATER_MIN + " END) * " + _PER_MIN +
              " ELSE 0 END")
_LOG_REWORK = "CASE WHEN g.rework_qty > 0 THEN " + _REWORK_MIN + " * " + _PER_MIN + " ELSE 0 END"
_LOG_PLANNED = ("CASE WHEN " + _PLANNED_MIN + " <= " + _EPS + " OR " + _UNITS + " <= " + _EPS + " THEN "
                "COALESCE(g.planned_cost_inr, 0) + 0E0 ELSE COALESCE(g.planned_cost_inr, 0) * "
                "(COALESCE(g.planned_setup_min, 0) + COALESCE(g.planned_run_min, 0) / " + _UNITS +
                " * COALESCE(o.good_qty, 0)) / " + _PLANNED_MIN + " END")
LOG_SPLIT_SQL = (
    "SELECT /*+ NO_MERGE(x) */ x.product_code AS product_code, x.order_level AS order_level, " + _WC_ELEMENT +
    " AS element, SUM(x.planned) AS planned, SUM(x.actual - x.rework - x.scrap) AS rest, SUM(x.rework) AS rework, "
    "SUM(x.scrap) AS scrap FROM (SELECT /*+ INDEX(g ix_sim_operation_logs_order_no_cover) */ "
    "t.item_code AS product_code, o.order_level AS order_level, g.work_centre_code AS work_centre_code, "
    "SUM(" + _LOG_PLANNED + ") AS planned, SUM(COALESCE(g.actual_cost_inr, 0) + 0E0) AS actual, "
    "SUM(" + _LOG_REWORK + ") AS rework, SUM(" + _LOG_SCRAP + ") AS scrap " + _LOGS +
    " JOIN sim_production_orders t ON t.order_no = o.top_order_no WHERE " + _F + " AND " + _PART +
    " GROUP BY t.item_code, o.order_level, g.work_centre_code) x "
    "LEFT JOIN sim_work_centres w ON w.work_centre_code = x.work_centre_code "
    "GROUP BY x.product_code, x.order_level, " + _WC_ELEMENT)
# the actual material split (_order_material in SQL), level by level: machined orders use supplier lots only,
# subassembly orders also machined lots, finished orders also subassembly lots. A supplier lot's issue goes to its
# item's element (packaging / raw material / purchased components) with the outside-processing share of the lot's
# invoices; a made lot's issue is split like the order that made the lot; the material in scrapped units moves pro
# rata to scrap; rework replacements to rework.
MATERIAL_COLUMNS = ("raw_material", "purchased_components", "packaging", "outside_processing", "scrap", "rework")
_BOUGHT = ("raw_material", "purchased_components", "packaging")
_PACK = "SELECT item_code FROM (" + PACKAGING_SQL + ") p"
# the share in floating point (+ 0E0), as the one-product path works it out: MySQL's DECIMAL division keeps only 4
# places, and integer amounts would divide to 0 elsewhere
_SHARE = ("SELECT lot_no, (SUM(CASE WHEN invoice_kind <> '" + MATERIAL + "' THEN COALESCE(amount_inr, 0) ELSE 0 END) "
          "+ 0E0) / SUM(COALESCE(amount_inr, 0)) AS s FROM sim_supplier_invoices WHERE lot_no IS NOT NULL GROUP BY lot_no "
          "HAVING SUM(CASE WHEN invoice_kind <> '" + MATERIAL + "' THEN COALESCE(amount_inr, 0) ELSE 0 END) > " + _EPS +
          " AND SUM(COALESCE(amount_inr, 0)) > " + _EPS)
_NO_SHARE = "SELECT lot_no, 0E0 AS s FROM sim_material_lots WHERE 1 = 0"     # without the supply records
_LOT_SHARE = ("CASE WHEN COALESCE(NULLIF(l.unit_price_inr, 0), it.std_cost_inr, 0) > " + _EPS +
              " THEN COALESCE(sh.s, 0) ELSE 0 END")
_LOT_ELEMENT = ("CASE WHEN pk.item_code IS NOT NULL THEN 'packaging' WHEN it.item_type = 'Raw stock' "
                "THEN 'raw_material' ELSE 'purchased_components' END")


def _base_column(column):
    if column in _BOUGHT:
        return (f"SUM(CASE WHEN i.reason <> {_REWORK} AND l.source_order_no IS NULL AND {_LOT_ELEMENT} = '{column}' "
                f"THEN (i.cost_inr + 0E0) * (1 - {_LOT_SHARE}) ELSE 0 END)")
    if column == "outside_processing":
        return (f"SUM(CASE WHEN i.reason <> {_REWORK} AND l.source_order_no IS NULL THEN (i.cost_inr + 0E0) * "
                f"{_LOT_SHARE} ELSE 0 END)")
    return "0E0"


_MAT_BASE = ("SELECT i.order_no AS order_no, "
             + ", ".join(f"{_base_column(c)} AS {c}" for c in MATERIAL_COLUMNS) + ", "
             "SUM(CASE WHEN i.reason = " + _REWORK + " THEN i.cost_inr + 0E0 ELSE 0 END) AS rew "
             "FROM sim_production_orders po JOIN sim_material_issues i ON i.order_no = po.order_no "
             "LEFT JOIN sim_material_lots l ON l.lot_no = i.lot_no "
             "LEFT JOIN sim_items it ON it.item_code = l.item_code LEFT JOIN pack pk ON pk.item_code = l.item_code "
             "LEFT JOIN share sh ON sh.lot_no = l.lot_no WHERE (po.order_no = %s OR po.order_no LIKE %s) GROUP BY i.order_no")


def _made(prev):
    """Per consumer order: its issues from the lots made by the orders of prev, split like them."""
    return ("SELECT /*+ NO_MERGE(v) JOIN_ORDER(v, l, i) */ i.order_no AS order_no, "
            + ", ".join(f"SUM((i.cost_inr + 0E0) * v.{c} / v.whole) AS {c}" for c in MATERIAL_COLUMNS)
            + " FROM " + prev + " v JOIN sim_material_lots l ON l.source_order_no = v.order_no "
            "JOIN sim_material_issues i ON i.lot_no = l.lot_no WHERE i.reason <> " + _REWORK + " AND v.whole > " +
            _EPS + " GROUP BY i.order_no")


def _finish(level, mades):
    """The orders of one level: base + made parts, the material in scrapped units moved to scrap, rework added."""
    def add(c):
        return " + ".join([f"COALESCE(b.{c}, 0)"] + [f"COALESCE({m}.{c}, 0)" for m in mades])
    inner = ("SELECT o.order_no AS order_no, o.item_code AS item_code, o.order_date AS order_date, "
             "COALESCE(o.scrap_material_cost_inr, 0) + 0E0 AS sm, COALESCE(b.rew, 0) AS rew, "
             + ", ".join(f"{add(c)} AS {c}" for c in MATERIAL_COLUMNS)
             + " FROM sim_production_orders o LEFT JOIN base b ON b.order_no = o.order_no "
             + "".join(f"LEFT JOIN {m} ON {m}.order_no = o.order_no " for m in mades)
             + f"WHERE o.order_level = '{level}' AND (o.order_no = %s OR o.order_no LIKE %s)")
    whole = " + ".join(MATERIAL_COLUMNS)
    y = f"SELECT /*+ NO_MERGE(x) */ x.*, {whole} AS whole_in FROM ({inner}) x"
    z = f"SELECT /*+ NO_MERGE(y) */ y.*, CASE WHEN y.sm < y.whole_in THEN y.sm ELSE y.whole_in END AS s FROM ({y}) y"
    k = (f"SELECT /*+ NO_MERGE(z) */ z.*, CASE WHEN z.whole_in > {_EPS} THEN 1 - z.s / z.whole_in ELSE 0 END AS k "
         f"FROM ({z}) z")
    outs = []
    for c in MATERIAL_COLUMNS:
        e = f"w.{c} * w.k"
        if c == "scrap":
            e += f" + CASE WHEN w.s > {_EPS} THEN w.s ELSE 0 END"
        if c == "rework":
            e += f" + CASE WHEN w.rew > {_EPS} THEN w.rew ELSE 0 END"
        outs.append(f"{e} AS {c}")
    final = (f"SELECT /*+ NO_MERGE(w) */ w.order_no AS order_no, w.item_code AS item_code, "
             f"w.order_date AS order_date, {', '.join(outs)} FROM ({k}) w")
    return f"SELECT /*+ NO_MERGE(f) */ f.*, {' + '.join('f.' + c for c in MATERIAL_COLUMNS)} AS whole FROM ({final}) f"


def _material_sql(share):
    """(product, element sums of its finished orders in _F) rows, then ('level', rework replacements of the orders
    in _F by level) rows, of the orders of one part (_part_params) - params: _part_params x 4, then _F twice."""
    sums = ", ".join(f"SUM(v.{c}) AS {c}" for c in MATERIAL_COLUMNS)
    zeros = ", ".join(f"0E0 AS {c}" for c in MATERIAL_COLUMNS[:-1])
    return ("WITH pack AS (" + _PACK + "), share AS (" + share + "), base AS (" + _MAT_BASE + "), "
            "vm AS (" + _finish(MACHINED, []) + "), mm AS (" + _made("vm") + "), "
            "vs AS (" + _finish(SUBASSEMBLY, ["mm"]) + "), ms AS (" + _made("vs") + "), "
            "vf AS (" + _finish(FINISHED, ["mm", "ms"]) + ") "
            "SELECT 'product' AS kind, v.item_code AS code, COUNT(*) AS orders, " + sums + " FROM vf v "
            "WHERE (%s IS NULL OR v.order_date >= %s) AND (%s IS NULL OR v.order_date <= %s) GROUP BY v.item_code "
            "UNION ALL SELECT 'level' AS kind, o.order_level AS code, COUNT(*) AS orders, " + zeros +
            ", SUM(b.rew) AS rework FROM base b JOIN sim_production_orders o ON o.order_no = b.order_no WHERE " + _F +
            " GROUP BY o.order_level")


MATERIAL_SQL = _material_sql(_SHARE)
MATERIAL_NO_SUPPLY_SQL = _material_sql(_NO_SHARE)
# 18-Dec: the material split runs one product family at a time (one statement over all ~660,000 issues took 11-25 s
# on the laptop, too close to the 30 s query limit). A part = the order numbers before the 2nd '-' ('PO-TP' ->
# PO-TP-0001, PO-TP-0001-SA ...): an order tree and the made lots it uses never cross a family (checked on the
# 18-Dec records: 0 orders under a top order of another part, 0 made lots issued to an order of another part).
PARTS_SQL = ("SELECT DISTINCT SUBSTRING_INDEX(order_no, '-', 2) AS part FROM sim_production_orders "
             "WHERE order_level = %s ORDER BY part")


def _part_params(part):
    """(the part's own number, its LIKE pattern 'part-%' with LIKE's wildcards escaped)."""
    return (part, part.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "-%")


# the planned material: good output by finished product, MBOM revision and order date (params: FINISHED, _F)
PLANNED_SQL = ("SELECT o.item_code AS item_code, o.bom_id AS bom_id, o.order_date AS order_date, "
               "SUM(o.good_qty) AS good, COUNT(*) AS orders FROM sim_production_orders o WHERE o.order_level = %s "
               "AND " + _F + " GROUP BY o.item_code, o.bom_id, o.order_date")
# the shipments by invoice month (params: from, from, to, to on the invoice date)
_MONTH = "COALESCE(SUBSTR(CAST(s.invoice_date AS CHAR), 1, 7), 'unknown')"
DELIVERY_SQL = ("SELECT " + _MONTH + " AS month, COUNT(*) AS shipments, "
                "SUM(CASE WHEN s.status = 'Delivered' THEN 1 ELSE 0 END) AS delivered, "
                "SUM(CASE WHEN s.status = 'Delivered' AND s.on_time = 'Y' THEN 1 ELSE 0 END) AS on_time, "
                "SUM(CASE WHEN s.status = 'Delivered' AND COALESCE(s.on_time, '') <> 'Y' THEN 1 ELSE 0 END) AS late, "
                "SUM(CASE WHEN s.status = 'Delivered' AND COALESCE(s.on_time, '') <> 'Y' THEN COALESCE(s.days_late, 0) "
                "ELSE 0 END) AS late_days FROM sim_shipments s WHERE (%s IS NULL OR s.invoice_date >= %s) "
                "AND (%s IS NULL OR s.invoice_date <= %s) GROUP BY " + _MONTH)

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


def _rows_in(name, keys, params=()):
    """The IN_READS rows of these keys, IN_CHUNK keys a query (the keys are driver parameters)."""
    keys = sorted({k for k in keys if k not in (None, "")})
    out = []
    for start in range(0, len(keys), IN_CHUNK):
        part = keys[start:start + IN_CHUNK]
        out += _rows(IN_READS[name].format(marks=", ".join(["%s"] * len(part))), tuple(params) + tuple(part))
    return out


def _together(*makes):
    """These reads side by side (production.together: one read-only connection each)."""
    try:
        return production.together(*makes)
    except production.Unavailable as exc:
        raise Unavailable(MYSQL_DOWN) from exc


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


def _add(into, part, scale=1.0):
    for key, value in part.items():
        into[key] = into.get(key, 0.0) + value * scale
    return into


def _read_common():
    """The table list and the small tables both views use (work centres, packaging items, supply paths)."""
    found = {str(r["name"]).lower(): r.get("created") for r in _rows(TABLES_SQL, (warehouse.database_name(),))}
    missing = [t for t in CORE_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "has": {}, "missing_optional": []}
    has = {group: all(t in found for t in names) for group, names in OPTIONAL.items()}
    data = {"ready": True, "missing": [], "has": has,
            "missing_optional": [t for names in OPTIONAL.values() for t in names if t not in found],
            "created": found}
    supply = list(SUPPLY_READS) if has["supply"] else []
    rows = _together(lambda: _rows(WORK_CENTRES_SQL), lambda: _rows(PACKAGING_SQL),
                     lambda: _rows(STOCK_DATE_SQL, (today(),)) if has["real_stock"] else [],
                     *[lambda name=name: _rows(SUPPLY_READS[name]) for name in supply])
    data["work_centres"], packaging, stock = rows[:3]
    for name in SUPPLY_READS:
        data[name] = []
    data.update(zip(supply, rows[3:]))
    last = [] if stock and stock[0].get("d") else _rows(LAST_FINISH_SQL)     # only without a stock date
    data["packaging_items"] = {r["item_code"] for r in packaging}
    data["stock_date"] = _day(stock[0]["d"]) if stock and stock[0].get("d") else None
    data["last_finish"] = _day(last[0]["d"]) if last and last[0].get("d") else None
    data["wc"] = {w["work_centre_code"]: w for w in data["work_centres"]}
    data["supplier_name"] = {s["supplier_id"]: s["supplier_name"] for s in data["suppliers"]}
    data["supplier_name"].update({s["vendor_id"]: s["vendor_name"] for s in data["subcontractors"]})
    data["std_osp_share"] = {s["supply_policy"]: _num(s["service_share_pct"]) / 100.0 for s in data["subcontractors"]}
    invoices_by_lot = defaultdict(list)
    for row in data["invoices"]:
        if row.get("lot_no"):
            invoices_by_lot[row["lot_no"]].append(row)
    data["osp_share"] = {}
    for lot_no, invoices in invoices_by_lot.items():
        material = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] == MATERIAL)
        service = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] != MATERIAL)
        if service > EPS and material + service > EPS:
            data["osp_share"][lot_no] = service / (material + service)
    data["iqc_of"] = {i["grn_no"]: i for i in data["iqcs"]}
    return data


def _common():
    return _cached(("common",), _read_common, ok=lambda d: d["ready"])


def _read_product(common, product):
    """One finished product's records on top of the common ones (see the reading note)."""
    data = {**common, "product": product}
    trees = _together(*[lambda sql=sql: _rows(sql, (product, FINISHED)) for sql in SCOPE_READS.values()],
                      lambda: [r["shipment_no"] for r in _rows(PRODUCT_SHIPMENTS_SQL, (product,))]
                      if data["has"].get("order_to_sale") else [])
    data.update(zip(SCOPE_READS, trees))
    shipment_nos = trees[-1]
    # the lots the issues used, the orders of other trees that made them, their issues ... down to supplier lots
    have = {o["order_no"] for o in data["orders"]}
    data["lots"], seen, new = [], set(), {i["lot_no"] for i in data["issues"]}
    for _depth in range(CLOSURE_DEPTH):
        new -= seen
        if not new:
            break
        lots = _rows_in("lots", new)
        seen |= new
        data["lots"] += lots
        sources = {lot["source_order_no"] for lot in lots if lot.get("source_order_no")} - have
        if not sources:
            break
        orders, issues = _together(lambda: _rows_in("orders", sources), lambda: _rows_in("issues", sources))
        have |= {o["order_no"] for o in orders}
        data["orders"] += orders
        data["issues"] += issues
        new = {i["lot_no"] for i in issues}
    # the MBOM tree: every revision of every item under the product
    data["boms"], data["lines"], codes, todo = [], [], set(), {product}
    for _depth in range(CLOSURE_DEPTH):
        todo -= codes
        if not todo:
            break
        codes |= todo
        boms = _rows_in("boms", todo, ("MBOM",))
        lines = _rows_in("lines", {b["bom_id"] for b in boms})
        data["boms"] += boms
        data["lines"] += lines
        todo = {line["component_item_code"] for line in lines}
    codes |= ({o["item_code"] for o in data["orders"]} | {lot["item_code"] for lot in data["lots"]}
              | {i["item_code"] for i in data["issues"]})
    data["items"], data["route_ops"], data["shipments"] = _together(
        lambda: _rows_in("items", codes), lambda: _rows_in("route_ops", {g["routing_id"] for g in data["logs"]}),
        lambda: _rows_in("shipments", shipment_nos))
    data["shipment_products"] = {s: {product} for s in shipment_nos}
    _index(data)
    return data


def _created(data, table):
    value = data["created"].get(table)
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat(timespec="minutes")
    return str(value) if value else None


def _index_bom(data):
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["lines_of"] = defaultdict(list)
    for line in data["lines"]:
        data["lines_of"][line["bom_id"]].append(line)
    data["boms_of"] = defaultdict(list)
    data["bom"] = {}
    for b in data["boms"]:
        data["bom"][b["bom_id"]] = b
        data["boms_of"][b["parent_item_code"]].append(b)


def _index(data):
    _index_bom(data)
    data["order"] = {o["order_no"]: o for o in data["orders"]}
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"]}
    data["op_name"] = {(r["routing_id"], int(r["op_no"])): r["description"] for r in data["route_ops"]}
    for name in ("issues", "logs"):
        by = defaultdict(list)
        for row in data[name]:
            by[row["order_no"]].append(row)
        data[f"{name}_of"] = by
    # the order trees
    data["children_of"] = defaultdict(list)
    data["tree_of"] = defaultdict(list)
    for o in data["orders"]:
        if o.get("parent_order_no"):
            data["children_of"][o["parent_order_no"]].append(o)
        data["tree_of"][o.get("top_order_no") or o["order_no"]].append(o)
    for o in data["orders"]:
        top = data["order"].get(o.get("top_order_no") or o["order_no"])
        o["product_code"] = top["item_code"] if top else None
    data["finished_of"] = defaultdict(list)
    for o in data["orders"]:
        if o["order_level"] == FINISHED:
            data["finished_of"][o["item_code"]].append(o)
    data["memo"] = {"lot": {}, "mat": {}, "ops": {}, "std": {}, "pmat": {}, "lots": {}}


def _product_data(product):
    common = _common()
    if not common["ready"]:
        return common
    return _cached(("product", product), lambda: _read_product(common, product))


def _bom_data(common):
    """The whole MBOM with the lookups _std_unit needs (the all-products planned material)."""
    def make():
        rows = _together(*[lambda name=name, sql=sql: _rows(sql, ("MBOM",) if name == "boms" else ())
                           for name, sql in BOM_READS.items()])
        data = {**common, **dict(zip(BOM_READS, rows)), "memo": {"std": {}}}
        _index_bom(data)
        return data
    return _cached(("bom",), make)


def _version(data):
    parts = {"stock_date": _iso(data.get("stock_date")), "bom": _created(data, "sim_mbom_lines"),
             "production": _created(data, "sim_production_orders"), "supply": _created(data, "sim_supplier_invoices"),
             "order_to_sale": _created(data, "sim_order_margins") or _created(data, "sim_serial_allocations")}
    text = (f"data {parts['stock_date'] or 'unknown'} | bom {parts['bom'] or '-'} | production "
            f"{parts['production'] or '-'} | supply {parts['supply'] or '-'} | order-to-sale "
            f"{parts['order_to_sale'] or '-'}")
    return text, parts


def _as_of(data):
    """The stock date; without it the newest actual finish of any order."""
    return data.get("stock_date") or data.get("last_finish")


def _base(data):
    ready = bool(data and data["ready"])
    version, parts = _version(data) if ready else (None, None)
    return {"ready": ready, "synthetic": True, "error": None, "note": SYNTHETIC_NOTE,
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(CORE_TABLES)},
            "sources": {"production": ready, **{g: bool(ready and data["has"].get(g)) for g in OPTIONAL}},
            "missing_optional": list(data["missing_optional"]) if ready else [],
            "cost_version": version, "cost_version_parts": parts, "as_of": _iso(_as_of(data)) if ready else None}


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


# ---------- small helpers ----------

def _description(data, code):
    return (data["item"].get(code) or {}).get("description") or code


# ---------- metrics() ----------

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
    """The metrics reply (see the module text)."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    f = {"product": product or None, "from": _date(date_from), "to": _date(date_to)}
    if f["from"] and f["to"] and f["from"] > f["to"]:
        raise BadRequest(BAD_RANGE)
    filters = {"product": f["product"], "from": _iso(f["from"]), "to": _iso(f["to"])}
    key = ("metrics", product, f["from"], f["to"])
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < hit[2]:
        return hit[1]
    # the material plan (its own reads, ~5 s cold) is read side by side with this module's reads
    plan = []
    reader = threading.Thread(target=lambda: plan.append(_plan()), name="metrics-plan", daemon=True)
    reader.start()
    try:
        common = _common()
        reply = {**_base(common), "filters": filters, "metrics": []}
        if not common["ready"]:
            return reply
        if product:
            data = _product_data(product)
            if not data["finished_of"].get(product):
                raise NotFound(NO_PRODUCT.format(code=product))
            facts = _facts_product(data, f)
        else:
            data, facts = common, _facts_all(common, f)
    finally:
        reader.join()
    return _cached(key, lambda: {**reply, "metrics": _metrics(data, f, facts, plan[0])})


def _plan():
    """The material plan (expected scenario), read side by side with the production records; a failure is kept."""
    try:
        return materials.overview()
    except (materials.Unavailable, materials.BadRequest) as exc:
        return exc
    except Exception as exc:     # a bug in the plan: logged, the shortages metric says so, the others still show
        log.exception("Thread metrics: the material plan failed")
        return exc


def _metrics(data, f, facts, plan):
    items = _product_items(data, f["product"]) if f["product"] else None
    out = [_shortages(plan, items)]
    if data["has"].get("supply"):
        out += [_lead_time(data, f, items, facts["item"]), _vendor_held(data, items), _rejection(data, f, items)]
    else:
        out += [_missing(k, "supply") for k in ("supplier_lead_time", "vendor_held_stock", "incoming_rejection")]
    out += [_cycle_time(facts["ops"]), _wip(data, facts["wip"])]
    out += _yields(facts["levels"], facts["scrap_cost"], facts["rework_cost"])
    out += [_schedule(facts["schedule"])]
    out.append(_delivery(facts["delivery"]) if data["has"].get("order_to_sale")
               else _missing("delivery_adherence", "order_to_sale"))
    out.append(_cost_variance(facts["planned"], facts["actual"], facts["units"], facts["tops"]))
    out += _delays(facts["descriptions"], facts["delays"], facts["ops"], facts["tops"])
    out += _overruns(facts["descriptions"], facts["products"], facts["ops"])
    return out


# ---- the facts behind the metrics: from one product's records (Python) or over all products (MySQL)

def _new_op():
    return defaultdict(float)


def _new_level():
    return defaultdict(float)


def _facts_product(data, f):
    """The facts of one product's records (the rules in the module text, worked out in Python)."""
    orders = [o for o in data["orders"] if o["product_code"] == f["product"] and _in(o.get("order_date"), f)]
    tops = [o for o in orders if o["order_level"] == FINISHED]
    ops = defaultdict(_new_op)
    for o in orders:
        for g in data["logs_of"].get(o["order_no"], ()):
            s = ops[_op_key(data, o, g)]
            planned = _num(g["planned_setup_min"]) + _num(g["planned_run_min"])
            actual = _num(g["actual_setup_min"]) + _num(g["actual_run_min"]) + _num(g["downtime_min"])
            s["logs"] += 1
            s["units"] += _num(g["input_qty"])
            s["planned_run"] += _num(g["planned_run_min"])
            s["actual_run"] += _num(g["actual_run_min"])
            s["planned_setup"] += _num(g["planned_setup_min"])
            s["actual_setup"] += _num(g["actual_setup_min"])
            s["downtime"] += _num(g["downtime_min"])
            s["planned"] += planned
            s["actual"] += actual
            if actual > planned:
                s["late_logs"] += 1
                s["excess"] += actual - planned
            s["planned_cost"] += _num(g["planned_cost_inr"])
            s["actual_cost"] += _num(g["actual_cost_inr"])
    levels = {level: _new_level() for level in LEVEL_ORDER}
    scrap_cost = defaultdict(lambda: defaultdict(float))
    rework_cost = defaultdict(float)
    schedule = defaultdict(lambda: {"orders": 0, "on_time": 0, "late": 0, "late_sum": 0.0, "late_max": None})
    for o in orders:
        s = levels.setdefault(o["order_level"], _new_level())
        s["orders"] += 1
        for name in ("started_qty", "good_qty", "scrap_qty", "rework_qty"):
            s[name] += _num(o[name])
        scrap_cost[o["order_level"]]["material"] += _num(o["scrap_material_cost_inr"])
        _, actual = _order_ops(data, o["order_no"])
        scrap_cost[o["order_level"]]["operations"] += actual.get("scrap", 0.0)
        rework_cost[o["order_level"]] += actual.get("rework", 0.0) + sum(
            _num(i["cost_inr"]) for i in data["issues_of"].get(o["order_no"], ()) if i.get("reason") == REWORK_REASON)
        delay = _delay_h(o)
        if delay is not None:
            schedule[o["order_level"]]["orders"] += 1
            _late(schedule[o["order_level"]], delay)
    delays = {}
    for o in tops:
        d = delays.setdefault(o["item_code"], {"orders": 0, "on_time": 0, "late": 0, "late_sum": 0.0,
                                               "late_max": None})
        d["orders"] += 1
        delay = _delay_h(o)
        if delay is not None:
            _late(d, delay)
    planned, actual, units = _rollup(data, tops)
    by = defaultdict(list)
    for o in tops:
        by[o["item_code"]].append(o)
    products = {}
    for code, rows in by.items():
        p, a, u = _rollup(data, rows)
        products[code] = {"planned": p, "actual": a, "units": u, "orders": len(rows)}
    shipments = [s for s in data["shipments"] if _in(s.get("invoice_date"), f)
                 and (not f["product"] or f["product"] in data["shipment_products"].get(s["shipment_no"], ()))]
    return {"ops": ops, "wip": [o for o in orders if o.get("status") not in OPEN_STATUSES_EXCLUDED],
            "levels": levels, "scrap_cost": scrap_cost, "rework_cost": rework_cost, "schedule": schedule,
            "delivery": _delivery_facts(shipments), "planned": planned, "actual": actual, "units": units,
            "tops": len(tops), "delays": {k: v for k, v in delays.items() if v["late"]},
            "products": products, "descriptions": {c: _description(data, c) for c in set(delays) | set(products)},
            "item": data["item"]}


def _late(s, delay):
    if delay <= 0:
        s["on_time"] += 1
    else:
        s["late"] += 1
        s["late_sum"] += delay
        s["late_max"] = delay if s["late_max"] is None else max(s["late_max"], delay)


def _delivery_facts(shipments):
    by = defaultdict(lambda: {"shipments": 0, "delivered": 0, "on_time": 0, "late": 0, "late_days": 0.0})
    for s in shipments:
        day = _day(s.get("invoice_date"))
        m = by[day.strftime("%Y-%m") if day else "unknown"]
        delivered = s.get("status") == "Delivered"
        m["shipments"] += 1
        m["delivered"] += int(delivered)
        m["on_time"] += int(delivered and s.get("on_time") == "Y")
        if delivered and s.get("on_time") != "Y":
            m["late"] += 1
            m["late_days"] += _num(s.get("days_late"))
    return by


def _facts_all(common, f):
    """The facts over all products: MySQL works out the sums (one query per family, side by side)."""
    window = (_iso(f["from"]), _iso(f["from"]), _iso(f["to"]), _iso(f["to"]))
    material_sql = MATERIAL_SQL if common["has"].get("supply") else MATERIAL_NO_SUPPLY_SQL
    heavy = production.heavy     # the big sums: at most production.HEAVY_AT_ONCE at a time
    parts = [r["part"] for r in _rows(PARTS_SQL, (FINISHED,))]

    def material(part):
        return heavy(lambda: _rows(material_sql, _part_params(part) * 4 + window + window))

    def by_part(sql):
        return lambda part: heavy(lambda: _rows(sql, window + _part_params(part)))

    heavies = {"material": material, "ops": by_part(OPS_SQL), "log_split": by_part(LOG_SPLIT_SQL)}
    reads = {      # the small reads first (they take the pool's threads before the heavy ones wait for a place)
        "levels": lambda: _rows(LEVEL_SQL, window),
        "wip": lambda: _rows(WIP_SQL, window),
        "schedule": lambda: _rows(SCHEDULE_SQL, window),
        "delays": lambda: _rows(DELAYS_SQL, (FINISHED,) + window),
        "planned": lambda: _rows(PLANNED_SQL, (FINISHED,) + window),
        "delivery": lambda: _rows(DELIVERY_SQL, window) if common["has"].get("order_to_sale") else [],
        "bom": lambda: _bom_data(common),
        **{(name, part): lambda read=read, part=part: read(part) for name, read in heavies.items() for part in parts},
    }
    got = dict(zip(reads, _together(*reads.values())))
    for name in heavies:
        got[name] = [row for part in parts for row in got.pop((name, part))]
    bom = got["bom"]
    ops = defaultdict(_new_op)
    for r in got["ops"]:
        s = ops[(r["order_level"], int(r["op_no"]), r["name"])]
        for name in ("logs", "units", "planned_run", "actual_run", "planned_setup", "actual_setup", "downtime",
                     "planned", "actual", "late_logs", "excess", "planned_cost", "actual_cost"):
            s[name] += _num(r[name])
    levels = {level: _new_level() for level in LEVEL_ORDER}
    scrap_cost = defaultdict(lambda: defaultdict(float))
    rework_cost = defaultdict(float)
    for r in got["levels"]:
        s = levels.setdefault(r["order_level"], _new_level())
        for name in ("orders", "started_qty", "good_qty", "scrap_qty", "rework_qty"):
            s[name] += _num(r[name])
        scrap_cost[r["order_level"]]["material"] += _num(r["scrap_material"])
    products = defaultdict(lambda: {"planned": {}, "actual": {}, "units": 0.0, "orders": 0})
    for r in got["log_split"]:
        scrap_cost[r["order_level"]]["operations"] += _num(r["scrap"])
        rework_cost[r["order_level"]] += _num(r["rework"])
        p = products[r["product_code"]]
        _add(p["planned"], {r["element"]: _num(r["planned"])})
        _add(p["actual"], {r["element"]: _num(r["rest"]), "rework": _num(r["rework"]), "scrap": _num(r["scrap"])})
    for r in got["material"]:
        if r["kind"] == "level":
            rework_cost[r["code"]] += _num(r["rework"])
            continue
        _add(products[r["code"]]["actual"], {c: _num(r[c]) for c in MATERIAL_COLUMNS if _num(r[c])})
    for r in got["planned"]:
        p = products[r["item_code"]]
        good = _num(r["good"])
        p["units"] += good
        p["orders"] += int(_num(r["orders"]))
        std = _bom_std(bom, r["bom_id"], _day(r["order_date"]))
        _add(p["planned"], std, good)
    products = {k: v for k, v in products.items() if v["orders"]}     # finished products with orders in scope
    planned, actual, units = {}, {}, 0.0
    for p in products.values():
        _add(planned, p["planned"])
        _add(actual, p["actual"])
        units += p["units"]
    schedule = {r["order_level"]: {"orders": int(_num(r["orders"])), "on_time": int(_num(r["on_time"])),
                                   "late": int(_num(r["late"])), "late_sum": _num(r["late_sum"]),
                                   "late_max": r["late_max"]} for r in got["schedule"]}
    delays = {r["product_code"]: {"orders": int(_num(r["orders"])), "late": int(_num(r["late"])),
                                  "late_sum": _num(r["late_sum"]), "late_max": r["late_max"]} for r in got["delays"]}
    delivery = {r["month"]: {k: _num(r[k]) for k in ("shipments", "delivered", "on_time", "late", "late_days")}
                for r in got["delivery"]}
    return {"ops": ops, "wip": got["wip"], "levels": levels, "scrap_cost": scrap_cost, "rework_cost": rework_cost,
            "schedule": schedule, "delivery": delivery, "planned": planned, "actual": actual, "units": units,
            "tops": int(_num((levels.get(FINISHED) or {}).get("orders"))), "delays": delays, "products": products,
            "descriptions": {c: _description(bom, c) for c in set(delays) | set(products)}, "item": bom["item"]}


# ---- the metrics from the facts

def _shortages(plan, items):
    if isinstance(plan, Exception):
        return _metric("shortages", None, note=f"The material plan could not be read: {plan}")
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


def _lead_time(data, f, items, item):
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
    breakdown += [{"dimension": "item", **r} for r in _lead_rows(by_item, lambda k: (item.get(k) or {}).get("description") or k)]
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


def _cycle_time(ops):
    rows = []
    for key, s in ops.items():
        rows.append({"operation": _op_label(key), "level": key[0], "op_no": key[1], "description": key[2],
                     "logs": int(s["logs"]), "units": int(s["units"]),
                     "planned_run_min_per_unit": _r(s["planned_run"] / s["units"], 3) if s["units"] else None,
                     "actual_run_min_per_unit": _r(s["actual_run"] / s["units"], 3) if s["units"] else None,
                     "actual_vs_planned_pct": _pct(s["actual_run"], s["planned_run"]),
                     "planned_setup_min_avg": _r(s["planned_setup"] / s["logs"], 1),
                     "actual_setup_min_avg": _r(s["actual_setup"] / s["logs"], 1),
                     "downtime_min": _r(s["downtime"], 1)})
    rows.sort(key=lambda r: (-(r["actual_vs_planned_pct"] or 0), r["operation"]))
    planned = sum(s["planned_run"] for s in ops.values())
    actual = sum(s["actual_run"] for s in ops.values())
    return _metric("operation_cycle_time", _pct(actual, planned), rows,
                   {"planned_run_min": _r(planned, 1), "actual_run_min": _r(actual, 1),
                    "logs": int(sum(s["logs"] for s in ops.values()))})


def _wip(data, open_orders):
    as_of = _as_of(data)
    rows = [{"order_no": o["order_no"], "order_level": o["order_level"], "item_code": o["item_code"],
             "status": o.get("status"), "released_at": _iso(o.get("released_at")),
             "age_days": (as_of - _day(o["released_at"])).days if as_of and _day(o.get("released_at")) else None}
            for o in open_orders]
    rows.sort(key=lambda r: -(r["age_days"] or 0))
    ages = [r["age_days"] for r in rows if r["age_days"] is not None]
    return _metric("wip_age", len(rows), rows,
                   {"oldest_days": max(ages) if ages else None,
                    "avg_age_days": _r(sum(ages) / len(ages), 1) if ages else None},
                   note=WIP_NOTE if not rows else None)


def _yields(by, scrap_cost, rework_cost):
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
    material = sum(scrap_cost[level]["material"] for level, s in by.items() if s["orders"])
    operations = sum(scrap_cost[level]["operations"] for level, s in by.items() if s["orders"])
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
                {"rework_qty": int(total("rework_qty")),
                 "rework_cost_inr": _r(sum(rework_cost[level] for level, s in by.items() if s["orders"]))}, note),
    ]


def _delay_h(o):
    return _hours(o.get("planned_finish"), o.get("actual_finish"))


def _schedule(by):
    rows = [{"level": level, "orders": s["orders"], "on_time": s["on_time"], "late": s["late"],
             "on_time_pct": _pct(s["on_time"], s["orders"]),
             "avg_delay_hours_of_late": _r(s["late_sum"] / s["late"], 1) if s["late"] else None,
             "max_delay_hours": _r(s["late_max"], 1) if s["late"] else None}
            for level, s in sorted(by.items(), key=lambda kv: LEVEL_ORDER.index(kv[0])
                                   if kv[0] in LEVEL_ORDER else 9)]
    count = sum(s["orders"] for s in by.values())
    on_time = sum(s["on_time"] for s in by.values())
    return _metric("schedule_adherence", _pct(on_time, count), rows,
                   {"orders": count, "on_time": on_time, "late": count - on_time})


def _delivery(by):
    breakdown = [{"month": k, "shipments": int(v["shipments"]), "delivered": int(v["delivered"]),
                  "on_time": int(v["on_time"]), "on_time_pct": _pct(v["on_time"], v["delivered"])}
                 for k, v in sorted(by.items(), reverse=True)]
    shipments = int(sum(v["shipments"] for v in by.values()))
    delivered = int(sum(v["delivered"] for v in by.values()))
    on_time = int(sum(v["on_time"] for v in by.values()))
    late = sum(v["late"] for v in by.values())
    return _metric("delivery_adherence", _pct(on_time, delivered), breakdown,
                   {"shipments": shipments, "delivered": delivered, "on_time": on_time,
                    "in_transit": shipments - delivered,
                    "avg_days_late_of_late": _r(sum(v["late_days"] for v in by.values()) / late, 1) if late else None},
                   note="Newest months first. Delivery dates are simulated; the promised dates are real.")


def _cost_variance(planned, actual, units, tops):
    rows = [{k: r[k] for k in ("key", "label", "planned_inr", "actual_inr", "variance_inr", "variance_pct")}
            for r in _elements(planned, actual, units) if r["key"] != "freight"]
    t = _totals(planned, actual, units)
    return _metric("cost_variance", t["variance_inr"], rows,
                   {"planned_inr": t["planned_inr"], "actual_inr": t["actual_inr"], "variance_pct": t["variance_pct"],
                    "units": int(units), "orders": tops})


def _ranked(rows, key):
    rows = sorted(rows, key=lambda r: (-(r[key] or 0), str(r.get("product_code") or r.get("operation"))))
    return [{"rank": n, **r} for n, r in enumerate(rows[:TOP_N], 1)]


def _delays(descriptions, delays, ops, tops):
    products = [{"product_code": code, "description": descriptions.get(code, code), "orders": d["orders"],
                 "late_orders": d["late"], "late_pct": _pct(d["late"], d["orders"]),
                 "total_delay_hours": _r(d["late_sum"], 1), "avg_delay_hours": _r(d["late_sum"] / d["late"], 1),
                 "max_delay_hours": _r(d["late_max"], 1)}
                for code, d in delays.items()]
    operations = [{"operation": _op_label(k), "level": k[0], "op_no": k[1], "description": k[2],
                   "logs": int(s["logs"]), "late_logs": int(s["late_logs"]), "planned_min": _r(s["planned"], 1),
                   "actual_min": _r(s["actual"], 1), "excess_min": _r(s["excess"], 1),
                   "downtime_min": _r(s["downtime"], 1), "time_efficiency_pct": _pct(s["planned"], s["actual"])}
                  for k, s in ops.items()]
    return [_metric("top_delays_product", _r(sum(r["total_delay_hours"] for r in products), 1),
                    _ranked(products, "total_delay_hours"),
                    {"late_orders": sum(r["late_orders"] for r in products), "finished_orders": tops}),
            _metric("top_delays_operation", _r(sum(r["excess_min"] for r in operations), 1),
                    _ranked(operations, "excess_min"),
                    {"late_logs": sum(r["late_logs"] for r in operations)})]


def _overruns(descriptions, by_product, ops):
    products = []
    for code, x in by_product.items():
        p, a, u = x["planned"], x["actual"], x["units"]
        pt, at = sum(p.get(k, 0.0) for k in PRODUCTION_ELEMENTS), sum(a.get(k, 0.0) for k in PRODUCTION_ELEMENTS)
        worst = max(PRODUCTION_ELEMENTS, key=lambda k: a.get(k, 0.0) - p.get(k, 0.0))
        products.append({"product_code": code, "description": descriptions.get(code, code), "orders": x["orders"],
                         "units": int(u), "planned_inr": _r(pt), "actual_inr": _r(at), "overrun_inr": _r(at - pt),
                         "overrun_pct": _pct(at - pt, pt), "overrun_per_unit_inr": _r((at - pt) / u) if u else None,
                         "largest_element": worst,
                         "largest_element_overrun_inr": _r(a.get(worst, 0) - p.get(worst, 0))})
    operations = [{"operation": _op_label(k), "level": k[0], "op_no": k[1], "description": k[2],
                   "logs": int(s["logs"]), "planned_inr": _r(s["planned_cost"]), "actual_inr": _r(s["actual_cost"]),
                   "overrun_inr": _r(s["actual_cost"] - s["planned_cost"]),
                   "overrun_pct": _pct(s["actual_cost"] - s["planned_cost"], s["planned_cost"])}
                  for k, s in ops.items()]
    positive = [r for r in products if (r["overrun_inr"] or 0) > 0]
    return [_metric("top_overruns_product", _r(sum(r["overrun_inr"] for r in positive)),
                    _ranked(products, "overrun_inr"), {"products_over_plan": len(positive), "products": len(products)}),
            _metric("top_overruns_operation", _r(sum(r["overrun_inr"] for r in operations if r["overrun_inr"] > 0)),
                    _ranked(operations, "overrun_inr"),
                    {"operations_over_plan": sum(1 for r in operations if r["overrun_inr"] > 0)})]
