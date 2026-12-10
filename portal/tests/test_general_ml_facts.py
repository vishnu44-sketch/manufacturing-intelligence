"""A general question about THIS app's ML gets the app's own facts, not a textbook answer.

18-Nov, real chat: "have you used holt winters model separately for forecast monthly sales csv data" went to the
general answer and got "I've worked with the Holt-Winters ... method for forecasting monthly sales data in CSV
files ... Typical steps: Load the CSV ...". The right answer is about this app: yes - its sales forecast is
Holt-Winters (multiplicative season) on ml_inputdata/forecast_monthly_sales.csv, ~4.16 % backtest MAPE, the best of
5 models. Now:
- agent.about_app_ml: a cheap word check on the question (model, ML, forecast, csv, Holt, KMeans ...). It only
  decides whether facts are ADDED; the AI still chose the route (router / SQL writer) and writes the answer.
- agent.ml_facts_note: a short "This app's ML" block from ONE read-only query of ml_run_log + ml_sales_forecast:
  per scenario the model and its input file (fixed text) with the latest run's key number. '' on any error.
  18-Nov, "is that trained for 12 months?": the forecast line also says the TRAINING months (ml_sales_forecast
  train_from_month / train_to_month / train_months: 30 months, May 2024 - Oct 2026) apart from the 12 forecast
  months, and every other scenario what it was built from (ml_run_log.trained_on).
- GENERAL_SYSTEM_PROMPT: questions about the app's own ML are answered from those facts, never "I've worked with".
Other general questions are unchanged: no query, no extra tokens.

The AI is the fake one of test_agent.py; MySQL (warehouse.run_select) and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_general_ml_facts.py
"""
import datetime
from decimal import Decimal

import pytest

from portal.rag import agent, warehouse
from portal.tests.test_agent import PDF_HITS, TABLES, mysql, use_fake_ai, use_pdf_hits  # noqa: F401

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

HOLT_QUESTION = "have you used holt winters model separately for forecast monthly sales csv data"
PARIS = "The capital of France is Paris."
HOLT_ANSWER = ("Yes - the app's sales forecast uses Holt-Winters with a multiplicative 12-month season, trained on "
               "ml_inputdata/forecast_monthly_sales.csv.")
DATA_TO = datetime.date(2026, 10, 31)
RUN_AT = datetime.datetime(2026, 11, 17, 20, 19, 30)
MODEL = "Sum of the product forecasts (multivariate gradient boosting) + new products"   # 24-Nov

INVOICES = "invoices 02-Apr-2024 - 31-Oct-2026"
FORECAST_MONTHS = ", ".join(["Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027", "Mar 2027", "Apr 2027"])


def run_row(scenario, metric, value, trained_on):
    """One ml_run_log row of agent.ML_FACTS_SQL: 7 columns + 5 NULLs (the forecast's columns)."""
    return [scenario, f"ml_{scenario}", metric, Decimal(value), DATA_TO, RUN_AT, trained_on,
            None, None, None, None, None]


# what agent.ML_FACTS_SQL gives on the laptop's ss_gold (24-Nov, run 6: the multivariate forecast): the latest run
# of each scenario (with the data it was built from, ml_run_log.trained_on), then the forecast: model, its 6 TOTAL
# months, MAPE, data_to, NULL, NULL, the training months (May 2024 - Oct 2026, 30) and the products / customers
# forecast (3,779, 3,328)
# 25-Nov (run 7): the stock run-out is replaced by the raw-material reorder plan (ml/reorder_plan.py) and its 4 models
# compared on Aug 2026 - Oct 2026 held out (ml_material_models: 'material_model' rows, chosen 'Y' in the 7th column)
REORDER_TRAINED_ON = ("31 complete months Apr 2024 - Oct 2026 of raw-material use (Production issues in the stock ledger) "
                      "per material, finished goods produced and sold, open orders; stock report 31-Oct-2026")


def model_row(model, wape, chosen):
    return ["material_model", model, "Aug 2026 - Oct 2026", Decimal(wape), None, None, chosen,
            None, None, None, None, None]


MODEL_ROWS = [model_row("Random Forest", "10.80", "N"), model_row("Gradient Boosting", "10.49", "Y"),
              model_row("Average of the last 6 months", "11.57", "N"), model_row("Extra Trees", "10.87", "N")]
