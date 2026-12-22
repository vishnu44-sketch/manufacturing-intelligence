"""The Product Lifecycle page (18-Dec): one client-facing view that follows a product or one sales order along 8 stages -
RFQ -> To Be Costing -> Order -> Procurement -> Planning -> Production -> Shipment -> Delivery - and the raw material
flow inside it (raw material in -> purchasing -> BOM requirements -> operations and quality -> finished product out),
with the design BOM, the manufacturing BOM, quality, scrap and as-built traceability at their points. The page's own
detail panels replace the old detail pages: every stage and flow step carries its detail (key facts, short lists of
at most LIST_ROWS records, a small chart) in the reply.

Ideas only (no code, text or assets) from the Open-MES demo: connected records, a left-to-right work-order flow,
planning and serial traceability.

Nothing is stored and nothing is worked out twice. The simulated digital thread comes from journey.py (its scope of a
product, its stage functions with their facts, records and links-free details, its KPIs and charts), which itself
calls bom.py, production.py and order_to_sale.py. This module reads the REAL rows itself, read-only, with fixed SQL
and driver parameters through warehouse.run_select_params: the product (dim_products), its sales order lines
(fact_sales_order_lines + dim_customers) and its invoice / credit note lines (fact_invoice_lines); and the demo RFQs
(sim_rfqs). Replies are kept CACHE_SECONDS.

Sources (every KPI, fact and list says which; the API keeps these kind keys, the page shows no label for "real" /
"demo"): "real" (sales orders, invoices, credit notes, customers, the real finished-goods receipts the sim_* orders are
anchored on), "demo" (the generated sim_* records - RFQs, BOM, purchasing, planning, production, quality, serials,
shipments), "estimated" (the cost estimate of an RFQ, the BOM standard material cost, the Cost Estimator), "predicted"
(ml_* outputs) and "unavailable" (Data unavailable). 18-Dec (owner): no user-visible text says demo / simulated /
synthetic (stage_analysis.clean strips the generators' name tags from the whole reply). Rules:
- a stage without records is "unavailable" with the reason; nothing is filled in to make the journey look complete;
- coverage (18-Dec): BOM, production, purchasing, serials and shipments exist for every sold product of the seven
  categories (FG00849 is the example); RFQs for every real order line;
- dates are shown as recorded. A shipment dated before its real invoice is counted as a date conflict, never as
  dispatched; a pump built before the order date was built for stock and is said so (the link order -> pump is the
  allocation of the pump to the order's real invoice line, sim_serial_allocations).

GET /api/lifecycle?product=FG00849 | ?line=<sales_order_line_id> | ?so=<so_number>[&fy=2425][&product=CODE]
  so: the lines of that sales order (the newest financial year when fy is not given); with product the line of that
  product, else the first line - the other lines of the order are offered in "orders".
  -> {"ready", "error", "scope": {"kind": "product"|"order", "product_code", "product_description", "category",
       "coverage": "full"|"bom"|"sales", "coverage_text", "title", "line": LINE|null},
      "stages": [STAGE x 8 in STAGES order], "flow": [STEP x 5 in FLOW order],
      "orders": [LINE] (product scope: the newest sales order lines to switch to; order scope: the other lines of the
      same sales order), "gaps": [str], "sources": {key: label}}
  STAGE = {"key", "title", "status" (STATUSES), "status_text", "sources": [source], "kpis": [{"label", "value",
           "source"[, "trend": [float], "status": "good"|"watch"|"act"]}] (at most 3), "visual": VISUAL|null,
           "note": str|null, "detail": DETAIL, "analysis": ANALYSIS|null}
  STEP  = {"key", "title", "text", "sources", "points": [{"key", "label", "value", "source"}], "detail": DETAIL,
           "analysis": ANALYSIS|null}
  ANALYSIS (stage_analysis.py) = {"past": {"headline", "text", "trend": {"metric", "unit", "points": [{"period",
           "value"}]}}, "present": {"headline", "text", "status"}, "future": {"headline", "decisions": [str]}} - the
           Past / Present / Future of the stage over financial-year quarters, worked out by fixed rules from the
           PRODUCT's quarterly numbers (an order line shows its product's); null when the stage is unavailable or has
           no quarterly numbers. A KPI that shows the analysed metric also gets its "trend" and "status".
  VISUAL = {"kind": "bar", "caption", "segments": [{"label", "value", "tone"}]} |
           {"kind": "steps", "caption", "steps": [{"label", "done"}]}         tone: good | info | warn | bad | muted
  DETAIL = {"facts": [{"label", "value", "source"}], "lists": [{"title", "source", "columns": [{"key", "label"}],
            "rows", "total"}], "chart": {"title", "source", "unit", "rows": [{"label", "values": [{"label", "value",
            "tone"}]}]}|null, "tool": {"label", "href"}|null (only the Cost Estimator)}
  LINE = {"line_id", "so_number", "fy", "order_date", "promised_date", "qty", "status", "customer_code",
          "customer_name", "product_code"}
GET /api/lifecycle/search?q=TEXT -> {"products": [{"code", "description", "coverage"}], "orders": [LINE],
  "example": {"kind": "product", "value": "FG00849"}, "error": null}
  22-Dec: the orders come with the full chain first (Closed = invoiced), then the open ones, then the canceled ones;
  each order also has "progress": "full" | "open" | "canceled" (the picker marks an open one "Open - in progress").

Errors: BadRequest (400) a value that cannot be one; NotFound (404) an unknown product / line / sales order;
Unavailable (503, MYSQL_DOWN) MySQL down - never a 500. The views are in lifecycle_api.py.
"""
import logging
import re
import threading
import time
from collections import Counter, defaultdict

from . import journey, production, stage_analysis
from .rag import warehouse

log = logging.getLogger(__name__)

STAGES = (("rfq", "RFQ"), ("costing", "To Be Costing"), ("order", "Order"), ("procurement", "Procurement"),
          ("planning", "Planning"), ("production", "Production"), ("shipment", "Shipment"), ("delivery", "Delivery"))
STAGE_KEYS = tuple(k for k, _ in STAGES)
FLOW = (("raw_material", "Raw material in"), ("purchasing", "Purchasing"), ("bom", "BOM requirements"),
        ("operations", "Operations and quality"), ("finished_goods", "Finished product out"))
FLOW_KEYS = tuple(k for k, _ in FLOW)
SOURCES = {"real": "Sales records", "demo": "Plant records", "estimated": "Estimated", "predicted": "Predicted (ML)",
           "unavailable": "Data unavailable"}
STATUSES = ("done", "in_progress", "attention", "unavailable", "not_applicable")
TONES = ("good", "info", "warn", "bad", "muted")
EXAMPLE = {"kind": "product", "value": "FG00849"}
COVERAGE_TEXT = {
    "full": "Full thread: BOM, purchasing, planning, production, serials and shipments around the sales orders and "
            "invoices.",
    "bom": "BOM only: this product has a BOM, but no purchasing, production or shipment records.",
    "sales": "Sales data only: no BOM, purchasing, production or shipment records for this product.",
}
LIST_ROWS = 10
ORDER_CHOICES = 8
SEARCH_LIMIT = 12
CACHE_SECONDS = 300
IN_CHUNK = 400
MAX_ROWS = 100_000
CLOSED = ("Closed", "Completed")
FINISHED = journey.FINISHED
DELIVERED = journey.DELIVERED
RELEASED = journey.RELEASED

MYSQL_DOWN = "The lifecycle records (MySQL) can't be read right now - please try again in a minute."
ONE_SCOPE = "Choose a product (e.g. product=FG00849) or a sales order (line=<sales order line id> or so=<number>)."
BAD_PRODUCT = "Choose a product code, e.g. FG00849."
BAD_LINE = "A sales order line id is a number, e.g. line=382."
BAD_SO = "A sales order number is a number, e.g. so=125 (with fy=2425 for its financial year)."
BAD_FY = "Give the financial year as four digits, e.g. fy=2425 for Apr 2024 - Mar 2025."
BAD_QUERY = "Type up to 40 letters, digits, spaces or - . _ / to search."
NO_PRODUCT = "There is no product {code} in the item master."
NO_LINE = "There is no sales order line {line} in the real sales orders."
NO_SO = "There is no sales order {so}{fy} in the real sales orders."
NO_THREAD = ("No purchasing, planning or production records for {code}: these records exist only for products with "
             "sales invoices.")
