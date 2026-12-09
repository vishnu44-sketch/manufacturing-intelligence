"""Predictive Maintenance (09-Dec): the SIMULATED machine data and model of ml/maintenance.py, and the read-only API
of the Machine Health page (portal/maintenance.py, maintenance_api.py).

- the simulation: the same data every time (fixed seed), only real product codes (a code missing in dim_products is
  left out, never invented), runs on the products' production days (fallback days without them), every reading
  inside its run, the events after the fault (the service before the next reading), every scenario on every product
  and machine, readings in the AI4I value ranges, verify() finds a broken dataset
- the model: whole runs held out (every scenario among them, never in training), the 5 readings only, the result
  per fault type (caught / missed / recall %, normal readings flagged, accuracy) and the tables' shape
- the runner may write sim_* tables (and still nothing but ml_* / sim_* in ss_gold)
- the API: sign-in, GET only, ready false before the first run, the reply shapes of the contract, the filters as
  driver parameters, 400 / 404, 503 when MySQL is down - on an in-memory SQLite copy of the run's tables (the SQL is
  the module's own; the real MySQL is never used)

No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_maintenance.py
"""
import datetime
import re
import sqlite3

import numpy as np
import pandas as pd
import pytest

from ml import db, maintenance, run_ml
from portal import maintenance as pages
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

RUN_AT = datetime.datetime(2026, 12, 9, 12, 0)
PRODUCT_IDS = {"FG01484": 1514, "FG00542": 572, "FG00006": 6}


def _inputs(days_per_product=29, missing=()):
    """dim_products with the 3 demo products (and others), and Production receipts on days_per_product days each."""
    products = pd.DataFrame({
        "product_id": [1514, 572, 6, 99],
        "product_code": ["FG01484", "FG00542", "FG00006", "FG09999"],
        "product_description": ["GCI TX-675-3A 0.4kW (415V 50Hz)", "YTH-PARTS TX-325-3A 2.2kW (415V 50Hz)",
                                "Coolant pump PR-543-2C 2.2kW (415V 50Hz)", "Other item"]})
    products = products[~products["product_code"].isin(missing)]
    rows = []
    for n, (code, product_id) in enumerate(PRODUCT_IDS.items()):
        for day in pd.date_range(f"2024-04-0{n + 2}", periods=days_per_product, freq="31D"):
            rows += [{"product_id": product_id, "posting_date": day.date(), "quantity": 10.0}] * 2   # 2 receipts a day
    return {"products": products, "fg_production": pd.DataFrame(rows),
            "data_from": datetime.date(2024, 4, 2), "data_to": datetime.date(2026, 10, 31)}


def _run(inputs=None):
    saved = []
    results, metric, summary = maintenance.run(inputs or _inputs(), None, RUN_AT, lambda f, n: saved.append(n))
    return {t.name: rows for t, rows in results.items()}, metric, summary, saved


@pytest.fixture(scope="module")
def result():
    return _run()


def _frames(tables):
    return {name: pd.DataFrame(rows) for name, rows in tables.items()}


# ---------- the simulation ----------

def test_the_same_data_and_scores_every_time(result):
    again = _run()
    assert again[0] == result[0] and again[1] == result[1] and again[2] == result[2]


def test_only_real_product_codes_with_their_item_master_description(result):
    runs = _frames(result[0])["sim_production_runs"]
    assert set(runs["product_code"]) == set(maintenance.PRODUCT_CODES)
    assert dict(zip(runs["product_code"], runs["product_description"]))["FG01484"] == "GCI TX-675-3A 0.4kW (415V 50Hz)"
    products, days, _ = maintenance.production_days(_inputs(missing=("FG00542",)))   # not in dim_products: left out
    assert products["product_code"].tolist() == ["FG01484", "FG00006"]
    assert set(maintenance.simulate(days)["runs"]["product_code"]) == {"FG01484", "FG00006"}
    tables, metric, summary, _ = _run(_inputs(missing=maintenance.PRODUCT_CODES))
    assert all(rows == [] for rows in tables.values()) and metric[1] is None and "nothing simulated" in summary[0]


