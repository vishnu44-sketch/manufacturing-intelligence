"""The ML step (ml/) and the Insights API - on tiny fake frames, never a real MySQL write.

- 10-Dec: the forecast's ranges - the rolling backtest reads no later month, the widths of a forecast come only from
  errors known before it, hits / tested / observed coverage (no percentage for a small sample), the 95 % range is
  never narrower than the 80 % one, the point forecast is the model's own (calibration does not touch it)
- each scenario's core function: the forecast, the risk score, the customer groups, (25-Nov, replaces the product
  pairs) the cross-sell market-basket analysis: invoice_baskets(), build_rules() support / confidence / lift / score
  and its thresholds, top_n() with the stock filter, split_date(), score(), backtest() and run() (two tables) - and
  (25-Nov, replaces the stock run-out) the raw-material reorder plan: material_type(), the plan formulas
  (reorder point, safety stock, reorder quantity, priorities), complete_months() and a small made-up ledger through
  backtest / run (three tables)
- the runner writes only ml_* tables inside ss_gold (anything else is refused before a statement runs); a scenario
  may give {MlTable: rows}; the retired tables (ml_stock_runout, ml_product_pairs ...) are dropped on every write
- /api/insights: sign-in needed, ready=false before the first run, the full shape with fake rows, and
  ?cross_sell=<product code> (one product's top 5 suggestions)
"""
import datetime
from contextlib import contextmanager
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from ml import cross_sell, customer_risk, db, demand_forecast, forecast, reorder_plan, run_ml, segments
from portal import insights
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

DATA_TO = datetime.date(2026, 10, 31)


# ------------------------------------------------------------------ forecast (24-Nov: one multivariate model)
def _sales_data(products=12, customers=5, seed=7, last_day="2026-10-20"):
    """30 complete sales months (May 2024 .. Oct 2026) of invoice lines: every product sold every day to one of the
    customers, units with a March peak; the calendar of those days; products in 2 categories; customers."""
    days = pd.date_range("2024-04-21", last_day)
    rng = np.random.default_rng(seed)
    n = len(days) * products
    month = np.repeat(days.month, products)
    units = rng.poisson(5, n) * (1 + 0.5 * (month == 3)) * np.tile(np.arange(1, products + 1), len(days))
    lines = pd.DataFrame({"invoice_date": np.repeat(days, products),
                          "product_id": np.tile(np.arange(1, products + 1), len(days)),
                          "customer_id": rng.integers(1, customers + 1, n),
                          "net_quantity": units.astype(float),
                          "net_taxable_value": units * 1000.0})
    lines["so_date"] = lines["invoice_date"] - pd.Timedelta(days=7)
    start = [pd.Timestamp(d.year, d.month, 21) - pd.DateOffset(months=0 if d.day >= 21 else 1) for d in days]
    calendar = pd.DataFrame({"full_date": days, "sales_period_start": start})
    calendar["sales_period_end"] = [s + pd.DateOffset(months=1) - pd.Timedelta(days=1) for s in start]
    calendar["sales_month"] = calendar["sales_period_end"].dt.strftime("%b %Y")
    product_frame = pd.DataFrame({"product_id": range(1, products + 1),
                                  "product_code": [f"FG{i:05d}" for i in range(1, products + 1)],
                                  "product_description": [f"Item {i}" for i in range(1, products + 1)],
                                  "product_category": ["Pumps" if i % 2 else "Motors" for i in range(1, products + 1)]})
    customer_frame = pd.DataFrame({"customer_id": range(1, customers + 1),
                                   "customer_code": [f"C{i:04d}" for i in range(1, customers + 1)],
                                   "customer_name": [f"Customer {i}" for i in range(1, customers + 1)]})
    orders = pd.DataFrame({"so_number": [1], "order_date": [pd.Timestamp("2026-10-15")], "customer_id": [1],
                           "product_id": [1], "status": ["Open"], "quantity": [40.0], "total_amount": [40_000.0]})
    return {"lines": lines, "calendar": calendar, "products": product_frame, "customers": customer_frame,
            "orders": orders, "data_from": datetime.date(2024, 4, 21)}


def test_forecast_months_come_from_the_calendar_and_go_on_past_its_end():
    calendar = pd.DataFrame({"full_date": [datetime.date(2026, 11, 1)], "sales_month": ["Nov 2026"],
                             "sales_period_start": [datetime.date(2026, 10, 21)],
                             "sales_period_end": [datetime.date(2026, 11, 20)]})
    assert forecast.HORIZON == 6
    assert [m[0] for m in forecast.next_months(calendar, pd.Timestamp("2026-10-20"))] == [
        "Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027", "Mar 2027", "Apr 2027"]
    months = forecast.next_months(calendar, pd.Timestamp("2026-10-20"), 12)
    assert [m[0] for m in months][-1] == "Oct 2027"
    assert months[1][1] == pd.Timestamp("2026-11-21") and months[2][2] == pd.Timestamp("2027-01-20")
    assert months[-1][1:] == (pd.Timestamp("2027-09-21"), pd.Timestamp("2027-10-20"))


def test_the_helpers_of_the_multivariate_forecast():
    y = np.array([[0, 0, 10, 10, 10, 10, 10, 10.0], [5, 5, 5, 0, 0, 0, 0, 0.0], [0, 0, 0, 0, 0, 0, 0, 0.0]])
    assert forecast.active(y, 7, months=3).tolist() == [True, False, False]          # sold in the last 3 months
    assert forecast.active(y, 7).tolist() == [True, True, False]                     # ... in the last 12
    assert forecast.baseline(y, 7)[0].tolist() == [10.0] * forecast.HORIZON           # the average of 6 months
    assert forecast.wape([10, 10], [12, 8]) == 20.0 and forecast.mape([10, 0], [12, 3]) == 20.0
    units = np.array([[2, 2, 0, 0.0], [0, 0, 0, 0.0]])
    inr = np.array([[200, 220, 0, 0.0], [0, 0, 0, 0.0]])
    assert forecast.unit_price(units, inr, 3).tolist() == [105.0, 0.0]               # INR per unit; none sold: 0
    # newcomers: the company's sales that the items active before do not explain (new items + unknown ones)
    company = np.array([10, 10, 25.0])
    items = np.array([[10, 10, 10.0], [0, 0, 10.0]])
    assert forecast.newcomers(items, company, 2).tolist() == [10.0, 0.0, 15.0]
    X = forecast.features({"y": items, "other": items, "first": np.array([0, 2]), "breadth": items,
                           "orders": items, "company": company, "month_of_year": np.array([5, 6, 7])}, 2, 1)
    assert X.shape == (2, 19) and X[0, 0] == 10.0 and X[1, 10] == 0                  # last month; months selling


SAVED = {}           # the CSV frames the shared run saved: {file name: frame}
FEW_ROUNDS = 40      # boosting rounds in these tests (300 in the real run): the made-up data is tiny


@pytest.fixture(scope="module")
def forecast_run():
    """ONE run of the forecast on the made-up data (10-Dec: the rolling backtest trains the model for 16 origin
    months, so the tests share it, with fewer boosting rounds): (inputs, {table: rows}, metric, summary)."""
    inputs = _sales_data()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(forecast, "MAX_ITER", FEW_ROUNDS)
        return (inputs, *forecast.run(inputs, datetime.date(2026, 10, 31), datetime.datetime(2026, 11, 24),
                                      lambda frame, name: SAVED.update({name: frame})))


def test_the_run_gives_6_months_of_the_total_every_product_and_every_customer(forecast_run):
    """30 complete sales months of 12 products and 5 customers: 6 TOTAL rows, then 6 months of every product (units
    and INR), then 6 months of every customer (INR) - each row inside its range; the backtest is in the summary."""
    inputs, tables, metric, summary = forecast_run
    assert list(tables) == [forecast.TABLE, forecast.COVERAGE_TABLE] == forecast.TABLES
    rows = tables[forecast.TABLE]
    total = [r for r in rows if r["level"] == "TOTAL"]
    product = [r for r in rows if r["level"] == "PRODUCT"]
    customer = [r for r in rows if r["level"] == "CUSTOMER"]
    assert [r["horizon_months"] for r in total] == list(range(1, 7))
    assert (total[0]["sales_month"], total[-1]["sales_month"]) == ("Nov 2026", "Apr 2027")
    assert len(product) == 12 * 6 and len({r["product_id"] for r in product}) == 12
    assert len(customer) == 5 * 6 and {r["customer_name"] for r in customer} == {f"Customer {i}" for i in range(1, 6)}
    assert all(0 <= r["low_inr"] <= r["forecast_inr"] <= r["high_inr"] for r in rows)
    assert all(0 <= r["low_units"] <= r["forecast_units"] <= r["high_units"] for r in total + product)
    assert all(r.get("forecast_units") is None for r in customer)                   # customers: INR only
    # the biggest product (FG00012 sells 12 x the first) gets the most units; the total = the products + newcomers
    by_product = {}
    for r in product:
        by_product[r["product_code"]] = by_product.get(r["product_code"], 0) + r["forecast_units"]
    assert max(by_product, key=by_product.get) == "FG00012"
    assert abs(sum(r["forecast_units"] for r in product if r["horizon_months"] == 1) - total[0]["forecast_units"]) \
        < 0.05 * total[0]["forecast_units"]
    assert [r["forecast_id"] for r in rows] == list(range(1, len(rows) + 1))
    assert metric[0] == "backtest MAPE % (company total, last 6 months)" and metric[1] < 25
    assert any(line.startswith("backtest product units: 6-month total per item WAPE") for line in summary)
    assert any("rule" in line for line in summary) and "Apr 2027" in summary[-1]
    assert {(r["train_from_month"], r["train_to_month"], r["train_months"]) for r in rows} == {
        ("May 2024", "Oct 2026", 30)}
    assert summary[0].startswith("trained on 30 complete sales months (May 2024 .. Oct 2026); forecast 6 months")
    assert forecast.trained_on(inputs, DATA_TO, rows).startswith("30 complete sales months May 2024 - Oct 2026 (units")
    assert all(set(r) <= set(forecast.TABLE.column_names) for r in rows)          # every value has its column


# ------------------------------------------------------------------ the forecast's ranges (10-Dec)
def test_the_95_range_is_never_narrower_than_the_80_range(forecast_run):
    """Every row: low_95 <= low <= forecast <= high <= high_95, in INR and (TOTAL, PRODUCT) in units; the customers
    have no unit range. The summary names both ranges as targets, never as a promise."""
    _, tables, _, summary = forecast_run
    rows = tables[forecast.TABLE]
    assert all(r["low_inr_95"] <= r["low_inr"] <= r["forecast_inr"] <= r["high_inr"] <= r["high_inr_95"] for r in rows)
    with_units = [r for r in rows if r["level"] != "CUSTOMER"]
    assert all(r["low_units_95"] <= r["low_units"] <= r["forecast_units"] <= r["high_units"] <= r["high_units_95"]
               for r in with_units)
    assert any(r["high_inr_95"] > r["high_inr"] for r in rows)                   # ... and really wider somewhere
    assert all(r.get("low_units_95") is None and r.get("high_units_95") is None
               for r in rows if r["level"] == "CUSTOMER")
    text = " ".join(summary).lower()
    assert "95 %:" in summary[-1] and "target" in text and "no guarantee" in text
    assert "confidence" not in text and "range held the actual" not in text      # the old one-backtest line is gone


