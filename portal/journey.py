"""The product journey (17-Dec): one client-friendly view of a product, a production order or a pump serial along 9
stages - design BOM -> raw material -> sourcing / outside processing -> machining -> subassembly -> final assembly ->
quality and scrap -> released finished product -> order to sale - with a KPI strip and 4 small charts. Since 18-Dec
it has no page or address of its own: lifecycle.py (the Product Lifecycle page) calls its scope, stage, KPI and chart
helpers (design reference: docs_design/product_journey.md).

Nothing new is stored and nothing is worked out twice: the module calls the views and reads of the other modules -
bom.py (revisions, explosion, raw-material and sourcing requirements), production.py (orders, lots, issues,
operations, inspections, NCs, receipts, serials, supply records by lot), order_to_sale.py (the real sales order
lines with invoicing, delivery and margin) - and reads a few rows itself with fixed SQL and driver parameters through
warehouse.run_select_params as the read-only user: the serial allocations and shipments (sim_), the product demand
forecast (ml_demand_forecast) and the real invoiced units per calendar month (fact_invoice_lines). The registry check
of the test reports is production._approved_doc_nos (app database). The replies are kept CACHE_SECONDS.

Every fact, KPI and chart says where it comes from (SOURCES): "real" (ss_gold facts: sales orders, invoices,
customers, the real finished-goods receipt a finished-product order is anchored on), "simulated" (sim_* generator
records), "planned" (planned / standard values of the simulated records: BOM requirements, planned hours and cost),
"ml" (ml_* predictions); a stage made of several is "mixed". Missing data is never filled in: a stage without
records is "no_records" with the reason in "missing" (a table not generated: "... not generated yet"). Production
duration = actual_start -> actual_finish in hours (production._hours); an order without both is left out - never the
order date to today.

Errors: a value that cannot be one raises BadRequest; an unknown product / order / serial NotFound; MySQL down
Unavailable (lifecycle.py turns them into 400 / 404 / 503).

Scope: product = all its orders, serials and sales lines; order = the order tree of its finished-product order (the
order asked for is named in the scope); serial = that pump's lots (as-built, then lot level below the pump head),
the orders that made them and its sales line.
"""
import datetime
import decimal
import logging
import re
import threading
import time
from collections import defaultdict
from urllib.parse import urlencode

from . import bom, order_to_sale, production
from .rag import warehouse

log = logging.getLogger(__name__)

STAGES = (("design_bom", "Design BOM"), ("raw_material", "Raw material"),
          ("sourcing", "Sourcing and outside processing"), ("machining", "Machining"),
          ("subassembly", "Subassembly"), ("final_assembly", "Final assembly"), ("quality", "Quality and scrap"),
          ("released", "Released finished product"), ("order_to_sale", "Order to sale"))
RECORD_LIMIT = 50
HISTORY_MONTHS = 12
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 100_000
REPORT_CHUNK = 500
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
LEVEL_OF_STAGE = {"machining": MACHINED, "subassembly": SUBASSEMBLY, "final_assembly": FINISHED}
LEVEL_KEY = {MACHINED: "machined", SUBASSEMBLY: "subassembly", FINISHED: "finished"}
RAW = "Raw stock"
SUPPLIER_LOT = "Supplier delivery"
RELEASED, HELD, SCRAPPED = "Released", "Held", "Scrapped"
DELIVERED = "Delivered"
CLOSED = ("Closed", "Completed")
OSP_OPEN = "At vendor"
FORECAST_TABLE = "ml_demand_forecast"
ALLOC_TABLES = ("sim_serial_allocations", "sim_shipments")
NOT_GENERATED = "not generated yet"

MYSQL_DOWN = "The product journey records (MySQL) can't be read right now - please try again in a minute."
ONE_SCOPE = "Choose exactly one: a product (e.g. FG00849), an order (e.g. PO-TP-0015) or a serial (e.g. SN-TP-0015-001)."
BAD_PRODUCT = "Choose a finished product code, e.g. FG00849."
BAD_ORDER = "Choose a production order number like PO-TP-0015."
BAD_SERIAL = "Choose a serial number like SN-TP-0015-001."
NO_PRODUCT = "There is no product {code} in the bill of materials, the production records or the sales records."
NO_ORDER = "There is no production order {code} in the production records."
NO_SERIAL = "There is no serial number {code} in the production records."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
ORDER_NO = re.compile(r"PO-[A-Z0-9][A-Z0-9._-]{0,39}")
SERIAL_NO = re.compile(r"SN-[A-Z0-9][A-Z0-9._-]{0,39}")

