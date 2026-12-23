"""A question about the company's forecast is answered from the company's forecast rows (level 'TOTAL').

18-Nov 17:07: "What is the sales forecast for August 2027?" - a weak model read ml_sales_forecast with level = 'PRODUCT'
and got 0 rows (products were forecast for 3 months only then). 24-Nov: the multivariate forecast has three levels
with the SAME 6 months - 'TOTAL' (the company), 'PRODUCT' (every product sold in the last 12 complete months) and
'CUSTOMER' (every customer that bought in them). The PRODUCT or CUSTOMER rows added up are NOT the company total (new
products / customers are only in TOTAL), so one check in our code (agent.forecast_level_problem, wired in lc/graph.py
check_sql) sends such a query back once before it runs: a question that names nothing but the company
(agent.about_whole_company) whose WHERE picks only PRODUCT or CUSTOMER rows -> agent.FORECAST_LEVEL_PROBLEM with the
real forecast months. After running nothing is sent back any more (every level has the same months). A month beyond
the forecast keeps its 0-row answer, and the answer step gets the forecast months note.

The AI is the fake one of test_agent.py (FakeAI behind LangChain); MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_forecast_level_checks.py
"""
import re
from decimal import Decimal

import pytest

from portal import mcp_server
from portal.rag import agent, warehouse
from portal.rag.sql_guard import check_sql, strip_fences
from portal.tests.test_agent import mysql, use_fake_ai  # noqa: F401
from portal.tests.test_forecast_checks import (DATA_TO, NOTE, NOTE_ROWS, _note_router, forecast_examples,  # noqa: F401
                                               sales_month)
from portal.tests.test_graph import DATA_START, steps  # noqa: F401
from portal.tests.test_ml_questions import ALLOWED, TODAY

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

QUESTION = "What is the sales forecast for March 2027?"

# what MySQL has (24-Nov): the same 6 months at every level, 3,779 products and 3,328 customers
MONTHS = [sales_month(2026 + (m > 12), (m - 1) % 12 + 1)[0] for m in range(11, 17)]
CODES = {"FG01484", "FG00542", "FG02256", "FG01116"}   # 22-Dec: FG01116 = the docs example product
LEVELS = {"TOTAL": MONTHS, "PRODUCT": MONTHS, "CUSTOMER": MONTHS, "counts": {"TOTAL": 1, "PRODUCT": 3779,
                                                                             "CUSTOMER": 3328}, "codes": CODES}
# the rows of agent.FORECAST_LEVELS_SQL (level, sales_month, period_start, items)
LEVEL_ROWS = {"columns": ["level", "sales_month", "period_start", "items"],
              "rows": [[level, month, None, count] for month in MONTHS
                       for level, count in (("TOTAL", 1), ("PRODUCT", 3779), ("CUSTOMER", 3328))],
              "truncated": False}

LEVEL_PROBLEM = ("The question is about the whole company: use level = 'TOTAL' (6 sales months Nov 2026 - Apr 2027) - "
                 "the PRODUCT and CUSTOMER rows added up leave out new products / customers and are not the company "
                 "total.")

