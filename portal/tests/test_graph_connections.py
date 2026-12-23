"""Show connections of the Knowledge graph (GET /api/graph/node?connections=1, knowledge_graph._connections): a
product's customers, sales people and states with the amount of each link, the order of every group, the next page
of one group (band, offset), a customer's many products by category (23-Dec), the search over all connections (q: only ever a SQL parameter), and that the plain
node reply stays as it was. MySQL is faked; the last test reads the real read-only one (skipped without it).
Run with:  python -m pytest -q portal/tests/test_graph_connections.py
"""
import datetime
import re
from decimal import Decimal

import pytest

from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_knowledge_graph import PAGES, FakeMySQL, get, signed_in  # noqa: F401

pytestmark = pytest.mark.django_db

# (key, name, code, second line, net sales, quantity, invoices) of the lines of product 45, the biggest first
SOLD = {
    "customer": [(100 + i, f"Buyer {i:02d}", f"C{100 + i}", "Tamil Nadu", Decimal(1000 * (60 - i)), Decimal(5), 2)
                 for i in range(40)],
    "sales_person": [(4, "Priya Iyer", "", "", Decimal("900000"), Decimal(150), 60),
                     (5, "Rekha Pillai", "", "", Decimal("200000"), Decimal(50), 20)],
    "state": [("Tamil Nadu", "Tamil Nadu", "", "", Decimal("1100000"), Decimal(200), 80)],
    "category": [("Hydraulic motors", "Hydraulic motors", "", "", Decimal("1100000"), Decimal(200), 80)],
}


class ConnectionsMySQL(FakeMySQL):
    """The page / search query ('AS link') answered from SOLD by its LIKE, LIMIT and OFFSET parameters."""

    def rows(self, sql, params):
        if sql.startswith("SELECT SUM(f.net_taxable_value), SUM(f.net_quantity)") and "f.product_id = %s" in sql \
                and "f.sales_person_id <> -1" in sql:
            return [[Decimal("1100000"), Decimal(200), 80, 140, datetime.date(2026, 4, 3), datetime.date(2026, 11, 2),
                     40, 2, 1, 1, Decimal("500"), Decimal("0")]]
        if "AS edge" in sql and "f.product_id = %s" in sql:
            links = re.findall(r"SELECT '(\w+)' AS edge, '(\w+)' AS other", sql)
            return [[edge, other, k, name, sub, amount, qty, n] for edge, other in links
                    for k, name, _, sub, amount, qty, n in SOLD[other][:params[-1]]]
        if "AS link" in sql:
            rows, at = [], 0
            for part in sql.split(" UNION ALL "):
                edge, other = re.search(r"SELECT '(\w+)' AS link, '(\w+)' AS other", part).groups()
                mine = params[at:at + part.count("%s")]
                at += len(mine)
                likes = mine[1:1 + part.count("LIKE %s")]
                found = [row for row in SOLD[other]
                         if not likes or any(likes[0][1:-1].replace("\\", "").lower() in text.lower() for text in row[1:3])]
                rows += [[edge, other, k, name, sub, amount, qty, n, len(found)]
                         for k, name, _, sub, amount, qty, n in found[mine[-1]:mine[-1] + mine[-2]]]
            return rows
        return super().rows(sql, params)


@pytest.fixture
def mysql(monkeypatch):
    fake = ConnectionsMySQL()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: PAGES)
    from portal.tests.test_graph_bom import use_bom
    use_bom(monkeypatch)
    kg.clear_cache()
    yield fake
    kg.clear_cache()


def connections(client, kind="product", key="45", **params):
    return get(client, "api_graph_node", type=kind, id=key, connections="1", **params)


def link(body, node_id):
    return next(e for e in body["edges"] if node_id in (e["source"], e["target"]))


