"""28-Dec: inside a card of the Knowledge graph only what is RELATED to the cards the user came through (owner: "when I am
inside what this customer bought, show only this customer's; Show connections shows the whole card").
GET /api/graph/node?connections=1&only=customer:22&only=product:45 (first to last): the reply of Show connections
(knowledge_graph._connections, graph_across) counted from only the records linked to EVERY card of the path and to the
middle card. Without `only` nothing here runs. Customer 22 > product 45 is the invoice lines of customer 22 with product 45,
never "customers of the product" x "products of the customer".

THE table - what a card asks of each record set (Scope; all cards are joined with AND, on one and the same record):
    card            lines() fact_invoice_lines   rfqs() sim_rfqs          pumps() sim_serials         records: orders, shipments, service
    customer/state  own column                   own column               its invoice line            own column (orders: the pumps)
    sales person    own column                   own column               its invoice line            the lines / the pumps
    sale type       own column                   none: LEFT OUT (*)       its invoice line            the lines / the pumps
    product/category own column                  own column               its item code               own code (shipments: the lines)
    rfq (won)       its order's lines            own number               its invoice line            the lines / the pumps
    shipment        its invoice's lines          its lines' RFQ lines     its allocations             own number / the pumps
    plan            its pumps' lines             its pumps' RFQ lines     own order number            own number / the pumps
    serial          its pump's line              its line's RFQ line      own number                  the pump
    ticket, claim, visit  as their serial; service records: only those of the complaint (ticket number)
    item, supplier, document  the products that have the part in the BOM / the page covers; orders: whose order tree makes or uses it
(*) unless a record card (rfq, shipment, plan, serial ...) ties the RFQ to its invoice lines: then through them.
The joins are the old ones: a won RFQ line IS a sales order line (graph_across.RFQ_LINES), a pump is on an invoice line through
sim_serial_allocations.
"Up" lists (Used in, Used in products, Products they go into, Supplies, a page's products) keep the products of the path
(related_products) and the parts on the way to them. SAME: the groups that are the same for everyone (same_for_all: true).
A path card stays one card of its group, with the narrowed amount: the way back. A neighbour's amount is its narrowed one.
More in the reply: only (the cards applied), whole.total (all connections of the card, when its whole reply is kept; else
null), left_out ([{type, name, why}]). Nothing linked: no groups and a note, never an error.
Fixed SQL with driver parameters; one query a group; kept (kg._cached) by the whole path.
"""
import copy
import re

from . import graph_across, graph_bom, graph_guided, graph_lifecycle
from . import knowledge_graph as kg

MOST = 6                  # cards of a path
MOST_GIVEN = 50           # values looked at (repeats are ignored)
SALES = ("customer", "product", "category", "sales_person", "state", "sale_type")
PUMP = ("serial", "ticket", "claim", "visit")            # cards of one pump
RECORDS = ("rfq", "shipment", "plan", *PUMP)
NOTHING = "Nothing here is linked to all of these cards: {path}. Use Show connections for the whole card."
NO_SALE_TYPE = "An RFQ has no sale type, so RFQs cannot be limited to {name}."
# the groups that do not depend on who came: a product's own makeup, a part's makings
SAME = {"product": ("PARTS", "PART_SUPPLIERS", "category", "document"), "category": ("document",),
        "item": ("MADE_OF", "SUPPLIED_BY"), "plan": ("MADE_OF", "ORDER_PARTS")}
# a band of record cards: the record set it lists
SETS = {"RFQS": "rfqs", "FROM_RFQ": "rfqs", "SHIPMENTS": "shipments", "SHIPPED": "shipments", "SHIPPED_IN": "shipments",
        "PLANNED_BUILDS": "orders", "BUILT_BY": "orders", "BUILT": "pumps", "CARRIED": "pumps", "FOR_SERIAL": "pumps",
        "AFTER_SALE": "service", "SERVICE": "ticket", "WARRANTY": "claim", "SUSPECTED_IN": "claim", "VISITS": "visit"}
# a band of sales cards under a record: the cards' type
SALES_BANDS = {"RFQ_FROM": "customer", "QUOTED_BY": "sales_person", "QUOTED": "product", "SHIPPED_TO": "customer",
               "HANDLED_BY": "sales_person", "FOR_PRODUCT": "product", "IN_STATE": "state", "BUYS_AS": "sale_type",
               "IN_CATEGORY": "category"}
RFQ_COLUMNS = {"customer": "r.customer_id", "sales_person": "r.sales_person_id", "product": "r.product_id",
               "state": kg.STATE, "category": "r.category"}
OWN_SET = {"rfq": "rfqs", "shipment": "shipments", "plan": "orders", "serial": "pumps", "ticket": "ticket", "claim": "claim",
           "visit": "visit"}
INVOICED = "f.document_type = 'INVOICE' AND f.invoice_date <= CURDATE()"
_rows = graph_lifecycle._rows


def _all(conds):
    """(' AND '.join of the conditions, their parameters) of [(condition, [parameters])]."""
    return " AND ".join(cond for cond, _ in conds) or "1 = 1", [arg for _, args in conds for arg in args]


def _in(column, values):
    values = sorted(values)
    return (f"{column} IN ({', '.join(['%s'] * len(values))})", values) if values else ("1 = 0", [])


# ------------------------------------------------------------------ the cards of a path
def parse(values):
    """[(type, the rest)] of the `only` values (BadRequest for one it cannot use), each once; nothing is read yet."""
    if isinstance(values, str):
        values = [values]
    texts = list(dict.fromkeys(str(v or "").strip() for v in values))
    found = []
    for text in texts[:MOST_GIVEN]:
        head, colon, rest = text.partition(":")
        if not colon:
            raise kg.BadRequest("only is a card such as customer:16 or category:Trochoid pumps.")
        found.append(_key(kg.parse_type(head, kg.GRAPH_TYPES + ("visit",)), rest))
    if len(texts) > MOST_GIVEN:
        raise kg.BadRequest(f"only takes at most {MOST} cards.")
    return list(dict.fromkeys(found))


