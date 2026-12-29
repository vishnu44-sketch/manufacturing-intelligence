"""28-Dec: the wider connections of the Knowledge graph - "from ANY card to any other" (owner). The groups Show
connections (knowledge_graph._connections, GET /api/graph/node?connections=1) adds to a card's old ones: a customer's
RFQs, shipments and service, a product's parts, production orders and suppliers, an RFQ's production orders ...

A group (GROUPS: which card has which, ORDER: the order on the page) = {edge, band, band_name, title, type, shown, total,
simulated, categories?}; edge = band, one per reply, always middle card -> card. Every link is true from both cards and
uses the joins of the guided chain (graph_guided) and of graph_lifecycle:
    RFQS          sim_rfqs' own customer / sales person / product / category (a state: through the customer). An RFQ has no
                  sale type, so a sale type has no RFQs
    SHIPMENTS     the shipments whose invoice has a line of the card (graph_lifecycle._related's rule, the other way)
    FROM_RFQ, PLANNED_BUILDS of an RFQ, SHIPPED_IN of an RFQ    a won RFQ line IS a sales order line (SO number, date,
                  customer, product): its invoice lines and the serials allocated to them (RFQ_LINES)
    PLANNED_BUILDS  the finished-pump orders: of the product, of an RFQ, of a shipment's serials, or whose order tree
                  makes / uses the item (sim_order_requirements); ORDER_PARTS is the same, from the order
    AFTER_SALE    tickets, claims and visits by their own customer / product / shipment / serial columns
    PARTS, PART_OF, PART_SUPPLIERS, GOES_INTO    the whole BOM in force, any level (graph_bom.index)
    COVERS        the products a PDF page is shown for (knowledge_graph._add_documents, the other way)
A group of more than kg.CATEGORY_FROM cards in 2 or more sub-lists has `categories`: [{key, label, count, products (=
count, the field's old name), amount, amount_text}], which add up to its total; `category` opens one.
Read: one query a group for its counts and one page of numbers (_BASE below), one a card type for the page's records.
Fixed SQL with driver parameters; the texts say nothing of where a record comes from (the cards keep simulated: true).
"""
import re

from . import graph_bom, graph_guided, graph_lifecycle
from . import knowledge_graph as kg

# band: (its name on the page, its cards' type; "Service" mixes ticket, claim and visit cards)
BANDS = {"RFQS": ("RFQs", "rfq"), "FROM_RFQ": ("RFQ", "rfq"), "SHIPMENTS": ("Shipments", "shipment"),
         "AFTER_SALE": ("Service", "visit"), "PLANNED_BUILDS": ("Production orders", "plan"), "PARTS": ("Parts", "item"),
         "ORDER_PARTS": ("All parts used", "item"), "PART_SUPPLIERS": ("Suppliers", "supplier"),
         "PART_OF": ("Used in products", "product"), "GOES_INTO": ("Products they go into", "product"),
         "SUSPECTED_IN": ("Warranty claims", "claim"), "IN_STATE": ("State / country", "state"),
         "IN_CATEGORY": ("Category", "category"), "BUYS_AS": ("Sale type", "sale_type"),
         "FOR_SERIAL": ("Serial", "serial"), "BUILT_BY": ("Production order", "plan"),
         "SERVICE": ("Service tickets", "ticket"), "WARRANTY": ("Warranty claims", "claim"),
         "VISITS": ("Service visits", "visit"), "COVERS": ("Products", "product")}
# the groups added to a card, and the order of all its groups (its old ones by band, else type)
GROUPS = {
    "customer": ("RFQS", "SHIPMENTS", "AFTER_SALE"),
    "product": ("RFQS", "PARTS", "PLANNED_BUILDS", "SHIPMENTS", "PART_SUPPLIERS", "AFTER_SALE"),
    "category": ("RFQS", "SHIPMENTS"), "sales_person": ("RFQS", "SHIPMENTS"), "state": ("RFQS", "SHIPMENTS"),
    "sale_type": ("SHIPMENTS",),
    "rfq": ("PLANNED_BUILDS", "IN_STATE", "IN_CATEGORY"),
    "plan": ("FROM_RFQ", "ORDER_PARTS", "AFTER_SALE"),
    "item": ("PART_OF", "PLANNED_BUILDS", "SUSPECTED_IN"),
    "supplier": ("GOES_INTO",),
    "shipment": ("FROM_RFQ", "AFTER_SALE", "PLANNED_BUILDS", "IN_STATE", "BUYS_AS", "IN_CATEGORY"),
    "serial": ("VISITS",), "ticket": ("BUILT_BY", "VISITS"), "claim": ("BUILT_BY", "VISITS"),
    "visit": ("FOR_SERIAL", "BUILT_BY", "SERVICE", "WARRANTY"),
    "document": ("COVERS",),
}
_RECORD = ("FOR_PRODUCT", "SHIPPED_TO", "SHIPPED_IN", "FOR_SERIAL", "BUILT_BY", "SERVICE", "WARRANTY", "VISITS",
           "SUSPECTED_ITEM", "HANDLED_BY")
