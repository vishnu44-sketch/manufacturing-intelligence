"""The production records (production digital thread, stage 4, 14-Dec): read-only replies from the SIMULATED
production records of the trochoid pumps. No page or address of its own since 18-Dec: the Product Lifecycle page
(journey.py / lifecycle.py / lifecycle_v2_sql.py: the reads and helpers) and manage.py validate_thread use it (19-Dec:
the Analytics & ML Insights page that called overview is removed).

ml/production_demo.py writes the simulated production records of every TP trochoid pump of the BOM demo that has
real finished-goods receipts (77 pumps since 14-Dec; it began with the pilot FG00849 and FG01241) into ss_gold as 11
sim_* tables (PRODUCTION_TABLES): work centres, routes and their operations, inspection plans, production orders,
material lots, material issues, operation logs, inspection results, non-conformances and production receipts. They
use the BOM demo's tables (ml/bom_demo.py: BOM_TABLES). Every finished-product order is anchored on one REAL
finished-goods receipt line ('SI' document of fact_stock_ledger) - its quantity and date are real; everything inside
the order is simulated. The design: docs_design/production_thread_data_model.md (section 10 = the key formats).

This module only READS them, with fixed SQL and driver parameters through warehouse.run_select_params as the
read-only user - no AI call, nothing written. The reads are kept CACHE_SECONDS (clear_cache() forgets them); the
filters are applied in Python on the rows read. The release documents of a pump are checked against the document
registry in the app database (_approved_doc_nos: an approved version).

overview(filters)            the tiles, the levels, the filter choices and the reconciliation checks

Filters: product (the finished product of the order tree, e.g. FG00849), from / to (the order date: the real SI date
of the tree's finished-product order, 'YYYY-MM-DD'), level (finished | subassembly | machined). A value that cannot
be one raises BadRequest. Without the sim_ tables every reply is ready false with not_ready (the missing tables and
the command that makes them) - never an error; MySQL down raises Unavailable (MYSQL_DOWN). Every reply says
"synthetic": true and carries SIMULATED_NOTE.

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
from concurrent.futures import ThreadPoolExecutor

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
EPS = 1e-6

MYSQL_DOWN = "The production records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated production records have not been generated yet, so there is nothing to show. An admin "
             "makes them with: python ml/production_demo.py (it needs the BOM demo first: python ml/bom_demo.py).")
SIMULATED_NOTE = ("Simulated production records (demo): the production orders, routes, lots, material issues, "
                  "operations, inspections, non-conformances and receipts were generated for the TP trochoid "
                  "pumps that have real finished-goods receipts. Each finished-product order is anchored on a real "
                  "finished-goods receipt line (SI) - its quantity and date are real; everything inside the order is "
                  "simulated. They are not real production data of any company.")
WIP_NOTE = ("No work in progress: every production order is anchored on a finished-goods receipt that has "
            "already happened, so all orders are Closed or Completed. Orders in progress appear here once unanchored "
            "orders are added.")
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_DATE = "Give dates as YYYY-MM-DD, e.g. 2026-04-01."
BAD_RANGE = "The 'from' date must be on or before the 'to' date."
BAD_LEVEL = "Choose a level: finished, subassembly or machined."
BAD_ORDER = "Choose a production order number like PO-TP-0015 (or PO-TP-0015-SA for its pump head order)."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
ORDER_NO = re.compile(r"PO-[A-Z0-9][A-Z0-9._-]{0,39}")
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


# ---------- reading (fixed SQL, kept a while) ----------
# 18-Dec (speed): the full simulated data is ~146,000 orders, 660,000 issues and 2.15 million inspection results, so
# nothing reads a whole table any more. One product's order trees are read with WHERE ... IN (its trees) (_data_for);
# the all-products overview is worked out by MySQL (GROUP BY / COUNT / SUM, _overview_all); the checks are SQL too.

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND LEFT(table_name, 4) = 'sim_'")
TREE_SQL = "SELECT order_no FROM sim_production_orders WHERE item_code = %s AND order_level = %s"
IN_TREE_SQL = "SELECT order_no FROM sim_production_orders WHERE top_order_no IN (" + TREE_SQL + ")"
# one finished product's order trees (params: product, 'Finished product'); serials: params (product,)
READS = {
    "orders": "SELECT * FROM sim_production_orders WHERE top_order_no IN (" + TREE_SQL + ") ORDER BY order_no",
    "receipts": ("SELECT * FROM sim_production_receipts WHERE order_no IN (" + IN_TREE_SQL + ") "
                 "ORDER BY finished_lot_no"),
    "logs": "SELECT * FROM sim_operation_logs WHERE order_no IN (" + IN_TREE_SQL + ") ORDER BY log_id",
    "issues": "SELECT * FROM sim_material_issues WHERE order_no IN (" + IN_TREE_SQL + ") ORDER BY issue_id",
    "ncs": "SELECT * FROM sim_nonconformances WHERE order_no IN (" + IN_TREE_SQL + ") ORDER BY nc_no",
    "results": ("SELECT order_no, attempt, result, COUNT(*) AS n FROM sim_inspection_results "
                "WHERE order_no IN (" + IN_TREE_SQL + ") GROUP BY order_no, attempt, result "
                "ORDER BY order_no, attempt, result"),
}
# the serials of one product (light columns; required_documents only in the one-serial read)
SERIAL_COLUMNS = ("serial_no, order_no, finished_lot_no, item_code, unit_no, status, assembled_at, released_at, "
                  "scrap_op_no, nc_no, run_test_result, insulation_result, final_inspection_result, leak_test_result, "
                  "test_report_doc, location_code")
SERIAL_LIST_SQL = "SELECT " + SERIAL_COLUMNS + " FROM sim_serials WHERE item_code = %s ORDER BY serial_no"
SERIAL_SQL = "SELECT " + SERIAL_COLUMNS + ", release_note FROM sim_serials WHERE serial_no = %s"
# the finished product of an order (its tree's top order)
ORDER_PRODUCT_SQL = ("SELECT o.order_no AS order_no, t.item_code AS product_code FROM sim_production_orders o "
                     "JOIN sim_production_orders t ON t.order_no = o.top_order_no WHERE o.order_no = %s")
# by key, in chunks of IN_CHUNK (the {marks} are only '%s' placeholders): the orders of another tree that made a lot
# used here (a made lot can feed another product's tree), their issues and receipts, the lots, items and MBOM headers
ORDERS_IN_SQL = ("SELECT o.*, t.item_code AS product_code FROM sim_production_orders o "
                 "LEFT JOIN sim_production_orders t ON t.order_no = o.top_order_no WHERE o.order_no IN ({marks})")
ISSUES_IN_SQL = "SELECT * FROM sim_material_issues WHERE order_no IN ({marks}) ORDER BY issue_id"
RECEIPTS_IN_SQL = "SELECT * FROM sim_production_receipts WHERE order_no IN ({marks}) ORDER BY finished_lot_no"
LOTS_IN_SQL = "SELECT * FROM sim_material_lots WHERE lot_no IN ({marks}) ORDER BY lot_no"
ITEMS_IN_SQL = ("SELECT item_code, description, item_type, uom, std_cost_inr FROM sim_items "
                "WHERE item_code IN ({marks}) ORDER BY item_code")
BOMS_IN_SQL = "SELECT * FROM sim_bom_headers WHERE bom_type = %s AND bom_id IN ({marks}) ORDER BY bom_id"
SUPPLIERS_SQL = "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id"
IN_CHUNK = 400
PARALLEL_READS = 8         # reads run side by side (together)
# 18-Dec: the big all-products sums (hundreds of thousands of rows each; this module, thread_metrics) run at most
# HEAVY_AT_ONCE at a time in the whole process, so they do not push each other's pages out of MySQL's buffer pool
# (128 MB on the laptop) and each stays well under the warehouse's 30 s query limit.
HEAVY_AT_ONCE = 2
CLOSURE_DEPTH = 6          # made lots of made lots ... (3 levels in the generated data)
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
SI_LINES_PRODUCT_SQL = SI_LINES_SQL + " AND p.product_code = %s"
AS_BUILT_SQL = "SELECT * FROM sim_as_built_lines WHERE serial_no = %s ORDER BY line"
# the finished products with simulated orders (the product choices; Lifecycle search)
PRODUCTS_SQL = ("SELECT o.item_code AS product_code, MAX(i.description) AS description, COUNT(*) AS orders, "
                "SUM(o.good_qty) AS units FROM sim_production_orders o LEFT JOIN sim_items i ON i.item_code = o.item_code "
                "WHERE o.order_level = %s GROUP BY o.item_code ORDER BY o.item_code")
# the supply paths (ml/supply_demo.py) of the lots in scope, when the tables are there
SUPPLY_READS = {
    "sim_purchase_order_lines": "SELECT * FROM sim_purchase_order_lines WHERE lot_no IN ({marks}) ORDER BY po_no, line_no",
    "sim_goods_receipts": "SELECT * FROM sim_goods_receipts WHERE lot_no IN ({marks}) ORDER BY grn_no",
    "sim_incoming_inspections": ("SELECT * FROM sim_incoming_inspections WHERE lot_no IN ({marks}) "
                                 "ORDER BY inspection_no"),
    "sim_outside_process_orders": "SELECT * FROM sim_outside_process_orders WHERE lot_no IN ({marks}) ORDER BY osp_no",
    "sim_supplier_invoices": "SELECT * FROM sim_supplier_invoices WHERE lot_no IN ({marks}) ORDER BY invoice_no",
}
SUBCONTRACTORS_SQL = "SELECT * FROM sim_subcontractors ORDER BY vendor_id"

# ---- the all-products overview, worked out by MySQL. The filters are driver parameters: from, from, to, to,
# level, level ('' = no level). Dates as 'YYYY-MM-DD' text.
_ORDER_FILTER = ("(%s IS NULL OR o.order_date >= %s) AND (%s IS NULL OR o.order_date <= %s) "
                 "AND (%s = '' OR o.order_level = %s)")
ORDER_SUMS_SQL = (
    "SELECT o.order_level AS order_level, COUNT(*) AS orders, SUM(o.planned_qty) AS planned_qty, "
    "SUM(o.started_qty) AS started_qty, SUM(o.good_qty) AS good_qty, SUM(o.scrap_qty) AS scrap_qty, "
    "SUM(o.rework_qty) AS rework_qty, SUM(o.planned_material_cost_inr) AS planned_material, "
    "SUM(o.actual_material_cost_inr) AS actual_material, SUM(o.planned_operation_cost_inr) AS planned_ops, "
    "SUM(o.actual_operation_cost_inr) AS actual_ops, SUM(o.scrap_material_cost_inr) AS scrap_material, "
    "MIN(o.order_date) AS first_day, MAX(o.order_date) AS last_day, "
    "SUM(CASE WHEN o.status IN ('Closed', 'Completed') THEN 0 ELSE 1 END) AS wip "
    "FROM sim_production_orders o WHERE " + _ORDER_FILTER + " GROUP BY o.order_level")
# the inspection results per order first (index order_no, attempt, result), then the orders in scope
RESULT_SUMS_SQL = (
    "SELECT SUM(r.n) AS n, SUM(r.first_n) AS first_n, SUM(r.first_pass) AS first_pass FROM "
    "(SELECT order_no, COUNT(*) AS n, SUM(CASE WHEN attempt = 1 THEN 1 ELSE 0 END) AS first_n, "
    "SUM(CASE WHEN attempt = 1 AND result = 'Pass' THEN 1 ELSE 0 END) AS first_pass "
    "FROM sim_inspection_results GROUP BY order_no) r "
    "JOIN sim_production_orders o ON o.order_no = r.order_no WHERE " + _ORDER_FILTER)
NC_SUMS_SQL = ("SELECT COUNT(*) AS ncs, SUM(CASE WHEN n.status = 'Open' THEN 1 ELSE 0 END) AS open_ncs "
               "FROM sim_nonconformances n JOIN sim_production_orders o ON o.order_no = n.order_no WHERE "
               + _ORDER_FILTER)
LOTS_USED_ALL_SQL = "SELECT COUNT(DISTINCT lot_no) AS lots FROM sim_material_issues"
LOTS_USED_SQL = ("SELECT COUNT(DISTINCT i.lot_no) AS lots FROM sim_material_issues i "
                 "JOIN sim_production_orders o ON o.order_no = i.order_no WHERE " + _ORDER_FILTER)
MACHINES_ALL_SQL = ("SELECT machine_id, COUNT(*) AS operations FROM sim_operation_logs "
                    "WHERE machine_id IS NOT NULL AND machine_id <> '' GROUP BY machine_id ORDER BY machine_id")
MACHINES_SQL = ("SELECT g.machine_id AS machine_id, COUNT(*) AS operations FROM sim_operation_logs g "
                "JOIN sim_production_orders o ON o.order_no = g.order_no WHERE g.machine_id IS NOT NULL "
                "AND g.machine_id <> '' AND " + _ORDER_FILTER + " GROUP BY g.machine_id ORDER BY g.machine_id")
# ---- the reconciliation checks over all the records: the keys that break a rule (none on good data)
CHECK_SQL = {
    "received_plus_scrap": (
        "SELECT DISTINCT o.order_no AS k FROM sim_production_orders o "
        "LEFT JOIN sim_production_receipts r ON r.order_no = o.order_no "
        "WHERE o.good_qty + o.scrap_qty <> o.started_qty OR COALESCE(r.qty_received, -1) <> o.good_qty "
        "ORDER BY o.order_no"),
    "operations": (
        "SELECT DISTINCT o.order_no AS k FROM sim_production_orders o "
        "LEFT JOIN (SELECT /*+ NO_INDEX(sim_operation_logs) */ order_no, MAX(op_no) AS last_op, "
        "SUM(CASE WHEN input_qty <> good_qty + scrap_qty THEN 1 ELSE 0 END) AS off "
        "FROM sim_operation_logs GROUP BY order_no) g ON g.order_no = o.order_no "
        "LEFT JOIN sim_operation_logs l ON l.order_no = o.order_no AND l.op_no = g.last_op "
        "WHERE g.order_no IS NULL OR g.off > 0 OR l.good_qty <> o.good_qty ORDER BY o.order_no"),
    "lots_over": (
        "SELECT l.lot_no AS k FROM sim_material_lots l JOIN (SELECT lot_no, SUM(qty) AS issued "
        "FROM sim_material_issues GROUP BY lot_no) i ON i.lot_no = l.lot_no "
        "WHERE i.issued > l.received_qty + 0.000001 ORDER BY l.lot_no"),
    "lots_early": (
        "SELECT /*+ JOIN_ORDER(i, l) */ i.issue_id AS k FROM sim_material_issues i "
        "LEFT JOIN sim_material_lots l ON l.lot_no = i.lot_no WHERE l.lot_no IS NULL "
        "OR (l.received_at IS NOT NULL AND i.issued_at IS NOT NULL AND i.issued_at < l.received_at) ORDER BY i.issue_id"),
    "material_cost": (
        "SELECT o.order_no AS k FROM sim_production_orders o LEFT JOIN (SELECT order_no, SUM(cost_inr) AS cost "
        "FROM sim_material_issues GROUP BY order_no) i ON i.order_no = o.order_no "
        "WHERE ABS(COALESCE(i.cost, 0) - COALESCE(o.actual_material_cost_inr, 0)) "
        "> 0.05 + 0.0001 * ABS(COALESCE(i.cost, 0)) ORDER BY o.order_no"),
    # the finished-product orders with their receipt date, to match against the real SI lines
    "finished": (
        "SELECT o.order_no AS order_no, o.source_document_no AS document_no, o.source_doc_row AS doc_row, "
        "o.good_qty AS good_qty, MAX(r.received_at) AS received_at FROM sim_production_orders o "
        "LEFT JOIN sim_production_receipts r ON r.order_no = o.order_no WHERE o.order_level = %s "
        "GROUP BY o.order_no, o.source_document_no, o.source_doc_row, o.good_qty ORDER BY o.order_no"),
    "counts": ("SELECT (SELECT COUNT(*) FROM sim_production_orders) AS orders, "
               "(SELECT COUNT(*) FROM sim_material_lots) AS lots"),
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


def _rows_in(sql, keys, params=()):
    """The rows of a {marks} SQL for these keys, IN_CHUNK keys per query (the keys are driver parameters)."""
    keys = sorted({k for k in keys if k not in (None, "")})
    out = []
    for start in range(0, len(keys), IN_CHUNK):
        part = keys[start:start + IN_CHUNK]
        out += _rows(sql.format(marks=", ".join(["%s"] * len(part))), tuple(params) + tuple(part))
    return out


def together(*makes):
    """The results of these reads, run side by side (each read opens its own read-only connection, so the ~60 ms of
    connecting and the query times overlap). A faked warehouse (tests) is read one call after the other."""
    if len(makes) < 2 or getattr(warehouse.run_select_params, "__module__", None) != warehouse.__name__:
        return [make() for make in makes]
    with ThreadPoolExecutor(max_workers=min(PARALLEL_READS, len(makes)), thread_name_prefix="reads") as pool:
        futures = [pool.submit(make) for make in makes]
        return [f.result() for f in futures]


_heavy = threading.BoundedSemaphore(HEAVY_AT_ONCE)


def heavy(make):
    """make() - a big all-products read - once one of the HEAVY_AT_ONCE places is free."""
    with _heavy:
        return make()


def tables():
    """The sim_ tables of ss_gold this user can see (read fresh)."""
    return {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}


def _found():
    """tables(), kept a while (the scoped reads ask it often)."""
    return _cached(("found",), tables)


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


def _missing():
    found = _found()
    return [t for t in TABLES if t not in found]


def _stock_date():
    def make():
        stock = _rows(STOCK_DATE_SQL)
        return _day(stock[0]["stock_date"]) if stock else None
    return _cached(("stock_date",), make)


def _suppliers():
    return _cached(("suppliers",), lambda: {s["supplier_id"]: s["supplier_name"] for s in _rows(SUPPLIERS_SQL)})


def _read_scope(product):
    """One finished product's records: its order trees (orders, receipts, logs, issues, NCs, inspection results by
    order), its serials, the lots its issues used with the orders of other trees that made them (and their issues and
    lots, down to the supplier lots), the items, MBOM headers and suppliers they name. {"ready": False, "missing"} when
    tables are missing."""
    missing = _missing()
    if missing:
        return {"ready": False, "missing": missing}
    data = {"ready": True, "missing": [], "product": product}
    names = list(READS)
    found = together(*[lambda sql=READS[name]: _rows(sql, (product, LEVELS["finished"])) for name in names],
                     lambda: _rows(SERIAL_LIST_SQL, (product,)) if "sim_serials" in _found() else [],
                     _stock_date, _suppliers)
    data.update(zip(names, found))
    data["serials"], data["stock_date"] = found[len(names)], found[len(names) + 1]
    for o in data["orders"]:
        o["product_code"] = product
    data["lots"] = []
    have = {o["order_no"] for o in data["orders"]}
    lots_read, new_lots = set(), {i["lot_no"] for i in data["issues"]}
    for _depth in range(CLOSURE_DEPTH):
        new_lots -= lots_read
        if not new_lots:
            break
        lots = _rows_in(LOTS_IN_SQL, new_lots)
        lots_read |= new_lots
        data["lots"] += lots
        sources = {lot["source_order_no"] for lot in lots if lot.get("source_order_no")} - have
        if not sources:
            break
        extra, issues, receipts = together(lambda: _rows_in(ORDERS_IN_SQL, sources),
                                           lambda: _rows_in(ISSUES_IN_SQL, sources),
                                           lambda: _rows_in(RECEIPTS_IN_SQL, sources))
        for o in extra:
            o["product_code"] = o.get("product_code") or o["item_code"]
        have |= {o["order_no"] for o in extra}
        data["orders"] += extra
        data["issues"] += issues
        data["receipts"] += receipts
        new_lots = {i["lot_no"] for i in issues}
    codes = ({o["item_code"] for o in data["orders"]} | {lot["item_code"] for lot in data["lots"]}
             | {i["item_code"] for i in data["issues"]} | {product})
    data["items"], data["boms"] = together(
        lambda: _rows_in(ITEMS_IN_SQL, codes),
        lambda: _rows_in(BOMS_IN_SQL, {o["bom_id"] for o in data["orders"]}, ("MBOM",)))
    _index(data)
    return data


def _index(data):
    """The lookups the views share (by order, by lot ...)."""
    data["order"] = {o["order_no"]: o for o in data["orders"]}
    for o in data["orders"]:
        top = data["order"].get(o["top_order_no"])
        o["product_code"] = top["item_code"] if top else (o.get("product_code") or o["item_code"])
        o["level_key"] = LEVEL_KEY.get(o["order_level"], "")
    data["receipt_of"] = {r["order_no"]: r for r in data["receipts"]}
    data["receipt"] = {r["finished_lot_no"]: r for r in data["receipts"]}
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"]}
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["bom"] = {b["bom_id"]: b for b in data["boms"]}
    data["supplier"] = _suppliers()
    for name in ("issues", "logs", "ncs", "results"):
        by = defaultdict(list)
        for row in data[name]:
            by[row["order_no"]].append(row)
        data[f"{name}_of"] = by


def _data_for(product):
    """One finished product's records (kept a while; Unavailable when MySQL is down)."""
    return _cached(("scope", product), lambda: _read_scope(product), ok=lambda d: d["ready"])