# ------------------------------------------------------------------ the groups
def test_a_product_has_its_sales_people_and_states_with_the_amount_of_the_link(signed_in, mysql):  # noqa: F811
    body = connections(signed_in).json()
    assert [(g["edge"], g["type"], g["shown"], g["total"]) for g in body["groups"]] == [
        ("BOUGHT", "customer", 25, 40), ("HANDLED_BY", "sales_person", 2, 2), ("IN_STATE", "state", 1, 1),
        ("IN_CATEGORY", "category", 1, 1), ("COVERED_BY", "document", 2, 2)]
    priya = link(body, "sales_person:4")
    assert (priya["source"], priya["amount"], priya["amount_text"], priya["invoices"]) == ("product:45", 900000.0, "9,00,000.00", 60)
    assert link(body, "state:Tamil Nadu")["amount"] == 1100000.0
    # the card's own total is another number: the two are never mixed
    assert next(n for n in body["neighbours"] if n["id"] == "sales_person:4")["amount"] == 180984185.5
    # the customers in order of what they bought of it
    amounts = [e["amount"] for e in body["edges"] if e["type"] == "BOUGHT"]
    assert len(amounts) == 25 and amounts == sorted(amounts, reverse=True)


def test_the_new_groups_use_the_sales_lines_and_rules_of_the_customers(signed_in, mysql):  # noqa: F811
    connections(signed_in)
    sql = next(sql for sql, _ in mysql.calls if "AS edge" in sql)
    parts = sql.split(" UNION ALL ")
    assert len(parts) == 4
    for part in parts:
        assert "SUM(f.net_taxable_value) AS amount" in part and "f.product_id = %s" in part
        assert "f.invoice_date <= CURDATE()" in part and "<> -1" in part


def test_the_plain_node_reply_stays_as_it_was(signed_in, mysql):  # noqa: F811
    body = get(signed_in, "api_graph_node", type="product", id="45").json()
    assert [g["edge"] for g in body["groups"]] == ["BOUGHT", "IN_CATEGORY", "COVERED_BY"]
    assert not [n for n in body["neighbours"] if n["type"] in ("sales_person", "state")]
    r = get(signed_in, "api_graph_node", type="product", id="45", q="buyer")
    assert r.status_code == 400 and "connections=1" in r.json()["detail"]


def test_groups_without_amounts_are_in_order_of_the_name():
    node = {"id": "item:X", "type": "item", "key": "X", "label": "X", "sub": ""}
    cards = [{"id": f"item:{n}", "type": "item", "key": n, "label": f"part {n}", "sub": ""} for n in ("10", "2", "1")]
    edges = [kg._edge("item:X", card["id"], "MADE_OF") for card in cards]
    reply = {"node": node, "neighbours": cards, "edges": edges,
             "groups": [{"edge": "MADE_OF", "band": "MADE_OF", "type": "item", "shown": 3, "total": 3}]}
    assert [n["key"] for n in kg._cut(reply, 25)["neighbours"]] == ["1", "2", "10"]
    second = kg._cut(reply, 1, "MADE_OF", 1)
    assert [n["key"] for n in second["neighbours"]] == ["2"] and second["groups"][0]["total"] == 3
    assert [n["key"] for n in kg._cut(reply, 25, q="PART 1")["neighbours"]] == ["1", "10"]
    edges[0]["amount"], edges[1]["amount"] = 5.0, 9.0      # with amounts: the biggest first, those without one last
    assert [n["key"] for n in kg._cut(reply, 25)["neighbours"]] == ["2", "10", "1"]


# ------------------------------------------------------------------ the next page of a group
def test_the_pages_of_a_group_reach_every_card_once(signed_in, mysql):  # noqa: F811
    first = connections(signed_in).json()
    more = connections(signed_in, band="customer", offset="25").json()
    assert more["groups"] == [{"edge": "BOUGHT", "type": "customer", "shown": 15, "total": 40}]
    ids = [n["id"] for n in first["neighbours"] if n["type"] == "customer"] + [n["id"] for n in more["neighbours"]]
    assert ids == [f"customer:{100 + i}" for i in range(40)]
    past = connections(signed_in, band="customer", offset="40").json()
    assert past["neighbours"] == [] and past["groups"][0]["shown"] == 0


@pytest.mark.parametrize("params, words", [
    ({"band": "supplier"}, "no such group"), ({"band": "customer; DROP"}, "no such group"), ({"offset": "25"}, "band"),
    ({"band": "customer", "offset": "-1"}, "offset"), ({"band": "customer", "offset": "x"}, "offset"),
    ({"band": "customer", "offset": "10001"}, "offset"), ({"limit": "51"}, "limit"), ({"q": "x" * 101}, "too long"),
])
def test_a_bad_parameter_is_a_400_before_any_sql(signed_in, mysql, params, words):  # noqa: F811
    r = connections(signed_in, **params)
    assert r.status_code == 400 and words in r.json()["detail"]
    assert mysql.calls == []


