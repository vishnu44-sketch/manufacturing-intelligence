"""The supply paths (15-Dec): read-only replies from the SYNTHETIC purchasing and subcontracting records behind
the supplier lots of SS Manufacturing (a generic trochoid pump maker - every sim_ row is generated, none is real data
of any company, supplier or subcontractor).

ml/supply_demo.py writes 9 sim_* tables into ss_gold (docs_design/supply_paths_data_model.md): subcontractors,
approved supplier parts, purchase orders and their lines, goods receipts, incoming inspections, outside-processing
orders, vendor stock moves (with owner and location) and supplier invoices (three-way match). The supplier lots they
end in are sim_material_lots of ml/production_demo.py (optional here: without it the lot checks are not made).

This module only READS them, with fixed SQL through warehouse.run_select_params as the read-only user - no AI call,
nothing written. The tables are small (under a thousand rows each): they are read whole and kept CACHE_SECONDS
(clear_cache() forgets them). No page or address of its own since 18-Dec: manage.py validate_thread runs overview()
(its reconciliation checks) and vendor_held_stock().

The three supply paths (sim_items.supply_policy / sim_purchase_order_lines.supply_policy):
- 'Buy' (key buy): supplier -> PO line -> goods receipt at our stores = the lot -> inspection -> material invoice.
- 'Buy + outside process' (key outside_process): casting PO line -> receipt + inspection at our stores -> dispatch
  of OUR material to SUB01 (stress relieving) -> return -> return receipt = the lot -> material + service invoice.
- 'Buy, direct to subcontractor' (key direct): bar PO line shipped to SUB02 -> receipt at the subcontractor ->
  annealing -> return to our stores = the lot -> material + service invoice.
Open outside-processing orders ('At vendor') are the vendor-held stock at the stock date; their material is not a
lot yet.

Errors: MySQL down raises Unavailable (MYSQL_DOWN). Without the supply tables every reply is ready false with not_ready
(the missing tables and the command) - never an error. Every reply says "synthetic": true and carries SYNTHETIC_NOTE.

Reply shapes (every key is always there; lists may be empty):

Common: {"ready": bool, "synthetic": true, "error": str|null, "note": str,
         "not_ready": null | {"text", "command", "missing_tables": [str]}, "lots_table": bool}

overview()  ->  common + {
  "as_of": date (the newest move / invoice),
  "totals": {"lots", "po_lines", "purchase_orders", "receipts", "inspections", "osp_orders", "open_osp_orders",
             "moves", "invoices", "invoice_amount_inr", "suppliers", "subcontractors", "supplier_parts"},
  "paths": [{"key", "path", "description", "lots", "open_material_lines" (no lot yet), "material_po_lines",
             "material_pos", "service_po_lines", "items", "suppliers": [str], "subcontractor": {"vendor_id",
             "vendor_name", "service", "turnaround_days_min", "turnaround_days_max"}|null,
             "ordered_qty", "delivered_qty", "accepted_qty", "lot_qty",
             "receipts", "returns", "rejections": {"receipts", "qty", "pct_of_receipts"},
             "osp": {"orders", "returned", "open", "sent_qty", "returned_qty", "loss_qty", "held_qty", "loss_pct"},
             "invoices": {"material", "service", "material_amount_inr", "service_amount_inr", "amount_inr",
                          "explained_differences"}}],
  "vendor_held": [{"vendor_id", "vendor_name", "item_code", "description", "held_from_moves", "held_on_orders",
                   "agrees": bool, "open_orders": [{"osp_no", "held_qty", "dispatched_at", "expected_return_at",
                                   "overdue": bool (expected back before as_of)}]}],
  "invoices": {"count", "material", "service", "amount_inr", "matched", "explained",
               "by_vendor": [{"vendor_id", "vendor_name", "vendor_kind", "invoices", "amount_inr"}]},
  "match_exceptions": {"count", "shown", "rows": [{"invoice_no", "vendor_invoice_ref", "invoice_kind", "vendor_id",
                       "po_no", "po_line_no", "item_code", "lot_no", "osp_no", "invoice_date", "po_qty",
                       "received_qty", "accepted_qty", "billed_qty", "unit_price_inr", "amount_inr",
                       "match_status", "match_note"}]},
  "checks": [{"key", "label", "ok": bool|null (null = could not be checked), "checked", "problems", "detail"}]}
"""
import datetime
import decimal
import logging
import re
import threading
import time
from collections import defaultdict

