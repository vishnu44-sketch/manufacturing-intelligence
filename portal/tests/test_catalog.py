"""The Data Catalog page (21-Dec): /api/catalog/... (catalog_api.py, catalog_om.py) and its page robot (page_help.py,
page "catalog").

OpenMetadata is a FAKE: catalog_om._fetch (the only place that talks to the server) is replaced by saved replies by
path - no real server is called. The AI is the FakeAI of test_agent (no Groq call). The fake catalog uses only the
office service names (oracle_consumer_goods, airflow_consumer_goods, consumer_goods_files,
powerbi_pbit_consumer_goods); every other name is made up.
Run with:  python -m pytest -q portal/tests/test_catalog.py
"""
import json
import logging

import httpx
import pytest
from django.urls import reverse

from portal import catalog_om, page_help
from portal.models import Question
from portal.tests.test_agent import BACKUP, MAIN, use_fake_ai

pytestmark = pytest.mark.django_db

TOKEN = "om-bot-token-never-shown-123"
SCHEMA = "oracle_consumer_goods.default.VISHNU_AROHA26"
T = {name: f"{SCHEMA}.{name}" for name in
     ("BRZ_SALES", "SLV_SALES_CLEAN", "SLV_SALES_REJECTED", "DIM_PRODUCT", "FCT_SALES", "RPT_MONTHLY_SALES", "AUDIT_LOG")}
DAY_MS = 86400 * 1000
RUN_MS = 1766217600000          # 2025-12-20T08:00:00Z


def _table(name, description="", columns=(), data_model=None):
    item = {"id": f"id-{name}", "name": name, "fullyQualifiedName": T[name], "description": description,
            "tableType": "Regular", "service": {"name": "oracle_consumer_goods", "type": "databaseService"},
            "databaseSchema": {"name": "VISHNU_AROHA26"}, "database": {"name": "default"},
            "columns": [{"name": c, "dataType": t, "dataTypeDisplay": t.lower(), "description": d} for c, t, d in columns],
            "tags": [{"tagFQN": "Tier.Tier1"}], "owners": [{"name": "data-team", "displayName": "Data team"}]}
    if data_model:
        item["dataModel"] = data_model
    return item


SALES_CLEAN = _table("SLV_SALES_CLEAN", "Clean sales lines from the bronze load.",
                     [("ORDER_ID", "NUMBER", "Order number"), ("QUANTITY", "NUMBER", "Units sold"),
                      ("REGION", "VARCHAR", "")],
                     {"modelType": "DBT", "sql": "select order_id, quantity, region from brz_sales where quantity > 0",
                      "rawSql": "select * from {{ ref('brz_sales') }}", "path": "models/silver/slv_sales_clean.sql"})
TABLES = [_table("BRZ_SALES", "Raw sales lines.", [("ORDER_ID", "VARCHAR", "")]), SALES_CLEAN,
          _table("SLV_SALES_REJECTED", "Rows that failed the checks."), _table("DIM_PRODUCT", "Products."),
          _table("FCT_SALES", "Sales facts.", [("QUANTITY", "NUMBER", "Units")]),
          _table("RPT_MONTHLY_SALES", "Monthly report table."), _table("AUDIT_LOG", "Load audit.")]


def _case(name, table, column, status, message="", failed=None, ts=RUN_MS):
    link = f"<#E::table::{T[table]}" + (f"::columns::{column}>" if column else ">")
    case = {"id": f"tc-{name}", "name": name, "fullyQualifiedName": f"{T[table]}.{column + '.' if column else ''}{name}",
            "displayName": name.replace("_", " "), "entityLink": link, "testDefinition": {"name": "columnValuesToBeNotNull"},
            "testSuite": {"name": "suite"}}
    if status:
        case["testCaseResult"] = {"timestamp": ts, "testCaseStatus": status, "result": message,
                                  "failedRows": failed, "passedRows": 100, "failedRowsPercentage": 4.5}
    return case


CASES = [_case("order_id_not_null", "SLV_SALES_CLEAN", "ORDER_ID", "Success", "Found 0 null values."),
         _case("quantity_between", "FCT_SALES", "QUANTITY", "Failed", "Found 7 values outside 1..1000.", failed=7),
         _case("row_count_check", "DIM_PRODUCT", "", None)]
FAILED_FQN = CASES[1]["fullyQualifiedName"]

LINEAGE = {
    "entity": {"id": "id-SLV_SALES_CLEAN", "type": "table", "name": "SLV_SALES_CLEAN",
               "fullyQualifiedName": T["SLV_SALES_CLEAN"]},
    "nodes": [{"id": "id-file", "type": "container", "name": "sales_2025.xlsx",
               "fullyQualifiedName": "consumer_goods_files.sales_2025.xlsx"},
              {"id": "id-BRZ_SALES", "type": "table", "name": "BRZ_SALES", "fullyQualifiedName": T["BRZ_SALES"]},
              {"id": "id-FCT_SALES", "type": "table", "name": "FCT_SALES", "fullyQualifiedName": T["FCT_SALES"]},
              {"id": "id-dash", "type": "dashboard", "name": "Sales Overview",
               "fullyQualifiedName": "powerbi_pbit_consumer_goods.Sales Overview"}],
    "upstreamEdges": [{"fromEntity": "id-file", "toEntity": "id-BRZ_SALES"},
                      {"fromEntity": "id-BRZ_SALES", "toEntity": "id-SLV_SALES_CLEAN", "lineageDetails": {
                          "columnsLineage": [{"fromColumns": [f"{T['BRZ_SALES']}.ORDER_ID"],
                                              "toColumn": f"{T['SLV_SALES_CLEAN']}.ORDER_ID"}],
                          "pipeline": {"name": "consumer_goods_pipeline"}}}],
    "downstreamEdges": [{"fromEntity": "id-SLV_SALES_CLEAN", "toEntity": "id-FCT_SALES"},
                        {"fromEntity": "id-FCT_SALES", "toEntity": "id-dash"},
                        {"fromEntity": "id-unknown", "toEntity": "id-dash"}],   # an end not in the nodes: left out
}


