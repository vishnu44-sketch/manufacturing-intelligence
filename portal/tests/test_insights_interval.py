"""10-Dec: the ranges of the sales forecast in /api/insights - the target level, the wider range and how often
the ranges of past backtests really held the actual value (insights._forecast / _interval).

- the new fields: low_wide / high_wide per month and customer, low_units_wide / high_units_wide and the INR bounds
  per product, and forecast.interval (target 80, wide 95, calibrated, the months tested, the coverage rows)
- a row with too few tested values keeps its counts and never gets a percentage (coverage_pct null, enough false)
- an ML run from before 10-Dec: no ml_forecast_coverage and / or no *_95 columns - the reply is as before, with
  interval null and the wide values null; the *_95 columns are never named in the SQL then
- the coverage table is optional: without it the page is still "ready"
"""
import datetime
from decimal import Decimal

import pytest

from portal import insights
from portal.rag import warehouse

from portal.tests.test_views_ask import api_get

OLD_TABLES = ("ml_run_log", "ml_sales_forecast")
NEW_TABLES = OLD_TABLES + ("ml_forecast_coverage",)
OLD_COLUMNS = ("level", "sales_month", "period_start", "period_end", "forecast_inr", "low_inr", "high_inr",
               "forecast_units", "low_units", "high_units", "model_name", "mape_pct")
NEW_COLUMNS = OLD_COLUMNS + insights.WIDE_COLUMNS
COVERAGE_COLUMNS = ["level", "measure", "interval_pct", "horizon_months", "hits", "tested", "tested_months",
                    "coverage_pct", "enough_data", "calibrated", "tested_from_month", "tested_to_month"]


def _coverage(level, measure, pct, horizon, hits, tested, months, coverage, enough="Y"):
    return [level, measure, pct, horizon, hits, tested, months, None if coverage is None else Decimal(coverage),
            enough, "Y", "Nov 2025", "Oct 2026"]


COVERAGE_ROWS = [
    _coverage("CUSTOMER", "INR", 80, 0, 2300, 3000, 12, "76.67"),
    _coverage("PRODUCT", "UNITS", 80, 0, 4100, 5000, 12, "82.00"),
    _coverage("TOTAL", "INR", 80, 0, 41, 54, 12, "75.93"),
    _coverage("TOTAL", "INR", 80, 1, 10, 12, 12, "83.33"),
    _coverage("TOTAL", "INR", 80, 6, 3, 4, 4, None, enough="N"),          # too few months tested
    _coverage("TOTAL", "INR", 95, 0, 50, 54, 12, "92.59"),
    _coverage("TOTAL", "INR", 95, 6, 4, 4, 4, "100.00", enough="N"),      # a percentage of a too-small sample
]


class FakeWarehouse:
    """Answers the SQL of the forecast part; `tables` = the ml_* tables that exist, `columns` = the columns of
    ml_sales_forecast. A *_95 column the table does not have is a failure, as in MySQL."""

    def __init__(self, tables=NEW_TABLES, columns=NEW_COLUMNS, coverage=COVERAGE_ROWS, coverage_error=None):
        self.tables, self.columns, self.coverage, self.coverage_error = tables, columns, coverage, coverage_error
        self.calls = []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        reply = lambda columns, rows: {"columns": columns, "rows": rows, "truncated": False}
        if "information_schema.tables" in sql:
            return reply(["name"], [[t] for t in self.tables])
        if "information_schema.columns" in sql:
            assert tuple(params)[1] == "ml_sales_forecast"
            return reply(["name"], [[c] for c in self.columns])
        if "FROM ml_run_log" in sql:
            return reply(["run_at", "data_to"], [[datetime.datetime(2026, 11, 17, 16, 0), datetime.date(2026, 10, 31)]])
        if "FROM ml_forecast_coverage" in sql:
            assert "ml_forecast_coverage" in self.tables, "the missing table was read"
            if self.coverage_error:
                raise self.coverage_error
            return reply(COVERAGE_COLUMNS, self.coverage)
        if "FROM fact_invoice_lines" in sql:
            return reply(["month", "actual"], [["Oct 2026", Decimal("517494500.00")]])
        wide = "_95" in sql
        if wide and not all(c in self.columns for c in insights.WIDE_COLUMNS):
            raise warehouse.QueryError("Unknown column 'f.low_inr_95' in 'field list'")
        ends = (lambda low, high: [Decimal(low), Decimal(high)]) if wide else (lambda low, high: [None, None])
        if "f.level = 'TOTAL'" in sql:
            return reply(["month", "period_start", "period_end", "forecast", "low", "high", "low_wide", "high_wide",
                          "model_name", "mape_pct"],
                         [["Nov 2026", datetime.date(2026, 10, 21), datetime.date(2026, 11, 20), Decimal("535000000.00"),
                           Decimal("498000000.00"), Decimal("571000000.00"), *ends("470000000.00", "600000000.00"),
                           "Gradient boosting", Decimal("3.90")]])
        if "f.level = 'PRODUCT'" in sql:
            return reply(["product_code", "product_description", "month", "units", "low_units", "high_units",
                          "low_units_wide", "high_units_wide", "forecast", "low", "high"],
                         [["FG00542", "Pump", "Nov 2026", Decimal("143.0"), Decimal("120.5"), Decimal("170.2"),
                           *ends("105.0", "190.4"), Decimal("5400000.00"), Decimal("4600000.00"), Decimal("6300000.00")]])
        if "f.level = 'CUSTOMER'" in sql:
            return reply(["customer_code", "customer_name", "month", "forecast", "low", "high", "low_wide", "high_wide"],
                         [["C0001", "Sakura Pump Japan Co., Ltd.", "Nov 2026", Decimal("18600000.00"),
                           Decimal("12400000.00"), Decimal("20900000.00"), *ends("9000000.00", "24000000.00")]])
        raise AssertionError(f"unexpected SQL: {sql}")