def test_the_point_forecast_is_the_models_own_whatever_the_ranges_are(forecast_run, monkeypatch):
    """Calibration changes low / high only: forecast_units / forecast_inr of the run are exactly what the model
    gives for the newest month (forecast_all), and the backtest errors are those of the 6-month backtest alone."""
    monkeypatch.setattr(forecast, "MAX_ITER", FEW_ROUNDS)
    inputs, tables, metric, summary = forecast_run
    months = forecast.monthly_sales(inputs["lines"], inputs["calendar"], inputs["data_from"], DATA_TO)
    complete = months[months["complete"]].reset_index(drop=True)
    product_units, customer, company_units = forecast.build_panels(inputs, complete)
    company = complete["net_sales_inr"].to_numpy(dtype=float)
    got = forecast.forecast_all(product_units, customer, company, company_units, len(complete) - 1)
    rows = tables[forecast.TABLE]
    assert [r["forecast_inr"] for r in rows if r["level"] == "TOTAL"] == [db.money(v) for v in got["total_inr"]]
    by_product = {(r["product_id"], r["horizon_months"]): r for r in rows if r["level"] == "PRODUCT"}
    by_customer = {(r["customer_id"], r["horizon_months"]): r for r in rows if r["level"] == "CUSTOMER"}
    for i, pid in enumerate(product_units["ids"]):
        for h in range(1, 7):
            assert by_product[(pid, h)]["forecast_units"] == round(float(got["units"][0][i, h - 1]), 1)
            assert by_product[(pid, h)]["forecast_inr"] == db.money(got["inr"][0][i, h - 1])
    for i, cid in enumerate(customer["ids"]):
        assert by_customer[(cid, 1)]["forecast_inr"] == db.money(got["customer"][0][i, 0])
    checks, totals = forecast.backtest(product_units, customer, company, company_units, len(complete))
    assert metric[1] == totals["INR"]["mape"]                    # the same backtest error as without the rolling
    assert any(f"WAPE {checks['product units']['wape_6m']} %" in line for line in summary)


def _panels(products=6, customers=3):
    inputs = _sales_data(products=products, customers=customers)
    months = forecast.monthly_sales(inputs["lines"], inputs["calendar"], inputs["data_from"], DATA_TO)
    complete = months[months["complete"]].reset_index(drop=True)
    product_units, customer, company_units = forecast.build_panels(inputs, complete)
    return product_units, customer, complete["net_sales_inr"].to_numpy(dtype=float), company_units


def test_a_rolling_forecast_reads_no_month_after_its_origin(monkeypatch):
    """The forecast made at origin month 20 is the same when every later month is changed (x 3 in all the model's
    inputs): the rolling backtest uses only data available at the origin. And the rolling origins are every month
    from ROLL_START to the one before the newest."""
    monkeypatch.setattr(forecast, "MAX_ITER", FEW_ROUNDS)
    product_units, customer, company, company_units = _panels()
    t = 20
    first = forecast.forecast_all(product_units, customer, company, company_units, t)

    def later_changed(array):
        array = np.array(array, dtype=float)
        array[..., t + 1:] *= 3
        return array
    for panel in (product_units, customer):
        for key in ("y", "other", "breadth", "group", "orders", "company"):
            if key in panel:
                panel[key] = later_changed(panel[key])
    again = forecast.forecast_all(product_units, customer, later_changed(company), later_changed(company_units), t)
    for key in ("units", "inr", "customer"):
        for part_a, part_b in zip(first[key], again[key]):
            assert np.array_equal(part_a, part_b), key
    assert np.array_equal(first["total_inr"], again["total_inr"])
    assert np.array_equal(first["total_units"], again["total_units"])
    assert np.array_equal(first["p_keep"], again["p_keep"]) and np.array_equal(first["c_keep"], again["c_keep"])
    origins = []
    monkeypatch.setattr(forecast, "forecast_all", lambda pu, cu, co, un, t: origins.append(t) or {"t": t})
    rolled = forecast.rolling_forecasts(product_units, customer, company, company_units, 30)
    assert origins == list(range(forecast.ROLL_START, 29)) == list(rolled) and rolled[20] == {"t": 20}


def test_needed_factor_and_stretch_count_a_hit_the_same_way():
    """needed_factor: how far the range would have had to reach; <= the factor used = a hit. stretch: the range
    with that factor - the forecast stays, the low end never goes under 0."""
    forecast_, low, high = np.array([10.0] * 6), np.array([6.0] * 6), np.array([18.0] * 6)
    actual = np.array([10.0, 6.0, 4.0, 18.0, 26.0, 0.0])
    needed = forecast.needed_factor(actual, forecast_, low, high)
    assert needed.tolist() == [0.0, 1.0, 1.5, 1.0, 2.0, 2.5]
    assert (needed <= 1).tolist() == ((actual >= low) & (actual <= high)).tolist()      # the plain range check
    low2, high2 = forecast.stretch(forecast_, low, high, 2.0)
    assert (low2[0], high2[0]) == (2.0, 26.0)
    assert (needed <= 2).tolist() == ((actual >= low2) & (actual <= high2)).tolist()
    assert forecast.stretch(forecast_, low, high, 5.0)[0].tolist() == [0.0] * 6           # never below 0
    # a side without any width: only the forecast itself is inside it
    assert forecast.needed_factor([3.0, 5.0, 5.0], [5.0, 5.0, 5.0], [5.0] * 3, [5.0] * 3).tolist()[:2] == [np.inf, 0.0]


def test_held_share_is_careful_with_a_small_sample():
    """The value that held 80 % / 95 % of the scores: the ceil((m + 1) x pct)-th smallest - 95 % needs 19 scores,
    80 % needs 4; None when there are too few or that score is inf."""
    assert forecast.held_share([1, 2, 3], 80) is None and forecast.held_share([4, 1, 3, 2], 80) == 4.0
    assert forecast.held_share(list(range(1, 19)), 95) is None           # 18 scores: no 95 % value
    assert forecast.held_share(list(range(1, 20)), 95) == 19.0 and forecast.held_share(list(range(1, 20)), 80) == 16.0
    assert forecast.held_share([1, 2, 3, np.inf], 80) is None and forecast.held_share([], 80) is None


def _scores(n_months=30, items=50, seed=1, total=False):
    """Made-up scores of every rolling origin s and month ahead h with s + h <= the newest month."""
    rng = np.random.default_rng(seed)
    return {(s, h): (rng.uniform(0.01, 0.1, 1) * h if total else rng.uniform(0, 2, items))
            for s in range(forecast.ROLL_START, n_months - 1) for h in range(1, 7) if s + h <= n_months - 1}


def test_the_widths_of_an_origin_come_only_from_errors_known_at_it():
    """calibrate(scores, t) reads only the errors of forecasts whose month is <= t: changing any later error (s + h
    > t) changes nothing; changing a known one does. For items and for the total."""
    for total in (False, True):
        scores = _scores(total=total)
        for t in (19, 23, 28):
            widths = forecast.calibrate(scores, t, total)
            later = {key: value * 50 if key[0] + key[1] > t else value for key, value in scores.items()}
            assert forecast.calibrate(later, t, total) == widths
            known = {key: value * 50 if key[0] + key[1] <= t else value for key, value in scores.items()}
            assert forecast.calibrate(known, t, total) != widths
    # too little is known: no width (the range is then not calibrated and not tested) - never an invented one
    assert forecast.calibrate(_scores(), forecast.ROLL_START + 1, False)[80] == {h: None for h in range(1, 7)}
    early = forecast.calibrate(_scores(total=True), forecast.ROLL_START + forecast.WARM_UP, True)
    assert early[80][1] is not None and early[80][6] is None            # 6 months ahead: only 1 error known yet
    # all months ahead together until MIN_CAL_MONTHS origins are known for a month ahead (items)
    few = forecast.calibrate(_scores(), forecast.ROLL_START + forecast.WARM_UP, False)
    assert few[80][5] == few[80][6] and few[80][1] != few[80][6]
    # 95 % is never under 80 %; the total is never under MIN_BAND
    for widths in (forecast.calibrate(_scores(), 29, False), forecast.calibrate(_scores(total=True), 29, True)):
        assert all(widths[95][h] >= widths[80][h] for h in range(1, 7))
    tiny = {key: value * 0.001 for key, value in _scores(total=True).items()}
    assert set(forecast.calibrate(tiny, 29, True)[80].values()) == {forecast.MIN_BAND}


def test_the_coverage_is_measured_on_months_that_did_not_set_the_width():
    """range_coverage: only the origins after the WARM_UP ones are tested, each with calibrate(.., its own month).
    So when every actual of the NEWEST month is far outside (score 99), no tested width changes - those forecasts
    just count as misses - while the widths of the next real forecast (calibrate at the newest month) do change."""
    n = 30
    scores = _scores(n)
    before = {"x": {key: value <= 1 for key, value in scores.items()}}
    sets = (("x", "PRODUCT", "UNITS", "units", False),)
    cells = _coverage(sets, {"x": scores}, before, n)
    first_tested = forecast.ROLL_START + forecast.WARM_UP
    for h in range(1, 7):                                   # counted by hand, straight from the definition
        hits = tested = 0
        for t in range(first_tested, n - 1):
            if t + h <= n - 1:
                width = forecast.calibrate(scores, t, False)[80][h]
                hits, tested = hits + int((scores[(t, h)] <= width).sum()), tested + 50
        assert (cells[("x", 80, h)]["hits"], cells[("x", 80, h)]["tested"]) == (hits, tested)
        assert cells[("x", 80, h)]["months"] == set(range(first_tested + h, n))
    assert cells[("x", 80, 0)]["hits"] == sum(cells[("x", 80, h)]["hits"] for h in range(1, 7))
    assert cells[("x", 80, 0)]["tested"] == sum(50 for t in range(first_tested, n - 1) for h in range(1, 7)
                                                if t + h <= n - 1)
    assert cells[("x", 80, 0)]["hits_before"] == sum(int((scores[(t, h)] <= 1).sum())
                                                     for t in range(first_tested, n - 1) for h in range(1, 7)
                                                     if t + h <= n - 1)
    assert cells[("x", 95, 0)]["hits"] > cells[("x", 80, 0)]["hits"]          # the wider range holds more
    assert 0.7 < cells[("x", 80, 0)]["hits"] / cells[("x", 80, 0)]["tested"] < 0.9      # close to its target
    shocked = {key: np.full(50, 99.0) if key[0] + key[1] == n - 1 else value for key, value in scores.items()}
    after = _coverage(sets, {"x": shocked}, before, n)
    for h in range(1, 7):                                   # the misses are exactly the newest month's forecasts
        newest = int((scores[(n - 1 - h, h)] <= forecast.calibrate(scores, n - 1 - h, False)[80][h]).sum())
        assert after[("x", 80, h)]["hits"] == cells[("x", 80, h)]["hits"] - newest
        assert after[("x", 80, h)]["tested"] == cells[("x", 80, h)]["tested"]
    assert forecast.calibrate(shocked, n - 2, False) == forecast.calibrate(scores, n - 2, False)
    assert forecast.calibrate(shocked, n - 1, False) != forecast.calibrate(scores, n - 1, False)


def _coverage(sets, scores, before, n):
    original = forecast.RANGE_SETS
    forecast.RANGE_SETS = sets
    try:
        return forecast.range_coverage(scores, before, n)
    finally:
        forecast.RANGE_SETS = original


