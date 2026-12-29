"""17-Dec: the customer lifecycle in the Knowledge graph - one graph that follows a customer through its whole life:
customer -> RFQ -> sales person / category / product -> BOM -> planned build (pre-plan vs actual) -> shipment ->
serial -> service ticket -> warranty claim -> the suspected BOM item, every step ONLY RELATED to the path before it.

Vishnu: "customer is there, then RFQ, then sales person and product category and names, BOM, raw, pre-plan, actual
plan and shipment, warranty and service information ... the same for all". The sales graph (knowledge_graph.py)
knows the real invoice lines and graph_bom.py the simulated BOM; this module reads the SIMULATED lifecycle records
(read-only, fixed SQL with driver parameters, kept (kg._cached) like the rest of the graph) and gives
knowledge_graph.drill() its cards, bands and facts. The path rules and the reply live in knowledge_graph.py.

Cards (all simulated records, labelled so):
    rfq:<rfq_no>          sim_rfqs (one row per RFQ line; a card = one RFQ)        ml/lifecycle_demo.py
    plan:<order_no>       sim_production_orders, finished-product orders only     ml/production_demo.py
    shipment:<shipment_no> sim_shipments (+ sim_serial_allocations: what it carried) ml/order_to_sale_demo.py
    serial:<serial_no>    sim_serials                                              ml/production_demo.py
    ticket:<ticket_no>    sim_service_tickets                                      ml/lifecycle_demo.py
    claim:<claim_no>      sim_warranty_claims                                      ml/lifecycle_demo.py
    visit:<visit_no>      sim_service_visits (18-Dec: installation, preventive maintenance, warranty inspection and
                          complaint visits; only the guided chain's SERVICE band shows them - not an Explore type, so
                          not in LIFE_TYPES)                                       ml/lifecycle_demo.py
Bands (edge = band name), from the top card:
    customer / sales person / category / product / state / sale type -RFQS-> rfq   (Won first, then by quoted value)
    rfq -RFQ_FROM-> customer, -QUOTED_BY-> sales person, -QUOTED-> product          (the RFQ's lines)
    product -PLANNED_BUILDS-> plan, -SHIPPED-> shipment, -SERVICE-> ticket, -WARRANTY-> claim
    plan -BUILT-> serial, -SHIPPED-> shipment, -MADE_OF-> its BOM (graph_bom, the order's product)
    shipment -CARRIED-> serial, -SHIPPED_TO-> customer
    serial -BUILT_BY-> plan, -SHIPPED_IN-> shipment, -SERVICE-> ticket, -WARRANTY-> claim
    ticket -FOR_SERIAL-> serial, -WARRANTY-> claim
    claim -FOR_SERIAL-> serial, -SERVICE-> ticket, -SUSPECTED_ITEM-> item (graph_bom: drill on into its BOM / supplier)
Only related information:
    - every band is filtered by the WHOLE path: the sales steps of the current run (customer, sales person, category,
      product, state, sale type) and every lifecycle step, where the record has that link. The serial-based records
      (plans, shipments, serials, tickets, claims) are linked to the sales through sim_serial_allocations (the real
      invoice line each shipped serial was allocated to: customer, product code, sales person and sale type of that
      line, the sales order of a won RFQ); an RFQ through its own columns (customer, sales person, product,
      category; a state through the customer; RFQs carry no sale type - said in a note);
    - each lifecycle type is opened once in a path (a card reached from a serial never goes back to other serials),
      RFQs are offered only before any lifecycle step (the start of the lifecycle), a sales type the run already has
      is never offered again (the sales path rules);
    - each step must be a card of a band of the step before it (BadRequest otherwise), an unknown number is NotFound.
lifecycle_facts ([{label, value, source}]) on a customer / product / sales person top card: RFQs (won / lost / open,
win rate, quoted value), payments (customer only: paid on time, average days late, outstanding), shipments on time,
service tickets, warranty claims (accepted, cost) - all within the path. A lifecycle top card carries its record.
Records not generated (a table missing): the bands needing it are absent with one note, never an error; a step of
that type is NotFound with the command to run. The lifecycle bands count every simulated record (not only the FY).
"""
import copy
import datetime
import decimal
import re

from . import graph_bom
from .rag import warehouse

LIFE_TYPES = ("rfq", "plan", "shipment", "serial", "ticket", "claim")
SALES_TYPES = ("customer", "product", "category", "sales_person", "state", "sale_type")
FACT_TYPES = ("customer", "product", "sales_person")
TYPE_NAMES = {"rfq": "RFQ", "plan": "Planned build", "shipment": "Shipment", "serial": "Serial",
              "ticket": "Service ticket", "claim": "Warranty claim", "visit": "Service visit"}
# the lifecycle stage of every card type (the 3D view's layers, top to bottom)
STAGES = {"customer": "customer", "sales_person": "sales", "state": "sales", "sale_type": "sales", "rfq": "rfq",
          "category": "product", "product": "product", "document": "product", "item": "bom", "supplier": "bom",
          "plan": "plan", "shipment": "shipment", "serial": "serial", "ticket": "service", "claim": "warranty",
          "visit": "service"}
MAIN = {"rfq": "sim_rfqs", "plan": "sim_production_orders", "shipment": "sim_shipments", "serial": "sim_serials",
        "ticket": "sim_service_tickets", "claim": "sim_warranty_claims", "visit": "sim_service_visits"}
ALLOCATIONS = "sim_serial_allocations"
PAYMENTS = "sim_customer_payments"
TABLES = tuple(dict.fromkeys((*MAIN.values(), ALLOCATIONS, PAYMENTS, "sim_warranty_terms")))
GENERATOR = {"sim_rfqs": "ml/lifecycle_demo.py", "sim_customer_payments": "ml/lifecycle_demo.py",
             "sim_warranty_terms": "ml/lifecycle_demo.py", "sim_service_tickets": "ml/lifecycle_demo.py",
             "sim_warranty_claims": "ml/lifecycle_demo.py", "sim_service_visits": "ml/lifecycle_demo.py",
             "sim_production_orders": "ml/production_demo.py",
             "sim_serials": "ml/production_demo.py", "sim_shipments": "ml/order_to_sale_demo.py",
             "sim_serial_allocations": "ml/order_to_sale_demo.py"}

