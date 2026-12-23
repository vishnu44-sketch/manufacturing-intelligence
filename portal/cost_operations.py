"""22-Dec: which operations (machining) each costed part needs, and on which machine - owner: "mention which part can
manufacture which operation or machining ... make sure to have that data to get insights".

A costed part (CadPart, e.g. RM0002 "Shaft FC200 type 2") is the raw stock of one or more MACHINED COMPONENTS in the
manufacturing BOM (e.g. MC-CPSH-RM0002 "Ground pump shaft"). Its operations come from three places, merged into one
list per part (each operation once, in the shop order of OPERATIONS):
1. "routing"     the approved routings of those machined components (sim_routings + sim_routing_operations +
                 sim_work_centres; the planned setup / run minutes are averaged over the components) - one fixed read
                 for all parts, kept CACHE_SECONDS (a failure FAILURE_SECONDS);
2. "cost_route"  the operations of the part's costing route (CostRoute in mi_app: e.g. milling, drilling, grinding);
3. "shape"       what the shape says (owner rule: fill a gap from existing data, never an empty card): from the STEP
                 file's face counts when the reader sent them (outer cylinders -> turning, end faces of a turned part
                 -> facing, holes -> drilling, bores -> boring, a prismatic part -> milling, a long turned part ->
                 grinding), else from the size alone (two equal sides = a turned part); deburring and inspection
                 close every machined routing.
Operation names are the shop's words (Turning, Facing, Milling ...), the machine is its class (a CNC lathe is shown as
"Turning centre"); no routing or work-centre codes are shown.

Replies
  for_parts(parts) -> {"status": "ok" | "partial" (the routings can't be read: cost route + shape only),
     "parts": [{"product_code", "description", "makes": [machined component names], "machined_items": int,
                "operations": [op], "sources": [..]}],
     "summary": {"parts": int, "with_operations": int, "from_routing": int, "turning_centre_parts": int,
                 "by_operation": [{"key", "name", "machine", "parts": int, "run_min_avg": float|None}]}}
  op = {"key", "name", "machine", "setup_min": float|None, "run_min": float|None, "work_centres": int, "source"}
  for_upload(product_code, geometry, features) -> {"operations": [op], "sources": [..]} for an uploaded STEP file.
Never raises: a read that fails is logged and the part keeps its cost route and shape operations.
"""
import logging
import re
import threading
import time

from .rag import warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 600
FAILURE_SECONDS = 60
MAX_ROWS = 20_000
# key: (name, machine) in shop order
OPERATIONS = {
    "sawing": ("Sawing", "Bandsaw"),
    "turning": ("Turning", "Turning centre"),
    "facing": ("Facing", "Turning centre"),
    "milling": ("Milling", "Machining centre"),
    "boring": ("Boring", "Boring machine"),
    "drilling": ("Drilling", "Drilling machine"),
    "threading": ("Threading", "Drilling machine"),
    "grinding": ("Grinding", "Cylindrical grinder"),
    "deburring": ("Deburring", "Deburr bench"),
    "inspection": ("Inspection", "Inspection bench"),
}
ORDER = list(OPERATIONS)
ROUND_TOLERANCE = 0.03      # two sides within 3 % = a round (turned) part
GRIND_ASPECT = 4.0          # a turned part at least 4 x as long as it is thick is ground (bearing seats)

ROUTING_SQL = (
    "SELECT DISTINCT l.component_item_code AS raw_code, i.item_code, i.description, r.routing_id, r.effective_from, "
    "o.op_no, o.description AS operation, o.work_centre_code, w.kind, o.setup_min, o.run_min_per_unit "
    "FROM sim_mbom_lines l JOIN sim_bom_headers h ON h.bom_id = l.bom_id "
    "JOIN sim_items i ON i.item_code = h.parent_item_code "
    "JOIN sim_routings r ON r.item_code = i.item_code "
    "JOIN sim_routing_operations o ON o.routing_id = r.routing_id "
    "LEFT JOIN sim_work_centres w ON w.work_centre_code = o.work_centre_code "
    "WHERE h.bom_type = 'MBOM' AND i.item_type = 'Machined component' AND r.status = 'Approved' "
    "AND l.component_item_code IN ({marks}) "
    "ORDER BY l.component_item_code, i.item_code, r.routing_id, o.op_no")
