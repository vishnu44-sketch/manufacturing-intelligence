"""23-Dec: a whole pump on the Cost Estimator (cost_pump.py, /api/cost/pumps): reading and keeping it per person, items
from the names, make / buy, the batch of a part = pumps x quantity, the total against a hand-worked pump, the list of what
is missing, limits and clear messages; and the pure helpers of cad/service.py's POST /assembly.
The STEP reader and the warehouse are fakes. Run with:
  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_pump.py -q -p no:cacheprovider
"""
import datetime
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from portal import cost, cost_api, cost_links, cost_operations, cost_prices, cost_pump
from portal.models import CadPart, CostEstimate, CostOperation, CostPump, CostPumpPart, CostRoute, MaterialRate
from portal.rag import warehouse

STEP_TEXT = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
SVG = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0,0 L10,10"/></svg>'
MESH = {"vertices": [0, 0, 0, 10, 0, 0, 10, 10, 0], "indices": [0, 1, 2]}
FACES = {"total": 6, "planar": 6, "cylindrical": 0, "other": 0}
AT = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
ITEMS = [("PP-BRG-L", "Ball bearing 6206 (synthetic item)", "Buy", "EA", 420), ("PP-FKH-L", "Fastener kit", "Buy", "SET", 120)]


def body_of(name, quantity, volume, file="pump.step"):
    return {"name": name, "file": file, "quantity": quantity, "faces": FACES, "mesh": {**MESH, "faces": None},
            "geometry": {"volume_mm3": volume, "surface_area_mm2": 9000.0, "length_mm": 100.0, "width_mm": 50.0,
                         "height_mm": 20.0}, "features": None, "views": [{"key": "front", "svg": SVG}, {"key": "iso", "svg": SVG}]}


def reader_reply(*parts, source="assembly"):
    return {"source": source, "bodies": sum(p["quantity"] for p in parts), "size": [548.0, 240.0, 254.0],
            "volume_mm3": sum(p["quantity"] * p["geometry"]["volume_mm3"] for p in parts), "parts": list(parts),
            "meshes": [MESH] * len(parts), "warnings": [], "views": [{"key": "front", "svg": SVG}],
            "placements": [{"part": i, "mesh": i, "matrix": AT} for i, p in enumerate(parts) for _ in range(p["quantity"])]}


PUMP = reader_reply(body_of("RM0002 Drive shaft", 1, 200_000.0), body_of("Cover", 2, 100_000.0),
                    body_of("PP-BRG-L Ball bearing", 2, 30_000.0), body_of("PP-FKH-L Cover screw", 4, 5_000.0))


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})

    def no_network(*args, **kwargs):
        raise httpx.ConnectError("no mi-cad in tests")
    monkeypatch.setattr(cost.httpx, "get", no_network)
    monkeypatch.setattr(cost.httpx, "post", no_network)

    def select(sql, params=(), max_rows=500):
        if sql != cost_pump.ITEMS_SQL:
            raise warehouse.WarehouseUnavailable("not in this test")
        return {"columns": ["item_code", "description", "make_or_buy", "uom", "std_cost_inr"], "rows": ITEMS}
    monkeypatch.setattr(warehouse, "run_select_params", select)
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()
    yield tmp_path
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()


@pytest.fixture
def records(db):
    """FC200 at 100 INR/kg, 7 g/cm3; one route: 60 min set-up, 6 min a part, 600 INR an hour; the shaft: 2 kg stock."""
    MaterialRate.objects.create(grade="FC200", density_g_cm3=7, inr_per_kg=100, rate_date=datetime.date(2026, 1, 1), source="t")
    route = CostRoute.objects.create(name="Turning", part_family="Shaft", source="t")
    CostOperation.objects.create(route=route, seq=10, operation="Turning", setup_min_per_batch=60,
                                 run_min_per_part=6, hourly_rate_inr=600)
    CadPart.objects.create(product_code="RM0002", description="Shaft FC200 type 2", revision="A", material_grade="FC200",
                           route=route, volume_mm3=200_000, stock_weight_kg=2)
    return route


