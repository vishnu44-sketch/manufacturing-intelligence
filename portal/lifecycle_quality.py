"""Quality at every stage of the Product Lifecycle page (22-Dec, owner's item 6): one quality popup per stage with
Power-BI-like KPI tiles and charts, drill DOWN stage -> defect code (reason / test / category / failure mode) ->
record (NC, incoming inspection, serial, ticket, claim) -> its order / serial / lot, UP the same way back, ACROSS to
another stage's quality and THROUGH to the Knowledge graph trace of the record (/graph?trace=kind:id - nc, lot,
serial, supplier, work_centre, plan, ticket, claim).

Where the quality records are (every read a fixed, parameterised GROUP BY or a short LIMIT list through
lifecycle_v2_sql.rows; the big sim_inspection_results table only through its (order_no, attempt, result) index):
    procurement  incoming inspections (sim_incoming_inspections + sim_goods_receipts; supplier = the receipt's vendor)
    production   in-process inspection results (first-pass acceptance, attempt 1) and nonconformances
                 (sim_nonconformances: defect code, disposition, work centre via sim_operation_logs order + operation)
    shipment     the final checks of every finished unit before it ships (sim_serials: final inspection, run test,
                 insulation, leak test, release status) and its measured values (sim_inspection_results by serial)
    support      product-fault service tickets (sim_service_tickets)
    warranty     warranty claims (sim_warranty_claims: failure mode, suspected item and lot, decision)
Stages without inspection records show the RELATED data that exists (owner feedback 22-Dec: never an empty card when
data exists), with a note on what is missing: rfq - RFQ lines lost on specification (sim_rfqs); costing - the cost of
poor quality (scrap material, rejected receipts, accepted claims); order - real credit notes traced to serials
(sim_returns_warranty); planning - the inspection plans (characteristics, sampling, limit approval); delivery -
product-fault tickets soon after delivery (early-life failures, sim_service_tickets + sim_shipments); invoice - real
credit notes per month (fact_invoice_lines). "Data unavailable - <reason>" only when nothing exists for the scope.

GET /api/lifecycle/v2/quality?stage=<key>&{lifecycle scope}[&code=<defect code ...>][&record=<record id>]
{"ready", "error", "stage", "title", "level": "stage"|"code"|"record", "code", "record", "available", "related",
 "scope": SCOPE (lifecycle_v2), "basis_labels", "kpis": [KPI] (<= 5), "charts": [CHART] (lifecycle_machines shapes +
 "pareto": {"type", "key", "title", "unit", "basis", "categories", "values", "cumulative", "keys", "drill"}),
 "items_title", "items": [{"key", "label", "sub", "value", "unit", "text", "basis", "level"}] (the next level down),
 "items_note", "detail": [{"label", "value"}] (record level), "up": {"label", "code", "record"}|null,
 "across": [{"stage", "title", "text", "available", "related"}], "through": [LINK], "lifecycle": [{"label",
 "params"}] (the record's stage on this page), "notes", "missing": MISSING|null, "source": {"tables", "as_of"}}
Read-only, no AI call. Errors as lifecycle_v2 (400 / 404 / 503); the view is lifecycle_api.v2_quality.
"""
import datetime
import logging
import re
import threading
import time

from . import lifecycle_v2 as v2
from . import lifecycle_v2_sql as q
from . import production
from .lifecycle import BadRequest, NotFound
from .stage_analysis import plain

log = logging.getLogger(__name__)

CACHE_SECONDS = 300
LIST_LIMIT = 25
PARETO_ITEMS = 12
CODE_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,:;()/&+'_-]{0,79}")
PRODUCT_FAULTS = v2.PRODUCT_FAULTS
QUALITY_STAGES = ("procurement", "production", "shipment", "support", "warranty")
RELATED_STAGES = ("rfq", "costing", "order", "planning", "delivery", "invoice")
STAGE_TEXT = {
    "rfq": "RFQ lines lost on specification", "costing": "Cost of poor quality",
    "order": "Real credit notes traced to serials", "procurement": "Incoming inspection of supplier lots",
    "planning": "Inspection plans (what is checked)", "production": "In-process inspection and nonconformances",
    "shipment": "Final checks before shipment", "delivery": "Early-life faults after delivery",
    "invoice": "Real credit notes per month", "support": "Product-fault service tickets",
    "warranty": "Warranty claims by failure mode"}
BAD_CODE = "code is up to 80 letters, digits, spaces or . , : ; ( ) / & + ' _ -."
NO_RECORD = "There is no {what} {value}."
SERIAL_CODES = {   # shipment: the code -> its fixed condition on sim_serials (no user text in SQL)
    "final_fail": ("Final inspection failed", "sr.final_inspection_result = 'Fail'"),
    "run_fail": ("Run test failed", "sr.run_test_result = 'Fail'"),
    "insulation_fail": ("Insulation check failed", "sr.insulation_result = 'Fail'"),
    "leak_fail": ("Subassembly leak test failed", "sr.leak_test_result = 'Fail'"),
    "concession": ("Passed by concession", "sr.final_inspection_result = 'Pass by concession'"),
    "held": ("Held, not released", "sr.status = 'Held'"),
}
DAY_BUCKETS = (("0-30 days", 0, 30), ("31-90 days", 31, 90), ("91-180 days", 91, 180), ("181-365 days", 181, 365),
               ("Over 1 year", 366, 100000))

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def _cached(key, make):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value)
    return value


# ---------------------------------------------------------------------------------------------- small helpers

def _n(value):
    return v2._n(value)


def _num(value):
    return v2._num(value)


def _pct(part, whole, places=1):
    return round(part / whole * 100, places) if whole else None


def _ppm(part, whole):
    return round(part / whole * 1e6) if whole else None


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _json(row):
    return {k: _iso(v) for k, v in row.items()}


def _link(label, page, record_id=None, **params):
    return {"label": label, "href": v2.href(page, **params), "page": page, "record_id": record_id}


def _trace(kind, key, label=None):
    return _link(label or f"Trace {kind.replace('_', ' ')} {key} in the Knowledge graph", "graph", f"{kind}:{key}",
                 trace=f"{kind}:{key}")


def _item(key, label, sub, value, unit, basis, level, text=None):
    return {"key": str(key), "label": label, "sub": sub, "value": value, "unit": unit,
            "text": text or v2.fmt(value, unit), "basis": basis, "level": level}


def _pareto(key, title, rows, label, value, basis, unit="count", drill="code", code=None):
    rows = sorted((r for r in rows if _n(r.get(value)) > 0), key=lambda r: -_n(r.get(value)))[:PARETO_ITEMS]
    total = sum(_n(r.get(value)) for r in rows)
    running, cumulative = 0.0, []
    for r in rows:
        running += _n(r.get(value))
        cumulative.append(_pct(running, total))
    return {"type": "pareto", "key": key, "title": title, "unit": unit, "basis": basis,
            "categories": [str(label(r))[:40] for r in rows], "values": [round(_n(r.get(value)), 2) for r in rows],
            "cumulative": cumulative, "keys": [str((code or label)(r)) for r in rows], "drill": drill}


def _bars(key, title, unit, basis, categories, series, horizontal=False, stacked=False, drill=None, keys=None):
    return {"type": "bars", "key": key, "title": title, "unit": unit, "basis": basis, "categories": list(categories),
            "keys": list(keys if keys is not None else categories), "series": series, "horizontal": horizontal,
            "stacked": stacked, "drill": drill}


def _trend(key, title, unit, basis, months, series):
    return {"type": "trend", "key": key, "title": title, "unit": unit, "basis": basis, "categories": months,
            "series": [{"dashed": False, **s} for s in series]}


def _months(rows, field="month"):
    return sorted({str(r[field])[:7] for r in rows if r.get(field)})[-v2.TREND_MONTHS:]


def _sum(rows, field, keep=None):
    return v2._sum(rows, field, keep)


# ---------------------------------------------------------------------------------------------- scope + SQL

def _where(name, sc):
    """(sql, parameter keys) of a quality read's scope filter (all products = 1 = 1)."""
    level = sc["level"]
    if level == "all":
        return "1 = 1", ()
    if name in ("iqc", "gr"):
        sql, keys = q._filter("issues", level)
        alias = "ii" if name == "iqc" else "g"
        return f"{alias}.lot_no IN (SELECT i.lot_no FROM sim_material_issues i WHERE {sql})", keys
    if name in ("orders", "nc"):
        return q._filter("orders", level)
    if name == "plans":
        sql, keys = q._filter("orders", level)
        return f"p.item_code IN (SELECT o.item_code FROM sim_production_orders o WHERE {sql})", keys
    return q._filter(name, level)      # serials, tickets, claims, returns, rfq, inv, ships


def _sql(sql, name, sc, date_col, head=(), tail=()):
    where, keys = _where(name, sc)
    dates, dparams = q.date_sql(date_col, sc)
    return sql.format(scope=where, dates=dates), list(head) + [sc["keys"][k] for k in keys] + dparams + list(tail)


HEAVY = ("insp", "wc", "m_serials")     # the big all-products scans: through production.heavy (2 at once)


def _read_all(sc, reads):
    """{name: rows} of several (sql, params) reads, side by side; the big all-products ones through the heavy slot."""
    names = list(reads)

    def one(name):
        sql, params = reads[name]
        if sc["level"] == "all" and name in HEAVY:
            return production.heavy(lambda: q.rows(sql, params))
        return q.rows(sql, params)
    try:
        got = production.together(*[lambda n=n: one(n) for n in names])
    except production.Unavailable as exc:
        raise v2.Unavailable(q.MYSQL_DOWN) from exc
    return dict(zip(names, got))


