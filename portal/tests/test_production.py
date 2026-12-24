"""Production digital thread, stage 4 (14-Dec): production.overview (18-Dec: the Production page and its
/api/production views were removed; 19-Dec: the Analytics & ML Insights page that called the overview too) and the
chat's registration of the production sim_ tables (portal/rag/agent.py).

- 18-Dec (speed): one product reads only its own order trees (WHERE ... IN its trees); all products are MySQL
  sums (no row reads of the big tables); one product and all products agree on one product; per-product
  overviews add up to the all-products one on the generated data; the order / serial / product lookups
- the overview on a FAKE warehouse (an in-memory SQLite copy of the tables; the SQL is the module's own, %s -> ?):
  the reply shape, the numbers against values worked out by hand from a small fixture (one finished-product order
  fed by one machined-component order), the filters
- the reconciliation checks on the GENERATED data of ml/production_demo.py (the fake BOM of test_production_demo.py)
- missing sim_ tables: ready false with the command (never an error); MySQL down: Unavailable; a bad filter:
  BadRequest and nothing read
- the chat: production questions pick the production tables; plain sales / forecast / stock / machine questions do
  not; the answer step of a production query says the records are simulated

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_production.py -q -p no:cacheprovider
"""
import datetime
import decimal
import re
import sqlite3
import threading

import pytest

from ml import production_demo as demo
from portal import production
from portal.rag import warehouse

D = datetime.date
DT = datetime.datetime
TODAY = "2026-12-14"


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
    finished = order_no == "PO-TP-0001"           # 15-Dec: every run test result names its pump and instrument
    return {"result_id": f"IR-{n:06d}", "order_no": order_no, "plan_id": plan_id, "op_no": op_no, "sample_no": n,
            "attempt": 1, "measured_value": value, "result": result, "measured_at": DT(2024, 5, 9, 10),
            "nc_no": "NC-00002" if result == "Fail" else None, "source": "test", "synthetic": "Y",
            "instrument_id": "FLOW-01" if finished else "GAU-01",
            "serial_no": f"SN-TP-0001-{n:03d}" if finished else None}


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
    """install(rows=None, drop=(), extra=None) - the fixture's tables (or rows), without the tables named in drop,
    with the extra tables {name: (columns, rows)}."""
    def install(rows=None, drop=(), extra=None):
        tables = {name: value for name, value in _tables(rows or fixture_rows()).items() if name not in drop}
        tables.update(extra or {})
        made = FakeWarehouse(tables)
        monkeypatch.setattr(warehouse, "run_select_params", made)
        return made
    return install


def by(rows, **match):
    return next(r for r in rows if all(r.get(k) == v for k, v in match.items()))


def _overview(**data):
    """production.overview with the filters as the removed view took them (product, from, to, level)."""
    return production.overview(data.get("product", ""), data.get("from", ""), data.get("to", ""), data.get("level", ""))


# ---------- missing tables, MySQL down, bad input ----------

def test_without_the_sim_tables_the_overview_says_how_to_make_them(fake):
    fake(drop=production.PRODUCTION_TABLES)
    body = _overview()
    assert body["ready"] is False and body["synthetic"] is True
    assert body["not_ready"]["command"] == "python ml/production_demo.py"
    assert set(production.PRODUCTION_TABLES) <= set(body["not_ready"]["missing_tables"])
    assert "python ml/production_demo.py" in body["not_ready"]["text"]


def test_mysql_down_is_unavailable_never_a_crash(monkeypatch):
    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    with pytest.raises(production.Unavailable):
        _overview()


@pytest.mark.parametrize("data", [{"product": "FG 00849"}, {"product": "' OR '1'='1"}, {"from": "2024-13-01"},
                                  {"from": "01-05-2024"}, {"to": "2024-05-01; DROP"}, {"level": "pumps"},
                                  {"from": "2025-01-01", "to": "2024-01-01"}])
def test_a_bad_filter_is_a_bad_request_and_reads_nothing(fake, data):
    made = fake()
    with pytest.raises(production.BadRequest) as exc:
        _overview(**data)
    assert str(exc.value)
    assert made.calls == []


def test_only_fixed_sql_with_driver_parameters():
    """The values that reach MySQL are driver parameters; none of the SQL is put together from a user's value."""
    for sql in [production.TABLES_SQL, production.STOCK_DATE_SQL, production.SI_LINES_SQL, *production.READS.values()]:
        assert sql.lstrip().upper().startswith("SELECT") and "{" not in sql


# ---------- the numbers, worked out by hand ----------

def test_the_overview(fake):
    fake()
    body = _overview()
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