# a company question answered from the product rows added up
PRODUCT_SQL = """SELECT f.sales_month, SUM(f.forecast_inr) AS forecast_inr, SUM(f.low_inr) AS low_inr
FROM ml_sales_forecast f
WHERE f.level = 'PRODUCT' AND f.sales_month = 'Mar 2027'
GROUP BY f.sales_month"""
CUSTOMER_SQL = PRODUCT_SQL.replace("'PRODUCT'", "'CUSTOMER'")
# no level filter, but the JOIN to dim_products keeps only the product rows
JOINED_SQL = """SELECT f.sales_month, p.product_code, f.forecast_inr, f.low_inr, f.high_inr
FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id
WHERE f.sales_month = 'Mar 2027'"""
# the right one (docs/sql_examples.md "What is the sales forecast for March 2027?")
TOTAL_SQL = """SELECT f.sales_month, f.period_start, f.period_end, ROUND(f.forecast_inr, 2) AS forecast_inr,
  ROUND(f.low_inr, 2) AS low_inr, ROUND(f.high_inr, 2) AS high_inr, f.mape_pct, f.horizon_months, f.data_to
FROM ml_sales_forecast f
WHERE f.level = 'TOTAL' AND f.sales_month = 'Mar 2027'
ORDER BY f.period_start"""
MAR_ROWS = {"columns": ["sales_month", "period_start", "period_end", "forecast_inr", "low_inr", "high_inr", "mape_pct",
                        "horizon_months", "data_to"],
            "rows": [[*sales_month(2027, 3), Decimal("585758436.00"), Decimal("535138744.00"), Decimal("636378128.00"),
                      Decimal("3.90"), 5, DATA_TO]],
            "truncated": False}
MAR_ANSWER = ("The forecast for sales month Mar 2027 (21-Feb-2027 to 20-Mar-2027) is about INR 58.6 Cr (range 53.5 - "
              "63.6 Cr), average error 3.90 %.")
NO_ROWS = {"columns": ["sales_month", "product_code", "forecast_inr", "low_inr", "high_inr"], "rows": [],
           "truncated": False}
# the product example of docs/sql_examples.md
GCI_SQL = """SELECT f.product_code, f.product_description, f.sales_month, f.forecast_units, f.forecast_inr,
  COUNT(*) OVER () AS matches
FROM ml_sales_forecast f
WHERE f.level = 'PRODUCT' AND f.horizon_months = 1
  AND (f.product_description LIKE '%GCI TX-675%' OR f.product_code LIKE '%GCI TX-675%')
ORDER BY f.forecast_units DESC"""
GROUPS = [("product_category", "Coolant pumps"), ("product_category", "Hydraulic motors"), ("sap_segment", "GCI")]


def sql_of(sql):
    """The SQL as the graph runs it (after the guard)."""
    return check_sql(sql, allowed_tables=ALLOWED)


@pytest.fixture(autouse=True)
def known_groups(monkeypatch):
    """The product groups of the master, without MySQL."""
    monkeypatch.setattr(agent, "product_groups", lambda: GROUPS)


# ---------- the checks on their own ----------

@pytest.mark.parametrize("sql, found", [
    (PRODUCT_SQL, {"PRODUCT"}),
    (CUSTOMER_SQL, {"CUSTOMER"}),
    ("SELECT * FROM ml_sales_forecast WHERE level IN ('PRODUCT') AND sales_month = 'Mar 2027'", {"PRODUCT"}),
    ("SELECT * FROM ml_sales_forecast WHERE level <> 'TOTAL'", set()),           # two levels: not one
    ("SELECT * FROM ml_sales_forecast WHERE product_code IS NOT NULL", {"product columns"}),
    ("SELECT * FROM ml_sales_forecast f WHERE f.product_description LIKE '%pump%'", {"product columns"}),
    ("SELECT * FROM ml_sales_forecast f WHERE f.customer_name LIKE '%Sakura%'", {"customer columns"}),
    (TOTAL_SQL, {"TOTAL"}),
    ("SELECT * FROM ml_sales_forecast WHERE product_id IS NULL AND customer_id IS NULL", {"TOTAL"}),
    ("SELECT * FROM ml_sales_forecast WHERE product_id IS NULL", set()),          # TOTAL and CUSTOMER rows
    ("SELECT * FROM ml_sales_forecast WHERE level = 'TOTAL' OR level = 'PRODUCT'", {"TOTAL", "PRODUCT"}),
    (JOINED_SQL, set()),
    # the product columns of another table are not the forecast's
    ("SELECT f.sales_month FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id "
     "WHERE p.product_code = 'FG01484' AND f.level = 'PRODUCT'", {"PRODUCT"}),
    ("SELECT product_code FROM dim_products WHERE product_code = 'FG01484'", set()),
    ("SELECT * FROM ml_sales_forecast WHERE", set()), ("", set()), (None, set()),
])
def test_the_level_filter_of_a_query(sql, found):
    assert agent.forecast_level_filter(sql) == found


