"""The JSON API of the website (the React app in frontend/), under /api/.

The rules: a session sign-in (Django's own), a CSRF token on every POST (and any other changing
method), and a user only reaches his own chats and questions (anyone else's are 'not found'; staff
as before: a chat is private, a saved question may be opened). Users, Documents, Data and the SQL page are for
staff only (403), and so is the Audit log (read-only: there is no way to change or delete a line).
The SQL page (sql_page.py) runs only one checked SELECT on ss_gold, as the read-only MySQL user; its saved
queries are only text in the app's own database (only the owner changes one; shared ones are seen by staff).
Who did what is written to the audit log (audit.py): sign-ins, people, chat actions, Excel
downloads - never a password. The Knowledge graph (every user) reads the SS Manufacturing data live and
read-only, with no AI call (knowledge_graph.py) - only its "Explain this" button (POST, graph_explain.py) asks the AI,
on a click; the Home page (home.py) reads the data with no AI call too. It never answers with a redirect or an HTML page: without a
sign-in every endpoint says 401 in JSON. The work itself is in services.py. Never sent: the admin-only `error` details of a
question, and any password or password hash.
"""
import datetime
import functools
import json
import logging
import re

from django import forms
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm, UsernameField
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import dateformat, timezone
from django.utils.text import Truncator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from . import (audit, charts, graph_explain, graph_guided, home, insights, knowledge_graph, services, sql_page,
               suggestions)
from .lc import llm
from .models import AuditLog, Question, SavedQuery
from .rag import agent, warehouse
from .usage import ai_usage

log = logging.getLogger(__name__)

SIGN_IN_FAILED = "User ID and password did not match - please try again."
STAFF_ONLY = "Only administrators can open this page. If you need it, ask an administrator."
SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")
FIX_FIELDS = "Please correct the marked fields."


def _error(status, detail, **extra):
    """A JSON error the React app shows as it is: {"detail": "...", ...}."""
    return JsonResponse({"detail": detail, **extra}, status=status)


def _csrf_rejected(request):
    """True when this request has no valid CSRF token (the check Django's middleware makes for a page)."""
    return CsrfViewMiddleware(lambda r: None).process_view(request, None, (), {}) is not None


def api_view(methods, login_needed=True, staff_only=False):
    """Wrap an API view: only these HTTP methods (else 405), a signed-in user (else 401), staff when
    staff_only (else 403), a CSRF token on every changing method (else 403), and 'not found' as JSON
    404. All in JSON, never an HTML page or a redirect. The CSRF check is made here (not by the
    middleware) so a failure is JSON too."""
    def wrap(view):
        @functools.wraps(view)
        def checked(request, *args, **kwargs):
            if request.method not in methods:
                return _error(405, f"Use {' or '.join(methods)} here.")
            if login_needed and not request.user.is_authenticated:
                return _error(401, "Please sign in.")
            if staff_only and not services.is_admin(request.user):
                return _error(403, STAFF_ONLY)
            if request.method not in SAFE_METHODS and _csrf_rejected(request):
                return _error(403, "The CSRF token is missing or wrong - reload the page and try again.")
            try:
                return view(request, *args, **kwargs)
            except Http404:
                return _error(404, "Not found.")
        return csrf_exempt(never_cache(checked))
    return wrap


def _body(request):
    """The posted JSON object ({} when the body is empty); None when it is not a JSON object."""
    if not request.body:
        return {}
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _format(moment, fmt):
    """A date or time as text in India time ('' for none); a date or a naive time stays as it is."""
    if not moment:
        return ""
    if hasattr(moment, "tzinfo") and timezone.is_aware(moment):
        moment = timezone.localtime(moment)
    return dateformat.format(moment, fmt)


def _when(moment):
    """'03 Nov 2026 10:15 AM' in India time, as the pages show it."""
    return _format(moment, "d M Y h:i A")


def _me(user):
    return {"username": user.get_username(), "name": user.get_full_name() or user.get_username(),
            "is_staff": services.is_admin(user)}


def _chat(chat, group=""):
    """One chat for the list / the chat header."""
    data = {"id": chat.pk, "title": chat.title, "archived": chat.archived,
            "mode": chat.mode,  # 'ml' = an old ML Insights chat, '' = an Assistant chat (09-Dec: every new chat)
            "created_at": timezone.localtime(chat.created_at).isoformat(), "created_text": _when(chat.created_at),
            "updated_at": timezone.localtime(chat.updated_at).isoformat(),
            "updated_text": _format(chat.updated_at, "d M, h:i A")}
    if group:
        data["group"] = group
    if hasattr(chat, "n"):
        data["questions"] = chat.n
    return data


def _card(saved, token_notice=""):
    """One saved question as an answer card, read from what was saved (no AI call, no SQL run: the
    rows come from /api/questions/<id>/rows). The SQL, the rows and the Excel link only for an
    answered data question; never the admin-only error details."""
    result, _ = services.saved_result(saved, load_rows=False)
    has_rows = saved.status == "ok" and bool(saved.sql)
    return {
        "id": saved.pk,
        "text": saved.text,
        "status": saved.status,
        "answer": saved.answer,
        "understood_as": saved.understood_as,
        **_model_fields(saved, result),
        "token_notice": token_notice,  # only right after asking
        "time_steps": [{"label": s["label"], "secs": round(s["secs"], 3), "note": s["note"]}
                       for s in result.time_steps],
        "sql": saved.sql if has_rows else "",
        "sources": [{"kind": s.get("kind", ""), "heading": s.get("heading", "")}
                    for s in (saved.sources or []) if isinstance(s, dict)],
        "secs": result.secs,
        "tries": saved.tries,
        "row_count": saved.rows_count,
        "has_rows": has_rows,
        # the chart the AI named ("bar", "hbar", "pie" ...; agent.CHART_KINDS); 'none' = the table first; '' = the
        # page picks it
        "chart_kind": (saved.chart_kind or "") if has_rows else "",
        # 19-Nov: the columns the AI named to draw ({"value", "label", "series"}; agent.chart_columns_line) - the page
        # uses them when the rows have them; {} = the page picks the columns itself
        "chart_columns": _chart_columns(saved) if has_rows else {},
        # 09-Dec: an answer from the company forecast (ml_sales_forecast, level 'TOTAL'): its chart gets the breakdown
        # buttons (by category / product / customer), a click on a month and the top categories on hover
        "forecast": has_rows and is_company_forecast(saved.sql),
        # 10-Dec: an answer of actual net sales by sales month (fact_invoice_lines, grouped by the month only): the
        # same breakdown - by category / product / customer / state, a click on a month, its top categories on hover
        "sales_trend": has_rows and is_sales_trend(saved.sql),
        # 10-Dec: the AI's follow-up questions kept with this answer ([] = none asked for yet)
        "followups": [q for q in (saved.followups or []) if isinstance(q, str)],
        "rows_url": reverse("api_rows", args=[saved.pk]) if has_rows else "",
        "excel_url": reverse("api_excel", args=[saved.pk]) if has_rows else "",
        "created_at": timezone.localtime(saved.created_at).isoformat(),
        "created_text": _when(saved.created_at),
        "edited": saved.chat_order is not None,
    }


# 09-Dec: the SQL of a company-forecast answer: it reads ml_sales_forecast and filters level 'TOTAL'
_FORECAST_TABLE = re.compile(r"\bml_sales_forecast\b", re.I)
_TOTAL_LEVEL = re.compile(r"\blevel\s*(=|IN\s*\()\s*'TOTAL'", re.I)


def is_company_forecast(sql):
    """True when an answer's SQL reads the company forecast (ml_sales_forecast WHERE level = 'TOTAL')."""
    return bool(sql) and bool(_FORECAST_TABLE.search(sql)) and bool(_TOTAL_LEVEL.search(sql))


