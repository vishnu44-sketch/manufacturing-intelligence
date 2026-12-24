"""Machine Health (15-Dec): the never-taught 'Bearing Fault', the Isolation Forest, the alarms and the technicians'
reviews of ml/maintenance.py - on SIMULATED data (the same test inputs as test_maintenance.py).

- the added runs: R0088 ... after the 87 original runs, which stay exactly the same (also the base Random Forest
  row); a bearing reading breaks none of the 4 fault rules; half review pool (earlier), half held out
- the base Random Forest calls the held-out bearing readings 'No Failure'; the Isolation Forest flags most of them
- alarm levels (thresholds up = fewer unusual readings), an alarm = 3 unusual readings in a row in one run, the
  input furthest from normal, the combined status
- reviews: confirmed causes (8+ readings) -> a second model 'Random Forest + reviews' that names the bearing fault;
  false alarms -> more normal data, fewer flags; held-out runs are never learned from

No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_maintenance_anomaly.py
"""
import numpy as np
import pandas as pd
import pytest

from ml import maintenance
from portal.tests.test_maintenance import RUN_AT, _inputs

ORIGINAL_RUNS = 87


def _run(reviews=None, inputs=None):
    inputs = {**(inputs or _inputs()), "maintenance_reviews": reviews or []}
    results, metric, summary = maintenance.run(inputs, None, RUN_AT, lambda f, n: None)
    return {t.name: rows for t, rows in results.items()}, metric, summary


@pytest.fixture(scope="module")
def base():
    return _run()


@pytest.fixture(scope="module")
def sim():
    return maintenance.simulate(maintenance.production_days(_inputs())[1])


def _frame(tables, name):
    return pd.DataFrame(tables[name])


def _pool_bearing_alarms(tables):
    runs = _frame(tables, "sim_production_runs")
    alarms = _frame(tables, "ml_maintenance_alarms").merge(runs[["run_id", "scenario"]], on="run_id")
    return alarms[(alarms["scenario"] == "bearing") & (alarms["in_test"] == "N")
                  & (alarms["status"] == "Unknown problem")]


def _confirm(alarms, cause="Bearing wear"):
    return [{"run_id": a.run_id, "first_reading_id": int(a.first_reading_id), "last_reading_id": int(a.last_reading_id),
             "verdict": "confirmed", "cause": cause} for a in alarms.itertuples()]


@pytest.fixture(scope="module")
def reviewed(base):
    reviews = _confirm(_pool_bearing_alarms(base[0]))
    return reviews, _run(reviews)


# ---------- the added runs ----------

def test_the_original_runs_are_the_same_with_or_without_the_added_runs(sim, monkeypatch):
    runs, readings, events = sim["runs"], sim["readings"], sim["events"]
    original = runs[runs["batch"] == "original"]
    assert len(original) == ORIGINAL_RUNS and original["run_id"].tolist() == [f"R{i:04d}" for i in range(1, 88)]
    added = runs[runs["batch"].isin(["review_pool", "held_out"])]
    assert added["run_id"].tolist() == [f"R{i:04d}" for i in range(88, 88 + len(added))]
    assert added["scenario"].value_counts().to_dict() == {"bearing": 10, "normal": 4}
    monkeypatch.setattr(maintenance, "EXTRA_RUNS", ())
    monkeypatch.setattr(maintenance, "_plan_fill_runs", lambda days, runs, busy, rng: runs.iloc[0:0])   # 24-Dec
    alone = maintenance.simulate(maintenance.production_days(_inputs())[1])
    assert len(alone["runs"]) == ORIGINAL_RUNS
    pd.testing.assert_frame_equal(alone["runs"], original.reset_index(drop=True))
    pd.testing.assert_frame_equal(alone["readings"], readings.iloc[:len(alone["readings"])].reset_index(drop=True))
    pd.testing.assert_frame_equal(alone["events"], events.iloc[:len(alone["events"])].reset_index(drop=True))


