"""Stage analysis (18-Dec): portal/stage_analysis.py - the Past / Present / Future block of every Lifecycle stage
and flow step, worked out by fixed rules from quarterly numbers. No MySQL (fake rows), no AI call.

Checked:
- financial-year quarters ("FY2526 Q3", Apr-Jun = Q1); the newest quarter is "so far" only when it holds the data's
  last month and that month does not close it; complete quarters only for sums and for RFQs still open
- every rule: the reply shape, at most 60-character headlines, 1-8 trend points oldest first, a number in every text
  and decision, None without numbers (or with too few records)
- trend direction (rose / fell / flat), the status thresholds (good / watch / act) against a target, the plan or the
  earlier quarters
- the decisions name the biggest driver (top lost reason, late supplier, late carrier, worst work centre, top defect)
  with a number
- no demo / simulated / synthetic word in any text (tidy / clean keep the kind fields)
- the reads: product scope vs all products, only the tables that are there, kept a while, MySQL down -> Unavailable

make_facts() is shared with test_lifecycle_view.py.

Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_stage_analysis.py -q -p no:cacheprovider
"""
import re

import pytest

from portal import stage_analysis as sa
from portal.rag import warehouse

WORDS = re.compile(r"demo|simulated|synthetic", re.I)
KIND_KEYS = ("source", "kind", "simulated", "synthetic", "data_basis")
FIN, MAC = "Finished product", "Machined component"


def _months(first=(2024, 7), last=(2026, 10)):
    y, m = first
    out = []
    while (y, m) <= last:
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


MONTHS = _months()


