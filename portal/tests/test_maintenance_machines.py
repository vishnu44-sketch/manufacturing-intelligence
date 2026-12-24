"""22-Dec: the Machines flow of the Machine Health page (portal/maintenance_machines.py, maintenance_api.py) - it
replaces the Turning centre section (its tests moved here, generalised to both machine types).

- the types: Turning centre (MC01 / MC02, renamed from the CNC lathes) and Machining Centre (MC03 / MC04), each with
  its machines' runs and flagged runs, newer / older from the first run within the type
- the categories of a machine: Normal first (runs with nothing flagged), then the fault types with runs, by runs
- the forecast per type (24-Dec): per 14-day block the share of flagged runs (the cards' counting, not readings), the
  last 13 complete blocks and 4 ahead (the average of the last 26); a block without a run is a gap, the unfinished
  block is not history
- one machine's runs of one category: failure types ranked by flagged readings then probability, Normal by the most
  recent run; a page at a time (offset / limit); the part each run made (a machined component of the product's BOM,
  stable per run; a turning centre prefers turned parts, a machining centre the others)
- the API: sign-in, GET only, 400 / 404, 503 when MySQL is down, ready false before the first ML run; the machine id
  and category are driver parameters / checked values, never SQL text

On the in-memory SQLite copy of the ML run of test_maintenance.py (DATE is SQLite's own); the BOM
is a small fake of graph_bom.index. No MySQL, no AI call.
Run with:  python -m pytest -q portal/tests/test_maintenance_machines.py
"""
import datetime
import re

import pytest

from portal import graph_bom, maintenance, maintenance_machines as machines
from portal.rag import warehouse
from portal.tests.test_maintenance import RUN_AT, SqliteWarehouse, _frames, result  # noqa: F401 (the fixture)
from portal.tests.test_views_ask import api_get, api_post

BOM = {
    "machined_of": {"FG01116": frozenset({"MC-GCSH-01", "MC-GCRT-02", "MC-GCCV-03"}),
                    "FG01656": frozenset({"MC-YPCV-09"}),
                    "FG00006": frozenset()},
    "data": {"item": {"MC-GCSH-01": {"description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)"},
                      "MC-GCRT-02": {"description": "Finished gear pair from Rotor SPCC type 8"},
                      "MC-GCCV-03": {"description": "Machined end cover"},
                      "MC-YPCV-09": {"description": "Synthetic Spare cover plate"}}},
}
TURNED = [{"item_code": "MC-GCSH-01"}, {"item_code": "MC-GCRT-02"}, {"item_code": "MC-YPCV-09"}]
BANNED = re.compile(r"demo|simulat|synthetic|sample data|generated", re.I)


def _stamp(value):
    return datetime.datetime.fromisoformat(str(value))


class MachinesWarehouse(SqliteWarehouse):
    """The SQLite copy + the routing read."""

    def __init__(self, tables, routing=True):
        super().__init__(tables)
        if routing:
            self.names += ["sim_routings", "sim_routing_operations"]

    def __call__(self, sql, params=(), max_rows=500):
        if "sim_routing_operations" in sql:
            self.calls.append((sql, tuple(params)))
            return {"columns": ["item_code"], "rows": [[r["item_code"]] for r in TURNED], "truncated": False}
        return super().__call__(sql, params, max_rows)


@pytest.fixture
def copy(monkeypatch, result):  # noqa: F811
    def install(tables=None, bom=BOM, routing=True):
        if tables is None:
            tables = {**result[0], "ml_run_log": [{"run_id": 7, "scenario": "maintenance", "run_at": RUN_AT}]}
        fake = MachinesWarehouse(tables, routing)
        monkeypatch.setattr(warehouse, "run_select_params", fake)

        def index():
            if bom is None:
                raise graph_bom.NotReady("no BOM")
            return bom
        monkeypatch.setattr(graph_bom, "index", index)
        machines.clear_cache()
        return fake
    yield install
    machines.clear_cache()


def _scores(result, machine_id=None):  # noqa: F811
    scores = _frames(result[0])["ml_maintenance_scores"]
    return scores if machine_id is None else scores[scores["machine_id"] == machine_id]


