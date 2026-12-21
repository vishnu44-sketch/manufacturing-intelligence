"""16-Dec (Phase 9): the END-TO-END validation of the SYNTHETIC production digital thread for one product.

    python manage.py validate_thread                         FG00849, its first finished-product order as the example
    python manage.py validate_thread --product FG01241 --order PO-TP-0002

It READS the real ss_gold tables (the sim_* records of ml/bom_demo.py, ml/production_demo.py, ml/supply_demo.py and
ml/order_to_sale_demo.py) with fixed SQL and driver parameters through warehouse.run_select_params as the read-only
user, and the document registry in the app database - nothing is written, no AI call. Where the backends already work
a number out, their functions are used: portal/bom.py (the explosion, its counts and checks, the frozen lines of an
order), portal/production.py (the read helpers, the release checks of a pump, the registry's approved documents),
portal/supply.py (vendor-held stock from the moves; its own checks over all records) and portal/order_to_sale.py (the
live gates of the chain).

18-Dec (speed): on the full simulated data (~140,000 orders, ~590,000 issues, ~280,000 serials) a read is stopped after
30 s, so only the product's own records are read - its order trees, serials, allocations, the lots down its tree (lot
by lot, with the lots issued to each order that made one), the supply rows of its supplier lots / items and its
shipments - by key through the indexes; the all-records numbers of the gaps section are counted by MySQL. Check 10
still asks the Supply and Order-to-sale backends for their own checks over all records.

Each check prints PASS (the rule holds, with the numbers), FAIL (the rule is broken - the first few keys are named) or
GAP (it cannot be checked: a table or the registry is missing, or the data does not hold what the rule needs). A
"gaps" section then says honestly what the validation cannot prove (test reports seeded only for one pump, no real
quality claims, calibrated margins, unverified assumptions ...). The exit code is 1 when any check FAILS.

The checks, for the product's order trees (finished product -> pump head -> machined parts):
 1 bom_counts          BOM headers by level, type and approval (bom.explosion counts)
 2 explosion           quantity 1 (bom.explosion checks), every finished order's quantity against its frozen lines
                       (bom.explosion order_frozen), and the frozen lines of every order of every level against the
                       MBOM lines of its revision x its planned quantity
 3 effectivity         each order uses the approved revision effective on its order date; a proposed one never
 4 stock               per order: started = good + scrap, received = good, issues only on its requirement lines,
                       made lots = their receipts, no lot issued beyond what it received, pumps released + held =
                       received; planned / issued / output / scrap / returns / remaining lot stock shown
 5 vendor_held         outside processing of the supplier lots behind the product: sent = returned + loss + held,
                       and the vendor-held stock from the moves = the held quantity of the open orders
 6 as_built            each released pump has one pump head and one motor; every as-built lot resolves down to
                       supplier lots, each with its purchase order line and goods receipt
 7 inspection_release  no released pump without passed checks or with an open NC of its order; its required
                       documents in the registry (the missing ones are counted, not hidden)
 8 cost                order costs = the issues (material) and the operation logs (operations); supplier invoices of
                       the lots behind the product: three-way match
 9 order_to_sale       only released pumps are allocated and shipped, released before they were allocated, never
                       twice; the configuration gate names the approved revision effective on the order date
10 backend_checks      the reconciliation checks the Supply and Order-to-sale pages show (over all records)
"""
import math
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from ml import material_plan
from portal import bom, production

PRODUCT = "FG00849"
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
RELEASED, HELD, SCRAPPED = "Released", "Held", "Scrapped"
SUPPLIER_LOT = "Supplier delivery"
RELEASED_SERIAL = "Released serial"
PASS, FAIL, GAP = "PASS", "FAIL", "GAP"
EPS = 1e-6
QTY_TOL = 1e-3
MONEY_TOL = 0.011
SHOW = 5                          # keys named per broken rule
DOC_CHUNK = 500                   # document numbers per registry query
MAX_ROWS = 2_000_000

TREE = "SELECT order_no FROM sim_production_orders WHERE item_code = %s AND order_level = %s"
IN_TREE = f"SELECT order_no FROM sim_production_orders WHERE top_order_no IN ({TREE})"
SQL = {
    "orders": f"SELECT * FROM sim_production_orders WHERE top_order_no IN ({TREE}) ORDER BY order_no",
    "requirements": f"SELECT * FROM sim_order_requirements WHERE order_no IN ({IN_TREE}) ORDER BY order_no, line_no",
    "issues": f"SELECT * FROM sim_material_issues WHERE order_no IN ({IN_TREE}) ORDER BY issue_id",
    "logs": f"SELECT * FROM sim_operation_logs WHERE order_no IN ({IN_TREE}) ORDER BY order_no, op_no",
    "receipts": f"SELECT * FROM sim_production_receipts WHERE order_no IN ({IN_TREE}) ORDER BY finished_lot_no",
    "ncs": f"SELECT * FROM sim_nonconformances WHERE order_no IN ({IN_TREE}) ORDER BY nc_no",
    "mbom_lines": ("SELECT * FROM sim_mbom_lines WHERE bom_id IN (SELECT bom_id FROM sim_production_orders "
                   f"WHERE top_order_no IN ({TREE})) ORDER BY bom_id, line_no"),
}
TREE_PARAMS = lambda product: (product, FINISHED)   # noqa: E731
SERIALS_SQL = "SELECT * FROM sim_serials WHERE item_code = %s ORDER BY serial_no"
AS_BUILT_SQL = ("SELECT a.serial_no AS serial_no, a.line AS line, a.role AS role, a.component_item_code AS "
                "component_item_code, a.lot_no AS lot_no, a.qty AS qty, a.component_serial AS component_serial "
                "FROM sim_as_built_lines a JOIN sim_serials s ON s.serial_no = a.serial_no WHERE s.item_code = %s "
                "ORDER BY a.serial_no, a.line")
ITEM_SQL = "SELECT item_code, description FROM sim_items WHERE item_code = %s"
# 18-Dec (speed): the full simulated data is ~140,000 orders and ~590,000 issues, and a read is stopped after 30 s, so
# nothing below reads a whole big table any more. By key, IN_CHUNK keys per query (the {marks} are only '%s'
# placeholders; the keys are driver parameters): the lots reached down the tree (primary key), the lots each order
# used (index order_no), what was issued from a lot (covering index ix_sim_material_issues_lot_no_cover), the MBOM
# headers of the tree's items (index parent_item_code), the substitutes of its revisions (primary key), the inspection
# plans of its items (index item_code), the supply rows of its supplier lots / items (index lot_no / item_code) and
# the shipments of its allocations (primary key).
IN_CHUNK = 400
LOTS_IN_SQL = "SELECT * FROM sim_material_lots WHERE lot_no IN ({marks}) ORDER BY lot_no"
ORDER_LOTS_IN_SQL = ("SELECT order_no, lot_no FROM sim_material_issues WHERE order_no IN ({marks}) "
                     "GROUP BY order_no, lot_no")
LOT_ISSUED_IN_SQL = ("SELECT lot_no, SUM(qty) AS issued FROM sim_material_issues WHERE lot_no IN ({marks}) "
                     "GROUP BY lot_no")
HEADERS_IN_SQL = ("SELECT * FROM sim_bom_headers WHERE bom_type = %s AND parent_item_code IN ({marks}) "
                  "ORDER BY parent_item_code, effective_from")
SUBSTITUTES_IN_SQL = ("SELECT bom_id, line_no, substitute_item_code, ratio FROM sim_mbom_substitutes "
                      "WHERE bom_id IN ({marks})")
