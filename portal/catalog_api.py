"""The JSON API of the Data Catalog page (21-Dec) - every signed-in user reads (GET); only admins set the connection.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads are in catalog_om.py (the office OpenMetadata server, GET requests with a read-only bot token - the
token never leaves the server); the reply shapes are in its module text.

GET /api/catalog/overview                  services, tables by layer, rule pass / fail counts, the last pipeline run
GET /api/catalog/quality?status=failed     the data quality rules (status all - the default - / failed / passed)
GET /api/catalog/quality/<rule fqn>        one rule: its result history and the failed records
GET /api/catalog/tables?q=..&layer=gold    the tables (search over names, descriptions, column names; layer all /
                                           bronze / silver / gold / other)
GET /api/catalog/table/<table fqn>         one table: columns, description, dbt SQL, its rules
GET /api/catalog/lineage/<fqn>?type=table  the lineage around one entity (3 steps up and down) with column links
GET /api/catalog/column-lineage/<fqn>?type=table   the same lineage with every node's columns, the failed rules on
                                           them and the column-to-column links (failed / affected marked)

Not connected (no OM_URL or token): 200 with "connected": false, "state": "not_connected" and the reply's empty
shape. 400 a bad filter or name; 404 a name the catalog does not have; 503 with "state" unreachable / token_refused /
forbidden / error and a friendly text when the catalog cannot be read now - never a 500, never the token.
"""
import logging
import re

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from . import audit, catalog_connection, catalog_om, services
from .api import _body, _error, api_view
from .models import CatalogChat

log = logging.getLogger(__name__)

UNEXPECTED = "The data catalog could not be read - please try again."


def _fail(code, text, empty, **more):
    """A JSON error as api._error ({"detail", ...}) - built here, as a reply field may be called "status"."""
    return JsonResponse({"detail": text, **empty, **more, "error": text}, status=code)


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except catalog_om.NotConnected as exc:
        return JsonResponse(catalog_om.not_connected_reply(exc, **empty))
    except catalog_om.CatalogError as exc:
        return _fail(503, str(exc), empty, connected=True, state=exc.state)
    except catalog_om.BadRequest as exc:
        return _fail(400, str(exc), empty, connected=True, state="connected")
    except catalog_om.NotFound as exc:
        return _fail(404, str(exc), empty, connected=True, state="connected")
    except Exception:  # never a 500 (and never a text that could carry a setting)
        log.exception("The data catalog page failed")
        return _fail(503, UNEXPECTED, empty, connected=True, state="error")


@api_view(["GET"])
def overview(request):
    return _answer(catalog_om.overview,
                   {"services": [], "tables": None, "rules": None, "last_run": None, "pipelines": [], "dashboards": [],
                    "notes": []})


@api_view(["GET"])
def quality(request):
    return _answer(lambda: catalog_om.quality(request.GET.get("status", "all")),
                   {"status": request.GET.get("status", "all")[:20], "rules": [], "counts": None})


@api_view(["GET"])
def rule(request, fqn):
    return _answer(lambda: catalog_om.rule(fqn),
                   {"rule": None, "history": [], "failed_records": {"columns": [], "rows": [], "note": None}})


@api_view(["GET"])
def tables(request):
    return _answer(lambda: catalog_om.table_list(request.GET.get("q", ""), request.GET.get("layer", "all")),
                   {"q": "", "layer": "all", "tables": [], "counts": None})


@api_view(["GET"])
def table(request, fqn):
    return _answer(lambda: catalog_om.table(fqn), {"table": None})


@api_view(["GET"])
def lineage(request, fqn):
    return _answer(lambda: catalog_om.lineage(fqn, request.GET.get("type", "table")),
                   {"center": None, "nodes": [], "edges": []})


@api_view(["GET"])
def column_lineage(request, fqn):
    return _answer(lambda: catalog_om.column_lineage(fqn, request.GET.get("type", "table")),
                   {"center": None, "nodes": [], "node_edges": [], "column_edges": []})


