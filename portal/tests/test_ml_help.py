"""09-Dec: ML Insights is merged into the Assistant - ONE chat answers general, document, data and ML questions.

The AI still decides whether a question is an ML question, in the SQL call it makes anyway: a question without the
ML help gets agent.ML_QUESTION_NOTE after the question, and the reply "ML_QUESTION: <kind>" no longer sends it to ML
Insights (status 'to_ml', 23-Nov to 08-Dec). The same question is asked again at once WITH the ML help (lc/graph.py
ml_help -> search_notes): ML_SEARCH_K + ml_notes, every ml_ table in the schema, ML_MODE_NOTE after the question, the
backup model's ML values - what an ML Insights chat got. AskResult.ml_help says so; the chat's mode is not changed.
- only an ML question pays the one more SQL call; a data or general question costs what it cost before;
- it never loops: with the ML help the request has ML_MODE_NOTE (never ML_QUESTION_NOTE) and a stray ML_QUESTION
  reply is a try without SQL (the old handling: another try, then the "3 tries" answer);
- tries, tokens and seconds count both passes;
- an old ML Insights chat (mode 'ml') answers as before; the MCP server answers like the Assistant;
- the streamed Ask page shows the step "ML question (<kind>) - using the ML models" (agent.ml_help_step).

The AI is the fake one of test_agent.py; MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_ml_help.py
"""
import json
from decimal import Decimal

import pytest
from django.urls import reverse

from portal import mcp_server
from portal import question_notes as qn
from portal.models import Question
from portal.rag import agent, warehouse
from portal.tests.test_agent import ANSWER, GOOD_SQL, ROWS, earlier, mysql, use_fake_ai  # noqa: F401
from portal.tests.test_graph import DATA_START, steps  # noqa: F401
from portal.tests.test_ml_questions import ALLOWED, ML_TABLES
from portal.tests.test_stream import fake_ai, kinds, signed_in, stream  # noqa: F401

pytestmark = pytest.mark.django_db

RISK = "Which customers might stop buying from us?"
RISK_SQL = ("```sql\nSELECT r.customer_name, r.risk_score, r.risk_level FROM ml_customer_risk r\n"
            "ORDER BY r.risk_score DESC\nLIMIT 10\n```")
RISK_ROWS = {"columns": ["customer_name", "risk_score", "risk_level"],
             "rows": [["Aurora Fluid Power Limited", Decimal("0.91"), "High"],
                      ["Meridian Hydraulics Limited", Decimal("0.74"), "High"]],
             "truncated": False}
RISK_ANSWER = "Aurora Fluid Power Limited has the highest risk of stopping (0.91), then Meridian Hydraulics Limited."
SCHEMA = "\n".join(f"{table}: {table}_key, name" for table in sorted(ALLOWED))
ML_HELP_NODES = ["write_sql", "ml_help", "search_notes", "pick_schema"]   # the first SQL call, then the ML help


@pytest.fixture
def gold(monkeypatch, mysql):
    """The fake MySQL with every ss_gold table, the ml_ tables too; the notes searches are recorded (top_k)."""
    monkeypatch.setattr(warehouse, "allowed_tables", lambda: ALLOWED)
    monkeypatch.setattr(warehouse, "schema_text", lambda: SCHEMA)
    mysql.searched = []
    search = agent.search
    monkeypatch.setattr(agent, "search", lambda question, top_k=5: mysql.searched.append(top_k) or search(question, top_k))
    return mysql


def sql_requests(fake):
    """The user messages of the SQL calls, in order."""
    return [call[-1]["content"] for call in fake.calls if call[0]["content"] == agent.SQL_SYSTEM_PROMPT]


def ml_columns_shown(request):
    return {table for table in ML_TABLES if f"{table}: {table}_key" in request}


# ---------- the note and the reply ----------

def test_the_note_no_longer_sends_anything_to_ml_insights():
    note = agent.ML_QUESTION_NOTE
    assert "ML Insights" not in note and "(for ML Insights)" not in note
    assert len(note) < 500                                 # about 100 tokens, only on a request without the ML help
    for word in ("ML_QUESTION: <kind>", "forecast", "risk", "segments", "cross-sell", "reorder", "maintenance",
                 "already happened"):
        assert word in note
    for kind, meaning in (("forecast", "what will sell"), ("risk", "who might stop buying"),
                          ("segments", "customer groups"), ("cross-sell", "what is bought with a product"),
                          ("reorder", "raw materials to reorder or running out"),
                          ("maintenance", "machine faults")):   # 09-Dec: the simulated machine data
        assert f"{kind}: {meaning}" in note
    assert "ML_QUESTION" not in agent.SQL_SYSTEM_PROMPT    # never in the system prompt
    assert "ML_QUESTION" not in agent.ML_MODE_NOTE and "ML Insights" not in agent.ML_MODE_NOTE