def _key(kind, value):
    if kind in kg.BOM_TYPES:
        return kind, kg._bom_key(kind, value)
    if kind in graph_lifecycle.MAIN:
        return kind, kg._life_key(kind, value)
    return kind, kg.parse_key(kind, value)


def known(kind, key):
    """(type, key as the data writes it, its card); NotFound for one that is not there."""
    if kind == "document":
        return kind, key, kg._document_node(kg._page(key))
    if kind in kg.BOM_TYPES:
        if not graph_bom.ready():
            raise kg.NotFound(f"The bill of materials is not loaded yet, so {kg._step_name(kind, key)} cannot be shown.")
        if not graph_bom.known(kind, key):
            raise kg.NotFound(f"No {kg._step_name(kind, key)} in the bill of materials.")
        if kind == "supplier":
            return kind, key, kg._supplier_node(key)
        kind, key = graph_bom.card(key)  # a finished product is its product card
        if kind == "item":
            return kind, key, kg._item_node(key)
    if kind in graph_lifecycle.MAIN:
        graph_lifecycle.check_known(kind, key)
        return kind, key, graph_lifecycle.step_node(kind, key)
    node = dict(kg._path_nodes([(kind, key)])[0])
    if kind in ("category", "state", "sale_type"):  # 'export' -> 'Export'
        node = kg._node(kind, node["label"], node["label"], node["sub"])
    return kind, node["key"], node


# ------------------------------------------------------------------ the parts and pages of a card, as products
def _ids(codes):
    ids = graph_bom.index()["product_of_code"]
    return frozenset(int(ids[code]) for code in codes if code in ids)


def _products_of(kind, key):
    """The product ids a part, a supplier or a PDF page belongs to."""
    if kind == "item":
        return _ids(graph_across._above(key))
    if kind == "supplier":
        return frozenset(entry[1] for entry in _entries("GOES_INTO", kind, key))
    named = {category for category, docs in kg.document_links().items() if key in [doc for doc, _ in docs]}
    return frozenset(entry[1] for entry in _entries("COVERS", kind, key)) | {
        pid for pid, (_, _, category) in graph_across._products().items() if category in named}


def _entries(band, kind, key):
    return kg._cached(("across", kind, str(key), band), lambda: graph_across._LISTS[band](kind, key))