PLANS_IN_SQL = ("SELECT plan_id, item_code, limit_source, approval_status FROM sim_inspection_plans "
                "WHERE item_code IN ({marks})")
# the counts of the gaps section (all records, but only counted by MySQL)
PLANS_COUNT_SQL = ("SELECT COUNT(*) AS n, SUM(CASE WHEN COALESCE(approval_status, '') <> 'Approved' THEN 1 ELSE 0 END) "
                   "AS unverified FROM sim_inspection_plans")
# nearly every serial is released, so the status index only adds a lookup per row: a plain scan is ~3x faster
RELEASED_ALL_SQL = ("SELECT /*+ NO_INDEX(sim_serials ix_sim_serials_status) */ COUNT(*) AS n, "
                    "COUNT(DISTINCT item_code) AS products FROM sim_serials WHERE status = %s")
# the supply rows behind the product: by its supplier lots, the outside processing and vendor moves of their items
SUPPLY_IN_SQL = {
    "po_lines": ("sim_purchase_order_lines", "lot_no",
                 "SELECT * FROM sim_purchase_order_lines WHERE lot_no IN ({marks}) ORDER BY po_no, line_no"),
    "grns": ("sim_goods_receipts", "lot_no", "SELECT * FROM sim_goods_receipts WHERE lot_no IN ({marks}) ORDER BY grn_no"),
    "invoices": ("sim_supplier_invoices", "lot_no",
                 "SELECT * FROM sim_supplier_invoices WHERE lot_no IN ({marks}) ORDER BY invoice_no"),
    "osps": ("sim_outside_process_orders", "item_code",
             "SELECT * FROM sim_outside_process_orders WHERE item_code IN ({marks}) ORDER BY osp_no"),
    "moves": ("sim_vendor_stock_moves", "item_code",
              "SELECT * FROM sim_vendor_stock_moves WHERE item_code IN ({marks}) ORDER BY move_no"),
}
OSPS_OF_LOTS_SQL = "SELECT * FROM sim_outside_process_orders WHERE lot_no IN ({marks}) ORDER BY osp_no"
SUBCONTRACTORS_SQL = "SELECT vendor_id FROM sim_subcontractors ORDER BY vendor_id"
OTS_SQL = {
    "allocations": "SELECT * FROM sim_serial_allocations WHERE product_code = %s ORDER BY allocation_id",
    "configs": "SELECT * FROM sim_order_configurations WHERE product_code = %s ORDER BY sales_order_line_id",
    "returns": "SELECT * FROM sim_returns_warranty WHERE product_code = %s ORDER BY return_id",
}
SHIPMENTS_IN_SQL = ("SELECT shipment_no, packed_at, shipped_at, status FROM sim_shipments WHERE shipment_no IN ({marks}) "
                    "ORDER BY shipment_no")
FEEDBACK_SQL = "SELECT COUNT(*) AS n FROM sim_field_feedback"
ASSUMPTIONS_SQL = "SELECT approval_status, COUNT(*) AS n FROM sim_assumptions GROUP BY approval_status"

COMMANDS = {"bom": "python ml/bom_demo.py", "production": "python ml/production_demo.py",
            "supply": "python ml/supply_demo.py", "ots": "python ml/order_to_sale_demo.py",
            "documents": "python manage.py seed_production_documents",
            "assumptions": "python ml/assumptions_register.py"}


class Stop(Exception):
    """The validation cannot start (no orders of the product, an unknown order)."""


# ---------- small helpers ----------

def _num(value):
    return float(value) if value is not None else 0.0


def _day(value):
    return production._day(value)


def _named(problems):
    """'a, b, c ...' - the first SHOW keys of a broken rule."""
    return ", ".join(str(p) for p in problems[:SHOW]) + (" ..." if len(problems) > SHOW else "")


def _check(key, label, status, numbers, detail=""):
    return {"key": key, "label": label, "status": status, "numbers": list(numbers), "detail": detail}


def _missing(found, *names):
    return [n for n in names if n not in found]


def _gap_missing(key, label, missing, command):
    return _check(key, label, GAP, [], f"Not checked: {', '.join(missing)} not in ss_gold ({command}).")


def _rows(sql, params=()):
    return production._rows(sql, params, max_rows=MAX_ROWS)


def _ratio_map(subs):
    return {(s["bom_id"], int(s["line_no"]), s["substitute_item_code"]): _num(s["ratio"]) or 1.0 for s in subs}


def _rows_in(sql, keys, params=()):
    """The rows of a {marks} SQL for these keys, IN_CHUNK keys per query (the keys are driver parameters)."""
    keys = sorted({k for k in keys if k not in (None, "")})
    out = []
    for start in range(0, len(keys), IN_CHUNK):
        part = keys[start:start + IN_CHUNK]
        out += _rows(sql.format(marks=", ".join(["%s"] * len(part))), tuple(params) + tuple(part))
    return out


def _if(found, table, make, missing=None):
    """make, or a read that gives `missing` when the table is not in ss_gold."""
    return make if table in found else (lambda: missing)


# ---------- reading ----------

TREE_TABLES = {"orders": "sim_production_orders", "requirements": "sim_order_requirements",
               "issues": "sim_material_issues", "logs": "sim_operation_logs", "receipts": "sim_production_receipts",
               "ncs": "sim_nonconformances", "mbom_lines": "sim_mbom_lines"}
OTS_TABLES = {"allocations": "sim_serial_allocations", "configs": "sim_order_configurations",
              "returns": "sim_returns_warranty"}


def read(product):
    """Every row the checks need, read for this product only (its order trees, serials, the lots down its tree, the
    supply and sales rows of those); the all-records numbers of the gaps section are counted by MySQL."""
    found = production.tables()
    data = {"found": found, "product": product}
    params = TREE_PARAMS(product)
    # 1. the product's own records (independent reads, side by side)
    names = list(SQL) + ["serials", "as_built", "item"] + list(OTS_TABLES) + [
        "feedback", "assumptions", "plans_all", "released_all", "subcontractors"]
    makes = [_if(found, TREE_TABLES[name], lambda sql=sql: _rows(sql, params))
             if "sim_production_orders" in found else (lambda: None) for name, sql in SQL.items()]
    makes += [_if(found, "sim_serials", lambda: _rows(SERIALS_SQL, (product,))),
              (lambda: _rows(AS_BUILT_SQL, (product,))) if {"sim_serials", "sim_as_built_lines"} <= found
              else (lambda: None),
              _if(found, "sim_items", lambda: _rows(ITEM_SQL, (product,)), [])]
    makes += [_if(found, table, lambda sql=OTS_SQL[name]: _rows(sql, (product,))) for name, table in OTS_TABLES.items()]
    makes += [_if(found, "sim_field_feedback", lambda: int(_num(_rows(FEEDBACK_SQL)[0]["n"]))),
              _if(found, "sim_assumptions", lambda: {r["approval_status"]: int(_num(r["n"]))
                                                     for r in _rows(ASSUMPTIONS_SQL)}),
              _if(found, "sim_inspection_plans", lambda: _rows(PLANS_COUNT_SQL)[0]),
              _if(found, "sim_serials", lambda: _rows(RELEASED_ALL_SQL, (RELEASED,))[0]),
              _if(found, "sim_subcontractors", lambda: _rows(SUBCONTRACTORS_SQL))]
    data.update(zip(names, production.together(*makes)))
    item = data.pop("item")
    data["description"] = item[0]["description"] if item else ""
    # 2. the lots down the tree (a made lot -> the lots issued to the order that made it, in any tree)
    _lot_closure(data)
    # 3. what those orders, items and lots name
    orders = data["orders"] or []
    items = {o["item_code"] for o in orders} | {product}
    supplier_lots = {k for k, lot in data["lot"].items() if lot["lot_kind"] == SUPPLIER_LOT}
    supplier_items = {data["lot"][k]["item_code"] for k in supplier_lots}
    used_lots = {i["lot_no"] for i in data["issues"] or []}
    names = ["headers", "substitutes", "plans", "lot_issued", "shipments"] + list(SUPPLY_IN_SQL) + ["osps_of_lots"]
    makes = [_if(found, "sim_bom_headers", lambda: _rows_in(HEADERS_IN_SQL, items, ("MBOM",))),
             _if(found, "sim_mbom_substitutes", lambda: _rows_in(SUBSTITUTES_IN_SQL, {o["bom_id"] for o in orders}),
                 []),
             _if(found, "sim_inspection_plans", lambda: _rows_in(PLANS_IN_SQL, items)),
             _if(found, "sim_material_issues", lambda: {r["lot_no"]: _num(r["issued"])
                                                        for r in _rows_in(LOT_ISSUED_IN_SQL, used_lots)}),
             _if(found, "sim_shipments", lambda: _rows_in(SHIPMENTS_IN_SQL, {a.get("shipment_no")
                                                                             for a in data["allocations"] or []}))]
    makes += [_if(found, table, lambda sql=sql, key=key: _rows_in(sql, supplier_lots if key == "lot_no"
                                                                  else supplier_items))
              for table, key, sql in SUPPLY_IN_SQL.values()]
    makes.append(_if(found, "sim_outside_process_orders", lambda: _rows_in(OSPS_OF_LOTS_SQL, supplier_lots), []))
    data.update(zip(names, production.together(*makes)))
    if data["osps"] is not None:      # an outside-processing order of a lot behind the product, whatever its item
        have = {o["osp_no"] for o in data["osps"]}
        data["osps"] = sorted(data["osps"] + [o for o in data.pop("osps_of_lots") if o["osp_no"] not in have],
                              key=lambda o: o["osp_no"])
    _index(data)
    return data


