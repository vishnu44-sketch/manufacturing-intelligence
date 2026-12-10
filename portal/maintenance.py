"""The Machine Health page (Predictive Maintenance, 09-Dec): read-only replies from the SIMULATED machine data.

ml/maintenance.py (a scenario of ml/run_ml.py) writes the simulated machines, runs, readings and events into ss_gold
(sim_machines, sim_production_runs, sim_machine_readings, sim_machine_events) and the model's judgement of every
reading (ml_maintenance_scores) with its held-out result (ml_maintenance_models). This module only READS them, with
fixed SQL and driver parameters through warehouse.run_select_params as the read-only user - no AI call, nothing
written. The views are in maintenance_api.py.

overview()       /api/maintenance: ready, run_at, the machines (runs, flagged runs, last run end), the products
                 (runs) and the model's held-out result
runs(machine, product)   /api/maintenance/runs: one row per run, newest last
run_detail(run_id)       /api/maintenance/run: one run with its readings (the model's judgement next to the
                         simulated actual condition) and its events

10-Dec: 4 fault types (FAILURE_TYPES; Power Failure and Overstrain Failure added). A run row has flagged_types:
[{failure_type, readings}] - the readings the model flags per fault type (only the types it flags, in FAILURE_TYPES
order). The model row is read with SELECT * so a table of an older ML run (without the new types' columns) still
works: a fault type without its columns is left out of model.faults.

Before the first ML run with maintenance (the tables are not there) overview gives ready false and runs []; MySQL
down raises Unavailable (the views answer 503 with MYSQL_DOWN - never a 500). A value that cannot be a machine id,
product code or run id raises BadRequest (400); an unknown run NotFound (404). Datetimes are 'YYYY-MM-DDTHH:MM:SS',
DECIMAL values JSON numbers.
"""
import datetime
import decimal
import logging
import re

from .rag import warehouse

log = logging.getLogger(__name__)

SIM_TABLES = ("sim_machines", "sim_production_runs", "sim_machine_readings", "sim_machine_events")
ML_TABLES = ("ml_maintenance_scores", "ml_maintenance_models")
TABLES = SIM_TABLES + ML_TABLES
NORMAL = "No Failure"
# the fault types and their column prefix in ml_maintenance_models, in the order of the model's faults list
FAULTS = (("Tool Wear Failure", "tool_wear"), ("Heat Dissipation Failure", "heat_dissipation"),
          ("Power Failure", "power"), ("Overstrain Failure", "overstrain"))
FAILURE_TYPES = tuple(failure for failure, _ in FAULTS)
MYSQL_DOWN = "The machine data (MySQL) can't be read right now - please try again in a minute."
NOT_READY = "No machine data yet - an admin must run the ML step (python manage.py run_ml)."
BAD_MACHINE = "Choose a machine id like MC01."
BAD_PRODUCT = "Type a product code, e.g. FG01484."
BAD_RUN = "Choose a run id like R0001."
NO_RUN = "There is no run {run_id}."
MACHINE_ID = re.compile(r"MC\d{2,3}")
PRODUCT_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,29}")
RUN_ID = re.compile(r"R\d{4,6}")


class Unavailable(Exception):
    """MySQL cannot be read now."""


class BadRequest(Exception):
    """A query value that cannot be a machine id / product code / run id."""


class NotFound(Exception):
    """No such run (or no machine data yet)."""


