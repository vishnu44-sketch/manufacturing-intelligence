"""The Knowledge graph's customer lifecycle (17-Dec, graph_lifecycle.py + knowledge_graph.drill): rfq / plan /
shipment / serial / ticket / claim cards of the SIMULATED records, their bands (RFQS, PLANNED_BUILDS, SHIPPED, SERVICE,
WARRANTY, BUILT, CARRIED, BUILT_BY, SHIPPED_IN ...), only related information (every band filtered by the whole
path, each step a real link, each lifecycle type once), lifecycle_facts, stage on every node, the search box, the
node call, and the records not generated (bands absent with a note, never an error).

The sales lines are test_graph_path.py's small SQLite copy of ss_gold with the lifecycle tables added here; the BOM
is test_graph_bom.py's fake. No live database, no AI call.
Run with:  python -m pytest -q portal/tests/test_graph_lifecycle.py
"""
import pytest

from portal import graph_bom, graph_lifecycle
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_bom import (HEADERS, ITEMS, LINES, PLANNING, PRODUCT_IDS, SUBCONTRACTORS, SUPPLIERS,
                                         fake_bom, no_bom, use_bom)
from portal.tests.test_graph_path import SqliteWarehouse, path_get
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
CREATE TABLE sim_warranty_terms (family_code TEXT, category TEXT, warranty_months INTEGER, starts_from TEXT,
    source TEXT, synthetic TEXT);
CREATE TABLE sim_production_orders (order_no TEXT, order_level TEXT, item_code TEXT, planned_qty INTEGER,
    good_qty INTEGER, scrap_qty INTEGER, planned_start TEXT, planned_finish TEXT, actual_start TEXT,
    actual_finish TEXT, status TEXT, order_date TEXT);
CREATE TABLE sim_serials (serial_no TEXT, order_no TEXT, item_code TEXT, status TEXT, assembled_at TEXT,
    released_at TEXT, run_test_result TEXT, final_inspection_result TEXT);
CREATE TABLE sim_shipments (shipment_no TEXT, invoice_number TEXT, invoice_date TEXT, customer_id INTEGER,
    sale_type TEXT, total_units INTEGER, serial_units INTEGER, status TEXT, shipped_at TEXT, delivered_at TEXT,
    promised_date TEXT, on_time TEXT, days_late INTEGER, carrier TEXT);
CREATE TABLE sim_serial_allocations (allocation_id TEXT, invoice_line_id INTEGER, invoice_number TEXT,
    so_number INTEGER, customer_id INTEGER, product_code TEXT, serial_no TEXT, qty INTEGER, shipment_no TEXT);
CREATE TABLE sim_service_tickets (ticket_no TEXT, serial_no TEXT, product_code TEXT, customer_id INTEGER,
    shipment_no TEXT, invoice_number TEXT, opened_at TEXT, channel TEXT, category TEXT, severity TEXT,
    first_response_hours REAL, visit_required TEXT, visit_date TEXT, closed_at TEXT, resolution TEXT,
    in_warranty TEXT, claim_no TEXT, source TEXT, synthetic TEXT);
CREATE TABLE sim_warranty_claims (claim_no TEXT, ticket_no TEXT, serial_no TEXT, product_code TEXT,
    customer_id INTEGER, claim_date TEXT, failure_mode TEXT, suspected_item_code TEXT, suspected_lot_no TEXT,
    decision TEXT, reject_reason TEXT, repair_action TEXT, claim_cost_inr REAL, return_id TEXT, source TEXT,
    synthetic TEXT);
