"""The forecast levels are never added together; the answer step is told the forecast months.

18-Nov: "what is my 2027 total sales" got SUM(forecast_inr) of the 2027 rows (only Jan 2027 was forecast then) as the
year. 24-Nov: the multivariate forecast has three levels with the same 6 months - 'TOTAL' (the company), 'PRODUCT'
(every product: units and INR) and 'CUSTOMER' (every customer: INR). Adding the MONTHS up is right now ("the next 6
months", the forecast months of 2027 - the answer names them, the note below and the rules say the rest is not
forecast); adding the LEVELS together is not (the company counted three times). Two safety nets in our code:
- agent.summed_forecast_months: a SUM / AVG of a forecast column (forecast_inr, low_inr, high_inr, forecast_units ...)
  with no level filter, no product / customer key and not grouped by level is sent back once (lc/graph.check_sql)
  with agent.FORECAST_SUM_PROBLEM; the MCP server's run_sql flags it too;
- agent.forecast_months_note: the answer step of a query on ml_sales_forecast is told which months are forecast at
  all and which past months the model was trained on (read from MySQL by the app, ~70 tokens); other answers are
  unchanged.

The AI is the fake one of test_agent.py (FakeAI behind LangChain); MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_forecast_checks.py
"""
import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from portal import mcp_server
from portal.lc.docs import load_docs
from portal.rag import agent, warehouse
from portal.rag.sql_guard import check_sql, strip_fences
from portal.tests.test_agent import mysql, use_fake_ai  # noqa: F401
from portal.tests.test_graph import DATA_START, steps  # noqa: F401
from portal.tests.test_ml_questions import ALLOWED, FORECAST_ANSWER, FORECAST_ROWS, FORECAST_SQL, TODAY

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

REAL_FORECAST_MONTHS_NOTE = agent.forecast_months_note  # the mysql fixture replaces it
DOCS = Path(__file__).resolve().parents[2] / "docs"
QUESTION = "what is my 2027 total sales"

# the 2027 forecast months added up at ONE level: fine since 24-Nov (the answer names the months)
SUMMED_SQL = """SELECT SUM(forecast_inr) AS forecast_total_inr, SUM(low_inr) AS low_total_inr,
  SUM(high_inr) AS high_total_inr, AVG(mape_pct) AS avg_mape_pct, data_to
FROM ml_sales_forecast
WHERE level = 'TOTAL' AND period_end >= '2027-01-01' AND period_start <= '2027-12-31'
GROUP BY data_to"""
# the same with no level: the TOTAL, PRODUCT and CUSTOMER rows of 2027 added together - sent back
MIXED_SQL = """SELECT SUM(forecast_inr) AS forecast_total_inr, SUM(low_inr) AS low_total_inr,
  SUM(high_inr) AS high_total_inr, data_to
FROM ml_sales_forecast
WHERE period_end >= '2027-01-01' AND period_start <= '2027-12-31'
GROUP BY data_to"""
# the docs' query (docs/sql_examples.md "What will our total sales be in 2027?"): one row per forecast month
PER_MONTH_SQL = """SELECT f.sales_month, f.period_start, f.period_end, ROUND(f.forecast_inr, 2) AS forecast_inr,
  ROUND(f.low_inr, 2) AS low_inr, ROUND(f.high_inr, 2) AS high_inr, f.mape_pct, f.data_to,
  COUNT(*) OVER () AS forecast_months_in_period
FROM ml_sales_forecast f
WHERE f.level = 'TOTAL' AND f.period_end >= '2027-01-01' AND f.period_start <= '2027-12-31'
ORDER BY f.period_start"""
DATA_TO = datetime.date(2026, 10, 31)


def sales_month(year, month):
    """(name, first day, last day) of a sales month: 'Jan 2027' = 21-Dec-2026 to 20-Jan-2027."""
    end = datetime.date(year, month, 20)
    start = datetime.date(year - (month == 1), month - 1 or 12, 21)
    return end.strftime("%b %Y"), start, end


