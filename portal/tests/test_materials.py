"""Material planning (10-Dec): the SYNTHETIC bill-of-materials demo of ml/bom_demo.py, the material-requirements sums
of ml/material_plan.py and the read-only API of the Material planning page (portal/materials.py, materials_api.py).

- the dataset: the same rows every time and for every scope, only real product codes, every row marked synthetic,
  BOM integrity (every component in the item master, positive quantities, valid units, a revision and effective
  dates, no loops, the item types kept apart), the design BOM and the production BOM kept apart, scrap and
  substitutes, the item-picking rule, verify() finds a broken dataset, only sim_* tables in ss_gold
- the sums: a hand-worked multi-level example with scrap, netting against stock and incoming supply, stock of a made
  item used first, the BOM revision of each month, the lot-size rule, the need-by / order-by dates, the statuses
- the API: sign-in, GET only, ready false before the data is generated, the reply shapes of the contract, the three
  scenarios, one component with the products that drive it, 400 / 404, 503 when MySQL is down - on an in-memory
  SQLite copy of the tables (the SQL is the module's own; the real MySQL is never used)

No MySQL, no AI call. Run with:  python -m pytest -q portal/tests/test_materials.py
"""
import datetime
import re
import sqlite3

import pytest

from ml import bom_demo, db, material_plan
from portal import materials
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

STOCK_DATE = datetime.date(2026, 10, 31)
D = datetime.date


def _products():
    """A small item master: the 6 pilot finished goods, 2 that are no variant, raw materials and consumables."""
    rows = []

    def add(product_id, code, description, group, category=None, amount=100.0, lead=None, minimum=10.0):
        rows.append({"product_id": product_id, "product_code": code, "product_description": description,
                     "item_group": group, "product_category": category, "amount": amount, "lead_time_days": lead,
                     "minimum_inventory_qty": minimum, "ledger_unit_cost": 77.0})

    finished = [("FG01241", "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)", "Trochoid pumps"),
                ("FG00849", "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)", "Trochoid pumps"),
                ("FG01581", "Coolant pump CP-594-3A 0.4kW (415V 50Hz)", "Coolant pumps"),
                ("FG00653", "Coolant pump CP-166-3A 7.5kW (415V 50Hz)", "Coolant pumps"),
                ("FG02485", "Hydraulic motor HM-294-3A 1.5kW (415V 50Hz)", "Hydraulic motors"),
                ("FG02344", "Hydraulic motor TX-123-2C 3.7kW (415V 50Hz)", "Hydraulic motors"),
                ("FG09001", "Trochoid pump spare kit", "Trochoid pumps"),               # no variant: left out
                ("FG09002", "Coolant pump CP-100-1B 1.5kW (415V 50Hz)", "GCI")]        # another category: left out
    for n, (code, description, category) in enumerate(finished):
        add(1000 + n, code, description, "Finished goods", category, amount=20000.0)
    raw = ["Rotor FC200 type 1", "Shaft FC200 type 2", "Cover plate SUS304 type 3", "Rotor ADC12 type 4",
           "Rotor ADC12 type 5", "Casing FC200 type 6", "Cover plate ADC12 type 7", "Rotor SPCC type 8",
           "Cover plate SUS304 type 9", "Casing ADC12 type 10", "Casing FC200 type 11", "Rotor ADC12 type 12",
           "Seal kit SUS304 type 13", "Shaft FC200 type 14", "Seal kit SUS304 type 15",
           *(f"Cast iron housing blank {n}" for n in range(16, 21))]
    for n, description in enumerate(raw, start=1):
        add(n, f"RM{n:04d}", description, "Raw material", amount=0.0 if n == 2 else 400.0 + n,
            lead=None if n % 3 == 0 else 15 + n % 2 * 15, minimum=20.0 + n)
    consumables = ["Packing tape 1", "Hydraulic oil 2", "Grease 3", "Packing tape 4", "Hydraulic oil 5",
                   "Packing tape 6", "Grease 7", "Gloves 8"]
    for n, description in enumerate(consumables, start=1):
        add(500 + n, f"CO{n:05d}", description, "Consumables", amount=90.0, lead=None if n == 3 else 15)
    return rows


SALES = {"FG01241": 20.0, "FG00849": 60.0, "FG01581": 60.0, "FG00653": 40.0, "FG02485": 110.0, "FG02344": 80.0}


def _build(codes=bom_demo.PILOT_CODES, products=None):
    tables = bom_demo.build(products or _products(), SALES, STOCK_DATE, codes)
    summary = tables.pop("_summary")
    return tables, summary


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    """The tests change their MySQL copy between requests: no plan is kept (materials.CACHE_SECONDS = 0), except in
    test_the_plan_is_kept_a_while_and_read_again_after_it."""
    materials.clear_cache()
    monkeypatch.setattr(materials, "CACHE_SECONDS", 0)
    yield
    materials.clear_cache()


@pytest.fixture(scope="module")
def dataset():
    return _build()[0]


def _by(rows, key):
    return {row[key]: row for row in rows}


# ---------- the dataset ----------

def test_the_same_rows_every_time_and_for_every_scope(dataset):
    assert _build()[0] == dataset
    # a wider scope (every product of the 3 categories) leaves the pilot's items, BOMs and stock as they are
    more = _products() + [{**_products()[0], "product_id": 1999, "product_code": "FG07777",
                           "product_description": "Trochoid pump GX-201-1B 2.2kW (415V 50Hz)"}]
    wider = _build(None, more)[0]
    assert {v["product_code"] for v in wider["sim_product_variants"]} == {*bom_demo.PILOT_CODES, "FG07777"}
    headers = _by(wider["sim_bom_headers"], "bom_id")
    assert all(headers[h["bom_id"]] == h for h in dataset["sim_bom_headers"])
    lines = {(line["bom_id"], line["line_no"]): line for line in wider["sim_mbom_lines"]}
    assert all(lines[(line["bom_id"], line["line_no"])] == line for line in dataset["sim_mbom_lines"])
    # the random draws (stock cover, an open order or not) come from the item's code alone
    cover = _by(wider["sim_stock"], "item_code")
    assert all(cover[s["item_code"]]["cover_months"] == s["cover_months"] for s in dataset["sim_stock"])
    assert ({s["item_code"] for s in dataset["sim_incoming_supply"]}
            <= {s["item_code"] for s in wider["sim_incoming_supply"]})


def test_only_real_finished_goods_that_read_like_a_variant(dataset):
    variants = _by(dataset["sim_product_variants"], "product_code")
    assert set(variants) == set(bom_demo.PILOT_CODES)
    v = variants["FG00849"]
    assert (v["family_code"], v["series"], v["frame_no"], v["suffix"], v["power_kw"], v["size_class"]) == (
        "TP", "PR", 123, "2C", 7.5, "L")
    assert [variants[c]["size_class"] for c in bom_demo.PILOT_CODES] == ["S", "L", "S", "L", "M", "L"]
    assert bom_demo.parse_variant("Trochoid pump spare kit") is None
    # a code that is missing, no variant, or of another category is left out and named - never invented
    tables, summary = _build(("FG00849", "FG09001", "FG09002", "FG00000"))
    assert [v["product_code"] for v in tables["sim_product_variants"]] == ["FG00849"]
    assert "left out" in summary[0] and all(code in summary[0] for code in ("FG09001", "FG09002", "FG00000"))
    assert bom_demo.verify(tables) == []


def test_every_generated_row_is_marked_synthetic(dataset):
    assert set(dataset) == {t.name for t in bom_demo.TABLES}
    for table in bom_demo.TABLES:
        assert dataset[table.name], table.name
        assert all(row["synthetic"] == "Y" for row in dataset[table.name]), table.name
        assert "synthetic" in table.column_names and "SYNTHETIC" in table.comment
        assert set().union(*(row.keys() for row in dataset[table.name])) <= set(table.column_names)
    items = dataset["sim_items"]
    new = [i for i in items if i["item_origin"] == "Synthetic item"]
    assert new and all("(synthetic item)" in i["description"] and i["product_id"] is None for i in new)
    assert all(i["item_code"].startswith(("SA-", "MC-", "PP-")) for i in new)
    known = {p["product_code"]: p for p in _products()}
    existing = [i for i in items if i["item_origin"] == "Existing item"]
    assert existing and all(i["description"] == known[i["item_code"]]["product_description"]
                            and i["product_id"] == known[i["item_code"]]["product_id"] for i in existing)
    assert all("Synthetic Supplier" in s["supplier_name"] for s in dataset["sim_suppliers"])


def test_bom_integrity(dataset):
    assert bom_demo.verify(dataset, known_codes={p["product_code"] for p in _products()}) == []
    items = _by(dataset["sim_items"], "item_code")
    headers = _by(dataset["sim_bom_headers"], "bom_id")
    assert len(items) == len(dataset["sim_items"])                       # one type per item code
    assert {i["item_type"] for i in items.values()} == set(bom_demo.ITEM_TYPES)   # all six kinds, kept apart
    for line in dataset["sim_ebom_lines"] + dataset["sim_mbom_lines"]:
        assert line["component_item_code"] in items and line["parent_item_code"] in items
        assert line["qty_per"] > 0
        assert line["uom"] in bom_demo.VALID_UOMS and line["uom"] == items[line["component_item_code"]]["uom"]
        header = headers[line["bom_id"]]
        assert header["revision"] and header["effective_from"] >= bom_demo.BASE_DATE
        assert header["effective_to"] is None or header["effective_to"] > header["effective_from"]
        parent, component = items[line["parent_item_code"]], items[line["component_item_code"]]
        assert component["item_type"] in bom_demo.ALLOWED_COMPONENTS[parent["item_type"]]
    # multi-level: finished product -> subassembly -> machined component -> raw stock
    boms = bom_demo.boms_of(dataset["sim_bom_headers"], dataset["sim_mbom_lines"])
    level = material_plan.levels(boms)                                   # raises on a loop
    assert all(items[code]["low_level_code"] == depth for code, depth in level.items())
    assert {items[c]["item_type"] for c, depth in level.items() if depth == 0} == {"Finished product"}
    assert max(level.values()) == 3
    assert {items[c]["item_type"] for c, depth in level.items() if depth == 3} == {"Raw stock"}
    made = {c for c, i in items.items() if i["make_or_buy"] == "Make"}
    assert made == set(boms) and not {c for c in boms if items[c]["make_or_buy"] == "Buy"}


def test_the_design_bom_and_the_production_bom_are_kept_apart(dataset):
    items = _by(dataset["sim_items"], "item_code")
    headers = _by(dataset["sim_bom_headers"], "bom_id")
    ebom, mbom = dataset["sim_ebom_lines"], dataset["sim_mbom_lines"]
    assert all(headers[line["bom_id"]]["bom_type"] == "EBOM" and line["bom_id"].startswith("EBOM-") for line in ebom)
    assert all(headers[line["bom_id"]]["bom_type"] == "MBOM" and line["bom_id"].startswith("MBOM-") for line in mbom)
    # as designed: no raw stock, no consumables, no packaging, no scrap
    assert {items[line["component_item_code"]]["item_type"] for line in ebom} == {
        "Subassembly", "Machined component", "Purchased part"}
    assert all("scrap_pct" not in line and line["role"] not in ("Carton", "Packing tape") for line in ebom)
    # what production uses: the designed lines too, plus raw stock, consumables and packaging, with scrap
    designed = {(line["parent_item_code"], line["component_item_code"]) for line in ebom}
    used = {(line["parent_item_code"], line["component_item_code"]) for line in mbom}
    assert designed < used
    extra = {items[component]["item_type"] for _, component in used - designed}
    assert extra == {"Raw stock", "Consumable", "Purchased part"}
    assert any(line["scrap_pct"] > 0 for line in mbom) and all(0 <= line["scrap_pct"] < 100 for line in mbom)
    assert all(line["gross_qty_per"] == pytest.approx(line["qty_per"] * (1 + line["scrap_pct"] / 100)) for line in mbom)
    raw_lines = [line for line in mbom if items[line["component_item_code"]]["item_type"] == "Raw stock"]
    assert raw_lines and all(items[line["parent_item_code"]]["item_type"] == "Machined component"
                             and line["scrap_pct"] > 0 for line in raw_lines)
    # substitutes: at least one, of the same item type, and flagged on its line
    substitutes = dataset["sim_mbom_substitutes"]
    assert substitutes
    flagged = {(line["bom_id"], line["line_no"]) for line in mbom if line["has_substitute"] == "Y"}
    assert flagged == {(s["bom_id"], s["line_no"]) for s in substitutes}
    assert all(items[s["substitute_item_code"]]["item_type"] == items[s["component_item_code"]]["item_type"]
               and s["substitute_item_code"] != s["component_item_code"] for s in substitutes)


