"""A forecast question is answered from the right part of the forecast - and what has no forecast is said plainly.

23-Nov (demo, the company's local model): "how many coolant pumps will be sold in next 6 months" read ml_sales_forecast
level 'TOTAL' (the whole company, INR) and the answer called it "the forecast for coolant pump sales". 24-Nov: the
multivariate forecast has units per product (level 'PRODUCT', every product sold in the last 12 complete months) and
INR per customer (level 'CUSTOMER'), so coolant pumps = the SUM of their products' rows and a state = the SUM of its
customers' rows. What still has no forecast (agent.forecast_scope): units per customer / place, a product for a
customer / place, sales persons, an item code without forecast rows. Three places in our code:
- the SQL request's note (question_notes.forecast_scope_line): the forecasts that exist and "say no such forecast
  exists, give the actual sales of the last 6 complete sales months, labelled as actual";
- the SQL check (agent.forecast_level_problem, lc/graph.py check_sql): such a question's query on ml_sales_forecast
  is sent back once (FORECAST_SCOPE_PROBLEM) - and so is a question about a part of the company (coolant pumps,
  customers) whose query reads only the company's TOTAL rows (PART_LEVEL_PROBLEM: the demo's mistake);
- the answer check (answer_verify check 11): forecast rows given as the forecast asked are rewritten once.
And a ranking ahead ("top 2 products next 6 months", "top 5 customers next quarter") is told how to sum each one's
forecast over the months asked (question_notes.top_products_line / top_products_answer_line).

No test calls the AI or MySQL: the AI is test_agent's FakeAI, MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_forecast_scope.py
"""
import datetime
from decimal import Decimal

import pytest

from portal import answer_verify
from portal import question_notes as qn
from portal.rag import agent, warehouse
from portal.rag.sql_guard import check_sql
from portal.tests.test_agent import mysql, use_fake_ai  # noqa: F401
from portal.tests.test_forecast_level_checks import LEVELS
from portal.tests.test_graph import DATA_START, steps  # noqa: F401
from portal.tests.test_ml_questions import ALLOWED

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

NOV_24 = datetime.date(2026, 11, 24)
# 09-Dec: the months ahead count from today's sales month - on 05-Nov-2026 (sales month Nov 2026, the first forecast
# month) they are the forecast months these ranking tests were written for
NOV_05 = datetime.date(2026, 11, 5)
DATA_END = datetime.date(2026, 10, 31)
# the product master's groups (agent.product_groups): product_category / sap_segment names
GROUPS = [("product_category", "Trochoid pumps"), ("product_category", "GCI"), ("product_category", "Coolant pumps"),
          ("product_category", "YTH-PARTS"), ("product_category", "Coolant Units"),
          ("product_category", "Hydraulic motors"), ("product_category", "Procon Pumps")]
# the rows of agent.PRODUCT_GROUPS_SQL
GROUP_ROWS = {"columns": ["product_category", "sap_segment"],
              "rows": [[name, name] for _column, name in GROUPS] + [[None, "Coolant pumps"]], "truncated": False}

