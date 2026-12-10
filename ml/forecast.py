"""forecast.py - the sales forecast (24-Nov-2026: ONE multivariate model for products AND customers).

For the next 6 SALES months (21st to 20th) after the newest complete sales month it forecasts:
  - every PRODUCT sold in the last 12 complete sales months: units (net_quantity), and net sales INR = the units
    x the product's average price of the last 6 months
  - every CUSTOMER that bought in the last 12 complete sales months: net sales INR = half the model, half the
    customer's own average of the last 6 months (big customers buy in jumps; the backtest showed the mix is
    better than either alone)
  - the company TOTAL: the sum of the product forecasts + the usual sales of new / returning products (not sold
    in the 12 months before) and of lines without a product (service charges); units the same way.

The model (scikit-learn HistGradientBoostingRegressor, one model per panel and measure) is MULTIVARIATE and
GLOBAL: it learns from all products (or all customers) together. One training row = one product (or customer),
one month we stand in ("origin") and one month ahead (1..6). What it learns from, as of the origin month:
  - the item's own history: the last 3 months, the 3 / 6 / 12-month average, how much it moves (std of 6),
    in how many of the last 12 months it sold, the same month last year, the growth of the last 3 months
    against the 3 before, how many months it has been selling
  - open orders at the end of the origin month (ordered, not yet invoiced) - orders turn into invoices in
    about 9 days, so this is the strongest early signal
  - how many customers bought the product in the last 3 months (for a customer: how many different products)
  - for a product: its category's units (3-month average); its average price
  - the company's total sales (3-month average and the growth)
  - how far ahead (1..6) and the month of the year of the forecast month (the season)
Point forecast = Poisson loss (sales are never negative and often small); the range of a product / customer starts
from two quantile models (10 % and 90 %).

Backtest (honesty): the model is trained only on the months before the last 6 complete months, forecasts those 6
and is compared with the actuals - and with a simple rule ("each month = the average of the last 6 months").
WAPE % = SUM(|actual - forecast|) / SUM(actual) over all items and months; MAPE % for the company total.
Then the model is trained again on ALL complete months and forecasts the next 6.

The ranges (10-Dec: checked on a ROLLING backtest and calibrated from it; before, the 80 % range was checked once, on
the one 6-month backtest, and the total's width came from those same 6 months):
  - 80 % and 95 % are the TARGET of a range (how often it is meant to hold the actual), never a promise. How often
    the ranges really held past actuals is measured and written to ml_forecast_coverage: hits, values tested, the
    observed coverage %. The coverage of future months is an estimate from that past, never guaranteed.
  - Rolling backtest: for every origin month t from ROLL_START to the month before the newest one, the same model
    with the same settings is trained on the months up to t only and forecasts t+1 .. t+6; each forecast is compared
    with the actual of its month (when that month is in the data).
  - Calibration without looking ahead: the width used for origin t comes only from forecast errors whose month is
    <= t (the error of a forecast made at s for h months ahead is known at s + h). The first WARM_UP origins only
    set widths; the later origins are the TEST - each is judged with the width set before it, so the coverage is
    measured on months that did not set the width that is judged. The real forecast then uses the same steps with
    every error known at the newest month.
  - Products / customers: the distance from the forecast to the 10 % / 90 % quantile is multiplied by a factor =
    the factor that would have held 80 % (95 %) of the earlier actuals (1 = the quantile models as they are; per
    month ahead when MIN_CAL_MONTHS origins are known, else all months ahead together). The 95 % range is the
    same range stretched further - there are no extra quantile models for it.
  - Company total: +/- a % of the forecast per month ahead = the average error of that month ahead in the earlier
    forecasts x a multiplier that would have held 80 % (95 %) of all earlier errors (never under MIN_BAND).
  - Too few tested values (under MIN_TESTED, or under MIN_TESTED_MONTHS different months): hits and tested are
    written, but no percentage. The total has ONE value per month and month ahead - few; the items have many
    item-months, but from few months, and items of one month go up and down together.
  - The point forecast (forecast_units / forecast_inr) is NOT changed by any of this.

Only COMPLETE sales months are used: a month that starts before the first invoice date or ends after the newest
invoice date is left out (Nov 2026 = 21-Oct..20-Nov-2026 is not complete for data to 31-Oct-2026).
"""
import warnings

import numpy as np
import pandas as pd

from .db import MlTable, as_date, money

SCENARIO = "sales_forecast"
HORIZON = 6            # sales months forecast (products, customers and the total)
TEST_MONTHS = 6        # months held back in the backtest
MIN_ORIGIN = 5         # the first origin month (index) used for training: it needs a few months of history
ACTIVE_MONTHS = 12     # an item is forecast when it sold in the last 12 complete sales months
Z80 = 1.2816           # 80 % of a normal distribution lies within +/- 1.28 standard deviations
MIN_BAND = 0.03        # the total's range is never narrower than +/- 3 %
MAX_ITER = 300         # boosting rounds of each model (the tests on tiny made-up data use fewer, to be quick)
# 10-Dec: the ranges are checked on a ROLLING backtest and their width is set from it ("the ranges" below)
ROLL_START = 13        # the first rolling origin month (index): the year-on-year inputs need 12 months before the
                       # origin and one earlier origin to learn from - the model cannot be trained before it
WARM_UP = 6            # the first 6 rolling origins only SET the width of the ranges; the later ones are the test
MIN_CAL_MONTHS = 4     # a width for one month ahead needs the known errors of 4 origins for that month ahead
MIN_TESTED = 20        # fewer tested values: hits and tested are stored but NO percentage ("too few to say")
MIN_TESTED_MONTHS = 6  # ... and the same when they come from fewer than 6 different forecast months
LEVELS = (80, 95)      # the target levels of the two ranges, in %
MODEL_NAME = "Gradient boosting (multivariate, all {what} together)"
TOTAL_MODEL = "Sum of the product forecasts (multivariate gradient boosting) + new products"