def _order_product(order_no):
    """The finished product of a production order's tree, or None when there is no such order."""
    rows = _cached(("order_product", order_no), lambda: _rows(ORDER_PRODUCT_SQL, (order_no,)))
    return rows[0]["product_code"] if rows else None


def _serial(serial_no):
    """One serial (light columns + release_note), or None."""
    rows = _cached(("serial", serial_no), lambda: _rows(SERIAL_SQL, (serial_no,)))
    return rows[0] if rows else None


def _products():
    """[{product_code, description, orders, units}] - every finished product with simulated orders (kept a while)."""
    def make():
        return [{"product_code": r["product_code"], "description": r.get("description") or "",
                 "orders": int(_num(r["orders"])), "units": int(_num(r["units"]))}
                for r in _rows(PRODUCTS_SQL, (LEVELS["finished"],))]
    return _cached(("products",), make)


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


# ---------- the reconciliation checks ----------
# overview() without a product: over all the records, worked out by MySQL (_checks_all); with a product: over that
# product's records (_checks on its order trees, the lots they used and its real SI lines).

CHECK_LABELS = {
    "received_plus_scrap": ("Received + scrap = started, for every order",
                            "Every order's received quantity equals its good output, and good + scrap equals the "
                            "units started."),
    "operations": ("Each operation: input = good + scrap; the last one's good output = the order's",
                   "Checked on every operation log."),
    "lots": ("No lot issued beyond what it received, nor before it was received",
             "Checked on every material lot and issue."),
    "material_cost": ("Each order's material cost = the sum of its issues",
                      "Actual material cost against the issues at their lot prices."),
    "real_si": ("Finished-product orders = the real SI receipt lines (quantity and date)",
                "Each finished-product order against its real finished-goods receipt line in fact_stock_ledger."),
}


