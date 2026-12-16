"""material_plan.py - the material-requirements calculation of the SYNTHETIC bill-of-materials demo (10-Dec).

Pure Python on plain dicts and lists (no MySQL, no pandas), so the generator (ml/bom_demo.py), the website
(portal/materials.py reads the tables and calls run()) and the tests use exactly the same sums.

    product demand forecast (units per CALENDAR month)
    -> minus finished-goods stock and scheduled receipts            = planned production
    -> through the multi-level manufacturing BOM (revision by date, units checked, scrap)   = gross requirement
    -> minus usable stock (on hand - reserved) and incoming supply, month by month          = net requirement
    -> one suggested order per month (lot-size rule) with its need-by and order-by date.

The rules (docs_design/bom_demo_data_model.md has them with a worked example):

1. Months. Every month must be a whole CALENDAR month (1st to the last day), in time order, no month twice.
   check_months() refuses anything else (MonthMismatch) - so sales months (21st to 20th) can never be mixed in.
2. Demand and scenario. Demand = the units of the demand forecast per finished product and month. The scenario
   picks the column: expected = forecast_units, low = low_units, high = high_units. 'low' / 'high' put EVERY
   product at the lower / upper bound of its own forecast range at the same time. That is a planning case. It is
   NOT an 80 % range of a component's requirement: the products' forecast errors do not all fall the same way, so
   the sum of the products' bounds is not a calibrated interval for a component (SCENARIO_NOTE says so in the
   reply and on the page). The scenario changes only the demand - the BOM is the same in all three.
3. Planned production (finished products first, net_production()):
       available          = finished stock left from the month before + scheduled receipts of the month
       planned production = max(0, demand - available)          stock left = max(0, available - demand)
   The whole finished stock on hand is set against the demand: the open customer orders ('reserved') are deliveries
   the forecast already counts, so they are shown but not taken off a second time. A finished product whose stock
   is unknown is planned for its whole demand and flagged (never a silent zero).
4. Explosion. For each month the APPROVED manufacturing BOM revision effective on the month's FIRST day is used, at
   every level (a revision whose approval_status is 'Proposed' is never used; no approval_status = approved).
   A line needs   quantity per parent x (1 + scrap % / 100) x unit factor   per parent built.
   Unit factor (unit_factor()): 1 when the line's unit is the item's unit, else the conversion (UNIT_CONVERSIONS or
   the conversions given). A line whose unit does not match and has no conversion is an ERROR: its quantity is not
   added and the component gets no recommendation - never a guess.
   Items are worked level by level (parents first); a loop in the BOM is refused (BomCycle).
5. Made items (subassembly, machined component): stock of the made item is used first, then it is built lot for
   lot in the same month: quantity built = what its stock does not cover; only that goes down to its components.
6. Bought items, month by month (net(), without any new order):
       usable stock = stock on hand - reserved (never under 0)
       available    = stock left from the month before + supply arriving in the month
       shortage     = max(0, requirement - available)           stock left = max(0, available - requirement)
   Supply: an open order counts in the month of its due date; due before the first month it counts in the first
   month; due after the last month it is not used.
7. Suggested orders - ONE PER MONTH that needs one (schedule_orders()), not one for the whole horizon:
       net requirement = max(0, requirement + safety stock - stock left after the earlier orders - supply)
       order quantity  = lot_size(net requirement): rounded UP to the order multiple, never under the minimum
       need-by date    = first day of the month - the make time of the item's parents (see 8), never before the
                         stock date
       order-by date   = need-by date - the supplier's lead time (days)
   What an order rounds up stays in stock for the later months. suggested_order_qty = the sum of the orders;
   order_by_date / need_by_date = those of the FIRST order.
8. Lead times between BOM levels: modelled on the DATES, not on the month a requirement falls in. A component is
   needed in the month its parent is built; its need-by date is moved earlier by the make lead times of the made
   items above it (the longest path). The months are too coarse for a 3 or 7 day shift to move a requirement into
   another month.
9. Status: 'Input missing' = a required input is not there (see BLOCK_TEXT) - NO order is suggested and no
   shortage is claimed; 'Shortage' = a month's requirement is not covered by usable stock and incoming supply;
   'Order now' = covered, but the stock falls under the safety stock; 'OK' = nothing to order. A made item is
   'OK' (it shows the quantity to make) unless an input is missing.
10. Trace. Every requirement is pegged to the finished product and BOM path it comes from (when a made item's
    stock covers part of a month, the saving is shared between the products in proportion to what they asked
    for). trace() gives per product and path: demand -> planned production -> BOM quantity per unit (with the
    revision of every level) -> requirement; the rows add up to the item's requirement exactly.
11. Substitutes are shown with the stock they could spare; the plan does NOT use them by itself (choosing an
    alternative is a decision for a person).
"""
import calendar
import math
from datetime import timedelta

