"""The customer ML popups of the Product Lifecycle page (22-Dec): portal/lifecycle_customers_ml.py and its API view.

Fakes only - the real MySQL is never used: every fixed read (lifecycle_customers_ml._read, by its SQL name), the
ml_run_log read (lifecycle_v2_sql.rows), the tables there, the data end and the product / order line lookups.

- segments: the 5 groups in order, clickable (targets), a segment's customers, a customer (drill down / up / across)
- future buyers: the repeat-interval rule (due / overdue / lapsed / too far), the ML demand forecast vs history,
  the customer x product matrix, the product and customer levels; history drawn when the forecast is missing
- market basket: customers who bought A but not B, the expected value, a rule, a customer's offers
- every KPI / chart carries a basis; through links only to the allowed pages; no demo words; placeholders = params
- the API: 401 / 405 / 400 / 404 / 503

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_customers_ml.py -q -p no:cacheprovider
"""
import copy
import datetime
import json
import re

import pytest

from portal import lifecycle, lifecycle_v2
from portal import lifecycle_customers_ml as cm
from portal import lifecycle_v2_sql as q
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
BASES = set(lifecycle_v2.BASES)
PUMP = {"product_id": 1, "product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
        "category": "Trochoid pumps"}
LINE = {"sales_order_line_id": 11, "so_number": 5, "order_date": D(2026, 9, 21), "promised_date": D(2026, 10, 1),
        "status": "Closed", "quantity": 2, "unit_price": 26000, "total_amount": 52000, "product_id": 1,
        "product_code": "FG00849", "customer_code": "C0014", "customer_name": "Customer 14"}
TABLES = {"ml_customer_segments", "ml_cross_sell", "ml_demand_forecast", "ml_sales_forecast", "ml_run_log",
          "fact_invoice_lines", "dim_customers", "dim_products"}
RUNS = [{"scenario": "customer_segments", "run_at": datetime.datetime(2026, 12, 10, 11, 0), "data_to": D(2026, 10, 31),
         "metric_name": "customer groups", "metric_value": 5, "trained_on": "", "rows_written": 4},
        {"scenario": "cross_sell", "run_at": datetime.datetime(2026, 12, 10, 11, 0), "data_to": D(2026, 10, 31),
         "metric_name": "Hit Rate@5 %", "metric_value": 19.38, "trained_on": "", "rows_written": 3}]
SEG_SUMMARY = [
    {"no": 5, "segment": "Lapsed", "customers": 1, "sales": 50000, "invoices": 2, "recency": 600, "tenure": 700},
    {"no": 1, "segment": "Big regular buyers", "customers": 2, "sales": 900000, "invoices": 60, "recency": 20,
     "tenure": 800},
    {"no": 2, "segment": "Regular buyers", "customers": 3, "sales": 300000, "invoices": 15, "recency": 90,
     "tenure": 400},
]
SEG_CUSTOMERS = [
    {"customer_id": 14, "code": "C0014", "name": "Customer 14", "recency": 5, "invoices": 40, "sales": 600000,
     "tenure": 800, "first_inv": D(2024, 5, 1), "last_inv": D(2026, 10, 26), "state": "Kerala", "city": "Palakkad"},
    {"customer_id": 22, "code": "C0022", "name": "Customer 22", "recency": 35, "invoices": 20, "sales": 300000,
     "tenure": 700, "first_inv": D(2024, 6, 1), "last_inv": D(2026, 9, 26), "state": None, "city": None},
]
CUST_HEAD = [{"customer_id": 14, "code": "C0014", "name": "Customer 14", "state": "Kerala", "city": "Palakkad",
              "country": "India"}]
CUST_MONTHS = [{"start": D(2026, 8, 21), "month": "Sep 2026", "sales": 100000, "invoices": 3},
               {"start": D(2026, 9, 21), "month": "Oct 2026", "sales": 120000, "invoices": 4}]
CUST_FORECAST = [{"start": D(2026, 10, 21), "month": "Nov 2026", "value": 110000},
                 {"start": D(2026, 11, 21), "month": "Dec 2026", "value": 90000}]
