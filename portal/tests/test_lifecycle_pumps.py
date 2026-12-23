"""One pump at a time on the Product Lifecycle page (23-Dec): portal/lifecycle_pumps.py (the fixed "Select product" list)
and lifecycle_v2 with one product in scope (nothing plant-wide, the overview does not wait for the material plan).

Fakes only (the fixture of test_lifecycle_v2.py). Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_pumps.py -q -p no:cacheprovider
"""
import json
import re

import pytest

from portal import lifecycle, lifecycle_pumps, lifecycle_v2, materials
from portal import lifecycle_v2_sql as q
from portal.tests.test_lifecycle_v2 import _stage, fake, fresh  # noqa: F401 - fixtures
from portal.tests.test_views_ask import api_get, api_post

NAMES = {"FG01656": "Trochoid pump GX-280-1B 7.5kW", "FG01116": "Procon Pump PR-317-3A 7.5kW",
         "FG01633": "Procon Pump CP-285-1B 2.2kW", "FG00644": "Trochoid pump CP-802-3A 7.5kW",
         "FG01429": "Procon Pump PR-894-1B 7.5kW", "FG00653": "Coolant pump CP-166-3A 7.5kW"}
PUMP = {"product": "FG00849"}


@pytest.fixture
def names(monkeypatch):
    held = dict(NAMES)
    monkeypatch.setattr(q, "rows", lambda sql, params=(): [
        {"code": c, "name": held[c]} for c in sorted(params) if c in held])
    return held


# ---------- the list ----------

def test_the_list_is_the_six_fixed_pumps_in_order_with_the_names_of_the_database(names):
    reply = lifecycle_pumps.pumps()
    assert reply["default"] == "FG01656" and len(reply["pumps"]) == 6
    assert reply["pumps"] == [{"code": c, "name": NAMES[c]} for c in lifecycle_pumps.PUMPS]    # no numbers
    assert lifecycle_pumps.PUMPS_SQL.count("%s") == 6


def test_a_code_that_is_not_there_is_left_out(names):
    del names["FG01656"], names["FG00644"]
    reply = lifecycle_pumps.pumps()
    assert [p["code"] for p in reply["pumps"]] == ["FG01116", "FG01633", "FG01429", "FG00653"]
    assert reply["default"] == "FG01116"


def test_no_pump_at_all_is_an_empty_list(names):
    names.clear()
    assert lifecycle_pumps.pumps() == {"ready": True, "error": None, "default": None, "pumps": []}


def test_the_api(client, user, names, monkeypatch):
    assert api_get(client, "api_lifecycle_v2_pumps").status_code == 401
    client.force_login(user)
    assert api_post(client, "api_lifecycle_v2_pumps", {}).status_code == 405
    r = api_get(client, "api_lifecycle_v2_pumps")
    assert r.status_code == 200 and r.json()["default"] == "FG01656"

    def down(sql, params=()):
        raise lifecycle.Unavailable(lifecycle.MYSQL_DOWN)
    lifecycle_v2.clear_cache()
    monkeypatch.setattr(q, "rows", down)
    r = api_get(client, "api_lifecycle_v2_pumps")
    assert r.status_code == 503 and r.json()["pumps"] == [] and r.json()["error"] == lifecycle.MYSQL_DOWN


# ---------- one product: nothing plant-wide ----------

@pytest.mark.parametrize("params", [PUMP, {"line": "11"}])
def test_no_plant_wide_number_or_read_for_one_product(fake, params):  # noqa: F811
    for key in lifecycle_v2.STAGE_KEYS:
        text = json.dumps({k: v for k, v in lifecycle_v2.stage({**params, "stage": key}).items()
                           if k in ("kpis", "chart", "statements", "ml", "stage")})
        assert not re.search(r"plant-wide|outside-processing|over capacity|not reviewed", text, re.I), (key, text)
    for name in q.ALL_ONLY:
        assert q.PLANT[name][1] not in fake["rows"], name