SCENARIOS = {"expected": "forecast_units", "low": "low_units", "high": "high_units"}
# what a scenario is called and what it means (the reply and the page use these texts)
SCENARIO_LABELS = {"expected": "Expected demand", "low": "Lower demand", "high": "Higher demand"}
SCENARIO_MEANING = {
    "expected": "Every product at its forecast.",
    "low": "Every product at the lower bound of its own 80 % forecast range, all at the same time.",
    "high": "Every product at the upper bound of its own 80 % forecast range, all at the same time."}
SCENARIO_NOTE = ("Lower demand and Higher demand are planning cases: all products at their lower / upper bound at the "
                 "same time. They are not an 80 % range of a component's requirement - products do not all miss "
                 "their forecast in the same direction, so the sum of the products' bounds is not a calibrated range "
                 "for a component.")
MAKE, BUY = "Make", "Buy"
# approval of a BOM revision (15-Dec): only an approved revision is ever used; a proposed one is shown, never used
APPROVED, PROPOSED = "Approved", "Proposed"
SHORTAGE, ORDER_NOW, OK, BLOCKED = "Shortage", "Order now", "OK", "Input missing"
STATUS_RANK = {BLOCKED: 0, SHORTAGE: 1, ORDER_NOW: 2, OK: 3}
EPS = 1e-9

# why an item gets no recommendation (code -> the sentence shown)
BLOCK_TEXT = {
    "missing_item": "This component is in a bill of materials but not in the item master, so its unit, supplier "
                    "and lead time are unknown.",
    "unit_mismatch": "A BOM line uses a unit that is not this item's unit and there is no conversion, so the "
                     "requirement cannot be worked out.",
    "missing_bom": "This made item has no bill of materials effective in a month it must be built, so its "
                   "components are unknown.",
    "missing_planning": "No planning data (supplier lead time, safety stock, lot size) for this item.",
    "missing_stock": "No stock figure for this item in the stock report.",
    "stale_stock": "The stock report is too old for this forecast.",
    "incomplete_parent": "An item above this one in the bill of materials has a missing input, so this requirement "
                         "is incomplete."}

# standard conversions: (from unit, to unit) -> how many 'to' units one 'from' unit is. A line unit that is not the
# item's unit needs one of these (or one given to run(), which may also be keyed (item code, from, to)).
UNIT_CONVERSIONS = {("G", "KG"): 0.001, ("KG", "G"): 1000.0, ("ML", "L"): 0.001, ("L", "ML"): 1000.0,
                    ("MM", "M"): 0.001, ("CM", "M"): 0.01, ("M", "MM"): 1000.0, ("M", "CM"): 100.0}


class BomCycle(Exception):
    """The BOM has a loop (an item that contains itself)."""


class MonthMismatch(Exception):
    """A month that is not a whole calendar month (e.g. a sales month, 21st to 20th), or months out of order."""


class UnitMismatch(Exception):
    """A BOM line's unit is not the item's unit and there is no conversion."""


# ---------- the small rules ----------

def is_calendar_month(start, end):
    """True when start is the 1st and end the last day of the same month."""
    return (start is not None and end is not None and start.day == 1 and start.year == end.year
            and start.month == end.month and end.day == calendar.monthrange(end.year, end.month)[1])


