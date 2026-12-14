"""Production digital thread, stage 4 (14-Dec): the read-only API of the Production page (portal/production.py,
production_api.py) and the chat's registration of the production sim_ tables (portal/rag/agent.py).

- every endpoint on a FAKE warehouse (an in-memory SQLite copy of the tables; the SQL is the module's own, %s -> ?):
  the reply shapes, the numbers against values worked out by hand from a small fixture (one finished-product order
  fed by one machined-component order), the filters, the real-data check (MR issues versus SI receipts per month)
- the reconciliation checks on the GENERATED data of ml/production_demo.py (the fake BOM of test_production_demo.py)
- missing sim_ tables: ready false with the command (never a 500); MySQL down: 503; a bad filter / lot: 400 and
  nothing read; an unknown lot: 404
- traceability: the order tree (BOM and route revisions, the later revision not yet used, lots and suppliers,
  operations and machine, inspections, NCs, receipts) with the documents of the registry (test database), and a
  material lot backwards (where used)
- the chat: production questions pick the production tables; plain sales / forecast / stock / machine questions do
  not; the answer step of a production query says the records are simulated

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_production.py -q -p no:cacheprovider
"""
import datetime
import decimal
import sqlite3

import pytest

from ml import production_demo as demo
from portal import production
from portal.rag import warehouse
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
TODAY = "2026-12-14"
ENDPOINTS = ("api_production", "api_production_material", "api_production_yield", "api_production_time",
             "api_production_quality", "api_production_cost", "api_production_lots", "api_production_trace")
FILTERED = ENDPOINTS[:6]


# ---------- the fake warehouse ----------