def replies():
    """The saved OpenMetadata replies by path (a function of the params for the paged / filtered ones)."""
    return {
        "/services/databaseServices": {"data": [{"name": "oracle_consumer_goods", "serviceType": "Oracle"}], "paging": {}},
        "/services/pipelineServices": {"data": [{"name": "airflow_consumer_goods", "serviceType": "Airflow"}]},
        "/services/storageServices": {"data": [{"name": "consumer_goods_files", "serviceType": "CustomStorage"}]},
        "/services/dashboardServices": {"data": [{"name": "powerbi_pbit_consumer_goods", "serviceType": "PowerBI"}]},
        "/tables": lambda p: {"data": TABLES[:4], "paging": {"after": "page2"}} if not p.get("after")
        else {"data": TABLES[4:], "paging": {}},
        "/dataQuality/testCases": {"data": CASES, "paging": {"total": 3}},
        "/pipelines": {"data": [{"name": "consumer_goods_pipeline", "fullyQualifiedName": "airflow_consumer_goods.consumer_goods_pipeline",
                                 "service": {"name": "airflow_consumer_goods"}, "tasks": [{}, {}, {}],
                                 "pipelineStatus": {"executionStatus": "Successful", "timestamp": RUN_MS}}]},
        "/dashboards": {"data": [{"name": "Sales Overview", "service": {"name": "powerbi_pbit_consumer_goods"},
                                  "charts": [{}, {}, {}]}]},
        "/containers": {"data": [{"name": f"file_{i}.xlsx"} for i in range(5)]},
        **{f"/tables/name/{t['fullyQualifiedName']}": t for t in TABLES},
        f"/dataQuality/testCases/name/{FAILED_FQN}": CASES[1],
        f"/dataQuality/testCases/testCaseResults/{FAILED_FQN}": {"data": [
            {"timestamp": RUN_MS - 2 * DAY_MS, "testCaseStatus": "Success", "result": "ok", "failedRows": 0},
            {"timestamp": RUN_MS, "testCaseStatus": "Failed", "result": "Found 7 values outside 1..1000.", "failedRows": 7},
            {"timestamp": RUN_MS - DAY_MS, "testCaseStatus": "Failed", "result": "Found 3 values", "failedRows": 3}]},
        "/dataQuality/testCases/tc-quantity_between/failedRowsSample": {
            "columns": ["ORDER_ID", "QUANTITY"], "rows": [["A-1", 0], ["A-2", 5000], ["A-3", None]]},
        f"/lineage/table/name/{T['SLV_SALES_CLEAN']}": LINEAGE,
        "/search/query": {"hits": {"total": {"value": 1}, "hits": [{"_source": {"fullyQualifiedName": T["SLV_SALES_CLEAN"]}}]}},
    }


class FakeCatalog:
    """Stands in for catalog_om._fetch: (status, body) by path (unquoted); every call is kept as (path, params)."""

    def __init__(self, saved, status=None):
        self.saved, self.status, self.calls = saved, status or {}, []

    def __call__(self, path, params):
        from urllib.parse import unquote
        path = unquote(path)
        self.calls.append((path, dict(params)))
        if path in self.status:
            found = self.status[path]
            return found(params) if callable(found) else found
        if path not in self.saved:
            return 404, {"code": 404, "message": "not found"}
        body = self.saved[path]
        return 200, body(params) if callable(body) else body

    def paths(self):
        return [p for p, _ in self.calls]


@pytest.fixture(autouse=True)
def fresh():
    catalog_om.clear_cache()
    page_help.clear_cache()
    yield
    catalog_om.clear_cache()
    page_help.clear_cache()


@pytest.fixture
def om(settings, monkeypatch):
    settings.OM_URL = "http://catalog.example:8591"
    settings.OM_API_TOKEN = TOKEN
    fake = FakeCatalog(replies())
    monkeypatch.setattr(catalog_om, "_fetch", fake)
    return fake


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


