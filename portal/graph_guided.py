"""17-Dec: the guided "Lifecycle" chain of the Knowledge graph - ten fixed stages, each step showing ONLY the band of
the next stage, and only what is related to every step picked before it.

Vishnu: "click a customer -> only its RFQs; click an RFQ -> only its sales person; click the sales person -> only the
category; click the category -> only the products; click a product -> its BOM; click a BOM part -> its raw material;
then pre-plan -> actual plan -> shipment -> service / warranty". GET /api/graph/lifecycle?step=customer:14&step=...
CHANGE 17-Dec (Vishnu): one page, no mode switch - a chain may START at any stage and follows the fixed order from
there; the filters are the steps present.
CHANGE 2 (Vishnu: "only where a BOM is available - if not, don't add"): the stages before the BOM (customers, RFQs,
sales people, categories, products) show ONLY cards that reach a product with a bill of materials - the RFQ lines of
the finished products whose MBOM is in the simulated BOM (graph_bom.index); their totals count only those, a note
says so once, and nothing left is the reason "No products with a BOM". has_bom() tells the page which search / Browse
cards reach a BOM.

The fixed order (stage: step -> the band under it; the band name is the edge type of its links):
     1 customer               -> RFQS          the customer's RFQs with a BOM line (sim_rfqs by rfq_no): 18-Dec first
                                               the Won RFQs whose order reached a shipped pump (full_chain), then the
                                               other Won RFQs, then the rest (Lost / Open / No quote); newest decision
                                               (else enquiry) first within each group, rfq_no last
     2 rfq                    -> QUOTED_BY     the RFQ's sales person(s) of its BOM lines (sim_rfqs.sales_person_id)
     3 sales_person           -> CATEGORIES    the categories of the BOM lines of the steps present (that RFQ's, or all
                                               that sales person's lines when the chain starts at the sales person)
     4 category               -> PRODUCTS      the BOM lines' products in that category (biggest quoted value first)
     5 product                -> BOM_PARTS     every machined component, purchased part and raw stock used as it is,
                                               anywhere below the product in the MBOM in force (graph_bom.index;
                                               subassemblies walked through and named in the card's sub text,
                                               consumables left out), qty per pump multiplied down the BOM
     6 item (BOM part)        -> RAW_MATERIAL  a machined component: its raw stock children
                              -> SUPPLIER      a purchased part / raw stock (or a machined part with no raw stock):
                                               its supplier and outside-process subcontractor
     7 item (raw) / supplier  -> PRE_PLAN      the production orders that make the part (machined) or use it (bought,
                                               a raw material, a supplier's items: sim_order_requirements) - of THIS
                                               customer's order line when the chain has an RFQ, else of the product's
                                               order trees (narrowed to a sales person's pumps), else all; newest first
     8 plan (pre-plan)        -> ACTUAL        the same order and its parent orders up to the finished pump order
     9 plan (actual)          -> SHIPMENTS     the shipments that carried that order tree's pumps (of this order line
                                               when the chain has an RFQ, else to every customer)
    10 shipment               -> SERVICE       the after-sale records of those pumps: 18-Dec the service visits
                                               (sim_service_visits: installation, preventive maintenance, warranty
                                               inspection, complaint visits) and the service tickets and warranty
                                               claims, newest first across the three; the end
Starts: customer (1), rfq (2: its own customer is the context), sales_person (3), category (4), product (5), item (6:
a BOM part; 7: a raw stock item), supplier (7), plan (8), shipment (10); state / sale_type (stage 0, the "Customers"
filter: band CUSTOMERS, the customers of that state / sale type with a BOM RFQ line, by net sales, then the chain
goes on from the customer); visit / ticket / claim = details only (a start, or the step after a shipment: the end of
the chain); a document page is not a chain step (400: the page shows it in the document view).
The order line of an RFQ (the joins of stages 7-10): a Won sim_rfqs line (rfq_no + product_id) is a real sales order
line - its so_number + decision_date (= the order date) + customer_id + product_code are the sales order of the
sim_serial_allocations rows (so_number, so_date, customer_id, product_code) that allocated simulated serials to the
invoice lines of that order. Those serials -> sim_serials.order_no = the finished-product orders that built them ->
sim_production_orders.top_order_no = every order of those order trees (subassembly, machined components;
parent_order_no walks up). Shipments: the allocations' shipment_no (only that order line's serials of that tree);
tickets / claims: their serial_no in that shipment's allocations of the same serials. Without an RFQ a sales person
narrows the allocations through their real invoice line (fact_invoice_lines.sales_person_id).
18-Dec: every rfq card of the reply (the RFQS band cards and an RFQ step / start card) carries `full_chain` (bool):
True when at least one of its BOM lines reached a delivered pump with an after-sale record - an allocation of that
order line (the rule above) with a serial_no, a shipment_no whose sim_shipments status is Delivered, and a service
visit, service ticket or warranty claim on that serial (only the tables generated count; with the service visits
every delivered pump has one, so it means "delivered"). Nothing else of the reply changed shape.
18-Dec, the SERVICE band (the end of the chain): visit cards (visit:<visit_no>, label = visit type · date, sub = number,
status, result, engineer, running hours, warranty; `facts` = its record) next to the ticket / claim cards (with their
`facts`); a visit's edge type is VISITED, the others' SERVICE (the group's band stays SERVICE). Without the visits
table: the tickets and claims only, as before. The top facts of a shipment step add the invoice payment
(sim_customer_payments), the warranty end (sim_warranty_terms of the pump's family, from the delivery date), the
service visits done / scheduled and the complaints (tickets, claims) of its pumps within the chain. A shipment still
in transit with no record: the reason "In transit".
Where a Won RFQ line's chain stops after the order (PRE_PLAN; SHIPMENTS / SERVICE are reached only through it), the
reason says why, in this order: the order line has no real invoice line yet (fact_invoice_lines by so_number +
so_date + customer, document INVOICE) -> "Sales order {so} was placed on {dd-Mon-yyyy} and is not invoiced yet, so no
pump has been shipped for it."; the product has no production records -> "No production records"; the order line was
invoiced from stock made before the production records start (allocations without a serial) -> "Sales order {so} was
invoiced on {date} from stock made before the production records start, so it has no serial / production
record."; else "No pump allocated to this order".
18-Dec (owner): the texts of the reply (reasons, notes, subs) never say demo / simulated / synthetic; the cards, edges
and groups keep simulated: true.
18-Dec (one click = details, double click = go inside): EVERY band card carries `facts` [{label, value, source}] - the
facts its top card shows when you go inside (the same builders: lines_facts, product_facts, item_facts,
supplier_facts, plan_facts, graph_lifecycle.record_facts ...), or their first part where the top card reads more
(a customer card: Customer, Place, RFQs, Win rate, Quoted value, Paid on time, Average days late, Outstanding - the
top card adds its shipments and service; a shipment card: its record, pumps and Invoice payment - the top card adds
the warranty and service). Most bands build them from their own rows; CUSTOMERS, RFQS and SHIPMENTS read what their
rows lack with ONE grouped query for the cards of the page (CARD_FACTS), never one per card. An RFQ's facts (card and
top) end with its Sales person and Full chain (Yes / No).

One card type per stage, the ids of the Explore graph: customer, rfq, sales_person, category, product, item,
supplier, plan (key = production order_no, stages 8 AND 9: the step position says pre-plan or actual), shipment,
ticket, claim, visit. Every plan card carries plan_facts [{label, planned, actual}].
19-Dec (the Actual fix): an ACTUAL band card is its own node, id actual:<order_no> (type plan, view actual) - before,
the picked pre-plan order seen as actual had the pre-plan's own id, so the link pre-plan -> actual was a self-link
(plan:PO-x -> plan:PO-x) and the page could not open it. A stage-9 step is actual:<order_no>; plan:<order_no> there
is still read (the same card). An actual:<order_no> first step is that order as a pre-plan start (stage 8).
A stage with no card is never an empty screen: the reply has reason {title, text} (numbers from the data) and no
group. Each step must be a card of the band under the step before it (BadRequest, 400) and follow the fixed order
(400); an unknown key is NotFound (404). Read-only fixed SQL with driver parameters (warehouse.run_select_params);
the whole reply is kept (kg._cached) per path. 24-Dec: so are the checked steps of a path (_walk), so the reply of
step N reads only its own step - the same reply, fewer reads.
"""
import calendar
import copy
import datetime
from collections import defaultdict

from . import graph_bom, graph_lifecycle
from . import knowledge_graph as kg
from .rag import agent, warehouse

# the ten stages: (key, title, the card types of the step, the band under it)
STAGES = (("customer", "Customer", ("customer",), "RFQS"),
          ("rfq", "RFQ", ("rfq",), "QUOTED_BY"),
          ("sales_person", "Sales person", ("sales_person",), "CATEGORIES"),
          ("category", "Category", ("category",), "PRODUCTS"),
          ("product", "Product", ("product",), "BOM_PARTS"),
          ("bom_part", "BOM part", ("item",), "RAW_MATERIAL"),       # or SUPPLIER (a bought part)
          ("raw_material", "Raw material", ("item", "supplier"), "PRE_PLAN"),
          ("pre_plan", "Pre-plan", ("plan",), "ACTUAL"),
          ("actual", "Actual", ("plan",), "SHIPMENTS"),
          ("shipment", "Shipment / Service", ("shipment",), "SERVICE"))
CUSTOMERS_STAGE = ("customers", "Customers")      # stage 0: the filter pill of a state / sale type start
FILTERS = ("state", "sale_type")
ENDS = ("visit", "ticket", "claim")               # details only: the after-sale records, the end of the chain
START = {"customer": 1, "rfq": 2, "sales_person": 3, "category": 4, "product": 5, "item": 6, "supplier": 7,
         "plan": 8, "shipment": 10, "state": 0, "sale_type": 0, "ticket": 10, "claim": 10, "visit": 10}
MAX_STEPS = 1 + len(STAGES) + 1                   # a filter, the ten stages, a visit / ticket / claim
# band: (its cards' type, its name on the page)
BANDS = {"CUSTOMERS": ("customer", "Customers"), "RFQS": ("rfq", "RFQs"), "QUOTED_BY": ("sales_person", "Quoted by"),
         "CATEGORIES": ("category", "Categories"), "PRODUCTS": ("product", "Products"),
         "BOM_PARTS": ("item", "BOM parts"), "RAW_MATERIAL": ("item", "Raw material"),
         "SUPPLIER": ("supplier", "Supplier"), "PRE_PLAN": ("plan", "Pre-plan"), "ACTUAL": ("plan", "Actual"),
         "SHIPMENTS": ("shipment", "Shipments"), "SERVICE": ("visit", "After-sale service")}
BOM_ONLY = ("CUSTOMERS", "RFQS", "QUOTED_BY", "CATEGORIES", "PRODUCTS")   # CHANGE 2: only cards that reach a BOM
BOM_NOTE = "Only products with a bill of materials are shown."
NAMES = {**kg.TYPE_NAMES, **graph_lifecycle.TYPE_NAMES, "plan": "Production order"}
MACHINED, RAW, CONSUMABLE = graph_bom.MACHINED, "Raw stock", "Consumable"
PART_TYPES = (MACHINED, "Purchased part", RAW)        # the BOM_PARTS cards, in this order
PRODUCTION = ("sim_production_orders", "sim_serials", "sim_serial_allocations")
# optional: the planned / issued material of an order; the pump families (the warranty of a product)
EXTRA = ("sim_order_requirements", "sim_material_issues", "sim_product_variants")
EXTRA_SQL = ("SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name IN ("
             + ", ".join(["%s"] * len(EXTRA)) + ")")
AFTER_SALE = ("visit", "ticket", "claim")         # the SERVICE band's card types (graph_lifecycle.CARDS)
WHEN = {"visit": "visit_date", "ticket": "opened_at", "claim": "claim_date"}   # newest first across them
KEY_COLUMNS = {"visit": ["v.visit_no", "v.visit_type"], "ticket": ["t.ticket_no"], "claim": ["c.claim_no"]}
END_NOTE = ("The lifecycle ends here: the service visits, service tickets and warranty claims are its last stage.")
DETAILS_NOTE = "Details only: a service visit, service ticket or warranty claim is the end of the lifecycle chain."
IN_TRANSIT = "Shipment {no} is still in transit (shipped {day}), so no installation or service yet."
ORDER_TEXT = ("the steps follow the fixed order customer, RFQ, sales person, category, product, BOM part, raw "
              "material, pre-plan, actual, shipment")
