"""Customer order to sale (16-Dec): read-only replies on the order-to-sale chain of the in-scope trochoid pumps of
SS Manufacturing (a generic pump maker - the sim_ rows are generated, none is real data of any company). No page or
address of its own since 18-Dec: the Product Lifecycle page (journey.py: the sales order lines) and manage.py
validate_thread (overview) use it (19-Dec: the Analytics & ML Insights page that read the overview is removed).

ml/order_to_sale_demo.py writes 11 sim_* tables into ss_gold (docs_design/order_to_sale_model.md): roles, process
handoffs, order configurations, capacity plan, serial allocations, shipments, returns / warranty, field feedback,
maintenance work orders, cost calibration and order margins. They only REFERENCE real rows by key: the sales order
lines (fact_sales_order_lines), the invoice and credit note lines (fact_invoice_lines) and the customers
(dim_customers). Revenue is REAL; the cost is SIMULATED, then CALIBRATED to 70 % of the pump's average real price (a
project assumption, OTS-13), so the calibrated margin is about 30 % by construction and never a business number.

This module only READS, with fixed SQL and driver parameters through warehouse.run_select_params as the read-only
user - no AI call, nothing written. Since 18-Dec (every sold product: ~99,000 order lines, invoice lines and margin
rows) the big tables are never read whole: MySQL works out the counts and sums (GROUP BY / COUNT / SUM, one query per
KPI family); only the small tables (roles, handoffs, capacity plan, returns, feedback, work orders, calibration, credit
notes) and the shipments' few columns the shipping rules need are read. Kept CACHE_SECONDS (clear_cache() forgets
them); no typed value reaches the SQL text.

overview(checks=False) leaves the gate checks out (every chain step's "live" is null, real_data's link counts are
null): for a caller that needs only the KPIs and the real invoiced-by-promised share.

Errors: MySQL down raises Unavailable (MYSQL_DOWN). Without the 11 tables every reply is ready false with not_ready -
never an error. Every reply says "synthetic": true.

Reply shapes (every key is always there; lists may be empty; dates 'YYYY-MM-DD', times 'YYYY-MM-DDTHH:MM:SS'; money
in INR before GST and freight):

Common: {"ready": bool, "synthetic": true, "error": str|null,
         "not_ready": null | {"text", "command", "missing_tables": [str]},
         "simulated_note": str, "real_note": str, "calibration_note": str, "stock_date": date|null}

overview(checks=True)  ->  common + {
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
"""
import datetime
import decimal
import logging
import re
import threading
import time
from collections import defaultdict

from . import production
from .rag import warehouse

log = logging.getLogger(__name__)

TABLES = ("sim_roles", "sim_process_handoffs", "sim_order_configurations", "sim_capacity_plan",
          "sim_serial_allocations", "sim_shipments", "sim_returns_warranty", "sim_field_feedback",
          "sim_maintenance_work_orders", "sim_cost_calibration", "sim_order_margins")
REAL_TABLES = ("fact_sales_order_lines", "fact_invoice_lines", "dim_products", "dim_customers")
GENERATE_COMMAND = "python ml/order_to_sale_demo.py"
COST_SHARE = 0.70                # = ml/order_to_sale_demo.COST_SHARE_OF_PRICE (OTS-13)
FACTOR_FLAG = (0.2, 5.0)         # = ml/order_to_sale_demo.FACTOR_FLAG
RELEASED, HELD, SCRAPPED = "Released", "Held", "Scrapped"
DELIVERED, IN_TRANSIT, NOT_INVOICED = "Delivered", "In transit", "Not invoiced"
PASSED, BLOCKED = "Passed", "Blocked"
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 100_000
TOL = 0.011                      # money rounding tolerance, INR
EPS = 1e-6

MYSQL_DOWN = "The order-to-sale records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated order-to-sale records have not been generated yet, so there is nothing to show. An admin "
             "makes them with: python ml/order_to_sale_demo.py (it needs the BOM demo, the production demo and the "
             "Machine Maintenance step first).")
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