# the 3 demo questions - they HAVE a forecast now (the coolant pump products' units)
SIX_MONTHS = "how many coolant pumps will be sold in next 6 months"
NUMBER_OF = "give me the number of coolant pumps will be sold in next 6 months"
COUNT_OF = "count of coolant pumps sold in next 3 months"
DEMO = [SIX_MONTHS, NUMBER_OF, COUNT_OF]
# the demo's wrong query: the company's TOTAL rows
TOTAL_SQL = """SELECT f.sales_month, f.period_start, f.period_end, ROUND(f.forecast_inr, 2) AS forecast_inr,
  ROUND(f.low_inr, 2) AS low_inr, ROUND(f.high_inr, 2) AS high_inr, f.mape_pct, f.data_to
FROM ml_sales_forecast f WHERE f.level = 'TOTAL' AND f.horizon_months <= 6 ORDER BY f.period_start"""
# the right one (docs/sql_examples.md "How many coolant pumps will we sell in the next 6 months?")
GROUP_SQL = """SELECT f.sales_month, f.period_start, f.period_end, ROUND(SUM(f.forecast_units), 1) AS forecast_units,
  ROUND(SUM(f.forecast_inr), 2) AS forecast_inr, COUNT(DISTINCT f.product_id) AS products_forecast,
  MAX(f.data_to) AS data_to
FROM ml_sales_forecast f JOIN dim_products p ON p.product_id = f.product_id
WHERE f.level = 'PRODUCT' AND f.horizon_months <= 6 AND p.product_category LIKE '%coolant pump%'
GROUP BY f.sales_month, f.period_start, f.period_end ORDER BY f.period_start"""
GROUP_ROWS_6 = {"columns": ["sales_month", "period_start", "period_end", "forecast_units", "forecast_inr",
                            "products_forecast", "data_to"],
                "rows": [[month, None, None, Decimal(units), Decimal(inr), 313, DATA_END]
                         for month, units, inr in (("Nov 2026", "998.8", "43540163.00"),
                                                   ("Dec 2026", "962.4", "41566431.80"),
                                                   ("Jan 2027", "990.3", "42538150.10"),
                                                   ("Feb 2027", "972.7", "42284053.10"),
                                                   ("Mar 2027", "1145.3", "47456189.70"),
                                                   ("Apr 2027", "1015.1", "43579043.00"))],
                "truncated": False}
GROUP_ANSWER = ("The ML forecast for coolant pumps (313 products) is about 999 units in Nov 2026, 962 in Dec 2026, "
                "990 in Jan 2027, 973 in Feb 2027, 1,145 in Mar 2027 and 1,015 in Apr 2027, based on data up to "
                "31-Oct-2026.")

# a question that has NO forecast: units of a product group per customer
EACH_CUSTOMER = "how many coolant pumps will each customer buy next quarter"
CUSTOMER_SQL = """SELECT f.customer_name, ROUND(SUM(f.forecast_inr), 2) AS forecast_inr FROM ml_sales_forecast f
WHERE f.level = 'CUSTOMER' AND f.horizon_months <= 3 GROUP BY f.customer_name ORDER BY forecast_inr DESC LIMIT 10"""
CUSTOMER_ROWS = {"columns": ["customer_name", "forecast_inr"],
                 "rows": [["Sakura Pump Japan Co., Ltd.", Decimal("55869952.88")],
                          ["Crescent Tech Industries Limited", Decimal("52080236.10")]], "truncated": False}
CUSTOMER_ANSWER = ("Sakura Pump Japan Co., Ltd. will buy about INR 5.6 Cr of coolant pumps next quarter and Crescent "
                   "Tech Industries Limited about INR 5.2 Cr.")
# the right query: the actual units of the last 6 complete sales months, per customer
ACTUAL_SQL = """SELECT cu.customer_name, c.sales_month, SUM(il.net_quantity) AS units_sold
FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_products p ON p.product_id = il.product_id JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE p.product_category = 'Coolant pumps'
  AND c.sales_month IN ('May 2026', 'Jun 2026', 'Jul 2026', 'Aug 2026', 'Sep 2026', 'Oct 2026')
GROUP BY cu.customer_name, c.sales_month, c.sales_period_no ORDER BY MIN(il.invoice_date)"""
ACTUAL_ROWS = {"columns": ["customer_name", "sales_month", "units_sold"],
               "rows": [["Sakura Pump Japan Co., Ltd.", m, Decimal(v)]
                        for m, v in (("May 2026", "112.000"), ("Jun 2026", "98.000"), ("Jul 2026", "140.000"))],
               "truncated": False}
HONEST_ANSWER = ("There is no forecast of coolant pump units per customer - customer forecasts are in INR. For "
                 "reference, Sakura Pump Japan Co., Ltd. bought 98 to 140 coolant pumps a month in May - Jul 2026 "
                 "(actual).")