# 25-Nov (run 8): the product pairs are replaced by the cross-sell suggestions (ml/cross_sell.py) and their backtest
# against the 5 best sellers (ml_cross_sell_backtest: 'cross_sell_check' rows - method, test period, Hit Rate@5, NULL,
# NULL, used, train period, Precision@5, cases, products with rules, Recall@5)
CROSS_SELL_TRAINED_ON = "invoices 02-Apr-2024 - 31-Oct-2026 (32,003 invoices, credit / debit notes left out)"


def check_row(method, hit, used, precision, recall):
    return ["cross_sell_check", method, "01-May-2026 - 31-Oct-2026", Decimal(hit), None, None, used,
            "02-Apr-2024 - 30-Apr-2026", Decimal(precision), 16367, 2249, Decimal(recall)]


CHECK_ROWS = [check_row("Best sellers (top 5)", "16.23", "N", "3.47", "5.47"),
              check_row("Cross-sell rules (top 5)", "19.38", "Y", "5.86", "9.04")]
ML_ROWS = [
    run_row("reorder_plan", "backtest WAPE % (raw-material use, last 3 months)", "10.49", REORDER_TRAINED_ON),
    run_row("sales_forecast", "backtest MAPE % (company total, last 6 months)", "3.90",
            "30 complete sales months May 2024 - Oct 2026 (units and net sales per product and per customer per "
            "sales month, open orders)"),
    run_row("product_pairs", "pairs kept", "242.00", "sales orders 01-Apr-2024 - 31-Oct-2026"),  # 25-Nov: table gone
    run_row("cross_sell", "Hit Rate@5 % (backtest, last 6 months)", "19.38", CROSS_SELL_TRAINED_ON),
    run_row("invoice_alerts", "alerts", "172.00", INVOICES),  # 23-Nov: removed, its table is gone: left out
    run_row("customer_segments", "customer groups", "5.00", INVOICES),
    run_row("customer_risk", "customers High risk", "118.00", INVOICES + " + sales orders up to 31-Oct-2026"),
    ["forecast_model", MODEL, FORECAST_MONTHS, Decimal("3.90"), DATA_TO, None, None, "May 2024", "Oct 2026", 30,
     3779, 3328],
] + MODEL_ROWS + CHECK_ROWS
ML_BLOCK = (
    "This app's ML (ml/run_ml.py, input files in ml_inputdata/; latest run 17-Nov-2026, data up to 31-Oct-2026):\n"
    "- Sales forecast: one multivariate model (scikit-learn gradient boosting) trained on all products together "
    "and one on all customers together; it learns from each item's own last months, the same month last year, open "
    "orders, how many customers / products, the category's and the company's sales and the season; per product units "
    "(INR = units x its recent price), per customer INR (half the model, half its own 6-month average), the company "
    "total = the sum of the products + new products; ranges with an 80 % / 95 % target (no guarantee; how often they "
    "held in a rolling backtest: ml_forecast_coverage); checked on the "
    "last 6 complete months held back against the rule 'average of the last 6 months'; "
    "forecast_product_monthly_units.csv; trained on 30 complete sales months (May 2024 - Oct 2026); forecasts 6 sales "
    "months ahead (Nov 2026 - Apr 2027): the company total, 3,779 products (units and INR), 3,328 customers (INR); "
    "backtest MAPE % (company total, last 6 months) = 3.9\n"
    "- Customer risk: 0-100 points score: 40 % how far sales dropped (last 3 months vs the customer's normal 3 "
    "months), 40 % fewer sales orders than normal, 20 % days overdue (days since the last invoice vs the customer's "
    "usual gap between invoices - not unpaid amounts); High at 50+ points, Medium at 30+, else Low; only customers "
    "with 6+ invoices over 6+ months; lowered for customers who order less than about once a month; "
    "customer_features.csv; "
    "built from invoices 02-Apr-2024 - 31-Oct-2026 + sales orders up to 31-Oct-2026; customers High risk = 118\n"
    "- Customer groups: KMeans, 5 groups, on recency (days since the last invoice), frequency (invoices), money "
    "(net sales), tenure (days since the first invoice); named in this order: Lapsed (longest since the last "
    "invoice), then of the rest New customers (shortest time as a customer), Big regular buyers (highest sales), "
    "Regular buyers (most invoices), Occasional buyers (the group left); customer_rfm.csv; "
    "built from invoices 02-Apr-2024 - 31-Oct-2026; customer groups = 5\n"
    "- Cross-sell suggestions (bought together): market-basket analysis of the invoices (one invoice = one basket; "
    "credit / debit notes left out): for each product A up to 5 suggested products B, A -> B (the direction matters); "
    "support % = share of all invoices with both, confidence % = of the invoices with A, the share that also had B, "
    "lift = times more often than by chance (1 = chance), rule_score = confidence x ln(1 + invoices together) x ln(1 + "
    "lift) ranks them; kept: on 2+ invoices together, confidence 2 %+, lift 1.05+, and only suggestions with stock or "
    "on order; evidence strong = on 5+ invoices, weak = 2 - 4; a link in buying, not proven technical fit; "
    "cross_sell_all_rules.csv, cross_sell_top5.csv; backtest: rules learned on 02-Apr-2024 - 30-Apr-2026, checked on "
    "01-May-2026 - 31-Oct-2026 (16,367 cases, 2,249 products with rules): Cross-sell rules (top 5) (used) Hit Rate@5 "
    "19.38 %, Precision@5 5.86 %, Recall@5 9.04 %; Best sellers (top 5) Hit Rate@5 16.23 %, Precision@5 3.47 %, "
    "Recall@5 5.47 %; built from " + CROSS_SELL_TRAINED_ON + "; Hit Rate@5 % (backtest, last 6 months) = 19.38\n"
    "- Raw-material reorder plan: each raw material's use in production (Production issues of the stock ledger) is "
    "forecast for the next 3 calendar months by the best of Random Forest, Extra Trees, Gradient Boosting and the rule "
    "'average of the last 6 months' (lowest WAPE on the last 3 complete months held back), learning from the "
    "material's own last months, its material type, the company's raw-material use, finished goods produced and sold, "
    "open orders and the season; 80 % range from 10 % / 90 % quantile models; stock position = stock of the newest "
    "stock report + ordered from suppliers - ordered by customers; safety stock = 1.65 x the std of the last 6 months' "
    "use x sqrt(lead time / 30.44); reorder point = max(minimum inventory, use during the lead time + safety stock); "
    "reorder qty = up to that + 30 days of use, when the stock position is at or below the reorder point; days of "
    "stock = stock position / forecast daily use; run-out date = report date + those days; order-by date = run-out "
    "date - lead time; risk priority Critical (no stock), High (runs out within the lead time), Medium (at or below "
    "the reorder point), Low (runs out within lead time + 30 days), else Adequate; raw_material_monthly_use.csv; "
    "models compared on Aug 2026 - Oct 2026 held out (WAPE %): Gradient Boosting 10.49 (chosen), Random Forest 10.8, "
    "Extra Trees 10.87, Average of the last 6 months 11.57; built from " + REORDER_TRAINED_ON
    + "; backtest WAPE % (raw-material use, last 3 months) = 10.49")


