"""The guided Lifecycle chain of the Knowledge graph (17-Dec, graph_guided.py + /api/graph/lifecycle): the ten fixed
stages customer -> RFQ -> sales person -> category -> product -> BOM part -> raw material / supplier -> pre-plan ->
actual -> shipment, ONE band under the top card (the next stage) or a reason, only related information (customer A's
RFQ never shows customer B's shipments), the steps in order and each a card of the band before it (400), unknown
keys (404), and the reply's lifecycle fields (stages, stage_index, next_band, reason, top_facts, plan_facts).

The sales dimensions are test_graph_path.py's small SQLite copy of ss_gold, the simulated tables are added here, the
BOM is test_graph_bom.py's fake. No live database, no AI call.
Run with:  python -m pytest -q portal/tests/test_graph_guided.py
"""
import datetime

import pytest

from portal import graph_bom, graph_guided, graph_lifecycle
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_bom import (HEADERS, ITEMS, LINES, PLANNING, PRODUCT_IDS, SUBCONTRACTORS, SUPPLIERS,
                                         fake_bom, use_bom)
from portal.tests.test_graph_path import SqliteWarehouse
from portal.tests.test_views_ask import api_get

pytestmark = pytest.mark.django_db

SCHEMA = """
CREATE TABLE sim_rfqs (rfq_no TEXT, rfq_line_no INTEGER, customer_id INTEGER, sales_person_id INTEGER,
    product_id INTEGER, product_code TEXT, category TEXT, qty REAL, enquiry_date TEXT, quote_no TEXT, quote_date TEXT,
    quoted_unit_price_inr REAL, estimated_unit_cost_inr REAL, cost_basis TEXT, quoted_margin_pct REAL, status TEXT,
    lost_reason TEXT, decision_date TEXT, so_number INTEGER, sales_order_line_id INTEGER, source TEXT, synthetic TEXT);
CREATE TABLE sim_customer_payments (invoice_number TEXT, customer_id INTEGER, invoice_date TEXT,
    invoice_amount_inr REAL, payment_terms TEXT, due_date TEXT, paid_date TEXT, paid_amount_inr REAL,
    days_late INTEGER, status TEXT, source TEXT, synthetic TEXT);
CREATE TABLE sim_production_orders (order_no TEXT, order_level TEXT, item_code TEXT, parent_order_no TEXT,
    top_order_no TEXT, planned_qty INTEGER, good_qty INTEGER, scrap_qty INTEGER, planned_start TEXT,
    planned_finish TEXT, actual_start TEXT, actual_finish TEXT, status TEXT, order_date TEXT,
    planned_material_cost_inr REAL, actual_material_cost_inr REAL);
CREATE TABLE sim_order_requirements (order_no TEXT, component_item_code TEXT, required_qty REAL);
CREATE TABLE sim_material_issues (order_no TEXT, item_code TEXT, qty REAL);
CREATE TABLE sim_serials (serial_no TEXT, order_no TEXT, item_code TEXT, status TEXT, assembled_at TEXT,
    released_at TEXT, run_test_result TEXT, final_inspection_result TEXT);
CREATE TABLE sim_shipments (shipment_no TEXT, invoice_number TEXT, invoice_date TEXT, customer_id INTEGER,
    sale_type TEXT, total_units INTEGER, serial_units INTEGER, status TEXT, shipped_at TEXT, delivered_at TEXT,
    promised_date TEXT, on_time TEXT, days_late INTEGER, carrier TEXT);
CREATE TABLE sim_serial_allocations (allocation_id TEXT, invoice_line_id INTEGER, invoice_number TEXT,
    so_number INTEGER, so_date TEXT, customer_id INTEGER, product_code TEXT, serial_no TEXT, qty INTEGER,
    shipment_no TEXT);
CREATE TABLE sim_service_tickets (ticket_no TEXT, serial_no TEXT, product_code TEXT, customer_id INTEGER,
    shipment_no TEXT, invoice_number TEXT, opened_at TEXT, channel TEXT, category TEXT, severity TEXT,
    first_response_hours REAL, visit_required TEXT, visit_date TEXT, closed_at TEXT, resolution TEXT,
    in_warranty TEXT, claim_no TEXT, source TEXT, synthetic TEXT);
CREATE TABLE sim_warranty_claims (claim_no TEXT, ticket_no TEXT, serial_no TEXT, product_code TEXT,
    customer_id INTEGER, claim_date TEXT, failure_mode TEXT, suspected_item_code TEXT, suspected_lot_no TEXT,
    decision TEXT, reject_reason TEXT, repair_action TEXT, claim_cost_inr REAL, return_id TEXT, source TEXT,
    synthetic TEXT);
CREATE TABLE sim_service_visits (visit_no TEXT, serial_no TEXT, product_code TEXT, customer_id INTEGER,
    shipment_no TEXT, invoice_number TEXT, visit_type TEXT, status TEXT, visit_date TEXT, engineer TEXT, result TEXT,
    running_hours INTEGER, next_due_date TEXT, ticket_no TEXT, in_warranty TEXT, source TEXT, synthetic TEXT);
CREATE TABLE sim_warranty_terms (family_code TEXT, category TEXT, warranty_months INTEGER, starts_from TEXT,
    source TEXT, synthetic TEXT);
CREATE TABLE sim_product_variants (product_code TEXT, family_code TEXT, product_id INTEGER, series TEXT,
    power_kw REAL);
"""


def _rfq(no, line, customer, person, product, code, category, qty, price, status, so=None, decided="2025-06-01",
         reason=None):
    return (no, line, customer, person, product, code, category, qty, "2025-05-20", f"Q-{no}", "2025-05-25", price,
            price * 0.7, "Assumed margin by category", 30.0, status, reason, decided, so, None, "test", "Y")


RFQS = [_rfq("RFQ-0001", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 10, 100, "Won", 501),
        _rfq("RFQ-0001", 2, 1, 5, 20, "FG00020", "Hydraulic motors", 5, 100, "Won", 501),
        _rfq("RFQ-0001", 3, 1, 5, 30, "FG00030", "GCI", 2, 300, "Won", 501),
        _rfq("RFQ-0002", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 3, 100, "Lost", decided="2025-08-01",
             reason="Price"),
        _rfq("RFQ-0003", 1, 2, 5, 10, "FG00010", "Trochoid pumps", 9, 100, "Won", 502, "2026-07-20"),
        _rfq("RFQ-0004", 1, 1, 6, 11, "FG00011", "Trochoid pumps", 7, 200, "Won", 503, "2026-04-01"),
        _rfq("RFQ-0005", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 1, 100, "Won", 504, "2026-09-01"),
        _rfq("RFQ-0006", 1, 3, 6, 30, "FG00030", "GCI", 4, 300, "Won", 505, "2026-10-01")]   # GCI only: no BOM


def _order(no, level, item, parent, top, planned, good, scrap, start, finish, actual_start, actual_finish):
    return (no, level, item, parent, top, planned, good, scrap, start, finish, actual_start, actual_finish, "Closed",
            start[:10], 1000.0, 1100.0)


ORDERS = [
    _order("PO-1", "Finished product", "FG00010", None, "PO-1", 3, 3, 0, "2025-05-10 08:00:00", "2025-05-12 17:00:00",
           "2025-05-10 09:00:00", "2025-05-14 12:00:00"),
    _order("PO-1-SA", "Subassembly", "SA-TP-50", "PO-1", "PO-1", 3, 3, 0, "2025-05-08 08:00:00",
           "2025-05-09 17:00:00", "2025-05-08 08:00:00", "2025-05-09 17:00:00"),
    _order("PO-1-SH", "Machined component", "MC-SHAFT-RM0002", "PO-1-SA", "PO-1", 3, 3, 1, "2025-05-05 08:00:00",
           "2025-05-06 17:00:00", "2025-05-05 10:00:00", "2025-05-07 12:00:00"),
    _order("PO-1-RT", "Machined component", "MC-ROTOR-50", "PO-1-SA", "PO-1", 3, 3, 0, "2025-05-05 08:00:00",
           "2025-05-06 17:00:00", "2025-05-05 08:00:00", "2025-05-06 17:00:00"),
    _order("PO-2", "Finished product", "FG00010", None, "PO-2", 1, 1, 0, "2026-07-01 08:00:00", "2026-07-03 17:00:00",
           "2026-07-01 08:00:00", "2026-07-03 17:00:00"),
    _order("PO-2-SA", "Subassembly", "SA-TP-50", "PO-2", "PO-2", 1, 1, 0, "2026-06-28 08:00:00",
           "2026-06-29 17:00:00", "2026-06-28 08:00:00", "2026-06-29 17:00:00"),
    _order("PO-2-SH", "Machined component", "MC-SHAFT-RM0002", "PO-2-SA", "PO-2", 1, 1, 0, "2026-06-25 08:00:00",
           "2026-06-26 17:00:00", "2026-06-25 08:00:00", "2026-06-26 17:00:00"),
]
REQUIREMENTS = [(top + suffix, code, qty) for top, n in (("PO-1", 3), ("PO-2", 1)) for suffix, code, qty in (
    ("", "SA-TP-50", n), ("", "PP-MOT-1", n), ("", "PP-NPL", n), ("", "CO00132", 0.08 * n),
    ("-SA", "MC-SHAFT-RM0002", n), ("-SA", "MC-ROTOR-50", n), ("-SH", "RM0002", 1.25 * n))]
