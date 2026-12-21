"""Customer order to sale (16-Dec): order_to_sale.overview (18-Dec: the Order to sale page and its /api/order-to-sale
views were removed; 19-Dec: the Analytics & ML Insights page that called the overview too).

- the data is the generator's own output (ml/order_to_sale_demo.py build() on the small fake inputs of
  test_order_to_sale_demo.py, with one more order line) plus the real-looking rows it points at (sales order lines,
  invoice lines, customers, products) and the production, BOM and supply records behind the serials, in a throwaway
  SQLite copy (the module's own SQL, %s -> ?); the real MySQL is never used
- missing tables -> ready false with the command; MySQL down -> Unavailable
- the overview: 14 handoffs with a live gate check each (every gate holds on the generated data; a broken row shows
  in its check), KPIs against sums made here, the calibration factor spread, the real-data checks
- 18-Dec (speed): the KPIs are MySQL sums (the big tables are never read row by row); overview(checks=False)
  gives the same KPIs without the gate reads (chain live and the link counts null)

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_order_to_sale.py -q -p no:cacheprovider
"""
import copy
import datetime
import decimal
import re
import sqlite3

import pytest

from ml import order_to_sale_demo as demo
from portal import order_to_sale as ots
from portal.rag import warehouse
from portal.tests.test_order_to_sale_demo import _inputs, _so

D = datetime.date
DT = datetime.datetime
PRODUCT_ID = {"FG00849": 1, "FG01241": 2, "FG09999": 3}
GENERATED = {t["name"]: [c[0] for c in t["columns"]] for t in demo.table_definitions()}
EMPTY_COLUMNS = {"sim_deviations": ["deviation_no", "order_no", "kind", "status"]}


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
    tables loaded; an SQL error is a QueryError (as MySQL's would be)."""

    def __init__(self, tables):
        self.conn = sqlite3.connect(":memory:")
        self.calls = []
        for name, rows in tables.items():
            columns = GENERATED.get(name) or EMPTY_COLUMNS.get(name) or sorted(set().union(*(r.keys() for r in rows)))
            self.conn.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
            self.conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})",
                                  [[_sql_value(r.get(c)) for c in columns] for r in rows])
        self.names = list(tables)

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append((sql, tuple(params)))
        if "information_schema" in sql:
            return {"columns": ["name"], "rows": [[n] for n in self.names], "truncated": False}
        try:
            cursor = self.conn.execute(sql.replace("%s", "?"), tuple(params))
        except sqlite3.Error as exc:
            raise warehouse.QueryError(str(exc)) from None
        return {"columns": [d[0] for d in cursor.description], "rows": [list(r) for r in cursor.fetchall()[:max_rows]],
                "truncated": False}


# ---------- the tables: generated rows + what they point at ----------

def _test_inputs():
    inputs = _inputs()
    # a second pump line on SO 1 (same order date) - an SO number with two lines
    inputs["so_lines"].append(_so(18, 1, D(2024, 4, 2), D(2024, 4, 12), 101, "FG01241", 1, "Open"))
    return inputs


