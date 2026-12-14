"""Production digital thread, stage 2 (14-Dec): the SYNTHETIC production records of ml/production_demo.py.

- the generated data meets the six reconciliation rules of docs_design/production_thread_data_model.md (section 5),
  and each rule's check finds a deliberately broken row
- the same rows on every run (fixed seed)
- anchored on the real SI receipt lines: one finished-product order per line, its quantity and date exactly, the
  feeding subassembly and machined-component orders, the BOM revision of the order date
- lots first in first out, costs at the standard and the lot prices, the work centre rates of the Cost Estimator,
  CNC turning only on MC01 / MC02, never two orders at once
- only its own sim_* tables inside ss_gold; --dry-run writes nothing; a failed check writes nothing

A small fake warehouse: the BOM demo built from a made-up item master (ml/bom_demo.build) and made-up SI lines.
No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_production_demo.py
"""
import copy
import datetime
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
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == len(names) == 11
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
    monkeypatch.setattr(demo, "write_tables", lambda *a: pytest.fail("a dry run must not write"))
    said = []
    demo.run(dry_run=True, out=said.append)
    text = "\n".join(said)
    assert "rules 1-6 hold" in text and "nothing written" in text and engine.disposed
    assert "Finished product orders: 8" in text and "Machined component orders: 32" in text
    monkeypatch.setattr(demo, "verify", lambda *a: ["rule 3: lot X: issued 2 > received 1"])
    said.clear()
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    assert any("rule 3" in line for line in said)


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
