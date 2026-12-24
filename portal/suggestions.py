"""10-Dec: every question the app suggests comes from the AI - none is written in the code.

1. Follow-ups (followups_for): under an answer in a chat, 3 short questions to ask next. ONE AI call per answer, from
   the question, the answer the user saw and its SQL (so the AI knows the columns and the filters); kept on the
   Question (followups), so a chat opened again shows the same ones and costs nothing. Asked by the page for the
   newest answer of a chat (POST /api/questions/<id>/followups), never by itself.
2. The day's questions (latest / refresh_in_background / make_today): the Assistant's 4 starter cards (sales,
   customers, open orders, stock), its 5 ML questions (forecast, customers at risk, customer groups, cross-sell,
   reorder), and 4 examples for the Home page and the start screen. ONE AI call a day from that day's facts (today,
   the sales month, the data's last day, this FY's top categories, the ML results and their run date, a product that
   has cross-sell suggestions, the top raw material to reorder) - kept in DailySuggestions; a page gets the newest
   row at once and, when it is not today's, today's is made in the background (no page waits for the AI).
The code writes no question: it gives the AI only true facts and the rules. The AI call is the one the Knowledge
graph's "Explain this" makes (agent._ask_models: the model chain, low effort, a short reply); when no model answers
there are simply no suggestions (the answer and the pages work as before).
"""
import logging
import re
import threading

from django.db import IntegrityError
from langchain_core.prompts import ChatPromptTemplate

from .lc import calls
from .lc.calls import LcRequest
from .models import DailySuggestions, Question
from .rag import agent, warehouse

log = logging.getLogger(__name__)

FOLLOWUPS = 3
FOLLOWUP_TOKENS = 400       # a short thinking + 3 one-line questions
DAILY_TOKENS = 900          # a short thinking + 13 one-line questions
EFFORT = "low"
ANSWER_CHARS = 1500         # of the answer given to the AI
SQL_CHARS = 1500            # of the SQL given to the AI
MIN_CHARS, MAX_CHARS = 8, 160   # a suggested question's length

QUESTION_RULES = (
    "- Each question is one line, plain English, at most 20 words, as a manager of the company would ask it.\n"
    "- Ask only about what the data has: sales (invoices, credit notes), sales orders, customers, products and "
    "categories, sales people, states, stock, and the ML results (sales forecast, customers at risk, customer "
    "groups, cross-sell suggestions, raw-material reorder plan).\n"
    "- Sales months run from the 21st to the 20th; the financial year runs April to March (FY 2026-27).\n"
    "- Amounts are INR (lakh, crore) - never $ or another currency unless the user's question had one.\n"
    "- The data can end before today: ask about periods the data has (up to the invoices' last day); never "
    "\"this month so far\" when the invoices end in an earlier month.\n"
    "- Never invent numbers, names or codes that are not in the facts. No SQL, no markdown, no numbering.\n"
    # 24-Dec (18-Dec owner rule): the questions are shown on the Ask page - no data-source words in them
    "- Never call any data simulated, demo, synthetic, sample, generated or real.\n"
)

FOLLOWUP_SYSTEM_PROMPT = (
    "You suggest what a user of \"Manufacturing Intelligence\" (the data assistant of SS Manufacturing, a pump "
    f"manufacturer) could ask next, after the answer below. Write exactly {FOLLOWUPS} questions, one per line.\n"
    "Rules:\n"
    "- Each one goes a step further than the answer: a split (by category, product, customer, state, sales person), "
    "a comparison (another period, last year), the reason behind a number, or the ML view (forecast, risk) - "
    "never the same question again.\n"
    "- It must make sense on its own (name the period or the thing: \"Which categories made the Oct 2026 sales?\", "
    "not \"Split it\").\n"
    + QUESTION_RULES
)
FOLLOWUP_REQUEST = "Today: {today}.\nThe question: {question}\nThe answer the user saw:\n{answer}\nIts SQL:\n{sql}"
FOLLOWUP_PROMPT = ChatPromptTemplate.from_messages([("system", FOLLOWUP_SYSTEM_PROMPT), ("human", FOLLOWUP_REQUEST)])

# the day's questions: key -> what the AI writes for it (one line "key: question" each)
DAILY_KEYS = {
    "sales": "a question about net sales (e.g. a trend of the last sales months, or this month so far)",
    "customers": "a question about the top customers",
    "orders": "a question about the open sales orders",
    "stock": "a question about stock (stock value, low stock)",
    "forecast": "a question about the ML sales forecast of the coming months",
    "risk": "a question about the customers the ML model says might stop buying",
    "segments": "a question about the customer groups the ML model made",
    "cross_sell": "a question about what to suggest to buyers of one product (use the product code given)",
    "reorder": "a question about which raw materials to reorder first",
}
EXAMPLES = 4
DAILY_SYSTEM_PROMPT = (
    "You write today's example questions for the start screen of \"Manufacturing Intelligence\", the data assistant "
    "of SS Manufacturing (a pump manufacturer). Write one line for each key below, as \"key: question\", then "
    f"{EXAMPLES} more lines \"example: question\" - {EXAMPLES} varied questions a manager might ask today (a mix of "
    "sales, customers, orders, stock and one ML question).\n"
    "Keys:\n" + "".join(f"- {key}: {what}\n" for key, what in DAILY_KEYS.items())
    + "Rules:\n- Use the facts (today, the sales month, the categories, the codes) so the questions fit today.\n"
    + QUESTION_RULES
)
DAILY_REQUEST = "Facts (read from the data just now):\n{facts}"
DAILY_PROMPT = ChatPromptTemplate.from_messages([("system", DAILY_SYSTEM_PROMPT), ("human", DAILY_REQUEST)])

