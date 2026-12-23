"""19-Dec: the TRACE of the digital thread (owner's traceability plan, step 2) - from one record backward to where it
came from, or forward to where it went, hop by hop, with the path it followed. Read-only fixed SQL with driver
parameters (warehouse.run_select_params), no AI call, nothing written; replies kept like the rest of the graph
(knowledge_graph._cached: CACHE_SECONDS, cleared after a data load). Design note: docs_design/graph_trace.md.

The chain (the records are made by ml/production_demo.py, supply_demo.py, order_to_sale_demo.py, lifecycle_demo.py):
    supplier (sim_suppliers; sim_material_lots.supplier_id) -> material lot (sim_material_lots; its goods receipts
    sim_goods_receipts, incoming inspections sim_incoming_inspections, outside processes sim_outside_process_orders ->
    sim_subcontractors) -> production order (sim_material_issues lot_no -> order_no; a sub-assembly or machined-part
    order makes a lot, sim_material_lots.source_order_no, that is issued to the next order up) -> work centre
    (sim_operation_logs.work_centre_code; the machine = the work centre; the Machine Health machine only where
    sim_work_centres.machine_id is set - 2 of 39) -> inspection result (sim_inspection_results by serial_no / order_no,
    index lookups only) -> nonconformance (sim_nonconformances: order, operation, lot, defect code) -> pump serial
    (sim_serials.order_no; sim_as_built_lines: serial -> component lot, component serial) -> shipment -> customer
    (sim_serial_allocations serial -> shipment_no, customer_id; sim_shipments; dim_customers - the real customers) ->
    service ticket / warranty claim (sim_service_tickets / sim_warranty_claims .serial_no; a claim names a
    suspected item and lot).
UP (backward) from a serial or an order follows the material issues upward with WITH RECURSIVE (every order that built
it, sub-assemblies of another order tree included); DOWN (forward) from lots follows them downward (every lot made from
them, every order that used one, every pump of those orders). Every step is on an index; no query scans
sim_inspection_results (2.15 M rows).

Node ids ("type:key", the Knowledge graph's style): serial:SN-TP-1351-001, lot:LOT-PP-BRG-L-001, supplier:SUP04,
work_centre:CNC-MC01, plan:PO-TP-1351 (a production order, any level - the graph's plan type), inspection:IR-753748,
nc:NC-21802, shipment:SHP-00001, customer:16 (real), ticket:TKT-00004, claim:CLM-00683, receipt:GRN-00001,
incoming:IQC-00001, subcontractor:SUB01, machine:MC01, defect:CST-01, item:PP-MOT-0220. Every node: {id, type,
type_name, key, label, sub, stage (the 3D view's layer), simulated, kind ('simulated' | 'real'), data {column: value}}.
Starts (start=): serial, lot, supplier, work_centre (also wc), plan (also order), claim, ticket, nc.

trace(start, direction, hop, offset, limit, date_from, date_to) ->
    {start: node, direction, period {from, to, default} | None, hops: [hop], path: [step], summary {counts, text},
     notes: [text], as_of}
  hop  = {hop (its name), step (1..), title, from (a node id, or 'hop:<name>' = the group of an earlier hop),
          from_ids (the first ids of that group), to (the type it reaches), link (edge name), via (the tables and
          columns of the join), sql (the SQL step name), filter (in words), count, offset, limit, shown, has_more,
          items [node] (ONE page), totals {}, group {id, type, label '152 pumps', count}, expand {start, direction,
          hop, offset (the next page, None at the end), limit, from, to, parent, parent_ids, filter, url}}
  path = [{step, hop, from, to, link, via, sql, count, ids (the first 5)}] - the "why" of the answer
  hop= gives only that hop (the next page with offset=); an unknown hop name is BadRequest (the list of its hops).
  A large result is never listed: a hop is a count + the first page (limit, default PAGE, at most MAX_PAGE); the page
  draws its group as one node ("152 pumps") that expands with its expand values.
backward(start, ...) / forward(start, ...) = trace(start, 'backward' | 'forward', ...).
  A supplier or a work centre start is read in a PERIOD (from / to: YYYY-MM-DD, YYYY-MM or YYYY; default the 30 days up to
  its newest record): a supplier's lots by received_at, its NCs by detected_at, its claims by claim_date, the pumps
  DOWN from the lots received in the period; a work centre's orders by run_start, its NCs by detected_at, the pumps
  DOWN from what its period orders made. Other starts ignore the period.
rank(kind, measure, date_from, date_to, offset, limit) -> {kind, measure, period, items [{rank, node, count, share}],
    count (groups), measured (records in the period), unlinked (records without that link), offset, limit, has_more,
    path, as_of}: which suppliers / work centres / lots / defect codes / items are linked to the most NCs or claims.
    supplier: an NC's lot / a claim's suspected lot that is a supplier delivery -> its supplier; work_centre: an NC's
    operation (order_no + op_no) -> its work centre, a claim's pump -> its finished order tree (top_order_no) -> the
    work centres that ran it; lot: the NC's lot / the suspected lot (with its supplier); defect: an NC's defect code,
    a claim's failure mode (a claim has no defect code); item: an NC's item / a claim's suspected item (with the
    suppliers that deliver it).
find(q, limit) -> {q, type, results [node], counts {type: n}, hint}: 19-Dec (step 3, the trace search on the
    Knowledge graph page) - the ids that START with the typed text, at most `limit` (default / most FIND_PAGE) per start
    type, an exact id first: serial_no, lot_no, supplier_id (or a part of the supplier's name), work_centre_code (or a
    part of its name), order_no, claim_no, ticket_no, nc_no - each a primary key (an index range read); the two small
    lists (7 suppliers, 39 work centres) also by name. "claim:CLM-006" looks only at claims. Under 2 characters: no
    read, only the hint. ONE fixed SQL (a UNION ALL of the chosen types' parts), the text a driver parameter.
Errors: knowledge_graph.BadRequest (400), NotFound (404), warehouse errors (503 in the API). The texts never say
demo / simulated / synthetic (18-Dec owner decision); the nodes keep simulated: true and kind.
"""
import copy
import datetime
import re
from urllib.parse import urlencode

from . import graph_bom, graph_lifecycle
from . import knowledge_graph as kg
from .rag import warehouse

START_TYPES = ("serial", "lot", "supplier", "work_centre", "plan", "claim", "ticket", "nc")
ALIASES = {"order": "plan", "production_order": "plan", "wc": "work_centre", "workcentre": "work_centre",
           "work-centre": "work_centre", "ncr": "nc", "warranty_claim": "claim", "service_ticket": "ticket"}
DIRECTIONS = ("backward", "forward")
TYPE_NAMES = {"serial": "Pump serial", "lot": "Material lot", "supplier": "Supplier", "work_centre": "Work centre",
              "plan": "Production order", "claim": "Warranty claim", "ticket": "Service ticket",
              "nc": "Nonconformance", "inspection": "Inspection result", "shipment": "Shipment",
              "customer": "Customer", "receipt": "Goods receipt", "incoming": "Incoming inspection",
              "subcontractor": "Subcontractor", "machine": "Machine", "defect": "Defect code", "item": "Item"}
PLURALS = {"serial": "pumps", "lot": "lots", "supplier": "suppliers", "work_centre": "work centres",
           "plan": "production orders", "claim": "warranty claims", "ticket": "service tickets",
           "nc": "nonconformances", "inspection": "inspection results", "shipment": "shipments",
           "customer": "customers", "receipt": "goods receipts", "incoming": "incoming inspections",
           "subcontractor": "subcontractors", "machine": "machines", "defect": "defect codes", "item": "items"}
# the 3D view's layer of each type (the stages the Knowledge graph already draws)
STAGES = {"supplier": "bom", "lot": "bom", "receipt": "bom", "incoming": "bom", "subcontractor": "bom", "item": "bom",
          "plan": "plan", "work_centre": "plan", "machine": "plan", "inspection": "plan", "nc": "plan",
          "defect": "plan", "serial": "serial", "shipment": "shipment", "customer": "customer", "ticket": "service",
          "claim": "warranty"}
RANK_KINDS = ("supplier", "work_centre", "lot", "defect", "item")
MEASURES = ("nc", "claim")
PAGE = 10                 # items of one hop page
MAX_PAGE = 50
RANK_PAGE = 10
MAX_OFFSET = 100_000
DEFAULT_DAYS = 30         # the period of a supplier / work centre start without from / to
PATH_IDS = 5              # ids of a hop named in the path and in from_ids
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
DAY = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")
CUSTOMER_KEY = re.compile(r"\d{1,9}")
TRACE_URL = "/api/graph/trace"
SUPPLIER_LOT = "l.lot_kind = 'Supplier delivery'"
NOTE = ("The trace follows the records of the digital thread: material lots, production orders, operations, "
        "inspections, nonconformances, pump serials, shipments to the customers, service tickets and warranty "
        "claims.")

# ------------------------------------------------------------------ the SQL pieces (fixed text, never user input)
# UP: every order that built the seed orders (a lot made by an order, issued to an order of the set, adds its maker)
UP = ("WITH RECURSIVE ord (order_no) AS ({seed} UNION SELECT l.source_order_no FROM ord "
      "JOIN sim_material_issues mi ON mi.order_no = ord.order_no JOIN sim_material_lots l ON l.lot_no = mi.lot_no "
      "WHERE l.source_order_no IS NOT NULL) ")
UP_SERIAL = "SELECT order_no FROM sim_serials WHERE serial_no = %s"
UP_ORDER = "SELECT order_no FROM sim_production_orders WHERE order_no = %s"
# the orders a work centre ran in a period (no recursion: the material issued to them)
WC_ORDERS = ("WITH ord (order_no) AS (SELECT DISTINCT order_no FROM sim_operation_logs WHERE work_centre_code = %s "
             "AND run_start >= %s AND run_start < %s) ")
# DOWN: every lot made from the seed lots, every order that used one (+ extra orders), every pump of those orders
DOWN = ("WITH RECURSIVE lots (lot_no) AS ({seed} UNION SELECT o.lot_no FROM lots "
        "JOIN sim_material_issues mi ON mi.lot_no = lots.lot_no JOIN sim_material_lots o ON o.source_order_no = "
        "mi.order_no), "
        "orders (order_no) AS (SELECT DISTINCT mi.order_no FROM lots JOIN sim_material_issues mi "
        "ON mi.lot_no = lots.lot_no{extra}), "
        "pumps (serial_no) AS (SELECT DISTINCT s.serial_no FROM orders JOIN sim_serials s ON s.order_no = "
        "orders.order_no{exclude}) ")