FORMULAS = {
    "fpy_pct": "(good - reworked units) / started units x 100 over every production order in scope (all levels).",
    "scrap_pct": "Scrapped units / started units x 100 over every production order in scope (all levels).",
    "on_time_pct": "Delivered shipments whose recorded delivery date is on or before the promised date of the sales "
                   "order / delivered shipments x 100.",
    "avg_production_hours": "Average of actual_finish - actual_start in hours over the final-assembly "
                            "(finished-product) orders in scope; an order without both times is left out.",
}
NOTES = {
    "forecast": "ML prediction: units of this product per calendar month (ml_demand_forecast); the band is its 80 % "
                "range (low - high). The history is the REAL invoiced units per calendar month.",
    "lot_level": "Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot level "
                 "(the pump head lot's order and every lot that order used), not per pump.",
    "no_wip": "No work in progress: every production order is anchored on a finished-goods receipt that has already "
              "happened, so every order is closed.",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such product / order / serial."""


# ---------- reading (fixed SQL, kept a while) ----------

TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND (LEFT(table_name, 4) = 'sim_' OR table_name IN ('ml_demand_forecast', 'fact_invoice_lines'))")
# 18-Dec (speed): one product's allocations and the shipments they name - never the whole tables
ALLOCATIONS_SQL = ("SELECT allocation_id, invoice_line_id, invoice_number, invoice_date, product_code, "
                   "allocation_kind, serial_no, qty, shipment_no FROM sim_serial_allocations WHERE product_code = %s "
                   "ORDER BY allocation_id")
SHIPMENTS_IN_SQL = ("SELECT shipment_no, invoice_number, invoice_date, shipped_at, delivered_at, promised_date, "
                    "on_time, days_late, status FROM sim_shipments WHERE shipment_no IN ({marks}) ORDER BY shipment_no")
# is the product in the order-to-sale records (a configured sales order line)?
SOLD_SQL = "SELECT COUNT(*) AS n FROM sim_order_configurations WHERE product_code = %s"
FORECAST_SQL = "SELECT * FROM ml_demand_forecast WHERE product_code = %s ORDER BY month_start"
HISTORY_SQL = ("SELECT f.invoice_date AS invoice_date, f.quantity AS quantity FROM fact_invoice_lines f "
               "JOIN dim_products p ON p.product_id = f.product_id WHERE p.product_code = %s "
               "AND f.document_type = %s AND f.invoice_date >= %s AND f.invoice_date < %s")

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept replies and reads (tests; newly generated records show at once)."""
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
    return production._plain(value)


def _rows(sql, params=()):
    """[{column: value}] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Journey: the records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _call(make):
    """A view / read of another module; its 'MySQL down' becomes ours."""
    try:
        return make()
    except (production.Unavailable, bom.Unavailable, order_to_sale.Unavailable) as exc:
        raise Unavailable(MYSQL_DOWN) from exc


# the sources (each one small function, so a test can give its own)

def _found():
    """The sim_ / ml / fact tables this user can see."""
    return _cached(("found",), lambda: {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))})


def _production(product):
    """One finished product's simulated records (production._data_for: its order trees, the lots they used ...)."""
    return _call(lambda: production._data_for(product))


def _serial_rows(data):
    """The serials of the product of the records (data["product"])."""
    if not data["ready"] or "sim_serials" not in _found():
        return []
    return data.get("serials") if data.get("serials") is not None else \
        _call(lambda: production._serial_list(data["product"]))


def _supply(lot_nos):
    return _call(lambda: production._supply(lot_nos))


def _bom_reply(product="", order_no=""):
    """(the /api/bom reply, None) or (None, the reason there is none) - kept a while."""
    return _cached(("bom", product, order_no), lambda: _bom_read(product, order_no), ok=lambda r: r[0] is not None)


def _bom_read(product, order_no):
    try:
        reply = _call(lambda: bom.explosion(product=product, order=order_no))
    except bom.NotFound:
        return None, f"{product or order_no} is not a product in the bill of materials, so it has no design BOM."
    except bom.BadRequest as exc:
        return None, str(exc)
    if not reply["ready"]:
        return None, f"The bill-of-materials tables are {NOT_GENERATED}."
    return reply, None


def _bom_products(q):
    try:
        reply = _call(lambda: bom.products(q))
    except bom.BadRequest:
        return []
    return reply["products"] if reply["ready"] else []


def _sales(product):
    """{"ready": the order-to-sale records are there, "sold": the product has a configured sales order line}."""
    def make():
        if "sim_order_configurations" not in _found():
            return {"ready": False, "sold": False}
        rows = _rows(SOLD_SQL, (product,))
        return {"ready": True, "sold": bool(rows and _num(rows[0]["n"]))}
    return _cached(("sales", product), make, ok=lambda s: s["ready"])


def _allocations(product):
    """{"ready", "rows": the product's allocations, "shipment": {shipment_no: row} of the shipments they name} - kept
    a while."""
    def make():
        found = _found()
        if not all(t in found for t in ALLOC_TABLES):
            return {"ready": False, "rows": [], "shipment": {}}
        rows = _rows(ALLOCATIONS_SQL, (product,))
        names = sorted({a["shipment_no"] for a in rows if a.get("shipment_no")})
        ships = []
        for start in range(0, len(names), production.IN_CHUNK):
            part = names[start:start + production.IN_CHUNK]
            ships += _rows(SHIPMENTS_IN_SQL.format(marks=", ".join(["%s"] * len(part))), part)
        return {"ready": True, "rows": rows, "shipment": {s["shipment_no"]: s for s in ships}}
    return _cached(("allocations", product), make)


def _forecast(product):
    """(rows, None) or ([], the reason there is no forecast)."""
    if FORECAST_TABLE not in _found():
        return [], f"The product demand forecast (ml_demand_forecast) is {NOT_GENERATED} (manage.py run_ml)."
    rows = _cached(("forecast", product), lambda: _rows(FORECAST_SQL, (product,)))
    if not rows:
        return [], f"The demand forecast has no rows for {product} (it forecasts only products that were invoiced)."
    return rows, None


def _history(product, start):
    """[{"month", "units"}] - the REAL invoiced units of the HISTORY_MONTHS calendar months before start."""
    if "fact_invoice_lines" not in _found():
        return []
    first = _month_add(start, -HISTORY_MONTHS)
    rows = _cached(("history", product, start), lambda: _rows(HISTORY_SQL, (product, "INVOICE", first.isoformat(),
                                                                            start.isoformat())))
    units = defaultdict(float)
    for r in rows:
        day = _day(r["invoice_date"])
        if day:
            units[day.strftime("%Y-%m")] += _num(r["quantity"])
    return [{"month": _month_add(first, n).strftime("%Y-%m"), "units": _r(units.get(_month_add(first, n)
                                                                                    .strftime("%Y-%m"), 0.0), 1)}
            for n in range(HISTORY_MONTHS)]


def _approved_reports(doc_nos):
    """(set of the doc numbers with an approved version in the registry, None) or (None, the problem)."""
    from django.db import DatabaseError
    doc_nos = sorted({d for d in doc_nos if d})
    found = set()
    try:
        for start in range(0, len(doc_nos), REPORT_CHUNK):
            found |= set(production._approved_doc_nos(doc_nos[start:start + REPORT_CHUNK]))
    except DatabaseError:
        log.warning("Journey: the document registry could not be read", exc_info=True)
        return None, "The test reports can't be checked right now (the document registry is not reachable)."
    return found, None


# ---------- small helpers ----------

def _num(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    return float(value) if value not in (None, "") else 0.0


def _r(value, places=2):
    return None if value is None else round(float(value), places)


def _pct(part, whole, places=1):
    return round(100.0 * part / whole, places) if whole else None


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) else None


def _iso(value):
    return production._iso(value)


def _month_add(day, months):
    n = day.year * 12 + day.month - 1 + months
    return datetime.date(n // 12, n % 12 + 1, 1)


def _count(n):
    return f"{int(round(n)):,}"


def _qty(x):
    x = float(x)
    return f"{int(round(x)):,}" if abs(x - round(x)) < 1e-9 else f"{x:,.2f}".rstrip("0").rstrip(".")


def _inr(x):
    return None if x is None else f"INR {x:,.0f}"


def _plural(n, word, many=None):
    return f"{_count(n)} {word if n == 1 else (many or word + 's')}"


def _href(path, **params):
    query = urlencode({k: v for k, v in params.items() if v not in (None, "")})
    return f"{path}?{query}" if query else path


def _fact(label, value, source):
    return {"label": label, "value": str(value), "source": source}


def _columns(*pairs):
    return [{"key": k, "label": label} for k, label in pairs]


def _records(title, columns, rows, source):
    rows = list(rows)
    return {"title": title, "columns": columns, "rows": rows[:RECORD_LIMIT], "total": len(rows), "source": source}


def _no_records(title):
    return _records(title, [], [], "simulated")


def _mixed(sources):
    found = {s for s in sources if s}
    return found.pop() if len(found) == 1 else ("mixed" if found else "simulated")


def _stage(key, status, status_text, facts=(), missing=None, link=None, records=None, details=()):
    facts = list(facts)[:3]
    records = records or _no_records(dict(STAGES)[key])
    if status == "no_records":
        facts = []
    sources = [f["source"] for f in facts] + ([records["source"]] if records["rows"] else [])
    return {"key": key, "title": dict(STAGES)[key], "status": status, "status_text": status_text,
            "source": _mixed(sources) if sources else records["source"], "facts": facts,
            "missing": missing if status == "no_records" else None, "link": link, "records": records,
            "details": list(details)}


def _empty_stage(key, reason, link=None):
    return _stage(key, "no_records", "No records", missing=reason, link=link)


# ---------- the scope ----------

def _key(value, pattern, message):
    text = (value or "").strip().upper()
    if text and not pattern.fullmatch(text):
        raise BadRequest(message)
    return text


def _tree(data, top_no):
    return [o for o in data["orders"] if o["top_order_no"] == top_no]


def _serial_lots(data, built):
    """(the lots of one pump: as-built lots, then every lot the made lots' orders used; the orders that made them)."""
    lots, orders, seen = [], [], set()
    frontier = [b["lot_no"] for b in built]
    while frontier:
        lot_no = frontier.pop(0)
        if lot_no in seen:
            continue
        seen.add(lot_no)
        lots.append(lot_no)
        lot = data["lot"].get(lot_no) or {}
        receipt = data["receipt"].get(lot_no) or {}
        order_no = lot.get("source_order_no") or receipt.get("order_no")
        if order_no and order_no in data["order"]:
            orders.append(data["order"][order_no])
            frontier += sorted({i["lot_no"] for i in data["issues_of"].get(order_no, [])})
    return lots, orders


def _scope(product, order_no, serial_no):
    """The scope and the records in it; BadRequest / NotFound."""
    given = [v for v in (product, order_no, serial_no) if (v or "").strip()]
    if len(given) != 1:
        raise BadRequest(ONE_SCOPE)
    product = _key(product, ITEM_CODE, BAD_PRODUCT)
    order_no = _key(order_no, ORDER_NO, BAD_ORDER)
    serial_no = _key(serial_no, SERIAL_NO, BAD_SERIAL)
    serial = None
    if product:
        data = _production(product)
    else:
        if _call(production._missing) or (serial_no and "sim_serials" not in _found()):
            what = ("pump serial numbers (sim_serials)" if not _call(production._missing)
                    else "production records")
            return {"data": {"ready": False, "missing": []}, "kind": "order" if order_no else "serial",
                    "order_no": order_no or None, "serial_no": serial_no or None, "serial": None, "built": [],
                    "orders": [], "issues": [], "serials": [], "top": None, "bom": None, "bom_missing": None,
                    "product": None, "unready": f"The {what} are {NOT_GENERATED}."}
        if order_no:
            owner = _call(lambda: production._order_product(order_no))
            if not owner:
                raise NotFound(NO_ORDER.format(code=order_no))
        else:
            serial = _call(lambda: production._serial(serial_no))
            if not serial:
                raise NotFound(NO_SERIAL.format(code=serial_no))
            owner = serial["item_code"]
        data = _production(owner)
    ctx = {"data": data, "kind": "product" if product else "order" if order_no else "serial",
           "order_no": order_no or None, "serial_no": serial_no or None, "serial": None, "built": [],
           "orders": [], "issues": [], "serials": [], "top": None, "bom": None, "bom_missing": None}
    if product:
        ctx["product"] = product
        ctx["bom"], ctx["bom_missing"] = _bom_reply(product=product)
        if data["ready"]:
            ctx["orders"] = [o for o in data["orders"] if o["product_code"] == product]
            ctx["serials"] = [s for s in _serial_rows(data) if s["item_code"] == product]
        sales = _sales(product)
        known = ctx["bom"] is not None or ctx["orders"] or sales["sold"]
        nothing = not data["ready"] and not sales["ready"] and NOT_GENERATED in (ctx["bom_missing"] or "")
        if nothing:
            ctx["unready"] = ("The bill of materials, the production records and the order-to-sale records are "
                              f"{NOT_GENERATED}.")
        elif not known:
            raise NotFound(NO_PRODUCT.format(code=product))
    else:
        if not data["ready"] or (serial_no and "sim_serials" not in _found()):
            what = "pump serial numbers (sim_serials)" if data["ready"] else "production records"
            ctx.update(product=None, unready=f"The {what} are {NOT_GENERATED}.")
            return ctx
        if order_no:
            o = data["order"].get(order_no)
            if not o:
                raise NotFound(NO_ORDER.format(code=order_no))
            top = data["order"].get(o["top_order_no"]) or o
            ctx["orders"] = _tree(data, top["order_no"])
            ctx["serials"] = [s for s in _serial_rows(data) if s["order_no"] == top["order_no"]]
        else:
            found = [s for s in _serial_rows(data) if s["serial_no"] == serial_no]
            s = {**serial, **found[0]} if found else serial
            ctx["serial"], ctx["serials"] = s, [s]
            ctx["built"] = (_call(lambda: production._rows(production.AS_BUILT_SQL, (serial_no,)))
                            if "sim_as_built_lines" in _found() else [])
            top = data["order"].get(s["order_no"])
            lots, made_by = _serial_lots(data, ctx["built"])
            ctx["serial_lots"] = lots
            ctx["orders"] = ([top] if top else []) + [o for o in made_by if not top or o["order_no"] != top["order_no"]]
            if not ctx["built"] and top:                 # no as-built lines: the whole order tree (lot level)
                ctx["orders"] = _tree(data, top["order_no"])
        ctx["top"] = top
        ctx["product"] = top["item_code"] if top else (ctx["serial"] or {}).get("item_code")
        if top:
            ctx["bom"], ctx["bom_missing"] = _bom_reply(order_no=top["order_no"])
    names = {o["order_no"] for o in ctx["orders"]}
    if data["ready"]:
        if ctx["kind"] == "serial" and ctx["built"]:
            top_no = ctx["top"]["order_no"] if ctx["top"] else None
            # the pump's own lots at its finished-product order (as-built), every issue of the orders below (lots)
            ctx["issues"] = [{"order_no": top_no, "lot_no": b["lot_no"], "item_code": b["component_item_code"],
                              "qty": _num(b["qty"])} for b in ctx["built"]]
            ctx["issues"] += [i for o in ctx["orders"] if o["order_no"] != top_no
                              for i in data["issues_of"].get(o["order_no"], [])]
        else:
            ctx["issues"] = [i for o in ctx["orders"] for i in data["issues_of"].get(o["order_no"], [])]
    return ctx


# ---------- the stages ----------

def _no_production_reason(ctx):
    if not ctx["data"]["ready"]:
        return f"The production records are {NOT_GENERATED}."
    return f"No production orders of {ctx['product']} in the production records."


def _order_link(ctx, orders, label="Open the production order"):
    pick = next((o for o in orders if o["order_no"] == ctx["order_no"]), orders[0] if orders else None)
    return {"label": f"{label} {pick['order_no']}", "href": _href("/production", tab="orders", order=pick["order_no"])} \
        if pick else None


def _design(ctx):
    reply, data = ctx["bom"], ctx["data"]
    link_params = ({"product": ctx["product"]} if ctx["kind"] == "product"
                   else {"order": ctx["top"]["order_no"]} if ctx["top"] else {"product": ctx["product"]})
    link = {"label": "Open the BOM details", "href": _href("/bom", tab="details", **link_params)} if ctx["product"] else None
    if not reply:
        return _empty_stage("design_bom", ctx["bom_missing"] or "No BOM for this scope.", link)
    product = reply["product"]["product_code"]
    counts = reply["counts"]["bom_structures"]
    own = [r for r in reply["revisions"] if r["parent_item_code"] == product]
    mbom = reply["mbom"]
    used = None
    if ctx["top"] and data["ready"]:
        b = data["bom"].get(ctx["top"]["bom_id"]) or {}
        used = b.get("revision")
    revision = used or mbom.get("revision")
    proposed = [r for r in own if not r["used"] and r.get("approval_status") != "Approved"]
    totals = reply["explosion"]["totals"]
    on = "the order date" if ctx["top"] else "today"
    if not revision:
        status, text = "held", f"No approved manufacturing BOM revision is effective on {on}"
    else:
        letters = sorted({r["revision"] for r in proposed})
        text = f"Approved revision {revision} in use" + (f"; revision {', '.join(letters)} proposed, never used"
                                                         if letters else "")
        status = "done"
    facts = [
        _fact("BOM revision in use", f"MBOM {revision}" + (" (the order's frozen revision)" if used else " (approved)")
              if revision else "None effective", "simulated"),
        _fact("Revisions", f"{counts['approved']} approved, {counts['proposed']} proposed over "
                           f"{_plural(counts['total'], 'BOM header')}", "simulated"),
        _fact("Components per pump", f"{totals['lines']} lines: {totals['made_items']} made, "
                                     f"{totals['bought_items']} bought", "simulated"),
    ]
    p = reply["product"]
    details = [_fact("Product", f"{p['product_code']} {p.get('description') or ''}".strip(), "simulated"),
               _fact("Family", " ".join(str(x) for x in (p.get("family_name"), p.get("series"), p.get("frame_no"),
                                                          p.get("suffix")) if x), "simulated"),
               _fact("Design BOM (EBOM)", f"revision {reply['ebom'].get('revision') or '-'}", "simulated"),
               _fact("Standard material cost", f"{_inr(totals['material_cost_inr'])} for {_qty(reply['explosion']['qty'])}"
                                               f" unit(s) on {reply['explosion']['date']}", "planned")]
    checks = reply.get("checks") or []
    if checks:
        details.append(_fact("BOM checks", f"{sum(1 for c in checks if c['ok'])} of {len(checks)} hold", "simulated"))
    details += [_fact(f"Issue {i['code']}", i["text"], "simulated") for i in reply.get("issues") or []]
    if reply.get("order"):
        details.append(_fact("Frozen order lines", f"{len(reply['order']['frozen_lines'])} lines on "
                                                   f"{reply['order']['order_no']}", "simulated"))
    rows = [{"bom_type": r["bom_type"], "revision": r["revision"], "effective_from": r["effective_from"],
             "effective_to": r["effective_to"], "approval_status": r.get("approval_status"),
             "change_no": r.get("change_no"), "used": "Yes" if r["used"] else "No", "note": r.get("use_note")}
            for r in own]
    records = _records(f"BOM revisions of {product}",
                       _columns(("bom_type", "Type"), ("revision", "Revision"), ("effective_from", "From"),
                                ("effective_to", "To"), ("approval_status", "Approval"), ("change_no", "Change"),
                                ("used", "Used"), ("note", "Note")), rows, "simulated")
    return _stage("design_bom", status, text, facts, link=link, records=records, details=details)


def _supplier_lots(ctx, raw):
    """{lot_no: {"lot", "qty", "orders"}} - the supplier lots issued in scope (raw stock only when raw)."""
    data = ctx["data"]
    out = {}
    for i in ctx["issues"]:
        lot = data["lot"].get(i["lot_no"])
        if not lot or lot.get("lot_kind") != SUPPLIER_LOT:
            continue
        if raw and (data["item"].get(lot["item_code"]) or {}).get("item_type") != RAW:
            continue
        row = out.setdefault(i["lot_no"], {"lot": lot, "qty": 0.0, "orders": set()})
        row["qty"] += _num(i["qty"])
        row["orders"].add(i["order_no"])
    return out


def _raw_material(ctx):
    data, reply = ctx["data"], ctx["bom"]
    planned = (reply or {}).get("raw_materials", {}).get("by_item", []) if reply else []
    product_link = {"label": "Open the material variance", "href": _href("/production", tab="material",
                                                                         product=ctx["product"])}
    if not data["ready"] or not ctx["orders"]:
        if reply and not planned:
            return _stage("raw_material", "not_applicable", "No raw material: nothing is machined in-house for this "
                                                             "product")
        return _empty_stage("raw_material", _no_production_reason(ctx), product_link if ctx["product"] else None)
    lots = _supplier_lots(ctx, raw=True)
    if not lots:
        if reply and not planned:
            return _stage("raw_material", "not_applicable", "No raw material: nothing is machined in-house for this "
                                                             "product")
        return _empty_stage("raw_material", "No raw-material lot was issued to the orders in scope.", product_link)
    suppliers = sorted({v["lot"].get("supplier_id") for v in lots.values() if v["lot"].get("supplier_id")})
    items = sorted({v["lot"]["item_code"] for v in lots.values()})
    qty_text = "per pump" if ctx["kind"] == "product" else f"for {_qty(reply['explosion']['qty'])} units" if reply else ""
    facts = []
    if planned:
        facts.append(_fact("Raw materials (MBOM)", f"{_plural(len(planned), 'item')} {qty_text}: "
                                                   + ", ".join(p["raw_item_code"] for p in planned), "planned"))
    facts += [_fact("Raw lots used", f"{_plural(len(lots), 'lot')} of {_plural(len(items), 'item')} from "
                                     f"{_plural(len(suppliers), 'supplier')}", "simulated"),
              _fact("Issued", f"{_qty(sum(v['qty'] for v in lots.values()))} pieces to "
                              f"{_plural(len({o for v in lots.values() for o in v['orders']}), 'order')}",
                    "simulated")]
    rows = []
    for lot_no in sorted(lots):
        v = lots[lot_no]
        lot = v["lot"]
        rows.append({"lot_no": lot_no, "item_code": lot["item_code"],
                     "description": production._description(data, lot["item_code"]),
                     "supplier": data["supplier"].get(lot.get("supplier_id")) or lot.get("supplier_id"),
                     "received_at": _iso(lot.get("received_at")), "received_qty": _r(lot.get("received_qty"), 3),
                     "issued_qty": _r(v["qty"], 3), "orders": len(v["orders"]),
                     "certificate_doc": lot.get("certificate_doc")})
    details = [_fact(f"{p['raw_item_code']} needed", f"{_qty(p['required_qty'])} {p.get('uom') or ''} "
                                                     f"({p['whole_pieces']} whole pieces), {p.get('supply_policy')}",
                     "planned") for p in planned]
    if ctx["kind"] == "serial":
        details.append(_fact("Trace level", NOTES["lot_level"], "simulated"))
    link = ({"label": f"Trace lot {rows[0]['lot_no']}", "href": _href("/production", tab="trace", lot=rows[0]["lot_no"])}
            if ctx["kind"] != "product" else product_link)
    records = _records("Raw-material lots issued", _columns(
        ("lot_no", "Lot"), ("item_code", "Item"), ("description", "Description"), ("supplier", "Supplier"),
        ("received_at", "Received"), ("received_qty", "Received qty"), ("issued_qty", "Issued in scope"),
        ("orders", "Orders"), ("certificate_doc", "Certificate")), rows, "simulated")
    return _stage("raw_material", "done", f"{_plural(len(lots), 'raw lot')} issued", facts, link=link,
                  records=records, details=details)


def _sourcing(ctx):
    data, reply = ctx["data"], ctx["bom"]
    if not data["ready"] or not ctx["orders"]:
        return _empty_stage("sourcing", _no_production_reason(ctx),
                            {"label": "Open Supply", "href": "/supply"} if ctx["product"] else None)
    lots = _supplier_lots(ctx, raw=False)
    if not lots:
        return _empty_stage("sourcing", "No supplier lot was issued to the orders in scope.",
                            {"label": "Open Supply", "href": "/supply"})
    supply = _supply(lots)
    have_supply = len(supply["missing"]) < len(production.SUPPLY_TABLES)
    rows, pos, grns, iqcs, iqc_ok, osps = [], set(), set(), 0, 0, {}
    for lot_no in sorted(lots):
        lot = lots[lot_no]["lot"]
        found = supply["by_lot"].get(lot_no, {}) if have_supply else {}
        po = found.get("sim_purchase_order_lines", [])
        grn = found.get("sim_goods_receipts", [])
        iqc = found.get("sim_incoming_inspections", [])
        osp = found.get("sim_outside_process_orders", [])
        pos |= {p["po_no"] for p in po}
        grns |= {g["grn_no"] for g in grn}
        iqcs += len(iqc)
        iqc_ok += sum(1 for i in iqc if str(i.get("result") or "").lower().startswith("accept"))
        for o in osp:
            osps[o["osp_no"]] = o
        rows.append({"lot_no": lot_no, "item_code": lot["item_code"],
                     "supplier": data["supplier"].get(lot.get("supplier_id")) or lot.get("supplier_id"),
                     "path": (po[0].get("supply_policy") if po else None)
                     or (data["item"].get(lot["item_code"]) or {}).get("supply_policy"),
                     "po_no": ", ".join(sorted({p["po_no"] for p in po})) or None,
                     "grn_no": ", ".join(sorted({g["grn_no"] for g in grn})) or None,
                     "inspection": ", ".join(f"{i['inspection_no']} {i.get('result') or ''}".strip() for i in iqc)
                     or None,
                     "osp_no": ", ".join(sorted(o["osp_no"] for o in osp)) or None,
                     "received_at": _iso(lot.get("received_at")), "issued_qty": _r(lots[lot_no]["qty"], 3)})
    suppliers = sorted({v["lot"].get("supplier_id") for v in lots.values() if v["lot"].get("supplier_id")})
    facts = [_fact("Supplier lots", f"{_plural(len(lots), 'lot')} from {_plural(len(suppliers), 'supplier')}",
                   "simulated")]
    missing_supply = None
    if have_supply:
        facts.append(_fact("Purchasing", f"{_plural(len(pos), 'purchase order')}, {_plural(len(grns), 'goods receipt')}, "
                                         f"{iqc_ok} of {_plural(iqcs, 'inspection')} accepted", "simulated"))
        operations = sorted({o.get("operation") for o in osps.values() if o.get("operation")})
        vendors = sorted({o.get("vendor_id") for o in osps.values() if o.get("vendor_id")})
        facts.append(_fact("Outside processing", (f"{_plural(len(osps), 'order')} ({', '.join(operations)}) at "
                                                  f"{', '.join(vendors)}") if osps else "None for these lots",
                           "simulated"))
    else:
        missing_supply = f"The purchasing and subcontracting records are {NOT_GENERATED}."
    open_osp = [o for o in osps.values() if o.get("status") == OSP_OPEN]
    status = "in_progress" if open_osp else "done"
    text = (f"{_plural(len(open_osp), 'outside-processing order')} still at the vendor" if open_osp
            else f"{_plural(len(lots), 'supplier lot')} received")
    details = []
    if reply:
        for p in reply["sourcing"]["paths"]:
            sub = next((ln.get("subcontractor_name") for ln in p["lines"] if ln.get("subcontractor_name")), None)
            details.append(_fact(f"{p['path']} (BOM)", f"{_plural(p['items'], 'item')}, standard value "
                                                       f"{_inr(p['value_inr'])}" + (f", via {sub}" if sub else ""),
                                 "planned"))
    if missing_supply:
        details.append(_fact("Purchasing records", missing_supply, "simulated"))
    if ctx["kind"] == "product":
        link = {"label": "Open Supply", "href": "/supply"}
    elif osps:
        first = sorted(osps)[0]
        link = {"label": f"Open outside-processing order {first}", "href": _href("/supply", osp=first)}
    else:
        lot = next((r["lot_no"] for r in rows if r["po_no"] and r["lot_no"].startswith("LOT-")), None)
        link = {"label": f"Open the supply chain of {lot}", "href": _href("/supply", lot=lot)} if lot else \
            {"label": "Open Supply", "href": "/supply"}
    records = _records("Supplier lots and their purchasing records", _columns(
        ("lot_no", "Lot"), ("item_code", "Item"), ("supplier", "Supplier"), ("path", "Supply path"),
        ("po_no", "Purchase order"), ("grn_no", "Goods receipt"), ("inspection", "Incoming inspection"),
        ("osp_no", "Outside processing"), ("received_at", "Received"), ("issued_qty", "Issued in scope")),
        rows, "simulated")
    return _stage("sourcing", status, text, facts, link=link, records=records, details=details)


def _hours_of(o):
    return production._hours(o.get("actual_start"), o.get("actual_finish"))


def _planned_hours_of(o):
    return production._hours(o.get("planned_start"), o.get("planned_finish"))


def _level(ctx, key):
    data, reply = ctx["data"], ctx["bom"]
    label = LEVEL_OF_STAGE[key]
    level = LEVEL_KEY[label]
    product_link = ({"label": "Open production time", "href": _href("/production", tab="time", product=ctx["product"],
                                                                    level=level)} if ctx["product"] else None)
    if reply:
        by_level = {b["level"]: b for b in reply["counts"]["bom_structures"]["by_level"]}
        if label != FINISHED and not (by_level.get(level) or {}).get("items"):
            return _stage(key, "not_applicable", f"{ctx['product']} has no {label.lower()} in its BOM")
    if not data["ready"] or not ctx["orders"]:
        return _empty_stage(key, _no_production_reason(ctx), product_link)
    orders = [o for o in ctx["orders"] if o["order_level"] == label]
    if not orders:
        return _empty_stage(key, f"No {label.lower()} orders in scope.", product_link)
    started = sum(int(_num(o["started_qty"])) for o in orders)
    good = sum(int(_num(o["good_qty"])) for o in orders)
    scrap = sum(int(_num(o["scrap_qty"])) for o in orders)
    hours = [h for h in (_hours_of(o) for o in orders) if h is not None]
    planned = [h for h in (_planned_hours_of(o) for o in orders) if h is not None]
    open_orders = [o for o in orders if o["status"] not in CLOSED]
    items = sorted({o["item_code"] for o in orders})
    facts = [_fact("Orders", f"{_plural(len(orders), 'order')}: {_count(good)} good of {_count(started)} started",
                   "simulated"),
             _fact("Scrap", f"{_count(scrap)} scrapped ({_pct(scrap, started)} %)" if started else "None started",
                   "simulated"),
             _fact("Production time", f"{sum(hours) / len(hours):.1f} h average, actual start to finish"
                   if hours else "No order has both an actual start and finish", "simulated")]
    status = "in_progress" if open_orders else "done"
    text = (f"{_plural(len(open_orders), 'order')} in progress" if open_orders
            else f"{_plural(len(orders), 'order')} closed")
    rows = []
    for o in sorted(orders, key=lambda o: o["order_no"]):
        h, p = _hours_of(o), _planned_hours_of(o)
        rows.append({"order_no": o["order_no"], "item_code": o["item_code"],
                     "description": production._description(data, o["item_code"]), "status": o["status"],
                     "started_qty": int(_num(o["started_qty"])), "good_qty": int(_num(o["good_qty"])),
                     "scrap_qty": int(_num(o["scrap_qty"])), "rework_qty": int(_num(o["rework_qty"])),
                     "actual_start": _iso(o.get("actual_start")), "actual_finish": _iso(o.get("actual_finish")),
                     "actual_hours": _r(h, 1), "planned_hours": _r(p, 1)})
    delays = [d for d in (production._hours(o.get("planned_finish"), o.get("actual_finish")) for o in orders)
              if d is not None]
    judged, late = len(delays), sum(1 for d in delays if d > 0)
    logs = [g for o in orders for g in data["logs_of"].get(o["order_no"], [])]
    centres = sorted({g["work_centre_code"] for g in logs if g.get("work_centre_code")})
    details = [_fact("Items", ", ".join(items), "simulated"),
               _fact("Planned time", f"{sum(planned) / len(planned):.1f} h average, planned start to finish"
                     if planned else "No planned start and finish", "planned"),
               _fact("Finished on time", f"{judged - late} of {_plural(judged, 'order')} by the planned finish"
                     if judged else "No order has an actual finish", "simulated"),
               _fact("Operations", f"{_plural(len(logs), 'operation log')} on {', '.join(centres) or '-'}; downtime "
                                   f"{_count(sum(_num(g.get('downtime_min')) for g in logs))} min", "simulated"),
               _fact("Rework", f"{_count(sum(int(_num(o['rework_qty'])) for o in orders))} units reworked", "simulated")]
    left_out = len(orders) - len(hours)
    if left_out:
        details.append(_fact("Left out of the time", f"{_plural(left_out, 'order')} without an actual start and "
                                                     "finish", "simulated"))
    if key == "final_assembly":
        anchors = sorted({o.get("source_document_no") for o in orders if o.get("source_document_no")})
        if anchors:
            details.append(_fact("Anchored on real receipts", f"{_plural(len(anchors), 'finished-goods receipt')} (SI) "
                                                              "give each order's quantity and date", "real"))
    if ctx["kind"] == "serial" and key != "final_assembly":
        details.append(_fact("Trace level", NOTES["lot_level"], "simulated"))
    link = _order_link(ctx, sorted(orders, key=lambda o: o["order_no"])) if ctx["kind"] != "product" else product_link
    records = _records(f"{label} orders", _columns(
        ("order_no", "Order"), ("item_code", "Item"), ("description", "Description"), ("status", "Status"),
        ("started_qty", "Started"), ("good_qty", "Good"), ("scrap_qty", "Scrap"), ("rework_qty", "Rework"),
        ("actual_start", "Actual start"), ("actual_finish", "Actual finish"), ("actual_hours", "Actual h"),
        ("planned_hours", "Planned h")), rows, "simulated")
    return _stage(key, status, text, facts, link=link, records=records, details=details)


def _quality(ctx):
    data = ctx["data"]
    if ctx["kind"] == "product":
        link = {"label": "Open quality", "href": _href("/production", tab="quality", product=ctx["product"])} \
            if ctx["product"] else None
    elif ctx["kind"] == "serial":
        link = {"label": f"Open pump {ctx['serial_no']}", "href": _href("/production", tab="serials",
                                                                        serial=ctx["serial_no"])}
    else:
        link = _order_link(ctx, ctx["orders"])
    if not data["ready"] or not ctx["orders"]:
        return _empty_stage("quality", _no_production_reason(ctx), link)
    names = {o["order_no"] for o in ctx["orders"]}
    results = [r for r in data["results"] if r["order_no"] in names]
    first = [r for r in results if int(_num(r["attempt"])) == 1]
    measured = sum(int(_num(r["n"])) for r in first)
    passed = sum(int(_num(r["n"])) for r in first if r["result"] == "Pass")
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    open_ncs = [n for n in ncs if n["status"] == "Open"]
    started = sum(int(_num(o["started_qty"])) for o in ctx["orders"])
    scrap = sum(int(_num(o["scrap_qty"])) for o in ctx["orders"])
    if not results and not ncs and not started:
        return _empty_stage("quality", "No inspection results or non-conformances in scope.", link)
    facts = []
    s = ctx["serial"]
    if s:
        checks = [("Run test", s.get("run_test_result")), ("insulation", s.get("insulation_result")),
                  ("final", s.get("final_inspection_result")), ("leak", s.get("leak_test_result"))]
        facts.append(_fact("Pump checks", ", ".join(f"{n} {v or '-'}" for n, v in checks), "simulated"))
    facts += [_fact("First-pass acceptance", f"{_pct(passed, measured)} % of {_plural(measured, 'first test')}"
                    if measured else "No inspection results", "simulated"),
              _fact("Non-conformances", f"{_plural(len(ncs), 'NC')}, {len(open_ncs)} open", "simulated"),
              _fact("Scrap", f"{_count(scrap)} of {_count(started)} units ({_pct(scrap, started)} %)", "simulated")]
    status = "held" if open_ncs or (s and s["status"] in (HELD, SCRAPPED)) else "done"
    text = (f"{_plural(len(open_ncs), 'open NC')}" if open_ncs else
            f"Pump {s['status'].lower()}" if s and s["status"] in (HELD, SCRAPPED) else "All NCs closed")
    rows = [{"nc_no": n["nc_no"], "order_no": n["order_no"], "op_no": int(_num(n["op_no"])), "item_code": n["item_code"],
             "defect": f"{n['defect_code']} {n.get('defect_description') or ''}".strip(),
             "qty_affected": int(_num(n["qty_affected"])), "disposition": n["disposition"], "status": n["status"],
             "detected_at": _iso(n.get("detected_at")), "this_pump": "Yes" if s and s.get("nc_no") == n["nc_no"] else ""}
            for n in sorted(ncs, key=lambda n: n["nc_no"])]
    reasons = production._reasons(ncs, ("Scrap", "Rework", "Use as is", "Return to supplier", "Concession"))
    details = [_fact(f"Defect {r['defect_code']}", f"{r['description']}: {_plural(r['ncs'], 'NC')}, "
                                                   f"{_count(r['qty'])} units ({r['disposition']})", "simulated")
               for r in reasons[:5]]
    details.append(_fact("Scrap material cost", _inr(sum(_num(o["scrap_material_cost_inr"]) for o in ctx["orders"])),
                         "simulated"))
    details.append(_fact("Reworked units", _count(sum(int(_num(o["rework_qty"])) for o in ctx["orders"])), "simulated"))
    if s and s.get("nc_no"):
        details.append(_fact("NC on this pump", s["nc_no"], "simulated"))
    columns = _columns(("nc_no", "NC"), ("order_no", "Order"), ("op_no", "Op"), ("item_code", "Item"),
                       ("defect", "Defect"), ("qty_affected", "Qty"), ("disposition", "Disposition"),
                       ("status", "Status"), ("detected_at", "Detected"))
    if s:
        columns += _columns(("this_pump", "This pump"))
    return _stage("quality", status, text, facts, link=link,
                  records=_records("Non-conformances", columns, rows, "simulated"), details=details)


def _released(ctx):
    data = ctx["data"]
    if ctx["kind"] == "serial":
        link = {"label": f"Open pump {ctx['serial_no']}", "href": _href("/production", tab="serials",
                                                                        serial=ctx["serial_no"])}
    elif ctx["kind"] == "order" and ctx["top"]:
        link = {"label": f"Open the pumps of {ctx['top']['order_no']}",
                "href": _href("/production", tab="serials", order=ctx["top"]["order_no"])}
    else:
        link = {"label": "Open the pumps", "href": _href("/production", tab="serials", product=ctx["product"])} \
            if ctx["product"] else None
    if not data["ready"]:
        return _empty_stage("released", _no_production_reason(ctx), link)
    if "sim_serials" not in _found():
        return _empty_stage("released", f"The pump serial numbers (sim_serials) are {NOT_GENERATED}.", link)
    serials = ctx["serials"]
    if not serials:
        return _empty_stage("released", "No pump serial numbers in scope.", link)
    by = defaultdict(int)
    for s in serials:
        by[s["status"]] += 1
    released = [s for s in serials if s["status"] == RELEASED]
    finished = [o for o in ctx["orders"] if o["order_level"] == FINISHED]
    receipts = [data["receipt_of"][o["order_no"]] for o in finished if o["order_no"] in data["receipt_of"]]
    if ctx["kind"] == "serial":
        receipts = [r for r in receipts if r["finished_lot_no"] == ctx["serial"]["finished_lot_no"]]
    approved, problem = _approved_reports(s.get("test_report_doc") for s in released)
    with_doc = [s for s in released if s.get("test_report_doc")]
    facts = [_fact("Released", f"{_count(len(released))} of {_plural(len(serials), 'pump')}", "simulated")]
    if receipts:
        facts.append(_fact("Finished-goods receipts", f"{_count(sum(int(_num(r['qty_received'])) for r in receipts))} "
                                                      f"units on {_plural(len(receipts), 'real SI receipt')}", "real"))
    if approved is None:
        facts.append(_fact("Test reports", problem, "simulated"))
    else:
        ok = sum(1 for s in with_doc if s["test_report_doc"] in approved)
        ctx["no_test_reports"] = bool(released) and ok == 0
        facts.append(_fact("Test reports", f"{_count(ok)} of {_count(len(released))} released pumps have an "
                                           "approved test report in the registry", "simulated"))
    if ctx["kind"] == "serial":
        s = ctx["serial"]
        status = "done" if s["status"] == RELEASED else "held"
        text = (f"Released {(_iso(s.get('released_at')) or '')[:10]}".strip() if s["status"] == RELEASED
                else f"{s['status']}" + (f" at operation {int(_num(s['scrap_op_no']))}"
                                         if s.get("scrap_op_no") not in (None, "") else ""))
    else:
        status = "done" if released else "held"
        text = ", ".join(f"{_count(by[k])} {k.lower()}" for k in (RELEASED, HELD, SCRAPPED) if by.get(k))
    if ctx.get("no_test_reports"):
        text += "; no approved test report in the registry"
    rows = [{"serial_no": s["serial_no"], "order_no": s["order_no"], "status": s["status"],
             "assembled_at": _iso(s.get("assembled_at")), "released_at": _iso(s.get("released_at")),
             "checks_passed": "Yes" if production._checks_passed(s) else "No",
             "test_report_doc": s.get("test_report_doc"),
             "test_report_approved": (None if approved is None or not s.get("test_report_doc")
                                      else "Yes" if s["test_report_doc"] in approved else "No")}
            for s in serials]
    details = [_fact("Release rule", production.DEFINITIONS["release"], "simulated")]
    for r in receipts[:5]:
        details.append(_fact(f"Receipt {r['receipt_doc_no']}", f"{_count(int(_num(r['qty_received'])))} units of "
                                                               f"{r['finished_lot_no']} on "
                                                               f"{(_iso(r.get('received_at')) or '')[:10]}", "real"))
    if ctx["kind"] == "serial":
        s = ctx["serial"]
        details += [_fact("Release note", s.get("release_note") or "-", "simulated"),
                    _fact("Location", s.get("location_code") or "-", "simulated")]
    records = _records("Pump serial numbers", _columns(
        ("serial_no", "Serial"), ("order_no", "Order"), ("status", "Status"), ("assembled_at", "Assembled"),
        ("released_at", "Released"), ("checks_passed", "Checks passed"), ("test_report_doc", "Test report"),
        ("test_report_approved", "Approved in registry")), rows, "simulated")
    return _stage("released", status, text, facts, link=link, records=records, details=details)


def _scope_allocations(ctx, alloc):
    if ctx["kind"] == "product":
        return [a for a in alloc["rows"] if a["product_code"] == ctx["product"]]
    names = {s["serial_no"] for s in ctx["serials"]}
    return [a for a in alloc["rows"] if a.get("serial_no") in names]


# ---------- KPIs, charts ----------

def _kpi(key, label, value, unit, sub, source="simulated"):
    return {"key": key, "label": label, "value": value, "unit": unit, "sub": sub, "source": source,
            "formula": FORMULAS[key]}


def _kpis(ctx):
    orders = ctx["orders"] if ctx["data"]["ready"] else []
    started = sum(int(_num(o["started_qty"])) for o in orders)
    good = sum(int(_num(o["good_qty"])) for o in orders)
    rework = sum(int(_num(o["rework_qty"])) for o in orders)
    scrap = sum(int(_num(o["scrap_qty"])) for o in orders)
    finished = [o for o in orders if o["order_level"] == FINISHED]
    hours = [h for h in (_hours_of(o) for o in finished) if h is not None]
    alloc = (_allocations(ctx["product"]) if ctx["product"] and (orders or ctx["kind"] == "product")
             else {"ready": False, "rows": [], "shipment": {}})
    allocs = _scope_allocations(ctx, alloc) if alloc["ready"] else []
    ships = {a["shipment_no"]: alloc["shipment"].get(a["shipment_no"]) for a in allocs if a.get("shipment_no")}
    delivered = [s for s in ships.values() if s and s.get("status") == DELIVERED]
    on_time = sum(1 for s in delivered if s.get("on_time") == "Y")
    left_out = len(finished) - len(hours)
    return [
        _kpi("fpy_pct", "First-pass yield", _pct(good - rework, started, 2), "%",
             f"{_count(good - rework)} of {_count(started)} units right first time" if started else "No units started"),
        _kpi("scrap_pct", "Scrap", _pct(scrap, started, 2), "%",
             f"{_count(scrap)} of {_count(started)} units scrapped" if started else "No units started"),
        _kpi("on_time_pct", "Delivered on time", _pct(on_time, len(delivered), 1), "%",
             f"{on_time} of {_plural(len(delivered), 'delivered shipment')} by the real promised date"
             if delivered else ("No delivered shipment in scope" if alloc["ready"]
                                else f"Shipments {NOT_GENERATED}")),
        _kpi("avg_production_hours", "Production time", _r(sum(hours) / len(hours), 1) if hours else None, "h",
             (f"Average over {_plural(len(hours), 'final-assembly order')}, actual start to finish"
              + (f"; {left_out} without both times left out" if left_out else "")) if hours
             else "No final-assembly order with an actual start and finish"),
    ]


def _charts(ctx):
    data = ctx["data"]
    orders = ctx["orders"] if data["ready"] else []
    months = defaultdict(lambda: {"good": 0, "scrap": 0})
    for o in orders:
        day = _day(o.get("actual_finish"))
        if day:
            m = months[day.strftime("%Y-%m")]
            m["good"] += int(_num(o["good_qty"]))
            m["scrap"] += int(_num(o["scrap_qty"]))
    names = {o["order_no"] for o in orders}
    reasons = {}
    for nc in (data["ncs"] if data["ready"] else []):
        if nc["order_no"] not in names:
            continue
        label = f"{nc['defect_code']} {nc.get('defect_description') or ''}".strip()
        r = reasons.setdefault(label, {"reason": label, "count": 0, "qty": 0.0})
        r["count"] += 1
        r["qty"] += _num(nc["qty_affected"])
    finished = [o for o in orders if o["order_level"] == FINISHED]
    units = sum(int(_num(o["good_qty"])) for o in finished)
    if ctx["kind"] == "serial":
        units = units or 1

    def per_unit(total):
        return _r(total / units, 2) if units else None

    elements = []
    if finished and units:
        elements = [
            {"element": "Material per pump", "planned_inr": per_unit(sum(_num(o["planned_material_cost_inr"]) for o in finished)),
             "actual_inr": per_unit(sum(_num(o["actual_material_cost_inr"]) for o in finished))},
            {"element": "Operations per pump", "planned_inr": per_unit(sum(_num(o["planned_operation_cost_inr"]) for o in orders)),
             "actual_inr": per_unit(sum(_num(o["actual_operation_cost_inr"]) for o in orders))},
            {"element": "Scrap material per pump (inside the actual material)", "planned_inr": None,
             "actual_inr": per_unit(sum(_num(o["scrap_material_cost_inr"]) for o in orders))},
        ]
    forecast, forecast_missing = None, None
    if ctx["product"]:
        rows, forecast_missing = _forecast(ctx["product"])
        if rows:
            first = _day(rows[0].get("month_start"))
            method, version = rows[0].get("method"), rows[0].get("model_version")
            forecast = {"source": "ml", "model": " / ".join(str(x) for x in (method, version) if x) or None,
                        "history": _history(ctx["product"], first) if first else [],
                        "points": [{"month": _day(r["month_start"]).strftime("%Y-%m") if _day(r.get("month_start"))
                                    else r.get("forecast_month"), "forecast": _r(r.get("forecast_units"), 1),
                                    "low": _r(r.get("low_units"), 1), "high": _r(r.get("high_units"), 1)}
                                   for r in rows],
                        "note": NOTES["forecast"] + (" It is the forecast of the whole product, not of this "
                                                     f"{ctx['kind']}." if ctx["kind"] != "product" else "")}
    else:
        forecast_missing = "No product in scope, so no demand forecast."
    return {"production": {"source": "simulated",
                           "points": [{"month": k, **months[k]} for k in sorted(months)]},
            "quality": {"source": "simulated",
                        "reasons": sorted(({**r, "qty": _r(r["qty"], 3)} for r in reasons.values()),
                                          key=lambda r: (-r["count"], -r["qty"], r["reason"]))},
            "cost": {"source": "simulated", "elements": elements},
            "forecast": forecast, "forecast_missing": forecast_missing}
