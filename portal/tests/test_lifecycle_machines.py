"""Machine maintenance prediction on the Product Lifecycle page (22-Dec, owner's item 3): portal/lifecycle_machines.py
and its view (GET /api/lifecycle/v2/machines).

Fakes only - the real MySQL is never used: maintenance.py's reads (overview, tables, runs, run_detail, alarms) and
lifecycle_machines._rows (its own grouped SELECTs) are given here.

- level all: the KPI tiles (machines, running, at risk, anomalies, most likely failure, health), the charts (health
  per machine, fault-type donut, readings mix, alarms per month), one card per machine with its status
- drill down machine -> run -> alarm (anomaly), up again, across (other machines, the work centre's production
  orders or why there are none), through only to Machine Health / the Knowledge graph trace
- every KPI / chart / series has a basis; a missing value is null with basis "missing", never 0
- the date range narrows the runs; bad / unknown ids -> 400 / 404; MySQL down -> 503; not run yet -> missing
- no demo / synthetic word in a text shown, "simulated" only as a basis value

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_machines.py -q -p no:cacheprovider
"""
import copy

import pytest

from portal import lifecycle, lifecycle_machines as lm, maintenance
from portal.lifecycle_v2 import REMOVED_PATHS
from portal.tests.test_views_ask import api_get, api_post

BASES = {"real", "simulated", "estimated", "predicted", "missing"}
MACHINES = [
    {"machine_id": "MC01", "machine_name": "CNC Lathe L-01", "machine_type": "CNC lathe", "runs": 3, "flagged_runs": 1},
    {"machine_id": "MC03", "machine_name": "Machining Centre VMC-03", "machine_type": "Vertical machining centre",
     "runs": 1, "flagged_runs": 0},
    {"machine_id": "MC04", "machine_name": "Machining Centre VMC-04", "machine_type": "Vertical machining centre",
     "runs": 0, "flagged_runs": 0}]
OVERVIEW = {"ready": True, "machines": MACHINES, "model": {"accuracy_pct": 95}, "anomaly": {}, "reviews": {}}


def _run(run_id, machine, start, flagged=0, unusual=0, alarms=0, p=0.1):
    return {"run_id": run_id, "machine_id": machine, "machine_name": "x", "product_code": "FG01484",
            "product_description": "Pump", "run_start": f"{start}T06:00:00", "run_end": f"{start}T14:00:00",
            "readings": 48, "flagged_readings": flagged, "max_fault_probability": p, "in_test": False,
            "flagged_types": [], "unusual_readings": unusual, "alarms": alarms, "unknown_problem_readings": 0}


RUNS = [_run("R0001", "MC01", "2026-01-10"), _run("R0002", "MC01", "2026-03-10", flagged=4, p=0.93),
        _run("R0003", "MC01", "2026-05-10", unusual=5, alarms=1), _run("R0004", "MC03", "2026-02-01", unusual=2)]
ALARM = {"alarm_id": "A-R0003-103", "run_id": "R0003", "machine_id": "MC01", "machine_name": "CNC Lathe L-01",
         "product_code": "FG01484", "first_reading_id": 103, "last_reading_id": 105, "start_time": "2026-05-10T07:00:00",
         "end_time": "2026-05-10T07:20:00", "readings": 3, "top_input": "temp_gap_k", "top_input_label": "Temperature gap",
         "deviation_pct": 41.5, "max_anomaly_score": 0.7312, "named_fault": "No Failure", "status": "Unknown problem",
         "actual_failure_type": "Bearing Fault", "in_test": True, "review": None}


def _reading(i, unusual=False, alarm=False, fault="No Failure", p=0.02):
    return {"reading_id": 100 + i, "reading_time": f"2026-05-10T{6 + i // 6:02d}:{i % 6 * 10:02d}:00",
            "air_temp_k": 300.0, "process_temp_k": 310.0 + (4 if unusual else 0), "rotational_speed_rpm": 1500,
            "torque_nm": 40.0, "tool_wear_min": 10 * i, "predicted_failure_type": fault, "fault_probability": p,
            "actual_failure_type": "No Failure", "anomaly_score": 0.7 if unusual else 0.4,
            "status": "Unknown problem" if unusual else "Normal", "named_fault": "No Failure",
            "top_input": "temp_gap_k", "top_input_label": "Temperature gap", "top_input_value": 14.0,
            "normal_value": 10.0, "deviation_pct": 40.0, "unusual": unusual, "alarm": alarm}


READINGS = [_reading(i) for i in range(3)] + [_reading(3, True, True), _reading(4, True, True), _reading(5, True, True)] \
    + [_reading(6, fault="Tool Wear Failure", p=0.88)]
