"""small_data.py - reduce the company data in ss_gold to a smaller, complete demo set (28-Dec, owner decision).

The Knowledge graph and Lifecycle pages are slow on the full data, and a demo does not need all of it. This command
keeps at most --lines (30,000) invoice / note lines with everything they need and takes the rest out of ss_gold:

    venv\\Scripts\\python.exe ml\\small_data.py --dry-run     choose and check, write nothing
    venv\\Scripts\\python.exe ml\\small_data.py               reduce the tables of ss_gold
    docker compose --profile load run --rm --entrypoint python loader ml/small_data.py      (office Docker)

It is the ONE command of ml/ that changes the base tables (fact_*, dim_*). It DROPS the lines it does not keep. The full
data comes back with loader/load_gold.py (inputdata/), never from here. A second run is refused: load_log then holds a
run of run_type 'REDUCED' (a full load starts that history again).

What is kept (the same choice on every run: fixed SEED)
- The unit is a whole sales order: all its lines, its invoices with every line, and the credit / debit notes of those
  invoices. Nothing is cut in half.
- Products: PRODUCTS finished goods with the most invoice lines + the ones the pages use by name (FORCED: the BOM
  pilots, the Machine Health products, every trochoid pump with production receipts). An order is a candidate only when
  all its products are among them.
- Customers: the FORCED_CUSTOMERS with every order, the HEAD_CUSTOMERS biggest ones (HEAD_SHARE of the lines), and a tail
  of small ones with TAIL_ORDERS orders or more. A month that is still short is filled with other customers.
- Months: each calendar month gets the same share of the lines it had, so growth and season stay as they were.
- Every sales person, territory, state, country, sale type and category of the candidates keeps a few orders.
- Orders never invoiced (open, cancelled): the same share of them, of the kept customers.

What is changed, table by table
- fact_invoice_lines, fact_sales_order_lines: the rows of the kept orders, unchanged, same ids.
- dim_customers, dim_products, dim_sales_people: the rows those lines use + the Unknown row (-1); every raw material,
  consumable and capital item stays (bills of materials and stock use them).
- fact_stock_ledger: the items kept. Its goods issues are the monthly sum of the invoices, so they are worked out again
  from the kept invoices; the production receipts, openings and balances follow (never below zero, each report opens
  with the closing of the one before). Raw materials and consumables go down by the share the production went down.
- dim_products: stock, open order and planning quantities the same way (in stock = the newest closing balance).
- dim_calendar, dim_fx_rates, dim_tax_codes, dim_stock_movement_types: not touched. load_log: + one run 'REDUCED'.
- sim_* and ml_* (except the run history ml_run_log) are DROPPED: they describe the old data. Build them again right
  after with the generators and run_ml (DEPLOY.md, section 13).

Safety: every new table is built as <table>__new next to the live one and ALL of them are checked together; only then
one RENAME swaps them and the old ones are dropped. A run that fails before the swap leaves the live tables as they were.
"""
import argparse
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/small_data.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml.bom_demo import PILOT_CODES  # noqa: E402
from ml.db import GOLD_DB, gold_engine, run_ddl  # noqa: E402
from ml.maintenance import PRODUCT_CODES as MACHINE_PRODUCTS  # noqa: E402

SEED = 20261228
LINES = 30_000                 # at most this many invoice + note lines
PRODUCTS = 1_200               # finished goods with the most lines (+ the forced ones)
HEAD_CUSTOMERS = 450           # the biggest customers ...
HEAD_SHARE = 0.92              # ... get this share of each month's lines, the tail the rest
TAIL_ORDERS = 3                # a tail customer has at least this many candidate orders
COVER_ORDERS = 4               # orders kept for each sales person, territory, state, country, sale type, category
FORCED_ORDERS = 12             # orders kept (when there are as many) for each forced product
FORCED_CUSTOMERS = ("Allied Castings", "Eastern Machine Tools")   # the test questions ask for them: every order stays
PUMP_CATEGORY = "Trochoid pumps"
UNKNOWN = -1
REDUCED = "REDUCED"            # load_log.run_type of this command's run
OPENING, CLOSING = 1, 2        # dim_stock_movement_types ids (loader/load_gold.py)
RECEIPT, ISSUE, TRANSFER = "SI ", "IN ", "IM "
FINISHED = "Finished goods"
# the only tables this command swaps, parents first
SWAPPED = ("dim_customers", "dim_products", "dim_sales_people", "fact_sales_order_lines", "fact_invoice_lines",
           "fact_stock_ledger", "load_log")
NEW, OLD = "__new", "__old"
NEW_INDEXES = {"fact_invoice_lines": ("invoice_date",)}
KEPT_ML = {"ml_run_log"}       # the history of the ML runs: cannot be made again


# ---------- pure logic: which orders ----------

def fy_start(day):
    """The year a financial year (April - March) starts in."""
    return day.year if day.month >= 4 else day.year - 1


def order_key(so_number, day):
    """An order: its number + the financial year (the numbers start again every April)."""
    return (int(so_number), fy_start(day))


def month_quotas(lines_by_month, target):
    """target lines spread over the months in proportion to lines_by_month (largest remainder: the sum is exact).
    Never more than a month has."""
    total = sum(lines_by_month.values())
    if total <= target:
        return dict(lines_by_month)
    exact = {m: n * target / total for m, n in lines_by_month.items()}
    quotas = {m: int(v) for m, v in exact.items()}
    rest = target - sum(quotas.values())
    for m in sorted(exact, key=lambda m: (quotas[m] - exact[m], m))[:rest]:
        quotas[m] += 1
    return quotas


