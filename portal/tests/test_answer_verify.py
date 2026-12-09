"""Our own check of a data answer's TEXT against the rows and the facts (portal/answer_verify.py, agent.explain).

18-Nov: "What is the sales forecast for August 2027?" got "there was no sales forecast for August 2027" - the SQL read
only the PRODUCT level (0 rows), while ml_sales_forecast has the TOTAL forecast for Aug 2027 (about 53.7 Cr).
Now the answer is checked once by our code (no AI call): a "no data / no forecast" claim that the rows or the
forecast table disprove, or a big amount that is in neither the rows nor the facts, sends the answer back to the
AI ONCE with the exact correction; the rewritten answer is kept even when it is still wrong (never a loop).
The answers that are right (the 18-Nov chat: forecasts in Cr, risk lists, run-out, groups) are never sent
back. General, documents, memory and answer-check replies are never checked.

The AI is the fake one of test_agent.py (FakeAI behind LangChain); MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_answer_verify.py
"""
import datetime
from decimal import Decimal

import pytest

from portal import answer_verify
from portal.rag import agent, warehouse
from portal.tests.test_agent import (DOC_ANSWER, DOC_QUESTION, PDF_HITS, mysql, use_fake_ai,  # noqa: F401
                                     use_pdf_hits)
from portal.tests.test_forecast_checks import PER_MONTH_SQL, sales_month
from portal.tests.test_ml_questions import ALLOWED
from portal.tests.test_stream import fake_ai, kinds, signed_in, stream  # noqa: F401

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

DATA_TO = datetime.date(2026, 10, 31)
QUESTION = "What is the sales forecast for August 2027?"
# the 2027 forecast rows of the run of 18-Nov-2026 (the forecast went 12 sales months ahead then: Jan to Oct 2027 are in
# 2027) - these checks work on any rows; since 24-Nov the forecast goes 6 months ahead (test_forecast_checks.py)
YEAR_ROWS = {"columns": ["sales_month", "period_start", "period_end", "forecast_inr", "low_inr", "high_inr",
                         "mape_pct", "data_to", "forecast_months_in_period"],
             "rows": [[*sales_month(2027, m), Decimal(f), Decimal(lo), Decimal(hi), Decimal("4.16"), DATA_TO, 10]
                      for m, f, lo, hi in [
                          (1, "546371110.54", "501753327.90", "590988893.18"),
                          (2, "539681152.25", "491937063.04", "587425241.46"),
                          (3, "628187472.03", "568338552.25", "688036391.81"),
                          (4, "575648914.60", "516888079.58", "634409749.63"),
                          (5, "546336541.32", "486849928.45", "605823154.19"),
                          (6, "563422243.17", "498241108.06", "628603378.27"),
                          (7, "499992489.90", "438746875.50", "561238104.30"),
                          (8, "537112731.17", "467665000.80", "606560461.54"),
                          (9, "562931379.32", "486314499.20", "639548259.44"),
                          (10, "583165655.29", "499826279.52", "666505031.06")]],
             "truncated": False}
# the SQL of 18-Nov (question 167): only the PRODUCT level - no row for Aug 2027
PRODUCT_SQL = """```sql
SELECT f.product_code, f.product_description, f.sales_month, f.period_start, f.period_end, f.forecast_inr,
  f.low_inr, f.high_inr, f.mape_pct, f.data_to
FROM ml_sales_forecast AS f
WHERE f.level = 'PRODUCT' AND f.sales_month = 'Aug 2027'
ORDER BY f.forecast_inr DESC
LIMIT 500
```"""
NO_ROWS = {"columns": ["product_code", "product_description", "sales_month", "period_start", "period_end",
                       "forecast_inr", "low_inr", "high_inr", "mape_pct", "data_to"], "rows": [], "truncated": False}
# the 18-Nov answer, word for word
NO_FORECAST_ANSWER = ("In sales month Aug 2027 (21-Jul-2027 to 20-Aug-2027), there was no sales forecast for "
                      "August 2027.")
FIXED_ANSWER = ("There is no product forecast for Aug 2027 (products are forecast only Nov 2026 to Jan 2027), but the "
                "total sales forecast for sales month Aug 2027 is about INR 53.7 Cr, likely between 46.8 Cr and "
                "60.7 Cr.")


def forecast_table():
    """What answer_verify.FORECAST_SQL reads from ml_sales_forecast (18-Nov, laptop): TOTAL Nov 2026 - Oct 2027,
    PRODUCT Nov 2026 - Jan 2027 (the products added up)."""
    total = [["TOTAL", *sales_month(2026, 11)[:2], Decimal("534887655.19"), Decimal("498487638.37"),
              Decimal("571287672.01")],
             ["TOTAL", *sales_month(2026, 12)[:2], Decimal("520192526.92"), Decimal("481252539.80"),
              Decimal("559132514.04")]]
    total += [["TOTAL", row[0], row[1], row[3], row[4], row[5]] for row in YEAR_ROWS["rows"]]
    products = [["PRODUCT", *sales_month(y, m)[:2], Decimal("91234567.00"), Decimal("80000000.00"),
                 Decimal("99000000.00")] for y, m in ((2026, 11), (2026, 12), (2027, 1))]
    return {"columns": ["level", "sales_month", "period_start", "forecast_inr", "low_inr", "high_inr"],
            "rows": total + products, "truncated": False}


