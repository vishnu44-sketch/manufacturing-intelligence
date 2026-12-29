"""09-Dec: the Cost Estimator - the costing rule (the plan's worked example exactly), missing inputs, and the API
(/api/cost/...): shapes, 400s, own history, the STEP reader (mi-cad) mocked - never a real HTTP call.
10-Dec: each part's product link (item master + "Used in" from the synthetic demo BOM, cost_links.py) - the warehouse
is always a fake here (never the real ss_gold).
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost.py -q -p no:cacheprovider
"""
import datetime
import json

import httpx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from portal import cost, cost_links, materials
from portal.models import CadPart, CostEstimate, CostOperation, CostRoute, MaterialRate
from portal.rag import warehouse

WORKED_OP = {"seq": 10, "operation": "CNC turning", "work_centre": "L-1", "setup_min_per_batch": 60,
             "run_min_per_part": 10, "hourly_rate_inr": 600}
WORKED_MATERIAL = {"grade": "TEST", "density_g_cm3": 7.85, "inr_per_kg": 120}
STEP_TEXT = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
GEOMETRY = {"volume_mm3": 100000.0, "surface_area_mm2": 20000.0, "length_mm": 100.0, "width_mm": 50.0,
            "height_mm": 20.0, "solids": 1, "warnings": []}


@pytest.fixture(autouse=True)
def data_folder(tmp_path, monkeypatch):
    """The app's data folder (STEP files, the model file) is a test folder; the STEP reader is 'down' by default."""
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})

    def no_network(*args, **kwargs):
        raise httpx.ConnectError("no mi-cad in tests")
    monkeypatch.setattr(cost.httpx, "get", no_network)
    monkeypatch.setattr(cost.httpx, "post", no_network)


# ---------- a fake ss_gold for the product link (cost_links.py) ----------

D = datetime.date
FAKE_MASTER = [("RM0001", "Rotor FC200 type 1", "Raw material", None, "84139190"),
               ("RM0002", "Shaft FC200 type 2", "Raw material", None, "84139190"),
               ("RM0003", "Casing FC200 type 3", "Raw material", None, "84139190")]
# parent, revision, effective_from, effective_to, component, qty_per, scrap_pct, uom - two products use RM0001 through
# a sub-assembly and a machined item; FG00003 uses RM0003 only from its revision B (a later date); RM0002 is in no BOM
FAKE_BOM = [("FG00001", "A", D(2024, 4, 1), None, "SA-1", 1, 0, "EA"),
            ("SA-1", "A", D(2024, 4, 1), None, "MC-RT-RM0001", 1, 0, "EA"),
            ("MC-RT-RM0001", "A", D(2024, 4, 1), None, "RM0001", 1, 4, "EA"),
            ("FG00002", "A", D(2024, 4, 1), None, "SA-2", 1, 0, "EA"),
            ("SA-2", "A", D(2024, 4, 1), None, "MC-RT-RM0001", 2, 0, "EA"),
            ("FG00003", "A", D(2024, 4, 1), D(2026, 12, 31), "PP-1", 1, 0, "EA"),
            ("FG00003", "B", D(2027, 1, 1), None, "RM0003", 1, 0, "EA")]
FAKE_PRODUCTS = [("FG00001", "Coolant pump CP-1 0.4kW", "Coolant pump", "Coolant pumps"),
                 ("FG00002", "Hydraulic motor HM-2 1.5kW", "Hydraulic motor", "Hydraulic motors"),
                 ("FG00003", "Trochoid pump TP-3 0.75kW", "Trochoid pump", "Trochoid pumps")]