# ------------------------------------------------------------------ the search
def test_the_search_finds_a_connection_past_the_first_25_by_name_or_code(signed_in, mysql):  # noqa: F811
    for text in ("buyer 39", "c139"):
        body = connections(signed_in, q=text).json()
        assert [n["id"] for n in body["neighbours"]] == ["customer:139"]
        assert link(body, "customer:139")["amount"] == 21000.0
        assert body["groups"] == [{"edge": "BOUGHT", "type": "customer", "shown": 1, "total": 1}]
    body = connections(signed_in, q="buyer").json()                 # more than one page finds: how many there are
    assert body["groups"][0] == {"edge": "BOUGHT", "type": "customer", "shown": 25, "total": 40}


def test_the_search_is_over_every_group_and_the_document_pages(signed_in, mysql):  # noqa: F811
    assert [n["id"] for n in connections(signed_in, q="PRIYA").json()["neighbours"]] == ["sales_person:4"]
    assert [n["type"] for n in connections(signed_in, q="catalogue").json()["neighbours"]] == ["document"]
    nothing = connections(signed_in, q="nobody at all").json()
    assert nothing["neighbours"] == [] and nothing["groups"] == []


def test_the_typed_text_is_only_a_parameter_with_its_like_signs_escaped(signed_in, mysql):  # noqa: F811
    text = "50%_x' OR 1=1 --"
    assert connections(signed_in, q=text).status_code == 200
    sql, params = next(call for call in mysql.calls if "AS link" in call[0])
    assert "OR 1=1" not in sql and "%50\\%\\_x' OR 1=1 --%" in params


# ------------------------------------------------------------------ many products: by category (23-Dec)
# the products customer 3680 bought: (key, name, code, category, net sales, quantity, invoices), the biggest first; the
# Unknown product (-1) is one of its lines too, never a card
BOUGHT = [(500 + i, f"Pump {i:02d}", f"FG{500 + i}", ("Trochoid pumps", "Hydraulic motors", "GCI")[i % 3 if i < 30 else 0],
           Decimal(1000 * (50 - i)), Decimal(2), 1) for i in range(40)]
UNKNOWN_LINE = (-1, "Unknown", "", "Not classified", Decimal("7125.00"), Decimal(1), 1)


class CustomerMySQL(FakeMySQL):
    """Customer 3680 with `bought`: its first reply, its categories, the pages of its products (of one category)."""
    bought = BOUGHT

    def rows(self, sql, params):
        lines = [*self.bought, *([] if "f.product_id <> -1" in sql else [UNKNOWN_LINE])]
        if sql.startswith("SELECT SUM(f.net_taxable_value), SUM(f.net_quantity)") and "f.customer_id = %s" in sql:
            row = super().rows(sql, params)[0]
            return [[*row[:6], len(self.bought), *row[7:]]]
        if "AS products" in sql:
            assert params == [3680]
            groups = {}
            for _, _, _, category, amount, qty, n in lines:
                row = groups.setdefault(category, [category, 0, Decimal(0), Decimal(0), 0])
                row[1:] = [row[1] + 1, row[2] + amount, row[3] + qty, row[4] + n]
            assert "ORDER BY amount DESC" in sql
            return sorted(groups.values(), key=lambda row: -row[2])
        if "AS link" in sql and "'product' AS other" in sql:
            sql = next(part for part in sql.split(" UNION ALL ") if "'product' AS other" in part)
            like = params[1][1:-1].lower() if "LIKE %s" in sql else ""
            wanted = params[1 + sql.count("LIKE %s")] if "'Not classified') = %s" in sql else ""
            limit, offset = (params[-2:] if wanted or not like else params[3:5])
            found = [row for row in lines if like in row[1].lower() and wanted in ("", row[3])]
            return [["BOUGHT", "product", k, name, code, amount, qty, n, len(found)]
                    for k, name, code, _, amount, qty, n in found[offset:offset + limit]]
        if sql.startswith("SELECT p.product_id, COALESCE"):
            return [[row[0], row[3]] for row in self.bought if row[0] in params]
        return super().rows(sql, params)


@pytest.fixture
def customer(monkeypatch, mysql):
    fake = CustomerMySQL()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    kg.clear_cache()
    return fake