from .rag import warehouse

log = logging.getLogger(__name__)

SUPPLY_TABLES = ("sim_subcontractors", "sim_supplier_parts", "sim_purchase_orders", "sim_purchase_order_lines",
                 "sim_goods_receipts", "sim_incoming_inspections", "sim_outside_process_orders",
                 "sim_vendor_stock_moves", "sim_supplier_invoices")
NAME_TABLES = ("sim_items", "sim_suppliers")
LOTS_TABLE = "sim_material_lots"             # optional (ml/production_demo.py)
TABLES = SUPPLY_TABLES + NAME_TABLES
GENERATE_COMMAND = "python ml/supply_demo.py"
CACHE_SECONDS = 300
FAILURE_SECONDS = 0
MAX_ROWS = 100_000
EXCEPTION_LIMIT = 100
EPS = 1e-6
MONEY_TOL = 0.011

PATH_BUY, PATH_OSP, PATH_DIRECT = "Buy", "Buy + outside process", "Buy, direct to subcontractor"
PATHS = {"buy": PATH_BUY, "outside_process": PATH_OSP, "direct": PATH_DIRECT}
PATH_KEY = {name: key for key, name in PATHS.items()}
PATH_TEXT = {
    PATH_BUY: "Supplier -> our stores (goods receipt = the lot) -> incoming inspection -> material invoice.",
    PATH_OSP: "Supplier -> our stores (receipt, inspection) -> our material to the heat treater for stress relieving "
              "-> return to our stores (= the lot) -> material + service invoice.",
    PATH_DIRECT: "Bar supplier -> straight to the heat treater (ours from delivery) -> annealing -> to our stores "
                 "(= the lot) -> material + service invoice.",
}
STORES = "SS Manufacturing stores"
MATERIAL, SERVICE = "Material", "Outside processing service"
RETURN_KIND = "Return from outside processing"
OPEN_STATUS, RETURNED_STATUS = "At vendor", "Returned"
LOT_KIND = "Supplier delivery"

MYSQL_DOWN = "The supply records (MySQL) can't be read right now - please try again in a minute."
NOT_READY = ("The simulated supply records have not been generated yet, so there is nothing to show. An admin makes "
             "them with: python ml/supply_demo.py (it needs the BOM demo and the production demo first).")
SYNTHETIC_NOTE = ("Simulated purchasing and subcontracting records (demo): purchase orders, receipts, inspections, "
                  "outside processing, vendor stock moves and invoices were generated behind the simulated supplier "
                  "lots. Suppliers SUP01 - SUP06 and heat treaters SUB01 - SUB02 are fictional. Not real data of any "
                  "company.")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?")

CHECK_LABELS = {
    "osp_balance": "Each outside-processing order: sent = returned + loss + held",
    "vendor_stock": "Vendor-held stock from the moves = the held quantity of the open orders, per vendor and item",
    "osp_moves": "Each outside-processing order: moves into the vendor = sent, out of it = returned + loss",
    "receipt_balance": "Each receipt: delivered = accepted + rejected, with one inspection of the same rejection",
    "lot_accepted": "The receipt that makes a lot accepted exactly the lot's quantity",
    "one_path_per_lot": "Every supplier lot has one supply path, one material PO line and one receipt that makes it "
                        "(an outside-processed lot one OSP order)",
    "owner_location": "Every move, OSP order and lot has a known owner, location, quantity and status",
    "rejections_returned": "Every rejected quantity went back to the supplier (RTV move and inspection)",
    "three_way_match": "Invoices: amount = billed x price, billed = accepted, every difference explained",
    "invoice_per_line": "One material invoice per material PO line with a receipt, one service invoice per "
                        "returned OSP order",
}


class Unavailable(Exception):
    """MySQL cannot be read now."""


TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s "
              "AND LEFT(table_name, 4) = 'sim_'")