def choose_products(line_counts, forced, count):
    """The `count` products with the most lines + the forced ones (a set of ids; ties by id)."""
    ranked = sorted(line_counts, key=lambda p: (-line_counts[p], p))
    return set(ranked[:count]) | set(forced)


def choose_customers(orders, head_count, tail_orders=TAIL_ORDERS):
    """(head, tail) customers of the candidate orders: head = the head_count with the most lines, tail = the others
    with tail_orders orders or more, in a fixed random order."""
    lines, count = Counter(), Counter()
    for o in orders:
        if o["customer"] != UNKNOWN:
            lines[o["customer"]] += o["lines"]
            count[o["customer"]] += 1
    ranked = sorted(lines, key=lambda c: (-lines[c], c))
    tail = [c for c in ranked[head_count:] if count[c] >= tail_orders]
    random.Random(SEED).shuffle(tail)
    return ranked[:head_count], tail


def choose_orders(orders, quotas, head, tail, forced=(), head_share=HEAD_SHARE, always=()):
    """The keys of the kept orders. orders: [{key, month, customer, products, lines, cover}] - cover = the values
    (e.g. ('state', 'KA')) each of which keeps COVER_ORDERS orders. always: customers who keep every order. No month
    goes over its quota of lines."""
    rng = random.Random(SEED)
    left, kept = dict(quotas), {}
    head = set(head)
    mixed = sorted(orders, key=lambda o: o["key"])
    rng.shuffle(mixed)

    def take(o, room=None):
        if o["key"] in kept or o["lines"] > (left.get(o["month"], 0) if room is None else room):
            return False
        kept[o["key"]] = o
        left[o["month"]] -= o["lines"]
        return True

    for o in mixed:
        if o["customer"] in always:
            take(o)
    # 1. what the pages need: the forced products, then every value of `cover` (big customers first)
    by_product, by_value = defaultdict(list), defaultdict(list)
    for o in sorted(mixed, key=lambda o: o["customer"] not in head):
        for p in o["products"]:
            by_product[p].append(o)
        for v in o["cover"]:
            by_value[v].append(o)
    for source, wanted in (({p: by_product[p] for p in sorted(forced)}, FORCED_ORDERS),
                           ({v: by_value[v] for v in sorted(by_value)}, COVER_ORDERS)):
        for candidates in source.values():
            have = sum(o["key"] in kept for o in candidates)
            for o in candidates:
                if have >= wanted:
                    break
                have += take(o)

    # 2. the biggest customers, up to their share of the month
    room = {m: left[m] - round(q * (1 - head_share)) for m, q in quotas.items()}
    for o in mixed:
        if o["customer"] in head and take(o, room[o["month"]]):
            room[o["month"]] -= o["lines"]
    # 3. the tail, whole customers one after the other: few small customers with their orders, not many with one each
    by_customer = defaultdict(list)
    for o in mixed:
        by_customer[o["customer"]].append(o)
    for c in tail:
        if sum(left.values()) <= 0:
            break
        mine = by_customer[c]
        if sum(o["lines"] <= left[o["month"]] for o in mine) >= TAIL_ORDERS:
            for o in mine:
                take(o)
    # 4. what is still free: first the customers who are already in, then the others, those with the most orders first
    #    (the newest months have many new customers: without them these months would stay under their share)
    customers = {o["customer"] for o in kept.values()}
    for o in mixed:
        if o["customer"] in customers:
            take(o)
    for c in sorted(by_customer, key=lambda c: (-len(by_customer[c]), c)):
        for o in by_customer[c] if c not in customers else ():
            take(o)
    return set(kept)


def choose_uninvoiced(orders, customers, products, share):
    """The keys of the never invoiced orders to keep: of the kept customers and products, `share` of all of them, each
    status in the share it had."""
    kept = set()
    by_status = defaultdict(list)
    for o in sorted(orders, key=lambda o: o["key"]):
        by_status[o["status"]].append(o)
    for status in sorted(by_status, key=str):
        fits = [o for o in by_status[status] if o["customer"] in customers and o["products"] <= products]
        random.Random(f"{SEED}{status}").shuffle(fits)
        kept |= {o["key"] for o in fits[:round(len(by_status[status]) * share)]}
    return kept


# ---------- pure logic: the stock ledger of the kept orders ----------

def scaled(quantity, share):
    """A quantity x share, whole units, half up (the ledger has whole units only)."""
    return int(quantity * share + 0.5)


def issue_quantity(old, invoiced, kept, share):
    """The units of a monthly goods issue: the kept invoices' units of the month (the issue was the sum of the month's
    invoices), or its share when the old issue was not exactly that sum."""
    if old == invoiced:
        return int(kept)
    return min(int(old), scaled(old, kept / invoiced if invoiced else share))


