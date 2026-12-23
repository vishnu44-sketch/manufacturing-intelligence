"""The Knowledge graph's manufacturing drill (17-Dec, graph_bom.py + knowledge_graph.drill): item / supplier cards
of the SIMULATED BOM, drill down (MADE_OF, SUPPLIED_BY), up (USED_IN) and across (SHARES_PARTS), only related
information (the path keeps its direction, every step a real link), a finished product reached in the BOM keeps its
sales, the BOM not generated (no BOM bands, a note, never an error), MySQL down (503), and the search box.

The sales lines are test_graph_path.py's small SQLite copy of ss_gold; the BOM is a small fake of portal/bom.py's
cached read (bom._index on hand-written rows) - no live database. No AI call anywhere.
Run with:  python -m pytest -q portal/tests/test_graph_bom.py
"""
import datetime

import pytest

from portal import bom, graph_bom, graph_lifecycle
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_path import SqliteWarehouse, band, path_get
from portal.tests.test_views_ask import api_get

pytestmark = pytest.mark.django_db

REAL_DATA = graph_bom.data  # before any test patches it
DAY = datetime.date(2026, 12, 10)
OLD, NEXT = datetime.date(2024, 4, 1), datetime.date(2027, 1, 1)


def _item(code, item_type, description, supply="Buy", make="Buy", material=None, cost=None):
    return {"item_code": code, "description": description, "item_type": item_type, "make_or_buy": make,
            "supply_policy": supply, "uom": "EA", "material": material, "low_level_code": 1, "std_cost_inr": cost}


ITEMS = [
    _item("FG00010", "Finished product", "Trochoid pump TP-50", "Assemble", "Make"),
    _item("FG00011", "Finished product", "Trochoid pump TP-80", "Assemble", "Make"),
    _item("FG00020", "Finished product", "Hydraulic motor HM-250", "Assemble", "Make"),
    _item("SA-TP-50", "Subassembly", "Pump head TP-50", "Assemble", "Make", cost=1200.5),
    _item("SA-TP-80", "Subassembly", "Pump head TP-80", "Assemble", "Make"),
    _item("MC-SHAFT-RM0002", "Machined component", "Shaft machined from RM0002", "Make", "Make", "Shaft bar EN8"),
    _item("MC-ROTOR-50", "Machined component", "Rotor TP-50", "Make", "Make"),
    _item("RM0002", "Raw stock", "Shaft bar EN8 22", "Buy + outside process", material="Shaft bar EN8"),
    _item("PP-MOT-1", "Purchased part", "Motor 0.75 kW"),
    _item("PP-SEAL", "Purchased part", "Seal kit"),
    _item("CO00132", "Consumable", "Packing tape"),
    _item("PP-NPL", "Purchased part", "Nameplate"),             # a bought part on EVERY product: not "sharing"
]
PRODUCT_IDS = {"FG00010": 10, "FG00011": 11, "FG00020": 20}   # product 30 (FG00030) has no BOM


def _header(parent, rev, start, end=None, status="Released", approval="Approved"):
    return {"bom_id": f"MBOM-{parent}-{rev}", "bom_type": "MBOM", "parent_item_code": parent, "revision": rev,
            "effective_from": start, "effective_to": end, "status": status, "change_note": "", "approval_status":
            approval, "approved_by": None, "approved_at": None, "change_no": None}


HEADERS = [_header("FG00010", "A", OLD, datetime.date(2026, 12, 31), "Superseded"),
           _header("FG00010", "B", NEXT),                                       # not in force yet
           _header("FG00010", "C", OLD, status="Proposed", approval="Proposed"),  # never used
           _header("FG00011", "A", OLD), _header("FG00020", "A", OLD), _header("SA-TP-50", "A", OLD),
           _header("SA-TP-80", "A", OLD), _header("MC-SHAFT-RM0002", "A", OLD)]