def _month(col):
    return q._month(col)


# ---------------------------------------------------------------------------------------------- the SQL

IQC_FROM = ("FROM sim_incoming_inspections ii LEFT JOIN sim_goods_receipts g ON g.grn_no = ii.grn_no "
            "WHERE {scope}{dates}")
IQC_M = ("SELECT " + _month("ii.inspected_at") + " AS month, COUNT(*) AS n, SUM(CASE WHEN ii.rejected_qty > 0 THEN 1 "
         "ELSE 0 END) AS rejected_n, SUM(ii.rejected_qty) AS rejected, SUM(g.delivered_qty) AS delivered "
         + IQC_FROM + " GROUP BY " + _month("ii.inspected_at"))
IQC_REASONS = ("SELECT ii.reason AS code, COUNT(*) AS n, SUM(ii.rejected_qty) AS rejected " + IQC_FROM
               + " AND ii.rejected_qty > 0 GROUP BY ii.reason")
IQC_SUPPLIERS = ("SELECT g.vendor_id AS code, MAX(COALESCE(s.supplier_name, v.vendor_name)) AS name, COUNT(*) AS n, "
                 "SUM(CASE WHEN ii.rejected_qty > 0 THEN 1 ELSE 0 END) AS rejected_n, SUM(ii.rejected_qty) AS rejected, "
                 "SUM(g.delivered_qty) AS delivered FROM sim_incoming_inspections ii LEFT JOIN sim_goods_receipts g "
                 "ON g.grn_no = ii.grn_no LEFT JOIN sim_suppliers s ON s.supplier_id = g.vendor_id "
                 "LEFT JOIN sim_subcontractors v ON v.vendor_id = g.vendor_id WHERE {scope}{dates}{extra} "
                 "GROUP BY g.vendor_id ORDER BY rejected DESC, n DESC LIMIT 10")
IQC_LIST = ("SELECT ii.inspection_no, ii.item_code, ii.lot_no, g.vendor_id, ii.inspected_at, ii.rejected_qty, "
            "g.delivered_qty, ii.disposition FROM sim_incoming_inspections ii LEFT JOIN sim_goods_receipts g "
            "ON g.grn_no = ii.grn_no WHERE ii.reason = %s AND {scope}{dates} "
            "ORDER BY ii.rejected_qty DESC, ii.inspected_at DESC LIMIT %s")
IQC_ONE = ("SELECT ii.inspection_no, ii.grn_no, ii.item_code, it.description AS item_name, ii.lot_no, "
           "ii.inspected_at, ii.inspection_location, ii.sample_size, ii.checks, ii.result, ii.rejected_qty, ii.reason, "
           "ii.disposition, ii.return_doc, g.vendor_id, g.delivered_qty, g.accepted_qty, g.po_no, g.supplier_batch "
           "FROM sim_incoming_inspections ii LEFT JOIN sim_goods_receipts g ON g.grn_no = ii.grn_no "
           "LEFT JOIN sim_items it ON it.item_code = ii.item_code WHERE ii.inspection_no = %s")

NO_JOIN = "JOIN sim_production_orders o ON o.order_no = n.order_no "
NC_FROM = "FROM sim_nonconformances n " + NO_JOIN + "WHERE {scope}{dates}"
NC_M = ("SELECT " + _month("n.detected_at") + " AS month, n.disposition AS disposition, COUNT(*) AS n, "
        "SUM(n.qty_affected) AS qty, SUM(CASE WHEN n.status = 'Open' THEN 1 ELSE 0 END) AS open_n " + NC_FROM
        + "{extra} GROUP BY " + _month("n.detected_at") + ", n.disposition")
NC_CODES = ("SELECT n.defect_code AS code, MAX(n.defect_description) AS name, COUNT(*) AS n, SUM(n.qty_affected) AS qty, "
            "SUM(CASE WHEN n.disposition = 'Scrap' THEN 1 ELSE 0 END) AS scrap_n, "
            "SUM(CASE WHEN n.status = 'Open' THEN 1 ELSE 0 END) AS open_n " + NC_FROM + " GROUP BY n.defect_code")
NC_WC = ("SELECT CONCAT(g.work_centre_code, '') AS code, COUNT(*) AS n, SUM(n.qty_affected) AS qty "
         "FROM sim_nonconformances n " + NO_JOIN + "JOIN sim_operation_logs g ON g.order_no = n.order_no "
         "AND g.op_no = n.op_no WHERE {scope}{dates}{extra} "
         "GROUP BY CONCAT(g.work_centre_code, '') ORDER BY n DESC LIMIT 10")
STARTED = ("SELECT COUNT(*) AS orders, SUM(o.started_qty) AS started, SUM(o.scrap_qty) AS scrap, "
           "SUM(o.rework_qty) AS rework FROM sim_production_orders o WHERE {scope}{dates}")
INSP_ALL = ("SELECT COUNT(*) AS n, SUM(CASE WHEN r.result = 'Pass' THEN 1 ELSE 0 END) AS passed "
            "FROM sim_inspection_results r WHERE r.attempt = 1")
INSP_SCOPED = ("SELECT COUNT(*) AS n, SUM(CASE WHEN r.result = 'Pass' THEN 1 ELSE 0 END) AS passed "
               "FROM sim_inspection_results r WHERE r.attempt = 1 AND r.order_no IN (SELECT o.order_no "
               "FROM sim_production_orders o WHERE {scope}{dates})")
NC_LIST = ("SELECT n.nc_no, n.order_no, n.item_code, n.lot_no, n.op_no, n.qty_affected, n.disposition, n.status, "
           "n.detected_at, o.top_order_no " + NC_FROM + " AND n.defect_code = %s "
           "ORDER BY n.detected_at DESC, n.nc_no DESC LIMIT %s")
NC_ONE = ("SELECT n.nc_no, n.order_no, n.op_no, n.item_code, it.description AS item_name, n.lot_no, n.defect_code, "
          "n.defect_description, n.qty_affected, n.disposition, n.detected_at, n.closed_at, n.status, o.top_order_no, "
          "o.order_level, (SELECT g.work_centre_code FROM sim_operation_logs g WHERE g.order_no = n.order_no "
          "AND g.op_no = n.op_no LIMIT 1) AS work_centre FROM sim_nonconformances n "
          "JOIN sim_production_orders o ON o.order_no = n.order_no LEFT JOIN sim_items it ON it.item_code = n.item_code "
          "WHERE n.nc_no = %s")

SER_M = ("SELECT " + _month("sr.assembled_at") + " AS month, sr.status AS status, sr.final_inspection_result AS fin, "
         "sr.run_test_result AS run, sr.insulation_result AS ins, sr.leak_test_result AS leak, COUNT(*) AS n "
         "FROM sim_serials sr WHERE {scope}{dates} GROUP BY " + _month("sr.assembled_at")
         + ", sr.status, sr.final_inspection_result, sr.run_test_result, sr.insulation_result, sr.leak_test_result")
SER_LIST = ("SELECT sr.serial_no, sr.order_no, sr.item_code, sr.status, sr.final_inspection_result, sr.run_test_result, "
            "sr.insulation_result, sr.leak_test_result, sr.nc_no, sr.assembled_at FROM sim_serials sr "
            "WHERE {cond} AND {scope}{dates} ORDER BY sr.assembled_at DESC, sr.serial_no LIMIT %s")
SER_ONE = ("SELECT sr.serial_no, sr.order_no, sr.item_code, sr.status, sr.assembled_at, sr.released_at, sr.nc_no, "
           "sr.run_test_result, sr.insulation_result, sr.final_inspection_result, sr.leak_test_result, sr.release_note, "
           "sr.location_code FROM sim_serials sr WHERE sr.serial_no = %s")
SER_MEASURES = ("SELECT r.result_id, r.plan_id, p.characteristic, p.unit, r.measured_value, p.nominal, p.lower_limit, "
                "p.upper_limit, r.result, r.attempt, r.measured_at, r.nc_no FROM sim_inspection_results r "
                "LEFT JOIN sim_inspection_plans p ON p.plan_id = r.plan_id WHERE r.serial_no = %s "
                "ORDER BY r.measured_at, r.result_id LIMIT 30")

TK_M = ("SELECT " + _month("t.opened_at") + " AS month, t.category AS code, t.severity AS severity, "
        "t.in_warranty AS in_warranty, COUNT(*) AS n, SUM(CASE WHEN t.closed_at IS NULL THEN 1 ELSE 0 END) AS open_n "
        "FROM sim_service_tickets t WHERE {scope}{dates} GROUP BY " + _month("t.opened_at")
        + ", t.category, t.severity, t.in_warranty")
TK_LIST = ("SELECT t.ticket_no, t.serial_no, t.product_code, t.severity, t.opened_at, t.closed_at, t.in_warranty, "
           "t.claim_no FROM sim_service_tickets t WHERE t.category = %s AND {scope}{dates} "
           "ORDER BY t.closed_at IS NULL DESC, t.opened_at DESC LIMIT %s")
TK_ONE = ("SELECT t.ticket_no, t.serial_no, t.product_code, t.category, t.severity, t.channel, t.opened_at, "
          "t.first_response_hours, t.visit_required, t.closed_at, t.resolution, t.in_warranty, t.claim_no, "
          "t.shipment_no FROM sim_service_tickets t WHERE t.ticket_no = %s")