@pytest.fixture
def ml(monkeypatch, mysql):  # noqa: F811
    """The fake MySQL with the ml_ tables allowed."""
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    return mysql


def result_of(sql, data, text="what will our sales be", understood=""):
    return agent.AskResult(text=text, status="ok", sql=sql, columns=data["columns"], rows=data["rows"],
                           truncated=data.get("truncated", False), understood_as=understood)


def last_message(call):
    return call[-1]["content"]


# ---------- check 1: the 18-Nov "no forecast for Aug 2027" ----------

def test_the_18_nov_no_forecast_answer_is_rewritten_once_with_the_total_forecast(monkeypatch, ml, user):
    ml.results = [NO_ROWS, forecast_table()]
    fake = use_fake_ai(monkeypatch, [(PRODUCT_SQL, 3000), (NO_FORECAST_ANSWER, 700), (FIXED_ANSWER, 900)])

    result = agent.ask(QUESTION, user)

    assert result.status == "ok" and result.answer == FIXED_ANSWER
    assert len(fake.calls) == 3                                    # SQL, answer, ONE rewrite
    rewrite = fake.calls[2]
    # the rewrite is the same answer request + the first answer + the exact correction
    assert rewrite[0]["content"] == agent.EXPLAIN_SYSTEM_PROMPT
    assert "The app already shows the chart or the table right below your answer" in rewrite[0]["content"]
    assert rewrite[1]["content"] == fake.calls[1][1]["content"]
    assert rewrite[2] == {"role": "assistant", "content": NO_FORECAST_ANSWER}
    correction = last_message(rewrite)
    assert rewrite[3]["role"] == "user"
    assert correction.startswith('Your answer says "there was no sales forecast for August 2027", but the forecast '
                                 "table ml_sales_forecast has the total sales forecast")
    assert "TOTAL Aug 2027 forecast 537,112,731.17 (about 53.7 Cr)" in correction
    assert "range 467,665,000.80 (about 46.8 Cr) to 606,560,461.54 (about 60.7 Cr)" in correction
    assert "Products are forecast only for Nov 2026 to Jan 2027." in correction
    assert correction.endswith("Rewrite the whole answer using only the rows and the facts and the numbers in this "
                               "message - in the same plain style.")
    # counted: both answer calls' tokens, the rewrite's time as its own step
    assert result.sql_tokens == 3000 and result.answer_tokens == 700 + 900
    assert "answer_fix" in result.step_secs
    assert "Rewrite the answer to match the data (AI)" in [step["label"] for step in result.time_steps]
    assert result.question.answer == FIXED_ANSWER and result.question.answer_tokens == 1600


def test_a_product_only_claim_on_a_question_without_products_also_gets_the_total(ml):
    """18-Nov (question 168): "no sales forecast records for products in Sep 2027" - right about the products, but the
    question asked for the sales forecast, and the TOTAL for Sep 2027 is there."""
    ml.results = [forecast_table()]
    result = result_of(PRODUCT_SQL.strip("`").replace("sql\n", ""), NO_ROWS, "can you give it for sep 2027",
                       "What is the sales forecast for September 2027?")
    answer = "There were no sales forecast records for products in sales month Sep 2027 (21-Aug-2027 to 20-Sep-2027)."

    correction, facts = answer_verify.problems(result, answer)

    assert "TOTAL Sep 2027 forecast 562,931,379.32 (about 56.3 Cr)" in correction and "562931379.32" in facts


def test_a_product_question_without_a_product_forecast_that_month_is_not_flagged(ml):
    result = result_of(PRODUCT_SQL, NO_ROWS, "forecast of each product for Aug 2027")
    answer = "There is no product forecast for Aug 2027 - products are forecast for Nov 2026 to Jan 2027."
    ml.results = [forecast_table()]

    assert answer_verify.problems(result, answer) == ("", "")


def test_the_rewrite_that_gives_the_total_passes_the_check_of_the_second_answer(ml):
    """The rewrite's "no product forecast for Aug 2027 ... the total is about 53.7 Cr" is right: its amounts are the
    correction's (agent.explain checks the second answer with them)."""
    ml.results = [forecast_table(), forecast_table()]
    result = result_of(PRODUCT_SQL, NO_ROWS, QUESTION)
    correction, facts = answer_verify.problems(result, NO_FORECAST_ANSWER)

    assert answer_verify.problems(result, FIXED_ANSWER, "", facts, correction) == ("", "")
    # the same amounts in a FIRST answer (no rows, no correction yet) would be invented
    assert "not in the rows or the facts: 53.7 Cr, 46.8 Cr, 60.7 Cr" in answer_verify.problems(result, FIXED_ANSWER)[0]