ACTUAL_ID = "actual"                              # 19-Dec: the id head of an ACTUAL band card (actual:<order_no>)
MAX_REACH = 50                                    # ids in one has_bom() call
MAX_Q = 40                                        # characters of the filter text of the next band
SMALL_BANDS = ("QUOTED_BY", "CATEGORIES", "BOM_PARTS", "RAW_MATERIAL", "SUPPLIER", "ACTUAL")  # paged in Python

# the allocations of the order line of a Won RFQ line (params: rfq_no, product_id) - see the docstring
ORDER_ALLOC = ("sim_serial_allocations a JOIN sim_rfqs r ON r.so_number = a.so_number AND r.decision_date = a.so_date "
               "AND r.customer_id = a.customer_id AND r.product_code = a.product_code "
               "WHERE r.rfq_no = %s AND r.product_id = %s AND r.status = 'Won' AND a.serial_no IS NOT NULL")
ORDER_SERIALS = f"SELECT a.serial_no FROM {ORDER_ALLOC}"
# 18-Dec: the order lines (so_number, so_date, product_code) of ONE customer that reached a delivered pump with an
# after-sale record - the ORDER_ALLOC rule, read through the customer's real invoice lines (index lookups on
# fact_invoice_lines.customer_id and sim_serial_allocations.invoice_line_id; an allocation's so_number / so_date /
# customer are its invoice line's); _reached(): the delivered shipment and the after-sale record of a.serial_no.
# Params: customer_id, customer_id.
RECENT_DAYS = 60   # 18-Dec: full-chain RFQs decided within these days of the data end are listed after the older ones
SHIPPED_LINES = ("SELECT DISTINCT a.so_number, a.so_date, a.product_code FROM fact_invoice_lines f "
                 "JOIN sim_serial_allocations a ON a.invoice_line_id = f.invoice_line_id WHERE f.customer_id = %s "
                 "AND a.customer_id = %s AND a.serial_no IS NOT NULL AND a.shipment_no IS NOT NULL AND {reached}")
# the same test for one RFQ line r (correlated: the invoice lines of its order by fact_invoice_lines.so_number)
LINE_SHIPPED = ("EXISTS (SELECT 1 FROM fact_invoice_lines f JOIN sim_serial_allocations a "
                "ON a.invoice_line_id = f.invoice_line_id WHERE f.so_number = r.so_number "
                "AND f.so_date = r.decision_date AND f.customer_id = r.customer_id AND a.so_number = r.so_number "
                "AND a.so_date = r.decision_date AND a.customer_id = r.customer_id "
                "AND a.product_code = r.product_code AND a.serial_no IS NOT NULL AND a.shipment_no IS NOT NULL "
                "AND {reached})")
# an after-sale record of the allocation's serial (a correlated index lookup on serial_no each)
AFTER_SALE_OF = {"visit": "EXISTS (SELECT 1 FROM sim_service_visits v WHERE v.serial_no = a.serial_no "
                           "AND v.status = 'Done')",  # 18-Dec: a done visit, not only a scheduled one
                 "ticket": "EXISTS (SELECT 1 FROM sim_service_tickets t WHERE t.serial_no = a.serial_no)",
                 "claim": "EXISTS (SELECT 1 FROM sim_warranty_claims c WHERE c.serial_no = a.serial_no)"}
NOT_INVOICED = "Sales order {so} was placed on {day} and is not invoiced yet, so no pump has been shipped for it."
LINE_NOT_INVOICED = ("Sales order {so} was placed on {day}; its {code} line is not invoiced yet, so no pump has been "
                     "shipped for it.")
FROM_STOCK = ("Sales order {so} was invoiced on {day} from stock made before the production records start, so it has "
              "no serial / production record.")
NO_ALLOCATION = ("{code} has production records, but none of its serials was allocated to sales order {so} of this "
                 "customer, so this order line has no production or shipment.")
BY_PERSON = ("EXISTS (SELECT 1 FROM fact_invoice_lines f WHERE f.invoice_line_id = a.invoice_line_id "
             "AND f.sales_person_id = %s)")
PLAN_COLUMNS = ("o.order_no, o.order_level, o.item_code, o.parent_order_no, o.top_order_no, o.planned_qty, o.good_qty, "
                "o.scrap_qty, o.planned_start, o.planned_finish, o.actual_start, o.actual_finish, o.status, "
                "o.planned_material_cost_inr, o.actual_material_cost_inr")
PLAN_NAMES = ("k", "order_level", "item_code", "parent_order_no", "top_order_no", "planned_qty", "good_qty",
              "scrap_qty", "planned_start", "planned_finish", "actual_start", "actual_finish", "status",
              "planned_material_cost", "actual_material_cost", "required_qty", "issued_qty", "total")


class Reason(Exception):
    """A stage with no card: {title, text} for the page (never an empty screen)."""

    def __init__(self, title, text):
        super().__init__(title)
        self.title, self.text = title, text


# ------------------------------------------------------------------ small helpers
_rows = graph_lifecycle._rows
_num = graph_lifecycle._num
_day = graph_lifecycle._day
_plural = graph_lifecycle._plural


def _a(name):
    """'a customer', 'an RFQ' (an acronym keeps its capitals)."""
    if name.isupper():  # said letter by letter: 'an RFQ'
        return f"{'an' if name[0] in 'AEFHILMNORSX' else 'a'} {name}"
    return f"{'an' if name[0].lower() in 'aeiou' else 'a'} {name.lower()}"


def _fact(label, value, source="simulated"):
    return {"label": label, "value": str(value), "source": source}


def _facts(*rows):
    """[{label, value, source}] of (label, value[, source]) rows, the empty values left out (as top_facts' add)."""
    return [_fact(label, value, *source) for label, value, *source in rows if value not in (None, "")]


def _qty(value):
    return kg.quantity_text(value)


def _short(value):
    return kg.short_inr(value)


def _marks(values):
    return ", ".join(["%s"] * len(values))


def tables():
    """The simulated tables this login can see: graph_lifecycle's and the optional order material tables."""
    def make():
        rows = _rows(EXTRA_SQL, [warehouse.database_name(), *EXTRA], 10)
        return frozenset(str(row[0]).lower() for row in rows)
    return graph_lifecycle.tables() | kg._cached(("guided", "tables"), make)


def _search(ch, columns, member=None):
    """([condition], params): the cards whose key / label column holds ch.q (lower case; INSTR, so the text is never
    a LIKE pattern) - none for a step check or no q."""
    if not ch.q or member is not None:
        return [], []
    return ["(" + " OR ".join(f"INSTR(LOWER({c}), %s) > 0" for c in columns) + ")"], [ch.q] * len(columns)


def _page(ch, member=None):
    """[limit, offset] of a band query (a step check: [1-ish, 0])."""
    return [ch.limit, 0 if member is not None else ch.offset]


def _filtered(ch):
    return bool(ch.q or ch.offset)


def _sim(node):
    node["simulated"] = True
    return node


def _edge(top_id, node, band, **extra):
    return kg._edge(top_id, node["id"], band, simulated=True, **extra)


# ------------------------------------------------------------------ CHANGE 2: only what reaches a BOM
def bom_product_ids():
    """[product_id] of the finished products with a BOM in force ([] when the BOM is not generated)."""
    if not graph_bom.ready():
        return []

    def make():
        ix = graph_bom.index()
        return sorted(pid for code, pid in ix["product_of_code"].items() if ix["children"].get(code))
    return kg._cached(("guided", "bom_ids"), make)


def bom_categories():
    """[(category, products)] of the finished products the simulated BOM covers (kept (kg._cached))."""
    def make():
        ix = graph_bom.index()
        codes = sorted(code for code in ix["product_of_code"] if ix["children"].get(code))
        if not codes:
            return []
        rows = _rows(f"SELECT {kg.CATEGORY}, COUNT(*) FROM dim_products p WHERE p.product_code IN ({_marks(codes)}) "
                     f"GROUP BY {kg.CATEGORY} ORDER BY 2 DESC, 1", codes, 100)
        return [(str(name), int(n or 0)) for name, n in rows]
    return kg._cached(("guided", "bom_categories"), make) if graph_bom.ready() else []


def coverage_text():
    """'The bill of materials covers 1,101 finished products: Trochoid pumps (383), ...'."""
    covered = bom_categories()
    if not covered:
        return ("The bill of materials is not loaded yet." if not graph_bom.ready()
                else "The bill of materials covers no finished product yet.")
    total = sum(n for _, n in covered)
    return (f"The bill of materials covers {total:,} finished product{'' if total == 1 else 's'}: "
            + ", ".join(f"{name} ({n:,})" for name, n in covered) + ".")


def _bom_lines():
    """(condition, params): the RFQ lines (sim_rfqs r) of a product with a BOM; Reason when there is none."""
    ids = bom_product_ids()
    if not ids:
        raise Reason("No products with a BOM", coverage_text())
    return f"r.product_id IN ({_marks(ids)})", list(ids)


def _no_bom_products(what):
    return Reason("No products with a BOM", f"{what} no product with a bill of materials. {coverage_text()}")


def has_bom(values):
    """{card id: bool} - whether a search / Browse card reaches a product with a BOM (CHANGE 2): a product with a
    BOM; a category with one; a customer / sales person / RFQ with an RFQ line of one; a state / sale type with such
    a customer; an item / supplier of the BOM; a plan / shipment / ticket / claim (simulated pump records) always.
    Up to MAX_REACH ids 'type:key'; an id of another type or a bad key is BadRequest."""
    if isinstance(values, str):
        values = [values]
    texts = [str(v or "").strip() for v in (values or []) if str(v or "").strip()]
    if not texts:
        raise kg.BadRequest("Give the cards: id=customer:14&id=product:879 ...")
    if len(texts) > MAX_REACH:
        raise kg.BadRequest(f"At most {MAX_REACH} ids in one call.")
    ids = bom_product_ids()
    covered = {name for name, _ in bom_categories()}
    found_tables = tables()
    out = {}
    for text in texts:
        head, colon, rest = text.partition(":")
        kind = head.strip().lower()
        if not colon or (kind not in START and kind != ACTUAL_ID) or kind in ("document",):
            raise kg.BadRequest(f"'{text}' is not a card of the lifecycle chain.")
        if kind in ("item", "supplier"):
            key = kg._bom_key(kind, rest)
            out[f"{kind}:{key}"] = bool(graph_bom.ready() and graph_bom.known(kind, key))
            continue
        if kind == ACTUAL_ID:  # 19-Dec: an ACTUAL card (a production order)
            out[f"{kind}:{kg._life_key('plan', rest)}"] = True
            continue
        if kind in ("plan", "shipment", "ticket", "claim", "visit"):
            out[f"{kind}:{kg._life_key(kind, rest)}"] = True
            continue
        key = kg._life_key(kind, rest) if kind == "rfq" else kg.parse_key(kind, rest)
        node_id = f"{kind}:{key}"
        if not ids:
            out[node_id] = False
        elif kind == "product":
            out[node_id] = key in ids
        elif kind == "category":
            out[node_id] = str(key) in covered
        elif "sim_rfqs" not in found_tables:
            out[node_id] = False
        else:
            out[node_id] = _reaches(kind, key, ids)
    return {"has_bom": out}


def _reaches(kind, key, ids):
    """Whether a customer / sales person / RFQ / state / sale type has an RFQ line of a BOM product (kept)."""
    def make():
        bom = f"r.product_id IN ({_marks(ids)})"
        if kind in ("customer", "sales_person", "rfq"):
            column = {"customer": "r.customer_id", "sales_person": "r.sales_person_id", "rfq": "r.rfq_no"}[kind]
            sql, params = f"SELECT 1 FROM sim_rfqs r WHERE {column} = %s AND {bom} LIMIT 1", [key, *ids]
        elif kind == "state":
            sql = (f"SELECT 1 FROM sim_rfqs r JOIN dim_customers cu ON cu.customer_id = r.customer_id "
                   f"WHERE {kg.STATE} = %s AND {bom} LIMIT 1")
            params = [key, *ids]
        else:  # a sale type: a customer who buys as it, with a BOM RFQ line
            sql = (f"SELECT 1 FROM sim_rfqs r WHERE {bom} AND r.customer_id IN (SELECT f.customer_id FROM "
                   "fact_invoice_lines f WHERE f.sale_type = %s) LIMIT 1")
            params = [*ids, key]
        return bool(_rows(sql, params, 1))
    return kg._cached(("guided", "reach", kind, str(key)), make)