def _real_and_production(inputs):
    so_lines = [{**s, "product_id": PRODUCT_ID[s["product_code"]], "unit_price": 30000.0, "discount_pct": 0.0,
                 "total_amount": 30000.0 * s["quantity"], "customer_ref_no": f"PO/{s['sales_order_line_id']}"}
                for s in inputs["so_lines"]]
    invoice_lines = [{**x, "product_id": PRODUCT_ID[x["product_code"]]} for x in inputs["invoice_lines"]]
    for rows in (so_lines, invoice_lines):
        for r in rows:
            r.pop("product_code")
    trace = inputs["trace"]
    serials = []
    for s in inputs["serials"]:
        ok = s["status"] == "Released"
        serials.append({**s, "finished_lot_no": s["order_no"].replace("PO-", "FL-"), "unit_no": int(s["serial_no"][-3:]),
                        "assembled_at": DT(2024, 4, 4, 14) if "0001" in s["order_no"] else DT(2024, 5, 9, 14),
                        "nc_no": None, "run_test_result": "Pass" if ok else "Fail", "insulation_result": "Pass",
                        "final_inspection_result": "Pass", "leak_test_result": "Pass",
                        "release_note": "released" if ok else "not released"})
    orders = [{**o, "routing_id": f"RT-{o['item_code']}", "scrap_qty": 0.0, "status": "Closed",
               "actual_start": o["released_at"] + datetime.timedelta(hours=2),
               "actual_finish": o["released_at"] + datetime.timedelta(days=1),
               "source_document_no": "SI 7" if o["order_level"] == "Finished product" else None,
               "source_doc_row": 1 if o["order_level"] == "Finished product" else None} for o in inputs["orders"]]
    second = [{**a, "serial_no": "SN-TP-0001-002", "component_serial": a["component_serial"] and a["component_serial"][:-3]
               + "002"} for a in trace["as_built"] if a["serial_no"] == "SN-TP-0001-001"]
    as_built = [{**a, "bom_line_no": a["line"], "uom": "EA", "deviation_no": None, "consumed_at": DT(2024, 4, 4, 13)}
                for a in trace["as_built"] + second]
    lots = [{**lot, "lot_kind": "Production receipt" if lot["source_order_no"] else "Supplier receipt",
             "supplier_id": None if lot["source_order_no"] else ("SUP03" if "MOT" in lot["lot_no"] else "SUP01"),
             "received_at": DT(2024, 3, 30, 10), "received_qty": 40.0, "supplier_batch": "B1",
             "certificate_doc": f"MTC-{lot['lot_no']}"} for lot in trace["lots"]]
    lots += [{"lot_no": "FL-TP-0002-SA", "item_code": "SA-TPH-368S", "lot_kind": "Production receipt",
              "supplier_id": None, "source_order_no": "PO-TP-0002-SA", "received_at": DT(2024, 5, 8, 10),
              "received_qty": 3.0},
             {"lot_no": "LOT-PP-MOT-0075-001", "item_code": "PP-MOT-0075", "lot_kind": "Supplier receipt",
              "supplier_id": "SUP03", "source_order_no": None, "received_at": DT(2024, 4, 20, 10), "received_qty": 30.0}]
    issues = [{**i, "issue_id": f"MI-{n:04d}", "qty": 4.0} for n, i in enumerate(trace["issues"], 1)]
    logs = [{**g, "input_qty": g["good_qty"] + g["scrap_qty"]} for g in inputs["op_logs"]]
    supply = {
        "sim_purchase_order_lines": [{**p, "item_code": "PP-MOT-0750", "ordered_qty": 40.0} for p in trace["po_lines"]],
        "sim_goods_receipts": [{**g, "item_code": "PP-MOT-0750"} for g in trace["grns"]],
        "sim_incoming_inspections": [{**i, "lot_no": "LOT-PP-MOT-0750-001", "rejected_qty": 0.0}
                                     for i in trace["iqcs"]],
        "sim_outside_process_orders": [{**o, "status": "Returned", "osp_path": "Our material"} for o in trace["osp"]],
        "sim_supplier_invoices": trace["supplier_invoices"],
        "sim_subcontractors": [{"vendor_id": "SUB01", "vendor_name": "Synthetic Heat Treater 01"}],
    }
    return {
        "fact_sales_order_lines": so_lines, "fact_invoice_lines": invoice_lines,
        "dim_products": [{"product_id": v, "product_code": k, "product_description": f"Pump {k}"}
                         for k, v in PRODUCT_ID.items()],
        "dim_customers": [{"customer_id": c, "customer_code": f"C0{c}", "customer_name": f"Synthetic Customer {c}"}
                          for c in (101, 102, 103, 104)],
        "sim_serials": serials, "sim_production_orders": orders, "sim_as_built_lines": as_built,
        "sim_material_lots": lots, "sim_material_issues": issues, "sim_operation_logs": logs,
        "sim_nonconformances": [{"nc_no": "NC-0001", "order_no": "PO-TP-0002", "op_no": 20, "lot_no": None,
                                 "defect_code": "D1", "disposition": "Rework", "status": "Closed"}],
        "sim_deviations": [], "sim_bom_headers": inputs["boms"],
        "sim_items": [{"item_code": "FG00849", "description": "Trochoid pump PR-123-2C"},
                      {"item_code": "MC-TPCS-RM0011", "description": "Casing, machined"},
                      {"item_code": "PP-MOT", "description": "Motor"}],
        "sim_suppliers": [{"supplier_id": "SUP03", "supplier_name": "Synthetic Motor Supplier 03"},
                          {"supplier_id": "SUP01", "supplier_name": "Synthetic Casting Supplier 01"}],
        **supply,
    }


