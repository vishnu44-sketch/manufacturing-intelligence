"""The Data Catalog page's column lineage (21-Dec): GET /api/catalog/column-lineage/<fqn> (catalog_om.column_lineage) -
one table's end-to-end lineage with every node's columns, the FAILED rules on them and the column-to-column links.

OpenMetadata is the FAKE of test_catalog.py (catalog_om._fetch replaced by saved replies); only the office service
names, every other name is made up.
Run with:  python -m pytest -q portal/tests/test_catalog_column_lineage.py
"""
import pytest

from portal import catalog_om
from portal.tests.test_catalog import (LINEAGE, SCHEMA, TOKEN, T, _case, _table, fresh, get, om,  # noqa: F401
                                       signed_in)

pytestmark = pytest.mark.django_db

FILE = 'consumer_goods_files."sales_2025.xlsx"'
MODEL = "powerbi_pbit_consumer_goods.model.sales_FCT_SALES"
DASH = "powerbi_pbit_consumer_goods.Sales Overview"


def cols(*names):
    return [(n, "VARCHAR", "") for n in names]


BRZ = _table("BRZ_SALES", "", cols("ORDER_ID", "SHIP_DATE", "QTY"))
SLV = _table("SLV_SALES_CLEAN", "", cols("ORDER_ID", "SHIP_DATE", "QUANTITY", "REGION"))
FCT = _table("FCT_SALES", "", cols("ORDER_ID", "SHIP_DATE", "QUANTITY"))
REJ = _table("SLV_SALES_REJECTED", "")
CONTAINER = {"name": "sales_2025.xlsx", "fullyQualifiedName": FILE, "dataModel": {"columns": [
    {"name": "order_id", "dataType": "VARCHAR", "dataTypeDisplay": "varchar2(20)"},
    {"name": "ship_date", "dataType": "DATE"}, {"name": "qty", "dataType": "NUMBER"}]}}
DATA_MODEL = {"name": "sales_FCT_SALES", "fullyQualifiedName": MODEL,
              "columns": [{"name": "ORDER_ID", "dataType": "STRING"}, {"name": "SHIP_DATE", "dataType": "DATE"}]}


def links(src, dst, *pairs):
    return {"columnsLineage": [{"fromColumns": [f"{src}.{a}"], "toColumn": f"{dst}.{b}"} for a, b in pairs]}


def ref(id_, kind, name, fqn):
    return {"id": id_, "type": kind, "name": name, "fullyQualifiedName": fqn}


FLOW = {
    "entity": ref("b", "table", "BRZ_SALES", T["BRZ_SALES"]),
    "nodes": [ref("f", "container", "sales_2025.xlsx", FILE), ref("s", "table", "SLV_SALES_CLEAN", T["SLV_SALES_CLEAN"]),
              ref("r", "table", "SLV_SALES_REJECTED", T["SLV_SALES_REJECTED"]),
              ref("g", "table", "FCT_SALES", T["FCT_SALES"]), ref("m", "dashboardDataModel", "sales_FCT_SALES", MODEL),
              ref("d", "dashboard", "Sales Overview", DASH)],
    "upstreamEdges": [{"fromEntity": "f", "toEntity": "b", "lineageDetails": links(
        FILE, T["BRZ_SALES"], ("order_id", "ORDER_ID"), ("ship_date", "SHIP_DATE"), ("qty", "QTY"),
        ("bogus", "NOPE"))}],                                                  # NOPE is not a BRZ_SALES column: left out
    "downstreamEdges": [
        {"fromEntity": "b", "toEntity": "s", "lineageDetails": links(
            T["BRZ_SALES"], T["SLV_SALES_CLEAN"], ("ORDER_ID", "ORDER_ID"), ("SHIP_DATE", "SHIP_DATE"),
            ("QTY", "QUANTITY"))},
        {"fromEntity": "b", "toEntity": "r"},                                   # no columns on either end
        {"fromEntity": "s", "toEntity": "g", "lineageDetails": {"columnsLineage": []}},   # dbt: no column links
        {"fromEntity": "g", "toEntity": "m", "lineageDetails": links(T["FCT_SALES"], MODEL, ("order_id", "ORDER_ID"))},
        {"fromEntity": "m", "toEntity": "d"},
        {"fromEntity": "x-unknown", "toEntity": "d"}],                          # an end not in the nodes: left out
}
RULES = [_case("R007_brz_sales_ship_date_present", "BRZ_SALES", "ship_date", "Failed", failed=4),   # lower-case column
         _case("fct_sales_row_count_check", "FCT_SALES", "", "Failed"),           # on the whole table, no code
         _case("order_id_unique", "SLV_SALES_CLEAN", "ORDER_ID", "Success"),       # passed: not listed
         _case("R12345_too_long", "SLV_SALES_CLEAN", "REGION", "Aborted")]         # not failed: not listed