def test_a_revision_has_effective_dates_and_changes_only_what_it_says(dataset):
    headers = [h for h in dataset["sim_bom_headers"] if h["parent_item_code"] == "FG00849"]
    by_id = _by(headers, "bom_id")
    # 15-Dec: revision C is a PROPOSED change of this product only (never used; test_bom_control.py has the rest)
    assert set(by_id) == {"EBOM-FG00849-A", "EBOM-FG00849-B", "MBOM-FG00849-A", "MBOM-FG00849-B",
                          "EBOM-FG00849-C", "MBOM-FG00849-C"}
    assert {h["approval_status"] for h in headers if h["revision"] != "C"} == {"Approved"}
    assert {h["approval_status"] for h in headers if h["revision"] == "C"} == {"Proposed"}
    a, b = by_id["MBOM-FG00849-A"], by_id["MBOM-FG00849-B"]
    assert (a["effective_from"], a["effective_to"], a["status"]) == (bom_demo.BASE_DATE, D(2026, 12, 31), "Superseded")
    assert (b["effective_from"], b["effective_to"], b["status"]) == (D(2027, 1, 1), None, "Released")
    lines = {(line["bom_id"], line["role"]): line["qty_per"] for line in dataset["sim_mbom_lines"]}
    changed = {role for (bom_id, role), qty in lines.items()
               if bom_id == "MBOM-FG00849-A" and lines[("MBOM-FG00849-B", role)] != qty}
    assert changed == {"Mounting fasteners"} and lines[("MBOM-FG00849-B", "Mounting fasteners")] == 2
    # a family without a later revision: one open revision A
    other = [h for h in dataset["sim_bom_headers"] if h["parent_item_code"] == "FG00653"]
    assert {(h["revision"], h["effective_to"], h["status"]) for h in other} == {("A", None, "Released")}


def test_the_item_of_a_role_is_picked_by_the_frame_number_never_by_a_similar_name(dataset):
    assert bom_demo.pick(["a", "b", "c"], 7) == "b" and bom_demo.pick(["a", "b", "c"], 7, 1) == "c"
    lines = {(line["parent_item_code"], line["role"]): line["component_item_code"] for line in dataset["sim_mbom_lines"]}
    # trochoid pump frame 123: the rotor pool is [RM0001 Rotor FC200, RM0008 Rotor SPCC] -> 123 mod 2 = 1 -> RM0008,
    # the substitute is the next one (RM0001); frame 368 -> 368 mod 2 = 0 -> RM0001
    assert lines[("SA-TPH-123L", "Rotor set")] == "MC-TPRT-RM0008"
    assert lines[("MC-TPRT-RM0008", "Raw stock of Rotor set")] == "RM0008"
    assert lines[("SA-TPH-368S", "Rotor set")] == "MC-TPRT-RM0001"
    substitutes = {s["bom_id"]: s["substitute_item_code"] for s in dataset["sim_mbom_substitutes"]}
    assert substitutes["MBOM-MC-TPRT-RM0008-A"] == "RM0001" and substitutes["MBOM-MC-TPRT-RM0001-A"] == "RM0008"
    # the housing of a hydraulic motor comes from the 5 housing blanks RM0016 - RM0020: 123 mod 5 = 3 -> RM0019
    assert lines[("FG02344", "Housing")] == "MC-HMHS-RM0019"
    # new purchased parts: the motor by the power, the bearing by the size class
    assert lines[("FG00849", "Motor")] == "PP-MOT-0750" and lines[("FG01581", "Motor")] == "PP-MOT-0040"
    assert lines[("SA-TPH-123L", "Bearing")] == "PP-BRG-L" and lines[("SA-HMR-294M", "Bearing")] == "PP-BRG-M"
    assert ("FG02344", "Motor") not in lines                    # a hydraulic motor has no electric motor
    # every template role became exactly one line of the variant
    for v in dataset["sim_product_variants"]:
        roles = [line["role"] for line in bom_demo.TEMPLATES[v["family_code"]]["lines"]]
        made = [role for (parent, role) in lines if parent in (v["product_code"], v["subassembly_code"])]
        assert sorted(made) == sorted(roles)
    assert len(dataset["sim_family_template_lines"]) == sum(len(t["lines"]) for t in bom_demo.TEMPLATES.values())


def test_planning_data_says_what_is_real_and_what_is_assumed(dataset):
    planning = _by(dataset["sim_item_planning"], "item_code")
    # RM0001: lead time 30 and minimum 21 in the item master; RM0003: no lead time -> the group median
    assert (planning["RM0001"]["lead_time_days"], planning["RM0001"]["lead_time_source"]) == (30, "Item master")
    assert planning["RM0001"]["safety_stock"] == 21.0
    assert planning["RM0001"]["safety_stock_source"] == "Item master minimum"
    assert planning["RM0003"]["lead_time_source"] == "Item group median"
    assert planning["RM0003"]["lead_time_days"] in (15, 22, 30)
    assert (planning["RM0002"]["unit_cost_inr"], planning["RM0002"]["unit_cost_source"]) == (77.0, "Stock ledger")
    motor = planning["PP-MOT-0750"]
    assert (motor["lead_time_source"], motor["unit_cost_source"], motor["supplier_id"]) == ("Assumption", "Assumption", "SUP03")
    # a made item: no supplier, its cost = the material cost of its BOM (raw stock x (1 + 4 % scrap))
    rotor = planning["MC-TPRT-RM0008"]
    assert rotor["supplier_id"] is None and rotor["unit_cost_inr"] == pytest.approx(planning["RM0008"]["unit_cost_inr"] * 1.04)
    # synthetic stock and open orders only for the new bought items; made items start with none
    items = _by(dataset["sim_items"], "item_code")
    new_bought = {c for c, i in items.items() if i["item_origin"] == "Synthetic item" and i["make_or_buy"] == "Buy"}
    assert {s["item_code"] for s in dataset["sim_stock"]} == new_bought
    assert {s["item_code"] for s in dataset["sim_incoming_supply"]} < new_bought
    assert all(s["stock_date"] == STOCK_DATE and s["on_hand_qty"] >= 0 for s in dataset["sim_stock"])
    assert all(s["order_date"] <= STOCK_DATE < s["due_date"] for s in dataset["sim_incoming_supply"])


def test_verify_finds_a_broken_dataset(dataset):
    def broken(change):
        copy = {name: [dict(row) for row in rows] for name, rows in dataset.items()}
        change(copy)
        return " | ".join(bom_demo.verify(copy))

    def no_item(t):
        t["sim_items"] = [i for i in t["sim_items"] if i["item_code"] != "PP-BRG-L"]

    def zero(t):
        t["sim_mbom_lines"][0]["qty_per"] = 0

    def unit(t):
        t["sim_mbom_lines"][0]["uom"] = "BOX"

    def unmarked(t):
        t["sim_stock"][0]["synthetic"] = "N"

    def overlap(t):
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "MBOM-FG00849-A")["effective_to"] = None

    def loop(t):
        line = next(l for l in t["sim_mbom_lines"] if l["bom_id"] == "MBOM-MC-TPRT-RM0008-A")
        line["component_item_code"] = "SA-TPH-123L"

    def raw_in_design(t):
        line = next(l for l in t["sim_ebom_lines"] if l["bom_id"] == "EBOM-FG00849-A")
        line["component_item_code"] = "RM0001"

    def not_loaded(t):
        next(i for i in t["sim_items"] if i["item_code"] == "RM0001")["item_code"] = "RM9999"

    assert "PP-BRG-L is not in the item master" in broken(no_item)
    assert "the quantity is not positive" in broken(zero)
    assert "the unit BOX" in broken(unit)
    assert "sim_stock: a row is not marked synthetic" in broken(unmarked)
    assert "revisions A and B overlap" in broken(overlap)
    assert "The BOM has a loop" in broken(loop)
    assert "cannot sit in a Finished product" in broken(raw_in_design)
    copy = {name: [dict(row) for row in rows] for name, rows in dataset.items()}
    not_loaded(copy)
    assert any("RM9999: not in dim_products" in p for p in bom_demo.verify(copy, known_codes={"RM0001"}))


def test_only_its_own_sim_tables_inside_ss_gold(dataset):
    names = [t.name for t in bom_demo.TABLES]
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == len(names)
    from ml import maintenance
    assert not set(names) & {t.name for t in maintenance.TABLES}       # never the machine tables

    class Conn:
        def __init__(self, database):
            self.database, self.statements = database, []

        def execute(self, statement):
            self.statements.append(str(statement))
            return type("R", (), {"scalar": lambda s: self.database if "DATABASE()" in str(statement) else 1})()

        def exec_driver_sql(self, statement, data):
            self.statements.append(statement)

        @property
        def connection(self):
            conn = self
            return type("Raw", (), {"cursor": lambda s: type("C", (), {
                "execute": lambda c, sql: conn.statements.append(sql), "close": lambda c: None})()})()

    class Engine:
        def __init__(self, database):
            self.conn = Conn(database)

        def begin(self):
            engine = self
            return type("Tx", (), {"__enter__": lambda s: engine.conn, "__exit__": lambda s, *a: False})()

    engine = Engine("ss_gold")
    counts = bom_demo.write_tables(dataset, engine)
    assert set(counts) == set(names)
    changed = [s for s in engine.conn.statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT"))]
    targets = [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO) `ss_gold`\.`(\w+)`", s) for s in changed]
    assert len(changed) == 3 * len(names) and all(targets)
    assert {t.group(1) for t in targets} == set(names)             # nothing else: no ml_run_log, dim_, fact_
    with pytest.raises(db.WriteRefused):                            # the connection is on another database
        bom_demo.write_tables(dataset, Engine("mi_app"))


# ---------- the sums: a hand-worked example ----------

MONTHS = [{"month": "Nov 2026", "period_start": D(2026, 11, 1), "period_end": D(2026, 11, 30)},
          {"month": "Dec 2026", "period_start": D(2026, 12, 1), "period_end": D(2026, 12, 31)},
          {"month": "Jan 2027", "period_start": D(2027, 1, 1), "period_end": D(2027, 1, 31)}]
SALES_MONTHS = [{"month": "Nov 2026", "period_start": D(2026, 10, 21), "period_end": D(2026, 11, 20)},
                {"month": "Dec 2026", "period_start": D(2026, 11, 21), "period_end": D(2026, 12, 20)},
                {"month": "Jan 2027", "period_start": D(2026, 12, 21), "period_end": D(2027, 1, 20)}]


def _bom(lines, revision="A", start=D(2024, 4, 1), end=None):
    return {"revision": revision, "effective_from": start, "effective_to": end,
            "lines": [{"component": line[0], "qty": line[1], "scrap_pct": line[2],
                       **({"uom": line[3]} if len(line) > 3 else {})} for line in lines]}


# FG -> 1 SA + 2 P1 (5 % scrap);  SA -> 1 MC + 2 P2;  MC -> 1 R (4 % scrap)
BOMS = {"FG": [_bom([("SA", 1, 0), ("P1", 2, 5)])],
        "SA": [_bom([("MC", 1, 0), ("P2", 2, 0)])],
        "MC": [_bom([("R", 1, 4)])]}
ITEMS = {"FG": {"make_or_buy": "Make"}, "SA": {"make_or_buy": "Make"}, "MC": {"make_or_buy": "Make"},
         "P1": {"make_or_buy": "Buy"}, "P2": {"make_or_buy": "Buy"}, "R": {"make_or_buy": "Buy"}}
DEMAND = {"FG": [10, 20, 30]}
RULES = {"safety_stock": 10, "lead_time_days": 30, "min_order_qty": 50, "order_multiple": 25}


def test_only_whole_calendar_months_are_planned_sales_months_are_refused():
    material_plan.check_months(MONTHS)
    assert material_plan.is_calendar_month(D(2027, 2, 1), D(2027, 2, 28))
    assert not material_plan.is_calendar_month(D(2026, 10, 21), D(2026, 11, 20))       # a sales month
    assert not material_plan.is_calendar_month(D(2026, 11, 1), D(2026, 11, 29))
    assert not material_plan.is_calendar_month(D(2026, 11, 1), D(2026, 12, 31))
    with pytest.raises(material_plan.MonthMismatch, match="not a calendar month"):
        material_plan.check_months(SALES_MONTHS)
    # one sales month among calendar months is refused too: the two definitions are never mixed
    with pytest.raises(material_plan.MonthMismatch):
        material_plan.check_months([MONTHS[0], SALES_MONTHS[1], MONTHS[2]])
    with pytest.raises(material_plan.MonthMismatch, match="time order"):
        material_plan.check_months([MONTHS[1], MONTHS[0]])
    with pytest.raises(material_plan.MonthMismatch):
        material_plan.check_months([MONTHS[0], MONTHS[0]])
    # the calculation itself refuses them: nothing is worked out on sales months
    with pytest.raises(material_plan.MonthMismatch):
        material_plan.run(SALES_MONTHS, DEMAND, BOMS, ITEMS)


def test_the_multi_level_explosion_with_scrap_by_hand():
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS)
    assert set(result) == {"SA", "MC", "P1", "P2", "R"}                  # the components, not the product itself
    assert result["SA"]["requirement"] == [10, 20, 30] and result["SA"]["built"] == [10, 20, 30]
    assert result["MC"]["requirement"] == [10, 20, 30]
    assert result["P1"]["requirement"] == pytest.approx([21.0, 42.0, 63.0])       # 2 x 1.05 per unit
    assert result["P2"]["requirement"] == pytest.approx([20.0, 40.0, 60.0])       # 2 per subassembly
    assert result["R"]["requirement"] == pytest.approx([10.4, 20.8, 31.2])        # 1.04 per machined component
    # no stock anywhere: all of a bought item's requirement is short; a made item is built, not short
    assert result["R"]["shortage_qty"] == pytest.approx(62.4) and result["R"]["status"] == "Shortage"
    assert result["SA"]["shortage_qty"] == 0 and result["SA"]["status"] == "OK"
    assert result["SA"]["suggested_order_qty"] == 0 and result["SA"]["order_by_date"] is None
    # the way down and the quantity per finished unit through all levels
    assert material_plan.paths(BOMS, "FG", "R", D(2026, 11, 1)) == [(["FG", "SA", "MC"], pytest.approx(1.04))]
    assert material_plan.gross_qty(2, 5) == pytest.approx(2.1) and material_plan.gross_qty(1, None) == 1


