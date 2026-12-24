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

15-Dec - unusual readings, a fault nobody taught the model, and the technicians' reviews:
- Added runs: after the original runs (which stay exactly the same: own random numbers EXTRA_SEED, ids R0088 ... after
  them, reading and event ids after theirs) EXTRA_RUNS = 10 'bearing' runs and 4 more 'normal' runs, each on a run day
  of its product on a machine and shift still free that day. Per scenario the earlier half (in time) is the REVIEW
  POOL (in_test 'N': no model trains on it - the technician reviews its alarms), the later half is held out ('Y').
  * bearing (failure_type 'Bearing Fault', spindle bearing / lubrication wear): from reading 12-36 over 3-5 readings
    (labelled normal) friction heats the spindle - the process-air gap rises to 12.5-15 K (normal 9.2-10.8; the heat
    dissipation fault is the opposite, a gap under 8.6 K) and the torque by 3-6 Nm at the same speed, with a small
    speed wobble; then 5-8 readings are labelled 'Bearing Fault'; 'Fault flagged' 3 minutes after the first, 'Bearing
    service' 5 minutes after the last; then normal again. It breaks none of the 4 rules (verify checks the margins).
- The base Random Forest is trained, tested and stored exactly as before on the ORIGINAL runs only (its
  ml_maintenance_models row does not change); it also scores the added runs (ml_maintenance_scores) - it can only
  call a bearing reading 'No Failure' or a fault it knows.
- Isolation Forest (ISOLATION_NAME, unsupervised): learns from the readings the log calls normal ('No Failure') of
  the Random Forest's training runs (+ readings reviewed as false alarms), the 8 FEATURES standardised; 500 trees,
  each on all those readings and ONE input (max_features=1), random_state fixed. One input per tree because a far
  reading on one input (the bearing's temperature gap) is otherwise averaged away by the 7 normal ones; the setting
  was picked on the known faults of the TRAINING runs (all readings + 1 input caught the most of them at the same
  false alarm rate), never on the bearing runs. anomaly_score = -score_samples (higher = more unusual). An Isolation
  Forest cannot rank a value beyond the training range above the most extreme normal reading, so a bearing reading is
  only as unusual as the edge of the normal data - its numbers on the bearing fault are modest (the summary says).
  * Alarm levels (ALARM_LEVELS): thresholds = the 95 / 97.5 / 99 / 99.5 / 99.9th percentile of the normal training
    readings' scores; unusual = score above it; 'Balanced' (99) is the chosen one. Per level its held-out result.
  * Limit 1 (cause): top_input = the FEATURE furthest from the normal training median in interquartile ranges;
    deviation_pct = (value - median) / median x 100.
  * Limit 2 (false alarms): an alarm = REPEAT_NEEDED (3) or more unusual readings in a row in one run.
  * Combined status: a named fault -> 'Known fault'; else unusual -> 'Unknown problem'; else 'Normal'.
- Limit 3 (reviews, inputs['maintenance_reviews'], from the app database through run_ml): a 'confirmed' review gives
  its readings (run, first..last reading id) the cause as label; a cause with MIN_CAUSE_READINGS (8)+ readings is
  learned by a second model 'Random Forest + reviews' (the base training readings + those readings, same settings),
  tested on ALL held-out runs (a held-out bearing reading named with a learned cause counts as right) - an extra
  ml_maintenance_models row, chosen 'N'; its learned cause names readings the base model calls 'No Failure'
  (named_fault). A 'false_alarm' review adds its readings to the Isolation Forest's normal readings. Reviews on
  held-out runs are not learned (the test stays fair).

24-Dec - filled blocks (owner: the page shows 14-day steps, so every step needs a run):
- After the runs above (which stay exactly the same: own random numbers FILL_SEED, run, reading and event ids after
  theirs) _plan_fill_runs adds runs (batch 'filled') until each machine has 1 or 2 runs (drawn, FILL_TWO_SHARE) in
  every 14-day block. The blocks are fixed: BLOCK_DAYS days each, counted from Monday 01-Apr-2024 (BLOCK_START);
  portal/maintenance_machines.py uses the same ones. Filled are the complete blocks from the machine's OWN first run
  (so the newer machine of a type stays the newer one) up to the last run of the data - never a run after it.
- Day and shift: a free 8-hour slot of the machine, Monday - Saturday, at best on a day without another run of it:
  first the production receipt days of the 3 products in that block, else another working day with the product whose
  turn it is (the least made on that machine); 06:00 or 14:00, and only when no such day has one of them free the
  night shift at 22:00.
- Busy times (inputs['machine_busy'], sim_operation_logs of ml/production_demo.py when it was run): the production
  orders keep MC01 / MC02 busy on most day shifts, and a run never overlaps one of them (rule 4 of production_demo's
  verify). A block in which such a machine has no free 8 hours stays without a run - said in the summary.
- Scenarios: each machine deals its new runs the scenarios of its own runs above, shuffled again each time they are
  used up - so its kinds of faults stay as they were; how MANY of them are fault runs follows the machine's age
  (next note).
- No model learns from the filled runs and they are not part of the held-out test (in_test 'N'), so the model, alarm
  level and threshold rows and every score of the earlier readings do not change; the summary says how the Random
  Forest does on them (runs it never saw).

24-Dec - the older machine of a type has more fault runs than the newer one (owner: as in a real plant):
- Why: the scenarios were spread evenly by chance, so the page (portal/maintenance_machines.py, newer vs older) showed
  the NEWER machine with more flagged runs than the older one (turning centres MC01 older 42 of 91 runs, MC02 newer
  52 of 88; machining centres MC04 older 50 of 96, MC03 newer 54 of 95).
- Older / newer (machine_ages) is decided as the page does: within a machine type the machine whose first run is
  later is the newer one (a tie: the higher machine id), every other one older; a type with one machine has no age
  and keeps the dealt scenarios. The first runs are those of the original runs, which do not move.
- Only the FILLED runs change (_age_scenarios, own random numbers AGE_SEED, so the filled runs keep their days,
  shifts and products): the share of a machine's filled runs with a fault follows AGE_FAULT_SHARE - a straight line
  from the data's first run day to its last: older 0.54 -> 0.80, newer 0.22 -> 0.40 (wear grows slowly with age: a
  mild drift up, no jump; the older machine is ahead from the start because it was not new on the first day).
  The original and the 15-Dec runs stay as they were (about half of them fault runs on every machine), so over
  all its runs the model flags a little over half of the older machine's runs (MC01 47 of 91, MC04 52 of 96) and
  about a third of the newer one's (MC02 31 of 88, MC03 33 of 95); in the last year 62 % / 54 % against 29 % / 36 %.
  (A bearing run counts as a fault run here, but the Random Forest - never taught it - flags few of them.)
  In time order, per AGE_CHUNK (6) runs: the faults wanted = the sum of the runs' shares (the rest is carried to
  the next chunk), on runs drawn within the chunk; such a run keeps the fault it was dealt or, dealt 'normal',
  takes the next of the machine's own fault kinds (each kind of its runs above once, shuffled again when used up -
  so every fault type, the never-taught bearing fault included, keeps enough runs on every machine); every other
  filled run is 'normal'.
