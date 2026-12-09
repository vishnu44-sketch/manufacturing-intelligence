"""Actual figures given for a future question must name their period (portal/answer_verify.py check 12, 23-Nov).

23-Nov (local model, data up to 31-Oct-2026): "what is our next 6 month top 2 products can be sold" - there is no unit
forecast, so the app gave the ACTUAL units of the last 6 complete sales months (May-Oct 2026 = 21-Apr-2026 to
20-Oct-2026): FG00542 925 units and FG02256 706 units - right numbers, but the answer said "These figures represent the
highest sales volumes among all products in the dataset", which reads like all time. Now a future / forecast question
(agent.future_asked) answered from fact_invoice_lines whose answer names no month, date or "last N months" of the
figures' period is sent back ONCE with the period worked out from the rows or the SQL. Never flagged: an answer that
names the period, a past question, a forecast answer from ml_sales_forecast, a question that also asks actual sales.
The AI and MySQL are fakes (no Groq call, no local model).
Run with:  python -m pytest -q portal/tests/test_actuals_period.py
"""
import datetime
from decimal import Decimal

import pytest

from portal import answer_verify
from portal.rag import agent
from portal.tests.test_agent import mysql, use_fake_ai  # noqa: F401

pytestmark = pytest.mark.django_db  # agent.explain() may save

QUESTION = "what is our next 6 month top 2 products can be sold"
NEW_WORDING = "which 3 items will sell the most over the coming half year?"
DATA_END = datetime.date(2026, 10, 31)
# the actual units of the last 6 complete sales months (the true top 3 of the laptop database)
SQL = """SELECT p.product_code, p.product_description, SUM(il.net_quantity) AS units_sold
FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_products p ON p.product_id = il.product_id
WHERE il.document_type = 'INVOICE'
  AND c.sales_month IN ('May 2026', 'Jun 2026', 'Jul 2026', 'Aug 2026', 'Sep 2026', 'Oct 2026')
GROUP BY p.product_code, p.product_description ORDER BY units_sold DESC LIMIT 2"""
COLUMNS = ["product_code", "product_description", "units_sold"]
ROWS = [["FG00542", "YTH-PARTS TX-325-3A 2.2kW (415V 50Hz)", Decimal("925.000")],
        ["FG02256", "GCI VT-120-2C 1.5kW (415V 50Hz)", Decimal("706.000")]]
# the 23-Nov answer (its sentences word for word, the product names of the rows)
WRONG_ANSWER = ("There is no unit forecast for products. The top two products by actual units sold are YTH-PARTS "
                "TX-325-3A 2.2kW (415V 50Hz) (FG00542) with 925 units and GCI VT-120-2C 1.5kW (415V 50Hz) (FG02256) "
                "with 706 units. These figures represent the highest sales volumes among all products in the dataset.")
RIGHT_ANSWER = ("There is no unit forecast for products. In the last 6 complete sales months (May 2026 to Oct 2026), "
                "the top two products by actual units sold were YTH-PARTS TX-325-3A 2.2kW (415V 50Hz) (FG00542) with "
                "925 units and GCI VT-120-2C 1.5kW (415V 50Hz) (FG02256) with 706 units.")


def result_of(text=QUESTION, sql=SQL, columns=COLUMNS, rows=ROWS):
    return agent.AskResult(text=text, status="ok", sql=sql, columns=columns, rows=rows, truncated=False)


@pytest.fixture(autouse=True)
def data_dates(monkeypatch):
    """The invoice data of the laptop database: up to 31-Oct-2026; today 23-Nov-2026."""
    monkeypatch.setattr(agent, "invoice_data_dates", lambda: (datetime.date(2025, 4, 1), DATA_END))
    monkeypatch.setattr(agent, "today", lambda: datetime.date(2026, 11, 23))


# ---------- the real case ----------

def test_the_23_nov_answer_is_flagged_with_the_period_of_the_sql():
    told = answer_verify.actuals_period_problems(result_of(), WRONG_ANSWER)

    assert len(told) == 1
    assert "never says which period these actual figures cover: May 2026 to Oct 2026 (21-Apr-2026 to 20-Oct-2026)" \
        in told[0]
    assert '"in the dataset"' in told[0]


def test_the_whole_check_sends_it_back():
    correction, _facts = answer_verify.problems(result_of(), WRONG_ANSWER)

    assert "May 2026 to Oct 2026" in correction and correction.endswith("in the same plain style.")


def test_the_23_nov_answer_is_rewritten_once_with_the_period(monkeypatch, mysql):  # noqa: F811
    monkeypatch.setattr(agent, "invoice_data_dates", lambda: (datetime.date(2025, 4, 1), DATA_END))
    fake = use_fake_ai(monkeypatch, [WRONG_ANSWER, RIGHT_ANSWER])

    answer = agent.explain(result_of())

    assert answer == RIGHT_ANSWER and len(fake.calls) == 2
    assert "May 2026 to Oct 2026 (21-Apr-2026 to 20-Oct-2026)" in fake.calls[1][-1]["content"]


def test_another_wording_of_the_future_is_flagged_too():
    rows = ROWS + [["FG01484", "GCI TX-675-3A 0.4kW (415V 50Hz)", Decimal("628.000")]]
    answer = ("The three items that sell the most are FG00542 (925 units), FG02256 (706 units) and FG01484 "
              "(628 units).")
    assert answer_verify.actuals_period_problems(result_of(NEW_WORDING, rows=rows), answer)


# ---------- the period, from the rows or the SQL ----------