class Scope:
    """The conditions of some cards ([(type, key)]) on every record set: [(condition, [parameters])]."""

    def __init__(self, cards):
        self.cards = cards
        self.of = {}
        for kind, key in cards:
            self.of.setdefault(kind, []).append(key)
        self.sales = [(kind, key) for kind, key in cards if kind in SALES]
        self.serials = [graph_across._serial_of(kind, key) for kind, key in cards if kind in PUMP]
        self.buyer = [(kind, key) for kind, key in self.sales if kind not in ("product", "category")]
        self.invoiced = bool(self.buyer or self.of.get("rfq") or self.of.get("shipment"))  # asks for an invoice line
        # a sale type and an RFQ meet only on an invoice line, and only a record card names one
        lost = any((graph_lifecycle.record("rfq", no) or {}).get("status") != "Won" for no in self.of.get("rfq", []))
        self.no_rfqs = "sale_type" in self.of and (lost or not any(kind in RECORDS for kind, _ in cards))

    def _listed(self, column, parts=True, code=False):
        """The products of the parts, suppliers and pages (parts=False: only the pages)."""
        kinds = ("item", "supplier", "document") if parts else ("document",)
        sets = [_products_of(kind, key) for kind in kinds for key in self.of.get(kind, [])]
        if not sets:
            return []
        found = frozenset.intersection(*sets)
        if self.of.get("product"):  # decided here: no long list for one product
            return [] if {int(key) for key in self.of["product"]} <= found else [("1 = 0", [])]
        if code:
            products = graph_across._products()
            found = {products[pid][1] for pid in found if pid in products}
        return [_in(column, found)]

    def _codes(self, column, parts=True):
        """The product and category cards (and the products of parts and pages) on a product code column."""
        conds = [(f"{column} = %s", [graph_lifecycle.product_code(key)]) for key in self.of.get("product", [])]
        conds += [(f"{column} IN (SELECT p.product_code FROM dim_products p WHERE {kg.CATEGORY} = %s AND p.product_id <> -1)", [key])
                  for key in self.of.get("category", [])]
        return conds + self._listed(column, parts, code=True)

    def _own_lines(self, parts=True):
        """On fact_invoice_lines f: every card that is not a pump or a production order."""
        conds = [(kg.NODE_FILTER[kind], [key]) for kind, key in self.sales] + self._listed("f.product_id", parts)
        for no in self.of.get("rfq", []):
            conds.append((f"f.invoice_line_id IN (SELECT f.invoice_line_id FROM {_RFQ_ORDER} WHERE r.rfq_no = %s AND r.status = 'Won')", [no]))
        for no in self.of.get("shipment", []):
            row = graph_lifecycle.record("shipment", no) or {}
            conds.append(("f.invoice_number = %s AND f.customer_id = %s AND f.document_type = 'INVOICE'",
                          [row.get("invoice_number"), row.get("customer_id")]))
        return conds

    def _own_pumps(self):
        return ([("s.order_no = %s", [no]) for no in self.of.get("plan", [])]
                + [("s.serial_no = %s", [no]) for no in self.serials])

    def lines(self):
        """The invoice lines f."""
        conds = self._own_lines()
        if self._own_pumps():
            cond, args = _all(self._own_pumps())
            conds.append(("f.invoice_line_id IN (SELECT a.invoice_line_id FROM sim_serial_allocations a JOIN sim_serials s "
                          f"ON s.serial_no = a.serial_no WHERE {cond})", args))
        return _all(conds)

    def pumps(self, invoiced=False, parts=True):
        """(the tables, condition, parameters) of the pumps s; with their invoice line f and allocation a when a card (or
        the caller) asks for one."""
        if not (invoiced or self.invoiced):
            cond, args = _all(self._codes("s.item_code", parts) + self._own_pumps())
            return "sim_serials s", cond, args
        cond, args = _all(self._own_lines(parts) + self._own_pumps())
        return (f"{kg._facts(cond)} JOIN sim_serial_allocations a ON a.invoice_line_id = f.invoice_line_id "
                "JOIN sim_serials s ON s.serial_no = a.serial_no"), cond, args

    def rfqs(self):
        """The RFQ lines r."""
        where, args = graph_lifecycle._rfq_where({})
        conds = [(where[0], args)] + self._listed("r.product_id")
        for kind, key in self.cards:
            if kind in ("customer", "sales_person", "product", "category", "state", "rfq"):
                where, args = graph_lifecycle._rfq_where({kind: key})
                conds.append((where[0], args))
        records = [(kind, key) for kind, key in self.cards if kind in ("shipment", "plan", *PUMP, "sale_type")]
        if records and not self.no_rfqs:  # through the invoice lines of its order
            cond, args = Scope([*records, *(("rfq", no) for no in self.of.get("rfq", []))]).lines()
            conds.append(("(r.rfq_no, r.rfq_line_no) IN (SELECT r.rfq_no, r.rfq_line_no FROM "
                          f"{_RFQ_ORDER} WHERE r.status = 'Won' AND {cond})", args))
        return _all(conds)

    # -------------------------------------------------------------- the same as a base of graph_across._sql_page
    def base(self, name):
        if name in ("service", "ticket", "claim", "visit"):
            return self._service(graph_guided._after_sale_kinds() if name == "service" else (name,))
        return getattr(self, f"_{name}")()

    def _rfqs(self):
        cond, args = self.rfqs()
        return graph_across._rfq_select(f"sim_rfqs r WHERE {cond}"), args

    def _shipments(self):
        """The shipments of the lines; units: the pumps of a build / serial, else the lines' quantity, else all of it."""
        own = [("sh.shipment_no = %s", [no]) for no in self.of.get("shipment", [])]
        units, source, first = "sh.total_units", "sim_shipments sh", []
        if all(kind in ("customer", "state", "sale_type", "shipment") for kind, _ in self.cards):
            for kind, key in self.buyer:
                own.append({"customer": ("sh.customer_id = %s", [key]), "sale_type": ("sh.sale_type = %s", [key])}.get(kind) or (
                    f"sh.customer_id IN (SELECT cu.customer_id FROM dim_customers cu WHERE {kg.STATE} = %s AND cu.customer_id <> -1)", [key]))
        else:
            if self._own_pumps():
                tables, cond, first = self.pumps(invoiced=True)
                counted = "COUNT(*)"
            else:
                cond, first = self.lines()
                tables, counted = kg._facts(cond), "SUM(f.net_quantity)"
            units = "l.units"
            source += (f" JOIN (SELECT f.invoice_number, f.customer_id, {counted} AS units FROM {tables} WHERE {cond} AND {INVOICED} "
                       "GROUP BY f.invoice_number, f.customer_id) l "
                       "ON l.invoice_number = sh.invoice_number AND l.customer_id = sh.customer_id")
        cond, args = _all(own)
        return (f"SELECT sh.shipment_no AS k, 'shipment' AS kind, sh.status AS part, NULL AS amount, {units} AS units, "
                "sh.shipped_at AS o1, 0 AS o2, sh.shipment_no AS f1, sh.invoice_number AS f2 "
                f"FROM {source} WHERE {cond}"), [*first, *args]

    def _orders(self):
        """The finished-pump orders; units: the related pumps of it, when a card asks for pumps, else all good ones."""
        own = [("o.order_level = 'Finished product'", [])] + [("o.order_no = %s", [no]) for no in self.of.get("plan", [])]
        units, source, first = "o.good_qty", "sim_production_orders o", []
        parts, supplies = self.of.get("item", []), graph_bom.index()["supplies"] if self.of.get("supplier") else {}
        lists = [[part] for part in parts] + [supplies.get(sid, ()) for sid in self.of.get("supplier", [])
                                              if not set(supplies.get(sid, ())) & set(parts)]  # it supplies the part itself
        few = any(self.of.get(kind) for kind in ("product", "rfq", "shipment", "plan")) or self.serials
        for i, codes in enumerate(lists):
            uses, args = _in("q.component_item_code", codes)
            makes, more = _in("m.item_code", codes)
            trees = ("SELECT p.top_order_no FROM sim_order_requirements q JOIN sim_production_orders p ON p.order_no = q.order_no "
                     f"WHERE {uses} UNION SELECT m.top_order_no FROM sim_production_orders m WHERE {makes}")
            if few:  # MySQL looks each of the few orders up
                own.append((f"o.order_no IN ({trees})", [*args, *more]))
            else:  # joined: it reads the UNION once
                source += f" JOIN ({trees}) u{i} ON u{i}.top_order_no = o.order_no"
                first += [*args, *more]
        if self.invoiced or self.serials:
            tables, cond, args = self.pumps(parts=False)
            units, first = "d.units", first + args
            source += (f" JOIN (SELECT s.order_no, COUNT(DISTINCT s.serial_no) AS units FROM {tables} WHERE {cond} "
                       "GROUP BY s.order_no) d ON d.order_no = o.order_no")
        else:
            own += self._codes("o.item_code", parts=False)
        cond, args = _all(own)
        return (f"SELECT o.order_no AS k, 'plan' AS kind, o.status AS part, NULL AS amount, {units} AS units, "
                "o.planned_finish AS o1, 0 AS o2, o.order_no AS f1, o.item_code AS f2 "
                f"FROM {source} WHERE {cond}"), [*first, *args]

    def _pumps(self):
        tables, cond, args = self.pumps()
        return ("SELECT s.serial_no AS k, 'serial' AS kind, s.status AS part, NULL AS amount, 1 AS units, s.assembled_at AS o1, "
                f"0 AS o2, s.serial_no AS f1, '' AS f2 FROM {tables} WHERE {cond}"), args

    def _service(self, kinds):
        """The tickets, claims and visits: their own customer, product, shipment and serial columns; a sales person, sale
        type or RFQ through the pump's invoice line; a ticket / claim / visit card: only its complaint."""
        columns = {"ticket": ("t.ticket_no", "CASE WHEN t.closed_at IS NULL THEN 'ticket_open' ELSE 'ticket_closed' END",
                              "NULL", "t.opened_at", "t.category"),
                   "claim": ("c.claim_no", "'claim'", "c.claim_cost_inr", "c.claim_date", "c.failure_mode"),
                   "visit": ("v.visit_no", "'visit'", "NULL", "v.visit_date", "v.visit_type")}
        parts, params = [], []
        for one in kinds:
            number, part, amount, day, words = columns[one]
            x = number[0]
            conds = self._codes(f"{x}.product_code")
            if any(kind in ("sales_person", "sale_type", "rfq") for kind in self.of) or one == "claim" and self.of.get("shipment"):
                tables, cond, args = self.pumps()
                conds += [(f"{x}.customer_id = %s", [key]) for key in self.of.get("customer", [])]
                conds.append((f"{x}.serial_no IN (SELECT s.serial_no FROM {tables} WHERE {cond})", args))
            else:
                conds += [(f"{x}.customer_id = %s", [key]) for key in self.of.get("customer", [])]
                conds += [(f"{x}.customer_id IN (SELECT cu.customer_id FROM dim_customers cu WHERE {kg.STATE} = %s AND cu.customer_id <> -1)",
                           [key]) for key in self.of.get("state", [])]
                conds += [(f"{x}.shipment_no = %s", [no]) for no in self.of.get("shipment", [])]
                conds += [(f"{x}.serial_no IN (SELECT s.serial_no FROM sim_serials s WHERE s.order_no = %s)", [no])
                          for no in self.of.get("plan", [])]
                conds += [(f"{x}.serial_no = %s", [no]) for no in self.serials]
            for kind in ("ticket", "claim", "visit"):
                for key in self.of.get(kind, []):
                    if kind == one:
                        conds.append((f"{number} = %s", [key]))
                    else:
                        ticket = graph_across._ticket_of(kind, key) if not (kind == "visit" and one == "visit") else None
                        conds.append((f"{x}.ticket_no = %s", [ticket]) if ticket else ("1 = 0", []))
            cond, args = _all(conds)
            parts.append(f"SELECT {number} AS k, '{one}' AS kind, {part} AS part, {amount} AS amount, NULL AS units, {day} AS o1, "
                         f"0 AS o2, {number} AS f1, {words} AS f2 FROM {graph_lifecycle.MAIN[one]} {x} WHERE {cond}")
            params += args
        return (" UNION ALL ".join(parts), params) if parts else None


