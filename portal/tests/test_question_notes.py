"""The question notes our code works out BEFORE an AI call (portal/question_notes.py).

20-Nov-2026 (the company's local model, 95 golden questions): "this financial year" questions were filtered as the
PREVIOUS financial year (c.financial_year = '2526' while FY 2026-27 = '2627' was running). Now the SQL request gets
a short "For this question:" block with the FY of today and its code (and the last N complete sales months, a month
the data end cuts, the product codes), and the answer request a "For this answer:" block (forecast amounts in Cr,
product codes). Nothing is fixed: the tests use two different "today"s (20-Nov-2026 and 05-Apr-2027) and data ends.
A question that needs no note gets none - its request is exactly as before.

No test calls the AI or MySQL: the AI is test_agent's FakeAI, the data end a function given here.
Run with:  python -m pytest -q portal/tests/test_question_notes.py
"""
from datetime import date

import pytest

from portal import question_notes as qn
from portal.lc import calls, prompts
from portal.lc.calls import LcRequest
from portal.rag import agent
from portal.tests.test_agent import ANSWER, ROWS, mysql, use_fake_ai  # noqa: F401

NOV_20 = date(2026, 11, 20)
APR_5 = date(2027, 4, 5)
DATA_END = date(2026, 10, 31)


def ends(day):
    """A data end function (what qn.data_end gives) that says `day`."""
    return lambda: day


def never():
    raise AssertionError("the data end was asked for a question that needs no data")


@pytest.fixture(autouse=True)
def fresh_cache():
    qn.clear_cache()
    yield
    qn.clear_cache()


# ---------- "this year" = the financial year of today ----------

@pytest.mark.parametrize("question", [
    "How many customers make up half of our sales this financial year?",
    "Who is our biggest customer in Japan this financial year?",
    "How much of this year's sales is booked to an unknown customer?",
    "What are our total sales so far?",
    "current year sales by state",
    "YTD sales by sale type",
])
def test_this_year_gets_the_fy_of_today_and_its_code(question):
    lines = qn.sql_notes(question, NOV_20, never)
    assert lines[0].startswith("- this year / this financial year = FY 2026-27 (01-Apr-2026 to 31-Mar-2027")
    assert "c.financial_year = '2627'" in lines[0]
    assert "Last year = FY 2025-26 (01-Apr-2025 to 31-Mar-2026): c.financial_year = '2526'" in lines[0]
    assert "never use '2526' for this year" in lines[0]


def test_another_today_gives_another_fy():
    """Nothing is fixed: on 05-Apr-2027 this year is FY 2027-28 ('2728') and '2627' is last year."""
    line = qn.sql_notes("How many customers make up half of our sales this financial year?", APR_5, never)[0]
    assert "FY 2027-28 (01-Apr-2027 to 31-Mar-2028" in line and "c.financial_year = '2728'" in line
    assert "Last year = FY 2026-27" in line and "never use '2627' for this year" in line
    assert "2526" not in line


@pytest.mark.parametrize("day, label", [(date(2027, 2, 10), "FY 2026-27"), (date(2027, 3, 31), "FY 2026-27"),
                                        (date(2027, 4, 1), "FY 2027-28"), (date(2030, 6, 1), "FY 2030-31")])
def test_jan_to_mar_belong_to_the_fy_that_began_last_april(day, label):
    assert f"= {label} (" in qn.sql_notes("sales this year", day, never)[0]


def test_a_split_by_month_also_gets_the_sales_year_code():
    line = qn.sql_notes("How much GST did we collect each month this financial year?", NOV_20, never)[0]
    assert "Split by sales month: c.sales_year = '2627' (sales months Apr 2026 to Mar 2027)" in line
    assert "c.sales_year = '2728'" in qn.sql_notes("monthly sales this year", APR_5, never)[0]
    assert "sales_year" not in qn.sql_notes("sales this year", NOV_20, never)[0]


def test_last_year_alone_gets_the_fy_line_too():
    line = qn.sql_notes("Which of last year's top 20 customers bought the most?", NOV_20, never)[0]
    assert "Last year = FY 2025-26" in line and "c.financial_year = '2526'" in line


@pytest.mark.parametrize("question", [
    "Which product category sold the most quantity in FY 2026-27?",   # a named FY
    "sales in FY 2025-26 so far",
    "sales of 2026 so far",                                            # a named calendar year
    "sales this calendar year",
    "total sales in 2026",
    "top customer in Japan",                                           # no period at all
    "What will our sales be in the next 3 months?",
    "is the data up to date?",
])
def test_no_fy_line_when_the_user_named_the_year_or_no_year(question):
    assert not any("financial_year" in line for line in qn.sql_notes(question, NOV_20, ends(DATA_END)))


def test_so_far_of_a_month_is_the_month_not_the_year():
    lines = qn.sql_notes("What are our sales this month so far?", NOV_20, ends(DATA_END))
    assert lines == ["- this month = sales month Nov 2026 (21-Oct-2026 to 20-Nov-2026), so far = up to today; "
                     "Nov 2026 has data only up to 31-Oct-2026 (incomplete)."]


# ---------- months and quarters: from today and the data end ----------

def test_the_last_3_months_are_the_last_3_complete_sales_months_up_to_the_data_end():
    lines = qn.sql_notes("Which customers have not bought anything in the last 3 months?", NOV_20, ends(DATA_END))
    assert lines == ["- the last 3 months = the last 3 complete sales months up to the data end: Aug 2026 to Oct 2026 "
                     "(21-Jul-2026 to 20-Oct-2026; the invoice data ends 31-Oct-2026): "
                     "c.sales_month IN ('Aug 2026', 'Sep 2026', 'Oct 2026')."]