- verify: of two machines of a type the older has the higher share of fault runs, over all runs and over the last
  AGE_YEAR_BLOCKS (26) complete 14-day blocks (the page's forecast year) - checked when both have AGE_MIN_RUNS runs.
- As before no model learns from the filled runs: the model, alarm level and threshold rows and every score of the
  earlier readings are the same as before this change.
"""
import math
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier

from .db import MlTable, day_text

SCENARIO = "maintenance"
SEED = 20261209
RANDOM_STATE = 42
# 22-Dec: FG01116 (Procon pump) and FG01656 (trochoid pump) replace FG01484 and FG00542, whose categories are
# no longer loaded (loader/load_gold.py EXCLUDED_CATEGORIES); both have 27 - 28 production days like the old ones.
PRODUCT_CODES = ("FG01116", "FG01656", "FG00006")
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
# 15-Dec: a fault the Random Forest is never taught, the added runs, the Isolation Forest and the reviews (module text)
BEARING = "Bearing Fault"
UNKNOWN_FAILURE_OF = {"bearing": BEARING}          # NOT in FAILURE_OF: the Random Forest never learns it
ALL_FAILURE_OF = {**FAILURE_OF, **UNKNOWN_FAILURE_OF}
EXTRA_SEED = SEED + 1                              # the added runs' own random numbers (the 87 runs stay the same)
EXTRA_RUNS = (("bearing", 10), ("normal", 4))      # added after the original runs, half review pool / half held out
ISOLATION_NAME = "Isolation Forest"
REVIEWS_MODEL_NAME = "Random Forest + reviews"
REPEAT_NEEDED = 3                                  # an alarm = this many unusual readings in a row in one run
ALARM_LEVELS = (("Very sensitive", 95.0), ("Sensitive", 97.5), ("Balanced", 99.0), ("Strict", 99.5),
                ("Very strict", 99.9))             # percentiles of the training-normal anomaly scores
CHOSEN_LEVEL = "Balanced"
# 24-Dec: the 14-day blocks and the runs that fill them (module text)
BLOCK_START = pd.Timestamp("2024-04-01")           # a Monday; portal/maintenance_machines.py has the same blocks
BLOCK_DAYS = 14
FILL_SEED = SEED + 2                               # the filled runs' own random numbers (every earlier run stays)
FILL_TWO_SHARE = 0.5                               # the share of blocks with 2 runs, the others 1
NIGHT_SHIFT = 22                                   # only for a filled run without a free day shift
# 24-Dec: the older machine of a type has more fault runs (module text): the share of FILLED runs with a fault at the
# data's first run day -> at its last
AGE_SEED = SEED + 3                                # own random numbers (the filled runs' days and shifts stay)
AGE_FAULT_SHARE = {"older": (0.54, 0.80), "newer": (0.22, 0.40)}
AGE_CHUNK = 6                                      # filled runs (in time order) the wanted faults are counted over
AGE_YEAR_BLOCKS = 26                               # the page's forecast year (portal/maintenance_machines.py)
AGE_MIN_RUNS = 40                                  # verify compares older / newer from this many runs each
MIN_CAUSE_READINGS = 8                             # a confirmed cause with this many readings is learned
FEATURE_LABELS = {"air_temp_k": "Air temperature", "process_temp_k": "Process temperature",
                  "rotational_speed_rpm": "Speed", "torque_nm": "Torque", "tool_wear_min": "Tool wear",
                  "temp_gap_k": "Temperature gap", "power_w": "Power", "strain_minnm": "Strain"}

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
    "the product had a real Production receipt in fact_stock_ledger (24-Dec: the runs that fill the 14-day blocks may "
    "be on another working day). product_code -> dim_products.product_code. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("run_id", "VARCHAR(10) NOT NULL", "Run id, e.g. 'R0001' (in time order within the original, the 15-Dec and the 24-Dec runs)."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id: the machine of the run."),
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code of the real finished good made, e.g. 'FG01116' (-> dim_products.product_code)."),
    ("product_description", "VARCHAR(255)", "Its item description from dim_products, e.g. 'Procon Pump PR-317-3A 7.5kW (415V 50Hz)'."),
    ("run_start", "DATETIME NOT NULL", "Start of the run (local time; 06:00 or 14:00, 24-Dec: some at 22:00)."),
    ("run_end", "DATETIME NOT NULL", "End of the run (run_start + 8 hours)."),
    ("scenario", "VARCHAR(20) NOT NULL", "What the simulation put in the run: 'normal', 'tool_wear' (a tool wear fault, then a tool replacement), 'heat_dissipation' (a heat dissipation fault, then a cooling service), 'power' (a power fault, then a drive service), 'overstrain' (an overstrain fault, then a feed reduction) or, 15-Dec, 'bearing' (a spindle bearing fault the model was never taught, then a bearing service; runs R0088 ... added after the original runs)."),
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
    ("failure_type", "VARCHAR(30) NOT NULL", "The simulated condition: 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure', 'Overstrain Failure' or (15-Dec) 'Bearing Fault' (spindle bearing wear: temperature gap 12.5 - 15 K and torque up, breaking none of the 4 rules - the Random Forest is never taught it)."),
], primary_key=["reading_id"], indexes=["run_id", "machine_id", "reading_time"])

EVENTS_TABLE = MlTable("sim_machine_events", (
    "SIMULATED machine events (demo data): an operator's fault alarm and the service that fixed it, per run. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("event_id", "INT NOT NULL", "Event number, 1 ... (in time order within the original, the 15-Dec and the 24-Dec runs)."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id."),
    ("event_time", "DATETIME NOT NULL", "When it happened (local time)."),
    ("event_type", "VARCHAR(30) NOT NULL", "'Fault flagged' (operator alarm), then the service: 'Tool replacement' (tool wear), 'Cooling service' (heat dissipation), 'Drive service' (power), 'Feed reduction' (overstrain) or 'Bearing service' (bearing fault, 15-Dec)."),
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
    ("actual_failure_type", "VARCHAR(30) NOT NULL", "The simulated actual condition (sim_machine_readings.failure_type); 'Bearing Fault' = a fault the model was never taught, so it can only call it 'No Failure' or another fault."),
    ("in_test", "CHAR(1) NOT NULL", "'Y' = the reading's run was held out (the model never saw it in training); 'N' = a training run or (15-Dec) a review-pool run of the added runs (not trained on either)."),
    ("model", "VARCHAR(40)", "The model that judged it, e.g. 'Random Forest'."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["reading_id"], indexes=["run_id", "machine_id", "reading_time"])

MODELS_TABLE = MlTable("ml_maintenance_models", (
    "How accurate the predictive maintenance model is (ML on SIMULATED readings): its result on the readings of "
    "whole runs held out from training - per fault type caught / missed / recall %, normal readings wrongly flagged "
    "and accuracy. chosen = 'Y' for the model used in ml_maintenance_scores (its row never changes with reviews); "
    "15-Dec: an extra row 'Random Forest + reviews' (chosen 'N') when technicians confirmed causes on alarms - "
    "tested on ALL held-out runs (the original ones and the added ones). Made by ml/run_ml.py."), [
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
    ("learned_causes", "TEXT", "Only the 'Random Forest + reviews' row (15-Dec): the causes technicians confirmed on alarms that it learned (comma list, e.g. 'Bearing wear'); NULL for the base model."),
    ("unknown_named_pct", "DECIMAL(6,2)", "Only the 'Random Forest + reviews' row: % of the held-out readings with the never-taught 'Bearing Fault' it names with a learned cause; NULL for the base model."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["model"])

_LEVEL_TEXT = "'Very sensitive' (95th percentile), 'Sensitive' (97.5), 'Balanced' (99), 'Strict' (99.5) or 'Very strict' (99.9)"

ANOMALY_SCORES_TABLE = MlTable("ml_maintenance_anomaly_scores", (
    "Unusual machine readings (Isolation Forest, ML on SIMULATED readings, 15-Dec): one row per reading of "
    "sim_machine_readings - how unusual it is compared with the readings the maintenance log calls normal, whether "
    "it is part of an alarm (3 or more unusual readings in a row), the combined status with the Random Forest and "
    "the input furthest from normal. Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("reading_id", "INT NOT NULL", "-> sim_machine_readings.reading_id."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id."),
    ("reading_time", "DATETIME NOT NULL", "When the reading was taken (local time)."),
    ("anomaly_score", "DECIMAL(8,4)", "Isolation Forest anomaly score between 0 and 1 (most readings about 0.4 - 0.6): higher = more unusual than the normal training readings."),
    ("unusual", "CHAR(1) NOT NULL", "'Y' = anomaly_score above the threshold of the chosen alarm level (ml_maintenance_alarm_levels.chosen = 'Y'); 'N' = within normal."),
    ("alarm", "CHAR(1) NOT NULL", "'Y' = part of an alarm: 3 or more unusual readings in a row in the run (ml_maintenance_alarms); 'N' = not."),
    ("status", "VARCHAR(20) NOT NULL", "Combined status: 'Known fault' (a model names a fault), 'Unknown problem' (no named fault but unusual) or 'Normal'."),
    ("named_fault", "VARCHAR(80) NOT NULL", "The fault the Random Forest names (or, after reviews, a cause the 'Random Forest + reviews' model learned), else 'No Failure'."),
    ("top_input", "VARCHAR(30)", "The input furthest from normal (largest distance from the training-normal median in interquartile ranges): a model input column, e.g. 'temp_gap_k', 'torque_nm'."),
    ("top_input_label", "VARCHAR(40)", "top_input in plain words, e.g. 'Temperature gap', 'Torque', 'Power', 'Strain'."),
    ("top_input_value", "DECIMAL(12,2)", "The reading's value of top_input (K, rpm, Nm, min, W or minNm)."),
    ("normal_value", "DECIMAL(12,2)", "The median of top_input over the normal training readings."),
    ("deviation_pct", "DECIMAL(8,1)", "(top_input_value - normal_value) / normal_value x 100, signed: +30.0 = 30 % above normal (ALREADY a percent)."),
    ("in_test", "CHAR(1) NOT NULL", "'Y' = a held-out run (neither model saw it); 'N' = a training run or a review-pool run."),
    ("model", "VARCHAR(40)", "'Isolation Forest'."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["reading_id"], indexes=["run_id", "machine_id", "reading_time"])

ALARMS_TABLE = MlTable("ml_maintenance_alarms", (
    "Machine alarms (Isolation Forest, ML on SIMULATED readings, 15-Dec): one row per alarm = 3 or more unusual "
    "readings in a row in one run at the chosen alarm level - what was furthest from normal, the fault a model "
    "names and the simulated truth. A technician can review an 'Unknown problem' alarm in the app. "
    "Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("alarm_id", "VARCHAR(40) NOT NULL", "Alarm id: 'A-' + run id + '-' + first reading id, e.g. 'A-R0090-4321'."),
    ("run_id", "VARCHAR(10) NOT NULL", "-> sim_production_runs.run_id."),
    ("machine_id", "VARCHAR(10) NOT NULL", "-> sim_machines.machine_id."),
    ("first_reading_id", "INT NOT NULL", "-> sim_machine_readings.reading_id of the first reading of the alarm."),
    ("last_reading_id", "INT NOT NULL", "-> sim_machine_readings.reading_id of the last reading of the alarm."),
    ("start_time", "DATETIME NOT NULL", "Time of the first reading of the alarm."),
    ("end_time", "DATETIME NOT NULL", "Time of the last reading of the alarm."),
    ("readings", "INT NOT NULL", "Unusual readings in a row (3 or more)."),
    ("top_input", "VARCHAR(30)", "The input furthest from normal at the alarm's most unusual reading, e.g. 'temp_gap_k'."),
    ("top_input_label", "VARCHAR(40)", "top_input in plain words, e.g. 'Temperature gap'."),
    ("deviation_pct", "DECIMAL(8,1)", "How far top_input was from normal at that reading, signed % (ALREADY a percent)."),
    ("max_anomaly_score", "DECIMAL(8,4)", "The highest anomaly score of the alarm's readings."),
    ("named_fault", "VARCHAR(80) NOT NULL", "The fault named most often on the alarm's readings ('No Failure' = no model names one)."),
    ("status", "VARCHAR(20) NOT NULL", "'Known fault' (named_fault is a fault) or 'Unknown problem' (unusual, but no model names it - a technician should review it)."),
    ("actual_failure_type", "VARCHAR(30) NOT NULL", "The simulated actual condition seen most on the alarm's readings (a fault before 'No Failure'): the truth of the demo, not known to a real plant."),
    ("in_test", "CHAR(1) NOT NULL", "'Y' = a held-out run; 'N' = a training run or a review-pool run."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["alarm_id"], indexes=["run_id", "machine_id"])

ALARM_LEVELS_TABLE = MlTable("ml_maintenance_alarm_levels", (
    "Alarm levels of the Isolation Forest (ML on SIMULATED readings, 15-Dec): one row per level - its threshold "
    "(a percentile of the normal training readings' anomaly scores) and its result on the held-out runs: readings "
    "flagged unusual (known faults, the never-taught 'Bearing Fault', normal readings = false alarms) and runs with "
    "an alarm (3 unusual readings in a row). chosen = 'Y' for the level used in ml_maintenance_anomaly_scores and "
    "ml_maintenance_alarms. Made by ml/run_ml.py (ml/maintenance.py)."), [
    ("level", "VARCHAR(20) NOT NULL", "Level name: " + _LEVEL_TEXT + "."),
    ("percentile", "DECIMAL(5,2) NOT NULL", "Percentile of the normal training readings' anomaly scores used as threshold, e.g. 99.00."),
    ("threshold", "DECIMAL(8,4) NOT NULL", "Anomaly score above which a reading is unusual."),
    ("chosen", "CHAR(1) NOT NULL", "'Y' = the level used for the unusual / alarm columns ('Balanced'); 'N' = another level, for comparison."),
    ("trained_on_readings", "INT", "Readings the Isolation Forest learned from: the normal readings ('No Failure') of the Random Forest's training runs plus readings technicians reviewed as false alarms."),
    ("repeat_needed", "INT", "Unusual readings in a row that make an alarm (3)."),
    ("fault_readings", "INT", "Held-out readings with one of the 4 known faults."),
    ("fault_readings_unusual", "INT", "Of those, flagged unusual."),
    ("unknown_readings", "INT", "Held-out readings with the never-taught 'Bearing Fault'."),
    ("unknown_readings_unusual", "INT", "Of those, flagged unusual."),
    ("normal_readings", "INT", "Held-out normal readings ('No Failure')."),
    ("normal_readings_unusual", "INT", "Of those, flagged unusual (false alarms)."),
    ("false_alarm_pct", "DECIMAL(6,2)", "normal_readings_unusual / normal_readings, %: how often a normal reading is flagged (ALREADY a percent)."),
    ("unusual_caught_pct", "DECIMAL(6,2)", "fault_readings_unusual / fault_readings, %: known fault readings flagged (the 4 known faults only; the Bearing Fault is unknown_readings_unusual)."),
    ("fault_runs", "INT", "Held-out runs with a known fault."),
    ("fault_runs_alarmed", "INT", "Of those, runs with an alarm on at least one fault reading."),
    ("unknown_runs", "INT", "Held-out runs with a 'Bearing Fault'."),
    ("unknown_runs_alarmed", "INT", "Of those, runs with an alarm on at least one fault reading."),
    ("normal_runs", "INT", "Held-out runs without a fault (scenario 'normal')."),
    ("normal_runs_alarmed", "INT", "Of those, runs with an alarm (a false alarm)."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["level"])

TABLE = SCORES_TABLE      # the scenario's main table (ml_run_log.result_table)
SIM_TABLES = [MACHINES_TABLE, RUNS_TABLE, READINGS_TABLE, EVENTS_TABLE]
ANOMALY_TABLES = [ANOMALY_SCORES_TABLE, ALARMS_TABLE, ALARM_LEVELS_TABLE]
TABLES = [SCORES_TABLE, MODELS_TABLE, *ANOMALY_TABLES, *SIM_TABLES]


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
           "overstrain": ("Feed reduction", "Tool replaced and feed rate reduced; strain back under the limit"),
           "bearing": ("Bearing service", "Spindle bearing replaced and re-lubricated; temperature gap and torque "
                       "back to normal")}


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
    if scenario == "bearing":
        gap = reading["process_temp_k"] - reading["air_temp_k"]
        return (f"Operator alarm: spindle running hot and noisy - temperature gap {gap:.1f} K, torque {torque} Nm "
                f"at {speed} rpm (no limit broken)")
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
    elif scenario == "bearing":   # 15-Dec: spindle bearing wear - friction heats the spindle, the torque rises
        start, length, ramp = int(rng.integers(12, 37)), int(rng.integers(5, 9)), int(rng.integers(3, 6))
        end = start + length - 1
        gap_fault, torque_up = rng.uniform(12.5, 15.0), rng.uniform(3.0, 6.0)
        gap_base = float(np.median(gap))
        torque = _torque(power, speed, rng)
        for k, share in _ramp(start, ramp):   # the gap and the torque creep up (still labelled normal)
            gap[k] = gap_base + (gap_fault - gap_base) * share + rng.normal(0, 0.1)
            torque[k] += torque_up * share
        gap[start:end + 1] = gap_fault + rng.normal(0, 0.25, length)
        torque[start:end + 1] += torque_up + rng.normal(0, 0.5, length)
        span = slice(start - ramp, end + 1)
        speed[span] += rng.uniform(20, 40) * np.sin(np.arange(end - start + ramp + 1) * 1.7)   # a small wobble
    if torque is None:
        torque = _torque(power, speed, rng)
    failure = np.array([NORMAL] * n, dtype=object)
    if start is not None:
        failure[start:end + 1] = ALL_FAILURE_OF[scenario]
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


def _plan_extra_runs(days, runs, rng):
    """15-Dec: the added runs (EXTRA_RUNS) on the products' run days, on a machine and shift still free that day: the
    products and machines take turns per scenario so each gets some; ids after the original runs, in time order; per
    scenario the earlier half (in time) is the review pool (batch 'review_pool'), the later half held out."""
    machine_ids = [m[0] for m in MACHINES]
    codes = list(dict.fromkeys(days["product_code"]))
    taken = set(zip(runs["machine_id"], runs["run_start"]))
    used_days = set()
    rows = []
    for scenario, count in EXTRA_RUNS:
        machine_turn, product_turn = list(rng.permutation(machine_ids)), list(rng.permutation(codes))
        for i in range(count):
            code = product_turn[i % len(product_turn)]
            mine = days[days["product_code"] == code].reset_index(drop=True)
            order = [k for k in rng.permutation(len(mine)) if (code, mine.loc[k, "day"]) not in used_days]
            order += [k for k in range(len(mine)) if k not in order]   # every day used once: a day again
            wanted = machine_turn[i % len(machine_turn)]
            machines = [wanted] + [m for m in machine_ids if m != wanted]
            for k in order:
                p = mine.loc[k]
                shifts = list(rng.permutation(SHIFT_STARTS))
                slot = next(((m, pd.Timestamp(p["day"]) + pd.Timedelta(hours=int(h))) for m in machines for h in shifts
                             if (m, pd.Timestamp(p["day"]) + pd.Timedelta(hours=int(h))) not in taken), None)
                if slot is None:
                    continue
                taken.add(slot)
                used_days.add((code, p["day"]))
                rows.append({"machine_id": str(slot[0]), "product_code": code,
                             "product_description": p["product_description"], "run_start": slot[1],
                             "run_end": slot[1] + pd.Timedelta(hours=RUN_HOURS), "scenario": scenario})
                break
    columns = ["machine_id", "product_code", "product_description", "run_start", "run_end", "scenario"]
    extra = pd.DataFrame(rows, columns=columns).sort_values(["run_start", "machine_id"]).reset_index(drop=True)
    extra.insert(0, "run_id", [f"R{len(runs) + i + 1:04d}" for i in range(len(extra))])
    extra["simulated"], extra["overload"], extra["batch"] = "Y", False, "held_out"
    for scenario, _ in EXTRA_RUNS:
        mine = extra.index[extra["scenario"] == scenario]
        extra.loc[mine[:len(mine) // 2], "batch"] = "review_pool"
    return extra


def block_of(when):
    """The number of the 14-day block a time is in (0 = the 14 days from BLOCK_START)."""
    return (pd.Timestamp(when) - BLOCK_START).days // BLOCK_DAYS


def _spans(busy, runs):
    """{machine_id: [(start, end)]} of the production operations (busy: machine_id, busy_from, busy_to) and runs."""
    spans = {m[0]: [] for m in MACHINES}
    for frame, start, end in ((busy, "busy_from", "busy_to"), (runs, "run_start", "run_end")):
        if frame is None or not len(frame):
            continue
        for machine, a, b in zip(frame["machine_id"], pd.to_datetime(frame[start]), pd.to_datetime(frame[end])):
            spans.setdefault(machine, []).append((a, b))
    return spans


def fill_blocks(runs):
    """{machine_id: range of block numbers} to fill: from the block of the machine's first run to the last block
    that is complete on the day of the last run of the data."""
    first = runs.groupby("machine_id")["run_start"].min()
    last_day = runs["run_start"].max().normalize()
    complete = block_of(last_day + pd.Timedelta(days=1))          # the blocks before this one are complete
    return {m: range(block_of(first[m]), complete) for m in sorted(first.index)}


def machine_ages(runs):
    """{machine_id: 'older' | 'newer'} as the page decides it (portal/maintenance_machines.py): within a machine type
    the machine whose first run is the latest is the newer one (a tie: the higher id), the others older; a machine
    without a run and a type with one machine with runs are left out."""
    first = runs.groupby("machine_id")["run_start"].min()
    ages = {}
    for kind in dict.fromkeys(m[2] for m in MACHINES):
        order = sorted((first[m[0]], m[0]) for m in MACHINES if m[2] == kind and m[0] in first.index)
        if len(order) >= 2:
            ages.update({machine: "older" for _, machine in order})
            ages[order[-1][1]] = "newer"
    return ages


def _age_scenarios(planned, own, share, first_day, last_day, rng):
    """24-Dec (module text): how many of a machine's filled runs (planned: in time order, each with the scenario it
    was dealt) are fault runs follows its age - share = (at first_day, at last_day), a straight line between them.
    own = the scenarios of the machine's runs so far (its fault kinds)."""
    kinds = np.array(sorted({s for s in own if s != "normal"}), dtype=object)   # each of its fault kinds once
    if not len(kinds):
        return
    span = max((last_day - first_day).days, 1)
    deck, carry = [], 0.0
    for at in range(0, len(planned), AGE_CHUNK):
        chunk = planned[at:at + AGE_CHUNK]
        wanted = carry + sum(share[0] + (share[1] - share[0]) * (row["run_start"].normalize() - first_day).days / span
                             for row in chunk)
        faults = max(0, min(len(chunk), int(wanted)))
        carry = wanted - faults
        hit = {int(i) for i in rng.permutation(len(chunk))[:faults]}
        for i, row in enumerate(chunk):
            if i not in hit:
                row["scenario"] = "normal"
            elif row["scenario"] == "normal":
                if not deck:                                      # the machine's own fault kinds, shuffled again
                    deck = [str(s) for s in rng.permutation(kinds)]
                row["scenario"] = deck.pop()


