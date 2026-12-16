"""Thread metrics (16-Dec): the read-only API of portal/thread_metrics.py + thread_metrics_api.py.

- the data is a small hand-made order tree (finished pump PO-1 <- pump head PO-1-SA <- machined part PO-1-MC <- an
  outside-processed raw lot) with known numbers, its operation logs, lots, invoices, serials, allocations and the REAL
  freight line, in a throwaway SQLite copy (the module's own SQL, %s -> ?); the real MySQL is never used
- every cost element worked out by hand: material followed down the made lots, the outside-processing share of the
  invoices, scrap material moved pro rata, rework and scrap minutes inside the logs, the standard rollup with the BOM
  scrap allowance and the service share; the elements add up to the total; one serial against the order average;
  freight per unit and coverage; calibration beside the split; three-way match and material usage statuses
- the metrics on the same data (lead time avg / p90, vendor-held stock and age, rejection %, yields, scrap cost,
  schedule and delivery adherence, top lists), the product filter, the material plan shortages (a fake plan)
- make-or-buy: the assumed buy option is fixed per item and in its range; the recommendation follows the numbers
- missing tables -> ready false (core) or a part not checked (optional); MySQL down -> 503; bad values -> 400;
  unknown ones -> 404; sign-in and GET only; definitions cover every metric shown

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_thread_metrics.py -q -p no:cacheprovider
"""
import copy
import datetime
import sqlite3

import pytest

from portal import materials
from portal import thread_metrics as tm
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
ENDPOINTS = ("api_thread_cost", "api_thread_metrics", "api_thread_make_or_buy", "api_thread_definitions")
CREATED = "2024-07-01 10:00:00"


def _sql(value):
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


