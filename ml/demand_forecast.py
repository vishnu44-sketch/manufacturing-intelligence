"""demand_forecast.py - finished-product DEMAND in units per CALENDAR month, for material planning (10-Dec-2026).

What it forecasts (the target)
  Units of every finished product that leave on INVOICES, per CALENDAR month (1st .. last day, by invoice_date),
  for the next 6 calendar months after the newest complete one. The material plan explodes these units through
  the bill of materials; this module knows nothing about a BOM.
  It is NOT ml_sales_forecast: that one works in SALES months (21st .. 20th) and in net units / INR. The two are
  never combined here - the demand history is built directly from the invoice dates in calendar months
  (dim_calendar.sales_month is never read), so no sales month has to be split or shifted.

The rules of the target (demand_lines, calendar_months, build_panel)
  - units = SUM(quantity) of the document_type 'INVOICE' lines of a finished product in the month.
  - returns / credit notes ('Rate difference / return': a price correction and a physical return cannot be told
    apart) and debit notes ('Additional charges' on an invoice that is there already) are NOT demand: a returned
    pump was still built from material, and a returned unit comes back as finished-goods stock, which the material
    plan nets off. They are counted in the audit (0.2 % of the units). An invoice line with a negative quantity
    would be netted inside its month and a negative month is set to 0 (counted in the audit).
  - cancellations: an invoice has no cancelled state in ss_gold; a cancelled SALES ORDER is never invoiced, so it
    is never demand. (It can be in the open-order input while it is young - see below.)
  - lines without a product (product_id -1: service charges without units, 'special pump assembly' codes that are
    not in the item master) are left out: no product, no bill of materials. Counted in the audit.
  - only COMPLETE calendar months: the first month counts when the data starts within its first 7 days, the
    newest when data_to is its last day.
  - a product is in the data from the month of its first invoice (ss_gold has no creation date). From then on
    EVERY month is a row: a month without an invoice is an explicit 0 (demand_monthly_units.csv).
  - classes of a product at a cutoff (volume_class; only from the months up to the cutoff):
      'new'          fewer than 6 months since its first invoice
      'dormant'      no units in the last 12 months
      'high-volume'  sold in at least 3 of every 4 of the last 12 months (a regular seller)
      'intermittent' the rest
  - inactive products: 'dormant' above (no recent sales) is forecast like any class; a product the item master
    marks is_active 'N' TODAY gets 0 in the forecast that is written (a planning rule, not a model; the flag has
    no history, so it is not used in any backtest). A finished product that never sold has no row.

Cutoffs (no information from the future)
  A cutoff is the last day of a calendar month t. Everything computed "at t" reads only invoices dated <= that
  day and sales orders dated <= that day: features(), volume_class(), the simple methods, the training rows
  (training_rows keeps only rows whose TARGET month is <= t), the widths of the ranges. Each training row carries
  its cutoff month (demand_training_rows.csv: cutoff_date).
  Open orders at a cutoff (open_orders): ordered on or before the cutoff, at most OPEN_ORDER_DAYS days old, minus
  what was invoiced on or before the cutoff for those orders. Only order date, quantity and the invoices up to the
  cutoff are read - NEVER the order's status, which is today's status (ml/forecast.py rebuilds past open orders
  from the invoices that came later, and adds today's 'Open' orders for the newest month only). An order that was
  cancelled later is counted while it is young, as it would have been on that day; ss_gold has no cancel date.

Methods compared, on the same product-months (METHODS)
  simple:  last month; the average of the last 3 / 6 / 12 months; the same month last year; the fallback rule
           (new product: its own months shrunk to its family's usual product; dormant: the usual restart rate of
           dormant products; else the 12-month average)
  models:  gradient boosting with Poisson loss (never negative, fits many zeros), global over all products with
           history, order, family and season inputs - (a) DIRECT: one model per month ahead, (b) one model for
           all months ahead with the month ahead as an input; and a blend of (b) with the 12-month average.

Evaluation (backtest, choose, metrics)
  Rolling origin: for every cutoff month t from FIRST_ORIGIN to the month before the newest, every method is
  made from the months up to t only and forecasts t+1 .. t+6. A forecast whose TARGET month is one of the last
  FINAL_TEST_MONTHS complete months belongs to the FINAL TEST; all earlier target months are the SELECTION period.
  The method is chosen per class on the selection period only (choose: lowest WAPE among the methods whose bias
  is within BIAS_LIMIT %; a model must beat the best simple method by more than MARGIN WAPE points, else the
  simple one is used). The final test takes no part in that, nor in the widths of the ranges that are tested.
  MAE, WAPE and the signed bias are written per method, period and segment to ml_demand_models; a sum of actuals
  of 0 gives no percentage (NULL), never a division by zero.

Ranges (ml_demand_coverage; the approach and the small-sample rule of ml/forecast.py, reused)
  The 80 % range starts from two quantile models (10 % / 90 %) around the chosen forecast. Each SIDE gets its own
  factor from the earlier backtest errors (per class and month ahead; the steps and the small-sample rank of
  forecast.calibrate / held_share): the low side so that 90 % of the earlier actuals were not below it, the high
  side so that 90 % were not above it (95 % range: 97.5 % each). One factor for both sides - forecast.py's way -
  does nothing here: more than half of the product-months sell nothing, a low end of 0 holds them all, and the factor
  stays at exactly 1 without ever widening the high side.
  80 % / 95 % is the TARGET of a range. What it achieved is measured on the final test with widths set from the
  selection period only: hits, values tested, observed coverage (no percentage when too few) - for all
  product-months AND for only those that sold something (a month with 0 is held by any range that starts at 0).
  The forecast that is written uses the widths from every error known at the newest month. A measured past
  coverage is no guarantee for a future month and no probability for one product.
"""
import warnings

import numpy as np
import pandas as pd

from . import forecast as sales                     # reused: pivot, held_share, observed_pct, said, the small-sample constants
from .db import MlTable, as_date, day_text

SCENARIO = "demand_forecast"
MODEL_VERSION = "demand-1.0"
HORIZON = 6               # calendar months forecast
FIRST_ORIGIN = 12         # the first rolling cutoff (month index): 13 months of history, so last year's month is there
FINAL_TEST_MONTHS = 6     # the last 6 complete months as TARGET months = the final test
MIN_ORIGIN = 5            # the first cutoff whose rows train a model
MIN_MONTHS = FIRST_ORIGIN + 1 + HORIZON + FINAL_TEST_MONTHS      # 25 complete months needed
FIRST_MONTH_DAYS = 7      # the first month is complete when the data starts within its first 7 days
NEW_MONTHS = 6            # 'new': fewer months than this since the first invoice
ACTIVE_MONTHS = 12        # 'dormant': nothing sold in the last 12 months
REGULAR_SHARE = 0.75      # 'high-volume': sold in at least 9 of the last 12 months
NEW_SHRINK = 3            # the new-product average counts its family's usual product as 3 more months
OPEN_ORDER_DAYS = 31      # an order older than this and not invoiced is not open (orders are invoiced within 21 days)
MAX_ITER = 200            # boosting rounds (the tests on tiny made-up data use fewer)
BIAS_LIMIT = 10.0         # a method whose forecasts are in sum more than 10 % off the actuals is not eligible
MARGIN = 1.0              # a model must beat the best simple method by more than 1 WAPE point
LEVELS = sales.LEVELS     # (80, 95)
CLASSES = ("high-volume", "intermittent", "new", "dormant")
NO_FAMILY = "(no category)"
INACTIVE_METHOD = "Inactive in the item master: no demand planned"
SYSTEM = "Selected system (the chosen method of each class)"

LAST, MA3, MA6, MA12, SEASONAL, FALLBACK = (
    "Last month", "Average of the last 3 months", "Average of the last 6 months", "Average of the last 12 months",
    "Same month last year", "Fallback rule (new: shrunk average; dormant: restart rate; else 12-month average)")
DIRECT, GLOBAL, BLEND = (
    "Gradient boosting, one model per month ahead (direct)", "Gradient boosting, one model for all months ahead",
    "Blend: gradient boosting (one model) + 12-month average")
SIMPLE = (LAST, MA3, MA6, MA12, SEASONAL, FALLBACK)
MODELS = (DIRECT, GLOBAL, BLEND)
METHODS = SIMPLE + MODELS
KIND = {**{m: "baseline" for m in SIMPLE}, **{m: "model" for m in MODELS}, FALLBACK: "fallback", SYSTEM: "system"}

