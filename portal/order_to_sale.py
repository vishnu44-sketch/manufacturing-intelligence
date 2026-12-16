"""Customer order to sale (16-Dec): read-only replies on the order-to-sale chain of the in-scope trochoid pumps of
SS Manufacturing (a generic pump maker - the sim_ rows are generated, none is real data of any company).

ml/order_to_sale_demo.py writes 11 sim_* tables into ss_gold (docs_design/order_to_sale_model.md): roles, process
handoffs, order configurations, capacity plan, serial allocations, shipments, returns / warranty, field feedback,
maintenance work orders, cost calibration and order margins. They only REFERENCE real rows by key: the sales order
lines (fact_sales_order_lines), the invoice and credit note lines (fact_invoice_lines) and the customers
(dim_customers). Revenue is REAL; the cost is SIMULATED, then CALIBRATED to 70 % of the pump's average real price (a
project assumption, OTS-13), so the calibrated margin is about 30 % by construction and never a business number.

This module only READS, with fixed SQL and driver parameters through warehouse.run_select_params as the read-only
user - no AI call, nothing written. The order-to-sale tables and the real lines they point at (about 6,500 each) are
read whole and kept CACHE_SECONDS (clear_cache() forgets them); filters are applied in Python, so no typed value
reaches the SQL text. One order reads its allocations, serials and production / supply records by key (indexed
columns; the key list goes to MySQL only as driver parameters). The production records (ml/production_demo.py) and
the supply records (ml/supply_demo.py) are optional: without them the links are left out with a note.

Errors: a value that cannot be one raises BadRequest (400); an unknown order NotFound (404); MySQL down Unavailable
(503, MYSQL_DOWN). Without the 11 tables every reply is 200 with ready false and not_ready - never a 500. Every reply
says "synthetic": true.

Reply shapes (every key is always there; lists may be empty; dates 'YYYY-MM-DD', times 'YYYY-MM-DDTHH:MM:SS'; money
in INR before GST and freight):

Common: {"ready": bool, "synthetic": true, "error": str|null,
         "not_ready": null | {"text", "command", "missing_tables": [str]},
         "simulated_note": str, "real_note": str, "calibration_note": str, "stock_date": date|null}

GET /api/order-to-sale  ->  common + {
  "roles": [{"role_code", "role_name", "owns", "owned_tables": [str], "maps_from_role_texts": [str],
             "hands_over_at": [step_no], "takes_over_at": [step_no]}],
  "chain": [{"step_no", "step_name", "from_role", "from_role_code", "to_role", "to_role_code", "next_role",
             "next_role_code", "trigger_event", "input_records": [table], "output_records": [table], "gate",
             "gate_check", "data_basis" ('Real' | 'Simulated' | 'Real + simulated'), "real_data_gap",
             "live": {"label": str, "counts": {name: number|null}, "ok": bool|null (null = not checkable here),
                      "detail": str}}],          (steps 1 - 13 along the chain; 14 = the maintenance support loop)
  "kpis": {
    "orders": {"so_lines", "sales_orders", "by_status": {status: n}, "pumps", "customers", "first_order_date",
               "last_order_date", "gate_passed", "gate_blocked"},
    "invoicing": {"invoice_lines", "invoices", "units", "serial_units", "no_serial_units", "serial_share_pct",
                  "lines_with_no_serial_units"},
    "delivery": {"shipments", "delivered", "in_transit", "on_time", "late", "on_time_pct",
                 "invoiced_by_promised_pct" (REAL fact), "avg_days_late"},
    "money": {"revenue_inr" (REAL), "covered_revenue_inr", "simulated_cost_inr", "calibrated_cost_inr",
              "margin_inr", "margin_pct", "simulated_margin_inr", "simulated_margin_pct", "cost_coverage_pct",
              "credit_notes_inr" (REAL)},
    "returns": {"credit_note_lines", "units", "linked_to_serial", "by_kind": {kind: units}, "quality_claims",
                "field_feedback"},
    "maintenance": {"work_orders", "on_production_machines", "downtime_min", "spare_parts_cost_inr",
                    "affected_operations"},
    "capacity": {"work_centre_months", "over_capacity", "highest": {"work_centre_code", "month",
                 "utilisation_pct", "actual_utilisation_pct"}|null}},
  "calibration": {"target_share", "pumps", "with_factor", "min": {"product_code", "factor"}|null, "median",
                  "max": {...}|null, "below_one", "above_one", "flag_limits": [low, high],
                  "low_flag": [{"product_code", "factor"}], "high_flag": [...], "note",
                  "by_pump": [{"product_code", "invoiced_units", "avg_real_price_inr", "costed_units",
                               "costed_avg_price_inr", "simulated_cost_per_unit_inr", "calibration_factor",
                               "calibrated_cost_per_unit_inr", "note"}]},
  "real_data": {"real": true, "sale_lines", "linked_to_so_line", "so_lines_over_invoiced", "credit_note_lines",
                "credit_notes_with_original", "invoiced_by_promised_pct"},
  "real_data_gaps": [{"step_no", "step_name", "data_basis", "real_data_gap"}],
  "notes": [{"kind": 'real' | 'simulated' | 'calibrated' | 'gap' | 'delivery', "text"}],
  "assumptions": [{"id", "area", "statement"}],
  "definitions": {name: text}}

GET /api/order-to-sale/orders?product=&customer=&from=&to=&status=&q=  ->  common + {
  "filters": {"product", "customer", "from", "to", "status", "q"},
  "choices": {"products": [{"product_code", "description", "lines"}],
              "statuses": [{"key", "label"}]},
  "definition": str,
  "rows": [ORDER ROW], "total", "shown", "truncated", "limit",
  "totals": {"lines", "ordered_qty", "invoiced_qty", "serial_units", "no_serial_units", "revenue_inr",
             "covered_revenue_inr", "calibrated_cost_inr", "margin_inr", "margin_pct", "delivered_lines",
             "on_time_lines", "late_lines", "on_time_pct"}}
  product = a pump code (FG00849); customer = a customer id (14) or code (C0014); from / to = the order date;
  status = open | closed | canceled (real SO line status) | not_invoiced | in_transit | delivered | on_time | late |
  blocked (configuration gate); q = a part of the SO number, invoice number, pump, customer code / name,
  configuration or shipment. Newest order first, at most LIST_LIMIT rows (totals cover every match).
  ORDER ROW = {"sales_order_line_id", "so_number", "so_financial_year", "order_date", "promised_date",
               "customer_id", "customer_code", "customer_name", "product_code", "description", "so_line_status",
               "ordered_qty", "unit_price_inr", "configuration", "bom_revision", "gate_status", "invoice_lines",
               "invoice_numbers": [str], "invoiced_qty", "first_invoice_date", "shipments": [shipment_no],
               "shipped_at", "delivered_at", "delivery_status" ('Not invoiced' | 'In transit' | 'Delivered'),
               "on_time": bool|null (delivered by THIS line's real promised date), "days_late", "serial_units",
               "no_serial_units", "revenue_inr" (REAL), "covered_revenue_inr", "simulated_cost_inr",
               "calibrated_cost_inr", "margin_inr", "margin_pct", "credit_notes_inr" (REAL), "returned_units"}

GET /api/order-to-sale/order?line=<sales_order_line_id> [&so=<so_number>] | ?so=<so_number>[&fy=2425] |
    ?invoice=<invoice_line_id or invoice number>  ->  common + ORDER VIEW
  ORDER VIEW = {
  "request": {"so", "line", "invoice", "fy"},
  "candidates": [ORDER ROW] (when the request names several pump lines: pick one with line=; order is then null),
  "definitions": {name: text},
  "order": ORDER ROW | null,
  "so_line": {"real": true, "sales_order_line_id", "so_number", "so_financial_year", "order_date",
              "promised_date", "customer_ref_no", "product_code", "description", "quantity", "unit_price_inr",
              "discount_pct", "total_amount_inr", "status"} | null,
  "customer": {"customer_id", "customer_code", "customer_name"} | null,
  "configuration": {"sales_order_line_id", "series", "frame_no", "suffix", "power_kw", "voltage", "frequency",
                    "size_class", "configuration", "ebom_revision", "bom_revision", "bom_approved_by",
                    "bom_approved_at", "gate_status", "gate_note", "gate_ok": bool} | null,
  "bom": {"available": bool, "mbom": REVISION|null, "ebom": REVISION|null, "other_revisions": [REVISION],
          "production_boms": [REVISION] (the revisions the production orders of the serials used)},
          REVISION = {"bom_id", "bom_type", "revision", "effective_from", "effective_to", "status",
                      "approval_status", "approved_by", "approved_at", "used": bool, "relation"
                      ('used' | 'proposed' | 'later' | 'earlier' | 'other' | 'production'), "note"},
  "invoice_lines": [{"real": true, "invoice_line_id", "invoice_number", "invoice_date", "so_number", "so_date",
                     "qty", "revenue_inr", "sale_type", "shipment_no", "margin": MARGIN LINE|null}],
  "allocations": [{"allocation_id", "invoice_line_id", "invoice_number", "invoice_date", "allocation_kind",
                   "serial_no", "qty", "serial_released_at", "allocated_at", "shipment_no"}],
  "serials": [{"serial_no", "order_no", "finished_lot_no", "item_code", "status", "assembled_at", "released_at",
               "location_code", "release_note", "checks_passed": bool, "allocation_id", "invoice_line_id",
               "invoice_number", "shipment_no", "allocated_at", "pump_head_lot_no", "motor_lot_no", "motor_serial",
               "as_built": [{"line", "role", "component_item_code", "description", "lot_no", "qty", "uom",
                             "component_serial", "deviation_no", "deviation_status"}],
               "links": {"serial", "order", "finished_lot"} (API addresses of the Production views)}],
  "serials_total", "serials_truncated", "no_serial_units", "no_serial_note",
  "release": {"serials", "released", "held", "scrapped", "all_released": bool|null},
  "production": {"available": bool, "note": str|null,
                 "orders": [{"order_no", "item_code", "status", "order_date", "released_at", "actual_start",
                             "actual_finish", "planned_qty", "good_qty", "scrap_qty", "bom_id", "routing_id",
                             "source_document_no" (the REAL SI receipt it is anchored on), "source_doc_row",
                             "serials": [serial_no], "tree": [{"order_no", "level", "item_code", "description",
                             "parent_order_no", "status", "good_qty", "scrap_qty", "bom_id", "lot_no",
                             "actual_start", "actual_finish", "open_ncs"}], "ncs", "open_ncs": [nc_no],
                             "work_centres": [str], "links": {"order"}}]},
  "made_parts": [{"order_no", "item_code", "description", "level", "lot_no", "top_order_no", "featured": bool,
                  "raw_lots": [{"lot_no", "item_code", "description", "supplier_id", "supplier_name",
                                "po_nos": [str], "grn_nos": [str], "osp_nos": [str]}],
                  "operations": [{"log_id", "op_no", "work_centre_code", "machine_id", "setup_start", "run_end",
                                  "input_qty", "good_qty", "scrap_qty", "downtime_min"}],
                  "links": {"order", "trace"}}],
  "featured_part": order_no|null (the in-house fabricated casing order when there is one),
  "bought_parts": [{"role", "item_code", "description", "lot_no", "supplier_id", "supplier_name", "supplier_batch",
                    "received_at", "certificate_doc", "serials": n, "component_serials": [str],
                    "supply": {"purchase_order_lines": [row], "goods_receipts": [row], "incoming_inspections": [row],
                               "invoices": [row]} | null (no supply records), "links": {"supply"}}],
  "outside_processing": [{...sim_outside_process_orders row, "vendor_name", "used_in_lots": [lot_no],
                          "used_in_orders": [order_no], "links": {"supply"}}],
  "capacity": [{"work_centre_code", "month", "available_hours", "planned_load_hours", "actual_load_hours",
                "utilisation_pct", "actual_utilisation_pct", "over_capacity": bool, "operations",
                "this_order_operations"}],
  "shipments": [{"shipment_no", "invoice_number", "invoice_date", "sale_type", "invoice_lines", "serial_units",
                 "no_serial_units", "total_units", "packed_at", "shipped_at", "carrier", "transport_mode",
                 "packing_list_doc", "delivery_proof_doc", "delivered_at", "promised_date" (earliest of the
                 invoice), "invoiced_by_promised", "on_time", "days_late", "status", "line_promised_date",
                 "on_time_for_this_line": bool|null}],
  "credit_notes": [{"real": true, "invoice_line_id", "note_number", "note_date", "original_invoice_number", "qty",
                    "value_inr", "reason"}],
  "returns": [{"return_id", "credit_note_line_id", "note_number", "note_date", "original_invoice_number",
               "original_invoice_line_id", "serial_no", "qty", "shipment_no", "reason", "credit_share_of_price_pct",
               "kind", "kind_rule", "link_basis"}],
  "field_feedback": [sim_field_feedback row],
  "margin": {"lines", "qty", "serial_units", "no_serial_units", "revenue_inr" (REAL), "covered_revenue_inr",
             "simulated_cost_inr" (SIMULATED), "calibration_factor", "calibrated_cost_inr" (CALIBRATED),
             "margin_inr", "margin_pct", "simulated_margin_inr", "simulated_margin_pct", "cost_coverage_pct",
             "credit_notes_inr" (REAL), "math_ok": bool|null, "problems": [str], "math": str,
             "calibration": {"product_code", "invoiced_units", "avg_real_price_inr", "costed_units",
                             "costed_avg_price_inr", "simulated_cost_per_unit_inr", "target_share",
                             "calibration_factor", "calibrated_cost_per_unit_inr", "note"}|null} | null,
         MARGIN LINE = {"qty", "serial_units", "no_serial_units", "revenue_inr", "covered_revenue_inr",
                        "simulated_cost_inr", "calibration_factor", "calibrated_cost_inr", "margin_inr",
                        "margin_pct", "simulated_margin_inr", "simulated_margin_pct", "cost_coverage_pct",
                        "credit_notes_inr", "math_ok": bool, "problems": [str]},
  "maintenance": [{"wo_no", "machine_id", "machine_name", "work_centre_code", "fault", "action", "started_at",
                   "finished_at", "downtime_min", "spare_parts_cost_inr", "this_order_operations"}],
  "chain": [{"step_no", "step_name", "from_role", "to_role", "role" (the role that works the step = to_role),
             "role_code", "record_ids": [str], "at": date/time|null, "at_end": date/time|null, "gate",
             "gate_ok": bool|null (null = not reached or nothing to check), "check": str (what was checked for
             this order), "data_basis", "real": bool (the step stands on real rows)}]}

GET /api/order-to-sale/example  ->  common + ORDER VIEW + {
  "example": {"found": bool, "product_code", "invoice_line_id", "sales_order_line_id", "has_motor_supply": bool,
              "has_outside_processing": bool, "rule": str}}
  ONE delivered FG00849 order whose units all have serials, whose pump's tree has a bought motor lot with supply
  records and a raw lot with an outside-processing order (the first such invoice line; else the first complete one).

GET /api/order-to-sale/maintenance?machine=MC01  ->  common + {
  "filters": {"machine"}, "definition", "machines": [{"machine_id", "machine_name"}],
  "work_orders": [{"wo_no", "machine_id", "machine_name", "work_centre_code", "run_id", "run_product_code",
                   "fault_event_id", "fault", "action_event_id", "action", "action_outcome", "started_at",
                   "finished_at", "downtime_min", "spare_parts": [str], "spare_parts_cost_inr",
                   "affected_window_end", "affected_operations", "affected_orders", "affected_good_qty",
                   "affected_scrap_qty", "affected_downtime_min", "affected_log_ids": [str], "production_note",
                   "in_production_routes": bool}],
  "totals": {"work_orders", "machines", "on_production_machines", "downtime_min", "spare_parts_cost_inr",
             "affected_operations", "affected_orders"},
  "by_machine": [{"machine_id", "machine_name", "work_centre_code", "in_production_routes", "work_orders",
                  "downtime_min", "spare_parts_cost_inr", "affected_operations"}]}

GET /api/order-to-sale/capacity?month=2026-09&work_centre=ASSY-FIN  ->  common + {
  "filters": {"month", "work_centre"}, "definition", "months": [str], "work_centres": [{"work_centre_code",
  "hours_per_day"}],
  "rows": [{"work_centre_code", "month", "month_start", "month_end", "working_days", "hours_per_day",
            "available_hours", "operations", "planned_load_min", "planned_load_hours", "actual_load_hours",
            "utilisation_pct", "actual_utilisation_pct", "over_capacity": bool}],
  "by_month": [{"month", "operations", "planned_load_hours", "available_hours", "max_utilisation_pct",
                "max_work_centre", "over_capacity_centres"}],
  "totals": {"rows", "over_capacity", "highest": {...}|null}}
  (an unknown month or work centre is a 404)
"""
import datetime
import decimal
import logging
import re
import threading
import time
from collections import defaultdict
from urllib.parse import quote