def _lot_closure(data):
    """data["lots"] (None without sim_material_lots) and data["order_lots"] {order_no: {lot_no}}: from the lots issued
    to the product's orders, the as-built lots of its pumps and the lots its orders made, each made lot's source order
    (in any tree) -> the lots issued to it -> ... down to the supplier lots. Only these lots and orders are read."""
    order_lots = defaultdict(set)
    for i in data["issues"] or []:
        order_lots[i["order_no"]].add(i["lot_no"])
    data["order_lots"] = order_lots
    if "sim_material_lots" not in data["found"]:
        data["lots"], data["lot"] = None, {}
        return
    known_orders = set(order_lots) | {o["order_no"] for o in data["orders"] or []}
    lots, asked = {}, set()
    todo = (set().union(*order_lots.values()) | {a["lot_no"] for a in data["as_built"] or [] if a.get("lot_no")}
            | {r["finished_lot_no"] for r in data["receipts"] or [] if r.get("finished_lot_no")})
    while todo:
        asked |= todo
        rows = _rows_in(LOTS_IN_SQL, todo)
        lots.update((lot["lot_no"], lot) for lot in rows)
        sources = {lot["source_order_no"] for lot in rows
                   if lot["lot_kind"] != SUPPLIER_LOT and lot.get("source_order_no")} - known_orders
        known_orders |= sources
        if sources and "sim_material_issues" in data["found"]:
            for r in _rows_in(ORDER_LOTS_IN_SQL, sources):
                order_lots[r["order_no"]].add(r["lot_no"])
        todo = {lot for s in sources for lot in order_lots.get(s, ())} - asked
    data["lots"] = [lots[k] for k in sorted(lots)]
    data["lot"] = lots


def _index(data):
    orders = data["orders"] or []
    data["order"] = {o["order_no"]: o for o in orders}
    for name in ("requirements", "issues", "logs", "receipts", "ncs"):
        by = defaultdict(list)
        for row in data[name] or []:
            by[row["order_no"]].append(row)
        data[f"{name}_of"] = by
    data["lot"] = {lot["lot_no"]: lot for lot in data["lots"] or []}
    data["lines_of_bom"] = defaultdict(list)
    for line in data["mbom_lines"] or []:
        data["lines_of_bom"][line["bom_id"]].append(line)
    data["ratio"] = _ratio_map(data["substitutes"])
    data["walk"] = _walk(data)


def _walk(data):
    """The lots behind the product, down the tree: from the lots issued to its orders and the as-built lots of its
    pumps, each made lot -> the lots issued to the order that made it (in any tree) -> ... -> supplier lots.
    {"seen", "made", "supplier", "unresolved"} (sets / list)."""
    start = {i["lot_no"] for i in data["issues"] or []} | {a["lot_no"] for a in data["as_built"] or [] if a.get("lot_no")}
    seen, made, supplier, unresolved = set(), set(), set(), []
    todo = sorted(start)
    while todo:
        lot_no = todo.pop()
        if lot_no in seen:
            continue
        seen.add(lot_no)
        lot = data["lot"].get(lot_no)
        if lot is None:
            unresolved.append(lot_no)
        elif lot["lot_kind"] == SUPPLIER_LOT:
            supplier.add(lot_no)
        else:
            made.add(lot_no)
            source = lot.get("source_order_no")
            below = data["order_lots"].get(source) if source else None
            if not below:
                unresolved.append(f"{lot_no} (order {source or '-'} has no issues)")
            todo.extend(below or ())
    return {"seen": seen, "made": made, "supplier": supplier, "unresolved": unresolved}


# ---------- 1 + 2: BOM counts and the quantity explosion (portal/bom.py) ----------

def check_bom(data, product, example):
    label = "BOM headers by level, type and approval"
    try:
        reply = bom.explosion(product, qty="1")
    except (bom.BadRequest, bom.NotFound) as exc:
        return [_check("bom_counts", label, FAIL, [], str(exc)), _check("explosion", "Quantity explosion", GAP, [],
                                                                       "Not checked: the product has no BOM.")], None
    if not reply["ready"]:
        missing = reply["not_ready"]["missing_tables"] + reply["not_ready"].get("missing_columns", [])
        return [_gap_missing("bom_counts", label, missing, COMMANDS["bom"]),
                _gap_missing("explosion", "Quantity explosion", missing, COMMANDS["bom"])], reply
    s = reply["counts"]["bom_structures"]
    numbers = [f"{s['total']} headers: EBOM {s['ebom']}, MBOM {s['mbom']}; approved {s['approved']}, proposed "
               f"{s['proposed']}"]
    numbers += [f"{lv['label']}: {lv['items']} item(s), {lv['total']} headers (EBOM {lv['ebom']}, MBOM {lv['mbom']}; "
                f"approved {lv['approved']}, proposed {lv['proposed']})" for lv in s["by_level"]]
    no_mbom = [lv["label"] for lv in s["by_level"] if lv["items"] and lv["mbom"] - lv["proposed"] <= 0]
    checks = {c["key"]: c for c in reply["checks"]}
    known = checks.get("components_known", {}).get("ok", False)
    status = PASS if not no_mbom and known else FAIL
    detail = "" if status == PASS else (f"No approved MBOM at: {', '.join(no_mbom)}. " if no_mbom else "") + \
        (checks.get("components_known", {}).get("detail", "") if not known else "")
    out = [_check("bom_counts", label, status, numbers, detail)]
    out.append(_explosion(data, product, reply, example))
    return out, reply