def fault_share(runs, machine, blocks=None):
    """The share of a machine's runs with a fault scenario; blocks = (first, last): only the runs in those blocks."""
    mine = runs[runs["machine_id"] == machine]
    if blocks is not None:
        at = mine["run_start"].map(block_of)
        mine = mine[(at >= blocks[0]) & (at <= blocks[1])]
    return float((mine["scenario"] != "normal").mean()) if len(mine) else 0.0


def _plan_fill_runs(days, runs, busy, rng):
    """24-Dec: the runs that fill the 14-day blocks (module text), ids after the runs so far, in time order."""
    ages, rng_age = machine_ages(runs), np.random.default_rng(AGE_SEED)
    first_day, last_day = runs["run_start"].min().normalize(), runs["run_start"].max().normalize()
    receipts = {}
    for p in days.itertuples():
        receipts.setdefault(pd.Timestamp(p.day), []).append(p.product_code)
    names = dict(zip(days["product_code"], days["product_description"]))
    last_end = runs["run_end"].max()
    length = pd.Timedelta(hours=RUN_HOURS)
    spans = _spans(busy, runs)
    rows = []
    for machine, blocks in fill_blocks(runs).items():
        mine = runs[runs["machine_id"] == machine]
        first_run = mine["run_start"].min()
        made = Counter({code: 0 for code in names})
        made.update(mine["product_code"])
        have = Counter(block_of(t) for t in mine["run_start"])
        planned = []
        for block in blocks:
            wanted = 2 if rng.random() < FILL_TWO_SHARE else 1
            start = BLOCK_START + pd.Timedelta(days=BLOCK_DAYS * block)
            near = [s for s in spans[machine] if s[0] < start + pd.Timedelta(days=BLOCK_DAYS + 1) and s[1] > start]
            used = {t.normalize() for t in mine["run_start"] if block_of(t) == block}
            workdays = [d for d in pd.date_range(start, periods=BLOCK_DAYS) if d.weekday() < 6]
            for _ in range(wanted - have[block]):
                slots = []
                for d in rng.permutation(np.array(workdays, dtype=object)):
                    for hour in (*(int(h) for h in rng.permutation(SHIFT_STARTS)), NIGHT_SHIFT):
                        a = d + pd.Timedelta(hours=hour)
                        if a >= first_run and a + length <= last_end and not any(
                                x < a + length and a < y for x, y in near):
                            slots.append((d in used, d not in receipts, hour == NIGHT_SHIFT, len(slots), d, a))
                if not slots:
                    break                                         # the machine is busy all 14 days
                *_, d, a = min(slots, key=lambda s: s[:4])
                code = min(receipts.get(d) or names, key=lambda c: (made[c], c))
                made[code] += 1
                used.add(d)
                near.append((a, a + length))
                planned.append({"machine_id": machine, "product_code": code, "product_description": names[code],
                                "run_start": a, "run_end": a + length})
        planned.sort(key=lambda r: r["run_start"])
        deck = []
        for row in planned:
            if not deck:                                          # the machine's own mix, shuffled again
                deck = [str(s) for s in rng.permutation(mine["scenario"].to_numpy(dtype=object))]
            row["scenario"] = deck.pop()
        if machine in ages:                                       # 24-Dec: the older machine has more fault runs
            _age_scenarios(planned, list(mine["scenario"]), AGE_FAULT_SHARE[ages[machine]], first_day, last_day,
                           rng_age)
        rows += planned
    columns = ["machine_id", "product_code", "product_description", "run_start", "run_end", "scenario"]
    fill = pd.DataFrame(rows, columns=columns).sort_values(["run_start", "machine_id"]).reset_index(drop=True)
    fill.insert(0, "run_id", [f"R{len(runs) + i + 1:04d}" for i in range(len(fill))])
    fill["simulated"], fill["overload"], fill["batch"] = "Y", False, "filled"
    power_runs = np.flatnonzero(fill["scenario"].to_numpy() == "power")
    fill.loc[power_runs[::2], "overload"] = True
    return fill


