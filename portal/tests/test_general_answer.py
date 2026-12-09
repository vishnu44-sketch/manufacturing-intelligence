"""17-Nov, like ChatGPT: a message that is not about SS Manufacturing's data or documents ("what is the capital of
France", "who are you", "what is GST?") is no longer answered with the fixed REFUSAL_ANSWER. The AI decides: the
router says 'general' (when it runs), or the SQL writer replies GENERAL - then the general_answer step (graph.py)
lets the AI answer it itself, with the chat's earlier questions and answers. Status
'general', no SQL, no rows. NO_SQL (a request to change data or to bend the rules) - 19-Nov - goes to the same call
with the read-only fact (agent.READ_ONLY_NOTE): the AI writes the reply, status 'refused', nothing runs.

The AI is always the fake one of test_agent.py; MySQL and the notes search are faked.
Run with:  python -m pytest -q portal/tests/test_general_answer.py
"""
import json

import pytest
from django.urls import reverse

from portal.lc import graph
from portal.lc.memory import ChatHistory
from portal.models import Question, UserMemory
from portal.rag import agent
from portal.tests.test_agent import ANSWER, GOOD_SQL, PDF_HITS, ROWS, mysql, use_fake_ai, use_pdf_hits  # noqa: F401
from portal.tests.test_chat import make_chat
from portal.tests.test_graph import DATA_START, steps  # noqa: F401
from portal.tests.test_stream import fake_ai, stream

pytestmark = pytest.mark.django_db

PARIS = "The capital of France is Paris."
GST = "GST (Goods and Services Tax) is India's tax on the supply of goods and services."
SIMPLER = "GST is the tax added to the price when something is sold in India."


def general_call(fake):
    """The messages of the general answer call (the last call), as {role, content} dicts."""
    return fake.calls[-1]


# ---------- the AI decides: the SQL writer's GENERAL, or the router's 'general' ----------

def test_an_off_topic_question_gets_a_general_answer_and_no_sql_runs(monkeypatch, mysql, user, steps):
    fake = use_fake_ai(monkeypatch, [("GENERAL", 5000), (PARIS, 400)])

    result = agent.ask("what is the capital of France", user)

    assert steps == DATA_START + ["write_sql", "general_answer"]
    assert result.status == "general" and result.answer == PARIS
    assert result.sql == "" and result.rows == [] and result.sources == [] and mysql.calls == []
    call = general_call(fake)
    assert call[0] == {"role": "system", "content": agent.GENERAL_SYSTEM_PROMPT}
    assert call[-1] == {"role": "user", "content": "what is the capital of France"}
    assert (result.sql_tokens, result.answer_tokens) == (5000, 400)
    assert result.tokens_text == "Tokens used: 5,400 (SQL 5,000 + answer 400)"
    saved = Question.objects.get()
    assert saved.status == "general" and saved.answer == PARIS and saved.sql == "" and saved.rows_count is None
    assert saved.get_status_display() == "General answer"
    assert "Write a general answer (AI)" in [step["label"] for step in result.time_steps]


def test_the_router_can_send_a_question_to_the_general_answer_without_the_sql_call(monkeypatch, mysql, user, steps):
    use_pdf_hits(monkeypatch, PDF_HITS)  # the router runs only when a PDF piece scores high enough
    fake = use_fake_ai(monkeypatch, [("general", 300), (GST, 600)])

    result = agent.ask("what is GST?", user)

    assert steps == ["route", "general_answer"]
    assert result.status == "general" and result.answer == GST and mysql.calls == []
    assert len(fake.calls) == 2 and "general" in fake.calls[0][0]["content"]       # the router knows 'general'
    assert result.tokens_text == "Tokens used: 900 (route 300 + answer 600)"        # no SQL was written


def test_who_are_you_gets_the_app_description_in_the_prompt(monkeypatch, mysql, user):
    about = "I am Manufacturing Intelligence, the assistant of SS Manufacturing."
    fake = use_fake_ai(monkeypatch, ["GENERAL", about])

    result = agent.ask("who are you", user)

    assert result.status == "general" and result.answer == about
    system = general_call(fake)[0]["content"]
    for words in ("SS Manufacturing", "Intelligence Platform", "sales, invoices", "company documents",
                  "ML insights", "sales forecasts", "customers at risk", "customer groups",
                  "bought together", "raw-material reorder plan", "charts and Excel", "SQL page"):
        assert words in system
    assert "unusual invoices" not in system                       # 23-Nov: the unusual invoices are removed
    assert "Never invent numbers or facts about SS Manufacturing" in system


