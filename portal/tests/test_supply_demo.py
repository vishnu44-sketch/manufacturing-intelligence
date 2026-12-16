"""Supply paths of bought material (15-Dec): the SYNTHETIC purchasing records of ml/supply_demo.py.

- the generated data meets every rule of verify() (docs_design/supply_paths_data_model.md, section 6), and each
  rule's check finds a deliberately broken row
- the same rows on every run (fixed seed), whatever the order of the input lots
- the three paths: 'Buy' (supplier -> our stores), 'Buy + outside process' (casting -> our stores -> heat treater ->
  our stores), 'Buy, direct to subcontractor' (bar supplier -> heat treater -> our stores)
- vendor-held stock at the stock date from open outside-processing orders; rejections returned to the supplier;
  material + service invoices = the lot's price x quantity
- only its own sim_* tables inside ss_gold; --dry-run writes nothing; a failed check writes nothing

Small fake inputs (items, planning, suppliers and supplier lots made up here). No MySQL. Run with:
    python -m pytest -q portal/tests/test_supply_demo.py
"""
import copy
import datetime
import random
import re
import sys

import pytest

from ml import db, supply_demo as demo

D = datetime.date
DT = datetime.datetime
STOCK_DATE = D(2026, 10, 31)

ITEMS = [   # code, type, material, uom, supplier, lead time, lot qty, price
    ("RM0006", "Raw stock", "Casing FC200", "EA", "SUP01", 30, 600, 115.0),
    ("RM0011", "Raw stock", "Casing FC200", "EA", "SUP01", 30, 300, 430.0),
    ("RM0002", "Raw stock", "Shaft FC200", "EA", "SUP02", 30, 600, 1600.0),
    ("RM0014", "Raw stock", "Shaft FC200", "EA", "SUP02", 22, 400, 440.0),
    ("RM0001", "Raw stock", "Rotor FC200", "EA", "SUP01", 30, 500, 600.0),
    ("PP-MOT-0750", "Purchased part", None, "EA", "SUP03", 45, 40, 5200.0),
    ("PP-BRG-L", "Purchased part", None, "EA", "SUP04", 30, 800, 180.0),
    ("PP-FST-S", "Purchased part", None, "SET", "SUP05", 20, 1000, 35.0),
    ("CO00001", "Consumable", "Packing tape", "EA", "SUP06", 15, 50, 90.0),
]
SUPPLIERS = [{"supplier_id": f"SUP0{n}", "supplier_name": f"Synthetic Supplier 0{n}", "synthetic": "Y"}
             for n in range(1, 7)]


def _inputs():
    items, planning, lots = [], [], []
    for code, kind, material, uom, supplier, lead, qty, price in ITEMS:
        items.append({"item_code": code, "description": f"{material or code} (test item)", "item_type": kind,
                      "make_or_buy": "Buy", "uom": uom, "material": material, "std_cost_inr": price})
        planning.append({"item_code": code, "supplier_id": supplier, "lead_time_days": lead,
                         "min_order_qty": 50.0, "order_multiple": 50.0, "unit_cost_inr": price})
        rng = random.Random(code)
        day, n = D(2024, 4, 2) + datetime.timedelta(days=rng.randint(0, 20)), 0
        while day < D(2026, 10, 22):
            if day.weekday() != 6:
                n += 1
                lots.append({"lot_no": f"LOT-{code}-{n:03d}", "item_code": code, "lot_kind": "Supplier delivery",
                             "supplier_id": supplier,
                             "received_at": DT.combine(day, datetime.time(10)) + datetime.timedelta(minutes=rng.randint(0, 300)),
                             "received_qty": float(qty * rng.choice((1, 1, 2))),
                             "unit_price_inr": round(price * rng.uniform(0.95, 1.05), 2),
                             "supplier_batch": f"HT{rng.randint(10000, 99999)}",
                             "certificate_doc": f"MTC-LOT-{code}-{n:03d}" if kind == "Raw stock" else None})
            day += datetime.timedelta(days=rng.randint(30, 50))
    # a made lot of the production demo: not a supplier delivery, never part of the supply paths
    lots.append({"lot_no": "FL-TP-0001-CS", "item_code": "RM0006", "lot_kind": "Production receipt",
                 "supplier_id": None, "received_at": DT(2025, 1, 1, 12), "received_qty": 10.0,
                 "unit_price_inr": 200.0, "supplier_batch": None, "certificate_doc": None})
    return {"lots": lots, "items": items, "planning": planning, "suppliers": SUPPLIERS, "stock_date": STOCK_DATE}