def test_the_base_random_forest_row_does_not_change(base, monkeypatch):
    (row,) = base[0]["ml_maintenance_models"]
    assert row["learned_causes"] is None and row["unknown_named_pct"] is None
    monkeypatch.setattr(maintenance, "EXTRA_RUNS", ())
    tables, metric, _ = _run()
    alone = tables["ml_maintenance_models"][0]
    assert alone == row and metric == base[1]
    assert row["train_runs"] + row["test_runs"] == ORIGINAL_RUNS


def test_the_added_runs_are_on_free_slots_of_the_run_days(sim):
    runs = sim["runs"]
    days = maintenance.production_days(_inputs())[1]
    pairs = set(zip(days["product_code"], days["day"]))
    added = runs[runs["batch"].isin(["review_pool", "held_out"])]
    assert set(zip(added["product_code"], added["run_start"].dt.date)) <= pairs
    assert not runs.duplicated(["machine_id", "run_start"]).any()
    assert set(added.loc[added["scenario"] == "bearing", "machine_id"]) == {"MC01", "MC02", "MC03", "MC04"}
    assert set(added.loc[added["scenario"] == "bearing", "product_code"]) == set(maintenance.PRODUCT_CODES)


def test_half_review_pool_half_held_out_and_the_pool_is_earlier(sim):
    runs = sim["runs"]
    for scenario, count in maintenance.EXTRA_RUNS:
        mine = runs[runs["batch"].isin(["review_pool", "held_out"]) & (runs["scenario"] == scenario)].sort_values("run_start")
        assert mine["batch"].tolist() == ["review_pool"] * (count // 2) + ["held_out"] * (count - count // 2)
    held = maintenance.held_out_runs(runs)
    original = runs[runs["batch"] == "original"]
    assert held == maintenance.split_runs(original) | set(runs.loc[runs["batch"] == "held_out", "run_id"])
    assert not held & set(runs.loc[runs["batch"] == "review_pool", "run_id"])


def test_a_bearing_reading_breaks_none_of_the_4_rules(sim):
    readings, runs = sim["readings"], sim["runs"]
    bearing = readings["failure_type"] == maintenance.BEARING
    assert set(readings.loc[bearing, "run_id"]) == set(runs.loc[runs["scenario"] == "bearing", "run_id"])
    for broken in maintenance.rule_flags(readings).values():
        assert not broken[bearing.to_numpy()].any()
    b = readings[bearing]
    gap = b["process_temp_k"] - b["air_temp_k"]
    power = maintenance.power_w(b["torque_nm"], b["rotational_speed_rpm"])
    assert gap.between(11.8, 15.9).all() and gap.mean() > 12.5           # hot spindle: the gap rises (heat = under 8.6)
    assert ((power >= 3650) & (power <= 8850)).all()
    assert (maintenance.strain(b["tool_wear_min"], b["torque_nm"]) <= 10450).all() and (b["tool_wear_min"] < 195).all()
    per_run = b.groupby("run_id").size()
    assert per_run.between(5, 8).all()
    events = sim["events"][sim["events"]["run_id"].isin(per_run.index)]
    assert (events.groupby("run_id")["event_type"].apply(list) == pd.Series(
        [["Fault flagged", "Bearing service"]] * len(per_run), index=per_run.index)).all()
    assert maintenance.verify(sim, set(maintenance.PRODUCT_CODES), maintenance.production_days(_inputs())[1]) == []


def test_verify_finds_a_bearing_reading_too_close_to_a_rule_and_changed_runs(sim):
    broken = {k: v.copy() for k, v in sim.items()}
    readings = broken["readings"]
    first = readings.index[readings["failure_type"] == maintenance.BEARING][0]
    readings.loc[first, ["torque_nm", "rotational_speed_rpm"]] = [55.0, 1580]                   # 9.1 kW
    days = maintenance.production_days(_inputs())[1]
    problems = maintenance.verify(broken, set(maintenance.PRODUCT_CODES), days)
    assert f"a '{maintenance.BEARING}' reading comes too close to one of the 4 fault rules" in problems
    assert "a reading breaks the 'Power Failure' rule without that label" in problems
    fewer = maintenance.verify(sim, set(maintenance.PRODUCT_CODES), days.iloc[1:])
    assert "the original runs changed: not one run per product and run day" in fewer


# ---------- the Random Forest and the Isolation Forest ----------

def test_the_random_forest_calls_the_held_out_bearing_readings_normal(base):
    scores = _frame(base[0], "ml_maintenance_scores")
    held = scores[(scores["actual_failure_type"] == maintenance.BEARING) & (scores["in_test"] == "Y")]
    assert len(held) >= 25
    assert (held["predicted_failure_type"] == maintenance.NORMAL).mean() >= 0.8
    assert "readings called 'No Failure'" in base[2][3]


def test_the_isolation_forest_flags_most_held_out_bearing_readings(base):
    levels = _frame(base[0], "ml_maintenance_alarm_levels")
    (chosen,) = levels[levels["chosen"] == "Y"].to_dict("records")
    assert chosen["level"] == "Balanced" and chosen["percentile"] == 99.0
    assert chosen["unknown_readings_unusual"] / chosen["unknown_readings"] >= 0.5
    assert chosen["unknown_runs_alarmed"] >= 3 and chosen["unknown_runs"] == 5
    assert chosen["normal_runs_alarmed"] <= 2 and chosen["false_alarm_pct"] < 10
    assert chosen["unusual_caught_pct"] == pytest.approx(
        round(100 * chosen["fault_readings_unusual"] / chosen["fault_readings"], 2))     # the 4 known faults only
    assert "Isolation Forest" in base[2][4] and "false alarm" in base[2][4]


def test_the_isolation_forest_learns_only_normal_training_readings(sim, monkeypatch):
    seen = {}
    real = maintenance.train_isolation

    def spy(inputs):
        seen["inputs"] = inputs
        return real(inputs)

    monkeypatch.setattr(maintenance, "train_isolation", spy)
    tables, _, _ = _run()
    runs, readings = sim["runs"], sim["readings"]
    original = runs[runs["batch"] == "original"]
    train_ids = set(original["run_id"]) - maintenance.split_runs(original)
    normal = readings[readings["run_id"].isin(train_ids) & (readings["failure_type"] == maintenance.NORMAL)]
    assert np.array_equal(seen["inputs"], maintenance.model_inputs(normal))
    assert tables["ml_maintenance_alarm_levels"][0]["trained_on_readings"] == len(normal)


def test_higher_levels_flag_fewer_readings(base):
    levels = _frame(base[0], "ml_maintenance_alarm_levels")
    assert levels["level"].tolist() == [name for name, _ in maintenance.ALARM_LEVELS]
    assert levels["percentile"].is_monotonic_increasing and levels["threshold"].is_monotonic_increasing
    for column in ("fault_readings_unusual", "unknown_readings_unusual", "normal_readings_unusual",
                   "fault_runs_alarmed", "unknown_runs_alarmed", "normal_runs_alarmed"):
        assert levels[column].is_monotonic_decreasing, column
    assert (levels["chosen"] == "Y").sum() == 1 and (levels["repeat_needed"] == 3).all()


def test_an_alarm_is_3_unusual_readings_in_a_row_in_one_run():
    runs = ["A"] * 6 + ["B"] * 6
    unusual = np.array([1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 0, 1], dtype=bool)   # A: 2, then 3 / B: A's tail + 3 more
    assert maintenance.alarm_spans(runs, unusual) == [(3, 5), (6, 9)]
    assert maintenance.alarm_spans(runs, unusual, repeat=4) == [(6, 9)]
    assert maintenance.alarm_spans(["A"] * 2, np.array([True, True])) == []


def test_the_alarm_rows_match_the_scored_readings(base):
    scores = _frame(base[0], "ml_maintenance_anomaly_scores")
    alarms = _frame(base[0], "ml_maintenance_alarms")
    assert len(scores) == len(base[0]["sim_machine_readings"]) and (scores["model"] == "Isolation Forest").all()
    in_alarm = set()
    for a in alarms.itertuples():
        assert a.alarm_id == f"A-{a.run_id}-{a.first_reading_id}" and a.readings >= 3
        mine = scores[(scores["reading_id"] >= a.first_reading_id) & (scores["reading_id"] <= a.last_reading_id)]
        assert len(mine) == a.readings and (mine["run_id"] == a.run_id).all() and (mine["unusual"] == "Y").all()
        assert a.max_anomaly_score == pytest.approx(mine["anomaly_score"].max())
        assert a.status == ("Known fault" if a.named_fault != maintenance.NORMAL else "Unknown problem")
        in_alarm |= set(mine["reading_id"])
    assert in_alarm == set(scores.loc[scores["alarm"] == "Y", "reading_id"])
    bearing = alarms[alarms["actual_failure_type"] == maintenance.BEARING]
    assert len(bearing) >= 5 and (bearing["status"] == "Unknown problem").all()


def test_the_combined_status(base):
    scores = _frame(base[0], "ml_maintenance_anomaly_scores")
    rf = _frame(base[0], "ml_maintenance_scores")
    assert (scores["named_fault"] == rf["predicted_failure_type"]).all()           # no reviews: the base model's names
    known = scores["named_fault"] != maintenance.NORMAL
    assert ((scores["status"] == "Known fault") == known).all()
    assert ((scores["status"] == "Unknown problem") == (~known & (scores["unusual"] == "Y"))).all()
    assert ((scores["status"] == "Normal") == (~known & (scores["unusual"] == "N"))).all()


def test_the_input_furthest_from_normal_on_a_bearing_reading_is_the_temperature_gap_or_torque(base):
    scores = _frame(base[0], "ml_maintenance_anomaly_scores")
    rf = _frame(base[0], "ml_maintenance_scores")
    bearing = scores[rf["actual_failure_type"] == maintenance.BEARING]
    assert bearing["top_input"].isin(["temp_gap_k", "torque_nm"]).all()
    gap = bearing[bearing["top_input"] == "temp_gap_k"]
    assert (gap["top_input_label"] == "Temperature gap").all() and (gap["deviation_pct"] > 15).all()
    assert gap["normal_value"].between(9.2, 10.8).all()
    expected = ((gap["top_input_value"] - gap["normal_value"]) / gap["normal_value"] * 100).round(1)
    assert np.allclose(gap["deviation_pct"], expected, atol=0.11)


def test_top_inputs_by_hand():
    inputs = np.array([[10.0, 100.0], [14.0, 100.0], [10.0, 50.0]])
    median, spread = np.array([10.0, 100.0]), np.array([1.0, 20.0])
    top, value, normal, deviation = maintenance.top_inputs(inputs, median, spread)
    assert top.tolist() == [0, 0, 1] and value.tolist() == [10.0, 14.0, 50.0]
    assert deviation.tolist() == [0.0, 40.0, -50.0] and normal.tolist() == [10.0, 10.0, 100.0]


def test_every_new_table_has_its_columns(base):
    for table in maintenance.ANOMALY_TABLES:
        rows = base[0][table.name]
        assert rows and set(rows[0]) == set(table.column_names), table.name
        assert table.name.startswith("ml_maintenance_") and "SIMULATED" in table.comment
        assert all(comment for _, _, comment in table.columns)


# ---------- the technicians' reviews ----------

def test_without_reviews_there_is_no_second_model(base):
    assert [r["model"] for r in base[0]["ml_maintenance_models"]] == ["Random Forest"]
    assert "no technician reviews yet" in base[2][-1]


def test_confirmed_reviews_teach_the_second_model_bearing_wear(base, reviewed):
    reviews, (tables, metric, summary) = reviewed
    assert len(reviews) >= 3
    rows = tables["ml_maintenance_models"]
    assert [r["model"] for r in rows] == ["Random Forest", "Random Forest + reviews"]
    assert rows[0] == base[0]["ml_maintenance_models"][0] and metric == base[1]          # the base row stays
    second = rows[1]
    assert second["chosen"] == "N" and second["learned_causes"] == "Bearing wear"
    assert second["unknown_named_pct"] > 50 and second["false_flag_pct"] < 5
    assert second["test_runs"] == len(maintenance.held_out_runs(
        maintenance.simulate(maintenance.production_days(_inputs())[1])["runs"]))
    scores = _frame(tables, "ml_maintenance_anomaly_scores")
    rf = _frame(tables, "ml_maintenance_scores")
    held = (rf["actual_failure_type"] == maintenance.BEARING) & (rf["in_test"] == "Y")
    assert (scores.loc[held, "named_fault"] == "Bearing wear").mean() > 0.5
    assert (scores.loc[scores["named_fault"] == "Bearing wear", "status"] == "Known fault").all()
    assert (rf["predicted_failure_type"] == _frame(base[0], "ml_maintenance_scores")["predicted_failure_type"]).all()
    assert "learned Bearing wear" in summary[-1]


def test_a_cause_needs_8_readings_and_held_out_runs_are_never_learned(base):
    alarms = _frame(base[0], "ml_maintenance_alarms")
    pool = _pool_bearing_alarms(base[0]).iloc[0]
    few = [{"run_id": pool.run_id, "first_reading_id": int(pool.first_reading_id),
            "last_reading_id": int(pool.first_reading_id) + 6, "verdict": "confirmed", "cause": "Seven readings"}]
    held = alarms[(alarms["actual_failure_type"] == maintenance.BEARING) & (alarms["in_test"] == "Y")]
    tables, _, summary = _run(few + _confirm(held, cause="Held out"))
    assert [r["model"] for r in tables["ml_maintenance_models"]] == ["Random Forest"]
    assert "no cause with 8+ readings yet" in summary[-1]
    labels, _ = maintenance.review_labels(pd.DataFrame(base[0]["sim_machine_readings"]), few,
                                          np.ones(len(base[0]["sim_machine_readings"]), dtype=bool))
    assert (labels == "Seven readings").sum() == 7 and maintenance.learned_causes(labels) == []


def test_false_alarm_reviews_flag_fewer_of_those_readings(base):
    scores = _frame(base[0], "ml_maintenance_anomaly_scores")
    pool = _pool_bearing_alarms(base[0])
    reviews = [{**r, "verdict": "false_alarm", "cause": ""} for r in _confirm(pool)]
    tables, _, summary = _run(reviews)
    after = _frame(tables, "ml_maintenance_anomaly_scores")
    reviewed = np.zeros(len(scores), dtype=bool)
    for a in pool.itertuples():
        reviewed |= ((scores["reading_id"] >= a.first_reading_id) & (scores["reading_id"] <= a.last_reading_id)).to_numpy()
    assert (scores.loc[reviewed, "unusual"] == "Y").all()
    assert (after.loc[reviewed, "unusual"] == "Y").sum() <= 0.6 * reviewed.sum()        # at least 40 % fewer
    levels_before, levels_after = base[0]["ml_maintenance_alarm_levels"], tables["ml_maintenance_alarm_levels"]
    assert levels_after[0]["trained_on_readings"] == levels_before[0]["trained_on_readings"] + int(reviewed.sum())
    assert [r["model"] for r in tables["ml_maintenance_models"]] == ["Random Forest"]
    assert f"{int(reviewed.sum())} false-alarm readings" in summary[-1]


def test_the_same_reviews_give_the_same_result(reviewed):
    reviews, first = reviewed
    assert _run(reviews) == first
