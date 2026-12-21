"""production_demo.py - the SYNTHETIC production records of the production digital thread (stage 2, 14-Dec).

SS Manufacturing's data has finished-goods receipts from production ('SI' documents of fact_stock_ledger) but no
production orders, routes, operations, inspections, non-conformances or lots. This command makes them for the pilot -
the TP trochoid pumps FG00849 and FG01241 of the BOM demo - and writes them into ss_gold as sim_* tables (the prefix
says: simulated). Every row has synthetic = 'Y'. The design: docs_design/production_thread_data_model.md (sections 4,
5, 7 and 10 - the key formats).

    venv\\Scripts\\python.exe ml\\production_demo.py --dry-run     build and check, write nothing
    venv\\Scripts\\python.exe ml\\production_demo.py               the pilot, written into ss_gold
    docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py      (office Docker)

It needs the BOM demo (ml/bom_demo.py: sim_items, sim_bom_headers, sim_mbom_lines, sim_mbom_substitutes,
sim_item_planning, sim_suppliers) and the machines of the Machine Health demo (ml/run_ml.py step maintenance:
sim_machines, sim_production_runs); it reads them and never changes them. It writes ONLY its own 17 tables (TABLES)
- dropped, created and filled again on every run - and nothing into ml_run_log. Fixed seed: the same input gives
exactly the same rows. A BOM revision that is not approved for production (e.g. 'Proposed', the approval_status of
sim_bom_headers) is never used.

How the records are made (every number is a project assumption, not measured)
- Anchor: one finished-product order per real 'SI' receipt line of a pilot product in fact_stock_ledger (movement
  type 'Production', quantity > 0): its quantity and its date are the real ones, its source_document_no /
  source_doc_row name the line. Orders PO-TP-0001 ... in the order of the lines (date, document number, row).
- The tree: the finished-product order needs the pump head subassembly of its manufacturing BOM; a subassembly
  order (PO-TP-0001-SA) makes the units it starts, minus free stock of that subassembly; that order needs its four
  machined components, each made by an order (PO-TP-0001-CS / -RT / -SH / -CV) for the units the subassembly order
  starts, minus free stock. The BOM revision is the one effective on the order date, picked with
  material_plan.effective_bom; routes the same way (one revision 'A' each). order_date = the date of the tree's
  finished-product order (its real SI date) for every order of the tree - not the release date: the first SI line
  (8-Apr-2024) is a week after the BOM demo's first revision date, so its feeding orders start before it.
- Routes (ROUTE_OPS): machined component: 10 saw / cut blank, 20 CNC turning (MC01 / MC02 of sim_machines - the only
  machine operations), 30 deburr and wash, 40 dimensional inspection; pump head: 10 kit, 20 assemble, 30 leak test;
  finished pump: 10 mount pump head and motor with the coupling, 20 run test, 30 final inspection, 40 pack. Times
  scale with the size class (L / S).
- Quantities: per operation every unit is scrapped with a probability = the planned scrap % x a factor drawn per
  order (most orders near plan, some much worse); each scrapped unit gets a defect code of the operation. A
  machined-component order starts its whole raw kit = planned qty x the BOM's gross quantity (machining scrap
  included), rounded up; it may end a few pieces over plan (they stay in its lot and the next order uses them
  first). An assembly order (pump head, pump) ends exactly on its planned quantity: each scrapped unit is replaced
  by a new unit (new parts issued, reason 'Replacement for scrap'). Test operations also find units that are
  reworked (seal replaced, coupling realigned ...) and then pass.
- Times (working time Mon - Sat 06:00 - 22:00): actual = planned x a factor (mostly 0.9 - 1.2, some long tails),
  setup once per order and operation, rework adds run time, some downtime. Orders are scheduled BACKWARDS: the
  finished-product order ends on its real receipt date; each child order is received before its parent starts; a
  CNC operation takes the latest free slot on MC01 or MC02 (never two orders at once, never inside a Machine Health
  run of sim_production_runs).
- Materials: bought items are issued from supplier lots, first in first out; a lot is a delivery of the item's
  supplier (sim_item_planning.supplier_id), received 2 - 6 days before the issue that needs it, sized by the item's
  lot rule (minimum order, multiple) for 45 days of use. Lot price = sim_items.std_cost_inr x a price level (about
  3 % a year lower before the stock date) x noise. A made lot's price = its order's actual material cost per good
  unit (material only, like sim_items.std_cost_inr of a made item).
- Inspection: the characteristics of INSPECTION (bores, diameters, leak rate, flow, pressure, vibration, run-out)
  are measured - every unit at the leak and run tests, a sample of 5 (machined parts) or 3 (final inspection) per
  order. Failing units have values out of limits; each failure is on a non-conformance (NC) with its defect code and
  disposition (Scrap / Rework / Use as is). NCs of the last weeks before the stock date may still be open.
- Costs: planned material = good output x gross BOM quantity x sim_items.std_cost_inr; actual = issued qty x lot
  price. Operation cost = minutes x the work centre's hourly rate (planned: setup + run per unit x good output;
  actual: setup + run + downtime as booked). Hourly rates: WORK_CENTRES (saw and CNC turning = the Cost Estimator's
  demo rates of portal/cost_demo.py; the rest are assumptions).
- verify() checks the six reconciliation rules of the design (section 5) before anything is written; one problem
  stops the run.

15-Dec additions (design note section 12; every rule below is in ASSUMPTIONS, all 'Unverified'):
- sim_order_requirements: each order's MBOM lines copied when it is released (frozen); required_qty = planned x
  gross quantity per unit, a machined part's raw stock rounded up to whole pieces. Issued is summed from the issues.
- sim_serials: every finished pump started at final assembly has a serial 'SN-TP-0001-001' (scrapped ones too);
  sim_as_built_lines: what each pump consumed, lot by lot, given out from its order's issues first in, first out
  (the pump head = its made lot; a motor has the serial '<lot_no>-NNN').
- sim_deviations: an approved deviation for every substitute issued, a concession for every 'Use as is' NC.
- Inspection plans are labelled: limits are a project assumption, 'Unverified'; spec / test procedure documents and
  the instrument kind. sim_instruments + sim_instrument_calibrations: every result names an instrument calibrated
  on its date. One added check: insulation resistance of every pump at the run test (ELT-01 = a failure, reworked).
- Release gate: a pump is 'Released' only when its run test, insulation check and final inspection passed, its pump
  head lot passed the leak test (lot level) and no NC of its order is open; otherwise 'Held' (received, not released).
- Lots have an owner ('SS Manufacturing') and a location ('RM-STORE' / 'WIP').
- verify() rules 7 - 10 check all of this.
"""
import argparse
import bisect
import math
import random
import re
import sys
import time as clock
import zlib
from datetime import date, datetime, time, timedelta
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/production_demo.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml import material_plan  # noqa: E402
from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

SEED = 20261214
FAMILY = "TP"                                  # the family of the 14-Dec dataset (and of the pilot)
FAMILIES = ("TP", "CP", "HM", "GC", "PP", "CU", "YP")    # 18-Dec: every family of the BOM demo, in this order
FIRST_CATEGORY = "Trochoid pumps"              # 18-Dec: the 14-Dec dataset = the SI lines of TP pumps of this category
PILOT_CODES = ("FG00849", "FG01241")          # the TP pilot of the BOM demo: 7.5 kW (L) and 0.75 kW (S)
SCOPES = ("all", "family", "pilot")            # all (default, 18-Dec): every sold product of the BOM demo; family
                                               # (14-Dec): only the TP trochoid pumps with real SI receipts; pilot:
                                               # only PILOT_CODES
RECEIPT_PREFIX = "SI"                          # real finished-goods receipts from production
REAL_ANCHOR = "Real SI receipt"                # 18-Dec: what a finished-product order is anchored on ...
SIM_ANCHOR = "Simulated: invoiced quarter"     # ... a sold product without any real SI receipt: one order per quarter
ANCHOR_DAYS = (1, 8)                           # its receipt: 1 - 8 days before the quarter's first real invoice
CHUNK_ORDERS = 400                             # finished-product orders checked and written together (18-Dec)
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
LEVELS = (FINISHED, SUBASSEMBLY, MACHINED)
MADE_TYPES = (SUBASSEMBLY, MACHINED)
ROLE_TAG = {"Casing": "CS", "Rotor set": "RT", "Shaft": "SH", "Cover plate": "CV",   # child order suffix
            "Housing": "HS"}
DAY_START, DAY_END = time(6), time(22)          # two shifts, Monday - Saturday
HOURS_PER_DAY = 16
RECEIPT_TIME = time(18)                         # a finished-product receipt is booked at about 18:00
LOT_COVER_DAYS = 45                             # a supplier lot covers about 45 days of use
PRICE_TREND = 0.03                              # lot prices about 3 % a year lower before the stock date
OPEN_NC_DAYS = 35                               # an NC detected this close to the stock date may still be open
CLOSE_AFTER_DAYS = 30                           # an order received earlier than this before the stock date is Closed
SUBSTITUTE_SHARE = 0.12                         # share of finished-product orders that use the tape substitute
WIP_STORE = "WIP"                               # the (synthetic) store of made subassemblies and components
EPS = 1e-6

# work centre: (name, kind, machine_id, INR per hour, where the rate comes from)
COST_ESTIMATOR = "Cost Estimator demo rate (portal/cost_demo.py ROUTES)"
WORK_CENTRES = {
    "SAW-01": ("Bandsaw - cut blanks and risers", "manual", None, 450.0, COST_ESTIMATOR + ": Bar sawing, Bandsaw BS-1"),
    "CNC-MC01": ("CNC turning on CNC Lathe L-01 (MC01)", "machine", "MC01", 700.0,
                 COST_ESTIMATOR + ": CNC turning, CNC lathe L-1 / L-2"),
    "CNC-MC02": ("CNC turning on CNC Lathe L-02 (MC02)", "machine", "MC02", 700.0,
                 COST_ESTIMATOR + ": CNC turning, CNC lathe L-1 / L-2"),
    "DEBURR-01": ("Deburr and wash bench", "manual", None, 350.0, "Assumption (no Cost Estimator operation)"),
    "INSP-DIM": ("Dimensional inspection (gauges)", "inspection", None, 500.0, "Assumption (no Cost Estimator operation)"),
    "ASSY-KIT": ("Kitting area", "manual", None, 300.0, "Assumption (no Cost Estimator operation)"),
    "ASSY-PH": ("Pump head assembly bench", "manual", None, 450.0, "Assumption (no Cost Estimator operation)"),
    "TEST-LEAK": ("Leak test rig", "test", None, 550.0, "Assumption (no Cost Estimator operation)"),
    "ASSY-FIN": ("Final assembly bench (pump head, motor, coupling)", "manual", None, 450.0,
                 "Assumption (no Cost Estimator operation)"),
    "TEST-RUN": ("Run test rig (flow, pressure, vibration)", "test", None, 600.0,
                 "Assumption (no Cost Estimator operation)"),
    "INSP-FIN": ("Final inspection", "inspection", None, 500.0, "Assumption (no Cost Estimator operation)"),
    "PACK-01": ("Packing", "manual", None, 300.0, "Assumption (no Cost Estimator operation)"),
    # 18-Dec: the work centres of the families added on 18-Dec
    "ASSY-CU": ("Coolant unit assembly bay (tank, pump module, motor, hoses)", "manual", None, 450.0,
                "Assumption (no Cost Estimator operation)"),
    "TEST-TRQ": ("Torque check fixture (rotating groups)", "test", None, 500.0,
                 "Assumption (no Cost Estimator operation)"),
    "TEST-HYD": ("Hydraulic test bench (efficiency, leakage)", "test", None, 650.0,
                 "Assumption (no Cost Estimator operation)"),
}
# 18-Dec: CNC turning cells. Every family turns its machined parts in its own cell of lathes; a cell lathe without
# Machine Health data has kind 'cnc' (no machine_id). The trochoid pumps' cell = the two Machine Health lathes MC01 /
# MC02 + two more. The routes name a primary and an alternate lathe of the cell; the orders of the 14-Dec dataset use
# only those two (as before), every other order may use any lathe of its family's cell.
CELL_LATHES = {"TP": ("CNC-MC01", "CNC-MC02", "CNC-TP03", "CNC-TP04"),
               **{f: tuple(f"CNC-{f}{n:02d}" for n in range(1, 5)) for f in ("CP", "HM", "GC", "PP", "CU")},
               "YP": ("CNC-YP01", "CNC-YP02")}
for _family, _lathes in CELL_LATHES.items():
    for _wc in _lathes:
        if _wc not in WORK_CENTRES:
            WORK_CENTRES[_wc] = (f"CNC turning on lathe {_wc[4:]} (cell CNC-{_family}; no Machine Health data)", "cnc",
                                 None, 700.0, COST_ESTIMATOR + ": CNC turning, CNC lathe L-1 / L-2")
CELL_OF = {wc: f"CNC-{family}" for family, lathes in CELL_LATHES.items() for wc in lathes}
BASE_CENTRES = ("SAW-01", "CNC-MC01", "CNC-MC02", "DEBURR-01", "INSP-DIM", "ASSY-KIT", "ASSY-PH", "TEST-LEAK",
                "ASSY-FIN", "TEST-RUN", "INSP-FIN", "PACK-01")     # the 14-Dec work centres: always listed
LATHE_KINDS = ("machine", "cnc")              # work centres that run one order at a time
OPERATORS = {"manual": [f"OPR-{n:02d}" for n in range(5, 13)], "machine": [f"OPR-{n:02d}" for n in range(1, 5)],
             "cnc": [f"OPR-{n:02d}" for n in range(13, 21)],
             "test": ["QC-01", "QC-02", "QC-03"], "inspection": ["QC-01", "QC-02", "QC-03", "QC-04"]}
DOWNTIME = {"machine": (0.20, 10, 120, ("Tool change", "Waiting for material", "Program correction",
                                        "Minor machine fault")),
            "other": (0.06, 5, 45, ("Waiting for parts", "Rig calibration", "Operator called away"))}

# defect code: (description, disposition, the BOM role whose lot the NC names: 'RAW' = the raw stock line, or None)
DEFECTS = {
    "SAW-01": ("Blank cut short", "Scrap", "RAW"),
    "CST-01": ("Material defect found at cut (blow hole, inclusion)", "Scrap", "RAW"),
    "TRN-01": ("Oversize bore", "Scrap", "RAW"),
    "TRN-02": ("Chatter marks", "Scrap", "RAW"),
    "TRN-03": ("Undersize diameter", "Scrap", "RAW"),
    "DIM-01": ("Out of tolerance: first characteristic", "Scrap", "RAW"),
    "DIM-02": ("Out of tolerance: second characteristic", "Scrap", "RAW"),
    "DIM-09": ("Marginally out of tolerance, accepted by concession", "Use as is", "RAW"),
    "ASM-01": ("Part damaged in assembly", "Scrap", None),
    "LKT-01": ("Seal leak - seal replaced", "Rework", "Seal"),
    "LKT-02": ("Leak through casing porosity", "Scrap", "Casing"),
    "LKT-03": ("Leak at cover joint - bolts torqued again", "Rework", "Cover plate"),
    "MNT-01": ("Coupling misaligned - realigned", "Rework", "Coupling"),
    "RUN-01": ("Low flow - pump head adjusted", "Rework", "Pump head"),
    "RUN-02": ("High vibration - coupling realigned", "Rework", "Coupling"),
    "RUN-03": ("Low pressure - relief setting corrected", "Rework", "Pump head"),
    "RUN-04": ("Seized rotor", "Scrap", "Pump head"),
    "FIN-01": ("Damaged in handling (dent, paint)", "Scrap", None),
    "FIN-09": ("Coupling run-out marginally out, accepted by concession", "Use as is", "Coupling"),
    # 15-Dec: the failure of the insulation check at the run test (project assumption)
    "ELT-01": ("Low insulation resistance - motor terminal box dried and resealed", "Rework", "Motor"),
    # 18-Dec: the families added on 18-Dec (project assumptions)
    "MNT-03": ("Pump end misaligned on the motor flange - refitted", "Rework", "Pump end"),
    "MNT-04": ("Hose joint leak - refitted", "Rework", "Hose kit"),
    "RUN-05": ("High vibration - pump end refitted", "Rework", "Pump end"),
    "RUN-06": ("High vibration - pump module refitted", "Rework", "Pump module"),
    "TRQ-01": ("High breakaway torque - rotating group re-shimmed", "Rework", "Rotor set"),
    "TRQ-02": ("Rotating group binds - scrapped", "Scrap", "Rotor set"),
    "HMA-01": ("Cover joint misfit - end cover refitted", "Rework", "Cover plate"),
    "RUH-01": ("Low volumetric efficiency - rotating group re-shimmed", "Rework", "Rotating group"),
    "RUH-02": ("External leak at the shaft seal - seal replaced", "Rework", "Seal"),
    "RUH-04": ("Rotor seized on the test bench", "Scrap", "Rotating group"),
    "FIN-06": ("Output shaft run-out marginally out, accepted by concession", "Use as is", None),
    "FIN-07": ("Shaft run-out marginally out, accepted by concession", "Use as is", None),
    "FIN-08": ("Key dimension marginally out, accepted by concession", "Use as is", None),
}
# the rework that needs a new part: defect code -> BOM role of the part replaced (one per unit reworked)
REWORK_PART = {"LKT-01": "Seal", "RUH-02": "Seal"}

# route templates. op: (op_no, work centre, alternate work centre, description, setup min, run min per unit (L, S),
#                       planned scrap % (None = the share MC_SCRAP_SHARE of the MBOM's machining scrap),
#                       scrap defects [(code, weight)], rework % (not planned), rework defects [(code, weight)])
MC_SCRAP_SHARE = {10: 0.15, 20: 0.60, 30: 0.0, 40: 0.25}
MC_RUN = {   # role -> run minutes per unit (L, S) for ops 10, 20, 30, 40; setup minutes per op
    "Casing": ((4.0, 2.5), (14.0, 8.0), (3.0, 2.0), (2.5, 2.0)),
    "Rotor set": ((2.0, 1.5), (7.0, 4.5), (2.0, 1.5), (2.0, 1.5)),
    "Shaft": ((3.0, 2.0), (8.0, 5.0), (1.5, 1.0), (2.0, 1.5)),
    "Cover plate": ((3.0, 2.0), (7.0, 4.0), (2.0, 1.5), (2.0, 1.5)),
    "Housing": ((4.0, 2.5), (12.0, 7.0), (3.0, 2.0), (2.5, 2.0)),      # 18-Dec: like a casing (project assumption)
}
MC_SETUP = {"Casing": (15, 45, 5, 5), "Rotor set": (15, 40, 5, 5), "Shaft": (15, 45, 5, 5),
            "Cover plate": (15, 40, 5, 5), "Housing": (15, 45, 5, 5)}       # CNC turning setup / run of shaft and rotor = the Cost Estimator's
MC_OPS = ((10, "SAW-01", None, "Saw / cut blank", [("SAW-01", 1), ("CST-01", 2)], 0, []),
          (20, "CNC-MC01", "CNC-MC02", "CNC turning", [("TRN-01", 3), ("TRN-02", 2), ("TRN-03", 2)], 0, []),
          (30, "DEBURR-01", None, "Deburr and wash", [], 0, []),
          (40, "INSP-DIM", None, "Dimensional inspection", [("DIM-01", 2), ("DIM-02", 1)], 0, []))
SA_OPS = ((10, "ASSY-KIT", None, "Kit the parts", 10, (3.0, 2.0), 0.0, [], 0, []),
          (20, "ASSY-PH", None, "Assemble pump head", 20, (18.0, 12.0), 0.3, [("ASM-01", 1)], 0, []),
          (30, "TEST-LEAK", None, "Leak test", 15, (6.0, 4.0), 0.5, [("LKT-02", 1)], 3.0,
           [("LKT-01", 3), ("LKT-03", 1)]))
FG_OPS = ((10, "ASSY-FIN", None, "Mount pump head and motor with the coupling", 20, (22.0, 12.0), 0.0, [], 0.8,
           [("MNT-01", 1)]),
          (20, "TEST-RUN", None, "Run test (flow, pressure, vibration, insulation)", 15, (10.0, 7.0), 0.3,
           [("RUN-04", 1)], 3.0, [("RUN-01", 3), ("RUN-02", 2), ("RUN-03", 2), ("ELT-01", 1)]),
          (30, "INSP-FIN", None, "Final inspection", 5, (4.0, 3.0), 0.2, [("FIN-01", 1)], 0, []),
          (40, "PACK-01", None, "Pack", 10, (6.0, 4.0), 0.0, [], 0, []))
LATE_LINE_ROLES = {"Carton": 40, "Packing tape": 40}   # finished product lines used at packing; all others at op 10
PACK_ROLES = ("Carton", "Packing tape", "Part tag")      # 18-Dec: used at the route's packing operation (PACK-01)

# 18-Dec: the routes of the other families (same tuple layout as SA_OPS / FG_OPS; all project assumptions)
SA_OPS_CP = ((10, "ASSY-KIT", None, "Kit the parts", 10, (3.0, 2.0), 0.0, [], 0, []),
             (20, "ASSY-PH", None, "Assemble pump end", 20, (16.0, 10.0), 0.3, [("ASM-01", 1)], 0, []),
             (30, "TEST-LEAK", None, "Leak test", 15, (6.0, 4.0), 0.5, [("LKT-02", 1)], 3.0,
              [("LKT-01", 3), ("LKT-03", 1)]))
SA_OPS_CU = ((10, "ASSY-KIT", None, "Kit the parts", 10, (3.0, 2.0), 0.0, [], 0, []),
             (20, "ASSY-PH", None, "Assemble pump module", 20, (16.0, 10.0), 0.3, [("ASM-01", 1)], 0, []),
             (30, "TEST-LEAK", None, "Leak test", 15, (6.0, 4.0), 0.5, [("LKT-02", 1)], 3.0,
              [("LKT-01", 3), ("LKT-03", 1)]))
SA_OPS_HM = ((10, "ASSY-KIT", None, "Kit the parts", 10, (3.0, 2.0), 0.0, [], 0, []),
             (20, "ASSY-PH", None, "Assemble rotating group", 20, (15.0, 10.0), 0.3, [("ASM-01", 1)], 0, []),
             (30, "TEST-TRQ", None, "Breakaway torque check", 10, (4.0, 3.0), 0.4, [("TRQ-02", 1)], 2.5,
              [("TRQ-01", 1)]))
FG_OPS_CP = ((10, "ASSY-FIN", None, "Mount the pump end on the motor flange", 20, (18.0, 10.0), 0.0, [], 0.8,
              [("MNT-03", 1)]),
             (20, "TEST-RUN", None, "Run test (flow, pressure, vibration, insulation)", 15, (10.0, 7.0), 0.3,
              [("RUN-04", 1)], 3.0, [("RUN-01", 3), ("RUN-05", 2), ("RUN-03", 2), ("ELT-01", 1)]),
             (30, "INSP-FIN", None, "Final inspection", 5, (4.0, 3.0), 0.2, [("FIN-01", 1)], 0, []),
             (40, "PACK-01", None, "Pack", 10, (6.0, 4.0), 0.0, [], 0, []))
FG_OPS_CU = ((10, "ASSY-CU", None, "Mount pump module and motor on the tank; fit filter, level gauge and hoses", 25,
              (40.0, 25.0), 0.0, [], 1.0, [("MNT-04", 1)]),
             (20, "TEST-RUN", None, "Run test (flow, pressure, vibration, insulation)", 15, (12.0, 8.0), 0.3,
              [("RUN-04", 1)], 3.0, [("RUN-01", 3), ("RUN-06", 2), ("RUN-03", 2), ("ELT-01", 1)]),
             (30, "INSP-FIN", None, "Final inspection", 5, (5.0, 4.0), 0.2, [("FIN-01", 1)], 0, []),
             (40, "PACK-01", None, "Pack", 15, (10.0, 6.0), 0.0, [], 0, []))
FG_OPS_HM = ((10, "ASSY-FIN", None, "Assemble housing, rotating group and end cover", 20, (25.0, 14.0), 0.0, [], 0.8,
              [("HMA-01", 1)]),
             (20, "TEST-HYD", None, "Hydraulic run test (volumetric efficiency, external leakage)", 15, (12.0, 8.0),
              0.3, [("RUH-04", 1)], 3.0, [("RUH-01", 3), ("RUH-02", 2)]),
             (30, "INSP-FIN", None, "Final inspection", 5, (4.0, 3.0), 0.2, [("FIN-01", 1)], 0, []),
             (40, "PACK-01", None, "Pack", 10, (6.0, 4.0), 0.0, [], 0, []))
FG_OPS_YP = ((10, "INSP-FIN", None, "Final inspection of the spare part", 5, (2.0, 1.5), 0.2, [("FIN-01", 1)], 0, []),
             (20, "PACK-01", None, "Tag and pack", 5, (2.0, 1.5), 0.0, [], 0, []))
# family -> its subassembly and finished-product routes, their inspection sets (INSPECTION keys) and route words
PROFILES = {
    "TP": {"sa": SA_OPS, "fg": FG_OPS, "sa_check": "Pump head", "fg_check": "Finished product",
           "sa_words": "kit, assemble, leak test",
           "fg_words": "mount pump head and motor, run test, final inspection, pack"},
    "CP": {"sa": SA_OPS_CP, "fg": FG_OPS_CP, "sa_check": "Pump head", "fg_check": "Close-coupled pump",
           "sa_words": "kit, assemble, leak test",
           "fg_words": "mount pump end on the motor, run test, final inspection, pack"},
    "HM": {"sa": SA_OPS_HM, "fg": FG_OPS_HM, "sa_check": "Rotating group", "fg_check": "Hydraulic motor",
           "sa_words": "kit, assemble, torque check",
           "fg_words": "assemble housing and rotating group, hydraulic run test, final inspection, pack"},
    "CU": {"sa": SA_OPS_CU, "fg": FG_OPS_CU, "sa_check": "Pump head", "fg_check": "Close-coupled pump",
           "sa_words": "kit, assemble, leak test",
           "fg_words": "assemble the unit, run test, final inspection, pack"},
    "YP": {"sa": None, "fg": FG_OPS_YP, "sa_check": None, "fg_check": "Spare part", "sa_words": None,
           "fg_words": "final inspection, tag and pack"},
}
PROFILES["GC"] = PROFILES["PP"] = PROFILES["TP"]       # gear and vane pumps: the trochoid pump's route

# inspection characteristics. role -> [(op_no, characteristic, unit, {size: (lower, upper)}, sample size or None
# (= every unit), the defect codes that fail it)]
# 15-Dec: EVERY limit below is an UNVERIFIED PROJECT ASSUMPTION chosen for the demonstration - not a drawing
# tolerance, not an approved specification and not a value from any standard. The plans carry this label in their
# columns limit_source and approval_status ('Unverified'). Only the insulation check (the last line of
# 'Finished product') was added on 15-Dec; the other numbers are unchanged from 14-Dec.
INSULATION = "Insulation resistance at 500 V DC"
LIMIT_SOURCE = "Project assumption - not an approved specification"
INSPECTION = {
    "Casing": [(40, "Rotor bore diameter", "mm", {"L": (120.000, 120.035), "S": (70.000, 70.030)}, 5, ("DIM-01",)),
               (40, "Bore depth", "mm", {"L": (30.020, 30.050), "S": (20.020, 20.045)}, 5, ("DIM-02", "DIM-09"))],
    "Rotor set": [(40, "Rotor outer diameter", "mm", {"L": (119.920, 119.960), "S": (69.925, 69.960)}, 5,
                   ("DIM-01",)),
                  (40, "Rotor thickness", "mm", {"L": (29.980, 30.000), "S": (19.985, 20.000)}, 5,
                   ("DIM-02", "DIM-09"))],
    "Shaft": [(40, "Bearing journal diameter", "mm", {"L": (24.987, 25.000), "S": (14.989, 15.000)}, 5, ("DIM-01",)),
              (40, "Overall length", "mm", {"L": (249.900, 250.100), "S": (159.900, 160.100)}, 5,
               ("DIM-02", "DIM-09"))],
    "Cover plate": [(40, "Face flatness", "mm", {"L": (0.0, 0.020), "S": (0.0, 0.015)}, 5, ("DIM-01",)),
                    (40, "Plate thickness", "mm", {"L": (14.950, 15.050), "S": (11.950, 12.050)}, 5,
                     ("DIM-02", "DIM-09"))],
    "Pump head": [(30, "Leak rate at 10 bar", "ml/min", {"L": (0.0, 2.0), "S": (0.0, 1.5)}, None,
                   ("LKT-01", "LKT-02", "LKT-03"))],
    "Finished product": [(20, "Flow at rated speed", "L/min", {"L": (114.0, 132.0), "S": (11.4, 13.2)}, None,
                          ("RUN-01", "RUN-04")),
                         (20, "Discharge pressure", "bar", {"L": (6.5, 7.8), "S": (2.7, 3.4)}, None,
                          ("RUN-03", "RUN-04")),
                         (20, "Vibration velocity", "mm/s", {"L": (0.0, 4.5), "S": (0.0, 2.8)}, None, ("RUN-02",)),
                         (30, "Coupling run-out", "mm", {"L": (0.0, 0.050), "S": (0.0, 0.040)}, 3, ("FIN-09",)),
                         # 15-Dec: every pump, at the run test; 1 MOhm = the lowest value that passes (project
                         # assumption); 1000 MOhm = the top of the tester's range, not a requirement
                         (20, INSULATION, "MOhm", {"L": (1.0, 1000.0), "S": (1.0, 1000.0)}, None, ("ELT-01",))],
    # 18-Dec: the families added on 18-Dec (every limit an UNVERIFIED project assumption, like the ones above)
    "Housing": [(40, "Housing bore diameter", "mm", {"L": (90.000, 90.035), "S": (55.000, 55.030)}, 5, ("DIM-01",)),
                (40, "Bore centre distance", "mm", {"L": (70.010, 70.040), "S": (45.010, 45.035)}, 5,
                 ("DIM-02", "DIM-09"))],
    "Rotating group": [(30, "Breakaway torque", "Nm", {"L": (0.0, 18.0), "S": (0.0, 8.0)}, None,
                        ("TRQ-01", "TRQ-02"))],
    "Close-coupled pump": [(20, "Flow at rated speed", "L/min", {"L": (150.0, 175.0), "S": (20.0, 24.0)}, None,
                            ("RUN-01", "RUN-04")),
                           (20, "Discharge pressure", "bar", {"L": (2.0, 2.8), "S": (0.8, 1.2)}, None,
                            ("RUN-03", "RUN-04")),
                           (20, "Vibration velocity", "mm/s", {"L": (0.0, 4.5), "S": (0.0, 2.8)}, None,
                            ("RUN-05", "RUN-06")),
                           (30, "Shaft run-out", "mm", {"L": (0.0, 0.040), "S": (0.0, 0.030)}, 3, ("FIN-07",)),
                           (20, INSULATION, "MOhm", {"L": (1.0, 1000.0), "S": (1.0, 1000.0)}, None, ("ELT-01",))],
    "Hydraulic motor": [(20, "Volumetric efficiency", "%", {"L": (92.0, 99.5), "S": (90.0, 99.5)}, None,
                         ("RUH-01", "RUH-04")),
                        (20, "External leakage at rated pressure", "ml/min", {"L": (0.0, 3.0), "S": (0.0, 2.0)}, None,
                         ("RUH-02",)),
                        (30, "Output shaft run-out", "mm", {"L": (0.0, 0.050), "S": (0.0, 0.040)}, 3, ("FIN-06",))],
    "Spare part": [(10, "Key dimension deviation", "mm", {"L": (0.0, 0.050), "S": (0.0, 0.040)}, 3,
                    ("FIN-01", "FIN-08"))],
}
for _chars in INSPECTION.values():       # medium frame (M, 1.5 - 2.2 kW): the middle of the large and small limits
    for _c in _chars:
        _c[3]["M"] = tuple(round((a + b) / 2, 3) for a, b in zip(_c[3]["L"], _c[3]["S"]))
