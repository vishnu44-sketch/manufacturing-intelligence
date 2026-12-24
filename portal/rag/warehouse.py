"""Read-only access to the SS Manufacturing data: the MySQL database ss_gold.

The app connects ONLY as the read-only user from .env (AI_DB_USER / AI_DB_PASSWORD,
SELECT on ss_gold only) - never as the admin user the loader uses.
Every query gets its own connection:
    SET SESSION TRANSACTION READ ONLY      -> MySQL itself refuses any change
    SET SESSION MAX_EXECUTION_TIME=30000   -> a SELECT is stopped after 30 seconds
then the query runs, at most 500 rows are kept, and the connection is closed.
24-Dec: inside `with one_connection():` (the Knowledge graph's API calls - one click is 6 to 34 small reads, and
opening a connection costs more than most of them) the reads of that thread share ONE connection, closed at the end
of the block. Each read still runs both SET statements first, so every query is as read-only and time-limited as
before; a query MySQL refuses closes that connection and the next read opens a new one.

run_select(sql)   {columns, rows, truncated} of one SELECT (the SQL guard checks it first)
run_select_params(sql, params)  the same for fixed SQL written in the code, with driver parameters (%s)
one_connection()  a `with` block whose reads (this thread's) share one read-only connection
schema()          {table: [columns]} of ss_gold, read once from information_schema
allowed_tables()  the ss_gold table names (the SQL guard allows only these)
schema_text()     the same as short text lines 'table: col1, col2, ...' for the AI prompt
"""
import contextlib
import os
import threading
from pathlib import Path

import pymysql
from dotenv import load_dotenv

REPO_DIR = Path(__file__).resolve().parents[2]  # the folder that holds manage.py
load_dotenv(REPO_DIR / ".env")  # does nothing if Django already read .env

MAX_ROWS = 500           # never more rows than this from one query
TIME_LIMIT_MS = 30_000   # MySQL stops a SELECT after 30 seconds


class WarehouseUnavailable(Exception):
    """MySQL could not be reached or the login failed (asking the AI again will not help)."""


class QueryError(Exception):
    """MySQL refused or stopped the query; the message is MySQL's own words."""


def database_name():
    """The SS Manufacturing data database (from .env, normally 'ss_gold')."""
    return os.getenv("AI_GOLD_DATABASE", "").strip() or "ss_gold"


def connect():
    """A new connection as the read-only user. The password is never printed."""
    user = os.getenv("AI_DB_USER", "").strip()
    if not user:
        raise WarehouseUnavailable("AI_DB_USER is missing in .env (the read-only MySQL user).")
    try:
        return pymysql.connect(
            host=os.getenv("MYSQL_HOST", "localhost").strip() or "localhost",
            port=int(os.getenv("MYSQL_PORT", "3306") or 3306),
            user=user,
            password=os.getenv("AI_DB_PASSWORD", ""),
            database=database_name(),
            charset="utf8mb4",
            connect_timeout=10,
            read_timeout=60,   # a little longer than the 30 s MySQL limit
            autocommit=True,
        )
    except pymysql.err.MySQLError as exc:
        # keep only MySQL's message (code + text), never the connection settings
        raise WarehouseUnavailable(f"Cannot connect to MySQL as {user}: {_mysql_message(exc)}") from None


def run_select(sql, max_rows=MAX_ROWS):
    """Run ONE checked SELECT in a read-only, time-limited session.

    Returns {"columns": [...], "rows": [[...], ...], "truncated": True if more than max_rows}.
    Raises QueryError with MySQL's message when the query fails.
    """
    return _read_only_query(sql, None, max_rows)  # no parameters, so pymysql leaves '%' in the SQL alone


def run_select_params(sql, params=(), max_rows=MAX_ROWS):
    """Run ONE fixed SELECT written in the code, with driver parameters (%s) for the values a user typed:
    pymysql quotes them, so a name such as  x' OR 1=1 --  stays plain text and never becomes SQL.
    The same read-only, time-limited session and row cap as run_select; the same reply."""
    return _read_only_query(sql, tuple(params), max_rows)


_shared = threading.local()   # .on: inside one_connection(); .conn: its open connection (None before the first read)


@contextlib.contextmanager
def one_connection():
    """24-Dec: within the block the reads of THIS thread share one read-only connection (opened by the first read,
    closed when the block ends) instead of a new one per query. Nothing else changes: the same read-only login, and
    every read still sets READ ONLY and the time limit before its query. A block inside a block shares the outer one."""
    if getattr(_shared, "on", False):
        yield
        return
    _shared.on, _shared.conn = True, None
    try:
        yield
    finally:
        conn, _shared.on, _shared.conn = _shared.conn, False, None
        if conn is not None:
            _close(conn)