def rebuild_item(rows, share, kept_units=None, all_units=None):
    """The ledger rows of ONE item again for its share of the business. rows: dicts in report and file order (per
    report: closing, opening, movements). kept_units / all_units (finished goods): {(year, month): invoiced units}, kept
    and before; None = every movement x share (materials). Returns new dicts; a movement that became 0 is left out."""
    moves = [r for r in rows if r["movement_type_id"] not in (OPENING, CLOSING)]
    first = next((r for r in rows if r["movement_type_id"] == OPENING), None)
    planned = {}                                        # row id -> new quantity (receipts are set below)
    if kept_units is None:
        for r in moves:                                 # the balances x share; a movement = the step between two
            after = r["cumulative_qty"]
            planned[id(r)] = scaled(after, share) - scaled(after - r["quantity"], share)
        running = scaled(first["cumulative_qty"], share) if first else 0
    else:
        need, needs, transfers = 0, {}, {}              # units issued until the next receipt, counted from the end
        for r in moves:
            doc = r["document_no"] or ""
            if doc.startswith(ISSUE):
                month = (r["posting_date"].year, r["posting_date"].month)
                planned[id(r)] = -issue_quantity(-r["quantity"], all_units.get(month, 0), kept_units.get(month, 0),
                                                 share)
            elif doc.startswith(TRANSFER):              # out of one warehouse, into another: the same units
                units = transfers.setdefault(doc, scaled(abs(r["quantity"]), share))
                planned[id(r)] = units if r["quantity"] > 0 else -units
            elif not doc.startswith(RECEIPT):
                planned[id(r)] = scaled(abs(r["quantity"]), share) * (1 if r["quantity"] > 0 else -1)
        low = run = 0
        for r in reversed(moves):                       # needs[receipt] = stock it must leave behind it
            if (r["document_no"] or "").startswith(RECEIPT):
                needs[id(r)] = low
                low = 0
            else:
                low = max(0, low - planned[id(r)])
        need = low
        running = max(scaled(first["cumulative_qty"], share) if first else 0, need)
        run = running
        for r in moves:
            if id(r) not in planned:
                planned[id(r)] = max(scaled(r["cumulative_qty"], share) - run, needs[id(r)] - run, 0)
            run += planned[id(r)]

    out = []
    for report in _reports(rows):
        opening = running
        middle = []
        for r in report:
            if r["movement_type_id"] in (OPENING, CLOSING):
                continue
            quantity = planned[id(r)]
            running += quantity
            if quantity == 0 and r["quantity"] != 0:
                continue
            per_unit = r["transaction_value"] / r["quantity"] if r["quantity"] else None
            value = r["transaction_value"] * share if per_unit is None else quantity * per_unit
            middle.append({**r, "quantity": quantity, "transaction_value": round(value, 2),
                           **_balance(r, running)})
        for r in report:
            if r["movement_type_id"] == CLOSING:
                out.append({**r, **_balance(r, running)})
            elif r["movement_type_id"] == OPENING:
                out.append({**r, **_balance(r, opening)})
        out += middle
    return out


def _reports(rows):
    by_date = {}
    for r in rows:
        by_date.setdefault(r["report_date"], []).append(r)
    return by_date.values()


def _balance(row, units):
    """The balance columns: the new units at the row's own average cost."""
    old = row["cumulative_qty"]
    cost = row["cumulative_value"] / old if old else (row["unit_cost"] or 0)
    return {"cumulative_qty": units, "cumulative_value": round(units * cost, 2)}


def ledger_problems(rows, kept_units=None, all_units=None, old_issues=None):
    """What does not add up in ONE item's rows ([] = sound): the running balance, no balance below zero, each report
    opens with the closing before it, and (finished goods) a month's issue = the month's invoiced units where that was
    so before (old_issues: {(year, month): units issued before})."""
    problems, before, issued = [], None, Counter()
    for report in _reports(rows):
        name = f"item {report[0]['product_id']} report {report[0]['report_date']}"
        opening = [r for r in report if r["movement_type_id"] == OPENING]
        closing = [r for r in report if r["movement_type_id"] == CLOSING]
        run = opening[0]["cumulative_qty"] if opening else 0
        if before is not None and run != before:
            problems.append(f"{name}: opens with {run}, the report before closed with {before}")
        for r in report:
            if r["movement_type_id"] in (OPENING, CLOSING):
                continue
            run += r["quantity"]
            if run != r["cumulative_qty"] or run < 0:
                problems.append(f"{name}: {r['document_no']} leaves {r['cumulative_qty']}, worked out {run}")
            if (r["document_no"] or "").startswith(ISSUE):
                issued[(r["posting_date"].year, r["posting_date"].month)] -= r["quantity"]
        if closing and closing[0]["cumulative_qty"] != run:
            problems.append(f"{name}: closes with {closing[0]['cumulative_qty']}, worked out {run}")
        before = run
    for month, units in (old_issues or {}).items():
        if units == all_units.get(month, 0) and issued[month] != kept_units.get(month, 0):
            problems.append(f"item {rows[0]['product_id']} {month}: issued {issued[month]}, invoiced "
                            f"{kept_units.get(month, 0)}")
    return problems


# ---------- reading ----------

def _rows(conn, sql, **params):
    result = conn.execute(text(sql), params)
    names = list(result.keys())
    return [dict(zip(names, row)) for row in result.fetchall()]


def refuse_reason(runs, lines, target):
    """Why this command may not run on this data (None = it may). runs: the run_type values of load_log."""
    if REDUCED in runs:
        return ("the data is already reduced (load_log has a run 'REDUCED'). Load the full data first: "
                "loader/load_gold.py.")
    if lines <= target:
        return f"there are only {lines:,} invoice and note lines, not more than the {target:,} to keep: nothing to do."
    return None


