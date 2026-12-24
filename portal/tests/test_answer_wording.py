"""24-Dec: two fixes of the Assistant (the Ask chat). No AI call here: the prompts, notes and checks are read as text.

1. No data-source words in what the user reads (18-Dec owner rule). Answers said "Based on simulated demo data, ..."
   and "... these production records are simulated demo data, not real production figures": the answer step was
   TOLD to say so (agent.SIMULATED_NOTE / PRODUCTION_SIMULATED_NOTE, "say so once in the answer"). Those notes are
   gone; the answer prompts (explain, general, documents, suggested questions) now say not to. The tables (sim_*)
   and docs/*.md keep their marking.
2. "Which product categories did Sakura Pump Japan buy, and what was the sales value of each?" gave 500 product
   lines after 3 tries: SQL rule 18 (one row per group asked for) and the name check's retry text, which keeps the
   query's own groups.

Run with:  python -m pytest -q portal/tests/test_answer_wording.py
"""
import re
from pathlib import Path

import pytest

from portal import mcp_server, suggestions
from portal.rag import agent

DOCS = Path(__file__).resolve().parents[2] / "docs"
SOURCE_WORDS = re.compile(r"\b(?:simulat\w*|synthetic\w*|demo|sample data|fictional|made-up|generated)\b", re.I)


# ---------- 1. no data-source words ----------

@pytest.mark.parametrize("prompt", [agent.EXPLAIN_SYSTEM_PROMPT, agent.GENERAL_SYSTEM_PROMPT,
                                    agent.DOCS_SYSTEM_PROMPT])
def test_the_answer_prompts_forbid_data_source_words(prompt):
    rule = next(line for line in prompt.splitlines() if line.startswith("- Never describe "))
    for word in ("simulated", "demo", "synthetic", "sample", "generated", "real"):
        assert word in rule
    assert "add no note" in rule
    assert "{" not in rule and "}" not in rule  # the prompts are LangChain templates


def test_the_sql_writers_lines_and_the_suggested_questions_forbid_them_too():
    line = next(line for line in agent.SQL_SYSTEM_PROMPT.splitlines() if line.startswith("In MISSING / NO_DATA / TRY"))
    assert "never call data simulated, demo, synthetic or real" in line  # short: the backup's request has a token limit
    assert "Never call any data simulated, demo, synthetic, sample, generated or real" in suggestions.QUESTION_RULES
    assert suggestions.QUESTION_RULES in suggestions.FOLLOWUP_SYSTEM_PROMPT
    assert suggestions.QUESTION_RULES in suggestions.DAILY_SYSTEM_PROMPT


def test_no_text_of_the_chat_asks_for_a_simulated_caveat():
    """Every prompt, note and fixed text of agent.py: none tells the answer to say the data is simulated."""
    assert not hasattr(agent, "SIMULATED_NOTE") and not hasattr(agent, "PRODUCTION_SIMULATED_NOTE")
    for name, value in vars(agent).items():
        if name.isupper() and isinstance(value, str):
            assert "SIMULATED" not in value and "say so once" not in value, name
            assert not re.search(r"(?i)\b(?:simulated|synthetic|demo)\s+(?:demo\s+)?(?:data|records)\b[^.]*\bsay\b",
                                 value), name


def test_the_fixed_texts_the_user_reads_have_no_data_source_words():
    fixed = [value for name, value in vars(agent).items()
             if isinstance(value, str) and (name.endswith("_ANSWER") or name.startswith(("NAME_", "ML_HELP_STEP")))]
    fixed += list(agent.ML_TOPICS.values())
    assert len(fixed) > 8
    for text in fixed:
        assert not SOURCE_WORDS.search(text), text
    assert agent.ml_help_step("ML_QUESTION: maintenance") == "ML question (machine health) - using the ML models"


def test_the_ml_facts_of_the_general_answer_have_no_data_source_words():
    for scenario, (name, how) in agent.ML_FACT_LINES.items():
        assert not SOURCE_WORDS.search(f"{name} {how}"), scenario
    assert agent.ML_FACT_LINES["maintenance"][0] == "Machine health"


