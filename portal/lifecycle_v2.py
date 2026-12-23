"""The Product Lifecycle page v2 (19-Dec, owner's brief): an analysis-first view of the whole lifecycle -
RFQ -> To Be Costing -> Order -> Procurement -> Planning -> Production -> Shipment -> Delivery, and the post-sale loop
Invoice -> Support -> Warranty - for all products, one product or one customer order line, optionally in a date range.

Read-only and rule-based: the records come from lifecycle_v2_sql.read (fixed SQL, GROUP BY, driver parameters), the
material plan from materials.overview, machine health from maintenance.overview and the Cost Estimator model from
cost_api._model_summary. No AI call, nothing written. The design note is docs_design/lifecycle_v2.md (the KPI map, the
rules and the owner's three decisions of 19-Dec); the API contract is the same text.

Owner's decisions (19-Dec):
1. On THIS page every KPI, chart, statement and ML block carries a visible data basis: "real" | "simulated" |
   "estimated" | "predicted" | "missing" (the other pages keep the 18-Dec rule: no demo / simulated words).
2. Drill through only to the pages that exist: Knowledge graph (/graph?step=..), Cost Estimator, Machine Health,
   ML Dashboard and the Assistant (/new?q=..) - never the removed Production / BOM / Supply / Order to sale /
   Insights / Document registry / Materials pages, nor Analytics & ML Insights (removed 19-Dec: its cards live on in
   these stage popups) (REMOVED_PATHS).
3. The generated records (RFQs, procurement, production, serials, shipments, deliveries, tickets, claims) are shown
   with basis "simulated"; what no record holds (real proof of delivery, real accepted quotations ...) is "missing"
   with the specific fields, never 0.
Trust rules of the brief kept here: RFQs are never made from sales orders; an assumed cost is never a supplier
quotation; simulated operation minutes are not factory cycle times; simulated on-time delivery is never a real
customer-service KPI; machine-maintenance work orders are not support cases; real credit notes are not warranty
failures; no supplier-delay, production-delay, lead-time or warranty-risk prediction.

GET /api/lifecycle/v2/overview?{scope}           -> overview(params)
GET /api/lifecycle/v2/stage?stage=<key>&{scope}  -> stage(params)
GET /api/lifecycle/v2/drill?stage=<key>&dir=down|up|across|through&{scope}[&limit=25] -> drill(params)
scope = [product=CODE | line=<sales order line id> | so=<n>[&fy=2425]][&from=YYYY-MM-DD][&to=YYYY-MM-DD]
        [&order_no=..][&serial=..][&lot=..]   (the last three: drill levels below the customer order)
The reply shapes are in docs_design/lifecycle_v2.md (section "API"). Errors as lifecycle.py: BadRequest (400),
NotFound (404), Unavailable (503, MYSQL_DOWN) - the views are in lifecycle_api.py.
22-Dec (additive): an order line's stage with no records of its own shows its product's history for that stage
(lifecycle_fallback.py): the overview node and the stage reply then carry "fallback": {"level": "product", "product",
"reason", "note", "line_status", "ordered", "promised", "late", "product_alert"} (else null), and a stage the open
line has not reached has status "open" (not reached yet) unless a real lateness rule raises its alert.
23-Dec (the page follows ONE pump, lifecycle_pumps.py): with a product or order line in scope no plant-wide number is
shown. Procurement: a purchase order line counts with the product's share of its lot, the shortages are those of the
product's own parts, no outside-processing sentence. Planning: the product's orders against their planned date and its
parts; the work-centre hours (every product's load) are left out. ML: the reorder plan of the product's parts, the
machine runs that made the product (no block without one).
The material plan (all products, ~5 s when not kept) is not waited for by the overview of one product: that reply has
"partial": true, only the shortage signal is not in it, and ?full=1 waits. A stage popup waits only at PLAN_STAGES.
"""
import datetime
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from django.db import connections

from . import lifecycle, maintenance, materials, production
from . import lifecycle_v2_sql as q
from .lifecycle import BadRequest, NotFound, Unavailable
from .stage_analysis import plain

log = logging.getLogger(__name__)

STAGES = (("rfq", "RFQ", "main"), ("costing", "To Be Costing", "main"), ("order", "Order", "main"),
          ("procurement", "Procurement", "main"), ("planning", "Planning", "main"),
          ("production", "Production", "main"), ("shipment", "Shipment", "main"), ("delivery", "Delivery", "main"),
          ("invoice", "Invoice", "post_sale"), ("support", "Support", "post_sale"),
          ("warranty", "Warranty", "post_sale"))
STAGE_KEYS = tuple(k for k, _, _ in STAGES)
TITLES = {k: t for k, t, _ in STAGES}
GROUPS = {k: g for k, _, g in STAGES}
BASES = ("real", "simulated", "estimated", "predicted", "missing")
BASIS_LABELS = {"real": "Real", "simulated": "Simulated", "estimated": "Estimated", "predicted": "Predicted",
                "missing": "Missing"}
LEVELS = ("all", "product", "order", "production_order", "serial", "lot")
DIRS = ("down", "up", "across", "through")
PAGE_PATHS = {"graph": "/graph", "cost": "/cost", "maintenance": "/maintenance", "ml_dashboard": "/ml-dashboard",
              "assistant": "/new"}
REMOVED_PATHS = ("/production", "/bom", "/supply", "/order-to-sale", "/insights", "/documents", "/materials",
                 "/analytics")
TARGETS = {"win_rate": 40.0, "first_pass_yield": 97.0, "scrap": 2.0, "on_time": 95.0, "margin": 10.0,
           "rejection": 2.0}
MIN_BASE = 3
TREND_MONTHS = 12
DOWN_ITEMS = 8
MAX_LIMIT = 50
MAX_KPIS = 3
PLAN_STAGES = ("procurement", "planning")      # the stages that show the material plan
CACHE_SECONDS = 300
PRODUCT_FAULTS = ("Noise", "Leak", "Low flow", "Motor trip", "Overheating")
ACROSS = {   # the stages a stage leads to with the same scope (the brief: shortage -> planning -> production -> delivery)
    "rfq": ("costing", "order", "invoice"), "costing": ("rfq", "order", "procurement"),
    "order": ("rfq", "planning", "invoice"), "procurement": ("planning", "production", "delivery"),
    "planning": ("procurement", "production", "delivery"), "production": ("procurement", "planning", "shipment"),
    "shipment": ("production", "delivery", "invoice"), "delivery": ("shipment", "order", "support"),
    "invoice": ("order", "delivery", "warranty"), "support": ("delivery", "warranty", "production"),
    "warranty": ("support", "production", "procurement")}
ML_AT = {"rfq": ("segments", "cross_sell"), "costing": ("cost_model",), "order": ("demand_forecast", "segments"),
         "procurement": ("material_reorder",), "planning": ("demand_forecast", "material_reorder"),
         "production": ("machine_health", "machine_anomaly")}
AI_ACTIONS = ("Explain this KPI", "Why did this value change?", "What is causing this bottleneck?",
              "What should we check next?")
SERIAL_ACTION = "Which material lots went into this finished serial?"
NO_DATA = "No verified data"
NOT_CONNECTED = "Not connected"
DELIVERY_FIELDS = ["real dispatch date", "carrier", "delivery date", "proof of delivery"]
RFQ_FIELDS = ["RFQ register (real enquiries)", "accepted quotation", "customer reference to the quote"]
SUPPORT_FIELDS = ["customer support case register", "case category", "opened / closed time", "resolution"]
WARRANTY_FIELDS = ["verified warranty claim", "failure analysis", "claim decision", "serial / lot of the failed unit"]
ONE_SCOPE_FY = "fy needs a sales order number (so=)."
BAD_DATE = "Give {name} as YYYY-MM-DD, e.g. {name}=2026-04-01."
BAD_RANGE = "from must be on or before to."
BAD_STAGE = "Choose a stage: " + ", ".join(STAGE_KEYS) + "."
BAD_DIR = "Choose dir=down, up, across or through."
BAD_LIMIT = "limit is a number from 1 to 50."
BAD_RECORD = "A {name} is up to 40 letters, digits or - . _ /."
NO_ORDER_NO = "There is no production order {value}."
NO_SERIAL = "There is no serial number {value}."
NO_LOT = "There is no material lot {value}."
RULE_NOTES = {
    "rfq": "RFQs are simulated records: Won lines mirror the real sales order lines, lost and open ones are generated. "
           "This page never makes an RFQ from a sales order.",
    "costing": "An assumed cost (a category margin) is an estimate - never an actual supplier quotation.",
    "procurement": "Purchase orders, receipts and inspections are simulated. No supplier-delay or lead-time "
                   "prediction is made.",
    "planning": "Plans and capacity are simulated from the BOM and routings; the material plan uses the ML demand "
                "forecast.",
    "production": "Operation minutes are simulated records, not actual factory cycle times. An anomaly is a reason to "
                  "inspect, not a confirmed failure.",
    "shipment": "Allocations, packing and dispatch events are simulated around the real invoices.",
    "delivery": "On-time delivery here is simulated - it is not a real customer-service KPI. Real proof of delivery "
                "is not connected.",
    "invoice": "Real revenue only (net taxable value); simulated or calibrated costs are not mixed in.",
    "support": "Service tickets are simulated. Machine-maintenance work orders are not customer support cases.",
    "warranty": "Warranty claims are simulated. Real credit notes with generic reasons are not counted as warranty "
                "failures. No warranty-risk prediction is made.",
}
TEXT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
LIMIT = re.compile(r"\d{1,2}")

_cache = {}
_lock = threading.Lock()
_plan_lock = threading.Lock()


def clear_cache():
    """Forget the kept replies and reads (tests; new records show at once)."""
    with _lock:
        _cache.clear()
    q.clear_cache()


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

def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _n(value):
    return _num(value) or 0.0


def _pct(part, whole, places=1):
    return round(part / whole * 100, places) if whole else None


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _iso(value):
    day = _day(value)
    return day.isoformat() if day else None


def _count(v):
    return f"{int(round(v)):,}"


def inr_short(value):
    """Money in Indian units for a sentence: 'INR 54.77 Cr', 'INR 71.9 L', 'INR 52,300' ('-' when unknown)."""
    value = _num(value)
    if value is None:
        return "-"
    sign, value = ("-" if value < 0 else ""), abs(value)
    if value >= 1e7:
        return f"INR {sign}{value / 1e7:,.2f} Cr"
    if value >= 1e5:
        return f"INR {sign}{value / 1e5:,.1f} L"
    return f"INR {sign}{value:,.0f}"


def fmt(value, unit):
    """A KPI value as shown."""
    if value is None:
        return NO_DATA
    if unit == "inr":
        return inr_short(value)
    if unit == "pct":
        return f"{value:.1f} %"
    if unit == "days":
        return f"{value:.1f} days"
    if unit == "hours":
        return f"{value:.1f} h"
    if unit == "qty":
        return f"{value:,.0f}" if abs(value - round(value)) < 0.05 else f"{value:,.1f}"
    return _count(value)


def missing(reason, fields=()):
    return {"reason": reason, "fields": list(fields)}


def kpi(key, label, value, unit, basis, sub=None, target=None, miss=None):
    if value is None:
        return {"key": key, "label": label, "value": None, "unit": unit, "basis": "missing",
                "text": NOT_CONNECTED if miss and miss.get("connected") is False else NO_DATA, "sub": sub,
                "target": target, "missing": {k: v for k, v in (miss or missing("No records in this scope.")).items()
                                              if k != "connected"}}
    return {"key": key, "label": label, "value": round(value, 2), "unit": unit, "basis": basis,
            "text": fmt(value, unit), "sub": sub, "target": target, "missing": None}