READS = {
    "subcontractors": "SELECT * FROM sim_subcontractors ORDER BY vendor_id",
    "parts": "SELECT * FROM sim_supplier_parts ORDER BY supplier_id, item_code",
    "pos": "SELECT * FROM sim_purchase_orders ORDER BY po_no",
    "lines": "SELECT * FROM sim_purchase_order_lines ORDER BY po_no, line_no",
    "grns": "SELECT * FROM sim_goods_receipts ORDER BY grn_no",
    "iqcs": "SELECT * FROM sim_incoming_inspections ORDER BY inspection_no",
    "osps": "SELECT * FROM sim_outside_process_orders ORDER BY osp_no",
    "moves": "SELECT * FROM sim_vendor_stock_moves ORDER BY move_no",
    "invoices": "SELECT * FROM sim_supplier_invoices ORDER BY invoice_no",
    "items": "SELECT item_code, description, item_type, material, uom FROM sim_items WHERE make_or_buy = %s "
             "ORDER BY item_code",
    "suppliers": "SELECT supplier_id, supplier_name FROM sim_suppliers ORDER BY supplier_id",
}
READ_PARAMS = {"items": ("Buy",)}
LOTS_SQL = "SELECT * FROM sim_material_lots WHERE lot_kind = %s ORDER BY lot_no"

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept reads (tests; newly generated records show at once)."""
    with _lock:
        _cache.clear()


def _cached(key, make, ok=lambda value: True):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < hit[2]:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value, CACHE_SECONDS if ok(value) else FAILURE_SECONDS)
    return value


def _plain(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, str):
        if _DATE_TEXT.match(value):
            return datetime.date.fromisoformat(value)
        if _STAMP_TEXT.match(value):
            return datetime.datetime.fromisoformat(value.replace("T", " ")[:19])
    return value


def _rows(sql, params=(), max_rows=MAX_ROWS):
    """[{column: value}, ...] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, params, max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Supply: the supply records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): _plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def tables():
    return {str(r["name"]).lower() for r in _rows(TABLES_SQL, (warehouse.database_name(),))}


def _num(value):
    return float(value) if value not in (None, "") else 0.0


def _r(value, places=4):
    return None if value is None else round(float(value), places)


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) else None


def _read():
    found = tables()
    missing = [t for t in TABLES if t not in found]
    if missing:
        return {"ready": False, "missing": missing, "lots_table": False}
    data = {"ready": True, "missing": [], "lots_table": LOTS_TABLE in found}
    for name, sql in READS.items():
        data[name] = _rows(sql, READ_PARAMS.get(name, ()))
    data["lots"] = _rows(LOTS_SQL, (LOT_KIND,)) if data["lots_table"] else []
    _index(data)
    return data


def _index(data):
    data["line"] = {(r["po_no"], int(r["line_no"])): r for r in data["lines"]}
    data["po"] = {p["po_no"]: p for p in data["pos"]}
    data["osp"] = {o["osp_no"]: o for o in data["osps"]}
    data["item"] = {i["item_code"]: i for i in data["items"]}
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"]}
    data["vendor_name"] = {s["supplier_id"]: s["supplier_name"] for s in data["suppliers"]}
    data["vendor_name"].update({s["vendor_id"]: s["vendor_name"] for s in data["subcontractors"]})
    data["sub_of_path"] = {s["supply_policy"]: s for s in data["subcontractors"]}
    data["path_of_vendor"] = {s["vendor_id"]: s["supply_policy"] for s in data["subcontractors"]}
    data["iqc_of"] = defaultdict(list)
    for i in data["iqcs"]:
        data["iqc_of"][i["grn_no"]].append(i)
    for name, key in (("grns", "lot_no"), ("moves", "lot_no"), ("invoices", "lot_no"), ("lines", "lot_no")):
        by = defaultdict(list)
        for row in data[name]:
            if row.get(key):
                by[row[key]].append(row)
        data[f"{name}_by_lot"] = by
    for name in ("grns", "moves", "invoices"):
        by = defaultdict(list)
        for row in data[name]:
            if row.get("osp_no"):
                by[row["osp_no"]].append(row)
        data[f"{name}_by_osp"] = by
    data["moves_by_grn"] = defaultdict(list)
    for m in data["moves"]:
        if m.get("grn_no"):
            data["moves_by_grn"][m["grn_no"]].append(m)
    data["invoices_by_line"] = defaultdict(list)
    for i in data["invoices"]:
        data["invoices_by_line"][(i["po_no"], int(i["po_line_no"]))].append(i)
    data["grns_by_line"] = defaultdict(list)
    for g in data["grns"]:
        data["grns_by_line"][(g["po_no"], int(g["po_line_no"]))].append(g)
    data["checks"] = _checks(data)


def _data():
    return _cached(("data",), _read, ok=lambda d: d["ready"])