def read(conn):
    """The columns the choice needs, as dicts."""
    data = {
        "invoices": _rows(conn, """SELECT invoice_line_id, document_type, invoice_number, invoice_date, so_number, so_date,
            customer_id, product_id, sales_person_id, quantity, net_taxable_value, sale_type, territory, country,
            place_of_supply_state FROM fact_invoice_lines ORDER BY invoice_line_id"""),
        "orders": _rows(conn, """SELECT sales_order_line_id, so_number, order_date, customer_id, product_id,
            sales_person_id, status, quantity FROM fact_sales_order_lines ORDER BY sales_order_line_id"""),
        "products": {r["product_id"]: r for r in _rows(conn, """SELECT product_id, product_code, item_group,
            product_category, in_stock_qty, ordered_from_supplier_qty, ordered_by_customers_qty, minimum_inventory_qty
            FROM dim_products""")},
        "customers": {r["customer_id"]: r["customer_name"] for r in _rows(
            conn, "SELECT customer_id, customer_name FROM dim_customers")},
        "ledger": _rows(conn, "SELECT * FROM fact_stock_ledger ORDER BY report_date, stock_ledger_id"),
    }
    for r in data["ledger"]:
        for c in ("quantity", "unit_cost", "transaction_value", "cumulative_qty", "cumulative_value"):
            r[c] = None if r[c] is None else float(r[c])
    return data


def build_orders(data):
    """(invoiced orders, never invoiced orders) as the choice functions want them, with their row ids."""
    orders = {}
    for r in data["orders"]:
        key = order_key(r["so_number"], r["order_date"])
        o = orders.setdefault(key, {"key": key, "customer": r["customer_id"], "products": set(), "so_ids": [],
                                    "inv_ids": [], "lines": 0, "status": r["status"], "month": None, "cover": set()})
        o["so_ids"].append(r["sales_order_line_id"])
        o["products"].add(r["product_id"])
        o["cover"].add(("sales person", str(r["sales_person_id"])))
    of_invoice = {}
    for r in data["invoices"]:
        if r["document_type"] == "INVOICE":
            of_invoice[r["invoice_number"]] = order_key(r["so_number"], r["so_date"])
    loose = []
    for r in data["invoices"]:
        key = of_invoice.get(r["invoice_number"])
        if key not in orders:
            loose.append(r["invoice_line_id"])
            continue
        o = orders[key]
        o["inv_ids"].append(r["invoice_line_id"])
        o["lines"] += 1
        o["products"].add(r["product_id"])
        category = data["products"].get(r["product_id"], {}).get("product_category")
        o["cover"] |= {(name, str(value)) for name, value in (
            ("sale type", r["sale_type"]), ("territory", r["territory"]), ("country", r["country"]),
            ("state", r["place_of_supply_state"]), ("category", category),
            ("document", r["document_type"])) if value is not None}
        month = (r["invoice_date"].year, r["invoice_date"].month)
        o["month"] = month if o["month"] is None or month < o["month"] else o["month"]
    invoiced = [o for o in orders.values() if o["lines"]]
    return invoiced, [o for o in orders.values() if not o["lines"]], loose


def forced_products(data):
    """The products the pages use by name, and every trochoid pump with production receipts."""
    named = set(PILOT_CODES) | set(MACHINE_PRODUCTS)
    received = {r["product_id"] for r in data["ledger"] if (r["document_no"] or "").startswith(RECEIPT)}
    return {i for i, p in data["products"].items() if p["product_code"] in named
            or (p["product_category"] == PUMP_CATEGORY and i in received)}


def plan(data, target=LINES, products=PRODUCTS, head_customers=HEAD_CUSTOMERS):
    """Everything to keep and to write (nothing is written here): see the module docstring."""
    items = data["products"]
    invoiced, uninvoiced, loose = build_orders(data)
    counts = Counter(r["product_id"] for r in data["invoices"] if r["product_id"] != UNKNOWN)
    forced = forced_products(data) & set(counts)
    allowed = choose_products(counts, forced, products) | {UNKNOWN}
    named = {i for i, name in data["customers"].items() if name.startswith(FORCED_CUSTOMERS)}
    allowed |= {p for o in invoiced if o["customer"] in named for p in o["products"]}
    candidates = [o for o in invoiced if o["products"] <= allowed]
    lines_by_month = Counter()
    for o in invoiced:
        lines_by_month[o["month"]] += o["lines"]
    head, tail = choose_customers(candidates, head_customers)
    keys = choose_orders(candidates, month_quotas(lines_by_month, target), head, tail, forced, always=named)
    kept = [o for o in candidates if o["key"] in keys]
    customers = {o["customer"] for o in kept}
    used = {p for o in kept for p in o["products"]}
    more = choose_uninvoiced(uninvoiced, customers, used, len(kept) / len(invoiced))
    kept += [o for o in uninvoiced if o["key"] in more]

    inv_ids = {i for o in kept for i in o["inv_ids"]}
    so_ids = {i for o in kept for i in o["so_ids"]}
    inv = [r for r in data["invoices"] if r["invoice_line_id"] in inv_ids]
    sos = [r for r in data["orders"] if r["sales_order_line_id"] in so_ids]
    people = {r["sales_person_id"] for r in inv} | {r["sales_person_id"] for r in sos} | {UNKNOWN}
    keep_products = {i for i, p in items.items() if p["item_group"] != FINISHED} | used | {UNKNOWN}

    ledger, quantities, receipts, problems = build_ledger(data, inv, sos, keep_products)
    return {"inv_ids": inv_ids, "so_ids": so_ids, "customers": customers | {UNKNOWN}, "products": keep_products,
            "people": people, "ledger": ledger, "quantities": quantities, "receipts": receipts, "problems": problems,
            "forced": forced, "head": set(head), "loose": loose, "invoices": inv, "orders": sos,
            "candidates": len(candidates)}


