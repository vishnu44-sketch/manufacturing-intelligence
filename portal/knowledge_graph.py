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
similar(customer, fy, limit) the customers who buy the most of the same products
browse_types(fy)          09-Dec: the Browse start page - for each list (customers, products, categories, sales
                          people, states, sale types) how many have sales in the period and their net sales
browse(type, fy, q, parent, offset, limit)  09-Dec: one page of such a list, the biggest by net sales first, for
                          people who do not remember a name: an optional name filter (q), opened within a node
                          (parent: a category's products, a sales person's customers ...) with the pair's sales;
                          items with no sales line in the period are left out. A whole list is one grouped
                          query, kept CACHE_SECONDS; a filtered one (q / parent) one grouped query a page.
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
                          kept CACHE_SECONDS per (path, FY, limit).
"""
import datetime
import decimal
import difflib
import logging
import re
import threading
import time

from .rag import warehouse

log = logging.getLogger(__name__)

NODE_TYPES = ("customer", "product", "category", "sales_person", "state", "sale_type", "document")
TYPE_NAMES = {"customer": "Customer", "product": "Product", "category": "Category", "sales_person": "Sales person",
              "state": "State / country", "sale_type": "Sale type", "document": "Document"}
SALE_TYPES = ("Domestic", "Export", "Service")
MIN_SEARCH = 2           # characters before a search runs
MAX_SEARCH_CHARS = 100
SEARCH_LIMIT = 20        # nodes in one search reply
DEFAULT_LIMIT = 25       # neighbours of each edge type
MAX_LIMIT = 50
SIMILAR_LIMIT = 10
MAX_SIMILAR = 25
CANDIDATES = 200         # customers looked at for similar()
CACHE_SECONDS = 600      # the FY dates, the small totals and the document links are kept 10 minutes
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


_cache = {}
_cache_lock = threading.Lock()


def _cached(key, make):
    """make() once per key and day for CACHE_SECONDS (the FY dates, the small totals, the document links)."""
    full = (datetime.date.today(), *key)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(full)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    with _cache_lock:
        _cache[full] = (now, value)
    return value


def clear_cache():
    """Forget the kept values (tests; a new data load shows at once)."""
    with _cache_lock:
        _cache.clear()


# ------------------------------------------------------------------ checking what the API was given
def parse_type(value, allowed=NODE_TYPES):
    kind = str(value or "").strip().lower()
    if kind not in allowed:
        raise BadRequest(f"Unknown node type '{kind[:30]}'. Use one of: {', '.join(allowed)}.")
    return kind


def parse_types(value):
    """'customer,product' -> ('customer', 'product'); '' = every type."""
    names = [part.strip().lower() for part in str(value or "").split(",") if part.strip()]
    return tuple(parse_type(name) for name in names) or NODE_TYPES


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
    node = {"id": f"{kind}:{key}", "type": kind, "type_name": TYPE_NAMES[kind], "key": str(key),
            "label": str(label or ""), "sub": str(sub or ""), "amount": None, "amount_text": ""}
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
            return rows[0][0], f"{indian(rows[0][1], 0)} items"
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
def _totals(kind, key, fy):
    """The node's own numbers in the period, how many neighbours of each type it has, and its Unknown amounts."""
    join, where, params = _period_sql(fy)
    neighbours = [other for _, other, _ in LINKS[kind]]
    counts = [f"COUNT(DISTINCT CASE WHEN {GROUP[o][3]} THEN {GROUP[o][0]} END)" for o in neighbours]
    unknowns = [o for o in neighbours if o in UNKNOWN]
    sums = [f"SUM(CASE WHEN {UNKNOWN[o][0]} THEN f.net_taxable_value ELSE 0 END)" for o in unknowns]
    sql = (f"SELECT SUM(f.net_taxable_value), SUM(f.net_quantity), {INVOICES}, COUNT(*), MIN(f.invoice_date), "
           f"MAX(f.invoice_date), {', '.join(counts + sums)} FROM {FACTS}{join} WHERE {NODE_FILTER[kind]}{where}")
    row = _rows(sql, [key, *params])[0]
    amount, qty, invoices, lines, first, last = row[:6]
    found = {other: int(row[6 + i] or 0) for i, other in enumerate(neighbours)}
    unknown = {other: _num(row[6 + len(neighbours) + i]) for i, other in enumerate(unknowns)}
    return {"amount": _num(amount), "quantity": _num(qty), "invoices": int(invoices or 0), "lines": int(lines or 0),
            "from": _day(first), "to": _day(last), "found": found, "unknown": unknown}