def _explosion(data, product, reply, example):
    label = "Quantity explosion: qty 1 and each order's quantity against its frozen requirement lines"
    t = reply["explosion"]["totals"]
    numbers = [f"qty 1 on {reply['request']['date']}: {t['lines']} lines, {t['components']} components "
               f"({t['made_items']} made, {t['bought_items']} bought), material {t['material_cost_inr']:,.2f} INR"]
    bad_checks = [c for c in reply["checks"] if not c["ok"]]
    numbers.append(f"BOM checks on qty 1: {len(reply['checks']) - len(bad_checks)} of {len(reply['checks'])} hold")
    problems = [f"{c['key']}: {c['detail']}" for c in bad_checks]
    finished = [o for o in data["orders"] or [] if o["order_level"] == FINISHED]
    frozen_bad, frozen_gap = [], []
    if data["requirements"] is None:
        frozen_gap.append("sim_order_requirements")
    else:
        for o in finished:
            try:
                r = bom.explosion(product, order=o["order_no"])
            except (bom.BadRequest, bom.NotFound) as exc:
                frozen_bad.append(f"{o['order_no']} ({exc})")
                continue
            c = next((c for c in r["checks"] if c["key"] == "order_frozen"), None)
            if c is None or not c["ok"]:
                frozen_bad.append(o["order_no"])
            if o["order_no"] == example and r.get("order"):
                lines = r["order"]["frozen_lines"]
                numbers.append(f"example {example}: qty {_fmt(r['order']['planned_qty'])}, {len(lines)} frozen lines, "
                               f"largest difference to the explosion "
                               f"{max((abs(_num(x['difference'])) for x in lines), default=0):.4f}")
        numbers.append(f"finished-product orders: {len(finished) - len(frozen_bad)} of {len(finished)} have frozen lines "
                       "= the explosion for their planned quantity (bom.explosion order_frozen)")
        problems += [f"frozen lines differ: {_named(frozen_bad)}"] if frozen_bad else []
        lines_bad, checked = _frozen_all_levels(data)
        numbers.append(f"orders of every level: {checked - len(lines_bad)} of {checked} have requirement lines = their "
                       "MBOM revision's lines x planned quantity (raw stock of a machined part rounded up)")
        problems += [f"requirement lines differ from the MBOM: {_named(lines_bad)}"] if lines_bad else []
    status = FAIL if problems else (GAP if frozen_gap else PASS)
    detail = "; ".join(problems) if problems else (
        f"Not checked against the orders: {', '.join(frozen_gap)} missing ({COMMANDS['production']})." if frozen_gap
        else "")
    return _check("explosion", label, status, numbers, detail)


def _frozen_all_levels(data):
    """(orders whose requirement lines are not their MBOM's lines x planned qty, orders checked)."""
    bad = []
    orders = data["orders"] or []
    for o in orders:
        mbom = {int(x["line_no"]): x for x in data["lines_of_bom"].get(o["bom_id"], [])}
        lines = {int(x["line_no"]): x for x in data["requirements_of"].get(o["order_no"], [])}
        if not mbom or set(mbom) != set(lines):
            bad.append(o["order_no"])
            continue
        planned = _num(o["planned_qty"])
        for no, line in lines.items():
            m = mbom[no]
            exact = planned * _num(m["gross_qty_per"])
            required = _num(line["required_qty"])
            same = (line["component_item_code"] == m["component_item_code"] and line.get("bom_id") in (None, o["bom_id"])
                    and abs(_num(line["gross_qty_per"]) - _num(m["gross_qty_per"])) <= EPS)
            rounded_up = o["order_level"] == MACHINED and abs(required - math.ceil(exact - QTY_TOL)) <= QTY_TOL
            if not same or not (abs(required - exact) <= QTY_TOL or rounded_up):
                bad.append(o["order_no"])
                break
    return bad, len(orders)


def _fmt(value):
    value = _num(value)
    return f"{value:,.0f}" if abs(value - round(value)) < EPS else f"{value:,.3f}"


# ---------- 3: revision effectivity ----------

def check_effectivity(data):
    label = "Revision effectivity: each order uses the approved revision effective on its order date"
    missing = _missing(data["found"], "sim_production_orders", "sim_bom_headers")
    if missing:
        return _gap_missing("effectivity", label, missing, COMMANDS["production"])
    by_parent = defaultdict(list)
    for h in data["headers"]:
        by_parent[h["parent_item_code"]].append(
            {"bom_id": h["bom_id"], "revision": h["revision"], "effective_from": _day(h["effective_from"]),
             "effective_to": _day(h.get("effective_to")), "approval_status": h.get("approval_status"),
             "status": h.get("status"), "lines": []})
    header = {h["bom_id"]: h for rows in by_parent.values() for h in rows}
    usable = {parent: [h for h in rows if bom.usable(h)] for parent, rows in by_parent.items()}
    wrong, unusable = [], []
    used = Counter()
    for o in data["orders"]:
        used[o["bom_id"]] += 1
        h = header.get(o["bom_id"])
        if h is None or not bom.usable(h):
            unusable.append(o["order_no"])
            continue
        expected = material_plan.effective_bom(usable, o["item_code"], _day(o["order_date"]))
        if expected is None or expected["bom_id"] != o["bom_id"]:
            wrong.append(f"{o['order_no']} ({o['bom_id']}, expected {expected['bom_id'] if expected else 'none'})")
    items = {o["item_code"] for o in data["orders"]}
    not_usable = [h for item in items for h in by_parent.get(item, []) if not bom.usable(h)]
    used_not_usable = [h["bom_id"] for h in not_usable if used.get(h["bom_id"])]
    revisions = sorted(used.items())
    numbers = [f"{len(data['orders'])} orders ({_level_counts(data['orders'])}) on {len(revisions)} MBOM revision(s): "
               + ", ".join(f"{b} {n}" for b, n in revisions[:8]) + (" ..." if len(revisions) > 8 else ""),
               f"revisions of these items not approved for production: {len(not_usable)} "
               f"({', '.join(h['bom_id'] + ' ' + str(h.get('approval_status') or h.get('status')) for h in not_usable[:4])}"
               f"{' ...' if len(not_usable) > 4 else ''}) - used by {len(used_not_usable)} orders"]
    problems = []
    if unusable:
        problems.append(f"orders on a revision that is not approved or not there: {_named(unusable)}")
    if wrong:
        problems.append(f"orders not on the revision effective on their order date: {_named(wrong)}")
    return _check("effectivity", label, FAIL if problems else PASS, numbers, "; ".join(problems))


def _level_counts(orders):
    c = Counter(o["order_level"] for o in orders)
    return ", ".join(f"{k.lower()} {c[k]}" for k in (FINISHED, SUBASSEMBLY, MACHINED) if c.get(k))


# ---------- 4: stock reconciliation per order ----------

