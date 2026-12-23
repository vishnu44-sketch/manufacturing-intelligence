"""Machine maintenance prediction on the Product Lifecycle page (22-Dec, owner's item 3): the popup behind the
Production stage's machine-health button - every machine's running information (runs, run hours, the readings over
time), every anomaly the Isolation Forest found (when, which reading, score, how far from normal, the alarm and its
review) and what type of failure may occur (the Random Forest's fault classes with their probability).

Read-only: maintenance.py's reads (overview, runs, run_detail, alarms - the Machine Health page's own replies) plus a
few small grouped SELECTs on the same tables (ml_maintenance_scores / ml_maintenance_anomaly_scores per machine and
fault type, the newest reading per machine, the production orders a machine's work centre ran - sim_operation_logs by
machine_id, indexed). Fixed SQL, driver parameters, no AI call, nothing written. The machine data is simulated and the
model results are predictions: every KPI / chart carries basis "simulated" or "predicted" (the Lifecycle page's 19-Dec
badge exception). Plant-wide: the machines are not split per product; from / to narrow the runs by their start.

GET /api/lifecycle/v2/machines?[machine=MC01][&run=R0001][&alarm=A-R0090-4321][&from=YYYY-MM-DD][&to=YYYY-MM-DD]
level = all (no machine) | machine | run | alarm (the deepest given; run / alarm also set their machine).
{"ready", "error", "level", "title", "basis_labels", "period": {"from", "to"}, "as_of" (newest reading day),
 "kpis": [KPI] (<= 6, lifecycle_v2.kpi shape), "charts": [CHART] (see below),
 "machines": [MACHINE] (every machine: the cards at level all, the drill-across list below it),
 "runs": [RUN] (machine: newest first, <= 40; run / alarm: the run itself), "alarms": [ALARM] (machine / run),
 "readings": [READING] (run / alarm), "events": [EVENT] (run / alarm), "failures": [FAILURE] (what may fail),
 "focus": ALARM | null (alarm level), "orders": {"work_centre", "items": [ORDER], "missing"} | null (machine level),
 "up": {"label", "params"} | null, "through": [LINK], "notes": [str], "source": {"tables", "as_of"}}
MACHINE = {"machine_id", "machine_name", "machine_type", "status": "ok"|"watch"|"act"|"no_data", "status_text",
           "runs", "run_hours", "flagged_runs", "alarms", "open_alarms", "health_score" (% readings judged Normal),
           "likely_failure": FAILURE|null, "last_run_end", "last_reading": {...}|null, "work_centre"|null}
FAILURE = {"failure_type", "readings", "avg_probability_pct", "max_probability_pct", "source": "Random Forest" |
           "Isolation Forest", "basis": "predicted"}
CHART  = {"type": "bars", "key", "title", "unit", "basis", "categories", "series": [{"name", "basis", "values"}],
          "horizontal", "stacked", "drill": level|null, "keys": [str]}
       | {"type": "donut", "key", "title", "unit", "basis", "parts": [{"label", "value", "basis", "key"}], "drill"}
       | {"type": "trend", "key", "title", "unit", "basis", "categories", "series": [{"name", "basis", "values",
          "dashed"}]}
       | {"type": "readings", "key", "title", "unit", "basis", "times": [str], "series": [{"name", "basis", "unit",
          "values", "axis": 0|1}], "markers": [{"index", "label", "level": "alarm"|"unusual"|"flag"}],
          "window": {"from", "to"}|null, "normal": num|null, "keys": [str], "drill": level|null}
Errors: BadRequest (400) for a value that cannot be a machine / run / alarm id or a date, NotFound (404) for an
unknown one, Unavailable (503) when MySQL cannot be read - the view is lifecycle_api.v2_machines.
"""
import datetime
import logging
import threading
import time

from . import maintenance
from .lifecycle import BadRequest, NotFound, Unavailable
from .lifecycle_v2 import BASIS_LABELS, _date, href, kpi, missing
from .rag import warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 300
RECENT_RUNS = 5            # at risk = a fault flag or an open alarm in a machine's newest 5 runs
MAX_RUNS_SHOWN = 40
MAX_ORDERS = 8
UNKNOWN = "Unknown problem"
FAULT_SQL = (
    "SELECT machine_id, predicted_failure_type AS failure_type, COUNT(*) AS readings, "
    "AVG(fault_probability) AS avg_p, MAX(fault_probability) AS max_p FROM ml_maintenance_scores "
    "WHERE predicted_failure_type <> 'No Failure' AND (%s IS NULL OR reading_time >= %s) "
    "AND (%s IS NULL OR reading_time < %s) GROUP BY machine_id, predicted_failure_type")
