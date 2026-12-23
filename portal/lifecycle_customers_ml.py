"""The customer ML popups of the Product Lifecycle page (22-Dec, owner's request items 2, 4 and 5): opened from the ML
blocks of a stage popup (lifecycle_v2.ML_AT: segments at RFQ / Order, the demand forecast at Order / Planning,
cross-sell at RFQ). Read-only and rule-based: fixed SQL with driver parameters (lifecycle_v2_sql.rows ->
warehouse.run_select_params), no AI call, nothing written, no new ML run - only the existing ml_* result tables and
the real invoices / customers.

GET /api/lifecycle/v2/ml/segments?{scope}[&segment=<name>][&customer=<code>]
    the customer segments (ml_customer_segments): overview of the 5 groups -> one segment's customers -> one customer
GET /api/lifecycle/v2/ml/buyers?{scope}[&item=<product code>][&customer=<code>]
    who is likely to buy which product next: the ML demand forecast (ml_demand_forecast, units per calendar month), the
    ML sales forecast per customer (ml_sales_forecast CUSTOMER rows, INR per sales month) and each customer-product
    pair's own repeat interval (a rule: last purchase + average days between purchases, >= MIN_BUYS purchase dates)
GET /api/lifecycle/v2/ml/basket?{scope}[&rule=<A>~<B>][&customer=<code>]
    market basket: the cross-sell rules (ml_cross_sell: A -> B, support, confidence, lift) and the customers who
    bought A but never B (the customers to offer B)
scope = the Lifecycle scope (lifecycle_v2.parse_scope: product= | line= | so=[&fy=]); a product scope narrows each
model to that product's customers / rules; an order line opens on its customer when no customer= is given.
23-Dec (the page follows ONE pump): with a product in scope the segments count the customers who were invoiced this
product, and their sales, invoices, recency and tenure are those of this product (own_seg_* reads). The ML sales forecast per customer
(all products together) is left out of the buyers overview, a customer's offers are the rules with this product, and a
customer's own figures for everything it buys say "all products".

Reply (every model): {"ready", "error", "model", "scope", "as_of", "basis_labels",
  "view": {"level": "overview" | "segment" | "item" | "rule" | "customer", "key", "title", "crumbs": [{label, params}]},
  "run": {"run_at", "data_to", "validation", "method"},
  "kpis": [kpi (lifecycle_v2.kpi) <= 5],
  "charts": [chart], chart = {"key", "type": "bars" | "trend" | "scatter" | "heatmap", "title", "unit", "basis",
      "note", ...} - bars: categories, series [{name, basis, values}], horizontal, targets [params | None];
      trend: categories, series [{name, basis, values, dashed}], band {low, high} | None;
      scatter: x {label, unit}, y {label, unit}, points [{x, y, size, label, group, params}];
      heatmap: rows, cols, row_targets, cells [[col, row, value]]
  "items": {"title", "kind", "total", "rows": [{key, label, sub, kpi, params, badges}]},
  "across": [{label, params, kpi, current}], "through": [{label, href, page}],
  "notes": [str], "missing": [str], "source": {"tables": [...]}}
"params" are the popup's own query values (segment / item / rule / customer) the frontend sends back with the scope:
drill DOWN = a row / bar / point, drill UP = a crumb, drill ACROSS = another segment / product / rule (or the same
customer in another of the three popups), drill THROUGH = Knowledge graph / Assistant only (lifecycle_v2.PAGE_PATHS).
Errors as lifecycle_v2: BadRequest (400), NotFound (404), Unavailable (503).
"""
import datetime
import logging
import re
import statistics
import threading
import time

from . import lifecycle_v2 as v2
from . import lifecycle_v2_sql as q
from .lifecycle import BadRequest, NotFound
from .rag import agent

log = logging.getLogger(__name__)

MODELS = ("segments", "buyers", "basket")
SEGMENTS = ("Big regular buyers", "Regular buyers", "Occasional buyers", "New customers", "Lapsed")
MIN_BUYS = 3            # purchase dates a customer-product pair needs for a repeat interval
HORIZON_DAYS = 92       # "the next 3 months" after the data end
HISTORY_MONTHS = 12
EARLIEST = datetime.date(2000, 1, 1)
LIST_ROWS = 25
SCATTER_POINTS = 150
TOP_RULES = 12
CACHE_SECONDS = 300
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,29}")
BAD_SEGMENT = "Choose a segment: " + ", ".join(SEGMENTS) + "."
BAD_CODE = "A {name} is up to 30 letters, digits or - . _ /."
BAD_RULE = "Give rule=<product A>~<product B>, e.g. rule=FG00006~FG00002."
NO_CUSTOMER = "There is no customer {code}."
NO_RULE = "There is no cross-sell rule {a} -> {b}."
SEGMENTS_MISSING = "The customer segments (ml_customer_segments) are not there yet (manage.py run_ml)."
RULES_MISSING = "The cross-sell rules (ml_cross_sell) are not there yet (manage.py run_ml)."
TITLES = {"segments": "Customer segments", "buyers": "Future buyers (time series forecast)",
          "basket": "Market basket - buy-together offers"}
SCENARIO = {"segments": "customer_segments", "buyers": "demand_forecast", "basket": "cross_sell"}
METHOD = {
    "segments": "Clustering of every invoiced customer by recency, invoices, sales and tenure (ml_customer_segments); "
                "a segment describes buying behaviour, it does not predict an order.",
    "buyers": f"Who and what: each customer-product pair with at least {MIN_BUYS} purchase dates - next purchase = "
              "last purchase + its average days between purchases, units / value = its average per purchase (a rule). "
              "How much: the ML demand forecast (units per calendar month) and the ML sales forecast per customer "
              "(INR per sales month, 21st - 20th).",
    "basket": "Rules A -> B mined from the invoices (each invoice one basket): support = share of all invoices with "
              "both, confidence = share of A's invoices that also had B, lift = how many times more often than "
              "chance. Customers to offer = bought A, never B. Expected value = customers to offer x B's average "
              "value per invoice x confidence (an estimate).",
}

