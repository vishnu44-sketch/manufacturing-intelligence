"""The bill-of-materials replies (15-Dec): read-only replies from the SYNTHETIC BOM demo of SS Manufacturing (a generic
trochoid pump maker - every sim_ row is generated, none is real engineering data of any company).

ml/bom_demo.py writes the item master, the product families and variants, the BOM headers (EBOM = design, MBOM =
production) with their approval and engineering change, the design and production BOM lines, the EBOM -> MBOM map,
the substitutes, the planning data and the suppliers into ss_gold as sim_* tables (docs_design/bom_demo_data_model.md,
section 9 for the 15-Dec additions). ml/supply_demo.py adds the subcontractors (sim_subcontractors) and
ml/production_demo.py the production orders, the frozen order requirements, the serials and the as-built lines.

This module only READS them, with fixed SQL and driver parameters through warehouse.run_select_params as the
read-only user - no AI call, nothing written. The BOM tables are read whole and kept CACHE_SECONDS (clear_cache()
forgets them); the per-product counts of the production records are kept the same time. Every sum is worked out in
Python with ml/material_plan.py (unit_factor, gross_qty, is_approved). No address of its own (18-Dec): the Product
Lifecycle page (journey.py) and the Knowledge graph (graph_bom.py) call it.

products(q)                            the products that match q
explosion(product, date, qty, order)   e.g. product='FG00849', date='YYYY-MM-DD', qty=N  (or order='PO-TP-0001')

Rules
- Only an APPROVED revision is ever used (material_plan.is_approved; a status 'Proposed' / 'Draft' / 'Rejected' /
  'Withdrawn' is never used either). On a date the revision used is the approved one with effective_from <= date <=
  effective_to (open end = still valid), the newest when several fit. A proposed revision is shown in "revisions"
  with used false and the note "Not used: proposed, waiting for approval".
- The explosion goes through the MANUFACTURING BOM, level by level, parents first. A line needs
  qty_per x unit factor per parent (net) and qty_per x (1 + scrap_pct / 100) x unit factor (gross). Unit factor = 1
  when the line's unit is the item's unit, else a known conversion (material_plan.UNIT_CONVERSIONS: g/kg, ml/l,
  mm/cm/m). A line without a conversion is an issue ('unit_mismatch'): its quantity is not counted and nothing under
  it is exploded - never a guess. A made item (make_or_buy 'Make') is exploded further with its GROSS quantity.
- Raw-material requirements = the raw stock the MANUFACTURED parts (machined components) need: worked out from their
  MBOM lines (machined quantity x gross quantity per piece), never copied from the production records. whole_pieces =
  the requirement rounded UP (an order starts a whole raw kit).
- Sourcing requirements = the BOUGHT items of the explosion (make_or_buy 'Buy'), summed per item and grouped by their
  supply policy (sim_items.supply_policy): 'Buy' (the supplier delivers the finished item to our stores),
  'Buy + outside process' (bought, then stress relieved at a subcontractor), 'Buy, direct to subcontractor' (the bar
  supplier delivers to the heat treater, who anneals it and delivers it to us). Supplier and lead time from
  sim_item_planning, the subcontractor, its operation and turnaround from sim_subcontractors.
- checks: the numbers reconcile (see CHECK_LABELS): approved revisions only, units, gross = qty x (1 + scrap %),
  bought explosion = sum over the paths, raw stock = explosion of the raw stock, qty N = N x qty 1, EBOM -> MBOM map,
  cost roll-up of the made items, every component known; with an order: its frozen lines = the explosion.

Errors: a value that cannot be one raises BadRequest (400); a product / order that is not there NotFound
(404); MySQL down raises Unavailable (503 MYSQL_DOWN). Without the BOM tables (or tables made before 15-Dec, without
the approval columns) every reply is ready false with not_ready (the missing tables / columns and the command) -
never a 500. The production records (instances) are optional: without them their counts are 0 with
instances.missing_tables named. Every reply says "synthetic": true and carries SYNTHETIC_NOTE.

Reply shapes (every key is always there; lists may be empty):

Common to every reply:
  {"ready": bool, "synthetic": true, "error": str|null, "note": str,
   "not_ready": null | {"text", "command", "missing_tables": [str], "missing_columns": [str]}}

products(q)  ->  common + {
  "q": str, "total": int (products that match), "shown": int, "truncated": bool,
  "families": [{"family_code", "family_name", "product_category", "subassembly_name", "products": int}],
  "products": [{"product_code", "description", "family_code", "family_name", "series", "frame_no", "suffix",
                "power_kw", "size_class", "subassembly_code", "pilot": bool,
                "revisions": {"ebom": int, "mbom": int, "approved": int, "proposed": int, "letters": [str]},
                "released_revision": str|null (the newest approved MBOM revision), "has_proposed": bool}]}

explosion(product='FG00849', date='2026-12-15', qty=1) (or order='PO-TP-0001': product, qty = its planned qty and
date = its order date)  ->  common + {
  "request": {"product", "date", "qty", "order"},
  "product": {"product_code", "description", "family_code", "family_name", "series", "frame_no", "suffix",
              "power_kw", "size_class", "subassembly_code", "pilot"},
  "counts": {
     "bom_structures": {"total", "ebom", "mbom", "approved", "proposed",
                        "by_level": [{"level": "finished"|"subassembly"|"machined", "label", "items", "total",
                                      "ebom", "mbom", "approved", "proposed"}], "note"},
     "stage_views": [{"key", "name", "kind": "Defined"|"Calculated"|"Recorded", "source", "has_data": bool,
                      "rows": int, "note"}]   (6: design_bom, raw_material_requirements, sourcing_requirements,
                                               manufacturing_bom, production_order_bom, as_built_bom),
     "instances": {"production_orders": int, "orders_by_level": {"finished", "subassembly", "machined"},
                   "orders_by_bom": [{"bom_id", "revision", "level", "orders", "planned_qty"}],
                   "first_order_date", "last_order_date", "requirement_lines": int, "serials": int,
                   "serials_by_status": {status: int}, "as_built_lines": int, "missing_tables": [str], "note"}},
  "ebom": {"bom_id", "revision", "tree": node|null},  "mbom": {"bom_id", "revision", "tree": node|null},
     node = {"item_code", "description", "item_type", "make_or_buy", "supply_policy", "uom", "std_cost_inr",
             "line": null (the top) | {"bom_id", "line_no", "role", "qty_per", "uom", "unit_factor", "scrap_pct",
                                      "gross_qty_per", "has_substitute", "substitutes": [{"item_code", "ratio"}]},
             "qty_per_product": float|null (gross, per one product; EBOM: net), "qty": float|null (for the qty asked),
             "bom": null | {"bom_id", "bom_type", "revision", "status", "approval_status", "effective_from",
                            "effective_to", "change_no"},
             "note": str|null, "children": [node]}
  "revisions": [{"parent_item_code", "description", "level", "bom_type", "bom_id", "revision", "effective_from",
                 "effective_to", "status", "approval_status", "approved_by", "approved_at", "change_no",
                 "change_title", "change_note", "used": bool, "use_note"}],
  "map": [{"mbom_bom_id", "mbom_line_no", "ebom_bom_id", "ebom_line_no", "parent_item_code", "revision",
           "component_item_code", "relation": "Same item"|"Manufacturing only", "note"}],
  "explosion": {"qty", "date",
                "lines": [{"level", "path": [codes from the product down to the parent], "parent_item_code",
                           "component_item_code", "description", "item_type", "make_or_buy", "supply_policy",
                           "bom_id", "revision", "line_no", "role", "qty_per", "line_uom", "item_uom",
                           "unit_factor", "scrap_pct", "gross_qty_per", "parent_qty", "net_qty", "scrap_qty",
                           "gross_qty", "std_cost_inr", "value_inr"}],
                "components": [{"item_code", "description", "item_type", "make_or_buy", "supply_policy", "uom",
                                "levels": [int], "lines", "net_qty", "gross_qty", "std_cost_inr", "value_inr"}],
                "by_level": [{"level", "lines", "items", "gross_qty"}],
                "totals": {"lines", "components", "made_items", "bought_items", "material_cost_inr",
                           "material_cost_per_unit_inr"}},
  "raw_materials": {"lines": [{"machined_item_code", "machined_description", "machined_qty", "raw_item_code",
                               "raw_description", "material", "bom_id", "revision", "qty_per", "uom", "scrap_pct",
                               "gross_qty_per", "required_qty", "whole_pieces", "supply_policy"}],
                    "by_item": [{"raw_item_code", "raw_description", "material", "uom", "supply_policy",
                                 "required_qty", "whole_pieces", "machined_items": [str]}], "note"},
  "sourcing": {"paths": [{"key": "buy"|"outside_process"|"direct", "path", "description", "items": int,
                          "total_qty", "value_inr",
                          "lines": [{"item_code", "description", "item_type", "material", "uom", "qty",
                                     "supplier_id", "supplier_name", "lead_time_days", "lead_time_source",
                                     "min_order_qty", "order_multiple", "subcontractor_id", "subcontractor_name",
                                     "operation", "turnaround_days_max", "total_lead_days", "std_cost_inr",
                                     "value_inr", "used_in": [str]}]}],
               "totals": {"items", "qty", "value_inr"}},
  "order": null | {"order_no", "order_level", "item_code", "bom_id", "revision", "planned_qty", "good_qty",
                   "order_date", "frozen_lines": [{"line_no", "component_item_code", "qty_per", "scrap_pct",
                   "gross_qty_per", "uom", "required_qty", "explosion_qty", "difference"}]},
  "issues": [{"code", "item_code", "text"}],
  "checks": [{"key", "label", "ok": bool, "checked": int, "problems": int, "detail"}],
  "definitions": {name: text}}
"""
import datetime
import decimal
import logging
import math
import re
import threading
import time
from collections import defaultdict