@pytest.fixture
def main_model(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", MAIN)
    monkeypatch.setenv("GROQ_FALLBACK_MODEL", BACKUP)


def get(client, name, *args, **params):
    return client.get(reverse(name, args=args), params)


# ---------------------------------------------------------------- the API
def test_every_catalog_address_needs_a_sign_in(client, om):
    for name, args in (("api_catalog_overview", ()), ("api_catalog_quality", ()), ("api_catalog_tables", ()),
                       ("api_catalog_rule", ("x",)), ("api_catalog_table", ("x",)), ("api_catalog_lineage", ("x",))):
        r = get(client, name, *args)
        assert r.status_code == 401 and r["Content-Type"].startswith("application/json")
    assert om.calls == []


def test_the_catalog_is_read_only(signed_in, om):
    r = signed_in.post(reverse("api_catalog_overview"), data="{}", content_type="application/json")
    assert r.status_code in (403, 405) and om.calls == []


def test_the_overview_counts_tables_by_layer_rules_and_the_last_run(signed_in, om):
    r = get(signed_in, "api_catalog_overview")

    body = r.json()
    assert r.status_code == 200 and body["connected"] is True and body["state"] == "connected" and body["error"] is None
    assert body["tables"] == {"total": 7, "bronze": 1, "silver": 2, "gold": 3, "other": 1}
    assert body["rules"] == {"total": 3, "passed": 1, "failed": 1, "other": 1}
    assert body["last_run"] == {"pipeline": "consumer_goods_pipeline", "status": "Successful", "at": "2025-12-20T08:00:00+00:00"}
    assets = {s["name"]: (s["kind"], s["assets"]) for s in body["services"]}
    assert assets == {"oracle_consumer_goods": ("database", 7), "airflow_consumer_goods": ("pipeline", 1),
                      "consumer_goods_files": ("storage", 5), "powerbi_pbit_consumer_goods": ("dashboard", 1)}
    assert body["dashboards"][0]["charts"] == 3 and body["pipelines"][0]["tasks"] == 3
    assert ("/tables", {"fields": "columns,tags,owners", "include": "non-deleted", "limit": 100, "after": "page2"}) in om.calls
    assert TOKEN not in r.content.decode()


def test_not_connected_is_a_clear_state_and_calls_nothing(signed_in, settings, monkeypatch):
    settings.OM_URL = ""
    settings.OM_API_TOKEN = TOKEN
    fake = FakeCatalog(replies())
    monkeypatch.setattr(catalog_om, "_fetch", fake)

    for name, args in (("api_catalog_overview", ()), ("api_catalog_quality", ()), ("api_catalog_tables", ()),
                       ("api_catalog_table", (T["FCT_SALES"],)), ("api_catalog_lineage", (T["FCT_SALES"],)),
                       ("api_catalog_rule", (FAILED_FQN,))):
        r = get(signed_in, name, *args)
        assert r.status_code == 200, name
        assert r.json()["connected"] is False and r.json()["state"] == "not_connected"
        assert r.json()["error"] == catalog_om.NOT_CONNECTED
    settings.OM_URL = "http://catalog.example:8591"
    settings.OM_API_TOKEN = ""
    assert get(signed_in, "api_catalog_overview").json()["error"] == catalog_om.NO_TOKEN
    assert fake.calls == []


@pytest.mark.parametrize("status, state, text", [(401, "token_refused", catalog_om.TOKEN_REFUSED),
                                                  (403, "forbidden", catalog_om.FORBIDDEN),
                                                  (500, "unreachable", catalog_om.SERVER_ERROR),
                                                  (200, "unreachable", catalog_om.BAD_REPLY)])
def test_a_refused_token_or_a_broken_server_is_a_503_with_its_state(signed_in, om, status, state, text, caplog):
    om.status["/tables"] = (status, None if status == 200 else {"message": "Token " + TOKEN + " is wrong"})
    caplog.set_level(logging.INFO)

    r = get(signed_in, "api_catalog_tables")

    assert r.status_code == 503 and r.json()["state"] == state and r.json()["detail"] == text
    assert r.json()["tables"] == []
    assert TOKEN not in r.content.decode() and TOKEN not in caplog.text


def test_no_answer_from_the_server_is_unreachable(signed_in, settings, monkeypatch):
    settings.OM_URL = "http://catalog.example:8591/api/v1/"
    settings.OM_API_TOKEN = "Bearer " + TOKEN
    seen = {}

    def refused(url, **kwargs):
        seen.update(url=url, **kwargs)
        raise httpx.ConnectError("connection refused")
    monkeypatch.setattr(catalog_om.httpx, "get", refused)

    r = get(signed_in, "api_catalog_overview")

    assert r.status_code == 503 and r.json()["state"] == "unreachable" and r.json()["detail"] == catalog_om.UNREACHABLE
    assert seen["url"] == "http://catalog.example:8591/api/v1/services/databaseServices"
    assert seen["headers"]["Authorization"] == f"Bearer {TOKEN}"            # "Bearer " pasted in .env: not twice
    assert seen["timeout"] == 15.0 and seen["follow_redirects"] is False


def test_the_http_layer_sends_only_gets_with_the_bearer_token(settings, monkeypatch):
    settings.OM_URL = "http://catalog.example:8591"
    settings.OM_API_TOKEN = TOKEN
    settings.OM_TIMEOUT = 4
    sent = []

    def fake_get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        sent.append((url, params, headers, timeout))
        return httpx.Response(200, json={"data": [], "paging": {}})
    monkeypatch.setattr(catalog_om.httpx, "get", fake_get)

    assert catalog_om._all("/tables") == []
    assert sent == [("http://catalog.example:8591/api/v1/tables", {"limit": 100},
                     {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"}, 4)]
    source = open(catalog_om.__file__, encoding="utf-8").read()
    assert "httpx.post" not in source and "httpx.put" not in source and "httpx.patch" not in source
    assert "httpx.delete" not in source and ".request(" not in source


def test_a_refused_fields_list_is_tried_once_more_without_it(signed_in, om):
    om.status["/dataQuality/testCases"] = lambda p: (400, {"message": "Invalid field"}) if "fields" in p \
        else (200, {"data": CASES})

    r = get(signed_in, "api_catalog_quality")

    assert r.status_code == 200 and len(r.json()["rules"]) == 3
    assert [p for p, _ in om.calls].count("/dataQuality/testCases") == 2


def test_each_call_is_cached_for_a_minute(signed_in, om):
    get(signed_in, "api_catalog_quality")
    get(signed_in, "api_catalog_quality", status="failed")
    assert om.paths().count("/dataQuality/testCases") == 1
    catalog_om.clear_cache()
    get(signed_in, "api_catalog_quality")
    assert om.paths().count("/dataQuality/testCases") == 2


def test_quality_lists_the_rules_failed_first_with_a_filter(signed_in, om):
    body = get(signed_in, "api_catalog_quality").json()

    assert [r["status"] for r in body["rules"]] == ["failed", "not_run", "passed"]
    failed = body["rules"][0]
    assert failed == {"id": "tc-quantity_between", "fqn": FAILED_FQN, "name": "quantity_between",
                      "title": "quantity between", "description": "", "table": T["FCT_SALES"], "table_name": "FCT_SALES",
                      "column": "QUANTITY", "test_type": "columnValuesToBeNotNull", "status": "failed",
                      "last_run": "2025-12-20T08:00:00+00:00", "message": "Found 7 values outside 1..1000.",
                      "failed_rows": 7, "passed_rows": 100, "failed_pct": 4.5}
    assert body["counts"] == {"total": 3, "passed": 1, "failed": 1, "other": 1}
    assert body["rules"][1]["table_name"] == "DIM_PRODUCT" and body["rules"][1]["column"] == ""
    assert [r["name"] for r in get(signed_in, "api_catalog_quality", status="failed").json()["rules"]] == ["quantity_between"]
    assert [r["name"] for r in get(signed_in, "api_catalog_quality", status="passed").json()["rules"]] == ["order_id_not_null"]
    bad = get(signed_in, "api_catalog_quality", status="drop table")
    assert bad.status_code == 400 and bad.json()["rules"] == []


def test_one_rule_has_its_history_and_failed_records(signed_in, om):
    r = get(signed_in, "api_catalog_rule", FAILED_FQN)

    body = r.json()
    assert r.status_code == 200 and body["rule"]["status"] == "failed"
    assert [h["failed_rows"] for h in body["history"]] == [7, 3, 0]                 # newest first
    assert body["history"][0] == {"at": "2025-12-20T08:00:00+00:00", "status": "failed",
                                  "message": "Found 7 values outside 1..1000.", "failed_rows": 7, "passed_rows": None}
    assert body["failed_records"] == {"columns": ["ORDER_ID", "QUANTITY"], "rows": [["A-1", "0"], ["A-2", "5000"], ["A-3", ""]],
                                      "note": None}
    params = dict(c for c in om.calls)[f"/dataQuality/testCases/testCaseResults/{FAILED_FQN}"]
    assert params["endTs"] - params["startTs"] == catalog_om.HISTORY_DAYS * DAY_MS


def test_failed_records_the_token_may_not_read_are_a_note(signed_in, om):
    om.status["/dataQuality/testCases/tc-quantity_between/failedRowsSample"] = (403, {})

    body = get(signed_in, "api_catalog_rule", FAILED_FQN).json()

    assert body["failed_records"] == {"columns": [], "rows": [], "note": catalog_om.NO_FAILED_ROWS_RIGHT}
    assert len(body["history"]) == 3


def test_a_passed_rule_reads_no_failed_records_and_an_unknown_rule_is_404(signed_in, om):
    passed = CASES[0]["fullyQualifiedName"]
    om.saved[f"/dataQuality/testCases/name/{passed}"] = CASES[0]
    body = get(signed_in, "api_catalog_rule", passed).json()
    assert body["rule"]["status"] == "passed" and body["failed_records"]["rows"] == []
    assert not [p for p in om.paths() if p.endswith("failedRowsSample")]
    missing = get(signed_in, "api_catalog_rule", "no.such.rule")
    assert missing.status_code == 404 and missing.json()["rule"] is None


def test_tables_search_and_layer_filter(signed_in, om):
    body = get(signed_in, "api_catalog_tables").json()
    assert [t["name"] for t in body["tables"]] == ["BRZ_SALES", "SLV_SALES_CLEAN", "SLV_SALES_REJECTED", "DIM_PRODUCT",
                                                   "FCT_SALES", "RPT_MONTHLY_SALES", "AUDIT_LOG"]
    clean = body["tables"][1]
    assert clean["layer"] == "silver" and clean["columns"] == 3 and clean["schema"] == "VISHNU_AROHA26"
    assert clean["rules"] == {"passed": 1, "failed": 0}
    assert body["counts"]["total"] == 7

    assert [t["name"] for t in get(signed_in, "api_catalog_tables", layer="gold").json()["tables"]] == \
        ["DIM_PRODUCT", "FCT_SALES", "RPT_MONTHLY_SALES"]
    assert [t["name"] for t in get(signed_in, "api_catalog_tables", q="quantity").json()["tables"]] == \
        ["SLV_SALES_CLEAN", "FCT_SALES"]                                              # a column name is searched too
    assert get(signed_in, "api_catalog_tables", q="rejected", layer="gold").json()["tables"] == []
    assert get(signed_in, "api_catalog_tables", layer="platinum").status_code == 400


def test_one_table_has_its_columns_sql_and_rules(signed_in, om):
    r = get(signed_in, "api_catalog_table", T["SLV_SALES_CLEAN"])

    table = r.json()["table"]
    assert r.status_code == 200 and table["layer"] == "silver" and table["owners"] == ["Data team"]
    assert [c["name"] for c in table["columns"]] == ["ORDER_ID", "QUANTITY", "REGION"]
    assert table["columns"][0] == {"name": "ORDER_ID", "data_type": "number", "description": "Order number", "tags": [],
                                   "constraint": ""}
    assert table["sql"] == {"model_type": "DBT", "sql": SALES_CLEAN["dataModel"]["sql"],
                            "raw_sql": SALES_CLEAN["dataModel"]["rawSql"], "path": "models/silver/slv_sales_clean.sql"}
    assert [r["name"] for r in table["rules"]] == ["order_id_not_null"]
    assert dict(om.calls)[f"/tables/name/{T['SLV_SALES_CLEAN']}"]["fields"] == "columns,tags,owners,dataModel"
    missing = get(signed_in, "api_catalog_table", f"{SCHEMA}.NOPE")
    assert missing.status_code == 404 and missing.json()["table"] is None


def test_a_name_with_quotes_and_dots_reaches_the_server_encoded(signed_in, om, monkeypatch):
    quoted = 'oracle_consumer_goods.default."VISHNU_AROHA26".BRZ_SALES'
    sent = []
    om.status[f"/tables/name/{quoted}"] = (200, {**TABLES[0], "fullyQualifiedName": quoted})
    real = om.__call__

    def keep(path, params):
        sent.append(path)
        return real(path, params)
    monkeypatch.setattr(catalog_om, "_fetch", keep)

    r = signed_in.get("/api/catalog/table/oracle_consumer_goods.default.%22VISHNU_AROHA26%22.BRZ_SALES")

    assert r.status_code == 200 and r.json()["table"]["fqn"] == quoted
    assert "/tables/name/oracle_consumer_goods.default.%22VISHNU_AROHA26%22.BRZ_SALES" in sent


def test_lineage_has_the_layers_and_the_column_links(signed_in, om):
    r = get(signed_in, "api_catalog_lineage", T["SLV_SALES_CLEAN"])

    body = r.json()
    assert r.status_code == 200 and body["center"] == T["SLV_SALES_CLEAN"]
    assert [(n["name"], n["layer"], n["centrable"]) for n in body["nodes"]] == [
        ("SLV_SALES_CLEAN", "silver", True), ("sales_2025.xlsx", "files", True), ("BRZ_SALES", "bronze", True),
        ("FCT_SALES", "gold", True), ("Sales Overview", "report", True)]
    assert [(e["from"].rsplit(".", 1)[-1], e["to"].rsplit(".", 1)[-1]) for e in body["edges"]] == [
        ("xlsx", "BRZ_SALES"), ("BRZ_SALES", "SLV_SALES_CLEAN"), ("SLV_SALES_CLEAN", "FCT_SALES"),
        ("FCT_SALES", "Sales Overview")]
    assert body["edges"][1]["columns"] == [{"from": ["ORDER_ID"], "to": "ORDER_ID"}]
    assert body["edges"][1]["pipeline"] == "consumer_goods_pipeline"
    assert dict(om.calls)[f"/lineage/table/name/{T['SLV_SALES_CLEAN']}"] == {"upstreamDepth": 3, "downstreamDepth": 3}
    assert get(signed_in, "api_catalog_lineage", T["SLV_SALES_CLEAN"], type="users").status_code == 400
    assert get(signed_in, "api_catalog_lineage", "no.such.table").status_code == 404


def test_lineage_in_the_search_shape_with_maps_is_read_too(signed_in, om):
    om.saved[f"/lineage/table/name/{T['FCT_SALES']}"] = {
        "nodes": {T["FCT_SALES"]: {"entity": {"id": "a", "type": "table", "name": "FCT_SALES",
                                              "fullyQualifiedName": T["FCT_SALES"]}},
                  T["RPT_MONTHLY_SALES"]: {"entity": {"id": "b", "type": "table", "name": "RPT_MONTHLY_SALES",
                                                      "fullyQualifiedName": T["RPT_MONTHLY_SALES"]}}},
        "upstreamEdges": {},
        "downstreamEdges": {"e1": {"fromEntity": {"id": "a", "fullyQualifiedName": T["FCT_SALES"]},
                                   "toEntity": {"id": "b", "fullyQualifiedName": T["RPT_MONTHLY_SALES"]},
                                   "columns": [{"fromColumns": [f"{T['FCT_SALES']}.QUANTITY"],
                                                "toColumn": f"{T['RPT_MONTHLY_SALES']}.UNITS"}]}}}

    body = get(signed_in, "api_catalog_lineage", T["FCT_SALES"]).json()

    assert [n["name"] for n in body["nodes"]] == ["FCT_SALES", "RPT_MONTHLY_SALES"]
    assert body["edges"] == [{"from": T["FCT_SALES"], "to": T["RPT_MONTHLY_SALES"],
                              "columns": [{"from": ["QUANTITY"], "to": "UNITS"}], "pipeline": None}]


def test_layers_from_the_name_prefix():
    assert catalog_om.layer_of(T["BRZ_SALES"]) == "bronze"
    assert catalog_om.layer_of('svc.db."SCHEMA".slv_x') == "silver"
    assert [catalog_om.layer_of(n) for n in ("DIM_A", "FCT_B", "RPT_C", "STG_D", "")] == ["gold"] * 3 + ["other"] * 2
    assert catalog_om.node_layer("spreadsheet", "Sales") == "files"
    assert catalog_om.node_layer("table", "SALES_SHEET", "consumer_goods_files") == "files"
    assert catalog_om.node_layer("chart", "Monthly units") == "report"


# ---------------------------------------------------------------- the page robot (page "catalog")
def post(client, name, data):
    return client.post(reverse(name), data=json.dumps(data), content_type="application/json")


def human_prompt(fake, call=0):
    return next(m["content"] for m in fake.calls[call] if m["role"] == "user")


def system_prompt(fake, call=0):
    return next(m["content"] for m in fake.calls[call] if m["role"] == "system")


CATALOG_PAGE = {"title": "Data Catalog", "selection": {"table": T["SLV_SALES_CLEAN"]},
                "summary": ["Tables: 999 (made up by the browser)"]}


def test_the_catalog_robot_answers_from_the_catalog(signed_in, om, main_model, monkeypatch):
    fake = use_fake_ai(monkeypatch, [("FCT_SALES fails its quantity rule: 7 values are outside 1..1000.\n"
                                      "FOLLOW_UPS: Which columns does FCT_SALES have? | Who is the CEO? | "
                                      "Where does SLV_SALES_CLEAN get its rows?", 600)])

    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": CATALOG_PAGE,
                                              "question": "Why does the quantity rule fail on FCT_SALES?"})

    body = r.json()
    assert r.status_code == 200 and body["mode"] == "page"
    assert body["answer"] == "FCT_SALES fails its quantity rule: 7 values are outside 1..1000."
    assert body["suggestions"] == ["Which columns does FCT_SALES have?", "Where does SLV_SALES_CLEAN get its rows?"]
    prompt, system = human_prompt(fake), system_prompt(fake)
    assert "Page: the Data Catalog" in prompt and "Data Catalog page" in system and "NEEDS_DATA" not in system
    assert "Found 7 values outside 1..1000." in prompt                       # the failed rule
    assert "Tables: 7 - bronze 1, silver 2, gold 3, other 1" in prompt        # the catalog's own counts ...
    assert "999" not in prompt                                                # ... never the browser's
    named = [n["table"] for n in json.loads(prompt.split("<page_data>\n")[1].split("\n</page_data>")[0])["named_tables"]]
    assert named == ["SLV_SALES_CLEAN", "FCT_SALES"]                          # the open table, then the one named
    assert "QUANTITY NUMBER" in prompt or "QUANTITY number" in prompt
    assert "BRZ_SALES feeds SLV_SALES_CLEAN" in prompt                        # its lineage
    assert TOKEN not in prompt and Question.objects.count() == 0


def test_the_catalog_robot_finds_a_table_through_the_search(signed_in, om, main_model, monkeypatch):
    fake = use_fake_ai(monkeypatch, [("The clean sales table keeps 3 columns.", 300)])

    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                              "question": "What is in the clean sales table?"})

    assert r.status_code == 200
    assert ("/search/query", {"q": "What the clean sales table", "index": "table_search_index", "from": 0,
                              "size": 3}) in om.calls
    assert '"table":"SLV_SALES_CLEAN"' in human_prompt(fake)