def test_runs_are_on_the_production_days_with_a_reading_every_10_minutes(result):
    f = _frames(result[0])
    runs, readings = f["sim_production_runs"], f["sim_machine_readings"]
    inputs = _inputs()
    days = {(code, d) for code, pid in PRODUCT_IDS.items()
            for d in inputs["fg_production"].loc[inputs["fg_production"]["product_id"] == pid, "posting_date"]}
    assert {(r.product_code, r.run_start.date()) for r in runs.itertuples()} == days      # one run per product and day
    assert len(runs) == 87 and runs["run_id"].tolist() == [f"R{i:04d}" for i in range(1, 88)]
    assert (runs["run_end"] - runs["run_start"] == pd.Timedelta(hours=8)).all()
    assert set(runs["run_start"].dt.hour) <= {6, 14} and (runs["simulated"] == "Y").all()
    assert not runs.duplicated(["machine_id", "run_start"]).any()                          # a machine runs once at a time
    assert (readings.groupby("run_id").size() == 48).all()
    steps = readings.sort_values(["run_id", "reading_time"]).groupby("run_id")["reading_time"].diff().dropna()
    assert (steps == pd.Timedelta(minutes=10)).all()
    assert "Production receipt days" in result[2][0]


def test_without_production_days_the_fallback_days_are_used_and_said():
    inputs = _inputs(days_per_product=3)
    products, days, fallback = maintenance.production_days(inputs)
    assert fallback == list(maintenance.PRODUCT_CODES)
    assert len(days) == 3 * maintenance.FALLBACK_DAYS and all(d.weekday() < 6 for d in days["day"])
    assert days["day"].min() >= inputs["data_from"] and days["day"].max() <= inputs["data_to"]
    _, _, summary, _ = _run(inputs)
    assert "fallback days" in summary[0]


def test_every_reading_is_inside_its_run_on_its_machine_and_product(result):
    f = _frames(result[0])
    readings = f["sim_machine_readings"].merge(f["sim_production_runs"], on="run_id", suffixes=("", "_run"))
    assert len(readings) == len(f["sim_machine_readings"])
    assert ((readings["reading_time"] >= readings["run_start"]) & (readings["reading_time"] < readings["run_end"])).all()
    assert (readings["machine_id"] == readings["machine_id_run"]).all()
    assert (readings["product_code"] == readings["product_code_run"]).all()
    assert not f["sim_machine_readings"]["reading_id"].duplicated().any()
    assert set(f["sim_production_runs"]["machine_id"]) <= set(f["sim_machines"]["machine_id"])


def test_the_events_come_after_the_fault_and_the_service_before_the_next_reading(result):
    f = _frames(result[0])
    runs, readings, events = f["sim_production_runs"], f["sim_machine_readings"], f["sim_machine_events"]
    fault_runs = set(runs.loc[runs["scenario"] != "normal", "run_id"])
    assert set(events["run_id"]) == fault_runs and len(events) == 2 * len(fault_runs)
    service = {"tool_wear": "Tool replacement", "heat_dissipation": "Cooling service"}
    for run in runs[runs["scenario"] != "normal"].itertuples():
        mine = readings[readings["run_id"] == run.run_id]
        faults = mine[mine["target"] == 1]
        assert set(faults["failure_type"]) == {maintenance.FAILURE_OF[run.scenario]} and 4 <= len(faults) <= 7
        flagged, fixed = events[events["run_id"] == run.run_id].sort_values("event_time")["event_type"].tolist(), None
        assert flagged == ["Fault flagged", service[run.scenario]]
        fixed = events[(events["run_id"] == run.run_id) & (events["event_type"] == service[run.scenario])].iloc[0]
        alarm = events[(events["run_id"] == run.run_id) & (events["event_type"] == "Fault flagged")].iloc[0]
        after = mine[mine["reading_time"] > faults["reading_time"].max()]
        assert alarm["event_time"] >= faults["reading_time"].min()
        assert faults["reading_time"].max() < fixed["event_time"] < after["reading_time"].min()
        assert (after["target"] == 0).all() and len(after) >= 3                # back to normal after the service
        if run.scenario == "tool_wear":
            assert after["tool_wear_min"].iloc[0] <= 5                         # a new tool
    assert maintenance.verify(maintenance.simulate(maintenance.production_days(_inputs())[1]),
                              set(maintenance.PRODUCT_CODES)) == []


