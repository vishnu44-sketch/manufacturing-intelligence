"""Inside a card of the Knowledge graph only what is related to the cards before it (28-Dec, graph_related.py):
GET /api/graph/node?connections=1&only=customer:1&only=product:10. The expected cards are written by hand from the records of
test_graph_guided.py's small SQLite copy; the last tests read the real read-only MySQL (skipped without it).
Run with:  python -m pytest -q portal/tests/test_graph_related.py
"""
import copy

import pytest

from portal import graph_across, graph_lifecycle, graph_related
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_across import DOCUMENT, bands, cards, linked, real  # noqa: F401
from portal.tests.test_graph_guided import _order, signed_in, wh  # noqa: F401
from portal.tests.test_knowledge_graph import get

pytestmark = pytest.mark.django_db
PAGE = f"document:{DOCUMENT['id']}"
SN1_SERVICE = {"ticket:TKT-1", "claim:CLM-1", "visit:SV-0000001", "visit:SV-0000002", "visit:SV-0000003"}
AURORA_SERVICE = SN1_SERVICE | {"visit:SV-0000004", "visit:SV-0000005"}


@pytest.fixture
def data(cards):  # noqa: F811
    """The records, with SHP-3's pump on a line of its own invoice, and an order PO-3 that did not use the pump head."""
    db = cards.db
    db.execute("INSERT INTO fact_invoice_lines SELECT 13, 'INV2', document_type, '2026-05-01', 20260501, 1, 10, 5, 'Domestic', 200, 2, "
               "so_number, so_date FROM fact_invoice_lines WHERE invoice_line_id = 1")
    db.execute("UPDATE sim_serial_allocations SET invoice_line_id = 13 WHERE allocation_id = 'A2'")
    order = _order("PO-3", "Finished product", "FG00010", None, "PO-3", 1, 1, 0, *["2026-07-05 08:00:00"] * 4)
    db.execute(f"INSERT INTO sim_production_orders VALUES ({', '.join(['?'] * len(order))})", order)
    db.execute("INSERT INTO sim_order_requirements VALUES ('PO-3', 'PP-MOT-1', 1)")
    kg.clear_cache()
    return cards


def inside(*path, **params):
    """The reply of the last card, reached through the others."""
    kind, key = path[-1].split(":", 1)
    return kg.node(kind, key, connections=True, only=list(path[:-1]), **{"limit": "50", **params})


def shown(reply):
    """{band: {card id}} of every group."""
    return {band: linked(reply, group["edge"]) if group["edge"] != "BOUGHT" else
            {i for i in linked(reply, "BOUGHT") if i.startswith(group["type"] + ":")}
            for band, group in zip(bands(reply), reply["groups"])}


def amounts(reply, edge):
    me = reply["node"]["id"]
    return {e["target"] if e["source"] == me else e["source"]: e.get("amount") for e in reply["edges"] if e["type"] == edge}