FAULTS = [{"machine_id": "MC01", "failure_type": "Tool Wear Failure", "readings": 4, "avg_p": 0.8, "max_p": 0.93},
          {"machine_id": "MC01", "failure_type": "Power Failure", "readings": 1, "avg_p": 0.6, "max_p": 0.6}]
STATUS = [{"machine_id": "MC01", "status": "Normal", "readings": 90}, {"machine_id": "MC01", "status": "Known fault",
                                                                       "readings": 4},
          {"machine_id": "MC01", "status": "Unknown problem", "readings": 6},
          {"machine_id": "MC03", "status": "Normal", "readings": 46},
          {"machine_id": "MC03", "status": "Unknown problem", "readings": 2}]
UNKNOWN = [{"machine_id": "MC01", "named_fault": "Bearing wear", "readings": 3, "max_score": 0.7, "normal_readings": 0}]
LAST = [{"machine_id": "MC01", "reading_time": "2026-05-10T13:50:00", "air_temp_k": 300, "process_temp_k": 310,
         "rotational_speed_rpm": 1500, "torque_nm": 40, "tool_wear_min": 200}]
WCS = [{"machine_id": "MC01", "wc": "CNC-MC01", "name": "CNC turning on CNC Lathe L-01 (MC01)"}]
ORDERS = [{"order_no": "PO-TP-0001-RT", "item_code": "MC-TPRT", "order_level": "Machined component", "status": "Closed",
           "run_start": "2026-05-10T08:00:00", "input_qty": 10, "good_qty": 9, "scrap_qty": 1, "rework_qty": 0,
           "downtime_min": 5, "downtime_reason": "Tool change"}]
TOTALS = [{"logs": 1, "input": 10, "scrap": 1, "rework": 0, "downtime": 5}]
ALL_TABLES = set(maintenance.TABLES) | set(maintenance.ANOMALY_TABLES) | {"sim_work_centres", "sim_operation_logs",
                                                                           "ml_run_log"}


@pytest.fixture(autouse=True)
def fresh():
    lm.clear_cache()
    yield
    lm.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    state = {"sql": [], "overview": copy.deepcopy(OVERVIEW), "down": False}

    def rows(sql, params=(), most=2000):
        if state["down"]:
            raise lifecycle.Unavailable(maintenance.MYSQL_DOWN)
        state["sql"].append((sql, list(params)))
        assert sql.count("%s") == len(list(params)), sql
        for key, value in ((lm.FAULT_SQL, FAULTS), (lm.UNKNOWN_SQL, UNKNOWN), (lm.STATUS_SQL, STATUS),
                           (lm.LAST_READING_SQL, LAST), (lm.WORK_CENTRES_SQL, WCS), (lm.ORDERS_SQL, ORDERS),
                           (lm.ORDER_TOTALS_SQL, TOTALS)):
            if sql == key:
                return copy.deepcopy(value)
        raise AssertionError(sql)

    def overview():
        if state["down"]:
            raise maintenance.Unavailable(maintenance.MYSQL_DOWN)
        return copy.deepcopy(state["overview"])

    def run_detail(run_id):
        run = next((r for r in RUNS if r["run_id"] == run_id), None)
        if run is None:
            raise maintenance.NotFound(maintenance.NO_RUN.format(run_id=run_id))
        return {"run": copy.deepcopy(run), "readings": copy.deepcopy(READINGS),
                "events": [{"event_id": 1, "event_time": "2026-05-10T07:30:00", "event_type": "Bearing service",
                            "outcome": "Bearing replaced"}],
                "alarms": [copy.deepcopy(ALARM)] if run_id == "R0003" else [], "error": None}
    monkeypatch.setattr(lm, "_rows", rows)
    monkeypatch.setattr(maintenance, "overview", overview)
    monkeypatch.setattr(maintenance, "tables", lambda: set(ALL_TABLES))
    monkeypatch.setattr(maintenance, "runs", lambda machine="", product="": {"runs": copy.deepcopy(RUNS),
                                                                             "error": None})
    monkeypatch.setattr(maintenance, "alarms", lambda status="open", machine="": {"alarms": [copy.deepcopy(ALARM)],
                                                                                   "causes": [], "error": None})
    monkeypatch.setattr(maintenance, "run_detail", run_detail)
    return state