def _links(kind, key, fy, limit):
    """[(edge, neighbour type, out, key, label, sub, amount, quantity, invoices)]: the top `limit` neighbours of
    each edge type by net sales - one UNION query."""
    join, where, params = _period_sql(fy)
    parts, args = [], []
    for edge, other, out in LINKS[kind]:
        group_key, label, sub, keep = GROUP[other]
        grouped = list(dict.fromkeys(part for part in (group_key, label, sub) if part))
        parts.append(
            f"(SELECT '{edge}' AS edge, '{other}' AS other, {group_key} AS k, {label} AS label, "
            f"{sub or chr(39) * 2} AS sub, SUM(f.net_taxable_value) AS amount, SUM(f.net_quantity) AS quantity, "
            f"{INVOICES} AS invoices FROM {FACTS}{join} WHERE {NODE_FILTER[kind]} AND {keep}{where} "
            f"GROUP BY {', '.join(grouped)} ORDER BY amount DESC, label LIMIT %s)")
        args += [key, *params, limit]
    outs = {edge + other: out for edge, other, out in LINKS[kind]}
    return [(edge, other, outs[edge + other], k, label, sub, amount, qty, invoices)
            for edge, other, k, label, sub, amount, qty, invoices in _rows(" UNION ALL ".join(parts), args)]


def _small_totals(fy):
    """{(type, key): net sales} of every category, state, sales person and sale type in the period (kept a while:
    these few nodes are on almost every graph, and adding them up reads all the lines)."""
    def make():
        join, where, params = _period_sql(fy)
        parts, args = [], []
        for kind in ("category", "state", "sales_person", "sale_type"):
            group_key, _, _, keep = GROUP[kind]
            parts.append(f"(SELECT '{kind}' AS kind, {group_key} AS k, SUM(f.net_taxable_value) AS amount "
                         f"FROM {FACTS}{join} WHERE {keep}{where} GROUP BY {group_key})")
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
    category, sales person and state, read once and kept CACHE_SECONDS. An entry is {key, label, sub, find}: find
    is the lower-case text a type word filters on (a customer's name, city and state; a product's description,
    code and category). The words are those of the label ("label") and of find ("find"), for close spellings."""
    def make():
        rows = _rows(
            "(SELECT 'customer' AS kind, customer_id AS k, customer_name AS label, "
            "CONCAT_WS(', ', city, COALESCE(state, country)) AS sub, '' AS more FROM dim_customers "
            "WHERE customer_id <> -1) UNION ALL "
            "(SELECT 'product', product_id, product_description, product_code, "
            "COALESCE(product_category, sap_segment, 'Not classified') FROM dim_products WHERE product_id <> -1) "
            "UNION ALL (SELECT 'category', cat, cat, CONCAT(COUNT(*), ' items'), '' FROM (SELECT "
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
    today), kept CACHE_SECONDS - the ranking of a type word."""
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


# ------------------------------------------------------------------ the three calls of the API
def search(q, types="", offset=None, limit=None):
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
        "(SELECT 'category' AS kind, cat AS k, cat AS label, CONCAT(COUNT(*), ' items') AS sub, "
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


def node(kind, key, fy="", limit=DEFAULT_LIMIT):
    """{node, period, neighbours, edges, groups, notes}: one node with its totals in the period and its top
    `limit` neighbours of each edge type (by net sales), the edges carrying their numbers raw and as text."""
    kind = parse_type(kind)
    fy = parse_fy(fy)
    limit = parse_limit(limit)
    key = parse_key(kind, key)
    if kind == "document":
        return _document_reply(key, fy)
    label, sub = _info(kind, key)
    when = period(fy)
    totals = _totals(kind, key, fy)
    center = _node(kind, key, label, sub, totals["amount"])
    center.update(quantity=totals["quantity"], quantity_text=quantity_text(totals["quantity"]),
                  invoices=totals["invoices"], invoices_text=indian(totals["invoices"], 0), lines=totals["lines"],
                  data_from=totals["from"], data_to=totals["to"], ask=_ask(kind, label, when))
    links = _links(kind, key, fy, limit) if totals["lines"] else []
    amounts = _neighbour_amounts({(other, str(k)) for _, other, _, k, *_ in links}, fy) if links else {}
    neighbours, edges, seen = [], [], set()
    for edge, other, out, k, other_label, other_sub, amount, qty, invoices in links:
        neighbour = _node(other, k, other_label, other_sub, amounts.get((other, str(k)), amount))
        if neighbour["id"] not in seen:
            seen.add(neighbour["id"])
            neighbours.append(neighbour)
        source, target = (center["id"], neighbour["id"]) if out else (neighbour["id"], center["id"])
        edges.append(_edge(source, target, edge, amount, qty, invoices))
    groups = []
    for edge, other, _ in LINKS[kind]:
        shown = sum(1 for link in links if link[0] == edge and link[1] == other)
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
    lines, kept CACHE_SECONDS."""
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
    a line is in its table, so the same lines are kept - a list reads ~30% faster)."""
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
    A whole list (no q, no parent) is read once - one grouped query - and kept CACHE_SECONDS, so its pages are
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
MAX_PATH = len(PATH_TYPES)  # each type at most once
# a type that has one value for every line of a node: offering it after that node filters nothing
FIXED_BY = {"customer": ("state",),     # a customer has one bill-to state (or country)
            "product": ("category",)}   # a product is in one category
