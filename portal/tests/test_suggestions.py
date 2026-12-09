"""10-Dec: every question the app suggests comes from the AI (portal/suggestions.py) - none is written in the code.

- followups_for / POST /api/questions/<id>/followups: 3 questions to ask next under an answer, ONE AI call, kept with
  the answer (asked again: no AI call); only the asker's own answer makes a call; no AI answer -> a friendly error
- make_today / GET /api/suggestions: the day's starter, ML and example questions, ONE AI call a day, kept; the page
  gets the newest day at once and today's is made in the background
- the AI's lines are cleaned (bullets, numbers, quotes) and checked (length, no SQL / links, never the question again)
- no fixed question is left in the code
"""
import datetime
import pathlib
from types import SimpleNamespace

import pytest

from portal import api, services, suggestions
from portal.models import Conversation, DailySuggestions, Question
from portal.rag import agent

from portal.tests.test_views_ask import api_get

ENTRY = SimpleNamespace(model="openai/gpt-oss-120b", label="Groq gpt-oss-120b", id="groq")
DAY = datetime.date(2026, 12, 10)


class FakeAI:
    """agent._ask_models: the reply given, and every request kept (no AI call, no tokens)."""

    def __init__(self, reply="", error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, max_tokens, effort, order, reasons=None, **kwargs):
        self.requests.append((request, max_tokens, effort))
        if self.error:
            raise self.error
        return self.reply, 321, False, ENTRY


@pytest.fixture
def fake_ai(monkeypatch):
    def use(reply="", error=None):
        fake = FakeAI(reply, error)
        monkeypatch.setattr(agent, "_ask_models", fake)
        monkeypatch.setattr(agent, "models_in_order", lambda *a, **k: [ENTRY])
        return fake
    return use


def _answer(user, status="ok", **extra):
    chat = Conversation.objects.create(user=user, title="Sales")
    return Question.objects.create(user=user, conversation=chat, text="show net sales month by month from Jan 2026",
                                   answer="Oct 2026 was INR 51.7 Crore.", status=status,
                                   sql="SELECT c.sales_month FROM fact_invoice_lines il", rows_count=10, **extra)


# ------------------------------------------------------------------ reading what the AI wrote

@pytest.mark.parametrize("line, kept", [
    ("1. Which categories made the Oct 2026 sales?", "Which categories made the Oct 2026 sales?"),
    ("- **How do Oct 2026 sales compare with Oct 2025?**", "How do Oct 2026 sales compare with Oct 2025?"),
    ('"Who were the top 5 customers in Oct 2026?"', "Who were the top 5 customers in Oct 2026?"),
    ("Q2) Which states   grew the most?", "Which states grew the most?"),
    ("Why?", ""),                                                     # too short
    ("SELECT * FROM fact_invoice_lines", ""),                         # SQL
    ("See https://example.com for more", ""),                         # a link
    ("x" * 200, ""),                                                  # too long
])
def test_a_suggested_line_is_cleaned_and_checked(line, kept):
    assert suggestions.clean_question(line) == kept


def test_the_followups_keep_the_first_three_real_questions():
    reply = ("1. Which categories made the Oct 2026 sales?\n2. which categories made the oct 2026 sales?\n"
             "3. Who bought the most in Oct 2026?\n4. How do Oct 2026 sales compare with Oct 2025?\n"
             "5. Which states grew the most in 2026?")
    assert suggestions.parse_followups(reply, "show sales") == [
        "Which categories made the Oct 2026 sales?", "Who bought the most in Oct 2026?",
        "How do Oct 2026 sales compare with Oct 2025?"]


