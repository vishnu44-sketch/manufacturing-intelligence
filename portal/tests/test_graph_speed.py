"""24-Dec: the Knowledge graph answers a click faster with the SAME reply - what was added for it:
- warehouse.one_connection(): the reads of one graph reply share one read-only connection, each read still set
  READ ONLY and time-limited first;
- Show connections (knowledge_graph._connections) is kept CONNECTIONS_SECONDS per card, period, limit, group, page
  and category (hit, expiry, bound, key separation, a refused call and a typed search never kept);
- the guided chain (graph_guided._walk) keeps the steps it checked, so step N reads only its own step;
- the totals / links / categories of a card and the small totals join only the tables they use (the same lines).
MySQL is faked (test_knowledge_graph / test_graph_connections / test_graph_guided's fakes); the last test reads the
real read-only one (skipped without it). No AI call.
Run with:  python -m pytest -q portal/tests/test_graph_speed.py
"""
import threading

import pymysql
import pytest

from portal import graph_bom, graph_guided, graph_lifecycle
from portal import knowledge_graph as kg
from portal.rag import warehouse
from portal.tests.test_graph_bom import (HEADERS, ITEMS, LINES, PLANNING, PRODUCT_IDS, SUBCONTRACTORS, SUPPLIERS,
                                         fake_bom, use_bom)
from portal.tests.test_graph_connections import connections, mysql  # noqa: F401
from portal.tests.test_graph_guided import ALL, CHAIN, guided_warehouse
from portal.tests.test_knowledge_graph import FakeConnection, FakeCursor, get, signed_in  # noqa: F401

pytestmark = pytest.mark.django_db

READ_ONLY = [("SET SESSION TRANSACTION READ ONLY", None),
             (f"SET SESSION MAX_EXECUTION_TIME = {warehouse.TIME_LIMIT_MS}", None)]


# ------------------------------------------------------------------ one connection for the reads of one reply
class Cursor(FakeCursor):
    def execute(self, sql, params=None):
        if self.conn.gone:
            raise pymysql.err.OperationalError(2006, "MySQL server has gone away")
        super().execute(sql, params)
        if "broken" in sql:
            raise pymysql.err.ProgrammingError(1064, "You have an error in your SQL syntax")

    def close(self):
        pass


class Connection(FakeConnection):
    gone = False

    def cursor(self):
        return Cursor(self)


@pytest.fixture
def made(monkeypatch):
    found = []
    monkeypatch.setattr(warehouse, "connect", lambda: found.append(Connection()) or found[-1])
    return found


def test_the_reads_of_one_block_share_one_read_only_connection(made):
    with warehouse.one_connection():
        first = warehouse.run_select_params("SELECT 1 WHERE 1 = %s", [1], max_rows=3)
        assert len(made) == 1 and not made[0].closed                     # kept open for the next read
        second = warehouse.run_select("SELECT 2", max_rows=3)
        with warehouse.one_connection():                                 # a block inside a block: the same one
            warehouse.run_select("SELECT 3")
        assert len(made) == 1 and not made[0].closed
    assert made[0].closed and len(made) == 1                             # closed when the block ends
    # EVERY query is set READ ONLY and time-limited first, exactly as without the block
    assert made[0].executed == [*READ_ONLY, ("SELECT 1 WHERE 1 = %s", (1,)), *READ_ONLY, ("SELECT 2", None),
                                *READ_ONLY, ("SELECT 3", None)]
    assert first == second == {"columns": ["name"], "rows": [["row"]] * 3, "truncated": True}
    warehouse.run_select("SELECT 4")                                     # after the block: a connection per query again
    warehouse.run_select("SELECT 5")
    assert len(made) == 3 and all(conn.closed for conn in made)


def test_a_refused_query_closes_the_shared_connection_and_the_next_read_opens_a_new_one(made):
    with warehouse.one_connection():
        warehouse.run_select("SELECT 1")
        with pytest.raises(warehouse.QueryError, match="1064"):
            warehouse.run_select("SELECT broken")
        assert len(made) == 1 and made[0].closed
        warehouse.run_select("SELECT 2")
        assert len(made) == 2 and made[1].executed == [*READ_ONLY, ("SELECT 2", None)]
    assert made[1].closed


