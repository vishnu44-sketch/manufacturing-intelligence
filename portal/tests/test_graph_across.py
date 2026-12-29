"""The wider connections of the Knowledge graph (28-Dec, graph_across.py): from ANY card to any other. Every link is there
from both of its cards, every card type is reached in a walk from one customer, the sub-lists (Won / Lost, Delivered,
Made / Bought, tickets / claims / visits, categories) add up to their group, the pages reach every card once, the search
is over every group, a bad value is a 400.

The records are test_graph_guided.py's small SQLite copy; the last tests read the real read-only MySQL (skipped without it).
Run with:  python -m pytest -q portal/tests/test_graph_across.py
"""
import collections

import pytest

from portal import graph_across, graph_bom, graph_guided, graph_lifecycle
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_guided import signed_in, wh  # noqa: F401
from portal.tests.test_knowledge_graph import get

pytestmark = pytest.mark.django_db

DOCUMENT = {"id": "catalogue.pdf#1", "source": "catalogue.pdf", "title": "Catalogue", "page": 1,
            "text": "Trochoid pumps (TP series) for coolant."}
LISTED = {"RFQS", "SHIPMENTS", "AFTER_SALE", "PLANNED_BUILDS", "PARTS", "ORDER_PARTS", "PART_OF", "GOES_INTO", "COVERS"}


@pytest.fixture
def cards(wh, monkeypatch):  # noqa: F811
    def read(sql, params=(), max_rows=500):  # SQLite has no "(SELECT ... LIMIT n) UNION ALL (...)": the same as derived tables
        return wh(sql.replace("(SELECT '", "SELECT * FROM (SELECT '") if sql.startswith("(") else sql, params, max_rows)
    wh.db.execute("ALTER TABLE dim_customers ADD COLUMN customer_code TEXT")
    monkeypatch.setattr(warehouse, "run_select_params", read)
    monkeypatch.setattr(kg, "document_pages", lambda: [DOCUMENT])
    kg.clear_cache()
    return wh


def of(node_id, **params):
    kind, key = node_id.split(":", 1)
    return kg.node(kind, key, connections=True, **{"limit": "50", **params})


def bands(reply):
    return [group.get("band") or group["type"] for group in reply["groups"]]


def linked(reply, edge=None):
    """{card id} linked to the middle card (by one edge type)."""
    me = reply["node"]["id"]
    return {e["target"] if e["source"] == me else e["source"] for e in reply["edges"] if edge in (None, e["type"])}


def walk(start):
    """{card id: its whole reply} of every card reached from one."""
    replies, todo = {}, [start]
    while todo:
        at = todo.pop()
        if at not in replies:
            replies[at] = of(at)
            todo += linked(replies[at])
    return replies


# ------------------------------------------------------------------ from any card to any other
def test_every_card_type_is_reached_from_a_customer_and_back(cards):
    replies = walk("customer:1")
    assert {at.split(":")[0] for at in replies} == {*kg.GRAPH_TYPES, "visit"}
    for at, reply in replies.items():
        assert reply["node"]["id"] == at and reply["node"]["label"] and reply["groups"], at
        assert kg.node(*at.split(":", 1))["node"]["id"] == at                      # its own information on a click
        assert len(set(bands(reply))) == len(reply["groups"]), at
        for group in reply["groups"]:
            assert group["shown"] == group["total"] == len(linked(reply, group["edge"])), (at, group)


def test_every_added_link_is_there_from_its_other_card(cards):
    replies, seen = walk("customer:1"), collections.Counter()
    for at, reply in replies.items():
        for band in graph_across.GROUPS[at.split(":")[0]]:
            for other in linked(reply, band):
                seen[(at.split(":")[0], band)] += 1
                assert at in linked(replies[other]), (at, band, other)
    # PART_OF: only where Used in is not the same list; every other added group was seen
    assert {(kind, band) for kind, added in graph_across.GROUPS.items() for band in added} - set(seen) <= {
        ("claim", "SUSPECTED_IN"), ("item", "SUSPECTED_IN")}


