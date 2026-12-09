"""09-Dec: the Cost Estimator's demo records (seed_cost_demo, idempotent) and the machining-cost model (train_cost_model:
whole designs held out, a CostModelRun, the model's prediction next to the rule). No MySQL: --no-item-check / a fake.
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_model.py -q -p no:cacheprovider
"""
import io
import json

import httpx
import pytest
from django.core.management import call_command
from django.urls import reverse

from portal import cost, cost_demo, cost_model
from portal.management.commands import seed_cost_demo
from portal.models import CadPart, CostModelRun, CostOperation, CostRoute, MaterialRate

pytestmark = pytest.mark.django_db

SMALL_BATCHES = (1, 10, 100)


@pytest.fixture(autouse=True)
def data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("none")))
    cost._model_cache.clear()


def seed():
    out = io.StringIO()
    call_command("seed_cost_demo", "--no-item-check", stdout=out)
    return out.getvalue()


def test_every_demo_part_has_its_step_sample():
    for record in cost_demo.part_records():
        sample = seed_cost_demo.SAMPLES / cost_demo.step_file_name(record["product_code"])
        assert sample.read_bytes().startswith(b"ISO-10303-21;"), sample.name


def test_the_demo_geometry_is_exact():
    # a rotor of 160 mm with a 30 mm bore, 30 mm thick: pi/4 (160^2 - 30^2) x 30
    rotor = cost_demo.geometry("rotor", {"d": 160, "t": 30, "bore": 30})
    assert rotor["volume_mm3"] == pytest.approx(581980.04, abs=0.01)
    casing = cost_demo.geometry("casing", {"l": 220, "w": 180, "h": 150, "wall": 12})
    assert casing["volume_mm3"] == 220 * 180 * 150 - 196 * 156 * 138
    assert (casing["length_mm"], casing["width_mm"], casing["height_mm"]) == (220, 180, 150)


def test_seed_fills_simulated_records_and_is_idempotent():
    first = seed()
    second = seed()
    assert "(13 STEP files stored)" in first and "(0 STEP files stored)" in second     # stored once
    assert all(part.step_file and part.step_file.storage.exists(part.step_file.name) for part in CadPart.objects.all())
    assert MaterialRate.objects.count() == len(cost_demo.MATERIALS)
    assert CostRoute.objects.count() == len(cost_demo.ROUTES) == 3
    assert CostOperation.objects.count() == 9
    assert CadPart.objects.count() == len(cost_demo.PARTS) == 13
    assert all(row.simulated for model in (MaterialRate, CostRoute, CadPart) for row in model.objects.all())
    assert not CadPart.objects.filter(engineering_confirmed=True).exists()
    fc200 = MaterialRate.objects.get(grade="FC200")
    assert fc200.density_g_cm3 == 7.2 and "Simulated" in fc200.source
    shaft = CadPart.objects.get(product_code="RM0002")
    assert shaft.route.name.startswith("Shaft") and shaft.material_grade == "FC200"
    assert shaft.stock_weight_kg > shaft.finished_weight_kg > 0


def test_seed_never_overwrites_a_real_row():
    seed()
    MaterialRate.objects.filter(grade="SUS304").update(simulated=False, inr_per_kg=333)
    seed()
    assert MaterialRate.objects.get(grade="SUS304").inr_per_kg == 333


def test_seed_skips_codes_not_in_the_item_master(monkeypatch):
    monkeypatch.setattr(seed_cost_demo, "item_descriptions", lambda codes: {"RM0001": "Rotor FC200 type 1"})
    call_command("seed_cost_demo", stdout=io.StringIO(), stderr=io.StringIO())
    assert list(CadPart.objects.values_list("product_code", flat=True)) == ["RM0001"]


def test_the_cases_are_labelled_by_the_rule():
    seed()
    cases = cost_model.build_cases(SMALL_BATCHES)
    # 13 parts x 4 materials x 3 routes x 3 batch sizes
    assert len(cases) == 13 * 4 * 3 * 3
    row = cases[(cases["batch_qty"] == 10) & (cases["route_setup_min"] == 90)].iloc[0]   # the shaft route
    operations = [{"setup_min_per_batch": s, "run_min_per_part": r, "hourly_rate_inr": h}
                  for _, _, _, s, r, h in cost_demo.ROUTES["shaft"][2]]
    assert row["machining_per_part"] == pytest.approx(cost.machining_per_part(operations, 10))


def test_training_holds_out_whole_designs_and_saves_the_model(client, user):
    seed()
    run = cost_model.train(keep_back="RM0011", folds=4, batch_sizes=SMALL_BATCHES)
    assert run is not None and CostModelRun.objects.get() == run
    assert run.designs == 12 and run.cases == 12 * 4 * 3 * 3 and run.test_designs == 3
    assert run.mae_inr_per_part is not None and run.mae_inr_per_part >= 0
    assert run.metrics["kept_back_design"] == "RM0011" and "costing rule" in run.note
    assert cost.model_path().exists()

    client.force_login(user)
    options = client.get(reverse("api_cost_options")).json()
    assert options["model"]["cases"] == run.cases and options["model"]["test_designs"] == 3
    part = CadPart.objects.get(product_code="RM0011")
    body = client.post(reverse("api_cost_estimate"), data=json.dumps({"part_id": part.pk, "batch_qty": 20}),
                       content_type="application/json").json()
    assert body["ok"] and body["model"]["machining_per_part"] > 0
    assert body["model"]["mae_inr_per_part"] == run.mae_inr_per_part
    # the model was trained to reproduce the rule: close to it, never instead of it
    assert body["model"]["machining_per_part"] == pytest.approx(body["machining_per_part"], rel=0.25)


def test_too_few_designs_is_no_model():
    assert cost_model.train() is None
    assert not CostModelRun.objects.exists()
