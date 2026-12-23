"""Machine Health, 15-Dec: the Isolation Forest's results on the page and the technicians' alarm reviews
(portal/maintenance.py, maintenance_api.py, the MachineAlarmReview model, seed_maintenance_reviews, run_ml --only).

- the overview's new keys (anomaly, alarm_levels, the machines' status counts, reviews) and the runs' / run's new keys
  from a small hand-made SIMULATED copy of the tables (an in-memory SQLite database, the module's own SQL)
- an older ML run without the Isolation Forest's tables: the new keys are null / [] / 0, never an error
- GET /api/maintenance/alarms: open / reviewed / all, the machine filter, 400 for a bad value, 503 when MySQL is down
- POST /api/maintenance/review: any signed-in user, one review per alarm (a new one replaces the old), 400 / 404 /
  503, the alarm is checked against ml_maintenance_alarms, the review goes to the app database
- waiting_for_training: the reviews saved after the latest maintenance ML run
- seed_maintenance_reviews: the review-pool bearing alarms confirmed, up to 2 false alarms, idempotent, --clear
- manage.py run_ml passes --only and the reviews to ml/run_ml.py
- the chat's maintenance words pick the 3 new tables too

No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_maintenance_review.py
"""
import datetime
import io

import pytest
from django.core.management import call_command
from django.utils import timezone

from portal import maintenance as pages
from portal.models import AuditLog, MachineAlarmReview
from portal.rag import warehouse
from portal.tests.test_maintenance import SqliteWarehouse
from portal.tests.test_views_ask import api_get, api_post

pytestmark = pytest.mark.django_db

RUN_AT = datetime.datetime(2026, 12, 1, 12, 0)
START = datetime.datetime(2026, 10, 1, 6, 0)
# run_id: machine, scenario, in_test, the failure type of its fault readings (readings 3-5 of 6)
RUNS = {"R0001": ("MC01", "normal", "N", None), "R0002": ("MC02", "tool_wear", "Y", "Tool Wear Failure"),
        "R0088": ("MC01", "bearing", "N", "Bearing Fault"), "R0089": ("MC02", "bearing", "Y", "Bearing Fault"),
        "R0090": ("MC01", "normal", "N", None), "R0091": ("MC02", "bearing", "N", "Bearing Fault")}
READINGS = 6


def _reading_id(run_id, n):
    return int(run_id[1:]) * 100 + n