def test_the_fault_patterns_and_the_value_ranges(result):
    readings = _frames(result[0])["sim_machine_readings"]
    gap = readings["process_temp_k"] - readings["air_temp_k"]
    heat = readings["failure_type"] == maintenance.HEAT
    wear = readings["failure_type"] == maintenance.TOOL_WEAR
    normal = readings["failure_type"] == maintenance.NORMAL
    assert (gap[heat] < 8.65).all() and (readings.loc[heat, "rotational_speed_rpm"] < 1380).all()
    assert (readings.loc[wear, "tool_wear_min"] >= 195).all() and (readings.loc[wear, "tool_wear_min"] <= 253).all()
    assert (readings.loc[normal, "tool_wear_min"] <= 212).all() and (gap[normal] > 8.5).all()
    assert readings["air_temp_k"].between(295, 305).all() and readings["process_temp_k"].between(304, 316).all()
    assert readings["rotational_speed_rpm"].between(1150, 2900).all() and readings["torque_nm"].between(4, 77).all()
    assert set(readings["failure_type"]) == {maintenance.NORMAL, maintenance.TOOL_WEAR, maintenance.HEAT}
    assert ((readings["target"] == 1) == ~normal).all()


def test_neither_the_product_nor_the_machine_tells_the_scenario(result):
    runs = _frames(result[0])["sim_production_runs"]
    for key in ("product_code", "machine_id"):
        counts = pd.crosstab(runs[key], runs["scenario"])
        assert set(counts.columns) == {"normal", "tool_wear", "heat_dissipation"}
        assert (counts >= 2).all().all(), key
    shares = runs["scenario"].value_counts(normalize=True)
    assert 0.2 <= shares["tool_wear"] <= 0.3 and 0.2 <= shares["heat_dissipation"] <= 0.3


def test_verify_finds_a_broken_dataset():
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])
    broken = {k: v.copy() for k, v in sim.items()}
    broken["readings"].loc[0, "reading_time"] = broken["runs"].loc[0, "run_end"]       # outside its run
    broken["readings"].loc[1, "target"] = 1                                           # label disagrees
    runs = broken["runs"].set_index("run_id")
    broken["events"].loc[0, "event_time"] = runs.loc[broken["events"].loc[0, "run_id"], "run_start"]  # before the fault
    problems = maintenance.verify(broken, set(maintenance.PRODUCT_CODES))
    assert "a reading is outside its run" in problems and "target and failure_type disagree" in problems
    assert any("comes before the fault" in p for p in problems)
    assert maintenance.verify(sim, {"FG01484"}) == ["a run has a product code that is not in dim_products"]


# ---------- the model ----------

def test_whole_runs_are_held_out_with_every_scenario_and_never_trained_on(monkeypatch):
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])
    runs, readings = sim["runs"], sim["readings"]
    test = maintenance.split_runs(runs)
    assert test == maintenance.split_runs(runs)                                         # the same every time
    assert set(runs.loc[runs["run_id"].isin(test), "scenario"]) == {"normal", "tool_wear", "heat_dissipation"}
    assert 0.2 <= len(test) / len(runs) <= 0.3
    seen = {}

    class Spy(maintenance.RandomForestClassifier):
        def fit(self, X, y):
            seen["X"], seen["y"] = X, y
            return super().fit(X, y)

    monkeypatch.setattr(maintenance, "RandomForestClassifier", Spy)
    model = maintenance.train(readings, test)
    trained = readings[~readings["run_id"].isin(test)]
    assert len(seen["X"]) == len(trained) and seen["X"].shape[1] == 5                  # the 5 readings only
    assert np.array_equal(seen["X"], trained[maintenance.FEATURES].to_numpy(dtype=float))
    assert model.class_weight == "balanced_subsample"
    assert maintenance.FEATURES == ["air_temp_k", "process_temp_k", "rotational_speed_rpm", "torque_nm", "tool_wear_min"]