def _check(key, checked, problems):
    label, detail = CHECK_LABELS[key]
    return {"key": key, "label": label, "ok": not problems, "checked": checked, "problems": len(problems),
            "detail": detail if not problems else f"{detail} Not met: {', '.join(str(p) for p in problems[:5])}"
            + (" ..." if len(problems) > 5 else "")}


def _real_si_problems(finished, si_lines, receipt_at):
    """The finished-product orders whose real SI line is missing or differs (quantity, date), then the real SI lines
    no order is anchored on. finished: order rows; receipt_at: {order_no: received_at}."""
    real = {(str(r["document_no"]), int(r["doc_row"])): r for r in si_lines}
    bad = []
    for o in finished:
        line = real.get((str(o.get("source_document_no", o.get("document_no"))),
                         int(o.get("source_doc_row", o.get("doc_row")) or -1)))
        if (line is None or abs(_num(line["quantity"]) - int(_num(o["good_qty"]))) > EPS
                or _day(line["posting_date"]) != _day(receipt_at.get(o["order_no"]))):
            bad.append(o["order_no"])
    used = {(str(o.get("source_document_no", o.get("document_no"))), int(o.get("source_doc_row", o.get("doc_row"))
                                                                            or -1)) for o in finished}
    return bad + [f"{doc} row {row} (no order)" for (doc, row) in real if (doc, row) not in used]