@pytest.fixture(scope="module")
def inputs():
    return _test_inputs()


@pytest.fixture(scope="module")
def tables(inputs):
    built = demo.build(copy.deepcopy(inputs))
    return {**built, **_real_and_production(inputs)}


@pytest.fixture
def mysql_copy(monkeypatch, tables):
    ots.clear_cache()
    monkeypatch.setattr(ots, "CACHE_SECONDS", 0)

    def install(change=None, drop=()):
        data = copy.deepcopy(tables)
        for name in drop:
            data.pop(name)
        if change:
            change(data)
        fake = FakeWarehouse(data)
        monkeypatch.setattr(warehouse, "run_select_params", fake)
        return fake
    yield install
    ots.clear_cache()


def _sum(rows, column):
    return sum(float(r[column] or 0) for r in rows)


# ---------- missing tables, MySQL down ----------

def test_the_generator_constants_are_the_same():
    assert ots.TABLES == tuple(t.name for t in demo.TABLES)
    assert ots.COST_SHARE == demo.COST_SHARE_OF_PRICE and ots.FACTOR_FLAG == demo.FACTOR_FLAG


def test_without_the_tables_the_overview_says_how_to_make_them(mysql_copy):
    mysql_copy(drop=("sim_order_margins", "sim_shipments"))
    body = ots.overview()
    assert body["ready"] is False and body["synthetic"] is True
    assert body["not_ready"]["command"] == "python ml/order_to_sale_demo.py"
    assert {"sim_order_margins", "sim_shipments"} <= set(body["not_ready"]["missing_tables"])
    assert body["chain"] == []


def test_mysql_down_is_unavailable(monkeypatch):
    ots.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    with pytest.raises(ots.Unavailable):
        ots.overview()


# ---------- the overview ----------

def test_the_overview_chain_roles_and_gates(mysql_copy, tables):
    mysql_copy()
    body = ots.overview()
    assert body["ready"] is True and body["synthetic"] is True and body["stock_date"] == "2026-10-31"
    assert [c["step_no"] for c in body["chain"]] == list(range(1, 15))
    assert len(body["roles"]) == 12 and all(c["from_role_code"] and c["to_role_code"] for c in body["chain"])
    sales = next(r for r in body["roles"] if r["role_code"] == "SALES")
    assert 1 in sales["hands_over_at"] and 9 in sales["takes_over_at"]
    first = body["chain"][0]
    assert first["input_records"][0] == "fact_sales_order_lines" and first["data_basis"] == "Real + simulated"
    assert [g["step_no"] for g in body["real_data_gaps"]] == list(range(1, 15)) and body["real_data_gaps"][0]["real_data_gap"]
    live = {c["step_no"]: c["live"] for c in body["chain"]}
    # every gate holds on the generated data, except the capacity plan: TEST-RUN has 0.02 hours a day (over capacity)
    for step, check in live.items():
        assert check["ok"] is (step != 3), (step, check)
    over = sum(1 for c in tables["sim_capacity_plan"] if c["over_capacity"] == "Y")
    assert over > 0 and live[3]["counts"]["over_capacity"] == over
    assert live[1]["counts"] == {"so_lines": 7, "passed": 6, "blocked": 1, "inconsistent": 0}   # SO 5 before rev. A
    assert live[10]["counts"]["allocated_twice"] == 0 and live[10]["counts"]["allocated_not_released"] == 0
    assert live[13]["counts"]["quality_claims"] == len(tables["sim_field_feedback"]) > 0
    assert live[5]["counts"]["lot_qty_differs"] == 0 and live[8]["counts"]["held"] == 1
    assert len(body["assumptions"]) == len(demo.ASSUMPTIONS) and {n["kind"] for n in body["notes"]} >= {"real", "calibrated"}