def test_the_days_lines_are_read_by_their_key():
    reply = ("sales: What were net sales for each month from Apr 2026 to Oct 2026?\n"
             "**customers**: Who are the top 5 customers this FY?\n"
             "- forecast: What is the ML sales forecast for Dec 2026?\n"
             "cross sell: What should we suggest to buyers of FG01289?\n"
             "unknown: Is this kept anywhere at all?\n"
             "example: Show the net sales trend from Apr 2026.\nexample: Which customers might stop buying?\n"
             "example: show the net sales trend from apr 2026.\nsome text without a key")
    found = suggestions.parse_daily(reply)
    assert found == {
        "sales": "What were net sales for each month from Apr 2026 to Oct 2026?",
        "customers": "Who are the top 5 customers this FY?",
        "forecast": "What is the ML sales forecast for Dec 2026?",
        "cross_sell": "What should we suggest to buyers of FG01289?",
        "examples": ["Show the net sales trend from Apr 2026.", "Which customers might stop buying?"],
    }


# ------------------------------------------------------------------ 1. the follow-ups of one answer

@pytest.mark.django_db
def test_followups_ask_the_ai_once_and_are_kept(user, fake_ai):
    fake = fake_ai("1. Which categories made the Oct 2026 sales?\n2. Who bought the most in Oct 2026?\n"
                   "3. How do Oct 2026 sales compare with Oct 2025?")
    saved = _answer(user)
    first = suggestions.followups_for(saved)
    assert first == ["Which categories made the Oct 2026 sales?", "Who bought the most in Oct 2026?",
                     "How do Oct 2026 sales compare with Oct 2025?"]
    saved.refresh_from_db()
    assert saved.followups == first
    request, max_tokens, effort = fake.requests[0]
    assert request.chain == "followups" and max_tokens == suggestions.FOLLOWUP_TOKENS and effort == "low"
    assert request.values["question"] == saved.text and "51.7 Crore" in request.values["answer"]
    assert "fact_invoice_lines" in request.values["sql"]
    assert suggestions.followups_for(saved) == first and len(fake.requests) == 1     # kept: no second AI call


@pytest.mark.django_db
def test_no_ai_answer_or_no_question_in_it_is_a_friendly_error(user, fake_ai):
    fake_ai(error=agent.AIUnavailable("The AI is busy right now."))
    with pytest.raises(suggestions.SuggestError, match="busy"):
        suggestions.followups_for(_answer(user))
    fake_ai("Sure!")
    with pytest.raises(suggestions.SuggestError) as exc:
        suggestions.followups_for(_answer(user))
    assert exc.value.status == 502


@pytest.mark.django_db
def test_the_followups_api(client, user, other, fake_ai):
    fake = fake_ai("Which categories made the Oct 2026 sales?\nWho bought the most in Oct 2026?")
    saved = _answer(user)
    url = f"/api/questions/{saved.pk}/followups"
    assert client.post(url, "{}", content_type="application/json").status_code == 401
    client.force_login(other)
    assert client.post(url, "{}", content_type="application/json").status_code == 404     # someone else's
    client.force_login(user)
    r = client.post(url, "{}", content_type="application/json")
    assert r.status_code == 200 and r.json()["followups"][0] == "Which categories made the Oct 2026 sales?"
    assert client.post(url, "{}", content_type="application/json").json() == r.json() and len(fake.requests) == 1
    assert api._card(Question.objects.get(pk=saved.pk))["followups"] == r.json()["followups"]
    failed = _answer(user, status="error")
    assert client.post(f"/api/questions/{failed.pk}/followups", "{}",
                       content_type="application/json").status_code == 404


@pytest.mark.django_db
def test_an_admin_looking_at_another_users_answer_makes_no_ai_call(client, user, django_user_model, fake_ai):
    fake = fake_ai("Which categories made the Oct 2026 sales?")
    admin = django_user_model.objects.create_user("boss", password="Test-pass-123", is_staff=True, is_superuser=True)
    saved = _answer(user)
    client.force_login(admin)
    r = client.post(f"/api/questions/{saved.pk}/followups", "{}", content_type="application/json")
    assert r.status_code == 200 and r.json() == {"followups": []} and fake.requests == []


# ------------------------------------------------------------------ 2. the day's questions