# ---------------------------------------------------------------------------------------------- the fixed SQL
# {scope} = a fixed filter of the scope (see _filters); {ids} = n driver placeholders. User text is never SQL.
SQL = {
    "seg_summary": "SELECT g.segment_no AS no, g.segment_name AS segment, COUNT(*) AS customers, SUM(g.sales_inr) AS "
                   "sales, SUM(g.invoices) AS invoices, AVG(g.recency_days) AS recency, AVG(g.tenure_days) AS tenure "
                   "FROM ml_customer_segments g WHERE {scope} GROUP BY g.segment_no, g.segment_name "
                   "ORDER BY g.segment_no",
    "seg_customers": "SELECT g.customer_id, g.customer_code AS code, g.customer_name AS name, g.recency_days AS "
                     "recency, g.invoices AS invoices, g.sales_inr AS sales, g.tenure_days AS tenure, "
                     "g.first_invoice_date AS first_inv, g.last_invoice_date AS last_inv, c.state AS state, "
                     "c.city AS city FROM ml_customer_segments g LEFT JOIN dim_customers c ON c.customer_id = "
                     "g.customer_id WHERE g.segment_name = %s AND ({scope}) ORDER BY g.sales_inr DESC, "
                     "g.customer_code LIMIT %s",
    "seg_states": "SELECT COALESCE(c.state, '') AS state, COUNT(*) AS customers, SUM(g.sales_inr) AS sales "
                  "FROM ml_customer_segments g LEFT JOIN dim_customers c ON c.customer_id = g.customer_id "
                  "WHERE g.segment_name = %s AND ({scope}) GROUP BY COALESCE(c.state, '') ORDER BY sales DESC LIMIT 8",
    "cust_head": "SELECT c.customer_id AS customer_id, c.customer_code AS code, c.customer_name AS name, c.state AS "
                 "state, c.city AS city, c.country AS country FROM dim_customers c WHERE c.customer_code = %s "
                 "AND c.customer_id > 0 LIMIT 1",
    "cust_segment": "SELECT g.segment_name AS segment, g.recency_days AS recency, g.invoices AS invoices, "
                    "g.sales_inr AS sales, g.tenure_days AS tenure FROM ml_customer_segments g "
                    "WHERE g.customer_id = %s",
    "cust_months": "SELECT dc.sales_period_start AS start, dc.sales_month AS month, SUM(f.net_taxable_value) AS sales, "
                   "COUNT(DISTINCT f.invoice_number) AS invoices FROM fact_invoice_lines f JOIN dim_calendar dc ON "
                   "dc.date_id = f.invoice_date_id WHERE f.customer_id = %s AND f.invoice_date >= %s AND "
                   "f.invoice_date <= %s GROUP BY dc.sales_period_start, dc.sales_month ORDER BY dc.sales_period_start",
    "cust_forecast": "SELECT x.period_start AS start, x.sales_month AS month, x.forecast_inr AS value FROM "
                     "ml_sales_forecast x WHERE x.level = 'CUSTOMER' AND x.customer_id = %s ORDER BY x.period_start",
    "cust_products": "SELECT MAX(p.product_code) AS code, MAX(p.product_description) AS description, "
                     "SUM(f.net_quantity) AS units, SUM(f.net_taxable_value) AS sales, COUNT(DISTINCT "
                     "f.invoice_number) AS invoices, MAX(f.invoice_date) AS last_buy FROM fact_invoice_lines f "
                     "JOIN dim_products p ON p.product_id = f.product_id WHERE f.customer_id = %s AND "
                     "f.invoice_date <= %s AND f.product_id > 0 GROUP BY f.product_id ORDER BY sales DESC LIMIT 10",
    "cust_invoices": "SELECT f.invoice_number AS invoice, MAX(f.invoice_date) AS day, MAX(f.so_number) AS so_number, "
                     "COUNT(*) AS n_lines, SUM(f.net_taxable_value) AS value FROM fact_invoice_lines f WHERE "
                     "f.customer_id = %s AND f.invoice_date <= %s AND f.document_type = 'INVOICE' "
                     "GROUP BY f.invoice_number ORDER BY day DESC, invoice DESC LIMIT 8",
    "demand": "SELECT d.month_start AS month_start, SUM(d.forecast_units) AS units, SUM(d.low_units) AS low, "
              "SUM(d.high_units) AS high FROM ml_demand_forecast d WHERE {scope} GROUP BY d.month_start "
              "ORDER BY d.month_start",
    "units_history": "SELECT SUBSTR(CAST(f.invoice_date AS CHAR), 1, 7) AS month, SUM(f.quantity) AS units FROM "
                     "fact_invoice_lines f WHERE f.document_type = 'INVOICE' AND f.invoice_date >= %s AND "
                     "f.invoice_date <= %s AND f.product_id > 0{scope} GROUP BY SUBSTR(CAST(f.invoice_date AS CHAR), "
                     "1, 7) ORDER BY month",
    "repeat": "SELECT f.customer_id AS customer_id, f.product_id AS product_id, MAX(c.customer_code) AS customer_code, "
              "MAX(c.customer_name) AS customer_name, MAX(c.state) AS state, MAX(p.product_code) AS product_code, "
              "MAX(p.product_description) AS description, COUNT(DISTINCT f.invoice_date) AS buys, "
              "MIN(f.invoice_date) AS first_buy, MAX(f.invoice_date) AS last_buy, SUM(f.quantity) AS units, "
              "SUM(f.net_taxable_value) AS value FROM fact_invoice_lines f LEFT JOIN dim_customers c ON "
              "c.customer_id = f.customer_id LEFT JOIN dim_products p ON p.product_id = f.product_id WHERE "
              "f.document_type = 'INVOICE' AND f.invoice_date <= %s AND f.customer_id > 0 AND f.product_id > 0"
              "{scope} GROUP BY f.customer_id, f.product_id HAVING COUNT(DISTINCT f.invoice_date) >= %s",
    "cust_fc_top": "SELECT x.customer_id AS customer_id, MAX(x.customer_code) AS code, MAX(x.customer_name) AS name, "
                   "SUM(x.forecast_inr) AS value FROM ml_sales_forecast x WHERE x.level = 'CUSTOMER' AND "
                   "x.horizon_months <= 3{scope} GROUP BY x.customer_id ORDER BY value DESC LIMIT 10",
    "cust_fc_next": "SELECT COUNT(*) AS n, SUM(x.forecast_inr) AS value, MAX(x.sales_month) AS month FROM "
                    "ml_sales_forecast x WHERE x.level = 'CUSTOMER' AND x.horizon_months = 1 AND "
                    "x.forecast_inr > 0{scope}",
    "rules": "SELECT x.product_id AS a_id, x.product_code AS a, x.product_description AS a_desc, "
             "x.suggested_product_id AS b_id, x.suggested_code AS b, x.suggested_description AS b_desc, "
             "x.support_pct AS support, x.confidence_pct AS confidence, x.lift AS lift, x.pair_invoices AS pairs, "
             "x.product_invoices AS a_invoices, x.evidence AS evidence, x.rule_score AS score FROM ml_cross_sell x "
             "WHERE {scope} ORDER BY x.rule_score DESC, x.product_code, x.suggestion_rank LIMIT %s",
    "rule_one": "SELECT x.product_id AS a_id, x.product_code AS a, x.product_description AS a_desc, "
                "x.suggested_product_id AS b_id, x.suggested_code AS b, x.suggested_description AS b_desc, "
                "x.support_pct AS support, x.confidence_pct AS confidence, x.lift AS lift, x.pair_invoices AS pairs, "
                "x.product_invoices AS a_invoices, x.evidence AS evidence, x.rule_score AS score FROM ml_cross_sell x "
                "WHERE x.product_code = %s AND x.suggested_code = %s LIMIT 1",
    "rule_count": "SELECT COUNT(*) AS n, SUM(CASE WHEN x.evidence = 'strong' THEN 1 ELSE 0 END) AS strong, "
                  "COUNT(DISTINCT x.product_code) AS products FROM ml_cross_sell x WHERE {scope}",
    "basket_buyers": "SELECT f.customer_id AS customer_id, f.product_id AS product_id, MAX(c.customer_code) AS code, "
                     "MAX(c.customer_name) AS name, MAX(c.state) AS state, COUNT(DISTINCT f.invoice_number) AS "
                     "invoices, SUM(f.quantity) AS units, SUM(f.net_taxable_value) AS value, MAX(f.invoice_date) AS "
                     "last_buy FROM fact_invoice_lines f LEFT JOIN dim_customers c ON c.customer_id = f.customer_id "
                     "WHERE f.document_type = 'INVOICE' AND f.invoice_date <= %s AND f.customer_id > 0 AND "
                     "f.product_id IN ({ids}) GROUP BY f.customer_id, f.product_id",
    "cust_rules": "SELECT x.product_id AS a_id, x.product_code AS a, x.product_description AS a_desc, "
                  "x.suggested_product_id AS b_id, x.suggested_code AS b, x.suggested_description AS b_desc, "
                  "x.support_pct AS support, x.confidence_pct AS confidence, x.lift AS lift, x.pair_invoices AS pairs, "
                  "x.product_invoices AS a_invoices, x.evidence AS evidence, x.rule_score AS score FROM ml_cross_sell x "
                  "WHERE x.product_id IN (SELECT f.product_id FROM fact_invoice_lines f WHERE f.customer_id = %s AND "
                  "f.document_type = 'INVOICE' AND f.invoice_date <= %s) AND x.suggested_product_id NOT IN (SELECT "
                  "f2.product_id FROM fact_invoice_lines f2 WHERE f2.customer_id = %s){scope} ORDER BY x.rule_score DESC "
                  "LIMIT 10",
}
# 23-Dec: the segments of one product's customers - the same reads over this product's invoices only (parameters: the data
# end twice and the product, before the read's own)
_OWN_SEGMENTS = (
    "FROM (SELECT s.segment_no, s.segment_name, s.customer_id, s.customer_code, s.customer_name, b.sales AS sales_inr, "
    "b.invoices, DATEDIFF(%s, b.last_day) AS recency_days, DATEDIFF(b.last_day, b.first_day) AS tenure_days, "
    "b.first_day AS first_invoice_date, b.last_day AS last_invoice_date FROM ml_customer_segments s JOIN "
    "(SELECT f.customer_id, SUM(f.net_taxable_value) AS sales, COUNT(DISTINCT CASE WHEN f.document_type = 'INVOICE' "
    "THEN f.invoice_number END) AS invoices, MIN(f.invoice_date) AS first_day, MAX(f.invoice_date) AS last_day "
    "FROM fact_invoice_lines f WHERE f.invoice_date <= %s AND f.product_id = %s GROUP BY f.customer_id) b "
    "ON b.customer_id = s.customer_id) g ")