@pytest.fixture
def reader(monkeypatch):
    sent = {"reply": httpx.Response(200, json=PUMP), "calls": []}

    def post(url, content, timeout, headers):
        sent["calls"].append((url, content, headers))
        return sent["reply"]
    monkeypatch.setattr(cost.httpx, "post", post)
    return sent


@pytest.fixture
def me(client, user, records, reader):
    client.force_login(user)
    return client


def send(client, url, data):
    return client.post(url, data=json.dumps(data), content_type="application/json")


def make(client, *names):
    response = client.post(reverse("api_cost_pumps"),
                           {"files": [SimpleUploadedFile(name, STEP_TEXT) for name in names or ("pump.step",)]})
    assert response.status_code == 201, response.content
    return response.json()["pump"]["id"]


def part_url(pk, seq):
    return reverse("api_cost_pump_part", args=[pk, seq])


# ---------- the cost, against a pump worked out by hand ----------

def test_the_total_is_the_sum_of_the_parts_worked_out_by_hand(me, records):
    pk = make(me)
    pump = me.get(reverse("api_cost_pump", args=[pk])).json()
    assert [(p["name"], p["quantity"], p["make_or_buy"]) for p in pump["parts"]] == [
        ("Drive shaft", 1, "make"), ("Cover", 2, ""), ("Ball bearing", 2, "buy"), ("Cover screw", 4, "buy")]
    assert pump["parts"][0]["item"] == {"code": "RM0002", "name": "Shaft FC200 type 2"}
    assert pump["parts"][2]["item"] == {"code": "PP-BRG-L", "name": "Ball bearing 6206"} and pump["bodies"] == 9
    # nothing is guessed: only the shaft (its own item, material and route) and the bearing (its recorded price) have one
    assert pump["totals"]["complete"] is False and pump["totals"]["costed"] == 2
    assert [(m["name"], m["needs"]) for m in pump["totals"]["missing"]] == [
        ("Cover", ["Make or Buy"]), ("Cover screw", ["unit price"])]

    assert send(me, reverse("api_cost_pump", args=[pk]), {"batch_qty": 10}).status_code == 200
    half = send(me, part_url(pk, 2), {"make_or_buy": "make"}).json()
    assert half["part"]["unit_cost"] is None and len(half["part"]["needs"]) >= 2 and half["estimate"]["ok"] is False
    cover = send(me, part_url(pk, 2), {"material_grade": "FC200", "route_id": records.pk}).json()
    send(me, part_url(pk, 3), {"unit_price": 420})
    pump = send(me, part_url(pk, 4), {"unit_price": 12.35}).json()["pump"]
    rows = pump["parts"]
    # shaft: 2 kg x 100 = 200; (60/10 + 6) min at 600 an hour = 120 -> 320
    assert (rows[0]["batch"], rows[0]["unit_cost"], rows[0]["line_cost"]) == (10, 320.0, 320.0)
    # cover: 0.7 kg x 100 = 70; two in a pump, so 20 are made: (60/20 + 6) min = 90 -> 160 each
    assert (rows[1]["batch"], rows[1]["unit_cost"], rows[1]["line_cost"]) == (20, 160.0, 320.0)
    assert cover["estimate"]["material"]["cost_per_part"] == 70 and cover["estimate"]["batch_qty"] == 20
    # bearings 2 x 420 = 840, screws 4 x 12.35 = 49.40
    totals = pump["totals"]
    assert (totals["material"], totals["machining"], totals["bought"]) == (340.0, 300.0, 889.4)
    assert totals["per_pump"] == 1529.4 and totals["batch_total"] == 15294.0
    assert totals["complete"] is True and totals["missing"] == []
    # weight: shaft 1.4 kg + 2 covers of 0.7 kg; the bought parts' weights are not known
    assert totals["weight_kg"] == 2.8 and totals["weight_known"] == 2