# ------------------------------------------------------------------ each kind of card against each kind of record
@pytest.mark.parametrize("path, amount, expected", [
    (("customer:1", "product:10"), 1300, {
        "customer": {"customer:1"}, "RFQS": {"rfq:RFQ-0001", "rfq:RFQ-0002", "rfq:RFQ-0005"}, "PLANNED_BUILDS": {"plan:PO-1"},
        "SHIPMENTS": {"shipment:SHP-1", "shipment:SHP-3"}, "AFTER_SALE": AURORA_SERVICE, "sales_person": {"sales_person:5"},
        "state": {"state:Tamil Nadu"}, "sale_type": {"sale_type:Domestic", "sale_type:Export"}, "category": {"category:Trochoid pumps"}}),
    (("customer:2", "product:10"), 900, {
        "customer": {"customer:2"}, "RFQS": {"rfq:RFQ-0003"}, "PLANNED_BUILDS": {"plan:PO-1", "plan:PO-2"}, "SHIPMENTS": {"shipment:SHP-2"},
        "AFTER_SALE": {"ticket:TKT-2", "visit:SV-0000006", "visit:SV-0000007"}}),
    (("sales_person:6", "customer:1"), 700, {
        "product": {"product:11"}, "RFQS": {"rfq:RFQ-0004"}, "SHIPMENTS": {"shipment:SHP-3"}, "sales_person": {"sales_person:6"},
        "AFTER_SALE": None}),
    (("sales_person:5", "customer:1"), 1850, {"product": {"product:10", "product:20"}, "AFTER_SALE": AURORA_SERVICE,
                                              "RFQS": {"rfq:RFQ-0001", "rfq:RFQ-0002", "rfq:RFQ-0005"}}),
    (("state:Germany", "customer:3"), 800, {"product": {"product:20"}, "RFQS": {"rfq:RFQ-0006"}, "SHIPMENTS": None}),
    (("state:Tamil Nadu", "product:20"), 500, {"customer": {"customer:1"}, "SHIPMENTS": {"shipment:SHP-1"}, "RFQS": {"rfq:RFQ-0001"}}),
    (("category:Trochoid pumps", "customer:1"), 2000, {
        "product": {"product:10", "product:11"}, "SHIPMENTS": {"shipment:SHP-1", "shipment:SHP-3"}, "AFTER_SALE": AURORA_SERVICE,
        "RFQS": {"rfq:RFQ-0001", "rfq:RFQ-0002", "rfq:RFQ-0004", "rfq:RFQ-0005"}}),
    (("sale_type:Export", "customer:1"), 300, {"product": {"product:10"}, "RFQS": None, "SHIPMENTS": None, "AFTER_SALE": None}),
    (("sale_type:Domestic", "product:10"), 1960, {"SHIPMENTS": {"shipment:SHP-1", "shipment:SHP-2", "shipment:SHP-3"}, "RFQS": None,
                                                 "PLANNED_BUILDS": {"plan:PO-1", "plan:PO-2"}}),
    (("rfq:RFQ-0001", "product:10"), 1200, {
        "customer": {"customer:1"}, "RFQS": {"rfq:RFQ-0001"}, "PLANNED_BUILDS": {"plan:PO-1"}, "AFTER_SALE": AURORA_SERVICE,
        "SHIPMENTS": {"shipment:SHP-1", "shipment:SHP-3"}, "sale_type": {"sale_type:Domestic"}}),
    (("rfq:RFQ-0002", "product:10"), 0, {"RFQS": {"rfq:RFQ-0002"}, "customer": None, "SHIPMENTS": None, "PLANNED_BUILDS": None,
                                         "AFTER_SALE": None, "category": {"category:Trochoid pumps"}}),
    (("shipment:SHP-1", "product:10"), 1000, {"customer": {"customer:1"}, "RFQS": {"rfq:RFQ-0001"}, "SHIPMENTS": {"shipment:SHP-1"},
                                              "PLANNED_BUILDS": {"plan:PO-1"}, "AFTER_SALE": SN1_SERVICE}),
    (("plan:PO-1", "customer:2"), 900, {"product": {"product:10"}, "RFQS": {"rfq:RFQ-0003"}, "SHIPMENTS": {"shipment:SHP-2"},
                                        "AFTER_SALE": {"ticket:TKT-2", "visit:SV-0000006"}}),
    (("serial:SN-1-002", "customer:1"), 200, {"RFQS": {"rfq:RFQ-0001"}, "SHIPMENTS": {"shipment:SHP-3"},
                                              "AFTER_SALE": {"visit:SV-0000004", "visit:SV-0000005"}}),
    (("ticket:TKT-1", "product:10"), 1000, {"SHIPMENTS": {"shipment:SHP-1"}, "PLANNED_BUILDS": {"plan:PO-1"},
                                            "AFTER_SALE": {"ticket:TKT-1", "claim:CLM-1", "visit:SV-0000003"}}),
    (("claim:CLM-1", "serial:SN-1-001"), None, {"SERVICE": {"ticket:TKT-1"}, "WARRANTY": {"claim:CLM-1"}, "VISITS": {"visit:SV-0000003"}}),
    (("visit:SV-0000001", "serial:SN-1-001"), None, {"SERVICE": None, "WARRANTY": None, "VISITS": {"visit:SV-0000001"},
                                                     "SHIPPED_IN": {"shipment:SHP-1"}}),
    (("item:SA-TP-50", "product:10"), 2260, {"PLANNED_BUILDS": {"plan:PO-1", "plan:PO-2"}, "customer": {"customer:1", "customer:2"}}),
    (("supplier:SUP03", "product:10"), 2260, {"PLANNED_BUILDS": {"plan:PO-1", "plan:PO-2", "plan:PO-3"}}),
    (("supplier:SUP03", "customer:3"), 0, {}),                               # product 20 has no motor of this supplier
    (("supplier:SUP04", "customer:3"), 800, {"product": {"product:20"}, "RFQS": None}),
    ((PAGE, "customer:1"), 2000, {"product": {"product:10", "product:11"}, "SHIPMENTS": {"shipment:SHP-1", "shipment:SHP-3"}}),
])
def test_only_the_records_linked_to_both_cards(data, path, amount, expected):
    reply = inside(*path)
    found = shown(reply)
    for band, cards_ in expected.items():
        assert found.get(band) == cards_, (path, band)
    assert reply["node"]["amount"] == amount
    for group in reply["groups"]:
        assert group["total"] == group["shown"] == len(found[kg._band_of(group)]) > 0
    if not expected:
        assert reply["groups"] == [] and reply["notes"][0].startswith("Nothing here is linked")