def _gap(reason, fields, connected=True):
    return {"reason": reason, "fields": list(fields), "connected": connected}


def statement(text, basis, record_ids=()):
    return {"text": text, "basis": basis, "record_ids": list(dict.fromkeys(record_ids))[:10]}


def _rows(f, name):
    return f.get(name) or []


def _sum(rows, field, keep=None):
    return sum(_n(r.get(field)) for r in rows if keep is None or keep(r))


def _by_month(rows, keep=None):
    out = {}
    for r in rows:
        if r.get("month") and (keep is None or keep(r)):
            out.setdefault(str(r["month"])[:7], []).append(r)
    return out


def _month_add(day, months):
    total = day.year * 12 + day.month - 1 + months
    return datetime.date(total // 12, total % 12 + 1, 1)


def _months(sc, f):
    end = sc.get("to") or f["as_of"]
    end = min(end, f["as_of"]) if f.get("as_of") else end
    first = _month_add(end.replace(day=1), -(TREND_MONTHS - 1))
    months = [_month_add(first, i).strftime("%Y-%m") for i in range(TREND_MONTHS)]
    if sc.get("from"):
        months = [m for m in months if m >= sc["from"].strftime("%Y-%m")]
    return months


def _trend(months, groups, value, basis, unit):
    points = [{"period": m, "value": (round(v, 2) if (v := value(groups.get(m, []))) is not None else None)}
              for m in months]
    if not any(p["value"] is not None for p in points):
        return None
    return {"kind": "trend", "basis": basis, "unit": unit, "points": points}


def _ratio(num_field, den_field, keep=None, scale=100.0, base=MIN_BASE):
    def value(rows):
        den = _sum(rows, den_field, keep)
        return _sum(rows, num_field, keep) / den * scale if den >= base else None
    return value


def _alert(level, text, rule, basis, value=None, unit=None, short=None):
    """An alert of a stage. 22-Dec (additive, the Simple view's card): value / unit = the number that sets the status (the
    reason, e.g. 12 open lines past their date - not the stage's head KPI), short = that number's words (<= 6 words)."""
    return {"level": level, "text": text, "rule": rule, "basis": basis,
            "value": round(value, 2) if isinstance(value, (int, float)) else None, "unit": unit, "short": short}


def _target_alert(value, target, base_n, higher_better, label, basis, unit="%", short=None):
    """watch / act when a value misses its target on at least MIN_BASE records."""
    if value is None or base_n < MIN_BASE:
        return None
    gap = (target - value) if higher_better else (value - target)
    if gap <= 0:
        return None
    level = "act" if gap >= (10.0 if higher_better else target) else "watch"
    sign = "below" if higher_better else "above"
    return _alert(level, f"{label} {value:.1f}{unit} - {sign} the {target:g}{unit} target",
                  f"{label} {'<' if higher_better else '>'} {target:g}{unit} on at least {MIN_BASE} records", basis,
                  value, "pct", short or f"{label}, target {target:g} %")


def _part(key, tables):
    return {"key": key, "kpis": [], "visual": None, "alert": None, "chart": None, "statements": None,
            "notes": [RULE_NOTES[key]] if key in RULE_NOTES else [], "gaps": [], "tables": list(tables),
            "signals": [], "evidence": [], "status_text": "", "ids": {}}


def _no_data(part, label, unit, reason, fields, connected=True, title=None):
    gap = _gap(reason, fields, connected)
    part["kpis"] = [kpi(part["key"], label, None, unit, "missing", miss=gap)]
    part["chart"] = {"type": "missing", "title": title or label, "basis": "missing", "missing": missing(reason, fields)}
    part["statements"] = {"have": statement(reason, "missing"), "see": statement(NO_DATA + ".", "missing"),
                          "next": statement("Connect or generate the missing records: " + ", ".join(fields) + ".",
                                            "missing")}
    part["status_text"] = NOT_CONNECTED if not connected else "No records"
    return part


def _reason(f, table, what, sc):
    if table not in f["tables"]:
        return f"The {what} records ({table}) are not in the warehouse.", False
    return f"No {what} records for {sc['words']}.", True


def _signal(kind, stage, severity, headline, text, basis, impact_value=None, impact_unit="inr", impact_text=None,
            evidence=(), record_ids=(), action="", why=""):
    return {"kind": kind, "stage": stage, "headline": headline[:90], "text": text, "basis": basis,
            "severity": severity, "impact": {"value": round(impact_value, 2) if impact_value is not None else None,
                                             "unit": impact_unit, "text": impact_text or (
                                                 fmt(impact_value, impact_unit) if impact_value is not None else
                                                 "Not valued")},
            "evidence": list(evidence), "record_ids": list(record_ids)[:10], "action": action, "why": why}


def _evidence(key, label, value, unit, basis, stage):
    return {"key": key, "label": label, "value": round(value, 2) if value is not None else None, "unit": unit,
            "text": fmt(value, unit), "basis": basis, "stage": stage}


def _bars(title, unit, basis, categories, series, stacked=False, horizontal=False):
    return {"type": "bars", "title": title, "unit": unit, "basis": basis, "categories": list(categories),
            "series": series, "horizontal": horizontal, "stacked": stacked}


# ---------------------------------------------------------------------------------------------- the scope

def _date(value, name):
    text = (value or "").strip()
    if not text:
        return None
    if not DATE.fullmatch(text):
        raise BadRequest(BAD_DATE.format(name=name))
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise BadRequest(BAD_DATE.format(name=name)) from None


def _record(value, name):
    text = (value or "").strip()
    if text and not TEXT_ID.fullmatch(text):
        raise BadRequest(BAD_RECORD.format(name=name))
    return text


def parse_scope(params):
    """The scope of a request: {"level", "keys", "from", "to", "product", "line", "order_no", "serial", "lot",
    "words", "title", "params"}."""
    get = (lambda k: params.get(k, "") or "")
    product, line, so, fy = get("product"), get("line"), get("so"), get("fy")
    start, end = _date(get("from"), "from"), _date(get("to"), "to")
    if start and end and start > end:
        raise BadRequest(BAD_RANGE)
    order_no, serial, lot = _record(get("order_no"), "order_no"), _record(get("serial"), "serial"), \
        _record(get("lot"), "lot")
    if fy.strip() and not so.strip():
        raise BadRequest(ONE_SCOPE_FY)
    sc = {"level": "all", "keys": {}, "from": start, "to": end, "product": None, "line": None,
          "order_no": order_no or None, "serial": serial or None, "lot": lot or None}
    if product.strip() or line.strip() or so.strip():
        found = lifecycle._scope(product, line, so, fy)
        p, ln = found["product"], found["line"]
        sc["product"] = {"code": p["product_code"], "description": p.get("description") or "",
                         "category": p.get("category"), "id": int(_n(p["product_id"]))}
        sc["keys"] = {"code": p["product_code"], "pid": int(_n(p["product_id"]))}
        sc["level"] = "product"
        if ln is not None:
            sc["line"] = lifecycle._line_json(ln)
            sc["level"] = "order"
            sc["keys"].update(lid=int(_n(ln["sales_order_line_id"])), so=int(_n(ln["so_number"])),
                              so_date=_day(ln.get("order_date")), customer=ln.get("customer_code"))
    sc["words"] = _words(sc)
    sc["title"] = _title(sc)
    sc["params"] = _params(sc)
    return sc


def _words(sc):
    if sc["level"] == "order":
        ln = sc["line"]
        text = f"sales order {ln['so_number']} (FY {ln['fy']}) line {ln['line_id']}"
    elif sc["level"] == "product":
        text = f"product {sc['product']['code']}"
    else:
        text = "all products"
    if sc["from"] or sc["to"]:
        text += f" ({_iso(sc['from']) or 'start'} to {_iso(sc['to']) or 'today'})"
    return text


def _title(sc):
    if sc["level"] == "all":
        head = "All products"
    else:
        head = f"{sc['product']['code']} {sc['product']['description']}".strip()
        if sc["level"] == "order":
            ln = sc["line"]
            head = f"Sales order {ln['so_number']} (FY {ln['fy']}), line {ln['line_id']} - {head}"
    if sc["from"] or sc["to"]:
        head += f", {_iso(sc['from']) or 'start'} to {_iso(sc['to']) or 'today'}"
    return head


def _params(sc, **extra):
    out = {}
    if sc["level"] == "order":
        out["line"] = str(sc["line"]["line_id"])
    elif sc["level"] == "product":
        out["product"] = sc["product"]["code"]
    for k in ("from", "to"):
        if sc.get(k):
            out[k] = sc[k].isoformat()
    for k in ("order_no", "serial", "lot"):
        if sc.get(k):
            out[k] = sc[k]
    out.update({k: v for k, v in extra.items() if v not in (None, "")})
    return out


def _scope_reply(sc):
    return {"level": _drill_level(sc), "title": sc["title"],
            "product": {k: sc["product"][k] for k in ("code", "description", "category")} if sc["product"] else None,
            "order": sc["line"], "order_no": sc["order_no"], "serial": sc["serial"], "lot": sc["lot"],
            "from": _iso(sc["from"]), "to": _iso(sc["to"]), "params": dict(sc["params"])}


def _drill_level(sc):
    if sc.get("lot"):
        return "lot"
    if sc.get("serial"):
        return "serial"
    if sc.get("order_no"):
        return "production_order"
    return sc["level"]


def _key(sc):
    return (sc["level"], tuple(sorted((k, str(v)) for k, v in sc["keys"].items())), str(sc["from"]), str(sc["to"]))


# ---------------------------------------------------------------------------------------------- the reads

PLAN_LATER = "The material plan is still being worked out."


def _plan():
    """The material plan (plant-wide, ML demand forecast x BOM) or None with the reason."""
    try:
        with _plan_lock:        # one at a time: a second request waits and gets the kept plan
            reply = materials.overview("expected")
    except materials.Unavailable:
        return None, "The material plan can't be read right now."
    except Exception:
        log.exception("Lifecycle v2: the material plan failed")
        return None, "The material plan can't be read right now."
    if not reply.get("ready"):
        return None, "The material plan is not ready (no ML demand forecast or BOM)."
    return reply, None


def _gather(sc, wait=True):
    """(facts, plan, plan_reason) - the scoped records and the material plan, read side by side. wait False: without
    the plan when it is not kept (plan_reason PLAN_LATER)."""
    if not wait and not materials.kept("expected"):
        return q.read(sc), None, PLAN_LATER

    def plan_part():
        try:
            return _plan()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="lifecycle-v2") as pool:
        plan_future = pool.submit(plan_part)
        facts = q.read(sc)
        plan, plan_reason = plan_future.result()
    return facts, plan, plan_reason


def _own(sc):
    """One product or order line in scope: no plant-wide number may show."""
    return sc["level"] != "all"


def _plan_items(plan, f, sc):
    """The plan's components - of the product's own bill of materials when a product or order line is in scope."""
    items = (plan or {}).get("items", [])
    if not _own(sc):
        return items
    codes = {r["code"] for r in _rows(f, "parts")}
    return [i for i in items if i["item_code"] in codes]


# ---------------------------------------------------------------------------------------------- the stages

