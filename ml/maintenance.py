"""maintenance.py - Predictive Maintenance (machine health) on SIMULATED machine data (09-Dec).

SS Manufacturing has no machine sensor data, so this scenario makes a small, fixed demo dataset of machines, production
runs, readings and events, writes it into ss_gold as sim_* tables (the prefix says: simulated) and trains a model that
judges each reading: normal operation ('No Failure') or one of 4 faults - 'Tool Wear Failure', 'Heat Dissipation
Failure', 'Power Failure', 'Overstrain Failure' (10-Dec: the last two added). The model judges the condition AT the
reading; it does not forecast when a machine will break down. The value ranges and the fault rules follow the public
AI4I 2020 predictive maintenance sample (air 295-304 K, process 305-314 K, 1,170-2,890 rpm, 4-77 Nm, tool wear
0-253 min):
- tool wear failure: the tool fails at 200-240 min of wear (no exact rule: the onset is drawn at 198-212 min);
- heat dissipation failure: process - air temperature under HEAT_GAP_K (8.6 K) AND speed under HEAT_SPEED_RPM (1,380);
- power failure: power = torque [Nm] x rotational speed [rad/s] (rpm x 2 pi / 60) outside POWER_MIN_W - POWER_MAX_W
  (3,500 - 9,000 W) - too little (the drive does not deliver) or too much (overload);
- overstrain failure: strain = tool wear [min] x torque [Nm] above OVERSTRAIN_LIMIT = 11,000 minNm. AI4I has one
  limit per product quality (L 11,000, M 12,000, H 13,000); here ONE limit for every product - the model sees only
  the readings (and the measures computed from them), not the product, and 11,000 (the strictest, L) is the cautious
  choice.
- AI4I's random failure (0.1 % of readings, no pattern in the readings) is left out on purpose: nothing in the
  readings tells it, so no model can learn it.
Every labelled fault reading breaks its rule; every other reading keeps clear of the heat, power and overstrain rules
with a margin (gap >= 8.8 K below 1,380 rpm; power 3,700 - 8,800 W; strain <= 10,400 minNm) - verify checks both.

Generation rules (fixed seed SEED: every run of run_ml makes exactly the same data, ids and scores):
- Products: the real finished goods PRODUCT_CODES with their description from dim_products (a code missing there is
  left out - never invented).
- Machines: MACHINES (4 fictional machines, MC01 - MC04).
- Runs: one run per product and day with a 'Production' receipt of that product in fact_stock_ledger (the day the
  finished goods were received from production). A product with fewer than MIN_DAYS such days gets FALLBACK_DAYS
  evenly spread working days (Mon - Sat) inside the invoice data instead (said in the summary). Runs of one day get
  different machines; each run lasts 8 h from 06:00 or 14:00 (naive local time, like the rest of ss_gold) with a
  reading every 10 minutes: 48 readings, the first at run_start, the last 10 minutes before run_end. run_id R0001 ...
  in time order.
- Scenarios (10-Dec): about 40 % 'normal' and 15 % each of 'tool_wear', 'heat_dissipation', 'power' and
  'overstrain', shuffled so that every product and every machine has each scenario at least twice when it can
  (neither the product nor the machine predicts the result).
  * normal: air 296.5-302 K drifting slowly, process = air + a 9.2-10.8 K gap, speed 1,380-1,750 rpm with ordinary
    changes (some runs slow down to 1,250-1,370 rpm for 3-6 readings with a healthy gap, others speed up to
    1,900-2,300 rpm), torque from a constant power (5.2-7.6 kW) / speed + noise, tool wear climbing from 0-100 min
    by 1.2-2.6 min a reading, always under 193 min.
  * tool_wear: a lighter cut (power 4.2-5.6 kW); tool wear climbs from 60-110 min to 198-212 min at reading 30-38
    (the fault onset); from there 4-7 readings are labelled 'Tool Wear Failure' (wear up to ~240 min, torque
    1.5-4 Nm higher, strain still under the overstrain limit); an operator's 'Fault flagged' event 3 minutes after
    the first fault reading; a 'Tool replacement' event 5 minutes after the last; then tool wear restarts at 0-4 min
    and the readings are normal again.
  * heat_dissipation: from reading 12-36 the process-air gap shrinks over 3-5 readings (labelled normal) to 7.4-8.4 K
    while the speed drops to 1,230-1,370 rpm; 4-7 readings are labelled 'Heat Dissipation Failure' (gap < 8.6 K and
    speed < 1,380 rpm); 'Fault flagged' 3 minutes after the first, 'Cooling service' 5 minutes after the last; then
    the gap and the speed recover.
  * power (tool wear stays low, 0-40 min + 1.2-2.4 min a reading): from reading 12-36 the power drifts over 3-5
    readings (labelled normal, still inside 3.7-8.8 kW) and then 4-7 readings are labelled 'Power Failure': every
    other power run (in time order, the first one included) an OVERLOAD (the speed rises to 1,750-2,050 rpm and the
    torque with it: 9.3-10.8 kW), the others a drive that does NOT DELIVER (1,450-1,700 rpm at a low torque:
    2.3-3.2 kW) - so both kinds are always there to learn from; 'Fault flagged' 3 minutes after the
    first, 'Drive service' 5 minutes after the last; then speed and torque are back to the run's normal.
  * overstrain: a heavy cut on a worn tool - from reading 20-38 over 3-5 readings (labelled normal, strain up to
    ~10,100 minNm) the spindle slows under load to 1,170-1,250 rpm while the torque rises; then 4-7 readings are
    labelled 'Overstrain Failure' (tool wear 174-194 min x torque about 62-70 Nm = about 11,600-12,600 minNm,
    power under 8.7 kW, the gap healthy); 'Fault flagged' 3 minutes after the first, 'Feed reduction' (tool replaced, feed rate cut)
    5 minutes after the last; then tool wear restarts at 0-4 min and speed and torque are back to normal.
  target = 1 and failure_type = the fault on the labelled readings, else 0 and 'No Failure'.
- Checks (verify): every product code is in dim_products, every reading / event belongs to one run of one machine,
  every reading is inside its run, no reading twice, labels agree with target, the service event comes after the
  fault and before the next reading, and the heat / power / overstrain rules above hold exactly for the labels.

Model: a Random Forest (scikit-learn, class_weight='balanced_subsample') on FEATURES (model_inputs): the 5 readings
(air_temp_k, process_temp_k, rotational_speed_rpm, torque_nm, tool_wear_min) and, since 10-Dec, 3 measures computed
from the SAME reading - the AI4I quantities the heat, power and overstrain faults depend on:
- temp_gap_k = process_temp_k - air_temp_k (K), the heat dissipation measure;
- power_w = torque_nm x rotational_speed_rpm x 2 pi / 60 (W), the power measure (power_w() above);
- strain_minnm = tool_wear_min x torque_nm (minNm), the overstrain measure (strain() above).
Why: a tree splits on one input at a time, so from the raw readings it can only approximate a difference (the gap) or
a product (power, strain) with many small steps, and a fault reading between those steps is missed (with the 5
readings only, 10 of 18 held-out power fault readings and 16 of 19 heat ones were caught). Given the measure, one split
finds the limit. No leakage: each measure uses only that reading's own 5 values - no other or later reading, no label,
no product, machine or time. WHOLE runs are held
out: TEST_SHARE of the runs of each scenario (so every scenario is in the test part). The model trained on the other
runs scores every reading (in_test 'Y' = a held-out run the model never saw); ml_maintenance_models has its result on
the held-out readings: per fault type caught / missed / recall %, normal readings flagged (false_flag_pct), accuracy.
"""
import math

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from .db import MlTable, day_text