def test_no_percentage_for_a_small_sample():
    """Under MIN_TESTED values, or under MIN_TESTED_MONTHS different months: hits and tested, but no percentage."""
    assert (forecast.MIN_TESTED, forecast.MIN_TESTED_MONTHS) == (20, 6)
    cell = lambda tested, months: {"tested": tested, "months": set(range(months))}       # noqa: E731
    assert forecast.observed_pct(8, cell(10, 10)) is None                  # 10 months of the total: too few values
    assert forecast.observed_pct(15_000, cell(17_000, 5)) is None          # many item-months, but of only 5 months
    assert forecast.observed_pct(16, cell(20, 6)) == 80
    assert forecast.observed_pct(32, cell(39, 10)) == 82                   # whole percent for a small sample
    assert forecast.observed_pct(1_234, cell(1_500, 10)) == 82.3
    assert forecast.said(8, cell(10, 10)) == "8 of 10 (too few to say a %)"
    assert forecast.said(1_234, cell(1_500, 10), " item-months") == "1,234 of 1,500 item-months = 82.3 %"
    assert forecast.said(0, cell(0, 0)) == "not tested"


def test_the_coverage_table_of_the_run(forecast_run):
    """ml_forecast_coverage: one row per level / measure, range (80, 95) and months ahead (0 = all, 1..6) = 70 rows;
    the company total has one value per month and month ahead - too few for a percentage per month ahead."""
    _, tables, _, summary = forecast_run
    rows = tables[forecast.COVERAGE_TABLE]
    assert [r["coverage_id"] for r in rows] == list(range(1, 71))
    assert all(set(r) == set(forecast.COVERAGE_TABLE.column_names) for r in rows)
    assert sorted({(r["level"], r["measure"]) for r in rows}) == [
        ("CUSTOMER", "INR"), ("PRODUCT", "INR"), ("PRODUCT", "UNITS"), ("TOTAL", "INR"), ("TOTAL", "UNITS")]
    assert {r["interval_pct"] for r in rows} == {80, 95} and {r["horizon_months"] for r in rows} == set(range(7))
    cell = {(r["level"], r["measure"], r["interval_pct"], r["horizon_months"]): r for r in rows}
    for r in rows:
        assert 0 <= r["hits"] <= r["tested"] and r["calibrated"] == "Y"
        assert (r["coverage_pct"] is None) == (r["enough_data"] == "N")
        assert r["enough_data"] == ("Y" if r["tested"] >= 20 and r["tested_months"] >= 6 else "N")
        if r["coverage_pct"] is not None:
            assert abs(r["coverage_pct"] - r["hits"] / r["tested"] * 100) <= 0.5
        if r["horizon_months"] == 0:                         # all months ahead = the sum of the 6
            parts = [cell[(r["level"], r["measure"], r["interval_pct"], h)] for h in range(1, 7)]
            assert (r["hits"], r["tested"]) == (sum(p["hits"] for p in parts), sum(p["tested"] for p in parts))
            assert r["width_factor"] is None and r["band_pct"] is None
        assert (r["hits_before"] is None) == (r["interval_pct"] == 95)
        assert r["data_to"] == datetime.date(2026, 10, 31) and r["run_at"] == datetime.datetime(2026, 11, 24)
    # the test months: the forecasts made at Jan 2026 .. Sep 2026 (origins 19 .. 28 of May 2024 .. Oct 2026)
    total = cell[("TOTAL", "INR", 80, 0)]
    assert (total["tested_from_month"], total["tested_to_month"], total["tested_months"]) == ("Jan 2026", "Oct 2026", 10)
    assert total["tested"] == 39 and cell[("TOTAL", "INR", 80, 1)]["tested"] == 10
    for h in range(1, 7):                                    # 10, 9, 8, 6, 4, 2 months: never a percentage
        one = cell[("TOTAL", "INR", 80, h)]
        assert one["enough_data"] == "N" and one["coverage_pct"] is None and one["band_pct"] >= 3
        assert cell[("TOTAL", "INR", 95, h)]["band_pct"] >= one["band_pct"]
        assert cell[("PRODUCT", "UNITS", 95, h)]["width_factor"] >= cell[("PRODUCT", "UNITS", 80, h)]["width_factor"]
    assert cell[("PRODUCT", "UNITS", 80, 1)]["tested"] == 12 * 10 and cell[("CUSTOMER", "INR", 80, 1)]["tested"] == 50
    assert cell[("PRODUCT", "UNITS", 80, 6)]["tested_months"] == 5 and cell[("PRODUCT", "UNITS", 80, 6)]["enough_data"] == "N"
    assert any(line.startswith("ranges company total INR: the 80 % range (target) held the actual in ")
               for line in summary)
    # the total's rolling backtest is saved for ml_inputdata/: 81 forecasts per measure, 45 made at the test origins
    saved = SAVED["forecast_rolling_backtest.csv"]
    inr = saved[saved["measure"] == "INR"]
    assert len(saved) == 2 * len(inr) == 162 and (inr["test_origin"] == "Y").sum() == 45
    assert inr.iloc[0].to_dict() | {"forecast": 0, "actual": 0, "error_pct": 0} == {
        "measure": "INR", "origin_month": "Jun 2025", "forecast_month": "Jul 2025", "months_ahead": 1,
        "forecast": 0, "actual": 0, "error_pct": 0, "test_origin": "N"}
    assert any("too few to say a %" in line for line in summary)


def test_open_orders_count_what_is_ordered_and_not_invoiced_yet():
    inputs = _sales_data(products=2, customers=1)
    months = forecast.monthly_sales(inputs["lines"], inputs["calendar"], inputs["data_from"], DATA_TO)
    complete = months[months["complete"]].reset_index(drop=True)
    ids = np.array([1, 2])
    orders = forecast.open_orders(inputs["lines"], inputs["orders"], "product_id", complete, ids, "net_quantity")
    # each month end: the lines ordered (so_date = invoice - 7 days) on or before it and invoiced after it
    last = inputs["lines"][(inputs["lines"]["product_id"] == 2)
                           & (inputs["lines"]["so_date"] <= pd.Timestamp("2026-10-20"))
                           & (inputs["lines"]["invoice_date"] > pd.Timestamp("2026-10-20"))]
    assert orders[1, -1] == last["net_quantity"].sum() == 0          # the data ends on 20-Oct: nothing after it
    assert orders[0, -1] == 40.0                                     # + the order still 'Open' for product 1
    assert orders[1, -2] > 0                                         # Sep: the last 7 days' orders came in Oct


def test_only_complete_sales_months_are_used():
    days = pd.date_range("2024-04-02", "2024-07-31")
    lines = pd.DataFrame({"invoice_date": days, "net_taxable_value": 1.0})
    calendar = pd.DataFrame({"full_date": days})
    # the sales month of a day starts on the 21st of its month (from the 21st on) or of the month before
    start = [pd.Timestamp(d.year, d.month, 21) - pd.DateOffset(months=0 if d.day >= 21 else 1) for d in days]
    calendar["sales_period_start"] = start
    calendar["sales_period_end"] = [s + pd.DateOffset(months=1) - pd.Timedelta(days=1) for s in start]
    calendar["sales_month"] = calendar["sales_period_end"].dt.strftime("%b %Y")
    months = forecast.monthly_sales(lines, calendar, datetime.date(2024, 4, 2), datetime.date(2024, 7, 31))
    complete = dict(zip(months["sales_month"], months["complete"]))
    assert complete == {"Apr 2024": False, "May 2024": True, "Jun 2024": True, "Jul 2024": True, "Aug 2024": False}


# ------------------------------------------------------------------ customers at risk
def _customer(customer_id, last_day, every=10, amount=10_000.0, first_day="2024-06-01"):
    days = pd.date_range(first_day, last_day, freq=f"{every}D")
    lines = pd.DataFrame({"customer_id": customer_id, "invoice_date": days, "document_type": "INVOICE",
                          "invoice_number": [f"I{customer_id}-{i}" for i in range(len(days))],
                          "net_taxable_value": amount})
    orders = pd.DataFrame({"customer_id": customer_id, "so_number": range(len(days)), "order_date": days,
                           "status": "Closed"})
    return lines, orders


def test_a_customer_who_stopped_is_riskier_than_a_steady_one():
    steady = _customer(1, "2026-10-30")
    stopped = _customer(2, "2026-05-31")
    unknown = _customer(-1, "2026-10-30")
    lines = pd.concat([steady[0], stopped[0], unknown[0]])
    orders = pd.concat([steady[1], stopped[1], unknown[1]])
    scored = customer_risk.score_risk(customer_risk.customer_features(lines, orders, DATA_TO)).set_index("customer_id")
    assert -1 not in scored.index
    assert scored.loc[2, "risk_score"] > scored.loc[1, "risk_score"]
    assert scored.loc[2, "risk_level"] == "High" and scored.loc[1, "risk_level"] == "Low"
    assert "No sales in the last 3 months" in scored.loc[2, "reason"]
    assert scored.loc[1, "reason"] == "Buying as usual"


def test_a_short_history_is_not_scored():
    few = _customer(3, "2026-10-30", every=60, first_day="2026-08-01")   # 2 invoices only
    scored = customer_risk.score_risk(customer_risk.customer_features(few[0], few[1], DATA_TO))
    assert scored.empty


# ------------------------------------------------------------------ customer groups
def test_segments_give_named_groups():
    rng = np.random.default_rng(1)
    groups = [(10, 200, 50_000_000, 900), (30, 30, 5_000_000, 700), (200, 3, 300_000, 600),
              (40, 2, 200_000, 60), (600, 2, 100_000, 800)]   # recency, invoices, sales, tenure
    rows = []
    for g, (rec, inv, sales, ten) in enumerate(groups):
        for i in range(12):
            rows.append({"customer_id": g * 100 + i, "recency_days": rec * rng.uniform(0.9, 1.1),
                         "invoices": max(1, int(inv * rng.uniform(0.9, 1.1))), "sales_inr": sales * rng.uniform(0.9, 1.1),
                         "tenure_days": ten * rng.uniform(0.95, 1.05)})
    grouped = segments.segment_customers(pd.DataFrame(rows))
    names = set(grouped["segment_name"])
    assert 4 <= len(names) <= 5 and names <= set(segments.NAME_ORDER)
    by_id = grouped.set_index("customer_id")["segment_name"]
    assert by_id[0] == "Big regular buyers" and by_id[400] == "Lapsed" and by_id[300] == "New customers"
    assert set(grouped["segment_no"]) <= {1, 2, 3, 4, 5}


# ------------------------------------------------------------------ cross-sell (25-Nov, replaces the product pairs)
def _baskets(products_per_basket, day="2025-06-01"):
    """invoice_baskets()-shaped rows: one basket per set of products, all on `day` (or a list of days)."""
    days = day if isinstance(day, list) else [day] * len(products_per_basket)
    return pd.DataFrame([(f"b{i}", pd.Timestamp(days[i]), p) for i, products in enumerate(products_per_basket)
                         for p in products], columns=["basket", "invoice_date", "product_id"])


# 10 invoices: product 1 on 6, 2 on 3, 3 on 3, 4 on 5; together: 1+2 on 3, 1+3 on 2, 1+4 on 2, 2+3 on 1
TEN = [{1, 2}, {1, 2}, {1, 2, 3}, {1, 3}, {3}, {4}, {4}, {4}, {4, 1}, {4, 1}]