def test_procurement_counts_the_parts_of_this_product_only(fake):  # noqa: F811
    pop = lifecycle_v2.stage({**PUMP, "stage": "procurement"})
    short = next(k for k in pop["kpis"] if k["key"] == "plan_shortages")
    assert short["value"] == 1 and "this product's 2 parts" in short["sub"]
    assert pop["stage"]["status"] == "act" and "PP-MOT-0075" in pop["statements"]["next"]["text"]
    reorder = next(b for b in pop["ml"] if b["key"] == "material_reorder")
    assert [v["value"] for v in reorder["values"]] == [1, 1] and reorder["record_ids"] == ["item:RM0011"]
    # the shortage of a part this product does not use is not shown
    lifecycle_v2.clear_cache()
    fake["facts"]["parts"] = [{"code": "RM0011"}]
    pop = lifecycle_v2.stage({**PUMP, "stage": "procurement"})
    assert next(k for k in pop["kpis"] if k["key"] == "plan_shortages")["value"] == 0
    assert pop["stage"]["status"] != "act"
    # no bill of materials: missing with the reason, never 0
    lifecycle_v2.clear_cache()
    fake["facts"]["parts"] = []
    pop = lifecycle_v2.stage({**PUMP, "stage": "procurement"})
    kpi = next(k for k in pop["kpis"] if k["key"] == "plan_shortages")
    assert kpi["value"] is None and kpi["basis"] == "missing" and "this product" in kpi["missing"]["reason"]
    assert "material_reorder" not in {b["key"] for b in pop["ml"]}


def test_a_purchase_order_counts_with_the_share_of_its_lot():
    for level, keys in (("product", {"code": "FG1", "pid": 1}),
                        ("order", {"code": "FG1", "pid": 1, "lid": 1, "so": 5, "so_date": None})):
        sql, _ = q.statement("po_m", {"level": level, "keys": keys}, None, None)
        assert "x.qty / NULLIF(p.received_qty, 0)" in sql
    assert "x.qty" not in q.statement("po_m", {"level": "all", "keys": {}}, None, None)[0]


def test_planning_shows_the_orders_of_this_product(fake):  # noqa: F811
    pop = lifecycle_v2.stage({**PUMP, "stage": "planning"})
    assert [k["key"] for k in pop["kpis"]] == ["on_plan", "planned_orders", "material_ready"]
    assert pop["kpis"][2]["value"] == 50.0                      # 1 of its 2 parts
    assert [s["name"] for s in pop["chart"]["series"]] == ["By the planned date", "Later"]
    assert sum(pop["chart"]["series"][0]["values"]) == 3 and sum(pop["chart"]["series"][1]["values"]) == 1
    assert pop["stage"]["status"] == "watch"
    everything = lifecycle_v2.stage({"stage": "planning"})        # all products: the work centres stay
    assert "over_capacity" in {k["key"] for k in everything["kpis"]}


def test_the_machine_blocks_are_about_the_runs_that_made_the_product(fake):  # noqa: F811
    blocks = {b["key"]: b for b in lifecycle_v2.stage({**PUMP, "stage": "production"})["ml"]}
    assert blocks["machine_health"]["values"][0]["value"] == 1 and "of 7 runs of this product" in blocks["machine_health"]["headline"]
    assert blocks["machine_anomaly"]["values"][0]["value"] == 4
    lifecycle_v2.clear_cache()
    fake["facts"]["machine_runs"] = [{"machines": 0, "runs": 0, "flagged": 0}]
    assert lifecycle_v2.stage({**PUMP, "stage": "production"})["ml"] == []


# ---------- speed: the overview of one product does not wait for the material plan ----------

def test_the_overview_of_one_product_does_not_wait_for_the_plan(fake, monkeypatch):  # noqa: F811
    fake["kept"] = False
    calls = []
    plan = materials.overview

    def counted(scenario="expected"):
        calls.append(1)
        return plan(scenario)
    monkeypatch.setattr(materials, "overview", counted)
    first = lifecycle_v2.overview(PUMP)
    assert first["partial"] is True and calls == [] and _stage(first, "procurement")["status"] != "act"
    lifecycle_v2.stage({**PUMP, "stage": "invoice"})
    assert calls == []
    full = lifecycle_v2.overview({**PUMP, "full": "1"})
    assert full["partial"] is False and calls == [1] and _stage(full, "procurement")["status"] == "act"
    # every card's number is the same in both replies
    assert [s["kpi"] for s in first["stages"]] == [s["kpi"] for s in full["stages"]]
    # once worked out, the plain overview has it too; the plan's stages and the other scopes always wait
    assert lifecycle_v2.overview(PUMP)["partial"] is False
    lifecycle_v2.clear_cache()
    pop = lifecycle_v2.stage({**PUMP, "stage": "procurement"})
    assert next(k for k in pop["kpis"] if k["key"] == "plan_shortages")["value"] == 1
    assert lifecycle_v2.overview({})["partial"] is False


def test_kept_says_whether_the_plan_is_in_the_cache(monkeypatch):
    materials.clear_cache()
    assert materials.kept() is False
    monkeypatch.setattr(materials, "_work_out", lambda scenario: "plan")
    materials._build("expected")
    assert materials.kept() is True and materials.kept("low") is False
    materials.clear_cache()