NO_SHIPMENT = ("There is no shipment record for this {what} (units sold from stock made before the production records "
               "start have none).")
ANALYSED = {   # stage / step key -> the KPI label that shows the analysed metric (it gets the trend and status)
    "rfq": "Win rate", "costing": "Quoted margin", "planning": "Finished by the planned date",
    "production": "First-pass yield", "delivery": "On time against the real promised date"}
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
NUMBER = re.compile(r"\d{1,10}")
FY = re.compile(r"\d{4}")
QUERY = re.compile(r"[A-Za-z0-9 ._/-]{0,40}")


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A value that cannot be one."""


class NotFound(Exception):
    """No such product / sales order line."""


# ---------- reading (fixed SQL, driver parameters, read-only, kept a while) ----------

PRODUCT_SQL = ("SELECT product_id, product_code, product_description AS description, "
               "COALESCE(product_category, sap_segment, 'Not classified') AS category FROM dim_products "
               "WHERE product_code = %s AND product_id <> -1")
LINE_COLUMNS = ("SELECT s.sales_order_line_id, s.so_number, s.order_date, s.delivery_date AS promised_date, s.status, "
                "s.quantity, s.unit_price, s.total_amount, s.product_id, p.product_code, c.customer_code, "
                "c.customer_name FROM fact_sales_order_lines s JOIN dim_products p ON p.product_id = s.product_id "
                "LEFT JOIN dim_customers c ON c.customer_id = s.customer_id ")
LINES_SQL = LINE_COLUMNS + "WHERE s.product_id = %s ORDER BY s.order_date DESC, s.sales_order_line_id DESC"
LINE_SQL = LINE_COLUMNS + "WHERE s.sales_order_line_id = %s"
SO_SQL = LINE_COLUMNS + "WHERE s.so_number = %s AND s.product_id <> -1 ORDER BY s.order_date DESC, s.sales_order_line_id"
INVOICES_SQL = ("SELECT invoice_line_id, invoice_number, invoice_date, document_type, net_quantity, net_taxable_value, "
                "so_number, so_date FROM fact_invoice_lines WHERE product_id = %s "
                "AND document_type IN ('INVOICE', 'CREDIT_NOTE')")
RFQS_SQL = ("SELECT rfq_no, rfq_line_no, qty, enquiry_date, quote_no, quote_date, quoted_unit_price_inr, "
            "estimated_unit_cost_inr, cost_basis, quoted_margin_pct, status, lost_reason, decision_date, so_number, "
            "sales_order_line_id FROM sim_rfqs WHERE product_code = %s ORDER BY enquiry_date DESC, rfq_no, rfq_line_no")
AS_BUILT_COUNT_SQL = "SELECT DISTINCT serial_no FROM sim_as_built_lines WHERE serial_no IN ({marks})"
SEARCH_PRODUCTS_SQL = ("SELECT p.product_code, p.product_description AS description FROM dim_products p "
                       "WHERE p.product_id <> -1 AND (p.product_code LIKE %s OR p.product_description LIKE %s) "
                       "AND EXISTS (SELECT 1 FROM fact_sales_order_lines s WHERE s.product_id = p.product_id) "
                       "ORDER BY p.product_code LIMIT 40")
# 22-Dec: the order lines with the full chain (Closed = invoiced) first, the open ones after, the canceled ones last
LINE_PROGRESS_ORDER = "CASE s.status WHEN 'Closed' THEN 0 WHEN 'Open' THEN 1 ELSE 2 END"
LINE_PROGRESS = {"Closed": "full", "Open": "open"}
SEARCH_LINES_SQL = (LINE_COLUMNS + "WHERE s.product_id <> -1 AND (s.so_number = %s OR s.sales_order_line_id = %s) "
                    "ORDER BY " + LINE_PROGRESS_ORDER + ", s.order_date DESC, s.sales_order_line_id LIMIT "
                    + str(SEARCH_LIMIT))
SEARCH_PRODUCT_LINES_SQL = (LINE_COLUMNS + "WHERE p.product_code = %s ORDER BY " + LINE_PROGRESS_ORDER
                            + ", s.order_date DESC, s.sales_order_line_id DESC LIMIT " + str(SEARCH_LIMIT))

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept replies (tests; new records show at once)."""
    with _lock:
        _cache.clear()


def _cached(key, make, ok=lambda value: True):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    if ok(value):
        with _lock:
            _cache[key] = (now, value)
    return value