def check_months(months):
    """Raises MonthMismatch unless every month is a whole calendar month and they follow each other in time."""
    last = None
    for month in months:
        start, end = month.get("period_start"), month.get("period_end")
        if not is_calendar_month(start, end):
            raise MonthMismatch(f"{month.get('month')}: {start} to {end} is not a calendar month (1st to the last "
                                "day). The material plan uses calendar months only - sales months (21st to 20th) "
                                "cannot be mixed in.")
        if last is not None and start <= last:
            raise MonthMismatch(f"{month.get('month')}: the months are not in time order or one is there twice.")
        last = end


def gross_qty(qty, scrap_pct):
    """Quantity per parent including scrap: qty x (1 + scrap % / 100)."""
    return float(qty) * (1 + float(scrap_pct or 0) / 100)


def unit_factor(line_uom, item_uom, conversions=None, item=None):
    """How many of the item's units one unit of the BOM line is: 1 for the same unit, else the conversion.
    A line that names no unit (None) is in the item's unit. No conversion -> UnitMismatch (never a guess)."""
    if line_uom is None:
        return 1.0
    a, b = str(line_uom).strip().upper(), str(item_uom or "").strip().upper()
    if a and a == b:
        return 1.0
    for table in (conversions or {}, UNIT_CONVERSIONS):
        for key in ((item, a, b), (a, b)):
            if key in table:
                return float(table[key])
    raise UnitMismatch(f"{item or 'item'}: the BOM line is in '{a or '?'}', the item in '{b or '?'}', and there "
                       "is no conversion")


def is_approved(revision):
    """True when a BOM revision may be used: its approval_status is 'Approved'. A revision without the key (older
    data, small test BOMs) or with None counts as approved (15-Dec)."""
    return (revision.get("approval_status") or APPROVED) == APPROVED


def effective_bom(boms, parent, day):
    """The APPROVED BOM revision of parent effective on day (effective_from <= day <= effective_to, effective_to
    None = open); the newest effective_from when several fit; None when there is none. A revision that is not
    approved (approval_status 'Proposed') is never used, whatever its dates (15-Dec). boms: {parent: [revision, ...]},
    a revision = {"revision", "effective_from", "effective_to", "approval_status" (optional, missing = 'Approved'),
                  "lines": [{"component", "qty", "scrap_pct", "uom" (optional)}]}."""
    fit = [b for b in boms.get(parent, ())
           if is_approved(b) and b["effective_from"] <= day
           and (b.get("effective_to") is None or day <= b["effective_to"])]
    return max(fit, key=lambda b: b["effective_from"]) if fit else None


def levels(boms):
    """{item: low-level code}: 0 for an item that is no component, else 1 + the deepest parent - over every
    revision. Raises BomCycle when an item contains itself."""
    children = {}
    for parent, revisions in boms.items():
        for revision in revisions:
            children.setdefault(parent, set()).update(line["component"] for line in revision["lines"])
    level = {}

    def visit(item, depth, trail):
        if item in trail:
            raise BomCycle("The BOM has a loop: " + " -> ".join([*trail, item]))
        if level.get(item, -1) >= depth:      # already seen at this depth or deeper (its components too)
            return
        level[item] = depth
        for child in sorted(children.get(item, ())):
            visit(child, depth + 1, [*trail, item])

    components = set().union(*children.values()) if children else set()
    for top in sorted(set(children) - components):
        visit(top, 0, [])
    for item in sorted(children):          # only reached when every parent is also a component: a loop
        if item not in level:
            visit(item, 0, [])
    return level


def net(requirement, on_hand, receipts):
    """Net one item month by month WITHOUT any new order (rule 6). Returns (stock left per month, shortage per
    month)."""
    stock, left, short = max(0.0, float(on_hand or 0)), [], []
    for need, receipt in zip(requirement, receipts):
        available = stock + receipt
        short.append(max(0.0, need - available))
        stock = max(0.0, available - need)
        left.append(stock)
    return left, short


def net_production(demand, on_hand, receipts):
    """Planned production of a finished product (rule 3). Returns (production, stock used, stock left) per month;
    stock used includes the scheduled receipts used. demand = stock used + production in every month."""
    stock, production, used, left = max(0.0, float(on_hand or 0)), [], [], []
    for need, receipt in zip(demand, receipts):
        need = max(0.0, float(need or 0))
        available = stock + receipt
        take = min(available, need)
        used.append(take)
        production.append(need - take)
        stock = available - take
        left.append(stock)
    return production, used, left