UNKNOWN_SQL = (
    "SELECT machine_id, named_fault, COUNT(*) AS readings, MAX(anomaly_score) AS max_score, "
    "COALESCE(SUM(status = 'Normal'), 0) AS normal_readings FROM ml_maintenance_anomaly_scores "
    "WHERE (%s IS NULL OR reading_time >= %s) AND (%s IS NULL OR reading_time < %s) "
    "GROUP BY machine_id, named_fault")
STATUS_SQL = (
    "SELECT machine_id, status, COUNT(*) AS readings FROM ml_maintenance_anomaly_scores "
    "WHERE (%s IS NULL OR reading_time >= %s) AND (%s IS NULL OR reading_time < %s) GROUP BY machine_id, status")
LAST_READING_SQL = (
    "SELECT d.machine_id, d.reading_time, d.air_temp_k, d.process_temp_k, d.rotational_speed_rpm, d.torque_nm, "
    "d.tool_wear_min FROM sim_machine_readings d JOIN (SELECT machine_id, MAX(reading_id) AS id "
    "FROM sim_machine_readings GROUP BY machine_id) x ON x.id = d.reading_id")
WORK_CENTRES_SQL = ("SELECT machine_id, work_centre_code AS wc, work_centre_name AS name FROM sim_work_centres "
                    "WHERE machine_id IS NOT NULL")
ORDERS_SQL = (
    "SELECT g.order_no, o.item_code, o.order_level, o.status, g.run_start, g.input_qty, g.good_qty, g.scrap_qty, "
    "g.rework_qty, g.downtime_min, g.downtime_reason FROM sim_operation_logs g "
    "JOIN sim_production_orders o ON o.order_no = g.order_no WHERE g.machine_id = %s "
    "AND (%s IS NULL OR g.run_start >= %s) AND (%s IS NULL OR g.run_start < %s) "
    "ORDER BY g.scrap_qty + g.rework_qty DESC, g.run_start DESC LIMIT %s")
ORDER_TOTALS_SQL = (
    "SELECT COUNT(*) AS logs, SUM(g.input_qty) AS input, SUM(g.scrap_qty) AS scrap, SUM(g.rework_qty) AS rework, "
    "SUM(g.downtime_min) AS downtime FROM sim_operation_logs g WHERE g.machine_id = %s "
    "AND (%s IS NULL OR g.run_start >= %s) AND (%s IS NULL OR g.run_start < %s)")
TABLES = ["sim_machines", "sim_production_runs", "sim_machine_readings", "sim_machine_events", "ml_maintenance_scores",
          "ml_maintenance_anomaly_scores", "ml_maintenance_alarms", "sim_work_centres", "sim_operation_logs"]
NOTES = ["The fault class (Random Forest) and the anomaly (Isolation Forest) are predictions - an anomaly is a reason "
         "to inspect, not a confirmed failure.",
         "Plant-wide: the machines are not split per product."]

_cache = {}
_lock = threading.Lock()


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