def _tables(anomaly=True):
    """The SIMULATED tables of one small ML run (with the Isolation Forest's 3 tables when anomaly)."""
    machines = [{"machine_id": "MC01", "machine_name": "CNC Lathe L-01", "machine_type": "CNC lathe"},
                {"machine_id": "MC02", "machine_name": "CNC Mill M-02", "machine_type": "CNC mill"}]
    runs, readings, scores, events, judged = [], [], [], [], []
    for i, (run_id, (machine, scenario, in_test, fault)) in enumerate(RUNS.items()):
        start = START + datetime.timedelta(days=i)
        runs.append({"run_id": run_id, "machine_id": machine, "product_code": "FG01484",
                     "product_description": "GCI TX-675-3A 0.4kW (415V 50Hz)", "run_start": start,
                     "run_end": start + datetime.timedelta(hours=8), "scenario": scenario, "simulated": "Y"})
        for n in range(READINGS):
            reading_id, when = _reading_id(run_id, n), start + datetime.timedelta(minutes=10 * n)
            actual = fault if fault and 3 <= n <= 5 else "No Failure"
            predicted = actual if actual == "Tool Wear Failure" else "No Failure"   # the RF never knew the bearing
            readings.append({"reading_id": reading_id, "run_id": run_id, "machine_id": machine,
                             "product_code": "FG01484", "reading_time": when, "air_temp_k": 300.1,
                             "process_temp_k": 310.0 + (4 if actual == "Bearing Fault" else 0),
                             "rotational_speed_rpm": 1500, "torque_nm": 40.0, "tool_wear_min": 100,
                             "failure_type": actual, "target": int(actual != "No Failure")})
            scores.append({"reading_id": reading_id, "run_id": run_id, "machine_id": machine, "reading_time": when,
                           "predicted_failure_type": predicted, "fault_probability": 0.9 if predicted != "No Failure"
                           else 0.1, "flagged": "Y" if predicted != "No Failure" else "N", "in_test": in_test,
                           "actual_failure_type": actual})
            unusual = actual != "No Failure" or (run_id == "R0090" and 2 <= n <= 4)
            status = ("Known fault" if predicted != "No Failure" else "Unknown problem" if unusual else "Normal")
            judged.append({"reading_id": reading_id, "run_id": run_id, "machine_id": machine, "reading_time": when,
                           "anomaly_score": 0.71 if unusual else 0.42, "unusual": "Y" if unusual else "N",
                           "alarm": "Y" if unusual else "N", "status": status,
                           "named_fault": predicted, "top_input": "temp_gap_k" if unusual else "torque_nm",
                           "top_input_label": "Temperature gap" if unusual else "Torque",
                           "top_input_value": 13.9 if unusual else 40.0, "normal_value": 9.9 if unusual else 40.0,
                           "deviation_pct": 40.4 if unusual else 0.0, "in_test": in_test,
                           "model": "Isolation Forest", "run_at": RUN_AT})
        if fault:
            events.append({"event_id": f"E-{run_id}", "run_id": run_id, "machine_id": machine,
                           "event_time": start + datetime.timedelta(minutes=55), "event_type": "Fault flagged",
                           "outcome": "Operator alarm: demo"})
    base = {"model": "Random Forest", "chosen": "Y", "train_runs": 3, "test_runs": 2, "accuracy_pct": 91.67,
            "false_flag_pct": 0.0, "tool_wear_caught": 3, "tool_wear_missed": 0, "tool_wear_recall_pct": 100.0,
            "learned_causes": None, "unknown_named_pct": None, "run_at": RUN_AT}
    tables = {"sim_machines": machines, "sim_production_runs": runs, "sim_machine_readings": readings,
              "sim_machine_events": events, "ml_maintenance_scores": scores, "ml_maintenance_models": [base],
              "ml_run_log": [{"run_id": 9, "scenario": "maintenance", "run_at": RUN_AT},
                             {"run_id": 9, "scenario": "reorder_plan", "run_at": RUN_AT}]}
    if not anomaly:
        tables["ml_maintenance_models"] = [{k: v for k, v in base.items()
                                            if k not in ("learned_causes", "unknown_named_pct")}]
        return tables
    tables["ml_maintenance_models"].append(
        {**base, "model": pages.REVIEWS_MODEL, "chosen": "N", "accuracy_pct": 95.83,
         "learned_causes": "Bearing wear", "unknown_named_pct": 66.7})
    alarms = []
    for run_id, (machine, scenario, in_test, fault) in RUNS.items():
        first, last = ((2, 4) if run_id == "R0090" else (3, 5)) if fault or run_id == "R0090" else (None, None)
        if first is None:
            continue
        start = START + datetime.timedelta(days=list(RUNS).index(run_id))
        alarms.append({"alarm_id": f"A-{run_id}-{_reading_id(run_id, first)}", "run_id": run_id, "machine_id": machine,
                       "first_reading_id": _reading_id(run_id, first), "last_reading_id": _reading_id(run_id, last),
                       "start_time": start + datetime.timedelta(minutes=10 * first),
                       "end_time": start + datetime.timedelta(minutes=10 * last), "readings": last - first + 1,
                       "top_input": "temp_gap_k", "top_input_label": "Temperature gap", "deviation_pct": 40.4,
                       "max_anomaly_score": 0.71, "named_fault": "Tool Wear Failure" if fault == "Tool Wear Failure"
                       else "No Failure", "status": "Known fault" if fault == "Tool Wear Failure"
                       else "Unknown problem", "actual_failure_type": fault or "No Failure", "in_test": in_test,
                       "run_at": RUN_AT})
    levels = []
    for name, percentile, chosen, false_pct in (("Strict", 99.5, "N", 0.4), ("Very sensitive", 95.0, "N", 5.1),
                                                ("Balanced", 99.0, "Y", 1.2), ("Sensitive", 97.5, "N", 2.6),
                                                ("Very strict", 99.9, "N", 0.0)):
        levels.append({"level": name, "percentile": percentile, "threshold": round(0.5 + percentile / 1000, 4),
                       "chosen": chosen, "fault_readings": 3, "fault_readings_unusual": 3, "unknown_readings": 3,
                       "unknown_readings_unusual": 3, "normal_readings": 6, "normal_readings_unusual": 0,
                       "false_alarm_pct": false_pct, "unusual_caught_pct": 100.0, "fault_runs": 1,
                       "fault_runs_alarmed": 1, "unknown_runs": 1, "unknown_runs_alarmed": 1, "normal_runs": 0,
                       "normal_runs_alarmed": 0, "trained_on_readings": 15, "run_at": RUN_AT})
    return {**tables, "ml_maintenance_anomaly_scores": judged, "ml_maintenance_alarms": alarms,
            "ml_maintenance_alarm_levels": levels}


