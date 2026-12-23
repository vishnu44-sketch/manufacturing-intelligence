"""22-Dec (owner, both machine types): the Machines flow of the Machine Health page - read-only, fixed SQL, no AI call,
nothing written. It replaces the Turning centre section (the old maintenance_turning.py; its logic lives on here,
generalised from the turning centres to every machine type).

The page: "Machines" with one card per machine type (Turning centre, Machining Centre); a type opens its machines, a
machine its categories (Normal and the fault types it has runs of), a category its runs - the top 3 first, then 5 more
per click - each run shown as the PART it made (not the finished product), and the newer vs older failure forecast of
the machine's type.

machines()     GET /api/maintenance/machines
    {"ready", "types": [type], "error"}
    type = {"key": "turning" | "machining", "name": "Turning centre" | "Machining Centre", "runs", "flagged_runs",
            "machines": [machine], "forecast": forecast | None}
    machine = {"machine_id", "machine_name" ("Turning centre L-01"), "machine_type", "type_key", "runs",
               "flagged_runs", "flagged_readings", "first_run", "last_run", "age": "newer" | "older" | null,
               "label" ("MC01 (newer)"), "categories": [category], "quarters": [quarter]}
    quarter = {"period": "2025-Q1", "runs", "flagged_runs"} - 22-Dec (the page's sparkline per machine): the machine's
              scored runs and flagged runs per quarter of their start, over every quarter from the first to the last
              one of its TYPE (the same quarters for each machine of a type, a quarter without runs 0; at most
              MAX_QUARTERS, the latest kept). Counted from the runs already read - no extra SQL.
    category = {"key": "normal" | "tool_wear" | "heat_dissipation" | "power" | "overstrain", "failure_type", "name",
                "runs", "readings"} - only the categories with runs: Normal first, then the fault types by runs, then
                flagged readings (most first). Normal = a run where the model flags no reading; a fault type = a run
                with at least one reading flagged as that type (one run can be in several fault types).
    forecast = {"period": "quarter", "method", "horizon", "series": [{"machine_id", "label", "age",
                "history": [{"period": "2025-Q1", "readings", "flagged", "rate_pct"}], "forecast": [{"period",
                "rate_pct"}]}]} - only the machines with readings (one usable machine: its line alone); none: null.
machine_runs(id, category, offset, limit)   GET /api/maintenance/machine/runs?id=MC03&category=power&offset=3&limit=5
    {"machine" (as above, without categories), "category", "runs": [run], "offset", "limit", "total", "error"}
    run = {"run_id", "run_start", "run_end", "readings", "flagged" (readings flagged as this category; 0 for Normal),
           "max_probability" (the highest fault probability of those readings - for Normal of every reading),
           "in_test", "part": {"code", "name"} | null, "product_code"}
    Ranked: a fault type by most flagged readings, then the highest fault probability, then the run id; Normal by the
    most recent run first. offset 0 and limit 3 by default; limit at most MAX_LIMIT.

runs(machine, product) / run_detail(id)     GET /api/maintenance/runs and /api/maintenance/run
    23-Dec (owner: the run page names the part, not the product): the replies of maintenance.py, each run with its
    "part" ({"code", "name"} | null) - the same lookup as machine_runs, so a run has one part everywhere.

Machine types: a type that says lathe / turning is a Turning centre (maintenance.is_turning); one that says machining /
milling / VMC a Machining Centre. A machine of another type is left out.
New vs older: sim_machines has no install date, so the machine of a type whose first production run is later is the
newer one (a tie: the higher machine id); a type with one dated machine has no age.
Run -> part: the runs are stored against the finished product (sim_production_runs.product_code). The part is a
machined component of that product's bill of materials in force (graph_bom.index: machined components anywhere below
it): a turning centre prefers the components whose routing has a turning operation, a machining centre the ones without
(no such component: every machined one). One is picked per run, stable (the run number modulo the candidates, sorted by
code). No BOM (not loaded) or no machined component -> part null (the page shows "Part unavailable"); the finished
product code stays in the reply, never the main label.
Forecast: per quarter, the share of a machine's readings the model flags as any fault (%); a straight-line trend
(least squares, numpy) over the quarters with readings, HORIZON quarters ahead of the type's last quarter with data,
held to 0-100 %. One quarter only: a flat line.

Errors as maintenance.py: MySQL down -> Unavailable (503); a value that cannot be a machine id / category / offset /
limit -> BadRequest (400); a machine not in sim_machines (or of another type) -> NotFound (404); the tables not there
yet -> ready false (machines) / NotFound (machine_runs).
"""
import re
import threading
import time