@pytest.mark.parametrize("path, expected", [
    (("customer:1", "product:10", "plan:PO-1"), {"BUILT": {"serial:SN-1-001", "serial:SN-1-002"}, "FROM_RFQ": {"rfq:RFQ-0001"},
                                                 "SHIPPED_TO": {"customer:1"}, "SHIPPED": {"shipment:SHP-1", "shipment:SHP-3"},
                                                 "AFTER_SALE": AURORA_SERVICE, "HANDLED_BY": {"sales_person:5"}}),
    (("customer:2", "product:10", "plan:PO-1"), {"BUILT": {"serial:SN-1-003"}, "FROM_RFQ": {"rfq:RFQ-0003"}, "SHIPPED_TO": {"customer:2"}}),
    (("sales_person:5", "category:Hydraulic motors", "customer:1"), {"product": {"product:20"}, "SHIPMENTS": {"shipment:SHP-1"},
                                                                     "RFQS": {"rfq:RFQ-0001"}, "AFTER_SALE": None}),
    (("customer:1", "product:20", "rfq:RFQ-0001"), {"QUOTED": {"product:20"}, "IN_CATEGORY": {"category:Hydraulic motors"},
                                                    "PLANNED_BUILDS": None, "SHIPPED_IN": {"shipment:SHP-1"}}),
    (("customer:1", "product:20", "shipment:SHP-1"), {"FOR_PRODUCT": {"product:20"}, "FROM_RFQ": {"rfq:RFQ-0001"}, "CARRIED": None,
                                                      "IN_CATEGORY": {"category:Hydraulic motors"}}),
    (("customer:1", "product:10", "item:MC-SHAFT-RM0002"), {"PLANNED_BUILDS": {"plan:PO-1"}, "PART_OF": {"product:10"},
                                                            "USED_IN": {"item:SA-TP-50"}, "MADE_OF": {"item:RM0002"}}),
    (("product:11", "item:RM0002"), {"PART_OF": {"product:11"}, "USED_IN": {"item:MC-SHAFT-RM0002"}, "PLANNED_BUILDS": None}),
    (("product:10", "item:SA-TP-50", "item:RM0002"), {"PART_OF": {"product:10"}, "PLANNED_BUILDS": {"plan:PO-1", "plan:PO-2"}}),
    (("product:10", "supplier:SUP03"), {"SUPPLIES": {"item:PP-MOT-1"}, "GOES_INTO": {"product:10"}}),
    (("customer:3", "supplier:SUP04"), {"SUPPLIES": {"item:PP-SEAL"}, "GOES_INTO": {"product:20"}}),
    (("product:10", PAGE), {"COVERS": {"product:10"}, "category": {"category:Trochoid pumps"}}),
])
def test_deeper_keeps_every_card_of_the_path(data, path, expected):
    found = shown(inside(*path))
    for band, cards_ in expected.items():
        assert found.get(band) == cards_, (path, band)