# band: (its cards' type, its name on the page)
BANDS = {
    "RFQS": ("rfq", "RFQs"), "PLANNED_BUILDS": ("plan", "Planned builds"), "SHIPPED": ("shipment", "Shipped"),
    "SERVICE": ("ticket", "Service tickets"), "WARRANTY": ("claim", "Warranty claims"),
    "RFQ_FROM": ("customer", "RFQ from"), "QUOTED_BY": ("sales_person", "Quoted by"),
    "QUOTED": ("product", "Quoted products"), "BUILT": ("serial", "Built"), "MADE_OF": ("item", "Made of"),
    "CARRIED": ("serial", "Carried"), "SHIPPED_TO": ("customer", "Shipped to"), "BUILT_BY": ("plan", "Built by"),
    "SHIPPED_IN": ("shipment", "Shipped in"), "FOR_SERIAL": ("serial", "Serial"),
    "SUSPECTED_ITEM": ("item", "Suspected item"),
}
TOP_BANDS = {
    "customer": ("RFQS",), "sales_person": ("RFQS",), "category": ("RFQS",), "state": ("RFQS",),
    "sale_type": ("RFQS",), "product": ("RFQS", "PLANNED_BUILDS", "SHIPPED", "SERVICE", "WARRANTY"),
    "rfq": ("RFQ_FROM", "QUOTED_BY", "QUOTED"), "plan": ("BUILT", "SHIPPED", "MADE_OF"),
    "shipment": ("CARRIED", "SHIPPED_TO"), "serial": ("BUILT_BY", "SHIPPED_IN", "SERVICE", "WARRANTY"),
    "ticket": ("FOR_SERIAL", "WARRANTY"), "claim": ("FOR_SERIAL", "SERVICE", "SUSPECTED_ITEM"),
}
# the sales filters that narrow the serial-based records to the serials shipped on matching invoice lines
NARROW = ("customer", "sales_person", "state", "sale_type", "rfq")
# 18-Dec (owner): user-visible texts never say demo / simulated / synthetic; the replies keep simulated: true
SIMULATED_NOTE = ("Lifecycle records: the RFQs, planned builds, shipments, serials, service tickets and warranty claims "
                  "are linked to the customers, products, sales people, orders and invoices.")  # 21-Dec: no "real"
NO_SALE_TYPE_NOTE = "RFQs carry no sale type: the RFQs band is not filtered by the sale type of the path."
BANDS_TEXT = ("The sales end here: these are the numbers of this exact combination in {period}. The bands below "
              "follow the customer lifecycle.")
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
SEARCH_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{1,39}")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TABLES_SQL = ("SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name IN ("
              + ", ".join(["%s"] * len(TABLES)) + ")")

# a card type's columns (expression, name) - the band cards, the top card's record and the search use the same
CARDS = {
    "rfq": ("sim_rfqs r", "r.rfq_no", "", "r.rfq_no", (
        ("r.rfq_no", "k"), ("MAX(r.status)", "status"), ("COUNT(*)", "line_count"),
        ("SUM(r.qty * r.quoted_unit_price_inr)", "quoted_value"),
        ("SUM(r.qty * r.estimated_unit_cost_inr)", "estimated_cost"), ("MIN(r.enquiry_date)", "enquiry_date"),
        ("MAX(r.quote_no)", "quote_no"), ("MIN(r.quote_date)", "quote_date"), ("MAX(r.decision_date)", "decision_date"),
        ("MAX(r.lost_reason)", "lost_reason"), ("MAX(r.so_number)", "so_number"), ("MAX(r.customer_id)", "customer_id"),
        ("MAX(r.sales_person_id)", "sales_person_id"), ("MAX(r.cost_basis)", "cost_basis")),
        "MAX(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 END) DESC, quoted_value DESC, r.rfq_no"),
    "plan": ("sim_production_orders o", "o.order_no", "o.order_level = 'Finished product'", "", (
        ("o.order_no", "k"), ("o.item_code", "item_code"), ("o.planned_qty", "planned_qty"), ("o.good_qty", "good_qty"),
        ("o.scrap_qty", "scrap_qty"), ("o.planned_start", "planned_start"), ("o.planned_finish", "planned_finish"),
        ("o.actual_start", "actual_start"), ("o.actual_finish", "actual_finish"), ("o.status", "status"),
        ("o.order_date", "order_date")),
        "o.planned_finish DESC, o.order_no"),
    "shipment": ("sim_shipments sh", "sh.shipment_no", "", "", (
        ("sh.shipment_no", "k"), ("sh.invoice_number", "invoice_number"), ("sh.invoice_date", "invoice_date"),
        ("sh.customer_id", "customer_id"), ("sh.sale_type", "sale_type"), ("sh.total_units", "total_units"),
        ("sh.serial_units", "serial_units"), ("sh.status", "status"), ("sh.shipped_at", "shipped_at"),
        ("sh.delivered_at", "delivered_at"), ("sh.promised_date", "promised_date"), ("sh.on_time", "on_time"),
        ("sh.days_late", "days_late"), ("sh.carrier", "carrier")),
        "sh.shipped_at DESC, sh.shipment_no"),
    "serial": ("sim_serials s", "s.serial_no", "", "", (
        ("s.serial_no", "k"), ("s.item_code", "item_code"), ("s.order_no", "order_no"), ("s.status", "status"),
        ("s.assembled_at", "assembled_at"), ("s.released_at", "released_at"),
        ("s.run_test_result", "run_test_result"), ("s.final_inspection_result", "final_inspection_result")),
        "s.serial_no"),
    "ticket": ("sim_service_tickets t", "t.ticket_no", "", "", (
        ("t.ticket_no", "k"), ("t.serial_no", "serial_no"), ("t.product_code", "product_code"),
        ("t.customer_id", "customer_id"), ("t.shipment_no", "shipment_no"), ("t.invoice_number", "invoice_number"),
        ("t.opened_at", "opened_at"), ("t.channel", "channel"), ("t.category", "category"), ("t.severity", "severity"),
        ("t.first_response_hours", "first_response_hours"), ("t.visit_required", "visit_required"),
        ("t.visit_date", "visit_date"), ("t.closed_at", "closed_at"), ("t.resolution", "resolution"),
        ("t.in_warranty", "in_warranty"), ("t.claim_no", "claim_no")),
        "t.opened_at DESC, t.ticket_no"),
    "claim": ("sim_warranty_claims c", "c.claim_no", "", "", (
        ("c.claim_no", "k"), ("c.ticket_no", "ticket_no"), ("c.serial_no", "serial_no"),
        ("c.product_code", "product_code"), ("c.customer_id", "customer_id"), ("c.claim_date", "claim_date"),
        ("c.failure_mode", "failure_mode"), ("c.suspected_item_code", "suspected_item_code"),
        ("c.suspected_lot_no", "suspected_lot_no"), ("c.decision", "decision"), ("c.reject_reason", "reject_reason"),
        ("c.repair_action", "repair_action"), ("c.claim_cost_inr", "claim_cost_inr"), ("c.return_id", "return_id")),
        "c.claim_date DESC, c.claim_no"),
    "visit": ("sim_service_visits v", "v.visit_no", "", "", (
        ("v.visit_no", "k"), ("v.serial_no", "serial_no"), ("v.product_code", "product_code"),
        ("v.customer_id", "customer_id"), ("v.shipment_no", "shipment_no"), ("v.invoice_number", "invoice_number"),
        ("v.visit_type", "visit_type"), ("v.status", "status"), ("v.visit_date", "visit_date"),
        ("v.engineer", "engineer"), ("v.result", "result"), ("v.running_hours", "running_hours"),
        ("v.next_due_date", "next_due_date"), ("v.ticket_no", "ticket_no"), ("v.in_warranty", "in_warranty")),
        "v.visit_date DESC, v.visit_no"),
}


def _kg():
    """knowledge_graph (imported when first used: it imports this module)."""
    from . import knowledge_graph
    return knowledge_graph


