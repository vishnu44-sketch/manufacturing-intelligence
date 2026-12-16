"""The Material planning page (10-Dec): read-only replies from the SYNTHETIC bill-of-materials demo.

ml/bom_demo.py (its own command, not a step of run_ml) writes the synthetic item master, family templates, BOMs,
planning data and synthetic stock into ss_gold as sim_* tables. This module only READS them, together with the
product DEMAND forecast (ml_demand_forecast: units per finished product and CALENDAR month) and the real stock, with
fixed SQL and driver parameters through warehouse.run_select_params as the read-only user - no AI call, nothing
written - and works the plan out with ml/material_plan.py (pure Python; the rules are in its module text):

    demand forecast -> minus finished-goods stock and scheduled receipts = planned production
    -> component requirements through the multi-level manufacturing BOM (revision by date, units checked, scrap)
    -> minus usable stock and incoming supply, month by month -> shortages
    -> one suggested order per month with its need-by and order-by date.

overview(scenario)        /api/materials: the months, the products (forecast, range, planned production) and every
                          component, most urgent first, + the demand model, its performance and the input checks
detail(item, scenario)    /api/materials?item=...: one component, the finished products that drive it and the
                          drilldown (demand -> finished stock -> production -> BOM -> stock -> net -> order)

ONE demand source, ONE month definition. The demand is ml_demand_forecast only (calendar months). The sales-month
forecast (ml_sales_forecast, 21st to 20th) is never used in its place: without ml_demand_forecast the reply is
ready false with the issue 'missing_forecast'. Months that are not whole calendar months are refused
('month_definition').

Stock and supply use the SAME definitions as the raw-material reorder plan (ml_reorder_plan, ml/run_ml.py):
- stock on hand of an existing item = the 'Closing balance' cumulative_qty of the newest stock report
  (fact_stock_ledger.report_date up to today), summed over the warehouses; as_of = that report date;
- incoming supply = dim_products.ordered_from_supplier_qty (the item master has no due date: it is taken to arrive
  one lead time after the stock date); reserved = dim_products.ordered_by_customers_qty.
A synthetic item's stock is sim_stock and its open orders sim_incoming_supply (with due dates).
Finished goods: the same stock report has closing balances for finished goods too; a finished product that is not
in the report has no stock. The whole finished stock is set against the forecast (the open customer orders are
deliveries the forecast already counts - shown as 'reserved', not taken off twice); the item master's open quantity
is the scheduled receipt (one lead time after the stock date, FG_DEFAULT_LEAD days when the master has none).

Missing inputs are shown, never papered over (inputs.issues in the reply; an item's 'blocked'):
- no demand forecast / wrong month definition / a loop in the BOM  -> ready false, no numbers at all
- the stock report more than STALE_STOCK_DAYS older than the forecast's data -> requirements are shown, but no
  shortage and no order for any bought item
- a product without forecast rows or without a BOM, a BOM component missing from the item master, a unit without a
  conversion, a bought item without planning data or without a stock figure -> named; the item gets the status
  'Input missing' and NO order.

The scenario (expected / low / high) picks the forecast column only. 'low' / 'high' = ALL products at their lower /
upper bound at once: a planning case, NOT an 80 % range of a component's requirement (material_plan.SCENARIO_NOTE).
The BOM is the same in every scenario: its quantities are fixed project assumptions. Every reply says
"synthetic": true.

MySQL down raises Unavailable (the view answers 503 with MYSQL_DOWN - never a 500); a scenario / item code that
cannot be one raises BadRequest (400); an item that is no component NotFound (404).
"""
import datetime
import decimal
import logging
import re
import threading
import time

from ml import material_plan

from .rag import warehouse

log = logging.getLogger(__name__)

SIM_TABLES = ("sim_items", "sim_item_planning", "sim_suppliers", "sim_product_variants", "sim_product_families",
              "sim_bom_headers", "sim_mbom_lines", "sim_mbom_substitutes", "sim_stock", "sim_incoming_supply")
FORECAST_TABLE = "ml_demand_forecast"        # units per finished product and CALENDAR month (ml step, Part A)
MODELS_TABLE = "ml_demand_models"            # its accuracy per method, period and segment
COVERAGE_TABLE = "ml_demand_coverage"        # how often its ranges held (observed coverage)
SALES_TABLE = "fact_invoice_lines"           # 14-Dec: a product without a forecast that never sold is only a note
MONTH_DEFINITION = "calendar"
SCENARIOS = tuple(material_plan.SCENARIOS)          # expected, low, high
STALE_STOCK_DAYS = 45       # the stock report may be this many days older than the forecast's data, not more
FG_DEFAULT_LEAD = 30        # days until a finished product's open quantity arrives when the master has no lead time
MYSQL_DOWN = "The material planning data (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("No material planning data yet - an admin must generate the synthetic BOM demo "
             "(python ml/bom_demo.py) and the product demand forecast (python manage.py run_ml).")
BAD_SCENARIO = "Choose a scenario: expected, low or high."
BAD_ITEM = "Type an item code, e.g. RM0001."
NO_ITEM = "{item} is not a component of the material plan."
ITEM_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,39}")
MAX_ROWS = 200_000          # the whole scope (about 1,100 products) is under 20,000 BOM lines
MADE_TYPES = ("Subassembly", "Machined component")
CACHE_SECONDS = 600         # 14-Dec: the plan of a scenario is kept 10 minutes (about 1,100 products take ~10 s)

_cache = {}
_lock = threading.Lock()