def test_a_no_data_claim_about_a_month_in_the_rows_is_flagged_with_the_row():
    result = result_of(PER_MONTH_SQL, YEAR_ROWS, "what is my 2027 total sales")
    answer = "Jan 2027 is about INR 54.6 Cr. There is no forecast for Aug 2027."

    correction, _facts = answer_verify.problems(result, answer)

    assert correction.startswith('Your answer says "There is no forecast for Aug 2027", but the rows show: '
                                 "sales_month Aug 2027, period_start 21-Jul-2027, period_end 20-Aug-2027, "
                                 "forecast_inr 537,112,731.17 (about 53.7 Cr)")


def test_a_query_with_rows_told_as_no_data_is_flagged():
    result = result_of(PER_MONTH_SQL, YEAR_ROWS)

    correction, _facts = answer_verify.problems(result, "The query returned no data for 2027.")

    assert "but the query returned 10 row(s) with data" in correction


@pytest.mark.parametrize("answer", [
    # months that are really not forecast, the actual sales of a forecast month, a month with no row
    "Sales months Jan 2027 to Oct 2027 are forecast; Nov and Dec 2027 are not forecast and have no actual sales yet.",
    "There is no forecast beyond Oct 2027.",
    "Actual sales for Aug 2027 are not available yet.",
    "Only Jan 2027 to Oct 2027 are forecast; no other month is forecast.",
    "There is no forecast for Nov 2027.",
])
def test_true_no_data_sentences_are_not_flagged(answer):
    assert answer_verify.problems(result_of(PER_MONTH_SQL, YEAR_ROWS), answer) == ("", "")


def test_a_name_without_a_row_in_that_month_is_not_flagged():
    """"Meridian had no sales in Sep 2026" while other customers did - that claim can be right."""
    data = {"columns": ["customer_name", "sales_month", "net_sales_inr"],
            "rows": [["Aurora Fluid Power Limited", "Aug 2026", Decimal("1730000.00")],
                     ["Meridian Hydraulics Limited", "Aug 2026", Decimal("747750.00")],
                     ["Aurora Fluid Power Limited", "Sep 2026", Decimal("1500000.00")]]}
    answer = ("Aurora Fluid Power Limited had INR 1,730,000.00 in Aug 2026 and INR 1,500,000.00 in Sep 2026, while "
              "Meridian Hydraulics Limited had no sales in Sep 2026.")

    assert answer_verify.problems(result_of("SELECT 1", data), answer) == ("", "")


# ---------- check 2: amounts ----------

FORECAST_IN_CR = ("Based on data up to 31-Oct-2026, sales months Jan 2027 to Oct 2027 of 2027 are forecast: Jan 2027 "
                  "about INR 54.6 Cr (range INR 50.2 Cr - 59.1 Cr), Feb 2027 about INR 53.97 Cr, Mar 2027 about INR "
                  "62.8 Cr (range 56.8 - 68.8 Cr, the highest), Jul 2027 about INR 50.0 Cr (the lowest) and Aug 2027 "
                  "INR 537,112,731.17 (about 53.7 Cr). Together the ten months come to about INR 558.3 Cr; Jan to Mar "
                  "2027 add up to about 171.4 Cr. Mar 2027 is about 12.8 Cr more than Jul 2027. The model's average "
                  "error is 4.16 %; Nov and Dec 2027 are not forecast.")


def test_a_correct_forecast_answer_in_crore_is_not_flagged():
    assert answer_verify.problems(result_of(PER_MONTH_SQL, YEAR_ROWS), FORECAST_IN_CR) == ("", "")


def test_an_invented_amount_is_flagged():
    answer = FORECAST_IN_CR.replace("Aug 2027 INR 537,112,731.17 (about 53.7 Cr)", "Aug 2027 about INR 75.0 Cr")

    correction, _facts = answer_verify.problems(result_of(PER_MONTH_SQL, YEAR_ROWS), answer)

    assert correction.startswith("This amount in your answer is not in the rows or the facts: 75.0 Cr. Give only "
                                 "amounts from the rows and the facts")
    assert "Rewrite the whole answer using only the rows and the facts - in the same plain style." in correction


RISK = {"columns": ["customer_name", "risk_score", "risk_level", "reason", "last_invoice_date",
                    "days_since_last_invoice", "sales_last_3m_inr", "sales_prev_3m_inr", "change_pct",
                    "lifetime_sales_inr", "data_to"],
        "rows": [["Aurora Fluid Power Limited", Decimal("100.00"), "High",
                  "No sales in the last 3 months (normally about INR 15,280,637 per 3 months); no invoice for 106 days "
                  "(usually every 7 days); 0 orders in the last 3 months (normally about 26)",
                  datetime.date(2026, 7, 17), 106, Decimal("0.00"), Decimal("4876303.50"), Decimal("-100.00"),
                  Decimal("119592664.50"), DATA_TO],
                 ["Sunrise Fluid Power Pvt Ltd", Decimal("100.00"), "High",
                  "No sales in the last 3 months (normally about INR 6,776,191 per 3 months); no invoice for 220 days "
                  "(usually every 7 days); 0 orders in the last 3 months (normally about 15)",
                  datetime.date(2026, 3, 25), 220, Decimal("0.00"), Decimal("0.00"), None, Decimal("45951561.50"),
                  DATA_TO],
                 ["Crescent Fluid Power LLP", Decimal("100.00"), "High", "No sales in the last 3 months",
                  datetime.date(2026, 4, 2), 212, Decimal("0.00"), Decimal("-10044.00"), Decimal("-100.00"),
                  Decimal("2450000.00"), DATA_TO]]}