def _rfq(f, sc, ctx):
    part = _part("rfq", ["sim_rfqs"])
    part["gaps"].append(_gap("Real RFQ and accepted-quotation records are not connected; this stage shows simulated "
                             "enquiries.", RFQ_FIELDS, connected=False))
    rows = _rows(f, "rfq_m")
    if not rows:
        reason, connected = _reason(f, "sim_rfqs", "RFQ", sc)
        return _no_data(part, "Win rate", "pct", reason, RFQ_FIELDS if not connected else ["RFQ lines"], connected)
    total = _sum(rows, "n")
    by = {}
    for r in rows:
        by[r.get("status")] = by.get(r.get("status"), 0) + _n(r.get("n"))
    won, lost, open_n, noquote = (by.get(k, 0) for k in ("Won", "Lost", "Open", "No quote"))
    decided = total - open_n
    win = _pct(won, decided) if decided else None
    value = _sum(rows, "value")
    age = _sum(rows, "open_age") / open_n if open_n else None
    part["kpis"] = [
        kpi("win_rate", "Win rate", win, "pct", "simulated", f"{_count(won)} won of {_count(decided)} decided lines",
            TARGETS["win_rate"], missing("No decided RFQ lines yet.")),
        kpi("quoted_value", "Quoted value", value, "inr", "simulated", f"{_count(total)} RFQ lines"),
        kpi("open_rfqs", "Open RFQ lines", open_n, "count", "simulated",
            f"average age {age:.0f} days" if age is not None else "none open")]
    months = ctx["months"]
    groups = _by_month(rows)
    part["visual"] = _trend(months, groups, _ratio_status("Won", exclude="Open"), "simulated", "pct")
    part["alert"] = _target_alert(win, TARGETS["win_rate"], decided, True, "Win rate", "simulated")
    part["chart"] = _bars("RFQ lines per month by result", "count", "simulated", months, [
        {"name": s, "basis": "simulated", "values": [_sum(groups.get(m, []), "n", lambda r, s=s: r.get("status") == s)
                                                     for m in months]} for s in ("Won", "Lost", "Open", "No quote")],
        stacked=True)
    reasons = {}
    for r in rows:
        if r.get("status") == "Lost" and r.get("reason"):
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + _n(r.get("n"))
    top = max(reasons.items(), key=lambda kv: (kv[1], kv[0])) if reasons else None
    open_ids = [f"rfq:{r['rfq_no']}" for r in _rows(f, "rfq_open")]
    ids = [f"rfq:{r['rfq_no']}" for r in _rows(f, "rfq_ids")]
    part["ids"] = {"rfq": [r["rfq_no"] for r in _rows(f, "rfq_ids")]}
    see = (f"'{top[0]}' is the top lost reason: {_count(top[1])} of {_count(lost)} lost lines "
           f"({_pct(top[1], lost):.0f} %)." if top else "No RFQ line was lost in this scope.")
    oldest = _rows(f, "rfq_open")[:1]
    nxt = (f"Follow up the {_count(open_n)} open RFQ lines, oldest first ({oldest[0]['rfq_no']}, asked "
           f"{_iso(oldest[0]['enquiry_date'])})." if oldest else
           f"Review the lost reason '{top[0]}' before the next quotes." if top else "Keep quoting; no open RFQ lines.")
    part["statements"] = {
        "have": statement(f"{_count(total)} RFQ lines with {inr_short(value)} quoted: {_count(won)} won, "
                          f"{_count(lost)} lost, {_count(open_n)} open, {_count(noquote)} not quoted.", "simulated",
                          ids),
        "see": statement(see, "simulated"), "next": statement(nxt, "simulated", open_ids)}
    part["status_text"] = f"{_count(open_n)} open RFQ lines" if open_n else f"{_count(won)} won"
    if part["alert"]:
        part["signals"].append(_signal(
            "commercial", "rfq", "watch", f"Win rate {win:.1f} % is below the {TARGETS['win_rate']:g} % target",
            part["alert"]["text"] + (f"; top lost reason '{top[0]}'." if top else "."), "simulated",
            _sum(rows, "value", lambda r: r.get("status") == "Open"), action="Follow up the open RFQs and the top lost "
                                                                           "reason", why=see, record_ids=open_ids))
    return part


def _ratio_status(status, exclude=None):
    def value(rows):
        den = sum(_n(r.get("n")) for r in rows if r.get("status") != exclude)
        num = sum(_n(r.get("n")) for r in rows if r.get("status") == status)
        return num / den * 100 if den >= MIN_BASE else None
    return value


def _costing(f, sc, ctx):
    part = _part("costing", ["sim_rfqs", "sim_production_orders"])
    rows = _rows(f, "rfq_m")
    cost_n, margin_n = _sum(rows, "cost_n"), _sum(rows, "margin_n")
    if not cost_n:
        reason, connected = _reason(f, "sim_rfqs", "quote cost estimate", sc)
        return _no_data(part, "Quoted margin", "pct", reason, ["estimated unit cost of a quote"], connected)
    margin = _sum(rows, "margin_sum") / margin_n if margin_n else None
    cost = _sum(rows, "cost_sum") / cost_n
    price = _sum(rows, "price_sum") / cost_n if cost_n else None
    assumed = _sum(rows, "assumed")
    part["kpis"] = [
        kpi("quoted_margin", "Quoted margin", margin, "pct", "estimated", f"average of {_count(margin_n)} quotes",
            TARGETS["margin"]),
        kpi("unit_cost", "Estimated unit cost", cost, "inr", "estimated",
            f"average quoted price {inr_short(price)}" if price else None),
        kpi("assumed_share", "Costs assumed from a category margin", _pct(assumed, cost_n), "pct", "estimated",
            f"{_count(assumed)} of {_count(cost_n)} quotes - assumptions, not supplier quotations")]
    months = ctx["months"]
    groups = _by_month(rows)
    part["visual"] = _trend(months, groups, lambda rs: (_sum(rs, "margin_sum") / _sum(rs, "margin_n")
                                                         if _sum(rs, "margin_n") >= MIN_BASE else None),
                            "estimated", "pct")
    if margin is not None and margin_n >= MIN_BASE and margin < TARGETS["margin"]:
        part["alert"] = _alert("watch", f"Quoted margin {margin:.1f} % - below {TARGETS['margin']:g} %",
                               f"average quoted margin < {TARGETS['margin']:g} % on at least {MIN_BASE} quotes",
                               "estimated", margin, "pct", f"Quoted margin, target {TARGETS['margin']:g} %")
    orders = [r for r in _rows(f, "orders_m") if r.get("level") == q.FINISHED]
    good = _sum(orders, "good")
    gap_fields = ["machining vs labour split", "outside processing cost", "quality cost", "freight cost"]
    if good:
        mat, op = _sum(orders, "act_mat") / good, _sum(orders, "act_op") / good
        scrap = _sum(orders, "scrap_cost") / good
        total = mat + op
        # 19-Dec (from the removed Analytics cost card): the planned cost of the same finished-product orders
        plan = (_sum(orders, "plan_mat") + _sum(orders, "plan_op")) / good
        part["chart"] = {"type": "composition", "title": "Cost per finished unit (production-order records) and the "
                                                         "average quoted price", "unit": "inr", "basis": "simulated",
                         "parts": [{"label": "Material incl. made parts", "value": round(mat - scrap, 2),
                                    "basis": "simulated"},
                                   {"label": "Scrapped material", "value": round(scrap, 2), "basis": "simulated"},
                                   {"label": "Final operations", "value": round(op, 2), "basis": "simulated"}],
                         "total": round(total, 2), "price": round(price, 2) if price else None,
                         "margin_pct": round((price - total) / price * 100, 1) if price else None,
                         "plan_total": round(plan, 2) if plan > 0 else None,
                         "vs_plan_pct": round((total - plan) / plan * 100, 1) if plan > 0 else None,
                         "missing": missing("Not split in the records.", gap_fields)}
    else:
        part["chart"] = {"type": "missing", "title": "Cost composition", "basis": "missing",
                         "missing": missing(f"No production-order costs for {sc['words']}.",
                                            ["production-order cost per unit"] + gap_fields)}
    part["statements"] = {
        "have": statement(f"{_count(cost_n)} quotes carry an estimated unit cost (average {inr_short(cost)}).",
                          "estimated"),
        "see": statement(f"Average quoted margin {fmt(margin, 'pct')}; {_count(assumed)} of {_count(cost_n)} costs are "
                         "assumed from a category margin, not costed.", "estimated"),
        "next": statement("Re-cost the quotes with an assumed cost in the Cost Estimator before the next quote "
                          "round." if assumed else "Compare the quoted margin with the cost per finished unit before "
                          "the next quote round.", "estimated")}
    part["status_text"] = f"margin {fmt(margin, 'pct')}"
    return part


def _order(f, sc, ctx):
    part = _part("order", ["fact_sales_order_lines", "fact_invoice_lines", "ml_demand_forecast"])
    rows = _rows(f, "so_m")
    recon = _rows(f, "recon_m")
    if not rows:
        reason, connected = _reason(f, "fact_sales_order_lines", "real sales order", sc)
        return _no_data(part, "Invoiced share", "pct", reason, ["sales order lines"], connected)
    live = [r for r in rows if r.get("status") != "Canceled"]
    lines, qty, value = _sum(live, "n"), _sum(live, "qty"), _sum(live, "value")
    ordered, remaining = _sum(recon, "ordered"), _sum(recon, "remaining")
    invoiced = max(ordered - remaining, 0.0)
    share = _pct(invoiced, ordered) if ordered else None
    past_due, past_value = _sum(rows, "past_due"), _sum(rows, "past_due_value")
    part["kpis"] = [
        kpi("invoiced_share", "Ordered quantity invoiced", share, "pct", "real",
            f"{fmt(invoiced, 'qty')} of {fmt(ordered, 'qty')} units"),
        kpi("ordered", "Ordered", qty, "qty", "real", f"{_count(lines)} lines, {inr_short(value)} before GST"),
        kpi("remaining", "Still to invoice", remaining if recon else None, "qty", "real",
            f"{_count(past_due)} open lines past their promised date" if past_due else "no open line past its date")]
    part["visual"] = {"kind": "progress", "basis": "real", "unit": "qty", "done": round(invoiced, 2),
                      "total": round(ordered, 2), "label": "ordered -> invoiced"} if ordered else None
    if past_due >= MIN_BASE:
        part["alert"] = _alert("act" if past_due >= 10 else "watch",
                               f"{_count(past_due)} open order lines are past their promised date",
                               f"open lines with a promised date before {_iso(f['as_of'])} >= {MIN_BASE}", "real",
                               past_due, "count", "Open lines past promised date")
    months = ctx["months"]
    groups = _by_month(live)
    demand = _rows(f, "demand")
    fc_months = [str(d["month_start"])[:7] for d in demand]
    cats = months + [m for m in fc_months if m not in months]
    hist = [round(_sum(groups.get(m, []), "qty"), 2) if m in months else None for m in cats]
    fc = {str(d["month_start"])[:7]: d for d in demand}
    part["chart"] = {"type": "trend", "title": "Ordered units per month (real) and the demand forecast (ML)",
                     "unit": "qty", "basis": "real", "categories": cats,
                     "series": [{"name": "Ordered units", "basis": "real", "values": hist, "dashed": False}]
                     + ([{"name": "Forecast units", "basis": "predicted", "dashed": True,
                          "values": [round(_n(fc[m]["units"]), 1) if m in fc else None for m in cats]}]
                        if demand else []),
                     "band": {"name": "80 % range", "low": [round(_n(fc[m]["low"]), 1) if m in fc else None
                                                           for m in cats],
                              "high": [round(_n(fc[m]["high"]), 1) if m in fc else None for m in cats]}
                     if demand else None}
    late = _rows(f, "so_late")
    late_ids = [f"so_line:{int(_n(r['sales_order_line_id']))}" for r in late]
    see = (f"{_count(past_due)} open lines worth {inr_short(past_value)} are past their promised date."
           if past_due else f"{fmt(remaining, 'qty')} units are still to invoice; no open line is past its date.")
    nxt = (f"Confirm new dates for the open lines past their promised date, largest first (SO "
           f"{int(_n(late[0]['so_number']))}, {inr_short(late[0]['total_amount'])})." if late else
           "Keep invoicing the open lines; check the forecast before confirming new dates.")
    part["statements"] = {
        "have": statement(f"{_count(lines)} real order lines: {fmt(qty, 'qty')} units worth {inr_short(value)} "
                          "(before GST).", "real"),
        "see": statement(see, "real", late_ids), "next": statement(nxt, "real", late_ids)}
    part["status_text"] = f"{fmt(share, 'pct')} invoiced"
    part["evidence"].append(_evidence("orders", "Real order lines", lines, "count", "real", "order"))
    part["ids"] = {"so_line": [int(_n(r["sales_order_line_id"])) for r in late]}
    if past_due >= MIN_BASE:
        part["signals"].append(_signal(
            "delivery", "order", "act" if past_due >= 10 else "watch",
            f"{_count(past_due)} open order lines are past their promised date",
            see, "real", past_value, record_ids=late_ids,
            action="Confirm new dates for the late open order lines, largest first", why=see,
            evidence=[_evidence("past_due", "Open lines past promised date", past_due, "count", "real", "order")]))
    return part