SQL.update({f"own_{name}": SQL[name].replace("FROM ml_customer_segments g ", _OWN_SEGMENTS)
            for name in ("seg_summary", "seg_customers", "seg_states")})
TABLES = {"segments": ["ml_customer_segments", "dim_customers", "fact_invoice_lines", "ml_sales_forecast"],
          "buyers": ["ml_demand_forecast", "ml_sales_forecast", "fact_invoice_lines", "dim_customers", "dim_products"],
          "basket": ["ml_cross_sell", "fact_invoice_lines", "dim_customers"]}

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


def sql_text(name, scope="1 = 1", ids=0):
    """The fixed SQL of a read with its scope filter and n IN placeholders."""
    return SQL[name].format(scope=scope, ids=", ".join(["%s"] * ids))


def _read(name, params=(), scope="1 = 1", ids=0):
    """[{column: value}] of one fixed read (tests replace this)."""
    return q.rows(sql_text(name, scope, ids), params)


# ---------------------------------------------------------------------------------------------- small helpers

_num = v2._num
_n = v2._n
_day = v2._day
_iso = v2._iso
kpi = v2.kpi


def _code(value, name):
    text = (value or "").strip()
    if text and not CODE.fullmatch(text):
        raise BadRequest(BAD_CODE.format(name=name))
    return text


def _short(text, most=38):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def _bars(key, title, unit, basis, categories, series, targets=None, horizontal=True, note=""):
    return {"key": key, "type": "bars", "title": title, "unit": unit, "basis": basis, "categories": list(categories),
            "series": series, "horizontal": horizontal, "targets": list(targets or []), "note": note}


def _series(name, basis, values, dashed=False):
    return {"name": name, "basis": basis, "values": [None if v is None else round(float(v), 2) for v in values],
            "dashed": dashed}


def _row(key, label, sub, value_kpi, params, badges=()):
    return {"key": key, "label": label, "sub": sub, "kpi": value_kpi, "params": params, "badges": list(badges)}


def _link(label, page, **params):
    return {"label": label, "href": v2.href(page, **params), "page": page}


def _ask(text):
    return _link("Ask the Assistant", "assistant", q=text)


def _month_label(day):
    return day.strftime("%b %Y") if day else ""


def _run(f_runs, model):
    run = f_runs.get(SCENARIO[model]) or {}
    value = _num(run.get("metric_value"))
    return {"run_at": v2._iso(run.get("run_at")) if run.get("run_at") else None,
            "data_to": _iso(run.get("data_to")), "method": METHOD[model],
            "validation": (f"{run.get('metric_name')}: {value:,.2f}" if value is not None and run.get("metric_name")
                           else None)}


def _runs():
    """The newest ml_run_log row per scenario (the same read as the Lifecycle page's ML blocks)."""
    if "ml_run_log" not in q.tables():
        return {}
    return _cached(("runs",), lambda: {r["scenario"]: r for r in q.rows(q.PLANT["runs"][1], ())})


class _Ctx:
    """One request: the scope, the data end, the tables there and the popup's own values."""

    def __init__(self, model, params):
        self.model = model
        self.sc = v2.parse_scope(params)
        self.found = q.tables()
        self.as_of = q.as_of()
        self.today = agent.today()
        self.customer = _code(params.get("customer", ""), "customer")
        # an order line: its customer is offered as a drill (the popup still opens on the overview, so Up works)
        self.order_customer = self.sc["keys"].get("customer") if self.sc["level"] == "order" else None
        self.pid = self.sc["keys"].get("pid")
        self.code = self.sc["keys"].get("code")
        self.notes, self.missing = [], []

    def has(self, *tables):
        return all(t in self.found for t in tables)

    def base(self, level, key, title, crumbs):
        return {"ready": True, "error": None, "model": self.model, "scope": v2._scope_reply(self.sc),
                "as_of": _iso(self.as_of), "basis_labels": dict(v2.BASIS_LABELS),
                "view": {"level": level, "key": key, "title": title, "crumbs": crumbs},
                "run": _run(_runs(), self.model), "kpis": [], "charts": [], "items": None, "across": [],
                "through": [], "notes": self.notes, "missing": self.missing,
                "focus": ({"label": f"This order's customer {self.order_customer}",
                           "params": {"customer": self.order_customer}}
                          if self.order_customer and not self.customer else None),
                "source": {"tables": [t for t in TABLES[self.model] if t in self.found]}}

    def key(self, *extra):
        return (self.model, v2._key(self.sc), str(self.as_of)) + extra


def _all_products(ctx):
    """The words on a customer's figures over everything it buys, when the popup is about one product."""
    return ", all products" if ctx.code else ""


def _root_crumb(model, sc):
    return {"label": TITLES[model] + (f" - {sc['product']['code']}" if sc["product"] else ""), "params": {}}


# ---------------------------------------------------------------------------------------------- the customer view

def _customer(ctx, extra_crumbs):
    """The shared customer drill level (all three popups): who, segment, sales history + ML forecast, products."""
    head = _read("cust_head", (ctx.customer,))
    if not head:
        raise NotFound(NO_CUSTOMER.format(code=ctx.customer))
    c = head[0]
    cid = int(_n(c["customer_id"]))
    start = v2._month_add(ctx.as_of.replace(day=1), -HISTORY_MONTHS)
    seg = _read("cust_segment", (cid,)) if ctx.has("ml_customer_segments") else []
    months = _read("cust_months", (cid, start, ctx.as_of))
    older = False
    if not months:          # nothing in the last 12 months: draw the whole history that exists (owner, 22-Dec)
        months, older = _read("cust_months", (cid, EARLIEST, ctx.as_of))[-HISTORY_MONTHS * 2:], True
    forecast = _read("cust_forecast", (cid,)) if ctx.has("ml_sales_forecast") else []
    products = _read("cust_products", (cid, ctx.as_of))
    invoices = _read("cust_invoices", (cid, ctx.as_of))
    seg = seg[0] if seg else None
    title = f"{c['name']} ({c['code']})"
    crumbs = [_root_crumb(ctx.model, ctx.sc)] + extra_crumbs + [{"label": title, "params": {"customer": c["code"]}}]
    reply = ctx.base("customer", c["code"], title, crumbs)
    place = ", ".join(x for x in (c.get("city"), c.get("state"), c.get("country")) if x)
    lifetime = _num((seg or {}).get("sales")) if seg else sum(_n(p["sales"]) for p in products) or None
    n_inv = _num((seg or {}).get("invoices"))
    recency = _num((seg or {}).get("recency"))
    if recency is None and invoices:
        recency = float((ctx.as_of - _day(invoices[0]["day"])).days)
    fc6 = sum(_n(r["value"]) for r in forecast) if forecast else None
    reply["customer"] = {"code": c["code"], "name": c["name"], "id": cid, "place": place,
                         "segment": (seg or {}).get("segment")}
    reply["kpis"] = [
        kpi("lifetime", "Lifetime sales" + _all_products(ctx), lifetime, "inr", "real", "net taxable value, all invoices"),
        kpi("invoices", "Invoices" + _all_products(ctx), n_inv, "count", "real",
            f"average {v2.inr_short(lifetime / n_inv)} per invoice" if lifetime and n_inv else None),
        kpi("recency", "Days since last invoice", recency, "count", "real", f"to the data end {_iso(ctx.as_of)}"),
        kpi("segment", "Segment", 1.0 if seg else None, "count", "predicted", (seg or {}).get("segment"),
            miss=v2.missing("No segment for this customer.", ["ml_customer_segments row"])),
        kpi("forecast", "ML sales forecast, next 6 sales months" + _all_products(ctx), fc6, "inr", "predicted",
            "ml_sales_forecast (CUSTOMER rows)",
            miss=v2.missing("No ML sales forecast for this customer (no purchase in the last 12 sales months).",
                            ["ml_sales_forecast CUSTOMER rows"])),
    ]
    if seg:
        reply["kpis"][3]["text"] = seg["segment"]
    cats = [r["month"] for r in months] + [r["month"] for r in forecast]
    if cats:
        hist = [_num(r["sales"]) for r in months] + [None] * len(forecast)
        fc = [None] * len(months) + [_num(r["value"]) for r in forecast]
        if months and forecast:
            fc[len(months) - 1] = hist[len(months) - 1]      # the dashed line starts at the last real month
        series = [_series("Sales (real)", "real", hist)]
        if forecast:
            series.append(_series("ML sales forecast", "predicted", fc, dashed=True))
        reply["charts"].append({"key": "history", "type": "trend", "title": "Sales per sales month and the ML forecast" + _all_products(ctx),
                                "unit": "inr", "basis": "predicted" if forecast else "real", "categories": cats,
                                "series": series, "band": None,
                                "note": "" if forecast else "No ML sales forecast for this customer."})
    if products:
        reply["charts"].append(_bars(
            "products", "Products bought (sales)", "inr", "real",
            [f"{p['code']} {_short(p['description'], 24)}" for p in products],
            [_series("Sales", "real", [_num(p["sales"]) for p in products])],
            targets=[{"item": p["code"]} if ctx.model == "buyers" else None for p in products]))
    reply["items"] = {"title": "Latest invoices", "kind": "invoice", "total": len(invoices), "rows": [
        _row(r["invoice"], f"Invoice {r['invoice']}", f"{_iso(r['day'])} · SO {r.get('so_number') or '-'} · "
             f"{int(_n(r['n_lines']))} lines", kpi("value", "Value", _num(r["value"]), "inr", "real"), None)
        for r in invoices]}
    if older:
        ctx.missing.append(f"No invoice of this customer in the last {HISTORY_MONTHS} months"
                           + (" - its older sales months are shown." if months else "."))
    reply["through"] = [
        _link(f"Knowledge graph at customer {c['code']}", "graph", step=f"customer:{cid}"),
        _ask(f"What did customer {c['code']} buy in the last 12 months, and what does the ML forecast expect next?")]
    reply["across"] = [{"label": TITLES[m], "params": {"customer": c["code"]}, "model": m, "kpi": None,
                        "current": m == ctx.model} for m in MODELS]
    return reply


