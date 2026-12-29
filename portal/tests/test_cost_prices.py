"""23-Dec: the market prices of the Cost Estimator (cost_prices.py, the price list of the database): every entry has sources and
sensible numbers; a price found by stock form and size; the nearest size and no match are said, never silent; the person's
own price and its reset; a pump and an estimate against totals worked out by hand. No network, no MySQL. Run with:
  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_prices.py -q -p no:cacheprovider
"""
import datetime
import json
import re

import httpx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from portal import cost, cost_api, cost_links, cost_operations, cost_prices, cost_pump
from portal.models import CadPart, CostEstimate, MaterialRate, PriceListEntry
from portal.rag import warehouse

pytestmark = pytest.mark.django_db      # the prices are in the database
STEP_TEXT = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
ITEMS = [("PP-BRG-L", "Ball bearing, large frame (synthetic item)", "Buy", "EA", 420),
         ("PP-CPL-L", "Shaft coupling, large frame (synthetic item)", "Buy", "EA", 760),
         ("PP-FKH-L", "Fastener kit, assembly, large frame (synthetic item)", "Buy", "SET", 120),
         ("PP-MOT-0750", "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)", "Buy", "EA", 26500),
         ("PP-FLT-L", "Coolant filter, large unit (synthetic item)", "Buy", "EA", 1400),
         ("RM0013", "Seal kit SUS304 type 13", "Buy", "EA", 450)]


def box(*sides):
    return dict(zip(("length_mm", "width_mm", "height_mm"), sides))


# ---------- the list as it was read ----------

def test_every_price_has_valid_sources_and_numbers():
    entries = list(PriceListEntry.objects.all())
    assert len(entries) == 47 and len({e.name for e in entries}) == 47      # price_list.py counts the use by name
    assert cost_prices.read_on() >= "2026-12-23" and len(cost_prices.materials()) >= 7
    for entry in entries:
        assert entry.name and entry.unit and entry.sources and entry.status == "market" and entry.updated_at is None
        assert all(s["title"] and re.match(r"https?://\S+$", s["url"]) and s["read_on"] for s in entry.sources), entry.key
        assert entry.price == entry.market_price
        if entry.confidence in ("high", "medium", "low"):
            assert 0 < entry.low <= entry.price <= entry.high
        else:
            assert entry.key == "rate_bandsaw" and entry.price is None and entry.key not in cost_prices.entries()
    text = json.dumps([[e.name, e.specification, e.basis, e.quantity, e.sources] for e in entries])
    assert not re.search(r"\b(demo|simulated|synthetic|sample data|live price)\b", text, re.I)


# ---------- the lookup ----------

@pytest.mark.parametrize("text, form", [
    ("Round bar 35 mm x 186 mm", "bar"), ("Casting", "casting"), ("Die casting", "casting"),
    ("Sheet blank 130 x 130 x 4 mm", "plate"), ("Cover plate", ""), ("Volute casing", ""), ("", "")])
def test_the_stock_form_of_a_text(text, form):
    assert cost_prices.stock_form(text) == form


FOUND = [   # name, item name, item code, size, motor kW -> kind, INR, the start of the note
    ("Ball bearing", "Ball bearing, large frame", "PP-BRG-L", (62, 62, 16), None, "market", 421, ""),
    ("Ball bearing 6205", "", "PP-BRG-M", (52, 52, 15), None, "market", 347, ""),
    ("Ball bearing 6207", "", "PP-BRG-L", (72, 72, 17), None, "estimate", 421, "nearest size: 6206 (this one is 6207)"),
    ("Cover screw M10", "", "", (16, 16, 40), None, "market", 7.39, ""),
    ("Cover screw M8", "", "", (13, 13, 33), None, "estimate", 7.8, "nearest size: M8 x 40 (this one is 25 mm long)"),
    ("Cover screw M12", "", "", (18, 18, 47), None, "estimate", 18.95, "nearest size: M12 x 50 (this one is 35 mm long)"),
    ("Mounting bolt M12", "", "", (20.8, 18, 47.5), None, "market", 11.91, ""),
    ("Mounting bolt M10", "", "", (17.9, 16, 51.4), None, "estimate", 9.87, "nearest size: M10 x 40 (this one is 45 mm long)"),
    ("Mounting bolt M10", "", "", (17.9, 16, 41.4), None, "estimate", 9.87, "nearest size: M10 x 40 (this one is 35 mm long)"),
    ("Hex bolt M6 x 25", "", "", None, None, "market", 3.95, ""),
    ("Electric motor", "Electric motor 7.5 kW 415 V 50 Hz", "PP-MOT-0750", None, None, "market", 52738, "4-pole assumed"),
    ("Electric motor", "", "PP-MOT-0220", None, None, "market", 20999, "4-pole assumed"),
    ("Electric motor 7.5 kW 2-pole", "", "", None, None, "market", 49705, ""),
    ("Shaft coupling", "", "", None, 7.5, "market", 1778, ""),
    ("Shaft coupling", "", "", None, 3.7, "estimate", 1778, "nearest size: for 7.5 kW"),      # never a weaker one
    ("Pressure relief valve 1/2 inch", "", "", None, None, "market", 2944, ""),
    ("Pressure relief valve", "", "PP-RLV-L", (53.8, 36, 110), None, "estimate", 3361, "3/4 inch, read from its 36 mm hexagon"),
    ("Pressure relief valve", "", "PP-RLV-M", (44.6, 27, 96), None, "estimate", 2944, "1/2 inch, read from its 27 mm hexagon"),
    ("Pressure relief valve", "", "", None, None, "estimate", 3361, "size not stated"),
    ("Oil seal 35x52x7", "", "", None, None, "market", 146, ""),
    ("Shaft seal", "Seal kit SUS304 type 13", "RM0013", None, None, "estimate", 850, "seal type not stated: mechanical seal"),
    ("Carbon vane", "", "", None, None, "estimate", 300, ""), ("Nameplate", "", "", None, None, "estimate", 12.5, "")]