def build_ledger(data, inv, sos, keep_products):
    """(ledger rows, {product_id: new dim_products quantities}, (receipt units before, after), problems)."""
    items = data["products"]

    def units(rows):
        by_item = defaultdict(Counter)
        for r in rows:
            if r["document_type"] == "INVOICE":
                by_item[r["product_id"]][(r["invoice_date"].year, r["invoice_date"].month)] += int(r["quantity"] or 0)
        return by_item

    before, after = units(data["invoices"]), units(inv)
    share = {i: sum(after[i].values()) / sum(before[i].values()) if sum(before[i].values()) else 0 for i in items}
    by_item = defaultdict(list)
    for r in data["ledger"]:
        by_item[r["product_id"]].append(r)
    out, problems, closing = [], [], {}
    receipts = [0, 0]

    def close(item, rows):
        newest = max((r["report_date"] for r in rows), default=None)
        for r in rows:
            if r["movement_type_id"] == CLOSING and r["report_date"] == newest:
                closing[item] = r["cumulative_qty"]

    def receipt_units(rows):
        return sum(r["quantity"] for r in rows if (r["document_no"] or "").startswith(RECEIPT))

    for item in sorted(by_item):                         # finished goods first: they set the share of the materials
        if items[item]["item_group"] != FINISHED:
            continue
        old = by_item[item]
        receipts[0] += receipt_units(old)
        if item not in keep_products:
            continue
        new = rebuild_item(old, share[item], after[item], before[item])
        issued = Counter()
        for r in old:
            if (r["document_no"] or "").startswith(ISSUE):
                issued[(r["posting_date"].year, r["posting_date"].month)] -= r["quantity"]
        problems += ledger_problems(new, after[item], before[item], issued)
        receipts[1] += receipt_units(new)
        close(item, new)
        out += new
    material_share = receipts[1] / receipts[0] if receipts[0] else 1
    for item in sorted(by_item):
        group = items[item]["item_group"]
        if group == FINISHED:
            continue
        if group in ("Raw material", "Consumables"):
            new = rebuild_item(by_item[item], material_share)
            problems += ledger_problems(new)
        else:
            new = by_item[item]                          # capital items and unknown items: as they are
        close(item, new)
        out += new

    open_units = Counter()
    for r in sos:
        if r["status"] == "Open":
            open_units[r["product_id"]] += int(r["quantity"] or 0)
    quantities = {}
    for item in keep_products:
        p = items[item]
        if p["item_group"] not in (FINISHED, "Raw material", "Consumables"):
            continue
        s = share[item] if p["item_group"] == FINISHED else material_share

        def less(value):
            return None if value is None else max(1, scaled(float(value), s)) if value > 0 else value
        quantities[item] = {
            "in_stock_qty": closing.get(item, p["in_stock_qty"]),
            "ordered_by_customers_qty": open_units[item] if p["item_group"] == FINISHED
            else p["ordered_by_customers_qty"],
            "ordered_from_supplier_qty": less(p["ordered_from_supplier_qty"]),
            "minimum_inventory_qty": less(p["minimum_inventory_qty"])}
    return out, quantities, tuple(receipts), problems


# ---------- writing ----------

def _check(name):
    """The safety rule of every create / drop of this command: only the tables of SWAPPED (live, __new, __old) and
    the generated sim_* / ml_* tables."""
    base = name.removesuffix(NEW).removesuffix(OLD)
    if base not in SWAPPED and not (base.startswith(("sim_", "ml_")) and base not in KEPT_ML):
        raise SystemExit(f"small_data.py does not touch the table '{name}' - stopping.")
    return f"`{GOLD_DB}`.`{name}`"


def _drop(conn, name):
    run_ddl(conn, f"DROP TABLE IF EXISTS {_check(name)}")


def _existing(conn):
    return {r["t"] for r in _rows(conn, "SELECT TABLE_NAME AS t FROM information_schema.TABLES WHERE TABLE_SCHEMA = :db",
                                  db=GOLD_DB)}


def _foreign_keys(conn, table):
    return _rows(conn, """SELECT CONSTRAINT_NAME AS name, COLUMN_NAME AS col, REFERENCED_TABLE_NAME AS parent,
        REFERENCED_COLUMN_NAME AS parent_col FROM information_schema.KEY_COLUMN_USAGE
        WHERE TABLE_SCHEMA = :db AND TABLE_NAME = :t AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY 1""",
                 db=GOLD_DB, t=table)


