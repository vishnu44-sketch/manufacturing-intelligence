"""assumptions_register.py - ONE register table of every project assumption of the SYNTHETIC production digital thread.

Each generator of the thread keeps its own list ASSUMPTIONS (a module constant: {"id", "area", "statement", "source",
"approval_status"}): the BOM demo (ml/bom_demo.py, BOM-..), the production records (ml/production_demo.py, PRD-..),
the supply paths (ml/supply_demo.py, SUP-..), the order-to-sale chain (ml/order_to_sale_demo.py, OTS-..) and (18-Dec)
the after-sale visits of the customer lifecycle (ml/lifecycle_demo.py, LCY-..). This
command imports those lists (it never changes the generators), checks them and writes them into ss_gold as one table,
sim_assumptions, so the page and the chat can list "what this demo rests on" in one place.

    venv\\Scripts\\python.exe ml\\assumptions_register.py --dry-run     collect and check, write nothing
    venv\\Scripts\\python.exe ml\\assumptions_register.py               written into ss_gold (only sim_assumptions)

ml/maintenance.py and portal/cost_demo.py are read as text only: they are added when they have an ASSUMPTIONS list
(16-Dec: neither has one, so the register has the four generators).

Rules (verify(); one problem stops the run, nothing is written): every id is filled in, unique over all modules and
starts with its module's prefix (BOM- / PRD- / SUP- / OTS- / LCY-); the approval status is one of ALLOWED_STATUSES; the
area, statement and source are not empty; the texts fit their columns; every row is marked synthetic.

recorded_at = the stock date (the newest fact_stock_ledger.report_date up to today), the date the thread's data is
"as of". The table is dropped and made again on every run (db.check_target: only sim_* tables inside ss_gold).
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

REPO_DIR = Path(__file__).resolve().parent.parent
# (python module, file shown in the register, id prefix) - the generators whose ASSUMPTIONS are imported
MODULES = [
    ("ml.bom_demo", "ml/bom_demo.py", "BOM-"),
    ("ml.production_demo", "ml/production_demo.py", "PRD-"),
    ("ml.supply_demo", "ml/supply_demo.py", "SUP-"),
    ("ml.order_to_sale_demo", "ml/order_to_sale_demo.py", "OTS-"),
    ("ml.lifecycle_demo", "ml/lifecycle_demo.py", "LCY-"),           # 18-Dec: the after-sale visit rules
]
# read as text only; imported (for their ASSUMPTIONS) only when the file has such a list
OPTIONAL_MODULES = [
    ("ml.maintenance", "ml/maintenance.py", "MNT-"),
    ("portal.cost_demo", "portal/cost_demo.py", "CST-"),
]
ALLOWED_STATUSES = ("Unverified", "Under review", "Approved", "Rejected", "Superseded")
KEYS = ("id", "area", "statement", "source", "approval_status")
ID_PATTERN = re.compile(r"[A-Z]{2,5}-\d{2,3}")
LIMITS = {"assumption_id": 20, "area": 60, "source": 255, "approval_status": 20, "module": 60}

TABLE = MlTable("sim_assumptions", (
    "SYNTHETIC demonstration data (SS Manufacturing production digital thread): the register of the project "
    "assumptions the simulated BOM, production, supply and order-to-sale records rest on - one row per assumption, "
    "collected from the ASSUMPTIONS list of each generator by ml/assumptions_register.py. Nobody has approved them "
    "yet ('Unverified'); they are not the rules of any real company."), [
    ("assumption_id", "VARCHAR(20) NOT NULL", "Assumption id, e.g. 'BOM-07' (BOM demo), 'PRD-03' (production records), "
                                              "'SUP-05' (supply paths), 'OTS-13' (order to sale). Unique."),
    ("area", "VARCHAR(60) NOT NULL", "What the assumption is about, e.g. 'Product structure', 'Scrap rates', "
                                     "'Vendor-held stock', 'Margin'."),
    ("statement", "TEXT NOT NULL", "The assumption in plain English, as written in the generator."),
    ("source", "VARCHAR(255) NOT NULL", "Where the assumption comes from, e.g. 'Project assumption' (made up for the "
                                        "demo) or the loaded data / table a rule is applied to."),
    ("approval_status", "VARCHAR(20) NOT NULL", "'Unverified' = nobody has confirmed it yet (every row on 16-Dec); "
                                                "later 'Under review', 'Approved', 'Rejected' or 'Superseded'."),
    ("module", "VARCHAR(60) NOT NULL", "The generator whose ASSUMPTIONS list the row was collected from, e.g. "
                                       "'ml/bom_demo.py'."),
    ("recorded_at", "DATE NOT NULL", "The stock date the register was made for (the newest fact_stock_ledger "
                                     "report date up to the day of the run)."),
    ("synthetic", "CHAR(1) NOT NULL", "'Y' on every row: part of the synthetic demonstration dataset."),
], primary_key=["assumption_id"], indexes=["area", "module"])


def _has_list(file_name):
    """True when the file defines a module constant ASSUMPTIONS (read as text, nothing imported)."""
    path = REPO_DIR / file_name
    try:
        return re.search(r"^ASSUMPTIONS\s*=", path.read_text(encoding="utf-8"), re.MULTILINE) is not None
    except OSError:
        return False


def collect():
    """[(module file, prefix, [assumption dicts])] of the four generators, plus an optional module that has a list."""
    import importlib
    found = []
    for name, file_name, prefix in MODULES:
        found.append((file_name, prefix, list(importlib.import_module(name).ASSUMPTIONS)))
    for name, file_name, prefix in OPTIONAL_MODULES:
        if _has_list(file_name):
            found.append((file_name, prefix, list(getattr(importlib.import_module(name), "ASSUMPTIONS", []))))
    return found


def build(lists, stock_date):
    """The register rows from [(module file, prefix, [assumptions])] - copied, never changed in the source."""
    rows = []
    for file_name, _prefix, assumptions in lists:
        for a in assumptions:
            rows.append({"assumption_id": str(a.get("id") or "").strip(), "area": str(a.get("area") or "").strip(),
                         "statement": str(a.get("statement") or "").strip(),
                         "source": str(a.get("source") or "").strip(),
                         "approval_status": str(a.get("approval_status") or "").strip(),
                         "module": file_name, "recorded_at": stock_date, "synthetic": "Y"})
    return rows


def verify(rows, lists=None):
    """The problems of the register (an empty list = it may be written)."""
    problems = []
    if not rows:
        problems.append("the register has no rows")
    prefixes = {file_name: prefix for file_name, prefix, _ in (lists or [])}
    seen = Counter(r["assumption_id"] for r in rows)
    for assumption_id, n in sorted(seen.items()):
        if n > 1:
            problems.append(f"{assumption_id}: the id is used {n} times")
    for r in rows:
        key = r["assumption_id"] or "(no id)"
        if not ID_PATTERN.fullmatch(r["assumption_id"]):
            problems.append(f"{key}: the id is not like 'BOM-07'")
        prefix = prefixes.get(r["module"])
        if prefix and not r["assumption_id"].startswith(prefix):
            problems.append(f"{key}: an id of {r['module']} must start with {prefix}")
        if r["approval_status"] not in ALLOWED_STATUSES:
            problems.append(f"{key}: approval status '{r['approval_status']}' is not one of "
                            f"{', '.join(ALLOWED_STATUSES)}")
        for column in ("area", "statement", "source", "module"):
            if not r[column]:
                problems.append(f"{key}: {column} is empty")
        for column, limit in LIMITS.items():
            if len(r[column]) > limit:
                problems.append(f"{key}: {column} is longer than {limit} characters")
        if r["recorded_at"] is None:
            problems.append(f"{key}: recorded_at is empty")
        if r["synthetic"] != "Y":
            problems.append(f"{key}: not marked synthetic")
    for file_name, _prefix, assumptions in (lists or []):
        for a in assumptions:
            missing = [k for k in KEYS if k not in a]
            if missing:
                problems.append(f"{a.get('id') or file_name}: the source list has no {', '.join(missing)}")
    return problems


def summary(rows):
    """Lines that count the register by module, area and status."""
    lines = [f"{len(rows)} assumptions, recorded at {rows[0]['recorded_at'] if rows else '-'}"]
    for file_name, n in Counter(r["module"] for r in rows).items():
        areas = Counter(r["area"] for r in rows if r["module"] == file_name)
        lines.append(f"  {file_name}: {n} ({len(areas)} areas: "
                     + ", ".join(f"{a} {c}" for a, c in sorted(areas.items(), key=lambda x: (-x[1], x[0]))) + ")")
    lines.append("  by status: " + ", ".join(f"{s} {n}" for s, n in Counter(r["approval_status"] for r in rows).items()))
    return lines


def stock_date(engine):
    """The newest stock report date up to today (read only)."""
    value = read_frame(engine, "SELECT MAX(report_date) AS d FROM fact_stock_ledger WHERE report_date <= CURDATE()")["d"].iloc[0]
    if value is None:
        raise SystemExit("ss_gold has no stock report dated up to today - load the data first (loader/load_gold.py).")
    return value.date() if hasattr(value, "date") else value


def write_table(rows, engine):
    """DROP + CREATE + INSERT of sim_assumptions only, inside ss_gold (db.check_target first). Returns the row count."""
    check_target(GOLD_DB, TABLE.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLE.name)
        run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{TABLE.name}`")
        run_ddl(conn, TABLE.create_sql())
        insert_rows(conn, TABLE, rows)
        return conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{TABLE.name}`")).scalar()


def run(dry_run=False, out=print, engine=None):
    """Collect, check and (unless dry_run) write the register. Returns the rows."""
    own = engine is None
    engine = engine or gold_engine()
    try:
        lists = collect()
        rows = build(lists, stock_date(engine))
        for line in summary(rows):
            out(line)
        problems = verify(rows, lists)
        if problems:
            for problem in problems[:20]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The register has {len(problems)} problem(s) - nothing written.")
        if dry_run:
            out(f"--dry-run: checked, nothing written to MySQL. Rows: {TABLE.name} {len(rows)}")
        else:
            out(f"Wrote into {GOLD_DB} (SYNTHETIC demonstration data): {TABLE.name} {write_table(rows, engine)}")
        return rows
    finally:
        if own:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Collect the ASSUMPTIONS of the thread's generators into ONE table, sim_assumptions, in ss_gold.")
    parser.add_argument("--dry-run", action="store_true", help="collect and check, write nothing into MySQL")
    run(dry_run=parser.parse_args().dry_run)


if __name__ == "__main__":
    main()
