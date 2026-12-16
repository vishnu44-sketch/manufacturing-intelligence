"""The assumptions register (16-Dec): a read-only reply from sim_assumptions, the ONE table of every project assumption
the SYNTHETIC production digital thread of SS Manufacturing rests on (written by ml/assumptions_register.py from the
ASSUMPTIONS lists of ml/bom_demo.py, ml/production_demo.py, ml/supply_demo.py and ml/order_to_sale_demo.py).

This module only READS it, with one fixed SQL through warehouse.run_select_params as the read-only user - no AI call,
nothing written. The table is small (under a hundred rows): it is read whole and kept CACHE_SECONDS (clear_cache()
forgets it); the filters are applied in Python, so no typed value reaches the SQL. The view is in assumptions_api.py.

register(area, status, q)    GET /api/thread/assumptions?area=&status=&q=

Reply (every key is always there; lists may be empty):
  {"ready": bool, "synthetic": true, "error": str|null, "note": str,
   "not_ready": null | {"text", "command", "missing_tables": [str]},
   "filters": {"area", "status", "q"},
   "recorded_at": 'YYYY-MM-DD'|null (the stock date the register was made for),
   "total": int (all rows), "shown": int (rows that match),
   "assumptions": [{"assumption_id", "area", "statement", "source", "approval_status", "module", "recorded_at"}],
   "areas": [{"area", "count"}], "statuses": [{"status", "count"}], "modules": [{"module", "count"}],
   "allowed_statuses": [str]}
area = one area (as listed in "areas", any case); status = one approval status (any case); q = a part of the id,
area, statement or source (at most 100 characters). A value that cannot be one raises BadRequest (400); MySQL down
raises Unavailable (503 MYSQL_DOWN); without the table the reply is ready false with the command - never a 500.
"""
import datetime
import logging
import re
import threading
import time
from collections import Counter

from .rag import warehouse

log = logging.getLogger(__name__)

TABLE = "sim_assumptions"
COMMAND = "python ml/assumptions_register.py"
ALLOWED_STATUSES = ("Unverified", "Under review", "Approved", "Rejected", "Superseded")   # = the register's
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 5000
COLUMNS = ("assumption_id", "area", "statement", "source", "approval_status", "module", "recorded_at")
TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND LEFT(table_name, 4) = 'sim_'")
READ_SQL = ("SELECT assumption_id, area, statement, source, approval_status, module, recorded_at "
            "FROM sim_assumptions ORDER BY module, assumption_id")
MYSQL_DOWN = "The assumptions register (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The assumptions register has not been made yet. An admin makes it with: python "
             "ml/assumptions_register.py (after the BOM, production, supply and order-to-sale demos).")
NOTE = ("Project assumptions of the SYNTHETIC demonstration data (SS Manufacturing production digital thread): the "
        "rules and numbers the simulated BOM, production, supply and order-to-sale records were generated with. "
        "'Unverified' = nobody has confirmed them yet; they are not the rules of any real company.")
BAD_AREA = "Choose an area from the list, e.g. Product structure (letters, digits, spaces and - / , . ( ) only)."
BAD_STATUS = f"Choose a status: {', '.join(ALLOWED_STATUSES)}."
BAD_QUERY = "Type up to 100 characters to search (letters, digits, spaces and - / , . % ( ) ' only)."
AREA = re.compile(r"[A-Za-z0-9 ,./()-]{1,60}")
QUERY = re.compile(r"[A-Za-z0-9 ,./()%'-]{1,100}")


class Unavailable(Exception):
    """MySQL cannot be read now (503)."""


class BadRequest(Exception):
    """A filter value that cannot be one (400)."""


_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def _cached(key, make, ok=lambda value: True):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < hit[2]:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value, CACHE_SECONDS if ok(value) else FAILURE_SECONDS)
    return value


def _rows(sql, params=()):
    try:
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Assumptions: the register could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): v for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _iso(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()[:10]
    return str(value)[:10] if value else None


def _read():
    found = {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}
    if TABLE not in found:
        return {"ready": False, "rows": []}
    rows = [{c: (_iso(r.get(c)) if c == "recorded_at" else ("" if r.get(c) is None else str(r.get(c))))
             for c in COLUMNS} for r in _rows(READ_SQL)]
    return {"ready": True, "rows": rows}


def _data():
    return _cached(("register",), _read, ok=lambda d: d["ready"])


def _filter(value, pattern, message):
    text = (value or "").strip()
    if text and not pattern.fullmatch(text):
        raise BadRequest(message)
    return text


def filters(area="", status="", q=""):
    """The checked filters {area, status, q}. BadRequest for a value that cannot be one."""
    area = _filter(area, AREA, BAD_AREA)
    status = (status or "").strip()
    if status:
        status = next((s for s in ALLOWED_STATUSES if s.lower() == status.lower()), None)
        if status is None:
            raise BadRequest(BAD_STATUS)
    return {"area": area, "status": status, "q": _filter(q, QUERY, BAD_QUERY)}


def _counts(rows, key, name):
    return [{name: k, "count": n} for k, n in sorted(Counter(r[key] for r in rows).items())]


def empty(f=None):
    return {"ready": False, "synthetic": True, "error": None, "note": NOTE,
            "not_ready": {"text": NOT_READY, "command": COMMAND, "missing_tables": [TABLE]},
            "filters": f or {"area": "", "status": "", "q": ""}, "recorded_at": None, "total": 0, "shown": 0,
            "assumptions": [], "areas": [], "statuses": [], "modules": [], "allowed_statuses": list(ALLOWED_STATUSES)}


def register(area="", status="", q=""):
    """The /api/thread/assumptions reply (see the module text)."""
    f = filters(area, status, q)
    data = _data()
    reply = empty(f)
    if not data["ready"]:
        return reply
    rows = data["rows"]
    words = f["q"].lower()
    shown = [r for r in rows
             if (not f["area"] or r["area"].lower() == f["area"].lower())
             and (not f["status"] or r["approval_status"] == f["status"])
             and (not words or any(words in r[c].lower() for c in ("assumption_id", "area", "statement", "source")))]
    reply.update(ready=True, not_ready=None, recorded_at=max((r["recorded_at"] for r in rows if r["recorded_at"]),
                                                             default=None),
                 total=len(rows), shown=len(shown), assumptions=shown, areas=_counts(rows, "area", "area"),
                 statuses=_counts(rows, "approval_status", "status"), modules=_counts(rows, "module", "module"))
    return reply