calls.CHAINS.setdefault("followups", lambda llm: FOLLOWUP_PROMPT | llm)
calls.CHAINS.setdefault("daily_questions", lambda llm: DAILY_PROMPT | llm)


class SuggestError(Exception):
    """No suggestions: str() is the friendly message, status the HTTP status for the API."""

    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


NO_FOLLOWUPS = "The AI did not suggest questions this time."


# ------------------------------------------------------------------ reading what the AI wrote

_LEAD = re.compile(r"^\s*(?:[-*•]+|\d+[.)]|Q\d*[:.)])\s*", re.I)


def clean_question(line):
    """One suggested question as shown: no bullet / number / quotes / markdown, one space between words, ends with
    '?' when it is a question; '' when it is too short, too long or has SQL / a link in it."""
    text = _LEAD.sub("", agent.plain_text(line or "")).strip().strip('"“”\'`').strip()
    text = re.sub(r"\s+", " ", text)
    if not MIN_CHARS <= len(text) <= MAX_CHARS or re.search(r"\bSELECT\b|https?://|```", text, re.I):
        return ""
    return text


def parse_followups(reply, question=""):
    """The AI's lines -> up to FOLLOWUPS questions (none twice, never the question itself)."""
    seen, kept = {question.strip().lower()}, []
    for line in (reply or "").splitlines():
        text = clean_question(line)
        if text and text.lower() not in seen:
            seen.add(text.lower())
            kept.append(text)
    return kept[:FOLLOWUPS]


_KEYED = re.compile(r"^\s*[-*]?\s*\**([a-z_ ]+?)\**\s*:\s*(.+)$", re.I)


def parse_daily(reply):
    """The AI's "key: question" lines -> {"sales": "...", ..., "examples": [...]} (keys it skipped are left out)."""
    found, examples = {}, []
    for line in (reply or "").splitlines():
        match = _KEYED.match(line)
        if not match:
            continue
        key = match.group(1).strip().lower().replace(" ", "_")
        text = clean_question(match.group(2))
        if not text:
            continue
        if key == "example" or key.startswith("example"):
            if text.lower() not in {e.lower() for e in examples} and len(examples) < EXAMPLES:
                examples.append(text)
        elif key in DAILY_KEYS and key not in found:
            found[key] = text
    found["examples"] = examples
    return found


# ------------------------------------------------------------------ 1. the follow-ups of one answer

def followups_for(question):
    """The saved follow-ups of a Question, or (none yet) ONE AI call for them, saved. SuggestError when no model
    answers or the reply has no question in it."""
    if question.followups:
        return list(question.followups)
    request = LcRequest("followups", {
        "today": agent.today().strftime("%d-%b-%Y"),
        "question": question.understood_as or question.text,
        "answer": (question.answer or "(no answer text)")[:ANSWER_CHARS],
        "sql": (question.sql or "(no SQL - answered from the documents or in general)")[:SQL_CHARS],
    })
    reply = _ask(request, FOLLOWUP_TOKENS)
    found = parse_followups(reply, question.text)
    if not found:
        raise SuggestError(NO_FOLLOWUPS, 502)
    question.followups = found
    question.save(update_fields=["followups"])
    return found


def _ask(request, max_tokens):
    """The AI's reply text, or SuggestError with a friendly message."""
    try:
        text, _tokens, _cut_off, _entry = agent._ask_models(request, max_tokens, EFFORT, agent.models_in_order())
    except agent.AIUnavailable as exc:
        raise SuggestError(str(exc) or agent.AI_ERROR, 503) from None
    return text or ""


# ------------------------------------------------------------------ 2. the day's questions

def _one(sql):
    rows = warehouse.run_select(sql, 5)["rows"]
    return rows