import numpy as np

from . import graph_bom, maintenance
from .maintenance import BadRequest, NotFound, Unavailable, is_turning, turning_name
from .rag import warehouse

__all__ = ("BadRequest", "NotFound", "Unavailable", "machines", "machine_runs", "runs", "run_detail", "clear_cache",
           "part_for", "trend", "quarter_of", "run_quarters")

HORIZON = 4                      # quarters ahead
MAX_QUARTERS = 40                # the sparkline's quarters per machine (the latest kept)
CACHE_SECONDS = 120
FIRST_RUNS, MAX_LIMIT, MAX_OFFSET = 3, 20, 100_000
MAX_ROWS = 50_000

TYPES = (("turning", "Turning centre"), ("machining", "Machining Centre"))
_MACHINING_TYPE = re.compile(r"machining|milling|\bvmc\b", re.I)

NORMAL_KEY = "normal"
CATEGORIES = ((NORMAL_KEY, maintenance.NORMAL, "Normal"), ("tool_wear", "Tool Wear Failure", "Tool wear"),
              ("heat_dissipation", "Heat Dissipation Failure", "Heat dissipation"),
              ("power", "Power Failure", "Power"), ("overstrain", "Overstrain Failure", "Overstrain"))
CATEGORY_OF = {key: (failure, name) for key, failure, name in CATEGORIES}
BAD_CATEGORY = "Choose a category: normal, tool_wear, heat_dissipation, power or overstrain."
BAD_OFFSET = "offset must be a whole number from 0."
BAD_LIMIT = f"limit must be a whole number from 1 to {MAX_LIMIT}."
NO_MACHINE = "There is no machine {machine}."

MACHINES_SQL = (
    "SELECT m.machine_id, m.machine_name, m.machine_type, COUNT(r.run_id) AS runs, MIN(r.run_start) AS first_run, "
    "MAX(r.run_end) AS last_run FROM sim_machines m LEFT JOIN sim_production_runs r ON r.machine_id = m.machine_id "
    "GROUP BY m.machine_id, m.machine_name, m.machine_type ORDER BY m.machine_id")
# one row per run and predicted condition: its readings and their highest fault probability
RUN_TYPES_SQL = (
    "SELECT r.machine_id, r.run_id, r.product_code, r.run_start, r.run_end, s.predicted_failure_type, "
    "COUNT(s.reading_id) AS readings, MAX(s.fault_probability) AS max_probability, MAX(s.in_test) AS in_test "
    "FROM sim_production_runs r JOIN ml_maintenance_scores s ON s.run_id = r.run_id "
    "WHERE (%s = '' OR r.machine_id = %s) "
    "GROUP BY r.machine_id, r.run_id, r.product_code, r.run_start, r.run_end, s.predicted_failure_type "
    "ORDER BY r.machine_id, r.run_start, r.run_id")
QUARTERS_SQL = (
    "SELECT machine_id, YEAR(reading_time) AS y, QUARTER(reading_time) AS q, COUNT(*) AS readings, "
    "COALESCE(SUM(predicted_failure_type <> %s), 0) AS flagged FROM ml_maintenance_scores "
    "GROUP BY machine_id, YEAR(reading_time), QUARTER(reading_time) ORDER BY machine_id, y, q")
TURNED_SQL = (
    "SELECT DISTINCT r.item_code FROM sim_routings r JOIN sim_routing_operations o ON o.routing_id = r.routing_id "
    "WHERE LOWER(o.description) LIKE %s")
ROUTING_TABLES = ("sim_routings", "sim_routing_operations")

_lock = threading.Lock()
_cache = {}


def clear_cache():
    with _lock:
        _cache.clear()


def _cached(key, make):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value)
    return value


def type_of(machine_type):
    """'turning' / 'machining' for a machine type, None for another kind."""
    if is_turning(machine_type):
        return "turning"
    if machine_type and _MACHINING_TYPE.search(str(machine_type)):
        return "machining"
    return None


# ---------- the runs per condition ----------

def _runs_of(rows):
    """{run_id: run} from the RUN_TYPES_SQL rows: readings, per-condition readings and highest probabilities."""
    runs = {}
    for row in rows:
        run = runs.setdefault(row["run_id"], {
            "machine_id": row["machine_id"], "run_id": row["run_id"], "product_code": row["product_code"],
            "run_start": row["run_start"], "run_end": row["run_end"], "readings": 0, "in_test": False,
            "types": {}, "probability": {}, "max_probability": None})
        readings = int(row["readings"] or 0)
        failure = row.get("predicted_failure_type")
        run["readings"] += readings
        run["in_test"] = run["in_test"] or row.get("in_test") == "Y"
        run["types"][failure] = run["types"].get(failure, 0) + readings
        p = row.get("max_probability")
        if p is not None:
            p = float(p)
            run["probability"][failure] = max(p, run["probability"].get(failure, p))
            run["max_probability"] = p if run["max_probability"] is None else max(p, run["max_probability"])
    return runs


