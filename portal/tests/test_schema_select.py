"""Which ss_gold tables the SQL call shows (agent.schema_for_prompt) - fewer Groq tokens per question.

No Groq, no MySQL: the schema text and the document pieces are made up here (the AI is test_agent's fake).
The full check against every docs example and eval question is done offline with the real docs.
"""
import re

import pytest

from portal.lc.docs import load_docs
from portal.models import Question
from portal.rag import agent, warehouse
from portal.tests.test_agent import use_fake_ai
from portal.tests.test_ml_questions import ALLOWED, DOCS, ML_TABLES

pytestmark = pytest.mark.django_db  # agent.ask() saves a Question

SCHEMA = "\n".join([
    "dim_calendar: date_id, full_date, sales_month, financial_year",
    "dim_customers: customer_id, customer_name",
    "dim_fx_rates: fx_rate_id, rate_month, exchange_rate",
    "dim_products: product_id, product_code, product_category",
    "dim_sales_people: sales_person_id, sales_person_name",
    "dim_stock_movement_types: movement_type_id, movement_type",
    "dim_tax_codes: tax_code_id, tax_code",
    "fact_invoice_lines: invoice_line_id, invoice_date_id, customer_id, product_id, net_taxable_value",
    "fact_sales_order_lines: sales_order_line_id, order_date_id, customer_id, status, total_amount",
    "fact_stock_ledger: stock_ledger_id, report_date, product_id, movement_type_id, cumulative_value",
    "load_log: load_log_id, run_id, table_name, loaded_at",
])
ALL = {line.split(":")[0] for line in SCHEMA.splitlines()}
SMALL = set(agent.ALWAYS_SHOWN)


def shown_tables(text):
    """The tables whose columns are in the schema text (not the 'Other ss_gold tables' line)."""
    return {line.split(":")[0] for line in text.splitlines()
            if ":" in line and not line.startswith("Other ss_gold tables")}


@pytest.fixture
def schema(monkeypatch):
    monkeypatch.setattr(warehouse, "schema_text", lambda: SCHEMA)


# ---------- which tables ----------

@pytest.mark.parametrize("question, expected", [
    ("What were net sales in Aug 2026?", {"fact_invoice_lines", "dim_customers"}),
    ("How many sales orders are open?", {"fact_sales_order_lines", "fact_invoice_lines", "dim_customers"}),
    ("whats our backlog", {"fact_sales_order_lines", "dim_customers"}),
    ("What is our stock value now?", {"fact_stock_ledger"}),
    ("Top 5 products by sales value in Nov 2026?", {"fact_invoice_lines", "dim_customers", "dim_products"}),
    ("Average selling price of FG00040?", {"fact_invoice_lines", "dim_customers", "dim_products"}),
    ("When was the data last loaded?", {"load_log"}),
])
def test_the_question_words_pick_the_tables(question, expected):
    chosen = agent.tables_for_question(question, [], ALL)
    assert chosen == SMALL | expected


def test_tables_of_retrieved_examples_and_dictionary_pieces_are_added():
    hits = [
        {"kind": "example", "heading": "Q: Top items in stock?",
         "text": "Example ...\n```sql\nSELECT p.product_code FROM fact_stock_ledger sl "
                 "JOIN dim_products p ON p.product_id = sl.product_id\n```\nExpected: ..."},
        {"kind": "table", "heading": "dim_customers - what one row is", "text": "... fact_invoice_lines ..."},
        {"kind": "rule", "heading": "Sales amounts", "text": "Use fact_sales_order_lines for orders."},
    ]
    chosen = agent.tables_for_question("which items are worth the most", hits, ALL)
    # the example's SQL tables + the dictionary piece's own table; a rule's passing mention is not used
    assert chosen == SMALL | {"fact_stock_ledger", "dim_products", "dim_customers"}


def test_unsure_questions_get_every_table():
    assert agent.tables_for_question("What is the capital of France?", [], ALL) is None


# ---------- the text that goes to the AI ----------

def test_schema_for_prompt_shows_some_tables_and_names_the_others(schema):
    text, full = agent.schema_for_prompt("What were net sales in Aug 2026?", [])
    assert full is False
    assert shown_tables(text) == SMALL | {"fact_invoice_lines", "dim_customers"}
    others = text.splitlines()[-1]
    assert others.startswith("Other ss_gold tables")
    for table in ("fact_sales_order_lines", "fact_stock_ledger", "dim_products", "load_log"):
        assert table in others
    assert len(text) < len(SCHEMA)