def _simulate_runs(runs, rng):
    readings, events = [], []
    for run in runs.itertuples():
        frame, run_events = _simulate_run(run, rng)
        readings.append(frame)
        events += [{"run_id": run.run_id, "machine_id": run.machine_id, "event_time": when, "event_type": kind,
                    "outcome": outcome} for when, kind, outcome in run_events]
    events = pd.DataFrame(events, columns=["run_id", "machine_id", "event_time", "event_type", "outcome"])
    return pd.concat(readings, ignore_index=True), events.sort_values(["event_time", "run_id"]).reset_index(drop=True)


def simulate(days, busy=None):
    """The simulated tables {machines, runs, readings, events} (DataFrames) for the run days of production_days -
    the same every time for the same days (SEED). 15-Dec: the added runs (EXTRA_RUNS, own seed EXTRA_SEED) come
    after the original runs - their ids, readings and events follow the original ones, which do not change.
    24-Dec: the runs that fill the 14-day blocks (own seed FILL_SEED) come after both, clear of busy (the production
    operations per machine: machine_id, busy_from, busy_to).
    runs has 2 columns that are not table columns: overload (power runs) and batch ('original', 'review_pool',
    'held_out' or 'filled')."""
    rng = np.random.default_rng(SEED)
    machines = pd.DataFrame(MACHINES, columns=["machine_id", "machine_name", "machine_type"]).assign(simulated="Y")
    if days.empty:
        empty = {"runs": RUNS_TABLE, "readings": READINGS_TABLE, "events": EVENTS_TABLE}
        sim = {"machines": machines, **{k: pd.DataFrame(columns=t.column_names) for k, t in empty.items()}}
        sim["runs"]["batch"] = pd.Series(dtype=object)
        return sim
    runs = _plan_runs(days, rng)
    runs["scenario"] = _scenarios(runs, rng)
    runs["simulated"] = "Y"
    power_runs = np.flatnonzero(runs["scenario"].to_numpy() == "power")
    runs["overload"] = False                     # not a table column: which power runs are an overload (module text)
    runs.loc[power_runs[::2], "overload"] = True
    runs["batch"] = "original"
    readings, events = _simulate_runs(runs, rng)
    rng_extra = np.random.default_rng(EXTRA_SEED)   # 15-Dec: the added runs (the original ones stay the same)
    extra = _plan_extra_runs(days, runs, rng_extra)
    if len(extra):
        extra_readings, extra_events = _simulate_runs(extra, rng_extra)
        runs = pd.concat([runs, extra[runs.columns]], ignore_index=True)
        readings = pd.concat([readings, extra_readings], ignore_index=True)
    else:
        extra_events = events.iloc[0:0]
    events = pd.concat([events, extra_events], ignore_index=True)
    rng_fill = np.random.default_rng(FILL_SEED)     # 24-Dec: the filled runs (every run so far stays the same)
    fill = _plan_fill_runs(days, runs, busy, rng_fill)
    if len(fill):
        fill_readings, fill_events = _simulate_runs(fill, rng_fill)
        runs = pd.concat([runs, fill[runs.columns]], ignore_index=True)
        readings = pd.concat([readings, fill_readings], ignore_index=True)
        events = pd.concat([events, fill_events], ignore_index=True)
    readings.insert(0, "reading_id", np.arange(1, len(readings) + 1))
    events.insert(0, "event_id", np.arange(1, len(events) + 1))
    return {"machines": machines, "runs": runs, "readings": readings, "events": events}