def _value(value):
    """A MySQL value as Python: Decimal -> float; SQLite's date / time text -> date / datetime."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, str):
        if _DATE.match(value):
            return datetime.date.fromisoformat(value)
        if _STAMP.match(value):
            return datetime.datetime.fromisoformat(value[:19].replace("T", " "))
    return value


def _rows(sql, params=(), max_rows=warehouse.MAX_ROWS):
    return [[_value(v) for v in row] for row in warehouse.run_select_params(sql, params, max_rows)["rows"]]


def _num(value):
    return float(value) if isinstance(value, (int, float, decimal.Decimal)) else 0.0


def _day(value):
    """21-Dec-2025 ('' for none)."""
    if isinstance(value, datetime.date):
        return value.strftime("%d-%b-%Y")
    return ""


def _cached(key, make):
    return _kg()._cached(("lifecycle", *key), make)


# ------------------------------------------------------------------ is it generated?
def tables():
    """The lifecycle tables this login can see (frozenset), kept (kg._cached). MySQL down raises as usual."""
    def make():
        rows = _rows(TABLES_SQL, [warehouse.database_name(), *TABLES], 100)
        return frozenset(str(row[0]).lower() for row in rows)
    return _cached(("tables",), make)


def not_generated(names):
    """The note for bands not shown because their tables (names) are missing; the bands follow it."""
    return "Lifecycle records not loaded yet, so these bands are not shown: "  # 21-Dec: no "generated" shown


def clean_key(kind, value):
    """A lifecycle number as the data writes it ('sn-tp-0001-001' -> 'SN-TP-0001-001'), else None."""
    key = str(value or "").strip()
    if key.lower().startswith(f"{kind}:"):
        key = key[len(kind) + 1:].strip()
    return key.upper() if CODE.fullmatch(key) else None


def record(kind, key):
    """{column: value} of one lifecycle record, or None (kept (kg._cached))."""
    def make():
        rows = _cards(kind, [], [], 1, member=key)
        return rows[0] if rows else None
    return _cached(("record", kind, str(key)), make)


def check_known(kind, key):
    """NotFound when the records of this type are not generated or there is no such number."""
    kg = _kg()
    if MAIN[kind] not in tables():
        raise kg.NotFound(f"The {TYPE_NAMES[kind].lower()} records are not loaded yet, so {TYPE_NAMES[kind].lower()} {key} "
                          "cannot be shown.")
    if record(kind, key) is None:
        raise kg.NotFound(f"No {TYPE_NAMES[kind].lower()} {key} in the lifecycle records.")


# ------------------------------------------------------------------ the path: what is offered, what filters
def scope(path, run_start):
    """{type: key} that filters every band: the sales steps of the current run and every lifecycle step."""
    found = {kind: key for kind, key in path[run_start:] if kind in SALES_TYPES}
    found.update({kind: key for kind, key in path if kind in LIFE_TYPES})
    return found


def offered(path, run_start):
    """The lifecycle bands the top card of this path offers, in TOP_BANDS order (before checking the tables):
    RFQs only before any lifecycle step; a lifecycle type already in the path or a sales type already in the run
    is never offered again."""
    top = path[-1][0]
    life = {kind for kind, _ in path if kind in LIFE_TYPES}
    sales = {kind for kind, _ in path[run_start:] if kind in SALES_TYPES}
    found = []
    for band in TOP_BANDS.get(top, ()):
        card = BANDS[band][0]
        if band == "RFQS" and life:
            continue
        if card in life or card in sales:
            continue
        found.append(band)
    return found


def product_code(product_id):
    """dim_products.product_code of a product id (the code the simulated records use), '' when none."""
    def make():
        rows = _rows("SELECT product_code FROM dim_products WHERE product_id = %s", [product_id])
        return str(rows[0][0] or "") if rows else ""
    return _cached(("code", str(product_id)), make)


def _rfq_where(sc):
    """([conditions], [params]) of the RFQ lines within the path (sim_rfqs r)."""
    kg = _kg()
    conds, args = [], []
    for kind, key in sc.items():
        if kind == "customer":
            conds.append("r.customer_id = %s")
        elif kind == "sales_person":
            conds.append("r.sales_person_id = %s")
        elif kind == "product":
            conds.append("r.product_id = %s")
        elif kind == "category":
            conds.append("r.category = %s")
        elif kind == "state":
            conds.append(f"r.customer_id IN (SELECT cu.customer_id FROM dim_customers cu WHERE {kg.STATE} = %s)")
        elif kind == "rfq":
            conds.append("r.rfq_no = %s")
        else:
            continue
        args.append(key)
    return conds or ["1 = 1"], args


def _alloc_where(sc):
    """(' AND '.join of the conditions, [params]) on sim_serial_allocations a: the shipped serials within the path."""
    kg = _kg()
    conds, args = [], []
    for kind, key in sc.items():
        if kind == "customer":  # 18-Dec: also through its invoice lines - an index path (no customer index on a)
            conds.append("a.customer_id = %s AND a.invoice_line_id IN (SELECT f.invoice_line_id FROM "
                         "fact_invoice_lines f WHERE f.customer_id = %s)")
            args.append(key)
        elif kind == "product":
            conds.append("a.product_code = %s")
            key = product_code(key)
        elif kind == "category":
            conds.append(f"a.product_code IN (SELECT p.product_code FROM dim_products p WHERE {kg.CATEGORY} = %s)")
        elif kind == "sales_person":
            conds.append("EXISTS (SELECT 1 FROM fact_invoice_lines f WHERE f.invoice_line_id = a.invoice_line_id "
                         "AND f.sales_person_id = %s)")
        elif kind == "state":
            conds.append(f"a.customer_id IN (SELECT cu.customer_id FROM dim_customers cu WHERE {kg.STATE} = %s)")
        elif kind == "sale_type":
            conds.append("EXISTS (SELECT 1 FROM fact_invoice_lines f WHERE f.invoice_line_id = a.invoice_line_id "
                         "AND f.sale_type = %s)")
        elif kind == "rfq":  # a won RFQ is the real sales order of the invoice line (same customer)
            conds.append("EXISTS (SELECT 1 FROM sim_rfqs r WHERE r.rfq_no = %s AND r.status = 'Won' "
                         "AND r.so_number = a.so_number AND r.customer_id = a.customer_id)")
        elif kind == "plan":
            conds.append("a.serial_no IN (SELECT s.serial_no FROM sim_serials s WHERE s.order_no = %s)")
        elif kind == "shipment":
            conds.append("a.shipment_no = %s")
        elif kind == "serial":
            conds.append("a.serial_no = %s")
        elif kind == "ticket":
            conds.append("a.serial_no IN (SELECT t.serial_no FROM sim_service_tickets t WHERE t.ticket_no = %s)")
        elif kind == "claim":
            conds.append("a.serial_no IN (SELECT c.serial_no FROM sim_warranty_claims c WHERE c.claim_no = %s)")
        elif kind == "visit":  # 28-Dec: a visit's own card (Show connections)
            conds.append("a.serial_no IN (SELECT v.serial_no FROM sim_service_visits v WHERE v.visit_no = %s)")
        else:
            continue
        args.append(key)
    return " AND ".join(conds) or "1 = 1", args


def _band_where(band, sc):
    """([conditions], [params]) of the cards of one lifecycle-card band within the path."""
    if band == "RFQS":
        return _rfq_where(sc)
    alloc, args = _alloc_where(sc)
    narrow = any(kind in sc for kind in NARROW)
    serials = f"SELECT a.serial_no FROM sim_serial_allocations a WHERE {alloc}"
    if band == "PLANNED_BUILDS":
        conds, params = ["o.item_code = %s"], [product_code(sc.get("product"))]
        if narrow:
            conds.append("o.order_no IN (SELECT s.order_no FROM sim_serials s JOIN sim_serial_allocations a "
                         f"ON a.serial_no = s.serial_no WHERE {alloc})")
            params += args
        return conds, params
    if band == "BUILT_BY":
        return ["o.order_no IN (SELECT s.order_no FROM sim_serials s WHERE s.serial_no = %s)"], [sc["serial"]]
    if band in ("SHIPPED", "SHIPPED_IN"):
        return [f"sh.shipment_no IN (SELECT a.shipment_no FROM sim_serial_allocations a WHERE {alloc})"], args
    if band == "BUILT":
        if narrow:
            return ["s.order_no = %s", f"s.serial_no IN ({serials})"], [sc["plan"], *args]
        return ["s.order_no = %s"], [sc["plan"]]
    if band in ("CARRIED", "FOR_SERIAL"):
        return [f"s.serial_no IN ({serials})"], args
    if band == "SERVICE":
        conds, params = [f"t.serial_no IN ({serials})"], list(args)
        if "claim" in sc:
            conds.append("t.ticket_no IN (SELECT c.ticket_no FROM sim_warranty_claims c WHERE c.claim_no = %s)")
            params.append(sc["claim"])
        return conds, params
    if band == "WARRANTY":
        conds, params = [f"c.serial_no IN ({serials})"], list(args)
        if "ticket" in sc:
            conds.append("c.ticket_no = %s")
            params.append(sc["ticket"])
        return conds, params
    raise ValueError(band)


def _needs(band, sc):
    """The tables a band reads (its cards', the allocations and every lifecycle step's of the path)."""
    card = BANDS[band][0]
    need = {MAIN[kind] for kind in sc if kind in LIFE_TYPES}
    if card in LIFE_TYPES:
        need.add(MAIN[card])
    if band in ("RFQ_FROM", "QUOTED_BY", "QUOTED", "RFQS"):
        need.add("sim_rfqs")
    elif band == "SHIPPED_TO":
        need.add("sim_shipments")
    elif band not in ("MADE_OF", "SUSPECTED_ITEM", "BUILT_BY"):
        need.add(ALLOCATIONS)
        if band == "PLANNED_BUILDS":
            need.add("sim_serials")
    return need


def _cards(kind, where, args, limit, member=None, by_key=False):
    """[{column: value, total}] of the cards of one type (CARDS) that match the conditions, in the card order (by_key:
    by number, the search); member = only that number (a step check, a top card's record)."""
    table, key_column, base, group, columns, order = CARDS[kind]
    if by_key:
        order = key_column
    conds = ([base] if base else []) + list(where)
    params = list(args)
    if member is not None:
        conds.append(f"{key_column} = %s")
        params.append(member)
    sql = (f"SELECT {', '.join(f'{expr} AS {name}' for expr, name in columns)}, COUNT(*) OVER () AS total "
           f"FROM {table} WHERE {' AND '.join(conds) or '1 = 1'}" + (f" GROUP BY {group}" if group else "")
           + f" ORDER BY {order} LIMIT %s")
    names = [name for _, name in columns] + ["total"]
    return [dict(zip(names, row)) for row in _rows(sql, [*params, limit], limit)]


# the bands whose cards are the sales graph's own cards: (the column, its amount, its quantity, the table and how
# the path filters it)
SALES_CARDS = {
    "RFQ_FROM": "r.customer_id", "QUOTED_BY": "r.sales_person_id", "QUOTED": "r.product_id",
}


def _sales_card_rows(band, sc, limit, member=None):
    """[(key, amount, quantity)] of a band whose cards are customers / sales people / products."""
    if band == "SHIPPED_TO":
        sql = "SELECT sh.customer_id, NULL, sh.total_units FROM sim_shipments sh WHERE sh.shipment_no = %s"
        params = [sc["shipment"]]
        if member is not None:
            sql += " AND sh.customer_id = %s"
            params.append(member)
        return [tuple(row) for row in _rows(sql, params, 5) if row[0] not in (None, -1)]
    column = SALES_CARDS[band]
    conds, params = _rfq_where(sc)
    conds = [*conds, f"{column} <> -1"]
    if member is not None:
        conds.append(f"{column} = %s")
        params = [*params, member]
    sql = (f"SELECT {column} AS k, SUM(r.qty * r.quoted_unit_price_inr) AS amount, SUM(r.qty) AS quantity "
           f"FROM sim_rfqs r WHERE {' AND '.join(conds)} GROUP BY {column} ORDER BY amount DESC, k LIMIT %s")
    return [tuple(row) for row in _rows(sql, [*params, limit], limit)]


# ------------------------------------------------------------------ the cards
def _plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def _short(value):
    return _kg().short_inr(value)


def card_node(kind, row):
    """The card of one lifecycle record (a band card or a top card): label = its number, sub = the short facts,
    simulated: true; a planned build also carries plan_vs_actual (pre-plan vs actual)."""
    kg = _kg()
    amount = None
    if kind == "rfq":
        lines = int(row.get("line_count") or 0)
        amount = _num(row.get("quoted_value"))
        sub = f"{row.get('status') or '-'} · {_plural(lines, 'line')} · {_short(amount)}"
    elif kind == "plan":
        sub = (f"planned {kg.quantity_text(row.get('planned_qty'))} · made {kg.quantity_text(row.get('good_qty'))} · "
               f"planned start {_day(row.get('planned_start')) or '-'} · "
               f"actual start {_day(row.get('actual_start')) or '-'} · "
               f"planned finish {_day(row.get('planned_finish')) or '-'} · "
               f"actual finish {_day(row.get('actual_finish')) or '-'}")
    elif kind == "shipment":
        sub = " · ".join(part for part in (str(row.get("invoice_number") or ""), _day(row.get("invoice_date")),
                                            _delivery(row), _plural(int(row.get("total_units") or 0), "unit")) if part)
    elif kind == "serial":
        sub = f"{row.get('status') or '-'} · built {_day(row.get('assembled_at')) or '-'}"
    elif kind == "ticket":
        closed = row.get("closed_at")
        sub = " · ".join(str(part) for part in (row.get("category"), row.get("severity"),
                                                 f"opened {_day(row.get('opened_at')) or '-'}",
                                                 f"closed {_day(closed)}" if closed else "open") if part)
    elif kind == "visit":  # 18-Dec: the label is what was done and when (the number leads the second line)
        label = " · ".join(p for p in (str(row.get("visit_type") or "Service visit"), _day(row.get("visit_date"))) if p)
        node = kg._node(kind, row["k"], label, visit_sub(row))
        node["simulated"] = True
        node.update(visit_type=row.get("visit_type") or "", status=row.get("status") or "")
        return node
    else:  # claim
        amount = _num(row.get("claim_cost_inr"))
        sub = " · ".join(str(part) for part in (row.get("decision"), row.get("failure_mode"), _short(amount)) if part)
    node = kg._node(kind, row["k"], row["k"], sub, amount)
    node["simulated"] = True
    if kind == "plan":  # pre-plan vs actual, side by side on the page
        node["plan_facts"] = [
            {"label": "Quantity", "planned": kg.quantity_text(row.get("planned_qty")),
             "actual": kg.quantity_text(row.get("good_qty"))},
            {"label": "Start", "planned": _day(row.get("planned_start")) or "-",
             "actual": _day(row.get("actual_start")) or "-"},
            {"label": "Finish", "planned": _day(row.get("planned_finish")) or "-",
             "actual": _day(row.get("actual_finish")) or "-"}]
    return node


def _hours(value):
    return f"{int(_num(value)):,} running hours" if value is not None else ""


def visit_sub(row):
    """'SV-0000001 · Done · OK · Service engineer 07 · 1,240 running hours · In warranty'."""
    warranty = {"Y": "In warranty", "N": "Out of warranty"}.get(str(row.get("in_warranty") or ""), "")
    return " · ".join(str(p) for p in (row.get("k"), row.get("status"), row.get("result"), row.get("engineer"),
                                        _hours(row.get("running_hours")), warranty) if p)


def _delivery(row):
    if row.get("status") != "Delivered" and not row.get("delivered_at"):
        return str(row.get("status") or "In transit")
    if row.get("on_time") == "Y":
        return "Delivered on time"
    late = int(_num(row.get("days_late")))
    return f"Delivered {_plural(late, 'day')} late" if late else "Delivered"


def _finish_text(planned, actual):
    """'on plan', '2 days late', '1 day early' ('' when a date is missing)."""
    if not isinstance(planned, datetime.date) or not isinstance(actual, datetime.date):
        return ""
    as_day = lambda v: v.date() if isinstance(v, datetime.datetime) else v  # noqa: E731
    days = (as_day(actual) - as_day(planned)).days
    if days == 0:
        return "on plan"
    return f"{_plural(abs(days), 'day')} {'late' if days > 0 else 'early'}"


def step_node(kind, key):
    """The card of a lifecycle step of the path (check_known has run)."""
    return card_node(kind, record(kind, key))


def _fact(label, value, source="simulated"):
    return {"label": label, "value": str(value), "source": source}


_DEMO_WORD = re.compile(r"\b(?:simulated|synthetic|demo)\s+", re.I)


def plain_text(value):
    """A generated text as the page shows it (18-Dec): 'Simulated order cost' -> 'Order cost' (the data keeps it)."""
    text = _DEMO_WORD.sub("", str(value or "")).strip()
    return text[:1].upper() + text[1:]


def record_facts(kind, row):
    """[{label, value, source}] of a lifecycle top card (source 'real' for the real invoice / order it points at)."""
    kg = _kg()
    facts = []

    def add(label, value, source="simulated"):
        if value not in (None, ""):
            facts.append(_fact(label, value, source))
    if kind == "rfq":
        value, cost = _num(row.get("quoted_value")), _num(row.get("estimated_cost"))
        add("Status", row.get("status"))
        add("Lines", int(row.get("line_count") or 0))
        add("Quoted value", _short(value))
        add("Estimated cost", f"{_short(cost)} ({plain_text(row.get('cost_basis')) or 'basis not given'})")
        if value:
            add("Quoted margin", f"{round(100 * (value - cost) / value, 1)}%")
        add("Enquiry", _day(row.get("enquiry_date")))
        add("Quote", " · ".join(p for p in (str(row.get("quote_no") or ""), _day(row.get("quote_date"))) if p))
        add("Decision", _day(row.get("decision_date")))
        add("Lost reason", row.get("lost_reason"))
        if row.get("so_number") is not None:
            add("Sales order", row.get("so_number"), "real")
    elif kind == "plan":
        add("Product", row.get("item_code"))
        add("Planned quantity", kg.quantity_text(row.get("planned_qty")))
        add("Made (good)", kg.quantity_text(row.get("good_qty")))
        add("Scrapped", kg.quantity_text(row.get("scrap_qty")))
        add("Planned start", _day(row.get("planned_start")))
        add("Planned finish", _day(row.get("planned_finish")))
        add("Actual start", _day(row.get("actual_start")))
        add("Actual finish", _day(row.get("actual_finish")))
        add("Finish vs plan", _finish_text(row.get("planned_finish"), row.get("actual_finish")))
        add("Status", row.get("status"))
    elif kind == "shipment":
        add("Invoice", row.get("invoice_number"), "real")
        add("Invoice date", _day(row.get("invoice_date")), "real")
        add("Sale type", row.get("sale_type"), "real")
        add("Units", kg.quantity_text(row.get("total_units")))
        add("Shipped", _day(row.get("shipped_at")))
        add("Delivered", _day(row.get("delivered_at")) or "In transit")
        add("Promised date", _day(row.get("promised_date")), "real")
        add("Delivery", _delivery(row))
        add("Carrier", graph_bom.plain_name(row.get("carrier")) or None)
    elif kind == "serial":
        add("Product", row.get("item_code"))
        add("Planned build", row.get("order_no"))
        add("Status", row.get("status"))
        add("Built", _day(row.get("assembled_at")))
        add("Released", _day(row.get("released_at")))
        add("Run test", row.get("run_test_result"))
        add("Final inspection", row.get("final_inspection_result"))
    elif kind == "ticket":
        add("Serial", row.get("serial_no"))
        add("Opened", _day(row.get("opened_at")))
        add("Channel", row.get("channel"))
        add("Category", row.get("category"))
        add("Severity", row.get("severity"))
        if row.get("first_response_hours") is not None:
            add("First response", f"{_num(row.get('first_response_hours')):g} hours")
        add("Field visit", _day(row.get("visit_date")) or ("Yes" if row.get("visit_required") == "Y" else "No"))
        add("Closed", _day(row.get("closed_at")) or "Open")
        add("Resolution", row.get("resolution"))
        add("In warranty", "Yes" if row.get("in_warranty") == "Y" else "No")
        add("Warranty claim", row.get("claim_no"))
    elif kind == "claim":
        add("Ticket", row.get("ticket_no"))
        add("Serial", row.get("serial_no"))
        add("Claim date", _day(row.get("claim_date")))
        add("Failure mode", row.get("failure_mode"))
        add("Suspected item", row.get("suspected_item_code"))
        add("Suspected lot", row.get("suspected_lot_no"))
        add("Decision", row.get("decision"))
        add("Reject reason", row.get("reject_reason"))
        add("Repair action", row.get("repair_action"))
        add("Claim cost", _short(row.get("claim_cost_inr")))
        add("Credit-note return", row.get("return_id"))
    elif kind == "visit":
        done = row.get("status") == "Done"
        add("Visit", row.get("k"))
        add("Visit type", row.get("visit_type"))
        add("Status", row.get("status"))
        add("Visit date" if done else "Scheduled for", _day(row.get("visit_date")))
        add("Engineer", row.get("engineer"))
        add("Result", row.get("result") or (None if done else "Not visited yet"))
        if row.get("running_hours") is not None:
            add("Running hours", f"{int(_num(row.get('running_hours'))):,}")
        add("Next visit due", _day(row.get("next_due_date")))
        add("In warranty", {"Y": "Yes", "N": "No"}.get(str(row.get("in_warranty") or "")))
        add("Complaint ticket", row.get("ticket_no"))
        add("Serial", row.get("serial_no"))
        add("Product", row.get("product_code"))
        add("Shipment", row.get("shipment_no"))
        add("Invoice", row.get("invoice_number"), "real")
    return facts


# ------------------------------------------------------------------ the bands
def _band_cards(band, top_id, sc, limit):
    """([(node, edge extra)], total) of one band (its tables are there)."""
    kg = _kg()
    card = BANDS[band][0]
    if card in LIFE_TYPES:
        where, args = _band_where(band, sc)
        rows = _cards(card, where, args, limit)
        found = []
        for row in rows:
            node = card_node(card, row)
            extra = {"amount": node["amount"]} if node["amount"] is not None else {}
            if band in ("BUILT", "CARRIED"):  # one serial = one pump
                extra.update(qty_text="1 unit")
            elif band in ("SHIPPED", "SHIPPED_IN", "PLANNED_BUILDS"):
                units = row.get("total_units") if card == "shipment" else row.get("good_qty")
                extra.update(qty_text=_plural(int(_num(units)), "unit"))
            found.append((node, extra))
        return found, int(rows[0]["total"] or 0) if rows else 0
    if band == "SUSPECTED_ITEM":
        claim = record("claim", sc["claim"]) or {}
        code = graph_bom.clean_code(claim.get("suspected_item_code"))
        if not code or not graph_bom.known("item", code):
            return [], 0
        return [(kg._bom_card(code), {})], 1
    found = []
    for key, amount, quantity in _sales_card_rows(band, sc, limit):
        try:
            node = kg._path_nodes([(card, key)])[0]
        except kg.NotFound:  # a key not in the dimension: never a card
            continue
        extra = {}
        if amount is not None:
            extra["amount"] = amount
        if quantity is not None:
            extra["quantity"] = quantity
        found.append((node, extra))
    return found, len(found)


def bands(path, run_start, top_id, limit):
    """(neighbours, edges, groups, notes) of the lifecycle bands the top card offers within the path - a band with
    no card is left out; a band whose tables are missing is left out and named in one note. Each group carries
    band = its edge, band_name, simulated: true; every edge simulated: true. Kept (kg._cached)."""
    key = ("bands", tuple((kind, str(k)) for kind, k in path), run_start, limit, top_id)
    return _cached(key, lambda: _bands(path, run_start, top_id, limit))


def _bands(path, run_start, top_id, limit):
    kg = _kg()
    sc = scope(path, run_start)
    found_tables = tables()
    neighbours, edges, groups, notes, missing, missing_tables = [], [], [], [], [], set()
    seen = set()
    for band in offered(path, run_start):
        if band in ("MADE_OF", "SUSPECTED_ITEM") and not graph_bom.ready():
            if graph_bom.NOT_READY_NOTE not in notes:
                notes.append(graph_bom.NOT_READY_NOTE)
            continue
        need = _needs(band, sc)
        if not need <= found_tables:
            missing.append(BANDS[band][1])
            missing_tables |= need - found_tables
            continue
        if band == "MADE_OF":  # the order's product: its simulated BOM (graph_bom, as a product's Made of)
            plan = record("plan", sc["plan"]) or {}
            code = graph_bom.clean_code(plan.get("item_code"))
            if not code:
                continue
            more, bom_edges, bom_groups = kg._bom_bands(top_id, code, ["MADE_OF"], limit)
            for node in more:
                if node["id"] not in seen:
                    seen.add(node["id"])
                    neighbours.append(node)
            edges += bom_edges
            for group in bom_groups:
                group["band_name"] = BANDS[band][1]
            groups += bom_groups
            continue
        cards, total = _band_cards(band, top_id, sc, limit)
        if not cards:
            continue
        for node, extra in cards:
            if node["id"] not in seen:
                seen.add(node["id"])
                neighbours.append(node)
            edges.append(kg._edge(top_id, node["id"], band, simulated=True, **extra))
        groups.append({"edge": band, "band": band, "band_name": BANDS[band][1], "type": BANDS[band][0],
                       "shown": len(cards), "total": total, "simulated": True})
        if band == "SUSPECTED_ITEM":  # 23-Dec: the heading says what kind of part it is
            groups[-1]["title"] = f"Suspected {cards[0][0]['type_name'].lower()}"
    if missing:
        notes.append(not_generated(missing_tables) + ", ".join(missing) + ".")
    if "sale_type" in sc and any(g["band"] == "RFQS" for g in groups):
        notes.append(NO_SALE_TYPE_NOTE)
    return neighbours, edges, groups, notes


# ------------------------------------------------------------------ is a step a real link?
def link(prefix, run_start, kind, key):
    """The band of the top card of `prefix` (the path before the step) that holds the card kind:key; BadRequest when
    the top card offers no such band or the card is not in it (only related information)."""
    kg = _kg()
    top_kind, top_key = prefix[-1]
    names = {**kg.TYPE_NAMES, **TYPE_NAMES}
    candidates = [band for band in offered(prefix, run_start) if BANDS[band][0] == kind]
    if not candidates:
        if kind in LIFE_TYPES and any(k == kind for k, _ in prefix):
            raise kg.BadRequest(f"The path has the {names[kind].lower()} type twice: each lifecycle card is "
                                "opened once in a path (only related information).")
        hint = (" Open a product first." if kind in ("plan", "shipment", "ticket", "claim") and top_kind in SALES_TYPES
                else "")
        raise kg.BadRequest(f"A{'n' if names[kind][0] in 'AEIOU' else ''} {names[kind].lower()} does not follow "
                            f"a {names[top_kind].lower()} here (only related information).{hint}")
    sc = scope(prefix, run_start)
    found_tables = tables()
    for band in candidates:
        if not _needs(band, sc) <= found_tables:
            continue
        if _holds(band, sc, kind, key):
            return band
    raise kg.BadRequest(f"{names[kind]} {key} is not linked to {names[top_kind].lower()} {top_key} (only related "
                        "information): each step must be a card of a band of the step before it.")


def _holds(band, sc, kind, key):
    card = BANDS[band][0]
    if card in LIFE_TYPES:
        where, args = _band_where(band, sc)
        return bool(_cards(card, where, args, 1, member=key))
    if band == "MADE_OF":
        plan = record("plan", sc["plan"]) or {}
        parent = graph_bom.clean_code(plan.get("item_code"))
        code = graph_bom.code_of(kind, key)
        return bool(parent and code and graph_bom.relation(("item", parent), ("item", code)) == graph_bom.DOWN)
    if band == "SUSPECTED_ITEM":
        claim = record("claim", sc["claim"]) or {}
        return graph_bom.clean_code(claim.get("suspected_item_code")) == graph_bom.code_of(kind, key)
    return bool(_sales_card_rows(band, sc, 1, member=key))


# ------------------------------------------------------------------ the facts of a customer / product / sales person
def sales_facts(path, run_start):
    """[{label, value, source}] of the lifecycle within the path, for a customer / product / sales person top card
    ([] for other types or when nothing is generated). Kept (kg._cached)."""
    if path[-1][0] not in FACT_TYPES:
        return []
    key = ("facts", tuple((kind, str(k)) for kind, k in path), run_start)
    return _cached(key, lambda: _sales_facts(path, run_start))


def _pct(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "-"


# the RFQ numbers of a set of RFQ lines by status (rfq_stat_facts) and a customer's payment numbers (payment_facts):
# the columns of one row; graph_guided reads the same columns for a page of customer cards at once
RFQ_STATS = "r.status, COUNT(DISTINCT r.rfq_no), COUNT(*), SUM(r.qty * r.quoted_unit_price_inr)"
# the generator's rules: paid on time % = 'Paid on time' / paid in full; days late of the late ones
PAYMENT_STATS = ("COUNT(*), SUM(CASE WHEN p.status IN ('Paid on time', 'Paid late') THEN 1 ELSE 0 END), "
                 "SUM(CASE WHEN p.status = 'Paid on time' THEN 1 ELSE 0 END), "
                 "AVG(CASE WHEN p.status = 'Paid late' THEN p.days_late END), "
                 "SUM(CASE WHEN p.status = 'Paid late' THEN 1 ELSE 0 END), "
                 "SUM(CASE WHEN p.status IN ('Outstanding', 'Part paid') "
                 "THEN p.invoice_amount_inr - COALESCE(p.paid_amount_inr, 0) ELSE 0 END), "
                 "SUM(CASE WHEN p.status IN ('Outstanding', 'Part paid') THEN 1 ELSE 0 END)")
NO_PAYMENTS = (0, None, None, None, None, None, None)


def rfq_stat_facts(rows):
    """[RFQs, Win rate, Quoted value] of [(status, rfqs, lines, quoted value)] (RFQ_STATS grouped by status)."""
    by = {str(status): (int(n or 0), int(lines or 0), _num(value)) for status, n, lines, value in rows}
    count = lambda status: by.get(status, (0, 0, 0.0))[0]  # noqa: E731
    lines = lambda status: by.get(status, (0, 0, 0.0))[1]  # noqa: E731
    total = sum(n for n, _, _ in by.values())
    won, lost, still, unquoted = count("Won"), count("Lost"), count("Open"), count("No quote")
    text = f"{total} · {won} won · {lost} lost · {still} open" + (f" · {unquoted} no quote" if unquoted else "")
    # the generator's rule (ml/lifecycle_demo.py): won lines / decided lines (Won + Lost + No quote; Open is not)
    won_lines, decided = lines("Won"), lines("Won") + lines("Lost") + lines("No quote")
    quoted = sum(value for status, (_, _, value) in by.items() if status != "No quote")
    return [_fact("RFQs", text if total else "None"),
            _fact("Win rate", f"{_pct(won_lines, decided)} ({won_lines} of {decided} decided RFQ lines)"
                  if decided else "-"),
            _fact("Quoted value", _short(quoted))]


def payment_facts(row):
    """[Paid on time, Average days late, Outstanding] of one PAYMENT_STATS row (NO_PAYMENTS: none)."""
    invoices, paid, on_time, late_days, late, owed, owed_count = row
    paid, late, owed_count = int(paid or 0), int(late or 0), int(owed_count or 0)
    return [_fact("Paid on time", f"{_pct(int(on_time or 0), paid)} of {_plural(paid, 'invoice')} paid in full"
                  if paid else "No paid invoice"),
            _fact("Average days late", f"{_num(late_days):.1f} days ({_plural(late, 'late payment')})"
                  if late else "No late payment"),
            _fact("Outstanding", f"{_short(owed)} ({_plural(owed_count, 'invoice')})" if owed_count
                  else "Nothing outstanding")]


def _sales_facts(path, run_start):
    kg = _kg()
    top = path[-1][0]
    sc = scope(path, run_start)
    found_tables = tables()
    facts = []
    if "sim_rfqs" in found_tables:
        where, args = _rfq_where(sc)
        facts += rfq_stat_facts(_rows(f"SELECT {RFQ_STATS} FROM sim_rfqs r WHERE {' AND '.join(where)} "
                                      "GROUP BY r.status", args, 20))
    if top == "customer" and PAYMENTS in found_tables:
        facts += payment_facts(_rows(f"SELECT {PAYMENT_STATS} FROM sim_customer_payments p WHERE p.customer_id = %s",
                                     [sc["customer"]], 1)[0])
    if ALLOCATIONS not in found_tables:
        return facts
    alloc, args = _alloc_where(sc)
    shipped = f"SELECT a.serial_no FROM sim_serial_allocations a WHERE {alloc}"
    if {"sim_shipments", ALLOCATIONS} <= found_tables:
        total, delivered, on_time = _rows(
            "SELECT COUNT(*), SUM(CASE WHEN sh.status = 'Delivered' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN sh.on_time = 'Y' THEN 1 ELSE 0 END) FROM sim_shipments sh WHERE sh.shipment_no IN "
            f"(SELECT a.shipment_no FROM sim_serial_allocations a WHERE {alloc})", args, 1)[0]
        total, delivered = int(total or 0), int(delivered or 0)
        transit = total - delivered
        facts.append(_fact("Shipments on time",
                           f"{_pct(int(on_time or 0), delivered)} of {delivered} delivered"
                           + (f" ({transit} in transit)" if transit else "") if total
                           else "No shipment record (only pumps with production records are shipped)"))
    if {"sim_service_tickets", ALLOCATIONS} <= found_tables:
        total, still = _rows("SELECT COUNT(*), SUM(CASE WHEN t.closed_at IS NULL THEN 1 ELSE 0 END) "
                             f"FROM sim_service_tickets t WHERE t.serial_no IN ({shipped})", args, 1)[0]
        total, still = int(total or 0), int(still or 0)
        facts.append(_fact("Service tickets", f"{total} ({still} open)" if total else "None"))
    if {"sim_warranty_claims", ALLOCATIONS} <= found_tables:
        total, accepted, cost = _rows(
            "SELECT COUNT(*), SUM(CASE WHEN c.decision = 'Accepted' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN c.decision = 'Accepted' THEN c.claim_cost_inr ELSE 0 END) "
            f"FROM sim_warranty_claims c WHERE c.serial_no IN ({shipped})", args, 1)[0]
        total, accepted = int(total or 0), int(accepted or 0)
        facts.append(_fact("Warranty claims", f"{total} ({accepted} accepted)" if total else "None"))
        if total:
            facts.append(_fact("Warranty cost (accepted)", _short(cost)))
    return facts


# ------------------------------------------------------------------ the top card of a lifecycle step
def top_reply(path, nodes, run_start, when, limit):
    """The reply of a path whose top card is a lifecycle record: its facts and its bands (no sales numbers)."""
    kg = _kg()
    kind, key = path[-1]
    top = dict(nodes[-1])
    facts = record_facts(kind, record(kind, key))
    # bom_facts: the facts list the page shows for a top card that has no sales ({label, value}, as an item's);
    # lifecycle_facts: the same with their source ('real' for the real invoice / order a record points at)
    top.update(amount=None, amount_text="", quantity=0.0, quantity_text="0", invoices=0, invoices_text="0", lines=0,
               data_from="", data_to="", last_invoice="", within=" › ".join(n["label"] for n in nodes[:-1]),
               ask="", simulated=True, lifecycle_facts=facts,
               bom_facts=[{"label": f["label"], "value": f["value"]} for f in facts])
    neighbours, edges, groups, notes = copy.deepcopy(bands(path, run_start, top["id"], limit))
    notes = notes + [SIMULATED_NOTE]
    if groups:
        state = "open"
    else:
        state = "end"
        notes.insert(0, f"{kg.END_TEXT}: nothing further in this direction (each lifecycle card is opened once in "
                        "a path).")
    top["path_state"] = state
    return {"node": top, "path": nodes, "period": when, "neighbours": neighbours, "edges": edges, "groups": groups,
            "notes": notes, "state": state, "left": [], "fixed": [],
            "bom_left": [g["band"] for g in groups if g["band"] == "MADE_OF"],
            "lifecycle_left": [g["band"] for g in groups if g["band"] != "MADE_OF"]}


# ------------------------------------------------------------------ Show connections of a record (23-Dec)
# edge: (its cards' type, one card's heading, the heading of several)
RELATED = {"FOR_PRODUCT": ("product", "Product", "Products"), "SHIPPED_TO": ("customer", "Customer", "Customers"),
           "HANDLED_BY": ("sales_person", "Sales person", "Sales people"), "SHIPPED_IN": ("shipment", "Shipment", "Shipments")}


def _related(kind, key):
    """{edge: [(card key, amount, units)]} of a record: only what its own row and its own invoice lines name."""
    found_tables, row = tables(), record(kind, key) or {}
    found = {}
    if kind == "shipment":  # every line of the invoice it delivered
        lines, args = "f.invoice_number = %s AND f.customer_id = %s", [row.get("invoice_number"), row.get("customer_id")]
        for edge, column in (("FOR_PRODUCT", "f.product_id"), ("HANDLED_BY", "f.sales_person_id")):
            found[edge] = _rows(f"SELECT {column} AS k, SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) FROM "
                                f"fact_invoice_lines f WHERE {lines} AND f.document_type = 'INVOICE' AND f.invoice_date <= CURDATE() "
                                f"AND {column} <> -1 GROUP BY {column} ORDER BY amount DESC, k", args)
        return found
    if kind != "rfq":  # an RFQ has its customer, sales person and products as bands
        code = row.get("product_code") or row.get("item_code")
        found["FOR_PRODUCT"] = [(k, None, None) for k, in _rows(
            "SELECT product_id FROM dim_products WHERE product_code = %s AND product_id <> -1", [code], 1)]
    if not {ALLOCATIONS, "sim_shipments", MAIN[kind], *(["sim_serials"] if kind == "plan" else [])} <= found_tables:
        return found
    where, args = _alloc_where({kind: key})
    if kind != "rfq":
        for edge, column in (("SHIPPED_TO", "f.customer_id"), ("HANDLED_BY", "f.sales_person_id")):
            found[edge] = _rows(f"SELECT {column} AS k, NULL, COUNT(*) AS units FROM {ALLOCATIONS} a JOIN fact_invoice_lines f "
                                f"ON f.invoice_line_id = a.invoice_line_id WHERE {where} AND {column} <> -1 "
                                f"GROUP BY {column} ORDER BY units DESC, k", args)
    if kind == "rfq":  # 28-Dec: its own order lines (SO number AND date, customer, product): an SO number is used again
        from . import graph_across
        found["SHIPPED_IN"] = _rows(f"SELECT a.shipment_no AS k, NULL, COUNT(DISTINCT a.allocation_id) FROM {graph_across.RFQ_LINES} "
                                    "LEFT JOIN sim_shipments sh ON sh.shipment_no = a.shipment_no "
                                    "WHERE r.rfq_no = %s AND r.status = 'Won' AND a.shipment_no IS NOT NULL "
                                    "GROUP BY a.shipment_no ORDER BY MAX(sh.shipped_at) DESC, k", [key])
    if kind in ("ticket", "claim", "visit"):  # a build and a serial have it as a band
        found["SHIPPED_IN"] = _rows(f"SELECT a.shipment_no AS k, NULL, COUNT(*) FROM {ALLOCATIONS} a WHERE {where} "
                                    "GROUP BY a.shipment_no ORDER BY k", args)
    return found


def visit_reply(key, when):
    """28-Dec: a service visit as a middle card (NotFound for an unknown number): its record, no band of its own - its
    links are with_related's and graph_across'."""
    check_known("visit", key)
    top, facts = step_node("visit", key), record_facts("visit", record("visit", key))
    top.update(lifecycle_facts=facts, bom_facts=[{"label": f["label"], "value": f["value"]} for f in facts])
    return {"node": top, "path": [dict(top)], "period": when, "neighbours": [], "edges": [], "groups": [],
            "notes": [SIMULATED_NOTE], "state": "open", "left": [], "fixed": [], "bom_left": [], "lifecycle_left": []}


def with_related(reply):
    """The one-step reply of a lifecycle record with the groups of RELATED it does not have already."""
    kg = _kg()
    top = reply["node"]
    kind, key = top["type"], top["key"]
    found = _cached(("related", kind, str(key)), lambda: _related(kind, key))
    neighbours, edges, groups = list(reply["neighbours"]), list(reply["edges"]), list(reply["groups"])
    seen, have = {n["id"] for n in neighbours}, {g["type"] for g in groups}
    for edge, (card, one, many) in RELATED.items():
        if card in have:
            continue
        count = 0
        for k, amount, units in found.get(edge, []):
            try:
                node = step_node(card, k) if card in LIFE_TYPES else kg._path_nodes([(card, str(k))])[0]
            except kg.NotFound:  # not in the lists: never a card
                continue
            extra = {} if amount is None else {"amount": amount}
            if units is not None:
                extra["qty_text"] = _plural(int(_num(units)), "unit")
            if node["id"] not in seen:
                seen.add(node["id"])
                neighbours.append(node)
            edges.append(kg._edge(top["id"], node["id"], edge, simulated=True, **extra))
            count += 1
        if count:
            groups.append({"edge": edge, "band": edge, "title": one if count == 1 else many, "type": card, "shown": count,
                           "total": count, "simulated": True})
    return {**reply, "neighbours": neighbours, "edges": edges, "groups": groups}


# ------------------------------------------------------------------ the search box
def find(text, kinds, upto):
    """{type: ([node], total)} of the lifecycle records whose number starts with the text (an RFQ, order, shipment,
    serial, ticket or claim number: letters, digits and - . _ / with a digit or a dash) - one indexed prefix query a
    type; {} for other text or when nothing is generated. The text is only ever a LIKE parameter."""
    text = str(text or "").strip()
    if not kinds or not SEARCH_CODE.fullmatch(text) or not re.search(r"[\d-]", text):
        return {}
    found_tables = tables()
    like = _kg().escape_like(text) + "%"
    out = {}
    for kind in kinds:
        if MAIN[kind] not in found_tables:
            continue
        key_column = CARDS[kind][1]
        rows = _cards(kind, [f"{key_column} LIKE %s"], [like], upto, by_key=True)
        if rows:
            out[kind] = ([card_node(kind, row) for row in rows], int(rows[0]["total"] or 0))
    return out
