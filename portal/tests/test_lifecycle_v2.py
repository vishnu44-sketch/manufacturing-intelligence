"""The Product Lifecycle page v2 (19-Dec): portal/lifecycle_v2.py (+ _sql, _ml, _drill) and its API views.

Fakes only - the real MySQL is never used: the scoped reads (lifecycle_v2_sql._one), the plant-wide / drill reads
(lifecycle_v2_sql.rows), the tables, the data end, the product / order line lookups of lifecycle.py, the material
plan, machine health and the cost model summary are given here.

- 11 stages in order (8 main + Invoice / Support / Warranty), one decisive KPI each, a basis on every KPI / chart /
  statement / ML block; a popup has <= 3 KPIs, exactly one chart, have / see / next
- missing is never 0: no records -> value null, basis "missing", "No verified data" / "Not connected" + the fields
- the brief's trust rules (one test each where testable)
- drill down / up / across / through shapes; no removed page in a drill-through link
- the decision summary ranking; the speed paths (reads per scope, popup-only reads, caches, clear_cache)
- every fixed SQL: as many driver parameters as placeholders, at every scope level
- the API: 401 / 405 / 400 / 404 / 503

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_v2.py -q -p no:cacheprovider
"""
import copy
import datetime
import re

import pytest

from portal import cost_api, lifecycle, lifecycle_v2, maintenance, materials
from portal import lifecycle_v2_drill as dr
from portal import lifecycle_v2_sql as q
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
BASES = set(lifecycle_v2.BASES)
PUMP = {"product_id": 1, "product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
        "category": "Trochoid pumps"}
LINE = {"sales_order_line_id": 11, "so_number": 5, "order_date": D(2026, 9, 21), "promised_date": D(2026, 10, 1),
        "status": "Closed", "quantity": 2, "unit_price": 26000, "total_amount": 52000, "product_id": 1,
        "product_code": "FG00849", "customer_code": "C0014", "customer_name": "Customer 14"}


def _rfq_row(month, status, n, reason=None, open_age=0, assumed=0):
    return {"month": month, "status": status, "reason": reason, "n": n, "value": n * 100000, "quoted": n,
            "margin_sum": n * 30, "margin_n": n, "cost_sum": n * 70000, "price_sum": n * 100000, "cost_n": n,
            "assumed": assumed, "open_age": open_age}


FACTS = {
    "rfq_m": [_rfq_row("2026-09", "Won", 4, assumed=1), _rfq_row("2026-09", "Lost", 5, "Price", assumed=3),
              _rfq_row("2026-10", "Open", 2, open_age=40)],
    "rfq_open": [{"rfq_no": "RFQ-9", "rfq_line_no": 1, "enquiry_date": D(2026, 10, 1), "product_code": "FG00849",
                  "customer_id": 14, "value": 100000}],
    "rfq_ids": [{"rfq_no": "RFQ-1", "status": "Won", "enquiry_date": D(2026, 9, 1)}],
    "ship_ids": [{"shipment_no": "SHP-1", "status": "Delivered", "invoice_number": "INV/1"}],
    "scrap_orders": [{"order_no": "PO-TP-1", "item_code": "FG00849", "order_level": "Finished product",
                      "scrap_qty": 3}],
    "so_m": [{"month": "2026-09", "status": "Closed", "n": 5, "qty": 10, "value": 260000, "past_due": 0,
              "past_due_value": 0},
             {"month": "2026-10", "status": "Open", "n": 4, "qty": 4, "value": 104000, "past_due": 3,
              "past_due_value": 78000},
             {"month": "2026-10", "status": "Canceled", "n": 1, "qty": 1, "value": 26000, "past_due": 0,
              "past_due_value": 0}],
    "so_late": [{"sales_order_line_id": 12, "so_number": 6, "order_date": D(2026, 10, 2),
                 "promised_date": D(2026, 10, 12), "total_amount": 26000, "product_code": "FG00849"}],
    "inv_m": [{"month": "2026-09", "kind": "INVOICE", "n": 5, "qty": 10, "value": 260000},
              {"month": "2026-10", "kind": "CREDIT_NOTE", "n": 1, "qty": -1, "value": -26000}],
    "unmatched": [{"n": 1, "value": 13000}],
    "recon_m": [{"month": "2026-09", "n_lines": 5, "ordered": 10, "ordered_value": 260000, "invoiced": 11,
                 "remaining": 0, "over_lines": 1, "over_qty": 1, "judged": 5, "by_promised": 4},
                {"month": "2026-10", "n_lines": 4, "ordered": 4, "ordered_value": 104000, "invoiced": 0,
                 "remaining": 4, "over_lines": 0, "over_qty": 0, "judged": 0, "by_promised": 0}],
    "po_m": [{"month": "2026-09", "n_lines": 6, "ordered_value": 60000, "received_lines": 5, "on_time": 4,
              "received_value": 50000, "accepted_value": 48000, "rejected_value": 2000, "rejected_lines": 1,
              "lead_days": 60}],
    "po_items": [{"item_code": "RM0009", "name": "Cover plate (synthetic item)", "rejected_value": 2000,
                  "rejected_qty": 2, "uom": "EA"}],
    "reqs": [{"n_lines": 20, "required_value": 55000}],
    "orders_m": [{"month": "2026-09", "level": "Finished product", "orders": 4, "started": 40, "good": 38,
                  "rework": 1, "scrap": 2, "scrap_cost": 5000, "judged": 4, "on_time": 3, "open_orders": 1,
                  "plan_mat": 400000, "act_mat": 420000, "plan_op": 40000, "act_op": 44000},
                 {"month": "2026-09", "level": "Machined component", "orders": 10, "started": 200, "good": 195,
                  "rework": 4, "scrap": 5, "scrap_cost": 1000, "judged": 10, "on_time": 9, "open_orders": 0,
                  "plan_mat": 10000, "act_mat": 10500, "plan_op": 5000, "act_op": 5200}],
    "late_orders": [{"order_no": "PO-TP-1", "item_code": "FG00849", "planned_finish": DT(2026, 9, 1),
                     "actual_finish": DT(2026, 9, 2), "late_hours": 24}],
    "ops": [{"wc": "CNC-01", "logs": 30, "input": 200, "good": 195, "scrap": 5, "rework": 4, "planned_min": 900,
             "recorded_min": 950, "downtime_min": 10},
            {"wc": "ASSY-FIN", "logs": 4, "input": 40, "good": 38, "scrap": 2, "rework": 1, "planned_min": 300,
             "recorded_min": 320, "downtime_min": 0}],
    "issues": [{"issues": 50, "lots": 12}],
    "ncs": [{"ncs": 6, "open_ncs": 2}],
    "serials": [{"status": "Released", "n": 36, "passed": 36, "failed": 0},
                {"status": "Held", "n": 1, "passed": 0, "failed": 1},
                {"status": "Scrapped", "n": 1, "passed": 0, "failed": 1}],
    "alloc_m": [{"month": "2026-09", "rows_n": 10, "allocated": 10, "serial_units": 8, "stock_units": 2, "packed": 10,
                 "dispatched": 9, "conflict_units": 1}],
    "ships_m": [{"month": "2026-09", "shipments": 5, "delivered": 4, "on_time": 3, "late_days": 4, "in_transit": 1,
                 "conflicts": 1}],
    "late_ships": [{"shipment_no": "SHP-2", "invoice_number": "INV/2", "days_late": 4}],
    "tickets_m": [{"month": "2026-10", "category": "Leak", "severity": "High", "n": 4, "open_n": 3, "open_age": 30,
                   "resp_sum": 20, "resp_n": 4, "close_hours": 48, "closed_n": 1},
                  {"month": "2026-10", "category": "Installation query", "severity": "Low", "n": 2, "open_n": 0,
                   "open_age": 0, "resp_sum": 10, "resp_n": 2, "close_hours": 24, "closed_n": 2}],
    "open_tickets": [{"ticket_no": "TKT-00001", "serial_no": "SN-1", "category": "Leak", "severity": "High",
                      "opened_at": DT(2026, 10, 1, 9)}],
    "claims_m": [{"month": "2026-10", "decision": "Accepted", "mode": "Shaft seal leak", "n": 2, "traced": 1,
                  "cost": 9000},
                 {"month": "2026-10", "decision": "Under review", "mode": "Bearing noise", "n": 3, "traced": 0,
                  "cost": None}],
    "claim_ids": [{"claim_no": "CLM-00001", "serial_no": "SN-1", "suspected_lot_no": "LOT-9",
                   "failure_mode": "Shaft seal leak", "decision": "Under review", "claim_date": D(2026, 10, 5)}],
    "returns": [{"kind": "Unclassified", "n": 7, "qty": 7}],
    "demand": [{"month_start": D(2026, 11, 1), "units": 12, "low": 8, "high": 16},
               {"month_start": D(2026, 12, 1), "units": 11, "low": 7, "high": 15}],
    "segments": [{"segment": "Regular buyers", "customers": 3, "sales": 900000, "recency": 20}],
    # 23-Dec: read for one product / order line only
    "parts": [{"code": "PP-MOT-0075"}, {"code": "RM0011"}],
    "reorder_items": [{"material_code": "RM0011", "priority": "High", "order_by_date": D(2026, 11, 1), "reorder_qty": 5},
                      {"material_code": "RM0999", "priority": "Critical", "order_by_date": None, "reorder_qty": 9}],
    "machine_runs": [{"machines": 2, "runs": 7, "flagged": 1}],
    "machine_alarms": [{"alarms": 4}],
}
RUNS = [{"scenario": s, "run_at": DT(2026, 12, 10, 15, 16), "data_to": D(2026, 10, 31), "metric_name": m,
         "metric_value": v, "trained_on": "real invoices", "rows_written": 10}
        for s, m, v in (("demand_forecast", "final test WAPE %", 77.7), ("reorder_plan", "backtest WAPE %", 10.5),
                        ("customer_segments", "customer groups", 5), ("cross_sell", "Hit Rate@5 %", 30.0),
                        ("maintenance", "fault recall % (held-out runs)", 90.0))]