def test_the_catalog_robot_never_hands_a_question_to_the_assistant(signed_in, om, main_model, monkeypatch):
    use_fake_ai(monkeypatch, [("NEEDS_DATA: Top 5 customers by sales last quarter", 300)])

    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                              "question": "Top 5 customers by sales last quarter?"})

    assert r.status_code == 200 and r.json()["mode"] == "page" and r.json()["answer"] == page_help.CATALOG_NO_ANSWER
    assert Question.objects.count() == 0


def test_the_catalog_robot_says_when_the_catalog_is_not_connected(signed_in, settings, monkeypatch, main_model):
    settings.OM_URL = ""
    fake = use_fake_ai(monkeypatch, [])

    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                              "question": "Which rules failed?"})
    chips = post(signed_in, "api_page_help_suggest", {"page": "catalog", "context": {"title": "Data Catalog"}})
    stream = post(signed_in, "api_page_help_ask_stream", {"page": "catalog", "context": {"title": "Data Catalog"},
                                                          "question": "Which rules failed?"})
    events = [json.loads(b[len("data: "):]) for b in b"".join(stream.streaming_content).decode().split("\n\n")
              if b.startswith("data: ")]

    assert r.status_code == 200 and r.json()["answer"] == page_help.CATALOG_NOT_CONNECTED and r.json()["mode"] == "page"
    assert chips.status_code == 200 and chips.json()["suggestions"] == []
    assert [e["type"] for e in events] == ["done"] and events[0]["answer"] == page_help.CATALOG_NOT_CONNECTED
    assert fake.calls == []