def test_the_last_months_move_with_today_and_the_data():
    """05-Apr-2027 with data to 20-Mar-2027: Mar 2027 (ends 20-Mar) is complete - Jan to Mar 2027."""
    line = qn.sql_notes("sales in the last 3 months", APR_5, ends(date(2027, 3, 20)))[0]
    assert "Jan 2027 to Mar 2027 (21-Dec-2026 to 20-Mar-2027" in line
    # data after today (a demo load): up to today, not the data end
    line = qn.sql_notes("sales in the last 2 months", NOV_20, ends(date(2027, 3, 20)))[0]
    assert "up to today: Oct 2026 to Nov 2026 (21-Sep-2026 to 20-Nov-2026" in line


def test_past_months_without_a_number_are_3_and_12_months_get_dates_only():
    assert "Aug 2026 to Oct 2026" in qn.sql_notes("sales in the past months", NOV_20, ends(DATA_END))[0]
    line = qn.sql_notes("net sales of the last 12 months", NOV_20, ends(DATA_END))[0]
    assert "Nov 2025 to Oct 2026 (21-Oct-2025 to 20-Oct-2026" in line and "IN (" not in line


def test_the_last_months_without_a_data_end_count_up_to_today():
    line = qn.sql_notes("sales in the last 3 months", NOV_20, ends(None))[0]
    assert "up to today: Sep 2026 to Nov 2026" in line and "data ends" not in line


def test_last_month_and_the_quarters():
    assert qn.sql_notes("last month sales", NOV_20, ends(DATA_END)) == [
        "- last month = sales month Oct 2026 (21-Sep-2026 to 20-Oct-2026)."]
    lines = qn.sql_notes("sales last quarter and this quarter", NOV_20, ends(DATA_END))
    assert lines[0].startswith("- this quarter = Q3 of FY 2026-27 (01-Oct-2026 to 31-Dec-2026; calendar dates): "
                               "c.financial_year = '2627' AND c.fiscal_quarter = 3")
    assert lines[0].endswith("has data only up to 31-Oct-2026 (incomplete).")
    assert lines[1] == ("- last quarter = Q2 of FY 2026-27 (01-Jul-2026 to 30-Sep-2026; calendar dates): "
                        "c.financial_year = '2627' AND c.fiscal_quarter = 2.")
    # 05-Apr-2027: Q1 of FY 2027-28, the last quarter is Q4 of FY 2026-27 (Jan-Mar 2027)
    lines = qn.sql_notes("sales last quarter", APR_5, ends(date(2027, 3, 20)))
    assert lines == ["- last quarter = Q4 of FY 2026-27 (01-Jan-2027 to 31-Mar-2027; calendar dates): "
                     "c.financial_year = '2627' AND c.fiscal_quarter = 4; Q4 of FY 2026-27 has data only up to "
                     "20-Mar-2027 (incomplete)."]


def test_a_named_month_the_data_end_cuts():
    assert qn.sql_notes("sales in Nov 2026 by customer", NOV_20, ends(DATA_END)) == [
        "- Nov 2026 = sales month 21-Oct-2026 to 20-Nov-2026; Nov 2026 has data only up to 31-Oct-2026 (incomplete)."]
    assert qn.sql_notes("sales in Oct 2026 by customer", NOV_20, ends(DATA_END)) == []       # complete
    # an older month: no data query at all (the answer's data_coverage_notes tell its dates)
    assert qn.sql_notes("sales in Aug 2026 by customer", NOV_20, never) == []
    assert qn.sql_notes("forecast for Aug 2027", NOV_20, never) == []
    assert qn.sql_notes("sales in calendar month Nov 2026", NOV_20, never) == []


def test_questions_without_these_words_never_ask_for_the_data_end():
    for question in ("top customer in Japan", "sales this year", "Which 5 products sold the most in FY 2026-27?",
                     "What will our sales be in the next 3 months?", "stock value by warehouse"):
        qn.sql_notes(question, NOV_20, never)


# ---------- 23-Nov: a quarter named with its year = a FY quarter (Q1 = Apr-Jun), never the calendar quarter ----------
# "what were our sales in Q1 of FY 2025-26?" was filtered 01-Jan-2026 to 31-Mar-2026 by the local model (= Q4)

NOV_23 = date(2026, 11, 23)
FY_QUARTERS = "- quarters are FY quarters: Q1 = Apr-Jun, Q2 = Jul-Sep, Q3 = Oct-Dec, Q4 = Jan-Mar"


@pytest.mark.parametrize("number, start, end", [(1, "01-Apr-2025", "30-Jun-2025"), (2, "01-Jul-2025", "30-Sep-2025"),
                                                (3, "01-Oct-2025", "31-Dec-2025"), (4, "01-Jan-2026", "31-Mar-2026")])
def test_a_quarter_of_a_named_fy_gets_its_dates_and_filter(number, start, end):
    lines = qn.sql_notes(f"what were our sales in Q{number} of FY 2025-26?", NOV_23, never)   # past: no data query
    assert lines[0] == (f"- Q{number} of FY 2025-26 ({start} to {end}; calendar dates): c.financial_year = '2526' AND "
                        f"c.fiscal_quarter = {number}.")
    assert lines[1].startswith(FY_QUARTERS) and len(lines) == 2