# ------------------------------------------------------------------ the connection (an admin pastes it on the page)
# GET  /api/catalog/connection          every signed-in user: connected or not, from the page or .env; admins also
#                                       get the address and the token's last 4 characters (never the token)
# POST /api/catalog/connection/test     admins: {url, token} -> {ok, state, message, tables} (an empty token = the
#                                       one in use now); nothing is saved
# POST /api/catalog/connection/save     admins: {url, token} - checked first, saved (encrypted) only when it works;
#                                       an empty token keeps the saved one
# POST /api/catalog/connection/remove   admins: forget the saved one (.env's OM_URL / OM_API_TOKEN are used again)
def _connection_input(request):
    data = _body(request)
    if data is None:
        raise catalog_connection.BadInput("Send the address and token as a JSON object.")
    return data.get("url", ""), data.get("token", "")


@api_view(["GET"])
def connection(request):
    return JsonResponse(catalog_connection.status(services.is_admin(request.user)))


@api_view(["POST"], staff_only=True)
def connection_test(request):
    try:
        url, token = _connection_input(request)
        return JsonResponse(catalog_connection.check(url, token))
    except catalog_connection.BadInput as exc:
        return _error(400, str(exc))


@api_view(["POST"], staff_only=True)
def connection_save(request):
    try:
        url, token = _connection_input(request)
        result = catalog_connection.save(url, token, request.user)
    except catalog_connection.BadInput as exc:
        return _error(400, str(exc))
    if not result["ok"]:
        return _error(400, result["message"], **{k: v for k, v in result.items() if k != "message"})
    audit.record(request, "catalog_connected", "data catalog", address=catalog_connection.current()["url"])
    return JsonResponse({**result, **catalog_connection.status(True)})


@api_view(["POST"], staff_only=True)
def connection_remove(request):
    if catalog_connection.remove():
        audit.record(request, "catalog_disconnected", "data catalog")
    return JsonResponse(catalog_connection.status(True))


# ------------------------------------------------------------------ the Chat tab's saved chats (each person's own)
# GET  /api/catalog/chats                 {"chats": [{id, title, updated_at, questions}]} newest first (at most CHATS_LISTED)
# GET  /api/catalog/chats/<id>            {id, title, updated_at, messages: [{role, kind, text}], suggestions}
# POST /api/catalog/chats/save            {id | null, messages, suggestions} -> {id, title, updated_at, questions}
#                                         (a new chat when id is null; 400 when there is no question yet)
# POST /api/catalog/chats/<id>/delete     {"deleted": true}
# Another person's chat is "not found" (404), never shown.
CHATS_LISTED = 50
CHAT_TEXT_CHARS = 6000
CHAT_TITLE_CHARS = 80
CHAT_KINDS = {"greeting": "assistant", "question": "user", "answer": "assistant"}


def _chat_lineage(message):
    """22-Dec: the table an answer's lineage drawing is about, or None (also used by page_chats_api.py)."""
    lin = message.get("lineage")
    if not isinstance(lin, dict) or not isinstance(lin.get("fqn"), str) or not lin["fqn"].strip():
        return None
    return {"fqn": lin["fqn"].strip()[:catalog_om.MAX_NAME], "name": str(lin.get("name") or "")[:200]}


def _chat_messages(raw):
    if not isinstance(raw, list):
        raise catalog_connection.BadInput("messages must be a list.")
    kept = []
    for m in raw:
        if not isinstance(m, dict) or m.get("kind") not in CHAT_KINDS or not isinstance(m.get("text"), str):
            continue
        text = m["text"].strip()[:CHAT_TEXT_CHARS]
        if text:
            kept.append({"role": CHAT_KINDS[m["kind"]], "kind": m["kind"], "text": text})
            lineage = _chat_lineage(m) if m["kind"] == "answer" else None
            if lineage:
                kept[-1]["lineage"] = lineage
    return kept[-CatalogChat.MOST_MESSAGES:]