def check_stock(data, example):
    label = "Stock reconciliation per order: planned, issued, output, scrap, returns, remaining lot stock"
    missing = _missing(data["found"], "sim_production_orders", "sim_order_requirements", "sim_material_issues",
                       "sim_production_receipts", "sim_material_lots")
    if missing:
        return _gap_missing("stock", label, missing, COMMANDS["production"])
    problems = defaultdict(list)
    ratio = data["ratio"]
    variance_lines = 0
    for o in data["orders"]:
        no = o["order_no"]
        good, scrap, started = int(_num(o["good_qty"])), int(_num(o["scrap_qty"])), int(_num(o["started_qty"]))
        if good + scrap != started:
            problems["started = good + scrap"].append(no)
        receipts = data["receipts_of"].get(no, [])
        if len(receipts) != 1 or int(_num(receipts[0]["qty_received"])) != good:
            problems["one receipt = good output"].append(no)
        lines = {int(x["line_no"]): x for x in data["requirements_of"].get(no, [])}
        issued = defaultdict(float)
        for i in data["issues_of"].get(no, []):
            line = lines.get(int(_num(i["bom_line_no"])))
            if line is None:
                problems["issues only on the order's requirement lines"].append(i["issue_id"])
                continue
            if i["item_code"] == line["component_item_code"]:
                issued[int(line["line_no"])] += _num(i["qty"])
            elif i["item_code"] == line.get("substitute_item_code") or (
                    o["bom_id"], int(line["line_no"]), i["item_code"]) in ratio:
                issued[int(line["line_no"])] += _num(i["qty"]) / ratio.get((o["bom_id"], int(line["line_no"]),
                                                                            i["item_code"]), 1.0)
            else:
                problems["issues only on the order's requirement lines"].append(i["issue_id"])
        variance_lines += sum(1 for n, x in lines.items() if abs(issued.get(n, 0.0) - _num(x["required_qty"])) > QTY_TOL)
        if o["order_level"] != FINISHED and receipts:
            lot = data["lot"].get(receipts[0]["finished_lot_no"])
            if lot is None or abs(_num(lot["received_qty"]) - _num(receipts[0]["qty_received"])) > EPS:
                problems["made lot = its order's receipt"].append(no)
    lots_used = {i["lot_no"] for i in data["issues"]}
    remaining = {}
    for lot_no in sorted(lots_used):
        lot = data["lot"].get(lot_no)
        if lot is None:
            problems["every issued lot exists"].append(lot_no)
            continue
        left = _num(lot["received_qty"]) - data["lot_issued"].get(lot_no, 0.0)
        remaining[lot_no] = left
        if left < -EPS:
            problems["no lot issued beyond what it received"].append(lot_no)
    serials = data["serials"] or []
    by_order = defaultdict(Counter)
    for s in serials:
        by_order[s["order_no"]][s["status"]] += 1
    if data["serials"] is not None:
        for o in data["orders"]:
            if o["order_level"] != FINISHED:
                continue
            c = by_order.get(o["order_no"], Counter())
            if c[RELEASED] + c[HELD] != int(_num(o["good_qty"])) or c[SCRAPPED] != int(_num(o["scrap_qty"])):
                problems["pumps released + held = received, scrapped = scrap"].append(o["order_no"])
    negative = [i["issue_id"] for i in data["issues"] if _num(i["qty"]) < 0]
    supplier_left = {k: v for k, v in remaining.items() if data["lot"][k]["lot_kind"] == SUPPLIER_LOT}
    made_left = {k: v for k, v in remaining.items() if data["lot"][k]["lot_kind"] != SUPPLIER_LOT}
    totals = Counter()
    for o in data["orders"]:
        totals["planned"] += int(_num(o["planned_qty"]))
        totals["started"] += int(_num(o["started_qty"]))
        totals["good"] += int(_num(o["good_qty"]))
        totals["scrap"] += int(_num(o["scrap_qty"]))
    numbers = [f"{len(data['orders'])} orders: planned {totals['planned']:,}, started {totals['started']:,}, accepted "
               f"output {totals['good']:,}, scrap {totals['scrap']:,}",
               f"{len(data['requirements'])} requirement lines, {len(data['issues'])} issues; lines with issued <> "
               f"required (the material variance, shown not hidden): {variance_lines}",
               f"returns to stores: {len(negative)} (the records have no material returns; an extra piece is issued "
               "as 'Replacement for scrap')",
               f"lots issued to these orders: {len(supplier_left)} supplier lots (remaining stock "
               f"{_fmt(sum(supplier_left.values()))}, {sum(1 for v in supplier_left.values() if v > EPS)} lots not "
               f"empty), {len(made_left)} made lots (remaining {_fmt(sum(made_left.values()))})"]
    o = data["order"].get(example)
    if o:
        lines = data["requirements_of"].get(example, [])
        issued_qty = sum(_num(i["qty"]) for i in data["issues_of"].get(example, []))
        c = by_order.get(example, Counter())
        numbers.append(f"example {example}: planned {_fmt(o['planned_qty'])}, started {_fmt(o['started_qty'])}, "
                       f"accepted {_fmt(o['good_qty'])}, scrap {_fmt(o['scrap_qty'])}; {len(lines)} lines required "
                       f"{_fmt(sum(_num(x['required_qty']) for x in lines))}, issued {_fmt(issued_qty)} (all units); "
                       f"pumps released {c[RELEASED]}, held {c[HELD]}, scrapped {c[SCRAPPED]}")
    detail = "; ".join(f"{rule}: {_named(keys)}" for rule, keys in problems.items())
    return _check("stock", label, FAIL if problems else PASS, numbers, detail)


# ---------- 5: vendor-held material ----------

def _supplier_lots(data):
    """The supplier lots behind the product: issued to its orders, or reached down the lot tree of its pumps (a
    machined part made in another product's tree brings that order's raw lots)."""
    return sorted(data["walk"]["supplier"])


def check_vendor_held(data):
    from portal import supply
    label = "Vendor-held material: sent = returned + loss + held"
    missing = _missing(data["found"], "sim_outside_process_orders", "sim_vendor_stock_moves", "sim_subcontractors")
    if missing:
        return _gap_missing("vendor_held", label, missing, COMMANDS["supply"])
    if data["issues"] is None:
        return _gap_missing("vendor_held", label, ["sim_material_issues"], COMMANDS["production"])
    lots = set(_supplier_lots(data))
    items = {data["lot"][lot]["item_code"] for lot in lots}
    mine = [o for o in data["osps"] if o.get("lot_no") in lots or (not o.get("lot_no") and o["item_code"] in items)]
    bad = [o["osp_no"] for o in mine if abs(_num(o["sent_qty"]) - _num(o["returned_qty"]) - _num(o["loss_qty"])
                                            - _num(o["held_qty"])) > EPS]
    vendors = {s["vendor_id"] for s in data["subcontractors"]}
    held = {k: v for k, v in supply.vendor_held_stock(data["moves"], vendors).items() if k[1] in items}
    on_orders = defaultdict(float)
    for o in data["osps"]:
        if o["item_code"] in items and _num(o["held_qty"]) > EPS:
            on_orders[(o["vendor_id"], o["item_code"])] += _num(o["held_qty"])
    off = [f"{v} {i}" for v, i in sorted(set(held) | set(on_orders))
           if abs(held.get((v, i), 0.0) - on_orders.get((v, i), 0.0)) > EPS]
    open_ = [o for o in mine if _num(o["held_qty"]) > EPS]
    s = {k: sum(_num(o[k]) for o in mine) for k in ("sent_qty", "returned_qty", "loss_qty", "held_qty")}
    numbers = [f"{len(lots)} supplier lots behind the product ({len(items)} items); {len(mine)} outside-processing "
               f"orders of them or of the same items still at the vendor",
               f"sent {_fmt(s['sent_qty'])} = returned {_fmt(s['returned_qty'])} + loss {_fmt(s['loss_qty'])} + held "
               f"{_fmt(s['held_qty'])}; open orders at a vendor: {len(open_)}",
               f"vendor-held stock from the moves: {_fmt(sum(held.values()))} in {len(held)} vendor / item pair(s); "
               f"on open orders {_fmt(sum(on_orders.values()))}"]
    if not mine:
        return _check("vendor_held", label, GAP, numbers,
                      "No outside processing behind this product: nothing to balance (the rule is not exercised).")
    problems = ([f"sent <> returned + loss + held: {_named(bad)}"] if bad else []) + \
        ([f"moves <> open orders: {_named(off)}"] if off else [])
    return _check("vendor_held", label, FAIL if problems else PASS, numbers, "; ".join(problems))