def _rows(sql, params=()):
    """[{column: value}] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Lifecycle: the records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): production._plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _call(make):
    """A read of journey.py (and the modules it calls); their 'MySQL down' becomes ours."""
    try:
        return make()
    except (journey.Unavailable, production.Unavailable) as exc:
        raise Unavailable(MYSQL_DOWN) from exc


def _found():
    return _call(journey._found)


# the sources (each one small function, so a test can give its own)

def _product(code):
    rows = _cached(("product", code), lambda: _rows(PRODUCT_SQL, (code,)))
    return rows[0] if rows else None


def _lines(product_id):
    return _cached(("lines", product_id), lambda: _rows(LINES_SQL, (product_id,)))


def _line(line_id):
    rows = _rows(LINE_SQL, (line_id,))
    return rows[0] if rows else None


def _so_lines(so_number):
    return _rows(SO_SQL, (so_number,))


def _invoices(product_id):
    return _cached(("invoices", product_id), lambda: _rows(INVOICES_SQL, (product_id,)))


def _rfqs(code):
    """(rows, None) or ([], the reason there are none)."""
    if "sim_rfqs" not in _found():
        return [], "The RFQ and quotation records (sim_rfqs) are not generated yet."
    return _cached(("rfqs", code), lambda: _rows(RFQS_SQL, (code,))), None


def _allocations(product):
    """{"ready", "rows", "shipment": {shipment_no: row}} - the product's demo serial allocations and the shipments
    they name (journey.py)."""
    return _call(lambda: journey._allocations(product))


def _as_built(serial_nos):
    """The serials (of these) that have as-built lines (sim_as_built_lines)."""
    if "sim_as_built_lines" not in _found():
        return None
    names = sorted(set(serial_nos))
    found = set()
    for start in range(0, len(names), IN_CHUNK):
        part = names[start:start + IN_CHUNK]
        sql = AS_BUILT_COUNT_SQL.format(marks=", ".join(["%s"] * len(part)))
        found |= {r["serial_no"] for r in _rows(sql, part)}
    return found


def _thread(product, invoice_line_ids=None, order_day=None):
    """The simulated digital thread of a product (invoice_line_ids None) or of the pumps allocated to these real
    invoice lines: {"ready", "missing", "ctx", "stages": {journey stage key: stage}, "kpis": {key: kpi}, "charts",
    "summary"} - kept a while."""
    key = ("thread", product, tuple(sorted(invoice_line_ids)) if invoice_line_ids is not None else None)
    return _cached(key, lambda: _thread_read(product, invoice_line_ids, order_day))


def _thread_read(product, invoice_line_ids, order_day):
    try:
        if invoice_line_ids is None:
            ctx = _call(lambda: journey._scope(product, "", ""))
        else:
            ctx = _line_ctx(product, invoice_line_ids)
    except (journey.NotFound, journey.BadRequest):
        return {"ready": False, "missing": NO_THREAD.format(code=product), "ctx": None, "stages": {}, "kpis": {},
                "charts": None, "summary": None, "bom": None}
    if ctx.get("unready"):
        return {"ready": False, "missing": ctx["unready"], "ctx": None, "stages": {}, "kpis": {}, "charts": None,
                "summary": None, "bom": None}
    bom = _bom_summary(ctx)
    stages = {"design_bom": _call(lambda: journey._design(ctx))}
    if not ctx["data"]["ready"] or not ctx["orders"]:
        missing = ctx.get("no_serials") or NO_THREAD.format(code=product)
        return {"ready": False, "missing": missing, "ctx": None, "stages": stages, "kpis": {}, "charts": None,
                "summary": None, "bom": bom}
    for key, make in (("raw_material", journey._raw_material), ("sourcing", journey._sourcing),
                      ("final_assembly", lambda c: journey._level(c, "final_assembly")),
                      ("quality", journey._quality), ("released", journey._released)):
        stages[key] = _call(lambda: make(ctx))
    kpis = {k["key"]: k for k in _call(lambda: journey._kpis(ctx))}
    charts = _call(lambda: journey._charts(ctx))
    return {"ready": True, "missing": None, "ctx": None, "stages": stages, "kpis": kpis, "charts": charts,
            "summary": _summary(ctx, order_day), "bom": bom}


def _line_ctx(product, invoice_line_ids):
    """A journey scope of the pumps allocated to these real invoice lines (the orders that built them)."""
    data = _call(lambda: journey._production(product))
    bom_reply, bom_missing = _call(lambda: journey._bom_reply(product=product))
    ctx = {"data": data, "kind": "order", "product": product, "order_no": None, "serial_no": None, "serial": None,
           "built": [], "orders": [], "issues": [], "serials": [], "top": None, "bom": bom_reply,
           "bom_missing": bom_missing}
    alloc = _allocations(product)
    names = {a["serial_no"] for a in alloc["rows"]
             if a.get("serial_no") and int(journey._num(a["invoice_line_id"])) in invoice_line_ids}
    if not data["ready"] or not names:
        ctx["no_serials"] = ("No pump with a serial number was allocated to this order line, so it has no "
                             "purchasing, planning or production trace (its units were shipped from stock made "
                             "before the production records start, or it is not invoiced yet).")
        return ctx
    serials = [s for s in _call(lambda: journey._serial_rows(data)) if s["serial_no"] in names]
    tops = sorted({s["order_no"] for s in serials if s["order_no"] in data["order"]})
    orders = [o for t in tops for o in journey._tree(data, t)]
    ctx.update(serials=serials, orders=orders, top=data["order"][tops[0]] if tops else None,
               order_no=tops[0] if tops else None)
    ctx["issues"] = [i for o in orders for i in data["issues_of"].get(o["order_no"], [])]
    if tops:
        reply, missing = _call(lambda: journey._bom_reply(order_no=tops[0]))
        if reply:
            ctx["bom"], ctx["bom_missing"] = reply, missing
    return ctx


def _bom_summary(ctx):
    reply = ctx.get("bom")
    if not reply:
        return None
    totals = reply["explosion"]["totals"]
    mbom = (reply.get("mbom") or {}).get("revision")
    if ctx.get("top") and ctx["data"]["ready"]:
        mbom = (ctx["data"]["bom"].get(ctx["top"]["bom_id"]) or {}).get("revision") or mbom
    raw = [p["raw_item_code"] for p in (reply.get("raw_materials") or {}).get("by_item", [])]
    return {"ebom": (reply.get("ebom") or {}).get("revision"), "mbom": mbom, "lines": totals.get("lines"),
            "made": totals.get("made_items"), "bought": totals.get("bought_items"),
            "material_cost_inr": (_num(totals["material_cost_inr"]) / (_num(reply["explosion"].get("qty")) or 1.0)
                                  if totals.get("material_cost_inr") is not None else None),
            "raw_items": raw}


def _summary(ctx, order_day):
    """The counts of the thread in scope (supplier lots and purchasing, planning, production, quality, release)."""
    data, orders = ctx["data"], ctx["orders"]
    num = journey._num
    lots = journey._supplier_lots(ctx, raw=False)
    raw_lots = [n for n, v in lots.items()
                if (data["item"].get(v["lot"]["item_code"]) or {}).get("item_type") == journey.RAW]
    supply = _call(lambda: journey._supply(lots))
    have_supply = len(supply["missing"]) < len(production.SUPPLY_TABLES)
    pos, grns, osps, iqc, iqc_ok = set(), set(), {}, 0, 0
    for lot_no in lots:
        found = supply["by_lot"].get(lot_no, {}) if have_supply else {}
        pos |= {p["po_no"] for p in found.get("sim_purchase_order_lines", [])}
        grns |= {g["grn_no"] for g in found.get("sim_goods_receipts", [])}
        checks = found.get("sim_incoming_inspections", [])
        iqc += len(checks)
        iqc_ok += sum(1 for i in checks if str(i.get("result") or "").lower().startswith("accept"))
        for o in found.get("sim_outside_process_orders", []):
            osps[o["osp_no"]] = o
    finished = [o for o in orders if o["order_level"] == FINISHED]
    delays = [d for d in (production._hours(o.get("planned_finish"), o.get("actual_finish")) for o in orders)
              if d is not None]
    planned_h = [h for h in (journey._planned_hours_of(o) for o in finished) if h is not None]
    actual_h = [h for h in (journey._hours_of(o) for o in finished) if h is not None]
    before = 0
    if order_day:
        before = sum(1 for o in finished if journey._day(o.get("actual_finish")) and
                     journey._day(o.get("actual_finish")) < order_day)
    names = {o["order_no"] for o in orders}
    results = [r for r in data["results"] if r["order_no"] in names and int(num(r["attempt"])) == 1]
    ncs = [n for n in data["ncs"] if n["order_no"] in names]
    logs = [g for o in orders for g in data["logs_of"].get(o["order_no"], [])]
    serials = ctx["serials"]
    by_status = Counter(s["status"] for s in serials)
    released = [s for s in serials if s["status"] == RELEASED]
    approved, _problem = journey._approved_reports(s.get("test_report_doc") for s in released)
    traced = _as_built([s["serial_no"] for s in serials]) if serials else set()
    return {
        "lots": len(lots), "raw_lots": len(raw_lots),
        "suppliers": len({v["lot"].get("supplier_id") for v in lots.values() if v["lot"].get("supplier_id")}),
        "supply_ready": have_supply, "pos": len(pos), "grns": len(grns), "iqc": iqc, "iqc_ok": iqc_ok,
        "osp": len(osps), "osp_open": sum(1 for o in osps.values() if o.get("status") == journey.OSP_OPEN),
        "orders": len(orders), "finished_orders": len(finished),
        "open_orders": sum(1 for o in orders if o["status"] not in CLOSED),
        "planned_qty": sum(int(num(o["planned_qty"])) for o in finished),
        "judged": len(delays), "late": sum(1 for d in delays if d > 0),
        "planned_hours": sum(planned_h) / len(planned_h) if planned_h else None,
        "actual_hours": sum(actual_h) / len(actual_h) if actual_h else None,
        "built_before_order": before,
        "started": sum(int(num(o["started_qty"])) for o in orders),
        "good": sum(int(num(o["good_qty"])) for o in orders),
        "scrap": sum(int(num(o["scrap_qty"])) for o in orders),
        "rework": sum(int(num(o["rework_qty"])) for o in orders),
        "measured": sum(int(num(r["n"])) for r in results),
        "passed": sum(int(num(r["n"])) for r in results if r["result"] == "Pass"),
        "ncs": len(ncs), "open_ncs": sum(1 for n in ncs if n["status"] == "Open"),
        "operations": len(logs), "work_centres": len({g["work_centre_code"] for g in logs if g.get("work_centre_code")}),
        "serials": len(serials), "released": len(released), "held": by_status.get(journey.HELD, 0),
        "scrapped": by_status.get(journey.SCRAPPED, 0),
        "reports_ok": (sum(1 for s in released if s.get("test_report_doc") in approved)
                       if approved is not None else None),
        "traced": len(traced) if traced is not None else None,
        "first_serial": serials[0]["serial_no"] if serials else None,
    }


# ---------- small helpers ----------

_num, _pct, _count, _qty, _inr, _plural, _day = (journey._num, journey._pct, journey._count, journey._qty, journey._inr,
                                                 journey._plural, journey._day)

JOURNEY_SOURCE = {"real": "real", "simulated": "demo", "planned": "demo", "ml": "predicted"}


def _src(source):
    """A journey source as ours ('mixed' -> real + demo)."""
    return ["real", "demo"] if source == "mixed" else [JOURNEY_SOURCE.get(source, "demo")]


def _kpi(label, value, source):
    return {"label": label, "value": str(value), "source": source}


def _iso(value):
    day = _day(value)
    return day.isoformat() if day else None


def _bar(caption, *segments):
    parts = [{"label": label, "value": value, "tone": tone} for label, value, tone in segments if value]
    return {"kind": "bar", "caption": caption, "segments": parts} if parts else None


def _steps(caption, *steps):
    return {"kind": "steps", "caption": caption, "steps": [{"label": label, "done": bool(done)} for label, done in steps]}


def _list(title, source, columns, rows):
    rows = list(rows)
    return {"title": title, "source": source, "columns": [{"key": k, "label": label} for k, label in columns],
            "rows": rows[:LIST_ROWS], "total": len(rows)}


def _journey_list(stage):
    """A journey stage's records as one of our short lists ([] when it has none)."""
    if not stage or not stage.get("records") or not stage["records"]["rows"]:
        return []
    r = stage["records"]
    return [{"title": r["title"], "source": _src(r["source"])[0],
             "columns": r["columns"], "rows": r["rows"][:LIST_ROWS], "total": r["total"]}]


