"""The Insights page (/api/insights, every signed-in user): the results of the ML step in one read-only reply.

The ML step (ml/run_ml.py) writes its results into ss_gold as ml_* tables; this module only READS them, with
fixed SQL through warehouse.run_select_params as the read-only user (no AI call, nothing written):

ready      True when every ml_* table is there and ml_run_log has a run
run_at     when the latest run wrote its results ('2026-11-17T16:00:00'); data_to = the newest invoice date
           the models used ('2026-10-31') - the results are 'as of' that date, not today
forecast   the model, its backtest MAPE %, the last 12 complete sales months (actual net sales), the forecast of
           the next 6 sales months with an 80 % range (6 'months' rows), and (24-Nov, the multivariate forecast) the
           10 products with the most forecast units over those months (one 'products' row per product and month:
           units, their range and INR) and the 10 customers with the highest forecast INR ('customers' rows).
           10-Dec: the wider 95 % range of each row (low_wide / high_wide, low_units_wide / high_units_wide; null
           when the run has none) and 'interval': the target level of the range (80 %), the wider level (95 or
           null) and how often the ranges of past backtests really held the actual value (ml_forecast_coverage:
           hits of tested, per level, measure, interval level and months ahead; coverage_pct is null when too few
           were tested). The target level and the observed coverage are two different numbers - neither is a
           promise for one forecast. An ML run from before 10-Dec (no ml_forecast_coverage, no *_95 columns in
           ml_sales_forecast): interval is null and the wide values are null, the rest as before.
           19-Dec: 'last_year' on every history row and every forecast month = the real net sales
           (SUM(net_taxable_value), credit notes already negative) of the same sales month one year earlier
           ('Oct 2026' -> 'Oct 2025', 21st to 20th), read with the history in one query of the last 24 complete
           sales months up to data_to (never a line after today); null when that month is not in the data -
           never 0
risk       customers per risk level, and the 25 with the highest risk score
segments   the customer groups: customers, sales, average recency and invoices
cross_sell (25-Nov, replaces the product pairs) the cross-sell suggestions (market-basket analysis of invoices,
           ml_cross_sell): the products with suggestions, the suggestions and how many are 'strong'; the 10
           strongest rules (evidence 'strong', highest rule_score, one per two products); the backtest
           (ml_cross_sell_backtest: the rules against the 5 best sellers - Hit Rate@5, Precision@5, Recall@5)
reorder   (25-Nov, replaces the stock run-out) the raw-material reorder plan: per priority (Critical / High /
           Medium / Low / Adequate) the materials, the materials to reorder, their units and INR; the total to
           reorder; the 10 most urgent materials (priority, then the fewest days of stock left); the chosen model
           with its WAPE % and test months (ml_material_models); the use forecast of all raw materials per month
           (ml_material_forecast, the 3 months ahead)

Before the first ML run (no ml_* tables) the reply is {"ready": false, "run_at": null, "data_to": null} with
empty parts - never a 500. A part that cannot be read stays empty and "error" says so. It does not use
warehouse.schema() (cached per process, so it would not see tables made after the site started).

cross_sell_lookup(code) (/api/insights?cross_sell=FG00006): the top 5 suggestions of one product code.
forecast_categories() (/api/insights?forecast_categories=1, 09-Dec): per forecast month the top product categories
(the hover lines of a forecast chart in the Assistant).
"""
import datetime
import decimal
import logging
import re

from .rag import warehouse

log = logging.getLogger(__name__)

ML_TABLES = ("ml_run_log", "ml_sales_forecast", "ml_customer_risk", "ml_customer_segments", "ml_cross_sell",
             "ml_reorder_plan")
# read only when they are there (an older ML run has none of them, and the page still works); 10-Dec:
# ml_forecast_coverage is one of these, so a run from before it stays "ready"
OPTIONAL_TABLES = ("ml_cross_sell_backtest", "ml_material_models", "ml_material_forecast", "ml_forecast_coverage")
RISK_LEVELS = ("High", "Medium", "Low")
PRIORITIES = ("Critical", "High", "Medium", "Low", "Adequate")   # ml_reorder_plan.risk_priority, most urgent first
MYSQL_DOWN = "The company data (MySQL) can't be read right now - please try again in a minute."
PART_FAILED = "Some insights can't be read right now."