CUST_PRODUCTS = [{"code": "FG00849", "description": "Trochoid pump", "units": 10, "sales": 260000, "invoices": 5,
                  "last_buy": D(2026, 10, 26)}]
CUST_INVOICES = [{"invoice": "INV/9", "day": D(2026, 10, 26), "so_number": 5, "n_lines": 2, "value": 52000}]


def _pair(cid, code, pcode, first, last, buys, units=10, value=100000, pid=1):
    return {"customer_id": cid, "product_id": pid, "customer_code": code, "customer_name": f"Customer {cid}",
            "state": "Kerala", "product_code": pcode, "description": f"Pump {pcode}", "buys": buys,
            "first_buy": first, "last_buy": last, "units": units, "value": value}


REPEAT = [
    # every 30 days, last 20-Oct -> due 19-Nov (in the horizon)
    _pair(14, "C0014", "FG00849", D(2026, 7, 22), D(2026, 10, 20), 4, units=8, value=200000),
    # every 60 days, last 10-Aug -> expected 9-Oct: 22 days late, less than one cycle -> overdue, due now
    _pair(22, "C0022", "FG00849", D(2026, 2, 11), D(2026, 8, 10), 4, units=4, value=40000),
    # every 30 days, last 1-Jan -> missed many cycles -> lapsed, left out
    _pair(31, "C0031", "FG00849", D(2025, 11, 2), D(2026, 1, 1), 3),
    # every 300 days, last 1-Oct -> expected Jul 2027: beyond 3 months, left out
    _pair(41, "C0041", "FG00500", D(2025, 2, 5), D(2026, 10, 1), 3, pid=2),
    # another product of C0014: every ~49 days, last 15-Oct -> due 3-Dec
    _pair(14, "C0014", "FG00500", D(2026, 4, 3), D(2026, 10, 15), 5, units=10, value=50000, pid=2),
]
DEMAND = [{"month_start": D(2026, 11, 1), "units": 62.2, "low": 40, "high": 80},
          {"month_start": D(2026, 12, 1), "units": 60.0, "low": 38, "high": 79}]
HISTORY = [{"month": "2026-09", "units": 70}, {"month": "2026-10", "units": 66}]
RULES = [
    {"a_id": 1, "a": "FG00849", "a_desc": "Trochoid pump", "b_id": 2, "b": "FG00500", "b_desc": "Coolant unit",
     "support": 0.05, "confidence": 40.0, "lift": 12.5, "pairs": 8, "a_invoices": 20, "evidence": "strong",
     "score": 30},
    {"a_id": 3, "a": "FG00300", "a_desc": "Gear pump", "b_id": 1, "b": "FG00849", "b_desc": "Trochoid pump",
     "support": 0.01, "confidence": 10.0, "lift": 2.0, "pairs": 3, "a_invoices": 30, "evidence": "weak", "score": 5},
]


def _buyer(cid, pid, invoices, value, code=None):
    return {"customer_id": cid, "product_id": pid, "code": code or f"C{cid:04d}", "name": f"Customer {cid}",
            "state": "Kerala", "invoices": invoices, "units": invoices, "value": value, "last_buy": D(2026, 9, 1)}


BASKET_BUYERS = [
    _buyer(14, 1, 5, 500000, "C0014"), _buyer(22, 1, 2, 200000, "C0022"), _buyer(31, 1, 1, 90000),  # bought A
    _buyer(22, 2, 4, 80000, "C0022"),                                    # C0022 already bought B
    _buyer(50, 3, 2, 30000), _buyer(14, 3, 1, 10000, "C0014"),           # bought FG00300
]
DATA = {"seg_summary": SEG_SUMMARY, "seg_customers": SEG_CUSTOMERS, "seg_states": [
    {"state": "Kerala", "customers": 1, "sales": 600000}, {"state": "", "customers": 1, "sales": 300000}],
    "cust_head": CUST_HEAD, "cust_segment": [{"segment": "Big regular buyers", "recency": 5, "invoices": 40,
                                              "sales": 600000, "tenure": 800}],
    "cust_months": CUST_MONTHS, "cust_forecast": CUST_FORECAST, "cust_products": CUST_PRODUCTS,
    "cust_invoices": CUST_INVOICES, "demand": DEMAND, "units_history": HISTORY, "repeat": REPEAT,
    "cust_fc_top": [{"customer_id": 14, "code": "C0014", "name": "Customer 14", "value": 300000}],
    "cust_fc_next": [{"n": 2, "value": 150000, "month": "Nov 2026"}], "rules": RULES, "rule_one": [],
    "rule_count": [{"n": 40, "strong": 9, "products": 20}], "basket_buyers": BASKET_BUYERS,
    "cust_rules": [RULES[0]]}