def older(client, pk, **fields):
    """The pump after its bearing was changed in the database, as a pump of before the market prices has it."""
    CostPump.objects.get(pk=pk).parts.filter(seq=3).update(**fields)
    return client.get(reverse("api_cost_pump", args=[pk])).json()


def test_the_order_of_use_is_typed_then_market_then_recorded(me, monkeypatch):
    pk = make(me)
    row = me.get(reverse("api_cost_pump", args=[pk])).json()["parts"][2]
    assert (row["unit_price"], row["price"]["kind"], row["own_price"], row["recorded_price"]) == (421, "market", False, 420)
    assert row["price"]["name"] == "Deep-groove ball bearing 6206" and row["price"]["sources"][0]["url"].startswith("https://")
    row = send(me, part_url(pk, 3), {"unit_price": 420}).json()["part"]       # typed, also when it is the recorded one
    assert (row["unit_cost"], row["price"]["label"], row["auto_price"]["inr"]) == (420, "Your price", 421) and row["own_price"]
    row = send(me, part_url(pk, 3), {"unit_price": None}).json()["part"]      # a reset
    assert (row["unit_cost"], row["price"]["kind"], row["own_price"]) == (421, "market", False)
    monkeypatch.setattr(cost_prices, "bought", lambda *args, **kwargs: None)
    row = me.get(part_url(pk, 3)).json()["part"]
    assert (row["unit_cost"], row["price"]["label"], row["price"]["sources"]) == (420, "Recorded price", [])
    # the screws: a price per set is no price per piece, so nothing is left for them
    assert me.get(part_url(pk, 4)).json()["part"]["needs"] == ["unit price"]


def test_an_older_pump_keeps_its_prices_until_the_market_prices_are_taken(me):
    pk = make(me)
    pump = older(me, pk, unit_price=420)                        # filled in from its record before the market prices
    assert pump["parts"][2]["price"]["kind"] == "recorded" and pump["totals"]["prices"]["offered"] == 1
    CostPump.objects.get(pk=pk).parts.filter(seq=4).update(unit_price=12)       # typed then: it stays
    pump = me.post(reverse("api_cost_pump_prices", args=[pk])).json()
    assert [(p["unit_price"], p["price"]["kind"]) for p in pump["parts"][2:]] == [(421, "market"), (12, "own")]
    assert pump["totals"]["prices"]["offered"] == 0
    assert older(me, pk, unit_price=400)["totals"]["prices"]["offered"] == 0


def test_a_body_that_is_not_the_items_shape_is_weighed_by_its_own_volume(me, reader):
    reader["reply"] = httpx.Response(200, json=reader_reply(body_of("RM0002 Drive shaft", 1, 250_000.0)))
    found = me.get(part_url(make(me), 1)).json()
    assert found["estimate"]["material"]["weight_kg"] == pytest.approx(1.75)       # 250 cm3 x 7, not the 2 kg stock


def test_another_item_brings_its_own_choices_and_buy_replaces_the_estimate(me, records):
    pk = make(me)
    send(me, part_url(pk, 2), {"make_or_buy": "make", "material_grade": "FC200", "route_id": records.pk})
    found = send(me, part_url(pk, 2), {"item_code": "pp-brg-l"}).json()
    assert found["part"]["make_or_buy"] == "buy" and found["part"]["material_grade"] == "" and found["estimate"] is None
    found = send(me, part_url(pk, 1), {"make_or_buy": "buy", "unit_price": 99.999, "unit_weight_kg": 1.5}).json()
    assert found["part"]["unit_cost"] == 100.0 and found["part"]["weight_kg"] == 1.5


@pytest.mark.parametrize("data", [
    {"make_or_buy": "rent"}, {"item_code": "NO-SUCH"}, {"material_grade": "GOLD"}, {"route_id": 999}, {"route_id": True},
    {"unit_price": -1}, {"unit_price": "x"}, {"unit_price": 1e12}, {"stock_weight_kg": -2}, {"quantity": 3}, {"item_code": 5}])
