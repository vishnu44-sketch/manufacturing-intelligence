"""23-Nov-2026 (local model): "which items ran out of stock in October 2026?" - a question about the PAST - was answered
from ml_stock_runout (the ML estimate of when items WILL run out: "shortest days left") instead of the stock report of
31-Oct-2026, in which no item had stock 0 or less.

25-Nov: ml_stock_runout is replaced by the raw-material reorder plan (ml_reorder_plan, ml_material_forecast of
ml/reorder_plan.py) - the same trap: an ML estimate of the future, counted from the stock report of 31-Oct-2026.

Now (portal/question_notes.py):
- the stock note of the SQL request also tells a past / present stock-out question ("ran out", "out of stock",
  "zero stock", "had no stock" in a past month / on a date, or now) which stock report(s) to read - their dates come
  from the data (fact_stock_ledger.report_date), the period from the question and today - with cumulative_qty <= 0 of
  the 'Closing balance' rows, and never the ML reorder plan;
- lc/graph.py check_sql sends such a question's SQL back once when it reads ml_reorder_plan / ml_material_forecast
  (stock_out_problem).
A future question ("will run out", "days left", "run-out date"), one that asks both, the stock held and the stock
movements are never touched. Nothing is fixed: the tests use their own report dates and two "today"s.

No test calls the AI (Groq or the local model) or MySQL: the AI is test_agent's FakeAI, MySQL its FakeMySQL.
Run with:  python -m pytest -q portal/tests/test_stock_checks.py
"""
from datetime import date

import pytest

from portal import question_notes as qn
from portal.rag import agent, warehouse
from portal.tests.test_agent import TABLES, mysql, use_fake_ai  # noqa: F401

NOV_23 = date(2026, 11, 23)
MAR_10 = date(2027, 3, 10)
REPORTS = [date(2024, 9, 30), date(2025, 9, 30), date(2025, 12, 31), date(2026, 9, 30), date(2026, 10, 31)]


def reports():
    return list(REPORTS)


def never():
    raise AssertionError("the stock report dates were read for a question that needs none")


@pytest.fixture(autouse=True)
def fresh_cache():
    qn.clear_cache()
    yield
    qn.clear_cache()


# ---------- which questions are a past / present stock-out ----------

@pytest.mark.parametrize("question", [
    "which items ran out of stock in October 2026?",
    "did any finished goods have zero stock at the end of September 2026?",
    "what is out of stock right now?",
    "Which products had no stock on 30-Sep-2026?",
    "how many stock-outs did we have in 2025?",
    "list items with negative stock",
    "which items have run out already?",
    "items out of stock last month",
])
def test_a_past_or_present_stock_out_is_seen(question):
    assert qn.past_stock_out(question)


@pytest.mark.parametrize("question", [
    "Which items will run out of stock soon?",                  # the future: ML (the ML help)
    "items running out of stock",
    "how many days of stock are left for FG00966?",
    "when will we run out of coolant pumps?",
    "what is the run-out date of FG00542?",
    "which items are likely to be out of stock next month?",
    "which items ran out in October 2026 and which will run out next month?",   # asks both
    "What is our current stock value?",                         # the stock held
    "Which products have the most stock right now?",
    "Which items had no stock movement in October 2026?",       # stock movements
    "How much stock went out of the warehouse as COGS in October 2026?",
    "we ran out of time on the Oct 2026 report",
    "top customers in Japan",
])
def test_future_stock_held_and_movement_questions_are_not_a_stock_out(question):
    assert not qn.past_stock_out(question)


# ---------- the note: the stock report(s) of the period, from the data ----------

def stock_note(question, today=NOV_23, dates=reports, ml_question_rule=False):
    lines = qn.sql_notes(question, today, lambda: date(2026, 10, 31), ml_question_rule=ml_question_rule,
                         report_dates=dates)
    found = [line for line in lines if "SELECT sl.report_date" in line]
    return found[0] if found else ""