@pytest.fixture
def flow(om):
    om.saved.update({f"/lineage/table/name/{T['BRZ_SALES']}": FLOW, "/dataQuality/testCases": {"data": RULES},
                     **{f"/tables/name/{t['fullyQualifiedName']}": t for t in (BRZ, SLV, FCT, REJ)},
                     f"/containers/name/{FILE}": CONTAINER, f"/dashboard/datamodels/name/{MODEL}": DATA_MODEL})
    return om


def by_name(body):
    return {n["name"]: n for n in body["nodes"]}


def col(node, name):
    return next(c for c in node["columns"] if c["name"] == name)


def test_the_reply_has_the_nodes_with_their_columns(signed_in, flow):
    r = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"])

    body = r.json()
    assert r.status_code == 200 and body["connected"] is True and body["state"] == "connected" and body["error"] is None
    assert body["center"] == T["BRZ_SALES"] and body["notes"] == []
    assert set(body) == {"connected", "state", "error", "center", "nodes", "node_edges", "column_edges", "notes"}
    assert [(n["name"], n["type"], n["layer"], n["centrable"]) for n in body["nodes"]] == [
        ("BRZ_SALES", "table", "bronze", True), ("sales_2025.xlsx", "container", "files", False),
        ("SLV_SALES_CLEAN", "table", "silver", True), ("SLV_SALES_REJECTED", "table", "silver", True),
        ("FCT_SALES", "table", "gold", True), ("sales_FCT_SALES", "dashboardDataModel", "report", False),
        ("Sales Overview", "dashboard", "report", False)]
    nodes = by_name(body)
    brz = nodes["BRZ_SALES"]
    assert brz["id"] == brz["fqn"] == T["BRZ_SALES"] and brz["service"] == "oracle_consumer_goods"
    assert set(brz) == {"id", "fqn", "name", "title", "type", "layer", "service", "centrable", "failed", "affected",
                        "table_rules", "columns", "more_upstream", "more_downstream"}
    assert not any(n["more_upstream"] or n["more_downstream"] for n in body["nodes"])   # the catalog has no more
    assert [c["name"] for c in brz["columns"]] == ["ORDER_ID", "SHIP_DATE", "QTY"]          # the table's order
    assert brz["columns"][0] == {"name": "ORDER_ID", "data_type": "varchar", "failed": False, "affected": False,
                                 "rules": []}
    assert [(c["name"], c["data_type"]) for c in nodes["sales_2025.xlsx"]["columns"]] == [
        ("order_id", "varchar2(20)"), ("ship_date", "DATE"), ("qty", "NUMBER")]             # the file's dataModel
    assert [c["name"] for c in nodes["sales_FCT_SALES"]["columns"]] == ["ORDER_ID", "SHIP_DATE"]
    assert nodes["Sales Overview"]["columns"] == [] and nodes["SLV_SALES_REJECTED"]["columns"] == []
    assert dict(flow.calls)[f"/lineage/table/name/{T['BRZ_SALES']}"] == {"upstreamDepth": 3, "downstreamDepth": 3}
    assert TOKEN not in r.content.decode()