def _journey_facts(stage, limit=8):
    if not stage:
        return []
    facts = list(stage.get("facts") or []) + list(stage.get("details") or [])
    return [_kpi(f["label"], f["value"], _src(f["source"])[-1]) for f in facts[:limit]]


def _detail(facts=(), lists=(), chart=None, tool=None):
    return {"facts": list(facts), "lists": [x for x in lists if x], "chart": chart, "tool": tool}


def _stage(key, status, status_text, kpis=(), visual=None, note=None, detail=None, sources=None):
    kpis = list(kpis)[:3]
    found = sources or list(dict.fromkeys(k["source"] for k in kpis)) or ["unavailable"]
    return {"key": key, "title": dict(STAGES)[key], "status": status, "status_text": status_text, "sources": found,
            "kpis": kpis, "visual": visual, "note": note, "detail": detail or _detail(), "analysis": None}


def _unavailable(key, reason, kpis=(), detail=None):
    kpis = list(kpis)
    return _stage(key, "unavailable", "Data unavailable", kpis, note=reason, detail=detail,
                  sources=list(dict.fromkeys(["unavailable"] + [k["source"] for k in kpis])))


def _fy(day):
    day = _day(day)
    if not day:
        return None
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def _line_json(r):
    return {"line_id": int(_num(r["sales_order_line_id"])), "so_number": int(_num(r["so_number"])),
            "fy": _fy(r.get("order_date")), "order_date": _iso(r.get("order_date")),
            "promised_date": _iso(r.get("promised_date")), "qty": journey._r(r.get("quantity"), 3),
            "status": r.get("status"), "customer_code": r.get("customer_code"),
            "customer_name": r.get("customer_name"), "product_code": r.get("product_code")}


# ---------- the scope ----------

def _key(value, pattern, message, upper=True):
    text = (value or "").strip()
    text = text.upper() if upper else text
    if text and not pattern.fullmatch(text):
        raise BadRequest(message)
    return text


def _scope(product, line, so, fy):
    product = _key(product, ITEM_CODE, BAD_PRODUCT)
    line = _key(line, NUMBER, BAD_LINE)
    so = _key(so, NUMBER, BAD_SO)
    fy = _key(fy, FY, BAD_FY)
    if line and so or not (product or line or so) or (fy and not so):
        raise BadRequest(ONE_SCOPE)
    picked, others = None, []
    if line:
        picked = _line(int(line))
        if not picked:
            raise NotFound(NO_LINE.format(line=line))
    elif so:
        rows = _so_lines(int(so))
        if fy:
            rows = [r for r in rows if _fy(r.get("order_date")) == fy]
        elif rows:
            newest = max(_fy(r.get("order_date")) or "" for r in rows)
            rows = [r for r in rows if (_fy(r.get("order_date")) or "") == newest]
        if not rows:
            raise NotFound(NO_SO.format(so=so, fy=f" of FY {fy}" if fy else ""))
        mine = [r for r in rows if r.get("product_code") == product] if product else []
        picked = (mine or rows)[0]
        others = [r for r in rows if r is not picked]
    if picked:
        product = picked["product_code"]
    row = _product(product)
    if not row:
        raise NotFound(NO_PRODUCT.format(code=product))
    return {"product": row, "line": picked, "others": others}


# ---------- the stages ----------

def _rfq_stage(sc, rfqs, missing):
    line = sc["line"]
    if line is not None:
        rfqs = [r for r in rfqs if r.get("sales_order_line_id") not in (None, "")
                and int(_num(r["sales_order_line_id"])) == int(_num(line["sales_order_line_id"]))]
    columns = (("rfq_no", "RFQ"), ("enquiry_date", "Enquiry"), ("quote_date", "Quoted"), ("qty", "Qty"),
               ("quoted_unit_price_inr", "Quoted INR / unit"), ("status", "Status"), ("lost_reason", "Lost because"))
    rows = [{"rfq_no": r["rfq_no"], "enquiry_date": _iso(r.get("enquiry_date")), "quote_date": _iso(r.get("quote_date")),
             "qty": journey._r(r.get("qty"), 3), "quoted_unit_price_inr": journey._r(r.get("quoted_unit_price_inr")),
             "status": r.get("status"), "lost_reason": r.get("lost_reason")} for r in rfqs]
    if missing or not rfqs:
        what = "order line" if line is not None else "product"
        return _unavailable("rfq", missing or f"No RFQ on record for this {what}.")
    if line is not None:
        r = rfqs[0]
        kpis = [_kpi("RFQ", r["rfq_no"], "demo"),
                _kpi("Enquiry and quote", f"asked {_iso(r.get('enquiry_date'))}, quoted {_iso(r.get('quote_date')) or '-'}",
                     "demo"),
                _kpi("Quoted price", f"{_inr(_num(r.get('quoted_unit_price_inr')))} per unit", "demo")]
        won = r.get("status") == "Won"
        visual = _steps("Enquiry to order", ("Enquiry", r.get("enquiry_date")), ("Quote", r.get("quote_date")),
                        ("Won", won))
        return _stage("rfq", "done" if won else "in_progress", "Won - became this sales order" if won else r.get("status"),
                      kpis, visual, detail=_detail(lists=[_list("The RFQ line behind this order", "demo", columns, rows)]))
    by = Counter(r.get("status") for r in rfqs)
    decided = len(rfqs) - by.get("Open", 0)
    value = sum(_num(r.get("qty")) * _num(r.get("quoted_unit_price_inr")) for r in rfqs if r.get("quote_no"))
    kpis = [_kpi("RFQ lines", f"{_count(len(rfqs))} ({_count(by.get('Won', 0))} won, {_count(by.get('Lost', 0))} lost, "
                              f"{_count(by.get('Open', 0))} open)", "demo"),
            _kpi("Win rate", f"{_pct(by.get('Won', 0), decided)} % of {_count(decided)} decided" if decided else "-",
                 "demo"),
            _kpi("Quoted value", _inr(value), "demo")]
    visual = _bar("RFQ lines by result", ("Won", by.get("Won", 0), "good"), ("Open", by.get("Open", 0), "info"),
                  ("Lost", by.get("Lost", 0), "bad"), ("No quote", by.get("No quote", 0), "muted"))
    status = "in_progress" if by.get("Open") else "done"
    text = f"{_count(by['Open'])} RFQ lines still open" if by.get("Open") else f"{_count(by.get('Won', 0))} RFQ lines won"
    reasons = Counter(r.get("lost_reason") for r in rfqs if r.get("status") == "Lost" and r.get("lost_reason"))
    facts = [_kpi(f"Lost on {k.lower()}", _plural(n, "RFQ line"), "demo") for k, n in reasons.most_common()]
    return _stage("rfq", status, text, kpis, visual,
                  detail=_detail(facts, [_list("Newest RFQ lines", "demo", columns, rows)]))