def make_facts(product="FG00849"):
    """Monthly numbers like stage_analysis.read gives (Jul-2024 .. Oct-2026): the win rate falls, delivery and
    planning slip in the last months, one supplier / carrier / work centre / defect stands out."""
    rfqs, orders, ncs, ships, pos, logs, sales = [], [], [], [], [], [], []
    for i, month in enumerate(MONTHS):
        late = i > 20
        rfqs += [{"month": month, "status": "Won", "reason": None, "n": 10 - i // 4, "margin_sum": 30.0 * (10 - i // 4),
                  "margin_n": 10 - i // 4},
                 {"month": month, "status": "Lost", "reason": "Price", "n": 6 + i // 6, "margin_sum": 40.0 * (6 + i // 6),
                  "margin_n": 6 + i // 6},
                 {"month": month, "status": "Lost", "reason": "Lead time", "n": 3, "margin_sum": 90.0, "margin_n": 3},
                 {"month": month, "status": "No quote", "reason": None, "n": 2, "margin_sum": None, "margin_n": 0}]
        if i >= len(MONTHS) - 2:
            rfqs.append({"month": month, "status": "Open", "reason": None, "n": 4, "margin_sum": 120.0, "margin_n": 4})
        for level in (FIN, MAC):
            on_time = 7 if late else 9
            orders.append({"month": month, "level": level, "orders": 10, "started": 100, "good": 96, "rework": 2,
                           "scrap": 4 if late and level == FIN else 2, "judged": 10, "on_time": on_time,
                           "late_hours": (10 - on_time) * 6.0, "plan_mat": 1000.0, "act_mat": 1000.0 + 10 * i,
                           "plan_op": 500.0, "act_op": 550.0})
        ncs += [{"month": month, "level": MAC, "code": "TRN-01", "name": "Oversize bore", "ncs": 3, "qty": 4,
                 "scrap_qty": 2},
                {"month": month, "level": FIN, "code": "RUN-04", "name": "Seized rotor", "ncs": 1, "qty": 2,
                 "scrap_qty": 2}]
        for carrier, ok, days in (("Synthetic Road Carrier 01", 6 if late else 8, 20.0),
                                  ("Synthetic Road Carrier 02", 9, 10.0)):
            ships.append({"month": month, "carrier": carrier, "shipments": 10, "delivered": 10, "on_time": ok,
                          "late_days": 4.0 * (10 - ok), "inv_judged": 10, "inv_on_time": 8, "shipped": 10,
                          "ship_days": days})
        for vendor, ok, lead, rejected in (("SUP01", 4, 100.0, 0), ("SUP03", 2, 200.0, 5)):
            pos.append({"month": month, "vendor": vendor, "n_lines": 5, "received": 5, "on_time": ok,
                        "lead_days": lead, "plan_days": 125.0, "delivered": 500, "rejected": rejected})
        logs += [{"month": month, "wc": "CNC-01", "logs": 10, "planned": 1000.0, "actual": 1200.0, "downtime": 150.0},
                 {"month": month, "wc": "ASSY-FIN", "logs": 5, "planned": 500.0, "actual": 510.0, "downtime": 0.0}]
        sales.append({"month": month, "n_lines": 5, "qty": 20 + i, "value": 100000.0 * (1 + i / 10)})
    return {"product": product, "end": MONTHS[-1], "rfqs": rfqs, "orders": orders, "ncs": ncs, "ships": ships,
            "customers": [{"customer": 1, "name": "Lotus Hydraulics", "inv_judged": 60, "inv_on_time": 40},
                          {"customer": 2, "name": "Agni Auto", "inv_judged": 40, "inv_on_time": 38}],
            "pos": pos, "logs": logs,
            "items": [{"item_code": "PP-MOT-0750", "name": "Electric motor (synthetic item)", "cost": 120000.0,
                       "std": 100000.0}],
            "sales": sales,
            "names": {"vendor": {"SUP01": "Supplier 01 - castings and blanks",
                                 "SUP03": "Supplier 03 - motors and couplings"},
                      "wc": {"CNC-01": "CNC lathe 01 (turning)", "ASSY-FIN": "Final assembly bench (pump head)"}}}


ALL_RULES = {**sa.STAGES, **sa.FLOW, "scrap": sa.scrap}


def shape_ok(analysis):
    """The contract shape of one analysis block, a number in every text and decision, no demo word."""
    assert set(analysis) == {"past", "present", "future"}
    past, present, future = analysis["past"], analysis["present"], analysis["future"]
    assert set(past) == {"headline", "text", "trend"} and set(present) == {"headline", "text", "status"}
    assert set(future) == {"headline", "decisions"}
    for head in (past["headline"], present["headline"], future["headline"]):
        assert head and len(head) <= 60, head
    trend = past["trend"]
    assert set(trend) == {"metric", "unit", "points"} and len(trend["points"]) <= sa.QUARTERS
    periods = [p["period"] for p in trend["points"]]
    assert all(re.fullmatch(r"FY\d{4} Q[1-4]( so far)?", p) for p in periods), periods
    assert periods == sorted(periods, key=lambda p: (p[2:6], p[8]))                   # oldest first
    assert all(isinstance(p["value"], float) for p in trend["points"])
    assert present["status"] in sa.STATUSES
    assert 1 <= len(future["decisions"]) <= 3
    for text in [past["text"], present["text"], *future["decisions"]]:
        assert re.search(r"\d", text), text
        assert not WORDS.search(text), text
    assert not WORDS.search(" ".join([past["headline"], present["headline"], future["headline"]]))


@pytest.fixture(autouse=True)
def fresh_cache():
    sa.clear_cache()
    yield
    sa.clear_cache()


# ---------- quarters ----------

def test_financial_year_quarters():
    assert sa.quarter("2026-10") == (2026, 3) and sa.label(sa.quarter("2026-10")) == "FY2627 Q3"
    assert sa.label(sa.quarter("2026-03")) == "FY2526 Q4" and sa.label(sa.quarter("2025-04")) == "FY2526 Q1"
    assert sa.label(sa.quarter("2025-09"), partial=True) == "FY2526 Q2 so far"


def test_the_newest_quarter_is_partial_only_when_it_holds_the_last_month():
    rows = [{"month": "2026-09", "x": 1}, {"month": "2026-10", "x": 2}]
    sums, partial = sa.by_quarter(rows, ("x",), end="2026-10")
    assert partial and sums[(2026, 3)]["x"] == 2 and sums[(2026, 2)]["x"] == 1
    assert sa.by_quarter(rows[:1], ("x",), end="2026-09")[1] is False            # September closes Q2
    assert sa.by_quarter(rows[:1], ("x",), end="2026-10")[1] is False            # no record in the open quarter


def test_sums_and_open_rfqs_use_complete_quarters_only():
    facts = make_facts()
    sums = sa.series(facts, facts["sales"], ("qty",), lambda s: s["qty"], ratio=False)
    ratio = sa.series(facts, facts["ships"], ("on_time", "delivered"), lambda s: sa.pct(s["on_time"], s["delivered"]))
    assert sums[-1][0] == "FY2627 Q2" and ratio[-1][0] == "FY2627 Q3 so far" and len(ratio) == sa.QUARTERS
    rfq = sa.rfq(facts)
    assert rfq["past"]["trend"]["points"][-1]["period"] == "FY2627 Q2"


# ---------- every rule ----------

@pytest.mark.parametrize("key", sorted(ALL_RULES))
def test_every_rule_gives_the_contract_shape(key):
    analysis = ALL_RULES[key](make_facts())
    assert analysis is not None, key
    shape_ok(analysis)


@pytest.mark.parametrize("key", sorted(ALL_RULES))
def test_no_numbers_no_analysis(key):
    assert ALL_RULES[key]({"product": "FG00849", "end": None}) is None
    empty = {k: [] if isinstance(v, list) else v for k, v in make_facts().items()}
    assert ALL_RULES[key](empty) is None


def test_too_few_records_no_quarter():
    facts = make_facts()
    facts["ships"] = [{**r, "delivered": 1, "on_time": 1} for r in facts["ships"] if r["month"] == "2026-10"][:1]
    assert sa.delivery(facts) is None                                       # 1 delivered < MIN_BASE


def test_for_key_and_unknown_keys():
    facts = make_facts()
    for key in (*sa.STAGES, *sa.FLOW):
        shape_ok(sa.for_key(key, facts))
    assert sa.for_key("nothing", facts) is None and sa.for_key("rfq", None) is None


def test_a_rule_that_fails_gives_none(monkeypatch):
    monkeypatch.setitem(sa.STAGES, "rfq", lambda facts: 1 / 0)
    assert sa.for_key("rfq", make_facts()) is None


# ---------- trend, status, drivers ----------

def test_a_falling_win_rate_below_target_is_act_and_names_the_top_lost_reason():
    a = sa.rfq(make_facts())
    assert " fell " in a["past"]["headline"] and a["present"]["status"] == "act"
    assert a["present"]["headline"].endswith("vs 40.0 % target")
    assert re.match(r"FY2627 Q2: \d+\.\d % \(\d+ decided quotes\), \d", a["present"]["text"])
    assert "'Price'" in a["future"]["decisions"][0] and re.search(r"\d+ of \d+ lost quotes", a["future"]["decisions"][0])


def test_delivery_names_the_late_carrier_without_the_tag():
    a = sa.delivery(make_facts())
    first = a["future"]["decisions"][0]
    assert first.startswith("Road Carrier 01 delivered") and "days late on average" in first
    assert a["present"]["status"] == "act"                                  # ~75 % vs 95 %


def test_supplier_drivers():
    facts = make_facts()
    assert sa.procurement(facts)["future"]["decisions"][0].startswith("Supplier 03 - motors and couplings delivered")
    lead = sa.purchasing(facts)
    assert lead["present"]["headline"].endswith("days plan") and "Supplier 03" in lead["future"]["decisions"][0]
    assert "Supplier 03" in sa.raw_material(facts)["future"]["decisions"][0]


def test_operations_production_and_scrap_drivers():
    facts = make_facts()
    ops = sa.operations(facts)
    assert ops["future"]["decisions"][0].startswith("CNC-01 CNC lathe 01 used")
    assert ops["present"]["status"] == "act"                                # ~117 % of plan
    assert "TRN-01 Oversize bore" in sa.production_stage(facts)["future"]["decisions"][0]
    fin = sa.finished_goods(facts)
    assert "RUN-04 Seized rotor" in fin["future"]["decisions"][0]
    assert fin["past"]["trend"]["metric"] == "Final assembly scrap"


def test_order_planning_and_bom_drivers():
    facts = make_facts()
    assert sa.order(facts)["future"]["decisions"][0].startswith("Lotus Hydraulics has 20 of the 22 late invoices in the last 12 months")
    assert sa.planning(facts)["future"]["decisions"][0].startswith("Final assembly has") or \
        sa.planning(facts)["future"]["decisions"][0].startswith("Machining has")
    assert "PP-MOT-0750 Electric motor costs" in sa.bom(facts)["future"]["decisions"][0]


@pytest.mark.parametrize("last, status", [(96.0, "good"), (93.0, "watch"), (80.0, "act")])
def test_status_against_a_target_higher_is_better(last, status):
    a = sa.build("On time", "%", [("FY2627 Q1", 90.0), ("FY2627 Q2", last)], better="up", target=95.0, band=5.0)
    assert a["present"]["status"] == status


@pytest.mark.parametrize("last, status", [(1.5, "good"), (2.3, "watch"), (3.0, "act")])
def test_status_against_a_target_lower_is_better(last, status):
    a = sa.build("Scrap rate", "%", [("FY2627 Q1", 2.0), ("FY2627 Q2", last)], better="down", target=2.0, band=0.5)
    assert a["present"]["status"] == status
    if status != "good":
        assert "over the target" in a["present"]["text"]


def test_without_a_target_the_earlier_quarters_are_the_reference():
    pts = [("FY2526 Q1", 10.0), ("FY2526 Q2", 10.0), ("FY2526 Q3", 10.0), ("FY2526 Q4", 13.0)]
    a = sa.build("Lead time", "days", pts, better="down", band=2.0)
    assert a["present"]["status"] == "act" and "3.0 days above its 3-quarter average of 10.0 days" in a["present"]["text"]
    assert sa.build("Lead time", "days", pts[:3], better="down")["present"]["status"] == "good"


def test_a_flat_trend_says_so():
    pts = [("FY2526 Q1", 96.0), ("FY2526 Q2", 96.1), ("FY2526 Q3", 96.0)]
    assert "flat near 96.0 %" in sa.build("Yield", "%", pts, better="up", target=97.0)["past"]["headline"]
    swing = [("FY2526 Q1", 90.0), ("FY2526 Q2", 99.0), ("FY2526 Q3", 90.2)]
    assert sa.build("On time", "%", swing, better="up")["past"]["headline"] == "On time between 90.0 % and 99.0 %"


def test_amounts_compare_in_percent():
    pts = [("FY2526 Q1", 100000.0), ("FY2526 Q2", 100000.0), ("FY2526 Q3", 80000.0)]
    a = sa.build("Order intake", "inr", pts, better="up", band=10.0, flat=3.0, relative=True)
    assert a["past"]["headline"] == "Order intake fell 20 % in 2 quarters"
    assert a["present"]["status"] == "act" and "20 % below" in a["present"]["text"]


def test_kpi_extras():
    a = sa.rfq(make_facts())
    extras = sa.kpi_extras(a)
    assert extras["status"] == a["present"]["status"] and extras["trend"] == [
        p["value"] for p in a["past"]["trend"]["points"]]
    assert sa.kpi_extras(None) == {}


# ---------- no demo words ----------

def test_tidy_and_clean():
    assert sa.tidy("Machined pump body type 10 (synthetic item)") == "Machined pump body type 10"
    # 23-Dec (owner): a machined part never carries its raw material's name; other sentences stay
    made = "Ground pump shaft from Shaft FC200 type 2 (synthetic item)"
    assert sa.plain(made) == "Ground pump shaft"
    assert sa.tidy(f"MC-1 ({made}) is late") == "MC-1 (Ground pump shaft) is late"
    assert sa.tidy("Scrap went from 3 to 4") == "Scrap went from 3 to 4"
    assert sa.tidy("Synthetic Road Carrier 01") == "Road Carrier 01"
    assert sa.tidy("Simulated order cost") == "Cost of past production orders"
    reply = {"text": "Synthetic Supplier 01 - castings", "source": "demo", "kind": "simulated",
             "sources": ["demo", "real"], "kinds": ["simulated"], "rows": [{"name": "Gear (synthetic item)"}]}
    out = sa.clean(reply)
    assert out["text"] == "Supplier 01 - castings" and out["rows"][0]["name"] == "Gear"
    assert out["source"] == "demo" and out["kind"] == "simulated" and out["sources"] == ["demo", "real"]


def visible_texts(value, key=None):
    """Every user-visible string of a reply (the kind fields left out)."""
    if key in KIND_KEYS or (key in ("sources", "kinds") and isinstance(value, list)):
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from visible_texts(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from visible_texts(v, key)


def demo_words(reply):
    return [t for t in visible_texts(reply) if WORDS.search(t)]


def test_no_demo_word_in_any_analysis():
    facts = make_facts()
    blocks = [rule(facts) for rule in ALL_RULES.values()]
    assert demo_words(blocks) == []


# ---------- the reads ----------

class FakeReads:
    def __init__(self, tables=None, down=False):
        self.tables = tables if tables is not None else sorted(
            {t for need in sa.NEEDS.values() for t in need} | {"sim_suppliers", "sim_subcontractors", "sim_work_centres"})
        self.down, self.calls = down, []

    def __call__(self, sql, params=(), max_rows=0):
        self.calls.append((sql, tuple(params)))
        if self.down:
            raise warehouse.WarehouseUnavailable("down")

        def reply(rows):
            columns = list(rows[0]) if rows else ["x"]
            return {"columns": columns, "rows": [[r[c] for c in columns] for r in rows], "truncated": False}
        if "information_schema" in sql:
            return reply([{"name": t} for t in self.tables])
        if sql == sa.END_SQL:
            return reply([{"d": "2026-10-31"}])
        if "FROM sim_suppliers" in sql:
            return reply([{"k": "SUP01", "v": "Synthetic Supplier 01 - castings"}])
        if "FROM sim_work_centres" in sql:
            return reply([{"k": "CNC-01", "v": "CNC lathe 01"}])
        if "FROM sim_rfqs" in sql:
            return reply([{"month": "2026-09", "status": "Won", "reason": None, "n": 5, "margin_sum": 150,
                           "margin_n": 5}])
        return reply([])


@pytest.fixture
def reads(monkeypatch):
    fake = FakeReads()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(warehouse, "database_name", lambda: "ss_gold")
    return fake


def test_a_product_reads_its_own_records(reads):
    facts = sa.read("FG00849")
    assert facts["product"] == "FG00849" and facts["end"] == "2026-10"
    assert facts["rfqs"][0]["n"] == 5 and facts["names"]["vendor"] == {"SUP01": "Supplier 01 - castings"}
    scoped = [(sql, params) for sql, params in reads.calls if "GROUP BY" in sql]
    assert scoped and all("FG00849" in params for sql, params in scoped), scoped
    assert not any("sim_production_runs" in sql for sql, _ in reads.calls)   # 19-Dec: the machine read went with Analytics
    assert any("FROM sim_operation_logs" in sql or "JOIN sim_operation_logs" in sql for sql, _ in reads.calls)


def test_all_products_read_sums_without_a_product(reads):
    facts = sa.read(None)
    assert facts["product"] is None
    assert all("FG00849" not in params for _sql, params in reads.calls)
    assert not any("sim_operation_logs" in sql for sql, _ in reads.calls)     # product scope only (too big)
    assert facts["logs"] == [] and facts["items"] == []


def test_only_the_tables_that_are_there(monkeypatch):
    fake = FakeReads(tables=["sim_rfqs"])
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(warehouse, "database_name", lambda: "ss_gold")
    facts = sa.read("FG00849")
    assert facts["rfqs"] and facts["orders"] == [] and facts["ships"] == [] and facts["end"] == "2026-09"
    assert sa.delivery(facts) is None and sa.rfq(facts) is not None


def test_the_numbers_are_kept_and_cleared(reads):
    sa.read("FG00849")
    calls = len(reads.calls)
    sa.read("FG00849")
    assert len(reads.calls) == calls
    sa.clear_cache()
    sa.read("FG00849")
    assert len(reads.calls) > calls


def test_mysql_down_is_unavailable(monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeReads(down=True))
    monkeypatch.setattr(warehouse, "database_name", lambda: "ss_gold")
    with pytest.raises(sa.Unavailable):
        sa.read("FG00849")