CL_M = ("SELECT " + _month("c.claim_date") + " AS month, c.failure_mode AS code, c.decision AS decision, COUNT(*) AS n, "
        "SUM(CASE WHEN c.suspected_lot_no IS NOT NULL THEN 1 ELSE 0 END) AS traced, SUM(c.claim_cost_inr) AS cost "
        "FROM sim_warranty_claims c WHERE {scope}{dates} GROUP BY " + _month("c.claim_date")
        + ", c.failure_mode, c.decision")
CL_ITEMS = ("SELECT c.suspected_item_code AS code, MAX(it.description) AS name, COUNT(*) AS n FROM sim_warranty_claims c "
            "LEFT JOIN sim_items it ON it.item_code = c.suspected_item_code WHERE c.suspected_item_code IS NOT NULL "
            "AND {scope}{dates}{extra} GROUP BY c.suspected_item_code ORDER BY n DESC LIMIT 8")
CL_LIST = ("SELECT c.claim_no, c.serial_no, c.product_code, c.suspected_item_code, c.suspected_lot_no, c.decision, "
           "c.claim_date, c.claim_cost_inr FROM sim_warranty_claims c WHERE c.failure_mode = %s AND {scope}{dates} "
           "ORDER BY c.claim_date DESC, c.claim_no DESC LIMIT %s")
CL_ONE = ("SELECT c.claim_no, c.ticket_no, c.serial_no, c.product_code, c.claim_date, c.failure_mode, "
          "c.suspected_item_code, it.description AS item_name, c.suspected_lot_no, c.decision, c.reject_reason, "
          "c.repair_action, c.claim_cost_inr FROM sim_warranty_claims c LEFT JOIN sim_items it "
          "ON it.item_code = c.suspected_item_code WHERE c.claim_no = %s")

# the related data of the stages without inspection records
RFQ_M = ("SELECT " + _month("r.enquiry_date") + " AS month, r.status AS status, r.lost_reason AS code, COUNT(*) AS n, "
         "SUM(r.qty * r.quoted_unit_price_inr) AS value FROM sim_rfqs r WHERE {scope}{dates} GROUP BY "
         + _month("r.enquiry_date") + ", r.status, r.lost_reason")
COPQ_SCRAP = ("SELECT " + _month("o.order_date") + " AS month, SUM(o.scrap_material_cost_inr) AS scrap_cost, "
              "SUM(o.scrap_qty) AS scrap FROM sim_production_orders o WHERE {scope}{dates} GROUP BY "
              + _month("o.order_date"))
COPQ_REJECTED = ("SELECT " + _month("g.received_at") + " AS month, SUM(g.rejected_qty * p.unit_price_inr) AS value "
                 "FROM sim_goods_receipts g JOIN sim_purchase_order_lines p ON p.po_no = g.po_no "
                 "AND p.line_no = g.po_line_no WHERE g.rejected_qty > 0 AND {scope}{dates} GROUP BY "
                 + _month("g.received_at"))
COPQ_CLAIMS = ("SELECT " + _month("c.claim_date") + " AS month, SUM(c.claim_cost_inr) AS value FROM sim_warranty_claims c "
               "WHERE c.decision = 'Accepted' AND {scope}{dates} GROUP BY " + _month("c.claim_date"))
RET_M = ("SELECT " + _month("w.note_date") + " AS month, w.kind AS code, COUNT(*) AS n, SUM(w.qty) AS qty "
         "FROM sim_returns_warranty w WHERE {scope}{dates} GROUP BY " + _month("w.note_date") + ", w.kind")
PLANS = ("SELECT p.sampling AS sampling, p.unit AS unit, p.approval_status AS approval, COUNT(*) AS n, "
         "COUNT(DISTINCT p.item_code) AS items FROM sim_inspection_plans p WHERE {scope} "
         "GROUP BY p.sampling, p.unit, p.approval_status")
EARLY = ("SELECT DATEDIFF(t.opened_at, sh.delivered_at) AS days, t.category AS code, COUNT(*) AS n "
         "FROM sim_service_tickets t JOIN sim_shipments sh ON sh.shipment_no = t.shipment_no "
         "WHERE sh.delivered_at IS NOT NULL AND {scope}{dates} GROUP BY DATEDIFF(t.opened_at, sh.delivered_at), t.category")
DELIVERED = ("SELECT COUNT(*) AS shipments, SUM(sh.total_units) AS units FROM sim_shipments sh "
             "WHERE sh.status = 'Delivered' AND {scope}{dates}")
CN_M = ("SELECT " + _month("f.invoice_date") + " AS month, COUNT(*) AS n, SUM(f.net_taxable_value) AS value, "
        "SUM(f.net_quantity) AS qty FROM fact_invoice_lines f WHERE f.document_type = 'CREDIT_NOTE' "
        "AND f.invoice_date <= %s AND {scope}{dates} GROUP BY " + _month("f.invoice_date"))
INV_M = ("SELECT COUNT(*) AS n, SUM(f.net_taxable_value) AS value FROM fact_invoice_lines f "
         "WHERE f.document_type = 'INVOICE' AND f.invoice_date <= %s AND {scope}{dates}")

NEEDS = {"procurement": ("sim_incoming_inspections", "sim_goods_receipts"),
         "production": ("sim_nonconformances", "sim_production_orders"), "shipment": ("sim_serials",),
         "support": ("sim_service_tickets",), "warranty": ("sim_warranty_claims",), "rfq": ("sim_rfqs",),
         "costing": ("sim_production_orders",), "order": ("sim_returns_warranty",),
         "planning": ("sim_inspection_plans",), "delivery": ("sim_service_tickets", "sim_shipments"),
         "invoice": ("fact_invoice_lines",)}
SOURCES = {"procurement": ["sim_incoming_inspections", "sim_goods_receipts", "sim_suppliers", "sim_material_issues"],
           "production": ["sim_nonconformances", "sim_inspection_results", "sim_operation_logs",
                          "sim_production_orders"],
           "shipment": ["sim_serials", "sim_inspection_results", "sim_inspection_plans"],
           "support": ["sim_service_tickets"], "warranty": ["sim_warranty_claims", "sim_items"],
           "rfq": ["sim_rfqs"], "costing": ["sim_production_orders", "sim_goods_receipts", "sim_purchase_order_lines",
                                            "sim_warranty_claims"],
           "order": ["sim_returns_warranty", "fact_invoice_lines"], "planning": ["sim_inspection_plans"],
           "delivery": ["sim_service_tickets", "sim_shipments"], "invoice": ["fact_invoice_lines"]}
RELATED_NOTES = {
    "rfq": "No inspection exists before an order: 'Specification' is the only quality-related reason the RFQs record.",
    "costing": "The cost of poor quality uses assumed prices - an estimate, not a booked cost.",
    "order": "Real credit notes have generic reasons (rate difference / return): they are not counted as defects.",
    "planning": "Plans list what is checked; their limits are project assumptions, not approved specifications.",
    "delivery": "No delivery-condition record (damage in transit, receiving inspection) is connected; early-life "
                "faults are the closest measure.",
    "invoice": "Credit notes are real; their reasons are generic, so they are a returns measure, not a defect count.",
}
MISSING_FIELDS = {"rfq": ["quality requirement per enquiry"], "costing": ["booked cost of quality"],
                  "order": ["customer complaint on the order line", "return reason code"],
                  "planning": ["approved specification limits"],
                  "delivery": ["damage in transit", "customer receiving inspection"],
                  "invoice": ["return reason code"]}


# ---------------------------------------------------------------------------------------------- stage builders