ORDER = {
    "customer": ("product", "RFQS", "SHIPMENTS", "AFTER_SALE", "sales_person", "state", "sale_type"),
    "product": ("customer", "RFQS", "PARTS", "PLANNED_BUILDS", "SHIPMENTS", "PART_SUPPLIERS", "AFTER_SALE", "sales_person",
                "state", "sale_type", "category", "document"),
    "rfq": ("RFQ_FROM", "QUOTED_BY", "QUOTED", "PLANNED_BUILDS", "SHIPPED_IN", "IN_STATE", "IN_CATEGORY"),
    "plan": ("FOR_PRODUCT", "FROM_RFQ", "SHIPPED_TO", "MADE_OF", "ORDER_PARTS", "BUILT", "SHIPPED", "AFTER_SALE", "HANDLED_BY"),
    "item": ("PART_OF", "SUPPLIED_BY", "PLANNED_BUILDS", "MADE_OF", "USED_IN", "SUSPECTED_IN"),
    "supplier": ("SUPPLIES", "GOES_INTO"),
    "shipment": ("SHIPPED_TO", "FROM_RFQ", "FOR_PRODUCT", "CARRIED", "AFTER_SALE", "PLANNED_BUILDS", "HANDLED_BY", "IN_STATE",
                 "BUYS_AS", "IN_CATEGORY"),
    "serial": _RECORD, "ticket": _RECORD, "claim": _RECORD, "visit": _RECORD,
}
RFQ_STATUS = ("Won", "Lost", "Open", "No quote")
SHIPMENT_STATUS = ("Delivered", "In transit")
SERVICE_PARTS = {"ticket_open": "Open tickets", "ticket_closed": "Closed tickets", "claim": "Warranty claims",
                 "visit": "Service visits"}
MADE, BOUGHT = "Made", "Bought"
FIRST = {"rfq": RFQ_STATUS, "shipment": SHIPMENT_STATUS}    # the order of the sub-lists (others: the most cards first)
MANY = 50_000
# what a group reads, when it is not in the list the group is left out
NEEDS = {"RFQS": {"sim_rfqs"}, "PLANNED_BUILDS": {"sim_production_orders"}, "SHIPMENTS": {"sim_shipments"}, "FROM_RFQ": {"sim_rfqs", "sim_serial_allocations"},
         "ORDER_PARTS": {"sim_production_orders", "sim_order_requirements"}, "SUSPECTED_IN": {"sim_warranty_claims"},
         "SERVICE": {"sim_service_tickets"}, "WARRANTY": {"sim_warranty_claims"}, "VISITS": {"sim_service_visits"},
         "FOR_SERIAL": {"sim_serials"}, "BUILT_BY": {"sim_serials", "sim_production_orders"}}
NEEDS_OF = {("plan", "FROM_RFQ"): {"sim_serials"}, ("item", "PLANNED_BUILDS"): {"sim_order_requirements"},
            ("rfq", "PLANNED_BUILDS"): {"sim_serials", "sim_serial_allocations"},
            ("shipment", "PLANNED_BUILDS"): {"sim_serials", "sim_serial_allocations"},
            ("shipment", "AFTER_SALE"): {"sim_serial_allocations"}, ("plan", "AFTER_SALE"): {"sim_serials"}}
# a won RFQ line r and the invoice line f of its sales order line, and the allocations a of that invoice line
RFQ_LINES = ("sim_rfqs r JOIN fact_invoice_lines f ON f.so_number = r.so_number AND f.so_date = r.decision_date "
             "AND f.customer_id = r.customer_id AND f.product_id = r.product_id "
             "JOIN sim_serial_allocations a ON a.invoice_line_id = f.invoice_line_id")

_rows = graph_lifecycle._rows
_plural = graph_lifecycle._plural