ISSUES = [("PO-1-SH", "RM0002", 4.0), ("PO-2-SH", "RM0002", 1.25)]
SERIALS = [(no, order, "FG00010", "Released", "2025-05-13 10:00:00", None, "Pass", "Pass")
           for no, order in (("SN-1-001", "PO-1"), ("SN-1-002", "PO-1"), ("SN-1-003", "PO-1"), ("SN-2-001", "PO-2"))]
SHIPMENTS = [("SHP-1", "INV1", "2025-06-10", 1, "Domestic", 1, 1, "Delivered", "2025-06-10 15:00:00",
              "2025-06-12 11:00:00", "2025-06-15", "Y", 0, "Synthetic Carrier A"),
             ("SHP-2", "INV4", "2026-08-01", 2, "Domestic", 2, 2, "Delivered", "2026-08-01 15:00:00",
              "2026-08-05 11:00:00", "2026-08-02", "N", 3, "Synthetic Carrier B"),
             ("SHP-3", "INV2", "2025-06-20", 1, "Domestic", 1, 1, "Delivered", "2025-06-20 15:00:00",
              "2025-06-22 11:00:00", "2025-06-25", "Y", 0, "Synthetic Carrier A")]
ALLOCATIONS = [("A1", 1, "INV1", 501, "2025-06-01", 1, "FG00010", "SN-1-001", 1, "SHP-1"),
               ("A2", 2, "INV2", 501, "2025-06-01", 1, "FG00010", "SN-1-002", 1, "SHP-3"),
               ("A3", 6, "INV4", 502, "2026-07-20", 2, "FG00010", "SN-1-003", 1, "SHP-2"),
               ("A4", 6, "INV4", 502, "2026-07-20", 2, "FG00010", "SN-2-001", 1, "SHP-2"),
               ("A5", 6, "INV4", 502, "2026-07-20", 2, "FG00010", None, 1, "SHP-2")]
TICKETS = [("TKT-1", "SN-1-001", "FG00010", 1, "SHP-1", "INV1", "2025-09-01 10:00:00", "Phone", "Leak", "High", 4,
            "Y", "2025-09-03", "2025-09-05 16:00:00", "Seal replaced", "Y", "CLM-1", "t", "Y"),
           ("TKT-2", "SN-1-003", "FG00010", 2, "SHP-2", "INV4", "2026-09-01 10:00:00", "Email", "Noise", "Medium", 8,
            "N", None, None, None, "Y", None, "t", "Y")]
CLAIMS = [("CLM-1", "TKT-1", "SN-1-001", "FG00010", 1, "2025-09-02", "Seal leak", "PP-SEAL", None, "Accepted", None,
           "Replace part", 4500, None, "t", "Y")]
# 18-Dec: the after-sale records - every delivered pump has its installation visit (SN-1-002's next one is scheduled)


def _visit(no, serial, shipment, invoice, kind, status, day, engineer, result, hours, due=None, ticket=None):
    return (no, serial, "FG00010", 1 if shipment in ("SHP-1", "SHP-3") else 2, shipment, invoice, kind, status, day,
            f"Service engineer {engineer:02d}", result, hours, due, ticket, "Y", "t", "Y")


INSTALL, PM, COMPLAINT = "Installation and commissioning", "Preventive maintenance", "Complaint visit"
VISITS = [_visit("SV-0000001", "SN-1-001", "SHP-1", "INV1", INSTALL, "Done", "2025-06-14", 7, "OK", 0, "2025-12-14"),
          _visit("SV-0000002", "SN-1-001", "SHP-1", "INV1", PM, "Done", "2025-12-15", 3, "Adjusted", 1450, "2026-06-15"),
          _visit("SV-0000003", "SN-1-001", "SHP-1", "INV1", COMPLAINT, "Done", "2025-09-03", 7, "Part replaced", 600,
                 ticket="TKT-1"),
          _visit("SV-0000004", "SN-1-002", "SHP-3", "INV2", INSTALL, "Done", "2025-06-24", 2, "OK", 0, "2025-12-24"),
          _visit("SV-0000005", "SN-1-002", "SHP-3", "INV2", PM, "Scheduled", "2027-07-01", 2, None, None),
          _visit("SV-0000006", "SN-1-003", "SHP-2", "INV4", INSTALL, "Done", "2026-08-07", 5, "OK", 0, "2027-02-07"),
          _visit("SV-0000007", "SN-2-001", "SHP-2", "INV4", INSTALL, "Done", "2026-08-07", 5, "OK", 0, "2027-02-07")]
TERMS = [("TP", "Trochoid pumps", 18, "Delivery date", "t", "Y"),
         ("HM", "Hydraulic motors", 12, "Delivery date", "t", "Y")]
VARIANTS = [("FG00010", "TP", 10, "CP", 0.4)]
PAYMENTS = [("INV1", 1, "2025-06-10", 1000.0, "Net-30", "2025-07-10", "2025-07-01", 1000.0, 0, "Paid on time", "t", "Y"),
            ("INV2", 1, "2025-06-20", 1000.0, "Net-30", "2025-07-20", "2025-08-01", 1000.0, 12, "Paid late", "t", "Y"),
            ("INV4", 2, "2026-08-01", 5000.0, "Net-30", "2026-08-31", None, 0.0, None, "Outstanding", "t", "Y")]
ALL = frozenset(graph_lifecycle.TABLES) | frozenset(graph_guided.EXTRA)
SERVICE_CARDS = ["visit:SV-0000002", "visit:SV-0000003", "claim:CLM-1", "ticket:TKT-1", "visit:SV-0000001"]

# the full chain of customer 1's won RFQ: the shaft of the pump, its bar, its order tree PO-1
CHAIN = ["customer:1", "rfq:RFQ-0001", "sales_person:5", "category:Trochoid pumps", "product:10",
         "item:MC-SHAFT-RM0002", "item:RM0002", "plan:PO-1-SH", "actual:PO-1-SH", "shipment:SHP-1"]


# 18-Dec: the real sales order of an invoice line (fact_invoice_lines.so_number + so_date): SO 501 (lines 1, 2),
# SO 503 (line 3: RFQ-0004 is invoiced), SO 502 (line 6); SO 504 of RFQ-0005 has no invoice line (not invoiced yet)
INVOICE_ORDERS = [(501, "2025-06-01", 1), (501, "2025-06-01", 2), (503, "2026-04-01", 3), (502, "2026-07-20", 6)]


def guided_warehouse():
    fake = SqliteWarehouse()
    fake.db.executescript(SCHEMA)
    fake.db.executescript("ALTER TABLE fact_invoice_lines ADD COLUMN so_number INTEGER; "
                          "ALTER TABLE fact_invoice_lines ADD COLUMN so_date TEXT;")
    fake.db.executemany("UPDATE fact_invoice_lines SET so_number = ?, so_date = ? WHERE invoice_line_id = ?",
                        INVOICE_ORDERS)
    for table, rows in (("sim_rfqs", RFQS), ("sim_production_orders", ORDERS),
                        ("sim_order_requirements", REQUIREMENTS), ("sim_material_issues", ISSUES),
                        ("sim_serials", SERIALS), ("sim_shipments", SHIPMENTS), ("sim_serial_allocations", ALLOCATIONS),
                        ("sim_service_tickets", TICKETS), ("sim_warranty_claims", CLAIMS),
                        ("sim_service_visits", VISITS), ("sim_warranty_terms", TERMS),
                        ("sim_product_variants", VARIANTS), ("sim_customer_payments", PAYMENTS)):
        fake.db.executemany(f"INSERT INTO {table} VALUES ({', '.join(['?'] * len(rows[0]))})", rows)
    return fake