# ------------------------------------------------------------------ parsing: the steps and their stages
def parse(values):
    """([(type, key)], [stage of each step]): 1..MAX_STEPS steps; the first one any start type (START), every next
    one the next stage of the fixed order (400 otherwise). An item that is a finished product becomes its product
    card; an item start is a BOM part (stage 6) or, raw stock, a raw material (stage 7)."""
    steps = kg._steps(values, MAX_STEPS)
    path = []
    for text in steps:
        head, colon, rest = text.partition(":")
        if not colon:
            raise kg.BadRequest("A step is a card id such as customer:14 or rfq:RFQ-2425-002078.")
        kind = head.strip().lower()
        if kind == "document":
            raise kg.BadRequest("A document page is not a step of the lifecycle chain: open it in the document view.")
        if kind == ACTUAL_ID:  # 19-Dec: the ACTUAL band's card of an order (its own node, see the docstring)
            kind = "plan"
        if kind not in START:
            raise kg.BadRequest(f"'{head.strip()}' is not a card of the lifecycle chain: {ORDER_TEXT}.")
        if kind in ("item", "supplier"):
            key = kg._bom_key(kind, rest)
        elif kind in ("rfq", "plan", "shipment", "ticket", "claim", "visit"):
            key = kg._life_key(kind, rest)
        else:
            key = kg.parse_key(kind, rest)
        path.append((kind, key))
    stages = []
    for i, (kind, key) in enumerate(path):
        if i == 0:
            if kind == "item":
                _known("item", key)
                kind, key = graph_bom.card(key)  # a finished product is always its product card
                path[0] = (kind, key)
            stage = START[kind] if kind != "item" else (7 if graph_bom.item_type(key) == RAW else 6)
        else:
            before_kind, before = path[i - 1][0], stages[-1]
            if before_kind in ENDS:
                raise kg.BadRequest(f"{NAMES[before_kind]} {path[i - 1][1]} is the end of the lifecycle chain: "
                                    "nothing follows it.")
            if before == len(STAGES):
                allowed, title = ENDS, "Service"
            else:
                allowed, title = STAGES[before][2], STAGES[before][1]
            if kind not in allowed:
                want = " or ".join(_a(NAMES[k]) for k in allowed)
                raise kg.BadRequest(f"Step {i + 1} of the lifecycle ({title}) is {want}, not {_a(NAMES[kind])}: "
                                    f"{ORDER_TEXT}.")
            stage = before + 1
        stages.append(stage)
    return path, stages


# ------------------------------------------------------------------ the context a step adds
class Chain:
    """What the steps picked so far fix: filter, customer, rfq, sales_person, category, product (+ its code), part,
    part_band, raw (kind, key), pre, actual (order rows), shipment."""

    def __init__(self, limit):
        self.limit = limit
        self.offset, self.q = 0, ""   # the paging / filter of the NEXT band only (never of a step check)
        self.values = {}

    def __getitem__(self, name):
        return self.values[name]

    def __contains__(self, name):
        return name in self.values

    def get(self, name, default=None):
        return self.values.get(name, default)

    def set(self, **values):
        self.values.update(values)


# ------------------------------------------------------------------ the bands: ([(node, edge extra)], total)
def _need_rfqs():
    if "sim_rfqs" not in tables():
        raise Reason("No RFQ records", "The RFQs are not loaded yet, so the lifecycle cannot show them.")


def band_customers(ch, member=None):
    """The customers of a state / sale type with an RFQ line of a BOM product, the biggest by net sales first (the
    real invoice lines up to today)."""
    _need_rfqs()
    bom, ids = _bom_lines()
    kind, key = ch["filter"]
    # 24-Dec: the customers with a BOM RFQ line as a joined list of their ids (DISTINCT, so no line is counted twice)
    # in place of f.customer_id IN (SELECT ...): the same lines, but MySQL always reads that list once - with IN it
    # sometimes looked the RFQs up again for every invoice line and the query ran into the 30 second limit
    reach = f"JOIN (SELECT DISTINCT r.customer_id FROM sim_rfqs r WHERE {bom}) b ON b.customer_id = f.customer_id "
    conds = [kg.NODE_FILTER[kind], "f.customer_id <> -1", "f.invoice_date <= CURDATE()"]
    params = [*ids, key]
    if member is not None:
        conds.append("f.customer_id = %s")
        params.append(member)
    more, args = _search(ch, ["cu.customer_name", "CAST(f.customer_id AS CHAR)"], member)
    # 18-Dec: the customer's place and group as its own card shows them (knowledge_graph._info) - its facts
    rows = _rows(f"SELECT f.customer_id, cu.customer_name, {kg.STATE}, SUM(f.net_taxable_value), COUNT(*) OVER (), "
                 "MAX(CONCAT_WS(', ', cu.city, COALESCE(cu.state, cu.country))), MAX(cu.customer_group) "
                 f"FROM fact_invoice_lines f JOIN dim_customers cu ON cu.customer_id = f.customer_id {reach}"
                 f"WHERE {' AND '.join(conds + more)} GROUP BY f.customer_id, cu.customer_name, {kg.STATE} "
                 "ORDER BY 4 DESC, 1 LIMIT %s OFFSET %s", [*params, *args, *_page(ch, member)], ch.limit)
    cards = []
    for cid, name, place, amount, _, town, group in rows:
        node = kg._node("customer", cid, name, " · ".join(p for p in (str(place or ""), _short(amount)) if p), amount)
        node["has_bom"] = True
        node["facts"] = _facts(("Customer", name, "real"), ("Place", " · ".join(p for p in (town, group) if p), "real"))
        cards.append((node, {"amount": node["amount"]}))
    if not cards and member is None and not _filtered(ch):
        raise _no_bom_products(f"No customer of {NAMES[kind].lower()} {key} has an RFQ line of")
    return cards, int(rows[0][4] or 0) if rows else 0


def _rfq_sub(row):
    status = str(row["status"] or "-")
    if status == "Lost" and row.get("lost_reason"):
        status = f"Lost ({row['lost_reason']})"
    value = _num(row.get("value"))
    day = _day(row.get("decision_date")) or _day(row.get("enquiry_date"))
    return " · ".join(part for part in (status, _plural(int(row["lines"] or 0), "line"),
                                        _short(value) if value else "", day) if part)


def band_rfqs(ch, member=None):
    _need_rfqs()
    bom, ids = _bom_lines()
    conds, params = ["r.customer_id = %s", bom], [ch["customer"], *ids]
    if member is not None:
        conds.append("r.rfq_no = %s")
        params.append(member)
    more, args = _search(ch, ["r.rfq_no"], member)
    conds, params = conds + more, params + args
    if "sim_serial_allocations" in tables():  # 18-Dec: the Won RFQs whose order reached a delivered pump first
        shipped = (f"LEFT JOIN ({SHIPPED_LINES.format(reached=_reached())}) d ON r.status = 'Won' "
                   "AND d.so_number = r.so_number "
                   "AND d.so_date = r.decision_date AND d.product_code = r.product_code ")
        full, head = "MAX(CASE WHEN d.so_number IS NULL THEN 0 ELSE 1 END)", [ch["customer"], ch["customer"]]
    else:
        shipped, full, head = "", "0", []
    sql = ("SELECT r.rfq_no, MAX(r.status), MAX(r.lost_reason), COUNT(*), SUM(r.qty * r.quoted_unit_price_inr), "
           f"MIN(r.enquiry_date), MAX(r.decision_date), COUNT(*) OVER (), {full} AS full_chain, "
           f"MAX(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 END) AS won FROM sim_rfqs r {shipped}"
           f"WHERE {' AND '.join(conds)} GROUP BY r.rfq_no ORDER BY full_chain DESC, won DESC, "
           # 18-Dec: a full chain decided in the last RECENT_DAYS comes after the older ones - its pumps were just
           # delivered, so their after-sale visits are mostly still scheduled
           "CASE WHEN MAX(r.decision_date) > %s THEN 1 ELSE 0 END, "
           "COALESCE(MAX(r.decision_date), MIN(r.enquiry_date)) DESC, r.rfq_no LIMIT %s OFFSET %s")
    recent = _as_of() - datetime.timedelta(days=RECENT_DAYS)
    names = ("k", "status", "lost_reason", "lines", "value", "enquiry_date", "decision_date", "total", "full_chain")
    rows = [dict(zip(names, row)) for row in _rows(sql, [*head, *params, recent, *_page(ch, member)], ch.limit)]
    cards = []
    for row in rows:
        node = _sim(kg._node("rfq", row["k"], row["k"], _rfq_sub(row), row["value"]))
        node.update(status=row["status"], has_bom=True, full_chain=bool(row["full_chain"]))
        extra = {"amount": node["amount"]} if node["amount"] is not None else {}
        cards.append((node, extra))
    if not cards and member is None and not _filtered(ch):
        raise _no_bom_products("The RFQs of this customer have")
    return cards, int(rows[0]["total"] or 0) if rows else 0


def _as_of():
    """The day the data is as of (18-Dec): the newest invoice date, never after today - overdue payments, warranty
    states and next visits are judged on it, not on the PC's date (the records end on that day)."""
    today = agent.today()
    try:
        newest = kg._cached(("guided", "as_of"), lambda: _rows(
            "SELECT MAX(f.invoice_date) FROM fact_invoice_lines f WHERE f.invoice_date <= CURDATE()", [], 1)[0][0])
    except warehouse.WarehouseUnavailable:  # MySQL down for this read: the PC's date, and the reply is not kept
        kg.not_kept()
        return today
    except Exception:  # a fake warehouse without the table: the PC's date
        return today
    newest = _as_date(newest)
    return min(today, newest) if newest else today


def _reached():
    """The SQL condition (on sim_serial_allocations a) that the allocated pump was delivered and has an after-sale
    record (a service visit, ticket or claim; only the tables generated count - none: never). Without the shipments
    table the shipment number alone counts as delivered."""
    found = tables()
    after = [AFTER_SALE_OF[kind] for kind in AFTER_SALE if graph_lifecycle.MAIN[kind] in found]
    delivered = ("EXISTS (SELECT 1 FROM sim_shipments sh WHERE sh.shipment_no = a.shipment_no "
                 "AND sh.status = 'Delivered')" if "sim_shipments" in found else "1 = 1")
    return f"{delivered} AND ({' OR '.join(after) or '1 = 0'})"


def rfq_full_chain(rfq_no):
    """Whether a BOM line of the RFQ reached a delivered pump with an after-sale record (the full_chain flag of an RFQ
    step that is not a band card: a chain that starts at the RFQ)."""
    if not {"sim_rfqs", "sim_serial_allocations"} <= tables():
        return False
    try:
        bom, ids = _bom_lines()
    except Reason:
        return False
    line = LINE_SHIPPED.format(reached=_reached())
    return bool(_rows(f"SELECT 1 FROM sim_rfqs r WHERE r.rfq_no = %s AND r.status = 'Won' AND {bom} AND {line} "
                      "LIMIT 1", [rfq_no, *ids], 1))


LINE_KEYS = (("rfq", "r.rfq_no = %s"), ("customer", "r.customer_id = %s"), ("sales_person", "r.sales_person_id = %s"),
             ("category", "r.category = %s"), ("product", "r.product_id = %s"))


def _lines(ch, extra_conds=(), bom=True):
    """(the WHERE text, params) of the RFQ lines within the steps present (sim_rfqs r), only the lines of a product
    with a BOM unless bom=False (Reason when the BOM covers none)."""
    conds, params = [], []
    for name, cond in LINE_KEYS:
        if name in ch:
            conds.append(cond)
            params.append(ch[name])
    if bom:
        cond, ids = _bom_lines()
        conds.append(cond)
        params += ids
    conds += list(extra_conds)
    return " AND ".join(conds) or "1 = 1", params


def _what(ch):
    """'This RFQ has' / 'The RFQs of this sales person have' ... for the reason text."""
    if "rfq" in ch:
        return "This RFQ has"
    if "category" in ch:
        return "The RFQ lines in this category have"
    return "The RFQs of this sales person have"


# 18-Dec: the numbers of the BOM RFQ lines of a sales person / category card - its band query and its top card read
# the same columns (lines, value, products, categories, RFQs, won lines, decided lines)
LINE_STATS = ("COUNT(*), SUM(r.qty * r.quoted_unit_price_inr), COUNT(DISTINCT r.product_id), "
              "COUNT(DISTINCT r.category), COUNT(DISTINCT r.rfq_no), SUM(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 END), "
              "SUM(CASE WHEN r.status IN ('Won', 'Lost', 'No quote') THEN 1 ELSE 0 END)")


