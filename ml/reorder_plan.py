"""reorder_plan.py - raw-material use forecast and reorder plan (replaces stock_runout.py, 25-Nov).

Raw materials are never sold: they are used in production. Their use is the 'Production' issues (negative
quantity) of the stock ledger (fact_stock_ledger, every Inventory Audit Report); purchases are the receipts.

1. Monthly use per raw material for every complete calendar month of the ledger (Apr 2024 - Oct 2026).
2. A multivariate model learns the use 1..3 months ahead of a month from: the material's own last months
   (lags, 3 / 6 / 12-month means, variation, the same month last year, growth, months used), its material type
   (e.g. 'Cast iron housing blank'), the company's total raw-material use, the finished goods produced and sold,
   the open sales orders and the season. Three models (Random Forest, Extra Trees, Gradient Boosting) and the
   rule 'average of the last 6 months' are checked on the last 3 complete months held back; the lowest WAPE
   wins and is retrained on all the months. 10 % / 90 % quantile models give an 80 % range.
3. The reorder plan per raw material (the planning formulas of the inventory notebook):
     stock_position     = current stock (newest stock report) + ordered from supplier - ordered by customers
     avg_daily_demand   = forecast use of the next 3 months / 3 / 30.44
     lead_time_demand   = ceil(avg_daily_demand x lead time)               (lead time NULL -> median lead time)
     safety_stock       = ceil(1.65 x std of the last 6 months' use x sqrt(lead time / 30.44))
     reorder_point      = max(minimum inventory, lead_time_demand + safety_stock)
     order_up_to_level  = max(reorder_point, ceil(lead_time_demand + safety_stock + 30 days of demand))
     reorder_qty        = order_up_to_level - stock_position when stock_position <= reorder_point, else 0
     stock_cover_days   = stock_position / avg_daily_demand; runout_date = report_date + cover days;
     order_by_date      = runout_date - lead time (the last day an order arrives in time)
     risk_priority      Critical (no stock) / High (runs out within the lead time) / Medium (at or below the
                        reorder point: order now) / Low (runs out within lead time + 30 days) / Adequate
"""
import math
import re
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor

from .db import MlTable, as_date, day_text

SCENARIO = "reorder_plan"
HORIZON = 3              # calendar months forecast
TEST_MONTHS = 3          # months held back in the backtest
MIN_ORIGIN = 5           # the first origin month (index) used for training
SAFETY_FACTOR = 1.65     # about 95 % service level
REVIEW_DAYS = 30         # days between two order reviews
DAYS_PER_MONTH = 30.44
DEFAULT_LEAD_TIME = 30
RANDOM_STATE = 42
PRIORITIES = ["Critical", "High", "Medium", "Low", "Adequate"]
BASELINE = "Average of the last 6 months"