INPUTS = _inputs()
SUPPLIER_LOTS = {lot["lot_no"]: lot for lot in INPUTS["lots"] if lot["lot_kind"] == "Supplier delivery"}


@pytest.fixture(scope="module")
def dataset():
    return demo.build(_inputs())


@pytest.fixture(scope="module")
def many_rejections():
    return demo.build(_inputs(), reject_share=0.5)


def _check(tables, inputs=INPUTS):
    return demo.verify(tables, inputs)


def _by(rows, key):
    return {row[key]: row for row in rows}


def _path_of(code):
    return demo.supply_policy(next(i for i in INPUTS["items"] if i["item_code"] == code))


# ---------- the rules ----------

def test_every_rule_holds_on_the_generated_data(dataset, many_rejections):
    assert _check(dataset) == []
    assert _check(many_rejections) == []
    assert set(dataset) == {t.name for t in demo.TABLES}
    for table in demo.TABLES:
        assert dataset[table.name], table.name
        assert all(row["synthetic"] == "Y" and row["source"] for row in dataset[table.name])
        assert all(set(row) == set(table.column_names) for row in dataset[table.name])


def _broken(dataset, change):
    copied = copy.deepcopy(dataset)
    change(copied)
    return copied


def _first(rows, **where):
    return next(r for r in rows if all(r[k] == v for k, v in where.items()))


def _open_osp(t):
    return _first(t["sim_outside_process_orders"], status="At vendor")


def _closed_osp(t, path="Our material"):
    return next(o for o in t["sim_outside_process_orders"] if o["status"] == "Returned" and o["osp_path"] == path
                and o["loss_qty"])


def _rejected_grn(t):
    return next(g for g in t["sim_goods_receipts"] if g["rejected_qty"])


def break_unmarked(t):
    t["sim_goods_receipts"][0]["synthetic"] = "N"


def break_two_po_lines(t):                    # rule 1: a lot on two material PO lines
    line = copy.deepcopy(_first(t["sim_purchase_order_lines"], po_kind="Material", supply_policy="Buy"))
    line["line_no"] = 99
    t["sim_purchase_order_lines"].append(line)


def break_wrong_path(t):                      # rule 1: a casing lot on a 'Buy' line
    _first(t["sim_purchase_order_lines"], po_kind="Material", item_code="RM0006")["supply_policy"] = "Buy"


def break_accepted(t):                        # rule 2: accepted != the lot's received_qty
    g = _first(t["sim_goods_receipts"], creates_lot="Y", grn_kind="Supplier delivery")
    g["accepted_qty"] += 1
    g["delivered_qty"] += 1


def break_delivered(t):                       # rule 2: delivered != accepted + rejected
    _rejected_grn(t)["delivered_qty"] += 1


def break_osp_balance(t):                     # rule 3: sent != returned + loss + held
    _closed_osp(t)["loss_qty"] += 1


def break_vendor_stock(t):                    # rule 4: a move into the vendor that no open order holds
    move = copy.deepcopy(_first(t["sim_vendor_stock_moves"], move_type="Dispatch to vendor"))
    move["move_no"], move["osp_no"] = "MV-999999", None
    t["sim_vendor_stock_moves"].append(move)


def break_return_before_dispatch(t):          # rule 5: returned before it was dispatched
    o = _closed_osp(t)
    o["dispatched_at"] = o["returned_at"] + datetime.timedelta(hours=1)


def break_dispatch_before_receipt(t):         # rule 5: dispatched before the casting was received
    o = _closed_osp(t)
    g = _by(t["sim_goods_receipts"], "grn_no")[o["material_grn_no"]]
    o["dispatched_at"] = g["received_at"] - datetime.timedelta(hours=2)


def break_invoice_amount(t):                  # rule 6: amount != billed x price
    t["sim_supplier_invoices"][0]["amount_inr"] += 5