_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")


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
    "maintenance": "One work order per machine fault (Machine Maintenance demo): started at the fault, finished at the "
                   "corrective action; spare parts and prices are fictional. Affected operations = production "
                   "operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product "
                  "that were released on or before the invoice date and never allocated before. Held and scrapped "
                  "pumps are never allocated.",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND (LEFT(table_name, 4) = 'sim_' OR table_name IN ('fact_sales_order_lines', 'fact_invoice_lines', "
              "'dim_products', 'dim_customers'))")
READS = {
    "roles": "SELECT role_code, role_name, owns, owned_tables, maps_from_role_texts FROM sim_roles ORDER BY role_code",
    "handoffs": ("SELECT step_no, step_name, from_role, to_role, trigger_event, input_records, output_records, gate, "
                 "gate_check, next_role, data_basis, real_data_gap FROM sim_process_handoffs ORDER BY step_no"),
    "capacity": ("SELECT work_centre_code, month, month_start, month_end, working_days, hours_per_day, available_hours, "
                 "operations, planned_load_min, planned_load_hours, actual_load_hours, utilisation_pct, "
                 "actual_utilisation_pct, over_capacity FROM sim_capacity_plan ORDER BY month, work_centre_code"),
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
    # REAL credit note lines of the returns (a few hundred)
    "notes": ("SELECT f.invoice_line_id AS invoice_line_id, f.document_type AS document_type, "
              "f.invoice_number AS invoice_number, f.note_number AS note_number, f.note_date AS note_date, "
              "f.invoice_date AS invoice_date, f.original_invoice_number AS original_invoice_number, "
              "f.customer_id AS customer_id, p.product_code AS product_code, f.net_quantity AS net_quantity, "
              "f.net_taxable_value AS net_taxable_value, f.issue_reason AS issue_reason "
              "FROM fact_invoice_lines f JOIN dim_products p ON p.product_id = f.product_id "
              "WHERE f.invoice_line_id IN (SELECT credit_note_line_id FROM sim_returns_warranty) "
              "ORDER BY f.invoice_line_id"),
}
# the shipments: only the columns of the shipping rules, with the units invoiced on each (the gate checks only)
SHIPMENT_RULES_SQL = ("SELECT s.shipment_no AS shipment_no, s.invoice_date AS invoice_date, s.shipped_at AS shipped_at, "
                  "s.delivered_at AS delivered_at, s.status AS status, s.delivery_proof_doc AS delivery_proof_doc, "
                  "s.total_units AS total_units, s.on_time AS on_time, s.invoiced_by_promised AS invoiced_by_promised, "
                  "s.days_late AS days_late, COALESCE(m.units, 0) AS units FROM sim_shipments s "
                  "LEFT JOIN (SELECT shipment_no, SUM(qty) AS units FROM sim_order_margins GROUP BY shipment_no) m "
                  "ON m.shipment_no = s.shipment_no ORDER BY s.shipment_no")
# the delivery KPIs of the shipments
SHIPMENT_SUMS_SQL = (
    "SELECT COUNT(*) AS shipments, SUM(CASE WHEN status = %s THEN 1 ELSE 0 END) AS delivered, "
    "SUM(CASE WHEN status = %s AND on_time IN ('Y', 'N') THEN 1 ELSE 0 END) AS judged, "
    "SUM(CASE WHEN status = %s AND on_time = 'Y' THEN 1 ELSE 0 END) AS on_time, "
    "SUM(CASE WHEN status = %s AND on_time = 'N' THEN 1 ELSE 0 END) AS late, "
    "SUM(CASE WHEN status = %s AND on_time = 'N' THEN days_late ELSE 0 END) AS late_days, "
    "SUM(CASE WHEN invoiced_by_promised IN ('Y', 'N') THEN 1 ELSE 0 END) AS promised, "
    "SUM(CASE WHEN invoiced_by_promised = 'Y' THEN 1 ELSE 0 END) AS by_promised FROM sim_shipments")
# ---- the sums MySQL works out (18-Dec; the big tables are never read whole)
# the configured order lines (gate passed / blocked, a passed line without a revision or the other way round)
CONFIG_SUMS_SQL = (
    "SELECT COUNT(*) AS so_lines, SUM(CASE WHEN gate_status = %s THEN 1 ELSE 0 END) AS passed, "
    "SUM(CASE WHEN (gate_status = %s AND COALESCE(bom_revision, '') = '') "
    "OR (gate_status <> %s AND COALESCE(bom_revision, '') <> '') THEN 1 ELSE 0 END) AS odd, "
    "COUNT(DISTINCT product_code) AS pumps, COUNT(DISTINCT customer_id) AS customers, "
    "(SELECT COUNT(*) FROM (SELECT DISTINCT so_number, so_financial_year FROM sim_order_configurations) d) "
    "AS sales_orders FROM sim_order_configurations")
# the order lines by their REAL status (the configuration's when the real line is not there) and order dates
STATUS_SQL = (
    "SELECT COALESCE(NULLIF(s.status, ''), NULLIF(c.so_line_status, ''), 'Unknown') AS status, COUNT(*) AS n, "
    "MIN(COALESCE(s.order_date, c.order_date)) AS first_day, MAX(COALESCE(s.order_date, c.order_date)) AS last_day "
    "FROM sim_order_configurations c LEFT JOIN fact_sales_order_lines s "
    "ON s.sales_order_line_id = c.sales_order_line_id "
    "GROUP BY COALESCE(NULLIF(s.status, ''), NULLIF(c.so_line_status, ''), 'Unknown')")
# the margin rows: their sums, the REAL revenue of the invoice lines and the rows that do not add up (the rules of
# _margin_problems, money within TOL; MySQL rounds half away from zero, inside TOL)
_TOL = "0.011"
MARGIN_SUMS_SQL = (
    "SELECT COUNT(*) AS invoice_lines, SUM(m.qty) AS units, SUM(m.serial_units) AS serial_units, "
    "SUM(m.covered_revenue_inr) AS covered, SUM(m.simulated_cost_inr) AS simulated, "
    "SUM(m.calibrated_cost_inr) AS calibrated, SUM(CASE WHEN m.no_serial_units > 0 THEN 1 ELSE 0 END) AS no_serial_lines, "
    "SUM(CASE WHEN p.product_id IS NOT NULL THEN 1 ELSE 0 END) AS sales, "
    "SUM(CASE WHEN p.product_id IS NOT NULL THEN f.net_taxable_value ELSE 0 END) AS revenue, "
    "SUM(CASE WHEN (p.product_id IS NOT NULL AND ABS(m.revenue_inr - ROUND(f.net_taxable_value, 2)) > " + _TOL + ") "
    "OR (m.qty <> 0 AND ABS(m.covered_revenue_inr - ROUND(m.revenue_inr * m.serial_units / m.qty, 2)) > " + _TOL + ") "
    "OR ABS(m.calibrated_cost_inr - CASE WHEN m.serial_units > 0 AND m.calibration_factor IS NOT NULL "
    "THEN ROUND(m.simulated_cost_inr * m.calibration_factor, 2) ELSE 0 END) > " + _TOL + " "
    "OR ABS(m.margin_inr - ROUND(m.covered_revenue_inr - m.calibrated_cost_inr, 2)) > " + _TOL + " "
    "OR m.serial_units + m.no_serial_units <> ROUND(m.qty) THEN 1 ELSE 0 END) AS bad "
    "FROM sim_order_margins m LEFT JOIN fact_invoice_lines f ON f.invoice_line_id = m.invoice_line_id "
    "LEFT JOIN dim_products p ON p.product_id = f.product_id")
# each REAL invoice line links to the first SO line of its (SO number, SO date, product); the SO lines invoiced above
# the ordered quantity
_SO_KEYS = ("SELECT s.so_number AS so_number, s.order_date AS order_date, p.product_code AS product_code, "
            "MIN(c.sales_order_line_id) AS lid FROM sim_order_configurations c "
            "JOIN fact_sales_order_lines s ON s.sales_order_line_id = c.sales_order_line_id "
            "JOIN dim_products p ON p.product_id = s.product_id GROUP BY s.so_number, s.order_date, p.product_code")
_SALES = ("SELECT f.net_quantity AS net_quantity, f.so_number AS so_number, f.so_date AS so_date, "
          "p.product_code AS product_code FROM sim_order_margins m "
          "JOIN fact_invoice_lines f ON f.invoice_line_id = m.invoice_line_id "
          "JOIN dim_products p ON p.product_id = f.product_id")
LINK_SQL = (
    "SELECT SUM(g.n) AS sales, SUM(CASE WHEN g.lid IS NULL THEN 0 ELSE g.n END) AS linked, "
    "SUM(CASE WHEN g.lid IS NOT NULL AND g.qty > s.quantity + 0.000001 THEN 1 ELSE 0 END) AS over_invoiced "
    "FROM (SELECT k.lid AS lid, COUNT(*) AS n, SUM(x.net_quantity) AS qty FROM (" + _SALES + ") x "
    "LEFT JOIN (" + _SO_KEYS + ") k ON k.so_number = x.so_number AND k.order_date = x.so_date "
    "AND k.product_code = x.product_code GROUP BY k.lid) g "
    "LEFT JOIN fact_sales_order_lines s ON s.sales_order_line_id = g.lid")
# the units invoiced per (invoice, product) of the invoices with a return
RETURNED_INVOICES_SQL = (
    "SELECT f.invoice_number AS invoice_number, p.product_code AS product_code, SUM(f.net_quantity) AS qty "
    "FROM sim_order_margins m JOIN fact_invoice_lines f ON f.invoice_line_id = m.invoice_line_id "
    "JOIN dim_products p ON p.product_id = f.product_id "
    "WHERE m.invoice_number IN (SELECT original_invoice_number FROM sim_returns_warranty) "
    "GROUP BY f.invoice_number, p.product_code")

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
     "SELECT COUNT(*) AS n FROM sim_material_issues i "
     "WHERE i.lot_no NOT IN (SELECT lot_no FROM sim_material_lots)", ()),
    ("as_built", ("sim_as_built_lines",),
     "SELECT COUNT(*) AS serials, SUM(g.n) AS n FROM (SELECT serial_no, COUNT(*) AS n FROM sim_as_built_lines "
     "GROUP BY serial_no) g", ()),
    ("deviation_status", ("sim_deviations",), "SELECT status, COUNT(*) AS n FROM sim_deviations GROUP BY status", ()),
    ("pending_on_released", ("sim_as_built_lines", "sim_deviations", "sim_serials"),
     "SELECT COUNT(*) AS n FROM sim_deviations d JOIN sim_as_built_lines a ON a.deviation_no = d.deviation_no "
     "JOIN sim_serials s ON s.serial_no = a.serial_no WHERE d.status <> 'Approved' AND s.status = %s", (RELEASED,)),
    ("bom_status", ("sim_bom_headers",),
     "SELECT bom_type, approval_status, COUNT(*) AS n FROM sim_bom_headers "
     "WHERE parent_item_code IN (SELECT product_code FROM sim_cost_calibration) GROUP BY bom_type, approval_status", ()),
    ("configs_unapproved", ("sim_bom_headers",),
     "SELECT COUNT(*) AS n FROM sim_order_configurations c LEFT JOIN sim_bom_headers b ON b.bom_id = c.bom_revision "
     "WHERE c.gate_status = %s AND (b.bom_id IS NULL OR COALESCE(b.approval_status, '') <> 'Approved')", (PASSED,)),
    ("orders_unapproved", ("sim_bom_headers", "sim_production_orders"),
     "SELECT COUNT(*) AS n FROM sim_production_orders o WHERE o.bom_id IN (SELECT b.bom_id FROM sim_bom_headers b "
     "WHERE b.approval_status IN ('Proposed', 'Draft', 'Rejected', 'Withdrawn') "
     "OR b.status IN ('Proposed', 'Draft', 'Rejected', 'Withdrawn'))", ()),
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