def _num(value):
    try:
        return float(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def _rows(sql, params=(), most=2000):
    try:
        result = warehouse.run_select_params(sql, list(params), most)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Lifecycle machines: the machine data could not be read: %s", exc)
        raise Unavailable(maintenance.MYSQL_DOWN) from exc
    return [{c.lower(): maintenance._value(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def _call(make):
    """A maintenance.py read with its errors as the Lifecycle page's."""
    try:
        return make()
    except maintenance.Unavailable as exc:
        raise Unavailable(maintenance.MYSQL_DOWN) from exc
    except maintenance.BadRequest as exc:
        raise BadRequest(str(exc)) from exc
    except maintenance.NotFound as exc:
        raise NotFound(str(exc)) from exc


def _period(params):
    start, end = _date(params.get("from"), "from"), _date(params.get("to"), "to")
    if start and end and start > end:
        raise BadRequest("from must be on or before to.")
    return start, end


def _range_params(start, end):
    """(from, from, to+1, to+1) for the 'IS NULL OR' filters."""
    after = end + datetime.timedelta(days=1) if end else None
    return [start, start, after, after]


def _in_period(text, start, end):
    day = str(text or "")[:10]
    if not day:
        return False
    return (not start or day >= start.isoformat()) and (not end or day <= end.isoformat())


def _hours(run):
    try:
        a = datetime.datetime.fromisoformat(str(run["run_start"]))
        b = datetime.datetime.fromisoformat(str(run["run_end"]))
        return max((b - a).total_seconds() / 3600, 0.0)
    except (TypeError, ValueError, KeyError):
        return 0.0


def _pct(part, whole):
    return round(part / whole * 100, 1) if whole else None


def _failure(row, source="Random Forest"):
    avg, top = _num(row.get("avg_p")), _num(row.get("max_p"))
    return {"failure_type": row["failure_type"], "readings": int(row.get("readings") or 0),
            "avg_probability_pct": round(avg * 100, 1) if avg is not None else None,
            "max_probability_pct": round(top * 100, 1) if top is not None else None,
            "source": source, "basis": "predicted"}


def _link(label, page, record_id=None, **params):
    return {"label": label, "href": href(page, **params), "page": page, "record_id": record_id}


# ---------------------------------------------------------------------------------------------- the shared reads

def _base(start, end):
    """Every machine with its runs, alarms, fault classes and health in the period (kept CACHE_SECONDS)."""
    def make():
        mo = _call(maintenance.overview)
        if not mo.get("ready"):
            return None
        found = _call(maintenance.tables)
        rng = _range_params(start, end)
        runs = [r for r in _call(lambda: maintenance.runs())["runs"] if _in_period(r.get("run_start"), start, end)]
        alarms = [a for a in _call(lambda: maintenance.alarms("all"))["alarms"]
                  if _in_period(a.get("start_time"), start, end)]
        faults = _rows(FAULT_SQL, rng) if "ml_maintenance_scores" in found else []
        unknown = _rows(UNKNOWN_SQL, rng) if maintenance.ANOMALY_SCORES in found else []
        status = _rows(STATUS_SQL, rng) if maintenance.ANOMALY_SCORES in found else []
        last = {r["machine_id"]: r for r in _rows(LAST_READING_SQL)}
        wcs = {r["machine_id"]: r for r in _rows(WORK_CENTRES_SQL)} if "sim_work_centres" in found else {}
        return {"overview": mo, "runs": runs, "alarms": alarms, "faults": faults, "unknown": unknown,
                "status": status, "last": last, "wcs": wcs, "found": found}
    return _cached(("base", str(start), str(end)), make)


def _machine_cards(base):
    runs_by, alarms_by = {}, {}
    for r in base["runs"]:
        runs_by.setdefault(r["machine_id"], []).append(r)
    for a in base["alarms"]:
        alarms_by.setdefault(a["machine_id"], []).append(a)
    faults_by = {}
    for f in base["faults"]:
        faults_by.setdefault(f["machine_id"], []).append(_failure(f))
    unknown_by = {}
    for u in base["unknown"]:
        if u.get("named_fault") and u["named_fault"] not in maintenance.FAILURE_TYPES + (maintenance.NORMAL,):
            unknown_by.setdefault(u["machine_id"], []).append(u)
    status_by = {}
    for s in base["status"]:
        status_by.setdefault(s["machine_id"], {})[s["status"]] = int(s.get("readings") or 0)
    cards = []
    for m in base["overview"]["machines"]:
        mid = m["machine_id"]
        runs = sorted(runs_by.get(mid, []), key=lambda r: str(r.get("run_start")))
        alarms = alarms_by.get(mid, [])
        open_n = sum(1 for a in alarms if a.get("status") == UNKNOWN and not a.get("review"))
        counts = status_by.get(mid, {})
        judged = sum(counts.values())
        health = _pct(counts.get("Normal", 0), judged)
        failures = sorted(faults_by.get(mid, []), key=lambda f: (-f["readings"], f["failure_type"]))
        for u in unknown_by.get(mid, []):     # a cause the reviews model learned (e.g. Bearing wear)
            failures.append({"failure_type": u["named_fault"], "readings": int(u.get("readings") or 0),
                             "avg_probability_pct": None, "max_probability_pct": None, "source": "Isolation Forest",
                             "basis": "predicted"})
        recent = runs[-RECENT_RUNS:]
        recent_ids = {r["run_id"] for r in recent}
        recent_flag = any(r.get("flagged_readings") for r in recent)
        recent_open = any(a["run_id"] in recent_ids and a.get("status") == UNKNOWN and not a.get("review")
                          for a in alarms)
        recent_unusual = any(r.get("unusual_readings") for r in recent)
        if not runs:
            status, text = "no_data", "No runs in the period"
        elif recent_flag or recent_open:
            status = "act"
            text = (f"{failures[0]['failure_type']} flagged in the newest runs" if recent_flag and failures
                    else "Open alarm in the newest runs")
        elif recent_unusual:
            status, text = "watch", "Unusual readings in the newest runs"
        else:
            status, text = "ok", "Running normally"
        wc = base["wcs"].get(mid)
        last = base["last"].get(mid)
        cards.append({
            "machine_id": mid, "machine_name": m.get("machine_name"), "machine_type": m.get("machine_type"),
            "status": status, "status_text": text, "runs": len(runs),
            "run_hours": round(sum(_hours(r) for r in runs), 1),
            "flagged_runs": sum(1 for r in runs if r.get("flagged_readings")), "alarms": len(alarms),
            "open_alarms": open_n, "health_score": health, "readings_judged": judged,
            "unknown_readings": counts.get(UNKNOWN, 0), "known_fault_readings": counts.get("Known fault", 0),
            "likely_failure": failures[0] if failures else None, "failures": failures[:6],
            "last_run_end": runs[-1].get("run_end") if runs else None,
            "last_reading": {k: v for k, v in last.items() if k != "machine_id"} if last else None,
            "work_centre": {"code": wc["wc"], "name": wc.get("name")} if wc else None})
    return cards


def _all_failures(cards):
    out = {}
    for c in cards:
        for f in c["failures"]:
            e = out.setdefault(f["failure_type"], {**f, "readings": 0, "max_probability_pct": None,
                                                   "avg_probability_pct": None, "_w": 0.0})
            e["readings"] += f["readings"]
            if f["max_probability_pct"] is not None:
                e["max_probability_pct"] = max(e["max_probability_pct"] or 0, f["max_probability_pct"])
            if f["avg_probability_pct"] is not None:
                e["_w"] += f["avg_probability_pct"] * f["readings"]
    for e in out.values():
        weighted = e.pop("_w")
        rf = e["source"] == "Random Forest" and e["readings"]
        e["avg_probability_pct"] = round(weighted / e["readings"], 1) if rf else None
    return sorted(out.values(), key=lambda f: (-f["readings"], f["failure_type"]))


def _month_counts(items, field):
    out = {}
    for i in items:
        if i.get(field):
            out[str(i[field])[:7]] = out.get(str(i[field])[:7], 0) + 1
    return out


def _donut(key, title, failures, basis="predicted", drill=None):
    return {"type": "donut", "key": key, "title": title, "unit": "count", "basis": basis, "drill": drill,
            "parts": [{"label": f["failure_type"], "value": f["readings"], "basis": f["basis"],
                       "key": f["failure_type"]} for f in failures]}


def _reply(level, title, start, end, base, **parts):
    reply = {"ready": True, "error": None, "level": level, "title": title, "basis_labels": dict(BASIS_LABELS),
             "period": {"from": start.isoformat() if start else None, "to": end.isoformat() if end else None},
             "as_of": None, "kpis": [], "charts": [], "machines": [], "runs": [], "alarms": [], "readings": [],
             "events": [], "failures": [], "focus": None, "orders": None, "up": None, "through": [],
             "notes": list(NOTES), "source": {"tables": list(TABLES), "as_of": None}}
    reply.update(parts)
    newest = max((str((c.get("last_reading") or {}).get("reading_time") or "") for c in reply["machines"]),
                 default="") if reply["machines"] else ""
    reply["as_of"] = reply["source"]["as_of"] = newest[:10] or None
    return reply


def not_ready(start=None, end=None):
    reason = "No machine data yet: the machine-health ML step has not been run (run_ml --only maintenance)."
    return {"ready": True, "error": None, "level": "all", "title": "Machines", "basis_labels": dict(BASIS_LABELS),
            "period": {"from": start.isoformat() if start else None, "to": end.isoformat() if end else None},
            "as_of": None, "kpis": [kpi("machines", "Machines", None, "count", "missing",
                                        miss=missing(reason, ["sim_machines", "ml_maintenance_scores"]))],
            "charts": [], "machines": [], "runs": [], "alarms": [], "readings": [], "events": [], "failures": [],
            "focus": None, "orders": None, "up": None, "through": [], "notes": [reason],
            "source": {"tables": list(TABLES), "as_of": None}, "missing": missing(reason, ["machine readings"])}


# ---------------------------------------------------------------------------------------------- the levels

def _level_all(base, start, end):
    cards = _machine_cards(base)
    failures = _all_failures(cards)
    running = [c for c in cards if c["runs"]]
    at_risk = [c for c in cards if c["status"] == "act"]
    alarms = base["alarms"]
    open_n = sum(c["open_alarms"] for c in cards)
    hours = sum(c["run_hours"] for c in cards)
    judged = sum(c["readings_judged"] for c in cards)
    normal = sum((c["health_score"] or 0) * c["readings_judged"] / 100 for c in cards)
    top = failures[0] if failures else None
    kinds = sorted({c.get("machine_type") or "" for c in cards} - {""})
    kpis = [
        kpi("machines", "Machines", len(cards), "count", "simulated", ", ".join(kinds)),
        kpi("running", "Machines running in the period", len(running), "count", "simulated",
            f"{len(base['runs'])} runs, {hours:,.0f} run hours"),
        kpi("at_risk", "At risk", len(at_risk), "count", "predicted",
            ", ".join(c["machine_id"] for c in at_risk) or f"no fault or open alarm in the newest {RECENT_RUNS} runs"),
        kpi("anomalies", "Anomalies (alarms) in the period", len(alarms), "count", "predicted",
            f"{open_n} waiting for a review"),
        kpi("likely_failure", f"Most likely failure: {top['failure_type']}" if top else "Most likely failure",
            top["max_probability_pct"] if top else None, "pct", "predicted",
            f"highest probability; {top['readings']} readings flagged ({top['source']})" if top else None,
            miss=missing("No fault flagged in the period.", ["flagged readings"])),
        kpi("health", "Plant health score", _pct(normal, judged), "pct", "predicted",
            "readings judged normal by both models")]
    months = sorted(set(_month_counts(alarms, "start_time")) | set(_month_counts(base["runs"], "run_start")))[-12:]
    alarm_m = {c["machine_id"]: _month_counts([a for a in alarms if a["machine_id"] == c["machine_id"]],
                                              "start_time") for c in cards}
    charts = [
        {"type": "bars", "key": "health", "title": "Health score per machine (% readings judged normal)", "unit": "pct",
         "basis": "predicted", "categories": [c["machine_id"] for c in cards], "keys": [c["machine_id"] for c in cards],
         "series": [{"name": "Health score", "basis": "predicted", "values": [c["health_score"] for c in cards]}],
         "horizontal": False, "stacked": False, "drill": "machine"},
        _donut("failures", "What may fail: readings per fault type", failures),
        {"type": "bars", "key": "readings_mix", "title": "Readings per machine: normal, known fault, unknown problem",
         "unit": "count", "basis": "predicted", "categories": [c["machine_id"] for c in cards],
         "keys": [c["machine_id"] for c in cards], "horizontal": True, "stacked": True, "drill": "machine",
         "series": [{"name": "Normal", "basis": "predicted",
                     "values": [round((c["health_score"] or 0) * c["readings_judged"] / 100) for c in cards]},
                    {"name": "Known fault", "basis": "predicted", "values": [c["known_fault_readings"] for c in cards]},
                    {"name": UNKNOWN, "basis": "predicted", "values": [c["unknown_readings"] for c in cards]}]},
        {"type": "trend", "key": "alarms_month", "title": "Alarms per month and machine", "unit": "count",
         "basis": "predicted", "categories": months,
         "series": [{"name": c["machine_id"], "basis": "predicted", "dashed": False,
                     "values": [alarm_m[c["machine_id"]].get(m, 0) for m in months]} for c in cards]}]
    return _reply("all", "All machines", start, end, base, kpis=kpis, charts=charts, machines=cards,
                  failures=failures, through=[_link("Open Machine Maintenance", "maintenance")])


def _orders(base, machine_id, card, start, end):
    if not card.get("work_centre"):
        return {"work_centre": None, "items": [], "totals": None,
                "missing": f"{machine_id} is not a work centre of the production records (only the CNC lathes MC01 "
                           "and MC02 are), so no production order ran on it."}
    if "sim_operation_logs" not in base["found"]:
        return {"work_centre": card["work_centre"], "items": [], "totals": None,
                "missing": "The operation logs (sim_operation_logs) are not in the warehouse."}
    rng = _range_params(start, end)
    rows = _rows(ORDERS_SQL, [machine_id] + rng + [MAX_ORDERS])
    totals = (_rows(ORDER_TOTALS_SQL, [machine_id] + rng) or [{}])[0]
    return {"work_centre": card["work_centre"], "missing": None if rows else "No production order ran on it in "
                                                                             "the period.",
            "totals": {k: _num(v) for k, v in totals.items()},
            "items": [{**r, "stage": "production", "params": {"order_no": r["order_no"], "stage": "production"}}
                      for r in rows]}


def _run_points(runs):
    times = [str(r.get("run_start") or "")[:16] for r in runs]
    markers = [{"index": i, "label": f"{r['alarms']} alarm(s)", "level": "alarm"} for i, r in enumerate(runs)
               if r.get("alarms")]
    markers += [{"index": i, "label": f"{r['flagged_readings']} flagged reading(s)", "level": "flag"}
                for i, r in enumerate(runs) if r.get("flagged_readings") and not r.get("alarms")]
    return times, markers


def _level_machine(base, machine_id, start, end):
    cards = _machine_cards(base)
    card = next((c for c in cards if c["machine_id"] == machine_id), None)
    if card is None:
        raise NotFound(f"There is no machine {machine_id}.")
    runs = sorted((r for r in base["runs"] if r["machine_id"] == machine_id), key=lambda r: str(r.get("run_start")))
    alarms = [a for a in base["alarms"] if a["machine_id"] == machine_id]
    top = card["likely_failure"]
    kpis = [
        kpi("health", "Health score", card["health_score"], "pct", "predicted", card["status_text"]),
        kpi("run_hours", "Run hours", card["run_hours"], "hours", "simulated", f"{card['runs']} runs; last ended "
                                                                                f"{str(card['last_run_end'] or '-')[:16]}"),
        kpi("flagged_runs", "Runs with a fault flag", card["flagged_runs"], "count", "predicted",
            f"of {card['runs']} runs (Random Forest)"),
        kpi("alarms", "Anomalies (alarms)", card["alarms"], "count", "predicted",
            f"{card['open_alarms']} waiting for a review (Isolation Forest)"),
        kpi("likely_failure", f"Most likely failure: {top['failure_type']}" if top else "Most likely failure",
            top["max_probability_pct"] if top else None, "pct", "predicted",
            (f"highest probability; {top['readings']} readings flagged ({top['source']})" if top else None),
            miss=missing("No fault flagged on this machine in the period.", ["flagged readings"])),
        kpi("unknown", "Unknown-problem readings", card["unknown_readings"], "count", "predicted",
            "unusual readings no model names a fault for")]
    times, markers = _run_points(runs)
    charts = [
        {"type": "readings", "key": "runs", "title": "Run by run: highest fault probability and anomaly score",
         "unit": "pct", "basis": "predicted", "times": times, "keys": [r["run_id"] for r in runs], "drill": "run",
         "markers": markers, "window": None, "normal": None,
         "series": [{"name": "Highest fault probability (%)", "basis": "predicted", "unit": "pct", "axis": 0,
                     "values": [round((_num(r.get("max_fault_probability")) or 0) * 100, 1) for r in runs]},
                    {"name": "Unusual readings", "basis": "predicted", "unit": "count", "axis": 1,
                     "values": [r.get("unusual_readings") or 0 for r in runs]}]},
        _donut("failures", f"What may fail on {machine_id}: readings per fault type", card["failures"]),
    ]
    months = sorted(_month_counts(runs, "run_start"))[-12:]
    hours_m = {}
    for r in runs:
        hours_m[str(r["run_start"])[:7]] = hours_m.get(str(r["run_start"])[:7], 0) + _hours(r)
    charts.append({"type": "bars", "key": "hours", "title": "Run hours per month", "unit": "hours",
                   "basis": "simulated", "categories": months, "keys": months, "drill": None,
                   "series": [{"name": "Run hours", "basis": "simulated",
                               "values": [round(hours_m.get(m, 0), 1) for m in months]}],
                   "horizontal": False, "stacked": False})
    through = [_link(f"Open {machine_id} in Machine Maintenance", "maintenance", machine_id, machine=machine_id)]
    if card.get("work_centre"):
        through.append(_link(f"Trace work centre {card['work_centre']['code']} in the Knowledge graph", "graph",
                             card["work_centre"]["code"], trace=f"work_centre:{card['work_centre']['code']}"))
    return _reply("machine", f"{machine_id} {card.get('machine_name') or ''}".strip(), start, end, base,
                  kpis=kpis, charts=charts, machines=cards, runs=runs[::-1][:MAX_RUNS_SHOWN], alarms=alarms,
                  failures=card["failures"], orders=_orders(base, machine_id, card, start, end),
                  up={"label": "All machines", "params": {}}, through=through)


def _reading_charts(readings, focus=None):
    times = [str(r.get("reading_time") or "")[11:16] for r in readings]
    keys = [str(r["reading_id"]) for r in readings]
    markers = [{"index": i, "label": f"{r.get('top_input_label') or 'Unusual'} "
                                     f"{_num(r.get('deviation_pct')) or 0:+.0f} %", "level": "alarm" if r.get("alarm")
                else "unusual"} for i, r in enumerate(readings) if r.get("unusual")]
    markers += [{"index": i, "label": r["predicted_failure_type"], "level": "flag"} for i, r in enumerate(readings)
                if r.get("predicted_failure_type") not in (None, maintenance.NORMAL) and not r.get("unusual")]
    window = None
    if focus:
        ids = [i for i, r in enumerate(readings)
               if int(focus["first_reading_id"]) <= int(r["reading_id"]) <= int(focus["last_reading_id"])]
        window = {"from": ids[0], "to": ids[-1]} if ids else None
    gap = [round((_num(r.get("process_temp_k")) or 0) - (_num(r.get("air_temp_k")) or 0), 1) for r in readings]
    power = [round((_num(r.get("torque_nm")) or 0) * (_num(r.get("rotational_speed_rpm")) or 0) * 2 * 3.14159265 / 60)
             for r in readings]
    model = {"type": "readings", "key": "models", "title": "Fault probability (Random Forest) and anomaly score "
                                                           "(Isolation Forest)", "unit": "pct", "basis": "predicted",
             "times": times, "keys": keys, "markers": markers, "window": window, "normal": None, "drill": "alarm",
             "series": [{"name": "Fault probability (%)", "basis": "predicted", "unit": "pct", "axis": 0,
                         "values": [round((_num(r.get("fault_probability")) or 0) * 100, 1) for r in readings]},
                        {"name": "Anomaly score", "basis": "predicted", "unit": "count", "axis": 1,
                         "values": [_num(r.get("anomaly_score")) for r in readings]}]}

    def sensor(name, unit, values):
        return {"name": name, "basis": "simulated", "unit": unit, "axis": 0, "values": values}
    sensors = {"type": "readings", "key": "sensors", "title": "Machine readings while running", "unit": "count",
               "basis": "simulated", "times": times, "keys": keys, "markers": markers, "window": window,
               "normal": _num(readings[window["from"]].get("normal_value")) if window else None, "drill": "alarm",
               "series": [sensor("Temperature gap (K)", "K", gap),
                          sensor("Process temperature (K)", "K", [_num(r.get("process_temp_k")) for r in readings]),
                          sensor("Air temperature (K)", "K", [_num(r.get("air_temp_k")) for r in readings]),
                          sensor("Torque (Nm)", "Nm", [_num(r.get("torque_nm")) for r in readings]),
                          sensor("Speed (rpm)", "rpm", [_num(r.get("rotational_speed_rpm")) for r in readings]),
                          sensor("Tool wear (min)", "min", [_num(r.get("tool_wear_min")) for r in readings]),
                          sensor("Power (W)", "W", power)]}
    return [sensors, model]


def _run_failures(readings):
    out = {}
    for r in readings:
        t = r.get("predicted_failure_type")
        if t and t != maintenance.NORMAL:
            e = out.setdefault(t, {"failure_type": t, "readings": 0, "_p": [], "source": "Random Forest",
                                   "basis": "predicted"})
            e["readings"] += 1
            e["_p"].append((_num(r.get("fault_probability")) or 0) * 100)
        nf = r.get("named_fault")
        if r.get("status") == UNKNOWN or (nf and nf not in maintenance.FAILURE_TYPES + (maintenance.NORMAL,)):
            name = nf if nf and nf != maintenance.NORMAL else UNKNOWN
            e = out.setdefault(name, {"failure_type": name, "readings": 0, "_p": [], "source": "Isolation Forest",
                                      "basis": "predicted"})
            e["readings"] += 1
    for e in out.values():
        p = e.pop("_p")
        e["avg_probability_pct"] = round(sum(p) / len(p), 1) if p else None
        e["max_probability_pct"] = round(max(p), 1) if p else None
    return sorted(out.values(), key=lambda f: (-f["readings"], f["failure_type"]))


def _level_run(base, run_id, start, end, alarm_id=None):
    detail = _call(lambda: maintenance.run_detail(run_id))
    run, readings = detail["run"], detail["readings"]
    focus = None
    if alarm_id:
        focus = next((a for a in detail["alarms"] if a["alarm_id"] == alarm_id), None)
        if focus is None:
            raise NotFound(maintenance.NO_ALARM.format(alarm_id=alarm_id))
    mid = run["machine_id"]
    cards = _machine_cards(base)
    failures = _run_failures(readings)
    top = failures[0] if failures else None
    peak = max(readings, key=lambda r: _num(r.get("anomaly_score")) or -1e9) if readings else None
    if focus:
        review = focus.get("review")
        named = focus.get("named_fault") if focus.get("named_fault") not in (None, "", maintenance.NORMAL) else None
        kpis = [
            kpi("readings", "Unusual readings in a row", focus.get("readings"), "count", "predicted",
                f"{str(focus.get('start_time'))[11:16]} - {str(focus.get('end_time'))[11:16]} on "
                f"{str(focus.get('start_time'))[:10]}"),
            kpi("score", "Highest anomaly score", _num(focus.get("max_anomaly_score")), "count", "predicted",
                "Isolation Forest: higher = more unusual"),
            kpi("deviation", f"{focus.get('top_input_label') or 'Top input'} from normal",
                _num(focus.get("deviation_pct")), "pct", "predicted", "the input furthest from normal"),
            kpi("named", "Failure type named", focus.get("readings") if named else None, "count", "predicted",
                f"{named}: readings named so" if named else None,
                miss=missing("No model names a fault for these readings: an unknown problem to inspect.",
                             ["named fault"])),
            kpi("review", "Review", 1 if review else None, "count", "simulated",
                (f"{review['verdict'].replace('_', ' ')}" + (f": {review['cause']}" if review.get("cause") else ""))
                if review else None, miss=missing("Not reviewed yet by a technician.", ["technician review"]))]
        score = _num(focus.get("max_anomaly_score"))
        if score is not None:
            kpis[1]["text"] = f"{score:.3f}"
        if not named:
            kpis[3]["text"] = UNKNOWN
        kpis[4]["text"] = (review["verdict"].replace("_", " ").capitalize() if review else "Not reviewed yet")
        title = f"Anomaly {alarm_id} on {mid}"
        up = {"label": f"Run {run_id}", "params": {"machine": mid, "run": run_id}}
        level = "alarm"
    else:
        hours = _hours(run)
        kpis = [
            kpi("run_hours", "Run time", hours, "hours", "simulated",
                f"{str(run.get('run_start'))[:16]} - {str(run.get('run_end'))[11:16]}, {run.get('product_code')}"),
            kpi("readings", "Readings", len(readings), "count", "simulated", "every 10 minutes"),
            kpi("flagged", "Readings with a fault flag", run.get("flagged_readings"), "count", "predicted",
                "Random Forest"),
            kpi("probability", "Highest fault probability",
                round((_num(run.get("max_fault_probability")) or 0) * 100, 1), "pct", "predicted",
                (top["failure_type"] if top else "no fault class flagged")),
            kpi("unusual", "Unusual readings", run.get("unusual_readings"), "count", "predicted",
                f"{run.get('alarms') or 0} alarm(s); peak score "
                f"{_num((peak or {}).get('anomaly_score')) or 0:.3f}"),
            kpi("likely_failure", "Most likely failure", top["readings"] if top else None, "count", "predicted",
                (f"{top['failure_type']} ({top['source']})" if top else None),
                miss=missing("No fault class and no unusual reading in this run.", ["flagged readings"]))]
        title = f"Run {run_id} on {mid}"
        up = {"label": mid, "params": {"machine": mid}}
        level = "run"
    charts = _reading_charts(readings, focus)
    charts.append(_donut("failures", "Fault types in this run (readings)", failures))
    through = [_link(f"Open run {run_id} in Machine Maintenance", "maintenance", run_id, run=run_id),
               _link(f"Open {mid} in Machine Maintenance", "maintenance", mid, machine=mid)]
    return _reply(level, title, start, end, base, kpis=kpis, charts=charts, machines=cards, runs=[run],
                  alarms=detail["alarms"], readings=readings, events=detail["events"], failures=failures,
                  focus=focus, up=up, through=through)


def machines(params):
    """The /api/lifecycle/v2/machines reply (see the module text)."""
    get = (lambda k: (params.get(k, "") or "").strip().upper())
    machine = _call(lambda: maintenance._code(get("machine"), maintenance.MACHINE_ID, maintenance.BAD_MACHINE))
    run_id = _call(lambda: maintenance._code(get("run"), maintenance.RUN_ID, maintenance.BAD_RUN))
    alarm_id = get("alarm")
    if alarm_id and not maintenance.ALARM_ID.fullmatch(alarm_id):
        raise BadRequest(maintenance.BAD_ALARM)
    if alarm_id and not run_id:
        run_id = maintenance.ALARM_ID.fullmatch(alarm_id).group(1)
    start, end = _period(params)
    base = _base(start, end)
    if base is None:
        return not_ready(start, end)
    if run_id:
        reply = _level_run(base, run_id, start, end, alarm_id or None)
        if machine and reply["runs"] and reply["runs"][0]["machine_id"] != machine:
            raise NotFound(f"Run {run_id} did not run on {machine}.")
        return reply
    if machine:
        return _level_machine(base, machine, start, end)
    return _level_all(base, start, end)