# the sentences of the missing-input states (the page shows them as they are)
ISSUE_TEXT = {
    "missing_bom_data": "The synthetic bill of materials has not been generated yet (python ml/bom_demo.py), so "
                        "there is nothing to plan with. No numbers are shown.",
    "missing_forecast": "The product demand forecast (ml_demand_forecast, units per calendar month) is not there "
                        "yet. Without it there is no demand to plan for, so no requirement and no order is shown. "
                        "The sales-month forecast (21st to 20th) is not used in its place.",
    "forecast_shape": "The product demand forecast (ml_demand_forecast) does not have the columns the plan needs "
                      "({missing}). No numbers are shown.",
    "month_definition": "The demand forecast's months are not whole calendar months ({detail}) No numbers are "
                        "shown: calendar months and sales months (21st to 20th) are never mixed.",
    "no_months": "Every month of the demand forecast ends on or before the stock date ({as_of}), so there is no "
                 "month left to plan. Run the demand forecast again. No numbers are shown.",
    "bom_cycle": "The bill of materials has a loop ({detail}), so the requirement cannot be worked out. No numbers "
                 "are shown.",
    "missing_stock_report": "There is no stock report dated up to today, so the stock of the existing items is "
                            "unknown. Requirements are shown, but no shortage and no order is suggested for them.",
    "stale_stock": "The stock report ({as_of}) is {days} days older than the data of the demand forecast "
                   "({forecast_date}); over {limit} days it is treated as out of date. Requirements are shown, but "
                   "no shortage and no order is suggested until a newer stock report is loaded.",
    "product_missing_forecast": "No demand forecast for this product, so nothing is planned for it. Components it "
                                "shares with other products are understated.",
    "product_never_sold": "Never sold (no invoice line in the data), so the demand forecast has no row for it and no "
                          "demand is planned for it. Nothing is missing: there is no demand to plan.",
    "product_missing_months": "The demand forecast does not have every month for this product; the missing months "
                              "are planned as no demand.",
    "product_missing_bom": "No bill of materials is effective for this product in a month it must be built, so "
                           "its components are not in the plan. Components it shares with other products are "
                           "understated.",
    "product_no_range": "No forecast range for this product in some months: the expected forecast is used there "
                        "in the lower and the higher demand case.",
    "finished_stock_unknown": "The stock report has no finished-goods rows, so finished stock is unknown: the "
                              "whole demand is planned as production (nothing is taken off).",
    "outside_scope": "{without} of the {total} products of the demand forecast have no bill of materials in this "
                     "demo; only the {scope} with one are planned. An existing raw material is also used by "
                     "products outside this plan.",
}
RULES = (
    "Months are calendar months (1st to the last day), the same as purchasing; the demand comes from the product "
    "demand forecast only.",
    "Planned production = demand - finished stock on hand - scheduled receipts, month by month. Open customer "
    "orders are part of the forecast demand and are not taken off the stock a second time.",
    "Each month uses the manufacturing BOM revision effective on its first day, at every level; a line needs "
    "quantity x (1 + scrap %).",
    "A BOM line must be in its item's unit or have a conversion; otherwise the item gets no recommendation.",
    "Usable stock = stock on hand - reserved. An open order counts in the month of its due date.",
    "One suggested order per month that needs one: net requirement = requirement + safety stock - stock - "
    "incoming, rounded up to the lot size. What an order rounds up stays for the later months.",
    "Need-by date = the first day of the month, moved earlier by the make time of the made items above the "
    "component; order-by date = need-by date - supplier lead time. Overdue = the order-by date is before the "
    "stock date.",
    f"A stock report more than {STALE_STOCK_DAYS} days older than the forecast's data is out of date: no order is "
    "suggested.",
    "Substitutes are shown with what they could spare; the plan does not switch to them by itself.",
)


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A scenario or item code that cannot be one."""


class NotFound(Exception):
    """No such component (or no planning data yet)."""


class NotReady(Exception):
    """A required input of the whole plan is missing: .issue = {"code", "severity", "text", ...}."""

    def __init__(self, code, **fields):
        text = ISSUE_TEXT[code].format(**fields)
        super().__init__(text)
        self.issue = {"code": code, "severity": "blocking", "text": text}


def today():
    """Today's date (its own function so a test can set the day)."""
    return datetime.date.today()


def _result(sql, params=(), max_rows=MAX_ROWS):
    try:
        return warehouse.run_select_params(sql, params, max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Material planning: the data could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc


def _rows(sql, params=(), max_rows=MAX_ROWS):
    """[{column: value}, ...] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    result = _result(sql, params, max_rows)
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def _day(value):
    """A date from a MySQL DATE / DATETIME (or its text); None stays None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])


def _num(value):
    return float(value) if isinstance(value, decimal.Decimal) else float(value or 0)


def _opt(value):
    """A number, or None when there is none (never a silent 0)."""
    return None if value is None or value == "" else float(value)


def _qty(value):
    return round(float(value or 0), 3)


def _optqty(value):
    return None if value is None else _qty(value)


def _iso(value):
    return value.isoformat() if value else None