def test_the_scores_mark_the_held_out_readings(result):
    f = _frames(result[0])
    scores, runs = f["ml_maintenance_scores"], f["sim_production_runs"]
    assert len(scores) == len(f["sim_machine_readings"]) and scores["reading_id"].is_unique
    test = maintenance.split_runs(runs)
    assert set(scores.loc[scores["in_test"] == "Y", "run_id"]) == test
    assert scores["fault_probability"].between(0, 1).all()
    assert ((scores["flagged"] == "Y") == (scores["predicted_failure_type"] != maintenance.NORMAL)).all()
    normal_pred = scores["predicted_failure_type"] == maintenance.NORMAL
    assert (scores.loc[normal_pred, "fault_probability"] <= 0.67).all()     # 'No Failure' won: its share is >= 1/3
    assert (scores["actual_failure_type"] == f["sim_machine_readings"]["failure_type"]).all()


def test_evaluate_counts_caught_missed_and_false_flags():
    n, tw, hd = maintenance.NORMAL, maintenance.TOOL_WEAR, maintenance.HEAT
    actual = [n, n, n, n, tw, tw, hd, hd, hd, hd]
    predicted = [n, n, n, tw, tw, n, hd, hd, hd, tw]
    runs = ["A", "A", "B", "B", "A", "A", "C", "C", "C", "C"]
    out = maintenance.evaluate(actual, predicted, runs)
    assert out == {"test_readings": 10, "accuracy_pct": 70.0, "normal_readings": 4, "false_flags": 1,
                   "false_flag_pct": 25.0, "tool_wear_readings": 2, "tool_wear_caught": 1, "tool_wear_missed": 1,
                   "tool_wear_recall_pct": 50.0, "heat_dissipation_readings": 4, "heat_dissipation_caught": 3,
                   "heat_dissipation_missed": 1, "heat_dissipation_recall_pct": 75.0, "fault_recall_pct": 66.67,
                   "fault_runs": 2, "fault_runs_caught": 2}


def test_the_model_row_and_the_run_log_metric(result):
    tables, (metric, value), summary, saved = result
    (row,) = tables["ml_maintenance_models"]
    assert set(row) == set(maintenance.MODELS_TABLE.column_names)
    assert row["model"] == "Random Forest" and row["chosen"] == "Y"
    assert row["train_runs"] + row["test_runs"] == 87
    assert row["tool_wear_caught"] + row["tool_wear_missed"] == row["tool_wear_readings"] > 0
    assert row["heat_dissipation_caught"] + row["heat_dissipation_missed"] == row["heat_dissipation_readings"] > 0
    assert row["normal_readings"] + row["tool_wear_readings"] + row["heat_dissipation_readings"] == row["test_readings"]
    assert row["accuracy_pct"] > 90 and row["false_flag_pct"] < 5 and row["fault_recall_pct"] > 60
    assert metric == "fault recall % (held-out runs)" and value == row["fault_recall_pct"]
    assert 0 < row["fault_runs_caught"] <= row["fault_runs"]
    assert "SIMULATED" in summary[0] and "held out" in summary[1]
    assert saved == ["maintenance_readings.csv", "maintenance_model.csv"]
    for table in maintenance.TABLES:
        rows = tables[table.name]
        assert rows and set(rows[0]) == set(table.column_names), table.name


def test_trained_on_says_simulated_and_the_held_out_runs(result):
    text = maintenance.trained_on(_inputs(), None, result[0]["ml_maintenance_scores"])
    assert text.startswith("SIMULATED: 87 runs (4,176 readings) of 4 machines making FG01484, FG00542, FG00006")
    assert "production days" in text and "runs held out" in text and len(text) <= 255
    assert maintenance.trained_on(_inputs(), None, []) is None


# ---------- the runner ----------

def test_the_runner_has_the_maintenance_scenario_and_may_write_sim_tables():
    assert run_ml.SCENARIOS[-1] is maintenance and maintenance.TABLE.name == "ml_maintenance_scores"
    for table in maintenance.TABLES:
        assert table.name.startswith(("ml_maintenance_", "sim_")) and table.comment
        assert all(comment for _, _, comment in table.columns)
        assert "`ss_gold`." in table.create_sql()
    for table in maintenance.SIM_TABLES:
        assert "SIMULATED" in table.comment
    assert db.check_target("ss_gold", "sim_machines") is None
    for database, name in (("other_db", "sim_machines"), ("ss_gold", "simx"), ("ss_gold", "SIM_X"),
                           ("ss_gold", "sim_x`; DROP TABLE dim_products; --"), ("ss_gold", "dim_sim_x")):
        with pytest.raises(db.WriteRefused):
            db.check_target(database, name)