def _copy(conn, table, key, ids):
    """<table>__new = the rows of `table` whose key is in ids, every column as it is."""
    ids = sorted(ids)
    for start in range(0, len(ids), 2000):
        part = ",".join(str(int(i)) for i in ids[start:start + 2000])
        run_ddl(conn, f"INSERT INTO {_check(table + NEW)} SELECT * FROM `{GOLD_DB}`.`{table}` WHERE `{key}` IN ({part})")


def build(conn, chosen):
    """Create and fill every <table>__new (same columns, comments, keys and indexes; foreign keys to the new parents)."""
    for table in reversed(SWAPPED):                      # left over by a run that was stopped
        _drop(conn, table + NEW)
    for table in SWAPPED:
        run_ddl(conn, f"CREATE TABLE {_check(table + NEW)} LIKE `{GOLD_DB}`.`{table}`")
        have = {r["c"] for r in _rows(conn, "SELECT DISTINCT COLUMN_NAME AS c FROM information_schema.STATISTICS WHERE "
                                            "TABLE_SCHEMA = :db AND TABLE_NAME = :t AND SEQ_IN_INDEX = 1",
                                      db=GOLD_DB, t=table)}
        for column in NEW_INDEXES.get(table, ()):
            if column not in have:
                run_ddl(conn, f"ALTER TABLE {_check(table + NEW)} ADD INDEX `ix_{table}_{column}` (`{column}`)")
        for fk in _foreign_keys(conn, table):
            parent = fk["parent"] + (NEW if fk["parent"] in SWAPPED else "")
            run_ddl(conn, f"ALTER TABLE {_check(table + NEW)} ADD CONSTRAINT `{fk['name']}{NEW}` FOREIGN KEY "
                          f"(`{fk['col']}`) REFERENCES `{GOLD_DB}`.`{parent}` (`{fk['parent_col']}`)")
    _copy(conn, "dim_customers", "customer_id", chosen["customers"])
    _copy(conn, "dim_products", "product_id", chosen["products"])
    _copy(conn, "dim_sales_people", "sales_person_id", chosen["people"])
    _copy(conn, "fact_sales_order_lines", "sales_order_line_id", chosen["so_ids"])
    _copy(conn, "fact_invoice_lines", "invoice_line_id", chosen["inv_ids"])
    conn.exec_driver_sql(f"UPDATE {_check('dim_products' + NEW)} SET in_stock_qty = %s, ordered_by_customers_qty = %s, "
                         "ordered_from_supplier_qty = %s, minimum_inventory_qty = %s WHERE product_id = %s",
                         [(q["in_stock_qty"], q["ordered_by_customers_qty"], q["ordered_from_supplier_qty"],
                           q["minimum_inventory_qty"], item) for item, q in sorted(chosen["quantities"].items())])
    columns = list(chosen["ledger"][0])
    statement = (f"INSERT INTO {_check('fact_stock_ledger' + NEW)} ({', '.join(f'`{c}`' for c in columns)}) "
                 f"VALUES ({', '.join(['%s'] * len(columns))})")
    rows = sorted(chosen["ledger"], key=lambda r: r["stock_ledger_id"])
    for start in range(0, len(rows), 2000):
        conn.exec_driver_sql(statement, [tuple(r[c] for c in columns) for r in rows[start:start + 2000]])
    conn.commit()


def write_log(conn, target):
    """load_log__new = the old history + one run 'REDUCED', one row per reduced table."""
    log = _check("load_log" + NEW)
    run_ddl(conn, f"INSERT INTO {log} SELECT * FROM `{GOLD_DB}`.`load_log`")
    last = _rows(conn, f"SELECT MAX(load_log_id) AS id, MAX(run_id) AS run FROM {log}")[0]
    now = datetime.now().replace(microsecond=0)
    unknown = {"dim_customers": "customer_id", "dim_products": "product_id", "dim_sales_people": "sales_person_id"}
    for n, table in enumerate(SWAPPED[:-1], start=1):
        minus = f" WHERE `{unknown[table]}` <> -1" if table in unknown else ""
        old, new = (_rows(conn, f"SELECT COUNT(*) AS n FROM `{GOLD_DB}`.`{t}`{minus}")[0]["n"] for t in (table, table + NEW))
        conn.execute(text(f"""INSERT INTO {log} (load_log_id, run_id, run_type, batch_name, table_name, source_file,
            source_rows, loaded_rows, inserted_rows, updated_rows, skipped_rows, table_rows_after, unknown_key_rows, fixes,
            loaded_at) VALUES (:id, :run, :kind, 'ml/small_data.py', :t, :src, :old, :new, 0, 0, :gone, :new, NULL, :fixes,
            :now)"""), {"id": (last["id"] or 0) + n, "run": (last["run"] or 0) + 1, "kind": REDUCED, "t": table,
                        "src": f"{table} of the full load", "old": old, "new": new, "gone": old - new, "now": now,
                        "fixes": f"reduced data set: at most {target:,} invoice and note lines, whole orders only"
                                 + ("; quantities worked out again for the kept invoices"
                                    if table in ("fact_stock_ledger", "dim_products") else "")})
    conn.commit()