def break_price_split(t):                     # rule 6: material + service != the lot's value
    inv = _first(t["sim_supplier_invoices"], invoice_kind="Service")
    inv["unit_price_inr"] += 3
    inv["amount_inr"] = round(inv["billed_qty"] * inv["unit_price_inr"], 2)
    for r in t["sim_purchase_order_lines"]:      # the PO price follows, so only the lot value differs
        if (r["po_no"], r["line_no"]) == (inv["po_no"], inv["po_line_no"]):
            r["unit_price_inr"] = inv["unit_price_inr"]


def break_unexplained(t):                     # rule 6: a difference without a note
    inv = next(i for i in t["sim_supplier_invoices"] if i["match_note"])
    inv["match_note"], inv["match_status"] = None, "Matched"


def break_owner(t):                           # rule 7: an unknown owner
    t["sim_vendor_stock_moves"][0]["owner"] = "Somebody"


def break_location(t):                        # rule 7: an open order said to be at our stores
    _open_osp(t)["current_location"] = demo.STORES


def break_rejection_kept(t):                  # rule 8: rejected pieces never went back
    g = _rejected_grn(t)
    t["sim_vendor_stock_moves"] = [m for m in t["sim_vendor_stock_moves"]
                                   if not (m["grn_no"] == g["grn_no"] and m["move_type"].startswith("Rejected"))]


def break_part_approval(t):                   # rule 9: supplier part approved after the order
    part = t["sim_supplier_parts"][0]
    part["approved_at"] = STOCK_DATE


def break_key(t):                             # rule 9: a lot that does not exist
    _first(t["sim_supplier_invoices"], invoice_kind="Material")["lot_no"] = "LOT-NOPE-001"


@pytest.mark.parametrize("change, rule, words", [
    (break_unmarked, 0, "not marked synthetic"),
    (break_two_po_lines, 1, "material PO lines"),
    (break_wrong_path, 1, "another path"),
    (break_accepted, 2, "received_qty"),
    (break_delivered, 2, "accepted + rejected"),
    (break_osp_balance, 3, "returned"),
    (break_vendor_stock, 4, "vendor stock"),
    (break_return_before_dispatch, 5, "before it was dispatched"),
    (break_dispatch_before_receipt, 5, "before it was received"),
    (break_invoice_amount, 6, "billed x price"),
    (break_price_split, 6, "lot price x qty"),
    (break_unexplained, 6, "not explained"),
    (break_owner, 7, "unknown owner"),
    (break_location, 7, "location"),
    (break_rejection_kept, 8, "returned to the supplier"),
    (break_part_approval, 9, "approved before the order"),
    (break_key, 9, "LOT-NOPE-001"),
])
def test_each_check_finds_a_broken_row(many_rejections, change, rule, words):
    problems = _check(_broken(many_rejections, change))
    mine = [p for p in problems if p.startswith(f"rule {rule}:")]
    assert mine, problems[:5]
    assert any(words in p for p in mine), mine[:5]


def test_a_supply_policy_in_sim_items_that_disagrees_is_found(dataset):
    inputs = _inputs()
    next(i for i in inputs["items"] if i["item_code"] == "RM0002")["supply_policy"] = "Buy"
    assert any(p.startswith("rule 1:") and "supply_policy" in p for p in demo.verify(dataset, inputs))
    for item in inputs["items"]:
        item["supply_policy"] = demo.supply_policy(item)
    assert demo.verify(dataset, inputs) == []


# ---------- the same rows on every run ----------

def test_the_same_rows_on_every_run(dataset):
    assert demo.build(_inputs()) == dataset
    shuffled = _inputs()
    random.Random(7).shuffle(shuffled["lots"])
    assert demo.build(shuffled) == dataset


# ---------- the three paths ----------

def test_every_supplier_lot_has_one_path_one_po_line_and_one_receipt_that_is_the_lot(dataset):
    lines = [r for r in dataset["sim_purchase_order_lines"] if r["po_kind"] == "Material" and r["lot_no"]]
    assert sorted(r["lot_no"] for r in lines) == sorted(SUPPLIER_LOTS)
    made = [g for g in dataset["sim_goods_receipts"] if g["creates_lot"] == "Y"]
    assert sorted(g["lot_no"] for g in made) == sorted(SUPPLIER_LOTS)
    for g in made:
        lot = SUPPLIER_LOTS[g["lot_no"]]
        assert g["accepted_qty"] == lot["received_qty"] and g["received_at"] == lot["received_at"]
        assert g["received_at_location"] == demo.STORES
    assert "FL-TP-0001-CS" not in {r["lot_no"] for r in dataset["sim_purchase_order_lines"]}


