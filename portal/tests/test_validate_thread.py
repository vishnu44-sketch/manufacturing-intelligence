"""Phase 9 (16-Dec): the end-to-end validation command of the SYNTHETIC production digital thread
(portal/management/commands/validate_thread.py).

- the data: the BOM demo's own output (ml/bom_demo.py build() on the small item master of test_materials.py, the six
  pilot products) plus one hand-made FG00849 order tree (finished product -> pump head -> four machined parts) whose
  records agree with it: frozen lines, issues, lots, receipts, operation logs, two released pumps with as-built,
  supplier lots with PO lines, receipts and invoices, outside processing with a vendor-held order, allocations and a
  shipment - in a throwaway SQLite copy (the module's own SQL, %s -> ?); the real MySQL is never used
- every check PASSES on it (the backends' page checks are a GAP: their full tables are not in the copy), exit code 0
- each broken rule turns its check into FAIL and the exit code into 1: a released pump with a failed test, an order
  on a proposed revision, an issue outside the order's BOM, an outside-processing order that does not balance, a held
  pump allocated, an operation cost that is not its logs, an invoice that does not match
- missing documents are a GAP with the count (never hidden); missing tables are a GAP with the command
- read-only: only SELECTs reach the warehouse
- 18-Dec (speed): only the product's records are read (every read of a big table has a WHERE); the lots are followed
  lot by lot into another product's tree for a shared part, and an unrelated lot is never read

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_validate_thread.py -q -p no:cacheprovider
"""
import copy
import datetime
import io
import sqlite3

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ml import bom_demo
from portal import bom, production
from portal.management.commands import validate_thread as vt
from portal.rag import warehouse
from portal.tests.test_bom import SUBCONTRACTORS
from portal.tests.test_materials import SALES, STOCK_DATE, _products

D = datetime.date
DT = datetime.datetime
PRODUCT = "FG00849"
ORDER_DAY = D(2024, 5, 10)
QTY = 2
# columns of the tables that may be empty in a test (SQLite needs them for the WHERE of the module's SQL)
EMPTY_COLUMNS = {
    "sim_nonconformances": ["nc_no", "order_no", "status"],
    "sim_returns_warranty": ["return_id", "product_code", "kind", "serial_no"],
    "sim_field_feedback": ["feedback_no"],
}


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


