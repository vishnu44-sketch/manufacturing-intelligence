"""Production digital thread, stage 2 (14-Dec): the SYNTHETIC production records of ml/production_demo.py.

- the generated data meets the six reconciliation rules of docs_design/production_thread_data_model.md (section 5),
  and each rule's check finds a deliberately broken row
- the same rows on every run (fixed seed)
- anchored on the real SI receipt lines: one finished-product order per line, its quantity and date exactly, the
  feeding subassembly and machined-component orders, the BOM revision of the order date
- lots first in first out, costs at the standard and the lot prices, the work centre rates of the Cost Estimator,
  CNC turning only on MC01 / MC02, never two orders at once
- only its own sim_* tables inside ss_gold; --dry-run writes nothing; a failed check writes nothing
- 15-Dec: frozen order requirements (a later or proposed BOM revision never changes them), serials and as-built of
  the finished pumps, deviations, labelled inspection limits, calibrated instruments, the release gate (rules 7 - 10)
- 18-Dec: every family (each with its route, its turning cell and the checks it has), simulated anchors for sold
  products without a real SI receipt, the 14-Dec rows unchanged when the other families are added, the same checks
  chunk by chunk (Checker), staging tables swapped in only after every check held

A small fake warehouse: the BOM demo built from a made-up item master (ml/bom_demo.build) and made-up SI lines.
No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_production_demo.py
"""
import copy
import datetime
import math
import re

import pytest

from ml import bom_demo, db, production_demo as demo

D = datetime.date
DT = datetime.datetime
STOCK_DATE = D(2026, 10, 31)


def _products():
    """A small item master: the two TP pilot pumps, the raw materials and consumables their BOMs pick from."""
    rows = []

    def add(product_id, code, description, group, category=None, amount=400.0, lead=15):
        rows.append({"product_id": product_id, "product_code": code, "product_description": description,
                     "item_group": group, "product_category": category, "amount": amount, "lead_time_days": lead,
                     "minimum_inventory_qty": 20.0, "ledger_unit_cost": 77.0})

    add(1000, "FG01241", "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)", "Finished goods", "Trochoid pumps", 4000.0)
    add(1001, "FG00849", "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)", "Finished goods", "Trochoid pumps", 20000.0)
    raw = ["Rotor FC200 type 1", "Shaft FC200 type 2", "Cover plate SUS304 type 3", "Rotor ADC12 type 4",
           "Rotor ADC12 type 5", "Casing FC200 type 6", "Cover plate ADC12 type 7", "Rotor SPCC type 8",
           "Cover plate SUS304 type 9", "Casing ADC12 type 10", "Casing FC200 type 11", "Rotor ADC12 type 12",
           "Seal kit SUS304 type 13", "Shaft FC200 type 14", "Seal kit SUS304 type 15"]
    for n, description in enumerate(raw, start=1):
        add(n, f"RM{n:04d}", description, "Raw material", amount=400.0 + 10 * n)
    for n, description in enumerate(["Packing tape 1", "Grease 2", "Packing tape 3", "Grease 4"], start=1):
        add(500 + n, f"CO{n:05d}", description, "Consumables", amount=90.0)
    return rows


def _bom():
    tables = bom_demo.build(_products(), {"FG01241": 20.0, "FG00849": 60.0}, STOCK_DATE, ("FG01241", "FG00849"))
    return {name: tables[name] for name in demo.READS}


# made-up SI lines: different sizes, a Saturday, two lines of one document on one day, close-together orders
SI_LINES = [
    {"product_code": "FG00849", "document_no": "SI 7", "doc_row": 10, "posting_date": D(2024, 4, 8), "quantity": 30.0, "warehouse_code": "03"},
    {"product_code": "FG01241", "document_no": "SI 13", "doc_row": 14, "posting_date": D(2024, 4, 15), "quantity": 12.0, "warehouse_code": "03"},
    {"product_code": "FG00849", "document_no": "SI 39", "doc_row": 5, "posting_date": D(2024, 5, 15), "quantity": 18.0, "warehouse_code": "03"},
    {"product_code": "FG01241", "document_no": "SI 243", "doc_row": 14, "posting_date": D(2025, 1, 13), "quantity": 9.0, "warehouse_code": "03"},
    {"product_code": "FG00849", "document_no": "SI 243", "doc_row": 12, "posting_date": D(2025, 1, 13), "quantity": 25.0, "warehouse_code": "03"},
    {"product_code": "FG00849", "document_no": "SI 251", "doc_row": 3, "posting_date": D(2025, 1, 18), "quantity": 22.0, "warehouse_code": "03"},
    {"product_code": "FG01241", "document_no": "SI 775", "doc_row": 3, "posting_date": D(2026, 9, 26), "quantity": 15.0, "warehouse_code": "03"},
    {"product_code": "FG00849", "document_no": "SI 778", "doc_row": 6, "posting_date": D(2026, 10, 2), "quantity": 20.0, "warehouse_code": "03"},
]
MACHINES = [{"machine_id": m, "machine_name": m, "machine_type": "CNC lathe"} for m in ("MC01", "MC02", "MC03", "MC04")]
RUNS = [{"run_id": "R0001", "machine_id": "MC01", "run_start": DT(2024, 4, 1, 6), "run_end": DT(2024, 4, 1, 14)},
        {"run_id": "R0002", "machine_id": "MC02", "run_start": DT(2025, 1, 8, 14), "run_end": DT(2025, 1, 8, 22)}]


def _build(lines=SI_LINES, stock_date=STOCK_DATE, runs=RUNS):
    tables = demo.build(_bom(), lines, runs, stock_date, MACHINES)
    summary = tables.pop("_summary")
    return tables, summary


@pytest.fixture(scope="module")
def dataset():
    return _build()[0]


@pytest.fixture(scope="module")
def bom():
    return _bom()


def _check(tables, bom, lines=SI_LINES, runs=RUNS):
    return demo.verify(tables, bom, lines, MACHINES, runs)


def _by(rows, key):
    return {row[key]: row for row in rows}


# ---------- the six rules ----------

def test_every_reconciliation_rule_holds_on_the_generated_data(dataset, bom):
    assert _check(dataset, bom) == []
    assert set(dataset) == {t.name for t in demo.TABLES}
    for table in demo.TABLES:
        assert dataset[table.name], table.name
        assert all(row["synthetic"] == "Y" and row["source"] for row in dataset[table.name])
        assert all(set(row) == set(table.column_names) for row in dataset[table.name])


def _broken(dataset, change):
    copied = copy.deepcopy(dataset)
    change(copied)
    return copied


def _log(t, order_no, op_no):
    return next(log for log in t["sim_operation_logs"] if log["order_no"] == order_no and log["op_no"] == op_no)


def _cnc_logs(t):
    return [log for log in t["sim_operation_logs"] if log["machine_id"]]


def break_unmarked(t):
    t["sim_material_issues"][0]["synthetic"] = "N"


def break_scrap(t):                       # rule 1: an operation scraps one more than it says
    _log(t, "PO-TP-0001-RT", 20)["scrap_qty"] += 1


def break_receipt(t):                     # rule 1: received + scrap != started
    _by(t["sim_production_orders"], "order_no")["PO-TP-0002-SA"]["started_qty"] += 1


def break_issue(t):                       # rule 2: one more bearing issued than the units built
    issue = next(i for i in t["sim_material_issues"]
                 if i["order_no"] == "PO-TP-0001-SA" and i["item_code"].startswith("PP-BRG") and i["reason"] == "Normal")
    issue["qty"] += 1
    issue["cost_inr"] = round(issue["qty"] * issue["unit_cost_inr"], 2)


def break_wrong_item(t):                  # rule 2: an item that is not the line's component nor its substitute
    next(i for i in t["sim_material_issues"] if i["order_no"] == "PO-TP-0001" and i["bom_line_no"] == 20)[
        "item_code"] = "PP-CPL-L"