def test_the_catalog_robot_says_when_the_catalog_cannot_be_reached(signed_in, om, main_model, monkeypatch):
    om.status["/services/databaseServices"] = (401, {})
    fake = use_fake_ai(monkeypatch, [])

    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {}, "question": "Which rules failed?"})

    assert r.status_code == 200 and r.json()["answer"] == catalog_om.TOKEN_REFUSED and fake.calls == []


def test_the_catalog_chips_come_from_the_ai_with_the_catalog_data(signed_in, om, main_model, monkeypatch):
    fake = use_fake_ai(monkeypatch, [("FOLLOW_UPS: Which gold tables read SLV_SALES_CLEAN? | What will sales be next "
                                      "year? | Why did the quantity rule fail?", 300)])

    r = post(signed_in, "api_page_help_suggest", {"page": "catalog", "context": {"title": "Data Catalog"}})

    assert r.status_code == 200
    assert r.json()["suggestions"] == ["Which gold tables read SLV_SALES_CLEAN?", "Why did the quantity rule fail?"]
    assert "Data Catalog page" in system_prompt(fake) and "Found 7 values outside 1..1000." in human_prompt(fake)


def test_the_catalog_page_has_its_own_greeting(signed_in, om):
    r = post(signed_in, "api_page_help_start", {"page": "catalog", "context": {"title": "Data Catalog"}})

    assert r.json()["greeting"].startswith("You're looking at the Data Catalog")
    assert om.calls == []                                                     # the greeting reads nothing