# a won RFQ line r and the invoice lines f of its sales order line (graph_across.RFQ_LINES, without the allocations)
_RFQ_ORDER = graph_across.RFQ_LINES.split(" JOIN sim_serial_allocations")[0]


def _loaded(sql):
    """Are the lifecycle tables this SQL reads there? (Else the group is left out, as without a path.)"""
    return set(re.findall(r"\bsim_\w+", sql)) <= graph_guided.tables()


# ------------------------------------------------------------------ one reply
class Inside:
    """The middle card (kind, key) reached through the cards of the path."""

    def __init__(self, center, path, fy):
        self.node, self.path, self.fy = center, path, fy
        self.kind, self.key, self.id = center["type"], center["key"], center["id"]
        self.before = Scope([(node["type"], node["key"]) for node in path])
        self.scope = Scope([*self.before.cards, (self.kind, self.key)])
        self.left_out = []
        self._products = None

    # -------------------------------------------------------------- what the path's cards have in common
    def related_products(self):
        """The product ids of the path: what its lines sold or its RFQs asked for; only products, parts, orders and pumps
        in it: theirs."""
        if self._products is None:
            self._products = kg._cached(("related products", tuple((k, str(v)) for k, v in self.before.cards)), self._read_products)
        return self._products

    def _read_products(self):
        scope = self.before
        if not scope.invoiced:
            known_products = graph_across._products()
            sets = [{int(key)} for key in scope.of.get("product", [])]
            sets += [{pid for pid, (_, _, category) in known_products.items() if category == key} for key in scope.of.get("category", [])]
            sets += [_products_of(kind, key) for kind in ("item", "supplier", "document") for key in scope.of.get(kind, [])]
            codes = [str((graph_lifecycle.record(kind, key) or {}).get("item_code" if kind in ("plan", "serial") else "product_code"))
                     for kind, key in scope.cards if kind in ("plan", *PUMP)]
            sets += [{pid for pid, (_, code, _) in known_products.items() if code == one} for one in codes]
            return frozenset.intersection(*map(frozenset, sets))
        cond, args = scope.lines()
        sql = f"SELECT DISTINCT f.product_id AS k FROM {kg._facts(cond)} WHERE {cond} AND f.invoice_date <= CURDATE()"
        if not scope.no_rfqs:
            asked, more = scope.rfqs()
            if _loaded(asked + " sim_rfqs"):
                sql, args = f"{sql} UNION SELECT r.product_id FROM sim_rfqs r WHERE {asked}", [*args, *more]
        return frozenset(int(k) for k, in _rows(sql, args, graph_across.MANY) if k != -1)

    def linked(self):
        """Is the middle card itself linked to all cards of the path? (Asked before a group that is the same for all.)"""
        if self.kind in OWN_SET:
            return self.own_row() is not None
        if self.kind == "product":
            return int(self.key) in self.related_products()
        if self.kind == "category":
            products = graph_across._products()
            return any(products[pid][2] == self.key for pid in self.related_products() if pid in products)
        if self.kind in ("item", "supplier", "document"):
            return bool(_products_of(self.kind, self.key) & self.related_products())
        return True

    def own_row(self):
        """(k, units) of the middle record within the path, None when it is not linked to it."""
        name = OWN_SET[self.kind]
        if name == "rfqs" and self.scope.no_rfqs:
            return None
        base = self.scope.base(name)
        if not base or not _loaded(base[0]):
            return None
        rows = kg._cached(("related row", tuple((k, str(v)) for k, v in self.scope.cards)),
                          lambda: _rows(f"SELECT b.k, b.units FROM ({base[0]}) b", base[1], 2))
        return rows[0] if rows else None

    # -------------------------------------------------------------- the groups
    def bands(self):
        """The groups of this card type, in the order of the page."""
        if self.kind == "document":
            return ["category", "COVERS"]
        if self.kind in graph_lifecycle.MAIN:  # ORDER names the groups of all the record cards of a pump
            mine = {*graph_lifecycle.TOP_BANDS.get(self.kind, ()), *graph_lifecycle.RELATED, *graph_across.GROUPS[self.kind]}
            return [band for band in graph_across.ORDER[self.kind] if band in mine]
        if self.kind not in SALES:
            return list(graph_across.ORDER[self.kind])
        found = [other for _, other, _ in kg.CONNECTIONS[self.kind]] + (["document"] if self.kind in ("category", "product") else [])
        found += graph_across.GROUPS[self.kind]
        order = {band: i for i, band in enumerate(graph_across.ORDER.get(self.kind, ()))}
        return sorted(found, key=lambda band: order.get(band, len(order)))

    def group(self, band, limit, offset, q, category):
        """([(card, edge)], the group) of one band that is not a sales group of a sales card."""
        if band in SETS:
            return self._records(band, limit, offset, q, category)
        if band in ("MADE_OF", "SUPPLIED_BY", "USED_IN", "SUPPLIES", "SUSPECTED_ITEM") or band == "document" or (
                self.kind == "document" and band == "category"):
            return self._cut(self._small(band), band, limit, offset, q, category)
        if band in SALES_BANDS:
            return self._listed(band, self._sales_entries(band), limit, offset, q, category)
        if band in ("ORDER_PARTS", "PARTS", "PART_SUPPLIERS"):  # the same for everyone
            return graph_across._group(self.id, self.kind, self.key, band, limit, offset, q, category)
        entries = []
        if graph_bom.ready() or band == "COVERS":  # PART_OF, GOES_INTO, COVERS: the products of the path
            wanted = self.related_products()
            entries = [entry for entry in _entries(band, self.kind, self.key) if entry[1] in wanted]
        return self._listed(band, entries, limit, offset, q, category)

    def _head(self, band, shown, total, card=None):
        """The group's own fields, as the reply without a path names them."""
        across, life, old = graph_across.BANDS.get(band), graph_lifecycle.BANDS.get(band), graph_lifecycle.RELATED.get(band)
        group = {"edge": band, "band": band}
        if graph_across.has(self.kind, band):
            title = across[0]
            if band == "PLANNED_BUILDS" and total == 1:
                title = "Production order"
            elif band in ("FROM_RFQ", "IN_CATEGORY") and total > 1:
                title = {"FROM_RFQ": "RFQs", "IN_CATEGORY": "Categories"}[band]
            group.update(band_name=across[0], title=title, type=across[1])
        elif band in graph_lifecycle.TOP_BANDS.get(self.kind, ()):
            group.update(band_name=life[1], type=life[0])
        else:
            group.update(title=old[1] if total == 1 else old[2], type=old[0])
        group.update(shown=shown, total=total)
        if band != "COVERS":
            group["simulated"] = True
        return group

    def _made(self, band, found, q, category):
        """_group of graph_across for the rows of _sql_page / _list_page."""
        rows, parts, total = found
        extra = {} if band == "COVERS" else {"simulated": True}
        cards = [(node, kg._edge(self.id, node["id"], band, **extra, **more)) for node, more in rows]
        group = self._head(band, len(cards), total)
        divided = graph_across.has(self.kind, band) or group["type"] == "product"
        if divided and len(parts) > 1 and total > kg.CATEGORY_FROM and not q and not category:
            group["categories"] = parts
        return cards, group

    def _records(self, band, limit, offset, q, category):
        name, scope = SETS[band], self.scope
        found = [], [], 0
        if name == "rfqs" and scope.no_rfqs:
            self.leave_out_rfqs()
        else:
            base = scope.base(name)
            if band == "SUSPECTED_IN" and base:  # the claims that suspect this part, not all of its products'
                before = self.before.base("claim")
                base = f"SELECT b.* FROM ({before[0]}) b JOIN sim_warranty_claims w ON w.claim_no = b.k WHERE w.suspected_item_code = %s", [
                    *before[1], self.key]
            if base and _loaded(base[0]):
                found = graph_across._sql_page(base, graph_across.BANDS.get(band, (0, 0))[1], limit, offset, q, category)
        return self._made(band, found, q, category)

    def leave_out_rfqs(self):
        name = next(node["label"] for node in [*self.path, self.node] if node["type"] == "sale_type")
        entry = {"type": "rfq", "name": "RFQs", "why": NO_SALE_TYPE.format(name=name)}
        if entry not in self.left_out:
            self.left_out.append(entry)

    def _listed(self, band, entries, limit, offset, q, category):
        return self._made(band, graph_across._list_page(entries, limit, offset, q, category), q, category)

    def _sales_entries(self, band):
        """The customers, products, sales people ... of a record: of its related lines only."""
        card = SALES_BANDS[band]
        if self.kind == "rfq":
            column = RFQ_COLUMNS[card]
            cond, args = self.scope.rfqs()
            source = "sim_rfqs r" + (" JOIN dim_customers cu ON cu.customer_id = r.customer_id" if card == "state" else "")
            keep = {"state": "r.customer_id <> -1", "category": "r.product_id <> -1"}.get(card, f"{column} <> -1")
            rows = _rows(f"SELECT {column} AS k, SUM(r.qty * r.quoted_unit_price_inr) AS amount, SUM(r.qty) AS quantity FROM {source} "
                         f"WHERE {cond} AND {keep} GROUP BY {column} ORDER BY amount DESC, k", args, graph_across.MANY)
            extra = lambda amount, qty: {} if card == "state" else {"amount": amount} if card == "category" else {  # noqa: E731
                "amount": amount, "quantity": qty}
        elif self.kind == "shipment":
            column, keep = kg.GROUP[card][0], kg.GROUP[card][3]
            cond, args = self.scope.lines()
            rows = _rows(f"SELECT {column} AS k, SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity "
                         f"FROM {kg._facts(cond, column)} WHERE {cond} AND {INVOICED} AND {keep} GROUP BY {column} ORDER BY amount DESC, k",
                         args, graph_across.MANY)
            extra = lambda amount, qty: {"state": {}, "sale_type": {}, "customer": {"quantity": qty}, "category": {"amount": amount}}.get(  # noqa: E731
                card, {"amount": amount, "qty_text": graph_lifecycle._plural(int(kg._num(qty)), "unit")})
        elif band == "FOR_PRODUCT":  # its own product
            row = graph_lifecycle.record(self.kind, self.key) or {}
            code = row.get("product_code") or row.get("item_code")
            rows = [(pid, None, None) for pid, one in graph_across._products().items() if one[1] == code]
            extra = lambda amount, qty: {}  # noqa: E731
        else:  # the pumps of an order / a serial: whose invoice lines they are on
            column, keep = kg.GROUP[card][0], kg.GROUP[card][3]
            tables, cond, args = self.scope.pumps(invoiced=True)
            rows = _rows(f"SELECT {column} AS k, NULL AS amount, COUNT(*) AS units FROM {tables} WHERE {cond} AND {keep} "
                         f"GROUP BY {column} ORDER BY units DESC, k", args, graph_across.MANY)
            extra = lambda amount, qty: {"qty_text": graph_lifecycle._plural(int(kg._num(qty)), "unit")}  # noqa: E731
        if card == "product":
            known_products = graph_across._products()
            return [("product", int(k), known_products[int(k)][2], extra(a, n), *known_products[int(k)][:2]) for k, a, n in rows
                    if int(k) in known_products]
        names = kg._path_nodes([(card, k) for k, _, _ in rows])
        return [(card, str(k), "", extra(a, n), node["label"], "") for (k, a, n), node in zip(rows, names)]

    # -------------------------------------------------------------- the few cards read whole, then cut (kg._cut)
    def _small(self, band):
        """{neighbours, edges, groups} of one group: a part's BOM bands, PDF pages, a page's categories."""
        reply = {"node": self.node, "neighbours": [], "edges": [], "groups": []}
        if band == "document":
            kg._add_documents(self.kind, self.key, self.node, reply["neighbours"], reply["edges"], reply["groups"])
            return reply
        if band == "category":
            return {**reply, **self._page_categories()}
        if not graph_bom.ready():
            return reply
        if band == "SUSPECTED_ITEM":
            code = graph_bom.clean_code((graph_lifecycle.record("claim", self.key) or {}).get("suspected_item_code"))
            if code and graph_bom.known("item", code):
                card = kg._bom_card(code)
                reply.update(neighbours=[card], edges=[kg._edge(self.id, card["id"], band, simulated=True)], groups=[
                    {**self._head(band, 1, 1), "title": f"Suspected {card['type_name'].lower()}"}])
            return reply
        code = self.key
        if self.kind == "plan":
            code = graph_bom.clean_code((graph_lifecycle.record("plan", self.key) or {}).get("item_code"))
        neighbours, edges, groups = kg._bom_bands(self.id, code, [band], kg.CONNECTIONS_MOST) if code else ([], [], [])
        for group in groups:
            if self.kind == "plan":
                group["band_name"] = graph_lifecycle.BANDS[band][1]
        if band in ("USED_IN", "SUPPLIES") and groups:
            others = [other for other, _ in graph_bom.band_rows(band, code) if self._on_the_way(other)]
            keep = {"{}:{}".format(*graph_bom.card(other)) for other in others}
            neighbours = [node for node in neighbours if node["id"] in keep]
            edges = [edge for edge in edges if edge["target"] in keep]
            if not others:
                return reply
            kinds = graph_bom.kinds_of(band, others)
            types = {node["type"] for node in neighbours}
            groups = [{**groups[0], "type": types.pop() if len(types) == 1 else "item", "kinds": kinds,
                       "title": graph_bom.heading(band, code, kinds), "shown": len(others), "total": len(others)}]
        return {**reply, "neighbours": neighbours, "edges": edges, "groups": groups}

    def _on_the_way(self, code):
        """Does this item go into (or is it) a product of the path, on the line of its part and supplier cards?"""
        ix = graph_bom.index()
        if not _ids(graph_across._above(code) | ({code} & ix["finished"])) & self.related_products():
            return False
        line = {code, *graph_across._below(code)}
        up = _ancestors(code)
        return (all(part in line or part in up for part in self.before.of.get("item", []))
                and all(any(part in line or part in up for part in ix["supplies"].get(sid, ())) for sid in self.before.of.get("supplier", [])))

    def _page_categories(self):
        whole = kg._document_reply(self.key, self.fy)
        products = graph_across._products()
        names = {products[pid][2] for pid in self.related_products() if pid in products}
        cond, args = self.before.lines()
        join, where, params = kg._period_sql(self.fy)
        sums = {str(k): amount for k, amount in kg._rows(
            f"SELECT {kg.CATEGORY} AS k, SUM(f.net_taxable_value) FROM {kg._facts(kg.CATEGORY, cond)}{join} WHERE {cond} "
            f"AND f.product_id <> -1{where} GROUP BY {kg.CATEGORY}", [*args, *params], graph_across.MANY)}
        cards = [kg._node("category", node["key"], node["label"], node["sub"], sums.get(node["key"], 0.0))
                 for node in whole["neighbours"] if node["key"] in names]
        keep = {card["id"] for card in cards}
        return {"neighbours": cards, "edges": [edge for edge in whole["edges"] if edge["source"] in keep],
                "groups": [{**whole["groups"][0], "shown": len(cards), "total": len(cards)}]}

    def _cut(self, reply, band, limit, offset, q, category):
        """One group of _small as the reply without a path cuts it."""
        if category and not reply["groups"]:
            raise kg.BadRequest("category goes with the band of the products of a card, when they are in more than one category.")
        if self.kind in ("item", "supplier"):
            reply = kg._group_by_category(reply, band if category else "", q, category)
        elif category:
            raise kg.BadRequest("category goes with the band of the products of a card, when they are in more than one category.")
        reply = kg._cut(reply, limit, "", offset, q)
        if self.kind not in SALES and self.kind != "document":
            graph_across.with_facts(reply)
        by_id = {node["id"]: node for node in reply["neighbours"]}
        cards = [(by_id[edge["target"] if edge["source"] == self.id else edge["source"]], edge) for edge in reply["edges"]]
        if not reply["groups"]:
            return [], {"edge": band, "band": band, "type": "item", "shown": 0, "total": 0}
        return cards, reply["groups"][0]