# the questions that are fine: the company total, a product with its own forecast rows, actual units sold
TOTAL_QUESTION = "what will our sales be next month"
OWN_PRODUCT = "what is the sales forecast for FG01484 in the next 3 months"
ACTUAL_UNITS = "how many coolant pumps were sold last month"
OWN_PRODUCT_SQL = """SELECT f.product_code, f.product_description, f.sales_month, f.forecast_units, f.forecast_inr,
  f.low_inr, f.high_inr, f.mape_pct, f.data_to FROM ml_sales_forecast f WHERE f.level = 'PRODUCT'
  AND f.product_code = 'FG01484' ORDER BY f.period_start"""
SCOPE_PROBLEM = (
    "There is no forecast of coolant pumps per customer / place (units): ml_sales_forecast has the company total (6 "
    "sales months Nov 2026 - Apr 2027); per product: every product sold in the last 12 complete months (3,779 "
    "products, units and INR), Nov 2026 - Apr 2027; per customer: every customer that bought in the last 12 complete "
    "months (3,328 customers, INR only), Nov 2026 - Apr 2027. Do not read ml_sales_forecast for this: give the actual "
    "sales of coolant pumps for the customers / places asked (p.product_category = 'Coolant pumps'; units = "
    "SUM(il.net_quantity)) of the last 6 complete sales months from fact_invoice_lines, one row per sales month, so "
    "the answer can say no such forecast exists and give these as actual sales - never another level's or item's "
    "forecast as if it were that.")
PART_PROBLEM = agent.PART_LEVEL_PROBLEM.format(what="coolant pumps")


def sql_of(sql):
    return check_sql(sql, ALLOWED)


@pytest.fixture(autouse=True)
def known(monkeypatch):
    """The forecast levels and the product groups of MySQL (24-Nov), nothing kept from another test."""
    qn.clear_cache()
    monkeypatch.setattr(agent, "forecast_levels", lambda: LEVELS)
    monkeypatch.setattr(agent, "product_groups", lambda: GROUPS)
    yield
    qn.clear_cache()


def ends(day):
    return lambda: day


# ---------- what a question asks that has no forecast ----------

@pytest.mark.parametrize("question, scope", [
    (EACH_CUSTOMER, {"what": "coolant pumps", "units": True, "group": ("product_category", "Coolant pumps"),
                     "kind": "product for customer"}),
    ("which state will buy the most GCI next quarter", {"what": "GCI", "units": False,
                                                        "group": ("product_category", "GCI"),
                                                        "kind": "product for customer"}),
    ("how many units will our customers buy next month", {"what": "", "units": True, "group": None,
                                                          "kind": "customer units"}),
    ("sales forecast per sales person next quarter", {"what": "sales persons", "units": False, "group": None,
                                                      "kind": "sales person"}),
    ("sales forecast for FG09999 next month", {"what": "FG09999", "units": False, "group": None, "kind": "code"}),
])
def test_forecasts_that_do_not_exist(question, scope):
    assert agent.forecast_scope(question, LEVELS, GROUPS) == scope


@pytest.mark.parametrize("question", [
    *DEMO, TOTAL_QUESTION, "What is the sales forecast for March 2027?", OWN_PRODUCT,
    "sales forecast of GCI TX-675-3A next month", "which products will sell the most next month",
    "how many hydraulic motors should we produce next month", "top customers next quarter",
    "how much will Sakura Pump buy next quarter", "What will Karnataka's sales be next month?",
    "how many new customers will we get next month",                                  # a count of customers
])
def test_questions_with_a_forecast_ask_nothing_missing(question):
    assert agent.forecast_scope(question, LEVELS, GROUPS) == {}


def test_an_unknown_forecast_table_finds_nothing():
    assert agent.forecast_scope(EACH_CUSTOMER, {}, GROUPS) == {}


def test_the_product_groups_come_from_the_master_each_name_once(monkeypatch):
    monkeypatch.undo()
    qn.clear_cache()
    asked = []
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "run_select", lambda sql: asked.append(sql) or GROUP_ROWS)
    assert agent.product_groups() == GROUPS and agent.product_groups() == GROUPS
    assert len(asked) == 1                                                            # kept a while
    monkeypatch.setattr(warehouse, "run_select", lambda sql: (_ for _ in ()).throw(warehouse.QueryError("boom")))
    qn.clear_cache()
    assert agent.product_groups() == []