class FakeWarehouse:
    """warehouse.run_select_params for cost_links' three fixed SELECTs; .calls counts the reads, .fail makes a read
    fail ('all' = MySQL down, 'bom' = the sim tables are not there)."""

    def __init__(self):
        self.calls, self.fail = [], None

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        if self.fail == "all":
            raise warehouse.WarehouseUnavailable("Cannot connect to MySQL")
        if sql.startswith("SELECT product_code, product_description, item_group"):
            rows = [list(r) for r in FAKE_MASTER if r[0] in params]
            return {"columns": ["product_code", "product_description", "item_group", "product_category", "hsn_code"],
                    "rows": rows, "truncated": False}
        if self.fail == "bom":
            raise warehouse.QueryError("(1146) Table 'ss_gold.sim_bom_headers' doesn't exist")
        if sql == cost_links.BOM_SQL:
            return {"columns": ["parent_item_code", "revision", "effective_from", "effective_to", "component_item_code",
                                "qty_per", "scrap_pct", "uom"], "rows": [list(r) for r in FAKE_BOM], "truncated": False}
        if sql == cost_links.PRODUCTS_SQL:
            return {"columns": ["product_code", "product_description", "family_name", "category"],
                    "rows": [list(r) for r in FAKE_PRODUCTS], "truncated": False}
        raise AssertionError(f"unexpected SQL: {sql}")


@pytest.fixture(autouse=True)
def fake_gold(monkeypatch):
    """Every test: the product link reads a fake ss_gold (never the real one), today is 10-Dec-2026, no kept reads."""
    fake = FakeWarehouse()
    monkeypatch.setattr(cost_links.warehouse, "run_select_params", fake)
    monkeypatch.setattr(materials, "today", lambda: D(2026, 12, 10))
    cost_links.clear_cache()
    yield fake
    cost_links.clear_cache()


# ---------- the costing rule ----------

def test_the_plans_worked_example_for_20_parts():
    result = cost.estimate(WORKED_MATERIAL, [WORKED_OP], 20, stock_weight_kg=0.8)
    assert result["ok"] and result["missing"] == []
    assert result["material"] == {"grade": "TEST", "weight_kg": 0.8, "weight_from": "stock weight",
                                  "inr_per_kg": 120, "cost_per_part": 96.0}
    op = result["operations"][0]
    assert op["setup_share_per_part"] == 30.0 and op["cost_per_part"] == 130.0
    assert result["machining_per_part"] == 130.0
    assert result["total_per_part"] == 226.0 and result["batch_total"] == 4520.0


def test_the_plans_worked_example_at_100_parts():
    result = cost.estimate(WORKED_MATERIAL, [WORKED_OP], 100, stock_weight_kg=0.8)
    assert result["total_per_part"] == 202.0 and result["batch_total"] == 20200.0
    assert result["operations"][0]["setup_share_per_part"] == 6.0


def test_without_a_stock_weight_the_weight_is_volume_times_density():
    # 100,000 mm3 = 100 cm3 x 7.85 g/cm3 = 785 g
    result = cost.estimate(WORKED_MATERIAL, [WORKED_OP], 20, volume_mm3=100000)
    assert result["material"]["weight_kg"] == 0.785 and result["material"]["weight_from"] == "volume x density"
    assert result["material"]["cost_per_part"] == 94.2
    assert any("volume x density" in line for line in result["assumptions"])


@pytest.mark.parametrize("batch", [1, 3, 7, 13, 20, 37, 99, 333, 1000])
@pytest.mark.parametrize("volume", [12345.678, 98765.4321, 1234567.89])
def test_the_shown_amounts_always_add_up_to_the_paise(batch, volume):
    """16-Dec: full precision inside; each amount rounded to the paise once; the totals add up the shown amounts."""
    from decimal import Decimal
    material = {"grade": "TEST", "density_g_cm3": 7.2, "inr_per_kg": 95.37}
    operations = [{**WORKED_OP, "seq": 10, "setup_min_per_batch": 17, "run_min_per_part": 3.3, "hourly_rate_inr": 455},
                  {**WORKED_OP, "seq": 20, "setup_min_per_batch": 41, "run_min_per_part": 7.7, "hourly_rate_inr": 715}]
    result = cost.estimate(material, operations, batch, volume_mm3=volume)
    paise = lambda v: Decimal(str(v))
    ops = sum(paise(op["cost_per_part"]) for op in result["operations"])
    assert paise(result["machining_per_part"]) == ops
    assert paise(result["total_per_part"]) == paise(result["material"]["cost_per_part"]) + ops
    assert paise(result["batch_total"]) == paise(result["total_per_part"]) * batch
    # the material line: the weight as shown x the rate = the material cost as shown
    weight = paise(result["material"]["weight_kg"])
    assert (weight * paise(95.37)).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP") == paise(result["material"]["cost_per_part"])
    for value in (result["machining_per_part"], result["total_per_part"], result["batch_total"]):
        assert paise(value) == paise(value).quantize(Decimal("0.01"))


