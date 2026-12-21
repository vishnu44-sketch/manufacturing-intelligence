"""The Knowledge graph's Browse start page (09-Dec): /api/graph/types and /api/graph/browse (knowledge_graph.py
browse_types / browse) - sign-in, GET only, the reply shapes, the order of the types, a list by net sales with its
pages, the name filter (q) and the parent node only ever as SQL parameters, the allowed parent pairs, 400 / 404 /
503, and the Unknown (-1) rows left out.
MySQL is faked here (warehouse.run_select_params answers by the SQL it gets); the last test uses the real read-only
MySQL and is skipped without it. No AI call anywhere.
Run with:  python -m pytest -q portal/tests/test_graph_browse.py
"""
import datetime
from decimal import Decimal

import pytest

from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 12, 9)
INJECTION = "x' OR 1=1 --"
# the rows of each list as MySQL gives them (biggest net sales first): k, label, its second-line columns, amount, invoices
LISTS = {
    "customer": [[100 + i, f"Customer {i:02d}", "Tamil Nadu" if i % 2 else "Germany", Decimal(1_000_000 * (30 - i)), 30 - i]
                 for i in range(30)],
    "product": [[45, "Hydraulic motor HM-346-1B", "FG00045", "Hydraulic motors", Decimal("32800000.00"), 120],
                [46, "Trochoid pump TP-120", "FG00046", "Trochoid pumps", Decimal("950.00"), 1]],
    "category": [["Hydraulic motors", "Hydraulic motors", 577, Decimal("123456789.00"), 900],
                 ["GCI", "GCI", 1, Decimal("-5000.00"), 0]],
    "sales_person": [[5, "Rekha Pillai", 12, Decimal("2500000.00"), 40]],
    "state": [["Tamil Nadu", "Tamil Nadu", 2, Decimal("150000.00"), 4]],
    "sale_type": [["Domestic", "Domestic", 3304, Decimal("10270000000.00"), 25394]],
}


class FakeMySQL:
    """Answers each fixed query of the Browse page by its words and keeps every (sql, params) it was given."""

    def __init__(self):
        self.calls = []
        self.down = False

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if self.down:
            raise warehouse.WarehouseUnavailable("Cannot connect to MySQL as ai_reader: (2003) refused")
        return {"columns": [], "rows": self.rows(sql, list(params)), "truncated": False}

    def rows(self, sql, params):
        if "FROM dim_calendar WHERE financial_year" in sql:
            years = {"2627": (datetime.date(2026, 4, 1), datetime.date(2027, 3, 31)),
                     "2526": (datetime.date(2025, 4, 1), datetime.date(2026, 3, 31))}
            start, end = years.get(params[0], (None, None))
            return [[start, end, TODAY if start else None]]
        if sql.startswith("SELECT MIN(invoice_date), CURDATE()"):
            return [[datetime.date(2024, 4, 2), TODAY]]
        if "WHERE 1 = 1" in sql:  # browse_types: count and sales of each type in one row
            return [[4074, Decimal("12929959881.94"), 3972, Decimal("12929896105.44"), 7, Decimal("12929896105.44"),
                     30, Decimal("12930535535.94"), 19, Decimal("12929959881.94"), 3, Decimal("12942094215.44")]]
        if "COUNT(*) OVER ()" in sql:  # one list
            kind = next(k for k in kg.BROWSE_TYPES if sql.startswith(f"SELECT {kg.BROWSE[k][0]} AS k"))
            rows = [list(row) for row in LISTS[kind]]
            typed = [p for p in params if isinstance(p, str) and p.startswith("%") and p.endswith("%")]
            if typed:  # the name filter (LIKE '%text%', any case)
                needle = typed[0][1:-1].replace("\\%", "%").replace("\\_", "_").lower()
                rows = [row for row in rows if needle in str(row[1]).lower()]
            total = len(rows)
            if sql.endswith("LIMIT %s OFFSET %s"):
                limit, offset = params[-2], params[-1]
                rows = rows[offset:offset + limit]
            return [[*row, total] for row in rows]
        if sql.startswith("SELECT COUNT(DISTINCT"):  # how many, for a page past the end
            return [[len(LISTS["customer"])]]
        if "FROM dim_customers WHERE customer_id = %s" in sql:  # a parent's own row
            return [["Aurora Hydraulics Private Limited", "Chennai, Tamil Nadu", "Local Customer"]] if params[0] == 16 else []
        if "FROM dim_products p WHERE p.product_id = %s" in sql:
            return [["Hydraulic motor HM-346-1B", "FG00045", "Hydraulic motors"]] if params[0] == 45 else []
        if "FROM dim_products p WHERE p.product_id <> -1 AND" in sql:
            return [["Hydraulic motors", 577]] if params[0] == "Hydraulic motors" else []
        if "FROM dim_sales_people WHERE sales_person_id = %s" in sql:
            return [["Rekha Pillai", "Area Sales Executive"]] if params[0] == 5 else []
        if "FROM dim_customers cu WHERE cu.customer_id <> -1 AND" in sql:
            return [["Tamil Nadu", 475, 0]] if params[0] == "Tamil Nadu" else []
        raise AssertionError(f"unexpected SQL in the test: {sql[:120]}")