def lines_facts(kind, node, stats, one_rfq):
    """[{label, value, source}] of a sales person / category: its name (and designation), then the numbers of its
    BOM RFQ lines within the chain (LINE_STATS; on one RFQ: 'on this RFQ')."""
    lines, value, products, categories, rfqs, won, decided = (list(stats) + [None] * 7)[:7]
    won, decided = int(won or 0), int(decided or 0)
    on = " on this RFQ" if one_rfq else ""
    rows = [(NAMES[kind], node["label"], "real")]
    if kind == "sales_person":
        rows += [("Designation", node["sub"], "real"), (f"Categories with a BOM{on}", int(categories or 0))]
    if not on:
        rows.append(("RFQs with a BOM line", int(rfqs or 0)))
    rows += [(f"BOM lines{on}", int(lines or 0)), (f"Won lines{on}", won),
             (f"Win rate{on}", f"{graph_lifecycle._pct(won, decided)} ({won} of {decided} decided BOM lines)"
              if decided else "-"),
             (f"BOM products{on}", int(products or 0)), ("Quoted value (BOM lines)", _short(value))]
    return _facts(*rows)


def band_quoted_by(ch, member=None):
    _need_rfqs()
    where, params = _lines(ch, ["r.sales_person_id <> -1"])
    if member is not None:
        where += " AND r.sales_person_id = %s"
        params.append(member)
    rows = _rows(f"SELECT r.sales_person_id, {LINE_STATS} FROM sim_rfqs r "
                 f"WHERE {where} GROUP BY r.sales_person_id ORDER BY 3 DESC, 1", params, 20)
    cards = []
    for key, *stats in rows:
        lines, value = stats[0], stats[1]
        try:
            node = dict(kg._path_nodes([("sales_person", key)])[0])
        except kg.NotFound:  # a key not in the dimension: never a card
            continue
        node["has_bom"] = True
        node["facts"] = lines_facts("sales_person", node, stats, "rfq" in ch)
        extra = {"qty_text": _plural(int(lines or 0), "line")}
        if value:
            extra["amount"] = round(_num(value), 2)
        cards.append((node, extra))
    if not cards and member is None:
        raise _no_bom_products("This RFQ has")
    return cards, len(cards)


def band_categories(ch, member=None):
    _need_rfqs()
    where, params = _lines(ch)
    if member is not None:
        where += " AND r.category = %s"
        params.append(member)
    rows = _rows(f"SELECT r.category, {LINE_STATS} FROM sim_rfqs r WHERE {where} GROUP BY r.category "
                 "ORDER BY 3 DESC, 1", params, 50)
    cards = []
    for name, *stats in rows:
        lines, value, products = stats[0], stats[1], stats[2]
        if not name:
            continue
        sub = " · ".join(p for p in (_plural(int(lines or 0), "line"), _plural(int(products or 0), "product"),
                                     _short(value) if value else "") if p)
        node = kg._node("category", name, name, sub)
        node["has_bom"] = True
        node["facts"] = lines_facts("category", node, stats, "rfq" in ch)
        extra = {"qty_text": _plural(int(lines or 0), "line")}
        if value:
            extra["amount"] = round(_num(value), 2)
        cards.append((node, extra))
    if not cards and member is None:
        raise _no_bom_products(_what(ch))
    return cards, len(cards)


def band_products(ch, member=None):
    _need_rfqs()
    where, params = _lines(ch, ["r.product_id <> -1"])
    if member is not None:
        where += " AND r.product_id = %s"
        params.append(member)
    if ch.q and member is None:  # the code, the id or the description
        where += (" AND (INSTR(LOWER(r.product_code), %s) > 0 OR INSTR(LOWER(CAST(r.product_id AS CHAR)), %s) > 0 "
                  "OR r.product_id IN (SELECT p.product_id FROM dim_products p "
                  "WHERE INSTR(LOWER(p.product_description), %s) > 0))")
        params += [ch.q] * 3
    # 18-Dec: the page of products, then (on that page only) the product's own code, category and family - the
    # card's facts are its top card's (product_facts)
    family, join = _family_sql()
    rows = _rows("SELECT x.*, p.product_code AS dim_code, " + kg.CATEGORY + f" AS category, {family} FROM ("
                 "SELECT r.product_id AS pid, MAX(r.product_code) AS code, SUM(r.qty) AS qty, "
                 "SUM(r.qty * r.quoted_unit_price_inr) AS value, MAX(r.quoted_unit_price_inr) AS price, "
                 "MAX(r.status) AS status, MAX(r.lost_reason) AS lost, COUNT(*) AS line_count, "
                 "SUM(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 END) AS won, COUNT(*) OVER () AS total, "
                 f"MAX(r.so_number) AS so FROM sim_rfqs r WHERE {where} GROUP BY r.product_id "
                 "ORDER BY 4 DESC, 1 LIMIT %s OFFSET %s) x LEFT JOIN dim_products p ON p.product_id = x.pid "
                 f"{join}ORDER BY x.value DESC, x.pid", [*params, *_page(ch, member)], ch.limit)
    one_rfq = "rfq" in ch
    cards = []
    for row in rows:
        (pid, code, qty, value, price, status, lost, lines, won, _, so, dim_code, category, *fam) = row
        try:
            node = dict(kg._path_nodes([("product", pid)])[0])
        except kg.NotFound:
            continue
        stats = {"qty": qty, "value": value, "price": price, "status": status, "lost": lost, "so": so,
                 "lines": lines, "won": won}
        if one_rfq:  # the RFQ's line: its quantity, price and status
            status = f"Lost ({lost})" if status == "Lost" and lost else str(status or "-")
            node["sub"] = " · ".join(p for p in (str(code or ""), f"qty {_qty(qty)}",
                                                 f"quoted {_short(price)} each" if price else "", status) if p)
            node["status"] = status
        else:  # every RFQ line of the steps present
            node["sub"] = " · ".join(p for p in (str(code or ""), _plural(int(lines or 0), "RFQ line"),
                                                 f"{int(won or 0)} won", f"{_short(value)} quoted" if value else "")
                                     if p)
        _bom_flag(node, code)
        node["facts"] = product_facts(graph_bom.clean_code(dim_code) or "", category, _family_text(*fam), stats,
                                      one_rfq, node.get("has_bom"))
        extra = {"quantity": _num(qty)}
        if value:
            extra["amount"] = round(_num(value), 2)
        cards.append((node, extra))
    if not cards and member is None and not _filtered(ch):
        raise _no_bom_products(_what(ch))
    return cards, int(rows[0][9] or 0) if rows else 0


def _family_sql():
    """(the family columns, the join) of a product p: sim_product_variants (family code, series, power) when it is
    generated, else NULLs."""
    if "sim_product_variants" in tables():
        return ("pv.family_code, pv.series, pv.power_kw",
                "LEFT JOIN sim_product_variants pv ON pv.product_id = p.product_id ")
    return "NULL, NULL, NULL", ""


def _family_text(family=None, series=None, power=None):
    """'TP, series CP, 0.4 kW' ('' when the product has no family row)."""
    if not family:
        return ""
    return ", ".join(p for p in (str(family), f"series {series}" if series else "",
                                 f"{_num(power):g} kW" if power is not None else "") if p)


def product_facts(code, category, family, stats, one_rfq, has_bom):
    """[{label, value, source}] of a product card / top card: code, category, family, its RFQ lines within the chain
    (stats: qty, value, price, status, lost, so, lines, won; None when the RFQs are not generated) - the RFQ's line
    on one RFQ - and its bill of materials (in force, components, BOM parts)."""
    rows = [("Product code", code, "real"), ("Category", category, "real"), ("Family", family)]
    if stats is not None:
        if one_rfq:
            status, lost, price = stats["status"], stats["lost"], stats["price"]
            rows.append(("Quantity on the RFQ", _qty(stats["qty"])))
            if price:
                rows += [("Quoted unit price", _short(price)), ("Quoted value", _short(stats["value"]))]
            rows.append(("Status", f"Lost ({lost})" if status == "Lost" and lost else status))
            if status == "Won" and stats["so"] is not None:
                rows.append(("Sales order", stats["so"], "real"))
        else:
            rows += [("RFQ lines", int(stats["lines"] or 0)), ("Won lines", int(stats["won"] or 0)),
                     ("Quoted value", _short(stats["value"]))]
    facts = _facts(*rows)
    if has_bom and code:
        facts += [_fact(f["label"], f["value"]) for f in graph_bom.facts("item", code)
                  if f["label"] in ("BOM in force", "Components")]
        facts.append(_fact("BOM parts", len(parts_of(code))))
    else:
        facts.append(_fact("Bill of materials", "None yet"))
    return facts


def _bom_flag(node, code):
    """item_type and has_bom on a product card (the BOM not generated: has_bom False)."""
    if not graph_bom.ready():
        node["has_bom"] = False
        return
    clean = graph_bom.clean_code(code)
    ix = graph_bom.index()
    node["has_bom"] = bool(clean and clean in ix["product_of_code"] and ix["children"].get(clean))
    if node["has_bom"]:
        node["item_type"] = graph_bom.item_type(clean) or graph_bom.FINISHED


def _no_bom_reason(ch):
    covered = {name for name, _ in bom_categories()}
    code, category = ch.get("product_code") or "This product", ch.get("product_category") or ""
    text = coverage_text() + " "
    if category and category not in covered:
        text += f"{category} products have no BOM yet, so {code} has none."
    else:
        text += f"{code} ({category or 'no category'}) has no BOM yet."
    return Reason("No BOM for this product", text)


def parts_of(code):
    """{part code: (qty per pump, [the subassemblies it sits in])} below a finished product: machined components,
    purchased parts and raw stock used as it is; subassemblies walked through, consumables left out."""
    ix = graph_bom.index()
    items, children = ix["data"]["item"], ix["children"]
    qty, via = defaultdict(float), defaultdict(list)

    def walk(parent, mult, inside, seen):
        for child, per in sorted(children.get(parent, {}).items()):
            if child in seen:  # a loop in generated data never recurses forever
                continue
            kind = (items.get(child) or {}).get("item_type") or ""
            if kind == CONSUMABLE:
                continue
            if kind not in PART_TYPES and children.get(child):  # a subassembly: walk through it
                walk(child, mult * float(per or 0), inside + [child], seen | {child})
                continue
            qty[child] += mult * float(per or 0)
            if inside and inside[-1] not in via[child]:
                via[child].append(inside[-1])
    walk(code, 1.0, [], {code})
    return {c: (qty[c], via[c]) for c in qty}


def _rank(code):
    kind = graph_bom.item_type(code)
    return (PART_TYPES.index(kind) if kind in PART_TYPES else len(PART_TYPES), code)


def band_bom_parts(ch, member=None):
    if not graph_bom.ready():
        raise Reason("No bill of materials", graph_bom.NOT_READY_NOTE)
    code = ch.get("product_code")
    if not code or not graph_bom.index()["children"].get(code):
        raise _no_bom_reason(ch)
    parts = parts_of(code)
    ix = graph_bom.index()
    cards = []
    for part in sorted(parts, key=_rank):
        if member is not None and part != member:
            continue
        per, inside = parts[part]
        node = kg._item_node(part)
        item = ix["data"]["item"].get(part) or {}
        node["sub"] = " · ".join(p for p in (part, node["type_name"], f"{per:g} per pump", item.get("supply_policy"),
                                             f"in {', '.join(inside)}" if inside else "") if p)
        node["qty_per_pump"] = round(per, 4)
        node["facts"] = item_facts(part, (per, inside))
        cards.append((node, {"qty_per": round(per, 4), "qty_text": f"{per:g} per pump"}))
    total = len(parts)
    return cards, total


def item_facts(code, per_pump=None):
    """[{label, value, source}] of a BOM item (a BOM part / raw material card and its top card): graph_bom's facts,
    per_pump = (qty per pump, [the subassemblies it sits in]) under the product of the chain, its supplier(s) and
    planned lead time (sim_item_planning) - read from the BOM index, no query."""
    facts = [_fact(f["label"], f["value"]) for f in graph_bom.facts("item", code)]
    rows = []
    if per_pump is not None:
        per, inside = per_pump
        rows += [("Quantity per pump", f"{per:g}"), ("Sits in", ", ".join(inside))]
    ix = graph_bom.index()
    rows.append(("Supplier", ", ".join(graph_bom.supplier_label(sid)[0] for sid in ix["suppliers"].get(code, ()))))
    plan = (ix["data"].get("plan") or {}).get(code) or {}
    rows.append(("Lead time", _lead_text(plan)))
    return facts + _facts(*rows)