def test_operations_are_summed():
    second = {**WORKED_OP, "seq": 20, "setup_min_per_batch": 30, "run_min_per_part": 6, "hourly_rate_inr": 900}
    result = cost.estimate(WORKED_MATERIAL, [second, WORKED_OP], 20, stock_weight_kg=0.8)
    assert [op["seq"] for op in result["operations"]] == [10, 20]       # in route order
    assert result["machining_per_part"] == 130.0 + 112.5                  # (1.5 + 6) / 60 x 900


@pytest.mark.parametrize("material, operations, batch, weight, expected", [
    (None, [WORKED_OP], 20, 0.8, "material rate for FC999"),
    (WORKED_MATERIAL, [], 20, 0.8, "manufacturing route"),
    (WORKED_MATERIAL, [WORKED_OP], 20, None, "geometry or raw stock weight"),
    (WORKED_MATERIAL, [WORKED_OP], 0, 0.8, "batch quantity of at least 1"),
])
def test_a_missing_input_gives_no_estimate(material, operations, batch, weight, expected):
    result = cost.estimate(material, operations, batch, stock_weight_kg=weight, grade="FC999")
    assert result["ok"] is False and result["total_per_part"] is None and result["batch_total"] is None
    assert any(line.startswith(expected) for line in result["missing"])


def test_no_grade_at_all_says_material_grade():
    assert cost.estimate(None, [WORKED_OP], 5, stock_weight_kg=1)["missing"] == ["material grade"]


# ---------- the API ----------

@pytest.fixture
def records(db):
    rate = MaterialRate.objects.create(grade="FC200", description="Grey cast iron", density_g_cm3=7.2,
                                       inr_per_kg=120, rate_date=datetime.date(2026, 12, 1), source="test")
    MaterialRate.objects.create(grade="FC200", density_g_cm3=7.2, inr_per_kg=99,
                                rate_date=datetime.date(2026, 1, 1), source="old")        # an older rate: not used
    route = CostRoute.objects.create(name="Test route", part_family="Rotor", source="test")
    CostOperation.objects.create(route=route, **{k: v for k, v in WORKED_OP.items()})
    part = CadPart.objects.create(product_code="RM0001", description="Rotor FC200 type 1", drawing_no="SIM-RM0001",
                                  revision="A", material_grade="FC200", route=route, volume_mm3=100000,
                                  surface_area_mm2=20000, length_mm=100, width_mm=100, height_mm=20,
                                  finished_weight_kg=0.72, stock_form="Casting", stock_weight_kg=0.8)
    return {"rate": rate, "route": route, "part": part}


def post(client, name, data):
    return client.post(reverse(name), data=json.dumps(data), content_type="application/json")


def test_every_endpoint_needs_a_sign_in(client, db):
    for name in ("api_cost_parts", "api_cost_options", "api_cost_history"):
        assert client.get(reverse(name)).status_code == 401
    assert post(client, "api_cost_estimate", {}).status_code == 401
    assert client.post(reverse("api_cost_step")).status_code == 401
    assert client.post(reverse("api_cost_parts")).status_code == 405   # GET only (api_view checks the method first)


def test_parts_shape(client, user, records):
    client.force_login(user)
    body = client.get(reverse("api_cost_parts")).json()
    part = body["parts"][0]
    assert set(part) >= {"part_id", "product_code", "description", "drawing_no", "revision", "material_grade",
                         "has_step", "geometry", "route_id", "engineering_confirmed", "simulated", "missing"}
    assert set(part["geometry"]) == {"volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm",
                                     "finished_weight_kg", "stock_weight_kg"}
    assert part["has_step"] is False and part["route_id"] == records["route"].pk and part["simulated"] is True
    assert "STEP file" in part["missing"] and "engineering confirmation of the drawing / STEP link" in part["missing"]