@pytest.mark.parametrize("name, item, code, size, kw, kind, inr, note", FOUND)
def test_a_bought_part_by_its_name_and_size(name, item, code, size, kw, kind, inr, note):
    price = cost_prices.bought(name, item, code, box(*size) if size else None, kw)
    assert (price["kind"], price["label"], price["inr"]) == (kind, cost_prices.LABELS[kind], inr)
    assert price["notes"][0].startswith(note) if note else price["notes"] == []
    assert price["low"] <= price["inr"] <= price["high"] and price["sources"] and price["read_on"]


@pytest.mark.parametrize("name, size, kw", [
    ("Coolant filter", None, None), ("Bracket", (62, 62, 16), None), ("Ball bearing", None, None), ("Ball bearing", (100, 100, 20), None),
    ("Ball bearing 6310", None, None), ("Bolt M20 x 60", None, None), ("Bolt M12 x 120", None, None), ("Grub screw M6 x 20", None, None),
    ("Fastener kit, assembly", None, None), ("Shaft coupling", None, None), ("Shaft coupling", None, 11), ("Spacer shaft coupling", None, 7.5),
    ("Electric motor 0.75 kW", None, None), ("Hydraulic motor 7.5 kW", None, None), ("Relief valve 50 mm", None, None),
    ("Pressure relief valve", (90, 90, 200), None), ("Mechanical seal 80 mm", None, None)])
def test_no_close_size_is_no_market_price(name, size, kw):
    assert cost_prices.bought(name, "", "", box(*size) if size else None, kw) is None


def rate(grade, form, inr, day=1, simulated=True, source="Our list"):
    return MaterialRate(grade=grade, form=form, inr_per_kg=inr, density_g_cm3=7, source=source, simulated=simulated,
                        rate_date=datetime.date(2026, 12, day))


def test_a_material_is_priced_by_its_stock_form():
    rows = [rate(g, f, e["typical"], 23, source=cost_prices.source_text(e)) for g, f, e in cost_prices.materials()]
    rates = cost_prices.Rates([*rows, rate("SUS304", "", 310), rate("FC200", "", 95)])      # the older rates are history

    def at(grade, form):
        price = rates.price(grade, form)
        return price["inr"], price["kind"], price["notes"]
    assert at("SUS304", "bar") == (202, "market", []) and at("sus304", "plate") == (215, "market", [])
    assert at("SUS304", "casting") == (380, "market", []) and at("EN8", "bar") == (69, "market", [])
    assert at("SUS304", "") == (380, "estimate", ["stock form not stated: casting price used"])
    assert at("FC200", "bar") == (80, "estimate", ["no price for FC200 bar: casting price used"])
    assert rates.price("SPCC", "plate", (4, 36))["kind"] == "estimate" and rates.price("TI64", "bar") is None
    assert cost_prices.sheet_thickness("Sheet blank 130 x 130 x 4 mm", box(155, 155, 36)) == (4, 36)
    assert cost_prices.sheet_thickness("Sheet blank 130 x 130 x 4 mm", box(120, 120, 4)) is None


def test_a_rate_entered_for_real_wins_also_when_it_is_older():
    entry = cost_prices.entries()["sus304_casting"]
    market = rate("SUS304", "casting", 380, 23, source=cost_prices.source_text(entry))
    found = cost_prices.Rates([market, rate("SUS304", "", 333, 1, simulated=False)]).price("SUS304", "casting")
    assert (found["inr"], found["label"], found["sources"]) == (333, "Company rate", [])
    # one entered for bars only says nothing about castings
    rates = cost_prices.Rates([market, rate("SUS304", "bar", 250, 1, simulated=False)])
    assert rates.price("SUS304", "casting")["inr"] == 380 and rates.price("SUS304", "bar")["inr"] == 250