def check_new(conn, chosen, target):
    """The problems of ALL the new tables together ([] = they may replace the live ones)."""
    problems = list(chosen["problems"])

    def one(sql):
        return list(_rows(conn, sql)[0].values())[0]

    def new(table):
        return f"`{GOLD_DB}`.`{table}{NEW}`"
    for table, want in (("dim_customers", len(chosen["customers"])), ("dim_products", len(chosen["products"])),
                        ("dim_sales_people", len(chosen["people"])), ("fact_sales_order_lines", len(chosen["so_ids"])),
                        ("fact_invoice_lines", len(chosen["inv_ids"])), ("fact_stock_ledger", len(chosen["ledger"]))):
        got = one(f"SELECT COUNT(*) AS n FROM {new(table)}")
        if got != want or not got:
            problems.append(f"{table}: {got} rows written, {want} chosen")
        lost = _rows(conn, """SELECT o.COLUMN_NAME AS c FROM information_schema.COLUMNS o
            LEFT JOIN information_schema.COLUMNS n ON n.TABLE_SCHEMA = o.TABLE_SCHEMA AND n.TABLE_NAME = :new
              AND n.COLUMN_NAME = o.COLUMN_NAME AND n.COLUMN_TYPE = o.COLUMN_TYPE
              AND n.COLUMN_COMMENT = o.COLUMN_COMMENT AND n.ORDINAL_POSITION = o.ORDINAL_POSITION
            WHERE o.TABLE_SCHEMA = :db AND o.TABLE_NAME = :old AND n.COLUMN_NAME IS NULL""",
                     db=GOLD_DB, old=table, new=table + NEW)
        if lost:
            problems.append(f"{table}: columns or comments differ: {[r['c'] for r in lost]}")
        for fk in _foreign_keys(conn, table + NEW):
            orphans = one(f"SELECT COUNT(*) AS n FROM {new(table)} c LEFT JOIN `{GOLD_DB}`.`{fk['parent']}` p ON "
                          f"p.`{fk['parent_col']}` = c.`{fk['col']}` WHERE p.`{fk['parent_col']}` IS NULL")
            if orphans:
                problems.append(f"{table}.{fk['col']}: {orphans} rows without their {fk['parent']} row")
        if len(_foreign_keys(conn, table + NEW)) != len(_foreign_keys(conn, table)):
            problems.append(f"{table}: foreign keys are missing")
    lines = one(f"SELECT COUNT(*) AS n FROM {new('fact_invoice_lines')}")
    if lines > target:
        problems.append(f"{lines} invoice lines, more than {target}")
    value = sum(r["net_taxable_value"] or 0 for r in chosen["invoices"])
    got = one(f"SELECT SUM(net_taxable_value) AS n FROM {new('fact_invoice_lines')}")
    if got != value:
        problems.append(f"net sales {got}, chosen {value}")
    for what, sql in (
            ("invoices with only some of their lines", f"""SELECT COUNT(*) AS n FROM (SELECT o.invoice_number FROM
                `{GOLD_DB}`.fact_invoice_lines o LEFT JOIN {new('fact_invoice_lines')} n USING (invoice_line_id)
                GROUP BY o.invoice_number HAVING COUNT(n.invoice_line_id) NOT IN (0, COUNT(*))) x"""),
            ("months without an invoice", f"""SELECT COUNT(DISTINCT DATE_FORMAT(o.invoice_date, '%Y-%m')) -
                (SELECT COUNT(DISTINCT DATE_FORMAT(n.invoice_date, '%Y-%m')) FROM {new('fact_invoice_lines')} n) AS n
                FROM `{GOLD_DB}`.fact_invoice_lines o"""),
            ("invoice lines without their order", f"""SELECT COUNT(*) AS n FROM {new('fact_invoice_lines')} f LEFT JOIN
                (SELECT DISTINCT so_number, YEAR(order_date) - (MONTH(order_date) < 4) AS fy
                 FROM {new('fact_sales_order_lines')}) s ON s.so_number = f.so_number
                AND s.fy = YEAR(f.so_date) - (MONTH(f.so_date) < 4) WHERE s.so_number IS NULL"""),
            ("stock balances below zero", f"SELECT COUNT(*) AS n FROM {new('fact_stock_ledger')} WHERE cumulative_qty < 0")):
        n = one(sql)
        if n:
            problems.append(f"{n} {what}")
    return problems


def swap(conn):
    """One RENAME: the new tables become the live ones. Then the old tables go and the foreign keys get their names."""
    pairs = [f"{_check(t)} TO {_check(t + OLD)}, {_check(t + NEW)} TO {_check(t)}" for t in SWAPPED]
    run_ddl(conn, "SET SESSION lock_wait_timeout = 60")   # a page that reads for a minute stops the run, not the site
    run_ddl(conn, "RENAME TABLE " + ", ".join(pairs))
    drop_old(conn)


def drop_old(conn):
    """Drop <table>__old (facts before their parents) and give the foreign keys their usual names again."""
    for table in reversed(SWAPPED):
        _drop(conn, table + OLD)
    run_ddl(conn, "SET SESSION foreign_key_checks = 0")   # the rows were checked: only the names change
    for table in SWAPPED:
        for fk in _foreign_keys(conn, table):
            if fk["name"].endswith(NEW):
                run_ddl(conn, f"ALTER TABLE {_check(table)} DROP FOREIGN KEY `{fk['name']}`, ADD CONSTRAINT "
                              f"`{fk['name'].removesuffix(NEW)}` FOREIGN KEY (`{fk['col']}`) REFERENCES "
                              f"`{GOLD_DB}`.`{fk['parent']}` (`{fk['parent_col']}`)")
    run_ddl(conn, "SET SESSION foreign_key_checks = 1")