def lot_size(need, min_order_qty=0, order_multiple=1):
    """The lot-size rule: 0 when nothing is needed, else the need rounded UP to the order multiple and never under
    the minimum order quantity."""
    if need <= EPS:
        return 0.0
    multiple = float(order_multiple or 0) or 1.0
    lots = math.ceil(round(need / multiple, 6))
    return float(max(lots * multiple, math.ceil(round(float(min_order_qty or 0) / multiple, 6)) * multiple))


def receipts_by_month(supply, months):
    """Open supply [(due date, qty), ...] per month: a supply counts in the first month whose last day is not
    before its due date; one due after the last month is not used. Returns (list per month, qty not used)."""
    out, later = [0.0] * len(months), 0.0
    for due, qty in supply:
        for m, month in enumerate(months):
            if due is None or due <= month["period_end"]:
                out[m] += float(qty)
                break
        else:
            later += float(qty)
    return out, later


def schedule_orders(requirement, on_hand, receipts, months, as_of=None, safety_stock=0, lead_time_days=0,
                    min_order_qty=0, order_multiple=1, offset_days=0):
    """The suggested orders of a bought item, one per month that needs one (rule 7). Returns
    {"net_requirement": [per month], "planned_orders": [per month], "stock_after_orders": [per month],
     "orders": [{"month" (index), "qty", "need_by_date", "order_by_date"}, ...]}."""
    stock, safety = max(0.0, float(on_hand or 0)), float(safety_stock or 0)
    out = {"net_requirement": [], "planned_orders": [], "stock_after_orders": [], "orders": []}
    for m, (need, receipt) in enumerate(zip(requirement, receipts)):
        available = stock + receipt
        missing = max(0.0, need + safety - available)
        quantity = lot_size(missing, min_order_qty, order_multiple)
        stock = available + quantity - need
        out["net_requirement"].append(missing)
        out["planned_orders"].append(quantity)
        out["stock_after_orders"].append(stock)
        if quantity > 0:
            need_by = months[m]["period_start"] - timedelta(days=int(offset_days or 0))
            if as_of and need_by < as_of:
                need_by = as_of
            out["orders"].append({"month": m, "qty": quantity, "need_by_date": need_by,
                                  "order_by_date": need_by - timedelta(days=int(lead_time_days or 0))})
    return out


def suggest(left, short, orders):
    """The summary of a bought item: {"shortage_qty", "suggested_order_qty", "need_by_date", "order_by_date",
    "status"} from its netted months (net()) and its orders (schedule_orders()["orders"])."""
    shortage = sum(short)
    quantity = sum(order["qty"] for order in orders)
    first = orders[0] if orders else None
    return {"shortage_qty": shortage, "suggested_order_qty": quantity,
            "need_by_date": first["need_by_date"] if first else None,
            "order_by_date": first["order_by_date"] if first else None,
            "status": SHORTAGE if shortage > EPS else ORDER_NOW if quantity > 0 else OK}


# ---------- the whole calculation ----------