_NAME_TAG = re.compile(r"\s*\((?:synthetic|simulated|demo)[^)]*\)\s*$", re.I)
_FROM = re.compile(r"\s+from\s+.*$", re.I)

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def operation_keys(text):
    """The shop operations named in one operation text ('Drilling and tapping' -> drilling, threading)."""
    t = (text or "").lower()
    keys = []
    rules = (("sawing", ("saw", "cut blank")), ("turning", ("turning", "turn ")), ("facing", ("facing",)),
             ("milling", ("mill",)), ("boring", ("boring",)), ("drilling", ("drill",)),
             ("threading", ("tap", "thread")), ("grinding", ("grind",)), ("deburring", ("deburr",)),
             ("inspection", ("inspect",)))
    for key, words in rules:
        if any(word in t for word in words):
            keys.append(key)
    return keys


def component_name(description):
    """'Ground pump shaft from Shaft FC200 type 2 (synthetic item)' -> 'Ground pump shaft'."""
    text = _NAME_TAG.sub("", str(description or "")).strip()
    return _FROM.sub("", text).strip() or text


def _op(key, setup=None, run=None, work_centres=0, source="shape", machine=None):
    name, default_machine = OPERATIONS[key]
    return {"key": key, "name": name, "machine": machine or default_machine,
            "setup_min": None if setup is None else round(float(setup), 2),
            "run_min": None if run is None else round(float(run), 2), "work_centres": work_centres, "source": source}


# ---------- 1. the routings of the machined components ----------

def _read_routings(codes):
    """(True, {RAW CODE: {"makes": [...], "items": n, "ops": {key: op}}}) or (False, None)."""
    try:
        result = warehouse.run_select_params(ROUTING_SQL.format(marks=", ".join(["%s"] * len(codes))), codes, MAX_ROWS)
    except Exception as exc:      # noqa: BLE001 - nothing here may break the page (MySQL down, tables not there)
        log.warning("Cost Estimator: the routings could not be read: %s", exc)
        return False, None
    rows = [dict(zip(result["columns"], row)) for row in result["rows"]]
    newest = {}         # item -> its newest approved routing
    for row in rows:
        item = str(row["item_code"])
        when = str(row.get("effective_from") or "")
        if item not in newest or when > newest[item][0]:
            newest[item] = (when, row["routing_id"])
    found = {}
    for row in rows:
        item = str(row["item_code"])
        if row["routing_id"] != newest[item][1]:
            continue
        raw = str(row["raw_code"]).upper()
        part = found.setdefault(raw, {"makes": [], "items": set(), "minutes": {}})
        part["items"].add(item)
        name = component_name(row["description"])
        if name and name not in part["makes"]:
            part["makes"].append(name)
        for key in operation_keys(row["operation"]):
            slot = part["minutes"].setdefault(key, {"setup": [], "run": [], "centres": set()})
            slot["setup"].append(float(row["setup_min"] or 0))
            slot["run"].append(float(row["run_min_per_unit"] or 0))
            if row.get("work_centre_code"):
                slot["centres"].add(str(row["work_centre_code"]))
    out = {}
    for raw, part in found.items():
        ops = {}
        for key, slot in part["minutes"].items():
            ops[key] = _op(key, sum(slot["setup"]) / len(slot["setup"]), sum(slot["run"]) / len(slot["run"]),
                           len(slot["centres"]), "routing")
        out[raw] = {"makes": part["makes"], "items": len(part["items"]), "ops": ops}
    return True, out


def routings(codes):
    """The routing operations of the given raw stock codes, kept CACHE_SECONDS (FAILURE_SECONDS when unreadable)."""
    wanted = tuple(sorted({str(c).strip().upper() for c in codes if str(c or "").strip()}))
    if not wanted:
        return True, {}
    now = time.monotonic()
    with _lock:
        hit = _cache.get(wanted)
    if hit and now - hit[0] < (CACHE_SECONDS if hit[1][0] else FAILURE_SECONDS):
        return hit[1]
    value = _read_routings(list(wanted))
    with _lock:
        _cache[wanted] = (now, value)
    return value


# ---------- 2. the costing route ----------

def route_ops(route):
    """{key: op} of a CostRoute's operations (its standard minutes)."""
    ops = {}
    for op in route.operations.all() if route is not None else []:
        for key in operation_keys(op.operation):
            ops.setdefault(key, _op(key, op.setup_min_per_batch, op.run_min_per_part, 1, "cost_route"))
    return ops


# ---------- 3. the shape ----------

def _sides(geometry):
    sides = sorted((float(geometry.get(k) or 0) for k in ("length_mm", "width_mm", "height_mm")), reverse=True)
    return sides if all(s > 0 for s in sides) else None


def _close(a, b):
    return a > 0 and b > 0 and abs(a - b) / max(a, b) <= ROUND_TOLERANCE


