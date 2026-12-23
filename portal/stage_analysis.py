"""Stage analysis (18-Dec): Past / Present / Future for every Product Lifecycle stage and flow step - precise, a number in every sentence, aimed at improving that stage of manufacturing. No AI call, 0 tokens.

Two parts:
- read(product): the stage numbers per calendar month, worked out by MySQL (GROUP BY / COUNT / SUM; read-only, fixed
  SQL through warehouse.run_select_params, driver parameters, each statement ~0.1-2 s; read side by side with
  production.together). product = a finished-product code: only that product's records (its order trees by
  top_order_no, its RFQs, its shipments through sim_serial_allocations, the purchase order lines of the lots its
  orders used, its real sales order lines; plus its operation logs per work centre and its bought items against
  standard cost); product None = all products as sums (the operation logs and item costs are left out - too big to
  group per request). Only the tables that are there are read. Kept
  CACHE_SECONDS (_cache + _lock, clear_cache()).
- the rules (pure functions over those numbers): the months are summed into financial-year quarters ("FY2526 Q3",
  Apr-Jun = Q1). The data ends with the newest invoice (31-Oct-2026), so the newest quarter can be partial: a ratio
  shows it as "... so far"; sums, RFQ win rates (quotes still open) and purchase-order ratios (lines not received
  yet) use complete quarters only. A quarter with fewer than MIN_BASE records is left out.
    past     the trend over the last QUARTERS quarters (direction and size of the change, best / weakest quarter;
             a flat trend is said to be flat)
    present  the newest quarter against a stated target (TARGETS: on time >= 95 %, first-pass yield >= 97 %,
             scrap <= 2 %, win rate >= 40 %), against the plan (planned lead days, planned cost, planned minutes) or,
             without one, against the stage's own earlier quarters; status good / watch / act from the gap; it says
             how many records are behind the value
    future   1-3 decisions from the gap and its biggest driver of the last LAST_YEAR quarters (top lost reason, late
             supplier, slowest supplier, late customer, late carrier, worst work centre, top defect ...), each with its expected effect in numbers.
  A stage without numbers gets None (the stage's "missing" says why). for_key() never raises.
  19-Dec: the Analytics & ML Insights page is removed, and with it its own rules (order intake, material used,
  purchase lines, cost vs plan, machine health) and the machine-run read.

analysis = {"past": {"headline" (<= 60 chars), "text", "trend": {"metric", "unit", "points": [{"period", "value"}]}},
            "present": {"headline", "text", "status": "good"|"watch"|"act"},
            "future": {"headline", "decisions": [str]}} | None

18-Dec owner rule: no user-visible text says demo / simulated / synthetic. plain() / tidy() drop the generators' name
tags ("Synthetic Road Carrier 01" -> "Road Carrier 01", "Gear (synthetic item)" -> "Gear"); clean(reply) tidies every
string of a page reply but keeps the kind fields (KIND_KEYS and the kind lists under "sources" / "kinds").
"""
import decimal
import logging
import re
import threading
import time
from collections import defaultdict

from . import production
from .rag import warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 300
MAX_ROWS = 100_000
QUARTERS = 8                       # the trend's quarters (at most)
LAST_YEAR = 4                      # the quarters a driver is judged over
MIN_BASE = 3                       # a quarter's ratio needs at least this many records behind it
FINISHED = "Finished product"
MATERIAL = "Material"
RETURN_KIND = "Return from outside processing"
REWORK_REASON = "Rework replacement"
TARGETS = {"on_time": 95.0, "first_pass_yield": 97.0, "scrap": 2.0, "win_rate": 40.0}
STATUSES = ("good", "watch", "act")
MYSQL_DOWN = "The stage figures (MySQL) can't be read right now - please try again in a minute."


class Unavailable(Exception):
    pass


# ---------- reading (fixed SQL; the scope is one of two fixed filters) ----------

def _month(column):
    return f"SUBSTR(CAST({column} AS CHAR), 1, 7)"


_TREE = "SELECT t.order_no FROM sim_production_orders t WHERE t.item_code = %s AND t.order_level = %s"
_IN_TREE = "SELECT o2.order_no FROM sim_production_orders o2 WHERE o2.top_order_no IN (" + _TREE + ")"
SCOPES = {   # name -> (product filter, all-products filter)
    "orders": ("o.top_order_no IN (" + _TREE + ")", "1 = 1"),
    "rfqs": ("r.product_code = %s", "1 = 1"),
    "ships": ("s.shipment_no IN (SELECT a.shipment_no FROM sim_serial_allocations a WHERE a.product_code = %s)",
              "1 = 1"),
    "pos": ("p.lot_no IN (SELECT i.lot_no FROM sim_material_issues i WHERE i.order_no IN (" + _IN_TREE + "))",
            "1 = 1"),
}
ORDERS_SQL = (
    "SELECT " + _month("o.order_date") + " AS month, o.order_level AS level, COUNT(*) AS orders, "
    "SUM(o.started_qty) AS started, SUM(o.good_qty) AS good, SUM(o.rework_qty) AS rework, SUM(o.scrap_qty) AS scrap, "
    "SUM(CASE WHEN o.actual_finish IS NOT NULL AND o.planned_finish IS NOT NULL THEN 1 ELSE 0 END) AS judged, "
    "SUM(CASE WHEN o.actual_finish IS NOT NULL AND o.planned_finish IS NOT NULL AND o.actual_finish <= o.planned_finish "
    "THEN 1 ELSE 0 END) AS on_time, SUM(CASE WHEN o.actual_finish > o.planned_finish THEN "
    "(UNIX_TIMESTAMP(o.actual_finish) - UNIX_TIMESTAMP(o.planned_finish)) / 3600.0 ELSE 0 END) AS late_hours, "
    "SUM(o.planned_material_cost_inr) AS plan_mat, SUM(o.actual_material_cost_inr) AS act_mat, "
    "SUM(o.planned_operation_cost_inr) AS plan_op, SUM(o.actual_operation_cost_inr) AS act_op "
    "FROM sim_production_orders o WHERE {scope} GROUP BY " + _month("o.order_date") + ", o.order_level")
NCS_SQL = (
    "SELECT " + _month("n.detected_at") + " AS month, o.order_level AS level, n.defect_code AS code, "
    "MAX(n.defect_description) AS name, COUNT(*) AS ncs, SUM(n.qty_affected) AS qty, "
    "SUM(CASE WHEN n.disposition = 'Scrap' THEN n.qty_affected ELSE 0 END) AS scrap_qty "
    "FROM sim_nonconformances n JOIN sim_production_orders o ON o.order_no = n.order_no WHERE {scope} "
    "GROUP BY " + _month("n.detected_at") + ", o.order_level, n.defect_code")