def test_a_kept_connection_that_went_away_is_replaced(made):
    with warehouse.one_connection():
        warehouse.run_select("SELECT 1")
        made[0].gone = True
        assert warehouse.run_select("SELECT 2", max_rows=1)["rows"] == [["row"]]
        assert len(made) == 2 and made[0].closed and made[1].executed == [*READ_ONLY, ("SELECT 2", None)]
    assert made[1].closed


def test_another_thread_never_uses_the_block_of_this_one(made):
    with warehouse.one_connection():
        warehouse.run_select("SELECT 1")
        other = threading.Thread(target=lambda: warehouse.run_select("SELECT 2"))
        other.start()
        other.join()
        assert len(made) == 2 and made[1].closed and not made[0].closed  # its own connection, closed at once
    assert made[0].closed


def test_mysql_down_inside_a_block_is_said_as_before(monkeypatch):
    def down():
        raise warehouse.WarehouseUnavailable("Cannot connect to MySQL as ai_reader: (2003) refused")
    monkeypatch.setattr(warehouse, "connect", down)
    with warehouse.one_connection():
        with pytest.raises(warehouse.WarehouseUnavailable):
            warehouse.run_select("SELECT 1")
    assert not warehouse._shared.on and warehouse._shared.conn is None


def test_a_graph_reply_reads_inside_one_block(signed_in, mysql, monkeypatch):  # noqa: F811
    inside = []
    real = mysql.rows
    monkeypatch.setattr(mysql, "rows", lambda sql, params: inside.append(warehouse._shared.on) or real(sql, params))
    assert connections(signed_in).status_code == 200
    assert inside and all(inside) and not warehouse._shared.on


# ------------------------------------------------------------------ _cached with a shorter life
@pytest.fixture
def clock(monkeypatch):
    kg.clear_cache()
    now = {"now": 50_000.0}
    monkeypatch.setattr(kg.time, "monotonic", lambda: now["now"])
    yield now
    kg.clear_cache()


def test_a_shorter_life_ends_sooner_and_is_never_longer_than_the_cache(clock):
    reads = []

    def read(key, seconds):
        return kg._cached(key, lambda: reads.append(key) or len(reads), seconds)
    assert read(("short",), 300) == 1 and read(("long",), None) == 2
    clock["now"] += 299
    assert read(("short",), 300) == 1 and read(("long",), None) == 2 and len(reads) == 2      # both kept
    clock["now"] += 2
    assert read(("short",), 300) == 3 and read(("long",), None) == 2                          # only the short one read again
    assert read(("never longer",), 10 * kg.CACHE_SECONDS) == 4
    clock["now"] += kg.CACHE_SECONDS + 1
    assert read(("never longer",), 10 * kg.CACHE_SECONDS) == 5


# ------------------------------------------------------------------ Show connections is kept
def test_the_same_connections_again_read_nothing_and_give_the_same_reply(signed_in, mysql, clock):  # noqa: F811
    first = connections(signed_in).json()
    calls = len(mysql.calls)
    assert calls and connections(signed_in).json() == first and len(mysql.calls) == calls
    clock["now"] += kg.CONNECTIONS_SECONDS - 1
    assert connections(signed_in).json() == first and len(mysql.calls) == calls
    clock["now"] += 2                                                    # past its life: read again, the same reply
    assert connections(signed_in).json() == first and len(mysql.calls) > calls
    calls = len(mysql.calls)
    kg.clear_cache()                                                     # a new data load / a test: forgotten
    assert connections(signed_in).json() == first and len(mysql.calls) > calls


def test_what_changes_the_reply_is_kept_apart(signed_in, mysql, clock):  # noqa: F811
    asked = [{}, {"limit": "10"}, {"fy": "2627"}, {"band": "customer", "offset": "25"}, {"band": "customer"},
             {"band": "customer", "offset": "25", "limit": "10"}]
    replies = []
    for params in asked:
        calls = len(mysql.calls)
        replies.append(connections(signed_in, **params).json())
        assert len(mysql.calls) > calls, params                          # each its own read
    for params, reply in zip(asked, replies):
        calls = len(mysql.calls)
        assert connections(signed_in, **params).json() == reply and len(mysql.calls) == calls, params
    assert len(replies[0]["neighbours"]) != len(replies[1]["neighbours"])
    assert replies[0]["period"] != replies[2]["period"]
    page = [e["source"] for e in replies[3]["edges"]]
    assert page and page != [e["source"] for e in replies[4]["edges"]]
    assert sum(1 for key in kg._cache if key[1] == "connections") == len(asked)


