"""28-Dec: the price list (price_list.py): every price the Cost Estimator uses is in the database; staff change and confirm
it, with its history; a pump costs the same as before until somebody does. No network, no MySQL. Run with:
  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_price_list.py -q -p no:cacheprovider
"""
import importlib
import json
import re
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.urls import reverse

from portal import cost_api, cost_links, cost_operations, cost_prices, cost_pump, price_list, price_names
from portal.models import (CadPart, CostOperation, CostPump, CostPumpPart, CostRoute, MaterialRate, PriceChange,
                           PriceListEntry)
from portal.rag import warehouse

pytestmark = pytest.mark.django_db
rows_0035 = importlib.import_module("portal.migrations.0035_price_list_rows")
EDITOR = SimpleNamespace(connection=connection)
ITEMS = [("PP-BRG-L", "Ball bearing, large frame", "Buy", "EA", 420), ("PP-FLT-L", "Coolant filter", "Buy", "EA", 1400)]


def frozen():
    return json.loads(rows_0035.ROWS.read_text(encoding="utf-8"))


def entry(key):
    return PriceListEntry.objects.get(key=key)


# ---------- the migration ----------

def test_the_list_holds_every_price_that_was_read_unchanged():
    rows = {row.key: row for row in PriceListEntry.objects.all()}
    assert len(rows) == len(frozen()) == 47
    for was in frozen():
        row = rows[was["key"]]
        for field, key in (("price", "typical"), ("market_price", "typical"), ("low", "low"), ("high", "high")):
            value = getattr(row, field)
            assert (None if value is None else float(value)) == was[key], (row.key, field)
        assert [getattr(row, key) for key in ("name", "specification", "unit", "quantity", "gst_included", "confidence",
                                              "basis", "sources")] == \
            [was[key] for key in ("name", "specification", "unit", "quantity", "gst_included", "confidence", "basis", "sources")]
        assert row.read_on.isoformat() == was["read_on"] and row.price_date == (was["price_date"] or "")
    assert {row.unit: row.kind for row in rows.values()} == {"INR/kg": "material", "INR/piece": "bought", "INR/hour": "machine"}
    assert list(cost_prices.entries()) == [was["key"] for was in frozen() if was["typical"] is not None]


def test_the_migration_can_run_again_and_back_without_touching_a_changed_price(staff):
    price_list.save(staff, "bought", entry("bearing_6206").pk, {"updated_at": None, "price": 430})
    entry("oil_seal").delete()
    rows_0035.fill(apps, EDITOR)
    assert PriceListEntry.objects.count() == 47 and entry("oil_seal").price == 146
    assert entry("bearing_6206").price == 430 and entry("bearing_6206").market_price == 421
    rows_0035.take_out(apps, EDITOR)
    assert list(PriceListEntry.objects.values_list("key", flat=True)) == ["bearing_6206"]
    rows_0035.fill(apps, EDITOR)
    assert PriceListEntry.objects.count() == 47 and entry("bearing_6206").price == 430
    PriceListEntry.objects.all().delete()
    rows_0035.fill(apps, EDITOR)
    assert entry("bearing_6206").price == 421


# ---------- what a cost takes ----------

def test_the_label_follows_what_staff_did_with_the_price(staff):
    def found(name="Ball bearing 6206"):
        price = cost_prices.bought(name)
        return price["inr"], price["kind"], price["label"], len(price["sources"]) > 0

    def change(**data):
        now = price_list.detail("bought", pk)["row"]["updated_at"]
        return price_list.save(staff, "bought", pk, {"updated_at": now, **data})["row"]
    pk = entry("bearing_6206").pk
    assert found() == (421, "market", "Market price", True)
    change(confirmed=True)
    assert found() == (421, "confirmed", "Confirmed price", True)
    row = change(price=430)                         # another price is not the confirmed one
    assert found() == (430, "listed", "Price list", False)
    assert (row["status"], row["changed"], row["source"], row["market_price"]) == ("to_confirm", True, None, 421)
    assert row["sources"] and row["hint"] == price_list.COMPARE and re.fullmatch(r"\d{4}-\d\d-\d\d", row["price_date"])
    change(confirmed=True)
    price = cost_prices.bought("Ball bearing 6206")
    assert (price["inr"], price["kind"], price["low"], price["gst"], price["basis"]) == (430, "confirmed", None, None, None)
    assert price["name"] and price["unit"] == "INR/piece" and price["read_on"]
    assert found("Ball bearing 6207")[1:3] == ("estimate", "Estimate, to be confirmed")        # the nearest size only
    row = change(price=421)
    assert found() == (421, "market", "Market price", True) and (row["status"], row["changed"]) == ("market", False)