def _ancestors(code):
    """Every item and product above an item, at any level."""
    parents, seen, todo = graph_bom.index()["parents"], set(), [code]
    while todo:
        for parent in parents.get(todo.pop(), {}):
            if parent not in seen:
                seen.add(parent)
                todo.append(parent)
    return seen


# ------------------------------------------------------------------ the sales groups of a sales card
def _sales_groups(inside, bands, limit, offset, q, category, first):
    """{band: ([(card, edge)], group)}: the same lines as the middle card's amount; first: the totals are known."""
    kind, fy, scope = inside.kind, inside.fy, inside.scope
    links = [link for link in kg.CONNECTIONS[kind] if link[1] in bands]
    within = scope.lines()
    rows, found = kg._links_page(kind, inside.key, fy, links, limit, offset, q, category, within)
    out = {}
    for edge, other, to in links:
        cards = []
        for _, _, _, k, label, sub, amount, quantity, invoices in [row for row in rows if row[1] == other]:
            node = kg._node(other, k, label, sub, amount)
            source, target = (inside.id, node["id"]) if to else (node["id"], inside.id)
            cards.append((node, kg._edge(source, target, edge, amount, quantity, invoices)))
        out[other] = cards, {"edge": edge, "type": other, "shown": len(cards), "total": found.get(other, 0)}
    if "product" in out and kg._by_category(kind):
        cards, group = out["product"]
        if q and cards:
            of = kg._categories_of([node for node, _ in cards])
            for node, _ in cards:
                node["category"] = of.get(node["key"], "")
        elif first and group["total"] > kg.CATEGORY_FROM:
            categories = kg._product_categories(kind, inside.key, fy, within)
            if len(categories) > 1:
                group["categories"] = categories
    if kind == "product" and "category" in out and not out["category"][0] and not offset:  # no sale in the period: still its category
        name = graph_across._products().get(int(inside.key), ("", "", ""))[2]
        if name and q.lower() in name.lower():
            node = kg._node("category", name, name)
            out["category"] = [(node, kg._edge(inside.id, node["id"], "IN_CATEGORY"))], {
                "edge": "IN_CATEGORY", "type": "category", "shown": 1, "total": 1}
    return out