def empty_blocks(runs):
    """[(machine_id, block)] of the blocks to fill (fill_blocks) that have no run, by the runs of simulate."""
    before = runs[runs["batch"] != "filled"]
    if before.empty:
        return []
    have = set(zip(runs["machine_id"], (block_of(t) for t in runs["run_start"])))
    return [(m, b) for m, blocks in fill_blocks(before).items() for b in blocks if (m, b) not in have]


def _verify_filled(runs, busy):
    """The 24-Dec checks of verify: the filled runs follow the others, on working days inside the data's period and
    the machine's own, clear of every other run and production operation; a block is empty only when it is full."""
    problems = []
    before, fill = runs[runs["batch"] != "filled"], runs[runs["batch"] == "filled"]
    if before.empty:
        return problems
    if fill["run_id"].tolist() != [f"R{len(before) + i + 1:04d}" for i in range(len(fill))] \
            or not fill["run_start"].is_monotonic_increasing:
        problems.append("the filled runs do not follow the other runs in time order")
    if len(fill):
        first = before.groupby("machine_id")["run_start"].min()
        if (fill["run_start"].to_numpy() < first.loc[fill["machine_id"]].to_numpy()).any() \
                or fill["run_end"].max() > before["run_end"].max():
            problems.append("a filled run is before its machine's first run or after the data's last run")
        if (fill["run_start"].dt.weekday == 6).any() or \
                not set(fill["run_start"].dt.hour) <= {*SHIFT_STARTS, NIGHT_SHIFT}:
            problems.append("a filled run is on a Sunday or starts outside the shifts")
        if fill.groupby(["machine_id", fill["run_start"].map(block_of)]).size().max() > 2:
            problems.append("a block got more than 2 filled runs")
    spans = _spans(busy, None)
    length = pd.Timedelta(hours=RUN_HOURS)
    for machine, mine in runs.sort_values("run_start").groupby("machine_id"):
        starts, ends = list(mine["run_start"]), list(mine["run_end"])
        if any(b > a for b, a in zip(ends, starts[1:])):
            problems.append(f"{machine} has two runs at the same time")
        for a, b in zip(fill.loc[fill["machine_id"] == machine, "run_start"], fill.loc[fill["machine_id"] == machine, "run_end"]):
            if any(x < b and a < y for x, y in spans[machine]):
                problems.append(f"a filled run of {machine} overlaps a production operation")
                break
    if len(fill):                                                 # 24-Dec: older machine, more fault runs
        ages, counts = machine_ages(before), runs.groupby("machine_id").size()
        last = block_of(before["run_start"].max().normalize() + pd.Timedelta(days=1)) - 1
        for newer in (m for m, age in ages.items() if age == "newer"):
            kind = next(m[2] for m in MACHINES if m[0] == newer)
            for older in (m[0] for m in MACHINES if m[2] == kind and ages.get(m[0]) == "older"):
                if min(counts.get(older, 0), counts.get(newer, 0)) < AGE_MIN_RUNS:
                    continue
                for blocks, text in ((None, "over all runs"), ((last - AGE_YEAR_BLOCKS + 1, last), "in the last year")):
                    if fault_share(runs, older, blocks) <= fault_share(runs, newer, blocks):
                        problems.append(f"the older {older} has no higher share of fault runs than the newer "
                                        f"{newer} {text}")
    for machine, block in empty_blocks(runs):
        start = BLOCK_START + pd.Timedelta(days=BLOCK_DAYS * block)
        slots = [d + pd.Timedelta(hours=h) for d in pd.date_range(start, periods=BLOCK_DAYS) if d.weekday() < 6
                 for h in (*SHIFT_STARTS, NIGHT_SHIFT)]
        if any(not any(x < a + length and a < y for x, y in spans[machine]) for a in slots
               if a >= before.loc[before["machine_id"] == machine, "run_start"].min()):
            problems.append(f"{machine} has no run in the 14 days from {start.date()} although it has a free slot")
    return problems