def _checks(data, orders, si_lines):
    """The checks on one product's records: its orders, their logs, issues and receipts, the lots those issues used."""
    names = {o["order_no"] for o in orders}
    bad = [o["order_no"] for o in orders
           if int(o["good_qty"]) + int(o["scrap_qty"]) != int(o["started_qty"])
           or int((data["receipt_of"].get(o["order_no"]) or {}).get("qty_received", -1)) != int(o["good_qty"])]
    out = [_check("received_plus_scrap", len(orders), bad)]
    bad = []
    for o in orders:
        logs = sorted(data["logs_of"].get(o["order_no"], []), key=lambda r: int(r["op_no"]))
        if not logs or int(logs[-1]["good_qty"]) != int(o["good_qty"]) or any(
                int(r["input_qty"]) != int(r["good_qty"]) + int(r["scrap_qty"]) for r in logs):
            bad.append(o["order_no"])
    out.append(_check("operations", len(orders), bad))
    issues = [i for i in data["issues"] if i["order_no"] in names]
    issued = defaultdict(float)
    early = []
    for issue in issues:
        issued[issue["lot_no"]] += _num(issue["qty"])
        lot = data["lot"].get(issue["lot_no"])
        if lot is None or (lot.get("received_at") and issue.get("issued_at") and issue["issued_at"] < lot["received_at"]):
            early.append(issue["issue_id"])
    over = [lot for lot, qty in issued.items()
            if lot in data["lot"] and qty > _num(data["lot"][lot]["received_qty"]) + EPS]
    out.append(_check("lots", len(issued), over + early))
    cost_bad = []
    for o in orders:
        total = sum(_num(i["cost_inr"]) for i in data["issues_of"].get(o["order_no"], []))
        if abs(total - _num(o["actual_material_cost_inr"])) > 0.05 + 1e-4 * abs(total):
            cost_bad.append(o["order_no"])
    out.append(_check("material_cost", len(orders), cost_bad))
    finished = [o for o in orders if o["order_level"] == LEVELS["finished"]]
    receipt_at = {n: (data["receipt_of"].get(n) or {}).get("received_at") for n in names}
    out.append(_check("real_si", len(finished), _real_si_problems(finished, si_lines, receipt_at)))
    return out