DATA.update({f"own_{name}": DATA[name] for name in ("seg_summary", "seg_customers", "seg_states")})


@pytest.fixture(autouse=True)
def fresh():
    cm.clear_cache()
    lifecycle_v2.clear_cache()
    lifecycle.clear_cache()
    yield
    cm.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    """Installs the fakes; returns {"reads": [(name, params)], "data": rows per read, "tables": set}."""
    state = {"reads": [], "data": copy.deepcopy(DATA), "tables": set(TABLES)}

    def read(name, params=(), scope="1 = 1", ids=0):
        sql = cm.sql_text(name, scope, ids)
        assert sql.count("%s") == len(params), (name, sql, params)   # every placeholder has its driver parameter
        assert "{" not in sql
        state["reads"].append((name, tuple(params)))
        rows = state["data"].get(name, [])
        if name == "rule_one":
            rows = [r for r in RULES if (r["a"], r["b"]) == tuple(params)] or rows
        return copy.deepcopy(rows)

    monkeypatch.setattr(cm, "_read", read)
    monkeypatch.setattr(q, "rows", lambda sql, params=(): copy.deepcopy(RUNS) if "ml_run_log" in sql else [])
    monkeypatch.setattr(q, "tables", lambda: state["tables"])
    monkeypatch.setattr(q, "as_of", lambda: D(2026, 10, 31))
    monkeypatch.setattr(lifecycle, "_product", lambda code: dict(PUMP) if code == "FG00849" else (
        {**PUMP, "product_id": 2, "product_code": "FG00500", "description": "Coolant unit"} if code == "FG00500"
        else None))
    monkeypatch.setattr(lifecycle, "_line", lambda lid: dict(LINE) if lid == 11 else None)
    monkeypatch.setattr(lifecycle, "_so_lines", lambda so: [dict(LINE)] if so == 5 else [])
    return state


def _chart(reply, key):
    return next(c for c in reply["charts"] if c["key"] == key)


def _kpi(reply, key):
    return next(k for k in reply["kpis"] if k["key"] == key)


def _check_shape(reply):
    assert reply["ready"] is True and reply["view"]["crumbs"]
    for k in reply["kpis"]:
        assert k["basis"] in BASES
        if k["value"] is None:
            assert k["basis"] == "missing" and k["missing"]["reason"]
    for c in reply["charts"]:
        assert c["basis"] in BASES and c["title"]
        for s in c.get("series", []):
            assert s["basis"] in BASES
        if c.get("targets"):
            assert len(c["targets"]) == len(c["categories"])
    for link in reply["through"]:
        assert re.match(r"^/(graph|new|ml-dashboard)(\?|$)", link["href"]), link
    text = json.dumps({k: v for k, v in reply.items() if k != "basis_labels"})   # the badge words are allowed
    assert not re.search(r"\b(demo|synthetic|simulated)\b", text, re.I), "no demo words in the popups"


# ---------------------------------------------------------------------------------------------- segments

