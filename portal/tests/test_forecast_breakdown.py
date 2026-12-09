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


# ------------------------------------------------------------------ 10-Dec: actual sales by sales month
MONTHLY_SQL = ("SELECT c.sales_month, c.sales_period_start AS period_start, c.sales_period_end AS period_end, "
               "ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr FROM fact_invoice_lines il "
               "JOIN dim_calendar c ON c.date_id = il.invoice_date_id WHERE c.sales_year = '2627' "
               "GROUP BY c.sales_month, c.sales_period_start, c.sales_period_end ORDER BY c.sales_period_start")


@pytest.mark.parametrize("sql, expected", [
    (MONTHLY_SQL, True),
    ("select c.sales_month, sum(il.net_taxable_value) from FACT_INVOICE_LINES il join dim_calendar c "
     "on c.date_id = il.invoice_date_id group by c.sales_period_no, c.sales_month order by c.sales_period_no", True),
    ("SELECT c.sales_month, SUM(il.net_taxable_value) FROM fact_invoice_lines il JOIN dim_calendar c "
     "ON c.date_id = il.invoice_date_id GROUP BY 1 ORDER BY 1", True),
    # split by something else: not a trend (its rows already have the split)
    ("SELECT c.sales_month, p.product_category, SUM(il.net_taxable_value) FROM fact_invoice_lines il "
     "JOIN dim_calendar c ON c.date_id = il.invoice_date_id JOIN dim_products p ON p.product_id = il.product_id "
     "GROUP BY c.sales_month, p.product_category", False),
    ("SELECT cu.customer_name, SUM(il.net_taxable_value) FROM fact_invoice_lines il JOIN dim_calendar c "
     "ON c.date_id = il.invoice_date_id JOIN dim_customers cu ON cu.customer_id = il.customer_id "
     "WHERE c.sales_month = 'Oct 2026' GROUP BY cu.customer_name", False),
    # calendar months, one total, the forecast, orders: no
    ("SELECT c.month_year, SUM(il.net_taxable_value) FROM fact_invoice_lines il JOIN dim_calendar c "
     "ON c.date_id = il.invoice_date_id GROUP BY c.month_year", False),
    ("SELECT SUM(il.net_taxable_value) FROM fact_invoice_lines il JOIN dim_calendar c "
     "ON c.date_id = il.invoice_date_id WHERE c.sales_month = 'Oct 2026'", False),
    (TOTAL_SQL, False),
    ("SELECT c.sales_month, SUM(f.forecast_inr) FROM ml_sales_forecast f JOIN fact_invoice_lines il ON 1=0 "
     "JOIN dim_calendar c ON 1=0 GROUP BY c.sales_month", False),
    ("SELECT c.sales_month, SUM(so.line_value) FROM fact_sales_order_lines so JOIN dim_calendar c "
     "ON c.date_id = so.order_date_id GROUP BY c.sales_month", False),
    ("", False),
    (None, False),
])
def test_an_actual_sales_trend_is_known_by_its_sql(sql, expected):
    assert api.is_sales_trend(sql) is expected


@pytest.mark.django_db
def test_the_card_of_a_monthly_sales_answer_says_sales_trend(user):
    card = api._card(_saved(user, MONTHLY_SQL))
    assert card["sales_trend"] is True and card["forecast"] is False
    assert api._card(_saved(user, TOTAL_SQL))["sales_trend"] is False
    assert api._card(_saved(user, MONTHLY_SQL, status="error"))["sales_trend"] is False   # no rows: no breakdown


SALES_ROWS = [  # in month order, biggest category first (as the SQL orders them)
    ["Oct 2026", datetime.date(2026, 9, 21), "Not classified", Decimal("172627916.00")],
    ["Oct 2026", datetime.date(2026, 9, 21), "GCI", Decimal("64198334.50")],
    ["Oct 2026", datetime.date(2026, 9, 21), "Procon Pumps", Decimal("56211572.50")],
    ["Oct 2026", datetime.date(2026, 9, 21), "YTH-PARTS", Decimal("52402301.50")],
    ["Oct 2026", datetime.date(2026, 9, 21), "Trochoid pumps", Decimal("50000000.00")],
    ["Nov 2026", datetime.date(2026, 10, 21), "GCI", Decimal("-1000.00")],
]


class FakeSales:
    def __init__(self):
        self.calls = []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        assert sql == insights.SALES_CATEGORIES_SQL and params == ()
        return {"columns": ["sales_month", "period_start", "category", "net_sales_inr"], "rows": SALES_ROWS,
                "truncated": False}


def test_each_sales_month_gets_its_top_3_categories_its_not_classified_and_its_total(monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeSales())
    reply = insights.sales_categories()
    assert reply["error"] is None
    oct_ = reply["months"][0]
    assert oct_["top"] == [{"category": "GCI", "net_sales_inr": 64198334.5},
                           {"category": "Procon Pumps", "net_sales_inr": 56211572.5},
                           {"category": "YTH-PARTS", "net_sales_inr": 52402301.5}]
    assert oct_["not_classified"] == 172627916.0
    assert oct_["total_inr"] == 395440124.5             # every category, also the 4th and Not classified
    assert reply["months"][1]["top"] == [{"category": "GCI", "net_sales_inr": -1000.0}]   # credit notes stay negative


def test_the_sales_query_is_fixed_net_sales_by_sales_month_and_client_category():
    sql = insights.SALES_CATEGORIES_SQL
    assert "SUM(il.net_taxable_value)" in sql and "c.sales_month" in sql and "CURDATE()" in sql
    assert "COALESCE(p.product_category, 'Not classified')" in sql and "%s" not in sql and "ml_" not in sql


def test_sales_categories_mysql_down_is_a_message_not_a_500(monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    assert insights.sales_categories() == {"months": [], "error": insights.SALES_CATEGORIES_FAILED}


@pytest.mark.django_db
def test_the_api_gives_the_sales_categories_to_a_signed_in_user_only(client, user, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeSales())
    assert api_get(client, "api_insights", data={"sales_categories": "1"}).status_code == 401
    client.force_login(user)
    r = api_get(client, "api_insights", data={"sales_categories": "1"})
    assert r.status_code == 200 and r.json()["months"][0]["top"][0]["category"] == "GCI"