def _center(inside, when):
    """The middle card with its own figures within the path."""
    node, kind, key = dict(inside.node), inside.kind, inside.key
    notes = []
    if kind in SALES:
        totals = kg._totals(kind, key, inside.fy, kg.CONNECTIONS, inside.scope.lines())
        steps = [one for one in [*inside.path, node] if one["type"] in SALES]
        node = kg._node(kind, key, node["label"], node["sub"], totals["amount"])
        node.update(quantity=totals["quantity"], quantity_text=kg.quantity_text(totals["quantity"]), invoices=totals["invoices"],
                    invoices_text=kg.indian(totals["invoices"], 0), lines=totals["lines"], data_from=totals["from"],
                    data_to=totals["to"], ask=kg._path_ask(steps, [], True, when))
        if not totals["lines"]:
            notes.append(f"No sales lines for these cards in {when['text']}.")
        for other, amount in totals["unknown"].items():
            if amount:
                notes.append(f"{kg.UNKNOWN[other][1]}: {kg.indian(amount)} is in the total but not drawn.")
        counted = {"category": "product", "state": "customer"}.get(kind)
        if counted:
            head = [part for part in node["sub"].split(" · ")[:-1] if part]
            node["sub"] = " · ".join([*head, kg._count_text(totals["found"][counted], counted)])
    elif kind in graph_lifecycle.MAIN:
        row = dict(graph_lifecycle.record(kind, key))
        own = inside.own_row()
        if own is None and kind == "rfq":
            row.update(line_count=0, quoted_value=0.0, estimated_cost=0.0)
        elif own is None and kind == "shipment":
            row["total_units"] = 0
        elif kind == "rfq":
            cond, args = inside.scope.rfqs()
            row = graph_lifecycle._cards("rfq", [cond], args, 1, member=key)[0]
        elif kind == "shipment":
            row["total_units"] = own[1]
        node, facts = graph_lifecycle.card_node(kind, row), graph_lifecycle.record_facts(kind, row)
        node.update(lifecycle_facts=facts, bom_facts=[{"label": f["label"], "value": f["value"]} for f in facts])
        notes.append(graph_lifecycle.SIMULATED_NOTE)
    elif kind in kg.BOM_TYPES:
        node["bom_facts"] = graph_bom.facts(kind, key)
        notes.append(graph_bom.SIMULATED_NOTE)
    else:
        node["ask"] = kg._ask("document", node["label"], when)
    return node, notes