def _flagged(run):
    return sum(n for failure, n in run["types"].items() if failure != maintenance.NORMAL)


def _in_category(run, key):
    failure = CATEGORY_OF[key][0]
    if key == NORMAL_KEY:
        return _flagged(run) == 0
    return run["types"].get(failure, 0) > 0


def _categories(runs):
    """The categories with runs of one machine's runs: Normal first, then the fault types by runs / readings."""
    out = []
    for order, (key, failure, name) in enumerate(CATEGORIES):
        mine = [run for run in runs if _in_category(run, key)]
        if not mine:
            continue
        readings = sum(run["readings"] if key == NORMAL_KEY else run["types"][failure] for run in mine)
        out.append((0 if key == NORMAL_KEY else 1, -len(mine), -readings, order,
                    {"key": key, "failure_type": failure, "name": name, "runs": len(mine), "readings": readings}))
    return [entry[-1] for entry in sorted(out, key=lambda e: e[:4])]


# ---------- the machines ----------

def _machine_rows():
    """Every machine of a known type with its counts; the newer / older label within its type."""
    machines = []
    for row in maintenance._rows(MACHINES_SQL):
        key = type_of(row.get("machine_type"))
        if key is None:
            continue
        machines.append({"machine_id": row["machine_id"], "machine_name": turning_name(row["machine_name"]),
                         "machine_type": turning_name(row["machine_type"]), "type_key": key,
                         "runs": int(row["runs"] or 0), "flagged_runs": 0, "flagged_readings": 0,
                         "first_run": row.get("first_run"), "last_run": row.get("last_run"),
                         "age": None, "label": row["machine_id"]})
    for key, _ in TYPES:
        dated = [m for m in machines if m["type_key"] == key and m["first_run"]]
        if len(dated) < 2:
            continue
        order = sorted(dated, key=lambda m: (m["first_run"], m["machine_id"]))
        for m in order:
            m["age"] = "older"
        order[-1]["age"] = "newer"
        for m in order:
            m["label"] = f"{m['machine_id']} ({m['age']})"
    return machines


def _quarter(y, q):
    return f"{int(y)}-Q{int(q)}"


def _next_quarters(y, q, n):
    out = []
    y, q = int(y), int(q)
    for _ in range(n):
        q += 1
        if q > 4:
            y, q = y + 1, 1
        out.append((y, q))
    return out


def trend(rates, steps):
    """A straight-line trend of `rates` (one per step 0, 1, ... with gaps allowed: [(step, rate)]) `steps` ahead of
    the last step: [(step, rate)] held to 0-100. One point: flat. None: []."""
    if not rates:
        return []
    last = max(step for step, _ in rates)
    if len(rates) == 1:
        level = rates[0][1]
        fit = lambda x: level  # noqa: E731
    else:
        xs = np.array([step for step, _ in rates], dtype=float)
        ys = np.array([rate for _, rate in rates], dtype=float)
        slope, intercept = np.polyfit(xs, ys, 1)
        fit = lambda x: slope * x + intercept  # noqa: E731
    return [(last + k, round(float(min(100.0, max(0.0, fit(last + k)))), 2)) for k in range(1, steps + 1)]


def _forecast(machines, quarters):
    """The type's forecast (see the module text): only the machines with readings; none -> None."""
    ids = {m["machine_id"]: m for m in machines}
    by_machine = {}
    for row in quarters:
        if row["machine_id"] in ids:
            by_machine.setdefault(row["machine_id"], []).append(row)
    every = [(int(r["y"]), int(r["q"])) for rows in by_machine.values() for r in rows]
    if not every:
        return None
    first, last = min(every), max(every)
    step_of = lambda y, q: (y - first[0]) * 4 + (q - first[1])  # noqa: E731
    ahead = _next_quarters(*last, HORIZON)
    series = []
    for machine_id, machine in ids.items():
        rows = by_machine.get(machine_id)
        if not rows:
            continue
        history = []
        for r in rows:
            readings, flagged = int(r["readings"] or 0), int(r["flagged"] or 0)
            history.append({"period": _quarter(r["y"], r["q"]), "readings": readings, "flagged": flagged,
                            "rate_pct": round(100.0 * flagged / readings, 2) if readings else None})
        points = [(step_of(int(r["y"]), int(r["q"])), h["rate_pct"]) for r, h in zip(rows, history)
                  if h["rate_pct"] is not None]
        # each machine's own trend, read at the common quarters ahead of the type's last quarter
        fitted = dict(trend(points, step_of(*ahead[-1]) - max(p for p, _ in points))) if points else {}
        forecast = [{"period": _quarter(y, q), "rate_pct": fitted.get(step_of(y, q))} for y, q in ahead] if fitted else []
        series.append({"machine_id": machine_id, "label": machine["label"], "age": machine["age"],
                       "history": history, "forecast": forecast})
    if not series:
        return None
    return {"period": "quarter", "method": "linear trend", "horizon": HORIZON, "series": series}