def _key_of(label):
    """The key of a sub-list from its stored value: 'No quote' -> 'no_quote'."""
    return str(label or "other").strip().lower().replace(" ", "_")


def _band_of(group):
    return group.get("band") or group["type"]


# ------------------------------------------------------------------ the three calls of knowledge_graph._connections_reply
def has(kind, band):
    """Is this band one of the added groups of the card type?"""
    return band in GROUPS.get(kind, ())


def extend(reply, kind, key, limit, q=""):
    """The reply with the added groups of the card (the first `limit` cards of each; q: only those that hold it), all
    its groups in ORDER."""
    neighbours, edges, groups = list(reply["neighbours"]), list(reply["edges"]), list(reply["groups"])
    known = {n["id"]: n for n in neighbours}
    for band in GROUPS.get(kind, ()):
        cards, group = _group(reply["node"]["id"], kind, key, band, limit, 0, q, "")
        if not cards:
            continue
        for node, edge in cards:
            if node["id"] not in known:
                known[node["id"]] = node
                neighbours.append(node)
            elif "category" in node:  # a card of an old group too (a part that is also "Made of")
                known[node["id"]].setdefault("category", node["category"])
            edges.append(edge)
        groups.append(group)
    order = {band: i for i, band in enumerate(ORDER.get(kind, ()))}
    if kind == "item" and not any(_band_of(g) == "PART_OF" for g in groups):
        order["USED_IN"] = -1  # its products are the Used in group then
    groups.sort(key=lambda g: order.get(_band_of(g), len(order)))  # stable: a band not named stays where it was
    return {**reply, "neighbours": neighbours, "edges": edges, "groups": groups}


def page(reply, kind, key, band, limit, offset=0, q="", category=""):
    """The reply of one page of an added group (total 0 and no card past the end)."""
    cards, group = _group(reply["node"]["id"], kind, key, band, limit, offset, q, category)
    group.pop("categories", None)
    return {**reply, "neighbours": [node for node, _ in cards], "edges": [edge for _, edge in cards], "groups": [group]}


def with_facts(reply):
    """The reply with the facts of every record, item and supplier card that has none yet (the cards of the old groups),
    for the page's panel: one query a card type."""
    keys = {}
    for node in reply["neighbours"]:
        if node.get("facts"):
            continue
        if node["type"] == "item":
            node["facts"] = graph_guided.item_facts(node["key"])
        elif node["type"] == "supplier":
            node["facts"] = graph_guided.supplier_facts(node["key"])
        elif node["type"] in graph_lifecycle.MAIN:
            keys.setdefault(node["type"], {})[node["key"]] = node
    for kind, nodes in keys.items():
        for row in _records(kind, list(nodes)):
            nodes[str(row["k"])]["facts"] = graph_lifecycle.record_facts(kind, row)
    return reply


def _group(center, kind, key, band, limit, offset, q, category):
    """([(node, edge)], the group) of one page of a group."""
    title, card = BANDS[band]
    need = NEEDS.get(band, set()) | NEEDS_OF.get((kind, band), set())
    if need and not need <= graph_guided.tables():
        found = [], [], 0
    elif (band in ("PARTS", "PART_SUPPLIERS", "PART_OF", "GOES_INTO", "ORDER_PARTS")
          or (kind, band) == ("item", "PLANNED_BUILDS")) and not graph_bom.ready():
        found = [], [], 0
    else:
        if band in _BASE:
            base = _BASE[band](kind, key)
            found = _sql_page(base, card, limit, offset, q, category) if base else ([], [], 0)
        else:
            entries = kg._cached(("across", kind, str(key), band), lambda: _LISTS[band](kind, key))
            found = _list_page(entries, limit, offset, q, category)
    rows, parts, total = found
    cards = [(node, kg._edge(center, node["id"], band, **({} if band == "COVERS" else {"simulated": True}), **extra))
             for node, extra in rows]
    if total == 1 and band == "PLANNED_BUILDS":
        title = "Production order"
    elif total > 1 and band in ("FROM_RFQ", "IN_CATEGORY"):
        title = {"FROM_RFQ": "RFQs", "IN_CATEGORY": "Categories"}[band]
    group = {"edge": band, "band": band, "band_name": BANDS[band][0], "title": title, "type": card, "shown": len(cards),
             "total": total}
    if band != "COVERS":
        group["simulated"] = True
    if len(parts) > 1 and total > kg.CATEGORY_FROM and not q and not category:
        group["categories"] = parts
    return cards, group