def reply(kind, key, only, fy, limit, band, offset, q, category):
    """_connections' reply of a card within the cards of `only` (its values are already parsed; see the top)."""
    given = parse(only)
    kind, key = _key(kind, key)
    if len({one for one in given if one != (kind, key)}) > MOST:
        raise kg.BadRequest(f"only takes at most {MOST} cards.")
    kind, key, center = known(kind, key)
    path = list({node["id"]: node for node in (known(*one)[2] for one in given) if node["id"] != center["id"]}.values())
    applied = [{field: node[field] for field in ("id", "type", "type_name", "key", "label")} for node in path]
    if not path:
        whole = kg._connections(kind, key, fy, limit, band, str(offset), q, category)
        found = {**whole, "left_out": []}
    else:
        inside = Inside(center, path, fy)
        if band and band not in inside.bands():
            raise kg.BadRequest("This card has no such group of connections.")
        if category and (not band or band in SALES and (band != "product" or not kg._by_category(kind))):
            raise kg.BadRequest("category goes with the band of the products of a card, when they are in more than one category.")
        kept = ("connections related", center["id"], tuple(node["id"] for node in path), fy, limit, band, offset, category, q)
        found = kg._kept_reply(kept, lambda: _reply(inside, limit, band, offset, q, category))
    kept = kg._peek(("connections", kind, str(key), fy, limit, "", 0, ""))
    return {**found, "only": applied, "whole": {"total": sum(group["total"] for group in kept["groups"]) if kept else None}}