def _costing_stage(sc, rfqs, thread):
    line = sc["line"]
    if line is not None:
        rfqs = [r for r in rfqs if r.get("sales_order_line_id") not in (None, "")
                and int(_num(r["sales_order_line_id"])) == int(_num(line["sales_order_line_id"]))]
    priced = [r for r in rfqs if r.get("estimated_unit_cost_inr") not in (None, "")]
    bom = thread.get("bom")
    tool = {"label": "Open the Cost Estimator (STEP-based estimate)", "href": "/cost"}
    kpis = []
    if priced:
        cost = sum(_num(r["estimated_unit_cost_inr"]) for r in priced) / len(priced)
        price = sum(_num(r.get("quoted_unit_price_inr")) for r in priced) / len(priced)
        margins = [_num(r["quoted_margin_pct"]) for r in priced if r.get("quoted_margin_pct") not in (None, "")]
        kpis.append(_kpi("Estimated unit cost", _inr(cost) + ("" if len(priced) == 1 else f" (average of "
                                                                                       f"{_count(len(priced))} quotes)"),
                         "estimated"))
        if margins:
            kpis.append(_kpi("Quoted margin", f"{sum(margins) / len(margins):.1f} %", "estimated"))
    if bom and bom.get("material_cost_inr") is not None:
        kpis.append(_kpi("BOM standard material cost", f"{_inr(_num(bom['material_cost_inr']))} per unit", "estimated"))
    if not kpis:
        return _unavailable("costing", "No cost estimate for this product: no quoted RFQ with an estimated cost and no "
                                       "BOM. The Cost Estimator can estimate a part from its STEP file.",
                            detail=_detail(tool=tool))
    visual = None
    if priced and price > 0:
        visual = _bar("Average quoted price split (estimated)", ("Estimated cost", round(min(cost, price)), "info"),
                      ("Margin", round(max(price - cost, 0)), "good"))
    basis = Counter(r.get("cost_basis") for r in priced if r.get("cost_basis"))
    facts = [_kpi(f"Cost basis: {k}", _plural(n, "quote"), "estimated") for k, n in basis.most_common()]
    chart = None
    elements = ((thread.get("charts") or {}).get("cost") or {}).get("elements") or []
    if elements:
        chart = {"title": "Planned vs actual cost per pump", "source": "demo", "unit": "INR",
                 "rows": [{"label": e["element"], "values": [
                     {"label": "Planned", "value": e.get("planned_inr"), "tone": "muted"},
                     {"label": "Actual", "value": e.get("actual_inr"), "tone": "info"}]} for e in elements]}
    return _stage("costing", "done", "Estimated before the quote", kpis, visual, detail=_detail(facts, chart=chart, tool=tool))


def _link_invoices(lines, invoices):
    """{sales_order_line_id: [invoice rows]} - a real invoice / credit note line belongs to the first line of the same
    sales order (so_number + so_date = order date) and product (the rule of order_to_sale.py)."""
    key_of = {}
    for r in sorted(lines, key=lambda r: int(_num(r["sales_order_line_id"]))):
        key_of.setdefault((int(_num(r["so_number"])), _day(r.get("order_date"))), int(_num(r["sales_order_line_id"])))
    out = defaultdict(list)
    for i in invoices:
        if i.get("so_number") in (None, ""):
            continue
        lid = key_of.get((int(_num(i["so_number"])), _day(i.get("so_date"))))
        if lid is not None:
            out[lid].append(i)
    return out


def _invoiced(rows):
    return sum(_num(i["net_quantity"]) for i in rows if i["document_type"] == "INVOICE")


def _order_stage(sc, lines, of_line):
    line = sc["line"]
    columns = (("so_number", "SO"), ("fy", "FY"), ("order_date", "Ordered"), ("promised_date", "Promised"),
               ("qty", "Qty"), ("invoiced", "Invoiced"), ("status", "Status"), ("customer_code", "Customer"))

    def row(r):
        lid = int(_num(r["sales_order_line_id"]))
        return {**_line_json(r), "invoiced": journey._r(_invoiced(of_line.get(lid, [])), 3)}
    if line is not None:
        lid = int(_num(line["sales_order_line_id"]))
        ordered, invoiced = _num(line.get("quantity")), _invoiced(of_line.get(lid, []))
        kpis = [_kpi("Sales order", f"SO {int(_num(line['so_number']))} (FY {_fy(line.get('order_date'))}), line {lid}",
                     "real"),
                _kpi("Ordered", f"{_qty(ordered)} units on {_iso(line.get('order_date'))}", "real"),
                _kpi("Promised delivery", _iso(line.get("promised_date")) or "-", "real")]
        status = line.get("status")
        st = ("done", "Closed") if status == "Closed" else ("not_applicable", "Canceled") if status == "Canceled" else \
            ("in_progress", f"Open: {_qty(invoiced)} of {_qty(ordered)} units invoiced")
        visual = _bar("Units invoiced (real)", ("Invoiced", min(invoiced, ordered), "good"),
                      ("Not invoiced yet", max(ordered - invoiced, 0), "muted"))
        invs = [{"invoice_number": i["invoice_number"], "invoice_date": _iso(i.get("invoice_date")),
                 "document_type": i["document_type"], "qty": journey._r(_num(i["net_quantity"]), 3),
                 "value_inr": journey._r(_num(i.get("net_taxable_value")))} for i in of_line.get(lid, [])]
        facts = [_kpi("Customer", " ".join(x for x in (line.get("customer_code"), line.get("customer_name")) if x) or "-",
                      "real"),
                 _kpi("Order value (before GST)", _inr(_num(line.get("total_amount"))), "real")]
        return _stage("order", st[0], st[1], kpis, visual, detail=_detail(facts, [
            _list("Invoices and credit notes of this line", "real",
                  (("invoice_number", "Invoice"), ("invoice_date", "Date"), ("document_type", "Type"), ("qty", "Qty"),
                   ("value_inr", "Value INR")), invs)]))
    if not lines:
        return _unavailable("order", "No sales order line of this product in the real sales orders.")
    live = [r for r in lines if r.get("status") != "Canceled"]
    ordered = sum(_num(r.get("quantity")) for r in live)
    invoiced = sum(_invoiced(of_line.get(int(_num(r["sales_order_line_id"])), [])) for r in live)
    by = Counter(r.get("status") for r in lines)
    kpis = [_kpi("Sales order lines", f"{_count(len(lines))} lines, {_qty(ordered)} units", "real"),
            _kpi("Open / closed", f"{_count(by.get('Open', 0))} open, {_count(by.get('Closed', 0))} closed"
                 + (f", {_count(by['Canceled'])} canceled" if by.get("Canceled") else ""), "real"),
            _kpi("Invoiced", f"{_qty(invoiced)} of {_qty(ordered)} units", "real")]
    visual = _bar("Units invoiced (real)", ("Invoiced", min(invoiced, ordered), "good"),
                  ("Not invoiced yet", max(ordered - invoiced, 0), "muted"))
    status = ("in_progress", f"{_plural(by['Open'], 'order line')} open") if by.get("Open") else \
        ("done", "Every order line closed")
    facts = [_kpi("Order value (before GST)", _inr(sum(_num(r.get("total_amount")) for r in live)), "real"),
             _kpi("Customers", _count(len({r.get("customer_code") for r in lines})), "real")]
    return _stage("order", status[0], status[1], kpis, visual,
                  detail=_detail(facts, [_list("Newest sales order lines", "real", columns, [row(r) for r in lines])]))