# the ml_ tables of ss_gold (23-Nov: ml_invoice_alerts is dropped; ml_churn_v2 = a new scenario's table; 25-Nov:
# ml_stock_runout is dropped, the reorder plan's 3 tables are new; ml_product_pairs is dropped, the cross-sell's 2 are new)
ML_RESULT_TABLES = {"ml_run_log", "ml_sales_forecast", "ml_forecast_coverage", "ml_customer_risk", "ml_customer_segments", "ml_cross_sell",
                    "ml_cross_sell_backtest", "ml_reorder_plan", "ml_material_forecast", "ml_material_models",
                    "ml_churn_v2"}


def fake_ml_db(monkeypatch, data):
    """warehouse.run_select answers the facts query with `data` (raised when an Exception); returns the queries."""
    calls = []

    def run_select(sql):
        calls.append(sql)
        if isinstance(data, Exception):
            raise data
        return {"columns": ["scenario", "result_table", "metric_name", "metric_value", "data_to", "run_at",
                            "trained_on", "train_from_month", "train_to_month", "train_months", "product_months",
                            "products"],
                "rows": data, "truncated": False}
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | ML_RESULT_TABLES)
    monkeypatch.setattr(warehouse, "run_select", run_select)
    return calls


def general_request(fake):
    """The human message of the general answer call (the last call)."""
    return fake.calls[-1][-1]["content"]