def test_a_wrong_choice_is_a_400(me, data):
    pk = make(me)
    response = send(me, part_url(pk, 2), data)
    assert response.status_code == 400 and response.json()["detail"]


@pytest.mark.parametrize("value", [0, -1, 2.5, "10", None, True, 10_001])
def test_a_wrong_number_of_pumps_is_a_400(me, value):
    assert send(me, reverse("api_cost_pump", args=[make(me)]), {"batch_qty": value}).status_code == 400


# ---------- 28-Dec: a price that is only tried ----------

def trial_url(pk):
    return reverse("api_cost_pump_trial", args=[pk])


def test_a_trial_price_against_totals_worked_out_by_hand(me):
    pk = make(me)
    saved = send(me, reverse("api_cost_pump", args=[pk]), {"batch_qty": 10}).json()
    assert saved["totals"]["per_pump"] == 1162                  # shaft 320 + bearings 2 x 421
    pump = send(me, trial_url(pk), {"prices": [{"seq": 4, "unit_price": 12.35}, {"seq": 3, "unit_price": 400},
                                               {"seq": 1, "own_rate_inr_kg": 120}]}).json()
    assert pump["trial"] == {"seqs": [4, 3, 1], "saved_per_pump": 1162, "saved_batch_total": 11620}
    shaft, cover, bearing, screw = pump["parts"]
    # shaft 2 kg x 120 + 120 = 360, bearings 2 x 400 = 800, screws (no cost before) 4 x 12.35 = 49.40
    assert [(p["trial"], p["saved_unit_cost"], p["saved_line_cost"], p["unit_cost"], p["line_cost"])
            for p in (shaft, bearing, screw)] == [
        (True, 320, 320, 360, 360), (True, 421, 842, 400, 800), (True, None, None, 12.35, 49.4)]
    assert all((p["price"]["kind"], p["price"]["label"]) == ("own", "Trial price") for p in (shaft, bearing, screw))
    assert cover == saved["parts"][1] and screw["needs"] == []
    totals = pump["totals"]
    assert (totals["material"], totals["machining"], totals["bought"]) == (240, 120, 849.4)
    assert (totals["per_pump"], totals["batch_total"], totals["costed"]) == (1209.4, 12094, 3)
    assert totals["complete"] is False and [m["seq"] for m in totals["missing"]] == [2]
    assert set(pump) - set(saved) == {"trial"} and set(shaft) - set(cover) == {"trial", "saved_unit_cost", "saved_line_cost"}


def test_a_trial_gives_the_same_cost_as_saving_the_price(me):
    pk = make(me)
    tried = send(me, trial_url(pk), {"prices": [{"seq": 1, "own_rate_inr_kg": 120.004}], "part": 1}).json()
    found = tried.pop("part")
    assert found["pump"] == tried and found["part"] == tried["parts"][0]
    assert found["estimate"]["material"]["price"]["label"] == "Trial price"
    kept = send(me, part_url(pk, 1), {"own_rate_inr_kg": 120.004}).json()
    assert kept["part"]["price"]["label"] == "Your price" and set(kept) == set(found)
    for row in (found["part"], found["estimate"]["material"]):
        row["price"]["label"] = "Your price"
    assert found["estimate"] == kept["estimate"] and found["operations"] == kept["operations"]
    assert {key: found["part"][key] for key in kept["part"]} == kept["part"]
    assert found["pump"]["totals"] == kept["pump"]["totals"]
    # a part that is not tried can be asked for too; a saved price is what the trial is compared with
    other = send(me, trial_url(pk), {"prices": [{"seq": 1, "own_rate_inr_kg": 100}], "part": 3}).json()
    assert other["part"]["part"]["unit_cost"] == 421 and "trial" not in other["part"]["part"]
    assert (other["parts"][0]["saved_unit_cost"], other["parts"][0]["unit_cost"]) == (330, 290)     # 2 kg x 20 INR less