def _verify_added(runs, readings, days):
    """The 15-Dec checks of verify (the added runs and the never-taught fault)."""
    problems = []
    if "batch" in runs and len(runs):
        original = runs[runs["batch"] == "original"]
        added = runs[~runs["batch"].isin(["original", "filled"])]
        n = len(original)
        if original["run_id"].tolist() != [f"R{i + 1:04d}" for i in range(n)] or not original["run_start"].is_monotonic_increasing:
            problems.append("the original runs are not R0001 ... in time order")
        if added["run_id"].tolist() != [f"R{n + i + 1:04d}" for i in range(len(added))]:
            problems.append("the added runs do not follow the original runs")
        if days is not None:
            pairs = set(zip(days["product_code"], pd.to_datetime(days["day"]).dt.date))
            if n != len(days) or set(zip(original["product_code"], original["run_start"].dt.date)) != pairs:
                problems.append("the original runs changed: not one run per product and run day")
            if not set(zip(added["product_code"], added["run_start"].dt.date)) <= pairs:
                problems.append("an added run is not on a run day of its product")
        if runs.duplicated(["machine_id", "run_start"]).any():
            problems.append("a machine has two runs at the same time")
    if len(readings):
        scenario = runs.set_index("run_id").loc[readings["run_id"], "scenario"].to_numpy()
        expected = np.array([ALL_FAILURE_OF.get(x) for x in scenario], dtype=object)
        faults = (readings["failure_type"] != NORMAL).to_numpy()
        if (faults & (readings["failure_type"].to_numpy() != expected)).any():
            problems.append("a fault reading is in a run of another scenario")
        bearing = (readings["failure_type"] == BEARING).to_numpy()
        if bearing.any():
            r = readings[bearing]
            power = power_w(r["torque_nm"], r["rotational_speed_rpm"])
            slack_w = power_w(0.05, r["rotational_speed_rpm"])          # the torque is stored to 0.1 Nm
            slack_strain = strain(r["tool_wear_min"], 0.05)
            gap = np.round(r["process_temp_k"].to_numpy(dtype=float) - r["air_temp_k"].to_numpy(dtype=float), 1)
            safe = ((power >= SAFE_POWER_W[0] - slack_w) & (power <= SAFE_POWER_W[1] + slack_w)
                    & (strain(r["tool_wear_min"], r["torque_nm"]) <= SAFE_STRAIN + slack_strain)
                    & ((gap >= SAFE_GAP_K) | (r["rotational_speed_rpm"].to_numpy() >= HEAT_SPEED_RPM))
                    & (r["tool_wear_min"].to_numpy() < 195))
            if not safe.all():
                problems.append(f"a '{BEARING}' reading comes too close to one of the 4 fault rules")
    return problems


def verify(sim, product_codes, days=None, busy=None):
    """The dataset checks of the plan; returns the problems found ([] = all fine). 15-Dec: with days (production_days)
    also: one original run per product and day, the added runs after them on those product days, and every reading
    of an added fault ('Bearing Fault') keeps clear of all 4 rules with the margins of the module text. 24-Dec: the
    runs that fill the 14-day blocks (_verify_filled)."""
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
    problems += _verify_added(runs, readings, days)
    if "batch" in runs and len(runs):
        problems += _verify_filled(runs, busy)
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
    """The held-out run ids: TEST_SHARE of each scenario's runs (at least one), picked with the fixed seed.
    15-Dec: give it the ORIGINAL runs only (held_out_runs adds the added runs' split)."""
    rng = np.random.default_rng(SEED + 1)
    test = set()
    for _, group in runs.groupby("scenario", sort=True):
        ids = sorted(group["run_id"])
        take = max(1, int(round(len(ids) * TEST_SHARE)))
        test |= set(rng.permutation(ids)[:take])
    return test


def held_out_runs(runs):
    """15-Dec: every held-out run id - split_runs of the original runs plus the added runs of batch 'held_out'
    (runs as simulate gives them, with the batch column)."""
    batch = runs["batch"]
    return split_runs(runs[batch == "original"]) | set(runs.loc[batch == "held_out", "run_id"])


def model_inputs(readings):
    """The model's inputs (FEATURES, a float array, one row per reading): the 5 stored readings and the 3 measures
    computed row by row from that reading only (module text) - temperature gap, power and strain."""
    values = readings[READING_COLUMNS].to_numpy(dtype=float)
    air, process, speed, torque, wear = values.T
    return np.column_stack([values, np.round(process - air, 1), power_w(torque, speed), strain(wear, torque)])


def train(readings, test_ids):
    """The Random Forest trained on the readings of the runs NOT in test_ids."""
    fit = readings[~readings["run_id"].isin(test_ids)]
    return _forest().fit(model_inputs(fit), fit["failure_type"].to_numpy())


def _forest():
    return RandomForestClassifier(n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
                                  random_state=RANDOM_STATE, n_jobs=2)   # the same trees with any n_jobs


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


# ---------- 15-Dec: unusual readings (Isolation Forest), alarms and the technicians' reviews ----------

def review_labels(readings, reviews, allowed):
    """(labels, false_alarm) of the technicians' reviews: labels = the confirmed cause per reading ('' = none) and
    false_alarm = the readings reviewed as a false alarm - each review covers its run's readings first_reading_id ..
    last_reading_id; only readings where allowed is True count (never a held-out run: it stays a fair test).
    A reading confirmed and also called a false alarm keeps the cause."""
    labels = np.full(len(readings), "", dtype=object)
    false_alarm = np.zeros(len(readings), dtype=bool)
    run_ids, ids = readings["run_id"].to_numpy(), readings["reading_id"].to_numpy()
    for review in reviews or []:
        try:
            first, last = int(review["first_reading_id"]), int(review["last_reading_id"])
        except (KeyError, TypeError, ValueError):
            continue
        rows = (run_ids == str(review.get("run_id") or "")) & (ids >= first) & (ids <= last) & allowed
        cause = str(review.get("cause") or "").strip()
        if review.get("verdict") == "confirmed" and cause and cause != NORMAL:
            labels[rows] = cause
        elif review.get("verdict") == "false_alarm":
            false_alarm |= rows
    return labels, false_alarm & (labels == "")


def learned_causes(labels):
    """The confirmed causes with at least MIN_CAUSE_READINGS readings (sorted)."""
    counts = Counter(label for label in labels if label)
    return sorted(cause for cause, n in counts.items() if n >= MIN_CAUSE_READINGS)


def train_with_reviews(readings, base_fit, labels, causes):
    """The 'Random Forest + reviews': the base model's training readings (base_fit) + the readings labelled with a
    learned cause (their label = the cause), the same settings as the base Random Forest."""
    labelled = np.isin(labels, causes)
    fit = pd.concat([readings[base_fit & ~labelled],
                     readings[labelled].assign(failure_type=labels[labelled].astype(str))])
    return _forest().fit(model_inputs(fit), fit["failure_type"].to_numpy())


def normal_profile(inputs):
    """(median, spread) per FEATURE of the normal training readings' inputs: the spread is the interquartile range
    (the standard deviation if that is 0, else 1)."""
    median = np.median(inputs, axis=0)
    q75, q25 = np.percentile(inputs, [75, 25], axis=0)
    std = inputs.std(axis=0)
    return median, np.where(q75 - q25 > 0, q75 - q25, np.where(std > 0, std, 1.0))


def top_inputs(inputs, median, spread):
    """Limit 1 - the cause: per reading the FEATURE furthest from normal (largest |value - median| / spread), its
    value, the normal median and deviation % = (value - median) / median x 100 (1 decimal; NaN for a 0 median)."""
    distance = np.abs((inputs - median) / spread)
    top = distance.argmax(axis=1)
    value, normal = inputs[np.arange(len(inputs)), top], median[top]
    with np.errstate(divide="ignore", invalid="ignore"):
        deviation = np.where(normal != 0, (value - normal) / normal * 100, np.nan)
    return top, value, normal, np.round(deviation, 1)


def train_isolation(inputs):
    """The Isolation Forest on the standardised inputs of the normal training readings: (forest, mean, std).
    Settings (module text): 500 trees, each on ALL the normal training readings and ONE input (max_features=1)."""
    mean, std = inputs.mean(axis=0), inputs.std(axis=0)
    std = np.where(std > 0, std, 1.0)
    forest = IsolationForest(n_estimators=500, max_samples=1.0, max_features=1, random_state=RANDOM_STATE)
    forest.fit((inputs - mean) / std)
    return forest, mean, std


def anomaly_scores(forest, mean, std, inputs):
    """The anomaly score of each reading (4 decimals, like the table): higher = more unusual."""
    return np.round(-forest.score_samples((inputs - mean) / std), 4)