def test_a_weak_price_is_confirmed_only_when_the_part_is_known(staff):
    price_list.save(staff, "bought", entry("mech_seal").pk, {"updated_at": None, "confirmed": True})
    assert cost_prices.bought("Mechanical seal 30 mm")["kind"] == "confirmed"
    assert cost_prices.bought("Shaft seal")["kind"] == "estimate"


def test_the_kept_list_is_read_again_after_a_few_seconds(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(cost_prices.time, "monotonic", lambda: clock[0])
    assert cost_prices.bought("Oil seal 35x52x7")["inr"] == 146
    PriceListEntry.objects.filter(key="oil_seal").update(price=150)      # another process changed it
    assert cost_prices.bought("Oil seal 35x52x7")["inr"] == 146
    clock[0] += cost_prices.CACHE_SECONDS + 1
    assert cost_prices.bought("Oil seal 35x52x7")["inr"] == 150


def test_the_prices_are_read_once_for_a_pump(django_assert_num_queries):
    with django_assert_num_queries(1):
        for name in ("Ball bearing 6206", "Oil seal 35x52x7", "Hex bolt M6 x 25", "Electric motor 7.5 kW"):
            assert cost_prices.bought(name)


# ---------- the page ----------

def box(*sides):
    return {"volume_mm3": 34201.0, "surface_area_mm2": 9000.0, **dict(zip(("length_mm", "width_mm", "height_mm"), sides))}


@pytest.fixture
def pump(client, staff, tmp_path, monkeypatch):
    """The materials, routes and parts of the Cost Estimator and one saved pump; staff is signed in."""
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))

    def select(sql, params=(), max_rows=500):
        if sql != cost_pump.ITEMS_SQL:
            raise warehouse.WarehouseUnavailable("not in this test")
        return {"columns": ["item_code", "description", "make_or_buy", "uom", "std_cost_inr"], "rows": ITEMS}
    monkeypatch.setattr(warehouse, "run_select_params", select)
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()
    seed(tmp_path)
    made = CostPump.objects.create(user=staff, name="Pump", source="assembly", folder="pumps/1/none", batch_qty=20)
    for seq, (name, code, make, sides, more) in enumerate((
            ("Cover plate", "RM0003", "make", (180, 170, 40), {}), ("Drive shaft", "RM0002", "make", (180, 32, 32), {}),
            ("Ball bearing", "PP-BRG-L", "buy", (62, 62, 16), {"quantity": 2}),
            ("Ball bearing", "PP-BRG-L", "buy", (62, 62, 16), {"unit_price": 400, "price_typed": True}),
            ("Shaft", "RM0002", "make", (180, 32, 32), {"own_rate_inr_kg": 90})), start=1):
        CostPumpPart.objects.create(pump=made, seq=seq, name=name, item_code=code, make_or_buy=make, geometry=box(*sides), **more)
    client.force_login(staff)
    yield made
    for module in (cost_pump, cost_links, cost_operations):
        module.clear_cache()


def seed(folder):
    with (folder / "out.txt").open("w") as out:
        call_command("seed_cost_demo", "--no-item-check", stdout=out)


def url(group, pk):
    return reverse("api_cost_price", args=[group, pk])


def send(client, group, pk, **data):
    return client.post(url(group, pk), data=json.dumps(data), content_type="application/json")