def bought(client, **params):
    return connections(client, kind="customer", key="3680", **params)


def test_many_products_come_with_their_categories_that_add_up_to_the_group(signed_in, customer):  # noqa: F811
    group = next(g for g in bought(signed_in).json()["groups"] if g["type"] == "product")
    categories = group["categories"]
    assert group["total"] == 40 and sum(c["products"] for c in categories) == 40
    assert sum(c["amount"] for c in categories) == float(sum(row[4] for row in BOUGHT))     # the Unknown one left out
    assert [c["key"] for c in categories] == ["Trochoid pumps", "Hydraulic motors", "GCI"]
    amounts = [c["amount"] for c in categories]
    assert amounts == sorted(amounts, reverse=True)
    assert categories[0]["products"] == 20 and categories[0]["amount_text"] == kg.indian(categories[0]["amount"])
    sql = next(sql for sql, _ in customer.calls if "AS products" in sql)
    assert "f.invoice_date <= CURDATE()" in sql and "f.product_id <> -1" in sql


def test_25_products_or_one_category_stay_plain_cards(signed_in, customer):  # noqa: F811
    for few in (BOUGHT[:25], [(*row[:3], "GCI", *row[4:]) for row in BOUGHT]):
        customer.bought = few
        kg.clear_cache()
        assert not [g for g in bought(signed_in).json()["groups"] if "categories" in g]
    customer.bought = BOUGHT[:26]
    kg.clear_cache()
    assert [g["type"] for g in bought(signed_in).json()["groups"] if "categories" in g] == ["product"]


def test_the_pages_within_a_category_reach_each_of_its_products_once(signed_in, customer):  # noqa: F811
    ids = []
    for offset in ("0", "15", "30"):
        body = bought(signed_in, band="product", category="Trochoid pumps", offset=offset, limit="15").json()
        ids += [n["id"] for n in body["neighbours"]]
        if body["neighbours"]:
            assert body["groups"] == [{"edge": "BOUGHT", "type": "product", "shown": len(body["neighbours"]), "total": 20}]
    assert ids == [f"product:{row[0]}" for row in BOUGHT if row[3] == "Trochoid pumps"]
    text = "x' OR 1=1 --"
    assert bought(signed_in, band="product", category=text).json()["neighbours"] == []
    sql, params = customer.calls[-1]
    assert "OR 1=1" not in sql and text in params                                           # only ever a parameter


def test_a_product_found_by_the_search_names_its_category(signed_in, customer):  # noqa: F811
    body = bought(signed_in, q="pump 31").json()
    assert [(n["id"], n["category"]) for n in body["neighbours"]] == [("product:531", "Trochoid pumps")]


@pytest.mark.parametrize("kind, key, params, words", [
    ("customer", "16", {"category": "GCI"}, "goes with the band"),
    ("customer", "16", {"category": "GCI", "band": "state"}, "goes with the band"),
    ("customer", "16", {"category": "x" * 101, "band": "product"}, "too long"),
    ("category", "GCI", {"category": "GCI", "band": "product"}, "more than one category"),
    ("supplier", "SUP01", {"category": "GCI"}, "goes with the band"),
])
def test_a_bad_category_is_a_400_before_any_sql(signed_in, mysql, kind, key, params, words):  # noqa: F811
    r = connections(signed_in, kind=kind, key=key, **params)
    assert r.status_code == 400 and words in r.json()["detail"]
    assert mysql.calls == []
    assert get(signed_in, "api_graph_node", type="customer", id="16", category="GCI").status_code == 400