# ---------- 6: as-built trace ----------

def check_as_built(data):
    label = "As-built trace: pump head + motor per released pump, lots down to supplier lots and purchase orders"
    missing = _missing(data["found"], "sim_serials", "sim_as_built_lines", "sim_material_lots", "sim_material_issues")
    if missing:
        return _gap_missing("as_built", label, missing, COMMANDS["production"])
    released = [s for s in data["serials"] if s["status"] == RELEASED]
    lines_of = defaultdict(list)
    for a in data["as_built"]:
        lines_of[a["serial_no"]].append(a)
    no_head = [s["serial_no"] for s in released if sum(1 for a in lines_of.get(s["serial_no"], [])
                                                       if a["role"] == "Pump head") != 1]
    no_motor = [s["serial_no"] for s in released if sum(1 for a in lines_of.get(s["serial_no"], [])
                                                        if a["role"] == "Motor") != 1]
    motors = Counter(a["component_serial"] for a in data["as_built"] if a["role"] == "Motor" and a.get("component_serial"))
    twice = [m for m, n in motors.items() if n > 1]
    walk = data["walk"]
    seen, made, supplier, unresolved = walk["seen"], walk["made"], walk["supplier"], walk["unresolved"]
    outside = sorted({data["lot"][lot]["source_order_no"] for lot in made
                      if data["lot"][lot].get("source_order_no") not in data["order"]})
    numbers = [f"{len(released)} released pumps: {len(released) - len(no_head)} with one pump head, "
               f"{len(released) - len(no_motor)} with one motor; {len(motors)} motor serials, used twice: {len(twice)}",
               f"lots reached down the tree: {len(seen)} ({len(made)} made lots, {len(supplier)} supplier lots), "
               f"unresolved {len(unresolved)}; made lots from orders of other products' trees (free stock of shared "
               f"parts): {len(outside)}"]
    problems = []
    if no_head:
        problems.append(f"no single pump head: {_named(no_head)}")
    if no_motor:
        problems.append(f"no single motor: {_named(no_motor)}")
    if twice:
        problems.append(f"motor serial used twice: {_named(twice)}")
    if unresolved:
        problems.append(f"lots that do not resolve: {_named(unresolved)}")
    gap = ""
    if data["po_lines"] is None or data["grns"] is None:
        gap = f"Supplier lots not checked against purchase orders: the supply tables are missing ({COMMANDS['supply']})."
    else:
        po_lots = {r["lot_no"] for r in data["po_lines"] if r.get("lot_no") and r.get("po_kind") == "Material"}
        grn_lots = {g["lot_no"] for g in data["grns"] if g.get("creates_lot") == "Y"}
        no_po = sorted(supplier - po_lots)
        no_grn = sorted(supplier - grn_lots)
        numbers.append(f"supplier lots with a material PO line: {len(supplier) - len(no_po)} of {len(supplier)}; with "
                       f"the goods receipt that made the lot: {len(supplier) - len(no_grn)} of {len(supplier)}")
        if no_po:
            problems.append(f"supplier lots without a PO line: {_named(no_po)}")
        if no_grn:
            problems.append(f"supplier lots without a goods receipt: {_named(no_grn)}")
    status = FAIL if problems else (GAP if gap or not released else PASS)
    return _check("as_built", label, status, numbers, "; ".join(problems) or gap or
                  ("" if released else "No released pump of this product."))


# ---------- 7: inspection release and documents ----------

def check_release(data):
    label = "Inspection release: no released pump without passed checks; its documents in the registry"
    missing = _missing(data["found"], "sim_serials", "sim_nonconformances")
    if missing:
        return _gap_missing("inspection_release", label, missing, COMMANDS["production"])
    released = [s for s in data["serials"] if s["status"] == RELEASED]
    open_ncs = {n["order_no"] for n in data["ncs"] if n.get("status") == "Open"}
    failed = [s["serial_no"] for s in released if not production._checks_passed(s)]
    with_open = [s["serial_no"] for s in released if s["order_no"] in open_ncs]
    no_report = [s["serial_no"] for s in released if not s.get("test_report_doc")]
    count = Counter(s["status"] for s in data["serials"])
    numbers = [f"{len(data['serials'])} pumps: released {count[RELEASED]}, held {count[HELD]}, scrapped "
               f"{count[SCRAPPED]}; released with a check not passed: {len(failed)}, with an open NC of the order: "
               f"{len(with_open)}"]
    problems = []
    if failed:
        problems.append(f"released without passed checks: {_named(failed)}")
    if with_open:
        problems.append(f"released with an open NC: {_named(with_open)}")
    if no_report:
        problems.append(f"released without a test report number: {_named(no_report)}")
    if data["plans"] is not None:
        items = {o["item_code"] for o in data["orders"] or []}
        plans = [p for p in data["plans"] if p["item_code"] in items]
        unverified = sum(1 for p in plans if str(p.get("approval_status") or "") != "Approved")
        numbers.append(f"inspection plans of the tree's items: {len(plans)}, limits unverified (project assumption): "
                       f"{unverified}")
    required = {}
    for s in released:
        required[s["serial_no"]] = [d.strip() for d in str(s.get("required_documents") or "").split(";") if d.strip()]
    wanted = sorted({d for docs in required.values() for d in docs})
    try:
        approved = {}
        for start in range(0, len(wanted), DOC_CHUNK):
            approved.update(production._approved_doc_nos(wanted[start:start + DOC_CHUNK]))
    except DatabaseError:
        status = FAIL if problems else GAP
        return _check("inspection_release", label, status, numbers,
                      "; ".join(problems + ["the document registry (app database) could not be read"]))
    missing_docs = [d for d in wanted if d not in approved]
    by_kind = Counter(production._doc_kind(d) or "other" for d in missing_docs)
    short = [s for s, docs in required.items() if any(d not in approved for d in docs)]
    numbers.append(f"required documents of the released pumps: {len(wanted)} distinct, with an approved version in "
                   f"the registry: {len(wanted) - len(missing_docs)}, missing: {len(missing_docs)}"
                   + (" (" + ", ".join(f"{k} {n}" for k, n in sorted(by_kind.items())) + ")" if by_kind else ""))
    numbers.append(f"released pumps with every required document: {len(released) - len(short)} of {len(released)}")
    if problems:
        return _check("inspection_release", label, FAIL, numbers, "; ".join(problems))
    if missing_docs:
        return _check("inspection_release", label, GAP, numbers,
                      f"The records release {len(short)} pumps whose documents are not all in the registry "
                      f"({COMMANDS['documents']}; test reports of other pumps: --test-reports all). Counted, not hidden.")
    return _check("inspection_release", label, PASS if released else GAP, numbers,
                  "" if released else "No released pump of this product.")


# ---------- 8: cost rollup and invoices ----------