DOWN_LOT = "SELECT lot_no FROM sim_material_lots WHERE lot_no = %s"
DOWN_ORDER_LOTS = "SELECT lot_no FROM sim_material_lots WHERE source_order_no = %s"
DOWN_ORDER_SELF = " UNION SELECT order_no FROM sim_production_orders WHERE order_no = %s"
DOWN_SUPPLIER = ("SELECT lot_no FROM sim_material_lots WHERE supplier_id = %s AND received_at >= %s "
                 "AND received_at < %s")
DOWN_WC = ("SELECT l.lot_no FROM sim_operation_logs ol JOIN sim_material_lots l ON l.source_order_no = ol.order_no "
           "WHERE ol.work_centre_code = %s AND ol.run_start >= %s AND ol.run_start < %s")
DOWN_WC_SELF = (" UNION SELECT order_no FROM sim_operation_logs WHERE work_centre_code = %s AND run_start >= %s "
                "AND run_start < %s")
DOWN_EXCLUDE = " WHERE s.serial_no <> %s"

# the columns of each kind of row (positional: the SQL lists them in this order, then COUNT(*) OVER ())
C_ORDER = ("order_no", "order_level", "item_code", "parent_order_no", "top_order_no", "actual_finish", "status")
S_ORDER = "o.order_no, o.order_level, o.item_code, o.parent_order_no, o.top_order_no, o.actual_finish, o.status"
C_SERIAL = ("serial_no", "item_code", "order_no", "status", "released_at")
S_SERIAL = "s.serial_no, s.item_code, s.order_no, s.status, s.released_at"
C_NC = ("nc_no", "order_no", "op_no", "item_code", "lot_no", "defect_code", "defect_description", "detected_at",
        "status")
S_NC = ("nc.nc_no, nc.order_no, nc.op_no, nc.item_code, nc.lot_no, nc.defect_code, nc.defect_description, "
        "nc.detected_at, nc.status")
C_CHECK = ("result_id", "order_no", "op_no", "plan_id", "characteristic", "measured_value", "result", "measured_at",
           "nc_no", "serial_no")
S_CHECK = ("ir.result_id, ir.order_no, ir.op_no, ir.plan_id, ip.characteristic, ir.measured_value, ir.result, "
           "ir.measured_at, ir.nc_no, ir.serial_no")
J_PLAN = "LEFT JOIN sim_inspection_plans ip ON ip.plan_id = ir.plan_id"
C_TICKET = ("ticket_no", "serial_no", "opened_at", "category", "severity", "claim_no", "customer_id")
S_TICKET = "t.ticket_no, t.serial_no, t.opened_at, t.category, t.severity, t.claim_no, t.customer_id"
C_CLAIM = ("claim_no", "serial_no", "claim_date", "failure_mode", "decision", "suspected_item_code",
           "suspected_lot_no", "customer_id")
S_CLAIM = ("w.claim_no, w.serial_no, w.claim_date, w.failure_mode, w.decision, w.suspected_item_code, "
           "w.suspected_lot_no, w.customer_id")
C_LOT = ("lot_no", "item_code", "lot_kind", "supplier_id", "supplier_name", "source_order_no", "received_at")
S_LOT = "l.lot_no, l.item_code, l.lot_kind, l.supplier_id, s.supplier_name, l.source_order_no, l.received_at"
J_SUPPLIER = "LEFT JOIN sim_suppliers s ON s.supplier_id = l.supplier_id"
C_WC = ("work_centre_code", "work_centre_name", "machine_id", "machine_name", "operations", "orders")
C_SHIPMENT = ("shipment_no", "shipped_at", "customer_id", "customer_name", "status", "pumps")
C_CUSTOMER = ("customer_id", "customer_name", "city", "state", "pumps", "shipments")
J_ALLOC = ("JOIN sim_serial_allocations a ON a.serial_no = pumps.serial_no AND a.shipment_no IS NOT NULL "
           "LEFT JOIN dim_customers cu ON cu.customer_id = a.customer_id")
J_WC = ("LEFT JOIN sim_work_centres wc ON wc.work_centre_code = ol.work_centre_code "
        "LEFT JOIN sim_machines m ON m.machine_id = wc.machine_id")

# the tables a trace reads (the tests check every SQL names only these)
TABLES = frozenset((
    "sim_suppliers", "sim_subcontractors", "sim_material_lots", "sim_goods_receipts", "sim_incoming_inspections",
    "sim_outside_process_orders", "sim_material_issues", "sim_production_orders", "sim_operation_logs",
    "sim_work_centres", "sim_machines", "sim_inspection_results", "sim_inspection_plans", "sim_nonconformances",
    "sim_serials", "sim_as_built_lines", "sim_serial_allocations", "sim_shipments", "sim_service_tickets",
    "sim_warranty_claims", "sim_items", "dim_customers"))


# ------------------------------------------------------------------ small helpers
_rows = graph_lifecycle._rows


def _day(value):
    return value.strftime("%d-%b-%Y") if isinstance(value, datetime.date) else ""