def test_the_months_a_question_names():
    assert agent.forecast_months_asked(QUESTION) == ["Mar 2027"]
    assert agent.forecast_months_asked("sales in sept-2027, Jan, 2027 and 'Aug 2027' or Sep 2027") == [
        "Sep 2027", "Jan 2027", "Aug 2027"]
    assert agent.forecast_months_asked("what will our sales be next month?") == []


@pytest.mark.parametrize("question", [QUESTION, "predict sales for Mar 2027", "expected sales in Feb 2027",
                                      "forecast of total company sales next month", "what is the forecast",
                                      "what will our sales be in the next 6 months"])
def test_questions_about_the_whole_company(question):
    assert agent.about_whole_company(question) is True
    assert agent.names_a_product(question) is False


@pytest.mark.parametrize("question", ["forecast for GCI TX-675 next month", "forecast for product FG01484",
                                      "which products will sell the most next month", "product-wise sales forecast",
                                      "which customers will buy the most next quarter", "Karnataka forecast next month",
                                      "how many coolant pumps will be sold in next 6 months",
                                      "sales forecast per sales person", "export sales forecast next quarter"])
def test_questions_about_a_part_of_the_company(question):
    assert agent.about_whole_company(question) is False


def test_a_company_query_on_product_or_customer_rows_is_found_before_it_runs():
    assert agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL), LEVELS) == (LEVEL_PROBLEM, LEVELS)
    assert agent.forecast_level_problem(QUESTION, sql_of(CUSTOMER_SQL), LEVELS) == (LEVEL_PROBLEM, LEVELS)


def test_the_problem_text_is_built_from_the_table(monkeypatch):
    """The months and the counts come from MySQL (one small read), only for such a query."""
    calls = []
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", lambda sql: calls.append(sql) or LEVEL_ROWS)
    without_codes = {k: v for k, v in LEVELS.items() if k != "codes"}
    assert agent.forecast_levels() == without_codes
    assert len(calls) == 1 and "ml_sales_forecast" in calls[0]
    problem, levels = agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL))
    assert problem == LEVEL_PROBLEM and levels == without_codes and len(calls) == 2
    shorter = {**LEVEL_ROWS, "rows": [r for r in LEVEL_ROWS["rows"] if r[1] != "Apr 2027"]}
    monkeypatch.setattr(warehouse, "run_select", lambda sql: shorter)
    assert agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL))[0] == LEVEL_PROBLEM.replace(
        "6 sales months Nov 2026 - Apr 2027", "5 sales months Nov 2026 - Mar 2027")


def test_after_running_nothing_is_sent_back():
    """24-Nov: every level has the same months - 0 rows of one level are not another level's month."""
    for sql in (JOINED_SQL, PRODUCT_SQL, TOTAL_SQL):
        assert agent.forecast_level_problem(QUESTION, sql_of(sql), LEVELS, []) == ("", LEVELS)


@pytest.mark.parametrize("question, sql", [
    ("forecast for GCI TX-675 next month", GCI_SQL),                          # a product named
    ("which products will sell the most next month",                         # products asked for
     "SELECT product_code, forecast_units FROM ml_sales_forecast WHERE level = 'PRODUCT' AND horizon_months = 1"),
    ("which customers will buy the most next quarter", CUSTOMER_SQL),        # customers asked for
    ("how many coolant pumps will be sold in next 6 months",                 # a product group = its products
     "SELECT SUM(f.forecast_units) FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id "
     "WHERE f.level = 'PRODUCT' AND p.product_category LIKE '%coolant pump%'"),
    (QUESTION, TOTAL_SQL),                                                    # the right query
    (QUESTION, "SELECT sales_month, forecast_inr FROM ml_sales_forecast WHERE sales_month = 'Mar 2027'"),  # no filter
    ("net sales in Oct 2026", "SELECT SUM(il.net_taxable_value) FROM fact_invoice_lines il "
                              "JOIN dim_products p ON p.product_id = il.product_id WHERE p.product_code = 'FG01484'"),
])
def test_queries_that_are_let_through_before_running(question, sql):
    assert agent.forecast_level_problem(question, sql_of(sql), LEVELS)[0] == ""