SCENARIO = "maintenance"
SEED = 20261209
RANDOM_STATE = 42
PRODUCT_CODES = ("FG01484", "FG00542", "FG00006")
MACHINES = (("MC01", "CNC Lathe L-01", "CNC lathe"),
            ("MC02", "CNC Lathe L-02", "CNC lathe"),
            ("MC03", "Machining Centre VMC-03", "Vertical machining centre"),
            ("MC04", "Machining Centre VMC-04", "Vertical machining centre"))
READINGS_PER_RUN = 48
READING_MINUTES = 10
RUN_HOURS = 8
SHIFT_STARTS = (6, 14)            # 06:00 or 14:00
MIN_DAYS = 10                     # fewer production days: the fallback days are used
FALLBACK_DAYS = 29
SCENARIO_SHARE = (("tool_wear", 0.15), ("heat_dissipation", 0.15), ("power", 0.15),
                  ("overstrain", 0.15))   # the rest is 'normal'
SCENARIOS = ("normal", "tool_wear", "heat_dissipation", "power", "overstrain")
TEST_SHARE = 0.25
NORMAL = "No Failure"
TOOL_WEAR = "Tool Wear Failure"
HEAT = "Heat Dissipation Failure"
POWER = "Power Failure"
OVERSTRAIN = "Overstrain Failure"
FAILURE_OF = {"tool_wear": TOOL_WEAR, "heat_dissipation": HEAT, "power": POWER, "overstrain": OVERSTRAIN}
FAULT_KEYS = tuple(FAILURE_OF.items())   # (key, failure type) in the order of ml_maintenance_models' columns
# the AI4I fault rules (module text) and the margins every reading of another condition keeps from them
HEAT_GAP_K, HEAT_SPEED_RPM = 8.6, 1380
POWER_MIN_W, POWER_MAX_W = 3500, 9000
OVERSTRAIN_LIMIT = 11000          # minNm (tool wear x torque); AI4I's limit for quality L, here for every product
SAFE_GAP_K = 8.8
SAFE_POWER_W = (3700, 8800)
SAFE_STRAIN = 10400
READING_COLUMNS = ["air_temp_k", "process_temp_k", "rotational_speed_rpm", "torque_nm", "tool_wear_min"]
DERIVED = ["temp_gap_k", "power_w", "strain_minnm"]   # 10-Dec: computed from the same reading (model_inputs)
FEATURES = READING_COLUMNS + DERIVED
MODEL_NAME = "Random Forest"

MACHINES_TABLE = MlTable("sim_machines", (
    "SIMULATED machines (demo data, not real): one row per fictional machine of the Predictive Maintenance demo. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("machine_id", "VARCHAR(10) NOT NULL", "Machine id, e.g. 'MC01' (simulated)."),
    ("machine_name", "VARCHAR(60) NOT NULL", "Display name, e.g. 'CNC Lathe L-01' (simulated)."),
    ("machine_type", "VARCHAR(40)", "Kind of machine: 'CNC lathe' or 'Vertical machining centre'."),
    ("simulated", "CHAR(1) NOT NULL", "'Y' = simulated demo data, always (say so in every answer)."),
], primary_key=["machine_id"])

RUNS_TABLE = MlTable("sim_production_runs", (
    "SIMULATED production runs (demo data): one row per 8-hour run of one product on one machine, dated on a day "
    "the product had a real Production receipt in fact_stock_ledger. product_code -> dim_products.product_code. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("run_id", "VARCHAR(10) NOT NULL", "Run id, e.g. 'R0001' (in time order)."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id: the machine of the run."),
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code of the real finished good made, e.g. 'FG01484' (-> dim_products.product_code)."),
    ("product_description", "VARCHAR(255)", "Its item description from dim_products, e.g. 'GCI TX-675-3A 0.4kW (415V 50Hz)'."),
    ("run_start", "DATETIME NOT NULL", "Start of the run (local time; 06:00 or 14:00)."),
    ("run_end", "DATETIME NOT NULL", "End of the run (run_start + 8 hours)."),
    ("scenario", "VARCHAR(20) NOT NULL", "What the simulation put in the run: 'normal', 'tool_wear' (a tool wear fault, then a tool replacement), 'heat_dissipation' (a heat dissipation fault, then a cooling service), 'power' (a power fault, then a drive service) or 'overstrain' (an overstrain fault, then a feed reduction)."),
    ("simulated", "CHAR(1) NOT NULL", "'Y' = simulated demo data, always."),
], primary_key=["run_id"], indexes=["machine_id", "product_code"])