@pytest.mark.parametrize("question, label, code, number", [
    ("Q2 of FY 2024-25 net sales", "Q2 of FY 2024-25 (01-Jul-2024 to 30-Sep-2024", "2425", 2),
    ("sales in q3 fy 24-25", "Q3 of FY 2024-25 (01-Oct-2024 to 31-Dec-2024", "2425", 3),
    ("revenue in the second quarter of FY 2025-26", "Q2 of FY 2025-26 (01-Jul-2025 to 30-Sep-2025", "2526", 2),
    ("FY 2025-26 Q4 top customers", "Q4 of FY 2025-26 (01-Jan-2026 to 31-Mar-2026", "2526", 4),
    ("Q1FY26 sales", "Q1 of FY 2025-26 (01-Apr-2025 to 30-Jun-2025", "2526", 1),      # FY26 = the FY ending in 2026
    ("sales in quarter 1 of financial year 2025-2026", "Q1 of FY 2025-26 (01-Apr-2025", "2526", 1),
])
def test_other_ways_to_name_a_fy_quarter(question, label, code, number):
    line = qn.sql_notes(question, NOV_23, never)[0]
    assert line.startswith(f"- {label}") and f"c.financial_year = '{code}' AND c.fiscal_quarter = {number}" in line


def test_quarters_that_share_one_fy_and_two_fys():
    lines = qn.sql_notes("compare Q1 and Q2 of FY 2025-26", NOV_23, never)
    assert [line[:26] for line in lines[:2]] == ["- Q1 of FY 2025-26 (01-Apr", "- Q2 of FY 2025-26 (01-Jul"]
    lines = qn.sql_notes("Q2 FY25 vs Q2 FY26 sales", NOV_23, never)
    assert "Q2 of FY 2024-25 (01-Jul-2024" in lines[0] and "Q2 of FY 2025-26 (01-Jul-2025" in lines[1]


def test_a_quarter_of_this_or_last_year_comes_from_today():
    """Nothing is fixed: on 23-Nov-2026 this year is FY 2026-27, on 05-Apr-2027 FY 2027-28."""
    lines = qn.sql_notes("sales in the second quarter of this year", NOV_23, ends(DATA_END))
    assert any(line.startswith("- Q2 of FY 2026-27 (01-Jul-2026 to 30-Sep-2026; calendar dates): c.financial_year = "
                               "'2627' AND c.fiscal_quarter = 2.") for line in lines)
    lines = qn.sql_notes("sales in Q4 of last year", APR_5, ends(date(2027, 3, 20)))
    assert any(line == ("- Q4 of FY 2026-27 (01-Jan-2027 to 31-Mar-2027; calendar dates): c.financial_year = '2627' AND "
                        "c.fiscal_quarter = 4; Q4 of FY 2026-27 has data only up to 20-Mar-2027 (incomplete).")
               for line in lines)


def test_a_quarter_not_over_or_not_in_the_data_says_so():
    lines = qn.sql_notes("sales in Q3 of FY 2026-27", NOV_23, ends(DATA_END))
    assert lines[0] == ("- Q3 of FY 2026-27 (01-Oct-2026 to 31-Dec-2026; calendar dates): c.financial_year = '2627' AND "
                        "c.fiscal_quarter = 3, so far = up to today; Q3 of FY 2026-27 has data only up to 31-Oct-2026 "
                        "(incomplete).")
    lines = qn.sql_notes("sales in Q4 of FY 2026-27", NOV_23, ends(DATA_END))
    assert lines[0].endswith("Q4 of FY 2026-27 has no invoice data yet (the invoice data ends 31-Oct-2026).")
    # 05-Apr-2027: Q1 of FY 2027-28 is running
    line = qn.sql_notes("sales in Q1 of FY 2027-28", APR_5, ends(date(2027, 3, 20)))[0]
    assert line.startswith("- Q1 of FY 2027-28 (01-Apr-2027 to 30-Jun-2027;") and "so far = up to today" in line


def test_a_quarter_with_a_calendar_year_is_the_fy_quarter_in_that_year():
    line = qn.sql_notes("top customers in Q3 2026", NOV_23, ends(DATA_END))[0]
    assert line.startswith("- Q3 2026 = Q3 of FY 2026-27 (01-Oct-2026 to 31-Dec-2026; calendar dates): "
                           "c.financial_year = '2627' AND c.fiscal_quarter = 3")
    line = qn.sql_notes("sales in Q4 2026", NOV_23, never)[0]                        # Jan-Mar 2026
    assert line.startswith("- Q4 2026 = Q4 of FY 2025-26 (01-Jan-2026 to 31-Mar-2026")
    assert qn.sql_notes("sales in calendar Q3 2026", NOV_23, never) == []           # the user says calendar


def test_this_and_last_quarter_keep_their_one_line():
    lines = qn.sql_notes("sales last quarter and this quarter", NOV_23, ends(DATA_END))
    assert len(lines) == 2 and lines[0].startswith("- this quarter = Q3 of FY 2026-27")
    assert lines[1].startswith("- last quarter = Q2 of FY 2026-27 (01-Jul-2026 to 30-Sep-2026")
    # the same quarter also named with its FY: still one line for it
    lines = qn.sql_notes("sales this quarter (Q3 of FY 2026-27)", NOV_23, ends(DATA_END))
    assert sum("Q3 of FY 2026-27" in line for line in lines) == 1
    lines = qn.sql_notes("sales last quarter", APR_5, ends(date(2027, 3, 20)))
    assert len(lines) == 1 and lines[0].startswith("- last quarter = Q4 of FY 2026-27 (01-Jan-2027 to 31-Mar-2027")


@pytest.mark.parametrize("question", [
    "top customers in Japan", "sales in FY 2025-26", "q1 sales", "sales by quarter in FY 2025-26",
    "How did our sales grow quarter by quarter over the last two financial years?", "Q1 of FY 2025-27 sales",
    "sales on 2026-04-01", "stock of item Q1-200",
])
def test_no_quarter_note_without_a_quarter_and_its_year(question):
    assert not any("fiscal_quarter" in line for line in qn.sql_notes(question, NOV_23, never))