def test_netting_against_stock_and_incoming_supply_month_by_month():
    assert material_plan.net([10, 20, 30], 15, [0, 0, 0]) == ([5, 0, 0], [0, 15, 30])
    assert material_plan.net([10, 20, 30], 15, [0, 25, 0]) == ([5, 10, 0], [0, 0, 20])
    assert material_plan.net([10, 20, 30], 0, [0, 100, 0]) == ([0, 80, 50], [10, 0, 0])   # too late for month 1
    # a supply counts in the month it is due; before the first month it counts at once; after the last, not at all
    supply = [(D(2026, 10, 1), 3), (D(2026, 11, 30), 4), (D(2026, 12, 1), 5), (D(2027, 3, 1), 9)]
    assert material_plan.receipts_by_month(supply, MONTHS) == ([7, 5, 0], 9)
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, on_hand={"R": 15, "P2": 100},
                                incoming={"R": [(D(2026, 12, 15), 25)], "P2": [(D(2027, 2, 1), 500)]})
    r = result["R"]                                                # needs 10.4, 20.8, 31.2
    assert r["receipts"] == [0, 25, 0] and r["on_hand"] == 15 and r["incoming"] == 25
    assert r["projected_stock"] == pytest.approx([4.6, 8.8, 0]) and r["shortage"] == pytest.approx([0, 0, 22.4])
    p2 = result["P2"]                                              # needs 20, 40, 60; the open order comes too late
    assert p2["projected_stock"] == [80, 40, 0] and p2["shortage"] == [0, 0, 20] and p2["incoming"] == 500


def test_reserved_stock_is_not_usable():
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, on_hand={"R": 40}, reserved={"R": 25, "P2": 5})
    r = result["R"]                                                # 40 on hand, 25 reserved: 15 usable
    assert (r["on_hand"], r["reserved"], r["usable"]) == (40, 25, 15)
    assert r["projected_stock"] == pytest.approx([4.6, 0, 0]) and r["shortage"] == pytest.approx([0, 16.2, 31.2])
    assert result["P2"]["usable"] == 0                             # more reserved than there is: never under 0


def test_finished_stock_and_scheduled_receipts_come_off_the_demand_first():
    # demand 10 / 20 / 30, 14 finished units in stock, 9 more arriving in December
    assert material_plan.net_production([10, 20, 30], 14, [0, 9, 0]) == ([0, 7, 30], [10, 13, 0], [4, 0, 0])
    assert material_plan.net_production([10, 20, 30], 0, [0, 0, 0])[0] == [10, 20, 30]
    assert material_plan.net_production([10, 20, 30], 500, [0, 0, 0]) == ([0, 0, 0], [10, 20, 30], [490, 470, 440])
    finished = {"FG": {"on_hand": 14, "reserved": 6, "receipts": [(D(2026, 12, 10), 9)]}}
    result = material_plan.run(MONTHS, DEMAND, BOMS, ITEMS, finished=finished)
    made = result["products"]["FG"]
    assert made["production"] == [0, 7, 30] and made["stock_used"] == [10, 13, 0] and made["receipts"] == [0, 9, 0]
    assert all(d - u == p for d, u, p in zip(made["demand"], made["stock_used"], made["production"]))
    # open customer orders ('reserved') are part of the forecast demand: shown, not taken off the stock again
    assert made["reserved"] == 6 and made["on_hand"] == 14
    # only the planned production goes through the BOM
    assert result["items"]["SA"]["requirement"] == [0, 7, 30]
    assert result["items"]["P1"]["requirement"] == pytest.approx([0, 14.7, 63.0])
    assert result["items"]["R"]["requirement"] == pytest.approx([0, 7.28, 31.2])
    # a receipt after the horizon is not used; unknown finished stock is flagged by None, and nothing is taken off
    late = material_plan.run(MONTHS, DEMAND, BOMS, ITEMS,
                             finished={"FG": {"on_hand": None, "receipts": [(D(2027, 6, 1), 99)]}})
    assert late["products"]["FG"]["production"] == [10, 20, 30] and late["products"]["FG"]["on_hand"] is None
    assert late["products"]["FG"]["receipts_later"] == 99


def test_stock_of_a_made_item_is_used_before_its_components_are_needed():
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, on_hand={"SA": 14})
    assert result["SA"]["projected_stock"] == [4, 0, 0] and result["SA"]["built"] == [0, 16, 30]
    assert result["MC"]["requirement"] == [0, 16, 30]
    assert result["R"]["requirement"] == pytest.approx([0, 16.64, 31.2])
    assert result["P2"]["requirement"] == [0, 32, 60]
    assert result["P1"]["requirement"] == pytest.approx([21.0, 42.0, 63.0])       # not under the subassembly


def test_each_month_uses_the_bom_revision_effective_on_its_first_day():
    boms = {**BOMS, "FG": [_bom([("SA", 1, 0), ("P1", 2, 5)], end=D(2026, 12, 31)),
                           _bom([("SA", 1, 0), ("P1", 3, 5)], "B", D(2027, 1, 1))]}
    assert material_plan.effective_bom(boms, "FG", D(2026, 12, 31))["revision"] == "A"
    assert material_plan.effective_bom(boms, "FG", D(2027, 1, 1))["revision"] == "B"
    assert material_plan.effective_bom(boms, "FG", D(2020, 1, 1)) is None
    result = material_plan.run(MONTHS, DEMAND, boms, ITEMS)
    assert result["products"]["FG"]["revisions"] == ["A", "A", "B"]
    assert result["items"]["P1"]["requirement"] == pytest.approx([21.0, 42.0, 94.5])       # 30 x 3 x 1.05 from Jan 2027
    row = material_plan.trace(result, MONTHS, boms, "P1")[0]
    assert row["qty_per_unit"] == pytest.approx(2.1) and row["requirement"] == pytest.approx(157.5)
    assert row["qty_change"] == "3.15 per unit from Jan 2027"
    assert [m["revisions"] for m in row["per_month"]] == [["A"], ["A"], ["B"]]
    # a revision in the middle of a month counts from the next month's first day
    mid = {**BOMS, "FG": [_bom([("SA", 1, 0), ("P1", 2, 5)], end=D(2026, 12, 14)),
                          _bom([("SA", 1, 0), ("P1", 3, 5)], "B", D(2026, 12, 15))]}
    assert material_plan.run(MONTHS, DEMAND, mid, ITEMS)["products"]["FG"]["revisions"] == ["A", "A", "B"]


def test_a_loop_in_the_bom_is_refused():
    with pytest.raises(material_plan.BomCycle):
        material_plan.levels({**BOMS, "MC": [_bom([("FG", 1, 0)])]})
    with pytest.raises(material_plan.BomCycle):
        material_plan.levels({"A": [_bom([("B", 1, 0)])], "B": [_bom([("A", 1, 0)])]})
    with pytest.raises(material_plan.BomCycle, match="FG -> SA -> MC -> FG"):
        material_plan.run(MONTHS, DEMAND, {**BOMS, "MC": [_bom([("FG", 1, 0)])]}, ITEMS)
    assert material_plan.levels(BOMS) == {"FG": 0, "SA": 1, "P1": 1, "MC": 2, "P2": 2, "R": 3}


def test_the_lot_size_rule():
    assert material_plan.lot_size(0, 100, 50) == 0                 # nothing needed: nothing ordered
    assert material_plan.lot_size(1, 100, 50) == 100               # never under the minimum order quantity
    assert material_plan.lot_size(101, 100, 50) == 150             # rounded UP to the order multiple
    assert material_plan.lot_size(150, 100, 50) == 150
    assert material_plan.lot_size(12.2, 5, 1) == 13
    assert material_plan.lot_size(7.5) == 8                        # no rule: whole units


def _orders(need, stock, receipts=(0, 0, 0), as_of=D(2026, 10, 31), **more):
    left, short = material_plan.net(need, stock, receipts)
    plan = material_plan.schedule_orders(need, stock, receipts, MONTHS, as_of, **{**RULES, **more})
    return plan, material_plan.suggest(left, short, plan["orders"])


def test_one_order_per_month_with_need_by_and_order_by_dates():
    # stock 100, needs 30 / 40 / 50, safety stock 10: the third month is 20 short
    plan, s = _orders([30, 40, 50], 100)
    assert s["shortage_qty"] == 20 and s["status"] == "Shortage"
    assert plan["net_requirement"] == [0, 0, 30]            # 50 + 10 safety stock - 30 left
    assert plan["planned_orders"] == [0, 0, 50]             # the minimum order 50
    assert plan["stock_after_orders"] == [70, 30, 30]
    assert plan["orders"] == [{"month": 2, "qty": 50, "need_by_date": D(2027, 1, 1), "order_by_date": D(2026, 12, 2)}]
    assert (s["suggested_order_qty"], s["need_by_date"], s["order_by_date"]) == (50, D(2027, 1, 1), D(2026, 12, 2))
    # covered, but the stock falls under the safety stock in the second month: order now, no shortage
    plan, s = _orders([30, 65, 0], 100)
    assert (s["shortage_qty"], s["status"], s["suggested_order_qty"]) == (0, "Order now", 50)
    assert s["need_by_date"] == D(2026, 12, 1) and s["order_by_date"] == D(2026, 11, 1)
    # a need in two months: two orders, each with its own dates; what an order rounds up stays for the next month
    plan, s = _orders([120, 0, 130], 100)
    assert plan["net_requirement"] == [30, 0, 110]          # month 3: 130 + 10 - 30 left after the first order
    assert plan["planned_orders"] == [50, 0, 125] and plan["stock_after_orders"] == [30, 30, 25]
    assert [(o["month"], o["qty"], o["need_by_date"], o["order_by_date"]) for o in plan["orders"]] == [
        (0, 50, D(2026, 11, 1), D(2026, 10, 2)), (2, 125, D(2027, 1, 1), D(2026, 12, 2))]
    assert s["suggested_order_qty"] == 175 and s["order_by_date"] == D(2026, 10, 2)     # the first order's dates
    assert s["shortage_qty"] == 20 + 130                    # without any order: 20 short in month 1, 130 in month 3
    # every month adds up: stock at the start + supply + order - requirement = stock at the end
    plan, _ = _orders([120, 80, 130], 100, receipts=(0, 60, 0))
    stock = 100
    for m in range(3):
        assert stock + (0, 60, 0)[m] + plan["planned_orders"][m] - [120, 80, 130][m] == plan["stock_after_orders"][m]
        assert plan["stock_after_orders"][m] >= RULES["safety_stock"]
        stock = plan["stock_after_orders"][m]
    # enough stock: nothing to order, no dates
    plan, s = _orders([30, 40, 10], 100)
    assert plan["orders"] == [] and s == {"shortage_qty": 0, "suggested_order_qty": 0, "need_by_date": None,
                                          "order_by_date": None, "status": "OK"}
    # a need-by date is never before the stock date
    plan, s = _orders([200, 0, 0], 100, as_of=D(2026, 11, 10))
    assert s["need_by_date"] == D(2026, 11, 10) and s["order_by_date"] == D(2026, 10, 11)