def _procurement(sc, code, record, out):
    if record:
        rows = q.rows(IQC_ONE, [record])
        if not rows:
            raise NotFound(NO_RECORD.format(what="incoming inspection", value=record))
        r = rows[0]
        orders = q.rows(q.LOT_ORDERS_SQL, [r["lot_no"], 8]) if r.get("lot_no") else []
        out["kpis"] = [
            v2.kpi("delivered", "Delivered", _num(r.get("delivered_qty")), "qty", "simulated", f"GRN {r.get('grn_no')}"),
            v2.kpi("rejected", "Rejected", _num(r.get("rejected_qty")), "qty", "simulated", r.get("reason")),
            v2.kpi("sample", "Sample checked", _num(r.get("sample_size")), "count", "simulated", r.get("checks")),
            v2.kpi("orders", "Production orders that used the lot", len(orders) or None, "count", "simulated",
                   r.get("lot_no"), miss=v2.missing("The lot is not issued to a production order yet.",
                                                    ["material issues"]))]
        out["detail"] = _detail(r, [("Item", f"{r['item_code']} {plain(r.get('item_name') or '')}".strip()),
                                    ("Lot", r.get("lot_no")), ("Supplier", r.get("vendor_id")),
                                    ("Inspected", r.get("inspected_at")), ("Result", r.get("result")),
                                    ("Reason", r.get("reason")), ("Disposition", r.get("disposition")),
                                    ("Return document", r.get("return_doc")), ("PO", r.get("po_no")),
                                    ("Supplier batch", r.get("supplier_batch"))])
        out["items_title"] = "Production orders that used this lot"
        out["items"] = [_item(o["order_no"], o["order_no"], f"{o['item_code']} (tree {o['top_order_no']})",
                              _num(o.get("qty")), "qty", "simulated", "lifecycle") for o in orders]
        if r.get("lot_no"):
            out["through"].append(_trace("lot", r["lot_no"]))
            out["lifecycle"].append({"label": f"Lot {r['lot_no']} in Procurement",
                                     "params": {"lot": r["lot_no"], "stage": "procurement"}})
        if r.get("vendor_id"):
            out["through"].append(_trace("supplier", r["vendor_id"]))
        out["up"] = {"label": r.get("reason") or "Rejection reason", "code": r.get("reason"), "record": None}
        return
    reads = {"m": _sql(IQC_M, "iqc", sc, "ii.inspected_at"),
             "suppliers": _sql(IQC_SUPPLIERS.replace("{extra}", " AND ii.reason = %s" if code else ""), "iqc", sc,
                               "ii.inspected_at", tail=[code] if code else [])}
    if code:
        reads["list"] = _sql(IQC_LIST, "iqc", sc, "ii.inspected_at", head=[code], tail=[LIST_LIMIT])
    else:
        reads["reasons"] = _sql(IQC_REASONS, "iqc", sc, "ii.inspected_at")
    f = _read_all(sc, reads)
    m = f["m"]
    if not m:
        return _unavailable(out, "No incoming inspection of the lots in this scope.")
    n, rej_n = _sum(m, "n"), _sum(m, "rejected_n")
    delivered, rejected = _sum(m, "delivered"), _sum(m, "rejected")
    sup = f["suppliers"]
    months = _months(m)
    by_month = {str(r["month"]): r for r in m}
    if code:
        rows = f["list"]
        if not rows:
            raise NotFound(NO_RECORD.format(what="rejection reason", value=code))
        rq = _sum(rows, "rejected_qty")
        out["kpis"] = [v2.kpi("inspections", "Receipts rejected for this reason", len(rows), "count", "simulated",
                              f"of {v2._count(rej_n)} receipts with a rejection"),
                       v2.kpi("rejected", "Pieces rejected", rq, "qty", "simulated", code),
                       v2.kpi("ppm", "Rejected PPM (of all delivered)", _ppm(rq, delivered), "count", "simulated",
                              "parts per million delivered"),
                       v2.kpi("suppliers", "Suppliers involved", len({r.get("vendor_id") for r in rows}), "count",
                              "simulated")]
        out["items_title"] = f"Receipts rejected for '{code}'"
        out["items"] = [_item(r["inspection_no"], f"{r['inspection_no']} {r['item_code']}",
                              f"lot {r.get('lot_no') or '-'}, supplier {r.get('vendor_id') or '-'}, "
                              f"{str(_iso(r.get('inspected_at')))[:10]}", _num(r.get("rejected_qty")), "qty",
                              "simulated", "record") for r in rows]
        out["up"] = {"label": "Procurement quality", "code": None, "record": None}
        out["charts"] = [_bars("suppliers", f"Rejected pieces by supplier: {code}", "qty", "simulated",
                               [s["code"] for s in sup], [{"name": "Rejected pieces", "basis": "simulated",
                                                            "values": [_n(s.get("rejected")) for s in sup]}],
                               horizontal=True)]
        return
    reasons = f["reasons"]
    top = max(reasons, key=lambda r: _n(r.get("n")), default=None)
    out["kpis"] = [
        v2.kpi("acceptance", "Incoming acceptance", _pct(n - rej_n, n), "pct", "simulated",
               f"{v2._count(n - rej_n)} of {v2._count(n)} receipts accepted in full"),
        v2.kpi("ppm", "Rejected PPM", _ppm(rejected, delivered), "count", "simulated",
               f"{v2.fmt(rejected, 'qty')} of {v2.fmt(delivered, 'qty')} pieces delivered"),
        v2.kpi("rejected_receipts", "Receipts with a rejection", rej_n, "count", "simulated", "returned to supplier"),
        v2.kpi("top_reason", f"Top reason: {top['code']}" if top else "Top reason", _n(top.get("n")) if top else None,
               "count", "simulated", "receipts" if top else None, miss=v2.missing("No rejection in this scope.",
                                                                                  ["rejected receipts"])),
        v2.kpi("suppliers", "Suppliers with a rejection", sum(1 for s in sup if _n(s.get("rejected_n"))), "count",
               "simulated", f"of {len(sup)} suppliers delivering")]
    out["charts"] = [
        _pareto("reasons", "Pareto of rejection reasons (receipts)", reasons, lambda r: r["code"], "n", "simulated"),
        _bars("suppliers", "Rejected PPM by supplier", "count", "simulated",
              [f"{s['code']} {plain(s.get('name') or '')}".strip()[:30] for s in sup],
              [{"name": "Rejected PPM", "basis": "simulated",
                "values": [_ppm(_n(s.get("rejected")), _n(s.get("delivered"))) for s in sup]}], horizontal=True,
              drill="through_supplier", keys=[s["code"] for s in sup]),
        _trend("trend", "Incoming acceptance per month (%)", "pct", "simulated", months,
               [{"name": "Accepted in full", "basis": "simulated",
                 "values": [_pct(_n(by_month[mo]["n"]) - _n(by_month[mo]["rejected_n"]), _n(by_month[mo]["n"]))
                            if mo in by_month else None for mo in months]}])]
    out["items_title"] = "Rejection reasons"
    out["items"] = [_item(r["code"], r["code"], f"{v2.fmt(_n(r.get('rejected')), 'qty')} pieces rejected",
                          _n(r.get("n")), "count", "simulated", "code")
                    for r in sorted(reasons, key=lambda r: -_n(r.get("n")))[:PARETO_ITEMS]]
    out["through"] += [_trace("supplier", s["code"], f"Trace supplier {s['code']} in the Knowledge graph")
                       for s in sup[:2] if _n(s.get("rejected_n"))]