def _part(key, label, count, amount=None):
    return {"key": key, "label": label, "count": count, "products": count,
            "amount": None if amount is None else round(kg._num(amount), 2),
            "amount_text": "" if amount is None else kg.indian(amount)}


def _chosen(parts, category, q):
    """The sub-list of `category` (None: a search that finds nothing in it); BadRequest for one the group has not."""
    wanted = category.lower()
    for part in parts:
        if wanted in (part["key"].lower(), part["label"].lower()):
            return part
    if q:
        return None
    raise kg.BadRequest(f"This group has no list '{category[:40]}'.")


# ------------------------------------------------------------------ the groups MySQL counts, orders and pages
# a base: (SELECT ... AS k, kind, part, amount, units, o1, o2, f1, f2; its parameters) - part: the sub-list's stored value;
# o1, o2: the biggest / newest first; f1, f2: what a typed text is looked for in
def _rfq_base(kind, key):
    where, args = graph_lifecycle._rfq_where({kind: key})
    return _rfq_select("sim_rfqs r WHERE " + " AND ".join(where)), args


def _rfq_select(source):
    """28-Dec (the list popup says "Top 5 by amount"): the biggest value first, won or not; without a quote at the end."""
    return ("SELECT r.rfq_no AS k, 'rfq' AS kind, MAX(r.status) AS part, SUM(r.qty * r.quoted_unit_price_inr) AS amount, "
            "NULL AS units, SUM(r.qty * r.quoted_unit_price_inr) AS o1, 0 AS o2, r.rfq_no AS f1, '' AS f2 "
            f"FROM {source} GROUP BY r.rfq_no")


def _from_rfq_base(kind, key):
    if kind == "shipment":
        source, cond, args = RFQ_LINES, "a.invoice_number = %s AND a.shipment_no = %s", [_invoice(key), key]
    else:
        source, cond, args = f"{RFQ_LINES} JOIN sim_serials s ON s.serial_no = a.serial_no", "s.order_no = %s", [key]
    lines = f"SELECT DISTINCT r.rfq_no, r.rfq_line_no FROM {source} WHERE r.status = 'Won' AND {cond}"
    return _rfq_select(f"sim_rfqs r JOIN ({lines}) d ON d.rfq_no = r.rfq_no AND d.rfq_line_no = r.rfq_line_no"), args


def _shipment_base(kind, key):
    units, source, args = "sh.total_units", "sim_shipments sh WHERE ", [key]
    if kind == "customer":
        source += "sh.customer_id = %s"
    elif kind == "sale_type":
        source += "sh.sale_type = %s"
    elif kind == "state":
        source += f"sh.customer_id IN (SELECT cu.customer_id FROM dim_customers cu WHERE {kg.STATE} = %s AND cu.customer_id <> -1)"
    else:
        cond, units = kg.NODE_FILTER[kind], "l.units"
        source = ("sim_shipments sh JOIN (SELECT f.invoice_number, f.customer_id, SUM(f.net_quantity) AS units "
                  f"FROM {kg._facts(cond)} WHERE {cond} AND f.document_type = 'INVOICE' AND f.invoice_date <= CURDATE() "
                  "GROUP BY f.invoice_number, f.customer_id) l "
                  "ON l.invoice_number = sh.invoice_number AND l.customer_id = sh.customer_id")
    return (f"SELECT sh.shipment_no AS k, 'shipment' AS kind, sh.status AS part, NULL AS amount, {units} AS units, "
            f"sh.shipped_at AS o1, 0 AS o2, sh.shipment_no AS f1, sh.invoice_number AS f2 FROM {source}"), args


def _order_base(kind, key):
    if kind == "product":
        cond, args = "o.item_code = %s", [graph_lifecycle.product_code(key)]
    elif kind == "item":
        cond = ("o.order_no IN (SELECT p.top_order_no FROM sim_order_requirements q JOIN sim_production_orders p "
                "ON p.order_no = q.order_no WHERE q.component_item_code = %s UNION "
                "SELECT m.top_order_no FROM sim_production_orders m WHERE m.item_code = %s)")
        args = [key, key]
    elif kind == "rfq":
        cond = (f"o.order_no IN (SELECT s.order_no FROM {RFQ_LINES} JOIN sim_serials s ON s.serial_no = a.serial_no "
                "WHERE r.rfq_no = %s AND r.status = 'Won')")
        args = [key]
    else:
        cond = ("o.order_no IN (SELECT s.order_no FROM sim_serial_allocations a JOIN sim_serials s "
                "ON s.serial_no = a.serial_no WHERE a.invoice_number = %s AND a.shipment_no = %s)")
        args = [_invoice(key), key]
    return ("SELECT o.order_no AS k, 'plan' AS kind, o.status AS part, NULL AS amount, o.good_qty AS units, "
            "o.planned_finish AS o1, 0 AS o2, o.order_no AS f1, o.item_code AS f2 FROM sim_production_orders o "
            f"WHERE o.order_level = 'Finished product' AND {cond}"), args