# the link from the top card to a band of each type (the old edge names, so the panel and the tooltips read the same)
PATH_EDGES = {"customer": "BOUGHT", "product": "BOUGHT", "category": "IN_CATEGORY", "sales_person": "HANDLED_BY",
              "state": "IN_STATE", "sale_type": "BUYS_AS"}
END_TEXT = "End of this path"
EMPTY_TEXT = "No sales for this combination"


def parse_path(values, allowed=PATH_TYPES):
    """['customer:16', 'sales_person:5'] -> [('customer', 16), ('sales_person', 5)]: 1..MAX_PATH steps, each
    type once and never after a step that fixes it (FIXED_BY), the keys checked by parse_key (a -1 key is
    NotFound, as in node()). Anything else: BadRequest. A single document step is allowed when 'document' is in
    allowed (the path endpoint then shows the page as node() does)."""
    if isinstance(values, str):
        values = [values]
    steps = [str(value or "").strip() for value in (values or []) if str(value or "").strip()]
    if not steps:
        raise BadRequest("Give the path: one step or more, such as step=customer:16.")
    if len(steps) > MAX_PATH:
        raise BadRequest(f"A path has at most {MAX_PATH} steps.")
    path, seen = [], set()
    for text in steps:
        head, colon, rest = text.partition(":")
        if not colon:
            raise BadRequest("A step is a node id such as customer:16 or category:Trochoid pumps.")
        kind = parse_type(head, allowed)
        if kind == "document" and len(steps) > 1:
            raise BadRequest("A document page is never a step of a longer path.")
        if kind in seen:
            raise BadRequest(f"The path has the {TYPE_NAMES[kind].lower()} type twice: each type is picked once.")
        for earlier in seen:
            if kind in FIXED_BY.get(earlier, ()):
                raise BadRequest(f"A {TYPE_NAMES[earlier].lower()} fixes its {TYPE_NAMES[kind].lower()}: it cannot "
                                 "follow it in the path.")
        seen.add(kind)
        path.append((kind, parse_key(kind, rest)))
    return path


def path_left(kinds):
    """(the types the next level offers, {a type left out because the path fixes it: the type that fixes it}),
    in PATH_TYPES order."""
    fixed = {other: kind for kind in kinds for other in FIXED_BY.get(kind, ())}
    left = [kind for kind in PATH_TYPES if kind not in kinds and kind not in fixed]
    return left, {kind: by for kind, by in fixed.items() if kind not in kinds}


def _step_info(kind, key):
    """(label, sub) of one step, kept CACHE_SECONDS (a path asks for its first steps again on every step)."""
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


def drill(steps, fy="", limit=DEFAULT_LIMIT):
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
    step is node()'s page reply. Kept CACHE_SECONDS per (path, FY, limit)."""
    path = parse_path(steps, PATH_TYPES + ("document",))
    fy = parse_fy(fy)
    limit = parse_limit(limit)
    if path[0][0] == "document":
        reply = node("document", path[0][1], fy, limit)
        reply.update(path=[dict(reply["node"])], state="open", left=[], fixed=[])
        return reply
    nodes = _path_nodes(path)  # NotFound for an unknown step, before anything is counted
    path = [(kind, n["key"] if kind == "sale_type" else key) for (kind, key), n in zip(path, nodes)]
    when = period(fy)
    return _cached(("path", tuple((kind, str(key)) for kind, key in path), fy, limit),
                   lambda: _drill(path, nodes, fy, limit, when))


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