def test_the_original_question_gets_the_report_of_its_month_and_never_the_runout_table():
    note = stock_note("which items ran out of stock in October 2026?", ml_question_rule=True)
    assert note.startswith("- stock numbers come from a stock report")      # the existing stock note, extended
    assert "Out of stock in Oct 2026 = what already happened" in note
    assert "the stock report of that period, 31-Oct-2026: report_date IN ('2026-10-31')" in note
    assert "'Closing balance' rows" in note and "cumulative_qty <= 0" in note
    assert "One row per report, also when no item is out" in note
    assert "says plainly when no item was out of stock" in note
    assert "Never ml_reorder_plan / ml_material_forecast (ML estimates of the future)" in note
    assert "never ML_QUESTION" in note                     # with the ML_QUESTION rule: past data is answered with SQL
    assert "never ML_QUESTION" not in stock_note("which items ran out of stock in October 2026?")   # the ML help


@pytest.mark.parametrize("question, today, reports_named", [
    ("did any finished goods have zero stock at the end of September 2026?", NOV_23,
     "of that period, 30-Sep-2026: report_date IN ('2026-09-30')"),
    ("what is out of stock right now?", NOV_23, "Out of stock now"),
    ("what is out of stock right now?", NOV_23, "the newest stock report, 31-Oct-2026: report_date IN ('2026-10-31')"),
    ("Which products had no stock on 30-Sep-2026?", NOV_23, "Out of stock on 30-Sep-2026"),
    ("how many stock-outs did we have in 2025?", NOV_23,
     "stock reports of that period, 30-Sep-2025, 31-Dec-2025: report_date IN ('2025-09-30', '2025-12-31')"),
    ("items out of stock last month", NOV_23, "Out of stock in Oct 2026"),        # last month = from today
    ("items out of stock last month", MAR_10, "no stock report is dated in Feb 2027 - say so; the nearest report: "
                                              "31-Oct-2026: report_date IN ('2026-10-31')"),
    ("which items were out of stock in Nov 2025?", NOV_23,
     "no stock report is dated in Nov 2025 - say so; the nearest reports: 30-Sep-2025, 31-Dec-2025"),
])
def test_the_reports_come_from_the_data_and_the_period_asked(question, today, reports_named):
    assert reports_named in stock_note(question, today)


def test_a_new_report_in_the_data_is_used_without_a_code_change():
    newer = lambda: REPORTS + [date(2026, 12, 31)]   # noqa: E731 - a later load
    assert "the newest stock report, 31-Dec-2026" in stock_note("what is out of stock right now?", MAR_10, newer)


def test_without_the_report_dates_the_note_still_says_how():
    note = stock_note("which items ran out of stock in October 2026?", dates=lambda: [])
    assert "the stock report(s) dated in that period (SELECT DISTINCT report_date FROM fact_stock_ledger)" in note
    assert "Never ml_reorder_plan" in note


@pytest.mark.parametrize("question", [
    "Which items will run out of stock soon?",
    "What is our current stock value?",
    "Which items had no stock movement in October 2026?",
    "how much inventory do we hold of FG00542?",
])
def test_other_stock_questions_get_no_stock_out_part_and_read_no_report_dates(question):
    assert "Out of stock" not in stock_note(question, dates=never)


# ---------- the SQL check: the ML reorder plan for a past / present stock-out is sent back ----------

RUNOUT_SQL = ("SELECT r.material_code, r.material_description, r.stock_cover_days, r.runout_date FROM ml_reorder_plan r "
              "WHERE r.runout_date BETWEEN '2026-10-01' AND '2026-10-31' ORDER BY r.stock_cover_days")
FORECAST_SQL = ("SELECT f.material_code, f.forecast_qty FROM ml_material_forecast f WHERE f.forecast_month = 'Nov 2026' "
                "ORDER BY f.forecast_qty DESC")
LEDGER_SQL = ("SELECT sl.report_date, SUM(sl.cumulative_qty <= 0) AS out_of_stock_items, COUNT(*) AS items_in_report "
              "FROM fact_stock_ledger sl JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id "
              "WHERE t.movement_type = 'Closing balance' AND sl.report_date IN ('2026-10-31') GROUP BY sl.report_date")