def test_options_shape_and_the_newest_rate(client, user, records):
    client.force_login(user)
    body = client.get(reverse("api_cost_options")).json()
    assert set(body) == {"materials", "routes", "model", "step_reader"}
    prices = body["materials"][0].pop("prices")          # 23-Dec: what the grade costs in each stock form
    assert set(prices) == {"", "casting", "bar", "plate"}
    assert all((p["kind"], p["label"], p["inr"]) == ("ours", "Our rate, to be confirmed", 120) for p in prices.values())
    assert body["materials"] == [{"grade": "FC200", "density_g_cm3": 7.2, "inr_per_kg": 120,
                                  "rate_date": "2026-12-01", "source": "test", "simulated": True,
                                  "description": "Grey cast iron"}]
    route = body["routes"][0]
    assert route["route_id"] == records["route"].pk and route["name"] == "Test route" and route["simulated"] is True
    ours = {"rate_status": "ours", "rate_label": "Our rate, to be confirmed",      # 28-Dec: its row in the price list
            "rate_list": {"group": "machine_rate", "id": records["route"].operations.get().pk}}
    assert route["operations"] == [{**WORKED_OP, **ours}]
    assert body["model"] is None and body["step_reader"] is False


def test_the_estimate_of_a_part_is_the_worked_example_and_is_saved(client, user, records):
    client.force_login(user)
    r = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "material_grade": "FC200",
                                           "route_id": records["route"].pk, "batch_qty": 20})
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"ok", "missing", "inputs", "material", "operations", "machining_per_part", "total_per_part",
                         "batch_qty", "batch_total", "model", "assumptions", "simulated"}
    assert body["ok"] is True and body["missing"] == []
    assert body["material"]["cost_per_part"] == 96.0 and body["material"]["weight_from"] == "stock weight"
    assert body["machining_per_part"] == 130.0 and body["total_per_part"] == 226.0 and body["batch_total"] == 4520.0
    assert body["inputs"]["product_code"] == "RM0001" and body["inputs"]["rate_date"] == "2026-12-01"
    assert body["model"] is None and body["simulated"] is True
    assert set(body["operations"][0]) == {"seq", "operation", "work_centre", "setup_min_per_batch",
                                          "run_min_per_part", "hourly_rate_inr", "setup_share_per_part",
                                          "cost_per_part", "rate_status", "rate_label", "rate_list"}
    saved = CostEstimate.objects.get()
    assert saved.user == user and saved.total_per_part == 226.0 and saved.batch_total == 4520.0

    what_if = post(client, "api_cost_estimate", {"product_code": "RM0001", "material_grade": "FC200",
                                                 "route_id": records["route"].pk, "batch_qty": 100}).json()
    assert what_if["total_per_part"] == 202.0


def test_another_material_weighs_the_same_stock_with_its_density(client, user, records):
    MaterialRate.objects.create(grade="ADC12", density_g_cm3=2.7, inr_per_kg=260, rate_date=datetime.date(2026, 12, 1))
    client.force_login(user)
    body = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "material_grade": "ADC12",
                                              "batch_qty": 20}).json()
    # 0.8 kg of FC200 stock (7.2 g/cm3) is 0.3 kg of ADC12 (2.7 g/cm3): 0.3 x 260 = 78
    assert body["material"]["weight_kg"] == 0.3 and body["material"]["cost_per_part"] == 78.0
    assert any(line.startswith("Stock weight for ADC12") for line in body["assumptions"])
    typed = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "material_grade": "ADC12",
                                               "batch_qty": 20, "stock_weight_kg": 0.5}).json()
    assert typed["material"]["weight_kg"] == 0.5                         # a typed stock weight is used as it is


