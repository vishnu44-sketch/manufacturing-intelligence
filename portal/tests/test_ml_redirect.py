"""23-Nov: an ML question asked in the Assistant is sent to ML Insights.

The AI decides it, in the SQL call it makes anyway (no extra call): only the Assistant's SQL request gets
agent.ML_QUESTION_NOTE after the question, and the reply "ML_QUESTION: <topic>" ends the question with the fixed answer
"This is a machine-learning question (...). Please ask it in ML Insights ..." - status 'to_ml', no SQL run, no rows,
no answer call. The card's "Ask in ML Insights" button is checked in AnswerCard.test.tsx.
- a SQL reply (past actual data: "which customers stopped buying in the last 3 months") is answered as before;
- an ML Insights chat (mode 'ml') never gets the note and answers as before (a stray ML_QUESTION there is a try
  without SQL); neither does the MCP server (agent.ask(to_ml_insights=False));
- a follow-up is written out first (the rewrite), then the SQL call decides; the card asks the full question;
- the streamed Ask page ends with the done event and the same card.

The AI is the fake one of test_agent.py; MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_ml_redirect.py
"""
import json

import pytest
from django.urls import reverse

from portal import api
from portal.models import Question
from portal.rag import agent
from portal.tests.test_agent import ANSWER, GOOD_SQL, ROWS, earlier, mysql, use_fake_ai  # noqa: F401
from portal.tests.test_stream import fake_ai, kinds, signed_in, stream  # noqa: F401

pytestmark = pytest.mark.django_db

PUMPS = "how many coolant pumps will be sold in next 6 months"
FORECAST_ANSWER_TEXT = ("This is a machine-learning question (sales forecast). Please ask it in ML Insights, where the "
                        "answers come from the ML models.")


def sql_request(fake, call=0):
    """The human message of the SQL call (the request with the question)."""
    return fake.calls[call][1]["content"]


# ---------- reading the reply ----------

@pytest.mark.parametrize("reply, topic", [
    ("ML_QUESTION: forecast", "forecast"),
    ("ML_QUESTION: risk", "risk"),
    ("ML_QUESTION: segments", "segments"),
    ("ML_QUESTION: cross-sell", "cross-sell"),
    ("ML_QUESTION: pairs", "cross-sell"),             # 25-Nov: the old kind word still finds the cross-sell
    ("ML_QUESTION: products bought together", "cross-sell"),
    ("ML_QUESTION: what to suggest to customers who buy a product", "cross-sell"),
    ("ML_QUESTION: upsell", "cross-sell"),
    ("ML_QUESTION: reorder", "reorder"),
    ("ml_question: customers who might stop buying", "risk"),
    ("ML_QUESTION: stock run-out / days left", "reorder"),
    ("ML_QUESTION: runout", "reorder"),              # 25-Nov: the old kind word still finds the reorder plan
    ("ML_QUESTION: raw material use", "reorder"),
    ("<think>future units?</think>\nML_QUESTION: forecast", "forecast"),
    ("ML_QUESTION", ""),
])
def test_the_ml_question_reply_is_read_with_its_topic(reply, topic):
    assert agent.read_sql_reply(reply) == ("ml_question", "")
    assert agent.ml_question_topic(reply) == topic


def test_a_reply_with_sql_is_never_an_ml_question():
    assert agent.read_sql_reply(GOOD_SQL)[0] == "sql"
    assert agent.read_sql_reply("ML_QUESTION: forecast\n" + GOOD_SQL)[0] == "sql"


def test_the_note_is_short_and_names_every_ml_topic():
    note = agent.ML_QUESTION_NOTE
    assert len(note) < 500                                 # about 100 tokens, on the Assistant's SQL call only
    for word in ("ML_QUESTION:", "forecast", "risk", "segments", "cross-sell", "reorder", "already happened"):
        assert word in note
    assert "ML_QUESTION" not in agent.SQL_SYSTEM_PROMPT    # never in the system prompt (ML Insights shares it)
    assert "ML_QUESTION" not in agent.ML_MODE_NOTE


def test_the_note_names_the_5_ml_result_kinds_by_meaning():
    """23-Nov (local model): "which products do customers usually buy together with GCI TX-675?" was answered in the
    Assistant from ml_product_pairs (25-Nov: now ml_cross_sell) - each kind now has its meaning next to its reply word."""
    note = agent.ML_QUESTION_NOTE
    for kind, meaning in (("forecast", "what will sell"), ("risk", "who might stop buying"),
                          ("segments", "customer groups"), ("cross-sell", "what is bought with a product"),
                          ("reorder", "raw materials to reorder or running out")):
        assert f"{kind}: {meaning}" in note
    assert "ml_ table" in note and "past period" in note