def run(months, demand, boms, items, planning=None, on_hand=None, incoming=None, as_of=None, *, reserved=None,
        finished=None, conversions=None, stock_known=None, stale_stock=False, substitutes=None):
    """The whole calculation (the module text has the rules). Returns
    {"products": {product: {"demand", "on_hand" (None = unknown), "reserved", "receipts", "receipts_later",
                            "stock_used", "stock_left", "production", "revisions" (per month, None = no BOM),
                            "issues": [code, ...]}},
     "items":    {item: result} for every COMPONENT reached from the products' planned production,
     "pegs":     {item: {(product, path): [requirement per month]}}}
    result = {"requirement", "receipts", "projected_stock", "shortage" (all per month, before any new order),
              "built" (made items), "net_requirement", "planned_orders", "stock_after_orders" (per month),
              "orders": [{"month", "qty", "need_by_date", "order_by_date"}], "incoming" (total open supply),
              "on_hand", "reserved", "usable", "offset_days", "blocked": [code, ...], "block_notes": [text, ...],
              "substitutes": [{"item_code", "ratio", "spare_qty", "can_cover_qty"}], + the keys of suggest()}.

    months      [{"month", "period_start", "period_end"}, ...] - whole calendar months in time order (checked)
    demand      {finished product code: [units per month]}
    boms        {parent code: [revision, ...]} (see effective_bom) - the MANUFACTURING BOMs
    items       {item code: {"make_or_buy": 'Make' | 'Buy', "uom", ...}} - the item master
    planning    {item code: {"lead_time_days", "safety_stock", "min_order_qty", "order_multiple"}}; when given, a
                bought item without a row (or without a lead time) gets no recommendation
    on_hand     {item code: quantity};  reserved {item code: quantity} (taken off the stock)
    incoming    {item code: [(due date, qty), ...]}
    finished    {product: {"on_hand" (None = unknown), "reserved", "receipts": [(due date, qty), ...]}}
    conversions {(from unit, to unit) or (item, from unit, to unit): factor} on top of UNIT_CONVERSIONS
    stock_known the item codes that HAVE a stock figure; when given, a bought item outside it gets no recommendation
    stale_stock True: the stock report is too old - no bought item gets a recommendation
    substitutes {item code: [{"item_code", "ratio"}, ...]} (or plain codes, ratio 1)
    """
    planning_given = planning is not None
    planning, on_hand, incoming = planning or {}, on_hand or {}, incoming or {}
    reserved, finished, substitutes = reserved or {}, finished or {}, substitutes or {}
    check_months(months)
    n = len(months)
    level = levels(boms)

    def lead_of(code):
        return int(planning.get(code, {}).get("lead_time_days") or 0)

    products, built, pegs = {}, {}, {}
    for product, units in demand.items():
        stock = finished.get(product) or {}
        receipts, later = receipts_by_month(stock.get("receipts") or (), months)
        production, used, left = net_production(units, stock.get("on_hand"), receipts)
        products[product] = {
            "demand": [max(0.0, float(u or 0)) for u in units], "on_hand": stock.get("on_hand"),
            "reserved": float(stock.get("reserved") or 0), "receipts": receipts, "receipts_later": later,
            "stock_used": used, "stock_left": left, "production": production, "revisions": [None] * n, "issues": []}
        built[product] = production
        pegs[product] = {(product, ()): production}

    results, blocked, notes = {}, {}, {}

    def block(code, reason, note=None):
        if reason not in blocked.setdefault(code, []):
            blocked[code].append(reason)
        if note and note not in notes.setdefault(code, []):
            notes[code].append(note)

    reached = set(demand)
    for item in sorted({*level, *demand}, key=lambda code: (level.get(code, 0), code)):     # parents first
        if item not in reached:
            continue
        ratio = [1.0] * n            # the share of the item's requirement that is built (made items)
        if item not in demand:
            mine = pegs.get(item, {})
            need = [sum(peg[m] for peg in mine.values()) for m in range(n)]
            master = items.get(item)
            made = (master or {}).get("make_or_buy") == MAKE
            rules = planning.get(item) or {}
            receipts, later = receipts_by_month(incoming.get(item, ()), months)
            stock, held = float(on_hand.get(item, 0) or 0), max(0.0, float(reserved.get(item, 0) or 0))
            usable = max(0.0, stock - held)
            left, short = net(need, usable, receipts)
            offset = max((sum(lead_of(parent) for parent in path) for _, path in mine), default=0)
            if master is None:
                block(item, "missing_item")
            elif not made:
                if planning_given and rules.get("lead_time_days") is None:
                    block(item, "missing_planning")
                if stock_known is not None and item not in stock_known:
                    block(item, "missing_stock")
                if stale_stock:
                    block(item, "stale_stock")
            result = {"requirement": need, "receipts": receipts, "projected_stock": left, "on_hand": stock,
                      "reserved": held, "usable": usable, "incoming": sum(receipts) + later, "offset_days": offset,
                      "built": short if made else [0.0] * n, "shortage": [0.0] * n,
                      "net_requirement": [0.0] * n, "planned_orders": [0.0] * n, "stock_after_orders": list(left),
                      "orders": [], "substitutes": []}
            if made:       # built lot for lot: no purchase, no shortage of its own
                result.update(suggest(left, [0.0] * n, []))
                built[item] = short
                ratio = [short[m] / need[m] if need[m] > EPS else 0.0 for m in range(n)]
            elif sum(need) > EPS:
                result["shortage"] = short
                result.update(schedule_orders(need, usable, receipts, months, as_of, rules.get("safety_stock"),
                                              rules.get("lead_time_days"), rules.get("min_order_qty"),
                                              rules.get("order_multiple"), offset))
                result.update(suggest(left, short, result["orders"]))
            else:
                result.update(suggest(left, [0.0] * n, []))
            results[item] = result
        quantities = built.get(item)
        if not quantities:
            continue
        passes_on = bool(set(blocked.get(item, ())) & {"unit_mismatch", "incomplete_parent", "missing_item"})
        for m, month in enumerate(months):
            if quantities[m] <= EPS:
                continue
            bom = effective_bom(boms, item, month["period_start"])
            if bom is None:
                if item in demand:
                    if "missing_bom" not in products[item]["issues"]:
                        products[item]["issues"].append("missing_bom")
                else:
                    block(item, "missing_bom")
                continue
            if item in demand:
                products[item]["revisions"][m] = bom["revision"]
            for line in bom["lines"]:
                component = line["component"]
                reached.add(component)
                if passes_on:
                    block(component, "incomplete_parent")
                try:
                    factor = unit_factor(line.get("uom"), items.get(component, {}).get("uom"), conversions, component)
                except UnitMismatch as exc:
                    if component in items:      # an item missing from the master has no unit to compare with
                        block(component, "unit_mismatch", f"{exc} (in {item}, revision {bom['revision']})")
                        pegs.setdefault(component, {})
                        continue
                    factor = 1.0
                each = gross_qty(line["qty"], line.get("scrap_pct")) * factor
                into = pegs.setdefault(component, {})
                for (product, path), peg in pegs[item].items():
                    quantity = peg[m] * ratio[m] * each
                    if quantity > EPS:
                        into.setdefault((product, (*path, item)), [0.0] * n)[m] += quantity

    for code, result in results.items():          # an item with a missing input: no order, no shortage claimed
        result["blocked"] = blocked.get(code, [])
        result["block_notes"] = notes.get(code, [])
        if result["blocked"]:
            result.update({"shortage": [0.0] * n, "net_requirement": [0.0] * n, "planned_orders": [0.0] * n,
                           "stock_after_orders": list(result["projected_stock"]), "orders": [], "shortage_qty": 0.0,
                           "suggested_order_qty": 0.0, "need_by_date": None, "order_by_date": None,
                           "status": BLOCKED})

    for code, result in results.items():          # what a substitute could spare (shown, never used by itself)
        short = result["shortage_qty"]
        for entry in substitutes.get(code, ()):
            other, share = (entry, 1.0) if isinstance(entry, str) else (entry["item_code"], entry.get("ratio") or 1.0)
            theirs = results.get(other)
            usable = theirs["usable"] if theirs else max(0.0, float(on_hand.get(other, 0) or 0)
                                                         - float(reserved.get(other, 0) or 0))
            supply = sum(theirs["receipts"]) if theirs else sum(receipts_by_month(incoming.get(other, ()), months)[0])
            spare = max(0.0, usable + supply - (sum(theirs["requirement"]) if theirs else 0.0)
                        - float((planning.get(other) or {}).get("safety_stock") or 0))
            cover = min(short, spare / float(share))
            short -= cover
            result["substitutes"].append({"item_code": other, "ratio": float(share), "spare_qty": spare,
                                          "can_cover_qty": cover})
    return {"products": products, "items": results, "pegs": {code: pegs.get(code, {}) for code in results}}