@pytest.fixture
def mysql(monkeypatch):
    fake = FakeMySQL()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    from portal.tests.test_graph_bom import use_bom
    use_bom(monkeypatch)  # 17-Dec: a generated but empty BOM - the simulated BOM is tested in test_graph_bom.py
    kg.clear_cache()
    yield fake
    kg.clear_cache()


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def get(client, name, **params):
    return api_get(client, name, data=params)


def lists(fake):
    """The list queries (not the period, nor a parent's own row)."""
    return [(sql, ps) for sql, ps in fake.calls if "COUNT(*) OVER ()" in sql]


def ids(body):
    return [item["id"] for item in body["items"]]


# ------------------------------------------------------------------ sign-in, methods, errors
@pytest.mark.parametrize("name", ["api_graph_types", "api_graph_browse"])
def test_a_stranger_must_sign_in_and_only_get_works(client, user, mysql, name):
    assert get(client, name, type="customer").status_code == 401
    client.force_login(user)
    r = api_post(client, name, {"type": "customer"})
    assert r.status_code == 405 and r.json()["detail"] == "Use GET here."
    assert mysql.calls == []


@pytest.mark.parametrize("name", ["api_graph_types", "api_graph_browse"])
def test_mysql_down_is_a_friendly_503(signed_in, mysql, name):
    mysql.down = True
    r = get(signed_in, name, type="customer")
    assert r.status_code == 503 and r.json()["detail"] == kg.MYSQL_DOWN and "ai_reader" not in r.content.decode()


# ------------------------------------------------------------------ the types of the start page
def test_types_reply_shape_and_order(signed_in, mysql):
    body = get(signed_in, "api_graph_types", fy="2627").json()
    assert set(body) == {"period", "types"}
    assert body["period"]["fy"] == "2627" and body["period"]["label"] == "FY 2026-27 so far"
    assert [t["type"] for t in body["types"]] == ["customer", "product", "category", "sales_person", "state",
                                                  "sale_type"]                       # never document
    assert [t["name"] for t in body["types"]] == ["Customers", "Products", "Categories", "Sales people",
                                                  "States / countries", "Sale types"]
    first = body["types"][0]
    assert set(first) == {"type", "name", "count", "sales", "sales_text"}
    assert first["count"] == 4074 and first["sales"] == 12929959881.94 and first["sales_text"] == "INR 1,293 Cr"
    sql, params = next((s, p) for s, p in mysql.calls if "WHERE 1 = 1" in s)
    for keep in ("f.customer_id <> -1", "f.product_id <> -1", "f.sales_person_id <> -1"):
        assert keep in sql                                                            # the Unknown rows left out
    assert "SUM(" in sql and "net_taxable_value" in sql and "f.invoice_date <= CURDATE()" in sql
    assert "c.financial_year = %s" in sql and params == ("2627",)


def test_types_are_kept_a_while(signed_in, mysql):
    get(signed_in, "api_graph_types")
    get(signed_in, "api_graph_types")
    assert sum(1 for sql, _ in mysql.calls if "WHERE 1 = 1" in sql) == 1


def test_types_bad_fy_is_a_400(signed_in, mysql):
    r = get(signed_in, "api_graph_types", fy="2099")
    assert r.status_code == 400 and "financial year" in r.json()["detail"]
    assert mysql.calls == []