# ---------------------------------------------------------------------------------------------- 2. segments

def _seg_read(ctx, name, params=()):
    """A segment read: every customer, or this product's customers with this product's figures."""
    if ctx.pid is None:
        return _read(name, params)
    return _read(f"own_{name}", (ctx.as_of, ctx.as_of, ctx.pid) + tuple(params))


def _seg_rows(ctx):
    found = _cached(ctx.key("summary"), lambda: _seg_read(ctx, "seg_summary"))
    order = {s: i for i, s in enumerate(SEGMENTS)}
    return sorted(found, key=lambda r: order.get(r["segment"], 99))


def segments(params):
    ctx = _Ctx("segments", params)
    segment = (params.get("segment", "") or "").strip()
    if segment and segment not in SEGMENTS:
        raise BadRequest(BAD_SEGMENT)
    if not ctx.has("ml_customer_segments"):
        reply = ctx.base("overview", None, TITLES["segments"], [_root_crumb("segments", ctx.sc)])
        reply["kpis"] = [kpi("customers", "Customers segmented", None, "count", "missing",
                             miss=v2.missing(SEGMENTS_MISSING, ["ml_customer_segments"]))]
        ctx.missing.append(SEGMENTS_MISSING)
        return reply
    rows = _seg_rows(ctx)
    total_c = sum(_n(r["customers"]) for r in rows)
    total_s = sum(_n(r["sales"]) for r in rows)
    across = [{"label": r["segment"], "params": {"segment": r["segment"]}, "model": "segments", "current":
               r["segment"] == segment, "kpi": kpi("customers", "Customers", _num(r["customers"]), "count",
                                                   "predicted")} for r in rows]
    if ctx.customer:
        crumbs = [{"label": segment, "params": {"segment": segment}}] if segment else []
        reply = _customer(ctx, crumbs)
        reply["across"] = across + reply["across"]
        return reply
    if segment:
        reply = _segment(ctx, segment, rows, total_c, total_s)
    else:
        reply = _seg_overview(ctx, rows, total_c, total_s)
    reply["across"] = across
    return reply


def _seg_overview(ctx, rows, total_c, total_s):
    reply = ctx.base("overview", None, TITLES["segments"], [_root_crumb("segments", ctx.sc)])
    if not rows:
        ctx.missing.append(f"No segmented customer for {ctx.sc['words']}.")
        reply["kpis"] = [kpi("customers", "Customers segmented", None, "count", "missing",
                             miss=v2.missing(f"No segmented customer for {ctx.sc['words']}.",
                                             ["ml_customer_segments rows"]))]
        return reply
    top = max(rows, key=lambda r: _n(r["sales"]))
    big = next((r for r in rows if r["segment"] == SEGMENTS[0]), None)
    lapsed = next((r for r in rows if r["segment"] == "Lapsed"), None)
    invoices = sum(_n(r["invoices"]) for r in rows)
    reply["kpis"] = [
        kpi("customers", "Customers segmented", total_c, "count", "predicted", f"{len(rows)} segments"),
        kpi("sales", f"Their {ctx.code} sales" if ctx.code else "Their lifetime sales", total_s, "inr", "real", "net taxable value"),
        kpi("top_share", f"'{top['segment']}' share of sales", v2._pct(_n(top["sales"]), total_s), "pct", "predicted",
            f"{int(_n(top['customers'])):,} customers ({v2._pct(_n(top['customers']), total_c)} %)"),
        kpi("avg_invoice", "Average invoice value", total_s / invoices if invoices else None, "inr", "real",
            f"{int(invoices):,} invoices"),
        kpi("lapsed", "Lapsed customers", _num((lapsed or {}).get("customers")) or 0.0, "count", "predicted",
            f"{v2.inr_short((lapsed or {}).get('sales'))} lifetime sales to win back"),
    ]
    names = [r["segment"] for r in rows]
    targets = [{"segment": n} for n in names]
    reply["charts"] = [
        _bars("share", "Share of customers vs share of sales per segment", "pct", "predicted", names,
              [_series("Customers %", "predicted", [v2._pct(_n(r["customers"]), total_c) for r in rows]),
               _series("Sales %", "real", [v2._pct(_n(r["sales"]), total_s) for r in rows])], targets),
        _bars("value", f"{ctx.code} sales per segment" if ctx.code else "Lifetime sales per segment", "inr", "real", names,
              [_series("Sales", "real", [_num(r["sales"]) for r in rows])], targets),
        {"key": "profile", "type": "scatter", "title": "Segment profile: days since last invoice vs invoices per "
                                                       "customer (bubble = sales)", "unit": "count",
         "basis": "predicted", "x": {"label": "Days since last invoice (average)", "unit": "days"},
         "y": {"label": "Invoices per customer (average)", "unit": "count"},
         "points": [{"x": round(_n(r["recency"]), 1), "y": round(_n(r["invoices"]) / _n(r["customers"]), 2)
                     if _n(r["customers"]) else 0, "size": _num(r["sales"]), "label": r["segment"],
                     "group": r["segment"], "params": {"segment": r["segment"]}} for r in rows], "note": ""},
    ]
    reply["items"] = {"title": "Segments - click one to see its customers", "kind": "segment", "total": len(rows),
                      "rows": [_row(r["segment"], r["segment"],
                                    f"{int(_n(r['customers'])):,} customers · {v2.inr_short(r['sales'])} sales · "
                                    f"{_n(r['recency']):,.0f} days since last invoice (avg)",
                                    kpi("share", "Share of sales", v2._pct(_n(r["sales"]), total_s), "pct", "real"),
                                    {"segment": r["segment"]}) for r in rows]}
    if big:
        ctx.notes.append(f"'{SEGMENTS[0]}': {int(_n(big['customers'])):,} customers bring "
                         f"{v2._pct(_n(big['sales']), total_s)} % of the sales.")
    reply["through"] = [_ask(f"Which customer segments do we have{' for ' + ctx.code if ctx.code else ''} and "
                             "how do their sales compare?")]
    if ctx.code:
        reply["through"].insert(0, _link(f"Knowledge graph at product {ctx.code}", "graph",
                                         step=f"product:{ctx.code}"))
    return reply