def test_a_trial_writes_nothing(me, caplog):
    pk = make(me)
    send(me, part_url(pk, 3), {"unit_price": 410})

    def stored():
        return (list(CostPump.objects.values()), list(CostPumpPart.objects.values()), list(CostEstimate.objects.values()),
                list(MaterialRate.objects.values()))
    before, page = stored(), me.get(reverse("api_cost_pump", args=[pk])).json()
    caplog.clear()
    with CaptureQueriesContext(connection) as ran:
        assert send(me, trial_url(pk), {"prices": [{"seq": 3, "unit_price": 98765}, {"seq": 1, "own_rate_inr_kg": 120}],
                                        "part": 1}).status_code == 200
    assert ran.captured_queries and all(q["sql"].lstrip().upper().startswith("SELECT") for q in ran.captured_queries)
    assert "98765" not in caplog.text
    assert stored() == before and me.get(reverse("api_cost_pump", args=[pk])).json() == page


@pytest.mark.parametrize("data, words", [
    ({}, "at least one"), ({"prices": []}, "at least one"), ({"prices": {"seq": 3}}, "at least one"), ([], "JSON object"),
    ({"prices": [{"seq": 99, "unit_price": 1}]}, "No such part"), ({"prices": [{"seq": True, "unit_price": 1}]}, "No such part"),
    ({"prices": [{"seq": [3], "unit_price": 1}]}, "No such part"), ({"prices": [3]}, "No such part"),
    ({"prices": [{"seq": 3, "unit_price": 1}, {"seq": 3, "unit_price": 2}]}, "one price"),
    ({"prices": [{"seq": 3, "own_rate_inr_kg": 1}]}, "bought part"), ({"prices": [{"seq": 1, "unit_price": 1}]}, "made part"),
    ({"prices": [{"seq": 2, "unit_price": 1}]}, "Make or Buy"), ({"prices": [{"seq": 3}]}, "type a price"),
    ({"prices": [{"seq": 3, "unit_price": None}]}, "type a price"), ({"prices": [{"seq": 3, "unit_price": -1}]}, "0 or more"),
    ({"prices": [{"seq": 3, "unit_price": "x"}]}, "must be a number"), ({"prices": [{"seq": 3, "unit_price": 1e12}]}, "too large"),
    ({"prices": [{"seq": 3, "unit_price": 10 ** 400}]}, "too large"),
    ({"prices": [{"seq": 1, "own_rate_inr_kg": 0}]}, "above 0"), ({"prices": [{"seq": 1, "own_rate_inr_kg": 1e7}]}, "at most"),
    ({"prices": [{"seq": 3, "unit_price": 1}], "part": 99}, "No such part"),
    ({"prices": [{"seq": 3, "unit_price": 1}], "part": "1"}, "No such part")])
def test_a_wrong_trial_is_a_clear_400(me, data, words):
    response = send(me, trial_url(make(me)), data)
    assert response.status_code == 400 and words in response.json()["detail"]


# ---------- the upload ----------

def test_a_single_step_with_many_bodies_becomes_a_pump_and_one_body_stays_as_it_was(me, reader, monkeypatch):
    geometry = {"volume_mm3": 1000.0, "surface_area_mm2": 600.0, "length_mm": 10.0, "width_mm": 10.0, "height_mm": 10.0,
                "warnings": []}
    monkeypatch.setattr(cost, "read_step", lambda name, data, views=False: {**geometry, "solids": 23})
    found = me.post(reverse("api_cost_step"), {"file": SimpleUploadedFile("GX_pump.step", STEP_TEXT)}).json()
    assert found["pump"]["name"] == "GX pump" and found["pump"]["parts"] == 4 and "geometry" not in found
    monkeypatch.setattr(cost, "read_step", lambda name, data, views=False: {**geometry, "solids": 1})
    found = me.post(reverse("api_cost_step"), {"file": SimpleUploadedFile("one.step", STEP_TEXT)}).json()
    assert found["geometry"]["volume_mm3"] == 1000 and "pump" not in found and CostPump.objects.count() == 1