def test_each_card_has_its_own_entry(clock, monkeypatch):
    read = []

    def reply(kind, key, fy, limit, band, offset, q, category):
        read.append((kind, key, fy, category))
        return {"node": {"id": f"{kind}:{key}"}, "fy": fy, "category": category}
    monkeypatch.setattr(kg, "_connections_reply", reply)
    asked = [("customer", "16", "", ""), ("customer", "17", "", ""), ("product", "16", "", ""),
             ("customer", "16", "2627", ""), ("customer", "16", "", "Trochoid pumps")]
    for _ in range(2):
        found = [kg.node(kind, key, fy, connections=True, band="product" if category else "", category=category)
                 for kind, key, fy, category in asked]
        assert [(r["node"]["id"], r["fy"], r["category"]) for r in found] == [
            (f"{kind}:{key}", fy, category) for kind, key, fy, category in asked]
    assert read == asked                                                 # each read once, never one for another


def test_a_kept_reply_cannot_be_changed_by_who_reads_it(mysql):  # noqa: F811
    first = kg.node("product", "45", connections=True)
    first["node"]["label"] = "changed"
    first["neighbours"].clear()
    again = kg.node("product", "45", connections=True)
    assert again["node"]["label"] == "Hydraulic motor HM-346-1B" and again["neighbours"]


def test_a_typed_search_and_a_refused_call_are_never_kept(signed_in, mysql):  # noqa: F811
    for _ in range(2):
        calls = len(mysql.calls)
        assert connections(signed_in, q="buyer 3").status_code == 200
        assert len(mysql.calls) > calls                                  # read every time
    assert connections(signed_in, band="nothing").status_code == 400
    assert connections(signed_in, kind="customer", key="999999").status_code == 404
    assert connections(signed_in, band="nothing").status_code == 400     # still refused
    assert not any(key[1] == "connections" for key in kg._cache)


def test_the_kept_replies_are_bounded(mysql, clock, monkeypatch):  # noqa: F811
    monkeypatch.setattr(kg, "CACHE_PRUNE_AT", 3)
    monkeypatch.setattr(kg, "CACHE_MAX", 6)
    for offset in range(0, 40):
        clock["now"] += 1
        kg.node("product", "45", connections=True, band="customer", offset=offset)
    assert len(kg._cache) <= 6                                           # the oldest went first
    kept = sorted(key[7] for key in kg._cache if key[1] == "connections")
    assert kept and kept[-1] == 39 and kept[0] > 30
    clock["now"] += kg.CACHE_SECONDS + 1
    kg.node("product", "45", connections=True, band="customer", offset=0)
    assert [key[7] for key in kg._cache if key[1] == "connections"] == [0]   # the expired ones are removed


