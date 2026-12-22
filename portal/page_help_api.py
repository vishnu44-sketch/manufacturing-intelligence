"""The JSON API of the page chat assistant (18-Dec) - every signed-in user, POST only (with the CSRF token, as every
POST of api.py: api.api_view - 401 without a sign-in, 405 for another method, 403 without the token, JSON errors).
The work is in page_help.py (its module text has the reply shapes).

POST /api/page-help/start {"page", "context"}                          -> {"greeting", "suggestions": []} (no AI call;
                                                                           19-Dec: no questions - see suggest)
POST /api/page-help/suggest {"page", "context", "history", "columns"}  -> {"suggestions": [<= 3], "tokens"}
    19-Dec owner ("only no hardcode - AI suggestion questions should come"): the chips by ONE small AI call (the opening
    ones, the ones for a new selection, the follow-ups when an answer brought none, the follow-ups of a data answer).
    No AI model answered: {"suggestions": []} with 200 (never a fixed list); 429 for its own pace (SUGGESTS_PER_MINUTE)
    and every model's daily limit - the panel then shows no chips and no error line.
POST /api/page-help/ask   {"page", "context", "question", "history", "chat_id"}
                                                                        -> {"answer", "mode", "suggestions", "chat_id",
                                                                            "question_id", "link", "rows_preview",
                                                                            "tokens", "error", "trace"}
    19-Dec (traceability step 4): mode "trace" = a trace question answered from graph_trace (page_trace.py); "trace" =
    its block with the Knowledge graph link (page_help.py module text); every other reply has "trace": null.

POST /api/page-help/ask/stream  the same body; 19-Dec: the answer streamed as Server-Sent Events (text/event-stream),
    one "data: {json}" event each: {"type": "token", "text"} a piece of the answer, {"type": "status", "text":
    "Checking the database..."} while a question goes to the Assistant, {"type": "reset"} clear the text so far,
    {"type": "done", ...the /ask reply} (its "answer" replaces the streamed text), {"type": "error", "status": 429 / 503,
    "message", ...}. The checks (400 / 404 / 429 pace) still fail as a plain JSON error before anything is sent.

400 a body that is not a JSON object / too big, an unknown page, a bad context / history / question / chat_id; 404 a chat
that is not the user's own; 429 too many asks in a minute or every AI model's daily limit; 503 no AI model answered,
MySQL or the app database down. Every error is JSON with "detail" and "error" (the friendly text) - never a 500.
"""
import json
import logging

from django.http import Http404, JsonResponse, StreamingHttpResponse

from . import page_help
from .api import _body, _chosen_model, _error, api_view

log = logging.getLogger(__name__)

TOO_BIG = "The page sent too much - please reload the page and try again."


def _posted(request):
    if len(request.body or b"") > page_help.MAX_BODY_BYTES:
        raise page_help.BadRequest(TOO_BIG)
    data = _body(request)
    if data is None:
        raise page_help.BadRequest("Send a JSON object.")
    return data


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except page_help.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except page_help.Limited as exc:
        return _error(429, str(exc), **{**empty, "error": str(exc)})
    except page_help.Unavailable as exc:
        return _error(503, str(exc), **{**empty, **exc.extra, "error": str(exc)})
    except Http404:
        raise
    except Exception:  # never a 500
        log.exception("Page help failed")
        text = page_help.agent.UNEXPECTED
        return _error(503, text, **{**empty, "error": text})


@api_view(["POST"])
def start(request):
    """{"page", "context"} -> {"greeting", "suggestions": []}: the greeting sentence by rules, 0 tokens."""
    def make():
        data = _posted(request)
        return page_help.start(data.get("page"), data.get("context"))
    return _answer(make, {"greeting": "", "suggestions": []})


@api_view(["POST"])
def suggest(request):
    """{"page", "context", "history", "columns"} -> {"suggestions", "tokens"}: the AI's questions (module text)."""
    def make():
        data = _posted(request)
        return page_help.suggest(request.user, data.get("page"), data.get("context"), data.get("history"),
                                 data.get("columns"))
    return _answer(make, {"suggestions": [], "tokens": 0})


@api_view(["POST"])
def ask(request):
    """{"page", "context", "question", "history", "chat_id"} -> the answer from the page (mode "page") or from the
    Assistant (mode "data", saved in History). 22-Dec: "model" = the AI model an administrator chose (as on the
    Assistant: staff only, '' / 'auto' = the chain's order; 400 for an unknown id)."""
    model, refused = _chosen_model(request)
    if refused:
        return refused

    def make():
        data = _posted(request)
        return page_help.ask(request.user, data.get("page"), data.get("context"), data.get("question"),
                             data.get("history"), data.get("chat_id"), model=model)
    return _answer(make, page_help.empty_reply())


SSE_TYPE = "text/event-stream"


@api_view(["POST"])
def ask_stream(request):
    """/ask streamed as Server-Sent Events (module text); "model" as /ask."""
    model, refused = _chosen_model(request)
    if refused:
        return refused
    try:
        data = _posted(request)
        prepared = page_help.prepare(request.user, data.get("page"), data.get("context"), data.get("question"),
                                     data.get("history"), data.get("chat_id"))
    except page_help.BadRequest as exc:
        return _error(400, str(exc), **{**page_help.empty_reply(), "error": str(exc)})
    except page_help.Limited as exc:
        return _error(429, str(exc), **{**page_help.empty_reply(), "error": str(exc)})
    response = StreamingHttpResponse(_events(request.user, prepared, model), content_type=SSE_TYPE)
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"  # nginx and similar proxies: pass each event on at once
    return response


def _event(event):
    return f"data: {json.dumps(event)}\n\n".encode("utf-8")


def _events(user, prepared, model=""):
    """The events of ask_stream. When the browser stops listening, a question handed to the Assistant still runs to
    the end and is saved (as on the Assistant page) - only nothing more is sent."""
    events = page_help.ask_events(user, prepared, model)
    gone = False
    while True:
        try:
            event = next(events)
        except StopIteration as finished:
            reply = finished.value
            break
        except page_help.Limited as exc:
            event, reply = {"type": "error", "status": 429, "message": str(exc)}, None
        except page_help.Unavailable as exc:
            event, reply = {"type": "error", "status": 503, **exc.extra, "message": str(exc)}, None
        except Exception:  # never a broken stream without a word
            log.exception("Streamed page help failed")
            event, reply = {"type": "error", "status": 503, "message": page_help.agent.UNEXPECTED}, None
        if event.get("type") == "error":
            if not gone:
                yield _event(event)
            return
        if gone:
            continue
        try:
            yield _event(event)
        except GeneratorExit:  # the browser left: finish quietly
            gone = True
    if not gone:
        yield _event({"type": "done", **reply})
