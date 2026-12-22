"""22-Dec: the RFQ cost estimate popup of the Product Lifecycle page (portal/lifecycle_rfq_cost.py) and the To Be
Costing composition from the data that exists (owner feedback 22-Dec).

Fakes only - the real MySQL is never used: the warehouse reads (warehouse.run_select_params, answered by SQL), the
tables / data end of lifecycle_v2_sql, the BOM link of the Cost Estimator (cost_links.links / _read_bom), the product
and order-line lookups, the BOM explosion and the machining model. The Cost Estimator's parts, rates and routes are
real rows in the SQLite test database.

- the SAME numbers as the Cost Estimator (cost.estimate and POST /api/cost/estimate for the part and batch)
- a product without a STEP part -> "Data unavailable" with the reason, never 0; coverage and the KPIs
- charts carry a basis; the donut adds up to the estimate; click keys
- drill down (scope -> RFQ -> line), up, across (the product's RFQs, To Be Costing), through (Cost Estimator / graph
  only, never a removed page)
- the ML range (predicted) next to the rule (estimated)
- every fixed SQL: as many parameters as placeholders
- the API: 401 / 405 / 200 / 400 / 404 / 503
- no demo / simulated / synthetic words in the shown texts (only the basis values carry them)
- To Be Costing: no production-order cost -> a composition of the BOM standard costs + STEP machining (+ the rest
  of the quote's cost) with the missing note; the quote's cost alone without a product; None when nothing exists

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_rfq_cost.py -q -p no:cacheprovider
"""
import datetime
import json
import math
import re

import pytest
from django.urls import reverse

from portal import bom, cost, cost_api, cost_links, lifecycle, lifecycle_v2
from portal import lifecycle_rfq_cost as m
from portal import lifecycle_v2_sql as q
from portal.models import CadPart, CostOperation, CostRoute, MaterialRate
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
PUMP = {"product_id": 1, "product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
        "category": "Trochoid pumps"}
LINE = {"sales_order_line_id": 11, "so_number": 5, "order_date": D(2026, 9, 21), "promised_date": D(2026, 10, 1),
        "status": "Closed", "quantity": 4, "unit_price": 26000, "total_amount": 104000, "product_id": 1,
        "product_code": "FG00849", "customer_code": "C0014", "customer_name": "Customer 14"}
QTY_PER = 1.04          # RM0001 per finished FG00849 (gross, with scrap)
GROUPS = [
    {"code": "FG00849", "status": "Won", "qty": 10, "n": 2, "quoted": 520000, "assumed": 360000},
    {"code": "FG00849", "status": "Open", "qty": 5, "n": 1, "quoted": 130000, "assumed": 90000},
    {"code": "FG00850", "status": "Lost", "qty": 3, "n": 1, "quoted": 60000, "assumed": 45000},   # BOM, no STEP part
    {"code": "FG00999", "status": "Lost", "qty": 2, "n": 1, "quoted": 30000, "assumed": 20000},   # no BOM at all
]
RFQ_LINES = [
    {"rfq_no": "RFQ-2627-000001", "rfq_line_no": 1, "enquiry_date": D(2026, 10, 1), "quote_no": "QT-2627-000001",
     "quote_date": D(2026, 10, 3), "status": "Open", "lost_reason": None, "decision_date": None, "so_number": None,
     "customer_id": 14, "customer_code": "C0014", "customer_name": "Customer 14", "product_code": "FG00849",
     "qty": 10, "quoted_unit_price_inr": 26000, "estimated_unit_cost_inr": 18000,
     "cost_basis": "Assumed margin by category"},
    {"rfq_no": "RFQ-2627-000001", "rfq_line_no": 2, "enquiry_date": D(2026, 10, 1), "quote_no": "QT-2627-000001",
     "quote_date": D(2026, 10, 3), "status": "Open", "lost_reason": None, "decision_date": None, "so_number": None,
     "customer_id": 14, "customer_code": "C0014", "customer_name": "Customer 14", "product_code": "FG00850",
     "qty": 3, "quoted_unit_price_inr": 20000, "estimated_unit_cost_inr": 15000,
     "cost_basis": "Assumed margin by category"},
]
ML = {"label": cost.ML_LABEL, "machining_per_part": 50.0, "mae_inr_per_part": 5.0, "note": cost.ML_NOTE}
MODEL = {"label": cost.ML_LABEL, "trained_at": "2026-12-16T10:00:00+05:30", "mae_inr_per_part": 5.0, "mae_pct": 4.0,
         "retrain_needed": False}