TABLE = MlTable("ml_demand_forecast", (
    "Product demand forecast (ML) for material planning: forecast UNITS of every finished product per CALENDAR "
    "month (1st to last day, by invoice date) for the next 6 calendar months after the newest complete one. One "
    "row per product and month. Units = invoiced quantity (returns / credit notes are not taken off). "
    "low_units .. high_units = the range with an 80 % TARGET, low_units_95 .. high_units_95 = the wider range with "
    "a 95 % target (targets, not guarantees: the observed coverage is in ml_demand_coverage; the accuracy of the "
    "methods in ml_demand_models). NOT the sales forecast: ml_sales_forecast is in SALES months (21st to 20th) "
    "and INR - never join or add the two month by month. Made by ml/run_ml.py (ml/demand_forecast.py)."), [
    ("forecast_id", "INT NOT NULL", "Row key: 1, 2, 3 ... (products in product_id order, each with its 6 months)."),
    ("product_id", "INT NOT NULL", "-> dim_products.product_id of the finished product."),
    ("product_code", "VARCHAR(30)", "SAP item code, e.g. 'FG00123'."),
    ("product_description", "VARCHAR(255)", "Product description."),
    ("product_family", "VARCHAR(50)", "The product's family = dim_products.product_category, e.g. 'Coolant pumps'; NULL when the item master has none."),
    ("forecast_month", "VARCHAR(10) NOT NULL", "The CALENDAR month forecast, e.g. 'Nov 2026' (01-Nov-2026 .. 30-Nov-2026). Not a sales month."),
    ("month_start", "DATE NOT NULL", "First day of that calendar month."),
    ("month_end", "DATE NOT NULL", "Last day of that calendar month."),
    ("months_ahead", "TINYINT NOT NULL", "1 = the calendar month after train_cutoff, ... 6 = the sixth."),
    ("forecast_units", "DECIMAL(15,1)", "Forecast units in the month (the expected value; not a whole number - add the products up before rounding). 0 for a product the item master marks inactive."),
    ("low_units", "DECIMAL(15,1)", "Low end of the 80 % range (80 % is its target, see ml_demand_coverage). Never add low_units up over many products or months: the sum is far too low."),
    ("high_units", "DECIMAL(15,1)", "High end of the 80 % range. Never add high_units up over many products or months: the sum is far too high."),
    ("low_units_95", "DECIMAL(15,1)", "Low end of the wider 95 % range; NULL when the past data could not support a 95 % range."),
    ("high_units_95", "DECIMAL(15,1)", "High end of the wider 95 % range; NULL when the past data could not support a 95 % range."),
    ("volume_class", "VARCHAR(15)", "The product's class at train_cutoff: 'high-volume' (sold in at least 9 of the last 12 months), 'intermittent', 'new' (under 6 months since its first invoice), 'dormant' (nothing sold in the last 12 months)."),
    ("method", "VARCHAR(100)", "The method that made this row: the one chosen for the product's class in the backtest (ml_demand_models.chosen = 'Y'), or 'Inactive in the item master: no demand planned'."),
    ("is_fallback", "CHAR(1) NOT NULL", "'Y' = made by a fallback rule (the fallback rule for new / dormant products, or 0 for an inactive product), 'N' = made by a compared forecasting method chosen for the product's class."),
    ("model_version", "VARCHAR(40)", "Version of the forecasting code and the month it was trained to, e.g. 'demand-1.0/2026-10'."),
    ("train_cutoff", "DATE", "Last day of data the model saw = the last day of the newest complete calendar month. Nothing dated after it was used."),
    ("data_to", "DATE", "Newest invoice date in ss_gold when the forecast was made."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this forecast."),
], primary_key=["forecast_id"], indexes=["product_id", "forecast_month", "month_start"])

MODELS_TABLE = MlTable("ml_demand_models", (
    "Product demand forecast (ML): the methods compared in a rolling backtest (simple rules and gradient boosting "
    "models, each made at every past cutoff month from the months before it only, forecasting 1..6 calendar months "
    "ahead). One row per method, period ('SELECTION' = the months the method was chosen on, 'FINAL_TEST' = the last "
    "6 months, which took no part in the choice) and segment (all products, month ahead, family, volume class, the "
    "company total per month): MAE, WAPE %, signed bias. chosen 'Y' = the method the forecast uses for that "
    "segment. Point accuracy only - the ranges are in ml_demand_coverage. Made by ml/run_ml.py."), [
    ("model_row_id", "INT NOT NULL", "Row key: 1, 2, 3 ..."),
    ("method", "VARCHAR(100) NOT NULL", "The method, e.g. 'Average of the last 6 months', 'Gradient boosting, one model per month ahead (direct)', or 'Selected system (the chosen method of each class)' = the forecast as it is really made."),
    ("method_kind", "VARCHAR(10) NOT NULL", "'baseline' = a simple rule, 'model' = gradient boosting (or its blend), 'fallback' = the fallback rule, 'system' = the selected system."),
    ("period", "VARCHAR(12) NOT NULL", "'SELECTION' = the target months the method was chosen on; 'FINAL_TEST' = the last 6 complete months, never used to choose a method or to set a range."),
    ("segment_type", "VARCHAR(15) NOT NULL", "'OVERALL', 'HORIZON' (months ahead), 'FAMILY' (product_category), 'VOLUME_CLASS' ('high-volume', 'intermittent', 'new', 'dormant') or 'TOTAL' (all products added up per month first: the error of the company's monthly total)."),
    ("segment", "VARCHAR(50) NOT NULL", "The segment: 'all products'; '1' .. '6'; the family name or '(no category)'; the class; 'company total per month'."),
    ("n_values", "INT NOT NULL", "How many values were compared: product-months (TOTAL rows: monthly totals, one per cutoff and month ahead)."),
    ("n_months", "SMALLINT NOT NULL", "How many DIFFERENT target months those values come from. Forecasts of the same month made at several cutoffs overlap, so n_values looks more solid than it is: this is the number of independent months."),
    ("actual_units", "DECIMAL(15,1)", "Sum of the actual units of those values."),
    ("forecast_units", "DECIMAL(15,1)", "Sum of the forecast units of those values."),
    ("mae", "DECIMAL(15,3)", "Mean absolute error in units per value. NULL when no value was compared."),
    ("wape_pct", "DECIMAL(9,2)", "WAPE % = SUM(|actual - forecast|) / SUM(actual) x 100, ALREADY a percent (lower is better). NULL when the actual units are 0."),
    ("bias_units", "DECIMAL(15,3)", "Signed bias in units per value = AVG(forecast - actual): above 0 = forecasts too high."),
    ("bias_pct", "DECIMAL(9,2)", "Signed bias % = (SUM(forecast) - SUM(actual)) / SUM(actual) x 100, ALREADY a percent (+ = too high). NULL when the actual units are 0."),
    ("chosen", "CHAR(1) NOT NULL", "'Y' = the forecast uses this method for this segment (VOLUME_CLASS rows: the method chosen for the class; all other segments: the selected system), else 'N'."),
    ("period_from_month", "VARCHAR(10)", "First target month of the period, e.g. 'May 2025'."),
    ("period_to_month", "VARCHAR(10)", "Last target month of the period, e.g. 'Apr 2026'."),
    ("first_cutoff", "DATE", "The first cutoff (last day of data) of the forecasts compared in this period."),
    ("last_cutoff", "DATE", "The last cutoff of the forecasts compared in this period."),
    ("data_to", "DATE", "Newest invoice date in ss_gold when the backtest was made."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["model_row_id"], indexes=["method", "segment_type"])

COVERAGE_TABLE = MlTable("ml_demand_coverage", (
    "Product demand forecast (ML): how often the RANGES of ml_demand_forecast held the actual units in the final "
    "test (the last 6 complete months, forecast from earlier cutoffs; the widths set only from errors of the months "
    "before the final test). One row per segment (all products or one volume class), range (interval_pct 80 or 95 = "
    "its TARGET) and months ahead (1..6; 0 = all together). coverage_pct = hits / tested x 100 = the OBSERVED "
    "coverage of past months - a track record, never a guaranteed or exact probability for a future month or one "
    "product; NULL (enough_data 'N') when too few values were tested. Point accuracy is in ml_demand_models. "
    "Made by ml/run_ml.py."), [
    ("coverage_id", "INT NOT NULL", "Row key: 1, 2, 3 ..."),
    ("segment_type", "VARCHAR(15) NOT NULL", "'OVERALL' = all products, 'VOLUME_CLASS' = one class of products."),
    ("segment", "VARCHAR(50) NOT NULL", "'all products' or the class: 'high-volume', 'intermittent', 'new', 'dormant'."),
    ("interval_pct", "TINYINT NOT NULL", "The TARGET of the range tested: 80 = low_units .. high_units, 95 = low_units_95 .. high_units_95. Not what it achieved - that is coverage_pct."),
    ("months_ahead", "TINYINT NOT NULL", "Months ahead of the forecasts tested: 1 .. 6; 0 = all months ahead together."),
    ("hits", "INT NOT NULL", "How many tested actuals were inside the range."),
    ("tested", "INT NOT NULL", "How many product-months were tested (many, but from few months, and the products of one month move together)."),
    ("tested_months", "SMALLINT NOT NULL", "How many different target months were tested."),
    ("coverage_pct", "DECIMAL(5,1)", "OBSERVED coverage = hits / tested x 100, ALREADY a percent. NULL when too few values were tested (enough_data 'N'). Never a guarantee."),
    ("hits_sold", "INT NOT NULL", "Of the tested product-months that SOLD something (actual above 0): how many were inside the range."),
    ("tested_sold", "INT NOT NULL", "How many of the tested product-months sold something. The others (actual 0) are inside any range that starts at 0, so they lift coverage_pct without saying much."),
    ("coverage_sold_pct", "DECIMAL(5,1)", "OBSERVED coverage of only the product-months that sold something = hits_sold / tested_sold x 100, ALREADY a percent; lower than coverage_pct, and the more useful number for a product that does sell. NULL when too few were tested."),
    ("below_low", "INT NOT NULL", "Tested actuals under the low end of the range."),
    ("above_high", "INT NOT NULL", "Tested actuals over the high end of the range (the side that matters for a shortage)."),
    ("enough_data", "CHAR(1) NOT NULL", "'Y' = at least 20 values of at least 6 different months were tested, coverage_pct is given; 'N' = too few to give a percentage."),
    ("calibrated", "CHAR(1) NOT NULL", "'Y' = the tested ranges had a side made wider or narrower from the backtest errors of the months before the final test; 'N' = nothing tested, or the earlier errors left both sides as the quantile models gave them (both factors 1.000: the calibration did nothing)."),
    ("avg_width_units", "DECIMAL(15,2)", "Average width (high - low) of the tested ranges in units: how sharp the range is."),
    ("low_factor", "DECIMAL(9,3)", "VOLUME_CLASS rows with months_ahead 1..6: the factor the CURRENT forecast applies to the distance from the forecast down to the low end of the base range (10 % quantile model), set from every error known at the newest month. 1 = unchanged. NULL otherwise."),
    ("high_factor", "DECIMAL(9,3)", "The same for the distance from the forecast up to the high end (90 % quantile model): above 1 = made wider."),
    ("tested_from_month", "VARCHAR(10)", "First target month tested, e.g. 'May 2026'; NULL when nothing was tested."),
    ("tested_to_month", "VARCHAR(10)", "Last target month tested, e.g. 'Oct 2026'."),
    ("widths_from_errors_to", "VARCHAR(10)", "The tested widths were set from the errors of target months up to this month (the last month of the selection period), e.g. 'Apr 2026'."),
    ("data_to", "DATE", "Newest invoice date in ss_gold when the check was made."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this check."),
], primary_key=["coverage_id"], indexes=["segment"])

TABLES = [TABLE, MODELS_TABLE, COVERAGE_TABLE]


# ------------------------------------------------------------------ the data: calendar months, demand lines, audit
def calendar_months(data_from, data_to):
    """The COMPLETE calendar months of the data as a PeriodIndex: the first month when the data starts within its
    first FIRST_MONTH_DAYS days, the newest when data_to is its last day."""
    start, end = pd.Timestamp(data_from), pd.Timestamp(data_to)
    first = start.to_period("M") + (0 if start.day <= FIRST_MONTH_DAYS else 1)
    last = end.to_period("M") - (0 if end.is_month_end else 1)
    return pd.period_range(first, last, freq="M")


def cutoff_date(months, t):
    """The cutoff of month index t: its last day (a Timestamp at midnight)."""
    return months[t].end_time.normalize()


def month_name(period):
    return period.strftime("%b %Y")


def demand_lines(lines, products):
    """The invoice lines that are demand, and the audit of what was left out.
    Demand = document_type 'INVOICE', a known finished product, a quantity. Returns (frame, audit dict)."""
    frame = lines
    kinds = (frame["document_type"].astype(str).str.upper() if "document_type" in frame
             else pd.Series("INVOICE", index=frame.index))
    quantity = frame["quantity"].astype(float).fillna(0.0)
    is_invoice = kinds == "INVOICE"
    no_product = frame["product_id"].isna() | (frame["product_id"] == -1)
    finished = ~no_product
    if "item_group" in products:
        groups = products.drop_duplicates("product_id").set_index("product_id")["item_group"]
        finished &= frame["product_id"].map(groups).eq("Finished goods").to_numpy()
    audit = {
        "lines": int(len(frame)),
        "credit_note_lines": int((kinds == "CREDIT_NOTE").sum()),
        "credit_note_units": float(quantity[kinds == "CREDIT_NOTE"].abs().sum()),
        "debit_note_lines": int((kinds == "DEBIT_NOTE").sum()),
        "debit_note_units": float(quantity[kinds == "DEBIT_NOTE"].abs().sum()),
        "no_product_lines": int((is_invoice & no_product & (quantity != 0)).sum()),
        "no_product_units": float(quantity[is_invoice & no_product].sum()),
        "no_unit_lines": int((is_invoice & (quantity == 0)).sum()),
        "not_finished_lines": int((is_invoice & ~no_product & ~finished).sum()),
        "negative_invoice_lines": int((is_invoice & (quantity < 0)).sum()),
        "invoice_units": float(quantity[is_invoice].sum()),
    }
    out = frame[is_invoice & finished & (quantity != 0)]
    audit["repeated_line_ids"] = 0
    if "invoice_line_id" in out:                           # the same line loaded twice is one line
        audit["repeated_line_ids"] = int(out["invoice_line_id"].duplicated().sum())
        out = out[~out["invoice_line_id"].duplicated()]
    same = [c for c in ("invoice_number", "product_id", "quantity", "unit_price", "invoice_date", "so_number")
            if c in out]
    audit["look_alike_lines"] = int(out.duplicated(subset=same).sum()) if same else 0     # reported, kept
    audit["demand_lines"] = int(len(out))
    audit["demand_units"] = float(out["quantity"].astype(float).sum())
    return out, audit


def open_orders(orders, dem, ids, months):
    """product x month matrix: units ordered and not yet invoiced at the END of each month, as it could be known on
    that day: SUM(order quantity) of the orders dated in the last OPEN_ORDER_DAYS days up to the month end, minus
    the invoiced quantity of those orders in invoices dated up to the month end. The order's status is NOT read."""
    out = np.zeros((len(ids), len(months)))
    if orders is None or not len(orders):
        return out
    position = {k: i for i, k in enumerate(ids)}
    o_rows = np.array([position.get(k, -1) for k in orders["product_id"].to_numpy()], dtype=int)
    o_date = pd.to_datetime(orders["order_date"]).to_numpy()
    o_qty = orders["quantity"].astype(float).fillna(0).to_numpy()
    i_rows = np.array([position.get(k, -1) for k in dem["product_id"].to_numpy()], dtype=int)
    i_so = pd.to_datetime(dem["so_date"]).to_numpy() if "so_date" in dem else None
    i_date = pd.to_datetime(dem["invoice_date"]).to_numpy()
    i_qty = dem["quantity"].astype(float).to_numpy()
    for m in range(len(months)):
        end = cutoff_date(months, m).to_datetime64()
        begin = end - np.timedelta64(OPEN_ORDER_DAYS, "D")
        pick = (o_rows >= 0) & (o_date <= end) & (o_date > begin)
        np.add.at(out[:, m], o_rows[pick], o_qty[pick])
        if i_so is not None:
            done = (i_rows >= 0) & (i_date <= end) & (i_so <= end) & (i_so > begin)
            np.subtract.at(out[:, m], i_rows[done], i_qty[done])
    return np.clip(out, 0, None)


def build_panel(inputs, months):
    """The product x calendar-month panel (explicit zeros) and the audit. Only rows of the months given are read:
    the caller decides the months, a line dated outside them is in no column."""
    lines, products, orders = inputs["lines"], inputs["products"], inputs.get("orders")
    dem, audit = demand_lines(lines, products)
    n = len(months)
    position = {p: i for i, p in enumerate(months)}
    m = pd.to_datetime(dem["invoice_date"]).dt.to_period("M").map(position).fillna(-1).astype(int).to_numpy()
    qty = dem["quantity"].astype(float)
    ids, units = sales.pivot(dem["product_id"].to_numpy(), m, qty.to_numpy(), n)
    audit["negative_months"] = int((units < 0).sum())
    units = np.clip(units, 0, None)
    sold = (units > 0).any(axis=1)                          # a product whose lines net to nothing is not in the data
    ids, units = ids[sold], units[sold]
    value = (dem["taxable_value"] if "taxable_value" in dem else qty * 0).astype(float).fillna(0)
    v_ids, inr = sales.pivot(dem["product_id"].to_numpy(), m, value.to_numpy(), n)
    inr = pd.DataFrame(inr, index=v_ids).reindex(ids, fill_value=0.0).to_numpy()
    breadth = (sales.distinct_per_month(dem["product_id"].to_numpy(), dem["customer_id"].to_numpy(), m, ids, n)
               if "customer_id" in dem else np.zeros_like(units))
    master = products.drop_duplicates("product_id").set_index("product_id").reindex(ids)
    family = (master["product_category"] if "product_category" in master else pd.Series(np.nan, index=ids))
    family = family.where(family.notna(), NO_FAMILY).astype(str).to_numpy()
    # the family's number comes from the whole item master, so it is the same whatever months are in the data
    listed = products["product_category"].dropna().astype(str) if "product_category" in products else []
    families = sorted(set(listed) | set(family) | {NO_FAMILY})
    intake = np.zeros_like(units)
    if orders is not None and len(orders):
        om = pd.to_datetime(orders["order_date"]).dt.to_period("M").map(position).fillna(-1).astype(int).to_numpy()
        o_ids, o_units = sales.pivot(orders["product_id"].to_numpy(), om,
                                     orders["quantity"].astype(float).fillna(0).to_numpy(), n)
        intake = pd.DataFrame(o_units, index=o_ids).reindex(ids, fill_value=0.0).to_numpy()
    first = np.argmax(units > 0, axis=1) if len(ids) else np.zeros(0, dtype=int)
    panel = {
        "months": months, "ids": ids, "y": units, "inr": inr, "first": first,
        "breadth": breadth, "intake": intake, "open": open_orders(orders, dem, ids, months),
        "family": family, "families": families,
        "family_code": np.array([families.index(f) for f in family], dtype=float),
        "group": pd.DataFrame(units, index=family).groupby(level=0).transform("sum").to_numpy(),
        "company": units.sum(axis=0), "month_of_year": np.array([p.month for p in months]),
        "master": master, "_x": {}, "_class": {},
    }
    alive = np.arange(n)[None, :] >= first[:, None]         # the product-months from each first invoice on
    audit.update({
        "products": int(len(ids)), "months": n,
        "month_from": month_name(months[0]) if n else None, "month_to": month_name(months[-1]) if n else None,
        "units_in_months": float(units.sum()),
        "missing_months": [month_name(months[i]) for i in range(n) if not (m == i).any()],
        "product_months": int(alive.sum()),
        "zero_share_pct": round(float(((units == 0) & alive).sum() / max(1, alive.sum()) * 100), 1),
        "lines_outside_months": int((m < 0).sum()),
    })
    return panel, audit


def volume_class(panel, t):
    """The class of every product at cutoff t, from the months up to t only: an index into CLASSES, -1 = not sold
    yet (first invoice after t: not in the data at t)."""
    if t in panel["_class"]:
        return panel["_class"][t]
    y, first = panel["y"], panel["first"]
    history = t - first + 1
    window = y[:, max(0, t - ACTIVE_MONTHS + 1): t + 1]
    sold_months = (window > 0).sum(axis=1)
    length = np.clip(np.minimum(history, window.shape[1]), 1, None)
    out = np.full(len(first), CLASSES.index("intermittent"))
    out[sold_months / length >= REGULAR_SHARE] = CLASSES.index("high-volume")
    out[sold_months == 0] = CLASSES.index("dormant")
    out[history < NEW_MONTHS] = CLASSES.index("new")
    out[history < 1] = -1
    panel["_class"][t] = out
    return out


# ------------------------------------------------------------------ features (as of a cutoff) and training rows
FEATURES = ["units_last_month", "units_1_month_before", "units_2_months_before", "avg_3", "avg_6", "avg_12",
            "std_6", "months_sold_in_12", "same_month_last_year", "growth_3_vs_3_before", "months_since_first_sale",
            "months_since_last_sale", "avg_units_when_sold", "avg_since_first_sale", "open_order_units",
            "ordered_units_last_month", "ordered_units_avg_3", "customers_avg_3", "family_units_avg_3",
            "company_units_avg_3", "company_growth_year", "avg_price", "family", "months_ahead", "month_of_year"]
FAMILY_COLUMN = FEATURES.index("family")


def _mean(block):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.nanmean(block, axis=1) if block.shape[1] else np.full(block.shape[0], np.nan)


def history_mean(panel, t, months=None):
    """Each product's average units per month over the months since its first invoice up to t (the last `months`
    of them when given); NaN for a product not sold yet."""
    y, first = panel["y"], panel["first"]
    start = np.maximum(first, 0 if months is None else t - months + 1)
    index = np.arange(y.shape[1])[None, :]
    inside = (index >= start[:, None]) & (index <= t)
    count = inside.sum(axis=1)
    return np.where(count > 0, (y * inside).sum(axis=1) / np.where(count > 0, count, 1), np.nan)


def features(panel, t, h):
    """The feature matrix (all products x FEATURES) for cutoff month t and h months ahead. Reads the months up to
    t only (no column after t is touched). Kept per (t, h): the rolling backtest asks for it many times."""
    if (t, h) in panel["_x"]:
        return panel["_x"][(t, h)]
    y, first = panel["y"], panel["first"]
    n = y.shape[0]
    nan = np.full(n, np.nan)
    lag = lambda a, k: a[:, t - k] if t - k >= 0 else nan                      # noqa: E731
    window = lambda a, k: a[:, max(0, t - k + 1): t + 1]                       # noqa: E731
    last12 = window(y, 12)
    recent, before = window(y, 3).sum(axis=1), y[:, max(0, t - 5): max(0, t - 2)].sum(axis=1)
    growth = np.where(before > 0, recent / np.where(before > 0, before, 1), np.nan)
    upto = y[:, : t + 1]
    last_sale = upto.shape[1] - 1 - np.argmax(upto[:, ::-1] > 0, axis=1)
    sold12 = (last12 > 0).sum(axis=1)
    size = np.where(sold12 > 0, last12.sum(axis=1) / np.where(sold12 > 0, sold12, 1), np.nan)
    units_all, inr_all = upto.sum(axis=1), panel["inr"][:, : t + 1].sum(axis=1)
    company = panel["company"]
    moy = panel["month_of_year"]
    target_month = moy[t + h] if t + h < len(moy) else (moy[t] + h - 1) % 12 + 1
    cols = [
        lag(y, 0), lag(y, 1), lag(y, 2), _mean(window(y, 3)), _mean(window(y, 6)), _mean(last12),
        np.std(window(y, 6), axis=1), sold12,
        y[:, t + h - 12] if 0 <= t + h - 12 <= t else nan,                      # the same month last year
        growth, t - first, np.where((upto > 0).any(axis=1), t - last_sale, np.nan), size, history_mean(panel, t),
        panel["open"][:, t], panel["intake"][:, t], _mean(window(panel["intake"], 3)),
        _mean(window(panel["breadth"], 3)), _mean(window(panel["group"], 3)),
        np.full(n, company[max(0, t - 2): t + 1].mean()),
        np.full(n, company[t] / company[t - 12] if t >= 12 and company[t - 12] else np.nan),
        np.where(units_all > 0, inr_all / np.where(units_all > 0, units_all, 1), np.nan),
        panel["family_code"], np.full(n, float(h)), np.full(n, float(target_month)),
    ]
    out = np.column_stack(cols)
    panel["_x"][(t, h)] = out
    return out


def training_rows(panel, cutoff):
    """The training rows of a model made at cutoff month `cutoff`: every product (from its first invoice on),
    every earlier cutoff s >= MIN_ORIGIN and month ahead h whose TARGET month s + h is <= cutoff.
    Returns (X, target, keys) - keys: product row, s (the row's own cutoff month) and h."""
    xs, ys, rows, origins, aheads = [], [], [], [], []
    for s in range(MIN_ORIGIN, cutoff):
        known = np.flatnonzero(panel["first"] <= s)
        for h in range(1, HORIZON + 1):
            if s + h > cutoff:
                break
            xs.append(features(panel, s, h)[known])
            ys.append(panel["y"][known, s + h])
            rows.append(known)
            origins.append(np.full(len(known), s))
            aheads.append(np.full(len(known), h))
    if not xs:
        raise ValueError("No training rows: the cutoff is too early.")
    return (np.vstack(xs), np.concatenate(ys),
            {"row": np.concatenate(rows), "cutoff": np.concatenate(origins), "h": np.concatenate(aheads)})


def _fit(loss, X, y, **more):
    """One gradient boosting model. A column that is empty in all rows (last year's month at an early cutoff) is
    given as 0: the binning of scikit-learn cannot take a column without any value."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    empty = np.isnan(X).all(axis=0)
    if empty.any():
        X = X.copy()
        X[:, empty] = 0.0
    model = HistGradientBoostingRegressor(loss=loss, max_iter=MAX_ITER, learning_rate=0.06, max_leaf_nodes=31,
                                          min_samples_leaf=40, random_state=0,
                                          categorical_features=[FAMILY_COLUMN], **more)
    return model.fit(X, y)


def fit_models(panel, cutoff):
    """The models of cutoff month `cutoff`, trained on training_rows(panel, cutoff) only: the direct point models
    (one per month ahead), the one point model for all months ahead, and the 10 % / 90 % quantile models."""
    X, y, keys = training_rows(panel, cutoff)
    direct = {}
    for h in range(1, HORIZON + 1):
        pick = keys["h"] == h
        direct[h] = _fit("poisson", X[pick], y[pick]) if pick.sum() >= 80 and y[pick].sum() > 0 else None
    return {"direct": direct, "global": _fit("poisson", X, y), "low": _fit("quantile", X, y, quantile=0.10),
            "high": _fit("quantile", X, y, quantile=0.90), "rows": len(y)}


# ------------------------------------------------------------------ the methods
def restart_rate(panel, t, h):
    """The usual units per month of a DORMANT product h months later, from the months up to t only: over the
    earlier cutoffs s (s + h <= t), the average of what the products dormant at s sold in month s + h."""
    total, count = 0.0, 0
    for s in range(ACTIVE_MONTHS - 1, t - h + 1):
        dormant = volume_class(panel, s) == CLASSES.index("dormant")
        total += panel["y"][dormant, s + h].sum()
        count += int(dormant.sum())
    return total / count if count else 0.0


def family_usual(panel, t):
    """Per product: the average units per month of a product of its family in the last 12 months up to t (over the
    products of the family that had sold by then)."""
    known = panel["first"] <= t
    rate = history_mean(panel, t, ACTIVE_MONTHS)
    frame = pd.DataFrame({"family": panel["family"], "rate": np.where(known, rate, np.nan)})
    return frame.groupby("family")["rate"].transform("mean").fillna(0.0).to_numpy()


def simple_methods(panel, t):
    """{method: products x HORIZON} of the simple rules at cutoff t (the months up to t only)."""
    y, first = panel["y"], panel["first"]
    flat = lambda a: np.repeat(np.nan_to_num(a)[:, None], HORIZON, axis=1)     # noqa: E731
    ma12 = history_mean(panel, t, 12)
    everything = np.nan_to_num(history_mean(panel, t))
    seasonal = np.column_stack([
        np.where(first <= t + h - 12, y[:, t + h - 12], everything) if t + h - 12 >= 0 else everything
        for h in range(1, HORIZON + 1)])
    cls = volume_class(panel, t)
    history = np.clip(t - first + 1, 0, None)
    shrunk = (everything * history + NEW_SHRINK * family_usual(panel, t)) / (history + NEW_SHRINK)
    fallback = flat(ma12)
    fallback[cls == CLASSES.index("new")] = shrunk[cls == CLASSES.index("new")][:, None]
    dormant = cls == CLASSES.index("dormant")
    for h in range(1, HORIZON + 1):
        fallback[dormant, h - 1] = restart_rate(panel, t, h)
    return {LAST: flat(y[:, t]), MA3: flat(history_mean(panel, t, 3)), MA6: flat(history_mean(panel, t, 6)),
            MA12: flat(ma12), SEASONAL: seasonal, FALLBACK: fallback}


def forecast_at(panel, t):
    """Everything forecast at cutoff month t for t+1 .. t+HORIZON, from the months up to t only:
    {"known": products in the data at t, "class": their class index, "methods": {method: products x HORIZON},
     "q10" / "q90": the quantile models' values}."""
    models = fit_models(panel, t)
    n = panel["y"].shape[0]
    direct, one, q10, q90 = (np.zeros((n, HORIZON)) for _ in range(4))
    for h in range(1, HORIZON + 1):
        X = features(panel, t, h)
        one[:, h - 1] = np.clip(models["global"].predict(X), 0, None)
        direct[:, h - 1] = (np.clip(models["direct"][h].predict(X), 0, None) if models["direct"][h] is not None
                            else one[:, h - 1])
        q10[:, h - 1] = np.clip(models["low"].predict(X), 0, None)
        q90[:, h - 1] = np.clip(models["high"].predict(X), 0, None)
    methods = simple_methods(panel, t)
    methods.update({DIRECT: direct, GLOBAL: one, BLEND: (one + methods[MA12]) / 2})
    return {"known": panel["first"] <= t, "class": volume_class(panel, t), "methods": methods, "q10": q10,
            "q90": q90, "rows": models["rows"]}


# ------------------------------------------------------------------ evaluation
def metrics(actual, forecast):
    """MAE, WAPE % and the signed bias of forecasts against actuals. No value: MAE and the bias are None; a sum of
    actuals of 0 (or less): the two percentages are None - never a division by zero."""
    actual, forecast = np.asarray(actual, dtype=float), np.asarray(forecast, dtype=float)
    n = int(actual.size)
    if not n:
        return {"n_values": 0, "actual_units": 0.0, "forecast_units": 0.0, "mae": None, "wape_pct": None,
                "bias_units": None, "bias_pct": None}
    total, error = float(actual.sum()), forecast - actual
    return {"n_values": n, "actual_units": total, "forecast_units": float(forecast.sum()),
            "mae": float(np.abs(error).mean()),
            "wape_pct": float(np.abs(error).sum() / total * 100) if total > 0 else None,
            "bias_units": float(error.mean()),
            "bias_pct": float(error.sum() / total * 100) if total > 0 else None}


def backtest(panel, origins=None):
    """The rolling-origin backtest: one row per cutoff month t, month ahead h and product in the data at t, with
    the actual of month t + h and every method's forecast (made from the months up to t only).
    period = 'FINAL_TEST' when the target month is one of the last FINAL_TEST_MONTHS months, else 'SELECTION'."""
    n = len(panel["months"])
    final_from = n - FINAL_TEST_MONTHS
    parts = []
    for t in (origins if origins is not None else range(FIRST_ORIGIN, n - 1)):
        got = forecast_at(panel, t)
        known = np.flatnonzero(got["known"])
        for h in range(1, min(HORIZON, n - 1 - t) + 1):
            part = {"cutoff": np.full(len(known), t), "h": np.full(len(known), h),
                    "target": np.full(len(known), t + h), "row": known, "class": got["class"][known],
                    "actual": panel["y"][known, t + h], "q10": got["q10"][known, h - 1],
                    "q90": got["q90"][known, h - 1]}
            part.update({method: values[known, h - 1] for method, values in got["methods"].items()})
            parts.append(pd.DataFrame(part))
    frame = pd.concat(parts, ignore_index=True)
    frame["period"] = np.where(frame["target"] >= final_from, "FINAL_TEST", "SELECTION")
    frame["family"] = panel["family"][frame["row"].to_numpy()]
    return frame


def choose(frame):
    """The method of each class, from the SELECTION rows only. Written criteria:
    1. eligible = the methods whose bias is within +/- BIAS_LIMIT % of the actual units; when none is, the methods
       within BIAS_LIMIT points of the smallest bias any method reaches (said in the reason: the forecast of that
       class is biased); when the class sold nothing, the simple method with the lowest MAE is used
    2. the lowest WAPE among the eligible wins
    3. but a model (gradient boosting / blend) must beat the best eligible simple method by MORE than MARGIN WAPE
       points - else that simple method is used.
    Returns ({class name: method}, {class name: reason})."""
    selection = frame[frame["period"] == "SELECTION"]
    chosen, why = {}, {}
    for index, name in enumerate(CLASSES):
        rows = selection[selection["class"] == index]
        if rows.empty:
            chosen[name], why[name] = FALLBACK, "no product of this class in the selection period: the fallback rule"
            continue
        scores = {m: metrics(rows["actual"], rows[m]) for m in METHODS}
        if scores[MA12]["wape_pct"] is None:
            chosen[name] = min(SIMPLE, key=lambda m: scores[m]["mae"])
            why[name] = "no units sold in the selection period: the simple method with the lowest MAE"
            continue
        eligible = [m for m in METHODS if abs(scores[m]["bias_pct"]) <= BIAS_LIMIT]
        if not eligible:                                    # none within the limit: the least biased ones
            least = min(abs(scores[m]["bias_pct"]) for m in METHODS)
            eligible = [m for m in METHODS if abs(scores[m]["bias_pct"]) <= least + BIAS_LIMIT]
        best = min(eligible, key=lambda m: scores[m]["wape_pct"])
        simple = [m for m in eligible if m in SIMPLE]
        best_simple = min(simple, key=lambda m: scores[m]["wape_pct"]) if simple else None
        told = lambda m: f"{m}: WAPE {scores[m]['wape_pct']:.1f} %, bias {scores[m]['bias_pct']:+.1f} %"  # noqa: E731
        biased = "" if abs(scores[eligible[0]]["bias_pct"]) <= BIAS_LIMIT or any(
            abs(scores[m]["bias_pct"]) <= BIAS_LIMIT for m in eligible) else (
            f"; NO method is within the bias limit of {BIAS_LIMIT:g} % for this class - the least biased were compared")
        if best in MODELS and best_simple and scores[best_simple]["wape_pct"] - scores[best]["wape_pct"] <= MARGIN:
            chosen[name] = best_simple
            why[name] = (f"{told(best_simple)} - the best model is not more than {MARGIN:g} point better "
                         f"({told(best)}){biased}")
        elif best in MODELS:
            chosen[name] = best
            why[name] = f"{told(best)} - the best eligible simple method: " + (
                told(best_simple) if best_simple else "none within the bias limit") + biased
        else:
            chosen[name] = best
            models = [m for m in eligible if m in MODELS]
            why[name] = f"{told(best)} - the best eligible model: " + (
                told(min(models, key=lambda m: scores[m]["wape_pct"])) if models else "none within the bias limit"
            ) + biased
    return chosen, why


def system_forecast(methods, classes, chosen):
    """The selected system: per product the forecast of the method chosen for its class (any array shape whose
    first axis is the products). methods = {method: values}; classes = class index per product."""
    out = np.zeros_like(next(iter(methods.values())), dtype=float)
    for index, name in enumerate(CLASSES):
        pick = classes == index
        out[pick] = methods[chosen[name]][pick]
    return out


def add_system(frame, chosen):
    """The backtest rows with the column 'system' = the forecast of the method chosen for the row's class."""
    frame = frame.copy()
    frame["system"] = 0.0
    for index, name in enumerate(CLASSES):
        pick = frame["class"] == index
        frame.loc[pick, "system"] = frame.loc[pick, chosen[name]]
    return frame


def base_range(forecast, q10, q90):
    """The range before calibration: the 10 % / 90 % quantile models around the forecast (low <= forecast <= high);
    each side is never closer than the square root of the forecast (a count's usual spread; the low side not under
    0), so a forecast outside the quantile models still has two sides that can be stretched."""
    forecast = np.asarray(forecast, dtype=float)
    spread = np.sqrt(np.clip(forecast, 0.01, None))
    return np.clip(np.minimum(q10, forecast - spread), 0, None), np.maximum(q90, forecast + spread)


def side_scores(actual, forecast, low, high):
    """(down, up) per value: how far the low / the high side of the base range would have had to be stretched to
    just hold the actual - 0 when the actual is on the other side of the forecast, 1 = exactly at the base range's
    end, 2 = twice as far. (forecast.needed_factor, kept apart per side: a month that sold nothing is always held
    by a low end of 0, so one factor for both sides is set by those months and never widens the HIGH side.)"""
    actual, forecast = np.asarray(actual, dtype=float), np.asarray(forecast, dtype=float)
    below, above = forecast - actual, actual - forecast
    low_side, high_side = forecast - low, high - forecast
    down = np.where(below > 0, np.where(low_side > 0, below / np.where(low_side > 0, low_side, 1), np.inf), 0.0)
    up = np.where(above > 0, np.where(high_side > 0, above / np.where(high_side > 0, high_side, 1), np.inf), 0.0)
    return down, up


def range_scores(frame):
    """({class name: {"down" / "up": {(cutoff, h): scores}}}, down and up of every row) of the selected system
    (the 'system' column of the backtest rows)."""
    low, high = base_range(frame["system"].to_numpy(), frame["q10"].to_numpy(), frame["q90"].to_numpy())
    down, up = side_scores(frame["actual"].to_numpy(), frame["system"].to_numpy(), low, high)
    scores = {name: {"down": {}, "up": {}} for name in CLASSES}
    keyed = frame[["class", "cutoff", "h"]].assign(down=down, up=up).groupby(["class", "cutoff", "h"])
    for (cls, cutoff, h), values in keyed:
        if cls >= 0:
            scores[CLASSES[cls]]["down"][(int(cutoff), int(h))] = values["down"].to_numpy()
            scores[CLASSES[cls]]["up"][(int(cutoff), int(h))] = values["up"].to_numpy()
    return scores, down, up


def side_share(pct):
    """A range with target pct % leaves (100 - pct) / 2 % below its low end and as much above its high end: each
    side is set to hold 90 % (80 % range) or 97.5 % (95 % range) of the earlier actuals."""
    return 100 - (100 - pct) / 2


def held_width(scores, t, share):
    """{h: factor or None} of ONE side for a forecast made at month t, the way forecast.calibrate() does it for
    items: only the scores KNOWN at t (made at s for h months ahead with s + h <= t; a later one is never read);
    per month ahead when forecast.MIN_CAL_MONTHS cutoffs are known for it, else all months ahead together; the
    careful small-sample rank of forecast.held_share (None = too few scores)."""
    known = {key: values for key, values in scores.items() if key[0] + key[1] <= t}
    enough = len({s for s, _ in known}) >= sales.MIN_CAL_MONTHS
    together = sales.held_share(np.concatenate(list(known.values())), share) if enough else None
    out = {}
    for h in range(1, HORIZON + 1):
        own = [values for (s, hh), values in known.items() if hh == h]
        factor = sales.held_share(np.concatenate(own), share) if len(own) >= sales.MIN_CAL_MONTHS else None
        out[h] = factor if factor is not None else together
    return out


def widths_at(scores, t):
    """The width factors of a forecast made at month t, from the errors known at t only:
    {class: {pct: {h: (low factor, high factor) or None}}}. A class without enough errors of its own uses all
    classes together; None = not enough errors at all (the range stays as the quantile models gave it, no 95 %
    range). The 95 % factors are never under the 80 % ones."""
    pooled = {"down": {}, "up": {}}
    for per_class in scores.values():
        for side in pooled:
            for key, values in per_class[side].items():
                pooled[side][key] = np.concatenate([pooled[side][key], values]) if key in pooled[side] else values
    out = {}
    for name in CLASSES:
        out[name] = {}
        for pct in LEVELS:
            sides = {}
            for side in ("down", "up"):
                own = held_width(scores[name][side], t, side_share(pct))
                rest = held_width(pooled[side], t, side_share(pct))
                sides[side] = {h: own[h] if own[h] is not None else rest[h] for h in range(1, HORIZON + 1)}
            out[name][pct] = {h: None if sides["down"][h] is None or sides["up"][h] is None
                              else (sides["down"][h], sides["up"][h]) for h in range(1, HORIZON + 1)}
        for h in range(1, HORIZON + 1):
            w80, w95 = out[name][80][h], out[name][95][h]
            out[name][95][h] = None if w80 is None or w95 is None else (max(w80[0], w95[0]), max(w80[1], w95[1]))
    return out


def stretch(forecast, low, high, factors):
    """The range with its low distance x factors[0] and its high distance x factors[1] (never below 0)."""
    return np.clip(forecast - factors[0] * (forecast - low), 0, None), forecast + factors[1] * (high - forecast)


def coverage_cells(frame, down, up, widths):
    """The test of the ranges on the FINAL_TEST rows with the widths given (set before the final test).
    {(segment type, segment, pct, h): cell}; h = 0 = all months ahead; cell: hits / tested (all product-months),
    hits_sold / tested_sold (only the product-months that SOLD something - a month with actual 0 is held by any
    range that starts at 0), below / above (actuals under the low / over the high end), months (target months),
    width (sum of the widths), changed (a factor was not exactly 1: the calibration did something)."""
    test = frame["period"].to_numpy() == "FINAL_TEST"
    cls, ahead, target = frame["class"].to_numpy(), frame["h"].to_numpy(), frame["target"].to_numpy()
    f, actual = frame["system"].to_numpy(), frame["actual"].to_numpy()
    low, high = base_range(f, frame["q10"].to_numpy(), frame["q90"].to_numpy())
    cells = {}
    for kind, segment in [("OVERALL", "all products")] + [("VOLUME_CLASS", name) for name in CLASSES]:
        for pct in LEVELS:
            for h in range(HORIZON + 1):
                cells[(kind, segment, pct, h)] = {"hits": 0, "tested": 0, "hits_sold": 0, "tested_sold": 0,
                                                  "below": 0, "above": 0, "months": set(), "width": 0.0,
                                                  "changed": False}
    for index, name in enumerate(CLASSES):
        for pct in LEVELS:
            for h in range(1, HORIZON + 1):
                factors = widths[name][pct][h]
                pick = test & (cls == index) & (ahead == h)
                if factors is None or not pick.any():
                    continue
                lo, hi = stretch(f[pick], low[pick], high[pick], factors)
                below, above = down[pick] > factors[0], up[pick] > factors[1]
                held, sold = ~below & ~above, actual[pick] > 0
                for key in (("OVERALL", "all products", pct, 0), ("OVERALL", "all products", pct, h),
                            ("VOLUME_CLASS", name, pct, 0), ("VOLUME_CLASS", name, pct, h)):
                    cell = cells[key]
                    cell["hits"] += int(held.sum())
                    cell["tested"] += int(pick.sum())
                    cell["hits_sold"] += int((held & sold).sum())
                    cell["tested_sold"] += int(sold.sum())
                    cell["below"] += int(below.sum())
                    cell["above"] += int(above.sum())
                    cell["months"].update(int(v) for v in np.unique(target[pick]))
                    cell["width"] += float((hi - lo).sum())
                    # a factor that is 1.000 to three decimals changed nothing worth the word "calibrated"
                    cell["changed"] = cell["changed"] or any(abs(factor - 1) >= 0.0005 for factor in factors)
    return cells


def metric_rows(frame, chosen, months, data_to, run_at):
    """The ml_demand_models rows: every method (and the selected system) per period and segment."""
    rows = []
    methods = list(METHODS) + [SYSTEM]
    column = lambda method: "system" if method == SYSTEM else method            # noqa: E731
    for period in ("SELECTION", "FINAL_TEST"):
        part = frame[frame["period"] == period]
        if part.empty:
            continue
        span = {"period_from_month": month_name(months[int(part["target"].min())]),
                "period_to_month": month_name(months[int(part["target"].max())]),
                "first_cutoff": as_date(cutoff_date(months, int(part["cutoff"].min()))),
                "last_cutoff": as_date(cutoff_date(months, int(part["cutoff"].max())))}
        segments = [("OVERALL", "all products", part)]
        segments += [("HORIZON", str(h), part[part["h"] == h]) for h in range(1, HORIZON + 1)]
        segments += [("FAMILY", family, values) for family, values in part.groupby("family")]
        segments += [("VOLUME_CLASS", name, part[part["class"] == index]) for index, name in enumerate(CLASSES)]
        segments.append(("TOTAL", "company total per month",
                         part.groupby(["cutoff", "h"])[["actual"] + [column(m) for m in methods]].sum()))
        for kind, segment, values in segments:
            n_months = int((values.index.get_level_values("cutoff") + values.index.get_level_values("h")).nunique()
                           if kind == "TOTAL" else values["target"].nunique())
            for method in methods:
                got = metrics(values["actual"], values[column(method)])
                is_chosen = (chosen.get(segment) == method) if kind == "VOLUME_CLASS" else method == SYSTEM
                rounded = lambda key, digits: None if got[key] is None else round(got[key], digits)  # noqa: E731
                rows.append({"method": method, "method_kind": KIND[method], "period": period, "segment_type": kind,
                             "segment": segment, "n_values": got["n_values"], "n_months": n_months,
                             "actual_units": round(got["actual_units"], 1),
                             "forecast_units": round(got["forecast_units"], 1), "mae": rounded("mae", 3),
                             "wape_pct": rounded("wape_pct", 2), "bias_units": rounded("bias_units", 3),
                             "bias_pct": rounded("bias_pct", 2), "chosen": "Y" if is_chosen else "N", **span,
                             "data_to": data_to, "run_at": run_at})
    for i, row in enumerate(rows, start=1):
        row["model_row_id"] = i
    return rows


def coverage_rows(cells, final_widths, months, calibrated_to, data_to, run_at):
    """The ml_demand_coverage rows from the tested cells and the widths of the forecast that is written."""
    rows = []
    for (kind, segment, pct, h), cell in cells.items():
        tested = sorted(cell["months"])
        share = sales.observed_pct(cell["hits"], cell)
        sold = sales.observed_pct(cell["hits_sold"], {"tested": cell["tested_sold"], "months": cell["months"]})
        factors = final_widths[segment][pct].get(h) if kind == "VOLUME_CLASS" and h else None
        rows.append({"coverage_id": len(rows) + 1, "segment_type": kind, "segment": segment, "interval_pct": pct,
                     "months_ahead": h, "hits": cell["hits"], "tested": cell["tested"],
                     "tested_months": len(tested), "coverage_pct": share,
                     "hits_sold": cell["hits_sold"], "tested_sold": cell["tested_sold"], "coverage_sold_pct": sold,
                     "below_low": cell["below"], "above_high": cell["above"],
                     "enough_data": "Y" if share is not None else "N",
                     "calibrated": "Y" if cell["tested"] and cell["changed"] else "N",
                     "avg_width_units": round(cell["width"] / cell["tested"], 2) if cell["tested"] else None,
                     "low_factor": None if factors is None else round(factors[0], 3),
                     "high_factor": None if factors is None else round(factors[1], 3),
                     "tested_from_month": month_name(months[tested[0]]) if tested else None,
                     "tested_to_month": month_name(months[tested[-1]]) if tested else None,
                     "widths_from_errors_to": month_name(months[calibrated_to]),
                     "data_to": data_to, "run_at": run_at})
    return rows


def ordered_bounds(forecast, low, high, low95, high95):
    """The five values rounded to 1 decimal and in order: 0 <= low_95 <= low <= forecast <= high <= high_95
    (NaN in a 95 % bound = no 95 % range, kept as NaN)."""
    low95, high95 = np.asarray(low95, dtype=float), np.asarray(high95, dtype=float)
    f = np.round(np.clip(np.nan_to_num(forecast), 0, None), 1)
    lo = np.clip(np.minimum(np.round(np.nan_to_num(low), 1), f), 0, None)
    hi = np.maximum(np.round(np.nan_to_num(high), 1), f)
    lo95 = np.where(np.isnan(low95), np.nan, np.clip(np.minimum(np.round(low95, 1), lo), 0, None))
    hi95 = np.where(np.isnan(high95), np.nan, np.maximum(np.round(high95, 1), hi))
    return f, lo, hi, lo95, hi95


def final_forecast(panel, chosen, widths, t=None):
    """The forecast of the months after cutoff t (default: the newest month) with the chosen methods and the widths
    given: products x HORIZON arrays (forecast, low, high, low95, high95) + the class and method per product."""
    t = len(panel["months"]) - 1 if t is None else t
    got = forecast_at(panel, t)
    classes = got["class"]
    f = system_forecast(got["methods"], classes, chosen)
    base_low, base_high = base_range(f, got["q10"], got["q90"])
    low, high = base_low.copy(), base_high.copy()
    low95, high95 = np.full(f.shape, np.nan), np.full(f.shape, np.nan)
    for index, name in enumerate(CLASSES):
        pick = classes == index
        for h in range(1, HORIZON + 1):
            column = (f[pick, h - 1], base_low[pick, h - 1], base_high[pick, h - 1])
            if widths[name][80][h] is not None:
                low[pick, h - 1], high[pick, h - 1] = stretch(*column, widths[name][80][h])
            if widths[name][95][h] is not None:
                low95[pick, h - 1], high95[pick, h - 1] = stretch(*column, widths[name][95][h])
    f, low, high, low95, high95 = ordered_bounds(f, low, high, low95, high95)
    return {"forecast": f, "low": low, "high": high, "low95": low95, "high95": high95, "class": classes,
            "known": got["known"], "rows": got["rows"],
            "method": np.array([chosen[CLASSES[c]] if c >= 0 else None for c in classes], dtype=object)}


# ------------------------------------------------------------------ the scenario
def trained_on(inputs, data_to, rows):
    """ml_run_log.trained_on, e.g. '31 complete calendar months Apr 2024 - Oct 2026 (invoiced units per finished
    product and calendar month, sales orders)'."""
    months = calendar_months(inputs["data_from"], data_to)
    if not len(months):
        return None
    return (f"{len(months)} complete calendar months {month_name(months[0])} - {month_name(months[-1])} "
            f"(invoiced units per finished product and calendar month, sales orders)")


def dataset_csv(panel):
    """The monthly demand dataset: one row per product and calendar month from its first invoice on, zeros kept."""
    months, first = panel["months"], panel["first"]
    names = [str(p) for p in months]
    frame = pd.DataFrame(panel["y"], index=panel["ids"], columns=names)
    long = frame.reset_index().melt(id_vars="index", var_name="month", value_name="units")
    long = long.rename(columns={"index": "product_id"})
    position = {name: i for i, name in enumerate(names)}
    long = long[long["month"].map(position) >= long["product_id"].map(dict(zip(panel["ids"], first)))]
    long["product_code"] = long["product_id"].map(panel["master"]["product_code"])
    long["product_family"] = long["product_id"].map(dict(zip(panel["ids"], panel["family"])))
    long["month_start"] = long["month"].map({str(p): p.start_time.date() for p in months})
    long["month_end"] = long["month"].map({str(p): p.end_time.date() for p in months})
    long["zero_month"] = np.where(long["units"] == 0, "Y", "N")
    return long.sort_values(["product_id", "month"])[
        ["product_id", "product_code", "product_family", "month", "month_start", "month_end", "units", "zero_month"]]


def training_csv(panel, cutoff):
    """The keys of the training rows of the model made at `cutoff`: product, the row's own cutoff date, months
    ahead, target month and target units (the features of a row are features(panel, its cutoff, h))."""
    _, target, keys = training_rows(panel, cutoff)
    months = panel["months"]
    ends = np.array([cutoff_date(months, i).date() for i in range(len(months))], dtype=object)
    names = np.array([str(p) for p in months], dtype=object)
    return pd.DataFrame({"product_id": panel["ids"][keys["row"]], "cutoff_date": ends[keys["cutoff"]],
                         "months_ahead": keys["h"], "target_month": names[keys["cutoff"] + keys["h"]],
                         "target_units": target})


def run(inputs, data_to, run_at, save_csv):
    """Audit and build the monthly demand, backtest every method, choose, calibrate and test the ranges, forecast.
    Returns ({table: rows}, metric, summary lines)."""
    months = calendar_months(inputs["data_from"], data_to)
    if len(months) < MIN_MONTHS:
        raise ValueError(f"The demand forecast needs at least {MIN_MONTHS} complete calendar months.")
    panel, audit = build_panel(inputs, months)
    n, last = len(months), len(months) - 1
    selection_to = n - FINAL_TEST_MONTHS - 1               # the last target month of the selection period

    frame = backtest(panel)
    chosen, why = choose(frame)                            # reads the SELECTION rows only
    frame = add_system(frame, chosen)
    scores, down, up = range_scores(frame)
    test_widths = widths_at(scores, selection_to)          # frozen before the final test: errors up to selection_to
    cells = coverage_cells(frame, down, up, test_widths)
    final_widths = widths_at(scores, last)                 # the forecast: every error known at the newest month
    got = final_forecast(panel, chosen, final_widths)

    master = panel["master"]
    inactive = ((master["is_active"].astype(str).str.upper() == "N").to_numpy() if "is_active" in master
                else np.zeros(len(panel["ids"]), dtype=bool))
    future = [months[-1] + h for h in range(1, HORIZON + 1)]
    version = f"{MODEL_VERSION}/{months[-1]}"
    train_cutoff = as_date(cutoff_date(months, last))
    described = master["product_description"] if "product_description" in master else None
    rows = []
    for i in np.flatnonzero(got["known"]):
        pid = panel["ids"][i]
        family = panel["family"][i]
        for h, month in enumerate(future, start=1):
            if inactive[i]:
                values, method, fallback = (0.0, 0.0, 0.0, None, None), INACTIVE_METHOD, "Y"
            else:
                values = (float(got["forecast"][i, h - 1]), float(got["low"][i, h - 1]),
                          float(got["high"][i, h - 1]), sales.units_value(got["low95"][i, h - 1]),
                          sales.units_value(got["high95"][i, h - 1]))
                method = got["method"][i]
                fallback = "Y" if method == FALLBACK else "N"
            rows.append({"forecast_id": len(rows) + 1, "product_id": int(pid),
                         "product_code": master["product_code"].get(pid),
                         "product_description": None if described is None else described.get(pid),
                         "product_family": None if family == NO_FAMILY else family,
                         "forecast_month": month_name(month), "month_start": month.start_time.date(),
                         "month_end": month.end_time.date(), "months_ahead": h,
                         "forecast_units": values[0], "low_units": values[1], "high_units": values[2],
                         "low_units_95": values[3], "high_units_95": values[4],
                         "volume_class": CLASSES[got["class"][i]], "method": method, "is_fallback": fallback,
                         "model_version": version, "train_cutoff": train_cutoff, "data_to": data_to,
                         "run_at": run_at})

    model_rows = metric_rows(frame, chosen, months, data_to, run_at)
    coverage = coverage_rows(cells, final_widths, months, selection_to, data_to, run_at)
    save_csv(dataset_csv(panel), "demand_monthly_units.csv")
    save_csv(training_csv(panel, last), "demand_training_rows.csv")
    save_csv(pd.DataFrame(model_rows).drop(columns=["data_to", "run_at"]), "demand_model_comparison.csv")

    summary = summary_lines(panel, audit, frame, chosen, why, model_rows, cells, got, inactive, inputs, data_to)
    system_final = next((r for r in model_rows if r["method"] == SYSTEM and r["period"] == "FINAL_TEST"
                         and r["segment_type"] == "OVERALL"), None)
    return ({TABLE: rows, MODELS_TABLE: model_rows, COVERAGE_TABLE: coverage},
            ("final test WAPE % (selected system, product-months)", system_final and system_final["wape_pct"]),
            summary)


def summary_lines(panel, audit, frame, chosen, why, model_rows, cells, got, inactive, inputs, data_to):
    """The lines run_ml.py prints and logs: the audit, the periods, the comparison, the choice, the ranges."""
    months = panel["months"]
    n = len(months)
    name = lambda i: month_name(months[int(i)])                                 # noqa: E731
    selection, final = frame[frame["period"] == "SELECTION"], frame[frame["period"] == "FINAL_TEST"]
    lines = [
        f"target: units invoiced per finished product and CALENDAR month (by invoice date), {HORIZON} months ahead "
        f"({month_name(months[-1] + 1)} .. {month_name(months[-1] + HORIZON)}); train cutoff "
        f"{day_text(cutoff_date(months, n - 1))}, data {day_text(inputs.get('data_from'))} .. {day_text(data_to)}",
        f"audit: {audit['lines']:,} invoice / note lines -> {audit['demand_lines']:,} demand lines, "
        f"{audit['units_in_months']:,.0f} units in {n} complete calendar months {audit['month_from']} .. "
        f"{audit['month_to']} (months without any invoice: {', '.join(audit['missing_months']) or 'none'}; lines "
        f"outside the complete months: {audit['lines_outside_months']:,}); "
        f"{audit['products']:,} products, {audit['product_months']:,} product-months from each product's first "
        f"invoice on, {audit['zero_share_pct']} % of them explicit zeros",
        f"audit: left out - credit notes {audit['credit_note_lines']:,} lines / {audit['credit_note_units']:,.0f} "
        f"units, debit notes {audit['debit_note_lines']:,} / {audit['debit_note_units']:,.0f}, goods lines without "
        f"a product {audit['no_product_lines']:,} / {audit['no_product_units']:,.0f} units, lines without units "
        f"(services) {audit['no_unit_lines']:,}, not a finished product {audit['not_finished_lines']:,}; negative "
        f"invoice lines {audit['negative_invoice_lines']:,}, negative months set to 0: {audit['negative_months']:,}; "
        f"line ids loaded twice {audit['repeated_line_ids']:,}, look-alike lines (kept) "
        f"{audit['look_alike_lines']:,}",
    ]
    counts = np.bincount(got["class"][got["known"]], minlength=len(CLASSES))
    lines.append("products at the train cutoff: " + ", ".join(f"{c} {int(k):,}" for c, k in zip(CLASSES, counts))
                 + f"; inactive in the item master (forecast 0): {int((inactive & got['known']).sum()):,}")
    if len(selection) and len(final):
        lines.append(
            f"periods: models train on rows from cutoff {name(MIN_ORIGIN)} on; rolling cutoffs "
            f"{name(frame['cutoff'].min())} .. {name(frame['cutoff'].max())} ({frame['cutoff'].nunique()} cutoffs, "
            f"each trained on the months up to it only); SELECTION = target months {name(selection['target'].min())}"
            f" .. {name(selection['target'].max())} ({len(selection):,} product-months); FINAL TEST = target months "
            f"{name(final['target'].min())} .. {name(final['target'].max())} ({len(final):,} product-months), not "
            f"used to choose a method or to set a tested range")
    by = {(r["method"], r["period"], r["segment_type"], r["segment"]): r for r in model_rows}
    shown = lambda r: ("no values" if r is None or not r["n_values"] else                 # noqa: E731
                       f"MAE {r['mae']:.2f}, WAPE "
                       + (f"{r['wape_pct']:.1f} %" if r["wape_pct"] is not None else "n/a (no units)") + ", bias "
                       + (f"{r['bias_pct']:+.1f} %" if r["bias_pct"] is not None else "n/a"))
    # how much is behind a number: the values AND the different months they come from (the same month is forecast
    # from up to 6 cutoffs, so the values of the company total are few months counted several times)
    for period in ("SELECTION", "FINAL_TEST"):
        overall = by.get((SYSTEM, period, "OVERALL", "all products"))
        total = by.get((SYSTEM, period, "TOTAL", "company total per month"))
        if overall and total:
            few = "" if total["n_months"] >= sales.MIN_TESTED_MONTHS and total["n_values"] >= sales.MIN_TESTED else (
                " - too few to rely on the company-total numbers")
            lines.append(f"{period} sample: {overall['n_values']:,} product-months and {total['n_values']} monthly "
                         f"company totals, both from only {total['n_months']} different target months (a month is "
                         f"forecast from several cutoffs and counted each time){few}")
        for method in list(METHODS) + [SYSTEM]:
            lines.append(
                f"{period} all products - {method}: {shown(by.get((method, period, 'OVERALL', 'all products')))}"
                f"; company total per month: {shown(by.get((method, period, 'TOTAL', 'company total per month')))}")
    for cls in CLASSES:
        lines.append(f"chosen for {cls}: {chosen[cls]} ({why[cls]}); final test: "
                     f"{shown(by.get((chosen[cls], 'FINAL_TEST', 'VOLUME_CLASS', cls)))}")
    told = lambda cell: (sales.said(cell["hits"], cell) + "; of those that sold: " + sales.said(      # noqa: E731
        cell["hits_sold"], {"tested": cell["tested_sold"], "months": cell["months"]}))
    for pct in LEVELS:
        cell = cells[("OVERALL", "all products", pct, 0)]
        lines.append(f"ranges, {pct} % target, final test ({len(cell['months'])} different target months; widths "
                     f"from errors up to {name(n - FINAL_TEST_MONTHS - 1)}): all product-months {told(cell)}; "
                     f"actuals over the high end {cell['above']:,}, under the low end {cell['below']:,}")
        lines.append(f"ranges, {pct} % target, by months ahead: " + "; ".join(
            f"{h}: {told(cells[('OVERALL', 'all products', pct, h)])}" for h in range(1, HORIZON + 1)))
        lines.append(f"ranges, {pct} % target, by class: " + "; ".join(
            f"{c}: {told(cells[('VOLUME_CLASS', c, pct, 0)])}" for c in CLASSES))
    lines.append("a range's 80 % / 95 % is its target; the numbers above are how often it held PAST actuals - no "
                 "guarantee for a future month and no probability for one product")
    return lines