def _expected_runs(result, machine_id, failure):  # noqa: F811
    """{run_id: flagged readings of `failure`} of a machine; failure None = the runs with nothing flagged."""
    mine = _scores(result, machine_id)
    if failure is None:
        flagged = set(mine.loc[mine["predicted_failure_type"] != "No Failure", "run_id"])
        return {run: 0 for run in set(mine["run_id"]) - flagged}
    hit = mine[mine["predicted_failure_type"] == failure]
    return hit.groupby("run_id").size().to_dict()


# ---------- the types and machines ----------

def test_two_types_with_their_machines(copy, result):  # noqa: F811
    copy()
    reply = machines.machines()
    assert reply["ready"] is True and reply["error"] is None
    assert [(t["key"], t["name"]) for t in reply["types"]] == [("turning", "Turning centre"),
                                                               ("machining", "Machining Centre")]
    turning, machining = reply["types"]
    assert [m["machine_id"] for m in turning["machines"]] == ["MC01", "MC02"]
    assert [m["machine_id"] for m in machining["machines"]] == ["MC03", "MC04"]
    runs = _frames(result[0])["sim_production_runs"]
    for kind in reply["types"]:
        first = {m["machine_id"]: str(runs[runs["machine_id"] == m["machine_id"]]["run_start"].min())
                 for m in kind["machines"]}
        newer = max(first, key=lambda mid: (first[mid], mid))
        for m in kind["machines"]:
            assert m["type_key"] == kind["key"]
            assert m["age"] == ("newer" if m["machine_id"] == newer else "older")
            assert m["label"] == f"{m['machine_id']} ({m['age']})"
            assert m["runs"] == int((runs["machine_id"] == m["machine_id"]).sum())
            mine = _scores(result, m["machine_id"])
            fault = mine[mine["predicted_failure_type"] != "No Failure"]
            assert m["flagged_readings"] == len(fault) and m["flagged_runs"] == fault["run_id"].nunique()
        assert kind["runs"] == sum(m["runs"] for m in kind["machines"])
        assert kind["flagged_runs"] == sum(m["flagged_runs"] for m in kind["machines"])
    for m in turning["machines"]:
        assert m["machine_name"].startswith("Turning centre") and m["machine_type"] == "Turning centre"
    assert machining["machines"][0]["machine_name"] == "Machining Centre VMC-03"


def test_the_categories_of_a_machine(copy, result):  # noqa: F811
    copy()
    for kind in machines.machines()["types"]:
        for m in kind["machines"]:
            cats = m["categories"]
            assert cats, m["machine_id"]
            by_key = {c["key"]: c for c in cats}
            if "normal" in by_key:
                assert cats[0]["key"] == "normal" and cats[0]["name"] == "Normal"
                assert by_key["normal"]["runs"] == len(_expected_runs(result, m["machine_id"], None))
            faults = [c for c in cats if c["key"] != "normal"]
            assert [c["runs"] for c in faults] == sorted((c["runs"] for c in faults), reverse=True)
            for c in faults:
                expected = _expected_runs(result, m["machine_id"], c["failure_type"])
                assert c["runs"] == len(expected) and c["readings"] == sum(expected.values())
                assert c["key"] in machines.CATEGORY_OF and machines.CATEGORY_OF[c["key"]][0] == c["failure_type"]
            # only the categories with runs
            for key, failure, _ in machines.CATEGORIES[1:]:
                if key not in by_key:
                    assert not _expected_runs(result, m["machine_id"], failure)