# ---------- the SQL request's note ----------

SCOPE_NOTE = (
    "- forecasts (ml_sales_forecast): the company total (6 sales months Nov 2026 - Apr 2027); per product: every "
    "product sold in the last 12 complete months (3,779 products, units and INR), Nov 2026 - Apr 2027; per customer: "
    "every customer that bought in the last 12 complete months (3,328 customers, INR only), Nov 2026 - Apr 2027. No "
    "forecast of coolant pumps per customer / place (units): say so and give the actual sales of coolant pumps for "
    "the customers / places asked (p.product_category = 'Coolant pumps'; units = SUM(il.net_quantity)) of the last 6 "
    "complete sales months (May 2026 to Oct 2026), labelled as actual - never another level's or item's forecast as "
    "that.")


def test_a_question_without_a_forecast_gets_the_note():
    assert qn.forecast_scope_line(EACH_CUSTOMER, NOV_24, ends(DATA_END)) == SCOPE_NOTE
    assert SCOPE_NOTE in qn.sql_notes(EACH_CUSTOMER, NOV_24, ends(DATA_END))


def test_the_note_moves_with_today_and_the_data():
    line = qn.forecast_scope_line(EACH_CUSTOMER, datetime.date(2027, 2, 25), ends(datetime.date(2027, 2, 24)))
    assert "(Sep 2026 to Feb 2027)" in line                                           # Feb 2027 ended 20-Feb-2027


def test_a_code_without_forecast_rows_gets_the_note():
    line = qn.forecast_scope_line("sales forecast for FG09999 next month", NOV_24, ends(DATA_END))
    assert "No forecast of FG09999:" in line and "actual sales of FG09999 (net sales INR)" in line


@pytest.mark.parametrize("question", [*DEMO, TOTAL_QUESTION, OWN_PRODUCT, ACTUAL_UNITS, "top customers in Japan",
                                      "how much will Sakura Pump buy next quarter"])
def test_questions_with_a_forecast_get_no_note(question):
    def never():
        raise AssertionError("no data end for this question")
    assert qn.forecast_scope_line(question, NOV_24, never) == ""


def test_a_question_without_customer_words_reads_nothing(monkeypatch):
    monkeypatch.setattr(agent, "forecast_levels", lambda: pytest.fail("no read for this question"))
    monkeypatch.setattr(agent, "product_groups", lambda: pytest.fail("no read for this question"))
    for question in (TOTAL_QUESTION, "What will our sales be in the next 3 months?", "forecast for Aug 2027",
                     SIX_MONTHS):
        assert qn.forecast_scope_line(question, NOV_24, ends(DATA_END)) == ""


def test_the_answer_note_says_no_such_forecast_and_actual_rows_are_actual():
    actual = qn.no_forecast_line(EACH_CUSTOMER, ACTUAL_SQL)
    assert actual.startswith("- there is no forecast of coolant pumps per customer / place (units) (forecasts: the "
                             "company total (6 sales months Nov 2026 - Apr 2027);")
    assert actual.endswith("the rows are actual sales - call them actual, never a forecast.")
    assert qn.no_forecast_line(EACH_CUSTOMER, CUSTOMER_SQL).endswith(
        "these ml_sales_forecast rows are not that forecast - never call them so.")
    assert qn.no_forecast_line(SIX_MONTHS, GROUP_SQL) == "" and qn.no_forecast_line(TOTAL_QUESTION, TOTAL_SQL) == ""


# ---------- the SQL checks (before the query runs) ----------

def test_a_query_for_a_forecast_that_does_not_exist_is_sent_back():
    problem, levels = agent.forecast_level_problem(EACH_CUSTOMER, sql_of(CUSTOMER_SQL), LEVELS)
    assert problem == SCOPE_PROBLEM and levels == LEVELS and agent.is_forecast_scope_problem(problem)