def test_short_inr():
    assert kg.short_inr(123456789) == "INR 12.3 Cr"
    assert kg.short_inr(3280000) == "INR 32.8 L"
    assert kg.short_inr(12500) == "INR 12.5 K"
    assert kg.short_inr(950) == "INR 950"
    assert kg.short_inr(12929959881.94) == "INR 1,293 Cr"
    assert kg.short_inr(-5000) == "INR -5 K" and kg.short_inr(None) == "INR 0" and kg.short_inr(10 ** 7) == "INR 1 Cr"


# ------------------------------------------------------------------ one list
def test_browse_reply_shape_by_net_sales(signed_in, mysql):
    body = get(signed_in, "api_graph_browse", type="customer", fy="2627").json()
    assert set(body) == {"type", "name", "total", "offset", "limit", "parent", "path", "period", "items"}  # 10-Dec: path
    assert (body["type"], body["name"], body["total"], body["offset"], body["limit"], body["parent"]) == (
        "customer", "Customers", 30, 0, 24, None)
    assert body["period"]["label"] == "FY 2026-27 so far"
    assert len(body["items"]) == 24 and ids(body)[:2] == ["customer:100", "customer:101"]
    first = body["items"][0]
    assert first == {"id": "customer:100", "type": "customer", "label": "Customer 00", "sub": "Germany",
                     "sales": 30000000.0, "sales_text": "INR 3 Cr", "invoices": 30}
    sales = [item["sales"] for item in body["items"]]
    assert sales == sorted(sales, reverse=True)
    (sql, params), = lists(mysql)
    assert "ORDER BY amount DESC, label, k" in sql and "SUM(f.net_taxable_value) AS amount" in sql
    assert "f.customer_id <> -1" in sql and "f.invoice_date <= CURDATE()" in sql and params == ("2627",)


def test_the_whole_list_is_read_once_and_paged(signed_in, mysql):
    page1 = get(signed_in, "api_graph_browse", type="customer", limit="10").json()
    page2 = get(signed_in, "api_graph_browse", type="customer", limit="10", offset="10").json()
    page4 = get(signed_in, "api_graph_browse", type="customer", limit="10", offset="30").json()
    assert ids(page1) == [f"customer:{100 + i}" for i in range(10)]
    assert ids(page2) == [f"customer:{110 + i}" for i in range(10)]
    assert page4["items"] == [] and page4["total"] == 30 and page4["offset"] == 30
    assert len(lists(mysql)) == 1                                          # one grouped query, kept a while
    get(signed_in, "api_graph_browse", type="customer", fy="2627")
    assert len(lists(mysql)) == 2                                          # another period is another list


@pytest.mark.parametrize("kind, sub", [
    ("customer", "Germany"), ("product", "FG00045 · Hydraulic motors"), ("category", "577 products"),
    ("sales_person", "12 customers"), ("state", "2 customers"), ("sale_type", "3,304 customers")])
def test_the_second_line_of_each_type(signed_in, mysql, kind, sub):
    body = get(signed_in, "api_graph_browse", type=kind).json()
    assert body["items"][0]["sub"] == sub and body["items"][0]["type"] == kind
    assert body["name"] == kg.BROWSE_NAMES[kind]


def test_one_counted_is_singular_and_a_negative_amount_stays(signed_in, mysql):
    gci = get(signed_in, "api_graph_browse", type="category").json()["items"][1]
    assert gci["sub"] == "1 product" and gci["sales"] == -5000.0 and gci["sales_text"] == "INR -5 K"


def test_the_unknown_rows_are_left_out_of_every_list(signed_in, mysql):
    for kind in kg.BROWSE_TYPES:
        get(signed_in, "api_graph_browse", type=kind)
    keeps = {"customer": "f.customer_id <> -1", "product": "f.product_id <> -1", "category": "f.product_id <> -1",
             "sales_person": "f.sales_person_id <> -1", "state": "f.customer_id <> -1",
             "sale_type": "f.sale_type IS NOT NULL"}
    for (sql, _), kind in zip(lists(mysql), kg.BROWSE_TYPES):
        assert keeps[kind] in sql