def test_only_the_codes_a_question_names_are_read(monkeypatch):
    """24-Nov: thousands of products are forecast and the guard cuts a read at 500 rows - so only the asked codes."""
    calls = []
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select",
                        lambda sql: calls.append(sql) or {"columns": ["product_code"], "rows": [["FG01484"]]})
    assert agent.codes_with_forecast(["FG01484", "fg09999"]) == {"FG01484"}
    assert "IN ('FG01484', 'FG09999')" in calls[0] and "level = 'PRODUCT'" in calls[0]
    levels = {k: v for k, v in LEVELS.items() if k != "codes"}
    scope = agent.forecast_scope("forecast for FG09999 and FG01484 next month for Sakura", levels)
    assert scope == {"what": "FG09999", "units": False, "group": None, "kind": "code"} and len(calls) == 2
    assert agent.codes_with_forecast([]) == set() and len(calls) == 2


def test_a_failing_codes_read_calls_no_code_missing(monkeypatch):
    def run_select(sql):
        raise warehouse.QueryError("boom")
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", run_select)
    assert agent.codes_with_forecast(["FG09999"]) is None
    levels = {k: v for k, v in LEVELS.items() if k != "codes"}
    assert agent.forecast_scope("how much of FG09999 will we sell next month", levels) == {}


def test_an_unknown_forecast_lets_every_query_through(monkeypatch):
    """An empty table or a failing read: no check, the query runs as it is."""
    assert agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL), {}) == ("", {})
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)

    def run_select(sql):
        raise warehouse.QueryError("Table 'ml_sales_forecast' doesn't exist")
    monkeypatch.setattr(warehouse, "run_select", run_select)
    assert agent.forecast_levels() == {}
    assert agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL))[0] == ""


def test_other_queries_read_nothing(monkeypatch):
    monkeypatch.setattr(warehouse, "run_select", lambda sql: pytest.fail("no read for these queries"))
    for sql in (TOTAL_SQL, "SELECT SUM(il.net_taxable_value) FROM fact_invoice_lines il", JOINED_SQL):
        assert agent.forecast_level_problem(QUESTION, sql_of(sql))[0] == ""         # before running: no read
    assert agent.forecast_level_problem("which products will sell the most", sql_of(PRODUCT_SQL))[0] == ""
    assert agent.forecast_level_problem(QUESTION, sql_of(PRODUCT_SQL), None, [])[0] == ""    # after running


def _example_questions(chunk):
    """The question of a docs example and its "Also asked as" questions."""
    questions = [chunk["heading"].removeprefix("Q: ")]
    also = re.search(r"Also asked as: (.*)", chunk["text"])
    return questions + ([q.strip() for q in also.group(1).rstrip(".").split(";")] if also else [])


@pytest.mark.parametrize("chunk", forecast_examples(), ids=lambda c: c["heading"])
def test_every_forecast_example_of_the_docs_passes_both_checks(chunk):
    sql = strip_fences(chunk["text"])
    for question in _example_questions(chunk):
        for each in (sql, sql_of(sql)):
            assert agent.forecast_level_problem(question, each, LEVELS)[0] == "", question
    assert agent.product_forecast_months(sql_of(sql), LEVELS) == ""


def test_the_mcp_server_reads_nothing_for_other_queries(monkeypatch):
    monkeypatch.setattr(agent, "forecast_levels", lambda: pytest.fail("no read for these queries"))
    for sql in (TOTAL_SQL, GCI_SQL, PRODUCT_SQL, "SELECT SUM(il.net_taxable_value) FROM fact_invoice_lines il"):
        mcp_server.looks_wrong(sql_of(sql))