def _service_base(kind, key):
    if not graph_guided._after_sale_kinds():
        return None
    if kind in ("customer", "product"):
        cond = "{t}.customer_id = %s" if kind == "customer" else "{t}.product_code = %s"
        args = [key if kind == "customer" else graph_lifecycle.product_code(key)]
        conds = {"ticket": (cond, args), "claim": (cond, args), "visit": (cond, args)}
    elif kind == "shipment":
        own = ("{t}.shipment_no = %s", [key])
        conds = {"ticket": own, "visit": own, "claim": (
            "{t}.serial_no IN (SELECT a.serial_no FROM sim_serial_allocations a WHERE a.invoice_number = %s "
            "AND a.shipment_no = %s)", [_invoice(key), key])}
    else:
        own = ("{t}.serial_no IN (SELECT s.serial_no FROM sim_serials s WHERE s.order_no = %s)", [key])
        conds = {"ticket": own, "claim": own, "visit": own}
    columns = {"ticket": ("t", "t.ticket_no", "CASE WHEN t.closed_at IS NULL THEN 'ticket_open' ELSE 'ticket_closed' END",
                          "NULL", "t.opened_at", "t.category"),
               "claim": ("c", "c.claim_no", "'claim'", "c.claim_cost_inr", "c.claim_date", "c.failure_mode"),
               "visit": ("v", "v.visit_no", "'visit'", "NULL", "v.visit_date", "v.visit_type")}
    parts, params = [], []
    for one in graph_guided._after_sale_kinds():
        letter, number, part, amount, day, words = columns[one]
        cond, args = conds[one]
        parts.append(f"SELECT {number} AS k, '{one}' AS kind, {part} AS part, {amount} AS amount, NULL AS units, {day} AS o1, "
                     f"0 AS o2, {number} AS f1, {words} AS f2 FROM {graph_lifecycle.MAIN[one]} {letter} WHERE {cond.format(t=letter)}")
        params += args
    return " UNION ALL ".join(parts), params


def _suspected_base(kind, key):
    return ("SELECT c.claim_no AS k, 'claim' AS kind, 'claim' AS part, c.claim_cost_inr AS amount, NULL AS units, "
            "c.claim_date AS o1, 0 AS o2, c.claim_no AS f1, c.failure_mode AS f2 FROM sim_warranty_claims c "
            "WHERE c.suspected_item_code = %s"), [key]


_BASE = {"RFQS": _rfq_base, "FROM_RFQ": _from_rfq_base, "SHIPMENTS": _shipment_base, "PLANNED_BUILDS": _order_base,
         "AFTER_SALE": _service_base, "SUSPECTED_IN": _suspected_base}


def _invoice(shipment_no):
    """The invoice a shipment delivered (its allocations are read by it: they have an index on it)."""
    return (graph_lifecycle.record("shipment", shipment_no) or {}).get("invoice_number") or ""