def _forecast(monkeypatch, **kwargs):
    fake = FakeWarehouse(**kwargs)
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    reply = insights.build()
    assert reply["error"] is None
    return reply["forecast"], fake


def test_the_wider_range_and_the_interval_of_a_new_run(monkeypatch):
    fc, fake = _forecast(monkeypatch)
    assert fc["months"][0] == {"month": "Nov 2026", "period_start": "2026-10-21", "period_end": "2026-11-20",
                               "forecast": 535000000.0, "low": 498000000.0, "high": 571000000.0,
                               "low_wide": 470000000.0, "high_wide": 600000000.0, "last_year": None}
    assert fc["products"][0] == {"product_code": "FG00542", "product_description": "Pump", "month": "Nov 2026",
                                 "units": 143.0, "low_units": 120.5, "high_units": 170.2, "low_units_wide": 105.0,
                                 "high_units_wide": 190.4, "forecast": 5400000.0, "low": 4600000.0, "high": 6300000.0}
    assert fc["customers"][0] == {"customer_code": "C0001", "customer_name": "Sakura Pump Japan Co., Ltd.",
                                  "month": "Nov 2026", "forecast": 18600000.0, "low": 12400000.0, "high": 20900000.0,
                                  "low_wide": 9000000.0, "high_wide": 24000000.0}
    assert fc["model"] == "Gradient boosting" and fc["mape_pct"] == 3.9          # the point forecast's error, as before
    interval = fc["interval"]
    assert {k: v for k, v in interval.items() if k != "coverage"} == {
        "target_pct": 80, "wide_pct": 95, "calibrated": True, "tested_from": "Nov 2025", "tested_to": "Oct 2026"}
    assert len(interval["coverage"]) == len(COVERAGE_ROWS)
    # the target level (interval_pct) and the observed coverage (hits of tested) are separate values
    assert interval["coverage"][2] == {"level": "TOTAL", "measure": "INR", "interval_pct": 80, "horizon": 0, "hits": 41,
                                       "tested": 54, "tested_months": 12, "coverage_pct": 75.9, "enough": True}
    assert interval["coverage"][0]["level"] == "CUSTOMER" and interval["coverage"][1]["measure"] == "UNITS"
    # the 80 % range is still low_inr / high_inr; the wider one is read from the *_95 columns
    total_sql = next(sql for sql in fake.calls if "f.level = 'TOTAL'" in sql)
    assert "f.low_inr AS low, f.high_inr AS high" in total_sql
    assert "f.low_inr_95 AS low_wide, f.high_inr_95 AS high_wide" in total_sql
    product_sql = next(sql for sql in fake.calls if "f.level = 'PRODUCT'" in sql)
    assert "f.low_units_95 AS low_units_wide, f.high_units_95 AS high_units_wide" in product_sql
    assert all("LIMIT 10" in sql for sql in fake.calls if "'PRODUCT'" in sql or "'CUSTOMER'" in sql)


