"""The trace of the digital thread (19-Dec, graph_trace.py + /api/graph/trace, /api/graph/trace/rank): every hop in
both directions, the owner's rule claim -> suspected lot -> supplier -> the other pumps of that lot -> their customers,
grouping (a count + the first page + has_more + expand), the path of every answer, the ranking, bad / unknown ids
(400 / 404), MySQL down (503), sign-in, the data-version check that clears the graph caches after a load, and the
cache pruning. Also the Actual fix of the guided chain (an ACTUAL card is its own node - test_graph_guided.py has the
rest).

A small SQLite copy of the trace tables (two order trees that share a sub-assembly lot). No live database, no AI call.
Run with:  python -m pytest -q portal/tests/test_graph_trace.py
"""
import datetime
import re
import sqlite3

import pytest

from portal import graph_bom, graph_guided, graph_lifecycle, graph_trace
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get

pytestmark = pytest.mark.django_db

SCHEMA = """
CREATE TABLE dim_customers (customer_id INTEGER PRIMARY KEY, customer_name TEXT, city TEXT, state TEXT, country TEXT);
CREATE TABLE sim_items (item_code TEXT PRIMARY KEY, item_type TEXT);
CREATE TABLE sim_suppliers (supplier_id TEXT PRIMARY KEY, supplier_name TEXT, synthetic TEXT);
CREATE TABLE sim_subcontractors (vendor_id TEXT PRIMARY KEY, vendor_name TEXT);
CREATE TABLE sim_material_lots (lot_no TEXT PRIMARY KEY, item_code TEXT, lot_kind TEXT, supplier_id TEXT,
    source_order_no TEXT, received_at TEXT, received_qty REAL);
CREATE TABLE sim_goods_receipts (grn_no TEXT PRIMARY KEY, grn_kind TEXT, po_no TEXT, vendor_id TEXT, item_code TEXT,
    lot_no TEXT, received_at TEXT, delivered_qty REAL, accepted_qty REAL, rejected_qty REAL);
CREATE TABLE sim_incoming_inspections (inspection_no TEXT PRIMARY KEY, grn_no TEXT, item_code TEXT, lot_no TEXT,
    inspected_at TEXT, result TEXT, rejected_qty REAL, reason TEXT, disposition TEXT);
CREATE TABLE sim_outside_process_orders (osp_no TEXT PRIMARY KEY, vendor_id TEXT, item_code TEXT, operation TEXT,
    lot_no TEXT, status TEXT);
CREATE TABLE sim_production_orders (order_no TEXT PRIMARY KEY, order_level TEXT, item_code TEXT, parent_order_no TEXT,
    top_order_no TEXT, actual_finish TEXT, status TEXT);
CREATE TABLE sim_material_issues (issue_id INTEGER PRIMARY KEY, order_no TEXT, item_code TEXT, lot_no TEXT, qty REAL);
CREATE TABLE sim_work_centres (work_centre_code TEXT PRIMARY KEY, work_centre_name TEXT, machine_id TEXT);
CREATE TABLE sim_machines (machine_id TEXT PRIMARY KEY, machine_name TEXT, machine_type TEXT);
CREATE TABLE sim_operation_logs (log_id INTEGER PRIMARY KEY, order_no TEXT, op_no INTEGER, work_centre_code TEXT,
    machine_id TEXT, run_start TEXT, good_qty REAL, scrap_qty REAL);
CREATE TABLE sim_inspection_plans (plan_id TEXT PRIMARY KEY, characteristic TEXT);
CREATE TABLE sim_inspection_results (result_id TEXT PRIMARY KEY, order_no TEXT, plan_id TEXT, op_no INTEGER,
    attempt INTEGER, measured_value REAL, result TEXT, measured_at TEXT, nc_no TEXT, serial_no TEXT);
CREATE TABLE sim_nonconformances (nc_no TEXT PRIMARY KEY, order_no TEXT, op_no INTEGER, item_code TEXT, lot_no TEXT,
    defect_code TEXT, defect_description TEXT, detected_at TEXT, status TEXT);
CREATE TABLE sim_serials (serial_no TEXT PRIMARY KEY, order_no TEXT, item_code TEXT, status TEXT, released_at TEXT);
CREATE TABLE sim_as_built_lines (serial_no TEXT, line INTEGER, role TEXT, component_item_code TEXT, lot_no TEXT,
    component_serial TEXT);
CREATE TABLE sim_serial_allocations (allocation_id TEXT PRIMARY KEY, serial_no TEXT, customer_id INTEGER,
    shipment_no TEXT, invoice_number TEXT);
CREATE TABLE sim_shipments (shipment_no TEXT PRIMARY KEY, customer_id INTEGER, shipped_at TEXT, status TEXT);
CREATE TABLE sim_service_tickets (ticket_no TEXT PRIMARY KEY, serial_no TEXT, customer_id INTEGER, shipment_no TEXT,
    opened_at TEXT, category TEXT, severity TEXT, claim_no TEXT);
CREATE TABLE sim_warranty_claims (claim_no TEXT PRIMARY KEY, ticket_no TEXT, serial_no TEXT, customer_id INTEGER,
    claim_date TEXT, failure_mode TEXT, suspected_item_code TEXT, suspected_lot_no TEXT, decision TEXT);
"""
# Two order trees: PO-1 (PO-1-SA <- PO-1-SH) and PO-2 (PO-2-SA). The sub-assembly lot FL-1-SA of PO-1-SA is issued to
# BOTH finished orders, so a pump of PO-2 is also built from PO-1-SA, PO-1-SH and the bar lot LOT-BAR-1.
DATA = {
    "dim_customers": [(1, "Aurora Hydraulics Private Limited", "Chennai", "Tamil Nadu", "India"),
                      (2, "Borealis Pumps", "Pune", "Maharashtra", "India"),
                      (3, "Cosmos Fluid GmbH", "Berlin", None, "Germany")],
    "sim_items": [("PP-MOT-1", "Purchased part"), ("MC-SHAFT", "Machined component"), ("RM0002", "Raw stock")],
    "sim_suppliers": [("SUP01", "Synthetic Supplier 01 - castings and blanks", "Y"),
                      ("SUP03", "Synthetic Supplier 03 - motors and couplings", "Y"),
                      ("SUP04", "Synthetic Supplier 04 - bearings and seals", "Y")],
    "sim_subcontractors": [("SUB01", "Synthetic Heat Treater 01 - stress relief")],
    "sim_material_lots": [("LOT-BAR-1", "RM0002", "Supplier delivery", "SUP01", None, "2026-09-05 10:00:00", 10),
                          ("LOT-MOT-1", "PP-MOT-1", "Supplier delivery", "SUP03", None, "2026-09-10 10:00:00", 5),
                          ("LOT-BRG-1", "PP-BRG-1", "Supplier delivery", "SUP04", None, "2026-08-01 10:00:00", 9),
                          ("FL-1-SH", "MC-SHAFT", "Production receipt", None, "PO-1-SH", "2026-09-09 10:00:00", 2),
                          ("FL-1-SA", "SA-TP-50", "Production receipt", None, "PO-1-SA", "2026-09-13 10:00:00", 2),
                          ("FL-2-SA", "SA-TP-50", "Production receipt", None, "PO-2-SA", "2026-09-18 10:00:00", 2)],
    "sim_goods_receipts": [("GRN-1", "Supplier delivery", "PO-SUP-1", "SUP01", "RM0002", "LOT-BAR-1",
                            "2026-09-05 10:00:00", 10, 10, 0)],
    "sim_incoming_inspections": [("IQC-1", "GRN-1", "RM0002", "LOT-BAR-1", "2026-09-05 15:00:00", "Accepted", 0, None,
                                  None)],
    "sim_outside_process_orders": [("OSP-1", "SUB01", "RM0002", "Stress relieving", "LOT-BAR-1", "Returned")],
    "sim_production_orders": [("PO-1", "Finished product", "FG00010", None, "PO-1", "2026-09-16 12:00:00", "Closed"),
                              ("PO-1-SA", "Subassembly", "SA-TP-50", "PO-1", "PO-1", "2026-09-12 12:00:00", "Closed"),
                              ("PO-1-SH", "Machined component", "MC-SHAFT", "PO-1-SA", "PO-1", "2026-09-08 12:00:00",
                               "Closed"),
                              ("PO-2", "Finished product", "FG00010", None, "PO-2", "2026-09-21 12:00:00", "Closed"),
                              ("PO-2-SA", "Subassembly", "SA-TP-50", "PO-2", "PO-2", "2026-09-17 12:00:00", "Closed")],
    "sim_material_issues": [(1, "PO-1-SH", "RM0002", "LOT-BAR-1", 2), (2, "PO-1-SA", "MC-SHAFT", "FL-1-SH", 2),
                            (3, "PO-1-SA", "PP-BRG-1", "LOT-BRG-1", 2), (4, "PO-1", "SA-TP-50", "FL-1-SA", 2),
                            (5, "PO-1", "PP-MOT-1", "LOT-MOT-1", 2), (6, "PO-2-SA", "PP-BRG-1", "LOT-BRG-1", 2),
                            (7, "PO-2", "SA-TP-50", "FL-2-SA", 2), (8, "PO-2", "SA-TP-50", "FL-1-SA", 1),
                            (9, "PO-2", "PP-MOT-1", "LOT-MOT-1", 3)],
    "sim_work_centres": [("CNC-MC01", "CNC turning on CNC Lathe L-01 (MC01)", "MC01"),
                         ("ASSY-FIN", "Final assembly bench", None), ("INSP-FIN", "Final inspection", None)],
    "sim_machines": [("MC01", "CNC Lathe L-01", "CNC lathe")],
    "sim_operation_logs": [(1, "PO-1-SH", 10, "CNC-MC01", "MC01", "2026-09-08 08:00:00", 2, 0),
                           (2, "PO-1-SA", 10, "ASSY-FIN", None, "2026-09-12 08:00:00", 2, 0),
                           (3, "PO-1", 10, "ASSY-FIN", None, "2026-09-15 08:00:00", 2, 0),
                           (4, "PO-1", 20, "INSP-FIN", None, "2026-09-16 08:00:00", 2, 0),
                           (5, "PO-2", 10, "ASSY-FIN", None, "2026-09-20 08:00:00", 3, 0)],
    "sim_inspection_plans": [("IP-1", "Flow at rated speed"), ("IP-2", "Shaft diameter")],
    "sim_inspection_results": [("IR-1", "PO-1", "IP-1", 20, 1, 9.1, "Fail", "2026-09-16 09:00:00", "NC-2", "SN-1-001"),
                               ("IR-2", "PO-1", "IP-1", 20, 2, 12.0, "Pass", "2026-09-16 10:00:00", None, "SN-1-001"),
                               ("IR-3", "PO-1-SH", "IP-2", 10, 1, 24.9, "Fail", "2026-09-08 09:00:00", "NC-1", None),
                               ("IR-4", "PO-2", "IP-1", 20, 1, 12.1, "Pass", "2026-09-20 10:00:00", None, "SN-2-001")],
    "sim_nonconformances": [("NC-1", "PO-1-SH", 10, "MC-SHAFT", "LOT-BAR-1", "CST-01", "Blow hole at cut",
                             "2026-09-08 09:30:00", "Closed"),
                            ("NC-2", "PO-1", 20, "FG00010", None, "TST-01", "Flow below limit",
                             "2026-09-16 09:30:00", "Closed"),
                            ("NC-3", "PO-2", 10, "PP-MOT-1", "LOT-MOT-1", "MOT-01", "Motor noise",
                             "2026-09-20 09:30:00", "Closed")],
    "sim_serials": [("SN-1-001", "PO-1", "FG00010", "Released", "2026-09-16 15:00:00"),
                    ("SN-1-002", "PO-1", "FG00010", "Released", "2026-09-16 15:00:00"),
                    ("SN-2-001", "PO-2", "FG00010", "Released", "2026-09-21 15:00:00"),
                    ("SN-2-002", "PO-2", "FG00010", "Released", "2026-09-21 15:00:00"),
                    ("SN-2-003", "PO-2", "FG00010", "Released", "2026-09-21 15:00:00")],
    "sim_as_built_lines": [("SN-1-001", 1, "Pump head", "SA-TP-50", "FL-1-SA", None),
                           ("SN-1-001", 2, "Motor", "PP-MOT-1", "LOT-MOT-1", "LOT-MOT-1-001")],
    "sim_serial_allocations": [("A1", "SN-1-001", 1, "SHP-1", "INV1"), ("A2", "SN-1-002", 1, "SHP-1", "INV1"),
                               ("A3", "SN-2-001", 2, "SHP-2", "INV2"), ("A4", "SN-2-002", 3, "SHP-3", "INV3"),
                               ("A5", "SN-2-003", 3, None, "INV3")],
    "sim_shipments": [("SHP-1", 1, "2026-09-20 10:00:00", "Delivered"), ("SHP-2", 2, "2026-09-25 10:00:00", "Delivered"),
                      ("SHP-3", 3, "2026-09-26 10:00:00", "In transit")],
    "sim_service_tickets": [("TKT-1", "SN-1-001", 1, "SHP-1", "2026-09-30 10:00:00", "Noise", "High", "CLM-1"),
                            ("TKT-2", "SN-2-002", 3, "SHP-3", "2026-10-02 10:00:00", "Leak", "Medium", None)],
    "sim_warranty_claims": [("CLM-1", "TKT-1", "SN-1-001", 1, "2026-10-01", "Motor noise", "PP-MOT-1", "LOT-MOT-1",
                             "Accepted"),
                            ("CLM-2", None, "SN-2-001", 2, "2026-10-05", "Motor noise", "PP-MOT-1", "LOT-MOT-1",
                             "Accepted"),
                            ("CLM-3", None, "SN-2-002", 3, "2026-10-06", "Seal leak", None, None, "Rejected")],
}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ALL_PUMPS = ["serial:SN-1-001", "serial:SN-1-002", "serial:SN-2-001", "serial:SN-2-002", "serial:SN-2-003"]