def test_failed_columns_and_table_rules_carry_their_codes(signed_in, flow):
    nodes = by_name(get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json())

    ship = col(nodes["BRZ_SALES"], "SHIP_DATE")
    assert ship["failed"] is True and ship["affected"] is False
    assert ship["rules"] == [{"fqn": RULES[0]["fullyQualifiedName"], "code": "R007",
                              "title": "R007 brz sales ship date present", "status": "failed"}]
    assert nodes["BRZ_SALES"]["failed"] is True and nodes["BRZ_SALES"]["table_rules"] == []
    fct = nodes["FCT_SALES"]
    assert fct["failed"] is True and not any(c["failed"] for c in fct["columns"])
    assert fct["table_rules"] == [{"fqn": RULES[1]["fullyQualifiedName"], "code": "fct sales row",
                                   "title": "fct sales row count check", "status": "failed"}]
    slv = nodes["SLV_SALES_CLEAN"]                       # a passed and an aborted rule: not listed, not failed
    assert slv["failed"] is False and slv["table_rules"] == [] and all(c["rules"] == [] for c in slv["columns"])


def test_affected_follows_the_column_and_node_links(signed_in, flow):
    nodes = by_name(get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json())

    affected = {(n, c["name"]) for n, node in nodes.items() for c in node["columns"] if c["affected"]}
    assert affected == {("SLV_SALES_CLEAN", "SHIP_DATE"), ("FCT_SALES", "SHIP_DATE")}  # the model's link is ORDER_ID only
    assert {n for n, node in nodes.items() if node["affected"]} == {
        "SLV_SALES_CLEAN", "SLV_SALES_REJECTED", "FCT_SALES", "sales_FCT_SALES", "Sales Overview"}
    assert nodes["sales_2025.xlsx"]["failed"] is False and nodes["sales_2025.xlsx"]["affected"] is False


def test_the_links_are_marked_failed_from_a_failed_or_affected_end(signed_in, flow):
    body = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json()
    short = {T["BRZ_SALES"]: "BRZ", T["SLV_SALES_CLEAN"]: "SLV", T["SLV_SALES_REJECTED"]: "REJ", T["FCT_SALES"]: "FCT",
             FILE: "FILE", MODEL: "MODEL", DASH: "DASH"}

    assert [(short[e["from"]], short[e["to"]], e["failed"]) for e in body["node_edges"]] == [
        ("FILE", "BRZ", False), ("BRZ", "SLV", True), ("BRZ", "REJ", True), ("SLV", "FCT", True),
        ("FCT", "MODEL", True), ("MODEL", "DASH", True)]                     # the unknown end is left out
    assert [(short[e["from_node"]], e["from_column"], short[e["to_node"]], e["to_column"], e["failed"], e["inferred"])
            for e in body["column_edges"]] == [
        ("FILE", "order_id", "BRZ", "ORDER_ID", False, False), ("FILE", "ship_date", "BRZ", "SHIP_DATE", False, False),
        ("FILE", "qty", "BRZ", "QTY", False, False),                         # full names cut to the column; bogus -> NOPE
        ("BRZ", "ORDER_ID", "SLV", "ORDER_ID", False, False), ("BRZ", "SHIP_DATE", "SLV", "SHIP_DATE", True, False),
        ("BRZ", "QTY", "SLV", "QUANTITY", False, False),
        ("SLV", "ORDER_ID", "FCT", "ORDER_ID", False, True), ("SLV", "SHIP_DATE", "FCT", "SHIP_DATE", True, True),
        ("SLV", "QUANTITY", "FCT", "QUANTITY", False, True),                 # no column links: same names (REGION none)
        ("FCT", "ORDER_ID", "MODEL", "ORDER_ID", False, False)]              # the model's own name case