RISK_SQL = "SELECT r.customer_name, r.risk_score FROM ml_customer_risk r ORDER BY r.risk_score DESC LIMIT 20"
RISK_TOTALS = ("Customer risk totals (worked out by the app): 118 High, 107 Medium, 633 Low - 858 customers scored; "
               "data up to 31-Oct-2026.")
RISK_ANSWER = ("Based on data up to 31-Oct-2026, there are 118 high-risk customers who might stop buying. Aurora "
               "Fluid Power Limited has had no sales for 106 days (normally about INR 15,280,637 per quarter) and "
               "Sunrise Fluid Power Pvt Ltd for 220 days (normally about INR 6,776,191 per quarter). The highest "
               "sales in the previous three months were INR 4,876,303.50 for Aurora Fluid Power Limited and the "
               "lowest a negative INR 10,044.00 for Crescent Fluid Power LLP; Aurora's lifetime sales are about "
               "INR 11.96 Cr.")
# 25-Nov (run 7): the raw-material reorder plan (ml_reorder_plan) in place of the removed stock run-out
RUNOUT = {"columns": ["material_code", "material_description", "risk_priority", "report_date", "stock_position",
                      "avg_daily_demand", "stock_cover_days", "runout_date", "order_by_date", "reorder_qty",
                      "reorder_value", "materials_to_reorder"],
          "rows": [["RM0021", "Cast iron housing blank 21", "High", DATA_TO, Decimal("94.000"), Decimal("7.9700"),
                    Decimal("11.8"), datetime.date(2026, 11, 11), datetime.date(2026, 10, 12), Decimal("415.000"),
                    Decimal("1037500.00"), Decimal("98")],
                   ["RM0388", "Cast iron housing blank 388", "High", DATA_TO, Decimal("120.000"), Decimal("8.1200"),
                    Decimal("14.8"), datetime.date(2026, 11, 14), datetime.date(2026, 10, 15), Decimal("380.000"),
                    Decimal("950000.00"), Decimal("98")]]}
RUNOUT_SQL = ("SELECT r.material_code FROM ml_reorder_plan r WHERE r.reorder_qty > 0 "
              "ORDER BY r.priority_rank, r.stock_cover_days")
RUNOUT_ANSWER = ("Based on the stock report of 31-Oct-2026, 98 raw materials need reordering (21,549 units in all) out of the "
                 "465 in the plan. "
                 "The most urgent is Cast iron housing blank 21 (RM0021), High priority: 11.8 days of stock, run-out "
                 "date 11-Nov-2026 - it would have run out already unless new stock arrived, and its order-by date "
                 "12-Oct-2026 is past, so the order is late. Reorder 415 units, about INR 1,037,500.00. No raw "
                 "material is Critical (0).")
RUNOUT_TOTALS = ("Raw-material reorder plan totals (worked out by the app): 0 Critical, 65 High, 33 Medium, 140 Low, "
                 "227 Adequate - 465 raw materials; to reorder: 98 materials, 21,549 units, INR 73,032,750.00; stock "
                 "report and data up to 31-Oct-2026.")
CUSTOMERS = {"columns": ["customer_name", "net_sales_inr"],
             "rows": [["Sakura Pump Japan Co., Ltd.", Decimal("521288475.00")],
                      ["Crescent Tech Industries Limited", Decimal("381505212.00")],
                      ["Lotus Hydraulics Limited", Decimal("193423327.00")]]}
CUSTOMERS_ANSWER = ("The top customer is Sakura Pump Japan Co., Ltd. with INR 52.13 Cr (INR 521,288,475.00), then "
                    "Crescent Tech Industries Limited with about INR 38.2 Cr and Lotus Hydraulics Limited with about "
                    "19.3 crore - together about INR 109.6 Cr; Sakura is about 13.98 Cr ahead of Crescent.")


@pytest.mark.parametrize("sql, data, facts, answer", [
    (RISK_SQL, RISK, RISK_TOTALS, RISK_ANSWER),
    (RUNOUT_SQL, RUNOUT, RUNOUT_TOTALS, RUNOUT_ANSWER),
    ("SELECT cu.customer_name FROM fact_invoice_lines il", CUSTOMERS, "", CUSTOMERS_ANSWER),
], ids=["risk", "run-out", "top-customers"])
def test_real_answers_of_the_18_nov_chat_are_not_flagged(sql, data, facts, answer):
    # questions of the past: actual figures of a FUTURE question must name their period (check 12)
    assert answer_verify.problems(result_of(sql, data, text="Who are our top customers?"), answer, facts) == ("", "")