def _production(sc, code, record, out):
    if record:
        rows = q.rows(NC_ONE, [record])
        if not rows:
            raise NotFound(NO_RECORD.format(what="nonconformance", value=record))
        r = rows[0]
        serials = q.rows(q.ORDER_SERIALS_SQL, [r["top_order_no"], 8])
        out["kpis"] = [
            v2.kpi("qty", "Units affected", _num(r.get("qty_affected")), "count", "simulated", r.get("disposition")),
            v2.kpi("status", "Status", 1 if r.get("status") == "Open" else 0, "count", "simulated",
                   "still open" if r.get("status") == "Open" else f"closed {str(_iso(r.get('closed_at')))[:10]}"),
            v2.kpi("serials", "Finished serials of its order tree", len(serials) or None, "count", "simulated",
                   r["top_order_no"], miss=v2.missing("No finished serial in this order tree.", ["serials"]))]
        out["kpis"][1]["text"] = r.get("status") or "-"
        out["detail"] = _detail(r, [("Defect", f"{r['defect_code']} - {r.get('defect_description') or ''}"),
                                    ("Order", f"{r['order_no']} ({r.get('order_level')})"),
                                    ("Finished-product order", r.get("top_order_no")),
                                    ("Item", f"{r['item_code']} {plain(r.get('item_name') or '')}".strip()),
                                    ("Operation", r.get("op_no")), ("Work centre", r.get("work_centre")),
                                    ("Material lot", r.get("lot_no")), ("Detected", r.get("detected_at")),
                                    ("Closed", r.get("closed_at"))])
        out["items_title"] = "Serials of its order tree"
        out["items"] = [_item(s["serial_no"], s["serial_no"], f"{s.get('status')}, final "
                                                              f"{s.get('final_inspection_result')}", None, "count",
                              "simulated", "serial", text=s.get("status")) for s in serials]
        out["through"] += [_trace("nc", r["nc_no"]), _trace("plan", r["order_no"], f"Trace production order "
                                                                                   f"{r['order_no']}")]
        if r.get("lot_no"):
            out["through"].append(_trace("lot", r["lot_no"]))
        if r.get("work_centre"):
            out["through"].append(_trace("work_centre", r["work_centre"]))
        out["lifecycle"].append({"label": f"Order {r['top_order_no']} in Production",
                                 "params": {"order_no": r["top_order_no"], "stage": "production"}})
        if r.get("lot_no"):
            out["lifecycle"].append({"label": f"Lot {r['lot_no']} in Procurement",
                                     "params": {"lot": r["lot_no"], "stage": "procurement"}})
        out["up"] = {"label": r["defect_code"], "code": r["defect_code"], "record": None}
        return
    extra = " AND n.defect_code = %s" if code else ""
    tail = [code] if code else []
    whole = sc["level"] == "all" and not (sc["from"] or sc["to"])

    def plant(sql):     # all products, no dates: the production orders are not needed (no join)
        return sql.replace(NO_JOIN, "") if whole else sql
    reads = {"m": _sql(plant(NC_M).replace("{extra}", extra), "nc", sc, "o.order_date", tail=tail),
             "wc": _sql(plant(NC_WC).replace("{extra}", extra), "nc", sc, "o.order_date", tail=tail),
             "started": _sql(STARTED, "orders", sc, "o.order_date")}
    if code:
        reads["list"] = _sql(NC_LIST, "nc", sc, "o.order_date", tail=[code, LIST_LIMIT])
    else:
        reads["codes"] = _sql(plant(NC_CODES), "nc", sc, "o.order_date")
        if "sim_inspection_results" in q.tables():
            # all products, no dates: the (order_no, attempt, result) index alone; else through the scope's orders
            reads["insp"] = ((INSP_ALL, []) if sc["level"] == "all" and not (sc["from"] or sc["to"])
                             else _sql(INSP_SCOPED, "orders", sc, "o.order_date"))
    f = _read_all(sc, reads)
    m = f["m"]
    started = _n((f["started"] or [{}])[0].get("started"))
    months = _months(m)
    nc_n, nc_q, open_n = _sum(m, "n"), _sum(m, "qty"), _sum(m, "open_n")
    wc = f["wc"]
    disp = ("Scrap", "Rework", "Use as is")
    trend = _trend("trend", "Nonconformances per month by disposition", "count", "simulated", months,
                   [{"name": d, "basis": "simulated",
                     "values": [_sum(m, "n", lambda r, d=d, mo=mo: str(r["month"]) == mo and r["disposition"] == d)
                                for mo in months]} for d in disp])
    if code:
        rows = f["list"]
        if not rows and not nc_n:
            raise NotFound(NO_RECORD.format(what="defect code", value=code))
        out["kpis"] = [v2.kpi("ncs", f"Nonconformances {code}", nc_n, "count", "simulated", f"{v2._count(open_n)} open"),
                       v2.kpi("units", "Units affected", nc_q, "count", "simulated"),
                       v2.kpi("ppm", "PPM of units started", _ppm(nc_q, started), "count", "simulated",
                              "units affected per million started"),
                       v2.kpi("top_wc", f"Top work centre: {wc[0]['code']}" if wc else "Top work centre",
                              _n(wc[0].get("n")) if wc else None, "count", "simulated", "nonconformances" if wc else None,
                              miss=v2.missing("No operation record for these nonconformances.", ["operation logs"]))]
        out["charts"] = [_bars("wc", f"{code} by work centre", "count", "simulated", [w["code"] for w in wc],
                               [{"name": "Nonconformances", "basis": "simulated",
                                 "values": [_n(w.get("n")) for w in wc]}], horizontal=True, drill="through_wc"),
                         trend]
        out["items_title"] = f"Nonconformances {code} (newest first)"
        out["items"] = [_item(r["nc_no"], f"{r['nc_no']} {r['order_no']}",
                              f"{r.get('disposition')}, {r.get('status')}, {str(_iso(r.get('detected_at')))[:10]}"
                              + (f", lot {r['lot_no']}" if r.get("lot_no") else ""), _num(r.get("qty_affected")),
                              "count", "simulated", "record") for r in rows]
        out["up"] = {"label": "Production quality", "code": None, "record": None}
        return
    codes = f["codes"]
    insp = (f.get("insp") or [{}])[0]
    if not codes and not m and not _n(insp.get("n")) and not started:
        return _unavailable(out, "No production order or nonconformance in this scope.")
    fpa = _pct(_n(insp.get("passed")), _n(insp.get("n"))) if insp.get("n") else None
    top = max(codes, key=lambda r: _n(r.get("n")), default=None)
    out["kpis"] = [
        v2.kpi("first_pass", "First-pass acceptance", fpa, "pct", "simulated",
               f"{v2._count(_n(insp.get('passed')))} of {v2._count(_n(insp.get('n')))} first inspections passed"
               if insp.get("n") else None, miss=v2.missing("No inspection result in this scope.",
                                                           ["inspection results"])),
        v2.kpi("ncs", "Nonconformances", nc_n, "count", "simulated", f"{v2._count(open_n)} still open"),
        v2.kpi("ppm", "NC units PPM", _ppm(nc_q, started), "count", "simulated",
               f"{v2._count(nc_q)} units affected of {v2._count(started)} started"),
        v2.kpi("top_defect", f"Top defect: {top['code']}" if top else "Top defect", _n(top.get("n")) if top else None,
               "count", "simulated", plain(top.get("name") or "") if top else None,
               miss=v2.missing("No nonconformance.", ["nonconformances"])),
        v2.kpi("scrap_share", "Scrap dispositions", _pct(_sum(codes, "scrap_n"), _sum(codes, "n")), "pct", "simulated",
               "share of nonconformances scrapped")]
    out["charts"] = [
        _pareto("codes", "Pareto of defect codes (nonconformances)", codes, lambda r: r["code"], "n", "simulated"),
        _bars("wc", "Nonconformances by work centre", "count", "simulated", [w["code"] for w in wc],
              [{"name": "Nonconformances", "basis": "simulated", "values": [_n(w.get("n")) for w in wc]}],
              horizontal=True, drill="through_wc"),
        trend]
    out["items_title"] = "Defect codes"
    out["items"] = [_item(r["code"], f"{r['code']} {plain(r.get('name') or '')}".strip(),
                          f"{v2._count(_n(r.get('qty')))} units, {v2._count(_n(r.get('open_n')))} open", _n(r.get("n")),
                          "count", "simulated", "code") for r in sorted(codes, key=lambda r: -_n(r.get("n")))[:PARETO_ITEMS]]
    if wc:
        out["through"].append(_trace("work_centre", wc[0]["code"]))


def _serial_flags(r):
    return {"final_fail": r.get("fin") == "Fail", "run_fail": r.get("run") == "Fail",
            "insulation_fail": r.get("ins") == "Fail", "leak_fail": r.get("leak") == "Fail",
            "concession": r.get("fin") == "Pass by concession", "held": r.get("status") == "Held"}


def _shipment(sc, code, record, out):
    if record:
        rows = q.rows(SER_ONE, [record])
        if not rows:
            raise NotFound(NO_RECORD.format(what="serial", value=record))
        r = rows[0]
        measures = q.rows(SER_MEASURES, [record])
        fails = sum(1 for x in measures if x.get("result") == "Fail")
        out["kpis"] = [
            v2.kpi("status", "Release status", 1, "count", "simulated", plain(r.get("release_note") or "")[:120]),
            v2.kpi("measured", "Values measured", len(measures) or None, "count", "simulated",
                   f"{fails} out of limits" if measures else None,
                   miss=v2.missing("No measured value is recorded for this unit.", ["inspection results"])),
            v2.kpi("final", "Final inspection", 1, "count", "simulated", f"run test {r.get('run_test_result')}, "
                                                                          f"insulation {r.get('insulation_result')}")]
        out["kpis"][0]["text"] = r.get("status") or "-"
        out["kpis"][2]["text"] = r.get("final_inspection_result") or "-"
        out["detail"] = _detail(r, [("Item", r.get("item_code")), ("Production order", r.get("order_no")),
                                    ("Assembled", r.get("assembled_at")), ("Released", r.get("released_at")),
                                    ("Leak test (subassembly lot)", r.get("leak_test_result")),
                                    ("NC behind the status", r.get("nc_no")), ("Location", r.get("location_code"))])
        if measures:
            out["charts"] = [{"type": "measures", "key": "measures", "title": "Measured values against their limits",
                              "unit": "count", "basis": "simulated",
                              "points": [{"label": f"{plain(x.get('characteristic') or x.get('plan_id') or '')}"
                                                   f"{' (retest)' if _n(x.get('attempt')) > 1 else ''}",
                                          "unit": x.get("unit"), "value": _num(x.get("measured_value")),
                                          "nominal": _num(x.get("nominal")), "low": _num(x.get("lower_limit")),
                                          "high": _num(x.get("upper_limit")), "result": x.get("result")}
                                         for x in measures]}]
        out["through"].append(_trace("serial", r["serial_no"]))
        out["through"].append(_trace("plan", r["order_no"], f"Trace production order {r['order_no']}"))
        if r.get("nc_no"):
            out["through"].append(_trace("nc", r["nc_no"]))
        out["lifecycle"].append({"label": f"Serial {r['serial_no']} in Shipment",
                                 "params": {"serial": r["serial_no"], "stage": "shipment"}})
        out["lifecycle"].append({"label": f"Order {r['order_no']} in Production",
                                 "params": {"order_no": r["order_no"], "stage": "production"}})
        out["up"] = {"label": "Final checks", "code": code or None, "record": None}
        return
    if code and code not in SERIAL_CODES:
        raise BadRequest("code must be one of: " + ", ".join(SERIAL_CODES) + ".")
    reads = {"m_serials": _sql(SER_M, "serials", sc, "sr.assembled_at")}
    if code:
        reads["list"] = _sql(SER_LIST.replace("{cond}", SERIAL_CODES[code][1]), "serials", sc, "sr.assembled_at",
                             tail=[LIST_LIMIT])
    f = _read_all(sc, reads)
    m = f["m_serials"]
    if not m:
        return _unavailable(out, "No finished serial in this scope.")
    n = _sum(m, "n")
    counts = {c: _sum(m, "n", lambda r, c=c: _serial_flags(r)[c]) for c in SERIAL_CODES}

    def rate(field, ok=("Pass", "Pass by concession")):
        judged = _sum(m, "n", lambda r: r.get(field) not in (None, "Not required", "Not reached"))
        passed = _sum(m, "n", lambda r: r.get(field) in ok)
        return _pct(passed, judged), judged, passed
    fin, fin_n, _ = rate("fin")
    run, run_n, _ = rate("run")
    released = _sum(m, "n", lambda r: r.get("status") == "Released")
    months = _months(m)
    if code:
        rows = f["list"]
        label = SERIAL_CODES[code][0]
        out["kpis"] = [v2.kpi("units", label, counts[code], "count", "simulated", f"of {v2._count(n)} units"),
                       v2.kpi("ppm", "PPM of units", _ppm(counts[code], n), "count", "simulated"),
                       v2.kpi("items", "Products involved", len({r["item_code"] for r in rows}) or None, "count",
                              "simulated", "in the newest units listed",
                              miss=v2.missing("No unit in this scope.", ["serials"]))]
        out["charts"] = [_trend("trend", f"{label} per month (units)", "count", "simulated", months,
                                [{"name": label, "basis": "simulated",
                                  "values": [_sum(m, "n", lambda r, mo=mo: str(r["month"]) == mo
                                                  and _serial_flags(r)[code]) for mo in months]}])]
        out["items_title"] = f"{label} (newest first)"
        out["items"] = [_item(r["serial_no"], r["serial_no"], f"{r['item_code']}, {r.get('status')}, final "
                                                              f"{r.get('final_inspection_result')}, run "
                                                              f"{r.get('run_test_result')}", None, "count",
                              "simulated", "record", text=r.get("status")) for r in rows]
        out["up"] = {"label": "Final checks", "code": None, "record": None}
        return
    tests = (("Final inspection", "fin"), ("Run test", "run"), ("Insulation", "ins"), ("Leak test (lot)", "leak"))
    out["kpis"] = [
        v2.kpi("final_pass", "Final inspection pass", fin, "pct", "simulated", f"of {v2._count(fin_n)} units inspected"),
        v2.kpi("run_pass", "Run test pass", run, "pct", "simulated", f"of {v2._count(run_n)} units tested"),
        v2.kpi("released", "Released for shipment", _pct(released, n), "pct", "simulated",
               f"{v2._count(released)} of {v2._count(n)} units; {v2._count(counts['held'])} held"),
        v2.kpi("concession", "Passed by concession", counts["concession"], "count", "simulated",
               "a sampled check out of limits, accepted with a deviation"),
        v2.kpi("fail_ppm", "Final-check failures PPM", _ppm(counts["final_fail"] + counts["run_fail"], n), "count",
               "simulated", "final inspection or run test failed")]
    pareto_rows = [{"code": c, "label": SERIAL_CODES[c][0], "n": counts[c]} for c in SERIAL_CODES]
    out["charts"] = [
        _pareto("codes", "Pareto of final-check findings (units)", pareto_rows, lambda r: r["label"], "n", "simulated",
                code=lambda r: r["code"]),
        _bars("tests", "Pass / fail per check (units)", "count", "simulated", [t[0] for t in tests],
              [{"name": "Pass", "basis": "simulated",
                "values": [_sum(m, "n", lambda r, k=k: r.get(k) in ("Pass", "Pass by concession")) for _t, k in tests]},
               {"name": "Fail", "basis": "simulated",
                "values": [_sum(m, "n", lambda r, k=k: r.get(k) == "Fail") for _t, k in tests]},
               {"name": "Not reached", "basis": "simulated",
                "values": [_sum(m, "n", lambda r, k=k: r.get(k) == "Not reached") for _t, k in tests]}],
              stacked=True, horizontal=True),
        _trend("trend", "Final inspection pass per month (%)", "pct", "simulated", months,
               [{"name": "Final inspection pass", "basis": "simulated",
                 "values": [rate_m(m, mo) for mo in months]}])]
    out["items_title"] = "Final-check findings"
    out["items"] = [_item(r["code"], r["label"], f"{_ppm(r['n'], n)} PPM", r["n"], "count", "simulated", "code")
                    for r in sorted(pareto_rows, key=lambda r: -r["n"]) if r["n"]]