def test_the_runout_table_for_a_past_stock_out_is_sent_back_with_the_notes_instruction():
    problem = qn.stock_out_problem("which items ran out of stock in October 2026?", RUNOUT_SQL, NOV_23, reports)
    assert problem.startswith("the query reads ml_reorder_plan - an ML estimate of when raw materials WILL run out")
    assert "report_date IN ('2026-10-31')" in problem and "cumulative_qty <= 0" in problem
    assert qn.stock_out_problem("what is out of stock right now?", RUNOUT_SQL, NOV_23, reports)
    assert qn.stock_out_problem("what is out of stock right now?", FORECAST_SQL, NOV_23, reports).startswith(
        "the query reads ml_material_forecast - an ML estimate")


@pytest.mark.parametrize("question, sql", [
    ("which items ran out of stock in October 2026?", LEDGER_SQL),                    # the right table
    ("Which items will run out of stock soon?", RUNOUT_SQL),                          # the future
    ("how many days of stock are left for RM0021?", RUNOUT_SQL),
    ("what is the run-out date of RM0021?", RUNOUT_SQL),
    ("which raw materials should we reorder now?", RUNOUT_SQL),
    ("which items ran out in October 2026 and which will run out next month?", RUNOUT_SQL),   # both
    ("What is our current stock value?", RUNOUT_SQL),                                 # stock held
    ("Which items had no stock movement in October 2026?", RUNOUT_SQL),               # movements
])
def test_the_check_never_flags_the_future_both_or_other_stock_questions(question, sql):
    assert qn.stock_out_problem(question, sql, NOV_23, never) == ""


@pytest.mark.django_db
def test_the_ask_flow_sends_the_runout_sql_back_once_and_runs_the_ledger_sql(monkeypatch, mysql, user):  # noqa: F811
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | {
        "fact_stock_ledger", "dim_stock_movement_types", "dim_products", "ml_reorder_plan"})
    monkeypatch.setattr(qn, "stock_report_dates", reports)
    monkeypatch.setattr(agent, "today", lambda: NOV_23)
    mysql.results = [{"columns": ["report_date", "out_of_stock_items", "items_in_report"],
                      "rows": [[date(2026, 10, 31), 0, 1613]], "truncated": False}]
    fake = use_fake_ai(monkeypatch, [f"```sql\n{RUNOUT_SQL}\n```", f"```sql\n{LEDGER_SQL}\n```",
                                     "No item was out of stock in the stock report of 31-Oct-2026."])

    result = agent.ask("which items ran out of stock in October 2026?", user)

    assert result.status == "ok" and result.tries == 2 and len(mysql.calls) == 1
    assert "fact_stock_ledger" in mysql.calls[0] and "ml_reorder_plan" not in mysql.calls[0]
    first_request = " ".join(message["content"] for message in fake.calls[0])
    assert "Out of stock in Oct 2026 = what already happened" in first_request          # the note
    retry_message = fake.calls[1][-1]["content"]
    assert "the query reads ml_reorder_plan - an ML estimate of when raw materials WILL run out" in retry_message
    assert "report_date IN ('2026-10-31')" in retry_message


@pytest.mark.django_db
def test_the_ask_flow_leaves_a_future_runout_question_alone(monkeypatch, mysql, user):  # noqa: F811
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | {"ml_reorder_plan"})
    monkeypatch.setattr(qn, "stock_report_dates", never)
    monkeypatch.setattr(agent, "today", lambda: NOV_23)
    mysql.results = [{"columns": ["material_code", "stock_cover_days"], "rows": [["RM0021", 6.7]], "truncated": False}]
    use_fake_ai(monkeypatch, ["```sql\nSELECT r.material_code, r.stock_cover_days FROM ml_reorder_plan r "
                              "ORDER BY r.priority_rank, r.stock_cover_days LIMIT 10\n```", "RM0021 runs out first."])

    result = agent.ask("which items will run out of stock soon?", user)

    assert result.tries == 1 and len(mysql.calls) == 1 and "ml_reorder_plan" in mysql.calls[0]


# ---------- 25-Nov: the reorder plan's own note and the range check of the material forecast ----------