def _lead_text(plan):
    """'21 days (Item master)' ('' when the planning row has no lead time)."""
    days = plan.get("lead_time_days")
    if days is None:
        return ""
    source = graph_lifecycle.plain_text(plan.get("lead_time_source"))
    return f"{_plural(int(_num(days)), 'day')}" + (f" ({source})" if source else "")


def supplier_facts(sid, part=None):
    """[{label, value, source}] of a supplier card / top card: graph_bom's facts and, for the part of the chain it
    supplies, that part's planned lead time."""
    facts = [_fact(f["label"], f["value"]) for f in graph_bom.facts("supplier", sid)]
    plan = (graph_bom.index()["data"].get("plan") or {}).get(part) or {} if part else {}
    if plan.get("supplier_id") == sid:
        facts += _facts((f"Lead time for {part}", _lead_text(plan)))
    return facts


def _raw_children(code):
    ix = graph_bom.index()
    return sorted((child, per) for child, per in ix["children"].get(code, {}).items()
                  if graph_bom.item_type(child) == RAW)


def part_band(code):
    """RAW_MATERIAL (a machined component with raw stock below it) or SUPPLIER."""
    return "RAW_MATERIAL" if graph_bom.item_type(code) == MACHINED and _raw_children(code) else "SUPPLIER"


def band_raw_or_supplier(ch, member=None):
    code = ch["part"]
    ix = graph_bom.index()
    if ch["part_band"] == "RAW_MATERIAL":
        cards = []
        for child, per in _raw_children(code):
            if member is not None and ("item", child) != member:
                continue
            node = kg._item_node(child)
            item = ix["data"]["item"].get(child) or {}
            # 23-Dec (owner): a raw material's card holds only its own code and name, never the part made from it
            node["sub"] = " · ".join(p for p in (child, node["type_name"], f"{float(per):g} per part", item.get("supply_policy")) if p)
            node["facts"] = item_facts(child)
            cards.append((node, {"qty_per": round(float(per), 4), "qty_text": f"{float(per):g} per part"}))
        return cards, len(cards)
    sids = list(ix["suppliers"].get(code, ()))
    if not sids and member is None:
        raise Reason("No supplier in the BOM", f"No supplier or subcontractor is planned for {code} in the bill of "
                                               "materials.")
    cards = [(kg._supplier_node(sid), {}) for sid in sids if member is None or ("supplier", sid) == member]
    for node, _ in cards:
        node["facts"] = supplier_facts(node["key"], code)
    return cards, len(sids)


# ------------------------------------------------------------------ stages 7-10: the orders, shipments, service
def _need_production():
    found = tables()
    missing = [t for t in PRODUCTION if t not in found]
    if missing:
        raise Reason("No production records", "The production and shipment records are not loaded yet.")


def _simulated_pumps():
    """How many finished products have simulated production orders (18-Dec: every sold product)."""
    return kg._cached(("guided", "pumps"), lambda: int(_rows(
        "SELECT COUNT(DISTINCT o.item_code) FROM sim_production_orders o WHERE o.order_level = 'Finished product'",
        [], 1)[0][0] or 0))


def _product_built(code):
    """Reason when the product has no simulated production order."""
    built = _rows("SELECT COUNT(*) FROM sim_production_orders o WHERE o.order_level = 'Finished product' "
                  "AND o.item_code = %s", [code], 1)[0][0]
    if not int(built or 0):
        raise Reason("No production records", "Production, shipment and service records exist for "
                                              f"{_plural(_simulated_pumps(), 'finished product')} only; {code} is "
                                              "not one of them.")


def _order_line(ch):
    """The finished pump orders of the Won RFQ line's order: Reason when the RFQ has no order or no simulated
    production."""
    rfq = graph_lifecycle.record("rfq", ch["rfq"]) or {}
    status = str(rfq.get("status") or "")
    if status != "Won":
        why = {"Lost": f"was Lost ({rfq.get('lost_reason')})" if rfq.get("lost_reason") else "was Lost",
               "Open": "is still Open (not decided yet)", "No quote": "got No quote"}.get(status, f"is {status or '-'}")
        raise Reason("No order for this RFQ", f"This RFQ {why}: there is no sales order, so no production or shipment.")
    _need_production()
    key = ("guided", "tops", ch["rfq"], str(ch["product"]))
    tops = kg._cached(key, lambda: [str(r[0]) for r in _rows(
        f"SELECT DISTINCT s.order_no FROM sim_serials s WHERE s.serial_no IN ({ORDER_SERIALS}) ORDER BY 1",
        [ch["rfq"], ch["product"]], 100)])
    if tops:
        return tops
    raise _no_pump(ch, rfq)


def _no_pump(ch, rfq):
    """18-Dec: the Reason a Won RFQ line reaches no pump, in this order: its order line has no real invoice line yet;
    the product has no production records; it was invoiced from stock made before the production records start (only
    allocations without a serial); else no serial was allocated to it."""
    code = ch.get("product_code") or ""
    line = _rows("SELECT r.so_number, r.decision_date, r.customer_id, r.product_code FROM sim_rfqs r "
                 "WHERE r.rfq_no = %s AND r.product_id = %s", [ch["rfq"], ch["product"]], 1)
    so, placed, customer, line_code = line[0] if line else (rfq.get("so_number"), None, None, code)
    if so is not None and placed is not None:
        lines, day = _rows("SELECT COUNT(*), MIN(CASE WHEN f.product_id = %s THEN f.invoice_date END) "
                           "FROM fact_invoice_lines f WHERE f.so_number = %s AND f.so_date = %s AND f.customer_id = %s "
                           "AND f.document_type = 'INVOICE'", [ch["product"], so, placed, customer], 1)[0]
        if day is None:
            text = (LINE_NOT_INVOICED if int(lines or 0) else NOT_INVOICED).format(so=so, day=_day(placed), code=code)
            raise Reason("Not invoiced yet", text)
    _product_built(code)
    if so is not None and placed is not None:
        stock = _rows("SELECT MIN(f.invoice_date) FROM fact_invoice_lines f JOIN sim_serial_allocations a "
                      "ON a.invoice_line_id = f.invoice_line_id WHERE f.so_number = %s AND f.so_date = %s "
                      "AND a.so_number = %s AND a.so_date = %s AND a.customer_id = %s AND a.product_code = %s "
                      "AND a.serial_no IS NULL", [so, placed, so, placed, customer, line_code], 1)
        if stock and stock[0][0] is not None:
            raise Reason("Shipped from older stock", FROM_STOCK.format(so=so, day=_day(stock[0][0])))
    return Reason("No pump allocated to this order", NO_ALLOCATION.format(code=code, so=so))


def _trees(ch):
    """([conditions], params) on sim_production_orders o: the order trees of the steps present - this customer's
    order line (an RFQ), else the product's finished orders (narrowed to a sales person's pumps), else all."""
    if "rfq" in ch and "product" in ch:
        tops = _order_line(ch)
        return [f"o.top_order_no IN ({_marks(tops)})"], list(tops)
    _need_production()
    if "product" not in ch:
        return [], []
    _product_built(ch.get("product_code") or "")
    sql = ("o.top_order_no IN (SELECT t.order_no FROM sim_production_orders t WHERE t.order_level = 'Finished product' "
           "AND t.item_code = %s")
    params = [ch.get("product_code") or ""]
    if "sales_person" in ch:  # only the pumps shipped on that sales person's invoice lines
        sql += (" AND t.order_no IN (SELECT s.order_no FROM sim_serials s JOIN sim_serial_allocations a "
                f"ON a.serial_no = s.serial_no WHERE {BY_PERSON})")
        params.append(ch["sales_person"])
    return [sql + ")"], params


def _uses(items):
    """(condition, params) of the orders that use any of the items."""
    if "sim_order_requirements" in tables():
        return (f"o.order_no IN (SELECT q.order_no FROM sim_order_requirements q WHERE q.component_item_code IN "
                f"({_marks(items)}))", list(items))
    parents = sorted({p for item in items for p in graph_bom.index()["parents"].get(item, {})})
    if not parents:  # no order requirements and no BOM parent: nothing uses them
        return "1 = 0", []
    return f"o.item_code IN ({_marks(parents)})", parents


def _part_cond(ch):
    """(condition, params, how) of the orders of stage 7: they make the machined part, or use the bought part, the
    raw material or the supplier's items."""
    if "part" in ch:
        part = ch["part"]
        if graph_bom.item_type(part) == MACHINED:
            return "o.item_code = %s", [part], f"make {part}"
        return (*_uses([part]), f"use {part}")
    kind, key = ch["raw"]
    if kind == "item":
        return (*_uses([key]), f"use {key}")
    items = sorted(graph_bom.index()["supplies"].get(key, ()))
    if not items:
        raise Reason("No production order for this supplier", f"{key} supplies no item of the bill of "
                                                              "materials.")
    return (*_uses(items), f"use an item of {key}")


def _plan_rows(conds, params, material, limit, order="o.planned_start, o.order_no", offset=0):
    """The production orders (every level) that match, with the material requirement / issue of `material`."""
    found = tables()
    required = ("(SELECT SUM(q.required_qty) FROM sim_order_requirements q WHERE q.order_no = o.order_no "
                "AND q.component_item_code = %s)" if material and "sim_order_requirements" in found else "NULL")
    issued = ("(SELECT SUM(i.qty) FROM sim_material_issues i WHERE i.order_no = o.order_no AND i.item_code = %s)"
              if material and "sim_material_issues" in found else "NULL")
    head = [material] * ((required != "NULL") + (issued != "NULL"))
    sql = (f"SELECT {PLAN_COLUMNS}, {required}, {issued}, COUNT(*) OVER () FROM sim_production_orders o "
           f"WHERE {' AND '.join(conds) or '1 = 1'} ORDER BY {order} LIMIT %s OFFSET %s")
    return [dict(zip(PLAN_NAMES, row)) for row in _rows(sql, [*head, *params, limit, offset], limit)]


def plan_node(row, view, material=None):
    """A production order card: view 'pre_plan' (its planned figures in the sub) or 'actual'; plan_facts planned vs
    actual side by side."""
    level, item = row.get("order_level") or "", row.get("item_code") or ""
    finish = graph_lifecycle._finish_text(row.get("planned_finish"), row.get("actual_finish"))
    if view == "pre_plan":
        tail = (f"planned {_qty(row.get('planned_qty'))}",
                f"{_day(row.get('planned_start')) or '-'} to {_day(row.get('planned_finish')) or '-'}")
    else:
        tail = (f"made {_qty(row.get('good_qty'))}", f"scrap {_qty(row.get('scrap_qty'))}",
                f"finished {_day(row.get('actual_finish')) or '-'}", finish)
    node = _sim(kg._node("plan", row["k"], row["k"], " · ".join(p for p in (graph_bom.type_words(level), item, *tail) if p)))
    # 23-Dec: the same order twice in the chain - as planned, then what was made: each card says which one it is
    node.update(view=view, type_name="Planned build" if view == "pre_plan" else "Actual build", order_level=level, item_code=item, top_order_no=row.get("top_order_no") or "",
                parent_order_no=row.get("parent_order_no") or "")
    facts = [{"label": "Quantity", "planned": _qty(row.get("planned_qty")), "actual": _qty(row.get("good_qty"))},
             {"label": "Scrap", "planned": "-", "actual": _qty(row.get("scrap_qty"))},
             {"label": "Start", "planned": _day(row.get("planned_start")) or "-",
              "actual": _day(row.get("actual_start")) or "-"},
             {"label": "Finish", "planned": _day(row.get("planned_finish")) or "-",
              "actual": _day(row.get("actual_finish")) or "-"},
             {"label": "Finish vs plan", "planned": "-", "actual": finish or "-"}]
    if material and (row.get("required_qty") is not None or row.get("issued_qty") is not None):
        facts.append({"label": f"Material {material}",
                      "planned": _qty(row["required_qty"]) if row.get("required_qty") is not None else "-",
                      "actual": _qty(row["issued_qty"]) if row.get("issued_qty") is not None else "-"})
    if row.get("planned_material_cost") is not None or row.get("actual_material_cost") is not None:
        facts.append({"label": "Material cost",
                      "planned": _short(row["planned_material_cost"]) if row.get("planned_material_cost") is not None
                      else "-",
                      "actual": _short(row["actual_material_cost"]) if row.get("actual_material_cost") is not None
                      else "-"})
    node["plan_facts"] = facts
    return node