def _vendor_overdue(f):
    """' N outside-processing orders are past ...' (plant-wide, at the data end) or '' without those records."""
    held = f.get("osp")
    if not held:
        return ""
    end = _iso(f.get("as_of"))
    late = [r for r in held if r.get("due") and end and str(r["due"])[:10] < end]
    if not late:
        return f" No outside-processing order is past its return date ({_count(_sum(held, 'n'))} at the vendors, " \
               "plant-wide)."
    return (f" {_count(_sum(late, 'n'))} of {_count(_sum(held, 'n'))} outside-processing orders are past their expected "
            f"return date ({inr_short(_sum(late, 'value'))} of material held at the vendors, plant-wide).")


def _procurement(f, sc, ctx):
    part = _part("procurement", ["sim_purchase_order_lines", "sim_goods_receipts", "sim_order_requirements",
                                 "ml_reorder_plan", "sim_outside_process_orders"])
    rows = _rows(f, "po_m")
    plan = ctx["plan"]
    own = _own(sc)
    items = _plan_items(plan, f, sc)
    short = [i for i in items if i.get("status") == "Shortage"]
    overdue = [i for i in short if i.get("order_overdue")]
    components = len(items)
    if not rows:
        reason, connected = _reason(f, "sim_purchase_order_lines", "purchase order", sc)
        _no_data(part, "Accepted at receipt", "pct", reason, ["purchase orders", "goods receipts"], connected)
    else:
        ordered_v, received_v = _sum(rows, "ordered_value"), _sum(rows, "received_value")
        accepted_v, rejected_v = _sum(rows, "accepted_value"), _sum(rows, "rejected_value")
        lines, received_l, on_time = _sum(rows, "n_lines"), _sum(rows, "received_lines"), _sum(rows, "on_time")
        accepted = _pct(accepted_v, received_v) if received_v else None
        part["kpis"] = [
            kpi("accepted", "Accepted at receipt", accepted, "pct", "simulated",
                f"{inr_short(rejected_v)} rejected of {inr_short(received_v)} received"),
            kpi("received_on_time", "Received by the due date", _pct(on_time, received_l), "pct", "simulated",
                f"{_count(on_time)} of {_count(received_l)} received lines")]
        reqs = (_rows(f, "reqs") or [{}])[0]
        required = _num(reqs.get("required_value"))
        part["chart"] = {"type": "funnel", "title": "Material flow (INR): required -> ordered -> received -> accepted",
                         "unit": "inr", "basis": "simulated", "steps": [
                             {"key": "required", "label": "Required (orders x standard cost)",
                              "value": round(required, 2) if required else None, "basis": "simulated"},
                             {"key": "ordered", "label": "Ordered (PO value)", "value": round(ordered_v, 2),
                              "basis": "simulated"},
                             {"key": "received", "label": "Received", "value": round(received_v, 2),
                              "basis": "simulated"},
                             {"key": "accepted", "label": "Accepted", "value": round(accepted_v, 2),
                              "basis": "simulated"}],
                         "losses": [{"after": "received", "label": "Rejected", "value": round(rejected_v, 2),
                                     "basis": "simulated"},
                                    {"after": "ordered", "label": "Not received yet",
                                     "value": round(max(ordered_v - received_v, 0), 2), "basis": "simulated"}],
                         "note": ("Each lot counts with the share issued to this product's orders." if own else
                                  "A lot can serve several products, so ordered can differ from required.")}
        groups = _by_month(rows)
        part["visual"] = _trend(ctx["months"], groups, lambda rs: (_pct(_sum(rs, "accepted_value"),
                                                                         _sum(rs, "received_value"))
                                                                    if _sum(rs, "received_lines") >= MIN_BASE else None),
                                "simulated", "pct")
        rejection = _pct(rejected_v, received_v)
        if rejection is not None and received_l >= MIN_BASE and rejection > TARGETS["rejection"]:
            part["alert"] = _alert("watch", f"{rejection:.1f} % of the received value was rejected",
                                   f"rejected value > {TARGETS['rejection']:g} % of received", "simulated",
                                   rejection, "pct", "Of the received value rejected")
        top = (_rows(f, "po_items") or [None])[0]
        # 19-Dec (from the removed Analytics procurement card): the recorded lead time (PO date -> first receipt) and
        # the outside-processing orders past their expected return date (plant-wide) - descriptive, no prediction
        lead = _sum(rows, "lead_days") / received_l if received_l and any(
            r.get("lead_days") is not None for r in rows) else None
        part["statements"] = {
            "have": statement(f"{_count(lines)} purchase order lines worth {inr_short(ordered_v)}; "
                              f"{_count(received_l)} received" + (f", on average {lead:.1f} days after the order date."
                                                                  if lead is not None else "."), "simulated"),
            "see": statement(f"{inr_short(rejected_v)} rejected at receipt" + (
                f", most on {top['item_code']} ({plain(top.get('name') or '')})." if top else ".")
                + _vendor_overdue(f), "simulated", [f"item:{top['item_code']}"] if top else []),
            "next": statement(f"Review the rejected receipts of {top['item_code']} with its supplier." if top else
                              "No rejected receipt to follow up.", "simulated",
                              [f"item:{top['item_code']}"] if top else [])}
        part["status_text"] = f"{fmt(accepted, 'pct')} accepted"
        part["ids"] = {"item": [r["item_code"] for r in _rows(f, "po_items")]}
    # the plan's shortages (predicted; plant-wide, or the product's own parts): KPI 3, the alert and the signal
    if plan and own and components:
        _own_shortages(part, short, overdue, components)
    elif plan and not own:
        value = sum(_n(o.get("value_inr")) for i in overdue for o in i.get("orders") or [] if o.get("overdue"))
        part["kpis"].append(kpi("plan_shortages", "Components short in the plan", len(short), "count", "predicted",
                                f"{len(overdue)} with the order-by date passed; plant-wide plan of "
                                f"{_count(components)} components"))
        if overdue:
            first = sorted(overdue, key=lambda i: (str(i.get("order_by_date") or ""), i["item_code"]))[0]
            ids = [f"item:{i['item_code']}" for i in overdue[:10]]
            part["alert"] = _alert("act", f"{len(overdue)} components short with the order-by date passed",
                                   "material plan: shortage and order-by date before today", "predicted",
                                   len(overdue), "count", "Components short, order date passed")
            text = (f"{len(overdue)} components are short in the plant-wide material plan and their order-by date has "
                    f"passed; {first['item_code']} first (order by {first.get('order_by_date')}).")
            part["signals"].append(_signal(
                "shortage", "procurement", "act", f"{len(overdue)} components short in the plan - order-by date passed",
                text,
                "predicted", value, record_ids=ids, action=f"Expedite {first['item_code']} and the other overdue "
                                                           "shortage orders", why=text,
                evidence=[_evidence("short", "Components short", len(short), "count", "predicted", "procurement"),
                          _evidence("overdue_value", "Value of the overdue plan orders", value, "inr", "predicted",
                                    "procurement")]))
            if part["statements"] and part["statements"]["next"]["basis"] != "missing":
                part["statements"]["next"] = statement(f"Expedite {first['item_code']} (order by "
                                                       f"{first.get('order_by_date')}, need by "
                                                       f"{first.get('need_by_date')}) and the other "
                                                       f"{len(overdue) - 1} overdue shortage orders.", "predicted", ids)
            part["ids"]["short"] = [i["item_code"] for i in overdue[:10]]
        part["evidence"].append(_evidence("plan", "Components in the material plan", components, "count", "predicted",
                                          "procurement"))
    else:
        part["kpis"].append(kpi("plan_shortages", "Components short in the plan", None, "count", "missing",
                                miss=missing(ctx["plan_reason"] or ("No part of this product is in the material plan."
                                                                    if own and plan else "No material plan."),
                                             ["material plan"])))
    part["kpis"] = part["kpis"][:MAX_KPIS]
    return part


def _own_shortages(part, short, overdue, components):
    """Procurement of one product: its own parts that are short in the material plan. No INR: a suggested order covers
    every product that uses the part."""
    part["kpis"].append(kpi("plan_shortages", "Parts short in the plan", len(short), "count", "predicted",
                            f"{len(overdue)} with the order-by date passed; of this product's {components} parts "
                            "(the plan counts every product's need of a shared part)"))
    part["evidence"].append(_evidence("plan", "This product's parts in the material plan", components, "count",
                                      "predicted", "procurement"))
    if not overdue:
        return
    first = sorted(overdue, key=lambda i: (str(i.get("order_by_date") or ""), i["item_code"]))[0]
    ids = [f"item:{i['item_code']}" for i in overdue[:10]]
    head = f"{len(overdue)} of this product's parts short - order-by date passed"
    text = (f"{len(short)} of this product's {components} parts are short in the material plan; for {len(overdue)} the "
            f"order-by date has passed, {first['item_code']} first (order by {first.get('order_by_date')}).")
    part["alert"] = _alert("act", head, "material plan, this product's parts: shortage and order-by date before today",
                           "predicted", len(overdue), "count", "Parts short, order date passed")
    action = f"Expedite {first['item_code']}" + (" and this product's other overdue parts" if len(overdue) > 1 else "")
    part["signals"].append(_signal("shortage", "procurement", "act", head, text, "predicted", record_ids=ids,
                                   action=action, why=text, evidence=[_evidence(
                                       "short", "Parts short", len(short), "count", "predicted", "procurement")]))
    if part["statements"] and part["statements"]["next"]["basis"] != "missing":
        part["statements"]["next"] = statement(f"{action} (order by {first.get('order_by_date')}, need by "
                                               f"{first.get('need_by_date')}).", "predicted", ids)
    part["ids"]["short"] = [i["item_code"] for i in overdue[:10]]


def _material_ready(plan, f, sc, ctx):
    """The "Material ready" KPI of the plan's components (the product's own parts for one product)."""
    items = _plan_items(plan, f, sc)
    if not items:
        return kpi("material_ready", "Material ready (plan)", None, "pct", "missing",
                   miss=missing(ctx["plan_reason"] or ("No part of this product is in the material plan."
                                                       if _own(sc) and plan else "No material plan."),
                                ["material plan"]))
    ok = sum(1 for i in items if i.get("status") not in ("Shortage", "Input missing"))
    return kpi("material_ready", "Material ready (plan)", _pct(ok, len(items)), "pct", "predicted",
               f"{_count(ok)} of {f'this product{chr(39)}s ' if _own(sc) else ''}{_count(len(items))} components "
               "without a shortage")


