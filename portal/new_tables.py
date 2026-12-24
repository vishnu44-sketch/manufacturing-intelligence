"""New tables (24-Dec, Administration > Documents): a table that appears in ss_gold has no note, so the Assistant
does not know what it holds. An admin checks for such tables, lets the AI write a draft note from the table's own
columns and a few rows, corrects it and approves it - only then does the Assistant get it. Nothing is ever added
without Approve; a draft, a rejected or a removed note counts nowhere.

How the Assistant knows a table (and where an APPROVED note is hooked in):
- its notes: one piece per "## table - ..." section of docs/data_dictionary.md in Qdrant (kind 'table') -> an
  approved note is one more such piece (load / unload: lc.vectorstore.add_chunks / remove_chunks; `manage.py
  ingest_docs` rebuilds the collection from docs/*.md and adds the approved notes again - approved_chunks);
- the data dictionary read in the code (lc.memory.data_dictionary: column meanings, 'Y' / 'N' columns)
  -> approved_dictionary();
- the tables whose columns the SQL call shows (agent._picked_tables) -> approved_names(): a retrieved approved note,
  or the table's name in the question, picks that table;
- the table list of the SQL guard, the schema text and the MCP get_schema (warehouse.schema, read once per process
  from information_schema) -> read once more when an approved table is not in it (a table made after the start).
"Has no note" = the table has no "## table - ..." section in docs/data_dictionary.md and no approved note.
docs/*.md is never written by the app.

Reading ss_gold: only warehouse.run_select_params (the read-only login and session). The table list and the columns
come from information_schema with driver parameters. A table name is used in SQL only after it was matched exactly
against that list and against NAME (a-z, 0-9, _), then backtick-quoted - text a person sent never becomes SQL.
The rows read for a draft: SAMPLE_ROWS, each value cut to VALUE_CHARS.

The AI: ONE call per draft through the model chain (agent._ask_models, as graph_explain.py). When no model answers
the admin still gets a blank note with the columns to fill in by hand.

Hide (24-Dec): the admin takes a table he does not want a note for out of the "no note" list - one table, or the
whole list. It is remembered in the app's database (TableNote.hidden), so the next check does not list or count it;
"Hidden tables" shows it with Unhide. Hiding is ONLY about that list: it reads and writes nothing in the notes store
and changes nothing the Assistant sees or may query (only the status 'approved' counts there, as before). Approving
a note for a hidden table makes it a noted table like any other.
Reject is for a draft that is being reviewed (the draft is thrown out; the table stays in the list, marked rejected).

check()                    {tables: [item], hidden: [item], gone: [names], table_count}
                           item = {table, columns, can_add, why_not, status, note, by, at}
                           tables = without a note and not hidden; hidden: by / at = who hid it and when
notes()                    {approved: [note], drafts: [note], leaving: [note]}   (the app's own database only;
                           the draft of a hidden table is not in drafts)
hide(table, user)          {table, message}
hide_all(tables, user)     {hidden: [names], message}   the listed tables that are in the "no note" list now
unhide(table, user)        {table, message}
draft(table, user)         {note, ai, message}
approve(table, text, user) {note, loaded, message}
reject(table, user)        {message}
remove(table, user)        {note, unloaded, message}
load(table)                {note, loaded, message}   try the Qdrant step of an approval / a removal again
note = {table, note, status, in_notes, ai, by, at}
BadRequest -> 400, NotFound -> 404, Unavailable -> 503 (new_tables_api.py).
"""
import logging
import re
import threading
import time

from django.db import connection
from django.utils import dateformat, timezone
from langchain_core.prompts import ChatPromptTemplate

from .lc import calls, docs, memory
from .lc.calls import LcRequest
from .models import TableNote
from .rag import agent, store, warehouse

log = logging.getLogger(__name__)

NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")   # the names the data dictionary can hold ("## name - ...")
SAMPLE_ROWS = 5
VALUE_CHARS = 40          # a row value given to the AI is cut to this
COMMENT_CHARS = 200       # a column's own database comment
MOST_COLUMNS = 80         # columns given to the AI (a wider table: the rest are listed by name only)
ROWS_CHARS = 3000         # the rows text given to the AI, in all
JOIN_TABLES = 4           # other tables named per shared column
MAX_TOKENS = 1800
EFFORT = "low"
SOURCE = "approved_table_notes"   # the "file" of these pieces on the Documents page (they are in no docs file)
CACHE_SECONDS = 30        # the approved notes are read from the app's database at most this often per process
TO_CONFIRM = "to confirm"