def test_the_groups_are_in_the_order_of_the_page(cards):
    assert bands(of("customer:1")) == ["product", "RFQS", "SHIPMENTS", "AFTER_SALE", "sales_person", "state", "sale_type"]
    assert bands(of("product:10")) == ["customer", "RFQS", "PARTS", "PLANNED_BUILDS", "SHIPMENTS", "PART_SUPPLIERS", "AFTER_SALE",
                                       "sales_person", "state", "sale_type", "category", "document"]
    assert bands(of("rfq:RFQ-0001")) == ["RFQ_FROM", "QUOTED_BY", "QUOTED", "PLANNED_BUILDS", "SHIPPED_IN", "IN_STATE", "IN_CATEGORY"]
    assert bands(of("sale_type:Domestic"))[-1] == "SHIPMENTS" and "RFQS" not in bands(of("sale_type:Domestic"))


def test_the_links_are_the_records_own(cards):
    assert linked(of("rfq:RFQ-0001"), "PLANNED_BUILDS") == {"plan:PO-1"}
    assert linked(of("rfq:RFQ-0001"), "SHIPPED_IN") == {"shipment:SHP-1", "shipment:SHP-3"}
    assert linked(of("shipment:SHP-2"), "FROM_RFQ") == {"rfq:RFQ-0003"}
    assert linked(of("plan:PO-1"), "FROM_RFQ") == {"rfq:RFQ-0001", "rfq:RFQ-0003"}
    assert "PLANNED_BUILDS" not in bands(of("rfq:RFQ-0002"))                          # a lost one was never built
    assert linked(of("item:RM0002"), "PLANNED_BUILDS") == {"plan:PO-1", "plan:PO-2"}   # used in a part's own order
    assert linked(of("shipment:SHP-1"), "AFTER_SALE") == {"ticket:TKT-1", "claim:CLM-1", "visit:SV-0000001", "visit:SV-0000002",
                                                          "visit:SV-0000003"}
    assert linked(of("ticket:TKT-1"), "VISITS") == {"visit:SV-0000003"}
    assert linked(of("visit:SV-0000001")) >= {"serial:SN-1-001", "plan:PO-1", "customer:1", "product:10", "shipment:SHP-1"}
    assert not {"SERVICE", "WARRANTY"} & set(bands(of("visit:SV-0000001")))           # no complaint: no ticket


def test_an_so_number_used_again_on_another_day_links_nothing(cards):
    row = list(cards.one("SELECT * FROM sim_rfqs WHERE rfq_no = 'RFQ-0001' AND rfq_line_no = 1")[0])
    row[0], row[17] = "RFQ-0009", "2024-01-01"
    cards.db.execute(f"INSERT INTO sim_rfqs VALUES ({', '.join(['?'] * len(row))})", row)
    kg.clear_cache()
    assert not {"SHIPPED_IN", "PLANNED_BUILDS"} & set(bands(of("rfq:RFQ-0009")))
    assert linked(of("shipment:SHP-1"), "FROM_RFQ") == {"rfq:RFQ-0001"}


def test_every_record_part_and_supplier_card_has_its_facts(cards):
    for at in ("customer:1", "plan:PO-1", "shipment:SHP-1", "serial:SN-1-001", "item:SA-TP-50"):
        for node in of(at)["neighbours"]:
            if node["type"] not in kg.NODE_TYPES:
                assert node["facts"] and node["simulated"] is True, (at, node["id"])
    visit = kg.node("visit", "sv-0000001")["node"]
    assert {f["label"]: f["value"] for f in visit["lifecycle_facts"]}["Serial"] == "SN-1-001"