def test_an_unexpected_failure_is_a_503_never_a_500(signed_in, om, monkeypatch):
    def broken():
        raise RuntimeError(f"something with {TOKEN} inside")
    monkeypatch.setattr(catalog_om, "overview", broken)

    r = get(signed_in, "api_catalog_overview")

    assert r.status_code == 503 and r.json()["detail"] == "The data catalog could not be read - please try again."
    assert r.json()["state"] == "error" and TOKEN not in r.content.decode()


def test_catalog_robot_answers_in_simple_words():
    """21-Dec owner: a catalog answer is for a business user - one short line per rule with its short code, what is
    wrong in plain words, warning or failure, and one 'First fix:' line; never the check's settings."""
    answer = page_help.CATALOG_SYSTEM_PROMPT
    for words in ("simple everyday words", "ONE short line per", "R001, R002", "never the long technical name",
                  "the count is not 0", "First fix:", "failure or warning"):
        assert words in answer
    assert "R001, R002" in page_help.CATALOG_SUGGEST_SYSTEM_PROMPT
    assert "never its long technical name" in page_help.CATALOG_SUGGEST_SYSTEM_PROMPT
    # the prompts are templates: no stray braces that would read as template variables
    assert sorted(page_help.CATALOG_PROMPT.input_variables) == sorted(page_help.PAGE_HELP_PROMPT.input_variables)