def test_several_files_are_one_pump_named_by_their_files(me, reader):
    reader["reply"] = httpx.Response(200, json=reader_reply(
        body_of("", 1, 200_000.0, "RM0002_revA.step"), body_of("", 1, 5.0, "back_plate.step"), body_of("", 1, 7.0, ""),
        source="files"))
    pk = make(me, "RM0002_revA.step", "back_plate.step", "x.stp")
    url, content, headers = reader["calls"][0]
    assert url.endswith("/assembly") and content == STEP_TEXT * 3
    assert [f["size"] for f in json.loads(headers["X-Files"])] == [len(STEP_TEXT)] * 3
    pump = me.get(reverse("api_cost_pump", args=[pk])).json()
    assert [p["name"] for p in pump["parts"]] == ["Shaft FC200 type 2", "back plate", "Part 3"]
    assert pump["parts"][0]["item"]["code"] == "RM0002" and pump["source"] == "files"
    # loose files do not say how often a part is in the pump: the person may
    assert send(me, part_url(pk, 2), {"quantity": 4}).json()["part"]["quantity"] == 4


def test_names_from_the_file_are_untrusted_text(me, reader):
    reader["reply"] = httpx.Response(200, json=reader_reply(body_of("a\u202e\x00<b>x</b>\n" + "y" * 500, 1, 5.0)))
    pk = make(me, "..\\..\\evil\x01.step")
    pump = me.get(reverse("api_cost_pump", args=[pk])).json()
    assert pump["files"] == ["evil .step"] or pump["files"] == ["evil.step"]
    name = pump["parts"][0]["name"]
    assert len(name) <= 120 and name.isprintable() and "\n" not in name


@pytest.mark.parametrize("answer, status, words", [
    (httpx.Response(404, json={"detail": "Not found."}), 400, "older one"),
    (httpx.Response(400, json={"detail": "broken.step: it could not be read."}), 400, "broken.step"),
    (httpx.Response(500, content=b"oops"), 503, "not running"),
    (httpx.Response(200, json={"parts": []}), 400, "no part")])
def test_the_readers_problems_are_clear_messages_and_keep_nothing(me, reader, isolated, answer, status, words):
    reader["reply"] = answer
    response = me.post(reverse("api_cost_pumps"), {"files": [SimpleUploadedFile("a.step", STEP_TEXT)]})
    assert response.status_code == status and words in response.json()["detail"]
    assert not CostPump.objects.exists() and not [f for f in isolated.rglob("*") if f.is_file()]


def test_limits_and_wrong_files(me, monkeypatch):
    def tries(*files):
        response = me.post(reverse("api_cost_pumps"), {"files": [SimpleUploadedFile(n, d) for n, d in files]})
        assert response.status_code == 400
        return response.json()["detail"]
    assert "Choose a STEP file" in tries()
    assert tries(("a.step", STEP_TEXT), ("b.pdf", b"%PDF")).startswith("b.pdf:")
    monkeypatch.setattr(cost_pump, "MAX_FILES", 1)
    assert "at most 1" in tries(("a.step", STEP_TEXT), ("b.step", STEP_TEXT))
    monkeypatch.setattr(cost_pump, "MAX_FILES", 40)
    monkeypatch.setattr(cost_pump, "MAX_TOTAL_BYTES", 10)
    assert "MB" in tries(("a.step", STEP_TEXT))


# ---------- kept for the person only ----------

def test_a_pump_is_only_its_owners_also_for_staff(me, client):
    pk = make(me)
    names = [("api_cost_pump", [pk]), ("api_cost_pump_model", [pk]), ("api_cost_pump_drawing", [pk]),
             ("api_cost_pump_pictures", [pk]), ("api_cost_pump_part", [pk, 1]), ("api_cost_pump_part_mesh", [pk, 1])]
    assert all(me.get(reverse(name, args=args)).status_code == 200 for name, args in names)
    assert me.get(part_url(pk, 99)).status_code == 404
    client.force_login(get_user_model().objects.create_user("other", password="x", is_staff=True, is_superuser=True))
    for name, args in names:
        assert client.get(reverse(name, args=args)).status_code == 404
    assert client.delete(reverse("api_cost_pump", args=[pk])).status_code == 404
    assert client.post(reverse("api_cost_pump_prices", args=[pk])).status_code == 404
    assert send(client, part_url(pk, 1), {"unit_price": 1}).status_code == 404
    assert send(client, trial_url(pk), {"prices": [{"seq": 3, "unit_price": 1}]}).status_code == 404
    assert client.get(reverse("api_cost_pumps")).json()["pumps"] == []
    client.logout()
    assert client.get(reverse("api_cost_pump", args=[pk])).status_code == 401
    assert send(client, trial_url(pk), {"prices": [{"seq": 3, "unit_price": 1}]}).status_code == 401