def break_lot_time(t):                    # rule 3: issued before the lot was received
    lots = _by(t["sim_material_lots"], "lot_no")
    issue = next(i for i in t["sim_material_issues"] if i["lot_no"].startswith("LOT-RM"))
    issue["issued_at"] = lots[issue["lot_no"]]["received_at"] - datetime.timedelta(hours=1)


def break_lot_qty(t):                     # rule 3: more issued from a lot than it received
    lot = next(lot for lot in t["sim_material_lots"] if lot["lot_kind"] == "Supplier delivery")
    lot["received_qty"] = 0.5


def break_overlap(t):                     # rule 4: two orders on one lathe at the same time
    a, b = _cnc_logs(t)[:2]
    b["machine_id"], b["work_centre_code"] = a["machine_id"], a["work_centre_code"]
    b["setup_start"], b["setup_end"], b["run_start"], b["run_end"] = (a["setup_start"], a["setup_end"],
                                                                      a["run_start"], a["run_end"])


def break_op_order(t):                    # rule 4: op 20 before op 10
    log = _log(t, "PO-TP-0002", 20)
    log["setup_start"] = _log(t, "PO-TP-0002", 10)["setup_start"] - datetime.timedelta(hours=2)


def break_revision(t):                    # rule 5: a BOM revision not effective on the order date
    _by(t["sim_production_orders"], "order_no")["PO-TP-0001"]["bom_id"] = "MBOM-FG00849-B"


def break_key(t):                         # rule 5: a lot that does not exist
    t["sim_material_issues"][3]["lot_no"] = "LOT-NOPE-001"


def break_si_date(t):                     # rule 6: received a day after the real SI date
    receipt = _by(t["sim_production_receipts"], "order_no")["PO-TP-0003"]
    receipt["received_at"] += datetime.timedelta(days=1)


def break_si_qty(t):                      # rule 6: one more unit than the real SI line
    order = _by(t["sim_production_orders"], "order_no")["PO-TP-0004"]
    order["planned_qty"] += 1


def break_si_missing(t):                  # rule 6: an SI line without an order
    t["sim_production_orders"] = [o for o in t["sim_production_orders"] if o["top_order_no"] != "PO-TP-0008"]


@pytest.mark.parametrize("change, rule, words", [
    (break_unmarked, 0, "not marked synthetic"),
    (break_scrap, 1, "input != good + scrap"),
    (break_receipt, 1, "!= started"),
    (break_issue, 2, "issued"),
    (break_wrong_item, 2, "nor its substitute"),
    (break_lot_time, 3, "before lot"),
    (break_lot_qty, 3, "> received"),
    (break_overlap, 4, "overlap"),
    (break_op_order, 4, "starts before"),
    (break_revision, 5, "not the MBOM revision effective"),
    (break_key, 5, "LOT-NOPE-001"),
    (break_si_date, 6, "date"),
    (break_si_qty, 6, "quantity"),
    (break_si_missing, 6, "without an order"),
])
def test_each_check_finds_a_broken_row(dataset, bom, change, rule, words):
    problems = _check(_broken(dataset, change), bom)
    mine = [p for p in problems if p.startswith(f"rule {rule}:")]
    assert mine, problems[:5]
    assert any(words in p for p in mine), mine[:5]


def test_a_cnc_operation_inside_a_machine_health_run_is_found(dataset, bom):
    log = _cnc_logs(dataset)[0]
    run = {"run_id": "R9999", "machine_id": log["machine_id"], "run_start": log["run_start"],
           "run_end": log["run_end"] + datetime.timedelta(minutes=5)}
    problems = _check(dataset, bom, runs=[*RUNS, run])
    assert any(p.startswith("rule 4:") and "R9999" in p for p in problems)
    # and the generator keeps clear of it when it knows the run
    tables, _ = _build(runs=[*RUNS, run])
    assert _check(tables, bom, runs=[*RUNS, run]) == []


# ---------- the same rows on every run ----------

def test_the_same_rows_on_every_run(dataset):
    again, _ = _build()
    assert again == dataset
    assert demo.build(_bom(), list(reversed(SI_LINES)), RUNS, STOCK_DATE, MACHINES)["sim_production_orders"] == \
        dataset["sim_production_orders"]               # the order of the input lines does not matter


# ---------- anchored on the real SI lines ----------

def test_one_finished_product_order_per_si_line_with_its_quantity_and_date(dataset):
    orders = _by(dataset["sim_production_orders"], "order_no")
    receipts = _by(dataset["sim_production_receipts"], "order_no")
    finished = sorted(o for o in orders if orders[o]["order_level"] == demo.FINISHED)
    assert finished == [f"PO-TP-{n:04d}" for n in range(1, len(SI_LINES) + 1)]
    expected = sorted(SI_LINES, key=lambda line: (line["posting_date"], int(line["document_no"][3:]), line["doc_row"]))
    for n, line in enumerate(expected, start=1):
        o, r = orders[f"PO-TP-{n:04d}"], receipts[f"PO-TP-{n:04d}"]
        assert (o["item_code"], o["planned_qty"], o["good_qty"]) == (line["product_code"], line["quantity"], line["quantity"])
        assert (o["source_document_no"], o["source_doc_row"]) == (line["document_no"], line["doc_row"])
        assert r["received_at"].date() == line["posting_date"] == o["order_date"]
        assert (r["receipt_doc_no"], r["receipt_doc_row"], r["qty_received"]) == (line["document_no"], line["doc_row"], line["quantity"])
        assert r["finished_lot_no"] == f"FL-TP-{n:04d}" and line["document_no"] in o["source"]
    # same day, same document: in row order (SI 243 row 12 before row 14)
    assert orders["PO-TP-0004"]["source_doc_row"] == 12 and orders["PO-TP-0005"]["source_doc_row"] == 14


def test_the_tree_of_feeding_orders(dataset, bom):
    orders = _by(dataset["sim_production_orders"], "order_no")
    items = _by(bom["sim_items"], "item_code")
    tree = sorted(o for o in orders if orders[o]["top_order_no"] == "PO-TP-0001")
    assert tree == ["PO-TP-0001", "PO-TP-0001-CS", "PO-TP-0001-CV", "PO-TP-0001-RT", "PO-TP-0001-SA", "PO-TP-0001-SH"]
    sa = orders["PO-TP-0001-SA"]
    assert (sa["order_level"], sa["parent_order_no"], sa["item_code"]) == (demo.SUBASSEMBLY, "PO-TP-0001", "SA-TPH-123L")
    assert sa["planned_qty"] == orders["PO-TP-0001"]["started_qty"]       # a unit for every pump started
    for tag, role in (("CS", "Casing"), ("RT", "Rotor set"), ("SH", "Shaft"), ("CV", "Cover plate")):
        mc = orders[f"PO-TP-0001-{tag}"]
        assert mc["parent_order_no"] == "PO-TP-0001-SA" and mc["order_level"] == demo.MACHINED
        assert items[mc["item_code"]]["role"] == role
        assert mc["planned_qty"] == sa["started_qty"]                     # the first order has no stock to use
        assert mc["good_qty"] >= mc["planned_qty"]
        assert mc["order_date"] == D(2024, 4, 8)                          # the date of its finished-product order
    # every order: received before its parent issues it
    receipts = _by(dataset["sim_production_receipts"], "order_no")
    for o in orders.values():
        if o["parent_order_no"]:
            assert receipts[o["order_no"]]["received_at"] <= orders[o["parent_order_no"]]["actual_start"]


