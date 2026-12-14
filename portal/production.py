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
filters are applied in Python on the rows read, so no value a user typed ever reaches the SQL. The views are in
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
                             -> where it was used, up to the finished product (backwards)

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
                     "sim_inspection_results", "sim_nonconformances", "sim_production_receipts")
BOM_TABLES = ("sim_items", "sim_bom_headers", "sim_mbom_lines", "sim_mbom_substitutes", "sim_suppliers")
TABLES = PRODUCTION_TABLES + BOM_TABLES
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
NO_LOT = "There is no lot {lot} in the production records."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
LOT_NO = re.compile(r"(?:FL|LOT)-[A-Z0-9][A-Z0-9._-]{0,39}")
LOT_QUERY = re.compile(r"[A-Z0-9._-]{0,40}")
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
    "boms": ("SELECT bom_id, parent_item_code, revision, effective_from, effective_to, status, change_note "
             "FROM sim_bom_headers WHERE bom_type = %s ORDER BY parent_item_code, effective_from"),
    "lines": ("SELECT bom_id, line_no, component_item_code, role, qty_per, uom, scrap_pct, gross_qty_per "
              "FROM sim_mbom_lines ORDER BY bom_id, line_no"),
    "substitutes": "SELECT bom_id, line_no, substitute_item_code, ratio FROM sim_mbom_substitutes ORDER BY bom_id, line_no",
    "suppliers": "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id",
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
    for name in ("issues", "logs", "ncs", "results"):
        by = defaultdict(list)
        for row in data[name]:
            by[row["order_no"]].append(row)
        data[f"{name}_of"] = by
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
    reply["documents"], reply["documents_problem"] = _documents(targets)
    return reply