def _checks_all():
    """The checks over all the records (MySQL finds the keys that break a rule), kept a while."""
    def keys(name, params=()):
        return [r["k"] for r in _rows(CHECK_SQL[name], params)]

    def make():
        counts = _rows(CHECK_SQL["counts"])[0]
        orders, lots = int(_num(counts["orders"])), int(_num(counts["lots"]))
        finished = _rows(CHECK_SQL["finished"], (LEVELS["finished"],))
        si_lines = _rows(SI_LINES_SQL, ("SI %", LEVELS["finished"]))
        return [_check("received_plus_scrap", orders, keys("received_plus_scrap")),
                _check("operations", orders, keys("operations")),
                _check("lots", lots, keys("lots_over") + keys("lots_early")),
                _check("material_cost", orders, keys("material_cost")),
                _check("real_si", len(finished),
                       _real_si_problems(finished, si_lines, {o["order_no"]: o["received_at"] for o in finished}))]
    return _cached(("checks",), make)


# ---------- overview() ----------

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


def _choices():
    """The filter choices: every finished product with simulated orders, the levels, the order-date range."""
    def make():
        rows = _rows(ORDER_SUMS_SQL, (None, None, None, None, "", ""))
        days = [d for r in rows for d in (_day(r["first_day"]), _day(r["last_day"])) if d]
        return {"date_from": _iso(min(days)) if days else None, "date_to": _iso(max(days)) if days else None}
    span = _cached(("span",), make)
    return {"products": _products(), "levels": [{"level": k, "label": v} for k, v in LEVELS.items()], **span}