# ---------- products ----------

@pytest.mark.parametrize("question, wanted", [
    ("What are the top 10 products by quantity sold this year?", True),
    ("Which items had the biggest increase in stock value between 30-Jun-2026 and 31-Oct-2026?", True),
    ("list the products we sold to Sakura Pump", True),
    ("Which product category sold the most quantity in FY 2026-27?", False),
    ("give me product category wise total revenue in sep 2026", False),
    ("How many items have zero stock right now?", False),
    ("Which products are bought together most often?", False),
    ("Which products can we cross-sell with coolant pumps?", False),   # 25-Nov: ml_cross_sell has its own codes
    ("top customers in Japan", False),
])
def test_a_list_of_products_gets_the_product_code_line(question, wanted):
    lines = qn.sql_notes(question, NOV_20, ends(DATA_END))
    assert any("p.product_code next to p.product_description" in line for line in lines) is wanted


# ---------- 23-Nov: stock held, profit of one period ----------

@pytest.mark.parametrize("question, wanted", [
    ("What are the top 10 products by quantity sold this year, and how much stock do we have of each?", True),
    ("How many units of FG00542 are on open sales orders, and how much of it do we have in stock?", True),
    ("What is our inventory value by warehouse?", True),
    ("Which items will run out of stock soon?", False),             # ml_reorder_plan (25-Nov)
    ("how many days of stock are left for RM0021?", False),
    ("which raw materials should we reorder to keep enough stock?", False),
    ("top customers in Japan", False),
    ("net sales this year", False),
])
def test_a_stock_question_gets_the_stock_report_line(question, wanted):
    lines = qn.sql_notes(question, NOV_20, ends(DATA_END))
    found = [line for line in lines if "SELECT sl.report_date" in line]
    assert bool(found) is wanted
    if wanted:
        assert "never from dim_products.in_stock_qty" in found[0]
        assert "SELECT DISTINCT report_date" not in found[0]          # only for the last N reports


@pytest.mark.parametrize("question, wanted", [
    ("How many of our active customers have not bought anything from us this financial year?", True),
    ("list inactive customers who bought in Oct 2026", True),
    ("How many customers bought in Oct 2026?", False),
    ("Which items are active?", False),
])
def test_active_customers_are_the_masters_is_active(question, wanted):
    lines = qn.sql_notes(question, NOV_20, ends(DATA_END))
    assert any("dim_customers.is_active = 'Y'" in line and "document_type = 'INVOICE'" in line
               for line in lines) is wanted


@pytest.mark.parametrize("question, wanted", [
    ("Which finished goods had no sales between 01-May-2026 and 31-Oct-2026?", True),
    ("which products were not sold in FY 2025-26", True),
    ("raw materials that have not been invoiced since April", True),
    ("Which items were in stock on 31-Oct-2026 but had no sales between 01-May-2026 and 31-Oct-2026?", False),
    ("Which finished goods have stock but no sales in the last 90 days?", False),
    ("Which customers bought in Jan 2026 but have bought nothing since Oct 2026?", False),   # no items
    ("top 5 products in Oct 2026", False),
])
def test_items_with_no_sales_are_every_item_of_the_master(question, wanted):
    lines = qn.sql_notes(question, NOV_20, ends(DATA_END))
    assert any("every item of the product master" in line and "COUNT(*) OVER ()" in line for line in lines) is wanted


def test_exact_dates_are_used_as_given():
    """23-Nov: "between 01-May-2026 and 31-Oct-2026" was widened to 21-Apr-2026 to 20-Nov-2026 (the sales periods)."""
    line = qn.exact_dates_line("Which finished goods had no sales between 01-May-2026 and 31-Oct-2026?")
    assert line.startswith("- 01-May-2026 and 31-Oct-2026 are exact calendar dates: use them as given "
                           "('2026-05-01', '2026-10-31' on invoice_date")
    assert "never widen them to the sales periods" in line
    assert qn.exact_dates_line("stock value on 2026-06-30 by warehouse").startswith(
        "- 30-Jun-2026 is an exact calendar date: use it as given ('2026-06-30'")
    assert "05-Feb-2027" in qn.exact_dates_line("invoices of 5 February 2027")
    for question in ("Show net sales month by month from Jan 2026 to Oct 2026", "sales in FY 2026-27",
                     "top 5 customers in Aug 2026", "orders on 31-Feb-2026"):           # no day / not a real day
        assert qn.exact_dates_line(question) == ""
    assert any("exact calendar date" in line for line in qn.sql_notes("sales on 01-Oct-2026", NOV_20, ends(DATA_END)))


def test_the_last_stock_reports_are_the_distinct_report_dates():
    """23-Nov: "between the last two stock reports" took ORDER BY report_date LIMIT 2 of the ledger rows (the newest
    date twice, every drop 0)."""
    for question in ("Which products' stock dropped the most between the last two stock reports?",
                     "stock value of each item in the latest 3 stock reports"):
        line = next(line for line in qn.sql_notes(question, NOV_20, never) if "stock report" in line)
        assert "SELECT DISTINCT report_date FROM fact_stock_ledger ORDER BY report_date DESC LIMIT N" in line
    line = next(line for line in qn.sql_notes("stock value by warehouse", NOV_20, never) if "stock report" in line)
    assert "DISTINCT" not in line