MYSQL_DOWN = "The company data (MySQL) cannot be read right now. Please try again in a moment."
NO_TABLE = "This table is not in the database (any more). Press \"Check for new tables\" again."
BAD_NAME = "Choose a table from the list."
NAME_NOT_HANDLED = "Its name has capital letters or special characters, so a note cannot be added for it here."
HAS_NOTE = "The Assistant already has a note for this table."
APPROVED_ALREADY = "This table's note is approved already. Remove it first to write a new one."
NOT_APPROVED = "This table has no approved note."
NOTE_EMPTY = "The note is empty. Write what the table holds, then approve."
NOTE_TOO_LONG = "The note is too long (at most {most:,} characters)."
FIRST_LINE = "Keep the first line as it is: \"## {table} - \" followed by what one row is."
ONE_HEADING = "Use only one line that starts with #: the first line. Remove the other one."
AI_FAILED = ("The AI could not write a draft right now. A blank note with the table's columns is ready below - "
             "fill it in by hand, or try again later.")
AI_DRAFTED = "The AI wrote this draft from the table's columns and its first rows. Check every line before you approve."
LOADED = "Approved. The Assistant can use this table now."
NOT_LOADED = ("The note is approved and saved, but it is not in the Assistant's notes yet: {why} "
              "Press \"Load now\" to try again.")
REMOVED = "Removed. The Assistant no longer has a note for this table."
NOT_UNLOADED = ("The note is removed here, but it is still in the Assistant's notes: {why} "
                "Press \"Try again\" to take it out.")
REJECTED = "Rejected. The Assistant gets no note for this table."
NOTHING_TO_LOAD = "There is nothing to load for this table."
HIDDEN = "Hidden from this list. You can show it again under \"Hidden tables\"."
HIDDEN_ALL = "{count} tables hidden from this list. You can show them again under \"Hidden tables\"."
NOTHING_TO_HIDE = "There is no table to hide. Press \"Check for new tables\" again."
UNHIDDEN = "The table is in the list again."
NOT_HIDDEN = "This table is not hidden."
SEND_TABLES = "Send the tables to hide as a list of names."
MOST_TABLES = 2000        # names taken by one "Hide all"
STORE_DOWN = "The notes store did not answer."

TABLE_NOTE_SYSTEM_PROMPT = (
    "You write one section of the data dictionary of the MySQL database ss_gold of SS Manufacturing (a pump "
    "manufacturer). The app's SQL writer reads this section, so it must be exact.\n"
    "You get ONE table: its name, its columns (name, type, key, the database's own comment) and its first rows.\n"
    "Write exactly this and nothing else:\n"
    "## <table> - <what one row is, in a few words>\n"
    "\n"
    "<one or two plain sentences: what the table holds>\n"
    "- `<column>` <TYPE>: <what the column means>\n"
    "(one such line for EVERY column given, in the given order, the type exactly as given)\n"
    "Joins: <column = other_table.column for the columns listed under \"Columns also in other tables\"; "
    "\"to confirm\" when none is listed>\n"
    "\n"
    "Rules:\n"
    "- Describe only what the column names, types, comments and rows show. A column's comment is its meaning: use it.\n"
    "- When a meaning is not clear from them, write \"to confirm\" in that place. Never guess.\n"
    "- Never invent business rules, formulas, units, currencies, statuses or what a code stands for.\n"
    "- Never copy a row's values as facts (no names, amounts or dates from the rows); say only the kind of value.\n"
    "- A possible join is a guess from equal column names: write it with \"(to confirm)\".\n"
    "- No SQL, no code blocks, no tables, no other headings."
)
TABLE_NOTE_REQUEST = ("Table: {table}\n\nColumns (name | type | key | comment):\n{columns}\n\n"
                      "Columns also in other tables (possible joins):\n{joins}\n\nFirst rows:\n{rows}")
TABLE_NOTE_PROMPT = ChatPromptTemplate.from_messages([("system", TABLE_NOTE_SYSTEM_PROMPT),
                                                      ("human", TABLE_NOTE_REQUEST)])


def table_note_chain(llm):
    return TABLE_NOTE_PROMPT | llm


calls.CHAINS.setdefault("table_note", table_note_chain)  # so calls.chat() runs it with the app's rate-limit rules