def overview(product="", date_from="", date_to="", level="", checks=True):
    """The overview reply (see the module text). checks=False leaves the reconciliation checks out ([]) - over all
    the records they cost MySQL several seconds."""
    f = filters(product, date_from, date_to, level)
    missing = _missing()
    if missing:
        reply = _base(f, {"ready": False, "missing": missing})
        return {**reply, "choices": None, "tiles": None, "levels": [], "checks": [], "machines": []}
    if f["product"]:
        return _overview_product(f, checks)
    return _cached(("overview", f["from"], f["to"], f["level"], checks), lambda: _overview_all(f, checks))


def _tiles(orders_n, finished_n, finished_units, days, sums, lots, results, ncs, wip):
    """The tiles from the sums (the same for one product and for all)."""
    started, planned_m, actual_m = sums["started_qty"], sums["planned_material"], sums["actual_material"]
    planned_o, actual_o = sums["planned_ops"], sums["actual_ops"]
    return {
        "orders": orders_n, "finished_orders": finished_n, "finished_units": finished_units,
        "first_order_date": _iso(min(days)) if days else None, "last_order_date": _iso(max(days)) if days else None,
        "scrap_qty": int(sums["scrap_qty"]), "rework_qty": int(sums["rework_qty"]),
        "scrap_pct": _pct(sums["scrap_qty"], started),
        "material_lots_used": lots,
        "planned_material_inr": _r(planned_m), "actual_material_inr": _r(actual_m),
        "material_variance_inr": _r(actual_m - planned_m),
        "material_variance_pct": _pct(actual_m - planned_m, planned_m),
        "planned_operation_inr": _r(planned_o), "actual_operation_inr": _r(actual_o),
        "operation_variance_pct": _pct(actual_o - planned_o, planned_o),
        "scrap_material_inr": _r(sums["scrap_material"]),
        "inspection_results": results["n"],
        "first_pass_acceptance_pct": _pct(results["first_pass"], results["first_n"]),
        "ncs": ncs["ncs"], "open_ncs": ncs["open_ncs"], "wip_orders": wip,
    }


