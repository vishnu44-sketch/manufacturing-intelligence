"""The drill actions of the Product Lifecycle page v2 (19-Dec, lifecycle_v2.py) - read-only, fixed SQL.

Levels: all -> product -> order (a real customer order line) -> production_order -> serial / lot.
  down     the next level's records of the stage, ranked (all: the stage's products; product: its sales order
           lines; order: the finished-product orders that built the serials allocated to its invoices; production
           order: its serials, or the lots issued to its order tree for procurement / planning / costing; serial:
           its as-built lots). Where a join is not supported, "missing" says why.
  up       the level above, with the same stage and date range.
  across   the same scope at the stages this stage leads to (lifecycle_v2.ACROSS), each with its impact line.
  through  links to the pages that exist (owner decision 2): Knowledge graph at the record, Cost Estimator, Machine
           Health, ML Dashboard and the Assistant (box filled, not asked). Never a removed page (19-Dec: nor the
           removed Analytics & ML Insights page).
Every target carries the URL parameters (product / line / order_no / serial / lot / stage / from / to), so the
frontend keeps the context in the address.
"""
import logging

from . import lifecycle_v2 as v2
from . import lifecycle_v2_sql as q
from .lifecycle import NotFound
from .lifecycle_v2 import inr_short
from .stage_analysis import plain

log = logging.getLogger(__name__)

LOT_STAGES = ("procurement", "planning", "costing")
OPEN_LINE = "Open - in progress"


def _target(label, sub, level, params, kpi=None, record_id=None):
    return {"label": label, "sub": sub, "level": level, "params": params, "kpi": kpi, "record_id": record_id}


def _base(sc, **extra):
    """URL parameters of the scope's date range + extra."""
    out = {k: sc[k].isoformat() for k in ("from", "to") if sc.get(k)}
    out.update({k: str(v) for k, v in extra.items() if v not in (None, "")})
    return out


def _product_params(sc):
    if sc["level"] == "order":
        return {"line": str(sc["line"]["line_id"])}
    if sc["level"] == "product":
        return {"product": sc["product"]["code"]}
    return {}


# ---------------------------------------------------------------------------------------------- down

def _down_all(key, sc, limit):
    spec = q.BY_PRODUCT.get(key)
    found = q.tables()
    if not spec or not all(t in found for t in spec[0]):
        return [], 0, "No product split for this stage's records."
    tables, sql, column = spec[:3]
    dates, dparams = q.date_sql(column, sc)
    head = [q.agent.today()] if len(spec) > 3 and spec[3] == "today" else []
    rows = q.cached(("by_product", key, str(sc.get("from")), str(sc.get("to")), limit),
                    lambda: q.rows(sql.format(dates=dates), head + dparams + [limit]))
    names = {}
    codes = [r["code"] for r in rows if r.get("code")]
    if codes:
        names = {r["code"]: plain(r.get("name") or "") for r in q.rows(
            q.PRODUCT_NAMES_SQL.format(marks=", ".join(["%s"] * len(codes))), codes)}
    items = []
    for r in rows:
        code = r.get("code")
        if not code:
            continue
        items.append(_target(code, names.get(code) or None, "product", _base(sc, product=code, stage=key),
                             _row_kpi(key, r), f"product:{code}"))
    return items, len(items), None


def _row_kpi(key, r):
    k = v2.kpi
    if key == "rfq":
        return k("win_rate", "Win rate", v2._pct(v2._n(r.get("won")), v2._n(r.get("decided"))), "pct", "simulated",
                 f"{v2._count(v2._n(r.get('n')))} RFQ lines")
    if key == "costing":
        return k("quoted_margin", "Quoted margin", v2._num(r.get("margin")), "pct", "estimated",
                 f"{v2._count(v2._n(r.get('n')))} quotes")
    if key == "order":
        return k("ordered_value", "Ordered value", v2._num(r.get("value")), "inr", "real",
                 f"{v2._count(v2._n(r.get('open_n')))} open lines")
    if key == "invoice":
        return k("net_sales", "Net sales", v2._num(r.get("value")), "inr", "real")
    if key == "planning":
        return k("late_orders", "Finished late", v2._num(r.get("late")), "count", "simulated",
                 f"of {v2._count(v2._n(r.get('n')))} finished-product orders")
    if key == "production":
        return k("scrap", "Scrapped units", v2._num(r.get("scrap")), "qty", "simulated",
                 f"of {v2._count(v2._n(r.get('started')))} started")
    if key == "procurement":
        return k("material_cost", "Material cost of its orders", v2._num(r.get("value")), "inr", "simulated")
    if key == "shipment":
        return k("allocated", "Allocated units", v2._num(r.get("units")), "qty", "simulated",
                 f"{v2.fmt(v2._n(r.get('stock_units')), 'qty')} from older stock")
    if key == "delivery":
        return k("late", "Late deliveries (simulated)", v2._num(r.get("late")), "count", "simulated",
                 f"of {v2._count(v2._n(r.get('n')))} shipments")
    if key == "support":
        return k("open", "Open tickets", v2._num(r.get("open_n")), "count", "simulated",
                 f"of {v2._count(v2._n(r.get('n')))}")
    if key == "warranty":
        return k("accepted", "Accepted claims", v2._num(r.get("accepted")), "count", "simulated",
                 f"of {v2._count(v2._n(r.get('n')))}")
    return None