from .rag import warehouse

log = logging.getLogger(__name__)

TABLES = ("sim_roles", "sim_process_handoffs", "sim_order_configurations", "sim_capacity_plan",
          "sim_serial_allocations", "sim_shipments", "sim_returns_warranty", "sim_field_feedback",
          "sim_maintenance_work_orders", "sim_cost_calibration", "sim_order_margins")
REAL_TABLES = ("fact_sales_order_lines", "fact_invoice_lines", "dim_products", "dim_customers")
# the production records the links of one order need (ml/production_demo.py); optional
PRODUCTION_LINK_TABLES = ("sim_serials", "sim_production_orders", "sim_as_built_lines", "sim_material_lots",
                          "sim_material_issues", "sim_operation_logs")
SUPPLY_TABLES = ("sim_purchase_order_lines", "sim_goods_receipts", "sim_incoming_inspections",
                 "sim_outside_process_orders", "sim_supplier_invoices")
GENERATE_COMMAND = "python ml/order_to_sale_demo.py"
EXAMPLE_PRODUCT = "FG00849"
EXAMPLE_TRIES = 12               # the example looks at most at this many candidate invoice lines
COST_SHARE = 0.70                # = ml/order_to_sale_demo.COST_SHARE_OF_PRICE (OTS-13)
FACTOR_FLAG = (0.2, 5.0)         # = ml/order_to_sale_demo.FACTOR_FLAG
RELEASED, HELD, SCRAPPED = "Released", "Held", "Scrapped"
DELIVERED, IN_TRANSIT, NOT_INVOICED = "Delivered", "In transit", "Not invoiced"
PASSED, BLOCKED = "Passed", "Blocked"
NOT_APPROVED = ("Proposed", "Draft", "Rejected", "Withdrawn")
CLOSED_ORDER = ("Closed", "Completed")
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 100_000
LIST_LIMIT = 500
SERIAL_LIMIT = 50                # serials shown in one order (a real SO line has at most 20 pumps)
IN_CHUNK = 400                   # keys per "IN (...)" read
CANDIDATE_LIMIT = 50
TOL = 0.011                      # money rounding tolerance, INR
EPS = 1e-6

MYSQL_DOWN = "The order-to-sale records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated order-to-sale records have not been generated yet, so there is nothing to show. An admin "
             "makes them with: python ml/order_to_sale_demo.py (it needs the BOM demo, the production demo and the "
             "Machine Health step first).")
SIMULATED_NOTE = ("Simulated order-to-sale records (demo): configurations, capacity plan, allocation of pumps "
                  "(serials) to invoices, packing, shipments and deliveries, returns handling, maintenance work orders "
                  "and costs were generated for the trochoid pumps that have simulated serials. They are not real "
                  "records of any company; every sim_ row has synthetic = 'Y'.")
REAL_NOTE = ("Real data (read, never changed): the sales order lines (order date, PROMISED date, quantity, price, "
             "customer), the invoice lines and credit notes (date, quantity, value before GST and freight) and the "
             "customers. The simulated rows only point at them by key.")
CALIBRATION_NOTE = ("Cost is SIMULATED, then CALIBRATED: per pump the simulated cost is scaled so that it is 70 % of "
                    "the pump's average real selling price (a project assumption, OTS-13). The calibrated margin is "
                    "therefore about 30 % on every pump by construction - it is not a business number. The "
                    "uncalibrated simulated cost and margin are shown beside it.")
NO_SERIAL_NOTE = ("Units without a serial were sold from stock made before the simulated production records start "
                  "(mostly Apr - Jul 2024); they have no simulated cost and are left out of the margin.")
NO_PRODUCTION = ("The production records (ml/production_demo.py) are not there, so the serials' production orders, "
                 "lots and suppliers cannot be shown.")

BAD_PRODUCT = "Choose a pump code, e.g. FG00849."
BAD_CUSTOMER = "Choose a customer id (e.g. 14) or a customer code (e.g. C0014)."
BAD_DATE = "Give dates as YYYY-MM-DD, e.g. 2026-04-01."
BAD_RANGE = "The 'from' date must be on or before the 'to' date."
BAD_QUERY = "Type up to 60 letters, digits, spaces or . - / & ( ) to search."
BAD_ORDER = ("Choose an order: line=<sales order line id> (e.g. line=382), so=<sales order number> (e.g. so=125, "
             "with fy=2425 for the financial year) or invoice=<invoice line id or invoice number>.")
BAD_FY = "Give the financial year as four digits, e.g. 2425 for Apr 2024 - Mar 2025."
BAD_MONTH = "Give the month as YYYY-MM, e.g. 2026-09."
BAD_WORK_CENTRE = "Choose a work centre code, e.g. ASSY-FIN."
BAD_MACHINE = "Choose a machine id, e.g. MC01."
NO_LINE = "There is no pump order line {key} in the order-to-sale records."
NO_MONTH = "The capacity plan has no month {month}."
NO_WORK_CENTRE = "The capacity plan has no work centre {code}."
NO_MACHINE = "There is no maintenance work order for machine {machine}."

ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
CUSTOMER = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,29}")
QUERY = re.compile(r"[\w .&/()-]{0,60}")
INVOICE_NO = re.compile(r"[A-Z0-9][A-Z0-9./_-]{0,39}")
WORK_CENTRE = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,19}")
MACHINE = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,11}")
NUMBER = re.compile(r"\d{1,10}")
FY = re.compile(r"\d{4}")
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")

ORDER_STATUSES = {
    "open": "Real SO line status Open", "closed": "Real SO line status Closed",
    "canceled": "Real SO line status Canceled", "not_invoiced": "Not invoiced yet", "in_transit": "In transit",
    "delivered": "Delivered", "on_time": "Delivered on time", "late": "Delivered late",
    "blocked": "Configuration gate blocked",
}

DEFINITIONS = {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); "
            "every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts "
               "shipments (one per invoice, against the earliest promised date of its order lines); an order row "
               "compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a "
              "serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each "
              "serial's production order (material + the operations of its order tree / good units). Calibrated cost "
              "= simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / "
              "their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_"
            "handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = "
                "planned setup + run minutes of the operations whose setup starts in the month. Over capacity = "
                "planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the "
                   "corrective action; spare parts and prices are fictional. Affected operations = production "
                   "operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product "
                  "that were released on or before the invoice date and never allocated before. Held and scrapped "
                  "pumps are never allocated.",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such order / month / machine."""


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND (LEFT(table_name, 4) = 'sim_' OR table_name IN ('fact_sales_order_lines', 'fact_invoice_lines', "
              "'dim_products', 'dim_customers'))")
READS = {
    "roles": "SELECT role_code, role_name, owns, owned_tables, maps_from_role_texts FROM sim_roles ORDER BY role_code",
    "handoffs": ("SELECT step_no, step_name, from_role, to_role, trigger_event, input_records, output_records, gate, "
                 "gate_check, next_role, data_basis, real_data_gap FROM sim_process_handoffs ORDER BY step_no"),
    "configs": ("SELECT sales_order_line_id, so_number, so_financial_year, order_date, promised_date, customer_id, "
                "product_code, so_line_status, ordered_qty, series, frame_no, suffix, power_kw, voltage, frequency, "
                "size_class, configuration, ebom_revision, bom_revision, bom_approved_by, bom_approved_at, "
                "gate_status, gate_note FROM sim_order_configurations ORDER BY sales_order_line_id"),
    "capacity": ("SELECT work_centre_code, month, month_start, month_end, working_days, hours_per_day, available_hours, "
                 "operations, planned_load_min, planned_load_hours, actual_load_hours, utilisation_pct, "
                 "actual_utilisation_pct, over_capacity FROM sim_capacity_plan ORDER BY month, work_centre_code"),
    "shipments": ("SELECT shipment_no, invoice_number, invoice_date, customer_id, sale_type, invoice_lines, "
                  "serial_units, no_serial_units, total_units, packed_at, shipped_at, carrier, transport_mode, "
                  "packing_list_doc, delivery_proof_doc, delivered_at, promised_date, invoiced_by_promised, on_time, "
                  "days_late, status FROM sim_shipments ORDER BY shipment_no"),
    "returns": ("SELECT return_id, credit_note_line_id, note_number, note_date, original_invoice_number, "
                "original_invoice_line_id, customer_id, product_code, serial_no, qty, shipment_no, reason, "
                "credit_share_of_price_pct, kind, kind_rule, link_basis FROM sim_returns_warranty ORDER BY return_id"),
    "feedback": ("SELECT feedback_no, return_id, serial_no, product_code, order_no, as_built_lots, suspected_role, "
                 "suspected_item_code, suspected_lot_no, suspected_component_serial, suspicion_rule, action, ecr_no, "
                 "raised_at FROM sim_field_feedback ORDER BY feedback_no"),
    "mwos": ("SELECT wo_no, machine_id, machine_name, work_centre_code, run_id, run_product_code, fault_event_id, "
             "fault, action_event_id, action, action_outcome, started_at, finished_at, downtime_min, spare_parts_used, "
             "spare_parts_cost_inr, affected_window_end, affected_operations, affected_orders, affected_good_qty, "
             "affected_scrap_qty, affected_downtime_min, affected_log_ids, production_note "
             "FROM sim_maintenance_work_orders ORDER BY wo_no"),
    "calibration": ("SELECT product_code, invoiced_units, avg_real_price_inr, costed_units, costed_avg_price_inr, "
                    "simulated_cost_per_unit_inr, target_share, calibration_factor, calibrated_cost_per_unit_inr, "
                    "note, calibrated_on FROM sim_cost_calibration ORDER BY product_code"),
    "margins": ("SELECT invoice_line_id, invoice_number, invoice_date, shipment_no, so_number, customer_id, "
                "product_code, qty, serial_units, no_serial_units, revenue_inr, covered_revenue_inr, "
                "simulated_cost_inr, calibration_factor, calibrated_cost_inr, margin_inr, margin_pct, "
                "simulated_margin_inr, simulated_margin_pct, cost_coverage_pct, credit_notes_inr "
                "FROM sim_order_margins ORDER BY invoice_line_id"),
    # REAL rows, reached through the sim_ keys (primary-key joins)
    "so_lines": ("SELECT s.sales_order_line_id AS sales_order_line_id, s.so_number AS so_number, "
                 "s.order_date AS order_date, s.delivery_date AS delivery_date, s.customer_id AS customer_id, "
                 "p.product_code AS product_code, p.product_description AS product_description, "
                 "s.quantity AS quantity, s.unit_price AS unit_price, s.discount_pct AS discount_pct, "
                 "s.total_amount AS total_amount, s.status AS status, s.item_description AS item_description, "
                 "s.customer_ref_no AS customer_ref_no "
                 "FROM sim_order_configurations c "
                 "JOIN fact_sales_order_lines s ON s.sales_order_line_id = c.sales_order_line_id "
                 "JOIN dim_products p ON p.product_id = s.product_id ORDER BY s.sales_order_line_id"),
    "sales": ("SELECT f.invoice_line_id AS invoice_line_id, f.document_type AS document_type, "
              "f.invoice_number AS invoice_number, f.invoice_date AS invoice_date, f.so_number AS so_number, "
              "f.so_date AS so_date, f.customer_id AS customer_id, p.product_code AS product_code, "
              "f.net_quantity AS net_quantity, f.net_taxable_value AS net_taxable_value, f.sale_type AS sale_type "
              "FROM sim_order_margins m JOIN fact_invoice_lines f ON f.invoice_line_id = m.invoice_line_id "
              "JOIN dim_products p ON p.product_id = f.product_id ORDER BY f.invoice_line_id"),
    "notes": ("SELECT f.invoice_line_id AS invoice_line_id, f.document_type AS document_type, "
              "f.invoice_number AS invoice_number, f.note_number AS note_number, f.note_date AS note_date, "
              "f.invoice_date AS invoice_date, f.original_invoice_number AS original_invoice_number, "
              "f.customer_id AS customer_id, p.product_code AS product_code, f.net_quantity AS net_quantity, "
              "f.net_taxable_value AS net_taxable_value, f.issue_reason AS issue_reason "
              "FROM fact_invoice_lines f JOIN dim_products p ON p.product_id = f.product_id "
              "WHERE f.invoice_line_id IN (SELECT credit_note_line_id FROM sim_returns_warranty) "
              "ORDER BY f.invoice_line_id"),
    "customers": ("SELECT customer_id, customer_code, customer_name FROM dim_customers "
                  "WHERE customer_id IN (SELECT customer_id FROM sim_order_configurations) "
                  "OR customer_id IN (SELECT customer_id FROM sim_order_margins) ORDER BY customer_id"),
}

# the overview's gate checks on the other generators' tables: (key, tables needed, SQL, params)
SQL_CHECKS = (
    ("serial_status", ("sim_serials",), "SELECT status, COUNT(*) AS n FROM sim_serials GROUP BY status", ()),
    ("released_failed", ("sim_serials",),
     "SELECT COUNT(*) AS n FROM sim_serials WHERE status = %s AND (COALESCE(run_test_result, '') <> 'Pass' "
     "OR COALESCE(insulation_result, '') <> 'Pass' OR COALESCE(final_inspection_result, '') NOT IN "
     "('Pass', 'Pass by concession') OR COALESCE(leak_test_result, '') <> 'Pass')", (RELEASED,)),
    ("alloc_kind", (), "SELECT allocation_kind, COUNT(*) AS n, SUM(qty) AS qty FROM sim_serial_allocations "
                       "GROUP BY allocation_kind", ()),
    ("alloc_gate", ("sim_serials",),
     "SELECT COUNT(*) AS n, SUM(CASE WHEN s.serial_no IS NULL OR s.status <> %s THEN 1 ELSE 0 END) AS not_released, "
     "SUM(CASE WHEN s.serial_no IS NOT NULL AND (DATE(s.released_at) > a.invoice_date "
     "OR s.released_at > a.allocated_at) THEN 1 ELSE 0 END) AS released_late "
     "FROM sim_serial_allocations a LEFT JOIN sim_serials s ON s.serial_no = a.serial_no "
     "WHERE a.serial_no IS NOT NULL", (RELEASED,)),
    ("alloc_twice", (), "SELECT COUNT(*) AS n FROM (SELECT serial_no FROM sim_serial_allocations "
                        "WHERE serial_no IS NOT NULL GROUP BY serial_no HAVING COUNT(*) > 1) d", ()),
    ("order_status", ("sim_production_orders",),
     "SELECT status, COUNT(*) AS n FROM sim_production_orders GROUP BY status", ()),
    ("nc_status", ("sim_nonconformances",), "SELECT status, COUNT(*) AS n FROM sim_nonconformances GROUP BY status", ()),
    ("issues_unknown_lot", ("sim_material_issues", "sim_material_lots"),
     "SELECT COUNT(*) AS n FROM sim_material_issues i LEFT JOIN sim_material_lots l ON l.lot_no = i.lot_no "
     "WHERE l.lot_no IS NULL", ()),
    ("as_built", ("sim_as_built_lines",),
     "SELECT COUNT(DISTINCT serial_no) AS serials, COUNT(*) AS n FROM sim_as_built_lines", ()),
    ("deviation_status", ("sim_deviations",), "SELECT status, COUNT(*) AS n FROM sim_deviations GROUP BY status", ()),
    ("pending_on_released", ("sim_as_built_lines", "sim_deviations", "sim_serials"),
     "SELECT COUNT(*) AS n FROM sim_as_built_lines a JOIN sim_deviations d ON d.deviation_no = a.deviation_no "
     "JOIN sim_serials s ON s.serial_no = a.serial_no WHERE d.status <> 'Approved' AND s.status = %s", (RELEASED,)),
    ("bom_status", ("sim_bom_headers",),
     "SELECT bom_type, approval_status, COUNT(*) AS n FROM sim_bom_headers "
     "WHERE parent_item_code IN (SELECT product_code FROM sim_cost_calibration) GROUP BY bom_type, approval_status", ()),
    ("configs_unapproved", ("sim_bom_headers",),
     "SELECT COUNT(*) AS n FROM sim_order_configurations c LEFT JOIN sim_bom_headers b ON b.bom_id = c.bom_revision "
     "WHERE c.gate_status = %s AND (b.bom_id IS NULL OR COALESCE(b.approval_status, '') <> 'Approved')", (PASSED,)),
    ("orders_unapproved", ("sim_bom_headers", "sim_production_orders"),
     "SELECT COUNT(*) AS n FROM sim_production_orders o JOIN sim_bom_headers b ON b.bom_id = o.bom_id "
     "WHERE b.approval_status IN ('Proposed', 'Draft', 'Rejected', 'Withdrawn') "
     "OR b.status IN ('Proposed', 'Draft', 'Rejected', 'Withdrawn')", ()),
    ("po_kind", ("sim_purchase_order_lines",),
     "SELECT po_kind, COUNT(*) AS n FROM sim_purchase_order_lines GROUP BY po_kind", ()),
    ("osp_status", ("sim_outside_process_orders",),
     "SELECT status, COUNT(*) AS n FROM sim_outside_process_orders GROUP BY status", ()),
    ("iqc_result", ("sim_incoming_inspections",),
     "SELECT result, COUNT(*) AS n, SUM(rejected_qty) AS rejected FROM sim_incoming_inspections GROUP BY result", ()),
    ("grn_lot", ("sim_goods_receipts", "sim_material_lots"),
     "SELECT COUNT(*) AS n, SUM(CASE WHEN l.lot_no IS NULL OR ABS(g.accepted_qty - l.received_qty) > 0.001 "
     "THEN 1 ELSE 0 END) AS off FROM sim_goods_receipts g LEFT JOIN sim_material_lots l ON l.lot_no = g.lot_no "
     "WHERE g.creates_lot = 'Y'", ()),
)

# one order: rows by key ({marks} becomes "%s, %s, ..." - placeholders only)
ALLOCS_SQL = ("SELECT allocation_id, invoice_line_id, invoice_number, invoice_date, so_number, so_date, customer_id, "
              "product_code, allocation_kind, serial_no, qty, serial_released_at, allocated_at, shipment_no "
              "FROM sim_serial_allocations WHERE invoice_line_id IN ({marks}) ORDER BY allocation_id")
SERIALS_SQL = ("SELECT serial_no, order_no, finished_lot_no, item_code, unit_no, status, assembled_at, released_at, "
               "nc_no, run_test_result, insulation_result, final_inspection_result, leak_test_result, release_note, "
               "location_code FROM sim_serials WHERE serial_no IN ({marks})")
AS_BUILT_SQL = ("SELECT serial_no, line, bom_line_no, role, component_item_code, lot_no, qty, uom, component_serial, "
                "deviation_no, consumed_at FROM sim_as_built_lines WHERE serial_no IN ({marks}) ORDER BY serial_no, line")
TREE_SQL = ("SELECT order_no, order_level, item_code, parent_order_no, top_order_no, bom_id, routing_id, planned_qty, "
            "good_qty, scrap_qty, order_date, released_at, actual_start, actual_finish, status, source_document_no, "
            "source_doc_row FROM sim_production_orders WHERE top_order_no IN ({marks}) ORDER BY order_no")
ISSUED_SQL = ("SELECT order_no, lot_no, item_code, SUM(qty) AS qty FROM sim_material_issues "
              "WHERE order_no IN ({marks}) GROUP BY order_no, lot_no, item_code ORDER BY order_no, lot_no")
MADE_LOTS_SQL = ("SELECT lot_no, item_code, lot_kind, supplier_id, source_order_no, received_at, received_qty, "
                 "supplier_batch, certificate_doc FROM sim_material_lots WHERE source_order_no IN ({marks})")
LOTS_SQL = ("SELECT lot_no, item_code, lot_kind, supplier_id, source_order_no, received_at, received_qty, "
            "supplier_batch, certificate_doc FROM sim_material_lots WHERE lot_no IN ({marks})")
LOGS_SQL = ("SELECT log_id, order_no, op_no, work_centre_code, machine_id, setup_start, run_end, input_qty, good_qty, "
            "scrap_qty, downtime_min FROM sim_operation_logs WHERE order_no IN ({marks}) ORDER BY order_no, op_no")
NCS_SQL = ("SELECT nc_no, order_no, op_no, lot_no, defect_code, disposition, status FROM sim_nonconformances "
           "WHERE order_no IN ({marks}) ORDER BY nc_no")
DEVIATIONS_SQL = "SELECT deviation_no, order_no, kind, status FROM sim_deviations WHERE deviation_no IN ({marks})"
ITEMS_SQL = "SELECT item_code, description FROM sim_items WHERE item_code IN ({marks})"
BOMS_OF_SQL = ("SELECT * FROM sim_bom_headers WHERE parent_item_code = %s ORDER BY bom_type, effective_from")
BOMS_IN_SQL = "SELECT * FROM sim_bom_headers WHERE bom_id IN ({marks}) ORDER BY bom_id"
SUPPLY_READS = {name: f"SELECT * FROM {name} ORDER BY 1" for name in SUPPLY_TABLES}
NAMES_READS = {"sim_suppliers": "SELECT supplier_id AS id, supplier_name AS name FROM sim_suppliers",
               "sim_subcontractors": "SELECT vendor_id AS id, vendor_name AS name FROM sim_subcontractors"}
SUPPLY_KEYS = (("purchase_order_lines", "sim_purchase_order_lines"), ("goods_receipts", "sim_goods_receipts"),
               ("incoming_inspections", "sim_incoming_inspections"), ("invoices", "sim_supplier_invoices"))

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept reads (tests; newly generated records show at once)."""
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