def _own_planning(part, fin, f, sc, ctx):
    """Planning of one product: its own finished-product orders against their planned date and its parts. The
    work-centre hours are every product's load, so they are not shown here."""
    if fin:
        judged, on_time = _sum(fin, "judged"), _sum(fin, "on_time")
        late, on_plan = judged - on_time, _pct(on_time, judged)
        part["kpis"].append(kpi("planned_orders", "Finished-product orders", _sum(fin, "orders"), "count", "simulated",
                                f"{_count(late)} finished after the planned date"))
        groups = _by_month(fin)
        part["chart"] = _bars("Orders per month: finished by the planned date or later", "count", "simulated",
                              ctx["months"],
                              [{"name": "By the planned date", "basis": "simulated",
                                "values": [_sum(groups.get(m, []), "on_time") for m in ctx["months"]]},
                               {"name": "Later", "basis": "simulated",
                                "values": [_sum(groups.get(m, []), "judged") - _sum(groups.get(m, []), "on_time")
                                           for m in ctx["months"]]}], stacked=True)
        alert = _target_alert(on_plan, TARGETS["on_time"], judged, True, "Finished by the planned date", "simulated",
                              short=f"On plan, target {TARGETS['on_time']:g} %")
        if alert:
            alert["level"] = "watch"
            part["alert"] = alert
        worst = _rows(f, "late_orders")
        ids = [f"order:{r['order_no']}" for r in worst]
        part["ids"] = {"order": [r["order_no"] for r in worst]}
        part["statements"]["see"] = statement(f"{_count(late)} orders finished after the planned date." if late else
                                              "No order finished after its planned date.", "simulated", ids)
        if worst:
            part["statements"]["next"] = statement(f"Check the orders that finished latest, {worst[0]['order_no']} "
                                                   "first.", "simulated", ids)
    part["kpis"] = (part["kpis"] + [_material_ready(ctx["plan"], f, sc, ctx)])[:MAX_KPIS]
    return part


def _planning(f, sc, ctx):
    part = _part("planning", ["sim_production_orders", "sim_capacity_plan", "ml_demand_forecast"])
    fin = [r for r in _rows(f, "orders_m") if r.get("level") == q.FINISHED]
    cap = _rows(f, "capacity")
    plan = ctx["plan"]
    if not fin:
        reason, connected = _reason(f, "sim_production_orders", "production order", sc)
        _no_data(part, "Finished by the planned date", "pct", reason, ["production orders"], connected)
    else:
        judged, on_time = _sum(fin, "judged"), _sum(fin, "on_time")
        on_plan = _pct(on_time, judged)
        part["kpis"] = [kpi("on_plan", "Finished by the planned date", on_plan, "pct", "simulated",
                            f"{_count(on_time)} of {_count(judged)} finished-product orders")]
        part["visual"] = _trend(ctx["months"], _by_month(fin), _ratio("on_time", "judged"), "simulated", "pct")
        part["statements"] = {
            "have": statement(f"{_count(_sum(fin, 'orders'))} finished-product orders planned; {_count(on_time)} of "
                              f"{_count(judged)} finished by the planned date.", "simulated"),
            "see": statement(f"{fmt(on_plan, 'pct')} on plan.", "simulated"),
            "next": statement("Keep the plan; no constraint stands out.", "simulated")}
        part["status_text"] = f"{fmt(on_plan, 'pct')} on plan"
    if _own(sc):
        return _own_planning(part, fin, f, sc, ctx)
    last = sorted({str(c["month"]) for c in cap})[-3:] if cap else []
    newest = [c for c in cap if last and str(c["month"]) == last[-1]]
    over = [c for c in cap if str(c["month"]) in last and c.get("over_capacity") == "Y"]
    over_new = sorted((c for c in newest if c.get("over_capacity") == "Y"),
                      key=lambda c: -(_n(c.get("planned")) - _n(c.get("available"))))
    if cap:
        part["kpis"].append(kpi("over_capacity", "Work-centre months over capacity", len(over), "count", "simulated",
                                f"last 3 months ({last[0]} - {last[-1]}), plant-wide"))
        ranked = sorted(newest, key=lambda c: -(_n(c.get("planned")) / _n(c.get("available"))
                                                if _n(c.get("available")) else 0))[:8]
        part["chart"] = _bars(f"Available vs planned hours per work centre, {last[-1]}", "hours", "simulated",
                              [c["wc"] for c in ranked],
                              [{"name": "Available hours", "basis": "simulated",
                                "values": [round(_n(c.get("available")), 1) for c in ranked]},
                               {"name": "Planned load hours", "basis": "simulated",
                                "values": [round(_n(c.get("planned")), 1) for c in ranked]}], horizontal=True)
    else:
        part["kpis"].append(kpi("over_capacity", "Work-centre months over capacity", None, "count", "missing",
                                miss=missing("The capacity plan (sim_capacity_plan) is not in the warehouse.",
                                             ["capacity plan"])))
        if not part["chart"] or part["chart"]["type"] == "missing":
            part["chart"] = {"type": "missing", "title": "Capacity", "basis": "missing",
                             "missing": missing("No capacity plan.", ["capacity plan"])}
    ready = _material_ready(plan, f, sc, ctx)
    readiness = ready["value"]
    part["kpis"] = (part["kpis"] + [ready])[:MAX_KPIS]
    rates = {c["wc"]: _n(c.get("rate")) for c in cap}
    if over_new:
        top = over_new[0]
        hours = _n(top.get("planned")) - _n(top.get("available"))
        util = _pct(_n(top.get("planned")), _n(top.get("available")), 0)
        part["alert"] = _alert("act", f"{len(over_new)} work centres over capacity in {last[-1]}",
                               "planned load hours > available hours in the newest month", "simulated",
                               len(over_new), "count", "Work centres over capacity")
        name = plain(top.get("name") or top["wc"])
        text = f"{top['wc']} ({name}) is planned at {util:.0f} % of its hours in {last[-1]} ({hours:.0f} h over)."
        shortage_share = 100 - readiness if readiness is not None else None
        first = ("capacity" if shortage_share is None or (util or 0) - 100 >= shortage_share else "material")
        fix = (f"Address capacity first: move or split the load of {top['wc']} ({hours:.0f} h over)." if first ==
               "capacity" else f"Address material first: {shortage_share:.0f} % of the plan's components are short.")
        if part["statements"]:
            part["statements"]["see"] = statement(text, "simulated", [f"work_centre:{top['wc']}"])
            part["statements"]["next"] = statement(fix + " (rule: the bigger gap first - capacity over 100 % vs the "
                                                         "share of short components).",
                                                   "simulated" if first == "capacity" else "predicted",
                                                   [f"work_centre:{top['wc']}"])
        part["signals"].append(_signal("bottleneck", "planning", "act", f"{top['wc']} planned at {util:.0f} % of its "
                                                                         f"hours in {last[-1]}", text, "simulated",
                                       hours * rates.get(top["wc"], 0.0) if rates.get(top["wc"]) else None,
                                       action=f"Move or split the load of {top['wc']} ({hours:.0f} h over)",
                                       why=text, record_ids=[f"work_centre:{top['wc']}"],
                                       evidence=[_evidence("over_hours", "Hours over capacity", hours, "hours",
                                                           "simulated", "planning")]))
        part["ids"] = {"work_centre": [c["wc"] for c in over_new]}
    return part


def _production(f, sc, ctx):
    part = _part("production", ["sim_production_orders", "sim_operation_logs", "sim_material_issues", "sim_serials",
                                "sim_nonconformances", "ml_maintenance_scores"])
    orders = _rows(f, "orders_m")
    if not orders:
        reason, connected = _reason(f, "sim_production_orders", "production order", sc)
        return _no_data(part, "First-pass yield", "pct", reason, ["production orders", "operation logs"], connected)
    started, good, rework, scrap = (_sum(orders, k) for k in ("started", "good", "rework", "scrap"))
    fpy = _pct(good - rework, started)
    scrap_pct = _pct(scrap, started, 2)
    lazy = f.get("lazy") or set()
    ops = _rows(f, "ops")
    names = {w["wc"]: plain(w.get("name") or w["wc"]) for w in _rows(f, "wcs")}
    limiting = None
    for g in ops:
        inp = _n(g.get("input"))
        if inp >= MIN_BASE:
            share = (_n(g.get("scrap")) + _n(g.get("rework"))) / inp * 100
            if limiting is None or share > limiting[1]:
                limiting = (g, share)
    part["kpis"] = [
        kpi("first_pass_yield", "First-pass yield", fpy, "pct", "simulated",
            f"{_count(good - rework)} of {_count(started)} units right first time", TARGETS["first_pass_yield"]),
        kpi("scrap", "Scrap", scrap_pct, "pct", "simulated", f"{_count(scrap)} units scrapped", TARGETS["scrap"]),
        kpi("limiting_operation", "Limiting operation", round(limiting[1], 2) if limiting else None, "pct",
            "simulated", (f"{limiting[0]['wc']} {names.get(limiting[0]['wc'], '')}: scrap + rework share of its "
                          "input (simulated operation records)").strip() if limiting else None,
            miss=missing("No operation records in this scope.", ["operation logs"]))]
    groups = _by_month(orders)
    part["visual"] = _trend(ctx["months"], groups, lambda rs: (_pct(_sum(rs, "good") - _sum(rs, "rework"),
                                                                    _sum(rs, "started"))
                                                               if _sum(rs, "started") >= MIN_BASE else None),
                            "simulated", "pct")
    a1 = _target_alert(scrap_pct, TARGETS["scrap"], started, False, "Scrap", "simulated")
    a2 = _target_alert(fpy, TARGETS["first_pass_yield"], started, True, "First-pass yield", "simulated")
    part["alert"] = a1 or a2
    if part["alert"] and a1 and a2 and a2["level"] == "act":
        part["alert"] = a2 if a1["level"] != "act" else a1
    issues = (_rows(f, "issues") or [{}])[0]
    serials = _rows(f, "serials")
    by_status = {r.get("status"): _n(r.get("n")) for r in serials}
    tested = _sum(serials, "passed") + _sum(serials, "failed")
    lower = [r for r in orders if r.get("level") != q.FINISHED]
    fin = [r for r in orders if r.get("level") == q.FINISHED]
    logs = _sum(ops, "logs")
    nodes = [{"key": "lots", "label": "Material lots issued", "value": _num(issues.get("lots")), "unit": "count",
              "basis": "simulated"},
             {"key": "issues", "label": "Material issues", "value": _num(issues.get("issues")), "unit": "count",
              "basis": "simulated"},
             {"key": "operations", "label": "Operations (machining, subassembly)", "value": logs or None,
              "unit": "count", "basis": "simulated"},
             {"key": "assembly", "label": "Final assembly (good units)", "value": _sum(fin, "good"), "unit": "qty",
              "basis": "simulated"},
             {"key": "test", "label": "Tested serials", "value": tested or None, "unit": "count",
              "basis": "simulated"},
             {"key": "serials", "label": "Released serials", "value": by_status.get("Released"), "unit": "count",
              "basis": "simulated"},
             {"key": "scrap", "label": "Scrapped", "value": scrap, "unit": "qty", "basis": "simulated"},
             {"key": "rework", "label": "Reworked", "value": rework, "unit": "qty", "basis": "simulated"},
             {"key": "held", "label": "Held / scrapped serials",
              "value": by_status.get("Held", 0) + by_status.get("Scrapped", 0), "unit": "count",
              "basis": "simulated"}]
    links = [{"from": "lots", "to": "issues", "value": _num(issues.get("issues")), "kind": "good"},
             {"from": "issues", "to": "operations", "value": _sum(lower, "good"), "kind": "good"},
             {"from": "operations", "to": "scrap", "value": _sum(lower, "scrap"), "kind": "scrap"},
             {"from": "operations", "to": "rework", "value": _sum(lower, "rework"), "kind": "rework"},
             {"from": "operations", "to": "assembly", "value": _sum(fin, "good"), "kind": "good"},
             {"from": "assembly", "to": "scrap", "value": _sum(fin, "scrap"), "kind": "scrap"},
             {"from": "assembly", "to": "test", "value": tested or None, "kind": "good"},
             {"from": "test", "to": "serials", "value": by_status.get("Released"), "kind": "good"},
             {"from": "test", "to": "held", "value": by_status.get("Held", 0) + by_status.get("Scrapped", 0),
              "kind": "scrap"}]
    part["chart"] = {"type": "flow", "title": "Raw-material lot -> issue -> operation -> assembly -> test -> serial",
                     "unit": "count", "basis": "simulated", "nodes": nodes,
                     "links": [link for link in links if link["value"]]}
    scrap_ids = [f"order:{r['order_no']}" for r in _rows(f, "scrap_orders")]
    lim_text = (f"the limiting operation is {limiting[0]['wc']} ({names.get(limiting[0]['wc'], limiting[0]['wc'])}): "
                f"{limiting[1]:.1f} % of its input scrapped or reworked" if limiting else
                "the operation records are read in the stage view" if "ops" in lazy else "no operation records")
    # 19-Dec (from the removed Analytics production / yield / quality cards): work in progress, the scrapped material
    # cost and the open non-conformances (popup-only read, like the operation logs)
    open_orders = _sum(orders, "open_orders")
    scrap_cost = _sum(orders, "scrap_cost")
    ncs = (_rows(f, "ncs") or [None])[0] if "ncs" not in lazy else None
    nc_text = (f"; {_count(_n(ncs.get('open_ncs')))} of {_count(_n(ncs.get('ncs')))} non-conformances still open"
               if ncs and ncs.get("ncs") is not None else "")
    part["statements"] = {
        "have": statement(f"{_count(_sum(orders, 'orders'))} production orders ({_count(open_orders)} still open - work "
                          f"in progress): {_count(started)} units started, {_count(good)} good"
                          + (f"; {_count(by_status.get('Released', 0))} serials released"
                             if "serials" not in lazy else "") + nc_text + ".", "simulated"),
        "see": statement(f"Scrap {fmt(scrap_pct, 'pct')} (target {TARGETS['scrap']:g} %"
                         + (f", {inr_short(scrap_cost)} of scrapped material" if scrap_cost else "")
                         + f"); {lim_text}.", "simulated", scrap_ids),
        "next": statement((f"Inspect {limiting[0]['wc']}: its scrap and rework, then the orders with the most scrap."
                           if limiting else "Check the orders with the most scrap."), "simulated", scrap_ids)}
    part["status_text"] = f"yield {fmt(fpy, 'pct')}"
    part["ids"] = {"order": [r["order_no"] for r in _rows(f, "scrap_orders")],
                   "work_centre": [limiting[0]["wc"]] if limiting else []}
    part["evidence"].append(_evidence("finished_units", "Finished units built", _sum(fin, "good") or None, "qty",
                                      "simulated", "production"))
    if a1 or a2:
        part["signals"].append(_signal(
            "quality", "production", (a1 or a2)["level"], (a1 or a2)["text"],
            f"Scrap {fmt(scrap_pct, 'pct')}, first-pass yield {fmt(fpy, 'pct')}; {lim_text}.", "simulated",
            scrap_cost or None, record_ids=scrap_ids,
            action=f"Inspect {limiting[0]['wc']} and the orders with the most scrap" if limiting else
            "Inspect the orders with the most scrap", why=lim_text,
            evidence=[_evidence("scrap_units", "Scrapped units", scrap, "qty", "simulated", "production")]))
    return part