PLANT = {
    "capacity": [{"month": "2026-10", "wc": "ASSY-FIN", "name": "Synthetic Final assembly bench", "rate": 800,
                  "available": 400, "planned": 600, "recorded": 620, "over_capacity": "Y"},
                 {"month": "2026-10", "wc": "CNC-01", "name": "CNC lathe", "rate": 900, "available": 400,
                  "planned": 300, "recorded": 310, "over_capacity": "N"}],
    "wcs": [{"wc": "ASSY-FIN", "name": "Final assembly bench", "rate": 800}, {"wc": "CNC-01", "name": "CNC lathe",
                                                                             "rate": 900}],
    "runs": RUNS,
    "reorder": [{"priority": "Critical", "n": 2, "to_order": 2, "value": 50000, "first_order_by": D(2026, 11, 1)},
                {"priority": "Low", "n": 5, "to_order": 0, "value": 0, "first_order_by": None}],
    "reorder_top": [{"material_code": "RM0011", "material_description": "Bar", "risk_priority": "Critical",
                     "stock_cover_days": 5, "order_by_date": D(2026, 11, 1), "reorder_qty": 100,
                     "reorder_value": 25000}],
    "osp": [{"due": "2026-10-01", "n": 2, "value": 6000}, {"due": "2026-12-01", "n": 1, "value": 3000},
            {"due": None, "n": 1, "value": 0}],
}
CROSS = [{"suggested_code": "FG00002", "suggested_description": "Gear pump", "confidence_pct": 40, "lift": 2.5,
          "evidence": "strong"}]
PLAN = {"ready": True, "summary": {"shortages": 1, "order_now": 1, "overdue": 1, "blocked": 0,
                                   "purchase_value_inr": 500000},
        "items": [{"item_code": "PP-MOT-0075", "status": "Shortage", "order_overdue": True, "order_value_inr": 500000,
                   "order_by_date": "2026-09-17", "need_by_date": "2026-11-01",
                   "orders": [{"overdue": True, "value_inr": 100000}, {"overdue": False, "value_inr": 400000}]},
                  {"item_code": "RM0011", "status": "OK", "order_overdue": False, "orders": []},
                  {"item_code": "RM0012", "status": "Order now", "order_overdue": False, "orders": []}]}
MAINT = {"ready": True, "model": {"model": "Random Forest", "test_runs": 23, "accuracy_pct": 95.0,
                                  "false_flag_pct": 1.0, "faults": []},
         "anomaly": {"model": "Isolation Forest", "test": {"unusual_caught_pct": 80.0, "false_alarm_pct": 2.0}},
         "machines": [{"machine_id": "MC01", "runs": 10, "flagged_runs": 2, "alarms": 3}],
         "reviews": {"open_alarms": 2}}
COST = {"trained_at": "2026-12-16T10:00:00+05:30", "cases": 500, "designs": 50, "test_designs": 10, "mae_pct": 12.5}
TABLES = {t for spec in q.READS.values() for t in spec[0]} | {t for spec in q.PLANT.values() for t in spec[0]} | {
    "ml_cross_sell", "sim_as_built_lines", "dim_products", "fact_sales_order_lines", "fact_invoice_lines",
    "sim_production_orders", "sim_order_requirements", "sim_serials", "sim_serial_allocations"}