def test_a_small_sample_keeps_its_counts_and_gets_no_percentage(monkeypatch):
    fc, _ = _forecast(monkeypatch)
    by_key = {(c["interval_pct"], c["horizon"]): c for c in fc["interval"]["coverage"] if c["level"] == "TOTAL"}
    assert by_key[(80, 6)] == {"level": "TOTAL", "measure": "INR", "interval_pct": 80, "horizon": 6, "hits": 3,
                               "tested": 4, "tested_months": 4, "coverage_pct": None, "enough": False}
    # enough_data 'N' wins over a percentage in the table: 4 of 4 is never sent as 100 %
    assert by_key[(95, 6)]["coverage_pct"] is None and by_key[(95, 6)]["enough"] is False
    assert (by_key[(95, 6)]["hits"], by_key[(95, 6)]["tested"]) == (4, 4)
    assert by_key[(80, 1)]["coverage_pct"] == 83.3 and by_key[(80, 1)]["enough"] is True


def test_an_older_run_without_the_table_and_the_columns_is_as_before(monkeypatch):
    fc, fake = _forecast(monkeypatch, tables=OLD_TABLES, columns=OLD_COLUMNS)
    assert fc["interval"] is None
    assert fc["months"][0] == {"month": "Nov 2026", "period_start": "2026-10-21", "period_end": "2026-11-20",
                               "forecast": 535000000.0, "low": 498000000.0, "high": 571000000.0,
                               "low_wide": None, "high_wide": None, "last_year": None}
    assert fc["products"][0]["units"] == 143.0 and fc["products"][0]["low_units"] == 120.5
    assert fc["products"][0]["low_units_wide"] is None and fc["products"][0]["high_units_wide"] is None
    assert fc["customers"][0]["low"] == 12400000.0 and fc["customers"][0]["low_wide"] is None
    # neither the missing columns nor the missing table is ever named in a query
    assert not any("_95" in sql or "ml_forecast_coverage" in sql for sql in fake.calls)


def test_the_columns_without_the_coverage_table(monkeypatch):
    """The wider range is there, the backtest table is not: the wide values are sent, no coverage is claimed."""
    fc, fake = _forecast(monkeypatch, tables=OLD_TABLES, columns=NEW_COLUMNS)
    assert fc["interval"] is None and fc["months"][0]["low_wide"] == 470000000.0
    assert not any("ml_forecast_coverage" in sql for sql in fake.calls)


def test_the_coverage_table_without_the_columns(monkeypatch):
    """The backtest table is there, the wider columns are not: the coverage is sent, no wider level is named."""
    fc, fake = _forecast(monkeypatch, tables=NEW_TABLES, columns=OLD_COLUMNS)
    assert fc["interval"]["target_pct"] == 80 and fc["interval"]["wide_pct"] is None
    assert fc["months"][0]["low_wide"] is None and not any("_95" in sql for sql in fake.calls)


def test_only_some_of_the_wide_columns_count_as_none(monkeypatch):
    fc, fake = _forecast(monkeypatch, columns=OLD_COLUMNS + ("low_inr_95", "high_inr_95"))
    assert fc["months"][0]["low_wide"] is None and fc["interval"]["wide_pct"] is None
    assert not any("_95" in sql for sql in fake.calls)


@pytest.mark.parametrize("kwargs", [
    {"coverage": []},                                                           # the table is empty
    {"coverage_error": warehouse.QueryError("Unknown column 'hits' in 'field list'")},   # a table of another shape
])
def test_a_coverage_table_that_is_empty_or_unreadable_gives_no_interval(monkeypatch, kwargs):
    fc, _ = _forecast(monkeypatch, **kwargs)
    assert fc["interval"] is None
    assert fc["months"][0]["forecast"] == 535000000.0 and fc["months"][0]["low_wide"] == 470000000.0


def test_the_coverage_table_is_optional_so_an_older_run_stays_ready():
    assert insights.FORECAST_COVERAGE == "ml_forecast_coverage"
    assert insights.FORECAST_COVERAGE not in insights.ML_TABLES and insights.FORECAST_COVERAGE in insights.OPTIONAL_TABLES
    assert insights.empty()["forecast"]["interval"] is None


def test_the_coverage_query_is_fixed_and_reads_its_columns_by_name():
    sql = insights.FORECAST_COVERAGE_SQL
    assert "*" not in sql and "%s" not in sql
    for column in COVERAGE_COLUMNS:
        assert column in sql


@pytest.mark.django_db
def test_the_api_sends_the_interval(client, user, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse())
    client.force_login(user)
    body = api_get(client, "api_insights").json()
    assert body["forecast"]["interval"]["coverage"][2]["hits"] == 41
    assert body["forecast"]["months"][0]["high_wide"] == 600000000.0