def test_a_count_of_the_whole_table_needs_the_totals_fact():
    """21,549 units to reorder is the reorder plan's total (the app's fact): without that fact it is an unknown
    amount."""
    correction, _facts = answer_verify.problems(result_of(RUNOUT_SQL, RUNOUT), RUNOUT_ANSWER)

    assert "not in the rows or the facts: 21,549." in correction


# ---------- check 3: a *_pct column taken x 100 again (19-Nov) ----------
# 19-Nov: "Which products are bought together? Can we sell them as a bundle?" got "... appearing in 146 orders
# (support 48.16 %)" - support_pct 0.4816 is ALREADY a percent (146 of 30,317 orders = 0.48 %).
# 25-Nov (run 8): the same for the cross-sell suggestions of the invoices (ml_cross_sell): FG00580 -> FG01116 on 147
# invoices, support_pct 0.4593 (= 0.46 %), confidence_pct 27.32 (= 27.32 %)
PAIRS_SQL = ("SELECT cs.product_code, cs.product_description, cs.suggested_code, cs.suggested_description, "
             "cs.pair_invoices, cs.support_pct, cs.confidence_pct, cs.lift FROM ml_cross_sell cs "
             "WHERE cs.evidence = 'strong' ORDER BY cs.pair_invoices DESC, cs.lift DESC LIMIT 10")
PAIRS = {"columns": ["product_code", "product_description", "suggested_code", "suggested_description",
                     "pair_invoices", "support_pct", "confidence_pct", "lift"],
         "rows": [["FG00542", "YTH-PARTS TX-325-3A 2.2kW (415V 50Hz)", "FG01484", "GCI TX-675-3A 0.4kW (415V 50Hz)",
                   150, Decimal("0.4687"), Decimal("9.83"), Decimal("2.00")],
                  ["FG00580", "Coolant Unit HM-132-3A 0.75kW (415V 50Hz)", "FG01116",
                   "Procon Pump PR-317-3A 7.5kW (415V 50Hz)", 147, Decimal("0.4593"), Decimal("27.32"),
                   Decimal("11.90")]]}
PAIRS_ANSWER = ("The products bought together most often are YTH-PARTS TX-325-3A (FG00542) with GCI TX-675-3A (FG01484), "
                "on 150 invoices (support {support}); of the invoices with FG00542, {confidence} also had FG01484 "
                "(lift 2.00). Coolant Unit HM-132-3A (FG00580) with Procon Pump PR-317-3A (FG01116) follows with 147 "
                "invoices (confidence 27.32 %, lift 11.90).")


def test_the_19_nov_support_taken_x_100_is_flagged():
    answer = PAIRS_ANSWER.format(support="46.87 %", confidence="9.83%")

    correction, facts = answer_verify.problems(result_of(PAIRS_SQL, PAIRS), answer)

    assert correction.startswith("support_pct 0.4687 is already a percent: write 0.47 %, not 46.87 %. Never "
                                 "multiply support_pct by 100.")
    assert "confidence_pct" not in correction and facts == ""   # 9.83 % and 27.32 % are right as they are
    assert "Rewrite the whole answer using only the rows and the facts - in the same plain style." in correction


def test_a_confidence_taken_x_100_is_flagged_too():
    """confidence_pct 9.83 is already 9.83 % - never 983 %."""
    correction, _facts = answer_verify.problems(result_of(PAIRS_SQL, PAIRS),
                                                PAIRS_ANSWER.format(support="0.47 %", confidence="983 %"))

    assert correction.startswith("confidence_pct 9.83 is already a percent: write 9.83 %, not 983 %. Never multiply "
                                 "confidence_pct by 100.")


@pytest.mark.parametrize("support, confidence", [
    ("0.47 %", "9.83 %"),            # the right answer
    ("0.4687%", "9.83%"),
    ("0.47 percent", "9.8 %"),
])
def test_percent_columns_written_as_they_are_are_not_flagged(support, confidence):
    answer = PAIRS_ANSWER.format(support=support, confidence=confidence)
    assert answer_verify.problems(result_of(PAIRS_SQL, PAIRS), answer) == ("", "")


def test_a_percent_x_100_is_not_flagged_when_it_is_a_real_value_of_the_rows_or_the_request():
    """46.87 is a real value of another *_pct cell (or of the request): then "46.87 %" can be right."""
    rows = {"columns": PAIRS["columns"], "rows": PAIRS["rows"] + [["FG00001", "Valve", "FG00002", "Seal", 20,
                                                                    Decimal("0.0625"), Decimal("46.87"), Decimal("3.10")]]}
    answer = PAIRS_ANSWER.format(support="46.87 %", confidence="9.83 %")

    assert answer_verify.problems(result_of(PAIRS_SQL, rows), answer) == ("", "")
    assert answer_verify.problems(result_of(PAIRS_SQL, PAIRS), answer, "rules with a confidence above 46.87 %") == \
        ("", "")