@pytest.mark.parametrize("reply, topic", [
    ("ML_QUESTION: forecast", "forecast"),
    ("ML_QUESTION: risk", "risk"),
    ("ML_QUESTION: segments", "segments"),
    ("ML_QUESTION: cross-sell", "cross-sell"),
    ("ML_QUESTION: pairs", "cross-sell"),             # 25-Nov: the old kind word still finds the cross-sell
    ("ML_QUESTION: products bought together", "cross-sell"),
    ("ML_QUESTION: upsell", "cross-sell"),
    ("ML_QUESTION: reorder", "reorder"),
    ("ml_question: customers who might stop buying", "risk"),
    ("ML_QUESTION: stock run-out / days left", "reorder"),
    ("ML_QUESTION: runout", "reorder"),              # 25-Nov: the old kind word still finds the reorder plan
    ("ML_QUESTION: maintenance", "maintenance"),     # 09-Dec: machine health (simulated machine data)
    ("ML_QUESTION: machine faults / tool wear", "maintenance"),
    ("ML_QUESTION: what the machine was producing at the fault", "maintenance"),   # never the sales forecast
    ("ML_QUESTION: machine learning sales forecast", "forecast"),
    ("<think>future units?</think>\nML_QUESTION: forecast", "forecast"),
    ("ML_QUESTION", ""),
])
def test_the_ml_question_reply_is_read_with_its_kind(reply, topic):
    assert agent.read_sql_reply(reply) == ("ml_question", "")
    assert agent.ml_question_topic(reply) == topic


def test_a_reply_with_sql_is_never_an_ml_question():
    assert agent.read_sql_reply(GOOD_SQL)[0] == "sql"
    assert agent.read_sql_reply("ML_QUESTION: forecast\n" + GOOD_SQL)[0] == "sql"


@pytest.mark.parametrize("reply, label", [
    ("ML_QUESTION: forecast", "ML question (sales forecast) - using the ML models"),
    ("ML_QUESTION: risk", "ML question (customers at risk) - using the ML models"),
    ("ML_QUESTION: reorder", "ML question (raw-material reorder plan) - using the ML models"),
    ("ML_QUESTION: maintenance", "ML question (machine health, simulated data) - using the ML models"),
    ("ML_QUESTION", "ML question - using the ML models"),
    ("", "ML question - using the ML models"),
])
def test_the_ml_help_step_names_the_kind(reply, label):
    assert agent.ml_help_step(reply) == label


def test_is_ml_mode_is_the_old_ml_chat_or_the_ml_help():
    assert not agent.is_ml_mode(agent.AskResult(text="q"))
    assert agent.is_ml_mode(agent.AskResult(text="q", mode="ml"))
    assert agent.is_ml_mode(agent.AskResult(text="q", ml_help=True))


# ---------- the Assistant: an ML question gets the ML help ----------

def test_an_ml_question_is_asked_again_with_the_ml_help_and_answered(monkeypatch, gold, user, steps):
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, [("ML_QUESTION: risk", 3000), (RISK_SQL, 4000), (RISK_ANSWER, 800)])

    result = agent.ask(RISK, user)

    assert steps == DATA_START + ML_HELP_NODES + ["write_sql", "check_sql", "run_sql", "explain"]
    assert len(fake.calls) == 3                                      # exactly ONE more SQL call, then the answer
    first, again = sql_requests(fake)
    assert first.endswith(f"Question: {RISK}{agent.ML_QUESTION_NOTE}")      # the AI decided it
    assert again.endswith(f"Question: {RISK}{agent.ML_MODE_NOTE}")          # the ML help, as an ML Insights chat
    assert "ML_QUESTION" not in again and ml_columns_shown(again) == ML_TABLES
    assert len(fake.calls[1]) == 2                                   # a fresh request: no earlier try in it
    assert gold.searched == [agent.TOP_K, agent.ML_SEARCH_K]        # the ML help searches wider
    assert len(gold.calls) == 1 and "ml_customer_risk" in gold.calls[0]
    assert result.status == "ok" and result.answer == RISK_ANSWER and result.ml_help and result.mode == ""
    assert result.tries == 2 and result.sql_tokens == 7000 and result.answer_tokens == 800   # both SQL calls count
    assert result.time_steps[[s["label"] for s in result.time_steps].index("Write the SQL (AI)")]["note"] == "2 tries"
    saved = Question.objects.get()
    assert saved.status == "ok" and "ml_customer_risk" in saved.sql and saved.rows_count == 2
    assert saved.sql_tokens == 7000 and saved.total_tokens == 7800 and saved.tries == 2
    assert abs(sum(saved.step_secs.values()) - saved.secs) < 0.02           # the seconds still add up