@pytest.mark.parametrize("question, wanted", [
    ("what is our profit margin this year", True),
    ("gross profit of Sakura Pump in Oct 2026", True),
    ("profit % last year and this year", False),                    # between two periods: the revenue growth
    ("profit growth vs FY 2025-26", False),
    ("What is our cost of goods sold now?", False),                  # COGS is in the stock report
    ("net sales this year", False),
])
def test_a_profit_of_one_period_gets_the_not_in_data_line(question, wanted):
    lines = qn.sql_notes(question, NOV_20, ends(DATA_END))
    assert any("profit / margin is not in ss_gold" in line and "NO_DATA" in line for line in lines) is wanted


# ---------- 23-Nov: two or more charts in one question ----------

@pytest.mark.parametrize("question, wanted", [
    ("Create 2 line charts: one for last 6 months sales and another for last month day-wise sales", True),
    ("show two line chsrts: monthly sales and daily sales", True),                 # a typo
    ("give me 2 graphs of sales", True),
    ("one chart for Japan sales and another for India", True),
    ("a bar chart of top customers and another chart of top products", True),
    ("3 separate bar charts by region", True),
    ("Show a line chart of the last 6 months sales", False),                       # one chart
    ("Show the last 3 months sales chart", False),                                 # "3 months", not 3 charts
    ("top 5 bar chart of customers", False),
    ("Compare two customers in a bar chart", False),
    ("sales of Japan and other countries in one pie chart", False),
    ("top 10 products", False),
])
def test_several_charts_get_one_value_column_and_a_series_per_chart(question, wanted):
    """23-Nov (local model): "Create 2 line charts ..." came back with one value column per chart (net_sales_inr for
    the months, daily_sales_inr for the days, each half empty) and 'Nov 2026' as the label of every daily row - the
    page could not draw one chart per series."""
    lines = [line for line in qn.sql_notes(question, NOV_20, ends(DATA_END)) if "several charts" in line]
    assert bool(lines) is wanted
    if wanted:
        assert "ONE value column for all" in lines[0] and "series column" in lines[0]
        assert "different label on every row of a chart" in lines[0]
        assert "CHART line: value / label / series" in lines[0]
        assert len(lines[0]) < 220                                     # about 40 tokens


# ---------- the answer request ----------

FORECAST_TABLE = ("sales_month | forecast_inr | low_inr | high_inr | mape_pct\n"
                  "Nov 2026 | 534,887,655.19 | 498,487,638.37 | 571,287,672.01 | 4.16\n"
                  "Dec 2026 | 520,000,000.00 | 480,000,000.00 | 560,000,000.00 | 4.16")


def test_a_forecast_answer_gets_the_cr_rule_with_an_example_from_its_own_rows():
    lines = qn.answer_notes("What will our sales be next month?", "SELECT * FROM ml_sales_forecast", FORECAST_TABLE)
    assert lines == ["- Write forecast amounts rounded in Cr (e.g. 534,887,655.19 = about INR 53.5 Cr, range 49.8 - "
                     "57.1 Cr) - the exact numbers are in the table."]
    assert "Write forecast amounts rounded in Cr" in agent.ML_RESULTS_NOTE        # the rule's own text, reused
    # forecast words without forecast_inr rows: the rule as written in ML_RESULTS_NOTE
    line = qn.answer_notes("predict our sales", "SELECT 1", "net_sales_inr\n12.00")[0]
    assert line.startswith("- Write forecast amounts rounded in Cr (e.g. 123,456,789.00 = about INR 12.3 Cr")


def test_a_forecast_column_with_another_name_gives_the_example_from_its_rows_too():
    """23-Nov: "my top customer in Aug 2027" selects total_forecast_inr - the rule's own example amount was copied
    into the answer ("about INR 53.5 Cr" for 537,112,731.17 = 53.7 Cr)."""
    table = ("forecast_month | total_forecast_inr | low_inr | high_inr | past_top_customer | past_sales_inr\n"
             "Aug 2027 | 537,112,731.17 | 468,224,013.40 | 606,001,448.94 | Sakura Pump | 28,239,876.00")
    line = qn.answer_notes("my top customer in Aug 2027", "SELECT ... FROM ml_sales_forecast", table)[0]
    assert "(e.g. 537,112,731.17 = about INR 53.7 Cr, range 46.8 - 60.6 Cr)" in line
    # a forecast query without a forecast amount column: the rule's example, which is no real amount
    line = qn.answer_notes("forecast months", "SELECT sales_month FROM ml_sales_forecast", "sales_month\nAug 2027")[0]
    assert "about INR 12.3 Cr" in line and "53." not in line
    # past_sales_inr is never taken as the forecast
    table = "past_top_customer | past_sales_inr\nSakura Pump | 28,239,876.00"
    assert "2.8 Cr" not in qn.answer_notes("my top customer in Aug 2027", "SELECT ... FROM ml_sales_forecast", table)[0]


QUARTER_TABLE = ("financial_year_label | fiscal_quarter | net_sales_inr\n" + "\n".join(
    f"FY 2025-26 | {q} | 1,000,000.0{q}" for q in range(1, 5)) + "\n\nData dates: ...")


@pytest.mark.parametrize("question, note, wanted", [
    ("How did our sales grow quarter by quarter over the last two financial years?", "4 row(s)", "quarter"),
    ("GST collected each month this financial year", "7 row(s)", "month"),
    ("monthly sales in FY 2026-27", "", "month"),                          # the count from the table's lines
    ("quarter by quarter sales since 2024", "11 row(s)", None),           # too many: highest / lowest + the table
    ("top customers in Oct 2026", "4 row(s)", None),                      # no split by period
    ("sales each month", "1 row(s)", None),
])
def test_a_split_by_period_with_few_rows_gets_every_period(question, note, wanted):
    lines = [line for line in qn.answer_notes(question, "SELECT ...", QUARTER_TABLE, note) if "each" in line]
    if wanted is None:
        assert lines == []
    else:
        count = note.split()[0] if note else "4"
        assert lines == [f"- the question asks for each {wanted}: give every row's {wanted} with its amount as in the "
                         f"rows (all {count} rows, short) - not only the highest and the lowest; this replaces the "
                         "'more than 4 rows' rule."]


