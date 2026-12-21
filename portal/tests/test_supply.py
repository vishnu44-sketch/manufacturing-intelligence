"""Supply paths (15-Dec): portal/supply.overview on the SIMULATED purchasing records (18-Dec: the /api/supply views
were removed; manage.py validate_thread runs the overview's checks).

- the data is the generator's own output (ml/supply_demo.py build() on the small fake inputs of
  test_supply_demo.py) plus its item master, suppliers and supplier lots, in a throwaway SQLite copy (the module's
  own SQL, %s -> ?); the real MySQL is never used
- missing tables -> ready false with the command; MySQL down -> Unavailable
- the overview per path against sums made here from the tables; vendor-held stock; invoices and three-way-match
  differences; every reconciliation check holds on the generated data and a broken row shows in its check

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_supply.py -q -p no:cacheprovider
"""
import copy

import pytest

from ml import supply_demo as demo
from portal import supply
from portal.rag import warehouse
from portal.tests.test_bom import SqliteWarehouse
from portal.tests.test_supply_demo import SUPPLIERS, _inputs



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


def _ok():
    return supply.overview()


def _check(body, key):
    return next(c for c in body["checks"] if c["key"] == key)


def test_without_the_supply_tables_it_says_so_never_an_error(mysql_copy, tables):
    mysql_copy({"sim_items": tables["sim_items"]})
    body = _ok()
    assert body["ready"] is False and body["synthetic"] is True
    assert body["not_ready"]["command"] == "python ml/supply_demo.py"
    assert "sim_purchase_order_lines" in body["not_ready"]["missing_tables"]
    assert body["paths"] == []


def test_mysql_down_is_unavailable(monkeypatch):
    supply.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    with pytest.raises(supply.Unavailable):
        _ok()


def test_the_overview_per_path(mysql_copy, tables):
    mysql_copy()
    body = _ok()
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


def test_every_check_holds_and_a_broken_row_shows_in_its_check(mysql_copy):
    mysql_copy()
    body = _ok()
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
    failed = {c["key"] for c in _ok()["checks"] if not c["ok"]}
    assert {"osp_balance", "vendor_stock", "lot_accepted", "osp_moves", "three_way_match"} <= failed
    # without sim_material_lots the lot check is not made (ok None), the rest still is
    mysql_copy(drop=("sim_material_lots",))
    body = _ok()
    assert body["lots_table"] is False and _check(body, "lot_accepted")["ok"] is None
    assert _check(body, "one_path_per_lot")["ok"] is True and _check(body, "one_path_per_lot")["checked"] > 0