def rate_m(m, month):
    rows = [r for r in m if str(r["month"]) == month]
    judged = _sum(rows, "n", lambda r: r.get("fin") not in (None, "Not required", "Not reached"))
    passed = _sum(rows, "n", lambda r: r.get("fin") in ("Pass", "Pass by concession"))
    return _pct(passed, judged, 2) if judged >= v2.MIN_BASE else None


def _support(sc, code, record, out):
    if record:
        rows = q.rows(TK_ONE, [record])
        if not rows:
            raise NotFound(NO_RECORD.format(what="service ticket", value=record))
        r = rows[0]
        out["kpis"] = [v2.kpi("response", "First response", _num(r.get("first_response_hours")), "hours", "simulated",
                              r.get("channel")),
                       v2.kpi("severity", "Severity", 1, "count", "simulated", r.get("category")),
                       v2.kpi("warranty", "In warranty", 1, "count", "simulated",
                              f"claim {r['claim_no']}" if r.get("claim_no") else "no claim raised")]
        out["kpis"][1]["text"] = r.get("severity") or "-"
        out["kpis"][2]["text"] = "Yes" if r.get("in_warranty") == "Y" else "No"
        out["detail"] = _detail(r, [("Serial", r.get("serial_no")), ("Product", r.get("product_code")),
                                    ("Opened", r.get("opened_at")), ("Closed", r.get("closed_at") or "still open"),
                                    ("Site visit", "yes" if r.get("visit_required") == "Y" else "no"),
                                    ("Resolution", plain(r.get("resolution") or "")), ("Shipment", r.get("shipment_no"))])
        out["through"].append(_trace("ticket", r["ticket_no"]))
        if r.get("serial_no"):
            out["through"].append(_trace("serial", r["serial_no"]))
            out["lifecycle"].append({"label": f"Serial {r['serial_no']} in Support",
                                     "params": {"serial": r["serial_no"], "stage": "support"}})
        if r.get("claim_no"):
            out["through"].append(_trace("claim", r["claim_no"]))
        out["up"] = {"label": r.get("category") or "Category", "code": r.get("category"), "record": None}
        return
    reads = {"m": _sql(TK_M, "tickets", sc, "t.opened_at")}
    if code:
        reads["list"] = _sql(TK_LIST, "tickets", sc, "t.opened_at", head=[code], tail=[LIST_LIMIT])
    f = _read_all(sc, reads)
    m = f["m"]
    if not m:
        return _unavailable(out, "No service ticket in this scope.")
    faults = [r for r in m if r.get("code") in PRODUCT_FAULTS]
    n, fault_n = _sum(m, "n"), _sum(faults, "n")
    months = _months(m)
    cats = {}
    for r in m:
        e = cats.setdefault(r["code"], {"code": r["code"], "n": 0.0, "open_n": 0.0, "high": 0.0, "warranty": 0.0})
        e["n"] += _n(r.get("n"))
        e["open_n"] += _n(r.get("open_n"))
        e["high"] += _n(r.get("n")) if r.get("severity") == "High" else 0
        e["warranty"] += _n(r.get("n")) if r.get("in_warranty") == "Y" else 0
    if code:
        e = cats.get(code)
        if not e:
            raise NotFound(NO_RECORD.format(what="ticket category", value=code))
        out["kpis"] = [v2.kpi("tickets", f"{code} tickets", e["n"], "count", "simulated", f"{v2._count(e['open_n'])} open"),
                       v2.kpi("high", "High severity", e["high"], "count", "simulated"),
                       v2.kpi("warranty", "In warranty", _pct(e["warranty"], e["n"]), "pct", "simulated")]
        out["charts"] = [_trend("trend", f"{code} tickets per month", "count", "simulated", months,
                                [{"name": code, "basis": "simulated",
                                  "values": [_sum(m, "n", lambda r, mo=mo: str(r["month"]) == mo and r["code"] == code)
                                             for mo in months]}])]
        out["items_title"] = f"{code} tickets (open first)"
        out["items"] = [_item(r["ticket_no"], f"{r['ticket_no']} {r.get('serial_no') or ''}".strip(),
                              f"{r.get('severity')}, {str(_iso(r.get('opened_at')))[:10]}, "
                              f"{'open' if not r.get('closed_at') else 'closed'}", None, "count", "simulated",
                              "record", text=r.get("severity")) for r in f["list"]]
        out["up"] = {"label": "Support quality", "code": None, "record": None}
        return
    fault_cats = [c for c in cats.values() if c["code"] in PRODUCT_FAULTS]
    top = max(fault_cats, key=lambda c: c["n"], default=None)
    out["kpis"] = [
        v2.kpi("fault_tickets", "Product-fault tickets", fault_n, "count", "simulated",
               f"{_pct(fault_n, n) or 0:.1f} % of {v2._count(n)} tickets"),
        v2.kpi("open_faults", "Open product-fault tickets", _sum(faults, "open_n"), "count", "simulated"),
        v2.kpi("in_warranty", "Faults in warranty", _pct(_sum(faults, "n", lambda r: r.get("in_warranty") == "Y"),
                                                         fault_n), "pct", "simulated"),
        v2.kpi("top_fault", f"Top fault: {top['code']}" if top else "Top fault", top["n"] if top else None, "count",
               "simulated", "tickets" if top else None, miss=v2.missing("No product-fault ticket.", ["tickets"]))]
    out["charts"] = [
        _pareto("codes", "Pareto of ticket categories", list(cats.values()), lambda r: r["code"], "n", "simulated"),
        _trend("trend", "Product-fault tickets per month", "count", "simulated", months,
               [{"name": c, "basis": "simulated",
                 "values": [_sum(faults, "n", lambda r, c=c, mo=mo: str(r["month"]) == mo and r["code"] == c)
                            for mo in months]} for c in PRODUCT_FAULTS if c in cats])]
    out["items_title"] = "Ticket categories"
    out["items"] = [_item(c["code"], c["code"], f"{v2._count(c['open_n'])} open, {v2._count(c['high'])} high severity",
                          c["n"], "count", "simulated", "code") for c in sorted(cats.values(), key=lambda c: -c["n"])]