def _material(ch):
    """The item the orders of stage 7 consume: the raw stock picked, else the bought part, else a supplier's only
    item (None: no one material, e.g. a plan start)."""
    if "raw" in ch:
        kind, key = ch["raw"]
        if kind == "item":
            return key
        if "part" in ch:
            return ch["part"]
        items = graph_bom.index()["supplies"].get(key, ()) if graph_bom.ready() else ()
        return items[0] if len(items) == 1 else None
    return ch.get("part")


def band_pre_plan(ch, member=None):
    conds, params = _trees(ch)
    trees = list(params)
    cond, more, how = _part_cond(ch)
    conds, params = [*conds, cond], [*params, *more]
    if member is not None:
        conds.append("o.order_no = %s")
        params.append(member)
    more, args = _search(ch, ["o.order_no", "o.item_code"], member)
    conds, params = conds + more, params + args
    one_line = "rfq" in ch
    order = "o.planned_start, o.order_no" if one_line else "o.planned_start DESC, o.order_no"
    material = _material(ch)
    rows = _plan_rows(conds, params, material, ch.limit, order, _page(ch, member)[1])
    if not rows and member is None and not _filtered(ch):
        if one_line:
            raise Reason("No production order for this part",
                         f"The production orders of this customer's order ({', '.join(trees)}) do not {how}.")
        within = f" of {ch['product_code']}" if "product" in ch else ""
        raise Reason("No production orders for this part",
                     f"Production records exist for {_plural(_simulated_pumps(), 'finished product')} only; no "
                     f"production order{within} in those records does {how}.")
    cards = []
    for row in rows:
        node = plan_node(row, "pre_plan", material)
        node["facts"] = plan_facts(row, 8, material)
        cards.append((node, {"qty_text": f"planned {_qty(row['planned_qty'])}"}))
    return cards, int(rows[0]["total"] or 0) if rows else 0


def order_chain(order_no, material=None):
    """[row] of the order and its parents up to the finished pump order (one read of its order tree)."""
    rows = _plan_rows(["o.top_order_no = (SELECT t.top_order_no FROM sim_production_orders t WHERE t.order_no = %s)"],
                      [order_no], material, 200, "o.order_no")
    by = {row["k"]: row for row in rows}
    chain, seen, at = [], set(), order_no
    while at and at in by and at not in seen:
        seen.add(at)
        chain.append(by[at])
        at = by[at].get("parent_order_no")
    return chain


def band_actual(ch, member=None):
    chain = order_chain(ch["pre"]["k"], _material(ch))
    cards = []
    for i, row in enumerate(chain):
        if member is not None and row["k"] != member:
            continue
        node = plan_node(row, "actual", _material(ch) if i == 0 else None)
        node["id"] = f"{ACTUAL_ID}:{row['k']}"  # 19-Dec: its own node - never a self-link from the pre-plan card
        node["same_as_top"] = i == 0  # the picked pre-plan order itself, seen as actual
        node["facts"] = plan_facts(row, 9, _material(ch))
        cards.append((node, {"qty_text": f"made {_qty(row['good_qty'])}"}))
    return cards, len(chain)


def _alloc(ch):
    """(the FROM ... WHERE of the allocations within the steps present, params, the finished pump order or '')."""
    if "rfq" in ch and "product" in ch:
        sql, params = ORDER_ALLOC, [ch["rfq"], ch["product"]]
    else:
        sql, params = "sim_serial_allocations a WHERE a.serial_no IS NOT NULL", []
        if "customer" in ch:
            sql += " AND a.customer_id = %s"
            params.append(ch["customer"])
        if "sales_person" in ch:
            sql += f" AND {BY_PERSON}"
            params.append(ch["sales_person"])
    top = ""
    if "actual" in ch:
        top = ch["actual"].get("top_order_no") or ch["actual"]["k"]
        sql += " AND a.serial_no IN (SELECT s.serial_no FROM sim_serials s WHERE s.order_no = %s)"
        params.append(top)
    return sql, params, top


def _pumps_label(ch):
    return "Pumps of this order" if "rfq" in ch else "Pumps of this order tree"


def _pumps_text(n, ch, top):
    pumps = _plural(n, "pump")
    return f"{pumps} of this order" if "rfq" in ch else f"{pumps} of order {top}" if top else pumps


def band_shipments(ch, member=None):
    _need_production()
    alloc, params, top = _alloc(ch)
    units = {str(k): int(n or 0) for k, n in _rows(
        f"SELECT a.shipment_no, COUNT(DISTINCT a.serial_no) FROM {alloc} AND a.shipment_no IS NOT NULL "
        "GROUP BY a.shipment_no", params, 500)}
    if not units and member is None and not _filtered(ch):
        pumps = int(_rows(f"SELECT COUNT(DISTINCT a.serial_no) FROM {alloc}", params, 1)[0][0] or 0)
        where = "allocated to this order line" if "rfq" in ch else "allocated to a sale"
        raise Reason("No shipment yet", f"None of the {_plural(pumps, 'pump')} of order {top} {where} has shipped "
                                        "yet.")
    if "sim_shipments" not in tables():
        raise Reason("No shipment records", "The shipments are not loaded yet.")
    more, args = _search(ch, ["sh.shipment_no", "sh.invoice_number"], member)
    skip = _page(ch, member)[1]
    rows = graph_lifecycle._cards(
        "shipment", [f"sh.shipment_no IN (SELECT a.shipment_no FROM {alloc})", *more], [*params, *args],
        skip + ch.limit, member=member)
    total = int(rows[0]["total"] or 0) if rows else 0
    cards = []
    for row in rows[skip:]:
        node = graph_lifecycle.card_node("shipment", row)
        n = units.get(row["k"], 0)
        node["order_units"] = n
        node["facts"] = graph_lifecycle.record_facts("shipment", row) + _facts((_pumps_label(ch), n))
        cards.append((node, {"qty_text": _pumps_text(n, ch, top)}))
    return cards, total


def _when(value):
    """A date or a moment as a datetime (to put the visits, tickets and claims in one newest-first list)."""
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime.combine(value, datetime.time())
    return datetime.datetime.min


def _after_sale_kinds():
    """The SERVICE band's card types whose tables are generated (the visits are optional: without them the band is
    the tickets and claims, as before 18-Dec)."""
    found = tables()
    return [kind for kind in AFTER_SALE if graph_lifecycle.MAIN[kind] in found]


def _service_units(ch, shipment):
    """(the FROM ... WHERE of the allocations of the shipment within the chain, params, the finished pump order)."""
    alloc, params, top = _alloc(ch)
    return alloc + " AND a.shipment_no = %s", [*params, shipment], top


def band_service(ch, member=None):
    """18-Dec: the after-sale records of the shipment's pumps within the chain - service visits, service tickets and
    warranty claims, newest first across the three (paged together); a visit's link is VISITED."""
    kinds = _after_sale_kinds()
    if "sim_serial_allocations" not in tables() or not kinds:
        raise Reason("No service records", "The service visits, tickets and warranty claims are not loaded yet.")
    alloc, params, top = _service_units(ch, ch["shipment"])
    serials = f"SELECT a.serial_no FROM {alloc}"
    found = []
    totals = 0
    for kind in kinds:
        letter = graph_lifecycle.CARDS[kind][0].split()[-1]
        key = None
        if member is not None:
            if member[0] != kind:
                continue
            key = member[1]
        conds, args = [f"{letter}.serial_no IN ({serials})"], list(params)
        if kind == "visit":  # the visits of this shipment (its index), of the chain's pumps
            conds.insert(0, "v.shipment_no = %s")
            args.insert(0, ch["shipment"])
        more, extra = _search(ch, KEY_COLUMNS[kind], member)
        rows = graph_lifecycle._cards(kind, conds + more, args + extra, _page(ch, member)[1] + ch.limit, member=key)
        for row in rows:
            node = graph_lifecycle.card_node(kind, row)
            node["facts"] = graph_lifecycle.record_facts(kind, row)
            edge = {"amount": node["amount"]} if node["amount"] is not None else {}
            if kind == "visit":
                edge["link"] = "VISITED"
            found.append((_when(row.get(WHEN[kind])), AFTER_SALE.index(kind), node, edge))
        totals += int(rows[0]["total"] or 0) if rows else 0
    found.sort(key=lambda one: (one[1], one[2]["key"]))       # same moment: visit, ticket, claim; by number
    found.sort(key=lambda one: one[0], reverse=True)          # newest first (stable: the order above stays)
    cards = [(node, edge) for _, _, node, edge in found]
    if member is None:  # one list, newest first - paged together
        cards = cards[ch.offset:ch.offset + ch.limit]
    if not cards and member is None and not _filtered(ch):
        shipment = graph_lifecycle.record("shipment", ch["shipment"]) or {}
        if shipment.get("status") != "Delivered" or not shipment.get("delivered_at"):
            raise Reason("In transit", IN_TRANSIT.format(no=ch["shipment"], day=_day(shipment.get("shipped_at")) or "-"))
        pumps = int(_rows(f"SELECT COUNT(DISTINCT a.serial_no) FROM {alloc}", params, 1)[0][0] or 0)
        whose = " of this order" if "rfq" in ch else f" of order {top}" if top else ""
        what = ("a service visit, service ticket or warranty claim" if "visit" in kinds
                else "a service ticket or warranty claim")
        raise Reason("No service on these pumps", f"None of the {_plural(pumps, 'pump')}{whose} in this shipment has "
                                                  f"{what}.")
    return cards, totals


# ------------------------------------------------------------------ 18-Dec: every band card carries its facts
# One click on a card shows its facts, a double click goes inside: a card's facts are the facts its top card shows (the
# same builders, labels and sources), or their first part where the top card reads more (a customer's shipments and
# service, a shipment's warranty and service). Most bands build them from their own rows (no query); the bands below
# read what their rows lack with ONE grouped query for the cards of the page (by their keys), never one per card.
def rfq_extra_facts(sales_person, full_chain):
    """The RFQ facts after its record: the sales person (name) and whether it reached a delivered pump with service."""
    return _facts(("Sales person", sales_person, "real"), ("Full chain", "Yes" if full_chain else "No"))


def _person_name(sid):
    """The sales person's name (dim_sales_people; '' for none / Unknown)."""
    if sid in (None, "", -1):
        return ""
    try:
        return kg._step_info("sales_person", int(sid))[0]
    except (kg.NotFound, TypeError, ValueError):
        return ""


def _rfq_card_facts(ch, nodes):
    """The RFQS cards: each RFQ's record (all its lines, as its top card) and its sales person's name - one query."""
    keys = [node["key"] for node in nodes]
    columns = ", ".join(f"{expr} AS {name}" for expr, name in graph_lifecycle.CARDS["rfq"][4])
    names = [name for _, name in graph_lifecycle.CARDS["rfq"][4]] + ["sales_person"]
    rows = _rows(f"SELECT x.*, sp.sales_person_name FROM (SELECT {columns} FROM sim_rfqs r WHERE r.rfq_no IN "
                 f"({_marks(keys)}) GROUP BY r.rfq_no) x LEFT JOIN dim_sales_people sp "
                 "ON sp.sales_person_id = x.sales_person_id AND sp.sales_person_id <> -1", keys, len(keys))
    found = {str(row[0]): dict(zip(names, row)) for row in rows}
    for node in nodes:
        row = found.get(node["key"])
        if row:
            node["facts"] = (graph_lifecycle.record_facts("rfq", row)
                             + rfq_extra_facts(row["sales_person"], node.get("full_chain")))


def _customer_card_facts(ch, nodes):
    """The CUSTOMERS cards: their RFQ numbers and payments (graph_lifecycle.sales_facts' first facts) - one query."""
    keys = [int(node["key"]) for node in nodes]
    found, parts, params = tables(), [], []
    if "sim_rfqs" in found:
        parts.append(f"SELECT 'rfq', r.customer_id, {graph_lifecycle.RFQ_STATS}, NULL, NULL, NULL, NULL FROM sim_rfqs r "
                     f"WHERE r.customer_id IN ({_marks(keys)}) GROUP BY r.customer_id, r.status")
        params += keys
    if graph_lifecycle.PAYMENTS in found:
        parts.append(f"SELECT 'pay', p.customer_id, NULL, {graph_lifecycle.PAYMENT_STATS} FROM sim_customer_payments p "
                     f"WHERE p.customer_id IN ({_marks(keys)}) GROUP BY p.customer_id")
        params += keys
    if not parts:
        return
    rfqs, pays = defaultdict(list), {}
    for tag, cid, *rest in _rows(" UNION ALL ".join(parts), params, 20 * len(keys)):
        if tag == "rfq":
            rfqs[int(cid)].append(rest[:4])
        else:
            pays[int(cid)] = rest[1:]
    for node, cid in zip(nodes, keys):
        more = graph_lifecycle.rfq_stat_facts(rfqs[cid]) if "sim_rfqs" in found else []
        if graph_lifecycle.PAYMENTS in found:
            more += graph_lifecycle.payment_facts(pays.get(cid, graph_lifecycle.NO_PAYMENTS))
        node["facts"] = node.get("facts", []) + more