def _drill_rows(sql, params):
    """The drill / plant reads by their fixed SQL."""
    for name, (_need, plant_sql) in q.PLANT.items():
        if sql == plant_sql:
            return copy.deepcopy(PLANT[name])
    if sql == q.CROSS_SELL_SQL:
        return copy.deepcopy(CROSS)
    for key, spec in q.BY_PRODUCT.items():
        if sql.startswith(spec[1].split("{dates}")[0]):
            return [{"code": "FG00849", "n": 10, "won": 4, "decided": 9, "margin": 30.0, "value": 260000,
                     "open_n": 4, "late": 1, "started": 240, "scrap": 7, "rework": 5, "units": 10, "stock_units": 2,
                     "accepted": 2}]
    if sql.startswith(q.PRODUCT_NAMES_SQL.split("{marks}")[0]):
        return [{"code": "FG00849", "name": "Trochoid pump (synthetic item)"}]
    if sql.startswith(q.LINES_SQL.split("{dates}")[0]):
        return [{**LINE, "sales_order_line_id": 11}]
    table = {q.LINE_ORDERS_SQL: [{"order_no": "PO-TP-1", "item_code": "FG00849", "order_level": "Finished product",
                                  "status": "Closed", "planned_qty": 2, "good_qty": 2, "scrap_qty": 0,
                                  "planned_finish": DT(2026, 9, 1), "actual_finish": DT(2026, 9, 2), "serials": 2}],
             q.LINE_STOCK_SQL: [{"units": None}],
             q.ORDER_SERIALS_SQL: [{"serial_no": "SN-1", "status": "Released", "final_inspection_result": "Pass",
                                    "released_at": DT(2026, 9, 3)}],
             q.ORDER_LOTS_SQL: [{"lot_no": "LOT-9", "item_code": "RM0009", "qty": 2, "uom": "EA",
                                 "lot_kind": "Supplier delivery"}],
             q.SERIAL_LOTS_SQL: [{"lot_no": "LOT-9", "item_code": "RM0009", "qty": 1}],
             q.LOT_ORDERS_SQL: [{"order_no": "PO-TP-1-M1", "top_order_no": "PO-TP-1", "item_code": "RM0009",
                                 "qty": 2}],
             q.SHORT_ITEMS_ORDERS_SQL: [{"orders": 5}]}
    if sql in table:
        return copy.deepcopy(table[sql])
    if sql == q.ORDER_SQL:
        return [{"order_no": params[0], "item_code": "FG00849", "order_level": "Finished product",
                 "top_order_no": "PO-TP-1", "parent_order_no": None, "status": "Closed", "planned_qty": 2,
                 "good_qty": 2, "scrap_qty": 0, "rework_qty": 0, "planned_finish": None, "actual_finish": None}] \
            if params[0] in ("PO-TP-1", "PO-TP-1-M1") else []
    if sql == q.SERIAL_SQL:
        return [{"serial_no": "SN-1", "order_no": "PO-TP-1", "item_code": "FG00849", "status": "Released",
                 "final_inspection_result": "Pass", "released_at": None}] if params[0] == "SN-1" else []
    if sql == q.LOT_SQL:
        return [{"lot_no": "LOT-9", "item_code": "RM0009", "lot_kind": "Supplier delivery", "supplier_id": 3,
                 "received_at": None, "received_qty": 10}] if params[0] == "LOT-9" else []
    raise AssertionError(f"unexpected SQL in the fake: {sql[:80]}")


@pytest.fixture(autouse=True)
def fresh():
    lifecycle_v2.clear_cache()
    lifecycle.clear_cache()
    yield
    lifecycle_v2.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    """Installs the fakes; returns {"reads": [scoped read names], "rows": [drill SQL], "facts": the rows to give,
    "tables": the tables there, "plan": ..., "maint": [calls]}."""
    state = {"reads": [], "rows": [], "facts": copy.deepcopy(FACTS), "tables": set(TABLES), "plan": PLAN,
             "maint": []}

    def one(name, scope, day, today):
        state["reads"].append((name, scope["level"]))
        return copy.deepcopy(state["facts"].get(name, []))

    def rows(sql, params=()):
        state["rows"].append(sql)
        return _drill_rows(sql, list(params))

    def plan(scenario="expected"):
        if state["plan"] is None:
            return {"ready": False}
        return copy.deepcopy(state["plan"])

    def maint():
        state["maint"].append(1)
        return copy.deepcopy(MAINT)
    monkeypatch.setattr(q, "_one", one)
    monkeypatch.setattr(q, "rows", rows)
    monkeypatch.setattr(q, "tables", lambda: state["tables"])
    monkeypatch.setattr(q, "as_of", lambda: D(2026, 10, 31))
    monkeypatch.setattr(materials, "overview", plan)
    monkeypatch.setattr(materials, "kept", lambda scenario="expected": state.get("kept", True))
    monkeypatch.setattr(maintenance, "overview", maint)
    monkeypatch.setattr(cost_api, "_model_summary", lambda: dict(COST))
    monkeypatch.setattr(lifecycle, "_product", lambda code: dict(PUMP) if code == "FG00849" else None)
    monkeypatch.setattr(lifecycle, "_line", lambda lid: dict(LINE) if lid == 11 else None)
    monkeypatch.setattr(lifecycle, "_so_lines", lambda so: [dict(LINE)] if so == 5 else [])
    return state


def _stage(body, key):
    return next(s for s in body["stages"] if s["key"] == key)


def _kpi_ok(k):
    assert k["basis"] in BASES and k["unit"] in ("count", "qty", "inr", "pct", "days", "hours", "months")
    if k["value"] is None:
        assert k["basis"] == "missing" and k["text"] in (lifecycle_v2.NO_DATA, lifecycle_v2.NOT_CONNECTED)
        assert k["missing"] and k["missing"]["reason"]
    else:
        assert k["basis"] != "missing" and k["missing"] is None


def _all_bases(value, found=None):
    """Every "basis" value anywhere in a reply."""
    found = [] if found is None else found
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "basis":
                found.append(v)
            else:
                _all_bases(v, found)
    elif isinstance(value, list):
        for v in value:
            _all_bases(v, found)
    return found