def test_a_part_used_in_many_products_has_them_by_category_without_amounts(monkeypatch):
    cards = [{"id": f"product:{i}", "type": "product", "key": str(i), "label": f"Pump {i}", "sub": f"FG{i}"} for i in range(30)]
    maker = {"id": "supplier:S", "type": "supplier", "key": "S", "label": "Maker", "sub": ""}

    def whole(*_):
        return {"node": {"id": "item:X", "type": "item", "key": "X", "label": "X", "sub": ""},
                "neighbours": [dict(c) for c in cards] + [maker],
                "edges": [kg._edge("item:X", c["id"], "USED_IN") for c in cards] + [kg._edge("item:X", "supplier:S", "SUPPLIED_BY")],
                "groups": [{"edge": "USED_IN", "band": "USED_IN", "type": "product", "shown": 30, "total": 30},
                           {"edge": "SUPPLIED_BY", "band": "SUPPLIED_BY", "type": "supplier", "shown": 1, "total": 1}]}
    monkeypatch.setattr(kg, "drill", whole)
    monkeypatch.setattr(kg, "_rows", lambda sql, params, most: [[k, "GCI" if k < 10 else "Trochoid pumps"] for k in params])
    group, other = kg.node("item", "X", connections=True)["groups"]
    assert [(c["key"], c["products"], c["amount"]) for c in group["categories"]] == [("Trochoid pumps", 20, None), ("GCI", 10, None)]
    assert "categories" not in other
    first = kg.node("item", "X", connections=True, limit="15", band="USED_IN", category="Trochoid pumps")
    second = kg.node("item", "X", connections=True, limit="15", band="USED_IN", category="Trochoid pumps", offset="15")
    ids = [n["id"] for n in first["neighbours"] + second["neighbours"]]
    assert ids == [f"product:{i}" for i in range(10, 30)] and first["groups"][0]["total"] == 20
    assert [n["category"] for n in kg.node("item", "X", connections=True, q="pump 3")["neighbours"]] == ["GCI"]
    with pytest.raises(kg.BadRequest):
        kg.node("item", "X", connections=True, band="SUPPLIED_BY", category="GCI")


# ------------------------------------------------------------------ the real data (skipped without MySQL)
def test_real_mysql_the_groups_of_a_product_add_up(client, user):
    """A product's customers and its states are the same lines (both without the Unknown customer), its sales people
    are all its lines: each group's links add up to the product's net sales less its Unknown rows."""
    try:
        warehouse.allowed_tables()
    except Exception as exc:
        pytest.skip(f"read-only MySQL not available: {exc}")
    kg.clear_cache()
    client.force_login(user)
    key = warehouse.run_select_params("SELECT product_id FROM dim_products WHERE product_code = %s", ["FG01429"])["rows"][0][0]
    body = connections(client, key=str(key), limit="50").json()
    assert all(g["shown"] == g["total"] for g in body["groups"])
    unknown = warehouse.run_select_params(
        "SELECT SUM(CASE WHEN customer_id = -1 THEN net_taxable_value ELSE 0 END), "
        "SUM(CASE WHEN sales_person_id = -1 THEN net_taxable_value ELSE 0 END) FROM fact_invoice_lines "
        "WHERE product_id = %s AND invoice_date <= CURDATE()", [key])["rows"][0]
    total = {kind: sum(e["amount"] for e in body["edges"] if e["type"] == kind) for kind in ("BOUGHT", "IN_STATE", "HANDLED_BY")}
    assert total["BOUGHT"] == pytest.approx(total["IN_STATE"], abs=0.05)
    assert total["BOUGHT"] + float(unknown[0]) == pytest.approx(body["node"]["amount"], abs=0.05)
    assert total["HANDLED_BY"] + float(unknown[1]) == pytest.approx(body["node"]["amount"], abs=0.05)
    kg.clear_cache()


def test_real_mysql_the_categories_add_up_to_the_products_of_a_customer(client, user):
    try:
        warehouse.allowed_tables()
    except Exception as exc:
        pytest.skip(f"read-only MySQL not available: {exc}")
    kg.clear_cache()
    key, products, amount = warehouse.run_select_params(
        "SELECT customer_id, COUNT(DISTINCT product_id) AS products, SUM(net_taxable_value) FROM fact_invoice_lines "
        "WHERE customer_id <> -1 AND product_id <> -1 AND invoice_date <= CURDATE() GROUP BY customer_id "
        "ORDER BY products DESC, customer_id LIMIT 1", [])["rows"][0]
    client.force_login(user)
    group = next(g for g in connections(client, "customer", str(key)).json()["groups"] if g["type"] == "product")
    assert group["total"] == products == sum(c["products"] for c in group["categories"])
    assert sum(c["amount"] for c in group["categories"]) == pytest.approx(float(amount), abs=0.05)
    first = group["categories"][0]
    page = connections(client, "customer", str(key), band="product", category=first["key"]).json()
    assert page["groups"][0]["total"] == first["products"]
    kg.clear_cache()