def alarm_spans(run_ids, unusual, repeat=REPEAT_NEEDED):
    """Limit 2 - the alarms: [(first, last)] row positions (inclusive) of `repeat` or more unusual readings in a row
    of ONE run (the rows in run and time order, like sim_machine_readings)."""
    spans, i, n = [], 0, len(unusual)
    while i < n:
        if not unusual[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and unusual[j + 1] and run_ids[j + 1] == run_ids[i]:
            j += 1
        if j - i + 1 >= repeat:
            spans.append((i, j))
        i = j + 1
    return spans


def level_result(frame, unusual, spans):
    """One alarm level's result on the held-out readings and runs (ml_maintenance_alarm_levels). frame: the
    readings with run_id, failure_type, scenario and in_test, in run and time order."""
    test = frame["in_test"].to_numpy() == "Y"
    actual = frame["failure_type"].to_numpy()
    kinds = {"fault": np.isin(actual, list(FAILURE_OF.values())),
             "unknown": np.isin(actual, list(UNKNOWN_FAILURE_OF.values())), "normal": actual == NORMAL}
    out = {}
    for key, rows in kinds.items():
        out[f"{key}_readings"] = int((test & rows).sum())
        out[f"{key}_readings_unusual"] = int((test & rows & unusual).sum())
    out["false_alarm_pct"] = _pct(out["normal_readings_unusual"], out["normal_readings"])
    out["unusual_caught_pct"] = _pct(out["fault_readings_unusual"], out["fault_readings"])   # the 4 known faults
    run_ids = frame["run_id"].to_numpy()
    alarmed, alarmed_fault = set(), set()
    for first, last in spans:
        alarmed.add(run_ids[first])
        if not kinds["normal"][first:last + 1].all():
            alarmed_fault.add(run_ids[first])
    scenario = dict(zip(run_ids[test], frame["scenario"].to_numpy()[test]))
    for key, names, hit in (("fault", FAILURE_OF, alarmed_fault), ("unknown", UNKNOWN_FAILURE_OF, alarmed_fault),
                            ("normal", ("normal",), alarmed)):
        ids = {r for r, s in scenario.items() if s in names}
        out[f"{key}_runs"], out[f"{key}_runs_alarmed"] = len(ids), len(ids & hit)
    return out


def _most(values, normal=NORMAL):
    """The value seen most (ties: the first one seen); a fault before normal when both are seen as often."""
    counts = Counter(values)
    best = max(counts.values())
    tops = [v for v in dict.fromkeys(values) if counts[v] == best]
    return next((v for v in tops if v != normal), tops[0])


def detect(readings, runs, predicted, base_fit, in_test, reviews, run_at):
    """The Isolation Forest part of run(): {table: rows} of the 3 anomaly tables, the 'Random Forest + reviews'
    row (None without learned causes), its predictions and the facts of the summary."""
    inputs = model_inputs(readings)
    labels, false_alarm = review_labels(readings, reviews, ~in_test)
    causes = learned_causes(labels)
    reviews_row, reviews_predicted = None, None
    named = predicted.astype(object)
    if causes:
        reviews_model = train_with_reviews(readings, base_fit, labels, causes)
        reviews_predicted = score(reviews_model, readings)[0]
        named = np.where((predicted == NORMAL) & np.isin(reviews_predicted, causes), reviews_predicted, predicted)
        actual = readings["failure_type"].to_numpy()[in_test]
        guess = reviews_predicted[in_test]
        unknown = np.isin(actual, list(UNKNOWN_FAILURE_OF.values()))
        right = unknown & np.isin(guess, causes)   # the plant's name for the never-taught fault counts as right
        result = evaluate(np.where(right, guess, actual), guess, readings["run_id"].to_numpy()[in_test])
        trained_runs = set(readings.loc[base_fit, "run_id"]) | set(readings.loc[np.isin(labels, causes), "run_id"])
        reviews_row = {"model": REVIEWS_MODEL_NAME, "chosen": "N", "features": ", ".join(FEATURES),
                       "train_runs": len(trained_runs), "test_runs": int(readings.loc[in_test, "run_id"].nunique()),
                       **result, "learned_causes": ", ".join(causes),
                       "unknown_named_pct": _pct(int(right.sum()), int(unknown.sum())), "run_at": run_at}
    normal_fit = (base_fit & (readings["failure_type"].to_numpy() == NORMAL) & (labels == "")) | false_alarm
    forest, mean, std = train_isolation(inputs[normal_fit])
    scores = anomaly_scores(forest, mean, std, inputs)
    median, spread = normal_profile(inputs[normal_fit])
    top, top_value, normal_value, deviation = top_inputs(inputs, median, spread)
    frame = readings[["reading_id", "run_id", "machine_id", "reading_time", "failure_type"]].copy()
    frame["scenario"] = runs.set_index("run_id").loc[frame["run_id"], "scenario"].to_numpy()
    frame["in_test"] = np.where(in_test, "Y", "N")
    run_ids = frame["run_id"].to_numpy()
    levels, chosen = [], None
    for level, percentile in ALARM_LEVELS:
        threshold = round(float(np.percentile(scores[normal_fit], percentile)), 4)
        unusual = scores > threshold
        spans = alarm_spans(run_ids, unusual)
        levels.append({"level": level, "percentile": percentile, "threshold": threshold,
                       "chosen": "Y" if level == CHOSEN_LEVEL else "N", "trained_on_readings": int(normal_fit.sum()),
                       "repeat_needed": REPEAT_NEEDED, **level_result(frame, unusual, spans), "run_at": run_at})
        if level == CHOSEN_LEVEL:
            chosen = (unusual, spans)
    unusual, spans = chosen
    alarm = np.zeros(len(frame), dtype=bool)
    for first, last in spans:
        alarm[first:last + 1] = True
    status = np.where(named != NORMAL, "Known fault", np.where(unusual, "Unknown problem", "Normal"))
    features = np.array(FEATURES, dtype=object)
    rows = frame[["reading_id", "run_id", "machine_id", "reading_time"]].copy()
    rows["anomaly_score"] = scores
    rows["unusual"] = np.where(unusual, "Y", "N")
    rows["alarm"] = np.where(alarm, "Y", "N")
    rows["status"] = status
    rows["named_fault"] = named.astype(str)
    rows["top_input"] = features[top]
    rows["top_input_label"] = [FEATURE_LABELS[f] for f in features[top]]
    rows["top_input_value"] = np.round(top_value, 2)
    rows["normal_value"] = np.round(normal_value, 2)
    rows["deviation_pct"] = [None if np.isnan(d) else float(d) for d in deviation]
    rows["in_test"] = frame["in_test"]
    rows["model"] = ISOLATION_NAME
    rows["run_at"] = run_at
    alarms = []
    for first, last in spans:
        part = rows.iloc[first:last + 1]
        peak = part.iloc[int(np.argmax(part["anomaly_score"].to_numpy()))]
        name = _most(part["named_fault"].tolist())
        alarms.append({"alarm_id": f"A-{peak['run_id']}-{int(part['reading_id'].iloc[0])}", "run_id": peak["run_id"],
                       "machine_id": peak["machine_id"], "first_reading_id": int(part["reading_id"].iloc[0]),
                       "last_reading_id": int(part["reading_id"].iloc[-1]),
                       "start_time": part["reading_time"].iloc[0], "end_time": part["reading_time"].iloc[-1],
                       "readings": int(len(part)), "top_input": peak["top_input"],
                       "top_input_label": peak["top_input_label"], "deviation_pct": peak["deviation_pct"],
                       "max_anomaly_score": float(peak["anomaly_score"]), "named_fault": name,
                       "status": "Known fault" if name != NORMAL else "Unknown problem",
                       "actual_failure_type": _most(frame["failure_type"].iloc[first:last + 1].tolist()),
                       "in_test": peak["in_test"], "run_at": run_at})
    tables = {ANOMALY_SCORES_TABLE: _records(rows, ANOMALY_SCORES_TABLE), ALARMS_TABLE: alarms,
              ALARM_LEVELS_TABLE: levels}
    facts = {"level": next(lv for lv in levels if lv["chosen"] == "Y"), "causes": causes,
             "reviews": len(reviews or []), "labelled": int(np.isin(labels, causes).sum()),
             "false_alarm_readings": int(false_alarm.sum()), "alarms": alarms}
    return tables, reviews_row, reviews_predicted, facts


# ---------- the scenario ----------

def _period(sim):
    runs = sim["runs"]
    return f"{day_text(runs['run_start'].min())} - {day_text(runs['run_start'].max())}" if len(runs) else ""


def trained_on(inputs, data_to, rows):
    """ml_run_log.trained_on, e.g. 'SIMULATED: 87 runs (4,176 readings) of 4 machines making FG01116, FG01656,
    FG00006 on their production days 04-Apr-2024 - 19-Oct-2026; 23 runs held out'."""
    if not rows:
        return None
    runs = {row["run_id"] for row in rows}
    held_out = {row["run_id"] for row in rows if row["in_test"] == "Y"}
    codes = ", ".join(dict.fromkeys(row["product_code"] for row in rows))
    first, last = min(row["reading_time"] for row in rows), max(row["reading_time"] for row in rows)
    fallback = production_days(inputs)[2]
    days = "on evenly spread working days" if fallback else "on their production days and other working days"
    unknown = {row["run_id"] for row in rows if row["actual_failure_type"] in UNKNOWN_FAILURE_OF.values()}
    return (f"SIMULATED: {len(runs)} runs ({len(rows):,} readings) of {len({r['machine_id'] for r in rows})} machines "
            f"making {codes} {days} {day_text(first)} - {day_text(last)}; {len(held_out)} runs held out"
            + (f"; {len(unknown)} with a never-taught {BEARING}" if unknown else ""))


def _records(frame, table):
    return [{c: row[c] for c in table.column_names} for row in frame.to_dict("records")]


def run(inputs, data_to, run_at, save_csv):
    products, days, fallback = production_days(inputs)
    metric = "fault recall % (held-out runs)"
    if products.empty:
        return {t: [] for t in TABLES}, (metric, None), ["none of the products " + ", ".join(PRODUCT_CODES)
                                                         + " is in dim_products - nothing simulated"]
    busy = inputs.get("machine_busy")
    sim = simulate(days, busy)
    problems = verify(sim, set(products["product_code"]), days, busy)
    if problems:
        raise ValueError("The simulated maintenance data failed its checks: " + "; ".join(problems))
    runs, readings = sim["runs"], sim["readings"]
    # the base Random Forest: the original runs only, exactly as before the added runs (15-Dec)
    original = runs[runs["batch"] == "original"]
    in_original = readings["run_id"].isin(original["run_id"]).to_numpy()
    test_ids = split_runs(original)
    model = train(readings[in_original], test_ids)
    base_fit = in_original & ~readings["run_id"].isin(test_ids).to_numpy()
    predicted, probability = score(model, readings)
    held_out = readings["run_id"].isin(test_ids).to_numpy()
    result = evaluate(readings["failure_type"].to_numpy()[held_out], predicted[held_out],
                      readings["run_id"].to_numpy()[held_out])
    in_test = readings["run_id"].isin(held_out_runs(runs)).to_numpy()   # + the added held-out runs
    save_csv(readings.drop(columns=["reading_id"]), "maintenance_readings.csv")

    scores = readings[["reading_id", "run_id", "machine_id", "product_code", "reading_time"]].copy()
    scores["predicted_failure_type"] = predicted
    scores["fault_probability"] = probability
    scores["flagged"] = np.where(predicted != NORMAL, "Y", "N")
    scores["actual_failure_type"] = readings["failure_type"]
    scores["in_test"] = np.where(in_test, "Y", "N")
    scores["model"] = MODEL_NAME
    scores["run_at"] = run_at
    model_row = {"model": MODEL_NAME, "chosen": "Y", "features": ", ".join(FEATURES),
                 "train_runs": int(len(original) - len(test_ids)), "test_runs": len(test_ids), **result,
                 "learned_causes": None, "unknown_named_pct": None, "run_at": run_at}
    save_csv(pd.DataFrame([model_row]).drop(columns=["run_at"]), "maintenance_model.csv")
    anomaly, reviews_row, _, facts = detect(readings, runs, predicted, base_fit, in_test,
                                            inputs.get("maintenance_reviews") or [], run_at)

    results = {SCORES_TABLE: _records(scores, SCORES_TABLE),
               MODELS_TABLE: [model_row] + ([reviews_row] if reviews_row else []), **anomaly,
               MACHINES_TABLE: _records(sim["machines"], MACHINES_TABLE), RUNS_TABLE: _records(runs, RUNS_TABLE),
               READINGS_TABLE: _records(readings, READINGS_TABLE), EVENTS_TABLE: _records(sim["events"], EVENTS_TABLE)}
    counts = runs["scenario"].value_counts()
    added = runs[~runs["batch"].isin(["original", "filled"])]
    summary = [
        f"SIMULATED: {len(sim['machines'])} machines, {len(runs)} runs ({_period(sim)}; "
        + ", ".join(f"{s.replace('_', ' ')} {counts.get(s, 0)}" for s in (*SCENARIOS, *UNKNOWN_FAILURE_OF))
        + f"), {len(readings):,} readings, {len(sim['events'])} events"
        + (f"; fallback days (no production days) for {', '.join(fallback)}" if fallback else
           "; run days = the products' Production receipt days in the stock ledger")
        + f"; 15-Dec: {len(added)} runs added after the {len(original)} original runs "
        f"({', '.join(f'{n} {s}' for s, n in added['scenario'].value_counts(sort=False).items())}; "
        f"{int((added['batch'] == 'review_pool').sum())} review pool, {int((added['batch'] == 'held_out').sum())} "
        "held out)",
        _fill_summary(runs, readings, predicted),
        f"{MODEL_NAME} on {len(original) - len(test_ids)} runs, {len(test_ids)} whole runs held out "
        f"({result['test_readings']} readings): accuracy {result['accuracy_pct']} %, "
        + ", ".join(f"{key.replace('_', ' ')} {result[f'{key}_caught']}/{result[f'{key}_readings']} caught"
                    for key, _ in FAULT_KEYS)
        + f", normal readings flagged {result['false_flags']}/{result['normal_readings']} "
        f"({result['false_flag_pct']} %); fault runs caught {result['fault_runs_caught']}/{result['fault_runs']}",
        *_anomaly_summary(readings, predicted, in_test, facts, reviews_row),
    ]
    return results, (metric, result["fault_recall_pct"]), summary


def _fill_summary(runs, readings, predicted):
    """The summary line of the 24-Dec runs: how full the 14-day blocks are and the Random Forest on these runs."""
    filled = runs[runs["batch"] == "filled"]
    empty = empty_blocks(runs)
    blocks = sum(len(b) for b in fill_blocks(runs[runs["batch"] != "filled"]).values())
    rows = readings["run_id"].isin(filled["run_id"]).to_numpy() & (readings["failure_type"] != BEARING).to_numpy()
    r = evaluate(readings["failure_type"].to_numpy()[rows], predicted[rows])
    line = (f"24-Dec: {len(filled)} runs fill the 14-day blocks from {day_text(BLOCK_START)}: {blocks - len(empty)} of "
            f"{blocks} complete machine blocks have a run")
    if empty:
        line += (" (busy with production orders all 14 days: " + ", ".join(
            f"{m} from {day_text(BLOCK_START + pd.Timedelta(days=BLOCK_DAYS * b))}" for m, b in empty) + ")")
    return line + (f"; no model learned from them - {MODEL_NAME} on their {r['test_readings']:,} readings (without "
                   f"'{BEARING}'): fault recall {r['fault_recall_pct']} %, normal readings flagged "
                   f"{r['false_flags']}/{r['normal_readings']} ({r['false_flag_pct']} %)")


def _anomaly_summary(readings, predicted, in_test, facts, reviews_row):
    """The summary lines of the Isolation Forest, the Random Forest on the unknown fault and the reviews."""
    unknown = in_test & np.isin(readings["failure_type"].to_numpy(), list(UNKNOWN_FAILURE_OF.values()))
    called_normal = int((predicted[unknown] == NORMAL).sum())
    lv = facts["level"]
    lines = [
        f"{MODEL_NAME} on the never-taught '{BEARING}' (held-out runs): {called_normal}/{int(unknown.sum())} "
        f"readings called '{NORMAL}'",
        f"{ISOLATION_NAME} on {lv['trained_on_readings']:,} normal training readings, level '{lv['level']}' "
        f"({lv['percentile']} percentile, threshold {lv['threshold']}), held out: unknown fault readings unusual "
        f"{lv['unknown_readings_unusual']}/{lv['unknown_readings']}, known fault readings unusual "
        f"{lv['fault_readings_unusual']}/{lv['fault_readings']}, normal readings unusual "
        f"{lv['normal_readings_unusual']}/{lv['normal_readings']} (false alarm {lv['false_alarm_pct']} %); "
        f"alarms ({REPEAT_NEEDED} in a row): unknown fault runs {lv['unknown_runs_alarmed']}/{lv['unknown_runs']}, "
        f"known fault runs {lv['fault_runs_alarmed']}/{lv['fault_runs']}, normal runs with an alarm "
        f"{lv['normal_runs_alarmed']}/{lv['normal_runs']}; {len(facts['alarms'])} alarms in all, "
        f"{sum(a['status'] == 'Unknown problem' for a in facts['alarms'])} 'Unknown problem'"]
    if not facts["reviews"]:
        lines.append(f"no technician reviews yet - no '{REVIEWS_MODEL_NAME}' model")
    elif reviews_row is None:
        lines.append(f"{facts['reviews']} technician reviews, {facts['false_alarm_readings']} false-alarm readings "
                     f"added to the normal data; no cause with {MIN_CAUSE_READINGS}+ readings yet - no "
                     f"'{REVIEWS_MODEL_NAME}' model")
    else:
        lines.append(f"{facts['reviews']} technician reviews, {facts['false_alarm_readings']} false-alarm readings "
                     f"added to the normal data; '{REVIEWS_MODEL_NAME}' learned {reviews_row['learned_causes']} "
                     f"({facts['labelled']} readings), held out ({reviews_row['test_runs']} runs): unknown fault "
                     f"named {reviews_row['unknown_named_pct']} %, normal readings flagged "
                     f"{reviews_row['false_flags']}/{reviews_row['normal_readings']} ({reviews_row['false_flag_pct']} "
                     f"%), known fault recall {reviews_row['fault_recall_pct']} %")
    return lines