# the 2027 rows of the run of 24-Nov-2026 (6 sales months ahead: Nov 2026 to Apr 2027): Jan to Apr 2027 are in 2027
YEAR_ROWS = {"columns": ["sales_month", "period_start", "period_end", "forecast_inr", "low_inr", "high_inr",
                         "mape_pct", "data_to", "forecast_months_in_period"],
             "rows": [[*sales_month(2027, m), Decimal(f), Decimal(lo), Decimal(hi), Decimal("3.90"), DATA_TO, 4]
                      for m, f, lo, hi in [
                          (1, "534592070.00", "494993758.00", "574190382.00"),
                          (2, "533837372.00", "490999762.00", "576674983.00"),
                          (3, "585758436.00", "535138744.00", "636378128.00"),
                          (4, "546298184.00", "495716425.00", "596879943.00")]],
             "truncated": False}
YEAR_ANSWER = ("Sales months Jan 2027 to Apr 2027 (21-Dec-2026 to 20-Apr-2027) of 2027 are forecast, month by month: "
               "Jan 2027 about INR 53.5 Cr (range 49.5 - 57.4 Cr) ... Apr 2027 about INR 54.6 Cr (range 49.6 - 59.7 "
               "Cr), average error 3.90 %; May to Dec 2027 are not forecast and have no actual sales yet.")
# what MySQL had (18-Nov, laptop): TOTAL Nov 2026 - Oct 2027 (12 months), PRODUCT Nov 2026 - Jan 2027 (3 months)
# + the training months of every row (18-Nov, "is that trained for 12 months?": trained on 30, forecasts 12)
TRAINED = ["May 2024", "Oct 2026", 30]
NOTE_ROWS = {"columns": ["level", "sales_month", "period_start", "period_end", "data_to", "train_from_month",
                         "train_to_month", "train_months"],
             "rows": [["TOTAL", *sales_month(2026 + (m > 12), (m - 1) % 12 + 1), DATA_TO, *TRAINED]
                      for m in range(11, 23)]
                     + [["PRODUCT", *sales_month(2026 + (m > 12), (m - 1) % 12 + 1), DATA_TO, *TRAINED]
                        for m in range(11, 14)],
             "truncated": False}
NOTE = ("total - Nov 2026 to Oct 2027 (12 sales months, 21-Oct-2026 to 20-Oct-2027); products - Nov 2026 to "
        "Jan 2027 (3 sales months); trained on May 2024 to Oct 2026 (30 complete sales months); data up to "
        "31-Oct-2026. No other month is forecast - never give these as a longer period's total.")


def forecast_examples():
    """The example SQL of docs/sql_examples.md that reads ml_sales_forecast."""
    return [c for c in load_docs(DOCS) if c["kind"] == "example" and "ml_sales_forecast" in strip_fences(c["text"])]


# ---------- the check ----------

@pytest.mark.parametrize("sql", [
    MIXED_SQL,
    MIXED_SQL.replace("GROUP BY data_to", "").replace(", data_to\n", "\n"),             # no GROUP BY at all
    "SELECT AVG(forecast_inr) AS avg_month FROM ml_sales_forecast",
    "SELECT ROUND(SUM(f.forecast_units), 0) AS units FROM ml_sales_forecast f WHERE f.horizon_months <= 6",
    "SELECT (SELECT SUM(high_inr) FROM ml_sales_forecast WHERE sales_month = 'Nov 2026') AS nov_high",   # in a subquery
    "WITH m AS (SELECT sales_month, forecast_inr FROM ml_sales_forecast) SELECT SUM(m.forecast_inr) AS total FROM m",
    "SELECT SUM(forecast_inr) FROM ml_sales_forecast WHERE level <> 'TOTAL'",          # PRODUCT + CUSTOMER rows
    "SELECT sales_month, SUM(forecast_inr) FROM ml_sales_forecast GROUP BY sales_month",   # grouped, not by level
])
def test_forecast_levels_added_together_are_found(sql):
    assert agent.summed_forecast_months(sql) is True