def _sql_value(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


class FakeWarehouse:
    """warehouse.run_select_params on SQLite: the module's own SQL (%s -> ?); information_schema answered from the
    tables loaded; CURDATE() is TODAY. tables = {name: (columns, rows as dicts)}."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.conn.create_function("CURDATE", 0, lambda: TODAY)
        self.calls = []
        for name, (columns, rows) in tables.items():
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' for _ in columns)})",
                                  [[_sql_value(row.get(c)) for c in columns] for row in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        columns = [d[0] for d in cursor.description]
        return {"columns": columns, "rows": [list(r) for r in cursor.fetchall()[:max_rows]], "truncated": False}


COLUMNS = {t.name: [c[0] for c in t.columns] for t in demo.TABLES}
COLUMNS.update({
    "sim_items": ["item_code", "description", "item_type", "make_or_buy", "uom", "std_cost_inr", "synthetic"],
    "sim_bom_headers": ["bom_id", "bom_type", "parent_item_code", "revision", "effective_from", "effective_to",
                        "status", "change_note", "synthetic"],
    "sim_mbom_lines": ["bom_id", "line_no", "parent_item_code", "component_item_code", "role", "qty_per", "uom",
                       "scrap_pct", "gross_qty_per", "synthetic"],
    "sim_mbom_substitutes": ["bom_id", "line_no", "component_item_code", "substitute_item_code", "ratio", "synthetic"],
    "sim_suppliers": ["supplier_id", "supplier_name", "synthetic"],
    "fact_stock_ledger": ["stock_ledger_id", "report_date", "product_id", "movement_type_id", "posting_date",
                          "document_no", "doc_row", "quantity", "transaction_value"],
    "dim_products": ["product_id", "product_code", "item_group"],
    "dim_stock_movement_types": ["movement_type_id", "movement_type"],
})


def _tables(rows):
    return {name: (COLUMNS[name], rows.get(name, [])) for name in COLUMNS}


# ---------- a small fixture, worked out by hand ----------
# PO-TP-0001 (FG00849, 10 good of 11 started, 1 scrapped at the run test, 2 reworked at mounting) is fed by
# PO-TP-0001-RT (MC-X, 11 good of 12 started, 1 scrapped at the saw).

def _orders():
    common = {"synthetic": "Y", "source": "test", "status": "Closed", "order_date": D(2024, 5, 10),
              "released_at": DT(2024, 5, 1, 8)}
    return [
        {**common, "order_no": "PO-TP-0001", "order_level": "Finished product", "item_code": "FG00849",
         "parent_order_no": None, "top_order_no": "PO-TP-0001", "bom_id": "MBOM-FG00849-A",
         "routing_id": "RT-FG00849-A", "planned_qty": 10, "started_qty": 11, "good_qty": 10, "scrap_qty": 1,
         "rework_qty": 2, "planned_start": DT(2024, 5, 8, 6), "planned_finish": DT(2024, 5, 10, 18),
         "actual_start": DT(2024, 5, 8, 6), "actual_finish": DT(2024, 5, 10, 12), "source_document_no": "SI 7",
         "source_doc_row": 10, "planned_material_cost_inr": 11000, "actual_material_cost_inr": 12210,
         "planned_operation_cost_inr": 500, "actual_operation_cost_inr": 600, "scrap_material_cost_inr": 1110},
        {**common, "order_no": "PO-TP-0001-RT", "order_level": "Machined component", "item_code": "MC-X",
         "parent_order_no": "PO-TP-0001", "top_order_no": "PO-TP-0001", "bom_id": "MBOM-MC-X-A",
         "routing_id": "RT-MC-X-A", "planned_qty": 11, "started_qty": 12, "good_qty": 11, "scrap_qty": 1,
         "rework_qty": 0, "planned_start": DT(2024, 5, 2, 6), "planned_finish": DT(2024, 5, 3, 6),
         "actual_start": DT(2024, 5, 2, 6), "actual_finish": DT(2024, 5, 3, 12), "source_document_no": None,
         "source_doc_row": None, "planned_material_cost_inr": 577.5, "actual_material_cost_inr": 540,
         "planned_operation_cost_inr": 200, "actual_operation_cost_inr": 260, "scrap_material_cost_inr": 45},
    ]


def _log(log_id, order_no, routing_id, op_no, wc, inp, good, scrap, rework, ps, as_, pr, ar, down, machine=None):
    return {"log_id": log_id, "order_no": order_no, "routing_id": routing_id, "op_no": op_no, "work_centre_code": wc,
            "machine_id": machine, "operator_code": "OPR-01", "setup_start": DT(2024, 5, 2, 6),
            "setup_end": DT(2024, 5, 2, 7), "run_start": DT(2024, 5, 2, 7), "run_end": DT(2024, 5, 2, 9 + op_no // 10),
            "planned_setup_min": ps, "actual_setup_min": as_, "planned_run_min": pr, "actual_run_min": ar,
            "downtime_min": down, "downtime_reason": "Tool change" if down else None, "input_qty": inp,
            "good_qty": good, "scrap_qty": scrap, "rework_qty": rework, "scrap_reason": None,
            "planned_cost_inr": 0, "actual_cost_inr": 0, "source": "test", "synthetic": "Y"}


def _issue(issue_id, order_no, bom_id, line, item, lot, qty, unit, std, reason, at):
    return {"issue_id": issue_id, "order_no": order_no, "bom_id": bom_id, "bom_line_no": line, "item_code": item,
            "lot_no": lot, "qty": qty, "uom": "EA", "issued_at": at, "op_no": 10, "reason": reason,
            "substitute_used": "N", "nc_no": None, "std_unit_cost_inr": std, "unit_cost_inr": unit,
            "cost_inr": qty * unit, "source": "test", "synthetic": "Y"}


def _result(n, order_no, plan_id, op_no, result, value):
    return {"result_id": f"IR-{n:06d}", "order_no": order_no, "plan_id": plan_id, "op_no": op_no, "sample_no": n,
            "attempt": 1, "measured_value": value, "result": result, "measured_at": DT(2024, 5, 9, 10),
            "nc_no": "NC-00002" if result == "Fail" else None, "source": "test", "synthetic": "Y"}


def fixture_rows():
    y = {"synthetic": "Y", "source": "test"}
    rows = {
        "sim_items": [
            {"item_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW", "item_type": "Finished product", "uom": "EA", "std_cost_inr": None},
            {"item_code": "MC-X", "description": "Machined rotor set (synthetic item)", "item_type": "Machined component", "uom": "EA", "std_cost_inr": 100},
            {"item_code": "RM-A", "description": "Rotor blank", "item_type": "Raw stock", "uom": "EA", "std_cost_inr": 50},
            {"item_code": "PP-MOT", "description": "Motor 7.5 kW", "item_type": "Purchased part", "uom": "EA", "std_cost_inr": 1000}],
        "sim_bom_headers": [
            {"bom_id": "MBOM-FG00849-A", "bom_type": "MBOM", "parent_item_code": "FG00849", "revision": "A",
             "effective_from": D(2024, 4, 1), "effective_to": D(2026, 12, 31), "status": "Superseded", "change_note": "First issue"},
            {"bom_id": "MBOM-FG00849-B", "bom_type": "MBOM", "parent_item_code": "FG00849", "revision": "B",
             "effective_from": D(2027, 1, 1), "effective_to": None, "status": "Released", "change_note": "Second kit"},
            {"bom_id": "EBOM-FG00849-A", "bom_type": "EBOM", "parent_item_code": "FG00849", "revision": "A",
             "effective_from": D(2024, 4, 1), "effective_to": None, "status": "Released", "change_note": "-"},
            {"bom_id": "MBOM-MC-X-A", "bom_type": "MBOM", "parent_item_code": "MC-X", "revision": "A",
             "effective_from": D(2024, 4, 1), "effective_to": None, "status": "Released", "change_note": "First issue"}],
        "sim_mbom_lines": [
            {"bom_id": "MBOM-FG00849-A", "line_no": 10, "component_item_code": "MC-X", "role": "Rotor set", "qty_per": 1, "uom": "EA", "scrap_pct": 0, "gross_qty_per": 1},
            {"bom_id": "MBOM-FG00849-A", "line_no": 20, "component_item_code": "PP-MOT", "role": "Motor", "qty_per": 1, "uom": "EA", "scrap_pct": 0, "gross_qty_per": 1},
            {"bom_id": "MBOM-MC-X-A", "line_no": 10, "component_item_code": "RM-A", "role": "Raw stock", "qty_per": 1, "uom": "EA", "scrap_pct": 5, "gross_qty_per": 1.05}],
        "sim_suppliers": [{"supplier_id": "SUP01", "supplier_name": "Synthetic Supplier 01"},
                          {"supplier_id": "SUP03", "supplier_name": "Synthetic Supplier 03"}],
        "sim_work_centres": [
            {**y, "work_centre_code": c, "work_centre_name": n, "kind": k, "machine_id": m, "hourly_rate_inr": r,
             "hours_per_day": 16, "rate_source": "test", "valid_from": D(2024, 4, 1)}
            for c, n, k, m, r in (("ASSY-FIN", "Final assembly", "manual", None, 450), ("TEST-RUN", "Run test", "test", None, 600),
                                  ("CNC-MC01", "CNC turning on MC01", "machine", "MC01", 700))],
        "sim_routings": [
            {**y, "routing_id": r, "item_code": i, "revision": "A", "effective_from": D(2024, 4, 1), "effective_to": None,
             "status": "Approved", "description": f"Route of {i}"} for r, i in (("RT-FG00849-A", "FG00849"), ("RT-MC-X-A", "MC-X"))],
        "sim_routing_operations": [
            {**y, "routing_id": "RT-FG00849-A", "op_no": 10, "work_centre_code": "ASSY-FIN", "description": "Mount",
             "setup_min": 20, "run_min_per_unit": 10, "planned_scrap_pct": 0, "effective_from": D(2024, 4, 1),
             "work_instruction_doc": "WI-FG00849-A-010"},
            {**y, "routing_id": "RT-FG00849-A", "op_no": 20, "work_centre_code": "TEST-RUN", "description": "Run test",
             "setup_min": 10, "run_min_per_unit": 5, "planned_scrap_pct": 0.3, "effective_from": D(2024, 4, 1),
             "work_instruction_doc": "WI-FG00849-A-020"},
            {**y, "routing_id": "RT-MC-X-A", "op_no": 10, "work_centre_code": "CNC-MC01", "description": "CNC turning",
             "setup_min": 15, "run_min_per_unit": 5, "planned_scrap_pct": 3, "effective_from": D(2024, 4, 1),
             "work_instruction_doc": "WI-MC-X-A-010"}],
        "sim_inspection_plans": [
            {**y, "plan_id": "IP-FG00849-020-1", "item_code": "FG00849", "routing_id": "RT-FG00849-A", "op_no": 20,
             "characteristic": "Flow at rated speed", "unit": "L/min", "nominal": 123, "lower_limit": 114,
             "upper_limit": 132, "sampling": "Every unit", "sample_size": None, "effective_from": D(2024, 4, 1)},
            {**y, "plan_id": "IP-MC-X-010-1", "item_code": "MC-X", "routing_id": "RT-MC-X-A", "op_no": 10,
             "characteristic": "Rotor outer diameter", "unit": "mm", "nominal": 69.94, "lower_limit": 69.925,
             "upper_limit": 69.96, "sampling": "Sample", "sample_size": 5, "effective_from": D(2024, 4, 1)}],
        "sim_production_orders": _orders(),
        "sim_operation_logs": [
            _log("OL-000001", "PO-TP-0001-RT", "RT-MC-X-A", 10, "CNC-MC01", 12, 11, 1, 0, 15, 15, 60, 66, 9, "MC01"),
            _log("OL-000002", "PO-TP-0001", "RT-FG00849-A", 10, "ASSY-FIN", 11, 11, 0, 2, 20, 22, 100, 110, 0),
            _log("OL-000003", "PO-TP-0001", "RT-FG00849-A", 20, "TEST-RUN", 11, 10, 1, 0, 10, 10, 50, 80, 10)],
        "sim_material_lots": [
            {**y, "lot_no": "LOT-RM-A-001", "item_code": "RM-A", "lot_kind": "Supplier delivery", "supplier_id": "SUP01",
             "source_order_no": None, "received_at": DT(2024, 5, 1, 9), "received_qty": 20, "unit_price_inr": 45,
             "supplier_batch": "HT1", "certificate_doc": "MTC-LOT-RM-A-001"},
            {**y, "lot_no": "LOT-PP-MOT-001", "item_code": "PP-MOT", "lot_kind": "Supplier delivery", "supplier_id": "SUP03",
             "source_order_no": None, "received_at": DT(2024, 5, 4, 9), "received_qty": 15, "unit_price_inr": 1020,
             "supplier_batch": None, "certificate_doc": None},
            {**y, "lot_no": "FL-TP-0001-RT", "item_code": "MC-X", "lot_kind": "Production receipt", "supplier_id": None,
             "source_order_no": "PO-TP-0001-RT", "received_at": DT(2024, 5, 3, 13), "received_qty": 11,
             "unit_price_inr": 90, "supplier_batch": None, "certificate_doc": None}],
        "sim_material_issues": [
            _issue("MI-000001", "PO-TP-0001-RT", "MBOM-MC-X-A", 10, "RM-A", "LOT-RM-A-001", 12, 45, 50, "Normal", DT(2024, 5, 2, 6)),
            _issue("MI-000002", "PO-TP-0001", "MBOM-FG00849-A", 10, "MC-X", "FL-TP-0001-RT", 10, 90, 100, "Normal", DT(2024, 5, 8, 6)),
            _issue("MI-000003", "PO-TP-0001", "MBOM-FG00849-A", 10, "MC-X", "FL-TP-0001-RT", 1, 90, 100, "Replacement for scrap", DT(2024, 5, 9, 6)),
            _issue("MI-000004", "PO-TP-0001", "MBOM-FG00849-A", 20, "PP-MOT", "LOT-PP-MOT-001", 10, 1020, 1000, "Normal", DT(2024, 5, 8, 6)),
            _issue("MI-000005", "PO-TP-0001", "MBOM-FG00849-A", 20, "PP-MOT", "LOT-PP-MOT-001", 1, 1020, 1000, "Replacement for scrap", DT(2024, 5, 9, 6))],
        "sim_inspection_results": (
            [_result(n, "PO-TP-0001", "IP-FG00849-020-1", 20, "Fail" if n == 11 else "Pass", 100.0 if n == 11 else 120 + n)
             for n in range(1, 12)]
            + [_result(20 + n, "PO-TP-0001-RT", "IP-MC-X-010-1", 10, "Pass", 69.94) for n in range(1, 6)]),
        "sim_nonconformances": [
            {**y, "nc_no": "NC-00001", "order_no": "PO-TP-0001", "op_no": 10, "item_code": "FG00849", "lot_no": None,
             "defect_code": "MNT-01", "defect_description": "Coupling misaligned - realigned", "qty_affected": 2,
             "disposition": "Rework", "detected_at": DT(2024, 5, 8, 9), "closed_at": DT(2024, 5, 8, 12), "status": "Closed"},
            {**y, "nc_no": "NC-00002", "order_no": "PO-TP-0001", "op_no": 20, "item_code": "FG00849",
             "lot_no": "LOT-PP-MOT-001", "defect_code": "RUN-04", "defect_description": "Seized rotor", "qty_affected": 1,
             "disposition": "Scrap", "detected_at": DT(2026, 10, 1, 9), "closed_at": None, "status": "Open"},
            {**y, "nc_no": "NC-00003", "order_no": "PO-TP-0001-RT", "op_no": 10, "item_code": "MC-X",
             "lot_no": "LOT-RM-A-001", "defect_code": "CST-01", "defect_description": "Material defect found at cut",
             "qty_affected": 1, "disposition": "Scrap", "detected_at": DT(2024, 5, 2, 10), "closed_at": DT(2024, 5, 3, 10),
             "status": "Closed"}],
        "sim_production_receipts": [
            {**y, "finished_lot_no": "FL-TP-0001", "order_no": "PO-TP-0001", "item_code": "FG00849",
             "order_level": "Finished product", "qty_received": 10, "received_at": DT(2024, 5, 10, 18),
             "receipt_doc_no": "SI 7", "receipt_doc_row": 10, "warehouse_code": "03", "unit_material_cost_inr": 1221},
            {**y, "finished_lot_no": "FL-TP-0001-RT", "order_no": "PO-TP-0001-RT", "item_code": "MC-X",
             "order_level": "Machined component", "qty_received": 11, "received_at": DT(2024, 5, 3, 13),
             "receipt_doc_no": "SIM-GR-00001", "receipt_doc_row": 1, "warehouse_code": "WIP", "unit_material_cost_inr": 49.09}],
        # the real stock ledger: SI 7 row 10 is the anchor; MR issues of a raw material and a consumable; a closing
        # balance row (no document) that must not count
        "dim_products": [{"product_id": 1, "product_code": "FG00849", "item_group": "Finished goods"},
                         {"product_id": 2, "product_code": "RM0001", "item_group": "Raw material"},
                         {"product_id": 3, "product_code": "CO00001", "item_group": "Consumables"},
                         {"product_id": 4, "product_code": "FG09999", "item_group": "Finished goods"}],
        "dim_stock_movement_types": [{"movement_type_id": 1, "movement_type": "Production"},
                                     {"movement_type_id": 2, "movement_type": "Closing balance"},
                                     {"movement_type_id": 3, "movement_type": "COGS"}],
        "fact_stock_ledger": [
            {"stock_ledger_id": 1, "report_date": D(2026, 10, 31), "product_id": 1, "movement_type_id": 1,
             "posting_date": D(2024, 5, 10), "document_no": "SI 7", "doc_row": 10, "quantity": 10, "transaction_value": 300000},
            {"stock_ledger_id": 2, "report_date": D(2026, 10, 31), "product_id": 2, "movement_type_id": 1,
             "posting_date": D(2024, 5, 2), "document_no": "MR 1", "doc_row": 1, "quantity": -12, "transaction_value": -540},
            {"stock_ledger_id": 3, "report_date": D(2026, 10, 31), "product_id": 3, "movement_type_id": 1,
             "posting_date": D(2024, 5, 3), "document_no": "MR 2", "doc_row": 1, "quantity": -4, "transaction_value": -100},
            {"stock_ledger_id": 4, "report_date": D(2026, 10, 31), "product_id": 4, "movement_type_id": 1,
             "posting_date": D(2024, 6, 1), "document_no": "SI 8", "doc_row": 1, "quantity": 5, "transaction_value": 5000},
            {"stock_ledger_id": 5, "report_date": D(2026, 10, 31), "product_id": 2, "movement_type_id": 1,
             "posting_date": D(2024, 6, 2), "document_no": "MR 3", "doc_row": 1, "quantity": -40, "transaction_value": -2000},
            {"stock_ledger_id": 6, "report_date": D(2026, 10, 31), "product_id": 2, "movement_type_id": 2,
             "posting_date": None, "document_no": None, "doc_row": None, "quantity": None, "transaction_value": 0},
            {"stock_ledger_id": 7, "report_date": D(2026, 10, 31), "product_id": 4, "movement_type_id": 3,
             "posting_date": D(2024, 6, 3), "document_no": "IN 9", "doc_row": 1, "quantity": -1, "transaction_value": -999}],
    }
    return rows


@pytest.fixture(autouse=True)
def fresh_cache():
    production.clear_cache()
    yield
    production.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    """install(rows=None, drop=()) - the fixture's tables (or rows), without the tables named in drop."""
    def install(rows=None, drop=()):
        tables = {name: value for name, value in _tables(rows or fixture_rows()).items() if name not in drop}
        made = FakeWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", made)
        return made
    return install


def by(rows, **match):
    return next(r for r in rows if all(r.get(k) == v for k, v in match.items()))


# ---------- sign-in, methods, missing tables, MySQL down, bad input ----------

def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, fake):
    fake()
    for name in ENDPOINTS:
        assert api_get(client, name).status_code == 401
    client.force_login(user)
    for name in ENDPOINTS:
        assert api_post(client, name, {}).status_code == 405


