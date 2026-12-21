"""19-Dec: the 'Last year' line of the sales forecast chart (/api/insights, insights._forecast / _sales_months).

- every history row and every forecast month has last_year = the real net sales of the same sales month one year
  earlier ('Oct 2026' -> 'Oct 2025'), read with the history in ONE query of the last 24 complete sales months
- null when that month is not in the data - never 0 (a real 0 stays 0)
- the query: fixed SQL with driver parameters, SUM(net_taxable_value), sales months 21st to 20th (dim_calendar),
  only months that are whole inside the window and end by data_to, never a line dated after today
- the 12 history months are still the newest 12; the months before them are only used for last_year
"""
import datetime
from decimal import Decimal

import pytest

from portal import insights
from portal.rag import warehouse
from portal.tests.test_insights_interval import FakeWarehouse as IntervalWarehouse
from portal.tests.test_views_ask import api_get

NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def sales_months(first_year, first_month, count):
    """'Nov 2024', 'Dec 2024', ... count names from the given month on, oldest first."""
    names, year, month = [], first_year, first_month
    for _ in range(count):
        names.append(f"{NAMES[month - 1]} {year}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return names


# 24 complete sales months Nov 2024 .. Oct 2026; the actual of month i = 400 + i (INR Cr) - easy to check
MONTHS_24 = sales_months(2024, 11, 24)
ACTUAL = {name: Decimal(f"{400 + i}0000000.00") for i, name in enumerate(MONTHS_24)}
FORECAST_MONTHS = [("Nov 2026", datetime.date(2026, 10, 21), datetime.date(2026, 11, 20)),
                   ("Dec 2026", datetime.date(2026, 11, 21), datetime.date(2026, 12, 20)),
                   ("Jan 2027", datetime.date(2026, 12, 21), datetime.date(2027, 1, 20))]


class FakeWarehouse(IntervalWarehouse):
    """The forecast part of test_insights_interval, with its own sales months (newest first, as the SQL orders)."""

    def __init__(self, months=None, **kwargs):
        super().__init__(**kwargs)
        self.months = ACTUAL if months is None else months
        self.sales_params = []

    def __call__(self, sql, params=(), max_rows=500):
        if "FROM fact_invoice_lines" in sql:
            self.calls.append(sql)
            self.sales_params.append((tuple(params), max_rows))
            rows = [[name, value] for name, value in reversed(list(self.months.items()))]
            return {"columns": ["month", "actual"], "rows": rows[:max_rows], "truncated": False}
        if "f.level = 'TOTAL'" in sql:
            self.calls.append(sql)
            return {"columns": ["month", "period_start", "period_end", "forecast", "low", "high", "low_wide",
                                "high_wide", "model_name", "mape_pct"],
                    "rows": [[name, start, end, Decimal("535000000.00"), Decimal("498000000.00"),
                              Decimal("571000000.00"), None, None, "Gradient boosting", Decimal("3.90")]
                             for name, start, end in FORECAST_MONTHS], "truncated": False}
        return super().__call__(sql, params, max_rows)


def _forecast(monkeypatch, **kwargs):
    fake = FakeWarehouse(**kwargs)
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    reply = insights.build()
    assert reply["error"] is None
    return reply["forecast"], fake


def test_the_same_sales_month_one_year_earlier():
    assert insights.year_before("Oct 2026") == "Oct 2025"
    assert insights.year_before(" Jan 2027 ") == "Jan 2026"
    assert insights.year_before("2026-10") is None and insights.year_before(None) is None


def test_every_history_month_gets_last_year_and_the_newest_12_are_shown(monkeypatch):
    fc, _ = _forecast(monkeypatch)
    history = fc["history"]
    assert [h["month"] for h in history] == MONTHS_24[12:]                      # Nov 2025 .. Oct 2026
    assert history[0] == {"month": "Nov 2025", "actual": 4120000000.0, "last_year": 4000000000.0}   # Nov 2024
    assert history[-1] == {"month": "Oct 2026", "actual": 4230000000.0, "last_year": 4110000000.0}  # Oct 2025
    assert all(h["last_year"] == float(ACTUAL[insights.year_before(h["month"])]) for h in history)


def test_every_forecast_month_gets_last_year(monkeypatch):
    fc, _ = _forecast(monkeypatch)
    by_month = {m["month"]: m for m in fc["months"]}
    assert by_month["Nov 2026"]["last_year"] == float(ACTUAL["Nov 2025"])
    assert by_month["Dec 2026"]["last_year"] == float(ACTUAL["Dec 2025"])
    assert by_month["Jan 2027"]["last_year"] == float(ACTUAL["Jan 2026"])
    # the old fields stay as they were
    assert by_month["Nov 2026"]["forecast"] == 535000000.0 and by_month["Nov 2026"]["period_start"] == "2026-10-21"


def test_a_month_that_is_not_in_the_data_is_null_never_0(monkeypatch):
    # only the last 14 months are in the data: Sep 2025 .. Oct 2026; Oct 2025 had a real 0 (e.g. credit notes = invoices)
    months = {name: ACTUAL[name] for name in MONTHS_24[10:]}
    months["Oct 2025"] = Decimal("0.00")
    fc, _ = _forecast(monkeypatch, months=months)
    by_month = {h["month"]: h for h in fc["history"]}
    assert by_month["Nov 2025"]["last_year"] is None and by_month["Aug 2026"]["last_year"] is None
    assert by_month["Sep 2026"]["last_year"] == float(ACTUAL["Sep 2025"])
    assert by_month["Oct 2026"]["last_year"] == 0.0                              # a real 0 stays 0
    assert fc["months"][0]["last_year"] == float(ACTUAL["Nov 2025"])
    # a forecast month whose month last year is missing
    fc, _ = _forecast(monkeypatch, months={name: ACTUAL[name] for name in MONTHS_24[14:]})
    assert [m["last_year"] for m in fc["months"]] == [None, None, float(ACTUAL["Jan 2026"])]
    assert all(m["last_year"] is None for m in fc["history"][:2])


def test_no_sales_rows_gives_null_everywhere(monkeypatch):
    fc, _ = _forecast(monkeypatch, months={})
    assert fc["history"] == [] and all(m["last_year"] is None for m in fc["months"])


def test_one_fixed_query_of_24_whole_sales_months_never_after_today(monkeypatch):
    fc, fake = _forecast(monkeypatch)
    sales_sql = [sql for sql in fake.calls if "FROM fact_invoice_lines" in sql]
    assert len(sales_sql) == 1                                                  # history and last year: one read
    sql = sales_sql[0]
    assert sql == insights.SALES_MONTHS_SQL
    assert "SUM(il.net_taxable_value) AS actual" in sql                         # net sales, credit notes negative
    assert "JOIN dim_calendar c ON c.date_id = il.invoice_date_id" in sql       # the sales month of the calendar
    assert "GROUP BY c.sales_month, c.sales_period_start ORDER BY c.sales_period_start DESC LIMIT 24" in sql
    assert "il.invoice_date <= CURDATE()" in sql                                # never a line after today
    assert "c.sales_period_start >= %s AND c.sales_period_end <= %s" in sql     # whole months only, up to data_to
    assert "document_type" not in sql and "'2026" not in sql                    # no filter written into the SQL
    (params, max_rows), = fake.sales_params
    since = datetime.date(2026, 10, 31) - datetime.timedelta(days=31 * 25)
    assert params == (since.isoformat(), "2026-10-31", since.isoformat(), "2026-10-31") and max_rows == 24
    # the window reaches back past the start of the oldest of the 24 months (Nov 2024 starts on 21-Oct-2024)
    assert since < datetime.date(2024, 10, 21)


def test_before_the_first_run_nothing_is_read():
    assert insights._sales_months(None) == [] and insights._sales_months("") == []


@pytest.mark.django_db
def test_the_api_sends_last_year(client, user, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse())
    client.force_login(user)
    body = api_get(client, "api_insights").json()
    assert body["forecast"]["history"][-1]["last_year"] == 4110000000.0
    assert body["forecast"]["months"][0]["last_year"] == 4120000000.0