def _split(text, sep=","):
    return [t.strip() for t in str(text or "").split(sep) if t.strip()]


def _assumptions():
    """The generator's assumptions (OTS-01 ... OTS-13) as {id, area, statement}; [] when it cannot be imported."""
    try:
        from ml import order_to_sale_demo
    except Exception:          # noqa: BLE001 - the web app works without the ml folder
        return []
    return [{"id": a["id"], "area": a["area"], "statement": a["statement"]} for a in order_to_sale_demo.ASSUMPTIONS]


# ---------- the cached read ----------

def _one_row(sql, params=()):
    rows = _rows(sql, params)
    return rows[0] if rows else {}


def _read():
    found = tables()
    missing = [t for t in TABLES + REAL_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "found": found}
    data = {"ready": True, "missing": [], "found": found}
    names = list(READS)
    rows = production.together(
        *[lambda sql=READS[name]: _rows(sql) for name in names],
        lambda: _one_row(CONFIG_SUMS_SQL, (PASSED, PASSED, PASSED)), lambda: _rows(STATUS_SQL),
        lambda: _one_row(MARGIN_SUMS_SQL), lambda: _rows(RETURNED_INVOICES_SQL),
        lambda: _one_row(SHIPMENT_SUMS_SQL, (DELIVERED,) * 5))
    data.update(zip(names + ["config_sums", "status_sums", "margin_sums", "returned_invoices", "shipment_sums"],
                    rows))
    _index(data)
    return data