BANNED = re.compile(r"\b(demo|simulated|synthetic)\b", re.I)


def _answer(sql, params):
    """The fake warehouse: rows by the read's SQL."""
    if sql.startswith("SELECT r.product_code AS code"):
        rows = GROUPS
        if " AND r.status = %s" in sql:
            rows = [g for g in rows if g["status"] == params[-1]]
        if "r.product_code = %s" in sql:
            rows = [g for g in rows if g["code"] == params[0]]
        return rows
    if sql.startswith("SELECT COUNT(DISTINCT r.rfq_no)"):
        return [{"rfqs": 3}]
    if sql == m.RFQ_SQL:
        return [r for r in RFQ_LINES if r["rfq_no"] == params[0]]
    if sql.startswith("SELECT r.rfq_no, r.rfq_line_no, r.enquiry_date, r.status"):
        return RFQ_LINES
    if sql.startswith("SELECT product_code, product_description"):
        return [{"product_code": c, "product_description": f"Pump {c}"} for c in params]
    if sql == m.AVG_QTY_SQL:
        return [{"qty": 4.6}]
    raise AssertionError(f"unexpected SQL: {sql}")


@pytest.fixture
def fake(db, monkeypatch):
    """The Cost Estimator's records (RM0001 with a STEP file, RM0002 without one) and the fakes; returns the SQL read."""
    rate = MaterialRate.objects.create(grade="FC200", description="Grey cast iron", density_g_cm3=7.2, inr_per_kg=95,
                                       rate_date=D(2026, 12, 1), source="Simulated demo rate")
    route = CostRoute.objects.create(name="Rotor / cover: CNC turning, milling", part_family="Rotor / cover plate",
                                     source="Simulated demo times and rates")
    CostOperation.objects.create(route=route, seq=10, operation="CNC turning", work_centre="L-1",
                                 setup_min_per_batch=45, run_min_per_part=6, hourly_rate_inr=650)
    CostOperation.objects.create(route=route, seq=20, operation="Milling", work_centre="M-1",
                                 setup_min_per_batch=30, run_min_per_part=4, hourly_rate_inr=720)
    geo = dict(volume_mm3=600000, surface_area_mm2=90000, length_mm=180, width_mm=180, height_mm=30)
    CadPart.objects.create(product_code="RM0001", description="Rotor FC200 type 1 (synthetic)", drawing_no="SIM-RM0001",
                           revision="A", material_grade="FC200", route=route, step_file="steps/RM0001_revA.step",
                           stock_form="Casting", stock_weight_kg=4.9446, **geo)
    CadPart.objects.create(product_code="RM0002", description="Shaft", drawing_no="SIM-RM0002", revision="A",
                           material_grade="FC200", route=route, stock_weight_kg=1.7, **geo)       # no STEP file
    state = {"sql": [], "rate": rate}

    def run(sql, params=(), max_rows=0):
        assert sql.count("%s") == len(params), sql          # every placeholder has its parameter
        state["sql"].append(sql)
        rows = _answer(sql, list(params))
        columns = list(rows[0]) if rows else ["x"]
        return {"columns": columns, "rows": [[r.get(c) for c in columns] for r in rows], "truncated": False}

    def links(codes):
        assert codes == ["RM0001"]                           # only the parts with a STEP file are linked
        return {"RM0001": {"used_in": {"status": "linked", "products": [
            {"product_code": "FG00849", "qty_per_unit": QTY_PER}]}}}
    monkeypatch.setattr(warehouse, "run_select_params", run)
    monkeypatch.setattr(cost_links, "links", links)
    monkeypatch.setattr(cost_links, "_read_bom", lambda: (True, {"boms": {"FG00849": [], "FG00850": []}}))
    monkeypatch.setattr(q, "tables", lambda: {"sim_rfqs", "dim_products"})
    monkeypatch.setattr(q, "as_of", lambda: D(2026, 10, 31))
    monkeypatch.setattr(cost_api, "_model_summary", lambda: dict(MODEL))
    monkeypatch.setattr(cost, "model_prediction", lambda features, grade="", family="": dict(ML))
    monkeypatch.setattr(lifecycle, "_product", lambda code: dict(PUMP) if code == "FG00849" else None)
    monkeypatch.setattr(lifecycle, "_line", lambda lid: dict(LINE) if lid == 11 else None)
    m.clear_cache()
    cost_links.clear_cache()
    lifecycle_v2.clear_cache()
    yield state
    m.clear_cache()
    cost_links.clear_cache()


