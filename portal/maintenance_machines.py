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
               "label" ("MC01 (newer)"), "categories": [category], "blocks": [run block]}
    run block = {"period": "2026-10-12", "to": "2026-10-25", "runs", "flagged_runs"} - 24-Dec (the page's sparkline per
              machine): the machine's scored runs and flagged runs per 14-day block of their start, over the same
              HISTORY blocks as the forecast chart (a block without a run 0). Counted from the runs already read - no
              extra SQL.
    category = {"key": "normal" | "tool_wear" | "heat_dissipation" | "power" | "overstrain", "failure_type", "name",
                "runs", "readings"} - only the categories with runs: Normal first, then the fault types by runs, then
                flagged readings (most first). Normal = a run where the model flags no reading; a fault type = a run
                with at least one reading flagged as that type (one run can be in several fault types).
    forecast = {"period": "14 days", "method", "horizon", "as_of", "average_blocks", "series": [{"machine_id", "label",
                "age", "history": [{"period": "2026-10-12", "to": "2026-10-25", "readings", "flagged", "rate_pct"}],
                "forecast": [{"period", "to", "rate_pct"}]}]} - period / to: the first and last day of the 14-day block.
                history: always the last HISTORY complete blocks, the same for every machine (a block without a
                reading: readings 0 and rate_pct null - a gap, never 0 %); forecast: the HORIZON blocks after them, the
                first one = "next 14 days". as_of: the day of the newest reading of any machine. Only the machines
                with readings in the averaged blocks (one usable machine: its line alone); none: null.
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
14-day blocks (24-Dec, owner: 14 days instead of quarters): fixed blocks of BLOCK_DAYS days counted from Monday
01-Apr-2024 (BLOCK_START) - block 0 = 01-Apr to 14-Apr-2024, every block Monday to the second Sunday, across the
year end, the same for every machine and never moving with today's date. ml/maintenance.py fills the same blocks. A
block is complete when the data reaches its last day (as_of); the block still running is not in the history nor in
the average - it is the first forecast block.
Forecast (24-Dec): per block, the share of a machine's readings the model flags as any fault (%). The forecast is the
machine's average of the last AVERAGE_BLOCKS complete blocks (26 = one year): all flagged readings / all readings,
the same value for each block ahead. Why not the straight line of the quarters: a block holds only 1 or 2 runs (48 or
96 readings), so its share jumps between 0 and about 15 % and a line follows the last jumps. Tried on the machine
data (forecast of the next 4 blocks from each of 32 past blocks), the one-year average missed by 4.7 points on
average, a line by 5.0 (one year) to 6.7 (6 blocks). Every reading counts the same, so one block moves the average
little, a block without a run changes nothing and the result is always within 0-100 %. It says what is usual for the
machine; it does not say when a fault comes.

