"""09-Dec: the Cost Estimator's demo records (seed_cost_demo, idempotent) and the machining-cost model (train_cost_model:
whole designs held out, a CostModelRun, the model's prediction next to the rule). No MySQL: --no-item-check / a fake.
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_model.py -q -p no:cacheprovider
"""
import io
import json
import re

import httpx
import pytest
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.urls import reverse

from portal import cost, cost_api, cost_demo, cost_jobs, cost_links, cost_model, cost_prices
from portal.management.commands import seed_cost_demo
from portal.models import CadPart, CostModelRun, CostOperation, CostRoute, MaterialRate, PriceListEntry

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


def test_the_catalog_has_every_shape_with_sensible_sizes():
    records = {r["product_code"]: r for r in cost_demo.part_records()}
    assert len(records) == 13 and {r["kind"] for r in records.values()} == set(cost_demo.SHAPES)
    for r in records.values():
        assert 0 < r["volume_mm3"] < r["length_mm"] * r["width_mm"] * r["height_mm"]
        assert r["stock_weight_kg"] > r["finished_weight_kg"] > 0


def test_seed_fills_simulated_records_and_is_idempotent():
    first = seed()
    second = seed()
    assert "(13 STEP files stored)" in first and "(0 STEP files stored)" in second     # stored once
    assert all(part.step_file and part.step_file.storage.exists(part.step_file.name) for part in CadPart.objects.all())
    # 23-Dec: one market price per grade and stock form, with its source and the day it was read
    assert sorted((r.grade, r.form, r.inr_per_kg) for r in MaterialRate.objects.all()) == [
        ("ADC12", "casting", 350), ("EN8", "bar", 69), ("FC200", "casting", 80), ("SPCC", "plate", 65),
        ("SUS304", "bar", 202), ("SUS304", "casting", 380), ("SUS304", "plate", 215)]
    assert all(r.source.startswith("Market price: ") and r.rate_date.isoformat() == cost_prices.read_on()
               for r in MaterialRate.objects.all())
    assert CostRoute.objects.count() == len(cost_demo.ROUTES) == 3
    assert CostOperation.objects.count() == 9
    assert CadPart.objects.count() == len(cost_demo.PARTS) == 13
    assert all(row.simulated for model in (MaterialRate, CostRoute, CadPart) for row in model.objects.all())
    assert not CadPart.objects.filter(engineering_confirmed=True).exists()
    fc200 = MaterialRate.objects.get(grade="FC200")
    assert fc200.density_g_cm3 == 7.2
    shaft = CadPart.objects.get(product_code="RM0002")
    assert shaft.route.name.startswith("Shaft") and shaft.material_grade == "FC200"
    assert shaft.stock_weight_kg > shaft.finished_weight_kg > 0


def test_seed_puts_the_new_catalog_file_in_place_of_an_old_one_but_never_touches_a_real_part():
    seed()
    old, real = CadPart.objects.get(product_code="RM0002"), CadPart.objects.get(product_code="RM0003")
    for part in (old, real):
        part.step_file.delete(save=False)
        part.step_file.save("old.step", ContentFile(b"ISO-10303-21; an older drawing"), save=True)
    CadPart.objects.filter(pk=real.pk).update(simulated=False)
    storage, old_name, real_name = old.step_file.storage, old.step_file.name, real.step_file.name
    assert "(1 STEP files stored)" in seed()
    old.refresh_from_db()
    real.refresh_from_db()
    assert not storage.exists(old_name) and b"an older drawing" not in old.step_file.read()
    assert real.step_file.name == real_name and b"an older drawing" in real.step_file.read()


def test_seed_never_overwrites_a_real_row():
    seed()
    MaterialRate.objects.filter(grade="SUS304").update(simulated=False, inr_per_kg=333)
    seed()
    assert set(MaterialRate.objects.filter(grade="SUS304").values_list("inr_per_kg", flat=True)) == {333}


def test_an_empty_price_list_stops_the_seed():
    PriceListEntry.objects.all().delete()
    with pytest.raises(CommandError, match="price list is empty"):
        seed()
    assert not MaterialRate.objects.exists() and not CadPart.objects.exists()


def test_seed_skips_codes_not_in_the_item_master(monkeypatch):
    monkeypatch.setattr(seed_cost_demo, "item_descriptions", lambda codes: {"RM0001": "Rotor FC200 type 1"})
    call_command("seed_cost_demo", stdout=io.StringIO(), stderr=io.StringIO())
    assert list(CadPart.objects.values_list("product_code", flat=True)) == ["RM0001"]


SMALL_VARIANTS = 6      # per shape kind: 13 catalog designs + 5 x 6 variants = 43 designs (the real run uses 90)