def _warranty(sc, code, record, out):
    if record:
        rows = q.rows(CL_ONE, [record])
        if not rows:
            raise NotFound(NO_RECORD.format(what="warranty claim", value=record))
        r = rows[0]
        out["kpis"] = [v2.kpi("decision", "Decision", 1, "count", "simulated", r.get("reject_reason") or
                              r.get("repair_action")),
                       v2.kpi("cost", "Claim cost", _num(r.get("claim_cost_inr")), "inr", "simulated",
                              "assumed part and labour prices",
                              miss=v2.missing("No cost while the claim is under review.", ["claim cost"])),
                       v2.kpi("traced", "Traced to one lot", 1 if r.get("suspected_lot_no") else None, "count",
                              "simulated", r.get("suspected_lot_no"),
                              miss=v2.missing("More than one lot of the item was used.", ["one suspected lot"]))]
        out["kpis"][0]["text"] = r.get("decision") or "-"
        if r.get("suspected_lot_no"):
            out["kpis"][2]["text"] = "Yes"
        out["detail"] = _detail(r, [("Failure mode", r.get("failure_mode")), ("Serial", r.get("serial_no")),
                                    ("Product", r.get("product_code")),
                                    ("Suspected item", f"{r.get('suspected_item_code') or '-'} "
                                                       f"{plain(r.get('item_name') or '')}".strip()),
                                    ("Suspected lot", r.get("suspected_lot_no")), ("Claim date", r.get("claim_date")),
                                    ("Ticket", r.get("ticket_no"))])
        out["through"].append(_trace("claim", r["claim_no"]))
        if r.get("serial_no"):
            out["through"].append(_trace("serial", r["serial_no"]))
            out["lifecycle"].append({"label": f"Serial {r['serial_no']} in Warranty",
                                     "params": {"serial": r["serial_no"], "stage": "warranty"}})
        if r.get("suspected_lot_no"):
            out["through"].append(_trace("lot", r["suspected_lot_no"]))
            out["lifecycle"].append({"label": f"Lot {r['suspected_lot_no']} in Procurement",
                                     "params": {"lot": r["suspected_lot_no"], "stage": "procurement"}})
        out["up"] = {"label": r.get("failure_mode") or "Failure mode", "code": r.get("failure_mode"), "record": None}
        return
    extra = " AND c.failure_mode = %s" if code else ""
    reads = {"m": _sql(CL_M, "claims", sc, "c.claim_date"),
             "items": _sql(CL_ITEMS.replace("{extra}", extra), "claims", sc, "c.claim_date",
                           tail=[code] if code else [])}
    if code:
        reads["list"] = _sql(CL_LIST, "claims", sc, "c.claim_date", head=[code], tail=[LIST_LIMIT])
    f = _read_all(sc, reads)
    m = f["m"]
    if not m:
        return _unavailable(out, "No warranty claim in this scope.")
    rows_c = [r for r in m if not code or r.get("code") == code]
    if code and not rows_c:
        raise NotFound(NO_RECORD.format(what="failure mode", value=code))
    n = _sum(rows_c, "n")
    acc = _sum(rows_c, "n", lambda r: r.get("decision") == "Accepted")
    decided = _sum(rows_c, "n", lambda r: r.get("decision") in ("Accepted", "Rejected"))
    cost = _sum(rows_c, "cost", lambda r: r.get("decision") == "Accepted")
    months = _months(m)
    items = f["items"]
    top_item = items[0] if items else None
    out["kpis"] = [
        v2.kpi("claims", f"Claims: {code}" if code else "Warranty claims", n, "count", "simulated",
               f"{v2._count(_sum(rows_c, 'n', lambda r: r.get('decision') == 'Under review'))} under review"),
        v2.kpi("accepted", "Accepted of decided", _pct(acc, decided), "pct", "simulated", f"{v2._count(acc)} accepted"),
        v2.kpi("traced", "Traced to one lot", _pct(_sum(rows_c, "traced"), n), "pct", "simulated",
               "suspected lot known"),
        v2.kpi("cost", "Accepted claim cost", cost, "inr", "simulated", "assumed part and labour prices"),
        v2.kpi("top_item", f"Top suspected item: {top_item['code']}" if top_item else "Top suspected item",
               _n(top_item.get("n")) if top_item else None, "count", "simulated",
               plain(top_item.get("name") or "")[:60] if top_item else None,
               miss=v2.missing("No suspected item recorded.", ["suspected item"]))]
    modes = {}
    for r in m:
        modes[r["code"]] = modes.get(r["code"], 0) + _n(r.get("n"))
    charts = [_bars("items", "Suspected items" + (f": {code}" if code else ""), "count", "simulated",
                    [i["code"] for i in items], [{"name": "Claims", "basis": "simulated",
                                                  "values": [_n(i.get("n")) for i in items]}], horizontal=True),
              _trend("trend", "Claims per month" + (f": {code}" if code else ""), "count", "simulated", months,
                     [{"name": d, "basis": "simulated",
                       "values": [_sum(rows_c, "n", lambda r, d=d, mo=mo: str(r["month"]) == mo
                                       and r.get("decision") == d) for mo in months]}
                      for d in ("Accepted", "Rejected", "Under review")])]
    if code:
        out["charts"] = charts
        out["items_title"] = f"Claims: {code} (newest first)"
        out["items"] = [_item(r["claim_no"], f"{r['claim_no']} {r.get('serial_no') or ''}".strip(),
                              f"{r.get('decision')}, suspected {r.get('suspected_item_code') or '-'}"
                              + (f" lot {r['suspected_lot_no']}" if r.get("suspected_lot_no") else ""),
                              None, "count", "simulated", "record", text=r.get("decision")) for r in f["list"]]
        out["up"] = {"label": "Warranty quality", "code": None, "record": None}
        return
    rows_m = [{"code": k, "n": v} for k, v in modes.items()]
    out["charts"] = [_pareto("codes", "Pareto of failure modes (claims)", rows_m, lambda r: r["code"], "n",
                             "simulated")] + charts
    out["items_title"] = "Failure modes"
    out["items"] = [_item(r["code"], r["code"], None, r["n"], "count", "simulated", "code")
                    for r in sorted(rows_m, key=lambda r: -r["n"])[:PARETO_ITEMS]]


# ---------------------------------------------------------------------------------------------- related data

def _rfq(sc, code, record, out):
    m = _read_all(sc, {"m": _sql(RFQ_M, "rfq", sc, "r.enquiry_date")})["m"]
    if not m:
        return _unavailable(out, "No RFQ in this scope.")
    lost = [r for r in m if r.get("status") == "Lost"]
    spec = [r for r in lost if r.get("code") == "Specification"]
    months = _months(m)
    reasons = {}
    for r in lost:
        reasons[r.get("code") or "No reason"] = reasons.get(r.get("code") or "No reason", 0) + _n(r.get("n"))
    out["kpis"] = [v2.kpi("spec_lost", "Lost on specification", _sum(spec, "n"), "count", "simulated",
                          f"{_pct(_sum(spec, 'n'), _sum(lost, 'n')) or 0:.1f} % of {v2._count(_sum(lost, 'n'))} lost lines"),
                   v2.kpi("spec_value", "Value lost on specification", _sum(spec, "value"), "inr", "simulated",
                          "quoted value of those lines"),
                   v2.kpi("lines", "RFQ lines", _sum(m, "n"), "count", "simulated")]
    out["charts"] = [
        _bars("reasons", "Why RFQ lines were lost", "count", "simulated", list(reasons),
              [{"name": "Lost lines", "basis": "simulated", "values": list(reasons.values())}], horizontal=True),
        _trend("trend", "Lines lost on specification per month", "count", "simulated", months,
               [{"name": "Lost on specification", "basis": "simulated",
                 "values": [_sum(spec, "n", lambda r, mo=mo: str(r["month"]) == mo) for mo in months]}])]


def _costing(sc, code, record, out):
    reads = {"scrap": _sql(COPQ_SCRAP, "orders", sc, "o.order_date")}
    found = q.tables()
    if {"sim_goods_receipts", "sim_purchase_order_lines"} <= found:
        reads["rejected"] = _sql(COPQ_REJECTED, "gr", sc, "g.received_at")
    if "sim_warranty_claims" in found:
        reads["claims"] = _sql(COPQ_CLAIMS, "claims", sc, "c.claim_date")
    f = _read_all(sc, reads)
    scrap, rejected, claims = f["scrap"], f.get("rejected") or [], f.get("claims") or []
    total_s, total_r, total_c = _sum(scrap, "scrap_cost"), _sum(rejected, "value"), _sum(claims, "value")
    if not (scrap or rejected or claims):
        return _unavailable(out, "No production order, rejected receipt or accepted claim in this scope.")
    months = sorted({str(r["month"]) for r in scrap + rejected + claims if r.get("month")})[-v2.TREND_MONTHS:]

    def per(rows, field):
        by = {str(r["month"]): _n(r.get(field)) for r in rows}
        return [round(by.get(mo, 0), 2) for mo in months]
    out["kpis"] = [v2.kpi("copq", "Cost of poor quality", total_s + total_r + total_c, "inr", "estimated",
                          "scrap material + rejected receipts + accepted claims"),
                   v2.kpi("scrap", "Scrapped material", total_s, "inr", "simulated",
                          f"{v2._count(_sum(scrap, 'scrap'))} units scrapped"),
                   v2.kpi("rejected", "Rejected at receipt", total_r, "inr", "simulated", "returned to suppliers"),
                   v2.kpi("claims", "Accepted warranty claims", total_c, "inr", "simulated",
                          "assumed part and labour prices")]
    out["charts"] = [
        _bars("parts", "Cost of poor quality by source", "inr", "estimated",
              ["Scrapped material", "Rejected at receipt", "Accepted warranty claims"],
              [{"name": "INR", "basis": "estimated", "values": [round(total_s, 2), round(total_r, 2),
                                                                 round(total_c, 2)]}], horizontal=True),
        _bars("trend", "Cost of poor quality per month", "inr", "estimated", months,
              [{"name": "Scrapped material", "basis": "simulated", "values": per(scrap, "scrap_cost")},
               {"name": "Rejected at receipt", "basis": "simulated", "values": per(rejected, "value")},
               {"name": "Accepted claims", "basis": "simulated", "values": per(claims, "value")}], stacked=True)]