@pytest.fixture
def wh(monkeypatch):
    fake = guided_warehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])
    use_bom(monkeypatch, fake_bom(ITEMS, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: ALL)
    monkeypatch.setattr(graph_guided, "tables", lambda: ALL)
    kg.clear_cache()
    yield fake
    kg.clear_cache()
    graph_bom.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def ids(reply):
    """[card id] of the one band, in its order."""
    return [e["target"] for e in reply["edges"]]


def facts(reply):
    return {f["label"]: f["value"] for f in reply["top_facts"]}


def get(client, *steps, **params):
    return api_get(client, "api_graph_lifecycle", data={"step": list(steps), **params})


# ------------------------------------------------------------------ each step's band
def test_the_full_chain_one_band_at_a_time(wh):
    expected = [("RFQS", ["rfq:RFQ-0001", "rfq:RFQ-0005", "rfq:RFQ-0004", "rfq:RFQ-0002"]),   # full chain first
                ("QUOTED_BY", ["sales_person:5"]),
                ("CATEGORIES", ["category:Trochoid pumps", "category:Hydraulic motors"]),
                ("PRODUCTS", ["product:10"]),
                ("BOM_PARTS", ["item:MC-ROTOR-50", "item:MC-SHAFT-RM0002", "item:PP-MOT-1", "item:PP-NPL"]),
                ("RAW_MATERIAL", ["item:RM0002"]),
                ("PRE_PLAN", ["plan:PO-1-SH"]),
                ("ACTUAL", ["actual:PO-1-SH", "actual:PO-1-SA", "actual:PO-1"]),
                ("SHIPMENTS", ["shipment:SHP-3", "shipment:SHP-1"]),
                ("SERVICE", SERVICE_CARDS)]
    for n, (band, cards) in enumerate(expected, 1):
        reply = graph_guided.lifecycle(CHAIN[:n])
        assert reply["mode"] == "lifecycle" and reply["stage_index"] == n, n
        assert reply["next_band"] == band and reply["reason"] is None, (n, reply["reason"])
        assert ids(reply) == cards, (n, ids(reply))
        assert len(reply["groups"]) == 1 and reply["groups"][0]["band"] == band and reply["state"] == "open"
        links = {e["target"]: e["type"] for e in reply["edges"]}
        assert all(t == ("VISITED" if k.startswith("visit:") else band) for k, t in links.items()), links
        assert all(e["simulated"] for e in reply["edges"])
        assert reply["node"]["id"] == CHAIN[n - 1] and [p["id"] for p in reply["path"]] == CHAIN[:n]
        stages = reply["stages"]
        assert [s["title"] for s in stages] == ["Customer", "RFQ", "Sales person", "Category", "Product", "BOM part",
                                                 "Raw material", "Pre-plan", "Actual", "Shipment / Service"]
        assert [s["done"] for s in stages] == [i < n for i in range(1, 11)]
        assert [s["current"] for s in stages] == [i == n for i in range(1, 11)]
    assert graph_guided.END_NOTE in reply["notes"]


def test_the_cards_carry_their_stage_facts(wh):
    rfqs = graph_guided.lifecycle(CHAIN[:1])
    card = {n["id"]: n for n in rfqs["neighbours"]}
    assert card["rfq:RFQ-0001"]["sub"] == "Won · 2 lines · INR 1.5 K · 01-Jun-2025"    # its BOM lines only
    assert card["rfq:RFQ-0002"]["sub"] == "Lost (Price) · 1 line · INR 300 · 01-Aug-2025"
    assert all(n["simulated"] is True and n["stage"] == "rfq" for n in rfqs["neighbours"])
    assert rfqs["groups"][0] == {"edge": "RFQS", "band": "RFQS", "band_name": "RFQs", "type": "rfq", "shown": 4,
                                 "total": 4, "offset": 0, "q": "", "simulated": True}
    products = graph_guided.lifecycle(CHAIN[:4])
    assert products["neighbours"][0]["sub"] == "FG00010 · qty 10 · quoted INR 100 each · Won"
    assert products["neighbours"][0]["has_bom"] is True
    parts = graph_guided.lifecycle(CHAIN[:5])
    shaft = next(n for n in parts["neighbours"] if n["id"] == "item:MC-SHAFT-RM0002")
    assert shaft["item_type"] == "Machined component" and shaft["simulated"] is True and shaft["stage"] == "bom"
    assert shaft["sub"] == "MC-SHAFT-RM0002 · Machined part · 1 per pump · Make · in SA-TP-50"
    assert all(n["item_type"] for n in parts["neighbours"])
    assert "item:CO00132" not in ids(parts) and "item:SA-TP-50" not in ids(parts)   # no consumable, no subassembly
    pre = graph_guided.lifecycle(CHAIN[:7])
    plan = pre["neighbours"][0]
    assert plan["sub"] == "Machined part · MC-SHAFT-RM0002 · planned 3 · 05-May-2025 to 06-May-2025"
    rows = {f["label"]: (f["planned"], f["actual"]) for f in plan["plan_facts"]}
    assert rows["Quantity"] == ("3", "3") and rows["Scrap"] == ("-", "1")
    assert rows["Finish"] == ("06-May-2025", "07-May-2025") and rows["Finish vs plan"] == ("-", "1 day late")
    assert rows["Material RM0002"] == ("3.75", "4")
    actual = graph_guided.lifecycle(CHAIN[:8])
    assert actual["neighbours"][0]["same_as_top"] is True and actual["neighbours"][0]["view"] == "actual"
    assert (plan["type_name"], actual["neighbours"][0]["type_name"]) == ("Planned build", "Actual build")       # 23-Dec
    assert facts(actual)["Planned material RM0002"] == "3.75"
    assert {f["source"] for f in actual["top_facts"] if f["label"].startswith("Planned")} == {"planned"}
    shipped = graph_guided.lifecycle(CHAIN[:9])
    assert facts(shipped)["Finish vs plan"] == "1 day late" and facts(shipped)["Material RM0002 issued"] == "4"
    assert [e["qty_text"] for e in shipped["edges"]] == ["1 pump of this order", "1 pump of this order"]
    service = graph_guided.lifecycle(CHAIN)
    assert service["groups"][0]["types"] == ["visit", "claim", "ticket"]
    assert service["groups"][0]["band_name"] == "After-sale service"
    assert facts(service)["Pumps of this order"] == "1"
    ticket = next(n for n in service["neighbours"] if n["type"] == "ticket")
    assert {f["label"]: f["value"] for f in ticket["facts"]}["Warranty claim"] == "CLM-1"


def test_the_actual_card_is_its_own_node_never_a_self_link(wh):
    """19-Dec (the Actual fix): the pre-plan order seen as actual was plan:PO-1-SH -> plan:PO-1-SH (a self-link the page
    could not open); now the ACTUAL card is actual:PO-1-SH, the link goes from the pre-plan to it."""
    actual = graph_guided.lifecycle(CHAIN[:8])
    assert all(e["source"] != e["target"] for e in actual["edges"])
    first = actual["edges"][0]
    assert (first["source"], first["target"], first["type"]) == ("plan:PO-1-SH", "actual:PO-1-SH", "ACTUAL")
    card = actual["neighbours"][0]
    assert card["type"] == "plan" and card["key"] == "PO-1-SH" and card["view"] == "actual"
    shipped = graph_guided.lifecycle(CHAIN[:9])
    assert shipped["node"]["id"] == "actual:PO-1-SH" and shipped["path"][-2]["id"] == "plan:PO-1-SH"
    assert {e["source"] for e in shipped["edges"]} == {"actual:PO-1-SH"}
    old = graph_guided.lifecycle(CHAIN[:8] + ["plan:PO-1-SH"])         # the old stage-9 id is still read
    assert ids(old) == ids(shipped) and old["node"]["id"] == "actual:PO-1-SH"
    start = graph_guided.lifecycle(["actual:PO-1-SH"])                 # an actual card opened on its own: a pre-plan
    assert start["start_stage"] == 8 and start["node"]["id"] == "plan:PO-1-SH"
    assert graph_guided.has_bom(["actual:PO-1"]) == {"has_bom": {"actual:PO-1": True}}
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(CHAIN[:8] + ["actual:PO-1-RT"])         # not a parent of the shaft order


def test_top_facts_name_their_source(wh):
    customer = graph_guided.lifecycle(CHAIN[:1])
    got = {f["label"]: f for f in customer["top_facts"]}
    assert got["Customer"]["value"] == "Aurora Hydraulics Private Limited" and got["Customer"]["source"] == "real"
    assert got["RFQs"]["source"] == "simulated"
    rfq = {f["label"]: f for f in graph_guided.lifecycle(CHAIN[:2])["top_facts"]}
    assert rfq["Sales order"]["value"] == "501" and rfq["Sales order"]["source"] == "real"
    product = {f["label"]: f for f in graph_guided.lifecycle(CHAIN[:5])["top_facts"]}
    assert product["Product code"]["value"] == "FG00010" and product["Quantity on the RFQ"]["value"] == "10"
    assert product["Status"]["value"] == "Won" and product["Sales order"]["source"] == "real"
    assert all(f["source"] in ("real", "simulated", "planned") for f in
               graph_guided.lifecycle(CHAIN)["top_facts"])


def test_a_bought_part_goes_to_its_supplier_then_the_orders_that_use_it(wh):
    steps = CHAIN[:5] + ["item:PP-MOT-1"]
    reply = graph_guided.lifecycle(steps)
    assert reply["next_band"] == "SUPPLIER" and ids(reply) == ["supplier:SUP03"]
    pre = graph_guided.lifecycle(steps + ["supplier:SUP03"])
    assert ids(pre) == ["plan:PO-1"]                                   # the finished order uses the motor
    actual = graph_guided.lifecycle(steps + ["supplier:SUP03", "plan:PO-1"])
    assert ids(actual) == ["actual:PO-1"]                             # no parent above the pump order
    shipped = graph_guided.lifecycle(steps + ["supplier:SUP03", "plan:PO-1", "plan:PO-1"])
    assert ids(shipped) == ["shipment:SHP-3", "shipment:SHP-1"]
    raw = graph_guided.lifecycle(CHAIN[:6] + ["item:RM0002"])
    assert ids(raw) == ["plan:PO-1-SH"]


# ------------------------------------------------------------------ only related information
def test_customer_a_never_sees_customer_b_shipments(wh):
    shipments = graph_guided.lifecycle(CHAIN[:9])
    assert "shipment:SHP-2" not in ids(shipments)            # PO-1 also built customer 2's SN-1-003
    other = ["customer:2", "rfq:RFQ-0003", "sales_person:5", "category:Trochoid pumps", "product:10",
             "item:MC-SHAFT-RM0002", "item:RM0002"]
    pre = graph_guided.lifecycle(other)
    assert ids(pre) == ["plan:PO-1-SH", "plan:PO-2-SH"]                # both trees built customer 2's pumps
    shipped = graph_guided.lifecycle(other + ["plan:PO-1-SH", "plan:PO-1"])
    assert ids(shipped) == ["shipment:SHP-2"]
    assert shipped["edges"][0]["qty_text"] == "1 pump of this order"   # SN-1-003 only, not SN-2-001
    service = graph_guided.lifecycle(other + ["plan:PO-1-SH", "plan:PO-1", "shipment:SHP-2"])
    assert ids(service) == ["ticket:TKT-2", "visit:SV-0000006"]           # SN-1-003 only, not SN-2-001's visit
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-2"])
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(["customer:2", "rfq:RFQ-0001"])
    categories = graph_guided.lifecycle(["customer:1", "rfq:RFQ-0004", "sales_person:6"])
    assert ids(categories) == ["category:Trochoid pumps"]              # sales person 6's lines only


# ------------------------------------------------------------------ reasons, never an empty screen
def _reason(reply):
    assert reply["groups"] == [] and reply["neighbours"] == [] and reply["next_band"] is None
    assert reply["state"] == "end"
    return reply["reason"]


def test_a_lost_rfq_has_no_order(wh):
    steps = ["customer:1", "rfq:RFQ-0002", "sales_person:5", "category:Trochoid pumps", "product:10",
             "item:MC-SHAFT-RM0002"]
    assert ids(graph_guided.lifecycle(steps)) == ["item:RM0002"]       # the BOM still shows
    reason = _reason(graph_guided.lifecycle(steps + ["item:RM0002"]))
    assert reason == {"title": "No order for this RFQ",
                      "text": "This RFQ was Lost (Price): there is no sales order, so no production or shipment."}


def test_a_product_with_no_bom(wh):
    reason = _reason(graph_guided.lifecycle(["product:30"]))
    assert reason["title"] == "No BOM for this product"
    assert reason["text"] == ("The bill of materials covers 3 finished products: Trochoid pumps (2), "
                              "Hydraulic motors (1). GCI products have no BOM yet, so FG00030 has none.")


def test_no_production_and_no_pump_allocated(wh):
    reason = _reason(graph_guided.lifecycle(
        ["customer:1", "rfq:RFQ-0004", "sales_person:6", "category:Trochoid pumps", "product:11",
         "item:MC-SHAFT-RM0002", "item:RM0002"]))
    assert reason == {"title": "No production records", "text": "Production, shipment and service records exist "
                      "for 1 finished product only; FG00011 is not one of them."}
    reason = _reason(graph_guided.lifecycle(["customer:1", "rfq:RFQ-0005"] + CHAIN[2:7]))
    assert reason == {"title": "Not invoiced yet", "text": "Sales order 504 was placed on 01-Sep-2026 and is not "
                      "invoiced yet, so no pump has been shipped for it."}


# 18-Dec: customer 2's Won RFQ-0007 (SO 506 of 10-Oct-2026, product 10) - newer than its full-chain RFQ-0003
STOCK_CHAIN = ["customer:2", "rfq:RFQ-0007", "sales_person:5", "category:Trochoid pumps", "product:10",
               "item:MC-SHAFT-RM0002", "item:RM0002"]


def _add_rfq_0007(wh, product=10, serial=None, allocated=True):
    """RFQ-0007's invoice line 13 (of `product`) and, when allocated, its allocation (serial or none: from stock)."""
    wh.db.execute("INSERT INTO sim_rfqs VALUES (" + ", ".join(["?"] * 22) + ")",
                  _rfq("RFQ-0007", 1, 2, 5, 10, "FG00010", "Trochoid pumps", 1, 100, "Won", 506, "2026-10-10"))
    wh.db.execute("INSERT INTO fact_invoice_lines VALUES (13, 'INV11', 'INVOICE', '2026-10-20', 20261020, 2, ?, 5, "
                  "'Domestic', 100, 1, 506, '2026-10-10')", [product])
    if allocated:
        wh.db.execute("INSERT INTO sim_serial_allocations VALUES ('A6', 13, 'INV11', 506, '2026-10-10', 2, 'FG00010', "
                      "?, 1, 'SHP-2')", [serial])
    kg.clear_cache()


def test_an_order_invoiced_from_older_stock(wh):
    _add_rfq_0007(wh)
    reason = _reason(graph_guided.lifecycle(STOCK_CHAIN))
    assert reason == {"title": "Shipped from older stock", "text": "Sales order 506 was invoiced on 20-Oct-2026 from "
                      "stock made before the production records start, so it has no serial / production record."}
    assert not any(w in reason["text"].lower() for w in ("demo", "simulated", "synthetic"))


def test_an_invoiced_order_with_no_allocation_keeps_the_old_reason(wh):
    _add_rfq_0007(wh, allocated=False)
    reason = _reason(graph_guided.lifecycle(STOCK_CHAIN))
    assert reason == {"title": "No pump allocated to this order", "text": "FG00010 has production records, but none "
                      "of its serials was allocated to sales order 506 of this customer, so this order line has no "
                      "production or shipment."}


def test_an_order_invoiced_for_another_product_only(wh):
    _add_rfq_0007(wh, product=20, allocated=False)      # SO 506 has an invoice line, but not of FG00010
    reason = _reason(graph_guided.lifecycle(STOCK_CHAIN))
    assert reason == {"title": "Not invoiced yet", "text": "Sales order 506 was placed on 10-Oct-2026; its FG00010 "
                      "line is not invoiced yet, so no pump has been shipped for it."}


def test_full_chain_won_rfqs_come_first_and_carry_the_flag(wh, monkeypatch):
    monkeypatch.setattr(graph_guided, "_as_of", lambda: datetime.date(2027, 6, 1))   # no RFQ is "recent" here
    flags = {n["id"]: n["full_chain"] for n in graph_guided.lifecycle(["customer:1"])["neighbours"]}
    assert flags == {"rfq:RFQ-0001": True, "rfq:RFQ-0005": False, "rfq:RFQ-0004": False, "rfq:RFQ-0002": False}
    _add_rfq_0007(wh, serial="SN-2-001")                # a newer Won RFQ whose pump shipped: first, newest first
    assert ids(graph_guided.lifecycle(["customer:2"])) == ["rfq:RFQ-0007", "rfq:RFQ-0003"]
    wh.db.execute("UPDATE sim_serial_allocations SET serial_no = NULL WHERE allocation_id = 'A6'")
    kg.clear_cache()
    reply = graph_guided.lifecycle(["customer:2"])      # from stock only: after the full-chain RFQ, though newer
    assert ids(reply) == ["rfq:RFQ-0003", "rfq:RFQ-0007"]
    assert [n["full_chain"] for n in reply["neighbours"]] == [True, False]
    assert reply["groups"][0]["total"] == 2
    # the flag on the step card and on an RFQ start card
    assert graph_guided.lifecycle(CHAIN[:2])["node"]["full_chain"] is True
    assert graph_guided.lifecycle(["rfq:RFQ-0001"])["node"]["full_chain"] is True
    assert graph_guided.lifecycle(["rfq:RFQ-0005"])["path"][0]["full_chain"] is False
    assert graph_guided.lifecycle(["rfq:RFQ-0002"])["node"]["full_chain"] is False     # Lost: never
    # 18-Dec: delivered AND an after-sale record - in transit or no record is not a full chain
    wh.db.execute("UPDATE sim_shipments SET status = 'In transit', delivered_at = NULL WHERE shipment_no = 'SHP-2'")
    kg.clear_cache()
    assert ids(graph_guided.lifecycle(["customer:2"])) == ["rfq:RFQ-0007", "rfq:RFQ-0003"]   # neither: newest first
    assert not any(n["full_chain"] for n in graph_guided.lifecycle(["customer:2"])["neighbours"])
    for table in ("sim_service_visits", "sim_service_tickets", "sim_warranty_claims"):
        wh.db.execute(f"DELETE FROM {table} WHERE serial_no IN ('SN-1-001', 'SN-1-002')")
    kg.clear_cache()
    assert graph_guided.lifecycle(["rfq:RFQ-0001"])["node"]["full_chain"] is False     # delivered, no record
    assert graph_guided.lifecycle(["customer:1"])["neighbours"][0]["full_chain"] is False


def test_a_machined_part_with_no_raw_stock_and_no_supplier(wh):
    reason = _reason(graph_guided.lifecycle(CHAIN[:5] + ["item:MC-ROTOR-50"]))
    assert reason["title"] == "No supplier in the BOM" and "MC-ROTOR-50" in reason["text"]


def test_no_service_on_these_pumps(wh):
    assert ids(graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"])) == ["visit:SV-0000005", "visit:SV-0000004"]
    wh.db.execute("DELETE FROM sim_service_visits WHERE serial_no = 'SN-1-002'")
    kg.clear_cache()
    reason = _reason(graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"]))
    assert reason == {"title": "No service on these pumps", "text": "None of the 1 pump of this order in this "
                      "shipment has a service visit, service ticket or warranty claim."}


def test_a_shipment_in_transit_says_so(wh):
    wh.db.execute("UPDATE sim_shipments SET status = 'In transit', delivered_at = NULL, on_time = NULL "
                  "WHERE shipment_no = 'SHP-3'")
    wh.db.execute("DELETE FROM sim_service_visits WHERE serial_no = 'SN-1-002'")
    kg.clear_cache()
    reply = graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"])
    assert _reason(reply) == {"title": "In transit", "text": "Shipment SHP-3 is still in transit (shipped "
                              "20-Jun-2025), so no installation or service yet."}
    got = facts(reply)
    assert got["Delivered"] == "In transit" and got["Warranty"] == "18 months from delivery (not delivered yet)"
    assert got["Service visits"] == "None" and got["Complaints"] == "None"


def test_a_recent_full_chain_rfq_comes_after_the_older_ones(wh, monkeypatch):
    """18-Dec: a full-chain RFQ decided within RECENT_DAYS of the data end is listed after the older full chains (its
    pumps were just delivered, their after-sale visits are mostly still scheduled)."""
    _add_rfq_0007(wh, serial="SN-2-001")
    decided = wh.db.execute("SELECT MAX(decision_date) FROM sim_rfqs WHERE rfq_no = 'RFQ-0007'").fetchone()[0]
    day = datetime.date.fromisoformat(str(decided)[:10])
    monkeypatch.setattr(graph_guided, "_as_of", lambda: day + datetime.timedelta(days=graph_guided.RECENT_DAYS + 1))
    kg.clear_cache()
    assert ids(graph_guided.lifecycle(["customer:2"])) == ["rfq:RFQ-0007", "rfq:RFQ-0003"]   # old enough: newest first
    monkeypatch.setattr(graph_guided, "_as_of", lambda: day + datetime.timedelta(days=5))
    kg.clear_cache()
    assert ids(graph_guided.lifecycle(["customer:2"])) == ["rfq:RFQ-0003", "rfq:RFQ-0007"]   # recent: after


def test_the_data_is_as_of_its_newest_invoice_never_after_today(wh, monkeypatch):
    """18-Dec: overdue payments, warranty states and next visits are judged on the day the data ends (the newest
    invoice), not on the PC's date - the records stop there."""
    kg.clear_cache()
    newest = graph_guided._rows("SELECT MAX(f.invoice_date) FROM fact_invoice_lines f "
                                "WHERE f.invoice_date <= CURDATE()", [], 1)[0][0]   # a line dated later never counts
    assert graph_guided._as_of() == datetime.date.fromisoformat(str(newest)[:10]) < datetime.date(2027, 6, 1)
    monkeypatch.setattr(graph_guided.agent, "today", lambda: datetime.date(2020, 1, 1))
    kg.clear_cache()
    assert graph_guided._as_of() == datetime.date(2020, 1, 1)                          # never after today


def test_the_shipment_step_has_its_after_sale_facts(wh, monkeypatch):
    monkeypatch.setattr(graph_guided, "_as_of", lambda: datetime.date(2027, 6, 1))     # the data as of 01-Jun-2027
    got = {f["label"]: f for f in graph_guided.lifecycle(CHAIN)["top_facts"]}
    value = {label: f["value"] for label, f in got.items()}
    assert value["Delivery"] == "Delivered on time"
    assert value["Invoice payment"] == "Paid on time (01-Jul-2025)"
    assert value["Warranty ends"] == "12-Dec-2026 (18 months from delivery, ended)"     # as of 01-Jun-2027
    assert value["Service visits"] == "3 done · 0 scheduled" and value["Last visit"] == "15-Dec-2025"
    assert value["Complaints"] == "1 service ticket (0 open)" and value["Warranty claims"] == "1 (1 accepted)"
    assert got["Invoice payment"]["source"] == "simulated"
    late = facts(graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"]))
    assert late["Invoice payment"] == "Paid late by 12 days (01-Aug-2025)"
    assert late["Service visits"] == "1 done · 1 scheduled" and late["Next visit"] == "01-Jul-2027"
    owed = facts(graph_guided.lifecycle(["shipment:SHP-2"]))
    assert owed["Invoice payment"] == "Outstanding INR 5 K (due 31-Aug-2026, 274 days overdue)"
    assert owed["Delivery"] == "Delivered 3 days late"
    assert owed["Warranty ends"] == "05-Feb-2028 (18 months from delivery, in warranty)"
    assert owed["Complaints"] == "1 service ticket (1 open)" and owed["Warranty claims"] == "None"
    text = " ".join(f"{f['label']} {f['value']}" for f in graph_guided.lifecycle(CHAIN)["top_facts"])
    assert not any(w in text.lower() for w in ("demo", "simulated", "synthetic"))


def test_the_service_band_cards(wh):
    reply = graph_guided.lifecycle(CHAIN)
    card = {n["id"]: n for n in reply["neighbours"]}
    pm = card["visit:SV-0000002"]
    assert pm["label"] == "Preventive maintenance · 15-Dec-2025" and pm["stage"] == "service" and pm["simulated"]
    assert pm["sub"] == "SV-0000002 · Done · Adjusted · Service engineer 03 · 1,450 running hours · In warranty"
    rows = {f["label"]: f["value"] for f in pm["facts"]}
    assert rows["Visit type"] == "Preventive maintenance" and rows["Running hours"] == "1,450"
    assert rows["Engineer"] == "Service engineer 03" and rows["Next visit due"] == "15-Jun-2026"
    assert {f["label"]: f["value"] for f in card["visit:SV-0000003"]["facts"]}["Complaint ticket"] == "TKT-1"
    assert reply["groups"][0]["total"] == 5 and graph_guided.END_NOTE in reply["notes"]
    # paged and filtered together, newest first
    assert ids(graph_guided.lifecycle(CHAIN, limit=2, offset=2)) == ["claim:CLM-1", "ticket:TKT-1"]
    assert ids(graph_guided.lifecycle(CHAIN, q="preventive")) == ["visit:SV-0000002"]
    assert ids(graph_guided.lifecycle(CHAIN, q="sv-0000001")) == ["visit:SV-0000001"]
    # a scheduled visit: no result yet
    scheduled = {n["id"]: n for n in graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"])["neighbours"]}
    assert scheduled["visit:SV-0000005"]["sub"] == "SV-0000005 · Scheduled · Service engineer 02 · In warranty"
    rows = {f["label"]: f["value"] for f in scheduled["visit:SV-0000005"]["facts"]}
    assert rows["Scheduled for"] == "01-Jul-2027" and rows["Result"] == "Not visited yet"
    # a visit card is the end: its details only (a step after the shipment or a start)
    end = graph_guided.lifecycle(CHAIN + ["visit:SV-0000002"])
    assert end["node"]["id"] == "visit:SV-0000002" and end["groups"] == [] and end["reason"] is None
    assert end["stage_index"] == 10 and end["state"] == "end" and graph_guided.DETAILS_NOTE in end["notes"]
    assert facts(end)["Visit type"] == "Preventive maintenance" and facts(end)["Invoice"] == "INV1"
    assert graph_guided.lifecycle(["visit:SV-0000004"])["node"]["label"] == ("Installation and commissioning · "
                                                                           "24-Jun-2025")
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(CHAIN + ["visit:SV-0000004"])            # SN-1-002's visit is not on SHP-1
    with pytest.raises(kg.BadRequest, match="end of the lifecycle chain"):
        graph_guided.lifecycle(CHAIN + ["visit:SV-0000002", "ticket:TKT-1"])
    with pytest.raises(kg.NotFound):
        graph_guided.lifecycle(CHAIN + ["visit:SV-9999999"])
    assert graph_guided.has_bom(["visit:SV-0000001"]) == {"has_bom": {"visit:SV-0000001": True}}


def test_without_the_visits_table_the_band_is_tickets_and_claims(wh, monkeypatch):
    less = ALL - {"sim_service_visits"}
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: less)
    monkeypatch.setattr(graph_guided, "tables", lambda: less)
    kg.clear_cache()
    reply = graph_guided.lifecycle(CHAIN)
    assert ids(reply) == ["claim:CLM-1", "ticket:TKT-1"] and reply["reason"] is None
    assert "Service visits" not in facts(reply) and facts(reply)["Complaints"] == "1 service ticket (0 open)"
    assert _reason(graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-3"])) == {
        "title": "No service on these pumps",
        "text": "None of the 1 pump of this order in this shipment has a service ticket or warranty claim."}
    assert graph_guided.lifecycle(CHAIN[:2])["node"]["full_chain"] is True             # TKT-1 / CLM-1 on SN-1-001


def test_records_not_generated_give_a_reason(wh, monkeypatch):
    monkeypatch.setattr(graph_guided, "tables", lambda: frozenset({"sim_rfqs"}))
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: frozenset({"sim_rfqs"}))
    kg.clear_cache()
    reason = _reason(graph_guided.lifecycle(CHAIN[:7]))
    assert reason == {"title": "No production records", "text": "The production and shipment records are not loaded yet."}
    assert not any(w in reason["text"].lower() for w in ("generated", "demo", "simulated", "synthetic", "real"))


# ------------------------------------------------------------------ 400 / 404 and the API
@pytest.mark.parametrize("steps, words", [
    (["serial:SN-1-001"], "is not a card of the lifecycle chain"),
    (["document:catalogue"], "document view"),
    (["customer:1", "sales_person:5"], "Step 2 of the lifecycle (RFQ) is an RFQ, not a sales person"),
    (["customer:1", "rfq:RFQ-0001", "category:GCI"], "is a sales person, not a category"),
    (["customer:2", "rfq:RFQ-0001"], "is not linked"),
    (["customer:1", "rfq:RFQ-0001", "sales_person:6"], "is not linked"),
    (["customer:1", "rfq:RFQ-0004", "sales_person:6", "category:Hydraulic motors"], "is not linked"),
    (CHAIN[:4] + ["product:20"], "is not linked"),                     # a Hydraulic motor, not in this category
    (CHAIN[:5] + ["item:SA-TP-50"], "is not linked"),                  # a subassembly is not a part card
    (CHAIN[:6] + ["supplier:SUP01"], "is not linked"),                 # the shaft goes to its raw material
    (CHAIN[:7] + ["plan:PO-2-SH"], "is not linked"),                   # customer 2's order tree
    (CHAIN[:8] + ["plan:PO-1-RT"], "is not linked"),                   # not a parent of the shaft order
    (CHAIN[:3] + ["category:GCI"], "is not linked"),                   # CHANGE 2: no BOM, not in the band
    (CHAIN + ["ticket:TKT-1", "claim:CLM-1"], "end of the lifecycle chain"),
    (CHAIN[:9] + ["shipment:SHP-3", "ticket:TKT-1"], "is not linked"),
    (["customer:3", "rfq:RFQ-0006"], "is not linked"),             # its only line has no BOM
    (["customer:1", "rfq:bad key!"], "letters, digits"),
])
def test_a_step_out_of_order_or_not_related_is_400(signed_in, wh, steps, words):
    r = get(signed_in, *steps)
    assert r.status_code == 400, r.json()
    assert words in r.json()["detail"]


@pytest.mark.parametrize("steps", [["customer:99"], ["customer:1", "rfq:RFQ-9999"], CHAIN[:5] + ["item:NOPE-1"],
                                   CHAIN[:7] + ["plan:PO-NOPE"], CHAIN[:9] + ["shipment:SHP-404"]])
def test_an_unknown_key_is_404(signed_in, wh, steps):
    assert get(signed_in, *steps).status_code == 404


def test_the_api_answers_the_chain(signed_in, wh):
    r = get(signed_in, *CHAIN[:2])
    assert r.status_code == 200
    body = r.json()
    assert body["next_band"] == "QUOTED_BY" and body["stage_index"] == 2 and body["reason"] is None
    assert body["path"][0]["id"] == "customer:1" and body["top_facts"]


def test_the_keys_are_only_parameters_and_the_reply_is_kept(wh):
    wh.calls.clear()
    graph_guided.lifecycle(CHAIN)
    sql = [s for s, _ in wh.calls]
    assert sql and not any(key in s for s in sql for key in ("RFQ-0001", "PO-1-SH", "SHP-1", "FG00010", "RM0002"))
    wh.calls.clear()
    graph_guided.lifecycle(CHAIN)
    assert wh.calls == []                                               # kept CACHE_SECONDS


# ------------------------------------------------------------------ CHANGE 2: only what reaches a BOM
def test_a_customer_with_only_no_bom_rfqs_gets_the_reason(wh):
    reply = graph_guided.lifecycle(["customer:3"])
    reason = _reason(reply)
    assert reason["title"] == "No products with a BOM"
    assert reason["text"] == ("The RFQs of this customer have no product with a bill of materials. The bill of "
                              "materials covers 3 finished products: Trochoid pumps (2), Hydraulic motors (1).")
    assert graph_guided.BOM_NOTE in reply["notes"]


def test_a_mixed_rfq_shows_only_its_bom_lines(wh):
    reply = graph_guided.lifecycle(CHAIN[:3])
    assert ids(reply) == ["category:Trochoid pumps", "category:Hydraulic motors"]   # not its GCI line
    assert reply["groups"][0]["total"] == 2 and all(n["has_bom"] for n in reply["neighbours"])
    assert reply["notes"].count(graph_guided.BOM_NOTE) == 1
    rfqs = graph_guided.lifecycle(["customer:1"])
    assert rfqs["groups"][0]["total"] == 4                             # RFQ-0001..0005 have a BOM line
    assert graph_guided.BOM_NOTE not in graph_guided.lifecycle(CHAIN[:5])["notes"]   # the BOM stage on


def test_has_bom_tells_the_page_which_cards_reach_a_bom(signed_in, wh):
    ids_ = ["customer:1", "customer:3", "category:GCI", "category:Trochoid pumps", "product:30", "product:10",
            "sales_person:6", "state:Germany", "state:Tamil Nadu", "sale_type:Export", "rfq:RFQ-0006",
            "item:RM0002", "plan:PO-1"]
    body = api_get(signed_in, "api_graph_lifecycle_has_bom", data={"id": ids_}).json()
    assert body["has_bom"] == {"customer:1": True, "customer:3": False, "category:GCI": False,
                               "category:Trochoid pumps": True, "product:30": False, "product:10": True,
                               "sales_person:6": True, "state:Germany": False, "state:Tamil Nadu": True,
                               "sale_type:Export": True, "rfq:RFQ-0006": False, "item:RM0002": True,
                               "plan:PO-1": True}
    assert api_get(signed_in, "api_graph_lifecycle_has_bom", data={"id": ["serial:SN-1-001"]}).status_code == 400


# ------------------------------------------------------------------ CHANGE 17-Dec: a chain starts at any stage
def _keys(reply):
    return [s["key"] for s in reply["stages"]]


def test_an_rfq_start_uses_its_own_customer(wh):
    reply = graph_guided.lifecycle(["rfq:RFQ-0001"])
    assert reply["start_stage"] == 2 and reply["stage_index"] == 2 and reply["next_band"] == "QUOTED_BY"
    assert ids(reply) == ["sales_person:5"]
    assert _keys(reply) == ["rfq", "sales_person", "category", "product", "bom_part", "raw_material", "pre_plan",
                            "actual", "shipment"]
    shipped = graph_guided.lifecycle(["rfq:RFQ-0001"] + CHAIN[2:9])
    assert ids(shipped) == ["shipment:SHP-3", "shipment:SHP-1"]       # this order line only, as from the customer


def test_a_sales_person_start(wh):
    reply = graph_guided.lifecycle(["sales_person:5"])
    assert reply["next_band"] == "CATEGORIES" and _keys(reply)[0] == "sales_person"
    assert ids(reply) == ["category:Trochoid pumps", "category:Hydraulic motors"]    # all its BOM lines
    products = graph_guided.lifecycle(["sales_person:5", "category:Trochoid pumps"])
    assert ids(products) == ["product:10"]
    assert products["neighbours"][0]["sub"] == "FG00010 · 4 RFQ lines · 3 won · INR 2.3 K quoted"
    reason = _reason(graph_guided.lifecycle(["sales_person:6", "category:Trochoid pumps", "product:11",
                                             "item:MC-SHAFT-RM0002", "item:RM0002"]))
    assert reason["title"] == "No production records" and "FG00011 is not one of them" in reason["text"]


def test_a_category_start(wh):
    reply = graph_guided.lifecycle(["category:Trochoid pumps"])
    assert reply["next_band"] == "PRODUCTS" and ids(reply) == ["product:10", "product:11"]
    reason = _reason(graph_guided.lifecycle(["category:GCI"]))
    assert reason["title"] == "No products with a BOM" and "covers 3 finished products" in reason["text"]


def test_a_product_start_follows_every_customer(wh):
    steps = ["product:10", "item:MC-SHAFT-RM0002", "item:RM0002"]
    assert _keys(graph_guided.lifecycle(steps[:1]))[0] == "product"
    pre = graph_guided.lifecycle(steps)
    assert ids(pre) == ["plan:PO-2-SH", "plan:PO-1-SH"]               # every order tree, newest first
    shipped = graph_guided.lifecycle(steps + ["plan:PO-1-SH", "plan:PO-1"])
    assert ids(shipped) == ["shipment:SHP-2", "shipment:SHP-3", "shipment:SHP-1"]    # all customers
    assert {e["qty_text"] for e in shipped["edges"]} == {"1 pump of order PO-1"}
    service = graph_guided.lifecycle(steps + ["plan:PO-1-SH", "plan:PO-1", "shipment:SHP-2"])
    assert ids(service) == ["ticket:TKT-2", "visit:SV-0000006"]
    assert graph_guided.lifecycle(["item:FG00010"])["node"]["id"] == "product:10"   # a finished item: its product


def test_item_and_supplier_starts(wh):
    part = graph_guided.lifecycle(["item:MC-SHAFT-RM0002"])
    assert part["start_stage"] == 6 and ids(part) == ["item:RM0002"]
    raw = graph_guided.lifecycle(["item:RM0002"])
    assert raw["start_stage"] == 7 and raw["next_band"] == "PRE_PLAN" and ids(raw) == ["plan:PO-2-SH", "plan:PO-1-SH"]
    supplier = graph_guided.lifecycle(["supplier:SUP03"])
    assert ids(supplier) == ["plan:PO-2", "plan:PO-1"]                 # the orders that use its motor
    reason = _reason(graph_guided.lifecycle(["supplier:SUP04"]))       # the seal kit: no order uses it
    assert reason["title"] == "No production orders for this part"


def test_plan_shipment_and_ticket_starts(wh):
    plan = graph_guided.lifecycle(["plan:PO-1-SH"])
    assert plan["start_stage"] == 8 and ids(plan) == ["actual:PO-1-SH", "actual:PO-1-SA", "actual:PO-1"]
    assert _keys(plan) == ["pre_plan", "actual", "shipment"]
    shipped = graph_guided.lifecycle(["plan:PO-1-SH", "plan:PO-1"])
    assert ids(shipped) == ["shipment:SHP-2", "shipment:SHP-3", "shipment:SHP-1"]
    shipment = graph_guided.lifecycle(["shipment:SHP-1"])
    assert shipment["next_band"] == "SERVICE" and ids(shipment) == SERVICE_CARDS
    assert _keys(shipment) == ["shipment"]
    wh.db.execute("DELETE FROM sim_service_visits WHERE serial_no = 'SN-1-002'")
    kg.clear_cache()
    assert _reason(graph_guided.lifecycle(["shipment:SHP-3"])) == {
        "title": "No service on these pumps",
        "text": "None of the 1 pump in this shipment has a service visit, service ticket or warranty claim."}
    ticket = graph_guided.lifecycle(["ticket:TKT-1"])
    assert ticket["groups"] == [] and ticket["reason"] is None and ticket["state"] == "end"
    assert graph_guided.DETAILS_NOTE in ticket["notes"] and facts(ticket)["Warranty claim"] == "CLM-1"
    end = graph_guided.lifecycle(CHAIN + ["claim:CLM-1"])
    assert end["node"]["id"] == "claim:CLM-1" and end["stage_index"] == 10 and end["groups"] == []


def test_state_and_sale_type_starts_give_customers(wh):
    reply = graph_guided.lifecycle(["state:Tamil Nadu"])
    assert reply["start_stage"] == 0 and reply["next_band"] == "CUSTOMERS"
    assert ids(reply) == ["customer:1", "customer:2"]                  # by net sales
    assert reply["stages"][0] == {"key": "customers", "title": "Customers", "index": 0, "done": False,
                                  "current": True}
    assert _keys(reply)[1:] == [s[0] for s in graph_guided.STAGES]
    assert facts(reply)["Customers"] == "2"
    rfqs = graph_guided.lifecycle(["state:Tamil Nadu", "customer:1"])
    assert ids(rfqs) == ids(graph_guided.lifecycle(["customer:1"])) and rfqs["stage_index"] == 1
    assert rfqs["stages"][0]["done"] is True
    assert ids(graph_guided.lifecycle(["sale_type:export"])) == ["customer:1"]       # customer 3: GCI only
    assert _reason(graph_guided.lifecycle(["state:Germany"]))["title"] == "No products with a BOM"
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(["state:Tamil Nadu", "customer:3"])


# ------------------------------------------------------------------ paging and filtering the next band
def test_offset_and_limit_page_the_next_band(wh):
    first = graph_guided.lifecycle(["customer:1"], limit=2)
    assert ids(first) == ["rfq:RFQ-0001", "rfq:RFQ-0005"]          # the full-chain Won RFQ, then the other Won
    assert first["groups"][0] == {"edge": "RFQS", "band": "RFQS", "band_name": "RFQs", "type": "rfq",
                                      "shown": 2, "total": 4, "offset": 0, "q": "", "simulated": True}
    second = graph_guided.lifecycle(["customer:1"], limit=2, offset=2)
    assert ids(second) == ["rfq:RFQ-0004", "rfq:RFQ-0002"] and second["groups"][0]["offset"] == 2   # then the rest
    past = graph_guided.lifecycle(["customer:1"], offset=40)
    assert past["reason"] is None and past["neighbours"] == [] and past["state"] == "open"
    assert past["groups"][0]["shown"] == 0 and past["groups"][0]["total"] == 4
    parts = graph_guided.lifecycle(CHAIN[:5], limit=1, offset=1)           # a small band, paged here
    assert ids(parts) == ["item:MC-SHAFT-RM0002"] and parts["groups"][0]["total"] == 4
    assert ids(graph_guided.lifecycle(CHAIN[:9] + ["shipment:SHP-1"], limit=1, offset=1)) == ["visit:SV-0000003"]
    assert ids(graph_guided.lifecycle(CHAIN[:4] + ["product:10"], offset=99)) == []
    # the steps are checked against the whole band, whatever the page
    assert graph_guided.lifecycle(["customer:1", "rfq:RFQ-0002"], limit=1)["node"]["id"] == "rfq:RFQ-0002"


def test_q_narrows_the_next_band(signed_in, wh):
    reply = graph_guided.lifecycle(["product:10", "item:MC-SHAFT-RM0002", "item:RM0002"], q="po-1")
    assert ids(reply) == ["plan:PO-1-SH"] and reply["groups"][0]["total"] == 1
    assert ids(graph_guided.lifecycle(["customer:1"], q="0004")) == ["rfq:RFQ-0004"]
    assert ids(graph_guided.lifecycle(["category:Trochoid pumps"], q="tp-80")) == ["product:11"]   # the description
    assert ids(graph_guided.lifecycle(["state:Tamil Nadu"], q="KAVERI")) == ["customer:2"]
    assert ids(graph_guided.lifecycle(CHAIN[:5], q="rm0002")) == ["item:MC-SHAFT-RM0002"]
    assert ids(graph_guided.lifecycle(CHAIN[:9], q="shp-3")) == ["shipment:SHP-3"]
    none = graph_guided.lifecycle(["customer:1"], q="zzz")
    assert none["reason"] is None and none["groups"][0]["total"] == 0 and "No card matches 'zzz'." in none["notes"]
    body = get(signed_in, "customer:1", q="RFQ-0001", limit=5).json()
    assert [e["target"] for e in body["edges"]] == ["rfq:RFQ-0001"]
    assert get(signed_in, "customer:1", q="x" * 41).status_code == 400
    assert get(signed_in, "customer:1", offset="-1").status_code == 400


# ------------------------------------------------------------------ 18-Dec: one click = a card's facts
# every band (its steps): the labels each of its cards shows (the band's own subset of its top card's facts)
BAND_PATHS = {
    "CUSTOMERS": (["state:Tamil Nadu"], {"Customer", "Place", "RFQs", "Win rate", "Quoted value", "Paid on time",
                                         "Average days late", "Outstanding"}),
    "RFQS": (CHAIN[:1], {"Status", "Lines", "Quoted value", "Estimated cost", "Quoted margin", "Enquiry", "Quote",
                         "Decision", "Sales person", "Full chain"}),
    "QUOTED_BY": (CHAIN[:2], {"Sales person", "Designation", "Categories with a BOM on this RFQ",
                              "BOM lines on this RFQ", "Won lines on this RFQ", "Win rate on this RFQ",
                              "BOM products on this RFQ", "Quoted value (BOM lines)"}),
    "CATEGORIES": (CHAIN[:3], {"Category", "BOM lines on this RFQ", "Won lines on this RFQ", "Win rate on this RFQ",
                               "BOM products on this RFQ", "Quoted value (BOM lines)"}),
    "PRODUCTS": (CHAIN[:4], {"Product code", "Category", "Family", "Quantity on the RFQ", "Quoted unit price",
                             "Quoted value", "Status", "Sales order", "BOM in force", "Components", "BOM parts"}),
    "BOM_PARTS": (CHAIN[:5], {"Item code", "Item type", "Make or buy", "Supply path", "Quantity per pump"}),
    "RAW_MATERIAL": (CHAIN[:6], {"Item code", "Item type", "Supplier"}),
    "SUPPLIER": (CHAIN[:5] + ["item:PP-MOT-1"], {"Role", "Items supplied"}),
    "PRE_PLAN": (CHAIN[:7], {"Order", "Level", "Makes", "Finished pump order", "Planned quantity", "Planned start",
                             "Planned finish", "Planned material RM0002", "Status"}),
    "ACTUAL": (CHAIN[:8], {"Order", "Level", "Made (good)", "Scrapped", "Actual start", "Actual finish", "Status"}),
    "SHIPMENTS": (CHAIN[:9], {"Invoice", "Invoice date", "Units", "Shipped", "Delivered", "Delivery", "Carrier",
                              "Pumps of this order", "Invoice payment"}),
    "SERVICE": (CHAIN, {"Serial"}),
}
# a card's facts are ALL its top card's facts, except where the top card reads more (they are its first part)
FIRST_PART = ("CUSTOMERS", "SHIPMENTS")


def card_facts(node):
    return {f["label"]: f["value"] for f in node["facts"]}


@pytest.mark.parametrize("band", list(BAND_PATHS))
def test_every_band_card_carries_its_facts(wh, band):
    steps, labels = BAND_PATHS[band]
    reply = graph_guided.lifecycle(steps)
    assert reply["next_band"] == band and reply["neighbours"], band
    for node in reply["neighbours"]:
        got = card_facts(node)
        assert labels <= set(got), (node["id"], labels - set(got))
        assert all(f["source"] in ("real", "simulated", "planned") for f in node["facts"])
        assert all(f["value"] not in ("", "None") or f["label"] in ("RFQs",) for f in node["facts"]), node["facts"]


@pytest.mark.parametrize("band", list(BAND_PATHS))
def test_a_card_shows_what_its_top_card_shows(wh, band):
    steps, _ = BAND_PATHS[band]
    for node in graph_guided.lifecycle(steps)["neighbours"]:
        top = graph_guided.lifecycle(steps + [node["id"]])["top_facts"]
        if band in FIRST_PART:
            assert len(top) > len(node["facts"]) and top[:len(node["facts"])] == node["facts"], node["id"]
        else:
            assert top == node["facts"], node["id"]


def test_the_card_facts_values(wh):
    rfqs = {n["id"]: card_facts(n) for n in graph_guided.lifecycle(CHAIN[:1])["neighbours"]}
    assert rfqs["rfq:RFQ-0001"]["Lines"] == "3"                     # its record: every line, as its top card
    assert rfqs["rfq:RFQ-0001"]["Sales person"] == "Rekha Pillai"
    assert rfqs["rfq:RFQ-0001"]["Full chain"] == "Yes" and rfqs["rfq:RFQ-0002"]["Full chain"] == "No"
    assert rfqs["rfq:RFQ-0002"]["Lost reason"] == "Price" and rfqs["rfq:RFQ-0001"]["Sales order"] == "501"
    assert rfqs["rfq:RFQ-0001"]["Quoted margin"] == "30.0%"
    person = card_facts(graph_guided.lifecycle(CHAIN[:2])["neighbours"][0])
    assert person["BOM lines on this RFQ"] == "2" and person["Won lines on this RFQ"] == "2"
    assert person["Win rate on this RFQ"] == "100% (2 of 2 decided BOM lines)"
    categories = {n["id"]: card_facts(n) for n in graph_guided.lifecycle(["sales_person:5"])["neighbours"]}
    trochoid = categories["category:Trochoid pumps"]
    assert trochoid["RFQs with a BOM line"] == "4" and trochoid["BOM lines"] == "4" and trochoid["Won lines"] == "3"
    assert trochoid["Win rate"] == "75% (3 of 4 decided BOM lines)"
    product = card_facts(graph_guided.lifecycle(CHAIN[:4])["neighbours"][0])
    assert product["Family"] == "TP, series CP, 0.4 kW" and product["Category"] == "Trochoid pumps"
    assert product["BOM parts"] == str(len(graph_guided.parts_of("FG00010")))
    shaft = card_facts(next(n for n in graph_guided.lifecycle(CHAIN[:5])["neighbours"]
                            if n["id"] == "item:MC-SHAFT-RM0002"))
    assert shaft["Quantity per pump"] == "1" and shaft["Sits in"] == "SA-TP-50"
    bar = card_facts(graph_guided.lifecycle(CHAIN[:6])["neighbours"][0])
    assert bar["Supplier"] == "Supplier 01 - castings and blanks, Heat Treater 01 - stress relief"   # plain names
    pre = card_facts(graph_guided.lifecycle(CHAIN[:7])["neighbours"][0])
    assert pre["Planned quantity"] == "3" and pre["Planned material RM0002"] == "3.75"
    actual = {n["id"]: card_facts(n) for n in graph_guided.lifecycle(CHAIN[:8])["neighbours"]}
    assert actual["actual:PO-1-SH"]["Scrapped"] == "1" and actual["actual:PO-1-SH"]["Finish vs plan"] == "1 day late"
    assert actual["actual:PO-1-SH"]["Material RM0002 issued"] == "4"
    shipped = {n["id"]: card_facts(n) for n in graph_guided.lifecycle(CHAIN[:9])["neighbours"]}
    assert shipped["shipment:SHP-1"]["Invoice payment"].startswith("Paid on time")
    assert shipped["shipment:SHP-3"]["Invoice payment"].startswith("Paid late by 12 days")
    assert shipped["shipment:SHP-1"]["Carrier"] == "Carrier A" and shipped["shipment:SHP-1"]["Pumps of this order"] == "1"
    customers = {n["id"]: card_facts(n) for n in graph_guided.lifecycle(["state:Tamil Nadu"])["neighbours"]}
    assert customers["customer:2"]["Outstanding"].endswith("(1 invoice)")
    assert customers["customer:1"]["RFQs"].startswith("4 · 3 won · 1 lost")


def test_a_lead_time_shows_on_the_part_and_its_supplier(wh):
    graph_bom.index()["data"]["plan"]["RM0002"].update(lead_time_days=21, lead_time_source="Simulated assumption")
    bar = card_facts(graph_guided.lifecycle(CHAIN[:6])["neighbours"][0])
    assert bar["Lead time"] == "21 days (Assumption)"
    graph_bom.index()["data"]["plan"]["PP-MOT-1"].update(lead_time_days=30, lead_time_source="Item master")
    supplier = card_facts(graph_guided.lifecycle(CHAIN[:5] + ["item:PP-MOT-1"])["neighbours"][0])
    assert supplier["Lead time for PP-MOT-1"] == "30 days (Item master)"


# the bands that read their cards' extra facts with one grouped query: (the steps, the text of that query)
ONE_QUERY = {"CUSTOMERS": (["state:Tamil Nadu"], "UNION ALL"),
             "RFQS": (CHAIN[:1], "LEFT JOIN dim_sales_people sp"),
             "SHIPMENTS": (CHAIN[:9], "FROM sim_customer_payments p WHERE p.invoice_number IN")}


@pytest.mark.parametrize("band", ["CUSTOMERS", "RFQS", "CATEGORIES", "BOM_PARTS", "RAW_MATERIAL", "PRE_PLAN",
                                  "ACTUAL", "SHIPMENTS", "SERVICE"])
def test_the_card_facts_never_cost_a_query_per_card(wh, band):
    steps = ["item:RM0002"] if band == "PRE_PLAN" else BAND_PATHS[band][0]   # every order that uses the bar
    counts = []
    for limit in (1, 25):
        kg.clear_cache()
        wh.calls.clear()
        reply = graph_guided.lifecycle(steps, limit=limit)
        assert all(n.get("facts") for n in reply["neighbours"])
        counts.append((len(reply["neighbours"]), len(wh.calls)))
        if band in ONE_QUERY:
            assert sum(ONE_QUERY[band][1] in sql for sql, _ in wh.calls) == 1, band
    (one, calls_one), (many, calls_many) = counts
    assert many > one or band in ("RAW_MATERIAL",), counts            # the page really has more cards
    assert calls_many == calls_one, counts


def test_no_demo_words_in_the_card_facts(wh):
    wh.db.execute("UPDATE sim_rfqs SET cost_basis = 'Simulated order cost' WHERE rfq_no = 'RFQ-0001'")
    rfq = card_facts(graph_guided.lifecycle(CHAIN[:1])["neighbours"][0])
    assert rfq["Estimated cost"].endswith("(Order cost)")
    for steps, _ in BAND_PATHS.values():
        reply = graph_guided.lifecycle(steps)
        text = " ".join(f"{f['label']} {f['value']}" for n in reply["neighbours"] for f in n["facts"])
        text += " ".join(f"{f['label']} {f['value']}" for f in reply["top_facts"])
        assert not any(word in text.lower() for word in ("demo", "simulated", "synthetic")), steps
        assert all(n["simulated"] for n in reply["neighbours"] if n["type"] not in
                   ("customer", "sales_person", "category", "product"))   # the API keeps the marking


# ------------------------------------------------------------------ 23-Dec: a supplier in the raw material's place
def test_a_chain_through_a_supplier_names_that_stage_supplier():
    def titles(supplier):
        return [s["title"] for s in graph_guided._stages(1, 7, supplier)]

    assert titles(False)[6] == "Raw material" and titles(True)[6] == "Supplier"
    assert [t for i, t in enumerate(titles(True)) if i != 6] == [t for i, t in enumerate(titles(False)) if i != 6]