def quarter_of(stamp):
    """(year, quarter) of a run start - a datetime or its text ('2026-03-11 06:00:00'); None without a date."""
    match = re.match(r"(\d{4})-(\d{2})", str(stamp or ""))
    if not match or not 1 <= int(match.group(2)) <= 12:
        return None
    return int(match.group(1)), (int(match.group(2)) - 1) // 3 + 1


def run_quarters(machines_of_type, runs):
    """Set each machine's "quarters" (see the module text) from its scored runs (`runs`: _runs_of values)."""
    per = {m["machine_id"]: {} for m in machines_of_type}
    for run in runs:
        counts = per.get(run["machine_id"])
        at = quarter_of(run["run_start"])
        if counts is None or at is None:
            continue
        hit = counts.setdefault(at, [0, 0])
        hit[0] += 1
        hit[1] += 1 if _flagged(run) else 0
    every = [at for counts in per.values() for at in counts]
    span = []
    if every:
        span = [min(every)]
        while span[-1] < max(every):
            span += _next_quarters(*span[-1], 1)
        span = span[-MAX_QUARTERS:]
    for m in machines_of_type:
        counts = per[m["machine_id"]]
        m["quarters"] = [{"period": _quarter(y, q), "runs": counts.get((y, q), [0, 0])[0],
                          "flagged_runs": counts.get((y, q), [0, 0])[1]} for y, q in span]


def _ready():
    found = maintenance.tables()
    return maintenance._ready(found), found


def machines():
    """The /api/maintenance/machines reply (see the module text)."""
    ready, _ = _ready()
    if not ready:
        return {"ready": False, "types": [], "error": None}

    def make():
        rows = _machine_rows()
        runs = _runs_of(maintenance._rows(RUN_TYPES_SQL, ("", ""), MAX_ROWS))
        quarters = maintenance._rows(QUARTERS_SQL, (maintenance.NORMAL,), 5000)
        for m in rows:
            mine = [run for run in runs.values() if run["machine_id"] == m["machine_id"]]
            m["flagged_runs"] = sum(1 for run in mine if _flagged(run))
            m["flagged_readings"] = sum(_flagged(run) for run in mine)
            m["categories"] = _categories(mine)
        types = []
        for key, name in TYPES:
            of_type = [m for m in rows if m["type_key"] == key]
            if not of_type:
                continue
            run_quarters(of_type, runs.values())
            types.append({"key": key, "name": name, "runs": sum(m["runs"] for m in of_type),
                          "flagged_runs": sum(m["flagged_runs"] for m in of_type), "machines": of_type,
                          "forecast": _forecast(of_type, quarters)})
        return {"ready": bool(types), "types": types, "error": None}
    return _cached(("machines",), make)


# ---------- one machine's runs of one category ----------

def _parts_index(found):
    """(machined parts of each finished product, the items with a turning operation, the BOM items) - ({}, set(), {})
    without a BOM; no routing tables: no turning operation known."""
    try:
        ix = graph_bom.index()
    except graph_bom.NotReady:
        return {}, set(), {}
    except warehouse.WarehouseUnavailable as exc:
        raise Unavailable(maintenance.MYSQL_DOWN) from exc
    turned = set()
    if all(name in found for name in ROUTING_TABLES):
        turned = {str(r["item_code"]) for r in maintenance._rows(TURNED_SQL, ("%turning%",), MAX_ROWS)}
    return ix["machined_of"], turned, ix["data"]["item"]


def part_for(run_id, product_code, machined_of, turned, items, type_key="turning"):
    """The machined part a run made (see the module text): {"code", "name"} or None."""
    parts = sorted(machined_of.get(product_code, ()))
    if not parts:
        return None
    if type_key == "turning":
        candidates = [p for p in parts if p in turned] or parts
    else:
        candidates = [p for p in parts if p not in turned] or parts
    number = int(re.sub(r"\D", "", str(run_id)) or 0)
    code = candidates[number % len(candidates)]
    name = graph_bom.plain_name((items.get(code) or {}).get("description")) or code
    return {"code": code, "name": name.split(" from ")[0].strip() or name}