def test_segments_overview_lists_the_groups_in_order_with_clickable_bars(fake):
    reply = cm.view("segments", {})
    _check_shape(reply)
    assert reply["view"]["level"] == "overview"
    share = _chart(reply, "share")
    assert share["categories"] == ["Big regular buyers", "Regular buyers", "Lapsed"]
    assert share["targets"][0] == {"segment": "Big regular buyers"}
    assert [s["basis"] for s in share["series"]] == ["predicted", "real"]
    assert _kpi(reply, "customers")["value"] == 6
    assert _kpi(reply, "top_share")["value"] == pytest.approx(900000 / 1250000 * 100, abs=0.1)
    assert _kpi(reply, "avg_invoice")["value"] == pytest.approx(1250000 / 77, abs=0.01)
    assert [a["params"] for a in reply["across"]][0] == {"segment": "Big regular buyers"}
    assert reply["run"]["validation"] and reply["run"]["method"]
    assert {r["params"]["segment"] for r in reply["items"]["rows"]} == {s["segment"] for s in SEG_SUMMARY}


def test_a_segment_lists_its_customers_and_drills_down_to_one(fake):
    reply = cm.view("segments", {"segment": "Big regular buyers"})
    _check_shape(reply)
    assert reply["view"]["level"] == "segment"
    assert [c["label"] for c in reply["view"]["crumbs"]] == ["Customer segments", "Big regular buyers"]
    rows = reply["items"]["rows"]
    assert rows[0]["params"] == {"segment": "Big regular buyers", "customer": "C0014"}
    assert "Palakkad, Kerala" in rows[0]["sub"] and "place not given" in rows[1]["sub"]
    assert _chart(reply, "features")["type"] == "scatter"
    assert _chart(reply, "top")["targets"][1] == {"segment": "Big regular buyers", "customer": "C0022"}
    assert _chart(reply, "states")["categories"] == ["Kerala", "State not given"]
    assert next(a for a in reply["across"] if a["current"])["label"] == "Big regular buyers"
    assert _kpi(reply, "share")["value"] == pytest.approx(72.0)


def test_a_customer_has_history_forecast_products_and_drill_up(fake):
    reply = cm.view("segments", {"segment": "Big regular buyers", "customer": "C0014"})
    _check_shape(reply)
    assert reply["view"]["level"] == "customer"
    assert [c["params"] for c in reply["view"]["crumbs"]] == [{}, {"segment": "Big regular buyers"},
                                                               {"customer": "C0014"}]
    trend = _chart(reply, "history")
    assert trend["categories"] == ["Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026"]
    assert [s["basis"] for s in trend["series"]] == ["real", "predicted"]
    assert trend["series"][1]["values"] == [None, 120000, 110000, 90000]   # the forecast starts at the last real month
    assert _kpi(reply, "segment")["text"] == "Big regular buyers"
    assert _kpi(reply, "forecast")["value"] == 200000
    assert any(link["href"] == "/graph?step=customer%3A14" for link in reply["through"])
    assert {a["model"] for a in reply["across"] if a.get("model")} >= {"segments", "buyers", "basket"}


def test_a_customer_without_recent_invoices_shows_the_older_history(fake, monkeypatch):
    calls = []
    months = fake["data"]["cust_months"]

    def read(name, params=(), scope="1 = 1", ids=0):
        if name == "cust_months":
            calls.append(params)
            return copy.deepcopy(months) if params[1] == cm.EARLIEST else []
        return copy.deepcopy(fake["data"].get(name, []))
    monkeypatch.setattr(cm, "_read", read)
    reply = cm.view("segments", {"customer": "C0014"})
    assert len(calls) == 2 and _chart(reply, "history")["series"][0]["values"][:2] == [100000, 120000]
    assert any("older sales months are shown" in m for m in reply["missing"])


def test_segments_scope_errors_and_missing_table(fake):
    with pytest.raises(lifecycle.BadRequest):
        cm.view("segments", {"segment": "Whales"})
    with pytest.raises(lifecycle.BadRequest):
        cm.view("segments", {"customer": "C 14; DROP"})
    fake["data"]["cust_head"] = []
    with pytest.raises(lifecycle.NotFound):
        cm.view("segments", {"customer": "C9999"})
    cm.clear_cache()
    fake["tables"].discard("ml_customer_segments")
    reply = cm.view("segments", {})
    assert reply["kpis"][0]["basis"] == "missing" and cm.SEGMENTS_MISSING in reply["missing"]