def _plain(value):
    """A value of any table as JSON can carry it."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime.datetime) else value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return value


def tables():
    """The tables of ss_gold this user can see that the plan needs (read fresh each time)."""
    rows = _rows("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s AND "
                 "(LEFT(table_name, 4) = 'sim_' OR table_name IN (%s, %s, %s, %s))",
                 (warehouse.database_name(), FORECAST_TABLE, MODELS_TABLE, COVERAGE_TABLE, SALES_TABLE))
    return {str(r["name"]).lower() for r in rows}


def columns_of(table):
    rows = _rows("SELECT column_name AS name FROM information_schema.columns WHERE table_schema = %s AND "
                 "table_name = %s", (warehouse.database_name(), table))
    return {str(r["name"]).lower() for r in rows}


def scenario_of(value):
    """'expected' (also for nothing), 'low' or 'high'; anything else -> BadRequest."""
    name = (value or "").strip().lower() or "expected"
    if name not in SCENARIOS:
        raise BadRequest(BAD_SCENARIO)
    return name


def _scenario_fields(scenario):
    return {"scenario": scenario, "scenario_label": material_plan.SCENARIO_LABELS[scenario],
            "scenario_meaning": material_plan.SCENARIO_MEANING[scenario],
            "scenario_note": material_plan.SCENARIO_NOTE,
            "scenarios": [{"value": name, "label": material_plan.SCENARIO_LABELS[name],
                           "meaning": material_plan.SCENARIO_MEANING[name]} for name in ("low", "expected", "high")]}


def empty(scenario="expected", issue=None):
    """The reply without a plan: ready false, empty lists and - when a required input is missing - why."""
    return {"ready": False, "synthetic": True, "error": None, **_scenario_fields(scenario), "as_of": None,
            "forecast_to": None, "today": _iso(today()), "month_definition": MONTH_DEFINITION, "months": [],
            "months_skipped": [],
            "summary": {"products": 0, "components": 0, "shortages": 0, "order_now": 0, "overdue": 0,
                        "blocked": 0, "purchase_value_inr": 0.0, "forecast_units": 0.0, "planned_production": 0.0},
            "demand": None, "model_performance": None,
            "inputs": {"ok": issue is None, "issues": [issue] if issue else [], "stock": None,
                       "finished_stock": None}, "rules": list(RULES), "products": [], "items": []}


# ---------- the reads ----------

VARIANTS_SQL = ("SELECT v.product_code, v.product_description, v.family_code, f.family_name "
                "FROM sim_product_variants v LEFT JOIN sim_product_families f ON f.family_code = v.family_code "
                "ORDER BY v.product_code")
ITEMS_SQL = ("SELECT i.item_code, i.description, i.item_type, i.make_or_buy, i.uom, i.item_origin, "
             "p.lead_time_days, p.safety_stock, p.min_order_qty, p.order_multiple, p.unit_cost_inr, s.supplier_name "
             "FROM sim_items i LEFT JOIN sim_item_planning p ON p.item_code = i.item_code "
             "LEFT JOIN sim_suppliers s ON s.supplier_id = p.supplier_id")
# the plan uses the MANUFACTURING BOM only; * so that approval_status is read when the table has it (15-Dec)
HEADERS_SQL = "SELECT * FROM sim_bom_headers WHERE bom_type = 'MBOM'"
LINES_SQL = ("SELECT bom_id, component_item_code, qty_per, scrap_pct, uom FROM sim_mbom_lines "
             "ORDER BY bom_id, line_no")
SUBSTITUTES_SQL = ("SELECT component_item_code, substitute_item_code, MAX(ratio) AS ratio "
                   "FROM sim_mbom_substitutes GROUP BY component_item_code, substitute_item_code")
FORECAST_NEEDS = ("product_code", "forecast_month", "month_start", "month_end", "forecast_units", "low_units",
                  "high_units")
FORECAST_EXTRAS = ("forecast_id", "months_ahead", "low_units_95", "high_units_95", "volume_class", "method",
                   "is_fallback", "model_version", "train_cutoff", "data_to", "run_at")
FORECAST_COUNT_SQL = f"SELECT COUNT(DISTINCT product_code) AS n FROM {FORECAST_TABLE}"
MODELS_SQL = f"SELECT * FROM {MODELS_TABLE}"
COVERAGE_SQL = f"SELECT * FROM {COVERAGE_TABLE}"
PERFORMANCE_ROWS = 300      # at most this many rows of each evaluation table go into a reply
STOCK_DATE_SQL = "SELECT MAX(report_date) AS d FROM fact_stock_ledger WHERE report_date <= %s"
LEDGER_STOCK_SQL = (
    "SELECT i.item_code, SUM(sl.cumulative_qty) AS qty FROM sim_items i "
    "JOIN fact_stock_ledger sl ON sl.product_id = i.product_id "
    "JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id "
    "WHERE i.item_origin = 'Existing item' AND i.make_or_buy = 'Buy' AND m.movement_type = 'Closing balance' "
    "AND sl.report_date = %s GROUP BY i.item_code")
MASTER_SQL = ("SELECT i.item_code, p.ordered_from_supplier_qty AS incoming, p.ordered_by_customers_qty AS reserved "
              "FROM sim_items i JOIN dim_products p ON p.product_id = i.product_id "
              "WHERE i.item_origin = 'Existing item' AND i.make_or_buy = 'Buy'")
SIM_STOCK_SQL = "SELECT item_code, on_hand_qty, stock_date FROM sim_stock"
SIM_SUPPLY_SQL = "SELECT item_code, due_date, open_qty FROM sim_incoming_supply"
# finished goods: the same stock report and the same item-master columns
FG_STOCK_SQL = (
    "SELECT v.product_code, SUM(sl.cumulative_qty) AS qty FROM sim_product_variants v "
    "JOIN fact_stock_ledger sl ON sl.product_id = v.product_id "
    "JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id "
    "WHERE m.movement_type = 'Closing balance' AND sl.report_date = %s GROUP BY v.product_code")
FG_REPORT_SQL = (
    "SELECT COUNT(DISTINCT sl.product_id) AS n FROM fact_stock_ledger sl "
    "JOIN dim_products p ON p.product_id = sl.product_id "
    "JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id "
    "WHERE p.item_group = 'Finished goods' AND m.movement_type = 'Closing balance' AND sl.report_date = %s")
# the products of the plan that were ever invoiced (a product without a forecast that never sold is only a note)
SOLD_SQL = ("SELECT DISTINCT v.product_code FROM sim_product_variants v "
            "WHERE EXISTS (SELECT 1 FROM fact_invoice_lines il WHERE il.product_id = v.product_id)")
FG_MASTER_SQL = ("SELECT v.product_code, p.ordered_from_supplier_qty AS incoming, "
                 "p.ordered_by_customers_qty AS reserved, p.lead_time_days "
                 "FROM sim_product_variants v JOIN dim_products p ON p.product_id = v.product_id")


def _forecast_sql(found):
    """The forecast of the products in scope; a column the table does not have (the optional ones) reads NULL."""
    extras = ", ".join(f"f.{name}" if name in found else f"NULL AS {name}" for name in FORECAST_EXTRAS)
    return (f"SELECT {', '.join('f.' + name for name in FORECAST_NEEDS)}, {extras} FROM {FORECAST_TABLE} f "
            "JOIN sim_product_variants v ON v.product_code = f.product_code ORDER BY f.month_start, f.product_code")


def _table(sql, keep):
    """The rows of an evaluation table as dicts (whatever its columns), only those keep() accepts."""
    result = _result(sql, (), 20_000)
    rows = [{name.lower(): _plain(value) for name, value in zip(result["columns"], row)} for row in result["rows"]]
    return [row for row in rows if keep(row)][:PERFORMANCE_ROWS]


def _performance(found):
    """The demand model's track record, read by name from the ML step's evaluation tables when they exist:
    {"accuracy": the rows of ml_demand_models of the method the forecast really uses (chosen = 'Y'; every row when
                 the table has no such column) - MAE, WAPE %, bias per period and segment,
     "coverage": the rows of ml_demand_coverage for all months ahead together (months_ahead = 0) - how often the
                 80 % / 95 % ranges held in the final test}. None when neither table is there."""
    if MODELS_TABLE not in found and COVERAGE_TABLE not in found:
        return None
    accuracy = _table(MODELS_SQL, lambda r: str(r.get("chosen", "Y")).upper() == "Y") if MODELS_TABLE in found else []
    coverage = (_table(COVERAGE_SQL, lambda r: r.get("months_ahead") in (None, 0))
                if COVERAGE_TABLE in found else [])
    return {"accuracy": accuracy, "coverage": coverage}


def _read():
    """Everything the plan needs. Raises NotReady when an input of the whole plan is missing, Unavailable."""
    found = tables()
    if not all(name in found for name in SIM_TABLES):
        raise NotReady("missing_bom_data")
    variants = _rows(VARIANTS_SQL)
    if not variants:
        raise NotReady("missing_bom_data")
    if FORECAST_TABLE not in found:
        raise NotReady("missing_forecast")
    have = columns_of(FORECAST_TABLE)
    missing = [name for name in FORECAST_NEEDS if name not in have]
    if missing:
        raise NotReady("forecast_shape", missing=", ".join(missing))
    forecast = _rows(_forecast_sql(have))
    if not forecast:
        raise NotReady("missing_forecast")
    forecast_products = int(_rows(FORECAST_COUNT_SQL)[0]["n"] or 0)
    performance = _performance(found)
    # None = the sales are not known (no invoice table): a product without a forecast stays an input missing
    sold = {r["product_code"] for r in _rows(SOLD_SQL)} if SALES_TABLE in found else None

    items, planning = {}, {}
    for row in _rows(ITEMS_SQL):
        code = row["item_code"]
        items[code] = {**row, "unit_cost_inr": _num(row["unit_cost_inr"])}
        if row["lead_time_days"] is not None:          # a bought item without planning data is named, not guessed
            planning[code] = {"lead_time_days": int(row["lead_time_days"]), "safety_stock": _num(row["safety_stock"]),
                              "min_order_qty": _num(row["min_order_qty"]),
                              "order_multiple": _num(row["order_multiple"]) or 1.0}
    lines = {}
    for row in _rows(LINES_SQL):
        lines.setdefault(row["bom_id"], []).append({
            "component": row["component_item_code"], "qty": _num(row["qty_per"]),
            "scrap_pct": _num(row["scrap_pct"]), "uom": row["uom"] or "?"})     # no unit on a line is an error
    boms = {}
    for row in _rows(HEADERS_SQL):
        if not material_plan.is_approved(row):      # a proposed revision is never planned (15-Dec)
            continue
        boms.setdefault(row["parent_item_code"], []).append({
            "revision": row["revision"], "effective_from": _day(row["effective_from"]),
            "effective_to": _day(row["effective_to"]), "lines": lines.get(row["bom_id"], [])})
    substitutes = {}
    for row in _rows(SUBSTITUTES_SQL):
        substitutes.setdefault(row["component_item_code"], []).append(
            {"item_code": row["substitute_item_code"], "ratio": _num(row["ratio"]) or 1.0})

    # stock on hand and incoming supply - the reorder plan's definitions for the existing items
    sim_stock = _rows(SIM_STOCK_SQL)
    as_of = _day(_rows(STOCK_DATE_SQL, (today().isoformat(),))[0]["d"])
    report = as_of is not None
    if as_of is None:
        as_of = max((_day(r["stock_date"]) for r in sim_stock), default=None)
    on_hand = {r["item_code"]: _num(r["on_hand_qty"]) for r in sim_stock}
    finished_stock, finished_rows = {}, 0
    if report:
        on_hand.update({r["item_code"]: _num(r["qty"]) for r in _rows(LEDGER_STOCK_SQL, (as_of.isoformat(),))})
        finished_stock = {r["product_code"]: _num(r["qty"]) for r in _rows(FG_STOCK_SQL, (as_of.isoformat(),))}
        finished_rows = int(_rows(FG_REPORT_SQL, (as_of.isoformat(),))[0]["n"] or 0)
    stock_known = set(on_hand) | {code for code, item in items.items() if item["make_or_buy"] == material_plan.MAKE}
    incoming, reserved = {}, {}
    for row in _rows(SIM_SUPPLY_SQL):
        incoming.setdefault(row["item_code"], []).append((_day(row["due_date"]), _num(row["open_qty"])))
    for row in _rows(MASTER_SQL):
        code = row["item_code"]
        reserved[code] = max(0.0, _num(row["reserved"]))
        if _num(row["incoming"]) > 0:
            lead = datetime.timedelta(days=planning.get(code, {}).get("lead_time_days", 0))
            incoming.setdefault(code, []).append((as_of + lead if as_of else None, _num(row["incoming"])))
    finished = {}
    for row in _rows(FG_MASTER_SQL):
        code = row["product_code"]
        lead = datetime.timedelta(days=int(row["lead_time_days"] or FG_DEFAULT_LEAD))
        finished[code] = {
            # no finished-goods row in the whole report: unknown (None); else a product not in it has no stock
            "on_hand": None if not finished_rows else finished_stock.get(code, 0.0),
            "in_report": code in finished_stock, "reserved": max(0.0, _num(row["reserved"])),
            "receipts": [(as_of + lead if as_of else None, _num(row["incoming"]))] if _num(row["incoming"]) > 0 else []}
    return {"variants": variants, "forecast": forecast, "forecast_products": forecast_products,
            "performance": performance, "items": items, "planning": planning, "boms": boms,
            "substitutes": substitutes, "as_of": as_of, "stock_report": report, "on_hand": on_hand,
            "stock_known": stock_known, "incoming": incoming, "reserved": reserved, "finished": finished,
            "finished_rows": finished_rows, "sold": sold}


# ---------- the plan ----------

def _demand(data, scenario):
    """The months, the demand of the scenario and the forecast rows behind it.
    Returns {"months", "skipped", "demand": {product: [units]}, "rows": {product: [forecast row or None]},
             "issues": {product: [code]}, "meta"}. Raises NotReady('month_definition' / 'no_months')."""
    column = material_plan.SCENARIOS[scenario]
    as_of = data["as_of"]
    months, seen = [], {}
    for row in data["forecast"]:
        start = _day(row["month_start"])
        if start not in seen:
            seen[start] = None
            months.append({"month": row["forecast_month"], "period_start": start, "period_end": _day(row["month_end"])})
    months.sort(key=lambda m: m["period_start"])
    try:
        material_plan.check_months(months)
    except material_plan.MonthMismatch as exc:
        raise NotReady("month_definition", detail=str(exc)) from exc
    # a month that ended on or before the stock date is over: its demand is already in the stock figure
    skipped = [m for m in months if as_of and m["period_end"] <= as_of]
    months = [m for m in months if m not in skipped]
    if not months:
        raise NotReady("no_months", as_of=_iso(as_of))
    index = {m["period_start"]: n for n, m in enumerate(months)}
    codes = [v["product_code"] for v in data["variants"]]
    rows = {code: [None] * len(months) for code in codes}
    for row in data["forecast"]:
        m = index.get(_day(row["month_start"]))
        if m is not None and row["product_code"] in rows:
            rows[row["product_code"]][m] = row
    demand, issues = {}, {code: [] for code in codes}
    for code in codes:
        if not any(rows[code]):
            sold = data.get("sold")
            issues[code].append("product_never_sold" if sold is not None and code not in sold
                                else "product_missing_forecast")
            continue
        if not all(rows[code]):
            issues[code].append("product_missing_months")
        units = []
        for row in rows[code]:
            value = _opt(row[column]) if row else 0.0
            if value is None:                   # no range for this month: the expected forecast, and say so
                value = _num(row["forecast_units"])
                if "product_no_range" not in issues[code]:
                    issues[code].append("product_no_range")
            units.append(max(0.0, value))
        demand[code] = units
    used = [row for code in demand for row in rows[code] if row]

    def newest(name):
        return max((row[name] for row in data["forecast"] if row.get(name) is not None), default=None, key=str)

    methods = {}
    for row in used:
        methods[row["method"] or "-"] = methods.get(row["method"] or "-", 0) + 1
    versions = sorted({str(row["model_version"]) for row in used if row["model_version"] is not None})
    meta = {"source": FORECAST_TABLE, "month_definition": MONTH_DEFINITION,
            "model_version": ", ".join(versions) or None, "train_cutoff": _iso(_day(newest("train_cutoff"))),
            "data_to": _iso(_day(newest("data_to"))), "run_at": _plain(newest("run_at")),
            "methods": [{"method": name, "rows": count} for name, count in sorted(methods.items())],
            "fallback_rows": sum(str(row["is_fallback"] or "").upper() == "Y" for row in used),
            "forecast_products": data["forecast_products"], "products_in_plan": len(demand)}
    return {"months": months, "skipped": skipped, "demand": demand, "rows": rows, "issues": issues, "meta": meta}


def _stale(data, meta):
    """(stale?, days the stock report is older than the forecast's data, the forecast's date)."""
    forecast_date = _day(meta["data_to"]) or _day(meta["train_cutoff"]) or _day(meta["run_at"])
    if data["as_of"] is None or forecast_date is None:
        return False, None, forecast_date
    days = (forecast_date - data["as_of"]).days
    return days > STALE_STOCK_DAYS, days, forecast_date


def _calculate(data, scenario):
    """The demand and the plan of a scenario: {"months", "demand", "run", "stale", ...}. Raises NotReady."""
    need = _demand(data, scenario)
    stale, days, forecast_date = _stale(data, need["meta"])
    try:
        result = material_plan.run(
            need["months"], need["demand"], data["boms"], data["items"], data["planning"], data["on_hand"],
            data["incoming"], data["as_of"], reserved=data["reserved"], finished=data["finished"],
            stock_known=data["stock_known"], stale_stock=stale, substitutes=data["substitutes"])
    except material_plan.BomCycle as exc:
        raise NotReady("bom_cycle", detail=str(exc)) from exc
    return {**need, "run": result, "stale": stale, "stale_days": days, "forecast_date": forecast_date}


def _block(code, notes=()):
    return {"code": code, "text": " ".join([material_plan.BLOCK_TEXT.get(code, code), *notes]).strip()}


def _item(code, result, data, months):
    """One component as the API gives it (the contract's fields first, then the added ones)."""
    item = data["items"].get(code, {})
    rules = data["planning"].get(code, {})
    made = item.get("make_or_buy") == material_plan.MAKE
    cost = item.get("unit_cost_inr", 0.0)
    order_by, as_of = result["order_by_date"], data["as_of"]
    names = data["items"]
    return {
        "item_code": code, "description": item.get("description") or code,
        "item_type": item.get("item_type") or "", "uom": item.get("uom") or "",
        "supplier": item.get("supplier_name"), "lead_time_days": rules.get("lead_time_days"),
        "safety_stock": _qty(rules.get("safety_stock")), "on_hand": _qty(result["on_hand"]),
        "incoming": _qty(result["incoming"]), "requirement": _qty(sum(result["requirement"])),
        "per_month": [{"month": month["month"], "requirement": _qty(result["requirement"][m]),
                       "projected_stock": _qty(result["projected_stock"][m]), "shortage": _qty(result["shortage"][m]),
                       "incoming": _qty(result["receipts"][m]),
                       "net_requirement": _qty(result["net_requirement"][m]),
                       "planned_order": _qty(result["planned_orders"][m]),
                       "stock_after_orders": _qty(result["stock_after_orders"][m]),
                       "make_qty": _qty(result["built"][m])} for m, month in enumerate(months)],
        "shortage_qty": _qty(result["shortage_qty"]), "suggested_order_qty": _qty(result["suggested_order_qty"]),
        "order_by_date": _iso(order_by), "need_by_date": _iso(result["need_by_date"]),
        "order_value_inr": round(result["suggested_order_qty"] * cost, 2), "status": result["status"],
        "synthetic": item.get("item_origin") != "Existing item",
        # added to the contract
        "action": "Make" if made else "Buy", "make_qty": _qty(sum(result["built"])),
        "unit_cost_inr": round(cost, 2), "reserved": _qty(result["reserved"]), "usable": _qty(result["usable"]),
        "order_overdue": bool(order_by and as_of and order_by < as_of),
        "offset_days": result["offset_days"],
        "blocked": [_block(reason, result["block_notes"] if reason == "unit_mismatch" else ())
                    for reason in result["blocked"]],
        "orders": [{"month": months[o["month"]]["month"], "qty": _qty(o["qty"]),
                    "need_by_date": _iso(o["need_by_date"]), "order_by_date": _iso(o["order_by_date"]),
                    "overdue": bool(as_of and o["order_by_date"] < as_of), "value_inr": round(o["qty"] * cost, 2)}
                   for o in result["orders"]],
        "substitutes": [{"item_code": s["item_code"],
                         "description": names.get(s["item_code"], {}).get("description") or s["item_code"],
                         "on_hand": _qty(data["on_hand"].get(s["item_code"])), "ratio": s["ratio"],
                         "spare_qty": _qty(s["spare_qty"]), "can_cover_qty": _qty(s["can_cover_qty"])}
                        for s in sorted(result["substitutes"], key=lambda s: s["item_code"])],
    }


def _urgency(item):
    """Most urgent first: Input missing, Shortage, Order now, OK; inside a status the earliest order-by date, then
    the biggest shortage / requirement."""
    return (material_plan.STATUS_RANK.get(item["status"], 9), item["order_by_date"] or "9999",
            -item["shortage_qty"], -item["requirement"], item["item_code"])


def _product(variant, calc, data):
    """One finished product: its forecast with the range, the finished stock and the planned production."""
    code, months = variant["product_code"], calc["months"]
    made = calc["run"]["products"].get(code)
    rows = calc["rows"][code]
    stock = data["finished"].get(code, {})
    issues = [*calc["issues"][code], *(f"product_{name}" for name in (made["issues"] if made else ()))]
    if made and made["on_hand"] is None:
        issues.append("finished_stock_unknown")
    first = next((row for row in rows if row), None)

    def total(name):
        values = [_opt(row[name]) for row in rows if row]
        return None if not values or any(v is None for v in values) else round(sum(values), 1)

    return {
        "product_code": code, "description": variant["product_description"],
        "family": variant["family_name"] or variant["family_code"],
        # the demand of the chosen scenario over the plan's months (the contract's name) and the expected forecast
        "forecast_units": round(sum(made["demand"]), 1) if made else 0.0,
        "expected_units": total("forecast_units"),
        "finished_stock": _optqty(stock.get("on_hand")), "finished_stock_in_report": bool(stock.get("in_report")),
        "finished_reserved": _qty(stock.get("reserved")),
        "finished_incoming": _qty(sum(q for _, q in stock.get("receipts", ()))),
        "stock_used": _qty(sum(made["stock_used"])) if made else 0.0,
        "planned_production": _qty(sum(made["production"])) if made else 0.0,
        "method": first["method"] if first else None,
        "volume_class": first["volume_class"] if first else None,
        "is_fallback": any(str(row["is_fallback"] or "").upper() == "Y" for row in rows if row),
        "model_version": first["model_version"] if first else None,
        "issues": [{"code": name, "text": ISSUE_TEXT[name]} for name in issues],
        "per_month": [{
            "month": month["month"], "forecast_id": row["forecast_id"] if row else None,
            "forecast_units": _optqty(_opt(row["forecast_units"])) if row else None,
            "low_units": _optqty(_opt(row["low_units"])) if row else None,
            "high_units": _optqty(_opt(row["high_units"])) if row else None,
            "low_units_95": _optqty(_opt(row["low_units_95"])) if row else None,
            "high_units_95": _optqty(_opt(row["high_units_95"])) if row else None,
            "method": row["method"] if row else None,
            "demand": _qty(made["demand"][m]) if made else 0.0,
            "scheduled_receipts": _qty(made["receipts"][m]) if made else 0.0,
            "stock_used": _qty(made["stock_used"][m]) if made else 0.0,
            "planned_production": _qty(made["production"][m]) if made else 0.0,
            "bom_revision": made["revisions"][m] if made else None} for m, (month, row) in enumerate(zip(months, rows))],
    }


def _inputs(data, calc, products, items):
    """What is known about the inputs: the stock date and its age, the finished-goods stock and every issue."""
    as_of, issues = data["as_of"], []

    def add(code, severity, text=None, **more):
        issues.append({"code": code, "severity": severity, "text": text or ISSUE_TEXT[code], **more})

    if not data["stock_report"]:
        add("missing_stock_report", "blocking")
    if calc["stale"]:
        add("stale_stock", "blocking", ISSUE_TEXT["stale_stock"].format(
            as_of=_iso(as_of), days=calc["stale_days"], forecast_date=_iso(calc["forecast_date"]),
            limit=STALE_STOCK_DAYS))
    severity = {"product_missing_months": "warning", "product_no_range": "warning", "product_never_sold": "info"}
    for code in ("product_missing_forecast", "product_never_sold", "product_missing_bom", "product_missing_months",
                 "product_no_range"):
        hit = [p["product_code"] for p in products if any(i["code"] == code for i in p["issues"])]
        if hit:
            add(code, severity.get(code, "blocking"), products=hit)
    if data["stock_report"] and not data["finished_rows"]:
        add("finished_stock_unknown", "warning")
    for code in material_plan.BLOCK_TEXT:
        hit = [i["item_code"] for i in items if any(b["code"] == code for b in i["blocked"])]
        if hit and code != "stale_stock":
            add(code, "blocking", material_plan.BLOCK_TEXT[code], items=hit)
    total, scope = calc["meta"]["forecast_products"], len(data["variants"])
    if total > calc["meta"]["products_in_plan"]:
        add("outside_scope", "info", ISSUE_TEXT["outside_scope"].format(
            without=total - calc["meta"]["products_in_plan"], total=total, scope=scope))
    in_report = sum(1 for f in data["finished"].values() if f["in_report"])
    return {
        "ok": not any(i["severity"] == "blocking" for i in issues), "issues": issues,
        "stock": {"as_of": _iso(as_of), "from_stock_report": data["stock_report"],
                  "forecast_date": _iso(calc["forecast_date"]), "days_older_than_forecast": calc["stale_days"],
                  "stale": calc["stale"], "stale_after_days": STALE_STOCK_DAYS,
                  "age_days_today": (today() - as_of).days if as_of else None},
        "finished_stock": {
            "known": bool(data["finished_rows"]), "products_in_report": in_report,
            "products": len(data["finished"]),
            "text": (f"Finished-goods stock is in the stock report: {in_report} of the {len(data['finished'])} "
                     "products planned have a closing balance; a product that is not in the report has no stock."
                     if data["finished_rows"] else ISSUE_TEXT["finished_stock_unknown"])},
    }


def clear_cache():
    """Forget the kept plans (tests; a newly generated BOM or forecast shows at once)."""
    with _lock:
        _cache.clear()


def _build(scenario):
    """(data, calc, products, items) of a scenario, kept CACHE_SECONDS per scenario and day (only a plan that was
    worked out: NotReady / Unavailable are raised every time). Raises NotReady / Unavailable."""
    key, now = (scenario, today()), time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = _work_out(scenario)
    with _lock:
        _cache[key] = (now, value)
    return value


def _work_out(scenario):
    """(data, calc, products, items) of a scenario, read and worked out now."""
    data = _read()
    calc = _calculate(data, scenario)
    months = calc["months"]
    items = sorted((_item(code, result, data, months) for code, result in calc["run"]["items"].items()),
                   key=_urgency)
    products = [_product(v, calc, data) for v in data["variants"]]
    return data, calc, products, items


def _months(months):
    return [{"month": m["month"], "period_start": _iso(m["period_start"]), "period_end": _iso(m["period_end"])}
            for m in months]


def overview(scenario="expected"):
    """The /api/materials reply (see the module text). Raises BadRequest / Unavailable."""
    scenario = scenario_of(scenario)
    try:
        data, calc, products, items = _build(scenario)
    except NotReady as exc:
        return empty(scenario, exc.issue)
    return {
        "ready": True, "synthetic": True, "error": None, **_scenario_fields(scenario), "as_of": _iso(data["as_of"]),
        "forecast_to": calc["meta"]["data_to"], "today": _iso(today()), "month_definition": MONTH_DEFINITION,
        "months": _months(calc["months"]), "months_skipped": [m["month"] for m in calc["skipped"]],
        "summary": {"products": len(data["variants"]), "components": len(items),
                    "shortages": sum(i["status"] == material_plan.SHORTAGE for i in items),
                    "order_now": sum(i["status"] == material_plan.ORDER_NOW for i in items),
                    "overdue": sum(i["order_overdue"] for i in items),
                    "blocked": sum(i["status"] == material_plan.BLOCKED for i in items),
                    "purchase_value_inr": round(sum(i["order_value_inr"] for i in items), 2),
                    "forecast_units": round(sum(p["forecast_units"] for p in products), 1),
                    "planned_production": round(sum(p["planned_production"] for p in products), 1)},
        "demand": calc["meta"], "model_performance": data["performance"],
        "inputs": _inputs(data, calc, products, items), "rules": list(RULES),
        "products": products, "items": items,
    }


def _drilldown(code, item, calc, data, products):
    """The recommendation of one component step by step; every step's numbers lead to the next
    (the 'checks' say so, each with the two numbers compared)."""
    months, result = calc["months"], calc["run"]["items"][code]
    rows = material_plan.trace(calc["run"], months, data["boms"], code, data["items"])
    by_code = {p["product_code"]: p for p in products}
    names = [m["month"] for m in months]
    demand = []
    for product in sorted({row["product_code"] for row in rows}):
        p = by_code[product]
        demand.append({"product_code": product, "description": p["description"], "method": p["method"],
                       "volume_class": p["volume_class"],
                       "model_version": p["model_version"], "is_fallback": p["is_fallback"],
                       "finished_stock": p["finished_stock"], "finished_reserved": p["finished_reserved"],
                       "finished_incoming": p["finished_incoming"],
                       "per_month": [{k: m[k] for k in ("month", "forecast_id", "forecast_units", "low_units",
                                                        "high_units", "demand", "scheduled_receipts", "stock_used",
                                                        "planned_production", "bom_revision")}
                                     for m in p["per_month"]]})
    bom = [{"product_code": row["product_code"], "path": row["path"],
            "levels": [{**step, "qty_per": round(step["qty_per"], 6), "gross_qty_per": round(step["gross_qty_per"], 6)}
                       for step in row["levels"]],
            "qty_per_unit": None if row["qty_per_unit"] is None else round(row["qty_per_unit"], 6),
            "qty_change": row["qty_change"], "planned_production": _qty(row["planned_production"]),
            "requirement": _qty(row["requirement"]),
            "per_month": [{"month": names[m], "planned_production": _qty(r["planned_production"]),
                           "revisions": r["revisions"],
                           "qty_per_unit": None if r["qty_per_unit"] is None else round(r["qty_per_unit"], 6),
                           "gross": _qty(r["gross"]), "covered_by_made_stock": _qty(r["covered_by_made_stock"]),
                           "requirement": _qty(r["requirement"])} for m, r in enumerate(row["per_month"])]}
           for row in rows]
    safety = data["planning"].get(code, {}).get("safety_stock", 0.0)
    netting, stock = [], result["usable"]
    for m, name in enumerate(names):
        after = result["stock_after_orders"][m]
        netting.append({"month": name, "stock_start": _qty(stock), "incoming": _qty(result["receipts"][m]),
                        "available": _qty(stock + result["receipts"][m]),
                        "requirement": _qty(result["requirement"][m]), "safety_stock": _qty(safety),
                        "net_requirement": _qty(result["net_requirement"][m]),
                        "planned_order": _qty(result["planned_orders"][m]), "stock_end": _qty(after),
                        "shortage_without_order": _qty(result["shortage"][m])})
        stock = after
    close = lambda a, b: abs(a - b) < 0.01          # noqa: E731 - the replies are rounded to 3 decimals
    traced = [sum(row["per_month"][m]["requirement"] for row in rows) for m in range(len(months))]
    checks = [
        {"text": "For every product and month: demand - finished stock used = planned production.",
         "ok": all(close(m["demand"] - m["stock_used"], m["planned_production"])
                   for p in demand for m in p["per_month"])},
        {"text": "For every product, path and month: planned production x quantity per unit - what the stock of "
                 "made items covers = requirement.",
         "ok": all(close(r["planned_production"] * (r["qty_per_unit"] or 0) - r["covered_by_made_stock"],
                         r["requirement"]) for row in rows for r in row["per_month"])},
        {"text": "The requirements of all products and paths add up to the component's requirement of each month.",
         "ok": all(close(a, b) for a, b in zip(traced, result["requirement"])),
         "left": _qty(sum(traced)), "right": _qty(sum(result["requirement"]))},
        {"text": "Usable stock = stock on hand - reserved.",
         "ok": close(max(0.0, result["on_hand"] - result["reserved"]), result["usable"]),
         "left": _qty(max(0.0, result["on_hand"] - result["reserved"])), "right": _qty(result["usable"])},
        {"text": "For every month: stock at the start + incoming + suggested order - requirement = stock at the end.",
         "ok": all(close(n["stock_start"] + n["incoming"] + n["planned_order"] - n["requirement"], n["stock_end"])
                   for n in netting) if not item["blocked"] and item["action"] == "Buy" else None},
        {"text": "The suggested orders of the months add up to the suggested order quantity.",
         "ok": close(sum(o["qty"] for o in item["orders"]), item["suggested_order_qty"]),
         "left": _qty(sum(o["qty"] for o in item["orders"])), "right": item["suggested_order_qty"]},
    ]
    return {"demand": demand, "bom": bom,
            "stock": {"as_of": _iso(data["as_of"]), "on_hand": item["on_hand"], "reserved": item["reserved"],
                      "usable": item["usable"], "incoming": item["incoming"], "safety_stock": item["safety_stock"],
                      "min_order_qty": _qty(data["planning"].get(code, {}).get("min_order_qty")),
                      "order_multiple": _qty(data["planning"].get(code, {}).get("order_multiple")),
                      "lead_time_days": item["lead_time_days"], "offset_days": item["offset_days"]},
            "netting": netting, "orders": item["orders"], "checks": checks}


def detail(item_code, scenario="expected"):
    """The /api/materials?item=... reply: {"item", "used_in", "drilldown", "demand", "error": None}. BadRequest
    for a value that cannot be an item code, NotFound for an item that is no component (or no plan yet)."""
    scenario = scenario_of(scenario)
    code = (item_code or "").strip().upper()
    if not ITEM_CODE.fullmatch(code):
        raise BadRequest(BAD_ITEM)
    try:
        data, calc, products, items = _build(scenario)
    except NotReady as exc:
        raise NotFound(str(exc)) from exc
    item = next((i for i in items if i["item_code"] == code), None)
    if item is None:
        raise NotFound(NO_ITEM.format(item=code))
    drilldown = _drilldown(code, item, calc, data, products)
    names = {v["product_code"]: v["product_description"] for v in data["variants"]}
    used_in = [{"product_code": row["product_code"], "description": names.get(row["product_code"]),
                "qty_per_unit": row["qty_per_unit"], "forecast_units": round(by["forecast_units"], 1),
                "planned_production": row["planned_production"], "requirement": row["requirement"],
                "path": row["path"], "qty_change": row["qty_change"]}
               for row in drilldown["bom"]
               for by in [next(p for p in products if p["product_code"] == row["product_code"])]]
    return {"item": item, "used_in": used_in, "drilldown": drilldown, "synthetic": True,
            **_scenario_fields(scenario), "as_of": _iso(data["as_of"]), "month_definition": MONTH_DEFINITION,
            "months": _months(calc["months"]), "demand": calc["meta"], "error": None}