def _json(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat(sep=" ") if isinstance(value, datetime.datetime) else value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _plural(n, kind):
    one = TYPE_NAMES[kind].lower()
    return f"{n:,} {one if n == 1 else PLURALS[kind]}"


def _join(*parts):
    # 19-Dec (step 3): a part written "x is not None and ..." is False when x is missing - left out, never "False"
    return " · ".join(str(p) for p in parts if p is not None and p is not False and p != "")


# 23-Dec: a production order and a lot say what they are of: a product, an assembly or a machined part; a lot a supplier
# delivered or one made here
ORDER_NAMES = {graph_bom.FINISHED: "Product order", "Subassembly": "Assembly order",
               graph_bom.MACHINED: "Machined part order"}
LOT_NAMES = {"Supplier delivery": "Supplier lot", "Production receipt": "In-house lot"}


def _node(kind, key, label="", sub="", simulated=True, **data):
    return {"id": f"{kind}:{key}", "type": kind, "type_name": TYPE_NAMES[kind], "key": str(key),
            "label": str(label or key), "sub": str(sub or ""), "stage": STAGES[kind], "simulated": simulated,
            "kind": "simulated" if simulated else "real",
            "data": {name: _json(value) for name, value in data.items() if value not in (None, "")}}


def _name(text):
    """A generated name as the page shows it (graph_bom.plain_name: no 'Synthetic' head or '(synthetic item)' tag);
    23-Dec: a work centre's stored name still has the page's old name, Machine Health."""
    return graph_bom.plain_name(text).replace("Machine Health", "Machine Maintenance")


# ------------------------------------------------------------------ the nodes of each kind of row
def serial_node(r):
    return _node("serial", r["serial_no"], r["serial_no"],
                 _join(r.get("item_code"), r.get("status"), _day(r.get("released_at")) and
                       f"released {_day(r.get('released_at'))}"), **r)


def plan_node(r):
    node = _node("plan", r["order_no"], r["order_no"],
                 _join(graph_bom.type_words(r.get("order_level")), r.get("item_code"), _day(r.get("actual_finish")) and
                       f"finished {_day(r.get('actual_finish'))}", r.get("status")), **r)
    node["type_name"] = ORDER_NAMES.get(r.get("order_level"), node["type_name"])
    return node


def lot_node(r):
    source = (_name(r.get("supplier_name")) or r.get("supplier_id")) if r.get("supplier_id") else (
        f"made by {r['source_order_no']}" if r.get("source_order_no") else "")
    data = {**r, "supplier_name": _name(r.get("supplier_name"))}
    node = _node("lot", r["lot_no"], r["lot_no"], _join(r.get("role"), r.get("item_code"), r.get("lot_kind"), source),
                 **data)
    node["type_name"] = LOT_NAMES.get(r.get("lot_kind"), node["type_name"])
    return node


def supplier_node(r):
    return _node("supplier", r["supplier_id"], _name(r.get("supplier_name")) or r["supplier_id"],
                 _join(r["supplier_id"], r.get("lots") is not None and _plural(int(r["lots"]), "lot")),
                 **{**r, "supplier_name": _name(r.get("supplier_name"))})


def work_centre_node(r):
    machine = r.get("machine_id")
    data = {**r, "work_centre_name": _name(r.get("work_centre_name"))}
    return _node("work_centre", r["work_centre_code"], r["work_centre_code"],
                 _join(_name(r.get("work_centre_name")),
                       machine and f"machine {machine} {r.get('machine_name') or ''}".strip(),
                       r.get("operations") is not None and f"{int(r['operations']):,} operations"), **data)


def nc_node(r):
    return _node("nc", r["nc_no"], r["nc_no"],
                 _join(r.get("defect_code"), r.get("defect_description"), _day(r.get("detected_at")),
                       r.get("order_no") and f"order {r['order_no']}"), **r)


def check_node(r):
    return _node("inspection", r["result_id"], r["result_id"],
                 _join(r.get("characteristic"), r.get("result"), r.get("measured_value"),
                       _day(r.get("measured_at")), r.get("nc_no") and f"NC {r['nc_no']}"), **r)


def shipment_node(r):
    return _node("shipment", r["shipment_no"], r["shipment_no"],
                 _join(r.get("customer_name"), _day(r.get("shipped_at")) and f"shipped {_day(r.get('shipped_at'))}",
                       r.get("status"), r.get("pumps") is not None and _plural(int(r["pumps"]), "serial")), **r)


def customer_node(r):
    return _node("customer", r["customer_id"], r.get("customer_name") or r["customer_id"],
                 _join(r.get("city"), r.get("state"), r.get("pumps") is not None and _plural(int(r["pumps"]), "serial")),
                 simulated=False, **r)


def ticket_node(r):
    return _node("ticket", r["ticket_no"], r["ticket_no"],
                 _join(r.get("category"), r.get("severity"), _day(r.get("opened_at")), r.get("serial_no"),
                       r.get("claim_no") and f"claim {r['claim_no']}"), **r)


def claim_node(r):
    return _node("claim", r["claim_no"], r["claim_no"],
                 _join(r.get("failure_mode"), r.get("decision"), _day(r.get("claim_date")), r.get("serial_no")), **r)


def receipt_node(r):
    return _node("receipt", r["grn_no"], r["grn_no"],
                 _join(r.get("grn_kind"), r.get("vendor_id"), _day(r.get("received_at")),
                       r.get("rejected_qty") and f"rejected {r['rejected_qty']}"), **r)


def incoming_node(r):
    return _node("incoming", r["inspection_no"], r["inspection_no"],
                 _join(r.get("result"), _day(r.get("inspected_at")), r.get("reason"), r.get("disposition")), **r)


def subcontractor_node(r):
    return _node("subcontractor", r["vendor_id"], _name(r.get("vendor_name")) or r["vendor_id"],
                 _join(r["vendor_id"], r.get("operation"), r.get("orders") and f"{int(r['orders'])} outside process"),
                 **{**r, "vendor_name": _name(r.get("vendor_name"))})


def machine_node(r):
    return _node("machine", r["machine_id"], r.get("machine_name") or r["machine_id"],
                 _join(r["machine_id"], r.get("machine_type")), **r)


# ------------------------------------------------------------------ checking what the API was given
def parse_start(value):
    """'claim:CLM-00683' -> ('claim', 'CLM-00683'); aliases order:, wc: ...; BadRequest otherwise."""
    text = str(value or "").strip()
    head, colon, rest = text.partition(":")
    kind = ALIASES.get(head.strip().lower(), head.strip().lower())
    if not colon or kind not in START_TYPES:
        raise kg.BadRequest("Start the trace from a record id: " + ", ".join(f"{k}:..." for k in START_TYPES)
                            + " (e.g. claim:CLM-00683, serial:SN-TP-1351-001, lot:LOT-PP-BRG-L-001).")
    key = rest.strip()
    if not KEY.fullmatch(key):
        raise kg.BadRequest(f"A {TYPE_NAMES[kind].lower()} id is letters, digits and - . _ / (at most 40).")
    return kind, key.upper()


def parse_direction(value):
    direction = str(value or "").strip().lower()
    if direction not in DIRECTIONS:
        raise kg.BadRequest("Give direction=backward (where it came from) or direction=forward (where it went).")
    return direction


def parse_choice(value, allowed, what):
    text = str(value or "").strip().lower()
    if text not in allowed:
        raise kg.BadRequest(f"Give {what}: {' or '.join(allowed)}.")
    return text


def _parse_day(value, last):
    text = str(value or "").strip()
    if not text:
        return None
    match = DAY.fullmatch(text)
    try:
        if not match:
            raise ValueError
        year = int(match.group(1))
        if not match.group(2):  # a whole year
            return datetime.date(year, 12, 31) if last else datetime.date(year, 1, 1)
        month = int(match.group(2))
        if match.group(3):
            return datetime.date(year, month, int(match.group(3)))
        first = datetime.date(year, month, 1)
        if not last:
            return first
        return (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
    except ValueError:
        raise kg.BadRequest(f"'{text[:20]}' is not a day: write YYYY-MM-DD, YYYY-MM or YYYY.") from None


def parse_period(date_from, date_to):
    """(first day, last day) - both inclusive, either None; BadRequest for a bad day or from after to."""
    first, last = _parse_day(date_from, False), _parse_day(date_to, True)
    if first and last and first > last:
        raise kg.BadRequest("The period's from day is after its to day.")
    return first, last


def _bounds(first, last):
    """The SQL bounds [from, to + 1 day) as ISO text (a whole day included)."""
    return first.isoformat(), (last + datetime.timedelta(days=1)).isoformat()


# ------------------------------------------------------------------ one hop
class Hop:
    """A hop of a trace: its names and its query run(offset, limit) -> (count, [node], totals)."""

    def __init__(self, name, frm, to, link, via, sql, title, run, filter_text=""):
        self.name, self.frm, self.to, self.link, self.via, self.sql = name, frm, to, link, via, sql
        self.title, self.run, self.filter = title, run, filter_text


def _page(sql, params, names, make, offset, limit, windows=0):
    """(count, [node], [extra window values]) of one page: sql ends with its ORDER BY and lists names, then
    COUNT(*) OVER () (the count before the page is cut), then `windows` more window values."""
    rows = _rows(sql + " LIMIT %s OFFSET %s", [*params, limit, offset], limit)
    if not rows and offset:  # past the end: still say how many there are
        rows, keep = _rows(sql + " LIMIT %s OFFSET %s", [*params, 1, 0], 1), False
    else:
        keep = True
    width = len(names)
    count = int(rows[0][width] or 0) if rows else 0
    extra = [rows[0][width + 1 + i] for i in range(windows)] if rows else [None] * windows
    items = [make(dict(zip(names, row[:width]))) for row in rows] if keep else []
    return count, items, extra


def _one(sql, params, names, make):
    """A hop of at most a few rows (the start's own links): (count, [node], {})."""
    rows = _rows(sql, params, MAX_PAGE)
    return len(rows), [make(dict(zip(names, row[:len(names)]))) for row in rows], {}


# ------------------------------------------------------------------ the hop builders (each returns a run function)
def _orders_run(prefix, params):
    sql = (f"{prefix}SELECT {S_ORDER}, COUNT(*) OVER () FROM ord JOIN sim_production_orders o "
           "ON o.order_no = ord.order_no ORDER BY o.order_no")
    return lambda offset, limit: (*_page(sql, params, C_ORDER, plan_node, offset, limit)[:2], {})


def _supplier_lots_run(prefix, params):
    sql = (f"{prefix}SELECT l.lot_no, MAX(l.item_code), MAX(l.lot_kind), MAX(l.supplier_id), MAX(s.supplier_name), "
           "MAX(l.source_order_no), MAX(l.received_at), COUNT(*) OVER () FROM ord "
           "JOIN sim_material_issues mi ON mi.order_no = ord.order_no "
           f"JOIN sim_material_lots l ON l.lot_no = mi.lot_no AND {SUPPLIER_LOT} {J_SUPPLIER} "
           "GROUP BY l.lot_no ORDER BY MAX(l.supplier_id), l.lot_no")
    return lambda offset, limit: (*_page(sql, params, C_LOT, lot_node, offset, limit)[:2], {})


def _suppliers_run(prefix, params):
    sql = (f"{prefix}SELECT l.supplier_id, MAX(s.supplier_name), COUNT(DISTINCT l.lot_no), COUNT(*) OVER (), "
           "SUM(COUNT(DISTINCT l.lot_no)) OVER () FROM ord JOIN sim_material_issues mi ON mi.order_no = ord.order_no "
           f"JOIN sim_material_lots l ON l.lot_no = mi.lot_no AND {SUPPLIER_LOT} {J_SUPPLIER} "
           "GROUP BY l.supplier_id ORDER BY l.supplier_id")

    def run(offset, limit):
        count, items, (lots,) = _page(sql, params, ("supplier_id", "supplier_name", "lots"), supplier_node, offset,
                                      limit, 1)
        return count, items, {"supplier_lots": int(lots or 0)}
    return run


def _work_centres_run(prefix, params):
    sql = (f"{prefix}SELECT ol.work_centre_code, MAX(wc.work_centre_name), MAX(wc.machine_id), MAX(m.machine_name), "
           "COUNT(*), COUNT(DISTINCT ol.order_no), COUNT(*) OVER () FROM ord "
           f"JOIN sim_operation_logs ol ON ol.order_no = ord.order_no {J_WC} "
           "GROUP BY ol.work_centre_code ORDER BY ol.work_centre_code")

    def run(offset, limit):
        count, items, _ = _page(sql, params, C_WC, work_centre_node, offset, limit)
        return count, items, {"with_machine": [n["key"] for n in items if n["data"].get("machine_id")]}
    return run


def _ncs_run(prefix, params):
    sql = (f"{prefix}SELECT {S_NC}, COUNT(*) OVER () FROM ord JOIN sim_nonconformances nc "
           "ON nc.order_no = ord.order_no ORDER BY nc.nc_no")
    return lambda offset, limit: (*_page(sql, params, C_NC, nc_node, offset, limit)[:2], {})


def _failed_checks_run(prefix, params):
    sql = (f"{prefix}SELECT {S_CHECK}, COUNT(*) OVER () FROM ord JOIN sim_inspection_results ir "
           f"ON ir.order_no = ord.order_no {J_PLAN} WHERE ir.result <> 'Pass' ORDER BY ir.result_id")
    return lambda offset, limit: (*_page(sql, params, C_CHECK, check_node, offset, limit)[:2], {})


def _down_runs(prefix, params, exclude_claim=None):
    """{name: run} of the forward hops over the DOWN sets (prefix = DOWN with its seed, params its parameters)."""
    used = (f"{prefix}SELECT {S_ORDER}, COUNT(*) OVER () FROM orders JOIN sim_production_orders o "
            "ON o.order_no = orders.order_no ORDER BY o.order_no")
    pumps = (f"{prefix}SELECT {S_SERIAL}, COUNT(*) OVER () FROM pumps JOIN sim_serials s "
             "ON s.serial_no = pumps.serial_no ORDER BY s.serial_no")
    ships = (f"{prefix}SELECT a.shipment_no, MAX(sh.shipped_at), MAX(a.customer_id), MAX(cu.customer_name), "
             "MAX(sh.status), COUNT(DISTINCT a.serial_no), COUNT(*) OVER (), SUM(COUNT(DISTINCT a.serial_no)) OVER () "
             f"FROM pumps {J_ALLOC} LEFT JOIN sim_shipments sh ON sh.shipment_no = a.shipment_no "
             "GROUP BY a.shipment_no ORDER BY a.shipment_no")
    customers = (f"{prefix}SELECT a.customer_id, MAX(cu.customer_name), MAX(cu.city), "
                 "MAX(COALESCE(cu.state, cu.country)), COUNT(DISTINCT a.serial_no), COUNT(DISTINCT a.shipment_no), "
                 f"COUNT(*) OVER (), SUM(COUNT(DISTINCT a.serial_no)) OVER () FROM pumps {J_ALLOC} "
                 "GROUP BY a.customer_id ORDER BY COUNT(DISTINCT a.serial_no) DESC, MAX(cu.customer_name), "
                 "a.customer_id")
    tickets = (f"{prefix}SELECT {S_TICKET}, COUNT(*) OVER () FROM pumps JOIN sim_service_tickets t "
               "ON t.serial_no = pumps.serial_no ORDER BY t.ticket_no")
    claims = (f"{prefix}SELECT {S_CLAIM}, COUNT(*) OVER () FROM pumps JOIN sim_warranty_claims w "
              "ON w.serial_no = pumps.serial_no" + (" WHERE w.claim_no <> %s" if exclude_claim else "")
              + " ORDER BY w.claim_no")
    claim_params = [*params, exclude_claim] if exclude_claim else params

    def shipped(sql, names, make):
        def run(offset, limit):
            count, items, (total,) = _page(sql, params, names, make, offset, limit, 1)
            return count, items, {"pumps_shipped": int(total or 0)}
        return run
    return {"used_in": lambda o, n: (*_page(used, params, C_ORDER, plan_node, o, n)[:2], {}),
            "pumps": lambda o, n: (*_page(pumps, params, C_SERIAL, serial_node, o, n)[:2], {}),
            "shipments": shipped(ships, C_SHIPMENT, shipment_node),
            "customers": shipped(customers, C_CUSTOMER, customer_node),
            "tickets": lambda o, n: (*_page(tickets, params, C_TICKET, ticket_node, o, n)[:2], {}),
            "claims": lambda o, n: (*_page(claims, claim_params, C_CLAIM, claim_node, o, n)[:2], {})}


def _down(seed, seed_params, extra="", extra_params=(), exclude_serial=None):
    """(prefix, params) of DOWN from a seed (a SELECT of lot_no), extra orders, a serial left out."""
    prefix = DOWN.format(seed=seed, extra=extra, exclude=DOWN_EXCLUDE if exclude_serial else "")
    return prefix, [*seed_params, *extra_params, *([exclude_serial] if exclude_serial else [])]


# ------------------------------------------------------------------ the start's own record (404) and its links
RECORDS = {
    "serial": ("SELECT s.serial_no, s.item_code, s.order_no, s.status, s.released_at FROM sim_serials s "
               "WHERE s.serial_no = %s", C_SERIAL, serial_node),
    "lot": (f"SELECT {S_LOT} FROM sim_material_lots l {J_SUPPLIER} WHERE l.lot_no = %s", C_LOT, lot_node),
    "supplier": ("SELECT s.supplier_id, s.supplier_name FROM sim_suppliers s WHERE s.supplier_id = %s",
                 ("supplier_id", "supplier_name"), supplier_node),
    "work_centre": ("SELECT wc.work_centre_code, wc.work_centre_name, wc.machine_id, m.machine_name FROM "
                    "sim_work_centres wc LEFT JOIN sim_machines m ON m.machine_id = wc.machine_id "
                    "WHERE wc.work_centre_code = %s", C_WC[:4], work_centre_node),
    "plan": (f"SELECT {S_ORDER} FROM sim_production_orders o WHERE o.order_no = %s", C_ORDER, plan_node),
    "claim": (f"SELECT {S_CLAIM}, w.ticket_no FROM sim_warranty_claims w WHERE w.claim_no = %s",
              (*C_CLAIM, "ticket_no"), claim_node),
    "ticket": (f"SELECT {S_TICKET}, t.shipment_no FROM sim_service_tickets t WHERE t.ticket_no = %s",
               (*C_TICKET, "shipment_no"), ticket_node),
    "nc": (f"SELECT {S_NC} FROM sim_nonconformances nc WHERE nc.nc_no = %s", C_NC, nc_node),
}


def record(kind, key):
    """(row dict, node) of the start, NotFound when there is no such record (kept CACHE_SECONDS)."""
    def make():
        sql, names, _ = RECORDS[kind]
        rows = _rows(sql, [key], 1)
        return dict(zip(names, rows[0])) if rows else None
    row = kg._cached(("trace", "record", kind, key), make)
    if row is None:
        raise kg.NotFound(f"No {TYPE_NAMES[kind].lower()} {key} in the production and service records.")
    return dict(row), RECORDS[kind][2](dict(row))


def _serial_order_run(serial):
    sql = (f"SELECT {S_ORDER}, s.released_at FROM sim_serials s JOIN sim_production_orders o "
           "ON o.order_no = s.order_no WHERE s.serial_no = %s")
    return lambda offset, limit: _one(sql, [serial], (*C_ORDER, "released_at"), plan_node)


def _as_built_run(serial):
    sql = ("SELECT a.lot_no, l.item_code, l.lot_kind, l.supplier_id, s.supplier_name, l.source_order_no, "
           "l.received_at, a.role, a.component_item_code, a.component_serial, a.line, COUNT(*) OVER () "
           f"FROM sim_as_built_lines a LEFT JOIN sim_material_lots l ON l.lot_no = a.lot_no {J_SUPPLIER} "
           "WHERE a.serial_no = %s AND a.lot_no IS NOT NULL ORDER BY a.line")
    names = (*C_LOT, "role", "component_item_code", "component_serial", "line")

    def make(r):
        r["item_code"] = r["item_code"] or r["component_item_code"]
        return lot_node(r)
    return lambda offset, limit: (*_page(sql, [serial], names, make, offset, limit)[:2], {})


def _inspections_run(serial):
    sql = (f"SELECT {S_CHECK}, COUNT(*) OVER (), SUM(CASE WHEN ir.result <> 'Pass' THEN 1 ELSE 0 END) OVER () "
           f"FROM sim_inspection_results ir {J_PLAN} WHERE ir.serial_no = %s "
           "ORDER BY CASE WHEN ir.result = 'Pass' THEN 1 ELSE 0 END, ir.result_id")

    def run(offset, limit):
        count, items, (failed,) = _page(sql, [serial], C_CHECK, check_node, offset, limit, 1)
        return count, items, {"failed": int(failed or 0)}
    return run


def _allocation_runs(serial):
    """The serial's shipment(s) and customer(s) (sim_serial_allocations by serial_no)."""
    ship = ("SELECT a.shipment_no, sh.shipped_at, a.customer_id, cu.customer_name, sh.status FROM "
            "sim_serial_allocations a LEFT JOIN sim_shipments sh ON sh.shipment_no = a.shipment_no "
            "LEFT JOIN dim_customers cu ON cu.customer_id = a.customer_id WHERE a.serial_no = %s "
            "AND a.shipment_no IS NOT NULL ORDER BY a.shipment_no")
    cust = ("SELECT a.customer_id, MAX(cu.customer_name), MAX(cu.city), MAX(COALESCE(cu.state, cu.country)) FROM "
            "sim_serial_allocations a LEFT JOIN dim_customers cu ON cu.customer_id = a.customer_id "
            "WHERE a.serial_no = %s AND a.customer_id IS NOT NULL GROUP BY a.customer_id ORDER BY a.customer_id")
    return (lambda o, n: _one(ship, [serial], C_SHIPMENT[:5], shipment_node),
            lambda o, n: _one(cust, [serial], C_CUSTOMER[:4], customer_node))


def _serial_records_run(table, serial, exclude=None):
    if table == "ticket":
        sql = (f"SELECT {S_TICKET}, COUNT(*) OVER () FROM sim_service_tickets t WHERE t.serial_no = %s "
               "ORDER BY t.ticket_no")
        return lambda o, n: (*_page(sql, [serial], C_TICKET, ticket_node, o, n)[:2], {})
    sql = (f"SELECT {S_CLAIM}, COUNT(*) OVER () FROM sim_warranty_claims w WHERE w.serial_no = %s"
           + (" AND w.claim_no <> %s" if exclude else "") + " ORDER BY w.claim_no")
    params = [serial, exclude] if exclude else [serial]
    return lambda o, n: (*_page(sql, params, C_CLAIM, claim_node, o, n)[:2], {})


def _lot_run(lot):
    sql = f"SELECT {S_LOT} FROM sim_material_lots l {J_SUPPLIER} WHERE l.lot_no = %s"
    return lambda o, n: _one(sql, [lot], C_LOT, lot_node)


def _lot_supplier_run(lot):
    sql = ("SELECT s.supplier_id, s.supplier_name FROM sim_material_lots l JOIN sim_suppliers s "
           "ON s.supplier_id = l.supplier_id WHERE l.lot_no = %s")
    return lambda o, n: _one(sql, [lot], ("supplier_id", "supplier_name"), supplier_node)


def _lot_maker_run(lot):
    sql = (f"SELECT {S_ORDER} FROM sim_material_lots l JOIN sim_production_orders o ON o.order_no = l.source_order_no "
           "WHERE l.lot_no = %s")
    return lambda o, n: _one(sql, [lot], C_ORDER, plan_node)


def _receipts_run(where, params):
    sql = ("SELECT g.grn_no, g.grn_kind, g.po_no, g.vendor_id, g.received_at, g.delivered_qty, g.accepted_qty, "
           f"g.rejected_qty, COUNT(*) OVER () FROM sim_goods_receipts g WHERE {where} ORDER BY g.received_at, g.grn_no")
    names = ("grn_no", "grn_kind", "po_no", "vendor_id", "received_at", "delivered_qty", "accepted_qty", "rejected_qty")
    return lambda o, n: (*_page(sql, params, names, receipt_node, o, n)[:2], {})


def _incoming_run(join, where, params):
    sql = ("SELECT i.inspection_no, i.grn_no, i.lot_no, i.inspected_at, i.result, i.rejected_qty, i.reason, "
           "i.disposition, COUNT(*) OVER (), SUM(CASE WHEN i.result <> 'Accepted' THEN 1 ELSE 0 END) OVER () "
           f"FROM sim_incoming_inspections i {join} WHERE {where} ORDER BY i.inspected_at, i.inspection_no")
    names = ("inspection_no", "grn_no", "lot_no", "inspected_at", "result", "rejected_qty", "reason", "disposition")

    def run(offset, limit):
        count, items, (rejected,) = _page(sql, params, names, incoming_node, offset, limit, 1)
        return count, items, {"not_accepted": int(rejected or 0)}
    return run


def _subcontractors_run(lot):
    sql = ("SELECT p.vendor_id, MAX(sc.vendor_name), MAX(p.operation), COUNT(*), COUNT(*) OVER () "
           "FROM sim_outside_process_orders p LEFT JOIN sim_subcontractors sc ON sc.vendor_id = p.vendor_id "
           "WHERE p.lot_no = %s GROUP BY p.vendor_id ORDER BY p.vendor_id")
    names = ("vendor_id", "vendor_name", "operation", "orders")
    return lambda o, n: (*_page(sql, [lot], names, subcontractor_node, o, n)[:2], {})


def _lot_ncs_run(lot):
    sql = f"SELECT {S_NC}, COUNT(*) OVER () FROM sim_nonconformances nc WHERE nc.lot_no = %s ORDER BY nc.nc_no"
    return lambda o, n: (*_page(sql, [lot], C_NC, nc_node, o, n)[:2], {})


def _lot_claims_run(lot):
    sql = (f"SELECT {S_CLAIM}, COUNT(*) OVER () FROM sim_warranty_claims w WHERE w.suspected_lot_no = %s "
           "ORDER BY w.claim_no")
    return lambda o, n: (*_page(sql, [lot], C_CLAIM, claim_node, o, n)[:2], {})


def _defects(sql_from, params):
    """[{defect_code, count}] - the commonest defect codes of these NCs (the first 5)."""
    rows = _rows(f"SELECT nc.defect_code, COUNT(*) FROM {sql_from} GROUP BY nc.defect_code "
                 "ORDER BY COUNT(*) DESC, nc.defect_code LIMIT 5", params, 5)
    return [{"defect_code": code, "count": int(n or 0)} for code, n in rows]


def _supplier_runs(sid, lo, hi):
    lots = ("SELECT l.lot_no, l.item_code, l.lot_kind, l.supplier_id, s.supplier_name, l.source_order_no, "
            f"l.received_at, COUNT(*) OVER () FROM sim_material_lots l {J_SUPPLIER} WHERE l.supplier_id = %s "
            "AND l.received_at >= %s AND l.received_at < %s ORDER BY l.received_at DESC, l.lot_no")
    nc_from = ("sim_nonconformances nc JOIN sim_material_lots l ON l.lot_no = nc.lot_no WHERE l.supplier_id = %s "
               "AND nc.detected_at >= %s AND nc.detected_at < %s")
    ncs = f"SELECT {S_NC}, COUNT(*) OVER () FROM {nc_from} ORDER BY nc.nc_no"
    claims = (f"SELECT {S_CLAIM}, COUNT(*) OVER () FROM sim_warranty_claims w JOIN sim_material_lots l "
              "ON l.lot_no = w.suspected_lot_no WHERE l.supplier_id = %s AND w.claim_date >= %s AND w.claim_date < %s "
              "ORDER BY w.claim_no")
    params = [sid, lo, hi]

    def nc_run(offset, limit):
        count, items, _ = _page(ncs, params, C_NC, nc_node, offset, limit)
        return count, items, {"top_defects": _defects(nc_from, params) if count else []}
    return {"lots": lambda o, n: (*_page(lots, params, C_LOT, lot_node, o, n)[:2], {}), "ncs": nc_run,
            "claims": lambda o, n: (*_page(claims, params, C_CLAIM, claim_node, o, n)[:2], {})}


def _wc_runs(code, lo, hi):
    orders = ("SELECT ol.order_no, MAX(o.order_level), MAX(o.item_code), MAX(o.parent_order_no), "
              "MAX(o.top_order_no), MIN(ol.run_start), MAX(o.status), COUNT(*) OVER () FROM sim_operation_logs ol "
              "JOIN sim_production_orders o ON o.order_no = ol.order_no WHERE ol.work_centre_code = %s "
              "AND ol.run_start >= %s AND ol.run_start < %s GROUP BY ol.order_no "
              "ORDER BY MIN(ol.run_start) DESC, ol.order_no")
    names = ("order_no", "order_level", "item_code", "parent_order_no", "top_order_no", "run_start", "status")
    nc_from = ("sim_nonconformances nc JOIN sim_operation_logs ol ON ol.order_no = nc.order_no AND ol.op_no = nc.op_no "
               "WHERE ol.work_centre_code = %s AND nc.detected_at >= %s AND nc.detected_at < %s")
    ncs = f"SELECT {S_NC}, COUNT(*) OVER () FROM {nc_from} ORDER BY nc.nc_no"
    params = [code, lo, hi]

    def nc_run(offset, limit):
        count, items, _ = _page(ncs, params, C_NC, nc_node, offset, limit)
        return count, items, {"top_defects": _defects(nc_from, params) if count else []}
    return {"orders": lambda o, n: (*_page(orders, params, names, plan_node, o, n)[:2], {}), "ncs": nc_run}


# ------------------------------------------------------------------ the hops of each start and direction
class Plan:
    """The hops of one trace, in order."""

    def __init__(self, kind, key, direction, row, node, period):
        self.kind, self.key, self.direction, self.row, self.node, self.period = kind, key, direction, row, node, period
        self.start_id = node["id"]
        self.hops, self.notes = [], []

    def add(self, name, frm, to, link, via, sql, title, run, filter_text=""):
        self.hops.append(Hop(name, frm, to, link, via, sql, title, run, filter_text))

    def after(self, name):
        return f"hop:{name}"


def _backward_from_orders(p, prefix, params, frm, what, with_wc=True, with_checks=True):
    """The backward hops over an `ord` set: its orders, the supplier lots issued to them, their suppliers, the work
    centres, the failed checks and the NCs."""
    p.add("orders", frm, "plan", "MADE_FROM", "sim_material_issues.lot_no -> sim_material_lots.source_order_no "
          "(recursive)" if "RECURSIVE" in prefix else "sim_operation_logs.order_no", "up_orders" if "RECURSIVE" in
          prefix else "work_centre_orders", f"production orders {what}", _orders_run(prefix, params))
    p.add("supplier_lots", p.after("orders"), "lot", "USED_LOT", "sim_material_issues.order_no -> lot_no, "
          "sim_material_lots.lot_kind = 'Supplier delivery'", "orders_supplier_lots", "supplier lots issued to them",
          _supplier_lots_run(prefix, params))
    p.add("suppliers", p.after("supplier_lots"), "supplier", "SUPPLIED_BY", "sim_material_lots.supplier_id -> "
          "sim_suppliers", "lots_suppliers", "suppliers of those lots", _suppliers_run(prefix, params))
    if with_wc:
        p.add("work_centres", p.after("orders"), "work_centre", "RAN_ON", "sim_operation_logs.order_no -> "
              "work_centre_code (sim_work_centres.machine_id = the Machine Maintenance machine, 2 of 39)",
              "orders_work_centres", "work centres that ran them", _work_centres_run(prefix, params))
    if with_checks:
        p.add("failed_checks", p.after("orders"), "inspection", "FAILED_CHECK", "sim_inspection_results.order_no, "
              "result <> 'Pass'", "orders_failed_checks", "failed inspection checks of those orders",
              _failed_checks_run(prefix, params))
    p.add("ncs", p.after("orders"), "nc", "RAISED", "sim_nonconformances.order_no", "orders_ncs",
          "nonconformances raised on those orders", _ncs_run(prefix, params))


def _forward_down(p, prefix, params, frm, pumps_name="pumps", pumps_title="pumps built with it", exclude_claim=None,
                  with_orders=True):
    runs = _down_runs(prefix, params, exclude_claim)
    if with_orders:
        p.add("used_in", frm, "plan", "USED_IN", "sim_material_issues.lot_no -> order_no; sim_material_lots."
              "source_order_no (recursive, every level up)", "down_orders", "production orders that used it",
              runs["used_in"])
    p.add(pumps_name, p.after("used_in") if with_orders else frm, "serial", "BUILT", "sim_serials.order_no",
          "down_pumps", pumps_title, runs["pumps"])
    p.add("shipments", p.after(pumps_name), "shipment", "SHIPPED_IN", "sim_serial_allocations.serial_no -> "
          "shipment_no", "pumps_shipments", "shipments that carried them", runs["shipments"])
    p.add("customers", p.after("shipments"), "customer", "SHIPPED_TO", "sim_serial_allocations.customer_id -> "
          "dim_customers", "pumps_customers", "customers who received them", runs["customers"])
    p.add("tickets", p.after(pumps_name), "ticket", "SERVICE", "sim_service_tickets.serial_no", "pumps_tickets",
          "service tickets on them", runs["tickets"])
    p.add("claims", p.after(pumps_name), "claim", "WARRANTY", "sim_warranty_claims.serial_no", "pumps_claims",
          "warranty claims on them" if not exclude_claim else "other warranty claims on them", runs["claims"])


def _serial_backward(p, serial, frm):
    p.add("order", frm, "plan", "BUILT_BY", "sim_serials.order_no", "serial_order", "the order that built it",
          _serial_order_run(serial))
    p.add("as_built", frm, "lot", "AS_BUILT", "sim_as_built_lines.serial_no -> lot_no, component_serial",
          "serial_as_built", "component lots in its as-built record", _as_built_run(serial))
    p.add("inspections", frm, "inspection", "INSPECTED", "sim_inspection_results.serial_no", "serial_inspections",
          "inspection results of the pump (failed first)", _inspections_run(serial))
    _backward_from_orders(p, UP.format(seed=UP_SERIAL), [serial], p.after("order"), "that built it and its parts")


def _serial_context(p, serial, frm, ship=True):
    shipment_run, customer_run = _allocation_runs(serial)
    if ship:
        p.add("shipment", frm, "shipment", "SHIPPED_IN", "sim_serial_allocations.serial_no -> shipment_no",
              "serial_shipment", "the shipment that carried it", shipment_run)
    p.add("customer", frm, "customer", "SHIPPED_TO", "sim_serial_allocations.serial_no -> customer_id",
          "serial_customer", "the customer", customer_run)


def _claim_lot(p, lot, frm, name="suspected_lot", title="the suspected lot"):
    p.add(name, frm, "lot", "SUSPECTED_LOT", "sim_warranty_claims.suspected_lot_no", "claim_suspected_lot", title,
          _lot_run(lot) if lot else (lambda o, n: (0, [], {})))
    p.add("lot_supplier", p.after(name), "supplier", "SUPPLIED_BY", "sim_material_lots.supplier_id -> sim_suppliers",
          "lot_supplier", "its supplier", _lot_supplier_run(lot) if lot else (lambda o, n: (0, [], {})))


def _one_node(node):
    return lambda o, n: (1, [node], {})


def _ticket_run(row):
    if not row.get("ticket_no"):
        return lambda o, n: (0, [], {})
    sql = f"SELECT {S_TICKET} FROM sim_service_tickets t WHERE t.ticket_no = %s"
    return lambda o, n: _one(sql, [row["ticket_no"]], C_TICKET, ticket_node)


def _claim_of_ticket_run(row):
    if not row.get("claim_no"):
        return lambda o, n: (0, [], {})
    sql = f"SELECT {S_CLAIM} FROM sim_warranty_claims w WHERE w.claim_no = %s"
    return lambda o, n: _one(sql, [row["claim_no"]], C_CLAIM, claim_node)


def _serial_of(row):
    sql = "SELECT s.serial_no, s.item_code, s.order_no, s.status, s.released_at FROM sim_serials s WHERE s.serial_no = %s"
    return lambda o, n: _one(sql, [row["serial_no"]], C_SERIAL, serial_node)


def _plan(kind, key, direction, row, node, period):
    p = Plan(kind, key, direction, row, node, period)
    start = node["id"]
    lo, hi = _bounds(*period) if period else (None, None)
    if kind == "serial":
        if direction == "backward":
            _serial_backward(p, key, start)
        else:
            _serial_context(p, key, start)
            p.add("tickets", start, "ticket", "SERVICE", "sim_service_tickets.serial_no", "serial_tickets",
                  "service tickets", _serial_records_run("ticket", key))
            p.add("claims", start, "claim", "WARRANTY", "sim_warranty_claims.serial_no", "serial_claims",
                  "warranty claims", _serial_records_run("claim", key))
    elif kind in ("claim", "ticket"):
        claim = row if kind == "claim" else None
        p.add("serial", start, "serial", "FOR_SERIAL", f"sim_{'warranty_claims' if claim else 'service_tickets'}"
              ".serial_no", f"{kind}_serial", "the pump", _serial_of(row))
        if kind == "claim":
            p.add("ticket", start, "ticket", "SERVICE", "sim_warranty_claims.ticket_no", "claim_ticket",
                  "its service ticket", _ticket_run(row))
        else:
            p.add("claim", start, "claim", "WARRANTY", "sim_service_tickets.claim_no", "ticket_claim",
                  "its warranty claim", _claim_of_ticket_run(row))
            if row.get("claim_no"):
                claim = dict(record("claim", row["claim_no"])[0])
        lot = (claim or {}).get("suspected_lot_no")
        frm = start if kind == "claim" else p.after("claim")
        if claim:
            _claim_lot(p, lot, frm)
            if not lot:
                p.notes.append(f"Warranty claim {claim['claim_no']} names no suspected lot.")
        if direction == "backward":
            _serial_context(p, row["serial_no"], p.after("serial"))
            _serial_backward(p, row["serial_no"], p.after("serial"))
        else:
            if kind == "ticket":
                _serial_context(p, row["serial_no"], p.after("serial"))
            if lot:  # the owner's rule: claim -> suspected lot -> the other pumps of that lot -> their customers
                prefix, params = _down(DOWN_LOT, [lot], exclude_serial=row["serial_no"])
                _forward_down(p, prefix, params, p.after("suspected_lot"), "other_pumps",
                              "other pumps built with the same lot", exclude_claim=claim["claim_no"])
    elif kind == "lot":
        supplier_lot = bool(row.get("supplier_id"))
        if supplier_lot:
            p.add("supplier", start, "supplier", "SUPPLIED_BY", "sim_material_lots.supplier_id -> sim_suppliers",
                  "lot_supplier", "its supplier", _lot_supplier_run(key))
        else:
            p.add("made_by", start, "plan", "MADE_BY", "sim_material_lots.source_order_no", "lot_maker",
                  "the order that made it", _lot_maker_run(key))
        if direction == "backward":
            p.add("receipts", start, "receipt", "RECEIVED", "sim_goods_receipts.lot_no", "lot_receipts",
                  "goods receipts", _receipts_run("g.lot_no = %s", [key]))
            p.add("incoming", start, "incoming", "INSPECTED_IN", "sim_incoming_inspections.lot_no", "lot_incoming",
                  "incoming inspections", _incoming_run("", "i.lot_no = %s", [key]))
            p.add("subcontractors", start, "subcontractor", "OUTSIDE_PROCESS", "sim_outside_process_orders.lot_no -> "
                  "sim_subcontractors", "lot_subcontractors", "outside processes (subcontractors)",
                  _subcontractors_run(key))
            if not supplier_lot and row.get("source_order_no"):
                _backward_from_orders(p, UP.format(seed=UP_ORDER), [row["source_order_no"]], p.after("made_by"),
                                      "that made it and its parts")
        else:
            p.add("ncs", start, "nc", "NC_ON_LOT", "sim_nonconformances.lot_no", "lot_ncs",
                  "nonconformances on the lot", _lot_ncs_run(key))
            p.add("suspected_in", start, "claim", "SUSPECTED_IN", "sim_warranty_claims.suspected_lot_no",
                  "lot_claims", "warranty claims that suspect it", _lot_claims_run(key))
            prefix, params = _down(DOWN_LOT, [key])
            _forward_down(p, prefix, params, start)
    elif kind == "plan":
        if row.get("parent_order_no"):
            sql = f"SELECT {S_ORDER} FROM sim_production_orders o WHERE o.order_no = %s"
            p.add("parent", start, "plan", "PART_OF", "sim_production_orders.parent_order_no", "order_parent",
                  "the order it is made for", lambda o, n: _one(sql, [row["parent_order_no"]], C_ORDER, plan_node))
        if direction == "backward":
            _backward_from_orders(p, UP.format(seed=UP_ORDER), [key], start, "of it and its parts")
        else:
            prefix, params = _down(DOWN_ORDER_LOTS, [key], DOWN_ORDER_SELF, [key])
            _forward_down(p, prefix, params, start)
    elif kind == "nc":
        order = row["order_no"]
        sql = f"SELECT {S_ORDER} FROM sim_production_orders o WHERE o.order_no = %s"
        p.add("order", start, "plan", "RAISED_ON", "sim_nonconformances.order_no", "nc_order", "the production order",
              lambda o, n: _one(sql, [order], C_ORDER, plan_node))
        if direction == "backward":
            wc = (f"SELECT ol.work_centre_code, wc.work_centre_name, wc.machine_id, m.machine_name FROM "
                  f"sim_operation_logs ol {J_WC} WHERE ol.order_no = %s AND ol.op_no = %s ORDER BY ol.log_id")
            p.add("work_centre", start, "work_centre", "FOUND_AT", "sim_nonconformances.order_no + op_no -> "
                  "sim_operation_logs.work_centre_code", "nc_work_centre", "the work centre of the operation",
                  lambda o, n: _one(wc, [order, row["op_no"]], C_WC[:4], work_centre_node))
            checks = (f"SELECT {S_CHECK} FROM sim_inspection_results ir {J_PLAN} WHERE ir.order_no = %s "
                      "AND ir.nc_no = %s ORDER BY ir.result_id")
            p.add("checks", start, "inspection", "RAISED_BY", "sim_inspection_results.order_no + nc_no",
                  "nc_checks", "the failed check that raised it",
                  lambda o, n: _one(checks, [order, key], C_CHECK, check_node))
            if row.get("lot_no"):
                p.add("lot", start, "lot", "ON_LOT", "sim_nonconformances.lot_no", "nc_lot", "the material lot",
                      _lot_run(row["lot_no"]))
                p.add("lot_supplier", p.after("lot"), "supplier", "SUPPLIED_BY", "sim_material_lots.supplier_id -> "
                      "sim_suppliers", "lot_supplier", "its supplier", _lot_supplier_run(row["lot_no"]))
            _backward_from_orders(p, UP.format(seed=UP_ORDER), [order], p.after("order"), "of it and its parts",
                                  with_wc=False, with_checks=False)
        else:
            prefix, params = _down(DOWN_ORDER_LOTS, [order], DOWN_ORDER_SELF, [order])
            _forward_down(p, prefix, params, p.after("order"))
    elif kind == "supplier":
        runs = _supplier_runs(key, lo, hi)
        filter_text = f"received {_day(period[0])} to {_day(period[1])}"
        p.add("lots", start, "lot", "SUPPLIED", "sim_material_lots.supplier_id", "supplier_lots", "lots it delivered",
              runs["lots"], filter_text)
        if direction == "backward":
            p.add("receipts", start, "receipt", "RECEIVED", "sim_goods_receipts.vendor_id", "supplier_receipts",
                  "goods receipts", _receipts_run("g.vendor_id = %s AND g.received_at >= %s AND g.received_at < %s",
                                                  [key, lo, hi]), filter_text)
            p.add("incoming", start, "incoming", "INSPECTED_IN", "sim_incoming_inspections.grn_no -> "
                  "sim_goods_receipts.vendor_id", "supplier_incoming", "incoming inspections",
                  _incoming_run("JOIN sim_goods_receipts g ON g.grn_no = i.grn_no",
                                "g.vendor_id = %s AND i.inspected_at >= %s AND i.inspected_at < %s", [key, lo, hi]),
                  f"inspected {_day(period[0])} to {_day(period[1])}")
        else:
            p.add("ncs", start, "nc", "NC_ON_LOT", "sim_nonconformances.lot_no -> sim_material_lots.supplier_id",
                  "supplier_ncs", "nonconformances on its material", runs["ncs"],
                  f"detected {_day(period[0])} to {_day(period[1])}, any of its lots")
            p.add("suspected_in", start, "claim", "SUSPECTED_IN", "sim_warranty_claims.suspected_lot_no -> "
                  "sim_material_lots.supplier_id", "supplier_claims", "warranty claims that suspect its lots",
                  runs["claims"], f"claimed {_day(period[0])} to {_day(period[1])}")
            prefix, params = _down(DOWN_SUPPLIER, [key, lo, hi])
            _forward_down(p, prefix, params, p.after("lots"), pumps_title="pumps built with those lots")
    elif kind == "work_centre":
        runs = _wc_runs(key, lo, hi)
        filter_text = f"run {_day(period[0])} to {_day(period[1])}"
        if row.get("machine_id"):
            sql = "SELECT machine_id, machine_name, machine_type FROM sim_machines WHERE machine_id = %s"
            p.add("machine", start, "machine", "IS_MACHINE", "sim_work_centres.machine_id -> sim_machines",
                  "work_centre_machine", "its Machine Maintenance machine",
                  lambda o, n: _one(sql, [row["machine_id"]], ("machine_id", "machine_name", "machine_type"),
                                    machine_node))
        p.add("orders", start, "plan", "RAN", "sim_operation_logs.work_centre_code", "work_centre_orders",
              "production orders it ran", runs["orders"], filter_text)
        if direction == "backward":
            prefix, params = WC_ORDERS, [key, lo, hi]
            p.add("supplier_lots", p.after("orders"), "lot", "USED_LOT", "sim_material_issues.order_no -> lot_no, "
                  "lot_kind = 'Supplier delivery'", "orders_supplier_lots", "supplier lots issued to them",
                  _supplier_lots_run(prefix, params), filter_text)
            p.add("suppliers", p.after("supplier_lots"), "supplier", "SUPPLIED_BY", "sim_material_lots.supplier_id",
                  "lots_suppliers", "suppliers of those lots", _suppliers_run(prefix, params), filter_text)
        else:
            p.add("ncs", start, "nc", "RAISED_AT", "sim_nonconformances.order_no + op_no -> sim_operation_logs."
                  "work_centre_code", "work_centre_ncs", "nonconformances raised there", runs["ncs"],
                  f"detected {_day(period[0])} to {_day(period[1])}")
            prefix, params = _down(DOWN_WC, [key, lo, hi], DOWN_WC_SELF, [key, lo, hi])
            _forward_down(p, prefix, params, p.after("orders"), pumps_title="pumps built from what it made",
                          with_orders=False)
    return p


# ------------------------------------------------------------------ the periods and the as-of day
def _newest(kind, key):
    sql = {"supplier": "SELECT MAX(received_at) FROM sim_material_lots WHERE supplier_id = %s",
           "work_centre": "SELECT MAX(run_start) FROM sim_operation_logs WHERE work_centre_code = %s"}[kind]
    value = kg._cached(("trace", "newest", kind, key), lambda: _rows(sql, [key], 1)[0][0])
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) else None


def _period(kind, key, first, last):
    """(first, last, default) of a supplier / work centre start; None for the other starts."""
    if kind not in ("supplier", "work_centre"):
        return None
    if first and last:
        return first, last, False
    newest = _newest(kind, key) or as_of_day() or datetime.date.today()
    if first and not last:
        return first, max(first, newest), True
    last = last or newest
    return first or last - datetime.timedelta(days=DEFAULT_DAYS - 1), last, True


AS_OF_SQL = ("SELECT (SELECT MAX(detected_at) FROM sim_nonconformances), (SELECT MAX(claim_date) FROM "
             "sim_warranty_claims), (SELECT MAX(shipped_at) FROM sim_shipments)")


def as_of_day():
    """The newest day of the trace records (an NC, a claim, a shipment), or None."""
    def make():
        try:
            row = _rows(AS_OF_SQL, [], 1)[0]
        except (warehouse.QueryError, IndexError):
            return None
        days = [v.date() if isinstance(v, datetime.datetime) else v for v in row if isinstance(v, datetime.date)]
        return max(days) if days else None
    return kg._cached(("trace", "as_of"), make)


# ------------------------------------------------------------------ the reply
def _limit(value, default, most):
    return kg.parse_limit(value, default, most)


def _offset(value):
    return kg.parse_offset(value, MAX_OFFSET)


def _url(params):
    return f"{TRACE_URL}?{urlencode({k: v for k, v in params.items() if v not in (None, '')})}"


def _run_hop(p, hop, step, offset, limit, done):
    count, items, totals = hop.run(offset, limit)
    shown = len(items)
    more = offset + shown < count
    parent = done.get(hop.frm[4:]) if hop.frm.startswith("hop:") else None
    parent_ids = [n["id"] for n in parent["items"][:PATH_IDS]] if parent else (
        [hop.frm] if not hop.frm.startswith("hop:") else [])
    period = p.period
    expand = {"start": p.start_id, "direction": p.direction, "hop": hop.name, "offset": offset + shown if more else None,
              "limit": limit, "from": period[0].isoformat() if period else None,
              "to": period[1].isoformat() if period else None, "parent": hop.frm, "parent_ids": parent_ids,
              "filter": hop.filter}
    expand["url"] = _url({"start": p.start_id, "direction": p.direction, "hop": hop.name,
                          "offset": expand["offset"] if more else offset, "limit": limit, "from": expand["from"],
                          "to": expand["to"]})
    return {"hop": hop.name, "step": step, "title": hop.title, "from": hop.frm, "from_ids": parent_ids,
            "to": hop.to, "link": hop.link, "via": hop.via, "sql": hop.sql, "filter": hop.filter, "count": count,
            "offset": offset, "limit": limit, "shown": shown, "has_more": more, "items": items, "totals": totals,
            "group": {"id": f"group:{p.direction}:{p.start_id}:{hop.name}", "type": hop.to,
                      "label": _plural(count, hop.to), "count": count, "simulated": hop.to != "customer"},
            "expand": expand}


def _path_step(hop):
    return {"step": hop["step"], "hop": hop["hop"], "from": hop["from"], "to": hop["to"], "link": hop["link"],
            "via": hop["via"], "sql": hop["sql"], "count": hop["count"],
            "ids": [n["id"] for n in hop["items"][:PATH_IDS]]}


def _summary(p, hops):
    counts = {h["hop"]: h["count"] for h in hops}
    words = [f"{h['title']}: {h['count']:,}" for h in hops]
    head = f"{TYPE_NAMES[p.kind]} {p.key}, {p.direction} trace"
    if p.period:
        head += f" ({_day(p.period[0])} to {_day(p.period[1])})"
    return {"counts": counts, "text": f"{head} - " + "; ".join(words) + "." if words else head + "."}


def trace(start, direction, hop=None, offset=None, limit=None, date_from=None, date_to=None):
    """The trace reply (the module docstring). Kept CACHE_SECONDS per (start, direction, hop, offset, limit,
    period)."""
    kind, key = parse_start(start)
    direction = parse_direction(direction)
    offset = _offset(offset)
    limit = _limit(limit, PAGE, MAX_PAGE)
    first, last = parse_period(date_from, date_to)
    hop_name = str(hop or "").strip().lower()
    cache_key = ("trace", "reply", kind, key, direction, hop_name, offset, limit, str(first), str(last))
    return copy.deepcopy(kg._cached(cache_key, lambda: _reply(kind, key, direction, hop_name, offset, limit, first,
                                                               last)))


def _reply(kind, key, direction, hop_name, offset, limit, first, last):
    row, node = record(kind, key)
    period = _period(kind, key, first, last)
    p = _plan(kind, key, direction, row, node, period[:2] if period else None)
    names = [h.name for h in p.hops]
    if hop_name and hop_name not in names:
        raise kg.BadRequest(f"No hop '{hop_name[:30]}' in this trace: {', '.join(names)}.")
    if offset and not hop_name:
        raise kg.BadRequest("Give hop= with offset= (the next page of one hop).")
    done, hops = {}, []
    for step, hop in enumerate(p.hops, 1):
        if hop_name and hop.name != hop_name:
            continue
        reply = _run_hop(p, hop, step, offset if hop_name else 0, limit, done)
        done[hop.name] = reply
        hops.append(reply)
    notes = [NOTE, *p.notes]
    if period and period[2]:
        notes.append(f"Period: {_day(period[0])} to {_day(period[1])} (the {DEFAULT_DAYS} days up to the newest "
                     f"record of this {TYPE_NAMES[kind].lower()}); give from / to for another period.")
    return {"start": node, "direction": direction,
            "period": {"from": period[0].isoformat(), "to": period[1].isoformat(), "default": period[2]}
            if period else None,
            "hops": hops, "path": [_path_step(h) for h in hops], "summary": _summary(p, hops), "notes": notes,
            "as_of": _json(as_of_day())}


def backward(start, **options):
    return trace(start, "backward", **options)


def forward(start, **options):
    return trace(start, "forward", **options)


# ------------------------------------------------------------------ ranking
def _between(column, first, last):
    """(SQL condition, params) of a period on a column ('1 = 1' for none)."""
    conds, params = [], []
    if first:
        conds.append(f"{column} >= %s")
        params.append(first.isoformat())
    if last:
        conds.append(f"{column} < %s")
        params.append((last + datetime.timedelta(days=1)).isoformat())
    return " AND ".join(conds) or "1 = 1", params


# (kind, measure): (FROM ... WHERE <period> with {when}, the key, the label, the extra columns, via, the date column,
# the FROM of every measured record (for measured / unlinked))
RANKS = {
    ("supplier", "nc"): (f"sim_nonconformances nc JOIN sim_material_lots l ON l.lot_no = nc.lot_no AND {SUPPLIER_LOT} "
                         "JOIN sim_suppliers s ON s.supplier_id = l.supplier_id WHERE {when}",
                         "s.supplier_id", "MAX(s.supplier_name)", "", "sim_nonconformances.lot_no -> "
                         "sim_material_lots (supplier delivery) .supplier_id", "nc.detected_at", "sim_nonconformances nc",
                         "COUNT(*)"),
    ("supplier", "claim"): ("sim_warranty_claims w JOIN sim_material_lots l ON l.lot_no = w.suspected_lot_no AND "
                            f"{SUPPLIER_LOT} JOIN sim_suppliers s ON s.supplier_id = l.supplier_id WHERE {{when}}",
                            "s.supplier_id", "MAX(s.supplier_name)", "", "sim_warranty_claims.suspected_lot_no -> "
                            "sim_material_lots (supplier delivery) .supplier_id", "w.claim_date",
                            "sim_warranty_claims w", "COUNT(*)"),
    ("work_centre", "nc"): ("sim_nonconformances nc JOIN sim_operation_logs ol ON ol.order_no = nc.order_no AND "
                            "ol.op_no = nc.op_no LEFT JOIN sim_work_centres wc ON wc.work_centre_code = "
                            "ol.work_centre_code WHERE {when}", "ol.work_centre_code", "MAX(wc.work_centre_name)",
                            ", MAX(wc.machine_id)", "sim_nonconformances.order_no + op_no -> sim_operation_logs."
                            "work_centre_code", "nc.detected_at", "sim_nonconformances nc", "COUNT(*)"),
    ("work_centre", "claim"): ("sim_warranty_claims w JOIN sim_serials s ON s.serial_no = w.serial_no "
                               "JOIN sim_production_orders o ON o.top_order_no = s.order_no "
                               "JOIN sim_operation_logs ol ON ol.order_no = o.order_no LEFT JOIN sim_work_centres wc "
                               "ON wc.work_centre_code = ol.work_centre_code WHERE {when}", "ol.work_centre_code",
                               "MAX(wc.work_centre_name)", ", MAX(wc.machine_id)",
                               "sim_warranty_claims.serial_no -> sim_serials.order_no -> sim_production_orders."
                               "top_order_no (the order tree) -> sim_operation_logs.work_centre_code", "w.claim_date",
                               "sim_warranty_claims w", "COUNT(DISTINCT w.claim_no)"),
    ("lot", "nc"): ("sim_nonconformances nc LEFT JOIN sim_material_lots l ON l.lot_no = nc.lot_no "
                    "LEFT JOIN sim_suppliers s ON s.supplier_id = l.supplier_id WHERE nc.lot_no IS NOT NULL AND {when}",
                    "nc.lot_no", "MAX(l.item_code)", ", MAX(l.supplier_id), MAX(s.supplier_name), MAX(l.lot_kind)",
                    "sim_nonconformances.lot_no", "nc.detected_at", "sim_nonconformances nc", "COUNT(*)"),
    ("lot", "claim"): ("sim_warranty_claims w LEFT JOIN sim_material_lots l ON l.lot_no = w.suspected_lot_no "
                       "LEFT JOIN sim_suppliers s ON s.supplier_id = l.supplier_id WHERE w.suspected_lot_no IS NOT "
                       "NULL AND {when}", "w.suspected_lot_no", "MAX(l.item_code)",
                       ", MAX(l.supplier_id), MAX(s.supplier_name), MAX(l.lot_kind)",
                       "sim_warranty_claims.suspected_lot_no", "w.claim_date", "sim_warranty_claims w", "COUNT(*)"),
    ("defect", "nc"): ("sim_nonconformances nc WHERE {when}", "nc.defect_code", "MAX(nc.defect_description)", "",
                       "sim_nonconformances.defect_code", "nc.detected_at", "sim_nonconformances nc", "COUNT(*)"),
    ("defect", "claim"): ("sim_warranty_claims w WHERE w.failure_mode IS NOT NULL AND {when}", "w.failure_mode",
                          "MAX(w.failure_mode)", "", "sim_warranty_claims.failure_mode (a claim has no defect code)",
                          "w.claim_date", "sim_warranty_claims w", "COUNT(*)"),
    ("item", "nc"): ("sim_nonconformances nc WHERE nc.item_code IS NOT NULL AND {when}", "nc.item_code",
                     "MAX(nc.item_code)", "", "sim_nonconformances.item_code", "nc.detected_at",
                     "sim_nonconformances nc", "COUNT(*)"),
    ("item", "claim"): ("sim_warranty_claims w WHERE w.suspected_item_code IS NOT NULL AND {when}",
                        "w.suspected_item_code", "MAX(w.suspected_item_code)", "",
                        "sim_warranty_claims.suspected_item_code", "w.claim_date", "sim_warranty_claims w", "COUNT(*)"),
}
RANK_TYPES = {"supplier": "supplier", "work_centre": "work_centre", "lot": "lot", "defect": "defect", "item": "item"}


def _rank_node(kind, key, label, extra):
    if kind == "supplier":
        return supplier_node({"supplier_id": key, "supplier_name": label})
    if kind == "work_centre":
        return work_centre_node({"work_centre_code": key, "work_centre_name": label, "machine_id": extra[0]})
    if kind == "lot":
        return lot_node({"lot_no": key, "item_code": label, "supplier_id": extra[0], "supplier_name": extra[1],
                         "lot_kind": extra[2]})
    if kind == "defect":
        return _node("defect", key, key, label if label != key else "", description=label)
    return _node("item", key, key, "")


def _item_types(codes):
    """{item code: its stored type} of these items."""
    if not codes:
        return {}
    return {str(code): str(stored or "") for code, stored in _rows(
        f"SELECT i.item_code, i.item_type FROM sim_items i WHERE i.item_code IN ({', '.join(['%s'] * len(codes))})",
        list(codes), len(codes))}


def _item_suppliers(codes):
    """{item code: [supplier node]} - who delivers these items (their supplier lots)."""
    if not codes:
        return {}
    rows = _rows("SELECT DISTINCT l.item_code, l.supplier_id, s.supplier_name FROM sim_material_lots l JOIN "
                 f"sim_suppliers s ON s.supplier_id = l.supplier_id WHERE {SUPPLIER_LOT} AND l.item_code IN "
                 f"({', '.join(['%s'] * len(codes))}) ORDER BY l.item_code, l.supplier_id", list(codes), 500)
    out = {}
    for code, sid, name in rows:
        out.setdefault(code, []).append(supplier_node({"supplier_id": sid, "supplier_name": name}))
    return out


def rank(kind, measure, date_from=None, date_to=None, offset=None, limit=None):
    """The ranking reply (the module docstring). Kept CACHE_SECONDS per (kind, measure, period, offset, limit)."""
    kind = parse_choice(kind, RANK_KINDS, "kind")
    measure = parse_choice(measure, MEASURES, "measure")
    first, last = parse_period(date_from, date_to)
    offset = _offset(offset)
    limit = _limit(limit, RANK_PAGE, MAX_PAGE)
    key = ("trace", "rank", kind, measure, str(first), str(last), offset, limit)
    return copy.deepcopy(kg._cached(key, lambda: _rank(kind, measure, first, last, offset, limit)))


def _rank(kind, measure, first, last, offset, limit):
    sql_from, group, label, extra, via, column, every, counted = RANKS[(kind, measure)]
    when, params = _between(column, first, last)
    width = 2 + extra.count("MAX(")
    sql = (f"SELECT {group}, {label}{extra}, {counted} AS n, COUNT(*) OVER () FROM {sql_from.format(when=when)} "
           f"GROUP BY {group} ORDER BY n DESC, {group} LIMIT %s OFFSET %s")
    rows = _rows(sql, [*params, limit, offset], limit)
    groups = int(rows[0][width + 1] or 0) if rows else 0
    if not rows and offset:
        again = _rows(sql, [*params, 1, 0], 1)
        groups = int(again[0][width + 1] or 0) if again else 0
    measured = int(_rows(f"SELECT COUNT(*) FROM {every} WHERE {when}", params, 1)[0][0] or 0)
    linked = int(_rows(f"SELECT COUNT(DISTINCT {'w.claim_no' if measure == 'claim' else 'nc.nc_no'}) FROM "
                       f"{sql_from.format(when=when)}", params, 1)[0][0] or 0)
    suppliers = _item_suppliers([r[0] for r in rows]) if kind == "item" else {}
    types = _item_types([r[0] for r in rows]) if kind == "item" else {}
    items = []
    for i, r in enumerate(rows):
        node = _rank_node(kind, r[0], r[1], r[2:width])
        if kind == "item":
            node["data"]["suppliers"] = [n["id"] for n in suppliers.get(r[0], [])]
            node.update(graph_bom.kind_fields(types.get(r[0], "")))
            node["sub"] = _join(node["type_name"], *(n["label"] for n in suppliers.get(r[0], [])))
        n = int(r[width] or 0)
        items.append({"rank": offset + i + 1, "node": node, "count": n,
                      "share": round(100.0 * n / measured, 1) if measured else 0.0})
    period = {"from": first.isoformat() if first else None, "to": last.isoformat() if last else None}
    what = "nonconformances" if measure == "nc" else "warranty claims"
    return {"kind": kind, "measure": measure, "period": period, "items": items, "count": groups,
            "measured": measured, "unlinked": max(measured - linked, 0), "offset": offset, "limit": limit,
            "has_more": offset + len(items) < groups,
            "path": [{"step": 1, "hop": "rank", "from": measure, "to": RANK_TYPES[kind], "link": f"RANK_BY_{measure.upper()}",
                      "via": via, "sql": f"rank_{kind}_{measure}", "count": groups,
                      "ids": [it["node"]["id"] for it in items[:PATH_IDS]]}],
            "summary": {"text": (f"{PLURALS[RANK_TYPES[kind]].capitalize()} by {what}"
                                 + (f" ({_day(first) or 'start'} to {_day(last) or 'now'})" if first or last else "")
                                 + ": " + "; ".join(f"{it['node']['label']} {it['count']:,}" for it in items[:5])
                                 + ".") if items else f"No {what} in this period."},
            "as_of": _json(as_of_day())}


# ------------------------------------------------------------------ find an id (19-Dec, step 3: the page's search box)
FIND_PAGE = 10            # ids of one start type a search gives at most
FIND_MIN = 2              # characters before the search reads anything
FIND_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .\-/]{0,39}")   # no LIKE wildcard (% _) can be typed
FIND_HINT = ("Type the start of an id: SN-... (pump serial), LOT-... (material lot), SUP... (supplier), a work centre "
             "(CNC-MC01, SAW-01), PO-... (production order), CLM-... (warranty claim), TKT-... (service ticket) or "
             "NC-... (nonconformance).")