# 10-Dec: the SQL of an actual-sales trend: it reads the invoice lines, names the sales month, reads no ML table, and
# every GROUP BY has only the month's own columns (a split by product, customer, state ... is not a trend - it has
# its own rows already). Calendar months (month_year) are left out: the hover lines are per sales month (21st-20th).
_INVOICE_TABLE = re.compile(r"\bfact_invoice_lines\b", re.I)
_SALES_MONTH = re.compile(r"\bsales_month\b", re.I)
_ML_TABLE = re.compile(r"\bml_\w+", re.I)
_GROUP_BY = re.compile(r"\bGROUP\s+BY\s+(.+?)(?=\bHAVING\b|\bORDER\s+BY\b|\bLIMIT\b|\bWINDOW\b|\)|;|$)", re.I | re.S)
_MONTH_COLUMN = re.compile(r"^(?:\w+\.)?(?:sales_month|sales_period_\w+|sales_year|period_start|period_end|\d+)$", re.I)


def is_sales_trend(sql):
    """True when an answer's SQL is net sales by sales month: fact_invoice_lines, sales_month, no ml_ table, and each
    GROUP BY lists only month columns (sales_month, sales_period_no / _start / _end, sales_year, period_start ...)."""
    if not sql or not _INVOICE_TABLE.search(sql) or not _SALES_MONTH.search(sql) or _ML_TABLE.search(sql):
        return False
    groups = _GROUP_BY.findall(sql)
    return bool(groups) and all(_MONTH_COLUMN.match(item.strip()) for group in groups for item in group.split(","))


def _chart_columns(saved):
    """The saved {"value", "label", "series"} column names (strings only) - {} for none or anything else saved."""
    columns = saved.chart_columns if isinstance(saved.chart_columns, dict) else {}
    return {part: name for part, name in columns.items()
            if part in agent.CHART_COLUMN_PARTS and isinstance(name, str) and name}


def _model_fields(saved, result):
    """Which AI model answered, for the card (18-Nov, the model chain - lc/llm.py):
    backup_model = the model's id when it was not the main Groq model ('' = the main model answered; kept for the
    older pages), model_label = its name ("Groq qwen (qwen/qwen3.8-27b)"), model_note = why it was not the
    chain's first ('' = it was; "Groq's daily limit was reached", "chosen by you"; 19-Nov: both Groq keys save the
    same model name, so the note says when the second key answered). The exact reason is saved with
    the question (Question.model_note, since 18-Nov), so a reopened card says the same; a question saved before that
    has none and says it from the model name ("used instead of Groq")."""
    if not saved.model:
        return {"backup_model": "", "model_label": "", "model_note": ""}
    entry = llm.find(saved.model)
    note = getattr(saved, "model_note", "") or ""
    if not note:
        first = llm.chain_models()[:1]
        note = "" if not first or first[0].model == saved.model else f"used instead of {first[0].short}"
    return {"backup_model": (entry.id if entry else saved.model) if result.answered_by_backup else "",
            "model_label": llm.label_of(saved.model), "model_note": note}


def _answered(saved, chat):
    """The reply after a question was asked: its chat and its card with the one-time token notice."""
    return {"chat": _chat(chat) if chat else None, "card": _card(saved, services.token_notice(saved))}


# ------------------------------------------------------------------ sign in / out
@api_view(["GET"], login_needed=False)
def csrf(request):
    """Sets the CSRF cookie (the React app sends it back as X-CSRFToken on every POST)."""
    return JsonResponse({"csrfToken": get_token(request)})


@api_view(["POST"], login_needed=False)
def sign_in(request):
    """{username, password} -> the user (a session cookie is set), or 400 when they do not match."""
    data = _body(request)
    if data is None:
        return _error(400, "Send the sign-in as a JSON object.")
    username = str(data.get("username", "")).strip()
    user = authenticate(request, username=username, password=str(data.get("password", "")))
    if user is None:  # also for a user who is not active
        audit.record(request, "login_failed", username=username)  # the name tried - never the password
        return _error(400, SIGN_IN_FAILED)
    login(request, user)
    audit.record(request, "login_ok", f"user {user.pk}")
    return JsonResponse({**_me(user), "csrfToken": get_token(request)})  # sign-in gives a new CSRF token


@api_view(["POST"], login_needed=False)
def sign_out(request):
    """Ends the session (fine also when nobody was signed in)."""
    if request.user.is_authenticated:
        audit.record(request, "logout", f"user {request.user.pk}")
    logout(request)
    return JsonResponse({"ok": True})


@api_view(["GET"])
def me(request):
    """Who is signed in, plus what the Ask screen needs: the example questions and the length limit. 10-Dec: the
    examples are the AI's of the newest day (suggestions.py; [] before the first were made) - no AI call here."""
    return JsonResponse({**_me(request.user), "examples": suggestions.todays_examples(),
                         "max_question_chars": agent.MAX_QUESTION_CHARS})


@api_view(["GET"])
def suggested_questions(request):
    """10-Dec: the questions of the start screens, all written by the AI (suggestions.py): {"day", "fresh",
    "starters": {sales, customers, orders, stock}, "ml": {forecast, risk, segments, cross_sell, reorder},
    "examples": [...], "making": bool}. The newest saved day at once (no AI call while the page waits); when it is
    not today's, today's is made in the background (making true) - the page may ask again a little later."""
    row = suggestions.latest()
    making = False
    if not row or row.day != agent.today():
        making = suggestions.refresh_in_background()
    return JsonResponse({**suggestions.as_reply(row), "making": making})


# ------------------------------------------------------------------ chats
@api_view(["GET"])
def chats(request):
    """The user's chats, most recently used first, each with its day group (Today, Yesterday ...),
    and apart from them the removed (archived) chats, also newest first."""
    return JsonResponse({
        "chats": [_chat(chat, group["label"])
                  for group in services.chat_groups(request.user) for chat in group["chats"]],
        "removed": [_chat(chat) for chat in services.removed_chats(request.user)],
    })


@api_view(["GET"])
def chat_detail(request, chat_id):
    """One own chat: its last questions in chat order (oldest first) as answer cards.
    earlier = how many older questions are not sent (they are in History)."""
    chat = services.own_chat(request.user, chat_id)
    shown, total = services.chat_questions(chat)
    return JsonResponse({"chat": _chat(chat), "total": total, "earlier": total - len(shown),
                         "cards": [_card(saved) for saved in shown]})


@api_view(["POST"])
def chat_rename(request, chat_id):
    """{title} -> the chat with its own title (spaces tidied, at most 200 characters)."""
    chat = services.own_chat(request.user, chat_id)
    data = _body(request)
    if data is None:
        return _error(400, "Send the title as a JSON object.")
    title = " ".join(str(data.get("title") or "").split())[:200]
    if not title:
        return _error(400, "A chat needs a title.")
    old_title, chat.title = chat.title, title
    chat.save(update_fields=["title"])
    audit.record(request, "chat_renamed", f"chat {chat.pk}", old_title=old_title, new_title=title)
    return JsonResponse({"chat": _chat(chat)})


@api_view(["POST"])
def chat_remove(request, chat_id):
    """Remove a chat from the list (archived). Its questions stay in History; it can be restored."""
    chat = services.own_chat(request.user, chat_id)
    chat.archived = True
    chat.save(update_fields=["archived"])
    audit.record(request, "chat_removed", f"chat {chat.pk}", title=chat.title)
    return JsonResponse({"chat": _chat(chat), "message": (
        f'"{chat.title}" was removed from your chats - its questions are still in History, and '
        f'"Removed chats" at the bottom of the list can bring it back.')})


@api_view(["POST"])
def chat_restore(request, chat_id):
    """Put a removed chat back into the list."""
    chat = services.own_chat(request.user, chat_id)
    chat.archived = False
    chat.save(update_fields=["archived"])
    audit.record(request, "chat_restored", f"chat {chat.pk}", title=chat.title)
    return JsonResponse({"chat": _chat(chat)})


@api_view(["POST"])
def chat_delete(request, chat_id):
    """Delete a chat: the chat AND its questions disappear for the user (also from History). The rows are
    kept for the audit log (soft delete, services.delete_chat); staff still open the questions from the
    Audit page. The app asks "Are you sure?" first."""
    chat = services.own_chat(request.user, chat_id)
    count, title = chat.questions.count(), chat.title
    ids = services.delete_chat(request.user, chat)
    audit.record(request, "chat_deleted", f"chat {chat.pk}", title=title, questions=count, question_ids=ids)
    return JsonResponse({"deleted": count, "message":
                         f'"{title}" was deleted with its {count} question{"s" if count != 1 else ""}.'})