@pytest.mark.parametrize("sql", [
    FORECAST_SQL, PER_MONTH_SQL,
    SUMMED_SQL,                                       # the months of one level added up: fine since 24-Nov
    "SELECT ROUND(SUM(f.forecast_inr) / 1e7, 1) AS cr FROM ml_sales_forecast f WHERE f.level = 'TOTAL' "
    "AND YEAR(f.period_end) = 2027",
    # a product's / a customer's months, the products of a group, a state's customers
    "SELECT f.product_code, SUM(f.forecast_units) FROM ml_sales_forecast f WHERE f.level = 'PRODUCT' "
    "GROUP BY f.product_code",
    "SELECT SUM(forecast_inr) FROM ml_sales_forecast WHERE customer_name LIKE '%Sakura%'",
    "SELECT SUM(forecast_units) FROM ml_sales_forecast WHERE product_code = 'FG01484'",
    "SELECT SUM(f.forecast_units) FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id "
    "WHERE p.product_category LIKE '%coolant pump%'",
    "SELECT cu.state, SUM(f.forecast_inr) FROM ml_sales_forecast f JOIN dim_customers cu "
    "ON cu.customer_id = f.customer_id GROUP BY cu.state",
    "SELECT level, SUM(forecast_inr) FROM ml_sales_forecast GROUP BY level",          # each level on its own row
    "SELECT SUM(forecast_inr) FROM ml_sales_forecast WHERE level IN ('PRODUCT')",
    # the actual sales per forecast month - a SUM of the invoices, not of the forecast
    "SELECT f.sales_month, f.forecast_inr, ROUND(SUM(il.net_taxable_value), 2) AS actual_inr FROM ml_sales_forecast f "
    "JOIN fact_invoice_lines il ON il.invoice_date BETWEEN f.period_start AND f.period_end "
    "WHERE f.level = 'TOTAL' GROUP BY f.sales_month, f.forecast_inr",
    # a window total next to each month's row; the highest month by MAX
    "SELECT sales_month, forecast_inr, SUM(forecast_inr) OVER () AS all_months FROM ml_sales_forecast "
    "WHERE level = 'TOTAL'",
    "SELECT MAX(forecast_inr) FROM ml_sales_forecast",
    # no forecast table, unreadable SQL, nothing
    "SELECT SUM(il.net_taxable_value) FROM fact_invoice_lines il",
    "SELECT SUM(forecast_inr FROM ml_sales_forecast (", "", None,
])
def test_one_level_and_other_queries_are_fine(sql):
    assert agent.summed_forecast_months(sql) is False


@pytest.mark.parametrize("chunk", forecast_examples(), ids=lambda c: c["heading"])
def test_every_forecast_example_of_the_docs_passes(chunk):
    sql = strip_fences(chunk["text"])
    assert agent.summed_forecast_months(sql) is False
    assert agent.summed_forecast_months(check_sql(sql, allowed_tables=ALLOWED)) is False


def test_there_are_forecast_examples():
    assert len(forecast_examples()) >= 8


def test_the_problem_says_one_level():
    assert agent.FORECAST_SUM_PROBLEM.startswith("ml_sales_forecast has three levels that must never be added together")
    assert "level = 'TOTAL'" in agent.FORECAST_SUM_PROBLEM and "level = 'CUSTOMER'" in agent.FORECAST_SUM_PROBLEM
    assert "Adding the forecast months up is fine" in agent.FORECAST_SUM_PROBLEM