@pytest.mark.parametrize("params, words", [
    ({"type": "document"}, "Unknown node type"), ({"type": ""}, "Unknown node type"),
    ({"type": "customer", "limit": "0"}, "limit must be between 1 and 48"),
    ({"type": "customer", "limit": "49"}, "limit must be between 1 and 48"),
    ({"type": "customer", "limit": INJECTION}, "limit must be a whole number"),
    ({"type": "customer", "offset": "-1"}, "offset must be between 0 and 10000"),
    ({"type": "customer", "offset": "10001"}, "offset must be between 0 and 10000"),
    ({"type": "customer", "offset": "1.5"}, "offset must be a whole number"),
    ({"type": "customer", "fy": "26-27"}, "financial year"),
])
def test_a_bad_value_is_a_400_before_any_sql(signed_in, mysql, params, words):
    r = get(signed_in, "api_graph_browse", **params)
    assert r.status_code == 400 and words in r.json()["detail"]
    assert mysql.calls == []


def test_limit_48_and_offset_10000_are_allowed(signed_in, mysql):
    assert len(get(signed_in, "api_graph_browse", type="customer", limit="48").json()["items"]) == 30
    body = get(signed_in, "api_graph_browse", type="customer", offset="10000").json()
    assert body["items"] == [] and body["total"] == 30


# ------------------------------------------------------------------ the name filter
def test_q_filters_by_name_only_as_a_like_parameter(signed_in, mysql):
    body = get(signed_in, "api_graph_browse", type="customer", q="  customer 1 ").json()
    assert body["total"] == 10 and ids(body)[0] == "customer:110"
    (sql, params), = lists(mysql)
    assert "cu.customer_name LIKE %s" in sql and sql.endswith("LIMIT %s OFFSET %s")
    assert params == ("%customer 1%", 24, 0)


def test_q_injection_and_like_signs_stay_plain_text(signed_in, mysql):
    body = get(signed_in, "api_graph_browse", type="product", q=INJECTION).json()
    assert body["items"] == [] and body["total"] == 0
    get(signed_in, "api_graph_browse", type="category", q="50%_x")
    every_sql = "\n".join(sql for sql, _ in mysql.calls)
    assert "OR 1=1" not in every_sql and "50%" not in every_sql
    params = [p for _, ps in mysql.calls for p in ps]
    assert f"%{INJECTION}%" in params and "%50\\%\\_x%" in params
    product_sql = lists(mysql)[0][0]
    assert "(p.product_description LIKE %s OR p.product_code LIKE %s)" in product_sql   # the code too


def test_an_empty_q_is_no_filter_and_a_long_one_is_cut(signed_in, mysql):
    get(signed_in, "api_graph_browse", type="customer", q="   ")
    assert "LIKE" not in lists(mysql)[0][0]
    get(signed_in, "api_graph_browse", type="customer", q="a" * 300)
    assert lists(mysql)[1][1][0] == "%" + "a" * kg.MAX_SEARCH_CHARS + "%"


def test_a_filtered_page_past_the_end_still_counts(signed_in, mysql):
    body = get(signed_in, "api_graph_browse", type="customer", q="customer", offset="40").json()
    assert body["items"] == [] and body["total"] == 30
    count_sql, count_params = mysql.calls[-1]
    assert count_sql.startswith("SELECT COUNT(DISTINCT f.customer_id)") and count_params == ("%customer%",)


# ------------------------------------------------------------------ within a parent node
@pytest.mark.parametrize("kind, parent, filter_sql, key, label", [
    ("product", "category:Hydraulic motors", "= %s AND f.product_id <> -1", "Hydraulic motors", "Hydraulic motors"),
    ("product", "customer:16", "f.customer_id = %s", 16, "Aurora Hydraulics Private Limited"),
    ("customer", "product:45", "f.product_id = %s", 45, "Hydraulic motor HM-346-1B"),
    ("customer", "sales_person:5", "f.sales_person_id = %s", 5, "Rekha Pillai"),
    ("customer", "state:Tamil Nadu", "COALESCE(cu.state, cu.country, 'Unknown') = %s", "Tamil Nadu", "Tamil Nadu"),
    ("customer", "sale_type:export", "f.sale_type = %s", "Export", "Export"),
])
def test_the_allowed_parent_pairs(signed_in, mysql, kind, parent, filter_sql, key, label):
    body = get(signed_in, "api_graph_browse", type=kind, parent=parent).json()
    parent_id = f"{parent.split(':')[0]}:{key}"
    assert body["parent"] == {"id": parent_id, "type": parent.split(":")[0], "label": label}
    assert body["items"]
    (sql, params), = lists(mysql)
    assert filter_sql in sql and params[0] == key                    # the pair's own lines: its sales
    assert sql.endswith("LIMIT %s OFFSET %s") and params[-2:] == (24, 0)