def rows_of(client, **query):
    reply = client.get(reverse("api_cost_price_list"), query)
    assert reply.status_code == 200
    return reply.json()


def test_the_list_shows_every_price_a_cost_uses_once(client, pump):
    reply = rows_of(client)
    assert [(g["key"], g["count"]) for g in reply["groups"]] == [
        ("bought", 33), ("material_rate", 7), ("machine_rate", 9)]        # the ingot is left out: no cost uses it
    assert len(reply["rows"]) == reply["counts"]["all"] == 49
    assert sum(reply["counts"][key] for key in ("market", "confirmed", "to_confirm")) == 49
    rows = {(row["group"], row["name"], row["specification"]): row for row in reply["rows"]}
    assert len(rows) == 49
    bearing = next(row for row in reply["rows"] if row["name"].endswith("6206"))
    assert (bearing["price"], bearing["status_name"], bearing["used_in"], bearing["changed"]) == (421, "Market price", 1, False)
    assert bearing["source"]["url"].startswith("http") and bearing["updated_at"] is None and bearing["hint"] == ""
    steel = next(row for row in reply["rows"] if row["group"] == "material_rate" and "FC200" in row["specification"])
    assert (steel["price"], steel["market_price"], steel["status"], steel["used_in"]) == (80, 80, "market", 1)
    ingot = client.get(url("material", entry("adc12_ingot").pk)).json()["row"]
    assert ingot["hint"] == price_list.NOT_USED and ingot["used_in"] == 0
    turning = [row for row in reply["rows"] if row["name"] == "CNC turning"]
    assert [(r["price"], r["market_price"], r["status"], r["used_in"], r["source"]) for r in turning] == [
        (700, 429, "to_confirm", 1, None), (700, 429, "to_confirm", 2, None)]
    assert all(r["hint"] == price_list.COMPARE and not r["changed"] for r in turning)
    sawing = next(row for row in reply["rows"] if row["name"] == "Bar sawing")
    assert (sawing["price"], sawing["market_price"], sawing["sources"], sawing["hint"]) == (450, None, [], "")
    assert not re.search(r"\b(demo|simulated|synthetic|sample)\b", json.dumps(reply), re.I)


def test_every_price_has_a_plain_name_and_no_two_read_the_same(client, pump):
    for key in PriceListEntry.objects.values_list("key", flat=True):
        assert price_names.plain(key), key
    names = [price_names.plain(key) for key in PriceListEntry.objects.values_list("key", flat=True)]
    assert len({name for name, _ in names}) == len(names) == 47
    rows = rows_of(client)["rows"]
    assert len({(row["plain_name"], row["plain_note"]) for row in rows}) == len(rows)
    assert not any(re.search(r"deep-groove|socket head|jaw|spider|induction|SS 304|CNC turning", row["plain_name"], re.I) for row in rows)
    said = {row["name"]: (row["plain_name"], row["plain_note"]) for row in rows}
    assert said["Deep-groove ball bearing 6206"] == ("Ball bearing 6206", "Lets the shaft turn smoothly")
    assert said["Jaw / spider coupling for 7.5 kW"] == ("Shaft coupling, for 7.5 kW motor", "Joins the motor to the pump")
    assert said["Drilling and tapping"] == ("Drilling and cutting threads", "For casings")
    assert said["Bar sawing"] == ("Cutting the bar (saw)", "For shafts")
    bolts = [row["plain_name"] for row in rows if row["plain_name"].startswith("Bolt")]
    assert bolts == [f"Bolt M{size} mm" for size in ("6 x 25", "8 x 30", "10 x 30", "10 x 40", "12 x 40")]
    assert [row["plain_name"][23:] for row in rows if row["plain_name"].startswith("Pressure")] == ["1/2 inch", "3/4 inch", "1 inch"]
    # a key nobody named shows the stored name
    PriceListEntry.objects.filter(key="nameplate").update(key="new_thing")
    row = next(row for row in rows_of(client)["rows"] if row["name"] == "Small metal nameplate")
    assert (row["plain_name"], row["plain_note"]) == ("Small metal nameplate", "")