# ---------- the block builder ----------

def test_the_block_on_the_real_rows_of_18_nov(monkeypatch):
    calls = fake_ml_db(monkeypatch, ML_ROWS)

    assert agent.ml_facts_note() == ML_BLOCK                  # no line for the logged invoice_alerts (table gone)
    assert len(calls) == 1 and "ml_run_log" in calls[0] and "ml_sales_forecast" in calls[0]   # ONE query
    assert "ml_material_models" in calls[0] and "ml_cross_sell_backtest" in calls[0]


def test_the_cross_sell_backtest_is_read_only_when_its_table_exists(monkeypatch):
    """25-Nov: an ss_gold without ml_cross_sell_backtest still gets the cross-sell line - without the backtest part,
    and the query never fails on a missing table."""
    calls = fake_ml_db(monkeypatch, [row for row in ML_ROWS if row[0] != "cross_sell_check"])
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | (ML_RESULT_TABLES - {"ml_cross_sell_backtest"}))

    block = agent.ml_facts_note()

    assert "ml_cross_sell_backtest" not in calls[0]
    assert ("cross_sell_all_rules.csv, cross_sell_top5.csv; built from " + CROSS_SELL_TRAINED_ON
            + "; Hit Rate@5 % (backtest, last 6 months) = 19.38\n") in block
    assert "Best sellers" not in block


def test_the_removed_product_pairs_are_never_claimed(monkeypatch):
    """25-Nov: the run log still has the old product_pairs scenario (its table is dropped): no line for it."""
    fake_ml_db(monkeypatch, ML_ROWS)

    block = agent.ml_facts_note()

    assert "pairs kept" not in block and "order_baskets.csv" not in block and "sales order;" not in block


def test_the_raw_material_models_are_read_only_when_their_table_exists(monkeypatch):
    """25-Nov: an ss_gold without ml_material_models (an older ML run) still gets its block - the models part of the
    query is left out, so the query never fails on a missing table."""
    calls = fake_ml_db(monkeypatch, [row for row in ML_ROWS if row[0] != "material_model"])
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: TABLES | (ML_RESULT_TABLES - {"ml_material_models"}))

    block = agent.ml_facts_note()

    assert "ml_material_models" not in calls[0]
    assert "- Raw-material reorder plan: each raw material's use in production" in block
    assert "models compared" not in block and block.endswith("(raw-material use, last 3 months) = 10.49")


def test_the_removed_stock_run_out_is_never_claimed(monkeypatch):
    """25-Nov: a run log that still has the old stock_runout scenario (its table is dropped) gets no line for it."""
    fake_ml_db(monkeypatch, ML_ROWS + [run_row("stock_runout", "items under 30 days", "349.00", None)])

    block = agent.ml_facts_note()

    assert "stock_runout" not in block and "Stock run-out" not in block and "days left" not in block


def test_the_block_follows_the_data_not_fixed_numbers(monkeypatch):
    rows = [run_row("sales_forecast", "backtest MAPE % (last 6 months)", "6.50", None),
            ["forecast_model", "Average of the last 3 months", ", ".join(f"M{i}" for i in range(1, 13)),
             Decimal("6.50"), DATA_TO, None, None, "Jan 2025", "Oct 2026", 22, 2, 5]]
    fake_ml_db(monkeypatch, rows)

    block = agent.ml_facts_note()

    assert "- Sales forecast: one multivariate model (scikit-learn gradient boosting)" in block
    assert ("trained on 22 complete sales months (Jan 2025 - Oct 2026); forecasts 12 sales months ahead (M1 - M12): "
            "the company total, 2 products (units and INR), 5 customers (INR); backtest MAPE % (last 6 months) = 6.5"
            ) in block
    assert "Customer risk" not in block                                  # a scenario not run is not claimed


def test_is_that_trained_for_12_months_gets_the_training_period_not_the_forecast_months(monkeypatch):
    """18-Nov: "is that trained for 12 months?" - trained on 30 months (May 2024 - Oct 2026), forecasts 6 (24-Nov)."""
    fake_ml_db(monkeypatch, ML_ROWS)

    assert agent.about_app_ml("is that trained for 12 months?")
    block = agent.ml_facts_note()
    assert "trained on 30 complete sales months (May 2024 - Oct 2026); forecasts 6 sales months ahead" in block