def test_typed_geometry_without_a_part(client, user, records):
    client.force_login(user)
    body = post(client, "api_cost_estimate", {"product_code": "NEW-1", "geometry": {"volume_mm3": 100000},
                                              "material_grade": "fc200", "route_id": records["route"].pk,
                                              "batch_qty": "20"}).json()
    assert body["ok"] and body["material"]["weight_from"] == "volume x density"
    assert body["material"]["weight_kg"] == 0.72 and body["inputs"]["part_id"] is None


def test_a_missing_rate_is_a_message_not_an_estimate(client, user, records):
    client.force_login(user)
    body = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "material_grade": "TI64",
                                              "route_id": records["route"].pk, "batch_qty": 10}).json()
    assert body["ok"] is False and body["total_per_part"] is None
    assert body["missing"] == ["material rate for TI64 (no INR/kg rate recorded)"]
    assert "missing" in body["message"]
    assert not CostEstimate.objects.exists()                             # only real estimates go to the history


def test_batch_zero_is_missing_not_an_error(client, user, records):
    client.force_login(user)
    body = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "material_grade": "FC200",
                                              "route_id": records["route"].pk, "batch_qty": 0}).json()
    assert body["ok"] is False and body["missing"] == ["batch quantity of at least 1"]


@pytest.mark.parametrize("data, words", [
    ({"material_grade": "FC200", "route_id": 1}, "batch_qty is needed"),
    ({"material_grade": "FC200", "route_id": 1, "batch_qty": 2.5}, "whole number"),
    ({"material_grade": "FC200", "route_id": 1, "batch_qty": "ten"}, "whole number"),
    ({"material_grade": "FC200", "route_id": 1, "batch_qty": True}, "whole number"),
    ({"material_grade": "FC200", "route_id": 999999, "batch_qty": 5}, "No such route"),
    ({"part_id": 999999, "material_grade": "FC200", "batch_qty": 5}, "No such part"),
    ({"part_id": "x", "batch_qty": 5}, "part_id"),
    ({"geometry": {"volume_mm3": -5}, "batch_qty": 5}, "volume_mm3"),
    ({"geometry": {"volume_mm3": "big"}, "batch_qty": 5}, "volume_mm3"),
    ({"geometry": [1, 2], "batch_qty": 5}, "geometry"),
    ({"material_grade": 7, "batch_qty": 5}, "material_grade"),
])
def test_bad_input_is_a_json_400(client, user, records, data, words):
    client.force_login(user)
    if data.get("route_id") == 1:   # 09-Dec: the test route's real id (MySQL does not restart ids at 1 like SQLite)
        data = {**data, "route_id": records["route"].pk}
    r = post(client, "api_cost_estimate", data)
    assert r.status_code == 400 and words in r.json()["detail"]


def test_a_body_that_is_not_json_is_a_400(client, user, records):
    client.force_login(user)
    r = client.post(reverse("api_cost_estimate"), data="nope", content_type="application/json")
    assert r.status_code == 400 and r.json()["detail"]


def test_history_is_the_users_own_newest_first(client, user, other, records):
    client.force_login(user)
    for batch in (20, 100):
        post(client, "api_cost_estimate", {"part_id": records["part"].pk, "batch_qty": batch})
    CostEstimate.objects.create(user=other, product_code="RM0001", batch_qty=5, total_per_part=1, batch_total=5)
    rows = client.get(reverse("api_cost_history")).json()["estimates"]
    assert [row["batch_qty"] for row in rows] == [100, 20]
    assert set(rows[0]) == {"id", "created_at", "product_code", "material_grade", "batch_qty", "total_per_part",
                            "batch_total"}
    assert rows[0]["material_grade"] == "FC200" and rows[0]["total_per_part"] == 202.0


# ---------- the STEP reader ----------

def upload(client, name="part.step", data=STEP_TEXT, **extra):
    return client.post(reverse("api_cost_step"), {"file": SimpleUploadedFile(name, data), **extra})


def test_the_step_reader_down_is_a_503_with_a_clear_message(client, user, db):
    client.force_login(user)
    r = upload(client)
    assert r.status_code == 503
    assert r.json()["detail"] == "The STEP reader is not running - enter the geometry by hand."