# ------------------------------------------------------------------ the guided chain keeps the steps it checked
@pytest.fixture
def wh(monkeypatch):
    fake = guided_warehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: [])
    use_bom(monkeypatch, fake_bom(ITEMS, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: ALL)
    monkeypatch.setattr(graph_guided, "tables", lambda: ALL)
    kg.clear_cache()
    yield fake
    kg.clear_cache()
    graph_bom.clear_cache()


def test_the_next_step_reads_only_its_own_step(wh):
    alone = []
    for n in range(1, len(CHAIN) + 1):                                   # each step on its own: every step before it too
        kg.clear_cache()
        wh.calls.clear()
        alone.append((graph_guided.lifecycle(CHAIN[:n]), len(wh.calls)))
    kg.clear_cache()
    for n in range(1, len(CHAIN) + 1):                                   # one click after the other, as on the page
        wh.calls.clear()
        reply = graph_guided.lifecycle(CHAIN[:n])
        assert reply == alone[n - 1][0], CHAIN[n - 1]                    # the same reply
        if n > 2:
            assert len(wh.calls) < alone[n - 1][1], CHAIN[n - 1]         # with fewer reads
    # the RFQ step is checked in its customer's band once, not again on every later step
    assert not any("GROUP BY r.rfq_no" in sql for sql, _ in wh.calls)


def test_a_kept_step_still_refuses_a_step_that_is_not_related(wh):
    graph_guided.lifecycle(CHAIN[:7])
    with pytest.raises(kg.BadRequest, match="is not linked"):
        graph_guided.lifecycle(CHAIN[:7] + ["plan:PO-2-SH"])            # customer 2's order tree
    with pytest.raises(kg.NotFound):
        graph_guided.lifecycle(CHAIN[:7] + ["plan:PO-NOPE"])
    with pytest.raises(kg.BadRequest, match="is not linked"):           # a bad step in the middle, nothing kept for it
        graph_guided.lifecycle(CHAIN[:3] + ["category:GCI", "product:10"])
    assert graph_guided.lifecycle(CHAIN[:8])["node"]["id"] == "plan:PO-1-SH"


def test_the_kept_steps_are_copies(wh):
    nodes, ch = graph_guided._walk(*graph_guided.parse(CHAIN[:9]), 25)
    column = next(iter(ch["pre"]))
    was = (nodes[0]["label"], ch["pre"][column], ch["customer"])
    nodes[0]["label"] = "changed"
    ch["pre"][column] = "changed"
    ch.set(customer="changed")
    again, kept = graph_guided._walk(*graph_guided.parse(CHAIN[:9]), 25)
    assert (again[0]["label"], kept["pre"][column], kept["customer"]) == was and "changed" not in was


# ------------------------------------------------------------------ the customers of a state / sale type
@pytest.mark.parametrize("start, member", [("state:Tamil Nadu", None), ("sale_type:export", None),
                                           ("state:Germany", None), ("state:Tamil Nadu", 2)])
def test_the_customers_band_reads_the_same_rows_as_the_old_query(wh, start, member):
    """24-Dec: the customers with a BOM RFQ line are a joined DISTINCT list, no longer f.customer_id IN (SELECT ...)
    (MySQL sometimes ran that one into the 30 second limit) - the same rows in the same order as the old SQL."""
    kind, key = graph_guided.parse([start])[0][0]
    ch = graph_guided.Chain(25)
    ch.set(filter=(kind, graph_guided._known(kind, key)["key"]))
    wh.calls.clear()
    try:
        graph_guided.band_customers(ch, member=member)
    except graph_guided.Reason:
        pass                                                             # no customer: the query still ran
    sql, params = next((s, p) for s, p in wh.calls if "COUNT(*) OVER ()" in s)
    assert "JOIN (SELECT DISTINCT r.customer_id FROM sim_rfqs r WHERE r.product_id IN (" in sql
    assert "f.customer_id IN (SELECT" not in sql and sql.count("%s") == len(params)
    bom, ids = graph_guided._bom_lines()
    old = ("SELECT f.customer_id, cu.customer_name, " + kg.STATE + ", SUM(f.net_taxable_value), COUNT(*) OVER (), "
           "MAX(CONCAT_WS(', ', cu.city, COALESCE(cu.state, cu.country))), MAX(cu.customer_group) "
           "FROM fact_invoice_lines f JOIN dim_customers cu ON cu.customer_id = f.customer_id "
           f"WHERE {kg.NODE_FILTER[kind]} AND f.customer_id <> -1 AND f.invoice_date <= CURDATE() "
           f"AND f.customer_id IN (SELECT r.customer_id FROM sim_rfqs r WHERE {bom})"
           + (" AND f.customer_id = %s" if member is not None else "")
           + f" GROUP BY f.customer_id, cu.customer_name, {kg.STATE} ORDER BY 4 DESC, 1 LIMIT %s OFFSET %s")
    old_params = [ch["filter"][1], *ids, *([member] if member is not None else []), 25, 0]
    assert wh(sql, params)["rows"] == wh(old, old_params)["rows"]
    if start != "state:Germany":
        assert wh(sql, params)["rows"]


# ------------------------------------------------------------------ only the tables a query uses
def test_the_card_queries_join_only_the_tables_they_use(signed_in, mysql):  # noqa: F811
    assert connections(signed_in).status_code == 200                     # product 45
    totals = next(sql for sql, _ in mysql.calls if sql.startswith("SELECT SUM(f.net_taxable_value), SUM(f.net_quantity)"))
    # its states and its category are counted, its sales people only by id: no dim_sales_people
    assert "JOIN dim_customers cu" in totals and "JOIN dim_products p" in totals and "dim_sales_people" not in totals
    parts = next(sql for sql, _ in mysql.calls if "AS edge" in sql).split(" UNION ALL ")
    joined = {part.split("' AS other")[0].rsplit("'", 1)[-1]: sorted(
        name for name in ("dim_customers", "dim_products", "dim_sales_people") if name in part) for part in parts}
    assert joined == {"customer": ["dim_customers"], "sales_person": ["dim_sales_people"], "state": ["dim_customers"],
                      "sale_type": [], "category": ["dim_products"]}
    for part in parts:                                                   # the same lines: the same conditions as before
        assert "WHERE f.product_id = %s AND " in part and "f.invoice_date <= CURDATE()" in part
    small = next(sql for sql, _ in mysql.calls if "'category' AS kind" in sql and "'sale_type' AS kind" in sql)
    by_kind = dict(zip(("category", "state", "sales_person", "sale_type"), small.split(" UNION ALL ")))
    assert "dim_products" in by_kind["category"] and "dim_customers" not in by_kind["category"]
    assert "dim_customers" in by_kind["state"] and "dim_products" not in by_kind["state"]
    assert "JOIN" not in by_kind["sales_person"] and "JOIN" not in by_kind["sale_type"]


def test_real_mysql_the_lines_are_the_same_with_fewer_tables(client, user):
    """With the real read-only MySQL: every line of fact_invoice_lines has its customer, product and sales person row
    (NOT NULL foreign keys), so a query that leaves a table out counts the same lines - checked on the totals of a
    state and on the small totals, old SQL against new."""
    try:
        warehouse.allowed_tables()
        lost = kg._rows("SELECT COUNT(*) FROM fact_invoice_lines f LEFT JOIN dim_customers cu ON cu.customer_id = "
                        "f.customer_id LEFT JOIN dim_products p ON p.product_id = f.product_id LEFT JOIN "
                        "dim_sales_people sp ON sp.sales_person_id = f.sales_person_id WHERE cu.customer_id IS NULL "
                        "OR p.product_id IS NULL OR sp.sales_person_id IS NULL")[0][0]
    except Exception as exc:
        pytest.skip(f"The SS Manufacturing data (MySQL) cannot be read here: {exc}")
    assert lost == 0
    kg.clear_cache()
    old = dict(((kind, str(k)), amount) for kind, k, amount in kg._rows(" UNION ALL ".join(
        f"(SELECT '{kind}' AS kind, {kg.GROUP[kind][0]} AS k, SUM(f.net_taxable_value) AS amount FROM {kg.FACTS} "
        f"WHERE {kg.GROUP[kind][3]} AND f.invoice_date <= CURDATE() GROUP BY {kg.GROUP[kind][0]})"
        for kind in ("category", "state", "sales_person", "sale_type")), [], 5000))
    new = kg._small_totals("")
    assert old and {key: kg._num(amount) for key, amount in old.items()} == new
    state = max((key for key in new if key[0] == "state"), key=lambda key: new[key])[1]
    row = kg._rows(f"SELECT SUM(f.net_taxable_value), SUM(f.net_quantity), {kg.INVOICES}, COUNT(*), "
                   f"COUNT(DISTINCT CASE WHEN f.product_id <> -1 THEN f.product_id END) FROM {kg.FACTS} "
                   f"WHERE {kg.NODE_FILTER['state']} AND f.invoice_date <= CURDATE()", [state])[0]
    totals = kg._totals("state", state, "", kg.CONNECTIONS)
    assert (kg._num(row[0]), kg._num(row[1]), int(row[2]), int(row[3]), int(row[4])) == (
        totals["amount"], totals["quantity"], totals["invoices"], totals["lines"], totals["found"]["product"])
    kg.clear_cache()
