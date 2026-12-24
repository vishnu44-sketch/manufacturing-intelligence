"""Predictive Maintenance (09-Dec): the SIMULATED machine data and model of ml/maintenance.py, and the read-only API
of the Machine Health page (portal/maintenance.py, maintenance_api.py).

- the simulation: the same data every time (fixed seed), only real product codes (a code missing in dim_products is
  left out, never invented), runs on the products' production days (fallback days without them), every reading
  inside its run, the events after the fault (the service before the next reading), every scenario on every product
  and machine, readings in the AI4I value ranges, verify() finds a broken dataset
- 10-Dec: 4 fault types - every labelled Power Failure reading is outside 3,500-9,000 W, every Overstrain Failure
  reading above 11,000 minNm, every Heat Dissipation Failure reading under 8.6 K at under 1,380 rpm, and no reading of
  another condition breaks those rules (with a margin); about 40 % normal and 15 % of each fault
- the model: whole runs held out (every scenario among them, never in training), the 5 readings and (10-Dec) the
  temperature gap, power and strain computed from that same reading only (right for a known reading, no other reading
  changes them), the result per fault type (caught / missed / recall %, normal readings flagged, accuracy) and the tables' shape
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
PRODUCT_IDS = {"FG01116": 1146, "FG01656": 1686, "FG00006": 6}   # 22-Dec: ml/maintenance.py PRODUCT_CODES


def _inputs(days_per_product=29, missing=()):
    """dim_products with the 3 demo products (and others), and Production receipts on days_per_product days each."""
    products = pd.DataFrame({
        "product_id": [1146, 1686, 6, 99],
        "product_code": ["FG01116", "FG01656", "FG00006", "FG09999"],
        "product_description": ["Procon Pump PR-317-3A 7.5kW (415V 50Hz)", "Trochoid pump GX-280-1B 7.5kW (415V 50Hz)",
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
    assert dict(zip(runs["product_code"], runs["product_description"]))["FG01116"] == "Procon Pump PR-317-3A 7.5kW (415V 50Hz)"
    products, days, _ = maintenance.production_days(_inputs(missing=("FG01656",)))   # not in dim_products: left out
    assert products["product_code"].tolist() == ["FG01116", "FG00006"]
    assert set(maintenance.simulate(days)["runs"]["product_code"]) == {"FG01116", "FG00006"}
    tables, metric, summary, _ = _run(_inputs(missing=maintenance.PRODUCT_CODES))
    assert all(rows == [] for rows in tables.values()) and metric[1] is None and "nothing simulated" in summary[0]


def test_runs_are_on_the_production_days_with_a_reading_every_10_minutes(result):
    f = _frames(result[0])
    runs, readings = f["sim_production_runs"], f["sim_machine_readings"]
    inputs = _inputs()
    days = {(code, d) for code, pid in PRODUCT_IDS.items()
            for d in inputs["fg_production"].loc[inputs["fg_production"]["product_id"] == pid, "posting_date"]}
    original = runs.iloc[:87]                    # 15-Dec: the 87 original runs, then the added runs R0088 ...
    assert {(r.product_code, r.run_start.date()) for r in original.itertuples()} == days  # one run per product and day
    assert len(original) == len(days) == 87 and original["run_id"].tolist() == [f"R{i:04d}" for i in range(1, 88)]
    assert original["run_start"].is_monotonic_increasing                                # in time order
    assert runs["run_id"].tolist()[87:] == [f"R{i:04d}" for i in range(88, len(runs) + 1)]
    assert {(r.product_code, r.run_start.date()) for r in runs.iloc[87:101].itertuples()} <= days
    assert len(runs) > 101                       # 24-Dec: then the runs that fill the 14-day blocks (their own tests below)
    assert (runs["run_end"] - runs["run_start"] == pd.Timedelta(hours=8)).all()
    assert set(runs.iloc[:101]["run_start"].dt.hour) <= {6, 14} and (runs["simulated"] == "Y").all()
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
    service = {"tool_wear": "Tool replacement", "heat_dissipation": "Cooling service", "power": "Drive service",
               "overstrain": "Feed reduction", "bearing": "Bearing service"}
    for run in runs[runs["scenario"] != "normal"].itertuples():
        mine = readings[readings["run_id"] == run.run_id]
        faults = mine[mine["target"] == 1]
        longest = 8 if run.scenario == "bearing" else 7                                # 15-Dec: bearing 5 - 8
        assert set(faults["failure_type"]) == {maintenance.ALL_FAILURE_OF[run.scenario]}
        assert 4 <= len(faults) <= longest
        flagged, fixed = events[events["run_id"] == run.run_id].sort_values("event_time")["event_type"].tolist(), None
        assert flagged == ["Fault flagged", service[run.scenario]]
        fixed = events[(events["run_id"] == run.run_id) & (events["event_type"] == service[run.scenario])].iloc[0]
        alarm = events[(events["run_id"] == run.run_id) & (events["event_type"] == "Fault flagged")].iloc[0]
        after = mine[mine["reading_time"] > faults["reading_time"].max()]
        assert alarm["event_time"] >= faults["reading_time"].min()
        assert faults["reading_time"].max() < fixed["event_time"] < after["reading_time"].min()
        assert (after["target"] == 0).all() and len(after) >= 3                # back to normal after the service
        if run.scenario in ("tool_wear", "overstrain"):
            assert after["tool_wear_min"].iloc[0] <= 5                         # a new tool
        assert alarm["outcome"].startswith("Operator alarm: ")
    alarms = events.merge(runs[["run_id", "scenario"]], on="run_id")
    alarms = alarms[alarms["event_type"] == "Fault flagged"].groupby("scenario")["outcome"].apply(" | ".join)
    assert "over the 200 min limit" in alarms["tool_wear"] and "heat is not carried away" in alarms["heat_dissipation"]
    assert "over the 9 kW limit" in alarms["power"] and "under the 3.5 kW minimum" in alarms["power"]   # both ways
    assert "over the 11,000 minNm limit" in alarms["overstrain"] and "no limit broken" in alarms["bearing"]
    days = maintenance.production_days(_inputs())[1]
    assert maintenance.verify(maintenance.simulate(days), set(maintenance.PRODUCT_CODES), days) == []


def test_the_fault_patterns_and_the_value_ranges(result):
    everything = _frames(result[0])["sim_machine_readings"]
    readings = everything[everything["reading_id"] <= 87 * 48]          # the original runs (15-Dec: + added runs)
    gap = readings["process_temp_k"] - readings["air_temp_k"]
    heat = readings["failure_type"] == maintenance.HEAT
    wear = readings["failure_type"] == maintenance.TOOL_WEAR
    normal = readings["failure_type"] == maintenance.NORMAL
    assert (gap[heat] < 8.65).all() and (readings.loc[heat, "rotational_speed_rpm"] < 1380).all()
    assert (readings.loc[wear, "tool_wear_min"] >= 195).all() and (readings.loc[wear, "tool_wear_min"] <= 253).all()
    assert (readings.loc[normal, "tool_wear_min"] <= 212).all() and (gap[normal] > 8.5).all()
    assert readings["air_temp_k"].between(295, 305).all() and readings["process_temp_k"].between(304, 316).all()
    assert readings["rotational_speed_rpm"].between(1150, 2900).all() and readings["torque_nm"].between(4, 77).all()
    assert set(readings["failure_type"]) == {maintenance.NORMAL, maintenance.TOOL_WEAR, maintenance.HEAT,
                                             maintenance.POWER, maintenance.OVERSTRAIN}
    assert ((readings["target"] == 1) == ~normal).all()
    added = everything[everything["reading_id"].between(87 * 48 + 1, 101 * 48)]              # 15-Dec: + the never-taught bearing fault
    assert set(added["failure_type"]) == {maintenance.NORMAL, maintenance.BEARING}
    assert added["process_temp_k"].between(304, 319).all() and added["air_temp_k"].between(295, 305).all()


def _power_and_strain(readings):
    """The AI4I measures by hand: power W = Nm x rpm x 2 pi / 60, strain minNm = tool wear min x Nm."""
    power = readings["torque_nm"] * readings["rotational_speed_rpm"] * 2 * np.pi / 60
    return power, readings["tool_wear_min"] * readings["torque_nm"]


def test_the_power_and_overstrain_rules_hold_for_the_labels(result):
    readings = _frames(result[0])["sim_machine_readings"]
    power, strain = _power_and_strain(readings)
    gap = (readings["process_temp_k"] - readings["air_temp_k"]).round(1)
    kind = readings["failure_type"]
    is_power, is_strain, is_heat = kind == maintenance.POWER, kind == maintenance.OVERSTRAIN, kind == maintenance.HEAT
    assert is_power.sum() > 0 and is_strain.sum() > 0
    # a labelled Power Failure is really outside 3,500 - 9,000 W - too much (overload) and too little both happen
    assert ((power[is_power] < 3500) | (power[is_power] > 9000)).all()
    assert (power[is_power] > 9000).any() and (power[is_power] < 3500).any()
    # a labelled Overstrain Failure is really above the one limit of 11,000 minNm
    assert maintenance.OVERSTRAIN_LIMIT == 11000 and (strain[is_strain] > 11000).all()
    # no reading of another condition breaks those rules - with a margin, so the model is not taught a coin toss
    assert power[~is_power].between(3600, 8900).all()
    assert (strain[~is_strain] <= 10500).all()
    assert not ((gap[~is_heat] < 8.6) & (readings.loc[~is_heat, "rotational_speed_rpm"] < 1380)).any()
    assert (gap[is_heat] < 8.6).all()
    # the module's own helpers say the same
    flags = maintenance.rule_flags(readings)
    for failure, mask in ((maintenance.POWER, is_power), (maintenance.OVERSTRAIN, is_strain),
                          (maintenance.HEAT, is_heat)):
        assert np.array_equal(flags[failure], mask.to_numpy()), failure
    assert maintenance.power_w([50.0], [1910])[0] == pytest.approx(10000, abs=5)
    # an overstrain comes with a worn tool and a slow, loaded spindle (not a tool wear failure, not a power failure)
    assert readings.loc[is_strain, "tool_wear_min"].between(170, 196).all()
    assert (readings.loc[is_strain, "rotational_speed_rpm"] < 1300).all()
    assert (strain[kind == maintenance.TOOL_WEAR] <= 10500).all()


def test_neither_the_product_nor_the_machine_tells_the_scenario(result):
    runs = _frames(result[0])["sim_production_runs"].iloc[:87]         # the original runs (not the 15-Dec ones)
    for key in ("product_code", "machine_id"):
        counts = pd.crosstab(runs[key], runs["scenario"])
        assert set(counts.columns) == set(maintenance.SCENARIOS)
        assert (counts >= 2).all().all(), key
    shares = runs["scenario"].value_counts(normalize=True)
    assert 0.37 <= shares["normal"] <= 0.43
    for scenario in ("tool_wear", "heat_dissipation", "power", "overstrain"):
        assert 0.13 <= shares[scenario] <= 0.17, scenario


def test_verify_finds_a_broken_dataset():
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])
    broken = {k: v.copy() for k, v in sim.items()}
    broken["readings"].loc[0, "reading_time"] = broken["runs"].loc[0, "run_end"]       # outside its run
    broken["readings"].loc[1, "target"] = 1                                           # label disagrees
    runs = broken["runs"].set_index("run_id")
    broken["events"].loc[0, "event_time"] = runs.loc[broken["events"].loc[0, "run_id"], "run_start"]  # before the fault
    readings = broken["readings"]
    normal = readings.index[readings["failure_type"] == maintenance.NORMAL][5]
    readings.loc[normal, ["torque_nm", "rotational_speed_rpm"]] = [60.0, 2000]                  # 12.6 kW, no label
    strained = readings.index[readings["failure_type"] == maintenance.OVERSTRAIN][0]
    readings.loc[strained, "torque_nm"] = 20.0                                                  # under the limit
    problems = maintenance.verify(broken, set(maintenance.PRODUCT_CODES))
    assert "a reading is outside its run" in problems and "target and failure_type disagree" in problems
    assert any("comes before the fault" in p for p in problems)
    assert "a reading breaks the 'Power Failure' rule without that label" in problems
    assert "a 'Overstrain Failure' reading does not break its rule" in problems
    assert maintenance.verify(sim, {"FG01116"}) == ["a run has a product code that is not in dim_products"]


# ---------- 24-Dec: the runs that fill the 14-day blocks ----------

@pytest.fixture(scope="module")
def filled():
    """(days, busy, sim): MC01 with a production order on every day shift, and all day long in block 20."""
    days = maintenance.production_days(_inputs())[1]
    busy = [{"machine_id": "MC01", "busy_from": d + pd.Timedelta(hours=6), "busy_to": d + pd.Timedelta(hours=22)}
            for d in pd.date_range("2024-04-01", "2026-10-31")]
    start = maintenance.BLOCK_START + pd.Timedelta(days=20 * 14)
    busy.append({"machine_id": "MC01", "busy_from": start, "busy_to": start + pd.Timedelta(days=14)})
    runs = maintenance.simulate(days)["runs"]                    # production never overlaps a run already there
    mine = runs[(runs["machine_id"] == "MC01") & (runs["batch"] != "filled")]
    busy = pd.DataFrame([b for b in busy if not ((mine["run_start"] < b["busy_to"]) & (mine["run_end"] > b["busy_from"])).any()])
    return days, busy, maintenance.simulate(days, busy)


def test_the_14_day_blocks():
    assert maintenance.BLOCK_START.weekday() == 0
    assert [maintenance.block_of(t) for t in ("2024-04-01 00:00", "2024-04-14 23:50", "2024-04-15 00:00")] == [0, 0, 1]
    assert maintenance.block_of("2026-10-25 23:59") == 66 and maintenance.block_of("2026-10-26") == 67


def test_every_complete_block_of_every_machine_has_a_run():
    days = maintenance.production_days(_inputs())[1]
    sim = maintenance.simulate(days)
    runs = sim["runs"]
    before, fill = runs[runs["batch"] != "filled"], runs[runs["batch"] == "filled"]
    assert maintenance.empty_blocks(runs) == [] and maintenance.verify(sim, set(maintenance.PRODUCT_CODES), days) == []
    counts = runs.assign(block=runs["run_start"].map(maintenance.block_of)).groupby(["machine_id", "block"]).size()
    blocks = maintenance.fill_blocks(before)
    last = maintenance.block_of(before["run_start"].max())
    for machine, wanted in blocks.items():
        assert wanted[0] == maintenance.block_of(before.loc[before["machine_id"] == machine, "run_start"].min())
        assert last - 1 <= wanted[-1] <= last                       # up to the last complete block
        mine = counts.loc[machine]
        assert set(wanted) <= set(mine.index) and mine.loc[list(wanted)].isin([1, 2]).mean() > 0.95
        assert 1.2 < mine.loc[list(wanted)].mean() < 1.8            # usually 1 or 2
    # the newer machine stays the newer one, nothing after the data's last run, no Sunday, day shifts when free
    assert (before.groupby("machine_id")["run_start"].min() == runs.groupby("machine_id")["run_start"].min()).all()
    assert fill["run_end"].max() <= before["run_end"].max()
    assert (fill["run_start"].dt.weekday < 6).all() and set(fill["run_start"].dt.hour) <= {6, 14}
    assert set(fill["product_code"]) == set(maintenance.PRODUCT_CODES)


def test_the_filled_runs_keep_every_earlier_run_reading_and_event(filled, monkeypatch):
    days, busy, sim = filled
    monkeypatch.setattr(maintenance, "_plan_fill_runs", lambda days, runs, busy, rng: runs.iloc[0:0])
    alone = maintenance.simulate(days, busy)
    assert set(alone["runs"]["batch"]) == {"original", "review_pool", "held_out"} and len(alone["runs"]) == 101
    for name in ("runs", "readings", "events"):
        assert len(sim[name]) > len(alone[name])
        pd.testing.assert_frame_equal(alone[name], sim[name].iloc[:len(alone[name])].reset_index(drop=True))
    assert maintenance.held_out_runs(sim["runs"]) == maintenance.held_out_runs(alone["runs"])


def test_the_filled_runs_are_the_same_twice(filled):
    days, busy, sim = filled
    again = maintenance.simulate(days, busy)
    for name in sim:
        pd.testing.assert_frame_equal(sim[name], again[name])


def test_a_filled_run_never_overlaps_a_run_or_a_production_order(filled):
    days, busy, sim = filled
    runs = sim["runs"]
    for _, mine in runs.sort_values("run_start").groupby("machine_id"):
        assert (mine["run_start"].iloc[1:].to_numpy() >= mine["run_end"].iloc[:-1].to_numpy()).all()
    fill = runs[(runs["batch"] == "filled") & (runs["machine_id"] == "MC01")]
    for r in fill.itertuples():
        assert not ((busy["busy_from"] < r.run_end) & (busy["busy_to"] > r.run_start)).any()
    assert (fill["run_start"].dt.hour == maintenance.NIGHT_SHIFT).mean() > 0.9   # only the night was free
    assert ("MC01", 20) in maintenance.empty_blocks(runs) or \
        20 in set(runs.loc[(runs["machine_id"] == "MC01") & (runs["batch"] != "filled"), "run_start"].map(maintenance.block_of))
    assert maintenance.verify(sim, set(maintenance.PRODUCT_CODES), days, busy) == []


def test_a_machine_keeps_its_kinds_of_faults(filled):
    runs = filled[2]["runs"]
    fill = runs["batch"] == "filled"
    old = pd.crosstab(runs.loc[~fill, "machine_id"], runs.loc[~fill, "scenario"])
    new = pd.crosstab(runs.loc[fill, "machine_id"], runs.loc[fill, "scenario"])
    assert set(new.columns) == set(old.columns) and (new >= 2).all().all()      # every kind on every machine
    share = new.div(new.sum(axis=1), axis=0)
    assert (share["normal"] < 0.85).all() and (share["normal"] > 0.15).all()


# ---------- 24-Dec: the older machine of a type has more fault runs than the newer one ----------

def test_the_older_machine_is_the_one_with_the_earlier_first_run():
    runs = pd.DataFrame({"machine_id": ["MC01", "MC02", "MC02", "MC03", "MC04"],
                         "run_start": pd.to_datetime(["2024-05-01", "2024-04-01", "2024-09-01", "2024-06-01",
                                                      "2024-06-01"])})
    assert maintenance.machine_ages(runs) == {"MC01": "newer", "MC02": "older", "MC03": "older", "MC04": "newer"}
    assert maintenance.machine_ages(runs[runs["machine_id"] != "MC04"]) == {"MC01": "newer", "MC02": "older"}
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])["runs"]
    before = sim[sim["batch"] != "filled"]
    assert maintenance.machine_ages(sim) == maintenance.machine_ages(before)   # the filled runs change no age
    assert sorted(maintenance.machine_ages(sim).values()) == ["newer", "newer", "older", "older"]


def test_the_older_machine_has_more_fault_runs_all_time_and_in_the_last_year():
    days = maintenance.production_days(_inputs())[1]
    sim = maintenance.simulate(days)
    runs = sim["runs"]
    ages = maintenance.machine_ages(runs)
    last = maintenance.block_of(runs["run_start"].max().normalize() + pd.Timedelta(days=1)) - 1
    year = (last - maintenance.AGE_YEAR_BLOCKS + 1, last)
    for kind in ("CNC lathe", "Vertical machining centre"):
        pair = {ages[m[0]]: m[0] for m in maintenance.MACHINES if m[2] == kind}
        older, newer = pair["older"], pair["newer"]
        assert 0.5 < maintenance.fault_share(runs, older) < 0.75 and 0.25 < maintenance.fault_share(runs, newer) < 0.5
        assert maintenance.fault_share(runs, older) - maintenance.fault_share(runs, newer) > 0.12
        assert maintenance.fault_share(runs, older, year) - maintenance.fault_share(runs, newer, year) > 0.12
        fill = runs[(runs["batch"] == "filled") & (runs["machine_id"] == older)].sort_values("run_start")
        fault = (fill["scenario"] != "normal").to_numpy()
        half = len(fault) // 2
        assert fault[half:].mean() > fault[:half].mean() > 0.4                  # a mild drift up, no jump
    for machine, mine in runs.groupby("machine_id"):                            # every fault kind stays
        assert (mine["scenario"].value_counts().reindex([*maintenance.FAILURE_OF, "bearing"]).fillna(0) >= 4).all()
    assert maintenance.verify(sim, set(maintenance.PRODUCT_CODES), days) == []


def test_verify_finds_an_older_machine_with_fewer_fault_runs():
    days = maintenance.production_days(_inputs())[1]
    sim = maintenance.simulate(days)
    runs = sim["runs"].copy()
    older = next(m for m, age in maintenance.machine_ages(runs).items() if age == "older")
    runs.loc[(runs["machine_id"] == older) & (runs["batch"] == "filled"), "scenario"] = "normal"
    problems = " | ".join(maintenance._verify_filled(runs, None))
    assert f"the older {older} has no higher share of fault runs" in problems
    assert "over all runs" in problems and "in the last year" in problems


def test_age_scenarios_follow_the_share_and_keep_the_dealt_faults():
    import numpy as np
    first, last = pd.Timestamp("2024-04-01"), pd.Timestamp("2026-04-01")
    def planned():
        return [{"run_start": first + pd.Timedelta(days=7 * i, hours=6), "scenario": ("power", "normal")[i % 2]}
                for i in range(100)]
    own = ["normal"] * 5 + ["power", "tool_wear", "bearing", "power"]
    low, high, again = planned(), planned(), planned()
    maintenance._age_scenarios(low, own, (0.2, 0.2), first, last, np.random.default_rng(1))
    maintenance._age_scenarios(high, own, (0.3, 0.9), first, last, np.random.default_rng(1))
    maintenance._age_scenarios(again, own, (0.3, 0.9), first, last, np.random.default_rng(1))
    faults = lambda rows: [r["scenario"] != "normal" for r in rows]              # noqa: E731
    assert 19 <= sum(faults(low)) <= 20 and high == again
    assert 55 <= sum(faults(high)) <= 60 and sum(faults(high)[50:]) > sum(faults(high)[:50]) + 8
    assert {r["scenario"] for r in high} == {"normal", "power", "tool_wear", "bearing"}
    kept = [r for r, before in zip(high, planned()) if before["scenario"] == "power" and r["scenario"] != "normal"]
    assert kept and all(r["scenario"] == "power" for r in kept)                 # a dealt fault keeps its kind
    untouched = planned()
    maintenance._age_scenarios(untouched, ["normal"], (0.5, 0.5), first, last, np.random.default_rng(1))
    assert untouched == planned()                                               # no fault kind of its own: as dealt


def test_verify_finds_a_bad_filled_run(filled):
    days, busy, sim = filled
    codes = set(maintenance.PRODUCT_CODES)
    fill = sim["runs"].index[sim["runs"]["batch"] == "filled"]

    def problems(change):
        broken = {k: v.copy() for k, v in sim.items()}
        change(broken["runs"])
        return " | ".join(maintenance.verify(broken, codes, days, busy))

    def move(runs, start):
        runs.loc[fill[0], ["run_start", "run_end"]] = [start, start + pd.Timedelta(hours=8)]
    assert "on a Sunday" in problems(lambda r: move(r, pd.Timestamp("2025-03-02 06:00")))
    assert "after the data's last run" in problems(lambda r: move(r, pd.Timestamp("2027-01-04 06:00")))
    def onto_an_order(runs):
        runs.loc[fill[0], "machine_id"] = "MC01"
        move(runs, pd.Timestamp("2025-03-05 06:00"))
    assert "MC01 overlaps a production operation" in problems(onto_an_order)
    without = sim["runs"][sim["runs"]["batch"] != "filled"]
    assert any("although it has a free slot" in p for p in maintenance._verify_filled(without, busy))


# ---------- the model ----------

def test_whole_runs_are_held_out_with_every_scenario_and_never_trained_on(monkeypatch):
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])
    runs = sim["runs"][sim["runs"]["batch"] == "original"]          # 15-Dec: the base model sees the original runs only
    readings = sim["readings"][sim["readings"]["run_id"].isin(runs["run_id"])]
    test = maintenance.split_runs(runs)
    assert test == maintenance.split_runs(runs)                                         # the same every time
    assert set(runs.loc[runs["run_id"].isin(test), "scenario"]) == set(maintenance.SCENARIOS)
    assert 0.2 <= len(test) / len(runs) <= 0.3
    seen = {}

    class Spy(maintenance.RandomForestClassifier):
        def fit(self, X, y):
            seen["X"], seen["y"] = X, y
            return super().fit(X, y)

    monkeypatch.setattr(maintenance, "RandomForestClassifier", Spy)
    model = maintenance.train(readings, test)
    trained = readings[~readings["run_id"].isin(test)]
    assert len(seen["X"]) == len(trained) and seen["X"].shape[1] == 8          # 5 readings + gap, power, strain
    assert np.array_equal(seen["X"], maintenance.model_inputs(trained))
    assert model.class_weight == "balanced_subsample"
    assert maintenance.FEATURES == ["air_temp_k", "process_temp_k", "rotational_speed_rpm", "torque_nm", "tool_wear_min",
                                    "temp_gap_k", "power_w", "strain_minnm"]


def _reading(**values):
    base = {"run_id": "R0001", "air_temp_k": 300.0, "process_temp_k": 308.4, "rotational_speed_rpm": 1500,
            "torque_nm": 40.0, "tool_wear_min": 200, "failure_type": maintenance.NORMAL}
    return {**base, **values}


def test_the_derived_inputs_are_right_for_a_known_reading():
    (row,) = maintenance.model_inputs(pd.DataFrame([_reading()]))
    got = dict(zip(maintenance.FEATURES, row))
    assert got["temp_gap_k"] == pytest.approx(8.4)                       # 308.4 - 300.0 K
    assert got["power_w"] == pytest.approx(40.0 * 1500 * 2 * np.pi / 60)  # 6,283.19 W
    assert got["power_w"] == pytest.approx(6283.19, abs=0.01)
    assert got["strain_minnm"] == pytest.approx(8000.0)                  # 200 min x 40 Nm
    assert [got[c] for c in maintenance.READING_COLUMNS] == [300.0, 308.4, 1500.0, 40.0, 200.0]


def test_the_derived_inputs_use_only_that_reading():
    alone = maintenance.model_inputs(pd.DataFrame([_reading()]))[0]
    others = [_reading(air_temp_k=296.1, process_temp_k=303.0, rotational_speed_rpm=2300, torque_nm=70.0,
                       tool_wear_min=240, failure_type=maintenance.OVERSTRAIN),
              _reading(rotational_speed_rpm=1200, torque_nm=5.0, tool_wear_min=0, failure_type=maintenance.POWER)]
    for frame in (pd.DataFrame([others[0], _reading(), others[1]]),           # before and after it
                  pd.DataFrame([_reading(), *others]).iloc[::-1]):             # another order
        inputs = maintenance.model_inputs(frame)
        position = [i for i, r in enumerate(frame.to_dict("records")) if r == _reading()][0]
        assert np.array_equal(inputs[position], alone)
    # the label, the run and anything outside the 5 readings play no part
    labelled = maintenance.model_inputs(pd.DataFrame([_reading(failure_type=maintenance.HEAT, run_id="R0099")]))[0]
    assert np.array_equal(labelled, alone)
    # the whole simulated data set: each row's inputs equal those of that row on its own
    sim = maintenance.simulate(maintenance.production_days(_inputs())[1])
    readings = sim["readings"].sample(25, random_state=1)
    together = maintenance.model_inputs(readings)
    for i in range(len(readings)):
        assert np.array_equal(together[i], maintenance.model_inputs(readings.iloc[[i]])[0])


def test_the_scores_mark_the_held_out_readings(result):
    f = _frames(result[0])
    scores = f["ml_maintenance_scores"]
    assert len(scores) == len(f["sim_machine_readings"]) and scores["reading_id"].is_unique
    test = maintenance.held_out_runs(maintenance.simulate(maintenance.production_days(_inputs())[1])["runs"])
    assert set(scores.loc[scores["in_test"] == "Y", "run_id"]) == test
    assert scores["fault_probability"].between(0, 1).all()
    assert ((scores["flagged"] == "Y") == (scores["predicted_failure_type"] != maintenance.NORMAL)).all()
    normal_pred = scores["predicted_failure_type"] == maintenance.NORMAL
    assert (scores.loc[normal_pred, "fault_probability"] <= 0.8).all()      # 'No Failure' won: its share is >= 1/5
    assert (scores["actual_failure_type"] == f["sim_machine_readings"]["failure_type"]).all()


def test_evaluate_counts_caught_missed_and_false_flags():
    n, tw, hd = maintenance.NORMAL, maintenance.TOOL_WEAR, maintenance.HEAT
    pw, os_ = maintenance.POWER, maintenance.OVERSTRAIN
    actual = [n, n, n, n, tw, tw, hd, hd, hd, hd, pw, pw, pw, os_, os_]
    predicted = [n, n, n, tw, tw, n, hd, hd, hd, tw, pw, n, os_, os_, os_]
    runs = ["A", "A", "B", "B", "A", "A", "C", "C", "C", "C", "D", "D", "D", "E", "E"]
    out = maintenance.evaluate(actual, predicted, runs)
    assert out == {"test_readings": 15, "accuracy_pct": 66.67, "normal_readings": 4, "false_flags": 1,
                   "false_flag_pct": 25.0, "tool_wear_readings": 2, "tool_wear_caught": 1, "tool_wear_missed": 1,
                   "tool_wear_recall_pct": 50.0, "heat_dissipation_readings": 4, "heat_dissipation_caught": 3,
                   "heat_dissipation_missed": 1, "heat_dissipation_recall_pct": 75.0, "power_readings": 3,
                   "power_caught": 1, "power_missed": 2, "power_recall_pct": 33.33, "overstrain_readings": 2,
                   "overstrain_caught": 2, "overstrain_missed": 0, "overstrain_recall_pct": 100.0,
                   "fault_recall_pct": 63.64, "fault_runs": 4, "fault_runs_caught": 4}


def test_the_model_row_and_the_run_log_metric(result):
    tables, (metric, value), summary, saved = result
    (row,) = tables["ml_maintenance_models"]
    assert set(row) == set(maintenance.MODELS_TABLE.column_names)
    assert row["model"] == "Random Forest" and row["chosen"] == "Y"
    assert row["train_runs"] + row["test_runs"] == 87
    for key in ("tool_wear", "heat_dissipation", "power", "overstrain"):
        assert row[f"{key}_caught"] + row[f"{key}_missed"] == row[f"{key}_readings"] > 0, key
    faults = sum(row[f"{key}_readings"] for key, _ in maintenance.FAULT_KEYS)
    assert row["normal_readings"] + faults == row["test_readings"]
    assert row["accuracy_pct"] > 90 and row["false_flag_pct"] < 5 and row["fault_recall_pct"] > 60
    assert metric == "fault recall % (held-out runs)" and value == row["fault_recall_pct"]
    assert 0 < row["fault_runs_caught"] <= row["fault_runs"]
    assert "SIMULATED" in summary[0] and "fill the 14-day blocks" in summary[1] and "held out" in summary[2]
    assert saved == ["maintenance_readings.csv", "maintenance_model.csv"]
    for table in maintenance.TABLES:
        rows = tables[table.name]
        assert rows and set(rows[0]) == set(table.column_names), table.name


def test_trained_on_says_simulated_and_the_held_out_runs(result):
    text = maintenance.trained_on(_inputs(), None, result[0]["ml_maintenance_scores"])
    n = len(result[0]["sim_production_runs"])
    assert text.startswith(f"SIMULATED: {n} runs ({n * 48:,} readings) of 4 machines making FG01116, FG01656, FG00006")
    assert text.endswith(" with a never-taught Bearing Fault")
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
        "ready": False, "simulated": True, "run_at": None, "machines": [], "products": [], "model": None, "error": None,
        # 15-Dec: the Isolation Forest and the reviews - empty before the first run
        "anomaly": None, "alarm_levels": [],
        "reviews": {"total": 0, "confirmed": 0, "false_alarms": 0, "open_alarms": 0, "waiting_for_training": 0,
                    "causes": [], "reviews_model": None}}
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
    assert set(body) == {"ready", "simulated", "run_at", "machines", "products", "model", "error",
                         "anomaly", "alarm_levels", "reviews"}                           # 15-Dec: + the last 3
    assert body["ready"] is True and body["simulated"] is True and body["error"] is None
    assert body["run_at"] == "2026-12-09T12:00:00"
    f = _frames(result[0])
    runs, scores = f["sim_production_runs"], f["ml_maintenance_scores"]
    assert [m["machine_id"] for m in body["machines"]] == ["MC01", "MC02", "MC03", "MC04"]
    first = body["machines"][0]
    assert set(first) == {"machine_id", "machine_name", "machine_type", "runs", "flagged_runs", "last_run_end",
                          "normal_readings", "known_fault_readings", "unknown_problem_readings", "alarms",
                          "turning_centre"}                                          # 22-Dec: + turning_centre
    status = f["ml_maintenance_anomaly_scores"]
    status = status[status["machine_id"] == "MC01"]["status"].value_counts()
    assert (first["normal_readings"], first["known_fault_readings"], first["unknown_problem_readings"]) == (
        status.get("Normal", 0), status.get("Known fault", 0), status.get("Unknown problem", 0))
    assert first["alarms"] == int((f["ml_maintenance_alarms"]["machine_id"] == "MC01").sum())
    # 22-Dec (owner): a CNC lathe is shown as a Turning centre (the data keeps its name)
    assert first["machine_name"] == "Turning centre L-01" and first["machine_type"] == "Turning centre"
    assert first["turning_centre"] is True and body["machines"][2]["turning_centre"] is False
    assert first["runs"] == int((runs["machine_id"] == "MC01").sum())
    flagged = scores[(scores["machine_id"] == "MC01") & (scores["flagged"] == "Y")]["run_id"].nunique()
    assert first["flagged_runs"] == flagged
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", first["last_run_end"])
    assert sum(m["runs"] for m in body["machines"]) == len(runs)
    assert body["products"][0] == {"product_code": "FG01116", "product_description": "Procon Pump PR-317-3A 7.5kW (415V 50Hz)",
                                   "runs": int((runs["product_code"] == "FG01116").sum())}
    model, row = body["model"], result[0]["ml_maintenance_models"][0]
    assert set(model) == {"model", "test_runs", "accuracy_pct", "false_flag_pct", "faults"}
    assert model["model"] == "Random Forest" and model["test_runs"] == row["test_runs"]
    assert model["accuracy_pct"] == row["accuracy_pct"] and model["false_flag_pct"] == row["false_flag_pct"]
    assert model["faults"] == [
        {"failure_type": "Tool Wear Failure", "caught": row["tool_wear_caught"], "missed": row["tool_wear_missed"],
         "recall_pct": row["tool_wear_recall_pct"]},
        {"failure_type": "Heat Dissipation Failure", "caught": row["heat_dissipation_caught"],
         "missed": row["heat_dissipation_missed"], "recall_pct": row["heat_dissipation_recall_pct"]},
        {"failure_type": "Power Failure", "caught": row["power_caught"], "missed": row["power_missed"],
         "recall_pct": row["power_recall_pct"]},
        {"failure_type": "Overstrain Failure", "caught": row["overstrain_caught"], "missed": row["overstrain_missed"],
         "recall_pct": row["overstrain_recall_pct"]}]
    levels = result[0]["ml_maintenance_alarm_levels"]
    assert [lv["level"] for lv in body["alarm_levels"]] == [lv["level"] for lv in levels]
    assert [lv["chosen"] for lv in body["alarm_levels"]] == [lv["chosen"] == "Y" for lv in levels]
    chosen = next(lv for lv in levels if lv["chosen"] == "Y")
    anomaly = body["anomaly"]
    assert anomaly["model"] == "Isolation Forest" and anomaly["repeat_needed"] == 3
    assert anomaly["trained_on_readings"] == chosen["trained_on_readings"]
    assert anomaly["level"] == {"level": "Balanced", "percentile": 99.0, "threshold": chosen["threshold"]}
    assert anomaly["test"]["unknown_readings_unusual"] == chosen["unknown_readings_unusual"]
    unknown = scores[(scores["in_test"] == "Y") & (scores["actual_failure_type"] == maintenance.BEARING)]
    assert anomaly["rf_on_unknown"] == {"readings": len(unknown), "called_normal": int(
        (unknown["predicted_failure_type"] == maintenance.NORMAL).sum())}
    assert body["reviews"]["reviews_model"] is None and body["reviews"]["total"] == 0


def test_a_model_table_of_an_older_ml_run_still_shows(client, user, mysql_copy, result):
    """Before run_ml runs again the table has only the first two fault types: the page still works with those."""
    old = {k: v for k, v in result[0]["ml_maintenance_models"][0].items() if not k.startswith(("power", "overstrain"))}
    mysql_copy({**result[0], "ml_maintenance_models": [old],
                "ml_run_log": [{"run_id": 7, "scenario": "maintenance", "run_at": RUN_AT}]})
    client.force_login(user)
    faults = api_get(client, "api_maintenance").json()["model"]["faults"]
    assert [f["failure_type"] for f in faults] == ["Tool Wear Failure", "Heat Dissipation Failure"]


RUN_KEYS = {"run_id", "machine_id", "machine_name", "product_code", "product_description", "run_start", "run_end",
            "readings", "flagged_readings", "first_flag_time", "max_fault_probability", "in_test", "flagged_types",
            "unusual_readings", "alarms", "unknown_problem_readings",                   # 15-Dec: + the last 3
            "part"}                                                                     # 23-Dec: the part it made


def test_the_runs_and_their_filters(client, user, mysql_copy, result):
    fake = mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_maintenance_runs").json()
    assert body["error"] is None and len(body["runs"]) == len(result[0]["sim_production_runs"])
    assert [r["run_start"] for r in body["runs"]] == sorted(r["run_start"] for r in body["runs"])
    first = body["runs"][0]
    assert set(first) == RUN_KEYS and first["run_id"] == "R0001" and first["readings"] == 48
    assert re.fullmatch(r"2024-04-02T(06|14):00:00", first["run_start"]) and isinstance(first["in_test"], bool)
    frames = _frames(result[0])
    scores = frames["ml_maintenance_scores"]
    for run in body["runs"]:
        mine = scores[scores["run_id"] == run["run_id"]]
        assert run["flagged_readings"] == int((mine["flagged"] == "Y").sum())
        assert run["in_test"] == (mine["in_test"].iloc[0] == "Y")
        by_type = mine.loc[mine["flagged"] == "Y", "predicted_failure_type"].value_counts()
        assert run["flagged_types"] == [{"failure_type": t, "readings": int(by_type[t])}
                                        for t in pages.FAILURE_TYPES if t in by_type]
        assert sum(t["readings"] for t in run["flagged_types"]) == run["flagged_readings"]
        assert run["max_fault_probability"] == pytest.approx(mine["fault_probability"].max())
        anomaly = frames["ml_maintenance_anomaly_scores"]
        anomaly = anomaly[anomaly["run_id"] == run["run_id"]]
        assert run["unusual_readings"] == int((anomaly["unusual"] == "Y").sum())
        assert run["unknown_problem_readings"] == int((anomaly["status"] == "Unknown problem").sum())
        if run["flagged_readings"]:
            first_flag = mine.loc[mine["flagged"] == "Y", "reading_time"].min()
            assert run["first_flag_time"] == first_flag.isoformat()
        else:
            assert run["first_flag_time"] is None
    mc02 = api_get(client, "api_maintenance_runs", data={"machine": "mc02"}).json()["runs"]
    assert mc02 and {r["machine_id"] for r in mc02} == {"MC02"}
    runs_call = [params for sql, params in fake.calls if sql == pages.RUNS_SQL][-1]   # 15-Dec: more reads follow it
    assert runs_call[:2] == ("MC02", "MC02")                                             # driver parameters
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
    assert set(body) == {"run", "readings", "events", "alarms", "error"} and body["error"] is None   # 15-Dec: alarms
    assert set(body["run"]) == RUN_KEYS and body["run"]["run_id"] == run_id
    assert len(body["readings"]) == 48
    reading = body["readings"][0]
    assert set(reading) == {"reading_id", "reading_time", "air_temp_k", "process_temp_k", "rotational_speed_rpm",
                            "torque_nm", "tool_wear_min", "predicted_failure_type", "fault_probability",
                            "actual_failure_type",
                            # 15-Dec: the Isolation Forest's judgement of the reading
                            "anomaly_score", "unusual", "alarm", "status", "named_fault", "top_input",
                            "top_input_label", "top_input_value", "normal_value", "deviation_pct"}
    assert isinstance(reading["unusual"], bool) and isinstance(reading["alarm"], bool)
    assert reading["status"] in ("Normal", "Known fault", "Unknown problem")
    alarms = f["ml_maintenance_alarms"]
    assert [a["alarm_id"] for a in body["alarms"]] == sorted(alarms.loc[alarms["run_id"] == run_id, "alarm_id"],
                                                             key=lambda a: int(a.rsplit("-", 1)[1]))
    assert isinstance(reading["reading_id"], int) and isinstance(reading["air_temp_k"], float)
    assert isinstance(reading["rotational_speed_rpm"], int)
    assert [r["reading_time"] for r in body["readings"]] == sorted(r["reading_time"] for r in body["readings"])
    assert {r["actual_failure_type"] for r in body["readings"]} == {"No Failure", "Tool Wear Failure"}
    assert [e["event_type"] for e in body["events"]] == ["Fault flagged", "Tool replacement"]
    assert set(body["events"][0]) == {"event_id", "event_time", "event_type", "outcome"}
    runs = f["sim_production_runs"]
    for scenario, failure, service in (("power", "Power Failure", "Drive service"),
                                       ("overstrain", "Overstrain Failure", "Feed reduction")):
        run_id = runs.loc[runs["scenario"] == scenario, "run_id"].iloc[0]
        body = api_get(client, "api_maintenance_run", data={"id": run_id}).json()
        assert {r["actual_failure_type"] for r in body["readings"]} == {"No Failure", failure}
        assert [e["event_type"] for e in body["events"]] == ["Fault flagged", service]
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
    "How accurate is the predictive maintenance model?", "any heat dissipation problems?", "machine breakdowns",
    "any power failures last month?", "which runs had an overstrain?"])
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


def test_the_answer_of_a_maintenance_query_gets_the_model_note_and_no_simulated_caveat():
    """24-Dec (18-Dec owner rule): the answer step is no longer told to say the machine data is simulated."""
    from portal.rag import agent
    result = agent.AskResult(text="q")
    result.sql = "SELECT machine_id FROM ml_maintenance_scores WHERE flagged = 'Y'"
    result.columns, result.rows = ["machine_id"], [["MC02"]]
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert "Machine health: " + agent.MACHINE_HEALTH_NOTE in values and "Wording: " + agent.RECORD_WORDS_NOTE in values
    assert "say so" not in values and "SIMULATED" not in values and "Simulated data" not in values
    result.sql = "SELECT 1 FROM fact_invoice_lines"
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert "Machine health:" not in values and "Wording:" not in values
    assert agent.ml_question_topic("ML_QUESTION: maintenance") == "maintenance"