def check_cost(data):
    label = "Cost rollup: order costs = issues + operation logs; supplier invoices three-way match"
    missing = _missing(data["found"], "sim_production_orders", "sim_material_issues", "sim_operation_logs")
    if missing:
        return _gap_missing("cost", label, missing, COMMANDS["production"])
    bad_material, bad_operation = [], []
    totals = Counter()
    for o in data["orders"]:
        issues = sum(_num(i["cost_inr"]) for i in data["issues_of"].get(o["order_no"], []))
        logs = data["logs_of"].get(o["order_no"], [])
        actual_ops = sum(_num(g.get("actual_cost_inr")) for g in logs)
        if abs(issues - _num(o["actual_material_cost_inr"])) > 0.05 + 1e-4 * abs(issues):
            bad_material.append(o["order_no"])
        if abs(actual_ops - _num(o["actual_operation_cost_inr"])) > 0.05 + 1e-4 * abs(actual_ops):
            bad_operation.append(o["order_no"])
        if o["order_level"] == FINISHED:
            totals["good"] += _num(o["good_qty"])
        totals["material"] += issues
        totals["operations"] += actual_ops
        totals["planned_material"] += _num(o["planned_material_cost_inr"])
        totals["planned_operations"] += _num(o["planned_operation_cost_inr"])   # route x good output
    actual = totals["material"] + totals["operations"]
    numbers = [f"{len(data['orders'])} orders: actual material {totals['material']:,.2f} INR (planned "
               f"{totals['planned_material']:,.2f}), operations {totals['operations']:,.2f} INR (planned "
               f"{totals['planned_operations']:,.2f}, the route x good output); orders whose material cost <> issues: "
               f"{len(bad_material)}, actual operation cost <> logs: {len(bad_operation)}"]
    if totals["good"]:
        numbers.append(f"all levels together per finished pump received: {actual / totals['good']:,.2f} INR "
                       f"({totals['good']:,.0f} pumps)")
    problems = ([f"material cost <> issues: {_named(bad_material)}"] if bad_material else []) + \
        ([f"operation cost <> logs: {_named(bad_operation)}"] if bad_operation else [])
    gap = ""
    if data["invoices"] is None:
        gap = f"Supplier invoices not checked: sim_supplier_invoices missing ({COMMANDS['supply']})."
    else:
        lots = set(_supplier_lots(data))
        invs = [i for i in data["invoices"] if i.get("lot_no") in lots]
        bad = [i["invoice_no"] for i in invs
               if abs(round(_num(i["billed_qty"]) * _num(i["unit_price_inr"]), 2) - _num(i["amount_inr"])) > MONEY_TOL
               or abs(_num(i["billed_qty"]) - _num(i["accepted_qty"])) > EPS
               or (abs(_num(i["po_qty"]) - _num(i["billed_qty"])) > EPS and not i.get("match_note"))]
        material = Counter(i["lot_no"] for i in invs if i.get("invoice_kind") == "Material")
        no_invoice = sorted(lot for lot in lots if material.get(lot, 0) != 1)
        numbers.append(f"supplier invoices of the {len(lots)} lots behind the product: {len(invs)} ("
                       f"{sum(material.values())} material, {len(invs) - sum(material.values())} service), "
                       f"{sum(_num(i['amount_inr']) for i in invs):,.2f} INR; not matching: {len(bad)}; lots without "
                       f"exactly one material invoice: {len(no_invoice)}")
        if bad:
            problems.append(f"invoices not matching PO / receipt / price: {_named(bad)}")
        if no_invoice:
            problems.append(f"lots without one material invoice: {_named(no_invoice)}")
    return _check("cost", label, FAIL if problems else (GAP if gap else PASS), numbers, "; ".join(problems) or gap)


# ---------- 9: order-to-sale gates ----------

def check_order_to_sale(data):
    label = "Order-to-sale gates: only released pumps allocated and shipped; configuration on the approved revision"
    missing = _missing(data["found"], "sim_serial_allocations", "sim_shipments", "sim_order_configurations",
                       "sim_serials")
    if missing:
        return _gap_missing("order_to_sale", label, missing, COMMANDS["ots"])
    serial = {s["serial_no"]: s for s in data["serials"]}
    shipments = {s["shipment_no"]: s for s in data["shipments"]}
    allocs = [a for a in data["allocations"] if a["allocation_kind"] == RELEASED_SERIAL]
    no_serial = [a for a in data["allocations"] if a["allocation_kind"] != RELEASED_SERIAL]
    not_released, late, no_ship, before_pack = [], [], [], []
    for a in allocs:
        s = serial.get(a.get("serial_no"))
        if s is None or s["status"] != RELEASED:
            not_released.append(a["allocation_id"])
            continue
        if s.get("released_at") and a.get("allocated_at") and a["allocated_at"] < s["released_at"]:
            late.append(a["allocation_id"])
        ship = shipments.get(a.get("shipment_no"))
        if ship is None:
            no_ship.append(a["allocation_id"])
        elif ship.get("shipped_at") and s.get("released_at") and ship["shipped_at"] < s["released_at"]:
            before_pack.append(a["allocation_id"])
    twice = [k for k, n in Counter(a["serial_no"] for a in allocs).items() if n > 1]
    never = [s["serial_no"] for s in data["serials"] if s["status"] != RELEASED
             and s["serial_no"] in {a["serial_no"] for a in allocs}]
    released = sum(1 for s in data["serials"] if s["status"] == RELEASED)
    in_stock = released - len({a["serial_no"] for a in allocs})
    by_parent = defaultdict(list)
    for h in data["headers"] or []:
        by_parent[h["parent_item_code"]].append(
            {"bom_id": h["bom_id"], "effective_from": _day(h["effective_from"]),
             "effective_to": _day(h.get("effective_to")), "approval_status": h.get("approval_status"),
             "status": h.get("status"), "lines": []})
    usable = {p: [h for h in rows if bom.usable(h)] for p, rows in by_parent.items()}
    gate_bad = []
    for c in data["configs"]:
        expected = material_plan.effective_bom(usable, c["product_code"], _day(c["order_date"])) if usable else None
        passed = c["gate_status"] == "Passed"
        if passed != bool(c.get("bom_revision")) or (passed and (expected is None or c["bom_revision"] != expected["bom_id"])):
            gate_bad.append(str(c["sales_order_line_id"]))
    gates = Counter(c["gate_status"] for c in data["configs"])
    numbers = [f"{len(data['configs'])} pump order lines: " + ", ".join(f"{k} {n}" for k, n in sorted(gates.items()))
               + f"; gate not on the effective approved revision: {len(gate_bad)}",
               f"{len(allocs)} pumps allocated to real invoice lines in {len({a['shipment_no'] for a in allocs})} "
               f"shipments; not released: {len(not_released)}, allocated before release: {len(late)}, twice: "
               f"{len(twice)}, shipped before release: {len(before_pack)}, without a shipment: {len(no_ship)}",
               f"released pumps still in stock: {in_stock}; units sold from stock before the simulated records (no "
               f"serial): {_fmt(sum(_num(a['qty']) for a in no_serial))}"]
    if data["returns"] is not None:
        kinds = Counter(r["kind"] for r in data["returns"])
        numbers.append(f"credit-note returns of the product: {len(data['returns'])} ("
                       + (", ".join(f"{k} {n}" for k, n in sorted(kinds.items())) or "none") + ")")
    problems = [f"{rule}: {_named(keys)}" for rule, keys in (
        ("allocated but not released", not_released + never), ("allocated before release", late),
        ("allocated twice", twice), ("shipped before release", before_pack), ("no shipment", no_ship),
        ("configuration gate off its revision", gate_bad)) if keys]
    return _check("order_to_sale", label, FAIL if problems else PASS, numbers, "; ".join(problems))


# ---------- 10: the backends' own checks (all records) ----------