# ---------- the pump and the estimate ----------

def part(name, quantity, volume, sides):
    return {"name": name, "quantity": quantity, "geometry": {"volume_mm3": volume, "surface_area_mm2": 9000.0, **box(*sides)}}


PARTS = [part("RM0003 Cover plate", 1, 468446, (180, 170, 40)), part("RM0002 Drive shaft", 1, 124229, (180, 32, 32)),
         part("PP-BRG-L Ball bearing", 2, 34201, (62, 62, 16)), part("PP-FKH-L Cover screw M10", 4, 4019, (16, 16, 40)),
         part("PP-CPL-L Shaft coupling", 1, 644650, (90, 90, 116)), part("PP-MOT-0750 Electric motor", 1, 9867848, (232, 212, 360)),
         part("RM0013 Shaft seal", 1, 14138, (62, 62, 10))]


@pytest.fixture
def me(client, user, tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})
    client.parts = list(PARTS)
    monkeypatch.setattr(cost.httpx, "post", lambda url, **kw: httpx.Response(200, json={
        "bodies": sum(p["quantity"] for p in client.parts), "parts": client.parts}))
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: httpx.Response(200, json={}))

    def select(sql, params=(), max_rows=500):
        if sql != cost_pump.ITEMS_SQL:
            raise warehouse.WarehouseUnavailable("not in this test")
        return {"columns": ["item_code", "description", "make_or_buy", "uom", "std_cost_inr"], "rows": ITEMS}
    monkeypatch.setattr(warehouse, "run_select_params", select)
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()
    with (tmp_path / "out.txt").open("w") as out:
        call_command("seed_cost_demo", "--no-item-check", stdout=out)
    client.force_login(user)
    yield client
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()


def send(client, url, data):
    response = client.post(url, data=json.dumps(data), content_type="application/json")
    return response.json() if response.status_code == 200 else response.status_code


def upload(client):
    reply = client.post(reverse("api_cost_pumps"), {"files": [SimpleUploadedFile("pump.step", STEP_TEXT)]}).json()
    return reply["pump"]["id"]


def test_a_pump_is_complete_with_the_market_prices_and_its_total_is_the_one_worked_out_by_hand(me):
    pump = me.get(reverse("api_cost_pump", args=[upload(me)])).json()
    kinds = [row["price"]["kind"] for row in pump["parts"]]
    assert kinds == ["market", "estimate", "market", "market", "market", "market", "estimate"]
    totals = pump["totals"]
    # bought: 2 x 421 = 842; 4 x 7.39 = 29.56; 1,778; 52,738; 850
    assert totals["bought"] == 56237.56
    # cover: 468,446 mm3 x 7.93 = 3.7148 kg x its casting allowance 1.15 = 4.272 kg x 380 = 1,623.36
    # shaft: a 35 mm bar of 186 mm = 178.953 cm3 x 7.2 = 1.2885 kg x 80 = 103.08
    assert totals["material"] == pytest.approx(1623.36 + 103.08, abs=0.05)
    # machining for 20 pumps, INR 700 / 900 / 500 an hour ... : cover (40/20+7) min + (50/20+6) + (20/20+3)
    # = 105 + 127.50 + 33.33; shaft (15/20+3) at 450, (45/20+8) at 700, (30/20+6) at 800 = 28.13 + 119.58 + 100
    assert totals["machining"] == 265.83 + 247.71
    assert totals["complete"] is True and totals["missing"] == []
    assert totals["per_pump"] == pytest.approx(totals["material"] + 513.54 + 56237.56)
    assert totals["prices"] == {"read_on": cost_prices.read_on(), "market": 5, "estimate": 2, "own": 0, "ours": 0,
                                "company": 0, "recorded": 0, "offered": 0, "confirmed": 0, "listed": 0}


def test_a_part_without_any_price_keeps_the_total_incomplete(me):
    me.parts = [PARTS[0], part("Bracket", 1, 5000, (50, 20, 10)), part("PP-FLT-L Coolant filter", 1, 90000, (90, 90, 200))]
    url = reverse("api_cost_pump_part", args=[upload(me), 2])
    pump = send(me, url, {"make_or_buy": "buy"})["pump"]
    assert pump["totals"]["complete"] is False
    assert [(m["name"], m["needs"]) for m in pump["totals"]["missing"]] == [("Bracket", ["unit price"])]
    assert pump["parts"][2]["price"]["label"] == "Recorded price" and pump["parts"][2]["unit_cost"] == 1400
    assert send(me, url, {"unit_price": 99.5})["pump"]["totals"]["complete"] is True