def test_an_old_forecast_table_without_training_columns_says_the_run_logs_text(monkeypatch):
    """An ml_sales_forecast made before 18-Nov (no train_* values) - ml_run_log.trained_on is said instead; an old
    run log row without trained_on (6 columns) still gives its line."""
    rows = [run_row("sales_forecast", "backtest MAPE % (last 6 months)", "4.16", "30 complete sales months May "
                    "2024 - Oct 2026 (net sales per sales month)"),
            ["customer_risk", "ml_customer_risk", "customers High risk", Decimal("118.00"), DATA_TO, RUN_AT],
            ["forecast_model", MODEL, "Nov 2026, Dec 2026", Decimal("4.16"), DATA_TO, None, None, None, None, None,
             0, 0]]
    fake_ml_db(monkeypatch, rows)

    block = agent.ml_facts_note()

    assert ("trained on 30 complete sales months May 2024 - Oct 2026 (net sales per sales month); forecasts 2 sales "
            "months ahead (Nov 2026 - Dec 2026): the company total; backtest MAPE") in block
    assert "- Customer risk: 0-100 points score: 40 % how far sales dropped" in block
    assert "about once a month; customer_features.csv; customers High risk = 118" in block


def test_a_new_scenario_still_gets_its_line(monkeypatch):
    fake_ml_db(monkeypatch, [run_row("churn_v2", "rows", "10", None)])

    assert agent.ml_facts_note().endswith("\n- churn_v2 (ml_churn_v2): rows = 10")


@pytest.mark.parametrize("data", [warehouse.QueryError("Table 'ml_run_log' doesn't exist"), RuntimeError("down"), []])
def test_a_failing_or_empty_query_gives_no_block(monkeypatch, data):
    fake_ml_db(monkeypatch, data)

    assert agent.ml_facts_note() == ""


@pytest.mark.parametrize("question, about_ml", [
    (HOLT_QUESTION, True),
    ("how accurate is the sales forecast model?", True),
    ("which algorithm makes the customer groups", True),
    ("what data was the ML trained on", True),
    ("is KMeans used here?", True),
    ("is that trained for 12 months?", True),
    ("what do the ML results mean actually", True),
    ("how good are the cross-sell suggestions", True),             # 25-Nov
    ("what is the hit rate of the suggestions", True),
    ("Unusual invoices - what it means actually", False),         # 23-Nov: the unusual invoices are removed
    ("what does a price alert mean", False),
    ("what is the capital of France", False),
    ("who are you", False),
    ("what is GST?", False),
    ("hello", False),
])
def test_the_word_check(question, about_ml):
    assert agent.about_app_ml(question) is about_ml


# ---------- the general answer ----------

def test_the_18_nov_question_gets_the_ml_facts_in_the_general_prompt(monkeypatch, mysql, user):
    calls = fake_ml_db(monkeypatch, ML_ROWS)
    fake = use_fake_ai(monkeypatch, ["GENERAL", HOLT_ANSWER])

    result = agent.ask(HOLT_QUESTION, user)

    assert result.status == "general" and result.answer == HOLT_ANSWER
    assert general_request(fake) == f"{HOLT_QUESTION}\n\n{ML_BLOCK}"
    for words in ("multivariate", "forecast_product_monthly_units.csv",
                  "backtest MAPE % (company total, last 6 months) = 3.9", "gradient boosting"):
        assert words in general_request(fake)
    assert len(calls) == 1                                               # the facts query only, no SQL ran
    system = fake.calls[-1][0]["content"]
    assert system == agent.GENERAL_SYSTEM_PROMPT and '"This app\'s ML" facts' in system
    assert "never as your own experience (\"I've worked with ...\")" in system


def test_the_routers_general_also_gets_the_facts(monkeypatch, mysql, user):
    use_pdf_hits(monkeypatch, PDF_HITS)  # the router runs only when a PDF piece scores high enough
    fake_ml_db(monkeypatch, ML_ROWS)
    fake = use_fake_ai(monkeypatch, ["general", HOLT_ANSWER])

    result = agent.ask("which ML model does the sales forecast use?", user)

    assert result.status == "general" and ML_BLOCK in general_request(fake)