class BadRequest(Exception):
    """What was sent cannot be used (400); str() is the text for the admin."""


class NotFound(Exception):
    """No such table / note (404)."""


class Unavailable(Exception):
    """ss_gold cannot be read now (503)."""


# ------------------------------------------------------------------ the approved notes (read by the chat's code)
_lock = threading.Lock()
_cache = {"at": -1e9, "seen": None, "names": frozenset(), "dictionary": {}}


def clear_cache():
    """Forget the kept approved notes (after an approval / a removal, and in the tests)."""
    with _lock:
        _cache.update(at=-1e9, seen=None, names=frozenset(), dictionary={})


def _approved():
    """The kept approved notes, read again from the app's database every CACHE_SECONDS (so another process - a
    second web worker, the MCP server - sees an approval within that time). A read that fails keeps the last ones."""
    with _lock:
        if time.monotonic() - _cache["at"] < CACHE_SECONDS:
            return _cache
        _cache["at"] = time.monotonic()
        try:
            if not connection.in_atomic_block:  # a long-running process (MCP): a stale connection is replaced
                connection.close_if_unusable_or_obsolete()
            rows = list(TableNote.objects.filter(status=TableNote.APPROVED)
                        .values_list("table_name", "note", "updated_at"))
        except Exception as exc:  # noqa: BLE001 - the chat must work without them
            log.debug("The approved table notes could not be read: %s", exc)
            return _cache
        seen = tuple(sorted((name, str(changed)) for name, _, changed in rows))
        if seen != _cache["seen"]:  # the same objects are kept while nothing changed
            lines = [line for _, note, _ in rows for line in note.splitlines()]
            _cache.update(seen=seen, names=frozenset(name for name, _, _ in rows),
                          dictionary=memory.parse_dictionary(lines))
        return _cache


def approved_names():
    """The names (lower case) of the tables with an approved note."""
    return _approved()["names"]


def approved_dictionary():
    """{table: {column: meaning}} of the approved notes, as lc.memory reads docs/data_dictionary.md."""
    return _approved()["dictionary"]


def chunk_id(table):
    return f"approved_table-{table}"


def chunk_of(table, note):
    """The Assistant's piece of one approved note: the same shape as a data-dictionary section (lc.docs)."""
    heading, _, body = note.strip().partition("\n")
    heading = heading.lstrip("#").strip()
    text = f"{docs.KIND_LABEL['table']}: {heading}\n\n{body.strip()}"
    return {"id": chunk_id(table), "text": text, "embed_text": docs.without_code(text), "source": SOURCE,
            "heading": heading, "kind": "table"}


def approved_chunks():
    """The pieces of every approved note, in name order (manage.py ingest_docs adds them after docs/*.md)."""
    return [chunk_of(row.table_name, row.note)
            for row in TableNote.objects.filter(status=TableNote.APPROVED).order_by("table_name")]


def after_rebuild():
    """ingest_docs rebuilt the collection from docs/*.md + the approved notes: every approved note is in it now,
    and no removed one."""
    TableNote.objects.filter(status=TableNote.APPROVED, in_notes=False).update(in_notes=True)
    TableNote.objects.exclude(status=TableNote.APPROVED).filter(in_notes=True).update(in_notes=False)


# ------------------------------------------------------------------ reading ss_gold (read-only, fixed SQL)
TABLES_SQL = ("SELECT table_name, COUNT(*) FROM information_schema.columns "
              "WHERE table_schema = %s GROUP BY table_name ORDER BY table_name")
COLUMNS_SQL = ("SELECT column_name, column_type, column_key, column_comment FROM information_schema.columns "
               "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position")
SHARED_SQL = ("SELECT column_name, table_name FROM information_schema.columns "
              "WHERE table_schema = %s AND table_name <> %s AND column_name IN ({marks}) "
              "ORDER BY column_name, table_name")
SAMPLE_SQL = "SELECT * FROM `{table}` LIMIT {rows}"   # {table}: only a name sample_rows() matched (see there)
_JOIN_COLUMN = re.compile(r"(?:_id|_code|_no|_number|_key)$")