def _procurement_stage(thread):
    s = thread["summary"]
    bom = thread.get("bom")
    if not thread["ready"] or not s:
        kpis = [_kpi("Raw materials in the BOM", f"{_plural(len(bom['raw_items']), 'item')}: "
                                                 + ", ".join(bom["raw_items"][:4]), "demo")] if bom and bom["raw_items"] else []
        return _unavailable("procurement", thread["missing"], kpis)
    kpis = [_kpi("Supplier lots", f"{_count(s['lots'])} lots from {_plural(s['suppliers'], 'supplier')}", "demo")]
    if s["supply_ready"]:
        kpis += [_kpi("Purchase orders", f"{_count(s['pos'])} orders, {_count(s['grns'])} goods receipts", "demo"),
                 _kpi("Incoming inspection", f"{_count(s['iqc_ok'])} of {_count(s['iqc'])} accepted", "demo")]
    visual = _bar("Incoming inspections", ("Accepted", s["iqc_ok"], "good"),
                  ("Not accepted", s["iqc"] - s["iqc_ok"], "warn")) if s["supply_ready"] else None
    status = ("in_progress", f"{_plural(s['osp_open'], 'outside-processing order')} still at the vendor") \
        if s["osp_open"] else ("done", f"{_plural(s['lots'], 'supplier lot')} received")
    st = thread["stages"]
    note = None if s["supply_ready"] else "The purchasing records are not generated yet."
    return _stage("procurement", status[0], status[1], kpis, visual, note=note,
                  detail=_detail(_journey_facts(st.get("sourcing"), 6),
                                 _journey_list(st.get("sourcing")) + _journey_list(st.get("raw_material"))))


def _planning_stage(sc, thread):
    s = thread["summary"]
    if not thread["ready"] or not s:
        return _unavailable("planning", thread["missing"])
    on_plan = s["judged"] - s["late"]
    whose = "Orders that built its pumps" if sc["line"] is not None else "Production orders"
    kpis = [_kpi(whose, f"{_count(s['orders'])} orders ({_count(s['finished_orders'])} finished-pump, "
                                      f"{_qty(s['planned_qty'])} pumps planned)", "demo"),
            _kpi("Finished by the planned date", f"{_count(on_plan)} of {_count(s['judged'])} orders", "demo")]
    if s["planned_hours"] is not None and s["actual_hours"] is not None:
        kpis.append(_kpi("Pump assembly time", f"{s['planned_hours']:.1f} h planned, {s['actual_hours']:.1f} h actual",
                         "demo"))
    visual = _bar("Orders finished against the plan", ("On plan", on_plan, "good"), ("Late", s["late"], "warn"))
    note = None
    if sc["line"] is not None and s["built_before_order"]:
        note = (f"{_plural(s['built_before_order'], 'pump order')} finished before this order was placed: those pumps "
                "were built for stock, not planned for this order. Dates are shown as recorded.")
    status = ("in_progress", f"{_plural(s['open_orders'], 'order')} not closed yet") if s["open_orders"] else \
        ("done", f"{_plural(s['orders'], 'order')} planned and closed")
    fa = thread["stages"].get("final_assembly")
    rows = []
    if fa and fa.get("records"):
        rows = _journey_list(fa)
    return _stage("planning", status[0], status[1], kpis, visual, note=note,
                  detail=_detail(_journey_facts(fa, 8), rows))


def _production_stage(sc, thread):
    s = thread["summary"]
    if not thread["ready"] or not s:
        return _unavailable("production", thread["missing"])
    first_pass = s["good"] - s["rework"]
    where = "in the orders that built its pumps" if sc["line"] is not None else "(all levels)"
    kpis = [_kpi("Good units", f"{_count(s['good'])} of {_count(s['started'])} started {where}", "demo"),
            _kpi("First-pass yield", f"{_pct(first_pass, s['started'], 2)} %" if s["started"] else "-", "demo"),
            _kpi("Scrap", f"{_pct(s['scrap'], s['started'], 2)} % ({_count(s['scrap'])} units)" if s["started"] else "-",
                 "demo")]
    visual = _bar("Units started", ("Right first time", first_pass, "good"), ("Reworked", s["rework"], "info"),
                  ("Scrapped", s["scrap"], "bad"))
    if s["open_ncs"]:
        status = ("attention", f"{_plural(s['open_ncs'], 'open non-conformance')}")
    elif s["open_orders"]:
        status = ("in_progress", f"{_plural(s['open_orders'], 'order')} in progress")
    else:
        status = ("done", f"{_count(s['released'])} of {_plural(s['serials'], 'pump')} released")
    st = thread["stages"]
    points = ((thread.get("charts") or {}).get("production") or {}).get("points") or []
    chart = {"title": "Good and scrapped units per month", "source": "demo", "unit": "units",
             "rows": [{"label": p["month"], "values": [{"label": "Good", "value": p.get("good"), "tone": "good"},
                                                       {"label": "Scrap", "value": p.get("scrap"), "tone": "bad"}]}
                      for p in points[-12:]]} if points else None
    return _stage("production", status[0], status[1], kpis, visual,
                  detail=_detail(_journey_facts(st.get("quality"), 6),
                                 _journey_list(st.get("quality")) + _journey_list(st.get("released")), chart))


def _shipments(sc, invoice_ids):
    alloc = _allocations(sc["product"]["product_code"])
    if not alloc["ready"]:
        return None
    rows = [a for a in alloc["rows"] if int(_num(a["invoice_line_id"])) in invoice_ids]
    ships = {}
    for a in rows:
        s = alloc["shipment"].get(a.get("shipment_no"))
        if s:
            ships[s["shipment_no"]] = s
    return {"allocs": rows, "ships": [ships[k] for k in sorted(ships)]}


def _conflict(s):
    """A shipment dated before its real invoice (not supported by the data)."""
    shipped, invoiced = _day(s.get("shipped_at")), _day(s.get("invoice_date"))
    return bool(shipped and invoiced and shipped < invoiced)


SHIP_COLUMNS = (("shipment_no", "Shipment"), ("invoice_number", "Invoice (real)"), ("invoice_date", "Invoiced (real)"),
                ("shipped_at", "Shipped"), ("status", "Status"), ("date_check", "Date check"))


def _ship_row(s):
    return {"shipment_no": s["shipment_no"], "invoice_number": s.get("invoice_number"),
            "invoice_date": _iso(s.get("invoice_date")), "shipped_at": _iso(s.get("shipped_at")),
            "status": s.get("status"),
            "date_check": "Shipped before the real invoice" if _conflict(s) else "After the real invoice"}