def _down_product(key, sc, limit):
    if "fact_sales_order_lines" not in q.tables():
        return [], 0, "The sales order lines are not in the warehouse."
    dates, dparams = q.date_sql("s.order_date", sc)
    rows = q.rows(q.LINES_SQL.format(dates=dates), [sc["keys"]["pid"]] + dparams + [limit])
    items = []
    for r in rows:
        lid = int(v2._n(r["sales_order_line_id"]))
        status = OPEN_LINE if r.get("status") == "Open" else r.get("status")     # 22-Dec: an open line is marked
        sub = " · ".join(x for x in (v2._iso(r.get("order_date")), r.get("customer_code"), status) if x)
        items.append(_target(f"SO {int(v2._n(r['so_number']))} line {lid}", sub, "order",
                             _base(sc, line=lid, stage=key),
                             v2.kpi("ordered", "Ordered", v2._num(r.get("quantity")), "qty", "real",
                                    inr_short(r.get("total_amount"))), f"so_line:{lid}"))
    return items, len(items), None if items else f"No sales order line of {sc['product']['code']} in this range."


def _down_order(key, sc, limit):
    found = q.tables()
    if not all(t in found for t in ("sim_serial_allocations", "sim_serials", "sim_production_orders")):
        return [], 0, "The serial allocations / production orders are not in the warehouse."
    k = sc["keys"]
    rows = q.rows(q.LINE_ORDERS_SQL, [k["code"], k["so"], k["so_date"], limit])
    items = [_target(r["order_no"], f"{r.get('order_level')} · {r.get('status')} · {int(v2._n(r.get('serials')))} "
                                    "serials", "production_order",
                     _base(sc, line=sc["line"]["line_id"], order_no=r["order_no"], stage=key),
                     v2.kpi("good", "Good units", v2._num(r.get("good_qty")), "qty", "simulated",
                            f"of {v2.fmt(v2._n(r.get('planned_qty')), 'qty')} planned"), f"order:{r['order_no']}")
             for r in rows]
    if items:
        return items, len(items), None
    stock = (q.rows(q.LINE_STOCK_SQL, [k["code"], k["so"], k["so_date"]]) or [{}])[0].get("units")
    if stock:
        return [], 0, (f"{v2.fmt(v2._n(stock), 'qty')} units of this order came from stock made before the production "
                       "records start: they have no serial and no production order.")
    return [], 0, "No pump with a serial was allocated to this order line (not invoiced yet, or sold from older stock)."


def _order_row(order_no):
    rows = q.rows(q.ORDER_SQL, [order_no])
    if not rows:
        raise NotFound(v2.NO_ORDER_NO.format(value=order_no))
    return rows[0]


def _down_production_order(key, sc, limit):
    o = _order_row(sc["order_no"])
    top = o.get("top_order_no") or o["order_no"]
    keep = _base(sc, **_product_params(sc), order_no=sc["order_no"], stage=key)
    if key in LOT_STAGES:
        rows = q.rows(q.ORDER_LOTS_SQL, [top, limit])
        items = [_target(r["lot_no"], f"{r['item_code']} · {r.get('lot_kind') or ''}".strip(" ·"), "lot",
                         {**keep, "lot": r["lot_no"]},
                         v2.kpi("issued", "Issued", v2._num(r.get("qty")), "qty", "simulated", r.get("uom")),
                         f"lot:{r['lot_no']}") for r in rows]
        return items, len(items), None if items else "No material issue recorded for this order tree."
    rows = q.rows(q.ORDER_SERIALS_SQL, [o["order_no"], limit])
    items = [_target(r["serial_no"], f"{r.get('status')} · final inspection {r.get('final_inspection_result')}",
                     "serial", {**keep, "serial": r["serial_no"]}, None, f"serial:{r['serial_no']}") for r in rows]
    return items, len(items), None if items else "This production order made no finished serial (a part order)."