def test_the_middle_card_counts_only_the_related_lines(data):
    rfq = inside("customer:1", "product:20", "rfq:RFQ-0001")["node"]
    assert rfq["amount"] == 500 and rfq["sub"] == "Won · 1 line · INR 500"
    assert {f["label"]: f["value"] for f in rfq["lifecycle_facts"]}["Lines"] == "1"
    shipment = inside("product:20", "shipment:SHP-1")["node"]
    assert {f["label"]: f["value"] for f in shipment["lifecycle_facts"]}["Units"] == "5"
    category = inside("customer:1", "category:Trochoid pumps")["node"]
    assert category["sub"] == "2 products" and category["lines"] == 5
    assert category["ask"] == ("Net sales, quantity and invoices for customer Aurora Hydraulics Private Limited, category Trochoid pumps "
                               "up to today")
    part = inside("product:11", "item:MC-SHAFT-RM0002")["node"]
    assert {f["label"]: f["value"] for f in part["bom_facts"]}["Used in"] == "1"


def test_the_links_carry_the_narrowed_numbers(data):
    reply = inside("customer:1", "product:10")
    assert amounts(reply, "BOUGHT") == {"customer:1": 1300} and amounts(reply, "BUYS_AS") == {"sale_type:Domestic": 1000, "sale_type:Export": 300}
    assert next(n for n in reply["neighbours"] if n["id"] == "customer:1")["amount"] == 1300       # the way back, narrowed
    assert amounts(reply, "RFQS") == {"rfq:RFQ-0001": 1000, "rfq:RFQ-0002": 300, "rfq:RFQ-0005": 100}  # its other lines are not counted
    units = {e["target"]: e["qty_text"] for e in reply["edges"] if e["type"] in ("SHIPMENTS", "PLANNED_BUILDS")}
    assert units == {"shipment:SHP-1": "10 units", "shipment:SHP-3": "2 units", "plan:PO-1": "2 units"}


@pytest.mark.parametrize("at", ["product:10", "product:20", "category:Trochoid pumps", "sales_person:5"])
def test_all_customers_together_are_the_whole_card(data, at):
    whole = inside(at)
    parts = [inside(customer, at) for customer in linked(whole) | {"customer:3"} if customer.startswith("customer:")]
    unknown = 60 if at in ("product:10", "category:Trochoid pumps", "sales_person:5") else 0            # the Unknown customer's line
    assert sum(part["node"]["amount"] for part in parts) == whole["node"]["amount"] - unknown
    for band in {"RFQS", "SHIPMENTS", "AFTER_SALE"} & set(bands(whole)):
        found = [shown(part).get(band, set()) for part in parts]
        assert set().union(*found) == shown(whole)[band] and sum(map(len, found)) == len(shown(whole)[band]), band


def test_the_order_of_the_path_changes_nothing(data):
    one, other = inside("customer:1", "sales_person:5", "product:10"), inside("sales_person:5", "customer:1", "product:10")
    assert (one["groups"], one["edges"], one["node"]) == (other["groups"], other["edges"], {**other["node"], "ask": one["node"]["ask"]})