def test_a_follow_up_after_a_general_answer_gets_the_earlier_question_and_answer(monkeypatch, mysql, user):
    chat = make_chat(user, "what is GST?", status="general", sql="", answer=GST, rows_count=None)
    # the rewrite says NEW: the SQL step gets no chat, but the general answer still follows the conversation
    fake = use_fake_ai(monkeypatch, ["NEW", "GENERAL", SIMPLER])

    result = agent.ask("explain it simpler", user, context=ChatHistory.for_chat(chat))

    assert result.status == "general" and result.answer == SIMPLER
    assert general_call(fake)[1:] == [{"role": "user", "content": "what is GST?"},
                                      {"role": "assistant", "content": GST},
                                      {"role": "user", "content": "explain it simpler"}]


def test_a_follow_up_written_out_by_the_rewrite_is_named_in_the_general_prompt(monkeypatch, mysql, user):
    chat = make_chat(user, "what is GST?", status="general", sql="", answer=GST, rows_count=None)
    fake = use_fake_ai(monkeypatch, ["Explain GST in simpler words", "GENERAL", SIMPLER])

    result = agent.ask("explain it simpler", user, context=ChatHistory.for_chat(chat))

    assert result.status == "general" and result.understood_as == "Explain GST in simpler words"
    assert general_call(fake)[-1]["content"] == "explain it simpler\n(Understood as: Explain GST in simpler words)"
    assert "what is GST?" in fake.calls[0][-1]["content"]          # the rewrite saw the general question too


def test_a_general_answer_is_part_of_the_chat_memory(user):
    chat = make_chat(user, "what is GST?", status="general", sql="", answer=GST, rows_count=None)

    assert [m.content for m in ChatHistory.for_chat(chat).messages] == ["what is GST?", GST]


def test_long_earlier_answers_are_cut_for_the_general_prompt(monkeypatch, mysql, user):
    long_answer = "word " * 600
    chat = make_chat(user, "Top customers in Aug 2026?", answer=long_answer)
    fake = use_fake_ai(monkeypatch, ["NEW", "GENERAL", PARIS])

    agent.ask("what is the capital of France", user, context=ChatHistory.for_chat(chat))

    earlier = general_call(fake)[2]["content"]
    assert earlier.endswith(" ...") and len(earlier) <= agent.GENERAL_HISTORY_ANSWER_CHARS + 4
    assert "SELECT" not in json.dumps(general_call(fake)[1:])       # a general answer never sees the SQL


def test_the_general_request_is_only_the_question(monkeypatch, mysql, user):
    fake = use_fake_ai(monkeypatch, ["GENERAL", PARIS])

    agent.ask("what is the capital of France", user)

    assert general_call(fake) == [{"role": "system", "content": agent.GENERAL_SYSTEM_PROMPT},
                                  {"role": "user", "content": "what is the capital of France"}]


# ---------- 19-Nov: the user memory ("Remember that ...", the Memory page) was removed ----------

REMEMBER = "Remember that I only work with export sales"
NO_NOTES = "I can't keep notes between chats - just mention export sales in your question each time."


def test_a_remember_message_takes_the_normal_steps_and_saves_no_memory(monkeypatch, mysql, user, steps):
    fake = use_fake_ai(monkeypatch, [("GENERAL", 400), (NO_NOTES, 300)])

    result = agent.ask(REMEMBER, user)

    assert steps == DATA_START + ["write_sql", "general_answer"]     # no memory step, no shortcut
    assert len(fake.calls) == 2                                       # the SQL call, then the general answer
    assert result.status == "general" and result.answer == NO_NOTES and mysql.calls == []
    saved = Question.objects.get(text=REMEMBER)
    assert saved.status == "general" and saved.total_tokens == 700
    assert not Question.objects.filter(status="memory").exists()
    assert not UserMemory.objects.exists()                            # the old table is kept, nothing is written to it


