"""24-Dec (owner: "once a graph answer is built it stays fast until the app restarts"): the Knowledge graph's
long-lived cache (knowledge_graph._cached / _kept_reply - one store for knowledge_graph, graph_lifecycle, graph_guided
and graph_trace):
- the same request again reads nothing from the warehouse and gives the same reply - search, the first view of a
  card, similar, a filtered Browse page, a path (drill), the guided Lifecycle chain, has_bom; other parameters read;
- no time limit; at most CACHE_MAX entries and CACHE_MAX_BYTES, the least recently used go first;
- an error (400 / 404 / MySQL down 503) is never kept, nor a value made while the cache was cleared or after not_kept();
- clear_cache() empties it; a new day (the app's, the PC's, MySQL's) is a miss; many threads at once.
MySQL is faked (the fakes of the other graph tests). No AI call.
Run with:  python -m pytest -q portal/tests/test_graph_kept.py
"""
import datetime
import threading

import pytest

from portal import graph_bom, graph_guided, graph_lifecycle, graph_trace
from portal import knowledge_graph as kg
from portal.rag import agent, warehouse
from portal.tests import test_graph_browse, test_graph_path, test_knowledge_graph
from portal.tests.test_graph_bom import (HEADERS, ITEMS, LINES, PLANNING, PRODUCT_IDS, SUBCONTRACTORS, SUPPLIERS,
                                         fake_bom, use_bom)
from portal.tests.test_graph_guided import ALL, CHAIN, guided_warehouse
from portal.tests.test_knowledge_graph import AURORA, PAGES, get, signed_in  # noqa: F401
from portal.tests.test_views_ask import api_get

pytestmark = pytest.mark.django_db


def use(monkeypatch, fake, pages=()):
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(kg, "document_pages", lambda: list(pages))
    use_bom(monkeypatch)
    kg.clear_cache()
    return fake


@pytest.fixture(autouse=True)
def empty_cache():
    kg.clear_cache()
    yield
    kg.clear_cache()
    graph_bom.clear_cache()


@pytest.fixture
def sales(monkeypatch):
    """The fake of test_knowledge_graph.py: search, a card, similar."""
    return use(monkeypatch, test_knowledge_graph.FakeMySQL(), PAGES)


@pytest.fixture
def lists(monkeypatch):
    """The fake of test_graph_browse.py."""
    return use(monkeypatch, test_graph_browse.FakeMySQL())


@pytest.fixture
def paths(monkeypatch):
    """The SQLite copy of test_graph_path.py."""
    return use(monkeypatch, test_graph_path.SqliteWarehouse())


@pytest.fixture
def chain(monkeypatch):
    """The guided chain's SQLite copy with its BOM (test_graph_guided.py)."""
    fake = use(monkeypatch, guided_warehouse())
    use_bom(monkeypatch, fake_bom(ITEMS, HEADERS, LINES, PLANNING, SUPPLIERS, SUBCONTRACTORS), PRODUCT_IDS)
    monkeypatch.setattr(graph_lifecycle, "tables", lambda: ALL)
    monkeypatch.setattr(graph_guided, "tables", lambda: ALL)
    return fake


def kept(fake, ask, other):
    """ask() twice: the second reads nothing and is the same reply; other() (another parameter) reads."""
    first = ask()
    calls = len(fake.calls)
    assert calls, "the first one reads"
    for _ in range(2):
        assert ask() == first and len(fake.calls) == calls
    other()
    assert len(fake.calls) > calls
    return first


def body(response):
    assert response.status_code == 200, response.content
    return response.json()


# ------------------------------------------------------------------ every read path of the page
def test_a_search_again_reads_nothing(signed_in, sales):  # noqa: F811
    first = kept(sales, lambda: body(get(signed_in, "api_graph_search", q="Aurora")),
                 lambda: body(get(signed_in, "api_graph_search", q="aur")))
    assert first["results"]
    calls = len(sales.calls)
    body(get(signed_in, "api_graph_search", q="Aurora", types="customer"))   # the types are a part of the key
    assert len(sales.calls) > calls