def test_schema_for_prompt_falls_back_to_the_full_schema(schema):
    text, full = agent.schema_for_prompt("Tell me something", [])
    assert full is True and text == SCHEMA


# ---------- a failed try shows the full schema ----------

SQL ="```sql\nSELECT ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr FROM fact_invoice_lines il\n```"


def test_the_retry_after_a_failed_try_shows_every_table(monkeypatch, schema, user):
    results = [warehouse.QueryError("(1054) Unknown column 'il.amount' in 'field list'"),
               {"columns": ["net_sales_inr"], "rows": [[1]], "truncated": False}]

    def run_select(sql):
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(agent, "search", lambda question, top_k=5: [])
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALL)
    monkeypatch.setattr(warehouse, "run_select", run_select)
    fake = use_fake_ai(monkeypatch, [SQL, SQL, "Net sales were 1."])

    result = agent.ask("What were net sales in Aug 2026?", user)

    assert result.status == "ok" and result.tries == 2
    first_request = fake.calls[0][1]["content"]
    assert "fact_stock_ledger: " not in first_request          # try 1: only some tables
    retry_message = fake.calls[1][-1]["content"]
    assert "The rest of the ss_gold schema" in retry_message and "fact_stock_ledger: " in retry_message
    assert Question.objects.count() == 1


# ---------- the words that pick each ml_ table (18-Nov: "which products customers buy together?") ----------
# On ML Insights the backup model answered "which products customers buy together?" with the top customers by
# orders. The words of each ml_ table now cover more ways (and typos) of asking, and stay narrow enough that a
# normal question picks no ml_ table.

def ml_picked(question):
    """The ml_ tables the question's words alone pick (ml_run_log left out: 'model' and 'ML' pick it)."""
    return (agent.tables_for_question(question, [], ALLOWED) or set()) & (ML_TABLES - {"ml_run_log"})


ML_VARIANTS = {
    # 25-Nov: the cross-sell suggestions of the invoices (ml/cross_sell.py) in place of ml_product_pairs - the same words
    "ml_cross_sell": [
        "which products customers buy together?", "what do customers usually buy together", "products bought together",
        "items purchased together", "what is ordered together most", "products sold together",
        "what goes together with FG00040", "products often bought with TX-675", "frequently bought items",
        "top product pairs", "which items are paired", "product combinations", "bundles we could offer",
        "cross-sell ideas for coolant pumps", "cross sell suggestions", "market basket analysis",
        "what do customers buy along with GCI pumps", "which products buy togather", "what sells togther",
        # 18-Nov: the names of the method
        "association rules of our products", "associative rule mining on the orders", "association mining",
        "rule mining for products", "run apriori on the sales orders", "fp-growth results", "FP growth itemsets",
        "frequent itemsets", "order baskets", "basket analysis", "frequently bought products",
        "items bought together",
        # 25-Nov: its own words
        "what should we suggest with FG00006", "products to recommend with coolant pumps",
        "what is usually on the same invoice as FG00006"],
    "ml_cross_sell_backtest": [
        "how good are the cross-sell suggestions", "hit rate of the suggestions", "Hit Rate@5",
        "how accurate is the cross-sell", "cross-sell backtest", "precision@5 of the cross-sell rules"],
    # 10-Dec: how often the forecast's ranges held the actual (the rolling backtest)
    "ml_forecast_coverage": [
        "how often did the 80 % range hold the actual sales", "how reliable is the sales forecast range",
        "coverage of the forecast range", "can we trust the forecast", "confidence interval of the sales forecast",
        "how confident is the forecast", "is the 95 % range of the forecast calibrated",
        "how often was the actual inside the range", "forecast interval coverage by months ahead"],
    # 10-Dec: the product demand forecast in calendar months (ml/demand_forecast.py): the question names it
    "ml_demand_forecast": [
        "what is the product demand forecast for the next 6 months", "demand forecast for FG00006",
        "forecast demand of coolant pumps", "expected demand next month per product", "demand plan for the next quarter",
        "which products have a fallback demand forecast"],
    "ml_demand_models": [
        "how accurate is the demand forecast", "which method was chosen for the demand forecast",
        "WAPE of the demand forecast by product family"],
    "ml_demand_coverage": [
        "how often did the demand forecast range hold the actual units", "coverage of the demand forecast's 80 % range"],
    "ml_customer_risk": [
        "which customers might stop buying", "customers likely to leave", "who will stop ordering from us",
        "churn risk", "customers at risk", "risk score of Allied Castings", "are we losing customers",
        "customers going inactive soon", "which clients may stop purchasing", "customer attrition",
        "customers about to leave", "chrun list"],
    "ml_customer_segments": [
        "what customer groups do we have", "customer segments", "customer segmentation", "types of customers",
        "kinds of customers we have", "customer clusters", "RFM groups", "segment our customers",
        "which customers are occasional buyers", "groups of customers by buying"],
    # 25-Nov: the raw-material reorder plan (ml/reorder_plan.py) in place of ml_stock_runout - the same words, plus its own
    "ml_reorder_plan": [
        "which items will run out of stock soon", "items running out", "stock out soon", "stockouts next month",
        "what will be out of stock soon", "days of stock left", "items to reorder", "what should we reorder",
        "when should we reorder RM0021", "how long will the stock last", "items runing out", "parts running low",
        "which raw materials should we reorder", "materials to reorder", "reorder quantity of RM0021",
        "reorder value of the raw materials", "safety stock of RM0021", "reorder point of shafts",
        "order by date of RM0388", "which raw materials are critical", "high priority raw materials",
        "risk priority of the raw materials"],
    "ml_material_forecast": [
        "how much raw material will we use next month", "raw-material use forecast", "raw material consumption forecast",
        "forecast use of RM0021", "expected material usage in Dec 2026", "raw material demand next quarter",
        "how much raw material will production need in the coming months"],
    "ml_material_models": [
        "which model was chosen for the raw material forecast", "WAPE of the raw-material models",
        "how accurate is the reorder plan model", "raw material backtest", "which algorithm forecasts material use"],
    "ml_sales_forecast": [
        "sales forecast", "forcast for next month", "predict sales", "sales prediction", "sales projection",
        "next 6 months sales", "next year sales", "future sales", "estimate next quarter",
        "what will we sell next month", "expected sales in Dec 2026", "sales outlook", "coming months sales"],
}