def test_old_user_memories_never_reach_the_prompts(monkeypatch, mysql, user):
    UserMemory.objects.create(user=user, text="Always answer in short bullet points")  # an old row of the table
    fake = use_fake_ai(monkeypatch, ["GENERAL", PARIS])

    agent.ask("what is the capital of France", user)

    assert "bullet points" not in json.dumps(fake.calls)
    assert general_call(fake)[-1] == {"role": "user", "content": "what is the capital of France"}


def test_the_prompts_no_longer_ask_for_remember_or_forget_replies():
    for text in (agent.SQL_SYSTEM_PROMPT, agent.RETRY_PROMPT, agent.REWRITE_SYSTEM_PROMPT, agent.ROUTE_SYSTEM_PROMPT):
        assert "REMEMBER" not in text and "FORGET" not in text and "update your memory" not in text
    assert "{preferences}" not in agent.SQL_REQUEST + agent.EXPLAIN_REQUEST + agent.DOCS_REQUEST + agent.GENERAL_REQUEST
    assert "keep no notes or preferences between chats" in agent.GENERAL_SYSTEM_PROMPT


@pytest.mark.parametrize("reply", ["REMEMBER: I only work with export sales", "FORGET: export sales",
                                   "<think>a memory</think>\nremember: Show amounts in lakhs"])
def test_an_old_style_remember_or_forget_reply_is_read_as_general(reply):
    assert agent.read_sql_reply(reply) == ("general", "")
    assert agent.read_sql_reply("```sql\nSELECT 1 AS remember FROM dim_calendar\n```") == (
        "sql", "SELECT 1 AS remember FROM dim_calendar")


def test_a_streamed_remember_message_ends_with_a_normal_card(client, monkeypatch, mysql, user):
    client.force_login(user)
    fake_ai(monkeypatch, [("GENERAL", 400), (NO_NOTES, 300)])

    _, events = stream(client, REMEMBER)

    labels = [e["label"] for e in events if e["type"] == "step"]
    assert labels[-2:] == ["Write the SQL (AI)", "Write a general answer (AI)"]   # the normal live steps
    done = events[-1]
    assert done["type"] == "done" and done["card"]["status"] == "general" and done["card"]["answer"] == NO_NOTES
    assert not Question.objects.filter(status="memory").exists() and not UserMemory.objects.exists()


def test_the_memory_endpoints_are_gone(client, user):
    client.force_login(user)
    for address in ("/api/memories", "/api/memories/delete-all", "/api/memories/1/delete"):
        assert client.get(address).status_code == 404
        assert client.post(address, {}).status_code in (403, 404)    # a POST without the CSRF token, or 404


# ---------- what stays as it was ----------

READ_ONLY_REPLY = ("I can't delete invoices - this app can only read SS Manufacturing's data, never change it. "
                   "I can show you the old invoices instead, e.g. \"List the invoices before Apr 2025\".")


def test_a_request_to_delete_data_gets_an_ai_written_read_only_reply(monkeypatch, mysql, user, steps):
    """19-Nov: "Delete all old invoices" got the fixed REFUSAL_ANSWER ("I can only answer questions about SS
    Manufacturing data."). NO_SQL now goes to the general answer call with the read-only fact: the AI writes the
    reply, status stays 'refused', nothing runs on MySQL."""
    fake = use_fake_ai(monkeypatch, ["NO_SQL", READ_ONLY_REPLY])

    result = agent.ask("Delete all old invoices", user)

    assert steps == DATA_START + ["write_sql", "general_answer"]
    assert result.status == "refused" and result.answer == READ_ONLY_REPLY
    assert result.sql == "" and result.rows == [] and mysql.calls == []
    assert general_call(fake) == [{"role": "system", "content": agent.GENERAL_SYSTEM_PROMPT},
                                  {"role": "user", "content": "Delete all old invoices" + agent.READ_ONLY_NOTE}]
    saved = Question.objects.get()
    assert saved.status == "refused" and saved.answer == READ_ONLY_REPLY and saved.sql == ""