LINES = {"MBOM-FG00010-A": [("SA-TP-50", 1), ("PP-MOT-1", 1), ("CO00132", 0.08), ("PP-NPL", 1)],
         "MBOM-FG00010-B": [("SA-TP-50", 1), ("PP-MOT-1", 1), ("CO00132", 0.08), ("PP-NPL", 1), ("PP-SEAL", 4)],
         "MBOM-FG00010-C": [("PP-SEAL", 9)],
         "MBOM-FG00011-A": [("SA-TP-80", 1), ("PP-MOT-1", 1), ("PP-NPL", 1)],
         "MBOM-FG00020-A": [("PP-SEAL", 2), ("CO00132", 0.5), ("PP-NPL", 1)],
         "MBOM-SA-TP-50-A": [("MC-SHAFT-RM0002", 1), ("MC-ROTOR-50", 1)],
         "MBOM-SA-TP-80-A": [("MC-SHAFT-RM0002", 2)],
         "MBOM-MC-SHAFT-RM0002-A": [("RM0002", 1.25)]}
PLANNING = {"RM0002": "SUP01", "PP-MOT-1": "SUP03", "PP-SEAL": "SUP04", "CO00132": "SUP06"}
SUPPLIERS = {"SUP01": "Synthetic Supplier 01 - castings and blanks", "SUP03": "Synthetic Supplier 03 - motors",
             "SUP04": "Synthetic Supplier 04 - seals", "SUP06": "Synthetic Supplier 06 - packaging"}
SUBCONTRACTORS = [{"vendor_id": "SUB01", "vendor_name": "Synthetic Heat Treater 01 - stress relief",
                   "service": "Stress relieving", "supply_policy": "Buy + outside process"}]


def fake_bom(items=(), headers=(), lines=None, planning=None, suppliers=None, subcontractors=()):
    """A ready BOM read in the shape of bom._read() (bom._index on the rows given)."""
    mbom = [{"bom_id": bom_id, "line_no": n, "component_item_code": code, "role": "", "qty_per": qty, "uom": "EA",
             "scrap_pct": 0, "gross_qty_per": qty, "has_substitute": "N"}
            for bom_id, rows in (lines or {}).items() for n, (code, qty) in enumerate(rows, 1)]
    data = {"ready": True, "missing": [], "missing_columns": [], "found": set(), "items": [dict(i) for i in items],
            "variants": [], "families": [], "headers": [dict(h) for h in headers], "changes": [], "ebom": [],
            "mbom": mbom, "substitutes": [], "map": [],
            "planning": [{"item_code": code, "supplier_id": sid} for code, sid in (planning or {}).items()],
            "suppliers": [{"supplier_id": sid, "supplier_name": name} for sid, name in (suppliers or {}).items()],
            "subcontractors": [dict(s) for s in subcontractors]}
    bom._index(data)
    return data


def use_bom(monkeypatch, data=None, product_ids=None):
    """The graph reads this BOM (default: a ready, empty one - the sales-only tests then see no BOM bands)."""
    data = data if data is not None else fake_bom()
    monkeypatch.setattr(graph_bom, "data", lambda: data)
    monkeypatch.setattr(graph_bom, "product_ids", lambda: dict(product_ids or {}))
    monkeypatch.setattr(bom, "today", lambda: DAY)
    # 17-Dec: the customer lifecycle not generated here (tested in test_graph_lifecycle.py): no lifecycle SQL
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: frozenset())
    graph_bom.clear_cache()


def no_bom(monkeypatch):
    def not_ready():
        raise graph_bom.NotReady("not generated")
    monkeypatch.setattr(graph_bom, "data", not_ready)
    graph_bom.clear_cache()