def shape_keys(geometry, features=None):
    """The operations the shape needs (keys), from the STEP face counts when there are any, else from the size."""
    sides = _sides(geometry or {})
    keys = []
    if features:
        diameter = features.get("max_outer_diameter_mm") or 0
        turned = features.get("outer_cylinders", 0) > 0
        round_part = turned and bool(sides) and sum(1 for s in sides if _close(s, diameter)) >= 2
        if turned:
            keys.append("turning")
        if round_part and features.get("planar_faces", 0) > 0:
            keys.append("facing")
        if not round_part and features.get("planar_faces", 0) > 0:
            keys.append("milling")
        if features.get("bores", 0) > 0:
            keys.append("boring")
        if features.get("holes", 0) > 0:
            keys.append("drilling")
        if round_part and sides and diameter and sides[0] / diameter >= GRIND_ASPECT:
            keys.append("grinding")
    elif sides:
        round_part = _close(sides[0], sides[1]) or _close(sides[1], sides[2])
        if round_part:
            keys += ["turning", "facing"]
            if _close(sides[1], sides[2]) and sides[0] / sides[1] >= GRIND_ASPECT:
                keys.append("grinding")
        else:
            keys += ["milling", "drilling"]
    if keys:
        keys += ["deburring", "inspection"]     # every machined routing ends with them
    return keys


def _merge(*sources):
    """One op per key, the first source's wins (routing, then cost route, then shape), in shop order."""
    merged = {}
    for ops in sources:
        for key, op in ops.items():
            merged.setdefault(key, op)
    return [merged[key] for key in ORDER if key in merged]


def _shape_ops(geometry, features=None):
    return {key: _op(key) for key in shape_keys(geometry, features)}


def _sources(ops):
    return [s for s in ("routing", "cost_route", "shape") if any(op["source"] == s for op in ops)]


def _geometry(part):
    return {k: getattr(part, k, None) for k in ("length_mm", "width_mm", "height_mm")}


# ---------- the replies ----------

def summary(rows):
    by_key = {}
    for row in rows:
        for op in row["operations"]:
            slot = by_key.setdefault(op["key"], {"parts": 0, "run": []})
            slot["parts"] += 1
            if op["run_min"] is not None:
                slot["run"].append(op["run_min"])
    return {
        "parts": len(rows),
        "with_operations": sum(1 for r in rows if r["operations"]),
        "from_routing": sum(1 for r in rows if "routing" in r["sources"]),
        "turning_centre_parts": sum(1 for r in rows if any(op["machine"] == "Turning centre" for op in r["operations"])),
        "by_operation": [{"key": key, "name": OPERATIONS[key][0], "machine": OPERATIONS[key][1],
                          "parts": by_key[key]["parts"],
                          "run_min_avg": round(sum(by_key[key]["run"]) / len(by_key[key]["run"]), 2)
                          if by_key[key]["run"] else None}
                         for key in ORDER if key in by_key],
    }


def for_parts(parts):
    """Every costed part's operations (parts = CadPart rows with their route prefetched)."""
    ok, found = routings([p.product_code for p in parts])
    found = found or {}
    rows = []
    for part in parts:
        routing = found.get((part.product_code or "").upper(), {})
        ops = _merge(routing.get("ops", {}), route_ops(part.route), _shape_ops(_geometry(part)))
        rows.append({"product_code": part.product_code, "description": part.description,
                     "makes": routing.get("makes", [])[:3], "machined_items": routing.get("items", 0),
                     "operations": ops, "sources": _sources(ops)})
    return {"status": "ok" if ok else "partial", "parts": rows, "summary": summary(rows)}


def for_upload(part, geometry, features=None):
    """An uploaded STEP file's operations: its SAP item's (when one is known) and what its shape says."""
    routing = {}
    if part is not None:
        ok, found = routings([part.product_code])
        routing = (found or {}).get((part.product_code or "").upper(), {})
    ops = _merge(routing.get("ops", {}), route_ops(part.route if part is not None else None),
                 _shape_ops(geometry or {}, features))
    return {"operations": ops, "sources": _sources(ops), "makes": routing.get("makes", [])[:3]}


def clean_features(raw):
    """The reader's face counts as numbers ({} keys missing -> None when it sent none)."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in ("planar_faces", "cylinders", "outer_cylinders", "holes", "bores", "other_faces"):
        value = raw.get(key)
        out[key] = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else 0
    diameter = raw.get("max_outer_diameter_mm")
    out["max_outer_diameter_mm"] = float(diameter) if isinstance(diameter, (int, float)) and diameter > 0 else None
    return out