def test_a_basket_is_one_invoice_without_credit_notes_and_the_unknown_product():
    lines = pd.DataFrame({
        "document_type": ["Invoice", "INVOICE", "invoice", "Credit Note", "Invoice", "Invoice", "Debit Note", "Invoice"],
        "invoice_number": ["INV1", "INV1", "INV1", "CN1", "INV1", "INV2", "DN1", "INV1"],
        "invoice_date": ["2026-05-01", "2026-05-01", "2026-05-01", "2026-05-01", "2026-05-01", "2026-05-02",
                         "2026-05-02", "2025-04-03"],
        "product_id": [1, 2, 2, 3, -1, 1, 4, 5]})
    baskets = cross_sell.invoice_baskets(lines)
    assert set(baskets.columns) == {"basket", "invoice_date", "product_id"}
    by_basket = baskets.groupby("basket")["product_id"].apply(sorted).to_dict()
    # product 2 twice on one invoice counts once; the credit / debit note and -1 are left out; the same invoice
    # number on another date is another invoice
    assert by_basket == {"2026-05-01|INV1": [1, 2], "2026-05-02|INV2": [1], "2025-04-03|INV1": [5]}
    assert str(baskets["invoice_date"].dtype).startswith("datetime64")


def test_rules_support_confidence_lift_and_score_in_both_directions():
    rules, items = cross_sell.build_rules(_baskets(TEN))
    assert dict(items) == {1: 6, 2: 3, 3: 3, 4: 5}
    got = {(r.product_id, r.suggested_product_id): r for r in rules.itertuples()}
    # 1+4 is on 2 invoices but less often than by chance (lift 0.67 < 1.05); 2+3 only on 1 invoice
    assert set(got) == {(1, 2), (2, 1), (1, 3), (3, 1)}
    one_two, two_one = got[(1, 2)], got[(2, 1)]
    assert (one_two.pair_invoices, one_two.product_invoices, two_one.product_invoices) == (3, 6, 3)
    assert one_two.support_pct == pytest.approx(30.0) and two_one.support_pct == pytest.approx(30.0)
    assert one_two.confidence_pct == pytest.approx(50.0)          # 3 of the 6 invoices with 1 also had 2
    assert two_one.confidence_pct == pytest.approx(100.0)         # all 3 invoices with 2 also had 1
    assert one_two.lift == pytest.approx(0.5 / 0.3) and two_one.lift == pytest.approx(1.0 / 0.6)
    assert one_two.rule_score == pytest.approx(0.5 * np.log(4) * np.log(1 + 0.5 / 0.3))
    assert got[(1, 3)].confidence_pct == pytest.approx(100 / 3) and got[(1, 3)].lift == pytest.approx((2 / 6) / 0.3)
    assert got[(3, 1)].lift == pytest.approx((2 / 3) / 0.6)
    # best first per product
    assert rules[rules["product_id"] == 1]["suggested_product_id"].tolist() == [2, 3]


def test_the_rule_thresholds():
    baskets = _baskets(TEN)
    pairs = lambda rules: {(r.product_id, r.suggested_product_id) for r in rules.itertuples()}
    assert pairs(cross_sell.build_rules(baskets, min_lift=1.5)[0]) == {(1, 2), (2, 1)}
    assert pairs(cross_sell.build_rules(baskets, min_confidence=0.5)[0]) == {(1, 2), (2, 1), (3, 1)}   # not 1 -> 3
    assert pairs(cross_sell.build_rules(baskets, min_pair=3)[0]) == {(1, 2), (2, 1)}
    assert pairs(cross_sell.build_rules(baskets, min_lift=0.5)[0]) >= {(1, 4), (4, 1)}
    empty, _ = cross_sell.build_rules(baskets, min_pair=4)
    assert empty.empty and "rule_score" in empty.columns


def test_top_n_keeps_the_best_suggestions_that_have_stock_and_ranks_them():
    rules, _ = cross_sell.build_rules(_baskets(TEN))
    every = cross_sell.top_n(rules)
    assert every[every["product_id"] == 1][["suggested_product_id", "suggestion_rank"]].values.tolist() == [[2, 1], [3, 2]]
    assert cross_sell.top_n(rules, n=1).groupby("product_id").size().max() == 1
    no_stock_for_2 = cross_sell.top_n(rules, allowed={1, 3})
    assert no_stock_for_2[no_stock_for_2["product_id"] == 1][["suggested_product_id", "suggestion_rank"]].values.tolist() == [[3, 1]]
    assert set(cross_sell.top_n(rules, allowed=set())["product_id"]) == set()
    empty, _ = cross_sell.build_rules(_baskets(TEN), min_pair=9)
    assert "suggestion_rank" in cross_sell.top_n(empty).columns


@pytest.mark.parametrize("data_to, end", [
    (datetime.date(2026, 10, 31), "2026-04-30"), (datetime.date(2026, 10, 15), "2026-04-30"),
    (datetime.date(2026, 3, 31), "2025-09-30"), (datetime.date(2026, 8, 31), "2026-02-28")])
def test_split_date_is_the_month_end_6_months_before(data_to, end):
    assert cross_sell.split_date(data_to) == pd.Timestamp(end)


def test_score_hit_rate_precision_and_recall():
    lookup = {1: [2, 3, 9, 8, 7, 6], 2: [1], 5: [6]}         # only the first 5 of product 1 count
    result = cross_sell.score([{1, 2}, {1, 4, 5}, {2}], lookup)
    # cases: 1 in {1,2} (1 of 5 right, all others found), 2 in {1,2} (1 of 1), 1 in {1,4,5} (none), 5 in {1,4,5}
    # (none); 4 has no suggestions and the 1-product invoice is skipped
    assert result == {"cases": 4, "hit_rate_pct": 50.0, "precision_pct": 30.0, "recall_pct": 50.0}
    assert cross_sell.score([{1}], lookup) == {"cases": 0, "hit_rate_pct": None, "precision_pct": None, "recall_pct": None}


def test_the_backtest_learns_on_the_older_invoices_and_checks_the_last_6_months():
    train = [{1, 2}] * 5 + [{3}] * 3 + [{4}] * 2
    test = [{1, 2}, {1, 3}, {5}]
    days = ["2025-01-05"] * 4 + ["2026-04-30"] * 6 + ["2026-05-10", "2026-10-20", "2026-07-01"]
    rules_result, best_sellers, covered, periods = cross_sell.backtest(_baskets(train + test, days),
                                                                       datetime.date(2026, 10, 31))
    assert covered == 2                                      # products 1 and 2 have rules in the training period
    assert periods == ("05-Jan-2025 - 30-Apr-2026", "10-May-2026 - 20-Oct-2026")
    # rules: 1 -> 2 and 2 -> 1 are right on {1,2}, 1 -> 2 misses on {1,3}
    assert rules_result == {"cases": 3, "hit_rate_pct": 66.67, "precision_pct": 66.67, "recall_pct": 66.67}
    # best sellers 1, 2, 3, 4 (without the product itself): one right of 3 each time
    assert best_sellers == {"cases": 3, "hit_rate_pct": 100.0, "precision_pct": 33.33, "recall_pct": 100.0}


def _cross_sell_inputs():
    """21 invoices: 1+2 on 6 (strong), 1+3 on 2, 1+4 on 3 (4 has no stock and none on order), 5 alone on 10; a
    credit note of 1+2 that must not count."""
    baskets = [(1, 2)] * 6 + [(1, 3)] * 2 + [(1, 4)] * 3 + [(5,)] * 10
    days = ["2025-06-10"] * 15 + ["2026-06-10"] * 6
    rows = [("Invoice", f"INV{i}", days[i], p) for i, products in enumerate(baskets) for p in products]
    rows += [("Credit Note", "CN1", "2026-06-11", 1), ("Credit Note", "CN1", "2026-06-11", 2)]
    lines = pd.DataFrame(rows, columns=["document_type", "invoice_number", "invoice_date", "product_id"])
    products = pd.DataFrame({"product_id": [1, 2, 3, 4, 5],
                             "product_code": ["FG00006", "FG00020", "FG02434", "FG09999", "FG00500"],
                             "product_description": ["Gear pump", "Seal kit", "Coupling", "Old item", "Motor"],
                             "product_category": ["Pumps", "Spares", "Spares", "Pumps", "Motors"]})
    report = datetime.date(2026, 10, 31)
    item_stock = pd.DataFrame({"product_id": [1, 2, 3, 4, 5], "stock_qty": [10.0, 4.0, 0.0, 0.0, np.nan],
                               "incoming_qty": [0.0, 0.0, 25.0, 0.0, 0.0],
                               "report_date": [report, report, report, report, None]})
    return {"lines": lines, "products": products, "item_stock": item_stock}


def test_the_cross_sell_run_gives_the_suggestions_and_the_backtest():
    saved = []
    results, metric, summary = cross_sell.run(_cross_sell_inputs(), DATA_TO, datetime.datetime(2026, 11, 25, 9, 0),
                                              lambda frame, name: saved.append(name))
    assert set(results) == {cross_sell.TABLE, cross_sell.BACKTEST_TABLE}
    rows = results[cross_sell.TABLE]
    got = {(r["product_code"], r["suggestion_rank"]): (r["suggested_code"], r["evidence"]) for r in rows}
    # FG09999 (product 4) has no stock and none on order: never suggested; FG02434 only on order - suggested
    assert got == {("FG00006", 1): ("FG00020", "strong"), ("FG00006", 2): ("FG02434", "weak"),
                   ("FG00020", 1): ("FG00006", "strong"), ("FG02434", 1): ("FG00006", "weak"),
                   ("FG09999", 1): ("FG00006", "weak")}
    first = next(r for r in rows if (r["product_code"], r["suggestion_rank"]) == ("FG00006", 1))
    assert first["pair_invoices"] == 6 and first["product_invoices"] == 11      # the credit note does not count
    assert first["confidence_pct"] == round(600 / 11, 2) and first["lift"] == round((6 / 11) / (6 / 21), 2)
    assert first["support_pct"] == round(600 / 21, 4)
    assert first["product_description"] == "Gear pump" and first["suggested_category"] == "Spares"
    assert (first["suggested_stock"], first["suggested_incoming"]) == (4.0, 0.0)
    on_order = next(r for r in rows if r["suggested_code"] == "FG02434")
    assert (on_order["suggested_stock"], on_order["suggested_incoming"]) == (0.0, 25.0)
    assert first["stock_report_date"] == datetime.date(2026, 10, 31)
    assert (first["data_from"], first["data_to"]) == (datetime.date(2025, 6, 10), datetime.date(2026, 6, 10))
    assert all(set(r) == set(cross_sell.TABLE.column_names) for r in rows)
    backtest = results[cross_sell.BACKTEST_TABLE]
    assert [(b["method"], b["used"]) for b in backtest] == [(cross_sell.RULES, "Y"), (cross_sell.BEST_SELLERS, "N")]
    assert backtest[0]["test_period"] == "10-Jun-2026 - 10-Jun-2026"
    assert all(set(b) == set(cross_sell.BACKTEST_TABLE.column_names) for b in backtest)
    assert metric == ("Hit Rate@5 % (backtest, last 6 months)", backtest[0]["hit_rate_pct"])
    assert saved == ["cross_sell_all_rules.csv", "cross_sell_top5.csv"]
    assert "4 products get suggestions (5 rows, 2 strong)" in summary[0]