class FakeWarehouse:
    """warehouse.run_select_params on SQLite (%s -> ?); information_schema answered from the tables loaded."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        self.columns = {}
        for name, rows in tables.items():
            columns = sorted(set().union(*(r.keys() for r in rows))) if rows else EMPTY_COLUMNS.get(name, ["empty"])
            self.columns[name] = columns
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})",
                                  [[_iso(r.get(c)) for c in columns] for r in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema.columns" in sql:
            return {"columns": ["table_name", "name"],
                    "rows": [[t, c] for t in params[1:] for c in self.columns.get(t, ())], "truncated": False}
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        try:
            cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        except sqlite3.Error as exc:
            raise warehouse.QueryError(str(exc)) from None
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()[:max_rows]],
                "truncated": False}


@pytest.fixture(scope="module")
def dataset():
    tables = bom_demo.build(_products(), SALES, STOCK_DATE, bom_demo.PILOT_CODES)
    tables.pop("_summary")
    return tables


# ---------- one FG00849 order tree that agrees with the BOM demo ----------

def _thread(dataset):
    items = {i["item_code"]: i for i in dataset["sim_items"]}
    lines_of = {}
    for line in dataset["sim_mbom_lines"]:
        lines_of.setdefault(line["bom_id"], []).append(line)
    sa_lines = lines_of["MBOM-SA-TPH-123L-A"]
    machined = [x["component_item_code"] for x in sa_lines if x["component_item_code"].startswith("MC-")]
    suffix = {"MC-TPCS": "CS", "MC-TPRT": "RT", "MC-TPSH": "SH", "MC-TPCV": "CV"}
    orders, requirements, issues, logs, receipts, lots = [], [], [], [], [], []
    tree = [("PO-TP-0001", "Finished product", PRODUCT, None, "MBOM-FG00849-A"),
            ("PO-TP-0001-SA", "Subassembly", "SA-TPH-123L", "PO-TP-0001", "MBOM-SA-TPH-123L-A")]
    tree += [(f"PO-TP-0001-{suffix[mc[:7]]}", "Machined component", mc, "PO-TP-0001-SA", f"MBOM-{mc}-A")
             for mc in machined]
    lot_of_item = {}
    for no, _level, item, _parent, _bom in tree:
        lot_of_item[item] = no.replace("PO-", "FL-")
    supplier_lots = {}
    issue_no = 0
    for no, level, item, parent, bom_id in tree:
        material = 0.0
        for line in lines_of[bom_id]:
            exact = QTY * line["gross_qty_per"]
            required = float(int(exact) + (exact > int(exact))) if level == "Machined component" else round(exact, 4)
            component = line["component_item_code"]
            requirements.append({"order_no": no, "bom_id": bom_id, "line_no": line["line_no"],
                                 "component_item_code": component, "role": line["role"], "qty_per": line["qty_per"],
                                 "scrap_pct": line["scrap_pct"], "gross_qty_per": line["gross_qty_per"],
                                 "uom": line["uom"], "planned_qty": QTY, "required_qty": required, "op_no": 10,
                                 "substitute_allowed": "N", "substitute_item_code": None, "frozen_at": DT(2024, 5, 1, 8)})
            lot_no = lot_of_item.get(component)
            if lot_no is None:
                lot_no = supplier_lots.setdefault(component, f"LOT-{component}-001")
            price = float(items[component]["std_cost_inr"] or 0)
            issue_no += 1
            issues.append({"issue_id": f"MI-{issue_no:06d}", "order_no": no, "bom_id": bom_id,
                           "bom_line_no": line["line_no"], "item_code": component, "lot_no": lot_no, "qty": required,
                           "uom": line["uom"], "issued_at": DT(2024, 5, 2, 8), "op_no": 10, "reason": "Normal",
                           "substitute_used": "N", "unit_cost_inr": price, "cost_inr": round(required * price, 2)})
            material += round(required * price, 2)
        orders.append({"order_no": no, "order_level": level, "item_code": item, "parent_order_no": parent,
                       "top_order_no": "PO-TP-0001", "bom_id": bom_id, "routing_id": f"RT-{item}-A",
                       "planned_qty": QTY, "started_qty": QTY, "good_qty": QTY, "scrap_qty": 0, "rework_qty": 0,
                       "order_date": ORDER_DAY, "released_at": DT(2024, 5, 1, 8), "status": "Closed",
                       "planned_material_cost_inr": material, "actual_material_cost_inr": round(material, 2),
                       "planned_operation_cost_inr": 90.0, "actual_operation_cost_inr": 100.0})
        logs.append({"log_id": f"OL-{len(logs) + 1:06d}", "order_no": no, "op_no": 10, "planned_cost_inr": 95.0,
                     "actual_cost_inr": 100.0, "input_qty": QTY, "good_qty": QTY, "scrap_qty": 0})
        lot = no.replace("PO-", "FL-")
        receipts.append({"finished_lot_no": lot, "order_no": no, "item_code": item, "order_level": level,
                         "qty_received": QTY, "received_at": DT(2024, 5, 10, 18)})
        if level != "Finished product":
            lots.append({"lot_no": lot, "item_code": item, "lot_kind": "Production receipt", "supplier_id": None,
                         "source_order_no": no, "received_at": DT(2024, 5, 3, 18), "received_qty": QTY,
                         "unit_price_inr": 0.0})
    for n, (item, lot_no) in enumerate(sorted(supplier_lots.items()), start=1):
        lots.append({"lot_no": lot_no, "item_code": item, "lot_kind": "Supplier delivery", "supplier_id": "SUP01",
                     "source_order_no": None, "received_at": DT(2024, 4, 20, 10), "received_qty": 100.0,
                     "unit_price_inr": float(items[item]["std_cost_inr"] or 0)})
    serials, as_built = [], []
    for unit in (1, 2):
        serial = f"SN-TP-0001-{unit:03d}"
        serials.append({"serial_no": serial, "order_no": "PO-TP-0001", "finished_lot_no": "FL-TP-0001",
                        "item_code": PRODUCT, "unit_no": unit, "status": "Released",
                        "assembled_at": DT(2024, 5, 9, 14), "released_at": DT(2024, 5, 10, 18),
                        "run_test_result": "Pass", "insulation_result": "Pass", "final_inspection_result": "Pass",
                        "leak_test_result": "Pass", "test_report_doc": f"TR-{serial}",
                        "required_documents": f"DRG-{PRODUCT}; TR-{serial}"})
        as_built += [{"serial_no": serial, "line": 1, "role": "Pump head", "component_item_code": "SA-TPH-123L",
                      "lot_no": "FL-TP-0001-SA", "qty": 1, "component_serial": None},
                     {"serial_no": serial, "line": 2, "role": "Motor", "component_item_code": "PP-MOT-0750",
                      "lot_no": "LOT-PP-MOT-0750-001", "qty": 1, "component_serial": f"LOT-PP-MOT-0750-001-{unit:03d}"}]
    supplier = sorted(supplier_lots.values())
    supply = {
        "sim_purchase_order_lines": [{"po_no": "PO-SUP-00001", "line_no": n, "po_kind": "Material", "lot_no": lot}
                                     for n, lot in enumerate(supplier, start=1)],
        "sim_goods_receipts": [{"grn_no": f"GRN-{n:05d}", "lot_no": lot, "creates_lot": "Y"}
                               for n, lot in enumerate(supplier, start=1)],
        "sim_supplier_invoices": [
            {"invoice_no": f"SINV-{n:05d}", "invoice_kind": "Material", "lot_no": lot, "po_qty": 100.0,
             "billed_qty": 100.0, "accepted_qty": 100.0, "unit_price_inr": 10.0, "amount_inr": 1000.0,
             "match_note": None} for n, lot in enumerate(supplier, start=1)],
        "sim_outside_process_orders": [
            {"osp_no": "OSP-00001", "vendor_id": "SUB01", "item_code": "RM0011", "lot_no": "LOT-RM0011-001",
             "sent_qty": 101.0, "returned_qty": 100.0, "loss_qty": 1.0, "held_qty": 0.0, "status": "Returned"},
            {"osp_no": "OSP-00002", "vendor_id": "SUB01", "item_code": "RM0011", "lot_no": None,
             "sent_qty": 50.0, "returned_qty": 0.0, "loss_qty": 0.0, "held_qty": 50.0, "status": "At vendor"}],
        "sim_vendor_stock_moves": [
            {"move_no": "MV-1", "item_code": "RM0011", "qty": 101.0, "from_location": "SS Manufacturing stores",
             "to_location": "SUB01", "osp_no": "OSP-00001"},
            {"move_no": "MV-2", "item_code": "RM0011", "qty": 100.0, "from_location": "SUB01",
             "to_location": "SS Manufacturing stores", "osp_no": "OSP-00001"},
            {"move_no": "MV-3", "item_code": "RM0011", "qty": 1.0, "from_location": "SUB01",
             "to_location": "Lost at vendor", "osp_no": "OSP-00001"},
            {"move_no": "MV-4", "item_code": "RM0011", "qty": 50.0, "from_location": "SS Manufacturing stores",
             "to_location": "SUB01", "osp_no": "OSP-00002"}],
        "sim_subcontractors": SUBCONTRACTORS,
    }
    ots = {
        "sim_serial_allocations": [
            {"allocation_id": f"ALC-{unit:06d}", "product_code": PRODUCT, "allocation_kind": "Released serial",
             "serial_no": f"SN-TP-0001-{unit:03d}", "qty": 1.0, "allocated_at": DT(2024, 5, 12, 10),
             "shipment_no": "SHP-00001"} for unit in (1, 2)]
        + [{"allocation_id": "ALC-000003", "product_code": PRODUCT, "allocation_kind": "From stock (no serial)",
            "serial_no": None, "qty": 3.0, "allocated_at": DT(2024, 4, 12, 10), "shipment_no": "SHP-00001"}],
        "sim_shipments": [{"shipment_no": "SHP-00001", "packed_at": DT(2024, 5, 12, 11),
                           "shipped_at": DT(2024, 5, 12, 12), "status": "Delivered"}],
        "sim_order_configurations": [{"sales_order_line_id": 11, "product_code": PRODUCT, "order_date": D(2024, 5, 2),
                                      "gate_status": "Passed", "bom_revision": "MBOM-FG00849-A"}],
        "sim_returns_warranty": [],
        "sim_field_feedback": [],
    }
    return {
        "sim_production_orders": orders, "sim_order_requirements": requirements, "sim_material_issues": issues,
        "sim_operation_logs": logs, "sim_production_receipts": receipts, "sim_material_lots": lots,
        "sim_nonconformances": [], "sim_serials": serials, "sim_as_built_lines": as_built,
        "sim_inspection_plans": [{"plan_id": "IP-FG00849-020-1", "item_code": PRODUCT, "limit_source": "Project "
                                  "assumption - not an approved specification", "approval_status": "Unverified"}],
        "sim_assumptions": [{"assumption_id": "BOM-01", "approval_status": "Unverified"},
                            {"assumption_id": "PRD-01", "approval_status": "Unverified"}],
        **supply, **ots,
    }


@pytest.fixture
def thread(monkeypatch, dataset):
    """install() = the BOM demo + the order tree; install(change=fn) = a copy changed by fn(tables) first;
    install(drop=[...]) = without those tables."""
    for module in (bom, production):
        module.clear_cache()
    monkeypatch.setattr(bom, "CACHE_SECONDS", 0)
    monkeypatch.setattr(production, "CACHE_SECONDS", 0)
    monkeypatch.setattr(bom, "today", lambda: D(2026, 12, 15))

    def install(change=None, drop=()):
        tables = {**copy.deepcopy(dataset), **_thread(dataset)}
        if change:
            change(tables)
        for name in drop:
            tables.pop(name)
        fake = FakeWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    yield install
    for module in (bom, production):
        module.clear_cache()


@pytest.fixture
def documents(tmp_path, monkeypatch, db):
    """make(doc_nos) - approved placeholder documents in the test registry."""
    from portal import registry
    from portal.models import Document
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))

    def make(doc_nos):
        for doc_no in doc_nos:
            kind = "test_report" if doc_no.startswith("TR-") else "drawing"
            document = Document.objects.create(doc_no=doc_no, doc_type=kind, title=doc_no, synthetic=True)
            version = registry.add_version(document, f"{doc_no}.pdf", [registry.placeholder_pdf(doc_no, [doc_no])])
            registry.approve(version)
            if kind == "test_report":
                registry.add_link(document, "serial", doc_no[3:])
    return make


ALL_DOCS = [f"DRG-{PRODUCT}", "TR-SN-TP-0001-001", "TR-SN-TP-0001-002"]


def _run(**options):
    """(output, exit code) of the command."""
    out = io.StringIO()
    try:
        call_command("validate_thread", stdout=out, **options)
    except CommandError as exc:
        return out.getvalue() + str(exc), exc.returncode
    return out.getvalue(), 0


def _status(report):
    return {c["key"]: c["status"] for c in report["checks"]}


# ---------- every check holds on records that agree ----------

def test_every_check_passes_on_records_that_agree(thread, documents):
    fake = thread()
    documents(ALL_DOCS)
    output, code = _run()
    assert code == 0, output
    for n, key in enumerate(("BOM headers", "Quantity explosion", "Revision effectivity", "Stock reconciliation",
                             "Vendor-held material", "As-built trace", "Inspection release", "Cost rollup",
                             "Order-to-sale gates"), start=1):
        assert f"[PASS] {n}. {key}" in output, output
    # the backends' page checks need their full tables, which this copy does not have: a GAP, never a FAIL
    assert "[GAP] 10. Backend reconciliation checks" in output
    assert "Summary: 9 PASS, 0 FAIL, 1 GAP" in output
    assert "Example order: PO-TP-0001 (planned 2, good 2" in output
    assert "finished-product orders: 1 of 1 have frozen lines" in output
    assert "orders of every level: 6 of 6 have requirement lines" in output
    assert "used by 0 orders" in output and "MBOM-FG00849-C Proposed" in output
    assert "sent 151 = returned 100 + loss 1 + held 50; open orders at a vendor: 1" in output
    assert "2 released pumps: 2 with one pump head, 2 with one motor" in output
    assert "with an approved version in the registry: 3, missing: 0" in output
    assert "2 pumps allocated to real invoice lines in 1 shipments" in output
    # the honest gaps
    assert "Gaps (what this validation cannot prove):" in output
    for words in ("Test reports:", "No real quality claims", "Margins are calibrated", "Inspection limits: 1 of 1",
                  "Unverified 2", "SIMULATED"):
        assert words in output, words
    # read-only: only SELECTs reached the warehouse
    assert fake.calls and all(sql.lstrip().upper().startswith("SELECT") for sql, _ in fake.calls)


def test_missing_documents_are_a_gap_with_their_count(thread, documents):
    thread()
    documents([f"DRG-{PRODUCT}"])
    report = vt.validate(PRODUCT)
    check = next(c for c in report["checks"] if c["key"] == "inspection_release")
    assert check["status"] == vt.GAP
    assert any("missing: 2 (test_report 2)" in line for line in check["numbers"])
    assert any("released pumps with every required document: 0 of 2" in line for line in check["numbers"])
    output, code = _run()
    assert code == 0 and "[GAP] 7. Inspection release" in output


@pytest.mark.django_db
def test_missing_tables_are_a_gap_with_the_command(thread):
    thread(drop=("sim_outside_process_orders", "sim_vendor_stock_moves", "sim_serial_allocations",
                 "sim_supplier_invoices", "sim_purchase_order_lines", "sim_goods_receipts"))
    status = _status(vt.validate(PRODUCT))
    assert status["vendor_held"] == status["order_to_sale"] == vt.GAP
    assert status["cost"] == status["as_built"] == vt.GAP          # their supply part cannot be checked
    assert status["stock"] == status["effectivity"] == vt.PASS


# ---------- a broken rule is a FAIL and exit code 1 ----------

def _released_failed(t):
    t["sim_serials"][0]["run_test_result"] = "Fail"


def _proposed_revision(t):
    t["sim_production_orders"][0]["bom_id"] = "MBOM-FG00849-C"


def _foreign_issue(t):
    t["sim_material_issues"][0]["item_code"] = "RM0001"


def _osp_off(t):
    t["sim_outside_process_orders"][0]["returned_qty"] = 99.0


def _held_allocated(t):
    t["sim_serials"][1]["status"] = "Held"


def _operation_cost(t):
    t["sim_production_orders"][1]["actual_operation_cost_inr"] = 150.0


def _invoice_off(t):
    t["sim_supplier_invoices"][0]["amount_inr"] = 999.0


def _motor_twice(t):
    t["sim_as_built_lines"][3]["component_serial"] = t["sim_as_built_lines"][1]["component_serial"]


@pytest.mark.parametrize("change, key", [(_released_failed, "inspection_release"), (_proposed_revision, "effectivity"),
                                         (_foreign_issue, "stock"), (_osp_off, "vendor_held"),
                                         (_held_allocated, "order_to_sale"), (_operation_cost, "cost"),
                                         (_invoice_off, "cost"), (_motor_twice, "as_built")])
def test_a_broken_rule_fails_its_check_and_the_exit_code_is_1(thread, documents, change, key):
    thread(change=change)
    documents(ALL_DOCS)
    report = vt.validate(PRODUCT)
    check = next(c for c in report["checks"] if c["key"] == key)
    assert check["status"] == vt.FAIL and check["detail"], check
    output, code = _run()
    assert code == 1 and "check(s) failed" in output


def _shared_part(t):
    """the pump head order uses a rotor made in another product's tree (free stock of a shared part), and the lots
    table holds a lot of another product that has nothing to do with FG00849"""
    rt = next(o for o in t["sim_production_orders"] if o["order_no"] == "PO-TP-0001-RT")
    raw = next(i for i in t["sim_material_issues"] if i["order_no"] == "PO-TP-0001-RT")
    t["sim_production_orders"].append({**rt, "order_no": "PO-CP-0009-RT", "top_order_no": "PO-CP-0009",
                                       "parent_order_no": "PO-CP-0009-SA"})
    t["sim_material_issues"].append({**raw, "issue_id": "MI-900001", "order_no": "PO-CP-0009-RT",
                                     "lot_no": "LOT-SHARED-001"})
    supplier = next(lot for lot in t["sim_material_lots"] if lot["lot_no"] == raw["lot_no"])
    t["sim_material_lots"] += [
        {**supplier, "lot_no": "LOT-SHARED-001"},
        {"lot_no": "FL-CP-0009-RT", "item_code": rt["item_code"], "lot_kind": "Production receipt", "supplier_id": None,
         "source_order_no": "PO-CP-0009-RT", "received_at": DT(2024, 5, 3, 18), "received_qty": QTY,
         "unit_price_inr": 0.0},
        {**supplier, "lot_no": "LOT-STRAY-001", "item_code": "RM0001"}]
    t["sim_purchase_order_lines"].append({"po_no": "PO-SUP-00002", "line_no": 1, "po_kind": "Material",
                                          "lot_no": "LOT-SHARED-001"})
    t["sim_goods_receipts"].append({"grn_no": "GRN-09999", "lot_no": "LOT-SHARED-001", "creates_lot": "Y"})
    t["sim_supplier_invoices"].append({**t["sim_supplier_invoices"][0], "invoice_no": "SINV-09999",
                                       "lot_no": "LOT-SHARED-001"})
    head = next(i for i in t["sim_material_issues"] if i["order_no"] == "PO-TP-0001-SA" and i["lot_no"] == "FL-TP-0001-RT")
    head["lot_no"] = "FL-CP-0009-RT"


def test_only_the_products_records_are_read_down_to_a_shared_part(thread, documents, monkeypatch):
    """18-Dec (speed): the lots are read lot by lot down the tree - into another product's tree for a shared part -
    and no read of a big table goes without a WHERE (only the counts of the gaps section and two tiny tables)."""
    fake = thread(change=_shared_part)
    documents(ALL_DOCS)
    data = vt.read(PRODUCT)
    whole = {vt.FEEDBACK_SQL, vt.ASSUMPTIONS_SQL, vt.PLANS_COUNT_SQL, vt.SUBCONTRACTORS_SQL}
    reads = [sql for sql, _ in fake.calls if "information_schema" not in sql]
    assert reads and all(" WHERE " in sql or sql in whole for sql in reads), [s for s in reads if " WHERE " not in s]
    assert ("PO-CP-0009-RT",) in [p for sql, p in fake.calls if sql.startswith("SELECT order_no, lot_no")]
    assert {"FL-CP-0009-RT", "LOT-SHARED-001", "FL-TP-0001-RT"} <= set(data["lot"])
    assert "LOT-STRAY-001" not in data["lot"]
    assert "LOT-SHARED-001" in data["walk"]["supplier"] and not data["walk"]["unresolved"]
    monkeypatch.setattr(vt, "check_backends", lambda: vt._check("backend_checks", "skipped", vt.GAP, []))
    report = vt.validate(PRODUCT)
    assert all(c["status"] == vt.PASS for c in report["checks"] if c["key"] != "backend_checks"), report["checks"]
    as_built = next(c for c in report["checks"] if c["key"] == "as_built")
    assert any("other products' trees (free stock of shared parts): 1" in line for line in as_built["numbers"])
    cost = next(c for c in report["checks"] if c["key"] == "cost")
    assert any("lots without exactly one material invoice: 0" in line for line in cost["numbers"])


def test_the_backend_checks_are_reported(thread, monkeypatch, db):
    from portal import order_to_sale, supply
    thread()
    monkeypatch.setattr(supply, "overview", lambda: {"ready": True, "checks": [{"key": "osp_balance", "ok": True}]})
    monkeypatch.setattr(order_to_sale, "overview", lambda: {"ready": True, "chain": [
        {"step_no": 8, "live": {"label": "Release gate", "ok": False}}]})
    check = vt.check_backends()
    assert check["status"] == vt.FAIL and "order to sale step 8 Release gate" in check["detail"]
    monkeypatch.setattr(order_to_sale, "overview", lambda: {"ready": True, "chain": [
        {"step_no": 8, "live": {"label": "Release gate", "ok": True}}]})
    assert vt.check_backends()["status"] == vt.PASS


@pytest.mark.django_db
def test_an_unknown_order_or_product_stops_with_exit_code_1(thread):
    thread()
    output, code = _run(order="PO-TP-0001-SA")
    assert code == 1 and "not a finished-product order of FG00849" in output
    output, code = _run(product="FG09999")
    assert code == 1 and "has no finished-product order" in output