def _read(sql, params=(), max_rows=warehouse.MAX_ROWS):
    try:
        return warehouse.run_select_params(sql, params, max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("New tables: ss_gold could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from None


def warehouse_tables():
    """{table: number of columns} of ss_gold as information_schema lists it NOW (not the list kept per process)."""
    return {str(name): int(count) for name, count in _read(TABLES_SQL, (warehouse.database_name(),))["rows"]}


def docs_tables():
    """The tables with a "## table - ..." section in docs/data_dictionary.md - the Assistant's 'table' notes."""
    from django.conf import settings

    heads = (memory._TABLE_HEAD.match(f"## {chunk['heading']}")
             for chunk in docs.load_docs(settings.BASE_DIR / "docs") if chunk["kind"] == "table")
    return {head.group(1) for head in heads if head}


def _known_table(table):
    """The table's name, only when it is exactly one of ss_gold's tables now and a name the notes can hold.
    BadRequest for anything else (a made-up name, SQL text, another database's table)."""
    if not isinstance(table, str) or not table or len(table) > 64:
        raise BadRequest(BAD_NAME)
    if table not in warehouse_tables():   # exact match against information_schema's own list
        raise NotFound(NO_TABLE) if NAME.match(table) else BadRequest(BAD_NAME)
    if not NAME.match(table):
        raise BadRequest(NAME_NOT_HANDLED)
    return table


def table_columns(table):
    """[{name, type, key, comment}] of one table (the name is a driver parameter)."""
    rows = _read(COLUMNS_SQL, (warehouse.database_name(), table))["rows"]
    return [{"name": str(name), "type": _text(kind).upper(), "key": _text(key),
             "comment": _text(comment)[:COMMENT_CHARS]} for name, kind, key, comment in rows]


def _text(value):
    """A value of information_schema or of a row as plain text ('' for none)."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            return bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return "(binary)"
    return str(value)


def shared_columns(table, columns):
    """{column: [other tables with a column of the same name]} for the id / code columns - a hint for the joins."""
    names = [c["name"] for c in columns if _JOIN_COLUMN.search(c["name"].lower())][:30]
    if not names:
        return {}
    sql = SHARED_SQL.format(marks=", ".join(["%s"] * len(names)))   # only %s marks: the names are parameters
    found = {}
    for column, other in _read(sql, (warehouse.database_name(), table, *names))["rows"]:
        found.setdefault(str(column), []).append(str(other))
    # the lookups (dim_) first: a key usually joins to its dimension
    return {column: sorted(tables, key=lambda name: (not name.startswith("dim_"), name))[:JOIN_TABLES]
            for column, tables in found.items()}


def sample_rows(table):
    """{columns, rows} of the table's first SAMPLE_ROWS rows, every value as short text.
    `table` must come from _known_table(): matched exactly against information_schema's list and NAME, so the
    backtick-quoted name below is one of ss_gold's own table names and nothing else."""
    if not NAME.match(table) or "`" in table:
        raise BadRequest(BAD_NAME)
    found = _read(SAMPLE_SQL.format(table=table, rows=int(SAMPLE_ROWS)), (), SAMPLE_ROWS)
    return {"columns": [str(c) for c in found["columns"]],
            "rows": [[_short(value) for value in row] for row in found["rows"]]}


def _short(value):
    if value is None:
        return "NULL"
    text = " ".join(_text(value).split())
    return text if len(text) <= VALUE_CHARS else text[:VALUE_CHARS - 1] + "…"


# ------------------------------------------------------------------ the list
def _when(moment):
    return dateformat.format(timezone.localtime(moment), "d M Y h:i A") if moment else ""


def _note(row):
    decided = row.status != TableNote.DRAFT
    return {"table": row.table_name, "note": row.note, "status": row.status, "in_notes": row.in_notes,
            "ai": row.written_by_ai, "by": row.decided_by_name if decided else row.drafted_by_name,
            "at": _when(row.decided_at if decided else row.drafted_at)}


def notes():
    """What the app's own database holds - no read of ss_gold, no AI call."""
    rows = list(TableNote.objects.all())
    return {"approved": [_note(r) for r in rows if r.status == TableNote.APPROVED],
            "drafts": [_note(r) for r in rows if r.status == TableNote.DRAFT and not r.hidden],
            # removed, but Qdrant could not be reached then: still in the Assistant's notes
            "leaving": [_note(r) for r in rows if r.status != TableNote.APPROVED and r.in_notes]}


def check():
    """The ss_gold tables without a note, A to Z, each with its last draft / rejection (status '' = never looked at);
    `hidden`: those of them the admin hid (not in `tables`); `gone`: approved tables that are no longer in ss_gold."""
    tables = warehouse_tables()
    noted = docs_tables()
    kept = {row.table_name: row for row in TableNote.objects.all()}
    approved = {name for name, row in kept.items() if row.status == TableNote.APPROVED}
    found, hidden = [], []
    for table in sorted(set(tables) - noted - approved):
        row = kept.get(table)
        usable = bool(NAME.match(table))
        looked_at = bool(row and row.status)
        item = {"table": table, "columns": tables[table], "can_add": usable,
                "why_not": "" if usable else NAME_NOT_HANDLED,
                "status": row.status if row else "", "note": row.note if row and row.status == "draft" else "",
                "by": _note(row)["by"] if looked_at else "", "at": _note(row)["at"] if looked_at else ""}
        if row and row.hidden:
            hidden.append({**item, "by": row.hidden_by_name, "at": _when(row.hidden_at)})
        else:
            found.append(item)
    return {"tables": found, "hidden": hidden, "gone": sorted(approved - set(tables)), "table_count": len(tables)}


# ------------------------------------------------------------------ the draft
def blank_note(table, columns):
    """The note's form without the AI: the heading and one line per column (the database's own comment when it has
    one, else "to confirm")."""
    lines = [f"## {table} - {TO_CONFIRM}: what one row is", "", f"{TO_CONFIRM.capitalize()}: what this table holds."]
    lines += [f"- `{c['name']}` {c['type']}: {c['comment'] or TO_CONFIRM}" for c in columns]
    lines.append(f"Joins: {TO_CONFIRM}")
    return "\n".join(lines)


def _request(table, columns, joins, sample):
    shown = columns[:MOST_COLUMNS]
    lines = [f"{c['name']} | {c['type']} | {c['key'] or '-'} | {c['comment'] or '-'}" for c in shown]
    if len(columns) > len(shown):
        lines.append("More columns (name only): " + ", ".join(c["name"] for c in columns[len(shown):]))
    rows = [" | ".join(sample["columns"])] + [" | ".join(row) for row in sample["rows"]]
    rows_text = "\n".join(rows) if sample["rows"] else "(the table has no rows)"
    return LcRequest("table_note", {
        "table": table, "columns": "\n".join(lines),
        "joins": "\n".join(f"{column}: {', '.join(tables)}" for column, tables in joins.items()) or "(none)",
        "rows": rows_text[:ROWS_CHARS]})


def tidy_draft(table, text):
    """The AI's text as a note: no code fence, the first line "## table - ...", no other heading line."""
    text = re.sub(r"^```[a-z]*[ \t]*$", "", (text or "").strip(), flags=re.M).strip()
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.lstrip().startswith("#")), None)
    title = ""
    if start is not None:
        title = lines[start].lstrip("# \t").partition(" - ")[2].strip()
        lines = lines[start + 1:]
    body = [line.lstrip("# \t") if line.lstrip().startswith("#") else line.rstrip() for line in lines]
    note = "\n".join([f"## {table} - {title or TO_CONFIRM + ': what one row is'}"] + body).strip()
    return note[:TableNote.MAX_NOTE_CHARS]