def _sql_page(base, card, limit, offset, q, category):
    """([(node, edge extra)], the sub-lists, how many in all) of a base: its rows are read once by MySQL (WITH), for the
    counts of every sub-list and for one page of numbers; then the records of that page, one query a card type."""
    sql, args = base
    finds = " WHERE (INSTR(LOWER(b.f1), %s) > 0 OR INSTR(LOWER(b.f2), %s) > 0)" if q else ""
    found = [q.lower()] * 2 if q else []
    inside = ((" AND " if q else " WHERE ") + "LOWER(REPLACE(b.part, ' ', '_')) = %s") if category else ""
    within = [_key_of(category)] if category else []
    rows = _rows(
        f"WITH b AS ({sql}) SELECT 'part' AS tag, b.part AS part, '' AS kind, '' AS k, SUM(b.amount) AS amount, "
        f"NULL AS units, COUNT(*) AS n FROM b{finds} GROUP BY b.part UNION ALL SELECT * FROM ("
        "SELECT 'card' AS tag, b.part AS part, b.kind AS kind, b.k AS k, b.amount AS amount, b.units AS units, "
        f"ROW_NUMBER() OVER (ORDER BY b.o1 DESC, b.o2 DESC, b.kind, b.k) AS n FROM b{finds}{inside} "
        "ORDER BY n LIMIT %s OFFSET %s) x", [*args, *found, *found, *within, limit, offset], limit + 100)
    parts = _parts_of([row for row in rows if row[0] == "part"], card)
    total = sum(part["count"] for part in parts)
    if category:
        one = _chosen(parts, category, q)
        total = one["count"] if one else 0
    cards = sorted((row for row in rows if row[0] == "card"), key=lambda row: row[6])
    keys = {}
    for _, _, kind, k, *_ in cards:
        keys.setdefault(kind, []).append(k)
    records = {(kind, str(row["k"])): row for kind, wanted in keys.items() for row in _records(kind, wanted)}
    out = []
    for _, part, kind, k, amount, units, _ in cards:
        row = records.get((kind, str(k)))
        if row is None:
            continue
        node = record_card(kind, row)
        node["category"] = _key_of(part)
        extra = {} if amount is None else {"amount": amount}
        if units is not None:
            extra["qty_text"] = _plural(int(kg._num(units)), "unit")
        out.append((node, extra))
    return out, parts, total


def _parts_of(rows, card):
    """The sub-lists of the 'part' rows of _sql_page, in their order."""
    if card == "visit":  # Service: every kind by its own name, in this order; a claim's cost is not the group's value
        by = {str(row[1]): int(row[6]) for row in rows}
        return [_part(key, label, by[key]) for key, label in SERVICE_PARTS.items() if by.get(key)]
    order = {status: i for i, status in enumerate(FIRST.get(card, ()))}
    rows = sorted(rows, key=lambda row: (order.get(row[1], len(order)), -int(row[6]), str(row[1] or "")))
    return [_part(_key_of(row[1]), str(row[1] or "Other"), int(row[6]), row[4] if card == "rfq" else None) for row in rows]


def _records(kind, keys):
    marks = ", ".join(["%s"] * len(keys))
    return graph_lifecycle._cards(kind, [f"{graph_lifecycle.CARDS[kind][1]} IN ({marks})"], keys, len(keys))


def record_card(kind, row):
    """The card of a lifecycle record with the facts the page shows on a click."""
    node = graph_lifecycle.card_node(kind, row)
    node["facts"] = graph_lifecycle.record_facts(kind, row)
    if row.get("status") and "status" not in node:
        node["status"] = row["status"]
    return node


# ------------------------------------------------------------------ the groups listed in Python (the BOM, a few records)
# an entry: (card type, key, the sub-list's name, {edge extra}, the name and code a typed text is looked for in)
def _below(code):
    """{item: how many of it one `code` has} of everything below it in the BOM in force."""
    children, found = graph_bom.index()["children"], {}

    def walk(parent, times, seen):
        for child, per in children.get(parent, {}).items():
            if child not in seen:  # a loop never recurses for ever
                found[child] = found.get(child, 0.0) + times * float(per or 0)
                walk(child, times * float(per or 0), seen | {child})
    walk(code, 1.0, {code})
    return found


def _above(code):
    """The finished products an item goes into, at any level."""
    ix = graph_bom.index()
    seen, todo, found = {code}, [code], set()
    while todo:
        for parent in ix["parents"].get(todo.pop(), {}):
            if parent not in seen:
                seen.add(parent)
                todo.append(parent)
                if parent in ix["finished"]:
                    found.add(parent)
    return found


def _items(quantities, words):
    """The entries of the items {code: quantity}: the made ones first, then by name."""
    ix, out = graph_bom.index(), []
    for code, qty in quantities.items():
        item = ix["data"]["item"].get(code)
        if item is None or code in ix["finished"]:
            continue
        part = BOUGHT if str(item.get("make_or_buy") or "").strip().lower() == "buy" else MADE
        out.append(("item", code, part, {"qty_text": f"{round(qty, 4):g} {words}"}, graph_bom.item_label(code)[0], code))
    return sorted(out, key=lambda e: (e[2] == BOUGHT, kg._by_name(e[4]), e[1]))


def _parts_list(kind, key):
    code = graph_bom.code_of("product", key)
    return _items(_below(code), "per product") if code else []


