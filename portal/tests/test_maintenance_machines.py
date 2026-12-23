"""22-Dec: the Machines flow of the Machine Health page (portal/maintenance_machines.py, maintenance_api.py) - it
replaces the Turning centre section (its tests moved here, generalised to both machine types).

- the types: Turning centre (MC01 / MC02, renamed from the CNC lathes) and Machining Centre (MC03 / MC04), each with
  its machines' runs and flagged runs, newer / older from the first run within the type
- the categories of a machine: Normal first (runs with nothing flagged), then the fault types with runs, by runs
- the forecast per type: per quarter, the flagged-reading rate, a straight-line trend ahead, held to 0-100 %
- one machine's runs of one category: failure types ranked by flagged readings then probability, Normal by the most
  recent run; a page at a time (offset / limit); the part each run made (a machined component of the product's BOM,
  stable per run; a turning centre prefers turned parts, a machining centre the others)
- the API: sign-in, GET only, 400 / 404, 503 when MySQL is down, ready false before the first ML run; the machine id
  and category are driver parameters / checked values, never SQL text

On the in-memory SQLite copy of the ML run of test_maintenance.py (YEAR / QUARTER added as SQLite functions); the BOM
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
    """The SQLite copy + MySQL's YEAR() / QUARTER() and the routing read."""

    def __init__(self, tables, routing=True):
        super().__init__(tables)
        self.conn.create_function("YEAR", 1, lambda v: _stamp(v).year if v else None)
        self.conn.create_function("QUARTER", 1, lambda v: (_stamp(v).month - 1) // 3 + 1 if v else None)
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


def test_the_forecast_per_type(copy, result):  # noqa: F811
    copy()
    for kind in machines.machines()["types"]:
        forecast = kind["forecast"]
        assert forecast["period"] == "quarter" and forecast["horizon"] == machines.HORIZON
        assert [s["machine_id"] for s in forecast["series"]] == [m["machine_id"] for m in kind["machines"]]
        for series in forecast["series"]:
            mine = _scores(result, series["machine_id"])
            assert sum(h["readings"] for h in series["history"]) == len(mine)
            assert sum(h["flagged"] for h in series["history"]) == int((mine["predicted_failure_type"] != "No Failure").sum())
            assert all(re.fullmatch(r"\d{4}-Q[1-4]", h["period"]) for h in series["history"] + series["forecast"])
            assert len(series["forecast"]) == machines.HORIZON
            assert all(0 <= f["rate_pct"] <= 100 for f in series["forecast"])
        a, b = forecast["series"]
        assert [f["period"] for f in a["forecast"]] == [f["period"] for f in b["forecast"]]


def test_one_usable_machine_has_its_forecast_alone(copy, result):  # noqa: F811
    tables = {**result[0]}
    tables["ml_maintenance_scores"] = [r for r in result[0]["ml_maintenance_scores"] if r["machine_id"] != "MC04"]
    copy(tables)
    machining = machines.machines()["types"][1]
    assert [s["machine_id"] for s in machining["forecast"]["series"]] == ["MC03"]
    assert machines._forecast([{"machine_id": "MC09", "label": "MC09", "age": None}], []) is None


def test_the_quarters_of_each_machine(copy, result):  # noqa: F811
    """22-Dec: the sparkline's runs and flagged runs per quarter: the same quarters for each machine of a type, from
    the type's first to its last quarter with runs, no gap; they add up to the machine's scored and flagged runs."""
    fake = copy()
    reply = machines.machines()
    runs = _frames(result[0])["sim_production_runs"]
    for kind in reply["types"]:
        spans = [[q["period"] for q in m["quarters"]] for m in kind["machines"]]
        assert spans[0] and all(span == spans[0] for span in spans)
        years = [(int(p[:4]), int(p[-1])) for p in spans[0]]
        assert all(re.fullmatch(r"\d{4}-Q[1-4]", p) for p in spans[0])
        assert all((b[0] - a[0]) * 4 + b[1] - a[1] == 1 for a, b in zip(years, years[1:]))   # every quarter, in order
        for m in kind["machines"]:
            scored = set(_scores(result, m["machine_id"])["run_id"])
            assert sum(q["runs"] for q in m["quarters"]) == len(scored)
            assert sum(q["flagged_runs"] for q in m["quarters"]) == m["flagged_runs"]
            assert all(0 <= q["flagged_runs"] <= q["runs"] for q in m["quarters"])
            starts = runs[runs["run_id"].isin(scored)]["run_start"].astype(str)
            first = machines.quarter_of(starts.min())
            assert first is not None and years[0] <= first
    # no extra SQL for the quarters: the same reads as before (machines, runs per condition, readings per quarter)
    assert not any("sim_production_runs" in sql and "QUARTER" in sql for sql, _ in fake.calls)


def test_the_quarter_helpers():
    assert machines.quarter_of(datetime.datetime(2026, 3, 11, 6)) == (2026, 1)
    assert machines.quarter_of("2025-12-01T06:00:00") == (2025, 4)
    assert machines.quarter_of("2025-07-01 06:00:00") == (2025, 3)
    assert machines.quarter_of(None) is None and machines.quarter_of("") is None and machines.quarter_of("2025-13-01") is None
    a = {"machine_id": "MC01"}
    b = {"machine_id": "MC02"}
    run = lambda mid, start, flagged: {"machine_id": mid, "run_start": start,  # noqa: E731
                                       "types": {"No Failure": 5, **({"Power Failure": 2} if flagged else {})}}
    machines.run_quarters([a, b], [run("MC01", "2025-02-01", True), run("MC01", "2025-03-01", False),
                                   run("MC02", "2025-10-01", True), run("MC09", "2024-01-01", True),
                                   run("MC02", None, True)])
    assert [q["period"] for q in a["quarters"]] == ["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4"]
    assert [(q["runs"], q["flagged_runs"]) for q in a["quarters"]] == [(2, 1), (0, 0), (0, 0), (0, 0)]
    assert [(q["runs"], q["flagged_runs"]) for q in b["quarters"]] == [(0, 0), (0, 0), (0, 0), (1, 1)]
    machines.run_quarters([a], [])
    assert a["quarters"] == []


def test_the_trend():
    assert machines.trend([], 3) == []
    assert machines.trend([(0, 5.0)], 2) == [(1, 5.0), (2, 5.0)]
    assert machines.trend([(0, 10.0), (1, 20.0), (3, 40.0)], 2) == [(4, 50.0), (5, 60.0)]
    assert machines.trend([(0, 90.0), (1, 99.0)], 2) == [(2, 100.0), (3, 100.0)]           # held to 100
    assert machines.trend([(0, 4.0), (1, 2.0)], 3)[-1] == (4, 0.0)                         # and to 0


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