def _plain(value):
    """A MySQL value for the sums: Decimal -> float; date / time text (SQLite) -> date / datetime."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, str):
        if _DATE_TEXT.match(value):
            return datetime.date.fromisoformat(value)
        if _STAMP_TEXT.match(value):
            return datetime.datetime.fromisoformat(value.replace("T", " ")[:19])
    return value


def _rows(sql, params=(), optional=False):
    """[{column: value}] of one fixed SELECT, read-only. MySQL down -> Unavailable; a refused optional check -> None."""
    try:
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
    except warehouse.WarehouseUnavailable as exc:
        log.warning("Order to sale: MySQL could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    except warehouse.QueryError as exc:
        if optional:
            log.info("Order to sale: an optional check was not made: %s", exc)
            return None
        log.warning("Order to sale: a read was refused: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _rows_in(sql, values, params=()):
    """The rows of a "... IN ({marks})" read for these keys (in chunks), the keys as driver parameters."""
    keys = list(dict.fromkeys(v for v in values if v not in (None, "")))
    out = []
    for start in range(0, len(keys), IN_CHUNK):
        chunk = keys[start:start + IN_CHUNK]
        out += _rows(sql.format(marks=", ".join(["%s"] * len(chunk))), tuple(params) + tuple(chunk))
    return out


def tables():
    """The sim_ tables and the real tables this module reads that this user can see (read fresh)."""
    return {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}


# ---------- small helpers ----------

def _num(value):
    return float(value) if value not in (None, "") else 0.0


def _int(value):
    return int(value) if value not in (None, "") else None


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


def _json(row, drop=("source", "synthetic")):
    return {k: _iso(v) for k, v in row.items() if k not in drop and not k.startswith("_")}


def _yes(value):
    return None if value in (None, "") else value == "Y"


def _split(text, sep=","):
    return [t.strip() for t in str(text or "").split(sep) if t.strip()]


def _link(view, key, value):
    return f"/api/{view}?{key}={quote(str(value), safe='')}" if value else None


def _code(value, pattern, message):
    text = (value or "").strip().upper()
    if text and not pattern.fullmatch(text):
        raise BadRequest(message)
    return text


def _date(value):
    text = (value or "").strip()
    if not text:
        return None
    if not DAY.fullmatch(text):
        raise BadRequest(BAD_DATE)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise BadRequest(BAD_DATE) from exc


def financial_year(day):
    """'2425' for 1-Apr-2024 ... 31-Mar-2025 (as sim_order_configurations.so_financial_year)."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def _assumptions():
    """The generator's assumptions (OTS-01 ... OTS-13) as {id, area, statement}; [] when it cannot be imported."""
    try:
        from ml import order_to_sale_demo
    except Exception:          # noqa: BLE001 - the web app works without the ml folder
        return []
    return [{"id": a["id"], "area": a["area"], "statement": a["statement"]} for a in order_to_sale_demo.ASSUMPTIONS]


# ---------- the cached read ----------

def _read():
    found = tables()
    missing = [t for t in TABLES + REAL_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "found": found}
    data = {"ready": True, "missing": [], "found": found}
    for name, sql in READS.items():
        data[name] = _rows(sql)
    _index(data)
    return data


def _data():
    """The cached read (Unavailable when MySQL is down)."""
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _so_key(so_number, day, product):
    return (_int(so_number), _day(day), product)


def _index(data):
    data["role_code"] = {r["role_name"]: r["role_code"] for r in data["roles"]}
    data["config"] = {int(c["sales_order_line_id"]): c for c in data["configs"]}
    data["so_line"] = {int(s["sales_order_line_id"]): s for s in data["so_lines"]}
    data["customer"] = {int(c["customer_id"]): c for c in data["customers"]}
    key_of = {}
    for lid in sorted(data["so_line"]):
        s = data["so_line"][lid]
        key_of.setdefault(_so_key(s["so_number"], s["order_date"], s["product_code"]), lid)
    data["sales_of_line"], data["line_of_sale"] = defaultdict(list), {}
    for sale in sorted(data["sales"], key=lambda x: (_day(x["invoice_date"]), int(x["invoice_line_id"]))):
        lid = key_of.get(_so_key(sale["so_number"], sale["so_date"], sale["product_code"]))
        if lid is not None:
            data["sales_of_line"][lid].append(sale)
            data["line_of_sale"][int(sale["invoice_line_id"])] = lid
    data["sale"] = {int(x["invoice_line_id"]): x for x in data["sales"]}
    data["margin"] = {int(m["invoice_line_id"]): m for m in data["margins"]}
    data["shipment"] = {s["shipment_no"]: s for s in data["shipments"]}
    data["shipment_of_invoice"] = {s["invoice_number"]: s for s in data["shipments"]}
    data["note"] = {int(n["invoice_line_id"]): n for n in data["notes"]}
    data["returns_of_line"] = defaultdict(list)
    for r in data["returns"]:
        if r.get("original_invoice_line_id") not in (None, ""):
            data["returns_of_line"][int(r["original_invoice_line_id"])].append(r)
    data["feedback_of"] = defaultdict(list)
    for f in data["feedback"]:
        data["feedback_of"][f["return_id"]].append(f)
    data["calib"] = {c["product_code"]: c for c in data["calibration"]}
    data["stock_date"] = max((_day(c["calibrated_on"]) for c in data["calibration"] if _day(c["calibrated_on"])),
                             default=None)
    data["line_row"] = {lid: _line_row(data, c) for lid, c in data["config"].items()}
    data["lines"] = sorted(data["line_row"].values(),
                           key=lambda r: (r["_day"] or datetime.date.min, r["sales_order_line_id"]), reverse=True)


def _customer(data, customer_id):
    cid = _int(customer_id)
    row = data["customer"].get(cid) if cid is not None else None
    return {"customer_id": cid, "customer_code": (row or {}).get("customer_code"),
            "customer_name": (row or {}).get("customer_name")}


def _line_row(data, c):
    """One ORDER ROW (see the module text) from the configuration, the real lines and the sim_ rows."""
    lid = int(c["sales_order_line_id"])
    so = data["so_line"].get(lid) or {}
    sales = data["sales_of_line"].get(lid, [])
    margins = [data["margin"][int(s["invoice_line_id"])] for s in sales if int(s["invoice_line_id"]) in data["margin"]]
    ships = [data["shipment_of_invoice"][n] for n in dict.fromkeys(s["invoice_number"] for s in sales)
             if n in data["shipment_of_invoice"]]
    promised = _day(so.get("delivery_date")) or _day(c.get("promised_date"))
    if not sales:
        status = NOT_INVOICED
    elif any(s["status"] != DELIVERED for s in ships) or len(ships) < len({s["invoice_number"] for s in sales}):
        status = IN_TRANSIT
    else:
        status = DELIVERED
    delivered = max((s["delivered_at"] for s in ships if s.get("delivered_at")), default=None)
    on_time = days_late = None
    if status == DELIVERED and promised and delivered:
        on_time = _day(delivered) <= promised
        days_late = max(0, (_day(delivered) - promised).days)
    covered = sum(_num(m["covered_revenue_inr"]) for m in margins)
    calibrated = sum(_num(m["calibrated_cost_inr"]) for m in margins)
    customer = _customer(data, so.get("customer_id", c.get("customer_id")))
    order_day = _day(so.get("order_date")) or _day(c.get("order_date"))
    row = {
        "sales_order_line_id": lid, "so_number": _int(c["so_number"]), "so_financial_year": c.get("so_financial_year"),
        "order_date": _iso(order_day), "promised_date": _iso(promised), **customer,
        "product_code": c["product_code"],
        "description": so.get("item_description") or so.get("product_description"),
        "so_line_status": so.get("status") or c.get("so_line_status"),
        "ordered_qty": _r(so.get("quantity", c.get("ordered_qty")), 3), "unit_price_inr": _r(so.get("unit_price")),
        "configuration": c.get("configuration"), "bom_revision": c.get("bom_revision"),
        "gate_status": c.get("gate_status"), "invoice_lines": len(sales),
        "invoice_numbers": list(dict.fromkeys(s["invoice_number"] for s in sales)),
        "invoiced_qty": _r(sum(_num(s["net_quantity"]) for s in sales), 3),
        "first_invoice_date": _iso(min((_day(s["invoice_date"]) for s in sales), default=None)),
        "shipments": [s["shipment_no"] for s in ships],
        "shipped_at": _iso(min((s["shipped_at"] for s in ships if s.get("shipped_at")), default=None)),
        "delivered_at": _iso(delivered) if status == DELIVERED else None, "delivery_status": status,
        "on_time": on_time, "days_late": days_late,
        "serial_units": sum(int(_num(m["serial_units"])) for m in margins),
        "no_serial_units": sum(int(_num(m["no_serial_units"])) for m in margins),
        "revenue_inr": _r(sum(_num(s["net_taxable_value"]) for s in sales)), "covered_revenue_inr": _r(covered),
        "simulated_cost_inr": _r(sum(_num(m["simulated_cost_inr"]) for m in margins)),
        "calibrated_cost_inr": _r(calibrated), "margin_inr": _r(covered - calibrated),
        "margin_pct": _pct(covered - calibrated, covered),
        "credit_notes_inr": _r(sum(_num(m["credit_notes_inr"]) for m in margins)),
        "returned_units": _r(sum(_num(r["qty"]) for s in sales
                                 for r in data["returns_of_line"].get(int(s["invoice_line_id"]), [])), 3),
        "_day": order_day,
    }
    row["_search"] = " ".join(str(v or "") for v in (
        row["so_number"], row["product_code"], row["customer_code"], row["customer_name"], row["configuration"],
        " ".join(row["invoice_numbers"]), " ".join(row["shipments"]), lid)).upper()
    return row