# ------------------------------------------------------------------ sub-lists, pages, search
def test_the_sub_lists_add_up_and_open(cards, monkeypatch):
    monkeypatch.setattr(kg, "CATEGORY_FROM", 1)
    seen = {}
    for at in walk("customer:1"):
        for group in of(at)["groups"]:
            if group["edge"] not in LISTED or "categories" not in group:
                continue
            lists = group["categories"]
            assert sum(one["count"] for one in lists) == group["total"] and all(one["products"] == one["count"] for one in lists)
            opened = [linked(of(at, band=group["band"], category=one["key"])) for one in lists]
            assert [len(found) for found in opened] == [one["count"] for one in lists]
            assert set().union(*opened) == linked(of(at), group["edge"])
            seen.setdefault(group["band"], set()).update(one["label"] for one in lists)
    assert seen["RFQS"] == {"Won", "Lost"} and seen["PARTS"] == {"Made", "Bought"}
    assert seen["AFTER_SALE"] == {"Open tickets", "Closed tickets", "Warranty claims", "Service visits"}
    won = next(g for g in of("customer:1")["groups"] if g["edge"] == "RFQS")["categories"][0]
    assert (won["key"], won["count"], won["amount"]) == ("won", 3, 1000 + 500 + 600 + 1400 + 100)


def test_few_cards_have_no_sub_lists(cards):
    assert not [g for g in of("customer:1")["groups"] if g.get("band") and "categories" in g]


@pytest.mark.parametrize("at, band", [("customer:1", "RFQS"), ("customer:2", "SHIPMENTS"), ("customer:1", "AFTER_SALE"),
                                      ("product:10", "PARTS"), ("product:10", "PLANNED_BUILDS"), ("plan:PO-1", "ORDER_PARTS"),
                                      ("supplier:SUP01", "GOES_INTO"), ("document:catalogue.pdf#1", "COVERS")])
def test_the_pages_reach_every_card_once(cards, at, band):
    whole = [e["target"] for e in of(at)["edges"] if e["type"] == band]
    paged = []
    while True:
        reply = of(at, band=band, offset=str(len(paged)), limit="1")
        assert bands(reply) == [band] and reply["groups"][0]["total"] == len(whole)
        if not reply["edges"]:
            break
        paged += [e["target"] for e in reply["edges"]]
    assert paged == whole and len(set(paged)) == len(paged) > 0


def listed(reply, band):
    """The cards of a group in the order the page lists them."""
    me = reply["node"]["id"]
    return [e["target"] if e["source"] == me else e["source"] for e in reply["edges"] if e["type"] == band]


def paged(at, band, **params):
    found = []
    while len(found) < 50:
        more = listed(of(at, band=band, offset=str(len(found)), limit="1", **params), band)
        if not more:
            break
        found += more
    return found


def test_rfqs_the_biggest_amount_first_whole_related_and_filtered(cards):
    cards.db.execute("UPDATE sim_rfqs SET qty = 90 WHERE rfq_no = 'RFQ-0002'")          # a lost one bigger than every won one
    cards.db.execute("UPDATE sim_rfqs SET qty = 7, quoted_unit_price_inr = 200 WHERE rfq_no = 'RFQ-0005'")  # as much as RFQ-0004
    kg.clear_cache()
    order = ["rfq:RFQ-0002", "rfq:RFQ-0001", "rfq:RFQ-0004", "rfq:RFQ-0005"]
    assert listed(of("customer:1"), "RFQS") == paged("customer:1", "RFQS") == order
    assert paged("customer:1", "RFQS", category="won") == order[1:]
    assert listed(of("customer:1", q="rfq-000"), "RFQS") == order
    inside = dict(only=["product:10"])
    assert listed(of("customer:1", **inside), "RFQS") == paged("customer:1", "RFQS", **inside) == ["rfq:RFQ-0002", "rfq:RFQ-0005", "rfq:RFQ-0001"]


def test_an_rfq_without_a_quote_comes_last(cards):
    cards.db.execute("UPDATE sim_rfqs SET quoted_unit_price_inr = NULL, status = 'No quote' WHERE rfq_no = 'RFQ-0001'")
    kg.clear_cache()
    assert paged("customer:1", "RFQS")[-1] == "rfq:RFQ-0001"


