"""10-Dec: the Cost Estimator's product link - for each costed part (a CadPart, e.g. RM0008):

- its item master row in ss_gold.dim_products (description, item group, category, HSN code) - real master data;
- "Used in": the finished products whose bill of materials contains it, with the product's name, family and
  category - from the SYNTHETIC demo BOM (the sim_* tables written by ml/bom_demo.py, the same tables the Material
  planning page reads in materials.py). The demo BOM is a project assumption, not engineering data: every reply
  says "simulated" and names its source.

Two fixed SELECTs for ALL parts, never one per part (+ one for the item master), read-only through
warehouse.run_select_params, and kept CACHE_SECONDS (a failure FAILURE_SECONDS, so a MySQL that is down does not
slow every page load). The BOM is walked with material_plan.paths / effective_bom - the same multi-level walk the
material plan uses - over the MANUFACTURING BOM revisions effective today or from a later date.

Nothing here can break the Cost Estimator: ss_gold down, the sim tables not generated yet or any read error gives
status "unavailable" with a plain sentence (logged), never an exception.
"""
import logging
import threading
import time

from ml import material_plan

from . import materials
from .rag import warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 600         # the BOM and the item master change only when the demo / the data is loaded again
FAILURE_SECONDS = 60        # "not available" is kept a minute (one MySQL connect can take up to 10 s)
SOURCE = "Synthetic demo BOM"
SIMULATED_NOTE = ("Simulated: the finished products come from the synthetic demo bill of materials (a project "
                  "assumption for the Material planning demo), not from approved engineering BOMs.")
NOT_IN_BOM = "Not in the demo BOM: no finished product of the synthetic demo BOM uses this part."
UNAVAILABLE = "The product link is not available right now (the synthetic demo BOM can't be read)."
NO_CODE = "No SAP item code, so there is no product link."

MASTER_SQL = ("SELECT product_code, product_description, item_group, product_category, hsn_code "
              "FROM dim_products WHERE product_code IN ({marks})")
# the MANUFACTURING BOM (as the material plan), header and lines in one read
# h.* so that approval_status is read when the table has it; a proposed revision is left out (15-Dec)
BOM_SQL = ("SELECT h.*, l.component_item_code, "
           "l.qty_per, l.scrap_pct, l.uom FROM sim_bom_headers h JOIN sim_mbom_lines l ON l.bom_id = h.bom_id "
           "WHERE h.bom_type = 'MBOM' ORDER BY h.bom_id, l.line_no")
# the finished products of the demo with their family and category (the item master's, else the family's)
PRODUCTS_SQL = ("SELECT v.product_code, v.product_description, f.family_name, "
                "COALESCE(p.product_category, f.product_category) AS category "
                "FROM sim_product_variants v LEFT JOIN sim_product_families f ON f.family_code = v.family_code "
                "LEFT JOIN dim_products p ON p.product_id = v.product_id ORDER BY v.product_code")
MAX_ROWS = 50_000

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept reads (tests; a new demo BOM shows at once)."""
    with _lock:
        _cache.clear()


def _cached(key, make):
    """make() -> (ok, value), kept CACHE_SECONDS when ok, FAILURE_SECONDS when not."""
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < (CACHE_SECONDS if hit[1][0] else FAILURE_SECONDS):
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value)
    return value


def _rows(sql, params=()):
    result = warehouse.run_select_params(sql, params, MAX_ROWS)
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def _text(value):
    return "" if value is None else str(value).strip()


def _read_master(codes):
    """(True, {code: item master row}) - or (False, None) when dim_products can't be read."""
    try:
        rows = _rows(MASTER_SQL.format(marks=", ".join(["%s"] * len(codes))), codes)
    except Exception as exc:      # noqa: BLE001 - nothing here may break the page
        log.warning("Cost Estimator: the item master could not be read: %s", exc)
        return False, None
    return True, {_text(r["product_code"]).upper(): {
        "description": _text(r["product_description"]), "item_group": _text(r["item_group"]),
        "category": _text(r["product_category"]) or None, "hsn_code": _text(r["hsn_code"]) or None} for r in rows}


