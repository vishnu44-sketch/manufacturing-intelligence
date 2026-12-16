"""The assumptions register (16-Dec): ml/assumptions_register.py (one table sim_assumptions from the ASSUMPTIONS lists of
the thread's four generators) and its read-only API /api/thread/assumptions (portal/assumptions.py +
assumptions_api.py).

- the register holds every assumption of ml/bom_demo.py, ml/production_demo.py, ml/supply_demo.py and
  ml/order_to_sale_demo.py once, with its module and the stock date; the generators' lists are not changed
- verify(): unique ids, ids with their module's prefix, allowed statuses, no empty statement / area / source, texts
  that fit their columns, every row synthetic - each rule finds a broken row
- the table: only sim_assumptions inside ss_gold (db.check_target), a COMMENT on the table (starting SYNTHETIC) and on
  every column; --dry-run writes nothing; a problem writes nothing
- the API: sign-in, GET only; without the table ready false with the command; filters by area, status and text;
  a bad filter is a 400 and reads nothing; MySQL down is a 503

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_assumptions_register.py -q -p no:cacheprovider
"""
import copy
import datetime
import sqlite3

import pytest

from ml import assumptions_register as reg
from ml import bom_demo, db, order_to_sale_demo, production_demo, supply_demo
from portal import assumptions
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

STOCK_DATE = datetime.date(2026, 10, 31)


@pytest.fixture(scope="module")
def lists():
    return reg.collect()


@pytest.fixture(scope="module")
def rows(lists):
    return reg.build(lists, STOCK_DATE)


# ---------- collecting and building ----------

def test_the_register_holds_every_assumption_of_the_four_generators_once(lists, rows):
    sources = {"ml/bom_demo.py": bom_demo, "ml/production_demo.py": production_demo,
               "ml/supply_demo.py": supply_demo, "ml/order_to_sale_demo.py": order_to_sale_demo}
    assert [file_name for file_name, _p, _a in lists] == list(sources)        # maintenance / cost demo: no list yet
    assert len(rows) == sum(len(m.ASSUMPTIONS) for m in sources.values())
    for file_name, module in sources.items():
        mine = [r for r in rows if r["module"] == file_name]
        assert [r["assumption_id"] for r in mine] == [a["id"] for a in module.ASSUMPTIONS]
        for r, a in zip(mine, module.ASSUMPTIONS):
            assert (r["area"], r["statement"], r["source"], r["approval_status"]) == \
                (a["area"], a["statement"].strip(), a["source"], a["approval_status"])
    assert all(r["recorded_at"] == STOCK_DATE and r["synthetic"] == "Y" for r in rows)
    assert reg.verify(rows, lists) == []


def test_building_does_not_change_the_generators_lists(lists):
    before = copy.deepcopy(bom_demo.ASSUMPTIONS)
    built = reg.build(lists, STOCK_DATE)
    built[0]["statement"] = "changed"
    assert bom_demo.ASSUMPTIONS == before


def test_an_optional_module_counts_only_with_a_list(tmp_path, monkeypatch):
    monkeypatch.setattr(reg, "REPO_DIR", tmp_path)
    (tmp_path / "ml").mkdir()
    (tmp_path / "ml" / "maintenance.py").write_text("X = 1\n# ASSUMPTIONS = [] in a comment\n", encoding="utf-8")
    assert reg._has_list("ml/maintenance.py") is False
    (tmp_path / "ml" / "maintenance.py").write_text("ASSUMPTIONS = []\n", encoding="utf-8")
    assert reg._has_list("ml/maintenance.py") is True
    assert reg._has_list("portal/cost_demo.py") is False      # no file


def test_the_summary_counts_by_module_area_and_status(rows):
    lines = reg.summary(rows)
    assert lines[0] == f"{len(rows)} assumptions, recorded at {STOCK_DATE}"
    assert any(line.startswith("  ml/bom_demo.py: ") for line in lines)
    assert lines[-1] == f"  by status: Unverified {len(rows)}"


# ---------- verify ----------

def _broken(rows, index, **change):
    out = copy.deepcopy(rows)
    out[index].update(change)
    return out