def _chat_title(messages):
    first = next(m["text"] for m in messages if m["kind"] == "question")
    line = " ".join(first.split())
    return line if len(line) <= CHAT_TITLE_CHARS else line[:CHAT_TITLE_CHARS - 1].rsplit(" ", 1)[0] + "…"


def _chat_row(chat):
    return {"id": chat.pk, "title": chat.title, "updated_at": chat.updated_at.isoformat(),
            "questions": sum(1 for m in chat.messages if m.get("kind") == "question")}


def _own_chat(request, pk):
    return get_object_or_404(CatalogChat, pk=pk, user=request.user)


@api_view(["GET"])
def chats(request):
    rows = CatalogChat.objects.filter(user=request.user)[:CHATS_LISTED]
    return JsonResponse({"chats": [_chat_row(c) for c in rows]})


@api_view(["GET"])
def chat(request, pk):
    c = _own_chat(request, pk)
    return JsonResponse({**_chat_row(c), "messages": c.messages, "suggestions": c.suggestions})


@api_view(["POST"])
def chat_save(request):
    data = _body(request)
    if data is None:
        return _error(400, "Send the chat as a JSON object.")
    try:
        messages = _chat_messages(data.get("messages"))
    except catalog_connection.BadInput as exc:
        return _error(400, str(exc))
    if not any(m["kind"] == "question" for m in messages):
        return _error(400, "Nothing to save yet - ask a question first.")
    raw = data.get("suggestions")
    suggestions = [s.strip()[:200] for s in raw if isinstance(s, str) and s.strip()][:3] if isinstance(raw, list) else []
    pk = data.get("id")
    if pk is not None and (isinstance(pk, bool) or not str(pk).isdigit()):
        return _error(400, "id must be a chat number or null.")
    now = timezone.now()
    if pk is None:
        c = CatalogChat.objects.create(user=request.user, title=_chat_title(messages), messages=messages,
                                       suggestions=suggestions, created_at=now, updated_at=now)
    else:
        c = _own_chat(request, int(pk))
        c.messages, c.suggestions, c.updated_at = messages, suggestions, now
        c.save(update_fields=["messages", "suggestions", "updated_at"])
    return JsonResponse(_chat_row(c))


@api_view(["POST"])
def chat_delete(request, pk):
    _own_chat(request, pk).delete()
    return JsonResponse({"deleted": True})


# ------------------------------------------------------------------ a rule's failed records as Excel (the Chat tab)
# GET /api/catalog/records.xlsx?rule=<rule fqn>   every failed record the catalog keeps for the rule (up to 50)
@api_view(["GET"])
def records_excel(request):
    fqn = request.GET.get("rule", "")
    try:
        found = catalog_om.rule(fqn)
    except catalog_om.NotConnected as exc:
        return _error(503, str(exc), state="not_connected")
    except catalog_om.CatalogError as exc:
        return _error(503, str(exc), state=exc.state)
    except catalog_om.BadRequest as exc:
        return _error(400, str(exc))
    except catalog_om.NotFound as exc:
        return _error(404, str(exc))
    records, rule_info = found["failed_records"], found["rule"]
    if not records["columns"] or not records["rows"]:
        return _error(404, "The catalog keeps no failed records for this rule.")
    read_at = timezone.localtime().strftime("%d %b %Y %I:%M %p IST")
    body = services.excel_file({"columns": records["columns"], "rows": records["rows"]}, "Rule", [
        ("Rule", rule_info["name"]), ("Table", rule_info["table_name"]), ("Status", rule_info["status"]),
        ("Records", len(records["rows"])), ("Read at", read_at), ("Read by", request.user.get_username())])
    response = HttpResponse(body, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", rule_info["name"] or "rule")[:60]
    response["Content-Disposition"] = f'attachment; filename="failed_records_{name}.xlsx"'
    audit.record(request, "excel_downloaded", f"catalog rule {rule_info['name']}"[:100], rows=len(records["rows"]))
    return response