DAYS = {"shipment": ("sim_shipments", "shipment_no", "shipped_at"), "plan": ("sim_production_orders", "order_no", "planned_finish"),
        "ticket": ("sim_service_tickets", "ticket_no", "opened_at"), "claim": ("sim_warranty_claims", "claim_no", "claim_date"),
        "visit": ("sim_service_visits", "visit_no", "visit_date")}


@pytest.mark.parametrize("only", [[], ["customer:1"]])
def test_shipments_orders_and_service_the_newest_first_on_every_card(cards, only):
    cards.db.execute("UPDATE sim_shipments SET shipped_at = '2024-06-20 15:00:00' WHERE shipment_no = 'SHP-3'")  # not the order of the numbers
    kg.clear_cache()
    seen = set()
    for at in walk("customer:1"):
        reply = of(at, only=only)
        for group in reply["groups"]:
            if group["type"] not in DAYS or group["total"] < 2:
                continue
            band = group["edge"]
            found = listed(reply, band)
            days = []
            for one in found:
                table, column, day = DAYS[one.split(":")[0]]
                days.append(str(cards.one(f"SELECT {day} FROM {table} WHERE {column} = '{one.split(':')[1]}'")[0][0])[:10])
            assert days == sorted(days, reverse=True), (at, band, found)
            assert paged(at, band, only=only) == found
            seen.add((at.split(":")[0], band))
    assert seen >= {("customer", "SHIPMENTS"), ("customer", "AFTER_SALE")} | (set() if only else {("rfq", "SHIPPED_IN")})


def test_the_search_is_over_every_group_and_only_a_parameter(cards):
    found = of("customer:1", q="rfq-0002")
    assert linked(found) == {"rfq:RFQ-0002"} and found["neighbours"][0]["category"] == "lost"
    assert linked(of("customer:1", q="SHP-3")) == {"shipment:SHP-3"}
    assert linked(of("product:10", q="mc-shaft"), "PARTS") == {"item:MC-SHAFT-RM0002"}
    cards.calls.clear()
    nothing = of("customer:1", q="x' OR 1=1 --")
    assert nothing["edges"] == [] and nothing["groups"] == []
    assert not [sql for sql, _ in cards.calls if "1=1" in sql]
    assert of("customer:1", q="%")["edges"] == []                                     # its own sign, not a pattern


@pytest.mark.parametrize("params", [
    {"type": "customer", "id": "1", "band": "PARTS"}, {"type": "customer", "id": "1", "band": "RFQS", "category": "nothing"},
    {"type": "customer", "id": "1", "category": "won"}, {"type": "customer", "id": "1", "band": "RFQS", "offset": "-1"},
    {"type": "rfq", "id": "RFQ-0001", "band": "SHIPMENTS"}, {"type": "sale_type", "id": "Domestic", "band": "RFQS"},
    {"type": "visit", "id": "bad key!"}, {"type": "customer", "id": "1", "offset": "5"}])
def test_a_bad_value_is_a_400(signed_in, cards, params):  # noqa: F811
    assert get(signed_in, "api_graph_node", connections="1", **params).status_code == 400


def test_an_unknown_visit_is_a_404(signed_in, cards):  # noqa: F811
    assert get(signed_in, "api_graph_node", type="visit", id="SV-9").status_code == 404
    assert get(signed_in, "api_graph_node", type="visit", id="SV-9", connections="1").status_code == 404


def test_records_not_loaded_leave_their_groups_out(cards, monkeypatch):
    for module in (graph_lifecycle, graph_guided):
        monkeypatch.setattr(module, "tables", lambda: frozenset())
    kg.clear_cache()
    assert bands(of("customer:1")) == ["product", "sales_person", "state", "sale_type"]
    assert "PARTS" in bands(of("product:10")) and "PLANNED_BUILDS" not in bands(of("product:10"))


def test_the_plain_replies_stay_as_they_were(cards):
    assert bands(kg.node("customer", "1")) == ["product", "sales_person", "state", "sale_type"]
    assert not set(bands(kg.node("rfq", "RFQ-0001"))) & {"PLANNED_BUILDS", "IN_STATE", "SHIPPED_IN"}