@pytest.mark.parametrize("change, words", [
    ({"assumption_id": "BOM-02"}, "BOM-02: the id is used 2 times"),
    ({"assumption_id": "B-1"}, "the id is not like"),
    ({"assumption_id": "PRD-99"}, "must start with BOM-"),
    ({"approval_status": "Maybe"}, "approval status 'Maybe' is not one of"),
    ({"statement": ""}, "statement is empty"),
    ({"area": ""}, "area is empty"),
    ({"source": ""}, "source is empty"),
    ({"source": "x" * 256}, "source is longer than 255"),
    ({"recorded_at": None}, "recorded_at is empty"),
    ({"synthetic": "N"}, "not marked synthetic"),
])
def test_each_rule_finds_a_broken_row(rows, lists, change, words):
    problems = reg.verify(_broken(rows, 0, **change), lists)
    assert any(words in p for p in problems), problems


def test_a_source_list_without_a_key_and_an_empty_register_are_problems(rows, lists):
    bad_lists = copy.deepcopy(lists)
    del bad_lists[0][2][0]["source"]
    assert any("the source list has no source" in p for p in reg.verify(rows, bad_lists))
    assert reg.verify([], lists) == ["the register has no rows"]


# ---------- the table ----------

def test_the_table_is_a_commented_sim_table_inside_ss_gold():
    assert reg.TABLE.name == "sim_assumptions" and reg.TABLE.primary_key == ["assumption_id"]
    assert reg.TABLE.comment.startswith("SYNTHETIC")
    assert all(comment for _n, _t, comment in reg.TABLE.columns)
    assert reg.TABLE.column_names == ["assumption_id", "area", "statement", "source", "approval_status", "module",
                                      "recorded_at", "synthetic"]
    sql = reg.TABLE.create_sql()
    assert sql.startswith("CREATE TABLE `ss_gold`.`sim_assumptions`") and "COMMENT='SYNTHETIC" in sql
    with pytest.raises(db.WriteRefused):
        db.check_target("ss_gold", "fact_invoice_lines")


class _Engine:
    """Counts the writes; the stock date read is answered by the monkeypatched stock_date."""

    def __init__(self):
        self.began = 0

    def begin(self):
        self.began += 1
        raise AssertionError("nothing may be written")

    def dispose(self):
        pass


def test_dry_run_and_a_problem_write_nothing(monkeypatch, lists):
    engine = _Engine()
    monkeypatch.setattr(reg, "stock_date", lambda e: STOCK_DATE)
    lines = []
    rows = reg.run(dry_run=True, out=lines.append, engine=engine)
    assert engine.began == 0 and len(rows) == sum(len(a) for _f, _p, a in lists)
    assert lines[-1] == f"--dry-run: checked, nothing written to MySQL. Rows: sim_assumptions {len(rows)}"
    broken = copy.deepcopy(lists)
    broken[1][2][0]["approval_status"] = "Maybe"
    monkeypatch.setattr(reg, "collect", lambda: broken)
    with pytest.raises(SystemExit, match="nothing written"):
        reg.run(dry_run=False, out=lines.append, engine=engine)
    assert engine.began == 0


def test_writing_checks_the_target_first(monkeypatch, rows):
    seen = []
    monkeypatch.setattr(reg, "check_target", lambda database, name: seen.append((database, name)))

    class Conn:
        def __init__(self):
            self.ddl = []

        def execute(self, statement, *args):
            class R:
                @staticmethod
                def scalar():
                    return "ss_gold" if "DATABASE()" in str(statement) else len(rows)
            return R()

    conn = Conn()

    class Begin:
        def __enter__(self):
            return conn

        def __exit__(self, *exc):
            return False

    class Engine:
        def begin(self):
            return Begin()

    monkeypatch.setattr(reg, "run_ddl", lambda c, statement: conn.ddl.append(statement))
    monkeypatch.setattr(reg, "insert_rows", lambda c, table, data: conn.ddl.append(f"INSERT {table.name} {len(data)}"))
    assert reg.write_table(rows, Engine()) == len(rows)
    assert seen == [("ss_gold", "sim_assumptions"), ("ss_gold", "sim_assumptions")]
    assert conn.ddl[0] == "DROP TABLE IF EXISTS `ss_gold`.`sim_assumptions`"
    assert conn.ddl[1].startswith("CREATE TABLE `ss_gold`.`sim_assumptions`")
    assert conn.ddl[2] == f"INSERT sim_assumptions {len(rows)}"