def _rule(batch):
    """What the Cost Estimator's rule gives for RM0001 and a batch (the same call /api/cost/estimate makes)."""
    part = m.cost_parts()["RM0001"]
    return cost.estimate(part["material"], part["operations"], batch, part["geometry"]["stock_weight_kg"],
                         part["geometry"]["volume_mm3"], grade="FC200")


def _texts(value, key=""):
    """Every shown text of a reply (the basis values and the record keys left out)."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k not in ("basis", "basis_labels", "bases", "badge", "key", "keys", "href", "step_file", "source"):
                yield from _texts(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from _texts(v, key)
    elif isinstance(value, str):
        yield value


# ---------------------------------------------------------------------------------------------- the numbers

def test_a_line_estimate_is_the_cost_estimators_numbers(fake):
    est = m.line_estimate("FG00849", 10, m.step_links(), {})
    batch = math.ceil(10 * QTY_PER)
    rule = _rule(batch)
    assert est["ok"] and est["basis"] == "estimated" and est["unavailable"] is None
    part = est["parts"][0]
    assert part["code"] == "RM0001" and part["batch"] == batch == 11 and part["step_file"] == "RM0001_revA.step"
    assert part["per_part"] == rule["total_per_part"] and part["batch_total"] == round(rule["batch_total"], 2)
    assert est["total"] == part["batch_total"] and est["per_unit"] == round(est["total"] / 10, 2)
    assert est["material"] == round(rule["material"]["cost_per_part"] * batch, 2)
    assert round(est["material"] + est["machining"], 2) == est["total"]
    assert {h["label"] for h in est["heads"]} == {"Material", "CNC turning", "Milling"}
    assert round(sum(h["value"] for h in est["heads"]), 2) == est["total"]


def test_the_same_part_and_batch_on_the_cost_estimator_page_gives_the_same_amounts(fake, client, user):
    client.force_login(user)
    part = CadPart.objects.get(product_code="RM0001")
    page = client.post(reverse("api_cost_estimate"), data=json.dumps({"part_id": part.pk, "batch_qty": 11}),
                       content_type="application/json").json()
    est = m.line_estimate("FG00849", 10, m.step_links(), {})
    assert est["parts"][0]["per_part"] == page["total_per_part"]
    assert est["parts"][0]["batch_total"] == round(page["batch_total"], 2)


def test_without_a_step_part_it_is_data_unavailable_with_the_reason_never_0(fake):
    links = m.step_links()
    no_step = m.line_estimate("FG00850", 3, links, {})
    no_bom = m.line_estimate("FG00999", 2, links, {})
    zero = m.line_estimate("FG00849", 0, links, {})
    for est in (no_step, no_bom, zero):
        assert est["ok"] is False and est["total"] is None and est["per_unit"] is None and est["basis"] == "missing"
    assert no_step["unavailable"] == m.NO_STEP and no_bom["unavailable"] == m.NO_BOM and zero["unavailable"] == m.ZERO_QTY


def test_the_bom_that_cannot_be_read_is_said(fake, monkeypatch):
    monkeypatch.setattr(cost_links, "links", lambda codes: {"RM0001": {"used_in": {"status": "unavailable",
                                                                                   "products": []}}})
    est = m.line_estimate("FG00849", 10, m.step_links(), {})
    assert est["ok"] is False and est["unavailable"] == m.NO_BOM_READ


def test_the_ml_range_is_predicted_beside_the_rule(fake):
    est = m.line_estimate("FG00849", 10, m.step_links(), {}, with_ml=True)
    part = est["parts"][0]
    assert part["ml"]["machining_per_part"] == 50.0 and part["ml"]["low"] == 45.0 and part["ml"]["high"] == 55.0
    assert est["ml"]["basis"] == "predicted"
    assert est["ml"]["total"] == round(est["material"] + 50.0 * part["batch"], 2)
    assert est["ml"]["low"] < est["ml"]["total"] < est["ml"]["high"]


# ---------------------------------------------------------------------------------------------- the scope level

def test_the_scope_level_kpis_charts_and_list(fake):
    r = m.rfq_cost({})
    assert r["ready"] and r["level"] == "scope" and r["status"] is None
    k = {x["key"]: x for x in r["kpis"]}
    assert set(k) == {"rfqs", "covered", "coverage", "estimate", "per_unit", "share"}
    assert k["rfqs"]["value"] == 3 and k["rfqs"]["basis"] == "simulated" and "5 RFQ lines" in k["rfqs"]["sub"]
    assert k["covered"]["value"] == 3 and k["coverage"]["value"] == 60.0
    line10, line5 = m.line_estimate("FG00849", 10, m.step_links(), {}), m.line_estimate("FG00849", 5, m.step_links(), {})
    total = round(line10["total"] * 2 + line5["total"], 2)
    assert k["estimate"]["value"] == total and k["estimate"]["basis"] == "estimated"
    assert k["per_unit"]["value"] == round(total / 25, 2)
    assert k["share"]["value"] == round(total / 650000 * 100, 1)
    assert all(x["basis"] in lifecycle_v2.BASES for x in r["kpis"])
    charts = {c["key"]: c for c in r["charts"]}
    assert set(charts) == {"heads", "products", "status", "parts"}
    assert charts["heads"]["type"] == "donut" and round(charts["heads"]["total"], 0) == round(total, 0)
    assert charts["products"]["keys"] == ["FG00849"] and charts["status"]["categories"] == ["Won", "Open"]
    assert charts["parts"]["keys"] == ["RM0001"]
    assert all(c["basis"] in lifecycle_v2.BASES for c in r["charts"])
    assert {u["reason"] for u in r["unavailable"]} == {m.NO_STEP, m.NO_BOM}
    item = r["rfqs"][0]
    assert item["rfq_no"] == "RFQ-2627-000001" and item["lines"] == 2 and item["covered_lines"] == 1
    assert item["estimate"] == line10["total"] and item["quoted_value"] == 320000 and item["unavailable"] is None
    assert r["model"]["basis"] == "predicted" and r["model"]["mae_inr_per_part"] == 5.0


def test_nothing_covered_shows_missing_not_0(fake, monkeypatch):
    monkeypatch.setattr(cost_links, "links", lambda codes: {"RM0001": {"used_in": {"status": "not_in_bom",
                                                                                   "products": []}}})
    r = m.rfq_cost({})
    k = {x["key"]: x for x in r["kpis"]}
    for key in ("estimate", "per_unit", "share"):
        assert k[key]["value"] is None and k[key]["basis"] == "missing" and k[key]["text"] == lifecycle_v2.NO_DATA
    assert k["coverage"]["value"] == 0.0 and r["rfqs"][0]["estimate"] is None and r["rfqs"][0]["unavailable"]


def test_the_status_filter_and_the_product_scope(fake):
    r = m.rfq_cost({"status": "open"})
    assert r["status"] == "Open" and [c["categories"] for c in r["charts"] if c["key"] == "status"] == [["Open"]]
    assert any(" AND r.status = %s" in sql for sql in fake["sql"])
    p = m.rfq_cost({"product": "FG00849"})
    assert p["scope"]["level"] == "product" and "products" not in {c["key"] for c in p["charts"]}
    assert p["drill"]["up"] == {"label": "All products", "params": {}}
    assert {a["stage"] for a in p["drill"]["across"]} == {"costing", "rfq"}
    assert p["drill"]["across"][0]["params"] == {"product": "FG00849", "stage": "costing"}


@pytest.mark.parametrize("params, words", [
    ({"status": "maybe"}, m.BAD_STATUS), ({"rfq": "RFQ 1;"}, m.BAD_RFQ), ({"rfq_line": "1"}, m.BAD_LINE),
    ({"rfq": "RFQ-1", "rfq_line": "x"}, m.BAD_LINE), ({"from": "2026-13-01"}, None)])
def test_bad_values_are_400s(fake, params, words):
    with pytest.raises(lifecycle.BadRequest) as found:
        m.rfq_cost(params)
    assert words is None or str(found.value) == words


# ---------------------------------------------------------------------------------------------- RFQ and line levels

def test_the_rfq_level_lines_kpis_and_drills(fake):
    r = m.rfq_cost({"rfq": "rfq-2627-000001"})
    assert r["level"] == "rfq" and r["rfq"]["rfq_no"] == "RFQ-2627-000001" and len(r["rfq"]["lines"]) == 2
    one, two = r["rfq"]["lines"]
    assert one["estimate"]["ok"] and one["quoted_value"] == 260000 and one["description"] == "Pump FG00849"
    assert two["estimate"]["ok"] is False and two["estimate"]["unavailable"] == m.NO_STEP
    k = {x["key"]: x for x in r["kpis"]}
    assert k["lines"]["value"] == 2 and k["covered"]["value"] == 1 and k["estimate"]["value"] == one["estimate"]["total"]
    assert k["ml_total"]["basis"] == "predicted" and k["ml_total"]["value"] == one["estimate"]["ml"]["total"]
    charts = {c["key"]: c for c in r["charts"]}
    assert charts["lines"]["stacked"] and charts["lines"]["keys"] == ["1"]
    assert r["unavailable"] == [{"reason": m.NO_STEP, "lines": 1, "products": 1, "line_no": 2,
                                 "product_code": "FG00850"}]
    assert r["drill"]["up"] == {"label": "All RFQs of this scope", "params": {}}
    assert {"product": "FG00849"} in [a["params"] for a in r["drill"]["across"]]
    hrefs = [t["href"] for t in r["drill"]["through"]]
    assert "/cost?part=RM0001" in hrefs and "/graph?step=rfq%3ARFQ-2627-000001" in hrefs


def test_the_line_level_parts_and_rule_vs_ml(fake):
    r = m.rfq_cost({"rfq": "RFQ-2627-000001", "rfq_line": "1"})
    assert r["level"] == "rfq_line" and r["line"]["line_no"] == 1
    charts = {c["key"]: c for c in r["charts"]}
    assert set(charts) == {"heads", "part_heads", "rule_vs_ml"}
    assert [s["basis"] for s in charts["rule_vs_ml"]["series"]] == ["estimated", "predicted"]
    assert charts["part_heads"]["keys"] == ["RM0001"] and charts["part_heads"]["stacked"]
    assert r["drill"]["up"] == {"label": "RFQ RFQ-2627-000001", "params": {"rfq": "RFQ-2627-000001"}}
    assert [t["href"] for t in r["drill"]["through"]][0] == "/cost?part=RM0001"
    with pytest.raises(lifecycle.NotFound):
        m.rfq_cost({"rfq": "RFQ-2627-000001", "rfq_line": "9"})
    with pytest.raises(lifecycle.NotFound):
        m.rfq_cost({"rfq": "RFQ-0000-999999"})


def test_no_removed_page_and_no_banned_words(fake):
    removed = re.compile(r"^/(production|bom|supply|order-to-sale|insights|documents|materials|analytics)(/|\?|$)")
    for params in ({}, {"product": "FG00849"}, {"rfq": "RFQ-2627-000001"},
                   {"rfq": "RFQ-2627-000001", "rfq_line": "1"}):
        r = m.rfq_cost(params)
        for link in r["drill"]["through"]:
            assert re.match(r"^/(cost|graph)(\?|$)", link["href"]) and not removed.match(link["href"])
        for text in _texts(r):
            assert not BANNED.search(text), text


def test_the_reply_is_kept_and_clear_cache_forgets_it(fake):
    m.rfq_cost({})
    reads = len(fake["sql"])
    m.rfq_cost({})
    assert len(fake["sql"]) == reads
    m.clear_cache()
    m.rfq_cost({})
    assert len(fake["sql"]) > reads


def test_without_the_rfq_table_the_kpi_is_missing(fake, monkeypatch):
    monkeypatch.setattr(q, "tables", lambda: {"dim_products"})
    r = m.rfq_cost({})
    assert r["kpis"][0]["basis"] == "missing" and r["kpis"][0]["value"] is None and not fake["sql"]


# ---------------------------------------------------------------------------------------------- the API

def test_the_api(fake, client, user, monkeypatch):
    assert api_get(client, "api_lifecycle_v2_rfq_cost").status_code == 401
    client.force_login(user)
    assert api_post(client, "api_lifecycle_v2_rfq_cost", {}).status_code == 405
    r = api_get(client, "api_lifecycle_v2_rfq_cost", data={"product": "FG00849"})
    assert r.status_code == 200 and r.json()["level"] == "scope"
    r = api_get(client, "api_lifecycle_v2_rfq_cost", data={"status": "nope"})
    assert r.status_code == 400 and r.json()["error"] == m.BAD_STATUS and r.json()["ready"] is False
    assert api_get(client, "api_lifecycle_v2_rfq_cost", data={"rfq": "RFQ-0"}).status_code == 404
    assert api_get(client, "api_lifecycle_v2_rfq_cost", data={"product": "FG99999"}).status_code == 404

    def down(sql, params=(), max_rows=0):
        raise warehouse.WarehouseUnavailable("down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    m.clear_cache()
    r = api_get(client, "api_lifecycle_v2_rfq_cost")
    assert r.status_code == 503 and r.json()["error"] == lifecycle.MYSQL_DOWN


# ---------------------------------------------------------------------------------------------- To Be Costing

RFQ_M = [{"month": "2026-09", "status": "Won", "n": 4, "cost_n": 4, "cost_sum": 4 * 18000, "price_sum": 4 * 26000,
          "margin_sum": 120, "margin_n": 4}]
EXPLOSION = {"explosion": {"lines": [
    {"make_or_buy": "Make", "item_type": "Subassembly", "value_inr": 9000.0},
    {"make_or_buy": "Buy", "item_type": "Raw stock", "value_inr": 4000.0},
    {"make_or_buy": "Buy", "item_type": "Purchased part", "value_inr": 5000.0},
    {"make_or_buy": "Buy", "item_type": "Consumable", "value_inr": 50.0}]}}


def test_costing_composition_from_the_bom_and_the_step_estimate(fake, monkeypatch):
    monkeypatch.setattr(bom, "explosion", lambda **kw: EXPLOSION)
    sc = lifecycle_v2.parse_scope({"line": "11"})
    chart = m.costing_chart(sc, RFQ_M)
    assert chart["type"] == "composition" and chart["basis"] == "estimated"
    labels = [p["label"] for p in chart["parts"]]
    assert labels[:3] == ["Purchased parts (BOM standard cost)", "Raw stock (BOM standard cost)",
                          "Consumables (BOM standard cost)"]
    assert [p["basis"] for p in chart["parts"][:3]] == ["simulated"] * 3
    step = next(p for p in chart["parts"] if p["label"].startswith("Machining of 1 STEP part"))
    est = m.line_estimate("FG00849", 4, m.step_links(), {})          # the order line's quantity
    assert step["basis"] == "estimated" and step["value"] == round(est["machining"] / 4, 2)
    rest = next(p for p in chart["parts"] if p["label"].startswith("Rest of the quote"))
    assert round(sum(p["value"] for p in chart["parts"]), 2) == chart["total"] == 18000.0
    assert rest["value"] > 0 and chart["price"] == 26000.0 and chart["margin_pct"] == round(8000 / 26000 * 100, 1)
    assert chart["missing"]["fields"][0] == "production-order cost per unit" and chart["missing"]["reason"]
    for text in _texts(chart):
        assert not BANNED.search(text), text


def test_costing_composition_without_a_product_is_the_quote_and_none_without_anything(fake):
    sc = lifecycle_v2.parse_scope({})
    chart = m.costing_chart(sc, RFQ_M)
    assert [p["label"] for p in chart["parts"]] == ["Estimated unit cost of the quotes", "Quoted margin"]
    assert chart["total"] == 18000.0 and chart["basis"] == "estimated"
    assert m.costing_chart(sc, []) is None


def test_costing_stage_popup_uses_the_composition_when_production_costs_are_missing(fake, monkeypatch):
    monkeypatch.setattr(bom, "explosion", lambda **kw: EXPLOSION)
    facts = {"tables": {"sim_rfqs"}, "as_of": D(2026, 10, 31), "today": D(2027, 6, 1), "rfq_m": RFQ_M,
             "orders_m": []}

    def read(sc):
        return dict(facts)
    monkeypatch.setattr(q, "read", read)
    monkeypatch.setattr(q, "read_extra", lambda sc, key: {})
    monkeypatch.setattr(q, "rows", lambda sql, params=(): [])
    monkeypatch.setattr(lifecycle_v2, "_plan", lambda: (None, "The material plan is not ready."))
    reply = lifecycle_v2.stage({"stage": "costing", "line": "11"})
    assert reply["chart"]["type"] == "composition" and reply["chart"]["missing"]["reason"]
    assert any(p["basis"] == "estimated" for p in reply["chart"]["parts"])
