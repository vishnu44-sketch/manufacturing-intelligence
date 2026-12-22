"""The Data Catalog page (21-Dec): what the office OpenMetadata 2.0 server holds - READ-ONLY, GET requests only.

The server (OM_URL, e.g. http://host.docker.internal:8591; its REST API is <OM_URL>/api/v1) is read with a read-only
bot's token (OM_API_TOKEN, sent as "Authorization: Bearer ..."; never logged, never in a reply or an error text) and
OM_TIMEOUT seconds per call (nopsite/settings.py). An address + token an admin saved on the page
(catalog_connection.py, kept encrypted) come before OM_URL / OM_API_TOKEN; probe() tries ones not saved yet. No AI call and no MySQL here: catalog_api.py serves the page,
page_help.py builds the page robot's context with robot_context().

Endpoints used (OpenMetadata 2.0 REST API, docs.open-metadata.org/v2.0.x/api-reference + the openmetadata-spec
schemas):
    /services/databaseServices | pipelineServices | storageServices | dashboardServices   the services (list)
    /tables?fields=columns,tags,owners                       the tables (paged with "after")
    /tables/name/{fqn}?fields=columns,tags,owners,dataModel  one table; dataModel.sql / rawSql = its dbt SQL
    /dataQuality/testCases?fields=testCaseResult,testSuite,testDefinition   the data quality rules + their last result
    /dataQuality/testCases/name/{fqn}?fields=...             one rule
    /dataQuality/testCases/testCaseResults/{fqn}?startTs&endTs   a rule's result history (epoch milliseconds)
    /dataQuality/testCases/{id}/failedRowsSample             the failed records of a failed rule (TableData)
    /lineage/{type}/name/{fqn}?upstreamDepth&downstreamDepth    lineage (depth 0..3) with column links
    /containers/name/{fqn}?fields=dataModel                  a file's columns (column lineage)
    /dashboard/datamodels/name/{fqn}?fields=columns          a Power BI table's columns (column lineage)
    /pipelines?fields=pipelineStatus,tasks                   the pipelines and their last run
    /dashboards?fields=charts                                the Power BI report pages and their charts
    /containers?service=<name>                               the files of a storage service (a count)
    /search/query?q&index=table_search_index                 the tables a robot question names
Missing fields are read as empty; a 400 for a fields list is tried once more without "fields" (an older / newer
server that does not know one of them).

Reply shapes (every one also has "connected": true, "state": "connected", "error": null):
overview()          {"services": [{name, kind, service_type, description, assets}], "tables": {total, bronze, silver,
                     gold, other}, "rules": {total, passed, failed, other}, "last_run": {pipeline, status, at} | null,
                     "pipelines": [{fqn, name, service, status, at, tasks}], "dashboards": [{fqn, name, service,
                     charts}], "notes": [text], "as_of"}
quality(status)     {"status", "rules": [RULE], "counts": {total, passed, failed, other}}  status all | failed | passed
rule(fqn)           {"rule": RULE, "history": [{at, status, message, failed_rows, passed_rows}] newest first,
                     "failed_records": {"columns": [..], "rows": [[..]], "note": text | null}}
table_list(q, layer) {"q", "layer", "tables": [{fqn, name, title, layer, description, service, schema, columns,
                     table_type, rules: {passed, failed}}], "counts": {total, bronze, silver, gold, other}}
table(fqn)          {"table": {fqn, name, title, layer, description, service, database, schema, table_type, owners,
                     tags, columns: [{name, data_type, description, tags, constraint}], sql: {model_type, sql,
                     raw_sql, path} | null, rules: [RULE]}}
lineage(fqn, type)  {"center", "nodes": [{id, fqn, name, title, type, layer, service, centrable}], "edges": [{from,
                     to, columns: [{from: [..], to}], pipeline}]}   layer: files | bronze | silver | gold | report |
                     pipeline | other
column_lineage(fqn, type)  {"center", "nodes": [{id (= fqn), fqn, name, title (display name), type, layer, service, centrable (tables only),
                     more_upstream / more_downstream (22-Dec: a node LINEAGE_DEPTH steps out whose chain goes on -
                     the page loads the next steps with column_lineage(that node)),
                     failed (a FAILED rule on it or a column), affected (gets data from a failed node / column),
                     table_rules: [RULE_REF], columns: [{name, data_type, failed, affected, rules: [RULE_REF]}]}],
                     "node_edges": [{from, to, failed}], "column_edges": [{from_node, from_column, to_node, to_column,
                     failed, inferred}], "notes": [text]}   the nodes / links of lineage(); a table's columns from
                     table() (at most COLUMN_MOST, a note says when cut), a file's / Power BI table's from its entity
                     (else the columns its links name); rules = only FAILED ones; a rule on a column not shown is a
                     table rule; a link's failed = its from end is failed or affected; inferred = no column links on
                     that node link, so same-named columns are linked (COLUMN_LINKS_BY_NAME)
RULE_REF = {fqn, code (R003 from the rule name, else the title's first 3 words), title, status}
RULE ={id, fqn, name, title, description, table, table_name, column, test_type, status (passed | failed | aborted |
        queued | not_run), last_run, message, failed_rows, passed_rows, failed_pct}

Errors: NotConnected (no OM_URL / token - catalog_api answers 200 with "connected": false), TokenRefused (401),
Forbidden (403), Unreachable (no answer, a timeout, a 5xx or an unreadable reply) - all CatalogError with .state; then
NotFound (404) and BadRequest (a bad name / filter). Each call is cached CACHE_SECS in this process (clear_cache()).
"""
import logging
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
from django import db
from django.conf import settings

from . import catalog_connection

log = logging.getLogger(__name__)

CACHE_SECS = 60
PAGE_SIZE = 100            # one list call
MOST_ITEMS = 2000          # a list stops here (pages of PAGE_SIZE)
HISTORY_DAYS = 180         # a rule's result history
HISTORY_MOST = 60
FAILED_ROWS_MOST = 50      # the server keeps the first 50 failed records
CELL_CHARS = 200
TEXT_CHARS = 1500
SQL_CHARS = 20000
MAX_NAME = 512
LINEAGE_DEPTH = 3          # the API's most (0..3)

NOT_CONNECTED = "The data catalog is not connected yet."
NO_TOKEN = "The data catalog is not connected yet - its access token is not set."
UNREACHABLE = "The data catalog cannot be reached right now - please try again in a minute."
SERVER_ERROR = "The data catalog answered with an error - please try again in a minute."
TOKEN_REFUSED = "The data catalog refused the access token - an admin needs to check the catalog token."
FORBIDDEN = "The catalog token is not allowed to read this part of the catalog."
BAD_REPLY = "The data catalog sent a reply that could not be read."
NO_FAILED_ROWS_RIGHT = "The catalog token is not allowed to read the failed records."