SUM_KEYS = (("planned_qty", "planned_qty"), ("started_qty", "started_qty"), ("good_qty", "good_qty"),
            ("scrap_qty", "scrap_qty"), ("rework_qty", "rework_qty"), ("planned_material", "planned_material_cost_inr"),
            ("actual_material", "actual_material_cost_inr"), ("planned_ops", "planned_operation_cost_inr"),
            ("actual_ops", "actual_operation_cost_inr"), ("scrap_material", "scrap_material_cost_inr"))


def _overview_product(f, checks):
    """One product: the same sums in Python on its records (_data_for)."""
    data = _data_for(f["product"])
    reply = _base(f, data)
    if not data["ready"]:
        return {**reply, "choices": None, "tiles": None, "levels": [], "checks": [], "machines": []}
    orders = _scope(data, f)
    names = {o["order_no"] for o in orders}
    finished = [o for o in orders if o["order_level"] == LEVELS["finished"]]
    results = [r for r in data["results"] if r["order_no"] in names]
    first = [r for r in results if int(r["attempt"]) == 1]
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    machines = defaultdict(int)
    for o in orders:
        for row in data["logs_of"].get(o["order_no"], []):
            if row.get("machine_id"):
                machines[row["machine_id"]] += 1
    sums = {key: sum(_num(o[column]) for o in orders) for key, column in SUM_KEYS}
    days = [_day(o["order_date"]) for o in orders if _day(o["order_date"])]
    wip = [o for o in orders if o["status"] not in CLOSED_STATUSES]
    tiles = _tiles(len(orders), len(finished), sum(int(o["good_qty"]) for o in finished), days, sums,
                   len({i["lot_no"] for i in data["issues"] if i["order_no"] in names}),
                   {"n": sum(int(r["n"]) for r in results),
                    "first_pass": sum(int(r["n"]) for r in first if r["result"] == "Pass"),
                    "first_n": sum(int(r["n"]) for r in first)},
                   {"ncs": len(ncs), "open_ncs": sum(1 for n in ncs if n["status"] == "Open")}, len(wip))
    own = [o for o in data["orders"] if o["product_code"] == f["product"]]
    found = []
    if checks:
        si_lines = _cached(("si", f["product"]), lambda: _rows(SI_LINES_PRODUCT_SQL, ("SI %", LEVELS["finished"],
                                                                                     f["product"])))
        found = _checks(data, own, si_lines)
    return {**reply, "choices": _choices(), "stock_date": _iso(data["stock_date"]), "tiles": tiles,
            "levels": _level_rows(orders), "checks": found,
            "machines": [{"machine_id": m, "operations": n} for m, n in sorted(machines.items())],
            "wip_note": WIP_NOTE if not wip else None}