def test_no_invoices_give_empty_cross_sell_tables():
    inputs = _cross_sell_inputs()
    inputs["lines"] = inputs["lines"][inputs["lines"]["document_type"] == "Credit Note"]
    results, metric, summary = cross_sell.run(inputs, DATA_TO, datetime.datetime(2026, 11, 25), lambda *a: None)
    assert results == {cross_sell.TABLE: [], cross_sell.BACKTEST_TABLE: []} and metric[1] is None
    assert summary == ["no invoices found"]


# ------------------------------------------------------------------ raw-material reorder plan (25-Nov)
def test_material_type_is_the_description_without_its_number():
    assert reorder_plan.material_type("Cast iron housing blank 419") == "Cast iron housing blank"
    assert reorder_plan.material_type("Rotor FC200 type 1") == "Rotor FC200"
    assert reorder_plan.material_type("  Shaft   FC200  12 ") == "Shaft FC200"
    assert reorder_plan.material_type("Gasket") == "Gasket"
    assert reorder_plan.material_type(None) == ""


def test_complete_months_end_with_the_newest_complete_month():
    moves = pd.DataFrame({"posting_date": [pd.Timestamp("2024-04-03"), pd.Timestamp("2026-10-30")]})
    on_month_end = reorder_plan.complete_months(moves, datetime.date(2026, 10, 31))
    assert (str(on_month_end[0]), str(on_month_end[-1]), len(on_month_end)) == ("2024-04", "2026-10", 31)
    mid_month = reorder_plan.complete_months(moves, datetime.date(2026, 10, 30))
    assert str(mid_month[-1]) == "2026-09" and len(mid_month) == 30            # October is not complete yet


def _materials(n=8):
    return pd.DataFrame({
        "material_code": [f"RM{i:04d}" for i in range(1, n + 1)],
        "current_stock": [0, 200, 310, 400, 2000, 2000, 50, 2000.0][:n],
        "incoming_qty": [0, 0, 0, 100, 0, 0, 0, 0.0][:n],
        "reserved_qty": [0.0] * n,
        "lead_time_days": [30, 30, 30, 30, 30, 30, 30, 0][:n],
        "minimum_inventory": [0, 0, 0, 0, 0, 3000, 0, 0.0][:n],
        "unit_cost": [100.0] * n})


def test_the_plan_formulas_reorder_point_quantity_and_priority():
    """900 units forecast for 3 months = 9.855 a day; lead time 30 days; std of the last 6 months 10:
    lead-time demand ceil(295.66) = 296, safety stock ceil(1.65 x 10 x sqrt(30 / 30.44)) = 17, reorder point 313,
    order-up-to level ceil(296 + 17 + 30 days x 9.855) = 609."""
    forecast_3m = np.array([900, 900, 900, 900, 900, 900, 0, 900.0])
    std = np.array([10, 10, 10, 10, 10, 10, 0, 10.0])
    p = reorder_plan.plan(_materials(), forecast_3m, std, datetime.date(2026, 10, 31)).set_index("material_code")
    first = p.loc["RM0001"]
    assert first["avg_daily_demand"] == pytest.approx(900 / 3 / 30.44)
    assert (first["lead_time_demand"], first["safety_stock"], first["reorder_point"], first["order_up_to_level"]) == (
        296, 17, 313, 609)
    assert list(p["risk_priority"]) == ["Critical", "High", "Medium", "Low", "Adequate", "Medium", "Adequate",
                                        "Adequate"]
    assert list(p["priority_rank"]) == [1, 2, 3, 4, 5, 3, 5, 5]
    # Critical: no stock - order the whole level; runs out on the report date, order 30 days before
    assert (first["reorder_qty"], first["reorder_value"], first["stock_cover_days"]) == (609, 60_900, 0)
    assert first["runout_date"] == pd.Timestamp("2026-10-31") and first["order_by_date"] == pd.Timestamp("2026-10-01")
    # High: 200 last 20.3 days - within the 30-day lead time
    assert (p.loc["RM0002", "stock_cover_days"], p.loc["RM0002", "reorder_qty"]) == (20.3, 409)
    assert p.loc["RM0002", "runout_date"] == pd.Timestamp("2026-11-20")
    # Medium: 310 is at or below the reorder point 313 but lasts longer than the lead time
    assert (p.loc["RM0003", "stock_cover_days"], p.loc["RM0003", "reorder_qty"]) == (31.5, 299)
    # Low: 400 in stock + 100 from the supplier = 500 above the reorder point, lasts 50.7 <= 30 + 30 days
    assert (p.loc["RM0004", "stock_position"], p.loc["RM0004", "stock_cover_days"], p.loc["RM0004", "reorder_qty"]) == (
        500, 50.7, 0)
    assert p.loc["RM0005", "reorder_qty"] == 0                                # Adequate: enough stock
    # the minimum inventory of SAP is the reorder point when it is higher: 2000 <= 3000 -> order up to 3000
    assert (p.loc["RM0006", "reorder_point"], p.loc["RM0006", "order_up_to_level"], p.loc["RM0006", "reorder_qty"]) == (
        3000, 3000, 1000)
    # no use forecast: no days left, no dates
    assert pd.isna(p.loc["RM0007", "stock_cover_days"]) and pd.isna(p.loc["RM0007", "runout_date"])
    assert pd.isna(p.loc["RM0007", "order_by_date"]) and p.loc["RM0007", "reorder_qty"] == 0
    # no lead time in SAP (0): the median lead time of the others
    assert (p.loc["RM0008", "lead_time_days"], p.loc["RM0008", "lead_time_source"]) == (30, "median")
    assert set(p["lead_time_source"].drop("RM0008")) == {"SAP"}


def _ledger(materials=6, months=20, seed=3):
    """Made-up inputs of reorder_plan.run: `months` complete months (Mar 2025 .. Oct 2026) of Production issues
    (negative) and purchase receipts of raw materials, a stock report on 31-Oct-2026, finished goods produced and
    sold, one open order. The last material is never used (only bought)."""
    rng = np.random.default_rng(seed)
    month_starts = pd.period_range(end="2026-10", periods=months, freq="M").to_timestamp()
    moves = []
    for i in range(1, materials + 1):
        for k, start in enumerate(month_starts):
            if i < materials:
                use = 40 * i * (1 + 0.2 * np.sin(k / 2)) + rng.normal(0, 3)
                moves.append({"product_id": i, "posting_date": start + pd.Timedelta(days=14), "quantity": -round(use)})
            moves.append({"product_id": i, "posting_date": start + pd.Timedelta(days=4), "quantity": 40.0 * i})
    names = ["Cast iron housing blank 1", "Cast iron housing blank 2", "Shaft FC200 3", "Shaft FC200 4",
             "Gasket 5", "Rotor FC200 type 6"][:materials]
    material_frame = pd.DataFrame({
        "material_id": range(1, materials + 1), "material_code": [f"RM{i:04d}" for i in range(1, materials + 1)],
        "material_description": names, "current_stock": [10.0, 400, 50, 1000, 30, 80][:materials],
        "incoming_qty": [0.0, 0, 100, 0, 0, 0][:materials], "reserved_qty": 0.0,
        "lead_time_days": [30, 15, 22, None, 30, 30][:materials], "minimum_inventory": 0.0,
        "unit_cost": [2500.0, 800, 120, 450, 60, 900][:materials]})
    material_frame["material_type"] = material_frame["material_description"].map(reorder_plan.material_type)
    days = pd.date_range(month_starts[0], "2026-10-31", freq="7D")
    lines = pd.DataFrame({"product_id": 100, "invoice_date": days, "so_date": days - pd.Timedelta(days=5),
                          "net_quantity": 20.0})
    return {
        "material_moves": pd.DataFrame(moves), "materials": material_frame,
        "material_stock_date": datetime.date(2026, 10, 31), "lines": lines,
        "products": pd.DataFrame({"product_id": [100, 1], "item_group": ["Finished goods", "Raw material"]}),
        "fg_production": pd.DataFrame({"posting_date": days, "quantity": 21.0}),
        "orders": pd.DataFrame({"status": ["Open"], "order_date": [pd.Timestamp("2026-10-20")], "quantity": [15.0]}),
    }


def test_the_backtest_scores_3_models_and_the_6_month_average_on_the_last_3_months():
    panel, materials = reorder_plan.build_panel(_ledger())
    assert panel["use"].shape == (6, 20) and panel["use"][-1].sum() == 0     # the last material is never used
    assert list(materials["material_code"]) == [f"RM{i:04d}" for i in range(1, 7)]
    rows, coverage, test = reorder_plan.backtest(panel)
    assert test == "Aug 2026 - Oct 2026"
    assert {r["model"] for r in rows} == {"Random Forest", "Extra Trees", "Gradient Boosting", reorder_plan.BASELINE}
    assert [r["wape_pct"] for r in rows] == sorted(r["wape_pct"] for r in rows)   # best first
    assert all(r["actual_units"] > 0 for r in rows) and 0 <= coverage <= 100
    X, y = reorder_plan.training_rows(panel, 16)
    assert X.shape[1] == len(reorder_plan.FEATURE_NAMES) and len(X) == len(y)


def test_the_run_gives_the_plan_the_monthly_use_forecast_and_the_model_comparison():
    saved = []
    results, metric, summary = reorder_plan.run(_ledger(), DATA_TO, datetime.datetime(2026, 11, 25, 10),
                                                lambda frame, name: saved.append(name))
    assert set(results) == set(reorder_plan.TABLES) and reorder_plan.TABLE is reorder_plan.PLAN_TABLE
    plan_rows, forecast_rows = results[reorder_plan.PLAN_TABLE], results[reorder_plan.FORECAST_TABLE]
    model_rows = results[reorder_plan.MODELS_TABLE]
    for table, rows in results.items():                                      # every value has its column
        assert rows and all(set(r) <= set(table.column_names) for r in rows), table.name
    # the plan: one row per raw material, a known priority, the reorder value = qty x unit cost
    assert [r["material_code"] for r in plan_rows] == [f"RM{i:04d}" for i in range(1, 7)]
    assert all(r["risk_priority"] in reorder_plan.PRIORITIES for r in plan_rows)
    assert all(r["priority_rank"] == reorder_plan.PRIORITIES.index(r["risk_priority"]) + 1 for r in plan_rows)
    assert all(r["reorder_value"] == pytest.approx(r["reorder_qty"] * r["unit_cost"]) for r in plan_rows)
    assert all(r["report_date"] == DATA_TO and r["forecast_months"] == "Nov 2026, Dec 2026, Jan 2027" for r in plan_rows)
    first = plan_rows[0]                                                     # 10 in stock, about 40 used a month
    assert first["risk_priority"] in ("Critical", "High") and first["reorder_qty"] > 0
    assert plan_rows[3]["lead_time_source"] == "median"                       # no lead time in SAP
    assert plan_rows[-1]["stock_cover_days"] is None and plan_rows[-1]["reorder_qty"] == 0   # never used
    # the use forecast: 3 calendar months per material, each inside its range; the 3 months = forecast_qty_3m
    assert len(forecast_rows) == 6 * 3
    assert [r["forecast_month"] for r in forecast_rows[:3]] == ["Nov 2026", "Dec 2026", "Jan 2027"]
    assert forecast_rows[0]["month_start"] == datetime.date(2026, 11, 1)
    assert forecast_rows[2]["month_end"] == datetime.date(2027, 1, 31)
    assert all(0 <= r["low_qty"] <= r["forecast_qty"] <= r["high_qty"] for r in forecast_rows)
    assert sum(r["forecast_qty"] for r in forecast_rows[:3]) == pytest.approx(first["forecast_qty_3m"], abs=0.01)
    # the model comparison: 4 rows, the lowest WAPE chosen and used for the forecast
    assert len(model_rows) == 4 and [r["chosen"] for r in model_rows] == ["Y", "N", "N", "N"]
    assert model_rows[0]["wape_pct"] == min(r["wape_pct"] for r in model_rows)
    assert all(r["model"] == model_rows[0]["model"] for r in plan_rows + forecast_rows)
    assert {r["test_months"] for r in model_rows} == {"Aug 2026 - Oct 2026"}
    assert metric == ("backtest WAPE % (raw-material use, last 3 months)", model_rows[0]["wape_pct"])
    assert summary[0].startswith("6 raw materials, 20 complete months Mar 2025 - Oct 2026, stock report 31-Oct-2026")
    assert "to reorder:" in summary[-1]
    assert saved == ["raw_material_monthly_use.csv", "raw_material_reorder_plan.csv",
                     "raw_material_monthly_forecast.csv", "raw_material_model_comparison.csv"]
    assert reorder_plan.trained_on(_ledger(), DATA_TO, plan_rows).startswith(
        "20 complete months Mar 2025 - Oct 2026 of raw-material use")