def test_the_plain_names_change_no_pump_cost(client, pump, monkeypatch):
    before = client.get(reverse("api_cost_pump", args=[pump.pk])).json()
    monkeypatch.setattr(price_names, "plain", lambda key: ("x", "y"))
    cost_prices.clear_cache()
    assert client.get(reverse("api_cost_pump", args=[pump.pk])).json() == before


def test_search_and_group(client, pump):
    for q in ("allen m10", "socket head cap m10", "allen socket m10"):        # plain, technical and both
        assert [row["plain_name"] for row in rows_of(client, q=q)["rows"]] == ["Screw M10 x 30 mm"]
    assert client.get(reverse("api_cost_price_list"), {"group": "material"}).status_code == 400
    reply = rows_of(client, q="bearing 6206")
    assert [row["name"] for row in reply["rows"]] == ["Deep-groove ball bearing 6206"]
    assert [g["count"] for g in reply["groups"]] == [1, 0, 0]
    reply = rows_of(client, q="sus304", group="material_rate")
    assert {row["group"] for row in reply["rows"]} == {"material_rate"} and reply["counts"]["all"] == 3
    assert client.get(reverse("api_cost_price_list"), {"group": "x"}).status_code == 400


def test_only_staff(client, user, pump):
    pk = entry("oil_seal").pk
    client.logout()
    assert client.get(url("bought", pk)).status_code == 401
    client.force_login(user)
    assert client.get(reverse("api_cost_price_list")).status_code == client.get(url("bought", pk)).status_code == 403
    assert send(client, "bought", pk, updated_at=None, price=1).status_code == 403
    assert entry("oil_seal").price == 146 and not PriceChange.objects.exists()


def test_a_changed_bought_price_reaches_the_pump_and_the_history(client, staff, pump):
    pk = entry("bearing_6206").pk
    before = client.get(reverse("api_cost_pump", args=[pump.pk])).json()
    reply = send(client, "bought", pk, updated_at=None, price=430.004, confirmed=True, note=" Supplier\nquote ").json()
    assert (reply["row"]["price"], reply["row"]["status_name"], reply["row"]["updated_by"], reply["row"]["note"]) == \
        (430, "Confirmed price", "boss", "Supplier quote")
    line = reply["history"][0]
    assert (line["old_price"], line["new_price"], line["old_status"], line["new_status"], line["by"], line["note"]) == \
        (421, 430, "market", "confirmed", "boss", "Supplier quote")
    after = client.get(reverse("api_cost_pump", args=[pump.pk])).json()
    assert after["totals"]["per_pump"] == pytest.approx(before["totals"]["per_pump"] + 18)      # 2 x 9
    assert [row["price"]["label"] for row in after["parts"][2:4]] == ["Confirmed price", "Your price"]
    assert after["totals"]["prices"]["confirmed"] == 1
    assert after["parts"][0]["unit_cost"] == before["parts"][0]["unit_cost"]
    assert client.get(url("bought", pk)).json() == reply
    row = entry("bearing_6206")
    assert (row.price, row.market_price, row.updated_by) == (Decimal("430.00"), Decimal("421.00"), staff)


def test_the_same_value_writes_nothing_and_an_old_page_is_refused(client, pump):
    pk = entry("oil_seal").pk
    assert send(client, "bought", pk, updated_at=None, price=146, confirmed=False, note="").status_code == 200
    assert not PriceChange.objects.exists() and entry("oil_seal").updated_at is None
    first = send(client, "bought", pk, updated_at=None, price=150).json()["row"]
    late = send(client, "bought", pk, updated_at=None, price=160)
    assert late.status_code == 409 and "Somebody else" in late.json()["detail"]
    assert entry("oil_seal").price == 150 and PriceChange.objects.count() == 1
    noted = send(client, "bought", pk, updated_at=first["updated_at"], note="Asked for a quote").json()
    assert (noted["row"]["price"], noted["row"]["status"], len(noted["history"])) == (150, "to_confirm", 2)