from ml import material_plan

from . import production
from .rag import warehouse

log = logging.getLogger(__name__)

BOM_TABLES = ("sim_items", "sim_product_variants", "sim_product_families", "sim_bom_headers",
              "sim_engineering_changes", "sim_ebom_lines", "sim_mbom_lines", "sim_mbom_substitutes",
              "sim_ebom_mbom_map", "sim_item_planning", "sim_suppliers")
SUPPLY_TABLE = "sim_subcontractors"          # optional (ml/supply_demo.py): who does the outside process
INSTANCE_TABLES = ("sim_production_orders", "sim_order_requirements", "sim_serials", "sim_as_built_lines")
NEEDED_COLUMNS = {"sim_bom_headers": ("approval_status", "approved_by", "approved_at", "change_no"),
                  "sim_items": ("supply_policy",)}
GENERATE_COMMAND = "python ml/bom_demo.py"
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 200_000
PRODUCT_LIST_LIMIT = 200
MAX_QTY = 1_000_000
MONEY_TOL = 0.011

FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
RAW = "Raw stock"
MAKE, BUY = material_plan.MAKE, material_plan.BUY
LEVELS = {"finished": FINISHED, "subassembly": SUBASSEMBLY, "machined": MACHINED}
LEVEL_KEY = {label: key for key, label in LEVELS.items()}
NOT_USABLE_STATUSES = ("Proposed", "Draft", "Rejected", "Withdrawn")
PATH_BUY, PATH_OSP, PATH_DIRECT = "Buy", "Buy + outside process", "Buy, direct to subcontractor"
PATHS = {"buy": PATH_BUY, "outside_process": PATH_OSP, "direct": PATH_DIRECT}
PATH_TEXT = {
    PATH_BUY: "The supplier makes the item from its own material, delivers it to SS Manufacturing stores and "
              "invoices it.",
    PATH_OSP: "Bought and received at our stores, then OUR material is sent to a subcontractor for stress relieving "
              "before it is machined.",
    PATH_DIRECT: "The bar supplier delivers straight to a heat-treat subcontractor, who anneals it and delivers it to "
                 "our stores.",
}
# the outside process of a path when sim_subcontractors is not there (the same as ml/bom_demo.py)
OPERATION_OF_PATH = {PATH_OSP: "Stress relieving", PATH_DIRECT: "Annealing"}

MYSQL_DOWN = "The bill-of-materials data (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The synthetic bill of materials has not been generated yet (or was made before 15-Dec, without the "
             "approval columns), so there is nothing to show. An admin makes it with: python ml/bom_demo.py.")
SYNTHETIC_NOTE = ("Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering "
                  "changes, suppliers, lead times and quantities are project assumptions generated for the "
                  "demonstration. They are not the engineering data of any real company or product.")
INSTANCE_NOTE = ("Instances are the simulated production records (ml/production_demo.py): orders, the BOM lines "
                 "frozen on each order, the serials of the finished pumps and what each one consumed.")
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_DATE = "Give the date as YYYY-MM-DD, e.g. 2026-12-15."
BAD_QTY = f"Give a quantity above 0 and at most {MAX_QTY:,}, e.g. 1 or 50."
BAD_ORDER = "Choose a finished-product order number, e.g. PO-TP-0001."
BAD_QUERY = "Type up to 40 letters, digits, spaces or - . _ / to search."
NO_PRODUCT = "{product} is not a finished product of the bill-of-materials demo."
NO_ORDER = "There is no production order {order} in the production records."
NOT_FINISHED_ORDER = "{order} is a {level} order; choose a finished-product order, e.g. PO-TP-0001."
ORDER_OTHER_PRODUCT = "Order {order} makes {item}, not {product}."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
ORDER_NO = re.compile(r"[A-Z0-9][A-Z0-9._-]{0,29}")
QUERY = re.compile(r"[A-Za-z0-9 ._/-]{0,40}")
QTY_TEXT = re.compile(r"\d{1,7}(?:\.\d{1,4})?")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")