# ------------------------------------------------------------------ asking
# '' = the Assistant, 'ml' = the ML Insights page. 09-Dec: ML Insights is merged into the Assistant (an ML question
# gets the ML help there, agent.is_ml_mode) - the app sends '' only; 'ml' is still taken for an old client
ASK_MODES = ("", "ml")
BAD_MODE = "mode must be 'ml' or empty."


def _asked(request):
    """(question, chat, mode, None) of a posted {question, chat_id, mode}, or (None, None, None, the JSON error):
    400 when the question is empty or too long or the mode is not 'ml' / empty, 404 for a chat that is not the
    user's own. mode (missing = '') counts only for a new chat - an existing chat keeps its own (services.chat_mode)."""
    data = _body(request)
    if data is None:
        return None, None, None, _error(400, "Send the question as a JSON object.")
    question = str(data.get("question") or "").strip()
    mode = data.get("mode") or ""
    if mode not in ASK_MODES:
        return None, None, None, _error(400, BAD_MODE)
    chat_id = data.get("chat_id")
    if chat_id is not None and (isinstance(chat_id, bool) or not str(chat_id).isdigit()):
        return None, None, None, _error(400, "chat_id must be a chat number or null.")
    chat = services.own_chat(request.user, int(chat_id)) if chat_id is not None else None
    problem = services.question_problem(question)
    if problem:
        return None, None, None, _error(400, problem)
    return question, chat, mode, None


MODEL_CHOICES = ("auto",) + llm.MODEL_IDS
BAD_MODEL = "model must be one of: " + ", ".join(MODEL_CHOICES) + "."


def _chosen_model(request):
    """(the AI model an admin chose to try first, None) - '' = auto, the chain's own order - or (None, the JSON
    error 400 for an unknown id). Only staff choose: anyone else's "model" is ignored (always auto)."""
    if not services.is_admin(request.user):
        return "", None
    chosen = (_body(request) or {}).get("model") or ""
    chosen = chosen.strip().lower() if isinstance(chosen, str) else chosen
    if chosen in ("", "auto"):
        return "", None
    if chosen not in llm.MODEL_IDS:
        return None, _error(400, BAD_MODEL)
    return chosen, None


@api_view(["POST"])
def ask(request):
    """{question, chat_id, mode, model} -> asks it (chat_id null = a new chat; mode 'ml' = a new ML Insights chat,
    09-Dec: only an old client sends it - the Assistant answers ML questions with the ML help itself)
    and returns the new answer card with its chat. model (staff only, '' / 'auto' = the chain's order) = the AI
    model to try first (GET /api/models). 400 when the question is empty or too long or the mode or the model is
    wrong; 404 for a chat that is not the user's own."""
    question, chat, mode, refused = _asked(request)
    if refused:
        return refused
    model, refused = _chosen_model(request)
    if refused:
        return refused
    saved, chat = services.answer_in_chat(request.user, chat, question, mode, model)
    return JsonResponse(_answered(saved, chat))


STREAM_TYPE = "application/x-ndjson"  # one JSON object per line


@api_view(["POST"])
def ask_stream(request):
    """/api/ask streamed (the Ask page): the same sign-in, CSRF and checks (they still fail as a JSON error, before
    anything is sent) and the same saved question, but the reply is one JSON object per line while it runs:
        {"type": "step", "label": "Search the SQL notes (vector DB Qdrant: mi_docs)"}    a step starts
        {"type": "token", "text": "..."}                           a piece of the final answer as it is written
        {"type": "reset"}                                          the answer check sends it back once: clear the text
        {"type": "done", "chat": {...}, "card": {...}}              the same reply as /api/ask
        {"type": "error", "message": "..."}                         something failed outside the question itself
    A problem inside the question (the AI is busy, MySQL is down ...) is a saved question with a friendly answer:
    it comes as "done", as on /api/ask."""
    question, chat, mode, refused = _asked(request)
    if refused:
        return refused
    model, refused = _chosen_model(request)
    if refused:
        return refused
    response = StreamingHttpResponse(_ask_lines(request, chat, question, mode, model), content_type=STREAM_TYPE)
    response["X-Accel-Buffering"] = "no"  # nginx and similar proxies: pass each line on at once
    return response


def _line(event):
    """One event as one line of JSON."""
    return (json.dumps(event) + "\n").encode("utf-8")


def _ask_lines(request, chat, question, mode="", model=""):
    """The lines of ask_stream. When the browser stops listening (closed, reloaded), the question still runs to
    the end and is saved - as on /api/ask - only nothing more is sent."""
    events = services.answer_in_chat_streamed(request.user, chat, question, mode, model)
    gone = False
    while True:
        try:
            event = next(events)
        except StopIteration as finished:
            saved, chat = finished.value
            break
        except Exception:  # e.g. the History database failed while saving: the page shows a friendly message
            log.exception("Streamed question failed")
            if not gone:
                yield _line({"type": "error", "message": agent.UNEXPECTED})
            return
        if gone:
            continue
        try:
            yield _line(event)
        except GeneratorExit:  # the browser left: finish quietly (no more lines may be sent)
            gone = True
    if not gone:
        yield _line({"type": "done", **_answered(saved, chat)})


@api_view(["POST"])
def question_edit(request, pk):
    """{question, model} -> the edited question is asked again; its new card takes the old one's place in the
    chat (replaced = the old card's id). Only the owner's own, not yet edited questions (else 404).
    23-Nov: model = the model chosen in the question box, as on /api/ask (staff only; anyone else: Auto)."""
    old = services.editable_question(request.user, pk)
    data = _body(request)
    if data is None:
        return _error(400, "Send the question as a JSON object.")
    text = str(data.get("question") or "").strip()
    problem = services.question_problem(text, empty="Type the edited question first.")
    if problem:
        return _error(400, problem)
    model, refused = _chosen_model(request)
    if refused:
        return refused
    saved, chat = services.edit_question(request.user, old, text, model)
    audit.record(request, "question_edited", f"question {old.pk}", new_question=saved.pk,
                 chat=chat.pk if chat else None)
    return JsonResponse({**_answered(saved, chat), "replaced": old.pk})


@api_view(["POST"])
def question_again(request, pk):
    """History's "Ask again": one of the user's own questions is asked again in a new chat (as it was
    understood, for a follow-up such as "and for Sep?"). 23-Nov: {model} = the model chosen in the question box,
    as on /api/ask (staff only; anyone else: Auto)."""
    old = get_object_or_404(Question.objects.visible(), pk=pk, user=request.user)
    question = (old.understood_as or old.text).strip()
    problem = services.question_problem(question)
    if problem:
        return _error(400, problem)
    model, refused = _chosen_model(request)
    if refused:
        return refused
    # 09-Dec: asked again in a new Assistant chat, also a question of an old ML Insights chat (until 08-Dec: a new ML
    # Insights chat) - the Assistant gives an ML question the ML help itself
    saved, chat = services.answer_in_chat(request.user, None, question, "", model)
    audit.record(request, "ask_again", f"question {old.pk}", new_question=saved.pk, chat=chat.pk)
    return JsonResponse(_answered(saved, chat))


# ------------------------------------------------------------------ saved questions
@api_view(["GET"])
def question_detail(request, pk):
    """One saved answer (its owner, or staff for any): the card and its chat when it is the user's
    own (null otherwise). No AI call; the rows come from /rows."""
    saved = services.own_question(request.user, pk)
    chat = saved.conversation
    if chat is None or chat.user_id != request.user.id or chat.deleted_at is not None:
        chat = None  # someone else's chat (staff) or a deleted one: the answer alone
    return JsonResponse({"card": _card(saved), "chat": _chat(chat) if chat else None})


@api_view(["GET"])
def question_rows(request, pk):
    """The rows table of one answered question: its saved SQL runs again through the guard on the
    read-only connection (no AI call), formatted for the table. rows_error = why they could not be
    loaded. Own questions only (staff: any)."""
    saved = services.own_question(request.user, pk)
    if saved.status != "ok" or not saved.sql:
        return _error(404, "This question has no rows.")
    result, rows_error = services.saved_result(saved, load_rows=True)
    return JsonResponse({"headers": result.headers, "rows": result.table, "row_count": result.row_count,
                         "truncated": result.truncated, "rows_error": rows_error})