def _shipment(f, sc, ctx):
    part = _part("shipment", ["sim_serials", "sim_serial_allocations", "sim_shipments"])
    alloc = _rows(f, "alloc_m")
    if not alloc:
        reason, connected = _reason(f, "sim_serial_allocations", "allocation / shipment", sc)
        return _no_data(part, "Dispatched", "pct", reason, ["serial allocations", "shipments"], connected)
    released = sum(_n(r.get("n")) for r in _rows(f, "serials") if r.get("status") == "Released")
    if "serials" in (f.get("lazy") or set()):
        released = 0.0               # the overview shows only the decisive KPI; the popup reads the serials
    allocated, serial_u, stock_u = (_sum(alloc, k) for k in ("allocated", "serial_units", "stock_units"))
    packed, dispatched, conflict = (_sum(alloc, k) for k in ("packed", "dispatched", "conflict_units"))
    share = _pct(dispatched, allocated)
    part["kpis"] = [
        kpi("dispatched", "Allocated units dispatched", share, "pct", "simulated",
            f"{fmt(dispatched, 'qty')} of {fmt(allocated, 'qty')} units"),
        kpi("released", "Released units", released or None, "count", "simulated", "finished serials released",
            miss=missing("No released serials in this scope.", ["finished serials"])),
        kpi("allocated", "Allocated units", allocated, "qty", "simulated",
            f"{fmt(serial_u, 'qty')} with a serial, {fmt(stock_u, 'qty')} from older stock (no serial)")]
    part["visual"] = {"kind": "progress", "basis": "simulated", "unit": "qty", "done": round(dispatched, 2),
                      "total": round(allocated, 2), "label": "allocated -> dispatched"}
    if conflict:
        part["alert"] = _alert("act", f"{fmt(conflict, 'qty')} units dated as shipped before their real invoice",
                               "shipment date before the real invoice date (not counted as dispatched)", "simulated",
                               conflict, "qty", "Units shipped before their invoice")
        part["signals"].append(_signal("delivery", "shipment", "watch", "Shipments dated before their real invoice",
                                       part["alert"]["text"], "simulated", None,
                                       action="Correct the shipment dates that precede their invoice",
                                       why="A shipment cannot leave before it is invoiced in these records."))
    part["chart"] = {"type": "funnel", "title": "Released -> allocated -> packed -> dispatched (units)", "unit": "qty",
                     "basis": "simulated", "steps": [
                         {"key": "released", "label": "Released serials", "value": released or None,
                          "basis": "simulated"},
                         {"key": "allocated", "label": "Allocated to real invoices", "value": allocated,
                          "basis": "simulated"},
                         {"key": "packed", "label": "Packed", "value": packed, "basis": "simulated"},
                         {"key": "dispatched", "label": "Dispatched", "value": dispatched, "basis": "simulated"}],
                     "losses": [{"after": "packed", "label": "Dated before the invoice", "value": conflict,
                                 "basis": "simulated"}] if conflict else []}
    ids = [f"shipment:{r['shipment_no']}" for r in _rows(f, "ship_ids")]
    part["ids"] = {"shipment": [r["shipment_no"] for r in _rows(f, "ship_ids")]}
    part["statements"] = {
        "have": statement(f"{fmt(allocated, 'qty')} units allocated to real invoices ({fmt(serial_u, 'qty')} traced "
                          f"to a serial).", "simulated", ids),
        "see": statement(f"{fmt(dispatched, 'qty')} dispatched, {fmt(allocated - dispatched, 'qty')} not yet"
                         + (f"; {fmt(conflict, 'qty')} dated before their invoice." if conflict else "."),
                         "simulated"),
        "next": statement("Correct the shipment dates that precede their invoice." if conflict else
                          "Trace a serial into its shipment from the Knowledge graph when a customer asks.",
                          "simulated", ids)}
    part["status_text"] = f"{fmt(share, 'pct')} dispatched"
    part["evidence"].append(_evidence("shipped", "Units dispatched", dispatched, "qty", "simulated", "shipment"))
    return part


def _delivery(f, sc, ctx):
    part = _part("delivery", ["sim_shipments", "fact_sales_order_lines", "fact_invoice_lines"])
    part["gaps"].append(_gap("No real delivery evidence is connected.", DELIVERY_FIELDS, connected=False))
    ships = _rows(f, "ships_m")
    recon = _rows(f, "recon_m")
    judged, by_promised = _sum(recon, "judged"), _sum(recon, "by_promised")
    real = _pct(by_promised, judged)
    verified = kpi("verified_delivery", "Verified actual delivery", None, "pct", "missing",
                   miss=_gap("No real dispatch or delivery record is connected.", DELIVERY_FIELDS, False))
    if not ships:
        reason, connected = _reason(f, "sim_shipments", "shipment", sc)
        _no_data(part, "On time (simulated)", "pct", reason, DELIVERY_FIELDS, connected)
        part["kpis"] = [part["kpis"][0], kpi("invoiced_by_promised", "Invoiced by the promised date", real, "pct",
                                             "real", "invoice timing against the real promised date, not delivery"),
                        verified]
        return part
    delivered, on_time = _sum(ships, "delivered"), _sum(ships, "on_time")
    late_days, transit = _sum(ships, "late_days"), _sum(ships, "in_transit")
    rate = _pct(on_time, delivered)
    late = delivered - on_time
    part["kpis"] = [
        kpi("on_time_simulated", "On time (simulated)", rate, "pct", "simulated",
            f"{_count(on_time)} of {_count(delivered)} delivered shipments - not a real service KPI", TARGETS["on_time"]),
        kpi("invoiced_by_promised", "Invoiced by the promised date", real, "pct", "real",
            f"{_count(by_promised)} of {_count(judged)} order lines - invoice timing, not delivery",
            miss=missing("No invoiced order line with a promised date.", ["promised date", "invoice date"])),
        verified]
    months = ctx["months"]
    g_ship, g_recon = _by_month(ships), _by_month(recon)
    part["visual"] = _trend(months, g_ship, _ratio("on_time", "delivered"), "simulated", "pct")
    a = _target_alert(rate, TARGETS["on_time"], delivered, True, "On time (simulated)", "simulated",
                      short=f"On time, target {TARGETS['on_time']:g} %")
    if a:
        a["level"] = "watch"
        part["alert"] = a
    part["chart"] = {"type": "trend", "title": "On time (simulated) and invoiced by the promised date (real), %",
                     "unit": "pct", "basis": "simulated", "categories": months, "band": None,
                     "series": [{"name": "On time (simulated)", "basis": "simulated", "dashed": False,
                                 "values": [_r(_ratio("on_time", "delivered")(g_ship.get(m, []))) for m in months]},
                                {"name": "Invoiced by promised date (real)", "basis": "real", "dashed": False,
                                 "values": [_r(_ratio("by_promised", "judged")(g_recon.get(m, []))) for m in months]}]}
    ids = [f"shipment:{r['shipment_no']}" for r in _rows(f, "late_ships")]
    part["ids"] = {"shipment": [r["shipment_no"] for r in _rows(f, "late_ships")]}
    part["statements"] = {
        "have": statement(f"{_count(delivered)} shipments delivered and {_count(transit)} in transit (simulated); "
                          f"real proof of delivery is not connected.", "simulated"),
        "see": statement(f"{_count(late)} simulated deliveries late (average "
                         f"{late_days / late:.1f} days); real invoicing met the promised date on {fmt(real, 'pct')} of "
                         "order lines." if late else
                         f"No simulated delivery late; real invoicing met the promised date on {fmt(real, 'pct')}.",
                         "simulated", ids),
        "next": statement("Connect real dispatch and proof-of-delivery records before reporting delivery "
                          "performance to customers.", "missing")}
    part["status_text"] = f"{fmt(rate, 'pct')} on time (simulated)"
    if real is not None and judged >= MIN_BASE and real < TARGETS["on_time"]:
        part["signals"].append(_signal(
            "delivery", "delivery", "watch", f"Real invoicing met the promised date on {real:.1f} % of order lines",
            f"{_count(judged - by_promised)} of {_count(judged)} order lines were first invoiced after their promised "
            "date (real records).", "real", None, action="Check the order lines invoiced after their promised date",
            why="Invoice timing is the only real delivery-side evidence."))
    return part