def test_the_bom_revision_effective_on_the_order_date(bom):
    """A pump received after revision B is effective (Jan 2027) is built to revision B; its pump head (one
    revision) stays on A."""
    line = {"product_code": "FG00849", "document_no": "SI 901", "doc_row": 1, "posting_date": D(2027, 1, 20),
            "quantity": 8.0, "warehouse_code": "03"}
    tables, _ = _build([*SI_LINES, line], stock_date=D(2027, 1, 31))
    assert _check(tables, bom, [*SI_LINES, line]) == []
    orders = _by(tables["sim_production_orders"], "order_no")
    assert orders["PO-TP-0009"]["bom_id"] == "MBOM-FG00849-B" and orders["PO-TP-0009-SA"]["bom_id"] == "MBOM-SA-TPH-123L-A"
    assert orders["PO-TP-0008"]["bom_id"] == "MBOM-FG00849-A"
    # revision B has two mounting fastener kits: twice the kits for the pumps that reached op 10
    kits = sum(i["qty"] for i in tables["sim_material_issues"] if i["order_no"] == "PO-TP-0009"
               and i["item_code"] == "PP-FKM-L" and i["reason"] in ("Normal", "Replacement for scrap"))
    assert kits == 2 * orders["PO-TP-0009"]["started_qty"]


# ---------- lots, costs, machines, quality ----------

def test_supplier_lots_first_in_first_out(dataset, bom):
    lots = _by(dataset["sim_material_lots"], "lot_no")
    planning = _by(bom["sim_item_planning"], "item_code")
    by_item = {}
    for issue in sorted(dataset["sim_material_issues"], key=lambda i: (i["issued_at"], i["issue_id"])):
        if issue["lot_no"].startswith("LOT-"):
            by_item.setdefault(issue["item_code"], []).append(issue)
    for item, issues in by_item.items():
        used, order = {}, sorted((lot for lot in lots.values() if lot["item_code"] == item), key=lambda lot: lot["received_at"])
        assert [lot["lot_no"] for lot in order] == [f"LOT-{item}-{n:03d}" for n in range(1, len(order) + 1)]
        for issue in issues:
            k = next(i for i, lot in enumerate(order) if lot["lot_no"] == issue["lot_no"])
            assert all(used.get(lot["lot_no"], 0) >= lot["received_qty"] - 1e-3 for lot in order[:k]), item
            used[issue["lot_no"]] = used.get(issue["lot_no"], 0) + issue["qty"]
        for lot in order:
            assert lot["supplier_id"] == planning[item]["supplier_id"]
            assert lot["received_qty"] >= planning[item]["min_order_qty"]
            assert re.fullmatch(r"LOT-[A-Z0-9-]+-\d{3}", lot["lot_no"])
            assert (lot["certificate_doc"] == f"MTC-{lot['lot_no']}") == (item.startswith("RM"))
    made = [lot for lot in lots.values() if lot["lot_kind"] == "Production receipt"]
    assert made and all(lot["lot_no"].startswith("FL-TP-") and lot["source_order_no"] for lot in made)


def test_costs_at_standard_and_lot_prices_and_the_cost_estimator_rates(dataset, bom):
    from portal import cost_demo
    estimator = {op[1]: op[5] for _, _, ops in cost_demo.ROUTES.values() for op in ops}
    centres = _by(dataset["sim_work_centres"], "work_centre_code")
    assert centres["SAW-01"]["hourly_rate_inr"] == estimator["Bar sawing"]
    assert centres["CNC-MC01"]["hourly_rate_inr"] == centres["CNC-MC02"]["hourly_rate_inr"] == estimator["CNC turning"]
    assert {c["machine_id"] for c in centres.values() if c["kind"] == "machine"} == {"MC01", "MC02"}
    for log in dataset["sim_operation_logs"]:
        rate = centres[log["work_centre_code"]]["hourly_rate_inr"]
        assert log["actual_cost_inr"] == pytest.approx(
            (log["actual_setup_min"] + log["actual_run_min"] + log["downtime_min"]) * rate / 60, abs=0.01)
        assert log["planned_cost_inr"] == pytest.approx((log["planned_setup_min"] + log["planned_run_min"]) * rate / 60, abs=0.01)
        assert (log["machine_id"] is not None) == (log["op_no"] == 20 and log["order_no"][-3:] in ("-CS", "-RT", "-SH", "-CV"))
    lots = _by(dataset["sim_material_lots"], "lot_no")
    for issue in dataset["sim_material_issues"]:
        assert issue["unit_cost_inr"] == lots[issue["lot_no"]]["unit_price_inr"]
    orders = _by(dataset["sim_production_orders"], "order_no")
    for o in orders.values():
        logs = [log for log in dataset["sim_operation_logs"] if log["order_no"] == o["order_no"]]
        assert o["actual_operation_cost_inr"] == pytest.approx(sum(log["actual_cost_inr"] for log in logs), abs=0.05)
    # a made lot's price = its order's material cost per good unit
    for lot in lots.values():
        if lot["lot_kind"] == "Production receipt":
            o = orders[lot["source_order_no"]]
            assert lot["unit_price_inr"] == pytest.approx(o["actual_material_cost_inr"] / o["good_qty"], abs=0.01)


def test_inspection_failures_are_non_conformances(dataset):
    ncs = _by(dataset["sim_nonconformances"], "nc_no")
    results = dataset["sim_inspection_results"]
    assert {nc["disposition"] for nc in ncs.values()} <= {"Scrap", "Rework", "Use as is"}
    for r in results:
        assert (r["result"] == "Fail") == (r["nc_no"] is not None)
    # a reworked unit is tested again and passes
    for r in results:
        if r["result"] == "Fail" and ncs[r["nc_no"]]["disposition"] == "Rework":
            again = [x for x in results if (x["order_no"], x["plan_id"], x["sample_no"]) == (r["order_no"], r["plan_id"], r["sample_no"])
                     and x["attempt"] == 2]
            assert len(again) == 1 and again[0]["result"] == "Pass"
    # a seal leak replaces the seal: one seal per unit reworked, on the NC
    for nc in ncs.values():
        if nc["defect_code"] == "LKT-01":
            seals = [i for i in dataset["sim_material_issues"] if i["nc_no"] == nc["nc_no"]]
            assert sum(i["qty"] for i in seals) == nc["qty_affected"] and all(i["reason"] == "Rework replacement" for i in seals)
    # open NCs only in the last weeks before the stock date
    assert all(STOCK_DATE - nc["detected_at"].date() <= datetime.timedelta(days=demo.OPEN_NC_DAYS)
               for nc in ncs.values() if nc["status"] == "Open")


def test_key_formats_the_registry_relies_on(dataset):
    assert all(re.fullmatch(r"PO-TP-\d{4}(-(SA|CS|RT|SH|CV))?", o["order_no"]) for o in dataset["sim_production_orders"])
    assert all(r["finished_lot_no"] == "FL-" + r["order_no"][3:] for r in dataset["sim_production_receipts"])
    assert all(re.fullmatch(r"RT-.+-A", r["routing_id"]) for r in dataset["sim_routings"])
    for op in dataset["sim_routing_operations"]:
        assert op["work_instruction_doc"] == f"WI-{op['routing_id'][3:]}-{op['op_no']:03d}"
    assert all(re.fullmatch(r"NC-\d{5}", nc["nc_no"]) for nc in dataset["sim_nonconformances"])
    assert all(re.fullmatch(r"MI-\d{6}", i["issue_id"]) for i in dataset["sim_material_issues"])


def test_table_definitions_for_the_documentation():
    definitions = demo.table_definitions()
    assert [d["name"] for d in definitions] == [t.name for t in demo.TABLES]
    for d in definitions:
        names = [c[0] for c in d["columns"]]
        assert d["event_time"] in names and "synthetic" in names and "source" in names
        assert d["comment"].startswith("SYNTHETIC") and all(c[2] for c in d["columns"])