@api_view(["POST"])
def question_followups(request, pk):
    """10-Dec: the 3 questions the AI suggests to ask next under one answer -> {"followups": [...]} (suggestions.py).
    Saved with the answer: asked again, the same ones come back with no AI call. Only the asker's own answer gets a
    new AI call (staff looking at another user's chat see what was saved); 404 for no answer, 503 / 502 with a
    friendly message when no model answers."""
    saved = services.own_question(request.user, pk)
    if not suggestions.is_answer(saved):
        return _error(404, "This question has no answer to follow up on.")
    if saved.followups or saved.user_id != request.user.pk:
        return JsonResponse({"followups": list(saved.followups or [])})
    try:
        return JsonResponse({"followups": suggestions.followups_for(saved)})
    except suggestions.SuggestError as exc:
        return _error(exc.status, str(exc))


@api_view(["POST"])
def question_chart(request, pk):
    """A chart the app cannot draw itself (a sankey, a gauge ...), made by the AI from one answered question's rows:
    {"kind": "sankey diagram"} -> {option, tokens, model, recorded}. The rows run again exactly as for /rows; one AI
    call; the option is plain JSON checked by charts.check_option (never code). Own questions only (staff: any);
    a friendly JSON error when it cannot be made. See charts.py."""
    saved = services.own_question(request.user, pk)
    if saved.status != "ok" or not saved.sql:
        return _error(404, charts.NOT_ANSWERED)
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")
    kind = str(data.get("kind") or "").strip()
    problem = charts.kind_problem(kind)
    if problem:
        return _error(400, problem)
    model, refused = _chosen_model(request)  # staff may choose the model to try first, as on /api/ask
    if refused:
        return refused
    try:
        made = charts.make_chart(saved, kind, model)
    except charts.ChartError as exc:
        return _error(exc.status, str(exc))
    return JsonResponse({"option": made.option, "tokens": made.tokens, "model": made.model, "recorded": made.recorded})