def test_every_wrong_value_of_a_column_is_named_in_one_sentence():
    answer = ("FG00542 with FG01484: support 46.87 %. FG00580 with FG01116: support 45.93 %. "
              "Confidence 9.83 % and 27.32 %.")

    correction, _facts = answer_verify.problems(result_of(PAIRS_SQL, PAIRS), answer)

    assert correction.startswith("support_pct 0.4687 is already a percent: write 0.47 %, not 46.87 %; support_pct "
                                 "0.4593 is already a percent: write 0.46 %, not 45.93 %. Never multiply support_pct "
                                 "by 100.")


def test_a_percent_x_100_of_another_pct_column_is_flagged_too():
    """Generic for any *_pct column, e.g. change_pct -0.5 (a fall of half a percent) told as "-50 %"."""
    data = {"columns": ["customer_name", "change_pct"], "rows": [["Aurora Fluid Power Limited", Decimal("-0.50")]]}

    correction, _facts = answer_verify.problems(result_of("SELECT 1", data), "Aurora's sales fell by 50 %.")

    assert correction.startswith("change_pct -0.5 is already a percent: write -0.50 %, not 50 %.")
    assert answer_verify.problems(result_of("SELECT 1", data), "Aurora's sales fell by 0.5 %.") == ("", "")


def test_percents_without_a_pct_column_are_never_checked():
    data = {"columns": ["customer_name", "share"], "rows": [["Aurora Fluid Power Limited", Decimal("0.4816")]]}
    assert answer_verify.problems(result_of("SELECT 1", data), "Aurora has a 48.16 % share.") == ("", "")


def test_the_corrections_own_wrong_percent_never_makes_a_still_wrong_rewrite_pass():
    """19-Nov gap: the rewrite was checked with the correction as known text, and the correction quotes the wrong
    "48.16 %" - so a rewrite that still wrote 48.16 % passed. The correction now counts only for the amounts."""
    result = result_of(PAIRS_SQL, PAIRS)
    correction, facts = answer_verify.problems(result, PAIRS_ANSWER.format(support="46.87 %", confidence="9.83 %"))
    still_wrong = "FG00542 with FG01484 is the top pair: 150 invoices, support 46.87 %."
    fixed = "FG00542 with FG01484 is the top pair: 150 invoices, support 0.47 %."

    assert "not 46.87 %" in correction
    assert answer_verify.problems(result, still_wrong, "", facts, correction)[0].startswith(
        "support_pct 0.4687 is already a percent: write 0.47 %, not 46.87 %.")
    assert answer_verify.problems(result, fixed, "", facts, correction) == ("", "")


def test_the_rewrite_that_still_multiplies_the_percent_is_logged_and_kept_once(monkeypatch, ml, caplog):
    first = PAIRS_ANSWER.format(support="46.87 %", confidence="9.83 %")
    still_wrong = "FG00542 with FG01484 is the top pair: 150 invoices, support 46.87 %."
    fake = use_fake_ai(monkeypatch, [first, still_wrong])

    answer = agent.explain(result_of(PAIRS_SQL, PAIRS, "Which products are bought together?"))

    assert answer == still_wrong and len(fake.calls) == 2              # one rewrite, never a loop
    assert "the rewritten answer still has a problem (kept) - support_pct 0.4687" in caplog.text


# ---------- check 4: the stock report date (19-Nov) ----------
# 19-Nov: "Which products have the most stock right now?" listed the quantities but never said they are the stock of
# the stock report of 31-Oct-2026 ("right now" = the newest stock report).
STOCK_SQL = ("SELECT sl.report_date, p.product_code, p.product_description, sl.cumulative_qty AS stock_qty "
             "FROM fact_stock_ledger sl JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id "
             "JOIN dim_products p ON p.product_id = sl.product_id WHERE t.movement_type = 'Closing balance' "
             "AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger) ORDER BY sl.cumulative_qty DESC "
             "LIMIT 10")
STOCK = {"columns": ["report_date", "product_code", "product_description", "stock_qty"],
         "rows": [[DATA_TO, "RM0128", "Cast iron housing blank 128", Decimal("800.000")],
                  [DATA_TO, "RM0135", "Cast iron housing blank 135", Decimal("725.000")],
                  [DATA_TO, "CO00070", "Packing tape 70", Decimal("705.000")]]}
STOCK_ANSWER = ("The items with the most stock are Cast iron housing blank 128 (RM0128) with 800 units, Cast iron "
                "housing blank 135 (RM0135) with 725 and Packing tape 70 (CO00070) with 705{date}.")


def test_a_stock_answer_without_the_report_date_is_sent_back():
    correction, facts = answer_verify.problems(result_of(STOCK_SQL, STOCK), STOCK_ANSWER.format(date=""))

    assert correction.startswith("Your answer does not say which stock report the numbers are from: the rows are "
                                 "from the stock report of 31-Oct-2026. Say it, e.g. \"As of the stock report "
                                 "31-Oct-2026, ...\"")
    assert facts == ""