class TraceWarehouse:
    """warehouse.run_select_params on the SQLite copy: the same reply, every (sql, params) kept."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        for table, rows in DATA.items():
            self.db.executemany(f"INSERT INTO {table} VALUES ({', '.join(['?'] * len(rows[0]))})", rows)
        self.calls = []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        rows = self.db.execute(sql.replace("%s", "?"), list(params)).fetchmany(max_rows)
        return {"columns": [], "rows": [list(row) for row in rows], "truncated": False}


@pytest.fixture
def wh(monkeypatch):
    fake = TraceWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    kg.clear_cache()
    yield fake
    kg.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def hop(reply, name):
    return next(h for h in reply["hops"] if h["hop"] == name)


def ids(reply, name):
    return [n["id"] for n in hop(reply, name)["items"]]


# ------------------------------------------------------------------ the owner's rule
def test_claim_forward_suspected_lot_supplier_other_pumps_customers(wh):
    reply = graph_trace.forward("claim:CLM-1")
    assert reply["start"]["id"] == "claim:CLM-1" and reply["direction"] == "forward" and reply["period"] is None
    assert ids(reply, "suspected_lot") == ["lot:LOT-MOT-1"]
    assert ids(reply, "lot_supplier") == ["supplier:SUP03"]
    assert hop(reply, "lot_supplier")["items"][0]["label"] == "Supplier 03 - motors and couplings"   # no 'Synthetic'
    assert ids(reply, "used_in") == ["plan:PO-1", "plan:PO-2"]
    assert ids(reply, "other_pumps") == ALL_PUMPS[1:]                  # the claim's own pump left out
    assert ids(reply, "shipments") == ["shipment:SHP-1", "shipment:SHP-2", "shipment:SHP-3"]
    assert hop(reply, "shipments")["totals"] == {"pumps_shipped": 3}  # SN-2-003 has not shipped
    customers = hop(reply, "customers")
    assert customers["count"] == 3 and [n["key"] for n in customers["items"]] == ["1", "2", "3"]
    assert customers["items"][0]["kind"] == "real" and customers["items"][0]["simulated"] is False
    assert ids(reply, "claims") == ["claim:CLM-2", "claim:CLM-3"]     # the other claims on those pumps
    assert ids(reply, "tickets") == ["ticket:TKT-2"]
    links = [(s["hop"], s["link"]) for s in reply["path"]]
    assert links[2:] == [("suspected_lot", "SUSPECTED_LOT"), ("lot_supplier", "SUPPLIED_BY"), ("used_in", "USED_IN"),
                         ("other_pumps", "BUILT"), ("shipments", "SHIPPED_IN"), ("customers", "SHIPPED_TO"),
                         ("tickets", "SERVICE"), ("claims", "WARRANTY")]
    step = next(s for s in reply["path"] if s["hop"] == "other_pumps")
    assert step["sql"] == "down_pumps" and step["from"] == "hop:used_in" and step["count"] == 4
    assert step["ids"] == ALL_PUMPS[1:]


def test_a_claim_without_a_suspected_lot_says_so(wh):
    reply = graph_trace.forward("claim:CLM-3")
    assert hop(reply, "suspected_lot")["count"] == 0 and "names no suspected lot" in " ".join(reply["notes"])
    assert "other_pumps" not in [h["hop"] for h in reply["hops"]]


# ------------------------------------------------------------------ backward
def test_serial_backward_follows_every_order_level_and_the_shared_sub_assembly(wh):
    reply = graph_trace.backward("serial:SN-2-001")
    assert ids(reply, "order") == ["plan:PO-2"]
    assert ids(reply, "orders") == ["plan:PO-1-SA", "plan:PO-1-SH", "plan:PO-2", "plan:PO-2-SA"]   # via FL-1-SA
    assert ids(reply, "supplier_lots") == ["lot:LOT-BAR-1", "lot:LOT-MOT-1", "lot:LOT-BRG-1"]       # by supplier
    suppliers = hop(reply, "suppliers")
    assert [n["key"] for n in suppliers["items"]] == ["SUP01", "SUP03", "SUP04"]
    assert suppliers["totals"] == {"supplier_lots": 3}
    wc = hop(reply, "work_centres")
    assert [n["key"] for n in wc["items"]] == ["ASSY-FIN", "CNC-MC01"] and wc["totals"]["with_machine"] == ["CNC-MC01"]
    assert wc["items"][1]["data"]["machine_id"] == "MC01" and "machine MC01" in wc["items"][1]["sub"]
    assert ids(reply, "ncs") == ["nc:NC-1", "nc:NC-3"]
    assert ids(reply, "failed_checks") == ["inspection:IR-3"]
    assert ids(reply, "inspections") == ["inspection:IR-4"] and hop(reply, "inspections")["totals"] == {"failed": 0}
    assert [s["sql"] for s in reply["path"]][:4] == ["serial_order", "serial_as_built", "serial_inspections",
                                                     "up_orders"]


def test_serial_backward_inspections_failed_first_and_the_as_built_lots(wh):
    reply = graph_trace.backward("serial:SN-1-001")
    checks = hop(reply, "inspections")
    assert [n["key"] for n in checks["items"]] == ["IR-1", "IR-2"] and checks["totals"] == {"failed": 1}
    assert checks["items"][0]["data"]["nc_no"] == "NC-2" and "Flow at rated speed" in checks["items"][0]["sub"]
    built = hop(reply, "as_built")["items"]
    assert [n["id"] for n in built] == ["lot:FL-1-SA", "lot:LOT-MOT-1"]
    motor = built[1]
    assert motor["data"]["role"] == "Motor" and motor["data"]["supplier_id"] == "SUP03"
    assert motor["data"]["component_serial"] == "LOT-MOT-1-001"


def test_claim_and_ticket_backward(wh):
    claim = graph_trace.backward("claim:CLM-1")
    assert ids(claim, "serial") == ["serial:SN-1-001"] and ids(claim, "ticket") == ["ticket:TKT-1"]
    assert ids(claim, "suspected_lot") == ["lot:LOT-MOT-1"] and ids(claim, "lot_supplier") == ["supplier:SUP03"]
    assert ids(claim, "shipment") == ["shipment:SHP-1"] and ids(claim, "customer") == ["customer:1"]
    order = hop(claim, "order")["items"][0]
    assert order["id"] == "plan:PO-1" and order["data"]["released_at"] == "2026-09-16 15:00:00"
    ticket = graph_trace.backward("ticket:TKT-1")
    assert ids(ticket, "serial") == ["serial:SN-1-001"] and ids(ticket, "claim") == ["claim:CLM-1"]
    assert ids(ticket, "suspected_lot") == ["lot:LOT-MOT-1"]
    assert "lot:LOT-MOT-1" in ids(ticket, "as_built")


def test_lot_backward_receipts_inspections_subcontractors_and_a_made_lot(wh):
    bar = graph_trace.backward("lot:LOT-BAR-1")
    assert ids(bar, "supplier") == ["supplier:SUP01"]
    assert ids(bar, "receipts") == ["receipt:GRN-1"] and ids(bar, "incoming") == ["incoming:IQC-1"]
    assert hop(bar, "incoming")["totals"] == {"not_accepted": 0}
    sub = hop(bar, "subcontractors")["items"][0]
    assert sub["id"] == "subcontractor:SUB01" and sub["label"] == "Heat Treater 01 - stress relief"
    made = graph_trace.backward("lot:FL-1-SA")
    assert ids(made, "made_by") == ["plan:PO-1-SA"]
    assert ids(made, "orders") == ["plan:PO-1-SA", "plan:PO-1-SH"]
    assert ids(made, "supplier_lots") == ["lot:LOT-BAR-1", "lot:LOT-BRG-1"]


def test_order_and_nc_backward(wh):
    plan = graph_trace.backward("plan:PO-1-SA")
    assert ids(plan, "parent") == ["plan:PO-1"] and ids(plan, "orders") == ["plan:PO-1-SA", "plan:PO-1-SH"]
    assert graph_trace.backward("order:PO-1-SA")["start"]["id"] == "plan:PO-1-SA"       # the alias
    nc = graph_trace.backward("nc:NC-1")
    assert ids(nc, "order") == ["plan:PO-1-SH"] and ids(nc, "work_centre") == ["work_centre:CNC-MC01"]
    assert ids(nc, "checks") == ["inspection:IR-3"]
    assert ids(nc, "lot") == ["lot:LOT-BAR-1"] and ids(nc, "lot_supplier") == ["supplier:SUP01"]
    assert ids(nc, "suppliers") == ["supplier:SUP01"]


def test_supplier_and_work_centre_backward_in_a_period(wh):
    sup = graph_trace.backward("supplier:SUP01", date_from="2026-09", date_to="2026-09")
    assert sup["period"] == {"from": "2026-09-01", "to": "2026-09-30", "default": False}
    assert ids(sup, "lots") == ["lot:LOT-BAR-1"] and ids(sup, "receipts") == ["receipt:GRN-1"]
    assert ids(sup, "incoming") == ["incoming:IQC-1"]
    wc = graph_trace.backward("wc:CNC-MC01")
    assert wc["period"] == {"from": "2026-08-10", "to": "2026-09-08", "default": True}   # 30 days to its newest run
    assert ids(wc, "machine") == ["machine:MC01"] and ids(wc, "orders") == ["plan:PO-1-SH"]
    assert ids(wc, "supplier_lots") == ["lot:LOT-BAR-1"] and ids(wc, "suppliers") == ["supplier:SUP01"]
    assert any("Period:" in note for note in wc["notes"])
    assert "machine" not in [h["hop"] for h in graph_trace.backward("work_centre:ASSY-FIN")["hops"]]  # no machine


# ------------------------------------------------------------------ forward
def test_lot_forward_reaches_both_trees_through_the_shared_lot(wh):
    bar = graph_trace.forward("lot:LOT-BAR-1")
    assert ids(bar, "used_in") == ["plan:PO-1", "plan:PO-1-SA", "plan:PO-1-SH", "plan:PO-2"]
    assert ids(bar, "pumps") == ALL_PUMPS
    assert ids(bar, "ncs") == ["nc:NC-1"]
    assert hop(bar, "customers")["count"] == 3 and hop(bar, "customers")["totals"] == {"pumps_shipped": 4}
    motor = graph_trace.forward("lot:LOT-MOT-1")
    assert ids(motor, "suspected_in") == ["claim:CLM-1", "claim:CLM-2"]
    assert ids(motor, "claims") == ["claim:CLM-1", "claim:CLM-2", "claim:CLM-3"]
    first = hop(motor, "customers")["items"][0]
    assert first["key"] == "1" and first["data"]["pumps"] == 2 and first["label"].startswith("Aurora")


def test_serial_order_nc_ticket_forward(wh):
    serial = graph_trace.forward("serial:SN-1-001")
    assert [h["hop"] for h in serial["hops"]] == ["shipment", "customer", "tickets", "claims"]
    assert ids(serial, "shipment") == ["shipment:SHP-1"] and ids(serial, "claims") == ["claim:CLM-1"]
    plan = graph_trace.forward("plan:PO-1-SA")
    assert ids(plan, "used_in") == ["plan:PO-1", "plan:PO-1-SA", "plan:PO-2"] and ids(plan, "pumps") == ALL_PUMPS
    finished = graph_trace.forward("plan:PO-2")                       # a finished order: its own pumps
    assert ids(finished, "pumps") == ALL_PUMPS[2:]
    nc = graph_trace.forward("nc:NC-3")
    assert ids(nc, "order") == ["plan:PO-2"] and ids(nc, "pumps") == ALL_PUMPS[2:]
    ticket = graph_trace.forward("ticket:TKT-1")
    assert ids(ticket, "claim") == ["claim:CLM-1"] and ids(ticket, "other_pumps") == ALL_PUMPS[1:]


def test_supplier_and_work_centre_forward(wh):
    motors = graph_trace.forward("supplier:SUP03")                     # default: 30 days to its newest lot
    assert motors["period"] == {"from": "2026-08-12", "to": "2026-09-10", "default": True}
    assert ids(motors, "lots") == ["lot:LOT-MOT-1"] and ids(motors, "pumps") == ALL_PUMPS
    assert hop(motors, "ncs")["count"] == 0                            # NC-3 is detected on 20-Sep
    sep = graph_trace.forward("supplier:SUP03", date_from="2026-09-01", date_to="2026-10-31")
    assert ids(sep, "ncs") == ["nc:NC-3"]
    assert hop(sep, "ncs")["totals"] == {"top_defects": [{"defect_code": "MOT-01", "count": 1}]}
    assert ids(sep, "suspected_in") == ["claim:CLM-1", "claim:CLM-2"]
    wc = graph_trace.forward("work_centre:CNC-MC01", date_from="2026-09-08", date_to="2026-09-08")
    assert ids(wc, "orders") == ["plan:PO-1-SH"] and ids(wc, "ncs") == ["nc:NC-1"]
    assert ids(wc, "pumps") == ALL_PUMPS                              # what the shaft order made went into both
    assembly = graph_trace.forward("work_centre:ASSY-FIN", date_from="2026-09-20", date_to="2026-09-20")
    assert ids(assembly, "orders") == ["plan:PO-2"] and ids(assembly, "pumps") == ALL_PUMPS[2:]  # its own pumps
    assert hop(assembly, "ncs")["count"] == 1


# ------------------------------------------------------------------ grouping: a count, the first page, expand
def test_a_big_hop_is_a_group_with_its_first_page_and_how_to_expand_it(wh):
    reply = graph_trace.forward("claim:CLM-1", limit=2)
    pumps = hop(reply, "other_pumps")
    assert pumps["count"] == 4 and pumps["shown"] == 2 and pumps["has_more"] is True
    assert [n["id"] for n in pumps["items"]] == ALL_PUMPS[1:3]
    assert pumps["group"] == {"id": "group:forward:claim:CLM-1:other_pumps", "type": "serial", "label": "4 pumps",
                              "count": 4, "simulated": True}
    expand = pumps["expand"]
    assert expand["hop"] == "other_pumps" and expand["offset"] == 2 and expand["limit"] == 2
    assert expand["parent"] == "hop:used_in" and expand["parent_ids"] == ["plan:PO-1", "plan:PO-2"]
    assert expand["url"] == ("/api/graph/trace?start=claim%3ACLM-1&direction=forward&hop=other_pumps&offset=2"
                             "&limit=2")
    more = graph_trace.forward("claim:CLM-1", hop="other_pumps", offset=2, limit=2)
    assert [h["hop"] for h in more["hops"]] == ["other_pumps"] and len(more["path"]) == 1
    page = more["hops"][0]
    assert [n["id"] for n in page["items"]] == ALL_PUMPS[3:] and page["has_more"] is False
    assert page["expand"]["offset"] is None and page["step"] == pumps["step"]
    past = graph_trace.forward("claim:CLM-1", hop="other_pumps", offset=40, limit=2)["hops"][0]
    assert past["count"] == 4 and past["items"] == [] and past["has_more"] is False   # past the end: still counted


def test_every_reply_has_its_path_and_summary(wh):
    for start in ("serial:SN-1-001", "lot:LOT-BAR-1", "supplier:SUP01", "work_centre:CNC-MC01", "plan:PO-1",
                  "claim:CLM-1", "ticket:TKT-2", "nc:NC-2"):
        for direction in graph_trace.DIRECTIONS:
            reply = graph_trace.trace(start, direction)
            assert len(reply["path"]) == len(reply["hops"]) > 0, (start, direction)
            assert [s["step"] for s in reply["path"]] == list(range(1, len(reply["hops"]) + 1))
            assert all(s["sql"] and s["via"] and s["link"] for s in reply["path"])
            assert set(reply["summary"]["counts"]) == {h["hop"] for h in reply["hops"]}
            assert reply["as_of"] == "2026-10-06"
            text = " ".join([reply["summary"]["text"], *reply["notes"]] + [n["label"] + n["sub"] for h in
                            reply["hops"] for n in h["items"]]).lower()
            assert not re.search(r"\b(simulated|synthetic|demo)\b", text), (start, direction)
            assert all(n["simulated"] is (n["type"] != "customer") for h in reply["hops"] for n in h["items"])


def test_every_sql_is_fixed_and_reads_only_the_trace_tables(wh):
    for start in ("serial:SN-1-001", "lot:LOT-BAR-1", "supplier:SUP01", "work_centre:CNC-MC01", "plan:PO-1",
                  "claim:CLM-1", "ticket:TKT-1", "nc:NC-1"):
        for direction in graph_trace.DIRECTIONS:
            graph_trace.trace(start, direction)
    for kind in graph_trace.RANK_KINDS:
        for measure in graph_trace.MEASURES:
            graph_trace.rank(kind, measure)
    for sql, params in wh.calls:
        assert set(re.findall(r"\b((?:sim|dim)_\w+)", sql)) <= graph_trace.TABLES, sql
        assert "CLM-1" not in sql and "SN-1-001" not in sql                # every value a driver parameter
        if "sim_inspection_results" in sql:                                 # 2.15 M rows: an index lookup only
            assert re.search(r"ir\.(serial_no|order_no) = (%s|ord\.order_no)", sql), sql


def test_an_order_and_a_lot_say_what_they_are_of():
    """23-Dec: orders of three levels and lots bought or made here were all one name."""
    def order(level):
        return graph_trace.plan_node({"order_no": "PO-1", "order_level": level, "item_code": "X"})

    assert [order(level)["type_name"] for level in ("Finished product", "Subassembly", "Machined component", None)] == [
        "Product order", "Assembly order", "Machined part order", "Production order"]
    assert order("Subassembly")["sub"].startswith("Assembly · X")
    names = {kind: graph_trace.lot_node({"lot_no": "L1", "item_code": "X", "lot_kind": kind})["type_name"]
             for kind in ("Supplier delivery", "Production receipt", None)}
    assert names == {"Supplier delivery": "Supplier lot", "Production receipt": "In-house lot", None: "Material lot"}


# ------------------------------------------------------------------ ranking
def test_rank_suppliers_work_centres_lots_defects_items(wh):
    sup = graph_trace.rank("supplier", "nc", "2026-09-01", "2026-09-30")
    assert [(i["node"]["id"], i["count"]) for i in sup["items"]] == [("supplier:SUP01", 1), ("supplier:SUP03", 1)]
    assert sup["measured"] == 3 and sup["unlinked"] == 1 and sup["count"] == 2 and sup["has_more"] is False
    assert sup["items"][0]["share"] == 33.3 and sup["items"][0]["rank"] == 1
    assert sup["path"][0]["sql"] == "rank_supplier_nc" and sup["period"] == {"from": "2026-09-01", "to": "2026-09-30"}
    claims = graph_trace.rank("supplier", "claim")
    assert [(i["node"]["key"], i["count"]) for i in claims["items"]] == [("SUP03", 2)] and claims["unlinked"] == 1
    wc = graph_trace.rank("work_centre", "claim")
    assert [(i["node"]["key"], i["count"]) for i in wc["items"]] == [("ASSY-FIN", 3), ("CNC-MC01", 1),
                                                                      ("INSP-FIN", 1)]
    by_nc = graph_trace.rank("work_centre", "nc")
    assert [i["node"]["key"] for i in by_nc["items"]] == ["ASSY-FIN", "CNC-MC01", "INSP-FIN"]
    assert by_nc["items"][1]["node"]["data"]["machine_id"] == "MC01"
    lots = graph_trace.rank("lot", "claim")
    assert lots["items"][0]["node"]["id"] == "lot:LOT-MOT-1" and lots["items"][0]["node"]["data"]["supplier_id"] == \
        "SUP03"
    defects = graph_trace.rank("defect", "nc", limit=2)
    assert [i["node"]["id"] for i in defects["items"]] == ["defect:CST-01", "defect:MOT-01"]
    assert defects["has_more"] is True and defects["count"] == 3
    page = graph_trace.rank("defect", "nc", offset=2, limit=2)
    assert [i["rank"] for i in page["items"]] == [3] and page["has_more"] is False
    items = graph_trace.rank("item", "claim", "2026-10")
    top = items["items"][0]
    assert (top["node"]["item_kind"], top["node"]["type_name"]) == ("purchased_part", "Purchased part")     # 23-Dec
    assert top["node"]["sub"].startswith("Purchased part · ")
    assert top["node"]["id"] == "item:PP-MOT-1" and top["count"] == 2 and top["node"]["data"]["suppliers"] == \
        ["supplier:SUP03"]
    assert graph_trace.rank("defect", "nc", "2027-01-01")["items"] == []
    year = graph_trace.rank("defect", "nc", "2026", "2026")                  # a whole year
    assert year["period"] == {"from": "2026-01-01", "to": "2026-12-31"} and year["count"] == 3


# ------------------------------------------------------------------ bad input, unknown ids
@pytest.mark.parametrize("start, direction, options, words", [
    ("", "backward", {}, "Start the trace"),
    ("foo:1", "backward", {}, "Start the trace"),
    ("claim:", "backward", {}, "letters, digits"),
    ("claim:CLM 1; DROP", "backward", {}, "letters, digits"),
    ("claim:CLM-1", "sideways", {}, "direction=backward"),
    ("claim:CLM-1", "forward", {"hop": "nope"}, "No hop 'nope'"),
    ("claim:CLM-1", "forward", {"offset": 10}, "Give hop="),
    ("claim:CLM-1", "forward", {"limit": 500}, "limit must be between"),
    ("supplier:SUP01", "forward", {"date_from": "2026-13"}, "is not a day"),
    ("supplier:SUP01", "forward", {"date_from": "2026-10-01", "date_to": "2026-09-01"}, "after its to day"),
])
def test_bad_input_is_bad_request(wh, start, direction, options, words):
    with pytest.raises(kg.BadRequest, match=re.escape(words)):
        graph_trace.trace(start, direction, **options)


def test_unknown_ids_are_not_found(wh):
    for start in ("claim:CLM-404", "serial:SN-404", "lot:LOT-404", "supplier:SUP99", "work_centre:XYZ", "plan:PO-404",
                  "ticket:TKT-404", "nc:NC-404"):
        with pytest.raises(kg.NotFound):
            graph_trace.backward(start)
    with pytest.raises(kg.BadRequest, match="kind"):
        graph_trace.rank("customer", "nc")
    with pytest.raises(kg.BadRequest, match="measure"):
        graph_trace.rank("supplier", "visits")


# ------------------------------------------------------------------ the API
def test_api_trace_and_rank(wh, signed_in):
    got = api_get(signed_in, "api_graph_trace", data={"start": "claim:CLM-1", "direction": "forward", "limit": "2"})
    assert got.status_code == 200
    reply = got.json()
    assert hop(reply, "other_pumps")["count"] == 4 and hop(reply, "other_pumps")["has_more"] is True
    more = api_get(signed_in, "api_graph_trace", data={"start": "claim:CLM-1", "direction": "forward",
                                                         "hop": "other_pumps", "offset": "2", "limit": "2"}).json()
    assert [n["id"] for n in more["hops"][0]["items"]] == ALL_PUMPS[3:]
    period = api_get(signed_in, "api_graph_trace", data={"start": "supplier:SUP03", "direction": "forward",
                                                           "from": "2026-09-01", "to": "2026-10-31"}).json()
    assert period["period"]["default"] is False and ids(period, "ncs") == ["nc:NC-3"]
    rank = api_get(signed_in, "api_graph_trace_rank", data={"kind": "supplier", "measure": "claim"})
    assert rank.status_code == 200 and rank.json()["items"][0]["node"]["id"] == "supplier:SUP03"


def test_api_errors_are_json_400_404_503_never_500(wh, signed_in, monkeypatch):
    bad = api_get(signed_in, "api_graph_trace", data={"start": "foo:1", "direction": "forward"})
    assert bad.status_code == 400 and "Start the trace" in bad.json()["detail"]
    missing = api_get(signed_in, "api_graph_trace", data={"start": "claim:CLM-404", "direction": "backward"})
    assert missing.status_code == 404 and "CLM-404" in missing.json()["detail"]
    assert api_get(signed_in, "api_graph_trace_rank", data={"kind": "x", "measure": "nc"}).status_code == 400

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("Cannot connect")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    kg.clear_cache()
    for name, data in (("api_graph_trace", {"start": "claim:CLM-1", "direction": "forward"}),
                       ("api_graph_trace_rank", {"kind": "supplier", "measure": "nc"})):
        got = api_get(signed_in, name, data=data)
        assert got.status_code == 503 and got.json()["detail"] == kg.MYSQL_DOWN


def test_api_needs_sign_in_and_get(wh, client, user):
    from django.urls import reverse
    got = api_get(client, "api_graph_trace", data={"start": "claim:CLM-1", "direction": "forward"})
    assert got.status_code == 401 and got.json()["detail"] == "Please sign in."
    assert api_get(client, "api_graph_trace_rank", data={"kind": "lot", "measure": "nc"}).status_code == 401
    assert not wh.calls                                                  # nothing read without a sign-in
    client.force_login(user)
    assert client.post(reverse("api_graph_trace")).status_code == 405   # GET only
    assert client.post(reverse("api_graph_trace_rank")).status_code == 405


# ------------------------------------------------------------------ 19-Dec (step 3): find an id, no "False" in a line
def test_find_gives_the_ids_that_start_with_the_text_per_type(wh):
    got = graph_trace.find("sn-1")
    assert [n["id"] for n in got["results"]] == ["serial:SN-1-001", "serial:SN-1-002"]
    assert got["counts"] == {"serial": 2} and got["q"] == "sn-1" and got["type"] == ""
    node = got["results"][0]
    assert node["type_name"] == "Pump serial" and node["sub"] == "FG00010 · Released" and node["stage"] == "serial"
    assert [n["id"] for n in graph_trace.find("PO-1")["results"]] == ["plan:PO-1", "plan:PO-1-SA", "plan:PO-1-SH"]
    assert [n["id"] for n in graph_trace.find("LOT-")["results"]] == ["lot:LOT-BAR-1", "lot:LOT-BRG-1", "lot:LOT-MOT-1"]
    assert [n["id"] for n in graph_trace.find("CLM")["results"]] == ["claim:CLM-1", "claim:CLM-2", "claim:CLM-3"]
    assert [n["id"] for n in graph_trace.find("TKT-2")["results"]] == ["ticket:TKT-2"]
    assert [n["id"] for n in graph_trace.find("NC-3")["results"]] == ["nc:NC-3"]
    assert graph_trace.find("ZZZ-9")["results"] == []


def test_find_reads_suppliers_and_work_centres_by_name_too(wh):
    got = graph_trace.find("motor")
    assert [n["id"] for n in got["results"]] == ["supplier:SUP03"]
    assert got["results"][0]["label"] == "Supplier 03 - motors and couplings"            # no 'Synthetic' head
    assert [n["id"] for n in graph_trace.find("final")["results"]] == ["work_centre:ASSY-FIN", "work_centre:INSP-FIN"]
    wc = graph_trace.find("CNC")["results"]
    assert [n["id"] for n in wc] == ["work_centre:CNC-MC01"] and wc[0]["sub"].endswith("machine MC01")
    assert "synthetic" not in str(graph_trace.find("sup")).lower()


def test_find_is_one_fixed_sql_with_the_text_as_a_parameter(wh):
    graph_trace.find("SN-1")
    assert len(wh.calls) == 1
    sql, params = wh.calls[0]
    assert "SN-1" not in sql and "SN-1%" in params and "%SN-1%" in params           # prefix ids, a part of a name
    assert sql.count("UNION ALL") == len(graph_trace.FIND_PARTS) - 1
    assert set(re.findall(r"\bsim_\w+", sql)) <= graph_trace.TABLES
    graph_trace.find("SN-1")                                                          # kept: no second read
    assert len(wh.calls) == 1


def test_find_with_a_type_head_reads_only_that_type(wh):
    got = graph_trace.find("claim:CLM")
    assert got["type"] == "claim" and got["q"] == "CLM" and {n["type"] for n in got["results"]} == {"claim"}
    assert "sim_warranty_claims" in wh.calls[-1][0] and "sim_serials" not in wh.calls[-1][0]
    assert [n["id"] for n in graph_trace.find("wc:ASSY")["results"]] == ["work_centre:ASSY-FIN"]
    assert graph_trace.find("order:PO-2")["type"] == "plan"


def test_find_exact_id_comes_first_and_limit(wh):
    got = graph_trace.find("SUP01")
    assert got["results"][0]["id"] == "supplier:SUP01"
    assert len(graph_trace.find("SN-", limit="2")["results"]) == 2
    assert len(graph_trace.find("SN-", limit="10")["results"]) == 5
    with pytest.raises(kg.BadRequest, match="limit"):                                 # at most FIND_PAGE a type
        graph_trace.find("SN-", limit="99")


def test_find_short_text_reads_nothing_and_bad_text_is_a_bad_request(wh):
    got = graph_trace.find(" S ")
    assert got["results"] == [] and "SN-" in got["hint"] and not wh.calls
    for text in ("x%y", "SN_1", "LOT'1", "a" * 41):
        with pytest.raises(kg.BadRequest, match="letters, digits"):
            graph_trace.find(text)
    with pytest.raises(kg.BadRequest, match="No record type"):
        graph_trace.find("pump:SN-1")
    assert not wh.calls


def test_api_find(wh, signed_in, client, monkeypatch):
    got = api_get(signed_in, "api_graph_trace_find", data={"q": "CLM-"})
    assert got.status_code == 200 and [n["key"] for n in got.json()["results"]] == ["CLM-1", "CLM-2", "CLM-3"]
    bad = api_get(signed_in, "api_graph_trace_find", data={"q": "x%y"})
    assert bad.status_code == 400 and "letters, digits" in bad.json()["detail"]

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("Cannot connect")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    kg.clear_cache()
    gone = api_get(signed_in, "api_graph_trace_find", data={"q": "CLM-"})
    assert gone.status_code == 503 and gone.json()["detail"] == kg.MYSQL_DOWN
    signed_in.logout()
    assert api_get(signed_in, "api_graph_trace_find", data={"q": "CLM-"}).status_code == 401


def test_a_missing_count_never_shows_false_in_a_line(wh):
    reply = graph_trace.forward("claim:CLM-1")
    assert hop(reply, "lot_supplier")["items"][0]["sub"] == "SUP03"
    assert "False" not in str([n["sub"] for h in reply["hops"] for n in h["items"]])
    assert graph_trace.rank("supplier", "claim")["items"][0]["node"]["sub"] == "SUP03"
    back = graph_trace.backward("serial:SN-1-001")
    assert "False" not in str([n["sub"] for h in back["hops"] for n in h["items"]])
    assert graph_trace._join("a", None, "", False, 0, "b") == "a · 0 · b"


# ------------------------------------------------------------------ the cache: a new data load, pruning
@pytest.fixture
def data_check(monkeypatch):
    """The data-version check switched on, with a fake version the test changes."""
    monkeypatch.setattr(kg, "DATA_CHECK_SECONDS", 60)
    monkeypatch.setattr(kg, "_data", {"checked": None, "version": None, "generation": 0})
    state = {"version": ("150", "2026-12-18 13:09:53", "2026-12-18 16:33:03"), "reads": 0}

    def version():
        state["reads"] += 1
        return state["version"]
    monkeypatch.setattr(kg, "data_version", version)
    return state


def test_a_new_data_load_clears_every_graph_cache(wh, data_check, monkeypatch):
    cleared = []
    monkeypatch.setattr(graph_bom, "clear_cache", lambda: cleared.append("bom"))
    clock = {"now": 1000.0}
    monkeypatch.setattr(kg.time, "monotonic", lambda: clock["now"])
    assert kg.check_data_version() == 0 and data_check["reads"] == 1               # the first read: the baseline
    first = graph_trace.forward("claim:CLM-1")
    calls = len(wh.calls)
    clock["now"] = 1030.0
    graph_trace.forward("claim:CLM-1")
    assert len(wh.calls) == calls and data_check["reads"] == 1                     # kept; within a minute: no read
    clock["now"] = 1061.0
    assert kg.check_data_version() == 0 and data_check["reads"] == 2               # same version: nothing cleared
    assert any(k[1] == "trace" for k in kg._cache)
    data_check["version"] = ("150", "2026-12-19 10:00:00", "2026-12-19 10:05:00")    # a generator re-created tables
    clock["now"] = 1122.0
    assert kg.check_data_version() == 1 and cleared == ["bom"]
    assert not kg._cache                                                             # graph / lifecycle / guided / trace
    assert graph_trace.forward("claim:CLM-1") == first and len(wh.calls) > calls     # read again
    data_check["version"] = None                                                     # MySQL down: no change, no clear
    clock["now"] = 1200.0
    assert kg.check_data_version() == 1 and kg._cache


def test_cached_reads_check_the_data_version_once_a_minute(wh, data_check, monkeypatch):
    clock = {"now": 5000.0}
    monkeypatch.setattr(kg.time, "monotonic", lambda: clock["now"])
    graph_trace.backward("serial:SN-1-001")
    graph_trace.forward("serial:SN-1-001")
    assert data_check["reads"] == 1
    clock["now"] += 61
    data_check["version"] = ("151", "x", "y")
    graph_trace.forward("serial:SN-1-001")                                           # its _cached() saw the change
    assert data_check["reads"] == 2 and kg._data["generation"] == 1


def test_data_version_reads_information_schema_and_never_raises(monkeypatch):
    seen = []

    def fake(sql, params=(), max_rows=500):
        seen.append((sql, tuple(params)))
        return {"columns": [], "rows": [[150, datetime.datetime(2026, 12, 18, 13, 9, 53), None]], "truncated": False}
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    assert kg.data_version() == ("150", "2026-12-18 13:09:53", "None")
    assert seen == [(kg.DATA_VERSION_SQL, (warehouse.database_name(),))]
    assert "information_schema.tables" in kg.DATA_VERSION_SQL
    assert "CURDATE()" in kg.DATA_VERSION_SQL                            # 24-Dec: MySQL's new day is a new version

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    assert kg.data_version() is None


def test_the_cache_keeps_the_newest_entries_with_no_time_limit(monkeypatch):
    """24-Dec: no expiry any more (kept until a restart or a new data load); past CACHE_MAX the oldest go first."""
    kg.clear_cache()
    clock = {"now": 10_000.0}
    monkeypatch.setattr(kg.time, "monotonic", lambda: clock["now"])
    for n in range(4):
        kg._cached(("old", n), lambda: n)
    clock["now"] += 24 * 3600
    kg._cached(("new", 1), lambda: 1)
    assert [k[1:] for k in kg._cache] == [("old", 0), ("old", 1), ("old", 2), ("old", 3), ("new", 1)]
    monkeypatch.setattr(kg, "CACHE_MAX", 3)
    for n in range(6):
        clock["now"] += 1
        kg._cached(("fresh", n), lambda: n)
    assert len(kg._cache) == 3 and {k[1:] for k in kg._cache} == {("fresh", 3), ("fresh", 4), ("fresh", 5)}
    kg.clear_cache()


def test_graph_trace_clear_cache_forgets_only_trace_entries(wh):
    graph_trace.forward("claim:CLM-1")
    kg._cached(("other",), lambda: 1)
    graph_trace.clear_cache()
    assert [k[1] for k in kg._cache] == ["other"]


# ------------------------------------------------------------------ the Actual fix of the guided chain
def test_the_guided_actual_card_is_its_own_node(monkeypatch):
    from portal.tests import test_graph_bom as tgb
    from portal.tests import test_graph_guided as tgg
    fake = tgg.guided_warehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])
    tgb.use_bom(monkeypatch, tgb.fake_bom(tgb.ITEMS, tgb.HEADERS, tgb.LINES, tgb.PLANNING, tgb.SUPPLIERS,
                                          tgb.SUBCONTRACTORS), tgb.PRODUCT_IDS)
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: tgg.ALL)
    monkeypatch.setattr(graph_guided, "tables", lambda: tgg.ALL)
    kg.clear_cache()
    try:
        reply = graph_guided.lifecycle(["plan:PO-1-SH"])
        assert reply["next_band"] == "ACTUAL" and all(e["source"] != e["target"] for e in reply["edges"])
        assert reply["edges"][0]["target"] == "actual:PO-1-SH"
        assert graph_guided.lifecycle(["plan:PO-1-SH", "actual:PO-1-SH"])["node"]["id"] == "actual:PO-1-SH"
    finally:
        kg.clear_cache()
        graph_bom.clear_cache()