PAYMENT_COLUMNS = "p.status, p.days_late, p.invoice_amount_inr, p.paid_amount_inr, p.due_date, p.paid_date"


def payment_fact(pay):
    """The 'Invoice payment' fact of a shipment (pay: its PAYMENT_COLUMNS row, None for no payment record)."""
    return _fact("Invoice payment", payment_text(pay) if pay else "No payment record for this invoice")


def _shipment_card_facts(ch, nodes):
    """The SHIPMENTS cards: after their record and pumps, the invoice payment (after_sale_facts' first fact) - one
    query by the invoices of the page."""
    if graph_lifecycle.PAYMENTS not in tables():
        return
    invoices = {}
    for node in nodes:
        invoice = next((f["value"] for f in node.get("facts", ()) if f["label"] == "Invoice"), None)
        if invoice:
            invoices[node["id"]] = invoice
    keys = sorted(set(invoices.values()))
    if not keys:
        return
    pays = {str(row[0]): row[1:] for row in _rows(
        f"SELECT p.invoice_number, {PAYMENT_COLUMNS} FROM sim_customer_payments p "
        f"WHERE p.invoice_number IN ({_marks(keys)})", keys, len(keys))}
    for node in nodes:
        if node["id"] in invoices:
            node["facts"] = node.get("facts", []) + [payment_fact(pays.get(invoices[node["id"]]))]


CARD_FACTS = {"CUSTOMERS": _customer_card_facts, "RFQS": _rfq_card_facts, "SHIPMENTS": _shipment_card_facts}


BAND_OF = {"CUSTOMERS": band_customers, "RFQS": band_rfqs, "QUOTED_BY": band_quoted_by,
           "CATEGORIES": band_categories, "PRODUCTS": band_products, "BOM_PARTS": band_bom_parts,
           "RAW_MATERIAL": band_raw_or_supplier, "SUPPLIER": band_raw_or_supplier, "PRE_PLAN": band_pre_plan,
           "ACTUAL": band_actual, "SHIPMENTS": band_shipments, "SERVICE": band_service}


# ------------------------------------------------------------------ the steps: known (404), linked (400), their card
def _known(kind, key):
    """The step's own card, NotFound for a key that is not in the data (before the link is checked)."""
    if kind in ("customer", "sales_person", "product", "state", "sale_type"):
        return dict(kg._path_nodes([(kind, key)])[0])
    if kind == "category":
        label, sub = kg._step_info("category", key)
        return kg._node("category", label, label, sub)
    if kind in ("rfq", "shipment", "ticket", "claim", "visit"):
        graph_lifecycle.check_known(kind, key)
        return _sim(graph_lifecycle.step_node(kind, key))
    if kind in ("item", "supplier"):
        if not graph_bom.ready():
            raise kg.NotFound(f"{graph_bom.NOT_READY_NOTE.split(', so')[0]}, so {kind} {key} cannot be shown.")
        if not graph_bom.known(kind, key):
            raise kg.NotFound(f"No {kind} {key} in the bill of materials.")
        return kg._item_node(key) if kind == "item" else kg._supplier_node(key)
    # a production order (any level)
    if "sim_production_orders" not in tables():
        raise kg.NotFound(f"The production orders are not loaded yet, so production order {key} cannot be shown.")
    rows = _plan_rows(["o.order_no = %s"], [key], None, 1)
    if not rows:
        raise kg.NotFound(f"No production order {key} in the production records.")
    return plan_node(rows[0], "pre_plan")


def _band_name(stage, ch):
    """The band under a step of this stage (0 = the state / sale type filter)."""
    if stage == 0:
        return "CUSTOMERS"
    band = STAGES[stage - 1][3]
    return ch["part_band"] if band == "RAW_MATERIAL" else band


def _link(stage, ch, prev, kind, key):
    """The card kind:key in the band under the step before (of that stage), else BadRequest (only related
    information)."""
    band = _band_name(stage, ch)
    member = (kind, key) if band in ("RAW_MATERIAL", "SUPPLIER", "SERVICE") else key
    try:
        cards, _ = BAND_OF[band](ch, member=member)
    except Reason as why:
        raise kg.BadRequest(f"{NAMES[kind]} {key} does not follow {NAMES[prev[0]].lower()} {prev[1]}: {why.title} "
                            f"({why.text})") from None
    want = f"{ACTUAL_ID}:{key}" if band == "ACTUAL" else f"{kind}:{key}"  # 19-Dec: an ACTUAL card's own id
    found = [node for node, _ in cards if node["id"] == want]
    if not found:
        raise kg.BadRequest(f"{NAMES[kind]} {key} is not linked to {NAMES[prev[0]].lower()} {prev[1]} (only related "
                            "information): each lifecycle step must be a card of the band under the step before it.")
    return found[0]


def _walk(path, stages, limit):
    """(the step nodes, the chain) - every step checked: 404 unknown, 400 not linked.
    24-Dec: kept (kg._cached) per path (kg._cached), so the reply of step N checks only its own step: the steps
    before it were checked when their own reply was read (before, every step was read again on every click)."""
    key = ("guided", "walk", tuple((kind, str(k)) for kind, k in path), limit)
    nodes, values = copy.deepcopy(kg._cached(key, lambda: _walk_step(path, stages, limit)))
    ch = Chain(limit)
    ch.values = values
    return nodes, ch


def _walk_step(path, stages, limit):
    """(the step nodes, the chain's values) of the path: the steps before the last from _walk, then the last one."""
    nodes, ch = _walk(path[:-1], stages[:-1], limit) if len(path) > 1 else ([], Chain(limit))
    for i, ((kind, key), stage) in list(enumerate(zip(path, stages)))[-1:]:
        known = _known(kind, key)  # 404 first, then the link (400)
        node = known if i == 0 else _link(stages[i - 1], ch, path[i - 1], kind, key)
        if kind in ("customer",) + FILTERS:
            node = known  # its own row (the band card carries the band's numbers)
        if kind in FILTERS:
            ch.set(filter=(kind, known["key"]))
        elif kind == "customer":
            ch.set(customer=key)
        elif kind == "rfq":
            if "full_chain" not in node:  # an RFQ start (not a band card): its own flag (18-Dec)
                node = {**node, "full_chain": rfq_full_chain(key)}
            ch.set(rfq=key)
            if "customer" not in ch:  # an RFQ start: its own customer is the context
                ch.set(customer=(graph_lifecycle.record("rfq", key) or {}).get("customer_id"))
        elif kind == "sales_person":
            ch.set(sales_person=key)
        elif kind == "category":
            ch.set(category=key)
        elif kind == "product":
            family, join = _family_sql()
            info = _rows(f"SELECT p.product_code, {kg.CATEGORY}, {family} FROM dim_products p {join}"
                         "WHERE p.product_id = %s", [key], 1)
            code, category, *fam = (info[0] if info else ("", "", None, None, None))
            ch.set(product=key, product_code=graph_bom.clean_code(code) or "", product_category=category or "",
                   product_family=_family_text(*fam))
            if i == 0:
                _bom_flag(node, code)
        elif stage == 6:
            ch.set(part=key, part_band=part_band(key))
        elif stage == 7:
            ch.set(raw=(kind, key))
        elif stage == 8:
            ch.set(pre=_order_row(key, _material(ch)))
        elif stage == 9:
            ch.set(actual=_order_row(key, _material(ch)))
        elif kind == "shipment":
            ch.set(shipment=key)
        nodes.append(node)
    return nodes, ch.values


def _order_row(order_no, material):
    rows = _plan_rows(["o.order_no = %s"], [order_no], material, 1)
    return rows[0]


# ------------------------------------------------------------------ the facts of the top card
def top_facts(stage, kind, key, node, ch):
    """[{label, value, source}] of the top card (source real / simulated / planned)."""
    facts = []

    def add(label, value, source="simulated"):
        if value not in (None, ""):
            facts.append(_fact(label, value, source))
    if kind in FILTERS:
        cond = kg.NODE_FILTER[kind]
        customers, amount = _rows(
            "SELECT COUNT(DISTINCT f.customer_id), SUM(f.net_taxable_value) FROM fact_invoice_lines f "
            f"JOIN dim_customers cu ON cu.customer_id = f.customer_id WHERE {cond} AND f.customer_id <> -1 "
            "AND f.invoice_date <= CURDATE()", [ch["filter"][1]], 1)[0]
        add(NAMES[kind], node["label"], "real")
        add("Customers", f"{int(customers or 0):,}", "real")
        add("Net sales", _short(amount), "real")
        if kind == "sale_type":
            add("Note", graph_lifecycle.NO_SALE_TYPE_NOTE)
    elif kind == "customer":
        add("Customer", node["label"], "real")
        add("Place", node["sub"], "real")
        facts += graph_lifecycle.sales_facts([("customer", key)], 0)
    elif kind == "rfq":
        row = graph_lifecycle.record("rfq", key) or {}
        facts += graph_lifecycle.record_facts("rfq", row)
        facts += rfq_extra_facts(_person_name(row.get("sales_person_id")), node.get("full_chain"))
    elif kind in ("sales_person", "category"):
        stats = []
        if "sim_rfqs" in tables():
            try:
                where, params = _lines(ch)
                stats = _rows(f"SELECT {LINE_STATS} FROM sim_rfqs r WHERE {where}", params, 1)[0]
            except Reason:
                pass
        facts += lines_facts(kind, node, stats, "rfq" in ch)
    elif kind == "product":
        stats = None
        if "sim_rfqs" in tables():
            where, params = _lines(ch, bom=False)
            qty, value, price, status, lost, so, lines, won = _rows(
                "SELECT SUM(r.qty), SUM(r.qty * r.quoted_unit_price_inr), MAX(r.quoted_unit_price_inr), "
                "MAX(r.status), MAX(r.lost_reason), MAX(r.so_number), COUNT(*), "
                f"SUM(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 END) FROM sim_rfqs r WHERE {where}", params, 1)[0]
            stats = {"qty": qty, "value": value, "price": price, "status": status, "lost": lost, "so": so,
                     "lines": lines, "won": won}
        facts += product_facts(ch.get("product_code"), ch.get("product_category"), ch.get("product_family", ""),
                               stats, "rfq" in ch, node.get("has_bom"))
    elif kind == "item":
        per_pump = None
        if stage == 6 and "product" in ch:
            per_pump = parts_of(ch["product_code"]).get(key, (0.0, []))
        facts += item_facts(key, per_pump)
    elif kind == "supplier":
        facts += supplier_facts(key, ch.get("part"))
    elif kind == "plan":
        facts += plan_facts(ch["pre"] if stage == 8 else ch["actual"], stage, _material(ch))
    elif kind == "shipment":
        row = graph_lifecycle.record("shipment", key) or {}
        facts += graph_lifecycle.record_facts("shipment", row)
        if "actual" in ch:
            alloc, params, _ = _alloc(ch)
            pumps = _rows(f"SELECT COUNT(DISTINCT a.serial_no) FROM {alloc} AND a.shipment_no = %s", [*params, key], 1)
            add(_pumps_label(ch), int(pumps[0][0] or 0))
        facts += after_sale_facts(ch, key, row)
    else:  # a ticket / claim: its record
        facts += graph_lifecycle.record_facts(kind, graph_lifecycle.record(kind, key) or {})
    return facts