def _order_parts_list(kind, key):
    """What the whole order tree of a finished-pump order uses and makes."""
    needed = {str(code): kg._num(qty) for code, qty in _rows(
        "SELECT q.component_item_code, SUM(q.required_qty) FROM sim_production_orders o JOIN sim_order_requirements q "
        "ON q.order_no = o.order_no WHERE o.top_order_no = %s GROUP BY q.component_item_code", [key], MANY)}
    for code, qty in _rows("SELECT o.item_code, SUM(o.planned_qty) FROM sim_production_orders o WHERE o.top_order_no = %s "
                           "GROUP BY o.item_code", [key], MANY):
        needed.setdefault(str(code), kg._num(qty))
    return _items(needed, "needed")


def _suppliers_list(kind, key):
    code = graph_bom.code_of("product", key)
    if not code:
        return []
    ix, counts = graph_bom.index(), {}
    for part in {code, *_below(code)}:
        for sid in ix["suppliers"].get(part, ()):
            counts[sid] = counts.get(sid, 0) + 1
    return [("supplier", sid, "", {"qty_text": _plural(n, "part")}, graph_bom.supplier_label(sid)[0], sid)
            for sid, n in sorted(counts.items(), key=lambda one: (-one[1], one[0]))]


def _products():
    """{product id: (description, code, category)} of every product, kept."""
    return kg._cached(("across", "products"), lambda: {int(k): (str(name or ""), str(code or ""), str(category)) for
                                                       k, name, code, category in kg._rows(
        f"SELECT p.product_id, p.product_description, p.product_code, {kg.CATEGORY} FROM dim_products p "
        "WHERE p.product_id <> -1", [], MANY)})


def _product_entries(found):
    """The entries of {product id: edge extra}, by name."""
    known = _products()
    out = [("product", pid, known[pid][2], extra, known[pid][0], known[pid][1]) for pid, extra in found.items() if pid in known]
    return sorted(out, key=lambda e: (kg._by_name(e[4]), e[1]))


def _of_codes(codes):
    ids = graph_bom.index()["product_of_code"]
    return _product_entries({int(ids[code]): {} for code in codes if code in ids})


def _part_of_list(kind, key):
    above = _above(key)
    if above == set(graph_bom.index()["parents"].get(key, {})):
        return []  # all of them directly: the old Used in group is this list
    return _of_codes(above)


def _goes_into_list(kind, key):
    ix, found = graph_bom.index(), set()
    for code in ix["supplies"].get(key, ()):
        found |= _above(code) | ({code} & ix["finished"])
    return _of_codes(found)


def _covers():
    """{document page id: {product id: edge extra}}: the pages of every product, as its own card shows them."""
    def make():
        pages, links = kg.document_pages(), kg.document_links()
        series = {code for page in pages for code in kg.SERIES_CODE.findall(page["text"])}
        models = [(page["id"], model, re.compile(r"\b" + re.escape(model) + r"\b")) for page in pages
                  for model in sorted(set(kg.MODEL_CODE.findall(page["text"]))) if model.split("-")[0] in series]
        found = {}
        for pid, (name, code, category) in _products().items():
            text = f"{name} {code} · {category}"
            own = [(doc, {"model": model}) for doc, model, words in models if model in text and words.search(text)]
            for doc, extra in own or [(doc, {"mentions": n, "through": category}) for doc, n in links.get(category, ())]:
                found.setdefault(doc, {}).setdefault(pid, extra)
        return found
    return kg._cached(("across", "covers"), make)


def _record_entries(kind, keys):
    return [(kind, str(k), "", {}, str(k), str(k)) for k in keys if k and graph_lifecycle.record(kind, k)]


def _serial_of(kind, key):
    return key if kind == "serial" else (graph_lifecycle.record(kind, key) or {}).get("serial_no")


def _ticket_of(kind, key):
    return key if kind == "ticket" else (graph_lifecycle.record(kind, key) or {}).get("ticket_no")


def _built_by_list(kind, key):
    serial = graph_lifecycle.record("serial", _serial_of(kind, key)) or {}
    return _record_entries("plan", [serial.get("order_no")])


def _visits_list(kind, key):
    """A serial's visits; a ticket's / claim's: those made for its complaint."""
    cond, args = "v.serial_no = %s", [_serial_of(kind, key)]
    if kind != "serial":
        cond, args = cond + " AND v.ticket_no = %s", [*args, _ticket_of(kind, key)]
    rows = graph_lifecycle._cards("visit", [cond], args, MANY)
    return [("visit", str(row["k"]), "", {}, str(row.get("visit_type") or ""), str(row["k"])) for row in rows]


