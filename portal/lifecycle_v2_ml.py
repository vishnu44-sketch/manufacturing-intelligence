"""The ML blocks of the Product Lifecycle page v2 (19-Dec, lifecycle_v2.py): each model only at the stage where it helps
a decision (lifecycle_v2.ML_AT), with its run date, horizon, input basis, validation and kind. Read-only: the ml_*
rows of lifecycle_v2_sql.read (ml_run_log, ml_demand_forecast, ml_reorder_plan, ml_customer_segments, ml_cross_sell),
maintenance.overview (machine health) and cost_api._model_summary (the Cost Estimator model). No AI call.

kind: "forecast" (a future value, supervised), "classification" (a fault class, supervised), "estimate" (a cost
estimate, supervised regression), "pattern" (segments / cross-sell rules, unsupervised or rule mining), "anomaly"
(Isolation Forest, unsupervised). No supplier-delay, production-delay, lead-time or warranty-risk model exists here.
"""
import datetime
import logging

from . import maintenance
from .lifecycle_v2 import inr_short
from .stage_analysis import plain

log = logging.getLogger(__name__)

TITLES = {"demand_forecast": "Product demand forecast", "material_reorder": "Material forecast and reorder plan",
          "segments": "Customer segments", "cross_sell": "Cross-sell suggestions",
          "cost_model": "Cost Estimator model", "machine_health": "Machine-health classification",
          "machine_anomaly": "Machine anomaly detection"}
SCENARIO = {"demand_forecast": "demand_forecast", "material_reorder": "reorder_plan", "segments": "customer_segments",
            "cross_sell": "cross_sell", "machine_health": "maintenance", "machine_anomaly": "maintenance"}