def test_the_mcp_server_flags_it_too():
    assert agent.FORECAST_SUM_PROBLEM in mcp_server.looks_wrong(check_sql(MIXED_SQL, allowed_tables=ALLOWED))
    assert agent.FORECAST_SUM_PROBLEM not in mcp_server.looks_wrong(check_sql(PER_MONTH_SQL, allowed_tables=ALLOWED))
    assert agent.FORECAST_SUM_PROBLEM not in mcp_server.looks_wrong(check_sql(SUMMED_SQL, allowed_tables=ALLOWED))


# ---------- in the graph: sent back once before it runs ----------

@pytest.fixture
def forecast_db(monkeypatch, mysql):
    """The tables with the ml_ ones, today 17-Nov-2026."""
    monkeypatch.setattr(agent, "today", lambda: TODAY)
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    return mysql


def test_levels_added_together_are_sent_back_once_and_the_per_month_query_is_answered(monkeypatch, forecast_db,
                                                                                      user, steps):
    forecast_db.results = [YEAR_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{MIXED_SQL}\n```", 3000), (f"```sql\n{PER_MONTH_SQL}\n```", 3100),
                                     (YEAR_ANSWER, 800)])

    result = agent.ask(QUESTION, user)

    assert steps == DATA_START + ["write_sql", "check_sql", "retry", "write_sql", "check_sql", "run_sql", "explain"]
    assert len(forecast_db.calls) == 1 and "SUM(forecast_inr)" not in forecast_db.calls[0]   # the sum never ran
    assert agent.FORECAST_SUM_PROBLEM in fake.calls[1][-1]["content"]
    assert result.status == "ok" and result.rows == YEAR_ROWS["rows"] and result.tries == 2
    assert result.answer == YEAR_ANSWER


def test_it_is_sent_back_only_once(monkeypatch, forecast_db, user):
    one_row = {"columns": ["forecast_total_inr", "low_total_inr", "high_total_inr", "data_to"],
               "rows": [[Decimal("2200485062.00"), Decimal("2016848689.00"), Decimal("2384123437.00"),
                         datetime.date(2026, 10, 31)]], "truncated": False}
    forecast_db.results = [one_row]
    one_row_answer = "The forecast is about INR 220.0 Cr (range 201.7 - 238.4 Cr)."
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{MIXED_SQL}\n```", 3000)] * 2 + [(one_row_answer, 800)])

    result = agent.ask(QUESTION, user)

    assert len(forecast_db.calls) == 1 and result.status == "ok" and result.tries == 2   # the model insisted: it runs
    assert len(fake.calls) == 3


# ---------- the fact note for the answer step ----------

def test_the_note_names_the_forecast_months(monkeypatch):
    calls = []
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", lambda sql: calls.append(sql) or NOTE_ROWS)
    assert agent.forecast_months_note(FORECAST_SQL) == NOTE
    assert len(calls) == 1 and "GROUP BY" in calls[0] and "ml_sales_forecast" in calls[0]
    assert agent.forecast_months_note("SELECT 1 FROM fact_invoice_lines") == ""     # other SQL: no query at all
    assert agent.forecast_months_note(None) == "" and len(calls) == 1
    assert len(NOTE) < 360                                                           # about 70 tokens


def test_a_forecast_table_without_training_columns_gives_the_note_without_them(monkeypatch):
    """An ml_sales_forecast made before 18-Nov (train_* NULL) - the months are still said, the training part left out."""
    old = {**NOTE_ROWS, "rows": [row[:5] + [None, None, None] for row in NOTE_ROWS["rows"]]}
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", lambda sql: old)
    assert agent.forecast_months_note(FORECAST_SQL) == NOTE.replace(
        "trained on May 2024 to Oct 2026 (30 complete sales months); ", "")


@pytest.mark.parametrize("failure", [warehouse.QueryError("boom"), warehouse.WarehouseUnavailable("down"),
                                     KeyError("rows")])
def test_a_failing_note_query_leaves_the_note_out(monkeypatch, failure):
    def run_select(sql):
        raise failure
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", run_select)
    assert agent.forecast_months_note(FORECAST_SQL) == ""
    monkeypatch.setattr(warehouse, "run_select", lambda sql: {"columns": [], "rows": [], "truncated": False})
    assert agent.forecast_months_note(FORECAST_SQL) == ""                            # no forecast rows: no note


def _note_router(monkeypatch, mysql, note):
    """warehouse.run_select: the note's query gets `note` (raised when an Exception), every other SQL goes to the
    fake MySQL; returns the list of note queries."""
    asked = []

    def run_select(sql):
        if "MAX(data_to) AS data_to" in sql and "GROUP BY" in sql:
            asked.append(sql)
            if isinstance(note, Exception):
                raise note
            return note
        return mysql.run_select(sql)
    monkeypatch.setattr(warehouse, "run_select", run_select)
    monkeypatch.setattr(agent, "forecast_months_note", REAL_FORECAST_MONTHS_NOTE)
    return asked


def test_the_answer_request_of_a_forecast_query_gets_the_note(monkeypatch, forecast_db, user):
    asked = _note_router(monkeypatch, forecast_db, NOTE_ROWS)
    forecast_db.results = [FORECAST_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{FORECAST_SQL}\n```", 3000), (FORECAST_ANSWER, 800)])

    result = agent.ask("What will our sales be next month?", user)

    assert result.status == "ok" and result.answer == FORECAST_ANSWER
    assert len(forecast_db.calls) == 1 and len(asked) == 1
    assert "Forecast months available (worked out by the app): " + NOTE in fake.calls[1][-1]["content"]


def test_other_answers_get_no_note_and_no_query(monkeypatch, forecast_db, user):
    asked = _note_router(monkeypatch, forecast_db, NOTE_ROWS)
    forecast_db.results = [{"columns": ["net_sales_inr"], "rows": [[Decimal("1.00")]], "truncated": False}]
    fake = use_fake_ai(monkeypatch, [("```sql\nSELECT ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr "
                                      "FROM fact_invoice_lines il WHERE il.invoice_date BETWEEN '2026-09-21' "
                                      "AND '2026-10-20'\n```", 3000), ("Net sales were INR 1.00.", 800)])

    agent.ask("net sales in Oct 2026", user)

    assert asked == [] and "Forecast months" not in fake.calls[1][-1]["content"]


