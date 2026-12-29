"""The Knowledge graph page (/graph): who buys what, from whom and where, built live from the SS Manufacturing data (MySQL
ss_gold) on every call. No database of its own, nothing is written, and no AI call (0 tokens): fixed SQL written
here, run read-only with driver parameters (warehouse.run_select_params), so what a user types never becomes SQL.

Nodes - "type:key" ids that stay the same between calls:
    customer:16   product:45   category:Trochoid pumps   sales_person:5   state:Tamil Nadu   sale_type:Export
    document:product_catalogue.pdf#2   (one page of a company PDF in pdfs/)
    A foreign customer has no Indian state: its country is its "state" node (state:Germany).
Edges:
    customer -BOUGHT-> product            net sales, quantity and invoices of the customer's lines of that product
    product -IN_CATEGORY-> category       the client's product_category, else SAP's product family (sap_segment)
    customer -HANDLED_BY-> sales_person   the sales person on the customer's invoices, with the amount
    customer -IN_STATE-> state            the customer's bill-to state (or country), with its sales
    customer -BUYS_AS-> sale_type         Domestic / Export / Service, with the amount
    category -COVERED_BY-> document       a PDF page that names the category or its series ("TP series", "TP-50")
    product -COVERED_BY-> document        a PDF page with the product's model code, else its category's pages
    customer -BUYS_LIKE-> customer        similar(): customers who buy the same products
17-Dec, the SIMULATED bill of materials (graph_bom.py; drill() and search(), "the manufacturing drill" below):
    item:SA-TPH-123L  supplier:SUP01      every BOM item but a finished product (that stays product:<id>), suppliers
    top -MADE_OF-> item / -USED_IN-> item or product / -SUPPLIED_BY-> supplier / supplier -SUPPLIES-> item /
    product -SHARES_PARTS-> product      drill down, up and across, only related information (the path keeps
                                          its direction); every BOM node, edge and group carries simulated: true
17-Dec, the SIMULATED customer lifecycle (graph_lifecycle.py; drill(), node() and search()):
    rfq:RFQ-2526-000001  plan:PO-TP-0015  shipment:SHP-00001  serial:SN-TP-0015-001  ticket:TKT-00001  claim:CLM-00001
    top -RFQS-> rfq / product -PLANNED_BUILDS-> plan, -SHIPPED-> shipment, -SERVICE-> ticket, -WARRANTY-> claim /
    plan -BUILT-> serial / shipment -CARRIED-> serial / serial -BUILT_BY-> plan, -SHIPPED_IN-> shipment / claim
    -SUSPECTED_ITEM-> item ...   every band filtered by the whole path (graph_lifecycle.py's docstring), each
                                 lifecycle type once in a path; lifecycle_facts on a customer / product / sales person
                                 top card; every node of a reply carries stage (its place in the lifecycle)

The rules of the data (docs/business_rules.md): sales = SUM(net_taxable_value) (credit notes are negative
already); never a line dated after today (invoice_date <= CURDATE()), so the current FY counts "so far"; a FY
through dim_calendar.financial_year. The Unknown (-1) customer, product and sales person are never nodes: their
amount stays in the totals and is named in a note, so nothing is hidden.

Why the category falls back to sap_segment: only 93 of the 5,000 items have a client category, so 97% of the
sales would sit in one "Not classified" node; where both exist they are always the same.

search(q, types, offset, limit)  up to 20 nodes whose name holds q (2 characters or more); a type word
                          ("customers", "sales person rekha") gives the top 10 of that type by net sales; a small
                          spelling mistake ("aurra") gives close names marked fuzzy ("Did you mean ...?"). The reply
                          says how many there are in all (total), and offset / limit page through them ("Show
                          more": 10 at a time, never past the 50th)
node(type, key, fy, limit) one node, its totals, and its top `limit` neighbours of each edge type
                          22-Dec: connections=True (?connections=1, "Show connections" of the 3D view): a product
                          also has the sales people who sold it and the states / countries it is sold in (the same
                          invoice lines, so each of these groups adds up to the product's net sales, less the
                          Unknown rows; 23-Dec: likewise every sales card has all the other kinds, and a lifecycle
                          record its product, customer, sales person and shipment); every group is in order of its link's amount, by name when its links have
                          none; band + offset: the next page of one group; q: the connections whose name or code
                          holds a text, of every group. Without it the reply is as before ("Explain this" uses it)
                          23-Dec: a products group with more than CATEGORY_FROM products of 2 or more categories has
                          its categories: [{key, label, products, amount ...}] - ALL the products of the group by
                          category, the biggest first (they add up to the group's total and net sales); band=product
                          + category (+ offset): the products of one of them; a product a search finds has its category
                          28-Dec: "from any card to any other": the groups of graph_across.py too (a customer's RFQs,
                          shipments, service; a product's parts, production orders, suppliers ...), the long ones with
                          the same categories / category= (Won / Lost, Delivered, Made / Bought ...); a visit is a card
                          28-Dec: only (?only=customer:22&only=product:45): inside a card only what is linked to all
                          the cards before it (graph_related.py)
                          24-Dec: a Show connections reply is kept (_cached) per card, period, limit, group, page,
                          category and typed text - the same for every user
similar(customer, fy, limit) the customers who buy the most of the same products
browse_types(fy)          09-Dec: the Browse start page - for each list (customers, products, categories, sales
                          people, states, sale types) how many have sales in the period and their net sales
browse(type, fy, q, parent, offset, limit)  09-Dec: one page of such a list, the biggest by net sales first, for
                          people who do not remember a name: an optional name filter (q), opened within a node
                          (parent: a category's products, a sales person's customers ...) with the pair's sales;
                          items with no sales line in the period are left out. A whole list is one grouped
                          query, kept (_cached); a filtered one (q / parent) one grouped query a page.
                          10-Dec: steps = the list within a whole path (below), every step a filter.
drill(steps, fy, limit)   10-Dec: THE PATH AS A FILTER (lineage drill-down; the page's tree uses it for every step).
                          Vishnu: "opening a card forgets the path - Customer A -> Rekha shows ALL of Rekha's
                          customers, then customers -> products -> customers ... an endless loop". Now each step
                          opened is added to the path and the next level counts only the lines that match ALL its
                          steps: Customer A -> A's products, categories, sales people, sale types; A -> Rekha -> only
                          what Rekha sold to A (products, categories, sale types) with its net sales / quantity /
                          invoices; A -> Rekha -> Trochoid pumps -> only those products.
                          - A type already in the path is never offered again (no loop), nor a type the path fixes
                            (FIXED_BY): a customer's state / country (a customer has one bill-to state) and a
                            product's category (a product is in one category) - both are columns of the node's own
                            row. Sale type and sales person are columns of each LINE, so they stay offered: 469
                            customers buy as two sale types; today every customer has one known sales person, so
                            A -> Rekha shows A's own numbers (less any Unknown sales person lines) - still the step
                            the user asked for, and right as soon as a customer has two.
                          - It ends ("End of this path", state 'end', no bands): at a product reached by a drill (a
                            path of 2+ steps whose last step is a product - the finest level), or when no type is
                            left. A product as the FIRST step still shows its customers, sales people, states and
                            sale types (its category is fixed). The top card then carries the numbers of that exact
                            combination: net sales, quantity, invoices, first and last invoice date.
                          - A combination with no sales line in the period: state 'empty', "No sales for this
                            combination", no bands (never an error).
                          - A one-step path is the node on its own ("Open on its own" on the page). node() stays as
                            it was (the side panel's details of a card, "Explain this", Similar customers).
                          Validation (parse_path): 1..6 steps "type:key" (step=...&step=...), known types only, each
                          type once, never a fixed type after the step that fixes it, keys by parse_key (-1 is
                          NotFound like node()); a document page only as the single step (node()'s page reply).
                          SQL: one totals query and one bands query (a derived table per type, each its own ORDER
                          BY / LIMIT) on fact_invoice_lines + the dims, every key a driver parameter; FY aware;
                          the Unknown (-1) rows stay in the totals with the usual note, never a card; the reply is
                          kept (_cached) per (path, FY, limit).
24-Dec, the cache (_cached): every reply above (search, node, similar, browse, drill) and the small reads they are
built from are kept with no time limit - until the app restarts, a new data load is seen (check_data_version, also
MySQL's new day) or clear_cache(); the day is in every key; at most CACHE_MAX entries / CACHE_MAX_BYTES, the least
recently used go first; an error reply (400 / 404 / 503) is never kept; the caller gets its own copy of a reply.
"""
import collections
import datetime
import decimal
import difflib
import logging
import pickle
import re
import sys
import threading
import copy
import time

from . import graph_bom, graph_lifecycle
from .rag import agent, warehouse

log = logging.getLogger(__name__)

NODE_TYPES = ("customer", "product", "category", "sales_person", "state", "sale_type", "document")
TYPE_NAMES = {"customer": "Customer", "product": "Product", "category": "Category", "sales_person": "Sales person",
              "state": "State / country", "sale_type": "Sale type", "document": "Document",
              "item": "Item", "supplier": "Supplier", **graph_lifecycle.TYPE_NAMES}
BOM_TYPES = graph_bom.BOM_TYPES       # 17-Dec: the simulated BOM cards (graph_bom.py, the drill below)
LIFE_TYPES = graph_lifecycle.LIFE_TYPES  # 17-Dec: the simulated customer lifecycle cards (graph_lifecycle.py)
GRAPH_TYPES = NODE_TYPES + BOM_TYPES + LIFE_TYPES
SALE_TYPES = ("Domestic", "Export", "Service")
MIN_SEARCH = 2           # characters before a search runs
MAX_SEARCH_CHARS = 100
SEARCH_LIMIT = 20        # nodes in one search reply
DEFAULT_LIMIT = 25       # neighbours of each edge type
MAX_LIMIT = 50
SIMILAR_LIMIT = 10
MAX_SIMILAR = 25
CANDIDATES = 200         # customers looked at for similar()
MYSQL_DOWN = "The SS Manufacturing data (MySQL) cannot be read right now - please try again in a minute."

# the smarter search box (no AI): type words, and close spellings of the names
TOP_LIMIT = 10           # nodes in a reply to a type word ("customers", "customer tamil")
FUZZY_LIMIT = 10         # "did you mean" nodes at most
FUZZY_PER_TYPE = 5       # ... and at most this many of one type, so the types mix
FUZZY_BELOW = 3          # close spellings are tried when the plain search finds fewer nodes than this
FUZZY_CUTOFF = 0.75      # difflib ratio a typed word needs to a word of a name (aurra ~ aurora 0.91)
FUZZY_MIN_WORD = 4       # shorter typed words are never matched loosely
FUZZY_CANDIDATES = 200   # names of one type looked at closely for one search
MAX_TYPED_WORDS = 6      # words of a query looked at (the rest are ignored)
NAMES_MAX = 50_000       # rows of the names query (5,000 customers + 5,000 products + a few)
NAMED_TYPES = ("customer", "product", "category", "sales_person", "state")
TYPE_WORDS = {           # a word (or two) that means a node type
    **dict.fromkeys(("customer", "customers"), "customer"),
    **dict.fromkeys(("product", "products", "item", "items"), "product"),
    **dict.fromkeys(("category", "categories"), "category"),
    **dict.fromkeys(("sales person", "sales persons", "sales people", "salesperson", "salespersons", "salespeople",
                     "sales-person", "sales-persons", "sales-people", "sales_person", "sales rep", "sales reps",
                     "sales-rep", "sales-reps", "rep", "reps"), "sales_person"),
    **dict.fromkeys(("state", "states", "country", "countries", "region", "regions"), "state"),
}
TYPE_PLURALS = {"customer": "customers", "product": "products", "category": "categories",
                "sales_person": "sales people", "state": "states / countries"}
TYPE_ONE = {"customer": "customer", "product": "product", "category": "category", "sales_person": "sales person",
            "state": "state / country"}
MAX_SEARCH_HITS = 50     # "Show more" never lists more than this many nodes (offset + limit)
PAGE_LIMIT = 10          # nodes one "Show more" call may ask for (?limit=1..10)
NARROW = " - type more to narrow"
LEAD_WORDS = frozenset(("top", "all", "best"))               # "top customers" = "customers"
FILLER_WORDS = frozenset(("in", "of", "the", "from", "for", "at", "by", "a", "an", "with", "on", "near", "named",
                          "called"))
WORD = re.compile(r"[^\W_]+")


class BadRequest(ValueError):
    """A value the API cannot use (the reply is 400 with this text)."""


class NotFound(LookupError):
    """No such node (the reply is 404 with this text)."""


# ------------------------------------------------------------------ the SQL pieces (fixed text, never user input)
CATEGORY = "COALESCE(p.product_category, p.sap_segment, 'Not classified')"
STATE = "COALESCE(cu.state, cu.country, 'Unknown')"
FACTS = ("fact_invoice_lines f JOIN dim_customers cu ON cu.customer_id = f.customer_id "
         "JOIN dim_products p ON p.product_id = f.product_id "
         "JOIN dim_sales_people sp ON sp.sales_person_id = f.sales_person_id")
CALENDAR = " JOIN dim_calendar c ON c.date_id = f.invoice_date_id"
INVOICES = "COUNT(DISTINCT CASE WHEN f.document_type = 'INVOICE' THEN f.invoice_number END)"

# the lines of one node (%s = its key)
NODE_FILTER = {
    "customer": "f.customer_id = %s",
    "product": "f.product_id = %s",
    "category": f"{CATEGORY} = %s AND f.product_id <> -1",
    "sales_person": "f.sales_person_id = %s",
    "state": f"{STATE} = %s AND f.customer_id <> -1",
    "sale_type": "f.sale_type = %s",
}
# a neighbour type: (its key, its label, a short second line, the condition that leaves the Unknown row out)
GROUP = {
    "customer": ("f.customer_id", "cu.customer_name", STATE, "f.customer_id <> -1"),
    "product": ("f.product_id", "p.product_description", "p.product_code", "f.product_id <> -1"),
    "category": (CATEGORY, CATEGORY, "", "f.product_id <> -1"),
    "sales_person": ("f.sales_person_id", "sp.sales_person_name", "", "f.sales_person_id <> -1"),
    "state": (STATE, STATE, "", "f.customer_id <> -1"),
    "sale_type": ("f.sale_type", "f.sale_type", "", "f.sale_type IS NOT NULL"),
}
# the edges of each node type found in the sales lines: (edge, neighbour type, the node is the edge's source)
LINKS = {
    "customer": [("BOUGHT", "product", True), ("HANDLED_BY", "sales_person", True), ("IN_STATE", "state", True),
                 ("BUYS_AS", "sale_type", True)],
    "product": [("BOUGHT", "customer", False), ("IN_CATEGORY", "category", True)],
    "category": [("IN_CATEGORY", "product", False)],
    "sales_person": [("HANDLED_BY", "customer", False)],
    "state": [("IN_STATE", "customer", False)],
    "sale_type": [("BUYS_AS", "customer", False)],
}
# 22-Dec: the same for Show connections (node(connections=True)): a product also has its sales people and states
# (23-Dec: a category its customers and sales people - what they bought / sold of this category; a sales person, state /
# country and sale type its products, by category when they are many; later that day: every one of them all the other
# kinds of the sales lines, each group from this node's own lines only)
CONNECTIONS = {**LINKS,
               "product": [("BOUGHT", "customer", False), ("HANDLED_BY", "sales_person", True), ("IN_STATE", "state", True),
                           ("BUYS_AS", "sale_type", True), ("IN_CATEGORY", "category", True)],
               "category": [("IN_CATEGORY", "product", False), ("BOUGHT", "customer", False),
                            ("HANDLED_BY", "sales_person", True), ("IN_STATE", "state", True), ("BUYS_AS", "sale_type", True)],
               "sales_person": [("HANDLED_BY", "customer", False), ("BOUGHT", "product", True), ("IN_STATE", "state", True),
                                ("BUYS_AS", "sale_type", True)],
               "state": [("IN_STATE", "customer", False), ("HANDLED_BY", "sales_person", True), ("BOUGHT", "product", True),
                         ("BUYS_AS", "sale_type", True)],
               "sale_type": [("BUYS_AS", "customer", False), ("HANDLED_BY", "sales_person", True), ("BOUGHT", "product", True),
                             ("IN_STATE", "state", True)]}
CATEGORY_FROM = 25       # 23-Dec: more products than this in one group of connections: the group has its categories too
CONNECTIONS_MOST = 5000  # cards of one BOM / lifecycle band read to put them in order, page and search them
CONNECTIONS_OFFSET = 100_000   # 28-Dec: a big group (13,000 service visits) is paged to its end
# what a text is looked for in (Show connections' search box): the neighbour's name and, where it has one, its code
FIND_IN = {"customer": ("cu.customer_name", "cu.customer_code"), "product": ("p.product_description", "p.product_code"),
           "category": (CATEGORY,), "sales_person": ("sp.sales_person_name",), "state": (STATE,),
           "sale_type": ("f.sale_type",)}