def _segment(ctx, segment, rows, total_c, total_s):
    found = _seg_read(ctx, "seg_customers", (segment, SCATTER_POINTS))
    states = _seg_read(ctx, "seg_states", (segment,))
    me = next((r for r in rows if r["segment"] == segment), None)
    crumbs = [_root_crumb("segments", ctx.sc), {"label": segment, "params": {"segment": segment}}]
    reply = ctx.base("segment", segment, f"Segment '{segment}'", crumbs)
    n = _n((me or {}).get("customers"))
    sales = _n((me or {}).get("sales"))
    invoices = _n((me or {}).get("invoices"))
    reply["kpis"] = [
        kpi("customers", "Customers in the segment", n or None, "count", "predicted",
            f"{v2._pct(n, total_c)} % of the customers" if n else None,
            miss=v2.missing(f"No customer of {ctx.sc['words']} is in '{segment}'.", ["ml_customer_segments rows"])),
        kpi("share", "Share of sales", v2._pct(sales, total_s) if n else None, "pct", "real",
            v2.inr_short(sales) if n else None),
        kpi("avg_invoice", "Average invoice value", sales / invoices if invoices else None, "inr", "real",
            f"{int(invoices):,} invoices" if invoices else None),
        kpi("recency", "Days since last invoice (average)", _num((me or {}).get("recency")), "count", "real"),
        kpi("tenure", "Customer for (days, average)", _num((me or {}).get("tenure")), "count", "real"),
    ]
    top = found[:12]
    if top:
        reply["charts"].append(_bars("top", f"Top customers in '{segment}' by sales", "inr", "real",
                                     [f"{_short(r['name'], 26)} ({r['code']})" for r in top],
                                     [_series("Sales", "real", [_num(r["sales"]) for r in top])],
                                     [{"segment": segment, "customer": r["code"]} for r in top]))
        reply["charts"].append({
            "key": "features", "type": "scatter", "title": "The model's features per customer: days since last "
                                                           "invoice vs invoices (bubble = sales)",
            "unit": "count", "basis": "predicted", "x": {"label": "Days since last invoice", "unit": "days"},
            "y": {"label": "Invoices", "unit": "count"},
            "points": [{"x": _num(r["recency"]), "y": _num(r["invoices"]), "size": _num(r["sales"]),
                        "label": f"{r['name']} ({r['code']})", "group": segment,
                        "params": {"segment": segment, "customer": r["code"]}} for r in found],
            "note": (f"The {len(found)} biggest customers of {int(n):,}." if n > len(found) else "")})
    if states:
        reply["charts"].append(_bars("states", f"'{segment}' by state (sales)", "inr", "real",
                                     [s["state"] or "State not given" for s in states],
                                     [_series("Sales", "real", [_num(s["sales"]) for s in states])]))
    reply["items"] = {"title": f"Customers in '{segment}' (biggest first)", "kind": "customer", "total": int(n),
                      "rows": [_row(r["code"], f"{r['name']} ({r['code']})",
                                    f"{', '.join(x for x in (r.get('city'), r.get('state')) if x) or 'place not given'}"
                                    f" · {int(_n(r['invoices']))} invoices · last {_iso(r['last_inv']) or '-'} · "
                                    f"{int(_n(r['recency']))} days ago · customer {int(_n(r['tenure']))} days",
                                    kpi("sales", "Sales", _num(r["sales"]), "inr", "real"),
                                    {"segment": segment, "customer": r["code"]}) for r in found[:LIST_ROWS]]}
    if not found:
        ctx.missing.append(f"No customer of {ctx.sc['words']} is in '{segment}'.")
    reply["through"] = [_ask(f"Which customers are in the segment '{segment}' and what do they buy?")]
    return reply


# ---------------------------------------------------------------------------------------------- 4. future buyers

def _pairs(ctx):
    """The repeat customer-product pairs of the scope with their next expected purchase (the rule of METHOD)."""
    def make():
        scope, p = ("", ())
        if ctx.pid is not None:
            scope, p = " AND f.product_id = %s", (ctx.pid,)
        found = _read("repeat", (ctx.as_of,) + p + (MIN_BUYS,), scope)
        out = []
        for r in found:
            first, last, buys = _day(r["first_buy"]), _day(r["last_buy"]), int(_n(r["buys"]))
            if not first or not last or buys < MIN_BUYS:
                continue
            gap = (last - first).days / (buys - 1)
            if gap < 1:
                continue
            nxt = last + datetime.timedelta(days=round(gap))
            late = (ctx.as_of - nxt).days
            if late > gap or (nxt - ctx.as_of).days > HORIZON_DAYS:
                continue                       # lapsed (missed more than one cycle) or not due in the horizon
            due = max(nxt, ctx.as_of + datetime.timedelta(days=1))
            out.append({**r, "gap": round(gap, 1), "next": nxt, "due_month": due.strftime("%Y-%m"),
                        "overdue": late > 0, "exp_units": round(_n(r["units"]) / buys, 1),
                        "exp_value": round(_n(r["value"]) / buys, 2)})
        out.sort(key=lambda r: (-r["exp_value"], r["customer_code"] or "", r["product_code"] or ""))
        return out
    return _cached(ctx.key("pairs"), make)


def _demand(ctx, code=None):
    code = code or ctx.code
    if not ctx.has("ml_demand_forecast"):
        return []
    where, p = ("d.product_code = %s", (code,)) if code else ("1 = 1", ())
    return _cached(ctx.key("demand", code), lambda: _read("demand", p, where))


def _history(ctx, pid=None):
    pid = pid if pid is not None else ctx.pid
    start = v2._month_add(ctx.as_of.replace(day=1), -HISTORY_MONTHS)
    scope, p = (" AND f.product_id = %s", (pid,)) if pid is not None else ("", ())
    return _cached(ctx.key("history", pid), lambda: _read("units_history", (start, ctx.as_of) + p, scope))


def _forecast_chart(ctx, history, demand, one_product):
    months = [r["month"] for r in history]
    fc_months = [str(r["month_start"])[:7] for r in demand]
    cats = months + [m for m in fc_months if m not in months]
    hist = {r["month"]: _num(r["units"]) for r in history}
    fc = {str(r["month_start"])[:7]: r for r in demand}
    h_vals = [hist.get(m) for m in cats]
    f_vals = [_num(fc[m]["units"]) if m in fc else None for m in cats]
    if months and demand and months[-1] in cats:
        f_vals[cats.index(months[-1])] = hist.get(months[-1])
    series = [_series("Invoiced units (real)", "real", h_vals)]
    if demand:
        series.append(_series("ML demand forecast", "predicted", f_vals, dashed=True))
    band = None
    if demand and one_product:
        band = {"low": [_num(fc[m]["low"]) if m in fc else None for m in cats],
                "high": [_num(fc[m]["high"]) if m in fc else None for m in cats]}
    return {"key": "forecast", "type": "trend", "title": "Units per calendar month: history vs the ML demand forecast",
            "unit": "qty", "basis": "predicted" if demand else "real", "categories": cats, "series": series,
            "band": band, "note": ("80 % range shown (its target, not a guarantee)." if band else
                                   "" if demand else "No ML demand forecast here - the history is shown.")}


def buyers(params):
    ctx = _Ctx("buyers", params)
    item = _code(params.get("item", ""), "product")
    pairs = _pairs(ctx)
    if ctx.customer:
        crumbs = [{"label": item, "params": {"item": item}}] if item else []
        reply = _customer(ctx, crumbs)
        mine = [p for p in pairs if p["customer_code"] == ctx.customer]
        _buyer_customer(ctx, reply, mine)
        return reply
    if item:
        return _buyer_item(ctx, item, pairs)
    return _buyer_overview(ctx, pairs)


def _due_months(ctx):
    first = ctx.as_of + datetime.timedelta(days=1)
    return [v2._month_add(first.replace(day=1), i).strftime("%Y-%m") for i in range(3)]


def _pair_row(p, params, product_first=False):
    when = "overdue - due now" if p["overdue"] else f"expected around {_iso(p['next'])}"
    label = (f"{p['product_code']} {_short(p['description'], 40)}" if product_first else
             f"{_short(p['customer_name'], 30)} ({p['customer_code']}) - {p['product_code']}")
    sub = "" if product_first else f"{_short(p['description'], 34)} · "
    return _row(f"{p['customer_code']}~{p['product_code']}", label,
                f"{sub}{int(_n(p['buys']))} purchases, every {p['gap']:,.0f} days · last "
                f"{_iso(p['last_buy'])} · {when} · ~{p['exp_units']:,.1f} units",
                kpi("exp_value", "Expected value", p["exp_value"], "inr", "predicted"), params)