def test_without_same_name_links_only_the_catalogs_links_are_kept(signed_in, flow, monkeypatch):
    monkeypatch.setattr(catalog_om, "COLUMN_LINKS_BY_NAME", False)
    body = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json()
    assert not any(e["inferred"] for e in body["column_edges"]) and len(body["column_edges"]) == 7
    assert not col(by_name(body)["FCT_SALES"], "SHIP_DATE")["affected"]
    assert by_name(body)["FCT_SALES"]["affected"] is True                    # still downstream of a failed node


def test_a_file_without_columns_gets_the_ones_its_links_name(signed_in, om):
    """The fixture's own lineage: the file has no entity reply, the dashboard no columns; the failed rule is on
    FCT_SALES.QUANTITY (downstream end)."""
    body = get(signed_in, "api_catalog_column_lineage", T["SLV_SALES_CLEAN"]).json()
    nodes = by_name(body)
    assert nodes["sales_2025.xlsx"]["columns"] == []                         # no column links from the file
    assert col(nodes["FCT_SALES"], "QUANTITY")["failed"] is True
    assert col(nodes["FCT_SALES"], "QUANTITY")["rules"][0]["code"] == "quantity between"
    assert nodes["Sales Overview"]["affected"] is True and nodes["BRZ_SALES"]["affected"] is False
    assert [e["failed"] for e in body["node_edges"]] == [False, False, False, True]

    om.saved[f"/lineage/table/name/{T['SLV_SALES_CLEAN']}"] = {**LINEAGE, "upstreamEdges": [
        {"fromEntity": "id-file", "toEntity": "id-BRZ_SALES", "lineageDetails": links(
            "consumer_goods_files.sales_2025.xlsx", T["BRZ_SALES"], ("order_id", "ORDER_ID"))}]}
    catalog_om.clear_cache()
    nodes = by_name(get(signed_in, "api_catalog_column_lineage", T["SLV_SALES_CLEAN"]).json())
    assert nodes["sales_2025.xlsx"]["columns"] == [{"name": "order_id", "data_type": "", "failed": False,
                                                    "affected": False, "rules": []}]


def test_at_most_80_columns_with_a_note(signed_in, flow):
    flow.saved[f"/tables/name/{T['SLV_SALES_CLEAN']}"] = _table("SLV_SALES_CLEAN", "",
                                                                cols(*[f"C{i:03}" for i in range(85)]))
    body = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json()
    slv = by_name(body)["SLV_SALES_CLEAN"]
    assert [c["name"] for c in slv["columns"]][:2] == ["C000", "C001"] and len(slv["columns"]) == 80
    assert body["notes"] == ["Only the first 80 of the 85 columns of SLV_SALES_CLEAN are shown."]


def test_rule_codes():
    assert catalog_om.rule_code({"name": "R003_brz_sales_orders_ship_date_present", "title": "x"}) == "R003"
    assert catalog_om.rule_code({"name": "r12_lower", "title": "x"}) == "R12"
    assert catalog_om.rule_code({"name": "check", "title": "R0042 from the title"}) == "R0042"
    assert catalog_om.rule_code({"name": "R12345_too_long", "title": "too long a code"}) == "too long a"
    assert catalog_om.rule_code({"name": "XR001", "title": ""}) == "XR001"          # no title: the name


def test_unknown_bad_and_broken(signed_in, flow):
    empty = {"center": None, "nodes": [], "node_edges": [], "column_edges": []}
    missing = get(signed_in, "api_catalog_column_lineage", f"{SCHEMA}.NOPE")
    assert missing.status_code == 404 and {k: missing.json()[k] for k in empty} == empty
    assert get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"], type="users").status_code == 400
    flow.status[f"/lineage/table/name/{T['BRZ_SALES']}"] = (500, {"message": "boom " + TOKEN})
    broken = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"])
    assert broken.status_code == 503 and broken.json()["state"] == "unreachable" and broken.json()["nodes"] == []
    assert TOKEN not in broken.content.decode()