def _claim_list(kind, key):
    ticket = graph_lifecycle.record("ticket", _ticket_of(kind, key) or "") or {}
    return _record_entries("claim", [ticket.get("claim_no")])


def _named(kind, rows):
    """The entries of sales cards by name: rows of (key, amount or None)."""
    return [(kind, str(k), "", {} if amount is None else {"amount": amount}, str(k), "") for k, amount in rows if k]


def _state_list(kind, key):
    customer = (graph_lifecycle.record(kind, key) or {}).get("customer_id")
    return _named("state", _rows(f"SELECT {kg.STATE}, NULL FROM dim_customers cu WHERE cu.customer_id = %s AND cu.customer_id <> -1",
                                 [customer], 1))


def _category_list(kind, key):
    if kind == "rfq":
        return _named("category", _rows("SELECT r.category, SUM(r.qty * r.quoted_unit_price_inr) AS amount FROM sim_rfqs r "
                                        "WHERE r.rfq_no = %s AND r.product_id <> -1 GROUP BY r.category ORDER BY amount DESC, 1", [key]))
    row = graph_lifecycle.record("shipment", key) or {}
    return _named("category", _rows(
        f"SELECT {kg.CATEGORY} AS k, SUM(f.net_taxable_value) AS amount FROM {kg._facts(kg.CATEGORY)} WHERE f.invoice_number = %s "
        "AND f.customer_id = %s AND f.document_type = 'INVOICE' AND f.invoice_date <= CURDATE() AND f.product_id <> -1 "
        f"GROUP BY {kg.CATEGORY} ORDER BY amount DESC, k", [row.get("invoice_number"), row.get("customer_id")]))


_LISTS = {"PARTS": _parts_list, "ORDER_PARTS": _order_parts_list, "PART_SUPPLIERS": _suppliers_list, "PART_OF": _part_of_list,
          "GOES_INTO": _goes_into_list, "BUILT_BY": _built_by_list, "VISITS": _visits_list, "WARRANTY": _claim_list,
          "FOR_SERIAL": lambda kind, key: _record_entries("serial", [_serial_of(kind, key)]),
          "SERVICE": lambda kind, key: _record_entries("ticket", [_ticket_of(kind, key)]),
          "IN_STATE": _state_list, "IN_CATEGORY": _category_list,
          "BUYS_AS": lambda kind, key: _named("sale_type", [((graph_lifecycle.record(kind, key) or {}).get("sale_type"), None)]),
          "COVERS": lambda kind, key: _product_entries(_covers().get(key, {}))}


def _list_page(entries, limit, offset, q, category):
    """_sql_page of a list of entries: only the cards of the page are made."""
    if q:
        needle = q.lower()
        entries = [e for e in entries if needle in e[4].lower() or needle in str(e[5]).lower()]
    counts = {}
    for entry in entries:
        if entry[2]:
            counts[entry[2]] = counts.get(entry[2], 0) + 1
    by_category = bool(entries) and entries[0][0] == "product"
    names = sorted(counts, key=lambda name: (-counts[name], name)) if by_category else [n for n in (MADE, BOUGHT) if n in counts]
    parts = [_part(name if by_category else _key_of(name), name, counts[name]) for name in names]
    if category:
        one = _chosen(parts, category, q)
        entries = [e for e in entries if one and e[2] == one["label"]]
    out = []
    for entry in entries[offset:offset + limit]:
        node = _entry_card(entry)
        if entry[2]:
            node["category"] = entry[2] if by_category else _key_of(entry[2])
        out.append((node, entry[3]))
    return out, parts, len(entries)


def _entry_card(entry):
    kind, key, category, _, name, code = entry
    if kind == "item":
        node = kg._item_node(key)
        node["facts"] = graph_guided.item_facts(key)
        return node
    if kind == "supplier":
        node = kg._supplier_node(key)
        node["facts"] = graph_guided.supplier_facts(key)
        return node
    if kind == "product":
        return kg._node("product", key, name, " · ".join(p for p in (code, category) if p))
    if kind in graph_lifecycle.MAIN:
        return record_card(kind, graph_lifecycle.record(kind, key))
    return dict(kg._path_nodes([(kind, key)])[0])