# ---------- the Assistant ----------

def test_an_ml_question_in_the_assistant_gets_the_ml_insights_answer_and_nothing_runs(monkeypatch, mysql, user):
    fake = use_fake_ai(monkeypatch, [("ML_QUESTION: forecast", 3000)])

    result = agent.ask(PUMPS, user)

    assert sql_request(fake).endswith(agent.ML_QUESTION_NOTE)     # the Assistant's SQL request has the rule
    assert len(fake.calls) == 1                                  # the SQL call only: no answer call
    assert mysql.calls == []                                     # no SQL ran
    assert result.status == "to_ml" and result.answer == FORECAST_ANSWER_TEXT
    assert result.sql == "" and result.rows == [] and result.sources == []
    saved = Question.objects.get()
    assert saved.status == "to_ml" and saved.answer == FORECAST_ANSWER_TEXT
    assert saved.sql == "" and saved.rows_count is None and saved.sql_tokens == 3000   # the SQL call is counted
    assert saved.get_status_display() == "Ask in ML Insights"


@pytest.mark.parametrize("reply, topic", [("ML_QUESTION: risk", "customers at risk"),
                                          ("ML_QUESTION: segments", "customer groups"),
                                          ("ML_QUESTION: cross-sell", "cross-sell suggestions"),
                                          ("ML_QUESTION: pairs", "cross-sell suggestions"),
                                          ("ML_QUESTION: reorder", "raw-material reorder plan")])
def test_the_answer_names_what_kind_of_ml_question_it_is(monkeypatch, mysql, user, reply, topic):
    use_fake_ai(monkeypatch, [reply])

    result = agent.ask("which customers might stop buying", user)

    assert result.status == "to_ml" and f"({topic})" in result.answer and "ML Insights" in result.answer


@pytest.mark.parametrize("question, reply, topic", [
    ("which products do customers usually buy together with GCI TX-675?", "ML_QUESTION: cross-sell",
     "cross-sell suggestions"),
    ("what else goes in the same basket as coolant pumps?", "ML_QUESTION: products bought together",
     "cross-sell suggestions"),
    # 25-Nov: the ML Insights ready question (no pair / together / basket word)
    ("What should we suggest to customers who buy FG00006?", "ML_QUESTION: suggestions with a product",
     "cross-sell suggestions"),
    ("what kind of customer group is Sakura Pump in?", "ML_QUESTION: segments", "customer groups"),
    ("which of our customers look likely to leave us?", "ML_QUESTION: customer risk", "customers at risk"),
    ("when will we run short of RM0021?", "ML_QUESTION: reorder", "raw-material reorder plan"),
    ("which raw materials should we order now?", "ML_QUESTION: raw materials to reorder", "raw-material reorder plan"),
    ("how much should we make next quarter?", "ML_QUESTION: forecast", "sales forecast"),
])
def test_ml_result_questions_in_other_words_go_to_ml_insights(monkeypatch, mysql, user, question, reply, topic):
    """The AI decides by meaning (the note names each kind); whatever words the question uses, the reply
    "ML_QUESTION: <kind>" sends it to ML Insights - nothing runs, no answer call."""
    fake = use_fake_ai(monkeypatch, [reply])

    result = agent.ask(question, user)

    assert sql_request(fake).endswith(agent.ML_QUESTION_NOTE) and len(fake.calls) == 1 and mysql.calls == []
    assert result.status == "to_ml" and f"({topic})" in result.answer


def test_what_a_customer_bought_with_a_product_on_an_order_is_answered_here(monkeypatch, mysql, user):
    """Actual orders (what already happened) stay in the Assistant: the AI writes SQL and it is answered as before."""
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask("what did Sakura Pump buy together with GCI TX-675 on their last order?", user)

    assert sql_request(fake).endswith(agent.ML_QUESTION_NOTE)
    assert result.status == "ok" and result.answer == ANSWER and len(mysql.calls) == 1


def test_an_ml_question_reply_without_a_topic_still_sends_it_to_ml_insights(monkeypatch, mysql, user):
    use_fake_ai(monkeypatch, ["ML_QUESTION"])

    result = agent.ask(PUMPS, user)

    assert result.status == "to_ml" and result.answer == agent.ML_REDIRECT_ANSWER_PLAIN


@pytest.mark.parametrize("question", ["which customers stopped buying in the last 3 months", "sales last month",
                                      "top customers this year", "stock on 31-Oct-2026"])
def test_past_data_answered_with_sql_is_answered_as_before(monkeypatch, mysql, user, question):
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask(question, user)

    assert sql_request(fake).endswith(agent.ML_QUESTION_NOTE)   # the rule is there; the AI wrote SQL
    assert result.status == "ok" and result.answer == ANSWER and len(mysql.calls) == 1
    assert Question.objects.get().status == "ok"