def test_the_pictures_and_models_are_kept_and_go_with_the_pump(me, isolated):
    pk = make(me)
    model = me.get(reverse("api_cost_pump_model", args=[pk])).json()
    assert model["status"] == "ok" and len(model["placements"]) == 9 and model["placements"][0]["part"] == 1
    assert me.get(reverse("api_cost_pump_part_mesh", args=[pk, 1])).json()["mesh"]["triangles"] == 1
    assert set(me.get(reverse("api_cost_pump_pictures", args=[pk])).json()["pictures"]) == {"1", "2", "3", "4"}
    assert me.get(reverse("api_cost_pump_drawing", args=[pk])).json()["status"] == "ok"
    folder = isolated / "cad_files" / CostPump.objects.get().folder
    assert (folder / "file_01.step").read_bytes() == STEP_TEXT
    assert me.delete(reverse("api_cost_pump", args=[pk])).json() == {"deleted": True} and not folder.exists()


def test_only_the_newest_pumps_are_kept_with_their_files(me, isolated, monkeypatch):
    monkeypatch.setattr(cost_pump, "KEEP_PUMPS", 2)
    pks = [make(me) for _ in range(3)]
    assert [p["id"] for p in me.get(reverse("api_cost_pumps")).json()["pumps"]] == [pks[2], pks[1]]
    assert len(list((isolated / "cad_files" / "pumps").glob("*/*"))) == 2


def test_remove_folder_never_leaves_the_pumps_folder(isolated):
    keep = isolated / "cad_files" / "steps"
    keep.mkdir(parents=True)
    for folder in ("steps", "pumps/../steps", "", "..", "pumps"):
        cost_pump.remove_folder(folder)
    assert keep.exists()


def test_the_warehouse_down_still_costs_the_pump_by_hand(me, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    pump = me.get(reverse("api_cost_pump", args=[make(me)])).json()
    assert pump["parts"][0]["unit_cost"] and pump["parts"][2]["item"] is None and pump["parts"][2]["make_or_buy"] == ""


def test_no_shown_text_says_where_the_data_comes_from(me):
    pk = make(me)
    shown = json.dumps([me.get(reverse("api_cost_pump", args=[pk])).json(), me.get(part_url(pk, 1)).json()["part"]]).lower()
    assert not any(word in shown for word in ("demo", "synthetic", "simulated data", "sample"))


# ---------- cad/service.py: the pure helpers ----------

@pytest.fixture(scope="module")
def service():
    path = Path(__file__).resolve().parents[2] / "cad" / "service.py"
    spec = importlib.util.spec_from_file_location("mi_cad_service_pump_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("raw, short", [("12.3456789", "12.35"), ("-1.5e-15", "0"), ("40.000001", "40"), ("-0.004", "0"),
                                        ("1234567.891", "1234567.89")])
def test_drawing_numbers_are_shortened(service, raw, short):
    assert service.LONG_NUMBER.sub(service.short_number, raw) == short