def test_a_product_scope_narrows_to_its_customers_and_an_order_offers_its_customer(fake):
    reply = cm.view("segments", {"product": "FG00849"})
    name, params = next(r for r in fake["reads"] if r[0] == "own_seg_summary")
    assert params == (D(2026, 10, 31), D(2026, 10, 31), 1)      # this product's invoices, not the customers' whole sales
    assert not any(r[0] == "seg_summary" for r in fake["reads"])
    assert reply["view"]["crumbs"][0]["label"].endswith("FG00849") and reply["focus"] is None
    reply = cm.view("segments", {"line": "11"})
    assert reply["view"]["level"] == "overview"
    assert reply["focus"] == {"label": "This order's customer C0014", "params": {"customer": "C0014"}}


# ---------------------------------------------------------------------------------------------- future buyers

def test_the_repeat_rule_keeps_due_and_overdue_pairs_only(fake):
    ctx = cm._Ctx("buyers", {})
    pairs = cm._pairs(ctx)
    keys = {(p["customer_code"], p["product_code"]) for p in pairs}
    assert keys == {("C0014", "FG00849"), ("C0022", "FG00849"), ("C0014", "FG00500")}
    due = {(p["customer_code"], p["product_code"]): p for p in pairs}
    first = due[("C0014", "FG00849")]
    assert first["gap"] == 30.0 and first["next"] == D(2026, 11, 19) and not first["overdue"]
    assert first["exp_units"] == 2.0 and first["exp_value"] == 50000
    late = due[("C0022", "FG00849")]
    assert late["overdue"] and late["due_month"] == "2026-11"
    assert [p["exp_value"] for p in pairs] == sorted((p["exp_value"] for p in pairs), reverse=True)


def test_buyers_overview_kpis_forecast_chart_matrix_and_drills(fake):
    reply = cm.view("buyers", {})
    _check_shape(reply)
    assert _kpi(reply, "buyers")["value"] == 2 and _kpi(reply, "buyers")["basis"] == "predicted"
    assert _kpi(reply, "exp_value")["value"] == pytest.approx(50000 + 10000 + 10000)
    assert _kpi(reply, "next_units")["value"] == 62.2 and "Nov 2026" in _kpi(reply, "next_units")["label"]
    assert _kpi(reply, "fc_customers")["value"] == 2
    fc = _chart(reply, "forecast")
    assert fc["categories"] == ["2026-09", "2026-10", "2026-11", "2026-12"]
    assert fc["series"][0]["basis"] == "real" and fc["series"][1]["basis"] == "predicted"
    assert fc["series"][1]["dashed"] and fc["band"] is None    # never add the 80 % range over many products
    due = _chart(reply, "due")
    assert due["categories"] == ["2026-11", "2026-12", "2027-01"] and due["series"][0]["values"] == [2, 1, 0]
    matrix = _chart(reply, "matrix")
    assert matrix["type"] == "heatmap" and matrix["row_targets"][0] == {"customer": "C0014"}
    assert len(matrix["cells"]) == 3
    assert _chart(reply, "top_items")["targets"][0] == {"item": "FG00849"}
    assert _chart(reply, "ml_customers")["targets"] == [{"customer": "C0014"}]
    assert reply["items"]["kind"] == "pair" and reply["items"]["rows"][0]["kpi"]["basis"] == "predicted"
    assert "probability" in " ".join(reply["notes"])


def test_buyers_product_scope_has_the_forecast_band_and_the_item_level(fake):
    reply = cm.view("buyers", {"product": "FG00849"})
    assert _chart(reply, "forecast")["band"]["low"][-2:] == [40, 38]
    assert ("repeat", (D(2026, 10, 31), 1, cm.MIN_BUYS)) in fake["reads"]
    reply = cm.view("buyers", {"item": "FG00500"})
    _check_shape(reply)
    assert reply["view"]["level"] == "item" and _kpi(reply, "buyers")["value"] == 1
    assert reply["items"]["rows"][0]["params"] == {"item": "FG00500", "customer": "C0014"}
    with pytest.raises(lifecycle.NotFound):
        cm.view("buyers", {"item": "FG99999"})