def test_a_non_ml_general_question_gets_no_block_and_no_query(monkeypatch, mysql, user):
    calls = fake_ml_db(monkeypatch, ML_ROWS)
    fake = use_fake_ai(monkeypatch, ["GENERAL", PARIS])

    result = agent.ask("what is the capital of France", user)

    assert result.status == "general" and result.answer == PARIS
    assert calls == []                                                   # no query, no extra tokens
    assert fake.calls[-1] == [{"role": "system", "content": agent.GENERAL_SYSTEM_PROMPT},
                              {"role": "user", "content": "what is the capital of France"}]


def test_what_the_ml_results_mean_gets_the_true_definitions_of_every_result(monkeypatch, mysql, user):
    """19-Nov, real chat: "Unusual invoices - what it means actually" (a general answer) invented "unexpected product
    mix", "irregular timing (weekend/holiday)", "differs from the standard price list". The request now has the app's
    own definitions of all 5 ML results, and the prompt says to use only those (23-Nov: the unusual invoices are
    removed - asked about on their own, see test_ml_questions)."""
    question = "what do the ML results mean actually"
    fake_ml_db(monkeypatch, ML_ROWS)
    fake = use_fake_ai(monkeypatch, ["GENERAL", "The ML results are ..."])

    result = agent.ask(question, user)

    assert result.status == "general"
    asked = general_request(fake)
    assert asked == f"{question}\n\n{ML_BLOCK}"
    for words in ("80 % range from 10 % / 90 % quantile models", "High at 50+ points, Medium at 30+, else Low",
                  "Big regular buyers", "Occasional buyers", "Lapsed", "lift = times more often than by chance",
                  "run-out date = report date + those days", "order-by date = run-out date - lead time",
                  "Critical (no stock)", "Gradient Boosting 10.49 (chosen)", "not proven technical fit",
                  "evidence strong = on 5+ invoices, weak = 2 - 4"):
        assert words in asked
    assert "Unusual" not in asked and "alerts" not in asked
    system = fake.calls[-1][0]["content"]
    assert "use only their definitions - never invent other criteria" in system
    assert "what a result means" in system


def test_the_general_prompt_has_the_true_facts_about_charts_and_the_ml_run():
    """19-Nov: "how do you render graphs" got "I run the appropriate query or ML model behind the scenes ... the
    platform automatically creates a simple chart". The ML runs beforehand (by hand, on new data); the AI picks the
    chart while writing the SQL and the browser draws it."""
    prompt = agent.GENERAL_SYSTEM_PROMPT
    assert ("while writing the SQL, the AI also picks the chart type and the columns to draw (or a table); the "
            "browser draws it (ECharts, no extra AI cost)") in prompt
    assert "switch Chart / Table and download Excel" in prompt and '"Make this chart with AI"' in prompt
    assert ("The ML models never run while a question is answered: a separate ML run, started by hand when new data "
            "arrives, trains them beforehand and saves 8 result tables; the chat only reads those results.") in prompt
    assert "run_ml" not in prompt and ".py" not in prompt                  # plain words, no file names


def test_how_do_you_render_graphs_gets_those_facts(monkeypatch, mysql, user):
    fake = use_fake_ai(monkeypatch, ["GENERAL", "The chart below each answer ..."])

    result = agent.ask("how do you render graphs", user)

    assert result.status == "general"
    assert fake.calls[-1] == [{"role": "system", "content": agent.GENERAL_SYSTEM_PROMPT},
                              {"role": "user", "content": "how do you render graphs"}]
    assert "ECharts" in fake.calls[-1][0]["content"] and "trains them beforehand" in fake.calls[-1][0]["content"]


def test_a_failing_facts_query_leaves_the_block_out_and_the_answer_still_comes(monkeypatch, mysql, user):
    calls = fake_ml_db(monkeypatch, warehouse.QueryError("Table 'ml_run_log' doesn't exist"))
    fake = use_fake_ai(monkeypatch, ["GENERAL", HOLT_ANSWER])

    result = agent.ask(HOLT_QUESTION, user)

    assert result.status == "general" and result.answer == HOLT_ANSWER
    assert len(calls) == 1 and general_request(fake) == HOLT_QUESTION