def _by_block(result, machine_id):  # noqa: F811
    """{block: (runs, flagged runs)} of a machine, by hand: a run in the block of its start, flagged with one flagged
    reading."""
    runs = _frames(result[0])["sim_production_runs"]
    mine = runs[runs["machine_id"] == machine_id]
    scores = _scores(result, machine_id)
    scored = set(scores["run_id"])
    flagged = set(scores.loc[scores["predicted_failure_type"] != "No Failure", "run_id"])
    out = {}
    for run_id, start in zip(mine["run_id"], mine["run_start"]):
        if run_id not in scored:
            continue
        hit = out.setdefault((_stamp(start).date() - datetime.date(2024, 4, 1)).days // 14, [0, 0])
        hit[0] += 1
        hit[1] += run_id in flagged
    return {b: tuple(v) for b, v in out.items()}


def test_the_forecast_per_type(copy, result):  # noqa: F811
    copy()
    as_of = _stamp(_scores(result)["reading_time"].max()).date()
    last = machines.last_complete(as_of)
    for kind in machines.machines()["types"]:
        forecast = kind["forecast"]
        assert forecast["period"] == "14 days" and forecast["horizon"] == machines.HORIZON == 4
        assert forecast["as_of"] == as_of.isoformat() and forecast["average_blocks"] == machines.AVERAGE_BLOCKS
        assert [s["machine_id"] for s in forecast["series"]] == [m["machine_id"] for m in kind["machines"]]
        for series in forecast["series"]:
            blocks = _by_block(result, series["machine_id"])
            wanted = list(range(last - 12, last + 1))
            assert [(h["period"], h["to"]) for h in series["history"]] == \
                [tuple(machines.block_days(b).values()) for b in wanted]
            assert all(set(h) == {"period", "to", "runs", "flagged_runs", "rate_pct"} for h in series["history"])
            assert [(h["runs"], h["flagged_runs"]) for h in series["history"]] == [blocks.get(b, (0, 0)) for b in wanted]
            assert datetime.date.fromisoformat(series["history"][-1]["to"]) <= as_of     # complete blocks only
            assert [f["period"] for f in series["forecast"]] == [machines.block_days(last + k)["period"] for k in (1, 2, 3, 4)]
            year = [blocks[b] for b in range(last - 25, last + 1) if b in blocks]
            rate = round(100 * sum(f for _, f in year) / sum(n for n, _ in year), 2)
            assert {f["rate_pct"] for f in series["forecast"]} == {rate} and 0 <= rate <= 100


def _run(machine_id, start, flagged_readings=0):
    """A scored run as _runs_of gives it: 48 readings, `flagged_readings` of them a fault."""
    types = {"No Failure": 48 - flagged_readings}
    if flagged_readings:
        types["Power Failure"] = flagged_readings
    return {"machine_id": machine_id, "run_start": start, "types": types}


def _type_forecast(rows, as_of, machine_id="MC01"):
    """_forecast of one machine from its runs [(start, flagged readings)]."""
    runs = [_run(machine_id, start, flagged) for start, flagged in rows]
    return machines._forecast([{"machine_id": machine_id, "label": machine_id, "age": None}], runs, as_of)


def test_the_block_borders_and_the_year_end():
    assert machines.BLOCK_START.weekday() == 0
    assert [machines.block_of(t) for t in ("2024-04-01", "2024-04-14 23:50:00", datetime.datetime(2024, 4, 15))] == [0, 0, 1]
    assert machines.block_of(None) is None and machines.block_of("") is None and machines.block_of("2025-13-01") is None
    assert machines.block_days(66) == {"period": "2026-10-12", "to": "2026-10-25"}
    at = machines.block_of("2026-12-31")
    assert machines.block_of("2027-01-01") == at and machines.block_days(at) == {"period": "2026-12-21", "to": "2027-01-03"}
    # a block is complete on its last day, not before
    assert machines.last_complete("2026-10-24") == 65 and machines.last_complete("2026-10-25") == 66
    assert machines.last_complete(datetime.date(2026, 11, 7)) == 66


def test_the_same_blocks_as_the_generator():
    from ml import maintenance as generator
    assert generator.BLOCK_START.date() == machines.BLOCK_START and generator.BLOCK_DAYS == machines.BLOCK_DAYS


def test_a_block_without_a_run_is_a_gap_and_the_unfinished_one_is_not_history():
    reply = _type_forecast([("2026-09-15 06:00:00", 6), ("2026-09-16 06:00:00", 0), ("2026-10-13 06:00:00", 0),
                            ("2026-10-26 06:00:00", 48)], "2026-10-26")
    (series,) = reply["series"]
    by_day = {h["period"]: h for h in series["history"]}
    assert len(by_day) == 13 and series["history"][-1]["period"] == "2026-10-12"
    assert by_day["2026-09-14"] == {"period": "2026-09-14", "to": "2026-09-27", "runs": 2, "flagged_runs": 1,
                                    "rate_pct": 50.0}                                   # 1 of its 2 runs flagged
    assert by_day["2026-10-12"]["rate_pct"] == 0.0                                      # a run without a flag: 0 %
    assert by_day["2026-09-28"] == {"period": "2026-09-28", "to": "2026-10-11", "runs": 0, "flagged_runs": 0,
                                    "rate_pct": None}                                   # no run: a gap
    # the run of the unfinished block (flagged) is neither history nor averaged; that block comes next
    assert series["forecast"][0] == {"period": "2026-10-26", "to": "2026-11-08", "rate_pct": 33.33}
    assert [f["to"] for f in series["forecast"]][-1] == "2026-12-20"


def test_the_average_of_the_last_year():
    assert machines.expected_rate([]) is None and machines.expected_rate([(0, 0)]) is None
    assert machines.expected_rate([(1, 0), (2, 1)]) == 33.33            # every run counts the same
    assert machines.expected_rate([(2, 2)] * 3) == 100.0 and machines.expected_rate([(1, 0)]) == 0.0
    # one extreme block of 26 moves it by at most its share of the runs
    calm = [(2, 0)] * 25
    assert machines.expected_rate(calm + [(2, 2)]) - machines.expected_rate(calm + [(2, 0)]) < 4
    # older than 26 blocks: not counted; only such runs: no forecast
    old = ("2025-10-20 06:00:00", 48)
    assert machines.last_complete("2026-10-25") - machines.block_of(old[0]) == 26
    reply = _type_forecast([old, ("2026-10-13 06:00:00", 3), ("2026-10-14 06:00:00", 0)], "2026-10-25")
    assert reply["series"][0]["forecast"][0]["rate_pct"] == 50.0
    assert _type_forecast([old], "2026-10-25") is None


def test_the_forecast_counts_runs_like_the_card_not_readings():
    """24-Dec: a machine with more flagged runs has the higher forecast, however few readings each run flags."""
    many = [(f"2026-10-{day:02d} 06:00:00", 1) for day in (12, 13, 14)] + [("2026-10-15 06:00:00", 0)]
    few = [("2026-10-12 06:00:00", 40)] + [(f"2026-10-{day:02d} 06:00:00", 0) for day in (13, 14, 15)]
    a = _type_forecast(many, "2026-10-25", "MC01")["series"][0]       # 3 of 4 runs flagged, 3 flagged readings
    b = _type_forecast(few, "2026-10-25", "MC02")["series"][0]        # 1 of 4 runs flagged, 40 flagged readings
    assert a["forecast"][0]["rate_pct"] == 75.0 and b["forecast"][0]["rate_pct"] == 25.0
    assert (a["history"][-1]["runs"], a["history"][-1]["flagged_runs"]) == (4, 3)


def test_the_forecast_agrees_with_the_blocks(copy):
    """The chart's history and the sparkline's blocks are the same runs and flagged runs."""
    copy()
    for kind in machines.machines()["types"]:
        by_id = {m["machine_id"]: m for m in kind["machines"]}
        for series in kind["forecast"]["series"]:
            assert [(h["period"], h["to"], h["runs"], h["flagged_runs"]) for h in series["history"]] == \
                [(b["period"], b["to"], b["runs"], b["flagged_runs"]) for b in by_id[series["machine_id"]]["blocks"]]
            for h in series["history"]:
                assert h["rate_pct"] == (round(100.0 * h["flagged_runs"] / h["runs"], 2) if h["runs"] else None)


def test_one_usable_machine_has_its_forecast_alone(copy, result):  # noqa: F811
    tables = {**result[0]}
    tables["ml_maintenance_scores"] = [r for r in result[0]["ml_maintenance_scores"] if r["machine_id"] != "MC04"]
    copy(tables)
    machining = machines.machines()["types"][1]
    assert [s["machine_id"] for s in machining["forecast"]["series"]] == ["MC03"]
    assert machines._forecast([{"machine_id": "MC09", "label": "MC09", "age": None}], [], None) is None


def test_the_blocks_of_each_machine(copy, result):  # noqa: F811
    """24-Dec: the sparkline's runs and flagged runs per 14 days: the same 13 blocks as the chart for every machine."""
    fake = copy()
    reply = machines.machines()
    runs = _frames(result[0])["sim_production_runs"]
    spans = set()
    for kind in reply["types"]:
        for m, series in zip(kind["machines"], kind["forecast"]["series"]):
            assert len(m["blocks"]) == machines.HISTORY == 13
            assert [b["period"] for b in m["blocks"]] == [h["period"] for h in series["history"]]
            spans.add(tuple(b["period"] for b in m["blocks"]))
            mine = runs[runs["machine_id"] == m["machine_id"]]
            scores = _scores(result, m["machine_id"])
            flagged = set(scores.loc[scores["predicted_failure_type"] != "No Failure", "run_id"])
            for b in m["blocks"]:
                day = mine["run_start"].map(lambda t: _stamp(t).date().isoformat())
                here = mine[(day >= b["period"]) & (day <= b["to"])]
                assert (b["runs"], b["flagged_runs"]) == (len(here), len(set(here["run_id"]) & flagged))
    assert len(spans) == 1
    reads = [sql for sql, _ in fake.calls if re.search(r"(FROM|JOIN) ml_maintenance_scores", sql)]
    assert len(reads) == 2      # no extra SQL for the sparkline


def test_the_blocks_of_no_run():
    a = {"machine_id": "MC01"}
    run = lambda mid, start, flagged: {"machine_id": mid, "run_start": start,  # noqa: E731
                                       "types": {"No Failure": 5, **({"Power Failure": 2} if flagged else {})}}
    machines.run_blocks([a], [run("MC01", "2026-10-13 22:00:00", True), run("MC01", "2026-10-20", False),
                              run("MC01", "2026-10-26", True), run("MC09", "2026-10-13", True), run("MC01", None, True)],
                        "2026-10-26")
    assert [(b["runs"], b["flagged_runs"]) for b in a["blocks"]] == [(0, 0)] * 12 + [(2, 1)]
    machines.run_blocks([a], [], None)
    assert a["blocks"] == []


def test_the_machine_types():
    assert machines.type_of("CNC lathe") == "turning" and machines.type_of("Turning centre") == "turning"
    assert machines.type_of("Vertical machining centre") == "machining" and machines.type_of("VMC") == "machining"
    assert machines.type_of("Press") is None and machines.type_of(None) is None


# ---------- one machine's runs of one category ----------

def test_a_fault_category_top_3_then_5_more(copy, result):  # noqa: F811
    copy()
    for machine_id in ("MC01", "MC03"):
        cat = next(c for t in machines.machines()["types"] for m in t["machines"] if m["machine_id"] == machine_id
                   for c in m["categories"] if c["key"] != "normal")
        expected = _expected_runs(result, machine_id, cat["failure_type"])
        first = machines.machine_runs(machine_id.lower(), cat["key"])
        assert first["offset"] == 0 and first["limit"] == 3 and first["total"] == len(expected) == cat["runs"]
        assert first["machine"]["machine_id"] == machine_id and first["category"]["key"] == cat["key"]
        assert len(first["runs"]) == min(3, len(expected))
        rest = machines.machine_runs(machine_id, cat["key"], "3", "5")
        assert rest["offset"] == 3 and rest["limit"] == 5 and len(rest["runs"]) == max(0, min(5, len(expected) - 3))
        everything = machines.machine_runs(machine_id, cat["key"], 0, machines.MAX_LIMIT)["runs"]
        assert [r["run_id"] for r in first["runs"] + rest["runs"]] == [r["run_id"] for r in everything][:len(first["runs"]) + len(rest["runs"])]
        for run in everything:
            assert run["flagged"] == expected[run["run_id"]]
        keys = [(-r["flagged"], -(r["max_probability"] or 0), r["run_id"]) for r in everything]
        assert keys == sorted(keys)                       # most flagged, then the highest probability first


def test_normal_runs_most_recent_first(copy, result):  # noqa: F811
    copy()
    reply = machines.machine_runs("MC02", "normal", 0, machines.MAX_LIMIT)
    expected = _expected_runs(result, "MC02", None)
    assert reply["total"] == len(expected) and {r["run_id"] for r in reply["runs"]} <= set(expected)
    starts = [r["run_start"] for r in reply["runs"]]
    assert starts == sorted(starts, reverse=True)
    assert all(r["flagged"] == 0 for r in reply["runs"])


def test_the_part_of_each_run(copy, result):  # noqa: F811
    copy()
    runs = _frames(result[0])["sim_production_runs"].set_index("run_id")
    for machine_id in ("MC01", "MC04"):
        for cat in ("normal", "tool_wear", "heat_dissipation", "power", "overstrain"):
            for run in machines.machine_runs(machine_id, cat, 0, machines.MAX_LIMIT)["runs"]:
                product = runs.loc[run["run_id"], "product_code"]
                assert run["product_code"] == product
                if BOM["machined_of"][product]:
                    assert run["part"]["code"] in BOM["machined_of"][product]
                    assert not BANNED.search(run["part"]["name"]) and " from " not in run["part"]["name"]
                else:
                    assert run["part"] is None
    # the same run gets the same part every time
    a = machines.machine_runs("MC01", "normal")
    machines.clear_cache()
    assert machines.machine_runs("MC01", "normal") == a


def test_the_part_is_stable_turned_for_a_turning_centre_others_for_a_machining_centre():
    machined, items = BOM["machined_of"], BOM["data"]["item"]
    turned = {"MC-GCSH-01", "MC-GCRT-02"}
    picks = {machines.part_for(f"R{n:04d}", "FG01116", machined, turned, items)["code"] for n in range(1, 20)}
    assert picks == turned
    picks = {machines.part_for(f"R{n:04d}", "FG01116", machined, turned, items, "machining")["code"] for n in range(1, 20)}
    assert picks == {"MC-GCCV-03"}
    assert machines.part_for("R0003", "FG01116", machined, turned, items) == \
        machines.part_for("R0003", "FG01116", machined, turned, items)
    # no turning operation known: every machined component may be picked
    assert {machines.part_for(f"R{n:04d}", "FG01116", machined, set(), items)["code"] for n in range(1, 20)} == \
        set(machined["FG01116"])
    # only turned components: a machining centre still gets one of them
    assert machines.part_for("R0002", "FG01656", machined, {"MC-YPCV-09"}, items, "machining") == \
        {"code": "MC-YPCV-09", "name": "Spare cover plate"}
    assert machines.part_for("R0001", "FG00006", machined, turned, items) is None
    assert machines.part_for("R0001", "FG09999", machined, turned, items) is None


def test_a_run_has_the_same_part_on_its_row_its_page_and_the_product_list(client, user, copy, result):  # noqa: F811
    """23-Dec (owner): the run page names the part of the row that was opened - for both machine types, also when the
    run's address is opened directly (the part is in the run's own reply)."""
    copy()
    client.force_login(user)
    listed = {}
    for machine_id in ("MC01", "MC02", "MC03", "MC04"):
        for cat in machines.CATEGORY_OF:
            for run in machines.machine_runs(machine_id, cat, 0, machines.MAX_LIMIT)["runs"]:
                listed[run["run_id"]] = (machine_id, run["part"])
    every = {r["run_id"]: r["part"] for r in api_get(client, "api_maintenance_runs").json()["runs"]}
    assert listed and all(every[run_id] == part for run_id, (_, part) in listed.items())
    # the run page's own reply: some runs of each machine, with a part and without one
    for machine_id in ("MC01", "MC02", "MC03", "MC04"):
        mine = [(run_id, part) for run_id, (mid, part) in sorted(listed.items()) if mid == machine_id]
        assert any(part for _, part in mine)
        for run_id, part in mine[:3] + [m for m in mine if m[1] is None][:1]:
            machines.clear_cache()
            assert api_get(client, "api_maintenance_run", data={"id": run_id}).json()["run"]["part"] == part


@pytest.mark.django_db
def test_no_bom_no_routing_still_answers(copy):
    copy(bom=None, routing=False)
    reply = machines.machine_runs("MC02", "normal")
    assert reply["runs"] and all(r["part"] is None for r in reply["runs"])
    assert machines.run_detail(reply["runs"][0]["run_id"])["run"]["part"] is None
    assert all(r["part"] is None for r in machines.runs("MC02")["runs"])


def test_bad_values(copy):
    copy()
    for args in (("x' OR 1=1 --", "power"), ("", "power"), ("MC01", "fire"), ("MC01", "power; DROP"),
                 ("MC01", ""), ("MC01", "power", "-1"), ("MC01", "power", "two"), ("MC01", "power", "0", "0"),
                 ("MC01", "power", "0", str(machines.MAX_LIMIT + 1)), ("MC01", "power", "1.5")):
        with pytest.raises(machines.BadRequest):
            machines.machine_runs(*args)
    with pytest.raises(machines.NotFound):
        machines.machine_runs("MC09", "power")
    # past the end: an empty page, not an error
    assert machines.machine_runs("MC01", "normal", "500")["runs"] == []


def test_the_machine_id_is_a_driver_parameter(copy):
    fake = copy()
    machines.machine_runs("MC03", "power")
    for sql, params in fake.calls:
        assert "MC03" not in sql
    assert any(params == ("MC03", "MC03") for _, params in fake.calls)


# ---------- the API ----------

def test_the_api(client, user, copy):
    copy()
    for name in ("api_maintenance_machines", "api_maintenance_machine_runs"):
        assert api_get(client, name).status_code == 401
    client.force_login(user)
    for name in ("api_maintenance_machines", "api_maintenance_machine_runs"):
        assert api_post(client, name, {}).status_code == 405
    body = api_get(client, "api_maintenance_machines").json()
    assert set(body) == {"ready", "types", "error"} and body["ready"] is True
    runs = api_get(client, "api_maintenance_machine_runs", data={"id": "MC03", "category": "normal"}).json()
    assert set(runs) == {"machine", "category", "runs", "offset", "limit", "total", "error"}
    assert runs["machine"]["machine_id"] == "MC03" and len(runs["runs"]) == min(3, runs["total"])
    more = api_get(client, "api_maintenance_machine_runs",
                   data={"id": "MC03", "category": "normal", "offset": "3", "limit": "5"}).json()
    assert more["offset"] == 3 and len(more["runs"]) == max(0, min(5, runs["total"] - 3))
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "MC09", "category": "normal"})
    assert r.status_code == 404 and r.json()["runs"] == []
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "Lathe 1", "category": "normal"})
    assert r.status_code == 400 and r.json()["error"] == maintenance.BAD_MACHINE
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "MC01", "category": "fire"})
    assert r.status_code == 400 and r.json()["error"] == machines.BAD_CATEGORY
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "MC01", "category": "power", "limit": "99"})
    assert r.status_code == 400 and r.json()["error"] == machines.BAD_LIMIT
    # no data-source words in what the page shows
    assert not BANNED.search(str(body) + str(runs) + str(more))