def test_the_period_from_the_rows_month_cells():
    columns = ["sales_month", "units_sold"]
    rows = [["Aug 2026", Decimal("300")], ["Sep 2026", Decimal("280")], ["Oct 2026", Decimal("310")]]
    period = answer_verify.actuals_period(result_of(sql="SELECT ... FROM fact_invoice_lines", columns=columns,
                                                    rows=rows))
    assert period[0] == "Aug 2026 to Oct 2026 (21-Jul-2026 to 20-Oct-2026)" and period[3] == 3


def test_the_period_from_dates_of_the_sql():
    sql = ("SELECT p.product_code, SUM(il.net_quantity) AS units FROM fact_invoice_lines il ... "
           "WHERE il.invoice_date BETWEEN '2026-04-21' AND '2026-10-20' GROUP BY p.product_code")
    assert answer_verify.actuals_period(result_of(sql=sql))[0] == "21-Apr-2026 to 20-Oct-2026"
    sql = "SELECT ... FROM fact_invoice_lines il WHERE il.invoice_date >= '2026-05-01' AND il.invoice_date < '2026-11-01'"
    assert answer_verify.actuals_period(result_of(sql=sql))[0] == "01-May-2026 to 31-Oct-2026"
    sql = "SELECT ... FROM fact_invoice_lines il WHERE il.invoice_date >= '2026-05-01'"   # up to the data end
    assert answer_verify.actuals_period(result_of(sql=sql))[0] == "01-May-2026 to 31-Oct-2026"


def test_the_period_of_an_interval_back_from_the_data_end():
    sql = ("SELECT ... FROM fact_invoice_lines il WHERE il.invoice_date >= DATE_SUB((SELECT MAX(invoice_date) FROM "
           "fact_invoice_lines), INTERVAL 6 MONTH)")
    period = answer_verify.actuals_period(result_of(sql=sql))
    assert period[0] == "the last 6 months up to 31-Oct-2026 (30-Apr-2026 to 31-Oct-2026)"
    # CURDATE(): today (23-Nov-2026) is after the data end - the figures end with the data
    sql = "SELECT ... FROM fact_invoice_lines il WHERE il.invoice_date >= CURDATE() - INTERVAL 6 MONTH"
    assert answer_verify.actuals_period(result_of(sql=sql))[2] == DATA_END


def test_without_a_period_the_correction_asks_for_it_in_general():
    sql = "SELECT p.product_code, SUM(il.net_quantity) AS units FROM fact_invoice_lines il GROUP BY p.product_code"
    told = answer_verify.actuals_period_problems(result_of(sql=sql), WRONG_ANSWER)
    assert len(told) == 1 and "Name the period your figures cover" in told[0]
    assert answer_verify.actuals_period_problems(result_of(sql=sql), "In Oct 2026, FG00542 sold 925 units.") == []


# ---------- never flagged ----------

@pytest.mark.parametrize("answer", [
    RIGHT_ANSWER,
    "From May 2026 to Oct 2026 the top two products were FG00542 (925 units) and FG02256 (706 units).",
    "Between 21-Apr-2026 and 20-Oct-2026, FG00542 sold 925 units and FG02256 706 units (actual).",
    "In the past six months, FG00542 sold 925 units and FG02256 706 units.",
    "Over the last half year FG00542 sold 925 units and FG02256 706 units.",
    "No unit forecast exists. Actual units in sales months May - Oct 2026: FG00542 925, FG02256 706.",
])
def test_an_answer_that_names_the_period_is_not_flagged(answer):
    assert answer_verify.actuals_period_problems(result_of(), answer) == []


@pytest.mark.parametrize("answer", [
    # a month outside the period (the forecast months) is not the figures' period
    "There is no unit forecast for Nov 2026 to Apr 2027. FG00542 sold 925 units and FG02256 706 units overall.",
    # "the last 3 months" is not the 6 months of the figures
    "In the last 3 months FG00542 sold 925 units and FG02256 706 units.",
])
def test_a_period_that_is_not_the_figures_period_is_flagged(answer):
    assert answer_verify.actuals_period_problems(result_of(), answer)


def test_a_past_question_is_not_flagged():
    for question in ("top 2 products by units sold", "which products sold the most units in the last 6 months",
                     "top 2 products sold so far"):
        assert answer_verify.actuals_period_problems(result_of(question), WRONG_ANSWER) == []
        assert answer_verify.problems(result_of(question), WRONG_ANSWER) == ("", "")


def test_a_forecast_answer_from_the_ml_tables_is_not_flagged():
    sql = ("SELECT f.product_code, f.product_description, f.sales_month, ROUND(f.forecast_inr, 2) AS forecast_inr "
           "FROM ml_sales_forecast f WHERE f.level = 'PRODUCT' AND f.horizon_months <= 3 ORDER BY f.forecast_inr DESC")
    columns = ["product_code", "product_description", "sales_month", "forecast_inr"]
    rows = [["FG01484", "GCI TX-675-3A 0.4kW (415V 50Hz)", "Dec 2026", Decimal("16063431.28")],
            ["FG01116", "Procon Pump PR-317-3A 7.5kW (415V 50Hz)", "Dec 2026", Decimal("7061755.14")]]
    answer = ("The top two products by forecast sales are GCI TX-675-3A 0.4kW (415V 50Hz) (FG01484) at about INR 1.6 "
              "Cr and Procon Pump PR-317-3A 7.5kW (415V 50Hz) (FG01116) at about INR 0.7 Cr.")
    assert answer_verify.actuals_period_problems(result_of(sql=sql, columns=columns, rows=rows), answer) == []


def test_a_question_that_also_asks_actual_sales_is_not_flagged():
    question = "forecast of the next 6 months vs actual sales of the top 2 products"
    assert answer_verify.actuals_period_problems(result_of(question), WRONG_ANSWER) == []


def test_no_rows_are_not_checked():
    assert answer_verify.actuals_period_problems(result_of(rows=[]), "No products were sold.") == []