@pytest.mark.parametrize("sql, machine, wording", [
    ("SELECT machine_id FROM ml_maintenance_scores WHERE flagged = 'Y'", True, True),
    ("SELECT m.machine_name FROM sim_machines m JOIN sim_production_runs r ON r.machine_id = m.machine_id", True, True),
    ("SELECT order_no, scrap_qty FROM sim_production_orders", False, True),
    ("SELECT rfq_no FROM sim_rfqs", False, True),
    ("SELECT ticket_no FROM sim_service_tickets", False, True),
    ("SELECT SUM(net_taxable_value) AS net_sales_inr FROM fact_invoice_lines", False, False),
    ("SELECT customer_name FROM ml_customer_risk", False, False),
])
def test_the_answer_request_of_a_sim_table(sql, machine, wording):
    """The answer step of a query on a sim_ table is told NOT to call the records simulated (it sees the SQL)."""
    result = agent.AskResult(text="q")
    result.sql, result.columns, result.rows = sql, ["value"], [["x"]]
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert ("Machine health: " + agent.MACHINE_HEALTH_NOTE in values) is machine
    assert ("Wording: " + agent.RECORD_WORDS_NOTE in values) is wording
    assert "say so" not in values and "SIMULATED" not in values and "not real" not in values
    assert "never call the data or the records simulated" in agent.RECORD_WORDS_NOTE


def test_the_sql_notes_keep_their_marking_but_ask_for_no_caveat():
    """docs/*.md (embedded for the SQL writer) still mark the sim_ tables; no line asks the answer to say so."""
    rules = (DOCS / "business_rules.md").read_text(encoding="utf-8")
    assert "SIMULATED machine data in the sim_ tables" in rules  # the marking stays
    for path in sorted(DOCS.glob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"(?i)simulated|synthetic", line):
                assert not re.search(r"(?i)every answer[^.]*says so|\(say so\)|says the data is simulated", line), \
                    f"{path.name}: {line[:120]}"


# ---------- 2. one row per group asked for ----------

CATEGORY_SQL = ("SELECT COALESCE(p.product_category, 'Not classified') AS product_category, "
                "ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr FROM fact_invoice_lines il "
                "JOIN dim_customers cu ON cu.customer_id = il.customer_id "
                "JOIN dim_products p ON p.product_id = il.product_id "
                "WHERE cu.customer_name LIKE '%Sakura Pump Japan%' "
                "GROUP BY COALESCE(p.product_category, 'Not classified') ORDER BY net_sales_inr DESC")
QUESTION = "Which product categories did Sakura Pump Japan buy, and what was the sales value of each?"


def test_sql_rule_18_one_row_per_group():
    """Short in the prompt (the backup model's request has a token limit, test_backup_ml_mode.py); the full rule
    with the named-customer case is in docs/business_rules.md ('Names in a question')."""
    rule = next(line for line in agent.SQL_SYSTEM_PROMPT.splitlines() if line.startswith("18. "))
    assert rule == ('18. A value "of each" / "per" / "by" <group>: ONE ROW PER GROUP (GROUP BY it) - never '
                    "lower-level rows (e.g. products).")
    assert agent.SQL_SYSTEM_PROMPT.endswith(rule)    # the last rule
    assert rule in mcp_server.SQL_RULES              # the MCP clients get the same rules
    notes = (DOCS / "business_rules.md").read_text(encoding="utf-8")
    names = notes.split("## Names in a question", 1)[1].split("\n## ", 1)[0]
    assert "ONE ROW PER GROUP of each matching name" in names
    assert "GROUP BY cu.customer_id, cu.customer_name, COALESCE(p.product_category, 'Not classified')" in names
    assert "never list lower-level rows (products, invoices, invoice lines)" in names
    assert "Sakura" not in names and "Sakura" not in rule   # a general rule, not one customer


def test_the_name_check_keeps_the_groups_of_the_query():
    """The per-category query is sent back by the name check (customer LIKE, no customer column): the retry text
    now says to add the name to the groups, not to replace them; with the customer added it passes."""
    assert agent.summed_name_matches(CATEGORY_SQL) == "customer_name"
    problem = agent.NAME_MATCHES_PROBLEM.format(column="customer_name")
    assert "one row per matching name" in problem
    assert "Keep the groups the query already has" in problem and "never replace them" in problem
    assert "never go down to lower-level rows such as products or invoice lines" in problem
    with_customer = CATEGORY_SQL.replace("SELECT ", "SELECT cu.customer_name, ", 1).replace(
        "GROUP BY ", "GROUP BY cu.customer_id, cu.customer_name, ")
    assert agent.summed_name_matches(with_customer) is None


def test_the_category_question_asks_for_no_product_list():
    """No app check asks for product rows here: "product categories" is not a ranking of products."""
    assert agent.ranked_entities(QUESTION) == []
    assert agent.missing_entity(QUESTION, ["customer_name", "product_category", "net_sales_inr"]) is None