def _r(value):
    return round(value, 1) if value is not None else None


def _invoice(f, sc, ctx):
    part = _part("invoice", ["fact_invoice_lines", "fact_sales_order_lines"])
    rows = _rows(f, "inv_m")
    if not rows:
        reason, connected = _reason(f, "fact_invoice_lines", "real invoice", sc)
        return _no_data(part, "Net sales", "inr", reason, ["invoice lines"], connected)
    net = _sum(rows, "value")
    inv_v = _sum(rows, "value", lambda r: r.get("kind") == "INVOICE")
    cn = [r for r in rows if r.get("kind") == "CREDIT_NOTE"]
    cn_v, cn_n = -_sum(cn, "value"), _sum(cn, "n")
    recon = _rows(f, "recon_m")
    over = _sum(recon, "over_lines")
    unmatched = (_rows(f, "unmatched") or [None])[0] if sc["level"] != "order" else None
    un_n = _n(unmatched.get("n")) if unmatched else 0.0
    part["kpis"] = [
        kpi("net_sales", "Net sales", net, "inr", "real", f"{inr_short(inv_v)} invoiced, {inr_short(cn_v)} credit notes"),
        kpi("credit_notes", "Credit notes", cn_v, "inr", "real", f"{_count(cn_n)} credit-note lines"),
        kpi("reconciliation", "Lines to reconcile", over + un_n, "count", "real",
            f"{_count(over)} order lines over-invoiced" + (f", {_count(un_n)} invoice lines with no matching sales order"
                                                           if unmatched else ""))]
    months = ctx["months"]
    groups = _by_month(rows)
    part["visual"] = _trend(months, groups, lambda rs: _sum(rs, "value") if rs else None, "real", "inr")
    if over + un_n >= MIN_BASE:
        part["alert"] = _alert("watch", f"{_count(over + un_n)} lines to reconcile",
                               f"over-invoiced order lines + invoice lines without a sales order >= {MIN_BASE}", "real",
                               over + un_n, "count", "Lines to reconcile")
    part["chart"] = _bars("Invoices and credit notes per month (net taxable value)", "inr", "real", months, [
        {"name": "Invoices", "basis": "real",
         "values": [round(_sum(groups.get(m, []), "value", lambda r: r.get("kind") != "CREDIT_NOTE"), 2)
                    for m in months]},
        {"name": "Credit notes", "basis": "real",
         "values": [round(_sum(groups.get(m, []), "value", lambda r: r.get("kind") == "CREDIT_NOTE"), 2)
                    for m in months]}])
    part["statements"] = {
        "have": statement(f"Net sales {inr_short(net)} (real invoices {inr_short(inv_v)} less credit notes "
                          f"{inr_short(cn_v)}).", "real"),
        "see": statement(f"{_count(over)} order lines are invoiced above their ordered quantity" + (
            f" and {_count(un_n)} invoice lines ({inr_short(unmatched.get('value'))}) match no sales order."
            if unmatched and un_n else "."), "real"),
        "next": statement("Reconcile the over-invoiced and unmatched lines with sales." if over + un_n else
                          "No line to reconcile.", "real")}
    part["status_text"] = inr_short(net)
    part["evidence"].append(_evidence("net_sales", "Real net sales", net, "inr", "real", "invoice"))
    return part


def _support(f, sc, ctx):
    part = _part("support", ["sim_service_tickets"])
    part["gaps"].append(_gap("No real customer support case register is connected; tickets are simulated.",
                             SUPPORT_FIELDS, connected=False))
    rows = _rows(f, "tickets_m")
    if not rows:
        reason, connected = _reason(f, "sim_service_tickets", "service ticket", sc)
        return _no_data(part, "Open tickets", "count", reason, SUPPORT_FIELDS, connected)
    n, open_n = _sum(rows, "n"), _sum(rows, "open_n")
    age = _sum(rows, "open_age") / open_n if open_n else None
    faults = _sum(rows, "n", lambda r: r.get("category") in PRODUCT_FAULTS)
    resp_n = _sum(rows, "resp_n")
    resp = _sum(rows, "resp_sum") / resp_n if resp_n else None
    high_open = _sum(rows, "open_n", lambda r: r.get("severity") == "High")
    part["kpis"] = [
        kpi("open_tickets", "Open tickets", open_n, "count", "simulated",
            f"average age {age:.0f} days" if age is not None else "none open"),
        kpi("product_faults", "Product-fault share", _pct(faults, n), "pct", "simulated",
            f"{_count(faults)} of {_count(n)} tickets (noise, leak, low flow, motor trip, overheating)"),
        kpi("first_response", "First response", resp, "hours", "simulated",
            "average, simulated timestamps - not a real service KPI")]
    months = ctx["months"]
    groups = _by_month(rows)
    part["visual"] = _trend(months, groups, lambda rs: _sum(rs, "n") if rs else None, "simulated", "count")
    if high_open >= MIN_BASE:
        part["alert"] = _alert("watch", f"{_count(high_open)} High-severity tickets open",
                               f"open High-severity tickets >= {MIN_BASE}", "simulated",
                               high_open, "count", "High-severity tickets open")
    cats = sorted({r.get("category") for r in rows if r.get("category")},
                  key=lambda c: -_sum(rows, "n", lambda r, c=c: r.get("category") == c))
    part["chart"] = _bars("Tickets by category", "count", "simulated", cats, [
        {"name": "Open", "basis": "simulated", "values": [_sum(rows, "open_n", lambda r, c=c: r.get("category") == c)
                                                          for c in cats]},
        {"name": "Closed", "basis": "simulated",
         "values": [_sum(rows, "n", lambda r, c=c: r.get("category") == c)
                    - _sum(rows, "open_n", lambda r, c=c: r.get("category") == c) for c in cats]}],
        stacked=True, horizontal=True)
    ids = [f"ticket:{r['ticket_no']}" for r in _rows(f, "open_tickets")]
    part["ids"] = {"ticket": [r["ticket_no"] for r in _rows(f, "open_tickets")]}
    top = cats[0] if cats else None
    part["statements"] = {
        "have": statement(f"{_count(n)} service tickets on delivered units, {_count(open_n)} open.", "simulated"),
        "see": statement(f"'{top}' is the most frequent category; {fmt(_pct(faults, n), 'pct')} of tickets point at a "
                         "product fault." if top else "No ticket category stands out.", "simulated"),
        "next": statement("Close the oldest High-severity tickets first." if high_open else
                          "Review the open tickets, oldest first.", "simulated", ids)}
    part["status_text"] = f"{_count(open_n)} open"
    if part["alert"]:
        part["signals"].append(_signal("service", "support", "watch", part["alert"]["text"],
                                       part["statements"]["see"]["text"], "simulated", None, record_ids=ids,
                                       action="Close the oldest High-severity tickets", why=part["alert"]["text"]))
    return part


def _warranty(f, sc, ctx):
    part = _part("warranty", ["sim_warranty_claims", "sim_returns_warranty"])
    part["gaps"].append(_gap("No verified warranty-claim register is connected; claims are simulated.",
                             WARRANTY_FIELDS, connected=False))
    rows = _rows(f, "claims_m")
    returns = _rows(f, "returns")
    credit = _sum(returns, "n")
    if not rows:
        reason, connected = _reason(f, "sim_warranty_claims", "warranty claim", sc)
        return _no_data(part, "Accepted claims", "count", reason, WARRANTY_FIELDS, connected)
    n = _sum(rows, "n")
    acc = _sum(rows, "n", lambda r: r.get("decision") == "Accepted")
    rej = _sum(rows, "n", lambda r: r.get("decision") == "Rejected")
    rev = _sum(rows, "n", lambda r: r.get("decision") == "Under review")
    cost = _sum(rows, "cost", lambda r: r.get("decision") == "Accepted")
    part["kpis"] = [
        kpi("accepted_claims", "Accepted claims", acc, "count", "simulated",
            f"{_count(n)} claims: {_count(rej)} rejected, {_count(rev)} under review"),
        kpi("traced", "Traced to one lot", _pct(_sum(rows, "traced"), n), "pct", "simulated",
            "suspected item's lot known"),
        kpi("claim_cost", "Accepted claim cost", cost, "inr", "simulated", "assumed part and labour prices")]
    months = ctx["months"]
    groups = _by_month(rows)
    part["visual"] = _trend(months, groups, lambda rs: _sum(rs, "n") if rs else None, "simulated", "count")
    if rev >= MIN_BASE:
        part["alert"] = _alert("watch", f"{_count(rev)} claims under review",
                               f"claims under review >= {MIN_BASE}", "simulated",
                               rev, "count", "Claims under review")
    modes = {}
    for r in rows:
        if r.get("mode"):
            modes[r["mode"]] = modes.get(r["mode"], 0) + _n(r.get("n"))
    top = sorted(modes, key=lambda m: (-modes[m], m))[:6]
    part["chart"] = _bars("Claims by failure mode (top 6)", "count", "simulated", top, [
        {"name": "Claims", "basis": "simulated", "values": [modes[m] for m in top]}], horizontal=True)
    ids = [f"claim:{r['claim_no']}" for r in _rows(f, "claim_ids")]
    lots = [f"lot:{r['suspected_lot_no']}" for r in _rows(f, "claim_ids") if r.get("suspected_lot_no")]
    part["ids"] = {"claim": [r["claim_no"] for r in _rows(f, "claim_ids")]}
    part["statements"] = {
        "have": statement(f"{_count(n)} warranty claims (simulated); {_count(credit)} real credit notes are linked to "
                          "serials but are not counted as warranty failures (generic reasons).", "simulated", ids),
        "see": statement(f"'{top[0]}' is the top failure mode ({_count(modes[top[0]])} claims)." if top else
                         "No failure mode stands out.", "simulated", lots),
        "next": statement("Decide the claims under review, then check the suspected lots." if rev else
                          "Check the suspected lots of the top failure mode.", "simulated", ids + lots)}
    part["status_text"] = f"{_count(acc)} accepted"
    if credit:
        part["evidence"].append(_evidence("credit_notes_linked", "Real credit notes linked to serials", credit, "count",
                                          "real", "warranty"))
    if part["alert"]:
        part["signals"].append(_signal("service", "warranty", "watch", part["alert"]["text"],
                                       part["statements"]["see"]["text"], "simulated", cost or None, record_ids=ids,
                                       action="Decide the warranty claims under review", why=part["alert"]["text"]))
    return part


BUILDERS = {"rfq": _rfq, "costing": _costing, "order": _order, "procurement": _procurement, "planning": _planning,
            "production": _production, "shipment": _shipment, "delivery": _delivery, "invoice": _invoice,
            "support": _support, "warranty": _warranty}


def _build(sc, wait=True):
    """{"facts", "parts": {stage: part}, "plan", "partial"} of a scope (kept CACHE_SECONDS). wait False: without the
    material plan when it is not kept now - "partial" True, and only its reads are kept."""
    if not wait and not materials.kept("expected"):
        with _lock:
            hit = _cache.get(("build",) + _key(sc))
        if not hit or time.monotonic() - hit[0] >= CACHE_SECONDS:
            return _work_out(sc, False)
    return _cached(("build",) + _key(sc), lambda: _work_out(sc))