class FakeWarehouse:
    """warehouse.run_select_params on SQLite: the module's own SQL (%s -> ?); information_schema answered from the
    tables loaded (name + create time)."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        for name, rows in tables.items():
            columns = sorted(set().union(*(r.keys() for r in rows))) if rows else ["empty"]
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})",
                                  [[_sql(r.get(c)) for c in columns] for r in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema" in sql:
            return {"columns": ["name", "created"], "rows": [[n, CREATED] for n in self.names], "truncated": False}
        try:
            cursor = self.conn.execute(sql.replace("%s", "?"), tuple(_sql(p) for p in params))
        except sqlite3.Error as exc:
            raise warehouse.QueryError(str(exc)) from None
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()[:max_rows]],
                "truncated": False}


# ---------- the data (every number below is worked out by hand in the tests) ----------

def _item(code, kind, mob, policy, std):
    return {"item_code": code, "description": f"Item {code}", "item_type": kind, "make_or_buy": mob,
            "supply_policy": policy, "uom": "EA", "std_cost_inr": std}


def _line(bom, parent, no, comp, role, net, gross):
    return {"bom_id": bom, "line_no": no, "parent_item_code": parent, "component_item_code": comp, "role": role,
            "qty_per": net, "scrap_pct": round((gross / net - 1) * 100, 4), "gross_qty_per": gross}


def _order(no, level, item, parent, bom, started, good, scrap, rework, planned_finish, actual_finish, scrap_cost):
    return {"order_no": no, "order_level": level, "item_code": item, "parent_order_no": parent, "top_order_no": "PO-1",
            "bom_id": bom, "routing_id": f"RT-{item}-A", "planned_qty": good, "started_qty": started, "good_qty": good,
            "scrap_qty": scrap, "rework_qty": rework, "order_date": D(2024, 5, 10),
            "released_at": DT(2024, 5, 1, 8), "planned_start": DT(2024, 5, 2, 8), "planned_finish": planned_finish,
            "actual_start": DT(2024, 5, 2, 8), "actual_finish": actual_finish, "status": "Closed",
            "planned_material_cost_inr": 0, "actual_material_cost_inr": 0, "planned_operation_cost_inr": 0,
            "actual_operation_cost_inr": 0, "scrap_material_cost_inr": scrap_cost}


def _log(no, order, routing, op, wc, p_setup, p_run, a_setup, a_run, down, inp, good, scrap, rework, rate=10.0):
    return {"log_id": no, "order_no": order, "routing_id": routing, "op_no": op, "work_centre_code": wc,
            "setup_start": DT(2024, 5, 3, 8), "planned_setup_min": p_setup, "actual_setup_min": a_setup,
            "planned_run_min": p_run, "actual_run_min": a_run, "downtime_min": down, "input_qty": inp,
            "good_qty": good, "scrap_qty": scrap, "rework_qty": rework, "planned_cost_inr": (p_setup + p_run) * rate,
            "actual_cost_inr": (a_setup + a_run + down) * rate}


def _issue(no, order, bom, line, item, lot, qty, reason, cost):
    return {"issue_id": no, "order_no": order, "bom_id": bom, "bom_line_no": line, "item_code": item, "lot_no": lot,
            "qty": qty, "reason": reason, "substitute_used": "N", "cost_inr": cost}


def _lot(no, item, kind, supplier, source, price, qty):
    return {"lot_no": no, "item_code": item, "lot_kind": kind, "supplier_id": supplier, "source_order_no": source,
            "received_at": DT(2024, 4, 20, 10), "received_qty": qty, "unit_price_inr": price}


def _grn(no, po, line, vendor, item, lot, creates, delivered, rejected, received, kind="Supplier delivery"):
    return {"grn_no": no, "grn_kind": kind, "po_no": po, "po_line_no": line, "vendor_id": vendor, "item_code": item,
            "lot_no": lot, "creates_lot": creates, "osp_no": None, "delivered_qty": delivered,
            "accepted_qty": delivered - rejected, "rejected_qty": rejected, "received_at": received,
            "received_at_location": "SS Manufacturing stores"}


def _po_line(po, vendor, item, lot, qty, ordered, policy="Buy"):
    return {"po_no": po, "line_no": 1, "po_kind": "Material", "vendor_id": vendor, "item_code": item,
            "supply_policy": policy, "ordered_qty": qty, "unit_price_inr": 1, "order_date": ordered,
            "due_date": ordered, "lot_no": lot, "osp_no": None, "received_qty": qty, "invoiced_qty": qty,
            "line_status": "Closed"}


def _invoice(no, kind, vendor, po, item, lot, billed, amount, status="Matched"):
    return {"invoice_no": no, "invoice_kind": kind, "vendor_id": vendor, "po_no": po, "po_line_no": 1,
            "item_code": item, "lot_no": lot, "osp_no": None, "invoice_date": D(2024, 4, 25), "billed_qty": billed,
            "unit_price_inr": amount / billed, "amount_inr": amount, "match_status": status,
            "match_note": "1 piece lost at the vendor, not billed" if status != "Matched" else None}


def _tables():
    wc = [{"work_centre_code": c, "work_centre_name": c, "kind": k, "machine_id": None, "hourly_rate_inr": 600,
           "hours_per_day": 16} for c, k in (("SAW-01", "manual"), ("CNC-MC01", "machine"), ("ASSY-PH", "manual"),
                                            ("INSP-FIN", "inspection"), ("PACK-01", "manual"))]
    late = DT(2024, 5, 11, 0)
    return {
        "sim_items": [_item("FG1", "Finished product", "Make", "Assemble", 1114),
                      _item("FG2", "Finished product", "Make", "Assemble", 1000),
                      _item("SA1", "Subassembly", "Make", "Assemble", 103),
                      _item("MC1", "Machined component", "Make", "Make", 103),
                      _item("RM1", "Raw stock", "Buy", "Buy + outside process", 100),
                      _item("MOT", "Purchased part", "Buy", "Buy", 1000),
                      _item("CTN", "Purchased part", "Buy", "Buy", 10)],
        "sim_bom_headers": [{"bom_id": f"MBOM-{c}-A", "bom_type": "MBOM", "parent_item_code": c, "revision": "A",
                             "effective_from": D(2024, 1, 1), "effective_to": None, "base_qty": 1,
                             "status": "Released", "approval_status": "Approved"}
                            for c in ("FG1", "FG2", "SA1", "MC1")]
                           + [{"bom_id": "MBOM-FG1-C", "bom_type": "MBOM", "parent_item_code": "FG1", "revision": "C",
                               "effective_from": D(2024, 3, 1), "effective_to": None, "base_qty": 1,
                               "status": "Released", "approval_status": "Proposed"}],
        "sim_mbom_lines": [_line("MBOM-FG1-A", "FG1", 10, "SA1", "Pump head", 1, 1),
                           _line("MBOM-FG1-A", "FG1", 20, "MOT", "Motor", 1, 1),
                           _line("MBOM-FG1-A", "FG1", 30, "CTN", "Carton", 1, 1.1),
                           _line("MBOM-FG1-C", "FG1", 10, "MOT", "Motor", 5, 5),
                           _line("MBOM-FG2-A", "FG2", 10, "MOT", "Motor", 1, 1),
                           _line("MBOM-SA1-A", "SA1", 10, "MC1", "Casing", 1, 1),
                           _line("MBOM-MC1-A", "MC1", 10, "RM1", "Raw stock of Casing", 1, 1.03)],
        "sim_production_orders": [
            _order("PO-1", "Finished product", "FG1", None, "MBOM-FG1-A", 2, 2, 0, 0, DT(2024, 5, 10, 18), late, 0),
            _order("PO-1-SA", "Subassembly", "SA1", "PO-1", "MBOM-SA1-A", 2, 2, 0, 1, DT(2024, 5, 8, 18),
                   DT(2024, 5, 8, 12), 0),
            _order("PO-1-MC", "Machined component", "MC1", "PO-1-SA", "MBOM-MC1-A", 3, 2, 1, 0, DT(2024, 5, 6, 18),
                   DT(2024, 5, 6, 10), 100)],
        "sim_operation_logs": [
            _log("OL-1", "PO-1-MC", "RT-MC1-A", 10, "SAW-01", 10, 30, 10, 30, 0, 3, 3, 0, 0),
            _log("OL-2", "PO-1-MC", "RT-MC1-A", 20, "CNC-MC01", 10, 60, 10, 70, 20, 3, 2, 1, 0),
            _log("OL-3", "PO-1-SA", "RT-SA1-A", 10, "ASSY-PH", 0, 20, 0, 35, 0, 2, 2, 0, 1),
            _log("OL-4", "PO-1", "RT-FG1-A", 10, "INSP-FIN", 0, 10, 0, 10, 0, 2, 2, 0, 0),
            _log("OL-5", "PO-1", "RT-FG1-A", 20, "PACK-01", 0, 4, 0, 6, 0, 2, 2, 0, 0)],
        "sim_work_centres": wc,
        "sim_routing_operations": [
            {"routing_id": "RT-MC1-A", "op_no": 10, "work_centre_code": "SAW-01", "description": "Saw blank",
             "setup_min": 10, "run_min_per_unit": 10},
            {"routing_id": "RT-MC1-A", "op_no": 20, "work_centre_code": "CNC-MC01", "description": "CNC turning",
             "setup_min": 10, "run_min_per_unit": 20},
            {"routing_id": "RT-SA1-A", "op_no": 10, "work_centre_code": "ASSY-PH", "description": "Assemble",
             "setup_min": 0, "run_min_per_unit": 10},
            {"routing_id": "RT-FG1-A", "op_no": 10, "work_centre_code": "INSP-FIN", "description": "Inspect",
             "setup_min": 0, "run_min_per_unit": 5},
            {"routing_id": "RT-FG1-A", "op_no": 20, "work_centre_code": "PACK-01", "description": "Pack",
             "setup_min": 0, "run_min_per_unit": 2}],
        "sim_material_issues": [
            _issue("MI-1", "PO-1-MC", "MBOM-MC1-A", 10, "RM1", "LOT-RM1-001", 3, "Normal", 300),
            _issue("MI-2", "PO-1-SA", "MBOM-SA1-A", 10, "MC1", "FL-1-MC", 2, "Normal", 300),
            _issue("MI-3", "PO-1-SA", "MBOM-SA1-A", 10, "MC1", "FL-1-MC", 1, "Rework replacement", 150),
            _issue("MI-4", "PO-1", "MBOM-FG1-A", 10, "SA1", "FL-1-SA", 2, "Normal", 450),
            _issue("MI-5", "PO-1", "MBOM-FG1-A", 20, "MOT", "LOT-MOT-001", 1, "Normal", 1000),
            _issue("MI-6", "PO-1", "MBOM-FG1-A", 20, "MOT", "LOT-MOT-002", 1, "Normal", 1100),
            _issue("MI-7", "PO-1", "MBOM-FG1-A", 30, "CTN", "LOT-CTN-001", 2, "Normal", 20)],
        "sim_material_lots": [_lot("LOT-RM1-001", "RM1", "Supplier delivery", "SUP01", None, 100, 3),
                              _lot("LOT-MOT-001", "MOT", "Supplier delivery", "SUP02", None, 1000, 9),
                              _lot("LOT-MOT-002", "MOT", "Supplier delivery", "SUP02", None, 1100, 5),
                              _lot("LOT-CTN-001", "CTN", "Supplier delivery", "SUP02", None, 10, 50),
                              _lot("FL-1-MC", "MC1", "Production receipt", None, "PO-1-MC", 150, 2),
                              _lot("FL-1-SA", "SA1", "Production receipt", None, "PO-1-SA", 225, 2)],
        "sim_order_requirements": [
            {"order_no": "PO-1", "line_no": 10, "component_item_code": "SA1", "role": "Pump head", "uom": "EA",
             "required_qty": 2},
            {"order_no": "PO-1", "line_no": 20, "component_item_code": "MOT", "role": "Motor", "uom": "EA",
             "required_qty": 2},
            {"order_no": "PO-1", "line_no": 30, "component_item_code": "CTN", "role": "Carton", "uom": "EA",
             "required_qty": 2.2},
            {"order_no": "PO-1-SA", "line_no": 10, "component_item_code": "MC1", "role": "Casing", "uom": "EA",
             "required_qty": 2},
            {"order_no": "PO-1-MC", "line_no": 10, "component_item_code": "RM1", "role": "Raw stock", "uom": "EA",
             "required_qty": 3}],
        "sim_mbom_substitutes": [{"bom_id": "MBOM-X", "line_no": 1, "substitute_item_code": "Y", "ratio": 1}],
        "sim_serials": [{"serial_no": f"SN-1-00{n}", "order_no": "PO-1", "item_code": "FG1", "status": "Released",
                         "released_at": DT(2024, 5, 11, 9), "location_code": "03"} for n in (1, 2)],
        "sim_as_built_lines": [
            {"serial_no": s, "line": n, "component_item_code": c, "lot_no": lot, "qty": q}
            for s, mot in (("SN-1-001", "LOT-MOT-001"), ("SN-1-002", "LOT-MOT-002"))
            for n, c, lot, q in ((1, "SA1", "FL-1-SA", 1), (2, "MOT", mot, 1), (3, "CTN", "LOT-CTN-001", 1))],
        "sim_purchase_order_lines": [_po_line("PO-SUP-1", "SUP01", "RM1", "LOT-RM1-001", 3, D(2024, 1, 1),
                                              "Buy + outside process"),
                                     _po_line("PO-SUP-2", "SUP02", "MOT", "LOT-MOT-001", 10, D(2024, 1, 1)),
                                     _po_line("PO-SUP-3", "SUP02", "MOT", "LOT-MOT-002", 5, D(2024, 2, 1))],
        "sim_goods_receipts": [
            _grn("GRN-1", "PO-SUP-1", 1, "SUP01", "RM1", None, "N", 3, 0, DT(2024, 1, 11, 9)),
            _grn("GRN-2", "PO-SUP-1", 1, "SUB01", "RM1", "LOT-RM1-001", "Y", 3, 0, DT(2024, 1, 20, 9),
                 "Return from outside processing"),
            _grn("GRN-3", "PO-SUP-2", 1, "SUP02", "MOT", "LOT-MOT-001", "Y", 10, 1, DT(2024, 1, 21, 9)),
            _grn("GRN-4", "PO-SUP-3", 1, "SUP02", "MOT", "LOT-MOT-002", "Y", 5, 0, DT(2024, 3, 2, 9))],
        "sim_incoming_inspections": [{"inspection_no": f"IQC-{n}", "grn_no": f"GRN-{n}", "result": "Accepted",
                                      "rejected_qty": 1 if n == 3 else 0, "reason": None} for n in (1, 2, 3, 4)],
        "sim_outside_process_orders": [
            {"osp_no": "OSP-1", "osp_path": "Our material", "vendor_id": "SUB01", "item_code": "RM1",
             "operation": "Stress relieving", "lot_no": "LOT-RM1-001", "sent_qty": 3, "returned_qty": 3,
             "loss_qty": 0, "held_qty": 0, "dispatched_at": DT(2024, 1, 12), "expected_return_at": DT(2024, 1, 18),
             "returned_at": DT(2024, 1, 20), "status": "Returned", "material_unit_price_inr": 92,
             "service_rate_inr": 8},
            {"osp_no": "OSP-2", "osp_path": "Our material", "vendor_id": "SUB01", "item_code": "RM1",
             "operation": "Stress relieving", "lot_no": None, "sent_qty": 5, "returned_qty": 0, "loss_qty": 0,
             "held_qty": 5, "dispatched_at": DT(2024, 6, 20, 9), "expected_return_at": DT(2024, 6, 25, 9),
             "returned_at": None, "status": "At vendor", "material_unit_price_inr": 90, "service_rate_inr": 8}],
        "sim_supplier_invoices": [_invoice("SINV-1", "Material", "SUP01", "PO-SUP-1", "RM1", "LOT-RM1-001", 3, 276),
                                  _invoice("SINV-2", "Service", "SUB01", "PO-SUP-9", "RM1", "LOT-RM1-001", 3, 24,
                                           "Matched, difference explained"),
                                  _invoice("SINV-3", "Material", "SUP02", "PO-SUP-2", "MOT", "LOT-MOT-001", 9, 9000)],
        "sim_suppliers": [{"supplier_id": "SUP01", "supplier_name": "Synthetic Supplier 01"},
                          {"supplier_id": "SUP02", "supplier_name": "Synthetic Supplier 02"}],
        "sim_subcontractors": [{"vendor_id": "SUB01", "vendor_name": "Synthetic Heat Treater 01",
                                "supply_policy": "Buy + outside process", "service_share_pct": 8}],
        "sim_serial_allocations": [
            {"allocation_id": "ALC-1", "invoice_line_id": 501, "invoice_date": D(2024, 5, 20), "product_code": "FG1",
             "serial_no": "SN-1-001", "qty": 1, "shipment_no": "SHP-1"},
            {"allocation_id": "ALC-2", "invoice_line_id": 502, "invoice_date": D(2024, 5, 21), "product_code": "FG2",
             "serial_no": None, "qty": 1, "shipment_no": "SHP-2"},
            {"allocation_id": "ALC-3", "invoice_line_id": 503, "invoice_date": D(2024, 6, 29), "product_code": "FG1",
             "serial_no": None, "qty": 1, "shipment_no": "SHP-3"}],
        "sim_shipments": [
            {"shipment_no": "SHP-1", "invoice_date": D(2024, 5, 20), "promised_date": D(2024, 5, 25),
             "shipped_at": DT(2024, 5, 20, 12), "delivered_at": DT(2024, 5, 22, 12), "on_time": "Y", "days_late": 0,
             "status": "Delivered"},
            {"shipment_no": "SHP-2", "invoice_date": D(2024, 5, 21), "promised_date": D(2024, 5, 21),
             "shipped_at": DT(2024, 5, 21, 12), "delivered_at": DT(2024, 5, 24, 12), "on_time": "N", "days_late": 3,
             "status": "Delivered"},
            {"shipment_no": "SHP-3", "invoice_date": D(2024, 6, 29), "promised_date": D(2024, 7, 5),
             "shipped_at": DT(2024, 6, 30, 12), "delivered_at": None, "on_time": None, "days_late": None,
             "status": "In transit"}],
        "sim_cost_calibration": [{"product_code": "FG1", "calibration_factor": 0.5, "calibrated_cost_per_unit_inr": 1,
                                  "simulated_cost_per_unit_inr": 2, "target_share": 0.7, "note": "test",
                                  "calibrated_on": D(2024, 6, 30)}],
        "sim_capacity_plan": [{"work_centre_code": "CNC-MC01", "month": m, "available_hours": 400,
                               "planned_load_hours": 1, "actual_load_hours": 1, "utilisation_pct": u,
                               "actual_utilisation_pct": a} for m, u, a in (("2024-05", 50, 60), ("2024-06", 90, 95))],
        "fact_invoice_lines": [{"invoice_line_id": 501, "net_quantity": 3, "freight_amount": 300},
                               {"invoice_line_id": 502, "net_quantity": 1, "freight_amount": 0},
                               {"invoice_line_id": 999, "net_quantity": 1, "freight_amount": 50}],
        "fact_stock_ledger": [{"report_date": D(2024, 6, 30)}, {"report_date": D(2099, 1, 1)}],
    }


PLAN = {"ready": True, "as_of": "2024-06-30", "inputs": {"issues": []},
        "items": [{"item_code": "RM1", "description": "Raw 1", "item_type": "Raw stock", "status": "Shortage",
                   "shortage_qty": 5, "uom": "EA", "unit_cost_inr": 100, "need_by_date": "2024-07-10",
                   "order_by_date": "2024-07-01", "supplier": "Synthetic Supplier 01"},
                  {"item_code": "MOT", "status": "OK", "shortage_qty": 0, "unit_cost_inr": 1000},
                  {"item_code": "XX", "status": "Shortage", "shortage_qty": 1, "unit_cost_inr": 50}]}


@pytest.fixture
def mysql_copy(monkeypatch):
    """install() = every table; install(drop=[...]) = without these; install(change=fn) = fn(tables) first."""
    tm.clear_cache()
    monkeypatch.setattr(tm, "CACHE_SECONDS", 0)
    monkeypatch.setattr(tm, "today", lambda: D(2024, 7, 1))
    monkeypatch.setattr(materials, "overview", lambda scenario="expected": copy.deepcopy(PLAN))

    def install(drop=(), change=None):
        tables = copy.deepcopy(_tables())
        for name in drop:
            tables.pop(name)
        if change:
            change(tables)
        fake = FakeWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    yield install
    tm.clear_cache()


def _el(reply, key):
    return next(e for e in reply["elements"] if e["key"] == key)


def _metric(reply, key):
    return next(m for m in reply["metrics"] if m["key"] == key)


# ---------- sign-in, methods, errors ----------

def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, mysql_copy):
    mysql_copy()
    for name in ENDPOINTS:
        assert api_get(client, name).status_code == 401
    client.force_login(user)
    for name in ENDPOINTS:
        assert api_post(client, name, {}).status_code == 405
        assert api_get(client, name).status_code == 200


def test_without_the_core_tables_it_is_not_ready_never_a_500(client, user, mysql_copy):
    mysql_copy(drop=["sim_production_orders"])
    client.force_login(user)
    for name in ENDPOINTS[:3]:
        r = api_get(client, name, data={"product": "FG1"})
        assert r.status_code == 200
        body = r.json()
        assert body["ready"] is False and body["synthetic"] is True
        assert body["not_ready"]["missing_tables"] == ["sim_production_orders"]
        assert "production_demo" in body["not_ready"]["command"]


def test_without_the_optional_tables_the_parts_say_so(client, user, mysql_copy):
    mysql_copy(drop=["sim_supplier_invoices", "sim_order_requirements", "sim_serial_allocations"])
    client.force_login(user)
    body = api_get(client, "api_thread_cost", data={"product": "FG1"}).json()
    assert body["ready"] is True
    assert body["sources"]["supply"] is False and body["sources"]["requirements"] is False
    assert {"sim_supplier_invoices", "sim_order_requirements", "sim_serial_allocations"} <= set(
        body["missing_optional"])
    assert body["reconciliation"]["lots"]["checked"] is False
    assert body["reconciliation"]["material_usage"]["checked"] is False
    assert body["freight"]["known"] is False and _el(body, "outside_processing")["actual_inr"] == 0
    m = api_get(client, "api_thread_metrics").json()
    assert _metric(m, "supplier_lead_time")["value"] is None and "not there" in _metric(m, "supplier_lead_time")["note"]
    assert _metric(m, "delivery_adherence")["value"] is None


def test_mysql_down_is_a_503(client, user, monkeypatch):
    tm.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no")

    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    for name in ENDPOINTS[:3]:
        r = api_get(client, name)
        assert r.status_code == 503 and r.json()["error"] == tm.MYSQL_DOWN
    assert api_get(client, "api_thread_definitions").status_code == 200     # no read
    tm.clear_cache()


@pytest.mark.parametrize("name, params, status", [
    ("api_thread_cost", {"product": "FG 1!"}, 400), ("api_thread_cost", {"order": "X-1"}, 400),
    ("api_thread_cost", {"serial": "XX"}, 400), ("api_thread_cost", {"product": "FG1", "order": "PO-1"}, 400),
    ("api_thread_cost", {"product": "FG9"}, 404), ("api_thread_cost", {"order": "PO-9"}, 404),
    ("api_thread_cost", {"serial": "SN-9-001"}, 404),
    ("api_thread_metrics", {"from": "2024/01/01"}, 400), ("api_thread_metrics", {"from": "2024-02-30"}, 400),
    ("api_thread_metrics", {"from": "2024-06-01", "to": "2024-01-01"}, 400),
    ("api_thread_metrics", {"product": "FG9"}, 404),
    ("api_thread_make_or_buy", {"item": "RM1"}, 404), ("api_thread_make_or_buy", {"item": "a b"}, 400),
    ("api_thread_make_or_buy", {"product": "FG9"}, 404)])
def test_bad_values_are_400_and_unknown_ones_404(client, user, mysql_copy, name, params, status):
    mysql_copy()
    client.force_login(user)
    r = api_get(client, name, data=params)
    assert r.status_code == status and r.json()["error"]


def test_typed_values_only_reach_the_sql_as_parameters(client, user, mysql_copy):
    fake = mysql_copy()
    client.force_login(user)
    api_get(client, "api_thread_cost", data={"serial": "SN-1-001"})
    assert all("SN-1-001" not in sql for sql, _ in fake.calls)
    assert any("SN-1-001" in params for _, params in fake.calls)


# ---------- the cost rollup ----------

ACTUAL = {"raw_material": 184.0, "outside_processing": 16.0, "purchased_components": 2100.0, "packaging": 80.0,
          "labour": 300.0, "machine_time": 766.67, "assembly": 200.0, "inspection_test": 100.0,
          "rework": 300.0, "scrap": 433.33}
PLANNED = {"raw_material": 184.0, "outside_processing": 16.0, "purchased_components": 2000.0, "packaging": 60.0,
           "labour": 300.0, "machine_time": 500.0, "assembly": 200.0, "inspection_test": 100.0, "rework": 0.0,
           "scrap": 8.0}


def test_the_cost_of_a_product_element_by_element(client, user, mysql_copy):
    """Actual: raw lot 300 for 3 pieces, 8 % of it outside processing (service 24 / 276 + 24); 1 piece scrapped
    (100) moved pro rata out of raw / OSP -> raw 184, OSP 16; the scrapped piece's saw minutes (10 of 30) and CNC
    minutes (70 / 3) -> 100 + 233.33 + material 100 = scrap 433.33; rework: 15 minutes (1 x 10 x 1.5) = 150 + the
    rework replacement 150. Planned: standard rollup x 2 with the 3 % raw and 10 % carton scrap allowance; operations
    on the good output (the saw at (10 + 10 x 2) x 10 = 300, CNC (10 + 20 x 2) x 10 = 500)."""
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_cost", data={"product": "FG1"}).json()
    assert body["scope"] == "product" and body["units"] == 2 and body["orders"] == 1
    for key, value in ACTUAL.items():
        assert _el(body, key)["actual_inr"] == pytest.approx(value, abs=0.01), key
    for key, value in PLANNED.items():
        assert _el(body, key)["planned_inr"] == pytest.approx(value, abs=0.01), key
    t = body["totals"]
    assert t["actual_inr"] == pytest.approx(4480, abs=0.01) == pytest.approx(sum(ACTUAL.values()), abs=0.02)
    assert t["planned_inr"] == pytest.approx(3368, abs=0.01)
    assert t["actual_per_unit_inr"] == 2240 and t["planned_per_unit_inr"] == 1684
    assert t["variance_inr"] == 1112 and t["variance_pct"] == pytest.approx(33.02, abs=0.01)
    # the actual total = the finished order's material + every operation of the tree (2470 + 100 more motor + 1910)
    assert t["actual_inr"] == pytest.approx(450 + 2100 + 20 + 1400 + 350 + 160, abs=0.01)
    assert body["cost_version"].startswith("data 2024-06-30 | bom 2024-07-01T10:00")
    # freight: SN-1-001 on invoice line 501 = 300 / 3 per unit; SN-1-002 not allocated -> coverage 50 %
    f = body["freight"]
    assert f["known"] and f["per_unit_inr"] == 100 and f["units_allocated"] == 1 and f["coverage_pct"] == 50
    assert _el(body, "freight")["planned_inr"] is None and t["actual_with_freight_per_unit_inr"] == 2340
    # calibration beside the split, never in it
    c = body["calibration"]
    assert c["factor"] == 0.5 and c["calibrated_actual_per_unit_inr"] == 1120
    assert c["calibrated_planned_per_unit_inr"] == 842
    assert sum(e["actual_inr"] for e in body["elements"] if e["key"] != "freight") == pytest.approx(4480, abs=0.02)
    assert body["per_order"][0]["order_no"] == "PO-1" and body["per_order"][0]["actual_inr"] == 4480


def test_the_proposed_revision_is_never_the_standard(client, user, mysql_copy):
    """MBOM-FG1-C (5 motors) is effective earlier on paper but Proposed: the standard stays revision A."""
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_cost", data={"order": "PO-1"}).json()
    assert _el(body, "purchased_components")["planned_inr"] == 2000


def test_the_reconciliation_of_an_order_tree(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_cost", data={"order": "PO-1"}).json()
    assert [r["order_no"] for r in body["tree"]] == ["PO-1", "PO-1-SA", "PO-1-MC"]
    lots = {r["lot_no"]: r for r in body["reconciliation"]["lots"]["rows"]}
    assert set(lots) == {"LOT-RM1-001", "LOT-MOT-001", "LOT-MOT-002", "LOT-CTN-001"}   # down through the made lots
    assert lots["LOT-RM1-001"]["status"] == "matched_explained" and lots["LOT-RM1-001"]["service_invoice_inr"] == 24
    assert lots["LOT-RM1-001"]["delivered_qty"] == 3 and lots["LOT-RM1-001"]["accepted_qty"] == 3
    assert lots["LOT-MOT-001"]["status"] == "matched" and lots["LOT-MOT-001"]["billed_qty"] == 9
    assert lots["LOT-MOT-002"]["status"] == "no_invoice"
    assert lots["LOT-CTN-001"]["status"] == "no_purchase_order"
    r = body["reconciliation"]["lots"]
    assert (r["total"], r["matched"], r["explained"], r["problems"]) == (4, 1, 1, 2)
    assert r["rows"][0]["status"] not in ("matched", "matched_explained")          # problems first
    usage = body["reconciliation"]["material_usage"]
    lines = {(x["order_no"], x["line_no"]): x for x in usage["lines_rows"]}
    assert lines[("PO-1", 30)]["status"] == "under" and lines[("PO-1", 30)]["variance_qty"] == pytest.approx(-0.2)
    assert lines[("PO-1-SA", 10)]["status"] == "as_required" and lines[("PO-1-SA", 10)]["rework_qty"] == 1
    assert lines[("PO-1-MC", 10)]["status"] == "as_required"
    assert (usage["orders"], usage["lines"], usage["lines_over"], usage["lines_under"]) == (3, 5, 0, 1)


def test_one_serial_against_its_order_average(client, user, mysql_copy):
    """SN-1-002 used the 1,100 INR motor, SN-1-001 the 1,000 one: the order average 2,240 +/- 50; the two add up to
    the order; freight only for the allocated pump."""
    mysql_copy()
    client.force_login(user)
    one = api_get(client, "api_thread_cost", data={"serial": "SN-1-001"}).json()
    two = api_get(client, "api_thread_cost", data={"serial": "SN-1-002"}).json()
    assert one["scope"] == "serial" and one["units"] == 1
    assert one["totals"]["actual_inr"] == 2190 and two["totals"]["actual_inr"] == 2290
    assert _el(one, "purchased_components")["actual_inr"] == 1000
    assert one["totals"]["planned_inr"] == 1684
    motor = next(x for x in one["serial"]["own_lots"] if x["item_code"] == "MOT")
    assert motor["order_average_inr"] == 1050 and motor["difference_inr"] == -50
    assert one["freight"]["per_unit_inr"] == 100 and two["freight"]["known"] is False
    assert one["serial"]["shipment_no"] == "SHP-1"


def test_every_product_at_once(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_cost").json()
    assert body["scope"] == "all" and [p["product_code"] for p in body["products"]] == ["FG1"]
    assert body["products"][0]["actual_per_unit_inr"] == 2240 and body["products"][0]["calibration_factor"] == 0.5


# ---------- the metrics ----------

def test_every_metric_has_its_formula_source_and_refresh_point(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_metrics").json()
    assert [m["key"] for m in body["metrics"]] == list(tm.METRIC_KEYS)
    for m in body["metrics"]:
        d = tm.METRIC_DEFINITIONS[m["key"]]
        assert m["formula"] == d["formula"] and m["source_tables"] and m["refresh_point"].strip()
        assert m["real_or_synthetic"] in ("synthetic", "real", "real + synthetic") and isinstance(m["breakdown"], list)
    definitions = api_get(client, "api_thread_definitions").json()
    keys = {d["key"] for d in definitions["definitions"]}
    assert set(tm.METRIC_KEYS) | set(tm.COST_KEYS) | set(tm.MOB_KEYS) <= keys
    assert all(d["formula"] and d["source_tables"] and d["refresh_point"] for d in definitions["definitions"])


def test_the_metric_values_on_known_data(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_metrics").json()
    s = _metric(body, "shortages")
    assert s["value"] == 2 and s["values"]["value_inr"] == 550 and s["breakdown"][0]["item_code"] == "RM1"
    lead = _metric(body, "supplier_lead_time")                   # 10, 20 and 30 days (the return is no receipt)
    assert lead["value"] == 20 and lead["values"]["p90_days"] == 30
    sup = {r["key"]: r for r in lead["breakdown"] if r["dimension"] == "supplier"}
    assert sup["SUP02"]["avg_days"] == 25 and sup["SUP02"]["p90_days"] == 30 and sup["SUP01"]["receipts"] == 1
    held = _metric(body, "vendor_held_stock")
    assert held["value"] == 5 and held["values"]["value_inr"] == 450 and held["values"]["oldest_days"] == 10
    assert held["breakdown"][0]["overdue"] is True
    rej = _metric(body, "incoming_rejection")
    assert rej["value"] == pytest.approx(100 / 21, abs=0.001)
    assert {r["supplier_id"]: r["rejection_pct"] for r in rej["breakdown"]}["SUP02"] == pytest.approx(6.667, abs=0.001)
    assert _metric(body, "operation_cycle_time")["value"] == pytest.approx(100 * 151 / 124, abs=0.01)
    wip = _metric(body, "wip_age")
    assert wip["value"] == 0 and wip["note"] == tm.WIP_NOTE
    assert _metric(body, "first_pass_yield")["value"] == pytest.approx(500 / 7, abs=0.01)
    assert _metric(body, "final_yield")["value"] == pytest.approx(600 / 7, abs=0.01)
    assert _metric(body, "scrap_rate")["value"] == pytest.approx(100 / 7, abs=0.01)
    assert _metric(body, "scrap_cost")["value"] == pytest.approx(433.33, abs=0.01)
    assert _metric(body, "rework_rate")["values"]["rework_cost_inr"] == 300
    sched = _metric(body, "schedule_adherence")
    assert sched["value"] == pytest.approx(66.67, abs=0.01) and sched["breakdown"][0]["max_delay_hours"] == 6
    deliv = _metric(body, "delivery_adherence")
    assert deliv["value"] == 50 and deliv["values"]["in_transit"] == 1
    assert deliv["real_or_synthetic"] == "real + synthetic"
    assert _metric(body, "cost_variance")["value"] == 1112
    delays = _metric(body, "top_delays_product")["breakdown"]
    assert delays[0]["rank"] == 1 and delays[0]["product_code"] == "FG1" and delays[0]["total_delay_hours"] == 6
    ops = _metric(body, "top_delays_operation")["breakdown"]
    assert ops[0]["operation"] == "Machined component: op 20 CNC turning" and ops[0]["excess_min"] == 30
    over = _metric(body, "top_overruns_operation")["breakdown"]
    assert over[0]["description"] == "CNC turning" and over[0]["overrun_inr"] == 300
    prod = _metric(body, "top_overruns_product")["breakdown"][0]
    assert prod["product_code"] == "FG1" and prod["overrun_inr"] == 1112 and prod["largest_element"] == "scrap"


def test_the_product_and_date_filters(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_metrics", data={"product": "FG1"}).json()
    assert body["filters"]["product"] == "FG1"
    assert _metric(body, "shortages")["value"] == 1                    # XX is not in FG1's tree
    assert _metric(body, "delivery_adherence")["values"]["shipments"] == 2     # SHP-2 is FG2's
    late = api_get(client, "api_thread_metrics", data={"from": "2024-06-01"}).json()
    assert _metric(late, "final_yield")["value"] is None and _metric(late, "cost_variance")["value"] == 0
    assert _metric(late, "supplier_lead_time")["value"] is None


# ---------- make or buy ----------

def test_make_or_buy_with_an_assumed_buy_option(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = api_get(client, "api_thread_make_or_buy", data={"product": "FG1"}).json()
    assert body["total"] == 1 and body["assumption_note"] == tm.ASSUMPTION_NOTE
    item = body["items"][0]
    h, b = item["in_house"], item["buy"]
    assert item["item_code"] == "MC1" and h["cost_per_piece_inr"] == 850 and h["scrap_pct"] == pytest.approx(33.33)
    assert h["lead_time_route_days"] == pytest.approx(170 / 960, abs=0.01) and h["cnc_share_pct"] == 100
    assert body["capacity"]["peak_utilisation_pct"] == 95
    factor = tm.buy_factor("MC1")
    assert 0.9 <= factor <= 1.4 and factor == tm.buy_factor("MC1") and 21 <= b["lead_time_days"] <= 35
    assert b["assumption"] is True and b["label"] == tm.ASSUMPTION_NOTE and b["supplier_id"] == "SUP01"
    assert b["quote_per_piece_inr"] == pytest.approx(850 * factor, abs=0.01)
    assert b["total_per_piece_inr"] == pytest.approx(850 * factor * 1.05, abs=0.02)      # + 3 % freight + 2 % check
    assert b["incoming_rejection_pct"] == 0
    diff = item["comparison"]["cost_difference_pct"]
    rec = item["recommendation"]
    assert len(rec["reasons"]) == 4 and tm.ASSUMPTION_NOTE in rec["text"]
    assert any(r.startswith("Capacity:") for r in rec["reasons"]) and any(r.startswith("Lead time:") for r in
                                                                           rec["reasons"])
    if diff <= -tm.COST_MARGIN_PCT:
        assert rec["decision"].startswith("Buy")          # cheaper, capacity tight
    else:
        assert rec["decision"].startswith("Make")


def test_the_recommendation_rules():
    h = {"cnc_hours_per_month": 10}
    assert tm._recommend(-10, 30, 2, 3, 1, 50, h)["decision"].startswith("Buy")       # cheaper, quality not worse
    assert tm._recommend(-10, 30, 2, 1, 3, 50, h)["decision"].startswith("Make for now")
    assert tm._recommend(-10, 30, 2, 1, 3, 90, h)["decision"].startswith("Buy")       # capacity tight
    assert tm._recommend(10, 30, 2, 1, 0, 50, h)["decision"] == "Make"
    assert tm._recommend(2, 30, 2, 1, 0, 50, h)["decision"].startswith("Make - buying gives no clear")
    assert tm._recommend(2, 30, 2, 1, 0, 90, h)["decision"].startswith("Make - but CNC capacity is tight")


def test_the_buy_assumptions_are_fixed_per_item_and_in_range():
    codes = [f"MC-{n}" for n in range(200)]
    factors = [tm.buy_factor(c) for c in codes]
    leads = [tm.buy_lead_days(c) for c in codes]
    assert min(factors) >= 0.9 and max(factors) <= 1.4 and len(set(factors)) > 50
    assert min(leads) >= 21 and max(leads) <= 35 and len(set(leads)) > 5