@api_view(["GET"])
def question_excel(request, pk):
    """The rows of one saved question as an Excel file - for its owner (or staff). The saved SQL runs
    again through the guard on the read-only connection. 404 for a question without rows; 503 with
    the reason when MySQL cannot run it now."""
    saved = services.own_question(request.user, pk)
    if saved.status != "ok" or not saved.sql:
        return _error(404, "This question has no rows to download.")
    try:
        data = services.run_saved_sql(saved)
    except services.EXCEL_ERRORS as exc:
        return _error(503, f"The Excel file could not be made: {exc}")
    response = HttpResponse(
        services.excel_bytes(saved, data),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="manufacturing_intelligence_{saved.pk}.xlsx"'
    audit.record(request, "excel_downloaded", f"question {saved.pk}", rows=len(data["rows"]))
    return response


# ------------------------------------------------------------------ History
def _usage():
    """The AI usage box (usage.ai_usage), with its times as text in India time."""
    usage = ai_usage()
    fmt = "D d-M g:i A"
    return {"rows": usage["rows"], "period_start": _format(usage["period_start"], fmt),
            "period_end": _format(usage["period_end"], fmt), "week_start": _format(usage["week_start"], fmt),
            "week_end": _format(usage["week_end"], fmt)}


def _history_row(saved, main_model):
    """One line of History."""
    has_rows = saved.status == "ok" and bool(saved.sql)
    return {
        "id": saved.pk,
        "created_text": _when(saved.created_at),
        "text": saved.text,
        "understood_as": saved.understood_as,
        "edited": saved.replaced_by_id is not None,  # replaced by a newer version
        "answer": Truncator(saved.answer).chars(140) if saved.answer else "",
        "rows_count": saved.rows_count,
        "secs_text": floatformat(saved.secs, 1) if saved.secs is not None else "-",
        "tokens_text": saved.total_tokens_text,
        "status": saved.status,
        "model": saved.model,
        "backup": bool(saved.model) and saved.model != main_model,
        "ask_again": saved.understood_as or saved.text,
        "excel_url": reverse("api_excel", args=[saved.pk]) if has_rows else "",
        # 18-Nov: "ml" = asked in a chat of ML Insights (09-Dec: old chats only); '' = an Assistant chat or no chat

        "mode": saved.conversation.mode if saved.conversation_id else "",
    }


# History's switch (18-Nov): which questions ?mode= keeps - an ML Insights chat's, or all the others
ML_QUESTIONS = Q(conversation__mode="ml")
HISTORY_MODES = {"ml": ML_QUESTIONS, "assistant": Q(conversation__isnull=True) | ~ML_QUESTIONS}


@api_view(["GET"])
def history(request):
    """The signed-in user's own past questions, newest first, 25 per page (?page=2), plus the AI usage
    box of this app (all users). Staff also see only their own questions here. Questions of a deleted
    chat are left out (the usage box still counts their tokens: they were used).
    ?mode=assistant / ?mode=ml (18-Nov): only the Assistant's questions (questions without a chat count
    there) or only those of ML Insights chats; anything else = all. "counts" has the number of each, for
    the switch on the page."""
    questions = request.user.questions.visible().select_related("conversation").order_by("-created_at")
    counts = questions.aggregate(all=Count("id"), ml=Count("id", filter=ML_QUESTIONS))
    counts["assistant"] = counts["all"] - counts["ml"]
    mode = request.GET.get("mode", "")
    if mode in HISTORY_MODES:
        questions = questions.filter(HISTORY_MODES[mode])
    page = Paginator(questions, services.HISTORY_PAGE_SIZE).get_page(request.GET.get("page"))
    main_model = agent.model_name()
    return JsonResponse({
        "questions": [_history_row(saved, main_model) for saved in page.object_list],
        "page": page.number, "pages": page.paginator.num_pages, "count": page.paginator.count,
        "has_previous": page.has_previous(), "has_next": page.has_next(),
        "counts": counts,
        "usage": _usage(),
    })


# ------------------------------------------------------------------ AI models (staff)
# the name shown for a model that is not set up (its .env line is missing)
NOT_SET_UP = {"groq-main": ("Groq", "GROQ_MODEL"),
              "groq-main-2": ("Groq (2nd key)", llm.KEY_2),                # 19-Nov: the second Groq key
              "groq-backup": ("Groq backup", "GROQ_FALLBACK_MODEL"),
              llm.LOCAL_ID: ("Local model", llm.LOCAL_URL)}  # 20-Nov: the company's own (10-Dec: its name from the server)


def _model_choice(model_id, found, in_chain):
    """One model of /api/models: {id, label, available[, note][, hint]} - available = set up, in the chain (the
    local model: any time it is set up) and not resting now (note says why not, e.g. "resting until 03:45 PM (Groq's
    daily limit was reached)"). 20-Nov: the local model always has hint (llm.LOCAL_HINT: it runs on a CPU - slow)."""
    entry = found.get(model_id)
    hint = {"hint": llm.LOCAL_HINT} if model_id == llm.LOCAL_ID else {}
    if entry is None:
        label, setting = NOT_SET_UP[model_id]
        return {"id": model_id, "label": label, "available": False, "note": f"{setting} is not set in .env", **hint}
    row = {"id": model_id, "label": entry.label, "available": False, **hint}
    rest = agent.resting(model_id)
    if model_id not in in_chain:
        row["note"] = "not in AI_MODEL_CHAIN"
    elif rest:
        until = timezone.localtime() + datetime.timedelta(seconds=rest[0])
        row["note"] = f"resting until {_format(until, 'h:i A')} ({rest[1]})"
    else:
        row["available"] = True
    return row


@api_view(["GET"], staff_only=True)
def models(request):
    """The AI models an admin may choose on the Ask page (POST /api/ask "model"): "auto" (the chain's own order:
    Groq main, the same model on the second Groq key (19-Nov), the Groq backup) and each model of the chain - set up
    in .env, in the chain and not resting right now = available (each key rests on its own). A chosen model is the
    only one asked (18-Nov: no fallback - a clear error card when it cannot answer). Never a key.
    20-Nov: "local" (the company's own model, LOCAL_LLM_URL / LOCAL_LLM_MODEL) is listed too, with "hint" (it runs
    on a CPU: slow); it can be chosen whenever it is set up - Auto never uses it unless AI_MODEL_CHAIN lists it."""
    found, in_chain = llm.known_models(), {entry.id for entry in llm.choosable_models()}
    return JsonResponse({"models": [{"id": "auto", "label": "Auto (recommended)", "available": True}]
                         + [_model_choice(model_id, found, in_chain) for model_id in llm.MODEL_IDS]})


# ------------------------------------------------------------------ Documents and Data (staff)
@api_view(["GET"], staff_only=True)
def documents(request):
    """What the AI can read (?source=<file>&find=<word> filter the pieces; ?q=<question> runs the test
    search). Read-only: no AI call and nothing is written."""
    source = request.GET.get("source", "")
    find = request.GET.get("find", "").strip()
    question = request.GET.get("q", "").strip()[:agent.MAX_QUESTION_CHARS]
    found = services.documents(source, find, question)
    piece_fields = ("no", "id", "source", "kind", "heading", "text")
    return JsonResponse({
        **{key: found[key] for key in ("total", "tables", "search_error", "store_empty", "store_error", "vector_db")},
        "source": source, "find": find, "question": question,
        "counts": [{"source": name, "count": count} for name, count in found["counts"]],
        "pieces": [{key: piece.get(key, "") for key in piece_fields} for piece in found["pieces"]],
        "hits": [{"kind": hit.get("kind", ""), "score": hit.get("score"), "heading": hit.get("heading", ""),
                  "source": hit.get("source", ""), "text": hit.get("text", "")} for hit in found["hits"]],
    })


@api_view(["GET"], staff_only=True)
def data_tables(request):
    """How many records each table of the SS Manufacturing data (MySQL ss_gold) has, counted now with the read-only
    user, plus the invoice dates and the last data load. mysql_error = why MySQL cannot be read now.
    Read-only: no AI call and nothing is written."""
    database = warehouse.database_name()
    try:
        tables = services.table_counts()
        dates = services.data_dates({t["name"] for t in tables})
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:  # e.g. MySQL is not running
        return JsonResponse({"database": database, "mysql_error": str(exc), "tables": [], "table_count": 0,
                             "total": "0", "invoices_from": "", "invoices_to": "", "last_load": ""})
    for table in tables:
        table["rows_text"] = f"{table['rows']:,}"
    return JsonResponse({
        "database": database, "mysql_error": "", "tables": tables, "table_count": len(tables),
        "total": f"{sum(t['rows'] for t in tables):,}",
        "invoices_from": _format(dates.get("invoices_from"), "d M Y"),
        "invoices_to": _format(dates.get("invoices_to"), "d M Y"),
        "last_load": _format(dates.get("last_load"), "d M Y h:i A"),
    })


# ------------------------------------------------------------------ SQL page (staff)
@api_view(["GET"], staff_only=True)
def sql_schema(request):
    """The tree of the SQL page: the ss_gold tables A to Z with their rows and columns (name + type), kept a
    few minutes (sql_page.schema). Only names, types and counts. 503 when MySQL cannot be read now."""
    try:
        return JsonResponse(sql_page.schema())
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("SQL page: the tree could not be read: %s", exc)
        return _error(503, sql_page.MYSQL_DOWN)


def _posted_sql(request):
    """(the posted SQL text, None) of {"sql": "..."}, or (None, the JSON error) when it is not that."""
    data = _body(request)
    if data is None or not isinstance(data.get("sql", ""), str):
        return None, _error(400, 'Send the SQL as a JSON object: {"sql": "SELECT ..."}.')
    return data.get("sql", ""), None


def _sql_audit(request, action, sql, **details):
    """One audit line for a SQL page run: the typed SQL (cut by audit.clean) and what came of it."""
    audit.record(request, action, warehouse.database_name(), sql=sql, **details)


@api_view(["POST"], staff_only=True)
def sql_run(request):
    """{"sql": "SELECT ..."} -> {sql (as it ran, after the guard), columns, headers, rows, row_count, truncated,
    max_rows, secs}. Always the SQL guard (one SELECT, only ss_gold tables, at most 500 rows) and the read-only
    MySQL user with its 30 s limit; no AI call. 400 with a plain message when the guard refuses it or MySQL
    reports an error, 503 when MySQL is down. Every run is in the audit log."""
    sql, refused = _posted_sql(request)
    if refused:
        return refused
    try:
        reply = sql_page.run(sql)
    except sql_page.SqlProblem as problem:
        _sql_audit(request, "sql_run", sql, outcome="refused" if problem.status == 400 else "mysql_down",
                   error=str(problem))
        return _error(problem.status, str(problem))
    _sql_audit(request, "sql_run", sql, outcome="ok", rows=reply["row_count"], truncated=reply["truncated"],
               secs=reply["secs"])
    return JsonResponse(reply)


@api_view(["POST"], staff_only=True)
def sql_excel(request):
    """{"sql": "SELECT ..."} -> the rows as an .xlsx download, with the same guard, read-only user and limits as
    /api/sql (the same 400 / 503 JSON errors). Written to the audit log."""
    sql, refused = _posted_sql(request)
    if refused:
        return refused
    try:
        cleaned = sql_page.checked(sql)
        data, secs = sql_page.fetch(cleaned)
    except sql_page.SqlProblem as problem:
        _sql_audit(request, "sql_excel", sql, outcome="refused" if problem.status == 400 else "mysql_down",
                   error=str(problem))
        return _error(problem.status, str(problem))
    response = HttpResponse(
        services.sql_excel_bytes(cleaned, data, request.user),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    name = timezone.localtime().strftime("sql_result_%Y%m%d_%H%M%S.xlsx")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    _sql_audit(request, "sql_excel", sql, outcome="ok", rows=len(data["rows"]), secs=secs)
    return response


# ------------------------------------------------------------------ SQL page: saved queries (staff)
# Saved queries are only text in the app's own database: saving never runs the SQL and never checks it.
# Only the owner changes or deletes one; a shared one is seen by the other administrators (read-only for them).
def _owner_name(user):
    """The owner as the page shows him: the first name, else the sign-in name."""
    return (user.first_name or "").strip() or user.get_username()


def _saved_query(query, user):
    """One saved query for the SQL page (mine = the signed-in user owns it)."""
    return {"id": query.pk, "name": query.name, "sql": query.sql, "shared": query.shared,
            "owner": query.owner.get_username(), "owner_name": _owner_name(query.owner),
            "updated_at": timezone.localtime(query.updated_at).isoformat(), "updated_text": _when(query.updated_at),
            "mine": query.owner_id == user.pk}


def _staff_owner():
    """The saved queries whose owner is an administrator now (a shared query of a former admin is not listed)."""
    return Q(owner__is_staff=True) | Q(owner__is_superuser=True)


def _seen_query(user, query_id):
    """A saved query this administrator can see: his own, or a shared one of another administrator. Anything else
    (missing, or someone's private query) is 'not found' - a private query is never even shown to exist."""
    queries = SavedQuery.objects.select_related("owner").filter(
        Q(owner=user) | (Q(shared=True) & _staff_owner()))
    return get_object_or_404(queries, pk=query_id)


def _name_taken(user, name, query_id=None):
    """True when this user already has another saved query with this name, whatever the case."""
    return user.saved_queries.filter(name__iexact=name).exclude(pk=query_id).exists()


def _taken_message(name):
    return f'You already have a saved query named "{name}" - pick another name.'


def _store(query):
    """Save the query; False when the database says the name is taken (two saves at the same moment)."""
    try:
        with transaction.atomic():
            query.save()
    except IntegrityError:
        return False
    return True


@api_view(["GET", "POST"], staff_only=True)
def sql_saved(request):
    """GET: {"mine": the user's own saved queries, "shared": the other administrators' shared ones}, each the
    latest change first. POST {name, sql, shared?}: save a new one (201 {"query": ...}) - only text, never run
    and never checked by the guard; 400 when the name is empty / too long / already used by this user (whatever
    the case), the SQL is empty / too long, or the user already keeps SavedQuery.MAX_PER_USER."""
    user = request.user
    if request.method == "GET":
        mine = SavedQuery.objects.select_related("owner").filter(owner=user)
        shared = SavedQuery.objects.select_related("owner").filter(shared=True).filter(_staff_owner()).exclude(owner=user)
        return JsonResponse({"mine": [_saved_query(q, user) for q in mine.order_by("-updated_at", "-pk")],
                             "shared": [_saved_query(q, user) for q in shared.order_by("-updated_at", "-pk")]})
    data = _body(request)
    if data is None:
        return _error(400, 'Send the query as a JSON object: {"name": "...", "sql": "SELECT ..."}.')
    try:
        fields = sql_page.saved_fields(data, creating=True)
    except sql_page.SqlProblem as problem:
        return _error(problem.status, str(problem))
    if user.saved_queries.count() >= SavedQuery.MAX_PER_USER:
        return _error(400, f"You can keep at most {SavedQuery.MAX_PER_USER} saved queries - "
                           "delete some you no longer need first.")
    if _name_taken(user, fields["name"]):
        return _error(400, _taken_message(fields["name"]))
    query = SavedQuery(owner=user, **fields)
    if not _store(query):
        return _error(400, _taken_message(fields["name"]))
    audit.record(request, "sql_saved", query.name, id=query.pk, shared=query.shared,
                 sql=query.sql[:audit.TEXT_CHARS])
    return JsonResponse({"query": _saved_query(query, user)}, status=201)


@api_view(["POST"], staff_only=True)
def sql_saved_change(request, query_id):
    """{name?, sql?, shared?} -> 200 {"query": ...}: only the owner (anyone else 403 - "Save as" makes his own
    copy). The same text checks as a new query; one audit line for a change of the name / SQL and one for
    shared / private (nothing is written when nothing changed)."""
    query = _seen_query(request.user, query_id)
    if query.owner_id != request.user.pk:
        return _error(403, f"Only {_owner_name(query.owner)} can change this query - "
                           "use Save as to keep your own copy.")
    data = _body(request)
    if data is None:
        return _error(400, 'Send the changes as a JSON object: {"name": "...", "sql": "...", "shared": true}.')
    try:
        fields = sql_page.saved_fields(data, creating=False)
    except sql_page.SqlProblem as problem:
        return _error(problem.status, str(problem))
    if not fields:
        return _error(400, "Send the name, the SQL or shared to change.")
    if "name" in fields and _name_taken(request.user, fields["name"], query.pk):
        return _error(400, _taken_message(fields["name"]))
    old_name = query.name
    renamed = fields.get("name", query.name) != query.name
    new_sql = fields.get("sql", query.sql) != query.sql
    reshared = fields.get("shared", query.shared) != query.shared
    if renamed or new_sql or reshared:
        for name, value in fields.items():
            setattr(query, name, value)
        if not _store(query):
            return _error(400, _taken_message(query.name))
    if renamed or new_sql:
        extra = {"old_name": old_name} if renamed else {}
        audit.record(request, "sql_saved_changed", query.name, id=query.pk, shared=query.shared,
                     sql=query.sql[:audit.TEXT_CHARS], **extra)
    if reshared:
        audit.record(request, "sql_saved_shared", query.name, id=query.pk, shared=query.shared)
    return JsonResponse({"query": _saved_query(query, request.user)})


@api_view(["POST"], staff_only=True)
def sql_saved_delete(request, query_id):
    """Delete a saved query: only the owner (anyone else 403) -> {"deleted": id}."""
    query = _seen_query(request.user, query_id)
    if query.owner_id != request.user.pk:
        return _error(403, f"Only {_owner_name(query.owner)} can delete this query.")
    number, name, shared = query.pk, query.name, query.shared
    query.delete()
    audit.record(request, "sql_saved_deleted", name, id=number, shared=shared)
    return JsonResponse({"deleted": number})


# ------------------------------------------------------------------ Users (staff)
class PersonCreateForm(UserCreationForm):
    """A new person: the admin's own checks (unique sign-in name, the password rules of settings)."""

    class Meta(UserCreationForm.Meta):
        fields = ("username", "first_name", "last_name", "email", "is_staff", "is_superuser")
        field_classes = {"username": UsernameField}


class PersonForm(forms.ModelForm):
    """The details of a person, with the same checks as the admin's change page."""

    class Meta:
        model = get_user_model()
        fields = ("username", "first_name", "last_name", "email", "is_staff", "is_superuser")
        field_classes = {"username": UsernameField}


def _person(user, me):
    """One person for the Users page - never the password or its hash."""
    return {"id": user.pk, "username": user.get_username(), "name": user.get_full_name() or user.get_username(),
            "first_name": user.first_name, "last_name": user.last_name, "email": user.email,
            "is_staff": user.is_staff, "is_superuser": user.is_superuser, "is_active": user.is_active,
            "last_login": _when(user.last_login), "is_me": user.pk == me.pk}


def _form_errors(form, rename=None):
    """{field: [messages]} of a form ('__all__' = not about one field), with field names renamed."""
    rename = rename or {}
    return {rename.get(field, field): [error["message"] for error in errors]
            for field, errors in form.errors.get_json_data().items()}


def _flag(data, name, current=False):
    """A yes/no field of the posted JSON (missing = the current value)."""
    value = data.get(name, current)
    return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")


def _change_problem(me, person, data):
    """Why `me` may not make this change to `person` ('' = fine). As in the admin a change needs the
    'change user' permission; on top: only a superuser changes a superuser or who is staff /
    superuser, and nobody switches off or demotes himself (so the site always keeps an admin)."""
    if not me.has_perm("auth.change_user"):
        return 403, "You do not have permission to change people - ask a superuser."
    if person.is_superuser and not me.is_superuser:
        return 403, "Only a superuser can change a superuser."
    roles_changed = (_flag(data, "is_staff", person.is_staff) != person.is_staff
                     or _flag(data, "is_superuser", person.is_superuser) != person.is_superuser)
    if roles_changed and not me.is_superuser:
        return 403, "Only a superuser can change who is staff or superuser."
    if person.pk == me.pk and (not _flag(data, "is_active", True) or roles_changed):
        return 400, "You cannot switch off your own account or take away your own admin rights."
    return 0, ""


@api_view(["GET", "POST"], staff_only=True)
def users(request):
    """GET: everyone who can sign in (and what the signed-in admin may change). POST {username,
    first_name, last_name, email, password1, password2, is_staff, is_superuser}: add a person -
    with the admin's 'add user' permission; staff / superuser only by a superuser."""
    admin = request.user
    if request.method == "GET":
        people = get_user_model().objects.order_by("username")
        return JsonResponse({"people": [_person(person, admin) for person in people],
                             "can_add": admin.has_perm("auth.add_user"),
                             "can_change": admin.has_perm("auth.change_user"),
                             "can_set_roles": admin.is_superuser,
                             "admin_url": reverse("admin:auth_user_changelist")})
    if not admin.has_perm("auth.add_user"):
        return _error(403, "You do not have permission to add people - ask a superuser.")
    data = _body(request)
    if data is None:
        return _error(400, "Send the person as a JSON object.")
    if (_flag(data, "is_staff") or _flag(data, "is_superuser")) and not admin.is_superuser:
        return _error(403, "Only a superuser can make someone staff or superuser.")
    form = PersonCreateForm(data={
        **{name: str(data.get(name) or "") for name in ("username", "first_name", "last_name", "email",
                                                        "password1", "password2")},
        "is_staff": _flag(data, "is_staff"), "is_superuser": _flag(data, "is_superuser")})
    if not form.is_valid():
        return _error(400, FIX_FIELDS, errors=_form_errors(form))
    person = form.save()
    audit.record(request, "user_created", f"user {person.pk}", person=person.get_username(),
                 is_staff=person.is_staff, is_superuser=person.is_superuser)
    return JsonResponse({"person": _person(person, admin), "message": f'"{person.get_username()}" can now sign in.'})


@api_view(["POST"], staff_only=True)
def user_detail(request, user_id):
    """{username, first_name, last_name, email, is_staff, is_superuser} -> the changed person
    (fields left out keep their value)."""
    person = get_object_or_404(get_user_model(), pk=user_id)
    data = _body(request)
    if data is None:
        return _error(400, "Send the person as a JSON object.")
    status, problem = _change_problem(request.user, person, data)
    if problem:
        return _error(status, problem)
    current = {"username": person.get_username(), "first_name": person.first_name,
               "last_name": person.last_name, "email": person.email}
    roles = {"is_staff": person.is_staff, "is_superuser": person.is_superuser}  # before the change
    form = PersonForm(instance=person, data={
        **{name: str(data.get(name, value) or "") for name, value in current.items()},
        "is_staff": _flag(data, "is_staff", person.is_staff),
        "is_superuser": _flag(data, "is_superuser", person.is_superuser)})
    if not form.is_valid():
        return _error(400, FIX_FIELDS, errors=_form_errors(form))
    changed = [name for name in form.changed_data if name not in roles]
    person = form.save()
    if changed:  # only the names of the fields (this form has no password field)
        audit.record(request, "user_changed", f"user {person.pk}", person=person.get_username(), fields=changed)
    new_roles = {"is_staff": person.is_staff, "is_superuser": person.is_superuser}
    if new_roles != roles:  # [before, after] of each right that changed
        audit.record(request, "user_roles_changed", f"user {person.pk}", person=person.get_username(),
                     **{name: [roles[name], new_roles[name]] for name in roles if roles[name] != new_roles[name]})
    return JsonResponse({"person": _person(person, request.user), "message": f'"{person.get_username()}" was saved.'})


@api_view(["POST"], staff_only=True)
def user_active(request, user_id):
    """{active: true / false} -> switch a person on or off (an off person cannot sign in)."""
    person = get_object_or_404(get_user_model(), pk=user_id)
    data = _body(request)
    if data is None or not isinstance(data.get("active"), bool):
        return _error(400, "Send {\"active\": true} or {\"active\": false}.")
    status, problem = _change_problem(request.user, person, {"is_active": data["active"]})
    if problem:
        return _error(status, problem)
    person.is_active = data["active"]
    person.save(update_fields=["is_active"])
    audit.record(request, "user_activated" if person.is_active else "user_deactivated", f"user {person.pk}",
                 person=person.get_username())
    state = "can sign in again" if person.is_active else "is switched off and cannot sign in"
    return JsonResponse({"person": _person(person, request.user), "message": f'"{person.get_username()}" {state}.'})


@api_view(["POST"], staff_only=True)
def user_password(request, user_id):
    """{password1, password2} -> a new password for a person, with the password rules of settings
    (as the admin's "Reset password"). Changing one's own keeps one signed in."""
    person = get_object_or_404(get_user_model(), pk=user_id)
    data = _body(request)
    if data is None:
        return _error(400, "Send the password as a JSON object.")
    status, problem = _change_problem(request.user, person, {})
    if problem:
        return _error(status, problem)
    form = SetPasswordForm(person, data={"new_password1": str(data.get("password1") or ""),
                                         "new_password2": str(data.get("password2") or "")})
    if not form.is_valid():
        return _error(400, FIX_FIELDS, errors=_form_errors(
            form, {"new_password1": "password1", "new_password2": "password2"}))
    form.save()
    audit.record(request, "password_reset", f"user {person.pk}", person=person.get_username(),
                 own=person.pk == request.user.pk)  # only the fact - never the password or its hash
    if person.pk == request.user.pk:
        update_session_auth_hash(request, person)
    return JsonResponse({"person": _person(person, request.user),
                         "message": f'The password of "{person.get_username()}" was changed.'})


# ------------------------------------------------------------------ Audit log (staff, read-only)
AUDIT_PAGE_SIZE = 50
SUMMARY_CHARS = 140  # the short details in the table (the whole details on a click)


def _audit_day(text, name):
    """A filter date 'YYYY-MM-DD' as a date (None when empty); ValueError with a plain message when wrong."""
    if not text:
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"The {name} date must look like 2026-11-03.") from None


def _audit_summary(details):
    """The details in one short line: 'title: Sales Aug; questions: 3'."""
    parts = []
    for name, value in details.items():
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        parts.append(f"{name.replace('_', ' ')}: {value}")
    return Truncator("; ".join(parts)).chars(SUMMARY_CHARS)


def _audit_questions(line):
    """The ids of the questions a line is about (each one opens as a saved answer - for staff also in a
    deleted chat): its target 'question 12', new_question, question and question_ids of the details."""
    ids = []
    if line.target.startswith("question "):
        ids.append(line.target.split(" ", 1)[1])
    details = line.details if isinstance(line.details, dict) else {}
    ids += [details.get("question"), details.get("new_question"), *(details.get("question_ids") or [])]
    found = []
    for value in ids:
        if str(value).isdigit() and int(value) not in found:
            found.append(int(value))
    return found


def _audit_line(line):
    """One line of the Audit page."""
    details = line.details if isinstance(line.details, dict) else {}
    return {"id": line.pk, "created_at": timezone.localtime(line.created_at).isoformat(),
            "created_text": _format(line.created_at, "d M Y h:i:s A"), "username": line.username,
            "user_id": line.user_id, "action": line.action,
            "action_text": audit.ACTION_WORDS.get(line.action, line.action), "target": line.target,
            "details": details, "summary": _audit_summary(details), "questions": _audit_questions(line),
            "ip": line.ip_address or "", "user_agent": line.user_agent}


@api_view(["GET"], staff_only=True)
def audit_log(request):
    """The audit log, newest first, AUDIT_PAGE_SIZE per page (?page=2), with filters: ?user=<part of a
    name>, ?action=<code>, ?from= / ?to=<YYYY-MM-DD, India dates, both included>, ?q=<a word in the target,
    the name, the details or the browser>. Plus every action code with its words (the filter list).
    Read-only: only GET - there is no way to add, change or delete a line through the API."""
    user = request.GET.get("user", "").strip()[:150]
    action = request.GET.get("action", "").strip()
    find = request.GET.get("q", "").strip()[:200]
    try:
        day_from = _audit_day(request.GET.get("from", "").strip(), "from")
        day_to = _audit_day(request.GET.get("to", "").strip(), "to")
    except ValueError as exc:
        return _error(400, str(exc))
    if action and action not in audit.ACTION_WORDS:
        return _error(400, "Unknown action.")
    lines = AuditLog.objects.order_by("-created_at", "-pk")
    if user:
        lines = lines.filter(username__icontains=user)
    if action:
        lines = lines.filter(action=action)
    zone = timezone.get_current_timezone()  # day limits in India time, worked out here (no SQL time zones)
    if day_from:
        lines = lines.filter(created_at__gte=datetime.datetime.combine(day_from, datetime.time.min, tzinfo=zone))
    if day_to:
        next_day = day_to + datetime.timedelta(days=1)
        lines = lines.filter(created_at__lt=datetime.datetime.combine(next_day, datetime.time.min, tzinfo=zone))
    if find:
        lines = lines.filter(Q(target__icontains=find) | Q(username__icontains=find) | Q(details__icontains=find)
                             | Q(user_agent__icontains=find) | Q(ip_address__icontains=find))
    page = Paginator(lines, AUDIT_PAGE_SIZE).get_page(request.GET.get("page"))
    return JsonResponse({
        "lines": [_audit_line(line) for line in page.object_list],
        "page": page.number, "pages": page.paginator.num_pages, "count": page.paginator.count,
        "has_previous": page.has_previous(), "has_next": page.has_next(),
        "actions": [{"code": code, "text": text} for code, text in audit.ACTION_WORDS.items()],
        "filters": {"user": user, "action": action, "from": day_from.isoformat() if day_from else "",
                    "to": day_to.isoformat() if day_to else "", "q": find},
    })


# ------------------------------------------------------------------ Home (every user, read-only)
@api_view(["GET"])
def home_page(request):
    """The Home page in one reply (home.py): the headline numbers, the KPI cards and the user's own usage today
    and recent questions. Read-only, no AI call. A part that cannot be read (e.g. MySQL is down) has its own
    error text and the rest still comes - never a 500."""
    return JsonResponse(home.home(request.user))


@api_view(["GET"], staff_only=True)
def system_page(request):
    """The System page (home.system): the connections, the main tables and the main AI model's name - for
    administrators only. Read-only, no AI call, never a 500 for a part that cannot be read. Only names and a
    status: no host, port, user name or key."""
    return JsonResponse(home.system())


# ------------------------------------------------------------------ Insights (every user, read-only)
@api_view(["GET"])
def insights_page(request):
    """The Insights page in one reply (insights.py): the results of the ML step (ml/run_ml.py) - the sales
    forecast, customers at risk, customer groups, cross-sell suggestions and the raw-material reorder plan. Read-only
    from the ml_* tables of ss_gold, no AI call. Before the first ML run: ready false with empty parts - never
    a 500. 25-Nov: ?cross_sell=FG00006 gives only that product's top 5 cross-sell suggestions
    (insights.cross_sell_lookup; 400 for a value that cannot be a product code). 09-Dec: ?forecast_categories=1 gives
    the top product categories of each forecast month (insights.forecast_categories)."""
    if "cross_sell" in request.GET:
        status, reply = insights.cross_sell_lookup(request.GET.get("cross_sell", ""))
        return JsonResponse(reply, status=status)
    if "forecast_categories" in request.GET:  # 09-Dec: the hover lines of a forecast chart in the Assistant
        return JsonResponse(insights.forecast_categories())
    if "sales_categories" in request.GET:  # 10-Dec: the hover lines of an actual-sales chart in the Assistant
        return JsonResponse(insights.sales_categories())
    return JsonResponse(insights.build())


# ------------------------------------------------------------------ Knowledge graph (every user, read-only)
def _graph_reply(make):
    """A knowledge-graph reply: 400 for a value it cannot use, 404 for an unknown node, 503 when MySQL cannot be
    read now (MySQL's own words go to the log, not to the page). 24-Dec: the many small reads of one reply share
    one read-only connection (warehouse.one_connection)."""
    try:
        with warehouse.one_connection():
            return JsonResponse(make())
    except knowledge_graph.BadRequest as exc:
        return _error(400, str(exc))
    except knowledge_graph.NotFound as exc:
        return _error(404, str(exc))
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Knowledge graph: the SS Manufacturing data could not be read: %s", exc)
        return _error(503, knowledge_graph.MYSQL_DOWN)


@api_view(["GET"])
def graph_search(request):
    """?q=aur&types=customer,product -> up to 20 matching nodes (2 characters or more) and how many in all (total);
    &offset=20&limit=10 -> the next ones in the same order ("Show more"; limit 1..10, never past the 50th).
    17-Dec: a number such as SN-TP-0065 or CLM-00003 also finds the simulated lifecycle records it starts."""
    return _graph_reply(lambda: knowledge_graph.search(request.GET.get("q", ""), request.GET.get("types", ""),
                                                       request.GET.get("offset"), request.GET.get("limit")))


@api_view(["GET"])
def graph_node(request):
    """?type=customer&id=16&fy=2627&limit=25 -> the node, its totals in the period, its top neighbours and edges.
    17-Dec: ?type=item&id=RM0002 / ?type=supplier&id=SUP01 -> the simulated BOM card as a one-step path; also
    ?type=rfq|plan|shipment|serial|ticket|claim&id=<number> (the simulated customer lifecycle, graph_lifecycle.py).
    22-Dec: &connections=1 (the 3D view's Show connections): a product also has its sales people and states, every
    group is in order of its link's amount (else by name); &band=customer&offset=25: the next page of one group;
    &q=sak: the connections whose name or code holds the text (at most 100 characters), of every group. 23-Dec: a
    products group of more than 25 has its categories; &band=product&category=Trochoid pumps: the products of one.
    28-Dec: every card has the groups of graph_across.py too (&band=RFQS&category=won ...); type=visit&id=<number>.
    &only=customer:22&only=product:45 (with connections=1; the cards the user came through, first to last, at most 6): every
    group, count and amount only of the records linked to all of them (graph_related.py); the reply adds only, whole, left_out."""
    get = request.GET
    return _graph_reply(lambda: knowledge_graph.node(get.get("type", ""), get.get("id", ""), get.get("fy", ""),
                                                     get.get("limit"), get.get("connections") == "1",
                                                     get.get("band", ""), get.get("offset"), get.get("q", ""),
                                                     get.get("category", ""), get.getlist("only")))


@api_view(["GET"])
def graph_similar(request):
    """?customer_id=16&fy=2627&limit=10 -> the customers who buy the most of the same products."""
    return _graph_reply(lambda: knowledge_graph.similar(request.GET.get("customer_id", ""), request.GET.get("fy", ""),
                                                        request.GET.get("limit")))


@api_view(["GET"])
def graph_types(request):
    """09-Dec: ?fy=2627 -> {period, types}: the lists of the Browse start page (customers, products, categories,
    sales people, states, sale types), each with how many have sales in the period and their net sales."""
    return _graph_reply(lambda: knowledge_graph.browse_types(request.GET.get("fy", "")))


@api_view(["GET"])
def graph_browse(request):
    """09-Dec: ?type=customer&fy=2627&q=aur&parent=product:45&offset=0&limit=24 -> one page of a type's list, the
    biggest by net sales first (limit 1..48, offset 0..10,000; parent: the node the list is opened within).
    10-Dec: &step=customer:16&step=sales_person:5 (instead of parent): the list within that whole path."""
    get = request.GET
    return _graph_reply(lambda: knowledge_graph.browse(get.get("type", ""), get.get("fy", ""), get.get("q", ""),
                                                       get.get("parent", ""), get.get("offset"), get.get("limit"),
                                                       get.getlist("step")))


@api_view(["GET"])
def graph_path(request):
    """10-Dec: ?step=customer:16&step=sales_person:5&fy=2627&limit=25 -> the path as a filter: the last step as the
    top card with the numbers of the whole combination, and one band per type still left, each counted within the
    combination (knowledge_graph.drill). 400 for a bad path (an unknown or repeated type, more than 12 steps, a type
    the path fixes), 404 for an unknown node. 17-Dec: also item / supplier steps of the simulated BOM
    (&step=product:879&step=item:SA-TPH-123L - drill down, up and across; a step that is not a link of the one before
    it, or that turns the direction, is 400; an unknown item code 404; the BOM read when MySQL is down 503).
    17-Dec: also the simulated customer lifecycle (&step=customer:14&step=product:879&step=shipment:SHP-00246 -
    rfq / plan / shipment / serial / ticket / claim steps, every band filtered by the whole path; a step that is not
    a card of a band of the one before it is 400, an unknown number or records not generated 404)."""
    get = request.GET
    return _graph_reply(lambda: knowledge_graph.drill(get.getlist("step"), get.get("fy", ""), get.get("limit")))


@api_view(["GET"])
def graph_lifecycle(request):
    """17-Dec: ?step=customer:14&step=rfq:RFQ-2425-002078&...&limit=25 -> the guided Lifecycle chain (graph_guided.py):
    the fixed order customer -> RFQ -> sales person -> category -> product -> BOM part -> raw material / supplier ->
    pre-plan -> actual -> shipment, the last step as the top card and ONLY the band of the next stage (or a reason).
    400 for a step out of order or not a card of the band under the step before it, 404 for an unknown key.
    &offset=25&limit=25&q=0065: page / filter the next band only (q in a card's key or label, at most 40 characters)."""
    get = request.GET
    return _graph_reply(lambda: graph_guided.lifecycle(get.getlist("step"), get.get("limit"), get.get("offset"),
                                                       get.get("q")))


@api_view(["GET"])
def graph_lifecycle_has_bom(request):
    """17-Dec (CHANGE 2): ?id=customer:14&id=category:GCI&... (up to 50) -> {has_bom: {id: true|false}}: whether a
    search / Browse card reaches a product with a bill of materials, so the chain page can leave the others out."""
    return _graph_reply(lambda: graph_guided.has_bom(request.GET.getlist("id")))


@api_view(["POST"])
def graph_explain_node(request):
    """{"type": "customer", "id": "16", "fy": "2627"} -> {text, model, model_label, model_note, tokens, cached, node,
    period}: 3-5 sentences the AI writes about one node, only on the user's click (uses AI tokens; the same node again
    within 10 minutes: the kept reply, no tokens). The server reads the node's facts itself (graph_explain.py) - only
    the type, id and period are taken from the browser. 400 bad type / id / FY, 404 unknown node, 503 when MySQL or
    no AI model answers (a friendly message)."""
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")

    try:
        return _graph_reply(lambda: graph_explain.explain(str(data.get("type") or ""), str(data.get("id") or ""),
                                                          str(data.get("fy") or "")))
    except graph_explain.ExplainError as exc:  # no AI model answered
        return _error(exc.status, str(exc))


@csrf_exempt
def not_found(request, rest=""):
    """Any other address under /api/: 404 in JSON (never the React page or an HTML error)."""
    return _error(404, "Not found.")