# ------------------------------------------------------------------ sub-lists, pages, search
def test_the_sub_lists_and_pages_reach_every_record_once(data, monkeypatch):
    monkeypatch.setattr(kg, "CATEGORY_FROM", 1)
    seen = set()
    for path in (("customer:1", "product:10"), ("sales_person:5", "customer:1"), ("customer:1", "plan:PO-1"),
                 ("customer:1", "item:RM0002"), ("product:10", "supplier:SUP03"), ("customer:1", PAGE), ("customer:1", "shipment:SHP-1")):
        whole = inside(*path)
        for band, group in zip(bands(whole), whole["groups"]):
            everything, paged = shown(whole)[band], []
            while True:
                reply = inside(*path, band=band, offset=str(len(paged)), limit="1")
                if not reply["edges"]:
                    break
                assert reply["groups"][0]["total"] == len(everything) and "categories" not in reply["groups"][0]
                paged += shown(reply)[band]
            assert set(paged) == everything and len(paged) == len(everything), (path, band)
            if "categories" in group:
                seen.add(band)
                opened = [shown(inside(*path, band=band, category=one["key"]))[band] for one in group["categories"]]
                assert [len(one) for one in opened] == [one["products"] for one in group["categories"]]
                assert set().union(*opened) == everything and sum(map(len, opened)) == group["total"]
    assert seen >= {"RFQS", "AFTER_SALE", "PARTS", "product"}
    lists = next(g for g in inside("customer:1", "product:10")["groups"] if g["edge"] == "RFQS")["categories"]
    assert [(one["key"], one["count"], one["amount"]) for one in lists] == [("won", 2, 1100), ("lost", 1, 300)]


def test_a_search_is_inside_the_path(data):
    assert linked(inside("customer:1", "product:10", q="RFQ-0003")) == set()             # another customer's
    assert linked(inside("customer:1", "product:10", q="rfq-0001")) == {"rfq:RFQ-0001"}
    assert linked(inside("customer:2", "product:10", q="aurora")) == set()
    found = inside("sales_person:5", "customer:1", q="pump")
    assert linked(found) == {"product:10"} and found["only"][0]["id"] == "sales_person:5"
    data.calls.clear()
    assert inside("customer:1", "product:10", q="x' OR 1=1 --")["edges"] == []
    assert not [sql for sql, _ in data.calls if "1=1" in sql]


# ------------------------------------------------------------------ the rest of the reply
def test_the_same_for_everyone_is_marked(data):
    whole, mine = inside("product:10"), inside("customer:1", "product:10")
    same = {band for band, group in zip(bands(mine), mine["groups"]) if group.get("same_for_all")}
    assert same == {"PARTS", "PART_SUPPLIERS", "category", "document"}
    assert all(shown(mine)[band] == shown(whole)[band] for band in same)
    part = inside("customer:1", "product:10", "item:SA-TP-50")
    assert {g["edge"] for g in part["groups"] if g.get("same_for_all")} == {"MADE_OF"}
    assert {g["edge"] for g in inside("customer:1", "plan:PO-1")["groups"] if g.get("same_for_all")} == {"MADE_OF", "ORDER_PARTS"}
    assert not [g for g in whole["groups"] if "same_for_all" in g]


def test_an_rfq_has_no_sale_type_so_it_is_left_out_and_named(data):
    reply = inside("sale_type:Domestic", "customer:1")
    assert reply["left_out"] == [{"type": "rfq", "name": "RFQs", "why": "An RFQ has no sale type, so RFQs cannot be limited to Domestic."}]
    assert "RFQS" not in bands(reply) and reply["groups"]
    assert inside("sale_type:Domestic", "customer:1", band="RFQS")["groups"][0]["total"] == 0
    assert inside("customer:1", "product:10")["left_out"] == []
    # a shipment names the invoice lines of the RFQ: they have a sale type
    assert shown(inside("sale_type:Domestic", "shipment:SHP-1"))["FROM_RFQ"] == {"rfq:RFQ-0001"}
    lost = inside("sale_type:Domestic", "rfq:RFQ-0002")
    assert lost["groups"] == [] and lost["left_out"][0]["name"] == "RFQs"