# ---------- the API (an in-memory SQLite copy of the tables) ----------

_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


class SqliteWarehouse:
    """warehouse.run_select_params on SQLite: the module's own SQL (%s -> ?), information_schema answered from the
    tables loaded; 'YYYY-MM-DD HH:MM:SS' text comes back as a datetime (like pymysql)."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        for name, rows in tables.items():
            frame = pd.DataFrame(rows)
            for column in frame.columns:
                if frame[column].map(lambda v: isinstance(v, (pd.Timestamp, datetime.datetime))).any():
                    frame[column] = pd.to_datetime(frame[column]).dt.strftime("%Y-%m-%d %H:%M:%S")
            frame.to_sql(name, self.conn, index=False)
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        columns = [d[0] for d in cursor.description]
        rows = [[datetime.datetime.fromisoformat(v) if isinstance(v, str) and _STAMP.match(v) else v for v in row]
                for row in cursor.fetchall()[:max_rows]]
        return {"columns": columns, "rows": rows, "truncated": False}


@pytest.fixture
def mysql_copy(monkeypatch, result):
    """install() = the tables of the run + its ml_run_log line; install(tables) = only those tables."""
    def install(tables=None):
        if tables is None:
            tables = {**result[0], "ml_run_log": [{"run_id": 7, "scenario": "maintenance", "run_at": RUN_AT}]}
        fake = SqliteWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    return install


def test_a_stranger_must_sign_in(client, mysql_copy):
    mysql_copy()
    for name in ("api_maintenance", "api_maintenance_runs", "api_maintenance_run"):
        assert api_get(client, name).status_code == 401


def test_get_only(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    for name in ("api_maintenance", "api_maintenance_runs", "api_maintenance_run"):
        assert api_post(client, name, {}).status_code == 405


def test_before_the_first_run_it_is_not_ready(client, user, mysql_copy):
    mysql_copy({"ml_run_log": [{"run_id": 1, "scenario": "reorder_plan", "run_at": RUN_AT}]})
    client.force_login(user)
    assert api_get(client, "api_maintenance").json() == {
        "ready": False, "simulated": True, "run_at": None, "machines": [], "products": [], "model": None, "error": None}
    assert api_get(client, "api_maintenance_runs").json() == {"runs": [], "error": None}
    r = api_get(client, "api_maintenance_run", data={"id": "R0001"})
    assert r.status_code == 404 and "run_ml" in r.json()["detail"]


def test_mysql_down_is_a_503_not_a_500(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    r = api_get(client, "api_maintenance")
    assert r.status_code == 503 and r.json()["ready"] is False and r.json()["error"] == pages.MYSQL_DOWN
    r = api_get(client, "api_maintenance_runs", data={"machine": "MC01"})
    assert r.status_code == 503 and r.json()["runs"] == [] and r.json()["error"] == pages.MYSQL_DOWN
    r = api_get(client, "api_maintenance_run", data={"id": "R0001"})
    assert r.status_code == 503 and r.json()["error"] == pages.MYSQL_DOWN


def test_the_overview(client, user, mysql_copy, result):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_maintenance").json()
    assert set(body) == {"ready", "simulated", "run_at", "machines", "products", "model", "error"}
    assert body["ready"] is True and body["simulated"] is True and body["error"] is None
    assert body["run_at"] == "2026-12-09T12:00:00"
    f = _frames(result[0])
    runs, scores = f["sim_production_runs"], f["ml_maintenance_scores"]
    assert [m["machine_id"] for m in body["machines"]] == ["MC01", "MC02", "MC03", "MC04"]
    first = body["machines"][0]
    assert set(first) == {"machine_id", "machine_name", "machine_type", "runs", "flagged_runs", "last_run_end"}
    assert first["machine_name"] == "CNC Lathe L-01" and first["runs"] == int((runs["machine_id"] == "MC01").sum())
    flagged = scores[(scores["machine_id"] == "MC01") & (scores["flagged"] == "Y")]["run_id"].nunique()
    assert first["flagged_runs"] == flagged
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", first["last_run_end"])
    assert sum(m["runs"] for m in body["machines"]) == 87
    assert body["products"][0] == {"product_code": "FG01484", "product_description": "GCI TX-675-3A 0.4kW (415V 50Hz)",
                                   "runs": int((runs["product_code"] == "FG01484").sum())}
    model, row = body["model"], result[0]["ml_maintenance_models"][0]
    assert set(model) == {"model", "test_runs", "accuracy_pct", "false_flag_pct", "faults"}
    assert model["model"] == "Random Forest" and model["test_runs"] == row["test_runs"]
    assert model["accuracy_pct"] == row["accuracy_pct"] and model["false_flag_pct"] == row["false_flag_pct"]
    assert model["faults"] == [
        {"failure_type": "Tool Wear Failure", "caught": row["tool_wear_caught"], "missed": row["tool_wear_missed"],
         "recall_pct": row["tool_wear_recall_pct"]},
        {"failure_type": "Heat Dissipation Failure", "caught": row["heat_dissipation_caught"],
         "missed": row["heat_dissipation_missed"], "recall_pct": row["heat_dissipation_recall_pct"]}]


RUN_KEYS = {"run_id", "machine_id", "machine_name", "product_code", "product_description", "run_start", "run_end",
            "readings", "flagged_readings", "first_flag_time", "max_fault_probability", "in_test"}


def test_the_runs_and_their_filters(client, user, mysql_copy, result):
    fake = mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_maintenance_runs").json()
    assert body["error"] is None and len(body["runs"]) == 87
    first = body["runs"][0]
    assert set(first) == RUN_KEYS and first["run_id"] == "R0001" and first["readings"] == 48
    assert re.fullmatch(r"2024-04-02T(06|14):00:00", first["run_start"]) and isinstance(first["in_test"], bool)
    scores = _frames(result[0])["ml_maintenance_scores"]
    for run in body["runs"]:
        mine = scores[scores["run_id"] == run["run_id"]]
        assert run["flagged_readings"] == int((mine["flagged"] == "Y").sum())
        assert run["in_test"] == (mine["in_test"].iloc[0] == "Y")
        assert run["max_fault_probability"] == pytest.approx(mine["fault_probability"].max())
        if run["flagged_readings"]:
            first_flag = mine.loc[mine["flagged"] == "Y", "reading_time"].min()
            assert run["first_flag_time"] == first_flag.isoformat()
        else:
            assert run["first_flag_time"] is None
    mc02 = api_get(client, "api_maintenance_runs", data={"machine": "mc02"}).json()["runs"]
    assert mc02 and {r["machine_id"] for r in mc02} == {"MC02"}
    assert fake.calls[-1][1][:2] == ("MC02", "MC02")                                      # driver parameters
    both = api_get(client, "api_maintenance_runs", data={"machine": "MC02", "product": "FG00006"}).json()["runs"]
    assert both and {(r["machine_id"], r["product_code"]) for r in both} == {("MC02", "FG00006")}
    assert api_get(client, "api_maintenance_runs", data={"machine": "MC09"}).json() == {"runs": [], "error": None}


@pytest.mark.parametrize("data", [{"machine": "x' OR 1=1 --"}, {"machine": "Lathe 1"}, {"product": "FG 01484"},
                                  {"product": "' OR '1'='1"}])
def test_a_bad_filter_is_a_400_and_reads_nothing(client, user, mysql_copy, data):
    fake = mysql_copy()
    client.force_login(user)
    r = api_get(client, "api_maintenance_runs", data=data)
    assert r.status_code == 400 and r.json()["detail"] and r.json()["runs"] == [] and fake.calls == []


def test_one_run_with_its_readings_and_events(client, user, mysql_copy, result):
    mysql_copy()
    client.force_login(user)
    f = _frames(result[0])
    run_id = f["sim_production_runs"].loc[f["sim_production_runs"]["scenario"] == "tool_wear", "run_id"].iloc[0]
    body = api_get(client, "api_maintenance_run", data={"id": run_id.lower()}).json()
    assert set(body) == {"run", "readings", "events", "error"} and body["error"] is None
    assert set(body["run"]) == RUN_KEYS and body["run"]["run_id"] == run_id
    assert len(body["readings"]) == 48
    reading = body["readings"][0]
    assert set(reading) == {"reading_id", "reading_time", "air_temp_k", "process_temp_k", "rotational_speed_rpm",
                            "torque_nm", "tool_wear_min", "predicted_failure_type", "fault_probability",
                            "actual_failure_type"}
    assert isinstance(reading["reading_id"], int) and isinstance(reading["air_temp_k"], float)
    assert isinstance(reading["rotational_speed_rpm"], int)
    assert [r["reading_time"] for r in body["readings"]] == sorted(r["reading_time"] for r in body["readings"])
    assert {r["actual_failure_type"] for r in body["readings"]} == {"No Failure", "Tool Wear Failure"}
    assert [e["event_type"] for e in body["events"]] == ["Fault flagged", "Tool replacement"]
    assert set(body["events"][0]) == {"event_id", "event_time", "event_type", "outcome"}
    normal = f["sim_production_runs"].loc[f["sim_production_runs"]["scenario"] == "normal", "run_id"].iloc[0]
    assert api_get(client, "api_maintenance_run", data={"id": normal}).json()["events"] == []


@pytest.mark.parametrize("value, status", [("", 400), ("R1", 400), ("R0001; DROP", 400), ("MC01", 400),
                                           ("R9999", 404)])
def test_a_bad_or_unknown_run_id(client, user, mysql_copy, value, status):
    mysql_copy()
    client.force_login(user)
    r = api_get(client, "api_maintenance_run", data={"id": value})
    assert r.status_code == status and r.json()["detail"]


# ---------- the AI: the maintenance questions see the maintenance tables ----------

@pytest.mark.parametrize("question", [
    "Which machines showed tool wear in October?", "What was machine MC02 producing when it flagged a fault?",
    "How accurate is the predictive maintenance model?", "any heat dissipation problems?", "machine breakdowns"])
def test_a_machine_question_shows_the_maintenance_tables(question):
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    chosen = agent.tables_for_question(question, [], ALLOWED)
    assert chosen is not None and set(agent.MAINTENANCE_TABLES) <= chosen
    assert "ml_sales_forecast" not in chosen                     # "predictive maintenance" is no sales forecast


@pytest.mark.parametrize("question", [
    "how does the machine learning forecast work?", "top customers last month", "what is our stock value now?",
    "which products did we produce most in Oct 2026?"])
def test_other_questions_do_not_show_them(question):
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    assert not set(agent.MAINTENANCE_TABLES) & (agent.tables_for_question(question, [], ALLOWED) or set())


def test_the_backup_ml_schema_names_the_sim_tables_only_when_picked(monkeypatch):
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    monkeypatch.setattr(warehouse, "schema_text", lambda: "\n".join(f"{t}: {t}_key, a" for t in sorted(ALLOWED)))
    sales = agent.backup_ml_schema("what will our sales be next month", [])
    assert "sim_" not in sales and "ml_maintenance_scores" in sales                 # named, never shown
    machines = agent.backup_ml_schema("which machines showed a fault", [])
    assert "sim_production_runs: sim_production_runs_key" in machines


def test_the_answer_of_a_maintenance_query_says_simulated():
    from portal.rag import agent
    result = agent.AskResult(text="q")
    result.sql = "SELECT machine_id FROM ml_maintenance_scores WHERE flagged = 'Y'"
    result.columns, result.rows = ["machine_id"], [["MC02"]]
    assert "Simulated data: " + agent.SIMULATED_NOTE in " ".join(map(str, agent.explain_values(result, 10).values()))
    result.sql = "SELECT 1 FROM fact_invoice_lines"
    assert "Simulated data" not in " ".join(map(str, agent.explain_values(result, 10).values()))
    assert agent.ml_question_topic("ML_QUESTION: maintenance") == "maintenance"