# ---------- the API ----------

class FakeWarehouse:
    def __init__(self, rows=None):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        self.names = []
        if rows is not None:
            columns = reg.TABLE.column_names
            self.conn.execute(f"CREATE TABLE sim_assumptions ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO sim_assumptions VALUES ({', '.join('?' * len(columns))})",
                                  [[str(r[c]) if c == "recorded_at" else r[c] for c in columns] for r in rows])
            self.names.append("sim_assumptions")

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()],
                "truncated": False}


@pytest.fixture
def fake(monkeypatch, rows):
    def install(with_table=True):
        assumptions.clear_cache()
        made = FakeWarehouse(rows if with_table else None)
        monkeypatch.setattr(warehouse, "run_select_params", made)
        return made
    yield install
    assumptions.clear_cache()


def _get(client, **data):
    return api_get(client, "api_thread_assumptions", data=data)


def test_sign_in_and_get_only(client, user, fake):
    fake()
    assert _get(client).status_code == 401
    client.force_login(user)
    assert api_post(client, "api_thread_assumptions", {}).status_code == 405


@pytest.mark.django_db
def test_without_the_table_the_reply_says_how_to_make_it(client, user, fake):
    fake(with_table=False)
    client.force_login(user)
    body = _get(client).json()
    assert body["ready"] is False and body["synthetic"] is True and body["assumptions"] == []
    assert body["not_ready"]["command"] == "python ml/assumptions_register.py"
    assert body["not_ready"]["missing_tables"] == ["sim_assumptions"]


@pytest.mark.django_db
def test_the_register_with_counts(client, user, fake, rows):
    fake()
    client.force_login(user)
    body = _get(client).json()
    assert body["ready"] is True and body["not_ready"] is None and body["synthetic"] is True
    assert body["total"] == body["shown"] == len(rows) and body["recorded_at"] == "2026-10-31"
    first = body["assumptions"][0]
    assert set(first) == {"assumption_id", "area", "statement", "source", "approval_status", "module", "recorded_at"}
    assert {m["module"]: m["count"] for m in body["modules"]}["ml/bom_demo.py"] == len(bom_demo.ASSUMPTIONS)
    assert body["statuses"] == [{"status": "Unverified", "count": len(rows)}]
    assert sum(a["count"] for a in body["areas"]) == len(rows)
    assert "Unverified" in body["allowed_statuses"] and "SYNTHETIC" in body["note"]


@pytest.mark.django_db
def test_the_filters(client, user, fake, rows):
    fake()
    client.force_login(user)
    body = _get(client, area="product structure").json()
    assert body["shown"] == sum(1 for r in rows if r["area"] == "Product structure") > 0
    assert {a["area"] for a in body["assumptions"]} == {"Product structure"} and body["total"] == len(rows)
    assert _get(client, status="unverified").json()["shown"] == len(rows)
    assert _get(client, status="Approved").json()["shown"] == 0
    body = _get(client, q="ots-13").json()
    assert [a["assumption_id"] for a in body["assumptions"]] == ["OTS-13"]
    body = _get(client, q="heat treater", area="Subcontractors").json()
    assert body["filters"] == {"area": "Subcontractors", "q": "heat treater", "status": ""}
    assert all(a["area"] == "Subcontractors" for a in body["assumptions"])


@pytest.mark.django_db
@pytest.mark.parametrize("data", [{"status": "Maybe"}, {"area": "x;DROP"}, {"q": "<script>"}, {"area": "a" * 61}])
def test_a_bad_filter_is_a_400_and_reads_nothing(client, user, fake, data):
    made = fake()
    client.force_login(user)
    r = _get(client, **data)
    assert r.status_code == 400 and r.json()["detail"] and r.json()["ready"] is False
    assert made.calls == []


@pytest.mark.django_db
def test_mysql_down_is_a_503(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    assumptions.clear_cache()
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    r = _get(client)
    assert r.status_code == 503 and r.json()["error"] == assumptions.MYSQL_DOWN


def test_the_reader_and_the_register_agree_on_the_statuses():
    assert assumptions.ALLOWED_STATUSES == reg.ALLOWED_STATUSES
    assert assumptions.COLUMNS == tuple(reg.TABLE.column_names[:-1])