def test_the_policy_rule():
    assert _path_of("RM0006") == _path_of("RM0011") == "Buy + outside process"
    assert _path_of("RM0002") == _path_of("RM0014") == "Buy, direct to subcontractor"
    assert {_path_of(c) for c in ("RM0001", "PP-MOT-0750", "PP-BRG-L", "CO00001")} == {"Buy"}
    assert demo.supply_policy({"item_type": "Machined component", "material": "Casing FC200"}) == "Buy"
    assert demo.LOCAL_SUPPLY_POLICY_BY_MATERIAL == {
        "Casing FC200": "Buy + outside process", "Casing ADC12": "Buy + outside process",
        "Cast iron housing blank": "Buy + outside process", "Shaft FC200": "Buy, direct to subcontractor"}
    for material, policy in demo.LOCAL_SUPPLY_POLICY_BY_MATERIAL.items():
        assert demo.SUPPLY_POLICY_BY_MATERIAL.get(material) == policy


def test_the_local_rule_is_used_when_bom_demo_has_none(monkeypatch):
    monkeypatch.setitem(sys.modules, "ml.bom_demo", None)       # the import fails
    table, source = demo._policy_table()
    assert table == demo.LOCAL_SUPPLY_POLICY_BY_MATERIAL and "LOCAL" in source


def test_buy_path_supplier_to_our_stores(dataset):
    lot_no = next(n for n, lot in SUPPLIER_LOTS.items() if lot["item_code"] == "PP-MOT-0750")
    line = _first(dataset["sim_purchase_order_lines"], lot_no=lot_no, po_kind="Material")
    assert line["ship_to"] == demo.STORES and line["osp_no"] is None and line["vendor_id"] == "SUP03"
    assert line["due_date"] == line["order_date"] + datetime.timedelta(days=45)
    grns = [g for g in dataset["sim_goods_receipts"] if g["lot_no"] == lot_no]
    assert len(grns) == 1 and grns[0]["grn_kind"] == "Supplier delivery" and grns[0]["creates_lot"] == "Y"
    assert not [o for o in dataset["sim_outside_process_orders"] if o["item_code"] == "PP-MOT-0750"]
    moves = [m["move_type"] for m in dataset["sim_vendor_stock_moves"] if m["lot_no"] == lot_no]
    assert moves[0] == "Supplier delivery to us" and set(moves) <= {"Supplier delivery to us",
                                                                   "Rejected - returned to supplier"}


def test_outside_process_path_our_casting_goes_to_the_heat_treater(dataset):
    lot_no = next(n for n, lot in SUPPLIER_LOTS.items() if lot["item_code"] == "RM0006")
    o = _first(dataset["sim_outside_process_orders"], lot_no=lot_no)
    assert (o["osp_path"], o["vendor_id"], o["operation"]) == ("Our material", "SUB01", "Stress relieving")
    grns = _by(dataset["sim_goods_receipts"], "grn_no")
    material, back = grns[o["material_grn_no"]], grns[o["return_grn_no"]]
    assert material["received_at_location"] == demo.STORES and material["creates_lot"] == "N"
    assert material["received_at"] < o["dispatched_at"] < o["returned_at"] == back["received_at"]
    assert back["grn_kind"] == "Return from outside processing" and back["accepted_qty"] == SUPPLIER_LOTS[lot_no]["received_qty"]
    line = _first(dataset["sim_purchase_order_lines"], lot_no=lot_no, po_kind="Material")
    assert line["ship_to"] == demo.STORES and line["supply_policy"] == "Buy + outside process"
    moves = [m["move_type"] for m in sorted(dataset["sim_vendor_stock_moves"], key=lambda m: m["move_no"])
             if m["osp_no"] == o["osp_no"] and not m["move_type"].startswith("Rejected")]
    assert moves[:3] == ["Supplier delivery to us", "Dispatch to vendor", "Return from vendor"]
    assert all(m["owner"] == demo.OWNER for m in dataset["sim_vendor_stock_moves"]
               if m["osp_no"] == o["osp_no"] and m["move_type"] != "Rejected - returned to supplier")


