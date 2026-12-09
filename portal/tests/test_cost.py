"""09-Dec: the Cost Estimator - the costing rule (the plan's worked example exactly), missing inputs, and the API
(/api/cost/...): shapes, 400s, own history, the STEP reader (mi-cad) mocked - never a real HTTP call.
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost.py -q -p no:cacheprovider
"""
import datetime
import json

import httpx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from portal import cost
from portal.models import CadPart, CostEstimate, CostOperation, CostRoute, MaterialRate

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
    assert body["materials"] == [{"grade": "FC200", "density_g_cm3": 7.2, "inr_per_kg": 120,
                                  "rate_date": "2026-12-01", "source": "test", "simulated": True,
                                  "description": "Grey cast iron"}]
    route = body["routes"][0]
    assert route["route_id"] == records["route"].pk and route["name"] == "Test route" and route["simulated"] is True
    assert route["operations"] == [WORKED_OP]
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
                                          "cost_per_part"}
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
    assert body["missing"] == ["material rate for TI64 (no approved or simulated INR/kg)"]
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