def drop_generated(conn):
    """Drop the sim_* and ml_* tables of the old data (not ml_run_log). Returns their names."""
    names = sorted(t for t in _existing(conn) if t.startswith(("sim_", "ml_")) and t not in KEPT_ML)
    for name in names:
        _drop(conn, name)
    return names


# ---------- the command ----------

def summary(data, chosen, out=print):
    """Before / after per financial year, and what is still covered."""
    years = defaultdict(lambda: [0, 0, set(), set(), 0, 0])
    for r in data["invoices"]:
        y = years[fy_start(r["invoice_date"])]
        kept = r["invoice_line_id"] in chosen["inv_ids"]
        value = float(r["net_taxable_value"] or 0)
        y[0] += 1
        y[2].add(r["invoice_number"])
        y[4] += value
        if kept:
            y[1] += 1
            y[3].add(r["invoice_number"])
            y[5] += value
    for y, (lines, kept, invoices, kept_invoices, value, kept_value) in sorted(years.items()):
        out(f"  FY {y}-{(y + 1) % 100:02d}: lines {lines:,} -> {kept:,}, invoices {len(invoices):,} -> "
            f"{len(kept_invoices):,}, net sales INR {value / 1e7:,.1f} -> {kept_value / 1e7:,.1f} crore")
    for name, column in (("sales people", "sales_person_id"), ("territories", "territory"), ("countries", "country"),
                         ("states", "place_of_supply_state"), ("sale types", "sale_type"), ("customers", "customer_id"),
                         ("products", "product_id")):
        old, new = ({r[column] for r in rows if r[column] not in (None, UNKNOWN)}
                    for rows in (data["invoices"], chosen["invoices"]))
        out(f"  {name}: {len(old):,} -> {len(new):,}")
    per = Counter(r["customer_id"] for r in {r["invoice_number"]: r for r in chosen["invoices"]}.values())
    out(f"  invoices per customer: biggest {max(per.values())}, median {sorted(per.values())[len(per) // 2]}, "
        f"with one only: {sum(n == 1 for n in per.values())}")
    out(f"  order lines {len(data['orders']):,} -> {len(chosen['so_ids']):,}, ledger rows {len(data['ledger']):,} -> "
        f"{len(chosen['ledger']):,}, units received from production {chosen['receipts'][0]:,.0f} -> "
        f"{chosen['receipts'][1]:,.0f}")
    out(f"  products used by name on the pages: {len(chosen['forced'])}, sold in the kept data: "
        f"{len(chosen['forced'] & {r['product_id'] for r in chosen['invoices']})}")


def run(target=LINES, dry_run=False, out=print):
    started = time.time()
    engine = gold_engine()
    try:
        with engine.connect() as conn:
            here = conn.execute(text("SELECT DATABASE()")).scalar()
            if here != GOLD_DB:
                raise SystemExit(f"Connected to '{here}', expected '{GOLD_DB}' - stopping.")
            runs = {r["run_type"] for r in _rows(conn, "SELECT DISTINCT run_type FROM load_log")}
            lines = _rows(conn, "SELECT COUNT(*) AS n FROM fact_invoice_lines")[0]["n"]
            reason = refuse_reason(runs, lines, target)
            if reason:
                if REDUCED in runs and not dry_run and any(t.endswith(OLD) for t in _existing(conn)):
                    drop_old(conn)                       # the run was stopped between the swap and this step
                    out("The run before was stopped after the swap: its old tables are dropped now.")
                raise SystemExit(f"Nothing done: {reason}")
            data = read(conn)
            conn.commit()
            chosen = plan(data, target)
            out(f"Chosen from {lines:,} lines in {time.time() - started:.0f} s ({chosen['candidates']:,} candidate orders):")
            summary(data, chosen, out)
            if chosen["loose"]:
                out(f"  invoice lines without an order, left out: {len(chosen['loose'])}")
            if chosen["problems"]:
                raise SystemExit("The chosen data does not add up - nothing written:\n  "
                                 + "\n  ".join(chosen["problems"][:20]))
            if dry_run:
                out("--dry-run: nothing written.")
                return chosen
            build(conn, chosen)
            write_log(conn, target)
            problems = check_new(conn, chosen, target)
            conn.commit()
            if problems:
                for table in reversed(SWAPPED):
                    _drop(conn, table + NEW)
                raise SystemExit("The new tables are not right - the live tables are as they were:\n  "
                                 + "\n  ".join(problems[:20]))
            swap(conn)
            gone = drop_generated(conn)
            conn.commit()
        out(f"{GOLD_DB} is reduced ({', '.join(SWAPPED[:-1])}); {len(gone)} generated tables dropped.")
        out(f"Now build them again: the generators, then ml/run_ml.py (DEPLOY.md, section 13). {time.time() - started:.0f} s")
        return chosen
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Reduce the data in ss_gold to a smaller demo set (drops the rest; the "
                                                 "full data comes back with loader/load_gold.py).")
    parser.add_argument("--lines", type=int, default=LINES, help=f"at most this many invoice lines (default {LINES})")
    parser.add_argument("--dry-run", action="store_true", help="choose and check, write nothing")
    args = parser.parse_args()
    run(args.lines, args.dry_run)


if __name__ == "__main__":
    main()