def _empty_reorder():
    return {"report_date": None, "materials": 0, "counts": {priority: 0 for priority in PRIORITIES},
            "priorities": [{"priority": priority, "materials": 0, "reorder_materials": 0, "reorder_qty": 0.0,
                            "reorder_value": 0.0} for priority in PRIORITIES],
            "total": {"materials": 0, "reorder_qty": 0.0, "reorder_value": 0.0},
            "items": [], "model": None, "months": []}


def _empty_cross_sell():
    return {"products": 0, "suggestions": 0, "strong": 0, "strong_products": 0, "stock_report_date": None,
            "data_to": None, "rules": [], "backtest": None}


def empty():
    """The reply before the first ML run: ready false and every part empty."""
    return {
        "ready": False, "run_at": None, "data_to": None, "error": None,
        "forecast": {"model": None, "mape_pct": None, "history": [], "months": [], "products": [], "customers": [],
                     "interval": None},
        "risk": {"counts": {level: 0 for level in RISK_LEVELS}, "customers": []},
        "segments": [],
        "cross_sell": _empty_cross_sell(),
        "reorder": _empty_reorder(),
    }


def _value(value):
    """A MySQL value as JSON: Decimal -> number, date -> 'YYYY-MM-DD', datetime -> 'YYYY-MM-DDTHH:MM:SS'."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _rows(sql, params=(), max_rows=500):
    """[{column: value}, ...] of one fixed SELECT, read-only."""
    result = warehouse.run_select_params(sql, params, max_rows)
    return [{c: _value(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _ml_tables():
    """The ml_* tables of ss_gold this user can see (information_schema, read fresh each time)."""
    rows = _rows("SELECT table_name AS name FROM information_schema.tables "
                 "WHERE table_schema = %s AND LEFT(table_name, 3) = 'ml_'", (warehouse.database_name(),))
    return {str(r["name"]).lower() for r in rows}


def _counts(sql, keys):
    counts = {key: 0 for key in keys}
    for row in _rows(sql):
        counts[row["k"]] = int(row["n"])
    return counts


TOP_FORECAST = 10   # the products / customers of the forecast card

# 10-Dec: the ranges of the forecast and how often they held. low_* / high_* of ml_sales_forecast stay the 80 % range
# (the target level); the *_95 columns are the wider 95 % range. ml_forecast_coverage has the backtest result: of
# the values tested, how many fell inside their range. Both are optional - an older ML run has neither (the office
# PC until run_ml is run there), so the columns are checked first and the table is read only when it is there.
TARGET_PCT, WIDE_PCT = 80, 95
FORECAST_COVERAGE = "ml_forecast_coverage"
WIDE_COLUMNS = ("low_inr_95", "high_inr_95", "low_units_95", "high_units_95")
COLUMNS_SQL = ("SELECT column_name AS name FROM information_schema.columns "
               "WHERE table_schema = %s AND table_name = %s")
FORECAST_COVERAGE_SQL = (
    "SELECT level, measure, interval_pct, horizon_months, hits, tested, tested_months, coverage_pct, enough_data, "
    "calibrated, tested_from_month, tested_to_month FROM ml_forecast_coverage "
    "ORDER BY level, measure, interval_pct, horizon_months")


def _has_wide_columns():
    """True when ml_sales_forecast has the four *_95 columns (information_schema, read fresh each time)."""
    rows = _rows(COLUMNS_SQL, (warehouse.database_name(), "ml_sales_forecast"))
    columns = {str(r["name"]).lower() for r in rows}
    return all(name in columns for name in WIDE_COLUMNS)


def _whole(value):
    return int(value) if value is not None else 0


def _interval(tables, wide):
    """forecast.interval: the target level, the wider level (None when the forecast has no wider range) and the
    observed coverage of the backtests - or None when the run has no ml_forecast_coverage (or it is empty or
    cannot be read: the forecast is still shown, without any coverage). A row with too few tested values keeps
    its counts but never a percentage (coverage_pct None, enough False)."""
    if FORECAST_COVERAGE not in tables:
        return None
    try:
        rows = _rows(FORECAST_COVERAGE_SQL)
    except warehouse.QueryError as exc:   # e.g. a table of another shape: no coverage, the forecast stays
        log.warning("Insights: the forecast coverage could not be read: %s", exc)
        return None
    if not rows:
        return None
    coverage = []
    for row in rows:
        enough = row.get("enough_data") == "Y" and row.get("coverage_pct") is not None
        coverage.append({"level": row["level"], "measure": row["measure"], "interval_pct": _whole(row["interval_pct"]),
                         "horizon": _whole(row["horizon_months"]), "hits": _whole(row["hits"]),
                         "tested": _whole(row["tested"]), "tested_months": _whole(row.get("tested_months")),
                         "coverage_pct": round(float(row["coverage_pct"]), 1) if enough else None, "enough": enough})
    # the run's own facts (calibrated, the months tested) from the company row of the target level, all horizons
    main = next((r for r, c in zip(rows, coverage) if (c["level"], c["measure"], c["interval_pct"], c["horizon"])
                 == ("TOTAL", "INR", TARGET_PCT, 0)), rows[0])
    return {"target_pct": TARGET_PCT, "wide_pct": WIDE_PCT if wide else None,
            "calibrated": main.get("calibrated") == "Y", "tested_from": main.get("tested_from_month"),
            "tested_to": main.get("tested_to_month"), "coverage": coverage}


def _forecast(data_to, tables=()):
    # 10-Dec: the wider range is read only when its columns are there (an older run: NULL, so the SQL never fails)
    wide = _has_wide_columns()
    inr_wide = "f.low_inr_95 AS low_wide, f.high_inr_95 AS high_wide" if wide else "NULL AS low_wide, NULL AS high_wide"
    units_wide = ("f.low_units_95 AS low_units_wide, f.high_units_95 AS high_units_wide" if wide
                  else "NULL AS low_units_wide, NULL AS high_units_wide")
    months = _rows("SELECT f.sales_month AS month, f.period_start, f.period_end, f.forecast_inr AS forecast, "
                   f"f.low_inr AS low, f.high_inr AS high, {inr_wide}, f.model_name, f.mape_pct "
                   "FROM ml_sales_forecast f WHERE f.level = 'TOTAL' ORDER BY f.period_start")
    # 24-Nov: every product and customer has forecast rows now - only the top 10 of each are read
    products = _rows("SELECT f.product_code, f.product_description, f.sales_month AS month, f.forecast_units AS units, "
                     f"f.low_units, f.high_units, {units_wide}, f.forecast_inr AS forecast, f.low_inr AS low, "
                     "f.high_inr AS high FROM ml_sales_forecast f JOIN "
                     "(SELECT product_id FROM ml_sales_forecast WHERE level = 'PRODUCT' GROUP BY product_id "
                     f"ORDER BY SUM(forecast_units) DESC LIMIT {TOP_FORECAST}) t ON t.product_id = f.product_id "
                     "WHERE f.level = 'PRODUCT' ORDER BY f.period_start")
    customers = _rows("SELECT f.customer_code, f.customer_name, f.sales_month AS month, f.forecast_inr AS forecast, "
                      f"f.low_inr AS low, f.high_inr AS high, {inr_wide} FROM ml_sales_forecast f JOIN "
                      "(SELECT customer_id FROM ml_sales_forecast WHERE level = 'CUSTOMER' GROUP BY customer_id "
                      f"ORDER BY SUM(forecast_inr) DESC LIMIT {TOP_FORECAST}) t ON t.customer_id = f.customer_id "
                      "WHERE f.level = 'CUSTOMER' ORDER BY f.period_start")
    # the wider level is named only when the company forecast really has both ends of it
    has_wide = any(m.get("low_wide") is not None and m.get("high_wide") is not None for m in months)
    read = _sales_months(data_to)
    actual = {row["month"]: row["actual"] for row in read}
    history = read[-HISTORY_MONTHS:]
    first = months[0] if months else {}
    # 19-Dec: each month gets the actual net sales of the same sales month one year earlier (None = not in the data)
    return {"model": first.get("model_name"), "mape_pct": first.get("mape_pct"),
            "history": [{"month": h["month"], "actual": h["actual"], "last_year": actual.get(year_before(h["month"]))}
                        for h in history],
            "months": [dict({k: m.get(k) for k in ("month", "period_start", "period_end", "forecast", "low", "high",
                                                   "low_wide", "high_wide")},
                            last_year=actual.get(year_before(m.get("month")))) for m in months],
            "products": products, "customers": customers, "interval": _interval(tables, has_wide)}


HISTORY_MONTHS = 12        # the actual months the forecast chart shows
SALES_MONTHS_READ = 24     # 19-Dec: + the 12 before them, for the 'last year' values
# 19-Dec: the complete sales months (21st to 20th) up to data_to, newest first. c.sales_period_start >= the window
# start keeps only months that are whole inside the window (a month cut by the window is left out, never half
# counted); invoice_date <= CURDATE(): never a line dated after today.
SALES_MONTHS_SQL = (
    "SELECT c.sales_month AS month, SUM(il.net_taxable_value) AS actual "
    "FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id "
    "WHERE il.invoice_date >= %s AND il.invoice_date <= %s AND il.invoice_date <= CURDATE() "
    "AND c.sales_period_start >= %s AND c.sales_period_end <= %s "
    f"GROUP BY c.sales_month, c.sales_period_start ORDER BY c.sales_period_start DESC LIMIT {SALES_MONTHS_READ}")
MONTH_NAME = re.compile(r"([A-Za-z]{3}) (\d{4})")


def year_before(month):
    """The same sales month one year earlier: 'Oct 2026' -> 'Oct 2025'; None for a name that is no 'Mon YYYY'."""
    match = MONTH_NAME.fullmatch(str(month or "").strip())
    return f"{match.group(1)} {int(match.group(2)) - 1}" if match else None


def _sales_months(data_to):
    """[{"month", "actual"}, ...] oldest first: the last 24 complete sales months up to data_to (only ~25 months of
    invoices are read); [] without a data date."""
    if not data_to:
        return []
    since = (datetime.date.fromisoformat(data_to) - datetime.timedelta(days=31 * (SALES_MONTHS_READ + 1))).isoformat()
    rows = _rows(SALES_MONTHS_SQL, (since, data_to, since, data_to), SALES_MONTHS_READ)
    return [{"month": row["month"], "actual": row["actual"]} for row in rows][::-1]


def _risk():
    customers = _rows(
        "SELECT customer_name, risk_score, risk_level, reason, last_invoice_date, sales_last_3m_inr AS sales_last_3m, "
        "sales_prev_3m_inr AS sales_prev_3m, change_pct FROM ml_customer_risk "
        "ORDER BY risk_score DESC, normal_3m_inr DESC LIMIT 25")
    counts = _counts("SELECT risk_level AS k, COUNT(*) AS n FROM ml_customer_risk GROUP BY risk_level", RISK_LEVELS)
    return {"counts": counts, "customers": customers}


def _segments():
    rows = _rows("SELECT segment_name, COUNT(*) AS customers, SUM(sales_inr) AS sales_inr, "
                 "AVG(recency_days) AS avg_recency_days, AVG(invoices) AS avg_invoices "
                 "FROM ml_customer_segments GROUP BY segment_no, segment_name ORDER BY segment_no")
    for row in rows:
        row["customers"] = int(row["customers"])
        row["avg_recency_days"] = round(row["avg_recency_days"], 1) if row["avg_recency_days"] is not None else None
        row["avg_invoices"] = round(row["avg_invoices"], 1) if row["avg_invoices"] is not None else None
    return rows


TOP_RULES = 10      # the strongest cross-sell rules of the card
SUGGESTIONS = 5     # the suggestions of one product (ml_cross_sell keeps up to 5)

CROSS_SELL_COUNTS_SQL = (
    "SELECT COUNT(DISTINCT product_code) AS products, COUNT(*) AS suggestions, SUM(evidence = 'strong') AS strong, "
    "COUNT(DISTINCT CASE WHEN evidence = 'strong' THEN product_code END) AS strong_products, "
    "MAX(stock_report_date) AS stock_report_date, MAX(data_to) AS data_to FROM ml_cross_sell")
# the strongest rules: a few more rows are read, so that A -> B and B -> A can be kept once
CROSS_SELL_RULES_SQL = (
    "SELECT product_code, product_description, suggested_code, suggested_description, pair_invoices, "
    "product_invoices, confidence_pct, lift, rule_score, evidence FROM ml_cross_sell WHERE evidence = 'strong' "
    f"ORDER BY rule_score DESC, pair_invoices DESC, product_code, suggested_code LIMIT {TOP_RULES * 4}")
CROSS_SELL_BACKTEST_SQL = (
    "SELECT method, used, cases, hit_rate_pct, precision_pct, recall_pct, products_with_rules, train_period, "
    "test_period FROM ml_cross_sell_backtest ORDER BY used = 'Y' DESC, method")
CROSS_SELL_LOOKUP_SQL = (
    "SELECT product_code, product_description, product_category, suggestion_rank, suggested_code, "
    "suggested_description, suggested_category, pair_invoices, product_invoices, support_pct, confidence_pct, lift, "
    "evidence, suggested_stock, suggested_incoming, stock_report_date FROM ml_cross_sell "
    f"WHERE product_code = %s ORDER BY suggestion_rank LIMIT {SUGGESTIONS}")
PRODUCT_SQL = "SELECT product_code, product_description, product_category FROM dim_products WHERE product_code = %s LIMIT 1"
PRODUCT_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,29}")
LOOKUP_FAILED = "The cross-sell suggestions can't be read right now - please try again in a minute."
BAD_CODE = "Type a product code, e.g. FG00006."


def _cross_sell(tables):
    """The cross-sell card: counts, the strongest rules (one per two products) and the backtest (when its table
    is there)."""
    reply = _empty_cross_sell()
    counts = _rows(CROSS_SELL_COUNTS_SQL)
    if counts:
        row = counts[0]
        for key in ("products", "suggestions", "strong", "strong_products"):
            reply[key] = int(row.get(key) or 0)
        reply["stock_report_date"], reply["data_to"] = row.get("stock_report_date"), row.get("data_to")
    seen = set()
    for rule in _rows(CROSS_SELL_RULES_SQL):
        pair = frozenset((rule["product_code"], rule["suggested_code"]))
        if pair in seen:
            continue
        seen.add(pair)
        reply["rules"].append(rule)
        if len(reply["rules"]) == TOP_RULES:
            break
    if "ml_cross_sell_backtest" in tables:
        methods = _rows(CROSS_SELL_BACKTEST_SQL)
        if methods:
            first = methods[0]
            reply["backtest"] = {
                "train_period": first["train_period"], "test_period": first["test_period"],
                "products_with_rules": first["products_with_rules"],
                "methods": [{k: m[k] for k in ("method", "used", "cases", "hit_rate_pct", "precision_pct", "recall_pct")}
                            for m in methods]}
    return reply


def cross_sell_lookup(code):
    """The top 5 suggestions of one product code (/api/insights?cross_sell=FG00006). Returns (status, reply):
    400 for a code that cannot be one; otherwise 200 with product (None = no such product), its suggestions
    ([] = none) and error (a text when MySQL cannot be read now - never a 500)."""
    code = (code or "").strip().upper()
    reply = {"product_code": code, "product": None, "suggestions": [], "error": None}
    if not PRODUCT_CODE.fullmatch(code):
        return 400, dict(reply, error=BAD_CODE, detail=BAD_CODE)
    try:
        rows = _rows(CROSS_SELL_LOOKUP_SQL, (code,), SUGGESTIONS)
        if rows:
            first = rows[0]
            reply["product"] = {k: first[k] for k in ("product_code", "product_description", "product_category")}
        else:
            known = _rows(PRODUCT_SQL, (code,), 1)
            reply["product"] = known[0] if known else None
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Insights: the cross-sell suggestions of %s could not be read: %s", code, exc)
        reply["error"] = LOOKUP_FAILED
        return 200, reply
    reply["suggestions"] = [{k: v for k, v in row.items()
                             if k not in ("product_code", "product_description", "product_category")} for row in rows]
    return 200, reply


TOP_REORDER = 10    # the most urgent raw materials of the reorder card

REORDER_PRIORITY_SQL = (
    "SELECT risk_priority AS priority, priority_rank, COUNT(*) AS materials, SUM(reorder_qty > 0) AS reorder_materials, "
    "SUM(reorder_qty) AS reorder_qty, SUM(reorder_value) AS reorder_value, MAX(report_date) AS report_date "
    "FROM ml_reorder_plan GROUP BY risk_priority, priority_rank ORDER BY priority_rank")
REORDER_ITEMS_SQL = (
    "SELECT material_code, material_description, material_type, risk_priority, current_stock, incoming_qty, "
    "stock_position, lead_time_days, stock_cover_days, runout_date, order_by_date, reorder_qty, reorder_value "
    "FROM ml_reorder_plan ORDER BY priority_rank, stock_cover_days IS NULL, stock_cover_days, material_code "
    f"LIMIT {TOP_REORDER}")
REORDER_MODELS_SQL = ("SELECT model, wape_pct, test_months, chosen FROM ml_material_models "
                      "ORDER BY chosen = 'Y' DESC, wape_pct, model")
# the use forecast of ALL raw materials per month: only the forecast is added up (never low_qty / high_qty)
REORDER_MONTHS_SQL = ("SELECT forecast_month AS month, MIN(month_start) AS month_start, SUM(forecast_qty) AS forecast_qty "
                      "FROM ml_material_forecast GROUP BY forecast_month ORDER BY MIN(month_start)")


def _reorder(tables):
    """The raw-material reorder plan (ml_reorder_plan), its model (ml_material_models) and the monthly use forecast
    (ml_material_forecast) - the last two only when their table is there."""
    reply = _empty_reorder()
    by_priority = {row["priority"]: row for row in _rows(REORDER_PRIORITY_SQL)}
    names = list(PRIORITIES) + [name for name in by_priority if name not in PRIORITIES]
    reply["priorities"] = []
    for name in names:
        row = by_priority.get(name, {})
        reply["priorities"].append({"priority": name, "materials": int(row.get("materials") or 0),
                                    "reorder_materials": int(row.get("reorder_materials") or 0),
                                    "reorder_qty": float(row.get("reorder_qty") or 0),
                                    "reorder_value": round(float(row.get("reorder_value") or 0), 2)})
    reply["counts"] = {p["priority"]: p["materials"] for p in reply["priorities"]}
    reply["materials"] = sum(reply["counts"].values())
    reply["total"] = {"materials": sum(p["reorder_materials"] for p in reply["priorities"]),
                      "reorder_qty": sum(p["reorder_qty"] for p in reply["priorities"]),
                      "reorder_value": round(sum(p["reorder_value"] for p in reply["priorities"]), 2)}
    dates = [row["report_date"] for row in by_priority.values() if row.get("report_date")]
    reply["report_date"] = max(dates) if dates else None
    reply["items"] = _rows(REORDER_ITEMS_SQL)
    if "ml_material_models" in tables:
        models = _rows(REORDER_MODELS_SQL)
        if models:
            best = models[0]
            reply["model"] = {"name": best["model"], "wape_pct": best["wape_pct"], "test_months": best["test_months"],
                              "models": len(models),
                              "compared": [{"model": m["model"], "wape_pct": m["wape_pct"]} for m in models]}
    if "ml_material_forecast" in tables:
        reply["months"] = [{"month": m["month"], "month_start": m["month_start"],
                            "forecast_qty": round(float(m["forecast_qty"] or 0), 3)}
                           for m in _rows(REORDER_MONTHS_SQL)]
    return reply


def build():
    """The whole Insights reply (see the module text). Never raises for a MySQL problem."""
    reply = empty()
    try:
        tables = _ml_tables()
        if "ml_run_log" not in tables:
            return reply
        runs = _rows("SELECT run_at, data_to FROM ml_run_log WHERE run_id = (SELECT MAX(run_id) FROM ml_run_log) "
                     "ORDER BY run_at DESC LIMIT 1")
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Insights: the ML results could not be read: %s", exc)
        reply["error"] = MYSQL_DOWN
        return reply
    if not runs:
        return reply
    reply["run_at"], reply["data_to"] = runs[0]["run_at"], runs[0]["data_to"]
    reply["ready"] = all(name in tables for name in ML_TABLES)
    parts = [("forecast", "ml_sales_forecast", lambda: _forecast(reply["data_to"], tables)),
             ("risk", "ml_customer_risk", _risk), ("segments", "ml_customer_segments", _segments),
             ("cross_sell", "ml_cross_sell", lambda: _cross_sell(tables)),
             ("reorder", "ml_reorder_plan", lambda: _reorder(tables))]
    for key, table, make in parts:
        if table not in tables:
            continue
        try:
            reply[key] = make()
        except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
            log.warning("Insights: %s could not be read: %s", key, exc)
            reply["error"] = PART_FAILED
        except Exception:   # a bug or a surprise in one part: logged, the page still shows the rest
            log.exception("Insights: the part %s failed", key)
            reply["error"] = PART_FAILED
    return reply


# 09-Dec: the hover lines of a forecast chart in the Assistant (/api/insights?forecast_categories=1): per forecast
# sales month the top product categories (SUM of the level 'PRODUCT' rows by dim_products.product_category - the
# client category, business rule 'Groups of the forecast') and the 'Not classified' amount, so the tooltip of the
# company forecast shows where the money comes from. The same split the AI gives for "split it by category".
# One small grouped query (6 months x 8 groups), read-only, no AI call.
TOP_CATEGORIES = 3   # categories named per month in the tooltip
NOT_CLASSIFIED = "Not classified"
FORECAST_CATEGORIES_SQL = (
    "SELECT f.sales_month, MIN(f.period_start) AS period_start, "
    "COALESCE(p.product_category, 'Not classified') AS category, SUM(f.forecast_inr) AS forecast_inr "
    "FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id "
    "WHERE f.level = 'PRODUCT' GROUP BY f.sales_month, category ORDER BY period_start, forecast_inr DESC")
CATEGORIES_FAILED = "The forecast by category can't be read right now."


def forecast_categories():
    """{"months": [{"sales_month": "Nov 2026", "top": [{"category", "forecast_inr"}, ...up to 3 real categories],
    "not_classified": INR, "products_inr": INR of all PRODUCT rows}], "error": None} - months in order; [] before
    the first ML run (no ml_sales_forecast); error = a text when MySQL cannot be read now (never a 500)."""
    reply = {"months": [], "error": None}
    try:
        if "ml_sales_forecast" not in _ml_tables():
            return reply
        rows = _rows(FORECAST_CATEGORIES_SQL)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Insights: the forecast by category could not be read: %s", exc)
        reply["error"] = CATEGORIES_FAILED
        return reply
    months = {}
    for row in rows:  # in month order, biggest category first
        month = months.setdefault(row["sales_month"], {"sales_month": row["sales_month"], "top": [],
                                                       "not_classified": 0.0, "products_inr": 0.0})
        amount = float(row["forecast_inr"] or 0)
        month["products_inr"] += amount
        if row["category"] == NOT_CLASSIFIED:
            month["not_classified"] += amount
        elif len(month["top"]) < TOP_CATEGORIES:
            month["top"].append({"category": row["category"], "forecast_inr": amount})
    for month in months.values():
        month["products_inr"] = round(month["products_inr"], 2)
        month["not_classified"] = round(month["not_classified"], 2)
    reply["months"] = list(months.values())
    return reply


# 10-Dec: the hover lines of an actual-sales chart in the Assistant (/api/insights?sales_categories=1): per sales
# month (21st to 20th, dim_calendar.sales_month) the top product categories of net sales (SUM(net_taxable_value):
# credit notes already negative) and the 'Not classified' amount (service lines and products without a category).
# One small grouped query (about 31 months x 8 groups), read-only, no AI call; never a day after today.
SALES_CATEGORIES_SQL = (
    "SELECT c.sales_month, MIN(c.sales_period_start) AS period_start, "
    "COALESCE(p.product_category, 'Not classified') AS category, SUM(il.net_taxable_value) AS net_sales_inr "
    "FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id "
    "JOIN dim_products p ON p.product_id = il.product_id "
    "WHERE c.full_date <= CURDATE() "
    "GROUP BY c.sales_month, category ORDER BY period_start, net_sales_inr DESC")
SALES_CATEGORIES_FAILED = "The sales by category can't be read right now."


def sales_categories():
    """{"months": [{"sales_month": "Oct 2026", "top": [{"category", "net_sales_inr"}, ...up to 3 real categories],
    "not_classified": INR, "total_inr": INR of the month}], "error": None} - months in order; error = a text when
    MySQL cannot be read now (never a 500)."""
    reply = {"months": [], "error": None}
    try:
        rows = _rows(SALES_CATEGORIES_SQL)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Insights: the sales by category could not be read: %s", exc)
        reply["error"] = SALES_CATEGORIES_FAILED
        return reply
    months = {}
    for row in rows:  # in month order, biggest category first
        month = months.setdefault(row["sales_month"], {"sales_month": row["sales_month"], "top": [],
                                                       "not_classified": 0.0, "total_inr": 0.0})
        amount = float(row["net_sales_inr"] or 0)
        month["total_inr"] += amount
        if row["category"] == NOT_CLASSIFIED:
            month["not_classified"] += amount
        elif len(month["top"]) < TOP_CATEGORIES:
            month["top"].append({"category": row["category"], "net_sales_inr": round(amount, 2)})
    for month in months.values():
        month["total_inr"] = round(month["total_inr"], 2)
        month["not_classified"] = round(month["not_classified"], 2)
    reply["months"] = list(months.values())
    return reply