Errors as maintenance.py: MySQL down -> Unavailable (503); a value that cannot be a machine id / category / offset /
limit -> BadRequest (400); a machine not in sim_machines (or of another type) -> NotFound (404); the tables not there
yet -> ready false (machines) / NotFound (machine_runs).
"""
import datetime
import re
import threading
import time

from . import graph_bom, maintenance
from .maintenance import BadRequest, NotFound, Unavailable, is_turning, turning_name
from .rag import warehouse

__all__ = ("BadRequest", "NotFound", "Unavailable", "machines", "machine_runs", "runs", "run_detail", "clear_cache",
           "part_for", "expected_rate", "block_of", "block_days", "last_complete", "run_blocks")

BLOCK_START = datetime.date(2024, 4, 1)   # a Monday; the same as ml/maintenance.py
BLOCK_DAYS = 14
HISTORY = 13                     # complete blocks shown (6 months)
HORIZON = 4                      # blocks ahead (8 weeks)
AVERAGE_BLOCKS = 26              # complete blocks the forecast averages (one year)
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
# per day, not per block: the blocks are worked out here, one rule for the readings and the runs
DAYS_SQL = (
    "SELECT machine_id, DATE(reading_time) AS day, COUNT(*) AS readings, "
    "COALESCE(SUM(predicted_failure_type <> %s), 0) AS flagged FROM ml_maintenance_scores "
    "GROUP BY machine_id, DATE(reading_time) ORDER BY machine_id, day")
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


def _day(stamp):
    """The date of a date / datetime or its text ('2026-03-11 06:00:00'); None without a date."""
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(stamp or ""))
    if not match:
        return None
    try:
        return datetime.date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def block_of(stamp):
    """The number of the 14-day block a time is in (0 = the 14 days from BLOCK_START); None without a date."""
    day = _day(stamp)
    return None if day is None else (day - BLOCK_START).days // BLOCK_DAYS


def block_days(block):
    """{"period": first day, "to": last day} of a block, as text."""
    first = BLOCK_START + datetime.timedelta(days=BLOCK_DAYS * block)
    return {"period": first.isoformat(), "to": (first + datetime.timedelta(days=BLOCK_DAYS - 1)).isoformat()}


def last_complete(as_of):
    """The last block that is complete when the data goes up to `as_of` (its last day is reached)."""
    return block_of(_day(as_of) + datetime.timedelta(days=1)) - 1


def expected_rate(counts):
    """The forecast (%) from [(readings, flagged)] of the averaged blocks: all flagged / all readings; None without a
    reading."""
    readings = sum(n for n, _ in counts)
    return round(100.0 * sum(flagged for _, flagged in counts) / readings, 2) if readings else None


def _forecast(machines, days, as_of):
    """The type's forecast (see the module text) from the readings per day; as_of = the newest reading's day."""
    if as_of is None:
        return None
    per = {m["machine_id"]: {} for m in machines}
    for row in days:
        blocks, at = per.get(row["machine_id"]), block_of(row["day"])
        if blocks is None or at is None:
            continue
        hit = blocks.setdefault(at, [0, 0])
        hit[0] += int(row["readings"] or 0)
        hit[1] += int(row["flagged"] or 0)
    last = last_complete(as_of)
    series = []
    for machine in machines:
        blocks = per[machine["machine_id"]]
        rate = expected_rate([blocks[b] for b in range(last - AVERAGE_BLOCKS + 1, last + 1) if b in blocks])
        if rate is None:
            continue
        history = []
        for b in range(last - HISTORY + 1, last + 1):
            readings, flagged = blocks.get(b, (0, 0))
            history.append({**block_days(b), "readings": readings, "flagged": flagged,
                            "rate_pct": round(100.0 * flagged / readings, 2) if readings else None})
        series.append({"machine_id": machine["machine_id"], "label": machine["label"], "age": machine["age"],
                       "history": history,
                       "forecast": [{**block_days(last + k), "rate_pct": rate} for k in range(1, HORIZON + 1)]})
    if not series:
        return None
    return {"period": f"{BLOCK_DAYS} days", "method": "average of the last year", "horizon": HORIZON,
            "as_of": _day(as_of).isoformat(), "average_blocks": AVERAGE_BLOCKS, "series": series}


def run_blocks(machines_of_type, runs, as_of):
    """Set each machine's "blocks" (see the module text) from its scored runs (`runs`: _runs_of values)."""
    per = {m["machine_id"]: {} for m in machines_of_type}
    for run in runs:
        counts, at = per.get(run["machine_id"]), block_of(run["run_start"])
        if counts is None or at is None:
            continue
        hit = counts.setdefault(at, [0, 0])
        hit[0] += 1
        hit[1] += 1 if _flagged(run) else 0
    last = None if as_of is None else last_complete(as_of)
    span = [] if last is None else range(last - HISTORY + 1, last + 1)
    for m in machines_of_type:
        counts = per[m["machine_id"]]
        m["blocks"] = [{**block_days(b), "runs": counts.get(b, (0, 0))[0], "flagged_runs": counts.get(b, (0, 0))[1]}
                       for b in span]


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
        days = maintenance._rows(DAYS_SQL, (maintenance.NORMAL,), MAX_ROWS)
        as_of = max((d for d in (_day(row["day"]) for row in days) if d), default=None)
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
            run_blocks(of_type, runs.values(), as_of)
            types.append({"key": key, "name": name, "runs": sum(m["runs"] for m in of_type),
                          "flagged_runs": sum(m["flagged_runs"] for m in of_type), "machines": of_type,
                          "forecast": _forecast(of_type, days, as_of)})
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