def test_no_raw_material_moves_give_empty_tables():
    inputs = {**_ledger(), "material_moves": pd.DataFrame(columns=["product_id", "posting_date", "quantity"])}
    results, metric, summary = reorder_plan.run(inputs, DATA_TO, datetime.datetime(2026, 11, 25), lambda f, n: None)
    assert results == {t: [] for t in reorder_plan.TABLES} and metric[1] is None
    assert summary == ["no raw-material movements found"]


# ------------------------------------------------------------------ the runner writes only ml_* in ss_gold
@pytest.mark.parametrize("database, table", [
    ("ss_gold", "fact_invoice_lines"), ("ss_gold", "dim_customers"), ("other_db", "ml_sales_forecast"),
    ("ss_gold", "ml_x`; DROP TABLE fact_invoice_lines; --"), ("ss_gold", "ML_UPPER"), (None, "ml_x")])
def test_the_runner_refuses_other_tables_and_databases(database, table):
    with pytest.raises(db.WriteRefused):
        db.check_target(database, table)


def test_a_result_table_must_be_an_ml_table():
    with pytest.raises(db.WriteRefused):
        db.MlTable("fact_invoice_lines", "x", [("a", "INT", "x")], primary_key=["a"])
    assert db.check_target("ss_gold", "ml_sales_forecast") is None


class FakeEngine:
    """Records every statement; SELECT DATABASE() answers `database`."""

    def __init__(self, database):
        self.database, self.statements = database, []

    @contextmanager
    def begin(self):
        engine = self

        class Cursor:
            def execute(self, statement):
                engine.statements.append(statement)

            def close(self):
                pass

        class Conn:
            connection = type("Raw", (), {"cursor": lambda self: Cursor()})()

            def execute(self, statement, *args):
                engine.statements.append(str(statement))
                answer = engine.database if "DATABASE()" in str(statement) else 0
                return type("R", (), {"scalar": lambda self: answer, "fetchall": lambda self: []})()

            def exec_driver_sql(self, statement, data):
                engine.statements.append(statement)

        yield Conn()


def test_nothing_is_dropped_on_another_database():
    engine = FakeEngine("company_erp")
    with pytest.raises(db.WriteRefused):
        db.write_results([(forecast.TABLE, [])], [], engine)
    assert not any("DROP" in s or "CREATE" in s for s in engine.statements)


def test_a_non_ml_table_is_refused_before_anything_runs():
    engine = FakeEngine("ss_gold")
    table = type("T", (), {"name": "fact_invoice_lines"})()
    with pytest.raises(db.WriteRefused):
        db.write_results([(table, [])], [], engine)
    assert engine.statements == []


def _dropped_on_write():
    engine = FakeEngine("ss_gold")
    db.write_results([], [], engine)
    return [s for s in engine.statements if s.startswith("DROP")]


def test_the_retired_tables_are_dropped_on_every_write():
    """25-Nov: ml_stock_runout (the finished-goods stock run-out) is replaced by ml_reorder_plan and ml_product_pairs
    by ml_cross_sell - no old rows stay."""
    assert {"ml_stock_runout", "ml_invoice_alerts", "ml_product_pairs"} <= set(db.RETIRED_TABLES)
    assert "DROP TABLE IF EXISTS `ss_gold`.`ml_product_pairs`" in _dropped_on_write()
    engine = FakeEngine("ss_gold")
    db.write_results([(reorder_plan.PLAN_TABLE, [])], [], engine)
    drop_old = "DROP TABLE IF EXISTS `ss_gold`.`ml_stock_runout`"
    drop_new = "DROP TABLE IF EXISTS `ss_gold`.`ml_reorder_plan`"
    assert drop_old in engine.statements and drop_new in engine.statements
    assert engine.statements.index(drop_old) < engine.statements.index(drop_new)
    assert any(st.startswith("CREATE TABLE `ss_gold`.`ml_reorder_plan`") for st in engine.statements)


def test_the_runner_takes_one_table_or_several_from_a_scenario(monkeypatch):
    """A scenario's run() gives a list of rows (its TABLE) or {MlTable: rows} (reorder_plan: 3 tables, TABLE the
    main one): every table is written, ml_run_log counts the rows of the main table."""
    assert [m.SCENARIO for m in run_ml.SCENARIOS] == [
        "sales_forecast", "customer_risk", "customer_segments", "cross_sell", "reorder_plan", "demand_forecast",
        "maintenance"]  # no stock_runout / pairs; 09-Dec: + maintenance (simulated machine data, test_maintenance.py)
    # 10-Dec: + demand_forecast (product units per calendar month for material planning, test_demand_forecast.py)
    one = type("One", (), {"SCENARIO": "one", "TABLE": forecast.TABLE,
                           "run": staticmethod(lambda *a: ([{"forecast_id": 1}], ("m", 1.5), ["one ok"]))})
    many_rows = {reorder_plan.PLAN_TABLE: [{"material_code": "RM0001"}, {"material_code": "RM0002"}],
                 reorder_plan.FORECAST_TABLE: [{"material_code": "RM0001"}] * 3,
                 reorder_plan.MODELS_TABLE: [{"model": "Random Forest"}]}
    many = type("Many", (), {"SCENARIO": "reorder_plan", "TABLE": reorder_plan.PLAN_TABLE,
                             "run": staticmethod(lambda *a: (many_rows, ("WAPE", 10.49), ["many ok"])),
                             "trained_on": staticmethod(lambda inputs, data_to, rows: f"{len(rows)} materials")})
    engine = type("E", (), {"dispose": lambda self: None})()
    written = {}
    monkeypatch.setattr(run_ml, "SCENARIOS", [one, many])
    monkeypatch.setattr(db, "gold_engine", lambda: engine)
    monkeypatch.setattr(run_ml, "read_inputs", lambda e: {"data_to": DATA_TO, "data_from": datetime.date(2024, 4, 2),
                                                          "lines": [], "orders": [], "item_stock": []})
    monkeypatch.setattr(db, "write_results", lambda results, log_rows, e: (
        written.update(results=results, log_rows=log_rows) or ({}, 7)))
    printed = []
    summaries = run_ml.run(out=printed.append)
    assert [table.name for table, _ in written["results"]] == [
        "ml_sales_forecast", "ml_reorder_plan", "ml_material_forecast", "ml_material_models"]
    assert [(r["scenario"], r["result_table"], r["rows_written"], r["trained_on"]) for r in written["log_rows"]] == [
        ("one", "ml_sales_forecast", 1, None), ("reorder_plan", "ml_reorder_plan", 2, "2 materials")]
    assert [s[:3] for s in summaries] == [("one", "ml_sales_forecast", 1), ("reorder_plan", "ml_reorder_plan", 2)]
    assert any("Wrote run 7" in line for line in printed)


def test_another_gold_database_in_env_is_refused(monkeypatch):
    monkeypatch.setenv("AI_GOLD_DATABASE", "other_db")
    with pytest.raises(db.WriteRefused):
        db.gold_engine()


def test_every_ml_table_and_column_has_a_comment():
    for table in [db.RUN_LOG, *forecast.TABLES, customer_risk.TABLE, segments.TABLE, *cross_sell.TABLES,
                  *reorder_plan.TABLES, *demand_forecast.TABLES]:
        assert table.name.startswith("ml_") and table.comment
        assert all(comment for _, _, comment in table.columns)
        assert "COMMENT=" in table.create_sql() and "`ss_gold`." in table.create_sql()
    contract = {"ml_run_log": ["run_id", "scenario", "rows_written", "metric_name", "metric_value", "seconds", "data_to", "run_at",
                               "trained_on"],
                "ml_sales_forecast": ["forecast_id", "level", "product_id", "product_code", "product_description", "sales_month",
                                      "period_start", "period_end", "forecast_inr", "low_inr", "high_inr", "model_name",
                                      "mape_pct", "train_from_month", "train_to_month", "train_months", "data_to", "run_at",
                                      "low_units", "high_units", "low_inr_95", "high_inr_95", "low_units_95",
                                      "high_units_95"],
                # 10-Dec: how often the forecast's ranges held the actual (the Insights page reads these columns)
                "ml_forecast_coverage": ["coverage_id", "level", "measure", "interval_pct", "horizon_months", "hits",
                                         "tested", "tested_months", "coverage_pct", "enough_data", "calibrated",
                                         "tested_from_month", "tested_to_month", "data_to", "run_at"],
                "ml_customer_risk": ["customer_id", "customer_name", "risk_score", "risk_level", "reason", "last_invoice_date",
                                     "days_since_last_invoice", "sales_last_3m_inr", "sales_prev_3m_inr", "change_pct",
                                     "invoices_last_12m", "lifetime_sales_inr", "run_at"],
                "ml_customer_segments": ["customer_id", "customer_name", "segment_no", "segment_name", "recency_days",
                                         "invoices", "sales_inr", "first_invoice_date", "last_invoice_date", "run_at"],
                "ml_cross_sell": ["product_id", "product_code", "product_description", "product_category",
                                  "suggestion_rank", "suggested_product_id", "suggested_code", "suggested_description",
                                  "suggested_category", "pair_invoices", "product_invoices", "support_pct",
                                  "confidence_pct", "lift", "rule_score", "evidence", "suggested_stock",
                                  "suggested_incoming", "stock_report_date", "data_from", "data_to", "run_at"],
                "ml_cross_sell_backtest": ["method", "cases", "hit_rate_pct", "precision_pct", "recall_pct",
                                           "products_with_rules", "train_period", "test_period", "used", "run_at"],
                "ml_reorder_plan": ["material_id", "material_code", "material_description", "material_type",
                                    "risk_priority", "priority_rank", "report_date", "current_stock", "incoming_qty",
                                    "stock_position", "lead_time_days", "safety_stock", "reorder_point", "reorder_qty",
                                    "unit_cost", "reorder_value", "stock_cover_days", "runout_date", "order_by_date",
                                    "forecast_qty_3m", "forecast_months", "model", "run_at"],
                "ml_material_forecast": ["material_id", "material_code", "forecast_month", "month_start", "month_end",
                                         "months_ahead", "forecast_qty", "low_qty", "high_qty", "model", "run_at"],
                "ml_material_models": ["model", "wape_pct", "mae", "test_months", "chosen", "run_at"],
                # 10-Dec: the product demand forecast per calendar month (the material plan reads these columns)
                "ml_demand_forecast": ["forecast_id", "product_id", "product_code", "product_description",
                                       "product_family", "forecast_month", "month_start", "month_end", "months_ahead",
                                       "forecast_units", "low_units", "high_units", "low_units_95", "high_units_95",
                                       "method", "is_fallback", "model_version", "train_cutoff", "data_to", "run_at"],
                "ml_demand_models": ["method", "period", "segment_type", "segment", "n_values", "n_months", "mae",
                                     "wape_pct", "bias_pct", "chosen", "run_at"],
                "ml_demand_coverage": ["segment_type", "segment", "interval_pct", "months_ahead", "hits", "tested",
                                       "tested_months", "coverage_pct", "hits_sold", "tested_sold", "coverage_sold_pct",
                                       "enough_data", "calibrated", "run_at"]}
    tables = {t.name: t for t in [db.RUN_LOG, *forecast.TABLES, customer_risk.TABLE, segments.TABLE,
                                  *cross_sell.TABLES, *reorder_plan.TABLES, *demand_forecast.TABLES]}
    for name, columns in contract.items():
        assert set(columns) <= set(tables[name].column_names), name