def _base(data):
    ready = bool(data and data["ready"])
    return {"ready": ready, "synthetic": True, "error": None, "note": SYNTHETIC_NOTE,
            "lots_table": bool(data and data.get("lots_table")),
            "not_ready": None if ready else {"text": NOT_READY, "command": GENERATE_COMMAND,
                                             "missing_tables": list(data["missing"]) if data else list(TABLES)}}


def _path_of_osp(data, o):
    line = data["line"].get((o["material_po_no"], int(o["material_po_line_no"])))
    return (line or {}).get("supply_policy") or data["path_of_vendor"].get(o["vendor_id"])


def vendor_held_stock(moves, vendors):
    """{(vendor_id, item_code): quantity held} from the moves: into a vendor location - out of it (the same rule as
    ml/supply_demo.vendor_held_stock)."""
    held = defaultdict(float)
    for m in moves:
        if m["to_location"] in vendors:
            held[(m["to_location"], m["item_code"])] += _num(m["qty"])
        if m["from_location"] in vendors:
            held[(m["from_location"], m["item_code"])] -= _num(m["qty"])
    return {k: round(v, 4) for k, v in held.items() if abs(v) > EPS}


# ---------- the checks (on all the records) ----------

def _checks(data):
    out = []

    def add(key, checked, problems, detail, not_checked=False):
        out.append({"key": key, "label": CHECK_LABELS[key], "ok": None if not_checked else not problems,
                    "checked": checked, "problems": len(problems),
                    "detail": detail if not problems else f"{detail} Not met: {', '.join(problems[:5])}"
                    + (" ..." if len(problems) > 5 else "")})

    vendors = {s["vendor_id"] for s in data["subcontractors"]}
    osps = data["osps"]
    bad = [o["osp_no"] for o in osps if abs(_num(o["sent_qty"]) - _num(o["returned_qty"]) - _num(o["loss_qty"])
                                             - _num(o["held_qty"])) > EPS]
    add("osp_balance", len(osps), bad, f"{len(osps)} outside-processing orders.")
    held = vendor_held_stock(data["moves"], vendors)
    on_orders = defaultdict(float)
    for o in osps:
        if _num(o["held_qty"]) > EPS:
            on_orders[(o["vendor_id"], o["item_code"])] += _num(o["held_qty"])
    keys = set(held) | set(on_orders)
    bad = [f"{v} {i}" for v, i in sorted(keys) if abs(held.get((v, i), 0.0) - on_orders.get((v, i), 0.0)) > EPS]
    add("vendor_stock", len(keys), bad, f"{len(keys)} vendor / item pairs with stock at a vendor.")
    bad = []
    for o in osps:
        moves = data["moves_by_osp"].get(o["osp_no"], [])
        into = sum(_num(m["qty"]) for m in moves if m["to_location"] == o["vendor_id"])
        out_of = sum(_num(m["qty"]) for m in moves if m["from_location"] == o["vendor_id"])
        if abs(into - _num(o["sent_qty"])) > EPS or abs(out_of - _num(o["returned_qty"]) - _num(o["loss_qty"])) > EPS:
            bad.append(o["osp_no"])
    add("osp_moves", len(osps), bad, "The moves of every outside-processing order against its quantities.")
    bad = []
    for g in data["grns"]:
        iqc = data["iqc_of"].get(g["grn_no"], [])
        if abs(_num(g["delivered_qty"]) - _num(g["accepted_qty"]) - _num(g["rejected_qty"])) > EPS or len(iqc) != 1 \
                or abs(_num(iqc[0]["rejected_qty"]) - _num(g["rejected_qty"])) > EPS:
            bad.append(g["grn_no"])
    add("receipt_balance", len(data["grns"]), bad, f"{len(data['grns'])} goods receipts.")
    making = [g for g in data["grns"] if g.get("creates_lot") == "Y"]
    if data["lots_table"]:
        bad = [g["grn_no"] for g in making if g["lot_no"] not in data["lot"]
               or abs(_num(g["accepted_qty"]) - _num(data["lot"][g["lot_no"]]["received_qty"])) > EPS]
        add("lot_accepted", len(making), bad, f"{len(making)} receipts that make a lot, against sim_material_lots.")
    else:
        add("lot_accepted", 0, [], "Not checked: sim_material_lots (the production demo) is not there.", not_checked=True)
    lot_nos = set(data["lot"]) if data["lots_table"] else {r["lot_no"] for r in data["lines"] if r.get("lot_no")}
    bad = []
    for lot in sorted(lot_nos):
        mat = [r for r in data["lines_by_lot"].get(lot, []) if r["po_kind"] == MATERIAL]
        made = [g for g in data["grns_by_lot"].get(lot, []) if g.get("creates_lot") == "Y"]
        mine = [o for o in osps if o.get("lot_no") == lot]
        path = mat[0]["supply_policy"] if len(mat) == 1 else None
        if len(mat) != 1 or len(made) != 1 or path not in PATH_KEY:
            bad.append(lot)
        elif path == PATH_BUY and mine:
            bad.append(f"{lot} (Buy with an OSP order)")
        elif path != PATH_BUY and (len(mine) != 1 or data["path_of_vendor"].get(mine[0]["vendor_id"]) != path):
            bad.append(f"{lot} (no single OSP order at the path's subcontractor)")
    add("one_path_per_lot", len(lot_nos), bad, f"{len(lot_nos)} supplier lots.")
    bad = [m["move_no"] for m in data["moves"] if not (m.get("owner") and m.get("owner_before")
                                                       and m.get("from_location") and m.get("to_location")
                                                       and _num(m["qty"]) > 0 and m.get("move_type"))]
    for o in osps:
        open_ = o["status"] == OPEN_STATUS
        if not o.get("owner") or o["status"] not in (OPEN_STATUS, RETURNED_STATUS) \
                or o.get("current_location") != (o["vendor_id"] if open_ else STORES):
            bad.append(o["osp_no"])
    for lot in data["lots"]:
        if "owner" in lot and not (lot.get("owner") and lot.get("location_code")):
            bad.append(lot["lot_no"])
    add("owner_location", len(data["moves"]) + len(osps) + len(data["lots"]), bad,
        f"{len(data['moves'])} moves, {len(osps)} OSP orders, {len(data['lots'])} supplier lots.")
    bad, checked = [], 0
    for g in data["grns"]:
        if _num(g["rejected_qty"]) <= EPS:
            continue
        checked += 1
        iqc = (data["iqc_of"].get(g["grn_no"]) or [{}])[0]
        rtv = [m for m in data["moves_by_grn"].get(g["grn_no"], []) if m["to_location"] == g["vendor_id"]
               and m["owner"] == g["vendor_id"] and m.get("document_no") == iqc.get("return_doc")]
        if iqc.get("disposition") != "Returned to supplier" or not iqc.get("return_doc") \
                or abs(sum(_num(m["qty"]) for m in rtv) - _num(g["rejected_qty"])) > EPS:
            bad.append(g["grn_no"])
    add("rejections_returned", checked, bad, f"{checked} receipts with a rejection.")
    bad = []
    for i in data["invoices"]:
        if abs(round(_num(i["billed_qty"]) * _num(i["unit_price_inr"]), 2) - _num(i["amount_inr"])) > MONEY_TOL \
                or abs(_num(i["billed_qty"]) - _num(i["accepted_qty"])) > EPS \
                or (abs(_num(i["po_qty"]) - _num(i["billed_qty"])) > EPS and not i.get("match_note")):
            bad.append(i["invoice_no"])
    add("three_way_match", len(data["invoices"]), bad, f"{len(data['invoices'])} invoices.")
    bad, checked = [], 0
    for r in data["lines"]:
        key = (r["po_no"], int(r["line_no"]))
        invs = data["invoices_by_line"].get(key, [])
        if r["po_kind"] == MATERIAL and data["grns_by_line"].get(key):
            checked += 1
            if len([i for i in invs if i["invoice_kind"] == "Material"]) != 1:
                bad.append(f"{r['po_no']}/{r['line_no']}")
        elif r["po_kind"] != MATERIAL and r.get("osp_no") in data["osp"]:
            checked += 1
            returned = data["osp"][r["osp_no"]]["status"] == RETURNED_STATUS
            if len([i for i in invs if i["invoice_kind"] == "Service"]) != (1 if returned else 0):
                bad.append(f"{r['po_no']}/{r['line_no']}")
    add("invoice_per_line", checked, bad, f"{checked} PO lines.")
    return out