def _read_bom():
    """(True, {"boms": {parent: [revision, ...]} (material_plan's shape), "products": [...]}) - or (False, None)."""
    try:
        lines = _rows(BOM_SQL)
        products = _rows(PRODUCTS_SQL)
    except Exception as exc:      # noqa: BLE001 - the sim tables may not be generated yet, or MySQL is down
        log.warning("Cost Estimator: the synthetic demo BOM could not be read: %s", exc)
        return False, None
    boms, revisions, units = {}, {}, {}
    for row in lines:
        if not material_plan.is_approved(row):
            continue
        units.setdefault(row["component_item_code"], set()).add(_text(row["uom"]))
        key = (row["parent_item_code"], row["revision"], row["effective_from"])
        if key not in revisions:
            revisions[key] = {"revision": row["revision"], "effective_from": materials._day(row["effective_from"]),
                              "effective_to": materials._day(row["effective_to"]), "lines": []}
            boms.setdefault(row["parent_item_code"], []).append(revisions[key])
        revisions[key]["lines"].append({"component": row["component_item_code"],
                                        "qty": float(row["qty_per"] or 0), "scrap_pct": float(row["scrap_pct"] or 0)})
    return True, {"boms": boms, "units": {code: next(iter(u)) for code, u in units.items() if len(u) == 1},
                  "products": [{
        "product_code": _text(r["product_code"]), "description": _text(r["product_description"]),
        "family": _text(r["family_name"]) or None, "category": _text(r["category"]) or None} for r in products]}


def _used_in(code, bom):
    """The finished products whose BOM (effective today, or from a later revision date) contains code:
    [{"product_code", "description", "family", "category", "qty_per_unit" (gross, with scrap, all paths added),
      "uom" (the BOM lines' unit, None when they differ), "path": the made items between the product and the part,
      "from_date": None, or the later revision date from which the product uses it}], sorted by category, product."""
    today = materials.today()
    days = sorted({today, *(rev["effective_from"] for revs in bom["boms"].values() for rev in revs
                            if rev["effective_from"] and rev["effective_from"] > today)})
    out = []
    for product in bom["products"]:
        for day in days:
            found = material_plan.paths(bom["boms"], product["product_code"], code, day)
            if found:
                out.append({**product, "qty_per_unit": round(sum(qty for _, qty in found), 6),
                            "uom": bom["units"].get(code) or None,
                            "path": list(found[0][0][1:]),
                            "from_date": None if day == today else day.isoformat()})
                break
    out.sort(key=lambda p: (p["category"] or "", p["product_code"]))
    return out


def links(codes):
    """{CODE: {"item_master": {...} | None, "used_in": {"status", "simulated", "source", "text", "products"}}} for
    the given item codes ('' -> no link). Never raises."""
    wanted = sorted({_text(c).upper() for c in codes if _text(c)})
    master_ok, master = _cached(("master", tuple(wanted)), lambda: _read_master(wanted)) if wanted else (True, {})
    bom_ok, bom = _cached(("bom",), _read_bom) if wanted else (False, None)
    out = {}
    for code in wanted:
        if not bom_ok:
            used = {"status": "unavailable", "text": UNAVAILABLE, "products": []}
        else:
            products = _used_in(code, bom)
            used = ({"status": "linked", "text": SIMULATED_NOTE, "products": products} if products
                    else {"status": "not_in_bom", "text": NOT_IN_BOM, "products": []})
        out[code] = {"item_master": master.get(code) if master_ok else None,
                     "item_master_read": master_ok,
                     "used_in": {**used, "simulated": True, "source": SOURCE}}
    return out


def link_of(code, found):
    """The link of one item code from links() - the 'no code' reply when there is none."""
    key = _text(code).upper()
    if key in found:
        return found[key]
    return {"item_master": None, "item_master_read": True,
            "used_in": {"status": "none", "text": NO_CODE, "products": [], "simulated": True, "source": SOURCE}}