BELOW = {"Flow at rated speed", "Discharge pressure", INSULATION,   # these fail low; every other one fails high (or both)
         "Volumetric efficiency"}
CONCESSION_SHARE = 0.02          # a sampled good piece measured marginally out (Use as is), per piece

# 15-Dec: the instrument each characteristic is measured with (kind), and the instruments (all synthetic):
# instrument_id: (kind, work centre, name). A result names one instrument of the plan's kind at the operation's work
# centre whose calibration is valid on the result date (12-monthly calibration: a project assumption).
INSTRUMENT_KIND = {
    "Rotor bore diameter": "Bore gauge", "Bore depth": "Depth gauge", "Rotor outer diameter": "Outside micrometer",
    "Rotor thickness": "Outside micrometer", "Bearing journal diameter": "Outside micrometer",
    "Overall length": "Height gauge", "Face flatness": "Dial indicator", "Plate thickness": "Outside micrometer",
    "Leak rate at 10 bar": "Leak tester", "Flow at rated speed": "Flow meter", "Discharge pressure": "Pressure gauge",
    "Vibration velocity": "Vibration meter", "Coupling run-out": "Dial indicator", INSULATION: "Insulation tester",
    # 18-Dec
    "Housing bore diameter": "Bore gauge", "Bore centre distance": "Height gauge", "Breakaway torque": "Torque meter",
    "Shaft run-out": "Dial indicator", "Volumetric efficiency": "Flow meter",
    "External leakage at rated pressure": "Leak tester", "Output shaft run-out": "Dial indicator",
    "Key dimension deviation": "Outside micrometer"}
INSTRUMENTS = {
    "GAU-01": ("Bore gauge", "INSP-DIM", "Dial bore gauge"),
    "DEP-01": ("Depth gauge", "INSP-DIM", "Digital depth gauge"),
    "MIC-01": ("Outside micrometer", "INSP-DIM", "Outside micrometer, set 1"),
    "MIC-02": ("Outside micrometer", "INSP-DIM", "Outside micrometer, set 2"),
    "HGT-01": ("Height gauge", "INSP-DIM", "Digital height gauge"),
    "DIAL-01": ("Dial indicator", "INSP-DIM", "Dial indicator on surface plate"),
    "LEAK-01": ("Leak tester", "TEST-LEAK", "Pressure-decay leak tester"),
    "FLOW-01": ("Flow meter", "TEST-RUN", "Flow meter of the run test rig"),
    "PRS-01": ("Pressure gauge", "TEST-RUN", "Discharge pressure gauge of the run test rig"),
    "VIB-01": ("Vibration meter", "TEST-RUN", "Vibration meter (velocity)"),
    "MEG-01": ("Insulation tester", "TEST-RUN", "Insulation resistance tester, 500 V DC"),
    "DIAL-02": ("Dial indicator", "INSP-FIN", "Dial indicator for coupling run-out"),
    # 18-Dec
    "TQM-01": ("Torque meter", "TEST-TRQ", "Torque meter of the rotating group fixture"),
    "FLOW-02": ("Flow meter", "TEST-HYD", "Flow meter of the hydraulic test bench"),
    "LEAK-02": ("Leak tester", "TEST-HYD", "Leakage measuring cylinder of the hydraulic test bench"),
    "MIC-03": ("Outside micrometer", "INSP-FIN", "Outside micrometer at final inspection (spare parts)"),
}
CALIBRATION_DAYS = 365           # calibration interval (project assumption)
TEST_CENTRES = ("TEST-LEAK", "TEST-RUN", "TEST-TRQ", "TEST-HYD")   # these operations have a test procedure document
OWNER = "SS Manufacturing"       # owner of every lot (no customer-owned or consigned stock in the demo)
RM_STORE = "RM-STORE"            # location of the supplier deliveries
SUBSTITUTE_APPROVER = "Production engineer (synthetic role)"
CONCESSION_APPROVER = "Quality manager (synthetic role)"

# 15-Dec: the production assumptions in one place (no register table): every one is a project assumption that
# nobody at SS Manufacturing has checked yet.
ASSUMPTIONS = [
    {"id": "PRD-01", "area": "Routes", "statement": "Machined parts: saw, CNC turning, deburr and wash, dimensional "
     "inspection; pump head: kit, assemble, leak test; pump: mount, run test, final inspection, pack.",
     "source": "Typical machining and assembly steps chosen for the demo (MC_OPS, SA_OPS, FG_OPS)"},
    {"id": "PRD-02", "area": "Operation times", "statement": "Setup and run minutes per unit of MC_RUN, MC_SETUP, "
     "SA_OPS and FG_OPS; actual = planned x 0.9 - 1.2 (8 % of operations 1.25 - 2.0); a medium frame takes the "
     "middle of large and small.", "source": "Project assumption; CNC turning setup and run of shaft and rotor "
     "follow the Cost Estimator demo"},
    {"id": "PRD-03", "area": "Working time", "statement": "Monday - Saturday 06:00 - 22:00 (two shifts); a "
     "finished-product receipt is booked at about 18:00.", "source": "Project assumption"},
    {"id": "PRD-04", "area": "Scrap rates", "statement": "Machined parts: the MBOM's machining scrap split saw 15 %, "
     "turning 60 %, inspection 25 %; pump head assemble 0.3 %, leak test 0.5 %; pump run test 0.3 %, final "
     "inspection 0.2 %; about 8 % of orders 2 - 3.5 times worse.", "source": "Project assumption"},
    {"id": "PRD-05", "area": "Rework rates", "statement": "Leak test 3 %, run test 3 % (insulation failures are a "
     "share of it), mounting 0.8 %; a seal leak replaces the seal.", "source": "Project assumption"},
    {"id": "PRD-06", "area": "Work centre rates", "statement": "Saw 450 and CNC turning 700 INR/h; deburr 350, "
     "kitting 300, assembly 450, leak test 550, run test 600, inspection 500, packing 300 INR/h.",
     "source": "Saw and CNC turning: Cost Estimator demo rates (portal/cost_demo.py); the rest assumed"},
    {"id": "PRD-07", "area": "Inspection limits", "statement": "Every lower / upper limit of INSPECTION (bores, "
     "diameters, leak rate, flow, pressure, vibration, run-out, insulation).",
     "source": LIMIT_SOURCE + "; not from a drawing, a specification or a standard"},
    {"id": "PRD-08", "area": "Inspection sampling", "statement": "Leak test, run test and insulation every unit; "
     "dimensional inspection 5 pieces per order on 2 characteristics; coupling run-out 3 pumps per order; 2 % of "
     "sampled good pieces just out of limits and accepted by concession.", "source": "Project assumption"},
    {"id": "PRD-09", "area": "Insulation check", "statement": "Every finished pump is tested at 500 V DC at the run "
     "test; it passes from 1 MOhm (1000 MOhm is the top of the tester's range); a failure is dried, resealed and "
     "tested again (ELT-01).", "source": "Project assumption added 15-Dec; not an approved specification"},
    {"id": "PRD-10", "area": "Instruments", "statement": "One synthetic instrument per kind and work centre (two "
     "outside micrometers); each is calibrated every 12 months, a few days before the previous calibration runs out.",
     "source": "Project assumption"},
    {"id": "PRD-11", "area": "Serial numbers", "statement": "Every finished pump started at final assembly gets a "
     "serial 'SN-' + order number without 'PO-' + unit number (3 digits); a scrapped pump keeps its serial. Pump "
     "heads and machined parts are traced by lot, not by serial.", "source": "Project assumption"},
    {"id": "PRD-12", "area": "Motor serials", "statement": "A motor's serial is its supplier lot number + the "
     "running number of the motor inside the lot, in the order the motors are used.",
     "source": "Project assumption (the supplier's own serials are not known)"},
    {"id": "PRD-13", "area": "As-built allocation", "statement": "The parts issued to a pump order are given to its "
     "units first in, first out: units in unit-number order, issues in issue order; replacement units have the "
     "highest unit numbers. Assembly losses are in no unit.", "source": "Project assumption"},
    {"id": "PRD-14", "area": "Release gate", "statement": "A pump is released only when its run test and insulation "
     "check finally passed, it passed final inspection (a sampled run-out out of limits only with an approved "
     "concession), the leak test of its pump head lot passed (lot level) and no NC of its order is open.",
     "source": "Project assumption"},
    {"id": "PRD-15", "area": "Deviations", "statement": "A substitute needs a deviation approved by the production "
     "engineer before the first issue; a 'Use as is' NC needs a concession approved by the quality manager when "
     "the NC is closed.", "source": "Project assumption (synthetic roles)"},
    {"id": "PRD-16", "area": "Supplier lots", "statement": "A lot is a delivery of the item's supplier 2 - 6 days "
     "before it is needed, sized for 45 days of use by the item's lot rule; price = standard cost x about 3 % a "
     "year lower before the stock date x 0.97 - 1.04.", "source": "Project assumption"},
    {"id": "PRD-17", "area": "Substitutes", "statement": "12 % of pump orders use the packing tape substitute of "
     "the MBOM.", "source": "Project assumption"},
    {"id": "PRD-18", "area": "Open non-conformances", "statement": "A scrap or concession NC found in the last 35 "
     "days before the stock date may still be open (about 60 %); rework NCs close the same day.",
     "source": "Project assumption"},
    # 18-Dec: every sold product
    {"id": "PRD-19", "area": "Scope", "statement": "Every finished product of the BOM demo that was sold gets "
     "production records: one order per real SI receipt line; a sold product WITHOUT any real SI receipt gets one "
     "simulated order per calendar quarter of its real invoices, for the units invoiced in that quarter, received 1 - "
     "8 days before the quarter's first invoice (anchor_kind 'Simulated: invoiced quarter').",
     "source": "Project assumption (the stock ledger has SI receipts for about 820 of the 3,972 sold products)"},
    {"id": "PRD-20", "area": "Routes", "statement": "Gear and vane pumps use the trochoid pump's routes; coolant pumps "
     "and coolant units a close-coupled pump run test (no coupling); hydraulic motors a torque check of the rotating "
     "group and a hydraulic run test (no motor, no insulation check); spare parts only final inspection and packing "
     "(their machined part is made like any machined component).", "source": "Project assumption"},
    {"id": "PRD-21", "area": "Capacity", "statement": "Each family turns its parts in its own cell of 4 CNC lathes "
     "(spare parts 2); the trochoid pumps' cell holds the Machine Health lathes MC01 / MC02, which the 14-Dec orders "
     "use alone; the other lathes have no sensor data.", "source": "Project assumption"},
    {"id": "PRD-22", "area": "Release gate", "statement": "A check a family does not have is 'Not required' "
     "(insulation for hydraulic motors and spare parts, the run test and the subassembly lot test for spare parts); "
     "every check the family has must pass.", "source": "Project assumption"},
]
for _a in ASSUMPTIONS:
    _a["approval_status"] = "Unverified"

# ---------- the tables ----------

SYNTHETIC = ("synthetic", "CHAR(1) NOT NULL", "'Y' = this row was generated for the demonstration (simulated "
             "production record, not real data of any company), always.")
SOURCE = ("source", "VARCHAR(160) NOT NULL", "Where the row comes from: the real fact_stock_ledger SI line it is "
          "anchored on, or the generator rule of ml/production_demo.py that made it.")
MADE_BY = ("SYNTHETIC demonstration data made by ml/production_demo.py (simulated production records, not real data "
           "of any company).")

WORK_CENTRES_TABLE = MlTable("sim_work_centres", (
    "SYNTHETIC work centres of the production demo: one row per work centre (machine, manual bench, test rig, "
    "inspection) with its hourly rate. " + MADE_BY), [
    ("work_centre_code", "VARCHAR(12) NOT NULL", "Work centre code, e.g. 'CNC-MC01', 'ASSY-PH', 'TEST-LEAK'."),
    ("work_centre_name", "VARCHAR(80) NOT NULL", "What it is."),
    ("kind", "VARCHAR(12) NOT NULL", "'machine' (a CNC lathe of sim_machines), 'cnc' (18-Dec: a CNC lathe of a family's turning cell without Machine Health data), 'manual', 'test' or 'inspection'."),
    ("machine_id", "VARCHAR(10)", "-> sim_machines.machine_id for a machine work centre (MC01 / MC02); NULL otherwise."),
    ("cell_code", "VARCHAR(12)", "18-Dec: the CNC turning cell of a lathe, 'CNC-<family>' (e.g. 'CNC-TP' = MC01, MC02, TP03, TP04): an order may turn on any lathe of its family's cell; NULL for other work centres."),
    ("hourly_rate_inr", "DECIMAL(10,2) NOT NULL", "Cost of one hour of the work centre, INR (operation cost = minutes / 60 x this rate)."),
    ("hours_per_day", "DECIMAL(5,2) NOT NULL", "Hours available per working day (two shifts, Monday - Saturday)."),
    ("rate_source", "VARCHAR(160) NOT NULL", "Where the rate comes from: the Cost Estimator's demo rate or an assumption."),
    ("valid_from", "DATE NOT NULL", "First day the work centre and its rate are valid (event time of the row)."),
    SOURCE, SYNTHETIC,
], primary_key=["work_centre_code"])

ROUTINGS_TABLE = MlTable("sim_routings", (
    "SYNTHETIC routes (as planned) of the production demo: one row per made item and route revision, keyed like a "
    "BOM (item + revision + effective dates). Operations in sim_routing_operations. " + MADE_BY), [
    ("routing_id", "VARCHAR(60) NOT NULL", "Route id 'RT-<item_code>-<revision>', e.g. 'RT-MC-TPRT-RM0008-A'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the made item the route makes."),
    ("revision", "VARCHAR(4) NOT NULL", "Route revision letter, 'A'."),
    ("effective_from", "DATE NOT NULL", "First day the revision is valid (event time of the row)."),
    ("effective_to", "DATE", "Last day it is valid; NULL = still valid."),
    ("status", "VARCHAR(12) NOT NULL", "'Approved'."),
    ("description", "VARCHAR(160) NOT NULL", "The route in words."),
    SOURCE, SYNTHETIC,
], primary_key=["routing_id"], indexes=["item_code"])

ROUTING_OPS_TABLE = MlTable("sim_routing_operations", (
    "SYNTHETIC route operations (as planned): one row per route and operation number with its work centre, planned "
    "setup and run time and planned scrap. " + MADE_BY), [
    ("routing_id", "VARCHAR(60) NOT NULL", "-> sim_routings.routing_id."),
    ("op_no", "SMALLINT NOT NULL", "Operation number: 10, 20, 30, 40 (the order the operations run in)."),
    ("work_centre_code", "VARCHAR(12) NOT NULL", "-> sim_work_centres.work_centre_code: where it is planned."),
    ("alternate_work_centre_code", "VARCHAR(12)", "-> sim_work_centres: another work centre that may do it (CNC turning: the other lathe); NULL = none."),
    ("description", "VARCHAR(120) NOT NULL", "What the operation does, e.g. 'CNC turning', 'Leak test'."),
    ("setup_min", "DECIMAL(8,2) NOT NULL", "Planned setup minutes, once per order."),
    ("run_min_per_unit", "DECIMAL(8,3) NOT NULL", "Planned run minutes per unit."),
    ("planned_scrap_pct", "DECIMAL(5,2) NOT NULL", "Planned scrap at this operation, % of the units it starts (machined parts: a share of the MBOM's machining scrap)."),
    ("defect_codes", "VARCHAR(255)", "The defect codes this operation books (scrap and rework), with their meaning."),
    ("effective_from", "DATE NOT NULL", "First day valid (the route revision's effective_from; event time of the row)."),
    ("work_instruction_doc", "VARCHAR(80)", "Document number of its work instruction in the document registry: 'WI-<routing_id without RT->-<op_no 3 digits>'."),
    SOURCE, SYNTHETIC,
], primary_key=["routing_id", "op_no"], indexes=["work_centre_code"])

INSPECTION_PLANS_TABLE = MlTable("sim_inspection_plans", (
    "SYNTHETIC inspection plans: one row per item, operation and characteristic measured, with its limits and "
    "sampling. " + MADE_BY), [
    ("plan_id", "VARCHAR(80) NOT NULL", "Plan id 'IP-<item_code>-<op_no 3 digits>-<n>', e.g. 'IP-FG00849-020-1'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the item inspected."),
    ("routing_id", "VARCHAR(60) NOT NULL", "-> sim_routings.routing_id."),
    ("op_no", "SMALLINT NOT NULL", "-> sim_routing_operations.op_no: the operation that measures it."),
    ("characteristic", "VARCHAR(80) NOT NULL", "What is measured, e.g. 'Rotor bore diameter', 'Leak rate at 10 bar', 'Flow at rated speed'."),
    ("unit", "VARCHAR(12) NOT NULL", "Unit of the measured value: 'mm', 'ml/min', 'L/min', 'bar', 'mm/s'."),
    ("nominal", "DECIMAL(14,4) NOT NULL", "Target value."),
    ("lower_limit", "DECIMAL(14,4) NOT NULL", "Lowest value that passes."),
    ("upper_limit", "DECIMAL(14,4) NOT NULL", "Highest value that passes."),
    ("sampling", "VARCHAR(12) NOT NULL", "'Every unit' (each unit tested) or 'Sample' (sample_size pieces per order)."),
    ("sample_size", "SMALLINT", "Pieces measured per order when sampling = 'Sample'; NULL for 'Every unit'."),
    ("effective_from", "DATE NOT NULL", "First day the plan is valid (event time of the row)."),
    ("limit_source", "VARCHAR(80) NOT NULL", "Where the limits come from: 'Project assumption - not an approved specification' (every plan: the limits are not from a drawing, a specification or a standard)."),
    ("approval_status", "VARCHAR(12) NOT NULL", "'Unverified' = nobody has approved the limits (every plan)."),
    ("spec_doc", "VARCHAR(80) NOT NULL", "Document number of the specification the limits should come from: 'SPEC-<item_code>-<op_no 3 digits>'."),
    ("test_procedure_doc", "VARCHAR(80)", "Test operations (leak test, run test): document number of the test procedure, 'TPR-<item_code>-<op_no 3 digits>'; NULL for inspections."),
    ("instrument_kind", "VARCHAR(30) NOT NULL", "Kind of instrument it is measured with, e.g. 'Bore gauge', 'Leak tester', 'Insulation tester' (-> sim_instruments.kind)."),
    SOURCE, SYNTHETIC,
], primary_key=["plan_id"], indexes=["item_code"])

ORDERS_TABLE = MlTable("sim_production_orders", (
    "SYNTHETIC production orders (order view): one row per order. A finished-product order is anchored on one real "
    "'SI' receipt line of fact_stock_ledger (same quantity and date) or, for a sold product without any real SI "
    "receipt, on the units it invoiced in a calendar quarter (anchor_kind); its subassembly and machined-component "
    "orders feed it (parent_order_no). " + MADE_BY), [
    ("order_no", "VARCHAR(20) NOT NULL", "Order number 'PO-<family>-NNNN' (finished product, e.g. 'PO-TP-0001'; family TP, CP, HM, GC, PP, CU or YP), 'PO-TP-0001-SA' (its subassembly), 'PO-TP-0001-CS' / -RT / -SH / -CV / -HS (its machined casing, rotor set, shaft, cover plate, housing)."),
    ("order_level", "VARCHAR(20) NOT NULL", "'Finished product', 'Subassembly' or 'Machined component'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the item made."),
    ("parent_order_no", "VARCHAR(20)", "-> sim_production_orders.order_no of the order this one feeds; NULL for a finished-product order."),
    ("top_order_no", "VARCHAR(20) NOT NULL", "The finished-product order of the tree (itself for a finished-product order)."),
    ("bom_id", "VARCHAR(60) NOT NULL", "-> sim_bom_headers.bom_id: the MBOM revision effective on order_date."),
    ("routing_id", "VARCHAR(60) NOT NULL", "-> sim_routings.routing_id: the route revision effective on order_date."),
    ("planned_qty", "INT NOT NULL", "Quantity to make (finished product: the real SI quantity)."),
    ("started_qty", "INT NOT NULL", "Units started at the first operation (machined part: the raw kit incl. machining scrap; replacements of scrapped units included)."),
    ("good_qty", "INT NOT NULL", "Good units out of the last operation = quantity received."),
    ("scrap_qty", "INT NOT NULL", "Units scrapped over all operations (started = good + scrap)."),
    ("rework_qty", "INT NOT NULL", "Units reworked (they passed afterwards and are in good_qty)."),
    ("order_date", "DATE NOT NULL", "The date its BOM and route revisions are taken at: the date of the tree's finished-product order (its real SI posting date), the same for every order of the tree."),
    ("released_at", "DATETIME NOT NULL", "When the order was released (event time of the row)."),
    ("planned_start", "DATETIME NOT NULL", "Planned start (backwards from the planned finish with planned times)."),
    ("planned_finish", "DATETIME NOT NULL", "Planned finish (due)."),
    ("actual_start", "DATETIME NOT NULL", "Setup start of the first operation."),
    ("actual_finish", "DATETIME NOT NULL", "Run end of the last operation."),
    ("status", "VARCHAR(12) NOT NULL", "'Closed' (received and settled) or 'Completed' (received in the last 30 days before the stock date or an NC still open)."),
    ("anchor_kind", "VARCHAR(30) NOT NULL", "18-Dec: what the tree's finished-product order is anchored on: 'Real SI receipt' (a real fact_stock_ledger SI line: quantity and date) or 'Simulated: invoiced quarter' (a sold product without any real SI receipt: the units it invoiced in a calendar quarter, received 1 - 8 days before the quarter's first invoice - no real receipt exists). The same for every order of the tree."),
    ("source_document_no", "VARCHAR(50)", "Finished-product order: the real fact_stock_ledger document_no of the SI line, e.g. 'SI 7'; NULL for other orders and for a simulated anchor."),
    ("source_doc_row", "INT", "Finished-product order: the real doc_row of that SI line; NULL for other orders."),
    ("planned_material_cost_inr", "DECIMAL(15,2) NOT NULL", "Good output x gross MBOM quantity x sim_items.std_cost_inr, over the order's BOM lines (material only)."),
    ("actual_material_cost_inr", "DECIMAL(15,2) NOT NULL", "Sum of the order's issues at their lot prices (material only; a made component at its order's material cost per unit)."),
    ("planned_operation_cost_inr", "DECIMAL(15,2) NOT NULL", "Sum over the route of (setup + run minutes per unit x good output) / 60 x hourly rate."),
    ("actual_operation_cost_inr", "DECIMAL(15,2) NOT NULL", "Sum of the order's operation logs: (setup + run + downtime minutes) / 60 x hourly rate."),
    ("scrap_material_cost_inr", "DECIMAL(15,2) NOT NULL", "Material in the scrapped units at actual lot prices."),
    SOURCE, SYNTHETIC,
], primary_key=["order_no"], indexes=["item_code", "parent_order_no", "top_order_no"])