def _data():
    """The cached read (Unavailable when MySQL is down)."""
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _links():
    """{"sales", "linked", "over_invoiced"} - the REAL invoice lines linked to an SO line (kept a while)."""
    return _cached(("links",), lambda: _one_row(LINK_SQL))


def _shipment_rows():
    """The shipments with the columns of the shipping rules (the gate checks; kept a while)."""
    return _cached(("shipment_rules",), lambda: _rows(SHIPMENT_RULES_SQL))


def _index(data):
    data["role_code"] = {r["role_name"]: r["role_code"] for r in data["roles"]}
    data["note"] = {int(n["invoice_line_id"]): n for n in data["notes"]}
    data["feedback_of"] = defaultdict(list)
    for f in data["feedback"]:
        data["feedback_of"][f["return_id"]].append(f)
    data["calib"] = {c["product_code"]: c for c in data["calibration"]}
    data["stock_date"] = max((_day(c["calibrated_on"]) for c in data["calibration"] if _day(c["calibrated_on"])),
                             default=None)


def _base(data):
    ready = bool(data and data["ready"])
    return {"ready": ready, "synthetic": True, "error": None, "simulated_note": SIMULATED_NOTE, "real_note": REAL_NOTE,
            "calibration_note": CALIBRATION_NOTE,
            "stock_date": _iso(data.get("stock_date")) if ready else None,
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(TABLES)}}