@pytest.mark.parametrize("question", DEMO)
def test_the_demo_query_on_the_company_total_is_sent_back(question):
    """23-Nov: "how many coolant pumps" read the TOTAL rows - now sent back to the coolant pump products' rows."""
    problem, _levels = agent.forecast_level_problem(question, sql_of(TOTAL_SQL), LEVELS)
    assert problem == PART_PROBLEM and not agent.is_forecast_scope_problem(problem)
    assert PART_PROBLEM.startswith("The question asks about coolant pumps, not the whole company")


@pytest.mark.parametrize("question, what", [
    ("which products will sell the most next month", "products"), ("top customers next quarter", "customers / places"),
    ("forecast for FG01484 next month", "FG01484"), ("forecast of GCI TX-675 next month", "TX-675"),
])
def test_other_parts_read_from_the_total_are_sent_back(question, what):
    assert agent.forecast_level_problem(question, sql_of(TOTAL_SQL), LEVELS)[0] == \
        agent.PART_LEVEL_PROBLEM.format(what=what)


@pytest.mark.parametrize("question, sql", [
    (TOTAL_QUESTION, TOTAL_SQL),
    (SIX_MONTHS, GROUP_SQL),                                                          # the right query
    (OWN_PRODUCT, OWN_PRODUCT_SQL),
    ("sales forecast of GCI TX-675-3A next month", OWN_PRODUCT_SQL),
    (ACTUAL_UNITS, TOTAL_SQL),                                                        # asks actual sales
    ("coolant pumps sold in the last 6 months vs the forecast of the next 6 months", TOTAL_SQL),
    (EACH_CUSTOMER, ACTUAL_SQL),                                                      # the right query
    ("how much will Sakura Pump buy next quarter", CUSTOMER_SQL),
    # a group's share of the company: the TOTAL rows next to the group's products
    (SIX_MONTHS, "SELECT (SELECT SUM(forecast_units) FROM ml_sales_forecast WHERE level = 'PRODUCT') AS products, "
                 "(SELECT SUM(forecast_units) FROM ml_sales_forecast WHERE level = 'TOTAL') AS company"),
])
def test_these_queries_are_let_through(question, sql):
    assert agent.forecast_level_problem(question, sql_of(sql), LEVELS)[0] == ""


def test_the_check_reads_the_forecast_only_for_such_questions(monkeypatch):
    monkeypatch.setattr(agent, "forecast_levels", lambda: pytest.fail("no read for these"))
    monkeypatch.setattr(agent, "product_groups", lambda: pytest.fail("no read for these"))
    assert agent.forecast_scope_problem(EACH_CUSTOMER, sql_of(ACTUAL_SQL)) == ("", None)    # no forecast query
    assert agent.forecast_scope_problem(TOTAL_QUESTION, sql_of(TOTAL_SQL)) == ("", None)    # only generic words
    assert agent.forecast_scope_problem(ACTUAL_UNITS, sql_of(TOTAL_SQL)) == ("", None)      # actual sales asked
    assert agent.forecast_scope_problem(SIX_MONTHS, sql_of(GROUP_SQL)) == ("", None)        # no customer words


# ---------- the answer check (check 11) ----------

def result_of(question, sql, data):
    return agent.AskResult(text=question, status="ok", sql=sql, columns=data["columns"], rows=data["rows"],
                           truncated=False, understood_as="")


def scope_check(result, answer):
    """Check 11 alone (the other checks see the made-up rows of these tests too)."""
    return answer_verify.forecast_scope_problems(result, answer, *answer_verify._forecast_scope(result))


def test_customer_rows_called_the_coolant_pumps_per_customer_are_rewritten():
    correction = scope_check(result_of(EACH_CUSTOMER, CUSTOMER_SQL, CUSTOMER_ROWS), CUSTOMER_ANSWER)
    assert correction == [
        "Your answer gives these rows as coolant pumps per customer / place (units), but they are the forecast of "
        "Sakura Pump Japan Co., Ltd., Crescent Tech Industries Limited (INR), not of coolant pumps per customer / "
        "place (units). Say plainly that "
        "no forecast of coolant pumps per customer / place (units) exists (forecasts: the company total (6 sales "
        "months Nov 2026 - Apr 2027); per product: every product sold in the last 12 complete months (3,779 products, "
        "units and INR), Nov 2026 - Apr 2027; per customer: every customer that bought in the last 12 complete months "
        "(3,328 customers, INR only), Nov 2026 - Apr 2027) - never call these numbers the forecast of coolant pumps "
        "per customer / place (units)."]