def _buyer_overview(ctx, pairs):
    reply = ctx.base("overview", None, TITLES["buyers"], [_root_crumb("buyers", ctx.sc)])
    demand = _demand(ctx)
    history = _history(ctx)
    # the ML sales forecast is per customer over every product: not in the view of one product
    per_customer = ctx.code is None and ctx.has("ml_sales_forecast")
    fc_next = (_read("cust_fc_next", (), "") or [{}])[0] if per_customer else {}
    fc_top = _read("cust_fc_top", (), "") if per_customer else []
    customers = {r["customer_code"] for r in pairs}
    next_units = _num(demand[0]["units"]) if demand else None
    month = _month_label(_day(demand[0]["month_start"])) if demand else ""
    reply["kpis"] = [
        kpi("buyers", "Expected repeat buyers, next 3 months", float(len(customers)) if pairs else None, "count",
            "predicted", f"{len(pairs):,} customer-product purchases due",
            miss=v2.missing(f"No customer of {ctx.sc['words']} has {MIN_BUYS} or more purchase dates due soon.",
                            ["repeat purchases"])),
        kpi("exp_value", "Expected value of those purchases", sum(x["exp_value"] for x in pairs) if pairs else None,
            "inr", "predicted", "average value per purchase of each pair"),
        kpi("next_units", f"ML demand forecast {month}".strip(), next_units, "qty", "predicted",
            f"{sum(_n(r['units']) for r in demand):,.0f} units in {len(demand)} months" if demand else None,
            miss=v2.missing("No ML demand forecast for this scope.", ["ml_demand_forecast rows"])),
        kpi("fc_customers", f"Customers with an ML sales forecast {fc_next.get('month') or ''}".strip(),
            _num(fc_next.get("n")), "count", "predicted",
            v2.inr_short(fc_next.get("value")) + " forecast" if fc_next.get("value") else None,
            miss=v2.missing("No ML sales forecast per customer.", ["ml_sales_forecast CUSTOMER rows"])),
    ][:3 if ctx.code else 4]
    reply["charts"].append(_forecast_chart(ctx, history, demand, ctx.code is not None))
    months = _due_months(ctx)
    by_month = {m: [x for x in pairs if x["due_month"] == m] for m in months}
    reply["charts"].append(_bars(
        "due", "Expected repeat purchases per month", "count", "predicted", months,
        [_series("Customers", "predicted", [len({x["customer_code"] for x in by_month[m]}) for m in months]),
         _series("Purchases", "predicted", [len(by_month[m]) for m in months])], horizontal=False,
        note="Overdue purchases (expected before the data end, less than one cycle late) count in the first month."))
    by_cust = {}
    for x in pairs:
        by_cust.setdefault(x["customer_code"], []).append(x)
    top_c = sorted(by_cust.items(), key=lambda kv: -sum(x["exp_value"] for x in kv[1]))[:10]
    if top_c:
        reply["charts"].append(_bars(
            "top_buyers", "Likely buyers by expected value (next 3 months)", "inr", "predicted",
            [f"{_short(v[0]['customer_name'], 26)} ({k})" for k, v in top_c],
            [_series("Expected value", "predicted", [sum(x["exp_value"] for x in v) for _, v in top_c])],
            [{"customer": k} for k, _ in top_c]))
        _heatmap(reply, pairs, [k for k, _ in top_c])
    by_item = {}
    for x in pairs:
        by_item.setdefault(x["product_code"], []).append(x)
    top_i = sorted(by_item.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:10]
    if top_i and ctx.code is None:
        reply["charts"].append(_bars(
            "top_items", "Machines / products most likely to be bought (customers due)", "count", "predicted",
            [f"{k} {_short(v[0]['description'], 22)}" for k, v in top_i],
            [_series("Customers due", "predicted", [len(v) for _, v in top_i])], [{"item": k} for k, _ in top_i]))
    if fc_top:
        reply["charts"].append(_bars(
            "ml_customers", "ML sales forecast per customer, next 3 sales months", "inr", "predicted",
            [f"{_short(r['name'], 26)} ({r['code']})" for r in fc_top],
            [_series("ML forecast", "predicted", [_num(r["value"]) for r in fc_top])],
            [{"customer": r["code"]} for r in fc_top],
            note="All products of the customer (the ML sales forecast is per customer, not per product)."))
    reply["items"] = {"title": "Who is likely to buy what (biggest expected value first)", "kind": "pair",
                      "total": len(pairs), "rows": [_pair_row(x, {"customer": x["customer_code"]})
                                                    for x in pairs[:LIST_ROWS]]}
    reply["across"] = [{"label": f"{k} ({len(v)} customers due)", "params": {"item": k}, "model": "buyers",
                        "current": False, "kpi": None} for k, v in top_i[:8]]
    if not demand:
        ctx.missing.append("No ML demand forecast (ml_demand_forecast) for this scope - the repeat purchases and "
                           "the history are shown.")
    if not ctx.has("ml_sales_forecast"):
        ctx.missing.append("The ML sales forecast per customer (ml_sales_forecast) is not there.")
    ctx.notes.append("Predicted from past purchase rhythm and the ML forecasts - not an order. No purchase "
                     "probability is claimed.")
    reply["through"] = [_link("ML Dashboard (the forecast models)", "ml_dashboard"),
                        _ask(f"Which customers are likely to buy {ctx.code or 'our products'} in the next 3 months, "
                             "based on their purchase intervals?")]
    if ctx.code:
        reply["through"].insert(0, _link(f"Knowledge graph at product {ctx.code}", "graph",
                                         step=f"product:{ctx.code}"))
    return reply


def _heatmap(reply, pairs, customers):
    items = {}
    for x in pairs:
        if x["customer_code"] in customers:
            items[x["product_code"]] = items.get(x["product_code"], 0) + x["exp_value"]
    cols = [k for k, _ in sorted(items.items(), key=lambda kv: -kv[1])[:8]]
    if not cols:
        return
    names = {x["customer_code"]: x["customer_name"] for x in pairs}
    cells = [[cols.index(x["product_code"]), customers.index(x["customer_code"]), x["exp_units"]]
             for x in pairs if x["customer_code"] in customers and x["product_code"] in cols]
    reply["charts"].append({"key": "matrix", "type": "heatmap", "title": "Customer x product: expected units per "
                                                                       "purchase (due in 3 months)",
                            "unit": "qty", "basis": "predicted", "cols": cols,
                            "rows": [f"{_short(names.get(c), 22)} ({c})" for c in customers],
                            "row_targets": [{"customer": c} for c in customers],
                            "col_targets": [{"item": c} for c in cols], "cells": cells, "note": ""})


def _buyer_item(ctx, item, pairs_scope):
    product = v2.lifecycle._product(item)
    if not product:
        raise NotFound(v2.lifecycle.NO_PRODUCT.format(code=item))
    pid = int(_n(product["product_id"]))
    if ctx.pid is None or ctx.pid == pid:
        pairs = [p for p in pairs_scope if p["product_code"] == item]
    else:
        pairs = []
    crumbs = [_root_crumb("buyers", ctx.sc), {"label": item, "params": {"item": item}}]
    reply = ctx.base("item", item, f"{item} {product.get('description') or ''}".strip(), crumbs)
    demand = _demand(ctx, item)
    history = _history(ctx, pid)
    total = sum(_n(r["units"]) for r in demand)
    reply["kpis"] = [
        kpi("buyers", "Customers due to buy it, next 3 months", float(len(pairs)) if pairs else None, "count",
            "predicted", "repeat-interval rule",
            miss=v2.missing(f"No customer has {MIN_BUYS} or more purchase dates of {item} due soon.",
                            ["repeat purchases"])),
        kpi("units", "Their expected units", sum(p["exp_units"] for p in pairs) if pairs else None, "qty",
            "predicted"),
        kpi("next_units", "ML demand forecast, next month", _num(demand[0]["units"]) if demand else None, "qty",
            "predicted", f"{total:,.0f} units in {len(demand)} months" if demand else None,
            miss=v2.missing("No ML demand forecast for this product.", ["ml_demand_forecast rows"])),
        kpi("history", f"Invoiced units, last {HISTORY_MONTHS} months", sum(_n(r["units"]) for r in history) or None,
            "qty", "real", miss=v2.missing("Not invoiced in the last 12 months.", ["fact_invoice_lines"])),
    ]
    reply["charts"].append(_forecast_chart(ctx, history, demand, True))
    if pairs:
        top = pairs[:12]
        reply["charts"].append(_bars("item_buyers", f"Customers likely to buy {item} (expected units)", "qty",
                                     "predicted", [f"{_short(p['customer_name'], 26)} ({p['customer_code']})"
                                                   for p in top],
                                     [_series("Expected units", "predicted", [p["exp_units"] for p in top])],
                                     [{"item": item, "customer": p["customer_code"]} for p in top]))
    reply["items"] = {"title": f"Customers likely to buy {item}", "kind": "pair", "total": len(pairs),
                      "rows": [_pair_row(p, {"item": item, "customer": p["customer_code"]})
                               for p in pairs[:LIST_ROWS]]}
    if not pairs:
        ctx.missing.append(f"No repeat buyer of {item} is due in the next 3 months - the forecast and history "
                           "are shown.")
    reply["through"] = [_link(f"Knowledge graph at product {item}", "graph", step=f"product:{item}"),
                        _ask(f"Who is likely to buy {item} next, and how many units does the forecast expect?")]
    return reply