def test_buyers_customer_level_lists_its_likely_next_products(fake):
    reply = cm.view("buyers", {"customer": "C0014"})
    _check_shape(reply)
    assert _kpi(reply, "due")["value"] == 2
    assert _chart(reply, "due_items")["targets"] == [{"item": "FG00849"}, {"item": "FG00500"}]
    assert reply["items"]["rows"][0]["label"].startswith("FG00849")
    assert _chart(reply, "products")["targets"] == [{"item": "FG00849"}]


def test_buyers_without_the_ml_forecast_still_draw_the_history(fake):
    fake["tables"] -= {"ml_demand_forecast", "ml_sales_forecast"}
    reply = cm.view("buyers", {})
    fc = _chart(reply, "forecast")
    assert fc["basis"] == "real" and len(fc["series"]) == 1 and fc["note"]
    assert _kpi(reply, "next_units")["basis"] == "missing" and _kpi(reply, "buyers")["value"] == 2
    assert any("ml_demand_forecast" in m for m in reply["missing"])
    assert not any(r[0] in ("demand", "cust_fc_top", "cust_fc_next") for r in fake["reads"])


# ---------------------------------------------------------------------------------------------- market basket

def test_basket_overview_offers_customers_who_bought_a_but_not_b(fake):
    reply = cm.view("basket", {})
    _check_shape(reply)
    first = reply["items"]["rows"][0]
    assert first["params"] == {"rule": "FG00849~FG00500"}
    # bought FG00849: C0014, C0022, C0031; C0022 already has FG00500 -> 2 to offer
    assert _chart(reply, "offers")["series"][0]["values"][0] == 2
    # FG00500: 80,000 over 4 invoices = 20,000 per invoice x 40 % confidence x 2 customers
    assert first["kpi"]["value"] == pytest.approx(16000) and first["kpi"]["basis"] == "estimated"
    assert _kpi(reply, "customers")["value"] == 3      # C0014 + C0031 (rule 1), C0050 ... rule 2: buyers of FG00300
    assert _kpi(reply, "rules")["sub"].startswith("of 40 rules (9 strong)")
    assert _chart(reply, "lift")["categories"][0] == "FG00849 -> FG00500"
    assert _chart(reply, "support_confidence")["points"][0]["params"] == {"rule": "FG00849~FG00500"}
    net = _chart(reply, "network")
    assert {n["id"] for n in net["nodes"]} == {"FG00849", "FG00500", "FG00300"} and len(net["links"]) == 2
    assert reply["items"]["rows"][1]["badges"] == ["weak evidence"]
    assert ("rules", (cm.TOP_RULES,)) in fake["reads"]


def test_a_rule_lists_the_customers_to_offer_and_drills_to_a_customer(fake):
    reply = cm.view("basket", {"rule": "FG00849~FG00500"})
    _check_shape(reply)
    assert reply["view"]["level"] == "rule"
    assert [r["params"] for r in reply["items"]["rows"]] == [{"rule": "FG00849~FG00500", "customer": "C0014"},
                                                              {"rule": "FG00849~FG00500", "customer": "C0031"}]
    assert _chart(reply, "reach")["series"][0]["values"] == [3, 1, 2]
    assert next(a for a in reply["across"] if a["current"])["label"] == "FG00849 -> FG00500"
    reply = cm.view("basket", {"rule": "FG00849~FG00500", "customer": "C0014"})
    _check_shape(reply)
    assert reply["view"]["crumbs"][1]["params"] == {"rule": "FG00849~FG00500"}
    assert _kpi(reply, "offers")["value"] == 1 and _chart(reply, "offers")["targets"] == [{"rule": "FG00849~FG00500"}]
    assert ("cust_rules", (14, D(2026, 10, 31), 14)) in fake["reads"]


def test_basket_errors_and_product_scope(fake):
    for bad in ("FG1", "FG1~", "a b~c", "x~y~z"):
        with pytest.raises(lifecycle.BadRequest):
            cm.view("basket", {"rule": bad})
    with pytest.raises(lifecycle.NotFound):
        cm.view("basket", {"rule": "FG00001~FG00002"})
    cm.view("basket", {"product": "FG00849"})
    assert ("rules", ("FG00849", "FG00849", cm.TOP_RULES)) in fake["reads"]
    fake["tables"].discard("ml_cross_sell")
    cm.clear_cache()
    reply = cm.view("basket", {})
    assert reply["kpis"][0]["basis"] == "missing" and cm.RULES_MISSING in reply["missing"]