# ---------- in the graph ----------

@pytest.fixture
def forecast_db(monkeypatch, mysql):
    """The tables with the ml_ ones, today 17-Nov-2026, and the forecast levels of 24-Nov (counted reads)."""
    monkeypatch.setattr(agent, "today", lambda: TODAY)
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    mysql.level_reads = []
    monkeypatch.setattr(agent, "forecast_levels", lambda: mysql.level_reads.append(1) or LEVELS)
    return mysql


def test_the_product_rows_query_is_sent_back_and_the_total_query_is_answered(monkeypatch, forecast_db, user, steps):
    forecast_db.results = [MAR_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{PRODUCT_SQL}\n```", 3000), (f"```sql\n{TOTAL_SQL}\n```", 3100),
                                     (MAR_ANSWER, 800)])

    result = agent.ask(QUESTION, user)

    assert steps == DATA_START + ["write_sql", "check_sql", "retry", "write_sql", "check_sql", "run_sql", "explain"]
    assert len(forecast_db.calls) == 1 and "'TOTAL'" in forecast_db.calls[0]          # the PRODUCT query never ran
    assert LEVEL_PROBLEM in fake.calls[1][-1]["content"]
    assert result.status == "ok" and result.rows == MAR_ROWS["rows"] and result.tries == 2
    assert result.answer == MAR_ANSWER
    assert len(forecast_db.level_reads) == 1                                          # read once per question


def test_it_is_sent_back_only_once(monkeypatch, forecast_db, user, steps):
    forecast_db.results = [NO_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{PRODUCT_SQL}\n```", 3000)] * 2 + [("No rows came back.", 800)])

    result = agent.ask(QUESTION, user)

    # the model insisted: it runs, and its 0 rows are not sent back
    assert steps == DATA_START + ["write_sql", "check_sql", "retry", "write_sql", "check_sql", "run_sql",
                                  "check_names", "explain"]
    assert len(forecast_db.calls) == 1 and result.status == "ok" and result.tries == 2 and len(fake.calls) == 3


def test_a_product_question_is_not_flagged(monkeypatch, forecast_db, user, steps):
    gci = {"columns": ["product_code", "product_description", "sales_month", "forecast_units", "forecast_inr",
                       "matches"],
           "rows": [["FG01484", "GCI TX-675-3A 0.4kW (415V 50Hz)", "Nov 2026", Decimal("71.5"),
                     Decimal("10097493.70"), 1]], "truncated": False}
    forecast_db.results = [gci]
    answer = "The forecast for FG01484 GCI TX-675-3A in sales month Nov 2026 is about 72 units (about INR 1.0 Cr)."
    use_fake_ai(monkeypatch, [(f"```sql\n{GCI_SQL}\n```", 3000), (answer, 800)])

    result = agent.ask("forecast for GCI TX-675 next month", user)

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "explain"]
    assert result.status == "ok" and result.answer == answer and result.tries == 1


def test_a_month_beyond_the_forecast_keeps_its_0_row_answer_with_the_forecast_months(monkeypatch, forecast_db, user,
                                                                                    steps):
    asked = _note_router(monkeypatch, forecast_db, NOTE_ROWS)   # the real forecast months note
    forecast_db.results = [NO_ROWS]
    answer = "Sales month Nov 2027 is not forecast: the forecast covers Nov 2026 to Oct 2027."
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{TOTAL_SQL.replace('Mar 2027', 'Nov 2027')}\n```", 3000),
                                     (answer, 800)])

    result = agent.ask("What is the sales forecast for November 2027?", user)

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "check_names", "explain"]
    assert result.status == "ok" and result.rows == [] and result.answer == answer and result.tries == 1
    assert len(asked) == 1
    assert "Forecast months available (worked out by the app): " + NOTE in fake.calls[1][-1]["content"]