def test_the_first_view_of_a_card_again_reads_nothing(signed_in, sales):  # noqa: F811
    first = kept(sales, lambda: body(get(signed_in, "api_graph_node", type="customer", id=str(AURORA))),
                 lambda: body(get(signed_in, "api_graph_node", type="customer", id=str(AURORA), fy="2627")))
    calls = len(sales.calls)
    body(get(signed_in, "api_graph_node", type="customer", id=str(AURORA), limit="5"))
    assert first["node"]["id"] == f"customer:{AURORA}" and len(sales.calls) > calls   # the limit too


def test_similar_customers_again_read_nothing(sales):
    kept(sales, lambda: kg.similar(str(AURORA)), lambda: kg.similar(str(AURORA), "2627"))


def test_a_filtered_browse_page_again_reads_nothing(signed_in, lists):  # noqa: F811
    def page(**params):
        return body(api_get(signed_in, "api_graph_browse", data={"type": "customer", **params}))
    kept(lists, lambda: page(q="buyer"), lambda: page(q="buyer 1"))
    calls = len(lists.calls)
    page(q="buyer", offset="24")                                         # another page of the same filter
    assert len(lists.calls) > calls


def test_a_path_again_reads_nothing(signed_in, paths):  # noqa: F811
    def path(*steps, **params):
        return body(api_get(signed_in, "api_graph_path", data={"step": list(steps), **params}))
    kept(paths, lambda: path("customer:1"), lambda: path("customer:1", "sales_person:5"))
    kept(paths, lambda: path("customer:1", "sales_person:5"), lambda: path("customer:1", "sales_person:5", fy="2627"))
    assert any(key[1] == "drill" for key in kg._cache)


def test_the_guided_chain_and_has_bom_again_read_nothing(chain):
    kept(chain, lambda: graph_guided.lifecycle(CHAIN[:2]), lambda: graph_guided.lifecycle(CHAIN[:3]))
    kept(chain, lambda: graph_guided.has_bom(["customer:1"]), lambda: graph_guided.has_bom(["customer:2"]))


def test_a_kept_reply_cannot_be_changed_by_who_reads_it(paths):
    for ask in (lambda: kg.drill(["customer:1"]), lambda: kg.drill(["customer:1", "sales_person:5"])):
        first = ask()
        was = repr(first)
        for part in first.values():                                      # the reader changes what it was given
            if isinstance(part, dict):
                part["label"] = "changed"
            elif isinstance(part, list):
                part.append("changed")
        again = ask()
        assert repr(again) == was and "changed" not in was and again is not ask()   # each caller its own copy


def test_a_kept_search_reply_is_a_copy(sales):
    first = kg.search("Aurora")
    count = len(first["results"])
    first["results"].clear()
    assert count and len(kg.search("Aurora")["results"]) == count


def test_the_reply_does_not_depend_on_who_is_signed_in(client, user, other, sales):
    client.force_login(user)
    first = body(get(client, "api_graph_node", type="customer", id=str(AURORA)))
    calls = len(sales.calls)
    client.force_login(other)
    assert body(get(client, "api_graph_node", type="customer", id=str(AURORA))) == first
    assert len(sales.calls) == calls                                     # the same data for every user: no user in the key
    client.logout()
    assert get(client, "api_graph_node", type="customer", id=str(AURORA)).status_code == 401   # the sign-in check stays


# ------------------------------------------------------------------ errors are never kept
def test_a_refused_or_unknown_request_is_never_kept(signed_in, sales):  # noqa: F811
    for _ in range(2):
        assert get(signed_in, "api_graph_node", type="customer", id="x").status_code == 400
        assert get(signed_in, "api_graph_node", type="customer", id="999999").status_code == 404
        assert get(signed_in, "api_graph_search", q="a").status_code == 400
    assert not any(key[1] in ("node", "search", "drill") for key in kg._cache)


def test_mysql_down_is_never_kept(signed_in, sales, monkeypatch):  # noqa: F811
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    for name, params in (("api_graph_node", {"type": "customer", "id": str(AURORA)}),
                         ("api_graph_search", {"q": "Aurora"}), ("api_graph_types", {}),
                         ("api_graph_browse", {"type": "customer"}), ("api_graph_path", {"step": ["customer:1"]})):
        r = api_get(signed_in, name, data=params)
        assert r.status_code == 503 and r.json()["detail"] == kg.MYSQL_DOWN, name
    assert not kg._cache                                                 # nothing of the failed replies
    monkeypatch.setattr(warehouse, "run_select_params", sales)           # MySQL is back: read, then kept
    first = body(get(signed_in, "api_graph_node", type="customer", id=str(AURORA)))
    calls = len(sales.calls)
    assert calls and body(get(signed_in, "api_graph_node", type="customer", id=str(AURORA))) == first
    assert len(sales.calls) == calls


