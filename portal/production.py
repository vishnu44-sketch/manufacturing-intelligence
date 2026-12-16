"""The Production page (production digital thread, stage 4, 14-Dec): read-only replies from the SIMULATED production
records of the trochoid pumps, and one check on the REAL stock ledger.

ml/production_demo.py writes the simulated production records of every TP trochoid pump of the BOM demo that has
real finished-goods receipts (77 pumps since 14-Dec; it began with the pilot FG00849 and FG01241) into ss_gold as 11 sim_* tables (PRODUCTION_TABLES): work centres, routes and their operations, inspection
plans, production orders, material lots, material issues, operation logs, inspection results, non-conformances and
production receipts. They use the BOM demo's tables (ml/bom_demo.py: BOM_TABLES). Every finished-product order is
anchored on one REAL finished-goods receipt line ('SI' document of fact_stock_ledger) - its quantity and date are
real; everything inside the order is simulated. The design: docs_design/production_thread_data_model.md (section 8 =
the six views, section 10 = the key formats).

This module only READS them, with fixed SQL and driver parameters through warehouse.run_select_params as the
read-only user - no AI call, nothing written. The reads are kept CACHE_SECONDS (clear_cache() forgets them); the
filters are applied in Python on the rows read. The views of one order, one serial or one lot also read a few rows
by key (sim_order_requirements, sim_serials, sim_as_built_lines, sim_inspection_results - all indexed on that key):
the key is checked against its pattern first and goes to MySQL only as a driver parameter. The views are in
production_api.py:

overview(filters)            /api/production: the tiles, the levels, the filter choices and the reconciliation checks
material_variance(filters)   /api/production/material-variance: planned (good output x gross BOM quantity) versus
                             issued per component and per order, quantity and INR (split into quantity and price);
                             + the REAL-data check: real MR issue value versus real SI receipt value per month
yields(filters)              /api/production/yield: yield and scrap per operation and product, top scrap reasons
times(filters)               /api/production/time: planned versus actual setup / run per operation, slowest
                             operations, work centres, order lead times, work in progress (none: every order is anchored)
quality(filters)             /api/production/quality: first-pass acceptance per characteristic and operation,
                             recurring defect codes, open non-conformances
cost(filters)                /api/production/cost: planned versus actual cost per order and per finished unit,
                             split material / operations / scrap, the material variance split quantity / price
lots(kind, q)                /api/production/lots: the lots to pick for the traceability view
trace(lot)                   /api/production/trace: a finished lot -> its order tree (BOM and route revisions,
                             material lots and suppliers, operations, inspections, NCs, receipts) and the linked
                             documents of the registry (portal/registry, read in the app database); a material lot
                             -> where it was used, up to the finished product (backwards), with the count of the
                             finished pumps (serials) it reached
15-Dec (docs_design/production_thread_data_model.md section 12):
order(order)                 /api/production/order: one production order's frozen BOM (sim_order_requirements) with
                             the issued quantity per line (by reason, a substitute / its ratio), the variance, the
                             deviations, the BOM revision it used and the other revisions it did NOT use (later,
                             proposed), its parent and child orders
orders(product, level, q)    /api/production/orders (16-Dec): the production orders of every level to pick, bounded
serials(product, order, status, q)  /api/production/serials: the finished pumps (serial numbers) to pick, bounded
serial(serial)               /api/production/serial: one pump - as-built lines, the lot tree backwards (made lots ->
                             their orders; supplier lots -> supplier, and the purchase order, goods receipt, incoming
                             inspection and outside processing of the supply tables when they exist), its inspection
                             results and those of its order and pump head order, the instruments with their
                             calibration on the result dates, NCs, deviations, and the release gate: every required
                             check and every required document (an approved version in the registry)
affected(lot)                /api/production/affected: a supplier or made lot -> every made lot it went into and the
                             finished lots and pumps (serials) it reached (forwards; bounded list, full counts)

Filters: product (the finished product of the order tree, e.g. FG00849), from / to (the order date: the real SI date
of the tree's finished-product order, 'YYYY-MM-DD'), level (finished | subassembly | machined). A value that cannot
be one raises BadRequest (400). Without the sim_ tables every reply is ready false with not_ready (the missing tables
and the command that makes them) - never a 500; MySQL down raises Unavailable (503 MYSQL_DOWN). Every reply says
"synthetic": true and carries SIMULATED_NOTE; the real-data check is marked "real": true.

Definitions (also in the replies' definitions and docs/business_rules.md 'Production records'):
- material variance (qty) = issued - good output x gross BOM quantity per unit (a substitute counted / its ratio);
  in INR: actual material cost - planned material cost = quantity part ((issued - planned qty) x the standard price
  of the line's component) + price part (the rest: lot prices against standard prices);
- scrap % = scrapped / started units; yield % = good / started; first-pass yield % = (good - reworked) / started
  (per operation: (input - scrap - rework) / input);
- time efficiency % = planned minutes / actual minutes (setup + run + downtime) x 100;
- first-pass acceptance % = passed / measured at the first test (attempt 1) of a characteristic.
"""
import datetime
import decimal
import logging
import re
import threading
import time
from collections import defaultdict

from .rag import warehouse

log = logging.getLogger(__name__)

PRODUCTION_TABLES = ("sim_work_centres", "sim_routings", "sim_routing_operations", "sim_inspection_plans",
                     "sim_production_orders", "sim_material_lots", "sim_material_issues", "sim_operation_logs",
                     "sim_inspection_results", "sim_nonconformances", "sim_production_receipts",
                     # 15-Dec: frozen requirements, serials and as-built, deviations, instruments
                     "sim_order_requirements", "sim_serials", "sim_as_built_lines", "sim_deviations",
                     "sim_instruments", "sim_instrument_calibrations")
BOM_TABLES = ("sim_items", "sim_bom_headers", "sim_mbom_lines", "sim_mbom_substitutes", "sim_suppliers")
TABLES = PRODUCTION_TABLES + BOM_TABLES
# 15-Dec: the supply paths of ml/supply_demo.py - optional: the serial view shows them when they are there
SUPPLY_TABLES = ("sim_purchase_order_lines", "sim_goods_receipts", "sim_incoming_inspections",
                 "sim_outside_process_orders", "sim_supplier_invoices", "sim_subcontractors")
GENERATE_COMMAND = "python ml/production_demo.py"
BOM_COMMAND = "python ml/bom_demo.py"
LEVELS = {"finished": "Finished product", "subassembly": "Subassembly", "machined": "Machined component"}
LEVEL_KEY = {label: key for key, label in LEVELS.items()}
CLOSED_STATUSES = ("Closed", "Completed")      # received; anything else would be work in progress
CACHE_SECONDS = 300
FAILURE_SECONDS = 0          # a failed or not-ready read is tried again at once
MAX_ROWS = 100_000
TOP_REASONS = 3
SLOWEST = 10
LOT_LIST_LIMIT = 500
SERIAL_LIST_LIMIT = 500      # the serials list and the affected pumps of a lot: at most this many rows (counts: all)
ORDER_LIST_LIMIT = 500       # 16-Dec: the orders list (every level) to pick: at most this many rows (counts: all)
AFFECTED_LIMIT = 500
LOTS_PER_READ = 200          # the affected pumps are read for at most this many lots per query
TREE_DEPTH = 4               # a pump's lot tree: pump head lot -> machined part lots -> raw lots (3 levels used)
SERIAL_STATUSES = {"released": "Released", "held": "Held", "scrapped": "Scrapped"}
NOT_APPROVED = ("Proposed", "Draft", "Rejected", "Withdrawn")    # a BOM revision that is never used
EPS = 1e-6

MYSQL_DOWN = "The production records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated production records have not been generated yet, so there is nothing to show. An admin "
             "makes them with: python ml/production_demo.py (it needs the BOM demo first: python ml/bom_demo.py).")
SIMULATED_NOTE = ("Simulated production records (demo): the production orders, routes, lots, material issues, "
                  "operations, inspections, non-conformances and receipts were generated for the TP trochoid "
                  "pumps that have real finished-goods receipts. Each finished-product order is anchored on a real "
                  "finished-goods receipt line (SI) - its quantity and date are real; everything inside the order is "
                  "simulated. They are not real production data of any company.")
REAL_NOTE = ("Real data (fact_stock_ledger): the value of the raw materials and consumables issued to production "
             "(MR documents) and of the finished goods received from production (SI documents), per calendar month "
             "of the posting date. The real data has no production orders: no document holds both an issue and a "
             "receipt, so it cannot say which material went into which product. The product and level filters do "
             "not apply to it; only the dates do.")
WIP_NOTE = ("No work in progress: every simulated order is anchored on a finished-goods receipt that has "
            "already happened, so all orders are Closed or Completed. Orders in progress appear here once unanchored "
            "orders are added.")
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_DATE = "Give dates as YYYY-MM-DD, e.g. 2026-04-01."
BAD_RANGE = "The 'from' date must be on or before the 'to' date."
BAD_LEVEL = "Choose a level: finished, subassembly or machined."
BAD_LOT = "Choose a lot number like FL-TP-0001 (a finished lot) or LOT-RM0008-003 (a material lot)."
BAD_KIND = "Choose a kind of lot: finished or material."
BAD_QUERY = "Type up to 40 letters, digits or - . _ to search for a lot."
BAD_ORDER_QUERY = "Type up to 40 letters, digits or - . _ to search for an order or item."
NO_LOT = "There is no lot {lot} in the production records."
BAD_ORDER = "Choose a production order number like PO-TP-0015 (or PO-TP-0015-SA for its pump head order)."
BAD_SERIAL = "Choose a serial number like SN-TP-0015-001."
BAD_STATUS = "Choose a status: released, held or scrapped."
NO_ORDER = "There is no production order {order} in the production records."
NO_SERIAL = "There is no serial number {serial} in the production records."
DOCUMENTS_NOTE = ("A required document counts as present only when the document registry has an approved version "
                  "of it. The demo seed (manage.py seed_production_documents) makes the test reports (TR-) only for "
                  "the released pumps of FG00849, so the pumps of the other products show their test report as "
                  "missing and are not releasable by this gate.")
LOT_LEVEL_NOTE = ("Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot "
                  "level (the pump head lot's order and every lot that order used), not per pump.")
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
LOT_NO = re.compile(r"(?:FL|LOT)-[A-Z0-9][A-Z0-9._-]{0,39}")
LOT_QUERY = re.compile(r"[A-Z0-9._-]{0,40}")
ORDER_NO = re.compile(r"PO-[A-Z0-9][A-Z0-9._-]{0,39}")
SERIAL_NO = re.compile(r"SN-[A-Z0-9][A-Z0-9._-]{0,39}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")

