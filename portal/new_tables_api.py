"""The JSON API of "New tables" (24-Dec, Administration > Documents) - administrators only, like the Documents page.

The same rules as api.py (api.api_view: 401 without a sign-in, 403 for a person who is not an administrator, a CSRF
token on every POST, 405 for another method, JSON errors, never an HTML page). The work and the reply shapes are in
new_tables.py. Every draft, approval, rejection, removal, hide and unhide is one line of the audit log (the table's
name only; "Hide all" writes one line per table).

GET  /api/new-tables                  the approved notes, the drafts, the notes still leaving (no read of ss_gold)
GET  /api/new-tables/check            the ss_gold tables the Assistant has no note for (+ the hidden ones, apart)
POST /api/new-tables/draft   {table}        the AI writes a draft from the columns and the first rows (ONE AI call)
POST /api/new-tables/approve {table, note}  save the note and load it into the Assistant's notes
POST /api/new-tables/reject  {table}        no note for this table (its draft is thrown out)
POST /api/new-tables/hide    {table}        take the table out of the "no note" list (nothing else changes)
POST /api/new-tables/hide-all {tables: [..]} the same for every listed table
POST /api/new-tables/unhide  {table}        list it again
POST /api/new-tables/remove  {table}        an approved note leaves the Assistant's notes
POST /api/new-tables/load    {table}        try the notes-store step of an approval / a removal again

400 a table that is not in the list / a note that cannot be saved; 404 a table or note that is not there (any more);
503 when ss_gold cannot be read now - never a 500.
"""
import logging

from django.http import JsonResponse

from . import audit, new_tables
from .api import _body, _error, api_view

log = logging.getLogger(__name__)

UNEXPECTED = "That did not work - please try again."
SEND_TABLE = 'Send the table as a JSON object: {"table": "..."}.'
SEND_TABLES = 'Send the tables as a JSON object: {"tables": ["...", "..."]}.'


def _answer(make):
    try:
        return JsonResponse(make())
    except new_tables.BadRequest as exc:
        return _error(400, str(exc))
    except new_tables.NotFound as exc:
        return _error(404, str(exc))
    except new_tables.Unavailable as exc:
        return _error(503, str(exc))
    except Exception:  # never a 500
        log.exception("New tables failed")
        return _error(503, UNEXPECTED)


def _posted(request, *more):
    """(the posted values, None) of {"table": "...", ...}, or (None, the JSON error) when it is not that."""
    data = _body(request)
    if data is None or not isinstance(data.get("table"), str) or any(not isinstance(data.get(name), str)
                                                                     for name in more):
        return None, _error(400, SEND_TABLE)
    return data, None


@api_view(["GET"], staff_only=True)
def notes(request):
    return _answer(new_tables.notes)


@api_view(["GET"], staff_only=True)
def check(request):
    return _answer(new_tables.check)


@api_view(["POST"], staff_only=True)
def draft(request):
    data, error = _posted(request)
    if error:
        return error

    def make():
        reply = new_tables.draft(data["table"], request.user)
        audit.record(request, "table_note_drafted", reply["note"]["table"], by_ai=reply["ai"])
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def approve(request):
    data, error = _posted(request, "note")
    if error:
        return error

    def make():
        reply = new_tables.approve(data["table"], data["note"], request.user)
        audit.record(request, "table_note_approved", reply["note"]["table"], loaded=reply["loaded"],
                     characters=len(reply["note"]["note"]))
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def reject(request):
    data, error = _posted(request)
    if error:
        return error

    def make():
        reply = new_tables.reject(data["table"], request.user)
        audit.record(request, "table_note_rejected", data["table"])
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def hide(request):
    data, error = _posted(request)
    if error:
        return error

    def make():
        reply = new_tables.hide(data["table"], request.user)
        audit.record(request, "table_hidden", reply["table"])
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def hide_all(request):
    data = _body(request)
    if data is None or not isinstance(data.get("tables"), list):
        return _error(400, SEND_TABLES)

    def make():
        reply = new_tables.hide_all(data["tables"], request.user)
        for table in reply["hidden"]:
            audit.record(request, "table_hidden", table, all=True)
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def unhide(request):
    data, error = _posted(request)
    if error:
        return error

    def make():
        reply = new_tables.unhide(data["table"], request.user)
        audit.record(request, "table_unhidden", reply["table"])
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def remove(request):
    data, error = _posted(request)
    if error:
        return error

    def make():
        reply = new_tables.remove(data["table"], request.user)
        audit.record(request, "table_note_removed", reply["note"]["table"], unloaded=reply["unloaded"])
        return reply
    return _answer(make)


@api_view(["POST"], staff_only=True)
def load(request):
    data, error = _posted(request)
    if error:
        return error
    return _answer(lambda: new_tables.load(data["table"]))