def test_direct_path_the_bar_supplier_delivers_to_the_heat_treater(dataset):
    lot_no = next(n for n, lot in SUPPLIER_LOTS.items() if lot["item_code"] == "RM0002")
    o = _first(dataset["sim_outside_process_orders"], lot_no=lot_no)
    assert (o["osp_path"], o["vendor_id"], o["operation"]) == ("Direct delivery", "SUB02", "Annealing")
    line = _first(dataset["sim_purchase_order_lines"], lot_no=lot_no, po_kind="Material")
    assert line["ship_to"] == "SUB02" and _by(dataset["sim_purchase_orders"], "po_no")[line["po_no"]]["ship_to"] == "SUB02"
    g = _by(dataset["sim_goods_receipts"], "grn_no")[o["material_grn_no"]]
    assert g["grn_kind"] == "Supplier delivery at subcontractor" and g["received_at_location"] == "SUB02"
    assert g["owner_after"] == demo.OWNER and g["rejected_qty"] == 0
    first = _first(dataset["sim_vendor_stock_moves"], osp_no=o["osp_no"])
    assert (first["move_type"], first["from_location"], first["to_location"], first["owner_before"], first["owner"]) == \
        ("Supplier delivery to subcontractor", "SUP02", "SUB02", "SUP02", demo.OWNER)
    assert not [m for m in dataset["sim_vendor_stock_moves"]
                if m["osp_no"] == o["osp_no"] and m["move_type"] == "Dispatch to vendor"]
    assert o["returned_qty"] == SUPPLIER_LOTS[lot_no]["received_qty"]


def test_losses_at_the_vendor_are_small_and_recorded(dataset):
    orders = [o for o in dataset["sim_outside_process_orders"] if o["status"] == "Returned"]
    assert orders and any(o["loss_qty"] for o in orders)
    for o in orders:
        assert o["loss_qty"] <= 0.01 * o["sent_qty"] + 1e-9
        assert bool(o["loss_qty"]) == bool(o["loss_reason"])
        losses = [m for m in dataset["sim_vendor_stock_moves"] if m["osp_no"] == o["osp_no"] and m["move_type"] == "Loss at vendor"]
        assert sum(m["qty"] for m in losses) == o["loss_qty"]
        assert all(m["to_location"] == demo.LOSS_LOCATION for m in losses)


# ---------- vendor-held stock ----------

def test_vendor_held_stock_at_the_stock_date(dataset):
    open_ = [o for o in dataset["sim_outside_process_orders"] if o["status"] == "At vendor"]
    assert len(open_) == 2 * demo.OPEN_OSP_PER_PATH
    assert {o["osp_path"] for o in open_} == {"Our material", "Direct delivery"}
    for o in open_:
        assert o["lot_no"] is None and o["returned_at"] is None and o["held_qty"] == o["sent_qty"] > 0
        assert o["current_location"] == o["vendor_id"] and o["owner"] == demo.OWNER
        assert STOCK_DATE - datetime.timedelta(days=21) <= o["dispatched_at"].date() <= STOCK_DATE
        g = _by(dataset["sim_goods_receipts"], "grn_no")[o["material_grn_no"]]
        assert g["lot_no"] is None and g["creates_lot"] == "N"        # new material, not a lot yet
        assert not [i for i in dataset["sim_supplier_invoices"] if i["osp_no"] == o["osp_no"] and i["invoice_kind"] == "Service"]
        assert _first(dataset["sim_purchase_order_lines"], osp_no=o["osp_no"], po_kind="Outside processing service")[
            "line_status"] == "Open"
    held = demo.vendor_held_stock(dataset["sim_vendor_stock_moves"])
    want = {}
    for o in open_:
        want[(o["vendor_id"], o["item_code"])] = want.get((o["vendor_id"], o["item_code"]), 0) + o["held_qty"]
    assert held == want and held


# ---------- receipts, rejections, invoices ----------