def plan(months, demand, boms, items, planning=None, on_hand=None, incoming=None, as_of=None, **more):
    """{item_code: result} of run() - the components only (see run for the arguments and the result)."""
    return run(months, demand, boms, items, planning, on_hand, incoming, as_of, **more)["items"]


# ---------- the trace ----------

def path_levels(boms, path, item, day, items=None, conversions=None):
    """The BOM lines from a finished product down a path to an item, in the revisions effective on day:
    [{"parent", "component", "revision", "qty_per", "scrap_pct", "gross_qty_per"}, ...] (one entry per level; the
    lines of one component in one BOM are added up), or None when the path does not exist on that day."""
    out, chain = [], [*path, item]
    for parent, component in zip(chain, chain[1:]):
        bom = effective_bom(boms, parent, day)
        lines = [line for line in (bom["lines"] if bom else ()) if line["component"] == component]
        if not lines:
            return None
        try:
            factors = [unit_factor(line.get("uom"), (items or {}).get(component, {}).get("uom"), conversions, component)
                       if items is not None and component in items else 1.0 for line in lines]
        except UnitMismatch:
            return None
        out.append({"parent": parent, "component": component, "revision": bom["revision"],
                    "qty_per": sum(float(line["qty"]) * f for line, f in zip(lines, factors)),
                    "scrap_pct": float(lines[0].get("scrap_pct") or 0) if len(lines) == 1 else None,
                    "gross_qty_per": sum(gross_qty(line["qty"], line.get("scrap_pct")) * f
                                         for line, f in zip(lines, factors))})
    return out