@pytest.mark.django_db
def test_without_the_sim_tables_every_view_says_how_to_make_them(client, user, fake):
    fake(drop=production.PRODUCTION_TABLES)
    client.force_login(user)
    for name in FILTERED + ("api_production_lots",):
        r = api_get(client, name)
        body = r.json()
        assert r.status_code == 200 and body["ready"] is False and body["synthetic"] is True, name
        assert body["not_ready"]["command"] == "python ml/production_demo.py"
        assert set(production.PRODUCTION_TABLES) <= set(body["not_ready"]["missing_tables"])
        assert "python ml/production_demo.py" in body["not_ready"]["text"]
    r = api_get(client, "api_production_trace", data={"lot": "FL-TP-0001"})
    assert r.status_code == 200 and r.json()["ready"] is False and r.json()["tree"] is None
    # the real-data check needs only the stock ledger: it is there even before the records are generated
    real = api_get(client, "api_production_material").json()["real_check"]
    assert real["real"] is True and [m["month"] for m in real["months"]] == ["May 2024", "Jun 2024"]


@pytest.mark.django_db
def test_mysql_down_is_a_503_never_a_500(client, user, monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    for name in ENDPOINTS:
        r = api_get(client, name, data={"lot": "FL-TP-0001"} if name == "api_production_trace" else None)
        assert r.status_code == 503, name
        assert r.json()["error"] == production.MYSQL_DOWN and r.json()["ready"] is False


@pytest.mark.parametrize("data", [{"product": "FG 00849"}, {"product": "' OR '1'='1"}, {"from": "2024-13-01"},
                                  {"from": "01-05-2024"}, {"to": "2024-05-01; DROP"}, {"level": "pumps"},
                                  {"from": "2025-01-01", "to": "2024-01-01"}])
def test_a_bad_filter_is_a_400_and_reads_nothing(client, user, fake, data):
    made = fake()
    client.force_login(user)
    for name in FILTERED:
        r = api_get(client, name, data=data)
        assert r.status_code == 400 and r.json()["detail"] and r.json()["ready"] is False, name
    assert made.calls == []


@pytest.mark.django_db
@pytest.mark.parametrize("lot, status", [("", 400), ("FL TP 0001", 400), ("PO-TP-0001", 400), ("x' OR 1=1", 400),
                                         ("FL-TP-9999", 404), ("LOT-NONE-001", 404)])
def test_a_bad_or_unknown_lot(client, user, fake, lot, status):
    fake()
    client.force_login(user)
    r = api_get(client, "api_production_trace", data={"lot": lot})
    assert r.status_code == status and r.json()["detail"]


def test_bad_lot_list_values_are_400(client, user, fake):
    made = fake()
    client.force_login(user)
    assert api_get(client, "api_production_lots", data={"kind": "everything"}).status_code == 400
    assert api_get(client, "api_production_lots", data={"q": "a b"}).status_code == 400
    assert made.calls == []


def test_only_fixed_sql_with_driver_parameters():
    """The values that reach MySQL are driver parameters; none of the SQL is put together from a user's value."""
    for sql in [production.TABLES_SQL, production.STOCK_DATE_SQL, production.SI_LINES_SQL, production.REAL_SQL,
                *production.READS.values()]:
        assert sql.lstrip().upper().startswith("SELECT") and "{" not in sql
    assert production.REAL_SQL.count("%s") == len(production.REAL_PARAMS)


# ---------- the numbers, worked out by hand ----------

@pytest.mark.django_db
def test_the_overview(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production").json()
    assert body["ready"] is True and body["synthetic"] is True and body["error"] is None and body["not_ready"] is None
    assert "Simulated production records (demo)" in body["simulated_note"]
    tiles = body["tiles"]
    assert tiles["orders"] == 2 and tiles["finished_orders"] == 1 and tiles["finished_units"] == 10
    assert tiles["scrap_qty"] == 2 and tiles["rework_qty"] == 2 and tiles["scrap_pct"] == round(200 / 23, 2)
    assert tiles["planned_material_inr"] == 11577.5 and tiles["actual_material_inr"] == 12750
    assert tiles["material_variance_inr"] == 1172.5 and tiles["material_variance_pct"] == round(117250 / 11577.5, 2)
    assert tiles["operation_variance_pct"] == round(100 * 160 / 700, 2)
    assert tiles["inspection_results"] == 16 and tiles["first_pass_acceptance_pct"] == 93.75
    assert tiles["ncs"] == 3 and tiles["open_ncs"] == 1 and tiles["wip_orders"] == 0 and tiles["material_lots_used"] == 3
    assert body["wip_note"] == production.WIP_NOTE and body["stock_date"] == "2026-10-31"
    finished = by(body["levels"], level="finished")
    assert finished == {"level": "finished", "label": "Finished product", "orders": 1, "planned_qty": 10,
                        "started_qty": 11, "good_qty": 10, "scrap_qty": 1, "rework_qty": 2,
                        "scrap_pct": round(100 / 11, 2), "yield_pct": round(1000 / 11, 2),
                        "first_pass_yield_pct": round(800 / 11, 2)}
    assert body["machines"] == [{"machine_id": "MC01", "operations": 1}]
    assert body["choices"]["products"] == [{"product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
                                            "orders": 1, "units": 10}]
    assert body["choices"]["date_from"] == "2024-05-10" == body["choices"]["date_to"]
    assert [c["key"] for c in body["checks"]] == ["received_plus_scrap", "operations", "lots", "material_cost", "real_si"]
    assert all(c["ok"] for c in body["checks"]), body["checks"]


@pytest.mark.django_db
def test_the_checks_find_a_broken_record(client, user, fake):
    rows = fixture_rows()
    rows["sim_production_receipts"][0]["qty_received"] = 9               # received != good output
    rows["sim_material_issues"][3].update(qty=20, cost_inr=20400)       # more than the motor lot received
    rows["fact_stock_ledger"][0]["quantity"] = 11                       # the real SI line says 11
    fake(rows)
    client.force_login(user)
    checks = {c["key"]: c for c in api_get(client, "api_production").json()["checks"]}
    assert not checks["received_plus_scrap"]["ok"] and "PO-TP-0001" in checks["received_plus_scrap"]["detail"]
    assert not checks["lots"]["ok"] and "LOT-PP-MOT-001" in checks["lots"]["detail"]
    assert not checks["material_cost"]["ok"]                            # the issues no longer add up to 12,210
    assert not checks["real_si"]["ok"] and checks["operations"]["ok"]


@pytest.mark.django_db
def test_material_variance_quantity_and_price(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_material").json()
    # finished order: planned 10 x 100 + 10 x 1000 = 11,000; actual 990 + 11,220 = 12,210; quantity part 1 x 100 +
    # 1 x 1000 = 1,100; price part 12,210 - 11,000 - 1,100 = 110. Machined: planned 11 x 1.05 x 50 = 577.5, actual
    # 540, quantity (12 - 11.55) x 50 = 22.5, price 540 - 577.5 - 22.5 = -60
    assert body["totals"] == {"orders": 2, "planned_inr": 11577.5, "actual_inr": 12750, "variance_inr": 1172.5,
                              "variance_pct": round(117250 / 11577.5, 2), "quantity_variance_inr": 1122.5,
                              "price_variance_inr": 50}
    assert by(body["orders"], order_no="PO-TP-0001") == {
        "order_no": "PO-TP-0001", "level": "finished", "item_code": "FG00849", "product_code": "FG00849",
        "order_date": "2024-05-10", "good_qty": 10, "planned_inr": 11000, "actual_inr": 12210, "variance_inr": 1210,
        "variance_pct": 11.0, "quantity_variance_inr": 1100, "price_variance_inr": 110}
    motor = by(body["components"], component_code="PP-MOT")
    assert motor["planned_qty"] == 10 and motor["issued_qty"] == 11 and motor["variance_qty"] == 1
    assert motor["variance_pct"] == 10.0 and motor["issued_by_reason"] == {"Normal": 10, "Replacement for scrap": 1}
    assert motor["planned_inr"] == 10000 and motor["actual_inr"] == 11220
    assert motor["quantity_variance_inr"] == 1000 and motor["price_variance_inr"] == 220
    raw = by(body["components"], component_code="RM-A")
    assert raw["planned_qty"] == 11.55 and raw["issued_qty"] == 12 and raw["variance_qty"] == 0.45
    assert raw["quantity_variance_inr"] == 22.5 and raw["price_variance_inr"] == -60 and raw["level"] == "machined"
    assert "issued - good output x gross BOM quantity" in body["definition"]


@pytest.mark.django_db
def test_the_real_data_check_is_real_and_apart(client, user, fake):
    fake()
    client.force_login(user)
    real = api_get(client, "api_production_material").json()["real_check"]
    assert real["real"] is True and "no production orders" in real["note"]
    may, june = real["months"]
    assert may == {"month": "May 2024", "month_start": "2024-05-01", "raw_material_issue_inr": 540,
                   "consumables_issue_inr": 100, "other_issue_inr": 0, "issue_inr": 640, "receipt_inr": 300000,
                   "receipt_qty": 10, "issue_lines": 2, "receipt_lines": 1, "issue_to_receipt_pct": 0.21}
    assert june["issue_inr"] == 2000 and june["receipt_inr"] == 5000 and june["issue_to_receipt_pct"] == 40.0
    assert real["totals"]["issue_inr"] == 2640 and real["totals"]["receipt_inr"] == 305000   # no COGS, no balance row
    # only the dates filter the real data (it has no product or level)
    june_only = api_get(client, "api_production_material", data={"from": "2024-06-01", "product": "FG00849",
                                                                 "level": "machined"}).json()["real_check"]
    assert [m["month"] for m in june_only["months"]] == ["Jun 2024"]


@pytest.mark.django_db
def test_yield_and_scrap(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_yield").json()
    mount = by(body["by_operation"], item_code="FG00849", op_no=10)
    assert mount["input_qty"] == 11 and mount["rework_qty"] == 2 and mount["scrap_pct"] == 0
    assert mount["first_pass_yield_pct"] == round(900 / 11, 2) and mount["description"] == "Mount"
    assert mount["top_reasons"] == [{"defect_code": "MNT-01", "description": "Coupling misaligned - realigned",
                                     "disposition": "Rework", "qty": 2, "ncs": 1, "orders": 1}]
    test = by(body["by_operation"], item_code="FG00849", op_no=20)
    assert test["scrap_pct"] == round(100 / 11, 2) and test["first_pass_yield_pct"] == round(1000 / 11, 2)
    assert test["planned_scrap_pct"] == 0.3 and test["top_reasons"][0]["defect_code"] == "RUN-04"
    assert [r["item_code"] for r in body["by_item"]] == ["FG00849", "MC-X"]
    assert by(body["by_item"], item_code="MC-X")["scrap_pct"] == round(100 / 12, 2)
    assert [r["defect_code"] for r in body["reasons"]] == ["MNT-01", "CST-01", "RUN-04"]   # by qty, then NCs, code
    machined = api_get(client, "api_production_yield", data={"level": "machined"}).json()
    assert [r["item_code"] for r in machined["by_operation"]] == ["MC-X"]


@pytest.mark.django_db
def test_production_time(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_time").json()
    test = by(body["by_operation"], item_code="FG00849", op_no=20)
    assert (test["planned_min"], test["actual_min"], test["downtime_min"]) == (60, 100, 10)
    assert test["variance_min"] == 40 and test["variance_pct"] == round(4000 / 60, 2) and test["efficiency_pct"] == 60.0
    assert body["slowest_operations"][0]["op_no"] == 20 and body["slowest_runs"][0]["log_id"] == "OL-000003"
    assert body["slowest_runs"][0]["ratio"] == round(100 / 60, 3)
    cnc = by(body["work_centres"], work_centre_code="CNC-MC01")
    assert cnc["machine_id"] == "MC01" and cnc["planned_hours"] == 1.2 and cnc["actual_hours"] == 1.5
    finished = by(body["lead_times"], level="finished")
    assert finished["actual_avg_hours"] == 54.0 and finished["planned_avg_hours"] == 60.0
    assert body["wip"] == {"orders": [], "note": production.WIP_NOTE}


@pytest.mark.django_db
def test_work_in_progress_is_listed_when_there_is_some(client, user, fake):
    rows = fixture_rows()
    rows["sim_production_orders"][1]["status"] = "In progress"
    fake(rows)
    client.force_login(user)
    wip = api_get(client, "api_production_time").json()["wip"]
    assert wip["note"] is None and wip["orders"] == [{"order_no": "PO-TP-0001-RT", "item_code": "MC-X",
                                                      "status": "In progress", "released_at": "2024-05-01T08:00:00",
                                                      "age_days": (D(2026, 10, 31) - D(2024, 5, 1)).days}]


@pytest.mark.django_db
def test_quality(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_quality").json()
    assert body["totals"] == {"results": 16, "first_tests": 16, "first_passed": 15, "first_pass_pct": 93.75,
                              "failed": 1, "ncs": 3, "open_ncs": 1, "recurring_codes": 0}
    flow = by(body["by_characteristic"], plan_id="IP-FG00849-020-1")
    assert flow["measured"] == 11 and flow["failed"] == 1 and flow["first_pass_pct"] == round(1000 / 11, 2)
    assert flow["min_value"] == 100 and flow["max_value"] == 130 and flow["product_codes"] == ["FG00849"]
    assert flow["op_description"] == "Run test" and flow["sampling"] == "Every unit"
    assert by(body["by_operation"], item_code="MC-X")["first_pass_pct"] == 100.0
    assert body["open_ncs"] == [{"nc_no": "NC-00002", "order_no": "PO-TP-0001", "item_code": "FG00849",
                                 "product_code": "FG00849", "op_no": 20, "lot_no": "LOT-PP-MOT-001",
                                 "defect_code": "RUN-04", "defect_description": "Seized rotor", "qty_affected": 1,
                                 "disposition": "Scrap", "detected_at": "2026-10-01T09:00:00", "days_open": 30}]
    assert {d["defect_code"] for d in body["defects"]} == {"MNT-01", "RUN-04", "CST-01"}


@pytest.mark.django_db
def test_cost_per_order_and_per_finished_unit(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_cost").json()
    order = by(body["orders"], order_no="PO-TP-0001")
    assert order["planned_total_inr"] == 11500 and order["actual_total_inr"] == 12810
    assert order["variance_inr"] == 1310 and order["variance_pct"] == round(131000 / 11500, 2)
    assert order["planned_per_unit_inr"] == 1150 and order["actual_per_unit_inr"] == 1281
    assert order["quantity_variance_inr"] == 1100 and order["price_variance_inr"] == 110
    assert order["operation_variance_inr"] == 100 and order["scrap_material_inr"] == 1110
    # per pump: the finished order's material + the operations of the whole tree (500 + 200 planned, 600 + 260 actual)
    assert body["per_unit"] == [{
        "product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW", "orders": 1, "units": 10,
        "planned_material_per_unit_inr": 1100, "actual_material_per_unit_inr": 1221,
        "planned_operation_per_unit_inr": 70, "actual_operation_per_unit_inr": 86,
        "scrap_material_per_unit_inr": 115.5, "planned_per_unit_inr": 1170, "actual_per_unit_inr": 1307,
        "variance_pct": round(137000 / 11700, 2)}]
    totals = body["totals"]
    assert totals["planned_total_inr"] == 12277.5 and totals["actual_total_inr"] == 13610 and totals["orders"] == 2
    # the level filter changes the orders, not the cost per finished unit (the whole tree)
    machined = api_get(client, "api_production_cost", data={"level": "machined"}).json()
    assert [o["order_no"] for o in machined["orders"]] == ["PO-TP-0001-RT"] and machined["per_unit"] == body["per_unit"]


@pytest.mark.django_db
def test_the_filters(client, user, fake):
    fake()
    client.force_login(user)
    other = api_get(client, "api_production", data={"product": "fg01241"}).json()
    assert other["filters"]["product"] == "FG01241" and other["tiles"]["orders"] == 0 and other["levels"] == []
    later = api_get(client, "api_production_cost", data={"from": "2024-05-11"}).json()
    assert later["orders"] == [] and later["per_unit"] == []
    inside = api_get(client, "api_production_cost", data={"from": "2024-05-10", "to": "2024-05-10"}).json()
    assert len(inside["orders"]) == 2 and inside["filters"] == {"product": "", "from": "2024-05-10",
                                                                "to": "2024-05-10", "level": ""}


def test_the_reads_are_kept_a_while(client, user, fake, db):
    made = fake()
    client.force_login(user)
    api_get(client, "api_production")
    reads = len(made.calls)
    api_get(client, "api_production_yield")
    api_get(client, "api_production_cost", data={"level": "finished"})
    assert len(made.calls) == reads                     # the same read, other sums
    production.clear_cache()
    api_get(client, "api_production")
    assert len(made.calls) == 2 * reads


# ---------- lots and traceability ----------

@pytest.mark.django_db
def test_the_lots_to_pick(client, user, fake):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_lots").json()
    assert [lot["lot_no"] for lot in body["finished_lots"]] == ["FL-TP-0001"]        # finished products only
    assert [lot["lot_no"] for lot in body["material_lots"]] == ["LOT-PP-MOT-001", "LOT-RM-A-001"]   # supplier lots
    assert by(body["material_lots"], lot_no="LOT-RM-A-001")["supplier_name"] == "Synthetic Supplier 01"
    found = api_get(client, "api_production_lots", data={"kind": "material", "q": "rm-a"}).json()
    assert [lot["lot_no"] for lot in found["material_lots"]] == ["LOT-RM-A-001"] and found["finished_lots"] == []


@pytest.fixture
def documents(tmp_path, monkeypatch):
    """A drawing linked to the item and the finished lot, a work instruction of the run test and a certificate of
    the raw-material lot - in the test database, through registry.py."""
    from portal import registry
    from portal.models import Document
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    made = {}
    for doc_no, kind, title, targets in (
            ("DRG-FG00849", "drawing", "Pump drawing", [("item", "FG00849", None), ("finished_lot", "FL-TP-0001", None)]),
            ("WI-FG00849-A-020", "work_instruction", "Run test", [("route_operation", "RT-FG00849-A", 20)]),
            ("MTC-LOT-RM-A-001", "material_certificate", "Certificate", [("material_lot", "LOT-RM-A-001", None)])):
        document = Document.objects.create(doc_no=doc_no, doc_type=kind, title=title, synthetic=True)
        version = registry.add_version(document, f"{doc_no}.pdf", [registry.placeholder_pdf(title, [doc_no])])
        registry.approve(version)
        for target_kind, key, op_no in targets:
            registry.add_link(document, target_kind, key, op_no)
        made[doc_no] = version
    return made


@pytest.mark.django_db
def test_a_finished_lot_traced_down_with_its_documents(client, user, fake, documents):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_trace", data={"lot": "fl-tp-0001"}).json()
    assert body["ready"] is True and body["direction"] == "forwards" and body["synthetic"] is True
    assert body["lot"]["lot_no"] == "FL-TP-0001" and body["lot"]["kind"] == "finished" and body["lot"]["real_anchor"]
    assert body["lot"]["receipt_doc_no"] == "SI 7" and body["lot"]["qty"] == 10
    root = body["tree"]
    assert root["order_no"] == "PO-TP-0001" and root["bom"]["bom_id"] == "MBOM-FG00849-A"
    assert [r["bom_id"] for r in root["bom"]["later_revisions"]] == ["MBOM-FG00849-B"]      # B: not yet used
    assert root["route"] == {"routing_id": "RT-FG00849-A", "revision": "A", "effective_from": "2024-04-01",
                             "status": "Approved", "description": "Route of FG00849"}
    assert [op["op_no"] for op in root["operations"]] == [10, 20]
    assert root["operations"][1]["work_instruction_doc"] == "WI-FG00849-A-020"
    motor = by(root["materials"], issue_id="MI-000004")
    assert motor["lot_no"] == "LOT-PP-MOT-001" and motor["supplier_name"] == "Synthetic Supplier 03"
    assert by(root["materials"], issue_id="MI-000002")["source_order_no"] == "PO-TP-0001-RT"   # a made lot
    assert root["inspections"] == [{
        "plan_id": "IP-FG00849-020-1", "op_no": 20, "characteristic": "Flow at rated speed", "unit": "L/min",
        "lower_limit": 114, "upper_limit": 132, "sampling": "Every unit", "measured": 11, "passed": 10, "failed": 1,
        "retests": 0, "retest_passed": 0, "min_value": 100, "max_value": 130, "measured_at": "2024-05-09T10:00:00"}]
    assert [nc["nc_no"] for nc in root["ncs"]] == ["NC-00001", "NC-00002"]
    assert root["receipt"]["finished_lot_no"] == "FL-TP-0001"
    child = root["children"][0]
    assert child["order_no"] == "PO-TP-0001-RT" and child["children"] == []
    assert child["operations"][0]["machine_id"] == "MC01" and child["materials"][0]["certificate_doc"] == "MTC-LOT-RM-A-001"
    docs = {(d["kind"], d["key"]): d for d in body["documents"]}
    assert body["documents_problem"] is None
    assert [x["document"]["doc_no"] for x in docs[("item", "FG00849")]["documents"]] == ["DRG-FG00849"]
    assert [x["document"]["doc_no"] for x in docs[("finished_lot", "FL-TP-0001")]["documents"]] == ["DRG-FG00849"]
    route = docs[("route_operation", "RT-FG00849-A")]["documents"][0]
    assert route["op_no"] == 20 and route["document"]["doc_no"] == "WI-FG00849-A-020"
    certificate = docs[("material_lot", "LOT-RM-A-001")]["documents"][0]
    assert certificate["version"]["download_url"] == f"/api/registry/versions/{documents['MTC-LOT-RM-A-001'].pk}/download"
    assert certificate["document"]["synthetic"] is True
    # a made lot is traced down too, and also shows where it was used
    made = api_get(client, "api_production_trace", data={"lot": "FL-TP-0001-RT"}).json()
    assert made["lot"]["kind"] == "made" and made["tree"]["order_no"] == "PO-TP-0001-RT"
    assert [u["order_no"] for u in made["where_used"]] == ["PO-TP-0001", "PO-TP-0001"]


@pytest.mark.django_db
def test_a_material_lot_traced_backwards(client, user, fake, documents):
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_trace", data={"lot": "LOT-RM-A-001"}).json()
    assert body["direction"] == "backwards" and body["tree"] is None
    assert body["lot"]["supplier_name"] == "Synthetic Supplier 01" and body["lot"]["certificate_doc"] == "MTC-LOT-RM-A-001"
    (use,) = body["where_used"]
    assert use["order_no"] == "PO-TP-0001-RT" and use["qty"] == 12 and use["product_code"] == "FG00849"
    assert [c["order_no"] for c in use["chain"]] == ["PO-TP-0001-RT", "PO-TP-0001"]
    assert use["finished_lot_no"] == "FL-TP-0001" and use["finished_qty"] == 10
    assert [nc["nc_no"] for nc in body["lot_ncs"]] == ["NC-00003"]
    kinds = {(d["kind"], d["key"]) for d in body["documents"]}
    assert ("material_lot", "LOT-RM-A-001") in kinds and ("finished_lot", "FL-TP-0001") in kinds


@pytest.mark.django_db
def test_the_documents_are_left_out_when_the_registry_cannot_be_read(client, user, fake, monkeypatch):
    from django.db import DatabaseError

    def broken(targets):
        raise DatabaseError("no app database")
    monkeypatch.setattr(production, "documents_for", broken)
    fake()
    client.force_login(user)
    body = api_get(client, "api_production_trace", data={"lot": "FL-TP-0001"}).json()
    assert body["tree"]["order_no"] == "PO-TP-0001" and body["documents"] == []
    assert "can't be read" in body["documents_problem"]


# ---------- the generated pilot data (ml/production_demo.py on the fake BOM of test_production_demo.py) ----------

@pytest.fixture(scope="module")
def generated():
    from portal.tests import test_production_demo as stage2
    tables, _summary = stage2._build()
    rows = {name: tables[name] for name in production.PRODUCTION_TABLES}
    bom = stage2._bom()
    rows.update({name: bom[name] for name in production.BOM_TABLES})
    products = {p["product_code"]: p for p in stage2._products()}
    rows["dim_products"] = [{"product_id": p["product_id"], "product_code": code, "item_group": p["item_group"]}
                            for code, p in products.items()]
    rows["dim_stock_movement_types"] = [{"movement_type_id": 1, "movement_type": "Production"}]
    rows["fact_stock_ledger"] = [
        {"stock_ledger_id": n, "report_date": D(2026, 10, 31), "product_id": products[line["product_code"]]["product_id"],
         "movement_type_id": 1, "posting_date": line["posting_date"], "document_no": line["document_no"],
         "doc_row": line["doc_row"], "quantity": line["quantity"], "transaction_value": line["quantity"] * 1000}
        for n, line in enumerate(stage2.SI_LINES, start=1)]
    return rows


def _generated_tables(rows):
    """The columns of the generated rows (the BOM demo has more than the fixture's)."""
    out = {}
    for name, value in rows.items():
        columns = COLUMNS.get(name) if name not in production.BOM_TABLES else None
        if columns is None:
            columns = list(dict.fromkeys(c for row in value for c in row))
        out[name] = (columns, value)
    return out


@pytest.mark.django_db
def test_on_the_generated_pilot_data_every_check_holds_and_the_sums_agree(client, user, monkeypatch, generated):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse(_generated_tables(generated)))
    client.force_login(user)
    body = api_get(client, "api_production").json()
    assert body["ready"] is True and all(c["ok"] for c in body["checks"]), body["checks"]
    orders = generated["sim_production_orders"]
    for level in body["levels"]:
        mine = [o for o in orders if o["order_level"] == level["label"]]
        assert level["orders"] == len(mine) and level["scrap_qty"] == sum(o["scrap_qty"] for o in mine)
        assert level["first_pass_yield_pct"] == round(100 * sum(o["good_qty"] - o["rework_qty"] for o in mine)
                                                      / sum(o["started_qty"] for o in mine), 2)
    variance = api_get(client, "api_production_material").json()["totals"]
    assert variance["planned_inr"] == pytest.approx(sum(float(o["planned_material_cost_inr"]) for o in orders), abs=0.05)
    assert variance["quantity_variance_inr"] + variance["price_variance_inr"] == pytest.approx(variance["variance_inr"], abs=0.05)
    trace = api_get(client, "api_production_trace", data={"lot": "FL-TP-0001"}).json()
    levels = [trace["tree"]["level"], trace["tree"]["children"][0]["level"],
              {c["level"] for c in trace["tree"]["children"][0]["children"]}]
    assert levels == ["finished", "subassembly", {"machined"}]
    assert len(trace["tree"]["children"][0]["children"]) == 4


def test_the_page_reads_the_tables_the_generator_writes():
    assert set(production.PRODUCTION_TABLES) == {t.name for t in demo.TABLES}
    assert set(production.BOM_TABLES) <= set(demo.READS)
    assert set(production.LEVELS.values()) == set(demo.LEVELS)


# ---------- the chat: the production sim_ tables ----------

def _allowed():
    from portal.tests.test_ml_questions import ALLOWED
    return ALLOWED | set(production.PRODUCTION_TABLES) | set(production.BOM_TABLES)


@pytest.mark.parametrize("question, table", [
    ("What was the scrap rate of the pump production orders in 2026?", "sim_production_orders"),
    ("Which operations have the lowest first pass yield?", "sim_operation_logs"),
    ("show the top scrap reasons for CNC turning", "sim_nonconformances"),
    ("how many units were reworked at the leak test?", "sim_operation_logs"),
    ("list the open non-conformances", "sim_nonconformances"),
    ("Which inspection characteristics fail most often?", "sim_inspection_results"),
    ("trace finished lot FL-TP-0001 back to its material lots", "sim_material_issues"),
    ("Where was material lot LOT-RM0008-003 used?", "sim_material_lots"),
    ("What is the routing of the pump head?", "sim_routing_operations"),
    ("Which work centre has the longest operation times?", "sim_work_centres"),
    ("planned vs actual operation time per operation", "sim_operation_logs"),
    ("material variance of production order PO-TP-0012", "sim_material_issues"),
    ("cost variance per production order", "sim_production_orders"),
])
def test_a_production_question_picks_the_production_tables(question, table):
    from portal.rag import agent
    chosen = agent.tables_for_question(question, [], _allowed())
    assert chosen is not None and table in chosen
    assert "sim_production_orders" in chosen                      # the hub of every production question
    assert "ml_sales_forecast" not in chosen and not set(agent.MAINTENANCE_TABLES) & chosen - {"sim_machines"}


@pytest.mark.parametrize("question", [
    "What were net sales in Aug 2026?", "What will our sales be next month?", "sales forecast for the next 3 months",
    "What is the product demand forecast for the next 6 months?", "Which products did we produce most in Oct 2026?",
    "What is our stock value now?", "top customers last month", "How many sales orders are open?",
    "Which machines showed tool wear in October?", "Which raw materials should we reorder now?",
    "a lot of customers stopped buying - who?", "What is the production value of SI receipts in Oct 2026?",
    "How much scrap did we sell in Oct 2026?", "raw material issues in Oct 2026", "What is the lead time of RM0008?",
])
def test_other_questions_do_not_get_the_production_tables(question):
    from portal.rag import agent
    chosen = agent.tables_for_question(question, [], _allowed()) or set()
    assert not chosen & set(agent.PRODUCTION_TABLES), question


def test_sales_and_forecast_questions_pick_the_same_tables_as_before():
    """The production words add tables only to production questions: the other questions' choice is unchanged."""
    from portal.rag import agent
    from portal.tests.test_ml_questions import ALLOWED
    for question in ("What will our sales be next month?", "net sales by month in 2026",
                     "What is the product demand forecast for the next 6 months?", "Which items will run out of stock soon?",
                     "Which machines showed tool wear in October?", "which products did we produce most in Oct 2026?"):
        assert agent.tables_for_question(question, [], _allowed()) == agent.tables_for_question(question, [], ALLOWED)


def test_the_chat_knows_the_tables_the_page_reads():
    from portal.rag import agent
    assert set(agent.PRODUCTION_TABLES) == set(production.PRODUCTION_TABLES) and agent.PRODUCTION_HUB in agent.MAIN_TABLES


def test_the_answer_of_a_production_query_says_simulated():
    from portal.rag import agent
    result = agent.AskResult(text="q")
    result.sql = "SELECT order_no, scrap_qty FROM sim_production_orders"
    result.columns, result.rows = ["order_no", "scrap_qty"], [["PO-TP-0001", 1]]
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert agent.PRODUCTION_SIMULATED_NOTE in values and agent.SIMULATED_NOTE not in values
    result.sql = "SELECT machine_id FROM ml_maintenance_scores"
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert agent.SIMULATED_NOTE in values and agent.PRODUCTION_SIMULATED_NOTE not in values


def test_the_docs_describe_every_production_table():
    from pathlib import Path

    from portal.lc.docs import load_docs
    chunks = load_docs(Path(__file__).resolve().parents[2] / "docs")
    headings = {c["heading"].split(" - ", 1)[0] for c in chunks if c["kind"] == "table"}
    assert set(production.PRODUCTION_TABLES) <= headings
    for table in demo.table_definitions():
        text = next(c["text"] for c in chunks if c["kind"] == "table" and c["heading"].startswith(table["name"] + " - "))
        for column, _type, _comment in table["columns"]:
            assert f"`{column}`" in text, (table["name"], column)
    rule = next(c["text"] for c in chunks if c["kind"] == "rule" and c["heading"].startswith("Production records"))
    for words in ("SIMULATED", "sim_production_orders", "Material variance", "real", "MR", "SI"):
        assert words in rule


def test_the_everyday_column_words_of_the_production_records_do_not_read_older_answers():
    from portal.lc import memory
    assert not memory.may_name_column("explain the previous result")       # sim_inspection_results.result
    assert not memory.may_name_column("why is the unit different?")         # sim_inspection_plans.unit
    assert memory.may_name_column("what does scrap_material_cost_inr mean?")
    assert memory.data_dictionary()["sim_inspection_results"]["result"].startswith("'Pass'")