PLAN_TABLE = MlTable("ml_reorder_plan", (
    "Raw-material reorder plan (ML): one row per raw material - stock of the newest stock report, open purchase "
    "orders, the ML forecast use of the next 3 months, days of stock left, run-out date, safety stock, reorder "
    "point, recommended reorder quantity and value, risk_priority (Critical / High / Medium / Low / Adequate). "
    "Made by ml/run_ml.py."), [
    ("material_id", "INT NOT NULL", "-> dim_products.product_id of the raw material."),
    ("material_code", "VARCHAR(30) NOT NULL", "SAP item code of the raw material, e.g. 'RM0021'."),
    ("material_description", "VARCHAR(255)", "Item description, e.g. 'Cast iron housing blank 21'."),
    ("material_type", "VARCHAR(100)", "The description without its number, e.g. 'Cast iron housing blank', 'Shaft FC200'."),
    ("risk_priority", "VARCHAR(10)", "'Critical' = no stock (stock_position 0 or less); 'High' = runs out before a new order can arrive (stock_cover_days <= lead_time_days); 'Medium' = at or below the reorder point - order now; 'Low' = runs out within lead time + 30 days - order at the next review; 'Adequate' = enough stock."),
    ("priority_rank", "TINYINT", "1 Critical, 2 High, 3 Medium, 4 Low, 5 Adequate (ORDER BY priority_rank for the most urgent first)."),
    ("report_date", "DATE", "Date of the stock report the stock comes from (the newest fact_stock_ledger.report_date)."),
    ("current_stock", "DECIMAL(15,3)", "Stock quantity on report_date (the 'Closing balance' cumulative_qty)."),
    ("incoming_qty", "DECIMAL(15,3)", "Ordered from the supplier, not yet received (dim_products.ordered_from_supplier_qty)."),
    ("reserved_qty", "DECIMAL(15,3)", "Ordered by customers (dim_products.ordered_by_customers_qty; 0 for raw materials)."),
    ("stock_position", "DECIMAL(15,3)", "current_stock + incoming_qty - reserved_qty."),
    ("lead_time_days", "SMALLINT", "Supplier lead time in days (dim_products.lead_time_days; when not set in SAP: the median of the raw materials)."),
    ("lead_time_source", "VARCHAR(10)", "'SAP' = from the item master; 'median' = not set in SAP, the median lead time used."),
    ("minimum_inventory", "DECIMAL(15,3)", "Minimum inventory level set in SAP (dim_products.minimum_inventory_qty)."),
    ("forecast_qty_3m", "DECIMAL(15,3)", "ML forecast use of the next 3 calendar months (forecast_months), summed."),
    ("avg_monthly_forecast", "DECIMAL(15,3)", "forecast_qty_3m / 3."),
    ("avg_daily_demand", "DECIMAL(15,4)", "avg_monthly_forecast / 30.44."),
    ("recent_monthly_std", "DECIMAL(15,3)", "Standard deviation of the use in the last 6 complete months."),
    ("lead_time_demand", "DECIMAL(15,3)", "ceil(avg_daily_demand x lead_time_days): the use while an order is on its way."),
    ("safety_stock", "DECIMAL(15,3)", "ceil(1.65 x recent_monthly_std x sqrt(lead_time_days / 30.44)): extra stock for uneven use."),
    ("reorder_point", "DECIMAL(15,3)", "max(minimum_inventory, lead_time_demand + safety_stock): order when stock_position falls to this."),
    ("order_up_to_level", "DECIMAL(15,3)", "max(reorder_point, ceil(lead_time_demand + safety_stock + 30 days of demand)): the level an order fills up to."),
    ("reorder_qty", "DECIMAL(15,3)", "Recommended order quantity = order_up_to_level - stock_position when stock_position <= reorder_point, else 0."),
    ("unit_cost", "DECIMAL(15,2)", "Price per unit in INR (dim_products.amount)."),
    ("reorder_value", "DECIMAL(15,2)", "reorder_qty x unit_cost, INR: the estimated value of the recommended order."),
    ("stock_cover_days", "DECIMAL(9,1)", "Days the stock_position lasts at avg_daily_demand. NULL when no use is forecast."),
    ("runout_date", "DATE", "report_date + stock_cover_days: the day the stock runs out at the forecast use (counted from report_date, not today). NULL when no use is forecast."),
    ("order_by_date", "DATE", "runout_date - lead_time_days: the last day to order so it arrives before the run-out. NULL when no use is forecast."),
    ("forecast_months", "VARCHAR(60)", "The 3 months forecast, e.g. 'Nov 2026, Dec 2026, Jan 2027'."),
    ("model", "VARCHAR(60)", "The model that made the forecast (the winner of the backtest)."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["material_code"], indexes=["risk_priority", "material_id"])

FORECAST_TABLE = MlTable("ml_material_forecast", (
    "Raw-material use forecast (ML): one row per raw material and calendar month for the next 3 months - the "
    "forecast use (quantity issued to production) with an 80 % range. Made by ml/run_ml.py."), [
    ("material_id", "INT NOT NULL", "-> dim_products.product_id of the raw material."),
    ("material_code", "VARCHAR(30) NOT NULL", "SAP item code, e.g. 'RM0021'."),
    ("material_description", "VARCHAR(255)", "Item description."),
    ("material_type", "VARCHAR(100)", "The description without its number, e.g. 'Cast iron housing blank'."),
    ("forecast_month", "VARCHAR(10) NOT NULL", "Calendar month forecast, e.g. 'Nov 2026'."),
    ("month_start", "DATE", "First day of the month."),
    ("month_end", "DATE", "Last day of the month."),
    ("months_ahead", "TINYINT", "1 = the month after the newest stock report, 2, 3."),
    ("forecast_qty", "DECIMAL(15,3)", "Forecast use (quantity issued to production) in the month."),
    ("low_qty", "DECIMAL(15,3)", "Low end of the 80 % range (10 % quantile). Never add low_qty up over many materials."),
    ("high_qty", "DECIMAL(15,3)", "High end of the 80 % range (90 % quantile). Never add high_qty up over many materials."),
    ("model", "VARCHAR(60)", "The model that made the forecast."),
    ("data_to", "DATE", "The newest stock report date the forecast is made from."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["material_code", "forecast_month"], indexes=["forecast_month", "material_id"])

MODELS_TABLE = MlTable("ml_material_models", (
    "The models compared for the raw-material use forecast (ML): each model's error on the last 3 complete months "
    "held back (backtest). chosen = 'Y' for the model used. Made by ml/run_ml.py."), [
    ("model", "VARCHAR(60) NOT NULL", "Model name, e.g. 'Random Forest', 'Average of the last 6 months'."),
    ("wape_pct", "DECIMAL(9,2)", "WAPE % = sum of |actual - forecast| / sum of actual over every material and test month (lower is better)."),
    ("mae", "DECIMAL(15,3)", "Mean absolute error per material and month, in units."),
    ("total_error_pct", "DECIMAL(9,2)", "(forecast - actual) / actual of the total use of the test months, % (+ = too high)."),
    ("actual_units", "DECIMAL(15,3)", "Actual use of the test months, all materials."),
    ("predicted_units", "DECIMAL(15,3)", "Forecast use of the test months, all materials."),
    ("test_months", "VARCHAR(40)", "The months held back, e.g. 'Aug 2026 - Oct 2026'."),
    ("chosen", "CHAR(1)", "'Y' = the model with the lowest WAPE, used for the forecast; 'N' = not chosen."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["model"])

TABLE = PLAN_TABLE       # the scenario's main table (ml_run_log.result_table)
TABLES = [PLAN_TABLE, FORECAST_TABLE, MODELS_TABLE]


# ---------- data ----------

def material_type(description):
    """'Cast iron housing blank 419' -> 'Cast iron housing blank'; 'Rotor FC200 type 1' -> 'Rotor FC200'."""
    text = re.sub(r"\s+", " ", str(description or "")).strip()
    return re.sub(r"\s+(type\s+)?\d+$", "", text, flags=re.I).strip() or text


def complete_months(moves, report_date):
    """The calendar months of the ledger up to the newest complete one (the report month when the report is
    dated on the month's last day, else the month before)."""
    first = pd.to_datetime(moves["posting_date"]).min().to_period("M")
    report = pd.Timestamp(report_date)
    last = report.to_period("M") if report.is_month_end else report.to_period("M") - 1
    return pd.period_range(first, last, freq="M")


def monthly(frame, date_column, value_column, months, key=None, ids=None):
    """A month matrix: (len(ids) x len(months)) with key, else one row (the company)."""
    f = frame.copy()
    f["month"] = pd.to_datetime(f[date_column]).dt.to_period("M")
    f = f[f["month"].isin(months)]
    if key is None:
        series = f.groupby("month")[value_column].sum()
        return series.reindex(months, fill_value=0).to_numpy(dtype=float)[None, :]
    table = f.pivot_table(index=key, columns="month", values=value_column, aggfunc="sum", fill_value=0)
    return table.reindex(index=ids, columns=months, fill_value=0).to_numpy(dtype=float)


def open_orders_at_month_end(lines, orders, months):
    """Finished-goods quantity ordered but not yet invoiced at the end of each month (the whole company)."""
    ends = months.to_timestamp(how="end").normalize().to_numpy()
    so_date = pd.to_datetime(lines["so_date"]).to_numpy()
    inv_date = pd.to_datetime(lines["invoice_date"]).to_numpy()
    qty = lines["net_quantity"].astype(float).to_numpy()
    out = np.zeros(len(ends))
    known = ~pd.isna(so_date)
    for m, end in enumerate(ends):
        out[m] = qty[known & (so_date <= end) & (inv_date > end)].sum()
    if orders is not None and len(orders) and "status" in orders:
        still_open = orders[(orders["status"] == "Open") & (pd.to_datetime(orders["order_date"]) <= ends[-1])]
        out[-1] += still_open["quantity"].astype(float).fillna(0).sum()
    return np.clip(out, 0, None)[None, :]


# ---------- features ----------

def _window(Y, t, k):
    """Mean of the last k months up to t (fewer when the history is shorter)."""
    start = max(0, t - k + 1)
    return Y[:, start:t + 1].mean(axis=1)


def features(panel, t, h):
    """One feature row per material for origin month t (the newest month known) and horizon h (1..3)."""
    Y, types = panel["use"], panel["type_of"]
    n = Y.shape[0]
    lag = [Y[:, t - i] if t - i >= 0 else np.zeros(n) for i in range(3)]
    mean3, mean6, mean12 = _window(Y, t, 3), _window(Y, t, 6), _window(Y, t, 12)
    prior3 = Y[:, max(0, t - 5):max(1, t - 2)].mean(axis=1) if t >= 3 else mean3
    growth = np.where(prior3 > 0, mean3 / np.where(prior3 > 0, prior3, 1), 1.0)
    std6 = Y[:, max(0, t - 5):t + 1].std(axis=1, ddof=1) if t >= 1 else np.zeros(n)
    used12 = (Y[:, max(0, t - 11):t + 1] > 0).sum(axis=1)
    last_year = t + h - 12
    same_month_ly = Y[:, last_year] if last_year >= 0 else mean12
    used_before = (np.cumsum(Y[:, :t + 1] > 0, axis=1) > 0)
    age = used_before.sum(axis=1)
    type_mean3 = np.zeros(n)
    for code in np.unique(types):
        pick = types == code
        type_mean3[pick] = mean3[pick].mean()
    company = panel["company"]
    c3 = _window(company, t, 3)[0]
    c3_ly = _window(company, t - 12, 3)[0] if t >= 14 else c3
    production3 = _window(panel["production"], t, 3)[0]
    sales3 = _window(panel["fg_sales"], t, 3)[0]
    open_now = panel["open_orders"][0, t]
    month_of_year = panel["months"][t + h].month if t + h < len(panel["months"]) else \
        (panel["months"][-1] + (t + h - len(panel["months"]) + 1)).month
    columns = [*lag, mean3, mean6, mean12, std6, used12, same_month_ly, growth, age, type_mean3,
               np.full(n, c3), np.full(n, c3 / c3_ly if c3_ly else 1.0), np.full(n, production3),
               np.full(n, sales3), np.full(n, open_now), np.full(n, h), np.full(n, month_of_year)]
    return np.column_stack(columns).astype(float)


FEATURE_NAMES = ["lag_0", "lag_1", "lag_2", "mean_3", "mean_6", "mean_12", "std_6", "months_used_12",
                 "same_month_last_year", "growth_3_vs_3", "months_since_first_use", "type_mean_3",
                 "company_use_mean_3", "company_use_yoy", "fg_production_mean_3", "fg_sales_mean_3",
                 "open_orders", "months_ahead", "month_of_year"]


def training_rows(panel, last_target):
    """Feature rows and targets for every origin t >= MIN_ORIGIN and horizon h with t + h <= last_target
    (only materials already used by month t)."""
    Y = panel["use"]
    X, y = [], []
    for t in range(MIN_ORIGIN, last_target):
        seen = (Y[:, :t + 1] > 0).any(axis=1)
        for h in range(1, HORIZON + 1):
            if t + h > last_target:
                break
            X.append(features(panel, t, h)[seen])
            y.append(Y[seen, t + h])
    return np.vstack(X), np.concatenate(y)


def candidates():
    return {
        "Random Forest": RandomForestRegressor(n_estimators=250, min_samples_leaf=2, random_state=RANDOM_STATE,
                                               n_jobs=2),
        "Extra Trees": ExtraTreesRegressor(n_estimators=250, min_samples_leaf=2, random_state=RANDOM_STATE,
                                           n_jobs=2),
        "Gradient Boosting": HistGradientBoostingRegressor(loss="poisson", max_iter=250, learning_rate=0.05,
                                                           max_leaf_nodes=31, l2_regularization=1.0,
                                                           random_state=RANDOM_STATE),
    }


def quantile_models(X, y):
    out = {}
    for q in (0.1, 0.9):
        m = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=200, learning_rate=0.05,
                                          max_leaf_nodes=31, random_state=RANDOM_STATE)
        out[q] = m.fit(X, y)
    return out


def predict(model, panel, t):
    """(materials x HORIZON) forecast from origin t; model None = the 6-month average rule."""
    if model is None:
        return np.repeat(_window(panel["use"], t, 6)[:, None], HORIZON, axis=1)
    return np.column_stack([np.clip(model.predict(features(panel, t, h)), 0, None) for h in range(1, HORIZON + 1)])


def wape(actual, forecast):
    total = np.abs(actual).sum()
    return float(100 * np.abs(actual - forecast).sum() / total) if total else float("nan")


def month_name(period):
    return period.strftime("%b %Y")


def backtest(panel):
    """Train on the months before the last TEST_MONTHS, forecast those months 1..3 ahead and score every
    candidate + the 6-month average. Returns the comparison rows (best first) and the range coverage %."""
    n = panel["use"].shape[1]
    origin = n - 1 - TEST_MONTHS
    actual = panel["use"][:, origin + 1:origin + 1 + TEST_MONTHS]
    X, y = training_rows(panel, origin)
    rows = []
    for name, model in [*candidates().items(), (BASELINE, None)]:
        fitted = model.fit(X, y) if model is not None else None
        forecast = predict(fitted, panel, origin)
        total_actual, total_forecast = actual.sum(), forecast.sum()
        rows.append({"model": name, "wape_pct": round(wape(actual, forecast), 2),
                     "mae": round(float(np.abs(actual - forecast).mean()), 3),
                     "total_error_pct": round(100 * (total_forecast - total_actual) / total_actual, 2)
                     if total_actual else None,
                     "actual_units": round(float(total_actual), 3), "predicted_units": round(float(total_forecast), 3)})
    rows.sort(key=lambda r: (r["wape_pct"], r["mae"]))
    q = quantile_models(X, y)
    low = np.column_stack([q[0.1].predict(features(panel, origin, h)) for h in range(1, HORIZON + 1)])
    high = np.column_stack([q[0.9].predict(features(panel, origin, h)) for h in range(1, HORIZON + 1)])
    coverage = float(100 * ((actual >= np.clip(low, 0, None)) & (actual <= high)).mean())
    months = panel["months"]
    test = f"{month_name(months[origin + 1])} - {month_name(months[origin + TEST_MONTHS])}"
    return rows, coverage, test


# ---------- the plan ----------

def plan(materials, forecast_3m, recent_std, report_date):
    """The reorder plan columns (see the module text) for a materials frame with current_stock, incoming_qty,
    reserved_qty, lead_time_days, minimum_inventory, unit_cost."""
    p = materials.copy()
    lead_times = p["lead_time_days"].where(p["lead_time_days"] > 0)
    median = lead_times.median()
    default = float(median) if pd.notna(median) else DEFAULT_LEAD_TIME
    p["lead_time_source"] = np.where(lead_times.notna(), "SAP", "median")
    p["lead_time_days"] = lead_times.fillna(default).clip(lower=1).round().astype(int)
    p["stock_position"] = p["current_stock"] + p["incoming_qty"] - p["reserved_qty"]
    p["forecast_qty_3m"] = forecast_3m
    p["avg_monthly_forecast"] = forecast_3m / HORIZON
    p["avg_daily_demand"] = p["avg_monthly_forecast"] / DAYS_PER_MONTH
    p["recent_monthly_std"] = recent_std
    p["lead_time_demand"] = np.ceil(p["avg_daily_demand"] * p["lead_time_days"])
    p["safety_stock"] = np.ceil(SAFETY_FACTOR * p["recent_monthly_std"] * np.sqrt(p["lead_time_days"] / DAYS_PER_MONTH))
    p["reorder_point"] = np.maximum(p["minimum_inventory"], p["lead_time_demand"] + p["safety_stock"])
    p["order_up_to_level"] = np.maximum(
        p["reorder_point"], np.ceil(p["lead_time_demand"] + p["safety_stock"] + p["avg_daily_demand"] * REVIEW_DAYS))
    due = p["stock_position"] <= p["reorder_point"]
    p["reorder_qty"] = np.where(due, np.ceil(np.maximum(0, p["order_up_to_level"] - p["stock_position"])), 0.0)
    p["reorder_value"] = (p["reorder_qty"] * p["unit_cost"]).round(2)
    demand = p["avg_daily_demand"].where(p["avg_daily_demand"] > 0)
    p["stock_cover_days"] = (p["stock_position"].clip(lower=0) / demand).round(1)
    report = pd.Timestamp(report_date)
    cover = p["stock_cover_days"]
    p["runout_date"] = [report + pd.Timedelta(days=math.floor(c)) if pd.notna(c) else pd.NaT for c in cover]
    p["order_by_date"] = [r - pd.Timedelta(days=int(lt)) if pd.notna(r) else pd.NaT
                          for r, lt in zip(p["runout_date"], p["lead_time_days"])]
    has_demand = demand.notna()
    p["risk_priority"] = np.select(
        [p["stock_position"] <= 0,
         has_demand & (cover <= p["lead_time_days"]),
         due & (p["reorder_qty"] > 0),        # also with no forecast use: below the SAP minimum inventory
         has_demand & (cover <= p["lead_time_days"] + REVIEW_DAYS)],
        PRIORITIES[:4], default="Adequate")
    p["priority_rank"] = p["risk_priority"].map({k: i + 1 for i, k in enumerate(PRIORITIES)})
    return p


def build_panel(inputs):
    """The month matrices the model learns from (raw materials x complete months) + the company series."""
    moves = inputs["material_moves"]
    report_date = inputs["material_stock_date"]
    months = complete_months(moves, report_date)
    materials = inputs["materials"].sort_values("material_code").reset_index(drop=True)
    ids = materials["material_id"].tolist()
    use = moves[moves["quantity"] < 0].assign(use=lambda f: -f["quantity"].astype(float))
    Y = monthly(use, "posting_date", "use", months, key="product_id", ids=ids)
    types = materials["material_type"].astype("category").cat.codes.to_numpy()
    lines = inputs["lines"]
    fg_ids = set(inputs["products"].loc[inputs["products"]["item_group"] == "Finished goods", "product_id"])
    fg_lines = lines[lines["product_id"].isin(fg_ids)]
    panel = {"use": Y, "type_of": types, "months": months, "company": Y.sum(axis=0)[None, :],
             "production": monthly(inputs["fg_production"], "posting_date", "quantity", months),
             "fg_sales": monthly(fg_lines, "invoice_date", "net_quantity", months),
             "open_orders": open_orders_at_month_end(fg_lines, inputs["orders"], months)}
    return panel, materials


def trained_on(inputs, data_to, rows):
    """ml_run_log.trained_on, e.g. '31 complete months Apr 2024 - Oct 2026 of raw-material use ...'."""
    if not rows:
        return None
    months = complete_months(inputs["material_moves"], inputs["material_stock_date"])
    return (f"{len(months)} complete months {month_name(months[0])} - {month_name(months[-1])} of raw-material use "
            f"(Production issues in the stock ledger) per material, finished goods produced and sold, open orders; "
            f"stock report {day_text(inputs['material_stock_date'])}")


def run(inputs, data_to, run_at, save_csv):
    if inputs["material_moves"].empty or inputs["materials"].empty:
        return {t: [] for t in TABLES}, ("backtest WAPE %", None), ["no raw-material movements found"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        panel, materials = build_panel(inputs)
        months = panel["months"]
        n = len(months)
        comparison, coverage, test = backtest(panel)
        best = comparison[0]["model"]
        X, y = training_rows(panel, n - 1)
        model = candidates()[best].fit(X, y) if best in candidates() else None
        point = predict(model, panel, n - 1)
        q = quantile_models(X, y)
        low = np.column_stack([q[0.1].predict(features(panel, n - 1, h)) for h in range(1, HORIZON + 1)])
        high = np.column_stack([q[0.9].predict(features(panel, n - 1, h)) for h in range(1, HORIZON + 1)])
    low, high = np.minimum(np.clip(low, 0, None), point), np.maximum(high, point)
    future = [months[-1] + h for h in range(1, HORIZON + 1)]
    names = [month_name(m) for m in future]
    report_date = as_date(inputs["material_stock_date"])

    history = pd.DataFrame(panel["use"], columns=[month_name(m) for m in months])
    history.insert(0, "material_code", materials["material_code"])
    save_csv(history, "raw_material_monthly_use.csv")

    recent_std = panel["use"][:, -6:].std(axis=1, ddof=1)
    p = plan(materials, point.sum(axis=1), recent_std, report_date)
    p["forecast_months"] = ", ".join(names)
    p["model"] = best
    save_csv(p.drop(columns=["material_type"]), "raw_material_reorder_plan.csv")

    forecast_rows = []
    for i, m in enumerate(materials.itertuples()):
        for h, period in enumerate(future):
            forecast_rows.append({
                "material_id": int(m.material_id), "material_code": m.material_code,
                "material_description": m.material_description, "material_type": m.material_type,
                "forecast_month": names[h], "month_start": period.start_time.date(),
                "month_end": period.end_time.date(), "months_ahead": h + 1,
                "forecast_qty": round(float(point[i, h]), 3), "low_qty": round(float(low[i, h]), 3),
                "high_qty": round(float(high[i, h]), 3), "model": best, "data_to": report_date, "run_at": run_at})
    save_csv(pd.DataFrame(forecast_rows).drop(columns=["run_at"]), "raw_material_monthly_forecast.csv")

    plan_rows = []
    number = lambda v, d=3: None if pd.isna(v) else round(float(v), d)
    for r in p.itertuples():
        plan_rows.append({
            "material_id": int(r.material_id), "material_code": r.material_code,
            "material_description": r.material_description, "material_type": r.material_type,
            "risk_priority": r.risk_priority, "priority_rank": int(r.priority_rank), "report_date": report_date,
            "current_stock": number(r.current_stock), "incoming_qty": number(r.incoming_qty),
            "reserved_qty": number(r.reserved_qty), "stock_position": number(r.stock_position),
            "lead_time_days": int(r.lead_time_days), "lead_time_source": r.lead_time_source,
            "minimum_inventory": number(r.minimum_inventory), "forecast_qty_3m": number(r.forecast_qty_3m),
            "avg_monthly_forecast": number(r.avg_monthly_forecast), "avg_daily_demand": number(r.avg_daily_demand, 4),
            "recent_monthly_std": number(r.recent_monthly_std), "lead_time_demand": number(r.lead_time_demand),
            "safety_stock": number(r.safety_stock), "reorder_point": number(r.reorder_point),
            "order_up_to_level": number(r.order_up_to_level), "reorder_qty": number(r.reorder_qty),
            "unit_cost": number(r.unit_cost, 2), "reorder_value": number(r.reorder_value, 2),
            "stock_cover_days": number(r.stock_cover_days, 1), "runout_date": as_date(r.runout_date),
            "order_by_date": as_date(r.order_by_date), "forecast_months": r.forecast_months, "model": best,
            "run_at": run_at})

    model_rows = [{**row, "test_months": test, "chosen": "Y" if row["model"] == best else "N", "run_at": run_at}
                  for row in comparison]
    save_csv(pd.DataFrame(model_rows).drop(columns=["run_at"]), "raw_material_model_comparison.csv")

    counts = p["risk_priority"].value_counts().to_dict()
    summary = [
        f"{len(materials)} raw materials, {n} complete months {month_name(months[0])} - {month_name(months[-1])}, "
        f"stock report {report_date:%d-%b-%Y}; forecast {names[0]} - {names[-1]}",
        "backtest " + test + ": " + ", ".join(f"{r['model']} WAPE {r['wape_pct']} %" for r in comparison)
        + f"; chosen: {best}; 80 % range held the actual {coverage:.0f} % of the time",
        ", ".join(f"{k}: {counts.get(k, 0)}" for k in PRIORITIES)
        + f"; to reorder: {int((p['reorder_qty'] > 0).sum())} materials, {p['reorder_qty'].sum():,.0f} units, "
          f"INR {p['reorder_value'].sum():,.2f}",
    ]
    results = {PLAN_TABLE: plan_rows, FORECAST_TABLE: forecast_rows, MODELS_TABLE: model_rows}
    return results, ("backtest WAPE % (raw-material use, last 3 months)", comparison[0]["wape_pct"]), summary