# 21-Dec owner: "can I get those records" - the robot gets the failed records of the rules a question names
def test_rules_are_found_by_code_or_full_name():
    rules = [{"name": "R001_brz_distributors_id_loaded_once", "title": "R001 brz distributors"},
             {"name": "R003_brz_sales_orders_ship_date_present", "title": "R003 brz sales orders"},
             {"name": "quantity_between", "title": "quantity between"}]
    assert catalog_om._rules_in("R003 - BRZ_SALES_ORDERS: can I get those records", rules) == [rules[1]]
    assert catalog_om._rules_in("compare r001 and R003", rules) == [rules[0], rules[1]]
    assert catalog_om._rules_in("why did quantity_between fail?", rules) == [rules[2]]
    assert catalog_om._rules_in("R0031 or XR001 or R1", rules) == []
    # "show me those records": the rule the earlier turns named, newest first
    assert catalog_om._named_rules("show me those records", ["Which rules failed?", "- R001 ... - R003 ..."],
                                   rules) == [rules[0], rules[1]]
    assert catalog_om._named_rules("what is a silver table?", ["- R001 ..."], rules) == []


def test_the_robot_gets_the_failed_records_of_a_named_rule(om):
    view = catalog_om.robot_context("Can I get the records of quantity_between?")
    assert view["failed_records"] == [{
        "rule": "quantity between", "fqn": FAILED_FQN, "table": "FCT_SALES", "status": "failed",
        "columns": ["ORDER_ID", "QUANTITY"],
        "rows": [["A-1", "0"], ["A-2", "5000"], ["A-3", ""]], "rows_kept": 3, "note": None}]
    follow_up = catalog_om.robot_context("show me those records", earlier=["quantity_between failed on FCT_SALES."])
    assert follow_up["failed_records"][0]["rows_kept"] == 3
    assert catalog_om.robot_context("Which tables are gold?")["failed_records"] == []


def test_catalog_prompt_shows_records_and_never_writes_sql():
    answer = page_help.CATALOG_SYSTEM_PROMPT
    assert "failed_records" in answer and "NEVER write a new SQL query" in answer
    assert "no code blocks" in answer
    # 22-Dec owner: never "the catalog does not store the records" for a rule that was only not loaded
    assert "NEVER say the catalog does not store" in answer and "show the failed records of R019" in answer
    assert "When the records are not in the catalog data" not in answer
    assert page_help.CATALOG_MAX_WORDS > page_help.MAX_WORDS


def test_the_catalog_answer_brings_the_records_it_used(signed_in, om, main_model, monkeypatch):
    use_fake_ai(monkeypatch, [("3 records fail quantity_between:\n- A-1 - quantity 0\n- A-2 - quantity 5000", 300)])
    r = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                              "question": "Show the records of quantity_between"})
    body = r.json()
    assert r.status_code == 200
    assert body["records"] == [{"rule": "quantity between", "fqn": FAILED_FQN, "table": "FCT_SALES",
                                "columns": ["ORDER_ID", "QUANTITY"], "rows": [["A-1", "0"], ["A-2", "5000"], ["A-3", ""]],
                                "rows_kept": 3}]
    use_fake_ai(monkeypatch, [("FCT_SALES is a gold table.", 100)])
    other = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                                  "question": "What is FCT_SALES?"}).json()
    assert other["records"] == []


# 22-Dec owner: "show lineage for X" in the Chat tab draws X's end-to-end column lineage under the answer
def test_a_lineage_answer_names_the_table_to_draw(signed_in, om, main_model, monkeypatch):
    use_fake_ai(monkeypatch, [("FCT_SALES gets its data from SLV_SALES_CLEAN.", 120)])
    body = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                                 "question": "Show lineage for FCT_SALES"}).json()
    assert body["lineage"] == {"fqn": T["FCT_SALES"], "name": "FCT_SALES"}
    # a follow-up without a table name: the table of the earlier turn
    use_fake_ai(monkeypatch, [("It feeds the sales report.", 80)])
    follow = post(signed_in, "api_page_help_ask", {
        "page": "catalog", "context": {"title": "Data Catalog"}, "question": "where does it flow downstream?",
        "history": [{"role": "user", "text": "What is FCT_SALES?"}, {"role": "assistant", "text": "A gold table."}]}).json()
    assert follow["lineage"] == {"fqn": T["FCT_SALES"], "name": "FCT_SALES"}
    # not a lineage question: no drawing
    use_fake_ai(monkeypatch, [("FCT_SALES is a gold table.", 100)])
    other = post(signed_in, "api_page_help_ask", {"page": "catalog", "context": {"title": "Data Catalog"},
                                                  "question": "What is FCT_SALES?"}).json()
    assert other["lineage"] is None


def test_lineage_words():
    for q in ("Show lineage for X", "show linage of X", "where does X come from", "what is upstream of X",
              "end-to-end path of X", "which tables feed X"):
        assert page_help.LINEAGE_WORDS.search(q), q
    for q in ("What columns does X have?", "Which rules failed?"):
        assert not page_help.LINEAGE_WORDS.search(q), q
    assert page_help.catalog_lineage({"named_tables": [{"table": "X", "fqn": "s.d.x"}]}, "lineage of X") == \
        {"fqn": "s.d.x", "name": "X"}
    assert page_help.catalog_lineage({"named_tables": []}, "lineage of X") is None