# ------------------------------------------------------------------ /api/insights
REPORT = datetime.date(2026, 10, 31)     # the stock report of the reorder plan
MATERIAL_TABLES = ("ml_material_models", "ml_material_forecast")
OPTIONAL_TABLES = MATERIAL_TABLES + ("ml_cross_sell_backtest",)    # read only when they are there
LOOKUP_COLUMNS = ["product_code", "product_description", "product_category", "suggestion_rank", "suggested_code",
                  "suggested_description", "suggested_category", "pair_invoices", "product_invoices", "support_pct",
                  "confidence_pct", "lift", "evidence", "suggested_stock", "suggested_incoming", "stock_report_date"]


def _suggestion(rank, code, invoices, confidence, lift, evidence, stock):
    return ["FG00006", "Gear pump GP-6", "Gear pumps", rank, code, f"Item {code}", "Spares", invoices, 777,
            Decimal("0.0104"), Decimal(confidence), Decimal(lift), evidence, Decimal(stock), Decimal("0.000"), REPORT]


class FakeWarehouse:
    """Answers the fixed SQL of insights.py from fake rows; `tables` = the ml_* tables that exist."""

    def __init__(self, tables=()):
        self.tables, self.calls, self.params = list(tables), [], []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        self.params.append(tuple(params))
        answers = [
            ("information_schema.tables", ["name"], [[t] for t in self.tables]),
            # 10-Dec: insights asks which columns ml_sales_forecast has (the *_95 range columns). None here = a run
            # from before 10-Dec, the replies below as before; the new shape is in test_insights_interval.py
            ("information_schema.columns", ["name"], []),
            ("FROM ml_run_log", ["run_at", "data_to"], [[datetime.datetime(2026, 11, 17, 16, 0), datetime.date(2026, 10, 31)]]),
            ("level = 'TOTAL'", ["month", "period_start", "period_end", "forecast", "low", "high", "model_name", "mape_pct"],
             [["Nov 2026", datetime.date(2026, 10, 21), datetime.date(2026, 11, 20), Decimal("535000000.00"),
               Decimal("498000000.00"), Decimal("571000000.00"), "Gradient boosting", Decimal("3.90")],
              ["Dec 2026", datetime.date(2026, 11, 21), datetime.date(2026, 12, 20), Decimal("520000000.00"),
               Decimal("481000000.00"), Decimal("559000000.00"), "Gradient boosting", Decimal("3.90")]]),
            ("level = 'PRODUCT'", ["product_code", "product_description", "month", "units", "low_units", "high_units",
                                   "forecast"],
             [["FG00542", "Pump", "Nov 2026", Decimal("143.0"), Decimal("120.5"), Decimal("170.2"),
               Decimal("5400000.00")]]),
            ("level = 'CUSTOMER'", ["customer_code", "customer_name", "month", "forecast", "low", "high"],
             [["C0001", "Sakura Pump Japan Co., Ltd.", "Nov 2026", Decimal("18600000.00"), Decimal("12400000.00"),
               Decimal("20900000.00")]]),
            ("FROM fact_invoice_lines", ["month", "actual"],
             [["Oct 2026", Decimal("517494500.00")], ["Sep 2026", Decimal("472683500.00")]]),
            ("GROUP BY risk_level", ["k", "n"], [["High", 118], ["Medium", 107], ["Low", 633]]),
            ("FROM ml_customer_risk", ["customer_name", "risk_score", "risk_level", "reason", "last_invoice_date",
                                       "sales_last_3m", "sales_prev_3m", "change_pct"],
             [["Aurora Fluid Power Limited", Decimal("100.00"), "High", "No sales in the last 3 months",
               datetime.date(2026, 7, 17), Decimal("0.00"), Decimal("1200000.00"), Decimal("-100.00")]]),
            ("FROM ml_customer_segments", ["segment_name", "customers", "sales_inr", "avg_recency_days", "avg_invoices"],
             [["Big regular buyers", 387, Decimal("8698526133.00"), Decimal("41.2345"), Decimal("33.1000")]]),
            # 25-Nov: the cross-sell suggestions (ml_cross_sell replaces ml_product_pairs)
            ("AS strong_products", ["products", "suggestions", "strong", "strong_products", "stock_report_date", "data_to"],
             [[2514, 8363, Decimal("1896"), 900, REPORT, datetime.date(2026, 10, 31)]]),
            ("evidence = 'strong' ORDER BY", ["product_code", "product_description", "suggested_code",
                                              "suggested_description", "pair_invoices", "product_invoices",
                                              "confidence_pct", "lift", "rule_score", "evidence"],
             [["FG00020", "Seal kit", "FG00006", "Gear pump", 33, 120, Decimal("27.50"), Decimal("9.71"),
               Decimal("2.5000"), "strong"],
              ["FG00006", "Gear pump", "FG00020", "Seal kit", 33, 777, Decimal("4.25"), Decimal("9.71"),
               Decimal("0.3800"), "strong"],                       # the same two products: kept once
              ["FG02434", "Coupling", "FG02595", "Shaft", 12, 40, Decimal("30.00"), Decimal("20.10"),
               Decimal("0.3000"), "strong"]]),
            ("FROM ml_cross_sell_backtest", ["method", "used", "cases", "hit_rate_pct", "precision_pct", "recall_pct",
                                             "products_with_rules", "train_period", "test_period"],
             [["Cross-sell rules (top 5)", "Y", 16367, Decimal("19.38"), Decimal("5.86"), Decimal("9.04"), 2300,
               "02-Apr-2024 - 30-Apr-2026", "01-May-2026 - 31-Oct-2026"],
              ["Best sellers (top 5)", "N", 16367, Decimal("16.23"), Decimal("3.47"), Decimal("5.47"), 2300,
               "02-Apr-2024 - 30-Apr-2026", "01-May-2026 - 31-Oct-2026"]]),
            ("FROM ml_cross_sell WHERE product_code = %s", LOOKUP_COLUMNS,
             [_suggestion(1, "FG00020", 33, "4.25", "9.71", "strong", "120.000"),
              _suggestion(2, "FG02434", 4, "0.51", "3.10", "weak", "0.000")] if tuple(params) == ("FG00006",) else []),
            ("FROM dim_products WHERE product_code = %s", ["product_code", "product_description", "product_category"],
             [["FG09999", "Old item", "Pumps"]] if tuple(params) == ("FG09999",) else []),
            ("GROUP BY risk_priority", ["priority", "priority_rank", "materials", "reorder_materials", "reorder_qty",
                                        "reorder_value", "report_date"],
             [["High", 2, 65, Decimal("65"), Decimal("15943.000"), Decimal("56938290.00"), REPORT],
              ["Medium", 3, 33, Decimal("33"), Decimal("5606.000"), Decimal("16094460.00"), REPORT],
              ["Low", 4, 140, Decimal("0"), Decimal("0.000"), Decimal("0.00"), REPORT],
              ["Adequate", 5, 227, Decimal("0"), Decimal("0.000"), Decimal("0.00"), REPORT]]),
            ("FROM ml_reorder_plan", ["material_code", "material_description", "material_type", "risk_priority",
                                      "current_stock", "incoming_qty", "stock_position", "lead_time_days",
                                      "stock_cover_days", "runout_date", "order_by_date", "reorder_qty", "reorder_value"],
             [["RM0033", "Cast iron housing blank 33", "Cast iron housing blank", "High", Decimal("58.000"),
               Decimal("0.000"), Decimal("58.000"), 22, Decimal("11.1"), datetime.date(2026, 11, 11),
               datetime.date(2026, 10, 20), Decimal("236.000"), Decimal("2076800.00")]]),
            ("FROM ml_material_models", ["model", "wape_pct", "test_months", "chosen"],
             [["Gradient Boosting", Decimal("10.49"), "Aug 2026 - Oct 2026", "Y"],
              ["Random Forest", Decimal("10.80"), "Aug 2026 - Oct 2026", "N"],
              ["Extra Trees", Decimal("10.87"), "Aug 2026 - Oct 2026", "N"],
              ["Average of the last 6 months", Decimal("11.57"), "Aug 2026 - Oct 2026", "N"]]),
            ("FROM ml_material_forecast", ["month", "month_start", "forecast_qty"],
             [["Nov 2026", datetime.date(2026, 11, 1), Decimal("76622.111")],
              ["Dec 2026", datetime.date(2026, 12, 1), Decimal("75190.288")],
              ["Jan 2027", datetime.date(2027, 1, 1), Decimal("72245.650")]]),
        ]
        for marker, columns, rows in answers:
            if marker in sql:
                return {"columns": columns, "rows": rows, "truncated": False}
        raise AssertionError(f"unexpected SQL: {sql}")


@pytest.fixture
def fake_mysql(monkeypatch):
    def install(tables=()):
        fake = FakeWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        monkeypatch.setattr(warehouse, "schema", lambda: pytest.fail("insights must not use warehouse.schema()"))
        return fake
    return install


def test_a_stranger_must_sign_in(client, fake_mysql):
    fake_mysql()
    assert api_get(client, "api_insights").status_code == 401


def test_get_only(client, user, fake_mysql):
    fake_mysql()
    client.force_login(user)
    assert api_post(client, "api_insights", {}).status_code == 405


def test_before_the_first_run_it_is_not_ready(client, user, fake_mysql):
    fake_mysql(tables=())
    client.force_login(user)
    r = api_get(client, "api_insights")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is False and body["run_at"] is None and body["data_to"] is None
    assert body["forecast"]["months"] == [] and body["risk"]["customers"] == [] and "pairs" not in body
    assert body["cross_sell"] == {"products": 0, "suggestions": 0, "strong": 0, "strong_products": 0,
                                  "stock_report_date": None, "data_to": None, "rules": [], "backtest": None}
    assert body["risk"]["counts"] == {"High": 0, "Medium": 0, "Low": 0}
    assert body["reorder"]["counts"] == {p: 0 for p in insights.PRIORITIES}
    assert body["reorder"]["items"] == [] and body["reorder"]["model"] is None and body["reorder"]["months"] == []
    assert body["reorder"]["total"] == {"materials": 0, "reorder_qty": 0.0, "reorder_value": 0.0}
    assert "stockout" not in body