def _shipment_stage(sc, invoices, shipping):
    real = [i for i in invoices if i["document_type"] == "INVOICE"]
    numbers = sorted({i["invoice_number"] for i in real})
    real_kpi = _kpi("Invoiced", f"{_qty(sum(_num(i['net_quantity']) for i in real))} units on "
                                f"{_plural(len(numbers), 'invoice')}", "real") if real else None
    what = "order line" if sc["line"] is not None else "product"
    if not shipping or not shipping["ships"]:
        return _unavailable("shipment", NO_SHIPMENT.format(what=what), [real_kpi] if real_kpi else [])
    ships = shipping["ships"]
    bad = [s for s in ships if _conflict(s)]
    serial_units = sum(_num(a["qty"]) for a in shipping["allocs"] if a.get("serial_no"))
    stock_units = sum(_num(a["qty"]) for a in shipping["allocs"] if not a.get("serial_no"))
    if sc["line"] is not None and len(ships) == 1:
        s = ships[0]
        kpis = [_kpi("Invoice", f"{s.get('invoice_number')} on {_iso(s.get('invoice_date'))}", "real"),
                _kpi("Shipment", f"{s['shipment_no']} shipped {_iso(s.get('shipped_at'))}", "demo"),
                _kpi("Pumps", f"{_qty(serial_units)} with a serial, {_qty(stock_units)} from older stock", "demo")]
    else:
        kpis = [_kpi("Shipments", f"{_count(len(ships))} shipments, {_qty(serial_units + stock_units)} units", "demo")]
        if real_kpi:
            kpis.append(real_kpi)
        kpis.append(_kpi("Shipped on or after the real invoice", f"{_count(len(ships) - len(bad))} of {_count(len(ships))}",
                         "demo"))
    visual = _bar("Shipment date against the invoice date", ("After the invoice", len(ships) - len(bad), "good"),
                  ("Before the invoice", len(bad), "bad"))
    note = None
    if bad:
        status = ("attention", f"{_plural(len(bad), 'shipment')} dated before the real invoice")
        note = ("A shipment dated before its invoice is not supported by the invoice records: both dates are shown as "
                "recorded and those shipments are not counted as dispatched.")
    else:
        status = ("done", f"{_plural(len(ships), 'shipment')} dispatched after the real invoice")
    facts = [_kpi("Units with a serial", _qty(serial_units), "demo"),
             _kpi("Units from stock made before the production records (no serial)", _qty(stock_units), "demo")]
    return _stage("shipment", status[0], status[1], kpis, visual, note=note,
                  detail=_detail(facts, [_list("Shipments", "demo", SHIP_COLUMNS, [_ship_row(s) for s in ships])]))


def _by_promised(lines, of_line):
    """(lines invoiced by the real promised date, lines judged) - first real invoice date <= promised date."""
    judged = ok = 0
    for r in lines:
        promised = _day(r.get("promised_date"))
        days = [_day(i.get("invoice_date")) for i in of_line.get(int(_num(r["sales_order_line_id"])), [])
                if i["document_type"] == "INVOICE" and _day(i.get("invoice_date"))]
        if promised and days:
            judged += 1
            ok += min(days) <= promised
    return ok, judged


def _delivery_stage(sc, lines, of_line, shipping):
    scope_lines = [sc["line"]] if sc["line"] is not None else lines
    ok, judged = _by_promised(scope_lines, of_line)
    real_kpi = _kpi("Invoiced by the promised date", f"{_count(ok)} of {_plural(judged, 'line')}", "real") if judged else None
    what = "order line" if sc["line"] is not None else "product"
    if not shipping or not shipping["ships"]:
        return _unavailable("delivery", NO_SHIPMENT.format(what=what), [real_kpi] if real_kpi else [])
    ships = [s for s in shipping["ships"] if not _conflict(s)]
    delivered = [s for s in ships if s.get("status") == DELIVERED]
    transit = len(ships) - len(delivered)
    on_time = [s for s in delivered if s.get("on_time") == "Y"]
    late = len(delivered) - len(on_time)
    if sc["line"] is not None and len(shipping["ships"]) == 1 and ships:
        s = ships[0]
        line = sc["line"]
        kpis = [_kpi("Promised", _iso(line.get("promised_date")) or "-", "real"),
                _kpi("Delivered", _iso(s.get("delivered_at")) or "In transit", "demo"),
                _kpi("On time", "-" if s.get("on_time") not in ("Y", "N") else
                     "Yes" if s["on_time"] == "Y" else f"No, {_count(_num(s.get('days_late')))} days late", "demo")]
    else:
        kpis = [_kpi("Delivered", f"{_count(len(delivered))} of {_plural(len(ships), 'shipment')}", "demo"),
                _kpi("On time against the real promised date",
                     f"{_pct(len(on_time), len(delivered))} %" if delivered else "-", "demo")]
        if real_kpi:
            kpis.append(real_kpi)
    visual = _bar("Shipments (delivery against the promised date)", ("On time", len(on_time), "good"),
                  ("Late", late, "warn"), ("In transit", transit, "info"))
    if not ships:
        status = ("attention", "No shipment with a supported date")
    elif transit:
        status = ("in_progress", f"{_plural(transit, 'shipment')} in transit")
    else:
        status = ("done", f"{_plural(len(delivered), 'shipment')} delivered")
    rows = [{"shipment_no": s["shipment_no"], "promised_date": _iso(s.get("promised_date")),
             "delivered_at": _iso(s.get("delivered_at")), "on_time": {"Y": "Yes", "N": "No"}.get(s.get("on_time")),
             "days_late": s.get("days_late"), "status": s.get("status")} for s in ships]
    facts = [real_kpi] if real_kpi else []
    late_days = [_num(s.get("days_late")) for s in delivered if s.get("on_time") == "N"]
    if late_days:
        facts.append(_kpi("Average days late (late shipments)", f"{sum(late_days) / len(late_days):.1f}", "demo"))
    return _stage("delivery", status[0], status[1], kpis, visual, detail=_detail(facts, [_list(
        "Deliveries", "demo", (("shipment_no", "Shipment"), ("promised_date", "Promised (real)"),
                               ("delivered_at", "Delivered"), ("on_time", "On time"), ("days_late", "Days late"),
                               ("status", "Status")), rows)]))


# ---------- the raw material flow ----------

def _point(key, label, value, source):
    return {"key": key, "label": label, "value": str(value), "source": source}


def _step(key, text, points=(), detail=None, sources=None):
    points = list(points)
    found = sources or list(dict.fromkeys(p["source"] for p in points)) or ["unavailable"]
    return {"key": key, "title": dict(FLOW)[key], "text": text, "sources": found, "points": points,
            "detail": detail or _detail(), "analysis": None}


def _flow(thread):
    s, bom, st = thread["summary"], thread.get("bom"), thread["stages"]
    missing = thread["missing"]
    out = []
    raw_points = []
    if bom and bom["raw_items"]:
        raw_points.append(_point("bom_raw", "Raw materials in the BOM", ", ".join(bom["raw_items"][:6]), "demo"))
    if s:
        out.append(_step("raw_material", f"{_plural(s['raw_lots'], 'raw-material lot')} issued to production",
                         raw_points + [_point("raw_lots", "Raw lots used", _count(s["raw_lots"]), "demo")],
                         _detail(_journey_facts(st.get("raw_material"), 6), _journey_list(st.get("raw_material")))))
        out.append(_step("purchasing", f"{_plural(s['pos'], 'purchase order')}, {_plural(s['grns'], 'goods receipt')}, "
                                       f"{_plural(s['osp'], 'outside-processing order')}" if s["supply_ready"]
                         else "Purchasing records not generated yet",
                         [_point("iqc", "Incoming inspection", f"{_count(s['iqc_ok'])} of {_count(s['iqc'])} accepted",
                                 "demo")] if s["supply_ready"] else [],
                         _detail(_journey_facts(st.get("sourcing"), 6), _journey_list(st.get("sourcing")))))
    else:
        out.append(_step("raw_material", "Raw materials listed in the BOM; no lots issued" if raw_points
                         else "Data unavailable", raw_points, sources=None if raw_points else ["unavailable"]))
        out.append(_step("purchasing", f"Data unavailable: {missing}", sources=["unavailable"]))
    design = st.get("design_bom")
    if bom:
        points = [_point("design_bom", "Design BOM (EBOM)", f"revision {bom['ebom'] or '-'}", "demo"),
                  _point("manufacturing_bom", "Manufacturing BOM (MBOM)",
                         f"revision {bom['mbom'] or '-'}: {bom['lines']} lines, {bom['made']} made, {bom['bought']} bought",
                         "demo")]
        out.append(_step("bom", "The requirements per pump come from the approved manufacturing BOM", points,
                         _detail(_journey_facts(design, 10), _journey_list(design))))
    else:
        out.append(_step("bom", f"Data unavailable: {(design or {}).get('missing') or 'this product has no BOM.'}",
                         sources=["unavailable"]))
    if s:
        fpa = f"{_pct(s['passed'], s['measured'])} % first-pass acceptance" if s["measured"] else "No inspection results"
        out.append(_step("operations", f"{_plural(s['operations'], 'operation')} on "
                                       f"{_plural(s['work_centres'], 'work centre')}",
                         [_point("quality", "Quality", f"{fpa}, {_plural(s['ncs'], 'non-conformance')} "
                                                       f"({s['open_ncs']} open)", "demo"),
                          _point("scrap", "Scrap", f"{_count(s['scrap'])} of {_count(s['started'])} units "
                                                   f"({_pct(s['scrap'], s['started'])} %)" if s["started"] else "-",
                                 "demo")],
                         _detail(_journey_facts(st.get("quality"), 8), _journey_list(st.get("quality")))))
        trace = (f"{_count(s['traced'])} of {_plural(s['serials'], 'pump')} traced to their lots"
                 if s["traced"] is not None else "As-built records not generated yet")
        points = [_point("as_built", "As-built traceability", trace, "demo")]
        if s["reports_ok"] is not None:
            points.append(_point("test_reports", "Approved test reports", f"{_count(s['reports_ok'])} of "
                                                                          f"{_count(s['released'])} released pumps",
                                 "demo"))
        out.append(_step("finished_goods", f"{_count(s['released'])} of {_plural(s['serials'], 'pump')} released"
                         + (f", {s['held']} held, {s['scrapped']} scrapped" if s["held"] or s["scrapped"] else ""),
                         points, _detail(_journey_facts(st.get("released"), 6), _journey_list(st.get("released")))))
    else:
        out.append(_step("operations", f"Data unavailable: {missing}", sources=["unavailable"]))
        out.append(_step("finished_goods", f"Data unavailable: {missing}", sources=["unavailable"]))
    return out