@pytest.mark.parametrize("data", [
    {}, {"updated_at": None}, {"price": 5}, {"updated_at": None, "price": None}, {"updated_at": None, "price": 0},
    {"updated_at": None, "price": -1}, {"updated_at": None, "price": "x"}, {"updated_at": None, "price": True},
    {"updated_at": None, "price": 0.001}, {"updated_at": None, "price": 2_000_000_000}, {"updated_at": None, "price": 10 ** 400},
    {"updated_at": None, "price": float("inf")}, {"updated_at": None, "confirmed": "yes"}, {"updated_at": None, "confirmed": None},
    {"updated_at": None, "note": 5}, {"updated_at": None, "note": "x" * 301}, {"updated_at": "soon", "price": 5},
    {"updated_at": "2026-13-45T00:00:00Z", "price": 5}, {"updated_at": 5, "price": 5}])
def test_a_wrong_value_is_refused(client, pump, data):
    assert send(client, "bought", entry("oil_seal").pk, **data).status_code == 400
    assert not PriceChange.objects.exists()


def test_no_such_price(client, pump):
    inside, machine = entry("sus304_bar").pk, entry("rate_vmc").pk      # shown inside a rate's row, not on their own
    history_only = MaterialRate.objects.create(grade="SUS304", form="", density_g_cm3=7.93, inr_per_kg=310,
                                               rate_date="2026-12-01", source="old").pk
    for group, pk in (("bought", 999999), ("x", 1), ("material", inside), ("bought", machine), ("material_rate", history_only)):
        assert client.get(url(group, pk)).status_code == 404
        assert send(client, group, pk, updated_at=None, price=5).status_code == 404
    assert client.post(url("bought", inside), data="[]", content_type="application/json").status_code == 400
    assert client.delete(url("bought", inside)).status_code == 405


def test_a_material_rate_changed_by_staff_is_the_company_rate_and_goes_back_to_the_market(client, pump, tmp_path):
    rate = MaterialRate.objects.get(grade="FC200", form="casting")
    before = client.get(reverse("api_cost_pump", args=[pump.pk])).json()
    row = send(client, "material_rate", rate.pk, updated_at=None, price=100).json()["row"]
    assert (row["price"], row["market_price"], row["status"], row["changed"], row["source"]) == (100, 80, "to_confirm", True, None)
    price = cost_api._current_rates().price("FC200", "casting")
    assert (price["inr"], price["kind"], price["label"]) == (100, "company", "Company rate")
    after = client.get(reverse("api_cost_pump", args=[pump.pk])).json()
    assert after["totals"]["material"] > before["totals"]["material"]
    assert after["parts"][4]["unit_cost"] == before["parts"][4]["unit_cost"]          # its own typed price
    seed(tmp_path)                                                                    # the seed never takes it back
    assert cost_api._current_rates().price("FC200", "casting")["inr"] == 100
    row = send(client, "material_rate", rate.pk, updated_at=row["updated_at"], price=80).json()["row"]
    assert (row["status"], row["changed"]) == ("market", False) and row["source"]
    assert client.get(reverse("api_cost_pump", args=[pump.pk])).json() == before
    row = send(client, "material_rate", rate.pk, updated_at=row["updated_at"], confirmed=True).json()["row"]
    assert row["status"] == "confirmed" and row["price"] == 80
    assert cost_api._current_rates().price("FC200", "casting")["label"] == "Company rate"


def test_one_form_of_a_material_changes_only_that_form(client, pump):
    def prices():
        rates = cost_api._current_rates()
        return [rates.price("SUS304", form)["inr"] for form in ("", "casting", "bar", "plate")]
    assert prices() == [380, 380, 202, 215]
    bar = MaterialRate.objects.get(grade="SUS304", form="bar")
    send(client, "material_rate", bar.pk, updated_at=None, price=250)
    assert prices() == [380, 380, 250, 215]