def test_mysql_down_is_not_a_500(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    r = api_get(client, "api_insights")
    assert r.status_code == 200 and r.json()["ready"] is False and r.json()["error"]


def test_the_full_reply_with_fake_rows(client, user, fake_mysql):
    fake = fake_mysql(tables=insights.ML_TABLES + OPTIONAL_TABLES)
    client.force_login(user)
    body = api_get(client, "api_insights").json()
    assert body["ready"] is True and body["error"] is None
    assert body["run_at"] == "2026-11-17T16:00:00" and body["data_to"] == "2026-10-31"
    fc = body["forecast"]
    assert fc["model"] == "Gradient boosting" and fc["mape_pct"] == 3.9
    # 19-Dec: last_year = the same sales month a year earlier; null when it is not in the data (never 0)
    assert fc["history"] == [{"month": "Sep 2026", "actual": 472683500.0, "last_year": None},
                             {"month": "Oct 2026", "actual": 517494500.0, "last_year": None}]
    assert fc["months"][0] == {"month": "Nov 2026", "period_start": "2026-10-21", "period_end": "2026-11-20",
                               "forecast": 535000000.0, "low": 498000000.0, "high": 571000000.0,
                               "low_wide": None, "high_wide": None, "last_year": None}   # 10-Dec: no 95 % range here
    assert fc["products"][0] == {"product_code": "FG00542", "product_description": "Pump", "month": "Nov 2026",
                                 "units": 143.0, "low_units": 120.5, "high_units": 170.2, "forecast": 5400000.0}
    assert fc["customers"][0]["customer_name"] == "Sakura Pump Japan Co., Ltd." and fc["customers"][0]["low"] == 12400000.0
    # 24-Nov: every product / customer has forecast rows - only the top 10 of each are read
    assert all("LIMIT 10" in sql for sql in fake.calls if "level = 'PRODUCT'" in sql or "level = 'CUSTOMER'" in sql)
    assert body["risk"]["counts"] == {"High": 118, "Medium": 107, "Low": 633}
    assert body["risk"]["customers"][0]["risk_score"] == 100.0
    assert body["risk"]["customers"][0]["last_invoice_date"] == "2026-07-17"
    assert body["segments"][0] == {"segment_name": "Big regular buyers", "customers": 387, "sales_inr": 8698526133.0,
                                   "avg_recency_days": 41.2, "avg_invoices": 33.1}
    assert "alerts" not in body                                   # the Unusual invoices part is removed
    # 25-Nov: the cross-sell part replaces the product pairs
    assert "pairs" not in body and not any("ml_product_pairs" in sql for sql in fake.calls)
    cs = body["cross_sell"]
    assert (cs["products"], cs["suggestions"], cs["strong"], cs["strong_products"]) == (2514, 8363, 1896, 900)
    assert cs["stock_report_date"] == "2026-10-31" and cs["data_to"] == "2026-10-31"
    assert [(r["product_code"], r["suggested_code"]) for r in cs["rules"]] == [("FG00020", "FG00006"),
                                                                              ("FG02434", "FG02595")]
    assert cs["rules"][0] == {"product_code": "FG00020", "product_description": "Seal kit", "suggested_code": "FG00006",
                              "suggested_description": "Gear pump", "pair_invoices": 33, "product_invoices": 120,
                              "confidence_pct": 27.5, "lift": 9.71, "rule_score": 2.5, "evidence": "strong"}
    rules_sql = [sql for sql in fake.calls if "evidence = 'strong' ORDER BY" in sql]
    assert len(rules_sql) == 1 and "ORDER BY rule_score DESC" in rules_sql[0] and "LIMIT 40" in rules_sql[0]
    assert cs["backtest"] == {
        "train_period": "02-Apr-2024 - 30-Apr-2026", "test_period": "01-May-2026 - 31-Oct-2026",
        "products_with_rules": 2300, "methods": [
            {"method": "Cross-sell rules (top 5)", "used": "Y", "cases": 16367, "hit_rate_pct": 19.38,
             "precision_pct": 5.86, "recall_pct": 9.04},
            {"method": "Best sellers (top 5)", "used": "N", "cases": 16367, "hit_rate_pct": 16.23,
             "precision_pct": 3.47, "recall_pct": 5.47}]}
    assert not any("WHERE product_code" in sql for sql in fake.calls)      # no lookup in the page's reply
    # 25-Nov: the raw-material reorder plan replaces the stock run-out
    assert "stockout" not in body and not any("ml_stock_runout" in sql for sql in fake.calls)
    reorder = body["reorder"]
    assert reorder["report_date"] == "2026-10-31" and reorder["materials"] == 465
    assert reorder["counts"] == {"Critical": 0, "High": 65, "Medium": 33, "Low": 140, "Adequate": 227}
    assert reorder["priorities"][0] == {"priority": "Critical", "materials": 0, "reorder_materials": 0,
                                        "reorder_qty": 0.0, "reorder_value": 0.0}
    assert reorder["priorities"][1] == {"priority": "High", "materials": 65, "reorder_materials": 65,
                                        "reorder_qty": 15943.0, "reorder_value": 56938290.0}
    assert reorder["total"] == {"materials": 98, "reorder_qty": 21549.0, "reorder_value": 73032750.0}
    assert reorder["items"][0] == {
        "material_code": "RM0033", "material_description": "Cast iron housing blank 33",
        "material_type": "Cast iron housing blank", "risk_priority": "High", "current_stock": 58.0, "incoming_qty": 0.0,
        "stock_position": 58.0, "lead_time_days": 22, "stock_cover_days": 11.1, "runout_date": "2026-11-11",
        "order_by_date": "2026-10-20", "reorder_qty": 236.0, "reorder_value": 2076800.0}
    assert reorder["model"] == {"name": "Gradient Boosting", "wape_pct": 10.49, "test_months": "Aug 2026 - Oct 2026",
                                "models": 4, "compared": [
                                    {"model": "Gradient Boosting", "wape_pct": 10.49},
                                    {"model": "Random Forest", "wape_pct": 10.8},
                                    {"model": "Extra Trees", "wape_pct": 10.87},
                                    {"model": "Average of the last 6 months", "wape_pct": 11.57}]}
    assert reorder["months"] == [{"month": "Nov 2026", "month_start": "2026-11-01", "forecast_qty": 76622.111},
                                 {"month": "Dec 2026", "month_start": "2026-12-01", "forecast_qty": 75190.288},
                                 {"month": "Jan 2027", "month_start": "2027-01-01", "forecast_qty": 72245.65}]
    items_sql = [sql for sql in fake.calls if "FROM ml_reorder_plan ORDER BY" in sql]
    assert len(items_sql) == 1 and "LIMIT 10" in items_sql[0]
    assert "ORDER BY priority_rank, stock_cover_days IS NULL, stock_cover_days" in items_sql[0]
    # the range ends of many materials are never added up
    assert not any("SUM(low_qty)" in sql or "SUM(high_qty)" in sql for sql in fake.calls)


def test_the_reorder_plan_without_its_model_and_forecast_tables(client, user, fake_mysql):
    """ml_reorder_plan alone (the other two tables missing): the plan is there, no model line, no months - and no
    query of a missing table."""
    fake = fake_mysql(tables=insights.ML_TABLES)
    client.force_login(user)
    body = api_get(client, "api_insights").json()
    assert body["ready"] is True and body["error"] is None
    assert body["reorder"]["counts"]["High"] == 65 and body["reorder"]["items"][0]["material_code"] == "RM0033"
    assert body["reorder"]["model"] is None and body["reorder"]["months"] == []
    assert not any("ml_material_" in sql for sql in fake.calls)
    # ml_cross_sell without its backtest table: the suggestions, no backtest line
    assert body["cross_sell"]["products"] == 2514 and body["cross_sell"]["backtest"] is None
    assert not any("ml_cross_sell_backtest" in sql for sql in fake.calls)


def test_the_cross_sell_part_is_left_out_without_its_table(client, user, fake_mysql):
    """An ML run from before 25-Nov (ml_product_pairs, no ml_cross_sell): not ready, the cross-sell part empty."""
    fake = fake_mysql(tables=[t for t in insights.ML_TABLES if t != "ml_cross_sell"] + ["ml_product_pairs"])
    client.force_login(user)
    body = api_get(client, "api_insights").json()
    assert body["ready"] is False and body["error"] is None
    assert body["cross_sell"]["rules"] == [] and body["cross_sell"]["backtest"] is None
    assert not any("ml_cross_sell" in sql or "ml_product_pairs" in sql for sql in fake.calls[1:])


# ------------------------------------------------------------------ /api/insights?cross_sell=<product code>
def test_the_cross_sell_lookup_gives_one_products_top_5(client, user, fake_mysql):
    fake = fake_mysql(tables=insights.ML_TABLES)
    client.force_login(user)
    r = api_get(client, "api_insights", data={"cross_sell": " fg00006 "})
    assert r.status_code == 200
    body = r.json()
    assert body["product_code"] == "FG00006" and body["error"] is None
    assert body["product"] == {"product_code": "FG00006", "product_description": "Gear pump GP-6",
                               "product_category": "Gear pumps"}
    assert [s["suggestion_rank"] for s in body["suggestions"]] == [1, 2]
    assert body["suggestions"][0] == {
        "suggestion_rank": 1, "suggested_code": "FG00020", "suggested_description": "Item FG00020",
        "suggested_category": "Spares", "pair_invoices": 33, "product_invoices": 777, "support_pct": 0.0104,
        "confidence_pct": 4.25, "lift": 9.71, "evidence": "strong", "suggested_stock": 120.0,
        "suggested_incoming": 0.0, "stock_report_date": "2026-10-31"}
    # only the one fixed query, the code a driver parameter; never the whole page
    assert len(fake.calls) == 1 and fake.params == [("FG00006",)]
    assert "LIMIT 5" in fake.calls[0] and "ORDER BY suggestion_rank" in fake.calls[0]


def test_the_cross_sell_lookup_of_a_product_without_suggestions_or_unknown(client, user, fake_mysql):
    fake_mysql(tables=insights.ML_TABLES)
    client.force_login(user)
    known = api_get(client, "api_insights", data={"cross_sell": "FG09999"}).json()
    assert known["suggestions"] == [] and known["product"]["product_description"] == "Old item"
    unknown = api_get(client, "api_insights", data={"cross_sell": "FG12345"}).json()
    assert unknown == {"product_code": "FG12345", "product": None, "suggestions": [], "error": None}


@pytest.mark.parametrize("code", ["", "   ", "FG' OR 1=1 --", "x" * 40, "FG 0006"])
def test_a_bad_cross_sell_code_is_a_400_and_reads_nothing(client, user, fake_mysql, code):
    fake = fake_mysql(tables=insights.ML_TABLES)
    client.force_login(user)
    r = api_get(client, "api_insights", data={"cross_sell": code})
    assert r.status_code == 400 and r.json()["suggestions"] == [] and r.json()["error"]
    assert fake.calls == []


def test_the_cross_sell_lookup_with_mysql_down_is_not_a_500(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    r = api_get(client, "api_insights", data={"cross_sell": "FG00006"})
    assert r.status_code == 200 and r.json()["suggestions"] == [] and r.json()["error"] == insights.LOOKUP_FAILED