def _whole(value, default, low, high, message):
    """A query value as a whole number in low..high ('' / None -> default); anything else -> BadRequest."""
    text = str(value).strip() if value is not None else ""
    if not text:
        return default
    if not re.fullmatch(r"\d{1,7}", text):
        raise BadRequest(message)
    number = int(text)
    if not low <= number <= high:
        raise BadRequest(message)
    return number


def _rank(runs, key):
    failure = CATEGORY_OF[key][0]
    if key == NORMAL_KEY:
        return sorted(runs, key=lambda r: (str(r["run_start"] or ""), r["run_id"]), reverse=True)
    return sorted(runs, key=lambda r: (-r["types"].get(failure, 0), -(r["probability"].get(failure) or 0), r["run_id"]))


def machine_runs(machine_id, category, offset=None, limit=None):
    """The /api/maintenance/machine/runs reply (see the module text)."""
    machine_id = maintenance._code(machine_id, maintenance.MACHINE_ID, maintenance.BAD_MACHINE)
    if not machine_id:
        raise BadRequest(maintenance.BAD_MACHINE)
    key = (category or "").strip().lower()
    if key not in CATEGORY_OF:
        raise BadRequest(BAD_CATEGORY)
    offset = _whole(offset, 0, 0, MAX_OFFSET, BAD_OFFSET)
    limit = _whole(limit, FIRST_RUNS, 1, MAX_LIMIT, BAD_LIMIT)
    ready, found = _ready()
    if not ready:
        raise NotFound(maintenance.NOT_READY)

    def make():
        machine = next((m for m in _machine_rows() if m["machine_id"] == machine_id), None)
        if machine is None:
            raise NotFound(NO_MACHINE.format(machine=machine_id))
        runs = list(_runs_of(maintenance._rows(RUN_TYPES_SQL, (machine_id, machine_id), MAX_ROWS)).values())
        machine["flagged_runs"] = sum(1 for run in runs if _flagged(run))
        machine["flagged_readings"] = sum(_flagged(run) for run in runs)
        return machine, runs
    machine, runs = _cached(("runs", machine_id), make)
    failure, name = CATEGORY_OF[key]
    mine = _rank([run for run in runs if _in_category(run, key)], key)
    page = mine[offset:offset + limit]
    machined_of, turned, items = _parts_index(found) if page else ({}, set(), {})
    out = []
    for run in page:
        probability = run["max_probability"] if key == NORMAL_KEY else run["probability"].get(failure)
        out.append({"run_id": run["run_id"], "run_start": run["run_start"], "run_end": run["run_end"],
                    "readings": run["readings"], "flagged": 0 if key == NORMAL_KEY else run["types"].get(failure, 0),
                    "max_probability": round(probability, 4) if probability is not None else None,
                    "in_test": run["in_test"],
                    "part": part_for(run["run_id"], run["product_code"], machined_of, turned, items,
                                     machine["type_key"]),
                    "product_code": run["product_code"]})
    readings = sum(run["readings"] if key == NORMAL_KEY else run["types"][failure] for run in mine)
    return {"machine": machine, "category": {"key": key, "failure_type": failure, "name": name, "runs": len(mine),
                                             "readings": readings},
            "runs": out, "offset": offset, "limit": limit, "total": len(mine), "error": None}


# ---------- the runs of maintenance.py with their part ----------

def _with_parts(rows):
    """Each run row (run_id, machine_id, product_code) + "part": the part machine_runs shows for that run."""
    if not rows:
        return rows
    _, found = _ready()
    type_of_machine = {m["machine_id"]: m["type_key"] for m in _machine_rows()}
    machined_of, turned, items = _parts_index(found)
    for row in rows:
        key = type_of_machine.get(row["machine_id"])
        row["part"] = part_for(row["run_id"], row["product_code"], machined_of, turned, items, key) if key else None
    return rows


def runs(machine="", product=""):
    """The /api/maintenance/runs reply: maintenance.runs, each run with its part."""
    reply = maintenance.runs(machine, product)
    _with_parts(reply["runs"])
    return reply


def run_detail(run_id):
    """The /api/maintenance/run reply: maintenance.run_detail, the run with its part."""
    reply = maintenance.run_detail(run_id)
    _with_parts([reply["run"]])
    return reply