def test_a_table_the_token_may_not_read_has_no_columns(signed_in, flow):
    flow.status[f"/tables/name/{T['FCT_SALES']}"] = (403, {})
    nodes = by_name(get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"]).json())
    assert nodes["FCT_SALES"]["columns"] == [] and nodes["FCT_SALES"]["failed"] is True   # its table rule still shows


def test_a_refused_token_on_a_column_read_stops_the_page(signed_in, flow):
    flow.status[f"/tables/name/{T['FCT_SALES']}"] = (401, {})          # read in a worker thread
    r = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"])
    assert r.status_code == 503 and r.json()["state"] == "token_refused" and r.json()["column_edges"] == []


def test_not_connected_is_200_with_the_empty_shape(signed_in, settings, flow):
    settings.OM_URL = ""
    catalog_om.clear_cache()
    r = get(signed_in, "api_catalog_column_lineage", T["BRZ_SALES"])
    assert r.status_code == 200 and r.json()["connected"] is False and r.json()["state"] == "not_connected"
    assert r.json()["nodes"] == [] and r.json()["column_edges"] == []
    assert flow.calls == []


def test_column_lineage_needs_a_sign_in_and_is_get_only(client, flow, user):
    assert get(client, "api_catalog_column_lineage", T["BRZ_SALES"]).status_code == 401
    client.force_login(user)
    r = client.post(f"/api/catalog/column-lineage/{T['BRZ_SALES']}", data="{}", content_type="application/json")
    assert r.status_code in (403, 405) and flow.calls == []


# 22-Dec owner: where the 3-step limit cuts the chain, the edge card shows "more" and loads the next steps on click
def chain(*names):
    return {"center": names[0], "nodes": [{"fqn": n, "type": "table"} for n in names],
            "edges": [{"from": a, "to": b} for a, b in zip(names, names[1:])]}


def test_steps_before_and_after_the_centre():
    flow = chain("a", "b", "c", "d")
    flow["edges"].append({"from": "z", "to": "a"})
    up, down = catalog_om._steps("a", flow["edges"])
    assert up == {"a": 0, "z": 1} and down == {"a": 0, "b": 1, "c": 2, "d": 3}


def test_more_marks_only_edge_nodes_whose_chain_goes_on(monkeypatch):
    asked = []

    def small_lineage(fqn, kind="table", up=3, down=3):
        asked.append((fqn, up, down))
        if fqn == "d" and down:
            return {"center": "d", "edges": [{"from": "d", "to": "e"}, {"from": "d", "to": "b"}]}
        if fqn == "w" and up:
            return {"center": "w", "edges": [{"from": "c", "to": "w"}]}     # only a node already drawn
        return {"center": fqn, "edges": []}
    monkeypatch.setattr(catalog_om, "lineage", small_lineage)
    flow = chain("a", "b", "c", "d")
    flow["nodes"].append({"fqn": "w", "type": "table"})
    flow["edges"] += [{"from": "w", "to": "x1"}, {"from": "x1", "to": "x2"}, {"from": "x2", "to": "a"}]
    flow["nodes"] += [{"fqn": "x1", "type": "table"}, {"fqn": "x2", "type": "table"}]
    more = catalog_om._more_steps(flow)
    assert more == {"d": {"up": False, "down": True}, "w": {"up": False, "down": False}}
    assert sorted(asked) == [("d", 0, 1), ("w", 1, 0)]            # one small read per edge node, only that way
    # a node type the lineage API does not know is never read
    flow = chain("a", "b", "c", "d")
    flow["nodes"][-1]["type"] = "chart"
    asked.clear()
    assert catalog_om._more_steps(flow) == {"d": {"up": False, "down": False}} and asked == []


def test_more_is_left_out_when_the_catalog_refuses(monkeypatch):
    def refused(*_a, **_k):
        raise catalog_om.TokenRefused("no")
    monkeypatch.setattr(catalog_om, "_has_more", refused)
    flow = chain("a", "b", "c", "d")
    with pytest.raises(catalog_om.CatalogError):
        catalog_om._more_steps(flow)