LOTS_TABLE = MlTable("sim_material_lots", (
    "SYNTHETIC material lots production issues from: one row per supplier delivery of a bought item, and one per "
    "lot made in the plant (a subassembly or machined-component order's receipt, lot_no = its finished_lot_no). "
    + MADE_BY), [
    ("lot_no", "VARCHAR(40) NOT NULL", "Lot number: supplier delivery 'LOT-<item_code>-<NNN>' (e.g. 'LOT-RM0008-003'); made lot 'FL-TP-0001-RT' (= sim_production_receipts.finished_lot_no)."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("lot_kind", "VARCHAR(20) NOT NULL", "'Supplier delivery' or 'Production receipt'."),
    ("supplier_id", "VARCHAR(8)", "-> sim_suppliers.supplier_id (fictional) of a supplier delivery; NULL for a made lot."),
    ("source_order_no", "VARCHAR(20)", "-> sim_production_orders.order_no that made the lot; NULL for a supplier delivery."),
    ("received_at", "DATETIME NOT NULL", "When the lot was received (event time of the row)."),
    ("received_qty", "DECIMAL(15,4) NOT NULL", "Quantity received, in the item's unit."),
    ("unit_price_inr", "DECIMAL(15,2) NOT NULL", "Actual price per unit, INR: supplier lot = its price; made lot = its order's actual material cost per good unit."),
    ("supplier_batch", "VARCHAR(20)", "The supplier's batch / heat number (synthetic); NULL for a made lot."),
    ("certificate_doc", "VARCHAR(60)", "Document number of its material certificate in the registry, 'MTC-<lot_no>' (raw stock and seals); NULL otherwise."),
    ("owner", "VARCHAR(40) NOT NULL", "Who owns the stock of the lot: 'SS Manufacturing' (every lot)."),
    ("location_code", "VARCHAR(10) NOT NULL", "Where the lot is kept: 'RM-STORE' (supplier deliveries) or 'WIP' (made subassemblies and machined parts). Finished lots: sim_production_receipts.warehouse_code."),
    SOURCE, SYNTHETIC,
], primary_key=["lot_no"], indexes=["item_code", "source_order_no"])

ISSUES_TABLE = MlTable("sim_material_issues", (
    "SYNTHETIC material issues (as built): one row per issue of one lot to one order and MBOM line. Per order and "
    "line: Normal + Replacement for scrap = units that reached the consuming operation x qty_per; Assembly loss "
    "and Rework replacement come on top. Material variance = issued - good output x gross_qty_per. " + MADE_BY), [
    ("issue_id", "VARCHAR(12) NOT NULL", "Issue id 'MI-000001' (in time order)."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("bom_id", "VARCHAR(60) NOT NULL", "-> sim_mbom_lines.bom_id: the order's MBOM revision."),
    ("bom_line_no", "SMALLINT NOT NULL", "-> sim_mbom_lines.line_no: the MBOM line the issue fulfils."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code issued (the line's component, or its substitute)."),
    ("lot_no", "VARCHAR(40) NOT NULL", "-> sim_material_lots.lot_no issued from (first in, first out)."),
    ("qty", "DECIMAL(15,4) NOT NULL", "Quantity issued, in the item's unit."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of qty."),
    ("issued_at", "DATETIME NOT NULL", "When it was issued (event time of the row)."),
    ("op_no", "SMALLINT NOT NULL", "The route operation that uses the material."),
    ("reason", "VARCHAR(24) NOT NULL", "'Normal' (the kit), 'Replacement for scrap' (parts for units that replace scrapped ones), 'Assembly loss' (lost or wasted in use) or 'Rework replacement' (a part replaced in rework, nc_no says which)."),
    ("substitute_used", "CHAR(1) NOT NULL", "'Y' = the substitute of sim_mbom_substitutes was issued instead of the line's component."),
    ("nc_no", "VARCHAR(12)", "-> sim_nonconformances.nc_no of a 'Rework replacement'; NULL otherwise."),
    ("std_unit_cost_inr", "DECIMAL(15,2)", "sim_items.std_cost_inr of the item issued (planned price)."),
    ("unit_cost_inr", "DECIMAL(15,2) NOT NULL", "Actual price per unit = the lot's unit_price_inr."),
    ("cost_inr", "DECIMAL(15,2) NOT NULL", "qty x unit_cost_inr."),
    ("deviation_no", "VARCHAR(10)", "-> sim_deviations.deviation_no: the approved deviation that allows a substitute (every issue with substitute_used 'Y'); NULL otherwise."),
    SOURCE, SYNTHETIC,
], primary_key=["issue_id"], indexes=["order_no", "lot_no", "item_code",
                                       # covering: the app's material cost split and lot checks over all issues
                                       ("lot_no", "order_no", "reason", "cost_inr", "item_code", "qty", "issued_at")])

OPLOG_TABLE = MlTable("sim_operation_logs", (
    "SYNTHETIC operation logs (as built): one row per order and route operation with its times, quantities, "
    "scrap, rework, downtime and cost. Only CNC turning has a machine. " + MADE_BY), [
    ("log_id", "VARCHAR(12) NOT NULL", "Log id 'OL-000001' (in time order)."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("routing_id", "VARCHAR(60) NOT NULL", "-> sim_routing_operations.routing_id."),
    ("op_no", "SMALLINT NOT NULL", "-> sim_routing_operations.op_no."),
    ("work_centre_code", "VARCHAR(12) NOT NULL", "-> sim_work_centres.work_centre_code where it ran."),
    ("machine_id", "VARCHAR(10)", "-> sim_machines.machine_id (CNC turning only); NULL for other operations."),
    ("operator_code", "VARCHAR(10) NOT NULL", "Operator or inspector code (synthetic, e.g. 'OPR-03', 'QC-02')."),
    ("setup_start", "DATETIME NOT NULL", "Setup start."),
    ("setup_end", "DATETIME NOT NULL", "Setup end."),
    ("run_start", "DATETIME NOT NULL", "Run start."),
    ("run_end", "DATETIME NOT NULL", "Run end: the operation is confirmed (event time of the row)."),
    ("planned_setup_min", "DECIMAL(8,2) NOT NULL", "Planned setup minutes (route)."),
    ("actual_setup_min", "DECIMAL(8,2) NOT NULL", "Actual setup minutes."),
    ("planned_run_min", "DECIMAL(10,2) NOT NULL", "Planned run minutes for the units it started (input_qty x run_min_per_unit)."),
    ("actual_run_min", "DECIMAL(10,2) NOT NULL", "Actual run minutes (rework included, downtime not)."),
    ("downtime_min", "DECIMAL(8,2) NOT NULL", "Minutes stopped during the run."),
    ("downtime_reason", "VARCHAR(60)", "Why it stopped; NULL without downtime."),
    ("input_qty", "INT NOT NULL", "Units that reached the operation."),
    ("good_qty", "INT NOT NULL", "Units passed on (input - scrap; reworked units included)."),
    ("scrap_qty", "INT NOT NULL", "Units scrapped here."),
    ("rework_qty", "INT NOT NULL", "Units reworked here (then passed)."),
    ("scrap_reason", "VARCHAR(80)", "The most frequent scrap defect here, 'code - description'; NULL without scrap (all reasons: sim_nonconformances)."),
    ("planned_cost_inr", "DECIMAL(15,2) NOT NULL", "(planned setup + planned run minutes) / 60 x hourly rate."),
    ("actual_cost_inr", "DECIMAL(15,2) NOT NULL", "(actual setup + actual run + downtime minutes) / 60 x hourly rate."),
    SOURCE, SYNTHETIC,
], primary_key=["log_id"], indexes=[
    "order_no", "work_centre_code", "machine_id",
    # the Knowledge graph trace of a work centre in a period (graph_trace.py; SAW-01 ~20 s -> fast)
    ("work_centre_code", "run_start", "order_no"),
    # covering, in operation order: the app's operation cost split, cycle times and checks over all logs
    ("order_no", "op_no", "routing_id", "work_centre_code", "input_qty", "good_qty", "scrap_qty", "rework_qty",
     "planned_setup_min", "planned_run_min", "actual_setup_min", "actual_run_min", "downtime_min",
     "planned_cost_inr", "actual_cost_inr")])

RESULTS_TABLE = MlTable("sim_inspection_results", (
    "SYNTHETIC inspection results: one row per order, characteristic (plan), unit or sample and attempt. Every "
    "failure is on a non-conformance. " + MADE_BY), [
    ("result_id", "VARCHAR(12) NOT NULL", "Result id 'IR-000001'."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("plan_id", "VARCHAR(80) NOT NULL", "-> sim_inspection_plans.plan_id: what was measured, with its limits."),
    ("op_no", "SMALLINT NOT NULL", "The operation that measured it."),
    ("sample_no", "INT NOT NULL", "Unit number in the order (every-unit tests) or sample number (1 - sample size)."),
    ("attempt", "TINYINT NOT NULL", "1 = first test; 2 = test again after rework."),
    ("measured_value", "DECIMAL(14,4) NOT NULL", "The measured value, in the plan's unit."),
    ("result", "VARCHAR(4) NOT NULL", "'Pass' (inside the plan's limits) or 'Fail'."),
    ("measured_at", "DATETIME NOT NULL", "When it was measured (event time of the row)."),
    ("nc_no", "VARCHAR(12)", "-> sim_nonconformances.nc_no of a failure; NULL for a pass."),
    ("instrument_id", "VARCHAR(10) NOT NULL", "-> sim_instruments.instrument_id it was measured with (of the plan's instrument_kind, at the operation's work centre, calibrated on the result date)."),
    ("serial_no", "VARCHAR(24)", "-> sim_serials.serial_no of the finished pump measured (finished-product orders: every unit at the run test, the sampled pumps at final inspection); NULL for other orders."),
    SOURCE, SYNTHETIC,
], primary_key=["result_id"], indexes=["order_no", "plan_id", "serial_no",
                                        ("order_no", "attempt", "result")])     # the app's first-pass sums

NC_TABLE = MlTable("sim_nonconformances", (
    "SYNTHETIC non-conformances: one row per order, operation, defect code and disposition, with the units "
    "affected. " + MADE_BY), [
    ("nc_no", "VARCHAR(12) NOT NULL", "Non-conformance number 'NC-00001' (in time order)."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("op_no", "SMALLINT NOT NULL", "The route operation where it was found."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code of the order."),
    ("lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no of the material the defect points at (e.g. the raw lot of a casting defect, the seal lot of a seal leak); NULL when none."),
    ("defect_code", "VARCHAR(8) NOT NULL", "Defect code, e.g. 'TRN-01', 'LKT-01', 'RUN-02'."),
    ("defect_description", "VARCHAR(120) NOT NULL", "What the defect is."),
    ("qty_affected", "INT NOT NULL", "Units affected."),
    ("disposition", "VARCHAR(12) NOT NULL", "'Scrap', 'Rework' or 'Use as is' (accepted by concession)."),
    ("detected_at", "DATETIME NOT NULL", "When it was found (event time of the row)."),
    ("closed_at", "DATETIME", "When it was closed; NULL = still open."),
    ("status", "VARCHAR(8) NOT NULL", "'Open' or 'Closed'."),
    SOURCE, SYNTHETIC,
], primary_key=["nc_no"], indexes=["order_no", "lot_no", "defect_code"])

RECEIPTS_TABLE = MlTable("sim_production_receipts", (
    "SYNTHETIC production receipts: one row per order = one finished lot. For a finished-product order the "
    "quantity, date and document equal the real SI line of fact_stock_ledger. " + MADE_BY), [
    ("finished_lot_no", "VARCHAR(24) NOT NULL", "Finished lot 'FL-' + the order number without 'PO-', e.g. 'FL-TP-0001', 'FL-TP-0001-SA'."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code received."),
    ("order_level", "VARCHAR(20) NOT NULL", "'Finished product', 'Subassembly' or 'Machined component'."),
    ("qty_received", "INT NOT NULL", "Units received = good output of the order's last operation."),
    ("received_at", "DATETIME NOT NULL", "When it was received (event time of the row); a finished product: on the real SI posting date."),
    ("receipt_doc_no", "VARCHAR(50) NOT NULL", "Receipt document: the real SI document_no (finished product anchored on a real SI line), 'SIM-FGR-<family>-NNNN' (18-Dec: a finished-product order with a simulated anchor - no real receipt document) or 'SIM-GR-00001' (internal receipt)."),
    ("receipt_doc_row", "INT NOT NULL", "Row of the receipt document (the real doc_row for a finished product)."),
    ("warehouse_code", "VARCHAR(10) NOT NULL", "Store received into: the SI line's warehouse_code, or 'WIP' (made parts)."),
    ("unit_material_cost_inr", "DECIMAL(15,2) NOT NULL", "Actual material cost per unit received."),
    SOURCE, SYNTHETIC,
], primary_key=["finished_lot_no"], indexes=["order_no", "item_code"])

# ---------- 15-Dec: frozen requirements, serials, as-built, deviations, instruments ----------

REQUIREMENTS_TABLE = MlTable("sim_order_requirements", (
    "SYNTHETIC production-order BOM (frozen requirements): one row per order and MBOM line of the order's BOM "
    "revision, copied when the order was released. A later BOM revision (also a proposed one) never changes these "
    "rows. Issued quantities are summed from sim_material_issues (bom_line_no), never stored here. " + MADE_BY), [
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no."),
    ("bom_id", "VARCHAR(60) NOT NULL", "-> sim_bom_headers.bom_id: the order's MBOM revision (= sim_production_orders.bom_id)."),
    ("line_no", "SMALLINT NOT NULL", "-> sim_mbom_lines.line_no (= sim_material_issues.bom_line_no)."),
    ("component_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the component of the line."),
    ("role", "VARCHAR(40) NOT NULL", "The role of the component, e.g. 'Pump head', 'Motor', 'Raw stock of Casing'."),
    ("qty_per", "DECIMAL(12,4) NOT NULL", "Quantity per unit made, without scrap (copied from the MBOM line)."),
    ("scrap_pct", "DECIMAL(5,2) NOT NULL", "Planned scrap of the line, % (copied)."),
    ("gross_qty_per", "DECIMAL(12,6) NOT NULL", "qty_per x (1 + scrap_pct / 100) (copied)."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of the quantities."),
    ("planned_qty", "INT NOT NULL", "The order's planned quantity."),
    ("required_qty", "DECIMAL(15,4) NOT NULL", "planned_qty x gross_qty_per; the raw stock of a machined part is rounded UP to whole pieces (the raw kit the order starts)."),
    ("op_no", "SMALLINT NOT NULL", "The route operation that uses the line (finished pump: carton and packing tape at packing, op 40; every other line at the first operation)."),
    ("substitute_allowed", "CHAR(1) NOT NULL", "'Y' = sim_mbom_substitutes allows a substitute for the line (it needs an approved deviation when used)."),
    ("substitute_item_code", "VARCHAR(40)", "-> sim_items.item_code of the allowed substitute; NULL when none."),
    ("frozen_at", "DATETIME NOT NULL", "When the requirement was frozen = the order's released_at (event time of the row)."),
    SOURCE, SYNTHETIC,
], primary_key=["order_no", "line_no"], indexes=["component_item_code"])

SERIALS_TABLE = MlTable("sim_serials", (
    "SYNTHETIC serial numbers of the finished pumps: one row per pump started at final assembly (a scrapped pump "
    "keeps its serial), with its release decision. Released = every required check passed and no open NC of its "
    "order; Held = in stock (received) but not released. " + MADE_BY), [
    ("serial_no", "VARCHAR(24) NOT NULL", "Serial number 'SN-' + the order number without 'PO-' + unit number, e.g. 'SN-TP-0001-001'."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no (a finished-product order)."),
    ("finished_lot_no", "VARCHAR(24) NOT NULL", "-> sim_production_receipts.finished_lot_no of its order."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the pump."),
    ("unit_no", "SMALLINT NOT NULL", "Unit number in the order (= sim_inspection_results.sample_no at the run test)."),
    ("status", "VARCHAR(10) NOT NULL", "'Released', 'Held' (received, not released) or 'Scrapped'."),
    ("assembled_at", "DATETIME NOT NULL", "When it was assembled at final assembly (op 10; event time of the row)."),
    ("released_at", "DATETIME", "When it was released (after the receipt and after the order's last NC was closed); NULL when Held or Scrapped."),
    ("scrap_op_no", "SMALLINT", "The operation it was scrapped at; NULL when not scrapped."),
    ("nc_no", "VARCHAR(12)", "-> sim_nonconformances.nc_no behind the status: the scrap NC of a Scrapped pump, the first open NC of its order for a Held one; NULL when Released."),
    ("run_test_result", "VARCHAR(12) NOT NULL", "Its last run test result over the every-unit characteristics of its finished-product route except insulation (flow, pressure, vibration; a hydraulic motor: efficiency and leakage): 'Pass', 'Fail', 'Not reached' or 'Not required' (18-Dec: spare parts have no run test)."),
    ("insulation_result", "VARCHAR(12) NOT NULL", "Its last insulation check result (every motor-driven unit, at the run test): 'Pass', 'Fail', 'Not reached' or 'Not required' (18-Dec: hydraulic motors and spare parts have no insulation check)."),
    ("final_inspection_result", "VARCHAR(20) NOT NULL", "'Pass', 'Pass by concession' (a sampled characteristic of final inspection - e.g. the coupling run-out - out of limits, accepted with a deviation), 'Fail' (scrapped at final inspection) or 'Not reached'."),
    ("leak_test_result", "VARCHAR(12) NOT NULL", "The every-unit test of its subassembly LOT (lot level: subassemblies have no serial; the leak test of a pump head / pump end / pump module, 18-Dec the torque check of a hydraulic motor's rotating group): 'Pass' = every unit received in the lot passed its last test; else 'Fail'; 'Not required' for a spare part (no subassembly)."),
    ("release_note", "VARCHAR(255) NOT NULL", "Why it has its status, in words."),
    ("required_documents", "TEXT", "Documents a release needs, '; '-separated: DRG-<item>, the WI- documents of its route, the MTC- certificates of the lots in its as-built (down to the raw stock, lot level) and its test report TR-<serial_no>; NULL when Scrapped."),
    ("test_report_doc", "VARCHAR(30)", "Document number of its test report 'TR-<serial_no>'; NULL when Scrapped."),
    ("location_code", "VARCHAR(10)", "Where the pump is: the receipt's warehouse_code (Released and Held); NULL when Scrapped."),
    SOURCE, SYNTHETIC,
], primary_key=["serial_no"], indexes=["order_no", "status", "item_code"])

AS_BUILT_TABLE = MlTable("sim_as_built_lines", (
    "SYNTHETIC as-built BOM of every finished pump serial: one row per part (and lot) it consumed, allocated from "
    "its order's issues first in, first out. Per order, item and lot: as-built + assembly losses = issued. " + MADE_BY), [
    ("serial_no", "VARCHAR(24) NOT NULL", "-> sim_serials.serial_no."),
    ("line", "SMALLINT NOT NULL", "Line number inside the serial's as-built (1, 2 ...)."),
    ("bom_line_no", "SMALLINT NOT NULL", "-> sim_order_requirements.line_no of its order: the requirement it fulfils."),
    ("role", "VARCHAR(40) NOT NULL", "Role of the line, e.g. 'Pump head', 'Motor', 'Coupling'."),
    ("component_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code consumed (the line's component or its substitute)."),
    ("lot_no", "VARCHAR(40) NOT NULL", "-> sim_material_lots.lot_no it came from (a pump head: the made lot of its subassembly order)."),
    ("qty", "DECIMAL(15,4) NOT NULL", "Quantity consumed by this pump from this lot, in the item's unit."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of qty."),
    ("issue_id", "VARCHAR(12) NOT NULL", "-> sim_material_issues.issue_id the quantity was taken from."),
    ("component_serial", "VARCHAR(50)", "The motor's serial: '<lot_no>-<NNN>' (supplier lot + running number in the lot); NULL for other parts."),
    ("deviation_no", "VARCHAR(10)", "-> sim_deviations.deviation_no: a substitute's deviation, or the concession on this pump's coupling run-out; NULL otherwise."),
    ("consumed_at", "DATETIME NOT NULL", "When the pump used it (its time at the consuming operation; event time of the row)."),
    SOURCE, SYNTHETIC,
], primary_key=["serial_no", "line"], indexes=["lot_no", "component_serial", "component_item_code",
                                                "deviation_no"])

DEVIATIONS_TABLE = MlTable("sim_deviations", (
    "SYNTHETIC deviations: one row per approved (or pending) departure from the plan - a substitute issued instead "
    "of the BOM component, or a concession to use a non-conforming item as it is ('Use as is' NC). " + MADE_BY), [
    ("deviation_no", "VARCHAR(10) NOT NULL", "Deviation number 'DEV-00001' (in time order)."),
    ("order_no", "VARCHAR(20) NOT NULL", "-> sim_production_orders.order_no it is for."),
    ("kind", "VARCHAR(12) NOT NULL", "'Substitute' or 'Concession'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the substitute issued, or the item accepted by concession (the order's item)."),
    ("bom_line_no", "SMALLINT", "Substitute: the requirement line (-> sim_order_requirements.line_no); NULL for a concession."),
    ("lot_no", "VARCHAR(40)", "Concession: the lot the NC points at; NULL for a substitute (it covers every lot of the substitute the order issues)."),
    ("nc_no", "VARCHAR(12)", "Concession: -> sim_nonconformances.nc_no ('Use as is'); NULL for a substitute."),
    ("reason", "VARCHAR(255) NOT NULL", "Why, in words."),
    ("status", "VARCHAR(10) NOT NULL", "'Approved' or 'Pending' (a concession whose NC is still open)."),
    ("requested_at", "DATETIME NOT NULL", "When it was requested (event time of the row)."),
    ("approved_by", "VARCHAR(60)", "Who approved it (a synthetic role, e.g. 'Quality manager (synthetic role)'); NULL when Pending."),
    ("approved_at", "DATETIME", "When it was approved (a substitute: before its first issue; a concession: when its NC was closed); NULL when Pending."),
    SOURCE, SYNTHETIC,
], primary_key=["deviation_no"], indexes=["order_no", "nc_no"])

INSTRUMENTS_TABLE = MlTable("sim_instruments", (
    "SYNTHETIC measuring and test instruments of the inspection and test work centres, with their calibration "
    "status. Calibration history: sim_instrument_calibrations. " + MADE_BY), [
    ("instrument_id", "VARCHAR(10) NOT NULL", "Instrument id, e.g. 'GAU-01', 'MIC-02', 'LEAK-01', 'FLOW-01', 'MEG-01'."),
    ("instrument_name", "VARCHAR(80) NOT NULL", "What it is."),
    ("kind", "VARCHAR(30) NOT NULL", "Kind (= sim_inspection_plans.instrument_kind), e.g. 'Bore gauge', 'Insulation tester'."),
    ("work_centre_code", "VARCHAR(12) NOT NULL", "-> sim_work_centres.work_centre_code where it is used."),
    ("in_service_from", "DATE NOT NULL", "First day in use (event time of the row)."),
    ("last_calibrated_on", "DATE NOT NULL", "Date of its newest calibration."),
    ("calibration_due", "DATE NOT NULL", "Its newest calibration is valid until this date."),
    ("calibration_interval_days", "SMALLINT NOT NULL", "Days between calibrations (project assumption: 365)."),
    ("status", "VARCHAR(20) NOT NULL", "'In use' (calibration valid on the stock date) or 'Calibration overdue'."),
    SOURCE, SYNTHETIC,
], primary_key=["instrument_id"], indexes=["work_centre_code"])

CALIBRATIONS_TABLE = MlTable("sim_instrument_calibrations", (
    "SYNTHETIC calibrations of the instruments: one row per calibration and its validity. A result's instrument "
    "must have a calibration valid on the result date. " + MADE_BY), [
    ("calibration_id", "VARCHAR(20) NOT NULL", "Calibration id 'CAL-<instrument_id>-<NN>', e.g. 'CAL-GAU-01-03'."),
    ("instrument_id", "VARCHAR(10) NOT NULL", "-> sim_instruments.instrument_id."),
    ("calibrated_on", "DATE NOT NULL", "Date of the calibration (event time of the row); valid from this day."),
    ("valid_until", "DATE NOT NULL", "Last day the calibration is valid (calibrated_on + the interval)."),
    ("result", "VARCHAR(10) NOT NULL", "'Pass'."),
    ("certificate_doc", "VARCHAR(30) NOT NULL", "Document number of its calibration certificate 'CC-<instrument_id>-<NN>'."),
    SOURCE, SYNTHETIC,
], primary_key=["calibration_id"], indexes=["instrument_id"])

TABLES = [WORK_CENTRES_TABLE, ROUTINGS_TABLE, ROUTING_OPS_TABLE, INSPECTION_PLANS_TABLE, ORDERS_TABLE, LOTS_TABLE,
          ISSUES_TABLE, OPLOG_TABLE, RESULTS_TABLE, NC_TABLE, RECEIPTS_TABLE,
          REQUIREMENTS_TABLE, SERIALS_TABLE, AS_BUILT_TABLE, DEVIATIONS_TABLE, INSTRUMENTS_TABLE, CALIBRATIONS_TABLE]
EVENT_TIME = {"sim_work_centres": "valid_from", "sim_routings": "effective_from",
              "sim_routing_operations": "effective_from", "sim_inspection_plans": "effective_from",
              "sim_production_orders": "released_at", "sim_material_lots": "received_at",
              "sim_material_issues": "issued_at", "sim_operation_logs": "run_end",
              "sim_inspection_results": "measured_at", "sim_nonconformances": "detected_at",
              "sim_production_receipts": "received_at", "sim_order_requirements": "frozen_at",
              "sim_serials": "assembled_at", "sim_as_built_lines": "consumed_at", "sim_deviations": "requested_at",
              "sim_instruments": "in_service_from", "sim_instrument_calibrations": "calibrated_on"}
READS = ("sim_items", "sim_bom_headers", "sim_mbom_lines", "sim_mbom_substitutes", "sim_item_planning", "sim_suppliers")


def table_definitions():
    """The definitions of this command's tables for documentation (stage 4: data dictionary, chat registration):
    [{"name", "comment", "columns": [(name, MySQL type, comment)], "primary_key", "event_time"}]."""
    return [{"name": t.name, "comment": t.comment, "columns": list(t.columns), "primary_key": list(t.primary_key),
             "event_time": EVENT_TIME[t.name]} for t in TABLES]


# ---------- small helpers ----------

def _rng(*key):
    """A random generator that depends only on SEED and the key: the same numbers on every run."""
    return random.Random(f"{SEED}:" + ":".join(str(k) for k in key))


def _binomial(rng, n, p):
    return sum(1 for _ in range(int(n)) if rng.random() < p)


def _workday(day):
    return day.weekday() < 6                     # Monday - Saturday


def add_work(t, minutes):
    """t + minutes of WORKING time (Monday - Saturday, DAY_START - DAY_END)."""
    left = float(minutes)
    while True:
        start, end = datetime.combine(t.date(), DAY_START), datetime.combine(t.date(), DAY_END)
        if not _workday(t.date()) or t >= end:
            t = datetime.combine(t.date() + timedelta(days=1), DAY_START)
            continue
        t = max(t, start)
        room = (end - t).total_seconds() / 60
        if left <= room:
            return t + timedelta(minutes=left)
        left -= room
        t = datetime.combine(t.date() + timedelta(days=1), DAY_START)


def sub_work(t, minutes):
    """t - minutes of WORKING time (the inverse of add_work)."""
    left = float(minutes)
    while True:
        start, end = datetime.combine(t.date(), DAY_START), datetime.combine(t.date(), DAY_END)
        if not _workday(t.date()) or t <= start:
            t = datetime.combine(t.date() - timedelta(days=1), DAY_END)
            continue
        t = min(t, end)
        room = (t - start).total_seconds() / 60
        if left <= room:
            return t - timedelta(minutes=left)
        left -= room
        t = datetime.combine(t.date() - timedelta(days=1), DAY_END)


def _overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end


class _Busy:
    """The busy (start, end) spans of one machine, sorted by start and never overlapping one another (18-Dec: a
    bisect search instead of a scan of every span - the same answers, quick with thousands of orders)."""

    def __init__(self, spans=()):
        self.spans = sorted(spans)
        self.starts = [a for a, _ in self.spans]

    def add(self, start, end):
        i = bisect.bisect_left(self.starts, start)
        self.starts.insert(i, start)
        self.spans.insert(i, (start, end))

    def clash_start(self, start, finish):
        """The earliest start of the spans that overlap [start, finish), or None. The spans do not overlap one
        another, so their ends grow with their starts: the overlapping ones are the last spans that start before
        `finish`, back to the first one that ends after `start`."""
        j = bisect.bisect_left(self.starts, finish) - 1
        first = None
        while j >= 0 and self.spans[j][1] > start:
            first = self.spans[j][0]
            j -= 1
        return first


def _place(latest_end, minutes, busy=()):
    """The latest working-time window of `minutes` that ends by latest_end and overlaps no busy (start, end).
    busy: a list of spans or a _Busy (18-Dec)."""
    end = latest_end
    if isinstance(busy, _Busy):
        while True:
            start = add_work(sub_work(end, minutes), 0)
            finish = add_work(start, minutes)
            first = busy.clash_start(start, finish)
            if first is None:
                return start, finish
            end = first
    while True:
        start = add_work(sub_work(end, minutes), 0)
        finish = add_work(start, minutes)
        clash = [b for b in busy if _overlaps(start, finish, b[0], b[1])]
        if not clash:
            return start, finish
        end = min(b[0] for b in clash)


def _time_factor(rng):
    """actual / planned time: mostly 0.9 - 1.2, sometimes a long tail."""
    return rng.uniform(1.25, 2.0) if rng.random() < 0.08 else rng.uniform(0.9, 1.2)


def _num(value):
    return None if value is None else float(value)


def _lot_size(need, minimum, multiple):
    return material_plan.lot_size(max(float(need), EPS), float(minimum or 0), float(multiple or 1) or 1.0)


# ---------- master data: work centres, routes, inspection plans ----------

NOT_FOR_PRODUCTION = ("Proposed", "Draft", "Rejected", "Withdrawn")    # 15-Dec: BOM revisions orders never use


def _for_production(header):
    """False for a BOM revision that is not approved for production (e.g. a 'Proposed' revision C): orders never
    use it. Works with and without the approval_status column of sim_bom_headers (added by the BOM demo 15-Dec)."""
    return not any(str(header.get(k) or "") in NOT_FOR_PRODUCTION for k in ("approval_status", "status"))


def _bom_maps(bom):
    """{parent: [MBOM revisions]} (material_plan format, plus bom_id and the raw lines) from the BOM demo rows.
    Revisions not approved for production are left out (see _for_production)."""
    lines = {}
    for line in bom["sim_mbom_lines"]:
        lines.setdefault(line["bom_id"], []).append(line)
    out = {}
    for h in sorted(bom["sim_bom_headers"], key=lambda h: (h["parent_item_code"], h["effective_from"])):
        if h["bom_type"] != "MBOM" or not _for_production(h):
            continue
        rows = sorted(lines.get(h["bom_id"], []), key=lambda r: r["line_no"])
        revision = {
            "bom_id": h["bom_id"], "revision": h["revision"], "effective_from": h["effective_from"],
            "effective_to": h.get("effective_to"), "rows": rows,
            "lines": [{"component": r["component_item_code"], "qty": float(r["qty_per"]),
                       "scrap_pct": float(r["scrap_pct"] or 0), "uom": r["uom"]} for r in rows]}
        if h.get("approval_status") is not None:      # only when the column exists (material_plan may read it)
            revision["approval_status"] = h["approval_status"]
        out.setdefault(h["parent_item_code"], []).append(revision)
    return out


def _by_size(pair, size):
    """A (large, small) value for a size class: L, S, or the middle of the two for M (medium frame)."""
    if size == "L":
        return pair[0]
    if size == "S":
        return pair[1]
    return round((pair[0] + pair[1]) / 2, 1)


def _route_ops(level, role, size, mbom_scrap, family=FAMILY, item=None):
    """The planned operations of a route: [{op_no, work_centre, alternate, cell, description, setup, run, scrap_pct,
    scrap_codes, rework_pct, rework_codes}]. 18-Dec: the subassembly and finished-product operations of the family's
    profile (PROFILES); CNC turning on two lathes of the family's cell (the trochoid pumps: MC01 / MC02 as before,
    another family: picked by the item code), "cell" = every lathe the order may use."""
    ops = []
    if level == MACHINED:
        lathes = CELL_LATHES.get(family, CELL_LATHES[FAMILY])
        for i, (op_no, wc, alt, text_, scrap_codes, rework_pct, rework_codes) in enumerate(MC_OPS):
            cell = None
            if wc in CELL_OF or WORK_CENTRES[wc][1] in LATHE_KINDS:
                if family != FAMILY:
                    k = zlib.crc32(str(item).encode()) % len(lathes)
                    wc, alt = lathes[k], lathes[(k + 1) % len(lathes)]
                cell = lathes
            ops.append({"op_no": op_no, "work_centre": wc, "alternate": alt, "cell": cell, "description": text_,
                        "setup": float(MC_SETUP[role][i]), "run": float(_by_size(MC_RUN[role][i], size)),
                        "scrap_pct": round(mbom_scrap * MC_SCRAP_SHARE[op_no], 2), "scrap_codes": scrap_codes,
                        "rework_pct": rework_pct, "rework_codes": rework_codes})
    else:
        profile = PROFILES[family]
        for op_no, wc, alt, text_, setup, run, scrap, scrap_codes, rework_pct, rework_codes in (
                profile["sa"] if level == SUBASSEMBLY else profile["fg"]):
            ops.append({"op_no": op_no, "work_centre": wc, "alternate": alt, "cell": None, "description": text_,
                        "setup": float(setup), "run": float(_by_size(run, size)), "scrap_pct": float(scrap),
                        "scrap_codes": scrap_codes, "rework_pct": float(rework_pct), "rework_codes": rework_codes})
    return ops


def _pack_op(ops):
    """The packing operation of a finished-product route (PACK-01; 40 for the pumps), else its last operation."""
    return next((op["op_no"] for op in ops if op["work_centre"] == "PACK-01"), ops[-1]["op_no"])


def _final_op(ops):
    """The final inspection operation of a finished-product route (INSP-FIN; 30 for the pumps)."""
    return next((op["op_no"] for op in ops if op["work_centre"] == "INSP-FIN"), None)


def _plan_values(lower, upper):
    """(nominal, spread) of a characteristic: two-sided limits -> the middle; a 'not above' limit (lower 0) -> 35 %
    of the upper limit."""
    if lower == 0:
        return upper * 0.35, upper * 0.12
    return (lower + upper) / 2, (upper - lower) / 8


def scope_codes(bom, codes=None):
    """The finished products in scope: codes as given, or (None) every finished product of the BOM demo (18-Dec:
    every family; before 18-Dec only FAMILY), in code order."""
    if codes is not None:
        return tuple(codes)
    return tuple(sorted(i["item_code"] for i in bom["sim_items"]
                        if i["item_type"] == FINISHED and i.get("family_code") in PROFILES))


def master_data(bom, start, products=PILOT_CODES):
    """The work centres, routes, route operations and inspection plans of the products (finished product codes that
    have orders), and what the orders need: returns (tables, routes) where routes = {item_code: {"routing_id",
    "level", "role", "size", "family", "check", "ops", "pack_op", "final_op"}}. 18-Dec: every family - a made
    component under the finished product (a hydraulic motor's housing, a spare part) gets its route too."""
    items = {i["item_code"]: i for i in bom["sim_items"]}
    boms = _bom_maps(bom)
    routes, order = {}, []

    def add(item, level, role, size, family, check, mbom_scrap=0.0):
        if item in routes:
            return
        ops = _route_ops(level, role, size, mbom_scrap, family, item)
        routes[item] = {"routing_id": f"RT-{item}-A", "item_code": item, "level": level, "role": role,
                        "size": size, "family": family, "check": check, "ops": ops, "pack_op": _pack_op(ops),
                        "final_op": _final_op(ops),
                        "effective_from": min((b["effective_from"] for b in boms.get(item, [])), default=start)}
        order.append(item)

    def add_machined(line, size, family):
        mc = items.get(line["component_item_code"])
        if mc and mc["item_type"] == MACHINED:
            raw = boms[mc["item_code"]][0]["rows"][0]
            add(mc["item_code"], MACHINED, line["role"], size, family, line["role"], float(raw["scrap_pct"] or 0))

    for product in products:
        if product not in items or product not in boms:
            raise SystemExit(f"{product} has no item or MBOM in the BOM demo - run ml/bom_demo.py first.")
        size = items[product]["size_class"]
        family = items[product].get("family_code") or FAMILY
        if family not in PROFILES:
            raise SystemExit(f"{product}: no production route for the family {family!r}")
        profile = PROFILES[family]
        add(product, FINISHED, "Finished product", size, family, profile["fg_check"])
        for revision in boms[product]:
            for line in revision["rows"]:
                sa = items.get(line["component_item_code"])
                if not sa or sa["item_type"] != SUBASSEMBLY:
                    continue
                add(sa["item_code"], SUBASSEMBLY, line["role"], size, family, profile["sa_check"])
                for sa_rev in boms.get(sa["item_code"], []):
                    for mc_line in sa_rev["rows"]:
                        add_machined(mc_line, size, family)
        for revision in boms[product]:              # 18-Dec: machined parts right under the finished product
            for line in revision["rows"]:
                add_machined(line, size, family)
    used = {op["work_centre"] for r in routes.values() for op in r["ops"]} | {
        op["alternate"] for r in routes.values() for op in r["ops"] if op["alternate"]} | {
        wc for r in routes.values() for op in r["ops"] for wc in (op["cell"] or ())}
    work_centres = [{"work_centre_code": code, "work_centre_name": name, "kind": kind, "machine_id": machine,
                     "cell_code": CELL_OF.get(code), "hourly_rate_inr": rate, "hours_per_day": float(HOURS_PER_DAY),
                     "rate_source": why, "valid_from": start, "source": "production_demo: WORK_CENTRES",
                     "synthetic": "Y"}
                    for code, (name, kind, machine, rate, why) in WORK_CENTRES.items()
                    if code in used or code in BASE_CENTRES]
    routing_rows, op_rows, plan_rows = [], [], []
    words = {MACHINED: "saw, CNC turning, deburr and wash, dimensional inspection"}
    for item in order:
        r = routes[item]
        profile = PROFILES[r["family"]]
        text_ = words.get(r["level"]) or (profile["sa_words"] if r["level"] == SUBASSEMBLY else profile["fg_words"])
        routing_rows.append({"routing_id": r["routing_id"], "item_code": item, "revision": "A",
                             "effective_from": r["effective_from"], "effective_to": None, "status": "Approved",
                             "description": f"{r['level']} route ({r['role'].lower()}, size {r['size']}): {text_}",
                             "source": "production_demo: route template (project assumption)", "synthetic": "Y"})
        checks = INSPECTION[r["check"]]
        for op in r["ops"]:
            codes = [c for c, _ in op["scrap_codes"]] + [c for c, _ in op["rework_codes"]]
            for op_no, _, _, _, _, fail_codes in checks:          # the concessions of the op's inspection
                codes += [c for c in fail_codes if op_no == op["op_no"] and DEFECTS[c][1] == "Use as is"
                          and c not in codes]
            op_rows.append({"routing_id": r["routing_id"], "op_no": op["op_no"], "work_centre_code": op["work_centre"],
                            "alternate_work_centre_code": op["alternate"], "description": op["description"],
                            "setup_min": op["setup"], "run_min_per_unit": op["run"],
                            "planned_scrap_pct": op["scrap_pct"],
                            "defect_codes": "; ".join(f"{c} {DEFECTS[c][0]}" for c in codes)[:255] or None,
                            "effective_from": r["effective_from"],
                            "work_instruction_doc": f"WI-{r['routing_id'][3:]}-{op['op_no']:03d}",
                            "source": "production_demo: route template (project assumption)", "synthetic": "Y"})
        centre_of = {op["op_no"]: op["work_centre"] for op in r["ops"]}
        for n, (op_no, name, unit, limits, sample, _) in enumerate(checks, start=1):
            lower, upper = limits[r["size"]]
            nominal, _ = _plan_values(lower, upper)
            plan_rows.append({"plan_id": f"IP-{item}-{op_no:03d}-{n}", "item_code": item,
                              "routing_id": r["routing_id"], "op_no": op_no, "characteristic": name, "unit": unit,
                              "nominal": round(nominal, 4), "lower_limit": lower, "upper_limit": upper,
                              "sampling": "Sample" if sample else "Every unit", "sample_size": sample,
                              "effective_from": r["effective_from"], "limit_source": LIMIT_SOURCE,
                              "approval_status": "Unverified", "spec_doc": f"SPEC-{item}-{op_no:03d}",
                              "test_procedure_doc": (f"TPR-{item}-{op_no:03d}" if centre_of[op_no] in TEST_CENTRES
                                                     else None),
                              "instrument_kind": INSTRUMENT_KIND[name],
                              "source": "production_demo: INSPECTION (project assumption, limits unverified)",
                              "synthetic": "Y"})
    return ({WORK_CENTRES_TABLE.name: work_centres, ROUTINGS_TABLE.name: routing_rows,
             ROUTING_OPS_TABLE.name: op_rows, INSPECTION_PLANS_TABLE.name: plan_rows}, routes)


# ---------- the simulation of one order ----------

def _simulate_counts(rng, ops, first_batch, need_good):
    """Push units through the operations. Returns (per op {"input", "good", "scrap", "rework", "scrap_by",
    "rework_by"}, started, good). Assembly: first_batch = need_good, each scrapped unit is replaced (good ends on
    need_good); machined part: first_batch = the raw kit, replaced only when the good output falls short."""
    factor = min(4.0, max(0.15, rng.lognormvariate(0.0, 0.55)))
    if rng.random() < 0.08:
        factor *= rng.uniform(2.0, 3.5)                              # a bad order
    rework_factor = min(4.0, max(0.2, rng.lognormvariate(0.0, 0.5)))
    totals = {op["op_no"]: {"input": 0, "good": 0, "scrap": 0, "rework": 0, "scrap_by": {}, "rework_by": {}}
              for op in ops}
    batch, started, good, rounds = first_batch, 0, 0, 0
    while batch > 0:
        started += batch
        n = batch
        for op in ops:
            t = totals[op["op_no"]]
            t["input"] += n
            scrap = _binomial(rng, n, op["scrap_pct"] / 100 * factor) if op["scrap_codes"] else 0
            for _ in range(scrap):
                code = rng.choices([c for c, _ in op["scrap_codes"]], [w for _, w in op["scrap_codes"]])[0]
                t["scrap_by"][code] = t["scrap_by"].get(code, 0) + 1
            n -= scrap
            t["scrap"] += scrap
            t["good"] += n
            if op["rework_pct"] and n:
                rework = min(n, _binomial(rng, n, op["rework_pct"] / 100 * rework_factor))
                for _ in range(rework):
                    code = rng.choices([c for c, _ in op["rework_codes"]], [w for _, w in op["rework_codes"]])[0]
                    t["rework_by"][code] = t["rework_by"].get(code, 0) + 1
                t["rework"] += rework
        good += n
        batch = max(0, need_good - good)
        rounds += 1
        if rounds > 50:
            raise RuntimeError("an order could not reach its quantity")
    return totals, started, good


def _schedule(rng, ops, counts, latest_end, machine_busy, machine_runs, wide=False):
    """Times of the order's operations, placed backwards from latest_end. Returns {op_no: times and minutes}.
    machine_busy: {machine id or lathe work centre: _Busy} (filled here; a Machine Health machine starts with its
    runs). wide (18-Dec): CNC turning may use any lathe of the family's cell, else only the route's two lathes."""
    out = {}
    end = latest_end
    for op in reversed(ops):
        c = counts[op["op_no"]]
        kind = WORK_CENTRES[op["work_centre"]][1]
        planned_run = round(op["run"] * c["input"], 1)
        setup = max(1, round(op["setup"] * _time_factor(rng)))
        run = max(1, round(planned_run * _time_factor(rng) + c["rework"] * op["run"] * 1.5))
        chance, low, high, reasons = DOWNTIME["machine" if kind in LATHE_KINDS else "other"]
        downtime, why = 0, None
        if rng.random() < chance:
            downtime, why = rng.randint(low, high), rng.choice(reasons)
        total = setup + run + downtime
        if kind in LATHE_KINDS:
            options = []
            for wc in (op.get("cell") if wide and op.get("cell") else (op["work_centre"], op["alternate"])):
                machine = WORK_CENTRES[wc][2]
                key = machine or wc
                if key not in machine_busy:
                    machine_busy[key] = _Busy(machine_runs.get(machine, []) if machine else [])
                start, finish = _place(end, total, machine_busy[key])
                options.append((finish, wc == op["work_centre"], wc, machine, start))
            finish, _, wc, machine, start = max(options)
            machine_busy[machine or wc].add(start, finish)
            kind = WORK_CENTRES[wc][1]
        else:
            wc, machine = op["work_centre"], None
            start, finish = _place(end, total)
        setup_end = add_work(start, setup)
        run_start = add_work(setup_end, 0)
        out[op["op_no"]] = {"work_centre": wc, "machine": machine, "setup_start": start, "setup_end": setup_end,
                            "run_start": run_start, "run_end": finish, "planned_setup": op["setup"],
                            "actual_setup": setup, "planned_run": planned_run, "actual_run": run,
                            "downtime": downtime, "downtime_reason": why,
                            "operator": rng.choice(OPERATORS[kind])}
        end = sub_work(start, rng.randint(0, 90))              # waiting time before the next operation
    return out


def _planned_window(ops, qty, planned_finish):
    total = sum(op["setup"] + op["run"] * qty for op in ops) + 60 * (len(ops) - 1)
    return sub_work(planned_finish, total), planned_finish


class _Stock:
    """The lots of the made items, first in first out. 18-Dec: per item only the lots with stock left, kept in
    (received_at, lot_no) order - the same choice as a sort of every lot, quick with many lots."""

    def __init__(self):
        self.lots = {}               # item -> [((received_at, lot_no), lot), ...] with stock left

    def add(self, lot):
        bisect.insort(self.lots.setdefault(lot["item_code"], []), ((lot["received_at"], lot["lot_no"]), lot),
                      key=lambda x: x[0])

    def free(self, item, at):
        return sum(lot["left"] for _, lot in self.lots.get(item, ()) if lot["received_at"] <= at)

    def take(self, item, qty, at):
        """[(lot, qty)] covering qty from the oldest lots received by `at`; raises when they do not cover it."""
        out, left = [], qty
        mine = self.lots.get(item, [])
        for _, lot in mine:
            if left <= EPS:
                break
            if lot["received_at"] > at:
                break
            if lot["left"] <= EPS:
                continue
            q = min(left, lot["left"])
            lot["left"] -= q
            left -= q
            out.append((lot, q))
        if left > 1e-4:
            raise RuntimeError(f"{item}: {left:.4f} short at {at}")
        self.lots[item] = [x for x in mine if x[1]["left"] > EPS]
        return out


class _Build:
    """Everything the run makes, shared by the orders. 18-Dec: the per-chunk lists (orders, results, ncs,
    receipts, made_issues, demands) are emptied after each chunk; the rest (made stock, busy lathes, prices, the
    lot checks of made lots) stays for the next chunk."""

    def __init__(self, bom, routes, machine_runs, stock_date):
        self.items = {i["item_code"]: i for i in bom["sim_items"]}
        self.boms = _bom_maps(bom)
        self.substitutes = {(s["bom_id"], s["line_no"]): s for s in bom["sim_mbom_substitutes"]}
        self.planning = {p["item_code"]: p for p in bom["sim_item_planning"]}
        self.routes = routes
        self.machine_runs = machine_runs
        self.machine_busy = {}
        self.stock_date = stock_date
        self.stock = _Stock()
        self.orders, self.logs, self.results, self.ncs, self.receipts = [], [], [], [], []
        self.made_issues, self.demands = [], []      # issues of made items (lot known) / of bought items (lot later)
        self.lots = []
        self.splits = {}                             # demand key -> [(supplier lot, qty)] of the chunk
        self.wide = False                            # the order being made may use any lathe of its cell
        self.anchor = REAL_ANCHOR                    # what the tree being made is anchored on
        self.lot_price, self.lot_index = {}, {}      # set by the run (_Run): every lot's price; lots by number
        self.certs_memo, self.leak_memo, self.motor_count = {}, {}, {}

    def route(self, item):
        if item not in self.routes:
            raise SystemExit(f"{item}: no route - is it a made item of the products in scope?")
        return self.routes[item]

    def new_chunk(self):
        self.orders, self.logs, self.results, self.ncs, self.receipts = [], [], [], [], []
        self.made_issues, self.demands = [], []


def _issue(build, order, row, item, qty, at, op_no, reason, substitute=False, nc_no=None):
    """One issue (or several, one per lot) of a made item now, of a bought item later (after all orders)."""
    if qty <= EPS:
        return
    issue = {"order_no": order["order_no"], "bom_id": row["bom_id"], "bom_line_no": row["line_no"],
             "item_code": item, "qty": round(qty, 4), "uom": build.items[item]["uom"], "issued_at": at,
             "op_no": op_no, "reason": reason, "substitute_used": "Y" if substitute else "N", "nc_no": nc_no}
    if build.items[item]["item_type"] in MADE_TYPES:
        for lot, q in build.stock.take(item, issue["qty"], at):
            build.made_issues.append({**issue, "qty": round(q, 4), "lot_no": lot["lot_no"]})
    else:
        n = order.get("_demands", 0)                 # 18-Dec: the demand's key (the same in both passes)
        order["_demands"] = n + 1
        issue["_key"] = (order["order_no"], n)
        build.demands.append(issue)


def _measure(rng, name, lower, upper, fail=None):
    """A measured value: inside the limits (around the nominal), out of them (fail 'out') or just over the upper
    limit (fail 'marginal', a concession)."""
    span = upper - lower
    if fail == "marginal":
        return round((lower - span * rng.uniform(0.02, 0.05)) if name in BELOW
                     else (upper + span * rng.uniform(0.02, 0.05)), 4)
    if fail and name == INSULATION:                  # a resistance cannot go below zero: a fraction of the limit
        return round(lower * rng.uniform(0.1, 0.8), 4)
    if fail:
        low_side = name in BELOW or (lower > 0 and rng.random() < 0.5)
        return round(lower - span * rng.uniform(0.05, 0.6) if low_side else upper + span * rng.uniform(0.05, 0.6), 4)
    nominal, spread = _plan_values(lower, upper)
    low = lower + span * 0.02 if lower > 0 else 0.0
    return round(min(upper - span * 0.02, max(low, rng.gauss(nominal, spread))), 4)


def _results_for(order, route, counts, times):
    """Inspection results of an order: every unit at the test operations (the units that failed are exactly the
    scrap + rework of the operation; reworked ones are tested again and pass), a sample of pieces elsewhere (a
    scrapped piece in the sample measures out of limits; a good one is sometimes just out and accepted by concession).
    Each result has "_nc" = (op_no, defect code) of its NC when it failed, else None.
    Returns (results, units): units = {op_no: ("every", {unit index at the op: defect code of its failure}) or
    ("sample", [the defect code of each sample in sample order, None = a good piece])} (15-Dec: the serials)."""
    rng = _rng(order["order_no"], "inspection")
    plans = [(n, *spec) for n, spec in enumerate(INSPECTION[route["check"]], start=1)]
    out, units_info = [], {}
    for op_no in sorted({p[1] for p in plans}):
        here = [p for p in plans if p[1] == op_no]
        c, t = counts[op_no], times[op_no]
        seconds = (t["run_end"] - t["run_start"]).total_seconds()

        def at(i, of):
            return (t["run_start"] + timedelta(seconds=seconds * i / max(1, of))).replace(second=0, microsecond=0)

        def row(n, unit, attempt, value, fail_key, when):
            return {"order_no": order["order_no"], "plan_id": f"IP-{order['item_code']}-{op_no:03d}-{n}",
                    "op_no": op_no, "sample_no": unit, "attempt": attempt, "measured_value": value,
                    "result": "Fail" if fail_key else "Pass", "measured_at": when, "nc_no": None, "_nc": fail_key}

        if here[0][5] is None:                         # every unit
            failures = [code for code, k in sorted({**c["scrap_by"], **c["rework_by"]}.items()) for _ in range(k)]
            units = list(range(1, c["input"] + 1))
            chosen = sorted(rng.sample(units, len(failures)))
            rng.shuffle(failures)
            failed = dict(zip(chosen, failures))
            units_info[op_no] = ("every", failed)
            for unit in units:
                code = failed.get(unit)
                for n, _, name, _, limits, _, fail_codes in here:
                    lower, upper = limits[route["size"]]
                    fails = code in fail_codes
                    out.append(row(n, unit, 1, _measure(rng, name, lower, upper, "out" if fails else None),
                                   (op_no, code) if fails else None, at(unit, c["input"] + 1)))
                if code and DEFECTS[code][1] == "Rework":
                    for n, _, name, _, limits, _, _ in here:
                        lower, upper = limits[route["size"]]
                        out.append(row(n, unit, 2, _measure(rng, name, lower, upper), None, t["run_end"]))
        else:                                          # a sample of the pieces that reached the operation
            known = {code for p in here for code in p[6]}
            rejects = [code for code, k in sorted(c["scrap_by"].items()) if code in known for _ in range(k)]
            pool = rejects + [None] * c["good"]
            picked = rng.sample(pool, min(here[0][5], len(pool)))
            units_info[op_no] = ("sample", picked)
            for i, code in enumerate(picked, start=1):
                for n, _, name, _, limits, _, fail_codes in here:
                    lower, upper = limits[route["size"]]
                    concession = next((f for f in fail_codes if DEFECTS[f][1] == "Use as is"), None)
                    if code in fail_codes:
                        fail, key = "out", (op_no, code)
                    elif code is None and concession and rng.random() < CONCESSION_SHARE:
                        fail, key = "marginal", (op_no, concession)
                    else:
                        fail, key = None, None
                    out.append(row(n, i, 1, _measure(rng, name, lower, upper, fail), key, at(i, len(picked) + 1)))
    return out, units_info


def _serial_no(order_no, unit):
    """'PO-TP-0001', 7 -> 'SN-TP-0001-007'."""
    return f"SN-{order_no[3:]}-{unit:03d}"


def _use_op(level, role, first, pack_op=40):
    """The operation that uses an MBOM line: a finished pump's carton and packing tape (18-Dec: and a spare part's
    tag) at its packing operation (40 for the pumps), the rest at the first operation."""
    return pack_op if level == FINISHED and role in PACK_ROLES else first


def _unit_outcomes(order, ops, counts, units_info, results):
    """15-Dec: follow every unit of a finished-pump order through its operations. Units are numbered 1 ... started
    (replacement units after the first batch). At an every-unit test the k-th unit tested is the k-th unit still in
    the order (no unit is scrapped before the run test, so unit k = result sample_no k there); the units scrapped at
    an operation without an every-unit test are drawn; each sample at final inspection is drawn from the units that
    passed it. Sets order["_units"] = {unit: {"scrap_op", "scrap_code", "concession": [NC]}}, order["_at_op"] =
    {op_no: [units that reached it]} and the serial_no of each result."""
    rng = _rng(order["order_no"], "units")
    alive = list(range(1, counts[ops[0]["op_no"]]["input"] + 1))
    units = {u: {"scrap_op": None, "scrap_code": None, "concession": []} for u in alive}
    at_op, unit_of = {}, {}
    for op in ops:
        op_no, c = op["op_no"], counts[op["op_no"]]
        if len(alive) != c["input"]:
            raise RuntimeError(f"{order['order_no']} op {op_no}: {len(alive)} units, the log says {c['input']}")
        at_op[op_no] = list(alive)
        kind, info = units_info.get(op_no, (None, None))
        if kind == "every":
            for k, unit in enumerate(alive, start=1):
                unit_of[(op_no, k)] = unit
            scrapped = {alive[k - 1]: code for k, code in info.items() if DEFECTS[code][1] == "Scrap"}
        else:
            codes = [code for code, k in sorted(c["scrap_by"].items()) for _ in range(k)]
            chosen = sorted(rng.sample(alive, len(codes)))
            rng.shuffle(codes)
            scrapped = dict(zip(chosen, codes))
        for unit, code in scrapped.items():
            units[unit]["scrap_op"], units[unit]["scrap_code"] = op_no, code
        alive = [u for u in alive if u not in scrapped]
        if kind == "sample":
            pools = {None: list(alive)}
            for unit, code in sorted(scrapped.items()):
                pools.setdefault(code, []).append(unit)
            for i, code in enumerate(info, start=1):
                pool = pools[code]
                unit_of[(op_no, i)] = pool.pop(rng.randrange(len(pool)))
    for r in results:
        unit = unit_of[(r["op_no"], r["sample_no"])]
        r["serial_no"] = _serial_no(order["order_no"], unit)
        nc = r["nc_no"]
        if nc and nc["disposition"] == "Use as is" and nc not in units[unit]["concession"]:
            units[unit]["concession"].append(nc)
    order["_units"], order["_at_op"] = units, at_op


def _make_order(build, order_no, item, planned, latest_end, parent, top, size, order_date, fg_line=None):
    """Simulate one order (and, first, the orders that feed it). Returns the order dict."""
    route = build.route(item)
    level, ops = route["level"], route["ops"]
    rng = _rng(order_no)
    # quantities
    kit = planned
    mc_raw = None
    if level == MACHINED:
        mc_rev = material_plan.effective_bom(build.boms, item, order_date)
        mc_raw = mc_rev["rows"][0]
        kit = math.ceil(planned * float(mc_raw["gross_qty_per"]) - 1e-9)
    counts, started, good = _simulate_counts(rng, ops, kit, planned)
    # times, backwards
    times = _schedule(rng, ops, counts, latest_end, build.machine_busy, build.machine_runs, build.wide)
    first, last = ops[0]["op_no"], ops[-1]["op_no"]
    actual_start, actual_finish = times[first]["setup_start"], times[last]["run_end"]
    released = sub_work(actual_start, rng.randint(8, 24) * 60).replace(second=0, microsecond=0)
    if fg_line:
        received_at = latest_end + timedelta(minutes=15)
        late = rng.choices([0, 1, 2, 3, -1, -2], [60, 12, 8, 5, 10, 5])[0]
        planned_finish = datetime.combine(fg_line["posting_date"] - timedelta(days=late), RECEIPT_TIME)
    else:
        received_at = add_work(actual_finish, 15)
        planned_finish = sub_work(parent["planned_start"], 120)
    planned_start, planned_finish = _planned_window(ops, planned, planned_finish)
    revision = material_plan.effective_bom(build.boms, item, order_date)
    if revision is None:
        raise SystemExit(f"{item}: no MBOM revision effective on {order_date}")
    order = {"order_no": order_no, "order_level": level, "item_code": item,
             "parent_order_no": parent["order_no"] if parent else None, "top_order_no": top or order_no,
             "bom_id": revision["bom_id"], "routing_id": route["routing_id"], "order_date": order_date,
             "planned_qty": planned,
             "started_qty": started, "good_qty": good, "scrap_qty": sum(c["scrap"] for c in counts.values()),
             "rework_qty": sum(c["rework"] for c in counts.values()), "released_at": released,
             "planned_start": planned_start, "planned_finish": planned_finish, "actual_start": actual_start,
             "actual_finish": actual_finish, "received_at": received_at,
             "anchor_kind": build.anchor,
             "source_document_no": fg_line["document_no"] if fg_line else None,
             "source_doc_row": fg_line["doc_row"] if fg_line else None,
             "source": (_anchor_source(fg_line, planned)
                        if fg_line else f"production_demo: {level.lower()} order feeding {parent['order_no']}"),
             "_counts": counts, "_times": times, "_route": route, "_rows": revision["rows"]}
    # non-conformances (numbered later): one per operation, defect code and disposition - the scrap and rework of
    # the operation, and the concessions (sampled pieces just out of limits, used as they are)
    results, units_info = _results_for(order, route, counts, times)
    found = {}
    for op in ops:
        c = counts[op["op_no"]]
        for code, qty in {**c["scrap_by"], **c["rework_by"]}.items():
            found[(op["op_no"], code)] = qty
    for r in results:
        if r["_nc"] and DEFECTS[r["_nc"][1]][1] == "Use as is":
            found[r["_nc"]] = found.get(r["_nc"], 0) + 1
    ncs_by_code = {}
    for (op_no, code), qty in sorted(found.items()):
        nc = {"order_no": order_no, "op_no": op_no, "item_code": item, "defect_code": code,
              "defect_description": DEFECTS[code][0], "qty_affected": qty, "disposition": DEFECTS[code][1],
              "detected_at": times[op_no]["run_end"]}
        build.ncs.append(nc)
        ncs_by_code[(op_no, code)] = nc
    for r in results:
        r["nc_no"] = ncs_by_code[r.pop("_nc")] if r["_nc"] else r.pop("_nc")
        r["serial_no"] = None
    if level == FINISHED:                 # 15-Dec: what happened to each unit (serials, as-built, release)
        _unit_outcomes(order, ops, counts, units_info, results)
    build.results += results
    # materials: the made components first (their orders are made now), then the bought ones (lots later)
    rows = revision["rows"]
    for row in rows:
        component = build.items.get(row["component_item_code"])
        if component is None:
            raise SystemExit(f"{row['component_item_code']} of {row['bom_id']} is not in sim_items")
        role = row["role"]
        use_op = _use_op(level, role, first, route["pack_op"])
        qty_per = float(row["qty_per"])
        reached = counts[use_op]["input"]
        kit_time = times[use_op]["setup_start"]
        if component["item_type"] in MADE_TYPES:
            need = reached * qty_per
            free = build.stock.free(row["component_item_code"], kit_time)
            child_qty = int(math.ceil(need - free - 1e-9))
            if child_qty > 0:
                suffix = "SA" if component["item_type"] == SUBASSEMBLY else _child_tag(row["component_item_code"], role)
                child_no = f"{top or order_no}-{suffix}"
                child_end = sub_work(kit_time, rng.randint(60, 480) + 15)
                _make_order(build, child_no, row["component_item_code"], child_qty, child_end, order,
                            top or order_no, size, order_date)
        item_code, substitute = row["component_item_code"], False
        sub = build.substitutes.get((row["bom_id"], row["line_no"]))
        if sub and level == FINISHED and role == "Packing tape" and _rng(order_no, "substitute").random() < SUBSTITUTE_SHARE:
            item_code, substitute = sub["substitute_item_code"], True
        ratio = float(sub["ratio"]) if substitute else 1.0
        # Normal: the kit of the first batch at the first operation, or of every unit reaching a later one
        if use_op == first:
            normal_units = kit
            _issue(build, order, row, item_code, normal_units * qty_per * ratio, kit_time, use_op, "Normal",
                   substitute)
            if level == MACHINED:
                extra = reached - kit
                t = times[first]
                mid = (t["run_start"] + (t["run_end"] - t["run_start"]) / 2).replace(second=0, microsecond=0)
                _issue(build, order, row, item_code, extra * qty_per * ratio, mid, use_op, "Replacement for scrap",
                       substitute)
            else:
                for op in ops:                       # parts for the units that replace the scrapped ones
                    scrapped = counts[op["op_no"]]["scrap"]
                    _issue(build, order, row, item_code, scrapped * qty_per * ratio, times[op["op_no"]]["run_end"],
                           use_op, "Replacement for scrap", substitute)
        else:
            _issue(build, order, row, item_code, reached * qty_per * ratio, kit_time, use_op, "Normal", substitute)
        # losses in use (assembly scrap % of the MBOM line), counted parts lost one by one, consumables wasted
        if level != MACHINED and float(row["scrap_pct"] or 0) > 0:
            loss_rng = _rng(order_no, "loss", row["line_no"])
            p = float(row["scrap_pct"]) / 100 * min(3.0, max(0.2, loss_rng.lognormvariate(0.0, 0.5)))
            if qty_per >= 1 and float(qty_per).is_integer():
                lost = _binomial(loss_rng, reached * int(qty_per), p)
            else:
                lost = round(reached * qty_per * p, 4)
            _issue(build, order, row, item_code, lost * ratio, times[use_op]["run_end"], use_op, "Assembly loss",
                   substitute)
        # a part replaced in rework (a seal for a seal leak)
        for op in ops:
            for code, units in counts[op["op_no"]]["rework_by"].items():
                if REWORK_PART.get(code) == role:
                    _issue(build, order, row, item_code, units * qty_per, times[op["op_no"]]["run_end"],
                           op["op_no"], "Rework replacement", False, nc_no=ncs_by_code[(op["op_no"], code)])
    # the receipt: one finished lot; a made part becomes a lot the next level issues from
    lot_no = "FL-" + order_no[3:]
    order["finished_lot_no"] = lot_no
    build.receipts.append(order)
    if level != FINISHED:
        build.stock.add({"lot_no": lot_no, "item_code": item, "received_at": received_at, "left": float(good),
                         "received_qty": float(good)})
    build.orders.append(order)
    return order


def _child_tag(item_code, role):
    """The order suffix of a machined component: ROLE_TAG of its role, else the tag in its code
    ('MC-HMHS-RM0016' -> 'HS')."""
    if role in ROLE_TAG:
        return ROLE_TAG[role]
    found = re.match(r"MC-[A-Z]{2}([A-Z]{2})-", item_code)
    if not found:
        raise SystemExit(f"{item_code}: no order suffix for the role {role!r}")
    return found[1]


def _anchor_source(line, planned):
    """The source text of a finished-product order: its real SI line, or (18-Dec) its simulated anchor."""
    if line.get("anchor_kind", REAL_ANCHOR) == REAL_ANCHOR:
        return (f"Anchored on the real fact_stock_ledger line {line['document_no']} row {line['doc_row']} "
                f"({line['posting_date']:%d-%b-%Y}, {planned} units); the order itself is simulated")
    return (f"Simulated anchor (no real SI receipt for this product): the {planned} units it invoiced in "
            f"{line['quarter']}, received {line['posting_date']:%d-%b-%Y} before its first invoice of the quarter "
            f"({line['first_invoice']:%d-%b-%Y})")[:160]


# ---------- after all orders: supplier lots, costs, numbering ----------

def _new_supplier_lot(item, plan, std, raw, certified, rng, n, received, stock_date):
    """One supplier delivery (a lot) of a bought item."""
    years = (received.date() - stock_date).days / 365.25
    price = round(std * (1 + PRICE_TREND * years) * rng.uniform(0.97, 1.04), 2)
    lot_no = f"LOT-{item}-{n:03d}"
    return {"lot_no": lot_no, "item_code": item, "lot_kind": "Supplier delivery",
            "supplier_id": plan["supplier_id"], "source_order_no": None, "received_at": received,
            "received_qty": 0.0, "unit_price_inr": price,
            "supplier_batch": f"{'HT' if raw else 'SB'}{rng.randint(10000, 99999)}",
            "certificate_doc": f"MTC-{lot_no}" if certified else None,
            "source": f"production_demo: supplier delivery ({LOT_COVER_DAYS} days of use, lot rule of "
                      "sim_item_planning)", "left": 0.0}


def first_supplier_lots(demands, items, planning, stock_date):
    """Supplier deliveries for the bought items, made when the stock runs out, and the FIFO split of every demand.

    demands  every bought-item demand of the run, in the order the orders made them: tuples (item, issued_at,
             order_no, bom_line_no, reason, qty, key, first) - first = a demand of the 14-Dec dataset
    Returns (lots: [lot dict], splits: {key: [(lot_no, qty)]}).

    The rule of 14-Dec (the demands of the 14-Dec dataset keep exactly their lots, numbers and prices): per item,
    the demands in time order; the oldest lot with stock left, else a new delivery 2 - 6 days before the demand,
    sized for the demands of the next 45 days. 18-Dec: the demands of the later chunks: _Run.serve()."""
    by_item = {}
    for d in demands:
        by_item.setdefault(d[0], []).append(d)
    all_lots, splits = [], {}
    order_key = lambda d: (d[1], d[2], d[3], d[4])        # noqa: E731 - issued_at, order_no, line, reason
    for item in sorted(by_item):
        plan = planning.get(item)
        if plan is None or not plan.get("supplier_id"):
            raise SystemExit(f"{item}: no supplier in sim_item_planning - run ml/bom_demo.py again")
        std = _num(items[item]["std_cost_inr"]) or 0.0
        raw = items[item]["item_type"] == "Raw stock"
        certified = raw or items[item].get("role") == "Seal"
        first = sorted(by_item[item], key=order_key)
        rng = _rng(item, "lots")
        lots, last_received = [], None
        for d in first:
            left = d[5]
            while left > EPS:
                lot = next((lot for lot in lots if lot["left"] > EPS), None)
                if lot is None:
                    horizon = d[1] + timedelta(days=LOT_COVER_DAYS)
                    need = sum(x[5] for x in first if d[1] <= x[1] <= horizon)
                    qty = _lot_size(max(need, left), plan["min_order_qty"], plan["order_multiple"])
                    day = d[1].date() - timedelta(days=rng.randint(2, 6))
                    if not _workday(day):
                        day -= timedelta(days=1)
                    received = datetime.combine(day, time(10)) + timedelta(minutes=rng.randint(0, 300))
                    if last_received and received <= last_received:
                        received = last_received + timedelta(minutes=30)
                    last_received = received
                    lot = _new_supplier_lot(item, plan, std, raw, certified, rng, len(lots) + 1, received,
                                            stock_date)
                    lot["received_qty"] = lot["left"] = float(qty)
                    lots.append(lot)
                q = min(left, lot["left"])
                lot["left"] -= q
                left -= q
                splits.setdefault(d[6], []).append((lot["lot_no"], q))
        all_lots += lots
    return all_lots, splits


def _supplier_issues(build):
    """The issues of the chunk's bought-item demands from their supplier lots (build.splits), in the order of the
    14-Dec code: item by item, each item's demands in time order."""
    by_item = {}
    for d in build.demands:
        by_item.setdefault(d["item_code"], []).append(d)
    issues = []
    for item in sorted(by_item):
        for d in sorted(by_item[item], key=lambda d: (d["issued_at"], d["order_no"], d["bom_line_no"], d["reason"])):
            for lot_no, q in build.splits[d["_key"]]:
                issues.append({**d, "qty": round(q, 4), "lot_no": lot_no})
    return issues


def _demand_tuples(build, first):
    """The chunk's bought-item demands as the compact tuples supplier_lots() reads."""
    return [(d["item_code"], d["issued_at"], d["order_no"], d["bom_line_no"], d["reason"], d["qty"], d["_key"], first)
            for d in build.demands]


def _costs(build, issues):
    """Prices, costs per issue and order, made-lot prices (bottom-up: machined parts, pump heads, pumps).
    18-Dec: the lot prices are build.lot_price (every supplier lot; every made lot so far - a chunk may use a made
    lot of an earlier chunk)."""
    lot_price = build.lot_price
    by_order = {}
    for issue in issues:
        by_order.setdefault(issue["order_no"], []).append(issue)
    rank = {MACHINED: 0, SUBASSEMBLY: 1, FINISHED: 2}
    for order in sorted(build.orders, key=lambda o: (rank[o["order_level"]], o["order_no"])):
        material = 0.0
        avg = {}
        for issue in by_order.get(order["order_no"], []):
            price = lot_price[issue["lot_no"]]
            issue["unit_cost_inr"] = price
            issue["cost_inr"] = round(issue["qty"] * price, 2)
            issue["std_unit_cost_inr"] = _num(build.items[issue["item_code"]]["std_cost_inr"])
            material += issue["cost_inr"]
            a = avg.setdefault(issue["bom_line_no"], [0.0, 0.0])
            a[0] += issue["cost_inr"]
            a[1] += issue["qty"]
        planned_material = sum(order["good_qty"] * float(row["gross_qty_per"])
                               * (_num(build.items[row["component_item_code"]]["std_cost_inr"]) or 0.0)
                               for row in order["_rows"])
        # material in the scrapped units: the lines used at or before the operation that scrapped them
        first = order["_route"]["ops"][0]["op_no"]
        scrap_cost = 0.0
        for op in order["_route"]["ops"]:
            scrapped = order["_counts"][op["op_no"]]["scrap"]
            if not scrapped:
                continue
            for row in order["_rows"]:
                use_op = _use_op(order["order_level"], row["role"], first, order["_route"]["pack_op"])
                cost, qty = avg.get(row["line_no"], (0.0, 0.0))
                if use_op <= op["op_no"] and qty:
                    scrap_cost += scrapped * float(row["qty_per"]) * cost / qty
        rate = {code: wc[3] for code, wc in WORK_CENTRES.items()}
        planned_ops = sum((op["setup"] + op["run"] * order["good_qty"]) * rate[op["work_centre"]] / 60
                          for op in order["_route"]["ops"])
        actual_ops = 0.0
        for op in order["_route"]["ops"]:
            t = order["_times"][op["op_no"]]
            t["planned_cost"] = round((t["planned_setup"] + t["planned_run"]) * rate[t["work_centre"]] / 60, 2)
            t["actual_cost"] = round((t["actual_setup"] + t["actual_run"] + t["downtime"]) * rate[t["work_centre"]]
                                     / 60, 2)
            actual_ops += t["actual_cost"]
        order.update({"planned_material_cost_inr": round(planned_material, 2),
                      "actual_material_cost_inr": round(material, 2),
                      "planned_operation_cost_inr": round(planned_ops, 2),
                      "actual_operation_cost_inr": round(actual_ops, 2),
                      "scrap_material_cost_inr": round(scrap_cost, 2)})
        unit = round(material / order["good_qty"], 2) if order["good_qty"] else 0.0
        order["unit_material_cost_inr"] = unit
        if order["order_level"] != FINISHED:
            lot_price[order["finished_lot_no"]] = unit


# ---------- 15-Dec: frozen requirements, deviations, instruments, serials and as-built ----------

def _required_qty(level, planned, gross):
    """planned x gross quantity per unit; a machined part's raw stock rounded UP to whole pieces (its raw kit)."""
    if level == MACHINED:
        return float(math.ceil(planned * gross - 1e-9))
    return round(planned * gross, 4)


def _requirements(b):
    """sim_order_requirements: a copy of the order's MBOM lines at release (the order keeps it, whatever later BOM
    revisions say)."""
    rows = []
    for order in sorted(b.orders, key=lambda o: o["order_no"]):
        first = order["_route"]["ops"][0]["op_no"]
        for r in order["_rows"]:
            gross = float(r["gross_qty_per"])
            sub = b.substitutes.get((r["bom_id"], r["line_no"]))
            rows.append({
                "order_no": order["order_no"], "bom_id": r["bom_id"], "line_no": r["line_no"],
                "component_item_code": r["component_item_code"], "role": r["role"], "qty_per": float(r["qty_per"]),
                "scrap_pct": float(r["scrap_pct"] or 0), "gross_qty_per": gross, "uom": r["uom"],
                "planned_qty": order["planned_qty"],
                "required_qty": _required_qty(order["order_level"], order["planned_qty"], gross),
                "op_no": _use_op(order["order_level"], r["role"], first, order["_route"]["pack_op"]),
                "substitute_allowed": "Y" if sub else "N",
                "substitute_item_code": sub["substitute_item_code"] if sub else None,
                "frozen_at": order["released_at"],
                "source": f"production_demo: copy of {r['bom_id']} line {r['line_no']} when {order['order_no']} "
                          "was released", "synthetic": "Y"})
    return rows


def _deviations(b, issues, start=0):
    """sim_deviations: one Substitute deviation per order and line that issued a substitute (approved before its
    first issue), one Concession per 'Use as is' NC (approved when the NC was closed, pending while it is open).
    Sets issue["deviation_no"]. Returns (rows, {nc_no: deviation})."""
    orders = {o["order_no"]: o for o in b.orders}
    devs, used = [], {}
    for issue in issues:
        issue["deviation_no"] = None
        if issue["substitute_used"] == "Y":
            used.setdefault((issue["order_no"], issue["bom_line_no"], issue["item_code"]), []).append(issue)
    for (order_no, line_no, item), rows in sorted(used.items()):
        order = orders[order_no]
        sub = b.substitutes[(order["bom_id"], line_no)]
        first = min(rows, key=lambda i: (i["issued_at"], i["issue_id"]))
        rng = _rng(order_no, "deviation", line_no)
        requested = sub_work(first["issued_at"], rng.randint(120, 960)).replace(second=0, microsecond=0)
        approved = add_work(requested, rng.randint(15, 90)).replace(second=0, microsecond=0)
        devs.append({"order_no": order_no, "kind": "Substitute", "item_code": item, "bom_line_no": line_no,
                     "lot_no": None, "nc_no": None,
                     "reason": (f"Substitute {item} for {sub['component_item_code']} on line {line_no} of "
                                f"{order['bom_id']} (ratio {float(sub['ratio']):g}), allowed by sim_mbom_substitutes; "
                                "the component was not used for this order")[:255],
                     "status": "Approved", "requested_at": requested, "approved_by": SUBSTITUTE_APPROVER,
                     "approved_at": approved, "_issues": rows})
    for nc in b.ncs:
        if nc["disposition"] != "Use as is":
            continue
        closed = nc["status"] == "Closed"
        devs.append({"order_no": nc["order_no"], "kind": "Concession", "item_code": nc["item_code"],
                     "bom_line_no": None, "lot_no": nc["lot_no"], "nc_no": nc["nc_no"],
                     "reason": (f"Use as is: {nc['defect_code']} {nc['defect_description']} ({nc['qty_affected']} "
                                f"unit(s), op {nc['op_no']})")[:255],
                     "status": "Approved" if closed else "Pending", "requested_at": nc["detected_at"],
                     "approved_by": CONCESSION_APPROVER if closed else None,
                     "approved_at": nc["closed_at"] if closed else None, "_issues": []})
    devs.sort(key=lambda d: (d["requested_at"], d["order_no"], d["kind"], d["nc_no"] or "", d["bom_line_no"] or 0))
    for n, d in enumerate(devs, start=start + 1):
        d["deviation_no"] = f"DEV-{n:05d}"
        for issue in d.pop("_issues"):
            issue["deviation_no"] = d["deviation_no"]
        d["source"] = (f"production_demo: {d['kind'].lower()} deviation of {d['order_no']} "
                       "(approver is a synthetic role)")
        d["synthetic"] = "Y"
    return devs, {d["nc_no"]: d for d in devs if d["nc_no"]}


def _instruments(start, stock_date, centres=None):
    """sim_instruments and sim_instrument_calibrations: every instrument calibrated every CALIBRATION_DAYS from the
    first day, the next calibration 0 - 10 days before the last one runs out, until one is valid on the stock date.
    18-Dec: only the instruments of the work centres in use (centres; None = all)."""
    instruments, calibrations = [], []
    for iid, (kind, centre, name) in INSTRUMENTS.items():
        if centres is not None and centre not in centres:
            continue
        rng = _rng(iid, "calibration")
        on, n, mine = start, 1, []
        while True:
            until = on + timedelta(days=CALIBRATION_DAYS)
            mine.append({"calibration_id": f"CAL-{iid}-{n:02d}", "instrument_id": iid, "calibrated_on": on,
                         "valid_until": until, "result": "Pass", "certificate_doc": f"CC-{iid}-{n:02d}",
                         "source": "production_demo: calibration every 12 months (project assumption)",
                         "synthetic": "Y"})
            if until >= stock_date:
                break
            on, n = until - timedelta(days=rng.randint(0, 10)), n + 1
        calibrations += mine
        instruments.append({"instrument_id": iid, "instrument_name": name, "kind": kind, "work_centre_code": centre,
                            "in_service_from": start, "last_calibrated_on": mine[-1]["calibrated_on"],
                            "calibration_due": mine[-1]["valid_until"], "calibration_interval_days": CALIBRATION_DAYS,
                            "status": "In use" if mine[-1]["valid_until"] >= stock_date else "Calibration overdue",
                            "source": "production_demo: INSTRUMENTS (synthetic instrument, project assumption)",
                            "synthetic": "Y"})
    return instruments, calibrations


def _instrument_choices(plans, route_ops):
    """{plan_id: [instrument ids of the plan's kind at the work centre of its operation]}."""
    centre = {(op["routing_id"], op["op_no"]): op["work_centre_code"] for op in route_ops}
    out = {}
    for p in plans:
        wc = centre[(p["routing_id"], p["op_no"])]
        out[p["plan_id"]] = sorted(i for i, (kind, c, _) in INSTRUMENTS.items()
                                   if kind == p["instrument_kind"] and c == wc)
        if not out[p["plan_id"]]:
            raise SystemExit(f"{p['plan_id']}: no {p['instrument_kind']} at {wc} in INSTRUMENTS")
    return out


def _unit_time(times, op_no, index, of):
    """A unit's time inside an operation's run: its share of the run's working minutes (run + downtime)."""
    t = times[op_no]
    minutes = (t["actual_run"] + t["downtime"]) * (index + 1) / (of + 1)
    return min(add_work(t["run_start"], minutes), t["run_end"]).replace(second=0, microsecond=0)


def _serials(b, issues, results, dev_by_nc, warehouse_of):
    """sim_serials and sim_as_built_lines of the finished pumps. Each unit's parts come from its order's 'Normal' and
    'Replacement for scrap' issues first in, first out (units in unit order, issues in issue order); the 'Assembly
    loss' issues are in no unit. A motor gets the serial '<lot_no>-<NNN>' (running number in its lot, in the order
    the motors are used). The release gate: see sim_serials and the design note (15-Dec).
    18-Dec: b.lot_index = every supplier lot and the made lots of the chunk; the certificates and the lot test of a
    made lot of an earlier chunk are in b.certs_memo / b.leak_memo; motor serials number on over the chunks; a check
    the family does not have is 'Not required' (PRD-22)."""
    orders = {o["order_no"]: o for o in b.orders}
    lots = b.lot_index
    by_order = {}
    for issue in sorted(issues, key=lambda i: i["issue_id"]):
        by_order.setdefault(issue["order_no"], []).append(issue)
    results_of = {}
    for r in results:
        results_of.setdefault(r["order_no"], []).append(r)
    ncs_of = {}
    for nc in b.ncs:
        ncs_of.setdefault(nc["order_no"], []).append(nc)
    every_unit = {}                       # plan_id -> characteristic, for the every-unit plans
    for item, route in b.routes.items():
        for n, (op_no, name, _, _, sample, _) in enumerate(INSPECTION[route["check"]], start=1):
            if sample is None:
                every_unit[f"IP-{item}-{op_no:03d}-{n}"] = name
    certs_memo, leak_memo = b.certs_memo, b.leak_memo

    def certificates(lot_no):
        """The material certificates of a lot and, for a made lot, of every lot down its order tree."""
        if lot_no not in certs_memo:
            lot = lots[lot_no]
            if lot["lot_kind"] == "Supplier delivery":
                certs_memo[lot_no] = {lot["certificate_doc"]} if lot.get("certificate_doc") else set()
            else:
                found = set()
                for i in by_order.get(lot["source_order_no"], []):
                    found |= certificates(i["lot_no"])
                certs_memo[lot_no] = found
        return certs_memo[lot_no]

    def leak_passed(lot_no):
        """Lot level: every unit the lot's order received passed its last every-unit test (the leak test)."""
        if lot_no not in leak_memo:
            order = orders[lots[lot_no]["source_order_no"]]
            last = {}
            for r in results_of.get(order["order_no"], []):
                if r["plan_id"] in every_unit:
                    key = (r["op_no"], r["sample_no"], r["plan_id"])
                    if key not in last or r["attempt"] > last[key][0]:
                        last[key] = (r["attempt"], r["result"])
            ok = True
            for op_no in {k[0] for k in last}:
                units = {}
                for (o, unit, _), (_, result) in last.items():
                    if o == op_no:
                        units[unit] = units.get(unit, True) and result == "Pass"
                ok = ok and sum(units.values()) == order["_counts"][op_no]["good"]
            leak_memo[lot_no] = ok and bool(last)
        return leak_memo[lot_no]

    serials, lines, motors = [], [], {}
    for order in sorted((o for o in b.orders if o["order_level"] == FINISHED), key=lambda o: o["order_no"]):
        no, units, at_op, times = order["order_no"], order["_units"], order["_at_op"], order["_times"]
        ops = order["_route"]["ops"]
        first = ops[0]["op_no"]
        built = {u: [] for u in units}
        for row in order["_rows"]:
            use_op = _use_op(FINISHED, row["role"], first, order["_route"]["pack_op"])
            sub = b.substitutes.get((row["bom_id"], row["line_no"]))
            queue = [[i, float(i["qty"]) / (float(sub["ratio"]) if i["substitute_used"] == "Y" else 1.0)]
                     for i in by_order.get(no, []) if i["bom_line_no"] == row["line_no"]
                     and i["reason"] in ("Normal", "Replacement for scrap")]
            k = 0
            users = at_op[use_op]
            for index, unit in enumerate(users):
                need = float(row["qty_per"])
                while need > 1e-9:
                    if k >= len(queue):
                        if need > 1e-3:
                            raise RuntimeError(f"{no} line {row['line_no']}: the issues do not cover unit {unit}")
                        break
                    issue, left = queue[k]
                    take = min(need, left)
                    ratio = float(sub["ratio"]) if issue["substitute_used"] == "Y" else 1.0
                    qty = round(take * ratio, 4)
                    if qty > 0:
                        dev = issue["deviation_no"]
                        for nc in units[unit]["concession"]:
                            if DEFECTS[nc["defect_code"]][2] == row["role"]:
                                dev = dev_by_nc[nc["nc_no"]]["deviation_no"]
                        built[unit].append({
                            "bom_line_no": row["line_no"], "role": row["role"], "component_item_code": issue["item_code"],
                            "lot_no": issue["lot_no"], "qty": qty, "uom": issue["uom"], "issue_id": issue["issue_id"],
                            "component_serial": None, "deviation_no": dev,
                            "consumed_at": _unit_time(times, use_op, index, len(users))})
                    need -= take
                    queue[k][1] -= take
                    if queue[k][1] <= 1e-9:
                        k += 1
            if sum(left for _, left in queue[k:]) > 1e-3:
                raise RuntimeError(f"{no} line {row['line_no']}: issued more than its units used")
        open_ncs = sorted((nc for nc in ncs_of.get(no, []) if nc["status"] == "Open"), key=lambda nc: nc["nc_no"])
        closed = [nc["closed_at"] for nc in ncs_of.get(no, []) if nc["closed_at"]]
        last = {}                       # serial -> plan -> (attempt, result) of its last attempt
        for r in results_of.get(no, []):
            mine = last.setdefault(r["serial_no"], {})
            if r["plan_id"] not in mine or r["attempt"] > mine[r["plan_id"]][0]:
                mine[r["plan_id"]] = (r["attempt"], r["result"])
        wi = [f"WI-{order['routing_id'][3:]}-{op['op_no']:03d}" for op in ops]
        route = order["_route"]
        mine_plans = [name for p, name in every_unit.items() if p.startswith(f"IP-{order['item_code']}-")]
        has_run = any(name != INSULATION for name in mine_plans)
        has_insulation = INSULATION in mine_plans
        sa_rows = [r for r in order["_rows"] if b.items[r["component_item_code"]]["item_type"] == SUBASSEMBLY]
        sa_role = sa_rows[0]["role"].lower() if sa_rows else None
        sa_test = "torque check" if PROFILES[route["family"]]["sa_check"] == "Rotating group" else "leak test"
        final_op = route["final_op"]
        for unit in sorted(units):
            info, serial = units[unit], _serial_no(no, unit)
            parts = built[unit]
            for n, line in enumerate(parts, start=1):
                line.update({"serial_no": serial, "line": n,
                             "source": f"production_demo: first in, first out from the issues of {no}",
                             "synthetic": "Y"})
                if line["role"] == "Motor":
                    motors.setdefault(line["lot_no"], []).append(line)
            lines += parts
            mine = {plan: result for plan, (_, result) in last.get(serial, {}).items()}

            def verdict(names):
                got = [mine[p] for p in mine if every_unit.get(p) in names]
                return "Not reached" if not got else ("Pass" if all(g == "Pass" for g in got) else "Fail")

            run = verdict({c for c in every_unit.values() if c != INSULATION}) if has_run else "Not required"
            insulation = verdict({INSULATION}) if has_insulation else "Not required"
            concessions = [dev_by_nc[nc["nc_no"]] for nc in info["concession"]]
            if info["scrap_op"] == final_op:
                final = "Fail"
            elif info["scrap_op"] is not None and info["scrap_op"] < final_op:
                final = "Not reached"
            else:
                final = "Pass by concession" if concessions else "Pass"
            heads = sorted({p["lot_no"] for p in parts if b.items[p["component_item_code"]]["item_type"] == SUBASSEMBLY})
            if not sa_rows:
                leak = "Not required"                 # 18-Dec: a spare part has no subassembly
            else:
                leak = "Pass" if heads and all(leak_passed(h) for h in heads) else "Fail"
            row = {"serial_no": serial, "order_no": no, "finished_lot_no": order["finished_lot_no"],
                   "item_code": order["item_code"], "unit_no": unit,
                   "assembled_at": _unit_time(times, first, at_op[first].index(unit), len(at_op[first])),
                   "released_at": None, "scrap_op_no": info["scrap_op"], "run_test_result": run,
                   "insulation_result": insulation, "final_inspection_result": final, "leak_test_result": leak,
                   "required_documents": None, "test_report_doc": None, "location_code": None,
                   "source": f"production_demo: unit {unit} of {no} (serial rule PRD-11)", "synthetic": "Y"}
            if info["scrap_op"] is not None:
                nc = next(nc for nc in ncs_of[no] if nc["op_no"] == info["scrap_op"]
                          and nc["defect_code"] == info["scrap_code"] and nc["disposition"] == "Scrap")
                row.update({"status": "Scrapped", "nc_no": nc["nc_no"],
                            "release_note": f"Scrapped at op {info['scrap_op']}: {info['scrap_code']} "
                                            f"{DEFECTS[info['scrap_code']][0]} ({nc['nc_no']})"})
            else:
                why = []
                if run not in ("Pass", "Not required"):
                    why.append(f"run test {run.lower()}")
                if insulation not in ("Pass", "Not required"):
                    why.append(f"insulation check {insulation.lower()}")
                if final not in ("Pass", "Pass by concession"):
                    why.append(f"final inspection {final.lower()}")
                why += [f"concession {d['deviation_no']} pending" for d in concessions if d["status"] != "Approved"]
                if leak not in ("Pass", "Not required"):
                    why.append(f"{sa_test} of the {sa_role} lot not passed")
                why += [f"{nc['nc_no']} ({nc['defect_code']}, op {nc['op_no']}) of the order is open" for nc in open_ncs]
                certs = sorted(set().union(*(certificates(p["lot_no"]) for p in parts)))
                tr = f"TR-{serial}"
                row.update({"required_documents": "; ".join([f"DRG-{order['item_code']}", *wi, *certs, tr]),
                            "test_report_doc": tr, "location_code": warehouse_of[no]})
                if why:
                    row.update({"status": "Held", "nc_no": open_ncs[0]["nc_no"] if open_ncs else None,
                                "release_note": ("Held: " + "; ".join(why))[:255]})
                else:
                    checks = (["run test"] if has_run else []) + (["insulation check"] if has_insulation else []) \
                        + ["final inspection"]
                    note = ("Released: " + (", ".join(checks[:-1]) + " and " if len(checks) > 1 else "")
                            + checks[-1] + " passed, " + (f"{sa_role} lot {sa_test} passed, " if sa_rows else "")
                            + "no open NC of the order")
                    if concessions:
                        note += (" (run-out" if route["family"] != "YP" else " (key dimension") \
                            + " accepted by concession " + ", ".join(d["deviation_no"] for d in concessions) + ")"
                    row.update({"status": "Released", "nc_no": None, "release_note": note[:255],
                                "released_at": max([order["received_at"], *closed])})
            serials.append(row)
    for order in b.orders:                        # 18-Dec: the made lots' checks, kept for the later chunks
        if order["order_level"] != FINISHED:
            certificates(order["finished_lot_no"])
            if order["order_level"] == SUBASSEMBLY:
                leak_passed(order["finished_lot_no"])
    for lot_no, used in motors.items():           # supplier serials of the motors, in the order they were used
        done = b.motor_count.get(lot_no, 0)       # 18-Dec: numbered on over the chunks
        for n, line in enumerate(sorted(used, key=lambda x: (x["issue_id"], x["serial_no"])), start=done + 1):
            line["component_serial"] = f"{lot_no}-{n:03d}"
        b.motor_count[lot_no] = done + len(used)
    return serials, lines


# ---------- 18-Dec: the anchors, the shared state of the run, the chunks ----------

def _anchor_key(line):
    """The order of the finished-product orders: date, document number, row, product (a simulated anchor has no
    document: after the real ones of its day)."""
    return (line["posting_date"], _doc_number(line.get("document_no")), int(line.get("doc_row") or 1),
            line["product_code"])


def sim_anchors(invoiced, si_products, start=None):
    """18-Dec: the simulated anchors (PRD-19) of the sold products WITHOUT any real SI receipt: one per product and
    calendar quarter of its real invoices. invoiced: {product_code, quarter ('2025-Q3'), units, first_invoice}.
    The receipt: ANCHOR_DAYS before the quarter's first invoice (a working day; not before `start`, the first day of
    the invoice data; a day earlier when the product's previous quarter already has that day); warehouse '03' like
    the real SI receipts."""
    out, used = [], set()
    for r in sorted(invoiced, key=lambda r: (r["product_code"], r["first_invoice"])):
        if r["product_code"] in si_products:
            continue
        units = float(r["units"])
        if units <= 0:
            continue
        if not units.is_integer():
            raise SystemExit(f"{r['product_code']} {r['quarter']}: {units} invoiced units is not a whole number")
        rng = _rng(r["product_code"], r["quarter"], "anchor")
        first = r["first_invoice"]
        day = first - timedelta(days=rng.randint(*ANCHOR_DAYS))
        while not _workday(day):
            day -= timedelta(days=1)
        if start and day < start:
            day = start if start < first else first
        while (r["product_code"], day) in used:          # one anchor a day per product (the key of rule 6)
            day -= timedelta(days=1)
            while not _workday(day):
                day -= timedelta(days=1)
        used.add((r["product_code"], day))
        out.append({"product_code": r["product_code"], "document_no": None, "doc_row": None, "posting_date": day,
                    "quantity": units, "warehouse_code": "03", "anchor_kind": SIM_ANCHOR, "quarter": r["quarter"],
                    "first_invoice": first})
    return out


def plan_anchors(bom, si_lines, sim_lines=(), codes=None, first_codes=None):
    """The finished-product orders to make, in the order they are made: [anchor dict + "order_no", "family",
    "first"]. The 14-Dec dataset first (the real SI lines of the products in first_codes - None: every TP product -
    numbered PO-TP-0001 ... exactly as before 18-Dec), then family by family (FAMILIES) every other anchor in date
    order, numbered on per family."""
    items = {i["item_code"]: i for i in bom["sim_items"]}
    codes = set(scope_codes(bom, codes))
    lines = [dict(line, anchor_kind=line.get("anchor_kind", REAL_ANCHOR)) for line in [*si_lines, *sim_lines]
             if line["product_code"] in codes]
    if not lines:
        raise SystemExit("No real SI receipt line of the products in scope - load the stock ledger first.")
    for line in lines:
        line["family"] = items[line["product_code"]].get("family_code") or FAMILY
        line["first"] = line["anchor_kind"] == REAL_ANCHOR and line["family"] == FAMILY and (
            first_codes is None or line["product_code"] in first_codes)
    ordered = sorted((x for x in lines if x["first"]), key=_anchor_key)
    for family in FAMILIES:
        ordered += sorted((x for x in lines if not x["first"] and x["family"] == family), key=_anchor_key)
    unknown = {x["family"] for x in lines} - set(FAMILIES)
    if unknown:
        raise SystemExit(f"No production route for the families {sorted(unknown)}")
    count = {}
    for line in ordered:
        count[line["family"]] = count.get(line["family"], 0) + 1
        line["order_no"] = f"PO-{line['family']}-{count[line['family']]:04d}"
    return ordered


class _Run:
    """18-Dec: what the chunks of a run share: the running numbers, the supplier lots (with their stock left), the
    lot prices and the lot checks of the made lots already written."""

    def __init__(self, bom, stock_date):
        self.items = {i["item_code"]: i for i in bom["sim_items"]}
        self.planning = {p["item_code"]: p for p in bom["sim_item_planning"]}
        self.stock_date = stock_date
        self.counters = dict.fromkeys(("nc", "mi", "ir", "ol", "dev", "gr"), 0)
        self.supplier = {}             # lot_no -> every supplier lot
        self.open = {}                 # item -> supplier lots with stock left, in (received_at, lot_no) order
        self.lot_count = {}            # item -> supplier lots so far (their running number)
        self.rngs = {}
        self.lot_price = {}            # lot_no -> unit price (supplier and made lots)
        self.certs_memo, self.leak_memo, self.motor_count = {}, {}, {}

    def keep(self, lots):
        """Register new supplier lots (prices, stock left)."""
        for lot in lots:
            self.supplier[lot["lot_no"]] = lot
            self.lot_price[lot["lot_no"]] = lot["unit_price_inr"]
            self.lot_count[lot["item_code"]] = self.lot_count.get(lot["item_code"], 0) + 1
            if lot["left"] > EPS:
                bisect.insort(self.open.setdefault(lot["item_code"], []), lot,
                              key=lambda x: (x["received_at"], x["lot_no"]))

    def first_lots(self, demands):
        """The 14-Dec dataset: its supplier lots exactly as before 18-Dec."""
        lots, splits = first_supplier_lots(demands, self.items, self.planning, self.stock_date)
        self.keep(lots)
        return lots, splits

    def serve(self, demands):
        """18-Dec: the demands of a later chunk, per item in time order: the oldest lot with stock left that was
        received by the demand's time, else a new delivery 2 - 6 days before it (numbered on, sized for the
        chunk's demands of the next 45 days, at least the item's lot rule)."""
        by_item = {}
        for d in demands:
            by_item.setdefault(d["item_code"], []).append(d)
        new, splits = [], {}
        for item in sorted(by_item):
            plan = self.planning.get(item)
            if plan is None or not plan.get("supplier_id"):
                raise SystemExit(f"{item}: no supplier in sim_item_planning - run ml/bom_demo.py again")
            std = _num(self.items[item]["std_cost_inr"]) or 0.0
            raw = self.items[item]["item_type"] == "Raw stock"
            certified = raw or self.items[item].get("role") == "Seal"
            rng = self.rngs.setdefault(item, _rng(item, "lots", "wide"))
            mine = sorted(by_item[item], key=lambda d: (d["issued_at"], d["order_no"], d["bom_line_no"], d["reason"]))
            times_ = [d["issued_at"] for d in mine]
            sums = [0.0]
            for d in mine:
                sums.append(sums[-1] + d["qty"])
            open_lots = self.open.setdefault(item, [])
            for i, d in enumerate(mine):
                left = d["qty"]
                while left > EPS:
                    lot = next((x for x in open_lots if x["received_at"] <= d["issued_at"] and x["left"] > EPS), None)
                    if lot is None:
                        horizon = bisect.bisect_right(times_, d["issued_at"] + timedelta(days=LOT_COVER_DAYS))
                        qty = _lot_size(max(sums[horizon] - sums[i], left), plan["min_order_qty"],
                                        plan["order_multiple"])
                        day = d["issued_at"].date() - timedelta(days=rng.randint(2, 6))
                        if not _workday(day):
                            day -= timedelta(days=1)
                        received = min(datetime.combine(day, time(10)) + timedelta(minutes=rng.randint(0, 300)),
                                       d["issued_at"])
                        n = self.lot_count.get(item, 0) + 1
                        self.lot_count[item] = n
                        lot = _new_supplier_lot(item, plan, std, raw, certified, rng, n, received, self.stock_date)
                        lot["received_qty"] = lot["left"] = float(qty)
                        self.supplier[lot["lot_no"]] = lot
                        self.lot_price[lot["lot_no"]] = lot["unit_price_inr"]
                        bisect.insort(open_lots, lot, key=lambda x: (x["received_at"], x["lot_no"]))
                        new.append(lot)
                    q = min(left, lot["left"])
                    lot["left"] -= q
                    left -= q
                    splits.setdefault(d["_key"], []).append((lot["lot_no"], q))
                    if lot["left"] <= EPS:
                        open_lots.remove(lot)
        return new, splits


def _chunks(anchors, size):
    """[(family, first, [anchor, ...])]: the 14-Dec dataset as one chunk, every family's other anchors in chunks
    of `size` finished-product orders."""
    out = []
    first = [a for a in anchors if a["first"]]
    if first:
        out.append((FAMILY, True, first))
    for family in FAMILIES:
        rest = [a for a in anchors if not a["first"] and a["family"] == family]
        for k in range(0, len(rest), size):
            out.append((family, False, rest[k:k + size]))
    return out


def _generate(bom, anchors, machine_runs, stock_date, chunk_orders=CHUNK_ORDERS):
    """Yield (label, tables): first ("master", the work centres, routes, route operations, inspection plans,
    instruments and calibrations), then one dict of the other tables per chunk of finished-product orders."""
    codes = sorted({a["product_code"] for a in anchors})
    first_day = min(a["posting_date"] for a in anchors) - timedelta(days=120)
    start = min([h["effective_from"] for h in bom["sim_bom_headers"]] + [first_day])
    master, routes = master_data(bom, start, codes)
    instrument_rows, calibration_rows = _instruments(
        start, stock_date, {w["work_centre_code"] for w in master[WORK_CENTRES_TABLE.name]})
    master.update({INSTRUMENTS_TABLE.name: instrument_rows, CALIBRATIONS_TABLE.name: calibration_rows})
    choices = _instrument_choices(master[INSPECTION_PLANS_TABLE.name], master[ROUTING_OPS_TABLE.name])
    yield "master", master
    runs = {}
    for r in machine_runs:
        runs.setdefault(r["machine_id"], []).append((r["run_start"], r["run_end"]))
    run = _Run(bom, stock_date)
    b = _Build(bom, routes, runs, stock_date)
    b.lot_price, b.certs_memo, b.leak_memo, b.motor_count = (run.lot_price, run.certs_memo, run.leak_memo,
                                                             run.motor_count)
    parts = _chunks(anchors, chunk_orders)
    of_family = {}
    for family, _, _ in parts:
        of_family[family] = of_family.get(family, 0) + 1
    seen = {}
    for family, first, chunk in parts:
        b.wide = not first
        for a in chunk:
            qty = float(a["quantity"])
            if not qty.is_integer() or qty <= 0:
                raise SystemExit(f"{a['document_no']} row {a['doc_row']}: quantity {qty} is not a whole number of units")
            b.anchor = a["anchor_kind"]
            end = datetime.combine(a["posting_date"], RECEIPT_TIME) - timedelta(minutes=15)
            size = b.items[a["product_code"]]["size_class"]
            _make_order(b, a["order_no"], a["product_code"], int(qty), end, None, None, size, a["posting_date"],
                        fg_line=a)
        lots, b.splits = run.first_lots(_demand_tuples(b, True)) if first else run.serve(b.demands)
        tables = _finish_chunk(b, run, lots, {a["order_no"]: a for a in chunk}, choices)
        b.new_chunk()
        seen[family] = seen.get(family, 0) + 1
        yield f"{family}{' (14-Dec dataset)' if first else ''} chunk {seen[family]} of {of_family[family]}", tables


def _finish_chunk(b, run, new_lots, line_of, choices):
    """The rows of one chunk (its orders and everything they made, issued, measured and found; its new supplier
    lots), numbered on from the chunks before (the old build() of 14-Dec, chunk by chunk)."""
    c = run.counters
    issues = _supplier_issues(b) + b.made_issues
    made = []
    for order in b.orders:                      # made lots become rows of sim_material_lots too
        if order["order_level"] != FINISHED:
            made.append({"lot_no": order["finished_lot_no"], "item_code": order["item_code"],
                         "lot_kind": "Production receipt", "supplier_id": None,
                         "source_order_no": order["order_no"], "received_at": order["received_at"],
                         "received_qty": float(order["good_qty"]), "unit_price_inr": 0.0, "supplier_batch": None,
                         "certificate_doc": None, "source": f"production_demo: receipt of {order['order_no']}"})
    _costs(b, issues)
    for lot in made:
        lot["unit_price_inr"] = run.lot_price[lot["lot_no"]]
    # numbering in time order, NC lot links, open / closed
    issues.sort(key=lambda i: (i["issued_at"], i["order_no"], i["bom_line_no"], i["reason"], i["lot_no"]))
    first_lot = {}
    for issue in issues:
        first_lot.setdefault((issue["order_no"], issue["bom_line_no"]), issue["lot_no"])
    b.ncs.sort(key=lambda nc: (nc["detected_at"], nc["order_no"], nc["op_no"], nc["defect_code"]))
    orders = {o["order_no"]: o for o in b.orders}
    for nc in b.ncs:
        c["nc"] += 1
        nc["nc_no"] = f"NC-{c['nc']:05d}"
    for nc in b.ncs:
        order = orders[nc["order_no"]]
        role = DEFECTS[nc["defect_code"]][2]
        row = None
        if role == "RAW":
            row = order["_rows"][0]
        elif role:
            row = next((r for r in order["_rows"] if r["role"] == role), None)
        nc["lot_no"] = first_lot.get((nc["order_no"], row["line_no"])) if row else None
        rng = _rng(nc["nc_no"], "close")
        recent = b.stock_date - nc["detected_at"].date() <= timedelta(days=OPEN_NC_DAYS)
        if recent and nc["disposition"] != "Rework" and rng.random() < 0.6:
            nc["closed_at"], nc["status"] = None, "Open"
        else:
            days = 0 if nc["disposition"] == "Rework" else rng.randint(1, 10)
            nc["closed_at"] = nc["detected_at"] + timedelta(days=days, hours=rng.randint(1, 6))
            if nc["closed_at"].date() > b.stock_date:
                nc["closed_at"], nc["status"] = None, "Open"
            else:
                nc["status"] = "Closed"
        nc["source"] = f"production_demo: {nc['disposition'].lower()} found at op {nc['op_no']} of {nc['order_no']}"
        nc["synthetic"] = "Y"
    for issue in issues:
        if isinstance(issue.get("nc_no"), dict):
            issue["nc_no"] = issue["nc_no"]["nc_no"]
    for r in b.results:
        if isinstance(r["nc_no"], dict):
            r["nc_no"] = r["nc_no"]["nc_no"]
    for issue in issues:
        c["mi"] += 1
        issue["issue_id"] = f"MI-{c['mi']:06d}"
        issue["source"] = ("production_demo: FIFO issue from a supplier lot" if not issue["lot_no"].startswith("FL-")
                           else "production_demo: issue of a made lot")
        issue["synthetic"] = "Y"
    b.results.sort(key=lambda r: (r["measured_at"], r["order_no"], r["plan_id"], r["sample_no"], r["attempt"]))
    for r in b.results:
        c["ir"] += 1
        r["result_id"] = f"IR-{c['ir']:06d}"
        r["source"] = "production_demo: measured around the nominal; failures out of limits"
        r["synthetic"] = "Y"
        ids = choices[r["plan_id"]]
        r["instrument_id"] = ids[zlib.crc32(f"{r['order_no']}:{r['op_no']}".encode()) % len(ids)]
    # 15-Dec: deviations, frozen requirements, serials and as-built
    deviation_rows, dev_by_nc = _deviations(b, issues, c["dev"])
    c["dev"] += len(deviation_rows)
    requirement_rows = _requirements(b)
    warehouse_of = {no: line.get("warehouse_code") or WIP_STORE for no, line in line_of.items()}
    made_by_no = {lot["lot_no"]: lot for lot in made}
    b.lot_index = _Chain(made_by_no, run.supplier)
    serial_rows, as_built_rows = _serials(b, issues, b.results, dev_by_nc, warehouse_of)
    lots = new_lots + made
    for lot in lots:
        lot["owner"] = OWNER
        lot["location_code"] = RM_STORE if lot["lot_kind"] == "Supplier delivery" else WIP_STORE
    log_rows = []
    for order in b.orders:
        for op in order["_route"]["ops"]:
            t, n = order["_times"][op["op_no"]], order["_counts"][op["op_no"]]
            top = max(n["scrap_by"].items(), key=lambda kv: (kv[1], kv[0]))[0] if n["scrap_by"] else None
            log_rows.append({
                "order_no": order["order_no"], "routing_id": order["routing_id"], "op_no": op["op_no"],
                "work_centre_code": t["work_centre"], "machine_id": t["machine"], "operator_code": t["operator"],
                "setup_start": t["setup_start"], "setup_end": t["setup_end"], "run_start": t["run_start"],
                "run_end": t["run_end"], "planned_setup_min": t["planned_setup"],
                "actual_setup_min": float(t["actual_setup"]), "planned_run_min": t["planned_run"],
                "actual_run_min": float(t["actual_run"]), "downtime_min": float(t["downtime"]),
                "downtime_reason": t["downtime_reason"], "input_qty": n["input"], "good_qty": n["good"],
                "scrap_qty": n["scrap"], "rework_qty": n["rework"],
                "scrap_reason": f"{top} - {DEFECTS[top][0]}" if top else None,
                "planned_cost_inr": t["planned_cost"], "actual_cost_inr": t["actual_cost"],
                "source": "production_demo: planned time x drawn factor, scrap and rework drawn per unit",
                "synthetic": "Y"})
    log_rows.sort(key=lambda r: (r["setup_start"], r["order_no"], r["op_no"]))
    for row in log_rows:
        c["ol"] += 1
        row["log_id"] = f"OL-{c['ol']:06d}"
    open_orders = {nc["order_no"] for nc in b.ncs if nc["status"] == "Open"}
    order_rows, receipt_rows = [], []
    internal = sorted((o for o in b.orders if o["order_level"] != FINISHED),
                      key=lambda o: (o["received_at"], o["order_no"]))
    gr_no = {}
    for o in internal:
        c["gr"] += 1
        gr_no[o["order_no"]] = f"SIM-GR-{c['gr']:05d}"
    for order in sorted(b.orders, key=lambda o: o["order_no"]):
        recent = b.stock_date - order["received_at"].date() < timedelta(days=CLOSE_AFTER_DAYS)
        status = "Completed" if recent or order["order_no"] in open_orders else "Closed"
        order_rows.append({k: order[k] for k in ORDERS_TABLE.column_names if k not in ("status", "synthetic")}
                          | {"status": status, "synthetic": "Y"})
        fg = order["order_level"] == FINISHED
        line = line_of.get(order["order_no"])
        real = fg and line["anchor_kind"] == REAL_ANCHOR
        if real:
            doc, doc_row = line["document_no"], int(line["doc_row"])
            source = f"Real fact_stock_ledger line {line['document_no']} row {line['doc_row']} (quantity and date)"
        elif fg:
            doc, doc_row = "SIM-FGR-" + order["order_no"][3:], 1
            source = (f"production_demo: simulated anchor - no real receipt document ({line['quarter']}: the units "
                      "invoiced in the quarter)")
        else:
            doc, doc_row = gr_no[order["order_no"]], 1
            source = f"production_demo: receipt of {order['order_no']}"
        receipt_rows.append({
            "finished_lot_no": order["finished_lot_no"], "order_no": order["order_no"], "item_code": order["item_code"],
            "order_level": order["order_level"], "qty_received": order["good_qty"], "received_at": order["received_at"],
            "receipt_doc_no": doc, "receipt_doc_row": doc_row,
            "warehouse_code": (line.get("warehouse_code") or WIP_STORE) if fg else WIP_STORE,
            "unit_material_cost_inr": order["unit_material_cost_inr"], "source": source, "synthetic": "Y"})
    lot_rows = [{k: lot[k] for k in LOTS_TABLE.column_names if k != "synthetic"} | {"synthetic": "Y"}
                for lot in sorted(lots, key=lambda lot: (lot["item_code"], lot["received_at"], lot["lot_no"]))]
    return {ORDERS_TABLE.name: order_rows, LOTS_TABLE.name: lot_rows,
            ISSUES_TABLE.name: [{k: i.get(k) for k in ISSUES_TABLE.column_names} for i in issues],
            OPLOG_TABLE.name: log_rows,
            RESULTS_TABLE.name: [{k: r[k] for k in RESULTS_TABLE.column_names} for r in b.results],
            NC_TABLE.name: [{k: nc[k] for k in NC_TABLE.column_names} for nc in b.ncs],
            RECEIPTS_TABLE.name: receipt_rows, REQUIREMENTS_TABLE.name: requirement_rows,
            SERIALS_TABLE.name: serial_rows,
            AS_BUILT_TABLE.name: [{k: a[k] for k in AS_BUILT_TABLE.column_names} for a in as_built_rows],
            DEVIATIONS_TABLE.name: [{k: d[k] for k in DEVIATIONS_TABLE.column_names} for d in deviation_rows]}


class _Chain:
    """Two dicts read as one (the first wins), without copying them."""

    def __init__(self, first, second):
        self.first, self.second = first, second

    def __getitem__(self, key):
        return self.first[key] if key in self.first else self.second[key]

    def get(self, key, default=None):
        return self.first.get(key, self.second.get(key, default))

    def __contains__(self, key):
        return key in self.first or key in self.second


def build(bom, si_lines, machine_runs=(), stock_date=None, machines=None, codes=None, sim_lines=(),
          first_codes=None, chunk_orders=CHUNK_ORDERS):
    """The whole dataset as {table name: rows} (+ "_summary": text lines), in memory (the tests; run() streams the
    same chunks into MySQL instead).

    bom           the BOM demo's rows: {"sim_items", "sim_bom_headers", "sim_mbom_lines", "sim_mbom_substitutes",
                  "sim_item_planning", "sim_suppliers": [dict, ...]}
    si_lines      the real SI receipt lines of the products: dicts with product_code, document_no, doc_row,
                  posting_date (date), quantity, warehouse_code (lines of other products are left out)
    machine_runs  the Machine Health runs on the machines ({machine_id, run_start, run_end}): busy time
    stock_date    the newest stock report date (open / closed, the price level)
    machines      the machine ids of sim_machines (only for the summary; verify() checks them)
    codes         the finished products in scope (scope_codes: None = every finished product of the BOM demo)
    sim_lines     18-Dec: the simulated anchors (sim_anchors) of sold products without a real SI receipt
    first_codes   18-Dec: the products of the 14-Dec dataset (made first; None = every TP product)
    """
    started = clock.time()
    anchors = plan_anchors(bom, si_lines, sim_lines, codes, first_codes)
    stock_date = stock_date or max(a["posting_date"] for a in anchors)
    tables = {}
    for _, part in _generate(bom, anchors, machine_runs, stock_date, chunk_orders):
        for name, rows in part.items():
            tables.setdefault(name, []).extend(rows)
    tables["_summary"] = summary(tables, bom, clock.time() - started)
    return tables


def _doc_number(document_no):
    """'SI 243' -> 243 (the order of the documents), else a large number."""
    digits = "".join(ch for ch in str(document_no) if ch.isdigit()) if document_no else ""
    return int(digits) if digits else 10 ** 9


# ---------- the summary ----------

def _pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else 0.0


class _Summary:
    """18-Dec: the run's numbers, added up chunk by chunk (the same lines as before for one chunk)."""

    def __init__(self, bom):
        self.std = {i["item_code"]: _num(i["std_cost_inr"]) or 0.0 for i in bom["sim_items"]}
        self.lines_of = {}
        for r in bom["sim_mbom_lines"]:
            self.lines_of.setdefault(r["bom_id"], []).append(r)
        self.subs = {(s["bom_id"], s["line_no"]): s for s in bom["sim_mbom_substitutes"]}
        z = lambda: dict.fromkeys(("n", "planned", "started", "good", "scrap", "rework", "pm", "am", "po", "ao",  # noqa
                                   "scrap_cost", "qty_var"), 0.0)
        self.level = {level: z() for level in LEVELS}
        self.n = {}
        self.product = {}              # item -> [orders, units, planned, actual]
        self.machines = {}
        self.plans = self.instruments = self.calibrations = 0

    def _add(self, key, value=1):
        self.n[key] = self.n.get(key, 0) + value

    def add(self, tables):
        if INSPECTION_PLANS_TABLE.name in tables:
            self.plans = len(tables[INSPECTION_PLANS_TABLE.name])
            self.instruments = len(tables.get(INSTRUMENTS_TABLE.name, []))
            self.calibrations = len(tables.get(CALIBRATIONS_TABLE.name, []))
        orders = tables.get(ORDERS_TABLE.name, [])
        issues = tables.get(ISSUES_TABLE.name, [])
        issued = {}
        for i in issues:
            ratio = float(self.subs[(i["bom_id"], i["bom_line_no"])]["ratio"]) if i["substitute_used"] == "Y" else 1.0
            key = (i["order_no"], i["bom_id"], i["bom_line_no"])
            issued[key] = issued.get(key, 0.0) + float(i["qty"]) / ratio
            self._add(f"issue {i['reason']}")
            self._add("substitute", i["substitute_used"] == "Y")
        self._add("issues", len(issues))
        item_of_top = {}
        for o in orders:
            s = self.level[o["order_level"]]
            s["n"] += 1
            for k, col in (("planned", "planned_qty"), ("started", "started_qty"), ("good", "good_qty"),
                           ("scrap", "scrap_qty"), ("rework", "rework_qty"), ("pm", "planned_material_cost_inr"),
                           ("am", "actual_material_cost_inr"), ("po", "planned_operation_cost_inr"),
                           ("ao", "actual_operation_cost_inr"), ("scrap_cost", "scrap_material_cost_inr")):
                s[k] += o[col]
            for line in self.lines_of.get(o["bom_id"], []):
                extra = issued.get((o["order_no"], o["bom_id"], line["line_no"]), 0.0) - o["good_qty"] * float(
                    line["gross_qty_per"])
                s["qty_var"] += extra * self.std[line["component_item_code"]]
            if o["order_level"] == FINISHED:
                p = self.product.setdefault(o["item_code"], [0, 0, 0.0, 0.0])
                p[0] += 1
                p[1] += o["good_qty"]
                p[2] += o["planned_material_cost_inr"]
                p[3] += o["actual_material_cost_inr"]
                item_of_top[o["order_no"]] = o["item_code"]
        for o in orders:                          # the operations of the whole tree
            p = self.product[item_of_top[o["top_order_no"]]]
            p[2] += o["planned_operation_cost_inr"]
            p[3] += o["actual_operation_cost_inr"]
        for lot in tables.get(LOTS_TABLE.name, []):
            self._add("supplier lots" if lot["lot_kind"] == "Supplier delivery" else "made lots")
        for log in tables.get(OPLOG_TABLE.name, []):
            self._add("logs")
            self._add("planned h", (log["planned_setup_min"] + log["planned_run_min"]) / 60)
            self._add("actual h", (log["actual_setup_min"] + log["actual_run_min"] + log["downtime_min"]) / 60)
            if WORK_CENTRES[log["work_centre_code"]][1] in LATHE_KINDS:
                name = log["machine_id"] or log["work_centre_code"][4:]
                self.machines[name] = self.machines.get(name, 0) + 1
        for r in tables.get(RESULTS_TABLE.name, []):
            self._add("results")
            self._add("failed", r["result"] == "Fail")
        for nc in tables.get(NC_TABLE.name, []):
            self._add("ncs")
            self._add(f"nc {nc['disposition']}")
            self._add("nc open", nc["status"] == "Open")
        reqs = tables.get(REQUIREMENTS_TABLE.name, [])
        for r in reqs:
            got = issued.get((r["order_no"], r["bom_id"], r["line_no"]), 0.0)
            self._add("req over", got > r["required_qty"] + 1e-6)
            self._add("req under", got < r["required_qty"] - 1e-6)
        self._add("reqs", len(reqs))
        self._add("req orders", len({r["order_no"] for r in reqs}))
        for s in tables.get(SERIALS_TABLE.name, []):
            self._add("serials")
            self._add(f"serial {s['status']}")
        for a in tables.get(AS_BUILT_TABLE.name, []):
            self._add("built")
            self._add("motor serials", bool(a["component_serial"]))
        for d in tables.get(DEVIATIONS_TABLE.name, []):
            self._add("devs")
            self._add(f"dev {d['kind']}")
            self._add("dev pending", d["status"] == "Pending")

    def lines(self, seconds):
        g = self.n.get
        out = []
        for level in LEVELS:
            s = self.level[level]
            out.append(f"{level} orders: {int(s['n'])}; planned {int(s['planned']):,}, started {int(s['started']):,}, "
                       f"good {int(s['good']):,}, scrap {int(s['scrap']):,} ({_pct(s['scrap'], s['started'])} %), "
                       f"reworked {int(s['rework']):,}; yield {_pct(s['good'], s['started'])} %, first-pass yield "
                       f"{_pct(s['good'] - s['rework'], s['started'])} %")
        out.append(f"lots: {g('supplier lots', 0)} supplier deliveries, {g('made lots', 0)} made lots; issues: "
                   f"{g('issues', 0):,} ("
                   + ", ".join(f"{reason} {g('issue ' + reason, 0)}"
                               for reason in ("Normal", "Replacement for scrap", "Assembly loss", "Rework replacement"))
                   + f"; {g('substitute', 0)} with a substitute)")
        out.append(f"operation logs: {g('logs', 0):,} ({sum(self.machines.values())} CNC turning: "
                   + ", ".join(f"{m} {self.machines[m]}" for m in sorted(self.machines))
                   + f"); planned {g('planned h', 0):,.0f} h, actual {g('actual h', 0):,.0f} h")
        out.append(f"inspection: {self.plans} plans, {g('results', 0):,} results ({g('failed', 0)} failed); "
                   f"non-conformances: {g('ncs', 0)} ("
                   + ", ".join(f"{d} {g('nc ' + d, 0)}" for d in ("Scrap", "Rework", "Use as is"))
                   + f"; {g('nc open', 0)} open)")
        for level in LEVELS:
            s = self.level[level]
            pm, am, po, ao = s["pm"], s["am"], s["po"], s["ao"]
            out.append(f"{level} cost (INR): material planned {pm:,.0f} actual {am:,.0f} (variance {am - pm:+,.0f}, "
                       f"{_pct(am - pm, pm):+.2f} %: quantity {s['qty_var']:+,.0f}, price "
                       f"{am - pm - s['qty_var']:+,.0f}); operations planned {po:,.0f} actual {ao:,.0f} (variance "
                       f"{ao - po:+,.0f}); scrap material {s['scrap_cost']:,.0f}")
        shown = sorted(self.product, key=lambda code: (-self.product[code][1], code))[:5]
        if len(self.product) > len(shown):
            out.append(f"finished products: {len(self.product)} with orders; cost per unit of the {len(shown)} with "
                       "most units:")
        for product in shown:
            n, units, planned, actual = self.product[product]
            out.append(f"{product}: {n} orders, {units:,} units; cost per unit planned {planned / units:,.0f} INR, "
                       f"actual {actual / units:,.0f} INR ({_pct(actual - planned, planned):+.2f} %)")
        if g("reqs"):
            over, under = g("req over", 0), g("req under", 0)
            out.append(f"requirements: {g('reqs'):,} frozen lines of {g('req orders'):,} orders; issued (all reasons) "
                       f"over the requirement on {over:,} lines, under on {under:,}, equal on "
                       f"{g('reqs') - over - under:,}")
        if g("serials"):
            out.append(f"serials: {g('serials'):,} ("
                       + ", ".join(f"{s} {g('serial ' + s, 0):,}" for s in ("Released", "Held", "Scrapped"))
                       + f"); as-built lines {g('built', 0):,} ({g('motor serials', 0):,} motor serials); deviations "
                       f"{g('devs', 0)} (" + ", ".join(f"{k} {g('dev ' + k, 0)}" for k in ("Substitute", "Concession"))
                       + f"; {g('dev pending', 0)} pending); instruments {self.instruments}, calibrations "
                       f"{self.calibrations}")
        out.append(f"built in {seconds:.1f} s")
        return out


def summary(tables, bom, seconds):
    """The run's numbers as text lines."""
    acc = _Summary(bom)
    acc.add(tables)
    return acc.lines(seconds)


# ---------- the checks (reconciliation rules of the design, section 5) ----------

def verify(tables, bom, si_lines, machines, machine_runs=(), codes=None):
    """The problems of a dataset as text lines ([] = sound). Each line starts with its rule:
    rule 0  every row of the 17 tables is marked synthetic, has only known columns and a unique key
    rule 1  per order: good output of the last operation = qty received; received + scrap = started; each
            operation's input = the good output of the one before, input = good + scrap; the NCs explain the scrap and
            the rework; every unit is tested at an every-unit test and the failures are the scrap + rework there
    rule 2  per order and MBOM line: Normal + Replacement for scrap = units that reached the consuming operation x
            qty_per (a substitute / its ratio); a Rework replacement names a rework NC; nothing issued outside the
            order's BOM; the order's material costs = its issues
    rule 3  per lot: issued <= received; no issue before the lot was received; a made lot = its order's receipt
    rule 4  per order: operation times inside the order's start and finish, in operation order, before the
            receipt; a CNC operation overlaps no other order (and no Machine Health run) on the same lathe
    rule 5  every key resolves: order -> MBOM revision and route revision effective on the order date, items,
            parent order; lots, issues, logs, work centres (18-Dec: a lathe of the route's cell), machines,
            inspection plans, results, NCs, receipts
    rule 6  finished-product orders: one per real SI line, quantity and date equal the line exactly; 18-Dec: one per
            simulated anchor (sim_anchors) of a sold product without a real SI receipt, its quantity and date
    rule 7  (15-Dec) requirement lines = the lines of the order's BOM revision, required_qty by the rule, frozen at
            release; every issue is on a requirement line, of its component or its allowed substitute
    rule 8  (15-Dec) one serial per finished unit started (scrapped = the order's scrap, released + held = received);
            per order, item and lot: as-built + assembly losses = issued; each unit has every line it reached, its
            subassemblies and motors (as many as its BOM has; each motor with its own motor serial)
    rule 9  (15-Dec) every substitute issue has a deviation of its order approved before it; every 'Use as is' NC
            one concession (approved exactly when the NC is closed)
    rule 10 (15-Dec) plans labelled as unverified assumptions; every result's instrument is of the plan's kind, at
            the operation's work centre and calibrated on the day; no released serial without a final Pass of every
            check it has, a passed subassembly lot, no open NC of its order and its drawing and test report listed
    18-Dec: the same checks chunk by chunk (Checker: master(), chunk() per chunk, finish() for what spans chunks)."""
    check = Checker(bom, si_lines, machines, machine_runs, codes)
    return check.master(tables) + check.chunk(tables) + check.finish()


class Checker:
    """18-Dec: verify() in parts - the master tables once, then each chunk of orders, then what spans the chunks
    (lot usage, lathe overlaps, the anchors without an order). Keeps only small maps between the chunks."""

    def __init__(self, bom, si_lines, machines, machine_runs=(), codes=None):
        self.items = {i["item_code"]: i for i in bom["sim_items"]}
        self.boms = _bom_maps(bom)
        self.mbom_of = {}                              # bom_id -> {line_no: line}
        for r in bom["sim_mbom_lines"]:
            self.mbom_of.setdefault(r["bom_id"], {})[r["line_no"]] = r
        self.subs = {(s["bom_id"], s["line_no"]): s for s in bom["sim_mbom_substitutes"]}
        self.suppliers = {s["supplier_id"] for s in bom["sim_suppliers"]}
        self.machine_ids = {m["machine_id"] if isinstance(m, dict) else m for m in machines}
        self.machine_runs = list(machine_runs)
        in_scope = set(scope_codes(bom, codes))
        self.real, self.sim = {}, {}
        for line in si_lines:
            if line["product_code"] not in in_scope:
                continue
            if line.get("anchor_kind", REAL_ANCHOR) == REAL_ANCHOR:
                self.real[(line["document_no"], int(line["doc_row"]))] = line
            else:
                self.sim[(line["product_code"], line["posting_date"])] = line
        self.seen_real, self.seen_sim = set(), set()
        self.lots = {}            # lot_no -> {item_code, received_at, received_qty, unit_price_inr} of every chunk
        self.used = {}            # lot_no -> issued so far
        self.busy = {}            # lathe -> [(start, end, order_no)]
        self.lot_ok = {}          # made lot -> passed its every-unit tests
        self.motor_serials = set()
        self.keys = {}            # table -> keys of the earlier chunks (order-level keys) / highest running number
        self.routings = self.route_ops = self.centres = self.plans = None
        self.instruments, self.calibrated, self.every_unit = {}, {}, {}

    # ----- rule 0 -----
    def _rule0(self, tables, names, bad):
        for table in TABLES:
            if table.name not in names:
                continue
            rows = tables.get(table.name, [])
            keys = set()
            for row in rows:
                extra = set(row) - set(table.column_names)
                if extra:
                    bad(0, f"{table.name}: values for columns not in the table: {sorted(extra)}")
                    break
                if row.get("synthetic") != "Y":
                    bad(0, f"{table.name}: a row is not marked synthetic")
                    break
                key = tuple(row.get(c) for c in table.primary_key)
                if key in keys:
                    bad(0, f"{table.name}: the key {key} twice")
                keys.add(key)
            # across the chunks: a running number goes on, an order / lot / serial is in one chunk only
            column = table.primary_key[0]
            numbered = [row[column] for row in rows if re.fullmatch(r"[A-Z]+-\d+", str(row[column]))]
            if numbered and len(numbered) == len(rows):
                low = min(int(k.split("-")[1]) for k in numbered)
                if low <= self.keys.get(table.name, 0):
                    bad(0, f"{table.name}: running number {low} again (after an earlier chunk)")
                self.keys[table.name] = max(int(k.split("-")[1]) for k in numbered)
            elif table.name in (ORDERS_TABLE.name, SERIALS_TABLE.name, RECEIPTS_TABLE.name):
                seen = self.keys.setdefault(table.name, set())
                for row in rows:
                    if row[column] in seen:
                        bad(0, f"{table.name}: the key {row[column]} in two chunks")
                        break
                seen.update(row[column] for row in rows)

    # ----- the master tables -----
    def master(self, tables):
        problems = []

        def bad(rule, message):
            problems.append(f"rule {rule}: {message}")

        names = {WORK_CENTRES_TABLE.name, ROUTINGS_TABLE.name, ROUTING_OPS_TABLE.name, INSPECTION_PLANS_TABLE.name,
                 INSTRUMENTS_TABLE.name, CALIBRATIONS_TABLE.name}
        self._rule0(tables, names, bad)
        items = self.items
        self.routings = {r["routing_id"]: r for r in tables[ROUTINGS_TABLE.name]}
        self.route_ops = {}
        for op in tables[ROUTING_OPS_TABLE.name]:
            self.route_ops.setdefault(op["routing_id"], {})[op["op_no"]] = op
        self.centres = {w["work_centre_code"]: w for w in tables[WORK_CENTRES_TABLE.name]}
        self.plans = {p["plan_id"]: p for p in tables[INSPECTION_PLANS_TABLE.name]}
        centres, routings, route_ops, plans = self.centres, self.routings, self.route_ops, self.plans
        self.pack_op = {rid: next((o for o, op in sorted(ops.items()) if op["work_centre_code"] == "PACK-01"),
                                  max(ops)) for rid, ops in route_ops.items()}
        # ----- rule 5: keys -----
        for code, w in centres.items():
            if w["kind"] == "machine" and w["machine_id"] not in self.machine_ids:
                bad(5, f"work centre {code}: machine {w['machine_id']} is not in sim_machines")
            if w["kind"] in LATHE_KINDS and not w.get("cell_code"):
                bad(5, f"work centre {code}: a lathe without its turning cell")
        for rid, r in routings.items():
            if r["item_code"] not in items:
                bad(5, f"route {rid}: item {r['item_code']} is not in sim_items")
            for op in route_ops.get(rid, {}).values():
                for wc in (op["work_centre_code"], op["alternate_work_centre_code"]):
                    if wc is not None and wc not in centres:
                        bad(5, f"route {rid} op {op['op_no']}: work centre {wc} is unknown")
            if not route_ops.get(rid):
                bad(5, f"route {rid} has no operations")
        for p in plans.values():
            if p["op_no"] not in route_ops.get(p["routing_id"], {}) or routings.get(p["routing_id"], {}).get("item_code") != p["item_code"]:
                bad(5, f"inspection plan {p['plan_id']}: no such route operation for its item")
        # ----- rule 10: plans and instruments -----
        self.instruments = {i["instrument_id"]: i for i in tables.get(INSTRUMENTS_TABLE.name, [])}
        for c in tables.get(CALIBRATIONS_TABLE.name, []):
            self.calibrated.setdefault(c["instrument_id"], []).append((c["calibrated_on"], c["valid_until"]))
        for iid, inst in self.instruments.items():
            if inst["work_centre_code"] not in centres or not self.calibrated.get(iid):
                bad(10, f"instrument {iid}: unknown work centre or never calibrated")
        for iid in set(self.calibrated) - set(self.instruments):
            bad(10, f"calibrations of an unknown instrument {iid}")
        for p in plans.values():
            if (p.get("limit_source") != LIMIT_SOURCE or p.get("approval_status") != "Unverified" or not p.get("spec_doc")
                    or not p.get("instrument_kind")):
                bad(10, f"plan {p['plan_id']}: the limits are not labelled an unverified project assumption")
            op = route_ops.get(p["routing_id"], {}).get(p["op_no"])
            if op is not None and (op["work_centre_code"] in TEST_CENTRES) != bool(p.get("test_procedure_doc")):
                bad(10, f"plan {p['plan_id']}: a test needs a test procedure document (and only a test)")
            if p["sampling"] == "Every unit":
                self.every_unit.setdefault(p["item_code"], []).append(p["plan_id"])
        return problems

    def _lathe(self, wc):
        """The lathe a log ran on (its machine, or for a lathe without Machine Health data its work centre)."""
        centre = self.centres.get(wc)
        return centre and centre["kind"] in LATHE_KINDS and (centre["machine_id"] or wc)

    # ----- one chunk -----
    def chunk(self, tables):
        problems = []

        def bad(rule, message):
            problems.append(f"rule {rule}: {message}")

        names = {t.name for t in TABLES} - {WORK_CENTRES_TABLE.name, ROUTINGS_TABLE.name, ROUTING_OPS_TABLE.name,
                                           INSPECTION_PLANS_TABLE.name, INSTRUMENTS_TABLE.name,
                                           CALIBRATIONS_TABLE.name}
        self._rule0(tables, names, bad)
        items, boms, mbom_of, subs = self.items, self.boms, self.mbom_of, self.subs
        routings, route_ops, centres, plans = self.routings, self.route_ops, self.centres, self.plans
        machine_ids = self.machine_ids
        orders = {o["order_no"]: o for o in tables[ORDERS_TABLE.name]}
        chunk_lots = {lot["lot_no"]: lot for lot in tables[LOTS_TABLE.name]}
        for lot_no, lot in chunk_lots.items():
            if lot_no in self.lots:
                bad(0, f"{LOTS_TABLE.name}: the lot {lot_no} in two chunks")
            self.lots[lot_no] = {"item_code": lot["item_code"], "received_at": lot["received_at"],
                                 "received_qty": lot["received_qty"], "unit_price_inr": lot["unit_price_inr"]}
        lots = self.lots
        ncs = {nc["nc_no"]: nc for nc in tables[NC_TABLE.name]}
        receipts = {}
        for r in tables[RECEIPTS_TABLE.name]:
            receipts.setdefault(r["order_no"], []).append(r)
        logs = {}
        for log in tables[OPLOG_TABLE.name]:
            logs.setdefault(log["order_no"], []).append(log)
        issues = {}
        for issue in tables[ISSUES_TABLE.name]:
            issues.setdefault(issue["order_no"], []).append(issue)

        # ----- rule 5: keys -----
        level_of_type = {FINISHED: FINISHED, SUBASSEMBLY: SUBASSEMBLY, MACHINED: MACHINED}
        for no, o in orders.items():
            item = items.get(o["item_code"])
            if item is None or level_of_type.get(item["item_type"]) != o["order_level"]:
                bad(5, f"{no}: item {o['item_code']} is not a {o['order_level']} of sim_items")
                continue
            day = o["order_date"]
            top = orders.get(o["top_order_no"])
            if top is None or top["order_date"] != day or top["anchor_kind"] != o["anchor_kind"]:
                bad(5, f"{no}: order date {day} (or anchor) is not the one of its finished-product order "
                       f"{o['top_order_no']}")
            revision = material_plan.effective_bom(boms, o["item_code"], day)
            if revision is None or revision["bom_id"] != o["bom_id"]:
                bad(5, f"{no}: BOM {o['bom_id']} is not the MBOM revision effective on {day}")
            route = routings.get(o["routing_id"])
            if (route is None or route["item_code"] != o["item_code"] or route["effective_from"] > day
                    or (route["effective_to"] is not None and day > route["effective_to"])):
                bad(5, f"{no}: route {o['routing_id']} is not the route revision effective on {day}")
            if o["order_level"] == FINISHED:
                if o["parent_order_no"] is not None or o["top_order_no"] != no:
                    bad(5, f"{no}: a finished-product order has a parent")
            else:
                parent = orders.get(o["parent_order_no"])
                want = (SUBASSEMBLY, FINISHED) if o["order_level"] == MACHINED else (FINISHED,)
                if parent is None or parent["order_level"] not in want:
                    bad(5, f"{no}: parent order {o['parent_order_no']} is missing or not a {' / '.join(want)} order")
                elif not any(r["component_item_code"] == o["item_code"] for r in mbom_of.get(parent["bom_id"], {}).values()):
                    bad(5, f"{no}: {o['item_code']} is not in the BOM {parent['bom_id']} of its parent")
                elif parent["top_order_no"] != o["top_order_no"]:
                    bad(5, f"{no}: top order differs from its parent's")
            if len(receipts.get(no, [])) != 1:
                bad(5, f"{no}: {len(receipts.get(no, []))} receipts instead of 1")
        for lot in chunk_lots.values():
            if lot["item_code"] not in items:
                bad(5, f"lot {lot['lot_no']}: item {lot['item_code']} is unknown")
            if lot["lot_kind"] == "Supplier delivery":
                if lot["supplier_id"] not in self.suppliers:
                    bad(5, f"lot {lot['lot_no']}: supplier {lot['supplier_id']} is not in sim_suppliers")
            elif lot["source_order_no"] not in orders or orders[lot["source_order_no"]]["item_code"] != lot["item_code"]:
                bad(5, f"lot {lot['lot_no']}: the order that made it is missing")
        for no, rows in issues.items():
            for i in rows:
                if no not in orders:
                    bad(5, f"issue {i['issue_id']}: order {no} is unknown")
                    break
                if i["lot_no"] not in lots or lots[i["lot_no"]]["item_code"] != i["item_code"]:
                    bad(5, f"issue {i['issue_id']}: lot {i['lot_no']} is missing or of another item")
                if i["item_code"] not in items:
                    bad(5, f"issue {i['issue_id']}: item {i['item_code']} is unknown")
                if i["nc_no"] is not None and i["nc_no"] not in ncs:
                    bad(5, f"issue {i['issue_id']}: NC {i['nc_no']} is unknown")
        for no, rows in logs.items():
            for log in rows:
                o = orders.get(no)
                op = route_ops.get(log["routing_id"], {}).get(log["op_no"])
                if o is None or op is None or log["routing_id"] != o["routing_id"]:
                    bad(5, f"log {log['log_id']}: order or route operation unknown")
                    continue
                wc = log["work_centre_code"]
                cell = (centres.get(wc) or {}).get("cell_code")
                if wc not in (op["work_centre_code"], op["alternate_work_centre_code"]) and not (
                        cell and cell == (centres.get(op["work_centre_code"]) or {}).get("cell_code")):
                    bad(5, f"log {log['log_id']}: work centre {wc} is not the route's (nor a lathe of its cell)")
                centre = centres.get(wc)
                if centre is None or centre["machine_id"] != log["machine_id"] or (
                        log["machine_id"] is not None and log["machine_id"] not in machine_ids):
                    bad(5, f"log {log['log_id']}: machine {log['machine_id']} does not fit work centre {wc}")
        for r in tables[RESULTS_TABLE.name]:
            o, p = orders.get(r["order_no"]), plans.get(r["plan_id"])
            if o is None or p is None or p["item_code"] != o["item_code"] or p["op_no"] != r["op_no"]:
                bad(5, f"result {r['result_id']}: order or plan unknown, or a plan of another item")
                continue
            outside = not (float(p["lower_limit"]) <= float(r["measured_value"]) <= float(p["upper_limit"]))
            if outside != (r["result"] == "Fail"):
                bad(5, f"result {r['result_id']}: {r['result']} does not fit the value and the limits")
            if (r["result"] == "Fail") != (r["nc_no"] is not None) or (r["nc_no"] and (
                    r["nc_no"] not in ncs or ncs[r["nc_no"]]["order_no"] != r["order_no"])):
                bad(5, f"result {r['result_id']}: a failure needs an NC of its order (and a pass none)")
        for nc in ncs.values():
            o = orders.get(nc["order_no"])
            if o is None or nc["op_no"] not in route_ops.get(o["routing_id"], {}) or nc["item_code"] != o["item_code"]:
                bad(5, f"{nc['nc_no']}: order, operation or item unknown")
            if nc["lot_no"] is not None and nc["lot_no"] not in lots:
                bad(5, f"{nc['nc_no']}: lot {nc['lot_no']} is unknown")
            if nc["disposition"] not in ("Scrap", "Rework", "Use as is") or nc["qty_affected"] <= 0:
                bad(5, f"{nc['nc_no']}: wrong disposition or quantity")
        for no, rows in receipts.items():
            for r in rows:
                if no not in orders or orders[no]["item_code"] != r["item_code"]:
                    bad(5, f"receipt {r['finished_lot_no']}: order {no} unknown or another item")

        # ----- rule 1: quantities -----
        nc_sum = {}
        for nc in ncs.values():
            key = (nc["order_no"], nc["op_no"], nc["disposition"])
            nc_sum[key] = nc_sum.get(key, 0) + nc["qty_affected"]
        first_tests = {}
        for r in tables[RESULTS_TABLE.name]:
            p = plans.get(r["plan_id"])
            if p and p["sampling"] == "Every unit" and r["attempt"] == 1:
                first_tests.setdefault((r["order_no"], r["op_no"]), {}).setdefault(r["sample_no"], []).append(r["result"])
        for no, o in orders.items():
            rows = sorted(logs.get(no, []), key=lambda log: log["op_no"])
            planned_ops = sorted(route_ops.get(o["routing_id"], {}))
            if [log["op_no"] for log in rows] != planned_ops:
                bad(1, f"{no}: operation logs {[log['op_no'] for log in rows]} are not the route's {planned_ops}")
                continue
            received = sum(r["qty_received"] for r in receipts.get(no, []))
            if rows[-1]["good_qty"] != received or o["good_qty"] != received:
                bad(1, f"{no}: good output of the last operation {rows[-1]['good_qty']} != received {received}")
            scrap = sum(log["scrap_qty"] for log in rows)
            if received + scrap != o["started_qty"] or rows[0]["input_qty"] != o["started_qty"] or scrap != o["scrap_qty"]:
                bad(1, f"{no}: received {received} + scrap {scrap} != started {o['started_qty']}")
            if sum(log["rework_qty"] for log in rows) != o["rework_qty"]:
                bad(1, f"{no}: rework of the logs != the order's")
            for a, b in zip(rows, rows[1:]):
                if b["input_qty"] != a["good_qty"]:
                    bad(1, f"{no}: op {b['op_no']} starts {b['input_qty']} but op {a['op_no']} passed {a['good_qty']}")
            for log in rows:
                if log["input_qty"] != log["good_qty"] + log["scrap_qty"] or log["rework_qty"] > log["good_qty"]:
                    bad(1, f"{no} op {log['op_no']}: input != good + scrap (or more rework than good)")
                if nc_sum.get((no, log["op_no"], "Scrap"), 0) != log["scrap_qty"]:
                    bad(1, f"{no} op {log['op_no']}: scrap {log['scrap_qty']} != the scrap NCs "
                           f"{nc_sum.get((no, log['op_no'], 'Scrap'), 0)}")
                if nc_sum.get((no, log["op_no"], "Rework"), 0) != log["rework_qty"]:
                    bad(1, f"{no} op {log['op_no']}: rework {log['rework_qty']} != the rework NCs")
                tested = first_tests.get((no, log["op_no"]))
                if tested is not None:
                    failed = sum(1 for results in tested.values() if "Fail" in results)
                    if len(tested) != log["input_qty"] or failed != log["scrap_qty"] + log["rework_qty"]:
                        bad(1, f"{no} op {log['op_no']}: {len(tested)} units tested, {failed} failed - the log says "
                               f"{log['input_qty']} units, {log['scrap_qty'] + log['rework_qty']} scrapped or reworked")
            if o["order_level"] != MACHINED and o["good_qty"] != o["planned_qty"]:
                bad(1, f"{no}: an assembly order ends on {o['good_qty']}, not its planned {o['planned_qty']}")
            if o["good_qty"] < o["planned_qty"]:
                bad(1, f"{no}: good output {o['good_qty']} under the planned {o['planned_qty']}")

        # ----- rule 2: material -----
        for no, o in orders.items():
            rows = issues.get(no, [])
            lines = list(mbom_of.get(o["bom_id"], {}).values())
            line_nos = {r["line_no"] for r in lines}
            log_by_op = {log["op_no"]: log for log in logs.get(no, [])}
            for i in rows:
                if i["bom_id"] != o["bom_id"] or i["bom_line_no"] not in line_nos:
                    bad(2, f"issue {i['issue_id']}: {i['bom_id']} line {i['bom_line_no']} is not in the order's BOM")
            by_line = {}
            for i in rows:
                if i["bom_id"] == o["bom_id"]:
                    by_line.setdefault(i["bom_line_no"], []).append(i)
            for line in lines:
                mine = by_line.get(line["line_no"], [])
                sub = subs.get((line["bom_id"], line["line_no"]))
                ops_used = {i["op_no"] for i in mine if i["reason"] in ("Normal", "Replacement for scrap")}
                if len(ops_used) != 1:
                    bad(2, f"{no} line {line['line_no']}: issued at operations {sorted(ops_used)} (one expected)")
                    continue
                op_no = ops_used.pop()
                reached = log_by_op.get(op_no, {}).get("input_qty", 0)
                issued = 0.0
                for i in mine:
                    if i["item_code"] == line["component_item_code"] and i["substitute_used"] == "N":
                        factor = 1.0
                    elif sub and i["item_code"] == sub["substitute_item_code"] and i["substitute_used"] == "Y":
                        factor = 1.0 / float(sub["ratio"])
                    else:
                        bad(2, f"issue {i['issue_id']}: {i['item_code']} is not the component of line {line['line_no']} "
                               "nor its substitute")
                        continue
                    if i["qty"] <= 0:
                        bad(2, f"issue {i['issue_id']}: quantity not positive")
                    if i["reason"] in ("Normal", "Replacement for scrap"):
                        issued += float(i["qty"]) * factor
                    elif i["reason"] == "Rework replacement":
                        nc = ncs.get(i["nc_no"])
                        if nc is None or nc["order_no"] != no or nc["disposition"] != "Rework":
                            bad(2, f"issue {i['issue_id']}: a rework replacement without a rework NC of {no}")
                    elif i["reason"] != "Assembly loss":
                        bad(2, f"issue {i['issue_id']}: unknown reason {i['reason']}")
                expected = reached * float(line["qty_per"])
                if abs(issued - expected) > 1e-3 * max(1.0, expected):
                    bad(2, f"{no} line {line['line_no']} ({line['component_item_code']}): issued {issued:.4f} for "
                           f"{reached} units x {float(line['qty_per'])} = {expected:.4f}")
            cost = sum(float(i["cost_inr"]) for i in rows)
            if abs(cost - float(o["actual_material_cost_inr"])) > 0.01 * max(1, len(rows)):
                bad(2, f"{no}: actual material cost {o['actual_material_cost_inr']} != its issues {cost:.2f}")
            planned = sum(o["good_qty"] * float(r["gross_qty_per"]) * (_num(items[r["component_item_code"]]["std_cost_inr"]) or 0)
                          for r in lines if r["component_item_code"] in items)
            if abs(planned - float(o["planned_material_cost_inr"])) > 0.05:
                bad(2, f"{no}: planned material cost {o['planned_material_cost_inr']} != good x gross BOM x standard "
                       f"cost {planned:.2f}")

        # ----- rule 3: lots (issued <= received: finish()) -----
        for rows in issues.values():
            for i in rows:
                lot = lots.get(i["lot_no"])
                if lot is None:
                    continue
                self.used[i["lot_no"]] = self.used.get(i["lot_no"], 0.0) + float(i["qty"])
                if i["issued_at"] < lot["received_at"]:
                    bad(3, f"issue {i['issue_id']}: issued {i['issued_at']} before lot {i['lot_no']} was received "
                           f"{lot['received_at']}")
                if abs(float(i["cost_inr"]) - round(float(i["qty"]) * float(lot["unit_price_inr"]), 2)) > 0.011:
                    bad(3, f"issue {i['issue_id']}: not priced at its lot's price")
        for lot in chunk_lots.values():
            if lot["lot_kind"] == "Production receipt":
                r = receipts.get(lot["source_order_no"], [None])[0]
                if (r is None or r["finished_lot_no"] != lot["lot_no"] or float(r["qty_received"]) != float(lot["received_qty"])
                        or r["received_at"] != lot["received_at"]):
                    bad(3, f"lot {lot['lot_no']}: not the receipt of its order")

        # ----- rule 4: times (overlaps on a lathe: finish()) -----
        for no, o in orders.items():
            rows = sorted(logs.get(no, []), key=lambda log: log["op_no"])
            before = o["actual_start"]
            for log in rows:
                if not (log["setup_start"] <= log["setup_end"] <= log["run_start"] <= log["run_end"]):
                    bad(4, f"{no} op {log['op_no']}: setup and run times out of order")
                if log["setup_start"] < before:
                    bad(4, f"{no} op {log['op_no']}: starts before the operation before it ended (or before the order)")
                before = log["run_end"]
                lathe = self._lathe(log["work_centre_code"])
                if lathe:
                    self.busy.setdefault(lathe, []).append((log["setup_start"], log["run_end"], no))
            if rows and (rows[0]["setup_start"] != o["actual_start"] or rows[-1]["run_end"] != o["actual_finish"]):
                bad(4, f"{no}: actual start / finish are not its first / last operation")
            if o["released_at"] > o["actual_start"]:
                bad(4, f"{no}: released after it started")
            for r in receipts.get(no, []):
                if r["received_at"] < o["actual_finish"]:
                    bad(4, f"{no}: received before its last operation ended")

        # ----- rule 6: anchored on the real SI lines (18-Dec: or on a simulated anchor) -----
        for o in orders.values():
            if o["order_level"] != FINISHED:
                continue
            r = (receipts.get(o["order_no"]) or [None])[0]
            if o["anchor_kind"] == SIM_ANCHOR:
                key = (o["item_code"], o["order_date"])
                line = self.sim.get(key)
                if line is None or o["source_document_no"] is not None:
                    bad(6, f"{o['order_no']}: {key} is not a simulated anchor of a product in scope")
                    continue
                if key in self.seen_sim:
                    bad(6, f"{o['order_no']}: the simulated anchor {key} has two orders")
                self.seen_sim.add(key)
                if (o["planned_qty"] != float(line["quantity"]) or r is None
                        or float(r["qty_received"]) != float(line["quantity"])
                        or r["received_at"].date() != line["posting_date"]
                        or (r["receipt_doc_no"], r["receipt_doc_row"]) != ("SIM-FGR-" + o["order_no"][3:], 1)):
                    bad(6, f"{o['order_no']}: quantity / date / receipt document does not equal the anchor {key}")
                continue
            if o["anchor_kind"] != REAL_ANCHOR:
                bad(6, f"{o['order_no']}: unknown anchor kind {o['anchor_kind']}")
                continue
            key = (o["source_document_no"], o["source_doc_row"])
            line = self.real.get(key)
            if line is None:
                bad(6, f"{o['order_no']}: {key} is not a real SI line of a product in scope")
                continue
            if key in self.seen_real:
                bad(6, f"{o['order_no']}: the SI line {key} has two orders")
            self.seen_real.add(key)
            if (o["item_code"] != line["product_code"] or o["planned_qty"] != float(line["quantity"])
                    or r is None or float(r["qty_received"]) != float(line["quantity"])):
                bad(6, f"{o['order_no']}: quantity / product does not equal the SI line {key}")
            elif (r["received_at"].date() != line["posting_date"] or o["order_date"] != line["posting_date"]
                  or (r["receipt_doc_no"], r["receipt_doc_row"]) != key):
                bad(6, f"{o['order_no']}: receipt date / document does not equal the SI line {key}")
        self._thread(tables, orders, lots, ncs, receipts, logs, issues, bad)
        return problems

    # ----- what spans the chunks -----
    def finish(self):
        problems = []

        def bad(rule, message):
            problems.append(f"rule {rule}: {message}")

        for lot_no, qty in self.used.items():
            if qty > float(self.lots[lot_no]["received_qty"]) + 1e-4:
                bad(3, f"lot {lot_no}: issued {qty:.4f} > received {self.lots[lot_no]['received_qty']}")
        for lathe, spans in self.busy.items():
            spans.sort()
            for a, b in zip(spans, spans[1:]):
                if a[1] > b[0]:
                    bad(4, f"machine {lathe}: {a[2]} and {b[2]} overlap")
            starts = [s[0] for s in spans]
            for run in self.machine_runs:
                if run["machine_id"] == lathe:
                    k = bisect.bisect_left(starts, run["run_end"])
                    for s in spans[max(0, k - 50):k]:
                        if _overlaps(s[0], s[1], run["run_start"], run["run_end"]):
                            bad(4, f"machine {lathe}: {s[2]} overlaps the Machine Health run {run.get('run_id')}")
        missing = set(self.real) - self.seen_real
        if missing:
            bad(6, f"{len(missing)} real SI line(s) without an order, e.g. {sorted(missing)[0]}")
        missing = set(self.sim) - self.seen_sim
        if missing:
            bad(6, f"{len(missing)} simulated anchor(s) without an order, e.g. {sorted(missing)[0]}")
        return problems

    def _thread(self, tables, orders, lots, ncs, receipts, logs, issues, bad):
        """15-Dec: rules 7 - 10 of verify() on a chunk (the maps are chunk()'s)."""
        items, mbom_of, subs, route_ops, centres, plans = (self.items, self.mbom_of, self.subs, self.route_ops,
                                                          self.centres, self.plans)
        # ----- rule 7: the frozen requirements -----
        reqs = {}
        for r in tables.get(REQUIREMENTS_TABLE.name, []):
            reqs.setdefault(r["order_no"], {})[r["line_no"]] = r
        for no in set(reqs) - set(orders):
            bad(7, f"requirements of an unknown order {no}")
        for no, o in orders.items():
            mine, lines = reqs.get(no, {}), mbom_of.get(o["bom_id"], {})
            if set(mine) != set(lines):
                bad(7, f"{no}: requirement lines {sorted(mine)} are not the lines {sorted(lines)} of {o['bom_id']}")
            first = min(route_ops.get(o["routing_id"], {0: None}))
            for line_no, r in mine.items():
                line = lines.get(line_no)
                if line is None:
                    continue
                if (r["bom_id"] != o["bom_id"] or r["component_item_code"] != line["component_item_code"]
                        or r["uom"] != line["uom"]
                        or any(abs(float(r[k]) - float(line[k] or 0)) > 1e-6 for k in ("qty_per", "scrap_pct", "gross_qty_per"))):
                    bad(7, f"{no} line {line_no}: the frozen requirement differs from {o['bom_id']} line {line_no} "
                           "(a released BOM revision was changed after the order was released)")
                want = _required_qty(o["order_level"], o["planned_qty"], float(r["gross_qty_per"]))
                if r["planned_qty"] != o["planned_qty"] or abs(float(r["required_qty"]) - want) > 1e-4:
                    bad(7, f"{no} line {line_no}: required_qty {r['required_qty']} != planned {o['planned_qty']} x "
                           f"{r['gross_qty_per']} = {want}")
                if r["frozen_at"] != o["released_at"]:
                    bad(7, f"{no} line {line_no}: frozen at {r['frozen_at']}, not when the order was released")
                sub = subs.get((o["bom_id"], line_no))
                if (r["substitute_allowed"] == "Y") != bool(sub) or (
                        sub and r["substitute_item_code"] != sub["substitute_item_code"]):
                    bad(7, f"{no} line {line_no}: the allowed substitute is not the MBOM's")
                if r["op_no"] != _use_op(o["order_level"], line["role"], first, self.pack_op[o["routing_id"]]):
                    bad(7, f"{no} line {line_no}: used at op {r['op_no']}, not at the route's operation for the line")
            for i in issues.get(no, []):
                r = mine.get(i["bom_line_no"])
                if r is None or i["bom_id"] != r["bom_id"]:
                    bad(7, f"issue {i['issue_id']}: line {i['bom_line_no']} is not a requirement line of {no}")
                elif i["item_code"] != r["component_item_code"] and not (
                        r["substitute_allowed"] == "Y" and i["item_code"] == r["substitute_item_code"]):
                    bad(7, f"issue {i['issue_id']}: {i['item_code']} is neither the requirement's component nor its "
                           "allowed substitute")

        # ----- rule 8: serials and as-built -----
        serials = {s["serial_no"]: s for s in tables.get(SERIALS_TABLE.name, [])}
        serials_of, built_of = {}, {}
        for s in serials.values():
            serials_of.setdefault(s["order_no"], []).append(s)
        for a in tables.get(AS_BUILT_TABLE.name, []):
            built_of.setdefault(a["serial_no"], []).append(a)
        for serial in set(built_of) - set(serials):
            bad(8, f"as-built lines of an unknown serial {serial}")
        by_id = {i["issue_id"]: i for rows in issues.values() for i in rows}
        motor_serials = self.motor_serials
        for no, o in orders.items():
            mine = serials_of.get(no, [])
            if o["order_level"] != FINISHED:
                if mine:
                    bad(8, f"{no}: serials for an order that is not a finished product")
                continue
            receipt = (receipts.get(no) or [None])[0]
            count = {k: sum(1 for s in mine if s["status"] == k) for k in ("Released", "Held", "Scrapped")}
            if sorted(s["unit_no"] for s in mine) != list(range(1, o["started_qty"] + 1)):
                bad(8, f"{no}: {len(mine)} serials for {o['started_qty']} units started")
            if (count["Scrapped"] != o["scrap_qty"] or count["Released"] + count["Held"] != o["good_qty"]
                    or receipt is None or receipt["qty_received"] != count["Released"] + count["Held"]):
                bad(8, f"{no}: serials released {count['Released']} + held {count['Held']} / scrapped {count['Scrapped']} "
                       f"do not match good {o['good_qty']} / scrap {o['scrap_qty']}")
            got, want = {}, {}
            for i in issues.get(no, []):
                key = (i["item_code"], i["lot_no"])
                want[key] = want.get(key, 0.0) + float(i["qty"])
                # lost or wasted: in no unit; 18-Dec: a part replaced in rework at the finished product (a hydraulic
                # motor's seal) - one part more than the units hold, the removed one is scrapped
                if i["reason"] in ("Assembly loss", "Rework replacement"):
                    got[key] = got.get(key, 0.0) + float(i["qty"])
            req = reqs.get(no, {})
            want_heads = sum(float(r["qty_per"]) for r in req.values()
                             if items.get(r["component_item_code"], {}).get("item_type") == SUBASSEMBLY)
            want_motors = sum(1 for r in req.values() if r["role"] == "Motor")
            for s in mine:
                if (s["serial_no"] != _serial_no(no, s["unit_no"]) or s["item_code"] != o["item_code"]
                        or receipt is None or s["finished_lot_no"] != receipt["finished_lot_no"]):
                    bad(8, f"serial {s['serial_no']}: number, lot or item does not fit {no}")
                per_line, heads, motors = {}, 0.0, []
                for a in built_of.get(s["serial_no"], []):
                    i = by_id.get(a["issue_id"])
                    if (i is None or i["order_no"] != no or i["lot_no"] != a["lot_no"] or i["item_code"] != a["component_item_code"]
                            or i["bom_line_no"] != a["bom_line_no"] or i["reason"] not in ("Normal", "Replacement for scrap")):
                        bad(8, f"as-built {a['serial_no']} line {a['line']}: issue {a['issue_id']} is not a kit issue of "
                               f"{no} of that item and lot")
                        continue
                    key = (a["component_item_code"], a["lot_no"])
                    got[key] = got.get(key, 0.0) + float(a["qty"])
                    ratio = float(subs[(o["bom_id"], a["bom_line_no"])]["ratio"]) if i["substitute_used"] == "Y" else 1.0
                    per_line[a["bom_line_no"]] = per_line.get(a["bom_line_no"], 0.0) + float(a["qty"]) / ratio
                    if items.get(a["component_item_code"], {}).get("item_type") == SUBASSEMBLY:
                        heads += float(a["qty"])
                    if a["role"] == "Motor":
                        motors.append(a)
                        if not a["component_serial"] or not a["component_serial"].startswith(a["lot_no"] + "-") or \
                                a["component_serial"] in motor_serials:
                            bad(8, f"as-built {a['serial_no']}: motor serial {a['component_serial']} is missing, not of "
                                   f"lot {a['lot_no']} or used twice")
                        motor_serials.add(a["component_serial"])
                for line_no, r in req.items():
                    reached = s["scrap_op_no"] is None or r["op_no"] <= s["scrap_op_no"]
                    expected = float(r["qty_per"]) if reached else 0.0
                    if abs(per_line.get(line_no, 0.0) - expected) > 1e-3:
                        bad(8, f"serial {s['serial_no']} line {line_no}: as-built {per_line.get(line_no, 0.0):.4f}, the "
                               f"unit needs {expected}")
                if s["status"] != "Scrapped" and (abs(heads - want_heads) > 1e-9 or len(motors) != want_motors
                                                  or any(float(m["qty"]) != 1.0 for m in motors)):
                    bad(8, f"serial {s['serial_no']}: {heads:g} subassemblies and {len(motors)} motors ({want_heads:g} "
                           f"and {want_motors} expected)")
            for key in set(got) | set(want):
                if abs(got.get(key, 0.0) - want.get(key, 0.0)) > 1e-3:
                    bad(8, f"{no} {key[0]} lot {key[1]}: as-built + assembly losses {got.get(key, 0.0):.4f} != issued "
                           f"{want.get(key, 0.0):.4f}")

        # ----- rule 9: deviations -----
        devs = {d["deviation_no"]: d for d in tables.get(DEVIATIONS_TABLE.name, [])}
        for rows in issues.values():
            for i in rows:
                d = devs.get(i.get("deviation_no"))
                if i["substitute_used"] == "Y":
                    if (d is None or d["kind"] != "Substitute" or d["status"] != "Approved" or d["order_no"] != i["order_no"]
                            or d["item_code"] != i["item_code"] or d["approved_at"] is None or d["approved_at"] > i["issued_at"]):
                        bad(9, f"issue {i['issue_id']}: a substitute without an approved deviation of its order (approved "
                               "before the issue)")
                elif i.get("deviation_no") is not None:
                    bad(9, f"issue {i['issue_id']}: deviation {i['deviation_no']} on an issue that is not a substitute")
        concessions = {}
        for d in devs.values():
            if d["order_no"] not in orders or d["kind"] not in ("Substitute", "Concession"):
                bad(9, f"{d['deviation_no']}: unknown order or kind")
            if (d["status"] == "Approved") != (d["approved_at"] is not None and d["approved_by"] is not None) or \
                    d["status"] not in ("Approved", "Pending"):
                bad(9, f"{d['deviation_no']}: status {d['status']} does not fit its approval")
            if d["kind"] == "Concession":
                concessions.setdefault(d["nc_no"], []).append(d)
        for nc_no in set(concessions) - set(ncs):
            bad(9, f"a concession for an unknown NC {nc_no}")
        for nc in ncs.values():
            mine = concessions.get(nc["nc_no"], [])
            if nc["disposition"] == "Use as is":
                if len(mine) != 1:
                    bad(9, f"{nc['nc_no']}: a 'Use as is' NC needs one concession deviation, it has {len(mine)}")
                elif mine[0]["order_no"] != nc["order_no"] or (mine[0]["status"] == "Approved") != (nc["status"] == "Closed"):
                    bad(9, f"{nc['nc_no']}: its concession {mine[0]['deviation_no']} is of another order, or approved "
                           "while the NC is open (or pending while it is closed)")
            elif mine:
                bad(9, f"{nc['nc_no']}: a concession for a {nc['disposition']} NC")
        for serial, rows in built_of.items():
            for a in rows:
                d = devs.get(a["deviation_no"]) if a["deviation_no"] else None
                if a["deviation_no"] and (d is None or serial not in serials or d["order_no"] != serials[serial]["order_no"]):
                    bad(9, f"as-built {serial} line {a['line']}: deviation {a['deviation_no']} unknown or of another order")

        # ----- rule 10: quality controls and the release gate -----
        instruments, calibrated = self.instruments, self.calibrated     # checked in master()
        valid = {}
        last = {}                                    # (order_no, serial or sample_no, plan) -> (attempt, result, nc_no)
        for r in tables[RESULTS_TABLE.name]:
            p, inst = plans.get(r["plan_id"]), instruments.get(r["instrument_id"])
            op = route_ops.get(p["routing_id"], {}).get(p["op_no"]) if p else None
            if inst is None or op is None or inst["kind"] != p["instrument_kind"] or inst["work_centre_code"] != op["work_centre_code"]:
                bad(10, f"result {r['result_id']}: instrument {r['instrument_id']} is not a "
                        f"{p['instrument_kind'] if p else '?'} of the operation's work centre")
                continue
            day = r["measured_at"].date()
            key = (r["instrument_id"], day)
            if key not in valid:
                valid[key] = inst["in_service_from"] <= day and any(a <= day <= b for a, b in calibrated.get(key[0], ()))
            if not valid[key]:
                bad(10, f"result {r['result_id']}: instrument {r['instrument_id']} has no valid calibration on {day}")
            if r.get("serial_no") is not None and (r["serial_no"] not in serials
                                                   or serials[r["serial_no"]]["order_no"] != r["order_no"]):
                bad(10, f"result {r['result_id']}: serial {r['serial_no']} is not a pump of {r['order_no']}")
            unit = r.get("serial_no") or r["sample_no"]
            k = (r["order_no"], unit, r["plan_id"])
            if k not in last or r["attempt"] > last[k][0]:
                last[k] = (r["attempt"], r["result"], r["nc_no"])
        by_unit = {}                                 # order_no -> unit -> plan -> (attempt, result, nc_no)
        for (order_no, unit, plan_id), v in last.items():
            by_unit.setdefault(order_no, {}).setdefault(unit, {})[plan_id] = v
        every_unit = self.every_unit
        lot_ok = self.lot_ok

        def lot_passed(lot_no):
            """A made lot passed its every-unit tests: per test operation, the units whose last attempts all passed =
            the good output of the operation."""
            if lot_no not in lot_ok:
                lot = chunk_lots.get(lot_no)
                order = orders.get(lot["source_order_no"]) if lot else None
                ok = order is not None and bool(every_unit.get(order["item_code"]))
                if ok:
                    ops = {plans[p]["op_no"] for p in every_unit[order["item_code"]]}
                    log_of = {log["op_no"]: log for log in logs.get(order["order_no"], [])}
                    for op_no in ops:
                        mine = [p for p in every_unit[order["item_code"]] if plans[p]["op_no"] == op_no]
                        passed = sum(1 for v in by_unit.get(order["order_no"], {}).values()
                                     if any(p in v for p in mine) and all(v.get(p, (0, "Fail"))[1] == "Pass" for p in mine))
                        ok = ok and passed == log_of.get(op_no, {}).get("good_qty")
                lot_ok[lot_no] = ok
            return lot_ok[lot_no]

        chunk_lots = {lot["lot_no"]: lot for lot in tables[LOTS_TABLE.name]}
        for lot in chunk_lots.values():          # 18-Dec: kept for the units of later chunks
            if lot["lot_kind"] == "Production receipt" and items.get(lot["item_code"], {}).get("item_type") == SUBASSEMBLY:
                lot_passed(lot["lot_no"])
        open_of = {}
        for nc in ncs.values():
            if nc["status"] == "Open":
                open_of.setdefault(nc["order_no"], []).append(nc["nc_no"])
        for serial, s in serials.items():
            if s["status"] not in ("Released", "Held", "Scrapped"):
                bad(10, f"serial {serial}: unknown status {s['status']}")
                continue
            if s["status"] == "Scrapped":
                if s["scrap_op_no"] is None or s["released_at"] is not None:
                    bad(10, f"serial {serial}: scrapped without its operation, or released")
                continue
            if s["status"] == "Held":
                if s["released_at"] is not None:
                    bad(10, f"serial {serial}: held but has a release time")
                continue
            results_of = by_unit.get(s["order_no"], {}).get(serial, {})
            missing = [p for p in every_unit.get(s["item_code"], []) if results_of.get(p, (0, "Fail"))[1] != "Pass"]
            failed = [p for p, (_, result, nc_no) in results_of.items() if result != "Pass" and not (
                nc_no in concessions and concessions[nc_no][0]["status"] == "Approved")]
            heads = {a["lot_no"] for a in built_of.get(serial, [])
                     if items.get(a["component_item_code"], {}).get("item_type") == SUBASSEMBLY}
            docs = (s["required_documents"] or "").split("; ")
            receipt = (receipts.get(s["order_no"]) or [None])[0]
            if missing or failed:
                bad(10, f"serial {serial}: released without a final Pass of {sorted(set(missing + failed))}")
            names = {plans[p]["characteristic"] for p in every_unit.get(s["item_code"], [])}
            has_sa = any(items.get(r["component_item_code"], {}).get("item_type") == SUBASSEMBLY
                         for r in reqs.get(s["order_no"], {}).values())
            want = ("Pass" if names - {INSULATION} else "Not required", "Pass" if INSULATION in names else
                    "Not required", "Pass" if has_sa else "Not required")
            if s["scrap_op_no"] is not None or (s["run_test_result"], s["insulation_result"], s["leak_test_result"]) != \
                    want or s["final_inspection_result"] not in ("Pass", "Pass by concession"):
                bad(10, f"serial {serial}: released with a check that did not pass")
            if (not heads if has_sa else heads) or not all(lot_passed(h) for h in heads):
                bad(10, f"serial {serial}: released but the lot test of its subassembly lot {sorted(heads)} did not "
                        "pass")
            if open_of.get(s["order_no"]):
                bad(10, f"serial {serial}: released while {open_of[s['order_no']][0]} of its order is open")
            if f"TR-{serial}" not in docs or f"DRG-{s['item_code']}" not in docs or s["test_report_doc"] != f"TR-{serial}":
                bad(10, f"serial {serial}: required documents incomplete (drawing, test report)")
            if s["released_at"] is None or receipt is None or s["released_at"] < receipt["received_at"]:
                bad(10, f"serial {serial}: released before it was received")


# ---------- reading and writing ----------

def _records(frame):
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _plain_dates(rows, columns):
    for row in rows:
        for c in columns:
            v = row.get(c)
            if v is not None and hasattr(v, "to_pydatetime"):
                v = v.to_pydatetime()
            if isinstance(v, datetime) and c in ("effective_from", "effective_to", "posting_date"):
                v = v.date()
            row[c] = v
    return rows


def read_inputs(engine):
    """(bom, si_lines, machines, machine_runs, stock_date) from ss_gold - read only. 18-Dec: the SI lines of every
    finished product of the BOM demo (every family)."""
    have = set(read_frame(engine, "SELECT TABLE_NAME AS t FROM information_schema.TABLES "
                                  "WHERE TABLE_SCHEMA = :db", {"db": GOLD_DB})["t"])
    missing = [t for t in READS if t not in have]
    if missing:
        raise SystemExit(f"The BOM demo tables are missing ({', '.join(missing)}) - run ml/bom_demo.py first.")
    if "sim_machines" not in have:
        raise SystemExit("sim_machines is missing - run the Machine Health step first (ml/run_ml.py --only maintenance).")
    bom = {t: _records(read_frame(engine, f"SELECT * FROM `{t}`")) for t in READS}
    _plain_dates(bom["sim_bom_headers"], ("effective_from", "effective_to"))
    machines = _records(read_frame(engine, "SELECT machine_id, machine_name, machine_type FROM sim_machines"))
    runs = []
    if "sim_production_runs" in have:
        runs = _plain_dates(_records(read_frame(engine, "SELECT run_id, machine_id, run_start, run_end "
                                                         "FROM sim_production_runs")), ("run_start", "run_end"))
    si = _records(read_frame(engine, """
        SELECT DISTINCT p.product_code, sl.document_no, sl.doc_row, sl.posting_date, sl.quantity, sl.warehouse_code
        FROM fact_stock_ledger sl
        JOIN dim_products p ON p.product_id = sl.product_id
        JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
        WHERE m.movement_type = 'Production' AND sl.document_no LIKE :prefix AND sl.quantity > 0
          AND p.product_code IN (SELECT item_code FROM sim_items WHERE item_type = :finished)
          AND sl.report_date <= CURDATE()""",
        {"prefix": RECEIPT_PREFIX + " %", "finished": FINISHED}))
    for line in si:
        line["doc_row"] = int(line["doc_row"])
        line["quantity"] = float(line["quantity"])
    _plain_dates(si, ("posting_date",))
    stock_date = read_frame(engine, "SELECT MAX(report_date) AS d FROM fact_stock_ledger "
                                    "WHERE report_date <= CURDATE()")["d"].iloc[0]
    stock_date = stock_date.date() if hasattr(stock_date, "date") and isinstance(stock_date, datetime) else stock_date
    return bom, si, machines, runs, stock_date


def read_scope(engine):
    """18-Dec, read only: (first_codes, invoiced, invoice_start) - the TP products of the 14-Dec dataset (category
    FIRST_CATEGORY), the real invoiced units of every finished product of the BOM demo per calendar quarter (with
    the quarter's first invoice date; invoices only, positive quantities) and the first invoice date of the data."""
    first = set(read_frame(engine, """
        SELECT p.product_code FROM dim_products p JOIN sim_items i ON i.item_code = p.product_code
        WHERE i.item_type = :finished AND i.family_code = :family AND p.product_category = :category""",
        {"finished": FINISHED, "family": FAMILY, "category": FIRST_CATEGORY})["product_code"])
    invoiced = _records(read_frame(engine, """
        SELECT p.product_code, CONCAT(YEAR(f.invoice_date), '-Q', QUARTER(f.invoice_date)) AS quarter,
               SUM(f.net_quantity) AS units, MIN(f.invoice_date) AS first_invoice
        FROM fact_invoice_lines f JOIN dim_products p ON p.product_id = f.product_id
        WHERE f.document_type = 'INVOICE' AND f.net_quantity > 0
          AND p.product_code IN (SELECT item_code FROM sim_items WHERE item_type = :finished)
        GROUP BY p.product_code, CONCAT(YEAR(f.invoice_date), '-Q', QUARTER(f.invoice_date))""", {"finished": FINISHED}))
    for r in invoiced:
        r["units"] = float(r["units"])
        r["first_invoice"] = _as_day(r["first_invoice"])
    start = _as_day(read_frame(engine, "SELECT MIN(invoice_date) AS d FROM fact_invoice_lines")["d"].iloc[0])
    return first, invoiced, start


def _as_day(value):
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    return value.date() if isinstance(value, datetime) else value


class _Stage:
    """18-Dec: the run writes each chunk into staging tables (<table>_stage) and swaps them in at the end, so a
    failed check leaves the tables as they were. Only this command's own sim_* tables in ss_gold."""

    def __init__(self, engine):
        self.engine = engine
        for table in TABLES:
            check_target(GOLD_DB, table.name)
            check_target(GOLD_DB, self.name(table))
        with engine.begin() as conn:
            check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLES[0].name)
            for table in TABLES:
                run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{self.name(table)}`")
                run_ddl(conn, table.create_sql().replace(f"`{GOLD_DB}`.`{table.name}`",
                                                         f"`{GOLD_DB}`.`{self.name(table)}`", 1))

    @staticmethod
    def name(table):
        return f"{table.name}_stage"

    def write(self, tables):
        with self.engine.begin() as conn:
            for table in TABLES:
                rows = tables.get(table.name)
                if rows:
                    insert_rows(conn, _StageTable(self.name(table), table.column_names), rows, chunk=5000)

    def drop(self):
        with self.engine.begin() as conn:
            for table in TABLES:
                run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{self.name(table)}`")

    def swap(self):
        """RENAME the staging tables over the tables (one statement), drop the old ones; returns the row counts."""
        with self.engine.begin() as conn:
            have = set(conn.execute(text("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = :db"),
                                    {"db": GOLD_DB}).scalars())
            for table in TABLES:
                check_target(GOLD_DB, f"{table.name}_old")
                run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}_old`")
            pairs = []
            for table in TABLES:
                if table.name in have:
                    pairs.append(f"`{GOLD_DB}`.`{table.name}` TO `{GOLD_DB}`.`{table.name}_old`")
                pairs.append(f"`{GOLD_DB}`.`{self.name(table)}` TO `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, "RENAME TABLE " + ", ".join(pairs))
            for table in TABLES:
                run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}_old`")
            return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                    for table in TABLES}


class _StageTable:
    def __init__(self, name, column_names):
        self.name, self.column_names = name, column_names


def write_tables(tables, engine):
    """DROP + CREATE + INSERT of this command's own sim_* tables (TABLES), only inside ss_gold: every table name
    passes db.check_target first and the connection must really be on ss_gold. Nothing else is touched (not the BOM
    demo's or the Machine Health tables, not ml_run_log). Returns {table name: rows in the table}. (18-Dec: run()
    writes chunk by chunk through _Stage instead; this writes a dataset held in memory.)"""
    for table in TABLES:
        check_target(GOLD_DB, table.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLES[0].name)
        for table in TABLES:
            run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, table.create_sql())
            insert_rows(conn, table, tables[table.name])
        return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                for table in TABLES}


def run(dry_run=False, out=print, scope="all", chunk_orders=CHUNK_ORDERS):
    """Read ss_gold, build the dataset chunk by chunk, check each chunk and (unless dry_run) write it into staging
    tables, swapped in when every check holds. Returns the summary lines.
    scope 'all' (18-Dec) = every sold product of the BOM demo; 'family' = the TP products of the 14-Dec dataset with
    real SI receipts; 'pilot' = PILOT_CODES only."""
    started = clock.time()
    engine = gold_engine()
    stage = None
    try:
        bom, si, machines, runs, stock_date = read_inputs(engine)
        first_codes, invoiced, invoice_start = read_scope(engine)
        if scope == "pilot":
            codes = scope_codes(bom, PILOT_CODES)
        elif scope == "family":
            codes = scope_codes(bom, sorted(first_codes))
        else:
            codes = scope_codes(bom)
        si = [line for line in si if line["product_code"] in set(codes)]
        sims = sim_anchors([r for r in invoiced if r["product_code"] in set(codes)],
                           {line["product_code"] for line in si}, invoice_start) if scope == "all" else []
        anchors = plan_anchors(bom, si, sims, codes, first_codes)
        per_family = {}
        for a in anchors:
            f = per_family.setdefault(a["family"], [0, 0, set()])
            f[0 if a["anchor_kind"] == REAL_ANCHOR else 1] += 1
            f[2].add(a["product_code"])
        out(f"Read ss_gold: {len(si):,} real SI receipt lines, {len(sims):,} simulated anchors (sold products without "
            f"a real SI receipt: one per invoiced quarter), stock date {stock_date}, {len(runs)} Machine Health runs")
        for family in FAMILIES:
            if family in per_family:
                real, sim, products = per_family[family]
                out(f"  {family}: {len(products):,} products, {real:,} real + {sim:,} simulated anchors")
        check = Checker(bom, [*si, *sims], machines, runs, codes)
        acc = _Summary(bom)
        stage = None if dry_run else _Stage(engine)
        problems = []
        for label, part in _generate(bom, anchors, runs, stock_date, chunk_orders):
            problems = check.master(part) if label == "master" else check.chunk(part)
            if problems:
                break
            acc.add(part)
            if stage:
                stage.write(part)
            done = re.fullmatch(r"(.+) chunk (\d+) of (\d+)", label)
            if done and done[2] == done[3]:
                out(f"  {done[1]}: {done[3]} chunk(s) built and checked ({clock.time() - started:,.0f} s)")
        if not problems:
            problems = check.finish()
        for line in acc.lines(clock.time() - started):
            out(line)
        if problems:
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The reconciliation found {len(problems)} problem(s) - nothing written.")
        out("Reconciliation: rules 1-10 hold (quantities, material, lots, times, keys, the real SI lines and the "
            "simulated anchors, frozen requirements, serials and as-built, deviations, quality controls and release).")
        if dry_run:
            out("--dry-run: checked, nothing written to MySQL.")
        else:
            counts = stage.swap()
            stage = None
            out(f"Wrote into {GOLD_DB} (SYNTHETIC demonstration data): "
                + ", ".join(f"{k} {v:,}" for k, v in counts.items()))
        out(f"Run time {clock.time() - started:.1f} s")
        return acc.lines(clock.time() - started)
    finally:
        if stage:
            stage.drop()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Make the SYNTHETIC production records (sim_* tables in ss_gold).")
    parser.add_argument("--dry-run", action="store_true", help="build and check, write nothing into MySQL")
    parser.add_argument("--scope", choices=SCOPES, default="all",
                        help="all: every sold product of the BOM demo (default, 18-Dec); family: the trochoid pumps "
                             "of the 14-Dec dataset; pilot: only FG00849 and FG01241")
    args = parser.parse_args()
    run(dry_run=args.dry_run, scope=args.scope)


if __name__ == "__main__":
    main()