"""


def _rfq(no, line, customer, person, product, code, category, qty, price, status, so=None, reason=None):
    return (no, line, customer, person, product, code, category, qty, "2025-05-20", f"Q-{no}", "2025-05-25", price,
            price * 0.7, "Assumed margin by category", 30.0, status, reason, "2025-06-01", so, None, "test", "Y")


RFQS = [_rfq("RFQ-0001", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 10, 100, "Won", 501),
        _rfq("RFQ-0001", 2, 1, 5, 20, "FG00020", "Hydraulic motors", 5, 100, "Won", 501),
        _rfq("RFQ-0002", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 3, 100, "Lost", reason="Price"),
        _rfq("RFQ-0003", 1, 2, 5, 10, "FG00010", "Trochoid pumps", 9, 100, "Won", 502),
        _rfq("RFQ-0004", 1, 1, 6, 11, "FG00011", "Trochoid pumps", 7, 200, "Won", 503),
        _rfq("RFQ-0005", 1, 1, 5, 10, "FG00010", "Trochoid pumps", 1, 100, "Open")]
PAYMENTS = [("INV1", 1, "2025-06-10", 1500, "30 days", "2025-07-10", "2025-07-05", 1500, 0, "Paid on time", "t", "Y"),
            ("INV2", 1, "2026-05-01", 700, "30 days", "2026-05-31", "2026-06-10", 700, 10, "Paid late", "t", "Y"),
            ("INV3", 1, "2026-06-01", 300, "30 days", "2026-07-01", None, None, None, "Outstanding", "t", "Y"),
            ("INV4", 2, "2026-08-01", 900, "30 days", "2026-08-31", "2026-08-30", 900, 0, "Paid on time", "t", "Y")]
ORDERS = [("PO-TP-0001", "Finished product", "FG00010", 3, 3, 0, "2025-05-01 08:00:00", "2025-05-05 17:00:00",
           "2025-05-01 09:00:00", "2025-05-07 12:00:00", "Closed", "2025-05-01"),
          ("PO-TP-0001-SA", "Subassembly", "SA-TP-50", 3, 3, 0, "2025-04-28 08:00:00", "2025-04-30 17:00:00",
           "2025-04-28 08:00:00", "2025-04-30 17:00:00", "Closed", "2025-05-01"),
          ("PO-TP-0002", "Finished product", "FG00010", 2, 2, 0, "2026-07-01 08:00:00", "2026-07-03 17:00:00",
           "2026-07-01 08:00:00", "2026-07-03 17:00:00", "Closed", "2026-07-01"),
          ("PO-TP-0003", "Finished product", "FG00011", 1, 1, 0, "2026-04-01 08:00:00", "2026-04-03 17:00:00",
           "2026-04-01 08:00:00", "2026-04-02 17:00:00", "Closed", "2026-04-01")]
SERIALS = [(f"SN-TP-000{o}-00{u}", f"PO-TP-000{o}", code, status, built, None, "Pass", "Pass")
           for o, u, code, status, built in ((1, 1, "FG00010", "Released", "2025-05-02 10:00:00"),
                                              (1, 2, "FG00010", "Released", "2025-05-02 11:00:00"),
                                              (1, 3, "FG00010", "Released", "2025-05-02 12:00:00"),
                                              (2, 1, "FG00010", "Released", "2026-07-02 10:00:00"),
                                              (2, 2, "FG00010", "Held", "2026-07-02 11:00:00"),
                                              (3, 1, "FG00011", "Released", "2026-04-02 10:00:00"))]
SHIPMENTS = [("SHP-00001", "INV1", "2025-06-10", 1, "Domestic", 2, 2, "Delivered", "2025-06-10 15:00:00",
              "2025-06-12 11:00:00", "2025-06-15", "Y", 0, "Synthetic Carrier A"),
             ("SHP-00002", "INV4", "2026-08-01", 2, "Domestic", 3, 2, "Delivered", "2026-08-01 15:00:00",
              "2026-08-05 11:00:00", "2026-08-02", "N", 3, "Synthetic Carrier B"),
             ("SHP-00003", "INV2", "2026-05-01", 1, "Domestic", 1, 1, "In transit", "2026-05-01 15:00:00", None,
              "2026-05-10", None, None, "Synthetic Carrier A")]
ALLOCATIONS = [("ALC-1", 1, "INV1", 501, 1, "FG00010", "SN-TP-0001-001", 1, "SHP-00001"),
               ("ALC-2", 1, "INV1", 501, 1, "FG00010", "SN-TP-0001-002", 1, "SHP-00001"),
               ("ALC-3", 6, "INV4", 502, 2, "FG00010", "SN-TP-0001-003", 1, "SHP-00002"),
               ("ALC-4", 6, "INV4", 502, 2, "FG00010", "SN-TP-0002-001", 1, "SHP-00002"),
               ("ALC-5", 6, "INV4", 502, 2, "FG00010", None, 1, "SHP-00002"),
               ("ALC-6", 3, "INV2", 503, 1, "FG00011", "SN-TP-0003-001", 1, "SHP-00003")]
TICKETS = [("TKT-0001", "SN-TP-0001-001", "FG00010", 1, "SHP-00001", "INV1", "2025-09-01 10:00:00", "Phone",
            "Leak", "High", 4, "Y", "2025-09-03", "2025-09-05 16:00:00", "Seal replaced", "Y", "CLM-0001", "t", "Y"),
           ("TKT-0002", "SN-TP-0001-003", "FG00010", 2, "SHP-00002", "INV4", "2026-09-01 10:00:00", "Email",
            "Noise", "Medium", 8, "N", None, None, None, "Y", None, "t", "Y"),
           ("TKT-0003", "SN-TP-0001-001", "FG00010", 1, "SHP-00001", "INV1", "2025-07-01 10:00:00", "Portal",
            "Installation query", "Low", 2, "N", None, "2025-07-01 18:00:00", "Explained", "Y", None, "t", "Y")]
CLAIMS = [("CLM-0001", "TKT-0001", "SN-TP-0001-001", "FG00010", 1, "2025-09-02", "Seal leak", "PP-SEAL",
           "LOT-PP-SEAL-001", "Accepted", None, "Replace part", 4500, None, "t", "Y")]
ALL = frozenset(graph_lifecycle.TABLES)
OLD_ONLY = frozenset({"sim_production_orders", "sim_serials", "sim_serial_allocations", "sim_shipments"})


def lifecycle_warehouse():
    fake = SqliteWarehouse()
    fake.db.executescript(SCHEMA)
    for table, rows in (("sim_rfqs", RFQS), ("sim_customer_payments", PAYMENTS), ("sim_production_orders", ORDERS),
                        ("sim_serials", SERIALS), ("sim_shipments", SHIPMENTS), ("sim_serial_allocations", ALLOCATIONS),
                        ("sim_service_tickets", TICKETS), ("sim_warranty_claims", CLAIMS)):
        fake.db.executemany(f"INSERT INTO {table} VALUES ({', '.join(['?'] * len(rows[0]))})", rows)
    return fake


@pytest.fixture
def wh(monkeypatch):
    fake = lifecycle_warehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])
    use_bom(monkeypatch, fake_bom(ITEMS, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: ALL)
    kg.clear_cache()
    yield fake
    kg.clear_cache()
    graph_bom.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def band(reply, name):
    """[card id] of one band, in its order (from the edges of that type)."""
    return [e["target"] for e in reply["edges"] if e["type"] == name]


def group(reply, name):
    return next(g for g in reply["groups"] if g.get("band") == name)


def facts(node):
    return {f["label"]: f["value"] for f in node.get("lifecycle_facts", [])}


# ------------------------------------------------------------------ the bands of a sales top card
def test_a_customer_has_its_rfqs_and_lifecycle_facts(wh):
    reply = kg.drill(["customer:1"])
    assert band(reply, "RFQS") == ["rfq:RFQ-0001", "rfq:RFQ-0004", "rfq:RFQ-0002", "rfq:RFQ-0005"]  # won first
    assert group(reply, "RFQS") == {"edge": "RFQS", "band": "RFQS", "band_name": "RFQs", "type": "rfq", "shown": 4,
                                    "total": 4, "simulated": True}
    assert reply["lifecycle_left"] == ["RFQS"] and reply["left"]          # the sales bands stay
    rfq = next(n for n in reply["neighbours"] if n["id"] == "rfq:RFQ-0001")
    assert rfq["label"] == "RFQ-0001" and rfq["sub"] == "Won · 2 lines · INR 1.5 K" and rfq["simulated"] is True
    assert rfq["stage"] == "rfq"
    got = facts(reply["node"])
    assert got["RFQs"] == "4 · 2 won · 1 lost · 1 open"
    # won LINES / decided lines (Won + Lost + No quote; Open is not decided), the generator's rule
    assert got["Win rate"] == "75% (3 of 4 decided RFQ lines)" and got["Quoted value"] == "INR 3.3 K"
    assert got["Paid on time"] == "50% of 2 invoices paid in full"
    assert got["Average days late"] == "10.0 days (1 late payment)" and got["Outstanding"] == "INR 300 (1 invoice)"
    assert got["Shipments on time"] == "100% of 1 delivered (1 in transit)"
    assert got["Service tickets"] == "2 (0 open)" and got["Warranty claims"] == "1 (1 accepted)"
    assert got["Warranty cost (accepted)"] == "INR 4.5 K"
    assert all(f["source"] == "simulated" for f in reply["node"]["lifecycle_facts"])
    assert graph_lifecycle.SIMULATED_NOTE in reply["notes"]


def test_a_product_has_planned_builds_shipments_service_and_warranty(wh):
    reply = kg.drill(["product:10"])
    assert reply["lifecycle_left"] == ["RFQS", "PLANNED_BUILDS", "SHIPPED", "SERVICE", "WARRANTY"]
    assert band(reply, "PLANNED_BUILDS") == ["plan:PO-TP-0002", "plan:PO-TP-0001"]     # newest first, no subassembly
    assert band(reply, "SHIPPED") == ["shipment:SHP-00002", "shipment:SHP-00001"]
    assert band(reply, "SERVICE") == ["ticket:TKT-0002", "ticket:TKT-0001", "ticket:TKT-0003"]
    assert band(reply, "WARRANTY") == ["claim:CLM-0001"]
    plan = next(n for n in reply["neighbours"] if n["id"] == "plan:PO-TP-0001")
    assert plan["sub"] == ("planned 3 · made 3 · planned start 01-May-2025 · actual start 01-May-2025 · "
                           "planned finish 05-May-2025 · actual finish 07-May-2025")
    assert plan["plan_facts"][0] == {"label": "Quantity", "planned": "3", "actual": "3"}
    assert plan["plan_facts"][2] == {"label": "Finish", "planned": "05-May-2025", "actual": "07-May-2025"}
    assert set(band(reply, "MADE_OF")) and reply["bom_left"] == ["MADE_OF", "SHARES_PARTS"]   # BOM bands as before
    assert band(reply, "BOUGHT")                                                              # sales bands as before
    shipped = next(e for e in reply["edges"] if e["target"] == "shipment:SHP-00002")
    assert shipped["simulated"] is True and shipped["qty_text"] == "3 units"
    got = facts(reply["node"])
    assert "Paid on time" not in got and got["Shipments on time"] == "50% of 2 delivered"


def test_customer_product_shipped_shows_only_that_pair(wh):
    reply = kg.drill(["customer:1", "product:10"])
    assert reply["state"] == "open" and reply["left"] == []
    assert band(reply, "SHIPPED") == ["shipment:SHP-00001"]                  # not Kaveri's SHP-00002
    assert band(reply, "PLANNED_BUILDS") == ["plan:PO-TP-0001"]              # the build of Aurora's pumps only
    assert band(reply, "RFQS") == ["rfq:RFQ-0001", "rfq:RFQ-0002", "rfq:RFQ-0005"]
    rfq = next(n for n in reply["neighbours"] if n["id"] == "rfq:RFQ-0001")
    assert rfq["sub"] == "Won · 1 line · INR 1 K"                            # that product's line only
    assert band(reply, "SERVICE") == ["ticket:TKT-0001", "ticket:TKT-0003"]
    assert reply["notes"][0].startswith("The sales end here") and reply["notes"][0].endswith(
        "the bill of materials and customer lifecycle of this product.")
    then = kg.drill(["customer:1", "product:10", "shipment:SHP-00001"])
    assert then["node"]["id"] == "shipment:SHP-00001" and then["node"]["simulated"] is True
    assert band(then, "CARRIED") == ["serial:SN-TP-0001-001", "serial:SN-TP-0001-002"]
    assert "SHIPPED_TO" not in then["lifecycle_left"]                         # the customer is already in the path
    assert next(e for e in then["edges"] if e["type"] == "CARRIED")["qty_text"] == "1 unit"
    plan = kg.drill(["customer:1", "product:10", "plan:PO-TP-0001"])
    assert band(plan, "BUILT") == ["serial:SN-TP-0001-001", "serial:SN-TP-0001-002"]      # not Kaveri's -003
    assert band(plan, "SHIPPED") == ["shipment:SHP-00001"]


def test_a_plan_shows_its_serials_shipments_and_bom(wh):
    reply = kg.drill(["product:10", "plan:PO-TP-0001"])
    top = reply["node"]
    assert top["type"] == "plan" and top["amount"] is None and top["amount_text"] == "" and top["simulated"] is True
    labels = {f["label"]: f["value"] for f in top["bom_facts"]}
    assert labels["Planned quantity"] == "3" and labels["Finish vs plan"] == "2 days late"
    assert band(reply, "BUILT") == ["serial:SN-TP-0001-001", "serial:SN-TP-0001-002", "serial:SN-TP-0001-003"]
    assert band(reply, "SHIPPED") == ["shipment:SHP-00002", "shipment:SHP-00001"]
    assert band(reply, "MADE_OF") == ["item:CO00132", "item:PP-MOT-1", "item:PP-NPL", "item:SA-TP-50"]
    assert reply["bom_left"] == ["MADE_OF"] and reply["lifecycle_left"] == ["BUILT", "SHIPPED"]
    down = kg.drill(["product:10", "plan:PO-TP-0001", "item:SA-TP-50"])
    assert set(band(down, "MADE_OF")) == {"item:MC-ROTOR-50", "item:MC-SHAFT-RM0002"}  # on down the BOM


def test_a_shipment_on_its_own_shows_its_customer(wh):
    reply = kg.drill(["shipment:SHP-00002"])
    assert band(reply, "SHIPPED_TO") == ["customer:2"]
    assert band(reply, "CARRIED") == ["serial:SN-TP-0001-003", "serial:SN-TP-0002-001"]
    labels = {f["label"]: f for f in reply["node"]["lifecycle_facts"]}
    assert labels["Invoice"]["value"] == "INV4" and labels["Invoice"]["source"] == "real"
    assert labels["Delivery"]["value"] == "Delivered 3 days late"
    customer = kg.drill(["shipment:SHP-00002", "customer:2"])
    assert customer["state"] == "end" and customer["groups"] == [] and customer["lifecycle_left"] == []
    assert customer["node"]["amount"] == 900 + 400 + 70


# ------------------------------------------------------------------ serial -> ticket -> claim -> item
def test_serial_ticket_claim_suspected_item(wh):
    serial = kg.drill(["serial:SN-TP-0001-001"])
    assert serial["lifecycle_left"] == ["BUILT_BY", "SHIPPED_IN", "SERVICE", "WARRANTY"]
    assert band(serial, "BUILT_BY") == ["plan:PO-TP-0001"] and band(serial, "SHIPPED_IN") == ["shipment:SHP-00001"]
    assert band(serial, "SERVICE") == ["ticket:TKT-0001", "ticket:TKT-0003"]
    ticket = kg.drill(["serial:SN-TP-0001-001", "ticket:TKT-0001"])
    assert ticket["lifecycle_left"] == ["WARRANTY"] and band(ticket, "WARRANTY") == ["claim:CLM-0001"]
    claim = kg.drill(["serial:SN-TP-0001-001", "ticket:TKT-0001", "claim:CLM-0001"])
    assert claim["lifecycle_left"] == ["SUSPECTED_ITEM"]
    item = next(n for n in claim["neighbours"] if n["id"] == "item:PP-SEAL")
    assert item["type"] == "item" and item["item_type"] == "Purchased part" and item["stage"] == "bom"
    labels = {f["label"]: f["value"] for f in claim["node"]["bom_facts"]}
    assert labels["Suspected item"] == "PP-SEAL" and labels["Claim cost"] == "INR 4.5 K"
    part = kg.drill(["serial:SN-TP-0001-001", "ticket:TKT-0001", "claim:CLM-0001", "item:PP-SEAL"])
    assert band(part, "SUPPLIED_BY") == ["supplier:SUP04"]
    alone = kg.drill(["claim:CLM-0001"])
    assert alone["lifecycle_left"] == ["FOR_SERIAL", "SERVICE", "SUSPECTED_ITEM"]
    assert band(alone, "SERVICE") == ["ticket:TKT-0001"]                       # its own ticket, not TKT-0003


def test_an_rfq_shows_its_customer_sales_person_and_products(wh):
    reply = kg.drill(["rfq:RFQ-0001"])
    assert band(reply, "RFQ_FROM") == ["customer:1"] and band(reply, "QUOTED_BY") == ["sales_person:5"]
    assert band(reply, "QUOTED") == ["product:10", "product:20"]
    labels = {f["label"]: f for f in reply["node"]["lifecycle_facts"]}
    assert labels["Sales order"]["value"] == "501" and labels["Sales order"]["source"] == "real"
    product = kg.drill(["rfq:RFQ-0001", "product:10"])
    assert product["left"] == [] and not band(product, "BOUGHT")              # no more sales bands
    assert "RFQS" not in product["lifecycle_left"]                            # RFQs only before the lifecycle
    assert band(product, "SHIPPED") == ["shipment:SHP-00001"]                 # that RFQ's order only
    assert band(product, "PLANNED_BUILDS") == ["plan:PO-TP-0001"]
    within = kg.drill(["customer:1", "rfq:RFQ-0001"])
    assert "RFQ_FROM" not in within["lifecycle_left"]                         # the customer is in the path


# ------------------------------------------------------------------ only related: 400 / 404
@pytest.mark.parametrize("steps, words", [
    (["customer:1", "product:10", "shipment:SHP-00002"], "is not linked"),   # Kaveri's shipment
    (["customer:1", "plan:PO-TP-0001"], "Open a product first"),
    (["customer:2", "rfq:RFQ-0001"], "is not linked"),
    (["serial:SN-TP-0001-001", "ticket:TKT-0002"], "is not linked"),
    (["serial:SN-TP-0001-001", "ticket:TKT-0001", "serial:SN-TP-0001-001"], "twice"),
    (["shipment:SHP-00001", "customer:2"], "is not linked"),
    (["item:PP-SEAL", "claim:CLM-0001"], "has no customer lifecycle"),
    (["claim:CLM-0001", "item:PP-MOT-1"], "is not linked"),
    (["plan:PO-TP-0001", "item:PP-SEAL"], "is not linked"),
    (["rfq:RFQ-0001", "customer:1", "rfq:RFQ-0004"], "twice"),
    (["customer:1", "rfq:RFQ-0001", "customer:2"], "twice"),
    (["serial:bad key!"], "letters, digits"),
])
def test_a_lifecycle_step_that_is_not_related_is_400(signed_in, wh, steps, words):
    r = path_get(signed_in, *steps)
    assert r.status_code == 400, r.json()
    assert words in r.json()["detail"]


def test_an_unknown_number_is_404(signed_in, wh):
    assert path_get(signed_in, "serial:SN-NOPE-1").status_code == 404
    assert path_get(signed_in, "plan:PO-TP-0001-SA").status_code == 404      # a subassembly order is no card
    assert "No warranty claim CLM-9" in path_get(signed_in, "claim:CLM-9").json()["detail"]


# ------------------------------------------------------------------ not generated, stage, search, node
def test_the_lifecycle_not_generated_is_no_error(signed_in, wh, monkeypatch):
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: frozenset())
    kg.clear_cache()
    reply = kg.drill(["customer:1"])
    assert reply["lifecycle_left"] == [] and not any(g.get("band") == "RFQS" for g in reply["groups"])
    assert [n for n in reply["notes"] if "not loaded" in n] == [
        "Lifecycle records not loaded yet, so these bands are not shown: RFQs."]
    assert reply["node"]["lifecycle_facts"] == []
    r = path_get(signed_in, "serial:SN-TP-0001-001")
    assert r.status_code == 404 and r.json()["detail"] == "The serial records are not loaded yet, so serial SN-TP-0001-001 cannot be shown."
    # only the new tables missing: production and shipments still show, the rest named in one note
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: OLD_ONLY)
    kg.clear_cache()
    product = kg.drill(["product:10"])
    assert product["lifecycle_left"] == ["PLANNED_BUILDS", "SHIPPED"]
    note = next(n for n in product["notes"] if "not loaded" in n)
    assert "RFQs, Service tickets, Warranty claims" in note and "DEPLOY.md" not in note
    # 18-Dec / 21-Dec owner: no demo / simulated / synthetic / generated / real word in a shown note
    assert not any(w in note.lower() for w in ("demo", "simulated", "synthetic", "generated", "real"))
    assert "real" not in graph_lifecycle.SIMULATED_NOTE.lower()


def test_the_bom_not_generated_drops_only_made_of(wh, monkeypatch):
    no_bom(monkeypatch)
    kg.clear_cache()
    reply = kg.drill(["product:10", "plan:PO-TP-0001"])
    assert reply["lifecycle_left"] == ["BUILT", "SHIPPED"] and reply["bom_left"] == []
    assert graph_bom.NOT_READY_NOTE in reply["notes"]


def test_stage_on_every_node(wh):
    for steps in (["customer:1"], ["customer:1", "product:10"], ["product:10", "plan:PO-TP-0001"],
                  ["serial:SN-TP-0001-001"], ["claim:CLM-0001"], ["rfq:RFQ-0001"], ["shipment:SHP-00002"]):
        reply = kg.drill(steps)
        for node in [reply["node"], *reply["path"], *reply["neighbours"]]:
            assert node["stage"] in ("customer", "sales", "rfq", "product", "bom", "plan", "shipment", "serial",
                                     "service", "warranty"), node
    stages = {n["type"]: n["stage"] for n in kg.drill(["serial:SN-TP-0001-001"])["neighbours"]}
    assert stages == {"plan": "plan", "shipment": "shipment", "ticket": "service", "claim": "warranty"}
    assert kg.drill(["customer:1"])["node"]["stage"] == "customer"


def test_the_sale_type_does_not_filter_rfqs_and_says_so(wh):
    reply = kg.drill(["sale_type:Export"])
    assert band(reply, "RFQS") and graph_lifecycle.NO_SALE_TYPE_NOTE in reply["notes"]


def test_search_finds_lifecycle_numbers(signed_in, wh):
    body = api_get(signed_in, "api_graph_search", data={"q": "SN-TP-0001", "types": "serial"}).json()
    assert [n["id"] for n in body["results"]] == ["serial:SN-TP-0001-001", "serial:SN-TP-0001-002",
                                                  "serial:SN-TP-0001-003"] and body["total"] == 3
    assert all(n["simulated"] is True and n["stage"] == "serial" for n in body["results"])
    # (the SQLite copy cannot run the sales name search: only the simulated types here, as test_graph_bom.py)
    life = ",".join(kg.LIFE_TYPES)
    body = api_get(signed_in, "api_graph_search", data={"q": "PO-TP", "types": life}).json()
    assert [n["id"] for n in body["results"]] == ["plan:PO-TP-0001", "plan:PO-TP-0002", "plan:PO-TP-0003"]
    body = api_get(signed_in, "api_graph_search", data={"q": "clm-0001", "types": life}).json()
    assert [n["id"] for n in body["results"]] == ["claim:CLM-0001"]
    wh.calls.clear()
    assert graph_lifecycle.find("aurora", list(kg.LIFE_TYPES), 20) == {} and wh.calls == []   # a name: no SQL


def test_the_node_call_opens_each_lifecycle_card(signed_in, wh):
    for kind, key in (("rfq", "RFQ-0001"), ("plan", "PO-TP-0001"), ("shipment", "SHP-00001"),
                      ("serial", "sn-tp-0001-001"), ("ticket", "TKT-0001"), ("claim", "CLM-0001")):
        r = api_get(signed_in, "api_graph_node", data={"type": kind, "id": key})
        assert r.status_code == 200, (kind, r.json())
        body = r.json()
        assert body["node"]["id"] == f"{kind}:{key.upper()}" and body["node"]["bom_facts"]
        assert body["node"]["simulated"] is True and body["state"] == "open"


def test_every_lifecycle_group_and_edge_is_simulated_and_keys_are_parameters(wh):
    wh.calls.clear()
    reply = kg.drill(["customer:1", "product:10"])
    life = [g for g in reply["groups"] if g.get("band") in graph_lifecycle.BANDS]
    assert life and all(g["simulated"] is True and g["band"] == g["edge"] for g in life)
    names = {g["band"] for g in life}
    assert all(e["simulated"] is True for e in reply["edges"] if e["type"] in names)
    lifecycle_sql = [sql for sql, _ in wh.calls if "sim_" in sql]
    assert lifecycle_sql and not any("FG00010" in sql or "'1'" in sql for sql in lifecycle_sql)