def test_the_request_text_of_other_answers_is_unchanged(monkeypatch):
    """explain_values of a query without ml_sales_forecast is the same with the real note function as without it."""
    result = agent.AskResult(text="net sales in Oct 2026", status="ok", columns=["net_sales_inr"],
                             rows=[[Decimal("1.00")]],
                             sql="SELECT SUM(net_taxable_value) AS net_sales_inr FROM fact_invoice_lines")
    monkeypatch.setattr(warehouse, "run_select", lambda sql: pytest.fail("no query for other answers"))
    monkeypatch.setattr(agent, "data_coverage_notes", lambda sql: [])
    with_real = agent.explain_values(result, agent.ROWS_FOR_ANSWER)
    monkeypatch.setattr(agent, "forecast_months_note", lambda sql: "")
    assert agent.explain_values(result, agent.ROWS_FOR_ANSWER) == with_real


def test_a_failing_note_query_still_gives_the_answer_without_the_note(monkeypatch, forecast_db, user):
    asked = _note_router(monkeypatch, forecast_db, warehouse.QueryError("Table 'ml_sales_forecast' doesn't exist"))
    forecast_db.results = [FORECAST_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{FORECAST_SQL}\n```", 3000), (FORECAST_ANSWER, 800)])

    result = agent.ask("What will our sales be next month?", user)

    assert len(asked) == 1 and result.status == "ok" and result.answer == FORECAST_ANSWER
    request = fake.calls[1][-1]["content"]
    assert "Forecast months available" not in request and "ML results: " in request