def test_the_bom_index_is_kept_until_new_data_and_then_read_again(cards, monkeypatch):
    generation, reads = [1], []
    monkeypatch.setattr(kg, "DATA_CHECK_SECONDS", 60)
    monkeypatch.setattr(kg, "check_data_version", lambda now=None: generation[0])
    read = graph_bom.data
    monkeypatch.setattr(graph_bom, "data", lambda: reads.append(1) or read())
    graph_bom.clear_cache()
    first = graph_bom.index()
    assert graph_bom.index() is first and len(reads) == 1
    generation[0] = 2
    graph_bom.index()
    assert len(reads) == 2
    graph_bom.clear_cache()


# ------------------------------------------------------------------ the real data (skipped without MySQL)
@pytest.fixture
def real():
    try:
        if not {"sim_rfqs", "sim_shipments", "sim_service_visits", "sim_order_requirements"} <= graph_guided.tables():
            pytest.skip("the lifecycle records are not loaded")
    except Exception as exc:
        pytest.skip(f"read-only MySQL not available: {exc}")
    kg.clear_cache()
    with warehouse.one_connection():
        yield
    kg.clear_cache()


def needle(node):
    """The text that finds a card among another's connections."""
    if node["type"] == "product":
        return node["sub"].split(" · ")[0]
    return node["label"] if node["type"] in kg.NODE_TYPES else node["key"]


def test_real_mysql_the_groups_of_the_biggest_customer(real):
    key = kg._rows("SELECT customer_id FROM fact_invoice_lines WHERE customer_id <> -1 GROUP BY customer_id "
                   "ORDER BY COUNT(*) DESC, customer_id LIMIT 1")[0][0]
    counts = {"RFQS": "COUNT(DISTINCT rfq_no) FROM sim_rfqs", "SHIPMENTS": "COUNT(*) FROM sim_shipments"}
    reply = of(f"customer:{key}", limit="25")
    assert bands(reply)[:4] == ["product", "RFQS", "SHIPMENTS", "AFTER_SALE"]
    groups = {g["edge"]: g for g in reply["groups"]}
    for edge, count in counts.items():
        assert groups[edge]["total"] == kg._rows(f"SELECT {count} WHERE customer_id = %s", [key])[0][0]
    service = sum(kg._rows(f"SELECT COUNT(*) FROM {table} WHERE customer_id = %s", [key])[0][0]
                  for table in ("sim_service_tickets", "sim_warranty_claims", "sim_service_visits"))
    assert groups["AFTER_SALE"]["total"] == service
    for group in reply["groups"]:
        if "categories" in group:
            assert sum(one["products"] for one in group["categories"]) == group["total"]


def test_real_mysql_a_walk_from_a_customer_reaches_every_type_and_goes_back(real):
    """One card of each new type at a time, each found again from its other card."""
    at = "customer:" + str(kg._rows("SELECT customer_id FROM sim_warranty_claims ORDER BY claim_no LIMIT 1")[0][0])
    seen, todo = {}, [at]
    while todo:
        at = todo.pop(0)
        reply = of(at, limit="5")
        seen[at.split(":")[0]] = at
        for group in reply["groups"]:
            others = linked(reply, group["edge"])
            for one in group.get("categories", []) if group["edge"] == "AFTER_SALE" else []:  # the newest are all visits
                others |= linked(of(at, band="AFTER_SALE", category=one["key"], limit="1"))
            for other in sorted(others):
                kind = other.split(":")[0]
                if kind in seen or any(one.startswith(f"{kind}:") for one in todo):
                    continue
                todo.append(other)
                if group["edge"] in graph_across.BANDS and graph_across.has(reply["node"]["type"], group["edge"]):
                    assert at in linked(of(other, q=needle(reply["node"])[:100])), (at, group["edge"], other)
    assert set(seen) >= {*kg.GRAPH_TYPES, "visit"} - {"document"}