RULE_MINING_QUESTION = "which products in the order basket CSV dataset can be used for associative rule mining?"


def test_the_18_nov_questions_pick_the_cross_sell_tables():
    """25-Nov: the 2 tables of ml/cross_sell.py come together (the suggestions and how good they are)."""
    cross_sell = set(agent.CROSS_SELL_ML_TABLES)
    assert ml_picked("which products customers buy together?") == cross_sell
    assert ml_picked(RULE_MINING_QUESTION) == cross_sell
    assert ml_picked("so what are the products whcih can get this type of associative") == cross_sell
    assert ml_picked("hit rate of the cross-sell suggestions") == cross_sell


@pytest.mark.parametrize("table, question", [(table, question) for table, questions in ML_VARIANTS.items()
                                             for question in questions])
def test_each_way_of_asking_picks_its_ml_table(table, question):
    assert table in ml_picked(question)


@pytest.mark.parametrize("question", [
    "top customers last month", "sales by product", "stock value", "What is our stock value now?",
    "Top 5 products by sales value in Nov 2026?", "which customers stopped buying from us",
    "which customers did we lose last year", "sales by customer group", "net sales per customer group in FY 2026-27",
    "sales by customer type", "net sales by country segment", "How much did OEM and after-market customers buy?",
    "open sales orders", "which items have zero stock", "which items are below minimum inventory level",
    "sales along with freight", "invoices with GST in Aug 2026", "how many orders did we get last month",
    "credit notes this year", "what did Allied Castings buy in Aug 2026", "sales this month so far",
    "who bought the most last month", "stock movement in Oct 2026", "price of FG00040",
    "which customers bought from us in Jan 2026", "monthly sales trend", "how much did sales grow this year",
    "customers with orders overdue", "which products did customers order last month", "top items by quantity sold",
    "orders booked with delivery overdue", "which products are associated with Allied Castings",
    "rules for net sales", "how often did Allied Castings order in 2026",
    # 23-Nov: the unusual invoices (ml_invoice_alerts) are removed - their questions pick no ml_ table
    "any unusual invoices", "suspicious invoices", "anomalies in invoices", "invoice alerts",
    # 25-Nov: raw materials' past / present data is the stock ledger, not the reorder plan
    "raw material stock value now", "raw materials received in Oct 2026", "which customers re-ordered last month",
    # 25-Nov: the cross-sell backtest's words stay narrow (its baseline is "best sellers")
    "best sellers last month", "top 5 best sellers in FY 2026-27", "how accurate is the invoice data",
    # 10-Dec: the forecast coverage's words need a forecast / range word AND a how-sure word
    "who makes 80 % of our sales", "price range of coolant pumps", "can we trust the stock report",
    "customers within the top 10", "insurance coverage",
    # 10-Dec: the demand forecast's words need "demand forecast / plan" or "forecast / expected demand"
    "customer demand last month", "which products are in demand", "sales by calendar month in FY 2026-27",
])
def test_a_normal_question_picks_no_ml_table(question):
    assert ml_picked(question) == set()