def test_a_parent_and_q_together(signed_in, mysql):
    get(signed_in, "api_graph_browse", type="customer", parent="product:45", q="cust", offset="24", limit="5")
    (sql, params), = lists(mysql)
    assert "f.product_id = %s" in sql and "cu.customer_name LIKE %s" in sql
    assert params == (45, "%cust%", 5, 24)


@pytest.mark.parametrize("kind, parent", [
    ("customer", "category:Hydraulic motors"), ("customer", "customer:16"), ("product", "sales_person:5"),
    ("product", "state:Tamil Nadu"), ("category", "product:45"), ("state", "customer:16"),
    ("sales_person", "customer:16"), ("sale_type", "customer:16"), ("customer", "document:product_catalogue.pdf#2"),
])
def test_a_pair_not_allowed_is_a_400(signed_in, mysql, kind, parent):
    r = get(signed_in, "api_graph_browse", type=kind, parent=parent)
    assert r.status_code == 400 and "cannot be listed within" in r.json()["detail"]
    assert mysql.calls == []


@pytest.mark.parametrize("parent, words", [
    ("invoice:7", "Unknown node type"), ("Hydraulic motors", "parent is a node id"),
    ("customer:abc", "id is a number"), (f"customer:{INJECTION}", "id is a number")])
def test_a_bad_parent_id_is_a_400(signed_in, mysql, parent, words):
    r = get(signed_in, "api_graph_browse", type="product", parent=parent)
    assert r.status_code == 400 and words in r.json()["detail"]
    assert mysql.calls == []


@pytest.mark.parametrize("kind, parent", [
    ("product", "category:No such category"), ("product", "customer:999"), ("customer", "product:999"),
    ("customer", "sales_person:999"), ("customer", "state:Atlantis"), ("customer", "sale_type:Barter"),
    ("customer", "product:-1"), ("product", "customer:-1"), ("customer", "sales_person:-1"),
])
def test_an_unknown_parent_is_a_404(signed_in, mysql, kind, parent):
    r = get(signed_in, "api_graph_browse", type=kind, parent=parent)
    assert r.status_code == 404
    assert lists(mysql) == []                                        # no list is read for it


def test_a_parent_name_is_only_a_parameter(signed_in, mysql):
    r = get(signed_in, "api_graph_browse", type="customer", parent=f"state:{INJECTION}")
    assert r.status_code == 404
    assert "OR 1=1" not in "\n".join(sql for sql, _ in mysql.calls)
    assert any(INJECTION in ps for _, ps in mysql.calls)


# ------------------------------------------------------------------ the real data (skipped without MySQL)
def test_real_mysql_types_and_lists(client, user):
    """With the real read-only MySQL: the type counts are the list totals, lists come by falling net sales with
    stable pages, the pairs open, the injection text finds nothing and no Unknown row is an item."""
    try:
        warehouse.allowed_tables()
    except Exception as exc:
        pytest.skip(f"read-only MySQL not available: {exc}")
    kg.clear_cache()
    client.force_login(user)
    try:
        types = get(client, "api_graph_types").json()["types"]
        for entry in types:
            body = get(client, "api_graph_browse", type=entry["type"], limit="48").json()
            assert body["total"] == entry["count"]
            sales = [item["sales"] for item in body["items"]]
            assert sales == sorted(sales, reverse=True)
            assert not any(item["id"].endswith(":-1") for item in body["items"])
        first = get(client, "api_graph_browse", type="customer", limit="10").json()
        second = get(client, "api_graph_browse", type="customer", limit="10", offset="10").json()
        assert not set(ids(first)) & set(ids(second)) and first["items"][-1]["sales"] >= second["items"][0]["sales"]
        best = first["items"][0]["id"]
        bought = get(client, "api_graph_browse", type="product", parent=best).json()
        assert bought["parent"]["id"] == best and bought["items"]
        product = bought["items"][0]["id"]
        buyers = get(client, "api_graph_browse", type="customer", parent=product, limit="48").json()
        assert best in ids(buyers) or buyers["total"] > 48
        assert get(client, "api_graph_browse", type="customer", q=INJECTION).json()["total"] == 0
        assert get(client, "api_graph_browse", type="customer", parent="customer:-1").status_code == 400
        assert get(client, "api_graph_browse", type="product", parent="customer:-1").status_code == 404
    finally:
        kg.clear_cache()