def _iso(value):
    if isinstance(value, datetime.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return str(value) if value else None


def _num(value):
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _kpi(key, label, value, unit, basis, sub=None):
    from .lifecycle_v2 import kpi
    return kpi(key, label, value, unit, basis, sub)


def _validation(run, unit="pct"):
    if not run or run.get("metric_value") is None:
        return None
    value = _num(run["metric_value"])
    return {"label": run.get("metric_name") or "validation", "value": round(value, 2) if value is not None else None,
            "unit": unit, "text": f"{run.get('metric_name')}: {value:.1f}" if value is not None else ""}


def _block(name, kind, supervised, input_basis, run, *, basis="predicted", horizon=None, validation=None,
           headline="", values=(), caution="", miss=None, record_ids=()):
    return {"key": name, "title": TITLES[name], "kind": kind, "supervised": supervised, "basis": basis,
            "input_basis": input_basis, "run_at": _iso((run or {}).get("run_at")),
            "data_to": _iso((run or {}).get("data_to")), "horizon": horizon,
            "trained_on": (run or {}).get("trained_on"), "validation": validation, "headline": headline,
            "values": [v for v in values if v][:3], "caution": caution, "missing": miss,
            "record_ids": list(record_ids)[:10]}


def _missing(reason, fields=()):
    return {"reason": reason, "fields": list(fields)}


def block(name, f, sc, built):
    try:
        return BLOCKS[name](f, sc, built, {r["scenario"]: r for r in (f.get("runs") or [])})
    except Exception:
        log.exception("Lifecycle v2: the ML block %s failed", name)
        return _block(name, "pattern", False, "missing", None, basis="missing",
                      headline="This model's result can't be read right now.",
                      miss=_missing("This model's result can't be read right now."))


def _demand(f, sc, built, runs):
    run = runs.get("demand_forecast")
    rows = f.get("demand") or []
    if not rows:
        reason = ("The demand forecast (ml_demand_forecast) is not there yet (manage.py run_ml)."
                  if f.get("demand") is None else f"No demand forecast for {sc['words']}.")
        return _block("demand_forecast", "forecast", True, "real", run, basis="missing", headline=reason,
                      miss=_missing(reason, ["ml_demand_forecast rows"]),
                      caution="A forecast predicts a future value; it is not an order.")
    first, last = rows[0], rows[-1]
    total = sum(_num(r["units"]) or 0 for r in rows)
    month = str(first["month_start"])[:7]
    return _block(
        "demand_forecast", "forecast", True, "real", run,
        horizon=f"{len(rows)} calendar months ({month} - {str(last['month_start'])[:7]})",
        validation=_validation(run),
        headline=f"{_num(first['units']):,.0f} units expected in {month} (80 % range {_num(first['low']):,.0f} - "
                 f"{_num(first['high']):,.0f}).",
        values=[_kpi("next_month", f"Forecast {month}", _num(first["units"]), "qty", "predicted",
                     f"80 % range {_num(first['low']):,.0f} - {_num(first['high']):,.0f}"),
                _kpi("horizon_total", f"Next {len(rows)} months", total, "qty", "predicted")],
        caution="A forecast predicts a future value with a range; the backtest error says how far past forecasts "
                "missed. Inputs: real invoiced units per product and month.")


def _own_reorder(f, sc, run):
    """The reorder plan of the raw materials in the product's own bill of materials (no INR: an order covers every
    product that uses the material)."""
    codes = {r["code"] for r in f.get("parts") or []}
    mine = [r for r in f.get("reorder_items") or [] if r["material_code"] in codes]
    if not mine:
        return None
    urgent = [r for r in mine if r["priority"] in ("Critical", "High")]
    to_order = [r for r in mine if (_num(r.get("reorder_qty")) or 0) > 0]
    head = f"{len(urgent)} of this product's {len(mine)} raw materials are Critical / High" + (
        f"; reorder {to_order[0]['material_code']} first (order by {_iso(to_order[0].get('order_by_date'))})."
        if to_order else ".")
    return _block("material_reorder", "forecast", True, "real", run, horizon="3 months of raw-material use",
                  validation=_validation(run), headline=head,
                  values=[_kpi("urgent", "Critical / High materials", len(urgent), "count", "predicted",
                               f"of this product's {len(mine)} raw materials"),
                          _kpi("to_order", "Materials to reorder", len(to_order), "count", "predicted")],
                  caution="This product's raw materials only; the need of a shared material counts every product.",
                  record_ids=[f"item:{r['material_code']}" for r in to_order])


def _reorder(f, sc, built, runs):
    run = runs.get("reorder_plan")
    if sc["level"] != "all":
        return _own_reorder(f, sc, run)
    rows = f.get("reorder") or []
    if not rows:
        return _block("material_reorder", "forecast", True, "real", run, basis="missing",
                      headline="The raw-material reorder plan (ml_reorder_plan) is not there yet.",
                      miss=_missing("No reorder plan.", ["ml_reorder_plan rows"]))
    by = {r["priority"]: r for r in rows}
    urgent = sum(int(_num(by.get(p, {}).get("n")) or 0) for p in ("Critical", "High"))
    to_order = sum(int(_num(r.get("to_order")) or 0) for r in rows)
    value = sum(_num(r.get("value")) or 0 for r in rows)
    top = f.get("reorder_top") or []
    plan = built.get("plan")
    values = [_kpi("urgent", "Critical / High materials", urgent, "count", "predicted", "raw-material reorder plan"),
              _kpi("to_order", "Materials to reorder", to_order, "count", "predicted", f"{inr_short(value)} to order")]
    if plan:
        # 19-Dec (from the removed Analytics material card): the value of all the plan's suggested purchases
        purchase = _num(plan["summary"].get("purchase_value_inr"))
        values.append(_kpi("plan_short", "BOM components short (plan)", plan["summary"]["shortages"], "count",
                           "predicted", (f"{inr_short(purchase)} of suggested purchases; " if purchase else "")
                           + "demand forecast x BOM against stock"))
    head = (f"{urgent} raw materials are Critical / High; reorder {top[0]['material_code']} first "
            f"(order by {_iso(top[0].get('order_by_date'))})." if top else f"{urgent} raw materials are Critical / High.")
    return _block("material_reorder", "forecast", True, "real", run, horizon="3 months of raw-material use",
                  validation=_validation(run), headline=head, values=values,
                  caution="Plant-wide: the plan is not split per product. Inputs: real stock-ledger use and stock; the "
                          "BOM component plan also uses the simulated BOM.",
                  record_ids=[f"item:{r['material_code']}" for r in top])


def _segments(f, sc, built, runs):
    run = runs.get("customer_segments")
    rows = f.get("segments") or []
    if not rows:
        return _block("segments", "pattern", False, "real", run, basis="missing",
                      headline="No customer segment in this scope.",
                      miss=_missing("No ml_customer_segments rows for this scope.", ["ml_customer_segments rows"]))
    if sc["level"] == "order":
        r = rows[0]
        head = f"The customer {sc['line'].get('customer_code')} is in the segment '{r['segment']}'."
    else:
        top = rows[0]
        total = sum(_num(r["customers"]) or 0 for r in rows)
        who = "the product's customers" if sc["level"] == "product" else "all customers"
        head = f"{_num(top['customers']):,.0f} of {total:,.0f} of {who} are '{top['segment']}'."
    values = [_kpi(f"segment_{i}", r["segment"], _num(r["customers"]), "count", "predicted",
                   f"{inr_short(r.get('sales'))} sales" + (" of this product" if sc["level"] == "product" else ""))
              for i, r in enumerate(rows[:3])]
    return _block("segments", "pattern", False, "real", run, headline=head, values=values,
                  validation={"label": "Groups found in the invoices", "value": None, "unit": "pct",
                              "text": "A pattern (clustering): no accuracy applies."},
                  caution="A segment describes buying behaviour; it does not predict an order.")


def _cross_sell(f, sc, built, runs):
    run = runs.get("cross_sell")
    if sc["level"] == "all":
        return _block("cross_sell", "pattern", False, "real", run, basis="missing",
                      headline="Choose a product to see what customers buy with it.",
                      miss=_missing("Cross-sell suggestions are per product.", ["product"]),
                      validation=_validation(run))
    rows = f.get("cross_sell") or []
    if not rows:
        return _block("cross_sell", "pattern", False, "real", run, basis="missing",
                      headline=f"No cross-sell suggestion for {sc['product']['code']}.",
                      miss=_missing("No ml_cross_sell rows for this product.", ["ml_cross_sell rows"]),
                      validation=_validation(run))
    values = [_kpi(f"suggestion_{i}", f"{r['suggested_code']} {plain(r.get('suggested_description') or '')}"[:60],
                   _num(r.get("confidence_pct")), "pct", "predicted",
                   f"lift {_num(r.get('lift')) or 0:.1f}, {r.get('evidence') or ''}".strip(", "))
              for i, r in enumerate(rows[:3])]
    return _block("cross_sell", "pattern", False, "real", run, validation=_validation(run),
                  headline=f"Customers who buy {sc['product']['code']} also buy {rows[0]['suggested_code']} "
                           f"({_num(rows[0].get('confidence_pct')) or 0:.0f} % of the time).",
                  values=values, caution="A rule found in past invoices (market basket), not a prediction of an order.")


def _cost(f, sc, built, runs):
    from . import cost_api
    try:
        summary = cost_api._model_summary()
    except Exception:
        log.exception("Lifecycle v2: the cost model summary failed")
        summary = None
    if not summary:
        return _block("cost_model", "estimate", True, "simulated", None, basis="missing",
                      headline="The Cost Estimator model is not trained yet (manage.py train_cost_model).",
                      miss=_missing("No trained cost model.", ["cost model run"]))
    mae = _num(summary.get("mae_pct"))
    run = {"run_at": summary.get("trained_at"), "data_to": None,
           "trained_on": f"{summary.get('cases')} simulated job records of {summary.get('designs')} designs"}
    return _block(
        "cost_model", "estimate", True, "simulated", run, basis="estimated", horizon=None,
        validation={"label": "Held-out error (MAE % of the cost)", "value": round(mae, 2) if mae is not None else None,
                    "unit": "pct", "text": f"{mae:.1f} % average error on {summary.get('test_designs')} held-out "
                                           "designs" if mae is not None else "retrain needed"},
        headline="The STEP-based model estimates a part's cost from its geometry, material and operations.",
        values=[_kpi("mae_pct", "Held-out error", mae, "pct", "estimated", "mean absolute error of the cost")],
        caution="Rule-based / demo limitation: trained on simulated job records and assumed rates - an estimate for "
                "comparing options, never an actual supplier quotation.")


def _maintenance():
    from .lifecycle_v2 import _cached
    return _cached(("maintenance",), maintenance.overview)


def _own_runs(f):
    """The machine runs that made the product, or None (no run: the machine blocks are left out)."""
    row = (f.get("machine_runs") or [None])[0]
    return row if row and _num(row.get("runs")) else None


def _health(f, sc, built, runs):
    mine = _own_runs(f) if sc["level"] != "all" else None
    if sc["level"] != "all" and not mine:
        return None
    run = runs.get("maintenance")
    try:
        mo = _maintenance()
    except maintenance.Unavailable:
        mo = None
    model = (mo or {}).get("model")
    if not mo or not mo.get("ready") or not model:
        return _block("machine_health", "classification", True, "simulated", run, basis="missing",
                      headline="The machine-health model has no result yet (run_ml --only maintenance).",
                      miss=_missing("No machine-health model result.", ["ml_maintenance_models"]))
    machines = mo.get("machines") or []
    flagged = sum(int(m.get("flagged_runs") or 0) for m in machines)
    runs_n = sum(int(m.get("runs") or 0) for m in machines)
    count, whose = len(machines), ""
    if mine:
        flagged, runs_n, count = (int(_num(mine.get(k)) or 0) for k in ("flagged", "runs", "machines"))
        whose = " of this product"
    return _block(
        "machine_health", "classification", True, "simulated", run, validation=_validation(run),
        headline=f"The fault model flagged {flagged} of {runs_n} runs{whose} on {count} machines (simulated readings).",
        values=[_kpi("flagged_runs", "Runs flagged", flagged, "count", "predicted", f"of {runs_n} runs"),
                _kpi("accuracy", "Held-out accuracy", _num(model.get("accuracy_pct")), "pct", "predicted",
                     f"{model.get('test_runs')} held-out runs")],
        caution="Simulated machine data: the classes are learned from simulated readings, not from factory sensors.")


def _anomaly(f, sc, built, runs):
    own = sc["level"] != "all"
    if own and not _own_runs(f):
        return None
    run = runs.get("maintenance")
    try:
        mo = _maintenance()
    except maintenance.Unavailable:
        mo = None
    anomaly = (mo or {}).get("anomaly")
    if not mo or not anomaly:
        return _block("machine_anomaly", "anomaly", False, "simulated", run, basis="missing",
                      headline="The anomaly model has no result yet (run_ml --only maintenance).",
                      miss=_missing("No anomaly model result.", ["ml_maintenance_alarm_levels"]))
    alarms = sum(int(m.get("alarms") or 0) for m in mo.get("machines") or [])
    open_n = int(((mo.get("reviews") or {}).get("open_alarms")) or 0)
    if own:
        alarms = int(_num((f.get("machine_alarms") or [{}])[0].get("alarms")) or 0)
    test = anomaly.get("test") or {}
    caught, false = _num(test.get("unusual_caught_pct")), _num(test.get("false_alarm_pct"))
    return _block(
        "machine_anomaly", "anomaly", False, "simulated", run,
        validation={"label": "Unusual readings caught / false alarms", "value": round(caught, 2) if caught else None,
                    "unit": "pct", "text": f"{caught or 0:.1f} % unusual readings caught, {false or 0:.1f} % false "
                                           "alarms (test)"},
        headline=(f"{alarms} alarms on the runs of this product: unusual machine readings to inspect." if own else
                  f"{alarms} alarms ({open_n} not reviewed yet): unusual machine readings to inspect."),
        values=[_kpi("alarms", "Alarms", alarms, "count", "predicted",
                     "on this product's runs" if own else f"{open_n} waiting for a review")],
        caution="An anomaly is a pattern that prompts investigation - not a confirmed failure. Simulated readings.")


BLOCKS = {"demand_forecast": _demand, "material_reorder": _reorder, "segments": _segments,
          "cross_sell": _cross_sell, "cost_model": _cost, "machine_health": _health, "machine_anomaly": _anomaly}