def test_a_machine_rate_changed_by_staff_stays_after_the_seed(client, pump, tmp_path):
    op = CostOperation.objects.get(route=CostRoute.objects.get(part_family="Shaft"), seq=20)
    before = client.get(reverse("api_cost_pump", args=[pump.pk])).json()["parts"]
    row = send(client, "machine_rate", op.pk, updated_at=None, price=1000, confirmed=True).json()["row"]
    assert (row["price"], row["status"], row["changed"], row["unit"], row["used_in"]) == (1000, "confirmed", True, "INR/hour", 2)
    after = client.get(reverse("api_cost_pump", args=[pump.pk])).json()["parts"]
    assert after[1]["unit_cost"] == pytest.approx(before[1]["unit_cost"] + 300 * (45 / 20 + 8) / 60, abs=0.02)
    assert after[0]["unit_cost"] == before[0]["unit_cost"]
    seed(tmp_path)
    op.refresh_from_db()
    assert op.hourly_rate_inr == 1000


def test_the_use_is_not_known_when_the_bought_items_can_not_be_read(client, pump, monkeypatch):
    monkeypatch.setattr(cost_pump, "_purchased", lambda: [])
    rows = rows_of(client)["rows"]
    assert {row["used_in"] for row in rows if row["group"] == "bought"} == {None}
    assert all(row["used_in"] is not None for row in rows if row["group"] != "bought")


def test_the_operations_say_who_set_their_rate(client, pump):
    def said():
        part = client.get(reverse("api_cost_pump_part", args=[pump.pk, 2])).json()["estimate"]["operations"]
        body = {"part_id": CadPart.objects.get(product_code="RM0002").pk, "batch_qty": 20}
        single = client.post(reverse("api_cost_estimate"), data=json.dumps(body), content_type="application/json").json()["operations"]
        route = next(r for r in client.get(reverse("api_cost_options")).json()["routes"] if r["route_id"] == op.route_id)["operations"]
        shown = [[(row["rate_status"], row["rate_label"], row["rate_list"]) for row in rows] for rows in (part, single, route)]
        assert shown[0] == shown[1] == shown[2] and shown[0][1][2] == {"group": "machine_rate", "id": op.pk}
        return [row[:2] for row in shown[0]]

    def change(**data):
        now = price_list.detail("machine_rate", op.pk)["row"]["updated_at"]
        assert send(client, "machine_rate", op.pk, updated_at=now, **data).status_code == 200
    op = CostOperation.objects.get(route__part_family="Shaft", seq=20)
    ours = ("ours", "Our rate, to be confirmed")
    assert said() == [ours] * 3
    change(note="Asked")            # a note alone sets no rate
    assert said() == [ours] * 3
    change(price=720)
    assert said() == [ours, ("listed", "Price list"), ours]
    change(confirmed=True)
    assert said() == [ours, ("confirmed", "Confirmed price"), ours]
    change(price=700)               # the rate it had
    assert said() == [ours] * 3


def test_a_price_names_its_row_of_the_list(client, pump):
    def lists():
        return [row["price"]["list"] for row in client.get(reverse("api_cost_pump", args=[pump.pk])).json()["parts"]]
    iron = MaterialRate.objects.get(grade="FC200", form="casting").pk
    steel = MaterialRate.objects.get(grade="SUS304", form="casting").pk
    bearing = entry("bearing_6206").pk
    found = [{"group": "material_rate", "id": steel}, {"group": "material_rate", "id": iron}, {"group": "bought", "id": bearing}, None, None]
    assert lists() == found
    for group, pk in (("material_rate", iron), ("bought", bearing)):        # changed and confirmed: still the same row
        send(client, group, pk, updated_at=None, price=99, confirmed=True)
    assert lists() == found
    assert all(client.get(url(ref["group"], ref["id"])).status_code == 200 for ref in found if ref)
    assert cost_pump.recorded_price(5)["list"] is None
    assert cost_prices.pole_prices("Electric motor 7.5 kW")["2"]["list"] == {"group": "bought", "id": entry("motor_7k5_2p").pk}
