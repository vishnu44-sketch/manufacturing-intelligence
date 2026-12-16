"""Supply paths (15-Dec): the read-only API of portal/supply.py + supply_api.py on the SIMULATED purchasing records.

- the data is the generator's own output (ml/supply_demo.py build() on the small fake inputs of
  test_supply_demo.py) plus its item master, suppliers and supplier lots, in a throwaway SQLite copy (the module's
  own SQL, %s -> ?); the real MySQL is never used
- sign-in, GET only; missing tables -> ready false with the command; MySQL down -> 503; bad values -> 400; unknown
  lot / order -> 404
- the overview per path against sums made here from the tables; vendor-held stock; invoices and three-way-match
  differences; every reconciliation check holds on the generated data and a broken row shows in its check
- the orders list with its filters; the chain of one lot (Buy, outside process, direct) and of an open order, with
  owner and location at each step; one example per path

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_supply_api.py -q -p no:cacheprovider
"""
import copy

import pytest

from ml import supply_demo as demo
from portal import supply
from portal.rag import warehouse
from portal.tests.test_bom_api import SqliteWarehouse
from portal.tests.test_supply_demo import SUPPLIERS, _inputs
from portal.tests.test_views_ask import api_get, api_post

ENDPOINTS = ("api_supply", "api_supply_orders", "api_supply_lot", "api_supply_examples")
BUY, OSP, DIRECT = demo.BUY, demo.BUY_OSP, demo.BUY_DIRECT


@pytest.fixture(scope="module")
def tables():
    inputs = _inputs()
    built = demo.build(inputs)
    lots = [{**lot, "owner": "SS Manufacturing", "location_code": "RM-STORE"} for lot in inputs["lots"]]
    return {**built, "sim_items": inputs["items"], "sim_suppliers": SUPPLIERS, "sim_material_lots": lots}


@pytest.fixture
def mysql_copy(monkeypatch, tables):
    supply.clear_cache()
    monkeypatch.setattr(supply, "CACHE_SECONDS", 0)

    def install(only=None, change=None, drop=()):
        data = copy.deepcopy(tables) if only is None else only
        for name in drop:
            data.pop(name)
        if change:
            change(data)
        fake = SqliteWarehouse(data)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    yield install
    supply.clear_cache()


def _get(client, name="api_supply", **data):
    r = api_get(client, name, data=data)
    return r


def _ok(client, name="api_supply", **data):
    r = _get(client, name, **data)
    assert r.status_code == 200, r.json()
    return r.json()


def _check(body, key):
    return next(c for c in body["checks"] if c["key"] == key)


def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, mysql_copy):
    mysql_copy()
    for name in ENDPOINTS:
        assert api_get(client, name, data={"lot": "LOT-RM0006-001"}).status_code == 401
    client.force_login(user)
    for name in ENDPOINTS:
        assert api_post(client, name, {}).status_code == 405


def test_without_the_supply_tables_it_says_so_never_a_500(client, user, mysql_copy, tables):
    client.force_login(user)
    mysql_copy({"sim_items": tables["sim_items"]})
    for name in ENDPOINTS:
        r = _get(client, name, lot="LOT-RM0006-001")
        body = r.json()
        assert r.status_code == 200 and body["ready"] is False and body["synthetic"] is True, name
        assert body["not_ready"]["command"] == "python ml/supply_demo.py"
        assert "sim_purchase_order_lines" in body["not_ready"]["missing_tables"]
    assert _ok(client)["paths"] == [] and _ok(client, "api_supply_lot", lot="LOT-RM0006-001")["steps"] == []


def test_mysql_down_is_a_503(client, user, monkeypatch):
    supply.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    for name in ENDPOINTS:
        r = _get(client, name, lot="LOT-RM0006-001")
        assert r.status_code == 503 and r.json()["error"] == supply.MYSQL_DOWN