def test_failed_records_as_excel(signed_in, om):
    from io import BytesIO

    from openpyxl import load_workbook

    r = signed_in.get(reverse("api_catalog_records_excel"), {"rule": FAILED_FQN})
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxmlformats")
    assert 'filename="failed_records_quantity_between.xlsx"' in r["Content-Disposition"]
    book = load_workbook(BytesIO(r.content))
    rows = [[c.value for c in row] for row in book["Result"].iter_rows()]
    assert rows == [["ORDER_ID", "QUANTITY"], ["A-1", "0"], ["A-2", "5000"], ["A-3", None]]
    assert ["Rule", "quantity_between"] in [[c.value for c in row] for row in book["Rule"].iter_rows()]
    assert TOKEN.encode() not in r.content


def test_excel_without_records_or_catalog(signed_in, om, settings):
    ok_rule = CASES[0]["fullyQualifiedName"]
    om.saved[f"/dataQuality/testCases/name/{ok_rule}"] = CASES[0]
    assert signed_in.get(reverse("api_catalog_records_excel"), {"rule": ok_rule}).status_code == 404
    assert signed_in.get(reverse("api_catalog_records_excel"), {"rule": ""}).status_code == 400
    settings.OM_URL = ""
    catalog_om.clear_cache()
    assert signed_in.get(reverse("api_catalog_records_excel"), {"rule": FAILED_FQN}).status_code == 503


def test_excel_needs_sign_in(client):
    assert client.get(reverse("api_catalog_records_excel"), {"rule": FAILED_FQN}).status_code == 401


def test_a_follow_up_keeps_the_table_and_rule_of_the_earlier_turns(om):
    """21-Dec owner: ask like in ChatGPT - "what columns does it have?" after a question about a table."""
    view = catalog_om.robot_context("What columns does it have?", earlier=["Tell me about FCT_SALES",
                                                                          "FCT_SALES is the gold sales fact table."])
    assert [t["table"] for t in view["named_tables"]] == ["FCT_SALES"]
    view = catalog_om.robot_context("Why did that fail?", earlier=["quantity_between failed on FCT_SALES."])
    assert view["failed_records"][0]["rule"] == "quantity between"
    view = catalog_om.robot_context("What does DIM_PRODUCT hold?", earlier=["Tell me about FCT_SALES"])
    assert [t["table"] for t in view["named_tables"]] == ["DIM_PRODUCT"]   # a new table named: the old one is not used


# 22-Dec: "give me the 15 passed rules" - the robot gets every rule in one short line
def test_the_robot_gets_every_rule_in_one_line(om):
    view = catalog_om.robot_context("how many data quality rules do we have?")
    listed = view["all_rules"]
    assert listed["shown"].endswith(" rules") and len(listed["rules"]) >= 2
    assert any(line.endswith(": passed") for line in listed["rules"])
    assert any(line.endswith(": failed") for line in listed["rules"])
    assert any("FCT_SALES" in line for line in listed["rules"])


def test_the_rule_list_puts_the_asked_result_first_and_says_how_many_are_shown():
    rules = [{"name": f"R{n:03d}_check", "title": f"R{n:03d} check {n}", "table_name": "BRZ_X", "column": "c",
              "status": "passed" if n % 3 else "failed"} for n in range(1, 31)]
    passed = catalog_om._rule_list(rules, "give me the passed rules")
    assert passed["shown"] == "20 of 30 rules"
    assert all(line.endswith(": passed") for line in passed["rules"][:20])
    failed = catalog_om._rule_list(rules, "which checks failed?")
    assert failed["rules"][0].endswith(": failed")
    assert catalog_om._rule_list(rules, "list all rules")["rules"][0].endswith(": failed")  # problems first
    assert failed["rules"][0].startswith("R003 check 3 - BRZ_X.c")  # the code is not repeated
    assert catalog_om._rule_list([{"name": "quantity_between", "title": "quantity between", "table_name": "FCT_SALES",
                                   "column": "", "status": "aborted"}])["rules"] == [
        "quantity between - FCT_SALES: aborted"]


def test_catalog_prompt_lists_rules_from_the_rule_list():
    prompt = page_help.CATALOG_SYSTEM_PROMPT
    assert "all_rules lists every data quality rule" in prompt
    assert "how many more there are" in prompt


# 22-Dec owner: "give me the records of the failed rules" - all 3 failed rules got their records (was 2), also with no
# rule named anywhere; more rules share the rows
def test_the_records_of_every_failed_rule_the_turns_named():
    rules = [{"name": f"R0{n}_check", "title": f"R0{n} check", "status": "failed" if n in (17, 18, 19) else "passed"}
             for n in range(11, 20)]
    earlier = ["What rules failed?", "3 rules have failed:\n- R018 ...\n- R017 ...\n- R019 ..."]
    named = catalog_om._named_rules("give me that list of records which is failed rules", earlier, rules)
    assert [r["name"] for r in named] == ["R018_check", "R017_check", "R019_check"]
    alone = catalog_om._named_rules("give me the records of the failed rules", [], rules)
    assert [r["name"] for r in alone] == ["R017_check", "R018_check", "R019_check"]
    assert catalog_om._named_rules("which tables are gold?", [], rules) == []
    assert catalog_om._named_rules("show the passed rules", [], rules) == []


def test_more_rules_share_the_record_rows():
    assert catalog_om._record_rows(1) == catalog_om._record_rows(2) == catalog_om.ROBOT_RECORD_ROWS
    assert catalog_om._record_rows(3) == 6 and catalog_om._record_rows(5) == 4
    assert all(catalog_om._record_rows(n) >= 3 for n in range(1, 12))


def test_the_records_come_before_the_tables_in_the_robot_data(om):
    view = catalog_om.robot_context("Can I get the records of quantity_between?")
    keys = list(view)
    assert keys.index("failed_records") < keys.index("named_tables")