@pytest.mark.parametrize("name, data, words", [
    ("part.dwg", STEP_TEXT, "Only a STEP file"),
    ("part.step", b"hello, not a step file", "not a STEP file"),
    ("part.stp", b"", "not a STEP file"),
])
def test_a_wrong_file_is_a_400_before_the_reader(client, user, db, name, data, words):
    client.force_login(user)
    r = upload(client, name, data)
    assert r.status_code == 400 and words in r.json()["detail"]


def test_a_file_over_the_limit_is_a_400(client, user, db, monkeypatch):
    monkeypatch.setattr(cost, "STEP_MAX_BYTES", 50)
    client.force_login(user)
    r = upload(client)
    assert r.status_code == 400 and "20 MB" in r.json()["detail"]


def test_no_file_is_a_400(client, user, db):
    client.force_login(user)
    assert client.post(reverse("api_cost_step"), {}).status_code == 400


def test_the_step_reader_gives_the_geometry(client, user, records, monkeypatch):
    sent = {}

    def fake_post(url, content, timeout, headers):
        sent.update(url=url, content=content, headers=headers)
        return httpx.Response(200, json={**GEOMETRY, "volume_mm3": 150000.0})
    monkeypatch.setattr(cost.httpx, "post", fake_post)
    monkeypatch.setenv("CAD_SERVICE_URL", "http://reader.test:9000/")
    client.force_login(user)
    r = upload(client, "RM0001.STP", product_code="RM0001")
    assert r.status_code == 200
    body = r.json()
    assert sent["url"] == "http://reader.test:9000/geometry" and sent["content"] == STEP_TEXT
    assert sent["headers"]["X-File-Name"] == "RM0001.STP"
    assert body["geometry"]["volume_mm3"] == 150000.0 and body["geometry"]["length_mm"] == 100.0
    assert set(body["geometry"]) == set(cost.GEOMETRY_KEYS)
    assert any("differs by 50%" in line for line in body["warnings"])     # vs the recorded 100,000 mm3


@pytest.mark.parametrize("name, matched", [("RM0001_revA.step", "RM0001"), ("rm0001.stp", "RM0001"),
                                           ("RM9999_revA.step", None), ("bracket_new.step", None),
                                           ("RM00012.step", None)])
def test_a_file_named_after_a_catalog_part_is_matched(client, user, records, monkeypatch, name, matched):
    """16-Dec: RM0001_revA.step -> matched_product_code RM0001 (its material / route are pre-selected on the page);
    an unknown or new design's file stays without an SAP item."""
    monkeypatch.setattr(cost.httpx, "post", lambda *a, **k: httpx.Response(200, json=GEOMETRY))
    client.force_login(user)
    body = upload(client, name).json()
    assert body["matched_product_code"] == matched
    assert any(line.startswith("Matched to RM0001") for line in body["warnings"]) == bool(matched)


def test_a_chosen_sap_item_wins_over_the_file_name(client, user, records, monkeypatch):
    monkeypatch.setattr(cost.httpx, "post", lambda *a, **k: httpx.Response(200, json=GEOMETRY))
    client.force_login(user)
    body = upload(client, "RM0009_revA.step", product_code="RM0001").json()
    assert body["matched_product_code"] is None


def test_the_readers_own_400_is_passed_on(client, user, db, monkeypatch):
    monkeypatch.setattr(cost.httpx, "post", lambda *a, **k: httpx.Response(400, json={"detail": "no solid"}))
    client.force_login(user)
    r = upload(client)
    assert r.status_code == 400 and r.json()["detail"] == "no solid"


def test_options_say_when_the_reader_is_up(client, user, db, monkeypatch):
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: httpx.Response(200, json={"ok": True}))
    client.force_login(user)
    assert client.get(reverse("api_cost_options")).json()["step_reader"] is True


def test_the_default_reader_address_is_the_compose_service(monkeypatch):
    monkeypatch.delenv("CAD_SERVICE_URL", raising=False)
    assert cost.service_url() == "http://mi-cad:8000"