def test_the_groups_keep_their_names_and_order(data):
    for path in (("customer:1", "product:10"), ("customer:1", "rfq:RFQ-0001"), ("customer:1", "plan:PO-1"), ("product:10", "shipment:SHP-1"),
                 ("customer:1", "ticket:TKT-1"), ("product:10", "claim:CLM-1"), ("product:10", "visit:SV-0000003"),
                 ("customer:1", "serial:SN-1-001"), ("product:10", "item:RM0002"), ("product:10", "supplier:SUP01"),
                 ("customer:1", "category:Trochoid pumps"), ("customer:1", PAGE)):
        mine, whole = inside(*path), inside(path[-1])
        names = [band for band in bands(whole) if band in bands(mine)]
        assert bands(mine) == names, path
        heads = {kg._band_of(g): g for g in whole["groups"]}
        for group in mine["groups"]:
            old = heads[kg._band_of(group)]
            assert set(group) - {"same_for_all"} == set(old), (path, group, old)
            assert {k: group[k] for k in ("edge", "type", "band_name", "simulated") if k in group} == {
                k: old[k] for k in ("edge", "type", "band_name", "simulated") if k in old}
        assert {e["id"] for e in mine["edges"]} <= {e["id"] for e in whole["edges"]}, path
        text = str([(n["label"], n["sub"]) for n in mine["neighbours"]] + mine["notes"]).lower()
        assert not [word for word in ("demo", "simulated", "synthetic") if word in text]


def test_only_and_whole(data):
    reply = inside("customer:1", "sale_type:Domestic", "product:10")
    assert reply["only"] == [
        {"id": "customer:1", "type": "customer", "type_name": "Customer", "key": "1", "label": "Aurora Hydraulics Private Limited"},
        {"id": "sale_type:Domestic", "type": "sale_type", "type_name": "Sale type", "key": "Domestic", "label": "Domestic"}]
    assert reply["whole"] == {"total": None}                                     # never counted only for this
    whole = inside("product:10")
    assert inside("customer:1", "sale_type:Domestic", "product:10")["whole"] == {"total": sum(g["total"] for g in whole["groups"])}


def test_repeats_and_the_card_itself_are_ignored(data):
    reply = inside("customer:1", "customer:1", "product:10", "product:10")
    assert [one["id"] for one in reply["only"]] == ["customer:1"] and reply["node"]["amount"] == 1300
    whole, alone = inside("product:10"), inside("product:10", "product:10")
    assert {k: v for k, v in alone.items() if k not in ("only", "whole", "left_out")} == whole
    assert alone["only"] == [] and alone["left_out"] == []


def test_a_path_with_nothing_in_common_is_a_normal_reply(data):
    for path in (("customer:1", "customer:2"), ("customer:3", "product:10"), ("customer:2", "rfq:RFQ-0001"), ("customer:2", "ticket:TKT-1"),
                 ("customer:3", "item:SA-TP-50"), ("category:GCI", "supplier:SUP01"), ("customer:3", PAGE)):
        reply = inside(*path)
        assert reply["groups"] == reply["edges"] == reply["neighbours"] == [], path
        assert reply["notes"][0].startswith("Nothing here is linked to all of these cards"), path
        assert reply["node"]["id"] == path[-1]


def test_the_reply_without_only_is_unchanged(data):
    for at in ("customer:1", "product:10", "rfq:RFQ-0001", "item:RM0002"):
        reply = copy.deepcopy(inside(at))
        assert not {"only", "whole", "left_out"} & set(reply)
        inside("customer:1", at)
        assert inside(at) == reply


def test_records_not_loaded_leave_their_groups_out(data, monkeypatch):
    for module in (graph_lifecycle, graph_related.graph_guided):
        monkeypatch.setattr(module, "tables", lambda: frozenset())
    kg.clear_cache()
    assert bands(inside("customer:1", "product:10")) == ["customer", "PARTS", "PART_SUPPLIERS", "sales_person", "state", "sale_type",
                                                         "category", "document"]