def _base(data):
    ready = bool(data and data["ready"])
    return {"ready": ready, "synthetic": True, "error": None, "simulated_note": SIMULATED_NOTE, "real_note": REAL_NOTE,
            "calibration_note": CALIBRATION_NOTE,
            "stock_date": _iso(data.get("stock_date")) if ready else None,
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(TABLES)}}


def empty():
    """A not-ready reply (MySQL down: the views add error)."""
    return _base(None)


def _public(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


# ---------- /api/order-to-sale (the overview) ----------

def _sql_checks(data):
    """{key: rows | None (table missing or the check refused)} of SQL_CHECKS, kept like the other reads."""
    def make():
        out = {}
        for key, needs, sql, params in SQL_CHECKS:
            out[key] = _rows(sql, params, optional=True) if all(t in data["found"] for t in needs) else None
        return out
    return _cached(("checks",), make)


def _by_key(rows, key="status"):
    return {str(r[key]): int(_num(r["n"])) for r in rows or []}


def _one(rows, column="n"):
    return int(_num(rows[0].get(column))) if rows else None


def _margin_problems(m, sale):
    """What does not add up on one margin row (money within TOL)."""
    problems = []
    revenue, qty = _num(m["revenue_inr"]), _num(m["qty"])
    if sale is not None and abs(revenue - round(_num(sale["net_taxable_value"]), 2)) > TOL:
        problems.append("revenue differs from the real invoice line value")
    units = int(_num(m["serial_units"]))
    if qty and abs(_num(m["covered_revenue_inr"]) - round(revenue * units / qty, 2)) > TOL:
        problems.append("covered revenue is not revenue x serial units / units")
    factor = m.get("calibration_factor")
    expected = round(_num(m["simulated_cost_inr"]) * float(factor), 2) if units and factor is not None else 0.0
    if abs(_num(m["calibrated_cost_inr"]) - expected) > TOL:
        problems.append("calibrated cost is not simulated cost x factor")
    if abs(_num(m["margin_inr"]) - round(_num(m["covered_revenue_inr"]) - _num(m["calibrated_cost_inr"]), 2)) > TOL:
        problems.append("margin is not covered revenue - calibrated cost")
    if units + int(_num(m["no_serial_units"])) != int(round(qty)):
        problems.append("serial + no-serial units differ from the invoiced units")
    return problems


def _shipment_problems(s, units):
    problems = []
    day, shipped = _day(s["invoice_date"]), s.get("shipped_at")
    if shipped and day and not (day <= _day(shipped) <= day + datetime.timedelta(days=2)):
        problems.append("shipped outside the invoice day + 0 - 2 days")
    if s["status"] == DELIVERED:
        if not s.get("delivered_at") or (shipped and s["delivered_at"] <= shipped):
            problems.append("delivered not after shipped")
        if not s.get("delivery_proof_doc"):
            problems.append("delivered without a proof of delivery")
    if units is not None and abs(units - _num(s["total_units"])) > EPS:
        problems.append("shipment units differ from the invoiced units")
    return problems


def _live(data, sql):
    """{step_no: {"label", "counts", "ok", "detail"}} - the live count / gate check of each handoff."""
    live = {}
    configs = data["configs"]
    passed = sum(1 for c in configs if c["gate_status"] == PASSED)
    odd = sum(1 for c in configs if (c["gate_status"] == PASSED) != bool(c.get("bom_revision")))
    live[1] = {"label": "Configuration gate", "counts": {"so_lines": len(configs), "passed": passed,
                                                           "blocked": len(configs) - passed, "inconsistent": odd},
               "ok": odd == 0, "detail": f"{passed:,} of {len(configs):,} pump order lines passed (an approved MBOM is "
                                         f"effective on the order date); {odd} lines disagree with their revision."}
    boms = sql.get("bom_status")
    unapproved = _one(sql.get("configs_unapproved"))
    counts = {f"{r['bom_type'].lower()}_{str(r['approval_status'] or 'none').lower()}": int(_num(r["n"]))
              for r in boms or []}
    live[2] = {"label": "Approved BOM revisions", "counts": {**counts, "configs_on_unapproved": unapproved},
               "ok": None if unapproved is None else unapproved == 0,
               "detail": "Not checked: the BOM demo table is not there." if unapproved is None else
               f"{unapproved} order lines use a revision that is not approved; proposed revisions are never used."}
    cap = data["capacity"]
    over = [c for c in cap if c["over_capacity"] == "Y"]
    top = max(cap, key=lambda c: _num(c["utilisation_pct"]), default=None)
    live[3] = {"label": "Capacity plan", "counts": {"work_centre_months": len(cap), "over_capacity": len(over),
                                                     "highest_utilisation_pct": _r(top["utilisation_pct"]) if top else None},
               "ok": len(over) == 0 if cap else None,
               "detail": (f"{len(over)} of {len(cap)} work-centre months over capacity"
                          + (f"; highest {top['work_centre_code']} {top['month']} {_num(top['utilisation_pct']):.1f} %"
                             if top else "") + ".")}
    orders = _by_key(sql.get("order_status"))
    bad_orders = _one(sql.get("orders_unapproved"))
    po = _by_key(sql.get("po_kind"), "po_kind")
    osp = _by_key(sql.get("osp_status"))
    live[4] = {"label": "Orders released", "counts": {"production_orders": sum(orders.values()) if orders else None,
                                                       "orders_on_unapproved_bom": bad_orders,
                                                       "purchase_order_lines": sum(po.values()) if po else None,
                                                       "outside_process_orders": sum(osp.values()) if osp else None},
               "ok": None if bad_orders is None else bad_orders == 0,
               "detail": "Not checked: production or BOM records are missing." if bad_orders is None else
               f"{bad_orders} production orders use a BOM revision that is not approved."}
    iqc = sql.get("iqc_result")
    grn = sql.get("grn_lot")
    off = _one(grn, "off") if grn else None
    live[5] = {"label": "Receipts and inspections",
               "counts": {"inspections": sum(int(_num(r["n"])) for r in iqc) if iqc else None,
                          **{f"result_{str(r['result']).lower().replace(', ', '_').replace(' ', '_')}": int(_num(r["n"]))
                             for r in iqc or []},
                          "rejected_qty": _r(sum(_num(r.get("rejected")) for r in iqc or []), 3) if iqc else None,
                          "receipts_making_lots": _one(grn) if grn else None, "lot_qty_differs": off},
               "ok": None if off is None else off == 0,
               "detail": "Not checked: the supply records (python ml/supply_demo.py) are not there." if off is None else
               f"{off} receipts made a lot of another quantity than the accepted one."}
    unknown = _one(sql.get("issues_unknown_lot"))
    ncs = _by_key(sql.get("nc_status"))
    live[6] = {"label": "Fabrication and assembly",
               "counts": {**{f"orders_{k.lower()}": v for k, v in orders.items()}, "open_ncs": ncs.get("Open"),
                          "closed_ncs": ncs.get("Closed"), "issues_from_unknown_lots": unknown},
               "ok": None if unknown is None else unknown == 0,
               "detail": "Not checked: the production records are not there." if unknown is None else
               f"{unknown} material issues name a lot that was never received."}
    built = sql.get("as_built")
    pending = _one(sql.get("pending_on_released"))
    deviations = _by_key(sql.get("deviation_status"))
    live[7] = {"label": "As-built", "counts": {"serials_with_as_built": _one(built, "serials") if built else None,
                                               "as_built_lines": _one(built) if built else None,
                                               "deviations_approved": deviations.get("Approved"),
                                               "deviations_pending": deviations.get("Pending"),
                                               "pending_on_released_pumps": pending},
               "ok": None if pending is None else pending == 0,
               "detail": "Not checked: the production records are not there." if pending is None else
               f"{pending} released pumps carry a deviation that is not approved."}
    serials = _by_key(sql.get("serial_status"))
    failed = _one(sql.get("released_failed"))
    live[8] = {"label": "Release gate", "counts": {"released": serials.get(RELEASED, 0) if serials else None,
                                                   "held": serials.get(HELD, 0) if serials else None,
                                                   "scrapped": serials.get(SCRAPPED, 0) if serials else None,
                                                   "released_with_a_failed_check": failed},
               "ok": None if failed is None else failed == 0,
               "detail": "Not checked: the serials are not there." if failed is None else
               f"{failed} released pumps have a check that did not pass."}
    kinds = {r["allocation_kind"]: r for r in sql.get("alloc_kind") or []}
    serial_units = sum(int(_num(r["n"])) for k, r in kinds.items() if k == "Released serial")
    no_serial = sum(_num(r["qty"]) for k, r in kinds.items() if k != "Released serial")
    gate = (sql.get("alloc_gate") or [None])[0]
    not_released = int(_num(gate.get("not_released"))) if gate else None
    late = int(_num(gate.get("released_late"))) if gate else None
    twice = _one(sql.get("alloc_twice"))
    released = serials.get(RELEASED) if serials else None
    live[9] = {"label": "Finished stock", "counts": {"released": released, "allocated_serials": serial_units,
                                                     "released_in_stock": (released - serial_units)
                                                     if released is not None else None,
                                                     "allocated_not_released": not_released},
               "ok": None if not_released is None else not_released == 0,
               "detail": "Not checked: the serials are not there." if not_released is None else
               f"{not_released} allocated serials are not Released (held and scrapped pumps are never sold)."}
    problems = [x for x in (not_released, late, twice) if x is not None]
    live[10] = {"label": "Allocation", "counts": {"serial_units": serial_units, "no_serial_units": _r(no_serial, 3),
                                                  "allocated_not_released": not_released,
                                                  "released_after_invoice_or_packing": late, "allocated_twice": twice},
                "ok": (sum(problems) == 0) if len(problems) == 3 else None,
                "detail": f"Released serials only, released by the invoice date, never twice: {not_released} not "
                          f"released, {late} released too late, {twice} allocated twice."}
    units_of = defaultdict(float)
    for m in data["margins"]:
        units_of[m["shipment_no"]] += _num(m["qty"])
    ships = data["shipments"]
    bad_ship = sum(1 for s in ships if _shipment_problems(s, units_of.get(s["shipment_no"], 0.0)))
    delivered = [s for s in ships if s["status"] == DELIVERED]
    judged = [s for s in delivered if s.get("on_time") in ("Y", "N")]
    on_time = sum(1 for s in judged if s["on_time"] == "Y")
    live[11] = {"label": "Shipment and delivery",
                "counts": {"shipments": len(ships), "delivered": len(delivered), "in_transit": len(ships) - len(delivered),
                           "on_time": on_time, "late": len(judged) - on_time, "on_time_pct": _pct(on_time, len(judged)),
                           "shipments_breaking_a_rule": bad_ship},
                "ok": bad_ship == 0,
                "detail": f"{_pct(on_time, len(judged))} % delivered by the real promised date (simulated delivery); "
                          f"{bad_ship} shipments break the shipping rules."}
    sales = data["sales"]
    linked = len(data["line_of_sale"])
    over = sum(1 for lid, rows in data["sales_of_line"].items()
               if sum(_num(s["net_quantity"]) for s in rows) > _num((data["so_line"].get(lid) or {}).get("quantity")) + EPS)
    bad_margin = sum(1 for m in data["margins"] if _margin_problems(m, data["sale"].get(int(m["invoice_line_id"]))))
    live[12] = {"label": "Customer invoice and margin",
                "counts": {"invoice_lines": len(sales), "linked_to_so_line": linked, "so_lines_over_invoiced": over,
                           "margin_rows_not_adding_up": bad_margin},
                "ok": linked == len(sales) and over == 0 and bad_margin == 0,
                "detail": f"{linked:,} of {len(sales):,} real invoice lines link to one SO line; {over} SO lines invoiced "
                          f"above the ordered quantity; {bad_margin} margin rows do not add up."}
    returns = data["returns"]
    shipped_of = defaultdict(float)
    for s in sales:
        shipped_of[(s["invoice_number"], s["product_code"])] += _num(s["net_quantity"])
    returned_of = defaultdict(float)
    for r in returns:
        returned_of[(r["original_invoice_number"], r["product_code"])] += _num(r["qty"])
    over_returned = sum(1 for k, v in returned_of.items() if v > shipped_of.get(k, 0.0) + EPS)
    claims = [r for r in returns if r["kind"] == "Warranty / quality claim" and r.get("serial_no")]
    live[13] = {"label": "Returns and warranty",
                "counts": {"credit_note_lines": len({r["credit_note_line_id"] for r in returns}),
                           "units": _r(sum(_num(r["qty"]) for r in returns), 3),
                           "linked_to_serial": sum(1 for r in returns if r.get("serial_no")),
                           "quality_claims": len(claims), "field_feedback": len(data["feedback"]),
                           "returned_above_shipped": over_returned},
                "ok": over_returned == 0 and len(claims) == len(data["feedback"]),
                "detail": f"{over_returned} original invoices have more units credited than shipped; "
                          f"{len(claims)} quality claims, {len(data['feedback'])} field feedback rows (none is invented)."}
    mwos = data["mwos"]
    wrong = sum(1 for w in mwos if not (w["finished_at"] and w["started_at"] and w["finished_at"] > w["started_at"]))
    live[14] = {"label": "Maintenance work orders",
                "counts": {"work_orders": len(mwos), "on_production_machines": sum(1 for w in mwos if w["work_centre_code"]),
                           "downtime_min": int(sum(_num(w["downtime_min"]) for w in mwos)),
                           "spare_parts_cost_inr": _r(sum(_num(w["spare_parts_cost_inr"]) for w in mwos)),
                           "affected_operations": int(sum(_num(w["affected_operations"]) for w in mwos
                                                          if w["work_centre_code"])),
                           "finished_before_started": wrong},
                "ok": wrong == 0,
                "detail": f"{len(mwos)} work orders; {wrong} finish before they start."}
    return live


def _kpis(data):
    configs, margins, ships, sales = data["configs"], data["margins"], data["shipments"], data["sales"]
    by_status = defaultdict(int)
    for r in data["lines"]:
        by_status[r["so_line_status"] or "Unknown"] += 1
    days = [r["_day"] for r in data["lines"] if r["_day"]]
    units = sum(_num(m["qty"]) for m in margins)
    serial_units = sum(_num(m["serial_units"]) for m in margins)
    delivered = [s for s in ships if s["status"] == DELIVERED]
    judged = [s for s in delivered if s.get("on_time") in ("Y", "N")]
    on_time = sum(1 for s in judged if s["on_time"] == "Y")
    late = [s for s in judged if s["on_time"] == "N"]
    promised = [s for s in ships if s.get("invoiced_by_promised") in ("Y", "N")]
    revenue = sum(_num(s["net_taxable_value"]) for s in sales)
    covered = sum(_num(m["covered_revenue_inr"]) for m in margins)
    sim = sum(_num(m["simulated_cost_inr"]) for m in margins)
    cal = sum(_num(m["calibrated_cost_inr"]) for m in margins)
    returns = data["returns"]
    kinds = defaultdict(float)
    for r in returns:
        kinds[r["kind"]] += _num(r["qty"])
    mwos = data["mwos"]
    cap = data["capacity"]
    top = max(cap, key=lambda c: _num(c["utilisation_pct"]), default=None)
    return {
        "orders": {"so_lines": len(configs),
                   "sales_orders": len({(c["so_number"], c.get("so_financial_year")) for c in configs}),
                   "by_status": dict(sorted(by_status.items())), "pumps": len({c["product_code"] for c in configs}),
                   "customers": len({c["customer_id"] for c in configs}),
                   "first_order_date": _iso(min(days, default=None)), "last_order_date": _iso(max(days, default=None)),
                   "gate_passed": sum(1 for c in configs if c["gate_status"] == PASSED),
                   "gate_blocked": sum(1 for c in configs if c["gate_status"] != PASSED)},
        "invoicing": {"invoice_lines": len(margins), "invoices": len(ships), "units": _r(units, 3),
                      "serial_units": int(serial_units), "no_serial_units": _r(units - serial_units, 3),
                      "serial_share_pct": _pct(serial_units, units),
                      "lines_with_no_serial_units": sum(1 for m in margins if _num(m["no_serial_units"]) > 0)},
        "delivery": {"shipments": len(ships), "delivered": len(delivered), "in_transit": len(ships) - len(delivered),
                     "on_time": on_time, "late": len(late), "on_time_pct": _pct(on_time, len(judged)),
                     "invoiced_by_promised_pct": _pct(sum(1 for s in promised if s["invoiced_by_promised"] == "Y"),
                                                      len(promised)),
                     "avg_days_late": _r(sum(_num(s["days_late"]) for s in late) / len(late), 1) if late else None},
        "money": {"revenue_inr": _r(revenue), "covered_revenue_inr": _r(covered), "simulated_cost_inr": _r(sim),
                  "calibrated_cost_inr": _r(cal), "margin_inr": _r(covered - cal), "margin_pct": _pct(covered - cal, covered),
                  "simulated_margin_inr": _r(covered - sim), "simulated_margin_pct": _pct(covered - sim, covered),
                  "cost_coverage_pct": _pct(covered, revenue),
                  "credit_notes_inr": _r(sum(_num(n["net_taxable_value"]) for n in data["notes"]))},
        "returns": {"credit_note_lines": len({r["credit_note_line_id"] for r in returns}),
                    "units": _r(sum(_num(r["qty"]) for r in returns), 3),
                    "linked_to_serial": sum(1 for r in returns if r.get("serial_no")),
                    "by_kind": {k: _r(v, 3) for k, v in sorted(kinds.items())},
                    "quality_claims": sum(1 for r in returns if r["kind"] == "Warranty / quality claim"),
                    "field_feedback": len(data["feedback"])},
        "maintenance": {"work_orders": len(mwos), "on_production_machines": sum(1 for w in mwos if w["work_centre_code"]),
                        "downtime_min": int(sum(_num(w["downtime_min"]) for w in mwos)),
                        "spare_parts_cost_inr": _r(sum(_num(w["spare_parts_cost_inr"]) for w in mwos)),
                        "affected_operations": int(sum(_num(w["affected_operations"]) for w in mwos
                                                       if w["work_centre_code"]))},
        "capacity": {"work_centre_months": len(cap), "over_capacity": sum(1 for c in cap if c["over_capacity"] == "Y"),
                     "highest": {"work_centre_code": top["work_centre_code"], "month": top["month"],
                                 "utilisation_pct": _r(top["utilisation_pct"]),
                                 "actual_utilisation_pct": _r(top["actual_utilisation_pct"])} if top else None},
    }


def _calibration_row(c):
    return {"product_code": c["product_code"], "invoiced_units": _r(c["invoiced_units"], 3),
            "avg_real_price_inr": _r(c["avg_real_price_inr"]), "costed_units": _int(c["costed_units"]),
            "costed_avg_price_inr": _r(c["costed_avg_price_inr"]),
            "simulated_cost_per_unit_inr": _r(c["simulated_cost_per_unit_inr"]),
            "target_share": _r(c["target_share"], 4), "calibration_factor": _r(c["calibration_factor"], 6),
            "calibrated_cost_per_unit_inr": _r(c["calibrated_cost_per_unit_inr"]), "note": c.get("note")}


def _calibration(data):
    rows = data["calibration"]
    factors = sorted((float(c["calibration_factor"]), c["product_code"]) for c in rows
                     if c.get("calibration_factor") is not None)
    median = None
    if factors:
        n = len(factors)
        median = factors[n // 2][0] if n % 2 else (factors[n // 2 - 1][0] + factors[n // 2][0]) / 2
    pair = lambda f: {"product_code": f[1], "factor": round(f[0], 6)}    # noqa: E731
    return {"target_share": COST_SHARE, "pumps": len(rows), "with_factor": len(factors),
            "min": pair(factors[0]) if factors else None, "median": _r(median, 6),
            "max": pair(factors[-1]) if factors else None, "below_one": sum(1 for f, _ in factors if f < 1),
            "above_one": sum(1 for f, _ in factors if f > 1), "flag_limits": list(FACTOR_FLAG),
            "low_flag": [pair(f) for f in factors if f[0] < FACTOR_FLAG[0]],
            "high_flag": [pair(f) for f in factors if f[0] > FACTOR_FLAG[1]], "note": CALIBRATION_NOTE,
            "by_pump": [_calibration_row(c) for c in rows]}


def _notes(kpis):
    pct = kpis["delivery"]["invoiced_by_promised_pct"]
    return [
        {"kind": "real", "text": REAL_NOTE},
        {"kind": "simulated", "text": SIMULATED_NOTE},
        {"kind": "calibrated", "text": CALIBRATION_NOTE},
        {"kind": "gap", "text": "The real data has no configuration check, capacity plan, serial numbers, packing list, "
                                "dispatch or delivery date, carrier, proof of delivery, product cost, return receipt "
                                "or failure description. Those records are simulated; a credit note's reason never "
                                "names a quality problem, so no warranty or quality claim is invented."},
        {"kind": "delivery", "text": f"On time compares a SIMULATED delivery date with the REAL promised date. The REAL "
                                     f"invoice date is on or before the promised date on {pct} % of the shipments (a "
                                     f"real figure)."},
    ]


def overview():
    """The /api/order-to-sale reply (see the module text)."""
    data = _data()
    reply = {**_base(data), "roles": [], "chain": [], "kpis": None, "calibration": None, "real_data": None,
             "real_data_gaps": [], "notes": [], "assumptions": _assumptions(), "definitions": DEFINITIONS}
    if not data["ready"]:
        return reply
    live = _live(data, _sql_checks(data))
    code = data["role_code"]
    chain = []
    for h in data["handoffs"]:
        step = int(h["step_no"])
        chain.append({"step_no": step, "step_name": h["step_name"], "from_role": h["from_role"],
                      "from_role_code": code.get(h["from_role"]), "to_role": h["to_role"],
                      "to_role_code": code.get(h["to_role"]), "next_role": h["next_role"],
                      "next_role_code": code.get(h["next_role"]), "trigger_event": h["trigger_event"],
                      "input_records": _split(h["input_records"]), "output_records": _split(h["output_records"]),
                      "gate": h["gate"], "gate_check": h["gate_check"], "data_basis": h["data_basis"],
                      "real_data_gap": h["real_data_gap"], "live": live.get(step)})
    roles = [{"role_code": r["role_code"], "role_name": r["role_name"], "owns": r["owns"],
              "owned_tables": _split(r["owned_tables"]), "maps_from_role_texts": _split(r.get("maps_from_role_texts"), ";"),
              "hands_over_at": [c["step_no"] for c in chain if c["from_role"] == r["role_name"]],
              "takes_over_at": [c["step_no"] for c in chain if c["to_role"] == r["role_name"]]} for r in data["roles"]]
    kpis = _kpis(data)
    sales = data["sales"]
    over = live[12]["counts"]["so_lines_over_invoiced"]
    with_original = len({r["credit_note_line_id"] for r in data["returns"] if r.get("original_invoice_line_id")})
    real = {"real": True, "sale_lines": len(sales), "linked_to_so_line": len(data["line_of_sale"]),
            "so_lines_over_invoiced": over, "credit_note_lines": len(data["notes"]),
            "credit_notes_with_original": with_original,
            "invoiced_by_promised_pct": kpis["delivery"]["invoiced_by_promised_pct"]}
    return {**reply, "roles": roles, "chain": chain, "kpis": kpis, "calibration": _calibration(data), "real_data": real,
            "real_data_gaps": [{"step_no": c["step_no"], "step_name": c["step_name"], "data_basis": c["data_basis"],
                                "real_data_gap": c["real_data_gap"]} for c in chain],
            "notes": _notes(kpis)}


# ---------- /api/order-to-sale/orders ----------

def _status_match(key, r):
    return {"open": r["so_line_status"] == "Open", "closed": r["so_line_status"] == "Closed",
            "canceled": r["so_line_status"] in ("Canceled", "Cancelled"),
            "not_invoiced": r["delivery_status"] == NOT_INVOICED, "in_transit": r["delivery_status"] == IN_TRANSIT,
            "delivered": r["delivery_status"] == DELIVERED, "on_time": r["on_time"] is True,
            "late": r["on_time"] is False, "blocked": r["gate_status"] != PASSED}[key]


def _customer_match(customer, r):
    if NUMBER.fullmatch(customer):
        return r["customer_id"] == int(customer)
    return (r["customer_code"] or "").upper() == customer


def orders(product="", customer="", date_from="", date_to="", status="", q=""):
    """The /api/order-to-sale/orders reply (see the module text)."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    customer = _code(customer, CUSTOMER, BAD_CUSTOMER)
    start, end = _date(date_from), _date(date_to)
    if start and end and start > end:
        raise BadRequest(BAD_RANGE)
    status = (status or "").strip().lower()
    if status and status not in ORDER_STATUSES:
        raise BadRequest("Choose a status: " + ", ".join(ORDER_STATUSES) + ".")
    q = (q or "").strip()
    if not QUERY.fullmatch(q):
        raise BadRequest(BAD_QUERY)
    data = _data()
    reply = {**_base(data), "filters": {"product": product, "customer": customer, "from": _iso(start),
                                        "to": _iso(end), "status": status, "q": q},
             "choices": {"products": [], "statuses": [{"key": k, "label": v} for k, v in ORDER_STATUSES.items()]},
             "definition": DEFINITIONS["on_time"] + " " + DEFINITIONS["link"], "rows": [], "total": 0, "shown": 0,
             "truncated": False, "limit": LIST_LIMIT, "totals": None}
    if not data["ready"]:
        return reply
    products = defaultdict(lambda: {"description": None, "lines": 0})
    for r in data["lines"]:
        p = products[r["product_code"]]
        p["lines"] += 1
        p["description"] = p["description"] or r["description"]
    reply["choices"]["products"] = [{"product_code": k, **v} for k, v in sorted(products.items())]
    needle = q.upper()
    rows = [r for r in data["lines"]
            if (not product or r["product_code"] == product) and (not customer or _customer_match(customer, r))
            and (not start or (r["_day"] and r["_day"] >= start)) and (not end or (r["_day"] and r["_day"] <= end))
            and (not status or _status_match(status, r)) and (not needle or needle in r["_search"])]
    covered = sum(r["covered_revenue_inr"] or 0 for r in rows)
    calibrated = sum(r["calibrated_cost_inr"] or 0 for r in rows)
    delivered = [r for r in rows if r["on_time"] is not None]
    on_time = sum(1 for r in delivered if r["on_time"])
    reply["totals"] = {"lines": len(rows), "ordered_qty": _r(sum(r["ordered_qty"] or 0 for r in rows), 3),
                       "invoiced_qty": _r(sum(r["invoiced_qty"] or 0 for r in rows), 3),
                       "serial_units": sum(r["serial_units"] for r in rows),
                       "no_serial_units": sum(r["no_serial_units"] for r in rows),
                       "revenue_inr": _r(sum(r["revenue_inr"] or 0 for r in rows)), "covered_revenue_inr": _r(covered),
                       "calibrated_cost_inr": _r(calibrated), "margin_inr": _r(covered - calibrated),
                       "margin_pct": _pct(covered - calibrated, covered),
                       "delivered_lines": sum(1 for r in rows if r["delivery_status"] == DELIVERED),
                       "on_time_lines": on_time, "late_lines": len(delivered) - on_time,
                       "on_time_pct": _pct(on_time, len(delivered))}
    shown = rows[:LIST_LIMIT]
    reply.update(rows=[_public(r) for r in shown], total=len(rows), shown=len(shown), truncated=len(rows) > len(shown))
    return reply


# ---------- one order: the production and supply links ----------

def _supply():
    """{"available", "by_lot": {lot: {table: [rows]}}, "osp_by_lot", "names": {id: name}} - kept like the other reads."""
    def make():
        found = tables()
        out = {"available": any(t in found for t in SUPPLY_TABLES), "by_lot": defaultdict(lambda: defaultdict(list)),
               "osp_by_lot": defaultdict(list), "names": {}}
        for name, sql in SUPPLY_READS.items():
            for row in (_rows(sql) if name in found else []):
                if row.get("lot_no"):
                    out["by_lot"][row["lot_no"]][name].append(row)
                    if name == "sim_outside_process_orders":
                        out["osp_by_lot"][row["lot_no"]].append(row)
        for name, sql in NAMES_READS.items():
            if name in found:
                out["names"].update({r["id"]: r["name"] for r in _rows(sql)})
        return out
    return _cached(("supply",), make)


def _trace(data, serial_rows):
    """The production records behind these serials, read by key: as-built, the order trees, the lots and their
    issues, operations, NCs, deviations, item descriptions."""
    found = data["found"]
    out = {"available": False, "note": None, "as_built": defaultdict(list), "orders": [], "order": {}, "lots": {},
           "issues": [], "logs": [], "ncs": [], "deviation": {}, "items": {}}
    missing = [t for t in PRODUCTION_LINK_TABLES if t not in found]
    if missing:
        out["note"] = NO_PRODUCTION
        return out
    if not serial_rows:
        out["note"] = "No serial was allocated to this order, so there is no production record to link."
        return out
    out["available"] = True
    for b in _rows_in(AS_BUILT_SQL, [s["serial_no"] for s in serial_rows]):
        out["as_built"][b["serial_no"]].append(b)
    out["orders"] = _rows_in(TREE_SQL, sorted({s["order_no"] for s in serial_rows}))
    out["order"] = {o["order_no"]: o for o in out["orders"]}
    order_nos = list(out["order"])
    out["issues"] = _rows_in(ISSUED_SQL, order_nos)
    lots = {lot["lot_no"]: lot for lot in _rows_in(MADE_LOTS_SQL, order_nos)}
    wanted = ({b["lot_no"] for rows in out["as_built"].values() for b in rows if b.get("lot_no")}
              | {i["lot_no"] for i in out["issues"] if i.get("lot_no")}) - set(lots)
    lots.update({lot["lot_no"]: lot for lot in _rows_in(LOTS_SQL, sorted(wanted))})
    out["lots"] = lots
    out["logs"] = _rows_in(LOGS_SQL, order_nos)
    if "sim_nonconformances" in found:
        out["ncs"] = _rows_in(NCS_SQL, order_nos)
    deviation_nos = sorted({b["deviation_no"] for rows in out["as_built"].values() for b in rows if b.get("deviation_no")})
    if "sim_deviations" in found and deviation_nos:
        out["deviation"] = {d["deviation_no"]: d for d in _rows_in(DEVIATIONS_SQL, deviation_nos)}
    codes = ({o["item_code"] for o in out["orders"]} | {lot["item_code"] for lot in lots.values() if lot.get("item_code")}
             | {b["component_item_code"] for rows in out["as_built"].values() for b in rows})
    if "sim_items" in found:
        out["items"] = {i["item_code"]: i.get("description") for i in _rows_in(ITEMS_SQL, sorted(codes))}
    return out


def _is_made(lot):
    return bool(lot and (lot.get("source_order_no") or lot.get("lot_kind") == "Production receipt"))


def _supply_rows(supply, lot_no):
    if not supply["available"]:
        return None
    rows = supply["by_lot"].get(lot_no) or {}
    return {key: [_json(r) for r in rows.get(table, [])] for key, table in SUPPLY_KEYS}


def _links(data, trace, supply):
    """(production trees, made parts, featured part, bought parts, outside processing) of a trace."""
    if not trace["available"]:
        return [], [], None, [], []
    items, lots, names = trace["items"], trace["lots"], supply["names"]
    made_lot_of = {}
    for lot in lots.values():
        if lot.get("source_order_no"):
            made_lot_of.setdefault(lot["source_order_no"], lot["lot_no"])
    issues_of = defaultdict(list)
    for i in trace["issues"]:
        issues_of[i["order_no"]].append(i)
    logs_of = defaultdict(list)
    for g in trace["logs"]:
        logs_of[g["order_no"]].append(g)
    ncs_of = defaultdict(list)
    for nc in trace["ncs"]:
        ncs_of[nc["order_no"]].append(nc)
    serials_of = defaultdict(list)
    for serial_no, order_no in trace.get("serial_order", {}).items():
        serials_of[order_no].append(serial_no)
    trees = []
    for top in [o for o in trace["orders"] if o["order_no"] == o.get("top_order_no")]:
        tree = [o for o in trace["orders"] if o.get("top_order_no") == top["order_no"]]
        open_ncs = [nc["nc_no"] for o in tree for nc in ncs_of.get(o["order_no"], []) if nc["status"] == "Open"]
        trees.append({
            "order_no": top["order_no"], "item_code": top["item_code"], "status": top["status"],
            "order_date": _iso(top.get("order_date")), "released_at": _iso(top.get("released_at")),
            "actual_start": _iso(top.get("actual_start")), "actual_finish": _iso(top.get("actual_finish")),
            "planned_qty": _r(top.get("planned_qty"), 3), "good_qty": _r(top.get("good_qty"), 3),
            "scrap_qty": _r(top.get("scrap_qty"), 3), "bom_id": top.get("bom_id"), "routing_id": top.get("routing_id"),
            "source_document_no": top.get("source_document_no"), "source_doc_row": top.get("source_doc_row"),
            "serials": sorted(serials_of.get(top["order_no"], [])),
            "tree": [{"order_no": o["order_no"], "level": o["order_level"], "item_code": o["item_code"],
                      "description": items.get(o["item_code"]), "parent_order_no": o.get("parent_order_no"),
                      "status": o["status"], "good_qty": _r(o.get("good_qty"), 3), "scrap_qty": _r(o.get("scrap_qty"), 3),
                      "bom_id": o.get("bom_id"), "lot_no": made_lot_of.get(o["order_no"]),
                      "actual_start": _iso(o.get("actual_start")), "actual_finish": _iso(o.get("actual_finish")),
                      "open_ncs": sum(1 for nc in ncs_of.get(o["order_no"], []) if nc["status"] == "Open")}
                     for o in tree],
            "ncs": sum(len(ncs_of.get(o["order_no"], [])) for o in tree), "open_ncs": open_ncs,
            "work_centres": sorted({g["work_centre_code"] for o in tree for g in logs_of.get(o["order_no"], [])}),
            "links": {"order": _link("production/order", "order", top["order_no"])}})
    osps = {}
    made = []
    for o in trace["orders"]:
        if o["order_level"] != "Machined component":
            continue
        raw = []
        for i in issues_of.get(o["order_no"], []):
            lot = lots.get(i["lot_no"]) or {}
            if _is_made(lot):
                continue
            rows = supply["by_lot"].get(i["lot_no"]) or {}
            for osp in supply["osp_by_lot"].get(i["lot_no"], []):
                entry = osps.setdefault(osp["osp_no"], {"row": osp, "lots": [], "orders": []})
                entry["lots"].append(made_lot_of.get(o["order_no"]))
                entry["orders"].append(o["order_no"])
            raw.append({"lot_no": i["lot_no"], "item_code": i.get("item_code") or lot.get("item_code"),
                        "description": items.get(i.get("item_code")), "supplier_id": lot.get("supplier_id"),
                        "supplier_name": names.get(lot.get("supplier_id")),
                        "po_nos": sorted({r["po_no"] for r in rows.get("sim_purchase_order_lines", [])}),
                        "grn_nos": sorted({r["grn_no"] for r in rows.get("sim_goods_receipts", [])}),
                        "osp_nos": sorted({r["osp_no"] for r in supply["osp_by_lot"].get(i["lot_no"], [])})})
        lot_no = made_lot_of.get(o["order_no"])
        made.append({"order_no": o["order_no"], "item_code": o["item_code"], "description": items.get(o["item_code"]),
                     "level": o["order_level"], "lot_no": lot_no, "top_order_no": o.get("top_order_no"),
                     "featured": False, "raw_lots": raw,
                     "operations": [{"log_id": g["log_id"], "op_no": _int(g["op_no"]),
                                     "work_centre_code": g["work_centre_code"], "machine_id": g.get("machine_id"),
                                     "setup_start": _iso(g.get("setup_start")), "run_end": _iso(g.get("run_end")),
                                     "input_qty": _r(g.get("input_qty"), 3), "good_qty": _r(g.get("good_qty"), 3),
                                     "scrap_qty": _r(g.get("scrap_qty"), 3), "downtime_min": _r(g.get("downtime_min"), 1)}
                                    for g in logs_of.get(o["order_no"], [])],
                     "links": {"order": _link("production/order", "order", o["order_no"]),
                               "trace": _link("production/trace", "lot", lot_no)}})
    featured = next((m for m in made if m["order_no"].endswith("-CS") and any(r["osp_nos"] for r in m["raw_lots"])), None) \
        or next((m for m in made if m["order_no"].endswith("-CS")), None) or (made[0] if made else None)
    if featured:
        featured["featured"] = True
    bought = {}
    for serial_no, rows in trace["as_built"].items():
        for b in rows:
            lot = lots.get(b["lot_no"]) or {}
            if _is_made(lot) or not b.get("lot_no"):
                continue
            part = bought.setdefault(b["lot_no"], {
                "role": b.get("role"), "item_code": b["component_item_code"],
                "description": items.get(b["component_item_code"]), "lot_no": b["lot_no"],
                "supplier_id": lot.get("supplier_id"), "supplier_name": names.get(lot.get("supplier_id")),
                "supplier_batch": lot.get("supplier_batch"), "received_at": _iso(lot.get("received_at")),
                "certificate_doc": lot.get("certificate_doc"), "serials": 0, "component_serials": [],
                "supply": _supply_rows(supply, b["lot_no"]), "links": {"supply": _link("supply/lot", "lot", b["lot_no"])}})
            part["serials"] += 1
            if b.get("component_serial"):
                part["component_serials"].append(b["component_serial"])
    outside = [{**_json(e["row"]), "vendor_name": names.get(e["row"].get("vendor_id")),
                "used_in_lots": sorted({x for x in e["lots"] if x}), "used_in_orders": sorted(set(e["orders"])),
                "links": {"supply": _link("supply/lot", "osp", e["row"]["osp_no"])}}
               for _, e in sorted(osps.items())]
    return (trees, made, featured["order_no"] if featured else None,
            sorted(bought.values(), key=lambda p: (p["role"] != "Motor", p["lot_no"])), outside)


def _checks_passed(s):
    return (s.get("run_test_result") == "Pass" and s.get("insulation_result") == "Pass"
            and s.get("final_inspection_result") in ("Pass", "Pass by concession")
            and s.get("leak_test_result") == "Pass")


def _revision(b, order_day, used_ids, production_ids=()):
    start, end = _day(b.get("effective_from")), _day(b.get("effective_to"))
    not_approved = (b.get("approval_status") or "") in NOT_APPROVED or (b.get("status") or "") in NOT_APPROVED
    if b["bom_id"] in used_ids:
        relation, note = "used", "The approved revision effective on the order date."
    elif b["bom_id"] in production_ids:
        relation, note = "production", "The revision the production order used (effective on its own order date)."
    elif not_approved:
        relation, note = "proposed", "Not approved for production (proposed), so it is never used."
    elif start and order_day and start > order_day:
        relation, note = "later", f"Starts on {_iso(start)}, after the order date."
    elif end and order_day and end < order_day:
        relation, note = "earlier", f"Ended on {_iso(end)}, before the order date."
    else:
        relation, note = "other", "Not the revision of this order."
    return {"bom_id": b["bom_id"], "bom_type": b.get("bom_type"), "revision": b.get("revision"),
            "effective_from": _iso(start), "effective_to": _iso(end), "status": b.get("status"),
            "approval_status": b.get("approval_status"), "approved_by": b.get("approved_by"),
            "approved_at": _iso(b.get("approved_at")), "used": relation in ("used", "production"),
            "relation": relation, "note": note}


def _bom(data, c, order_day, production_ids):
    out = {"available": "sim_bom_headers" in data["found"], "mbom": None, "ebom": None, "other_revisions": [],
           "production_boms": []}
    if not out["available"]:
        return out
    used = {c.get("bom_revision"), c.get("ebom_revision")} - {None}
    for b in _rows(BOMS_OF_SQL, (c["product_code"],)):
        rev = _revision(b, order_day, used)
        if b["bom_id"] == c.get("bom_revision"):
            out["mbom"] = rev
        elif b["bom_id"] == c.get("ebom_revision"):
            out["ebom"] = rev
        else:
            out["other_revisions"].append(rev)
    if production_ids:
        out["production_boms"] = [_revision(b, order_day, set(), set(production_ids))
                                  for b in _rows_in(BOMS_IN_SQL, sorted(production_ids))]
    return out


def _margin_line(m, sale):
    if not m:
        return None
    problems = _margin_problems(m, sale)
    return {"qty": _r(m["qty"], 3), "serial_units": _int(m["serial_units"]), "no_serial_units": _int(m["no_serial_units"]),
            "revenue_inr": _r(m["revenue_inr"]), "covered_revenue_inr": _r(m["covered_revenue_inr"]),
            "simulated_cost_inr": _r(m["simulated_cost_inr"]), "calibration_factor": _r(m["calibration_factor"], 6),
            "calibrated_cost_inr": _r(m["calibrated_cost_inr"]), "margin_inr": _r(m["margin_inr"]),
            "margin_pct": _r(m["margin_pct"]), "simulated_margin_inr": _r(m["simulated_margin_inr"]),
            "simulated_margin_pct": _r(m["simulated_margin_pct"]), "cost_coverage_pct": _r(m["cost_coverage_pct"]),
            "credit_notes_inr": _r(m["credit_notes_inr"]), "math_ok": not problems, "problems": problems}


def _margin(data, product, sales):
    rows = [(data["margin"].get(int(s["invoice_line_id"])), s) for s in sales]
    rows = [(m, s) for m, s in rows if m]
    if not rows:
        return None
    total = lambda col: sum(_num(m[col]) for m, _ in rows)      # noqa: E731
    covered, sim, cal = total("covered_revenue_inr"), total("simulated_cost_inr"), total("calibrated_cost_inr")
    factors = sorted({round(float(m["calibration_factor"]), 6) for m, _ in rows if m.get("calibration_factor") is not None})
    problems = sorted({p for m, s in rows for p in _margin_problems(m, s)})
    factor = factors[0] if len(factors) == 1 else None
    calib = data["calib"].get(product)
    math = (f"Revenue {total('revenue_inr'):,.2f} INR (REAL); covered {covered:,.2f} INR; simulated cost {sim:,.2f} INR"
            + (f" x factor {factor:g}" if factor is not None else "") + f" = calibrated cost {cal:,.2f} INR; margin "
            f"{covered - cal:,.2f} INR ({_pct(covered - cal, covered)} %); uncalibrated margin {covered - sim:,.2f} INR.")
    units = total("qty")
    return {"lines": len(rows), "qty": _r(units, 3), "serial_units": int(total("serial_units")),
            "no_serial_units": int(total("no_serial_units")), "revenue_inr": _r(total("revenue_inr")),
            "covered_revenue_inr": _r(covered), "simulated_cost_inr": _r(sim), "calibration_factor": factor,
            "calibrated_cost_inr": _r(cal), "margin_inr": _r(covered - cal), "margin_pct": _pct(covered - cal, covered),
            "simulated_margin_inr": _r(covered - sim), "simulated_margin_pct": _pct(covered - sim, covered),
            "cost_coverage_pct": _pct(total("serial_units"), units), "credit_notes_inr": _r(total("credit_notes_inr")),
            "math_ok": not problems, "problems": problems, "math": math,
            "calibration": _calibration_row(calib) if calib else None}


def _capacity_cells(data, trace):
    """The capacity plan of the work centres and months this order's production used."""
    used = defaultdict(int)
    for g in trace["logs"]:
        start = g.get("setup_start")
        if start and g.get("work_centre_code"):
            used[(g["work_centre_code"], start.strftime("%Y-%m"))] += 1
    out = []
    for c in data["capacity"]:
        n = used.get((c["work_centre_code"], c["month"]))
        if n:
            out.append({"work_centre_code": c["work_centre_code"], "month": c["month"],
                        "available_hours": _r(c["available_hours"]), "planned_load_hours": _r(c["planned_load_hours"]),
                        "actual_load_hours": _r(c["actual_load_hours"]), "utilisation_pct": _r(c["utilisation_pct"]),
                        "actual_utilisation_pct": _r(c["actual_utilisation_pct"]),
                        "over_capacity": c["over_capacity"] == "Y", "operations": _int(c["operations"]),
                        "this_order_operations": n})
    return out


def _maintenance_hits(data, trace):
    out = []
    for w in data["mwos"]:
        if not w["work_centre_code"]:
            continue
        hits = sum(1 for g in trace["logs"] if g["work_centre_code"] == w["work_centre_code"] and g.get("setup_start")
                   and w["started_at"] <= g["setup_start"] < w["affected_window_end"])
        if hits:
            out.append({"wo_no": w["wo_no"], "machine_id": w["machine_id"], "machine_name": w["machine_name"],
                        "work_centre_code": w["work_centre_code"], "fault": w["fault"], "action": w["action"],
                        "started_at": _iso(w["started_at"]), "finished_at": _iso(w["finished_at"]),
                        "downtime_min": _int(w["downtime_min"]), "spare_parts_cost_inr": _r(w["spare_parts_cost_inr"]),
                        "this_order_operations": hits})
    return out


# ---------- one order: the chain for a timeline ----------

def _step(data, no, record_ids, at, gate_ok, check, at_end=None):
    h = next((x for x in data["handoffs"] if int(x["step_no"]) == no), None) or {}
    return {"step_no": no, "step_name": h.get("step_name"), "from_role": h.get("from_role"),
            "to_role": h.get("to_role"), "role": h.get("to_role"), "role_code": data["role_code"].get(h.get("to_role")),
            "record_ids": [str(x) for x in record_ids if x not in (None, "")], "at": _iso(at), "at_end": _iso(at_end),
            "gate": h.get("gate"), "gate_ok": gate_ok, "check": check, "data_basis": h.get("data_basis"),
            "real": "Real" in str(h.get("data_basis") or "")}


def _min(values):
    values = [v for v in values if v]
    return min(values) if values else None


def _max(values):
    values = [v for v in values if v]
    return max(values) if values else None


def _chain(data, v, trace, serial_rows, allocs):
    c, so_row = v["_config"], v["order"]
    steps = [_step(data, 1, [f"SO {so_row['so_number']} (FY {so_row['so_financial_year']}) line "
                             f"{so_row['sales_order_line_id']}"], so_row["order_date"],
                   c.get("gate_status") == PASSED, c.get("gate_note"))]
    mbom = v["bom"]["mbom"]
    if mbom:
        approved = (mbom["approval_status"] == "Approved" and mbom["approved_at"] is not None
                    and (mbom["effective_from"] is None or mbom["approved_at"] <= mbom["effective_from"]))
        check = (f"{mbom['bom_id']} {mbom['approval_status']} by {mbom['approved_by']} on {mbom['approved_at']}, "
                 f"effective {mbom['effective_from']} - {mbom['effective_to'] or 'open'}")
    else:
        approved = c.get("gate_status") == PASSED if c.get("bom_revision") else False
        check = "The BOM headers are not there; the configuration's gate is shown." if c.get("bom_revision") else \
            "No approved MBOM revision is effective on the order date."
    steps.append(_step(data, 2, [c.get("ebom_revision"), c.get("bom_revision")], c.get("bom_approved_at"),
                       approved, check))
    trees, cells = v["production"]["orders"], v["capacity"]
    if trees:
        over = [f"{x['work_centre_code']} {x['month']}" for x in cells if x["over_capacity"]]
        steps.append(_step(data, 3, [t["order_no"] for t in trees] + [f"{x['work_centre_code']} {x['month']}" for x in cells],
                           _min(_day(o.get("released_at")) for o in trace["orders"]), not over,
                           (f"{len(cells)} work-centre months, highest {max(x['utilisation_pct'] or 0 for x in cells):.1f} "
                            f"% planned" if cells else "No operation found") + (f"; over capacity: {', '.join(over)}"
                                                                               if over else "; none over capacity")))
        motor = next((p for p in v["bought_parts"] if p["supply"] and p["supply"]["purchase_order_lines"]), None)
        po_ids = [f"{p['po_no']}/{p['line_no']}" for p in (motor["supply"]["purchase_order_lines"] if motor else [])]
        bad = [b["bom_id"] for b in v["bom"]["production_boms"] if b["approval_status"] in NOT_APPROVED
               or b["status"] in NOT_APPROVED]
        machined = [m["order_no"] for m in v["made_parts"]]
        po_day = _min(_day(_plain(p["order_date"])) for p in (motor["supply"]["purchase_order_lines"] if motor else []))
        steps.append(_step(data, 4, po_ids + [o["osp_no"] for o in v["outside_processing"]] + machined,
                           po_day or _min(_day(o.get("released_at")) for o in trace["orders"]),
                           (not bad) if v["bom"]["production_boms"] else None,
                           ("Production orders on approved BOM revisions" if not bad else f"Not approved: {', '.join(bad)}")
                           if v["bom"]["production_boms"] else "The BOM revisions of the orders could not be checked."))
        grns = [g for p in v["bought_parts"] if p["supply"] for g in p["supply"]["goods_receipts"]]
        iqcs = [i for p in v["bought_parts"] if p["supply"] for i in p["supply"]["incoming_inspections"]]
        steps.append(_step(data, 5, [g["grn_no"] for g in grns] + [i["inspection_no"] for i in iqcs],
                           _min(_plain(g.get("received_at")) for g in grns),
                           all(str(i.get("result") or "").startswith("Accepted") for i in iqcs) if iqcs else None,
                           f"{len(iqcs)} incoming inspections of the bought parts: "
                           + (", ".join(sorted({str(i.get('result')) for i in iqcs})) if iqcs else
                              "no supply records (python ml/supply_demo.py)")))
        open_ncs = [n for t in trees for n in t["open_ncs"]]
        not_closed = [o["order_no"] for o in trace["orders"] if o["status"] not in CLOSED_ORDER]
        steps.append(_step(data, 6, [o["order_no"] for o in trace["orders"]],
                           _min(o.get("actual_start") for o in trace["orders"]), not open_ncs and not not_closed,
                           f"{len(trace['orders'])} production orders, {len(not_closed)} not closed, "
                           f"{len(open_ncs)} open NCs", _max(o.get("actual_finish") for o in trace["orders"])))
    else:
        for no in (3, 4, 5, 6):
            steps.append(_step(data, no, [], None, None, trace["note"] or "No production record for this order."))
    built = trace["as_built"]
    if serial_rows and trace["available"]:
        pending = sorted({b["deviation_no"] for rows in built.values() for b in rows if b.get("deviation_no")
                          and (trace["deviation"].get(b["deviation_no"]) or {}).get("status") != "Approved"})
        missing = [s["serial_no"] for s in serial_rows if not built.get(s["serial_no"])]
        first = built.get(serial_rows[0]["serial_no"], [])
        steps.append(_step(data, 7, [b["lot_no"] for b in first], _min(s.get("assembled_at") for s in serial_rows),
                           not pending and not missing,
                           f"{sum(len(r) for r in built.values())} as-built lines for {len(built)} pumps; deviations "
                           f"not approved: {', '.join(pending) or 'none'}"
                           + (f"; no as-built record: {', '.join(missing)}" if missing else "")))
    else:
        steps.append(_step(data, 7, [], None, None, trace["note"] or "No serial on this order."))
    if serial_rows:
        not_released = [s["serial_no"] for s in serial_rows if s["status"] != RELEASED]
        steps.append(_step(data, 8, [s["serial_no"] for s in serial_rows], _max(s.get("released_at") for s in serial_rows),
                           not not_released, f"{len(serial_rows) - len(not_released)} of {len(serial_rows)} pumps Released"))
        steps.append(_step(data, 9, sorted({s["finished_lot_no"] for s in serial_rows})
                           + sorted({f"warehouse {s['location_code']}" for s in serial_rows if s.get("location_code")}),
                           _max(s.get("released_at") for s in serial_rows), not not_released,
                           "Only Released serials are stock that can be sold"))
    else:
        steps.append(_step(data, 8, [], None, None, "No serial on this order."))
        steps.append(_step(data, 9, [], None, None, "No serial on this order."))
    if allocs:
        status = {s["serial_no"]: s for s in serial_rows}
        bad = []
        for a in allocs:
            s = status.get(a.get("serial_no"))
            if a.get("serial_no") and s and (s["status"] != RELEASED or not s.get("released_at")
                                             or _day(s["released_at"]) > _day(a["invoice_date"])
                                             or s["released_at"] > a["allocated_at"]):
                bad.append(a["serial_no"])
        no_serial = sum(_num(a["qty"]) for a in allocs if not a.get("serial_no"))
        steps.append(_step(data, 10, [a["allocation_id"] for a in allocs], _min(a.get("allocated_at") for a in allocs),
                           not bad, f"{len(allocs) - sum(1 for a in allocs if not a.get('serial_no'))} serials first "
                                    f"released first allocated; {no_serial:g} units from older stock (no serial)"
                           + (f"; breaking the rule: {', '.join(bad)}" if bad else "")))
    else:
        steps.append(_step(data, 10, [], None, None, "Not invoiced yet: nothing allocated."))
    ships = v["shipments"]
    if ships:
        units = {s["shipment_no"]: s["total_units"] for s in ships}
        rows = [data["shipment"][s["shipment_no"]] for s in ships]
        problems = sorted({p for r in rows for p in _shipment_problems(r, None)})
        transit = any(s["status"] != DELIVERED for s in ships)
        on_time = [s["on_time_for_this_line"] for s in ships if s["on_time_for_this_line"] is not None]
        steps.append(_step(data, 11, [x for s in ships for x in (s["shipment_no"], s["packing_list_doc"],
                                                                 s["delivery_proof_doc"])],
                           _min(_plain(s["shipped_at"]) for s in ships), None if transit and not problems else not problems,
                           ("In transit at the stock date" if transit else
                            ("On time" if on_time and all(on_time) else "Late" if on_time else "Delivered"))
                           + f" against the real promised date {v['order']['promised_date']}"
                           + (f"; {', '.join(problems)}" if problems else "") + f" ({sum(units.values()):g} units)",
                           _max(_plain(s["delivered_at"]) for s in ships)))
    else:
        steps.append(_step(data, 11, [], None, None, "Not invoiced yet: nothing shipped."))
    lines = v["invoice_lines"]
    if lines:
        over = (v["order"]["invoiced_qty"] or 0) > (v["order"]["ordered_qty"] or 0) + EPS
        ok_math = v["margin"]["math_ok"] if v["margin"] else None
        steps.append(_step(data, 12, [f"{x['invoice_number']} line {x['invoice_line_id']}" for x in lines],
                           _min(_plain(x["invoice_date"]) for x in lines), (not over) and ok_math is not False,
                           f"Invoiced {v['order']['invoiced_qty'] or 0:g} of {v['order']['ordered_qty'] or 0:g} ordered; "
                           + (v["margin"]["math"] if v["margin"] else "no margin row")))
    else:
        steps.append(_step(data, 12, [], None, None, "Not invoiced yet."))
    returns = v["returns"]
    if returns or v["credit_notes"]:
        shipped = sum(x["qty"] or 0 for x in lines)
        returned = sum(_num(r["qty"]) for r in returns)
        steps.append(_step(data, 13, sorted({r["note_number"] for r in returns}) + [r["return_id"] for r in returns],
                           _min(_plain(r["note_date"]) for r in returns), returned <= shipped + EPS,
                           f"{returned:g} units credited of {shipped:g} shipped; kinds: "
                           + ", ".join(sorted({r["kind"] for r in returns}))))
    else:
        steps.append(_step(data, 13, [], None, None, "No credit note on this order."))
    mwos = v["maintenance"]
    steps.append(_step(data, 14, [w["wo_no"] for w in mwos], _min(_plain(w["started_at"]) for w in mwos),
                       all(w["finished_at"] and w["finished_at"] > w["started_at"] for w in mwos) if mwos else None,
                       f"{len(mwos)} machine faults hit the operations of this order" if mwos else
                       "No machine fault while this order was made."))
    return steps


# ---------- /api/order-to-sale/order ----------

def _empty_order():
    return {"request": None, "candidates": [], "definitions": DEFINITIONS, "order": None, "so_line": None,
            "customer": None, "configuration": None, "bom": None, "invoice_lines": [], "allocations": [],
            "serials": [], "serials_total": 0, "serials_truncated": False, "no_serial_units": 0,
            "no_serial_note": NO_SERIAL_NOTE, "release": None, "production": {"available": False, "note": None,
                                                                              "orders": []},
            "made_parts": [], "featured_part": None, "bought_parts": [], "outside_processing": [], "capacity": [],
            "shipments": [], "credit_notes": [], "returns": [], "field_feedback": [], "margin": None,
            "maintenance": [], "chain": []}


def _pick(data, so, line, invoice, fy):
    """(sales_order_line_id or None, candidates) for the request."""
    if line:
        lid = int(line)
        if lid not in data["config"]:
            raise NotFound(NO_LINE.format(key=f"line {lid}"))
        if so and _int(data["config"][lid]["so_number"]) != int(so):
            raise NotFound(NO_LINE.format(key=f"line {lid} on SO {so}"))
        return lid, []
    if so:
        ids = [r["sales_order_line_id"] for r in data["lines"] if r["so_number"] == int(so)
               and (not fy or r["so_financial_year"] == fy)]
        key = f"on SO {so}" + (f" (FY {fy})" if fy else "")
    else:
        if NUMBER.fullmatch(invoice):
            ids = [data["line_of_sale"][int(invoice)]] if int(invoice) in data["line_of_sale"] else []
        else:
            ids = list(dict.fromkeys(data["line_of_sale"][int(s["invoice_line_id"])] for s in data["sales"]
                                     if s["invoice_number"].upper() == invoice
                                     and int(s["invoice_line_id"]) in data["line_of_sale"]))
        key = f"for invoice {invoice}"
    if not ids:
        raise NotFound(NO_LINE.format(key=key))
    if len(ids) == 1:
        return ids[0], []
    return None, [_public(data["line_row"][i]) for i in ids[:CANDIDATE_LIMIT]]


def order(so="", line="", invoice="", fy=""):
    """The /api/order-to-sale/order reply (see the module text)."""
    so, line, fy = (so or "").strip(), (line or "").strip(), (fy or "").strip()
    invoice = (invoice or "").strip().upper()
    for value in (so, line):
        if value and not NUMBER.fullmatch(value):
            raise BadRequest(BAD_ORDER)
    if fy and not FY.fullmatch(fy):
        raise BadRequest(BAD_FY)
    if invoice and not INVOICE_NO.fullmatch(invoice):
        raise BadRequest(BAD_ORDER)
    if not (so or line or invoice):
        raise BadRequest(BAD_ORDER)
    data = _data()
    reply = {**_base(data), **_empty_order(), "request": {"so": so, "line": line, "invoice": invoice, "fy": fy}}
    if not data["ready"]:
        return reply
    lid, candidates = _pick(data, so, line, invoice, fy)
    if lid is None:
        return {**reply, "candidates": candidates}
    return {**reply, **_cached(("order", lid), lambda: _order_view(data, lid))}


def _order_view(data, lid):
    c = data["config"][lid]
    so = data["so_line"].get(lid) or {}
    row = data["line_row"][lid]
    sales = data["sales_of_line"].get(lid, [])
    sale_ids = [int(s["invoice_line_id"]) for s in sales]
    allocs = _rows_in(ALLOCS_SQL, sale_ids) if sale_ids else []
    serial_nos = [a["serial_no"] for a in allocs if a.get("serial_no")]
    shown_nos = serial_nos[:SERIAL_LIMIT]
    serial_rows = []
    if shown_nos and "sim_serials" in data["found"]:
        got = {s["serial_no"]: s for s in _rows_in(SERIALS_SQL, shown_nos)}
        serial_rows = [got[n] for n in shown_nos if n in got]
    trace = _trace(data, serial_rows)
    trace["serial_order"] = {s["serial_no"]: s["order_no"] for s in serial_rows}
    supply = _supply() if trace["available"] else {"available": False, "by_lot": {}, "osp_by_lot": {}, "names": {}}
    trees, made, featured, bought, outside = _links(data, trace, supply)
    order_day = _day(so.get("order_date")) or _day(c.get("order_date"))
    production_ids = {o["bom_id"] for o in trace["orders"] if o.get("bom_id")}
    alloc_of = {a["serial_no"]: a for a in allocs if a.get("serial_no")}
    serials = []
    for s in serial_rows:
        built = trace["as_built"].get(s["serial_no"], [])
        a = alloc_of.get(s["serial_no"]) or {}
        motor = next((b for b in built if b.get("role") == "Motor"), None)
        head = next((b for b in built if b.get("role") == "Pump head"), None)
        serials.append({
            "serial_no": s["serial_no"], "order_no": s["order_no"], "finished_lot_no": s["finished_lot_no"],
            "item_code": s["item_code"], "status": s["status"], "assembled_at": _iso(s.get("assembled_at")),
            "released_at": _iso(s.get("released_at")), "location_code": s.get("location_code"),
            "release_note": s.get("release_note"), "checks_passed": _checks_passed(s),
            "allocation_id": a.get("allocation_id"), "invoice_line_id": _int(a.get("invoice_line_id")),
            "invoice_number": a.get("invoice_number"), "shipment_no": a.get("shipment_no"),
            "allocated_at": _iso(a.get("allocated_at")), "pump_head_lot_no": head["lot_no"] if head else None,
            "motor_lot_no": motor["lot_no"] if motor else None,
            "motor_serial": motor.get("component_serial") if motor else None,
            "as_built": [{"line": _int(b["line"]), "role": b.get("role"), "component_item_code": b["component_item_code"],
                          "description": trace["items"].get(b["component_item_code"]), "lot_no": b["lot_no"],
                          "qty": _r(b.get("qty"), 4), "uom": b.get("uom"), "component_serial": b.get("component_serial"),
                          "deviation_no": b.get("deviation_no"),
                          "deviation_status": (trace["deviation"].get(b.get("deviation_no")) or {}).get("status")}
                         for b in built],
            "links": {"serial": _link("production/serial", "serial", s["serial_no"]),
                      "order": _link("production/order", "order", s["order_no"]),
                      "finished_lot": _link("production/trace", "lot", s["finished_lot_no"])}})
    statuses = [s["status"] for s in serial_rows]
    ships = []
    promised = _day(so.get("delivery_date")) or _day(c.get("promised_date"))
    for number in dict.fromkeys(s["invoice_number"] for s in sales):
        sh = data["shipment_of_invoice"].get(number)
        if not sh:
            continue
        delivered = _day(sh.get("delivered_at"))
        ships.append({**_json(sh), "invoiced_by_promised": _yes(sh.get("invoiced_by_promised")),
                      "on_time": _yes(sh.get("on_time")), "invoice_lines": _int(sh["invoice_lines"]),
                      "serial_units": _int(sh["serial_units"]), "no_serial_units": _int(sh["no_serial_units"]),
                      "total_units": _int(sh["total_units"]), "days_late": _int(sh.get("days_late")),
                      "line_promised_date": _iso(promised),
                      "on_time_for_this_line": (delivered <= promised) if delivered and promised else None})
    returns = [r for i in sale_ids for r in data["returns_of_line"].get(i, [])]
    note_ids = sorted({int(r["credit_note_line_id"]) for r in returns})
    credit_notes = [{"real": True, "invoice_line_id": i, "note_number": n.get("note_number"),
                     "note_date": _iso(n.get("note_date") or n.get("invoice_date")),
                     "original_invoice_number": n.get("original_invoice_number") or n.get("invoice_number"),
                     "qty": _r(n.get("net_quantity"), 3), "value_inr": _r(n.get("net_taxable_value")),
                     "reason": n.get("issue_reason")} for i in note_ids for n in [data["note"].get(i)] if n]
    view = {
        "order": _public(row),
        "so_line": {"real": True, "sales_order_line_id": lid, "so_number": _int(so.get("so_number")),
                    "so_financial_year": c.get("so_financial_year"), "order_date": _iso(order_day),
                    "promised_date": _iso(promised), "customer_ref_no": so.get("customer_ref_no"),
                    "product_code": so.get("product_code") or c["product_code"],
                    "description": so.get("item_description") or so.get("product_description"),
                    "quantity": _r(so.get("quantity"), 3), "unit_price_inr": _r(so.get("unit_price")),
                    "discount_pct": _r(so.get("discount_pct")), "total_amount_inr": _r(so.get("total_amount")),
                    "status": so.get("status")} if so else None,
        "customer": _customer(data, so.get("customer_id", c.get("customer_id"))),
        "configuration": {**_json(c, drop=("so_number", "so_financial_year", "order_date", "promised_date",
                                           "customer_id", "product_code", "so_line_status", "ordered_qty")),
                          "power_kw": _r(c.get("power_kw"), 3), "gate_ok": c.get("gate_status") == PASSED},
        "bom": _bom(data, c, order_day, production_ids),
        "invoice_lines": [{"real": True, "invoice_line_id": int(s["invoice_line_id"]),
                           "invoice_number": s["invoice_number"], "invoice_date": _iso(s["invoice_date"]),
                           "so_number": _int(s["so_number"]), "so_date": _iso(s["so_date"]),
                           "qty": _r(s["net_quantity"], 3), "revenue_inr": _r(s["net_taxable_value"]),
                           "sale_type": s.get("sale_type"),
                           "shipment_no": (data["shipment_of_invoice"].get(s["invoice_number"]) or {}).get("shipment_no"),
                           "margin": _margin_line(data["margin"].get(int(s["invoice_line_id"])), s)} for s in sales],
        "allocations": [_json(a, drop=("so_number", "so_date", "customer_id", "product_code")) for a in allocs],
        "serials": serials, "serials_total": len(serial_nos), "serials_truncated": len(serial_nos) > len(shown_nos),
        "no_serial_units": _r(sum(_num(a["qty"]) for a in allocs if not a.get("serial_no")), 3),
        "release": {"serials": len(statuses), "released": statuses.count(RELEASED), "held": statuses.count(HELD),
                    "scrapped": statuses.count(SCRAPPED),
                    "all_released": (statuses.count(RELEASED) == len(statuses)) if statuses else None},
        "production": {"available": trace["available"], "note": trace["note"], "orders": trees},
        "made_parts": made, "featured_part": featured, "bought_parts": bought, "outside_processing": outside,
        "capacity": _capacity_cells(data, trace), "shipments": ships, "credit_notes": credit_notes,
        "returns": [_json(r) for r in returns],
        "field_feedback": [_json(f) for r in returns for f in data["feedback_of"].get(r["return_id"], [])],
        "margin": _margin(data, c["product_code"], sales),
        "maintenance": _maintenance_hits(data, trace),
    }
    view["_config"] = c
    view["chain"] = _chain(data, view, trace, serial_rows, allocs)
    view.pop("_config")
    return view


# ---------- /api/order-to-sale/example ----------

def _pick_example(data):
    """The example's invoice line: the first delivered FG00849 line whose units all have serials, whose pump's tree
    has a bought motor lot with supply records and a raw lot with outside processing (else the first complete one)."""
    candidates = []
    for s in sorted(data["sales"], key=lambda x: (_day(x["invoice_date"]), int(x["invoice_line_id"]))):
        m = data["margin"].get(int(s["invoice_line_id"]))
        ship = data["shipment_of_invoice"].get(s["invoice_number"])
        lid = data["line_of_sale"].get(int(s["invoice_line_id"]))
        if (s["product_code"] == EXAMPLE_PRODUCT and m and int(_num(m["serial_units"])) > 0
                and int(_num(m["no_serial_units"])) == 0 and ship and ship["status"] == DELIVERED and lid is not None):
            candidates.append((s, lid))
    fallback = None
    for s, lid in candidates[:EXAMPLE_TRIES]:
        allocs = _rows_in(ALLOCS_SQL, [int(s["invoice_line_id"])])
        first = next((a["serial_no"] for a in allocs if a.get("serial_no")), None)
        if not first or "sim_serials" not in data["found"]:
            continue
        serial_rows = _rows_in(SERIALS_SQL, [first])
        trace = _trace(data, serial_rows)
        if not trace["available"] or not trace["as_built"]:
            continue
        trace["serial_order"] = {r["serial_no"]: r["order_no"] for r in serial_rows}
        _, _, _, bought, outside = _links(data, trace, _supply())
        motor = any(p["role"] == "Motor" and p["supply"] and any(r.get("po_kind") in (None, "Material")
                                                                for r in p["supply"]["purchase_order_lines"])
                    for p in bought)
        found = {"invoice_line_id": int(s["invoice_line_id"]), "sales_order_line_id": lid,
                 "has_motor_supply": motor, "has_outside_processing": bool(outside)}
        if motor and outside:
            return found
        fallback = fallback or found
    return fallback


def example():
    """The /api/order-to-sale/example reply (see the module text)."""
    data = _data()
    rule = ("The first delivered invoice line of FG00849 whose units all have serials, whose pump's tree has a bought "
            "motor lot with supply records and a raw lot with an outside-processing order.")
    reply = {**_base(data), **_empty_order(), "example": {"found": False, "product_code": EXAMPLE_PRODUCT,
                                                          "invoice_line_id": None, "sales_order_line_id": None,
                                                          "has_motor_supply": False, "has_outside_processing": False,
                                                          "rule": rule}}
    if not data["ready"]:
        return reply
    pick = _cached(("example",), lambda: _pick_example(data), ok=lambda p: p is not None)
    if pick is None:
        return reply
    out = order(line=str(pick["sales_order_line_id"]))
    lines = sorted(out["invoice_lines"], key=lambda x: x["invoice_line_id"] != pick["invoice_line_id"])
    return {**out, "invoice_lines": lines, "example": {**reply["example"], **pick, "found": True}}


# ---------- /api/order-to-sale/maintenance and /capacity ----------

def maintenance(machine=""):
    """The /api/order-to-sale/maintenance reply (see the module text)."""
    machine = _code(machine, MACHINE, BAD_MACHINE)
    data = _data()
    reply = {**_base(data), "filters": {"machine": machine}, "definition": DEFINITIONS["maintenance"], "machines": [],
             "work_orders": [], "totals": None, "by_machine": []}
    if not data["ready"]:
        return reply
    reply["machines"] = [{"machine_id": k, "machine_name": v} for k, v in
                         sorted({w["machine_id"]: w["machine_name"] for w in data["mwos"]}.items())]
    rows = [w for w in data["mwos"] if not machine or w["machine_id"] == machine]
    if machine and not rows:
        raise NotFound(NO_MACHINE.format(machine=machine))
    work_orders = [{**_json(w), "downtime_min": _int(w["downtime_min"]), "affected_operations": _int(w["affected_operations"]),
                    "affected_orders": _int(w["affected_orders"]), "affected_downtime_min": _int(w["affected_downtime_min"]),
                    "fault_event_id": _int(w["fault_event_id"]), "action_event_id": _int(w.get("action_event_id")),
                    "spare_parts": _split(w.get("spare_parts_used"), ";"),
                    "affected_log_ids": _split(w.get("affected_log_ids"), ";"),
                    "in_production_routes": bool(w["work_centre_code"])} for w in rows]
    for w in work_orders:
        w.pop("spare_parts_used", None)
    by = {}
    for w in rows:
        m = by.setdefault(w["machine_id"], {"machine_id": w["machine_id"], "machine_name": w["machine_name"],
                                            "work_centre_code": w["work_centre_code"],
                                            "in_production_routes": bool(w["work_centre_code"]), "work_orders": 0,
                                            "downtime_min": 0, "spare_parts_cost_inr": 0.0, "affected_operations": 0})
        m["work_orders"] += 1
        m["downtime_min"] += int(_num(w["downtime_min"]))
        m["spare_parts_cost_inr"] = _r(m["spare_parts_cost_inr"] + _num(w["spare_parts_cost_inr"]))
        m["affected_operations"] += int(_num(w["affected_operations"]))
    return {**reply, "work_orders": work_orders, "by_machine": [by[k] for k in sorted(by)],
            "totals": {"work_orders": len(rows), "machines": len(by),
                       "on_production_machines": sum(1 for m in by.values() if m["in_production_routes"]),
                       "downtime_min": int(sum(_num(w["downtime_min"]) for w in rows)),
                       "spare_parts_cost_inr": _r(sum(_num(w["spare_parts_cost_inr"]) for w in rows)),
                       "affected_operations": int(sum(_num(w["affected_operations"]) for w in rows)),
                       "affected_orders": int(sum(_num(w["affected_orders"]) for w in rows))}}


def capacity(month="", work_centre=""):
    """The /api/order-to-sale/capacity reply (see the module text)."""
    month = (month or "").strip()
    if month and not MONTH.fullmatch(month):
        raise BadRequest(BAD_MONTH)
    work_centre = _code(work_centre, WORK_CENTRE, BAD_WORK_CENTRE)
    data = _data()
    reply = {**_base(data), "filters": {"month": month, "work_centre": work_centre},
             "definition": DEFINITIONS["capacity"], "months": [], "work_centres": [], "rows": [], "by_month": [],
             "totals": None}
    if not data["ready"]:
        return reply
    cap = data["capacity"]
    months = sorted({c["month"] for c in cap})
    centres = {c["work_centre_code"]: _r(c["hours_per_day"]) for c in cap}
    if month and month not in months:
        raise NotFound(NO_MONTH.format(month=month))
    if work_centre and work_centre not in centres:
        raise NotFound(NO_WORK_CENTRE.format(code=work_centre))
    rows = [c for c in cap if (not month or c["month"] == month) and (not work_centre or c["work_centre_code"] == work_centre)]
    out = [{**_json(c), "working_days": _int(c["working_days"]), "operations": _int(c["operations"]),
            "over_capacity": c["over_capacity"] == "Y"} for c in rows]
    by_month = []
    for m in sorted({c["month"] for c in rows}):
        cells = [c for c in rows if c["month"] == m]
        top = max(cells, key=lambda c: _num(c["utilisation_pct"]))
        by_month.append({"month": m, "operations": int(sum(_num(c["operations"]) for c in cells)),
                         "planned_load_hours": _r(sum(_num(c["planned_load_hours"]) for c in cells)),
                         "available_hours": _r(sum(_num(c["available_hours"]) for c in cells)),
                         "max_utilisation_pct": _r(top["utilisation_pct"]), "max_work_centre": top["work_centre_code"],
                         "over_capacity_centres": sorted(c["work_centre_code"] for c in cells if c["over_capacity"] == "Y")})
    top = max(rows, key=lambda c: _num(c["utilisation_pct"]), default=None)
    return {**reply, "months": months, "work_centres": [{"work_centre_code": k, "hours_per_day": v}
                                                        for k, v in sorted(centres.items())],
            "rows": out, "by_month": by_month,
            "totals": {"rows": len(rows), "over_capacity": sum(1 for c in rows if c["over_capacity"] == "Y"),
                       "highest": {"work_centre_code": top["work_centre_code"], "month": top["month"],
                                   "utilisation_pct": _r(top["utilisation_pct"]),
                                   "actual_utilisation_pct": _r(top["actual_utilisation_pct"])} if top else None}}