def test_bad_values_are_400_and_unknown_ones_404(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    assert _get(client, "api_supply_orders", path="air").json()["error"] == supply.BAD_PATH
    assert _get(client, "api_supply_orders", status="maybe").status_code == 400
    assert _get(client, "api_supply_orders", q="x' OR 1=1; --").status_code == 400
    for data in ({}, {"lot": "x' OR 1=1"}, {"osp": "OSP-ABC"}, {"lot": "FL-TP-0001"}):
        assert _get(client, "api_supply_lot", **data).status_code == 400, data
    r = _get(client, "api_supply_lot", lot="LOT-NOPE-001")
    assert r.status_code == 404 and "LOT-NOPE-001" in r.json()["error"]
    assert _get(client, "api_supply_lot", osp="OSP-99999").status_code == 404


def test_the_overview_per_path(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client)
    assert body["ready"] is True and body["synthetic"] is True and body["lots_table"] is True
    lines = tables["sim_purchase_order_lines"]
    osps = tables["sim_outside_process_orders"]
    invoices = tables["sim_supplier_invoices"]
    paths = {p["key"]: p for p in body["paths"]}
    assert list(paths) == ["buy", "outside_process", "direct"]
    for key, name in supply.PATHS.items():
        p = paths[key]
        mat = [r for r in lines if r["po_kind"] == "Material" and r["supply_policy"] == name]
        assert p["material_po_lines"] == len(mat) and p["lots"] == sum(1 for r in mat if r["lot_no"])
        assert p["ordered_qty"] == pytest.approx(sum(r["ordered_qty"] for r in mat))
        mine = [o for o in osps if (key == "outside_process" and o["vendor_id"] == "SUB01")
                or (key == "direct" and o["vendor_id"] == "SUB02")]
        assert p["osp"]["orders"] == len(mine)
        assert p["osp"]["sent_qty"] == pytest.approx(p["osp"]["returned_qty"] + p["osp"]["loss_qty"]
                                                     + p["osp"]["held_qty"])
        assert p["delivered_qty"] == pytest.approx(p["accepted_qty"] + p["rejections"]["qty"])
    assert paths["buy"]["osp"]["orders"] == 0 and paths["buy"]["subcontractor"] is None
    assert paths["outside_process"]["subcontractor"]["service"] == "Stress relieving"
    assert paths["direct"]["subcontractor"]["service"] == "Annealing"
    assert paths["direct"]["rejections"]["receipts"] == 0           # counted at the subcontractor, not rejected
    assert paths["outside_process"]["osp"]["open"] == 2 and paths["direct"]["osp"]["open"] == 2
    held = body["vendor_held"]
    assert len(held) == 4 and all(h["agrees"] and h["held_from_moves"] > 0 for h in held)
    assert {h["vendor_id"] for h in held} == {"SUB01", "SUB02"}
    assert body["invoices"]["count"] == len(invoices)
    assert body["invoices"]["amount_inr"] == pytest.approx(sum(i["amount_inr"] for i in invoices), abs=0.05)
    assert sum(p["invoices"]["amount_inr"] for p in paths.values()) == pytest.approx(body["invoices"]["amount_inr"],
                                                                                    abs=0.05)
    noted = [i for i in invoices if i["match_note"]]
    assert body["match_exceptions"]["count"] == len(noted) == body["invoices"]["explained"]
    assert all(row["match_note"] for row in body["match_exceptions"]["rows"])
    assert body["totals"]["open_osp_orders"] == 4 and body["as_of"] <= "2026-10-31"


def test_every_check_holds_and_a_broken_row_shows_in_its_check(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = _ok(client)
    assert {c["key"] for c in body["checks"]} == set(supply.CHECK_LABELS)
    assert [c["key"] for c in body["checks"] if c["ok"] is not True] == []

    def broken(t):
        open_ = next(o for o in t["sim_outside_process_orders"] if o["status"] == "At vendor")
        open_["held_qty"] -= 3                                               # sent != returned + loss + held
        g = next(g for g in t["sim_goods_receipts"] if g["creates_lot"] == "Y")
        g["accepted_qty"] += 1
        g["delivered_qty"] += 1                                              # lot qty no longer = accepted
        t["sim_vendor_stock_moves"] = [m for m in t["sim_vendor_stock_moves"] if m["move_type"] != "Loss at vendor"]
        i = t["sim_supplier_invoices"][0]
        i["amount_inr"] += 10
    mysql_copy(change=broken)
    failed = {c["key"] for c in _ok(client)["checks"] if not c["ok"]}
    assert {"osp_balance", "vendor_stock", "lot_accepted", "osp_moves", "three_way_match"} <= failed
    # without sim_material_lots the lot check is not made (ok None), the rest still is
    mysql_copy(drop=("sim_material_lots",))
    body = _ok(client)
    assert body["lots_table"] is False and _check(body, "lot_accepted")["ok"] is None
    assert _check(body, "one_path_per_lot")["ok"] is True and _check(body, "one_path_per_lot")["checked"] > 0


def test_the_orders_list_and_its_filters(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_supply_orders", path="outside_process", status="open")
    assert body["filters"] == {"path": "outside_process", "status": "open", "q": ""}
    assert body["osp_orders"]["total"] == 2 and all(o["status"] == "At vendor" and o["current_location"] == "SUB01"
                                                    for o in body["osp_orders"]["rows"])
    assert all(r["supply_policy"] == OSP for r in body["po_lines"]["rows"])
    assert {r["po_kind"] for r in body["po_lines"]["rows"]} == {"Material", "Outside processing service"}
    everything = _ok(client, "api_supply_orders")
    assert everything["po_lines"]["total"] == len(tables["sim_purchase_order_lines"])
    assert everything["po_lines"]["shown"] == min(supply.LIST_LIMIT, everything["po_lines"]["total"])
    dates = [r["order_date"] for r in everything["po_lines"]["rows"]]
    assert dates == sorted(dates, reverse=True)                                # newest first
    one = _ok(client, "api_supply_orders", q="lot-rm0002-001")
    assert sorted((r["lot_no"], r["po_kind"]) for r in one["po_lines"]["rows"]) == [
        ("LOT-RM0002-001", "Material"), ("LOT-RM0002-001", "Outside processing service")]
    assert [o["lot_no"] for o in one["osp_orders"]["rows"]] == ["LOT-RM0002-001"]
    assert _ok(client, "api_supply_orders", path="Buy", status="closed")["osp_orders"]["total"] == 0


def _steps(body, kind):
    return [s for s in body["steps"] if s["step"] == kind]


def test_the_chain_of_a_lot_on_each_path_with_owner_and_location(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    examples = _ok(client, "api_supply_examples")
    assert [e["key"] for e in examples["examples"]] == ["buy", "outside_process", "direct"]
    assert [e["key"] for e in examples["open_examples"]] == ["outside_process", "direct"]
    for e in examples["examples"]:
        chain = e["chain"]
        assert chain["path"] == e["path"] and chain["open"] is False
        assert all(c["ok"] for c in chain["checks"]), chain["checks"]
        assert chain["current"]["owner"] == "SS Manufacturing" and chain["current"]["location"] == "RM-STORE"
        assert chain["current"]["qty"] == chain["lot"]["received_qty"]
        assert chain["steps"][0]["step"] == "Purchase order (material)"
        times = [s["at"] for s in chain["steps"]]
        assert times == sorted(times)
        again = _ok(client, "api_supply_lot", lot=chain["lot"]["lot_no"].lower())
        assert again["steps"] == chain["steps"]
    buy, osp, direct = (e["chain"] for e in examples["examples"])
    delivery = _steps(buy, "Supplier delivery to us")[0]
    assert (delivery["owner_before"], delivery["owner"], delivery["location"]) == (
        buy["po_line"]["vendor_id"], "SS Manufacturing", "SS Manufacturing stores")
    assert len(buy["invoices"]) == 1 and buy["osp"] is None
    if buy["receipts"][0]["rejected_qty"]:
        rtv = _steps(buy, "Rejected - returned to supplier")[0]
        assert rtv["owner"] == rtv["location"] == buy["po_line"]["vendor_id"]
    assert [s["location"] for s in _steps(osp, "Dispatch to vendor")] == ["SUB01"]
    assert _steps(osp, "Return from vendor")[0]["location"] == "SS Manufacturing stores"
    assert {i["invoice_kind"] for i in osp["invoices"]} == {"Material", "Service"}
    arrival = _steps(direct, "Supplier delivery to subcontractor")[0]
    assert (arrival["owner"], arrival["location"]) == ("SS Manufacturing", "SUB02")     # ours at the vendor
    assert not _steps(direct, "Dispatch to vendor") and direct["osp"]["osp_path"] == "Direct delivery"
    # an open order: still at the vendor, not a lot yet, no service invoice
    for e in examples["open_examples"]:
        chain = e["chain"]
        assert chain["open"] is True and chain["lot"] is None and chain["request"]["lot"] is None
        assert chain["current"]["location"] == chain["osp"]["vendor_id"] and chain["current"]["owner"] == "SS Manufacturing"
        assert chain["current"]["qty"] == chain["osp"]["held_qty"] > 0
        assert [i["invoice_kind"] for i in chain["invoices"]] == ["Material"]
        same = _ok(client, "api_supply_lot", osp=chain["osp"]["osp_no"])
        assert same["current"] == chain["current"]