def test_the_poles_of_a_motor_are_chosen_when_no_record_says_them(me):
    url = reverse("api_cost_pump_part", args=[upload(me), 6])
    row = me.get(url).json()["part"]
    assert (row["unit_cost"], row["price"]["notes"], row["pole_choice"], row["motor_poles"]) == (52738, ["4-pole assumed"], True, None)
    row = send(me, url, {"motor_poles": 2})["part"]
    assert (row["unit_cost"], row["price"]["label"], row["price"]["notes"]) == (49705, "Market price", ["2-pole, as chosen"])
    assert send(me, url, {"motor_poles": 4})["part"]["price"]["notes"] == ["4-pole, as chosen"]
    assert [send(me, url, {"motor_poles": wrong}) for wrong in (6, "2", True)] == [400] * 3
    assert me.get(reverse("api_cost_pump_part", args=[url.split("/")[4], 3])).json()["part"]["pole_choice"] is False
    assert cost_prices.pole_prices("Electric motor 7.5 kW 2-pole") is None


def test_the_persons_own_material_price_and_its_reset(me):
    url = reverse("api_cost_pump_part", args=[upload(me), 1])
    before = me.get(url).json()
    weight = before["estimate"]["material"]["weight_kg"]
    found = send(me, url, {"own_rate_inr_kg": 400})
    assert found["part"]["price"]["label"] == "Your price" and found["part"]["own_price"] is True
    assert found["part"]["auto_price"]["inr"] == 380
    assert found["estimate"]["material"]["cost_per_part"] == round(weight * 400, 2)
    assert any("typed for this estimate" in line for line in found["estimate"]["assumptions"])
    assert found["pump"]["totals"]["prices"]["own"] == 1
    again = send(me, url, {"own_rate_inr_kg": None})
    assert again["part"]["price"]["kind"] == "market" and again["part"]["unit_cost"] == before["part"]["unit_cost"]
    # a price typed for one material is not the next one's
    send(me, url, {"own_rate_inr_kg": 400})
    other = send(me, url, {"material_grade": "EN8"})["part"]
    assert other["own_price"] is False and other["price"]["inr"] == 69
    assert [send(me, url, {"own_rate_inr_kg": wrong}) for wrong in (0, -5, "x", 2e6)] == [400] * 4


def test_an_estimate_takes_the_form_of_its_part_or_a_typed_price(me):
    shaft = CadPart.objects.get(product_code="RM0002")
    body = {"part_id": shaft.pk, "material_grade": "SUS304", "batch_qty": 20}
    url = reverse("api_cost_estimate")
    found = send(me, url, body)
    assert (found["material"]["inr_per_kg"], found["material"]["price"]["kind"]) == (202, "market")        # a round bar
    own = send(me, url, {**body, "inr_per_kg": 250})
    assert (own["material"]["inr_per_kg"], own["material"]["price"]["label"]) == (250, "Your price")
    assert own["inputs"]["own_inr_per_kg"] == 250 and own["machining_per_part"] == found["machining_per_part"]
    assert send(me, url, {**body, "inr_per_kg": 0}) == 400
    # the recent estimates keep what they said, also when the rates change
    MaterialRate.objects.update(inr_per_kg=1)
    rows = me.get(reverse("api_cost_history")).json()["estimates"]
    assert [e["total_per_part"] for e in rows] == [own["total_per_part"], found["total_per_part"]]
    assert CostEstimate.objects.count() == 2


def test_a_single_bought_file_brings_its_price(me, monkeypatch):
    monkeypatch.setattr(cost, "read_step", lambda *a, **k: {"volume_mm3": 34201.0, "surface_area_mm2": 9000.0,
                                                            **box(62.0, 62.0, 16.0), "solids": 1, "warnings": []})

    def read(name):
        return me.post(reverse("api_cost_step"), {"file": SimpleUploadedFile(name, STEP_TEXT)}).json()
    assert read("PP-BRG-L_Ball_bearing.step")["price"]["inr"] == 421
    assert read("Ball bearing.step")["price"]["inr"] == 421          # no item: by its own name and size
    assert read("PP-FLT-L_filter.step")["price"]["label"] == "Recorded price"
    assert read("bracket.step")["price"] is None and read("RM0002_shaft.step")["price"] is None
    assert {k: v["inr"] for k, v in read("PP-MOT-0750_motor.step")["pole_prices"].items()} == {"2": 49705, "4": 52738}


def test_no_price_text_says_where_the_data_comes_from(me):
    shown = json.dumps([me.get(reverse("api_cost_pump_part", args=[upload(me), 1])).json()["part"],
                        me.get(reverse("api_cost_options")).json()["materials"], cost_api.REFERENCE_NOTE])
    assert not re.search(r"\b(demo|synthetic|sample data|live)\b", shown, re.I)