@pytest.mark.parametrize("question", [
    "Which items will run out of stock soon?",
    "which raw materials should we reorder now?",
    "how many days of stock are left for RM0021?",
    "what is the safety stock of RM0021?",
    "how much raw material will we use next month?",
    "raw material consumption forecast for the next 3 months",
])
def test_a_reorder_question_gets_the_raw_material_plan_line(question):
    line = qn.reorder_line(question)
    assert line.startswith("- the ML reorder plan is of RAW MATERIALS only: ml_reorder_plan")
    assert "its dates count from that stock report, not today" in line and "the order is late" in line
    assert "It has no finished goods" not in line
    assert any(note == line for note in qn.sql_notes(question, NOV_23, lambda: date(2026, 10, 31), report_dates=never))


def test_finished_goods_running_out_are_told_there_is_no_estimate():
    line = qn.reorder_line("which finished goods will run out of stock next month?")
    assert "It has no finished goods: for finished goods say no run-out estimate exists" in line
    assert "fact_stock_ledger" in line


@pytest.mark.parametrize("question", [
    "which items ran out of stock in October 2026?",              # the past: the stock report
    "What is our current stock value?", "top customers in Japan", "sales forecast for next month",
])
def test_other_questions_get_no_reorder_line(question):
    assert qn.reorder_line(question) == ""


def test_a_request_with_the_ml_question_rule_gets_no_reorder_line():

    """A request with the ML_QUESTION rule (agent.ML_QUESTION_NOTE) gets no line that answers an ML question without
    the ML help (09-Dec: the AI replies ML_QUESTION and the question is asked again with the ML help, which gets it)."""
    lines = qn.sql_notes("which raw materials should we reorder now?", NOV_23, lambda: date(2026, 10, 31),
                         ml_question_rule=True, report_dates=never)
    assert not any("ML reorder plan" in line for line in lines)


@pytest.mark.parametrize("sql, wanted", [
    ("SELECT SUM(f.forecast_qty), SUM(f.low_qty), SUM(f.high_qty) FROM ml_material_forecast f "
     "WHERE f.forecast_month = 'Nov 2026'", "low_qty"),
    ("SELECT f.material_type, SUM(f.high_qty) FROM ml_material_forecast f GROUP BY f.material_type", "high_qty"),
    ("SELECT f.material_code, SUM(f.forecast_qty), SUM(f.low_qty) FROM ml_material_forecast f "
     "GROUP BY f.material_code", ""),                                               # one row per material
    ("SELECT SUM(low_qty), SUM(high_qty) FROM ml_material_forecast WHERE material_code = 'RM0021'", ""),   # one
    ("SELECT SUM(forecast_qty) AS forecast_qty FROM ml_material_forecast", ""),     # the total: fine
    ("SELECT SUM(low_inr) FROM ml_sales_forecast WHERE level = 'PRODUCT'", ""),     # another table
])
def test_the_material_range_added_up_over_materials_is_found(sql, wanted):
    assert agent.material_range_sums(sql) == wanted


@pytest.mark.django_db
def test_the_ask_flow_sends_a_summed_material_range_back(monkeypatch, mysql, user):  # noqa: F811
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | {"ml_material_forecast"})
    monkeypatch.setattr(agent, "material_forecast_note", lambda sql: "")
    summed = ("SELECT SUM(f.forecast_qty) AS forecast_qty, SUM(f.low_qty) AS low_qty, SUM(f.high_qty) AS high_qty "
              "FROM ml_material_forecast f WHERE f.forecast_month = 'Nov 2026'")
    total = "SELECT SUM(f.forecast_qty) AS forecast_qty FROM ml_material_forecast f WHERE f.forecast_month = 'Nov 2026'"
    mysql.results = [{"columns": ["forecast_qty"], "rows": [[7210.4]], "truncated": False}]
    fake = use_fake_ai(monkeypatch, [f"```sql\n{summed}\n```", f"```sql\n{total}\n```",
                                     "About 7,210 units of raw materials are forecast to be used in Nov 2026."])

    result = agent.ask("how much raw material will we use in Nov 2026?", user)


    assert result.status == "ok" and result.tries == 2 and len(mysql.calls) == 1      # the summed range never ran
    assert "forecast_qty" in mysql.calls[0] and "low_qty" not in mysql.calls[0]
    assert "the query adds up low_qty over many raw materials" in fake.calls[1][-1]["content"]