def check_backends():
    from portal import order_to_sale, supply
    label = "Backend reconciliation checks (supply checks, order-to-sale gates; all records)"
    numbers, failed, unchecked = [], [], []
    for name, make, command in (("supply", supply.overview, COMMANDS["supply"]),
                                ("order to sale", order_to_sale.overview, COMMANDS["ots"])):
        try:
            reply = make()
        except Exception as exc:      # one backend down must not stop the report
            unchecked.append(f"{name}: {type(exc).__name__}")
            continue
        if not reply.get("ready"):
            unchecked.append(f"{name}: not ready ({command})")
            continue
        if name == "supply":
            checks = [(c["key"], c["ok"]) for c in reply["checks"]]
        else:
            checks = [(f"step {c['step_no']} {c['live']['label']}", c["live"]["ok"]) for c in reply["chain"]]
        ok = sum(1 for _k, v in checks if v is True)
        numbers.append(f"{name}: {ok} of {len(checks)} hold, " f"{sum(1 for _k, v in checks if v is False)} broken, "
                       f"{sum(1 for _k, v in checks if v is None)} not checkable")
        failed += [f"{name} {k}" for k, v in checks if v is False]
        unchecked += [f"{name} {k}" for k, v in checks if v is None]
    if failed:
        return _check("backend_checks", label, FAIL, numbers, f"broken: {_named(failed)}")
    if unchecked:
        return _check("backend_checks", label, GAP, numbers, f"not checked: {_named(unchecked)}")
    return _check("backend_checks", label, PASS, numbers)


# ---------- the gaps ----------

def gaps(data, product):
    """What the validation cannot prove - plain sentences with the numbers that show it."""
    out = []
    released_all = data["released_all"]
    if released_all is not None:
        try:
            from portal.models import Document
            reports = Document.objects.filter(doc_type="test_report").count()
            linked = set(Document.objects.filter(doc_type="test_report", links__target_kind="serial")
                         .values_list("links__target_key", flat=True))
        except DatabaseError:
            reports, linked = None, set()
        total, products = int(_num(released_all["n"])), int(_num(released_all["products"]))
        if reports is not None:
            own = {s["serial_no"] for s in data["serials"] or []}
            out.append(f"Test reports: the registry has {reports:,} test reports for {total:,} released pumps of "
                       f"{products} products ({len(linked & own):,} linked to pumps of {product}, "
                       f"{len(linked - own):,} to other pumps). seed_production_documents makes them only for FG00849 "
                       "by default (--test-reports all for every pump), so the document gate of the other pumps shows "
                       "them missing.")
    feedback = data["feedback"]
    if data["returns"] is not None:
        kinds = Counter(r["kind"] for r in data["returns"])
        claims = kinds.get("Warranty / quality claim", 0)
        out.append(f"No real quality claims: the {len(data['returns'])} credit-note returns of {product} are classified "
                   f"from the real reason text only ({claims} warranty / quality claims); field feedback rows: "
                   f"{feedback if feedback is not None else 'table missing'}. No defect is invented, so quality "
                   "feedback from the field cannot be validated.")
    out.append("Margins are calibrated: revenue is real, but the cost is simulated and scaled to 70 % of each pump's "
               "average real price (OTS-13), so the margin is about 30 % by construction - never a business number.")
    if data["plans_all"] is not None:
        unverified, plans = int(_num(data["plans_all"]["unverified"])), int(_num(data["plans_all"]["n"]))
        out.append(f"Inspection limits: {unverified} of {plans} inspection plans are labelled project "
                   "assumptions (not from a drawing, specification or standard); the measured values are simulated.")
    if data["assumptions"] is not None:
        out.append("Assumptions register (sim_assumptions): " + ", ".join(
            f"{k} {n}" for k, n in sorted(data["assumptions"].items())) + " - nobody has confirmed them yet.")
    else:
        out.append(f"Assumptions register not made yet ({COMMANDS['assumptions']}).")
    out.append("Real data in the thread: the finished-goods receipt lines (SI: quantity and date of each "
               "finished-product order), sales order lines, invoice and credit-note lines. Everything else (BOMs, "
               "routes, lots, issues, operations, inspections, serials, purchasing, shipments) is SIMULATED, so a "
               "PASS here proves the records agree with each other - not that the plant works this way.")
    out.append("No material returns to stores and no work in progress: every simulated order is anchored on a "
               "receipt that has happened, so open-order and return flows are not exercised.")
    out.append("Documents are one-page synthetic placeholders: their presence is checked, not their content.")
    return out


# ---------- the command ----------

def validate(product=PRODUCT, order_no=""):
    """{"product", "description", "order", "checks": [...], "gaps": [...]} - read-only."""
    data = read(product)
    if data["orders"] is not None and not data["orders"]:
        raise Stop(f"{product} has no finished-product order in the production records.")
    finished = [o for o in data["orders"] or [] if o["order_level"] == FINISHED]
    example = order_no or (finished[0]["order_no"] if finished else "")
    if order_no and order_no not in {o["order_no"] for o in finished}:
        raise Stop(f"{order_no} is not a finished-product order of {product}.")
    checks, _reply = check_bom(data, product, example)
    if data["orders"] is None:
        checks += [_gap_missing(k, label, ["sim_production_orders"], COMMANDS["production"]) for k, label in (
            ("effectivity", "Revision effectivity"), ("stock", "Stock reconciliation per order"),
            ("vendor_held", "Vendor-held material"), ("as_built", "As-built trace"),
            ("inspection_release", "Inspection release"), ("cost", "Cost rollup"),
            ("order_to_sale", "Order-to-sale gates"))]
    else:
        checks += [check_effectivity(data), check_stock(data, example), check_vendor_held(data),
                   check_as_built(data), check_release(data), check_cost(data), check_order_to_sale(data)]
    checks.append(check_backends())
    return {"product": product, "description": data["description"], "order": data["order"].get(example),
            "checks": checks, "gaps": gaps(data, product)}


class Command(BaseCommand):
    help = ("End-to-end validation of the SYNTHETIC production digital thread for one product (read-only on ss_gold): "
            "PASS / FAIL / GAP per check and the gaps. Exit code 1 when a check fails.")

    def add_arguments(self, parser):
        parser.add_argument("--product", default=PRODUCT, help=f"finished product code (default {PRODUCT})")
        parser.add_argument("--order", default="", help="a finished-product order of the product for the example "
                                                        "numbers (default: its first)")

    def handle(self, *args, **options):
        product = production._code(options["product"], production.ITEM_CODE, production.BAD_PRODUCT)
        order_no = production._code(options["order"], production.ORDER_NO, production.BAD_ORDER)
        bom.clear_cache()
        production.clear_cache()
        try:
            report = validate(product, order_no)
        except Stop as exc:
            raise CommandError(str(exc), returncode=1) from None
        except (production.Unavailable, bom.Unavailable) as exc:
            raise CommandError(f"ss_gold cannot be read: {exc}", returncode=1) from None
        write = self.stdout.write
        o = report["order"]
        write("Production digital thread - end-to-end validation (Phase 9), read-only on ss_gold")
        write("SYNTHETIC demonstration data of SS Manufacturing: the checks show the simulated records agree.")
        write(f"Product: {product} {report['description']}".rstrip())
        if o:
            write(f"Example order: {o['order_no']} (planned {_fmt(o['planned_qty'])}, good {_fmt(o['good_qty'])}, "
                  f"order date {_day(o['order_date'])}, BOM {o['bom_id']})")
        write("")
        for n, c in enumerate(report["checks"], start=1):
            write(f"[{c['status']}] {n}. {c['label']}")
            for line in c["numbers"]:
                write(f"       {line}")
            if c["detail"]:
                write(f"       -> {c['detail']}")
        count = Counter(c["status"] for c in report["checks"])
        write("")
        write(f"Summary: {count[PASS]} PASS, {count[FAIL]} FAIL, {count[GAP]} GAP")
        write("")
        write("Gaps (what this validation cannot prove):")
        for line in report["gaps"]:
            write(f" - {line}")
        if count[FAIL]:
            raise CommandError(f"{count[FAIL]} check(s) failed.", returncode=1)