def daily_facts(day=None):
    """The facts the day's questions are written from (each line read on its own: one that cannot be read is left
    out). Never a day after today."""
    day = day or agent.today()
    lines = [f"Today: {day.strftime('%d-%b-%Y')}."]
    reads = [
        ("SELECT sales_month, sales_year FROM dim_calendar WHERE full_date = CURDATE()",
         lambda rows: f"This sales month: {rows[0][0]} (FY {str(rows[0][1])[:2]}-{str(rows[0][1])[2:]})."),
        ("SELECT d.full_date, d.sales_month, d.sales_period_end FROM dim_calendar d WHERE d.full_date = (SELECT "
         "MAX(c.full_date) FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id WHERE "
         "c.full_date <= CURDATE())",
         lambda rows: (f"The invoices go up to {rows[0][0]:%d-%b-%Y} (in sales month {rows[0][1]}"
                       + (", not complete" if rows[0][2] and rows[0][0] < rows[0][2] else "")
                       + "): there is no sales data after that day - ask about months up to then.")),
        ("SELECT p.product_category FROM fact_invoice_lines il JOIN dim_calendar c ON c.date_id = il.invoice_date_id "
         "JOIN dim_products p ON p.product_id = il.product_id WHERE c.sales_year = (SELECT sales_year FROM "
         "dim_calendar WHERE full_date = CURDATE()) AND c.full_date <= CURDATE() AND p.product_category IS NOT NULL "
         "GROUP BY p.product_category ORDER BY SUM(il.net_taxable_value) DESC LIMIT 3",
         lambda rows: "This FY's biggest product categories: " + ", ".join(r[0] for r in rows) + "." if rows else ""),
        ("SELECT scenario, MAX(run_at) FROM ml_run_log WHERE run_id = (SELECT MAX(run_id) FROM ml_run_log) "
         "GROUP BY scenario",
         lambda rows: "ML results (latest run): " + ", ".join(f"{r[0]} ({r[1]:%d-%b-%Y})" for r in rows) + "."
         if rows else ""),
        ("SELECT product_code, product_description FROM ml_cross_sell ORDER BY rule_score DESC LIMIT 1",
         lambda rows: f"A product with cross-sell suggestions: {rows[0][0]} ({rows[0][1]})." if rows else ""),
        ("SELECT material_code, material_description FROM ml_reorder_plan ORDER BY priority_rank LIMIT 1",
         lambda rows: f"The raw material first in the reorder plan: {rows[0][0]} ({rows[0][1]})." if rows else ""),
    ]
    for sql, say in reads:
        try:
            rows = _one(sql)
            line = say(rows) if rows else ""
        except (warehouse.WarehouseUnavailable, warehouse.QueryError, TypeError, ValueError, IndexError) as exc:
            log.info("Suggestions: a fact could not be read: %s", exc)
            line = ""
        if line:
            lines.append(line)
    return "\n".join(lines)


def make_today(day=None):
    """ONE AI call for the day's questions, saved as that day's DailySuggestions -> the row (an existing row of the
    day is returned as it is). SuggestError when no model answers or the reply has no question in it."""
    day = day or agent.today()
    kept = DailySuggestions.objects.filter(day=day).first()
    if kept:
        return kept
    try:
        text, tokens, _cut_off, entry = agent._ask_models(LcRequest("daily_questions", {"facts": daily_facts(day)}),
                                                          DAILY_TOKENS, EFFORT, agent.models_in_order())
    except agent.AIUnavailable as exc:
        raise SuggestError(str(exc) or agent.AI_ERROR, 503) from None
    questions = parse_daily(text)
    if len(questions) <= 1 and not questions.get("examples"):
        raise SuggestError(NO_FOLLOWUPS, 502)
    try:
        return DailySuggestions.objects.create(day=day, questions=questions, model=entry.model, tokens=tokens)
    except IntegrityError:   # made at the same moment by another request
        return DailySuggestions.objects.get(day=day)


def latest():
    """The newest DailySuggestions row, or None (none made yet)."""
    return DailySuggestions.objects.order_by("-day").first()


_making = threading.Lock()


def refresh_in_background(day=None):
    """Today's questions made in a background thread when there is no row for today yet (at most one at a time);
    True when a thread was started. A failure is logged - the pages keep the newest row they have."""
    day = day or agent.today()
    if DailySuggestions.objects.filter(day=day).exists() or not _making.acquire(blocking=False):
        return False

    def run():
        try:
            make_today(day)
        except SuggestError as exc:
            log.info("Suggestions: today's questions were not made: %s", exc)
        except Exception:   # never let the thread die silently
            log.exception("Suggestions: today's questions failed")
        finally:
            _making.release()

    threading.Thread(target=run, name="daily-suggestions", daemon=True).start()
    return True


def as_reply(row, day=None):
    """The JSON the pages read: {"day", "fresh", "starters": {sales, customers, orders, stock},
    "ml": {forecast, risk, segments, cross_sell, reorder}, "examples": [...]} - {} / [] when there is no row."""
    day = day or agent.today()
    questions = row.questions if row and isinstance(row.questions, dict) else {}
    pick = lambda keys: {key: questions[key] for key in keys if isinstance(questions.get(key), str)}  # noqa: E731
    return {
        "day": row.day.isoformat() if row else None,
        "fresh": bool(row) and row.day == day,
        "starters": pick(("sales", "customers", "orders", "stock")),
        "ml": pick(("forecast", "risk", "segments", "cross_sell", "reorder")),
        "examples": [e for e in questions.get("examples", []) if isinstance(e, str)][:EXAMPLES],
    }


def todays_examples():
    """The newest row's examples for /api/me ([] when none was made yet) - no AI call."""
    return as_reply(latest())["examples"]


def is_answer(question):
    """Whether a Question can get follow-ups: it was answered (data, documents or in general)."""
    return isinstance(question, Question) and question.status in ("ok", "docs", "general") and bool(
        question.answer)