@pytest.mark.parametrize("date", [" (stock report of 31-Oct-2026)", ", as of the stock report 31 October 2026",
                                  " as of October 31, 2026", " in the 2026-10-31 report", " on 31/10/2026"])
def test_a_stock_answer_that_names_the_report_date_is_not_flagged(date):
    assert answer_verify.problems(result_of(STOCK_SQL, STOCK), STOCK_ANSWER.format(date=date)) == ("", "")


def test_the_report_date_check_is_only_for_stock_ledger_rows_with_a_report_date():
    answer = STOCK_ANSWER.format(date="")
    no_date = {"columns": STOCK["columns"][1:], "rows": [row[1:] for row in STOCK["rows"]]}
    assert answer_verify.problems(result_of(STOCK_SQL, no_date), answer) == ("", "")      # no report_date column
    assert answer_verify.problems(result_of("SELECT 1", STOCK), answer) == ("", "")         # not fact_stock_ledger
    assert answer_verify.problems(result_of(STOCK_SQL, {"columns": STOCK["columns"], "rows": []}),
                                  "There is no stock.") == ("", "")                          # no rows


def test_a_stock_answer_is_rewritten_once_with_the_report_date(monkeypatch, ml):
    fixed = "As of the stock report 31-Oct-2026, " + STOCK_ANSWER.format(date="")[0].lower() + \
        STOCK_ANSWER.format(date="")[1:]
    fake = use_fake_ai(monkeypatch, [STOCK_ANSWER.format(date=""), fixed])

    answer = agent.explain(result_of(STOCK_SQL, STOCK, "Which products have the most stock right now?"))

    assert answer == fixed and len(fake.calls) == 2
    assert "the stock report of 31-Oct-2026" in last_message(fake.calls[1])


# ---------- the answer rules and the docs (19-Nov) ----------

def test_the_answer_rules_say_pct_columns_are_percents_and_stock_answers_name_the_report():
    """The answer writer reads EXPLAIN_SYSTEM_PROMPT for every data answer (not only ML ones)."""
    prompt = agent.EXPLAIN_SYSTEM_PROMPT
    assert "Columns ending in _pct are ALREADY percentages" in prompt and "never multiply them by 100" in prompt
    assert "lift is a plain ratio" in prompt
    assert ("Stock rows with a report_date column: ALWAYS say which stock report the numbers are from, e.g. \"As of "
            "the stock report 31-Oct-2026, ...\"") in prompt


# ---------- the flow: once, never a loop; only data answers ----------

def test_a_second_bad_answer_is_kept_and_never_sent_back_again(monkeypatch, ml, user, caplog):
    ml.results = [NO_ROWS, forecast_table(), forecast_table()]
    still_wrong = "There is still no forecast for Aug 2027."
    fake = use_fake_ai(monkeypatch, [PRODUCT_SQL, NO_FORECAST_ANSWER, still_wrong])

    result = agent.ask(QUESTION, user)

    assert len(fake.calls) == 3 and result.answer == still_wrong       # kept, no third answer call
    assert "the rewritten answer still has a problem (kept)" in caplog.text


def test_a_failed_rewrite_keeps_the_first_answer(monkeypatch, ml, user):
    from portal.tests.test_agent import api_error

    ml.results = [NO_ROWS, forecast_table()]
    use_fake_ai(monkeypatch, [PRODUCT_SQL, NO_FORECAST_ANSWER, api_error(400), api_error(400)])

    result = agent.ask(QUESTION, user)

    assert result.status == "ok" and result.answer == NO_FORECAST_ANSWER


def test_a_right_answer_costs_no_extra_call(monkeypatch, ml, user):
    ml.results = [YEAR_ROWS]
    fake = use_fake_ai(monkeypatch, [f"```sql\n{PER_MONTH_SQL}\n```", FORECAST_IN_CR])

    result = agent.ask("what is my 2027 total sales", user)

    assert len(fake.calls) == 2 and result.answer == FORECAST_IN_CR and "answer_fix" not in result.step_secs


def test_a_documents_answer_is_never_checked(monkeypatch, mysql, user):  # noqa: F811
    use_pdf_hits(monkeypatch, PDF_HITS)
    answer = DOC_ANSWER + " There is no data for Aug 2027 and the limit is INR 9,876,543.21."
    fake = use_fake_ai(monkeypatch, ["documents", answer])

    result = agent.ask(DOC_QUESTION, user)

    assert result.status == "docs" and result.answer == answer and len(fake.calls) == 2


def test_only_data_answers_are_checked():
    data = result_of(PER_MONTH_SQL, YEAR_ROWS)
    assert answer_verify.applies(data)
    assert not answer_verify.applies(data, PDF_HITS)                     # a 'both' answer with PDF pieces
    for status in ("general", "docs", "memory", "nodata", "error"):  # general, documents, memory, check replies ...
        assert not answer_verify.applies(agent.AskResult(text="x", status=status))


