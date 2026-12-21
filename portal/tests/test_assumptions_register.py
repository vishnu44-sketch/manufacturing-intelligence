"""The assumptions register (16-Dec): ml/assumptions_register.py (one table sim_assumptions from the ASSUMPTIONS lists of
the thread's four generators). Its read-only API /api/thread/assumptions was removed on 18-Dec.

- the register holds every assumption of ml/bom_demo.py, ml/production_demo.py, ml/supply_demo.py and
  ml/order_to_sale_demo.py once, with its module and the stock date; the generators' lists are not changed
- verify(): unique ids, ids with their module's prefix, allowed statuses, no empty statement / area / source, texts
  that fit their columns, every row synthetic - each rule finds a broken row
- the table: only sim_assumptions inside ss_gold (db.check_target), a COMMENT on the table (starting SYNTHETIC) and on
  every column; --dry-run writes nothing; a problem writes nothing

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_assumptions_register.py -q -p no:cacheprovider
"""
import copy
import datetime

import pytest

from ml import assumptions_register as reg
from ml import bom_demo, db, lifecycle_demo, order_to_sale_demo, production_demo, supply_demo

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
               "ml/supply_demo.py": supply_demo, "ml/order_to_sale_demo.py": order_to_sale_demo,
               "ml/lifecycle_demo.py": lifecycle_demo}         # 18-Dec: the after-sale visit rules (LCY-)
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

