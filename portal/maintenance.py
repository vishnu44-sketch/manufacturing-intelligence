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
alarms(status, machine)  /api/maintenance/alarms (15-Dec): the Isolation Forest's alarms with their reviews
save_review(...)         POST /api/maintenance/review (15-Dec): a technician's review, saved in the app database
reviews_for_ml()         the reviews as manage.py run_ml passes them to ml/run_ml.py

10-Dec: 4 fault types (FAILURE_TYPES; Power Failure and Overstrain Failure added). A run row has flagged_types:
[{failure_type, readings}] - the readings the model flags per fault type (only the types it flags, in FAILURE_TYPES
order). The model row is read with SELECT * so a table of an older ML run (without the new types' columns) still
works: a fault type without its columns is left out of model.faults.

15-Dec: the Isolation Forest (unsupervised) next to the Random Forest - its tables ml_maintenance_anomaly_scores (one
row per reading: anomaly score, unusual, part of an alarm, status Normal / Known fault / Unknown problem and the input
furthest from normal), ml_maintenance_alarms (3+ unusual readings in a row) and ml_maintenance_alarm_levels (the
held-out result of each alarm level). The overview adds "anomaly", "alarm_levels", per-machine status counts and
"reviews"; the runs and the run add the unusual / alarm counts, the readings their anomaly columns and the run its
alarms; alarms() lists the alarms with their review. Every new key is null / [] / 0 when those tables are not there
yet (an older ML run) - never an error. The technicians' reviews (MachineAlarmReview) are the only part in the APP
database (the ss_gold login is read-only); save_review() writes one, after the alarm is found in ml_maintenance_alarms.

22-Dec (owner): the CNC lathes are shown as "Turning centre" - every machine_name / machine_type of these replies
says "Turning centre" for "CNC lathe" (turning_name; the data keeps its names) and an overview machine has
turning_centre: true when its type is a lathe / turning centre (see maintenance_machines.py for the Machines
flow's replies).

Before the first ML run with maintenance (the tables are not there) overview gives ready false and runs []; MySQL
down raises Unavailable (the views answer 503 with MYSQL_DOWN - never a 500). A value that cannot be a machine id,
product code or run id raises BadRequest (400); an unknown run NotFound (404). Datetimes are 'YYYY-MM-DDTHH:MM:SS',
DECIMAL values JSON numbers.
"""
import datetime
import decimal
import logging
import re

from django.utils import timezone

from .models import MachineAlarmReview
from .page_help import no_demo_words
from .rag import warehouse

log = logging.getLogger(__name__)

SIM_TABLES = ("sim_machines", "sim_production_runs", "sim_machine_readings", "sim_machine_events")
ML_TABLES = ("ml_maintenance_scores", "ml_maintenance_models")
TABLES = SIM_TABLES + ML_TABLES
# 15-Dec: the Isolation Forest's tables - optional (an older ML run has none of them)
ANOMALY_SCORES, ALARMS, ALARM_LEVELS = ("ml_maintenance_anomaly_scores", "ml_maintenance_alarms",
                                        "ml_maintenance_alarm_levels")
ANOMALY_TABLES = (ANOMALY_SCORES, ALARMS, ALARM_LEVELS)
REVIEWS_MODEL = "Random Forest + reviews"
REPEAT_NEEDED = 3          # an alarm = this many unusual readings in a row (ml side, shown on the page)
NORMAL = "No Failure"
# the fault types and their column prefix in ml_maintenance_models, in the order of the model's faults list
FAULTS = (("Tool Wear Failure", "tool_wear"), ("Heat Dissipation Failure", "heat_dissipation"),
          ("Power Failure", "power"), ("Overstrain Failure", "overstrain"))
FAILURE_TYPES = tuple(failure for failure, _ in FAULTS)
MYSQL_DOWN = "The machine data (MySQL) can't be read right now - please try again in a minute."
NOT_READY = "No machine data yet - an admin must run the ML step (python manage.py run_ml)."
BAD_MACHINE = "Choose a machine id like MC01."
BAD_PRODUCT = "Type a product code, e.g. FG01116."
BAD_RUN = "Choose a run id like R0001."
NO_RUN = "There is no run {run_id}."
MACHINE_ID = re.compile(r"MC\d{2,3}")
PRODUCT_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,29}")
RUN_ID = re.compile(r"R\d{4,6}")
ALARM_ID = re.compile(r"A-(R\d{4,6})-(\d{1,12})")
BAD_ALARM = "Choose an alarm id like A-R0090-4321."
NO_ALARM = "There is no alarm {alarm_id}."
BAD_STATUS = "status must be open, reviewed or all."
BAD_VERDICT = "verdict must be confirmed or false_alarm."
NO_CAUSE = "Name the cause of a confirmed fault (e.g. Bearing wear)."
LONG_CAUSE = "Keep the cause to 80 characters."
BAD_NOTE = "The note must be text of at most 2,000 characters."
CAUSE_CHARS, NOTE_CHARS = 80, 2000
ALARM_STATUSES = ("open", "reviewed", "all")
MAX_ALARMS = 300           # /api/maintenance/alarms: the newest 300 at most
MAX_ALARM_ROWS = 5000      # the alarms read to count and filter them


_LATHE = re.compile(r"cnc\s+lathe", re.I)
_TURNING_TYPE = re.compile(r"lathe|turning", re.I)


def turning_name(text):
    """22-Dec owner rename: 'CNC Lathe L-01' -> 'Turning centre L-01', 'CNC lathe' -> 'Turning centre'."""
    return _LATHE.sub("Turning centre", str(text)) if text else text


def is_turning(machine_type):
    """True for a turning centre (a machine type that says lathe or turning)."""
    return bool(machine_type and _TURNING_TYPE.search(str(machine_type)))


def _renamed(row):
    """A reply row with its machine name / type as the page shows them (turning_name)."""
    for key in ("machine_name", "machine_type"):
        if row.get(key):
            row[key] = turning_name(row[key])
    return row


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
                 "'ml_maintenance_anomaly_scores', 'ml_maintenance_alarms', 'ml_maintenance_alarm_levels', "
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
# 15-Dec: the Isolation Forest's reads (each only when its table is there)
MACHINE_STATUS_SQL = (
    "SELECT machine_id, COALESCE(SUM(status = 'Normal'), 0) AS normal_readings, "
    "COALESCE(SUM(status = 'Known fault'), 0) AS known_fault_readings, "
    "COALESCE(SUM(status = 'Unknown problem'), 0) AS unknown_problem_readings "
    "FROM ml_maintenance_anomaly_scores GROUP BY machine_id")
MACHINE_ALARMS_SQL = "SELECT machine_id, COUNT(*) AS alarms FROM ml_maintenance_alarms GROUP BY machine_id"
LEVELS_SQL = "SELECT * FROM ml_maintenance_alarm_levels ORDER BY percentile, level"
# the held-out readings of a fault the Random Forest was never taught (not 'No Failure', not one of its 4 types)
RF_ON_UNKNOWN_SQL = (
    "SELECT COUNT(*) AS readings, COALESCE(SUM(predicted_failure_type = 'No Failure'), 0) AS called_normal "
    "FROM ml_maintenance_scores WHERE in_test = 'Y' AND actual_failure_type NOT IN (%s, %s, %s, %s, %s)")
REVIEWS_MODEL_SQL = "SELECT * FROM ml_maintenance_models WHERE model = %s LIMIT 1"
OPEN_ALARMS_SQL = "SELECT alarm_id FROM ml_maintenance_alarms WHERE status = 'Unknown problem'"
MACHINE_COUNTS = ("normal_readings", "known_fault_readings", "unknown_problem_readings", "alarms")
TEST_COUNTS = ("fault_readings", "fault_readings_unusual", "unknown_readings", "unknown_readings_unusual",
               "normal_readings", "normal_readings_unusual")
RUN_COUNTS = ("fault_runs", "fault_runs_alarmed", "unknown_runs", "unknown_runs_alarmed", "normal_runs",
              "normal_runs_alarmed")


def _int(value):
    return int(value or 0)


def _no_reviews():
    return {"total": 0, "confirmed": 0, "false_alarms": 0, "open_alarms": 0, "waiting_for_training": 0,
            "causes": [], "reviews_model": None}


def empty():
    return {"ready": False, "simulated": True, "run_at": None, "machines": [], "products": [], "model": None,
            "anomaly": None, "alarm_levels": [], "reviews": _no_reviews(), "error": None}


def _model(row):
    faults = []
    for failure, key in FAULTS:
        if f"{key}_caught" not in row:      # a table of an older ML run: this type is not there yet
            continue
        faults.append({"failure_type": failure, "caught": int(row.get(f"{key}_caught") or 0),
                       "missed": int(row.get(f"{key}_missed") or 0), "recall_pct": row.get(f"{key}_recall_pct")})
    return {"model": row["model"], "test_runs": int(row.get("test_runs") or 0),
            "accuracy_pct": row.get("accuracy_pct"), "false_flag_pct": row.get("false_flag_pct"), "faults": faults}


def _causes_text(text):
    """'Bearing wear, Belt slip' -> ['Bearing wear', 'Belt slip']."""
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


def _reviews_model(row):
    if not row:
        return None
    return {**_model(row), "learned_causes": _causes_text(row.get("learned_causes")),
            "unknown_named_pct": row.get("unknown_named_pct")}


def _level(row):
    return {"level": row.get("level"), "percentile": row.get("percentile"), "threshold": row.get("threshold"),
            "chosen": row.get("chosen") == "Y", "false_alarm_pct": row.get("false_alarm_pct"),
            "unusual_caught_pct": row.get("unusual_caught_pct"), **{key: _int(row.get(key)) for key in RUN_COUNTS}}


def _anomaly(levels, found):
    """The Isolation Forest's block of the overview (None without a chosen alarm level)."""
    chosen = next((row for row in levels if row.get("chosen") == "Y"), None)
    if chosen is None:
        return None
    test = {key: _int(chosen.get(key)) for key in TEST_COUNTS + RUN_COUNTS}
    test["false_alarm_pct"], test["unusual_caught_pct"] = chosen.get("false_alarm_pct"), chosen.get("unusual_caught_pct")
    rf = {"readings": 0, "called_normal": 0}
    if "ml_maintenance_scores" in found:
        counts = _rows(RF_ON_UNKNOWN_SQL, (NORMAL, *FAILURE_TYPES))
        if counts:
            rf = {"readings": _int(counts[0]["readings"]), "called_normal": _int(counts[0]["called_normal"])}
    trained = chosen.get("trained_on_readings")    # one value on every level row (the ML side)
    return {"model": chosen.get("model") or "Isolation Forest",
            "trained_on_readings": int(trained) if trained is not None else None,
            "repeat_needed": _int(chosen.get("repeat_needed")) or REPEAT_NEEDED,
            "level": {"level": chosen.get("level"), "percentile": chosen.get("percentile"),
                      "threshold": chosen.get("threshold")},
            "test": test, "rf_on_unknown": rf}


def _aware(text):
    """The run_at of ml_run_log ('YYYY-MM-DDTHH:MM:SS', India time, no zone) as an aware datetime; None stays None."""
    if not text:
        return None
    moment = datetime.datetime.fromisoformat(str(text))
    return timezone.make_aware(moment) if timezone.is_naive(moment) else moment


def _readings_in(review):
    return max(0, review.last_reading_id - review.first_reading_id + 1)


def reviews_summary(run_at=None, open_ids=(), learned=()):
    """The overview's "reviews" block from the app database. run_at = the latest maintenance ML run (a review saved
    after it waits for the next run_ml); open_ids = the unknown-problem alarm ids of ss_gold; learned = the causes the
    reviews model learned."""
    reviews = list(MachineAlarmReview.objects.only("alarm_id", "verdict", "cause", "first_reading_id",
                                                   "last_reading_id", "reviewed_at"))
    since = _aware(run_at)
    learned_lower = {cause.lower() for cause in learned}
    causes = {}
    for review in reviews:
        if review.verdict == MachineAlarmReview.CONFIRMED and review.cause.strip():
            name = review.cause.strip()
            entry = causes.setdefault(name.lower(), {"cause": name, "readings": 0,
                                                     "learned": name.lower() in learned_lower})
            entry["readings"] += _readings_in(review)
    reviewed = {review.alarm_id for review in reviews}
    return {"total": len(reviews),
            "confirmed": sum(r.verdict == MachineAlarmReview.CONFIRMED for r in reviews),
            "false_alarms": sum(r.verdict == MachineAlarmReview.FALSE_ALARM for r in reviews),
            "open_alarms": sum(alarm_id not in reviewed for alarm_id in set(open_ids)),
            "waiting_for_training": sum(since is None or r.reviewed_at > since for r in reviews),
            "causes": sorted(causes.values(), key=lambda c: (-c["readings"], c["cause"].lower())),
            "reviews_model": None}


def overview():
    """The /api/maintenance reply (see the module text). Raises Unavailable when MySQL cannot be read."""
    reply = empty()
    found = tables()
    if not _ready(found):
        reply["reviews"] = reviews_summary()
        return reply
    if "ml_run_log" in found:
        runs = _rows(RUN_AT_SQL)
        reply["run_at"] = runs[0]["run_at"] if runs else None
    counts = {}
    if ANOMALY_SCORES in found:
        for row in _rows(MACHINE_STATUS_SQL):
            counts.setdefault(row["machine_id"], {}).update(row)
    if ALARMS in found:
        for row in _rows(MACHINE_ALARMS_SQL):
            counts.setdefault(row["machine_id"], {}).update(row)
    reply["machines"] = [_renamed({**row, "runs": int(row["runs"] or 0), "flagged_runs": int(row["flagged_runs"] or 0),
                                   **{key: _int(counts.get(row["machine_id"], {}).get(key)) for key in MACHINE_COUNTS},
                                   "turning_centre": is_turning(row.get("machine_type"))})
                         for row in _rows(MACHINES_SQL)]
    reply["products"] = [{**row, "runs": int(row["runs"] or 0)} for row in _rows(PRODUCTS_SQL)]
    models = _rows(MODEL_SQL)
    reply["model"] = _model(models[0]) if models else None
    if ALARM_LEVELS in found:
        levels = _rows(LEVELS_SQL)
        reply["alarm_levels"] = [_level(row) for row in levels]
        reply["anomaly"] = _anomaly(levels, found)
    reviews_model = _reviews_model(next(iter(_rows(REVIEWS_MODEL_SQL, (REVIEWS_MODEL,))), None))
    open_ids = [row["alarm_id"] for row in _rows(OPEN_ALARMS_SQL, (), MAX_ALARM_ROWS)] if ALARMS in found else []
    reply["reviews"] = reviews_summary(reply["run_at"], open_ids,
                                       reviews_model["learned_causes"] if reviews_model else ())
    reply["reviews"]["reviews_model"] = reviews_model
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
# 15-Dec: the Isolation Forest's counts per run and its judgement of each reading of one run
RUN_ANOMALY_SQL = (
    "SELECT run_id, COALESCE(SUM(unusual = 'Y'), 0) AS unusual_readings, "
    "COALESCE(SUM(status = 'Unknown problem'), 0) AS unknown_problem_readings "
    "FROM ml_maintenance_anomaly_scores WHERE (%s = '' OR run_id = %s) GROUP BY run_id")
RUN_ALARMS_SQL = ("SELECT run_id, COUNT(*) AS alarms FROM ml_maintenance_alarms WHERE (%s = '' OR run_id = %s) "
                  "GROUP BY run_id")
READING_ANOMALY_SQL = (
    "SELECT reading_id, anomaly_score, unusual, alarm, status, named_fault, top_input, top_input_label, "
    "top_input_value, normal_value, deviation_pct FROM ml_maintenance_anomaly_scores WHERE run_id = %s")
READING_ANOMALY_KEYS = ("anomaly_score", "status", "named_fault", "top_input", "top_input_label", "top_input_value",
                        "normal_value", "deviation_pct")
RUN_ANOMALY_COUNTS = ("unusual_readings", "alarms", "unknown_problem_readings")
MAX_RUNS = 2000            # 24-Dec: 370 runs since the 14-day blocks are filled
MAX_READINGS = 2000


def _run_row(row):
    types = [{"failure_type": failure, "readings": int(row.pop(f"{key}_flagged", 0) or 0)} for failure, key in FAULTS]
    return {**row, "readings": int(row["readings"] or 0), "flagged_readings": int(row["flagged_readings"] or 0),
            "in_test": row.get("in_test") == "Y", "flagged_types": [t for t in types if t["readings"]]}


def _select_runs(found, machine="", product="", run_id=""):
    rows = [_renamed(_run_row(row)) for row in _rows(RUNS_SQL, (machine, machine, product, product, run_id, run_id), MAX_RUNS)]
    counts = {}
    if ANOMALY_SCORES in found:
        for row in _rows(RUN_ANOMALY_SQL, (run_id, run_id), MAX_RUNS * 4):
            counts.setdefault(row["run_id"], {}).update(row)
    if ALARMS in found:
        for row in _rows(RUN_ALARMS_SQL, (run_id, run_id), MAX_RUNS * 4):
            counts.setdefault(row["run_id"], {}).update(row)
    for row in rows:
        row.update({key: _int(counts.get(row["run_id"], {}).get(key)) for key in RUN_ANOMALY_COUNTS})
    return rows


def runs(machine="", product=""):
    """The /api/maintenance/runs reply: {"runs": [...], "error": None} (runs [] before the first ML run).
    machine / product: optional filters (BadRequest for a value that cannot be one)."""
    machine = _code(machine, MACHINE_ID, BAD_MACHINE)
    product = _code(product, PRODUCT_CODE, BAD_PRODUCT)
    found = tables()
    if not _ready(found):
        return {"runs": [], "error": None}
    return {"runs": _select_runs(found, machine, product), "error": None}


def _with_anomaly(readings, run_id, found):
    """Each reading + the Isolation Forest's judgement (null / false without its table)."""
    judged = {}
    if ANOMALY_SCORES in found:
        judged = {int(row["reading_id"]): row for row in _rows(READING_ANOMALY_SQL, (run_id,), MAX_READINGS)}
    for reading in readings:
        reading["reading_id"] = int(reading["reading_id"])
        row = judged.get(reading["reading_id"], {})
        reading.update({key: row.get(key) for key in READING_ANOMALY_KEYS})
        reading["unusual"], reading["alarm"] = row.get("unusual") == "Y", row.get("alarm") == "Y"
    return readings


def run_detail(run_id):
    """The /api/maintenance/run reply: {"run", "readings", "events", "alarms", "error": None}. BadRequest for a missing
    or bad id, NotFound for an unknown run (or no machine data yet)."""
    run_id = _code(run_id, RUN_ID, BAD_RUN)
    if not run_id:
        raise BadRequest(BAD_RUN)
    found = tables()
    if not _ready(found):
        raise NotFound(NOT_READY)
    selected = _select_runs(found, run_id=run_id)
    if not selected:
        raise NotFound(NO_RUN.format(run_id=run_id))
    readings = _with_anomaly(_rows(READINGS_SQL, (run_id,), MAX_RUNS), run_id, found)
    events = [{**e, "event_type": no_demo_words(e.get("event_type")) or e.get("event_type"),
               "outcome": no_demo_words(e.get("outcome"))}                 # 18-Dec: no demo words in a text shown
              for e in _rows(EVENTS_SQL, (run_id,), MAX_RUNS)]
    alarms_of_run = _select_alarms(found, run_id=run_id)[::-1]     # oldest first, like the readings
    return {"run": selected[0], "readings": readings, "events": events, "alarms": alarms_of_run, "error": None}


# ---------- /api/maintenance/alarms and the reviews ----------

ALARMS_SQL = (
    "SELECT a.alarm_id, a.run_id, a.machine_id, m.machine_name, r.product_code, a.first_reading_id, "
    "a.last_reading_id, a.start_time, a.end_time, a.readings, a.top_input, a.top_input_label, a.deviation_pct, "
    "a.max_anomaly_score, a.named_fault, a.status, a.actual_failure_type, a.in_test "
    "FROM ml_maintenance_alarms a LEFT JOIN sim_machines m ON m.machine_id = a.machine_id "
    "LEFT JOIN sim_production_runs r ON r.run_id = a.run_id "
    "WHERE (%s = '' OR a.machine_id = %s) AND (%s = '' OR a.run_id = %s) "
    "ORDER BY a.start_time DESC, a.alarm_id DESC")
ALARM_SQL = ("SELECT alarm_id, run_id, first_reading_id, last_reading_id FROM ml_maintenance_alarms "
             "WHERE alarm_id = %s")


def _when(moment):
    """An app-database time as 'YYYY-MM-DDTHH:MM:SS' in India time (like the ss_gold times of these replies)."""
    return timezone.localtime(moment).replace(microsecond=0, tzinfo=None).isoformat() if moment else None


def review_reply(review):
    """One review as JSON (None for no review)."""
    if review is None:
        return None
    # 18-Dec owner rule: the seeded reviews' note ("Demo review (SIMULATED data).") is not shown; "demo" stays a flag
    return {"verdict": review.verdict, "cause": no_demo_words(review.cause) or review.cause,
            "note": no_demo_words(review.note),
            "reviewed_by": review.reviewed_by.get_username() if review.reviewed_by_id else None,
            "reviewed_at": _when(review.reviewed_at), "demo": review.demo}


def _select_alarms(found, machine="", run_id=""):
    """The alarms (newest first) with their reviews; [] without the alarms table."""
    if ALARMS not in found:
        return []
    rows = _rows(ALARMS_SQL, (machine, machine, run_id, run_id), MAX_ALARM_ROWS)
    reviews = {review.alarm_id: review for review in
               MachineAlarmReview.objects.filter(alarm_id__in=[row["alarm_id"] for row in rows])
               .select_related("reviewed_by")}
    for row in rows:
        _renamed(row)
        for key in ("first_reading_id", "last_reading_id", "readings"):
            row[key] = _int(row[key])
        row["in_test"] = row.get("in_test") == "Y"
        row["review"] = review_reply(reviews.get(row["alarm_id"]))
    return rows


def known_causes(found=None):
    """The causes named so far (confirmed reviews + the causes the reviews model learned), for the cause picker."""
    names = {}
    for cause in (MachineAlarmReview.objects.filter(verdict=MachineAlarmReview.CONFIRMED)
                  .exclude(cause="").values_list("cause", flat=True).distinct()):
        names.setdefault(cause.strip().lower(), cause.strip())
    if found is not None and "ml_maintenance_models" in found:
        for row in _rows(REVIEWS_MODEL_SQL, (REVIEWS_MODEL,)):
            for cause in _causes_text(row.get("learned_causes")):
                names.setdefault(cause.lower(), cause)
    return sorted((name for name in names.values() if name), key=str.lower)


def alarms(status="open", machine=""):
    """The /api/maintenance/alarms reply: {"alarms": [...], "causes": [...], "error": None}, newest MAX_ALARMS at most.
    status: open (no review yet, the default), reviewed or all; machine: optional (BadRequest for a bad value)."""
    status = (status or "open").strip().lower()
    if status not in ALARM_STATUSES:
        raise BadRequest(BAD_STATUS)
    machine = _code(machine, MACHINE_ID, BAD_MACHINE)
    found = tables()
    if not _ready(found):
        return {"alarms": [], "causes": known_causes(), "error": None}
    rows = _select_alarms(found, machine=machine)
    if status == "open":
        rows = [row for row in rows if row["review"] is None]
    elif status == "reviewed":
        rows = [row for row in rows if row["review"] is not None]
    return {"alarms": rows[:MAX_ALARMS], "causes": known_causes(found), "error": None}


def _text(value, limit, message):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise BadRequest(message)
    return value.strip()


def clean_review(alarm_id, verdict, cause, note):
    """(alarm_id, verdict, cause, note) checked - BadRequest for a bad one. A false alarm keeps no cause."""
    if not isinstance(alarm_id, str) or not ALARM_ID.fullmatch(alarm_id.strip().upper()):
        raise BadRequest(BAD_ALARM)
    if verdict not in (MachineAlarmReview.CONFIRMED, MachineAlarmReview.FALSE_ALARM):
        raise BadRequest(BAD_VERDICT)
    cause = _text(cause, CAUSE_CHARS, LONG_CAUSE)
    if verdict == MachineAlarmReview.CONFIRMED and not cause:
        raise BadRequest(NO_CAUSE)
    note = _text(note, NOTE_CHARS, BAD_NOTE)
    return alarm_id.strip().upper(), verdict, cause if verdict == MachineAlarmReview.CONFIRMED else "", note


def find_alarm(alarm_id):
    """The alarm's row of ml_maintenance_alarms (run_id, first / last reading id); NotFound when there is none."""
    found = tables()
    if not (_ready(found) and ALARMS in found):
        raise NotFound(NO_ALARM.format(alarm_id=alarm_id))
    rows = _rows(ALARM_SQL, (alarm_id,), 1)
    if not rows:
        raise NotFound(NO_ALARM.format(alarm_id=alarm_id))
    return rows[0]


def save_review(alarm_id, verdict, cause="", note="", user=None, demo=False):
    """Save the review of one alarm in the app database (a new review replaces the old one) and return it.
    BadRequest for a bad value, NotFound for an alarm not in ml_maintenance_alarms, Unavailable when MySQL is down."""
    alarm_id, verdict, cause, note = clean_review(alarm_id, verdict, cause, note)
    alarm = find_alarm(alarm_id)
    review, _ = MachineAlarmReview.objects.update_or_create(
        alarm_id=alarm_id,
        defaults={"run_id": str(alarm["run_id"]), "first_reading_id": int(alarm["first_reading_id"]),
                  "last_reading_id": int(alarm["last_reading_id"]), "verdict": verdict, "cause": cause,
                  "note": note, "reviewed_by": user if getattr(user, "is_authenticated", False) else None,
                  "demo": demo})
    return review


def reviews_for_ml():
    """Every review in the shape ml/run_ml.py takes (maintenance_reviews), oldest alarm first."""
    return [{"run_id": review.run_id, "first_reading_id": review.first_reading_id,
             "last_reading_id": review.last_reading_id, "verdict": review.verdict, "cause": review.cause}
            for review in MachineAlarmReview.objects.order_by("run_id", "first_reading_id", "alarm_id")]