# ---------- streaming: the first text is cleared, only the rewrite stays ----------

def test_streaming_clears_the_first_answer_and_streams_only_the_rewrite(monkeypatch, ml, signed_in):  # noqa: F811
    ml.results = [NO_ROWS, forecast_table()]
    fake = fake_ai(monkeypatch, [(PRODUCT_SQL, 3000), (NO_FORECAST_ANSWER, 700), (FIXED_ANSWER, 900)])

    _, events = stream(signed_in, QUESTION)

    assert kinds(events) == ["step", "token", "step", "reset", "token", "done"]
    at = next(i for i, e in enumerate(events) if e["type"] == "reset")
    assert events[at - 1] == {"type": "step", "label": "Rewrite the answer to match the data (AI)"}
    first = "".join(e["text"] for e in events[:at] if e["type"] == "token")
    second = "".join(e["text"] for e in events[at:] if e["type"] == "token")
    assert first == NO_FORECAST_ANSWER and second == FIXED_ANSWER
    assert events[-1]["card"]["answer"] == FIXED_ANSWER
    assert fake.streamed == [2, 3]


# ---------- check 13: a weak cross-sell suggestion told as sure (25-Nov) ----------
# ml_cross_sell keeps suggestions seen on only 2 - 4 invoices together as evidence 'weak' - the answer must say so.
# Run 8: the 5 suggestions for FG00023 (Trochoid pump TX-766-1B 2.2kW), 2 strong and 3 weak.
WEAK_SQL = ("SELECT suggestion_rank, suggested_code, suggested_description, pair_invoices, confidence_pct, lift, "
            "evidence FROM ml_cross_sell WHERE product_code = 'FG00023' ORDER BY suggestion_rank")
WEAK = {"columns": ["suggestion_rank", "suggested_code", "suggested_description", "pair_invoices", "confidence_pct",
                    "lift", "evidence"],
        "rows": [[1, "FG02256", "Coolant pump PR-550-2C 1.5kW (415V 50Hz)", 7, Decimal("5.11"), Decimal("1.61"),
                  "strong"],
                 [2, "FG02528", "Hydraulic motor VT-487-2C 3.7kW (415V 50Hz)", 4, Decimal("2.92"), Decimal("6.67"),
                  "weak"],
                 [3, "FG01793", "GCI PR-190-2C 1.5kW (415V 50Hz)", 3, Decimal("2.19"), Decimal("21.90"), "weak"],
                 [4, "FG01324", "Trochoid pump VT-827-3A 7.5kW (415V 50Hz)", 5, Decimal("3.65"), Decimal("2.99"),
                  "strong"],
                 [5, "FG02369", "Coolant Unit TX-100-3A 3.7kW (415V 50Hz)", 4, Decimal("2.92"), Decimal("5.80"),
                  "weak"]]}
WEAK_TOLD_AS_SURE = ("For FG00023 the best suggestions are Coolant pump PR-550-2C (FG02256, 7 invoices together, "
                     "confidence 5.11 %), Hydraulic motor VT-487-2C (FG02528, 4 invoices) and GCI PR-190-2C (FG01793, "
                     "3 invoices, lift 21.90).")


def test_weak_suggestions_told_as_sure_are_flagged():
    correction, _facts = answer_verify.problems(result_of(WEAK_SQL, WEAK), WEAK_TOLD_AS_SURE)

    assert ("Your answer gives cross-sell suggestions whose evidence is 'weak' (seen on only 2 - 4 invoices together) "
            "without saying so: FG02528 (4 invoices together), FG01793 (3 invoices together). Say for each that the "
            "evidence is weak") in correction


@pytest.mark.parametrize("answer", [
    WEAK_TOLD_AS_SURE.replace("(FG02528, 4 invoices)", "(FG02528, weak: only 4 invoices)"),
    WEAK_TOLD_AS_SURE + " The last two are based on only a few invoices.",
    WEAK_TOLD_AS_SURE + " FG02528 and FG01793 rest on limited evidence.",
    # only the strong suggestions are named
    "For FG00023 suggest Coolant pump PR-550-2C (FG02256, 7 invoices) and Trochoid pump VT-827-3A (FG01324, 5 invoices).",
], ids=["weak", "few-invoices", "limited", "strong-only"])
def test_weak_suggestions_said_or_not_named_are_not_flagged(answer):
    assert answer_verify.weak_evidence_problems(result_of(WEAK_SQL, WEAK), answer) == []


def test_the_weak_check_is_only_for_the_cross_sell_table():
    other = result_of("SELECT * FROM fact_invoice_lines", WEAK)
    assert answer_verify.weak_evidence_problems(other, WEAK_TOLD_AS_SURE) == []
    no_evidence = {"columns": WEAK["columns"][:-1], "rows": [row[:-1] for row in WEAK["rows"]]}
    assert answer_verify.weak_evidence_problems(result_of(WEAK_SQL, no_evidence), WEAK_TOLD_AS_SURE) == []