def _buyer_customer(ctx, reply, mine):
    reply["kpis"] = reply["kpis"][:3] + [
        kpi("due", "Products due, next 3 months", float(len(mine)) if mine else None, "count", "predicted",
            v2.inr_short(sum(p["exp_value"] for p in mine)) + " expected" if mine else None,
            miss=v2.missing(f"No product with {MIN_BUYS} or more purchase dates is due for this customer.",
                            ["repeat purchases"])),
        reply["kpis"][4]]
    if mine:
        reply["charts"].insert(1, _bars(
            "due_items", "Products this customer is likely to buy next (expected units)", "qty", "predicted",
            [f"{p['product_code']} {_short(p['description'], 22)}" for p in mine[:10]],
            [_series("Expected units", "predicted", [p["exp_units"] for p in mine[:10]])],
            [{"item": p["product_code"]} for p in mine[:10]]))
        reply["items"] = {"title": "Likely next purchases", "kind": "pair", "total": len(mine),
                          "rows": [_pair_row(p, {"item": p["product_code"]}, product_first=True)
                                   for p in mine[:LIST_ROWS]]}
    else:
        ctx.missing.append("No repeat purchase of this customer is due in the next 3 months.")


# ---------------------------------------------------------------------------------------------- 5. market basket

def _rule_key(text):
    if not text:
        return None
    parts = text.split("~")
    if len(parts) != 2 or not all(CODE.fullmatch(p.strip()) for p in parts):
        raise BadRequest(BAD_RULE)
    return parts[0].strip(), parts[1].strip()


def _rules(ctx):
    if ctx.code:
        where, p = "x.product_code = %s OR x.suggested_code = %s", (ctx.code, ctx.code)
    else:
        where, p = "x.evidence = 'strong'", ()
    return _cached(ctx.key("rules"), lambda: _read("rules", p + (TOP_RULES,), where))


def _buyers_of(ctx, product_ids):
    ids = sorted({int(_n(i)) for i in product_ids if i is not None})
    if not ids:
        return {}
    found = _cached(ctx.key("buyers", tuple(ids)),
                    lambda: _read("basket_buyers", (ctx.as_of,) + tuple(ids), ids=len(ids)))
    out = {}
    for r in found:
        out.setdefault(int(_n(r["product_id"])), {})[int(_n(r["customer_id"]))] = r
    return out


def _offer(rule, buyers):
    a, b = buyers.get(int(_n(rule["a_id"])), {}), buyers.get(int(_n(rule["b_id"])), {})
    targets = sorted((r for cid, r in a.items() if cid not in b), key=lambda r: (-_n(r["value"]), r["code"] or ""))
    b_inv = sum(_n(r["invoices"]) for r in b.values())
    b_avg = sum(_n(r["value"]) for r in b.values()) / b_inv if b_inv else None
    value = len(targets) * b_avg * _n(rule["confidence"]) / 100 if b_avg else None
    return targets, b_avg, value


def _rule_label(r):
    return f"{r['a']} -> {r['b']}"


def basket(params):
    ctx = _Ctx("basket", params)
    picked = _rule_key((params.get("rule", "") or "").strip())
    if not ctx.has("ml_cross_sell"):
        reply = ctx.base("overview", None, TITLES["basket"], [_root_crumb("basket", ctx.sc)])
        reply["kpis"] = [kpi("rules", "Cross-sell rules", None, "count", "missing",
                             miss=v2.missing(RULES_MISSING, ["ml_cross_sell"]))]
        ctx.missing.append(RULES_MISSING)
        return reply
    rules = _rules(ctx)
    rule = None
    if picked:
        rule = next((r for r in rules if (r["a"], r["b"]) == picked), None)
        if rule is None:
            found = _read("rule_one", picked)
            if not found:
                raise NotFound(NO_RULE.format(a=picked[0], b=picked[1]))
            rule = found[0]
    shown = rules + ([rule] if rule and rule not in rules else [])
    buyers = _buyers_of(ctx, [r["a_id"] for r in shown] + [r["b_id"] for r in shown])
    across = [{"label": _rule_label(r), "params": {"rule": f"{r['a']}~{r['b']}"}, "model": "basket",
               "current": bool(rule) and (r["a"], r["b"]) == (rule["a"], rule["b"]),
               "kpi": kpi("lift", "Lift", _num(r["lift"]), "qty", "predicted")} for r in rules]
    if ctx.customer:
        crumbs = [{"label": _rule_label(rule), "params": {"rule": f"{rule['a']}~{rule['b']}"}}] if rule else []
        reply = _customer(ctx, crumbs)
        _basket_customer(ctx, reply, int(reply["customer"]["id"]))
        reply["across"] = reply["across"] + across
        return reply
    reply = _rule_view(ctx, rule, buyers) if rule else _basket_overview(ctx, rules, buyers)
    reply["across"] = across
    return reply