def test_rejections_are_rare_and_go_back_to_the_supplier(dataset, many_rejections):
    to_stores = [g for g in dataset["sim_goods_receipts"] if g["grn_kind"] == "Supplier delivery"]
    rejected = [g for g in to_stores if g["rejected_qty"]]
    assert len(rejected) <= 0.06 * len(to_stores)
    many = [g for g in many_rejections["sim_goods_receipts"] if g["rejected_qty"]]
    assert len(many) > 20
    assert all(g["grn_kind"] == "Supplier delivery" for g in many)   # never at a subcontractor or on a return
    iqc = _by(many_rejections["sim_incoming_inspections"], "grn_no")
    for g in many:
        assert 1 <= g["rejected_qty"] <= demo.REJECT_MAX and g["rejected_qty"] <= 0.02 * g["delivered_qty"] + 1
        i = iqc[g["grn_no"]]
        assert i["result"] == "Accepted, part rejected" and i["reason"] and re.fullmatch(r"RTV-\d{5}", i["return_doc"])
        back = _first(many_rejections["sim_vendor_stock_moves"], grn_no=g["grn_no"], move_type="Rejected - returned to supplier")
        assert back["document_no"] == i["return_doc"] and back["to_location"] == back["owner"] == g["vendor_id"]
        inv = _first(many_rejections["sim_supplier_invoices"], po_no=g["po_no"], po_line_no=g["po_line_no"])
        assert inv["billed_qty"] == g["accepted_qty"] and inv["po_qty"] == g["delivered_qty"]
        assert "rejected" in inv["match_note"] and inv["match_status"] == "Matched, difference explained"


def test_material_and_service_invoices_add_up_to_the_lot_value(dataset):
    invoices = dataset["sim_supplier_invoices"]
    for lot_no, lot in SUPPLIER_LOTS.items():
        mine = [i for i in invoices if i["lot_no"] == lot_no]
        value = lot["received_qty"] * lot["unit_price_inr"]
        kinds = sorted(i["invoice_kind"] for i in mine)
        if _path_of(lot["item_code"]) == "Buy":
            assert kinds == ["Material"] and mine[0]["amount_inr"] == pytest.approx(value, abs=0.011)
        else:
            assert kinds == ["Material", "Service"]
            sent = _first(dataset["sim_outside_process_orders"], lot_no=lot_no)["sent_qty"]
            assert sum(i["amount_inr"] for i in mine) == pytest.approx(value, abs=0.011 + 0.005 * sent)
            o = _first(dataset["sim_outside_process_orders"], lot_no=lot_no)
            assert o["cost_per_good_unit_inr"] == pytest.approx(lot["unit_price_inr"], abs=0.02)


def test_invoices_are_never_after_the_stock_date_and_po_numbers_follow_the_order_date(dataset):
    assert max(i["invoice_date"] for i in dataset["sim_supplier_invoices"]) <= STOCK_DATE
    pos = dataset["sim_purchase_orders"]
    assert [p["order_date"] for p in pos] == sorted(p["order_date"] for p in pos)
    assert {p["po_kind"] for p in pos} == {"Material", "Outside processing service"}
    for p in pos:
        mine = [r for r in dataset["sim_purchase_order_lines"] if r["po_no"] == p["po_no"]]
        assert p["line_count"] == len(mine) and [r["line_no"] for r in mine] == list(range(1, len(mine) + 1))
        assert p["total_amount_inr"] == pytest.approx(sum(r["line_amount_inr"] for r in mine), abs=0.01)


def test_every_bought_item_has_an_approved_supplier_part(dataset):
    parts = dataset["sim_supplier_parts"]
    assert {(p["supplier_id"], p["item_code"]) for p in parts} == \
        {(lot["supplier_id"], lot["item_code"]) for lot in SUPPLIER_LOTS.values()}
    assert all(p["approval_status"] == "Approved" and re.fullmatch(r"SUP0\d-PN-\d{4}", p["supplier_part_no"]) for p in parts)
    subs = _by(dataset["sim_subcontractors"], "vendor_id")
    assert set(subs) == {"SUB01", "SUB02"} and all(s["vendor_name"].startswith("Synthetic") for s in subs.values())


# ---------- examples, key formats, assumptions, definitions ----------

def test_one_complete_example_per_path(dataset):
    found = demo.examples(dataset)
    assert list(found) == list(demo.PATHS)
    buy = found["Buy"]
    assert buy["osp"] is None and len(buy["receipts"]) == 1 and len(buy["invoices"]) == 1
    for path in demo.PATHS[1:]:
        ex = found[path]
        assert ex["osp"]["lot_no"] == ex["lot_no"] and ex["osp"]["loss_qty"] > 0
        assert [g["grn_kind"] for g in ex["receipts"]][-1] == "Return from outside processing"
        assert len(ex["inspections"]) == 2 and {i["invoice_kind"] for i in ex["invoices"]} == {"Material", "Service"}
        assert ex["service_po_line"]["osp_no"] == ex["osp"]["osp_no"]
    text = "\n".join(demo.example_lines(found))
    assert "OSP-" in text and "GRN-" in text and "SINV-" in text and "PO-SUP-" in text