def test_rows_with_product_codes_get_the_code_line_with_their_first_product():
    table = "product_code | product_description | qty\nFG00542 | YTH-PARTS TX-325-3A 2.2kW | 1,828"
    assert qn.answer_notes("top 10 products this year", "SELECT ...", table) == [
        "- name each product with its code, e.g. YTH-PARTS TX-325-3A 2.2kW (FG00542)."]


def test_other_answers_get_no_note():
    assert qn.answer_notes("net sales in Aug 2026", "SELECT ...", "net_sales_inr\n1,000.00") == []
    assert qn.answer_notes("top products", "SELECT ...", "(no rows)") == []


# ---------- the hook: LcRequest.inputs() ----------

SQL_VALUES = dict(schema="dim_customers: customer_id", count=1, documents="d", today="20-Nov-2026 (Friday)",
                  earlier="", question="How many customers make up half of our sales this financial year?")


def test_the_sql_block_goes_right_before_the_question(monkeypatch):
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    inputs = LcRequest("sql", SQL_VALUES).inputs()
    request = prompts.SQL_PROMPT.format_messages(**inputs)[1].content
    block, question = request.split("\nQuestion: ")
    assert block.startswith(f"ss_gold schema") and question == SQL_VALUES["question"]
    assert block.endswith(f"Today is 20-Nov-2026 (Friday).\n{qn.HEADING}\n" + qn.sql_notes(SQL_VALUES["question"],
                                                                                            NOV_20, never)[0] + "\n")


def test_a_question_without_notes_gets_the_request_exactly_as_before(monkeypatch):
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    values = {**SQL_VALUES, "question": "top customer in Japan"}
    assert LcRequest("sql", values).inputs() == {**values, "retries": []}
    answer = dict(question="net sales in Aug 2026", understood="", sql="SELECT 1", note="1 row(s)", periods="",
                  table="net_sales_inr\n1.00", documents="")
    assert LcRequest("answer", answer).inputs() == answer


def test_the_notes_read_only_the_users_words_and_the_written_out_question(monkeypatch):
    """The app's own notes after the question (ML mode, a previous query's SQL) are not the user's words."""
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    values = {**SQL_VALUES, "question": "and for Japan?\n(Written out in full: Net sales to Japan this financial "
                                        "year)" + agent.ML_MODE_NOTE + "\n(This question may be about an earlier "
                                        "answer's own result. SELECT ... last 3 months ...)"}
    earlier = LcRequest("sql", values).inputs()["earlier"]
    assert "FY 2026-27" in earlier and "last 3 months" not in earlier


def test_the_backup_models_cut_request_keeps_the_notes(monkeypatch):
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    request = LcRequest("sql", {**SQL_VALUES, "earlier": "Earlier in this chat: ...\n"})
    smallest = calls.for_backup(request, smallest=True).inputs()
    assert smallest["earlier"].startswith(qn.HEADING) and "'2627'" in smallest["earlier"]


def test_the_answer_block_goes_at_the_very_end(monkeypatch):
    values = dict(question="What will our sales be next month?", understood="", sql="SELECT * FROM ml_sales_forecast",
                  note="2 row(s)", periods="", table=FORECAST_TABLE, documents="")
    request = prompts.EXPLAIN_PROMPT.format_messages(**LcRequest("answer", values).inputs())[1].content
    assert request.endswith(f"\n\n{qn.ANSWER_HEADING}\n- Write forecast amounts rounded in Cr (e.g. 534,887,655.19 = "
                            "about INR 53.5 Cr, range 49.8 - 57.1 Cr) - the exact numbers are in the table.")


def test_a_failure_in_the_notes_never_stops_the_question(monkeypatch):
    def broken():
        raise RuntimeError("MySQL is gone")
    monkeypatch.setattr(agent, "invoice_data_dates", broken)
    values = {**SQL_VALUES, "question": "sales in the last 3 months"}
    assert LcRequest("sql", values).inputs()["earlier"] == ""


# ---------- the data end: from the data, kept a while ----------

def test_the_data_end_comes_from_the_data_and_is_kept(monkeypatch):
    asked = []
    monkeypatch.setattr(agent, "invoice_data_dates", lambda: asked.append(1) or (date(2024, 4, 2), DATA_END))
    assert qn.data_end(NOV_20) == DATA_END and qn.data_end(NOV_20) == DATA_END and len(asked) == 1
    qn.clear_cache()
    assert qn.data_end(NOV_20) == DATA_END and len(asked) == 2


def test_no_data_end_is_not_kept(monkeypatch):
    asked = []
    monkeypatch.setattr(agent, "invoice_data_dates", lambda: asked.append(1) or None)
    assert qn.data_end(NOV_20) is None and qn.data_end(NOV_20) is None and len(asked) == 2


# ---------- in the app: the SQL call gets the block ----------

FY_SQL = ("SELECT COUNT(DISTINCT il.customer_id) AS customers FROM fact_invoice_lines il JOIN dim_calendar c "
          "ON c.date_id = il.invoice_date_id WHERE c.financial_year = '2627' AND il.invoice_date <= CURDATE()")