def _bases(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "basis":
                found.append(v)
            else:
                _bases(v, found)
    elif isinstance(value, list):
        for v in value:
            _bases(v, found)
    return found


def _texts(value, out=None, key=""):
    """Every string shown (not the basis / kind / source / id fields)."""
    out = [] if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            if k not in ("basis", "basis_labels", "source", "kind", "tables", "href"):
                _texts(v, out, k)
    elif isinstance(value, list):
        for v in value:
            _texts(v, out, key)
    elif isinstance(value, str):
        out.append(value)
    return out


def _check_kpis(reply):
    for k in reply["kpis"]:
        assert k["basis"] in BASES
        if k["value"] is None:
            assert k["basis"] == "missing" and k["missing"]["reason"]
        else:
            assert k["basis"] != "missing"
    for chart in reply["charts"]:
        assert chart["basis"] in BASES and chart["title"]
    assert set(_bases(reply)) <= BASES


def test_all_machines_give_kpis_charts_and_a_card_per_machine(fake):
    r = lm.machines({})
    assert r["level"] == "all" and r["ready"] is True
    keys = [k["key"] for k in r["kpis"]]
    assert keys == ["machines", "running", "at_risk", "anomalies", "likely_failure", "health"]
    by = {k["key"]: k for k in r["kpis"]}
    assert by["machines"]["value"] == 3 and by["running"]["value"] == 2 and by["anomalies"]["value"] == 1
    assert by["at_risk"]["value"] == 1 and "MC01" in by["at_risk"]["sub"]
    assert by["likely_failure"]["label"].endswith("Tool Wear Failure") and by["likely_failure"]["value"] == 93.0
    assert [c["key"] for c in r["charts"]] == ["health", "failures", "readings_mix", "alarms_month"]
    cards = {c["machine_id"]: c for c in r["machines"]}
    assert cards["MC01"]["status"] == "act" and cards["MC03"]["status"] == "watch"
    assert cards["MC04"]["status"] == "no_data" and cards["MC04"]["runs"] == 0
    assert cards["MC01"]["health_score"] == 90.0 and cards["MC01"]["run_hours"] == 24.0
    assert cards["MC01"]["likely_failure"]["failure_type"] == "Tool Wear Failure"
    # a cause learned from the reviews is a failure that may occur, named by the Isolation Forest side
    assert any(f["failure_type"] == "Bearing wear" and f["source"] == "Isolation Forest"
               for f in cards["MC01"]["failures"])
    assert r["charts"][0]["drill"] == "machine" and r["charts"][0]["keys"] == ["MC01", "MC03", "MC04"]
    _check_kpis(r)


def test_one_machine_drills_down_to_runs_and_across_to_its_production_orders(fake):
    r = lm.machines({"machine": "mc01"})
    assert r["level"] == "machine" and r["title"].startswith("MC01")
    assert [x["run_id"] for x in r["runs"]] == ["R0003", "R0002", "R0001"]          # newest first
    assert r["up"] == {"label": "All machines", "params": {}}
    runs_chart = r["charts"][0]
    assert runs_chart["type"] == "readings" and runs_chart["drill"] == "run" and runs_chart["keys"][0] == "R0001"
    assert {m["level"] for m in runs_chart["markers"]} == {"alarm", "flag"}
    orders = r["orders"]
    assert orders["work_centre"]["code"] == "CNC-MC01" and orders["missing"] is None
    assert orders["items"][0]["params"] == {"order_no": "PO-TP-0001-RT", "stage": "production"}
    hrefs = [link["href"] for link in r["through"]]
    assert "/maintenance?machine=MC01" in hrefs and any(h.startswith("/graph?trace=work_centre") for h in hrefs)
    assert not any(h.startswith(p) for h in hrefs for p in REMOVED_PATHS)
    _check_kpis(r)


def test_a_machining_centre_without_a_work_centre_says_why_there_are_no_orders(fake):
    r = lm.machines({"machine": "MC03"})
    assert r["orders"]["items"] == [] and "not a work centre" in r["orders"]["missing"]
    assert not any(sql == lm.ORDERS_SQL for sql, _p in fake["sql"])


def test_a_run_shows_the_readings_with_anomaly_markers_and_the_failure_types(fake):
    r = lm.machines({"run": "R0003"})
    assert r["level"] == "run" and r["up"] == {"label": "MC01", "params": {"machine": "MC01"}}
    sensors, model = r["charts"][0], r["charts"][1]
    assert sensors["key"] == "sensors" and len(sensors["times"]) == len(READINGS)
    assert sensors["series"][0]["name"].startswith("Temperature gap") and sensors["series"][0]["values"][3] == 14.0
    assert {m["index"] for m in sensors["markers"] if m["level"] == "alarm"} == {3, 4, 5}
    assert any(m["level"] == "flag" and m["label"] == "Tool Wear Failure" for m in model["markers"])
    assert model["series"][0]["values"][6] == 88.0                                    # fault probability in %
    types = {f["failure_type"]: f for f in r["failures"]}
    assert types["Tool Wear Failure"]["max_probability_pct"] == 88.0
    assert types["Unknown problem"]["readings"] == 3
    assert r["events"][0]["event_type"] == "Bearing service" and r["alarms"][0]["alarm_id"] == ALARM["alarm_id"]
    _check_kpis(r)


def test_an_anomaly_shows_its_window_score_deviation_and_review(fake):
    r = lm.machines({"alarm": "a-r0003-103"})
    assert r["level"] == "alarm" and r["focus"]["alarm_id"] == "A-R0003-103"
    assert r["charts"][0]["window"] == {"from": 3, "to": 5} and r["charts"][0]["normal"] == 10.0
    by = {k["key"]: k for k in r["kpis"]}
    assert by["score"]["text"] == "0.731" and by["deviation"]["value"] == 41.5
    assert by["named"]["value"] is None and by["named"]["text"] == "Unknown problem"
    assert by["review"]["text"] == "Not reviewed yet"
    assert r["up"] == {"label": "Run R0003", "params": {"machine": "MC01", "run": "R0003"}}
    with pytest.raises(lifecycle.NotFound):
        lm.machines({"alarm": "A-R0001-1"})


def test_the_date_range_narrows_the_runs_and_is_sent_to_the_grouped_reads(fake):
    r = lm.machines({"from": "2026-02-01", "to": "2026-04-30"})
    assert r["period"] == {"from": "2026-02-01", "to": "2026-04-30"}
    by = {k["key"]: k for k in r["kpis"]}
    assert by["running"]["value"] == 2 and by["anomalies"]["value"] == 0
    fault_params = next(p for sql, p in fake["sql"] if sql == lm.FAULT_SQL)
    assert str(fault_params[0]) == "2026-02-01" and str(fault_params[2]) == "2026-05-01"


@pytest.mark.parametrize("params, error", [
    ({"machine": "X1"}, lifecycle.BadRequest), ({"run": "RUN1"}, lifecycle.BadRequest),
    ({"alarm": "A-1"}, lifecycle.BadRequest), ({"from": "2026-13-01"}, lifecycle.BadRequest),
    ({"from": "2026-05-01", "to": "2026-04-01"}, lifecycle.BadRequest), ({"machine": "MC09"}, lifecycle.NotFound),
    ({"run": "R0999"}, lifecycle.NotFound), ({"machine": "MC03", "run": "R0001"}, lifecycle.NotFound)])
def test_bad_and_unknown_values(fake, params, error):
    with pytest.raises(error):
        lm.machines(params)


def test_before_the_first_ml_run_the_popup_says_what_is_missing(fake):
    fake["overview"] = {"ready": False, "machines": []}
    r = lm.machines({})
    assert r["kpis"][0]["value"] is None and r["kpis"][0]["basis"] == "missing"
    assert "run_ml" in r["missing"]["reason"] and r["machines"] == []


def test_no_demo_word_in_a_text_shown(fake):
    for params in ({}, {"machine": "MC01"}, {"run": "R0003"}, {"alarm": "A-R0003-103"}):
        lm.clear_cache()
        for text in _texts(lm.machines(params)):
            assert not any(w in text.lower() for w in ("demo", "synthetic", "simulated")), text


def test_the_reply_is_kept_and_clear_cache_forgets_it(fake):
    lm.machines({})
    n = len(fake["sql"])
    lm.machines({})
    assert len(fake["sql"]) == n
    lm.clear_cache()
    lm.machines({})
    assert len(fake["sql"]) > n


def test_the_api(client, user, fake):
    assert api_get(client, "api_lifecycle_v2_machines").status_code == 401
    client.force_login(user)
    assert api_post(client, "api_lifecycle_v2_machines", {}).status_code == 405
    r = api_get(client, "api_lifecycle_v2_machines", data={"machine": "MC01"})
    assert r.status_code == 200 and r.json()["level"] == "machine"
    r = api_get(client, "api_lifecycle_v2_machines", data={"machine": "bad"})
    assert r.status_code == 400 and r.json()["error"] and r.json()["ready"] is False
    assert api_get(client, "api_lifecycle_v2_machines", data={"run": "R0999"}).status_code == 404
    lm.clear_cache()
    fake["down"] = True
    r = api_get(client, "api_lifecycle_v2_machines")
    assert r.status_code == 503 and r.json()["error"] == lifecycle.MYSQL_DOWN