DEFINITIONS = {
    "material_variance": "Material variance = issued - good output x gross BOM quantity per unit (planned). In INR: "
                         "actual material cost (issues at their lot prices) - planned material cost (good output x "
                         "gross BOM quantity x standard price) = quantity part ((issued - planned) x the standard "
                         "price of the line's component) + price part (the rest: lot prices against standard prices).",
    "scrap": "Scrap % = units scrapped / units started. Yield % = good / started. First-pass yield % = (good - "
             "reworked) / started; per operation (input - scrap - rework) / input.",
    "time": "Planned minutes = setup + run per unit x the units that reached the operation; actual = setup + run "
            "(rework included) + downtime. Time efficiency % = planned / actual x 100 (under 100 = slower than plan).",
    "quality": "First-pass acceptance % = results that passed at the first test (attempt 1) / results measured at the "
               "first test. Every failure is on a non-conformance (NC). A recurring defect code is one on 2 or more "
               "NCs.",
    "cost": "Planned cost = planned material (good output x gross BOM quantity x standard price) + planned operations "
            "((setup + run per unit x good output) / 60 x the work centre's hourly rate). Actual = issues at lot prices "
            "+ booked minutes (setup + run + downtime) / 60 x rate. Scrap = the material in the scrapped units at "
            "actual prices; it is already part of the actual material. Per finished unit: the finished-product "
            "order's material (made parts at their material cost per unit) + the operations of its whole order tree.",
    "order_bom": "The production-order BOM is the order's MBOM revision copied when the order was released (frozen): "
                 "required = planned quantity x gross quantity per unit (the raw stock of a machined part rounded up "
                 "to whole pieces). Issued = the order's material issues on the line (a substitute counted / its "
                 "ratio), split by reason. Variance = issued - required. A later or a proposed BOM revision never "
                 "changes the frozen lines.",
    "release": "A pump is releasable only when every required check passed (run test and insulation check: the last "
               "attempt; final inspection: passed or passed by an approved concession; leak test of its pump head "
               "LOT; no open NC of its order; every deviation on it approved) AND every required document has an "
               "approved version in the document registry. The generator's own status (sim_serials.status) checks "
               "only the records, not the registry; both are shown.",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A filter / lot value that cannot be one."""


class NotFound(Exception):
    """No such lot."""


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND LEFT(table_name, 4) = 'sim_'")
READS = {
    "orders": "SELECT * FROM sim_production_orders ORDER BY order_no",
    "receipts": "SELECT * FROM sim_production_receipts ORDER BY finished_lot_no",
    "logs": "SELECT * FROM sim_operation_logs ORDER BY log_id",
    "issues": "SELECT * FROM sim_material_issues ORDER BY issue_id",
    "lots": "SELECT * FROM sim_material_lots ORDER BY lot_no",
    "ncs": "SELECT * FROM sim_nonconformances ORDER BY nc_no",
    "results": ("SELECT order_no, plan_id, op_no, attempt, result, COUNT(*) AS n, MIN(measured_value) AS min_value, "
                "MAX(measured_value) AS max_value, MIN(measured_at) AS first_at, MAX(measured_at) AS last_at "
                "FROM sim_inspection_results GROUP BY order_no, plan_id, op_no, attempt, result "
                "ORDER BY order_no, plan_id, attempt, result"),
    "plans": "SELECT * FROM sim_inspection_plans ORDER BY plan_id",
    "route_ops": "SELECT * FROM sim_routing_operations ORDER BY routing_id, op_no",
    "routings": "SELECT * FROM sim_routings ORDER BY routing_id",
    "work_centres": "SELECT * FROM sim_work_centres ORDER BY work_centre_code",
    "items": "SELECT item_code, description, item_type, uom, std_cost_inr FROM sim_items ORDER BY item_code",
    # every column: approval_status / approved_by / change_no (15-Dec) when the BOM demo has them
    "boms": "SELECT * FROM sim_bom_headers WHERE bom_type = %s ORDER BY parent_item_code, effective_from",
    "lines": ("SELECT bom_id, line_no, component_item_code, role, qty_per, uom, scrap_pct, gross_qty_per "
              "FROM sim_mbom_lines ORDER BY bom_id, line_no"),
    "substitutes": "SELECT bom_id, line_no, substitute_item_code, ratio FROM sim_mbom_substitutes ORDER BY bom_id, line_no",
    "suppliers": "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id",
    "deviations": "SELECT * FROM sim_deviations ORDER BY deviation_no",
    "instruments": "SELECT * FROM sim_instruments ORDER BY instrument_id",
    "calibrations": "SELECT * FROM sim_instrument_calibrations ORDER BY instrument_id, calibrated_on",
}
READ_PARAMS = {"boms": ("MBOM",)}
# the newest stock report (the data date the open NCs are aged at)
STOCK_DATE_SQL = "SELECT MAX(report_date) AS stock_date FROM fact_stock_ledger WHERE report_date <= CURDATE()"
# the real SI lines the finished-product orders are anchored on (check: same quantity and date)
SI_LINES_SQL = (
    "SELECT sl.document_no, sl.doc_row, sl.posting_date, sl.quantity, p.product_code FROM fact_stock_ledger sl "
    "JOIN dim_products p ON p.product_id = sl.product_id "
    "JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id "
    "WHERE m.movement_type = 'Production' AND sl.document_no LIKE %s AND sl.quantity > 0 "
    "AND sl.report_date <= CURDATE() AND p.product_code IN (SELECT DISTINCT item_code FROM sim_production_orders "
    "WHERE order_level = %s)")
# the real-data check: production issues (MR) and receipts (SI) per posting day, item group and kind
REAL_SQL = (
    "SELECT sl.posting_date AS day, CASE WHEN sl.document_no LIKE %s THEN 'issue' ELSE 'receipt' END AS kind, "
    "p.item_group AS item_group, COUNT(*) AS line_count, SUM(sl.quantity) AS qty, SUM(sl.transaction_value) AS value "
    "FROM fact_stock_ledger sl "
    "JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id "
    "LEFT JOIN dim_products p ON p.product_id = sl.product_id "
    "WHERE m.movement_type = 'Production' AND (sl.document_no LIKE %s OR sl.document_no LIKE %s) "
    "AND sl.posting_date IS NOT NULL AND sl.report_date <= CURDATE() "
    "GROUP BY sl.posting_date, kind, p.item_group ORDER BY day")
REAL_PARAMS = ("MR %", "MR %", "SI %")
# 15-Dec: rows read by key (the key is a checked value, sent as a driver parameter; every column is indexed)
REQUIREMENTS_SQL = "SELECT * FROM sim_order_requirements WHERE order_no = %s ORDER BY line_no"
SERIAL_SQL = "SELECT * FROM sim_serials WHERE serial_no = %s"
AS_BUILT_SQL = "SELECT * FROM sim_as_built_lines WHERE serial_no = %s ORDER BY line"
SERIAL_RESULTS_SQL = "SELECT * FROM sim_inspection_results WHERE serial_no = %s ORDER BY op_no, plan_id, attempt"
# an order's own results (not those of one pump: they are in the pump's own list), per plan, instrument and outcome
ORDER_RESULTS_SQL = (
    "SELECT plan_id, op_no, attempt, result, instrument_id, COUNT(*) AS n, MIN(measured_value) AS min_value, "
    "MAX(measured_value) AS max_value, MIN(measured_at) AS first_at, MAX(measured_at) AS last_at "
    "FROM sim_inspection_results WHERE order_no = %s AND serial_no IS NULL "
    "GROUP BY plan_id, op_no, attempt, result, instrument_id ORDER BY plan_id, attempt, result")
# the serials list (kept like the other reads; required_documents only in the one-serial read)
SERIAL_LIST_SQL = (
    "SELECT serial_no, order_no, finished_lot_no, item_code, unit_no, status, assembled_at, released_at, "
    "scrap_op_no, nc_no, run_test_result, insulation_result, final_inspection_result, leak_test_result, "
    "test_report_doc, location_code FROM sim_serials ORDER BY serial_no")
# the pumps that consumed one of the given lots: {marks} becomes "%s, %s, ..." (only placeholders, one per lot)
AFFECTED_SQL = (
    "SELECT a.serial_no AS serial_no, a.lot_no AS lot_no, a.role AS role, a.component_item_code AS component_item_code, "
    "s.order_no AS order_no, s.finished_lot_no AS finished_lot_no, s.item_code AS item_code, s.status AS status "
    "FROM sim_as_built_lines a JOIN sim_serials s ON s.serial_no = a.serial_no "
    "WHERE a.lot_no IN ({marks}) ORDER BY a.serial_no, a.line")
# the supply paths (ml/supply_demo.py), every row (a few thousand), when the tables are there
SUPPLY_READS = {
    "sim_purchase_order_lines": "SELECT * FROM sim_purchase_order_lines ORDER BY po_no, line_no",
    "sim_goods_receipts": "SELECT * FROM sim_goods_receipts ORDER BY grn_no",
    "sim_incoming_inspections": "SELECT * FROM sim_incoming_inspections ORDER BY inspection_no",
    "sim_outside_process_orders": "SELECT * FROM sim_outside_process_orders ORDER BY osp_no",
    "sim_supplier_invoices": "SELECT * FROM sim_supplier_invoices ORDER BY invoice_no",
    "sim_subcontractors": "SELECT * FROM sim_subcontractors ORDER BY vendor_id",
}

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
    """A MySQL value for the sums: Decimal -> float; 'YYYY-MM-DD' -> date and 'YYYY-MM-DD HH:MM:SS' -> datetime
    (SQLite gives text)."""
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
        log.warning("Production: the production records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def tables():
    """The sim_ tables of ss_gold this user can see (read fresh)."""
    return {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}


def _num(value):
    return float(value) if value not in (None, "") else 0.0


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) else None


def _iso(value):
    """JSON text of a date ('YYYY-MM-DD') or a time ('YYYY-MM-DDTHH:MM:SS'); None stays None."""
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _r(value, places=2):
    return None if value is None else round(float(value), places)


def _pct(part, whole, places=2):
    return round(100.0 * part / whole, places) if whole else None


def _month_label(day):
    return day.strftime("%b %Y")


def _read():
    """Every row the views need, with the lookups, or {"ready": False, "missing": [...]} when tables are missing."""
    found = tables()
    missing = [t for t in TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing}
    data = {"ready": True, "missing": []}
    for name, sql in READS.items():
        data[name] = _rows(sql, READ_PARAMS.get(name, ()))
    stock = _rows(STOCK_DATE_SQL)
    data["stock_date"] = _day(stock[0]["stock_date"]) if stock else None
    data["si_lines"] = _rows(SI_LINES_SQL, ("SI %", LEVELS["finished"]))
    _index(data)
    data["checks"] = _checks(data)
    return data


def _index(data):
    """The lookups the views share (by order, by lot ...) and each order's finished product."""
    data["order"] = {o["order_no"]: o for o in data["orders"]}
    for o in data["orders"]:
        top = data["order"].get(o["top_order_no"]) or o
        o["product_code"] = top["item_code"]
        o["level_key"] = LEVEL_KEY.get(o["order_level"], "")
    data["children"] = defaultdict(list)
    for o in data["orders"]:
        if o.get("parent_order_no"):
            data["children"][o["parent_order_no"]].append(o)
    data["receipt_of"] = {r["order_no"]: r for r in data["receipts"]}
    data["receipt"] = {r["finished_lot_no"]: r for r in data["receipts"]}
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"]}
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["route_op"] = {(op["routing_id"], int(op["op_no"])): op for op in data["route_ops"]}
    data["routing"] = {r["routing_id"]: r for r in data["routings"]}
    data["work_centre"] = {w["work_centre_code"]: w for w in data["work_centres"]}
    data["plan"] = {p["plan_id"]: p for p in data["plans"]}
    data["bom"] = {b["bom_id"]: b for b in data["boms"]}
    data["supplier"] = {s["supplier_id"]: s["supplier_name"] for s in data["suppliers"]}
    data["bom_lines"] = defaultdict(list)
    for line in data["lines"]:
        data["bom_lines"][line["bom_id"]].append(line)
    data["ratio"] = {(s["bom_id"], int(s["line_no"])): _num(s["ratio"]) or 1.0 for s in data["substitutes"]}
    for name in ("issues", "logs", "ncs", "results", "deviations"):
        by = defaultdict(list)
        for row in data[name]:
            by[row["order_no"]].append(row)
        data[f"{name}_of"] = by
    data["deviation"] = {d["deviation_no"]: d for d in data["deviations"]}
    data["nc"] = {n["nc_no"]: n for n in data["ncs"]}
    data["instrument"] = {i["instrument_id"]: i for i in data["instruments"]}
    data["calibrations_of"] = defaultdict(list)
    for c in data["calibrations"]:
        data["calibrations_of"][c["instrument_id"]].append(c)
    data["issues_from"] = defaultdict(list)
    for issue in data["issues"]:
        data["issues_from"][issue["lot_no"]].append(issue)


def _data():
    """The cached read (Unavailable when MySQL is down)."""
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _description(data, code):
    item = data["item"].get(code)
    return item["description"] if item else ""


# ---------- the filters ----------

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


def filters(product="", date_from="", date_to="", level=""):
    """The checked filters {product, from, to, level} (dates as date objects). BadRequest for a value that cannot be
    one."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    start, end = _date(date_from), _date(date_to)
    if start and end and start > end:
        raise BadRequest(BAD_RANGE)
    level = (level or "").strip().lower()
    if level and level not in LEVELS:
        raise BadRequest(BAD_LEVEL)
    return {"product": product, "from": start, "to": end, "level": level}


def _scope(data, f, with_level=True):
    """The orders inside the filters (the tree's finished product, the order date, the level)."""
    out = []
    for o in data["orders"]:
        if f["product"] and o["product_code"] != f["product"]:
            continue
        day = _day(o["order_date"])
        if f["from"] and (day is None or day < f["from"]):
            continue
        if f["to"] and (day is None or day > f["to"]):
            continue
        if with_level and f["level"] and o["level_key"] != f["level"]:
            continue
        out.append(o)
    return out


def _filters_json(f):
    return {"product": f["product"], "from": _iso(f["from"]), "to": _iso(f["to"]), "level": f["level"]}


def _base(f, data=None):
    """The fields every reply has."""
    ready = bool(data and data["ready"])
    return {"ready": ready, "synthetic": True, "error": None, "simulated_note": SIMULATED_NOTE,
            "filters": _filters_json(f),
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "bom_command": BOM_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(TABLES)}}


def empty(f=None):
    """A not-ready reply (MySQL down: the views add error)."""
    return _base(f or filters())


# ---------- the reconciliation checks (on all the records, not the filters) ----------

def _checks(data):
    """The design's rules (section 5) the page shows as checks: [{key, label, ok, checked, problems, detail}]."""
    out = []

    def add(key, label, checked, problems, detail):
        out.append({"key": key, "label": label, "ok": not problems, "checked": checked, "problems": len(problems),
                    "detail": detail if not problems else f"{detail} Not met: {', '.join(problems[:5])}"
                    + (" ..." if len(problems) > 5 else "")})

    bad = [o["order_no"] for o in data["orders"]
           if int(o["good_qty"]) + int(o["scrap_qty"]) != int(o["started_qty"])
           or int((data["receipt_of"].get(o["order_no"]) or {}).get("qty_received", -1)) != int(o["good_qty"])]
    add("received_plus_scrap", "Received + scrap = started, for every order", len(data["orders"]), bad,
        "Every order's received quantity equals its good output, and good + scrap equals the units started.")
    bad = []
    for o in data["orders"]:
        logs = sorted(data["logs_of"].get(o["order_no"], []), key=lambda r: int(r["op_no"]))
        if not logs or int(logs[-1]["good_qty"]) != int(o["good_qty"]) or any(
                int(r["input_qty"]) != int(r["good_qty"]) + int(r["scrap_qty"]) for r in logs):
            bad.append(o["order_no"])
    add("operations", "Each operation: input = good + scrap; the last one's good output = the order's",
        len(data["orders"]), bad, "Checked on every operation log.")
    issued = defaultdict(float)
    early = []
    for issue in data["issues"]:
        issued[issue["lot_no"]] += _num(issue["qty"])
        lot = data["lot"].get(issue["lot_no"])
        if lot is None or (lot.get("received_at") and issue.get("issued_at") and issue["issued_at"] < lot["received_at"]):
            early.append(issue["issue_id"])
    over = [lot for lot, qty in issued.items()
            if lot in data["lot"] and qty > _num(data["lot"][lot]["received_qty"]) + EPS]
    add("lots", "No lot issued beyond what it received, nor before it was received", len(data["lots"]),
        over + early, "Checked on every material lot and issue.")
    cost_bad = []
    for o in data["orders"]:
        total = sum(_num(i["cost_inr"]) for i in data["issues_of"].get(o["order_no"], []))
        if abs(total - _num(o["actual_material_cost_inr"])) > 0.05 + 1e-4 * abs(total):
            cost_bad.append(o["order_no"])
    add("material_cost", "Each order's material cost = the sum of its issues", len(data["orders"]), cost_bad,
        "Actual material cost against the issues at their lot prices.")
    real = {(str(r["document_no"]), int(r["doc_row"])): r for r in data["si_lines"]}
    finished = [o for o in data["orders"] if o["order_level"] == LEVELS["finished"]]
    bad = []
    for o in finished:
        line = real.get((str(o.get("source_document_no")), int(o.get("source_doc_row") or -1)))
        receipt = data["receipt_of"].get(o["order_no"]) or {}
        if (line is None or abs(_num(line["quantity"]) - int(o["good_qty"])) > EPS
                or _day(line["posting_date"]) != _day(receipt.get("received_at"))):
            bad.append(o["order_no"])
    used = {(str(o.get("source_document_no")), int(o.get("source_doc_row") or -1)) for o in finished}
    bad += [f"{doc} row {row} (no order)" for (doc, row) in real if (doc, row) not in used]
    add("real_si", "Finished-product orders = the real SI receipt lines (quantity and date)", len(finished), bad,
        "Each finished-product order against its real finished-goods receipt line in fact_stock_ledger.")
    return out


# ---------- /api/production ----------

def _level_rows(orders):
    out = []
    for key, label in LEVELS.items():
        mine = [o for o in orders if o["order_level"] == label]
        if not mine:
            continue
        started = sum(int(o["started_qty"]) for o in mine)
        good = sum(int(o["good_qty"]) for o in mine)
        scrap = sum(int(o["scrap_qty"]) for o in mine)
        rework = sum(int(o["rework_qty"]) for o in mine)
        out.append({"level": key, "label": label, "orders": len(mine),
                    "planned_qty": sum(int(o["planned_qty"]) for o in mine), "started_qty": started,
                    "good_qty": good, "scrap_qty": scrap, "rework_qty": rework, "scrap_pct": _pct(scrap, started),
                    "yield_pct": _pct(good, started), "first_pass_yield_pct": _pct(good - rework, started)})
    return out


def _products(data):
    out = {}
    for o in data["orders"]:
        if o["order_level"] != LEVELS["finished"]:
            continue
        p = out.setdefault(o["item_code"], {"product_code": o["item_code"],
                                            "description": _description(data, o["item_code"]),
                                            "orders": 0, "units": 0})
        p["orders"] += 1
        p["units"] += int(o["good_qty"])
    return sorted(out.values(), key=lambda p: p["product_code"])


def _choices(data):
    days = [_day(o["order_date"]) for o in data["orders"] if _day(o["order_date"])]
    return {"products": _products(data), "levels": [{"level": k, "label": v} for k, v in LEVELS.items()],
            "date_from": _iso(min(days)) if days else None, "date_to": _iso(max(days)) if days else None}


def overview(product="", date_from="", date_to="", level=""):
    """The /api/production reply (see the module text)."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = _base(f, data)
    if not data["ready"]:
        return {**reply, "choices": None, "tiles": None, "levels": [], "checks": [], "machines": []}
    orders = _scope(data, f)
    names = {o["order_no"] for o in orders}
    finished = [o for o in orders if o["order_level"] == LEVELS["finished"]]
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    results = [r for r in data["results"] if r["order_no"] in names]
    first = [r for r in results if int(r["attempt"]) == 1]
    lots = {i["lot_no"] for i in data["issues"] if i["order_no"] in names}
    planned_material = sum(_num(o["planned_material_cost_inr"]) for o in orders)
    actual_material = sum(_num(o["actual_material_cost_inr"]) for o in orders)
    planned_ops = sum(_num(o["planned_operation_cost_inr"]) for o in orders)
    actual_ops = sum(_num(o["actual_operation_cost_inr"]) for o in orders)
    started = sum(int(o["started_qty"]) for o in orders)
    machines = defaultdict(int)
    for o in orders:
        for row in data["logs_of"].get(o["order_no"], []):
            if row.get("machine_id"):
                machines[row["machine_id"]] += 1
    days = [_day(o["order_date"]) for o in orders if _day(o["order_date"])]
    wip = [o for o in orders if o["status"] not in CLOSED_STATUSES]
    tiles = {
        "orders": len(orders), "finished_orders": len(finished),
        "finished_units": sum(int(o["good_qty"]) for o in finished),
        "first_order_date": _iso(min(days)) if days else None, "last_order_date": _iso(max(days)) if days else None,
        "scrap_qty": sum(int(o["scrap_qty"]) for o in orders), "rework_qty": sum(int(o["rework_qty"]) for o in orders),
        "scrap_pct": _pct(sum(int(o["scrap_qty"]) for o in orders), started),
        "material_lots_used": len(lots),
        "planned_material_inr": _r(planned_material), "actual_material_inr": _r(actual_material),
        "material_variance_inr": _r(actual_material - planned_material),
        "material_variance_pct": _pct(actual_material - planned_material, planned_material),
        "planned_operation_inr": _r(planned_ops), "actual_operation_inr": _r(actual_ops),
        "operation_variance_pct": _pct(actual_ops - planned_ops, planned_ops),
        "scrap_material_inr": _r(sum(_num(o["scrap_material_cost_inr"]) for o in orders)),
        "inspection_results": sum(int(r["n"]) for r in results),
        "first_pass_acceptance_pct": _pct(sum(int(r["n"]) for r in first if r["result"] == "Pass"),
                                          sum(int(r["n"]) for r in first)),
        "ncs": len(ncs), "open_ncs": sum(1 for n in ncs if n["status"] == "Open"),
        "wip_orders": len(wip),
    }
    return {**reply, "choices": _choices(data), "stock_date": _iso(data["stock_date"]), "tiles": tiles,
            "levels": _level_rows(orders), "checks": data["checks"],
            "machines": [{"machine_id": m, "operations": n} for m, n in sorted(machines.items())],
            "wip_note": WIP_NOTE if not wip else None}


# ---------- /api/production/material-variance ----------

def _line_rows(data, orders):
    """Per order and MBOM line: planned (good x gross), issued by reason, planned / actual INR, quantity variance."""
    out = []
    for o in orders:
        by_line = defaultdict(list)
        for issue in data["issues_of"].get(o["order_no"], []):
            by_line[(issue["bom_id"], int(issue["bom_line_no"]))].append(issue)
        good = int(o["good_qty"])
        for line in data["bom_lines"].get(o["bom_id"], []):
            key = (o["bom_id"], int(line["line_no"]))
            issues = by_line.pop(key, [])
            ratio = data["ratio"].get(key, 1.0)
            component = line["component_item_code"]
            std = _num((data["item"].get(component) or {}).get("std_cost_inr"))
            planned = good * _num(line["gross_qty_per"])
            reasons = defaultdict(float)
            substitute = 0.0
            issued = 0.0
            for issue in issues:
                qty = _num(issue["qty"])
                units = qty / ratio if issue.get("substitute_used") == "Y" else qty
                issued += units
                reasons[issue["reason"]] += units
                if issue.get("substitute_used") == "Y":
                    substitute += qty
            actual = sum(_num(i["cost_inr"]) for i in issues)
            out.append({"order": o, "line": line, "component": component, "std": std, "planned_qty": planned,
                        "issued_qty": issued, "reasons": dict(reasons), "substitute_qty": substitute,
                        "planned_inr": planned * std, "actual_inr": actual,
                        "quantity_variance_inr": (issued - planned) * std})
    return out


def _real_read():
    rows = _rows(REAL_SQL, REAL_PARAMS)
    months = {}
    for row in rows:
        day = _day(row["day"])
        if day is None:
            continue
        start = day.replace(day=1)
        m = months.setdefault(start, {"month": _month_label(start), "month_start": start,
                                      "raw_material_issue_inr": 0.0, "consumables_issue_inr": 0.0,
                                      "other_issue_inr": 0.0, "receipt_inr": 0.0, "issue_lines": 0,
                                      "receipt_lines": 0, "receipt_qty": 0.0})
        value, group = _num(row["value"]), (row.get("item_group") or "").lower()
        if row["kind"] == "issue":
            key = ("raw_material_issue_inr" if group.startswith("raw") else
                   "consumables_issue_inr" if group.startswith("consum") else "other_issue_inr")
            m[key] -= value                     # issues are negative values (out of stock)
            m["issue_lines"] += int(row["line_count"])
        else:
            m["receipt_inr"] += value
            m["receipt_lines"] += int(row["line_count"])
            m["receipt_qty"] += _num(row["qty"])
    return [months[k] for k in sorted(months)]


def real_check(f):
    """The REAL-data check: MR issue value versus SI receipt value per calendar month (only the dates filter)."""
    months = _cached(("real",), _real_read)
    shown = [m for m in months
             if (not f["from"] or m["month_start"] >= f["from"].replace(day=1))
             and (not f["to"] or m["month_start"] <= f["to"])]
    out = []
    for m in shown:
        issue = m["raw_material_issue_inr"] + m["consumables_issue_inr"] + m["other_issue_inr"]
        out.append({"month": m["month"], "month_start": _iso(m["month_start"]),
                    "raw_material_issue_inr": _r(m["raw_material_issue_inr"]),
                    "consumables_issue_inr": _r(m["consumables_issue_inr"]),
                    "other_issue_inr": _r(m["other_issue_inr"]), "issue_inr": _r(issue),
                    "receipt_inr": _r(m["receipt_inr"]), "receipt_qty": _r(m["receipt_qty"], 3),
                    "issue_lines": m["issue_lines"], "receipt_lines": m["receipt_lines"],
                    "issue_to_receipt_pct": _pct(issue, m["receipt_inr"])})
    issue = sum(m["issue_inr"] or 0 for m in out)
    receipt = sum(m["receipt_inr"] or 0 for m in out)
    return {"real": True, "note": REAL_NOTE, "months": out,
            "totals": {"raw_material_issue_inr": _r(sum(m["raw_material_issue_inr"] or 0 for m in out)),
                       "consumables_issue_inr": _r(sum(m["consumables_issue_inr"] or 0 for m in out)),
                       "issue_inr": _r(issue), "receipt_inr": _r(receipt),
                       "issue_to_receipt_pct": _pct(issue, receipt)}}


def _order_material(data, o, lines):
    planned = _num(o["planned_material_cost_inr"])
    actual = _num(o["actual_material_cost_inr"])
    quantity = sum(r["quantity_variance_inr"] for r in lines)
    return planned, actual, quantity, actual - planned - quantity


def material_variance(product="", date_from="", date_to="", level=""):
    """The /api/production/material-variance reply."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = {**_base(f, data), "definition": DEFINITIONS["material_variance"], "real_check": real_check(f)}
    if not data["ready"]:
        return {**reply, "totals": None, "components": [], "orders": []}
    orders = _scope(data, f)
    lines = _line_rows(data, orders)
    by_order = defaultdict(list)
    for row in lines:
        by_order[row["order"]["order_no"]].append(row)
    groups = {}
    for row in lines:
        o, line = row["order"], row["line"]
        key = (o["product_code"], o["order_level"], o["item_code"], int(line["line_no"]), row["component"])
        g = groups.setdefault(key, {
            "product_code": o["product_code"], "level": o["level_key"], "item_code": o["item_code"],
            "item_description": _description(data, o["item_code"]), "line_no": int(line["line_no"]),
            "component_code": row["component"], "component_description": _description(data, row["component"]),
            "role": line.get("role"), "uom": line.get("uom"), "gross_qty_per": _num(line["gross_qty_per"]),
            "scrap_pct_planned": _num(line.get("scrap_pct")), "std_price_inr": row["std"], "orders": 0,
            "good_output": 0, "planned_qty": 0.0, "issued_qty": 0.0, "reasons": defaultdict(float),
            "substitute_qty": 0.0, "planned_inr": 0.0, "actual_inr": 0.0, "quantity_variance_inr": 0.0})
        g["orders"] += 1
        g["good_output"] += int(o["good_qty"])
        for name in ("planned_qty", "issued_qty", "substitute_qty", "planned_inr", "actual_inr",
                     "quantity_variance_inr"):
            g[name] += row[name]
        for reason, qty in row["reasons"].items():
            g["reasons"][reason] += qty
    components = []
    for g in groups.values():
        variance = g["issued_qty"] - g["planned_qty"]
        components.append({
            **{k: v for k, v in g.items() if k not in ("reasons",)},
            "planned_qty": _r(g["planned_qty"], 4), "issued_qty": _r(g["issued_qty"], 4),
            "substitute_qty": _r(g["substitute_qty"], 4),
            "issued_by_reason": {k: _r(v, 4) for k, v in sorted(g["reasons"].items())},
            "variance_qty": _r(variance, 4), "variance_pct": _pct(variance, g["planned_qty"]),
            "planned_inr": _r(g["planned_inr"]), "actual_inr": _r(g["actual_inr"]),
            "variance_inr": _r(g["actual_inr"] - g["planned_inr"]),
            "quantity_variance_inr": _r(g["quantity_variance_inr"]),
            "price_variance_inr": _r(g["actual_inr"] - g["planned_inr"] - g["quantity_variance_inr"])})
    components.sort(key=lambda c: (-abs(c["variance_inr"] or 0), c["product_code"], c["item_code"], c["line_no"]))
    order_rows = []
    totals = {"planned_inr": 0.0, "actual_inr": 0.0, "quantity_variance_inr": 0.0, "price_variance_inr": 0.0}
    for o in orders:
        planned, actual, quantity, price = _order_material(data, o, by_order.get(o["order_no"], []))
        totals["planned_inr"] += planned
        totals["actual_inr"] += actual
        totals["quantity_variance_inr"] += quantity
        totals["price_variance_inr"] += price
        order_rows.append({"order_no": o["order_no"], "level": o["level_key"], "item_code": o["item_code"],
                           "product_code": o["product_code"], "order_date": _iso(o["order_date"]),
                           "good_qty": int(o["good_qty"]), "planned_inr": _r(planned), "actual_inr": _r(actual),
                           "variance_inr": _r(actual - planned), "variance_pct": _pct(actual - planned, planned),
                           "quantity_variance_inr": _r(quantity), "price_variance_inr": _r(price)})
    order_rows.sort(key=lambda r: (-abs(r["variance_inr"] or 0), r["order_no"]))
    variance = totals["actual_inr"] - totals["planned_inr"]
    return {**reply, "orders": order_rows, "components": components,
            "totals": {"orders": len(orders), "planned_inr": _r(totals["planned_inr"]),
                       "actual_inr": _r(totals["actual_inr"]), "variance_inr": _r(variance),
                       "variance_pct": _pct(variance, totals["planned_inr"]),
                       "quantity_variance_inr": _r(totals["quantity_variance_inr"]),
                       "price_variance_inr": _r(totals["price_variance_inr"])}}


# ---------- /api/production/yield and /time: per operation ----------

def _op_groups(data, orders):
    """{(product, level, item, op_no): {"info", "logs": [...]}} in route order."""
    groups = {}
    for o in orders:
        for row in data["logs_of"].get(o["order_no"], []):
            op_no = int(row["op_no"])
            key = (o["product_code"], o["order_level"], o["item_code"], op_no)
            if key not in groups:
                route_op = data["route_op"].get((row["routing_id"], op_no)) or {}
                groups[key] = {"info": {
                    "product_code": o["product_code"], "level": o["level_key"], "item_code": o["item_code"],
                    "item_description": _description(data, o["item_code"]), "routing_id": row["routing_id"],
                    "op_no": op_no, "description": route_op.get("description") or f"Operation {op_no}",
                    "work_centre_code": route_op.get("work_centre_code") or row["work_centre_code"],
                    "planned_scrap_pct": _r(route_op.get("planned_scrap_pct"))}, "logs": [], "orders": set()}
            groups[key]["logs"].append(row)
            groups[key]["orders"].add(o["order_no"])
    rank = {label: n for n, label in enumerate(LEVELS.values())}
    return [groups[k] for k in sorted(groups, key=lambda k: (k[0], rank.get(k[1], 9), k[2], k[3]))]


def _reasons(ncs, dispositions=("Scrap", "Rework")):
    found = {}
    for nc in ncs:
        if nc["disposition"] not in dispositions:
            continue
        r = found.setdefault(nc["defect_code"], {"defect_code": nc["defect_code"],
                                                 "description": nc["defect_description"],
                                                 "disposition": nc["disposition"], "qty": 0, "ncs": 0,
                                                 "orders": set()})
        r["qty"] += int(nc["qty_affected"])
        r["ncs"] += 1
        r["orders"].add(nc["order_no"])
    rows = [{**r, "orders": len(r["orders"])} for r in found.values()]
    return sorted(rows, key=lambda r: (-r["qty"], -r["ncs"], r["defect_code"]))


def yields(product="", date_from="", date_to="", level=""):
    """The /api/production/yield reply."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = {**_base(f, data), "definition": DEFINITIONS["scrap"]}
    if not data["ready"]:
        return {**reply, "by_operation": [], "by_item": [], "levels": [], "reasons": []}
    orders = _scope(data, f)
    names = {o["order_no"] for o in orders}
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    by_op = []
    for g in _op_groups(data, orders):
        logs = g["logs"]
        inp = sum(int(r["input_qty"]) for r in logs)
        scrap = sum(int(r["scrap_qty"]) for r in logs)
        rework = sum(int(r["rework_qty"]) for r in logs)
        mine = [n for n in ncs if n["order_no"] in g["orders"] and int(n["op_no"]) == g["info"]["op_no"]]
        by_op.append({**g["info"], "orders": len(g["orders"]), "input_qty": inp,
                      "good_qty": sum(int(r["good_qty"]) for r in logs), "scrap_qty": scrap, "rework_qty": rework,
                      "scrap_pct": _pct(scrap, inp), "rework_pct": _pct(rework, inp),
                      "first_pass_yield_pct": _pct(inp - scrap - rework, inp),
                      "top_reasons": _reasons(mine)[:TOP_REASONS]})
    items = {}
    for o in orders:
        key = (o["product_code"], o["order_level"], o["item_code"])
        items.setdefault(key, []).append(o)
    rank = {label: n for n, label in enumerate(LEVELS.values())}
    by_item = []
    for (product_code, level_label, item), mine in sorted(items.items(), key=lambda kv: (kv[0][0], rank[kv[0][1]], kv[0][2])):
        row = _level_rows(mine)[0]
        by_item.append({**row, "product_code": product_code, "item_code": item,
                        "item_description": _description(data, item)})
    return {**reply, "by_operation": by_op, "by_item": by_item, "levels": _level_rows(orders),
            "reasons": _reasons(ncs)}


def _minutes(logs):
    planned_setup = sum(_num(r["planned_setup_min"]) for r in logs)
    actual_setup = sum(_num(r["actual_setup_min"]) for r in logs)
    planned_run = sum(_num(r["planned_run_min"]) for r in logs)
    actual_run = sum(_num(r["actual_run_min"]) for r in logs)
    downtime = sum(_num(r["downtime_min"]) for r in logs)
    planned, actual = planned_setup + planned_run, actual_setup + actual_run + downtime
    return {"planned_setup_min": _r(planned_setup, 1), "actual_setup_min": _r(actual_setup, 1),
            "planned_run_min": _r(planned_run, 1), "actual_run_min": _r(actual_run, 1),
            "downtime_min": _r(downtime, 1), "planned_min": _r(planned, 1), "actual_min": _r(actual, 1),
            "variance_min": _r(actual - planned, 1), "variance_pct": _pct(actual - planned, planned),
            "efficiency_pct": _pct(planned, actual)}


def _hours(start, end):
    return (end - start).total_seconds() / 3600 if isinstance(start, datetime.datetime) and isinstance(end, datetime.datetime) else None


def times(product="", date_from="", date_to="", level=""):
    """The /api/production/time reply."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = {**_base(f, data), "definition": DEFINITIONS["time"]}
    if not data["ready"]:
        return {**reply, "by_operation": [], "slowest_operations": [], "slowest_runs": [], "work_centres": [],
                "lead_times": [], "wip": {"orders": [], "note": WIP_NOTE}}
    orders = _scope(data, f)
    by_op = [{**g["info"], "orders": len(g["orders"]), "operations": len(g["logs"]), **_minutes(g["logs"])}
             for g in _op_groups(data, orders)]
    slow_ops = sorted([r for r in by_op if r["variance_pct"] is not None],
                      key=lambda r: (-r["variance_pct"], r["item_code"], r["op_no"]))[:5]
    logs = [row for o in orders for row in data["logs_of"].get(o["order_no"], [])]
    runs = []
    for row in logs:
        m = _minutes([row])
        if not m["planned_min"]:
            continue
        route_op = data["route_op"].get((row["routing_id"], int(row["op_no"]))) or {}
        order = data["order"][row["order_no"]]
        runs.append({"log_id": row["log_id"], "order_no": row["order_no"], "item_code": order["item_code"],
                     "product_code": order["product_code"], "op_no": int(row["op_no"]),
                     "description": route_op.get("description") or "", "work_centre_code": row["work_centre_code"],
                     "machine_id": row.get("machine_id"), "run_end": _iso(row["run_end"]),
                     "planned_min": m["planned_min"], "actual_min": m["actual_min"],
                     "ratio": round(m["actual_min"] / m["planned_min"], 3), "downtime_min": m["downtime_min"],
                     "downtime_reason": row.get("downtime_reason")})
    runs.sort(key=lambda r: (-r["ratio"], r["log_id"]))
    centres = defaultdict(list)
    for row in logs:
        centres[row["work_centre_code"]].append(row)
    work_centres = []
    for code in sorted(centres):
        wc = data["work_centre"].get(code) or {}
        m = _minutes(centres[code])
        work_centres.append({"work_centre_code": code, "name": wc.get("work_centre_name") or code,
                             "kind": wc.get("kind"), "machine_id": wc.get("machine_id"),
                             "hourly_rate_inr": _r(wc.get("hourly_rate_inr")), "operations": len(centres[code]),
                             "planned_hours": _r(m["planned_min"] / 60, 1), "actual_hours": _r(m["actual_min"] / 60, 1),
                             "downtime_hours": _r(m["downtime_min"] / 60, 1), "efficiency_pct": m["efficiency_pct"]})
    lead = []
    for key, label in LEVELS.items():
        mine = [o for o in orders if o["order_level"] == label]
        actual = [h for h in (_hours(o["actual_start"], o["actual_finish"]) for o in mine) if h is not None]
        planned = [h for h in (_hours(o["planned_start"], o["planned_finish"]) for o in mine) if h is not None]
        if mine:
            lead.append({"level": key, "label": label, "orders": len(mine),
                         "planned_avg_hours": _r(sum(planned) / len(planned), 1) if planned else None,
                         "actual_avg_hours": _r(sum(actual) / len(actual), 1) if actual else None,
                         "actual_max_hours": _r(max(actual), 1) if actual else None})
    wip_orders = []
    for o in orders:
        if o["status"] in CLOSED_STATUSES:
            continue
        age = (data["stock_date"] - _day(o["released_at"])).days if data["stock_date"] and _day(o["released_at"]) else None
        wip_orders.append({"order_no": o["order_no"], "item_code": o["item_code"], "status": o["status"],
                           "released_at": _iso(o["released_at"]), "age_days": age})
    return {**reply, "by_operation": by_op, "slowest_operations": slow_ops, "slowest_runs": runs[:SLOWEST],
            "work_centres": work_centres, "lead_times": lead,
            "wip": {"orders": wip_orders, "note": None if wip_orders else WIP_NOTE}}


# ---------- /api/production/quality ----------

def quality(product="", date_from="", date_to="", level=""):
    """The /api/production/quality reply."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = {**_base(f, data), "definition": DEFINITIONS["quality"]}
    if not data["ready"]:
        return {**reply, "totals": None, "by_characteristic": [], "by_operation": [], "defects": [], "open_ncs": []}
    orders = _scope(data, f)
    names = {o["order_no"] for o in orders}
    results = [r for r in data["results"] if r["order_no"] in names]
    plans = {}
    for r in results:
        p = plans.setdefault(r["plan_id"], {"orders": set(), "measured": 0, "passed": 0, "failed": 0, "retests": 0,
                                            "retest_passed": 0, "min": None, "max": None})
        p["orders"].add(r["order_no"])
        n = int(r["n"])
        if int(r["attempt"]) == 1:
            p["measured"] += n
            p["passed" if r["result"] == "Pass" else "failed"] += n
        else:
            p["retests"] += n
            p["retest_passed"] += n if r["result"] == "Pass" else 0
        for name, value, pick in (("min", r["min_value"], min), ("max", r["max_value"], max)):
            if value is not None:
                p[name] = _num(value) if p[name] is None else pick(p[name], _num(value))
    by_char = []
    for plan_id in sorted(plans, key=lambda k: ((data["plan"].get(k) or {}).get("item_code", ""),
                                               int((data["plan"].get(k) or {}).get("op_no") or 0), k)):
        p, plan = plans[plan_id], data["plan"].get(plan_id) or {}
        op = data["route_op"].get((plan.get("routing_id"), int(plan.get("op_no") or 0))) or {}
        products = sorted({data["order"][o]["product_code"] for o in p["orders"]})
        by_char.append({"plan_id": plan_id, "item_code": plan.get("item_code"),
                        "item_description": _description(data, plan.get("item_code")),
                        "product_codes": products, "op_no": int(plan.get("op_no") or 0),
                        "op_description": op.get("description") or "", "characteristic": plan.get("characteristic"),
                        "unit": plan.get("unit"), "nominal": _r(plan.get("nominal"), 4),
                        "lower_limit": _r(plan.get("lower_limit"), 4), "upper_limit": _r(plan.get("upper_limit"), 4),
                        "sampling": plan.get("sampling"), "sample_size": plan.get("sample_size"),
                        "orders": len(p["orders"]), "measured": p["measured"], "passed": p["passed"],
                        "failed": p["failed"], "first_pass_pct": _pct(p["passed"], p["measured"]),
                        "retests": p["retests"], "retest_passed": p["retest_passed"],
                        "min_value": _r(p["min"], 4), "max_value": _r(p["max"], 4)})
    ops = {}
    for row in by_char:
        key = (row["item_code"], row["op_no"])
        o = ops.setdefault(key, {"item_code": row["item_code"], "item_description": row["item_description"],
                                 "op_no": row["op_no"], "op_description": row["op_description"],
                                 "characteristics": 0, "measured": 0, "passed": 0, "failed": 0})
        o["characteristics"] += 1
        for name in ("measured", "passed", "failed"):
            o[name] += row[name]
    by_op = [{**o, "first_pass_pct": _pct(o["passed"], o["measured"])} for o in ops.values()]
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    defects = {}
    for nc in ncs:
        d = defects.setdefault(nc["defect_code"], {"defect_code": nc["defect_code"],
                                                   "description": nc["defect_description"],
                                                   "dispositions": set(), "ncs": 0, "qty": 0, "orders": set(),
                                                   "items": set(), "ops": set(), "open": 0, "first": None,
                                                   "last": None})
        d["dispositions"].add(nc["disposition"])
        d["ncs"] += 1
        d["qty"] += int(nc["qty_affected"])
        d["orders"].add(nc["order_no"])
        d["items"].add(nc["item_code"])
        d["ops"].add(int(nc["op_no"]))
        d["open"] += nc["status"] == "Open"
        at = nc["detected_at"]
        d["first"] = at if d["first"] is None or at < d["first"] else d["first"]
        d["last"] = at if d["last"] is None or at > d["last"] else d["last"]
    defect_rows = sorted(({**{k: v for k, v in d.items() if k not in ("first", "last")},
                           "dispositions": sorted(d["dispositions"]), "orders": len(d["orders"]),
                           "items": sorted(d["items"]), "ops": sorted(d["ops"]), "recurring": d["ncs"] >= 2,
                           "first_detected": _iso(d["first"]), "last_detected": _iso(d["last"])}
                          for d in defects.values()),
                         key=lambda d: (-d["ncs"], -d["qty"], d["defect_code"]))
    open_ncs = []
    for nc in ncs:
        if nc["status"] != "Open":
            continue
        detected = _day(nc["detected_at"])
        open_ncs.append({"nc_no": nc["nc_no"], "order_no": nc["order_no"], "item_code": nc["item_code"],
                         "product_code": data["order"][nc["order_no"]]["product_code"], "op_no": int(nc["op_no"]),
                         "lot_no": nc.get("lot_no"), "defect_code": nc["defect_code"],
                         "defect_description": nc["defect_description"], "qty_affected": int(nc["qty_affected"]),
                         "disposition": nc["disposition"], "detected_at": _iso(nc["detected_at"]),
                         "days_open": (data["stock_date"] - detected).days if data["stock_date"] and detected else None})
    first = sum(r["measured"] for r in by_char)
    return {**reply, "stock_date": _iso(data["stock_date"]),
            "totals": {"results": sum(int(r["n"]) for r in results), "first_tests": first,
                       "first_passed": sum(r["passed"] for r in by_char),
                       "first_pass_pct": _pct(sum(r["passed"] for r in by_char), first),
                       "failed": sum(int(r["n"]) for r in results if r["result"] == "Fail"),
                       "ncs": len(ncs), "open_ncs": len(open_ncs),
                       "recurring_codes": sum(1 for d in defect_rows if d["recurring"])},
            "by_characteristic": by_char, "by_operation": by_op, "defects": defect_rows, "open_ncs": open_ncs}


# ---------- /api/production/cost ----------

def cost(product="", date_from="", date_to="", level=""):
    """The /api/production/cost reply."""
    f = filters(product, date_from, date_to, level)
    data = _data()
    reply = {**_base(f, data), "definition": DEFINITIONS["cost"]}
    if not data["ready"]:
        return {**reply, "totals": None, "orders": [], "per_unit": []}
    orders = _scope(data, f)
    lines = defaultdict(list)
    for row in _line_rows(data, orders):
        lines[row["order"]["order_no"]].append(row)
    rows = []
    sums = defaultdict(float)
    for o in orders:
        pm, am, quantity, price = _order_material(data, o, lines.get(o["order_no"], []))
        po, ao = _num(o["planned_operation_cost_inr"]), _num(o["actual_operation_cost_inr"])
        scrap = _num(o["scrap_material_cost_inr"])
        good = int(o["good_qty"])
        for name, value in (("planned_material_inr", pm), ("actual_material_inr", am), ("quantity_variance_inr", quantity),
                            ("price_variance_inr", price), ("planned_operation_inr", po), ("actual_operation_inr", ao),
                            ("scrap_material_inr", scrap)):
            sums[name] += value
        rows.append({"order_no": o["order_no"], "level": o["level_key"], "item_code": o["item_code"],
                     "product_code": o["product_code"], "order_date": _iso(o["order_date"]), "good_qty": good,
                     "planned_material_inr": _r(pm), "actual_material_inr": _r(am),
                     "material_variance_inr": _r(am - pm), "quantity_variance_inr": _r(quantity),
                     "price_variance_inr": _r(price), "planned_operation_inr": _r(po), "actual_operation_inr": _r(ao),
                     "operation_variance_inr": _r(ao - po), "scrap_material_inr": _r(scrap),
                     "planned_total_inr": _r(pm + po), "actual_total_inr": _r(am + ao),
                     "variance_inr": _r(am + ao - pm - po), "variance_pct": _pct(am + ao - pm - po, pm + po),
                     "planned_per_unit_inr": _r((pm + po) / good) if good else None,
                     "actual_per_unit_inr": _r((am + ao) / good) if good else None})
    rows.sort(key=lambda r: (-abs(r["variance_inr"] or 0), r["order_no"]))
    per_unit = []
    tops = [o for o in _scope(data, f, with_level=False) if o["order_level"] == LEVELS["finished"]]
    for code in sorted({o["item_code"] for o in tops}):
        mine = [o for o in tops if o["item_code"] == code]
        names = {o["order_no"] for o in mine}
        tree = [o for o in data["orders"] if o["top_order_no"] in names]
        units = sum(int(o["good_qty"]) for o in mine)
        if not units:
            continue
        pm = sum(_num(o["planned_material_cost_inr"]) for o in mine)
        am = sum(_num(o["actual_material_cost_inr"]) for o in mine)
        po = sum(_num(o["planned_operation_cost_inr"]) for o in tree)
        ao = sum(_num(o["actual_operation_cost_inr"]) for o in tree)
        scrap = sum(_num(o["scrap_material_cost_inr"]) for o in tree)
        per_unit.append({"product_code": code, "description": _description(data, code), "orders": len(mine),
                         "units": units, "planned_material_per_unit_inr": _r(pm / units),
                         "actual_material_per_unit_inr": _r(am / units),
                         "planned_operation_per_unit_inr": _r(po / units),
                         "actual_operation_per_unit_inr": _r(ao / units),
                         "scrap_material_per_unit_inr": _r(scrap / units),
                         "planned_per_unit_inr": _r((pm + po) / units), "actual_per_unit_inr": _r((am + ao) / units),
                         "variance_pct": _pct(am + ao - pm - po, pm + po)})
    planned, actual = sums["planned_material_inr"] + sums["planned_operation_inr"], \
        sums["actual_material_inr"] + sums["actual_operation_inr"]
    totals = {name: _r(value) for name, value in sums.items()}
    totals.update({"orders": len(orders), "material_variance_inr": _r(sums["actual_material_inr"] - sums["planned_material_inr"]),
                   "operation_variance_inr": _r(sums["actual_operation_inr"] - sums["planned_operation_inr"]),
                   "planned_total_inr": _r(planned), "actual_total_inr": _r(actual),
                   "variance_inr": _r(actual - planned), "variance_pct": _pct(actual - planned, planned)})
    for name in ("planned_material_inr", "actual_material_inr", "quantity_variance_inr", "price_variance_inr",
                 "planned_operation_inr", "actual_operation_inr", "scrap_material_inr"):
        totals.setdefault(name, 0.0)
    return {**reply, "totals": totals, "orders": rows, "per_unit": per_unit}


# ---------- /api/production/lots and /trace ----------

def lots(kind="", q=""):
    """The lots to pick: {"finished_lots": [...], "material_lots": [...]} (kind = finished | material | both; q = a
    part of the lot number, item code or order number)."""
    kind = (kind or "").strip().lower()
    if kind not in ("", "finished", "material"):
        raise BadRequest(BAD_KIND)
    q = _code(q, LOT_QUERY, BAD_QUERY)
    data = _data()
    reply = {**_base(filters(), data), "finished_lots": [], "material_lots": [], "truncated": False}
    if not data["ready"]:
        return reply

    def hit(*texts):
        return not q or any(q in str(t or "").upper() for t in texts)

    if kind in ("", "finished"):
        rows = [r for r in data["receipts"] if r["order_level"] == LEVELS["finished"]
                and hit(r["finished_lot_no"], r["item_code"], r["order_no"], r["receipt_doc_no"])]
        reply["finished_lots"] = [{"lot_no": r["finished_lot_no"], "order_no": r["order_no"],
                                   "item_code": r["item_code"], "description": _description(data, r["item_code"]),
                                   "qty": int(r["qty_received"]), "received_at": _iso(r["received_at"]),
                                   "receipt_doc_no": r["receipt_doc_no"]} for r in rows[:LOT_LIST_LIMIT]]
        reply["truncated"] |= len(rows) > LOT_LIST_LIMIT
    if kind in ("", "material"):
        rows = [lot for lot in data["lots"] if lot["lot_kind"] == "Supplier delivery"
                and hit(lot["lot_no"], lot["item_code"], lot.get("supplier_batch"))]
        reply["material_lots"] = [{"lot_no": lot["lot_no"], "item_code": lot["item_code"],
                                   "description": _description(data, lot["item_code"]),
                                   "supplier_id": lot.get("supplier_id"),
                                   "supplier_name": data["supplier"].get(lot.get("supplier_id")),
                                   "qty": _r(lot["received_qty"], 4), "received_at": _iso(lot["received_at"]),
                                   "used_in_orders": len({i["order_no"] for i in data["issues_from"].get(lot["lot_no"], [])})}
                                  for lot in rows[:LOT_LIST_LIMIT]]
        reply["truncated"] |= len(rows) > LOT_LIST_LIMIT
    return reply


def _lot_info(data, lot_no):
    lot = data["lot"].get(lot_no)
    if not lot:
        return None
    return {"lot_no": lot_no, "lot_kind": lot["lot_kind"], "item_code": lot["item_code"],
            "description": _description(data, lot["item_code"]), "uom": (data["item"].get(lot["item_code"]) or {}).get("uom"),
            "supplier_id": lot.get("supplier_id"), "supplier_name": data["supplier"].get(lot.get("supplier_id")),
            "supplier_batch": lot.get("supplier_batch"), "source_order_no": lot.get("source_order_no"),
            "received_at": _iso(lot["received_at"]), "received_qty": _r(lot["received_qty"], 4),
            "unit_price_inr": _r(lot["unit_price_inr"]), "certificate_doc": lot.get("certificate_doc")}


def _nc_row(nc):
    return {"nc_no": nc["nc_no"], "order_no": nc["order_no"], "op_no": int(nc["op_no"]), "item_code": nc["item_code"],
            "lot_no": nc.get("lot_no"), "defect_code": nc["defect_code"],
            "defect_description": nc["defect_description"], "qty_affected": int(nc["qty_affected"]),
            "disposition": nc["disposition"], "status": nc["status"], "detected_at": _iso(nc["detected_at"]),
            "closed_at": _iso(nc.get("closed_at"))}


def _node(data, o):
    """One order of the tree with everything recorded about it, and its feeding orders (children)."""
    order_no = o["order_no"]
    bom = data["bom"].get(o["bom_id"]) or {}
    order_day = _day(o["order_date"])
    later = [{"bom_id": b["bom_id"], "revision": b["revision"], "effective_from": _iso(b["effective_from"]),
              "status": b.get("status"), "change_note": b.get("change_note")}
             for b in data["boms"] if b["parent_item_code"] == o["item_code"] and b["bom_id"] != o["bom_id"]
             and order_day and _day(b["effective_from"]) and _day(b["effective_from"]) > order_day]
    routing = data["routing"].get(o["routing_id"]) or {}
    operations = []
    for row in sorted(data["logs_of"].get(order_no, []), key=lambda r: int(r["op_no"])):
        op = data["route_op"].get((row["routing_id"], int(row["op_no"]))) or {}
        wc = data["work_centre"].get(row["work_centre_code"]) or {}
        operations.append({"log_id": row["log_id"], "op_no": int(row["op_no"]),
                           "description": op.get("description") or "", "work_centre_code": row["work_centre_code"],
                           "work_centre_name": wc.get("work_centre_name"), "machine_id": row.get("machine_id"),
                           "operator_code": row.get("operator_code"), "setup_start": _iso(row["setup_start"]),
                           "run_start": _iso(row["run_start"]), "run_end": _iso(row["run_end"]),
                           **_minutes([row]), "downtime_reason": row.get("downtime_reason"),
                           "input_qty": int(row["input_qty"]), "good_qty": int(row["good_qty"]),
                           "scrap_qty": int(row["scrap_qty"]), "rework_qty": int(row["rework_qty"]),
                           "scrap_reason": row.get("scrap_reason"), "work_instruction_doc": op.get("work_instruction_doc")})
    materials = []
    for issue in sorted(data["issues_of"].get(order_no, []), key=lambda i: (int(i["op_no"]), i["issue_id"])):
        lot = data["lot"].get(issue["lot_no"]) or {}
        materials.append({"issue_id": issue["issue_id"], "item_code": issue["item_code"],
                          "description": _description(data, issue["item_code"]), "lot_no": issue["lot_no"],
                          "lot_kind": lot.get("lot_kind"), "qty": _r(issue["qty"], 4), "uom": issue.get("uom"),
                          "reason": issue["reason"], "substitute_used": issue.get("substitute_used") == "Y",
                          "nc_no": issue.get("nc_no"), "op_no": int(issue["op_no"]),
                          "issued_at": _iso(issue["issued_at"]), "unit_cost_inr": _r(issue.get("unit_cost_inr")),
                          "cost_inr": _r(issue.get("cost_inr")), "supplier_id": lot.get("supplier_id"),
                          "supplier_name": data["supplier"].get(lot.get("supplier_id")),
                          "supplier_batch": lot.get("supplier_batch"), "lot_received_at": _iso(lot.get("received_at")),
                          "certificate_doc": lot.get("certificate_doc"), "source_order_no": lot.get("source_order_no")})
    inspections = {}
    for r in data["results_of"].get(order_no, []):
        plan = data["plan"].get(r["plan_id"]) or {}
        i = inspections.setdefault(r["plan_id"], {
            "plan_id": r["plan_id"], "op_no": int(r["op_no"]), "characteristic": plan.get("characteristic"),
            "unit": plan.get("unit"), "lower_limit": _r(plan.get("lower_limit"), 4),
            "upper_limit": _r(plan.get("upper_limit"), 4), "sampling": plan.get("sampling"), "measured": 0,
            "passed": 0, "failed": 0, "retests": 0, "retest_passed": 0, "min_value": None, "max_value": None,
            "measured_at": None})
        n = int(r["n"])
        if int(r["attempt"]) == 1:
            i["measured"] += n
            i["passed" if r["result"] == "Pass" else "failed"] += n
        else:
            i["retests"] += n
            i["retest_passed"] += n if r["result"] == "Pass" else 0
        for name, value, pick in (("min_value", r["min_value"], min), ("max_value", r["max_value"], max)):
            if value is not None:
                i[name] = _r(value, 4) if i[name] is None else pick(i[name], _r(value, 4))
        at = _iso(r["last_at"])
        i["measured_at"] = at if i["measured_at"] is None or (at and at > i["measured_at"]) else i["measured_at"]
    receipt = data["receipt_of"].get(order_no)
    return {
        "order_no": order_no, "level": o["level_key"], "level_label": o["order_level"], "item_code": o["item_code"],
        "description": _description(data, o["item_code"]), "parent_order_no": o.get("parent_order_no"),
        "top_order_no": o["top_order_no"], "status": o["status"], "planned_qty": int(o["planned_qty"]),
        "started_qty": int(o["started_qty"]), "good_qty": int(o["good_qty"]), "scrap_qty": int(o["scrap_qty"]),
        "rework_qty": int(o["rework_qty"]), "order_date": _iso(o["order_date"]), "released_at": _iso(o["released_at"]),
        "planned_start": _iso(o["planned_start"]), "planned_finish": _iso(o["planned_finish"]),
        "actual_start": _iso(o["actual_start"]), "actual_finish": _iso(o["actual_finish"]),
        "source_document_no": o.get("source_document_no"), "source_doc_row": o.get("source_doc_row"),
        "bom": {"bom_id": o["bom_id"], "revision": bom.get("revision"), "effective_from": _iso(bom.get("effective_from")),
                "effective_to": _iso(bom.get("effective_to")), "status": bom.get("status"), "later_revisions": later},
        "route": {"routing_id": o["routing_id"], "revision": routing.get("revision"),
                  "effective_from": _iso(routing.get("effective_from")), "status": routing.get("status"),
                  "description": routing.get("description")},
        "costs": {"planned_material_inr": _r(o["planned_material_cost_inr"]),
                  "actual_material_inr": _r(o["actual_material_cost_inr"]),
                  "planned_operation_inr": _r(o["planned_operation_cost_inr"]),
                  "actual_operation_inr": _r(o["actual_operation_cost_inr"]),
                  "scrap_material_inr": _r(o["scrap_material_cost_inr"])},
        "receipt": None if not receipt else {
            "finished_lot_no": receipt["finished_lot_no"], "qty_received": int(receipt["qty_received"]),
            "received_at": _iso(receipt["received_at"]), "receipt_doc_no": receipt["receipt_doc_no"],
            "receipt_doc_row": receipt["receipt_doc_row"], "warehouse_code": receipt.get("warehouse_code"),
            "unit_material_cost_inr": _r(receipt.get("unit_material_cost_inr"))},
        "operations": operations, "materials": materials,
        "inspections": sorted(inspections.values(), key=lambda i: (i["op_no"], i["plan_id"])),
        "ncs": [_nc_row(nc) for nc in data["ncs_of"].get(order_no, [])],
        "children": [_node(data, child) for child in sorted(data["children"].get(order_no, []),
                                                            key=lambda c: c["order_no"])],
    }


def _walk(node):
    yield node
    for child in node["children"]:
        yield from _walk(child)


def _where_used(data, lot_no):
    """Every issue of the lot, with the chain of orders up to the finished product and its finished lot."""
    out = []
    for issue in sorted(data["issues_from"].get(lot_no, []), key=lambda i: i["issue_id"]):
        order = data["order"].get(issue["order_no"])
        if not order:
            continue
        chain, seen, current = [], set(), order
        while current and current["order_no"] not in seen:
            seen.add(current["order_no"])
            chain.append({"order_no": current["order_no"], "level": current["level_key"],
                          "item_code": current["item_code"],
                          "finished_lot_no": (data["receipt_of"].get(current["order_no"]) or {}).get("finished_lot_no")})
            current = data["order"].get(current.get("parent_order_no")) if current.get("parent_order_no") else None
        top = data["order"].get(order["top_order_no"]) or order
        top_receipt = data["receipt_of"].get(top["order_no"]) or {}
        out.append({"issue_id": issue["issue_id"], "order_no": order["order_no"], "level": order["level_key"],
                    "item_code": order["item_code"], "qty": _r(issue["qty"], 4), "uom": issue.get("uom"),
                    "reason": issue["reason"], "op_no": int(issue["op_no"]), "issued_at": _iso(issue["issued_at"]),
                    "chain": chain, "product_code": top["item_code"],
                    "product_description": _description(data, top["item_code"]),
                    "top_order_no": top["order_no"], "finished_lot_no": top_receipt.get("finished_lot_no"),
                    "finished_received_at": _iso(top_receipt.get("received_at")),
                    "finished_qty": top_receipt.get("qty_received")})
    return out


def documents_for(targets):
    """The registry's documents of many targets, in the shape of POST /api/registry/for-targets:
    [{"kind", "key", "op_no", "documents": [link + "document"]}]. targets = [(kind, key, op_no)]. Read from the app
    database (Django models); the same rules as registry_api.for_targets (a route without op_no = the route and all
    its operations)."""
    from django.db.models import Q

    from .models import DocumentLink
    from .registry_api import _document, _link, _versions_of

    targets = list(dict.fromkeys(targets))
    if not targets:
        return []
    where = Q()
    for kind, key, _op in targets:
        where |= Q(target_kind=kind, target_key=key)
    links = list(DocumentLink.objects.filter(where).select_related("document", "created_by"))
    documents = {link.document_id: link.document for link in links}
    versions = _versions_of(list(documents.values()))
    reply = []
    for kind, key, op_no in targets:
        found = []
        for link in links:
            if link.target_kind != kind or link.target_key != key:
                continue
            if op_no is not None and link.op_no not in (None, op_no):
                continue
            own = versions.get(link.document_id, [])
            found.append({**_link(link, own), "document": _document(documents[link.document_id], own)})
        if found:
            reply.append({"kind": kind, "key": key, "op_no": op_no, "documents": found})
    return reply


def _documents(targets):
    """(documents, problem) - the registry is in the app database: a failure there leaves the documents out (said)."""
    from django.db import DatabaseError
    try:
        return documents_for(targets), None
    except DatabaseError:
        log.warning("Production: the document registry could not be read", exc_info=True)
        return [], "The linked documents can't be read right now (the document registry is not reachable)."


def trace(lot=""):
    """The /api/production/trace reply for a finished lot (FL-...: its order tree, forwards) or a material lot
    (LOT-... or a made FL- lot: where it was used, backwards)."""
    lot_no = _code(lot, LOT_NO, BAD_LOT)
    if not lot_no:
        raise BadRequest(BAD_LOT)
    data = _data()
    reply = {**_base(filters(), data), "lot": None, "direction": None, "tree": None, "where_used": [],
             "lot_ncs": [], "documents": [], "documents_problem": None}
    if not data["ready"]:
        return reply
    receipt = data["receipt"].get(lot_no)
    material = data["lot"].get(lot_no)
    if not receipt and not material:
        raise NotFound(NO_LOT.format(lot=lot_no))
    targets = []
    if receipt:
        order = data["order"][receipt["order_no"]]
        tree = _node(data, order)
        reply.update(direction="forwards", tree=tree, lot={
            "lot_no": lot_no, "kind": "finished" if order["order_level"] == LEVELS["finished"] else "made",
            "order_no": order["order_no"], "item_code": order["item_code"],
            "description": _description(data, order["item_code"]), "level": order["level_key"],
            "qty": int(receipt["qty_received"]), "received_at": _iso(receipt["received_at"]),
            "receipt_doc_no": receipt["receipt_doc_no"], "receipt_doc_row": receipt["receipt_doc_row"],
            "warehouse_code": receipt.get("warehouse_code"),
            "real_anchor": bool(order.get("source_document_no")) and order["order_level"] == LEVELS["finished"]})
        for node in _walk(tree):
            targets += [("finished_lot", node["receipt"]["finished_lot_no"], None)] if node["receipt"] else []
            targets += [("production_order", node["order_no"], None), ("item", node["item_code"], None),
                        ("bom_revision", node["bom"]["bom_id"], None), ("route_operation", node["route"]["routing_id"], None)]
            for m in node["materials"]:
                targets += [("material_lot", m["lot_no"], None), ("item", m["item_code"], None)]
    else:
        reply.update(direction="backwards", lot={**_lot_info(data, lot_no), "kind": "material"})
        targets += [("material_lot", lot_no, None), ("item", material["item_code"], None)]
    if material:
        if receipt:                       # a made lot: also a material lot of the order it feeds
            reply["lot"]["material"] = _lot_info(data, lot_no)
        reply["where_used"] = _where_used(data, lot_no)
        for use in reply["where_used"]:
            targets += [("production_order", use["order_no"], None)]
            if use["finished_lot_no"]:
                targets.append(("finished_lot", use["finished_lot_no"], None))
    reply["lot_ncs"] = [_nc_row(nc) for nc in data["ncs"] if nc.get("lot_no") == lot_no]
    if material:                      # 15-Dec: the finished pumps it reached (details: /api/production/affected)
        reply["affected"] = _affected_counts(_affected(data, lot_no))
    reply["documents"], reply["documents_problem"] = _documents(targets)
    return reply


# ---------- 15-Dec: shared helpers of the order, serial and affected views ----------

def _json_row(row, drop=("source", "synthetic")):
    """A read row as JSON values (dates as text), without the source / synthetic columns."""
    return {k: _iso(v) for k, v in row.items() if k not in drop}


def _key(value, pattern, message):
    """A key the view needs (order, serial, lot): upper case, checked against its pattern; BadRequest otherwise."""
    text = _code(value, pattern, message)
    if not text:
        raise BadRequest(message)
    return text


def _order_brief(data, o):
    if not o:
        return None
    receipt = data["receipt_of"].get(o["order_no"]) or {}
    return {"order_no": o["order_no"], "level": o["level_key"], "level_label": o["order_level"],
            "item_code": o["item_code"], "description": _description(data, o["item_code"]), "status": o["status"],
            "planned_qty": int(o["planned_qty"]), "good_qty": int(o["good_qty"]), "scrap_qty": int(o["scrap_qty"]),
            "finished_lot_no": receipt.get("finished_lot_no"), "received_at": _iso(receipt.get("received_at"))}


def _not_approved(bom):
    """A BOM revision that is never used: approval_status (15-Dec) or status Proposed / Draft / Rejected / Withdrawn."""
    return (bom.get("approval_status") or "") in NOT_APPROVED or (bom.get("status") or "") in NOT_APPROVED


def _bom_row(bom):
    return {"bom_id": bom["bom_id"], "revision": bom.get("revision"), "effective_from": _iso(bom.get("effective_from")),
            "effective_to": _iso(bom.get("effective_to")), "status": bom.get("status"),
            "approval_status": bom.get("approval_status") or ("Proposed" if _not_approved(bom) else None),
            "approved_by": bom.get("approved_by"), "approved_at": _iso(bom.get("approved_at")),
            "change_no": bom.get("change_no"), "change_note": bom.get("change_note")}


def _revisions(data, o):
    """(the order's own BOM revision, the other MBOM revisions of its item - each marked 'not used by this order')."""
    order_day = _day(o["order_date"])
    own = data["bom"].get(o["bom_id"]) or {"bom_id": o["bom_id"]}
    others = []
    for b in data["boms"]:
        if b["parent_item_code"] != o["item_code"] or b["bom_id"] == o["bom_id"]:
            continue
        start, end = _day(b.get("effective_from")), _day(b.get("effective_to"))
        if _not_approved(b):
            relation, why = "proposed", "it is not approved for production (proposed), so it is never used"
        elif start and order_day and start > order_day:
            relation, why = "later", f"it starts on {_iso(start)}, after the order date {_iso(order_day)}"
        elif end and order_day and end < order_day:
            relation, why = "earlier", f"it ended on {_iso(end)}, before the order date {_iso(order_day)}"
        else:
            relation, why = "other", "it is not the revision the order was released with"
        others.append({**_bom_row(b), "relation": relation, "used_by_this_order": False,
                       "note": f"Not used by this order: {why}."})
    return {**_bom_row(own), "used_by_this_order": True, "approved_for_production": not _not_approved(own)}, others


def _deviation_row(d, on_this=None):
    row = {"deviation_no": d["deviation_no"], "order_no": d["order_no"], "kind": d["kind"], "item_code": d["item_code"],
           "bom_line_no": int(d["bom_line_no"]) if d.get("bom_line_no") not in (None, "") else None,
           "lot_no": d.get("lot_no"), "nc_no": d.get("nc_no"), "reason": d.get("reason"), "status": d["status"],
           "requested_at": _iso(d.get("requested_at")), "approved_by": d.get("approved_by"),
           "approved_at": _iso(d.get("approved_at"))}
    if on_this is not None:
        row["on_this_pump"] = on_this
    return row


def _serial_list(data):
    """Every serial (light columns), kept like the other reads."""
    return _cached(("serials",), lambda: _rows(SERIAL_LIST_SQL))


# ---------- /api/production/order ----------

def order(order_no=""):
    """The /api/production/order reply: one order's frozen BOM against its issues (see the module text)."""
    no = _key(order_no, ORDER_NO, BAD_ORDER)
    data = _data()
    reply = {**_base(filters(), data), "definition": DEFINITIONS["order_bom"], "order": None, "bom": None,
             "other_revisions": [], "requirements": [], "unplanned_issues": [], "totals": None, "deviations": [],
             "ncs": [], "parent": None, "children": [], "serials": None}
    if not data["ready"]:
        return reply
    o = data["order"].get(no)
    if not o:
        raise NotFound(NO_ORDER.format(order=no))
    requirements = _rows(REQUIREMENTS_SQL, (no,))
    by_line = defaultdict(list)
    for issue in data["issues_of"].get(no, []):
        by_line[int(issue["bom_line_no"])].append(issue)
    lines = []
    totals = {"lines": 0, "issued_lines": 0, "over_lines": 0, "under_lines": 0, "substitute_lines": 0,
              "issued_cost_inr": 0.0}
    for req in requirements:
        line_no = int(req["line_no"])
        issues = by_line.pop(line_no, [])
        ratio = data["ratio"].get((req["bom_id"], line_no), 1.0)
        reasons, issued, substitute, cost = defaultdict(float), 0.0, 0.0, 0.0
        for issue in issues:
            qty = _num(issue["qty"])
            is_substitute = issue.get("substitute_used") == "Y"
            units = qty / ratio if is_substitute else qty
            issued += units
            reasons[issue["reason"]] += units
            substitute += qty if is_substitute else 0.0
            cost += _num(issue.get("cost_inr"))
        required = _num(req["required_qty"])
        variance = issued - required
        totals["lines"] += 1
        totals["issued_lines"] += bool(issues)
        totals["over_lines"] += variance > EPS
        totals["under_lines"] += variance < -EPS
        totals["substitute_lines"] += substitute > 0
        totals["issued_cost_inr"] += cost
        component = req["component_item_code"]
        lines.append({
            "line_no": line_no, "component_item_code": component, "description": _description(data, component),
            "role": req.get("role"), "uom": req.get("uom"),
            "op_no": int(req["op_no"]) if req.get("op_no") not in (None, "") else None,
            "qty_per": _r(req.get("qty_per"), 4), "scrap_pct": _r(req.get("scrap_pct")),
            "gross_qty_per": _r(req.get("gross_qty_per"), 6), "planned_qty": int(req["planned_qty"]),
            "required_qty": _r(required, 4), "frozen_at": _iso(req.get("frozen_at")),
            "substitute_allowed": req.get("substitute_allowed") == "Y",
            "substitute_item_code": req.get("substitute_item_code"),
            "substitute_ratio": _r(ratio, 4) if req.get("substitute_item_code") else None,
            "issued_qty": _r(issued, 4), "issued_by_reason": {k: _r(v, 4) for k, v in sorted(reasons.items())},
            "substitute_issued_qty": _r(substitute, 4), "variance_qty": _r(variance, 4),
            "variance_pct": _pct(variance, required), "issued_cost_inr": _r(cost), "issues": len(issues),
            "lots": sorted({i["lot_no"] for i in issues}),
            "deviation_nos": sorted({i["deviation_no"] for i in issues if i.get("deviation_no")})})
    unplanned = [{"issue_id": i["issue_id"], "bom_line_no": int(i["bom_line_no"]), "item_code": i["item_code"],
                  "lot_no": i["lot_no"], "qty": _r(i["qty"], 4), "reason": i["reason"]}
                 for rest in by_line.values() for i in rest]
    own, others = _revisions(data, o)
    own["frozen_at"] = _iso(requirements[0].get("frozen_at")) if requirements else None
    parent = data["order"].get(o.get("parent_order_no")) if o.get("parent_order_no") else None
    serial_counts = None
    if o["order_level"] == LEVELS["finished"]:
        mine = [s for s in _serial_list(data) if s["order_no"] == no]
        serial_counts = {"total": len(mine), **{key: sum(1 for s in mine if s["status"] == label)
                                                for key, label in SERIAL_STATUSES.items()}}
    return {**reply,
            "order": {**_order_brief(data, o), "product_code": o["product_code"],
                      "parent_order_no": o.get("parent_order_no"), "top_order_no": o["top_order_no"],
                      "started_qty": int(o["started_qty"]), "rework_qty": int(o["rework_qty"]),
                      "order_date": _iso(o["order_date"]), "released_at": _iso(o["released_at"]),
                      "actual_start": _iso(o["actual_start"]), "actual_finish": _iso(o["actual_finish"]),
                      "routing_id": o["routing_id"], "source_document_no": o.get("source_document_no"),
                      "source_doc_row": o.get("source_doc_row"),
                      "actual_material_inr": _r(o["actual_material_cost_inr"])},
            "bom": own, "other_revisions": others, "requirements": lines, "unplanned_issues": unplanned,
            "totals": {**totals, "issued_cost_inr": _r(totals["issued_cost_inr"])},
            "deviations": [_deviation_row(d) for d in data["deviations_of"].get(no, [])],
            "ncs": [_nc_row(nc) for nc in data["ncs_of"].get(no, [])],
            "parent": _order_brief(data, parent),
            "children": [_order_brief(data, c) for c in sorted(data["children"].get(no, []),
                                                               key=lambda c: c["order_no"])],
            "serials": serial_counts}


# ---------- /api/production/orders (16-Dec) ----------

def orders(product="", level="", q=""):
    """The /api/production/orders reply: the production orders of every level to pick (at most ORDER_LIST_LIMIT, in
    order-number order, so each tree stays together; counts of all that match). product = the tree's finished product
    (e.g. FG00849), level = finished | subassembly | machined, q = a part of the order number, its item code or its
    tree's finished-product order number."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    level = (level or "").strip().lower()
    if level and level not in LEVELS:
        raise BadRequest(BAD_LEVEL)
    q = _code(q, LOT_QUERY, BAD_ORDER_QUERY)
    data = _data()
    reply = {**_base(filters(product, level=level), data), "query": {"product": product, "level": level, "q": q},
             "levels": [{"level": k, "label": v} for k, v in LEVELS.items()], "orders": [], "total": 0, "shown": 0,
             "truncated": False, "limit": ORDER_LIST_LIMIT, "counts": {k: 0 for k in LEVELS}}
    if not data["ready"]:
        return reply
    rows = [o for o in data["orders"]
            if (not product or o["product_code"] == product) and (not level or o["level_key"] == level)
            and (not q or any(q in str(o.get(c) or "").upper() for c in ("order_no", "item_code", "top_order_no")))]
    shown = rows[:ORDER_LIST_LIMIT]
    reply["orders"] = [{"order_no": o["order_no"], "order_level": o["order_level"], "level": o["level_key"],
                        "item_code": o["item_code"], "description": _description(data, o["item_code"]),
                        "planned_qty": int(o["planned_qty"]), "good_qty": int(o["good_qty"]),
                        "order_date": _iso(o["order_date"]), "status": o["status"],
                        "top_order_no": o["top_order_no"]} for o in shown]
    reply.update(total=len(rows), shown=len(shown), truncated=len(rows) > len(shown),
                 counts={k: sum(1 for o in rows if o["level_key"] == k) for k in LEVELS})
    return reply


# ---------- /api/production/serials ----------

def _checks_passed(s):
    return (s.get("run_test_result") == "Pass" and s.get("insulation_result") == "Pass"
            and s.get("final_inspection_result") in ("Pass", "Pass by concession")
            and s.get("leak_test_result") == "Pass")


def _approved_doc_nos(doc_nos):
    """{doc_no: its newest approved version} of the registry for these document numbers (app database)."""
    from .models import DocumentVersion
    found = {}
    if not doc_nos:
        return found
    rows = DocumentVersion.objects.filter(document__doc_no__in=list(doc_nos), status="approved") \
        .select_related("document")
    for version in rows:
        doc_no = version.document.doc_no
        if doc_no not in found or version.version_no > found[doc_no].version_no:
            found[doc_no] = version
    return found


def serials(product="", order_no="", status="", q=""):
    """The /api/production/serials reply: the pumps to pick (at most SERIAL_LIST_LIMIT; counts of all that match)."""
    from django.db import DatabaseError
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    order_no = _code(order_no, ORDER_NO, BAD_ORDER)
    status = (status or "").strip().lower()
    if status and status not in SERIAL_STATUSES:
        raise BadRequest(BAD_STATUS)
    q = _code(q, LOT_QUERY, BAD_QUERY)
    data = _data()
    reply = {**_base(filters(product), data),
             "query": {"product": product, "order": order_no, "status": status, "q": q},
             "statuses": [{"status": k, "label": v} for k, v in SERIAL_STATUSES.items()], "serials": [], "total": 0,
             "shown": 0, "truncated": False, "limit": SERIAL_LIST_LIMIT, "counts": {k: 0 for k in SERIAL_STATUSES},
             "documents_problem": None}
    if not data["ready"]:
        return reply
    rows = [s for s in _serial_list(data)
            if (not product or s["item_code"] == product) and (not order_no or s["order_no"] == order_no)
            and (not status or s["status"] == SERIAL_STATUSES[status])
            and (not q or any(q in str(s.get(c) or "").upper() for c in ("serial_no", "order_no", "finished_lot_no")))]
    shown = rows[:SERIAL_LIST_LIMIT]
    present, problem = None, None
    try:
        present = _approved_doc_nos({s["test_report_doc"] for s in shown if s.get("test_report_doc")})
    except DatabaseError:
        log.warning("Production: the document registry could not be read", exc_info=True)
        problem = "The test reports can't be checked right now (the document registry is not reachable)."
    reply["serials"] = [{
        "serial_no": s["serial_no"], "order_no": s["order_no"], "finished_lot_no": s["finished_lot_no"],
        "item_code": s["item_code"], "description": _description(data, s["item_code"]), "unit_no": int(s["unit_no"]),
        "status": s["status"], "assembled_at": _iso(s["assembled_at"]), "released_at": _iso(s.get("released_at")),
        "location_code": s.get("location_code"), "nc_no": s.get("nc_no"), "checks_passed": _checks_passed(s),
        "test_report_doc": s.get("test_report_doc"),
        "test_report_in_registry": (None if present is None or not s.get("test_report_doc")
                                    else s["test_report_doc"] in present)} for s in shown]
    reply.update(total=len(rows), shown=len(shown), truncated=len(rows) > len(shown), documents_problem=problem,
                 counts={k: sum(1 for s in rows if s["status"] == v) for k, v in SERIAL_STATUSES.items()})
    return reply


# ---------- /api/production/serial ----------

SUPPLY_KEYS = (("purchase_order_lines", "sim_purchase_order_lines"), ("goods_receipts", "sim_goods_receipts"),
               ("incoming_inspections", "sim_incoming_inspections"),
               ("outside_processing", "sim_outside_process_orders"), ("invoices", "sim_supplier_invoices"))


def _supply_read():
    found = tables()
    out = {"missing": [t for t in SUPPLY_TABLES if t not in found], "by_lot": {}}
    for name, sql in SUPPLY_READS.items():
        out[name] = _rows(sql) if name in found else []
    for _key_name, name in SUPPLY_KEYS:
        for row in out[name]:
            if row.get("lot_no"):
                out["by_lot"].setdefault(row["lot_no"], {}).setdefault(name, []).append(row)
    out["vendor"] = {v["vendor_id"]: v.get("vendor_name") for v in out["sim_subcontractors"]}
    return out


def _supply():
    """The supply paths' rows by lot (kept like the other reads); "missing" names the supply tables not there."""
    return _cached(("supply",), _supply_read)


def _supply_of(supply, lot_no):
    """The purchase order lines, goods receipts, incoming inspections, outside processing and invoices behind one
    supplier lot; None when no supply table is there."""
    if len(supply["missing"]) == len(SUPPLY_TABLES):
        return None
    rows = supply["by_lot"].get(lot_no, {})
    out = {key: [_json_row(r) for r in rows.get(table, [])] for key, table in SUPPLY_KEYS}
    for osp in out["outside_processing"]:
        osp["vendor_name"] = supply["vendor"].get(osp.get("vendor_id"))
    return out


def _lot_node(data, lot_no, supply, depth=0, seen=None):
    """One lot of a pump's trace: a made lot with the lots its order used (children), a supplier lot with its
    supplier and its supply records. Lot level below the pump head (LOT_LEVEL_NOTE)."""
    seen = set() if seen is None else seen
    lot = data["lot"].get(lot_no) or {}
    receipt = data["receipt"].get(lot_no) or {}
    made = lot.get("lot_kind") == "Production receipt" or bool(receipt)
    order_no = lot.get("source_order_no") or receipt.get("order_no")
    item = lot.get("item_code") or receipt.get("item_code")
    node = {"lot_no": lot_no, "item_code": item, "description": _description(data, item),
            "lot_kind": lot.get("lot_kind") or ("Production receipt" if receipt else None),
            "source": "made" if made else ("supplier" if lot else "unknown"), "order_no": order_no if made else None,
            "received_at": _iso(lot.get("received_at") or receipt.get("received_at")),
            "received_qty": _r(lot.get("received_qty"), 4), "supplier_id": lot.get("supplier_id"),
            "supplier_name": data["supplier"].get(lot.get("supplier_id")), "supplier_batch": lot.get("supplier_batch"),
            "certificate_doc": lot.get("certificate_doc"), "owner": lot.get("owner"),
            "location_code": lot.get("location_code"), "supply": None, "children": []}
    if lot and not made:
        node["supply"] = _supply_of(supply, lot_no)
    if made and order_no and depth < TREE_DEPTH and lot_no not in seen:
        seen.add(lot_no)
        used = sorted({i["lot_no"] for i in data["issues_of"].get(order_no, [])})
        node["children"] = [_lot_node(data, child, supply, depth + 1, seen) for child in used]
    return node


def _walk_lots(node):
    yield node
    for child in node["children"]:
        yield from _walk_lots(child)


def _calibration_on(data, instrument_id, day):
    for c in data["calibrations_of"].get(instrument_id, []):
        start, end = _day(c.get("calibrated_on")), _day(c.get("valid_until"))
        if start and end and start <= day <= end:
            return c
    return None


def _instruments(data, uses):
    """uses = {instrument_id: [result days]} -> each instrument with the calibrations valid on its result days."""
    out = []
    for instrument_id in sorted(uses):
        days = sorted(set(uses[instrument_id]))
        info = data["instrument"].get(instrument_id) or {}
        calibrations, uncovered = {}, []
        for day in days:
            c = _calibration_on(data, instrument_id, day)
            if c:
                calibrations[c["calibration_id"]] = c
            else:
                uncovered.append(_iso(day))
        out.append({"instrument_id": instrument_id, "instrument_name": info.get("instrument_name"),
                    "kind": info.get("kind"), "work_centre_code": info.get("work_centre_code"),
                    "status": info.get("status"), "used_from": _iso(days[0]) if days else None,
                    "used_to": _iso(days[-1]) if days else None,
                    "calibrations": [{"calibration_id": c["calibration_id"], "calibrated_on": _iso(c["calibrated_on"]),
                                      "valid_until": _iso(c["valid_until"]), "result": c.get("result"),
                                      "certificate_doc": c.get("certificate_doc")}
                                     for c in sorted(calibrations.values(), key=lambda c: str(c["calibrated_on"]))],
                    "calibrated_on_result_dates": not uncovered, "uncovered_dates": uncovered})
    return out


def _plan_info(data, plan_id):
    plan = data["plan"].get(plan_id) or {}
    return {"plan_id": plan_id, "characteristic": plan.get("characteristic"), "unit": plan.get("unit"),
            "lower_limit": _r(plan.get("lower_limit"), 4), "upper_limit": _r(plan.get("upper_limit"), 4),
            "sampling": plan.get("sampling"), "limit_source": plan.get("limit_source"),
            "plan_approval_status": plan.get("approval_status"), "spec_doc": plan.get("spec_doc"),
            "test_procedure_doc": plan.get("test_procedure_doc")}


def _order_results(data, order_no, uses):
    """An order's own inspection results per plan (not those of one pump), adding each instrument's days to uses."""
    if not order_no:
        return []
    o = data["order"].get(order_no) or {}
    plans = {}
    for r in _rows(ORDER_RESULTS_SQL, (order_no,)):
        p = plans.setdefault(r["plan_id"], {**_plan_info(data, r["plan_id"]), "order_no": order_no,
                                            "level": o.get("level_key"), "op_no": int(r["op_no"]), "measured": 0,
                                            "passed": 0, "failed": 0, "retests": 0, "retest_passed": 0,
                                            "instruments": set(), "first_at": None, "last_at": None})
        n = int(r["n"])
        if int(r["attempt"]) == 1:
            p["measured"] += n
            p["passed" if r["result"] == "Pass" else "failed"] += n
        else:
            p["retests"] += n
            p["retest_passed"] += n if r["result"] == "Pass" else 0
        if r.get("instrument_id"):
            p["instruments"].add(r["instrument_id"])
            uses[r["instrument_id"]] += [_day(at) for at in (r["first_at"], r["last_at"]) if _day(at)]
        for name, at, pick in (("first_at", r["first_at"], min), ("last_at", r["last_at"], max)):
            if at is not None:
                p[name] = at if p[name] is None else pick(p[name], at)
    return [{**p, "instruments": sorted(p["instruments"]), "first_at": _iso(p["first_at"]),
             "last_at": _iso(p["last_at"])} for p in sorted(plans.values(), key=lambda p: (p["op_no"], p["plan_id"]))]


DOC_PREFIXES = (("DRG-", "drawing"), ("WI-", "work_instruction"), ("MTC-", "material_certificate"),
                ("TR-", "test_report"), ("SPEC-", "specification"), ("TPR-", "test_procedure"),
                ("CC-", "calibration_certificate"), ("TRV-", "traveler"), ("SPA-", "supplier_approval"))


def _doc_kind(doc_no):
    return next((kind for prefix, kind in DOC_PREFIXES if doc_no.startswith(prefix)), None)


def _documents_check(required):
    """([{doc_no, kind, kind_label, present, status, ...}], None) for the required documents; (None, problem) when the
    registry cannot be read. present = the registry has an approved version. kind_label (16-Dec) = the registry's label
    of the document type (e.g. 'Test report'), the raw kind when the registry does not know it."""
    from django.db import DatabaseError

    from .models import Document
    from .registry import TYPES
    try:
        found = {d.doc_no: d for d in Document.objects.filter(doc_no__in=required)}
        approved = _approved_doc_nos(required)
    except DatabaseError:
        log.warning("Production: the document registry could not be read", exc_info=True)
        return None, "The required documents can't be checked right now (the document registry is not reachable)."
    out = []
    for doc_no in required:
        document, version = found.get(doc_no), approved.get(doc_no)
        kind = _doc_kind(doc_no)
        out.append({"doc_no": doc_no, "kind": kind,
                    "kind_label": TYPES.get(document.doc_type if document else kind, kind),   # 16-Dec: the registry's label
                    "present": version is not None,
                    "status": "approved" if version else ("not approved" if document else "missing"),
                    "document_id": document.pk if document else None,
                    "title": document.title if document else None,
                    "approved_version_no": version.version_no if version else None,
                    "effective_from": _iso(version.effective_from) if version else None,
                    "download_url": f"/api/registry/versions/{version.pk}/download" if version else None})
    return out, None


def _release(s, checks, required_docs, documents, problem):
    """The release gate of one pump: the record's checks AND the registry's documents (DEFINITIONS["release"])."""
    checks_ok = all(c["ok"] for c in checks)
    required = len(required_docs)
    missing = [d["doc_no"] for d in documents or [] if not d["present"]]
    documents_ok = None if documents is None else (required > 0 and not missing)
    reasons = ["The pump was scrapped."] if s["status"] == "Scrapped" else []
    reasons += [f"{c['label']}: {c['value']}." for c in checks if not c["ok"]]
    if documents is None:
        reasons.append(problem)
    elif not required:
        if s["status"] != "Scrapped":
            reasons.append("The record lists no required documents.")
    elif missing:
        reasons.append(f"{len(missing)} of {required} required documents have no approved version in the registry: "
                       + ", ".join(missing[:10]) + (" ..." if len(missing) > 10 else "") + ".")
    releasable = s["status"] != "Scrapped" and checks_ok and documents_ok is True
    return {"generator_status": s["status"], "release_note": s.get("release_note"),
            "released_at": _iso(s.get("released_at")), "location_code": s.get("location_code"),
            "checks_ok": checks_ok, "documents_ok": documents_ok, "documents_required": required,
            "documents_present": None if documents is None else required - len(missing),
            "documents_missing": missing, "releasable": releasable,
            "agrees_with_generator": releasable == (s["status"] == "Released"), "reasons": reasons}


def _release_checks(s, open_ncs, pending, has_deviation):
    return [
        {"key": "run_test", "label": "Run test (flow, pressure, vibration), last attempt", "level": "pump",
         "value": s.get("run_test_result"), "ok": s.get("run_test_result") == "Pass"},
        {"key": "insulation", "label": "Insulation check, last attempt", "level": "pump",
         "value": s.get("insulation_result"), "ok": s.get("insulation_result") == "Pass"},
        {"key": "final_inspection", "label": "Final inspection", "level": "pump",
         "value": s.get("final_inspection_result"),
         "ok": s.get("final_inspection_result") in ("Pass", "Pass by concession")},
        {"key": "leak_test", "label": "Leak test of its pump head lot", "level": "lot",
         "value": s.get("leak_test_result"), "ok": s.get("leak_test_result") == "Pass"},
        {"key": "no_open_nc", "label": "No open NC of its order", "level": "order",
         "value": ("Open: " + ", ".join(open_ncs)) if open_ncs else "None open", "ok": not open_ncs},
        {"key": "deviations_approved", "label": "Every deviation on the pump approved", "level": "pump",
         "value": ("Pending: " + ", ".join(pending)) if pending else ("Approved" if has_deviation else "No deviation"),
         "ok": not pending},
    ]


def serial(serial_no=""):
    """The /api/production/serial reply: one pump's as-built, trace, inspections and release gate."""
    no = _key(serial_no, SERIAL_NO, BAD_SERIAL)
    data = _data()
    reply = {**_base(filters(), data), "definition": DEFINITIONS["release"], "serial": None, "order": None,
             "pump_head_order": None, "release": None, "checks": [], "documents_check": [], "as_built": [],
             "backward_trace": [], "trace_note": LOT_LEVEL_NOTE, "supply_available": False, "inspections": [],
             "order_inspections": [], "instruments": [], "ncs": [], "deviations": [], "documents": [],
             "documents_problem": None, "documents_note": DOCUMENTS_NOTE}
    if not data["ready"]:
        return reply
    found = _rows(SERIAL_SQL, (no,))
    if not found:
        raise NotFound(NO_SERIAL.format(serial=no))
    s = found[0]
    o = data["order"].get(s["order_no"])
    built = _rows(AS_BUILT_SQL, (no,))
    results = _rows(SERIAL_RESULTS_SQL, (no,))
    supply = _supply()
    head_lot = next((b["lot_no"] for b in built if (b.get("role") or "").lower() == "pump head"), None)
    head_order = (data["lot"].get(head_lot) or {}).get("source_order_no") if head_lot else None
    as_built = []
    for b in built:
        lot = data["lot"].get(b["lot_no"]) or {}
        as_built.append({"line": int(b["line"]), "bom_line_no": int(b["bom_line_no"]), "role": b.get("role"),
                         "component_item_code": b["component_item_code"],
                         "description": _description(data, b["component_item_code"]), "lot_no": b["lot_no"],
                         "qty": _r(b["qty"], 4), "uom": b.get("uom"), "issue_id": b.get("issue_id"),
                         "component_serial": b.get("component_serial"), "deviation_no": b.get("deviation_no"),
                         "consumed_at": _iso(b.get("consumed_at")), "lot_kind": lot.get("lot_kind"),
                         "source_order_no": lot.get("source_order_no"), "supplier_id": lot.get("supplier_id"),
                         "supplier_name": data["supplier"].get(lot.get("supplier_id")),
                         "supplier_batch": lot.get("supplier_batch"), "certificate_doc": lot.get("certificate_doc")})
    tree = [_lot_node(data, lot_no, supply) for lot_no in dict.fromkeys(b["lot_no"] for b in built)]
    uses = defaultdict(list)
    inspections = []
    for r in results:
        if r.get("instrument_id") and _day(r["measured_at"]):
            uses[r["instrument_id"]].append(_day(r["measured_at"]))
        inspections.append({**_plan_info(data, r["plan_id"]), "result_id": r["result_id"], "order_no": r["order_no"],
                            "op_no": int(r["op_no"]), "sample_no": int(r["sample_no"]), "attempt": int(r["attempt"]),
                            "measured_value": _r(r["measured_value"], 4), "result": r["result"],
                            "measured_at": _iso(r["measured_at"]), "nc_no": r.get("nc_no"),
                            "instrument_id": r.get("instrument_id")})
    order_inspections = _order_results(data, s["order_no"], uses) + _order_results(data, head_order, uses)
    lots = {n["lot_no"] for node in tree for n in _walk_lots(node)}
    ncs, seen = [], set()
    for scope, rows in (("order", data["ncs_of"].get(s["order_no"], [])),
                        ("pump head order", data["ncs_of"].get(head_order, []) if head_order else []),
                        ("lot", [n for n in data["ncs"] if n.get("lot_no") in lots])):
        for nc in rows:
            if nc["nc_no"] not in seen:
                seen.add(nc["nc_no"])
                ncs.append({**_nc_row(nc), "scope": scope, "this_pump": nc["nc_no"] == s.get("nc_no")})
    on_pump = {b["deviation_no"] for b in built if b.get("deviation_no")}
    deviations = [_deviation_row(d, d["deviation_no"] in on_pump) for d in data["deviations_of"].get(s["order_no"], [])]
    deviations += [_deviation_row(data["deviation"][n], True) for n in sorted(on_pump)
                   if n in data["deviation"] and data["deviation"][n]["order_no"] != s["order_no"]]
    open_ncs = [nc["nc_no"] for nc in data["ncs_of"].get(s["order_no"], []) if nc["status"] == "Open"]
    pending = sorted({n for n in on_pump if (data["deviation"].get(n) or {}).get("status") != "Approved"})
    checks = _release_checks(s, open_ncs, pending, bool(on_pump))
    required = [d.strip() for d in str(s.get("required_documents") or "").split(";") if d.strip()]
    documents, problem = _documents_check(required)
    targets = [("serial", no, None), ("production_order", s["order_no"], None),
               ("finished_lot", s["finished_lot_no"], None), ("item", s["item_code"], None)]
    if o and o.get("routing_id"):
        targets.append(("route_operation", o["routing_id"], None))
    for node in tree:
        for n in _walk_lots(node):
            targets.append(("material_lot", n["lot_no"], None))
            if n["source"] == "supplier" and n["supplier_id"]:
                targets.append(("supplier_part", f"{n['supplier_id']}:{n['item_code']}", None))
    targets += [("instrument", i, None) for i in sorted(uses)]
    targets += [("inspection_plan", p, None) for p in sorted({r["plan_id"] for r in results})]
    reply["documents"], reply["documents_problem"] = _documents(targets)
    reply["documents_problem"] = reply["documents_problem"] or problem
    head = data["order"].get(head_order) if head_order else None
    return {**reply,
            "serial": {"serial_no": no, "order_no": s["order_no"], "finished_lot_no": s["finished_lot_no"],
                       "item_code": s["item_code"], "description": _description(data, s["item_code"]),
                       "unit_no": int(s["unit_no"]), "status": s["status"], "assembled_at": _iso(s["assembled_at"]),
                       "released_at": _iso(s.get("released_at")),
                       "scrap_op_no": int(s["scrap_op_no"]) if s.get("scrap_op_no") not in (None, "") else None,
                       "nc_no": s.get("nc_no"), "release_note": s.get("release_note"),
                       "location_code": s.get("location_code"), "test_report_doc": s.get("test_report_doc"),
                       "required_documents": required, "pump_head_lot_no": head_lot,
                       "motor_serial": next((b.get("component_serial") for b in built if b.get("component_serial")),
                                            None)},
            "order": _order_brief(data, o), "pump_head_order": _order_brief(data, head),
            "release": _release(s, checks, required, documents, problem), "checks": checks, "documents_check": documents or [],
            "as_built": as_built, "backward_trace": tree,
            "supply_available": len(supply["missing"]) < len(SUPPLY_TABLES), "inspections": inspections,
            "order_inspections": order_inspections, "instruments": _instruments(data, uses), "ncs": ncs,
            "deviations": deviations}


# ---------- /api/production/affected (forwards: a lot -> the finished lots and pumps it reached) ----------

def _affected(data, lot_no):
    """Every made lot the lot went into (and on), the finished-product orders it reached and the pumps that consumed
    one of the lots issued to a finished-product order (sim_as_built_lines)."""
    receipt = data["receipt"].get(lot_no)
    is_finished = bool(receipt) and receipt["order_level"] == LEVELS["finished"]
    made_lots, consumed, finished, seen = [], set(), set(), {lot_no}
    if is_finished:
        finished.add(receipt["order_no"])
    frontier = [(lot_no, 0)]
    while frontier:
        current, depth = frontier.pop(0)
        for issue in data["issues_from"].get(current, []):
            o = data["order"].get(issue["order_no"])
            if not o:
                continue
            if o["order_level"] == LEVELS["finished"]:
                finished.add(o["order_no"])
                consumed.add(current)
                continue
            made = (data["receipt_of"].get(o["order_no"]) or {}).get("finished_lot_no")
            if made and made not in seen:
                seen.add(made)
                made_lots.append({"lot_no": made, "item_code": o["item_code"],
                                  "description": _description(data, o["item_code"]), "level": o["level_key"],
                                  "order_no": o["order_no"], "via_lot_no": current, "depth": depth + 1,
                                  "product_code": o["product_code"]})
                frontier.append((made, depth + 1))
    rows = []
    lots = sorted(consumed)
    for start in range(0, len(lots), LOTS_PER_READ):
        part = lots[start:start + LOTS_PER_READ]
        rows += _rows(AFFECTED_SQL.format(marks=", ".join(["%s"] * len(part))), tuple(part))
    if is_finished:
        rows += [{"serial_no": s["serial_no"], "lot_no": lot_no, "role": "Finished lot", "component_item_code": None,
                  "order_no": s["order_no"], "finished_lot_no": s["finished_lot_no"], "item_code": s["item_code"],
                  "status": s["status"]} for s in _serial_list(data) if s["finished_lot_no"] == lot_no]
    pumps = {}
    for row in rows:
        pumps.setdefault(row["serial_no"], row)
    return {"made_lots": made_lots, "finished_orders": sorted(finished), "pumps": [pumps[k] for k in sorted(pumps)]}


def _affected_counts(found):
    pumps = found["pumps"]
    return {"made_lots": len(found["made_lots"]), "finished_orders": len(found["finished_orders"]),
            "finished_lots_with_serials": len({p["finished_lot_no"] for p in pumps}), "serials": len(pumps),
            **{k: sum(1 for p in pumps if p["status"] == v) for k, v in SERIAL_STATUSES.items()},
            "products": len({p["item_code"] for p in pumps})}


def affected(lot=""):
    """The /api/production/affected reply (see the module text)."""
    lot_no = _key(lot, LOT_NO, BAD_LOT)
    data = _data()
    reply = {**_base(filters(), data), "lot": None, "made_lots": [], "finished_lots": [], "serials": [],
             "counts": None, "truncated": False, "limit": AFFECTED_LIMIT, "note": LOT_LEVEL_NOTE}
    if not data["ready"]:
        return reply
    receipt, material = data["receipt"].get(lot_no), data["lot"].get(lot_no)
    if not receipt and not material:
        raise NotFound(NO_LOT.format(lot=lot_no))
    found = _affected(data, lot_no)
    if material:
        info = {**_lot_info(data, lot_no),
                "kind": "material" if material["lot_kind"] == "Supplier delivery" else "made"}
    else:
        info = {"lot_no": lot_no, "kind": "finished", "item_code": receipt["item_code"],
                "description": _description(data, receipt["item_code"]), "order_no": receipt["order_no"],
                "received_at": _iso(receipt["received_at"]), "received_qty": int(receipt["qty_received"])}
    by_lot = defaultdict(lambda: {"serials": 0, **{k: 0 for k in SERIAL_STATUSES}})
    for p in found["pumps"]:
        f = by_lot[p["finished_lot_no"]]
        f["serials"] += 1
        for k, v in SERIAL_STATUSES.items():
            f[k] += p["status"] == v
    finished_lots = []
    for order_no in found["finished_orders"]:
        o, r = data["order"].get(order_no) or {}, data["receipt_of"].get(order_no) or {}
        finished_lots.append({"finished_lot_no": r.get("finished_lot_no"), "order_no": order_no,
                              "item_code": o.get("item_code"), "description": _description(data, o.get("item_code")),
                              "order_date": _iso(o.get("order_date")), "qty_received": r.get("qty_received"),
                              "received_at": _iso(r.get("received_at")), **by_lot[r.get("finished_lot_no")]})
    pumps = found["pumps"]
    return {**reply, "lot": info, "made_lots": found["made_lots"], "finished_lots": finished_lots,
            "serials": [{"serial_no": p["serial_no"], "order_no": p["order_no"], "finished_lot_no": p["finished_lot_no"],
                         "item_code": p["item_code"], "status": p["status"], "via_lot_no": p["lot_no"],
                         "via_role": p["role"]} for p in pumps[:AFFECTED_LIMIT]],
            "counts": _affected_counts(found), "truncated": len(pumps) > AFFECTED_LIMIT}