@pytest.mark.parametrize("answer", [
    HONEST_ANSWER,
    "There is no coolant pump forecast per customer. Sakura Pump Japan Co., Ltd.'s total forecast is about INR 5.6 Cr.",
    "Coolant pumps are not forecast per customer: customer forecasts are in INR only.",
])
def test_an_answer_that_says_no_such_forecast_exists_is_not_flagged(answer):
    assert scope_check(result_of(EACH_CUSTOMER, CUSTOMER_SQL, CUSTOMER_ROWS), answer) == []


def test_a_group_forecast_and_the_company_total_are_not_flagged():
    assert answer_verify.problems(result_of(SIX_MONTHS, GROUP_SQL, GROUP_ROWS_6), GROUP_ANSWER) == ("", "")
    total_rows = {"columns": ["sales_month", "forecast_inr", "low_inr", "high_inr"],
                  "rows": [["Nov 2026", Decimal("547715300.00"), Decimal("513906653.00"), Decimal("581523946.00")]],
                  "truncated": False}
    total = "The total sales forecast for Nov 2026 is about INR 54.8 Cr (range 51.4 - 58.2 Cr)."
    assert answer_verify.problems(result_of(TOTAL_QUESTION, TOTAL_SQL, total_rows), total) == ("", "")


def test_actual_rows_are_never_flagged_by_this_check():
    assert scope_check(result_of(EACH_CUSTOMER, ACTUAL_SQL, ACTUAL_ROWS), HONEST_ANSWER) == []
    # a question that also asks actual sales: its forecast rows are not this check's
    assert scope_check(result_of(ACTUAL_UNITS + " and per customer next quarter", CUSTOMER_SQL, CUSTOMER_ROWS),
                       CUSTOMER_ANSWER) == []


# ---------- in the graph ----------

@pytest.fixture
def ml_chat(monkeypatch, mysql):  # noqa: F811
    monkeypatch.setattr(agent, "today", lambda: NOV_24)
    monkeypatch.setattr(agent, "invoice_data_dates", lambda: (datetime.date(2024, 4, 2), DATA_END))
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(agent, "forecast_levels", lambda: LEVELS)
    return mysql


def test_the_demo_question_is_sent_back_and_answered_from_the_coolant_pump_products(monkeypatch, ml_chat, user,
                                                                                   steps):
    ml_chat.results = [GROUP_ROWS_6]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{TOTAL_SQL}\n```", 3000), (f"```sql\n{GROUP_SQL}\n```", 3100),
                                     (GROUP_ANSWER, 800)])

    result = agent.ask(SIX_MONTHS, user, mode="ml")

    assert steps == DATA_START + ["write_sql", "check_sql", "retry", "write_sql", "check_sql", "run_sql", "explain"]
    assert len(ml_chat.calls) == 1 and "dim_products" in ml_chat.calls[0]            # the TOTAL query never ran
    _first, retry, _answer = (" ".join(message["content"] for message in call) for call in fake.calls)
    assert PART_PROBLEM in retry
    assert result.status == "ok" and result.rows == GROUP_ROWS_6["rows"] and result.answer == GROUP_ANSWER


def test_a_question_without_a_forecast_is_answered_with_actual_units(monkeypatch, ml_chat, user, steps):
    ml_chat.results = [ACTUAL_ROWS]
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{CUSTOMER_SQL}\n```", 3000), (f"```sql\n{ACTUAL_SQL}\n```", 3100),
                                     (HONEST_ANSWER, 800)])

    result = agent.ask(EACH_CUSTOMER, user, mode="ml")

    assert steps == DATA_START + ["write_sql", "check_sql", "retry", "write_sql", "check_sql", "run_sql", "explain"]
    assert len(ml_chat.calls) == 1 and "fact_invoice_lines" in ml_chat.calls[0]      # the customer query never ran
    first, retry, answer = (" ".join(message["content"] for message in call) for call in fake.calls)
    assert SCOPE_NOTE in first and SCOPE_NOTE in retry                                # the note, also on the retry
    assert SCOPE_PROBLEM in retry
    assert "the rows are actual sales - call them actual, never a forecast." in answer
    assert result.status == "ok" and result.rows == ACTUAL_ROWS["rows"] and result.answer == HONEST_ANSWER