def test_the_reader_splits_the_files_and_refuses_a_wrong_list(service):
    listed = [{"name": "a.step", "size": 3}, {"name": "../b.step", "size": 2}]
    assert service.split_files(listed, 5) == [("a.step", 0, 3), ("b.step", 3, 5)]
    for bad, size in ((None, 5), ([], 0), (listed, 6), ([{"name": "a.pdf", "size": 5}], 5), ([{"name": "a.step"}], 0),
                      ([{"name": "a.step", "size": service.MAX_BYTES + 1}], service.MAX_BYTES + 1),
                      ([{"name": "a.step", "size": 1}] * (service.MAX_FILES + 1), service.MAX_FILES + 1)):
        with pytest.raises(ValueError):
            service.split_files(bad, size)


# ---------- Make or Buy, and a single bought part ----------

ONE_BODY = {"volume_mm3": 30000.0, "surface_area_mm2": 9000.0, "length_mm": 62.0, "width_mm": 62.0, "height_mm": 16.0,
            "solids": 1, "warnings": []}


@pytest.fixture
def single(me, monkeypatch):
    monkeypatch.setattr(cost, "read_step", lambda name, data, views=False: dict(ONE_BODY))

    def upload(name, data=STEP_TEXT, **extra):
        response = me.post(reverse("api_cost_step"), {"file": SimpleUploadedFile(name, data), **extra})
        assert response.status_code == 200, response.content
        return response.json()
    return upload


def test_a_single_bearing_is_a_bought_part_without_operations(single):
    found = single("PP-BRG-L_Ball_bearing.step")
    assert found["item"] == {"code": "PP-BRG-L", "name": "Ball bearing 6206", "make_or_buy": "buy", "price": 420}
    assert found["make_or_buy"] == "buy" and found["operations"]["operations"] == [] and found["matched_product_code"] is None
    assert [op["name"] for op in found["suggested"]][:2] == ["Turning", "Facing"]      # only for a switch to Make
    assert not any("material" in line for line in found["warnings"])
    # a price per set is not a price per piece
    assert single("PP-FKH-L_screw.step")["item"]["price"] is None


def test_the_part_name_inside_the_file_says_the_item_too(single):
    text = STEP_TEXT.replace(b"DATA;", b"DATA;\n#7=PRODUCT('PP-BRG-L Ball\n bearing','x','',(#3));", 1)
    assert single("upload.step", text)["make_or_buy"] == "buy"
    assert cost_pump.part_names(text) == ["PP-BRG-L Ball bearing", "x"]


def test_a_made_and_an_unknown_single_part(single):
    made = single("RM0002_Drive_shaft.step")
    assert made["make_or_buy"] == "make" and made["matched_product_code"] == "RM0002" and made["operations"]["operations"]
    unknown = single("bracket.step")
    assert unknown["make_or_buy"] == "" and unknown["item"] is None
    assert unknown["operations"]["sources"] == ["shape"] and unknown["suggested"] == []


def test_a_file_that_names_a_bought_part_wins_over_the_item_still_chosen(single):
    found = single("PP-BRG-L.step", product_code="RM0002")
    assert found["make_or_buy"] == "buy" and any("RM0002 is not used" in line for line in found["warnings"])
    assert single("bracket.step", product_code="RM0002")["make_or_buy"] == "make"


def test_an_item_recorded_as_purchased_is_bought_even_when_set_up_for_costing(me, single):
    CadPart.objects.create(product_code="PP-BRG-L", description="Bearing", revision="A", material_grade="FC200")
    assert single("PP-BRG-L.step")["make_or_buy"] == "buy"
    assert [p["product_code"] for p in me.get(reverse("api_cost_operations")).json()["parts"]] == ["RM0002"]


def test_no_bought_part_of_a_pump_has_operations(me):
    pk = make(me)
    found = [me.get(part_url(pk, seq)).json() for seq in (1, 2, 3, 4)]
    assert [bool(reply["operations"]) for reply in found] == [True, True, False, False]
    assert found[2]["estimate"] is None and found[2]["part"]["unit_price"] == 421
    # made, then bought again: the market price is there
    assert send(me, part_url(pk, 3), {"make_or_buy": "make"}).json()["operations"]
    assert send(me, part_url(pk, 3), {"make_or_buy": "buy"}).json()["part"]["unit_price"] == 421