# ---------- the views ----------

def empty():
    """The reply's own shape with nothing in it (errors)."""
    return {"ready": False, "error": None, "scope": None,
            "stages": [_unavailable(k, "Nothing to show.") for k in STAGE_KEYS],
            "flow": [_step(k, "Data unavailable", sources=["unavailable"]) for k in FLOW_KEYS],
            "orders": [], "gaps": [], "sources": dict(SOURCES)}


def _analysis_facts(code):
    """The product's quarterly stage numbers (stage_analysis.read) or None when they can't be read (the page is shown
    without its analysis then, never an error)."""
    try:
        return stage_analysis.read(code)
    except stage_analysis.Unavailable:
        return None
    except Exception:
        log.exception("Lifecycle: the stage analysis numbers of %s could not be read", code)
        return None


def _analyse(parts, facts):
    """Adds "analysis" (and the analysed KPI's trend / status) to the stages or flow steps that have data."""
    for part in parts:
        if not facts or part.get("status") == "unavailable" or part.get("sources") == ["unavailable"]:
            continue
        part["analysis"] = stage_analysis.for_key(part["key"], facts)
        label = ANALYSED.get(part["key"])
        extras = stage_analysis.kpi_extras(part["analysis"])
        for k in part.get("kpis") or []:
            if extras and k["label"] == label:
                k.update(extras)


def view(product="", line="", so="", fy=""):
    """The /api/lifecycle reply (see the module text)."""
    sc = _scope(product, line, so, fy)
    key = ("view", sc["product"]["product_code"],
           int(_num(sc["line"]["sales_order_line_id"])) if sc["line"] is not None else None,
           tuple(int(_num(r["sales_order_line_id"])) for r in sc["others"]))
    return _cached(key, lambda: _make(sc))


def _make(sc):
    p = sc["product"]
    code = p["product_code"]
    analysis = {}
    reader = threading.Thread(target=lambda: analysis.update(facts=_analysis_facts(code)), name="lifecycle-analysis",
                              daemon=True)
    reader.start()           # the quarterly numbers are read while the stages are built (1-2 s, in parallel)
    lines = _lines(p["product_id"])
    invoices = _invoices(p["product_id"])
    of_line = _link_invoices(lines, invoices)
    line = sc["line"]
    if line is not None:
        lid = int(_num(line["sales_order_line_id"]))
        scope_invoices = of_line.get(lid, [])
        invoice_ids = {int(_num(i["invoice_line_id"])) for i in scope_invoices}
        thread = _thread(code, invoice_ids, _day(line.get("order_date")))
        product_thread = _thread(code)
    else:
        scope_invoices = invoices
        invoice_ids = {int(_num(i["invoice_line_id"])) for i in invoices}
        thread = product_thread = _thread(code)
    coverage = "full" if product_thread["ready"] else "bom" if product_thread.get("bom") else "sales"
    rfqs, rfq_missing = _rfqs(code)
    shipping = _shipments(sc, invoice_ids) if invoice_ids else None
    stages = [_rfq_stage(sc, rfqs, rfq_missing), _costing_stage(sc, rfqs, thread), _order_stage(sc, lines, of_line),
              _procurement_stage(thread), _planning_stage(sc, thread), _production_stage(sc, thread),
              _shipment_stage(sc, scope_invoices, shipping), _delivery_stage(sc, lines, of_line, shipping)]
    title = f"{code} {p.get('description') or ''}".strip()
    if line is not None:
        title = (f"Sales order {int(_num(line['so_number']))} (FY {_fy(line.get('order_date'))}), line "
                 f"{int(_num(line['sales_order_line_id']))} - {title}")
    others = sc["others"] if line is not None else lines[:ORDER_CHOICES]
    gaps = [f"{s['title']}: {s['note']}" for s in stages if s["status"] == "unavailable" and s["note"]]
    gaps += [f"{s['title']}: {s['note']}" for s in stages if s["status"] != "unavailable" and s["note"]]
    if coverage != "full":
        gaps.insert(0, COVERAGE_TEXT[coverage])
    flow = _flow(thread)
    reader.join()
    _analyse(stages, analysis.get("facts"))
    _analyse(flow, analysis.get("facts"))
    return stage_analysis.clean({"ready": True, "error": None,
            "scope": {"kind": "order" if line is not None else "product", "product_code": code,
                      "product_description": p.get("description") or "", "category": p.get("category"),
                      "coverage": coverage, "coverage_text": COVERAGE_TEXT[coverage], "title": title,
                      "line": _line_json(line) if line is not None else None},
            "stages": stages, "flow": flow, "orders": [_line_json(r) for r in others],
            "gaps": list(dict.fromkeys(gaps)), "sources": dict(SOURCES)})


def _like(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(q=""):
    """The /api/lifecycle/search reply (see the module text)."""
    text = (q or "").strip()
    if not QUERY.fullmatch(text):
        raise BadRequest(BAD_QUERY)
    made = ({p["product_code"]: p.get("description") or "" for p in _call(production._products)}
            if not _call(production._missing) else {})
    reply = {"products": [], "orders": [], "example": dict(EXAMPLE), "error": None}
    if not text:
        reply["products"] = [{"code": c, "description": made[c], "coverage": "full"}
                             for c in sorted(made)[:SEARCH_LIMIT]]
        return stage_analysis.clean(reply)
    needle = text.upper()
    products = {r["product_code"]: r.get("description") or "" for r in _rows(SEARCH_PRODUCTS_SQL, (_like(text), _like(text)))}
    bom_codes = set()
    for b in _call(lambda: journey._bom_products(text)):
        bom_codes.add(b["product_code"])
        products.setdefault(b["product_code"], b.get("description") or "")
    ranked = sorted(products, key=lambda c: (c != needle, c not in made, c not in bom_codes, not c.startswith(needle), c))
    reply["products"] = [{"code": c, "description": products[c],
                          "coverage": "full" if c in made else "bom" if c in bom_codes else "sales"}
                         for c in ranked[:SEARCH_LIMIT]]
    if NUMBER.fullmatch(text):
        rows = _rows(SEARCH_LINES_SQL, (int(text), int(text)))
    elif ITEM_CODE.fullmatch(needle) and needle in products:
        rows = _rows(SEARCH_PRODUCT_LINES_SQL, (needle,))
    else:
        rows = []
    reply["orders"] = [{**_line_json(r), "progress": LINE_PROGRESS.get(r.get("status"), "canceled")} for r in rows]
    return stage_analysis.clean(reply)