def _basket_overview(ctx, rules, buyers):
    reply = ctx.base("overview", None, TITLES["basket"], [_root_crumb("basket", ctx.sc)])
    where, p = ("x.product_code = %s OR x.suggested_code = %s", (ctx.code, ctx.code)) if ctx.code else ("1 = 1", ())
    count = (_read("rule_count", p, where) or [{}])[0]
    if not rules:
        reason = (f"No cross-sell rule with {ctx.code}." if ctx.code else "No strong cross-sell rule.")
        ctx.missing.append(reason)
        reply["kpis"] = [kpi("rules", "Cross-sell rules", None, "count", "missing",
                             miss=v2.missing(reason, ["ml_cross_sell rows"]))]
        return reply
    offers = [(r,) + _offer(r, buyers) for r in rules]
    customers = {t["code"] for _, targets, _, _ in offers for t in targets}
    value = sum(v for *_, v in offers if v)
    best = max(rules, key=lambda r: _n(r["lift"]))
    reply["kpis"] = [
        kpi("rules", "Rules shown", float(len(rules)), "count", "predicted",
            f"of {int(_n(count.get('n'))):,} rules ({int(_n(count.get('strong'))):,} strong)"),
        kpi("customers", "Customers to offer", float(len(customers)), "count", "predicted",
            "bought A, never B (one or more rules)"),
        kpi("value", "Expected value of the offers", value or None, "inr", "estimated",
            "customers x B's value per invoice x confidence"),
        kpi("confidence", "Average confidence", sum(_n(r["confidence"]) for r in rules) / len(rules), "pct",
            "predicted", f"best lift {_n(best['lift']):,.1f} ({_rule_label(best)})"),
    ]
    names = [_rule_label(r) for r in rules]
    targets = [{"rule": f"{r['a']}~{r['b']}"} for r in rules]
    by_lift = sorted(range(len(rules)), key=lambda i: -_n(rules[i]["lift"]))
    reply["charts"] = [
        _bars("lift", "Top rules by lift (x more often than chance)", "qty", "predicted", [names[i] for i in by_lift],
              [_series("Lift", "predicted", [_num(rules[i]["lift"]) for i in by_lift])], [targets[i] for i in by_lift]),
        {"key": "support_confidence", "type": "scatter", "title": "Support vs confidence (bubble = lift)",
         "unit": "pct", "basis": "predicted", "x": {"label": "Support (% of all invoices)", "unit": "pct"},
         "y": {"label": "Confidence (%)", "unit": "pct"},
         "points": [{"x": _num(r["support"]), "y": _num(r["confidence"]), "size": _num(r["lift"]),
                     "label": f"{names[i]} ({r['evidence']})", "group": r["evidence"] or "rule",
                     "params": targets[i]} for i, r in enumerate(rules)], "note": ""},
        _bars("offers", "Customers to offer per rule", "count", "predicted", names,
              [_series("Customers to offer", "predicted", [len(o[1]) for o in offers])], targets),
        _network(rules),
    ]
    reply["items"] = {"title": "Rules - click one to see the customers to offer", "kind": "rule",
                      "total": int(_n(count.get("n"))) or len(rules), "rows": [
        _row(f"{r['a']}~{r['b']}", f"{r['a']} -> {r['b']}",
             f"{_short(r['a_desc'], 26)} -> {_short(r['b_desc'], 26)} · confidence {_n(r['confidence']):.1f} % · "
             f"support {_n(r['support']):.4f} % · lift {_n(r['lift']):,.1f} · {int(_n(r['pairs']))} invoices together "
             f"({r['evidence']}) · {len(t)} customers to offer",
             kpi("value", "Expected value", v, "inr", "estimated"), {"rule": f"{r['a']}~{r['b']}"},
             badges=["weak evidence"] if r.get("evidence") == "weak" else [])
        for r, t, _, v in offers]}
    ctx.notes.append("A rule is a purchase association found in past invoices - not proven technical compatibility "
                     "and not a prediction of an order.")
    reply["through"] = [_link("ML Dashboard (cross-sell backtest)", "ml_dashboard"),
                        _ask(f"Which products are bought together with {ctx.code or 'our best sellers'}, and which "
                             "customers should we offer them to?")]
    if ctx.code:
        reply["through"].insert(0, _link(f"Knowledge graph at product {ctx.code}", "graph",
                                         step=f"product:{ctx.code}"))
    return reply


def _network(rules):
    """A network-like view: products as nodes, rules as arrows (the frontend draws it as a graph)."""
    nodes = {}
    for r in rules:
        for code, desc in ((r["a"], r["a_desc"]), (r["b"], r["b_desc"])):
            nodes.setdefault(code, {"id": code, "label": f"{code} {_short(desc, 20)}", "rules": 0})["rules"] += 1
    return {"key": "network", "type": "network", "title": "Products bought together (arrows A -> B, width = lift)",
            "unit": "qty", "basis": "predicted", "nodes": list(nodes.values()),
            "links": [{"source": r["a"], "target": r["b"], "lift": _num(r["lift"]),
                       "confidence": _num(r["confidence"]), "params": {"rule": f"{r['a']}~{r['b']}"}}
                      for r in rules], "note": ""}


def _rule_view(ctx, rule, buyers):
    key = f"{rule['a']}~{rule['b']}"
    crumbs = [_root_crumb("basket", ctx.sc), {"label": _rule_label(rule), "params": {"rule": key}}]
    reply = ctx.base("rule", key, f"{_rule_label(rule)}: customers who bought {rule['a']} but not {rule['b']}", crumbs)
    targets, b_avg, value = _offer(rule, buyers)
    reply["kpis"] = [
        kpi("confidence", "Confidence", _num(rule["confidence"]), "pct", "predicted",
            f"{int(_n(rule['pairs']))} of {int(_n(rule['a_invoices']))} invoices with {rule['a']}"),
        kpi("lift", "Lift", _num(rule["lift"]), "qty", "predicted", f"evidence: {rule['evidence']}"),
        kpi("support", "Support", _num(rule["support"]), "pct", "predicted", "of all invoices"),
        kpi("customers", "Customers to offer", float(len(targets)), "count", "predicted",
            f"bought {rule['a']}, never {rule['b']}"),
        kpi("value", "Expected value", value, "inr", "estimated",
            f"{v2.inr_short(b_avg)} per invoice of {rule['b']} x confidence" if b_avg else None,
            miss=v2.missing(f"{rule['b']} has no invoice to value it.", ["fact_invoice_lines"])),
    ]
    top = targets[:12]
    if top:
        reply["charts"].append(_bars("targets", f"Customers to offer {rule['b']} (their {rule['a']} purchases)",
                                     "inr", "real", [f"{_short(t['name'], 26)} ({t['code']})" for t in top],
                                     [_series(f"{rule['a']} bought", "real", [_num(t["value"]) for t in top])],
                                     [{"rule": key, "customer": t["code"]} for t in top]))
    a_n = len(buyers.get(int(_n(rule["a_id"])), {}))
    b_n = len(buyers.get(int(_n(rule["b_id"])), {}))
    reply["charts"].append(_bars("reach", "Customers of each product", "count", "real",
                                 [f"Bought {rule['a']}", f"Bought {rule['b']}", f"{rule['a']}, not yet {rule['b']}"],
                                 [_series("Customers", "real", [a_n, b_n, len(targets)])], horizontal=False))
    reply["items"] = {"title": f"Customers to offer {rule['b']} ({_short(rule['b_desc'], 30)})", "kind": "customer",
                      "total": len(targets), "rows": [
        _row(t["code"], f"{t['name']} ({t['code']})",
             f"{t.get('state') or 'state not given'} · {int(_n(t['invoices']))} invoices with {rule['a']} · last "
             f"{_iso(t['last_buy'])}", kpi("value", f"{rule['a']} bought", _num(t["value"]), "inr", "real"),
             {"rule": key, "customer": t["code"]}) for t in targets[:LIST_ROWS]]}
    if not targets:
        ctx.missing.append(f"Every customer of {rule['a']} already bought {rule['b']}.")
    reply["through"] = [_link(f"Knowledge graph at product {rule['a']}", "graph", step=f"product:{rule['a']}"),
                        _link(f"Knowledge graph at product {rule['b']}", "graph", step=f"product:{rule['b']}"),
                        _ask(f"Which customers who buy {rule['a']} should we offer {rule['b']} to, and why?")]
    return reply


def _basket_customer(ctx, reply, cid):
    mine, p = (" AND (x.product_code = %s OR x.suggested_code = %s)", (ctx.code, ctx.code)) if ctx.code else ("", ())
    found = _read("cust_rules", (cid, ctx.as_of, cid) + p, mine)
    if found:
        reply["charts"].insert(1, _bars(
            "offers", "Offers for this customer: bought A, not yet B (confidence %)", "pct", "predicted",
            [_rule_label(r) for r in found], [_series("Confidence", "predicted", [_num(r["confidence"]) for r in found])],
            [{"rule": f"{r['a']}~{r['b']}"} for r in found]))
        reply["items"] = {"title": "Products to offer this customer", "kind": "rule", "total": len(found), "rows": [
            _row(f"{r['a']}~{r['b']}", f"Offer {r['b']} ({_short(r['b_desc'], 28)})",
                 f"bought {r['a']} · confidence {_n(r['confidence']):.1f} % · lift {_n(r['lift']):,.1f} · "
                 f"{r['evidence']} evidence", kpi("confidence", "Confidence", _num(r["confidence"]), "pct",
                                                  "predicted"), {"rule": f"{r['a']}~{r['b']}"}) for r in found]}
        reply["kpis"][3] = kpi("offers", "Products to offer", float(len(found)), "count", "predicted",
                               "rules where A was bought and B not yet")
    else:
        ctx.missing.append("No cross-sell rule fits this customer (no A bought without its B).")


# ---------------------------------------------------------------------------------------------- the entry

VIEWS = {"segments": segments, "buyers": buyers, "basket": basket}


def view(model, params):
    """The reply of one popup (the API view maps the errors)."""
    if model not in VIEWS:
        raise NotFound("Choose a model: " + ", ".join(MODELS) + ".")
    return VIEWS[model](params)


def empty(model):
    return {"ready": False, "model": model, "scope": None, "view": None, "kpis": [], "charts": [], "items": None,
            "across": [], "through": [], "basis_labels": dict(v2.BASIS_LABELS)}