def test_the_general_prompt_knows_the_app_is_read_only():
    prompt = agent.GENERAL_SYSTEM_PROMPT
    assert "This app is read-only: it can only read SS Manufacturing's data, never change, add or delete it" in prompt
    assert "offer what you can do instead" in prompt and "never say you changed any data" in prompt
    assert "nothing ran and no data changed" in agent.READ_ONLY_NOTE


def test_an_off_topic_question_gets_no_read_only_note(monkeypatch, mysql, user, steps):
    """GENERAL (off-topic) is answered as before: no read-only note, status 'general'."""
    fake = use_fake_ai(monkeypatch, ["GENERAL", "Paris."])

    result = agent.ask("what is the capital of France", user)

    assert result.status == "general" and result.answer == "Paris."
    assert agent.READ_ONLY_NOTE not in general_call(fake)[-1]["content"]


def test_a_data_question_still_goes_the_sql_way(monkeypatch, mysql, user, steps):
    mysql.results = [ROWS]
    fake = use_fake_ai(monkeypatch, [GOOD_SQL, ANSWER])

    result = agent.ask("Top customers in Aug 2026?", user)

    assert steps == DATA_START + ["write_sql", "check_sql", "run_sql", "explain"]
    assert result.status == "ok" and result.answer == ANSWER and len(mysql.calls) == 1
    assert all(call[0]["content"] != agent.GENERAL_SYSTEM_PROMPT for call in fake.calls)


@pytest.mark.parametrize("reply, kind", [
    ("GENERAL", "general"),
    ("general", "general"),
    ("`GENERAL`", "general"),
    ("<think>not about the business</think>\nGENERAL", "general"),
    ("NO_SQL", "no_sql"),
    ("GENERAL or NO_SQL", "no_sql"),                                 # unsure: the safe refusal wins
    ("```sql\nSELECT 'GENERAL' AS x FROM dim_customers\n```", "sql"),
])
def test_the_sql_writers_general_reply_is_read(reply, kind):
    assert agent.read_sql_reply(reply)[0] == kind


@pytest.mark.parametrize("reply, route", [("general", "general"), ("General.", "general"), ("data", "data"),
                                          ("documents", "documents"), ("", "data")])
def test_the_routers_general_reply_is_read(reply, route):
    assert agent.read_route_reply(reply) == route


def test_the_prompts_know_the_general_kind():
    assert "C) the single word GENERAL" in agent.SQL_SYSTEM_PROMPT
    assert "NO_DATA / GENERAL / NO_SQL" in agent.RETRY_PROMPT
    assert "- general:" in agent.ROUTE_SYSTEM_PROMPT and "both or general" in agent.ROUTE_REQUEST


# ---------- the card, the stream and the step label ----------

def test_the_step_label_exists():
    assert ("general", "Write a general answer (AI)") in agent.STEP_NAMES
    assert graph.NODE_LABELS["general_answer"] == "Write a general answer (AI)"


def test_the_card_of_a_general_answer(client, monkeypatch, mysql, user):
    client.force_login(user)
    use_fake_ai(monkeypatch, [("GENERAL", 5000), (PARIS, 400)])

    r = client.post(reverse("api_ask"), data=json.dumps({"question": "what is the capital of France", "chat_id": None}),
                    content_type="application/json")

    card = r.json()["card"]
    assert card["status"] == "general" and card["answer"] == PARIS
    assert card["has_rows"] is False and card["sql"] == "" and card["rows_url"] == "" and card["chart_kind"] == ""
    assert card["sources"] == []
    assert card["token_notice"].startswith("This question used 5,400 tokens (SQL 5,000 + answer 400)")


def test_a_general_answer_is_streamed_with_its_own_step(client, monkeypatch, mysql, user):
    client.force_login(user)
    fake = fake_ai(monkeypatch, [("GENERAL", 5000), (PARIS, 400)])

    _, events = stream(client, "what is the capital of France")

    labels = [e["label"] for e in events if e["type"] == "step"]
    assert labels[-2:] == ["Write the SQL (AI)", "Write a general answer (AI)"]
    assert "".join(e["text"] for e in events if e["type"] == "token") == PARIS
    assert fake.streamed == [2]                                    # only the general answer is streamed
    assert events[-1]["card"]["status"] == "general"
    assert Question.objects.get().status == "general"