def _close(conn):
    try:
        conn.close()
    except Exception:  # already gone: nothing to close
        pass


def _session(conn):
    """A cursor of the connection with the session set READ ONLY and time-limited (before EVERY query)."""
    cur = conn.cursor()
    try:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute(f"SET SESSION MAX_EXECUTION_TIME = {int(TIME_LIMIT_MS)}")
    except BaseException:
        cur.close()
        raise
    return cur


def _read_only_query(sql, params, max_rows):
    """The work of run_select / run_select_params: a new connection, READ ONLY + the time limit, the query,
    at most max_rows rows (one more is read to see if there were more), then the connection is closed.
    Inside one_connection() the connection is the block's (kept open for its next read after a query that worked;
    one that went away between two reads is replaced by a new one, once)."""
    sharing = getattr(_shared, "on", False)
    conn = _shared.conn if sharing else None
    cur = None
    if conn is not None:
        _shared.conn = None  # handed back below only after a read that worked
        try:
            cur = _session(conn)
        except pymysql.err.MySQLError:  # the kept connection went away: a new one, as without sharing
            _close(conn)
            conn = None
    if conn is None:
        conn = connect()
    keep = False
    try:
        with (cur if cur is not None else _session(conn)) as cur:
            try:
                cur.execute(sql, params)
            except pymysql.err.MySQLError as exc:
                raise QueryError(_mysql_message(exc)) from None
            columns = [d[0] for d in (cur.description or [])]
            rows = cur.fetchmany(max_rows + 1)  # one extra row tells us there were more
        keep = sharing
    finally:
        if keep:
            _shared.conn = conn
        else:
            conn.close()
    return {
        "columns": columns,
        "rows": [list(r) for r in rows[:max_rows]],
        "truncated": len(rows) > max_rows,
    }


def schema():
    """{table: [column, ...]} of every ss_gold table, in column order.
    Read once from information_schema, then kept for the life of the process.
    24-Dec: read once more when an admin approved the note of a table made AFTER this process started (new_tables.py:
    Administration > Documents > New tables), so the Assistant, the SQL guard and the MCP server see that table
    without a restart. Still only what information_schema lists for the read-only user; when that read fails the
    kept list stays."""
    global _schema_tried
    if not _schema_kept:
        _schema_kept.append(_schema_now())
    tables = _schema_kept[0]
    missing = frozenset(_approved_tables() - {name.lower() for name in tables})
    if missing and missing != _schema_tried:  # once per new set of missing names, not on every call
        _schema_tried = missing
        try:
            tables = _schema_now()
        except (WarehouseUnavailable, pymysql.err.MySQLError):
            return _schema_kept[0]
        _schema_kept[:] = [tables]
    return tables


_schema_kept = []            # [the list read from information_schema], kept for the life of the process
_schema_tried = frozenset()  # the approved tables the last extra read did not find (e.g. dropped again)


def _approved_tables():
    """The lower-case names of the tables with an approved note; none when the app's own database cannot be read
    (or outside Django: the ml/ scripts)."""
    try:
        from .. import new_tables  # imported here: it needs Django's models
        return set(new_tables.approved_names())
    except Exception:  # noqa: BLE001 - never breaks a read of the schema
        return set()


def _schema_now():
    """{table: [column, ...]} read from information_schema now."""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = %s ORDER BY table_name, ordinal_position",
                (database_name(),),
            )
            tables = {}
            for table, column in cur.fetchall():
                tables.setdefault(table, []).append(column)
    finally:
        conn.close()
    if not tables:
        raise WarehouseUnavailable(f"No tables found in {database_name()} for this MySQL user.")
    return tables


def allowed_tables():
    """The ss_gold table names in lower case - the only tables the AI may read."""
    return {name.lower() for name in schema()}


def schema_text():
    """Compact schema for the AI prompt: one line per table, 'table: col1, col2, ...'."""
    return "\n".join(f"{table}: {', '.join(columns)}" for table, columns in schema().items())


def _mysql_message(exc):
    """'(1054) Unknown column ...' from a pymysql error."""
    if len(exc.args) >= 2:
        return f"({exc.args[0]}) {exc.args[1]}"
    return str(exc)