# start type: the SELECT of its part ('t' its type, 'k' the id, 'a' / 'b' for the line under it) and its WHERE
# (each %s is the typed text: 'p' as a prefix, 'c' as a part of a name)
FIND_PARTS = {
    "serial": ("SELECT 'serial' AS t, serial_no AS k, item_code AS a, status AS b FROM sim_serials "
               "WHERE serial_no LIKE %s ORDER BY serial_no LIMIT %s", "p"),
    "lot": ("SELECT 'lot' AS t, lot_no AS k, item_code AS a, lot_kind AS b FROM sim_material_lots "
            "WHERE lot_no LIKE %s ORDER BY lot_no LIMIT %s", "p"),
    "supplier": ("SELECT 'supplier' AS t, supplier_id AS k, supplier_name AS a, '' AS b FROM sim_suppliers "
                 "WHERE supplier_id LIKE %s OR supplier_name LIKE %s ORDER BY supplier_id LIMIT %s", "pc"),
    "work_centre": ("SELECT 'work_centre' AS t, work_centre_code AS k, work_centre_name AS a, machine_id AS b "
                    "FROM sim_work_centres WHERE work_centre_code LIKE %s OR work_centre_name LIKE %s "
                    "ORDER BY work_centre_code LIMIT %s", "pc"),
    "plan": ("SELECT 'plan' AS t, order_no AS k, order_level AS a, item_code AS b FROM sim_production_orders "
             "WHERE order_no LIKE %s ORDER BY order_no LIMIT %s", "p"),
    "claim": ("SELECT 'claim' AS t, claim_no AS k, failure_mode AS a, serial_no AS b FROM sim_warranty_claims "
              "WHERE claim_no LIKE %s ORDER BY claim_no LIMIT %s", "p"),
    "ticket": ("SELECT 'ticket' AS t, ticket_no AS k, category AS a, serial_no AS b FROM sim_service_tickets "
               "WHERE ticket_no LIKE %s ORDER BY ticket_no LIMIT %s", "p"),
    "nc": ("SELECT 'nc' AS t, nc_no AS k, defect_code AS a, defect_description AS b FROM sim_nonconformances "
           "WHERE nc_no LIKE %s ORDER BY nc_no LIMIT %s", "p"),
}