SERVICE_KINDS = (("database", "/services/databaseServices"), ("pipeline", "/services/pipelineServices"),
                 ("storage", "/services/storageServices"), ("dashboard", "/services/dashboardServices"))
LINEAGE_TYPES = frozenset(("table", "dashboard", "pipeline", "topic", "mlmodel", "container", "searchIndex",
                           "storedProcedure", "dashboardDataModel", "apiEndpoint"))
LAYERS = ("bronze", "silver", "gold", "other")
STATUS_OF = {"success": "passed", "failed": "failed", "aborted": "aborted", "queued": "queued"}
RULE_FIELDS = "testCaseResult,testSuite,testDefinition"
_NAME_OK = re.compile(r"^[^\x00-\x1f\x7f]{1,%d}$" % MAX_NAME)
_ENTITY_LINK = re.compile(r"^<#E::(?P<type>[^:]+)::(?P<fqn>.+?)(?:::columns::(?P<column>.+?))?(?:::.*)?>$")


class CatalogError(Exception):
    """The catalog cannot be read now: str() is the friendly text, .state the page's state name."""
    state = "error"


class NotConnected(CatalogError):
    state = "not_connected"


class Unreachable(CatalogError):
    state = "unreachable"


class TokenRefused(CatalogError):
    state = "token_refused"


class Forbidden(CatalogError):
    state = "forbidden"


class NotFound(Exception):
    """404: str() is the friendly text."""


class BadRequest(Exception):
    """400: str() is the friendly text."""


# ------------------------------------------------------------------ settings and the HTTP layer
def base_url():
    """<OM_URL>/api/v1 ('' when OM_URL is empty); an OM_URL that already ends in /api or /api/v1 is fine too."""
    return _api_base(catalog_connection.current()["url"])


def _api_base(url):
    url = str(url or "").strip().rstrip("/")
    if not url:
        return ""
    url = re.sub(r"/api(?:/v1)?$", "", url)
    return f"{url}/api/v1"


def _token():
    """The bot token without a leading "Bearer " (the token may be pasted either way)."""
    token = str(catalog_connection.current()["token"] or "").strip()
    return re.sub(r"^bearer\s+", "", token, flags=re.I)


def connected():
    return bool(base_url() and _token())


def _timeout():
    try:
        return float(getattr(settings, "OM_TIMEOUT", 15) or 15)
    except (TypeError, ValueError):
        return 15.0