def test_the_ml_help_gets_the_backup_models_ml_values(monkeypatch, gold, user):
    asked = []
    backup_ml_hits = agent.backup_ml_hits
    monkeypatch.setattr(agent, "backup_ml_hits", lambda hits, question: asked.append(question)
                        or backup_ml_hits(hits, question))
    gold.results = [RISK_ROWS]
    use_fake_ai(monkeypatch, ["ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])

    agent.ask(RISK, user)

    assert asked == [RISK]                                           # only for the ML help's request


def test_a_stray_ml_question_reply_with_the_ml_help_is_a_try_without_sql(monkeypatch, gold, user, steps):
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, ["ML_QUESTION: risk", "ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])

    result = agent.ask(RISK, user)

    assert steps.count("ml_help") == 1                              # never asked again a second time
    assert steps == DATA_START + ML_HELP_NODES + ["write_sql", "retry", "write_sql", "check_sql", "run_sql",
                                                  "explain"]
    assert "your reply had no SQL" in fake.calls[2][-1]["content"]
    assert result.status == "ok" and result.tries == 3 and len(fake.calls) == 4


def test_an_ml_help_that_never_writes_sql_ends_with_the_3_tries_answer(monkeypatch, gold, user, steps):
    fake = use_fake_ai(monkeypatch, ["ML_QUESTION: risk"] * (1 + agent.MAX_TRIES))

    result = agent.ask(RISK, user)

    assert steps.count("ml_help") == 1 and steps[-1] == "failed"
    assert len(fake.calls) == 1 + agent.MAX_TRIES and gold.calls == []
    assert result.status == "error" and result.answer == agent.FAILED_ANSWER and result.tries == 1 + agent.MAX_TRIES
    assert Question.objects.get().status == "error"                  # never 'to_ml' any more


def test_a_data_question_costs_what_it_cost_before(monkeypatch, gold, user, steps):
    gold.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask("which customers stopped buying in the last 3 months", user)

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "explain"]
    assert len(fake.calls) == 2 and gold.searched == [agent.TOP_K]
    assert sql_requests(fake)[0].endswith(agent.ML_QUESTION_NOTE)  # the rule is there; the AI wrote SQL
    assert result.status == "ok" and not result.ml_help and result.tries == 1


def test_a_general_question_costs_what_it_cost_before(monkeypatch, gold, user, steps):
    fake = use_fake_ai(monkeypatch, ["GENERAL", "Paris."])

    result = agent.ask("what is the capital of France", user)

    assert steps == DATA_START + ["write_sql", "general_answer"] and len(fake.calls) == 2
    assert result.status == "general" and not result.ml_help


def test_a_follow_up_is_written_out_first_then_gets_the_ml_help(monkeypatch, gold, user):
    full = "Which customers might stop buying from us in the next 3 months?"
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, [full, "ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])
    chat = [earlier("which customers stopped buying last month", answer="Two customers.")]

    result = agent.ask("and in the next 3 months?", user, context=chat)

    first, again = sql_requests(fake)
    assert f"(Written out in full: {full})" in first and f"(Written out in full: {full})" in again
    assert again.endswith(agent.ML_MODE_NOTE)
    assert result.status == "ok" and result.ml_help and result.understood_as == full


# ---------- old ML Insights chats and the MCP server ----------

def test_an_old_ml_insights_chat_answers_as_before(monkeypatch, gold, user, steps):
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, [RISK_SQL, RISK_ANSWER])

    result = agent.ask(RISK, user, mode="ml")

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "explain"]
    request = sql_requests(fake)[0]
    assert "ML_QUESTION" not in request and request.endswith(agent.ML_MODE_NOTE)
    assert gold.searched == [agent.ML_SEARCH_K]
    assert result.status == "ok" and result.mode == "ml" and not result.ml_help and len(fake.calls) == 2


def test_a_stray_ml_question_reply_in_an_old_ml_chat_is_a_try_without_sql(monkeypatch, gold, user, steps):
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, ["ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])

    result = agent.ask(RISK, user, mode="ml")

    assert "ml_help" not in steps
    assert result.status == "ok" and result.tries == 2 and len(fake.calls) == 3
    assert "your reply had no SQL" in fake.calls[1][-1]["content"]


def test_the_mcp_server_gets_the_ml_help_too(monkeypatch, gold):
    gold.results = [RISK_ROWS]
    fake = use_fake_ai(monkeypatch, ["ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])

    answer = mcp_server.ask(RISK)

    first, again = sql_requests(fake)
    assert first.endswith(agent.ML_QUESTION_NOTE) and again.endswith(agent.ML_MODE_NOTE)
    assert answer["status"] == "ok" and answer["answer"] == RISK_ANSWER and "ml_customer_risk" in answer["sql"]
    assert answer["row_count"] == 2


# ---------- the pages ----------

def test_the_stream_shows_the_ml_help_step_then_the_answer(monkeypatch, gold, signed_in):
    gold.results = [RISK_ROWS]
    fake = fake_ai(monkeypatch, [("ML_QUESTION: risk", 3000), (RISK_SQL, 4000), (RISK_ANSWER, 800)])

    r, events = stream(signed_in, RISK)

    assert r.status_code == 200 and kinds(events) == ["step", "token", "done"]
    labels = [event["label"] for event in events if event["type"] == "step"]
    ml_step = labels.index("ML question (customers at risk) - using the ML models")
    sql_step = dict(agent.STEP_NAMES)["sql_ai"]
    assert labels[ml_step - 1] == sql_step and labels.count(sql_step) == 2   # no "try 2": a fresh set of tries
    assert labels[ml_step + 1] == dict(agent.STEP_NAMES)["search"]          # the notes search again
    card = events[-1]["card"]
    assert card["status"] == "ok" and card["answer"] == RISK_ANSWER and card["has_rows"] is True
    assert events[-1]["chat"]["mode"] == ""                                 # an Assistant chat
    assert len(fake.calls) == 3


def test_the_plain_api_ask_answers_an_ml_question_in_an_assistant_chat(monkeypatch, gold, signed_in):
    gold.results = [RISK_ROWS]
    use_fake_ai(monkeypatch, ["ML_QUESTION: risk", RISK_SQL, RISK_ANSWER])

    r = signed_in.post(reverse("api_ask"), data=json.dumps({"question": RISK, "chat_id": None}),
                       content_type="application/json")

    assert r.status_code == 200 and r.json()["card"]["status"] == "ok" and r.json()["chat"]["mode"] == ""


def test_an_old_to_ml_answer_still_shows(user):
    saved = Question.objects.create(user=user, text=RISK, status="to_ml", answer="Please ask it in ML Insights.")
    assert saved.get_status_display() == "Ask in ML Insights"


# ---------- the SQL request's notes ----------

def test_the_request_with_the_ml_question_rule_has_no_give_the_actual_sales_instead_note(monkeypatch):
    """question_notes.forecast_scope_line says "no forecast of units: give the actual sales instead" - a request with
    the ML_QUESTION rule must not get it (the local model followed that line and answered without the ML help); the
    ML help's request does."""
    monkeypatch.setattr(qn, "forecast_scope_line", lambda question, today, end_of_data: "- SCOPE LINE")
    monkeypatch.setattr(agent, "today", lambda: __import__("datetime").date(2026, 11, 23))
    question = "how many coolant pumps will be sold in next 6 months"
    values = {"earlier": "", "question": question}

    first = qn.with_notes("sql", {**values, "question": question + agent.ML_QUESTION_NOTE})
    ml_help = qn.with_notes("sql", {**values, "question": question + agent.ML_MODE_NOTE})

    assert "SCOPE LINE" not in first["earlier"]
    assert "SCOPE LINE" in ml_help["earlier"]