def test_the_indexes_of_the_app_reads_are_in_the_table_definitions():
    """18-Dec (speed): the composite / covering indexes the app's page reads use (production.py, thread_metrics.py)
    are declared with the tables, so every run (DROP + CREATE) makes them again."""
    table = {t.name: t for t in demo.TABLES}
    defs = {name: dict(t.index_defs()) for name, t in table.items()}
    cover = defs["sim_material_issues"]["ix_sim_material_issues_lot_no_cover"]
    assert cover[:2] == ["lot_no", "order_no"] and {"reason", "cost_inr", "item_code", "qty", "issued_at"} <= set(cover)
    cover = defs["sim_operation_logs"]["ix_sim_operation_logs_order_no_cover"]
    assert cover[:2] == ["order_no", "op_no"] and {"work_centre_code", "input_qty", "good_qty", "scrap_qty",
                                                   "rework_qty", "downtime_min"} <= set(cover)
    assert defs["sim_inspection_results"]["ix_sim_inspection_results_order_no_attempt_result"] == \
        ["order_no", "attempt", "result"]
    assert defs["sim_as_built_lines"]["ix_sim_as_built_lines_deviation_no"] == ["deviation_no"]
    for name, t in table.items():
        names = [n for n, _ in t.index_defs()]
        assert len(names) == len(set(names)) and all(len(n) <= 64 for n in names), name      # MySQL's limit
        for _n, columns in t.index_defs():
            assert set(columns) <= set(t.column_names), (name, columns)
    sql = table["sim_inspection_results"].create_sql()
    assert "KEY `ix_sim_inspection_results_order_no_attempt_result` (`order_no`, `attempt`, `result`)" in sql
    assert "KEY `ix_sim_inspection_results_order_no` (`order_no`)" in sql          # the single ones stay
    assert "KEY `ix_sim_material_issues_lot_no_cover` (`lot_no`, `order_no`, " in table["sim_material_issues"].create_sql()


# ---------- writing ----------

class _Conn:
    def __init__(self, database):
        self.database, self.statements = database, []

    def execute(self, statement):
        self.statements.append(str(statement))
        return type("R", (), {"scalar": lambda s: self.database if "DATABASE()" in str(statement) else 1})()

    def exec_driver_sql(self, statement, data):
        self.statements.append(statement)

    @property
    def connection(self):
        conn = self
        return type("Raw", (), {"cursor": lambda s: type("C", (), {
            "execute": lambda c, sql: conn.statements.append(sql), "close": lambda c: None})()})()


class _Engine:
    def __init__(self, database="ss_gold"):
        self.conn = _Conn(database)
        self.disposed = False

    def begin(self):
        engine = self
        return type("Tx", (), {"__enter__": lambda s: engine.conn, "__exit__": lambda s, *a: False})()

    def dispose(self):
        self.disposed = True