def _row_for(table):
    return TableNote.objects.filter(table_name=table).first()


def _name(user):
    return user.get_username() if user is not None else ""


def draft(table, user=None):
    """Read the table's columns and first rows, ask the AI ONCE for a draft note and keep it as a draft (not in the
    Assistant's notes). No model answered: the blank form with the columns, ai False."""
    table = _known_table(table)
    if table in docs_tables():
        raise BadRequest(HAS_NOTE)
    row = _row_for(table)
    if row and row.status == TableNote.APPROVED:
        raise BadRequest(APPROVED_ALREADY)
    columns = table_columns(table)
    if not columns:
        raise NotFound(NO_TABLE)
    joins = shared_columns(table, columns)
    sample = sample_rows(table)
    text, by_ai = "", False
    try:
        reply, _tokens, cut_off, entry = agent._ask_models(_request(table, columns, joins, sample), MAX_TOKENS,
                                                           EFFORT, agent.models_in_order(), {})
        if cut_off:
            log.warning("New tables: the draft of %s (%s) was cut at %s tokens", table, entry.model, MAX_TOKENS)
        text = tidy_draft(table, reply)
        by_ai = len(text.splitlines()) > 1
    except agent.AIUnavailable as exc:
        log.warning("New tables: no model wrote the draft of %s: %s", table, exc)
    except Exception:  # noqa: BLE001 - the admin can still write the note by hand
        log.exception("New tables: the draft of %s failed", table)
    if not by_ai:
        text = blank_note(table, columns)
    row = row or TableNote(table_name=table)
    was_leaving = row.status == TableNote.REMOVED and row.in_notes
    row.note, row.status, row.written_by_ai = text, TableNote.DRAFT, by_ai
    row.in_notes = was_leaving  # a removed note Qdrant still holds stays marked until it is taken out
    row.drafted_by, row.drafted_by_name, row.drafted_at = user, _name(user), timezone.now()
    row.decided_by, row.decided_by_name, row.decided_at = None, "", None
    row.save()
    return {"note": _note(row), "ai": by_ai, "message": AI_DRAFTED if by_ai else AI_FAILED}