SHIPS_SQL = (
    "SELECT " + _month("s.invoice_date") + " AS month, s.carrier AS carrier, COUNT(*) AS shipments, "
    "SUM(CASE WHEN s.status = 'Delivered' THEN 1 ELSE 0 END) AS delivered, "
    "SUM(CASE WHEN s.status = 'Delivered' AND s.on_time = 'Y' THEN 1 ELSE 0 END) AS on_time, "
    "SUM(CASE WHEN s.status = 'Delivered' AND COALESCE(s.on_time, '') <> 'Y' THEN COALESCE(s.days_late, 0) ELSE 0 END) "
    "AS late_days, SUM(CASE WHEN s.invoiced_by_promised IN ('Y', 'N') THEN 1 ELSE 0 END) AS inv_judged, "
    "SUM(CASE WHEN s.invoiced_by_promised = 'Y' THEN 1 ELSE 0 END) AS inv_on_time, "
    "SUM(CASE WHEN s.shipped_at IS NOT NULL THEN 1 ELSE 0 END) AS shipped, "
    "SUM(CASE WHEN s.shipped_at IS NOT NULL THEN (UNIX_TIMESTAMP(s.shipped_at) - UNIX_TIMESTAMP(s.invoice_date)) "
    "/ 86400.0 ELSE 0 END) AS ship_days FROM sim_shipments s WHERE {scope} "
    "GROUP BY " + _month("s.invoice_date") + ", s.carrier")
CUSTOMERS_SQL = (      # the last 12 months' invoices judged against the real promised date, per customer
    "SELECT s.customer_id AS customer, c.customer_name AS name, "
    "SUM(CASE WHEN s.invoiced_by_promised IN ('Y', 'N') THEN 1 ELSE 0 END) AS inv_judged, "
    "SUM(CASE WHEN s.invoiced_by_promised = 'Y' THEN 1 ELSE 0 END) AS inv_on_time "
    "FROM sim_shipments s LEFT JOIN dim_customers c ON c.customer_id = s.customer_id WHERE {scope} "
    "AND s.invoice_date > (SELECT DATE_SUB(MAX(m.invoice_date), INTERVAL 12 MONTH) FROM sim_shipments m) "
    "GROUP BY s.customer_id, c.customer_name")
RFQS_SQL = (
    "SELECT " + _month("r.enquiry_date") + " AS month, r.status AS status, r.lost_reason AS reason, COUNT(*) AS n, "
    "SUM(r.quoted_margin_pct) AS margin_sum, SUM(CASE WHEN r.quoted_margin_pct IS NOT NULL THEN 1 ELSE 0 END) "
    "AS margin_n FROM sim_rfqs r WHERE {scope} GROUP BY " + _month("r.enquiry_date") + ", r.status, r.lost_reason")
POS_SQL = (
    "SELECT " + _month("p.order_date") + " AS month, p.vendor_id AS vendor, COUNT(*) AS n_lines, "
    "SUM(CASE WHEN g.first_at IS NOT NULL THEN 1 ELSE 0 END) AS received, "
    "SUM(CASE WHEN g.first_at IS NOT NULL AND DATE(g.first_at) <= p.due_date THEN 1 ELSE 0 END) AS on_time, "
    "SUM(CASE WHEN g.first_at IS NOT NULL THEN (UNIX_TIMESTAMP(DATE(g.first_at)) - UNIX_TIMESTAMP(p.order_date)) "
    "/ 86400.0 ELSE 0 END) AS lead_days, SUM(CASE WHEN g.first_at IS NOT NULL THEN (UNIX_TIMESTAMP(p.due_date) - "
    "UNIX_TIMESTAMP(p.order_date)) / 86400.0 ELSE 0 END) AS plan_days, SUM(COALESCE(g.delivered, 0)) AS delivered, "
    "SUM(COALESCE(g.rejected, 0)) AS rejected FROM sim_purchase_order_lines p LEFT JOIN (SELECT po_no, po_line_no, "
    "MIN(received_at) AS first_at, SUM(delivered_qty) AS delivered, SUM(rejected_qty) AS rejected "
    "FROM sim_goods_receipts WHERE grn_kind <> %s GROUP BY po_no, po_line_no) g ON g.po_no = p.po_no "
    "AND g.po_line_no = p.line_no WHERE p.po_kind = %s AND {scope} GROUP BY " + _month("p.order_date") + ", p.vendor_id")
LOGS_SQL = (           # product scope only
    "SELECT " + _month("o.order_date") + " AS month, g.work_centre_code AS wc, COUNT(*) AS logs, "
    "SUM(COALESCE(g.planned_setup_min, 0) + COALESCE(g.planned_run_min, 0)) AS planned, "
    "SUM(COALESCE(g.actual_setup_min, 0) + COALESCE(g.actual_run_min, 0) + COALESCE(g.downtime_min, 0)) AS actual, "
    "SUM(COALESCE(g.downtime_min, 0)) AS downtime FROM sim_production_orders o "
    "JOIN sim_operation_logs g ON g.order_no = o.order_no WHERE {scope} "
    "GROUP BY " + _month("o.order_date") + ", g.work_centre_code")
ITEMS_SQL = (          # product scope only: the bought items issued to its orders, cost against standard
    "SELECT i.item_code AS item_code, MAX(it.description) AS name, SUM(i.cost_inr) AS cost, "
    "SUM(i.qty * COALESCE(it.std_cost_inr, 0)) AS std FROM sim_material_issues i "
    "JOIN sim_items it ON it.item_code = i.item_code WHERE i.order_no IN (" + _IN_TREE + ") AND i.reason <> %s "
    "AND it.make_or_buy = 'Buy' GROUP BY i.item_code")
SALES_SQL = (          # the real sales order lines (all products: every line, the Unknown product included)
    "SELECT " + _month("s.order_date") + " AS month, COUNT(*) AS n_lines, SUM(s.quantity) AS qty, "
    "SUM(s.total_amount) AS value FROM fact_sales_order_lines s WHERE {scope} GROUP BY " + _month("s.order_date"))
SALES_SCOPE = ("s.product_id IN (SELECT d.product_id FROM dim_products d WHERE d.product_code = %s)", "1 = 1")
END_SQL = "SELECT MAX(invoice_date) AS d FROM sim_shipments"   # the newest record (the data ends there)
NAMES_SQL = {
    "vendor": ("SELECT supplier_id AS k, supplier_name AS v FROM sim_suppliers UNION ALL "
               "SELECT vendor_id AS k, vendor_name AS v FROM sim_subcontractors"),
    "wc": "SELECT work_centre_code AS k, work_centre_name AS v FROM sim_work_centres",
}
TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s AND "
              "(LEFT(table_name, 4) = 'sim_' OR table_name IN ('fact_sales_order_lines', 'dim_customers', "
              "'dim_products'))")