EXAMPLES = [c for c in load_docs(DOCS) if c["kind"] == "example" and c["heading"].startswith("Q: ")]


def no_such_forecast(question):
    """A forecast question about what has no forecast (units, a product group, a product without forecast rows -
    agent.forecast_scope with the forecast and the groups of test_forecast_scope): it still SEES ml_sales_forecast
    (its words pick it, so the SQL step can tell what exists), but its SQL rightly gives the actual sales only."""
    from portal.tests.test_forecast_scope import GROUPS, LEVELS
    return agent.future_asked(question) and bool(agent.forecast_scope(question, LEVELS, GROUPS))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["heading"][3:60])
def test_every_docs_example_question_picks_the_ml_tables_of_its_sql(example):
    """docs/sql_examples.md: an ML example's question picks the ml_ tables its SQL uses; a normal example's
    question picks none (its words alone, without the notes). 23-Nov: an example of a forecast that does not exist
    ("How many coolant pumps will we sell in the next 6 months?") picks ml_sales_forecast and no other ml_ table,
    while its SQL reads only the actual sales."""
    question = example["heading"][3:]
    sql = example["text"].split("```sql", 1)[1].split("```", 1)[0]
    wanted = set(re.findall(r"\bml_[a-z_]+", sql)) - {"ml_run_log"}
    if not wanted and no_such_forecast(question):
        wanted = {"ml_sales_forecast"}
    for group in agent.ML_TABLE_GROUPS:   # 25-Nov: the reorder plan's 3 tables, the cross-sell's 2 are shown together
        if wanted & set(group):
            wanted |= set(group) & ML_TABLES   # 09-Dec: the maintenance group also has the sim_ tables (no ml_ table)
    assert ml_picked(question) == wanted


@pytest.mark.parametrize("question", [
    "which raw materials should we reorder", "how much raw material will we use next month",
    "which model was chosen for the raw material forecast"])
def test_one_raw_material_table_shows_all_three(question):
    """25-Nov: the use forecast's value is at the plan's unit_cost (docs example "How much raw material will we use in the
    next 3 months?"), the plan's accuracy is the models' WAPE - the 3 tables of ml/reorder_plan.py come together."""
    assert ml_picked(question) == set(agent.RAW_MATERIAL_ML_TABLES)


@pytest.mark.parametrize("question", [
    "how much raw material will we use next month", "forecast use of RM0021", "raw material demand next quarter"])
def test_a_raw_material_forecast_never_picks_the_sales_forecast(question):
    assert "ml_sales_forecast" not in ml_picked(question)


def test_the_docs_have_ml_and_normal_examples():
    with_ml = [e for e in EXAMPLES if "ml_" in e["text"].split("```sql", 1)[1].split("```", 1)[0]]
    assert len(with_ml) >= 9 and len(EXAMPLES) - len(with_ml) >= 30


@pytest.mark.parametrize("question", [
    "what is the product demand forecast for the next 6 months", "how accurate is the demand forecast",
    "coverage of the demand forecast's 80 % range"])
def test_a_demand_forecast_question_shows_its_three_tables_and_not_the_sales_forecast(question):
    """10-Dec: the product demand forecast is in CALENDAR months, the sales forecast in sales months (21st-20th): a
    question that names the demand forecast sees ml_demand_forecast with its methods and ranges, never the two
    sales-forecast tables next to it."""
    assert ml_picked(question) == set(agent.DEMAND_ML_TABLES)


@pytest.mark.parametrize("question", ["raw material demand next quarter", "forecast demand of RM0021"])
def test_a_raw_material_question_never_picks_the_product_demand_forecast(question):
    assert not ml_picked(question) & set(agent.DEMAND_ML_TABLES)


def test_a_plain_forecast_question_stays_with_the_sales_forecast():
    assert ml_picked("sales forecast for the next 3 months") == {"ml_sales_forecast"}
    assert ml_picked("how reliable is the sales forecast range") == {"ml_sales_forecast", "ml_forecast_coverage"}