READINGS_TABLE = MlTable("sim_machine_readings", (
    "SIMULATED machine readings (demo data): one row per run and 10-minute reading - the 5 measurements and the "
    "simulation's label (target, failure_type). Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("reading_id", "INT NOT NULL", "Reading number, 1 ... (in run and time order)."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id (the machine of the run)."),
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code made in the run (-> dim_products.product_code)."),
    ("reading_time", "DATETIME NOT NULL", "When the reading was taken (local time), inside the run."),
    ("air_temp_k", "DECIMAL(5,1)", "Air temperature in kelvin (about 296 - 304 K)."),
    ("process_temp_k", "DECIMAL(5,1)", "Process temperature in kelvin (about 305 - 315 K); process_temp_k - air_temp_k under 8.6 K at low speed = poor heat dissipation."),
    ("rotational_speed_rpm", "INT", "Rotational speed of the spindle, rpm; power W = torque_nm x rotational_speed_rpm x 2 pi / 60, outside 3,500 - 9,000 W = a power failure."),
    ("torque_nm", "DECIMAL(5,1)", "Torque in newton metres; tool_wear_min x torque_nm above 11,000 minNm = an overstrain failure."),
    ("tool_wear_min", "INT", "Tool wear in minutes of cutting since the last tool change (a tool wear failure from about 200 min)."),
    ("target", "TINYINT NOT NULL", "1 = the simulation put a fault in this reading, 0 = normal."),
    ("failure_type", "VARCHAR(30) NOT NULL", "The simulated condition: 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure' or 'Overstrain Failure'."),
], primary_key=["reading_id"], indexes=["run_id", "machine_id", "reading_time"])

EVENTS_TABLE = MlTable("sim_machine_events", (
    "SIMULATED machine events (demo data): an operator's fault alarm and the service that fixed it, per run. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("event_id", "INT NOT NULL", "Event number, 1 ... (in time order)."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id."),
    ("event_time", "DATETIME NOT NULL", "When it happened (local time)."),
    ("event_type", "VARCHAR(30) NOT NULL", "'Fault flagged' (operator alarm), then the service: 'Tool replacement' (tool wear), 'Cooling service' (heat dissipation), 'Drive service' (power) or 'Feed reduction' (overstrain)."),
    ("outcome", "VARCHAR(255)", "What was seen or done, e.g. 'Tool replaced; tool wear reset, readings back to normal'."),
], primary_key=["event_id"], indexes=["run_id", "machine_id"])