@pytest.fixture
def mysql_copy(monkeypatch):
    def install(tables=None):
        fake = SqliteWarehouse(_tables() if tables is None else tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    return install


@pytest.fixture
def mysql_down(monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)


def _review(alarm_id, verdict="confirmed", cause="Bearing wear", **extra):
    run_id, first = alarm_id.split("-")[1], int(alarm_id.split("-")[2])
    return MachineAlarmReview.objects.create(alarm_id=alarm_id, run_id=run_id, first_reading_id=first,
                                             last_reading_id=first + 2, verdict=verdict, cause=cause, **extra)


# ---------- the overview ----------

def test_the_overview_adds_the_isolation_forest(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_maintenance").json()
    assert {"ready", "simulated", "run_at", "machines", "products", "model", "error"} <= set(body)
    assert body["ready"] is True and body["model"]["model"] == "Random Forest"      # the base row stays first
    assert body["model"]["accuracy_pct"] == 91.67
    anomaly = body["anomaly"]
    assert anomaly["model"] == "Isolation Forest" and anomaly["repeat_needed"] == 3
    assert anomaly["trained_on_readings"] == 15
    assert anomaly["level"] == {"level": "Balanced", "percentile": 99.0, "threshold": 0.599}
    assert anomaly["test"] == {"fault_readings": 3, "fault_readings_unusual": 3, "unknown_readings": 3,
                               "unknown_readings_unusual": 3, "normal_readings": 6, "normal_readings_unusual": 0,
                               "false_alarm_pct": 1.2, "unusual_caught_pct": 100.0, "fault_runs": 1,
                               "fault_runs_alarmed": 1, "unknown_runs": 1, "unknown_runs_alarmed": 1,
                               "normal_runs": 0, "normal_runs_alarmed": 0}
    # the held-out bearing readings (R0089: 3) the base Random Forest called normal - all 3
    assert anomaly["rf_on_unknown"] == {"readings": 3, "called_normal": 3}
    levels = body["alarm_levels"]
    assert [l["percentile"] for l in levels] == [95.0, 97.5, 99.0, 99.5, 99.9]
    assert [l["chosen"] for l in levels] == [False, False, True, False, False]
    assert set(levels[0]) == {"level", "percentile", "threshold", "chosen", "false_alarm_pct", "unusual_caught_pct",
                              "fault_runs", "fault_runs_alarmed", "unknown_runs", "unknown_runs_alarmed",
                              "normal_runs", "normal_runs_alarmed"}
    mc01, mc02 = body["machines"]
    # MC01: R0001 (6 normal), R0088 (3 normal + 3 unknown), R0090 (3 normal + 3 unknown); 2 alarms
    assert (mc01["normal_readings"], mc01["known_fault_readings"], mc01["unknown_problem_readings"],
            mc01["alarms"]) == (12, 0, 6, 2)
    assert (mc02["normal_readings"], mc02["known_fault_readings"], mc02["unknown_problem_readings"],
            mc02["alarms"]) == (9, 3, 6, 3)
    assert {"runs", "flagged_runs", "last_run_end"} <= set(mc01)
    reviews = body["reviews"]
    assert reviews["total"] == reviews["confirmed"] == reviews["false_alarms"] == 0
    assert reviews["open_alarms"] == 4               # the unknown-problem alarms (not the tool wear one)
    assert reviews["causes"] == [] and reviews["waiting_for_training"] == 0
    model = reviews["reviews_model"]
    assert model["model"] == "Random Forest + reviews" and model["accuracy_pct"] == 95.83
    assert model["learned_causes"] == ["Bearing wear"] and model["unknown_named_pct"] == 66.7
    assert model["faults"] == [{"failure_type": "Tool Wear Failure", "caught": 3, "missed": 0, "recall_pct": 100.0}]


def test_the_reviews_block_counts_and_the_causes(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    _review("A-R0088-8803")
    _review("A-R0091-9103", cause="Bearing wear ")
    _review("A-R0090-9002", verdict="false_alarm", cause="")
    _review("A-R0001-0001", cause="Belt slip")                  # an alarm no longer in ss_gold still counts
    old = _review("A-R0089-8903", cause="Loose coupling")
    MachineAlarmReview.objects.filter(pk=old.pk).update(reviewed_at=timezone.make_aware(RUN_AT)
                                                        - datetime.timedelta(days=1))
    reviews = api_get(client, "api_maintenance").json()["reviews"]
    assert (reviews["total"], reviews["confirmed"], reviews["false_alarms"]) == (5, 4, 1)
    assert reviews["open_alarms"] == 0                          # R0088, R0089, R0090, R0091 all reviewed
    assert reviews["waiting_for_training"] == 4                 # saved after the run of 01-Dec 12:00 (not the old one)
    assert reviews["causes"] == [{"cause": "Bearing wear", "readings": 6, "learned": True},
                                 {"cause": "Belt slip", "readings": 3, "learned": False},
                                 {"cause": "Loose coupling", "readings": 3, "learned": False}]


def test_an_older_ml_run_without_the_isolation_forest_still_works(client, user, mysql_copy):
    mysql_copy(_tables(anomaly=False))
    client.force_login(user)
    _review("A-R0088-8803")
    body = api_get(client, "api_maintenance").json()
    assert body["ready"] is True and body["anomaly"] is None and body["alarm_levels"] == []
    assert all(m["normal_readings"] == m["known_fault_readings"] == m["unknown_problem_readings"] == m["alarms"] == 0
               for m in body["machines"])
    assert body["reviews"]["total"] == 1 and body["reviews"]["open_alarms"] == 0
    assert body["reviews"]["reviews_model"] is None
    runs = api_get(client, "api_maintenance_runs").json()["runs"]
    assert all(r["unusual_readings"] == r["alarms"] == r["unknown_problem_readings"] == 0 for r in runs)
    run = api_get(client, "api_maintenance_run", data={"id": "R0088"}).json()
    assert run["alarms"] == [] and run["run"]["alarms"] == 0
    reading = run["readings"][4]
    assert reading["anomaly_score"] is None and reading["status"] is None and reading["unusual"] is False
    assert reading["alarm"] is False and reading["top_input"] is None and reading["deviation_pct"] is None
    alarms = api_get(client, "api_maintenance_alarms", data={"status": "all"}).json()
    assert alarms == {"alarms": [], "causes": ["Bearing wear"], "error": None}
    r = api_post(client, "api_maintenance_review", {"alarm_id": "A-R0088-8803", "verdict": "false_alarm"})
    assert r.status_code == 404


def test_before_the_first_run_the_new_keys_are_empty(client, user, mysql_copy):
    mysql_copy({"ml_run_log": [{"run_id": 1, "scenario": "reorder_plan", "run_at": RUN_AT}]})
    client.force_login(user)
    body = api_get(client, "api_maintenance").json()
    assert body["ready"] is False and body["anomaly"] is None and body["alarm_levels"] == []
    assert body["reviews"] == {"total": 0, "confirmed": 0, "false_alarms": 0, "open_alarms": 0,
                               "waiting_for_training": 0, "causes": [], "reviews_model": None}
    assert api_get(client, "api_maintenance_alarms").json() == {"alarms": [], "causes": [], "error": None}


# ---------- the runs and one run ----------

def test_the_runs_have_the_unusual_and_alarm_counts(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    runs = {r["run_id"]: r for r in api_get(client, "api_maintenance_runs").json()["runs"]}
    assert (runs["R0088"]["unusual_readings"], runs["R0088"]["alarms"], runs["R0088"]["unknown_problem_readings"]) \
        == (3, 1, 3)
    assert (runs["R0002"]["unusual_readings"], runs["R0002"]["alarms"], runs["R0002"]["unknown_problem_readings"]) \
        == (3, 1, 0)
    assert (runs["R0001"]["unusual_readings"], runs["R0001"]["alarms"]) == (0, 0)
    assert runs["R0088"]["flagged_readings"] == 0 and runs["R0002"]["flagged_readings"] == 3   # the RF's, as before
    mc02 = api_get(client, "api_maintenance_runs", data={"machine": "MC02"}).json()["runs"]
    assert [r["run_id"] for r in mc02] == ["R0002", "R0089", "R0091"] and mc02[1]["alarms"] == 1


def test_one_run_has_the_readings_judgement_and_its_alarms(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    _review("A-R0088-8803", note="Spindle bearing noisy")
    body = api_get(client, "api_maintenance_run", data={"id": "r0088"}).json()
    assert set(body) == {"run", "readings", "events", "alarms", "error"}
    assert body["run"]["unusual_readings"] == 3 and body["run"]["alarms"] == 1
    normal, fault = body["readings"][0], body["readings"][4]
    assert normal["unusual"] is False and normal["status"] == "Normal" and normal["anomaly_score"] == 0.42
    assert fault == {**fault, "anomaly_score": 0.71, "unusual": True, "alarm": True, "status": "Unknown problem",
                     "named_fault": "No Failure", "top_input": "temp_gap_k", "top_input_label": "Temperature gap",
                     "top_input_value": 13.9, "normal_value": 9.9, "deviation_pct": 40.4}
    assert fault["predicted_failure_type"] == "No Failure" and fault["actual_failure_type"] == "Bearing Fault"
    (alarm,) = body["alarms"]
    assert alarm["alarm_id"] == "A-R0088-8803" and alarm["first_reading_id"] == 8803
    assert alarm["last_reading_id"] == 8805 and alarm["readings"] == 3 and alarm["in_test"] is False
    assert alarm["machine_name"] == "Turning centre L-01" and alarm["product_code"] == "FG01484"
    assert alarm["start_time"] == "2026-10-03T06:30:00" and alarm["status"] == "Unknown problem"
    assert alarm["review"]["verdict"] == "confirmed" and alarm["review"]["note"] == "Spindle bearing noisy"
    assert alarm["review"]["reviewed_by"] is None and alarm["review"]["demo"] is False


# ---------- /api/maintenance/alarms ----------

ALARM_KEYS = {"alarm_id", "run_id", "machine_id", "machine_name", "product_code", "first_reading_id",
              "last_reading_id", "start_time", "end_time", "readings", "top_input", "top_input_label",
              "deviation_pct", "max_anomaly_score", "named_fault", "status", "actual_failure_type", "in_test",
              "review"}


def test_the_alarms_open_reviewed_all_and_by_machine(client, user, mysql_copy):
    fake = mysql_copy()
    client.force_login(user)
    _review("A-R0091-9103", reviewed_by=user)
    body = api_get(client, "api_maintenance_alarms").json()
    assert body["error"] is None and body["causes"] == ["Bearing wear"]
    assert [a["alarm_id"] for a in body["alarms"]] == ["A-R0090-9002", "A-R0089-8903", "A-R0088-8803",
                                                       "A-R0002-203"]            # open, newest first
    assert set(body["alarms"][0]) == ALARM_KEYS and body["alarms"][0]["review"] is None
    reviewed = api_get(client, "api_maintenance_alarms", data={"status": "reviewed"}).json()["alarms"]
    assert [a["alarm_id"] for a in reviewed] == ["A-R0091-9103"]
    assert reviewed[0]["review"]["reviewed_by"] == "asha" and reviewed[0]["review"]["cause"] == "Bearing wear"
    assert len(api_get(client, "api_maintenance_alarms", data={"status": "all"}).json()["alarms"]) == 5
    mc02 = api_get(client, "api_maintenance_alarms", data={"status": "ALL", "machine": "mc02"}).json()["alarms"]
    assert {a["machine_id"] for a in mc02} == {"MC02"} and len(mc02) == 3
    assert any(params[:2] == ("MC02", "MC02") for _, params in fake.calls)          # a driver parameter


@pytest.mark.parametrize("data", [{"status": "closed"}, {"machine": "x' OR 1=1 --"}])
def test_a_bad_alarm_filter_is_a_400(client, user, mysql_copy, data):
    fake = mysql_copy()
    client.force_login(user)
    r = api_get(client, "api_maintenance_alarms", data=data)
    assert r.status_code == 400 and r.json()["detail"] and r.json()["alarms"] == [] and fake.calls == []


def test_the_new_endpoints_need_a_sign_in_and_the_right_method(client, user, mysql_copy):
    mysql_copy()
    assert api_get(client, "api_maintenance_alarms").status_code == 401
    assert api_post(client, "api_maintenance_review", {"alarm_id": "A-R0088-8803"}).status_code == 401
    client.force_login(user)
    assert api_post(client, "api_maintenance_alarms", {}).status_code == 405
    assert api_get(client, "api_maintenance_review").status_code == 405


def test_mysql_down_is_a_503(client, user, mysql_down):
    client.force_login(user)
    r = api_get(client, "api_maintenance_alarms")
    assert r.status_code == 503 and r.json()["alarms"] == [] and r.json()["error"] == pages.MYSQL_DOWN
    r = api_post(client, "api_maintenance_review", {"alarm_id": "A-R0088-8803", "verdict": "false_alarm"})
    assert r.status_code == 503 and r.json()["review"] is None
    r = api_get(client, "api_maintenance")
    assert r.status_code == 503 and r.json()["anomaly"] is None and r.json()["reviews"]["total"] == 0
    assert MachineAlarmReview.objects.count() == 0


# ---------- POST /api/maintenance/review ----------

def test_any_signed_in_user_reviews_an_alarm_and_a_new_review_replaces_it(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)                 # not staff
    r = api_post(client, "api_maintenance_review", {"alarm_id": "a-r0088-8803", "verdict": "confirmed",
                                                    "cause": "  Bearing wear ", "note": "Grease dry"})
    assert r.status_code == 200, r.json()
    review = r.json()["review"]
    assert r.json()["error"] is None
    assert {k: review[k] for k in ("verdict", "cause", "note", "reviewed_by", "demo")} == {
        "verdict": "confirmed", "cause": "Bearing wear", "note": "Grease dry", "reviewed_by": "asha", "demo": False}
    assert len(review["reviewed_at"]) == 19
    saved = MachineAlarmReview.objects.get()
    assert (saved.alarm_id, saved.run_id, saved.first_reading_id, saved.last_reading_id) == \
        ("A-R0088-8803", "R0088", 8803, 8805)
    assert AuditLog.objects.filter(action="maintenance_reviewed", target="A-R0088-8803").exists()
    r = api_post(client, "api_maintenance_review", {"alarm_id": "A-R0088-8803", "verdict": "false_alarm",
                                                    "cause": "ignored for a false alarm"})
    assert r.status_code == 200 and r.json()["review"]["cause"] == ""
    assert MachineAlarmReview.objects.count() == 1 and MachineAlarmReview.objects.get().verdict == "false_alarm"


@pytest.mark.parametrize("body, status", [
    ({"alarm_id": "A-R0088-8803", "verdict": "maybe", "cause": "x"}, 400),
    ({"alarm_id": "A-R0088-8803", "verdict": "confirmed"}, 400),
    ({"alarm_id": "A-R0088-8803", "verdict": "confirmed", "cause": "   "}, 400),
    ({"alarm_id": "A-R0088-8803", "verdict": "confirmed", "cause": "x" * 81}, 400),
    ({"alarm_id": "A-R0088-8803", "verdict": "confirmed", "cause": 5}, 400),
    ({"alarm_id": "A-R0088-8803", "verdict": "false_alarm", "note": "x" * 2001}, 400),
    ({"alarm_id": "R0088", "verdict": "false_alarm"}, 400),
    ({"alarm_id": "A-R0088-8803' OR '1'='1", "verdict": "false_alarm"}, 400),
    ({"verdict": "false_alarm"}, 400),
    ({"alarm_id": "A-R0088-9999", "verdict": "false_alarm"}, 404),
])
def test_a_bad_or_unknown_review(client, user, mysql_copy, body, status):
    fake = mysql_copy()
    client.force_login(user)
    r = api_post(client, "api_maintenance_review", body)
    assert r.status_code == status and r.json()["detail"] and r.json()["review"] is None
    assert MachineAlarmReview.objects.count() == 0
    if status == 400:
        assert fake.calls == []                  # nothing read for a value that cannot be right


def test_a_cause_of_80_characters_is_fine_and_not_json_is_a_400(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    r = api_post(client, "api_maintenance_review", {"alarm_id": "A-R0089-8903", "verdict": "confirmed",
                                                    "cause": "c" * 80})
    assert r.status_code == 200 and len(MachineAlarmReview.objects.get().cause) == 80
    r = client.post("/api/maintenance/review", data="not json", content_type="application/json")
    assert r.status_code == 400


# ---------- seed_maintenance_reviews ----------

def test_the_seed_confirms_the_review_pool_bearing_alarms_and_some_false_alarms(mysql_copy, user):
    mysql_copy()
    call_command("seed_maintenance_reviews", stdout=io.StringIO())
    reviews = {r.alarm_id: r for r in MachineAlarmReview.objects.all()}
    # R0088 and R0091 are review-pool bearing runs (in_test N); R0089 is held out; R0002 is a known fault
    assert set(reviews) == {"A-R0088-8803", "A-R0091-9103", "A-R0090-9002"}
    assert reviews["A-R0088-8803"].verdict == "confirmed" and reviews["A-R0088-8803"].cause == "Bearing wear"
    assert reviews["A-R0090-9002"].verdict == "false_alarm" and reviews["A-R0090-9002"].cause == ""
    assert all(r.demo and r.reviewed_by is None for r in reviews.values())
    assert (reviews["A-R0091-9103"].first_reading_id, reviews["A-R0091-9103"].last_reading_id) == (9103, 9105)
    # again: nothing doubled, nothing changed (not even the time)
    times = {r.alarm_id: r.reviewed_at for r in MachineAlarmReview.objects.all()}
    from portal.management.commands import seed_maintenance_reviews as seed
    assert seed.seed(out=lambda *a: None) == (0, 0, 3, 0)
    assert {r.alarm_id: r.reviewed_at for r in MachineAlarmReview.objects.all()} == times
    # a person's own review is never replaced; --clear removes the demo reviews only
    MachineAlarmReview.objects.filter(alarm_id="A-R0088-8803").update(demo=False, reviewed_by=user,
                                                                       cause="Spindle bearing")
    assert seed.seed(out=lambda *a: None) == (0, 0, 2, 1)
    assert MachineAlarmReview.objects.get(alarm_id="A-R0088-8803").cause == "Spindle bearing"
    assert seed.clear(out=lambda *a: None) == 2
    assert list(MachineAlarmReview.objects.values_list("alarm_id", flat=True)) == ["A-R0088-8803"]


def test_the_seed_at_most_2_false_alarms_and_nothing_before_the_first_run(mysql_copy):
    from portal.management.commands import seed_maintenance_reviews as seed
    tables = _tables()
    extra = [{**tables["ml_maintenance_alarms"][-2], "alarm_id": f"A-R0090-{9000 + n}"} for n in (3, 4)]
    tables["ml_maintenance_alarms"] = tables["ml_maintenance_alarms"] + extra
    mysql_copy(tables)
    assert seed.seed(out=lambda *a: None)[:2] == (2, 2)
    mysql_copy(_tables(anomaly=False))
    lines = []
    assert seed.seed(out=lines.append) == (0, 0, 0, 0) and "run_ml" in lines[0]


# ---------- run_ml passes --only and the reviews ----------

def test_run_ml_passes_only_and_the_reviews(monkeypatch):
    from ml import run_ml
    _review("A-R0088-8803")
    _review("A-R0090-9002", verdict="false_alarm", cause="")
    seen = {}
    monkeypatch.setattr(run_ml, "run", lambda **kwargs: seen.update(kwargs))
    call_command("run_ml", "--only", "maintenance", "--dry-run",
                 stdout=io.StringIO())
    assert seen["only"] == ["maintenance"] and seen["dry_run"] is True
    assert seen["maintenance_reviews"] == [
        {"run_id": "R0088", "first_reading_id": 8803, "last_reading_id": 8805, "verdict": "confirmed",
         "cause": "Bearing wear"},
        {"run_id": "R0090", "first_reading_id": 9002, "last_reading_id": 9004, "verdict": "false_alarm",
         "cause": ""}]
    call_command("run_ml", stdout=io.StringIO())
    assert seen["only"] is None and seen["dry_run"] is False


# ---------- the chat: the maintenance words pick the new tables too ----------

@pytest.mark.parametrize("question", ["How many alarms did the isolation forest raise?",
                                      "which machines had unusual readings last week?",
                                      "show the anomaly scores of MC01", "any bearing wear?"])
def test_an_alarm_question_picks_the_maintenance_group_with_the_new_tables(question):
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    allowed = ALLOWED | set(pages.ANOMALY_TABLES)
    chosen = agent.tables_for_question(question, [], allowed)
    assert chosen is not None and set(agent.MAINTENANCE_TABLES) <= chosen
    assert set(pages.ANOMALY_TABLES) <= set(agent.MAINTENANCE_TABLES)


@pytest.mark.parametrize("question", ["top customers last month", "what is our stock value now?",
                                      "which products did we produce most in Oct 2026?"])
def test_other_questions_do_not_pick_them(question):
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    chosen = agent.tables_for_question(question, [], ALLOWED | set(pages.ANOMALY_TABLES)) or set()
    assert not chosen & set(pages.ANOMALY_TABLES)


# ---------- 18-Dec owner rule: no demo words in the texts shown ----------

def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def test_the_machine_health_replies_show_no_demo_words(client, user, mysql_copy):
    """The seeded reviews' note ("Demo review (SIMULATED data).") and an event text with the word are not shown; the
    reply keeps its flags ("simulated": true, a review's "demo": true)."""
    import re
    mysql_copy()
    call_command("seed_maintenance_reviews", stdout=io.StringIO())
    assert MachineAlarmReview.objects.filter(note__icontains="demo").exists()     # the data keeps its marking
    client.force_login(user)
    overview = api_get(client, "api_maintenance").json()
    alarms = api_get(client, "api_maintenance_alarms", data={"status": "all"}).json()
    runs = [api_get(client, "api_maintenance_run", data={"id": run_id}).json() for run_id in ("r0088", "r0089", "r0002")]
    assert overview["simulated"] is True and any(a["review"] and a["review"]["demo"] for a in alarms["alarms"])
    assert any(run["events"] for run in runs)
    words = re.compile(r"\b(?:demo|simulated|simulation|synthetic)\b", re.I)
    for reply in (overview, alarms, *runs):
        assert [text for text in _texts(reply) if words.search(text)] == []