def test_the_make_time_of_the_parents_moves_the_need_by_date_earlier():
    each = {"safety_stock": 0, "lead_time_days": 30, "min_order_qty": 0, "order_multiple": 1}
    planning = {"R": each, "P1": each, "P2": each, "SA": {"lead_time_days": 3}, "MC": {"lead_time_days": 7}}
    stock = {code: 0 for code in ITEMS}
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, planning, stock, as_of=D(2026, 9, 30))
    # R sits under SA (3 days) and MC (7 days): needed 10 days before the month starts; P1 sits in FG itself
    assert result["R"]["offset_days"] == 10 and result["P1"]["offset_days"] == 0 and result["MC"]["offset_days"] == 3
    assert result["P2"]["offset_days"] == 3
    first = result["R"]["orders"][0]
    assert first["need_by_date"] == D(2026, 10, 22) and first["order_by_date"] == D(2026, 9, 22)
    assert [o["need_by_date"] for o in result["R"]["orders"]] == [D(2026, 10, 22), D(2026, 11, 21), D(2026, 12, 22)]
    assert [o["need_by_date"] for o in result["P1"]["orders"]] == [D(2026, 11, 1), D(2026, 12, 1), D(2027, 1, 1)]
    # the requirement itself stays in the month its parent is built
    assert result["R"]["requirement"] == pytest.approx([10.4, 20.8, 31.2])
    # an item nothing asks for gets no order, even under its safety stock
    assert material_plan.plan(MONTHS, {"FG": [0, 0, 0]}, BOMS, ITEMS, {**planning, "R": RULES}, stock) == {}


def test_units_are_converted_and_a_unit_without_a_conversion_is_an_error_not_a_guess():
    assert material_plan.unit_factor("KG", "KG") == 1 and material_plan.unit_factor(None, "KG") == 1
    assert material_plan.unit_factor("g", "kg") == 0.001 and material_plan.unit_factor("M", "MM") == 1000
    assert material_plan.unit_factor("EA", "KG", {("EA", "KG"): 2.5}) == 2.5
    assert material_plan.unit_factor("EA", "KG", {("R", "EA", "KG"): 4}, "R") == 4       # for one item only
    for line_unit, item_unit in (("EA", "KG"), ("EA", ""), ("?", "EA"), ("L", "KG")):
        with pytest.raises(material_plan.UnitMismatch):
            material_plan.unit_factor(line_unit, item_unit)
    items = {**ITEMS, "P1": {"make_or_buy": "Buy", "uom": "KG"}, "P2": {"make_or_buy": "Buy", "uom": "EA"},
             "MC": {"make_or_buy": "Make", "uom": "EA"}, "R": {"make_or_buy": "Buy", "uom": "KG"}}
    # P1: 500 G per product (5 % scrap) on a KG item -> 0.525 KG per unit
    boms = {**BOMS, "FG": [_bom([("SA", 1, 0), ("P1", 500, 5, "G")])]}
    result = material_plan.run(MONTHS, DEMAND, boms, items)
    assert result["items"]["P1"]["requirement"] == pytest.approx([5.25, 10.5, 15.75])
    assert result["items"]["P1"]["blocked"] == []
    assert material_plan.trace(result, MONTHS, boms, "P1", items)[0]["qty_per_unit"] == pytest.approx(0.525)
    # the machined component in M on an EA item: no conversion -> an error on MC, no requirement invented,
    # no order for it; the raw stock under it is not reached at all
    boms = {**BOMS, "SA": [_bom([("MC", 1, 0, "M"), ("P2", 2, 0, "EA")])]}
    planning = {code: RULES for code in items}
    result = material_plan.plan(MONTHS, DEMAND, boms, items, planning, {code: 0 for code in items})
    mc = result["MC"]
    assert mc["blocked"] == ["unit_mismatch"] and mc["status"] == "Input missing" and sum(mc["requirement"]) == 0
    assert "the BOM line is in 'M', the item in 'EA'" in mc["block_notes"][0] and "in SA" in mc["block_notes"][0]
    assert "R" not in result
    assert result["P2"]["blocked"] == [] and result["P2"]["suggested_order_qty"] > 0      # the line beside it is fine
    # a unit mismatch on a bought item: no order, no shortage claimed
    boms = {**BOMS, "MC": [_bom([("R", 1, 4, "EA")])]}
    r = material_plan.plan(MONTHS, DEMAND, boms, items, planning, {code: 0 for code in items})["R"]
    assert r["blocked"] == ["unit_mismatch"] and r["status"] == "Input missing"
    assert (r["suggested_order_qty"], r["shortage_qty"], r["orders"], r["order_by_date"]) == (0, 0, [], None)
    # with the conversion for that item it is planned
    r = material_plan.plan(MONTHS, DEMAND, boms, items, planning, {code: 0 for code in items},
                           conversions={("R", "EA", "KG"): 2})["R"]
    assert r["blocked"] == [] and r["requirement"] == pytest.approx([20.8, 41.6, 62.4])
    # one of two lines of a made item cannot be converted: what is under that item is incomplete, and says so
    boms = {**BOMS, "FG": [_bom([("SA", 1, 0), ("P1", 2, 5)]), ], "FGX": [_bom([("MC", 1, 0, "M")])]}
    both = material_plan.plan(MONTHS, {**DEMAND, "FGX": [1, 1, 1]}, boms, {**items, "FGX": {"make_or_buy": "Make"}},
                              planning, {code: 0 for code in items})
    assert both["MC"]["blocked"] == ["unit_mismatch"] and both["MC"]["requirement"] == [10, 20, 30]
    assert both["R"]["blocked"] == ["incomplete_parent"] and both["R"]["status"] == "Input missing"
    assert both["R"]["suggested_order_qty"] == 0


def test_a_missing_input_is_named_and_no_order_is_suggested():
    planning = {"R": RULES, "P1": RULES, "P2": RULES, "SA": {"lead_time_days": 3}, "MC": {"lead_time_days": 7}}
    stock = {"R": 0, "P1": 0, "P2": 0}
    known = {"R", "P1", "P2", "SA", "MC"}

    def no_order(result):
        return (result["status"] == "Input missing" and result["suggested_order_qty"] == 0 and result["orders"] == []
                and result["order_by_date"] is None and result["need_by_date"] is None and result["shortage_qty"] == 0
                and sum(result["planned_orders"]) == 0)

    full = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, planning, stock, stock_known=known)
    assert all(r["blocked"] == [] for r in full.values()) and full["R"]["suggested_order_qty"] > 0
    # a BOM component that is not in the item master
    items = {code: item for code, item in ITEMS.items() if code != "P2"}
    result = material_plan.plan(MONTHS, DEMAND, BOMS, items, planning, stock, stock_known=known)
    assert result["P2"]["blocked"] == ["missing_item"] and no_order(result["P2"])
    assert result["P2"]["requirement"] == [20, 40, 60]             # what the BOM asks for is still shown
    assert result["R"]["blocked"] == [] and result["R"]["suggested_order_qty"] == full["R"]["suggested_order_qty"]
    # a made item without a BOM: its components are unknown
    result = material_plan.plan(MONTHS, DEMAND, {k: v for k, v in BOMS.items() if k != "MC"}, ITEMS, planning, stock,
                                stock_known=known)
    assert result["MC"]["blocked"] == ["missing_bom"] and result["MC"]["status"] == "Input missing"
    assert "R" not in result
    # a made item whose BOM starts later: named for the months before
    late = {**BOMS, "MC": [_bom([("R", 1, 4)], start=D(2026, 12, 1))]}
    result = material_plan.plan(MONTHS, DEMAND, late, ITEMS, planning, stock, stock_known=known)
    assert result["MC"]["blocked"] == ["missing_bom"] and result["R"]["requirement"] == pytest.approx([0, 20.8, 31.2])
    # a finished product without a BOM: flagged on the product, nothing exploded
    result = material_plan.run(MONTHS, {**DEMAND, "FG2": [5, 5, 5]}, BOMS, ITEMS, planning, stock)
    assert result["products"]["FG2"]["issues"] == ["missing_bom"] and result["products"]["FG"]["issues"] == []
    assert result["products"]["FG2"]["revisions"] == [None, None, None]
    # no planning data / no stock figure for a bought item
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, {k: v for k, v in planning.items() if k != "R"}, stock,
                                stock_known=known - {"P1"})
    assert result["R"]["blocked"] == ["missing_planning"] and no_order(result["R"])
    assert result["P1"]["blocked"] == ["missing_stock"] and no_order(result["P1"])
    assert result["P2"]["blocked"] == [] and result["P2"]["suggested_order_qty"] > 0
    # a stock report that is too old: no bought item gets an order; made items are not purchases anyway
    result = material_plan.plan(MONTHS, DEMAND, BOMS, ITEMS, planning, stock, stock_known=known, stale_stock=True)
    assert all(no_order(result[code]) and result[code]["blocked"] == ["stale_stock"] for code in ("R", "P1", "P2"))
    assert result["SA"]["status"] == "OK" and result["R"]["requirement"] == pytest.approx([10.4, 20.8, 31.2])
    assert set(material_plan.BLOCK_TEXT) == {"missing_item", "unit_mismatch", "missing_bom", "missing_planning",
                                             "missing_stock", "stale_stock", "incomplete_parent"}


def test_substitutes_are_shown_with_what_they_could_spare_never_used_by_themselves():
    items = {**ITEMS, "R2": {"make_or_buy": "Buy"}, "R3": {"make_or_buy": "Buy"}}
    planning = {"R": RULES, "R2": RULES, "R3": RULES, "P1": RULES, "P2": RULES}
    stock = {"R": 12.4, "R2": 40, "R3": 500}
    result = material_plan.plan(MONTHS, DEMAND, BOMS, items, planning, stock,
                                substitutes={"R": [{"item_code": "R2", "ratio": 1}, {"item_code": "R3", "ratio": 2}]})
    r = result["R"]                                    # needs 62.4, has 12.4: 50 short
    assert r["shortage_qty"] == pytest.approx(50)
    # R2 can spare its stock over its safety stock (40 - 10 = 30); R3 covers the last 20 with 2 units for 1
    assert r["substitutes"] == [{"item_code": "R2", "ratio": 1, "spare_qty": 30, "can_cover_qty": pytest.approx(30)},
                                {"item_code": "R3", "ratio": 2, "spare_qty": 490, "can_cover_qty": pytest.approx(20)}]
    # the plan does not switch by itself: the shortage and the order of R are as without substitutes
    alone = material_plan.plan(MONTHS, DEMAND, BOMS, items, planning, stock)["R"]
    assert (r["shortage_qty"], r["suggested_order_qty"], r["orders"]) == (
        alone["shortage_qty"], alone["suggested_order_qty"], alone["orders"])
    assert "R2" not in result                           # not a component of the plan: no requirement of its own


def test_the_trace_adds_up_from_the_forecast_to_the_requirement():
    # two products share the raw stock R; the subassembly has stock, so part of a month is covered by it
    boms = {**BOMS, "FG2": [_bom([("MC", 2, 0), ("R", 1, 10)])]}
    items = {**ITEMS, "FG2": {"make_or_buy": "Make"}}
    demand = {"FG": [10, 20, 30], "FG2": [5, 0, 8]}
    finished = {"FG": {"on_hand": 4, "receipts": []}, "FG2": {"on_hand": 0, "receipts": []}}
    result = material_plan.run(MONTHS, demand, boms, items, on_hand={"SA": 14, "MC": 3}, finished=finished)
    rows = material_plan.trace(result, MONTHS, boms, "R", items)
    assert {(row["product_code"], tuple(row["path"])) for row in rows} == {
        ("FG", ("FG", "SA", "MC")), ("FG2", ("FG2", "MC")), ("FG2", ("FG2",))}
    need = result["items"]["R"]["requirement"]
    for m in range(3):                                   # the rows add up to the item's requirement of the month
        assert sum(row["per_month"][m]["requirement"] for row in rows) == pytest.approx(need[m])
    for row in rows:
        made = result["products"][row["product_code"]]
        assert row["forecast_units"] == sum(made["demand"]) and row["planned_production"] == sum(made["production"])
        for step in row["per_month"]:
            assert step["demand"] - step["stock_used"] == pytest.approx(step["planned_production"])
            assert step["planned_production"] * step["qty_per_unit"] == pytest.approx(step["gross"])
            assert step["gross"] - step["covered_by_made_stock"] == pytest.approx(step["requirement"])
    by_path = {tuple(row["path"]): row for row in rows}
    direct = by_path[("FG2",)]                           # 1 x 1.10 per unit, straight in the product: nothing covered
    assert direct["qty_per_unit"] == pytest.approx(1.1) and direct["requirement"] == pytest.approx(13 * 1.1)
    assert [(s["parent"], s["component"], s["revision"], s["qty_per"], s["scrap_pct"])
            for s in by_path[("FG", "SA", "MC")]["levels"]] == [
        ("FG", "SA", "A", 1, 0), ("SA", "MC", "A", 1, 0), ("MC", "R", "A", 1, 4)]
    # month 1: FG builds 6 (4 from stock), all from the 14 subassemblies in stock -> nothing reaches R through SA;
    #          FG2 builds 5 -> 10 MC, 3 in stock, 7 built -> 7 x 1.04 through MC, plus 5 x 1.1 direct
    assert result["products"]["FG"]["production"] == [6, 20, 30]
    assert by_path[("FG", "SA", "MC")]["per_month"][0]["requirement"] == 0
    assert by_path[("FG", "SA", "MC")]["per_month"][0]["covered_by_made_stock"] == pytest.approx(6 * 1.04)
    assert by_path[("FG2", "MC")]["per_month"][0]["requirement"] == pytest.approx(7 * 1.04)
    assert need[0] == pytest.approx(7 * 1.04 + 5.5)