def test_a_follow_up_is_written_out_first_and_the_card_asks_the_full_question(monkeypatch, mysql, user):
    full = "How many coolant pumps will be sold in the next 3 months?"
    fake = use_fake_ai(monkeypatch, [full, "ML_QUESTION: forecast"])
    chat = [earlier("how many coolant pumps were sold last month", answer="1,240 coolant pumps.")]

    result = agent.ask("and in the next 3 months?", user, context=chat)

    assert len(fake.calls) == 2                                  # the rewrite, then the SQL call
    assert f"(Written out in full: {full})" in sql_request(fake, 1)
    assert sql_request(fake, 1).endswith(agent.ML_QUESTION_NOTE)
    assert result.status == "to_ml" and result.understood_as == full and mysql.calls == []
    card = api._card(Question.objects.get())
    assert card["understood_as"] == full and card["text"] == "and in the next 3 months?"   # the button asks `full`


# ---------- ML Insights and the MCP server: as before ----------

def test_ml_insights_never_gets_the_rule_and_answers_as_before(monkeypatch, mysql, user):
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask(PUMPS, user, mode="ml")

    assert "ML_QUESTION" not in sql_request(fake) and agent.ML_MODE_NOTE in sql_request(fake)
    assert "ML_QUESTION" not in fake.calls[0][0]["content"]
    assert result.status == "ok" and result.answer == ANSWER


def test_a_stray_ml_question_reply_in_ml_insights_is_a_try_without_sql(monkeypatch, mysql, user):
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, ["ML_QUESTION: forecast", GOOD_SQL, ANSWER])

    result = agent.ask(PUMPS, user, mode="ml")

    assert result.status == "ok" and result.tries == 2 and len(fake.calls) == 3
    assert "your reply had no SQL" in fake.calls[1][-1]["content"]


def test_the_mcp_server_answers_an_ml_question_itself(monkeypatch, mysql, user):
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask(PUMPS, user, to_ml_insights=False)

    assert "ML_QUESTION" not in sql_request(fake)
    assert result.status == "ok" and result.answer == ANSWER


# ---------- the pages ----------

def test_the_streamed_assistant_ends_with_the_done_event_and_the_ml_insights_card(monkeypatch, mysql, signed_in):
    fake = fake_ai(monkeypatch, [("ML_QUESTION: forecast", 3000)])

    r, events = stream(signed_in, PUMPS)

    assert r.status_code == 200
    assert kinds(events) == ["step", "done"]                     # no answer text streamed, then the card
    assert events[-1]["type"] == "done"
    card = events[-1]["card"]
    assert card["status"] == "to_ml" and card["answer"] == FORECAST_ANSWER_TEXT
    assert card["has_rows"] is False and card["sql"] == "" and card["rows_url"] == "" and card["sources"] == []
    assert events[-1]["chat"]["mode"] == ""                      # asked in the Assistant
    assert mysql.calls == [] and len(fake.calls) == 1


def test_the_plain_api_ask_gives_the_same_card(monkeypatch, mysql, signed_in):
    use_fake_ai(monkeypatch, ["ML_QUESTION: risk"])

    r = signed_in.post(reverse("api_ask"), data=json.dumps({"question": "which customers might stop buying",
                                                            "chat_id": None}), content_type="application/json")

    card = r.json()["card"]
    assert r.status_code == 200 and card["status"] == "to_ml" and "(customers at risk)" in card["answer"]


# ---------- the SQL request's notes ----------

def test_the_assistant_request_has_no_give_the_actual_sales_instead_note(monkeypatch):
    """question_notes.forecast_scope_line says "no forecast of units: give the actual sales instead" - in the Assistant
    such a question goes to ML Insights (the local model followed that line and answered it here), so the request with
    the ML_QUESTION rule does not get it; ML Insights still does."""
    from portal import question_notes as qn
    monkeypatch.setattr(qn, "forecast_scope_line", lambda question, today, end_of_data: "- SCOPE LINE")
    monkeypatch.setattr(agent, "today", lambda: __import__("datetime").date(2026, 11, 23))
    values = {"earlier": "", "question": PUMPS}

    assistant = qn.with_notes("sql", {**values, "question": PUMPS + agent.ML_QUESTION_NOTE})
    ml_insights = qn.with_notes("sql", {**values, "question": PUMPS + agent.ML_MODE_NOTE})

    assert "SCOPE LINE" not in assistant["earlier"]
    assert "SCOPE LINE" in ml_insights["earlier"]
