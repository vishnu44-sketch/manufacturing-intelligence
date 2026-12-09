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
Point forecast = Poisson loss (sales are never negative and often small); the 80 % range = two quantile models
(10 % and 90 %).

Backtest (honesty): the model is trained only on the months before the last 6 complete months, forecasts those 6
and is compared with the actuals - and with a simple rule ("each month = the average of the last 6 months").
WAPE % = SUM(|actual - forecast|) / SUM(actual) over all items and months; MAPE % for the company total.
Then the model is trained again on ALL complete months and forecasts the next 6.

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
MODEL_NAME = "Gradient boosting (multivariate, all {what} together)"
TOTAL_MODEL = "Sum of the product forecasts (multivariate gradient boosting) + new products"

TABLE = MlTable("ml_sales_forecast", (
    "Sales forecast (ML): forecast net sales (INR, before GST, like SUM(net_taxable_value)) and units for the next "
    "6 SALES months (21st to 20th) after the newest complete sales month. level 'TOTAL' = the whole company (one row "
    "per month), 'PRODUCT' = one product (units + INR; every product sold in the last 12 complete sales months), "
    "'CUSTOMER' = one customer (INR; every customer that bought in the last 12 complete sales months). "
    "low_* / high_* = an 80 % range. One multivariate model (gradient boosting) learns from all products / all "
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
    ("low_units", "DECIMAL(15,1)", "Low end of the 80 % range of the units (PRODUCT and TOTAL rows)."),
    ("high_units", "DECIMAL(15,1)", "High end of the 80 % range of the units (PRODUCT and TOTAL rows)."),
    ("forecast_inr", "DECIMAL(18,2)", "Forecast net sales in INR, before GST and freight (the model's best guess)."),
    ("low_inr", "DECIMAL(18,2)", "Low end of the 80 % range in INR: the actual is expected to be above this 9 times in 10."),
    ("high_inr", "DECIMAL(18,2)", "High end of the 80 % range in INR: the actual is expected to be below this 9 times in 10."),
    ("model_name", "VARCHAR(80)", "Model that made the forecast, e.g. 'Gradient boosting (multivariate, all products together)'."),
    ("mape_pct", "DECIMAL(9,2)", "Backtest error in % when the model forecast the last 6 complete sales months from the months before: on TOTAL rows the MAPE of the company total, on PRODUCT / CUSTOMER rows the WAPE of all products / customers (SUM of the errors / SUM of the actuals). Lower is better."),
    ("train_from_month", "VARCHAR(8)", "First sales month the model was trained on (the oldest COMPLETE sales month of the data), e.g. 'May 2024'. The same on every row."),
    ("train_to_month", "VARCHAR(8)", "Last sales month the model was trained on (the newest COMPLETE sales month), e.g. 'Oct 2026'. The forecast starts with the month after it. The same on every row."),
    ("train_months", "SMALLINT", "How many complete sales months the model was trained on (train_from_month .. train_to_month), e.g. 30. The same on every row."),
    ("data_to", "DATE", "Newest invoice date the model saw. The forecast is 'as of' this date (the last complete sales month ends on or before it)."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this forecast."),
], primary_key=["forecast_id"], indexes=["sales_month", "product_id", "customer_id"])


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
    common = {"max_iter": 300, "learning_rate": 0.05, "max_leaf_nodes": 31, "min_samples_leaf": 40,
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
            "baseline_wape_6m_top": round(wape(a6[biggest], b6[biggest]), 2),
            "range_hit_pct": round(float(((actual >= low) & (actual <= high)).mean() * 100), 1)}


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


def backtest(product_units, customer, company, company_units, n_months):
    """Forecast the last TEST_MONTHS complete months from the month before them and compare with the actuals and
    with the simple rule. Returns the checks and the totals' error bands."""
    t = n_months - TEST_MONTHS - 1
    got = forecast_all(product_units, customer, company, company_units, t)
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
        errors = (actual - predicted) / actual
        totals[name] = {"mape": round(mape(actual, predicted), 2), "baseline_mape": round(mape(actual, rule), 2),
                        "band": max(float(np.sqrt(np.mean(errors ** 2))), MIN_BAND)}
    return checks, totals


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
    """Build the panels, backtest, train on everything, forecast; return (rows, metric, summary lines)."""
    lines, calendar, products, customers = (inputs["lines"], inputs["calendar"], inputs["products"],
                                             inputs["customers"])
    months = monthly_sales(lines, calendar, inputs["data_from"], data_to)
    complete = months[months["complete"]].reset_index(drop=True)
    n = len(complete)
    if n < MIN_ORIGIN + TEST_MONTHS + 2:
        raise ValueError(f"The sales forecast needs at least {MIN_ORIGIN + TEST_MONTHS + 2} complete sales months.")
    product_units, customer, company_units = build_panels(inputs, complete)
    company = complete["net_sales_inr"].to_numpy(dtype=float)
    future = next_months(calendar, complete["period_end"].iloc[-1])
    last = n - 1

    months_csv = months.copy()
    months_csv["used_for_training"] = months_csv["complete"]
    save_csv(months_csv, "forecast_monthly_sales.csv")

    checks, totals = backtest(product_units, customer, company, company_units, n)     # 1. the honesty check
    got = forecast_all(product_units, customer, company, company_units, last)          # 2. all months -> the future

    rows = []
    for h, (name, start, end) in enumerate(future, start=1):
        widen = 1 + 0.1 * (h - 1)                      # 10 % wider for each month further ahead
        v, u = got["total_inr"][h - 1], got["total_units"][h - 1]
        w, wu = Z80 * totals["INR"]["band"] * widen, Z80 * totals["units"]["band"] * widen
        rows.append({"level": "TOTAL", "sales_month": name, "period_start": as_date(start),
                     "period_end": as_date(end), "horizon_months": h,
                     "forecast_units": round(float(u), 1), "low_units": round(float(max(0.0, u * (1 - wu))), 1),
                     "high_units": round(float(u * (1 + wu)), 1),
                     "forecast_inr": money(v), "low_inr": money(max(0.0, v * (1 - w))), "high_inr": money(v * (1 + w)),
                     "model_name": TOTAL_MODEL, "mape_pct": totals["INR"]["mape"]})

    names = products.set_index("product_id")
    (fu, lu, hu), (fi, li, hi) = got["units"], got["inr"]
    for i in np.flatnonzero(got["p_keep"]):
        pid = product_units["ids"][i]
        for h, (name, start, end) in enumerate(future, start=1):
            rows.append({"level": "PRODUCT", "product_id": int(pid), "product_code": names["product_code"].get(pid),
                         "product_description": names["product_description"].get(pid), "sales_month": name,
                         "period_start": as_date(start), "period_end": as_date(end), "horizon_months": h,
                         "forecast_units": round(float(fu[i, h - 1]), 1), "low_units": round(float(lu[i, h - 1]), 1),
                         "high_units": round(float(hu[i, h - 1]), 1), "forecast_inr": money(fi[i, h - 1]),
                         "low_inr": money(li[i, h - 1]), "high_inr": money(hi[i, h - 1]),
                         "model_name": MODEL_NAME.format(what="products"),
                         "mape_pct": checks["product units"]["wape_6m"]})

    c_names = customers.set_index("customer_id")
    fc, lc, hc = got["customer"]
    for i in np.flatnonzero(got["c_keep"]):
        cid = customer["ids"][i]
        for h, (name, start, end) in enumerate(future, start=1):
            rows.append({"level": "CUSTOMER", "customer_id": int(cid),
                         "customer_code": c_names["customer_code"].get(cid),
                         "customer_name": c_names["customer_name"].get(cid), "sales_month": name,
                         "period_start": as_date(start), "period_end": as_date(end), "horizon_months": h,
                         "forecast_inr": money(fc[i, h - 1]), "low_inr": money(lc[i, h - 1]),
                         "high_inr": money(hc[i, h - 1]), "model_name": MODEL_NAME.format(what="customers"),
                         "mape_pct": checks["customer INR"]["wape_6m"]})

    trained = training_period(complete)
    for i, row in enumerate(rows, start=1):
        row.update({"forecast_id": i, **trained, "data_to": data_to, "run_at": run_at})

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
                       f"{c['wape']} % (rule {c['baseline_wape']} %), 80 % range held the actual "
                       f"{c['range_hit_pct']} % of the months")
    for name, c in totals.items():
        summary.append(f"backtest company total {name}: MAPE {c['mape']} % (rule {c['baseline_mape']} %)")
    for row in rows[:HORIZON]:
        summary.append(f"{row['sales_month']}: {row['forecast_inr']:,.0f} INR (80 %: {row['low_inr']:,.0f} .. "
                       f"{row['high_inr']:,.0f}), {row['forecast_units']:,.0f} units")
    return rows, ("backtest MAPE % (company total, last 6 months)", totals["INR"]["mape"]), summary