# ---------- a ranking ahead: each product's / customer's forecast summed over the months asked ----------

TOP_2 = "what is our next 6 month top 2 products can be sold"
TOP_1_VALUE = "what is the top 1 product by sales value in the next 6 months"
BEST_SELLERS = "which products will be our best sellers next quarter?"
TOP_5_UNITS = "top 5 products by units in the next 3 months"
TOP_CUSTOMERS = "which 5 customers will buy the most in the next quarter?"
# the docs' query (docs/sql_examples.md "What are the top 2 products we will sell in the next 6 months?")
TOP_SQL = """SELECT f.product_code, f.product_description, ROUND(SUM(f.forecast_units), 1) AS forecast_units,
  ROUND(SUM(f.low_units), 1) AS low_units, ROUND(SUM(f.high_units), 1) AS high_units,
  ROUND(SUM(f.forecast_inr), 2) AS forecast_inr, COUNT(*) AS forecast_months, MAX(f.data_to) AS data_to
FROM ml_sales_forecast f WHERE f.level = 'PRODUCT' AND f.horizon_months <= 6
GROUP BY f.product_code, f.product_description ORDER BY forecast_units DESC LIMIT 2"""
TOP_ROWS = {"columns": ["product_code", "product_description", "forecast_units",
                        "low_units", "high_units", "forecast_inr", "forecast_months", "data_to"],
            "rows": [["FG00542", "YTH-PARTS TX-325-3A 2.2kW (415V 50Hz)", Decimal("858.0"),
                      Decimal("747.9"), Decimal("1028.9"), Decimal("32532038.90"), 6, DATA_END],
                     ["FG02256", "Coolant pump PR-550-2C 1.5kW (415V 50Hz)", Decimal("805.9"),
                      Decimal("618.8"), Decimal("902.2"), Decimal("5218923.60"), 6, DATA_END]],
            "truncated": False}
TOP_ANSWER = ("ML forecast for Nov 2026 to Apr 2027: YTH-PARTS TX-325-3A 2.2kW (FG00542) about 858 units (range "
              "747.9 - 1,028.9) and Coolant pump PR-550-2C 1.5kW (FG02256) about 805.9 units (range 618.8 - 902.2), "
              "based on data up to 31-Oct-2026.")


@pytest.mark.parametrize("question", [TOP_2, TOP_1_VALUE, BEST_SELLERS, TOP_5_UNITS,
                                      "which products will sell the most next month"])
def test_a_ranking_of_products_ahead_is_found(question):
    assert agent.products_ranked_ahead(question, LEVELS) is True
    assert agent.customers_ranked_ahead(question, LEVELS) is False


@pytest.mark.parametrize("question", [
    SIX_MONTHS,                                                   # units of a category
    "top 5 coolant pumps in the next 6 months",                   # a product group
    "which product category will sell the most next quarter",
    TOTAL_QUESTION, "top products in the last 6 months",          # the total, the past
    "top customers next quarter", "least selling products in the next 3 months",
    OWN_PRODUCT,                                                  # a named product
])
def test_other_questions_are_no_ranking_of_products_ahead(question):
    assert agent.products_ranked_ahead(question, LEVELS) is False


@pytest.mark.parametrize("question, ranked", [
    (TOP_CUSTOMERS, True), ("top customers next quarter", True), ("my top customer next month", True),
    ("top customers in the last 6 months", False), ("how many units will our top customers buy next month", False),
    ("top products next quarter", False), ("least buying customers next quarter", False),
])
def test_a_ranking_of_customers_ahead(question, ranked):
    assert agent.customers_ranked_ahead(question, LEVELS) is ranked