@pytest.mark.parametrize("error", [kg.BadRequest("no"), kg.NotFound("no"), warehouse.WarehouseUnavailable("down"),
                                   warehouse.QueryError("bad"), ValueError("x")])
def test_a_make_that_raises_keeps_nothing(error):
    def fails():
        raise error
    for _ in range(2):
        with pytest.raises(type(error)):
            kg._cached(("fails",), fails)
    assert not kg._cache and kg._cached(("fails",), lambda: 7) == 7 and kg._cached(("fails",), lambda: 8) == 7


def test_a_value_made_without_a_read_that_failed_is_not_kept():
    made = []

    def inner():
        kg.not_kept()                                                    # e.g. graph_guided._as_of with MySQL down
        return "inner"

    def outer():
        made.append(1)
        return kg._cached(("inner",), inner) + " outer"
    assert kg._cached(("outer",), outer) == "inner outer" and not kg._cache   # neither of them
    assert kg._cached(("outer",), outer) == "inner outer" and len(made) == 2
    assert kg._cached(("fine",), lambda: 1) == 1 and len(kg._cache) == 1      # the next read is kept as usual


def test_the_as_of_day_with_mysql_down_keeps_nothing(monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    assert kg._cached(("uses as of",), graph_guided._as_of) == agent.today()
    assert not kg._cache


def test_a_value_read_while_the_cache_was_cleared_is_not_kept():
    def make():
        kg.clear_cache()                                                 # a new data load seen by another request
        return "old data"
    assert kg._cached(("raced",), make) == "old data" and not kg._cache
    assert kg._cached(("raced",), lambda: "new data") == "new data"
    assert kg._cached(("raced",), lambda: "never") == "new data"


# ------------------------------------------------------------------ the size limits (least recently used first)
def test_past_the_entry_limit_the_least_recently_used_goes_first(monkeypatch):
    monkeypatch.setattr(kg, "CACHE_MAX", 3)
    for n in range(3):
        kg._cached(("n", n), lambda: n)
    assert kg._cached(("n", 0), lambda: "again") == 0                    # used: now the newest
    kg._cached(("n", 3), lambda: 3)
    assert [key[1:] for key in kg._cache] == [("n", 2), ("n", 0), ("n", 3)]   # 1 went, not 0
    reads = []
    assert kg._cached(("n", 1), lambda: reads.append(1) or "read again") == "read again" and reads == [1]
    assert len(kg._cache) == 3 and kg.CACHE_MAX == 3


def test_past_the_byte_limit_the_oldest_go_and_a_too_big_value_is_never_kept(monkeypatch):
    monkeypatch.setattr(kg, "CACHE_MAX_BYTES", 5000)
    for n in range(10):
        kg._cached(("big", n), lambda: "x" * 1000)
    assert 0 < kg._kept["bytes"] <= 5000 and kg._kept["bytes"] == sum(size for size, _ in kg._cache.values())
    left = [key[2] for key in kg._cache]
    assert left == sorted(left) and left[-1] == 9 and 0 not in left and 2 <= len(left) <= 4
    assert kg._cached(("huge",), lambda: "x" * 6000) == "x" * 6000       # given back, not kept, nothing pushed out
    assert [key[2] for key in kg._cache] == left
    kg.clear_cache()
    assert not kg._cache and kg._kept["bytes"] == 0


def test_the_default_limits():
    assert kg.CACHE_MAX == 2000 and kg.CACHE_MAX_BYTES == 64 * 1024 * 1024


def test_a_value_pickle_cannot_write_is_still_kept_and_counted():
    value = {"make": lambda: 1}
    assert kg._cached(("odd",), lambda: value) is value and kg._cached(("odd",), lambda: None) is value
    assert kg._kept["bytes"] > 0


# ------------------------------------------------------------------ clear_cache
def test_clear_cache_empties_it_and_the_trace_one_only_its_own(sales):
    kg.search("Aurora")
    kg.node("customer", str(AURORA))
    kg._cached(("trace", "x"), lambda: 1)
    assert len(kg._cache) > 3 and kg._kept["bytes"] > 0
    graph_trace.clear_cache()
    assert kg._cache and not any(key[1] == "trace" for key in kg._cache)
    assert kg._kept["bytes"] == sum(size for size, _ in kg._cache.values())
    calls = len(sales.calls)
    kg.clear_cache()
    assert not kg._cache and kg._kept["bytes"] == 0
    kg.search("Aurora")
    assert len(sales.calls) > calls                                      # read again
    kg.clear_all_caches()
    assert not kg._cache


# ------------------------------------------------------------------ midnight
def test_a_new_day_reads_again_and_drops_yesterday(sales, monkeypatch):
    first = kg.node("customer", str(AURORA))
    calls = len(sales.calls)
    assert kg.node("customer", str(AURORA)) == first and len(sales.calls) == calls
    yesterday = set(kg._cache)
    monkeypatch.setattr(agent, "today", lambda: datetime.date(2027, 6, 2))   # the app's day (conftest: 2027-06-01)
    kg.node("customer", str(AURORA))
    assert len(sales.calls) > calls                                      # "up to today" is read for the new day
    assert kg._cache and not yesterday & set(kg._cache)                  # yesterday's entries are gone
    assert all(key[0][1] == datetime.date(2027, 6, 2) for key in kg._cache)


def test_the_pcs_day_is_in_the_key_too(monkeypatch):
    days = {"pc": datetime.date(2026, 12, 24)}
    monkeypatch.setattr(kg, "_days", lambda: (days["pc"], agent.today()))
    assert kg._cached(("day",), lambda: "24th") == "24th" and kg._cached(("day",), lambda: "x") == "24th"
    days["pc"] = datetime.date(2026, 12, 25)
    assert kg._cached(("day",), lambda: "25th") == "25th" and len(kg._cache) == 1
    assert kg._days.__name__ == "<lambda>" and len(next(iter(kg._cache))[0]) == 2


def test_the_real_days_are_the_pcs_and_the_apps():
    assert kg._days() == (datetime.date.today(), datetime.date(2027, 6, 1))


def test_mysqls_new_day_clears_the_cache(monkeypatch):
    monkeypatch.setattr(kg, "DATA_CHECK_SECONDS", 60)
    monkeypatch.setattr(kg, "_data", {"checked": None, "version": None, "generation": 0})
    clock = {"now": 1000.0}
    monkeypatch.setattr(kg.time, "monotonic", lambda: clock["now"])
    day = {"today": datetime.date(2026, 12, 24)}

    def version(sql, params=(), max_rows=500):
        assert sql == kg.DATA_VERSION_SQL and "CURDATE()" in sql
        return {"columns": [], "rows": [[150, datetime.datetime(2026, 12, 18, 13, 9, 53), None, day["today"]]],
                "truncated": False}
    monkeypatch.setattr(warehouse, "run_select_params", version)
    assert kg._cached(("sum",), lambda: "up to the 24th") == "up to the 24th"
    clock["now"] += 61
    assert kg._cached(("sum",), lambda: "x") == "up to the 24th"         # the same version: kept
    day["today"] = datetime.date(2026, 12, 25)                           # MySQL's midnight
    clock["now"] += 61
    assert kg._cached(("sum",), lambda: "up to the 25th") == "up to the 25th"
    assert kg._data["generation"] == 1


# ------------------------------------------------------------------ many threads
def test_many_threads_at_once(monkeypatch):
    monkeypatch.setattr(kg, "CACHE_MAX", 20)
    errors, made = [], []

    def work(seed):
        try:
            for n in range(400):
                key = (seed * 7 + n * 13) % 50
                value = kg._kept_reply(("threads", key), lambda: made.append(key) or {"key": key, "rows": [key] * 20})
                assert value == {"key": key, "rows": [key] * 20}
                value["rows"].clear()                                    # its own copy
                if n % 97 == 0:
                    kg.forget(lambda k: k[2] == key)
                if seed == 0 and n == 200:
                    kg.clear_cache()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=work, args=(seed,)) for seed in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not errors and not any(thread.is_alive() for thread in threads)
    assert len(kg._cache) <= 20 and kg._kept["bytes"] == sum(size for size, _ in kg._cache.values())
    assert all(value == {"key": key[2], "rows": [key[2]] * 20} for key, (_, value) in kg._cache.items())
    assert len(made) < 8 * 400                                           # some were hits
