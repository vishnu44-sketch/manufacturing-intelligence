"""BOM replies (15-Dec): portal/bom.py on the SYNTHETIC BOM demo (18-Dec: its /api/bom views were removed; the Product
Lifecycle page and the Knowledge graph call bom.explosion / bom.products directly).

- the data is the generator's own output (ml/bom_demo.py build() on the small item master of test_materials.py, the
  six pilot products) in a throwaway SQLite copy (the module's own SQL, %s -> ?); a few hand-made production records
  for the instances; the real MySQL is never used
- missing tables / columns -> ready false with the command (never an error); MySQL down -> Unavailable;
  values that cannot be one -> BadRequest; unknown product / order -> NotFound
- FG00849: the three counts, the trees, every revision with the proposed one marked not used, the proposed revision
  never in the explosion (also when it would be effective), qty scaling, unit conversion and a unit without one,
  the raw-material requirements from the MBOM, the sourcing paths, the reconciliation checks, an order's frozen lines
- 18-Dec (speed): explosion() reads only the product's tree (every BOM read has a WHERE; the other pump's BOM is
  not read) and gives the same reply as the whole-table read; an order finds its product; products() reads
  no BOM lines

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_bom.py -q -p no:cacheprovider
"""
import copy
import datetime
import math
import re
import sqlite3

import pytest

from ml import bom_demo
from portal import bom
from portal.rag import warehouse
from portal.tests.test_materials import SALES, STOCK_DATE, _products

D = datetime.date
DT = datetime.datetime
PRODUCT = "FG00849"


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