def test_low_and_high_are_planning_cases_not_a_range_of_the_component():
    assert material_plan.SCENARIOS == {"expected": "forecast_units", "low": "low_units", "high": "high_units"}
    assert material_plan.SCENARIO_LABELS == {"expected": "Expected demand", "low": "Lower demand",
                                             "high": "Higher demand"}
    note = material_plan.SCENARIO_NOTE
    assert "planning cases" in note and "all products at their lower / upper bound at the same time" in note
    assert "not an 80 % range of a component's requirement" in note and "not a calibrated range" in note
    assert "lower bound of its own 80 % forecast range" in material_plan.SCENARIO_MEANING["low"]
    assert "upper bound of its own 80 % forecast range" in material_plan.SCENARIO_MEANING["high"]
    for text in (*material_plan.SCENARIO_LABELS.values(), *material_plan.SCENARIO_MEANING.values()):
        assert "confidence" not in text.lower() and "range of the component" not in text.lower()


# ---------- the API ----------

def _iso(value):
    return value.isoformat() if isinstance(value, (datetime.date, datetime.datetime)) else value


RUN_AT = datetime.datetime(2026, 12, 10, 9, 30)


def _forecast(low=0.5, high=1.5, months=MONTHS, data_to=STOCK_DATE, **change):
    """ml_demand_forecast: the 6 pilot products for the 3 calendar MONTHS, 10 x (month number) x a product factor,
    and one product that has no bill of materials."""
    rows, n = [], 0
    for p, code in enumerate((*bom_demo.PILOT_CODES, "FG09002"), start=1):
        for m, month in enumerate(months, start=1):
            units, n = 10.0 * m * p, n + 1
            rows.append({"forecast_id": n, "product_id": 1000 + p, "product_code": code,
                         "product_description": code, "product_family": "Trochoid pumps",
                         "forecast_month": month["month"], "month_start": month["period_start"],
                         "month_end": month["period_end"], "months_ahead": m, "forecast_units": units,
                         "low_units": units * low, "high_units": units * high, "low_units_95": units * low / 2,
                         "high_units_95": units * high * 1.2, "volume_class": "high-volume",
                         "method": "Gradient boosting" if p % 2 else "Seasonal naive",
                         "is_fallback": "N" if p % 2 else "Y", "model_version": "demand-v1",
                         "train_cutoff": D(2026, 7, 31), "data_to": data_to, "run_at": RUN_AT, **change})
    return rows


def _loaded_tables(dataset):
    """ss_gold's own tables for the API: the item master with open supply, and two stock reports (the older one
    and a movement row must not count). Finished goods: FG00849 has 30 in stock, FG02344 5 + 4 in two warehouses;
    FG00653 has 10 on order (no lead time in the master: 30 days, 30-Nov) and FG02344 34 ordered by customers."""
    products = [{"product_id": p["product_id"], "product_code": p["product_code"], "item_group": p["item_group"],
                 "lead_time_days": p["lead_time_days"],
                 "ordered_from_supplier_qty": {"RM0008": 40.0, "FG00653": 10.0}.get(p["product_code"], 0.0),
                 "ordered_by_customers_qty": {"RM0013": 5.0, "FG02344": 34.0}.get(p["product_code"], 0.0)}
                for p in _products()]
    ledger = []
    for p in _products():
        if p["item_group"] == "Finished goods":
            for qty in {"FG00849": (30.0,), "FG02344": (5.0, 4.0)}.get(p["product_code"], ()):
                ledger.append({"product_id": p["product_id"], "movement_type_id": 2, "report_date": STOCK_DATE,
                               "cumulative_qty": qty})
            continue
        ledger += [
            {"product_id": p["product_id"], "movement_type_id": 2, "report_date": STOCK_DATE, "cumulative_qty": 60.0},
            {"product_id": p["product_id"], "movement_type_id": 2, "report_date": STOCK_DATE, "cumulative_qty": 40.0},
            {"product_id": p["product_id"], "movement_type_id": 2, "report_date": D(2026, 9, 30), "cumulative_qty": 999.0},
            {"product_id": p["product_id"], "movement_type_id": 3, "report_date": STOCK_DATE, "cumulative_qty": 7.0},
            {"product_id": p["product_id"], "movement_type_id": 2, "report_date": D(2027, 1, 31), "cumulative_qty": 5.0}]
    return {"dim_products": products, "fact_stock_ledger": ledger,
            "dim_stock_movement_types": [{"movement_type_id": 2, "movement_type": "Closing balance"},
                                         {"movement_type_id": 3, "movement_type": "Purchase"}]}


def _model(method, period, segment_type, segment, wape, chosen):
    return {"model_row_id": len(method) + len(period) + len(segment), "method": method, "method_kind": "system",
            "period": period, "segment_type": segment_type, "segment": segment, "n_values": 1200, "n_months": 6,
            "mae": 4.2, "wape_pct": wape, "bias_pct": -3.5, "chosen": chosen, "run_at": RUN_AT}


MODELS = [_model("Selected system", "FINAL_TEST", "OVERALL", "all products", 31.5, "Y"),
          _model("Selected system", "FINAL_TEST", "VOLUME_CLASS", "high-volume", 24.0, "Y"),
          _model("Selected system", "SELECTION", "OVERALL", "all products", 30.0, "Y"),
          _model("Average of the last 6 months", "FINAL_TEST", "OVERALL", "all products", 44.0, "N")]
COVERAGE = [{"coverage_id": n, "segment_type": "OVERALL", "segment": "all products", "interval_pct": 80,
             "months_ahead": ahead, "hits": 950, "tested": 1200, "tested_months": 6, "coverage_pct": 79.2,
             "coverage_sold_pct": 71.0, "enough_data": "Y"} for n, ahead in enumerate((0, 1, 2), start=1)]