def test_unknown_model_and_cache(fake):
    with pytest.raises(lifecycle.NotFound):
        cm.view("churn", {})
    cm.view("buyers", {})
    n = sum(1 for r in fake["reads"] if r[0] == "repeat")
    cm.view("buyers", {})
    assert sum(1 for r in fake["reads"] if r[0] == "repeat") == n       # kept in the cache
    cm.clear_cache()
    cm.view("buyers", {})
    assert sum(1 for r in fake["reads"] if r[0] == "repeat") == n + 1


def test_one_product_leaves_out_or_names_the_figures_of_all_products(fake):
    """23-Dec: the page shows one pump - no figure over every product without saying so."""
    seg = cm.view("segments", {"product": "FG00849"})
    _check_shape(seg)
    assert _kpi(seg, "sales")["label"] == "Their FG00849 sales"
    assert _chart(seg, "value")["title"] == "FG00849 sales per segment"
    cm.view("segments", {"product": "FG00849", "segment": "Big regular buyers"})
    assert ("own_seg_customers", (D(2026, 10, 31), D(2026, 10, 31), 1, "Big regular buyers", cm.SCATTER_POINTS)) \
        in fake["reads"]
    buy = cm.view("buyers", {"product": "FG00849"})
    _check_shape(buy)
    assert [k["key"] for k in buy["kpis"]] == ["buyers", "exp_value", "next_units"]
    assert "ml_customers" not in {c["key"] for c in buy["charts"]}
    assert not any(r[0] in ("cust_fc_top", "cust_fc_next") for r in fake["reads"])
    one = cm.view("basket", {"product": "FG00849", "customer": "C0014"})
    _check_shape(one)
    assert ("cust_rules", (14, D(2026, 10, 31), 14, "FG00849", "FG00849")) in fake["reads"]
    assert _kpi(one, "lifetime")["label"] == "Lifetime sales, all products"
    assert _kpi(cm.view("segments", {"customer": "C0014"}), "lifetime")["label"] == "Lifetime sales"


def test_every_sql_is_read_only_and_parameterised():
    for name in cm.SQL:
        sql = cm.sql_text(name, "1 = 1", 2)
        assert sql.lstrip().upper().startswith("SELECT") and ";" not in sql
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE)\b", sql, re.I)


# ---------------------------------------------------------------------------------------------- the API

def test_the_api_needs_a_sign_in_and_only_get(client, user, fake):
    assert api_get(client, "api_lifecycle_v2_customer_ml", "segments").status_code == 401
    client.force_login(user)
    assert api_post(client, "api_lifecycle_v2_customer_ml", {}, "segments").status_code == 405


def test_the_api_answers_and_maps_the_errors(client, user, fake, monkeypatch):
    client.force_login(user)
    for model in cm.MODELS:
        r = api_get(client, "api_lifecycle_v2_customer_ml", model)
        assert r.status_code == 200 and r.json()["model"] == model and r.json()["kpis"]
    r = api_get(client, "api_lifecycle_v2_customer_ml", "segments", data={"segment": "nope"})
    assert r.status_code == 400 and r.json()["ready"] is False and r.json()["error"]
    assert api_get(client, "api_lifecycle_v2_customer_ml", "nope").status_code == 404
    assert api_get(client, "api_lifecycle_v2_customer_ml", "buyers", data={"product": "FG99999"}).status_code == 404

    def down(*args, **kwargs):
        raise lifecycle.Unavailable(lifecycle.MYSQL_DOWN)
    cm.clear_cache()
    monkeypatch.setattr(cm, "_read", down)
    r = api_get(client, "api_lifecycle_v2_customer_ml", "basket")
    assert r.status_code == 503 and r.json()["error"] == lifecycle.MYSQL_DOWN