class SqliteWarehouse:
    """warehouse.run_select_params on SQLite: the module's own SQL (%s -> ?); information_schema answered from the
    tables loaded."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        self.columns = {}
        for name, rows in tables.items():
            columns = sorted(set().union(*(row.keys() for row in rows))) if rows else ["empty"]
            self.columns[name] = columns
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})",
                                  [[_iso(row.get(c)) for c in columns] for row in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema.columns" in sql:
            return {"columns": ["table_name", "name"],
                    "rows": [[t, c] for t in params[1:] for c in self.columns.get(t, ())], "truncated": False}
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()[:max_rows]],
                "truncated": False}


@pytest.fixture(scope="module")
def dataset():
    tables = bom_demo.build(_products(), SALES, STOCK_DATE, bom_demo.PILOT_CODES)
    tables.pop("_summary")
    return tables


SUBCONTRACTORS = [
    {"vendor_id": "SUB01", "vendor_name": "Synthetic Heat Treater 01 - stress relief", "service": "Stress relieving",
     "supply_policy": "Buy + outside process", "osp_path": "Our material", "turnaround_days_min": 4,
     "turnaround_days_max": 8},
    {"vendor_id": "SUB02", "vendor_name": "Synthetic Heat Treater 02 - annealing", "service": "Annealing",
     "supply_policy": "Buy, direct to subcontractor", "osp_path": "Direct delivery", "turnaround_days_min": 5,
     "turnaround_days_max": 9}]


def _production(dataset):
    """One FG00849 order tree (finished, pump head, one machined part), its frozen lines (= MBOM-FG00849-A x 10),
    3 serials and 4 as-built lines; one order of another product."""
    def order(no, level, item, top, bom_id, qty):
        return {"order_no": no, "order_level": level, "item_code": item, "top_order_no": top, "bom_id": bom_id,
                "planned_qty": qty, "good_qty": qty, "order_date": D(2024, 5, 10)}
    mc = next(r["component_item_code"] for r in dataset["sim_mbom_lines"] if r["bom_id"] == "MBOM-SA-TPH-123L-A"
              and r["component_item_code"].startswith("MC-"))
    orders = [order("PO-TP-0001", "Finished product", PRODUCT, "PO-TP-0001", "MBOM-FG00849-A", 10),
              order("PO-TP-0001-SA", "Subassembly", "SA-TPH-123L", "PO-TP-0001", "MBOM-SA-TPH-123L-A", 10),
              order("PO-TP-0001-RT", "Machined component", mc, "PO-TP-0001", f"MBOM-{mc}-A", 10),
              order("PO-TP-0002", "Finished product", "FG01241", "PO-TP-0002", "MBOM-FG01241-A", 5)]
    frozen = [{"order_no": "PO-TP-0001", "bom_id": "MBOM-FG00849-A", "line_no": r["line_no"],
               "component_item_code": r["component_item_code"], "qty_per": r["qty_per"], "scrap_pct": r["scrap_pct"],
               "gross_qty_per": r["gross_qty_per"], "uom": r["uom"], "planned_qty": 10,
               "required_qty": round(10 * r["gross_qty_per"], 4)}
              for r in dataset["sim_mbom_lines"] if r["bom_id"] == "MBOM-FG00849-A"]
    serials = [{"serial_no": f"SN-TP-0001-00{n}", "order_no": "PO-TP-0001", "item_code": PRODUCT,
                "status": "Scrapped" if n == 3 else "Released"} for n in (1, 2, 3)]
    as_built = [{"serial_no": "SN-TP-0001-001", "line": n, "component_item_code": "X", "qty": 1} for n in (1, 2, 3)]
    as_built.append({"serial_no": "SN-TP-0001-002", "line": 1, "component_item_code": "X", "qty": 1})
    return {"sim_production_orders": orders, "sim_order_requirements": frozen, "sim_serials": serials,
            "sim_as_built_lines": as_built}


@pytest.fixture
def mysql_copy(monkeypatch, dataset):
    """install() = the BOM demo + subcontractors + the production records; install(tables) = only those;
    install(change=fn) = a deep copy changed by fn(tables) first."""
    bom.clear_cache()
    monkeypatch.setattr(bom, "CACHE_SECONDS", 0)
    monkeypatch.setattr(bom, "today", lambda: D(2026, 12, 15))

    def install(tables=None, change=None):
        if tables is None:
            tables = {**copy.deepcopy(dataset), "sim_subcontractors": SUBCONTRACTORS, **_production(dataset)}
            if change:
                change(tables)
        fake = SqliteWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    yield install
    bom.clear_cache()


class _Reply:
    """A reply and the status the removed /api/bom views gave it (400 bad value, 404 unknown, 503 MySQL down)."""

    def __init__(self, status_code, body):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


def _get(name="explosion", **data):
    """bom.explosion(product, date, qty, order) or bom.products(q), the errors as their status."""
    try:
        if name == "products":
            return _Reply(200, bom.products(data.get("q", "")))
        return _Reply(200, bom.explosion(data.get("product", ""), data.get("date", ""), data.get("qty", ""),
                                         data.get("order", "")))
    except bom.BadRequest as exc:
        return _Reply(400, {"error": str(exc)})
    except bom.NotFound as exc:
        return _Reply(404, {"error": str(exc)})
    except bom.Unavailable:
        return _Reply(503, {"error": bom.MYSQL_DOWN})


def _bom(**data):
    r = _get(**{"product": PRODUCT, **data})
    assert r.status_code == 200, r.json()
    return r.json()


def _check(body, key):
    return next(c for c in body["checks"] if c["key"] == key)


def _comp(body, code):
    return next((c for c in body["explosion"]["components"] if c["item_code"] == code), None)


# ---------- access, readiness, errors ----------

def test_without_the_bom_tables_it_says_what_is_missing_never_an_error(mysql_copy, dataset):
    mysql_copy({"sim_items": dataset["sim_items"]})
    for name in ("explosion", "products"):
        r = _get(name, product=PRODUCT)
        body = r.json()
        assert r.status_code == 200 and body["ready"] is False and body["synthetic"] is True
        assert body["not_ready"]["command"] == "python ml/bom_demo.py"
        assert "sim_bom_headers" in body["not_ready"]["missing_tables"]
    assert _get().json().get("explosion") is None
    # tables made before 15-Dec: no approval columns -> not ready, the columns named
    old = {**copy.deepcopy(dataset)}
    for row in old["sim_bom_headers"]:
        for key in ("approval_status", "approved_by", "approved_at", "change_no"):
            row.pop(key)
    mysql_copy(old)
    body = _get(product=PRODUCT).json()
    assert body["ready"] is False and "sim_bom_headers.approval_status" in body["not_ready"]["missing_columns"]


def test_mysql_down_is_unavailable_with_a_plain_sentence(monkeypatch):
    bom.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    for name in ("explosion", "products"):
        r = _get(name, product=PRODUCT)
        assert r.status_code == 503 and r.json()["error"] == bom.MYSQL_DOWN


def test_values_that_cannot_be_one_are_bad_requests_and_unknown_ones_not_found(mysql_copy):
    fake = mysql_copy()
    for data, text in (({"product": "x' OR 1=1 --"}, bom.BAD_PRODUCT), ({}, bom.BAD_PRODUCT),
                       ({"product": PRODUCT, "qty": "0"}, bom.BAD_QTY), ({"product": PRODUCT, "qty": "-3"}, bom.BAD_QTY),
                       ({"product": PRODUCT, "qty": "lots"}, bom.BAD_QTY),
                       ({"product": PRODUCT, "date": "15-12-2026"}, bom.BAD_DATE),
                       ({"product": PRODUCT, "date": "2026-02-30"}, bom.BAD_DATE)):
        r = _get(**data)
        assert r.status_code == 400 and r.json()["error"] == text, data
    assert not any("x' OR" in str(params) for _, params in fake.calls)
    assert _get(product="RM0001").status_code == 404                  # a component, not a product
    assert _get(product="FG99999").status_code == 404
    assert _get(order="PO-TP-9999").status_code == 404
    r = _get(order="PO-TP-0001-SA")
    assert r.status_code == 400 and "finished-product order" in r.json()["error"]
    assert _get(order="PO-TP-0002", product=PRODUCT).status_code == 400   # the order makes another product
    assert _get("products", q="a;drop").status_code == 400


# ---------- FG00849 ----------

def test_the_three_counts_of_fg00849(mysql_copy):
    mysql_copy()
    body = _bom()
    assert body["ready"] is True and body["synthetic"] is True and body["product"]["product_code"] == PRODUCT
    s = body["counts"]["bom_structures"]
    # FG00849: EBOM A, B, C + MBOM A, B, C (C proposed); its pump head: EBOM + MBOM A; 4 machined parts: MBOM A
    assert (s["total"], s["ebom"], s["mbom"], s["approved"], s["proposed"]) == (12, 4, 8, 10, 2)
    levels = {row["level"]: row for row in s["by_level"]}
    assert (levels["finished"]["items"], levels["finished"]["total"], levels["finished"]["proposed"]) == (1, 6, 2)
    assert (levels["subassembly"]["items"], levels["subassembly"]["total"]) == (1, 2)
    assert (levels["machined"]["items"], levels["machined"]["total"], levels["machined"]["ebom"]) == (4, 4, 0)
    views = {v["key"]: v for v in body["counts"]["stage_views"]}
    assert list(views) == ["design_bom", "raw_material_requirements", "sourcing_requirements", "manufacturing_bom",
                           "production_order_bom", "as_built_bom"]
    assert [v["name"] for v in views.values()] == ["Design BOM", "Raw-material requirements", "Sourcing requirements",
                                                   "Manufacturing BOM", "Production-order BOM", "As-built BOM"]
    assert all(v["has_data"] for v in views.values())
    assert views["manufacturing_bom"]["rows"] == len(body["explosion"]["lines"])
    assert views["raw_material_requirements"]["rows"] == 4
    assert views["production_order_bom"]["rows"] == 7 and views["as_built_bom"]["rows"] == 4
    inst = body["counts"]["instances"]
    assert inst["production_orders"] == 3 and inst["orders_by_level"] == {"finished": 1, "subassembly": 1,
                                                                          "machined": 1}
    assert inst["serials"] == 3 and inst["serials_by_status"] == {"Released": 2, "Scrapped": 1}
    assert inst["requirement_lines"] == 7 and inst["as_built_lines"] == 4 and inst["missing_tables"] == []
    # without the production records: zero instances, the tables named, the rest the same
    mysql_copy(change=lambda t: [t.pop(n) for n in ("sim_serials", "sim_as_built_lines", "sim_order_requirements")])
    bom.clear_cache()
    body = _bom()
    inst = body["counts"]["instances"]
    assert inst["serials"] == 0 and inst["as_built_lines"] == 0 and inst["production_orders"] == 3
    assert set(inst["missing_tables"]) == {"sim_serials", "sim_as_built_lines", "sim_order_requirements"}
    assert {v["key"]: v["has_data"] for v in body["counts"]["stage_views"]}["as_built_bom"] is False


def test_trees_revisions_and_the_map(mysql_copy):
    mysql_copy()
    body = _bom(date="2026-12-15")
    assert (body["mbom"]["bom_id"], body["ebom"]["bom_id"]) == ("MBOM-FG00849-A", "EBOM-FG00849-A")
    tree = body["mbom"]["tree"]
    head = next(c for c in tree["children"] if c["item_code"] == "SA-TPH-123L")
    assert head["bom"]["bom_id"] == "MBOM-SA-TPH-123L-A" and head["supply_policy"] == "Assemble"
    machined = [c for c in head["children"] if c["item_type"] == "Machined component"]
    assert len(machined) == 4 and all(len(c["children"]) == 1 and c["children"][0]["item_type"] == "Raw stock"
                                      for c in machined)
    ebom_head = next(c for c in body["ebom"]["tree"]["children"] if c["item_code"] == "SA-TPH-123L")
    assert all(c["children"] == [] for c in ebom_head["children"])            # the design stops at the part
    assert not any(c["item_type"] in ("Raw stock", "Consumable") for c in ebom_head["children"])
    revisions = {r["bom_id"]: r for r in body["revisions"]}
    assert revisions["MBOM-FG00849-A"]["used"] is True and revisions["MBOM-FG00849-B"]["used"] is False
    c = revisions["MBOM-FG00849-C"]
    assert c["used"] is False and c["approval_status"] == "Proposed" and c["approved_by"] is None
    assert c["use_note"].startswith("Not used: proposed") and c["change_no"] == "ECN-0003" and c["change_title"]
    assert revisions["EBOM-FG00849-B"]["approved_by"] == "Design engineer (synthetic)"
    relations = {(m["mbom_bom_id"], m["component_item_code"]): m["relation"] for m in body["map"]}
    assert relations[("MBOM-FG00849-A", "SA-TPH-123L")] == "Same item"
    raw = [rel for (bom_id, code), rel in relations.items() if bom_id.startswith("MBOM-MC-")]
    assert len(raw) == 4 and set(raw) == {"Manufacturing only"}          # raw stock is not in the design
    assert relations[("MBOM-FG00849-A", "PP-CTN-L")] == "Manufacturing only"   # packaging


def test_a_proposed_revision_is_never_in_the_explosion(mysql_copy):
    mysql_copy()
    body = _bom(date="2027-05-01")             # C would be effective from 2027-04-01 if it were approved
    assert body["mbom"]["bom_id"] == "MBOM-FG00849-B" and body["ebom"]["bom_id"] == "EBOM-FG00849-B"
    assert _comp(body, "PP-CPS-L") is None and _comp(body, "PP-CPL-L")["gross_qty"] == 1
    assert _comp(body, "PP-FKM-L")["gross_qty"] == pytest.approx(2.02)            # revision B: 2 kits, 1 % scrap
    assert _check(body, "approved_only")["ok"] is True
    # even a proposed revision effective EARLY (overlapping A) is never used
    def early(tables):
        for row in tables["sim_bom_headers"]:
            if row["bom_id"] == "MBOM-FG00849-C":
                row["effective_from"] = D(2025, 1, 1)
    mysql_copy(change=early)
    body = _bom(date="2026-12-15")
    assert body["mbom"]["bom_id"] == "MBOM-FG00849-A" and _comp(body, "PP-CPS-L") is None
    # a status that is never used (no approval column value needed)
    def draft(tables):
        for row in tables["sim_bom_headers"]:
            if row["bom_id"] == "MBOM-FG00849-B":
                row["status"], row["approval_status"] = "Draft", "Approved"
    mysql_copy(change=draft)
    body = _bom(date="2027-05-01")      # A ended on 2026-12-31: no usable revision - said, never the draft
    assert body["mbom"]["bom_id"] is None and body["explosion"]["lines"] == []
    assert [i["code"] for i in body["issues"]] == ["missing_bom"] and _check(body, "components_known")["ok"] is False
    assert _bom(date="2026-12-31")["mbom"]["bom_id"] == "MBOM-FG00849-A"


def test_qty_scaling_and_the_raw_material_requirements(mysql_copy):
    mysql_copy()
    one, fifty = _bom(qty="1"), _bom(qty="50")
    assert fifty["request"]["qty"] == 50 and fifty["explosion"]["qty"] == 50
    for c in one["explosion"]["components"]:
        assert _comp(fifty, c["item_code"])["gross_qty"] == pytest.approx(50 * c["gross_qty"], rel=1e-6)
    assert fifty["explosion"]["totals"]["material_cost_inr"] == pytest.approx(
        50 * one["explosion"]["totals"]["material_cost_inr"], abs=50 * 0.005)
    assert _check(fifty, "scales_with_qty")["ok"] is True
    rows = fifty["raw_materials"]["lines"]
    assert len(rows) == 4 and {r["machined_item_code"][:7] for r in rows} == {"MC-TPCS", "MC-TPRT", "MC-TPSH",
                                                                            "MC-TPCV"}
    for r in rows:      # machined qty x (1 + scrap) of the raw line, from the MBOM; whole pieces rounded up
        assert r["required_qty"] == pytest.approx(r["machined_qty"] * r["qty_per"] * (1 + r["scrap_pct"] / 100))
        assert r["whole_pieces"] == math.ceil(round(r["required_qty"], 6))
        assert r["required_qty"] == pytest.approx(_comp(fifty, r["raw_item_code"])["gross_qty"])
    rotor = next(r for r in rows if r["machined_item_code"].startswith("MC-TPRT"))
    assert (rotor["scrap_pct"], rotor["required_qty"], rotor["whole_pieces"]) == (4.0, 52.0, 52)
    assert _check(fifty, "raw_from_mbom")["ok"] is True


def test_units_are_converted_and_a_unit_without_a_conversion_is_not_counted(mysql_copy):
    tape = "MBOM-FG00849-A"

    def grams(tables):          # the packing tape counted in KG, the BOM line in G: 80 g = 0.08 kg
        line = next(r for r in tables["sim_mbom_lines"] if r["bom_id"] == tape and r["role"] == "Packing tape")
        line.update(uom="G", qty_per=80.0, gross_qty_per=84.0)
        item = next(i for i in tables["sim_items"] if i["item_code"] == line["component_item_code"])
        item["uom"] = "KG"
    mysql_copy(change=grams)
    body = _bom(qty="10")
    row = next(r for r in body["explosion"]["lines"] if r["bom_id"] == tape and r["role"] == "Packing tape")
    assert (row["line_uom"], row["item_uom"], row["unit_factor"]) == ("G", "KG", 0.001)
    assert row["gross_qty"] == pytest.approx(10 * 80 * 1.05 * 0.001) and row["net_qty"] == pytest.approx(0.8)
    assert _check(body, "units")["ok"] is True and body["issues"] == []

    def metres(tables):         # a line in metres for an item counted in pieces: no conversion
        line = next(r for r in tables["sim_mbom_lines"] if r["bom_id"] == tape and r["role"] == "Nameplate")
        line["uom"] = "M"
    mysql_copy(change=metres)
    body = _bom(qty="10")
    assert _check(body, "units")["ok"] is False
    issue = next(i for i in body["issues"] if i["code"] == "unit_mismatch")
    assert issue["item_code"] == "PP-NPL-01" and "no conversion" in issue["text"]
    assert _comp(body, "PP-NPL-01")["gross_qty"] == 0                  # not counted - never a guess
    row = next(r for r in body["explosion"]["lines"] if r["component_item_code"] == "PP-NPL-01")
    assert row["gross_qty"] is None and row["unit_factor"] is None


def test_sourcing_is_grouped_by_supply_path(mysql_copy, dataset):
    mysql_copy()
    body = _bom(qty="20")
    paths = {p["key"]: p for p in body["sourcing"]["paths"]}
    assert list(paths) == ["buy", "outside_process", "direct"]
    osp, direct = paths["outside_process"]["lines"], paths["direct"]["lines"]
    assert [r["material"] for r in osp] == ["Casing FC200"] and [r["material"] for r in direct] == ["Shaft FC200"]
    assert (osp[0]["subcontractor_id"], osp[0]["operation"]) == ("SUB01", "Stress relieving")
    assert (direct[0]["subcontractor_id"], direct[0]["operation"]) == ("SUB02", "Annealing")
    planning = {p["item_code"]: p for p in dataset["sim_item_planning"]}
    assert osp[0]["lead_time_days"] == planning[osp[0]["item_code"]]["lead_time_days"]
    assert osp[0]["total_lead_days"] == osp[0]["lead_time_days"] + 8
    assert all(r["subcontractor_id"] is None and r["operation"] is None for r in paths["buy"]["lines"])
    bought = [c for c in body["explosion"]["components"] if c["make_or_buy"] == "Buy"]
    assert sum(p["items"] for p in paths.values()) == len(bought) == body["sourcing"]["totals"]["items"]
    assert sum(p["total_qty"] for p in paths.values()) == pytest.approx(sum(c["gross_qty"] for c in bought))
    assert "PP-MOT-0750" in {r["item_code"] for r in paths["buy"]["lines"]}
    assert _check(body, "paths_add_up")["ok"] is True
    # without the subcontractors table the operation still shows, the subcontractor does not
    mysql_copy(change=lambda t: t.pop("sim_subcontractors"))
    bom.clear_cache()
    line = next(p for p in _bom()["sourcing"]["paths"] if p["key"] == "direct")["lines"][0]
    assert (line["subcontractor_id"], line["operation"]) == (None, "Annealing")


def test_every_check_holds_on_the_generated_data_and_a_broken_one_shows(mysql_copy):
    mysql_copy()
    for date in ("2024-06-01", "2026-12-15", "2027-05-01"):
        body = _bom(date=date, qty="7")
        assert [c["key"] for c in body["checks"] if not c["ok"]] == [], date
        assert {c["key"] for c in body["checks"]} == set(bom.CHECK_LABELS) - {"order_frozen"}
        assert body["issues"] == []

    def broken(tables):
        line = next(r for r in tables["sim_mbom_lines"] if r["bom_id"] == "MBOM-FG00849-A" and r["role"] == "Carton")
        line["gross_qty_per"] = 1.5                                      # not qty x (1 + scrap %)
        tables["sim_ebom_mbom_map"] = [m for m in tables["sim_ebom_mbom_map"]
                                       if not (m["mbom_bom_id"] == "MBOM-FG00849-A" and m["mbom_line_no"] == 10)]
        item = next(i for i in tables["sim_items"] if i["item_code"] == "SA-TPH-123L")
        item["std_cost_inr"] += 5
    mysql_copy(change=broken)
    body = _bom()
    failed = {c["key"]: c for c in body["checks"] if not c["ok"]}
    assert set(failed) == {"gross_formula", "ebom_mbom_map", "cost_rollup"}
    assert "SA-TPH-123L" in failed["cost_rollup"]["detail"] and failed["gross_formula"]["problems"] == 1


def test_an_order_gives_the_qty_and_date_and_its_frozen_lines_reconcile(mysql_copy):
    mysql_copy()
    body = _get(order="PO-TP-0001").json()
    assert body["request"] == {"product": PRODUCT, "date": "2024-05-10", "qty": 10.0, "order": "PO-TP-0001"}
    order = body["order"]
    assert (order["bom_id"], order["revision"], order["planned_qty"]) == ("MBOM-FG00849-A", "A", 10)
    assert len(order["frozen_lines"]) == 7 and all(abs(f["difference"]) < 1e-6 for f in order["frozen_lines"])
    assert _check(body, "order_frozen")["ok"] is True

    def edited(tables):
        tables["sim_order_requirements"][0]["required_qty"] += 3
    mysql_copy(change=edited)
    body = _get(order="PO-TP-0001", product=PRODUCT).json()
    assert _check(body, "order_frozen")["ok"] is False and _check(body, "order_frozen")["problems"] == 1


def test_the_product_list(mysql_copy):
    mysql_copy()
    body = _get("products").json()
    assert body["ready"] is True and body["total"] == 6 and body["truncated"] is False
    product = next(p for p in body["products"] if p["product_code"] == PRODUCT)
    assert product["family_name"] == "Trochoid pump" and product["pilot"] is True
    assert product["revisions"] == {"ebom": 3, "mbom": 3, "approved": 4, "proposed": 2, "letters": ["A", "B", "C"]}
    assert product["released_revision"] == "B" and product["has_proposed"] is True
    assert {f["family_code"]: f["products"] for f in body["families"]} == {"CP": 2, "HM": 2, "TP": 2, "GC": 0, "PP": 0, "CU": 0, "YP": 0}   # 18-Dec: seven families
    found = _get("products", q="pr-123").json()
    assert [p["product_code"] for p in found["products"]] == [PRODUCT] and found["total"] == 1
    assert _get("products", q="coolant").json()["total"] == 2


def test_the_bom_tables_are_read_once_and_kept_a_while(mysql_copy, monkeypatch):
    fake = mysql_copy()
    monkeypatch.setattr(bom, "CACHE_SECONDS", 600)
    _bom()
    reads = sum(1 for sql, _ in fake.calls if "FROM sim_mbom_lines" in sql)
    _bom(qty="5")
    _get("products")
    assert reads >= 1                                   # one read per level of the product's tree
    assert sum(1 for sql, _ in fake.calls if "FROM sim_mbom_lines" in sql) == reads    # kept; the list reads no lines


# ---------- 18-Dec (speed): explosion() reads only the product's BOM tree ----------

TREE_TABLES = ("sim_items", "sim_bom_headers", "sim_ebom_lines", "sim_mbom_lines", "sim_mbom_substitutes",
               "sim_ebom_mbom_map", "sim_product_variants", "sim_item_planning")
TREE_READS = ("items", "variants", "headers", "ebom", "mbom", "substitutes", "map", "planning")


def _tree_reads(calls):
    return [(sql, params) for sql, params in calls if any(re.search(rf"\bFROM {t}\b", sql) for t in TREE_TABLES)]


def test_an_explosion_reads_only_its_products_tree(mysql_copy):
    fake = mysql_copy()
    _bom()
    reads = _tree_reads(fake.calls)
    assert reads and all(" WHERE " in sql for sql, _ in reads)          # never a whole BOM table
    assert not any(sql == bom.READS[name] for sql, _ in fake.calls for name in TREE_READS)
    asked = {p for _sql, params in reads for p in params}
    assert PRODUCT in asked and "FG01241" not in asked                   # the other pump's BOM is not read


def test_the_scoped_read_gives_the_same_reply_as_the_whole_read(mysql_copy, monkeypatch):
    mysql_copy()
    scoped = [_bom(), _bom(qty="5", date="2025-06-01"), _get(order="PO-TP-0001").json(), _bom(product="FG01241")]
    bom.clear_cache()
    monkeypatch.setattr(bom, "_data_for", lambda product: bom._data())
    whole = [_bom(), _bom(qty="5", date="2025-06-01"), _get(order="PO-TP-0001").json(), _bom(product="FG01241")]
    for a, b in zip(scoped, whole):
        assert a == b


def test_an_order_reads_its_product_from_the_order(mysql_copy):
    fake = mysql_copy()
    body = _get(order="po-tp-0001").json()
    assert body["request"]["product"] == PRODUCT
    assert (bom.ORDER_SQL, ("PO-TP-0001",)) in fake.calls
    assert "FG01241" not in {p for _sql, params in _tree_reads(fake.calls) for p in params}
    assert _get(order="PO-TP-0404").status_code == 404


def test_the_product_list_reads_no_bom_lines(mysql_copy):
    fake = mysql_copy()
    assert _get("products").json()["total"] == 6
    assert not any(re.search(r"\bFROM sim_(e|m)bom_lines\b", sql) for sql, _ in fake.calls)