# the Unknown (-1) rows: in the totals, never a node
UNKNOWN = {
    "customer": ("f.customer_id = -1", "Unknown customer"),
    "product": ("f.product_id = -1", "Unknown product (service lines, or items not in the master)"),
    "sales_person": ("f.sales_person_id = -1", "Unknown sales person"),
}


# ------------------------------------------------------------------ small helpers
def _rows(sql, params=(), max_rows=warehouse.MAX_ROWS):
    """The rows of one fixed read-only SELECT with its parameters."""
    return warehouse.run_select_params(sql, params, max_rows)["rows"]


def _num(value):
    """A MySQL number as a float (None -> 0.0)."""
    if value is None:
        return 0.0
    return float(value) if isinstance(value, (decimal.Decimal, int, float)) else 0.0


def indian(value, places=2):
    """12345678.5 -> '1,23,45,678.50': Indian commas (lakh, crore), as the app writes amounts."""
    number = round(float(value or 0), places)
    text = f"{abs(number):.{places}f}"
    whole, _, fraction = text.partition(".")
    if len(whole) > 3:
        head, groups = whole[:-3], []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([head, *groups, whole[-3:]]) if head else ",".join([*groups, whole[-3:]])
    sign = "-" if number < 0 else ""
    return f"{sign}{whole}.{fraction}" if fraction else f"{sign}{whole}"


def quantity_text(value):
    """2462.000 -> '2,462', 12.500 -> '12.5' (quantities drop their extra zeros)."""
    number = _num(value)
    if number == int(number):
        return indian(number, 0)
    return indian(number, 3).rstrip("0").rstrip(".")


def _day(value):
    """A date as the answers write it: 21-Dec-2025 ('' for none)."""
    return value.strftime("%d-%b-%Y") if isinstance(value, datetime.date) else ""


