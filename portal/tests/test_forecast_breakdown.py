"""09-Dec: the breakdown of a company-forecast answer in the Assistant.

- api.is_company_forecast / the card's "forecast" flag: an answer whose SQL reads ml_sales_forecast at the level
  'TOTAL' (its chart gets the "By category / product / customer" buttons, a click on a month and the tooltip lines)
- insights.forecast_categories (/api/insights?forecast_categories=1): per forecast month the top 3 client categories
  and the 'Not classified' amount - one fixed read-only query, [] before the first ML run, never a 500
"""
import datetime
from decimal import Decimal

import pytest

from portal import api, insights
from portal.models import Conversation, Question
from portal.rag import warehouse

from portal.tests.test_views_ask import api_get

TOTAL_SQL = ("SELECT sales_month, forecast_inr, low_inr, high_inr FROM ml_sales_forecast "
             "WHERE level = 'TOTAL' ORDER BY period_start")


@pytest.mark.parametrize("sql, expected", [
    (TOTAL_SQL, True),
    ("select sales_month from ML_SALES_FORECAST where LEVEL='TOTAL'", True),
    ("SELECT * FROM ml_sales_forecast WHERE level IN ('TOTAL') ORDER BY period_start", True),
    ("SELECT product_code FROM ml_sales_forecast WHERE level = 'PRODUCT'", False),     # a product forecast
    ("SELECT customer_name FROM ml_sales_forecast WHERE level = 'CUSTOMER'", False),
    ("SELECT SUM(net_taxable_value) FROM fact_invoice_lines WHERE level = 'TOTAL'", False),  # no forecast table
    ("", False),
    (None, False),
])
def test_a_company_forecast_is_known_by_its_sql(sql, expected):
    assert api.is_company_forecast(sql) is expected


def _saved(user, sql, status="ok"):
    chat = Conversation.objects.create(user=user, title="Forecast")
    return Question.objects.create(user=user, conversation=chat, text="what is my next 6 months sales",
                                   answer="Nov 2026 about INR 54.8 Cr ...", sql=sql, status=status, rows_count=6)


@pytest.mark.django_db
def test_the_card_of_a_company_forecast_answer_says_forecast(user):
    assert api._card(_saved(user, TOTAL_SQL))["forecast"] is True


@pytest.mark.django_db
def test_other_cards_are_no_forecast(user):
    assert api._card(_saved(user, "SELECT 1 FROM ml_sales_forecast WHERE level = 'PRODUCT'"))["forecast"] is False
    assert api._card(_saved(user, "", status="general"))["forecast"] is False
    assert api._card(_saved(user, TOTAL_SQL, status="error"))["forecast"] is False   # no rows: no breakdown


# ------------------------------------------------------------------ /api/insights?forecast_categories=1
CATEGORY_ROWS = [  # in month order, biggest category first (as the SQL orders them)
    ["Nov 2026", datetime.date(2026, 10, 21), "Not classified", Decimal("180000000.00")],
    ["Nov 2026", datetime.date(2026, 10, 21), "GCI", Decimal("62000000.00")],
    ["Nov 2026", datetime.date(2026, 10, 21), "Procon Pumps", Decimal("58000000.00")],
    ["Nov 2026", datetime.date(2026, 10, 21), "YTH-PARTS", Decimal("55000000.00")],
    ["Nov 2026", datetime.date(2026, 10, 21), "Trochoid pumps", Decimal("50000000.00")],
    ["Dec 2026", datetime.date(2026, 11, 21), "GCI", Decimal("60000000.00")],
]


class FakeWarehouse:
    def __init__(self, tables=("ml_sales_forecast",), rows=CATEGORY_ROWS):
        self.tables, self.rows, self.calls, self.params = tables, rows, [], []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        self.params.append(tuple(params))
        if "information_schema.tables" in sql:
            return {"columns": ["name"], "rows": [[t] for t in self.tables], "truncated": False}
        assert sql == insights.FORECAST_CATEGORIES_SQL and params == ()
        return {"columns": ["sales_month", "period_start", "category", "forecast_inr"], "rows": self.rows,
                "truncated": False}


def test_each_month_gets_its_top_3_categories_and_the_not_classified_amount(monkeypatch):
    fake = FakeWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    reply = insights.forecast_categories()
    assert reply["error"] is None
    assert [m["sales_month"] for m in reply["months"]] == ["Nov 2026", "Dec 2026"]
    nov = reply["months"][0]
    assert nov["top"] == [{"category": "GCI", "forecast_inr": 62000000.0},
                          {"category": "Procon Pumps", "forecast_inr": 58000000.0},
                          {"category": "YTH-PARTS", "forecast_inr": 55000000.0}]
    assert nov["not_classified"] == 180000000.0
    assert nov["products_inr"] == 405000000.0          # every category, also the 4th and Not classified
    assert reply["months"][1] == {"sales_month": "Dec 2026", "top": [{"category": "GCI", "forecast_inr": 60000000.0}],
                                  "not_classified": 0.0, "products_inr": 60000000.0}


def test_the_query_is_fixed_and_reads_the_product_rows_by_client_category():
    sql = insights.FORECAST_CATEGORIES_SQL
    assert "level = 'PRODUCT'" in sql and "COALESCE(p.product_category, 'Not classified')" in sql
    assert "%s" not in sql and "TOTAL" not in sql and "CUSTOMER" not in sql


def test_before_the_first_ml_run_there_are_no_months(monkeypatch):
    fake = FakeWarehouse(tables=())
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    assert insights.forecast_categories() == {"months": [], "error": None}
    assert len(fake.calls) == 1   # only the table check


def test_mysql_down_is_a_message_not_a_500(monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    assert insights.forecast_categories() == {"months": [], "error": insights.CATEGORIES_FAILED}


@pytest.mark.django_db
def test_the_api_gives_it_to_a_signed_in_user_only(client, user, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse())
    assert api_get(client, "api_insights", data={"forecast_categories": "1"}).status_code == 401
    client.force_login(user)
    r = api_get(client, "api_insights", data={"forecast_categories": "1"})
    assert r.status_code == 200
    body = r.json()
    assert body["error"] is None and body["months"][0]["top"][0]["category"] == "GCI"