def paths(boms, product, item, day):
    """Every way from a finished product down to an item in the BOMs effective on day:
    [(['FG..', 'SA-..', 'MC-..'] (the parents above the item, top first), gross quantity per product unit), ...]."""
    found = []

    def walk(parent, trail, quantity):
        bom = effective_bom(boms, parent, day)
        for line in (bom["lines"] if bom else ()):
            gross = quantity * gross_qty(line["qty"], line.get("scrap_pct"))
            if line["component"] == item:
                found.append(([*trail, parent], gross))
            elif line["component"] not in trail:
                walk(line["component"], [*trail, parent], gross)

    walk(product, [], 1.0)
    return found


def trace(result, months, boms, item, items=None, conversions=None):
    """Where an item's requirement comes from (rule 10): one row per finished product and BOM path,
    [{"product_code", "path", "levels" (path_levels of the first month the path is used), "qty_per_unit" (that
      month's gross quantity per product unit), "qty_change" (text when a later revision changes it),
      "forecast_units", "planned_production", "requirement" (sums over the months),
      "per_month": [{"demand", "stock_used", "planned_production", "revisions", "qty_per_unit", "gross",
                     "covered_by_made_stock", "requirement"}]}]
    result = run(...). In every month  demand - stock_used = planned_production,
    planned_production x qty_per_unit = gross,  gross - covered_by_made_stock = requirement, and the rows' requirements
    add up to the item's requirement."""
    out = []
    for (product, path), peg in result["pegs"].get(item, {}).items():
        made = result["products"][product]
        rows, first, later = [], None, None
        for m, month in enumerate(months):
            steps = path_levels(boms, path, item, month["period_start"], items, conversions)
            each = math.prod(step["gross_qty_per"] for step in steps) if steps else None
            used = made["production"][m] > EPS and each is not None
            if used and first is None:
                first = (steps, each)
            elif used and later is None and abs(each - first[1]) > EPS:
                later = (month["month"], each)
            gross = made["production"][m] * each if each is not None else 0.0
            rows.append({"demand": made["demand"][m], "stock_used": made["stock_used"][m],
                         "planned_production": made["production"][m],
                         "revisions": [step["revision"] for step in steps] if steps else None,
                         "qty_per_unit": each, "gross": gross,
                         "covered_by_made_stock": max(0.0, gross - peg[m]), "requirement": peg[m]})
        out.append({"product_code": product, "path": list(path), "levels": first[0] if first else [],
                    "qty_per_unit": first[1] if first else None,
                    "qty_change": f"{later[1]:g} per unit from {later[0]}" if later else None,
                    "forecast_units": sum(made["demand"]), "planned_production": sum(made["production"]),
                    "requirement": sum(peg), "per_month": rows})
    out.sort(key=lambda row: (-row["requirement"], row["product_code"], row["path"]))
    return out