def test_the_sql_call_of_a_this_year_question_gets_the_fy_of_today(monkeypatch, mysql, user):
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [f"```sql\n{FY_SQL}\n```", ANSWER])

    result = agent.ask("How many customers bought from us this financial year?", user)

    assert result.status == "ok" and result.tries == 1
    request = fake.calls[0][-1]["content"]
    assert f"{qn.HEADING}\n- this year / this financial year = FY 2026-27" in request
    assert request.index(qn.HEADING) < request.index("\nQuestion: How many customers")
    assert qn.HEADING not in fake.calls[1][-1]["content"]                    # the answer needs no note


def test_the_sql_call_of_another_question_is_as_before(monkeypatch, mysql, user):
    monkeypatch.setattr(agent, "today", lambda: NOV_20)
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [f"```sql\n{FY_SQL}\n```", ANSWER])

    agent.ask("How many customers are in Japan?", user)

    assert all(qn.HEADING not in message["content"] and qn.ANSWER_HEADING not in message["content"]
               for call in fake.calls for message in call)


# ---------- 24-Nov: the top products ahead - each product's ML forecast summed over the months asked ----------

TOP_2 = "what is our next 6 month top 2 products can be sold"
# 09-Dec: the months ahead count from today's sales month - on 05-Nov-2026 (sales month Nov 2026, the first forecast
# month) "the next 6 months" are all 6 forecast months, as these tests were written for
NOV_05 = date(2026, 11, 5)
TOP_1_VALUE = "what is the top 1 product by sales value in the next 6 months"
BEST_SELLERS = "which products will be our best sellers next quarter?"


@pytest.fixture
def forecast(monkeypatch):
    """The forecast levels of ml_sales_forecast (24-Nov: Nov 2026 - Apr 2027 at every level) and the product groups."""
    from portal.tests.test_forecast_level_checks import LEVELS
    from portal.tests.test_forecast_scope import GROUPS
    monkeypatch.setattr(agent, "forecast_levels", lambda: LEVELS)
    monkeypatch.setattr(agent, "product_groups", lambda: GROUPS)
    return LEVELS


def test_the_top_products_ahead_get_the_forecast_in_units(forecast):
    line = qn.top_products_line(TOP_2, NOV_05, ends(DATA_END))
    assert line == (
        "- top 2 products ahead: ml_sales_forecast level = 'PRODUCT', each product's forecast summed over Nov 2026 to "
        "Apr 2027 (units: SUM(forecast_units), SUM(low_units), SUM(high_units), and SUM(forecast_inr)), GROUP BY "
        "product_code, product_description, ORDER BY the summed forecast DESC LIMIT 2; labelled ML forecast, naming "
        "those months.")
    assert line in qn.sql_notes(TOP_2, NOV_05, ends(DATA_END))


@pytest.mark.parametrize("question, parts", [
    (TOP_1_VALUE, ["top 1 product ahead", "(INR: SUM(forecast_inr)", "LIMIT 1;"]),
    (BEST_SELLERS, ["top products ahead", "over Nov 2026 to Jan 2027 (units"]),
    ("top 5 products by units in the next 3 months", ["top 5 products ahead", "over Nov 2026 to Jan 2027 (units"]),
    ("which products will sell the most next month", ["over Dec 2026 (units"]),   # 09-Dec: the month after this one
])
def test_other_wordings_of_the_top_products_ahead(forecast, question, parts):
    line = qn.top_products_line(question, NOV_05, ends(DATA_END))
    assert all(part in line for part in parts), line
    assert "covers only" not in line


def test_the_top_products_note_moves_with_the_forecast(monkeypatch, forecast):
    later = {**forecast, "PRODUCT": ["Feb 2027", "Mar 2027", "Apr 2027", "May 2027", "Jun 2027", "Jul 2027"]}
    monkeypatch.setattr(agent, "forecast_levels", lambda: later)
    assert "summed over Feb 2027 to Jul 2027 (units" in qn.top_products_line(TOP_2, date(2027, 2, 5),
                                                                              ends(date(2027, 1, 31)))
    shorter = {**forecast, "PRODUCT": forecast["PRODUCT"][:3]}
    monkeypatch.setattr(agent, "forecast_levels", lambda: shorter)
    qn.clear_cache()
    assert qn.top_products_line(TOP_2, NOV_05, ends(DATA_END)).endswith(
        "naming those months - it covers only these months, not the 6 asked.")


@pytest.mark.parametrize("question", [
    "how many coolant pumps will be sold in next 6 months",       # units of a category: summed by the AI itself
    "top 5 coolant pumps in the next 6 months",                   # a product group
    "what will our total sales be next month",                    # the company total
    "top products in the last 6 months",                          # the past
    "least selling products in the next 3 months",                # the bottom of the list
    "what is the sales forecast for FG01484 in the next 3 months",  # one product
])
def test_other_questions_get_no_top_products_note(forecast, question):
    assert qn.top_products_line(question, NOV_05, ends(DATA_END)) == ""
    assert not any(" ahead: ml_sales_forecast" in line for line in qn.sql_notes(question, NOV_05, ends(DATA_END)))
    assert qn.top_products_answer_line(question, "SELECT forecast_inr FROM ml_sales_forecast") == ""


def test_the_top_customers_ahead_get_the_customer_forecast(forecast):
    line = qn.top_products_line("top customers next quarter", NOV_05, ends(DATA_END))
    assert line.startswith("- top customers ahead: ml_sales_forecast level = 'CUSTOMER', each customer's forecast "
                           "summed over Nov 2026 to Jan 2027 (INR:")