# ---------- 10-Dec: the product link of each part ----------

def _parts_by_code(client):
    response = client.get(reverse("api_cost_parts"))
    assert response.status_code == 200
    return {p["product_code"]: p for p in response.json()["parts"]}


@pytest.fixture
def three_parts(records):
    for code in ("RM0002", "RM0003"):
        CadPart.objects.create(product_code=code, description=f"Part {code}", drawing_no=f"SIM-{code}", revision="A",
                               material_grade="FC200", route=records["route"])
    return records


def test_a_part_shows_its_item_master_and_the_products_that_use_it(client, user, three_parts):
    client.force_login(user)
    part = _parts_by_code(client)["RM0001"]
    assert part["item_master"] == {"description": "Rotor FC200 type 1", "item_group": "Raw material",
                                   "category": None, "hsn_code": "84139190"}
    used = part["used_in"]
    assert used["status"] == "linked" and used["simulated"] is True and used["source"] == "Manufacturing BOM"
    assert used["text"] == cost_links.LINKED_NOTE
    assert [p["product_code"] for p in used["products"]] == ["FG00001", "FG00002"]     # by category, then code
    first, second = used["products"]
    assert first == {"product_code": "FG00001", "description": "Coolant pump CP-1 0.4kW", "family": "Coolant pump",
                     "category": "Coolant pumps", "qty_per_unit": 1.04, "uom": "EA",
                     "path": ["SA-1", "MC-RT-RM0001"], "from_date": None}
    assert second["qty_per_unit"] == 2.08 and second["category"] == "Hydraulic motors"   # 2 x 1.04 (4 % scrap)


def test_a_part_in_no_bom_says_not_in_the_bom(client, user, three_parts):
    client.force_login(user)
    used = _parts_by_code(client)["RM0002"]["used_in"]
    assert used["status"] == "not_in_bom" and used["products"] == [] and used["text"].startswith("Not in the BOM")


def test_a_product_that_uses_the_part_from_a_later_revision_says_from_when(client, user, three_parts):
    client.force_login(user)
    products = _parts_by_code(client)["RM0003"]["used_in"]["products"]
    assert [(p["product_code"], p["from_date"], p["path"]) for p in products] == [("FG00003", "2027-01-01", [])]


def test_all_parts_are_linked_with_three_reads_and_kept(client, user, three_parts, fake_gold):
    client.force_login(user)
    _parts_by_code(client)
    assert len(fake_gold.calls) == 3                    # item master + BOM + products, for ALL parts
    _parts_by_code(client)
    assert len(fake_gold.calls) == 3                    # the second page load reads nothing


def test_without_the_sim_tables_the_page_still_works(client, user, three_parts, fake_gold):
    fake_gold.fail = "bom"
    client.force_login(user)
    part = _parts_by_code(client)["RM0001"]
    assert part["item_master"]["description"] == "Rotor FC200 type 1"      # the item master is still read
    assert part["used_in"]["status"] == "unavailable" and part["used_in"]["products"] == []
    assert "not available" in part["used_in"]["text"]


def test_mysql_down_is_no_500_and_says_the_link_is_not_available(client, user, three_parts, fake_gold):
    fake_gold.fail = "all"
    client.force_login(user)
    parts = _parts_by_code(client)
    assert set(parts) == {"RM0001", "RM0002", "RM0003"}
    for part in parts.values():
        assert part["item_master"] is None and part["item_master_read"] is False
        assert part["used_in"]["status"] == "unavailable" and part["used_in"]["simulated"] is True
    assert parts["RM0001"]["missing"]                   # the costing part of the reply is unchanged


def test_the_estimate_is_unchanged_by_the_link(client, user, records, fake_gold):
    client.force_login(user)
    response = post(client, "api_cost_estimate", {"part_id": records["part"].pk, "batch_qty": 20})
    assert response.status_code == 200 and response.json()["total_per_part"] == 226.0
    assert fake_gold.calls == []                        # an estimate never reads ss_gold