class SqliteWarehouse:
    """warehouse.run_select_params on SQLite: the module's own SQL (%s -> ?), information_schema answered from the
    tables loaded; dates are kept as 'YYYY-MM-DD' text."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        self.columns = {}
        for name, rows in tables.items():
            columns = sorted(set().union(*(row.keys() for row in rows)))
            self.columns[name] = columns
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})",
                                  [[_iso(row.get(c)) for c in columns] for row in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema.columns" in sql:
            return {"columns": ["name"], "rows": [[c] for c in self.columns.get(params[1], ())], "truncated": False}
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()[:max_rows]],
                "truncated": False}


@pytest.fixture
def mysql_copy(monkeypatch, dataset):
    """install() = the generated tables + the demand forecast + its models + the loaded tables;
    install(tables) = only those tables; install(change={table: rows}) = the full set with tables replaced."""
    def install(tables=None, change=None, **forecast):
        if tables is None:
            tables = {**dataset, "ml_demand_forecast": _forecast(**forecast), "ml_demand_models": MODELS,
                      "ml_demand_coverage": COVERAGE, **_loaded_tables(dataset), **(change or {})}
        fake = SqliteWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        monkeypatch.setattr(materials, "today", lambda: D(2026, 12, 10))
        return fake
    return install


ITEM_FIELDS = {"item_code", "description", "item_type", "uom", "supplier", "lead_time_days", "safety_stock", "on_hand",
               "incoming", "requirement", "per_month", "shortage_qty", "suggested_order_qty", "order_by_date",
               "need_by_date", "order_value_inr", "status", "synthetic"}
ADDED_FIELDS = {"action", "make_qty", "unit_cost_inr", "reserved", "usable", "order_overdue", "offset_days",
                "blocked", "orders", "substitutes"}
PLAN_FIELDS = {"ready", "synthetic", "error", "scenario", "scenario_label", "scenario_meaning", "scenario_note",
               "scenarios", "as_of", "forecast_to", "today", "month_definition", "months", "months_skipped", "summary",
               "demand", "model_performance", "inputs", "rules", "products", "items"}
NO_ORDER = {"shortage_qty": 0.0, "suggested_order_qty": 0.0, "order_by_date": None, "need_by_date": None,
            "order_value_inr": 0.0, "orders": [], "status": "Input missing", "order_overdue": False}


def _no_order(item):
    return all(item[key] == value for key, value in NO_ORDER.items()) and all(
        m["planned_order"] == 0 and m["shortage"] == 0 for m in item["per_month"])


def _plan(client, **data):
    return api_get(client, "api_materials", data=data).json()


def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, mysql_copy):
    mysql_copy()
    assert api_get(client, "api_materials").status_code == 401
    assert api_get(client, "api_materials", data={"item": "RM0008"}).status_code == 401
    client.force_login(user)
    assert api_post(client, "api_materials", {}).status_code == 405


def test_without_the_demand_forecast_or_the_bom_nothing_is_shown_and_it_says_why(client, user, mysql_copy, dataset):
    client.force_login(user)

    def not_ready(code):
        r = api_get(client, "api_materials", data={"scenario": "low"})
        body = r.json()
        assert r.status_code == 200 and set(body) == PLAN_FIELDS
        assert (body["ready"], body["synthetic"], body["error"], body["scenario"]) == (False, True, None, "low")
        assert body["items"] == [] and body["products"] == [] and body["months"] == [] and body["as_of"] is None
        assert body["summary"] == {"products": 0, "components": 0, "shortages": 0, "order_now": 0, "overdue": 0,
                                   "blocked": 0, "purchase_value_inr": 0.0, "forecast_units": 0.0,
                                   "planned_production": 0.0}
        assert body["inputs"]["ok"] is False and [i["code"] for i in body["inputs"]["issues"]] == [code]
        assert body["inputs"]["issues"][0]["severity"] == "blocking"
        return body["inputs"]["issues"][0]["text"]

    # no sim_ tables of the demo
    mysql_copy({"ml_demand_forecast": _forecast(), **_loaded_tables(dataset)})
    assert "bom_demo" in not_ready("missing_bom_data")
    r = api_get(client, "api_materials", data={"item": "RM0008"})
    assert r.status_code == 404 and r.json()["item"] is None and "bom_demo" in r.json()["error"]
    # no demand forecast table - the sales-month forecast being there changes nothing: it is never used instead
    sales = [{"level": "PRODUCT", "product_code": code, "sales_month": "Nov 2026", "period_start": D(2026, 10, 21),
              "period_end": D(2026, 11, 20), "forecast_units": 50.0, "low_units": 40.0, "high_units": 60.0,
              "data_to": STOCK_DATE} for code in bom_demo.PILOT_CODES]
    fake = mysql_copy({**dataset, **_loaded_tables(dataset), "ml_sales_forecast": sales})
    text = not_ready("missing_forecast")
    assert text == materials.ISSUE_TEXT["missing_forecast"] and "is not used in its place" in text
    assert not any("ml_sales_forecast" in sql for sql, _ in fake.calls)
    r = api_get(client, "api_materials", data={"item": "RM0008"})
    assert r.status_code == 404 and r.json()["error"] == text
    # the table is there but has no row of a product in scope
    mysql_copy({**dataset, **_loaded_tables(dataset),
                "ml_demand_forecast": [row for row in _forecast() if row["product_code"] == "FG09002"]})
    not_ready("missing_forecast")
    # the table does not have the columns the plan needs
    mysql_copy({**dataset, **_loaded_tables(dataset),
                "ml_demand_forecast": [{k: v for k, v in row.items() if k not in ("low_units", "month_end")}
                                       for row in _forecast()]})
    assert "(month_end, low_units)" in not_ready("forecast_shape")
    # the optional columns may be missing: the plan still works, the fields are empty
    mysql_copy(change={"ml_demand_forecast": [
        {k: v for k, v in row.items() if k in materials.FORECAST_NEEDS} for row in _forecast()]})
    body = _plan(client)
    assert body["ready"] is True and body["demand"]["model_version"] is None and body["demand"]["run_at"] is None
    # the evaluation tables are read by name: without them the plan is the same, the performance is empty
    fake = mysql_copy()
    fake.names = [name for name in fake.names if name not in ("ml_demand_models", "ml_demand_coverage")]
    assert _plan(client)["model_performance"] is None
    fake.names.append("ml_demand_coverage")
    assert _plan(client)["model_performance"] == {"accuracy": [], "coverage": [COVERAGE[0]]}
    assert body["products"][0]["per_month"][0]["low_units_95"] is None and body["forecast_to"] is None
    assert body["inputs"]["stock"]["stale"] is False and body["inputs"]["stock"]["days_older_than_forecast"] is None


def test_sales_months_in_the_demand_forecast_are_refused_never_mixed(client, user, mysql_copy):
    client.force_login(user)
    for months in (SALES_MONTHS, [MONTHS[0], SALES_MONTHS[1], MONTHS[2]]):     # all, or one among calendar months
        mysql_copy(months=months)
        body = _plan(client)
        assert body["ready"] is False and body["items"] == [] and body["products"] == []
        issue = body["inputs"]["issues"][0]
        assert issue["code"] == "month_definition" and "not a calendar month" in issue["text"]
        assert "calendar months and sales months (21st to 20th) are never mixed" in issue["text"]
        assert api_get(client, "api_materials", data={"item": "RM0008"}).status_code == 404
    mysql_copy()
    assert _plan(client)["month_definition"] == "calendar"


def test_mysql_down_is_a_503_with_a_plain_sentence_not_a_500(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    r = api_get(client, "api_materials")
    body = r.json()
    assert r.status_code == 503 and body["ready"] is False and body["synthetic"] is True
    assert body["error"] == materials.MYSQL_DOWN == body["detail"] and body["items"] == [] and body["products"] == []
    r = api_get(client, "api_materials", data={"item": "RM0008"})
    assert r.status_code == 503 and r.json()["error"] == materials.MYSQL_DOWN and r.json()["used_in"] == []

    def refused(*args, **kwargs):
        raise warehouse.QueryError("(1146) Table doesn't exist")
    monkeypatch.setattr(warehouse, "run_select_params", refused)
    assert api_get(client, "api_materials").status_code == 503


def test_a_wrong_scenario_or_item_code_is_a_400(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    r = api_get(client, "api_materials", data={"scenario": "worst"})
    assert r.status_code == 400 and r.json()["error"] == materials.BAD_SCENARIO and r.json()["items"] == []
    for item in ("", "x' OR 1=1 --", "a" * 60):
        r = api_get(client, "api_materials", data={"item": item})
        assert r.status_code == 400 and r.json()["error"] == materials.BAD_ITEM and r.json()["item"] is None
    r = api_get(client, "api_materials", data={"item": "RM0008", "scenario": "worst"})
    assert r.status_code == 400 and r.json()["error"] == materials.BAD_SCENARIO


def test_the_plan(client, user, mysql_copy, dataset):
    fake = mysql_copy()
    client.force_login(user)
    r = api_get(client, "api_materials")
    body = r.json()
    assert r.status_code == 200 and set(body) == PLAN_FIELDS
    assert (body["ready"], body["synthetic"], body["error"], body["scenario"]) == (True, True, None, "expected")
    # the stock date = the newest stock report up to today (not the report dated after today)
    assert body["as_of"] == "2026-10-31" and body["forecast_to"] == "2026-10-31" and body["today"] == "2026-12-10"
    assert body["months"] == [{"month": "Nov 2026", "period_start": "2026-11-01", "period_end": "2026-11-30"},
                              {"month": "Dec 2026", "period_start": "2026-12-01", "period_end": "2026-12-31"},
                              {"month": "Jan 2027", "period_start": "2027-01-01", "period_end": "2027-01-31"}]
    assert body["months_skipped"] == []
    # the demand model behind the plan: version, training cut-off, run time, methods
    assert body["demand"] == {
        "source": "ml_demand_forecast", "month_definition": "calendar", "model_version": "demand-v1",
        "train_cutoff": "2026-07-31", "data_to": "2026-10-31", "run_at": "2026-12-10T09:30:00",
        "methods": [{"method": "Gradient boosting", "rows": 9}, {"method": "Seasonal naive", "rows": 9}],
        "fallback_rows": 9, "forecast_products": 7, "products_in_plan": 6}
    # the model's performance: the rows of the method the forecast really uses, and how often its ranges held
    accuracy = body["model_performance"]["accuracy"]
    assert [(a["period"], a["segment_type"], a["segment"], a["wape_pct"]) for a in accuracy] == [
        ("FINAL_TEST", "OVERALL", "all products", 31.5), ("FINAL_TEST", "VOLUME_CLASS", "high-volume", 24.0),
        ("SELECTION", "OVERALL", "all products", 30.0)]
    assert accuracy[0] == {**MODELS[0], "run_at": "2026-12-10T09:30:00"}
    assert body["model_performance"]["coverage"] == [COVERAGE[0]]       # all months ahead together
    assert body["rules"] == list(materials.RULES) and "calendar months" in body["rules"][0]

    # the products: forecast with its range -> finished stock -> planned production
    products = {p["product_code"]: p for p in body["products"]}
    assert set(products) == set(bom_demo.PILOT_CODES)
    pump = products["FG00849"]                       # factor 2: 20 / 40 / 60; 30 finished units in the stock report
    assert (pump["description"], pump["family"]) == ("Trochoid pump PR-123-2C 7.5kW (415V 50Hz)", "Trochoid pump")
    assert (pump["forecast_units"], pump["expected_units"], pump["finished_stock"], pump["finished_stock_in_report"]) == (
        120.0, 120.0, 30.0, True)
    assert (pump["stock_used"], pump["planned_production"], pump["issues"]) == (30.0, 90.0, [])
    assert (pump["method"], pump["is_fallback"], pump["model_version"]) == ("Seasonal naive", True, "demand-v1")
    assert pump["volume_class"] == "high-volume"
    assert pump["per_month"][0] == {
        "month": "Nov 2026", "forecast_id": 4, "forecast_units": 20.0, "low_units": 10.0, "high_units": 30.0,
        "low_units_95": 5.0, "high_units_95": 36.0, "method": "Seasonal naive", "demand": 20.0,
        "scheduled_receipts": 0.0, "stock_used": 20.0, "planned_production": 0.0, "bom_revision": None}
    assert [(m["stock_used"], m["planned_production"], m["bom_revision"]) for m in pump["per_month"]] == [
        (20.0, 0.0, None), (10.0, 30.0, "A"), (0.0, 60.0, "B")]
    coolant = products["FG00653"]                    # factor 4: 40 / 80 / 120; not in the stock report: no stock
    assert (coolant["finished_stock"], coolant["finished_stock_in_report"], coolant["finished_incoming"]) == (
        0.0, False, 10.0)
    assert [m["scheduled_receipts"] for m in coolant["per_month"]] == [10.0, 0.0, 0.0]     # 10 on order, due 30-Nov
    assert [m["planned_production"] for m in coolant["per_month"]] == [30.0, 80.0, 120.0]
    motor = products["FG02344"]                      # factor 6: 60 / 120 / 180; 5 + 4 in stock, 34 ordered by customers
    assert (motor["finished_stock"], motor["finished_reserved"], motor["planned_production"]) == (9.0, 34.0, 351.0)
    for p in body["products"]:
        assert all(m["demand"] - m["stock_used"] == pytest.approx(m["planned_production"]) for m in p["per_month"])
    stock = body["inputs"]["finished_stock"]
    assert stock["known"] is True and (stock["products_in_report"], stock["products"]) == (2, 6)
    assert "2 of the 6 products planned have a closing balance" in stock["text"]

    items = {i["item_code"]: i for i in body["items"]}
    assert len(items) == len(body["items"]) and all(set(i) == ITEM_FIELDS | ADDED_FIELDS for i in body["items"])
    assert {i["item_type"] for i in body["items"]} == {"Raw stock", "Purchased part", "Consumable",
                                                       "Machined component", "Subassembly"}
    assert not set(items) & set(bom_demo.PILOT_CODES)                 # components only
    assert all(set(m) == {"month", "requirement", "projected_stock", "shortage", "incoming", "net_requirement",
                          "planned_order", "stock_after_orders", "make_qty"} and len(i["per_month"]) == 3
               for i in body["items"] for m in i["per_month"])
    # RM0008 (existing raw rotor): used by FG00849 (builds 0 / 30 / 60) and FG02344 (builds 51 / 120 / 180), 1.04 each
    #   needs 53.04 / 156 / 249.6; stock 60 + 40 = 100 (the newest report up to today, both warehouses);
    #   40 on order, due one lead time (15 days) after the stock date = 15-Nov -> the first month
    rotor = items["RM0008"]
    assert rotor["synthetic"] is False and rotor["action"] == "Buy" and rotor["item_type"] == "Raw stock"
    assert (rotor["on_hand"], rotor["reserved"], rotor["usable"], rotor["incoming"]) == (100.0, 0.0, 100.0, 40.0)
    assert rotor["requirement"] == 458.64
    assert [m["requirement"] for m in rotor["per_month"]] == [53.04, 156.0, 249.6]
    assert [m["incoming"] for m in rotor["per_month"]] == [40.0, 0.0, 0.0]
    # without an order: 86.96 left after November, then 69.04 and 249.6 short
    assert [m["projected_stock"] for m in rotor["per_month"]] == [86.96, 0.0, 0.0]
    assert [m["shortage"] for m in rotor["per_month"]] == [0.0, 69.04, 249.6]
    assert rotor["shortage_qty"] == 318.64 and rotor["status"] == "Shortage"
    # one order per month: Dec 156 + 28 safety - 86.96 = 97.04 -> 100 (multiple 50);
    #                      Jan 249.6 + 28 - 30.96 = 246.64 -> 250
    assert [m["net_requirement"] for m in rotor["per_month"]] == [0.0, 97.04, 246.64]
    assert [m["planned_order"] for m in rotor["per_month"]] == [0.0, 100.0, 250.0]
    assert [m["stock_after_orders"] for m in rotor["per_month"]] == [86.96, 30.96, 31.36]
    # needed 10 days before the month (subassembly 3 + machined component 7 days), ordered 15 days before that
    assert rotor["offset_days"] == 10 and rotor["lead_time_days"] == 15
    assert rotor["orders"] == [
        {"month": "Dec 2026", "qty": 100.0, "need_by_date": "2026-11-21", "order_by_date": "2026-11-06",
         "overdue": False, "value_inr": 40800.0},
        {"month": "Jan 2027", "qty": 250.0, "need_by_date": "2026-12-22", "order_by_date": "2026-12-07",
         "overdue": False, "value_inr": 102000.0}]
    assert (rotor["safety_stock"], rotor["suggested_order_qty"], rotor["order_value_inr"]) == (28.0, 350.0, 142800.0)
    assert (rotor["need_by_date"], rotor["order_by_date"]) == ("2026-11-21", "2026-11-06")
    assert rotor["supplier"] == "Synthetic Supplier 01 - castings and blanks" and rotor["order_overdue"] is False
    assert rotor["blocked"] == []
    # the substitute, with what it could spare after its own requirement and safety stock
    other = items["RM0001"]
    spare = max(0.0, other["usable"] + sum(m["incoming"] for m in other["per_month"]) - other["requirement"]
                - other["safety_stock"])
    assert rotor["substitutes"] == [{"item_code": "RM0001", "description": "Rotor FC200 type 1", "on_hand": 100.0,
                                     "ratio": 1.0, "spare_qty": pytest.approx(spare),
                                     "can_cover_qty": pytest.approx(min(spare, 318.64))}]
    # stock ordered by customers is not usable: RM0013 nets with 100 - 5
    assert (items["RM0013"]["reserved"], items["RM0013"]["on_hand"], items["RM0013"]["usable"]) == (5.0, 100.0, 95.0)
    # a generated purchased part: stock from sim_stock, synthetic true; a made item: built, never a purchase
    motor_part = items["PP-MOT-0750"]
    sim_stock = _by(dataset["sim_stock"], "item_code")
    assert motor_part["synthetic"] is True and motor_part["on_hand"] == sim_stock["PP-MOT-0750"]["on_hand_qty"]
    assert motor_part["requirement"] == 90.0 + 230.0                  # one per FG00849 and FG00653 built
    head = items["SA-TPH-123L"]
    assert (head["action"], head["make_qty"], head["requirement"], head["supplier"]) == ("Make", 90.0, 90.0, None)
    assert (head["status"], head["shortage_qty"], head["suggested_order_qty"], head["order_by_date"]) == (
        "OK", 0.0, 0.0, None)
    assert [m["make_qty"] for m in head["per_month"]] == [0.0, 30.0, 60.0] and head["orders"] == []
    # the later BOM revision: 2 mounting kits per trochoid pump from January (revision B from 01-Jan-2027)
    #   FG00849: 30 x 1.01 + 60 x 2.02; FG00653: 230 x 1.01; FG02344: 351 x 1.01
    assert items["PP-FKM-L"]["requirement"] == pytest.approx(30 * 1.01 + 60 * 2.02 + 230 * 1.01 + 351 * 1.01)
    # most urgent first, and the summary counts what the list shows
    ranks = [material_plan.STATUS_RANK[i["status"]] for i in body["items"]]
    assert ranks == sorted(ranks) and set(ranks) == {1, 2, 3}         # nothing is 'Input missing' here
    short = [i["order_by_date"] for i in body["items"] if i["status"] == "Shortage"]
    assert short == sorted(short)
    assert body["summary"] == {
        "products": 6, "components": len(body["items"]),
        "shortages": sum(i["status"] == "Shortage" for i in body["items"]),
        "order_now": sum(i["status"] == "Order now" for i in body["items"]),
        "overdue": sum(i["order_overdue"] for i in body["items"]), "blocked": 0,
        "purchase_value_inr": pytest.approx(sum(i["order_value_inr"] for i in body["items"])),
        "forecast_units": 1260.0, "planned_production": 1260.0 - 30 - 10 - 9}
    assert body["summary"]["overdue"] == sum(any(o["overdue"] for o in i["orders"]) for i in body["items"])
    for i in body["items"]:
        assert i["order_value_inr"] == pytest.approx(i["suggested_order_qty"] * i["unit_cost_inr"])
        assert i["suggested_order_qty"] == pytest.approx(sum(o["qty"] for o in i["orders"]))
        assert i["suggested_order_qty"] == pytest.approx(sum(m["planned_order"] for m in i["per_month"]))
        assert (i["status"] == "Shortage") == (i["shortage_qty"] > 0)
        assert (i["status"] == "OK") == (i["suggested_order_qty"] == 0)
        assert i["usable"] == max(0.0, i["on_hand"] - i["reserved"])
        if i["orders"]:
            first = i["orders"][0]
            assert (i["order_by_date"], i["need_by_date"]) == (first["order_by_date"], first["need_by_date"])
    # the inputs: nothing blocking; the products of the forecast that have no BOM are counted, not planned
    assert body["inputs"]["ok"] is True
    assert [(i["code"], i["severity"]) for i in body["inputs"]["issues"]] == [("outside_scope", "info")]
    assert body["inputs"]["issues"][0]["text"].startswith(
        "1 of the 7 products of the demand forecast have no bill of materials")
    assert body["inputs"]["stock"] == {
        "as_of": "2026-10-31", "from_stock_report": True, "forecast_date": "2026-10-31",
        "days_older_than_forecast": 0, "stale": False, "stale_after_days": 45, "age_days_today": 40}
    # read-only, fixed SQL: no value of the request is ever inside the SQL text; the plan reads the production BOM
    assert all(sql.lstrip().upper().startswith("SELECT") for sql, _ in fake.calls)
    assert not any("sim_ebom_lines" in sql or "ml_sales_forecast" in sql for sql, _ in fake.calls)


def test_the_three_scenarios_change_the_demand_not_the_bom(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    plans = {s: _plan(client, scenario=s) for s in ("low", "expected", "high")}
    assert [plans[s]["scenario"] for s in plans] == ["low", "expected", "high"]
    # what a scenario is called and what it is NOT: a planning case, never a range of the component's requirement
    assert [plans[s]["scenario_label"] for s in plans] == ["Lower demand", "Expected demand", "Higher demand"]
    assert plans["low"]["scenario_meaning"] == material_plan.SCENARIO_MEANING["low"]
    for body in plans.values():
        assert body["scenario_note"] == material_plan.SCENARIO_NOTE
        assert "not an 80 % range of a component's requirement" in body["scenario_note"]
        assert [s["value"] for s in body["scenarios"]] == ["low", "expected", "high"]
    units = {s: {p["product_code"]: p["forecast_units"] for p in plans[s]["products"]} for s in plans}
    assert (units["low"]["FG00849"], units["expected"]["FG00849"], units["high"]["FG00849"]) == (60.0, 120.0, 180.0)
    # the expected forecast and its range are the same in every scenario; only the demand planned changes
    for s in plans:
        pump = next(p for p in plans[s]["products"] if p["product_code"] == "FG00849")
        assert pump["expected_units"] == 120.0 and pump["per_month"][0]["low_units"] == 10.0
    made = {s: {p["product_code"]: p["planned_production"] for p in plans[s]["products"]} for s in plans}
    assert (made["low"]["FG00849"], made["expected"]["FG00849"], made["high"]["FG00849"]) == (30.0, 90.0, 150.0)
    need = {s: {i["item_code"]: i for i in plans[s]["items"]} for s in plans}
    assert set(need["low"]) == set(need["expected"]) == set(need["high"])
    for code, item in need["expected"].items():
        assert need["low"][code]["requirement"] <= item["requirement"] <= need["high"][code]["requirement"]
        assert need["low"][code]["shortage_qty"] <= item["shortage_qty"] <= need["high"][code]["shortage_qty"]
        # the same stock, supply and rules in every scenario
        for key in ("on_hand", "incoming", "safety_stock", "lead_time_days", "unit_cost_inr", "reserved"):
            assert need["low"][code][key] == item[key] == need["high"][code][key]
    # the requirement follows the planned production exactly: the BOM quantities are the same fixed assumptions
    #   low: FG00849 builds 0 / 0 / 30, FG02344 21 / 60 / 90;  high: FG00849 0 / 60 / 90, FG02344 81 / 180 / 270
    assert need["low"]["RM0008"]["requirement"] == pytest.approx((30 + 171) * 1.04)
    assert need["high"]["RM0008"]["requirement"] == pytest.approx((150 + 531) * 1.04)
    assert (plans["low"]["summary"]["purchase_value_inr"] <= plans["expected"]["summary"]["purchase_value_inr"]
            <= plans["high"]["summary"]["purchase_value_inr"])
    # a product without a range in a month: the expected forecast is used there, and the product says so
    mysql_copy(low_units=None)
    body = _plan(client, scenario="low")
    pump = next(p for p in body["products"] if p["product_code"] == "FG00849")
    assert pump["forecast_units"] == 120.0 and [i["code"] for i in pump["issues"]] == ["product_no_range"]
    assert ("product_no_range", "warning") in [(i["code"], i["severity"]) for i in body["inputs"]["issues"]]


def test_one_component_step_by_step_and_the_numbers_add_up(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    plan = _plan(client)
    r = api_get(client, "api_materials", data={"item": "rm0008", "scenario": "expected"})
    body = r.json()
    assert r.status_code == 200 and set(body) == {
        "item", "used_in", "drilldown", "error", "synthetic", "scenario", "scenario_label", "scenario_meaning",
        "scenario_note", "scenarios", "as_of", "month_definition", "months", "demand"}
    assert body["error"] is None and body["item"] == next(i for i in plan["items"] if i["item_code"] == "RM0008")
    assert body["demand"] == plan["demand"] and body["months"] == plan["months"]
    assert body["used_in"] == [
        {"product_code": "FG02344", "description": "Hydraulic motor TX-123-2C 3.7kW (415V 50Hz)", "qty_per_unit": 1.04,
         "forecast_units": 360.0, "planned_production": 351.0, "requirement": 365.04,
         "path": ["FG02344", "SA-HMR-123L", "MC-HMRT-RM0008"], "qty_change": None},
        {"product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)", "qty_per_unit": 1.04,
         "forecast_units": 120.0, "planned_production": 90.0, "requirement": 93.6,
         "path": ["FG00849", "SA-TPH-123L", "MC-TPRT-RM0008"], "qty_change": None}]
    assert sum(u["requirement"] for u in body["used_in"]) == pytest.approx(body["item"]["requirement"])
    drill = body["drilldown"]
    assert set(drill) == {"demand", "bom", "stock", "netting", "orders", "checks"}
    # 1-3. product demand -> finished stock -> planned production, with the forecast row behind every number
    pump = next(p for p in drill["demand"] if p["product_code"] == "FG00849")
    assert (pump["method"], pump["model_version"], pump["finished_stock"]) == ("Seasonal naive", "demand-v1", 30.0)
    assert pump["per_month"] == [
        {"month": "Nov 2026", "forecast_id": 4, "forecast_units": 20.0, "low_units": 10.0, "high_units": 30.0,
         "demand": 20.0, "scheduled_receipts": 0.0, "stock_used": 20.0, "planned_production": 0.0,
         "bom_revision": None},
        {"month": "Dec 2026", "forecast_id": 5, "forecast_units": 40.0, "low_units": 20.0, "high_units": 60.0,
         "demand": 40.0, "scheduled_receipts": 0.0, "stock_used": 10.0, "planned_production": 30.0,
         "bom_revision": "A"},
        {"month": "Jan 2027", "forecast_id": 6, "forecast_units": 60.0, "low_units": 30.0, "high_units": 90.0,
         "demand": 60.0, "scheduled_receipts": 0.0, "stock_used": 0.0, "planned_production": 60.0,
         "bom_revision": "B"}]
    # 4. the BOM: the revision, quantity and scrap of every level of the path
    way = next(b for b in drill["bom"] if b["product_code"] == "FG00849")
    assert way["path"] == ["FG00849", "SA-TPH-123L", "MC-TPRT-RM0008"] and way["qty_per_unit"] == 1.04
    assert way["levels"] == [
        {"parent": "FG00849", "component": "SA-TPH-123L", "revision": "A", "qty_per": 1.0, "scrap_pct": 0.0,
         "gross_qty_per": 1.0},
        {"parent": "SA-TPH-123L", "component": "MC-TPRT-RM0008", "revision": "A", "qty_per": 1.0, "scrap_pct": 0.0,
         "gross_qty_per": 1.0},
        {"parent": "MC-TPRT-RM0008", "component": "RM0008", "revision": "A", "qty_per": 1.0, "scrap_pct": 4.0,
         "gross_qty_per": 1.04}]
    assert [(m["planned_production"], m["revisions"], m["gross"], m["requirement"]) for m in way["per_month"]] == [
        (0.0, ["A", "A", "A"], 0.0, 0.0), (30.0, ["A", "A", "A"], 31.2, 31.2), (60.0, ["B", "A", "A"], 62.4, 62.4)]
    for m in range(3):
        assert sum(b["per_month"][m]["requirement"] for b in drill["bom"]) == pytest.approx(
            body["item"]["per_month"][m]["requirement"])
    # 5. stock, reserved and incoming supply
    assert drill["stock"] == {"as_of": "2026-10-31", "on_hand": 100.0, "reserved": 0.0, "usable": 100.0,
                              "incoming": 40.0, "safety_stock": 28.0, "min_order_qty": 50.0, "order_multiple": 50.0,
                              "lead_time_days": 15, "offset_days": 10}
    # 6. the net requirement of every month, 7. the orders
    assert drill["netting"] == [
        {"month": "Nov 2026", "stock_start": 100.0, "incoming": 40.0, "available": 140.0, "requirement": 53.04,
         "safety_stock": 28.0, "net_requirement": 0.0, "planned_order": 0.0, "stock_end": 86.96,
         "shortage_without_order": 0.0},
        {"month": "Dec 2026", "stock_start": 86.96, "incoming": 0.0, "available": 86.96, "requirement": 156.0,
         "safety_stock": 28.0, "net_requirement": 97.04, "planned_order": 100.0, "stock_end": 30.96,
         "shortage_without_order": 69.04},
        {"month": "Jan 2027", "stock_start": 30.96, "incoming": 0.0, "available": 30.96, "requirement": 249.6,
         "safety_stock": 28.0, "net_requirement": 246.64, "planned_order": 250.0, "stock_end": 31.36,
         "shortage_without_order": 249.6}]
    for step in drill["netting"]:
        assert step["stock_start"] + step["incoming"] == pytest.approx(step["available"])
        assert max(0.0, step["requirement"] + step["safety_stock"] - step["available"]) == pytest.approx(
            step["net_requirement"])
        assert step["available"] + step["planned_order"] - step["requirement"] == pytest.approx(step["stock_end"])
    assert drill["orders"] == body["item"]["orders"]
    assert len(drill["checks"]) == 6 and all(c["ok"] is True for c in drill["checks"])
    # a revision that changes the quantity is said
    kit = _plan(client, item="PP-FKM-L")
    by_product = {u["product_code"]: u for u in kit["used_in"]}
    assert by_product["FG00849"]["qty_per_unit"] == 1.01 and by_product["FG00849"]["path"] == ["FG00849"]
    assert by_product["FG00849"]["qty_change"] == "2.02 per unit from Jan 2027"
    assert sum(u["requirement"] for u in kit["used_in"]) == pytest.approx(kit["item"]["requirement"])
    assert all(c["ok"] is not False for c in kit["drilldown"]["checks"])
    # a made item: the quantity to make, no purchase - the check of the months' orders does not apply
    head = _plan(client, item="SA-TPH-123L")
    assert head["item"]["action"] == "Make" and head["drilldown"]["orders"] == []
    assert [c["ok"] for c in head["drilldown"]["checks"]] == [True, True, True, True, None, True]
    # the scenario reaches the detail too
    low = _plan(client, item="RM0008", scenario="low")
    assert low["scenario"] == "low" and low["scenario_label"] == "Lower demand"
    assert low["used_in"][0]["forecast_units"] == 180.0 and low["used_in"][0]["planned_production"] == 171.0
    # not a component of the plan: a finished product, a substitute nothing uses, an unknown code
    for item in ("FG00849", "RM9999"):
        r = api_get(client, "api_materials", data={"item": item})
        assert r.status_code == 404 and r.json()["item"] is None and r.json()["used_in"] == []
        assert r.json()["error"] == materials.NO_ITEM.format(item=item)


def test_a_stale_stock_report_shows_requirements_but_no_order(client, user, mysql_copy):
    client.force_login(user)
    # the forecast's data goes to 15-Dec, the stock report is of 31-Oct: exactly 45 days is still accepted
    mysql_copy(data_to=D(2026, 12, 15))
    body = _plan(client)
    assert body["inputs"]["stock"]["days_older_than_forecast"] == 45 and body["inputs"]["stock"]["stale"] is False
    assert body["summary"]["blocked"] == 0 and body["summary"]["purchase_value_inr"] > 0
    # one day more: out of date
    mysql_copy(data_to=D(2026, 12, 16))
    body = _plan(client)
    assert body["ready"] is True and body["inputs"]["ok"] is False
    issue = body["inputs"]["issues"][0]
    assert (issue["code"], issue["severity"]) == ("stale_stock", "blocking")
    assert issue["text"] == ("The stock report (2026-10-31) is 46 days older than the data of the demand forecast "
                             "(2026-12-16); over 45 days it is treated as out of date. Requirements are shown, but "
                             "no shortage and no order is suggested until a newer stock report is loaded.")
    bought = [i for i in body["items"] if i["action"] == "Buy"]
    assert bought and all(_no_order(i) and [b["code"] for b in i["blocked"]] == ["stale_stock"] for i in bought)
    assert all(i["requirement"] > 0 for i in bought if i["item_code"] in ("RM0008", "PP-MOT-0750"))
    assert body["summary"]["blocked"] == len(bought) and body["summary"]["purchase_value_inr"] == 0
    assert (body["summary"]["shortages"], body["summary"]["order_now"], body["summary"]["overdue"]) == (0, 0, 0)
    assert body["items"][0]["status"] == "Input missing"               # on top of the list
    one = _plan(client, item="RM0008")
    assert _no_order(one["item"]) and one["drilldown"]["orders"] == []
    assert all(n["planned_order"] == 0 for n in one["drilldown"]["netting"])
    # no stock report at all (every report is dated after today): the existing items' stock is unknown
    fake = mysql_copy()
    fake.conn.execute("UPDATE fact_stock_ledger SET report_date = '2027-06-30'")
    body = _plan(client)
    codes = [i["code"] for i in body["inputs"]["issues"]]
    assert "missing_stock_report" in codes and "missing_stock" in codes and body["inputs"]["ok"] is False
    items = {i["item_code"]: i for i in body["items"]}
    assert _no_order(items["RM0008"]) and [b["code"] for b in items["RM0008"]["blocked"]] == ["missing_stock"]
    assert items["PP-MOT-0750"]["blocked"] == []                       # a generated item has its own stock figure
    assert all(p["finished_stock"] is None and [i["code"] for i in p["issues"]] == ["finished_stock_unknown"]
               for p in body["products"])
    assert body["inputs"]["finished_stock"]["known"] is False
    assert all(p["planned_production"] == p["forecast_units"] - p["finished_incoming"] for p in body["products"])


def test_a_missing_bom_item_or_forecast_is_shown_and_gets_no_order(client, user, mysql_copy, dataset):
    client.force_login(user)
    mysql_copy()
    full = {i["item_code"]: i for i in _plan(client)["items"]}
    # 1. a forecast product without a bill of materials (its BOM headers are gone)
    headers = [h for h in dataset["sim_bom_headers"] if h["parent_item_code"] != "FG00653"]
    mysql_copy(change={"sim_bom_headers": headers})
    body = _plan(client)
    coolant = next(p for p in body["products"] if p["product_code"] == "FG00653")
    assert [i["code"] for i in coolant["issues"]] == ["product_missing_bom"]
    assert coolant["issues"][0]["text"] == materials.ISSUE_TEXT["product_missing_bom"]
    assert coolant["planned_production"] == 230.0 and all(m["bom_revision"] is None for m in coolant["per_month"])
    issue = next(i for i in body["inputs"]["issues"] if i["code"] == "product_missing_bom")
    assert issue["products"] == ["FG00653"] and issue["severity"] == "blocking" and body["inputs"]["ok"] is False
    assert "SA-CPE-166L" not in {i["item_code"] for i in body["items"]}          # its own subassembly: not planned
    # 2. a BOM component that is missing from the item master
    mysql_copy(change={"sim_items": [i for i in dataset["sim_items"] if i["item_code"] != "PP-MOT-0750"]})
    body = _plan(client)
    items = {i["item_code"]: i for i in body["items"]}
    motor = items["PP-MOT-0750"]
    assert _no_order(motor) and [b["code"] for b in motor["blocked"]] == ["missing_item"]
    assert motor["blocked"][0]["text"] == material_plan.BLOCK_TEXT["missing_item"]
    assert motor["requirement"] == full["PP-MOT-0750"]["requirement"] and motor["description"] == "PP-MOT-0750"
    issue = next(i for i in body["inputs"]["issues"] if i["code"] == "missing_item")
    assert issue["items"] == ["PP-MOT-0750"] and body["summary"]["blocked"] == 1 and body["items"][0] == motor
    assert items["RM0008"] == full["RM0008"]                            # the others are planned as before
    assert _plan(client, item="PP-MOT-0750")["item"] == motor
    # 3. a bought item without planning data (no lead time)
    mysql_copy(change={"sim_item_planning": [p for p in dataset["sim_item_planning"] if p["item_code"] != "RM0008"]})
    rotor = next(i for i in _plan(client)["items"] if i["item_code"] == "RM0008")
    assert _no_order(rotor) and [b["code"] for b in rotor["blocked"]] == ["missing_planning"]
    assert rotor["lead_time_days"] is None and rotor["requirement"] == full["RM0008"]["requirement"]
    # 4. a BOM line in a unit that is not the item's unit
    lines = [{**line, "uom": "KG"} if line["component_item_code"] == "RM0008" else line
             for line in dataset["sim_mbom_lines"]]
    mysql_copy(change={"sim_mbom_lines": lines})
    rotor = next(i for i in _plan(client)["items"] if i["item_code"] == "RM0008")
    assert _no_order(rotor) and [b["code"] for b in rotor["blocked"]] == ["unit_mismatch"]
    assert "the BOM line is in 'KG', the item in 'EA'" in rotor["blocked"][0]["text"] and rotor["requirement"] == 0
    # 5. a product of the plan without forecast rows, and one with a month missing
    rows = [row for row in _forecast() if row["product_code"] != "FG01241"
            and not (row["product_code"] == "FG01581" and row["forecast_month"] == "Dec 2026")]
    mysql_copy(change={"ml_demand_forecast": rows})
    body = _plan(client)
    products = {p["product_code"]: p for p in body["products"]}
    assert [i["code"] for i in products["FG01241"]["issues"]] == ["product_missing_forecast"]
    assert (products["FG01241"]["forecast_units"], products["FG01241"]["planned_production"],
            products["FG01241"]["expected_units"]) == (0.0, 0.0, None)
    assert [i["code"] for i in products["FG01581"]["issues"]] == ["product_missing_months"]
    assert [m["forecast_units"] for m in products["FG01581"]["per_month"]] == [30.0, None, 90.0]
    severities = {i["code"]: i["severity"] for i in body["inputs"]["issues"]}
    assert severities["product_missing_forecast"] == "blocking" and severities["product_missing_months"] == "warning"
    assert "SA-TPH-368S" not in {i["item_code"] for i in body["items"]}
    # 6. a loop in the bill of materials: nothing at all
    line = next(line for line in dataset["sim_mbom_lines"] if line["bom_id"] == "MBOM-MC-TPRT-RM0008-A")
    loop = [*dataset["sim_mbom_lines"], {**line, "line_no": 99, "component_item_code": "FG00849"}]
    mysql_copy(change={"sim_mbom_lines": loop})
    body = _plan(client)
    assert body["ready"] is False and body["items"] == [] and body["inputs"]["issues"][0]["code"] == "bom_cycle"
    assert "FG00849 -> SA-TPH-123L -> MC-TPRT-RM0008 -> FG00849" in body["inputs"]["issues"][0]["text"]


def test_a_month_that_ended_before_the_stock_date_is_not_planned_again(client, user, mysql_copy):
    client.force_login(user)
    fake = mysql_copy()
    # a newer stock report, of 30-Nov: November's demand is already in that stock figure
    fake.conn.execute("UPDATE fact_stock_ledger SET report_date = '2026-11-30' WHERE report_date = '2026-10-31'")
    body = _plan(client)
    assert body["as_of"] == "2026-11-30" and body["months_skipped"] == ["Nov 2026"]
    assert [m["month"] for m in body["months"]] == ["Dec 2026", "Jan 2027"]
    pump = next(p for p in body["products"] if p["product_code"] == "FG00849")
    assert pump["forecast_units"] == 100.0 and [m["month"] for m in pump["per_month"]] == ["Dec 2026", "Jan 2027"]
    # every month over: nothing left to plan, and it says so
    fake.conn.execute("UPDATE fact_stock_ledger SET report_date = '2026-12-09' WHERE report_date = '2026-11-30'")
    fake.conn.execute("UPDATE ml_demand_forecast SET month_start = '2026-11-01', month_end = '2026-11-30', "
                      "forecast_month = 'Nov 2026'")
    body = _plan(client)
    assert body["ready"] is False and body["inputs"]["issues"][0]["code"] == "no_months"


def test_the_plan_is_kept_a_while_and_read_again_after_it(client, user, mysql_copy, monkeypatch):
    """14-Dec: about 1,100 products take some seconds - a scenario's plan is kept CACHE_SECONDS per day."""
    client.force_login(user)
    fake = mysql_copy()
    monkeypatch.setattr(materials, "CACHE_SECONDS", 600)
    first = _plan(client)
    reads = len(fake.calls)
    assert _plan(client) == first and len(fake.calls) == reads                     # kept: nothing read again
    r = api_get(client, "api_materials", data={"item": "RM0008"})
    assert r.status_code == 200 and len(fake.calls) == reads                       # the detail uses the same plan
    _plan(client, scenario="high")
    assert len(fake.calls) > reads                                                  # another scenario: read
    reads = len(fake.calls)
    materials.clear_cache()
    assert _plan(client) == first and len(fake.calls) > reads                      # cleared: read again
    reads = len(fake.calls)
    monkeypatch.setattr(materials, "CACHE_SECONDS", 0)
    _plan(client)
    assert len(fake.calls) > reads                                                  # older than CACHE_SECONDS: read