@pytest.mark.parametrize("status, only, more", [
    (400, ["robot:1"], {}), (400, ["customer"], {}), (400, ["customer:abc"], {}), (400, ["rfq:bad key!"], {}), (400, ["item:"], {}),
    (400, [f"customer:{n}" for n in range(20, 27)], {}), (400, ["customer:1"], {"connections": "0"}),
    (400, ["customer:1"], {"band": "SUPPLIES"}), (400, ["customer:1"], {"band": "customer", "category": "x"}),
    (400, ["customer:1"], {"band": "RFQS", "category": "nothing"}),
    (404, ["customer:999"], {}), (404, ["customer:-1"], {}), (404, ["state:Nowhere"], {}), (404, ["item:NO-SUCH"], {}),
    (404, ["rfq:RFQ-9999"], {}), (404, ["document:none.pdf#1"], {}), (200, ["customer:1"], {})])
def test_a_bad_only_is_refused_before_any_count(signed_in, data, status, only, more):  # noqa: F811
    data.calls.clear()
    reply = get(signed_in, "api_graph_node", **{"type": "product", "id": "10", "connections": "1", "only": only, **more})
    assert reply.status_code == status
    if status != 200 and more.get("band") != "RFQS":
        assert not [sql for sql, _ in data.calls if "SUM(" in sql and "GROUP BY r.rfq_no" not in sql]


# ------------------------------------------------------------------ the real data (skipped without MySQL)
def test_real_mysql_the_biggest_pair_equals_its_own_count(real):  # noqa: F811
    customer, product = kg._rows("SELECT customer_id, product_id FROM fact_invoice_lines WHERE customer_id <> -1 AND product_id <> -1 "
                                 "GROUP BY customer_id, product_id ORDER BY COUNT(*) DESC, 1, 2 LIMIT 1")[0]
    reply = inside(f"customer:{customer}", f"product:{product}", limit="25")
    groups, pair = {g["edge"]: g for g in reply["groups"]}, [customer, product]
    where = "customer_id = %s AND product_id = %s"
    amount = kg._rows(f"SELECT SUM(net_taxable_value) FROM fact_invoice_lines WHERE {where} AND invoice_date <= CURDATE()", pair)[0][0]
    assert reply["node"]["amount"] == round(float(amount), 2) and groups["BOUGHT"]["total"] == 1
    assert groups["RFQS"]["total"] == kg._rows(f"SELECT COUNT(DISTINCT rfq_no) FROM sim_rfqs WHERE {where}", pair)[0][0]
    assert groups["SHIPMENTS"]["total"] == kg._rows(
        f"SELECT COUNT(DISTINCT invoice_number) FROM fact_invoice_lines WHERE {where} AND document_type = 'INVOICE' AND invoice_number IN "
        "(SELECT invoice_number FROM sim_shipments)", pair)[0][0]
    for group in reply["groups"]:
        if "categories" in group:
            assert sum(one["products"] for one in group["categories"]) == group["total"]


def test_real_mysql_all_customers_of_a_product_are_the_whole_product(real):  # noqa: F811
    product = kg._rows("SELECT product_id FROM fact_invoice_lines WHERE product_id <> -1 GROUP BY product_id "
                       "HAVING COUNT(DISTINCT customer_id) BETWEEN 4 AND 6 ORDER BY COUNT(*) DESC, 1 LIMIT 1")[0][0]
    whole = {g["edge"]: g["total"] for g in inside(f"product:{product}")["groups"]}
    customers = [k for k, in kg._rows("SELECT customer_id FROM sim_rfqs WHERE product_id = %s UNION SELECT customer_id FROM "
                                      "fact_invoice_lines WHERE product_id = %s", [product, product]) if k != -1]
    totals = [{g["edge"]: g["total"] for g in inside(f"customer:{k}", f"product:{product}")["groups"]} for k in customers]
    for edge in ("SHIPMENTS", "AFTER_SALE"):
        assert sum(one.get(edge, 0) for one in totals) == whole.get(edge, 0), edge
    assert warehouse.database_name() and graph_across.has("product", "RFQS")