SCORES_TABLE = MlTable("ml_maintenance_scores", (
    "Predictive maintenance model result (ML on SIMULATED readings): one row per reading of sim_machine_readings - "
    "the condition the model sees at that reading and its fault probability, next to the simulated actual condition. "
    "It judges the reading, it does not forecast breakdown dates. Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("reading_id", "INT NOT NULL", "-> sim_machine_readings.reading_id."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id."),
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code made in the run (-> dim_products.product_code)."),
    ("reading_time", "DATETIME NOT NULL", "When the reading was taken (local time)."),
    ("predicted_failure_type", "VARCHAR(30) NOT NULL", "The model's judgement of the reading: 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure' or 'Overstrain Failure'."),
    ("fault_probability", "DECIMAL(5,4)", "1 - the model's probability of 'No Failure': 0 = surely normal, 1 = surely a fault (0.8123 = 81.23 %)."),
    ("flagged", "CHAR(1) NOT NULL", "'Y' = the model sees a fault (predicted_failure_type is not 'No Failure'); 'N' = normal."),
    ("actual_failure_type", "VARCHAR(30) NOT NULL", "The simulated actual condition (sim_machine_readings.failure_type)."),
    ("in_test", "CHAR(1) NOT NULL", "'Y' = the reading's run was held out (the model never saw it in training); 'N' = a training run."),
    ("model", "VARCHAR(40)", "The model that judged it, e.g. 'Random Forest'."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["reading_id"], indexes=["run_id", "machine_id", "reading_time"])

MODELS_TABLE = MlTable("ml_maintenance_models", (
    "How accurate the predictive maintenance model is (ML on SIMULATED readings): its result on the readings of "
    "whole runs held out from training - per fault type caught / missed / recall %, normal readings wrongly flagged "
    "and accuracy. chosen = 'Y' for the model used in ml_maintenance_scores. Made by ml/run_ml.py."), [
    ("model", "VARCHAR(40) NOT NULL", "Model name, e.g. 'Random Forest'."),
    ("chosen", "CHAR(1) NOT NULL", "'Y' = the model used for ml_maintenance_scores."),
    ("features", "VARCHAR(120)", "What it learns from: the 5 readings (air and process temperature, speed, torque, tool wear) and, computed from the same reading, temperature gap (K), power (W) and strain (minNm)."),
    ("train_runs", "INT", "Runs it was trained on."),
    ("test_runs", "INT", "Whole runs held out to test it (every scenario among them)."),
    ("test_readings", "INT", "Readings of the held-out runs."),
    ("accuracy_pct", "DECIMAL(6,2)", "% of the held-out readings judged right (ALREADY a percent)."),
    ("normal_readings", "INT", "Held-out readings that were normal."),
    ("false_flags", "INT", "Of those, the ones the model flagged as a fault."),
    ("false_flag_pct", "DECIMAL(6,2)", "false_flags / normal_readings, %: how often a normal reading is flagged."),
    ("tool_wear_readings", "INT", "Held-out readings with a simulated tool wear failure."),
    ("tool_wear_caught", "INT", "Of those, judged 'Tool Wear Failure' by the model."),
    ("tool_wear_missed", "INT", "Of those, not judged 'Tool Wear Failure'."),
    ("tool_wear_recall_pct", "DECIMAL(6,2)", "tool_wear_caught / tool_wear_readings, %."),
    ("heat_dissipation_readings", "INT", "Held-out readings with a simulated heat dissipation failure."),
    ("heat_dissipation_caught", "INT", "Of those, judged 'Heat Dissipation Failure' by the model."),
    ("heat_dissipation_missed", "INT", "Of those, not judged 'Heat Dissipation Failure'."),
    ("heat_dissipation_recall_pct", "DECIMAL(6,2)", "heat_dissipation_caught / heat_dissipation_readings, %."),
    ("power_readings", "INT", "Held-out readings with a simulated power failure."),
    ("power_caught", "INT", "Of those, judged 'Power Failure' by the model."),
    ("power_missed", "INT", "Of those, not judged 'Power Failure'."),
    ("power_recall_pct", "DECIMAL(6,2)", "power_caught / power_readings, %."),
    ("overstrain_readings", "INT", "Held-out readings with a simulated overstrain failure."),
    ("overstrain_caught", "INT", "Of those, judged 'Overstrain Failure' by the model."),
    ("overstrain_missed", "INT", "Of those, not judged 'Overstrain Failure'."),
    ("overstrain_recall_pct", "DECIMAL(6,2)", "overstrain_caught / overstrain_readings, %."),
    ("fault_recall_pct", "DECIMAL(6,2)", "All fault readings caught with the right type / all fault readings, % (ml_run_log's metric)."),
    ("fault_runs", "INT", "Held-out runs with a simulated fault."),
    ("fault_runs_caught", "INT", "Of those, the runs where the model judged at least one fault reading with the right type."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["model"])

TABLE = SCORES_TABLE      # the scenario's main table (ml_run_log.result_table)
SIM_TABLES = [MACHINES_TABLE, RUNS_TABLE, READINGS_TABLE, EVENTS_TABLE]
TABLES = [SCORES_TABLE, MODELS_TABLE, *SIM_TABLES]


# ---------- the run days ----------

def fallback_days(data_from, data_to, count=FALLBACK_DAYS):
    """count working days (Mon - Sat) evenly spread from data_from to data_to ([] without both dates)."""
    if data_from is None or data_to is None:
        return []
    days = pd.bdate_range(pd.Timestamp(data_from), pd.Timestamp(data_to), freq="C", weekmask="Mon Tue Wed Thu Fri Sat")
    if len(days) == 0:
        return []
    picks = np.linspace(0, len(days) - 1, min(count, len(days))).round().astype(int)
    return [days[i].date() for i in sorted(set(picks))]


def production_days(inputs):
    """(products, days, fallback): the products of PRODUCT_CODES found in dim_products (code, description, in that
    order), one row per product and run day, and the codes that got the fallback days."""
    products = inputs["products"]
    found = products[products["product_code"].isin(PRODUCT_CODES)].drop_duplicates("product_code")
    order = {code: i for i, code in enumerate(PRODUCT_CODES)}
    found = found.assign(o=found["product_code"].map(order)).sort_values("o")
    production = inputs.get("fg_production")
    rows, fallback = [], []
    for p in found.itertuples():
        days = []
        if production is not None and len(production):
            dates = pd.to_datetime(production.loc[production["product_id"] == p.product_id, "posting_date"]).dropna()
            days = sorted({d.date() for d in dates})
        if len(days) < MIN_DAYS:
            days = fallback_days(inputs.get("data_from"), inputs.get("data_to"))
            fallback.append(p.product_code)
        rows += [{"product_code": p.product_code, "product_description": p.product_description, "day": d} for d in days]
    frame = pd.DataFrame(rows, columns=["product_code", "product_description", "day"])
    return found[["product_code", "product_description"]].reset_index(drop=True), frame, fallback


# ---------- the simulation ----------

def _scenarios(runs, rng):
    """A shuffled scenario per run (SCENARIO_SHARE) so that every product and machine has each scenario at least
    twice when it has enough runs (a fixed number of reshuffles, so the result stays the same every time)."""
    n = len(runs)
    labels = []
    for name, share in SCENARIO_SHARE:
        labels += [name] * int(round(n * share))
    labels += ["normal"] * (n - len(labels))
    labels = np.array(labels[:n])
    codes = np.array([SCENARIOS.index(s) for s in labels])
    groups = [pd.factorize(runs[key])[0] for key in ("product_code", "machine_id")]
    full = 2 * len(SCENARIOS) * sum(int(g.max()) + 1 for g in groups)
    best, best_score = None, -1
    for _ in range(2000):
        order = rng.permutation(n)
        pick = codes[order]
        score = 0
        for g in groups:
            counts = np.zeros((int(g.max()) + 1, len(SCENARIOS)), dtype=int)
            np.add.at(counts, (g, pick), 1)
            score += int(np.minimum(counts, 2).sum())
        if score > best_score:
            best, best_score = labels[order], score
        if score == full:
            break
    return list(best)


def _plan_runs(days, rng):
    """The runs: one per product and day, machines different on one day, 06:00 or 14:00, ids in time order."""
    machine_ids = [m[0] for m in MACHINES]
    rows = []
    for day, group in days.groupby("day", sort=True):
        machines = rng.permutation(machine_ids)[:len(group)]
        for (_, p), machine in zip(group.iterrows(), machines):
            start = pd.Timestamp(day) + pd.Timedelta(hours=int(rng.choice(SHIFT_STARTS)))
            rows.append({"machine_id": str(machine), "product_code": p["product_code"],
                         "product_description": p["product_description"], "run_start": start,
                         "run_end": start + pd.Timedelta(hours=RUN_HOURS)})
    runs = pd.DataFrame(rows).sort_values(["run_start", "machine_id"]).reset_index(drop=True)
    runs.insert(0, "run_id", [f"R{i + 1:04d}" for i in range(len(runs))])
    return runs


def _healthy(rng, n, normal_run):
    """The healthy pattern of one run: air, gap, speed, power and tool wear per reading (arrays of n)."""
    t = np.arange(n)
    air = rng.uniform(296.5, 302.0) + rng.uniform(-0.015, 0.03) * t + rng.normal(0, 0.12, n)
    gap = np.full(n, rng.uniform(9.2, 10.8)) + rng.normal(0, 0.12, n)
    speed = rng.uniform(1380, 1750) + rng.normal(0, 40, n)
    if normal_run:   # ordinary changes: a slow stretch with a healthy gap, or a fast one
        change = rng.random()
        if change < 0.35:
            at, length = rng.integers(4, n - 8), rng.integers(3, 7)
            speed[at:at + length] = rng.uniform(1250, 1370) + rng.normal(0, 20, length)
            gap[at:at + length] = np.maximum(gap[at:at + length], 9.3)
        elif change < 0.6:
            at, length = rng.integers(4, n - 8), rng.integers(3, 7)
            speed[at:at + length] = rng.uniform(1900, 2300) + rng.normal(0, 40, length)
    power = rng.uniform(5200, 7600)
    wear0 = rng.uniform(0, 100)
    step = rng.uniform(1.2, max(1.3, min(2.6, (192 - wear0) / (n - 1))))
    wear = np.minimum(wear0 + step * t, 192.0)
    return air, gap, speed, power, wear


def _torque(power, speed, rng):
    return power / (speed * 2 * math.pi / 60) + rng.normal(0, 2.0, len(speed))


def power_w(torque, speed):
    """Power in W = torque [Nm] x rotational speed [rad/s] (rpm x 2 pi / 60)."""
    return np.asarray(torque, dtype=float) * np.asarray(speed, dtype=float) * 2 * math.pi / 60


def strain(wear, torque):
    """The overstrain measure in minNm = tool wear [min] x torque [Nm]."""
    return np.asarray(wear, dtype=float) * np.asarray(torque, dtype=float)


def rule_flags(readings):
    """{failure type: bool array}: the readings (stored values) that break the heat dissipation, power and overstrain
    rules of the module text. Tool wear has no exact rule (AI4I: the tool fails somewhere in 200-240 min)."""
    air, process = readings["air_temp_k"].to_numpy(dtype=float), readings["process_temp_k"].to_numpy(dtype=float)
    speed, torque = readings["rotational_speed_rpm"].to_numpy(dtype=float), readings["torque_nm"].to_numpy(dtype=float)
    power = power_w(torque, speed)
    return {HEAT: (np.round(process - air, 1) < HEAT_GAP_K) & (speed < HEAT_SPEED_RPM),
            POWER: (power < POWER_MIN_W) | (power > POWER_MAX_W),
            OVERSTRAIN: strain(readings["tool_wear_min"].to_numpy(dtype=float), torque) > OVERSTRAIN_LIMIT}


SERVICE = {"tool_wear": ("Tool replacement", "Tool replaced; tool wear reset, readings back to normal"),
           "heat_dissipation": ("Cooling service", "Coolant flow restored and fan cleaned; temperature gap back to "
                                "normal"),
           "power": ("Drive service", "Spindle drive and power supply checked; power back in the 3.5 - 9 kW range"),
           "overstrain": ("Feed reduction", "Tool replaced and feed rate reduced; strain back under the limit")}


def _alarm(scenario, reading):
    """The operator's text of the 'Fault flagged' event, from the first fault reading (stored values)."""
    speed, torque, wear = reading["rotational_speed_rpm"], reading["torque_nm"], reading["tool_wear_min"]
    if scenario == "tool_wear":
        return f"Operator alarm: tool wear {wear} min, over the 200 min limit"
    if scenario == "heat_dissipation":
        gap = reading["process_temp_k"] - reading["air_temp_k"]
        return f"Operator alarm: temperature gap {gap:.1f} K at {speed} rpm, heat is not carried away"
    if scenario == "power":
        kw = float(power_w(torque, speed)) / 1000
        if kw * 1000 > POWER_MAX_W:
            return f"Operator alarm: spindle power {kw:.1f} kW, over the 9 kW limit (drive overload)"
        return f"Operator alarm: spindle power {kw:.1f} kW, under the 3.5 kW minimum (the drive does not deliver)"
    return (f"Operator alarm: strain {float(strain(wear, torque)):,.0f} minNm (tool wear x torque), over the "
            f"{OVERSTRAIN_LIMIT:,} minNm limit")


def _ramp(start, ramp):
    """(reading, share) of the ramp readings before a fault: share 1/(ramp+1) ... ramp/(ramp+1)."""
    return [(k, (i + 1) / (ramp + 1)) for i, k in enumerate(range(start - ramp, start))]


def _simulate_run(run, rng):
    """(readings frame, events list) of one run, following the generation rules of the module text."""
    n = READINGS_PER_RUN
    times = [run.run_start + pd.Timedelta(minutes=READING_MINUTES * k) for k in range(n)]
    scenario = run.scenario
    air, gap, speed, power, wear = _healthy(rng, n, scenario == "normal")
    power = np.full(n, power)
    torque = None
    start = end = None
    if scenario == "tool_wear":
        power[:] = rng.uniform(4200, 5600)   # a lighter cut: the worn tool does not overstrain
        torque = _torque(power, speed, rng)
        start, length = int(rng.integers(30, 39)), int(rng.integers(4, 8))
        end = start + length - 1
        onset, wear0 = rng.uniform(198, 212), rng.uniform(60, 110)
        step = (onset - wear0) / start
        wear = wear0 + step * np.arange(n)
        wear[start:end + 1] = onset + step * 1.15 * np.arange(length)
        wear[end + 1:] = rng.uniform(0, 4) + rng.uniform(1.6, 2.6) * np.arange(n - end - 1)
        torque[start:end + 1] += np.linspace(rng.uniform(1.5, 2.5), rng.uniform(3, 4), length)
    elif scenario == "heat_dissipation":
        start, length, ramp = int(rng.integers(12, 37)), int(rng.integers(4, 8)), int(rng.integers(3, 6))
        end = start + length - 1
        gap_fault, speed_fault = rng.uniform(7.4, 8.4), rng.uniform(1230, 1370)
        gap_base, speed_base = float(np.median(gap)), float(np.median(speed))
        for k, share in _ramp(start, ramp):   # the gap shrinks and the speed drops (still normal)
            gap[k] = max(gap_base + (gap_fault - gap_base) * share + rng.normal(0, 0.08), 8.75)
            speed[k] = speed_base + (speed_fault - speed_base) * share + rng.normal(0, 15)
        gap[start:end + 1] = np.minimum(gap_fault + rng.normal(0, 0.12, length), 8.45)
        speed[start:end + 1] = np.minimum(speed_fault + rng.normal(0, 20, length), 1370)
        air[start - ramp:end + 1] += np.linspace(0.3, 1.0, end - start + ramp + 1)   # a hot surrounding
        torque = _torque(power, speed, rng)
    elif scenario == "power":
        wear = rng.uniform(0, 40) + rng.uniform(1.2, 2.4) * np.arange(n)
        start, length, ramp = int(rng.integers(12, 37)), int(rng.integers(4, 8)), int(rng.integers(3, 6))
        end = start + length - 1
        overload = bool(run.overload)
        if overload:      # the cut gets heavier at a higher speed: the drive is overloaded
            speed_fault, power_fault = rng.uniform(1750, 2050), rng.uniform(9300, 10800)
            power_edge = rng.uniform(8200, 8600)
        else:             # the drive does not deliver: low torque at an ordinary speed
            speed_fault, power_fault = rng.uniform(1450, 1700), rng.uniform(2300, 3200)
            power_edge = rng.uniform(3900, 4400)
        speed_base, power_base = float(np.median(speed)), float(power[0])
        for k, share in _ramp(start, ramp):   # the power drifts towards the limit (still normal)
            speed[k] = speed_base + (speed_fault - speed_base) * share + rng.normal(0, 15)
            power[k] = power_base + (power_edge - power_base) * share
        speed[start:end + 1] = speed_fault + rng.normal(0, 20, length)
        power[start:end + 1] = power_fault + rng.normal(0, 120, length)
        torque = _torque(power, speed, rng)
        span = slice(start - ramp, end + 1)
        omega = speed[span] * 2 * math.pi / 60
        torque[span] = power[span] / omega + rng.normal(0, 0.3, len(omega))
        fault_omega = speed[start:end + 1] * 2 * math.pi / 60
        torque[start:end + 1] = (np.maximum(torque[start:end + 1], 9250 / fault_omega) if overload
                                 else np.minimum(torque[start:end + 1], 3250 / fault_omega))
    elif scenario == "overstrain":
        start, length, ramp = int(rng.integers(20, 39)), int(rng.integers(4, 8)), int(rng.integers(3, 6))
        end = start + length - 1
        onset, step = rng.uniform(174, 184), rng.uniform(1.2, 1.6)
        wear = onset + step * (np.arange(n) - start)          # a worn tool: onset min of wear at the fault
        wear[end + 1:] = rng.uniform(0, 4) + rng.uniform(1.6, 2.6) * np.arange(n - end - 1)
        torque = _torque(power, speed, rng)
        speed_fault, speed_base = rng.uniform(1170, 1250), float(np.median(speed))
        before = start - ramp - 1
        strain_base = float(wear[before] * torque[before])
        for k, share in _ramp(start, ramp):   # the spindle slows under the load, the torque rises (still normal)
            speed[k] = speed_base + (speed_fault - speed_base) * share + rng.normal(0, 15)
            torque[k] = (strain_base + (10100 - strain_base) * share) / wear[k]
        speed[start:end + 1] = np.minimum(speed_fault + rng.normal(0, 12, length), 1260)
        fault_omega = speed[start:end + 1] * 2 * math.pi / 60
        target = rng.uniform(11700, 12600) + rng.normal(0, 100, length)
        torque[start:end + 1] = np.minimum(target / wear[start:end + 1], 8650 / fault_omega)
    if torque is None:
        torque = _torque(power, speed, rng)
    failure = np.array([NORMAL] * n, dtype=object)
    if start is not None:
        failure[start:end + 1] = FAILURE_OF[scenario]
    # every reading of another condition keeps clear of the heat, power and overstrain rules (module text)
    wear = np.clip(wear, 0, 253)
    omega = speed * 2 * math.pi / 60
    torque = np.where(failure != POWER, np.clip(torque, SAFE_POWER_W[0] / omega, SAFE_POWER_W[1] / omega), torque)
    torque = np.where(failure != OVERSTRAIN, np.minimum(torque, SAFE_STRAIN / np.maximum(wear, 1)), torque)
    gap = np.where((failure != HEAT) & (speed < HEAT_SPEED_RPM + 20), np.maximum(gap, SAFE_GAP_K), gap)
    air = np.clip(air, 295.5, 304.5)
    readings = pd.DataFrame({
        "run_id": run.run_id, "machine_id": run.machine_id, "product_code": run.product_code, "reading_time": times,
        "air_temp_k": np.round(air, 1), "process_temp_k": np.round(air + gap, 1),
        "rotational_speed_rpm": np.round(speed).astype(int), "torque_nm": np.round(np.clip(torque, 4, 77), 1),
        "tool_wear_min": np.round(wear).astype(int),
        "target": (failure != NORMAL).astype(int), "failure_type": failure.astype(str)})
    events = []
    if start is not None:
        service, outcome = SERVICE[scenario]
        events.append((times[start] + pd.Timedelta(minutes=3), "Fault flagged", _alarm(scenario, readings.iloc[start])))
        events.append((times[end] + pd.Timedelta(minutes=5), service, outcome))
    return readings, events


def simulate(days):
    """The simulated tables {machines, runs, readings, events} (DataFrames) for the run days of production_days -
    the same every time for the same days (SEED)."""
    rng = np.random.default_rng(SEED)
    machines = pd.DataFrame(MACHINES, columns=["machine_id", "machine_name", "machine_type"]).assign(simulated="Y")
    if days.empty:
        empty = {"runs": RUNS_TABLE, "readings": READINGS_TABLE, "events": EVENTS_TABLE}
        return {"machines": machines, **{k: pd.DataFrame(columns=t.column_names) for k, t in empty.items()}}
    runs = _plan_runs(days, rng)
    runs["scenario"] = _scenarios(runs, rng)
    runs["simulated"] = "Y"
    power_runs = np.flatnonzero(runs["scenario"].to_numpy() == "power")
    runs["overload"] = False                     # not a table column: which power runs are an overload (module text)
    runs.loc[power_runs[::2], "overload"] = True
    readings, events = [], []
    for run in runs.itertuples():
        frame, run_events = _simulate_run(run, rng)
        readings.append(frame)
        events += [{"run_id": run.run_id, "machine_id": run.machine_id, "event_time": when, "event_type": kind,
                    "outcome": outcome} for when, kind, outcome in run_events]
    readings = pd.concat(readings, ignore_index=True)
    readings.insert(0, "reading_id", np.arange(1, len(readings) + 1))
    events = pd.DataFrame(events, columns=["run_id", "machine_id", "event_time", "event_type", "outcome"])
    events = events.sort_values(["event_time", "run_id"]).reset_index(drop=True)
    events.insert(0, "event_id", np.arange(1, len(events) + 1))
    return {"machines": machines, "runs": runs, "readings": readings, "events": events}


def verify(sim, product_codes):
    """The dataset checks of the plan; returns the problems found ([] = all fine)."""
    problems = []
    runs, readings, events = sim["runs"], sim["readings"], sim["events"]
    machines = set(sim["machines"]["machine_id"])
    if not set(runs["product_code"]) <= set(product_codes):
        problems.append("a run has a product code that is not in dim_products")
    if not set(runs["machine_id"]) <= machines:
        problems.append("a run has an unknown machine")
    if runs["run_id"].duplicated().any():
        problems.append("a run id is used twice")
    by_run = runs.set_index("run_id")
    for frame, name in ((readings, "reading"), (events, "event")):
        known = frame["run_id"].isin(by_run.index)
        if not known.all():
            problems.append(f"a {name} has an unknown run")
            continue
        if (frame["machine_id"].to_numpy() != by_run.loc[frame["run_id"], "machine_id"].to_numpy()).any():
            problems.append(f"a {name} has another machine than its run")
    if len(readings):
        start = by_run.loc[readings["run_id"], "run_start"].to_numpy()
        end = by_run.loc[readings["run_id"], "run_end"].to_numpy()
        when = readings["reading_time"].to_numpy()
        if ((when < start) | (when >= end)).any():
            problems.append("a reading is outside its run")
        if readings.duplicated(["run_id", "reading_time"]).any() or readings["reading_id"].duplicated().any():
            problems.append("a reading is there twice")
        if ((readings["target"] == 1) != (readings["failure_type"] != NORMAL)).any():
            problems.append("target and failure_type disagree")
        if (readings["product_code"].to_numpy() != by_run.loc[readings["run_id"], "product_code"].to_numpy()).any():
            problems.append("a reading has another product than its run")
        for failure, broken in rule_flags(readings).items():   # the AI4I rules hold exactly for the labels
            labelled = (readings["failure_type"] == failure).to_numpy()
            if (labelled & ~broken).any():
                problems.append(f"a '{failure}' reading does not break its rule")
            if (broken & ~labelled).any():
                problems.append(f"a reading breaks the '{failure}' rule without that label")
    by_run_readings = dict(tuple(readings.groupby("run_id"))) if len(events) else {}
    for event in events.itertuples():
        run_readings = by_run_readings.get(event.run_id, readings.iloc[0:0])
        faults = run_readings[run_readings["target"] == 1]
        if faults.empty or event.event_time < faults["reading_time"].min():
            problems.append(f"event {event.event_id} comes before the fault of its run")
        elif event.event_type != "Fault flagged":
            later = run_readings[run_readings["reading_time"] > faults["reading_time"].max()]
            if event.event_time <= faults["reading_time"].max() or (
                    len(later) and event.event_time >= later["reading_time"].min()):
                problems.append(f"event {event.event_id} is not between the fault and the next reading")
    return problems


# ---------- the model ----------

def split_runs(runs):
    """The held-out run ids: TEST_SHARE of each scenario's runs (at least one), picked with the fixed seed."""
    rng = np.random.default_rng(SEED + 1)
    test = set()
    for _, group in runs.groupby("scenario", sort=True):
        ids = sorted(group["run_id"])
        take = max(1, int(round(len(ids) * TEST_SHARE)))
        test |= set(rng.permutation(ids)[:take])
    return test


def model_inputs(readings):
    """The model's inputs (FEATURES, a float array, one row per reading): the 5 stored readings and the 3 measures
    computed row by row from that reading only (module text) - temperature gap, power and strain."""
    values = readings[READING_COLUMNS].to_numpy(dtype=float)
    air, process, speed, torque, wear = values.T
    return np.column_stack([values, np.round(process - air, 1), power_w(torque, speed), strain(wear, torque)])


def train(readings, test_ids):
    """The Random Forest trained on the readings of the runs NOT in test_ids."""
    fit = readings[~readings["run_id"].isin(test_ids)]
    model = RandomForestClassifier(n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
                                   random_state=RANDOM_STATE, n_jobs=2)   # the same trees with any n_jobs
    return model.fit(model_inputs(fit), fit["failure_type"].to_numpy())


def score(model, readings):
    """(predicted failure type, fault probability = 1 - P(No Failure)) of every reading."""
    proba = model.predict_proba(model_inputs(readings))
    classes = list(model.classes_)
    normal = proba[:, classes.index(NORMAL)] if NORMAL in classes else np.zeros(len(readings))
    predicted = np.array(classes, dtype=object)[proba.argmax(axis=1)]
    return predicted.astype(str), np.round(1 - normal, 4)


def _pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else None


def evaluate(actual, predicted, run_ids=None):
    """The held-out result: accuracy, normal readings flagged, per fault type caught / missed / recall % and (with
    run_ids) the fault runs with at least one fault reading caught."""
    actual, predicted = np.asarray(actual), np.asarray(predicted)
    normal = actual == NORMAL
    false_flags = int((predicted[normal] != NORMAL).sum())
    out = {"test_readings": int(len(actual)), "accuracy_pct": _pct(int((actual == predicted).sum()), len(actual)),
           "normal_readings": int(normal.sum()), "false_flags": false_flags,
           "false_flag_pct": _pct(false_flags, int(normal.sum()))}
    caught_all = faults_all = 0
    for key, failure in FAULT_KEYS:
        rows = actual == failure
        caught = int((predicted[rows] == failure).sum())
        out.update({f"{key}_readings": int(rows.sum()), f"{key}_caught": caught,
                    f"{key}_missed": int(rows.sum()) - caught, f"{key}_recall_pct": _pct(caught, int(rows.sum()))})
        caught_all, faults_all = caught_all + caught, faults_all + int(rows.sum())
    out["fault_recall_pct"] = _pct(caught_all, faults_all)
    if run_ids is not None:
        runs = np.asarray(run_ids)
        fault = actual != NORMAL
        out["fault_runs"] = len(set(runs[fault]))
        out["fault_runs_caught"] = len(set(runs[fault & (actual == predicted)]))
    return out


# ---------- the scenario ----------

def _period(sim):
    runs = sim["runs"]
    return f"{day_text(runs['run_start'].min())} - {day_text(runs['run_start'].max())}" if len(runs) else ""


def trained_on(inputs, data_to, rows):
    """ml_run_log.trained_on, e.g. 'SIMULATED: 87 runs (4,176 readings) of 4 machines making FG01484, FG00542,
    FG00006 on their production days 04-Apr-2024 - 19-Oct-2026; 23 runs held out'."""
    if not rows:
        return None
    runs = {row["run_id"] for row in rows}
    held_out = {row["run_id"] for row in rows if row["in_test"] == "Y"}
    codes = ", ".join(dict.fromkeys(row["product_code"] for row in rows))
    first, last = min(row["reading_time"] for row in rows), max(row["reading_time"] for row in rows)
    fallback = production_days(inputs)[2]
    days = "on evenly spread working days" if fallback else "on their production days"
    return (f"SIMULATED: {len(runs)} runs ({len(rows):,} readings) of {len({r['machine_id'] for r in rows})} machines "
            f"making {codes} {days} {day_text(first)} - {day_text(last)}; {len(held_out)} runs held out")


def _records(frame, table):
    return [{c: row[c] for c in table.column_names} for row in frame.to_dict("records")]


def run(inputs, data_to, run_at, save_csv):
    products, days, fallback = production_days(inputs)
    metric = "fault recall % (held-out runs)"
    if products.empty:
        return {t: [] for t in TABLES}, (metric, None), ["none of the products " + ", ".join(PRODUCT_CODES)
                                                         + " is in dim_products - nothing simulated"]
    sim = simulate(days)
    problems = verify(sim, set(products["product_code"]))
    if problems:
        raise ValueError("The simulated maintenance data failed its checks: " + "; ".join(problems))
    runs, readings = sim["runs"], sim["readings"]
    test_ids = split_runs(runs)
    model = train(readings, test_ids)
    predicted, probability = score(model, readings)
    held_out = readings["run_id"].isin(test_ids).to_numpy()
    result = evaluate(readings["failure_type"].to_numpy()[held_out], predicted[held_out],
                      readings["run_id"].to_numpy()[held_out])
    save_csv(readings.drop(columns=["reading_id"]), "maintenance_readings.csv")

    scores = readings[["reading_id", "run_id", "machine_id", "product_code", "reading_time"]].copy()
    scores["predicted_failure_type"] = predicted
    scores["fault_probability"] = probability
    scores["flagged"] = np.where(predicted != NORMAL, "Y", "N")
    scores["actual_failure_type"] = readings["failure_type"]
    scores["in_test"] = np.where(held_out, "Y", "N")
    scores["model"] = MODEL_NAME
    scores["run_at"] = run_at
    model_row = {"model": MODEL_NAME, "chosen": "Y", "features": ", ".join(FEATURES),
                 "train_runs": int(len(runs) - len(test_ids)), "test_runs": len(test_ids), **result, "run_at": run_at}
    save_csv(pd.DataFrame([model_row]).drop(columns=["run_at"]), "maintenance_model.csv")

    results = {SCORES_TABLE: _records(scores, SCORES_TABLE), MODELS_TABLE: [model_row],
               MACHINES_TABLE: _records(sim["machines"], MACHINES_TABLE), RUNS_TABLE: _records(runs, RUNS_TABLE),
               READINGS_TABLE: _records(readings, READINGS_TABLE), EVENTS_TABLE: _records(sim["events"], EVENTS_TABLE)}
    counts = runs["scenario"].value_counts()
    summary = [
        f"SIMULATED: {len(sim['machines'])} machines, {len(runs)} runs ({_period(sim)}; "
        + ", ".join(f"{s.replace('_', ' ')} {counts.get(s, 0)}" for s in SCENARIOS)
        + f"), {len(readings):,} readings, {len(sim['events'])} events"
        + (f"; fallback days (no production days) for {', '.join(fallback)}" if fallback else
           "; run days = the products' Production receipt days in the stock ledger"),
        f"{MODEL_NAME} on {len(runs) - len(test_ids)} runs, {len(test_ids)} whole runs held out "
        f"({result['test_readings']} readings): accuracy {result['accuracy_pct']} %, "
        + ", ".join(f"{key.replace('_', ' ')} {result[f'{key}_caught']}/{result[f'{key}_readings']} caught"
                    for key, _ in FAULT_KEYS)
        + f", normal readings flagged {result['false_flags']}/{result['normal_readings']} "
        f"({result['false_flag_pct']} %); fault runs caught {result['fault_runs_caught']}/{result['fault_runs']}",
    ]
    return results, (metric, result["fault_recall_pct"]), summary