# ---------- overview() ----------

def _path_summary(data, key, name):
    mat = [r for r in data["lines"] if r["po_kind"] == MATERIAL and r["supply_policy"] == name]
    svc = [r for r in data["lines"] if r["po_kind"] != MATERIAL and r["supply_policy"] == name]
    keys = {(r["po_no"], int(r["line_no"])) for r in mat}
    svc_keys = {(r["po_no"], int(r["line_no"])) for r in svc}
    receipts = [g for g in data["grns"] if (g["po_no"], int(g["po_line_no"])) in keys]
    osps = [o for o in data["osps"] if _path_of_osp(data, o) == name]
    returns = [g for g in data["grns"] if g["grn_kind"] == RETURN_KIND and g.get("osp_no") in {o["osp_no"] for o in osps}]
    rejected = [g for g in receipts if _num(g["rejected_qty"]) > EPS]
    invoices = [i for i in data["invoices"] if (i["po_no"], int(i["po_line_no"])) in keys | svc_keys]
    lots = [r["lot_no"] for r in mat if r.get("lot_no")]
    if data["lots_table"]:
        lot_qty = sum(_num(data["lot"][lot]["received_qty"]) for lot in lots if lot in data["lot"])
    else:
        lot_qty = sum(_num(g["accepted_qty"]) for g in data["grns"] if g.get("creates_lot") == "Y" and g["lot_no"] in lots)
    sub = data["sub_of_path"].get(name) if name != PATH_BUY else None
    sent = sum(_num(o["sent_qty"]) for o in osps)
    loss = sum(_num(o["loss_qty"]) for o in osps)
    mat_amount = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] == "Material")
    svc_amount = sum(_num(i["amount_inr"]) for i in invoices if i["invoice_kind"] == "Service")
    return {"key": key, "path": name, "description": PATH_TEXT[name], "lots": len(lots),
            "open_material_lines": sum(1 for r in mat if not r.get("lot_no")), "material_po_lines": len(mat),
            "material_pos": len({r["po_no"] for r in mat}), "service_po_lines": len(svc),
            "items": len({r["item_code"] for r in mat}), "suppliers": sorted({r["vendor_id"] for r in mat}),
            "subcontractor": None if not sub else {
                "vendor_id": sub["vendor_id"], "vendor_name": sub["vendor_name"], "service": sub["service"],
                "turnaround_days_min": sub.get("turnaround_days_min"),
                "turnaround_days_max": sub.get("turnaround_days_max")},
            "ordered_qty": _r(sum(_num(r["ordered_qty"]) for r in mat)),
            "delivered_qty": _r(sum(_num(g["delivered_qty"]) for g in receipts)),
            "accepted_qty": _r(sum(_num(g["accepted_qty"]) for g in receipts)), "lot_qty": _r(lot_qty),
            "receipts": len(receipts), "returns": len(returns),
            "rejections": {"receipts": len(rejected), "qty": _r(sum(_num(g["rejected_qty"]) for g in rejected)),
                           "pct_of_receipts": round(100.0 * len(rejected) / len(receipts), 2) if receipts else None},
            "osp": {"orders": len(osps), "returned": sum(1 for o in osps if o["status"] == RETURNED_STATUS),
                    "open": sum(1 for o in osps if o["status"] == OPEN_STATUS), "sent_qty": _r(sent),
                    "returned_qty": _r(sum(_num(o["returned_qty"]) for o in osps)), "loss_qty": _r(loss),
                    "held_qty": _r(sum(_num(o["held_qty"]) for o in osps)),
                    "loss_pct": round(100.0 * loss / sent, 3) if sent else None},
            "invoices": {"material": sum(1 for i in invoices if i["invoice_kind"] == "Material"),
                         "service": sum(1 for i in invoices if i["invoice_kind"] == "Service"),
                         "material_amount_inr": _r(mat_amount, 2), "service_amount_inr": _r(svc_amount, 2),
                         "amount_inr": _r(mat_amount + svc_amount, 2),
                         "explained_differences": sum(1 for i in invoices if i.get("match_note"))}}