# ---------- overview() ----------

def _sql_checks(data):
    """{key: rows | None (table missing or the check refused)} of SQL_CHECKS, kept like the other reads."""
    def make():
        keys = [key for key, _needs, _sql, _params in SQL_CHECKS]
        rows = production.together(*[
            (lambda sql=sql, params=params: _rows(sql, params, optional=True))
            if all(t in data["found"] for t in needs) else (lambda: None)
            for _key, needs, sql, params in SQL_CHECKS])
        return dict(zip(keys, rows))
    return _cached(("checks",), make)


def _by_key(rows, key="status"):
    return {str(r[key]): int(_num(r["n"])) for r in rows or []}


def _one(rows, column="n"):
    return int(_num(rows[0].get(column))) if rows else None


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


def _live(data, sql, links):
    """{step_no: {"label", "counts", "ok", "detail"}} - the live count / gate check of each handoff."""
    live = {}
    cs = data["config_sums"]
    configs, passed, odd = (int(_num(cs.get(k))) for k in ("so_lines", "passed", "odd"))
    live[1] = {"label": "Configuration gate", "counts": {"so_lines": configs, "passed": passed,
                                                           "blocked": configs - passed, "inconsistent": odd},
               "ok": odd == 0, "detail": f"{passed:,} of {configs:,} pump order lines passed (an approved MBOM is "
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
    bad_ship = sum(1 for s in _shipment_rows() if _shipment_problems(s, _num(s["units"])))
    ss = data["shipment_sums"]
    ships, delivered, judged, on_time = (int(_num(ss.get(k))) for k in ("shipments", "delivered", "judged", "on_time"))
    live[11] = {"label": "Shipment and delivery",
                "counts": {"shipments": ships, "delivered": delivered, "in_transit": ships - delivered,
                           "on_time": on_time, "late": judged - on_time, "on_time_pct": _pct(on_time, judged),
                           "shipments_breaking_a_rule": bad_ship},
                "ok": bad_ship == 0,
                "detail": f"{_pct(on_time, judged)} % delivered by the real promised date (simulated delivery); "
                          f"{bad_ship} shipments break the shipping rules."}
    sales = int(_num(data["margin_sums"].get("sales")))
    linked, over = int(_num(links.get("linked"))), int(_num(links.get("over_invoiced")))
    bad_margin = int(_num(data["margin_sums"].get("bad")))
    live[12] = {"label": "Customer invoice and margin",
                "counts": {"invoice_lines": sales, "linked_to_so_line": linked, "so_lines_over_invoiced": over,
                           "margin_rows_not_adding_up": bad_margin},
                "ok": linked == sales and over == 0 and bad_margin == 0,
                "detail": f"{linked:,} of {sales:,} real invoice lines link to one SO line; {over} SO lines invoiced "
                          f"above the ordered quantity; {bad_margin} margin rows do not add up."}
    returns = data["returns"]
    shipped_of = defaultdict(float)
    for s in data["returned_invoices"]:
        shipped_of[(s["invoice_number"], s["product_code"])] += _num(s["qty"])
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
    cs, ms, ss = data["config_sums"], data["margin_sums"], data["shipment_sums"]
    configs, passed = int(_num(cs.get("so_lines"))), int(_num(cs.get("passed")))
    by_status = {str(r["status"]): int(_num(r["n"])) for r in data["status_sums"]}
    days = [_day(r[k]) for r in data["status_sums"] for k in ("first_day", "last_day") if _day(r[k])]
    units = _num(ms.get("units"))
    serial_units = _num(ms.get("serial_units"))
    ships, delivered, judged, on_time, late, promised = (
        int(_num(ss.get(k))) for k in ("shipments", "delivered", "judged", "on_time", "late", "promised"))
    revenue = _num(ms.get("revenue"))
    covered = _num(ms.get("covered"))
    sim = _num(ms.get("simulated"))
    cal = _num(ms.get("calibrated"))
    returns = data["returns"]
    kinds = defaultdict(float)
    for r in returns:
        kinds[r["kind"]] += _num(r["qty"])
    mwos = data["mwos"]
    cap = data["capacity"]
    top = max(cap, key=lambda c: _num(c["utilisation_pct"]), default=None)
    return {
        "orders": {"so_lines": configs, "sales_orders": int(_num(cs.get("sales_orders"))),
                   "by_status": dict(sorted(by_status.items())), "pumps": int(_num(cs.get("pumps"))),
                   "customers": int(_num(cs.get("customers"))),
                   "first_order_date": _iso(min(days, default=None)), "last_order_date": _iso(max(days, default=None)),
                   "gate_passed": passed, "gate_blocked": configs - passed},
        "invoicing": {"invoice_lines": int(_num(ms.get("invoice_lines"))), "invoices": ships,
                      "units": _r(units, 3), "serial_units": int(serial_units),
                      "no_serial_units": _r(units - serial_units, 3), "serial_share_pct": _pct(serial_units, units),
                      "lines_with_no_serial_units": int(_num(ms.get("no_serial_lines")))},
        "delivery": {"shipments": ships, "delivered": delivered, "in_transit": ships - delivered,
                     "on_time": on_time, "late": late, "on_time_pct": _pct(on_time, judged),
                     "invoiced_by_promised_pct": _pct(int(_num(ss.get("by_promised"))), promised),
                     "avg_days_late": _r(_num(ss.get("late_days")) / late, 1) if late else None},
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


def overview(checks=True):
    """The overview reply (see the module text). checks=False: no gate checks (chain "live" null) - only the
    KPIs."""
    data = _data()
    reply = {**_base(data), "roles": [], "chain": [], "kpis": None, "calibration": None, "real_data": None,
             "real_data_gaps": [], "notes": [], "assumptions": _assumptions(), "definitions": DEFINITIONS}
    if not data["ready"]:
        return reply
    live = _live(data, _sql_checks(data), _links()) if checks else {}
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
    with_original = len({r["credit_note_line_id"] for r in data["returns"] if r.get("original_invoice_line_id")})
    real = {"real": True, "sale_lines": int(_num(data["margin_sums"].get("sales"))),
            "linked_to_so_line": live[12]["counts"]["linked_to_so_line"] if checks else None,
            "so_lines_over_invoiced": live[12]["counts"]["so_lines_over_invoiced"] if checks else None,
            "credit_note_lines": len(data["notes"]),
            "credit_notes_with_original": with_original,
            "invoiced_by_promised_pct": kpis["delivery"]["invoiced_by_promised_pct"]}
    return {**reply, "roles": roles, "chain": chain, "kpis": kpis, "calibration": _calibration(data), "real_data": real,
            "real_data_gaps": [{"step_no": c["step_no"], "step_name": c["step_name"], "data_basis": c["data_basis"],
                                "real_data_gap": c["real_data_gap"]} for c in chain],
            "notes": _notes(kpis)}