TABLE = MlTable("ml_sales_forecast", (
    "Sales forecast (ML): forecast net sales (INR, before GST, like SUM(net_taxable_value)) and units for the next "
    "6 SALES months (21st to 20th) after the newest complete sales month. level 'TOTAL' = the whole company (one row "
    "per month), 'PRODUCT' = one product (units + INR; every product sold in the last 12 complete sales months), "
    "'CUSTOMER' = one customer (INR; every customer that bought in the last 12 complete sales months). "
    "low_* / high_* = the range with an 80 % TARGET, low_*_95 / high_*_95 = the wider range with a 95 % target "
    "(a target, not a guarantee: how often the ranges held past actuals is in ml_forecast_coverage). "
    "One multivariate model (gradient boosting) learns from all products / all "
    "customers together: their own history, open orders, the season and the company's sales. "
    "Made by ml/run_ml.py; the run is in ml_run_log."), [
    ("forecast_id", "INT NOT NULL", "Row key: TOTAL rows first (in month order), then the PRODUCT rows, then the CUSTOMER rows."),
    ("level", "VARCHAR(10) NOT NULL", "'TOTAL' = the whole company; 'PRODUCT' = one product (units and INR); 'CUSTOMER' = one customer (INR only, forecast_units NULL). Always filter on one level: never add TOTAL, PRODUCT and CUSTOMER rows together."),
    ("product_id", "INT", "-> dim_products.product_id on PRODUCT rows; NULL on TOTAL and CUSTOMER rows."),
    ("product_code", "VARCHAR(30)", "SAP item code on PRODUCT rows, e.g. 'FG00123'; NULL otherwise."),
    ("product_description", "VARCHAR(255)", "Product description on PRODUCT rows; NULL otherwise."),
    ("customer_id", "INT", "-> dim_customers.customer_id on CUSTOMER rows; NULL on TOTAL and PRODUCT rows."),
    ("customer_code", "VARCHAR(20)", "SAP customer (BP) code on CUSTOMER rows, e.g. 'C0001'; NULL otherwise."),
    ("customer_name", "VARCHAR(255)", "Customer name on CUSTOMER rows (like dim_customers.customer_name); NULL otherwise."),
    ("sales_month", "VARCHAR(8) NOT NULL", "The forecast sales month, named like dim_calendar.sales_month, e.g. 'Nov 2026' (21-Oct-2026 .. 20-Nov-2026)."),
    ("period_start", "DATE NOT NULL", "First day of that sales month (the 21st of the previous month)."),
    ("period_end", "DATE NOT NULL", "Last day of that sales month (the 20th)."),
    ("horizon_months", "TINYINT", "How far ahead: 1 = the first sales month after the newest complete one, ... 6 = the sixth."),
    ("forecast_units", "DECIMAL(15,1)", "Forecast units (like SUM(net_quantity)) on PRODUCT rows; on the TOTAL row all products' units together; NULL on CUSTOMER rows."),
    ("low_units", "DECIMAL(15,1)", "Low end of the 80 % range of the units (PRODUCT and TOTAL rows). 80 % is the range's target; ml_forecast_coverage has how often it held past actuals."),
    ("high_units", "DECIMAL(15,1)", "High end of the 80 % range of the units (PRODUCT and TOTAL rows)."),
    ("low_units_95", "DECIMAL(15,1)", "Low end of the wider 95 % range of the units (PRODUCT and TOTAL rows); NULL when the past data could not support a 95 % range."),
    ("high_units_95", "DECIMAL(15,1)", "High end of the wider 95 % range of the units (PRODUCT and TOTAL rows); NULL when the past data could not support a 95 % range."),
    ("forecast_inr", "DECIMAL(18,2)", "Forecast net sales in INR, before GST and freight (the model's best guess)."),
    ("low_inr", "DECIMAL(18,2)", "Low end of the 80 % range in INR. 80 % is the target the range low_inr .. high_inr is built for, not a guarantee: how often it held past actuals is in ml_forecast_coverage."),
    ("high_inr", "DECIMAL(18,2)", "High end of the 80 % range in INR (target 80 %, calibrated on earlier backtest errors; see ml_forecast_coverage for how often it held)."),
    ("low_inr_95", "DECIMAL(18,2)", "Low end of the wider 95 % range in INR (target 95 %, not a guarantee; observed coverage in ml_forecast_coverage, interval_pct = 95). NULL when the past data could not support a 95 % range."),
    ("high_inr_95", "DECIMAL(18,2)", "High end of the wider 95 % range in INR. NULL when the past data could not support a 95 % range."),
    ("model_name", "VARCHAR(80)", "Model that made the forecast, e.g. 'Gradient boosting (multivariate, all products together)'."),
    ("mape_pct", "DECIMAL(9,2)", "Backtest error in % when the model forecast the last 6 complete sales months from the months before: on TOTAL rows the MAPE of the company total, on PRODUCT / CUSTOMER rows the WAPE of all products / customers (SUM of the errors / SUM of the actuals). Lower is better."),
    ("train_from_month", "VARCHAR(8)", "First sales month the model was trained on (the oldest COMPLETE sales month of the data), e.g. 'May 2024'. The same on every row."),
    ("train_to_month", "VARCHAR(8)", "Last sales month the model was trained on (the newest COMPLETE sales month), e.g. 'Oct 2026'. The forecast starts with the month after it. The same on every row."),
    ("train_months", "SMALLINT", "How many complete sales months the model was trained on (train_from_month .. train_to_month), e.g. 30. The same on every row."),
    ("data_to", "DATE", "Newest invoice date the model saw. The forecast is 'as of' this date (the last complete sales month ends on or before it)."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this forecast."),
], primary_key=["forecast_id"], indexes=["sales_month", "product_id", "customer_id"])

# 10-Dec: how often the ranges of ml_sales_forecast held the actual in the rolling backtest
COVERAGE_TABLE = MlTable("ml_forecast_coverage", (
    "Sales forecast (ML): how often the forecast RANGES of ml_sales_forecast held the actual sales in a rolling "
    "backtest (the model trained again for each past origin month on the months before it only). One row per level "
    "('TOTAL', 'PRODUCT', 'CUSTOMER'), measure ('INR', 'UNITS'), range (interval_pct 80 or 95 = its TARGET) and "
    "months ahead (horizon_months 1..6; 0 = all together). coverage_pct = hits / tested x 100 = the OBSERVED "
    "coverage of past months - a measured track record, never a guaranteed or exact confidence for a future month; "
    "NULL (enough_data 'N') when too few values were tested. Made by ml/run_ml.py with ml_sales_forecast."), [
    ("coverage_id", "INT NOT NULL", "Row key: 1, 2, 3 ... (TOTAL rows first, then PRODUCT, then CUSTOMER)."),
    ("level", "VARCHAR(10) NOT NULL", "'TOTAL' = the company total, 'PRODUCT' = all products together, 'CUSTOMER' = all customers together (like ml_sales_forecast.level; not one product or customer)."),
    ("measure", "VARCHAR(5) NOT NULL", "'INR' = the INR range (low_inr .. high_inr), 'UNITS' = the units range (low_units .. high_units; TOTAL and PRODUCT only)."),
    ("interval_pct", "TINYINT NOT NULL", "The TARGET of the range that was tested: 80 = low_* .. high_*, 95 = low_*_95 .. high_*_95. The target is what the range is built for, not what it achieved - that is coverage_pct."),
    ("horizon_months", "TINYINT NOT NULL", "Months ahead of the forecasts tested: 1 .. 6; 0 = all months ahead together."),
    ("hits", "INT NOT NULL", "How many tested actuals were inside the range."),
    ("tested", "INT NOT NULL", "How many values were tested: TOTAL = one per forecast month and month ahead (few); PRODUCT / CUSTOMER = item-months (one product or customer in one forecast month - many, but from few months, and items of one month move together)."),
    ("tested_months", "SMALLINT NOT NULL", "How many different forecast months were tested."),
    ("coverage_pct", "DECIMAL(5,1)", "OBSERVED coverage in the backtest = hits / tested x 100, ALREADY a percent. NULL when too few values were tested (enough_data 'N') - then say 'too few months to say', with hits and tested. Never a guaranteed or exact confidence: it says how often the range held PAST actuals."),
    ("enough_data", "CHAR(1) NOT NULL", "'Y' = at least 20 values of at least 6 different forecast months were tested, coverage_pct is given; 'N' = too few to give a percentage."),
    ("calibrated", "CHAR(1) NOT NULL", "'Y' = the width of the tested ranges was set from EARLIER backtest errors (each tested forecast used only errors known before it was made); 'N' = not enough history, the ranges are as the model gave them."),
    ("hits_before", "INT", "On 80 % rows: how many of the same tested actuals were inside the range BEFORE the calibration of 10-Dec (PRODUCT / CUSTOMER: the two quantile models as they are; TOTAL: the old width from one 6-month backtest). NULL on 95 % rows (there was no 95 % range before)."),
    ("coverage_before_pct", "DECIMAL(5,1)", "hits_before / tested x 100, ALREADY a percent; NULL on 95 % rows and when too few values were tested."),
    ("width_factor", "DECIMAL(9,3)", "PRODUCT / CUSTOMER rows with horizon_months 1..6: the factor the calibration applies in the CURRENT forecast to the distance between the forecast and the 10 % / 90 % quantile (1 = unchanged, above 1 = wider). NULL on TOTAL rows and for horizon_months 0."),
    ("band_pct", "DECIMAL(9,2)", "TOTAL rows with horizon_months 1..6: the range of the CURRENT forecast as +/- this % of the forecast. NULL on PRODUCT / CUSTOMER rows and for horizon_months 0."),
    ("tested_from_month", "VARCHAR(8)", "First forecast sales month that was tested, e.g. 'Jan 2026' (named like dim_calendar.sales_month); NULL when nothing was tested."),
    ("tested_to_month", "VARCHAR(8)", "Last forecast sales month that was tested, e.g. 'Oct 2026'; NULL when nothing was tested."),
    ("data_to", "DATE", "Newest invoice date the models saw."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this check."),
], primary_key=["coverage_id"], indexes=["level"])

TABLES = [TABLE, COVERAGE_TABLE]            # run() gives {table: rows}; TABLE is the main one (ml_run_log)


# ------------------------------------------------------------------ the sales months
def sales_month_of(dates, calendar):
    """The sales month columns (sales_month, period_start, period_end) for each date, from dim_calendar."""
    cal = calendar[["full_date", "sales_month", "sales_period_start", "sales_period_end"]].copy()
    cal["full_date"] = pd.to_datetime(cal["full_date"])
    frame = pd.DataFrame({"full_date": pd.to_datetime(dates)})
    return frame.merge(cal, on="full_date", how="left")


def monthly_sales(lines, calendar, data_from, data_to):
    """Net sales per sales month: sales_month, period_start, period_end, net_sales_inr, complete.
    complete = the whole month lies inside the data (first invoice date .. data_to)."""
    months = sales_month_of(lines["invoice_date"], calendar)
    frame = pd.DataFrame({"sales_month": months["sales_month"].values,
                          "period_start": pd.to_datetime(months["sales_period_start"]).values,
                          "period_end": pd.to_datetime(months["sales_period_end"]).values,
                          "net_sales_inr": lines["net_taxable_value"].astype(float).values})
    frame = frame.dropna(subset=["sales_month"])
    out = (frame.groupby(["sales_month", "period_start", "period_end"], as_index=False)["net_sales_inr"].sum()
           .sort_values("period_start").reset_index(drop=True))
    out["complete"] = ((out["period_start"] >= pd.Timestamp(data_from))
                       & (out["period_end"] <= pd.Timestamp(data_to)))
    return out


def training_period(complete):
    """The complete sales months the model is trained on, as the ml_sales_forecast columns:
    {"train_from_month": 'May 2024', "train_to_month": 'Oct 2026', "train_months": 30}."""
    return {"train_from_month": complete["sales_month"].iloc[0], "train_to_month": complete["sales_month"].iloc[-1],
            "train_months": len(complete)}


def trained_on(inputs, data_to, rows):
    """The ml_run_log.trained_on text of this scenario, from its rows, e.g. '30 complete sales months May 2024 -
    Oct 2026 (units and net sales per product and per customer per sales month, open orders)'."""
    if not rows:
        return None
    first = rows[0]
    return (f"{first['train_months']} complete sales months {first['train_from_month']} - "
            f"{first['train_to_month']} (units and net sales per product and per customer per sales month, "
            f"open orders)")


def next_months(calendar, last_period_end, count=HORIZON):
    """The `count` sales months after the one that ends on last_period_end: [(name, start, end), ...]."""
    cal = calendar[["sales_month", "sales_period_start", "sales_period_end"]].drop_duplicates().copy()
    cal["sales_period_start"] = pd.to_datetime(cal["sales_period_start"])
    cal["sales_period_end"] = pd.to_datetime(cal["sales_period_end"])
    later = cal[cal["sales_period_start"] > pd.Timestamp(last_period_end)].sort_values("sales_period_start")
    found = [(r.sales_month, r.sales_period_start, r.sales_period_end) for r in later.head(count).itertuples()]
    start = pd.Timestamp(found[-1][2]) if found else pd.Timestamp(last_period_end)
    while len(found) < count:                # past the calendar's end: make the next months ourselves
        begin = start + pd.Timedelta(days=1)                       # the 21st
        end = (begin + pd.DateOffset(months=1)).replace(day=20)    # the 20th of the next month
        found.append((end.strftime("%b %Y"), begin, end))
        start = end
    return found


# ------------------------------------------------------------------ the panels (item x month)
def month_index(lines, calendar, complete):
    """For each invoice line: the position of its sales month in `complete` (0 = the oldest), -1 = not complete."""
    months = sales_month_of(lines["invoice_date"], calendar)["sales_month"]
    position = {name: i for i, name in enumerate(complete["sales_month"])}
    return months.map(position).fillna(-1).astype(int).to_numpy()


def pivot(keys, months, values, n_months):
    """A dense item x month matrix (rows: sorted item keys) of the summed values."""
    frame = pd.DataFrame({"key": keys, "m": months, "v": values})
    frame = frame[frame["m"] >= 0]
    table = frame.pivot_table(index="key", columns="m", values="v", aggfunc="sum", fill_value=0.0)
    table = table.reindex(columns=range(n_months), fill_value=0.0)
    return table.index.to_numpy(), table.to_numpy(dtype=float)


def distinct_per_month(keys, others, months, ids, n_months):
    """item x month matrix: how many different `others` (customers of a product / products of a customer)."""
    frame = pd.DataFrame({"key": keys, "o": others, "m": months})
    frame = frame[frame["m"] >= 0].drop_duplicates()
    table = frame.groupby(["key", "m"]).size().unstack(fill_value=0)
    table = table.reindex(index=ids, columns=range(n_months), fill_value=0)
    return table.to_numpy(dtype=float)


def open_orders(lines, orders, key, complete, ids, measure):
    """item x month matrix: ordered but not yet invoiced at the end of each complete month.
    = invoice lines whose sales order date is on or before the month end and the invoice after it; for the newest
    month also the orders still 'Open' (ordered on or before its end)."""
    ends = pd.to_datetime(complete["period_end"]).to_numpy()
    so_date = pd.to_datetime(lines["so_date"]).to_numpy()
    inv_date = pd.to_datetime(lines["invoice_date"]).to_numpy()
    values = lines[measure].astype(float).to_numpy()
    keys = lines[key].to_numpy()
    position = {k: i for i, k in enumerate(ids)}
    rows = np.array([position.get(k, -1) for k in keys])
    out = np.zeros((len(ids), len(ends)))
    has_so = ~pd.isna(so_date)
    for m, end in enumerate(ends):
        pick = has_so & (so_date <= end) & (inv_date > end) & (rows >= 0)
        np.add.at(out[:, m], rows[pick], values[pick])
    if orders is not None and len(orders) and "status" in orders:
        order_measure = "quantity" if measure == "net_quantity" else "total_amount"
        if order_measure in orders:
            still_open = orders[(orders["status"] == "Open")
                                & (pd.to_datetime(orders["order_date"]) <= pd.Timestamp(ends[-1]))]
            o_rows = np.array([position.get(k, -1) for k in still_open[key].to_numpy()], dtype=int)
            o_values = still_open[order_measure].astype(float).fillna(0).to_numpy()
            keep = o_rows >= 0
            np.add.at(out[:, -1], o_rows[keep], o_values[keep])
    return np.clip(out, 0, None)


def _mean(block):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.nanmean(block, axis=1) if block.shape[1] else np.full(block.shape[0], np.nan)


def features(panel, t, h):
    """The feature matrix of all items for origin month t and h months ahead (NaN = not known yet)."""
    y, other = panel["y"], panel.get("other")
    n = y.shape[0]
    nan = np.full(n, np.nan)
    lag = lambda a, k: a[:, t - k] if t - k >= 0 else nan                     # noqa: E731
    window = lambda a, k: a[:, max(0, t - k + 1): t + 1]                       # noqa: E731
    last12 = window(y, 12)
    recent, before = window(y, 3).sum(axis=1), y[:, max(0, t - 5): max(0, t - 2)].sum(axis=1)
    growth = np.where(before > 0, recent / np.where(before > 0, before, 1), np.nan)   # last 3 months vs the 3 before
    first_sale = panel["first"]
    cols = [
        lag(y, 0), lag(y, 1), lag(y, 2),
        _mean(window(y, 3)), _mean(window(y, 6)), _mean(last12), np.std(window(y, 6), axis=1),
        (last12 > 0).sum(axis=1),
        y[:, t + h - 12] if t + h - 12 >= 0 else nan,                          # the same month last year
        growth,
        np.where(first_sale <= t, t - first_sale, -1),                          # months it has been selling
        panel["orders"][:, t],
        _mean(window(panel["breadth"], 3)),
        np.full(n, panel["company"][max(0, t - 2): t + 1].mean()),
        np.full(n, panel["company"][t] / panel["company"][t - 12] if t >= 12 and panel["company"][t - 12] else np.nan),
        np.full(n, h), np.full(n, panel["month_of_year"][t + h] if t + h < len(panel["month_of_year"])
                                else (panel["month_of_year"][t] + h - 1) % 12 + 1),
    ]
    if other is not None:                                                     # the other measure (INR / units)
        cols += [_mean(window(other, 3)), _mean(window(other, 6))]
    if "group" in panel:                                                      # the product's category, 3 months
        cols.append(_mean(window(panel["group"], 3)))
    return np.column_stack(cols)


def active(y, t, months=ACTIVE_MONTHS):
    """Items that sold something in the `months` months up to t (the ones that are forecast)."""
    return y[:, max(0, t - months + 1): t + 1].sum(axis=1) != 0


def training_rows(panel, last_target):
    """(X, target) for every origin t >= MIN_ORIGIN and h = 1..HORIZON with t + h <= last_target."""
    xs, ys = [], []
    for t in range(MIN_ORIGIN, last_target):
        keep = active(panel["y"], t)
        for h in range(1, HORIZON + 1):
            if t + h > last_target:
                break
            xs.append(features(panel, t, h)[keep])
            ys.append(np.clip(panel["y"][keep, t + h], 0, None))
    return np.vstack(xs), np.concatenate(ys)


def fit(X, y):
    """The point model (Poisson) and the 10 % / 90 % quantile models."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    common = {"max_iter": MAX_ITER, "learning_rate": 0.05, "max_leaf_nodes": 31, "min_samples_leaf": 40,
              "random_state": 0}
    point = HistGradientBoostingRegressor(loss="poisson", **common).fit(X, y)
    low = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **common).fit(X, y)
    high = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **common).fit(X, y)
    return point, low, high


def predict(models, panel, t):
    """item x HORIZON arrays (forecast, low, high) from origin t (low <= forecast <= high, never below 0)."""
    point, low, high = models
    out = [np.zeros((panel["y"].shape[0], HORIZON)) for _ in range(3)]
    for h in range(1, HORIZON + 1):
        X = features(panel, t, h)
        f = np.clip(point.predict(X), 0, None)
        lo, hi = np.clip(low.predict(X), 0, None), np.clip(high.predict(X), 0, None)
        out[0][:, h - 1], out[1][:, h - 1], out[2][:, h - 1] = f, np.minimum(lo, f), np.maximum(hi, f)
    return out


def wape(actual, predicted):
    """Weighted absolute percentage error in %: SUM(|actual - forecast|) / SUM(actual)."""
    actual, predicted = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    total = np.abs(actual).sum()
    return float(np.abs(actual - predicted).sum() / total * 100) if total else float("nan")


def mape(actual, predicted):
    """Mean absolute percentage error in % (months with actual 0 are skipped)."""
    actual, predicted = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    keep = actual != 0
    if not keep.any():
        return float("nan")
    return float(np.mean(np.abs((actual[keep] - predicted[keep]) / actual[keep])) * 100)


def baseline(y, t):
    """The simple rule the model must beat: every month ahead = the item's average of the last 6 months."""
    return np.repeat(np.clip(y[:, max(0, t - 5): t + 1].mean(axis=1), 0, None)[:, None], HORIZON, axis=1)


def newcomers(y, company, t):
    """What the forecast items do not cover: the sales of items that had not sold in the 12 months before
    (new / returning customers or products) + unknown ones = company - SUM(items active before), per month."""
    out = np.zeros(len(company))
    for m in range(len(company)):
        known = active(y, m - 1) if m >= 1 else np.zeros(y.shape[0], dtype=bool)
        out[m] = company[m] - y[known, m].sum()
    return out


def unit_price(units, inr, t):
    """Each product's average price per unit (INR / unit) of the last 6 months up to t; the last 12 months or all
    months before t when it sold nothing in them; 0 when it never sold a unit."""
    price = np.zeros(units.shape[0])
    for months in (t + 1, 12, 6):                      # the shorter window wins when it has units
        u, v = units[:, max(0, t - months + 1): t + 1].sum(axis=1), inr[:, max(0, t - months + 1): t + 1].sum(axis=1)
        price = np.where(u > 0, v / np.where(u > 0, u, 1), price)
    return np.clip(price, 0, None)


def blend(forecast, panel, t):
    """The customer forecast: half the model, half the customer's own average of the last 6 months (the backtest
    showed it is better than either alone for the big customers, whose buying jumps from month to month)."""
    f, lo, hi = forecast
    point = (f + baseline(panel["y"], t)) / 2
    return point, np.minimum(lo, point), np.maximum(hi, point)


def item_checks(actual, forecast, low, high, base, top=50):
    """Backtest numbers of one panel (actual / forecast: items x months)."""
    a6, f6, b6 = actual.sum(axis=1), forecast.sum(axis=1), base.sum(axis=1)
    biggest = np.argsort(-a6)[:top]
    return {"wape": round(wape(actual, forecast), 2), "baseline_wape": round(wape(actual, base), 2),
            "wape_6m": round(wape(a6, f6), 2), "baseline_wape_6m": round(wape(a6, b6), 2),
            "wape_6m_top": round(wape(a6[biggest], f6[biggest]), 2),
            "baseline_wape_6m_top": round(wape(a6[biggest], b6[biggest]), 2)}     # 10-Dec: the one-backtest "range hit %" went - the ranges are checked by range_coverage() below


def forecast_all(product_units, customer, company, company_units, t):
    """Train on the months up to t, forecast t+1 .. t+HORIZON for every active product and customer and the total.
    Returns a dict of arrays (items x HORIZON; totals: HORIZON)."""
    units, inr = product_units["y"], product_units["other"]
    p_keep, c_keep = active(units, t), active(customer["y"], t)
    fu, lu, hu = predict(fit(*training_rows(product_units, t)), product_units, t)
    price = unit_price(units, inr, t)[:, None]
    fi, li, hi = fu * price, lu * price, hu * price                   # INR = units x the product's recent price
    fc, lc, hc = blend(predict(fit(*training_rows(customer, t)), customer, t), customer, t)
    new_inr = newcomers(inr, company, t)[max(0, t - 5): t + 1].mean()
    new_units = newcomers(units, company_units, t)[max(0, t - 5): t + 1].mean()
    return {"p_keep": p_keep, "c_keep": c_keep, "units": (fu, lu, hu), "inr": (fi, li, hi), "customer": (fc, lc, hc),
            "total_inr": fi[p_keep].sum(axis=0) + new_inr, "total_units": fu[p_keep].sum(axis=0) + new_units}


def old_band(actual, predicted):
    """The total's band before 10-Dec: the RMS of the relative errors of ONE 6-month backtest (at least MIN_BAND).
    Kept as the "before calibration" range of the total (range_scores) and for a history too short to calibrate."""
    errors = (np.asarray(actual, dtype=float) - predicted) / np.asarray(actual, dtype=float)
    return max(float(np.sqrt(np.mean(errors ** 2))), MIN_BAND)


def further(h):
    """The old band's rule: 10 % wider for each month further ahead."""
    return 1 + 0.1 * (h - 1)


def backtest(product_units, customer, company, company_units, n_months, got=None):
    """Forecast the last TEST_MONTHS complete months from the month before them and compare with the actuals and
    with the simple rule. Returns the checks and the totals' error bands. got = that forecast when the rolling
    backtest made it already (10-Dec: it is one of the rolling origins, so it is not trained twice)."""
    t = n_months - TEST_MONTHS - 1
    got = got or forecast_all(product_units, customer, company, company_units, t)
    months = slice(t + 1, t + 1 + HORIZON)
    checks = {}
    for name, y, (f, lo, hi), keep in (("product units", product_units["y"], got["units"], got["p_keep"]),
                                       ("product INR", product_units["other"], got["inr"], got["p_keep"]),
                                       ("customer INR", customer["y"], got["customer"], got["c_keep"])):
        checks[name] = item_checks(np.clip(y[keep, months], 0, None), f[keep], lo[keep], hi[keep],
                                   baseline(y, t)[keep])
    totals = {}
    for name, actual, predicted in (("INR", company[months], got["total_inr"]),
                                    ("units", company_units[months], got["total_units"])):
        history = company if name == "INR" else company_units
        rule = np.repeat(history[t - 5: t + 1].mean(), HORIZON)
        totals[name] = {"mape": round(mape(actual, predicted), 2), "baseline_mape": round(mape(actual, rule), 2),
                        "band": old_band(actual, predicted)}
    return checks, totals


# ------------------------------------------------------------------ the ranges: rolling backtest + calibration (10-Dec)
# name in the summary, level, measure, the key of forecast_all's result, is it the company total
RANGE_SETS = (("company total INR", "TOTAL", "INR", "total_inr", True),
              ("company total units", "TOTAL", "UNITS", "total_units", True),
              ("product units", "PRODUCT", "UNITS", "units", False),
              ("product INR", "PRODUCT", "INR", "inr", False),
              ("customer INR", "CUSTOMER", "INR", "customer", False))


def rolling_forecasts(product_units, customer, company, company_units, n_months):
    """The rolling backtest: {origin month t: forecast_all(... t)} for t = ROLL_START .. n_months - 2. Each one is
    the production model with the production settings, trained on the months up to t only (forecast_all reads no
    month after t), so its forecasts of t+1 .. t+6 can be compared with what really happened."""
    return {t: forecast_all(product_units, customer, company, company_units, t)
            for t in range(ROLL_START, n_months - 1)}


def needed_factor(actual, forecast, low, high):
    """How far the range would have had to reach to just hold the actual, as a factor of the distance between the
    forecast and its low (actual below the forecast) or high end (above): 0 = the actual was the forecast, up to 1 =
    inside the range, 2 = twice as far as the range went. inf = that side of the range had no width at all."""
    actual, forecast = np.asarray(actual, dtype=float), np.asarray(forecast, dtype=float)
    gap = np.abs(actual - forecast)
    side = np.where(actual < forecast, forecast - low, high - forecast)
    return np.where(gap == 0, 0.0, np.where(side > 0, gap / np.where(side > 0, side, 1), np.inf))


def stretch(forecast, low, high, factor):
    """The range with its two distances from the forecast multiplied by the factor (never below 0)."""
    return np.clip(forecast - factor * (forecast - low), 0, None), forecast + factor * (high - forecast)


def range_scores(rolled, product_units, customer, company, company_units, n_months):
    """What the rolling forecasts say about the ranges, for every origin s and month ahead h whose actual is in the
    data (s + h <= the newest month). Two dicts {set name: {(s, h): array}}:
    - scores: PRODUCT / CUSTOMER sets: needed_factor() of every item forecast at s (against the quantile models'
      range); the totals: one value, the error as a part of the forecast |actual - forecast| / forecast
    - before: True / False per value - did the range BEFORE calibration hold the actual (items: the quantile models'
      range; the total: the old band from the one 6-month backtest that ends at s, when the rolling has it)."""
    actuals = {"units": product_units["y"], "inr": product_units["other"], "customer": customer["y"],
               "total_inr": company, "total_units": company_units}
    scores, before = {s[0]: {} for s in RANGE_SETS}, {s[0]: {} for s in RANGE_SETS}
    for s, got in rolled.items():
        earlier = rolled.get(s - TEST_MONTHS)             # the 6-month backtest whose last month is s
        for h in range(1, min(HORIZON, n_months - 1 - s) + 1):
            for name, level, _, key, is_total in RANGE_SETS:
                if is_total:
                    actual, predicted = actuals[key][s + h], got[key][h - 1]
                    scores[name][(s, h)] = np.array([abs(actual - predicted) / predicted if predicted > 0 else np.inf])
                    if earlier is not None:
                        band = Z80 * further(h) * old_band(actuals[key][s - TEST_MONTHS + 1: s + 1], earlier[key])
                        before[name][(s, h)] = np.array([max(0.0, predicted * (1 - band)) <= actual
                                                         <= predicted * (1 + band)])
                else:
                    keep = got["c_keep"] if level == "CUSTOMER" else got["p_keep"]
                    f, lo, hi = (part[keep, h - 1] for part in got[key])
                    scores[name][(s, h)] = needed_factor(np.clip(actuals[key][keep, s + h], 0, None), f, lo, hi)
                    before[name][(s, h)] = scores[name][(s, h)] <= 1
    return scores, before


def held_share(scores, pct):
    """The smallest value that held pct % of the scores, counted the careful way for a small sample: the
    ceil((m + 1) x pct / 100)-th smallest of the m scores. None when m is too small for that (95 % needs 19
    scores, 80 % needs 4) or when that score is inf."""
    scores = np.sort(np.asarray(scores, dtype=float))
    rank = int(np.ceil((len(scores) + 1) * pct / 100))
    if not len(scores) or rank > len(scores) or not np.isfinite(scores[rank - 1]):
        return None
    return float(scores[rank - 1])


def calibrate(scores, t, is_total):
    """The width of the ranges of a forecast made at month t, from the errors KNOWN at t only: the scores of the
    forecasts made at s for h months ahead with s + h <= t (a later one is never read). {pct: {h: width or None}}.
    - items: width = the factor for stretch() that held pct % of the known scores of that month ahead (when
      MIN_CAL_MONTHS origins are known for it; else of all months ahead together).
    - total: width = +/- part of the forecast = the average known error of that month ahead (MIN_CAL_MONTHS origins
      needed) x the multiplier that held pct % of all known errors, each divided by its month ahead's average;
      never under MIN_BAND.
    None = not enough known errors (then the range is not calibrated and not tested). 95 % is never under 80 %."""
    known = {key: value for key, value in scores.items() if key[0] + key[1] <= t}
    per_h = {h: [value for (s, hh), value in known.items() if hh == h] for h in range(1, HORIZON + 1)}
    per_h = {h: np.concatenate(values) for h, values in per_h.items() if len(values) >= MIN_CAL_MONTHS}
    out = {pct: {h: None for h in range(1, HORIZON + 1)} for pct in LEVELS}
    if is_total:
        usual = {h: float(values.mean()) for h, values in per_h.items() if values.mean() > 0}
        relative = np.concatenate([per_h[h] / usual[h] for h in usual]) if usual else np.array([])
        for pct in LEVELS:
            multiplier = held_share(relative, pct)
            for h in usual:
                out[pct][h] = None if multiplier is None else max(multiplier * usual[h], MIN_BAND)
    else:
        enough = len({s for s, _ in known}) >= MIN_CAL_MONTHS
        together = np.concatenate(list(known.values())) if enough else np.array([])
        for pct in LEVELS:
            for h in out[pct]:
                own = held_share(per_h[h], pct) if h in per_h else None
                out[pct][h] = own if own is not None else held_share(together, pct)
    for h in out[80]:                                     # the 95 % range needs the 80 % one and is never narrower
        if out[80][h] is None or out[95][h] is None:
            out[95][h] = None
        else:
            out[95][h] = max(out[95][h], out[80][h])
    return out


def range_coverage(scores, before, n_months):
    """The test of the ranges: every rolling origin t after the WARM_UP ones gets its widths from calibrate(.., t) -
    the errors known at t - and its forecasts of t+1 .. t+6 are checked against the actuals. So no tested month
    helped to set the width it is judged with. {(set name, pct, h): cell}, h = 0 for all months ahead together;
    cell = {"hits", "tested", "months" (the forecast months tested), "hits_before" (the range before calibration on
    the same values; None when it was not there for all of them)}."""
    cells = {(s[0], pct, h): {"hits": 0, "tested": 0, "months": set(), "hits_before": 0}
             for s in RANGE_SETS for pct in LEVELS for h in range(HORIZON + 1)}
    for name, _, _, _, is_total in RANGE_SETS:
        for t in range(ROLL_START + WARM_UP, n_months - 1):
            widths = calibrate(scores[name], t, is_total)
            for h in range(1, min(HORIZON, n_months - 1 - t) + 1):
                for pct in LEVELS:
                    if widths[pct][h] is None:
                        continue
                    for cell in (cells[(name, pct, 0)], cells[(name, pct, h)]):
                        cell["hits"] += int((scores[name][(t, h)] <= widths[pct][h]).sum())
                        if (t, h) not in before[name]:
                            cell["hits_before"] = None
                        elif cell["hits_before"] is not None:
                            cell["hits_before"] += int(before[name][(t, h)].sum())
                        cell["tested"] += len(scores[name][(t, h)])
                        cell["months"].add(t + h)
    return cells


def rolling_csv(rolled, company, company_units, month_names):
    """The company total's rolling backtest for ml_inputdata/ (what the total's range is calibrated and tested
    on): one row per measure, origin month and month ahead - forecast, actual, the error in % of the forecast,
    and test_origin 'Y' (an origin of the test: its forecast is tested when a width could be set for that month
    ahead) / 'N' (a warm-up origin: its errors only set widths)."""
    rows = []
    for measure, history, key in (("INR", company, "total_inr"), ("UNITS", company_units, "total_units")):
        for s, got in rolled.items():
            for h in range(1, min(HORIZON, len(history) - 1 - s) + 1):
                actual, predicted = float(history[s + h]), float(got[key][h - 1])
                rows.append({"measure": measure, "origin_month": month_names[s],
                             "forecast_month": month_names[s + h], "months_ahead": h,
                             "forecast": round(predicted, 2), "actual": round(actual, 2),
                             "error_pct": round((actual - predicted) / predicted * 100, 2) if predicted else None,
                             "test_origin": "Y" if s >= ROLL_START + WARM_UP else "N"})
    return pd.DataFrame(rows, columns=["measure", "origin_month", "forecast_month", "months_ahead", "forecast",
                                       "actual", "error_pct", "test_origin"])


def observed_pct(hits, cell):
    """hits / tested as a %, or None when too few values (or too few months) were tested to say a percentage.
    A tenth of a percent is given only from 1,000 tested values on."""
    if hits is None or cell["tested"] < MIN_TESTED or len(cell["months"]) < MIN_TESTED_MONTHS:
        return None
    return round(hits / cell["tested"] * 100, 1 if cell["tested"] >= 1000 else 0)


def coverage_rows(cells, final, month_names, data_to, run_at):
    """The ml_forecast_coverage rows from the tested cells and the widths of the real forecast (final)."""
    rows = []
    for name, level, measure, _, is_total in RANGE_SETS:
        for pct in LEVELS:
            for h in range(HORIZON + 1):
                cell = cells[(name, pct, h)]
                months = sorted(cell["months"])
                share = observed_pct(cell["hits"], cell)
                width = final[name][pct].get(h)
                rows.append({
                    "coverage_id": len(rows) + 1, "level": level, "measure": measure, "interval_pct": pct,
                    "horizon_months": h, "hits": cell["hits"], "tested": cell["tested"],
                    "tested_months": len(months), "coverage_pct": share,
                    "enough_data": "Y" if share is not None else "N",
                    "calibrated": "Y" if cell["tested"] else "N",
                    "hits_before": cell["hits_before"] if pct == 80 and cell["tested"] else None,
                    "coverage_before_pct": observed_pct(cell["hits_before"], cell) if pct == 80 else None,
                    "width_factor": None if is_total or width is None else round(width, 3),
                    "band_pct": round(width * 100, 2) if is_total and width is not None else None,
                    "tested_from_month": month_names[months[0]] if months else None,
                    "tested_to_month": month_names[months[-1]] if months else None,
                    "data_to": data_to, "run_at": run_at})
    return rows


def said(hits, cell, what=""):
    """One cell in words: '1,234 of 1,500 item-months = 82.3 %' or '4 of 5 (too few to say a %)' or 'not tested'."""
    if not cell["tested"]:
        return "not tested"
    if hits is None:
        return "not known"
    share = observed_pct(hits, cell)
    return (f"{hits:,} of {cell['tested']:,}{what} "
            + (f"= {share:g} %" if share is not None else "(too few to say a %)"))


def coverage_summary(cells, final, month_names):
    """The lines of run()'s summary about the ranges (printed and logged)."""
    lines = []
    for name, _, _, _, is_total in RANGE_SETS:
        all80, all95 = cells[(name, 80, 0)], cells[(name, 95, 0)]
        months = sorted(all80["months"])
        if not months:
            lines.append(f"ranges {name}: not enough history for the rolling test - not calibrated, no 95 % range")
            continue
        what = " monthly values" if is_total else " item-months"
        lines.append(
            f"ranges {name}: the 80 % range (target) held the actual in {said(all80['hits'], all80, what)} "
            f"(before calibration {said(all80['hits_before'], all80)}), the 95 % range (target) in "
            f"{said(all95['hits'], all95, what)}; forecast months tested {month_names[months[0]]} .. "
            f"{month_names[months[-1]]} ({len(months)} months)")
        lines.append(f"ranges {name} by months ahead, 80 %: " + "; ".join(
            f"{h}: {said(cells[(name, 80, h)]['hits'], cells[(name, 80, h)])}" for h in range(1, HORIZON + 1)))
        lines.append(f"ranges {name} by months ahead, 95 %: " + "; ".join(
            f"{h}: {said(cells[(name, 95, h)]['hits'], cells[(name, 95, h)])}" for h in range(1, HORIZON + 1)))
        shown = (lambda w: "none" if w is None else f"+/- {w * 100:.1f} %") if is_total else (
            lambda w: "none" if w is None else f"x {w:.2f}")
        lines.append(f"ranges {name} width of the forecast now, months ahead 1..6: 80 %: "
                     + ", ".join(shown(final[name][80][h]) for h in range(1, HORIZON + 1)) + "; 95 %: "
                     + ", ".join(shown(final[name][95][h]) for h in range(1, HORIZON + 1)))
    return lines


def units_value(value):
    """Units rounded to 1 decimal; None for a range that is not there (NaN)."""
    return None if value is None or np.isnan(value) else round(float(value), 1)


# ------------------------------------------------------------------ the scenario
def build_panels(inputs, complete):
    """The product panel (y = units, other = INR) and the customer panel (y = INR); and the company's units."""
    lines, calendar, products = inputs["lines"], inputs["calendar"], inputs["products"]
    orders = inputs.get("orders")
    n = len(complete)
    m = month_index(lines, calendar, complete)
    month_of_year = pd.to_datetime(complete["period_end"]).dt.month.to_numpy()
    company = complete["net_sales_inr"].to_numpy(dtype=float)
    for_products = lines[lines["product_id"] != -1]
    pm = m[(lines["product_id"] != -1).to_numpy()]
    ids, units = pivot(for_products["product_id"], pm, for_products["net_quantity"].astype(float), n)
    inr_ids, inr = pivot(for_products["product_id"], pm, for_products["net_taxable_value"].astype(float), n)
    inr = pd.DataFrame(inr, index=inr_ids).reindex(ids, fill_value=0.0).to_numpy()
    category = products.set_index("product_id").reindex(ids).get("product_category")
    category = (category.fillna("(none)") if category is not None else pd.Series("(none)", index=ids)).to_numpy()
    product_units = {"month_of_year": month_of_year, "company": company, "ids": ids, "y": units, "other": inr,
                     "first": np.argmax(units != 0, axis=1),
                     "breadth": distinct_per_month(for_products["product_id"], for_products["customer_id"], pm, ids, n),
                     "group": pd.DataFrame(units, index=category).groupby(level=0).transform("sum").to_numpy(),
                     "orders": open_orders(lines, orders, "product_id", complete, ids, "net_quantity")}
    for_customers = lines[lines["customer_id"] != -1]
    cm = m[(lines["customer_id"] != -1).to_numpy()]
    c_ids, c_inr = pivot(for_customers["customer_id"], cm, for_customers["net_taxable_value"].astype(float), n)
    customer = {"month_of_year": month_of_year, "company": company, "ids": c_ids, "y": c_inr,
                "first": np.argmax(c_inr != 0, axis=1),
                "breadth": distinct_per_month(for_customers["customer_id"], for_customers["product_id"], cm, c_ids, n),
                "orders": open_orders(lines, orders, "customer_id", complete, c_ids, "net_taxable_value")}
    company_units = units.sum(axis=0)
    return product_units, customer, company_units


def run(inputs, data_to, run_at, save_csv):
    """Build the panels, backtest (10-Dec: rolling), train on everything, forecast; return ({table: rows}, metric,
    summary lines) - ml_sales_forecast and ml_forecast_coverage."""
    lines, calendar, products, customers = (inputs["lines"], inputs["calendar"], inputs["products"],
                                             inputs["customers"])
    months = monthly_sales(lines, calendar, inputs["data_from"], data_to)
    complete = months[months["complete"]].reset_index(drop=True)
    n = len(complete)
    if n < ROLL_START + TEST_MONTHS + 1:       # 10-Dec: the 6-month backtest starts at a month the model can train on
        raise ValueError(f"The sales forecast needs at least {ROLL_START + TEST_MONTHS + 1} complete sales months.")
    product_units, customer, company_units = build_panels(inputs, complete)
    company = complete["net_sales_inr"].to_numpy(dtype=float)
    future = next_months(calendar, complete["period_end"].iloc[-1])
    last = n - 1

    months_csv = months.copy()
    months_csv["used_for_training"] = months_csv["complete"]
    save_csv(months_csv, "forecast_monthly_sales.csv")

    # 1. the honesty check. 10-Dec: a ROLLING backtest (one forecast per past origin month); the 6-month backtest
    #    of before is one of its origins
    rolled = rolling_forecasts(product_units, customer, company, company_units, n)
    checks, totals = backtest(product_units, customer, company, company_units, n, rolled.get(n - TEST_MONTHS - 1))
    scores, before = range_scores(rolled, product_units, customer, company, company_units, n)
    cells = range_coverage(scores, before, n)              # the test: every origin judged with widths set before it
    # the widths of the real forecast: the same steps with every error known at the newest month
    final = {s[0]: calibrate(scores[s[0]], last, s[4]) for s in RANGE_SETS}
    got = forecast_all(product_units, customer, company, company_units, last)          # 2. all months -> the future

    def item_ranges(name, key):
        """The 80 % and 95 % ranges of an item set (items x HORIZON arrays; the forecast itself is not touched).
        Not calibrated (history too short): the quantile models' range as it is, no 95 % range."""
        f, lo, hi = got[key]
        r80, r95 = [lo.copy(), hi.copy()], [np.full(f.shape, np.nan), np.full(f.shape, np.nan)]
        for h in range(1, HORIZON + 1):
            column = (f[:, h - 1], lo[:, h - 1], hi[:, h - 1])
            if final[name][80][h] is not None:
                r80[0][:, h - 1], r80[1][:, h - 1] = stretch(*column, final[name][80][h])
            if final[name][95][h] is not None:
                r95[0][:, h - 1], r95[1][:, h - 1] = stretch(*column, final[name][95][h])
        return r80, r95

    def total_range(name, value, h, pct, decimals):
        """(low, high) of the total's range, or (None, None) for a 95 % range that cannot be supported. Not
        calibrated (history too short): the 80 % band of before 10-Dec, from the one 6-month backtest."""
        band = final[name][pct][h]
        if band is None and pct == 80:
            band = Z80 * further(h) * totals["INR" if name.endswith("INR") else "units"]["band"]
        if band is None:
            return None, None
        return round(float(max(0.0, value * (1 - band))), decimals), round(float(value * (1 + band)), decimals)

    rows = []
    for h, (name, start, end) in enumerate(future, start=1):
        v, u = got["total_inr"][h - 1], got["total_units"][h - 1]
        (low_inr, high_inr), (low_inr_95, high_inr_95) = (total_range("company total INR", v, h, pct, 2)
                                                          for pct in LEVELS)
        (low_units, high_units), (low_units_95, high_units_95) = (total_range("company total units", u, h, pct, 1)
                                                                  for pct in LEVELS)
        rows.append({"level": "TOTAL", "sales_month": name, "period_start": as_date(start),
                     "period_end": as_date(end), "horizon_months": h,
                     "forecast_units": round(float(u), 1), "low_units": low_units, "high_units": high_units,
                     "low_units_95": low_units_95, "high_units_95": high_units_95,
                     "forecast_inr": money(v), "low_inr": low_inr, "high_inr": high_inr,
                     "low_inr_95": low_inr_95, "high_inr_95": high_inr_95,
                     "model_name": TOTAL_MODEL, "mape_pct": totals["INR"]["mape"]})

    names = products.set_index("product_id")
    fu, fi = got["units"][0], got["inr"][0]
    (lu, hu), (lu95, hu95) = item_ranges("product units", "units")
    (li, hi), (li95, hi95) = item_ranges("product INR", "inr")
    for i in np.flatnonzero(got["p_keep"]):
        pid = product_units["ids"][i]
        for h, (name, start, end) in enumerate(future, start=1):
            rows.append({"level": "PRODUCT", "product_id": int(pid), "product_code": names["product_code"].get(pid),
                         "product_description": names["product_description"].get(pid), "sales_month": name,
                         "period_start": as_date(start), "period_end": as_date(end), "horizon_months": h,
                         "forecast_units": round(float(fu[i, h - 1]), 1), "low_units": round(float(lu[i, h - 1]), 1),
                         "high_units": round(float(hu[i, h - 1]), 1),
                         "low_units_95": units_value(lu95[i, h - 1]), "high_units_95": units_value(hu95[i, h - 1]),
                         "forecast_inr": money(fi[i, h - 1]),
                         "low_inr": money(li[i, h - 1]), "high_inr": money(hi[i, h - 1]),
                         "low_inr_95": money(li95[i, h - 1]), "high_inr_95": money(hi95[i, h - 1]),
                         "model_name": MODEL_NAME.format(what="products"),
                         "mape_pct": checks["product units"]["wape_6m"]})

    c_names = customers.set_index("customer_id")
    fc = got["customer"][0]
    (lc, hc), (lc95, hc95) = item_ranges("customer INR", "customer")
    for i in np.flatnonzero(got["c_keep"]):
        cid = customer["ids"][i]
        for h, (name, start, end) in enumerate(future, start=1):
            rows.append({"level": "CUSTOMER", "customer_id": int(cid),
                         "customer_code": c_names["customer_code"].get(cid),
                         "customer_name": c_names["customer_name"].get(cid), "sales_month": name,
                         "period_start": as_date(start), "period_end": as_date(end), "horizon_months": h,
                         "forecast_inr": money(fc[i, h - 1]), "low_inr": money(lc[i, h - 1]),
                         "high_inr": money(hc[i, h - 1]), "low_inr_95": money(lc95[i, h - 1]),
                         "high_inr_95": money(hc95[i, h - 1]), "model_name": MODEL_NAME.format(what="customers"),
                         "mape_pct": checks["customer INR"]["wape_6m"]})

    trained = training_period(complete)
    for i, row in enumerate(rows, start=1):
        row.update({"forecast_id": i, **trained, "data_to": data_to, "run_at": run_at})
    month_names = list(complete["sales_month"])
    coverage = coverage_rows(cells, final, month_names, data_to, run_at)
    save_csv(rolling_csv(rolled, company, company_units, month_names), "forecast_rolling_backtest.csv")

    # the training data (input) of the products, for ml_inputdata/
    frame = pd.DataFrame(product_units["y"], index=product_units["ids"], columns=list(complete["sales_month"]))
    long = frame.reset_index().melt(id_vars="index", var_name="sales_month", value_name="units")
    long = long.rename(columns={"index": "product_id"})
    long = long[long["units"] != 0]
    long["product_code"] = long["product_id"].map(names["product_code"])
    save_csv(long[["product_id", "product_code", "sales_month", "units"]], "forecast_product_monthly_units.csv")

    summary = [f"trained on {trained['train_months']} complete sales months "
               f"({trained['train_from_month']} .. {trained['train_to_month']}); forecast {HORIZON} months "
               f"({future[0][0]} .. {future[-1][0]})",
               f"forecast for {int(got['p_keep'].sum())} products and {int(got['c_keep'].sum())} customers "
               f"(sold / bought in the last {ACTIVE_MONTHS} complete months)",
               "backtest = the last 6 complete months forecast from the months before; 'rule' = the simple rule "
               "'every month = the average of the last 6 months'"]
    for name, c in checks.items():
        summary.append(f"backtest {name}: 6-month total per item WAPE {c['wape_6m']} % (rule {c['baseline_wape_6m']} %)"
                       f", the 50 biggest {c['wape_6m_top']} % (rule {c['baseline_wape_6m_top']} %), month by month "
                       f"{c['wape']} % (rule {c['baseline_wape']} %)")
    for name, c in totals.items():
        summary.append(f"backtest company total {name}: MAPE {c['mape']} % (rule {c['baseline_mape']} %)")
    # 10-Dec: how often the ranges held the actual - measured, not promised (in place of "80 % range held the
    # actual X % of the months" of the one backtest)
    tested = [t for t in rolled if t >= ROLL_START + WARM_UP]
    if tested:
        summary.append(
            f"ranges: rolling backtest of {len(rolled)} origin months ({month_names[min(rolled)]} .. "
            f"{month_names[max(rolled)]}), each trained on the months up to it only; the first {WARM_UP} only set "
            f"the widths, the forecasts made at {month_names[tested[0]]} .. {month_names[tested[-1]]} are the test, "
            f"each with the width from the errors known before it. 80 % / 95 % = the target of a range; the "
            f"numbers below = how often it held PAST actuals (no guarantee for a future month)")
    summary.extend(coverage_summary(cells, final, month_names))
    for row in rows[:HORIZON]:
        wide = (f"; 95 %: {row['low_inr_95']:,.0f} .. {row['high_inr_95']:,.0f}"
                if row["low_inr_95"] is not None else "")
        summary.append(f"{row['sales_month']}: {row['forecast_inr']:,.0f} INR (80 %: {row['low_inr']:,.0f} .. "
                       f"{row['high_inr']:,.0f}{wide}), {row['forecast_units']:,.0f} units")
    return ({TABLE: rows, COVERAGE_TABLE: coverage},
            ("backtest MAPE % (company total, last 6 months)", totals["INR"]["mape"]), summary)