def test_the_checks_find_a_broken_record(fake):
    rows = fixture_rows()
    rows["sim_production_receipts"][0]["qty_received"] = 9               # received != good output
    rows["sim_material_issues"][3].update(qty=20, cost_inr=20400)       # more than the motor lot received
    rows["fact_stock_ledger"][0]["quantity"] = 11                       # the real SI line says 11
    fake(rows)
    checks = {c["key"]: c for c in _overview()["checks"]}
    assert not checks["received_plus_scrap"]["ok"] and "PO-TP-0001" in checks["received_plus_scrap"]["detail"]
    assert not checks["lots"]["ok"] and "LOT-PP-MOT-001" in checks["lots"]["detail"]
    assert not checks["material_cost"]["ok"]                            # the issues no longer add up to 12,210
    assert not checks["real_si"]["ok"] and checks["operations"]["ok"]


def test_the_filters(fake):
    fake()
    other = _overview(product="fg01241")
    assert other["filters"]["product"] == "FG01241" and other["tiles"]["orders"] == 0 and other["levels"] == []
    later = _overview(**{"from": "2024-05-11"})
    assert later["tiles"]["orders"] == 0
    inside = _overview(**{"from": "2024-05-10", "to": "2024-05-10"})
    assert inside["tiles"]["orders"] == 2 and inside["filters"] == {"product": "", "from": "2024-05-10",
                                                                    "to": "2024-05-10", "level": ""}


def test_the_reads_are_kept_a_while(fake):
    made = fake()
    _overview()
    reads = len(made.calls)
    _overview()
    assert len(made.calls) == reads                     # the same reply, kept
    _overview(level="finished")
    other = made.calls[reads:]
    assert other and not any(sql in production.READS.values() for sql, _ in other)   # only MySQL sums again
    production.clear_cache()
    _overview()
    assert len(made.calls) == reads + len(other) + reads


# ---------- 18-Dec (speed): one product's records, all products as MySQL sums ----------

BIG = ("sim_production_orders", "sim_material_issues", "sim_operation_logs", "sim_inspection_results",
       "sim_nonconformances", "sim_production_receipts", "sim_material_lots", "sim_serials", "sim_as_built_lines")
SUMS = ("COUNT(", "SUM(", "MIN(", "MAX(")


def _big(calls):
    """The calls that read one of the big sim_ tables."""
    return [(sql, params) for sql, params in calls if any(re.search(rf"\b{t}\b", sql) for t in BIG)]


def test_a_product_reads_only_its_own_order_trees(fake):
    made = fake()
    _overview(product="FG00849")
    big = _big(made.calls)
    assert big and all(" WHERE " in sql for sql, _ in big)                 # never a whole table
    for sql in production.READS.values():                                  # each tree read once, for FG00849
        assert [p for s, p in made.calls if s == sql] == [("FG00849", "Finished product")]
    assert not any(sql in production.CHECK_SQL.values() for sql, _ in made.calls)     # no all-records checks
    reads = len(made.calls)
    _overview(product="FG00849", level="machined")
    assert not any(sql in production.READS.values() for sql, _ in made.calls[reads:])  # its records are kept


def test_all_products_are_summed_by_mysql(fake):
    made = fake()
    body = production.overview(checks=False)
    assert body["ready"] is True and body["checks"] == [] and body["tiles"]["orders"] == 2
    big = _big(made.calls)
    assert big and all(any(word in sql for word in SUMS) for sql, _ in big), [s for s, _ in big]
    assert not any(sql in production.READS.values() for sql, _ in made.calls)          # no product's rows


def test_one_product_and_all_products_give_the_same_reply_on_one_product(fake):
    fake()
    whole, one = _overview(), _overview(product="FG00849")
    assert one["tiles"] == whole["tiles"] and one["levels"] == whole["levels"]
    assert one["machines"] == whole["machines"] and one["stock_date"] == whole["stock_date"]
    assert [(c["key"], c["ok"], c["checked"]) for c in one["checks"]] == \
        [(c["key"], c["ok"], c["checked"]) for c in whole["checks"]]
    for f in ({"level": "finished"}, {"from": "2024-05-11"}, {"from": "2024-05-10", "to": "2024-05-10"}):
        assert _overview(product="FG00849", **f)["tiles"] == _overview(**f)["tiles"], f


def test_a_broken_record_shows_in_the_product_checks_too(fake):
    rows = fixture_rows()
    rows["sim_production_receipts"][0]["qty_received"] = 9
    rows["sim_material_issues"][3].update(qty=20, cost_inr=20400)
    fake(rows)
    checks = {c["key"]: c for c in _overview(product="FG00849")["checks"]}
    assert not checks["received_plus_scrap"]["ok"] and "PO-TP-0001" in checks["received_plus_scrap"]["detail"]
    assert not checks["lots"]["ok"] and "LOT-PP-MOT-001" in checks["lots"]["detail"]
    assert not checks["material_cost"]["ok"] and checks["operations"]["ok"] and checks["real_si"]["ok"]