def _serial_row(serial):
    rows = q.rows(q.SERIAL_SQL, [serial])
    if not rows:
        raise NotFound(v2.NO_SERIAL.format(value=serial))
    return rows[0]


def _down_serial(key, sc, limit):
    _serial_row(sc["serial"])
    if "sim_as_built_lines" not in q.tables():
        return [], 0, "The as-built records are not in the warehouse."
    rows = q.rows(q.SERIAL_LOTS_SQL, [sc["serial"], limit])
    keep = _base(sc, **_product_params(sc), order_no=sc.get("order_no"), serial=sc["serial"], stage=key)
    items = [_target(r["lot_no"], r.get("item_code"), "lot", {**keep, "lot": r["lot_no"]},
                     v2.kpi("qty", "Built in", v2._num(r.get("qty")), "qty", "simulated"), f"lot:{r['lot_no']}")
             for r in rows]
    return items, len(items), None if items else "No traced lot on this serial's as-built record."


def _down(key, sc, limit):
    level = v2._drill_level(sc)
    title = {"all": "Products", "product": "Customer order lines", "order": "Production orders",
             "production_order": "Material lots" if key in LOT_STAGES else "Finished serials",
             "serial": "Material lots (as built)", "lot": "Lowest level"}[level]
    to = {"all": "product", "product": "order", "order": "production_order",
          "production_order": "lot" if key in LOT_STAGES else "serial", "serial": "lot", "lot": None}[level]
    if level == "lot":
        _lot_row(sc["lot"])
        return {"level": None, "title": title, "items": [], "total": 0, "missing": "A material lot is the lowest level."}
    make = {"all": _down_all, "product": _down_product, "order": _down_order,
            "production_order": _down_production_order, "serial": _down_serial}[level]
    items, total, why = make(key, sc, limit)
    return {"level": to, "title": title, "items": items[:limit], "total": total, "missing": why}


# ---------------------------------------------------------------------------------------------- up

def _lot_row(lot):
    rows = q.rows(q.LOT_SQL, [lot])
    if not rows:
        raise NotFound(v2.NO_LOT.format(value=lot))
    return rows[0]


def _up(key, sc):
    level = v2._drill_level(sc)
    if level == "all":
        return None
    if level == "product":
        return _target("All products", None, "all", _base(sc, stage=key))
    if level == "order":
        code = sc["product"]["code"]
        return _target(code, sc["product"]["description"] or None, "product", _base(sc, product=code, stage=key),
                       record_id=f"product:{code}")
    if level == "production_order":
        if sc["level"] == "order":
            ln = sc["line"]
            return _target(f"SO {ln['so_number']} line {ln['line_id']}", ln.get("customer_code"), "order",
                           _base(sc, line=ln["line_id"], stage=key), record_id=f"so_line:{ln['line_id']}")
        o = _order_row(sc["order_no"])
        top = _order_row(o["top_order_no"]) if o.get("top_order_no") and o["top_order_no"] != o["order_no"] else o
        return _target(top["item_code"], None, "product", _base(sc, product=top["item_code"], stage=key),
                       record_id=f"product:{top['item_code']}")
    if level == "serial":
        s = _serial_row(sc["serial"])
        return _target(s["order_no"], "the production order that built it", "production_order",
                       _base(sc, **_product_params(sc), order_no=s["order_no"], stage=key),
                       record_id=f"order:{s['order_no']}")
    _lot_row(sc["lot"])
    rows = q.rows(q.LOT_ORDERS_SQL, [sc["lot"], 1])
    if not rows:
        return None
    r = rows[0]
    order = r.get("top_order_no") or r["order_no"]
    return _target(order, f"used {v2.fmt(v2._n(r.get('qty')), 'qty')} of this lot ({r.get('item_code')})",
                   "production_order", _base(sc, **_product_params(sc), order_no=order, stage=key),
                   record_id=f"order:{order}")


# ---------------------------------------------------------------------------------------------- across