def _invoice_row(i):
    return {k: _iso(i.get(k)) if k == "invoice_date" else i.get(k) for k in (
        "invoice_no", "vendor_invoice_ref", "invoice_kind", "vendor_id", "po_no", "po_line_no", "item_code", "lot_no",
        "osp_no", "invoice_date", "po_qty", "received_qty", "accepted_qty", "billed_qty", "unit_price_inr",
        "amount_inr", "match_status", "match_note")}


def overview():
    """The overview reply (see the module text)."""
    data = _data()
    reply = {**_base(data), "as_of": None, "totals": None, "paths": [], "vendor_held": [], "invoices": None,
             "match_exceptions": {"count": 0, "shown": 0, "rows": []}, "checks": []}
    if not data["ready"]:
        return reply
    days = [d for d in ([m["moved_at"] for m in data["moves"]] + [i["invoice_date"] for i in data["invoices"]])
            if isinstance(d, (datetime.date, datetime.datetime))]
    as_of = max((d.date() if isinstance(d, datetime.datetime) else d for d in days), default=None)
    vendors = {s["vendor_id"] for s in data["subcontractors"]}
    held = vendor_held_stock(data["moves"], vendors)
    open_orders = defaultdict(list)
    for o in data["osps"]:
        if _num(o["held_qty"]) > EPS:
            open_orders[(o["vendor_id"], o["item_code"])].append(o)
    vendor_held = []
    for key in sorted(set(held) | set(open_orders)):
        vendor, code = key
        orders = open_orders.get(key, [])
        on_orders = sum(_num(o["held_qty"]) for o in orders)
        vendor_held.append({"vendor_id": vendor, "vendor_name": data["vendor_name"].get(vendor), "item_code": code,
                            "description": (data["item"].get(code) or {}).get("description"),
                            "held_from_moves": _r(held.get(key, 0.0)), "held_on_orders": _r(on_orders),
                            "agrees": abs(held.get(key, 0.0) - on_orders) <= EPS,
                            "open_orders": [{"osp_no": o["osp_no"], "held_qty": _r(o["held_qty"]),
                                             "dispatched_at": _iso(o["dispatched_at"]),
                                             "expected_return_at": _iso(o["expected_return_at"]),
                                             "overdue": bool(as_of and _day(o["expected_return_at"])
                                                             and _day(o["expected_return_at"]) < as_of)}
                                            for o in orders]})
    by_vendor = {}
    for i in data["invoices"]:
        v = by_vendor.setdefault(i["vendor_id"], {"vendor_id": i["vendor_id"],
                                                  "vendor_name": data["vendor_name"].get(i["vendor_id"]),
                                                  "vendor_kind": "Subcontractor" if i["vendor_id"] in vendors
                                                  else "Supplier", "invoices": 0, "amount_inr": 0.0})
        v["invoices"] += 1
        v["amount_inr"] += _num(i["amount_inr"])
    exceptions = [i for i in data["invoices"] if i.get("match_note")]
    amount = sum(_num(i["amount_inr"]) for i in data["invoices"])
    reply.update(
        as_of=_iso(as_of),
        totals={"lots": len({r["lot_no"] for r in data["lines"] if r["po_kind"] == MATERIAL and r.get("lot_no")}),
                "po_lines": len(data["lines"]), "purchase_orders": len(data["pos"]), "receipts": len(data["grns"]),
                "inspections": len(data["iqcs"]), "osp_orders": len(data["osps"]),
                "open_osp_orders": sum(1 for o in data["osps"] if o["status"] == OPEN_STATUS),
                "moves": len(data["moves"]), "invoices": len(data["invoices"]), "invoice_amount_inr": _r(amount, 2),
                "suppliers": len({r["vendor_id"] for r in data["lines"] if r["po_kind"] == MATERIAL}),
                "subcontractors": len(data["subcontractors"]), "supplier_parts": len(data["parts"])},
        paths=[_path_summary(data, key, name) for key, name in PATHS.items()],
        vendor_held=vendor_held,
        invoices={"count": len(data["invoices"]),
                  "material": sum(1 for i in data["invoices"] if i["invoice_kind"] == "Material"),
                  "service": sum(1 for i in data["invoices"] if i["invoice_kind"] == "Service"),
                  "amount_inr": _r(amount, 2),
                  "matched": sum(1 for i in data["invoices"] if not i.get("match_note")),
                  "explained": len(exceptions),
                  "by_vendor": [{**v, "amount_inr": _r(v["amount_inr"], 2)} for _, v in sorted(by_vendor.items())]},
        match_exceptions={"count": len(exceptions), "shown": min(len(exceptions), EXCEPTION_LIMIT),
                          "rows": [_invoice_row(i) for i in exceptions[:EXCEPTION_LIMIT]]},
        checks=data["checks"])
    return reply