def _value(value):
    """A MySQL value as JSON: Decimal -> number, datetime -> 'YYYY-MM-DDTHH:MM:SS', date -> 'YYYY-MM-DD'."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _rows(sql, params=(), max_rows=500):
    """[{column: value}, ...] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, params, max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Machine health: the machine data could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c: _value(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def tables():
    """The maintenance tables of ss_gold this user can see (read fresh each time, not the cached schema)."""
    rows = _rows("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s AND "
                 "(LEFT(table_name, 4) = 'sim_' OR table_name IN ('ml_maintenance_scores', 'ml_maintenance_models', "
                 "'ml_run_log'))", (warehouse.database_name(),))
    return {str(r["name"]).lower() for r in rows}


def _ready(found=None):
    found = tables() if found is None else found
    return all(name in found for name in TABLES)


def _code(value, pattern, message):
    """A query value in upper case; '' stays '' (no filter); a value that cannot be one -> BadRequest."""
    text = (value or "").strip().upper()
    if text and not pattern.fullmatch(text):
        raise BadRequest(message)
    return text


# ---------- /api/maintenance ----------

MACHINES_SQL = (
    "SELECT m.machine_id, m.machine_name, m.machine_type, COUNT(r.run_id) AS runs, "
    "COUNT(f.run_id) AS flagged_runs, MAX(r.run_end) AS last_run_end "
    "FROM sim_machines m LEFT JOIN sim_production_runs r ON r.machine_id = m.machine_id "
    "LEFT JOIN (SELECT DISTINCT run_id FROM ml_maintenance_scores WHERE predicted_failure_type <> 'No Failure') f "
    "ON f.run_id = r.run_id GROUP BY m.machine_id, m.machine_name, m.machine_type ORDER BY m.machine_id")
PRODUCTS_SQL = ("SELECT product_code, MAX(product_description) AS product_description, COUNT(*) AS runs "
                "FROM sim_production_runs GROUP BY product_code ORDER BY MIN(run_start), product_code")
MODEL_SQL = "SELECT * FROM ml_maintenance_models ORDER BY chosen = 'Y' DESC, model LIMIT 1"
RUN_AT_SQL = ("SELECT MAX(run_at) AS run_at FROM ml_run_log WHERE scenario = 'maintenance' "
              "AND run_id = (SELECT MAX(run_id) FROM ml_run_log WHERE scenario = 'maintenance')")


def empty():
    return {"ready": False, "simulated": True, "run_at": None, "machines": [], "products": [], "model": None,
            "error": None}


def _model(row):
    faults = []
    for failure, key in FAULTS:
        if f"{key}_caught" not in row:      # a table of an older ML run: this type is not there yet
            continue
        faults.append({"failure_type": failure, "caught": int(row.get(f"{key}_caught") or 0),
                       "missed": int(row.get(f"{key}_missed") or 0), "recall_pct": row.get(f"{key}_recall_pct")})
    return {"model": row["model"], "test_runs": int(row.get("test_runs") or 0),
            "accuracy_pct": row.get("accuracy_pct"), "false_flag_pct": row.get("false_flag_pct"), "faults": faults}


def overview():
    """The /api/maintenance reply (see the module text). Raises Unavailable when MySQL cannot be read."""
    reply = empty()
    found = tables()
    if not _ready(found):
        return reply
    if "ml_run_log" in found:
        runs = _rows(RUN_AT_SQL)
        reply["run_at"] = runs[0]["run_at"] if runs else None
    reply["machines"] = [{**row, "runs": int(row["runs"] or 0), "flagged_runs": int(row["flagged_runs"] or 0)}
                         for row in _rows(MACHINES_SQL)]
    reply["products"] = [{**row, "runs": int(row["runs"] or 0)} for row in _rows(PRODUCTS_SQL)]
    models = _rows(MODEL_SQL)
    reply["model"] = _model(models[0]) if models else None
    reply["ready"] = bool(reply["machines"])
    return reply


# ---------- /api/maintenance/runs and /api/maintenance/run ----------

RUNS_SQL = (
    "SELECT r.run_id, r.machine_id, m.machine_name, r.product_code, r.product_description, r.run_start, r.run_end, "
    "COUNT(s.reading_id) AS readings, COALESCE(SUM(s.predicted_failure_type <> 'No Failure'), 0) AS flagged_readings, "
    "MIN(CASE WHEN s.predicted_failure_type <> 'No Failure' THEN s.reading_time END) AS first_flag_time, "
    "MAX(s.fault_probability) AS max_fault_probability, MAX(s.in_test) AS in_test, "
    + ", ".join(f"COALESCE(SUM(s.predicted_failure_type = '{failure}'), 0) AS {key}_flagged" for failure, key in FAULTS)
    + " "
    "FROM sim_production_runs r JOIN sim_machines m ON m.machine_id = r.machine_id "
    "LEFT JOIN ml_maintenance_scores s ON s.run_id = r.run_id "
    "WHERE (%s = '' OR r.machine_id = %s) AND (%s = '' OR r.product_code = %s) AND (%s = '' OR r.run_id = %s) "
    "GROUP BY r.run_id, r.machine_id, m.machine_name, r.product_code, r.product_description, r.run_start, r.run_end "
    "ORDER BY r.run_start, r.run_id")
READINGS_SQL = (
    "SELECT d.reading_id, d.reading_time, d.air_temp_k, d.process_temp_k, d.rotational_speed_rpm, d.torque_nm, "
    "d.tool_wear_min, s.predicted_failure_type, s.fault_probability, d.failure_type AS actual_failure_type "
    "FROM sim_machine_readings d LEFT JOIN ml_maintenance_scores s ON s.reading_id = d.reading_id "
    "WHERE d.run_id = %s ORDER BY d.reading_time, d.reading_id")
EVENTS_SQL = ("SELECT event_id, event_time, event_type, outcome FROM sim_machine_events WHERE run_id = %s "
              "ORDER BY event_time, event_id")
MAX_RUNS = 500


def _run_row(row):
    types = [{"failure_type": failure, "readings": int(row.pop(f"{key}_flagged", 0) or 0)} for failure, key in FAULTS]
    return {**row, "readings": int(row["readings"] or 0), "flagged_readings": int(row["flagged_readings"] or 0),
            "in_test": row.get("in_test") == "Y", "flagged_types": [t for t in types if t["readings"]]}


def _select_runs(machine="", product="", run_id=""):
    return [_run_row(row) for row in _rows(RUNS_SQL, (machine, machine, product, product, run_id, run_id), MAX_RUNS)]


def runs(machine="", product=""):
    """The /api/maintenance/runs reply: {"runs": [...], "error": None} (runs [] before the first ML run).
    machine / product: optional filters (BadRequest for a value that cannot be one)."""
    machine = _code(machine, MACHINE_ID, BAD_MACHINE)
    product = _code(product, PRODUCT_CODE, BAD_PRODUCT)
    if not _ready():
        return {"runs": [], "error": None}
    return {"runs": _select_runs(machine, product), "error": None}


def run_detail(run_id):
    """The /api/maintenance/run reply: {"run", "readings", "events", "error": None}. BadRequest for a missing or bad
    id, NotFound for an unknown run (or no machine data yet)."""
    run_id = _code(run_id, RUN_ID, BAD_RUN)
    if not run_id:
        raise BadRequest(BAD_RUN)
    if not _ready():
        raise NotFound(NOT_READY)
    found = _select_runs(run_id=run_id)
    if not found:
        raise NotFound(NO_RUN.format(run_id=run_id))
    readings = _rows(READINGS_SQL, (run_id,), MAX_RUNS)
    for reading in readings:
        reading["reading_id"] = int(reading["reading_id"])
    events = _rows(EVENTS_SQL, (run_id,), MAX_RUNS)
    return {"run": found[0], "readings": readings, "events": events, "error": None}