def _across(key, sc, built):
    parts = built["parts"]
    out = []
    for other in v2.ACROSS[key]:
        part = parts[other]
        head = part["kpis"][0]
        text, basis = f"{head['label']}: {head['text']}", head["basis"]
        if key == "procurement" and other == "planning":
            ready = next((k for k in part["kpis"] if k["key"] == "material_ready"), None)
            if ready:
                text, basis = f"Planning impact - material ready: {ready['text']}", ready["basis"]
        elif key == "procurement" and other == "production":
            short = (parts["procurement"]["ids"] or {}).get("short") or []
            if short and "sim_order_requirements" in q.tables():
                n = (q.rows(q.SHORT_ITEMS_ORDERS_SQL, [short[0]]) or [{}])[0].get("orders")
                text, basis = (f"Production effect - {v2._count(v2._n(n))} production orders use {short[0]} "
                               "(the first short component)", "simulated")
        elif key in ("procurement", "planning") and other == "delivery":
            late = next((k for k in parts["order"]["kpis"] if k["key"] == "remaining"), None)
            if late and late["value"] is not None:
                text, basis = f"Delivery exposure - {late['text']} units still to invoice ({late['sub']})", "real"
        if part["alert"]:
            text += f" - {part['alert']['text']}"
        out.append({"stage": other, "title": v2.TITLES[other], "text": text, "basis": basis,
                    "params": v2._params(sc, stage=other)})
    return out


# ---------------------------------------------------------------------------------------------- through

def _link(label, page, record_id=None, **params):
    return {"label": label, "href": v2.href(page, **params), "page": page, "record_id": record_id}


def _through(key, sc, built):
    part = built["parts"][key]
    ids = part.get("ids") or {}
    code = (sc["product"] or {}).get("code")
    links = []
    graph = None
    if key == "rfq" and ids.get("rfq"):
        graph = ("rfq", ids["rfq"][0])
    elif key == "procurement" and (ids.get("short") or ids.get("item")):
        graph = ("item", (ids.get("short") or ids.get("item"))[0])
    elif key in ("planning", "production") and (sc.get("order_no") or ids.get("order")):
        graph = ("plan", sc.get("order_no") or ids["order"][0])
    elif key in ("shipment", "delivery") and ids.get("shipment"):
        graph = ("shipment", ids["shipment"][0])
    elif key == "support" and ids.get("ticket"):
        graph = ("ticket", ids["ticket"][0])
    elif key == "warranty" and ids.get("claim"):
        graph = ("claim", ids["claim"][0])
    if graph:
        links.append(_link(f"Knowledge graph at {graph[0]} {graph[1]}", "graph", f"{graph[0]}:{graph[1]}",
                           step=f"{graph[0]}:{graph[1]}"))
    if code:
        links.append(_link(f"Knowledge graph at product {code}", "graph", f"product:{code}", step=f"product:{code}"))
    if key in ("costing", "rfq"):
        links.append(_link("Cost Estimator (STEP-based estimate)", "cost"))
    if key == "production":
        links.append(_link("Machine Maintenance", "maintenance", product=code))
    # 19-Dec: the Analytics & ML Insights link is gone (page removed); its sales forecast lives on the ML Dashboard
    if key in ("rfq", "order", "procurement", "planning", "invoice"):
        links.append(_link("ML Dashboard", "ml_dashboard"))
    head = part["kpis"][0]
    question = (f"{v2.TITLES[key]} of {sc['words']}: {head['label']} is {head['text']} "
                f"({v2.BASIS_LABELS[head['basis']]}). What explains it and what should we check next?")
    links.append(_link("Ask the Assistant", "assistant", q=question))
    if key == "warranty":
        links.append(_link("Ask about the warranty policy", "assistant",
                           q="What does our warranty policy say about the warranty period and claims?"))
    return links


# ---------------------------------------------------------------------------------------------- the block

def drill_block(key, sc, built, only=None, limit=v2.DOWN_ITEMS):
    """{"up", "down", "across", "through"} of a stage in a scope; only = one direction (the others empty)."""
    limit = max(1, min(int(limit), v2.MAX_LIMIT))
    reply = {"up": None, "down": None, "across": [], "through": []}
    if only in (None, "up"):
        reply["up"] = _up(key, sc)
    if only in (None, "down"):
        reply["down"] = _down(key, sc, limit)
    if only in (None, "across"):
        reply["across"] = _across(key, sc, built)
    if only in (None, "through"):
        reply["through"] = _through(key, sc, built)
    return reply