def escape_like(text):
    """Text for a LIKE pattern: its own % and _ (and the escape sign) are plain characters."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# 24-Dec (owner: "once a graph answer is built it stays fast until the app restarts"): what the graph read is kept
# with NO time limit - the warehouse only changes when the loader / the data commands run, and then (a) the data
# check below clears everything within DATA_CHECK_SECONDS and (b) the app is restarted anyway. Memory is bounded: the
# least recently used entry goes first past CACHE_MAX entries or CACHE_MAX_BYTES (the pickled size of the entries -
# the Python objects take a few times that). A key starts with the day (_days), so nothing is served across midnight.
# One store for this module, graph_lifecycle, graph_guided and graph_trace (all through _cached).
CACHE_MAX = 2000                      # entries at most (whole replies and the small reads they are built from)
CACHE_MAX_BYTES = 64 * 1024 * 1024    # ... and their pickled size at most; one value bigger than this is never kept
_cache = collections.OrderedDict()    # (day, *key) -> (size, value), the least recently used first
_cache_lock = threading.Lock()
_kept = {"bytes": 0, "epoch": 0, "day": None}   # epoch grows on every clear_cache() (the caller holds _cache_lock)
_soft = threading.local()

# 19-Dec: the data loads run in OTHER processes (the loader, the ml/ generators: each DROPs and re-CREATEs its tables),
# so the kept graph replies (this module, graph_lifecycle, graph_guided, graph_trace - all in _cache - and the BOM
# index of graph_bom) would show the old data until a restart. At most once a DATA_CHECK_SECONDS, _cached()
# reads a cheap version of ss_gold with fixed SQL (the read-only login may read information_schema): the number of
# tables and their newest CREATE_TIME (from the data dictionary - always current) and UPDATE_TIME (a cached statistic,
# it may lag; a change only clears once more) and, 24-Dec, MySQL's own day (CURDATE(): the replies stop at "today",
# so MySQL's midnight clears them too). When it changed since the last check, every graph cache is cleared.
# None / 0 = no check (the tests switch it off in conftest.py; test_graph_trace.py tests it).
DATA_CHECK_SECONDS = 60
DATA_VERSION_SQL = ("SELECT COUNT(*), MAX(create_time), MAX(update_time), CURDATE() FROM information_schema.tables "
                    "WHERE table_schema = %s")
_data = {"checked": None, "version": None, "generation": 0}
_data_lock = threading.Lock()


def data_version():
    """(tables, newest CREATE_TIME, newest UPDATE_TIME, MySQL's day) of ss_gold as text, or None when it cannot be
    read now."""
    try:
        rows = warehouse.run_select_params(DATA_VERSION_SQL, [warehouse.database_name()], 1)["rows"]
    except Exception as exc:  # MySQL down, a fake warehouse in a test: no check now (the next one in a minute)
        log.debug("Knowledge graph: the data version could not be read: %s", exc)
        return None
    return tuple(str(v) for v in rows[0]) if rows and rows[0] else None


def check_data_version(now=None):
    """The data generation (a number that grows on every change seen). At most once a DATA_CHECK_SECONDS it reads
    data_version(); a change since the last read clears every graph cache (clear_all_caches)."""
    if not DATA_CHECK_SECONDS:
        return _data["generation"]
    now = time.monotonic() if now is None else now
    with _data_lock:
        if _data["checked"] is not None and now - _data["checked"] < DATA_CHECK_SECONDS:
            return _data["generation"]
        _data["checked"] = now
    version = data_version()
    with _data_lock:
        changed = version is not None and _data["version"] is not None and version != _data["version"]
        if version is not None:
            _data["version"] = version
        if changed:
            _data["generation"] += 1
        generation = _data["generation"]
    if changed:
        log.info("Knowledge graph: the data changed (a new load) - the graph caches are cleared.")
        clear_all_caches()
    return generation


def _days():
    """The day of a kept value: the PC's and the app's (agent.today - they differ for some hours when the server's
    clock is not in the app's time zone). A new day is a new key, so "up to today" is never yesterday's."""
    return datetime.date.today(), agent.today()


def _size(full, value):
    """About how many bytes an entry takes (its pickled size; what cannot be pickled: the size of the object)."""
    try:
        return len(pickle.dumps((full, value), pickle.HIGHEST_PROTOCOL))
    except Exception:  # a value pickle cannot write: still counted, roughly
        return sys.getsizeof(value)


def not_kept():
    """Called where a read failed and the reply goes on without it (MySQL down for one small read): the values being
    made in this thread now are given back but not kept, so the gap is not served until a restart."""
    _soft.count = getattr(_soft, "count", 0) + 1


def _cached(key, make):
    """make() once per key and day, kept until the app restarts, a new data load (check_data_version) or
    clear_cache() - 24-Dec: no time limit; the least recently used go first past CACHE_MAX / CACHE_MAX_BYTES.
    Nothing is kept when make() raises (a refused call, an unknown node, MySQL down), when a read inside it called
    not_kept(), or when the cache was cleared while make() ran (it may have read the old data)."""
    check_data_version()
    day = _days()
    full = (day, *key)
    with _cache_lock:
        hit = _cache.get(full)
        if hit is not None:
            _cache.move_to_end(full)
            return hit[1]
        epoch = _kept["epoch"]
    soft = getattr(_soft, "count", 0)
    value = make()
    if getattr(_soft, "count", 0) != soft:
        return value
    size = _size(full, value)
    if size > CACHE_MAX_BYTES:
        return value
    with _cache_lock:
        if _kept["epoch"] != epoch:
            return value
        if _kept["day"] != day:  # the first store of a new day: yesterday's entries can never be asked for again
            for old in [k for k in _cache if k[0] != day]:
                _kept["bytes"] -= _cache.pop(old)[0]
            _kept["day"] = day
        if full in _cache:
            _kept["bytes"] -= _cache.pop(full)[0]
        _cache[full] = (size, value)
        _kept["bytes"] += size
        while len(_cache) > CACHE_MAX or _kept["bytes"] > CACHE_MAX_BYTES:
            _kept["bytes"] -= _cache.popitem(last=False)[1][0]
    return value


def _peek(key):
    """A kept value, or None when it is not kept now (nothing is read)."""
    with _cache_lock:
        hit = _cache.get((_days(), *key))
    return hit[1] if hit is not None else None


def _kept_reply(key, make):
    """A whole reply through _cached; the caller gets its own copy, so changing it never changes the kept one."""
    return copy.deepcopy(_cached(key, make))


def _raw(value):
    """A request value as a part of a key: None stays None, a list of values a tuple of texts, anything else text."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return tuple(_raw(v) for v in value)
    return str(value)


def forget(match):
    """Forget the kept entries whose key (day, *key) match(key) says yes to (graph_trace.clear_cache)."""
    with _cache_lock:
        for key in [k for k in _cache if match(k)]:
            _kept["bytes"] -= _cache.pop(key)[0]


def clear_cache():
    """Forget the kept values (tests; a new data load shows at once)."""
    with _cache_lock:
        _cache.clear()
        _kept.update(bytes=0, day=None, epoch=_kept["epoch"] + 1)


def clear_all_caches():
    """19-Dec: every graph cache - this module's (also graph_lifecycle's, graph_guided's and graph_trace's entries)
    and the BOM index of graph_bom."""
    clear_cache()
    graph_bom.clear_cache()


# ------------------------------------------------------------------ checking what the API was given
def parse_type(value, allowed=NODE_TYPES):
    kind = str(value or "").strip().lower()
    if kind not in allowed:
        raise BadRequest(f"Unknown node type '{kind[:30]}'. Use one of: {', '.join(allowed)}.")
    return kind


def parse_types(value):
    """'customer,product' -> ('customer', 'product'); '' = every type (17-Dec: the BOM items and suppliers too)."""
    names = [part.strip().lower() for part in str(value or "").split(",") if part.strip()]
    return tuple(parse_type(name, GRAPH_TYPES) for name in names) or GRAPH_TYPES


def parse_fy(value):
    """'' or 'all' -> '' (all data up to today); '2627' -> '2627' (FY 2026-27). Anything else: BadRequest."""
    fy = str(value or "").strip().lower()
    if fy in ("", "all"):
        return ""
    if re.fullmatch(r"\d{4}", fy) and int(fy[2:]) == (int(fy[:2]) + 1) % 100:
        return fy
    raise BadRequest("Pick a financial year such as 2627 (FY 2026-27), or all for all data.")


def parse_limit(value, default=DEFAULT_LIMIT, most=MAX_LIMIT):
    if value in (None, ""):
        return default
    try:
        limit = int(str(value).strip())
    except ValueError:
        raise BadRequest("limit must be a whole number.") from None
    if not 1 <= limit <= most:
        raise BadRequest(f"limit must be between 1 and {most}.")
    return limit


def parse_page(offset, limit):
    """(offset, limit) of one search page: offset 0..49 (0 when not given); limit 1..10, or None when not given
    (the search's own size then: 20 for names, 10 for a type word). The caller keeps offset + limit <= 50."""
    if offset in (None, ""):
        start = 0
    else:
        try:
            start = int(str(offset).strip())
        except ValueError:
            raise BadRequest("offset must be a whole number.") from None
        if not 0 <= start < MAX_SEARCH_HITS:
            raise BadRequest(f"offset must be between 0 and {MAX_SEARCH_HITS - 1}: type more to narrow the search.")
    return start, parse_limit(limit, None, PAGE_LIMIT)


def parse_key(kind, value):
    """The key of a node: '16' or 'customer:16' -> 16 for a customer; a name for a category, state ..."""
    key = str(value or "").strip()
    if key.lower().startswith(f"{kind}:"):
        key = key[len(kind) + 1:].strip()
    if not key:
        raise BadRequest("Give the node's id.")
    if kind in ("customer", "product", "sales_person"):
        try:
            number = int(key)
        except ValueError:
            raise BadRequest(f"A {TYPE_NAMES[kind].lower()} id is a number (e.g. {kind}:16).") from None
        if number == -1:
            raise NotFound(f"The {UNKNOWN[kind][1].split(' (')[0]} (-1) is not drawn in the graph: its amount is "
                           "shown as a note on the nodes it belongs to.")
        return number
    if len(key) > 200:
        raise BadRequest("That id is too long.")
    return key


# ------------------------------------------------------------------ the period (all data / a FY)
def _period_sql(fy):
    """(join, where, params) that keep the lines of the period - never a line after today."""
    if fy:
        return CALENDAR, " AND c.financial_year = %s AND f.invoice_date <= CURDATE()", [fy]
    return "", " AND f.invoice_date <= CURDATE()", []


def fy_label(fy):
    return f"FY 20{fy[:2]}-{fy[2:]}"


def period(fy):
    """{fy, label, from, to, so_far, text}: the dates the numbers cover. A FY that is not over counts up to today."""
    def make():
        if fy:
            rows = _rows("SELECT MIN(full_date), MAX(full_date), CURDATE() FROM dim_calendar "
                         "WHERE financial_year = %s AND date_id <> -1", [fy])
            start, end, today = rows[0] if rows else (None, None, None)
            if start is None:
                raise BadRequest(f"{fy_label(fy)} is not in the calendar of the data.")
            if today < start:
                raise BadRequest(f"{fy_label(fy)} has not started yet.")
            so_far = today <= end
            label = fy_label(fy) + (" so far" if so_far else "")
            last = min(end, today)
        else:
            rows = _rows("SELECT MIN(invoice_date), CURDATE() FROM fact_invoice_lines")
            start, today = rows[0] if rows else (None, datetime.date.today())
            start, last, so_far, label = start or today, today, True, "All data up to today"
        return {"fy": fy, "label": label, "from": _day(start), "to": _day(last), "so_far": so_far,
                "text": f"{label} ({_day(start)} to {_day(last)})"}
    return _cached(("period", fy), make)


# ------------------------------------------------------------------ nodes and edges as JSON
def _node(kind, key, label, sub="", amount=None):
    """A card. 17-Dec: stage = its place in the customer lifecycle (graph_lifecycle.STAGES: customer, sales, rfq,
    product, bom, plan, shipment, serial, service, warranty) - the 3D view's layers."""
    node = {"id": f"{kind}:{key}", "type": kind, "type_name": TYPE_NAMES[kind], "key": str(key),
            "label": str(label or ""), "sub": str(sub or ""), "amount": None, "amount_text": "",
            "stage": graph_lifecycle.STAGES[kind]}
    if amount is not None:
        node.update(amount=round(_num(amount), 2), amount_text=indian(amount))
    return node


def _edge(source, target, kind, amount=None, quantity=None, invoices=None, **extra):
    edge = {"id": f"{source}|{kind}|{target}", "source": source, "target": target, "type": kind}
    if amount is not None:
        edge.update(amount=round(_num(amount), 2), amount_text=indian(amount))
    if quantity is not None:
        edge.update(quantity=_num(quantity), quantity_text=quantity_text(quantity))
    if invoices is not None:
        edge.update(invoices=int(invoices), invoices_text=indian(invoices, 0))
    edge.update(extra)
    return edge


def _ask(kind, label, when):
    """A question for the Ask page about this node ("Top products bought by Aurora ... in FY 2026-27 so far").
    It always names the period the graph counted, so the Assistant counts the same lines: a FY keeps its label
    ("in FY 2025-26", or "in FY 2026-27 so far" - the label of a running FY already ends in "so far"), and
    all data says "up to today" - 16-Nov: with no period the Assistant also counted the invoices dated after
    today. The document question stays without a period."""
    if when and when.get("fy"):
        period_words = f" in {when['label']}"
    elif when:
        period_words = " up to today"
    else:
        period_words = ""
    return {
        "customer": f"Top products bought by {label}{period_words}",
        "product": f"Top customers of {label}{period_words}",
        "category": f"Top customers for {label}{period_words}",
        "sales_person": f"Top customers handled by {label}{period_words}",
        "state": f"Top customers in {label}{period_words}",
        "sale_type": f"Top {label} customers{period_words}",
        "document": f"What does the {label} say?",
    }[kind]


# ------------------------------------------------------------------ what a node is (its own row)
def _info(kind, key):
    """(label, sub) of a node from its dimension row; NotFound when there is none."""
    if kind == "customer":
        rows = _rows("SELECT customer_name, CONCAT_WS(', ', city, COALESCE(state, country)), customer_group "
                     "FROM dim_customers WHERE customer_id = %s AND customer_id <> -1", [key])
        if rows:
            name, place, group = rows[0]
            return name, " · ".join(part for part in (place, group) if part)
    elif kind == "product":
        rows = _rows("SELECT p.product_description, p.product_code, " + CATEGORY + " "
                     "FROM dim_products p WHERE p.product_id = %s AND p.product_id <> -1", [key])
        if rows:
            name, code, category = rows[0]
            return name, " · ".join(part for part in (code, category) if part)
    elif kind == "category":
        rows = _rows(f"SELECT {CATEGORY}, COUNT(*) FROM dim_products p WHERE p.product_id <> -1 AND {CATEGORY} = %s "
                     f"GROUP BY {CATEGORY}", [key])
        if rows:
            return rows[0][0], _count_text(rows[0][1], "product")
    elif kind == "sales_person":
        rows = _rows("SELECT sales_person_name, designation FROM dim_sales_people "
                     "WHERE sales_person_id = %s AND sales_person_id <> -1", [key])
        if rows:
            return rows[0][0], rows[0][1] or ""
    elif kind == "state":
        rows = _rows(f"SELECT {STATE}, COUNT(*), MAX(cu.state IS NULL) FROM dim_customers cu "
                     f"WHERE cu.customer_id <> -1 AND {STATE} = %s GROUP BY {STATE}", [key])
        if rows:
            name, customers, foreign = rows[0]
            return name, f"{'Country' if foreign else 'State'} · {indian(customers, 0)} customers"
    elif kind == "sale_type":
        for name in SALE_TYPES:
            if name.lower() == str(key).lower():
                return name, "Sale type"
    raise NotFound(f"No {TYPE_NAMES[kind].lower()} '{key}' in the data.")


# ------------------------------------------------------------------ the numbers of a node and its links
def _totals(kind, key, fy, linked=LINKS, within=None):
    """The node's own numbers in the period, how many neighbours of each type it has, and its Unknown amounts. 28-Dec:
    within = (condition, parameters): only these lines, in place of all of the node's (graph_related; also below)."""
    lines_of, keys = within or (NODE_FILTER[kind], [key])
    join, where, params = _period_sql(fy)
    neighbours = [other for _, other, _ in linked[kind]]
    counts = [f"COUNT(DISTINCT CASE WHEN {GROUP[o][3]} THEN {GROUP[o][0]} END)" for o in neighbours]
    unknowns = [o for o in neighbours if o in UNKNOWN]
    sums = [f"SUM(CASE WHEN {UNKNOWN[o][0]} THEN f.net_taxable_value ELSE 0 END)" for o in unknowns]
    sql = (f"SELECT SUM(f.net_taxable_value), SUM(f.net_quantity), {INVOICES}, COUNT(*), MIN(f.invoice_date), "
           f"MAX(f.invoice_date), {', '.join(counts + sums)} FROM {_facts(lines_of, *counts)}{join} "
           f"WHERE {lines_of}{where}")  # 24-Dec: only the tables it uses (_facts) - the same lines
    row = _rows(sql, [*keys, *params])[0]
    amount, qty, invoices, lines, first, last = row[:6]
    found = {other: int(row[6 + i] or 0) for i, other in enumerate(neighbours)}
    unknown = {other: _num(row[6 + len(neighbours) + i]) for i, other in enumerate(unknowns)}
    return {"amount": _num(amount), "quantity": _num(qty), "invoices": int(invoices or 0), "lines": int(lines or 0),
            "from": _day(first), "to": _day(last), "found": found, "unknown": unknown}


def _links(kind, key, fy, limit, linked=LINKS):
    """[(edge, neighbour type, out, key, label, sub, amount, quantity, invoices)]: the top `limit` neighbours of
    each edge type by net sales (then the name, then the key) - one UNION query."""
    join, where, params = _period_sql(fy)
    parts, args = [], []
    for edge, other, out in linked[kind]:
        group_key, label, sub, keep = GROUP[other]
        grouped = list(dict.fromkeys(part for part in (group_key, label, sub) if part))
        parts.append(
            f"(SELECT '{edge}' AS edge, '{other}' AS other, {group_key} AS k, {label} AS label, "
            f"{sub or chr(39) * 2} AS sub, SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity, "
            f"{INVOICES} AS invoices FROM {_facts(NODE_FILTER[kind], *grouped)}{join} "
            f"WHERE {NODE_FILTER[kind]} AND {keep}{where} "
            f"GROUP BY {', '.join(grouped)} ORDER BY amount DESC, label, k LIMIT %s)")
        args += [key, *params, limit]
    outs = {edge + other: out for edge, other, out in linked[kind]}
    return [(edge, other, outs[edge + other], k, label, sub, amount, qty, invoices)
            for edge, other, k, label, sub, amount, qty, invoices in _rows(" UNION ALL ".join(parts), args)]


def _links_page(kind, key, fy, links, limit, offset=0, q="", category="", within=None):
    """22-Dec: ([the rows of _links], {neighbour type: how many there are in all}) of the given links of a node, in
    the same order as _links: the `limit` after the first `offset`, only those whose name or code holds q (a
    parameter; its own % and _ are plain characters) and, 23-Dec, only the lines of `category` when given. A page
    past the end has no row, and so no count."""
    lines_of, keys = within or (NODE_FILTER[kind], [key])
    join, where, params = _period_sql(fy)
    parts, args = [], []
    for edge, other, _ in links:
        group_key, label, sub, keep = GROUP[other]
        grouped = list(dict.fromkeys(part for part in (group_key, label, sub) if part))
        found = f" AND ({' OR '.join(f'{column} LIKE %s' for column in FIND_IN[other])})" if q else ""
        like = [f"%{escape_like(q)}%"] * len(FIND_IN[other]) if q else []
        inside = f" AND {CATEGORY} = %s" if category else ""
        parts.append(
            f"(SELECT '{edge}' AS link, '{other}' AS other, {group_key} AS k, {label} AS label, "
            f"{sub or chr(39) * 2} AS sub, SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity, "
            f"{INVOICES} AS invoices, COUNT(*) OVER () AS found "
            f"FROM {_facts(lines_of, *grouped, found, inside)}{join} "
            f"WHERE {lines_of} AND {keep}{found}{inside}{where} "
            f"GROUP BY {', '.join(grouped)} ORDER BY amount DESC, label, k LIMIT %s OFFSET %s)")
        args += [*keys, *like, *([category] if category else []), *params, limit, offset]
    outs = {other: out for _, other, out in links}
    rows = _rows(" UNION ALL ".join(parts), args) if parts else []
    return ([(edge, other, outs[other], k, label, sub, amount, qty, invoices)
             for edge, other, k, label, sub, amount, qty, invoices, _ in rows], {row[1]: int(row[8]) for row in rows})


def _product_categories(kind, key, fy, within=None):
    """23-Dec: the products group of a node by category, the biggest net sales first: [{key, label, products (how many
    of them it bought), amount, amount_text, quantity, quantity_text, invoices, invoices_text}] - the same lines as
    the group (the Unknown product left out), so they add up to it."""
    lines_of, keys = within or (NODE_FILTER[kind], [key])
    join, where, params = _period_sql(fy)
    rows = _rows(f"SELECT {CATEGORY} AS category, COUNT(DISTINCT f.product_id) AS products, "
                 f"SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity, {INVOICES} AS invoices "
                 f"FROM {_facts(CATEGORY, lines_of)}{join} WHERE {lines_of} AND {GROUP['product'][3]}{where} "
                 f"GROUP BY {CATEGORY} ORDER BY amount DESC, category", [*keys, *params])
    return [{"key": name, "label": name, "products": int(products), "amount": round(_num(amount), 2),
             "amount_text": indian(amount), "quantity": _num(quantity), "quantity_text": quantity_text(quantity),
             "invoices": int(invoices or 0), "invoices_text": indian(invoices, 0)}
            for name, products, amount, quantity, invoices in rows]


def _categories_of(products):
    """{product id (text): its category} of the given product cards."""
    keys = [int(card["key"]) for card in products]
    if not keys:
        return {}
    return {str(k): name for k, name in _rows(f"SELECT p.product_id, {CATEGORY} FROM dim_products p "
                                              f"WHERE p.product_id IN ({', '.join(['%s'] * len(keys))})", keys, len(keys))}


def _small_totals(fy):
    """{(type, key): net sales} of every category, state, sales person and sale type in the period (kept a while:
    these few nodes are on almost every graph, and adding them up reads all the lines)."""
    def make():
        join, where, params = _period_sql(fy)
        parts, args = [], []
        for kind in ("category", "state", "sales_person", "sale_type"):
            group_key, _, _, keep = GROUP[kind]
            parts.append(f"(SELECT '{kind}' AS kind, {group_key} AS k, SUM(f.net_taxable_value) AS amount "
                         f"FROM {_facts(group_key)}{join} WHERE {keep}{where} GROUP BY {group_key})")
            args += params
        return {(kind, str(k)): _num(amount) for kind, k, amount in _rows(" UNION ALL ".join(parts), args, 5000)}
    return _cached(("small", fy), make)


def _big_totals(keys, fy):
    """{(type, key): net sales} of the given customers and products in the period (their own index makes it quick)."""
    join, where, params = _period_sql(fy)
    parts, args = [], []
    for kind, column in (("customer", "f.customer_id"), ("product", "f.product_id")):
        wanted = sorted({int(k) for t, k in keys if t == kind})
        if wanted:
            marks = ", ".join(["%s"] * len(wanted))
            parts.append(f"(SELECT '{kind}' AS kind, {column} AS k, SUM(f.net_taxable_value) AS amount "
                         f"FROM fact_invoice_lines f{join} WHERE {column} IN ({marks}){where} GROUP BY {column})")
            args += [*wanted, *params]
    if not parts:
        return {}
    return {(kind, str(k)): _num(amount) for kind, k, amount in _rows(" UNION ALL ".join(parts), args, 1000)}


def _neighbour_amounts(keys, fy):
    """The net sales of each neighbour node (its size on the graph)."""
    totals = dict(_small_totals(fy)) if any(t in ("category", "state", "sales_person", "sale_type") for t, _ in keys) else {}
    totals.update(_big_totals(keys, fy))
    return totals


# ------------------------------------------------------------------ the company PDFs (documents)
def document_pages():
    """The pages of the company PDFs in pdfs/, read once: [{id, source, title, page, text}] ([] when they
    cannot be read - the graph then simply has no documents)."""
    def make():
        from .lc import pdfs  # the PDF reader is slow to import: only when documents are needed

        try:
            pages = pdfs.load_pdfs()
        except Exception as exc:  # no folder, no PDFs, a broken file
            log.warning("Knowledge graph: the PDFs could not be read: %s", exc)
            return []
        return [{"id": f"{page.metadata['source']}#{page.metadata['page']}", "source": page.metadata["source"],
                 "title": page.metadata["title"], "page": page.metadata["page"],
                 "text": " ".join(page.page_content.split())} for page in pages]
    return _cached(("pdf pages",), make)


SERIES_CODE = re.compile(r"\(([A-Z]{2,3}) series\)")
MODEL_CODE = re.compile(r"\b([A-Z]{2,3}-\d{2,4})\b")


def _series_code(pages, category):
    """'TP' when a PDF writes 'Trochoid pumps (TP series)' for this category; '' when none does."""
    heading = re.compile(_name_pattern(category).pattern + r"\s*\(([A-Z]{2,3}) series\)", re.I)
    for page in pages:
        found = heading.search(page["text"])
        if found:
            return found.group(1)
    return ""


def _name_pattern(name):
    """'Hydraulic motors' -> matches 'hydraulic motor' and 'hydraulic motors' (any case)."""
    base = name[:-1] if name.lower().endswith("s") else name
    return re.compile(r"\b" + re.escape(base) + r"s?\b", re.I)


def _code_pattern(code):
    """'TP' -> matches 'TP series', 'TP-50', 'GP and TP' (capitals only)."""
    return re.compile(r"\b" + re.escape(code) + r"\b")


def _categories():
    """Every category name of the items (not the Unknown row)."""
    return _cached(("categories",), lambda: [row[0] for row in _rows(
        f"SELECT DISTINCT {CATEGORY} FROM dim_products p WHERE p.product_id <> -1 ORDER BY 1")])


def document_links():
    """{category: [(document id, mentions)]}: the PDF pages that name a category ('Trochoid pumps' or
    'Trochoid pump') or its series code from the PDF's own headings ('TP series', 'TP-50'). Matched words only - no
    AI and no vectors, so the same pages come back every time. A category no page names has no entry."""
    def make():
        pages = document_pages()
        if not pages:
            return {}
        links = {}
        for category in _categories():
            patterns = [_name_pattern(category)]
            code = _series_code(pages, category)
            if code:
                patterns.append(_code_pattern(code))
            for page in pages:
                mentions = sum(len(pattern.findall(page["text"])) for pattern in patterns)
                if mentions:
                    links.setdefault(category, []).append((page["id"], mentions))
        return links
    return _cached(("document links",), make)


def _model_documents(text):
    """[(document id, model)]: the PDF pages that list a model code found in a product's description / code."""
    pages = document_pages()
    codes = {code for page in pages for code in SERIES_CODE.findall(page["text"])}
    found = []
    for page in pages:
        for model in sorted(set(MODEL_CODE.findall(page["text"]))):
            if model.split("-")[0] in codes and re.search(r"\b" + re.escape(model) + r"\b", text or ""):
                found.append((page["id"], model))
    return found


def _document_node(page):
    node = _node("document", page["id"], f"{page['title']}, page {page['page']}", page["source"])
    node["text"] = page["text"][:400]
    return node


def _page(key):
    for page in document_pages():
        if page["id"] == key:
            return page
    raise NotFound(f"No document page '{key}' (the company PDFs could not be read, or the page does not exist).")


# ------------------------------------------------------------------ the search box: names, type words, close spellings
def _names():
    """{"entries": {type: [entry]}, "words": {(type, field): {word: [position]}}}: every customer, product,
    category, sales person and state, read once and kept (_cached). An entry is {key, label, sub, find}: find
    is the lower-case text a type word filters on (a customer's name, city and state; a product's description,
    code and category). The words are those of the label ("label") and of find ("find"), for close spellings."""
    def make():
        rows = _rows(
            "(SELECT 'customer' AS kind, customer_id AS k, customer_name AS label, "
            "CONCAT_WS(', ', city, COALESCE(state, country)) AS sub, '' AS more FROM dim_customers "
            "WHERE customer_id <> -1) UNION ALL "
            "(SELECT 'product', product_id, product_description, product_code, "
            "COALESCE(product_category, sap_segment, 'Not classified') FROM dim_products WHERE product_id <> -1) "
            "UNION ALL (SELECT 'category', cat, cat, CONCAT(COUNT(*), ' products'), '' FROM (SELECT "
            "COALESCE(product_category, sap_segment, 'Not classified') AS cat FROM dim_products "
            "WHERE product_id <> -1) x GROUP BY cat) UNION ALL "
            "(SELECT 'sales_person', sales_person_id, sales_person_name, COALESCE(designation, ''), '' "
            "FROM dim_sales_people WHERE sales_person_id <> -1) UNION ALL "
            "(SELECT 'state', st, st, CONCAT(COUNT(*), ' customers'), '' FROM (SELECT COALESCE(state, country) AS st "
            "FROM dim_customers WHERE customer_id <> -1) x WHERE st IS NOT NULL GROUP BY st)", [], NAMES_MAX)
        entries = {kind: [] for kind in NAMED_TYPES}
        words = {(kind, field): {} for kind in NAMED_TYPES for field in ("label", "find")}
        for kind, k, label, sub, more in rows:
            if kind not in entries or label is None:
                continue
            label, sub = str(label), str(sub or "")
            find = label if kind in ("category", "sales_person", "state") else " ".join((label, sub, str(more or "")))
            entry = {"key": str(k), "label": label, "sub": sub, "find": find.lower()}
            position = len(entries[kind])
            entries[kind].append(entry)
            for field, text in (("label", label), ("find", find)):
                for word in set(_words(text)):
                    words[(kind, field)].setdefault(word, []).append(position)
        return {"entries": entries, "words": words}
    return _cached(("names",), make)


def _words(text):
    """The words of a name that close spellings can match, in lower case: 'Trochoid pump CP-107' -> trochoid, pump
    (words of fewer than 3 characters and numbers are left out)."""
    return [word for word in WORD.findall(str(text or "").lower()) if len(word) >= 3 and not word.isdigit()]


def _sales():
    """{(type, key): net sales} of every customer, product, category, state and sales person in all the data up to
    today (the same sums as the graph: SUM(net_taxable_value), credit notes are negative already, never after
    today), kept (_cached) - the ranking of a type word."""
    def make():
        join, where, params = _period_sql("")
        parts, args = [], []
        for kind, column in (("customer", "f.customer_id"), ("product", "f.product_id")):
            parts.append(f"(SELECT '{kind}' AS kind, {column} AS k, SUM(f.net_taxable_value) AS amount "
                         f"FROM fact_invoice_lines f{join} WHERE {column} <> -1{where} GROUP BY {column})")
            args += params
        totals = {(kind, str(k)): _num(amount)
                  for kind, k, amount in _rows(" UNION ALL ".join(parts), args, NAMES_MAX)}
        totals.update(_small_totals(""))
        return totals
    return _cached(("sales",), make)


def _type_query(text):
    """('customer', ['tamil']) for 'customers in Tamil', ('sales_person', []) for 'sales people', (None, []) when
    the text does not start with a type word. Small words such as in / of / the are dropped."""
    words = [word.strip(".,;:!?\"'()") for word in text.lower().split()]
    words = [word for word in words if word]
    first = 0
    while first < len(words) - 1 and words[first] in LEAD_WORDS:
        first += 1
    for size in (2, 1):
        head = " ".join(words[first:first + size])
        if len(words) - first >= size and head in TYPE_WORDS:
            rest = [word for word in words[first + size:] if word not in FILLER_WORDS]
            return TYPE_WORDS[head], rest[:MAX_TYPED_WORDS]
    return None, []


def _top(kind, words, offset=0, size=TOP_LIMIT):
    """([node], total): the nodes offset .. offset + size of a type by net sales, and how many there are in all;
    with words, only those whose find text holds every word (a customer's name, city or state; a product's
    description, code or category; a sales person's name). The order is fixed - net sales, then the name, then
    the id - so the pages of "Show more" never repeat or skip a node. Counted from the kept names: no SQL."""
    entries = _names()["entries"][kind]
    if words:
        entries = [entry for entry in entries if all(word in entry["find"] for word in words)]
        if not entries:
            return [], 0
    amounts = _sales()
    ranked = sorted(entries, key=lambda e: (-amounts.get((kind, e["key"]), 0.0), e["label"].lower(),
                                            int(e["key"]) if e["key"].isdigit() else 0, e["key"]))
    return ([_node(kind, e["key"], e["label"], e["sub"], amounts.get((kind, e["key"]), 0.0))
             for e in ranked[offset:offset + size]], len(entries))


def _many(count, kind):
    """'4,982 customers', '1 customer' (Indian commas, as the app writes numbers)."""
    return f"{indian(count, 0)} {TYPE_ONE[kind] if count == 1 else TYPE_PLURALS[kind]}"


def _close(text, kinds, field="label"):
    """Nodes whose name is a close spelling of the text ('aurra' -> Aurora Hydraulics ..., 'rekka' -> Rekha Pillai),
    marked fuzzy: every typed word of 4 characters or more must be near a word of the name (difflib ratio
    FUZZY_CUTOFF or more); the best first (the words, then the whole name), at most FUZZY_PER_TYPE of a type and
    FUZZY_LIMIT in all. Python only: the typed text never goes into SQL here."""
    typed = list(dict.fromkeys(w for w in WORD.findall(text.lower())
                               if len(w) >= FUZZY_MIN_WORD and not w.isdigit() and w not in FILLER_WORDS))
    typed = typed[:MAX_TYPED_WORDS]
    if not typed:
        return []
    names = _names()
    amounts = _sales()
    whole_typed = " ".join(typed)
    found = []
    for kind in kinds:
        entries, index = names["entries"].get(kind, []), names["words"].get((kind, field), {})
        if not entries:
            continue
        vocabulary = list(index)
        per_word = []  # for each typed word: {position: the best ratio of a word of that name}
        for word in typed:
            best = {}
            for match in difflib.get_close_matches(word, vocabulary, n=25, cutoff=FUZZY_CUTOFF):
                ratio = difflib.SequenceMatcher(None, word, match).ratio()
                for position in index[match]:
                    if ratio > best.get(position, 0.0):
                        best[position] = ratio
            per_word.append(best)
        common = set(per_word[0]).intersection(*per_word[1:])
        scored = []
        for position in common:
            entry = entries[position]
            words_score = sum(best[position] for best in per_word) / len(per_word)
            scored.append((round(words_score, 2), amounts.get((kind, entry["key"]), 0.0), entry))
        scored.sort(key=lambda s: (-s[0], -s[1], s[2]["label"].lower()))
        for words_score, amount, entry in scored[:FUZZY_CANDIDATES]:
            # the words first, then the bigger seller; the whole name only breaks a tie ('hydrolic': the
            # category Hydraulic motors before the many hydraulic motor items)
            whole = difflib.SequenceMatcher(None, whole_typed, entry["label"].lower()).ratio()
            found.append((words_score, amount, round(whole, 2), kind, entry))
    found.sort(key=lambda s: (-s[0], -s[1], -s[2], s[4]["label"].lower()))
    # a fair mix: at most FUZZY_PER_TYPE of a type first, then the rest of the best until FUZZY_LIMIT
    per_type, first, later = {}, [], []
    for hit in found:
        per_type[hit[3]] = per_type.get(hit[3], 0) + 1
        (first if per_type[hit[3]] <= FUZZY_PER_TYPE else later).append(hit)
    chosen = (first + later)[:FUZZY_LIMIT]
    chosen.sort(key=lambda s: (-s[0], -s[1], -s[2], s[4]["label"].lower()))
    nodes = []
    for _, amount, _, kind, entry in chosen:
        hit = _node(kind, entry["key"], entry["label"], entry["sub"], amount)
        hit["fuzzy"] = True
        nodes.append(hit)
    return nodes


def _reply(text, results, match="name", match_type="", note="", total=None):
    """The search reply: {q, results} as always, and (optional, for the page) how the nodes were found:
    match = name (the name holds the text) / top (a type word) / type (a type word and text); fuzzy = some
    nodes are close spellings; note = a line for under the box; total = how many nodes the search finds in all
    (left out for close spellings: those are one short list, with no "Show more")."""
    reply = {"q": text, "results": results, "match": match, "match_type": match_type, "note": note,
             "fuzzy": any(hit.get("fuzzy") for hit in results)}
    if total is not None:
        reply["total"] = int(total)
    return reply


def _type_search(text, kind, words, offset=0, size=TOP_LIMIT):
    """The reply to a type word ('customers', 'customer tamil'), or None when the words find nothing (then the
    plain search runs on the whole text: a name may start with a type word). The note counts them all:
    'Top 10 of 4,982 customers by net sales ...'."""
    plural = TYPE_PLURALS[kind]
    hits, total = _top(kind, words, offset, size)
    shown = offset + len(hits)
    if not words:
        if not total:
            return _reply(text, [], "top", kind, f"No {plural} in the data.", total=0)
        if total > shown:
            note = f"Top {shown} of {_many(total, kind)} by net sales (all data up to today){NARROW}"
        else:
            note = f"{'All ' if total > 1 else ''}{_many(total, kind)} by net sales (all data up to today)"
        return _reply(text, hits, "top", kind, note, total)
    said = " ".join(words)
    if total:
        if total > shown:
            note = f"{shown} of {_many(total, kind)} matching \"{said}\" by net sales (all data up to today){NARROW}"
        else:
            note = f"{_many(total, kind)} matching \"{said}\" by net sales (all data up to today)"
        return _reply(text, hits, "type", kind, note, total)
    close = _close(said, [kind], "find")[:TOP_LIMIT]
    if close:  # close spellings come on the first page only (no "Show more" for them)
        return _reply(text, [] if offset else close, "type", kind,
                      f"No {plural} match \"{said}\" exactly - did you mean one of these?")
    return None


def _bom_search_node(kind, key, label, sub):
    node = _node(kind, key, label, sub)
    node.update(simulated=True, **graph_bom.kind_fields(
        graph_bom.item_type(key) if kind == "item" else graph_bom.supplier_type(key)))
    return node


def _bom_type_query(text):
    """17-Dec: (card type, item types, [the other words], plural) for 'raw materials', 'component SA-TPH',
    'suppliers' ... (graph_bom.ITEM_WORDS), else (None, None, [], '')."""
    words = [word.strip(".,;:!?\"'()") for word in text.lower().split()]
    words = [word for word in words if word]
    first = 0
    while first < len(words) - 1 and words[first] in LEAD_WORDS:
        first += 1
    for size in (2, 1):
        head = " ".join(words[first:first + size])
        if len(words) - first >= size and head in graph_bom.ITEM_WORDS:
            kind, item_types = graph_bom.ITEM_WORDS[head]
            rest = [word for word in words[first + size:] if word not in FILLER_WORDS]
            plural = head if head.endswith("s") else {
                "assembly": "assemblies", "subassembly": "subassemblies", "sub assembly": "sub assemblies", "raw stock": "raw stock items",
                "bom item": "BOM items"}.get(head, head + "s")
            return kind, item_types, rest[:MAX_TYPED_WORDS], plural
    return None, None, [], ""


def _bom_type_search(text, kind, item_types, words, plural, offset=0, size=TOP_LIMIT):
    """The reply to a BOM type word ('raw materials', 'suppliers sup0'), by code; None when nothing is found (the
    plain search then runs on the whole text). Every node is marked simulated."""
    hits = graph_bom.find(" ".join(words), (kind,), item_types)
    if not hits:
        return None
    total = len(hits)
    results = [_bom_search_node(*hit) for hit in hits[offset:offset + size]]
    shown = offset + len(results)
    said = f" matching \"{' '.join(words)}\"" if words else ""
    note = (f"{indian(shown, 0)} of {indian(total, 0)} {plural}{said} (by code){NARROW}"
            if total > shown else f"{indian(total, 0)} {plural}{said} (by code)")
    return _reply(text, results, "type" if words else "top", kind, note, total)


# ------------------------------------------------------------------ the three calls of the API
def search(q, types="", offset=None, limit=None):
    """_search_reply()'s reply (below), kept per request (_kept_reply: until a new data load or a restart)."""
    return _kept_reply(("search", _raw(q), _raw(types), _raw(offset), _raw(limit)),
                       lambda: _search_reply(q, types, offset, limit))


def _search_reply(q, types="", offset=None, limit=None):
    """{q, results: [node, ...], match, match_type, note, fuzzy, total}: what the search box shows - 0 AI tokens.
    1. a type word ('customers', 'sales people', 'states'): the top 10 of that type by net sales;
    2. a type word and text ('customer tamil', 'customers in haryana', 'sales person rekha'): that type filtered
       by the text (a customer's name, city or state ...), top by net sales;
    3. else up to 20 nodes whose name (or product code) holds the text, as before;
    4. when that finds fewer than 3: close spellings of the names ('aurra', 'rekka', 'hydrolic'), marked fuzzy.
    total = how many nodes 1-3 find in all; offset / limit (1..10) give the next ones in the same order ("Show
    more"), never past the 50th (offset + limit <= 50). Close spellings are one list, with no total and no pages.
    The typed text only ever goes into SQL as a LIKE parameter (the names and sales are read with fixed SQL and
    kept a while; type words and close spellings are matched in Python)."""
    text = " ".join(str(q or "").split())[:MAX_SEARCH_CHARS]
    if len(text) < MIN_SEARCH:
        raise BadRequest(f"Type at least {MIN_SEARCH} characters to search.")
    wanted = parse_types(types)
    offset, limit = parse_page(offset, limit)
    bom_kind, item_types, bom_words, plural = _bom_type_query(text)
    if bom_kind in wanted:
        reply = _bom_type_search(text, bom_kind, item_types, bom_words, plural, offset,
                                 min(limit or TOP_LIMIT, MAX_SEARCH_HITS - offset))
        if reply is not None:
            return reply
    kind, words = _type_query(text)
    fuzzy_text = text
    if kind in wanted:
        reply = _type_search(text, kind, words, offset, min(limit or TOP_LIMIT, MAX_SEARCH_HITS - offset))
        if reply is not None:
            return reply
        fuzzy_text = " ".join(words)  # the type word itself is not a name to spell
    results, total = _name_search(text, wanted, offset, min(limit or SEARCH_LIMIT, MAX_SEARCH_HITS - offset))
    named = [kind for kind in wanted if kind in NAMED_TYPES]
    if total < FUZZY_BELOW and named:
        seen = {hit["id"] for hit in results}
        close = [hit for hit in _close(fuzzy_text, named) if hit["id"] not in seen][:FUZZY_LIMIT - total]
        if close:  # one list on the first page only, with no total (no "Show more" for close spellings)
            if offset:
                return _reply(text, [])
            return _reply(text, results + close, note=f"No exact match for \"{text}\" - did you mean one of these?"
                          if not results else "")
    shown = offset + len(results)
    note = (f"{indian(shown, 0)} of {indian(total, 0)} matches{NARROW}" if total > shown
            else f"All {indian(total, 0)} matches" if offset and total else "")
    return _reply(text, results, note=note, total=total)


# the name search of each type: (its rows - names that start with the text first, then a-z, then the id, so the
# pages never repeat or skip; its count). Fixed SQL text: the typed text is only ever a LIKE parameter.
NAME_SQL = {
    "customer": (
        "(SELECT 'customer' AS kind, customer_id AS k, customer_name AS label, "
        "CONCAT_WS(', ', city, COALESCE(state, country)) AS sub, customer_name LIKE %s AS starts "
        "FROM dim_customers WHERE customer_id <> -1 AND customer_name LIKE %s "
        "ORDER BY starts DESC, customer_name, customer_id LIMIT %s)",
        "(SELECT 'customer' AS kind, COUNT(*) AS found FROM dim_customers "
        "WHERE customer_id <> -1 AND customer_name LIKE %s)"),
    "product": (
        "(SELECT 'product' AS kind, product_id AS k, product_description AS label, "
        "product_code AS sub, (product_description LIKE %s OR product_code LIKE %s) AS starts "
        "FROM dim_products WHERE product_id <> -1 AND (product_description LIKE %s OR product_code LIKE %s) "
        "ORDER BY starts DESC, product_description, product_id LIMIT %s)",
        "(SELECT 'product' AS kind, COUNT(*) AS found FROM dim_products "
        "WHERE product_id <> -1 AND (product_description LIKE %s OR product_code LIKE %s))"),
    "category": (
        "(SELECT 'category' AS kind, cat AS k, cat AS label, CONCAT(COUNT(*), ' products') AS sub, "
        "cat LIKE %s AS starts FROM (SELECT COALESCE(product_category, sap_segment, 'Not classified') AS cat "
        "FROM dim_products WHERE product_id <> -1) x WHERE cat LIKE %s GROUP BY cat "
        "ORDER BY starts DESC, cat LIMIT %s)",
        "(SELECT 'category' AS kind, COUNT(DISTINCT cat) AS found FROM (SELECT "
        "COALESCE(product_category, sap_segment, 'Not classified') AS cat FROM dim_products "
        "WHERE product_id <> -1) x WHERE cat LIKE %s)"),
    "sales_person": (
        "(SELECT 'sales_person' AS kind, sales_person_id AS k, sales_person_name AS label, "
        "COALESCE(designation, '') AS sub, sales_person_name LIKE %s AS starts FROM dim_sales_people "
        "WHERE sales_person_id <> -1 AND sales_person_name LIKE %s "
        "ORDER BY starts DESC, sales_person_name, sales_person_id LIMIT %s)",
        "(SELECT 'sales_person' AS kind, COUNT(*) AS found FROM dim_sales_people "
        "WHERE sales_person_id <> -1 AND sales_person_name LIKE %s)"),
    "state": (
        "(SELECT 'state' AS kind, st AS k, st AS label, CONCAT(COUNT(*), ' customers') AS sub, "
        "st LIKE %s AS starts FROM (SELECT COALESCE(state, country) AS st FROM dim_customers "
        "WHERE customer_id <> -1) x WHERE st LIKE %s GROUP BY st ORDER BY starts DESC, st LIMIT %s)",
        "(SELECT 'state' AS kind, COUNT(DISTINCT st) AS found FROM (SELECT COALESCE(state, country) AS st "
        "FROM dim_customers WHERE customer_id <> -1) x WHERE st LIKE %s)"),
}


def _name_search(text, wanted, offset=0, size=SEARCH_LIMIT):
    """([node], total): the nodes offset .. offset + size of those whose name (or product code) holds the text -
    a fair mix of the types, names that start with it first - and how many there are in all. Each type reads only
    its first offset + size rows (at most 50); only a type that fills them is counted with a COUNT query (the
    same LIKE parameter), so a small search costs no extra query. The text only ever goes in as a LIKE parameter."""
    like, start = f"%{escape_like(text)}%", f"{escape_like(text)}%"
    upto = offset + size
    sql_kinds = [kind for kind in NAME_SQL if kind in wanted]
    parts, args = [], []
    for kind in sql_kinds:
        parts.append(NAME_SQL[kind][0])
        args += ([start, start, like, like] if kind == "product" else [start, like]) + [upto]
    found = {kind: [] for kind in wanted}
    if parts:
        for kind, k, label, sub, _ in _rows(" UNION ALL ".join(parts), args):
            found[kind].append(_node(kind, k, label, sub))
    counts = {kind: len(found[kind]) for kind in sql_kinds}
    needle = text.lower()
    if "sale_type" in wanted:
        found["sale_type"] = [_node("sale_type", name, name, "Sale type") for name in SALE_TYPES if needle in name.lower()]
        counts["sale_type"] = len(found["sale_type"])
    if "document" in wanted:
        pages = [page for page in document_pages() if needle in page["title"].lower() or needle in page["source"].lower()]
        found["document"] = [_document_node(page) for page in pages[:upto]]
        counts["document"] = len(pages)
    for bom_kind in BOM_TYPES:  # 17-Dec: the simulated BOM items and suppliers (in Python over the kept BOM read)
        if bom_kind in wanted:
            hits = graph_bom.find(text, (bom_kind,))
            found[bom_kind] = [_bom_search_node(*hit) for hit in hits[:upto]]
            counts[bom_kind] = len(hits)
    # 17-Dec: an RFQ / order / shipment / serial / ticket / claim number (a prefix LIKE parameter, simulated records)
    for life_kind, (hits, total) in graph_lifecycle.find(text, [k for k in LIFE_TYPES if k in wanted], upto).items():
        found[life_kind] = hits
        counts[life_kind] = total
    full = [kind for kind in sql_kinds if counts[kind] >= upto]  # there may be more of these: count them
    if full:
        count_args = []
        for kind in full:
            count_args += [like, like] if kind == "product" else [like]
        for kind, number in _rows(" UNION ALL ".join(NAME_SQL[kind][1] for kind in full), count_args):
            counts[kind] = max(counts[kind], int(number or 0))
    # a fair mix: one of each type in turn. Each list is in a fixed order, so the first n of the mix are the
    # same whatever longer lists are read - the pages never repeat or skip a node
    mixed, queues = [], [list(found[kind]) for kind in wanted if found.get(kind)]
    while queues and len(mixed) < upto:
        for queue in list(queues):
            if len(mixed) < upto:
                mixed.append(queue.pop(0))
            if not queue:
                queues.remove(queue)
    return mixed[offset:upto], sum(counts.values())


def node(kind, key, fy="", limit=DEFAULT_LIMIT, connections=False, band="", offset=None, q="", category="",
         only=()):
    """{node, period, neighbours, edges, groups, notes}: one node with its totals in the period and its top
    `limit` neighbours of each edge type (by net sales), the edges carrying their numbers raw and as text.
    17-Dec: an item / supplier (the simulated BOM) or a lifecycle record (rfq, plan, shipment, serial, ticket,
    claim) is its one-step path (drill's reply).
    22-Dec: connections, band, offset, q, category - Show connections (_connections below); without connections they are
    refused, and the reply is as it always was.
    28-Dec: only = the cards the user came through ("type:key", first to last): Show connections of only what is linked to
    all of them (graph_related.py); without it the whole card, as before."""
    kind = parse_type(kind, GRAPH_TYPES + ("visit",))  # 28-Dec: a service visit is a card of its own too
    only = [one for one in ([only] if isinstance(only, str) else only or ()) if str(one or "").strip()]
    if connections:
        return _connections(kind, key, fy, limit, band, offset, q, category, only)
    if only:
        raise BadRequest("only goes with connections=1.")
    if band or offset not in (None, "") or q or category:
        raise BadRequest("band, offset, q and category go with connections=1.")
    if kind in BOM_TYPES or kind in LIFE_TYPES:
        return drill([f"{kind}:{str(key or '').strip()}"], fy, limit)
    if kind == "visit":  # not a step of a path: its own record and links
        return _connections(kind, key, fy, limit, "", None, "")
    fy = parse_fy(fy)
    limit = parse_limit(limit)
    key = parse_key(kind, key)
    return _kept_reply(("node", kind, str(key), fy, limit),
                       lambda: _document_reply(key, fy) if kind == "document"
                       else _sales_node(kind, key, fy, limit, LINKS))


def _sales_node(kind, key, fy, limit, linked):
    """node()'s reply of a card of the sales lines, with the given links (LINKS / CONNECTIONS)."""
    label, sub = _info(kind, key)
    when = period(fy)
    totals = _totals(kind, key, fy, linked)
    center = _node(kind, key, label, sub, totals["amount"])
    center.update(quantity=totals["quantity"], quantity_text=quantity_text(totals["quantity"]),
                  invoices=totals["invoices"], invoices_text=indian(totals["invoices"], 0), lines=totals["lines"],
                  data_from=totals["from"], data_to=totals["to"], ask=_ask(kind, label, when))
    neighbours, edges = _link_cards(center["id"], _links(kind, key, fy, limit, linked) if totals["lines"] else [], fy)
    groups = []
    for edge, other, _ in linked[kind]:
        shown = sum(1 for e in edges if e["type"] == edge and (e["target"] if e["source"] == center["id"]
                                                               else e["source"]).startswith(f"{other}:"))
        groups.append({"edge": edge, "type": other, "shown": shown, "total": totals["found"][other]})
    notes = []
    if not totals["lines"]:
        notes.append(f"No sales lines in {when['text']}.")
    for other, amount in totals["unknown"].items():
        if amount:
            notes.append(f"{UNKNOWN[other][1]}: {indian(amount)} is in the total but not drawn.")
    _add_documents(kind, key, center, neighbours, edges, groups)
    return {"node": center, "period": when, "neighbours": neighbours, "edges": edges, "groups": groups,
            "notes": notes}


def _link_cards(center, links, fy):
    """(neighbours, edges) of the rows of _links: each neighbour once with its OWN net sales in the period (its size
    on the graph), each edge with the amount of the link (what this customer bought of this product)."""
    amounts = _neighbour_amounts({(other, str(k)) for _, other, _, k, *_ in links}, fy) if links else {}
    neighbours, edges, seen = [], [], set()
    for edge, other, out, k, other_label, other_sub, amount, qty, invoices in links:
        neighbour = _node(other, k, other_label, other_sub, amounts.get((other, str(k)), amount))
        if neighbour["id"] not in seen:
            seen.add(neighbour["id"])
            neighbours.append(neighbour)
        source, target = (center, neighbour["id"]) if out else (neighbour["id"], center)
        edges.append(_edge(source, target, edge, amount, qty, invoices))
    return neighbours, edges


# ------------------------------------------------------------------ Show connections (22-Dec)
def parse_find(q):
    """The text of Show connections' search box ('' for none), at most MAX_SEARCH_CHARS."""
    text = str(q or "").strip()
    if len(text) > MAX_SEARCH_CHARS:
        raise BadRequest(f"The search text is too long (at most {MAX_SEARCH_CHARS} characters).")
    return text


def _count_sub(kind, reply):
    """23-Dec: the second line of a category / state / sale type counts what its groups count (those with sales in the
    period), not every row of the product / customer list."""
    counted = {"category": "product", "state": "customer"}.get(kind)
    if counted:
        node = reply["node"]
        total = next(g["total"] for g in reply["groups"] if g["type"] == counted)
        head = [part for part in node["sub"].split(" · ")[:-1] if part]
        node["sub"] = " · ".join([*head, _count_text(total, counted)])


def _by_category(kind):
    """May the products group of this node type be opened by category? (Not a category's own: they are all in it.)"""
    return kind != "category" and any(other == "product" for _, other, _ in CONNECTIONS.get(kind, []))


def _connections(kind, key, fy, limit, band, offset, q, category="", only=()):
    """The node's reply for Show connections. No band, offset or q: node()'s reply with the links of CONNECTIONS (a
    product: its customers, sales people, states / countries, category, document pages). band (a group's band, else
    its type) with offset: the next `limit` cards of that group; q: the cards whose name or code holds it, of every
    group (or of band), groups[].total = how many match in all. A page / search reply has the bare node (no
    totals) and only the groups with a card - total 0 for a page past the end. 23-Dec: a products group with more
    than CATEGORY_FROM products has its categories (_product_categories; a BOM card's: _group_by_category) when there
    are 2 or more; category (with that group's band): only the products of that one.
    24-Dec: kept (_cached), a search with q too."""
    fy, limit, offset, q = parse_fy(fy), parse_limit(limit), parse_offset(offset, CONNECTIONS_OFFSET), parse_find(q)
    band = str(band or "").strip()
    if offset and not band:
        raise BadRequest("offset goes with band: the group to read more of.")
    category = str(category or "").strip()
    if len(category) > MAX_SEARCH_CHARS:
        raise BadRequest(f"The category is too long (at most {MAX_SEARCH_CHARS} characters).")
    if only:
        from . import graph_related  # it imports this module
        return graph_related.reply(kind, key, only, fy, limit, band, offset, q, category)
    # 24-Dec: the reply is the same for every user, so it is kept (_cached: until a new data load or a restart) per
    # card, period, limit, group, page, category and - under its own name - typed text; a refused call is not kept
    kept = ("connections", kind, str(key or "").strip(), fy, limit, band, offset, category)
    if q:
        kept = ("connections find", *kept[1:], q)
    return _kept_reply(kept, lambda: _connections_reply(kind, key, fy, limit, band, offset, q, category))


def _connections_reply(kind, key, fy, limit, band, offset, q, category):
    """_connections' reply, read from the data (its values already parsed). 28-Dec: with the groups of graph_across (new:
    is `band` one of them?), all in its ORDER."""
    from . import graph_across  # it imports this module

    new = graph_across.has(kind, band)
    if category and not new and (not band or kind in LINKS and (band != "product" or not _by_category(kind))):
        raise BadRequest("category goes with the band of the products of a card, when they are in more than one category.")
    if kind not in LINKS:  # a document page, or a BOM / lifecycle card: its few groups are read whole, then cut
        reply = (_document_reply(parse_key(kind, key), fy) if kind == "document"
                 else graph_lifecycle.visit_reply(_life_key(kind, key), period(fy)) if kind == "visit"
                 else drill([f"{kind}:{str(key or '').strip()}"], fy, CONNECTIONS_MOST, CONNECTIONS_MOST))
        if kind == "item" and reply["node"]["type"] == "product":  # a finished product's code: its product card
            return _connections_reply("product", reply["node"]["key"], fy, limit, band, offset, q, category)
        key = reply["node"]["key"]  # as the data writes it
        if new:
            return graph_across.page(reply, kind, key, band, limit, offset, q, category)
        if kind in LIFE_TYPES or kind == "visit":  # 23-Dec: and the product, customer, sales person, shipment of the record
            reply = graph_lifecycle.with_related(reply)
        if band and band not in [_band_of(group) for group in reply["groups"]]:
            raise BadRequest("This card has no such group of connections.")
        reply = _cut(_group_by_category(reply, band, q, category), limit, band, offset, q)
        return graph_across.with_facts(reply if band else graph_across.extend(reply, kind, key, limit, q))
    key = parse_key(kind, key)
    links = CONNECTIONS[kind]
    with_pages = kind in ("category", "product")
    if band and not new and band not in [other for _, other, _ in links] + (["document"] if with_pages else []):
        raise BadRequest("This card has no such group of connections.")
    if not band and not q:
        reply = _sales_node(kind, key, fy, limit, CONNECTIONS)
        _count_sub(kind, reply)
        for group in reply["groups"]:
            if group["type"] == "product" and group["total"] > CATEGORY_FROM and _by_category(kind):
                categories = _product_categories(kind, key, fy)
                if len(categories) > 1:
                    group["categories"] = categories
        pages = _cut({**reply, "groups": [g for g in reply["groups"] if g["type"] == "document"]}, limit)
        rest = [n for n in reply["neighbours"] if n["type"] != "document"]
        return graph_across.extend({**reply, "neighbours": rest + pages["neighbours"],
                                    "edges": [e for e in reply["edges"] if e["type"] != "COVERED_BY"] + pages["edges"],
                                    "groups": [g for g in reply["groups"] if g["type"] != "document"] + pages["groups"]},
                                   kind, key, limit)
    label, sub = _info(kind, key)
    center = _node(kind, key, label, sub)
    if new:
        return graph_across.page({"node": center, "period": period(fy), "notes": []}, kind, key, band, limit, offset, q, category)
    rows, found = _links_page(kind, key, fy, [link for link in links if band in ("", link[1])], limit, offset, q,
                              category)
    neighbours, edges = _link_cards(center["id"], rows, fy)
    products = [n for n in neighbours if n["type"] == "product"] if q and _by_category(kind) else []
    of = _categories_of(products)  # where each one found belongs (the page opens that category)
    for card in products:
        card["category"] = of.get(card["key"], "")
    groups = [{"edge": edge, "type": other, "shown": sum(1 for row in rows if row[1] == other), "total": found.get(other, 0)}
              for edge, other, _ in links if other in found or band == other]
    reply = {"node": center, "period": period(fy), "neighbours": neighbours, "edges": edges, "groups": groups,
             "notes": []}
    if with_pages and band in ("", "document"):
        whole = {**reply, "neighbours": [], "edges": [], "groups": []}
        _add_documents(kind, key, center, whole["neighbours"], whole["edges"], whole["groups"])
        pages = _cut(whole, limit, "", offset, q)
        for part in ("neighbours", "edges", "groups"):
            reply[part] += pages[part]
    return reply if band else graph_across.extend(reply, kind, key, limit, q)


def _group_by_category(reply, band, q, category):
    """23-Dec: the whole reply of a BOM / lifecycle card for its many products (a bought part is used in 1,000 of
    them): a group of only products, more than CATEGORY_FROM in 2 or more categories, has its categories - their
    number of products, the most first; such a link has no sales, so no amount. category: only that group's
    products of it. q: each product has its category."""
    center = reply["node"]["id"]
    by_id = {n["id"]: n for n in reply["neighbours"]}
    groups, edges = [], reply["edges"]
    for group in reply["groups"]:
        mine = [(e, by_id.get(e["target"] if e["source"] == center else e["source"])) for e in reply["edges"]
                if e["type"] == group["edge"]]
        cards = [card for _, card in mine if card]
        many = len(cards) > CATEGORY_FROM and all(card["type"] == "product" for card in cards)
        if category and _band_of(group) == band and not many:
            raise BadRequest("category goes with the band of the products of a card, when they are in more than one category.")
        if many and (not band or _band_of(group) == band):
            of = _categories_of(cards)
            counts = {}
            for card in cards:
                name = of.get(card["key"], "Not classified")
                counts[name] = counts.get(name, 0) + 1
                if q:
                    card["category"] = name
            if category:
                out = {e["id"] for e, card in mine if card and of.get(card["key"], "Not classified").lower() != category.lower()}
                edges = [e for e in edges if e["id"] not in out]
                group = {**group, "total": len(cards) - len(out)}
            elif not band and not q and len(counts) > 1:
                group = {**group, "categories": [{"key": name, "label": name, "products": count, "amount": None, "amount_text": ""}
                                                 for name, count in sorted(counts.items(), key=lambda one: (-one[1], one[0]))]}
        groups.append(group)
    return {**reply, "edges": edges, "groups": groups}


def _band_of(group):
    """The name of a group of links: its band (BOM / lifecycle), else the type of its cards."""
    return group.get("band") or group["type"]


def _by_name(text):
    """A sort key that reads the numbers in a name as numbers: 'page 2' before 'page 10', upper case as lower."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in re.split(r"(\d+)", str(text).lower()) if part]


NEWEST_FIRST = ("shipment", "plan", "ticket", "claim", "visit")


def _cut(reply, limit, band="", offset=0, q=""):
    """The reply with each of its groups (only `band`, when given) put in order - the biggest amount of the link
    first, by name when the links have none; 28-Dec: records with a day (NEWEST_FIRST) stay as they were read, the newest
    first - and cut to the `limit` cards after `offset` that hold q in their name or code. Every group but a searched /
    paged one stays, also without a card."""
    center = reply["node"]["id"]
    by_id = {n["id"]: n for n in reply["neighbours"]}
    needle = q.lower()
    neighbours, edges, groups, seen = [], [], [], set()
    for group in reply["groups"]:
        if band and _band_of(group) != band:
            continue
        cards = []
        for edge in reply["edges"]:
            card = by_id.get(edge["target"] if edge["source"] == center else edge["source"])
            if edge["type"] != group["edge"] or not card:
                continue
            code = card["sub"] if card["type"] == "product" else card["key"]
            if needle in card["label"].lower() or needle in code.lower():
                cards.append((card, edge))
        if group["type"] not in NEWEST_FIRST:
            cards.sort(key=lambda pair: (pair[1].get("amount") is None, -(pair[1].get("amount") or 0),
                                         _by_name(pair[0]["label"]), pair[0]["id"]))
        total = len(cards) if q else max(group["total"], len(cards))
        shown = cards[offset:offset + limit]
        if q and not shown:
            continue
        for card, edge in shown:
            edges.append(edge)
            if card["id"] not in seen:
                seen.add(card["id"])
                neighbours.append(card)
        groups.append({**group, "shown": len(shown), "total": total})
    return {**reply, "neighbours": neighbours, "edges": edges, "groups": groups}


def _add_documents(kind, key, center, neighbours, edges, groups):
    """COVERED_BY edges to the PDF pages of a category, or of a product (its model code, else its category)."""
    if kind not in ("category", "product"):
        return
    links = document_links()
    pages = {page["id"]: page for page in document_pages()}
    found = []
    if kind == "category":
        found = [(doc, {"mentions": mentions}) for doc, mentions in links.get(key, [])]
    else:
        category = center["sub"].split(" · ")[-1] if center["sub"] else ""
        direct = _model_documents(center["label"] + " " + center["sub"])
        found = [(doc, {"model": model}) for doc, model in direct]
        if not found:
            found = [(doc, {"mentions": mentions, "through": category}) for doc, mentions in links.get(category, [])]
    for doc, extra in found:
        if doc in pages:
            neighbours.append(_document_node(pages[doc]))
            edges.append(_edge(center["id"], f"document:{doc}", "COVERED_BY", **extra))
    groups.append({"edge": "COVERED_BY", "type": "document", "shown": len(found), "total": len(found)})


def _document_reply(key, fy):
    """A PDF page: the categories (with their sales) that it names."""
    page = _page(key)
    when = period(fy)
    center = _document_node(page)
    center["ask"] = _ask("document", page["title"], when)
    categories = [(category, mentions) for category, docs in document_links().items()
                  for doc, mentions in docs if doc == key]
    amounts = _small_totals(fy) if categories else {}
    neighbours = [_node("category", name, name, "", amounts.get(("category", name), 0.0)) for name, _ in categories]
    edges = [_edge(f"category:{name}", center["id"], "COVERED_BY", mentions=mentions) for name, mentions in categories]
    notes = [] if categories else ["No product category is named on this page."]
    return {"node": center, "period": when, "neighbours": neighbours, "edges": edges,
            "groups": [{"edge": "COVERED_BY", "type": "category", "shown": len(edges), "total": len(edges)}],
            "notes": notes}


def similar(customer_id, fy="", limit=SIMILAR_LIMIT):
    """_similar_reply()'s reply (below), kept per request (_kept_reply: until a new data load or a restart)."""
    return _kept_reply(("similar", _raw(customer_id), _raw(fy), _raw(limit)),
                       lambda: _similar_reply(customer_id, fy, limit))


def _similar_reply(customer_id, fy="", limit=SIMILAR_LIMIT):
    """{customer, period, products, similar: [...], edges}: the customers who buy the most of the same products as
    this one in the period ("who buys like Aurora?"). shared = products both bought; score = shared / all the
    products either bought (1.0 = exactly the same products)."""
    fy = parse_fy(fy)
    limit = parse_limit(limit, SIMILAR_LIMIT, MAX_SIMILAR)
    key = parse_key("customer", customer_id)
    label, sub = _info("customer", key)
    when = period(fy)
    join, where, params = _period_sql(fy)
    mine = [row[0] for row in _rows(f"SELECT DISTINCT f.product_id FROM fact_invoice_lines f{join} "
                                    f"WHERE f.customer_id = %s AND f.product_id <> -1{where}", [key, *params])]
    center = _node("customer", key, label, sub)
    reply = {"customer": center, "period": when, "products": len(mine), "similar": [], "edges": []}
    if not mine:
        return reply
    marks = ", ".join(["%s"] * len(mine))
    candidates = _rows(
        f"SELECT f.customer_id, cu.customer_name, {STATE}, COUNT(DISTINCT f.product_id) AS shared, "
        f"SUM(f.net_taxable_value) AS amount FROM fact_invoice_lines f "
        f"JOIN dim_customers cu ON cu.customer_id = f.customer_id{join} "
        f"WHERE f.product_id IN ({marks}) AND f.customer_id <> %s AND f.customer_id <> -1{where} "
        f"GROUP BY f.customer_id, cu.customer_name, {STATE} ORDER BY shared DESC, amount DESC LIMIT %s",
        [*mine, key, *params, CANDIDATES])
    if not candidates:
        return reply
    ids = [row[0] for row in candidates]
    marks = ", ".join(["%s"] * len(ids))
    theirs = {row[0]: (int(row[1] or 0), _num(row[2])) for row in _rows(
        f"SELECT f.customer_id, COUNT(DISTINCT CASE WHEN f.product_id <> -1 THEN f.product_id END), "
        f"SUM(f.net_taxable_value) FROM fact_invoice_lines f{join} WHERE f.customer_id IN ({marks}){where} "
        f"GROUP BY f.customer_id", [*ids, *params])}
    found = []
    for other, name, place, shared, amount in candidates:
        products, total = theirs.get(other, (int(shared), 0.0))
        score = score_of(int(shared), len(mine), products)
        found.append((-int(shared), -score, name, other, place, int(shared), products, amount, total, score))
    found.sort()
    for *_, name, other, place, shared, products, amount, total, score in found[:limit]:
        friend = _node("customer", other, name, place, total)
        friend.update(shared_products=shared, products=products, score=round(score, 3),
                      score_text=f"{round(100 * score)}%",
                      shared_amount=round(_num(amount), 2), shared_amount_text=indian(amount))
        reply["similar"].append(friend)
        reply["edges"].append(_edge(center["id"], friend["id"], "BUYS_LIKE", shared_products=shared,
                                    score=friend["score"], score_text=friend["score_text"]))
    return reply


def score_of(shared, mine, theirs):
    """The overlap of two customers' products: shared / (all the products either bought)."""
    return shared / max(1, mine + theirs - shared)


# ------------------------------------------------------------------ the Browse start page (lists to pick from)
# 09-Dec: for people who do not remember a name - every customer, product, category ... of the period as a list,
# the biggest by net sales first. Fixed SQL, one grouped query a call; what a user types is only ever a parameter.
BROWSE_TYPES = ("customer", "product", "category", "sales_person", "state", "sale_type")
BROWSE_NAMES = {"customer": "Customers", "product": "Products", "category": "Categories",
                "sales_person": "Sales people", "state": "States / countries", "sale_type": "Sale types"}
BROWSE_LIMIT = 24        # items on one page of a list
BROWSE_MAX_LIMIT = 48
BROWSE_MAX_OFFSET = 10_000
CUSTOMERS = "COUNT(DISTINCT CASE WHEN f.customer_id <> -1 THEN f.customer_id END)"
# a type's list: (its key, its label, the grouped columns of its second line, a count for that line (an
# aggregate) and the word it counts, the name filter - its %s are all the same LIKE value)
BROWSE = {
    "customer": ("f.customer_id", "cu.customer_name", [STATE], "", "", "cu.customer_name LIKE %s"),
    "product": ("f.product_id", "p.product_description", ["p.product_code", CATEGORY], "", "",
                "(p.product_description LIKE %s OR p.product_code LIKE %s)"),
    "category": (CATEGORY, CATEGORY, [], "COUNT(DISTINCT f.product_id)", "product", f"{CATEGORY} LIKE %s"),
    "sales_person": ("f.sales_person_id", "sp.sales_person_name", [], CUSTOMERS, "customer",
                     "sp.sales_person_name LIKE %s"),
    "state": (STATE, STATE, [], CUSTOMERS, "customer", f"{STATE} LIKE %s"),
    "sale_type": ("f.sale_type", "f.sale_type", [], CUSTOMERS, "customer", "f.sale_type LIKE %s"),
}
# the lists that may be opened within a node (the sales are then those of the pair)
BROWSE_PARENTS = {
    "product": ("category", "customer"),                              # a category's items; what a customer bought
    "customer": ("sales_person", "state", "sale_type", "product"),    # ... and who bought a product
}


def short_inr(value):
    """An amount in short Indian words, as the charts write it (home._short_money): 'INR 12.3 Cr', 'INR 32.8 L',
    'INR 12.5 K', 'INR 950'; at most 1 decimal, none from 100 up, a '.0' is dropped."""
    amount = decimal.Decimal(str(round(_num(value), 2)))
    size, unit = next((s, u) for s, u in ((10 ** 7, " Cr"), (10 ** 5, " L"), (10 ** 3, " K"), (1, ""))
                      if abs(amount) >= s or s == 1)
    scaled = amount / size
    places = decimal.Decimal("1") if abs(scaled) >= 100 else decimal.Decimal("0.1")
    text = f"{scaled.quantize(places, rounding=decimal.ROUND_HALF_UP):,f}"
    return f"INR {text[:-2] if text.endswith('.0') else text}{unit}"


def _count_text(count, word):
    """'12 products', '1 customer'."""
    return f"{indian(count, 0)} {word}{'' if count == 1 else 's'}"


def parse_offset(value, most=BROWSE_MAX_OFFSET):
    if value in (None, ""):
        return 0
    try:
        start = int(str(value).strip())
    except ValueError:
        raise BadRequest("offset must be a whole number.") from None
    if not 0 <= start <= most:
        raise BadRequest(f"offset must be between 0 and {most}: type a name to narrow the list.")
    return start


def parse_parent(kind, value):
    """'' -> None; 'category:Trochoid pumps' -> ('category', 'Trochoid pumps') when that list may be opened within
    such a node (BROWSE_PARENTS), else BadRequest. The node itself is looked up later (NotFound)."""
    text = str(value or "").strip()
    if not text:
        return None
    head, colon, rest = text.partition(":")
    if not colon:
        raise BadRequest("parent is a node id such as category:Trochoid pumps.")
    parent = parse_type(head)
    if parent not in BROWSE_PARENTS.get(kind, ()):
        allowed = BROWSE_PARENTS.get(kind, ())
        within = f" - only within a {' / '.join(TYPE_NAMES[p].lower() for p in allowed)}" if allowed else ""
        raise BadRequest(f"{BROWSE_NAMES[kind]} cannot be listed within a {TYPE_NAMES[parent].lower()}{within}.")
    return parent, parse_key(parent, rest)


def browse_types(fy=""):
    """{period, types: [{type, name, count, sales, sales_text}]}: the lists of the Browse start page, in the order
    customer, product, category, sales_person, state, sale_type. count = the nodes of that type with at least one
    sales line in the period (the same ones browse() lists); sales = their net sales. The Unknown (-1) customer,
    product and sales person are left out (their lines are not in that type's count or sales). One pass over the
    lines, kept (_cached)."""
    fy = parse_fy(fy)
    when = period(fy)

    def make():
        join, where, params = _period_sql(fy)
        columns = []
        for kind in BROWSE_TYPES:
            group_key, _, _, keep = GROUP[kind]
            columns += [f"COUNT(DISTINCT CASE WHEN {keep} THEN {group_key} END)",
                        f"SUM(CASE WHEN {keep} THEN f.net_taxable_value ELSE 0 END)"]
        # the WHERE keeps every line of the period: "1 = 1" so the period's own " AND ..." follows
        row = _rows(f"SELECT {', '.join(columns)} FROM {_facts(*columns)}{join} WHERE 1 = 1{where}", params)[0]
        types = []
        for i, kind in enumerate(BROWSE_TYPES):
            count, amount = int(row[2 * i] or 0), round(_num(row[2 * i + 1]), 2)
            types.append({"type": kind, "name": BROWSE_NAMES[kind], "count": count, "sales": amount,
                          "sales_text": short_inr(amount)})
        return types
    return {"period": when, "types": _cached(("browse types", fy), make)}


JOINS = (("cu", "JOIN dim_customers cu ON cu.customer_id = f.customer_id"),
         ("p", "JOIN dim_products p ON p.product_id = f.product_id"),
         ("sp", "JOIN dim_sales_people sp ON sp.sales_person_id = f.sales_person_id"))


def _facts(*pieces):
    """The lines and only the dimension tables the SQL pieces use (FACTS without the joins not needed: every id of
    a line is in its table, so the same lines are kept - a list reads ~30% faster). 24-Dec: also the totals, links
    and categories of a card and the small totals (the ids are NOT NULL foreign keys of fact_invoice_lines)."""
    used = " ".join(pieces)
    return " ".join(["fact_invoice_lines f", *(join for alias, join in JOINS if re.search(rf"\b{alias}\.", used))])


def _browse_rows(kind, conditions, args, fy, page=None):
    """([row], total) of one list: [k, label, sub columns ..., count, amount, invoices]. page = (limit, offset):
    that page with the total from COUNT(*) OVER () (a COUNT query only for a page past the end); None: every row."""
    group_key, label, subs, count, _, _ = BROWSE[kind]
    join, where, params = _period_sql(fy)
    grouped = list(dict.fromkeys([group_key, label, *subs]))
    more = [f"{sub} AS sub{i}" for i, sub in enumerate(subs)] + ([f"{count} AS n"] if count else [])
    filters = " AND ".join(conditions)
    body = f"FROM {_facts(label, *subs, filters)}{join} WHERE {filters}{where}"
    sql = (f"SELECT {group_key} AS k, {label} AS label, {''.join(m + ', ' for m in more)}"
           f"SUM(f.net_taxable_value) AS amount, {INVOICES} AS invoices, COUNT(*) OVER () AS total "
           f"{body} GROUP BY {', '.join(grouped)} ORDER BY amount DESC, label, k")
    if page is None:
        rows = _rows(sql, [*args, *params], NAMES_MAX)
        return [row[:-1] for row in rows], len(rows)
    limit, offset = page
    rows = _rows(sql + " LIMIT %s OFFSET %s", [*args, *params, limit, offset], limit)
    if rows:
        return [row[:-1] for row in rows], int(rows[0][-1] or 0)
    if not offset:
        return [], 0
    return [], int(_rows(f"SELECT COUNT(DISTINCT {group_key}) {body}", [*args, *params])[0][0] or 0)


def browse(kind, fy="", q="", parent="", offset=None, limit=None, steps=()):
    """_browse_reply()'s reply (below), kept per request (_kept_reply: until a new data load or a restart)."""
    return _kept_reply(("browse page", _raw(kind), _raw(fy), _raw(q), _raw(parent), _raw(offset), _raw(limit), _raw(list(steps or ()))),
                       lambda: _browse_reply(kind, fy, q, parent, offset, limit, steps))


def _browse_reply(kind, fy="", q="", parent="", offset=None, limit=None, steps=()):
    """{type, name, total, offset, limit, parent, period, items: [{id, type, label, sub, sales, sales_text,
    invoices}]}: one page of a type's list, the biggest by net sales in the period first (then the name, then the
    id, so the pages never repeat or skip an item). Only items with at least one sales line in the period are
    listed - one that sold nothing then is left out (total counts the listed ones, the count of browse_types).
    The Unknown (-1) rows are never items.
    q: only names holding it (any case; a product's code too) - a LIKE parameter, never SQL; '' = no filter.
    parent: a node id the list is opened within (BROWSE_PARENTS: a category's products, a customer's products, a
    sales person's / state's / sale type's customers, a product's customers); the sales and invoices are then
    those of the pair (what that customer bought of that product). An unknown parent is NotFound, a pair not
    allowed BadRequest. limit 1..48 (24), offset 0..10,000.
    steps (10-Dec): the list opened within a whole path ("See all" under Customer A › Rekha: only the products
    Rekha sold to A) - every step a filter (parse_path), the sales those of the combination; any type the path
    still offers (path_left) may be listed, one it already has or fixes is BadRequest; reply path = its steps.
    parent and steps together: BadRequest.
    A whole list (no q, no parent) is read once - one grouped query - and kept (_cached), so its pages are
    instant; a filtered list is one grouped query a page (LIMIT / OFFSET, COUNT(*) OVER () for the total)."""
    kind = parse_type(kind, BROWSE_TYPES)
    fy = parse_fy(fy)
    text = " ".join(str(q or "").split())[:MAX_SEARCH_CHARS]
    offset = parse_offset(offset)
    limit = parse_limit(limit, BROWSE_LIMIT, BROWSE_MAX_LIMIT)
    within = parse_parent(kind, parent)
    path = parse_path(steps) if any(str(step or "").strip() for step in (steps or ())) else []
    if within and path:
        raise BadRequest("Give a parent or a path (step=...), not both.")
    if path and kind not in path_left([k for k, _ in path])[0]:
        raise BadRequest(f"{BROWSE_NAMES[kind]} cannot be listed within this path: the path already has or fixes "
                         "that type.")
    when = period(fy)
    parent_node = None
    path_nodes = []
    conditions, args = [GROUP[kind][3]], []
    if path:
        path_nodes = [{"id": n["id"], "type": n["type"], "label": n["label"]} for n in _path_nodes(path)]
        parent_node = path_nodes[-1]
        for (step_kind, step_key), step in zip(path, path_nodes):
            conditions.append(NODE_FILTER[step_kind])
            args.append(step["label"] if step_kind == "sale_type" else step_key)  # 'export' -> 'Export'
    if within:
        parent_kind, parent_key = within
        parent_label, _ = _info(parent_kind, parent_key)
        if parent_kind == "sale_type":
            parent_key = parent_label  # 'export' -> 'Export'
        parent_node = {"id": f"{parent_kind}:{parent_key}", "type": parent_kind, "label": str(parent_label)}
        conditions.append(NODE_FILTER[parent_kind])
        args.append(parent_key)
    _, _, _, count, count_word, find = BROWSE[kind]
    if text:
        conditions.append(find)
        args += [f"%{escape_like(text)}%"] * find.count("%s")
    if within or path or text:
        rows, total = _browse_rows(kind, conditions, args, fy, (limit, offset))
    else:
        every = _cached(("browse", kind, fy), lambda: _browse_rows(kind, conditions, args, fy)[0])
        rows, total = every[offset:offset + limit], len(every)
    items = []
    for row in rows:
        k, name, extra, amount, invoices = row[0], row[1], row[2:-2], row[-2], row[-1]
        if count:
            sub = _count_text(int(extra[-1] or 0), count_word)
        else:
            sub = " · ".join(str(part) for part in extra if part)
        items.append({"id": f"{kind}:{k}", "type": kind, "label": str(name or ""), "sub": sub,
                      "sales": round(_num(amount), 2), "sales_text": short_inr(amount), "invoices": int(invoices or 0)})
    return {"type": kind, "name": BROWSE_NAMES[kind], "total": total, "offset": offset, "limit": limit,
            "parent": parent_node, "path": path_nodes, "period": when, "items": items}


# ------------------------------------------------------------------ the path as a filter (10-Dec: lineage drill-down)
# 10-Dec (Vishnu: "opening a card forgets the path - Customer A -> Rekha shows ALL of Rekha's customers, then
# customers -> products -> customers ... an endless loop"): every step opened is a filter. The next level shows only
# the lines that match ALL the steps (Customer A -> Rekha: only what Rekha sold to A); a type already in the path is
# never offered again, nor a type the path fixes (FIXED_BY); the path ends at a product reached by a drill, or when
# no type is left. Fixed SQL, every key a driver parameter.
PATH_TYPES = ("customer", "product", "category", "sales_person", "state", "sale_type")
SALES_PATH_MAX = len(PATH_TYPES)  # a sales-only path (browse): each type at most once
MAX_PATH = 12                     # 17-Dec: drill's path with BOM steps (each sales run still has each type once)
DRILL_TYPES = PATH_TYPES + BOM_TYPES + LIFE_TYPES
# a type that has one value for every line of a node: offering it after that node filters nothing
FIXED_BY = {"customer": ("state",),     # a customer has one bill-to state (or country)
            "product": ("category",)}   # a product is in one category
# the link from the top card to a band of each type (the old edge names, so the panel and the tooltips read the same)
PATH_EDGES = {"customer": "BOUGHT", "product": "BOUGHT", "category": "IN_CATEGORY", "sales_person": "HANDLED_BY",
              "state": "IN_STATE", "sale_type": "BUYS_AS"}
END_TEXT = "End of this path"
EMPTY_TEXT = "No sales for this combination"


def parse_path(values, allowed=PATH_TYPES):
    """['customer:16', 'sales_person:5'] -> [('customer', 16), ('sales_person', 5)]: 1..SALES_PATH_MAX steps, each
    type once and never after a step that fixes it (FIXED_BY), the keys checked by parse_key (a -1 key is
    NotFound, as in node()). Anything else: BadRequest. A single document step is allowed when 'document' is in
    allowed (the path endpoint then shows the page as node() does). The sales-only path of browse(); drill() reads
    its longer paths with BOM steps through parse_drill()."""
    steps = _steps(values, SALES_PATH_MAX)
    path, seen = [], set()
    for text in steps:
        kind, rest = _step_type(text, allowed, len(steps))
        _sales_rule(kind, seen)
        path.append((kind, parse_key(kind, rest)))
    return path


def _steps(values, most):
    """The non-empty step texts (1..most of them), else BadRequest."""
    if isinstance(values, str):
        values = [values]
    steps = [str(value or "").strip() for value in (values or []) if str(value or "").strip()]
    if not steps:
        raise BadRequest("Give the path: one step or more, such as step=customer:16.")
    if len(steps) > most:
        raise BadRequest(f"A path has at most {most} steps.")
    return steps


def _step_type(text, allowed, count):
    """(type, the rest of the text) of one step 'type:key'."""
    head, colon, rest = text.partition(":")
    if not colon:
        raise BadRequest("A step is a node id such as customer:16 or category:Trochoid pumps.")
    kind = parse_type(head, allowed)
    if kind == "document" and count > 1:
        raise BadRequest("A document page is never a step of a longer path.")
    return kind, rest


def _sales_rule(kind, seen):
    """The old rules of a run of sales steps: each type once, never a type after the step that fixes it."""
    if kind in seen:
        raise BadRequest(f"The path has the {TYPE_NAMES[kind].lower()} type twice: each type is picked once.")
    for earlier in seen:
        if kind in FIXED_BY.get(earlier, ()):
            raise BadRequest(f"A {TYPE_NAMES[earlier].lower()} fixes its {TYPE_NAMES[kind].lower()}: it cannot "
                             "follow it in the path.")
    seen.add(kind)


def path_left(kinds):
    """(the types the next level offers, {a type left out because the path fixes it: the type that fixes it}),
    in PATH_TYPES order."""
    fixed = {other: kind for kind in kinds for other in FIXED_BY.get(kind, ())}
    left = [kind for kind in PATH_TYPES if kind not in kinds and kind not in fixed]
    return left, {kind: by for kind, by in fixed.items() if kind not in kinds}


def _step_info(kind, key):
    """(label, sub) of one step, kept (_cached) (a path asks for its first steps again on every step)."""
    return _cached(("info", kind, str(key)), lambda: _info(kind, key))


def _path_nodes(path):
    """The steps as nodes (label and sub from their own rows; a sale type's key as the data writes it)."""
    nodes = []
    for kind, key in path:
        label, sub = _step_info(kind, key)
        if kind == "sale_type":
            key = label  # 'export' -> 'Export'
        nodes.append(_node(kind, key, label, sub))
    return nodes


def _path_filter(path):
    """(' AND '.join of every step's condition, [its keys]): the lines of the combination."""
    return " AND ".join(NODE_FILTER[kind] for kind, _ in path), [key for _, key in path]


def _path_ask(nodes, left, end, when):
    """A question for the Ask page about this exact combination (it names every step and the period, as _ask
    does for one node). A one-step path asks what node() asks."""
    if len(nodes) == 1:
        return _ask(nodes[0]["type"], nodes[0]["label"], when)
    period_words = f" in {when['label']}" if when.get("fy") else " up to today"
    names = ", ".join(f"{TYPE_ONE[n['type']] if n['type'] in TYPE_ONE else 'sale type'} {n['label']}" for n in nodes)
    if end or not left:
        return f"Net sales, quantity and invoices for {names}{period_words}"
    return f"Net sales by {TYPE_ONE.get(left[0], 'sale type')} for {names}{period_words}"


def drill(steps, fy="", limit=DEFAULT_LIMIT, most=MAX_LIMIT):
    """_drill_reply()'s reply (below), kept per request (_kept_reply: until a new data load or a restart)."""
    return _kept_reply(("drill", _raw(steps), _raw(fy), _raw(limit), most),
                       lambda: _drill_reply(steps, fy, limit, most))


def _drill_reply(steps, fy="", limit=DEFAULT_LIMIT, most=MAX_LIMIT):
    """{node, path, period, neighbours, edges, groups, notes, state, left, fixed}: the last step of the path as
    the top card with the numbers of the WHOLE combination (net sales, quantity, invoices, lines, the dates of its
    lines; last_invoice = the last INVOICE line's date, not a credit note's), and under it one band per type still
    left (path_left), each its top `limit` by net sales within the combination, the link carrying that net sales /
    quantity / invoices. groups[].total = how many of
    that type the combination has ("+N more"). state: 'open' (bands follow), 'end' (a product reached after a
    first step, or no type left: no bands - "End of this path") or 'empty' (no sales line for the combination in
    the period: "No sales for this combination"). The Unknown (-1) customer / product / sales person is never a
    card; its amount stays in the total with the usual note. A category or a product at the top of an open path
    keeps its PDF pages (COVERED_BY). A one-step path is the node on its own ("Open on its own"); a single document
    step is node()'s page reply. Kept (_cached) per (path, FY, limit).
    17-Dec: the manufacturing drill (parse_drill, _bom_part): item / supplier steps and the simulated BOM bands
    (MADE_OF, USED_IN, SUPPLIED_BY, SUPPLIES, SHARES_PARTS) - see "the manufacturing drill" below. The reply also has
    bom_moves (the direction of each BOM move) and bom_left (the BOM bands with cards at the top card).
    17-Dec: the customer lifecycle (graph_lifecycle.py, "the customer lifecycle" below): rfq / plan / shipment /
    serial / ticket / claim steps and their simulated bands; lifecycle_left (the lifecycle bands with cards at the
    top card), lifecycle_facts on a customer / product / sales person top card, stage on every node.
    most: the highest limit (22-Dec: only _connections asks for more than MAX_LIMIT)."""
    parsed = parse_drill(steps)
    fy = parse_fy(fy)
    limit = parse_limit(limit, most=most)
    path = parsed["path"]
    if path[0][0] == "document":
        reply = node("document", path[0][1], fy, limit)
        reply.update(path=[dict(reply["node"])], state="open", left=[], fixed=[], bom_moves=[], bom_left=[],
                     lifecycle_left=[])
        return reply
    nodes = _drill_nodes(path)  # NotFound for an unknown step, before anything is counted
    path = [(kind, n["key"] if kind == "sale_type" or kind in LIFE_TYPES else key)
            for (kind, key), n in zip(path, nodes)]
    when = period(fy)
    top_kind, top_key = path[-1]
    context = parsed["contexts"][-1]
    start = parsed["run_start"]
    offered = bom_offered(top_kind, context)
    if top_kind in BOM_TYPES:
        reply = _bom_top(path, nodes, context, offered, when, limit)
    elif top_kind in LIFE_TYPES:
        reply = graph_lifecycle.top_reply(path, nodes, start, when, limit)
    else:
        # the sales steps of the current run (a lifecycle step between them filters nothing of the sales lines)
        at = [i for i in range(start, len(path)) if path[i][0] in PATH_TYPES]
        run, run_nodes = [path[i] for i in at], [nodes[i] for i in at]
        reply = copy.deepcopy(_cached(("path", tuple((kind, str(key)) for kind, key in run), fy, limit),
                                      lambda: _drill(run, run_nodes, fy, limit, when)))
        reply["path"] = nodes
        reply["node"]["within"] = " › ".join(n["label"] for n in nodes[:-1])
        if context == CONTEXT_LIFE:  # reached from a lifecycle card: its numbers, no more sales bands
            _sales_end(reply, when)
        if top_kind == "product":
            if context == graph_bom.DOWN:  # reached going down the BOM: no sales bands, only further down
                reply.update(neighbours=[], edges=[], groups=[], left=[],
                             state="end" if reply["node"]["lines"] else "empty")
            _bom_part(reply, top_key, offered, when, limit)
        _life_part(reply, path, start, when, limit)
    reply["bom_moves"] = parsed["moves"]
    reply.setdefault("bom_left", [])
    reply.setdefault("lifecycle_left", [])
    reply["node"]["path_state"] = reply["state"]
    return reply


# ------------------------------------------------------------------ the manufacturing drill (17-Dec)
# Vishnu: "if I click a product it shows nothing ... bring raw materials, drill down, drill up, drill across - but
# only the information related to what I select". The path keeps its direction (only related information):
# - a product as the FIRST step: its sales bands as before + MADE_OF, SUPPLIED_BY, USED_IN, SHARES_PARTS;
# - a product reached by sales steps (Customer A -> product X): the sales numbers of that combination (no more sales
#   bands) + MADE_OF and SUPPLIED_BY only - X's own makeup;
# - after going DOWN: only further down (MADE_OF) and SUPPLIED_BY; never back up;
# - an item as the first step: MADE_OF, USED_IN, SUPPLIED_BY;
# - after going UP: only further up (USED_IN); a finished product reached going up shows its own sales bands (that
#   product only), and the sales steps after it filter by it as a normal sales drill (a new run of sales steps);
# - ACROSS (SHARES_PARTS) only from a product that is the first step; the other product shows its own sales bands +
#   MADE_OF / SUPPLIED_BY;
# - a supplier as the first step: SUPPLIES, then the item goes UP only; a supplier reached from an item ends the path;
# - an item or supplier has no sales: a sales step right after one is 400; every step must be a real link of the
#   step before it (400), an unknown item / supplier code is 404. The sales types keep their old rules (each once,
#   FIXED_BY) within each run of sales steps.
CONTEXT_START, CONTEXT_SALES = "start", "sales"
CONTEXT_LIFE = "lifecycle"   # 17-Dec: a card reached from a lifecycle card (graph_lifecycle.py)
BOM_BANDS_TEXT = ("The sales end here: these are the numbers of this exact combination in {period}. The bands below "
                  "are the bill of materials of this product.")


def bom_offered(kind, context):
    """The BOM bands offered at a card of this type, by how the path reached it (CONTEXT_START = the first step,
    CONTEXT_SALES = a sales step, else the BOM move), in graph_bom.EDGES order."""
    if kind == "supplier":
        bands = {"SUPPLIES"} if context == CONTEXT_START else set()
    elif kind == "item":
        bands = {CONTEXT_START: {"MADE_OF", "USED_IN", "SUPPLIED_BY"}, graph_bom.DOWN: {"MADE_OF", "SUPPLIED_BY"},
                 graph_bom.UP: {"USED_IN"}, graph_bom.SUPPLIES: {"USED_IN"}}.get(context, set())
    elif kind == "product":
        bands = {CONTEXT_START: {"MADE_OF", "USED_IN", "SUPPLIED_BY", "SHARES_PARTS"},
                 CONTEXT_SALES: {"MADE_OF", "SUPPLIED_BY"}, CONTEXT_LIFE: {"MADE_OF", "SUPPLIED_BY"},
                 graph_bom.ACROSS: {"MADE_OF", "SUPPLIED_BY"},
                 graph_bom.DOWN: {"MADE_OF", "SUPPLIED_BY"}, graph_bom.UP: {"USED_IN"},
                 graph_bom.SUPPLIES: {"USED_IN"}}.get(context, set())
    else:
        bands = set()
    return [edge for edge in graph_bom.EDGES if edge in bands]


def _bom_key(kind, value):
    """An item code / supplier id as the data writes it ('sa-tph-123l' -> 'SA-TPH-123L'), else BadRequest."""
    key = str(value or "").strip()
    if key.lower().startswith(f"{kind}:"):
        key = key[len(kind) + 1:].strip()
    if not key:
        raise BadRequest("Give the node's id.")
    code = graph_bom.clean_code(key)
    if code is None:
        raise BadRequest(f"A{'n' if kind == 'item' else ''} {kind} code is letters, digits and - . _ / "
                         f"(e.g. {'item:SA-TPH-123L' if kind == 'item' else 'supplier:SUP01'}).")
    return code


def _life_key(kind, value):
    """A lifecycle number as the data writes it ('sn-tp-0001-001' -> 'SN-TP-0001-001'), else BadRequest."""
    if not str(value or "").strip():
        raise BadRequest("Give the node's id.")
    key = graph_lifecycle.clean_key(kind, value)
    if key is None:
        raise BadRequest(f"A{'n' if TYPE_NAMES[kind][0] in 'AEIOU' else ''} {TYPE_NAMES[kind].lower()} number is "
                         "letters, digits and - . _ / (e.g. serial:SN-TP-0001-001).")
    return key


def _step_name(kind, key):
    return f"{TYPE_NAMES[kind].lower()} {key}"


def _refusal(move, kind, context):
    """The 400 text for a BOM move the card does not offer (only related information)."""
    if move == graph_bom.ACROSS:
        return "Shares parts (across) is offered only from a product that is the first step of the path."
    if context in (graph_bom.UP, graph_bom.SUPPLIES):
        return ("After going up (Used in), the path only goes further up: it does not turn back down or to the "
                "suppliers (only related information).")
    if move == graph_bom.UP and context == CONTEXT_SALES:
        return ("A product reached through its sales shows only its own makeup (Made of, Supplied by), not where it "
                "is used.")
    if move == graph_bom.UP:
        return ("After going down (Made of), the path only goes further down and to the suppliers: it does not turn "
                "back up (only related information).")
    if move == graph_bom.SUPPLIES or kind == "supplier":
        return "A supplier's items are offered only when the supplier is the first step of the path."
    return "That step is not offered here (only related information)."


def parse_drill(values):
    """drill()'s path: {path: [(type, key)], contexts: [how each step was reached], moves: [BOM moves], run_start:
    where the last run of sales steps starts}. 1..MAX_PATH steps 'type:key' of DRILL_TYPES (a document only as the
    single step); an item step that is a finished product becomes its product card. BadRequest / NotFound as the
    rules above say; a path with no BOM step reads no BOM."""
    steps = _steps(values, MAX_PATH)
    path = []
    for text in steps:
        kind, rest = _step_type(text, DRILL_TYPES + ("document",), len(steps))
        if kind in BOM_TYPES:
            path.append((kind, _bom_key(kind, rest)))
        elif kind in LIFE_TYPES:
            path.append((kind, _life_key(kind, rest)))
        else:
            path.append((kind, parse_key(kind, rest)))
    needs_bom = (any(kind in BOM_TYPES for kind, _ in path)
                 or any(a[0] == b[0] == "product" for a, b in zip(path, path[1:])))
    bom_ready = needs_bom and graph_bom.ready()
    for i, (kind, key) in enumerate(path):
        if kind in BOM_TYPES:
            if not bom_ready:
                raise NotFound(f"{graph_bom.NOT_READY_NOTE.split(', so')[0]}, so {_step_name(kind, key)} cannot be "
                               "shown.")
            if not graph_bom.known(kind, key):
                raise NotFound(f"No {_step_name(kind, key)} in the bill of materials.")
            if kind == "item":
                path[i] = graph_bom.card(key)  # a finished product is always its product card
        elif kind in LIFE_TYPES:
            graph_lifecycle.check_known(kind, key)  # NotFound: not generated, or no such number
    contexts, moves, run_start = [CONTEXT_START], [], 0
    seen = {path[0][0]} if path[0][0] in PATH_TYPES else set()
    for i in range(1, len(path)):
        (pk, pkey), (ck, ckey) = path[i - 1], path[i]
        before = contexts[i - 1]
        if pk in LIFE_TYPES or ck in LIFE_TYPES:  # 17-Dec: a lifecycle step (graph_lifecycle.link: a real link)
            if pk in BOM_TYPES:
                raise BadRequest(f"{TYPE_NAMES[pk]} {pkey} has no customer lifecycle: a "
                                 f"{TYPE_NAMES[ck].lower()} cannot follow it.")
            if ck in PATH_TYPES:
                _sales_rule(ck, set(seen))  # the old rules first (their own words)
            graph_lifecycle.link(path[:i], run_start, ck, ckey)
            if ck in PATH_TYPES:
                _sales_rule(ck, seen)
                contexts.append(CONTEXT_LIFE)
            elif ck in BOM_TYPES:
                contexts.append(graph_bom.DOWN)  # a planned build's / a claim's item: its makeup, further down
            else:
                contexts.append(CONTEXT_LIFE)
            continue
        if not (pk in BOM_TYPES or ck in BOM_TYPES or (pk == ck == "product" and bom_ready)):
            if pk == "product" and before == graph_bom.DOWN:
                raise BadRequest("After going down the bill of materials the path shows only components and "
                                 "suppliers, not sales.")
            _sales_rule(ck, seen)  # a sales step: the old rules within this run of sales steps
            contexts.append(CONTEXT_SALES)
            continue
        if pk in PATH_TYPES and pk != "product":
            raise BadRequest(f"A {TYPE_NAMES[pk].lower()} has no bill of materials: {_step_name(ck, ckey)} is not "
                             "linked to it. Open a product, an item or a supplier first.")
        if ck in PATH_TYPES and ck != "product":
            raise BadRequest(f"{TYPE_NAMES[pk]} {pkey} has no sales: a {TYPE_NAMES[ck].lower()} cannot follow it. "
                             "Sales steps follow a product.")
        if pk == "supplier" and before != CONTEXT_START:
            raise BadRequest("A supplier reached from an item ends the path.")
        prev_ref = (pk if pk == "supplier" else "item", graph_bom.code_of(pk, pkey))
        cur_ref = (ck if ck == "supplier" else "item", graph_bom.code_of(ck, ckey))
        move = graph_bom.relation(prev_ref, cur_ref) if prev_ref[1] and cur_ref[1] else None
        if move is None:
            raise BadRequest(f"{TYPE_NAMES[ck]} {cur_ref[1] or ckey} is not linked to {_step_name(pk, prev_ref[1] or pkey)}"
                             ": each step must be a component, a parent, a supplier or a product sharing parts with "
                             "the step before it.")
        if graph_bom.MOVE_BAND[move] not in bom_offered(pk, before):
            raise BadRequest(_refusal(move, pk, before))
        moves.append(move)
        contexts.append(move)
        if ck == "product":  # a product reached in the BOM starts a new run of sales steps
            run_start, seen = i, {"product"}
    return {"path": path, "contexts": contexts, "moves": moves, "run_start": run_start}


def _item_node(code):
    node = _node("item", code, *graph_bom.item_label(code))
    node.update(simulated=True, **graph_bom.kind_fields(graph_bom.item_type(code)))
    return node


def _supplier_node(sid):
    node = _node("supplier", sid, *graph_bom.supplier_label(sid))
    node.update(simulated=True, **graph_bom.kind_fields(graph_bom.supplier_type(sid)))
    return node


def _bom_card(code):
    """The card of a BOM item in a band: a finished product's product card, else its item card. Every card carries
    item_type (sim_items.item_type; 'Supplier' / 'Subcontractor' for a supplier) - the 3D view's layers."""
    kind, key = graph_bom.card(code)
    if kind == "product":
        label, _ = graph_bom.item_label(code)
        node = _node("product", key, label, f"{code} · Finished product")
        node["item_type"] = graph_bom.item_type(code) or graph_bom.FINISHED
        return node
    return _item_node(code)


def _drill_nodes(path):
    """The steps as nodes: the sales steps from their own rows (_path_nodes), the items and suppliers from the BOM."""
    nodes = []
    for kind, key in path:
        if kind == "item":
            nodes.append(_item_node(key))
        elif kind == "supplier":
            nodes.append(_supplier_node(key))
        elif kind in LIFE_TYPES:
            nodes.append(graph_lifecycle.step_node(kind, key))
        else:
            nodes += _path_nodes([(kind, key)])
    return nodes


def _bom_bands(top_id, code, offered, limit):
    """(neighbours, edges, groups) of the offered BOM bands of the item `code` (a band with no card is left out).
    Each group carries band = its edge and type = its cards' type ('item' when a band mixes items and products);
    23-Dec: kinds = {kind: how many} of all its cards and title = its heading (graph_bom.heading)."""
    neighbours, edges, groups, seen = [], [], [], set()
    mine = graph_bom.machined_count(code) if "SHARES_PARTS" in offered else 0
    for edge in offered:
        rows = graph_bom.band_rows(edge, code)
        if not rows:
            continue
        if edge == "SUPPLIED_BY":
            kinds = {"supplier"}
        else:
            kinds = {graph_bom.card(other)[0] for other, _ in rows}
        for other, value in rows[:limit]:
            card = _supplier_node(other) if edge == "SUPPLIED_BY" else _bom_card(other)
            if card["id"] not in seen:
                seen.add(card["id"])
                neighbours.append(card)
            extra = {"simulated": True}
            if edge in ("MADE_OF", "USED_IN") and value is not None:
                qty = round(float(value), 4)
                extra.update(qty_per=qty, qty_text=f"{qty:g} per")
            if edge == "SHARES_PARTS":
                # machined components in common (graph_bom.shared): "4 of 4 machined parts"
                extra.update(shared=int(value), shared_of=mine,
                             shared_text=f"{int(value)} of {mine} machined part{'' if mine == 1 else 's'}")
            edges.append(_edge(top_id, card["id"], edge, **extra))
        counts = graph_bom.kinds_of(edge, [other for other, _ in rows])
        groups.append({"edge": edge, "band": edge, "type": kinds.pop() if len(kinds) == 1 else "item",
                       "title": graph_bom.heading(edge, code, counts), "kinds": counts, "shown": min(len(rows), limit), "total": len(rows), "simulated": True})
    return neighbours, edges, groups


def _bom_part(reply, product_id, offered, when, limit):
    """Adds a product top card's BOM bands to its sales reply (state 'open' when they have cards); the BOM not
    generated: no BOM bands and a note, never an error."""
    if not offered:
        return
    if not graph_bom.ready():
        reply["notes"].append(graph_bom.NOT_READY_NOTE)
        return
    code = graph_bom.code_of("product", product_id)
    if not code:
        return
    top = reply["node"]
    top["item_type"] = graph_bom.item_type(code) or graph_bom.FINISHED
    if graph_bom.has_bom(code):
        top["bom_facts"] = graph_bom.facts("item", code)
    neighbours, edges, groups = _bom_bands(top["id"], code, offered, limit)
    if not groups:
        return
    reply["neighbours"] += neighbours
    reply["edges"] += edges
    reply["groups"] += groups
    reply["bom_left"] = [g["band"] for g in groups]
    if reply["state"] == "end":
        reply["notes"] = [note for note in reply["notes"] if not note.startswith(END_TEXT)]
        reply["notes"].insert(0, BOM_BANDS_TEXT.format(period=when["text"]))
    elif reply["state"] == "empty":
        reply["notes"] = [note for note in reply["notes"] if not note.startswith(EMPTY_TEXT)]
        reply["notes"].insert(0, f"{EMPTY_TEXT} in {when['text']}. The bands below are the bill of "
                                 "materials of this product.")
    reply["state"] = "open"
    reply["notes"].append(graph_bom.SIMULATED_NOTE)


def _sales_end(reply, when):
    """A sales card reached from a lifecycle card (an RFQ's product, a shipment's customer): the numbers of its run of
    sales steps, no more sales bands (only related information - the lifecycle bands follow)."""
    lines = reply["node"]["lines"]
    reply.update(neighbours=[], edges=[], groups=[], left=[], state="end" if lines else "empty")
    reply["notes"] = [f"{END_TEXT}: these are the numbers of this exact combination in {when['text']}." if lines
                      else f"{EMPTY_TEXT} in {when['text']}."]


def _life_part(reply, path, run_start, when, limit):
    """17-Dec: adds a sales top card's lifecycle bands (RFQS; a product's PLANNED_BUILDS, SHIPPED, SERVICE, WARRANTY)
    and lifecycle_facts (customer / product / sales person), all within the path. Not generated: those bands are
    absent with one note, never an error."""
    top = reply["node"]
    if top["type"] in graph_lifecycle.FACT_TYPES:
        top["lifecycle_facts"] = copy.deepcopy(graph_lifecycle.sales_facts(path, run_start))
    if not graph_lifecycle.offered(path, run_start):
        return
    neighbours, edges, groups, notes = copy.deepcopy(graph_lifecycle.bands(path, run_start, top["id"], limit))
    if groups:
        known = {n["id"] for n in reply["neighbours"]}
        reply["neighbours"] += [n for n in neighbours if n["id"] not in known]
        reply["edges"] += edges
        reply["groups"] += groups
        reply["lifecycle_left"] = [g["band"] for g in groups]
        bom_text = BOM_BANDS_TEXT.format(period=when["text"])
        if bom_text in reply["notes"]:  # the BOM bands came first: one note for both
            reply["notes"][reply["notes"].index(bom_text)] = bom_text.replace(
                "the bill of materials of", "the bill of materials and customer lifecycle of")
        if reply["state"] == "end":
            reply["notes"] = [note for note in reply["notes"] if not note.startswith(END_TEXT)]
            reply["notes"].insert(0, graph_lifecycle.BANDS_TEXT.format(period=when["text"]))
        elif reply["state"] == "empty":
            reply["notes"] = [note for note in reply["notes"] if not note.startswith(EMPTY_TEXT)]
            reply["notes"].insert(0, f"{EMPTY_TEXT} in {when['text']}. The bands below follow the customer "
                                     "lifecycle.")
        reply["state"] = "open"
        notes.append(graph_lifecycle.SIMULATED_NOTE)
    reply["notes"] += notes


def _bom_top(path, nodes, context, offered, when, limit):
    """The reply of a path whose top card is an item or a supplier: its facts and its BOM bands (no sales)."""
    kind, key = path[-1]
    top = dict(nodes[-1])
    top.update(amount=None, amount_text="", quantity=0.0, quantity_text="0", invoices=0, invoices_text="0", lines=0,
               data_from="", data_to="", last_invoice="", within=" › ".join(n["label"] for n in nodes[:-1]),
               ask="", simulated=True, bom_facts=graph_bom.facts(kind, key))
    neighbours, edges, groups = _bom_bands(top["id"], key, offered, limit)
    notes = [graph_bom.SIMULATED_NOTE]
    if groups:
        state = "open"
    else:
        state = "end"
        why = ("a supplier reached from an item ends the path - open the supplier on its own to see all it supplies"
               if kind == "supplier" else "nothing further in this direction")
        notes.insert(0, f"{END_TEXT}: {why}.")
    top["path_state"] = state
    return {"node": top, "path": nodes, "period": when, "neighbours": neighbours, "edges": edges, "groups": groups,
            "notes": notes, "state": state, "left": [], "fixed": [], "bom_left": [g["band"] for g in groups]}


def _drill(path, nodes, fy, limit, when):
    kinds = [kind for kind, _ in path]
    left, fixed = path_left(kinds)
    join, where, params = _period_sql(fy)
    filters, keys = _path_filter(path)
    counts = [f"COUNT(DISTINCT CASE WHEN {GROUP[o][3]} THEN {GROUP[o][0]} END)" for o in left]
    unknowns = [o for o in left if o in UNKNOWN]
    sums = [f"SUM(CASE WHEN {UNKNOWN[o][0]} THEN f.net_taxable_value ELSE 0 END)" for o in unknowns]
    columns = ["SUM(f.net_taxable_value)", "SUM(f.net_quantity)", INVOICES, "COUNT(*)", "MIN(f.invoice_date)",
               "MAX(f.invoice_date)", "MAX(CASE WHEN f.document_type = 'INVOICE' THEN f.invoice_date END)",
               *counts, *sums]
    row = _rows(f"SELECT {', '.join(columns)} FROM {_facts(filters, *counts)}{join} WHERE {filters}{where}",
                [*keys, *params])[0]
    amount, qty, invoices, lines, first, last, last_invoice = row[:7]
    found = {other: int(row[7 + i] or 0) for i, other in enumerate(left)}
    unknown = {other: _num(row[7 + len(left) + i]) for i, other in enumerate(unknowns)}
    lines = int(lines or 0)
    end = kinds[-1] == "product" and len(path) > 1 or not left
    state = "empty" if not lines else "end" if end else "open"

    top = dict(nodes[-1])
    top.update(amount=round(_num(amount), 2), amount_text=indian(amount), quantity=_num(qty),
               quantity_text=quantity_text(qty), invoices=int(invoices or 0), invoices_text=indian(invoices or 0, 0),
               lines=lines, data_from=_day(first), data_to=_day(last), last_invoice=_day(last_invoice), path_state=state,
               within=" › ".join(n["label"] for n in nodes[:-1]),
               ask=_path_ask(nodes, left, end, when))
    neighbours, edges, groups, notes = [], [], [], []
    if state == "open":
        for kind, key, label, sub, band_amount, band_qty, band_invoices in _path_bands(filters, keys, left, fy, limit):
            neighbour = _node(kind, key, label, sub, band_amount)
            neighbour.update(quantity=_num(band_qty), quantity_text=quantity_text(band_qty),
                             invoices=int(band_invoices or 0), invoices_text=indian(band_invoices or 0, 0))
            neighbours.append(neighbour)
            edge, out = path_edge(kinds[-1], kind)
            source, target = (top["id"], neighbour["id"]) if out else (neighbour["id"], top["id"])
            edges.append(_edge(source, target, edge, band_amount, band_qty, band_invoices))
        for other in left:
            shown = sum(1 for n in neighbours if n["type"] == other)
            groups.append({"edge": path_edge(kinds[-1], other)[0], "type": other, "shown": shown,
                           "total": found[other]})
        for other, value in unknown.items():
            if value:
                notes.append(f"{UNKNOWN[other][1]}: {indian(value)} is in the total but not drawn.")
        _add_documents(kinds[-1], path[-1][1], top, neighbours, edges, groups)
    elif state == "end":
        notes.append(f"{END_TEXT}: these are the numbers of this exact combination in {when['text']}.")
    else:
        notes.append(f"{EMPTY_TEXT} in {when['text']}.")
    return {"node": top, "path": nodes, "period": when, "neighbours": neighbours, "edges": edges, "groups": groups,
            "notes": notes, "state": state, "left": left if state == "open" else [],
            "fixed": [{"type": kind, "by": by} for kind, by in fixed.items()]}


def path_edge(top, other):
    """(the edge name, the top card is its source) of the link from a top card of type `top` to a band of type
    `other` - the old edges where the pair has one (customer -BOUGHT-> product, product -IN_CATEGORY-> category,
    customer -HANDLED_BY-> sales person ...: a customer is always the source), else top -> band named by the
    band's type (a sales person -BOUGHT-> its products, -BUYS_AS-> its sale types)."""
    if {top, other} == {"product", "category"}:
        return "IN_CATEGORY", top == "product"
    if other == "customer":
        return ("BOUGHT" if top == "category" else PATH_EDGES[top]), False
    return PATH_EDGES[other], True


def _path_bands(filters, keys, left, fy, limit):
    """[(type, key, label, sub, amount, quantity, invoices)]: the top `limit` of each type left, by net sales within
    the combination (then the name, then the key) - one query: one grouped part per type, each in a derived table
    of its own so it keeps its ORDER BY / LIMIT."""
    join, where, params = _period_sql(fy)
    parts, args = [], []
    for i, other in enumerate(left):
        group_key, label, sub, keep = GROUP[other]
        grouped = list(dict.fromkeys(part for part in (group_key, label, sub) if part))
        body = f"{filters} AND {keep}"
        parts.append(
            f"SELECT * FROM (SELECT '{other}' AS kind, {group_key} AS k, {label} AS label, {sub or chr(39) * 2} AS sub, "
            f"SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity, {INVOICES} AS invoices "
            f"FROM {_facts(body, label, sub)}{join} WHERE {body}{where} GROUP BY {', '.join(grouped)} "
            f"ORDER BY amount DESC, label, k LIMIT %s) b{i}")
        args += [*keys, *params, limit]
    if not parts:
        return []
    rows = _rows(" UNION ALL ".join(parts), args, len(left) * limit)
    rank = {kind: i for i, kind in enumerate(left)}
    rows.sort(key=lambda r: (rank[r[0]], -_num(r[4]), str(r[2] or ""), str(r[1])))
    return [tuple(row) for row in rows]