def _overview_all(f, checks):
    """All products: MySQL works the sums out (GROUP BY / COUNT / SUM), one query per family."""
    reply = _base(f, {"ready": True, "missing": []})
    start, end = _iso(f["from"]), _iso(f["to"])
    label = LEVELS.get(f["level"], "")
    params = (start, start, end, end, label, label)
    whole = not (start or end or label)
    by_level = {r["order_level"]: r for r in _rows(ORDER_SUMS_SQL, params)}
    sums = {key: sum(_num(r[key]) for r in by_level.values()) for key, _column in SUM_KEYS}
    orders_n = int(sum(_num(r["orders"]) for r in by_level.values()))
    fin = by_level.get(LEVELS["finished"]) or {}
    days = [d for r in by_level.values() for d in (_day(r["first_day"]), _day(r["last_day"])) if d]
    results = (heavy(lambda: _rows(RESULT_SUMS_SQL, params)) or [{}])[0]
    ncs = (_rows(NC_SUMS_SQL, params) or [{}])[0]
    lots = (_rows(LOTS_USED_ALL_SQL) if whole else _rows(LOTS_USED_SQL, params) or [{}])[0]
    machines = _rows(MACHINES_ALL_SQL) if whole else _rows(MACHINES_SQL, params)
    wip = int(sum(_num(r["wip"]) for r in by_level.values()))
    tiles = _tiles(orders_n, int(_num(fin.get("orders"))), int(_num(fin.get("good_qty"))), days, sums,
                   int(_num(lots.get("lots"))),
                   {k: int(_num(results.get(k))) for k in ("n", "first_n", "first_pass")},
                   {k: int(_num(ncs.get(k))) for k in ("ncs", "open_ncs")}, wip)
    levels = []
    for key, name in LEVELS.items():
        r = by_level.get(name)
        if not r or not _num(r["orders"]):
            continue
        started, good = int(_num(r["started_qty"])), int(_num(r["good_qty"]))
        scrap, rework = int(_num(r["scrap_qty"])), int(_num(r["rework_qty"]))
        levels.append({"level": key, "label": name, "orders": int(_num(r["orders"])),
                       "planned_qty": int(_num(r["planned_qty"])), "started_qty": started, "good_qty": good,
                       "scrap_qty": scrap, "rework_qty": rework, "scrap_pct": _pct(scrap, started),
                       "yield_pct": _pct(good, started), "first_pass_yield_pct": _pct(good - rework, started)})
    return {**reply, "choices": _choices(), "stock_date": _iso(_stock_date()), "tiles": tiles, "levels": levels,
            "checks": _checks_all() if checks else [],
            "machines": [{"machine_id": m["machine_id"], "operations": int(_num(m["operations"]))} for m in machines],
            "wip_note": WIP_NOTE if not wip else None}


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


def _hours(start, end):
    return (end - start).total_seconds() / 3600 if isinstance(start, datetime.datetime) and isinstance(end, datetime.datetime) else None


# ---------- 15-Dec: shared helpers of journey.py (serials, release checks, documents, supply by lot) ----------

def _serial_list(product):
    """The serials of one product (light columns), kept like the other reads."""
    return _cached(("serials", product), lambda: _rows(SERIAL_LIST_SQL, (product,)))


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


SUPPLY_KEYS = (("purchase_order_lines", "sim_purchase_order_lines"), ("goods_receipts", "sim_goods_receipts"),
               ("incoming_inspections", "sim_incoming_inspections"),
               ("outside_processing", "sim_outside_process_orders"), ("invoices", "sim_supplier_invoices"))


def _supply_read(lot_nos):
    found = _found()
    out = {"missing": [t for t in SUPPLY_TABLES if t not in found], "by_lot": {}}
    names = list(SUPPLY_READS)
    rows = together(*[lambda name=name: _rows_in(SUPPLY_READS[name], lot_nos) if name in found else []
                      for name in names],
                    lambda: _rows(SUBCONTRACTORS_SQL) if "sim_subcontractors" in found else [])
    out.update(zip(names, rows))
    out["sim_subcontractors"] = rows[-1]
    for _key_name, name in SUPPLY_KEYS:
        for row in out[name]:
            if row.get("lot_no"):
                out["by_lot"].setdefault(row["lot_no"], {}).setdefault(name, []).append(row)
    out["vendor"] = {v["vendor_id"]: v.get("vendor_name") for v in out["sim_subcontractors"]}
    return out


def _supply(lot_nos=()):
    """The supply paths' rows of these lots, by lot (kept a while); "missing" names the supply tables not there."""
    lots = tuple(sorted({lot for lot in lot_nos if lot}))
    return _cached(("supply", lots), lambda: _supply_read(lots))


DOC_PREFIXES = (("DRG-", "drawing"), ("WI-", "work_instruction"), ("MTC-", "material_certificate"),
                ("TR-", "test_report"), ("SPEC-", "specification"), ("TPR-", "test_procedure"),
                ("CC-", "calibration_certificate"), ("TRV-", "traveler"), ("SPA-", "supplier_approval"))


def _doc_kind(doc_no):
    return next((kind for prefix, kind in DOC_PREFIXES if doc_no.startswith(prefix)), None)