DAILY_REPLY = ("sales: What were net sales for each month from Apr 2026 to Oct 2026?\n"
               "customers: Who are the top 5 customers this FY?\norders: How many sales orders are open today?\n"
               "stock: Which raw materials have the lowest stock cover?\n"
               "forecast: What is the ML sales forecast for Dec 2026?\nrisk: Which customers might stop buying?\n"
               "segments: What customer groups did the ML run make?\n"
               "cross_sell: What should we suggest to buyers of FG01289?\n"
               "reorder: Which raw material should be reordered first?\n"
               "example: Show the net sales trend from Apr 2026.\nexample: Who were the top customers in Oct 2026?")


@pytest.mark.django_db
def test_the_days_questions_are_one_ai_call_a_day(fake_ai, monkeypatch):
    fake = fake_ai(DAILY_REPLY)
    monkeypatch.setattr(suggestions, "daily_facts", lambda day=None: "Today: 10-Dec-2026.")
    row = suggestions.make_today(DAY)
    assert row.day == DAY and row.model == ENTRY.model and row.tokens == 321
    reply = suggestions.as_reply(row, DAY)
    assert reply["fresh"] is True and reply["starters"]["orders"] == "How many sales orders are open today?"
    assert reply["ml"]["cross_sell"] == "What should we suggest to buyers of FG01289?"
    assert reply["examples"] == ["Show the net sales trend from Apr 2026.", "Who were the top customers in Oct 2026?"]
    assert fake.requests[0][0].chain == "daily_questions" and fake.requests[0][0].values["facts"] == "Today: 10-Dec-2026."
    assert suggestions.make_today(DAY) == row and len(fake.requests) == 1      # kept for the day
    assert suggestions.todays_examples() == reply["examples"]


@pytest.mark.django_db
def test_the_suggestions_api_gives_the_newest_day_at_once_and_makes_todays_in_the_background(client, user,
                                                                                               monkeypatch):
    started = []
    monkeypatch.setattr(suggestions, "refresh_in_background", lambda day=None: started.append(day) or True)
    monkeypatch.setattr(agent, "today", lambda: DAY)
    assert api_get(client, "api_suggestions").status_code == 401
    client.force_login(user)
    body = api_get(client, "api_suggestions").json()
    assert body == {"day": None, "fresh": False, "starters": {}, "ml": {}, "examples": [], "making": True}
    DailySuggestions.objects.create(day=DAY - datetime.timedelta(days=1),
                                    questions={"sales": "What were net sales in Oct 2026?", "examples": ["Ex one?"]})
    body = api_get(client, "api_suggestions").json()
    assert body["day"] == "2026-12-09" and body["fresh"] is False and body["starters"] == {
        "sales": "What were net sales in Oct 2026?"} and body["making"] is True
    DailySuggestions.objects.create(day=DAY, questions={"risk": "Which customers might stop buying?"})
    body = api_get(client, "api_suggestions").json()
    assert body["fresh"] is True and body["making"] is False and body["ml"] == {"risk": "Which customers might stop buying?"}
    assert len(started) == 2                                       # not asked again once today's is there
    assert api_get(client, "api_me").json()["examples"] == []      # the newest day (today's) has no examples


@pytest.mark.django_db(transaction=True)
def test_the_background_refresh_runs_once_at_a_time(fake_ai, monkeypatch):
    fake_ai(DAILY_REPLY)
    monkeypatch.setattr(suggestions, "daily_facts", lambda day=None: "Today.")
    assert suggestions._making.acquire(blocking=False)           # one is running already
    try:
        assert suggestions.refresh_in_background(DAY) is False
    finally:
        suggestions._making.release()
    assert suggestions.refresh_in_background(DAY) is True
    with suggestions._making:                                    # wait for the thread to finish
        pass
    assert DailySuggestions.objects.filter(day=DAY).exists()
    assert suggestions.refresh_in_background(DAY) is False        # today's is there


def test_no_fixed_example_list_is_left():
    assert not hasattr(services, "EXAMPLES")
    for path in pathlib.Path(__file__).resolve().parents[2].joinpath("frontend", "src").rglob("*.ts*"):
        if ".test." in path.name or "/test/" in path.as_posix():
            continue
        text = path.read_text(encoding="utf-8")
        assert "BREAKDOWN_QUESTIONS" not in text and "ML_QUESTIONS" not in text, path.name