def test_the_cases_have_only_step_known_inputs_and_simulated_job_labels():
    seed()
    cases = cost_model.build_cases(SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    # (13 catalog + 30 variant designs) x 5 materials x 3 batch sizes - each design on its own family's route
    assert len(cases) == 43 * 5 * 3 and cases["design"].nunique() == 43
    inputs = set(cases.columns) - {"machining_per_part", "design", "catalog"}
    assert inputs == set(cost.GEOMETRY_FEATURES) | {"material", "route_category", "batch_qty"}
    assert not {c for c in cases.columns if "min" in c or "rate" in c}      # no route minutes, no hourly rates
    # the derived ratios
    row = cases.iloc[0]
    box = row["length_mm"] * row["width_mm"] * row["height_mm"]
    assert row["bbox_volume_mm3"] == pytest.approx(box)
    assert row["compactness"] == pytest.approx(row["volume_mm3"] / box)
    assert row["surface_to_volume"] == pytest.approx(row["surface_area_mm2"] / row["volume_mm3"])
    sides = (row["length_mm"], row["width_mm"], row["height_mm"])
    assert row["aspect_ratio"] == pytest.approx(max(sides) / min(sides))
    # the label depends on the geometry: two shafts of different sizes, same material and batch, cost differently
    shafts = cases[(cases["route_category"] == "Shaft") & (cases["material"] == "FC200") & (cases["batch_qty"] == 10)]
    assert shafts["machining_per_part"].nunique() == len(shafts) and len(shafts) > 2
    big, small = shafts.sort_values("volume_mm3").iloc[-1], shafts.sort_values("volume_mm3").iloc[0]
    assert big["machining_per_part"] > small["machining_per_part"]
    # the same design costs more in stainless steel than in aluminium, and less per part in a bigger batch
    one = cases[cases["design"] == "RM0002"]
    at = lambda grade, batch: one[(one["material"] == grade) & (one["batch_qty"] == batch)]["machining_per_part"].iloc[0]
    assert at("SUS304", 10) > at("FC200", 10) > at("ADC12", 10)
    assert at("FC200", 1) > at("FC200", 10) > at("FC200", 100)


def test_the_job_records_are_the_same_every_time():
    seed()
    first = cost_model.build_cases(SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    again = cost_model.build_cases(SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    assert first.equals(again)


def test_a_catalog_part_takes_about_the_standard_route_time():
    designs = cost_jobs.designs(variants_per_kind=SMALL_VARIANTS)
    refs = cost_jobs.references(designs)
    operations = [{"operation": o, "setup_min_per_batch": s, "run_min_per_part": r, "hourly_rate_inr": h}
                  for _, o, _, s, r, h in cost_demo.ROUTES["shaft"][2]]
    rng = __import__("numpy").random.default_rng(0)
    ratios = []
    for design in (d for d in designs if d["catalog"] and d["family"] == "Shaft"):
        minutes = cost_jobs.job_minutes(design, operations, "FC200", refs, rng)
        ratios += [run / op["run_min_per_part"] for op, (_, run) in zip(operations, minutes)]
    assert 0.6 < sum(ratios) / len(ratios) < 1.4


def test_training_holds_out_whole_designs_and_saves_the_model(client, user):
    seed()
    run = cost_model.train(keep_back="RM0011", folds=4, batch_sizes=SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    assert run is not None and CostModelRun.objects.get() == run
    assert run.designs == 42 and run.cases == 42 * 5 * 3 and run.test_designs == 11
    assert run.mae_inr_per_part is not None and run.mae_inr_per_part >= 0
    assert run.metrics["schema"] == cost.MODEL_SCHEMA and run.metrics["simulated_labels"] is True
    assert run.metrics["kept_back_design"] == "RM0011" and "machining job records" in run.note.lower()
    assert run.metrics["baseline_mae_inr_per_part"] > 0
    assert not {f for f in run.metrics["features"] if "min" in f or "rate" in f}
    assert cost.model_path().exists()

    client.force_login(user)
    options = client.get(reverse("api_cost_options")).json()
    model = options["model"]
    assert model["cases"] == run.cases and model["test_designs"] == 11 and model["designs"] == 42
    assert model["label"] == "STEP-Based ML Estimate" and model["retrain_needed"] is False
    assert model["mae_inr_per_part"] == run.mae_inr_per_part and model["simulated_labels"] is True
    part = CadPart.objects.get(product_code="RM0011")
    body = client.post(reverse("api_cost_estimate"), data=json.dumps({"part_id": part.pk, "batch_qty": 20}),
                       content_type="application/json").json()
    assert body["ok"] and body["model"]["machining_per_part"] > 0
    assert body["model"]["label"] == "STEP-Based ML Estimate" and body["model"]["note"] == cost.ML_NOTE
    assert body["model"]["mae_inr_per_part"] == run.mae_inr_per_part

    # a brand-new design (typed geometry, no SAP item): the model needs only the geometry + the user's choices
    route = CostRoute.objects.get(part_family="Casing")
    new = client.post(reverse("api_cost_estimate"), data=json.dumps({
        "geometry": {"volume_mm3": 2_000_000, "surface_area_mm2": 330_000, "length_mm": 240, "width_mm": 200,
                     "height_mm": 160}, "material_grade": "FC200", "route_id": route.pk, "batch_qty": 10}),
        content_type="application/json").json()
    assert new["ok"] and new["model"]["machining_per_part"] > 0 and new["inputs"]["part_id"] is None

    # missing geometry: the rule still estimates from a weight, the model says what it needs
    typed = client.post(reverse("api_cost_estimate"), data=json.dumps({
        "geometry": {"stock_weight_kg": 2.5}, "material_grade": "FC200", "route_id": route.pk, "batch_qty": 10}),
        content_type="application/json").json()
    assert typed["ok"] and typed["model"]["machining_per_part"] is None and "full geometry" in typed["model"]["note"]


def test_an_older_model_file_asks_for_a_retrain(client, user):
    seed()
    run = cost_model.train(keep_back="", folds=3, batch_sizes=SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    bundle = __import__("joblib").load(cost.model_path())
    bundle.pop("schema")
    __import__("joblib").dump(bundle, cost.model_path())
    cost._model_cache.clear()
    run.metrics = {k: v for k, v in run.metrics.items() if k != "schema"}
    run.save()
    client.force_login(user)
    assert client.get(reverse("api_cost_options")).json()["model"]["retrain_needed"] is True
    part = CadPart.objects.get(product_code="RM0002")
    body = client.post(reverse("api_cost_estimate"), data=json.dumps({"part_id": part.pk, "batch_qty": 20}),
                       content_type="application/json").json()
    assert body["ok"] and body["model"]["machining_per_part"] is None and body["model"]["note"] == cost.RETRAIN_NOTE


def test_too_few_designs_is_no_model():
    assert cost_model.train() is None
    assert not CostModelRun.objects.exists()


DEMO_WORDS = re.compile(r"\b(?:demo|simulated|simulation|synthetic)\b", re.I)


def _texts(value):
    """Every string of a reply (the kind flags are booleans, so they are not texts)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def test_the_cost_replies_show_no_demo_words(client, user, monkeypatch):
    """18-Dec owner rule: the seeded records keep their simulated marking, the texts the page shows say no demo /
    simulated / synthetic (the rate / route sources, the model note, the assumptions, the missing inputs)."""
    seed()
    run = cost_model.train(keep_back="", folds=3, batch_sizes=SMALL_BATCHES, variants_per_kind=SMALL_VARIANTS)
    run.note = "Trained on simulated job records. " + run.note      # an older stored note still says it
    run.save()
    assert "Simulated" in CostRoute.objects.first().source           # the data keeps its marking
    monkeypatch.setattr(cost_links, "links", lambda codes: {})      # no MySQL: every part says "no product link"
    client.force_login(user)
    options = client.get(reverse("api_cost_options")).json()
    parts = client.get(reverse("api_cost_parts")).json()
    part = CadPart.objects.get(product_code="RM0002")
    estimate = client.post(reverse("api_cost_estimate"), data=json.dumps({"part_id": part.pk, "batch_qty": 20}),
                           content_type="application/json").json()
    missing = client.post(reverse("api_cost_estimate"), data=json.dumps({
        "part_id": part.pk, "material_grade": "TI64", "batch_qty": 20}), content_type="application/json").json()
    assert options["materials"][0]["source"].startswith("Market price")
    # 28-Dec owner rule: an estimate says where a price was found, never what kind of price it is
    rate_line = next(line for line in estimate["assumptions"] if line.startswith("Material rate"))
    assert "(" in rate_line and not re.search(r"market price|price list|confirmed", " ".join(estimate["assumptions"]), re.I)
    for source, words in (("Price list, confirmed by the company", "set by the company"), ("Price list, set by the company", "set by the company"),
                          ("Market price: Shop and 2 more", "Shop and 2 more"), ("Quote 12", "Quote 12")):
        assert cost_api._rate_source(MaterialRate(source=source)) == words
    assert estimate["ok"] and estimate["simulated"] is True and options["model"]["simulated_labels"] is True
    for reply in (options, parts, estimate, missing):
        shown = [text for text in _texts(reply) if DEMO_WORDS.search(text)]
        assert shown == []