def _fetch(path, params):
    """(status code, the JSON body or None) of GET <base_url><path>?params - the ONLY place that talks to the server
    (tests replace it). Unreachable when no answer came."""
    try:
        reply = httpx.get(base_url() + path, params=params, timeout=_timeout(), follow_redirects=False,
                          headers={"Authorization": f"Bearer {_token()}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        log.warning("Catalog: GET %s got no answer (%s)", path, type(exc).__name__)
        raise Unreachable(UNREACHABLE) from None
    try:
        body = reply.json()
    except ValueError:
        body = None
    return reply.status_code, body


_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()
    catalog_connection.clear_cache()


PROBE_TEXT = {"unreachable": UNREACHABLE, "token_refused": "The catalog refused this access token - copy it again.",
              "forbidden": "This token is not allowed to read the catalog's tables - give the bot a view role.",
              "error": SERVER_ERROR}


def _probe_get(base, token, path, params):
    """(status code, JSON body or None) of one GET with an address + token that are not saved yet (the page's
    Test connection / Save) - tests replace it. Unreachable when no answer came."""
    try:
        reply = httpx.get(base + path, params=params, timeout=_timeout(), follow_redirects=False,
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        log.warning("Catalog: the connection test got no answer (%s)", type(exc).__name__)
        raise Unreachable(UNREACHABLE) from None
    try:
        body = reply.json()
    except ValueError:
        body = None
    return reply.status_code, body


def probe(url, token):
    """Tries an address + token: {"ok", "state", "message", "tables"} - one GET /tables?limit=1 (its paging total is
    the number of tables). Never raises for the catalog's answer; never puts the token in a text."""
    try:
        status, body = _probe_get(_api_base(url), token, "/tables", {"limit": 1})
    except Unreachable:
        return {"ok": False, "state": "unreachable", "message": PROBE_TEXT["unreachable"], "tables": None}
    if status == 200 and isinstance(body, dict):
        paging = body.get("paging") if isinstance(body.get("paging"), dict) else {}
        total = paging.get("total")
        tables = total if isinstance(total, int) else None
        text = "Connected." + (f" The catalog has {tables} tables." if tables is not None else "")
        return {"ok": True, "state": "connected", "message": text, "tables": tables}
    state = {401: "token_refused", 403: "forbidden"}.get(status, "error")
    if status == 404 or (status == 200 and not isinstance(body, dict)):
        state = "unreachable"   # an address that answers, but is not the catalog's API
        return {"ok": False, "state": state, "tables": None,
                "message": "That address answers, but it is not the catalog - check the address and port."}
    log.warning("Catalog: the connection test answered HTTP %s", status)
    return {"ok": False, "state": state, "message": PROBE_TEXT[state], "tables": None}


def _get(path, params=None, missing_ok=False):
    """The JSON of one GET (cached CACHE_SECS). missing_ok: a 404 is None instead of NotFound."""
    if not base_url():
        raise NotConnected(NOT_CONNECTED)
    if not _token():
        raise NotConnected(NO_TOKEN)
    params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    key = (base_url(), path, tuple(sorted((k, str(v)) for k, v in params.items())))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECS:
            return hit[1]
    status, body = _fetch(path, params)
    if status == 400 and "fields" in params:
        log.warning("Catalog: GET %s refused the fields %r - tried again without them", path, params["fields"])
        status, body = _fetch(path, {k: v for k, v in params.items() if k != "fields"})
    if status == 401:
        log.warning("Catalog: GET %s - the token was refused (401)", path)
        raise TokenRefused(TOKEN_REFUSED)
    if status == 403:
        log.warning("Catalog: GET %s - not allowed for this token (403)", path)
        raise Forbidden(FORBIDDEN)
    if status == 404:
        if missing_ok:
            return None
        raise NotFound("The data catalog has no such item.")
    if status != 200:
        log.warning("Catalog: GET %s answered HTTP %s", path, status)
        raise Unreachable(SERVER_ERROR)
    if not isinstance(body, (dict, list)):
        log.warning("Catalog: GET %s sent a reply that is not JSON", path)
        raise Unreachable(BAD_REPLY)
    with _lock:
        _cache[key] = (time.monotonic(), body)
    return body


def _all(path, params=None, most=MOST_ITEMS):
    """Every item of a paged list ({"data": [...], "paging": {"after": ...}}), at most `most`."""
    items, after = [], None
    while len(items) < most:
        body = _get(path, {**(params or {}), "limit": PAGE_SIZE, "after": after})
        data = body.get("data") if isinstance(body, dict) else body
        items.extend(item for item in (data or []) if isinstance(item, dict))
        paging = body.get("paging") if isinstance(body, dict) else None
        after = paging.get("after") if isinstance(paging, dict) else None
        if not after or not data:
            break
    return items[:most]


def _soft(read, notes, what):
    """read() or [] when that part is not allowed / not there (a note says so); a refused token or no answer still
    stops the whole page."""
    try:
        return read()
    except Forbidden:
        notes.append(f"The catalog token may not read the {what}.")
    except NotFound:
        pass
    return []


def _quoted(fqn):
    return urllib.parse.quote(fqn, safe="")


def check_name(fqn, what="name"):
    fqn = str(fqn or "").strip()
    if not _NAME_OK.match(fqn):
        raise BadRequest(f"That is not a catalog {what}.")
    return fqn


# ------------------------------------------------------------------ small readers
def _text(value, most=TEXT_CHARS):
    text = " ".join(str(value or "").split()) if not isinstance(value, (dict, list)) else ""
    return text if len(text) <= most else text[:most - 3] + "..."


def _name_of(ref):
    return str(ref.get("name") or "") if isinstance(ref, dict) else ""


def _short_name(fqn):
    """The last part of a fully qualified name (quotes taken off): svc.db."SCHEMA".BRZ_X -> BRZ_X."""
    parts = re.findall(r'"[^"]*"|[^.]+', str(fqn or ""))
    return parts[-1].strip('"') if parts else ""


def layer_of(name):
    """bronze / silver / gold / other from a table's name prefix (BRZ_, SLV_, DIM_ / FCT_ / RPT_)."""
    short = _short_name(name).upper()
    if short.startswith("BRZ_"):
        return "bronze"
    if short.startswith("SLV_"):
        return "silver"
    if short.startswith(("DIM_", "FCT_", "RPT_")):
        return "gold"
    return "other"


def _iso(ms):
    """An epoch time in milliseconds (or seconds) as ISO text in UTC; None when it is not a time."""
    try:
        value = float(ms)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if value > 1e11:
        value /= 1000.0
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _int(value):
    try:
        return int(value) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def _float(value):
    try:
        return round(float(value), 2) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def _tags(item):
    return [t.get("tagFQN") or t.get("name") for t in item.get("tags") or [] if isinstance(t, dict)
            and (t.get("tagFQN") or t.get("name"))]


def _owners(item):
    owners = item.get("owners") or ([item["owner"]] if isinstance(item.get("owner"), dict) else [])
    return [o.get("displayName") or o.get("name") for o in owners if isinstance(o, dict) and (o.get("displayName")
                                                                                             or o.get("name"))]


# ------------------------------------------------------------------ rules (data quality test cases)
def _rule(item):
    link = _ENTITY_LINK.match(str(item.get("entityLink") or ""))
    table = link.group("fqn") if link else str(item.get("entityFQN") or "")
    column = link.group("column") if link and link.group("column") else ""
    result = item.get("testCaseResult") if isinstance(item.get("testCaseResult"), dict) else {}
    raw = result.get("testCaseStatus") or item.get("testCaseStatus") or ""
    status = STATUS_OF.get(str(raw).lower(), "not_run")
    return {"id": str(item.get("id") or ""), "fqn": str(item.get("fullyQualifiedName") or item.get("name") or ""),
            "name": str(item.get("name") or ""), "title": _text(item.get("displayName") or item.get("name"), 200),
            "description": _text(item.get("description")), "table": table, "table_name": _short_name(table),
            "column": column.strip('"'), "test_type": _name_of(item.get("testDefinition")), "status": status,
            "last_run": _iso(result.get("timestamp")), "message": _text(result.get("result")),
            "failed_rows": _int(result.get("failedRows")), "passed_rows": _int(result.get("passedRows")),
            "failed_pct": _float(result.get("failedRowsPercentage"))}


def _rules():
    return [_rule(item) for item in _all("/dataQuality/testCases", {"fields": RULE_FIELDS, "include": "non-deleted"})]


def _counts(rules):
    passed = sum(1 for r in rules if r["status"] == "passed")
    failed = sum(1 for r in rules if r["status"] == "failed")
    return {"total": len(rules), "passed": passed, "failed": failed, "other": len(rules) - passed - failed}


_STATUS_ORDER = {"failed": 0, "aborted": 1, "queued": 2, "not_run": 3, "passed": 4}


def quality(status="all"):
    status = str(status or "all").strip().lower()
    if status not in ("all", "failed", "passed"):
        raise BadRequest("status must be all, failed or passed.")
    rules = _rules()
    shown = [r for r in rules if status == "all" or r["status"] == status]
    shown.sort(key=lambda r: (_STATUS_ORDER.get(r["status"], 9), r["table_name"].lower(), r["title"].lower()))
    return {**_ok(), "status": status, "rules": shown, "counts": _counts(rules)}


def _history_item(item):
    raw = item.get("testCaseStatus") or ""
    return {"at": _iso(item.get("timestamp")), "status": STATUS_OF.get(str(raw).lower(), "not_run"),
            "message": _text(item.get("result"), 400), "failed_rows": _int(item.get("failedRows")),
            "passed_rows": _int(item.get("passedRows"))}


def _cell(value):
    if value is None:
        return ""
    text = str(value)
    return text if len(text) <= CELL_CHARS else text[:CELL_CHARS - 3] + "..."


def _table_data(body):
    """TableData {"columns": [names], "rows": [[values]]} as text cells, at most FAILED_ROWS_MOST rows."""
    if not isinstance(body, dict):
        return [], []
    sample = body.get("failedRowsSample") if isinstance(body.get("failedRowsSample"), dict) else body
    columns = [str(c.get("name") if isinstance(c, dict) else c) for c in sample.get("columns") or []]
    rows = [[_cell(v) for v in row] for row in (sample.get("rows") or [])[:FAILED_ROWS_MOST] if isinstance(row, list)]
    return columns, rows


def rule(fqn):
    fqn = check_name(fqn, "rule name")
    item = _get(f"/dataQuality/testCases/name/{_quoted(fqn)}", {"fields": RULE_FIELDS, "include": "non-deleted"},
                missing_ok=True)
    if not isinstance(item, dict):
        raise NotFound("The data catalog has no such rule.")
    found = _rule(item)
    end = int(time.time() * 1000)
    history = []
    try:
        body = _get(f"/dataQuality/testCases/testCaseResults/{_quoted(found['fqn'] or fqn)}",
                    {"startTs": end - HISTORY_DAYS * 86400 * 1000, "endTs": end}, missing_ok=True)
        data = body.get("data") if isinstance(body, dict) else body
        history = [_history_item(h) for h in data or [] if isinstance(h, dict)]
    except Forbidden:
        history = []
    history.sort(key=lambda h: h["at"] or "", reverse=True)
    failed = {"columns": [], "rows": [], "note": None}
    if found["status"] == "failed" and found["id"]:
        try:
            columns, rows = _table_data(_get(f"/dataQuality/testCases/{_quoted(found['id'])}/failedRowsSample",
                                             missing_ok=True))
            failed.update(columns=columns, rows=rows)
        except Forbidden:
            failed["note"] = NO_FAILED_ROWS_RIGHT
    return {**_ok(), "rule": found, "history": history[:HISTORY_MOST], "failed_records": failed}


# ------------------------------------------------------------------ tables
def _table_summary(item, rules_by_table):
    fqn = str(item.get("fullyQualifiedName") or item.get("name") or "")
    mine = rules_by_table.get(fqn, [])
    return {"fqn": fqn, "name": str(item.get("name") or _short_name(fqn)),
            "title": _text(item.get("displayName") or item.get("name"), 200), "layer": layer_of(item.get("name") or fqn),
            "description": _text(item.get("description"), 600), "service": _name_of(item.get("service")),
            "schema": _name_of(item.get("databaseSchema")), "columns": len(item.get("columns") or []),
            "column_names": [str(c.get("name")) for c in item.get("columns") or [] if isinstance(c, dict)][:80],
            "table_type": str(item.get("tableType") or ""),
            "rules": {"passed": sum(1 for r in mine if r["status"] == "passed"),
                      "failed": sum(1 for r in mine if r["status"] == "failed")}}


def _by_table(rules):
    found = {}
    for r in rules:
        found.setdefault(r["table"], []).append(r)
    return found


def _tables():
    return _all("/tables", {"fields": "columns,tags,owners", "include": "non-deleted"})


def _layer_counts(tables):
    counts = {layer: 0 for layer in LAYERS}
    for t in tables:
        counts[t["layer"]] += 1
    return {"total": len(tables), **counts}


def _summaries(notes=None):
    notes = [] if notes is None else notes
    rules = _soft(_rules, notes, "data quality rules")
    by_table = _by_table(rules)
    return [_table_summary(item, by_table) for item in _tables()], rules


def table_list(q="", layer="all"):
    q, layer = str(q or "").strip()[:100], str(layer or "all").strip().lower()
    if layer not in ("all", *LAYERS):
        raise BadRequest("layer must be all, bronze, silver, gold or other.")
    tables, _ = _summaries()
    words = q.lower().split()

    def hits(t):
        text = " ".join([t["fqn"], t["title"], t["description"], *t["column_names"]]).lower()
        return all(w in text for w in words)

    shown = [t for t in tables if (layer == "all" or t["layer"] == layer) and hits(t)]
    shown.sort(key=lambda t: (LAYERS.index(t["layer"]), t["name"].lower()))
    return {**_ok(), "q": q, "layer": layer, "tables": shown, "counts": _layer_counts(tables)}


def _column(c):
    return {"name": str(c.get("name") or ""), "data_type": str(c.get("dataTypeDisplay") or c.get("dataType") or ""),
            "description": _text(c.get("description"), 600), "tags": _tags(c),
            "constraint": str(c.get("constraint") or "")}


def _columns(item):
    found = []
    for c in item.get("columns") or []:
        if not isinstance(c, dict):
            continue
        found.append(_column(c))
        for child in c.get("children") or []:   # a struct's fields, one level
            if isinstance(child, dict):
                found.append({**_column(child), "name": f"{c.get('name')}.{child.get('name')}"})
    return found


def _sql(item):
    model = item.get("dataModel") if isinstance(item.get("dataModel"), dict) else {}
    sql, raw = str(model.get("sql") or "")[:SQL_CHARS], str(model.get("rawSql") or "")[:SQL_CHARS]
    if not (sql or raw):
        return None
    return {"model_type": str(model.get("modelType") or ""), "sql": sql, "raw_sql": raw,
            "path": str(model.get("path") or "")}


def table(fqn):
    fqn = check_name(fqn, "table name")
    item = _get(f"/tables/name/{_quoted(fqn)}", {"fields": "columns,tags,owners,dataModel", "include": "non-deleted"},
                missing_ok=True)
    if not isinstance(item, dict):
        raise NotFound("The data catalog has no such table.")
    full = str(item.get("fullyQualifiedName") or fqn)
    rules = [r for r in _soft(_rules, [], "data quality rules") if r["table"] == full]
    rules.sort(key=lambda r: (_STATUS_ORDER.get(r["status"], 9), r["title"].lower()))
    return {**_ok(), "table": {
        "fqn": full, "name": str(item.get("name") or _short_name(full)),
        "title": _text(item.get("displayName") or item.get("name"), 200), "layer": layer_of(item.get("name") or full),
        "description": _text(item.get("description"), 4000), "service": _name_of(item.get("service")),
        "database": _name_of(item.get("database")), "schema": _name_of(item.get("databaseSchema")),
        "table_type": str(item.get("tableType") or ""), "owners": _owners(item), "tags": _tags(item),
        "columns": _columns(item), "sql": _sql(item), "rules": rules}}


# ------------------------------------------------------------------ lineage
_FILE_TYPES = ("container", "file", "spreadsheet", "worksheet", "directory")
_REPORT_TYPES = ("dashboard", "chart", "dashboarddatamodel")


def node_layer(entity_type, name, service=""):
    kind = str(entity_type or "").lower()
    if kind in _FILE_TYPES or re.search(r"\.(xlsx?|csv)$", str(name or ""), re.I):
        return "files"
    if kind in _REPORT_TYPES:
        return "report"
    if kind == "pipeline":
        return "pipeline"
    if kind == "table":
        layer = layer_of(name)
        return "files" if layer == "other" and "file" in str(service or "").lower() else layer
    return "other"


def _node(ref):
    """A lineage node from an entity reference (or a search-lineage {"entity": {...}} entry)."""
    if isinstance(ref.get("entity"), dict):
        ref = ref["entity"]
    fqn = str(ref.get("fullyQualifiedName") or ref.get("name") or "")
    kind = str(ref.get("type") or ref.get("entityType") or "")
    service = _name_of(ref.get("service")) or fqn.split(".", 1)[0]
    return {"id": str(ref.get("id") or fqn), "fqn": fqn, "name": str(ref.get("name") or _short_name(fqn)),
            "title": _text(ref.get("displayName") or ref.get("name") or _short_name(fqn), 200), "type": kind,
            "layer": node_layer(kind, ref.get("name") or fqn, service), "service": service,
            "centrable": kind in LINEAGE_TYPES}


def _end(value, ids):
    """An edge end (an id, or an entity reference) as a node fqn."""
    if isinstance(value, dict):
        return ids.get(str(value.get("id") or ""), str(value.get("fullyQualifiedName") or ""))
    return ids.get(str(value or ""), "")


def _edge(edge, ids):
    details = edge.get("lineageDetails") if isinstance(edge.get("lineageDetails"), dict) else {}
    columns = []
    for c in details.get("columnsLineage") or edge.get("columns") or []:
        if isinstance(c, dict) and c.get("toColumn"):
            columns.append({"from": [_short_name(f) for f in c.get("fromColumns") or []],
                            "to": _short_name(c["toColumn"])})
    pipeline = details.get("pipeline") if isinstance(details.get("pipeline"), dict) else None
    return {"from": _end(edge.get("fromEntity"), ids), "to": _end(edge.get("toEntity"), ids), "columns": columns,
            "pipeline": (pipeline.get("displayName") or pipeline.get("name")) if pipeline else None}


def lineage(fqn, entity_type="table", up=LINEAGE_DEPTH, down=LINEAGE_DEPTH):
    fqn = check_name(fqn, "name")
    entity_type = str(entity_type or "table").strip()
    if entity_type not in LINEAGE_TYPES:
        raise BadRequest("type must be one of: " + ", ".join(sorted(LINEAGE_TYPES)) + ".")
    body = _get(f"/lineage/{entity_type}/name/{_quoted(fqn)}",
                {"upstreamDepth": up, "downstreamDepth": down}, missing_ok=True)
    if not isinstance(body, dict):
        raise NotFound("The data catalog has no lineage for that name.")
    raw_nodes = body.get("nodes") or []
    raw_nodes = list(raw_nodes.values()) if isinstance(raw_nodes, dict) else list(raw_nodes)  # 2.0 search shape: a map
    if isinstance(body.get("entity"), dict):
        raw_nodes.insert(0, {**body["entity"], "type": body["entity"].get("type") or entity_type})
    nodes, seen = [], set()
    for ref in raw_nodes:
        if isinstance(ref, dict):
            node = _node(ref)
            if node["fqn"] and node["fqn"] not in seen:
                seen.add(node["fqn"])
                nodes.append(node)
    ids = {n["id"]: n["fqn"] for n in nodes}
    edges, pairs = [], set()
    for key in ("upstreamEdges", "downstreamEdges"):
        raw = body.get(key) or []
        for e in (raw.values() if isinstance(raw, dict) else raw):
            if not isinstance(e, dict):
                continue
            edge = _edge(e, ids)
            if edge["from"] in seen and edge["to"] in seen and (edge["from"], edge["to"]) not in pairs:
                pairs.add((edge["from"], edge["to"]))
                edges.append(edge)
    center = str(body["entity"].get("fullyQualifiedName") or fqn) if isinstance(body.get("entity"), dict) else fqn
    return {**_ok(), "center": center, "nodes": nodes, "edges": edges}


# ------------------------------------------------------------------ column lineage (21-Dec: the page's column view)
COLUMN_MOST = 80               # columns of one node
COLUMN_LINKS_BY_NAME = True    # a node link without column links: same-named columns are linked ("inferred": true)
COLUMN_READERS = 6             # node column reads at the same time
_CODE_AT_START = re.compile(r"^(R\d{2,4})(?![0-9])", re.I)


def rule_code(r):
    """The rule's short code: R003 from "R003_brz_sales_orders_..." (its name, else its title); else the first 3 words
    of its title."""
    for text in (r.get("name"), r.get("title")):
        found = _CODE_AT_START.match(str(text or "").strip())
        if found:
            return found.group(1).upper()
    return " ".join(str(r.get("title") or r.get("name") or "").split()[:3])


def _rule_ref(r):
    return {"fqn": r["fqn"], "code": rule_code(r), "title": r["title"], "status": r["status"]}


def _node_columns(node):
    """[{name, data_type}] of a lineage node: a table's from table(); a file's (container) from its dataModel; a Power BI
    table's (dashboardDataModel) from its columns; [] for the rest or when the catalog does not give them."""
    kind = node["type"].lower()
    try:
        if kind == "table":
            found = table(node["fqn"])["table"]["columns"]
        elif kind == "container":
            item = _get(f"/containers/name/{_quoted(node['fqn'])}", {"fields": "dataModel"}, missing_ok=True)
            model = item.get("dataModel") if isinstance(item, dict) else None
            found = _columns(model) if isinstance(model, dict) else []
        elif kind == "dashboarddatamodel":
            item = _get(f"/dashboard/datamodels/name/{_quoted(node['fqn'])}", {"fields": "columns"}, missing_ok=True)
            found = _columns(item) if isinstance(item, dict) else []
        else:
            found = []
    except (NotFound, Forbidden, BadRequest):
        found = []
    return [{"name": c["name"], "data_type": c["data_type"]} for c in found if c["name"]]


def _all_node_columns(nodes):
    """_node_columns of every node, COLUMN_READERS at a time (one GET each, ~0.4 s cold on the office server); a refused
    token or no answer still stops the page."""
    def read(node):
        try:
            return _node_columns(node)
        finally:
            db.connections.close_all()   # this worker thread's own (the saved connection's cache may read the app DB)
    if len(nodes) <= 1:
        return [_node_columns(n) for n in nodes]
    with ThreadPoolExecutor(max_workers=COLUMN_READERS) as pool:
        return list(pool.map(read, nodes))


def _reach(starts, links):
    """Every key reached from the starts over the links (a start counts only when it is reached again)."""
    seen, todo = set(), list(starts)
    while todo:
        for nxt in links.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


def _steps(center, edges):
    """How many links each node is before ("up") and after ("down") the centre: ({fqn: steps}, {fqn: steps})."""
    before, after = {}, {}
    for e in edges:
        before.setdefault(e["to"], []).append(e["from"])
        after.setdefault(e["from"], []).append(e["to"])
    out = []
    for links in (before, after):
        steps, todo = {center: 0}, [center]
        while todo:
            now = todo.pop(0)
            for nxt in links.get(now, ()):
                if nxt not in steps:
                    steps[nxt] = steps[now] + 1
                    todo.append(nxt)
        out.append(steps)
    return out[0], out[1]


def _has_more(node, direction, known):
    """22-Dec: does the catalog have a link before ("up") / after ("down") a node at the edge of the 3-step limit that
    is not drawn yet? One small lineage read (1 step that way), cached; False when it cannot be read."""
    kind = node["type"]
    if kind not in LINEAGE_TYPES:
        return False
    try:
        flow = lineage(node["fqn"], kind, 1 if direction == "up" else 0, 1 if direction == "down" else 0)
    except (NotFound, Forbidden, BadRequest):
        return False
    end = "from" if direction == "up" else "to"
    here = "to" if direction == "up" else "from"
    return any(e[here] == flow["center"] and e[end] not in known for e in flow["edges"])


def _more_steps(flow):
    """{fqn: {"up": bool, "down": bool}} for the nodes LINEAGE_DEPTH links from the centre - the chain may go on there
    (OpenMetadata gives at most LINEAGE_DEPTH steps each way). Read COLUMN_READERS at a time."""
    up, down = _steps(flow["center"], flow["edges"])
    known = {n["fqn"] for n in flow["nodes"]}
    by_fqn = {n["fqn"]: n for n in flow["nodes"]}
    checks = [(f, "up") for f, k in up.items() if k >= LINEAGE_DEPTH and f in by_fqn] + \
             [(f, "down") for f, k in down.items() if k >= LINEAGE_DEPTH and f in by_fqn]
    if not checks:
        return {}

    def check(job):
        try:
            return _has_more(by_fqn[job[0]], job[1], known)
        finally:
            db.connections.close_all()
    with ThreadPoolExecutor(max_workers=COLUMN_READERS) as pool:
        found = list(pool.map(check, checks))
    more = {}
    for (f, way), yes in zip(checks, found):
        more.setdefault(f, {"up": False, "down": False})[way] = yes
    return more


def column_lineage(fqn, entity_type="table"):
    """The end-to-end lineage of lineage() (3 steps up and down) with every node's columns, the FAILED rules on them,
    the column links and which columns / nodes get data from a failed one ("affected")."""
    flow = lineage(fqn, entity_type)
    notes = []
    failed_by_table = {}
    for r in _soft(_rules, notes, "data quality rules"):
        if r["status"] == "failed":
            failed_by_table.setdefault(r["table"].lower(), []).append(r)

    nodes, columns_of = [], {}           # columns_of[fqn][column name lower] = the column dict
    for n, columns in zip(flow["nodes"], _all_node_columns(flow["nodes"])):
        if len(columns) > COLUMN_MOST:
            notes.append(f"Only the first {COLUMN_MOST} of the {len(columns)} columns of {n['name']} are shown.")
            columns = columns[:COLUMN_MOST]
        cols = [{**c, "failed": False, "affected": False, "rules": []} for c in columns]
        by_name = {c["name"].lower(): c for c in cols}
        table_rules = []
        for r in failed_by_table.get(n["fqn"].lower(), []):
            column = by_name.get(r["column"].lower()) if r["column"] else None
            if column is not None:
                column["rules"].append(_rule_ref(r))
                column["failed"] = True
            else:                         # a rule on the whole table (or on a column not shown)
                table_rules.append(_rule_ref(r))
        nodes.append({"id": n["fqn"], "fqn": n["fqn"], "name": n["name"], "title": n["title"], "type": n["type"],
                      "layer": n["layer"],
                      "service": n["service"], "centrable": n["type"].lower() == "table",
                      "failed": bool(table_rules) or any(c["failed"] for c in cols), "affected": False,
                      "table_rules": table_rules, "columns": cols})
        columns_of[n["fqn"]] = by_name
    by_fqn = {n["fqn"]: n for n in nodes}
    # a file / report node the catalog gave no columns: the columns its links name
    from_links = {n["fqn"] for n in nodes if not n["columns"] and n["type"].lower() != "table"}

    def column(node_fqn, name):
        key = str(name or "").lower()
        if not key:
            return None
        node = by_fqn[node_fqn]
        if key not in columns_of[node_fqn] and node_fqn in from_links and len(node["columns"]) < COLUMN_MOST:
            node["columns"].append({"name": str(name), "data_type": "", "failed": False, "affected": False, "rules": []})
            columns_of[node_fqn][key] = node["columns"][-1]
        return columns_of[node_fqn].get(key)

    column_edges, seen = [], set()

    def add(src, src_col, dst, dst_col, inferred):
        a, b = column(src, src_col), column(dst, dst_col)
        if a is None or b is None or (src, a["name"], dst, b["name"]) in seen:
            return
        seen.add((src, a["name"], dst, b["name"]))
        column_edges.append({"from_node": src, "from_column": a["name"], "to_node": dst, "to_column": b["name"],
                             "failed": False, "inferred": inferred})

    for e in flow["edges"]:
        if e["from"] not in by_fqn or e["to"] not in by_fqn:
            continue
        for c in e["columns"]:
            for f in c["from"]:
                add(e["from"], f, e["to"], c["to"], False)
        if not e["columns"] and COLUMN_LINKS_BY_NAME:
            for c in list(by_fqn[e["from"]]["columns"]):
                if c["name"].lower() in columns_of[e["to"]]:
                    add(e["from"], c["name"], e["to"], c["name"], True)

    # what gets data from a failed column / node
    col_links = {}
    for ce in column_edges:
        col_links.setdefault((ce["from_node"], ce["from_column"].lower()), []).append(
            (ce["to_node"], ce["to_column"].lower()))
    failed_cols = {(n["fqn"], c["name"].lower()) for n in nodes for c in n["columns"] if c["failed"]}
    affected_cols = _reach(failed_cols, col_links)
    for node_fqn, key in affected_cols:
        columns_of[node_fqn][key]["affected"] = True
    bad_cols = failed_cols | affected_cols
    for ce in column_edges:
        ce["failed"] = (ce["from_node"], ce["from_column"].lower()) in bad_cols
    node_links = {}
    for e in flow["edges"]:
        node_links.setdefault(e["from"], []).append(e["to"])
    affected_nodes = _reach([n["fqn"] for n in nodes if n["failed"]], node_links) | {f for f, _ in affected_cols}
    for n in nodes:
        n["affected"] = n["fqn"] in affected_nodes
    node_edges = [{"from": e["from"], "to": e["to"],
                   "failed": by_fqn[e["from"]]["failed"] or by_fqn[e["from"]]["affected"]}
                  for e in flow["edges"] if e["from"] in by_fqn and e["to"] in by_fqn]
    try:   # 22-Dec: where the 3-step limit may cut the chain ("more" on the edge card)
        more = _more_steps(flow)
    except CatalogError:
        more = {}
    for n in nodes:
        n["more_upstream"] = more.get(n["fqn"], {}).get("up", False)
        n["more_downstream"] = more.get(n["fqn"], {}).get("down", False)
    return {**_ok(), "center": flow["center"], "nodes": nodes, "node_edges": node_edges, "column_edges": column_edges,
            "notes": notes}


# ------------------------------------------------------------------ services, pipelines, dashboards, overview
def _pipeline(item):
    status = item.get("pipelineStatus") if isinstance(item.get("pipelineStatus"), dict) else {}
    return {"fqn": str(item.get("fullyQualifiedName") or item.get("name") or ""), "name": str(item.get("name") or ""),
            "service": _name_of(item.get("service")), "status": str(status.get("executionStatus") or ""),
            "at": _iso(status.get("timestamp")), "tasks": len(item.get("tasks") or [])}


def _dashboard(item):
    return {"fqn": str(item.get("fullyQualifiedName") or item.get("name") or ""),
            "name": _text(item.get("displayName") or item.get("name"), 200), "service": _name_of(item.get("service")),
            "charts": len(item.get("charts") or [])}


def overview():
    notes = []
    services = []
    for kind, path in SERVICE_KINDS:
        for s in _soft(lambda p=path: _all(p, most=200), notes, f"{kind} services"):
            services.append({"name": str(s.get("name") or ""), "kind": kind, "service_type": str(s.get("serviceType") or ""),
                             "description": _text(s.get("description"), 400), "assets": None})
    tables, rules = _summaries(notes)
    pipelines = [_pipeline(p) for p in _soft(lambda: _all("/pipelines", {"fields": "pipelineStatus,tasks"}), notes,
                                             "pipelines")]
    dashboards = [_dashboard(d) for d in _soft(lambda: _all("/dashboards", {"fields": "charts"}), notes, "reports")]
    for s in services:
        if s["kind"] == "database":
            s["assets"] = sum(1 for t in tables if t["service"] == s["name"])
        elif s["kind"] == "pipeline":
            s["assets"] = sum(1 for p in pipelines if p["service"] == s["name"])
        elif s["kind"] == "dashboard":
            s["assets"] = sum(1 for d in dashboards if d["service"] == s["name"])
        elif s["kind"] == "storage":
            files = _soft(lambda n=s["name"]: _all("/containers", {"service": n}, most=500), [], "files")
            s["assets"] = len(files) if files else None
    runs = [p for p in pipelines if p["at"]]
    last = max(runs, key=lambda p: p["at"]) if runs else None
    return {**_ok(), "services": services, "tables": _layer_counts(tables), "rules": _counts(rules),
            "last_run": {"pipeline": last["name"], "status": last["status"], "at": last["at"]} if last else None,
            "pipelines": pipelines, "dashboards": dashboards, "notes": notes,
            "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def search_tables(text, size=3):
    """The fqns of the tables the search finds for a text ([] when the search cannot be used)."""
    text = " ".join(re.findall(r"[A-Za-z0-9_]{3,}", str(text or "")))[:200]
    if not text:
        return []
    try:
        body = _get("/search/query", {"q": text, "index": "table_search_index", "from": 0, "size": size})
    except (Forbidden, NotFound, Unreachable):
        return []
    hits = body.get("hits", {}) if isinstance(body, dict) else {}
    hits = hits.get("hits", []) if isinstance(hits, dict) else []
    return [str(h["_source"].get("fullyQualifiedName")) for h in hits
            if isinstance(h, dict) and isinstance(h.get("_source"), dict) and h["_source"].get("fullyQualifiedName")]


def _ok():
    return {"connected": True, "state": "connected", "error": None}


def not_connected_reply(exc, **empty):
    """The reply of a page part when the catalog is not set up: 200 with "connected": false (no error box)."""
    return {**empty, "connected": False, "state": NotConnected.state, "error": str(exc)}


# ------------------------------------------------------------------ the page robot's context (page_help.py)
ROBOT_TABLES = 2          # tables the question names, with their columns, SQL, rules and lineage
ROBOT_COLUMNS = 25
ROBOT_SQL_CHARS = 450
ROBOT_FAILED = 10
ROBOT_RULE_LIST = 20      # 22-Dec: every rule in one short line (page_help keeps at most 20 items of a list)
ROBOT_RULE_TITLE = 90
_RULE_WORDS = (("passed", re.compile(r"\bpass(ed|es|ing)?\b|\bsuccess", re.I)),
               ("failed", re.compile(r"\bfail(ed|s|ing|ures?)?\b|\bwarn(ing|ings)?\b", re.I)))


def _tables_in(text, tables):
    """The fqns of the tables a text names (by name, longest names first)."""
    text = str(text or "").lower()
    return [t["fqn"] for t in sorted(tables, key=lambda t: -len(t["name"]))
            if t["name"] and re.search(r"(?<![a-z0-9_])" + re.escape(t["name"].lower()) + r"(?![a-z0-9_])", text)]


def _named(question, hints, tables, earlier=()):
    """The tables the question (or the page's open table) names: by name in the text; 21-Dec (follow-ups like "what
    columns does it have?"): when the question names none, the ones the newest earlier turn named; else the search."""
    by_fqn = {t["fqn"]: t for t in tables}
    found = [h for h in hints if h in by_fqn]
    now = _tables_in(question, tables)
    if not now:
        for text in reversed(list(earlier or ())):
            now = _tables_in(text, tables)
            if now:
                break
    found += [f for f in now if f not in found]
    if not found and str(question or "").strip():
        found = [f for f in search_tables(question) if f in by_fqn]
    return found[:ROBOT_TABLES]


def _robot_table(fqn):
    t = table(fqn)["table"]
    try:
        flow = lineage(fqn)
        up = [e["from"] for e in flow["edges"] if e["to"] == flow["center"]]
        down = [e["to"] for e in flow["edges"] if e["from"] == flow["center"]]
        names = {n["fqn"]: n["name"] for n in flow["nodes"]}
        links = [f"{names.get(e['from'], _short_name(e['from']))} feeds {names.get(e['to'], _short_name(e['to']))}"
                 for e in flow["edges"]][:20]
    except (CatalogError, NotFound):
        up, down, names, links = [], [], {}, []
    sql = (t["sql"]["sql"] or t["sql"]["raw_sql"]) if t["sql"] else ""
    return {"table": t["name"], "fqn": fqn, "layer": t["layer"], "description": t["description"][:400],
            "columns": [f"{c['name']} {c['data_type']}" + (f" - {c['description'][:80]}" if c["description"] else "")
                        for c in t["columns"][:ROBOT_COLUMNS]],
            "column_count": len(t["columns"]),
            "rules": [f"{r['title']} ({r['column'] or 'table'}): {r['status']}" for r in t["rules"][:12]],
            "upstream": [names.get(f, _short_name(f)) for f in up], "downstream": [names.get(f, _short_name(f)) for f in down],
            "lineage_links": links, "dbt_sql": sql[:ROBOT_SQL_CHARS] + (" ..." if len(sql) > ROBOT_SQL_CHARS else "")}


ROBOT_RECORD_RULES = 5    # rules whose failed records the robot gets (22-Dec owner: was 2 - a third rule was left out)
ROBOT_RECORD_ROWS = 10   # rows per rule with 1 or 2 rules; more rules share ROBOT_RECORD_TOTAL (at least 3 each)
ROBOT_RECORD_TOTAL = 20
ROBOT_RECORD_CELL = 60
_RULE_CODE = re.compile(r"(?<![A-Za-z0-9])(R\d{2,4})(?![0-9])", re.I)
_RECORD_WORDS = re.compile(r"\b(records?|rows?|samples?|examples?|entries|which (orders?|ids?|lines?)"
                           r"|it|its|this|that|these|those|them|they|same|above)\b", re.I)   # + a follow-up's words


def _rules_in(text, rules):
    """The rules a text names - by their code (R001 ...) or their full name - in the order they appear."""
    found = []
    lower = str(text or "").lower()
    for r in rules:
        if r["name"] and r["name"].lower() in lower and r not in found:
            found.append(r)
    for code in _RULE_CODE.findall(str(text or "")):
        for r in rules:
            name = (r["name"] or r["title"] or "").upper()
            if (name == code.upper() or name.startswith(code.upper() + "_")) and r not in found:
                found.append(r)
    return found


def _named_rules(question, earlier, rules):
    """The rules whose failed records the robot gets: the ones the question names; for 'show me those records' (no
    rule named) the ones the earlier turns named, newest first."""
    found = _rules_in(question, rules)
    if not found and _RECORD_WORDS.search(str(question or "")):
        for text in reversed(list(earlier or ())):
            found = _rules_in(text, rules)
            if found:
                break
        # 22-Dec owner: "give me the records of the failed rules" with no rule named anywhere - every failed rule
        if not found and _RULE_WORDS[1][1].search(str(question or "")):
            found = [r for r in rules if r["status"] == "failed"]
    return found[:ROBOT_RECORD_RULES]


def _record_rows(n):
    """Rows per rule when the robot gets the failed records of n rules (the prompt has room for about 20)."""
    return ROBOT_RECORD_ROWS if n <= 2 else max(3, ROBOT_RECORD_TOTAL // n)


def _robot_records(r, most=ROBOT_RECORD_ROWS):
    records = rule(r["fqn"])["failed_records"]
    rows = [[str(cell if cell is not None else "")[:ROBOT_RECORD_CELL] for cell in row]
            for row in records["rows"][:most]]
    return {"rule": r["title"], "fqn": r["fqn"], "table": r["table_name"], "status": r["status"],
            "columns": records["columns"],
            "rows": rows, "rows_kept": len(records["rows"]), "note": records["note"]}


def _rule_list(rules, question=""):
    """22-Dec: every rule as one short line ("R006 - <title> - TABLE.column: passed") so the robot can list all,
    the passed or the failed rules. The result the question asks for (passed / failed) comes first; then failed,
    other, passed. At most ROBOT_RULE_LIST lines - "shown" says how many of how many."""
    wanted = next((status for status, words in _RULE_WORDS if words.search(question or "")), None)
    rank = {"failed": 0, "passed": 2}

    def order(r):
        return (0 if wanted and r["status"] == wanted else 1, rank.get(r["status"], 1),
                str(r.get("table_name") or ""), str(r.get("title") or ""))

    lines = []
    for r in sorted(rules, key=order)[:ROBOT_RULE_LIST]:
        code, title = rule_code(r), str(r.get("title") or r.get("name") or "")[:ROBOT_RULE_TITLE]
        place = ".".join(x for x in (str(r.get("table_name") or ""), str(r.get("column") or "")) if x)
        name = title if title.upper().startswith(code.upper()) else f"{code} - {title}"
        lines.append(f"{name} - {place or 'no table'}: {r['status']}")
    return {"shown": f"{len(lines)} of {len(rules)} rules", "rules": lines}


def robot_context(question="", hints=(), earlier=()):
    """What the page robot answers from: the overview, every rule in one line (all_rules), the failed rules, the tables the question names (their
    columns, rules, dbt SQL and lineage) and the failed records of the rules it names (or the earlier turns named, for
    'show me those records'). CatalogError when the catalog cannot be read."""
    view = overview()
    tables, rules = _summaries()
    failed = [r for r in rules if r["status"] == "failed"]
    t, q = view["tables"], view["rules"]
    services = ", ".join(f"{s['name']} ({s['service_type'] or s['kind']})" for s in view["services"])
    summary = [f"Tables: {t['total']} - bronze {t['bronze']}, silver {t['silver']}, gold {t['gold']}, other {t['other']}",
               f"Data quality rules: {q['total']} - {q['passed']} passed, {q['failed']} failed, {q['other']} other",
               f"Services: {services or 'none'}",
               f"Report pages: {len(view['dashboards'])}"]
    if view["last_run"]:
        summary.insert(2, f"Last pipeline run: {view['last_run']['pipeline']} {view['last_run']['status']} at "
                          f"{view['last_run']['at']}")
    hints = [h for h in (hints or ()) if isinstance(h, str)]
    named = []
    for fqn in _named(question, hints, tables, earlier):
        try:
            named.append(_robot_table(fqn))
        except (NotFound, Forbidden):
            continue
    records = []
    asked = _named_rules(question, earlier, rules)
    for r in asked:
        try:
            records.append(_robot_records(r, _record_rows(len(asked))))
        except (NotFound, Forbidden):
            continue
    return {"connected": True, "title": "Data Catalog", "summary": summary,
            "all_rules": _rule_list(rules, question),
            "failed_rules": [{"rule": r["title"], "table": r["table_name"], "column": r["column"], "last_run": r["last_run"],
                              "message": r["message"][:300], "failed_rows": r["failed_rows"]} for r in failed[:ROBOT_FAILED]],
            # failed_records before named_tables: the prompt's size cut never drops the records that were asked for
            "failed_records": records,
            "named_tables": named,
            "selection": {"tables": sorted(t["name"] for t in tables), "rules": [r["title"] for r in failed]}}