def test_no_forecast_level_no_ranking():
    assert agent.products_ranked_ahead(TOP_2, {**LEVELS, "PRODUCT": []}) is False
    assert agent.customers_ranked_ahead(TOP_CUSTOMERS, {**LEVELS, "CUSTOMER": []}) is False


@pytest.mark.parametrize("question, line", [
    (TOP_2, "- top 2 products ahead: ml_sales_forecast level = 'PRODUCT', each product's forecast summed over Nov 2026 "
            "to Apr 2027 (units: SUM(forecast_units), SUM(low_units), SUM(high_units), and SUM(forecast_inr)), GROUP BY "
            "product_code, product_description, ORDER BY the summed forecast DESC LIMIT 2; labelled ML forecast, "
            "naming those months."),
    (TOP_1_VALUE, "- top 1 product ahead: ml_sales_forecast level = 'PRODUCT', each product's forecast summed over Nov "
                  "2026 to Apr 2027 (INR: SUM(forecast_inr), SUM(low_inr), SUM(high_inr)), GROUP BY product_code, "
                  "product_description, ORDER BY the summed forecast DESC LIMIT 1; labelled ML forecast, naming those "
                  "months."),
    (TOP_5_UNITS, "- top 5 products ahead: ml_sales_forecast level = 'PRODUCT', each product's forecast summed over Nov "
                  "2026 to Jan 2027 (units: SUM(forecast_units), SUM(low_units), SUM(high_units), and "
                  "SUM(forecast_inr)), GROUP BY product_code, product_description, ORDER BY the summed forecast DESC "
                  "LIMIT 5; labelled ML forecast, naming those months."),
    (TOP_CUSTOMERS, "- top customers ahead: ml_sales_forecast level = 'CUSTOMER', each customer's forecast summed over "
                    "Nov 2026 to Jan 2027 (INR: SUM(forecast_inr), SUM(low_inr), SUM(high_inr)), GROUP BY customer_id, "
                    "customer_name, ORDER BY the summed forecast DESC; labelled ML forecast, naming those months."),
    ("top 3 products for the next year", "- top 3 products ahead: ml_sales_forecast level = 'PRODUCT', each product's "
                                         "forecast summed over Nov 2026 to Apr 2027 (units: SUM(forecast_units), "
                                         "SUM(low_units), SUM(high_units), and SUM(forecast_inr)), GROUP BY "
                                         "product_code, product_description, ORDER BY the summed forecast DESC LIMIT 3; "
                                         "labelled ML forecast, naming those months - it covers only these months, "
                                         "not the 12 asked."),
])
def test_the_ranking_note(question, line):
    assert qn.top_products_line(question, NOV_05, ends(DATA_END)) == line


def test_the_ranking_query_is_let_through():
    for question in (TOP_2, TOP_5_UNITS, BEST_SELLERS):
        assert agent.forecast_level_problem(question, sql_of(TOP_SQL), LEVELS)[0] == ""
        assert agent.forecast_sum_problem(question, sql_of(TOP_SQL)) is False


def test_the_top_products_question_runs_once(monkeypatch, ml_chat, user, steps):
    ml_chat.results = [TOP_ROWS]
    monkeypatch.setattr(agent, "today", lambda: NOV_05)
    fake = use_fake_ai(monkeypatch, [(f"```sql\n{TOP_SQL}\n```", 3000), (TOP_ANSWER, 800)])

    result = agent.ask(TOP_2, user, mode="ml")

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "explain"]          # never sent back
    request, answer = (" ".join(message["content"] for message in call) for call in fake.calls)
    assert "- top 2 products ahead: ml_sales_forecast level = 'PRODUCT'" in request
    assert "No forecast of" not in request
    assert "- give each product's ML forecast in units summed over Nov 2026 to Apr 2027 with its range" in answer
    assert result.status == "ok" and result.answer == TOP_ANSWER