ISSUE_TEXT = {
    "missing_item": "{item} is a BOM component but not in the item master: its unit, type and price are unknown.",
    "unit_mismatch": "{item}: the BOM line is in '{line_uom}', the item in '{item_uom}' and there is no conversion; "
                     "its quantity is not counted.",
    "missing_bom": "{item} is made in the plant but has no approved manufacturing BOM effective on {date}: its "
                   "components are not in the explosion.",
    "bom_cycle": "The BOM has a loop at {item}: it is not exploded further.",
    "missing_price": "{item} has no standard cost: its value is not in the material cost.",
}
CHECK_LABELS = {
    "approved_only": "Only approved revisions are used (a proposed revision never)",
    "units": "Every line's unit is its item's unit, or has a known conversion",
    "gross_formula": "Gross quantity per parent = qty x (1 + scrap %) on every line used",
    "paths_add_up": "Bought items in the explosion = the sum over the three supply paths",
    "raw_from_mbom": "Raw-material requirements = the explosion of the raw stock under the machined parts",
    "scales_with_qty": "The explosion for the quantity asked = that quantity x the explosion for 1",
    "ebom_mbom_map": "Every design BOM line maps to one manufacturing BOM line, and every MBOM line used is mapped",
    "cost_rollup": "Standard cost of each made item = its MBOM lines x the components' standard costs",
    "components_known": "Every component is in the item master and every made item has an effective MBOM",
    "order_frozen": "The order's frozen requirement lines = the explosion for its planned quantity",
}
DEFINITIONS = {
    "net_qty": "Net quantity = parent quantity x qty per parent x unit factor (no scrap).",
    "gross_qty": "Gross quantity = parent quantity x qty per parent x (1 + scrap % / 100) x unit factor. A made item "
                 "passes its GROSS quantity down to its own components.",
    "unit_factor": "Unit factor = 1 when the line's unit is the item's unit, else the conversion (g -> kg 0.001, "
                   "ml -> l 0.001, mm -> m 0.001, cm -> m 0.01 and back). No conversion: the line is not counted.",
    "revision": "The revision used on a date is the APPROVED one effective then (effective_from <= date <= "
                "effective_to). A proposed revision is shown but never used.",
    "raw_materials": "Raw-material requirement = machined quantity x the raw stock's gross quantity per piece, from "
                     "the machined part's MBOM. Whole pieces = rounded up (an order starts a whole raw kit).",
    "sourcing": "Sourcing requirement = the bought items of the explosion, summed per item, grouped by supply policy. "
                "Total lead days = supplier lead time + the subcontractor's longest turnaround (outside process).",
    "material_cost": "Material cost = the bought items' gross quantities x their standard cost (no labour, no "
                     "overhead).",
    "stage_views": "Defined = stored BOM data; Calculated = worked out here from the MBOM; Recorded = simulated "
                   "production records.",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such product, order or change."""


def today():
    """Today's date (its own function so a test can set the day)."""
    return datetime.date.today()


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND LEFT(table_name, 4) = 'sim_'")
COLUMNS_SQL = ("SELECT table_name AS table_name, column_name AS name FROM information_schema.columns "
               "WHERE table_schema = %s AND table_name IN (%s, %s)")
READS = {
    "items": ("SELECT item_code, description, item_type, make_or_buy, supply_policy, uom, material, low_level_code, "
              "std_cost_inr FROM sim_items ORDER BY item_code"),
    "variants": ("SELECT product_code, product_description, family_code, series, frame_no, suffix, power_kw, "
                 "size_class, subassembly_code, pilot FROM sim_product_variants ORDER BY product_code"),
    "families": ("SELECT family_code, family_name, product_category, subassembly_name FROM sim_product_families "
                 "ORDER BY family_code"),
    "headers": ("SELECT bom_id, bom_type, parent_item_code, revision, effective_from, effective_to, status, "
                "change_note, approval_status, approved_by, approved_at, change_no FROM sim_bom_headers "
                "ORDER BY parent_item_code, bom_type, effective_from, revision"),
    "changes": ("SELECT change_no, title, reason, change_type, affected_bom_count, approval_status, approved_by, "
                "approved_at, effective_from, source FROM sim_engineering_changes ORDER BY change_no"),
    "ebom": ("SELECT bom_id, line_no, component_item_code, role, qty_per, uom FROM sim_ebom_lines "
             "ORDER BY bom_id, line_no"),
    "mbom": ("SELECT bom_id, line_no, component_item_code, role, qty_per, uom, scrap_pct, gross_qty_per, "
             "has_substitute FROM sim_mbom_lines ORDER BY bom_id, line_no"),
    "substitutes": ("SELECT bom_id, line_no, priority, substitute_item_code, ratio FROM sim_mbom_substitutes "
                    "ORDER BY bom_id, line_no, priority"),
    "map": ("SELECT mbom_bom_id, mbom_line_no, ebom_bom_id, ebom_line_no, relation, note FROM sim_ebom_mbom_map "
            "ORDER BY mbom_bom_id, mbom_line_no"),
    "planning": ("SELECT item_code, supplier_id, lead_time_days, lead_time_source, min_order_qty, order_multiple "
                 "FROM sim_item_planning ORDER BY item_code"),
    "suppliers": "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id",
}
# 18-Dec (speed): explosion() reads only the product's BOM tree (_data_for): the headers of the made items under it,
# their lines, substitutes and EBOM-MBOM map, and the items, variants and planning rows they name - by key, in chunks of
# IN_CHUNK (the {marks} are only '%s' placeholders). The whole-table read (_data) stays for products() and graph_bom.
IN_CHUNK = 400
SCOPE_READS = {
    "headers": READS["headers"].replace(" ORDER BY", " WHERE parent_item_code IN ({marks}) ORDER BY"),
    "ebom": READS["ebom"].replace(" ORDER BY", " WHERE bom_id IN ({marks}) ORDER BY"),
    "mbom": READS["mbom"].replace(" ORDER BY", " WHERE bom_id IN ({marks}) ORDER BY"),
    "substitutes": READS["substitutes"].replace(" ORDER BY", " WHERE bom_id IN ({marks}) ORDER BY"),
    "map": READS["map"].replace(" ORDER BY", " WHERE mbom_bom_id IN ({marks}) ORDER BY"),
    "items": READS["items"].replace(" ORDER BY", " WHERE item_code IN ({marks}) ORDER BY"),
    "variants": READS["variants"].replace(" ORDER BY", " WHERE product_code IN ({marks}) ORDER BY"),
    "planning": READS["planning"].replace(" ORDER BY", " WHERE item_code IN ({marks}) ORDER BY"),
}
SCOPE_WHOLE = ("families", "changes", "suppliers")          # a few rows each
# products(): the finished products' variants, items and BOM headers only
CATALOG_READS = {
    "variants": READS["variants"], "families": READS["families"],
    "items": READS["items"].replace(" ORDER BY", " WHERE item_code IN (SELECT product_code FROM sim_product_variants) "
                                                 "ORDER BY"),
    "headers": READS["headers"].replace(" ORDER BY", " WHERE parent_item_code IN (SELECT product_code FROM "
                                                     "sim_product_variants) ORDER BY"),
}
SUBCONTRACTORS_SQL = ("SELECT vendor_id, vendor_name, service, supply_policy, osp_path, turnaround_days_min, "
                      "turnaround_days_max FROM sim_subcontractors ORDER BY vendor_id")
# the production records of one finished product (its order trees)
_TREE = ("SELECT t.order_no FROM sim_production_orders t WHERE t.item_code = %s AND t.order_level = %s")
ORDERS_SQL = ("SELECT o.order_no, o.order_level, o.bom_id, o.planned_qty, o.order_date FROM sim_production_orders o "
              f"WHERE o.top_order_no IN ({_TREE}) ORDER BY o.order_no")
REQUIREMENTS_SQL = ("SELECT COUNT(*) AS n FROM sim_order_requirements r JOIN sim_production_orders o "
                    f"ON o.order_no = r.order_no WHERE o.top_order_no IN ({_TREE})")
SERIALS_SQL = "SELECT status, COUNT(*) AS n FROM sim_serials WHERE item_code = %s GROUP BY status ORDER BY status"
AS_BUILT_SQL = ("SELECT COUNT(*) AS n FROM sim_as_built_lines a JOIN sim_serials s ON s.serial_no = a.serial_no "
                "WHERE s.item_code = %s")
ORDER_SQL = ("SELECT order_no, order_level, item_code, top_order_no, bom_id, planned_qty, good_qty, order_date "
             "FROM sim_production_orders WHERE order_no = %s")
FROZEN_SQL = ("SELECT line_no, component_item_code, qty_per, scrap_pct, gross_qty_per, uom, planned_qty, "
              "required_qty FROM sim_order_requirements WHERE order_no = %s ORDER BY line_no")

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept reads (tests; newly generated data shows at once)."""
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
    """A MySQL value for the sums: Decimal -> float; 'YYYY-MM-DD' -> date, 'YYYY-MM-DD HH:MM:SS' -> datetime (SQLite
    gives text)."""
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
        log.warning("BOM: the bill-of-materials data could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def tables():
    """The sim_ tables of ss_gold this user can see (read fresh)."""
    return {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}


def _num(value):
    return float(value) if value not in (None, "") else 0.0


def _opt(value):
    return None if value in (None, "") else float(value)


def _r(value, places=4):
    return None if value is None else round(float(value), places)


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


def _read():
    """Every BOM row the views need, with the lookups; {"ready": False, ...} when tables / columns are missing."""
    found = tables()
    missing = [t for t in BOM_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "missing_columns": [], "found": found}
    columns = defaultdict(set)
    for row in _rows(COLUMNS_SQL, (warehouse.database_name(), *NEEDED_COLUMNS)):
        columns[str(row["table_name"]).lower()].add(str(row["name"]).lower())
    lacking = [f"{t}.{c}" for t, names in NEEDED_COLUMNS.items() for c in names if c not in columns[t]]
    if lacking:
        return {"ready": False, "missing": [], "missing_columns": lacking, "found": found}
    data = {"ready": True, "missing": [], "missing_columns": [], "found": found}
    for name, sql in READS.items():
        data[name] = _rows(sql)
    data["subcontractors"] = _rows(SUBCONTRACTORS_SQL) if SUPPLY_TABLE in found else []
    _index(data)
    return data


def _index(data):
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["variant"] = {v["product_code"]: v for v in data["variants"]}
    data["family"] = {f["family_code"]: f for f in data["families"]}
    data["change"] = {c["change_no"]: c for c in data["changes"]}
    data["header"] = {h["bom_id"]: h for h in data["headers"]}
    data["headers_of"] = defaultdict(list)
    for h in data["headers"]:
        data["headers_of"][(h["parent_item_code"], h["bom_type"])].append(h)
    for name in ("ebom", "mbom"):
        by = defaultdict(list)
        for line in data[name]:
            by[line["bom_id"]].append(line)
        data[f"{name}_lines"] = by
    data["subs"] = defaultdict(list)
    for s in data["substitutes"]:
        data["subs"][(s["bom_id"], int(s["line_no"]))].append(s)
    data["map_of"] = {(m["mbom_bom_id"], int(m["mbom_line_no"])): m for m in data["map"]}
    data["mapped_ebom"] = defaultdict(list)
    for m in data["map"]:
        if m.get("ebom_bom_id"):
            data["mapped_ebom"][(m["ebom_bom_id"], int(m["ebom_line_no"]))].append(m)
    data["plan"] = {p["item_code"]: p for p in data["planning"]}
    data["supplier"] = {s["supplier_id"]: s["supplier_name"] for s in data["suppliers"]}
    data["vendor_of_path"] = {s["supply_policy"]: s for s in data["subcontractors"]}


def _data():
    """The cached read (Unavailable when MySQL is down)."""
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _rows_in(name, keys):
    keys = sorted({k for k in keys if k not in (None, "")})
    out = []
    for start in range(0, len(keys), IN_CHUNK):
        part = keys[start:start + IN_CHUNK]
        out += _rows(SCOPE_READS[name].format(marks=", ".join(["%s"] * len(part))), part)
    return out


def _read_for(product):
    """The BOM rows of one product's tree (every revision of either type, down to the bought items) with the same
    lookups as _read()."""
    found = tables()
    missing = [t for t in BOM_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "missing_columns": [], "found": found}
    columns = defaultdict(set)
    for row in _rows(COLUMNS_SQL, (warehouse.database_name(), *NEEDED_COLUMNS)):
        columns[str(row["table_name"]).lower()].add(str(row["name"]).lower())
    lacking = [f"{t}.{c}" for t, names in NEEDED_COLUMNS.items() for c in names if c not in columns[t]]
    if lacking:
        return {"ready": False, "missing": [], "missing_columns": lacking, "found": found}
    data = {"ready": True, "missing": [], "missing_columns": [], "found": found,
            **{name: [] for name in ("headers", "ebom", "mbom", "substitutes", "map")}}
    seen, todo = set(), {product}
    while todo:
        seen |= todo
        headers = _rows_in("headers", todo)
        data["headers"] += headers
        ebom = [h["bom_id"] for h in headers if h["bom_type"] == "EBOM"]
        mbom = [h["bom_id"] for h in headers if h["bom_type"] == "MBOM"]
        lines = production.together(lambda: _rows_in("ebom", ebom), lambda: _rows_in("mbom", mbom),
                                    lambda: _rows_in("substitutes", mbom), lambda: _rows_in("map", mbom))
        for name, rows in zip(("ebom", "mbom", "substitutes", "map"), lines):
            data[name] += rows
        todo = {line["component_item_code"] for part in lines[:2] for line in part} - seen
    codes = seen | {s["substitute_item_code"] for s in data["substitutes"]}
    names = ("items", "variants", "planning", *SCOPE_WHOLE, "subcontractors")
    found_rows = production.together(
        lambda: _rows_in("items", codes), lambda: _rows_in("variants", {product}),
        lambda: _rows_in("planning", codes),
        *[lambda name=name: _cached(("whole", name), lambda: _rows(READS[name])) for name in SCOPE_WHOLE],
        lambda: _rows(SUBCONTRACTORS_SQL) if SUPPLY_TABLE in found else [])
    data.update(zip(names, found_rows))
    _index(data)
    return data


def _catalog_read():
    found = tables()
    missing = [t for t in BOM_TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "missing_columns": [], "found": found}
    data = {"ready": True, "missing": [], "missing_columns": [], "found": found,
            **{name: [] for name in READS}, "subcontractors": []}
    for name, sql in CATALOG_READS.items():
        data[name] = _rows(sql)
    _index(data)
    return data


def _catalog():
    """The finished products with their variants and BOM headers (products(); kept a while)."""
    return _cached(("catalog",), _catalog_read, ok=lambda d: d["ready"])


def _data_for(product):
    """One product's BOM tree (kept a while; Unavailable when MySQL is down)."""
    return _cached(("scope", product), lambda: _read_for(product), ok=lambda d: d["ready"])


# ---------- small helpers ----------

def _base(data):
    ready = bool(data and data["ready"])
    return {"ready": ready, "synthetic": True, "error": None, "note": SYNTHETIC_NOTE,
            "not_ready": None if ready else {
                "text": NOT_READY, "command": GENERATE_COMMAND,
                "missing_tables": list(data["missing"]) if data else list(BOM_TABLES),
                "missing_columns": list(data["missing_columns"]) if data else []}}


def _code(value, pattern, message, required=False):
    text = (value or "").strip().upper()
    if (required and not text) or (text and not pattern.fullmatch(text)):
        raise BadRequest(message)
    return text


def _date(value):
    text = (value or "").strip()
    if not text:
        return today()
    if not DAY.fullmatch(text):
        raise BadRequest(BAD_DATE)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise BadRequest(BAD_DATE) from exc


def _qty(value):
    text = str(value if value is not None else "").strip()
    if not text:
        return 1.0
    if not QTY_TEXT.fullmatch(text):
        raise BadRequest(BAD_QTY)
    qty = float(text)
    if qty <= 0 or qty > MAX_QTY:
        raise BadRequest(BAD_QTY)
    return qty


def usable(header):
    """True when a BOM revision may be used: approved (material_plan.is_approved) and its status is not one that is
    never used ('Proposed', 'Draft', 'Rejected', 'Withdrawn')."""
    return material_plan.is_approved(header) and (header.get("status") or "") not in NOT_USABLE_STATUSES


def effective(data, parent, bom_type, day):
    """The usable revision of parent and type effective on day (the newest effective_from when several fit), or
    None."""
    fit = [h for h in data["headers_of"].get((parent, bom_type), ())
           if usable(h) and _day(h["effective_from"]) and _day(h["effective_from"]) <= day
           and (h.get("effective_to") is None or day <= _day(h["effective_to"]))]
    return max(fit, key=lambda h: _day(h["effective_from"])) if fit else None


def _newest_usable(data, parent, bom_type):
    fit = [h for h in data["headers_of"].get((parent, bom_type), ()) if usable(h)]
    return max(fit, key=lambda h: _day(h["effective_from"])) if fit else None


def _item_fields(data, code):
    item = data["item"].get(code) or {}
    return {"item_code": code, "description": item.get("description"), "item_type": item.get("item_type"),
            "make_or_buy": item.get("make_or_buy"), "supply_policy": item.get("supply_policy"),
            "uom": item.get("uom"), "std_cost_inr": _r(item.get("std_cost_inr"), 2)}


def _made(data, code):
    return (data["item"].get(code) or {}).get("make_or_buy") == MAKE


def _bom_fields(h):
    return None if not h else {
        "bom_id": h["bom_id"], "bom_type": h["bom_type"], "revision": h["revision"], "status": h.get("status"),
        "approval_status": h.get("approval_status"), "effective_from": _iso(h["effective_from"]),
        "effective_to": _iso(h.get("effective_to")), "change_no": h.get("change_no")}


def _product_fields(data, code):
    v = data["variant"].get(code) or {}
    family = data["family"].get(v.get("family_code")) or {}
    item = data["item"].get(code) or {}
    return {"product_code": code, "description": v.get("product_description") or item.get("description"),
            "family_code": v.get("family_code"), "family_name": family.get("family_name"),
            "series": v.get("series"), "frame_no": v.get("frame_no"), "suffix": v.get("suffix"),
            "power_kw": _opt(v.get("power_kw")), "size_class": v.get("size_class"),
            "subassembly_code": v.get("subassembly_code"), "pilot": v.get("pilot") == "Y"}


def _checks_list():
    out = []

    def add(key, checked, problems, detail):
        out.append({"key": key, "label": CHECK_LABELS[key], "ok": not problems, "checked": checked,
                    "problems": len(problems),
                    "detail": detail if not problems else f"{detail} Not met: {', '.join(problems[:5])}"
                    + (" ..." if len(problems) > 5 else "")})
    return out, add


# ---------- products() ----------

def _revision_counts(data, code):
    rows = data["headers_of"].get((code, "EBOM"), []) + data["headers_of"].get((code, "MBOM"), [])
    newest = _newest_usable(data, code, "MBOM")
    return ({"ebom": sum(1 for h in rows if h["bom_type"] == "EBOM"),
             "mbom": sum(1 for h in rows if h["bom_type"] == "MBOM"),
             "approved": sum(1 for h in rows if usable(h)), "proposed": sum(1 for h in rows if not usable(h)),
             "letters": sorted({h["revision"] for h in rows})},
            newest["revision"] if newest else None)


def products(q=""):
    """The products() reply (see the module text)."""
    text = (q or "").strip()
    if not QUERY.fullmatch(text):
        raise BadRequest(BAD_QUERY)
    data = _catalog()
    reply = {**_base(data), "q": text, "total": 0, "shown": 0, "truncated": False, "families": [], "products": []}
    if not data["ready"]:
        return reply
    needle = text.upper()
    found = []
    for v in data["variants"]:
        family = data["family"].get(v["family_code"]) or {}
        if needle and not any(needle in str(t or "").upper() for t in
                              (v["product_code"], v.get("product_description"), family.get("family_name"),
                               v.get("subassembly_code"))):
            continue
        found.append(v)
    rows = []
    for v in found[:PRODUCT_LIST_LIMIT]:
        counts, released = _revision_counts(data, v["product_code"])
        rows.append({**_product_fields(data, v["product_code"]), "revisions": counts,
                     "released_revision": released, "has_proposed": counts["proposed"] > 0})
    per_family = defaultdict(int)
    for v in found:
        per_family[v["family_code"]] += 1
    reply.update(total=len(found), shown=len(rows), truncated=len(found) > PRODUCT_LIST_LIMIT, products=rows,
                 families=[{"family_code": f["family_code"], "family_name": f["family_name"],
                            "product_category": f.get("product_category"),
                            "subassembly_name": f.get("subassembly_name"), "products": per_family[f["family_code"]]}
                           for f in data["families"]])
    return reply


# ---------- explosion(): the trees ----------

def _substitutes(data, bom_id, line_no):
    return [{"item_code": s["substitute_item_code"], "ratio": _num(s["ratio"]) or 1.0}
            for s in data["subs"].get((bom_id, int(line_no)), [])]


def _factor(data, line, component):
    """(unit factor, problem text or None) of a BOM line."""
    item = data["item"].get(component)
    if item is None:
        return 1.0, None
    try:
        return material_plan.unit_factor(line.get("uom"), item.get("uom"), item=component), None
    except material_plan.UnitMismatch:
        return None, ISSUE_TEXT["unit_mismatch"].format(item=component, line_uom=line.get("uom") or "?",
                                                        item_uom=item.get("uom") or "?")


def _ebom_tree(data, code, day, per_product, trail=()):
    node = {**_item_fields(data, code), "line": None, "qty_per_product": _r(per_product), "qty": None,
            "bom": None, "note": None, "children": []}
    if code in trail:
        node["note"] = ISSUE_TEXT["bom_cycle"].format(item=code)
        return node
    header = effective(data, code, "EBOM", day)
    node["bom"] = _bom_fields(header)
    if header is None:
        if _made(data, code) and (data["item"].get(code) or {}).get("item_type") == MACHINED:
            node["note"] = "One designed part: the design BOM does not go below it."
        return node
    for line in data["ebom_lines"].get(header["bom_id"], []):
        comp = line["component_item_code"]
        factor, _ = _factor(data, line, comp)
        each = _num(line["qty_per"]) * (factor if factor is not None else 0.0)
        child = _ebom_tree(data, comp, day, per_product * each, (*trail, code))
        child["line"] = {"bom_id": header["bom_id"], "line_no": int(line["line_no"]), "role": line.get("role"),
                         "qty_per": _r(line["qty_per"]), "uom": line.get("uom"), "unit_factor": factor,
                         "scrap_pct": None, "gross_qty_per": None, "has_substitute": False, "substitutes": []}
        node["children"].append(child)
    return node


def _explode(data, product, day, qty):
    """The multi-level explosion of the manufacturing BOM: (tree, lines, issues, boms used)."""
    lines, issues, used = [], [], {}

    def issue(code, item, **more):
        entry = {"code": code, "item_code": item, "text": ISSUE_TEXT[code].format(item=item, date=day.isoformat(),
                                                                                 **more)}
        if entry not in issues:
            issues.append(entry)

    def walk(code, parent_qty, per_product, level, path, trail):
        node = {**_item_fields(data, code), "line": None, "qty_per_product": _r(per_product),
                "qty": _r(parent_qty), "bom": None, "note": None, "children": []}
        if code not in data["item"]:
            issue("missing_item", code)
        if not _made(data, code):
            return node
        if code in trail:
            issue("bom_cycle", code)
            node["note"] = ISSUE_TEXT["bom_cycle"].format(item=code)
            return node
        header = effective(data, code, "MBOM", day)
        node["bom"] = _bom_fields(header)
        if header is None:
            issue("missing_bom", code)
            node["note"] = ISSUE_TEXT["missing_bom"].format(item=code, date=day.isoformat())
            return node
        used[header["bom_id"]] = header
        for line in data["mbom_lines"].get(header["bom_id"], []):
            comp = line["component_item_code"]
            item = data["item"].get(comp) or {}
            factor, problem = _factor(data, line, comp)
            qty_per, scrap = _num(line["qty_per"]), _num(line.get("scrap_pct"))
            row = {"level": level, "path": list(path), "parent_item_code": code, "component_item_code": comp,
                   "description": item.get("description"), "item_type": item.get("item_type"),
                   "make_or_buy": item.get("make_or_buy"), "supply_policy": item.get("supply_policy"),
                   "bom_id": header["bom_id"], "revision": header["revision"], "line_no": int(line["line_no"]),
                   "role": line.get("role"), "qty_per": qty_per, "line_uom": line.get("uom"),
                   "item_uom": item.get("uom"), "unit_factor": factor, "scrap_pct": scrap,
                   "stored_gross_qty_per": _opt(line.get("gross_qty_per")),
                   "gross_qty_per": None, "parent_qty": parent_qty, "net_qty": None, "scrap_qty": None,
                   "gross_qty": None, "std_cost_inr": _opt(item.get("std_cost_inr")), "value_inr": None}
            line_info = {"bom_id": header["bom_id"], "line_no": int(line["line_no"]), "role": line.get("role"),
                         "qty_per": _r(qty_per), "uom": line.get("uom"), "unit_factor": factor,
                         "scrap_pct": _r(scrap, 2), "gross_qty_per": None,
                         "has_substitute": line.get("has_substitute") == "Y",
                         "substitutes": _substitutes(data, header["bom_id"], line["line_no"])}
            if problem:
                issues.append({"code": "unit_mismatch", "item_code": comp, "text": problem})
                lines.append(row)
                child = {**_item_fields(data, comp), "line": line_info, "qty_per_product": None, "qty": None,
                         "bom": None, "note": problem, "children": []}
                node["children"].append(child)
                continue
            gross_per = material_plan.gross_qty(qty_per, scrap) * factor
            row.update(gross_qty_per=gross_per, net_qty=parent_qty * qty_per * factor,
                       gross_qty=parent_qty * gross_per)
            row["scrap_qty"] = row["gross_qty"] - row["net_qty"]
            if row["std_cost_inr"] is not None:
                row["value_inr"] = row["gross_qty"] * row["std_cost_inr"]
            lines.append(row)
            line_info["gross_qty_per"] = _r(gross_per, 6)
            child = walk(comp, row["gross_qty"], per_product * gross_per, level + 1, (*path, comp),
                         (*trail, code))
            child["line"] = line_info
            node["children"].append(child)
        return node

    tree = walk(product, qty, 1.0, 1, (product,), ())
    return tree, lines, issues, used


def _components(lines):
    out = {}
    for row in lines:
        c = out.setdefault(row["component_item_code"], {
            "item_code": row["component_item_code"], "description": row["description"],
            "item_type": row["item_type"], "make_or_buy": row["make_or_buy"], "supply_policy": row["supply_policy"],
            "uom": row["item_uom"], "levels": set(), "lines": 0, "net_qty": 0.0, "gross_qty": 0.0,
            "std_cost_inr": row["std_cost_inr"], "value_inr": 0.0, "used_in": set(), "counted": True})
        c["levels"].add(row["level"])
        c["lines"] += 1
        c["used_in"].add(row["parent_item_code"])
        if row["gross_qty"] is None:
            c["counted"] = False
            continue
        c["net_qty"] += row["net_qty"]
        c["gross_qty"] += row["gross_qty"]
        c["value_inr"] += row["value_inr"] or 0.0
    return out


def _line_json(row):
    return {"level": row["level"], "path": row["path"], "parent_item_code": row["parent_item_code"],
            "component_item_code": row["component_item_code"], "description": row["description"],
            "item_type": row["item_type"], "make_or_buy": row["make_or_buy"], "supply_policy": row["supply_policy"],
            "bom_id": row["bom_id"], "revision": row["revision"], "line_no": row["line_no"], "role": row["role"],
            "qty_per": _r(row["qty_per"]), "line_uom": row["line_uom"], "item_uom": row["item_uom"],
            "unit_factor": row["unit_factor"], "scrap_pct": _r(row["scrap_pct"], 2),
            "gross_qty_per": _r(row["gross_qty_per"], 6), "parent_qty": _r(row["parent_qty"]),
            "net_qty": _r(row["net_qty"]), "scrap_qty": _r(row["scrap_qty"]), "gross_qty": _r(row["gross_qty"]),
            "std_cost_inr": _r(row["std_cost_inr"], 2), "value_inr": _r(row["value_inr"], 2)}


def _revisions(data, parents, day, used):
    out = []
    for code in parents:
        item = data["item"].get(code) or {}
        for bom_type in ("EBOM", "MBOM"):
            chosen = effective(data, code, bom_type, day)
            for h in data["headers_of"].get((code, bom_type), []):
                change = data["change"].get(h.get("change_no")) or {}
                is_used = chosen is not None and h["bom_id"] == chosen["bom_id"]
                if not usable(h):
                    note = f"Not used: {(h.get('approval_status') or h.get('status') or '').lower()}, waiting for approval"
                elif is_used:
                    note = f"Used on {day.isoformat()}"
                else:
                    note = f"Approved, not effective on {day.isoformat()}"
                out.append({"parent_item_code": code, "description": item.get("description"),
                            "level": LEVEL_KEY.get(item.get("item_type"), ""), "bom_type": bom_type,
                            "bom_id": h["bom_id"], "revision": h["revision"],
                            "effective_from": _iso(h["effective_from"]), "effective_to": _iso(h.get("effective_to")),
                            "status": h.get("status"), "approval_status": h.get("approval_status"),
                            "approved_by": h.get("approved_by"), "approved_at": _iso(h.get("approved_at")),
                            "change_no": h.get("change_no"), "change_title": change.get("title"),
                            "change_note": h.get("change_note"), "used": is_used, "use_note": note})
    return out


def _all_parents(data, product):
    """Every made item reachable from the product through ANY revision (approved or proposed) of either BOM type,
    the product first."""
    seen, order, todo = set(), [], [product]
    while todo:
        code = todo.pop(0)
        if code in seen:
            continue
        seen.add(code)
        if not (data["headers_of"].get((code, "EBOM")) or data["headers_of"].get((code, "MBOM"))):
            continue
        order.append(code)
        for bom_type, key in (("EBOM", "ebom_lines"), ("MBOM", "mbom_lines")):
            for h in data["headers_of"].get((code, bom_type), []):
                todo += [line["component_item_code"] for line in data[key].get(h["bom_id"], [])]
    return order


def _structures(data, parents):
    levels = []
    totals = defaultdict(int)
    for key, label in LEVELS.items():
        mine = [p for p in parents if (data["item"].get(p) or {}).get("item_type") == label]
        heads = [h for p in mine for t in ("EBOM", "MBOM") for h in data["headers_of"].get((p, t), [])]
        row = {"level": key, "label": label, "items": len(mine), "total": len(heads),
               "ebom": sum(1 for h in heads if h["bom_type"] == "EBOM"),
               "mbom": sum(1 for h in heads if h["bom_type"] == "MBOM"),
               "approved": sum(1 for h in heads if usable(h)), "proposed": sum(1 for h in heads if not usable(h))}
        for name in ("total", "ebom", "mbom", "approved", "proposed"):
            totals[name] += row[name]
        levels.append(row)
    return {**{k: totals[k] for k in ("total", "ebom", "mbom", "approved", "proposed")}, "by_level": levels,
            "note": "BOM headers (one per parent item, BOM type and revision) of every made item under the product, "
                    "over all revisions. A machined component has a manufacturing BOM only."}


# ---------- the production records of one product (instances) ----------

def _instances_read(product):
    found = tables()
    missing = [t for t in INSTANCE_TABLES if t not in found]
    out = {"production_orders": 0, "orders_by_level": {k: 0 for k in LEVELS}, "orders_by_bom": [],
           "first_order_date": None, "last_order_date": None, "requirement_lines": 0, "serials": 0,
           "serials_by_status": {}, "as_built_lines": 0, "missing_tables": missing, "note": INSTANCE_NOTE}
    if "sim_production_orders" in found:
        orders = _rows(ORDERS_SQL, (product, FINISHED))
        out["production_orders"] = len(orders)
        by_bom = {}
        for o in orders:
            key = LEVEL_KEY.get(o["order_level"])
            if key:
                out["orders_by_level"][key] += 1
            b = by_bom.setdefault(o["bom_id"], {"bom_id": o["bom_id"], "revision": o["bom_id"].rsplit("-", 1)[-1],
                                                "level": key or "", "orders": 0, "planned_qty": 0})
            b["orders"] += 1
            b["planned_qty"] += int(o["planned_qty"] or 0)
        rank = {k: n for n, k in enumerate(LEVELS)}
        out["orders_by_bom"] = sorted(by_bom.values(), key=lambda b: (rank.get(b["level"], 9), b["bom_id"]))
        days = [_day(o["order_date"]) for o in orders if _day(o["order_date"])]
        out["first_order_date"] = _iso(min(days)) if days else None
        out["last_order_date"] = _iso(max(days)) if days else None
        if "sim_order_requirements" in found:
            rows = _rows(REQUIREMENTS_SQL, (product, FINISHED))
            out["requirement_lines"] = int(rows[0]["n"] or 0) if rows else 0
    if "sim_serials" in found:
        for row in _rows(SERIALS_SQL, (product,)):
            out["serials_by_status"][row["status"]] = int(row["n"])
        out["serials"] = sum(out["serials_by_status"].values())
        if "sim_as_built_lines" in found:
            rows = _rows(AS_BUILT_SQL, (product,))
            out["as_built_lines"] = int(rows[0]["n"] or 0) if rows else 0
    return out


def _instances(product):
    return _cached(("instances", product), lambda: _instances_read(product))


def _stage_views(ebom_rows, mbom_lines, raw_lines, bought, inst):
    def view(key, name, kind, source, rows, note):
        return {"key": key, "name": name, "kind": kind, "source": source, "has_data": rows > 0, "rows": rows,
                "note": note}
    return [
        view("design_bom", "Design BOM", "Defined", "sim_ebom_lines", ebom_rows,
             "As designed (EBOM), the approved revisions effective on the date: no raw stock, consumables, "
             "packaging or scrap."),
        view("raw_material_requirements", "Raw-material requirements", "Calculated", "sim_mbom_lines", raw_lines,
             "The raw stock the machined parts need, worked out from their MBOM lines."),
        view("sourcing_requirements", "Sourcing requirements", "Calculated", "sim_mbom_lines + sim_items + "
             "sim_item_planning", bought, "The bought items of the explosion, grouped by supply path."),
        view("manufacturing_bom", "Manufacturing BOM", "Defined", "sim_mbom_lines", mbom_lines,
             "What production uses (MBOM), with scrap, raw stock, consumables and packaging."),
        view("production_order_bom", "Production-order BOM", "Recorded", "sim_order_requirements",
             inst["requirement_lines"], "The MBOM lines frozen on each production order of the product when it was "
             "released."),
        view("as_built_bom", "As-built BOM", "Recorded", "sim_as_built_lines", inst["as_built_lines"],
             "What each finished pump serial consumed, lot by lot."),
    ]


def _walk(node):
    yield node
    for child in node["children"]:
        yield from _walk(child)


# ---------- explosion() ----------

def _order(data, order_no, product):
    """The finished-product order asked for, with its frozen requirement lines; NotFound / BadRequest."""
    found = tables()
    if "sim_production_orders" not in found:
        raise NotFound(NO_ORDER.format(order=order_no))
    rows = _rows(ORDER_SQL, (order_no,))
    if not rows:
        raise NotFound(NO_ORDER.format(order=order_no))
    o = rows[0]
    if o["order_level"] != FINISHED:
        raise BadRequest(NOT_FINISHED_ORDER.format(order=order_no, level=str(o["order_level"]).lower()))
    if product and o["item_code"] != product:
        raise BadRequest(ORDER_OTHER_PRODUCT.format(order=order_no, item=o["item_code"], product=product))
    frozen = _rows(FROZEN_SQL, (order_no,)) if "sim_order_requirements" in found else []
    return o, frozen


def explosion(product="", date="", qty="", order=""):
    """The explosion() reply (see the module text)."""
    product = _code(product, ITEM_CODE, BAD_PRODUCT)
    order_no = _code(order, ORDER_NO, BAD_ORDER)
    if not product and not order_no:
        raise BadRequest(BAD_PRODUCT)
    day, amount = _date(date), _qty(qty)
    if order_no and not product and "sim_production_orders" in tables():
        rows = _rows(ORDER_SQL, (order_no,))
        if not rows:
            raise NotFound(NO_ORDER.format(order=order_no))
        product_of_order = rows[0]["item_code"]
    else:
        product_of_order = product
    data = _data_for(product_of_order) if product_of_order else _data()
    reply = {**_base(data), "request": {"product": product or None, "date": day.isoformat(), "qty": amount,
                                        "order": order_no or None},
             "product": None, "counts": None, "ebom": None, "mbom": None, "revisions": [], "map": [],
             "explosion": None, "raw_materials": None, "sourcing": None, "order": None, "issues": [], "checks": [],
             "definitions": DEFINITIONS}
    if not data["ready"]:
        return reply
    order_row = frozen = None
    if order_no:
        order_row, frozen = _order(data, order_no, product)
        product = order_row["item_code"]
        day = _day(order_row["order_date"]) or day
        amount = float(order_row["planned_qty"] or 0) or amount
        reply["request"].update(product=product, date=day.isoformat(), qty=amount)
    item = data["item"].get(product)
    if product not in data["variant"] and (item or {}).get("item_type") != FINISHED:
        raise NotFound(NO_PRODUCT.format(product=product))

    tree, lines, issues, used = _explode(data, product, day, amount)
    _, unit_lines, _, _ = _explode(data, product, day, 1.0)
    ebom_header = effective(data, product, "EBOM", day)
    ebom_tree = _ebom_tree(data, product, day, 1.0)
    for node in _walk(ebom_tree):
        node["qty"] = None if node["qty_per_product"] is None else _r(node["qty_per_product"] * amount)
    comps = _components(lines)
    unit_comps = _components(unit_lines)
    missing_price = sorted({r["component_item_code"] for r in lines
                            if r["make_or_buy"] == BUY and r["std_cost_inr"] is None})
    issues += [{"code": "missing_price", "item_code": c, "text": ISSUE_TEXT["missing_price"].format(item=c)}
               for c in missing_price]

    # raw-material requirements: the raw stock under the MANUFACTURED (machined) parts, from their MBOM lines
    raw = [r for r in lines if (data["item"].get(r["parent_item_code"]) or {}).get("item_type") == MACHINED
           and r["item_type"] == RAW]
    raw_lines = [{"machined_item_code": r["parent_item_code"],
                  "machined_description": (data["item"].get(r["parent_item_code"]) or {}).get("description"),
                  "machined_qty": _r(r["parent_qty"]), "raw_item_code": r["component_item_code"],
                  "raw_description": r["description"],
                  "material": (data["item"].get(r["component_item_code"]) or {}).get("material"),
                  "bom_id": r["bom_id"], "revision": r["revision"], "qty_per": _r(r["qty_per"]), "uom": r["item_uom"],
                  "scrap_pct": _r(r["scrap_pct"], 2), "gross_qty_per": _r(r["gross_qty_per"], 6),
                  "required_qty": _r(r["gross_qty"]),
                  "whole_pieces": None if r["gross_qty"] is None else math.ceil(round(r["gross_qty"], 6)),
                  "supply_policy": r["supply_policy"]} for r in raw]
    raw_by = {}
    for r in raw:
        b = raw_by.setdefault(r["component_item_code"], {
            "raw_item_code": r["component_item_code"], "raw_description": r["description"],
            "material": (data["item"].get(r["component_item_code"]) or {}).get("material"), "uom": r["item_uom"],
            "supply_policy": r["supply_policy"], "required_qty": 0.0, "machined_items": []})
        b["required_qty"] += r["gross_qty"] or 0.0
        if r["parent_item_code"] not in b["machined_items"]:
            b["machined_items"].append(r["parent_item_code"])
    raw_items = [{**b, "required_qty": _r(b["required_qty"]),
                  "whole_pieces": math.ceil(round(b["required_qty"], 6))} for b in raw_by.values()]

    # sourcing requirements: the bought items, by supply path
    bought = {c: v for c, v in comps.items() if v["make_or_buy"] == BUY}
    paths = []
    for key, name in PATHS.items():
        vendor = data["vendor_of_path"].get(name) or {}
        rows = []
        for code in sorted(c for c, v in bought.items() if v["supply_policy"] == name):
            v = bought[code]
            plan = data["plan"].get(code) or {}
            lead = plan.get("lead_time_days")
            turnaround = vendor.get("turnaround_days_max") if name != PATH_BUY else None
            rows.append({"item_code": code, "description": v["description"], "item_type": v["item_type"],
                         "material": (data["item"].get(code) or {}).get("material"), "uom": v["uom"],
                         "qty": _r(v["gross_qty"]), "supplier_id": plan.get("supplier_id"),
                         "supplier_name": data["supplier"].get(plan.get("supplier_id")),
                         "lead_time_days": None if lead is None else int(lead),
                         "lead_time_source": plan.get("lead_time_source"),
                         "min_order_qty": _opt(plan.get("min_order_qty")),
                         "order_multiple": _opt(plan.get("order_multiple")),
                         "subcontractor_id": vendor.get("vendor_id") if name != PATH_BUY else None,
                         "subcontractor_name": vendor.get("vendor_name") if name != PATH_BUY else None,
                         "operation": (vendor.get("service") or OPERATION_OF_PATH.get(name))
                         if name != PATH_BUY else None,
                         "turnaround_days_max": None if turnaround is None else int(turnaround),
                         "total_lead_days": None if lead is None else int(lead) + int(turnaround or 0),
                         "std_cost_inr": _r(v["std_cost_inr"], 2), "value_inr": _r(v["value_inr"], 2),
                         "used_in": sorted(v["used_in"])})
        paths.append({"key": key, "path": name, "description": PATH_TEXT[name], "items": len(rows),
                      "total_qty": _r(sum(bought[r["item_code"]]["gross_qty"] for r in rows)),
                      "value_inr": _r(sum(bought[r["item_code"]]["value_inr"] for r in rows), 2), "lines": rows})

    # the counts
    parents = _all_parents(data, product)
    inst = _instances(product)
    ebom_lines = sum(1 for n in _walk(ebom_tree) if n["line"])
    counts = {"bom_structures": _structures(data, parents),
              "stage_views": _stage_views(ebom_lines, len(lines), len(raw_lines), len(bought), inst),
              "instances": inst}

    # the map rows of the MBOMs used
    map_rows = []
    for bom_id, h in used.items():
        for line in data["mbom_lines"].get(bom_id, []):
            m = data["map_of"].get((bom_id, int(line["line_no"])))
            if m:
                map_rows.append({"mbom_bom_id": bom_id, "mbom_line_no": int(line["line_no"]),
                                 "ebom_bom_id": m.get("ebom_bom_id"),
                                 "ebom_line_no": None if m.get("ebom_line_no") is None else int(m["ebom_line_no"]),
                                 "parent_item_code": h["parent_item_code"], "revision": h["revision"],
                                 "component_item_code": line["component_item_code"], "relation": m["relation"],
                                 "note": m.get("note")})

    # the order: its frozen lines against the explosion
    order_json = None
    if order_row:
        top = [r for r in lines if r["level"] == 1]
        by_line = {(r["bom_id"], r["line_no"]): r for r in top}
        frozen_rows = []
        for f in frozen:
            r = by_line.get((order_row["bom_id"], int(f["line_no"])))
            mine = r["gross_qty"] if r else None
            frozen_rows.append({"line_no": int(f["line_no"]), "component_item_code": f["component_item_code"],
                                "qty_per": _r(f["qty_per"]), "scrap_pct": _r(f["scrap_pct"], 2),
                                "gross_qty_per": _r(f["gross_qty_per"], 6), "uom": f.get("uom"),
                                "required_qty": _r(f["required_qty"]), "explosion_qty": _r(mine),
                                "difference": None if mine is None else _r(_num(f["required_qty"]) - mine)})
        order_json = {"order_no": order_row["order_no"], "order_level": order_row["order_level"],
                      "item_code": order_row["item_code"], "bom_id": order_row["bom_id"],
                      "revision": (data["header"].get(order_row["bom_id"]) or {}).get("revision"),
                      "planned_qty": int(order_row["planned_qty"] or 0), "good_qty": int(order_row["good_qty"] or 0),
                      "order_date": _iso(order_row["order_date"]), "frozen_lines": frozen_rows}

    value = sum(v["value_inr"] for v in bought.values())
    by_level = defaultdict(lambda: {"lines": 0, "items": set(), "gross_qty": 0.0})
    for r in lines:
        b = by_level[r["level"]]
        b["lines"] += 1
        b["items"].add(r["component_item_code"])
        b["gross_qty"] += r["gross_qty"] or 0.0
    reply.update(
        product=_product_fields(data, product), counts=counts,
        ebom={"bom_id": ebom_header["bom_id"] if ebom_header else None,
              "revision": ebom_header["revision"] if ebom_header else None, "tree": ebom_tree},
        mbom={"bom_id": tree["bom"]["bom_id"] if tree["bom"] else None,
              "revision": tree["bom"]["revision"] if tree["bom"] else None, "tree": tree},
        revisions=_revisions(data, parents, day, used), map=map_rows,
        explosion={"qty": amount, "date": day.isoformat(), "lines": [_line_json(r) for r in lines],
                   "components": [{**{k: v for k, v in c.items() if k not in ("used_in", "counted")},
                                   "levels": sorted(c["levels"]), "net_qty": _r(c["net_qty"]),
                                   "gross_qty": _r(c["gross_qty"]), "std_cost_inr": _r(c["std_cost_inr"], 2),
                                   "value_inr": _r(c["value_inr"], 2)}
                                  for c in sorted(comps.values(), key=lambda c: (min(c["levels"]), c["item_code"]))],
                   "by_level": [{"level": k, "lines": b["lines"], "items": len(b["items"]),
                                 "gross_qty": _r(b["gross_qty"])} for k, b in sorted(by_level.items())],
                   "totals": {"lines": len(lines), "components": len(comps),
                              "made_items": sum(1 for c in comps.values() if c["make_or_buy"] == MAKE),
                              "bought_items": len(bought), "material_cost_inr": _r(value, 2),
                              "material_cost_per_unit_inr": _r(value / amount, 2) if amount else None}},
        raw_materials={"lines": raw_lines, "by_item": raw_items, "note": DEFINITIONS["raw_materials"]},
        sourcing={"paths": paths, "totals": {"items": len(bought),
                                             "qty": _r(sum(v["gross_qty"] for v in bought.values())),
                                             "value_inr": _r(value, 2)}},
        order=order_json, issues=issues)
    reply["checks"] = _bom_checks(data, product, day, amount, lines, comps, unit_comps, bought, paths, raw_by, used,
                                  issues, order_row, frozen)
    return reply


def _bom_checks(data, product, day, amount, lines, comps, unit_comps, bought, paths, raw_by, used, issues,
                order_row, frozen):
    out, add = _checks_list()
    bad = [h["bom_id"] for h in used.values() if not usable(h)]
    add("approved_only", len(used), bad, f"{len(used)} manufacturing BOM(s) used on {day.isoformat()}, all approved.")
    bad = [f"{r['bom_id']}/{r['line_no']}" for r in lines if r["unit_factor"] is None]
    add("units", len(lines), bad, "Every line's unit checked against its item's unit.")
    bad = [f"{r['bom_id']}/{r['line_no']}" for r in lines if r["stored_gross_qty_per"] is not None
           and abs(r["stored_gross_qty_per"] - material_plan.gross_qty(r["qty_per"], r["scrap_pct"])) > 1e-5]
    add("gross_formula", len(lines), bad, "The stored gross quantity per parent against qty x (1 + scrap %).")
    bad = []
    in_paths = {line["item_code"]: line["qty"] for p in paths for line in p["lines"]}
    for code, c in bought.items():
        if code not in in_paths:
            bad.append(f"{code} (supply policy {c['supply_policy']!r} is no path)")
        elif abs((in_paths[code] or 0.0) - round(c["gross_qty"], 4)) > 1e-3:
            bad.append(code)
    total = sum(c["gross_qty"] for c in bought.values())
    path_total = sum(p["total_qty"] or 0.0 for p in paths)
    if abs(total - path_total) > 1e-3 * max(1.0, len(bought)):
        bad.append(f"total {total:g} != {path_total:g}")
    add("paths_add_up", len(bought), bad, f"{len(bought)} bought items, {sum(p['items'] for p in paths)} in the paths "
        f"(Buy {paths[0]['items']}, outside process {paths[1]['items']}, direct {paths[2]['items']}).")
    bad = [code for code, b in raw_by.items()
           if abs(b["required_qty"] - comps[code]["gross_qty"]) > 1e-6 * max(1.0, b["required_qty"])]
    add("raw_from_mbom", len(raw_by), bad, "Per raw item: the requirement of the machined parts against its total in "
        "the explosion.")
    bad = [code for code, c in comps.items() if code in unit_comps
           and abs(c["gross_qty"] - amount * unit_comps[code]["gross_qty"]) > 1e-6 * max(1.0, c["gross_qty"])]
    add("scales_with_qty", len(comps), bad, f"Every component's quantity for {amount:g} against {amount:g} x its "
        "quantity for 1.")
    bad, checked = [], 0
    for bom_id, h in used.items():
        parent = h["parent_item_code"]
        mbom_lines = data["mbom_lines"].get(bom_id, [])
        for line in mbom_lines:
            checked += 1
            if (bom_id, int(line["line_no"])) not in data["map_of"]:
                bad.append(f"{bom_id}/{line['line_no']} not mapped")
        design = effective(data, parent, "EBOM", day)
        if design is None:
            continue
        if design["revision"] != h["revision"]:
            bad.append(f"{parent}: design revision {design['revision']} but production revision {h['revision']}")
        components = {int(line["line_no"]): line["component_item_code"] for line in mbom_lines}
        for line in data["ebom_lines"].get(design["bom_id"], []):
            checked += 1
            hits = [m for m in data["mapped_ebom"].get((design["bom_id"], int(line["line_no"])), [])
                    if m["mbom_bom_id"] == bom_id]
            if len(hits) != 1 or components.get(int(hits[0]["mbom_line_no"])) != line["component_item_code"]:
                bad.append(f"{design['bom_id']}/{line['line_no']}")
    add("ebom_mbom_map", checked, bad, "Each design BOM line of the revisions used against the map and the "
        "manufacturing BOM of the same parent and revision.")
    bad, checked = [], 0
    for bom_id, h in used.items():
        parent = h["parent_item_code"]
        item = data["item"].get(parent) or {}
        newest = _newest_usable(data, parent, "MBOM")
        if item.get("item_type") == FINISHED or item.get("std_cost_inr") is None or newest is None \
                or newest["bom_id"] != bom_id:
            continue
        checked += 1
        rolled = 0.0
        for line in data["mbom_lines"].get(bom_id, []):
            comp = data["item"].get(line["component_item_code"]) or {}
            rolled += material_plan.gross_qty(_num(line["qty_per"]), _num(line.get("scrap_pct"))) \
                * _num(comp.get("std_cost_inr"))
        if abs(round(rolled, 2) - _num(item["std_cost_inr"])) > MONEY_TOL:
            bad.append(f"{parent} ({_num(item['std_cost_inr']):.2f} stored, {rolled:.2f} rolled up)")
    add("cost_rollup", checked, bad, "Made items whose newest approved MBOM is the one used: stored standard cost "
        "against the roll-up of their lines.")
    bad = sorted({f"{i['item_code']} ({i['code']})" for i in issues if i["code"] in ("missing_item", "missing_bom",
                                                                                      "bom_cycle")})
    add("components_known", len(comps), bad, "Every component found in the item master; every made item exploded.")
    if order_row is not None:
        bad = []
        if order_row["bom_id"] not in used:
            bad.append(f"the order used {order_row['bom_id']}, the explosion {', '.join(used) or 'none'}")
        top = {(r["bom_id"], r["line_no"]): r for r in lines if r["level"] == 1}
        for f in frozen:
            r = top.get((order_row["bom_id"], int(f["line_no"])))
            raw_kit = (data["item"].get(f["component_item_code"]) or {}).get("item_type") == RAW
            want = None if r is None else (math.ceil(round(r["gross_qty"], 6)) if raw_kit else r["gross_qty"])
            if want is None or abs(_num(f["required_qty"]) - want) > 1e-3:
                bad.append(f"line {f['line_no']}")
        if len(frozen) != len(top):
            bad.append(f"{len(frozen)} frozen lines, {len(top)} in the explosion")
        add("order_frozen", len(frozen), bad, f"Order {order_row['order_no']}: {len(frozen)} frozen lines against the "
            f"explosion of revision {order_row['bom_id']} for {amount:g}.")
    return out