def test_only_its_own_sim_tables_inside_ss_gold(dataset):
    names = [t.name for t in demo.TABLES]
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == len(names) == 17
    from ml import maintenance
    assert not set(names) & ({t.name for t in bom_demo.TABLES} | {t.name for t in maintenance.TABLES})
    engine = _Engine()
    counts = demo.write_tables(dataset, engine)
    assert set(counts) == set(names)
    changed = [s for s in engine.conn.statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT"))]
    targets = [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO) `ss_gold`\.`(\w+)`", s) for s in changed]
    assert all(targets) and {t.group(1) for t in targets} == set(names)
    with pytest.raises(db.WriteRefused):
        demo.write_tables(dataset, _Engine("mi_app"))


def test_dry_run_writes_nothing_and_a_failed_check_stops_the_run(monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(demo, "gold_engine", lambda: engine)
    monkeypatch.setattr(demo, "read_inputs", lambda e: (_bom(), SI_LINES, MACHINES, RUNS, STOCK_DATE))
    monkeypatch.setattr(demo, "read_scope", lambda e: ({"FG00849", "FG01241"}, [], D(2024, 4, 1)))
    monkeypatch.setattr(demo, "_Stage", lambda *a: pytest.fail("a dry run must not write"))
    said = []
    demo.run(dry_run=True, out=said.append)
    text = "\n".join(said)
    assert "rules 1-10 hold" in text and "nothing written" in text and engine.disposed
    assert "Finished product orders: 8" in text and "Machined component orders: 32" in text
    monkeypatch.setattr(demo.Checker, "finish", lambda self: ["rule 3: lot X: issued 2 > received 1"])
    stages = []

    class Stage:                      # the staging tables: written chunk by chunk, dropped (never swapped in)
        def __init__(self, engine):
            stages.append(self)
            self.dropped = self.swapped = False
            self.parts = 0

        def write(self, part):
            self.parts += 1

        def swap(self):
            self.swapped = True

        def drop(self):
            self.dropped = True

    monkeypatch.setattr(demo, "_Stage", Stage)
    said.clear()
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    assert any("rule 3" in line for line in said)
    assert stages and stages[0].parts >= 2 and stages[0].dropped and not stages[0].swapped


# ---------- 14-Dec: every trochoid pump with real receipts, the medium frame ----------

def test_a_medium_frame_takes_the_middle_of_the_large_and_small_values():
    assert demo._by_size((4.0, 2.0), "L") == 4.0 and demo._by_size((4.0, 2.0), "S") == 2.0
    assert demo._by_size((4.0, 2.0), "M") == 3.0
    for role, chars in demo.INSPECTION.items():
        for op_no, name, unit, limits, sample, codes in chars:
            assert set(limits) == {"L", "M", "S"}, (role, name)
            for k in (0, 1):
                low, high = sorted((limits["L"][k], limits["S"][k]))
                assert low <= limits["M"][k] <= high, (role, name)
            assert limits["M"][0] <= limits["M"][1], (role, name)


def _family_bom():
    """The two pilot pumps + a medium-frame trochoid pump (1.5 kW) in the BOM demo."""
    products = _products() + [{"product_id": 1002, "product_code": "FG00210", "item_group": "Finished goods",
                               "product_description": "Trochoid pump VT-210-2C 1.5kW (415V 50Hz)",
                               "product_category": "Trochoid pumps", "amount": 9000.0, "lead_time_days": 15,
                               "minimum_inventory_qty": 20.0, "ledger_unit_cost": 77.0}]
    tables = bom_demo.build(products, {"FG01241": 20.0, "FG00849": 60.0, "FG00210": 30.0}, STOCK_DATE,
                            ("FG01241", "FG00849", "FG00210"))
    return {name: tables[name] for name in demo.READS}


def test_the_scope_is_every_family_product_of_the_bom_demo_with_receipts():
    bom = _family_bom()
    assert demo.scope_codes(bom) == ("FG00210", "FG00849", "FG01241")
    assert demo.scope_codes(bom, demo.PILOT_CODES) == demo.PILOT_CODES
    medium = {"product_code": "FG00210", "document_no": "SI 300", "doc_row": 2, "posting_date": D(2025, 3, 3),
              "quantity": 14.0, "warehouse_code": "03"}
    other = {"product_code": "FG09999", "document_no": "SI 301", "doc_row": 1, "posting_date": D(2025, 3, 4),
             "quantity": 5.0, "warehouse_code": "03"}         # not a product of the BOM demo: left out
    lines = [*SI_LINES, medium, other]
    tables = demo.build(bom, lines, RUNS, STOCK_DATE, MACHINES)
    summary = tables.pop("_summary")
    assert demo.verify(tables, bom, lines, MACHINES, RUNS) == []
    finished = [o for o in tables["sim_production_orders"] if o["order_level"] == demo.FINISHED]
    assert len(finished) == len(SI_LINES) + 1 and {o["item_code"] for o in finished} == {"FG00210", "FG00849", "FG01241"}
    assert not any(o["item_code"] == "FG09999" for o in tables["sim_production_orders"])
    # the medium pump has its own route with medium times and limits
    route = next(r for r in tables["sim_routings"] if r["item_code"] == "FG00210")
    assert "size M" in route["description"]
    ops = {o["op_no"]: o for o in tables["sim_routing_operations"] if o["routing_id"] == route["routing_id"]}
    assert ops[10]["run_min_per_unit"] == demo._by_size(demo.FG_OPS[0][5], "M") == 17.0
    flow = next(p for p in tables["sim_inspection_plans"]
                if p["item_code"] == "FG00210" and p["characteristic"] == "Flow at rated speed")
    assert (flow["lower_limit"], flow["upper_limit"]) == (62.7, 72.6)
    assert sorted(line.split(":")[0] for line in summary if line.startswith("FG")) == ["FG00210", "FG00849", "FG01241"]
    # the pilot alone: only its two pumps, and the check of the pilot scope holds
    pilot = demo.build(bom, lines, RUNS, STOCK_DATE, MACHINES, demo.PILOT_CODES)
    pilot.pop("_summary")
    assert {o["item_code"] for o in pilot["sim_production_orders"] if o["order_level"] == demo.FINISHED} == \
        set(demo.PILOT_CODES)
    assert demo.verify(pilot, bom, lines, MACHINES, RUNS, demo.PILOT_CODES) == []
    # an order of a product outside the checked scope is found (rule 6)
    assert any(p.startswith("rule 6") for p in demo.verify(tables, bom, lines, MACHINES, RUNS, demo.PILOT_CODES))


# ---------- 15-Dec: frozen requirements, serials, as-built, deviations, quality controls, release gate ----------

def _released(t):
    return next(s for s in t["sim_serials"] if s["status"] == "Released")


def break_requirement_qty(t):              # rule 7: a requirement that is not planned x gross
    t["sim_order_requirements"][0]["required_qty"] += 1


def break_requirement_missing(t):          # rule 7: an order without one of its BOM lines
    t["sim_order_requirements"].pop(0)


def break_issue_line(t):                   # rule 7: an issue on a line the order does not require
    next(i for i in t["sim_material_issues"] if i["order_no"] == "PO-TP-0002")["bom_line_no"] = 990


def break_as_built_qty(t):                 # rule 8: a pump that used more than was issued
    next(a for a in t["sim_as_built_lines"] if a["role"] == "Coupling")["qty"] += 1


def break_motor_twice(t):                  # rule 8: one motor in two pumps
    motors = [a for a in t["sim_as_built_lines"] if a["role"] == "Motor"]
    motors[1]["component_serial"] = motors[0]["component_serial"]


def break_no_pump_head(t):                 # rule 8: a released pump without its pump head
    serial = _released(t)["serial_no"]
    t["sim_as_built_lines"] = [a for a in t["sim_as_built_lines"]
                               if not (a["serial_no"] == serial and a["role"] == "Pump head")]


def break_substitute_deviation(t):         # rule 9: a substitute issued without a deviation
    next(i for i in t["sim_material_issues"] if i["substitute_used"] == "Y")["deviation_no"] = None


def break_concession(t):                   # rule 9: a 'Use as is' NC without its concession
    t["sim_deviations"] = [d for d in t["sim_deviations"] if d["kind"] != "Concession"]


def break_insulation(t):                   # rule 10: a released pump whose (last) insulation check failed
    serial = _released(t)["serial_no"]
    result = max((r for r in t["sim_inspection_results"] if r["serial_no"] == serial
                  and r["plan_id"].startswith("IP-FG") and r["plan_id"].endswith("-020-5")), key=lambda r: r["attempt"])
    result["result"], result["measured_value"] = "Fail", 0.4


def break_open_nc(t):                      # rule 10: a released pump while an NC of its order is open
    with_nc = {nc["order_no"] for nc in t["sim_nonconformances"]}
    order_no = next(s["order_no"] for s in t["sim_serials"] if s["status"] == "Released" and s["order_no"] in with_nc)
    nc = next(nc for nc in t["sim_nonconformances"] if nc["order_no"] == order_no)
    nc["status"], nc["closed_at"] = "Open", None


def break_calibration(t):                  # rule 10: an instrument used after its calibration ran out
    t["sim_instrument_calibrations"] = [c for c in t["sim_instrument_calibrations"]
                                        if not (c["instrument_id"] == "MEG-01" and c["calibration_id"] != "CAL-MEG-01-01")]


def break_instrument_kind(t):              # rule 10: a flow measured with a micrometer
    next(r for r in t["sim_inspection_results"] if r["plan_id"].endswith("-020-1"))["instrument_id"] = "MIC-01"


def break_limit_label(t):                  # rule 10: a limit presented as approved
    t["sim_inspection_plans"][0]["approval_status"] = "Approved"


@pytest.mark.parametrize("change, rule, words", [
    (break_requirement_qty, 7, "required_qty"),
    (break_requirement_missing, 7, "requirement lines"),
    (break_issue_line, 7, "not a requirement line"),
    (break_as_built_qty, 8, "as-built + assembly losses"),
    (break_motor_twice, 8, "used twice"),
    (break_no_pump_head, 8, "subassemblies"),
    (break_substitute_deviation, 9, "without an approved deviation"),
    (break_concession, 9, "needs one concession"),
    (break_insulation, 10, "released without a final Pass"),
    (break_open_nc, 10, "is open"),
    (break_calibration, 10, "no valid calibration"),
    (break_instrument_kind, 10, "is not a Flow meter"),
    (break_limit_label, 10, "not labelled"),
])
def test_each_new_check_finds_a_broken_row(dataset, bom, change, rule, words):
    problems = _check(_broken(dataset, change), bom)
    mine = [p for p in problems if p.startswith(f"rule {rule}:")]
    assert mine, problems[:5]
    assert any(words in p for p in mine), mine[:5]


def test_requirements_are_the_bom_lines_frozen_at_release(dataset, bom):
    orders = _by(dataset["sim_production_orders"], "order_no")
    lines = {}
    for line in bom["sim_mbom_lines"]:
        lines.setdefault(line["bom_id"], {})[line["line_no"]] = line
    reqs = {}
    for r in dataset["sim_order_requirements"]:
        reqs.setdefault(r["order_no"], {})[r["line_no"]] = r
    assert set(reqs) == set(orders)
    for no, o in orders.items():
        assert set(reqs[no]) == set(lines[o["bom_id"]])
        for line_no, r in reqs[no].items():
            line = lines[o["bom_id"]][line_no]
            assert (r["component_item_code"], r["qty_per"], r["gross_qty_per"]) == \
                (line["component_item_code"], float(line["qty_per"]), float(line["gross_qty_per"]))
            assert r["frozen_at"] == o["released_at"] and r["planned_qty"] == o["planned_qty"]
            if o["order_level"] == demo.MACHINED:          # the raw kit: whole pieces, what the order started
                assert r["required_qty"] == math.ceil(o["planned_qty"] * r["gross_qty_per"] - 1e-9) <= o["started_qty"]
            else:
                assert r["required_qty"] == pytest.approx(o["planned_qty"] * r["gross_qty_per"], abs=1e-4)
    # issued versus required is summed from the issues, never stored
    assert not {"issued_qty", "variance"} & set(demo.REQUIREMENTS_TABLE.column_names)
    tape = next(r for r in dataset["sim_order_requirements"] if r["role"] == "Packing tape")
    assert tape["substitute_allowed"] == "Y" and tape["substitute_item_code"] and tape["op_no"] == 40


def _with_revisions(bom):
    """The BOM with two revisions of FG00849 added after the orders were released: a PROPOSED one (effective early
    on, so it would be picked if proposed revisions counted: two motors per pump) and an approved one effective
    from March 2027 (three mounting fastener kits)."""
    bom = copy.deepcopy(bom)
    header_a = next(h for h in bom["sim_bom_headers"] if h["bom_id"] == "MBOM-FG00849-A")
    lines_a = [line for line in bom["sim_mbom_lines"] if line["bom_id"] == "MBOM-FG00849-A"]
    for revision, effective, approval, role, qty in (("P", D(2024, 5, 1), "Proposed", "Motor", 2),
                                                      ("D", D(2027, 3, 1), "Approved", "Mounting fasteners", 3)):
        bom_id = f"MBOM-FG00849-{revision}"
        bom["sim_bom_headers"].append({**header_a, "bom_id": bom_id, "revision": revision, "effective_from": effective,
                                       "effective_to": None, "status": "Released", "approval_status": approval,
                                       "change_note": "test: a later revision"})
        for line in lines_a:
            changed = {"qty_per": qty, "gross_qty_per": qty} if line["role"] == role else {}
            bom["sim_mbom_lines"].append({**line, "bom_id": bom_id, **changed})
    return bom


def test_a_later_or_proposed_bom_revision_never_changes_the_frozen_requirements(dataset, bom):
    later = _with_revisions(bom)
    again = demo.build(later, SI_LINES, RUNS, STOCK_DATE, MACHINES)
    again.pop("_summary")
    assert again["sim_order_requirements"] == dataset["sim_order_requirements"]
    assert again["sim_production_orders"] == dataset["sim_production_orders"]
    assert not any(r["bom_id"] in ("MBOM-FG00849-P", "MBOM-FG00849-D") for r in again["sim_order_requirements"])
    assert _check(dataset, later) == []                  # the stored orders are still sound under the newer BOM
    # a pump received after revision D is effective is built to D; the proposed one is never used
    line = {"product_code": "FG00849", "document_no": "SI 950", "doc_row": 1, "posting_date": D(2027, 3, 10),
            "quantity": 5.0, "warehouse_code": "03"}
    newer = demo.build(later, [*SI_LINES, line], RUNS, D(2027, 3, 31), MACHINES)
    newer.pop("_summary")
    assert _check(newer, later, [*SI_LINES, line]) == []
    assert _by(newer["sim_production_orders"], "order_no")["PO-TP-0009"]["bom_id"] == "MBOM-FG00849-D"
    old = [r for r in newer["sim_order_requirements"] if r["order_no"] in _by(dataset["sim_production_orders"], "order_no")]
    assert old == dataset["sim_order_requirements"]
    # changing a released revision in place is found: the orders keep what they froze, the check names the change
    edited = copy.deepcopy(bom)
    motor = next(line for line in edited["sim_mbom_lines"] if line["bom_id"] == "MBOM-FG00849-A" and line["role"] == "Motor")
    motor["qty_per"] = motor["gross_qty_per"] = 2
    problems = _check(dataset, edited)
    assert any(p.startswith("rule 7:") and "was changed after the order was released" in p for p in problems)
    assert all(r["qty_per"] == 1 for r in dataset["sim_order_requirements"]
               if r["bom_id"] == "MBOM-FG00849-A" and r["role"] == "Motor")


def test_serials_and_the_as_built_of_every_pump(dataset):
    orders = _by(dataset["sim_production_orders"], "order_no")
    receipts = _by(dataset["sim_production_receipts"], "order_no")
    serials = dataset["sim_serials"]
    built = {}
    for a in dataset["sim_as_built_lines"]:
        built.setdefault(a["serial_no"], []).append(a)
    for no, o in orders.items():
        mine = [s for s in serials if s["order_no"] == no]
        if o["order_level"] != demo.FINISHED:
            assert not mine
            continue
        assert [s["serial_no"] for s in sorted(mine, key=lambda s: s["unit_no"])] == \
            [f"SN-{no[3:]}-{n:03d}" for n in range(1, o["started_qty"] + 1)]
        assert sum(s["status"] == "Scrapped" for s in mine) == o["scrap_qty"]
        assert sum(s["status"] != "Scrapped" for s in mine) == receipts[no]["qty_received"] == o["good_qty"]
        # per item and lot: the pumps' as-built + the assembly losses = issued
        issued, used = {}, {}
        for i in dataset["sim_material_issues"]:
            if i["order_no"] == no:
                issued[(i["item_code"], i["lot_no"])] = issued.get((i["item_code"], i["lot_no"]), 0) + i["qty"]
                if i["reason"] == "Assembly loss":
                    used[(i["item_code"], i["lot_no"])] = used.get((i["item_code"], i["lot_no"]), 0) + i["qty"]
        for s in mine:
            for a in built[s["serial_no"]]:
                used[(a["component_item_code"], a["lot_no"])] = used.get((a["component_item_code"], a["lot_no"]), 0) + a["qty"]
        assert used.keys() == issued.keys()
        assert all(used[k] == pytest.approx(issued[k], abs=1e-3) for k in issued)
    motors = [a for a in dataset["sim_as_built_lines"] if a["role"] == "Motor"]
    assert len({a["component_serial"] for a in motors}) == len(motors) == len(serials)
    for lot in {a["lot_no"] for a in motors}:              # numbered 001, 002 ... inside the lot, in order of use
        mine = sorted(a["component_serial"] for a in motors if a["lot_no"] == lot)
        assert mine == [f"{lot}-{n:03d}" for n in range(1, len(mine) + 1)]
    for s in serials:
        roles = [a["role"] for a in built[s["serial_no"]]]
        assert roles.count("Pump head") == roles.count("Motor") == 1
        assert next(a for a in built[s["serial_no"]] if a["role"] == "Pump head")["lot_no"].endswith("-SA")
        if s["status"] == "Scrapped":
            assert s["nc_no"] and s["required_documents"] is None and s["scrap_op_no"] in (20, 30)
            if s["scrap_op_no"] < 40:                     # never packed: no carton
                assert "Carton" not in roles
        else:
            docs = s["required_documents"].split("; ")
            assert docs[0] == f"DRG-{s['item_code']}" and docs[-1] == s["test_report_doc"] == f"TR-{s['serial_no']}"
            assert sum(d.startswith("WI-") for d in docs) == 4 and any(d.startswith("MTC-LOT-RM") for d in docs)
            assert s["location_code"] == receipts[s["order_no"]]["warehouse_code"]
    # the run test results name the pump: unit k of the order = sample k
    for r in dataset["sim_inspection_results"]:
        if r["plan_id"].startswith("IP-FG") and r["op_no"] == 20:
            assert r["serial_no"] == f"SN-{r['order_no'][3:]}-{r['sample_no']:03d}"
        elif not r["plan_id"].startswith("IP-FG"):
            assert r["serial_no"] is None


def test_deviations_for_every_substitute_and_concession(dataset):
    devs = _by(dataset["sim_deviations"], "deviation_no")
    subs = [i for i in dataset["sim_material_issues"] if i["substitute_used"] == "Y"]
    assert subs
    for i in subs:
        d = devs[i["deviation_no"]]
        assert (d["kind"], d["status"], d["order_no"], d["item_code"]) == ("Substitute", "Approved", i["order_no"], i["item_code"])
        assert d["requested_at"] < d["approved_at"] <= i["issued_at"]
    assert all(i["deviation_no"] is None for i in dataset["sim_material_issues"] if i["substitute_used"] == "N")
    as_is = [nc for nc in dataset["sim_nonconformances"] if nc["disposition"] == "Use as is"]
    assert as_is
    for nc in as_is:
        d = next(d for d in devs.values() if d["nc_no"] == nc["nc_no"])
        assert d["kind"] == "Concession" and d["lot_no"] == nc["lot_no"]
        assert (d["status"] == "Approved") == (nc["status"] == "Closed")
        assert d["approved_at"] == nc["closed_at"]
    assert all(re.fullmatch(r"DEV-\d{5}", d) for d in devs)
    # a pump whose coupling run-out was accepted by concession carries the deviation on its coupling line
    serials = _by(dataset["sim_serials"], "serial_no")
    for r in dataset["sim_inspection_results"]:
        if r["nc_no"] and r["plan_id"].startswith("IP-FG") and r["op_no"] == 30:
            dev = next(d for d in devs.values() if d["nc_no"] == r["nc_no"])
            assert serials[r["serial_no"]]["final_inspection_result"] == "Pass by concession"
            coupling = next(a for a in dataset["sim_as_built_lines"] if a["serial_no"] == r["serial_no"] and a["role"] == "Coupling")
            assert coupling["deviation_no"] == dev["deviation_no"]


def test_inspection_limits_are_labelled_and_instruments_calibrated(dataset):
    plans = _by(dataset["sim_inspection_plans"], "plan_id")
    for p in plans.values():
        assert (p["limit_source"], p["approval_status"]) == ("Project assumption - not an approved specification", "Unverified")
        assert p["spec_doc"] == f"SPEC-{p['item_code']}-{p['op_no']:03d}"
        assert (p["test_procedure_doc"] is not None) == (p["characteristic"] in (
            "Leak rate at 10 bar", "Flow at rated speed", "Discharge pressure", "Vibration velocity", demo.INSULATION))
    insulation = [p for p in plans.values() if p["characteristic"] == demo.INSULATION]
    assert {p["item_code"] for p in insulation} == {"FG00849", "FG01241"}
    assert all(p["op_no"] == 20 and p["sampling"] == "Every unit" and p["lower_limit"] == 1.0 and p["unit"] == "MOhm"
               and p["plan_id"].endswith("-020-5") and p["instrument_kind"] == "Insulation tester" for p in insulation)
    # every pump is tested for insulation (first attempt), with the insulation tester
    first = {(r["serial_no"]) for r in dataset["sim_inspection_results"]
             if r["plan_id"] in {p["plan_id"] for p in insulation} and r["attempt"] == 1}
    assert first == {s["serial_no"] for s in dataset["sim_serials"]}
    instruments = _by(dataset["sim_instruments"], "instrument_id")
    assert {"GAU-01", "LEAK-01", "FLOW-01", "MEG-01"} <= set(instruments)
    calibrations = {}
    for c in dataset["sim_instrument_calibrations"]:
        calibrations.setdefault(c["instrument_id"], []).append(c)
    for r in dataset["sim_inspection_results"]:
        inst = instruments[r["instrument_id"]]
        assert inst["kind"] == plans[r["plan_id"]]["instrument_kind"]
        assert any(c["calibrated_on"] <= r["measured_at"].date() <= c["valid_until"] for c in calibrations[inst["instrument_id"]])
    assert all(i["status"] == "In use" and i["calibration_due"] >= STOCK_DATE for i in instruments.values())


def test_the_release_gate_holds_pumps_of_an_order_with_an_open_nc(monkeypatch, bom):
    monkeypatch.setattr(demo, "OPEN_NC_DAYS", 100000)       # many NCs still open: their orders' pumps are held
    tables, _ = _build()
    assert _check(tables, bom) == []
    serials = tables["sim_serials"]
    open_ncs = {nc["nc_no"]: nc for nc in tables["sim_nonconformances"] if nc["status"] == "Open"}
    held = [s for s in serials if s["status"] == "Held"]
    assert held
    for s in held:
        assert s["released_at"] is None and s["nc_no"] in open_ncs and open_ncs[s["nc_no"]]["order_no"] == s["order_no"]
        assert s["release_note"].startswith("Held:") and s["test_report_doc"] == f"TR-{s['serial_no']}"
    for s in serials:
        if s["status"] == "Released":
            assert not any(nc["order_no"] == s["order_no"] for nc in open_ncs.values())
            closed = [nc["closed_at"] for nc in tables["sim_nonconformances"] if nc["order_no"] == s["order_no"]]
            assert all(s["released_at"] >= c for c in closed)
    # held pumps are received (in stock), the receipts still equal the real SI lines (rule 6 above held)
    receipts = _by(tables["sim_production_receipts"], "order_no")
    for no in {s["order_no"] for s in held}:
        assert receipts[no]["qty_received"] == sum(s["status"] != "Scrapped" for s in serials if s["order_no"] == no)


def test_lot_owner_and_location(dataset):
    for lot in dataset["sim_material_lots"]:
        assert lot["owner"] == "SS Manufacturing"
        assert lot["location_code"] == ("RM-STORE" if lot["lot_kind"] == "Supplier delivery" else "WIP")


def test_the_production_assumptions_are_listed_and_unverified():
    ids = [a["id"] for a in demo.ASSUMPTIONS]
    assert ids == [f"PRD-{n:02d}" for n in range(1, len(ids) + 1)] and len(ids) >= 15
    for a in demo.ASSUMPTIONS:
        assert set(a) == {"id", "area", "statement", "source", "approval_status"}
        assert a["approval_status"] == "Unverified" and a["area"] and a["statement"] and a["source"]
    areas = " ".join(a["area"] for a in demo.ASSUMPTIONS)
    for words in ("Routes", "Operation times", "Scrap rates", "Work centre rates", "Inspection limits", "Instruments",
                  "Serial numbers"):
        assert words in areas


def test_a_proposed_revision_is_left_out_with_or_without_the_approval_column(bom):
    later = _with_revisions(bom)
    maps = demo._bom_maps(later)
    assert "MBOM-FG00849-P" not in {r["bom_id"] for r in maps["FG00849"]}
    assert "MBOM-FG00849-D" in {r["bom_id"] for r in maps["FG00849"]}
    has_column = any(h.get("approval_status") is not None for h in bom["sim_bom_headers"])
    assert all(("approval_status" in r) == has_column for r in demo._bom_maps(bom)["FG00849"])


# ---------- 18-Dec: every family, simulated anchors, the 14-Dec rows unchanged, chunk by chunk ----------

FAMILY_PRODUCTS = [   # one made-up product of each other family (+ a second spare part: frame 615 -> option 6, a motor)
    (1002, "FG02001", "Coolant pump CP-110-2C 0.75kW (415V 50Hz)", "Coolant pumps"),
    (1003, "FG02002", "Hydraulic motor HM-210-2C 7.5kW (415V 50Hz)", "Hydraulic motors"),
    (1004, "FG02003", "GCI GC-310-2C 0.75kW (415V 50Hz)", None),
    (1005, "FG02004", "Procon Pump PP-410-2C 7.5kW (415V 50Hz)", "Procon Pumps"),
    (1006, "FG02005", "Coolant Unit CU-510-2C 0.75kW (415V 50Hz)", "Coolant Units"),
    (1007, "FG02006", "YTH-PARTS YP-610-2C 0.75kW (415V 50Hz)", "YTH-PARTS"),
    (1008, "FG02007", "YTH-PARTS YP-615-2C 7.5kW (415V 50Hz)", None),
]


def _all_bom():
    products = _products()
    for product_id, code, description, category in FAMILY_PRODUCTS:
        products.append({"product_id": product_id, "product_code": code, "product_description": description,
                         "item_group": "Finished goods", "product_category": category, "amount": 9000.0,
                         "lead_time_days": 15, "minimum_inventory_qty": 20.0, "ledger_unit_cost": 77.0})
    for n, description in ((16, "Cast iron housing blank 16"), (17, "Cast iron housing blank 17")):
        products.append({"product_id": n, "product_code": f"RM{n:04d}", "product_description": description,
                         "item_group": "Raw material", "product_category": None, "amount": 600.0,
                         "lead_time_days": 15, "minimum_inventory_qty": 20.0, "ledger_unit_cost": 77.0})
    products.append({"product_id": 505, "product_code": "CO00005", "product_description": "Hydraulic oil 5",
                     "item_group": "Consumables", "product_category": None, "amount": 90.0, "lead_time_days": 15,
                     "minimum_inventory_qty": 20.0, "ledger_unit_cost": 77.0})
    codes = ("FG01241", "FG00849", *(code for _, code, _, _ in FAMILY_PRODUCTS))
    tables = bom_demo.build(products, {code: 20.0 for code in codes}, STOCK_DATE, codes)
    return {name: tables[name] for name in demo.READS}


OTHER_LINES = [   # real SI lines of the other families (one product per family; GC and the motor spare part get none)
    {"product_code": "FG02001", "document_no": "SI 40", "doc_row": 1, "posting_date": D(2024, 5, 20), "quantity": 14.0, "warehouse_code": "03"},
    {"product_code": "FG02002", "document_no": "SI 41", "doc_row": 1, "posting_date": D(2024, 6, 3), "quantity": 6.0, "warehouse_code": "03"},
    {"product_code": "FG02004", "document_no": "SI 300", "doc_row": 2, "posting_date": D(2025, 2, 10), "quantity": 9.0, "warehouse_code": "03"},
    {"product_code": "FG02005", "document_no": "SI 301", "doc_row": 4, "posting_date": D(2025, 3, 4), "quantity": 5.0, "warehouse_code": "03"},
    {"product_code": "FG02006", "document_no": "SI 302", "doc_row": 1, "posting_date": D(2025, 3, 6), "quantity": 40.0, "warehouse_code": "03"},
    {"product_code": "FG02001", "document_no": "SI 700", "doc_row": 1, "posting_date": D(2026, 8, 11), "quantity": 12.0, "warehouse_code": "03"},
]
INVOICED = [      # real invoiced units per quarter: FG02001 has SI receipts (left out), the others none
    {"product_code": "FG02003", "quarter": "2024-Q3", "units": 7.0, "first_invoice": D(2024, 7, 9)},
    {"product_code": "FG02003", "quarter": "2024-Q4", "units": 4.0, "first_invoice": D(2024, 10, 1)},
    {"product_code": "FG02003", "quarter": "2025-Q3", "units": 11.0, "first_invoice": D(2025, 7, 14)},
    {"product_code": "FG02007", "quarter": "2025-Q1", "units": 3.0, "first_invoice": D(2025, 1, 20)},
    {"product_code": "FG02001", "quarter": "2024-Q2", "units": 14.0, "first_invoice": D(2024, 5, 27)},
]


@pytest.fixture(scope="module")
def all_bom():
    return _all_bom()


@pytest.fixture(scope="module")
def everything(all_bom):
    sims = demo.sim_anchors(INVOICED, {line["product_code"] for line in [*SI_LINES, *OTHER_LINES]}, D(2024, 4, 1))
    tables = demo.build(all_bom, [*SI_LINES, *OTHER_LINES], RUNS, STOCK_DATE, MACHINES, sim_lines=sims,
                        first_codes={"FG00849", "FG01241"}, chunk_orders=2)
    tables.pop("_summary")
    return tables, sims


def test_simulated_anchors_one_per_invoiced_quarter_before_its_first_invoice():
    sims = demo.sim_anchors(INVOICED, {"FG02001"}, D(2024, 4, 1))
    assert [(a["product_code"], a["quarter"], a["quantity"]) for a in sims] == [
        ("FG02003", "2024-Q3", 7.0), ("FG02003", "2024-Q4", 4.0), ("FG02003", "2025-Q3", 11.0),
        ("FG02007", "2025-Q1", 3.0)]
    for a in sims:
        assert a["anchor_kind"] == demo.SIM_ANCHOR and a["document_no"] is None and a["warehouse_code"] == "03"
        assert 1 <= (a["first_invoice"] - a["posting_date"]).days <= 9 and a["posting_date"].weekday() != 6
    assert len({(a["product_code"], a["posting_date"]) for a in sims}) == len(sims)
    assert demo.sim_anchors(INVOICED, {"FG02003", "FG02007", "FG02001"}) == []
    with pytest.raises(SystemExit, match="whole number"):
        demo.sim_anchors([{**INVOICED[0], "units": 2.5}], set())


def test_every_family_is_made_and_every_rule_holds_chunk_by_chunk(everything, all_bom):
    tables, sims = everything
    assert demo.verify(tables, all_bom, [*SI_LINES, *OTHER_LINES, *sims], MACHINES, RUNS) == []
    finished = [o for o in tables["sim_production_orders"] if o["order_level"] == demo.FINISHED]
    families = {o["order_no"].split("-")[1] for o in finished}
    assert families == {"TP", "CP", "HM", "GC", "PP", "CU", "YP"}
    sim_orders = [o for o in finished if o["anchor_kind"] == demo.SIM_ANCHOR]
    assert len(sim_orders) == len(sims) and all(o["source_document_no"] is None for o in sim_orders)
    receipts = {r["order_no"]: r for r in tables["sim_production_receipts"]}
    assert all(receipts[o["order_no"]]["receipt_doc_no"] == "SIM-FGR-" + o["order_no"][3:] for o in sim_orders)
    assert {o["anchor_kind"] for o in finished if o["source_document_no"]} == {demo.REAL_ANCHOR}
    # each family turns its parts on the lathes of its own cell; the 14-Dec orders only on MC01 / MC02
    centres = {w["work_centre_code"]: w for w in tables["sim_work_centres"]}
    for log in tables["sim_operation_logs"]:
        centre = centres[log["work_centre_code"]]
        if centre["kind"] in demo.LATHE_KINDS:
            family = log["order_no"].split("-")[1]
            assert centre["cell_code"] == f"CNC-{family}"
            if family == "TP" and int(log["order_no"].split("-")[2]) <= len(SI_LINES):
                assert log["machine_id"] in ("MC01", "MC02")
    # a hydraulic motor has no insulation check, a spare part no run test and no subassembly
    serials = tables["sim_serials"]
    hm = [s for s in serials if s["item_code"] == "FG02002"]
    yp = [s for s in serials if s["item_code"] in ("FG02006", "FG02007")]
    assert hm and all(s["insulation_result"] == "Not required" and s["run_test_result"] != "Not required" for s in hm)
    assert yp and all((s["run_test_result"], s["insulation_result"], s["leak_test_result"]) ==
                      ("Not required",) * 3 for s in yp)
    assert any(s["status"] == "Released" for s in yp) and any(s["status"] == "Released" for s in hm)
    motor_part = [a for a in tables["sim_as_built_lines"] if a["serial_no"].startswith("SN-YP-")
                  and a["role"] == "Motor"]
    assert motor_part and all(a["component_serial"] for a in motor_part)


def test_the_14_dec_rows_do_not_change_when_the_other_families_are_added(everything, dataset):
    tables, _ = everything
    for table in demo.TABLES:
        if table.name in ("sim_work_centres", "sim_routings", "sim_routing_operations", "sim_inspection_plans",
                          "sim_instruments", "sim_instrument_calibrations"):
            mine = {tuple(r[c] for c in table.primary_key): r for r in tables[table.name]}
            for row in dataset[table.name]:
                key = tuple(row[c] for c in table.primary_key)
                assert {k: v for k, v in mine[key].items() if k != "cell_code"} == \
                    {k: v for k, v in row.items() if k != "cell_code"}, (table.name, key)
            continue
        old = dataset[table.name]
        assert tables[table.name][:len(old)] == old, table.name


def test_the_checker_finds_problems_across_chunks(everything, all_bom):
    tables, sims = everything
    lines = [*SI_LINES, *OTHER_LINES, *sims]
    # an anchor without an order (found only at the end) and an order of the same SI line twice
    problems = demo.verify(tables, all_bom, [*lines, {**OTHER_LINES[0], "doc_row": 99}], MACHINES, RUNS)
    assert any(p.startswith("rule 6:") and "without an order" in p for p in problems)
    broken = copy.deepcopy(tables)
    lots = {lot["lot_no"]: lot for lot in broken["sim_material_lots"]}
    issue = next(i for i in broken["sim_material_issues"] if i["lot_no"].startswith("LOT-"))
    lots[issue["lot_no"]]["received_qty"] = 0.0001
    assert any(p.startswith("rule 3:") and "> received" in p for p in demo.verify(broken, all_bom, lines, MACHINES, RUNS))
    check = demo.Checker(all_bom, lines, MACHINES, RUNS)
    master = {t: tables[t] for t in ("sim_work_centres", "sim_routings", "sim_routing_operations",
                                     "sim_inspection_plans", "sim_instruments", "sim_instrument_calibrations")}
    assert check.master(master) == []
    chunk = {t.name: tables[t.name] for t in demo.TABLES if t.name not in master}
    assert check.chunk(chunk) == []
    again = check.chunk(chunk)                       # the same orders in a second chunk
    assert any(p.startswith("rule 0:") for p in again)