def test_the_overview_kpis_are_the_sums_of_the_tables(mysql_copy, tables):
    mysql_copy()
    body = ots.overview()
    k = body["kpis"]
    margins, ships = tables["sim_order_margins"], tables["sim_shipments"]
    assert k["orders"]["so_lines"] == 7 and k["orders"]["pumps"] == 2 and k["orders"]["gate_blocked"] == 1
    assert k["invoicing"]["invoice_lines"] == len(margins) and k["invoicing"]["invoices"] == len(ships)
    assert k["invoicing"]["units"] == _sum(margins, "qty")
    assert k["invoicing"]["serial_units"] == sum(1 for a in tables["sim_serial_allocations"] if a["serial_no"])
    covered, cal, sim = _sum(margins, "covered_revenue_inr"), _sum(margins, "calibrated_cost_inr"), \
        _sum(margins, "simulated_cost_inr")
    money = k["money"]
    assert money["revenue_inr"] == pytest.approx(_sum(margins, "revenue_inr"))
    assert money["margin_inr"] == pytest.approx(covered - cal, abs=0.01)
    assert money["simulated_margin_inr"] == pytest.approx(covered - sim, abs=0.01)
    assert money["margin_pct"] == pytest.approx(30.0, abs=0.5)        # 70 % calibration by construction
    real_notes = [x for x in tables["fact_invoice_lines"] if x["document_type"] == "CREDIT_NOTE"]
    assert money["credit_notes_inr"] == pytest.approx(_sum(real_notes, "net_taxable_value"))
    delivered = [s for s in ships if s["status"] == "Delivered"]
    judged = [s for s in delivered if s["on_time"] in ("Y", "N")]
    assert k["delivery"]["delivered"] == len(delivered)
    assert k["delivery"]["on_time"] == sum(1 for s in judged if s["on_time"] == "Y")
    assert k["maintenance"]["work_orders"] == len(tables["sim_maintenance_work_orders"])
    cal_rows = tables["sim_cost_calibration"]
    spread = body["calibration"]
    factors = sorted(c["calibration_factor"] for c in cal_rows if c["calibration_factor"] is not None)
    assert spread["pumps"] == len(cal_rows) and spread["min"]["factor"] == pytest.approx(factors[0])
    assert spread["max"]["factor"] == pytest.approx(factors[-1]) and len(spread["by_pump"]) == len(cal_rows)
    real = body["real_data"]
    assert real["real"] is True and real["sale_lines"] == real["linked_to_so_line"] == len(margins)
    assert real["credit_note_lines"] == len(real_notes) and real["so_lines_over_invoiced"] == 0


def test_a_broken_row_shows_in_its_gate(mysql_copy):
    def change(data):
        held = next(s for s in data["sim_serials"] if s["status"] == "Held")
        a = next(a for a in data["sim_serial_allocations"] if a["serial_no"])
        a["serial_no"] = held["serial_no"]                                   # a held pump allocated
        data["sim_order_margins"][0]["margin_inr"] += 100.0                  # margin does not add up
        data["sim_shipments"][0]["delivery_proof_doc"] = None                # delivered without a POD
        data["sim_order_configurations"][0]["bom_revision"] = None           # passed without a revision
    mysql_copy(change)
    live = {c["step_no"]: c["live"] for c in ots.overview()["chain"]}
    assert live[10]["ok"] is False and live[10]["counts"]["allocated_not_released"] == 1
    assert live[9]["ok"] is False
    assert live[12]["ok"] is False and live[12]["counts"]["margin_rows_not_adding_up"] == 1
    assert live[11]["ok"] is False and live[11]["counts"]["shipments_breaking_a_rule"] == 1
    assert live[1]["ok"] is False and live[1]["counts"]["inconsistent"] == 1