# ------------------------------------------------------------------ approve / reject / remove
def checked_note(table, text):
    """The note as it is saved, or BadRequest: not empty, not too long, the first line "## table - ...", no other
    heading (one note = one table)."""
    if not isinstance(text, str) or not text.strip():
        raise BadRequest(NOTE_EMPTY)
    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n"))
    if len(text) > TableNote.MAX_NOTE_CHARS:
        raise BadRequest(NOTE_TOO_LONG.format(most=TableNote.MAX_NOTE_CHARS))
    first, _, rest = text.partition("\n")
    head = memory._TABLE_HEAD.match(first)
    if not head or head.group(1) != table or not first.partition(" - ")[2].strip():
        raise BadRequest(FIRST_LINE.format(table=table))
    if not rest.strip():
        raise BadRequest(NOTE_EMPTY)
    if any(line.lstrip().startswith("#") for line in rest.split("\n")):
        raise BadRequest(ONE_HEADING)
    return text


def _why(exc):
    if isinstance(exc, store.VectorStoreUnavailable) or str(exc) == store.STORE_EMPTY:
        return str(exc)   # written for people: no key, no address
    return STORE_DOWN


def _load(row):
    """Put the approved note's piece into the Assistant's notes -> '' or why it could not be done."""
    from .lc import vectorstore  # imported here: its imports are slow

    try:
        vectorstore.add_chunks([chunk_of(row.table_name, row.note)])
    except Exception as exc:  # noqa: BLE001 - the approval stays saved; "Load now" tries again
        log.warning("New tables: the note of %s could not be loaded: %s", row.table_name, exc)
        return _why(exc)
    return ""


def _unload(row):
    from .lc import vectorstore  # imported here: its imports are slow

    try:
        vectorstore.remove_chunks([chunk_id(row.table_name)])
    except Exception as exc:  # noqa: BLE001 - the removal stays saved; "Try again" takes it out
        log.warning("New tables: the note of %s could not be taken out: %s", row.table_name, exc)
        return _why(exc)
    return ""


def approve(table, text, user=None):
    """Save the (corrected) note as approved and load it into the Assistant's notes. Qdrant down: still approved
    and saved, loaded False with a plain message."""
    table = _known_table(table)
    if table in docs_tables():
        raise BadRequest(HAS_NOTE)
    text = checked_note(table, text)
    row = _row_for(table) or TableNote(table_name=table, drafted_by=user, drafted_by_name=_name(user),
                                       drafted_at=timezone.now())
    row.note, row.status = text, TableNote.APPROVED
    row.decided_by, row.decided_by_name, row.decided_at = user, _name(user), timezone.now()
    row.in_notes = False
    row.hidden = False   # a table with an approved note is a noted table, whatever the list said before
    row.save()
    clear_cache()
    why = _load(row)
    if not why:
        row.in_notes = True
        row.save(update_fields=["in_notes", "updated_at"])
        clear_cache()
    return {"note": _note(row), "loaded": not why, "message": NOT_LOADED.format(why=why) if why else LOADED}


def reject(table, user=None):
    """The table gets no note: its draft is thrown out. (It is listed again by the next check, marked as rejected;
    hide() takes it out of the list.)"""
    if not isinstance(table, str) or not NAME.match(table):
        raise BadRequest(BAD_NAME)
    row = _row_for(table)
    if row and row.status == TableNote.APPROVED:
        raise BadRequest(APPROVED_ALREADY)
    if row is None:
        _known_table(table)   # a row is only made for a real table
        row = TableNote(table_name=table)
    row.status = TableNote.REJECTED
    row.decided_by, row.decided_by_name, row.decided_at = user, _name(user), timezone.now()
    row.save()
    return {"message": REJECTED}