def test_a_product_without_a_forecast_that_never_sold_is_only_a_note(client, user, mysql_copy, dataset):
    """14-Dec: 41 of the 1,101 products never sold, so the demand forecast has no row for them - nothing is missing.
    A product without a forecast that did sell stays an input missing; without the invoice table nothing changes."""
    client.force_login(user)
    ids = {p["product_code"]: p["product_id"] for p in _products()}
    rows = [row for row in _forecast() if row["product_code"] not in ("FG01241", "FG01581")]
    sales = [{"invoice_line_id": 1, "product_id": ids["FG01581"], "quantity": 3.0}]      # FG01581 sold, FG01241 never
    mysql_copy(change={"ml_demand_forecast": rows, "fact_invoice_lines": sales})
    body = _plan(client)
    products = {p["product_code"]: p for p in body["products"]}
    assert [i["code"] for i in products["FG01241"]["issues"]] == ["product_never_sold"]
    assert products["FG01241"]["issues"][0]["text"].startswith("Never sold (no invoice line in the data)")
    assert products["FG01241"]["planned_production"] == 0.0
    assert [i["code"] for i in products["FG01581"]["issues"]] == ["product_missing_forecast"]
    issues = {i["code"]: i for i in body["inputs"]["issues"]}
    assert issues["product_never_sold"]["severity"] == "info" and issues["product_never_sold"]["products"] == ["FG01241"]
    assert issues["product_missing_forecast"]["severity"] == "blocking" and body["inputs"]["ok"] is False
    # only never-sold products: the plan's inputs are fine
    mysql_copy(change={"ml_demand_forecast": [r for r in _forecast() if r["product_code"] != "FG01241"],
                       "fact_invoice_lines": sales})
    body = _plan(client)
    assert body["inputs"]["ok"] is True and [i["code"] for i in body["inputs"]["issues"]
                                             if i["severity"] != "info"] == []