def test_key_formats(dataset):
    patterns = {"sim_purchase_orders": ("po_no", r"PO-SUP-\d{5}"), "sim_goods_receipts": ("grn_no", r"GRN-\d{5}"),
                "sim_incoming_inspections": ("inspection_no", r"IQC-\d{5}"),
                "sim_outside_process_orders": ("osp_no", r"OSP-\d{5}"),
                "sim_vendor_stock_moves": ("move_no", r"MV-\d{6}"),
                "sim_supplier_invoices": ("invoice_no", r"SINV-\d{5}")}
    for table, (column, pattern) in patterns.items():
        assert all(re.fullmatch(pattern, row[column]) for row in dataset[table]), table
    for o in dataset["sim_outside_process_orders"]:
        assert re.fullmatch(r"DC-\d{5}", o["dispatch_doc"])
        assert o["return_doc"] is None or re.fullmatch(r"RDC-\d{5}", o["return_doc"])


def test_assumptions_are_listed_and_unverified():
    ids = [a["id"] for a in demo.ASSUMPTIONS]
    assert ids == [f"SUP-{n:02d}" for n in range(1, len(ids) + 1)] and len(ids) >= 8
    for a in demo.ASSUMPTIONS:
        assert set(a) == {"id", "area", "statement", "source", "approval_status"}
        assert a["approval_status"] == "Unverified" and a["statement"] and a["source"]


def test_table_definitions_for_the_documentation():
    definitions = demo.table_definitions()
    assert [d["name"] for d in definitions] == [t.name for t in demo.TABLES]
    for d in definitions:
        names = [c[0] for c in d["columns"]]
        assert d["event_time"] in names and "synthetic" in names and "source" in names
        assert d["comment"].startswith("SYNTHETIC") and all(c[2] for c in d["columns"])


# ---------- writing ----------

class _Conn:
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


class _Engine:
    def __init__(self, database="ss_gold"):
        self.conn = _Conn(database)
        self.disposed = False

    def begin(self):
        engine = self
        return type("Tx", (), {"__enter__": lambda s: engine.conn, "__exit__": lambda s, *a: False})()

    def dispose(self):
        self.disposed = True


def test_only_its_own_sim_tables_inside_ss_gold(dataset):
    names = [t.name for t in demo.TABLES]
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == len(names) == 9
    from ml import bom_demo, maintenance, production_demo
    others = {t.name for t in bom_demo.TABLES} | {t.name for t in maintenance.TABLES} | \
        {t.name for t in production_demo.TABLES}
    assert not set(names) & others and not set(names) & set(demo.READS)
    engine = _Engine()
    counts = demo.write_tables(dataset, engine)
    assert set(counts) == set(names)
    changed = [s for s in engine.conn.statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT"))]
    targets = [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO) `ss_gold`\.`(\w+)`", s) for s in changed]
    assert all(targets) and {t.group(1) for t in targets} == set(names)
    with pytest.raises(db.WriteRefused):
        demo.write_tables(dataset, _Engine("mi_app"))


def test_dry_run_writes_nothing_and_a_failed_check_stops_the_run(monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(demo, "gold_engine", lambda: engine)
    monkeypatch.setattr(demo, "read_inputs", lambda e: _inputs())
    monkeypatch.setattr(demo, "write_tables", lambda *a: pytest.fail("a dry run must not write"))
    said = []
    demo.run(dry_run=True, out=said.append)
    text = "\n".join(said)
    assert "rules 0-9 hold" in text and "nothing written" in text and engine.disposed
    assert "vendor-held stock at the stock date: SUB01" in text and "examples (one transaction per path)" in text
    monkeypatch.setattr(demo, "verify", lambda *a: ["rule 3: OSP-00001: sent 5 != returned 4 + loss 0 + held 0"])
    said.clear()
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    assert any("rule 3" in line for line in said)