def _reply(inside, limit, band, offset, q, category):
    when = kg.period(inside.fy)
    first = not band and not q
    node, notes = _center(inside, when) if first else (dict(inside.node), [])
    bands = [band] if band else inside.bands()
    sold = [one for one in bands if one in SALES] if inside.kind in SALES else []
    linked = inside.kind not in OWN_SET or inside.linked()  # a record not linked to the path has nothing to show
    made = _sales_groups(inside, sold, limit, offset, q, category, first) if sold else {}
    neighbours, edges, groups, seen = [], [], [], {}
    own = [one for one in bands if one not in SAME.get(inside.kind, ())] if linked else []
    found = {one: made[one] if one in made else inside.group(one, limit, offset, q, category) for one in own}
    if len(own) < len(bands) and linked and (any(cards for cards, _ in found.values()) or inside.linked()):
        for one in bands:  # the same for everyone, once the card is linked to the path
            if one not in found:
                found[one] = made[one] if one in made else inside.group(one, limit, offset, q, category)
                found[one][1]["same_for_all"] = True
    elif band and not found and linked:
        found[band] = [], {"edge": band, "band": band, "type": band, "shown": 0, "total": 0, "same_for_all": True}
    for one in bands:
        if one not in found:
            continue
        cards, group = found[one]
        if not cards and not band:
            continue
        for card, edge in cards:
            if card["id"] not in seen:
                seen[card["id"]] = card
                neighbours.append(card)
            elif "category" in card:
                seen[card["id"]].setdefault("category", card["category"])
            edges.append(edge)
        if band:
            group.pop("categories", None)
        groups.append(group)
    if inside.kind == "rfq" and inside.scope.no_rfqs:
        inside.leave_out_rfqs()
    if not band and inside.kind == "item" and not any(kg._band_of(group) == "PART_OF" for group in groups):
        groups.sort(key=lambda group: kg._band_of(group) != "USED_IN")  # its products are the Used in group then
    if first:
        _count_facts(node, groups)
        if not groups:
            notes = [NOTHING.format(path=", ".join([one["label"] for one in inside.path] + [node["label"]]))]
    return {"node": node, "period": when, "neighbours": neighbours, "edges": edges, "groups": groups, "notes": notes,
            "left_out": copy.deepcopy(inside.left_out)}


def _count_facts(node, groups):
    """A part's "Used in" and a supplier's "Items supplied" count what their groups show."""
    totals = {group["edge"]: group["total"] for group in groups}
    for fact in node.get("bom_facts", []) if node["type"] in kg.BOM_TYPES else []:
        band = {"Used in": "USED_IN", "Items supplied": "SUPPLIES"}.get(fact["label"])
        if band:
            fact["value"] = str(totals.get(band, 0))