def plan_facts(row, stage, material):
    """[{label, value, source}] of a production order seen at stage 8 (pre-plan: its planned figures, source planned)
    or 9 (actual: what was made) - a PRE_PLAN / ACTUAL card and its top card (the same row, the same material)."""
    rows = [("Order", row["k"]), ("Level", graph_bom.type_words(row.get("order_level"))), ("Makes", row.get("item_code")),
            ("Finished pump order", row.get("top_order_no"))]
    if stage == 8:
        rows += [("Planned quantity", _qty(row.get("planned_qty")), "planned"),
                 ("Planned start", _day(row.get("planned_start")), "planned"),
                 ("Planned finish", _day(row.get("planned_finish")), "planned")]
        if row.get("required_qty") is not None:
            rows.append((f"Planned material {material}", _qty(row["required_qty"]), "planned"))
        if row.get("planned_material_cost") is not None:
            rows.append(("Planned material cost", _short(row["planned_material_cost"]), "planned"))
        rows.append(("Status", row.get("status")))
    else:
        rows += [("Made (good)", _qty(row.get("good_qty"))), ("Scrapped", _qty(row.get("scrap_qty"))),
                 ("Actual start", _day(row.get("actual_start"))), ("Actual finish", _day(row.get("actual_finish"))),
                 ("Finish vs plan", graph_lifecycle._finish_text(row.get("planned_finish"), row.get("actual_finish"))),
                 ("Status", row.get("status"))]
        if row.get("issued_qty") is not None:
            rows.append((f"Material {material} issued", _qty(row["issued_qty"])))
        if row.get("actual_material_cost") is not None:
            rows.append(("Actual material cost", _short(row["actual_material_cost"])))
    return _facts(*rows)


# ------------------------------------------------------------------ 18-Dec: the end of the chain is never empty
def _add_months(day, months):
    """The same day `months` later (the month's last day when it is shorter) - the generator's rule."""
    y, m = divmod(day.month - 1 + months, 12)
    y, m = day.year + y, m + 1
    return datetime.date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def _as_date(value):
    return value.date() if isinstance(value, datetime.datetime) else value if isinstance(value, datetime.date) else None


def payment_text(row):
    """'Paid on time (12-Jun-2025)', 'Paid late by 100 days (13-Aug-2024)', 'Outstanding INR 1.1 L (due 05-May-2024,
    40 days overdue)', 'Part paid: INR 20 K outstanding (due ...)'."""
    status, days_late, amount, paid, due, paid_on = row
    if status == "Paid on time":
        return " ".join(p for p in ("Paid on time", f"({_day(paid_on)})" if _day(paid_on) else "") if p)
    if status == "Paid late":
        late = int(_num(days_late))
        return f"Paid late by {_plural(late, 'day')}" + (f" ({_day(paid_on)})" if _day(paid_on) else "")
    owed = _num(amount) - _num(paid)
    due_day = _as_date(due)
    over = (_as_of() - due_day).days if due_day else 0
    when = f"due {_day(due_day)}" + (f", {_plural(over, 'day')} overdue" if over > 0 else "") if due_day else ""
    head = f"Part paid: {_short(owed)} outstanding" if status == "Part paid" else f"Outstanding {_short(owed)}"
    return head + (f" ({when})" if when else "")


def _warranty_months(alloc, params):
    """{product_code: warranty months} of the pumps of the allocations (sim_warranty_terms of the product's family:
    sim_product_variants, else the family whose category is the product's)."""
    codes = [str(r[0]) for r in _rows(f"SELECT DISTINCT a.product_code FROM {alloc}", params, 20) if r[0]]
    if not codes:
        return {}
    months = {}
    if "sim_product_variants" in tables():
        months.update({str(code): int(n) for code, n in _rows(
            "SELECT pv.product_code, w.warranty_months FROM sim_product_variants pv JOIN sim_warranty_terms w "
            f"ON w.family_code = pv.family_code WHERE pv.product_code IN ({_marks(codes)})", codes, 20) if n})
    rest = [code for code in codes if code not in months]
    if rest:
        months.update({str(code): int(n) for code, n in _rows(
            f"SELECT p.product_code, w.warranty_months FROM dim_products p JOIN sim_warranty_terms w "
            f"ON w.category = {kg.CATEGORY} WHERE p.product_code IN ({_marks(rest)})", rest, 20) if n})
    return months


def after_sale_facts(ch, shipment, row):
    """[{label, value, source}] of a shipment step after its delivery facts: the invoice payment, the warranty end,
    the service visits done / scheduled and the complaints of its pumps within the chain - so the end of the chain
    is never empty."""
    found = tables()
    facts = []
    if "sim_serial_allocations" not in found:
        return facts
    alloc, params, _ = _service_units(ch, shipment)
    serials = f"SELECT a.serial_no FROM {alloc}"
    if graph_lifecycle.PAYMENTS in found and row.get("invoice_number"):
        pay = _rows(f"SELECT {PAYMENT_COLUMNS} FROM sim_customer_payments p WHERE p.invoice_number = %s",
                    [row["invoice_number"]], 1)
        facts.append(payment_fact(pay[0] if pay else None))
    if "sim_warranty_terms" in found:
        months = sorted(set(_warranty_months(alloc, params).values()))
        delivered = _as_date(row.get("delivered_at"))
        if months and delivered:
            ends = []
            for n in months:
                end = _add_months(delivered, n)
                state = "in warranty" if end >= _as_of() else "ended"
                ends.append(f"{_day(end)} ({n} months from delivery, {state})")
            facts.append(_fact("Warranty ends", "; ".join(ends)))
        elif months:
            facts.append(_fact("Warranty", f"{' / '.join(str(n) for n in months)} months from delivery (not "
                                           "delivered yet)"))
    if "sim_service_visits" in found:
        done, scheduled, last, upcoming = _rows(
            "SELECT SUM(CASE WHEN v.status = 'Done' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN v.status = 'Scheduled' THEN 1 ELSE 0 END), "
            "MAX(CASE WHEN v.status = 'Done' THEN v.visit_date END), "
            "MIN(CASE WHEN v.status = 'Scheduled' THEN v.visit_date END) FROM sim_service_visits v "
            f"WHERE v.shipment_no = %s AND v.serial_no IN ({serials})", [shipment, *params], 1)[0]
        done, scheduled = int(done or 0), int(scheduled or 0)
        facts.append(_fact("Service visits", f"{done} done · {scheduled} scheduled" if done or scheduled else "None"))
        if last:
            facts.append(_fact("Last visit", _day(_as_date(last))))
        if upcoming:  # the earliest scheduled visit: past its date = overdue
            due = _as_date(upcoming)
            facts.append(_fact("Next visit" if due >= _as_of() else "Scheduled visit overdue", _day(due)))
    if "sim_service_tickets" in found:
        total, still = _rows("SELECT COUNT(*), SUM(CASE WHEN t.closed_at IS NULL THEN 1 ELSE 0 END) "
                             f"FROM sim_service_tickets t WHERE t.serial_no IN ({serials})", params, 1)[0]
        total, still = int(total or 0), int(still or 0)
        facts.append(_fact("Complaints", f"{_plural(total, 'service ticket')} ({still} open)" if total else "None"))
    if "sim_warranty_claims" in found:
        total, accepted = _rows("SELECT COUNT(*), SUM(CASE WHEN c.decision = 'Accepted' THEN 1 ELSE 0 END) "
                                f"FROM sim_warranty_claims c WHERE c.serial_no IN ({serials})", params, 1)[0]
        total = int(total or 0)
        facts.append(_fact("Warranty claims", f"{total} ({int(accepted or 0)} accepted)" if total else "None"))
    return facts


# ------------------------------------------------------------------ the reply
def parse_q(value):
    """The filter text of the next band (lower case, '' for none); BadRequest past MAX_Q characters."""
    text = " ".join(str(value or "").split()).lower()
    if len(text) > MAX_Q:
        raise kg.BadRequest(f"Type at most {MAX_Q} characters to filter the cards.")
    return text


def lifecycle(steps, limit=None, offset=None, q=None):
    """{mode, node, path, period, neighbours, edges, groups, notes, state, left, fixed, stage_index, start_stage,
    stages, next_band, reason, top_facts}: the last step as the top card and ONLY the band of the next stage (one
    group), or no group and a reason; a visit / ticket / claim: its details only. offset / limit / q page and filter
    the NEXT band only (q: in the card's key or label; the group's total counts every matching card); the steps are
    always checked against the whole band. Kept (kg._cached) per (path, offset, limit, q)."""
    path, stages = parse(steps)
    limit = kg.parse_limit(limit)
    offset = kg.parse_offset(offset)
    q = parse_q(q)
    key = ("guided", tuple((kind, str(k)) for kind, k in path), offset, limit, q)
    return copy.deepcopy(kg._cached(key, lambda: _reply(path, stages, limit, offset, q)))


def _stages(first, top, supplier=False):
    """The stage pills from the start onward ('Customers' first for a state / sale type start). supplier (23-Dec): the
    chain goes through a supplier in place of a raw material - the pill says so."""
    out = [{"key": CUSTOMERS_STAGE[0], "title": CUSTOMERS_STAGE[1], "index": 0}] if first == 0 else []
    out += [{"key": s[0], "title": "Supplier" if supplier and s[0] == "raw_material" else s[1], "index": n} for n, s in enumerate(STAGES, 1) if n >= max(first, 1)]
    for pill in out:
        pill.update(done=pill["index"] < top, current=pill["index"] == top)
    return out


def _band_cards(band, ch, offset, q):
    """([(node, edge extra)], total) of the next band, paged and filtered: the SQL bands do it in their query, the
    small bands here (their whole list is read). 18-Dec: the cards of the page carry their facts (CARD_FACTS)."""
    ch.offset, ch.q = offset, q
    if band in SMALL_BANDS:
        cards, _ = BAND_OF[band](ch)
        if q:
            cards = [c for c in cards if q in c[0]["key"].lower() or q in c[0]["label"].lower()]
        return cards[offset:offset + ch.limit], len(cards)
    cards, total = BAND_OF[band](ch)
    if cards and band in CARD_FACTS:
        CARD_FACTS[band](ch, [node for node, _ in cards])
    if not cards and offset:  # past the end: still say how many there are
        limit, ch.offset, ch.limit = ch.limit, 0, 1
        try:
            total = BAND_OF[band](ch)[1]
        except Reason:
            total = 0
        ch.limit = limit
    return cards, total


def _reply(path, stages, limit, offset=0, q=""):
    nodes, ch = _walk(path, stages, limit)
    kind, key = path[-1]
    stage = min(stages[-1], len(STAGES))
    top = dict(nodes[-1])
    neighbours, edges, groups, notes, reason, band, cards = [], [], [], [], None, None, []
    if kind in ENDS:
        notes.append(DETAILS_NOTE)
    else:
        band = _band_name(stage, ch)
        total = 0
        try:
            cards, total = _band_cards(band, ch, offset, q)
        except Reason as why:
            reason = {"title": why.title, "text": why.text}
        for node, extra in cards:
            neighbours.append(node)
            extra = dict(extra)
            edges.append(_edge(top["id"], node, extra.pop("link", band), **extra))
        if cards or (reason is None and (offset or q)):  # a page past the end / no match: the band, empty
            types = list(dict.fromkeys(node["type"] for node, _ in cards)) or [BANDS[band][0]]
            group = {"edge": band, "band": band, "band_name": BANDS[band][1], "type": types[0] if len(types) == 1
                     else BANDS[band][0], "shown": len(cards), "total": max(total, len(cards)), "offset": offset,
                     "q": q, "simulated": True}
            if len(types) > 1:
                group["types"] = types
            groups.append(group)
            if not cards:
                notes.append(f"No card matches '{q}'." if q and not total else
                             f"No more cards: this band has {total}.")
        elif reason is None:  # a band with no card that raised no reason (should not happen): still never empty
            reason = {"title": f"No {BANDS[band][1].lower()}", "text": "Nothing is linked to this card at this stage."}
        if band in BOM_ONLY:
            notes.append(BOM_NOTE)
        if stage == len(STAGES) and cards:
            notes.append(END_NOTE)
    notes.append(graph_lifecycle.SIMULATED_NOTE)
    if any(5 <= s <= 7 for s in stages):
        notes.append(graph_bom.SIMULATED_NOTE)
    state = "open" if groups else "end"
    top.update(path_state=state, within=" › ".join(n["label"] for n in nodes[:-1]), stage_index=stage)
    facts = top_facts(stage, kind, key, top, ch)
    top["top_facts"] = facts
    return {"mode": "lifecycle", "node": top, "path": nodes, "period": kg.period(""), "neighbours": neighbours,
            "edges": edges, "groups": groups, "notes": list(dict.fromkeys(notes)), "state": state, "left": [],
            "fixed": [], "bom_moves": [], "bom_left": [], "lifecycle_left": [g["band"] for g in groups],
            "stage_index": stage, "start_stage": stages[0], "stages": _stages(stages[0], stage, band == "SUPPLIER" or any(k == "supplier" for k, _ in path)),
            "next_band": band if groups else None, "reason": reason, "top_facts": facts}