def _order(sc, code, record, out):
    m = _read_all(sc, {"m": _sql(RET_M, "returns", sc, "w.note_date")})["m"]
    if not m:
        return _unavailable(out, "No real credit note is traced to a serial in this scope.")
    months = _months(m)
    kinds = {}
    for r in m:
        kinds[r.get("code") or "Unclassified"] = kinds.get(r.get("code") or "Unclassified", 0) + _n(r.get("n"))
    out["kpis"] = [v2.kpi("notes", "Credit-note lines traced to serials", _sum(m, "n"), "count", "real",
                          "real credit notes; the serial link is worked out"),
                   v2.kpi("units", "Units credited", _sum(m, "qty"), "qty", "real"),
                   v2.kpi("kinds", "Kinds", len(kinds), "count", "real", ", ".join(sorted(kinds)))]
    out["charts"] = [
        _bars("kinds", "Credit notes traced to serials by kind", "count", "real", list(kinds),
              [{"name": "Lines", "basis": "real", "values": list(kinds.values())}], horizontal=True),
        _trend("trend", "Credit notes traced to serials per month", "count", "real", months,
               [{"name": "Lines", "basis": "real",
                 "values": [_sum(m, "n", lambda r, mo=mo: str(r["month"]) == mo) for mo in months]}])]


def _planning(sc, code, record, out):
    rows = _read_all(sc, {"p": _sql(PLANS, "plans", sc, None)})["p"]
    if not rows:
        return _unavailable(out, "No inspection plan for the items in this scope.")
    n = _sum(rows, "n")
    every = _sum(rows, "n", lambda r: r.get("sampling") == "Every unit")
    approved = _sum(rows, "n", lambda r: r.get("approval") == "Approved")
    units = {}
    for r in rows:
        e = units.setdefault(r.get("unit") or "-", {"Every unit": 0.0, "Sample": 0.0})
        e[r.get("sampling") if r.get("sampling") in e else "Sample"] += _n(r.get("n"))
    order = sorted(units, key=lambda u: -sum(units[u].values()))
    out["kpis"] = [v2.kpi("characteristics", "Characteristics planned", n, "count", "simulated",
                          "measured values per item and operation"),
                   v2.kpi("every_unit", "Checked on every unit", _pct(every, n), "pct", "simulated",
                          "the rest by sample"),
                   v2.kpi("approved", "Limits approved", _pct(approved, n), "pct", "simulated",
                          "limits are project assumptions until approved", target=100.0)]
    out["charts"] = [_bars("units", "Planned checks by unit of measure", "count", "simulated", order,
                           [{"name": s, "basis": "simulated", "values": [units[u][s] for u in order]}
                            for s in ("Every unit", "Sample")], stacked=True, horizontal=True)]


def _delivery(sc, code, record, out):
    f = _read_all(sc, {"early": _sql(EARLY, "tickets", sc, "t.opened_at"),
                       "delivered": _sql(DELIVERED, "ships", sc, "sh.invoice_date")})
    early = [r for r in f["early"] if r.get("code") in PRODUCT_FAULTS]
    units = _n((f["delivered"] or [{}])[0].get("units"))
    if not early and not units:
        return _unavailable(out, "No delivered shipment or service ticket in this scope.")
    within90 = _sum(early, "n", lambda r: 0 <= _n(r.get("days")) <= 90)
    out["kpis"] = [v2.kpi("early", "Product faults within 90 days of delivery", within90, "count", "simulated",
                          "service tickets (early-life failures)"),
                   v2.kpi("per_1000", "Early faults per 1,000 units delivered",
                          round(within90 / units * 1000, 2) if units else None, "qty", "simulated",
                          f"{v2._count(units)} units delivered",
                          miss=v2.missing("No delivered units in this scope.", ["delivered shipments"])),
                   v2.kpi("all_faults", "All product-fault tickets after delivery", _sum(early, "n"), "count",
                          "simulated")]
    out["charts"] = [_bars("buckets", "Product-fault tickets by time after delivery", "count", "simulated",
                           [b[0] for b in DAY_BUCKETS],
                           [{"name": c, "basis": "simulated",
                             "values": [_sum(early, "n", lambda r, c=c, lo=lo, hi=hi: r.get("code") == c
                                             and lo <= _n(r.get("days")) <= hi) for _b, lo, hi in DAY_BUCKETS]}
                            for c in PRODUCT_FAULTS], stacked=True)]


def _invoice(sc, code, record, out):
    today = q.agent.today()
    f = _read_all(sc, {"cn": _sql(CN_M, "inv", sc, "f.invoice_date", head=[today]),
                       "inv": _sql(INV_M, "inv", sc, "f.invoice_date", head=[today])})
    cn = f["cn"]
    inv = (f["inv"] or [{}])[0]
    if not cn and not _n(inv.get("n")):
        return _unavailable(out, "No real invoice or credit note in this scope.")
    months = _months(cn)
    value = -_sum(cn, "value")
    out["kpis"] = [v2.kpi("cn_lines", "Credit-note lines", _sum(cn, "n"), "count", "real"),
                   v2.kpi("cn_value", "Credit-note value", value, "inr", "real", "net taxable value"),
                   v2.kpi("cn_share", "Credit notes of invoiced value", _pct(value, _n(inv.get("value"))), "pct", "real",
                          f"of {v2.inr_short(inv.get('value'))} invoiced")]
    out["charts"] = [_bars("trend", "Credit notes per month (net taxable value)", "inr", "real", months,
                           [{"name": "Credit notes", "basis": "real",
                             "values": [round(-_sum(cn, "value", lambda r, mo=mo: str(r["month"]) == mo), 2)
                                        for mo in months]}])] if cn else []


BUILDERS = {"procurement": _procurement, "production": _production, "shipment": _shipment, "support": _support,
            "warranty": _warranty, "rfq": _rfq, "costing": _costing, "order": _order, "planning": _planning,
            "delivery": _delivery, "invoice": _invoice}


# ---------------------------------------------------------------------------------------------- the reply

def _detail(row, pairs):
    return [{"label": label, "value": str(_iso(value))[:160]} for label, value in pairs
            if value not in (None, "", "None")]


def _unavailable(out, reason):
    out["available"] = False
    out["missing"] = v2.missing(reason, [])
    out["kpis"] = [v2.kpi(out["stage"], STAGE_TEXT[out["stage"]], None, "count", "missing",
                          miss=v2.missing(reason, []))]
    out["charts"] = []


def _across(sc, key):
    return [{"stage": k, "title": v2.TITLES[k], "text": STAGE_TEXT[k], "available": True,
             "related": k in RELATED_STAGES} for k in v2.STAGE_KEYS if k != key]


def _check(params):
    key = v2._stage_key(params)
    code = (params.get("code", "") or "").strip()
    if code and not CODE_TEXT.fullmatch(code):
        raise BadRequest(BAD_CODE)
    record = v2._record(params.get("record", ""), "record")
    return key, code, record


def quality(params):
    """The /api/lifecycle/v2/quality reply (see the module text)."""
    key, code, record = _check(params)
    sc = v2.parse_scope(params)
    if key in RELATED_STAGES:
        code, record = "", ""     # the related data has one level

    def make():
        out = {"ready": True, "error": None, "stage": key, "title": f"{v2.TITLES[key]} quality",
               "subtitle": STAGE_TEXT[key], "level": "record" if record else "code" if code else "stage",
               "code": code or None, "record": record or None, "available": True,
               "related": key in RELATED_STAGES, "scope": v2._scope_reply(sc), "basis_labels": dict(v2.BASIS_LABELS),
               "kpis": [], "charts": [], "items_title": "", "items": [], "items_note": None, "detail": [],
               "up": None, "across": _across(sc, key), "through": [], "lifecycle": [],
               "notes": [RELATED_NOTES[key]] if key in RELATED_NOTES else [], "missing": None,
               "source": {"tables": SOURCES[key], "as_of": v2._iso(q.as_of())}}
        found = q.tables()
        lacking = [t for t in NEEDS[key] if t not in found]
        if lacking:
            _unavailable(out, f"The quality records ({', '.join(lacking)}) are not in the warehouse.")
        else:
            BUILDERS[key](sc, code, record, out)
        if key in RELATED_STAGES and out["available"]:
            out["items_note"] = (f"No inspection records at this stage; this is the related data. Missing: "
                                 f"{', '.join(MISSING_FIELDS[key])}.")
        if code and not record and out["up"] is None:
            out["up"] = {"label": f"{v2.TITLES[key]} quality", "code": None, "record": None}
        out["kpis"] = out["kpis"][:5]
        return out
    return _cached((key, code, record) + v2._key(sc), make)