def test_without_the_production_and_supply_tables_the_checks_say_not_checked(mysql_copy):
    mysql_copy(drop=("sim_serials", "sim_material_lots", "sim_goods_receipts", "sim_incoming_inspections",
                     "sim_bom_headers"))
    body = ots.overview()
    live = {c["step_no"]: c["live"] for c in body["chain"]}
    for step in (2, 5, 8, 9):
        assert live[step]["ok"] is None and "Not checked" in live[step]["detail"], step
    assert live[12]["ok"] is True


# ---------- 18-Dec (speed): the KPIs are MySQL sums; the big tables are never read whole ----------

BIG = ("sim_order_configurations", "sim_order_margins", "sim_serial_allocations", "sim_shipments",
       "fact_invoice_lines", "fact_sales_order_lines")


def test_without_the_checks_the_same_kpis_and_no_gate_reads(mysql_copy):
    fake = mysql_copy()
    light = ots.overview(checks=False)
    calls = list(fake.calls)
    full = ots.overview()
    assert light["kpis"] == full["kpis"] and light["calibration"] == full["calibration"]
    assert [c["step_no"] for c in light["chain"]] == list(range(1, 15)) and all(c["live"] is None for c in light["chain"])
    assert light["real_data"]["linked_to_so_line"] is None and light["real_data"]["so_lines_over_invoiced"] is None
    assert light["real_data"]["sale_lines"] == full["real_data"]["sale_lines"]
    gate_sql = {ots.LINK_SQL, ots.SHIPMENT_RULES_SQL} | {sql for _k, _t, sql, _p in ots.SQL_CHECKS}
    assert not any(sql in gate_sql for sql, _ in calls)
    big = [sql for sql, _ in calls if any(re.search(rf"\b{t}\b", sql) for t in BIG)]
    assert big and all(any(w in sql for w in ("COUNT(", "SUM(", " WHERE ")) for sql in big), big


def test_the_order_delivery_and_invoicing_kpis_are_the_sums_of_the_tables(mysql_copy, tables):
    mysql_copy()
    k = ots.overview(checks=False)["kpis"]
    so = {s["sales_order_line_id"]: s for s in tables["fact_sales_order_lines"]}
    configs = tables["sim_order_configurations"]
    status, days = {}, []
    for c in configs:
        s = so.get(c["sales_order_line_id"]) or {}
        name = s.get("status") or c.get("so_line_status") or "Unknown"
        status[name] = status.get(name, 0) + 1
        days.append(s.get("order_date") or c.get("order_date"))
    o = k["orders"]
    assert o["by_status"] == dict(sorted(status.items()))
    assert o["first_order_date"] == min(days).isoformat() and o["last_order_date"] == max(days).isoformat()
    assert o["sales_orders"] == len({(c["so_number"], c["so_financial_year"]) for c in configs})
    assert o["customers"] == len({c["customer_id"] for c in configs})
    margins, ships = tables["sim_order_margins"], tables["sim_shipments"]
    inv = k["invoicing"]
    assert inv["lines_with_no_serial_units"] == sum(1 for m in margins if m["no_serial_units"] > 0)
    assert inv["serial_share_pct"] == round(100 * _sum(margins, "serial_units") / _sum(margins, "qty"), 2)
    delivered = [s for s in ships if s["status"] == "Delivered"]
    late = [s for s in delivered if s["on_time"] == "N"]
    judged = [s for s in ships if s["invoiced_by_promised"] in ("Y", "N")]
    d = k["delivery"]
    assert d["shipments"] == len(ships) and d["in_transit"] == len(ships) - len(delivered) and d["late"] == len(late)
    assert d["avg_days_late"] == (round(_sum(late, "days_late") / len(late), 1) if late else None)
    assert d["invoiced_by_promised_pct"] == round(100 * sum(1 for s in judged if s["invoiced_by_promised"] == "Y")
                                                  / len(judged), 2)
