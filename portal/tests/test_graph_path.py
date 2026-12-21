"""The Knowledge graph's path as a filter (10-Dec, lineage drill-down): /api/graph/path and browse(steps=...)
(knowledge_graph.drill / parse_path / path_left) - every step of the path filters the next level, a type is never
offered twice nor after a step that fixes it, the end of a path, a combination with no sales, a bad path (400), the
FY, the Unknown (-1) rows, and the path's keys only ever as SQL parameters.

The warehouse here is a small SQLite database in memory with the same tables and columns as ss_gold (the fixed SQL of
knowledge_graph.py runs on it as it is: %s becomes ?, CURDATE() is a fixed day), so each number of the path is
checked against a hand-written SQL on the same lines. The last test uses the real read-only MySQL and is skipped
without it. No AI call anywhere.
Run with:  python -m pytest -q portal/tests/test_graph_path.py
"""
import datetime
import re
import sqlite3

import pytest

from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

pytestmark = pytest.mark.django_db

TODAY = "2026-12-10"
INJECTION = "x' OR 1=1 --"

SCHEMA = """
CREATE TABLE dim_customers (customer_id INTEGER PRIMARY KEY, customer_name TEXT, city TEXT, state TEXT,
                            country TEXT, customer_group TEXT);
CREATE TABLE dim_products (product_id INTEGER PRIMARY KEY, product_description TEXT, product_code TEXT,
                           product_category TEXT, sap_segment TEXT);
CREATE TABLE dim_sales_people (sales_person_id INTEGER PRIMARY KEY, sales_person_name TEXT, designation TEXT);
CREATE TABLE dim_calendar (date_id INTEGER PRIMARY KEY, full_date TEXT, financial_year TEXT);
CREATE TABLE fact_invoice_lines (invoice_line_id INTEGER PRIMARY KEY, invoice_number TEXT, document_type TEXT,
                                 invoice_date TEXT, invoice_date_id INTEGER, customer_id INTEGER, product_id INTEGER,
                                 sales_person_id INTEGER, sale_type TEXT, net_taxable_value REAL, net_quantity REAL);
"""
CUSTOMERS = [(-1, "Unknown", None, None, None, None),
             (1, "Aurora Hydraulics Private Limited", "Chennai", "Tamil Nadu", "India", "Local Customer"),
             (2, "Kaveri Pumps Limited", "Coimbatore", "Tamil Nadu", "India", "Local Customer"),
             (3, "Berlin Fluid GmbH", "Berlin", None, "Germany", "Export Customer")]
PRODUCTS = [(-1, "Unknown", None, None, None),
            (10, "Trochoid pump TP-50", "FG00010", "Trochoid pumps", "Pumps"),
            (11, "Trochoid pump TP-80", "FG00011", "Trochoid pumps", "Pumps"),
            (20, "Hydraulic motor HM-250", "FG00020", "Hydraulic motors", "Motors"),
            (30, "GCI pump VT-380", "FG00030", None, "GCI")]                   # no client category: SAP's family
SALES_PEOPLE = [(-1, "Unknown", None), (5, "Rekha Pillai", "Area Sales Executive"), (6, "Rahul Verma", "Sales Manager")]
# (id, invoice, document, date, customer, product, sales person, sale type, net sales, quantity)
LINES = [
    (1, "INV1", "INVOICE", "2025-06-10", 1, 10, 5, "Domestic", 1000, 10),
    (2, "INV1", "INVOICE", "2025-06-10", 1, 20, 5, "Domestic", 500, 5),
    (3, "INV2", "INVOICE", "2026-05-01", 1, 11, 6, "Domestic", 700, 7),      # Aurora is handled by Rahul too
    (4, "INV3", "INVOICE", "2026-06-01", 1, 10, 5, "Export", 300, 3),
    (5, "CN1", "CREDIT_NOTE", "2026-07-01", 1, 10, 5, "Domestic", -200, -2),  # a credit note: negative already
    (6, "INV4", "INVOICE", "2026-08-01", 2, 10, 5, "Domestic", 900, 9),
    (7, "INV5", "INVOICE", "2026-09-01", 2, 30, 6, "Domestic", 400, 4),
    (8, "INV6", "INVOICE", "2026-10-01", 3, 20, 6, "Export", 800, 8),
    (9, "INV7", "INVOICE", "2026-11-01", 1, -1, 5, "Service", 50, 0),        # the Unknown product
    (10, "INV8", "INVOICE", "2026-11-02", -1, 10, 5, "Domestic", 60, 1),     # the Unknown customer
    (11, "INV9", "INVOICE", "2027-01-15", 1, 10, 5, "Domestic", 99999, 1),   # after today: never counted
    (12, "INV10", "INVOICE", "2026-11-03", 2, 11, -1, "Domestic", 70, 1),    # the Unknown sales person
]
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _fy(day):
    year, month = int(day[:4]), int(day[5:7])
    start = year if month >= 4 else year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