def _work_out(sc, wait=True):
    f, plan, plan_reason = _gather(sc, wait)
    ctx = {"months": _months(sc, f), "plan": plan, "plan_reason": plan_reason}
    parts = {}
    for key in STAGE_KEYS:
        try:
            parts[key] = BUILDERS[key](f, sc, ctx)
        except Unavailable:
            raise
        except Exception:       # a surprise in one stage: logged, the other stages still show
            log.exception("Lifecycle v2: the stage %s failed", key)
            parts[key] = _no_data(_part(key, []), TITLES[key], "count", "This stage can't be worked out right now.",
                                  [], True)
    from . import lifecycle_fallback     # 22-Dec: an order line's empty stages show its product's history
    parts = lifecycle_fallback.apply(sc, parts, f)
    return {"facts": f, "parts": parts, "plan": plan, "plan_reason": plan_reason, "ctx": ctx,
            "partial": plan_reason == PLAN_LATER}


def _full_part(key, sc, built):
    """The stage's part with its popup-only reads (lifecycle_v2_sql.LAZY) - the overview's part when it has none."""
    if built["parts"][key].get("fallback"):  # 22-Dec: the product's history (its popup-only reads at product level)
        from . import lifecycle_fallback
        return lifecycle_fallback.full_part(key, sc, built)
    extra = q.read_extra(sc, key)
    if not extra:
        return built["parts"][key], built["facts"]
    facts = {**built["facts"], **extra, "lazy": set(built["facts"].get("lazy") or ()) - set(extra)}
    return _cached(("part", key) + _key(sc), lambda: BUILDERS[key](facts, sc, built["ctx"])), facts


# ---------------------------------------------------------------------------------------------- node, summary

def _bases(part):
    found = [k["basis"] for k in part["kpis"]]
    if part["chart"]:
        found.append(part["chart"]["basis"])
        found += [s["basis"] for s in part["chart"].get("series", [])]
    found += [s["basis"] for s in (part["statements"] or {}).values()]
    return [b for b in BASES if b in found]


def _availability(part):
    head = part["kpis"][0]["basis"] if part["kpis"] else "missing"
    bases = set(_bases(part)) - {"missing", "predicted", "estimated"}
    if head == "missing" and not bases:
        return "missing"
    if bases == {"real"}:
        return "real"
    if bases == {"simulated"}:
        return "simulated"
    return "mixed" if bases else head


def _status(part):
    if part.get("fallback") and not part["alert"]:     # 22-Dec: a stage the open line has not reached
        return "open" if part["fallback"].get("line_status") == "Open" else "no_data"
    if part["kpis"] and part["kpis"][0]["basis"] == "missing" and not part["alert"]:
        return "no_data"
    return part["alert"]["level"] if part["alert"] else "ok"


def _node(part):
    key = part["key"]
    return {"key": key, "title": TITLES[key], "group": GROUPS[key], "status": _status(part),
            "availability": _availability(part), "status_text": part["status_text"][:40],
            "kpi": part["kpis"][0], "visual": part["visual"], "alert": part["alert"], "bases": _bases(part),
            "fallback": part.get("fallback")}


SEVERITY = {"act": 0, "watch": 1}


def rank(signals):
    """The signals most important first: act before watch, then the bigger impact in INR (an unvalued one after the
    valued ones of its severity), then the stage order."""
    return sorted(signals, key=lambda s: (SEVERITY.get(s["severity"], 2),
                                          -(s["impact"]["value"] or 0) if s["impact"]["unit"] == "inr" else 0,
                                          0 if s["impact"]["value"] is not None else 1,
                                          STAGE_KEYS.index(s["stage"])))


def _summary(parts, sc):
    signals = rank([s for p in parts.values() for s in p["signals"]])
    have = [e for key in ("order", "invoice", "procurement", "production", "shipment", "warranty")
            for e in parts[key]["evidence"] if e["value"] is not None][:6]
    happening = {k: v for k, v in signals[0].items() if k not in ("action", "why")} if signals else None
    nxt = []
    for i, s in enumerate(signals[:3], start=1):
        nxt.append({"rank": i, "stage": s["stage"], "text": s["action"], "why": s["why"], "basis": s["basis"],
                    "impact": s["impact"], "evidence": s["evidence"], "record_ids": s["record_ids"],
                    "drill": {"label": f"Open {TITLES[s['stage']]}", "sub": None, "level": sc["level"],
                              "params": _params(sc, stage=s["stage"]), "kpi": None, "record_id": None}})
    return {"have": have, "happening": happening, "next": nxt}


def _source(part, f):
    return {"tables": part["tables"], "as_of": _iso(f["as_of"]),
            "refreshed": {"sales": _iso(f["as_of"]), "plant_records": _iso(f["as_of"]) if any(
                t.startswith("sim_") for t in part["tables"]) else None,
                "ml": _ml_run_at(f)}}


def _ml_run_at(f):
    runs = [r.get("run_at") for r in _rows(f, "runs") if r.get("run_at")]
    newest = max(runs) if runs else None
    return newest.isoformat() if isinstance(newest, datetime.datetime) else (str(newest) if newest else None)


# ---------------------------------------------------------------------------------------------- views

def overview(params):
    """The /api/lifecycle/v2/overview reply."""
    started = time.monotonic()
    sc = parse_scope(params)
    built = _build(sc, wait=sc["level"] != "product" or params.get("full", "") == "1")
    parts, f = built["parts"], built["facts"]
    return {"ready": True, "error": None, "scope": _scope_reply(sc), "as_of": _iso(f["as_of"]),
            "basis_labels": dict(BASIS_LABELS), "stages": [_node(parts[k]) for k in STAGE_KEYS],
            "summary": _summary(parts, sc), "partial": built["partial"],
            "source": {"tables": sorted({t for p in parts.values() for t in p["tables"]}), "as_of": _iso(f["as_of"]),
                       "refreshed": {"sales": _iso(f["as_of"]), "plant_records": _iso(f["as_of"]),
                                     "ml": _ml_run_at(f)}},
            "timing_ms": int((time.monotonic() - started) * 1000)}


def _stage_key(params):
    key = (params.get("stage", "") or "").strip().lower()
    if key not in STAGE_KEYS:
        raise BadRequest(BAD_STAGE)
    return key


def stage(params):
    """The /api/lifecycle/v2/stage reply."""
    key = _stage_key(params)
    sc = parse_scope(params)
    built = _build(sc, wait=sc["level"] != "product" or key in PLAN_STAGES)
    from . import lifecycle_v2_ml as ml
    from . import lifecycle_v2_drill as dr

    def drill_part():
        try:
            return dr.drill_block(key, sc, built)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="lifecycle-v2-drill") as pool:
        drill_future = pool.submit(drill_part)          # the drill reads run while the stage's own reads run
        part, f = _full_part(key, sc, built)
        blocks = [b for b in (ml.block(name, f, sc, built) for name in ML_AT.get(key, ()))   # app database: this thread
                  if b]                                  # None: nothing about this product (its machines made no run)
        drill_reply = drill_future.result()
    node = _node(part)
    reply = {"ready": True, "error": None, "scope": _scope_reply(sc), "as_of": _iso(f["as_of"]),
             "basis_labels": dict(BASIS_LABELS),
             "stage": {"key": key, "title": TITLES[key], "group": GROUPS[key], "status": node["status"],
                       "availability": node["availability"], "status_text": node["status_text"],
                       "bases": node["bases"], "badge": part["kpis"][0]["basis"]},
             "kpis": part["kpis"][:MAX_KPIS], "chart": part["chart"], "statements": part["statements"],
             "ml": blocks, "drill": drill_reply, "source": _source(part, f),
             "notes": part["notes"][:3], "gaps": [{k: v for k, v in g.items() if k != "connected"}
                                                  for g in part["gaps"]],
             "fallback": part.get("fallback")}
    if key == "costing" and (reply["chart"] or {}).get("type") == "missing":
        # 22-Dec owner feedback: no production-order cost -> the composition from the data that exists (the BOM's
        # standard costs, the STEP parts' machining, the quote's cost); "missing" only when nothing exists
        from . import lifecycle_rfq_cost
        reply["chart"] = lifecycle_rfq_cost.costing_chart(sc, _rows(f, "rfq_m")) or reply["chart"]
    reply["ai_context"] = ai_context(reply, sc)
    return reply


def drill(params):
    """The /api/lifecycle/v2/drill reply."""
    from . import lifecycle_v2_drill as dr
    key = _stage_key(params)
    direction = (params.get("dir", "") or "").strip().lower()
    if direction not in DIRS:
        raise BadRequest(BAD_DIR)
    text = (params.get("limit", "") or "").strip()
    if text and (not LIMIT.fullmatch(text) or not 1 <= int(text) <= MAX_LIMIT):
        raise BadRequest(BAD_LIMIT)
    limit = int(text) if text else 25
    sc = parse_scope(params)
    built = _build(sc)
    return {"ready": True, "error": None, "scope": _scope_reply(sc), "stage": key, "dir": direction,
            "drill": dr.drill_block(key, sc, built, only=direction, limit=limit)}


def ai_context(reply, sc):
    """What the page chat gets as the page context (published by the frontend; page_help.py cleans and cuts it)."""
    chart = reply["chart"] or {}
    points = []
    if chart.get("type") in ("bars", "trend"):
        for s in chart.get("series", [])[:2]:
            for cat, value in list(zip(chart.get("categories", []), s.get("values", [])))[-10:]:
                if value is not None:
                    points.append({"label": f"{s['name']} {cat}", "value": value})
    elif chart.get("type") in ("funnel",):
        points = [{"label": s["label"], "value": s["value"]} for s in chart.get("steps", [])]
    elif chart.get("type") == "flow":
        points = [{"label": n["label"], "value": n["value"]} for n in chart.get("nodes", [])]
    elif chart.get("type") == "composition":
        points = [{"label": p["label"], "value": p["value"]} for p in chart.get("parts", [])]
    ids = [i for s in (reply["statements"] or {}).values() for i in s["record_ids"]]
    actions = list(AI_ACTIONS) + ([SERIAL_ACTION] if sc.get("serial") else [])
    return {"page": "lifecycle", "title": f"{reply['stage']['title']} - {sc['title']}",
            "selection": {"stage": reply["stage"]["key"], "product": (sc["product"] or {}).get("code"),
                          "line": (sc["line"] or {}).get("line_id"), "so": (sc["line"] or {}).get("so_number"),
                          "fy": (sc["line"] or {}).get("fy"), "order_no": sc.get("order_no"),
                          "serial": sc.get("serial"), "lot": sc.get("lot"), "from": _iso(sc["from"]),
                          "to": _iso(sc["to"])},
            "kpis": [{"label": k["label"], "text": k["text"], "basis": k["basis"]} for k in reply["kpis"]],
            "chart": {"title": chart.get("title"), "basis": chart.get("basis"), "points": points[:20]},
            "statements": {k: {"text": v["text"], "basis": v["basis"]} for k, v in (reply["statements"] or {}).items()},
            "ml": [{"title": b["title"], "kind": b["kind"], "basis": b["basis"], "headline": b["headline"]}
                   for b in reply["ml"]],
            "bases": reply["stage"]["bases"], "record_ids": list(dict.fromkeys(ids))[:20],
            "sources": reply["source"]["tables"], "as_of": reply["as_of"],
            "rules": [n for n in reply["notes"]][:3] + ["Say when the answer is not in these records; never present a "
                                                        "simulated record as a real factory fact."],
            "actions": actions}


def href(page, **params):
    path = PAGE_PATHS[page]
    query = urlencode({k: v for k, v in params.items() if v not in (None, "")})
    return f"{path}?{query}" if query else path