@pytest.fixture
def wh(monkeypatch):
    fake = SqliteWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])
    use_bom(monkeypatch, fake_bom(ITEMS, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    kg.clear_cache()
    yield fake
    kg.clear_cache()
    graph_bom.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def bands_of(reply):
    """{band: [(card id, qty_text or shared_text)]} of the BOM bands, from the edges."""
    out = {}
    for edge in reply["edges"]:
        if edge.get("simulated"):
            out.setdefault(edge["type"], []).append((edge["target"], edge.get("qty_text") or edge.get("shared_text")))
    return out


def group(reply, name):
    return next(g for g in reply["groups"] if g.get("band") == name)


def card(reply, node_id):
    return next(n for n in reply["neighbours"] if n["id"] == node_id)


# ------------------------------------------------------------------ drill down
def test_a_product_as_the_first_step_keeps_its_sales_and_shows_its_bom(wh):
    reply = kg.drill(["product:10"])
    assert reply["state"] == "open" and reply["left"] == ["customer", "sales_person", "state", "sale_type"]
    assert band(reply, "customer") == {"1": (1100, 11, 2), "2": (900, 9, 1)}        # the sales as before
    bands = bands_of(reply)
    # the revision in force today (A), not the future B nor the proposed C
    assert bands["MADE_OF"] == [("item:CO00132", "0.08 per"), ("item:PP-MOT-1", "1 per"), ("item:PP-NPL", "1 per"),
                                ("item:SA-TP-50", "1 per")]
    # across = machined components in common anywhere below (MC-SHAFT-RM0002 under both pump heads); product 20
    # shares only bought parts (the nameplate, the packing tape) - not a design sibling
    assert bands["SHARES_PARTS"] == [("product:11", "1 of 2 machined parts")]
    assert "USED_IN" not in bands and "SUPPLIED_BY" not in bands                     # a made product, used nowhere
    assert reply["bom_left"] == ["MADE_OF", "SHARES_PARTS"] and reply["bom_moves"] == []
    assert group(reply, "MADE_OF") == {"edge": "MADE_OF", "band": "MADE_OF", "type": "item", "shown": 4, "total": 4,
                                       "simulated": True, "title": "Parts it contains",
                                       "kinds": {"purchased_part": 2, "assembly": 1, "consumable": 1}}
    assert group(reply, "SHARES_PARTS")["type"] == "product" and group(reply, "SHARES_PARTS")["total"] == 1
    across = next(e for e in reply["edges"] if e["type"] == "SHARES_PARTS")
    assert (across["shared"], across["shared_of"]) == (1, 2)
    made = next(e for e in reply["edges"] if e["target"] == "item:CO00132")
    assert made["source"] == "product:10" and made["qty_per"] == 0.08
    assert card(reply, "item:SA-TP-50")["item_type"] == "Subassembly"
    assert card(reply, "item:CO00132")["item_type"] == "Consumable"
    assert card(reply, "product:11")["item_type"] == "Finished product"
    facts = {f["label"]: f["value"] for f in reply["node"]["bom_facts"]}
    assert facts["BOM in force"] == "MBOM-FG00010-A (rev A)" and facts["Components"] == "4"
    assert reply["node"]["amount"] == 1100 + 900 + 60                                  # the product's own sales
    assert reply["node"]["item_type"] == "Finished product"
    assert graph_bom.SIMULATED_NOTE in reply["notes"]


def test_drill_down_to_the_raw_material_and_its_supplier_and_subcontractor(wh):
    path = ["product:10", "item:SA-TP-50", "item:MC-SHAFT-RM0002", "item:rm0002"]
    reply = kg.drill(path)
    assert reply["bom_moves"] == ["down", "down", "down"]
    assert [n["id"] for n in reply["path"]] == ["product:10", "item:SA-TP-50", "item:MC-SHAFT-RM0002", "item:RM0002"]
    assert reply["node"]["within"] == "Trochoid pump TP-50 › Pump head TP-50 › Shaft machined from RM0002"
    assert reply["node"]["item_type"] == "Raw stock"
    bands = bands_of(reply)
    assert bands == {"SUPPLIED_BY": [("supplier:SUP01", None), ("supplier:SUB01", None)]}  # no USED_IN going down
    assert group(reply, "SUPPLIED_BY")["type"] == "supplier" and reply["bom_left"] == ["SUPPLIED_BY"]
    sub = card(reply, "supplier:SUB01")
    assert "Stress relieving" in sub["sub"] and sub["simulated"] is True and sub["item_type"] == "Subcontractor"
    assert card(reply, "supplier:SUP01")["item_type"] == "Supplier"
    end = kg.drill(path + ["supplier:SUB01"])
    assert end["state"] == "end" and end["groups"] == [] and end["notes"][0].startswith(kg.END_TEXT)
    assert end["bom_moves"] == ["down", "down", "down", "supplied"]


def test_a_product_reached_by_sales_shows_only_its_own_makeup(wh):
    reply = kg.drill(["customer:1", "product:10"])
    assert reply["state"] == reply["node"]["path_state"] == "open"
    assert reply["left"] == []                                                        # no more sales bands
    assert reply["node"]["amount"] == 1000 + 300 - 200                                 # that combination only
    assert set(bands_of(reply)) == {"MADE_OF"}                                         # no USED_IN / SHARES_PARTS
    assert {n["type"] for n in reply["neighbours"]} == {"item"}
    assert reply["notes"][0].startswith("The sales end here") and not any(
        note.startswith(kg.END_TEXT) for note in reply["notes"])
    # then down: only that product's components are offered
    down = kg.drill(["customer:1", "product:10", "item:SA-TP-50"])
    assert bands_of(down) == {"MADE_OF": [("item:MC-ROTOR-50", "1 per"), ("item:MC-SHAFT-RM0002", "1 per")]}
    assert down["bom_moves"] == ["down"]


def test_a_product_with_no_bom_still_ends_the_path(wh):
    reply = kg.drill(["customer:2", "product:30"])
    assert reply["state"] == "end" and reply["groups"] == [] and reply["bom_left"] == []
    assert reply["notes"][0].startswith(kg.END_TEXT)


# ------------------------------------------------------------------ an item as the first step
def test_an_item_as_the_first_step_shows_made_of_used_in_and_supplied_by(wh):
    reply = kg.drill(["item:MC-SHAFT-RM0002"])
    top = reply["node"]
    assert top["type"] == "item" and top["type_name"] == "Machined part" and top["simulated"] is True
    assert top["amount"] is None and top["amount_text"] == "" and top["lines"] == 0 and top["ask"] == ""
    assert top["item_type"] == "Machined component"
    facts = {f["label"]: f["value"] for f in top["bom_facts"]}
    assert facts["Item type"] == "Machined part" and facts["Used in"] == "2" and facts["Material"] == "Shaft bar EN8"
    assert bands_of(reply) == {"MADE_OF": [("item:RM0002", "1.25 per")],
                               "USED_IN": [("item:SA-TP-50", "1 per"), ("item:SA-TP-80", "2 per")]}
    assert reply["state"] == "open" and reply["left"] == [] and reply["bom_left"] == ["MADE_OF", "USED_IN"]
    raw = kg.drill(["item:RM0002"])
    assert set(bands_of(raw)) == {"USED_IN", "SUPPLIED_BY"}


def test_a_purchased_part_used_in_finished_products_shows_product_cards(wh):
    reply = kg.drill(["item:PP-MOT-1"])
    assert bands_of(reply)["USED_IN"] == [("product:10", "1 per"), ("product:11", "1 per")]
    assert group(reply, "USED_IN")["type"] == "product"
    product = card(reply, "product:10")
    assert product["label"] == "Trochoid pump TP-50" and product["sub"] == "FG00010 · Finished product"


# ------------------------------------------------------------------ 23-Dec: what an item is, and what its groups hold
@pytest.mark.parametrize("kind, key, name, item_kind, titles", [
    ("item", "MC-SHAFT-RM0002", "Machined part", "machined_part", {"MADE_OF": "Made from raw material", "USED_IN": "Used in assemblies"}),
    ("item", "RM0002", "Raw material", "raw_material", {"USED_IN": "Made into machined parts", "SUPPLIED_BY": "Supplier and subcontractor"}),
    ("item", "PP-MOT-1", "Purchased part", "purchased_part", {"USED_IN": "Used in products"}),
    ("item", "SA-TP-50", "Assembly", "assembly", {"MADE_OF": "Parts it contains", "USED_IN": "Used in products"}),
    ("item", "CO00132", "Consumable", "consumable", {"USED_IN": "Used in products"}),
    ("product", "10", "Product", "product", {"MADE_OF": "Parts it contains", "SHARES_PARTS": "Products sharing machined parts"}),
    ("supplier", "SUP01", "Supplier", "supplier", {"SUPPLIES": "Supplies raw materials"}),
    ("supplier", "SUB01", "Subcontractor", "subcontractor", {"SUPPLIES": "Processes raw materials"}),
])
def test_a_card_says_its_kind_and_each_group_what_it_holds(wh, kind, key, name, item_kind, titles):
    reply = kg.drill([f"{kind}:{key}"])
    node = reply["node"]
    assert (node["type"], node["id"], node["type_name"]) == (kind, f"{kind}:{key}", name)        # the ids stay
    assert node.get("item_kind", "product") == item_kind
    found = {g["band"]: g for g in reply["groups"] if g.get("title")}
    assert {band: g["title"] for band, g in found.items() if band in titles} == titles
    for g in found.values():
        assert sum(g["kinds"].values()) == g["total"]


def test_the_kind_comes_from_the_stored_type_never_from_the_code():
    assert graph_bom.kind_fields("Machined component") == {
        "item_type": "Machined component", "item_kind": "machined_part", "type_name": "Machined part"}
    assert graph_bom.kind_fields("Something new")["type_name"] == "Item"
    assert graph_bom.heading("USED_IN", "RM0001", {"product": 5, "assembly": 2}) == "Used in products and assemblies"
    assert graph_bom.heading("USED_IN", "X", {"assembly": 1}) == "Used in assemblies"


def test_the_search_words_for_the_kinds(wh):
    def found(text):
        return {n["item_type"] for n in kg.search(text, "item")["results"]}

    assert found("machined parts") == {"Machined component"} and found("assemblies") == {"Subassembly"}
    assert found("purchased parts") == {"Purchased part"} and found("raw materials") == {"Raw stock"}
    assert found("parts") == {"Machined component", "Purchased part"}                  # never only the bought ones


# ------------------------------------------------------------------ drill up
def test_up_from_the_raw_material_to_a_product_then_its_sales_only(wh):
    up = ["item:RM0002", "item:MC-SHAFT-RM0002", "item:SA-TP-50", "product:10"]
    reply = kg.drill(up)
    assert reply["bom_moves"] == ["up", "up", "up"]
    assert reply["left"] == ["customer", "sales_person", "state", "sale_type"]         # that product's sales bands
    assert band(reply, "customer") == {"1": (1100, 11, 2), "2": (900, 9, 1)}
    assert reply["node"]["amount"] == kg.drill(["product:10"])["node"]["amount"]
    assert "MADE_OF" not in bands_of(reply) and "SHARES_PARTS" not in bands_of(reply)  # only further up
    sales = kg.drill(up + ["customer:1"])
    old = kg.drill(["product:10", "customer:1"])
    assert sales["node"]["amount"] == old["node"]["amount"] == 1100                    # what Aurora bought of TP-50
    assert sales["left"] == old["left"] and band(sales, "sales_person") == band(old, "sales_person")
    assert [n["id"] for n in sales["path"]][-2:] == ["product:10", "customer:1"]
    # an item step that is a finished product is its product card
    assert kg.drill(["item:MC-SHAFT-RM0002", "item:SA-TP-80", "item:fg00011"])["node"]["id"] == "product:11"


def test_a_supplier_as_the_first_step_then_up_only(wh):
    reply = kg.drill(["supplier:SUP01"])
    assert reply["node"]["type"] == "supplier" and reply["node"]["simulated"] is True
    assert reply["node"]["item_type"] == "Supplier" and reply["node"]["amount"] is None
    assert bands_of(reply) == {"SUPPLIES": [("item:RM0002", None)]}
    facts = {f["label"]: f["value"] for f in reply["node"]["bom_facts"]}
    assert facts == {"Role": "Supplier", "Items supplied": "1"}
    then = kg.drill(["supplier:SUP01", "item:RM0002"])
    assert set(bands_of(then)) == {"USED_IN"} and then["bom_moves"] == ["supplies"]


# ------------------------------------------------------------------ across
def test_across_only_from_a_first_step_product(wh):
    reply = kg.drill(["product:10", "product:11"])
    assert reply["bom_moves"] == ["across"] and reply["node"]["id"] == "product:11"
    assert reply["left"] == ["customer", "sales_person", "state", "sale_type"]         # its own sales
    assert band(reply, "customer") == {"1": (700, 7, 1), "2": (70, 1, 1)}
    assert set(bands_of(reply)) == {"MADE_OF"}                                          # no second across
    assert kg.drill(["product:10", "product:11", "item:SA-TP-80"])["bom_moves"] == ["across", "down"]


# ------------------------------------------------------------------ only related information: 400 / 404
@pytest.mark.parametrize("steps, words", [
    (["item:SA-TP-50", "item:MC-SHAFT-RM0002", "item:SA-TP-80"], "does not turn back up"),     # down, then up
    (["item:RM0002", "item:MC-SHAFT-RM0002", "item:RM0002"], "only goes further up"),           # up, then down
    (["item:RM0002", "item:MC-SHAFT-RM0002", "supplier:SUP01"], "is not linked"),
    (["item:MC-SHAFT-RM0002", "item:SA-TP-50", "product:10", "item:PP-MOT-1"], "only goes further up"),
    (["item:SA-TP-50", "customer:1"], "has no sales"),
    (["supplier:SUP01", "sale_type:Domestic"], "has no sales"),
    (["customer:1", "item:SA-TP-50"], "has no bill of materials"),
    (["product:10", "item:PP-SEAL"], "is not linked"),                                         # only in revision B
    (["item:RM0002", "supplier:SUP01", "item:RM0002"], "ends the path"),                       # supplier mid-path
    (["supplier:SUP01", "item:RM0002", "supplier:SUB01"], "only goes further up"),
    (["customer:1", "product:10", "product:11"], "first step"),                                # across after sales
    (["product:10", "product:11", "product:10"], "first step"),                                # across twice
    (["product:20", "product:11"], "is not linked"),                       # only bought parts in common
    (["product:10", "product:20"], "is not linked"),                       # nameplate + tape: not machined parts
    (["product:10", "item:SA-TP-50", "item:MC-SHAFT-RM0002", "item:RM0002", "supplier:SUP01", "supplier:SUB01"],
     "ends the path"),
    (["item:SA-TP-50", "item:MC-SHAFT-RM0002", "customer:1"], "has no sales"),
    (["item:bad code!"], "letters, digits"),
    ([f"customer:{i}" for i in range(13)], "at most 12 steps"),
])
def test_a_step_that_is_not_related_is_400(signed_in, wh, steps, words):
    r = path_get(signed_in, *steps)
    assert r.status_code == 400, r.json()
    assert words in r.json()["detail"]


def test_a_sales_run_after_a_bom_product_keeps_the_old_rules(signed_in, wh):
    up = ["item:SA-TP-50", "product:10"]
    assert "twice" in path_get(signed_in, *up, "customer:1", "customer:2").json()["detail"]
    assert "fixes its state" in path_get(signed_in, *up, "customer:1", "state:Tamil Nadu").json()["detail"]
    assert "fixes its category" in path_get(signed_in, *up, "category:Trochoid pumps").json()["detail"]
    assert path_get(signed_in, *up, "customer:1", "sales_person:5").status_code == 200


def test_an_unknown_item_or_supplier_is_404(signed_in, wh):
    assert path_get(signed_in, "item:NOPE-1").status_code == 404
    assert path_get(signed_in, "supplier:SUP99").status_code == 404
    assert path_get(signed_in, "product:10", "item:NOPE-1").status_code == 404
    assert path_get(signed_in, "item:NOPE-1").json()["detail"] == "No item NOPE-1 in the bill of materials."


# ------------------------------------------------------------------ the BOM not generated / MySQL down
def test_the_bom_not_generated_gives_no_bom_bands_and_a_note(signed_in, wh, monkeypatch):
    no_bom(monkeypatch)
    reply = kg.drill(["product:10"])
    assert reply["state"] == "open" and not any(g.get("band") for g in reply["groups"])
    assert graph_bom.NOT_READY_NOTE in reply["notes"] and reply["bom_left"] == []
    end = kg.drill(["customer:1", "product:10"])
    assert end["state"] == "end" and graph_bom.NOT_READY_NOTE in end["notes"]
    assert graph_bom.NOT_READY_NOTE not in kg.drill(["customer:1"])["notes"]          # no note off a product
    r = path_get(signed_in, "item:RM0002")
    assert r.status_code == 404 and "not loaded" in r.json()["detail"]
    assert "generated" not in graph_bom.NOT_READY_NOTE and "DEPLOY.md" not in graph_bom.NOT_READY_NOTE   # 21-Dec owner
    assert "twice" in path_get(signed_in, "product:10", "product:11").json()["detail"]     # the old rule
    r = api_get(signed_in, "api_graph_search", data={"q": "raw materials", "types": "item"})
    assert r.status_code == 200 and r.json()["results"] == []


def test_mysql_down_while_reading_the_bom_is_503(signed_in, wh, monkeypatch):
    def down():
        raise bom.Unavailable(bom.MYSQL_DOWN)
    monkeypatch.setattr(graph_bom, "data", REAL_DATA)
    monkeypatch.setattr(bom, "_data", down)
    graph_bom.clear_cache()
    r = path_get(signed_in, "item:RM0002")
    assert r.status_code == 503 and r.json()["detail"] == kg.MYSQL_DOWN
    assert path_get(signed_in, "product:10").status_code == 503


# ------------------------------------------------------------------ simulated flags, the node call
def test_every_bom_node_edge_and_group_is_marked_simulated(wh):
    for steps in (["product:10"], ["item:MC-SHAFT-RM0002"], ["supplier:SUP06"], ["item:PP-MOT-1"]):
        reply = kg.drill(steps)
        bom_edges = [e for e in reply["edges"] if e["type"] in graph_bom.EDGES]
        assert bom_edges and all(e["simulated"] is True for e in bom_edges)
        bom_groups = [g for g in reply["groups"] if g.get("band")]
        assert bom_groups and all(g["simulated"] is True and g["band"] == g["edge"] for g in bom_groups)
        assert all(n["simulated"] is True and n["item_type"] for n in reply["neighbours"] if n["type"] in kg.BOM_TYPES)
        targets = {e["target"] for e in bom_edges}
        assert all(n.get("item_type") for n in reply["neighbours"] if n["id"] in targets)
    sales = kg.drill(["product:10"])
    assert not any(e.get("simulated") for e in sales["edges"] if e["type"] == "BOUGHT")


def test_the_node_call_opens_an_item_or_a_supplier_as_a_one_step_path(signed_in, wh):
    r = api_get(signed_in, "api_graph_node", data={"type": "item", "id": "MC-SHAFT-RM0002"})
    assert r.status_code == 200
    body = r.json()
    assert body["node"]["id"] == "item:MC-SHAFT-RM0002" and body["state"] == "open"
    assert {g["band"] for g in body["groups"]} == {"MADE_OF", "USED_IN"}
    sub = api_get(signed_in, "api_graph_node", data={"type": "supplier", "id": "supplier:SUB01"}).json()["node"]
    assert sub["label"] == "Heat Treater 01 - stress relief" and sub["item_type"] == "Subcontractor"  # 18-Dec
    assert api_get(signed_in, "api_graph_node", data={"type": "item", "id": "NOPE"}).status_code == 404


# ------------------------------------------------------------------ the search box
def test_search_finds_an_item_code_and_a_supplier(signed_in, wh):
    body = api_get(signed_in, "api_graph_search", data={"q": "SA-TP", "types": "item,supplier"}).json()
    assert [n["id"] for n in body["results"]] == ["item:SA-TP-50", "item:SA-TP-80"] and body["total"] == 2
    assert all(n["simulated"] is True and n["type_name"] == "Assembly" for n in body["results"])
    assert body["results"][0]["item_type"] == "Subassembly"
    body = api_get(signed_in, "api_graph_search", data={"q": "heat treater", "types": "item,supplier"}).json()
    assert [n["id"] for n in body["results"]] == ["supplier:SUB01"]
    body = api_get(signed_in, "api_graph_search", data={"q": "FG00010", "types": "item"}).json()
    assert body["results"] == []                                    # a finished product is a product card


def test_bom_type_words(signed_in, wh):
    body = api_get(signed_in, "api_graph_search", data={"q": "raw materials"}).json()
    assert body["match"] == "top" and body["match_type"] == "item"
    assert [n["id"] for n in body["results"]] == ["item:RM0002"] and body["total"] == 1
    body = api_get(signed_in, "api_graph_search", data={"q": "suppliers"}).json()
    assert [n["id"] for n in body["results"]] == ["supplier:SUB01", "supplier:SUP01", "supplier:SUP03",
                                                  "supplier:SUP04", "supplier:SUP06"]
    body = api_get(signed_in, "api_graph_search", data={"q": "components shaft"}).json()
    assert body["match"] == "type" and [n["id"] for n in body["results"]] == ["item:MC-SHAFT-RM0002"]
    assert body["note"] == '1 components matching "shaft" (by code)'               # 18-Dec: no "simulated"


# ------------------------------------------------------------------ browse keeps its old rules
def test_browse_with_steps_keeps_the_old_rules(wh):
    with pytest.raises(kg.BadRequest, match="Unknown node type"):
        kg.browse("customer", steps=["item:RM0002"])
    with pytest.raises(kg.BadRequest, match="twice"):
        kg.browse("customer", steps=["product:10", "product:11"])
    with pytest.raises(kg.BadRequest, match="at most 6 steps"):
        kg.browse("customer", steps=[f"state:S{i}" for i in range(7)])
    with pytest.raises(kg.BadRequest):
        kg.browse("item")
    with pytest.raises(kg.BadRequest, match="Unknown node type"):
        kg.parse_path(["supplier:SUP01"])


def test_sharing_parts_counts_only_machined_components_below_the_products(wh, monkeypatch):
    """A bought part on every product (the nameplate) never makes two products siblings; machined components count
    wherever they sit below the product (FG -> SA -> MC), and the band ranks the most shared first."""
    items = ITEMS + [_item("FG00012", "Finished product", "Trochoid pump TP-90", "Assemble", "Make"),
                     _item("SA-TP-90", "Subassembly", "Pump head TP-90", "Assemble", "Make")]
    lines = dict(LINES, **{"MBOM-FG00012-A": [("SA-TP-90", 1), ("PP-NPL", 1)],
                           "MBOM-SA-TP-90-A": [("MC-SHAFT-RM0002", 1), ("MC-ROTOR-50", 1)]})
    headers = HEADERS + [_header("FG00012", "A", OLD), _header("SA-TP-90", "A", OLD)]
    use_bom(monkeypatch, fake_bom(items, headers, lines, PLANNING, SUPPLIERS, SUBCONTRACTORS),
            dict(PRODUCT_IDS, FG00012=12))
    reply = kg.drill(["product:10"])
    assert bands_of(reply)["SHARES_PARTS"] == [("product:12", "2 of 2 machined parts"),
                                               ("product:11", "1 of 2 machined parts")]
    assert group(reply, "SHARES_PARTS")["total"] == 2                       # not product 20 (nameplate only)
    one = kg.drill(["product:11"])
    assert bands_of(one)["SHARES_PARTS"] == [("product:10", "1 of 1 machined part"),
                                             ("product:12", "1 of 1 machined part")]
    assert kg.drill(["product:20"])["bom_left"] == ["MADE_OF"]              # no machined part: no across band


def test_names_are_shown_without_the_generator_tags(wh, monkeypatch):
    """18-Dec (owner): no 'synthetic' in the page - an item's ' (synthetic item)' tag and a supplier's 'Synthetic '
    head are left out of the reply (the data keeps them)."""
    assert graph_bom.plain_name("Shaft TP-50 (synthetic item)") == "Shaft TP-50"
    assert graph_bom.plain_name("Synthetic Road Carrier 01") == "Road Carrier 01"
    # 23-Dec (owner): a machined part never carries its raw material's name
    assert graph_bom.plain_name("Ground pump shaft from Shaft FC200 type 2 (synthetic item)") == "Ground pump shaft"
    assert graph_bom.plain_name("Shaft FC200 type 2") == "Shaft FC200 type 2"
    assert graph_bom.plain_name("Seal kit") == "Seal kit" and graph_bom.plain_name(None) == ""
    items = [dict(i, description=f"{i['description']} (synthetic item)") if i["item_code"] == "PP-MOT-1" else i
             for i in ITEMS]
    use_bom(monkeypatch, fake_bom(items, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    reply = kg.drill(["item:PP-MOT-1"])
    assert reply["node"]["label"] == "Motor 0.75 kW"
    supplier = kg.drill(["supplier:SUP03"])["node"]
    assert supplier["label"] == "Supplier 03 - motors"