# ------------------------------------------------------------------ hide / unhide (the admin's list only)
def _without_note():
    """({table: its row or None} of the ss_gold tables without a note now, hidden or not)."""
    kept = {row.table_name: row for row in TableNote.objects.all()}
    names = set(warehouse_tables()) - docs_tables()
    return {name: kept.get(name) for name in names
            if not (kept.get(name) and kept[name].status == TableNote.APPROVED)}


def _hide(table, row, user):
    row = row or TableNote(table_name=table, status=TableNote.NONE)
    row.hidden, row.hidden_by_name, row.hidden_at = True, _name(user), timezone.now()
    row.save()


def hide(table, user=None):
    """Take one table out of the "no note" list (any of its tables, also one whose name the notes cannot hold).
    The name is only compared with ss_gold's own list - it is never a part of a SQL text. The row's status and
    note stay; the notes store is not touched."""
    if not isinstance(table, str) or not table or len(table) > 64:
        raise BadRequest(BAD_NAME)
    listed = _without_note()
    if table not in listed:
        if table in warehouse_tables():
            raise BadRequest(HAS_NOTE)
        raise NotFound(NO_TABLE) if NAME.match(table) else BadRequest(BAD_NAME)
    _hide(table, listed[table], user)
    return {"table": table, "message": HIDDEN}


def hide_all(tables, user=None):
    """Hide the tables the admin's list showed (the names it sends), each only when it is in the "no note" list
    now and not hidden yet; any other name is left out."""
    if (not isinstance(tables, list) or len(tables) > MOST_TABLES
            or any(not isinstance(name, str) for name in tables)):
        raise BadRequest(SEND_TABLES)
    listed = _without_note()
    names = sorted(name for name in set(tables) if name in listed and not (listed[name] and listed[name].hidden))
    if not names:
        raise BadRequest(NOTHING_TO_HIDE)
    for name in names:
        _hide(name, listed[name], user)
    return {"hidden": names, "message": HIDDEN if len(names) == 1 else HIDDEN_ALL.format(count=len(names))}


def unhide(table, user=None):
    """The table is listed again by the next check (no read of ss_gold: the table may be gone by now)."""
    row = _row_for(table) if isinstance(table, str) and 0 < len(table) <= 64 else None
    if row is None or not row.hidden:
        raise NotFound(NOT_HIDDEN)
    row.hidden, row.hidden_by_name, row.hidden_at = False, "", None
    row.save()
    return {"table": table, "message": UNHIDDEN}


def remove(table, user=None):
    """An approved note leaves the Assistant's notes; its text is kept (status removed). Qdrant down: removed here
    (it counts nowhere in the code at once), unloaded False with a plain message."""
    row = _row_for(table) if isinstance(table, str) and NAME.match(table) else None
    if row is None or row.status != TableNote.APPROVED:
        raise NotFound(NOT_APPROVED)
    row.status = TableNote.REMOVED
    row.decided_by, row.decided_by_name, row.decided_at = user, _name(user), timezone.now()
    row.save()
    clear_cache()
    why = _unload(row)
    row.in_notes = bool(why)
    row.save(update_fields=["in_notes", "updated_at"])
    return {"note": _note(row), "unloaded": not why,
            "message": NOT_UNLOADED.format(why=why) if why else REMOVED}


def load(table):
    """Try the Qdrant step again: load an approved note that is not in the notes yet, or take out a removed one that
    still is."""
    row = _row_for(table) if isinstance(table, str) and NAME.match(table) else None
    if row is None:
        raise NotFound(NOT_APPROVED)
    if row.status == TableNote.APPROVED:
        why = _load(row)
        row.in_notes = not why
        row.save(update_fields=["in_notes", "updated_at"])
        clear_cache()
        return {"note": _note(row), "loaded": not why, "message": NOT_LOADED.format(why=why) if why else LOADED}
    if row.in_notes:   # removed (or drafted again after a removal) but still in the Assistant's notes
        why = _unload(row)
        row.in_notes = bool(why)
        row.save(update_fields=["in_notes", "updated_at"])
        return {"note": _note(row), "loaded": False, "message": NOT_UNLOADED.format(why=why) if why else REMOVED}
    raise BadRequest(NOTHING_TO_LOAD)