def test_the_old_turning_addresses_are_gone(client, user):
    client.force_login(user)
    for path in ("/api/maintenance/turning", "/api/maintenance/turning/machine?id=MC01"):
        assert client.get(path).status_code == 404


def test_before_the_first_ml_run(client, user, copy):
    copy({"ml_run_log": [{"run_id": 1, "scenario": "reorder_plan", "run_at": RUN_AT}]})
    client.force_login(user)
    assert api_get(client, "api_maintenance_machines").json() == {"ready": False, "types": [], "error": None}
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "MC01", "category": "normal"})
    assert r.status_code == 404


def test_mysql_down_is_a_503(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    machines.clear_cache()
    client.force_login(user)
    r = api_get(client, "api_maintenance_machines")
    assert r.status_code == 503 and r.json()["types"] == [] and r.json()["error"] == maintenance.MYSQL_DOWN
    r = api_get(client, "api_maintenance_machine_runs", data={"id": "MC01", "category": "power"})
    assert r.status_code == 503 and r.json()["runs"] == []


def test_the_renamed_machines_in_the_other_replies():
    assert maintenance.turning_name("CNC Lathe L-01") == "Turning centre L-01"
    assert maintenance.turning_name("CNC lathe") == "Turning centre"
    assert maintenance.turning_name("Machining Centre VMC-03") == "Machining Centre VMC-03"
    assert maintenance.turning_name(None) is None
    assert maintenance.is_turning("CNC lathe") and maintenance.is_turning("Turning centre")
    assert not maintenance.is_turning("Vertical machining centre") and not maintenance.is_turning(None)