class SqliteWarehouse:
    """warehouse.run_select_params on the SQLite copy: the same reply, every (sql, params) kept."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.create_function("CURDATE", 0, lambda: TODAY)
        self.db.executescript(SCHEMA)
        self.db.executemany("INSERT INTO dim_customers VALUES (?, ?, ?, ?, ?, ?)", CUSTOMERS)
        self.db.executemany("INSERT INTO dim_products VALUES (?, ?, ?, ?, ?)", PRODUCTS)
        self.db.executemany("INSERT INTO dim_sales_people VALUES (?, ?, ?)", SALES_PEOPLE)
        days = {line[3] for line in LINES} | {"2025-04-01", "2026-03-31", "2026-04-01", "2027-03-31"}
        self.db.execute("INSERT INTO dim_calendar VALUES (-1, NULL, NULL)")
        self.db.executemany("INSERT INTO dim_calendar VALUES (?, ?, ?)",
                            [(int(day.replace("-", "")), day, _fy(day)) for day in sorted(days)])
        self.db.executemany("INSERT INTO fact_invoice_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            [(i, inv, doc, day, int(day.replace("-", "")), *rest) for i, inv, doc, day, *rest in LINES])
        self.calls = []

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        rows = self.db.execute(sql.replace("%s", "?"), list(params)).fetchmany(max_rows)
        return {"columns": [], "rows": [[self.value(v) for v in row] for row in rows], "truncated": False}

    @staticmethod
    def value(value):
        if isinstance(value, str) and DATE.match(value):
            return datetime.date.fromisoformat(value)
        return value

    def one(self, sql, params=()):
        """A hand-written check on the same lines."""
        return self.db.execute(sql, params).fetchall()


@pytest.fixture
def wh(monkeypatch):
    fake = SqliteWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])  # no PDFs here (test_knowledge_graph.py tests them)
    from portal.tests.test_graph_bom import use_bom
    use_bom(monkeypatch)  # 17-Dec: a generated but empty BOM - these paths are sales only (test_graph_bom.py)
    kg.clear_cache()
    yield fake
    kg.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def path_get(client, *steps, **params):
    return api_get(client, "api_graph_path", data={"step": list(steps), **params})


def band(reply, kind):
    """{key: (amount, quantity, invoices)} of one band, from its links to the top card."""
    top = reply["node"]["id"]
    out = {}
    for edge in reply["edges"]:
        other = edge["target"] if edge["source"] == top else edge["source"]
        if other.startswith(f"{kind}:") and "amount" in edge:
            out[other.split(":", 1)[1]] = (edge["amount"], edge["quantity"], edge["invoices"])
    return out


HAND_WHERE = "invoice_date <= '2026-12-10'"


# ------------------------------------------------------------------ the path filters every level
def test_customer_then_sales_person_shows_only_what_that_person_sold_to_that_customer(wh):
    reply = kg.drill(["customer:1", "sales_person:5"])
    top = reply["node"]
    assert top["id"] == "sales_person:5" and top["label"] == "Rekha Pillai"
    assert [n["id"] for n in reply["path"]] == ["customer:1", "sales_person:5"]
    assert top["within"] == "Aurora Hydraulics Private Limited"
    total, qty, invoices = wh.one(
        "SELECT SUM(net_taxable_value), SUM(net_quantity), COUNT(DISTINCT CASE WHEN document_type = 'INVOICE' "
        f"THEN invoice_number END) FROM fact_invoice_lines WHERE customer_id = 1 AND sales_person_id = 5 AND {HAND_WHERE}")[0]
    assert (top["amount"], top["quantity"], top["invoices"]) == (total, qty, invoices) == (1650, 16, 3)
    assert reply["state"] == "open" and top["path_state"] == "open"
    # the products Rekha sold to Aurora (not Rahul's TP-80, not the Unknown product), with their numbers
    hand = {str(k): (a, q, n) for k, a, q, n in wh.one(
        "SELECT product_id, SUM(net_taxable_value), SUM(net_quantity), COUNT(DISTINCT CASE WHEN document_type = "
        "'INVOICE' THEN invoice_number END) FROM fact_invoice_lines WHERE customer_id = 1 AND sales_person_id = 5 "
        f"AND product_id <> -1 AND {HAND_WHERE} GROUP BY product_id")}
    assert band(reply, "product") == hand == {"10": (1100, 11, 2), "20": (500, 5, 1)}
    assert band(reply, "category") == {"Trochoid pumps": (1100, 11, 2), "Hydraulic motors": (500, 5, 1)}
    assert band(reply, "sale_type") == {"Domestic": (1300, 13, 1), "Export": (300, 3, 1), "Service": (50, 0, 1)}
    # a type of the path is never offered again; the customer's state is fixed by the customer
    kinds = {n["type"] for n in reply["neighbours"]}
    assert kinds == {"product", "category", "sale_type"}
    assert reply["left"] == ["product", "category", "sale_type"]
    assert reply["fixed"] == [{"type": "state", "by": "customer"}]
    assert {(g["type"], g["shown"], g["total"]) for g in reply["groups"]} == {
        ("product", 2, 2), ("category", 2, 2), ("sale_type", 3, 3)}
    # the Unknown product is in the total, named in a note, never a card
    assert any(note.startswith("Unknown product") and "50.00" in note for note in reply["notes"])
    assert not any(n["id"].endswith(":-1") for n in reply["neighbours"])


def test_a_category_step_narrows_the_products_to_that_category(wh):
    reply = kg.drill(["customer:1", "sales_person:5", "category:Trochoid pumps"])
    assert reply["node"]["amount"] == 1100 and reply["node"]["within"] == "Aurora Hydraulics Private Limited › Rekha Pillai"
    assert band(reply, "product") == {"10": (1100, 11, 2)}
    assert reply["left"] == ["product", "sale_type"]
    assert {e["type"] for e in reply["edges"]} == {"IN_CATEGORY", "BUYS_AS"}
    assert all(e["source"] == "product:10" for e in reply["edges"] if e["type"] == "IN_CATEGORY")


def test_a_product_reached_ends_the_path_with_the_numbers_of_that_combination(wh):
    reply = kg.drill(["customer:1", "sales_person:5", "category:Trochoid pumps", "product:10"])
    top = reply["node"]
    assert reply["state"] == top["path_state"] == "end"
    assert reply["neighbours"] == [] and reply["edges"] == [] and reply["groups"] == [] and reply["left"] == []
    assert (top["amount"], top["quantity"], top["invoices"]) == (1100, 11, 2)
    assert top["last_invoice"] == "01-Jun-2026"   # the last INVOICE (the credit note of 01-Jul is not one)
    assert top["data_to"] == "01-Jul-2026"
    assert reply["notes"][0].startswith(kg.END_TEXT)
    assert top["ask"].startswith("Net sales, quantity and invoices for customer Aurora")


def test_no_type_left_ends_the_path_too(wh):
    reply = kg.drill(["state:Tamil Nadu", "customer:2", "sales_person:5", "sale_type:Domestic", "category:Trochoid pumps",
                      "product:10"])
    assert reply["state"] == "end" and reply["node"]["amount"] == 900
    reply = kg.drill(["state:Tamil Nadu", "sales_person:5", "sale_type:domestic", "category:Trochoid pumps",
                      "product:10"])  # the customer is still left, but a product ends a drill
    assert reply["state"] == "end" and reply["node"]["amount"] == 1000 - 200 + 900  # Aurora's and Kaveri's TP-50


def test_a_product_as_the_first_step_shows_its_links_but_not_its_fixed_category(wh):
    reply = kg.drill(["product:10"])
    assert reply["state"] == "open"
    assert reply["left"] == ["customer", "sales_person", "state", "sale_type"]
    assert reply["fixed"] == [{"type": "category", "by": "product"}]
    assert band(reply, "customer") == {"1": (1100, 11, 2), "2": (900, 9, 1)}     # not the Unknown customer
    assert any(note.startswith("Unknown customer: 60.00") for note in reply["notes"])
    assert reply["node"]["amount"] == 1100 + 900 + 60
    bought = [(e["source"], e["target"], e["type"]) for e in reply["edges"] if "customer:" in e["source"] + e["target"]]
    assert bought == [("customer:1", "product:10", "BOUGHT"), ("customer:2", "product:10", "BOUGHT")]  # as node() draws it
    assert reply["node"]["ask"] == kg._ask("product", "Trochoid pump TP-50", reply["period"])  # one step = node's own


def test_a_combination_with_no_sales_says_so_and_is_not_an_error(wh):
    reply = kg.drill(["customer:3", "sales_person:5"])  # Berlin is handled by Rahul only
    assert reply["state"] == reply["node"]["path_state"] == "empty"
    assert reply["neighbours"] == [] and reply["groups"] == []
    assert reply["notes"][0].startswith(kg.EMPTY_TEXT)
    assert reply["node"]["amount"] == 0 and reply["node"]["last_invoice"] == ""


def test_the_fy_filter_counts_only_that_year_and_never_after_today(wh):
    old = kg.drill(["customer:1", "sales_person:5"], "2526")
    assert old["node"]["amount"] == 1500 and band(old, "product") == {"10": (1000, 10, 1), "20": (500, 5, 1)}
    assert old["period"]["label"] == "FY 2025-26"
    now = kg.drill(["customer:1", "sales_person:5"], "2627")
    hand = wh.one("SELECT SUM(f.net_taxable_value) FROM fact_invoice_lines f JOIN dim_calendar c ON "
                  "c.date_id = f.invoice_date_id WHERE f.customer_id = 1 AND f.sales_person_id = 5 AND "
                  "c.financial_year = '2627' AND f.invoice_date <= '2026-12-10'")[0][0]
    assert now["node"]["amount"] == hand == 300 - 200 + 50   # the 99,999 of 2027 is after today
    assert band(now, "product") == {"10": (100, 1, 1)}
    assert now["period"]["label"] == "FY 2026-27 so far"
    assert kg.drill(["customer:3", "sales_person:6"], "2526")["state"] == "empty"


def test_a_state_may_come_before_a_customer_and_a_sale_type_key_in_any_case(wh):
    reply = kg.drill(["state:Tamil Nadu", "sale_type:export"])
    assert reply["path"][1]["id"] == "sale_type:Export" and reply["node"]["amount"] == 300
    assert band(reply, "customer") == {"1": (300, 3, 1)}
    assert "state" not in reply["left"] and "sale_type" not in reply["left"]


def test_the_reply_is_kept_and_the_steps_are_read_once(wh):
    kg.drill(["customer:1", "sales_person:5"])
    before = len(wh.calls)
    kg.drill(["customer:1", "sales_person:5"])
    assert len(wh.calls) == before
    kg.drill(["customer:1", "sales_person:5", "category:Hydraulic motors"])
    infos = [sql for sql, _ in wh.calls[before:] if "FROM dim_customers WHERE customer_id = %s" in sql]
    assert infos == []  # the first steps' own rows are kept


# ------------------------------------------------------------------ a bad path
@pytest.mark.parametrize("steps, words", [
    ([], "Give the path"),
    (["customer:1", "customer:2"], "twice"),
    (["customer:1", "sales_person:5", "sales_person:6"], "twice"),
    (["customer:1", "state:Tamil Nadu"], "fixes its state"),
    (["product:10", "category:Trochoid pumps"], "fixes its category"),
    (["machine:1"], "Unknown node type"),
    (["customer"], "node id such as"),
    (["customer:abc"], "is a number"),
    (["document:product_catalogue.pdf#2", "customer:1"], "never a step of a longer path"),
    ([f"state:S{i}" for i in range(13)], "at most 12 steps"),  # 17-Dec: 12 (BOM steps); each type still once
])
def test_a_bad_path_is_400(signed_in, wh, steps, words):
    r = path_get(signed_in, *steps)
    assert r.status_code == 400
    assert words in r.json()["detail"]


def test_an_unknown_node_is_404_and_a_key_is_only_a_parameter(signed_in, wh):
    assert path_get(signed_in, "customer:999").status_code == 404
    assert path_get(signed_in, "customer:-1").status_code == 404
    r = path_get(signed_in, "customer:1", f"state:{INJECTION}")
    assert r.status_code == 400  # the state is fixed by the customer
    r = path_get(signed_in, f"category:{INJECTION}", "customer:1")
    assert r.status_code == 404
    assert "OR 1=1" not in "\n".join(sql for sql, _ in wh.calls)
    assert any(INJECTION in ps for _, ps in wh.calls)


def test_the_api_needs_a_sign_in_and_only_get_works(client, user, wh):
    assert path_get(client, "customer:1").status_code == 401
    client.force_login(user)
    assert api_post(client, "api_graph_path", {"step": ["customer:1"]}).status_code == 405
    r = path_get(client, "customer:1", "sales_person:5", fy="2526", limit="5")
    assert r.status_code == 200
    body = r.json()
    assert body["node"]["amount"] == 1500 and body["state"] == "open"
    assert set(body) >= {"node", "path", "period", "neighbours", "edges", "groups", "notes", "state", "left", "fixed"}
    assert path_get(client, "customer:1", fy="1999").status_code == 400
    assert path_get(client, "customer:1", limit="0").status_code == 400


def test_mysql_down_is_503(signed_in, wh, monkeypatch):
    def down(*_, **__):
        raise warehouse.WarehouseUnavailable("refused")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    assert path_get(signed_in, "customer:1").status_code == 503


# ------------------------------------------------------------------ Browse within the path ("See all")
def test_browse_within_a_path_lists_only_the_combination(signed_in, wh):
    r = api_get(signed_in, "api_graph_browse", data={"type": "product", "step": ["customer:1", "sales_person:5"]})
    body = r.json()
    assert r.status_code == 200
    assert [(i["id"], i["sales"]) for i in body["items"]] == [("product:10", 1100), ("product:20", 500)]
    assert [p["id"] for p in body["path"]] == ["customer:1", "sales_person:5"] and body["parent"]["id"] == "sales_person:5"
    assert body["total"] == 2
    # a category of the path narrows it; a type the path has or fixes cannot be listed
    narrow = kg.browse("product", steps=["customer:1", "sales_person:5", "category:Hydraulic motors"])
    assert [i["id"] for i in narrow["items"]] == ["product:20"]
    for kind, steps in (("customer", ["customer:1"]), ("state", ["customer:1"]), ("category", ["product:10"])):
        r = api_get(signed_in, "api_graph_browse", data={"type": kind, "step": steps})
        assert r.status_code == 400
    r = api_get(signed_in, "api_graph_browse", data={"type": "product", "parent": "customer:1", "step": ["customer:1"]})
    assert r.status_code == 400
    # the old parent still works as before
    old = api_get(signed_in, "api_graph_browse", data={"type": "product", "parent": "customer:1"}).json()
    assert [i["id"] for i in old["items"]] == ["product:10", "product:11", "product:20"] and old["path"] == []


# ------------------------------------------------------------------ the real data (skipped without MySQL)
def test_real_mysql_path_matches_a_hand_sql():
    """With the real read-only MySQL: the biggest customer -> its sales person: the products are only that pair's,
    each equal to a hand-written SUM; no type twice; the product ends the path."""
    try:
        warehouse.allowed_tables()
    except Exception as exc:
        pytest.skip(f"read-only MySQL not available: {exc}")
    kg.clear_cache()
    try:
        first = kg.drill(["customer:" + kg.browse("customer", limit=1)["items"][0]["id"].split(":")[1]])
        customer = first["node"]["key"]
        person = next(n for n in first["neighbours"] if n["type"] == "sales_person")["key"]
        pair = kg.drill([f"customer:{customer}", f"sales_person:{person}"])
        # 17-Dec: + the simulated RFQs of the pair (graph_lifecycle.py) when they are generated
        assert {n["type"] for n in pair["neighbours"]} <= {"product", "category", "sale_type", "rfq"}
        rows = warehouse.run_select_params(
            "SELECT f.product_id, SUM(f.net_taxable_value) FROM fact_invoice_lines f WHERE f.customer_id = %s AND "
            "f.sales_person_id = %s AND f.product_id <> -1 AND f.invoice_date <= CURDATE() GROUP BY f.product_id",
            [int(customer), int(person)], 50_000)["rows"]
        hand = {str(k): round(float(v), 2) for k, v in rows}
        for key, (amount, _, _) in band(pair, "product").items():
            assert hand[key] == pytest.approx(amount)
        assert next(g for g in pair["groups"] if g["type"] == "product")["total"] == len(hand)
        product = next(n for n in pair["neighbours"] if n["type"] == "product")["key"]
        end = kg.drill([f"customer:{customer}", f"sales_person:{person}", f"product:{product}"])
        assert end["node"]["amount"] == pytest.approx(hand[product]) and end["left"] == []  # no more sales bands
        # 17-Dec: a finished product with a simulated BOM is 'open' with its own makeup only, else it ends here
        # 17-Dec: + the simulated lifecycle bands of that exact pair (graph_lifecycle.py)
        assert end["state"] == ("open" if end["bom_left"] or end["lifecycle_left"] else "end")
        assert {g["band"] for g in end["groups"]} <= {"MADE_OF", "SUPPLIED_BY", "RFQS", "PLANNED_BUILDS", "SHIPPED",
                                                      "SERVICE", "WARRANTY"}
    finally:
        kg.clear_cache()