def _found_node(kind, key, a, b):
    if kind == "supplier":
        return _node(kind, key, _name(a) or key, key)
    if kind == "work_centre":
        return _node(kind, key, key, _join(_name(a), b and f"machine {b}"))
    return _node(kind, key, key, _join(a, b))


def find(q, limit=None):
    """The ids that start with q (the module docstring). Kept CACHE_SECONDS per (type, text, limit)."""
    text = re.sub(r"\s+", " ", str(q or "")).strip()
    only = ""
    head, colon, rest = text.partition(":")
    if colon:
        kind = ALIASES.get(head.strip().lower(), head.strip().lower())
        if kind not in START_TYPES:
            raise kg.BadRequest(f"No record type '{head.strip()[:20]}': use one of {', '.join(START_TYPES)} "
                                "(e.g. claim:CLM-00683), or type only the id.")
        only, text = kind, rest.strip()
    limit = _limit(limit, FIND_PAGE, FIND_PAGE)
    reply = {"q": text, "type": only, "results": [], "counts": {}, "hint": FIND_HINT}
    if len(text) < FIND_MIN:
        return reply
    if not FIND_TEXT.fullmatch(text):
        raise kg.BadRequest("An id is letters, digits and - . / (e.g. SN-TP-1442-005, LOT-PP-BRG-L-001, CLM-00683).")
    kinds = [only] if only else list(FIND_PARTS)
    return copy.deepcopy(kg._cached(("trace", "find", only, text.upper(), limit),
                                    lambda: _find(text, kinds, limit, reply)))


def _find(text, kinds, limit, reply):
    parts, params = [], []
    for i, kind in enumerate(kinds):
        sql, uses = FIND_PARTS[kind]
        parts.append(f"SELECT * FROM ({sql}) AS f{i}")
        params += [f"{text.upper()}%" if use == "p" else f"%{text}%" for use in uses] + [limit]
    rows = _rows(" UNION ALL ".join(parts), params, limit * len(kinds))
    want = text.upper()
    nodes = [_found_node(kind, str(key), a, b) for kind, key, a, b in rows if key not in (None, "")]
    nodes.sort(key=lambda n: (n["key"].upper() != want, kinds.index(n["type"])))     # an exact id first
    counts = {}
    for node in nodes:
        counts[node["type"]] = counts.get(node["type"], 0) + 1
    return {**reply, "results": nodes, "counts": counts}


# ------------------------------------------------------------------ the cache
def clear_cache():
    """Forget the kept trace replies (tests; knowledge_graph.clear_cache() forgets them too)."""
    with kg._cache_lock:
        for key in [k for k in kg._cache if len(k) > 1 and k[1] == "trace"]:
            del kg._cache[key]