def test_units_of_a_category_get_no_forecast_scope_note(forecast):
    """24-Nov: the forecast has units per product, so "how many coolant pumps" is no longer told it has none."""
    lines = qn.sql_notes("how many coolant pumps will be sold in next 6 months", NOV_05, ends(DATA_END))
    assert not any("No forecast of" in line for line in lines)


def test_the_assistants_request_with_the_ml_question_rule_has_no_top_products_note(forecast):
    """A request with the ML_QUESTION rule (agent.ML_QUESTION_NOTE) lets the AI reply ML_QUESTION to a forecast
    question; 09-Dec: it is then asked again with the ML help, whose request gets the note."""
    assert not any(" ahead: ml_sales_forecast" in line
                   for line in qn.sql_notes(TOP_2, NOV_05, ends(DATA_END), ml_question_rule=True))



def test_the_answer_of_the_top_products_ahead(forecast, monkeypatch):
    monkeypatch.setattr(agent, "today", lambda: NOV_05)   # the answer's note counts from today too
    sql = ("SELECT f.product_code, SUM(f.forecast_units) AS forecast_units FROM ml_sales_forecast f "
           "WHERE f.level = 'PRODUCT' GROUP BY f.product_code")
    assert qn.top_products_answer_line(TOP_2, sql) == (
        "- give each product's ML forecast in units summed over Nov 2026 to Apr 2027 with its range (low - high), "
        "and say these months.")
    assert qn.top_products_answer_line(TOP_1_VALUE, sql) == (
        "- give each product's ML forecast summed over Nov 2026 to Apr 2027 with its range (low - high), and say "
        "these months.")
    assert qn.top_products_answer_line(TOP_2, "SELECT p.product_code FROM fact_invoice_lines il") == (
        "- the rows are actual sales - call them actual; the ML forecast is not in these rows.")
    assert qn.top_products_answer_line(TOP_2, sql) in qn.answer_notes(TOP_2, sql, "product_code | forecast_units\n"
                                                                                  "FG00542 | 858.0")


# ---------- 09-Dec: the months of a forecast question count from TODAY's sales month ----------

DEC_09 = date(2026, 12, 9)   # in sales month Dec 2026 (21-Nov to 20-Dec); the forecast is Nov 2026 - Apr 2027


@pytest.mark.parametrize("question, first, count", [
    ("what is my next 6 months sales", (2026, 12), 6),
    ("okay i want curnt month to next 4 months", (2026, 12), 5),
    ("Current month to next 4 months sales", (2026, 12), 5),
    ("this month and the next two months forecast", (2026, 12), 3),
    ("sales forecast for the next quarter", (2026, 12), 3),
    ("What will our sales be next month?", (2027, 1), 1),
    ("forecast for the current month", (2026, 12), 1),
    ("sales last month", None, None),
])
def test_the_months_asked_count_from_todays_sales_month(question, first, count):
    found = qn.asked_forecast_months(question, DEC_09)
    assert (found[:2] if found else (None, None)) == (first, count)


def test_this_month_to_the_next_4_months_names_dec_to_apr(forecast):
    line = qn.forecast_months_line("Current month to next 4 months sales", DEC_09)
    assert line == (
        "- forecast months asked (this sales month and the next 4; today 09-Dec-2026 is in sales month Dec 2026): Dec "
        "2026 to Apr 2027. Use exactly f.sales_month IN ('Dec 2026', 'Jan 2027', 'Feb 2027', 'Mar 2027', 'Apr 2027') - "
        "not horizon_months, not LIMIT from the first forecast month - one row per month, the months added up, named "
        "in the answer; Nov 2026 is already over (not asked).")
    notes = qn.sql_notes("Current month to next 4 months sales", DEC_09, ends(DATA_END))
    assert line in notes
    assert not any(n.startswith("- this month = ") for n in notes)   # not the "this month so far" (actual) line


def test_the_next_6_months_say_what_is_not_forecast(forecast):
    line = qn.forecast_months_line("what is my next 6 months sales", DEC_09)
    assert "Dec 2026 to May 2027" in line
    assert "f.sales_month IN ('Dec 2026', 'Jan 2027', 'Feb 2027', 'Mar 2027', 'Apr 2027')" in line
    assert "May 2027 is not forecast - say so" in line


def test_next_month_is_the_month_after_this_one(forecast):
    line = qn.forecast_months_line("What will our sales be next month?", DEC_09)
    assert "f.sales_month IN ('Jan 2027')" in line and "Nov 2026 to Dec 2026 is already over" in line


def test_months_with_no_forecast_at_all(forecast):
    line = qn.forecast_months_line("sales forecast for the next 3 months", date(2027, 6, 1))
    assert "None of them is forecast (ml_sales_forecast covers Nov 2026 to Apr 2027)" in line


@pytest.mark.parametrize("question", [
    "sales last month", "sales this month so far",                       # the past / actual sales
    "which raw materials will we use in the next 3 months",              # the raw-material forecast (calendar months)
    "what should we reorder next month",
])
def test_no_forecast_months_line_for_other_questions(forecast, question):
    assert qn.forecast_months_line(question, DEC_09) == ""


def test_the_ml_question_rule_request_gets_no_forecast_months_line(forecast):
    notes = qn.sql_notes("what is my next 6 months sales", DEC_09, ends(DATA_END), ml_question_rule=True)
    assert not any("forecast months asked" in n for n in notes)


def test_the_top_products_ahead_count_from_this_month_too(forecast):
    line = qn.top_products_line("top 2 products next 6 months", DEC_09, ends(DATA_END))
    assert "summed over Dec 2026 to Apr 2027" in line and "covers only these months, not the 6 asked" in line