def _hrefs(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "href":
                found.append(v)
            else:
                _hrefs(v, found)
    elif isinstance(value, list):
        for v in value:
            _hrefs(v, found)
    return found


# ---------- the overview ----------

@pytest.mark.parametrize("params", [{}, {"product": "FG00849"}, {"line": "11"}, {"so": "5"},
                                    {"product": "FG00849", "from": "2026-04-01", "to": "2026-10-31"}])
def test_the_overview_has_the_11_stages_each_with_one_kpi_and_a_basis(fake, params):
    body = lifecycle_v2.overview(params)
    assert [s["key"] for s in body["stages"]] == list(lifecycle_v2.STAGE_KEYS)
    assert [s["title"] for s in body["stages"]] == ["RFQ", "To Be Costing", "Order", "Procurement", "Planning",
                                                     "Production", "Shipment", "Delivery", "Invoice", "Support",
                                                     "Warranty"]
    assert [s["group"] for s in body["stages"]] == ["main"] * 8 + ["post_sale"] * 3
    for s in body["stages"]:
        assert s["status"] in ("ok", "watch", "act", "no_data")
        assert s["availability"] in ("real", "simulated", "mixed", "missing")
        _kpi_ok(s["kpi"])
        assert len(s["status_text"]) <= 40
        if s["visual"]:
            assert s["visual"]["kind"] in ("trend", "progress", "variance") and s["visual"]["basis"] in BASES
        if s["alert"]:
            assert s["alert"]["level"] in ("watch", "act") and s["alert"]["rule"] and s["alert"]["basis"] in BASES
    assert set(_all_bases(body)) <= BASES
    assert body["basis_labels"] == {"real": "Real", "simulated": "Simulated", "estimated": "Estimated",
                                    "predicted": "Predicted", "missing": "Missing"}
    assert body["as_of"] == "2026-10-31" and body["source"]["as_of"] == "2026-10-31"
    assert isinstance(body["timing_ms"], int)
    assert body["scope"]["level"] == ("order" if params.get("line") or params.get("so") else
                                      "product" if params.get("product") else "all")


def test_the_decision_summary_names_the_top_signal_and_up_to_three_ranked_actions(fake):
    body = lifecycle_v2.overview({})
    summary = body["summary"]
    # both "act": the bottleneck (200 h over x INR 800 = 160,000) beats the shortage (overdue plan orders 100,000)
    assert summary["happening"]["kind"] == "bottleneck" and summary["happening"]["stage"] == "planning"
    assert summary["happening"]["impact"]["value"] == 160000
    assert [a["rank"] for a in summary["next"]] == [1, 2, 3]
    assert [a["stage"] for a in summary["next"]][:2] == ["planning", "procurement"]
    for a in summary["next"]:
        assert a["text"] and a["basis"] in BASES and a["drill"]["params"]["stage"] == a["stage"]
    assert summary["have"] and all(e["basis"] in BASES for e in summary["have"])
    assert {e["key"] for e in summary["have"]} >= {"orders", "net_sales"}


def test_rank_puts_act_first_then_the_bigger_inr_impact_then_unvalued_then_stage_order():
    def sig(stage, severity, value):
        return lifecycle_v2._signal("quality", stage, severity, "h", "t", "simulated", value)
    ranked = lifecycle_v2.rank([sig("warranty", "watch", 900), sig("order", "act", None), sig("production", "act", 50),
                                sig("procurement", "act", 500), sig("rfq", "watch", None), sig("support", "watch", 900)])
    assert [(s["stage"], s["severity"]) for s in ranked] == [
        ("procurement", "act"), ("production", "act"), ("order", "act"), ("support", "watch"), ("warranty", "watch"),
        ("rfq", "watch")]


def test_no_signal_means_no_happening_and_no_action(fake):
    fake["facts"] = {k: [] for k in FACTS}
    fake["plan"] = None
    PLANT_CAP = PLANT["capacity"]
    PLANT["capacity"] = []
    try:
        body = lifecycle_v2.overview({})
    finally:
        PLANT["capacity"] = PLANT_CAP
    assert body["summary"]["happening"] is None and body["summary"]["next"] == []


# ---------- missing is never 0 ----------

def test_no_records_is_missing_with_the_fields_never_a_zero(fake):
    fake["facts"] = {k: [] for k in FACTS}
    body = lifecycle_v2.overview({"product": "FG00849"})
    for s in body["stages"]:
        if s["key"] in ("planning", "procurement"):
            continue             # plant-wide plan / capacity still there
        assert s["kpi"]["value"] is None and s["kpi"]["basis"] == "missing", s["key"]
        assert s["kpi"]["text"] == lifecycle_v2.NO_DATA and s["status"] == "no_data"
        assert s["kpi"]["missing"]["reason"]
    pop = lifecycle_v2.stage({"product": "FG00849", "stage": "support"})
    assert pop["chart"]["type"] == "missing" and pop["chart"]["missing"]["fields"]
    assert all(st["basis"] == "missing" for st in pop["statements"].values())
    assert any("customer support case register" in g["fields"] for g in pop["gaps"])


def test_a_table_that_is_not_there_is_not_connected(fake):
    fake["tables"] = TABLES - {"sim_service_tickets"}
    fake["facts"]["tickets_m"] = None
    body = lifecycle_v2.overview({})
    k = _stage(body, "support")["kpi"]
    assert k["value"] is None and k["text"] == lifecycle_v2.NOT_CONNECTED and "sim_service_tickets" in \
        k["missing"]["reason"]


# ---------- the popup ----------

@pytest.mark.parametrize("key", lifecycle_v2.STAGE_KEYS)
@pytest.mark.parametrize("params", [{}, {"product": "FG00849"}, {"line": "11"}])
def test_every_popup_has_at_most_3_kpis_one_chart_three_statements_and_bases(fake, key, params):
    pop = lifecycle_v2.stage({**params, "stage": key})
    assert pop["stage"]["key"] == key and pop["stage"]["badge"] in BASES
    assert 1 <= len(pop["kpis"]) <= 3
    for k in pop["kpis"]:
        _kpi_ok(k)
    chart = pop["chart"]
    assert isinstance(chart, dict) and chart["type"] in ("bars", "trend", "funnel", "flow", "composition", "missing")
    assert chart["basis"] in BASES and all(s["basis"] in BASES for s in chart.get("series", []))
    assert set(pop["statements"]) == {"have", "see", "next"}
    for st in pop["statements"].values():
        assert st["text"] and st["basis"] in BASES and len(st["record_ids"]) <= 10
    assert [b["key"] for b in pop["ml"]] == list(lifecycle_v2.ML_AT.get(key, ()))
    for b in pop["ml"]:
        assert b["kind"] in ("forecast", "classification", "estimate", "pattern", "anomaly")
        assert b["supervised"] == (b["kind"] in ("forecast", "classification", "estimate"))
        assert b["basis"] in BASES and b["input_basis"] in ("real", "simulated", "mixed", "missing")
        assert "run_at" in b and "horizon" in b and "validation" in b and b["caution"] is not None
    assert pop["source"]["as_of"] == "2026-10-31" and pop["source"]["tables"]
    assert set(pop["drill"]) == {"up", "down", "across", "through"}
    assert set(_all_bases(pop)) <= BASES
    ctx = pop["ai_context"]
    assert ctx["page"] == "lifecycle" and ctx["selection"]["stage"] == key
    assert len(ctx["kpis"]) == len(pop["kpis"]) and all(k["basis"] for k in ctx["kpis"])
    assert len(ctx["chart"]["points"]) <= 20 and len(ctx["record_ids"]) <= 20 and ctx["as_of"] == "2026-10-31"
    assert "Explain this KPI" in ctx["actions"]


def test_the_ml_models_sit_only_at_their_stages_with_run_date_horizon_and_validation(fake):
    order = lifecycle_v2.stage({"product": "FG00849", "stage": "order"})
    demand = order["ml"][0]
    assert demand["key"] == "demand_forecast" and demand["kind"] == "forecast" and demand["supervised"]
    assert demand["run_at"] == "2026-12-10T15:16:00" and demand["horizon"].startswith("2 calendar months")
    assert demand["validation"]["value"] == 77.7 and demand["input_basis"] == "real"
    prod = lifecycle_v2.stage({"stage": "production"})
    kinds = {b["key"]: b for b in prod["ml"]}
    assert kinds["machine_health"]["input_basis"] == "simulated" and kinds["machine_health"]["supervised"]
    assert kinds["machine_anomaly"]["kind"] == "anomaly" and not kinds["machine_anomaly"]["supervised"]
    assert "not a confirmed failure" in kinds["machine_anomaly"]["caution"]
    cost = lifecycle_v2.stage({"stage": "costing"})["ml"][0]
    assert cost["key"] == "cost_model" and cost["basis"] == "estimated" and cost["input_basis"] == "simulated"
    assert "never an actual supplier quotation" in cost["caution"]
    rfq = lifecycle_v2.stage({"stage": "rfq"})["ml"]
    assert [b["kind"] for b in rfq] == ["pattern", "pattern"]
    for key in ("shipment", "delivery", "invoice", "support", "warranty"):
        assert lifecycle_v2.stage({"stage": key})["ml"] == []


def test_no_delay_lead_time_or_warranty_risk_prediction_exists():
    names = set(lifecycle_v2.ML_AT.values()).union(*lifecycle_v2.ML_AT.values())
    for name in names:
        assert not re.search(r"delay|lead.?time|warranty.?risk", str(name))


# ---------- the brief's trust rules ----------

def test_rfqs_are_never_made_from_sales_orders(fake):
    fake["facts"]["rfq_m"] = []
    body = lifecycle_v2.overview({"product": "FG00849"})
    rfq = _stage(body, "rfq")
    assert rfq["kpi"]["value"] is None and rfq["kpi"]["basis"] == "missing"
    assert _stage(body, "order")["kpi"]["value"] is not None      # the sales orders are there


def test_an_assumed_cost_is_never_a_supplier_quotation(fake):
    pop = lifecycle_v2.stage({"stage": "costing"})
    assumed = next(k for k in pop["kpis"] if k["key"] == "assumed_share")
    assert assumed["basis"] == "estimated" and "not supplier quotations" in assumed["sub"]
    assert assumed["value"] == round(4 / 11 * 100, 1)
    assert all(k["basis"] != "real" for k in pop["kpis"])
    assert any("never an actual supplier quotation" in n for n in pop["notes"])


def test_simulated_operation_minutes_are_not_called_factory_cycle_time(fake):
    pop = lifecycle_v2.stage({"stage": "production"})
    lim = next(k for k in pop["kpis"] if k["key"] == "limiting_operation")
    assert lim["basis"] == "simulated" and "ASSY-FIN" in lim["sub"] and lim["value"] == 7.5
    texts = " ".join([k["label"] + " " + (k["sub"] or "") for k in pop["kpis"]] +
                     [s["text"] for s in pop["statements"].values()])
    assert "cycle time" not in texts.lower()
    assert any("not actual factory cycle times" in n for n in pop["notes"])
    assert pop["chart"]["type"] == "flow"
    assert {n["key"] for n in pop["chart"]["nodes"]} >= {"lots", "issues", "operations", "assembly", "test", "serials",
                                                          "scrap", "rework"}
    assert any(link["kind"] == "scrap" for link in pop["chart"]["links"])


def test_simulated_on_time_delivery_is_labelled_and_real_delivery_is_missing(fake):
    pop = lifecycle_v2.stage({"stage": "delivery"})
    by = {k["key"]: k for k in pop["kpis"]}
    assert by["on_time_simulated"]["basis"] == "simulated" and "(simulated)" in by["on_time_simulated"]["label"]
    assert by["invoiced_by_promised"]["basis"] == "real" and by["invoiced_by_promised"]["value"] == 80.0
    assert by["verified_delivery"]["value"] is None and by["verified_delivery"]["text"] == lifecycle_v2.NOT_CONNECTED
    assert by["verified_delivery"]["missing"]["fields"] == lifecycle_v2.DELIVERY_FIELDS
    assert not [k for k in pop["kpis"] if k["basis"] == "real" and "on time" in k["label"].lower()]
    alert = _stage(lifecycle_v2.overview({}), "delivery")["alert"]
    assert alert and "simulated" in alert["text"].lower()


def test_machine_maintenance_is_not_a_support_case(fake):
    pop = lifecycle_v2.stage({"stage": "support"})
    assert fake["maint"] == []                         # machine health is not read for support
    assert pop["kpis"][0]["value"] == 3 and pop["kpis"][0]["basis"] == "simulated"
    assert any("not customer support cases" in n for n in pop["notes"])


def test_real_credit_notes_are_not_warranty_failures(fake):
    pop = lifecycle_v2.stage({"stage": "warranty"})
    assert pop["kpis"][0]["value"] == 2                # the accepted claims only, not the 7 credit notes
    assert "not counted as warranty failures" in pop["statements"]["have"]["text"]
    body = lifecycle_v2.overview({})
    credit = [e for e in body["summary"]["have"] if e["key"] == "credit_notes_linked"]
    assert credit and credit[0]["basis"] == "real" and credit[0]["value"] == 7
    links = lifecycle_v2.stage({"stage": "warranty"})["drill"]["through"]
    assert any(link["page"] == "assistant" and "warranty+policy" in link["href"] for link in links)


def test_sales_are_net_taxable_value_with_credit_notes_and_never_after_today(fake):
    pop = lifecycle_v2.stage({"stage": "invoice"})
    assert pop["kpis"][0]["value"] == 234000 and pop["kpis"][0]["basis"] == "real"
    assert pop["kpis"][1]["value"] == 26000
    assert pop["kpis"][2]["value"] == 2                # 1 over-invoiced order line + 1 invoice line with no order
    sql, params = q.statement("inv_m", {"level": "all", "keys": {}, "from": None, "to": None}, D(2026, 10, 31),
                              D(2027, 6, 1))
    assert "f.invoice_date <= %s" in sql and params[0] == D(2027, 6, 1) and "net_taxable_value" in sql


def test_record_names_lose_their_generator_tags(fake):
    pop = lifecycle_v2.stage({"stage": "procurement"})
    assert "(synthetic" not in pop["statements"]["see"]["text"]
    plan = lifecycle_v2.stage({"stage": "planning"})
    assert "Synthetic" not in plan["statements"]["see"]["text"]


def test_the_shortage_signal_values_only_the_overdue_plan_orders(fake):
    body = lifecycle_v2.overview({})
    sig = next(a for a in body["summary"]["next"] if a["stage"] == "procurement")
    assert sig["impact"]["value"] == 100000 and sig["basis"] == "predicted"
    assert "item:PP-MOT-0075" in sig["record_ids"]


# ---------- drill ----------

def test_drill_down_walks_all_product_order_production_order_serial_lot(fake):
    down = lifecycle_v2.drill({"stage": "production", "dir": "down"})["drill"]["down"]
    assert down["level"] == "product" and down["items"][0]["params"] == {"product": "FG00849", "stage": "production"}
    assert down["items"][0]["label"] == "FG00849" and "(synthetic" not in (down["items"][0]["sub"] or "")
    down = lifecycle_v2.drill({"product": "FG00849", "stage": "production", "dir": "down"})["drill"]["down"]
    assert down["level"] == "order" and down["items"][0]["params"]["line"] == "11"
    down = lifecycle_v2.drill({"line": "11", "stage": "production", "dir": "down"})["drill"]["down"]
    assert down["level"] == "production_order" and down["items"][0]["params"]["order_no"] == "PO-TP-1"
    assert down["items"][0]["params"]["line"] == "11"
    down = lifecycle_v2.drill({"line": "11", "order_no": "PO-TP-1", "stage": "production", "dir": "down"})
    assert down["drill"]["down"]["level"] == "serial" and down["drill"]["down"]["items"][0]["params"]["serial"] == "SN-1"
    down = lifecycle_v2.drill({"line": "11", "order_no": "PO-TP-1", "stage": "procurement", "dir": "down"})
    assert down["drill"]["down"]["level"] == "lot" and down["drill"]["down"]["items"][0]["params"]["lot"] == "LOT-9"
    down = lifecycle_v2.drill({"line": "11", "serial": "SN-1", "stage": "production", "dir": "down"})
    assert down["drill"]["down"]["items"][0]["record_id"] == "lot:LOT-9"
    down = lifecycle_v2.drill({"lot": "LOT-9", "stage": "production", "dir": "down"})["drill"]["down"]
    assert down["items"] == [] and down["missing"]


def test_drill_up_walks_back_lot_serial_order_product_all(fake):
    def up(**params):
        return lifecycle_v2.drill({**params, "stage": "production", "dir": "up"})["drill"]["up"]
    assert up(lot="LOT-9")["level"] == "production_order" and up(lot="LOT-9")["params"]["order_no"] == "PO-TP-1"
    assert up(line="11", serial="SN-1")["params"] == {"line": "11", "order_no": "PO-TP-1", "stage": "production"}
    assert up(line="11", order_no="PO-TP-1")["level"] == "order"
    assert up(order_no="PO-TP-1")["level"] == "product"
    assert up(line="11")["params"] == {"product": "FG00849", "stage": "production"}
    assert up(product="FG00849")["level"] == "all" and up() is None


def test_drill_down_says_why_when_the_join_is_not_supported(fake, monkeypatch):
    base = _drill_rows

    def rows(sql, params=()):
        if sql == q.LINE_ORDERS_SQL:
            return []
        if sql == q.LINE_STOCK_SQL:
            return [{"units": 2}]
        return base(sql, list(params))
    monkeypatch.setattr(q, "rows", rows)
    down = lifecycle_v2.drill({"line": "11", "stage": "production", "dir": "down"})["drill"]["down"]
    assert down["items"] == [] and "stock made before the production records" in down["missing"]


def test_drill_across_keeps_the_scope_and_follows_the_chain(fake):
    across = lifecycle_v2.drill({"line": "11", "from": "2026-01-01", "stage": "procurement",
                                 "dir": "across"})["drill"]["across"]
    assert [a["stage"] for a in across] == ["planning", "production", "delivery"]
    for a in across:
        assert a["params"]["line"] == "11" and a["params"]["from"] == "2026-01-01" and a["params"]["stage"] == a["stage"]
        assert a["basis"] in BASES and a["text"]
    assert "material ready" in across[0]["text"] and "PP-MOT-0075" in across[1]["text"]
    assert "Delivery exposure" in across[2]["text"]


@pytest.mark.parametrize("key", lifecycle_v2.STAGE_KEYS)
def test_drill_through_goes_only_to_pages_that_exist(fake, key):
    for params in ({}, {"product": "FG00849"}, {"line": "11", "order_no": "PO-TP-1"}):
        links = lifecycle_v2.drill({**params, "stage": key, "dir": "through"})["drill"]["through"]
        assert links
        for link in links:
            path = link["href"].split("?")[0]
            assert path in lifecycle_v2.PAGE_PATHS.values() and link["page"] in lifecycle_v2.PAGE_PATHS
            assert not any(path.startswith(p) for p in lifecycle_v2.REMOVED_PATHS)
        pop = lifecycle_v2.stage({**params, "stage": key})
        for href in _hrefs(pop):
            assert not any(href.split("?")[0].startswith(p) for p in lifecycle_v2.REMOVED_PATHS)
    graph = [link for link in lifecycle_v2.drill({"product": "FG00849", "stage": key, "dir": "through"})["drill"][
        "through"] if link["page"] == "graph"]
    assert any(link["href"] == "/graph?step=product%3AFG00849" for link in graph)


def test_drill_through_points_at_the_record(fake):
    def graph(key, **params):
        return [link["record_id"] for link in lifecycle_v2.drill({**params, "stage": key, "dir": "through"})[
            "drill"]["through"] if link["page"] == "graph"]
    assert graph("rfq")[0] == "rfq:RFQ-1"
    assert graph("procurement")[0] == "item:PP-MOT-0075"
    assert graph("production", order_no="PO-TP-1")[0] == "plan:PO-TP-1"
    assert graph("delivery")[0] == "shipment:SHP-2"
    assert graph("support")[0] == "ticket:TKT-00001"
    assert graph("warranty")[0] == "claim:CLM-00001"
    prod = lifecycle_v2.drill({"product": "FG00849", "stage": "production", "dir": "through"})["drill"]["through"]
    assert any(link["href"] == "/maintenance?product=FG00849" for link in prod)
    assert any(link["page"] == "assistant" and link["href"].startswith("/new?q=") for link in prod)


# ---------- 19-Dec: the values moved over from the removed Analytics & ML Insights page ----------

def test_procurement_says_the_lead_time_and_the_overdue_outside_processing_orders(fake):
    pop = lifecycle_v2.stage({"stage": "procurement"})
    have, see = pop["statements"]["have"], pop["statements"]["see"]
    assert "5 received, on average 12.0 days after the order date." in have["text"]      # 60 days / 5 received lines
    assert "2 of 4 outside-processing orders are past their expected return date (INR 6,000 of material held at " \
           "the vendors, plant-wide)." in see["text"]                       # due 2026-10-01 < data end 2026-10-31
    assert have["basis"] == see["basis"] == "simulated"
    assert "sim_outside_process_orders" in pop["source"]["tables"]
    assert "predict" not in (have["text"] + see["text"]).lower()             # recorded, never a lead-time prediction


def test_procurement_without_the_new_records_says_nothing_invented(fake):
    for row in fake["facts"]["po_m"]:
        row.pop("lead_days")
    fake["tables"].discard("sim_outside_process_orders")
    pop = lifecycle_v2.stage({"stage": "procurement"})
    assert pop["statements"]["have"]["text"].endswith("5 received.")
    assert "outside-processing" not in pop["statements"]["see"]["text"]


def test_production_says_work_in_progress_scrap_cost_and_open_non_conformances(fake):
    pop = lifecycle_v2.stage({"stage": "production"})
    have, see = pop["statements"]["have"]["text"], pop["statements"]["see"]["text"]
    assert "14 production orders (1 still open - work in progress)" in have
    assert "2 of 6 non-conformances still open" in have                        # popup-only read
    assert "INR 6,000 of scrapped material" in see                             # 5,000 + 1,000
    assert "sim_nonconformances" in pop["source"]["tables"]
    assert len(pop["kpis"]) <= 3                                               # moved as text, not as a 4th KPI


def test_the_costing_composition_compares_the_actual_cost_with_the_plan(fake):
    chart = lifecycle_v2.stage({"stage": "costing"})["chart"]
    assert chart["type"] == "composition"
    assert chart["plan_total"] == round(440000 / 38, 2) and chart["total"] == round(464000 / 38, 2)
    assert chart["vs_plan_pct"] == 5.5                                         # (464,000 - 440,000) / 440,000
    for row in fake["facts"]["orders_m"]:
        row["plan_mat"] = row["plan_op"] = None
    lifecycle_v2.clear_cache()
    chart = lifecycle_v2.stage({"stage": "costing"})["chart"]
    assert chart["plan_total"] is None and chart["vs_plan_pct"] is None        # missing, never 0


def test_the_material_block_carries_the_value_of_the_suggested_purchases(fake):
    block = next(b for b in lifecycle_v2.stage({"stage": "procurement"})["ml"] if b["key"] == "material_reorder")
    short = next(v for v in block["values"] if v["key"] == "plan_short")
    assert short["sub"].startswith("INR 5.0 L of suggested purchases; ")
    fake["plan"] = {**PLAN, "summary": {k: v for k, v in PLAN["summary"].items() if k != "purchase_value_inr"}}
    lifecycle_v2.clear_cache()
    block = next(b for b in lifecycle_v2.stage({"stage": "procurement"})["ml"] if b["key"] == "material_reorder")
    assert next(v for v in block["values"] if v["key"] == "plan_short")["sub"] == "demand forecast x BOM against stock"


@pytest.mark.parametrize("key", lifecycle_v2.STAGE_KEYS)
def test_no_drill_through_goes_to_the_removed_analytics_page(fake, key):
    assert "/analytics" in lifecycle_v2.REMOVED_PATHS and "analytics" not in lifecycle_v2.PAGE_PATHS
    for params in ({}, {"product": "FG00849"}):
        links = lifecycle_v2.stage({**params, "stage": key})["drill"]["through"]
        assert not any(link["href"].startswith("/analytics") or "Analytics" in link["label"] for link in links)
    pages = {link["page"] for link in lifecycle_v2.stage({"stage": "invoice"})["drill"]["through"]}
    assert "ml_dashboard" in pages                                  # the sales forecast lives on the ML Dashboard


# ---------- speed: reads, popup-only reads, caches ----------

def test_the_overview_reads_each_scoped_table_once_and_not_the_popup_only_reads(fake):
    lifecycle_v2.overview({})
    names = [n for n, _ in fake["reads"]]
    assert len(names) == len(set(names))
    assert not set(names) & set(q.LAZY)
    assert "unmatched" in names and "recon_m" in names
    fake["reads"].clear()
    lifecycle_v2.overview({})                          # kept: nothing read again
    assert fake["reads"] == []


def test_a_popup_reads_only_its_own_extra_reads_once(fake):
    lifecycle_v2.overview({})
    fake["reads"].clear()
    lifecycle_v2.stage({"stage": "production"})
    assert sorted(n for n, _ in fake["reads"]) == ["issues", "ncs", "ops", "serials"]
    fake["reads"].clear()
    lifecycle_v2.stage({"stage": "production"})
    lifecycle_v2.stage({"stage": "order"})
    assert fake["reads"] == []
    lifecycle_v2.stage({"stage": "procurement"})
    assert [n for n, _ in fake["reads"]] == ["reqs"]


def test_an_order_line_does_not_read_the_unmatched_invoices(fake):
    lifecycle_v2.overview({"line": "11"})
    assert all(level == "order" for _, level in fake["reads"])
    assert "unmatched" not in {n for n, _ in fake["reads"]}


def test_clear_cache_forgets_the_replies_and_the_reads(fake):
    lifecycle_v2.overview({"product": "FG00849"})
    first = len(fake["reads"])
    lifecycle_v2.clear_cache()
    lifecycle_v2.overview({"product": "FG00849"})
    assert len(fake["reads"]) == 2 * first


def test_every_fixed_read_has_one_parameter_per_placeholder_at_every_level():
    scopes = [{"level": "all", "keys": {}, "from": None, "to": None},
              {"level": "product", "keys": {"code": "FG00849", "pid": 1}, "from": D(2026, 4, 1), "to": None},
              {"level": "order", "keys": {"code": "FG00849", "pid": 1, "lid": 11, "so": 5, "so_date": D(2026, 9, 21),
                                          "customer": "C0014"}, "from": D(2026, 4, 1), "to": D(2026, 9, 30)}]
    for sc in scopes:
        for name in q.READS:
            sql, params = q.statement(name, sc, D(2026, 10, 31), D(2027, 6, 1))
            assert sql.count("%s") == len(params), (name, sc["level"])
            assert "{" not in sql, name
            if sc["level"] == "all" and not sc["from"]:
                assert "FG00849" not in params
    rfq_sql, rfq_params = q.statement("rfq_m", scopes[2], D(2026, 10, 31), D(2027, 6, 1))
    assert "r.sales_order_line_id = %s" in rfq_sql and 11 in rfq_params
    assert rfq_params[-1] == D(2026, 10, 1)                 # the day after "to" (an exclusive end)


def test_the_all_products_heavy_reads_wait_for_a_heavy_slot(monkeypatch):
    seen = []
    monkeypatch.setattr(q.production, "heavy", lambda make: seen.append(1) or [])
    monkeypatch.setattr(q, "rows", lambda sql, params=(): [])
    sc = {"level": "all", "keys": {}, "from": None, "to": None}
    q._one("ops", sc, D(2026, 10, 31), D(2027, 6, 1))
    q._one("so_m", sc, D(2026, 10, 31), D(2027, 6, 1))
    assert seen == [1]


# ---------- scope values and the API ----------

@pytest.mark.parametrize("params", [{"from": "2026/04/01"}, {"to": "2026-13-01"}, {"from": "2026-05-01", "to": "2026-04-01"},
                                    {"fy": "2627"}, {"product": "' OR 1=1"}, {"serial": "SN 1; DROP"},
                                    {"line": "x"}])
def test_a_bad_scope_value_is_a_bad_request(fake, params):
    with pytest.raises(lifecycle.BadRequest):
        lifecycle_v2.overview(params)


@pytest.mark.parametrize("params", [{"stage": "nope"}, {"stage": "rfq", "dir": "sideways"},
                                    {"stage": "rfq", "dir": "down", "limit": "99"}])
def test_a_bad_stage_dir_or_limit_is_a_bad_request(fake, params):
    with pytest.raises(lifecycle.BadRequest):
        lifecycle_v2.drill(params)


def test_unknown_records_are_not_found(fake):
    with pytest.raises(lifecycle.NotFound):
        lifecycle_v2.overview({"product": "FG99999"})
    for params in ({"order_no": "PO-NONE"}, {"serial": "SN-NONE"}, {"lot": "LOT-NONE"}):
        with pytest.raises(lifecycle.NotFound):
            lifecycle_v2.drill({**params, "stage": "production", "dir": "up"})


V2 = ("api_lifecycle_v2_overview", "api_lifecycle_v2_stage", "api_lifecycle_v2_drill")


def test_the_api_needs_a_sign_in_and_only_get(client, user, fake):
    for name in V2:
        assert api_get(client, name).status_code == 401
    client.force_login(user)
    for name in V2:
        assert api_post(client, name, {}).status_code == 405


def test_the_api_answers_and_maps_the_errors(client, user, fake, monkeypatch):
    client.force_login(user)
    r = api_get(client, "api_lifecycle_v2_overview", data={"product": "FG00849"})
    assert r.status_code == 200 and len(r.json()["stages"]) == 11
    r = api_get(client, "api_lifecycle_v2_stage", data={"stage": "order", "line": "11"})
    assert r.status_code == 200 and r.json()["stage"]["key"] == "order"
    r = api_get(client, "api_lifecycle_v2_drill", data={"stage": "order", "dir": "through"})
    assert r.status_code == 200 and r.json()["drill"]["through"]
    r = api_get(client, "api_lifecycle_v2_stage", data={"stage": "nope"})
    assert r.status_code == 400 and r.json()["error"] and r.json()["ready"] is False
    assert api_get(client, "api_lifecycle_v2_overview", data={"product": "FG99999"}).status_code == 404

    def down(scope):
        raise lifecycle.Unavailable(lifecycle.MYSQL_DOWN)
    lifecycle_v2.clear_cache()
    monkeypatch.setattr(q, "read", down)
    r = api_get(client, "api_lifecycle_v2_overview")
    assert r.status_code == 503 and r.json()["error"] == lifecycle.MYSQL_DOWN
    # the old page's route still answers (kept until the frontend switches)
    assert api_get(client, "api_lifecycle", data={}).status_code == 400


# ---------- 22-Dec: the alert's reason number (the Simple view's stage card) ----------

def test_every_alert_carries_its_reason_number_unit_and_short_words(fake):
    body = lifecycle_v2.overview({})
    fired = [s for s in body["stages"] if s["alert"]]
    assert {s["key"] for s in fired} >= {"planning", "procurement"}
    for s in fired:
        a = s["alert"]
        assert isinstance(a["value"], (int, float)), s["key"]
        assert a["unit"] in ("count", "qty", "pct", "inr", "days"), s["key"]
        assert a["short"] and len(a["short"].split()) <= 6, (s["key"], a["short"])
        # the reason's number is the number the alert text names (never the head KPI)
        number = re.search(r"\d[\d,]*(?:\.\d+)?", a["text"]).group(0).replace(",", "")
        assert abs(float(number) - a["value"]) < 0.06, (s["key"], a["text"], a["value"])
    planning = next(s for s in fired if s["key"] == "planning")
    assert planning["alert"]["unit"] == "count" and planning["alert"]["short"] == "Work centres over capacity"
    assert planning["kpi"]["key"] == "on_plan"                  # the head KPI stays as it was


def test_a_target_alert_sends_the_value_against_its_target():
    a = lifecycle_v2._target_alert(33.333, 40.0, 10, True, "Win rate", "simulated")
    assert a["level"] == "watch" and a["value"] == 33.33 and a["unit"] == "pct" and a["short"] == "Win rate, target 40 %"
    assert lifecycle_v2._target_alert(41.0, 40.0, 10, True, "Win rate", "simulated") is None
    b = lifecycle_v2._target_alert(5.0, 2.0, 10, False, "Scrap", "simulated", short="Scrap, target 2 %")
    assert b["level"] == "act" and b["value"] == 5.0 and b["short"] == "Scrap, target 2 %"
    plain = lifecycle_v2._alert("watch", "text", "rule", "real")
    assert plain["value"] is None and plain["unit"] is None and plain["short"] is None