def test_one_order_one_serial_and_the_product_list(fake):
    rows = fixture_rows()
    rows["sim_serials"] = [{"serial_no": "SN-TP-0001-001", "order_no": "PO-TP-0001", "item_code": "FG00849",
                            "unit_no": 1, "status": "Released", "release_note": "ok"}]
    made = fake(rows)
    assert production._order_product("PO-TP-0001-RT") == "FG00849"       # the product of the order's tree
    assert production._order_product("PO-TP-0001") == "FG00849" and production._order_product("PO-TP-9") is None
    serial = production._serial("SN-TP-0001-001")
    assert serial["order_no"] == "PO-TP-0001" and serial["release_note"] == "ok"
    assert production._serial("SN-TP-0001-999") is None
    assert production._products() == [{"product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
                                       "orders": 1, "units": 10}]
    reads = len(made.calls)
    production._order_product("PO-TP-0001-RT"), production._serial("SN-TP-0001-001"), production._products()
    assert len(made.calls) == reads                                        # kept a while
    assert [s["serial_no"] for s in production._data_for("FG00849")["serials"]] == ["SN-TP-0001-001"]


def test_reads_run_side_by_side_only_on_the_real_warehouse(fake):
    def where():                                    # no read at all: only where each make() runs
        return threading.current_thread().name
    assert all(n.startswith("reads") for n in production.together(where, where))   # the real warehouse: a pool
    assert production.together(where) == [threading.current_thread().name]         # one read: no pool
    fake()
    assert production.together(where, where) == [threading.current_thread().name] * 2   # faked: one after the other
    assert production.heavy(lambda: 42) == 42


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


def test_on_the_generated_pilot_data_every_check_holds_and_the_sums_agree(monkeypatch, generated):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse(_generated_tables(generated)))
    body = _overview()
    assert body["ready"] is True and all(c["ok"] for c in body["checks"]), body["checks"]
    orders = generated["sim_production_orders"]
    for level in body["levels"]:
        mine = [o for o in orders if o["order_level"] == level["label"]]
        assert level["orders"] == len(mine) and level["scrap_qty"] == sum(o["scrap_qty"] for o in mine)
        assert level["first_pass_yield_pct"] == round(100 * sum(o["good_qty"] - o["rework_qty"] for o in mine)
                                                      / sum(o["started_qty"] for o in mine), 2)


def test_on_the_generated_data_the_products_add_up_to_all_products(monkeypatch, generated):
    monkeypatch.setattr(warehouse, "run_select_params", FakeWarehouse(_generated_tables(generated)))
    whole = production.overview(checks=False)
    codes = [p["product_code"] for p in whole["choices"]["products"]]
    assert len(codes) >= 2
    per = [production.overview(product=c) for c in codes]
    for p in per:
        assert p["ready"] is True and all(c["ok"] for c in p["checks"]), (p["filters"], p["checks"])
    for key in ("orders", "finished_orders", "finished_units", "scrap_qty", "rework_qty", "inspection_results",
                "ncs", "open_ncs", "wip_orders"):
        assert sum(p["tiles"][key] for p in per) == whole["tiles"][key], key
    for key in ("planned_material_inr", "actual_material_inr", "planned_operation_inr", "actual_operation_inr",
                "scrap_material_inr"):
        assert sum(p["tiles"][key] for p in per) == pytest.approx(whole["tiles"][key], abs=0.05), key
    assert sum(p["tiles"]["material_lots_used"] for p in per) >= whole["tiles"]["material_lots_used"]   # lots shared
    machines = {}
    for p in per:
        for m in p["machines"]:
            machines[m["machine_id"]] = machines.get(m["machine_id"], 0) + m["operations"]
    assert machines == {m["machine_id"]: m["operations"] for m in whole["machines"]}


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


def test_the_answer_of_a_production_query_gets_no_simulated_caveat():
    """24-Dec (18-Dec owner rule): the answer step is no longer told to say the production records are simulated;
    it is told not to (RECORD_WORDS_NOTE). The machine health note goes only with the machine tables."""
    from portal.rag import agent
    result = agent.AskResult(text="q")
    result.sql = "SELECT order_no, scrap_qty FROM sim_production_orders"
    result.columns, result.rows = ["order_no", "scrap_qty"], [["PO-TP-0001", 1]]
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert agent.RECORD_WORDS_NOTE in values and agent.MACHINE_HEALTH_NOTE not in values
    assert "say so" not in values and "SIMULATED" not in values and "not real production data" not in values
    result.sql = "SELECT machine_id FROM ml_maintenance_scores"
    values = " ".join(map(str, agent.explain_values(result, 10).values()))
    assert agent.MACHINE_HEALTH_NOTE in values and agent.RECORD_WORDS_NOTE in values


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