NEEDS = {"orders": ("sim_production_orders",), "ncs": ("sim_nonconformances", "sim_production_orders"),
         "ships": ("sim_shipments", "sim_serial_allocations"), "customers": ("sim_shipments", "sim_serial_allocations"),
         "rfqs": ("sim_rfqs",), "pos": ("sim_purchase_order_lines", "sim_goods_receipts", "sim_material_issues"),
         "logs": ("sim_operation_logs", "sim_production_orders"), "items": ("sim_material_issues", "sim_items"),
         "sales": ("fact_sales_order_lines", "dim_products"), "end": ("sim_shipments",),
         "names": ()}
PRODUCT_ONLY = ("logs", "items")

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def _plain_value(value):
    return float(value) if isinstance(value, decimal.Decimal) else value


def _rows(sql, params=()):
    try:
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Stage analysis: the figures could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain_value(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _params(name, product):
    """The scope's own parameters (product scope) in the order of the filter's %s."""
    if product is None:
        return ()
    return {"orders": (product, FINISHED), "rfqs": (product,), "ships": (product,), "customers": (product,),
            "pos": (product, FINISHED), "logs": (product, FINISHED)}.get(name, ())


def _read(product):
    found = {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}
    scope = 0 if product is not None else 1
    reads = {
        "orders": lambda: _rows(ORDERS_SQL.format(scope=SCOPES["orders"][scope]), _params("orders", product)),
        "ncs": lambda: _rows(NCS_SQL.format(scope=SCOPES["orders"][scope]), _params("orders", product)),
        "ships": lambda: _rows(SHIPS_SQL.format(scope=SCOPES["ships"][scope]), _params("ships", product)),
        "customers": lambda: _rows(CUSTOMERS_SQL.format(scope=SCOPES["ships"][scope]), _params("ships", product)),
        "sales": lambda: _rows(SALES_SQL.format(scope=SALES_SCOPE[scope]), (product,) if product is not None else ()),
        "rfqs": lambda: _rows(RFQS_SQL.format(scope=SCOPES["rfqs"][scope]), _params("rfqs", product)),
        "pos": lambda: _rows(POS_SQL.format(scope=SCOPES["pos"][scope]),
                             (RETURN_KIND, MATERIAL) + _params("pos", product)),
        "end": lambda: _rows(END_SQL),
        "names": lambda: {k: {r["k"]: plain(r["v"]) for r in _rows(sql)} for k, sql in NAMES_SQL.items()
                          if ("sim_suppliers" in found and "sim_subcontractors" in found) or k == "wc"}
        if "sim_work_centres" in found else {},
    }
    if product is not None:
        reads.update({
            "logs": lambda: _rows(LOGS_SQL.format(scope=SCOPES["orders"][0]), (product, FINISHED)),
            "items": lambda: _rows(ITEMS_SQL, (product, FINISHED, REWORK_REASON)),
        })
    names = [n for n in reads if all(t in found for t in NEEDS[n])]
    try:
        got = production.together(*[reads[n] for n in names])
    except production.Unavailable as exc:
        raise Unavailable(MYSQL_DOWN) from exc
    facts = {n: [] for n in NEEDS}
    facts.update(names={}, end=None)
    facts.update(dict(zip(names, got)))
    end = (facts.pop("end", None) or [{}])[0].get("d")
    months = [str(r["month"])[:7] for v in facts.values() if isinstance(v, list) for r in v if r.get("month")]
    facts["end"] = str(end)[:7] if end else (max(months) if months else None)
    facts["product"] = product
    return facts


def read(product=None):
    """The stage numbers of one finished product (code) or of all products (None), kept CACHE_SECONDS."""
    key = ("facts", product)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    facts = _read(product)
    with _lock:
        _cache[key] = (now, facts)
    return facts


# ---------- small helpers ----------

_TAG = re.compile(r"\s*\((?:synthetic|demo|simulated)[^)]*\)", re.I)
# 23-Dec (owner): a machined part shows only its own name, never the raw material it is made from:
# 'Ground pump shaft from Shaft FC200 type 2 (synthetic item)' -> 'Ground pump shaft'
MADE_FROM = re.compile(r"\b((?:Finished|Machined|Ground) [a-z -]+?) from [^()]{1,60}\((?:synthetic|demo|simulated) item\)")
_LEAD = re.compile(r"^\s*(?:synthetic|demo|simulated)\s+", re.I)


def plain(text):
    """A name without the generators' tags: 'Synthetic Road Carrier 01' -> 'Road Carrier 01',
    'Gear (synthetic item)' -> 'Gear'; 23-Dec: the stored names' old page name Machine Health -> Machine Maintenance."""
    if text is None:
        return None
    text = str(text).replace("Machine Health", "Machine Maintenance")
    return _LEAD.sub("", _TAG.sub("", MADE_FROM.sub(r"\1", text))).strip() or text


KIND_KEYS = ("source", "kind", "simulated", "synthetic", "data_basis")    # kind fields: kept as they are
_WORD = re.compile(r"\b(?:Synthetic|Simulated|Demo)\s+(?=[A-Z0-9])")   # 'Synthetic Road Carrier 01' (a name)
PHRASES = {"Simulated order cost": "Cost of past production orders",       # recorded values shown as text
           "every simulated order": "every production order"}            # production.WIP_NOTE


def tidy(text):
    """A user-visible text without the generators' tags and name prefixes."""
    for phrase, words in PHRASES.items():
        text = text.replace(phrase, words)
    return _WORD.sub("", _TAG.sub("", MADE_FROM.sub(r"\1", text)))


def clean(value, key=None):
    """The reply with every user-visible string tidied (18-Dec owner rule); kind fields (KIND_KEYS, and the list of
    kind keys under "sources" / "kinds") stay as they are."""
    if key in KIND_KEYS or (key in ("sources", "kinds") and isinstance(value, list)):
        return value
    if isinstance(value, str):
        return tidy(value)
    if isinstance(value, dict):
        return {k: clean(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v, key) for v in value]
    return value


def _num(value):
    try:
        return float(value) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def quarter(month):
    """'2026-10' -> (2026, 3) = FY2627 Q3 (financial year from April)."""
    year, mon = int(month[:4]), int(month[5:7])
    start = year if mon >= 4 else year - 1
    return start, (mon - 4) % 12 // 3 + 1


def label(q, partial=False):
    start, n = q
    return f"FY{start % 100:02d}{(start + 1) % 100:02d} Q{n}" + (" so far" if partial else "")


def _quarter_end_month(q):
    return {1: 6, 2: 9, 3: 12, 4: 3}[q[1]]


def by_quarter(rows, fields, keep=lambda r: True, end=None):
    """({quarter: {field: sum}}, newest quarter partial?) of monthly rows; end = the newest month of all the records
    ('2026-10'): the newest quarter is partial when it holds that month and that month does not close it."""
    out = defaultdict(lambda: defaultdict(float))
    months = set()
    for r in rows:
        month = r.get("month")
        if not month or len(str(month)) < 7 or not keep(r):
            continue
        months.add(str(month)[:7])
        q = quarter(str(month))
        for f in fields:
            out[q][f] += _num(r.get(f))
    if not months:
        return {}, False
    newest = max(months)
    end = max(str(end)[:7], newest) if end else newest
    partial = quarter(newest) == quarter(end) and int(end[5:7]) != _quarter_end_month(quarter(end))
    return dict(out), partial


class Points(list):
    """[(period, value)] with .bases: the records behind each value (said in the present text)."""
    bases = ()


def series(facts, rows, fields, value, *, keep=lambda r: True, base=None, ratio=True):
    """[(quarter label, value)] oldest first (at most QUARTERS) - value(sums) per quarter; a quarter whose base(sums)
    is under MIN_BASE is left out; a partial newest quarter only for ratios (ratio=False drops it)."""
    sums, partial = by_quarter(rows, fields, keep, facts.get("end"))
    qs = sorted(sums)
    if partial and qs and not ratio:
        qs = qs[:-1]
    out, bases = Points(), []
    for q in qs:
        s = sums[q]
        if base is not None and base(s) < MIN_BASE:
            continue
        v = value(s)
        if v is None:
            continue
        out.append((label(q, partial and q == max(sums)), round(v, 2)))
        bases.append(base(s) if base is not None else None)
    out = Points(out[-QUARTERS:])
    out.bases = bases[-QUARTERS:]
    return out


def last_year(rows, fields, keep=lambda r: True):
    """The sums of the last LAST_YEAR quarters (the driver basis)."""
    sums, _partial = by_quarter(rows, fields, keep)
    total = defaultdict(float)
    for q in sorted(sums)[-LAST_YEAR:]:
        for f in fields:
            total[f] += sums[q][f]
    return total


def _recent(rows):
    """The rows of the last LAST_YEAR quarters."""
    qs = sorted({quarter(str(r["month"])) for r in rows if r.get("month")})
    keep = set(qs[-LAST_YEAR:])
    return [r for r in rows if r.get("month") and quarter(str(r["month"])) in keep]


def pct(part, whole):
    return 100.0 * part / whole if whole else None


def fmt(value, unit):
    if value is None:
        return "n/a"
    if unit == "%":
        return f"{value:.2f} %" if 0 < abs(value) < 1 else f"{value:.1f} %"
    if unit == "days":
        return f"{value:.1f} days"
    if unit == "hours":
        return f"{value:.1f} hours"
    if unit == "inr":
        return inr(value)
    return f"{value:,.0f} {unit}"


def inr(value):
    """Money as the pages write it: 'INR 54.77 Cr', 'INR 71.9 L', 'INR 52,300'."""
    v = abs(value)
    sign = "-" if value < 0 else ""
    if v >= 1e7:
        return f"INR {sign}{v / 1e7:,.2f} Cr"
    if v >= 1e5:
        return f"INR {sign}{v / 1e5:,.1f} L"
    return f"INR {sign}{v:,.0f}"


def _cut(text, limit=60):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,-")


# ---------- the analysis block ----------

def diff(value, unit):
    """A difference as words: '4.4 points', '1.3 days', 'INR 2.1 L', '12 runs'."""
    v = abs(value)
    if unit == "%":
        return f"{v:.2f} points" if 0 < v < 1 else f"{v:.1f} points"
    if unit == "days":
        return f"{v:.1f} days"
    if unit == "inr":
        return inr(v)
    return f"{v:,.0f} {unit}"


def build(metric, unit, points, *, better, target=None, target_name="target", band=2.0, flat=0.5,
          reference_name=None, decisions=(), present_extra="", past_extra="", relative=False, noun=None):
    """The analysis block of one stage. points = [(period, value)] oldest first (at least 1). better = 'up' | 'down'.
    target = a stated target / the plan; without one the average of the earlier quarters is the reference.
    relative = amounts and counts (INR, units, lines): flat and band are percent of the reference, not units.
    noun = what the newest value counts ("orders"): the present text says how many records are behind it."""
    if not points:
        return None
    periods = [p for p, _ in points]
    values = [v for _, v in points]
    last, now_period = values[-1], periods[-1]

    def small(change, ref, limit):
        return abs(change) < (abs(ref) * limit / 100.0 if relative else limit)
    # past
    if len(values) >= 2:
        change = values[-1] - values[0]
        quarters = len(values) - 1
        spread = max(values) - min(values)
        if small(change, values[0], flat) and not small(spread, values[0], 4 * flat):
            head = f"{metric} between {fmt(min(values), unit)} and {fmt(max(values), unit)}"
        elif small(change, values[0], flat):
            head = f"{metric} flat near {fmt(last, unit)} over {quarters} quarters"
        else:
            verb = "rose" if change > 0 else "fell"
            size = (f"{abs(pct(change, values[0])):.0f} %" if relative and values[0] else diff(change, unit))
            head = f"{metric} {verb} {size} in {quarters} quarters"
        best = max(points, key=lambda p: p[1] if better == "up" else -p[1])
        worst = min(points, key=lambda p: p[1] if better == "up" else -p[1])
        text = (f"{metric} went from {fmt(values[0], unit)} in {periods[0]} to {fmt(last, unit)} in {now_period}. "
                f"Best quarter {best[0]} at {fmt(best[1], unit)}, weakest {worst[0]} at {fmt(worst[1], unit)}.")
    else:
        head = f"{metric} {fmt(last, unit)} in {now_period}"
        text = f"Only 1 quarter has enough records: {metric.lower()} {fmt(last, unit)} in {now_period}."
    if past_extra:
        text += " " + past_extra
    past = {"headline": _cut(head), "text": text,
            "trend": {"metric": metric, "unit": unit, "points": [{"period": p, "value": v} for p, v in points]}}
    # present
    earlier = values[:-1]
    if target is not None:
        gap = (last - target) if better == "up" else (target - last)
        status = "good" if gap >= 0 else ("watch" if gap >= -band else "act")
        head = f"{metric} {fmt(last, unit)} vs {fmt(target, unit)} {target_name}"
        verdict = (f"at or better than the {target_name}" if gap >= 0 else
                   f"{diff(gap, unit)} {'short of' if better == 'up' else 'over'} the {target_name}")
    elif earlier:
        ref = sum(earlier) / len(earlier)
        worse = (ref - last) if better == "up" else (last - ref)
        worse = 0.0 if small(worse, ref, flat / 2) else worse
        size = (pct(worse, ref) or 0.0) if relative and ref else worse
        status = "good" if worse <= 0 else ("watch" if size <= band else "act")
        name = reference_name or f"its {len(earlier)}-quarter average"
        head = f"{metric} {fmt(last, unit)} vs {fmt(ref, unit)} average"
        amount = f"{abs(size):.0f} %" if relative and ref else diff(worse, unit)
        verdict = (f"better than {name} of {fmt(ref, unit)}" if worse < 0 else
                   f"in line with {name} of {fmt(ref, unit)}" if worse == 0 else
                   f"{amount} {'below' if better == 'up' else 'above'} {name} of {fmt(ref, unit)}")
    else:
        status, head, verdict = "watch", f"{metric} {fmt(last, unit)} in {now_period}", "with no earlier quarter to compare"
    bases = getattr(points, "bases", None) or ()
    behind = f" ({bases[-1]:,.0f} {noun})" if noun and bases and bases[-1] is not None else ""
    text = f"{now_period}: {fmt(last, unit)}{behind}, {verdict}."
    if earlier:
        d = last - earlier[-1]
        if not small(d, earlier[-1], flat):
            text += f" {'Up' if d > 0 else 'Down'} {diff(d, unit)} on {periods[-2]} ({fmt(earlier[-1], unit)})."
        else:
            text += f" About the same as {periods[-2]} ({fmt(earlier[-1], unit)})."
    if present_extra:
        text += " " + present_extra
    present = {"headline": _cut(head), "text": text, "status": status}
    decisions = [d for d in decisions if d][:3]
    if not decisions:
        decisions = [f"Keep {metric.lower()} at {fmt(last, unit)} or better: review it every quarter against "
                     f"{fmt(target if target is not None else last, unit)}."]
    future_head = {"good": f"Hold {metric.lower()} at {fmt(last, unit)}",
                   "watch": f"Close the gap on {metric.lower()}",
                   "act": f"Act on {metric.lower()} now"}[status]
    return {"past": past, "present": present, "future": {"headline": _cut(future_head), "decisions": decisions}}


def kpi_extras(analysis):
    """{"trend": [values], "status"} for the KPI that shows the analysed metric ({} without an analysis)."""
    if not analysis:
        return {}
    points = analysis["past"]["trend"]["points"]
    return {"trend": [p["value"] for p in points], "status": analysis["present"]["status"]}


# ---------- the stages ----------

def _top(counter):
    items = [(k, v) for k, v in counter.items() if k not in (None, "") and v > 0]
    return max(items, key=lambda kv: (kv[1], str(kv[0]))) if items else (None, 0.0)


def rfq(facts):
    """Win rate = won / (won + lost) quotes, by enquiry quarter; target 40 %."""
    rows = facts.get("rfqs") or []
    pts = series(facts, rows, ("won", "decided"), lambda s: pct(s["won"], s["decided"]), base=lambda s: s["decided"],
                 keep=_tag_rfq, ratio=False)      # the newest quarter's quotes are mostly still open
    if not pts:
        return None
    recent = _recent(rows)
    won = sum(_num(r["n"]) for r in recent if r["status"] == "Won")
    lost = sum(_num(r["n"]) for r in recent if r["status"] == "Lost")
    unquoted = sum(_num(r["n"]) for r in recent if r["status"] == "No quote")
    open_ = sum(_num(r["n"]) for r in rows if r["status"] == "Open")
    reasons = defaultdict(float)
    for r in recent:
        if r["status"] == "Lost":
            reasons[r["reason"]] += _num(r["n"])
    reason, k = _top(reasons)
    decisions = []
    rate = pct(won, won + lost)
    if reason and lost:
        new = pct(won + k / 2, won + lost)
        decisions.append(f"Attack '{reason}', the top lost reason ({k:,.0f} of {lost:,.0f} lost quotes in the last "
                         f"{LAST_YEAR} quarters): winning back half lifts their win rate from {rate:.1f} % to "
                         f"~{new:.1f} %.")
    if unquoted and rate is not None:
        decisions.append(f"Quote the {unquoted:,.0f} enquiries left without a quote in the last {LAST_YEAR} quarters: "
                         f"at their {rate:.1f} % win rate that is ~{unquoted * rate / 100:,.0f} more orders.")
    if open_:
        decisions.append(f"Close the {open_:,.0f} open quotes within 14 days - follow up each with the customer.")
    return build("Win rate", "%", pts, noun="decided quotes", better="up", target=TARGETS["win_rate"], band=5.0, decisions=decisions)


def _tag_rfq(r):
    """Adds won / decided to an RFQ row (keep() of series)."""
    n = _num(r.get("n"))
    r["won"] = n if r.get("status") == "Won" else 0.0
    r["decided"] = n if r.get("status") in ("Won", "Lost") else 0.0
    return True


def costing(facts):
    """Average quoted margin % of the quotes, by enquiry quarter; reference = the earlier quarters."""
    rows = facts.get("rfqs") or []
    pts = series(facts, rows, ("margin_sum", "margin_n"), lambda s: s["margin_sum"] / s["margin_n"] if s["margin_n"] else None,
                 base=lambda s: s["margin_n"])
    if not pts:
        return None
    recent = _recent(rows)

    def margin(keep):
        n = sum(_num(r["margin_n"]) for r in recent if keep(r))
        return (sum(_num(r["margin_sum"]) for r in recent if keep(r)) / n if n else None), n
    won, _n = margin(lambda r: r["status"] == "Won")
    price, k = margin(lambda r: r["status"] == "Lost" and r["reason"] == "Price")
    decisions = []
    if won is not None and price is not None and k:
        decisions.append(f"Re-cost the {k:,.0f} quotes lost on price in the last {LAST_YEAR} quarters: they asked "
                         f"{price:.1f} % margin vs {won:.1f} % on won quotes - a quote above {won + 2:.1f} % margin "
                         f"needs a second check.")
    if won is not None:
        decisions.append(f"Use the {won:.1f} % won-quote margin as the floor for new quotes; below it, quote only "
                         f"with a cost estimate from the Cost Estimator.")
    return build("Quoted margin", "%", pts, noun="quotes", better="up", band=1.0, decisions=decisions)


def order(facts):
    """Invoices dated by the real promised date (%), by invoice quarter; target 95 %."""
    rows = facts.get("ships") or []
    pts = series(facts, rows, ("inv_on_time", "inv_judged"), lambda s: pct(s["inv_on_time"], s["inv_judged"]),
                 base=lambda s: s["inv_judged"])
    if not pts:
        return None
    late = defaultdict(float)
    names = {}
    for r in facts.get("customers") or []:
        late[r["customer"]] += _num(r["inv_judged"]) - _num(r["inv_on_time"])
        names[r["customer"]] = r.get("name") or f"customer {r['customer']}"
    judged = sum(_num(r["inv_judged"]) for r in facts.get("customers") or [])
    ok = sum(_num(r["inv_on_time"]) for r in facts.get("customers") or [])
    cust, k = _top(late)
    decisions = []
    if cust is not None and judged:
        now, new = pct(ok, judged), pct(ok + k, judged)
        decisions.append(f"{plain(names[cust])} has {k:,.0f} of the {judged - ok:,.0f} "
                         f"late invoices in the last 12 months: plan its orders against the promised date "
                         f"first - on time would rise from {now:.1f} % to ~{new:.1f} %.")
    sales = facts.get("sales") or []
    units = series(facts, sales, ("qty",), lambda s: s["qty"], ratio=False) if facts.get("product") else []
    extra = ""
    if len(units) >= 2:
        extra = f"Customers ordered {units[-1][1]:,.0f} units in {units[-1][0]} vs {units[-2][1]:,.0f} in {units[-2][0]}."
    decisions.append("Confirm a promised date only after checking the free capacity of the final assembly bench: "
                     f"every late invoice is a late customer ({fmt(pts[-1][1], '%')} on time now).")
    return build("Invoiced by the promised date", "%", pts, noun="invoices", better="up", target=TARGETS["on_time"], band=5.0,
                 decisions=decisions, past_extra=extra)


def _vendor(facts, code):
    return plain((facts.get("names") or {}).get("vendor", {}).get(code)) or code


def procurement(facts):
    """Supplier lines received by the due date (%), by order quarter; target 95 %."""
    rows = facts.get("pos") or []
    pts = series(facts, rows, ("on_time", "received"), lambda s: pct(s["on_time"], s["received"]),
                 base=lambda s: s["received"], ratio=False)
    if not pts:
        return None
    late = defaultdict(float)
    for r in _recent(rows):
        late[r["vendor"]] += _num(r["received"]) - _num(r["on_time"])
    tot = last_year(rows, ("on_time", "received"))
    vendor, k = _top(late)
    decisions = []
    if vendor is not None and tot["received"]:
        decisions.append(f"{_vendor(facts, vendor)} delivered {k:,.0f} of the {tot['received'] - tot['on_time']:,.0f} "
                         f"late lines in the last {LAST_YEAR} quarters: agree a delivery plan with it or move half of "
                         f"its orders - on time would rise from {pct(tot['on_time'], tot['received']):.1f} % to "
                         f"~{pct(tot['on_time'] + k / 2, tot['received']):.1f} %.")
    open_lines = sum(_num(r["n_lines"]) - _num(r["received"]) for r in rows)
    if open_lines:
        decisions.append(f"Expedite the {open_lines:,.0f} purchase order lines not received yet.")
    return build("Received by the due date", "%", pts, noun="lines received", better="up", target=TARGETS["on_time"], band=5.0,
                 decisions=decisions)


def purchasing(facts):
    """Average supplier lead time (order -> first receipt, days) against the planned lead time (due - order)."""
    rows = facts.get("pos") or []
    pts = series(facts, rows, ("lead_days", "received"), lambda s: s["lead_days"] / s["received"] if s["received"] else None,
                 base=lambda s: s["received"], ratio=False)
    if not pts:
        return None
    tot = last_year(rows, ("lead_days", "plan_days", "received"))
    plan = tot["plan_days"] / tot["received"] if tot["received"] else None
    by = defaultdict(lambda: [0.0, 0.0])
    for r in _recent(rows):
        by[r["vendor"]][0] += _num(r["lead_days"])
        by[r["vendor"]][1] += _num(r["received"])
    decisions = []
    avg = tot["lead_days"] / tot["received"] if tot["received"] else None
    slow = [(v, d / n, n) for v, (d, n) in by.items() if n >= MIN_BASE]
    if avg is not None and len(slow) >= 2:
        v, days, n = max(slow, key=lambda x: (x[1], str(x[0])))
        others = (tot["lead_days"] - days * n) / (tot["received"] - n) if tot["received"] > n else avg
        new = (tot["lead_days"] - 0.5 * n * days + 0.5 * n * others) / tot["received"]
        decisions.append(f"{_vendor(facts, v)} is the slowest supplier ({days:.1f} days on {n:,.0f} lines): cutting its "
                         f"share by half would bring the average lead time from {avg:.1f} to ~{new:.1f} days.")
    if plan is not None and avg is not None and avg > plan:
        decisions.append(f"Order {avg - plan:.1f} days earlier than today, or plan with {avg:.1f} days instead of "
                         f"{plan:.1f}, so material arrives before the planned start.")
    return build("Supplier lead time", "days", pts, noun="lines received", better="down",
                 target=round(plan, 1) if plan is not None else None, target_name="plan", band=2.0, flat=0.5,
                 decisions=decisions)


def raw_material(facts):
    """Rejected at incoming inspection (% of the delivered quantity), by order quarter; reference = earlier quarters."""
    rows = facts.get("pos") or []
    pts = series(facts, rows, ("rejected", "delivered"), lambda s: pct(s["rejected"], s["delivered"]),
                 base=lambda s: s["delivered"], ratio=False)
    if not pts:
        return None
    by = defaultdict(lambda: [0.0, 0.0])
    for r in _recent(rows):
        by[r["vendor"]][0] += _num(r["rejected"])
        by[r["vendor"]][1] += _num(r["delivered"])
    tot = last_year(rows, ("rejected", "delivered"))
    decisions = []
    worst = [(v, pct(rj, d), rj) for v, (rj, d) in by.items() if d and rj > 0]
    if worst and tot["delivered"]:
        v, rate, rj = max(worst, key=lambda x: (x[2], str(x[0])))
        decisions.append(f"{_vendor(facts, v)} caused {rj:,.0f} of the {tot['rejected']:,.0f} rejected units "
                         f"({rate:.2f} % of its deliveries): ask for its corrective action - without them the "
                         f"rejection would drop from {pct(tot['rejected'], tot['delivered']):.2f} % to "
                         f"~{pct(tot['rejected'] - rj, tot['delivered']):.2f} %.")
    else:
        decisions.append(f"Keep the incoming inspection plan: 0 units were rejected in the last {LAST_YEAR} quarters.")
    return build("Incoming rejection", "%", pts, noun="units delivered", better="down", band=0.5, flat=0.05, decisions=decisions)


_LEVEL_WORDS = {"Finished product": "final assembly", "Subassembly": "subassembly", "Machined component": "machining"}




def planning(facts):
    """Production orders finished by the planned finish (%), by order quarter; target 95 %."""
    rows = facts.get("orders") or []
    pts = series(facts, rows, ("on_time", "judged"), lambda s: pct(s["on_time"], s["judged"]), base=lambda s: s["judged"])
    if not pts:
        return None
    by = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in _recent(rows):
        by[r["level"]][0] += _num(r["judged"]) - _num(r["on_time"])
        by[r["level"]][1] += _num(r["late_hours"])
        by[r["level"]][2] += _num(r["judged"])
    tot = last_year(rows, ("on_time", "judged"))
    decisions = []
    late = [(lv, n, h) for lv, (n, h, _j) in by.items() if n > 0]
    if late and tot["judged"]:
        lv, n, h = max(late, key=lambda x: (x[1], x[0]))
        decisions.append(f"{_LEVEL_WORDS.get(lv, lv).capitalize()} has {n:,.0f} of the "
                         f"{tot['judged'] - tot['on_time']:,.0f} late orders (average {h / n:.1f} hours late): add "
                         f"{h / n:.0f} hours of buffer to its planned time or a shift - on time would rise from "
                         f"{pct(tot['on_time'], tot['judged']):.1f} % to ~{pct(tot['on_time'] + n / 2, tot['judged']):.1f} % "
                         f"if half were in time.")
    supply = last_year(facts.get("pos") or [], ("on_time", "received"))
    if supply["received"]:
        decisions.append(f"Release orders only when their material is in: just {pct(supply['on_time'], supply['received']):.1f} % "
                         f"of the supplier lines arrived by the due date in the last {LAST_YEAR} quarters.")
    return build("Orders finished on time", "%", pts, noun="orders finished", better="up", target=TARGETS["on_time"], band=5.0,
                 decisions=decisions)


def _defects(facts, level=None, field="ncs"):
    """(name, ncs, qty, all ncs) of the top defect of the last LAST_YEAR quarters (at one order level) by field
    ('ncs' = most non-conformances, 'scrap_qty' = most units scrapped; qty is that field's quantity)."""
    by = defaultdict(lambda: [0.0, 0.0, "", 0.0])
    for r in _recent(facts.get("ncs") or []):
        if level and r["level"] != level:
            continue
        by[r["code"]][0] += _num(r["ncs"])
        by[r["code"]][1] += _num(r["qty"] if field == "ncs" else r.get(field))
        by[r["code"]][2] = r.get("name") or r["code"]
    by = {k: v for k, v in by.items() if v[1] > 0}
    if not by:
        return None
    code, (n, qty, name, _x) = max(by.items(), key=lambda kv: ((kv[1][0] if field == "ncs" else kv[1][1]), kv[0]))
    return f"{code} {plain(name)}", n, qty, sum(v[0] for v in by.values())


def production_stage(facts):
    """First-pass yield = (good - reworked) / started units, all order levels, by order quarter; target 97 %."""
    rows = facts.get("orders") or []
    pts = series(facts, rows, ("good", "rework", "started"), lambda s: pct(s["good"] - s["rework"], s["started"]),
                 base=lambda s: s["started"])
    if not pts:
        return None
    tot = last_year(rows, ("good", "rework", "started"))
    decisions = []
    top = _defects(facts)
    if top and tot["started"]:
        name, n, qty, all_n = top
        decisions.append(f"Fix '{name}', the top defect ({n:,.0f} of {all_n:,.0f} non-conformances, {qty:,.0f} units in "
                         f"the last {LAST_YEAR} quarters): halving it lifts first-pass yield by up to "
                         f"{100 * qty / 2 / tot['started']:.2f} points.")
    if tot["rework"]:
        decisions.append(f"Cut rework: {tot['rework']:,.0f} reworked units in the last {LAST_YEAR} quarters cost "
                         f"{pct(tot['rework'], tot['started']):.2f} points of first-pass yield.")
    return build("First-pass yield", "%", pts, noun="units started", better="up", target=TARGETS["first_pass_yield"], band=1.0, flat=0.2,
                 decisions=decisions)


def scrap(facts, level=None, metric="Scrap rate"):
    """Scrapped / started units (%), by order quarter (one order level or all); target <= 2 %."""
    rows = facts.get("orders") or []
    keep = (lambda r: r["level"] == level) if level else (lambda r: True)
    pts = series(facts, rows, ("scrap", "started"), lambda s: pct(s["scrap"], s["started"]), keep=keep,
                 base=lambda s: s["started"])
    if not pts:
        return None
    tot = last_year(rows, ("scrap", "started"), keep)
    decisions = []
    top = _defects(facts, level, "scrap_qty")
    if top and tot["started"] and tot["scrap"]:
        name, n, qty, all_n = top
        qty = min(qty, tot["scrap"])
        decisions.append(f"Stop '{name}' first: it scrapped {qty:,.0f} of the {tot['scrap']:,.0f} scrapped units in "
                         f"the last {LAST_YEAR} quarters - halving it cuts scrap from "
                         f"{pct(tot['scrap'], tot['started']):.2f} % to ~{pct(tot['scrap'] - qty / 2, tot['started']):.2f} %.")
    if tot["scrap"]:
        decisions.append(f"Review the {tot['scrap']:,.0f} scrapped units of the last {LAST_YEAR} quarters by operation "
                         f"and add a first-piece check where most of them start.")
    return build(metric, "%", pts, better="down", target=TARGETS["scrap"], noun="units started", band=0.5, flat=0.1, decisions=decisions)


def finished_goods(facts):
    return scrap(facts, FINISHED, "Final assembly scrap")


def _carrier_rows(facts):
    return facts.get("ships") or []


def shipment(facts):
    """Days from the invoice to the dispatch (average), by invoice quarter; reference = earlier quarters."""
    rows = _carrier_rows(facts)
    pts = series(facts, rows, ("ship_days", "shipped"), lambda s: s["ship_days"] / s["shipped"] if s["shipped"] else None,
                 base=lambda s: s["shipped"])
    if not pts:
        return None
    by = defaultdict(lambda: [0.0, 0.0])
    for r in _recent(rows):
        by[r["carrier"]][0] += _num(r["ship_days"])
        by[r["carrier"]][1] += _num(r["shipped"])
    rates = [(c, d / n, n) for c, (d, n) in by.items() if n >= MIN_BASE]
    decisions = []
    if len(rates) >= 2:
        slow, fast = max(rates, key=lambda x: (x[1], str(x[0]))), min(rates, key=lambda x: (x[1], str(x[0])))
        if slow[1] - fast[1] >= 0.1:
            decisions.append(f"{plain(slow[0])} takes {slow[1]:.1f} days from invoice to dispatch vs {fast[1]:.1f} "
                             f"for {plain(fast[0])}: book it at invoicing - matching the fastest saves "
                             f"{slow[1] - fast[1]:.1f} days on {slow[2]:,.0f} shipments a year.")
    decisions.append(f"Pack at the final release, not at invoicing: dispatch the same day as the invoice "
                     f"(today {pts[-1][1]:.1f} days).")
    return build("Invoice to dispatch", "days", pts, noun="shipments", better="down", band=0.5, flat=0.1, decisions=decisions)


def delivery(facts):
    """Shipments delivered by the promised date (% of delivered), by invoice quarter; target 95 %."""
    rows = _carrier_rows(facts)
    pts = series(facts, rows, ("on_time", "delivered"), lambda s: pct(s["on_time"], s["delivered"]),
                 base=lambda s: s["delivered"])
    if not pts:
        return None
    by = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in _recent(rows):
        by[r["carrier"]][0] += _num(r["delivered"]) - _num(r["on_time"])
        by[r["carrier"]][1] += _num(r["late_days"])
        by[r["carrier"]][2] += _num(r["delivered"])
    tot = last_year(rows, ("on_time", "delivered", "late_days"))
    decisions = []
    late = [(c, n, d, all_) for c, (n, d, all_) in by.items() if n > 0]
    if late and tot["delivered"]:
        c, n, d, all_ = max(late, key=lambda x: (x[1], str(x[0])))
        decisions.append(f"{plain(c)} delivered {n:,.0f} of the {tot['delivered'] - tot['on_time']:,.0f} late "
                         f"shipments ({d / n:.1f} days late on average): agree a delivery-time clause - halving its "
                         f"late ones lifts on time from {pct(tot['on_time'], tot['delivered']):.1f} % to "
                         f"~{pct(tot['on_time'] + n / 2, tot['delivered']):.1f} %.")
    if tot["delivered"] > tot["on_time"]:
        avg = tot["late_days"] / (tot["delivered"] - tot["on_time"])
        decisions.append(f"Dispatch {avg:.0f} days earlier for the late lanes: late shipments arrive {avg:.1f} days "
                         f"after the promised date on average.")
    return build("Delivered on time", "%", pts, noun="deliveries", better="up", target=TARGETS["on_time"], band=5.0,
                 decisions=decisions)


def bom(facts):
    """Material cost against plan (actual / planned - 1, %) of the finished orders, by order quarter; target 0 %."""
    rows = facts.get("orders") or []
    keep = lambda r: r["level"] == FINISHED       # noqa: E731 - the finished order's material holds the whole tree's
    pts = series(facts, rows, ("act_mat", "plan_mat"), lambda s: pct(s["act_mat"] - s["plan_mat"], s["plan_mat"]),
                 keep=keep, base=lambda s: 1e9 if s["plan_mat"] else 0)
    if not pts:
        return None
    tot = last_year(rows, ("act_mat", "plan_mat"), keep)
    decisions = []
    items = [(r["item_code"], r.get("name"), _num(r["cost"]) - _num(r["std"])) for r in facts.get("items") or []
             if _num(r["std"]) > 0]
    over = [x for x in items if x[2] > 0]
    if over and tot["plan_mat"]:
        code, name, extra = max(over, key=lambda x: (x[2], x[0]))
        decisions.append(f"{code} {plain(name) or ''} costs {inr(extra)} over standard: renegotiate its price or "
                         f"re-quote it - that alone moves material cost by {100 * extra / tot['plan_mat']:.1f} points "
                         f"of plan.".replace("  ", " "))
    diff = tot["act_mat"] - tot["plan_mat"]
    if tot["plan_mat"] and diff > 0:
        decisions.append(f"Check the bought items issued above their standard price: the last {LAST_YEAR} quarters ran "
                         f"{inr(diff)} ({pct(diff, tot['plan_mat']):.1f} %) over the planned material cost.")
    elif tot["plan_mat"]:
        decisions.append(f"Lower the standard material cost: the last {LAST_YEAR} quarters ran {inr(-diff)} "
                         f"({pct(-diff, tot['plan_mat']):.1f} %) under plan, so quotes carry cost that is not spent.")
    return build("Material cost vs plan", "%", pts, better="down", target=0.0, target_name="plan", band=2.0, flat=0.3,
                 decisions=decisions)


def operations(facts):
    """Time used against plan (actual / planned minutes, %), by order quarter; target 100 % (the plan)."""
    rows = facts.get("logs") or []
    if rows:
        pts = series(facts, rows, ("actual", "planned"), lambda s: pct(s["actual"], s["planned"]), base=lambda s: s["planned"])
        by = defaultdict(lambda: [0.0, 0.0, 0.0])
        for r in _recent(rows):
            by[r["wc"]][0] += _num(r["actual"]) - _num(r["planned"])
            by[r["wc"]][1] += _num(r["downtime"])
            by[r["wc"]][2] += _num(r["planned"])
        tot = last_year(rows, ("actual", "planned"))
        decisions = []
        over = [(wc, e, d) for wc, (e, d, _p) in by.items() if e > 0]
        if over and tot["planned"]:
            wc, e, d = max(over, key=lambda x: (x[1], x[0]))
            name = (plain((facts.get("names") or {}).get("wc", {}).get(wc)) or "").split(" (")[0]
            cause = (f"cut its {d:,.0f} minutes of downtime first" if d >= 0.25 * e else
                     "re-time its standard minutes or find why each job runs long")
            decisions.append(f"{wc} {name} used {e:,.0f} minutes over plan in the last {LAST_YEAR} quarters: {cause} - "
                             f"halving its overrun brings time used from {pct(tot['actual'], tot['planned']):.1f} % to "
                             f"~{pct(tot['actual'] - e / 2, tot['planned']):.1f} % of plan.".replace("  ", " "))
        return build("Time used vs plan", "%", pts, better="down", target=100.0, target_name="plan", band=5.0,
                     decisions=decisions)
    rows = facts.get("orders") or []
    pts = series(facts, rows, ("act_op", "plan_op"), lambda s: pct(s["act_op"], s["plan_op"]),
                 base=lambda s: 1e9 if s["plan_op"] else 0)
    if not pts:
        return None
    tot = last_year(rows, ("act_op", "plan_op"))
    decisions = [f"The operations cost {inr(tot['act_op'] - tot['plan_op'])} more than planned in the last {LAST_YEAR} "
                 f"quarters ({pct(tot['act_op'], tot['plan_op']):.1f} % of plan): start with the operation with the "
                 f"largest overrun."] if tot["plan_op"] and tot["act_op"] > tot["plan_op"] else []
    return build("Operation cost vs plan", "%", pts, better="down", target=100.0, target_name="plan", band=5.0,
                 decisions=decisions)


STAGES = {"rfq": rfq, "costing": costing, "order": order, "procurement": procurement, "planning": planning,
          "production": production_stage, "shipment": shipment, "delivery": delivery}
FLOW = {"raw_material": raw_material, "purchasing": purchasing, "bom": bom, "operations": operations,
        "finished_goods": finished_goods}


def for_key(key, facts):
    """The analysis of a lifecycle stage / flow step (None without numbers or for an unknown key); a rule that fails
    on surprising numbers is logged and gives None - it never breaks the page."""
    rule = STAGES.get(key) or FLOW.get(key)
    if rule is None or not facts:
        return None
    try:
        return rule(facts)
    except Exception:
        log.exception("Stage analysis: the rule %s failed", key)
        return None
