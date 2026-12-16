"""Customer order to sale (16-Dec): the read-only API of portal/order_to_sale.py + order_to_sale_api.py.

- the data is the generator's own output (ml/order_to_sale_demo.py build() on the small fake inputs of
  test_order_to_sale_demo.py, with one more order line) plus the real-looking rows it points at (sales order lines,
  invoice lines, customers, products) and the production, BOM and supply records behind the serials, in a throwaway
  SQLite copy (the module's own SQL, %s -> ?); the real MySQL is never used
- sign-in, GET only; missing tables -> ready false with the command; MySQL down -> 503; bad values -> 400; unknown
  order / month / machine -> 404
- the overview: 14 handoffs with a live gate check each (every gate holds on the generated data; a broken row shows
  in its check), KPIs against sums made here, the calibration factor spread, the real-data checks
- the orders list with every filter, the totals, the bound; one order end to end (configuration gate, BOM revisions
  used and not used, serials with their production tree, the fabricated casing, the bought motor with its supply
  records, the outside processing, capacity, shipment, the real invoice line, the credit note, the margin math, the
  chain for a timeline); the example; maintenance work orders; the capacity plan

No MySQL, no AI call. Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_order_to_sale_api.py -q -p no:cacheprovider
"""
import copy
import datetime
import decimal
import sqlite3

import pytest

from ml import order_to_sale_demo as demo
from portal import order_to_sale as ots
from portal.rag import warehouse
from portal.tests.test_order_to_sale_demo import _inputs, _so
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
ENDPOINTS = ("api_order_to_sale", "api_order_to_sale_orders", "api_order_to_sale_order", "api_order_to_sale_example",
             "api_order_to_sale_maintenance", "api_order_to_sale_capacity")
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


def _get(client, name, **data):
    return api_get(client, name, data=data)


def _ok(client, name, **data):
    r = _get(client, name, **data)
    assert r.status_code == 200, r.json()
    return r.json()


def _step(body, no):
    return next(c for c in body["chain"] if c["step_no"] == no)


def _sum(rows, column):
    return sum(float(r[column] or 0) for r in rows)


# ---------- sign-in, methods, missing tables, MySQL down, bad values ----------

def test_the_generator_constants_are_the_same():
    assert ots.TABLES == tuple(t.name for t in demo.TABLES)
    assert ots.COST_SHARE == demo.COST_SHARE_OF_PRICE and ots.FACTOR_FLAG == demo.FACTOR_FLAG
    assert ots.EXAMPLE_PRODUCT == demo.EXAMPLE_PRODUCT and ots.NOT_APPROVED == demo.NOT_APPROVED


def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, mysql_copy):
    mysql_copy()
    for name in ENDPOINTS:
        assert api_get(client, name, data={"line": "11"}).status_code == 401
    client.force_login(user)
    for name in ENDPOINTS:
        assert api_post(client, name, {}).status_code == 405


def test_without_the_tables_every_view_says_how_to_make_them(client, user, mysql_copy):
    mysql_copy(drop=("sim_order_margins", "sim_shipments"))
    client.force_login(user)
    for name in ENDPOINTS:
        body = _ok(client, name, line="11")
        assert body["ready"] is False and body["synthetic"] is True, name
        assert body["not_ready"]["command"] == "python ml/order_to_sale_demo.py"
        assert {"sim_order_margins", "sim_shipments"} <= set(body["not_ready"]["missing_tables"])
    assert _ok(client, "api_order_to_sale")["chain"] == []
    assert _ok(client, "api_order_to_sale_orders")["rows"] == []
    assert _ok(client, "api_order_to_sale_order", line="11")["order"] is None


def test_mysql_down_is_a_503(client, user, monkeypatch):
    ots.clear_cache()

    def down(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    client.force_login(user)
    for name in ENDPOINTS:
        r = _get(client, name, line="11")
        assert r.status_code == 503 and r.json()["error"] == ots.MYSQL_DOWN and r.json()["ready"] is False, name


@pytest.mark.parametrize("name, data", [
    ("api_order_to_sale_orders", {"product": "FG 00849"}), ("api_order_to_sale_orders", {"customer": "x' OR 1=1"}),
    ("api_order_to_sale_orders", {"from": "2024-13-01"}), ("api_order_to_sale_orders", {"to": "01-05-2024"}),
    ("api_order_to_sale_orders", {"from": "2025-01-01", "to": "2024-01-01"}),
    ("api_order_to_sale_orders", {"status": "lost"}), ("api_order_to_sale_orders", {"q": "a;b"}),
    ("api_order_to_sale_order", {}), ("api_order_to_sale_order", {"line": "11; DROP"}),
    ("api_order_to_sale_order", {"so": "abc"}), ("api_order_to_sale_order", {"so": "1", "fy": "24-25"}),
    ("api_order_to_sale_order", {"invoice": "INV 2'"}), ("api_order_to_sale_capacity", {"month": "2024-13"}),
    ("api_order_to_sale_capacity", {"work_centre": "a b"}), ("api_order_to_sale_maintenance", {"machine": "M C"})])
def test_a_bad_value_is_a_400_and_reads_nothing(client, user, mysql_copy, name, data):
    fake = mysql_copy()
    client.force_login(user)
    r = _get(client, name, **data)
    assert r.status_code == 400 and r.json()["error"], data
    assert fake.calls == []


@pytest.mark.parametrize("name, data", [
    ("api_order_to_sale_order", {"line": "99999"}), ("api_order_to_sale_order", {"line": "17"}),   # not in scope
    ("api_order_to_sale_order", {"line": "11", "so": "2"}), ("api_order_to_sale_order", {"so": "777"}),
    ("api_order_to_sale_order", {"invoice": "206"}), ("api_order_to_sale_order", {"invoice": "INV/404"}),
    ("api_order_to_sale_capacity", {"month": "2030-01"}), ("api_order_to_sale_capacity", {"work_centre": "NOPE"}),
    ("api_order_to_sale_maintenance", {"machine": "MC99"})])
def test_an_unknown_one_is_a_404(client, user, mysql_copy, name, data):
    mysql_copy()
    client.force_login(user)
    r = _get(client, name, **data)
    assert r.status_code == 404 and r.json()["error"], data


# ---------- the overview ----------

def test_the_overview_chain_roles_and_gates(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale")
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


def test_the_overview_kpis_are_the_sums_of_the_tables(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale")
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


def test_a_broken_row_shows_in_its_gate(client, user, mysql_copy):
    def change(data):
        held = next(s for s in data["sim_serials"] if s["status"] == "Held")
        a = next(a for a in data["sim_serial_allocations"] if a["serial_no"])
        a["serial_no"] = held["serial_no"]                                   # a held pump allocated
        data["sim_order_margins"][0]["margin_inr"] += 100.0                  # margin does not add up
        data["sim_shipments"][0]["delivery_proof_doc"] = None                # delivered without a POD
        data["sim_order_configurations"][0]["bom_revision"] = None           # passed without a revision
    mysql_copy(change)
    client.force_login(user)
    live = {c["step_no"]: c["live"] for c in _ok(client, "api_order_to_sale")["chain"]}
    assert live[10]["ok"] is False and live[10]["counts"]["allocated_not_released"] == 1
    assert live[9]["ok"] is False
    assert live[12]["ok"] is False and live[12]["counts"]["margin_rows_not_adding_up"] == 1
    assert live[11]["ok"] is False and live[11]["counts"]["shipments_breaking_a_rule"] == 1
    assert live[1]["ok"] is False and live[1]["counts"]["inconsistent"] == 1


def test_without_the_production_and_supply_tables_the_checks_say_not_checked(client, user, mysql_copy):
    mysql_copy(drop=("sim_serials", "sim_material_lots", "sim_goods_receipts", "sim_incoming_inspections",
                     "sim_bom_headers"))
    client.force_login(user)
    body = _ok(client, "api_order_to_sale")
    live = {c["step_no"]: c["live"] for c in body["chain"]}
    for step in (2, 5, 8, 9):
        assert live[step]["ok"] is None and "Not checked" in live[step]["detail"], step
    assert live[12]["ok"] is True


# ---------- the orders list ----------

def test_the_orders_list_rows_and_totals(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_orders")
    assert body["total"] == 7 and body["shown"] == 7 and body["truncated"] is False
    days = [r["order_date"] for r in body["rows"]]
    assert days == sorted(days, reverse=True)                                # newest first
    assert {p["product_code"] for p in body["choices"]["products"]} == {"FG00849", "FG01241"}
    row = next(r for r in body["rows"] if r["sales_order_line_id"] == 11)
    margins = [m for m in tables["sim_order_margins"] if m["invoice_line_id"] in (201, 202)]
    assert row["customer_code"] == "C0101" and row["customer_name"] == "Synthetic Customer 101"
    assert row["invoice_numbers"] == ["INV/1", "INV/2"] and row["invoiced_qty"] == 3.0
    assert row["serial_units"] == 2 and row["no_serial_units"] == 1                 # INV/1 was before any release
    assert row["revenue_inr"] == 90000.0
    assert row["margin_inr"] == pytest.approx(_sum(margins, "covered_revenue_inr") - _sum(margins, "calibrated_cost_inr"))
    assert row["delivery_status"] == "Delivered" and row["returned_units"] == 1.0
    assert row["gate_status"] == "Passed" and row["configuration"].startswith("PR-123-2C")
    open_line = next(r for r in body["rows"] if r["sales_order_line_id"] == 18)
    assert open_line["delivery_status"] == "Not invoiced" and open_line["on_time"] is None
    t = body["totals"]
    assert t["lines"] == 7 and t["revenue_inr"] == pytest.approx(sum(r["revenue_inr"] for r in body["rows"]))
    assert t["invoiced_qty"] == pytest.approx(sum(r["invoiced_qty"] for r in body["rows"]))


def test_the_orders_list_filters(client, user, mysql_copy, monkeypatch):
    mysql_copy()
    client.force_login(user)

    def ids(**data):
        return sorted(r["sales_order_line_id"] for r in _ok(client, "api_order_to_sale_orders", **data)["rows"])
    assert ids(product="fg01241") == [13, 14, 16, 18]
    assert ids(customer="103") == ids(customer="c0103") == [13, 14]
    assert ids(**{"from": "2024-04-03", "to": "2024-05-01"}) == [12, 13]
    assert ids(status="canceled") == [14, 15] and ids(status="open") == [18]
    assert ids(status="blocked") == [15] and ids(status="not_invoiced") == [14, 15, 18]
    assert ids(status="in_transit") == [16]                     # invoiced on the stock date
    delivered = ids(status="delivered")
    assert sorted(ids(status="on_time") + ids(status="late")) == delivered
    assert ids(q="inv/2") == [11] and ids(q="Synthetic Customer 102") == [12]
    monkeypatch.setattr(ots, "LIST_LIMIT", 2)
    body = _ok(client, "api_order_to_sale_orders")
    assert body["shown"] == 2 and body["total"] == 7 and body["truncated"] is True and body["totals"]["lines"] == 7


# ---------- one order end to end ----------

def test_one_order_end_to_end(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_order", line="11")
    assert body["order"]["sales_order_line_id"] == 11 and body["candidates"] == []
    assert body["so_line"]["real"] is True and body["so_line"]["promised_date"] == "2024-04-12"
    assert body["customer"] == {"customer_id": 101, "customer_code": "C0101", "customer_name": "Synthetic Customer 101"}
    # configuration gate and the BOM revisions: A used, B later, C proposed (never used)
    assert body["configuration"]["gate_ok"] is True and body["configuration"]["bom_revision"] == "MBOM-FG00849-A"
    assert body["bom"]["mbom"]["relation"] == "used"
    relations = {r["bom_id"]: r["relation"] for r in body["bom"]["other_revisions"]}
    assert relations["MBOM-FG00849-B"] == "later" and relations["MBOM-FG00849-C"] == "proposed"
    assert [b["bom_id"] for b in body["bom"]["production_boms"]] == ["MBOM-FG00849-A"]
    # the real invoice lines and the allocations (INV/1 from older stock, INV/2 two released serials)
    assert [x["invoice_line_id"] for x in body["invoice_lines"]] == [201, 202]
    assert all(x["real"] and x["margin"]["math_ok"] for x in body["invoice_lines"])
    assert body["no_serial_units"] == 1.0 and body["serials_total"] == 2
    assert [s["serial_no"] for s in body["serials"]] == ["SN-TP-0001-001", "SN-TP-0001-002"]
    first = body["serials"][0]
    assert first["status"] == "Released" and first["motor_lot_no"] == "LOT-PP-MOT-0750-001"
    assert first["pump_head_lot_no"] == "FL-TP-0001-SA" and len(first["as_built"]) == 2
    assert first["links"]["serial"] == "/api/production/serial?serial=SN-TP-0001-001"
    assert body["release"] == {"serials": 2, "released": 2, "held": 0, "scrapped": 0, "all_released": True}
    # production tree, the fabricated casing, the bought motor with its supply chain, the outside processing
    tree = body["production"]["orders"][0]
    assert body["production"]["available"] is True and tree["order_no"] == "PO-TP-0001"
    assert {o["order_no"] for o in tree["tree"]} == {"PO-TP-0001", "PO-TP-0001-SA", "PO-TP-0001-CS"}
    assert tree["source_document_no"] == "SI 7" and set(tree["serials"]) == {"SN-TP-0001-001", "SN-TP-0001-002"}
    assert body["featured_part"] == "PO-TP-0001-CS"
    casing = next(m for m in body["made_parts"] if m["featured"])
    assert casing["lot_no"] == "FL-TP-0001-CS" and casing["raw_lots"][0]["osp_nos"] == ["OSP-00001"]
    assert [(o["op_no"], o["work_centre_code"]) for o in casing["operations"]] == [(20, "CNC-MC01")]
    motor = body["bought_parts"][0]
    assert motor["role"] == "Motor" and motor["serials"] == 2 and motor["supplier_name"] == "Synthetic Motor Supplier 03"
    assert [p["po_no"] for p in motor["supply"]["purchase_order_lines"]] == ["PO-SUP-00001"]
    assert [g["grn_no"] for g in motor["supply"]["goods_receipts"]] == ["GRN-00001"]
    assert motor["supply"]["incoming_inspections"][0]["result"] == "Accepted"
    assert motor["supply"]["invoices"][0]["match_status"] == "Matched"
    osp = body["outside_processing"][0]
    assert osp["osp_no"] == "OSP-00001" and osp["used_in_lots"] == ["FL-TP-0001-CS"]
    assert osp["vendor_name"] == "Synthetic Heat Treater 01" and osp["links"]["supply"] == "/api/supply/lot?osp=OSP-00001"
    # capacity of the months the order used, the machine fault in its window
    assert {(c["work_centre_code"], c["month"]) for c in body["capacity"]} == {("CNC-MC01", "2024-04"),
                                                                               ("ASSY-FIN", "2024-04")}
    assert [w["wo_no"] for w in body["maintenance"]] == ["MWO-00001"]
    # shipments, the credit note (real) and the return (simulated link)
    assert {s["invoice_number"] for s in body["shipments"]} == {"INV/1", "INV/2"}
    assert all(s["status"] == "Delivered" and s["delivery_proof_doc"] for s in body["shipments"])
    assert body["credit_notes"][0]["note_number"] == "CN/1" and body["credit_notes"][0]["real"] is True
    assert body["returns"][0]["kind"] == "Commercial return" and body["returns"][0]["serial_no"] == "SN-TP-0001-001"


def test_the_margin_math_of_one_order(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_order", line="11")
    m = body["margin"]
    rows = [r for r in tables["sim_order_margins"] if r["invoice_line_id"] in (201, 202)]
    factor = next(c["calibration_factor"] for c in tables["sim_cost_calibration"] if c["product_code"] == "FG00849")
    assert m["revenue_inr"] == 90000.0 and m["covered_revenue_inr"] == 60000.0          # 2 of 3 units have a cost
    assert m["calibration_factor"] == pytest.approx(factor, abs=1e-6)
    assert m["calibrated_cost_inr"] == pytest.approx(round(m["simulated_cost_inr"] * factor, 2), abs=0.011)
    assert m["margin_inr"] == pytest.approx(m["covered_revenue_inr"] - m["calibrated_cost_inr"], abs=0.011)
    assert m["simulated_margin_inr"] == pytest.approx(m["covered_revenue_inr"] - m["simulated_cost_inr"], abs=0.011)
    assert m["simulated_cost_inr"] == pytest.approx(_sum(rows, "simulated_cost_inr"))
    assert m["serial_units"] == 2 and m["no_serial_units"] == 1 and m["cost_coverage_pct"] == pytest.approx(66.67)
    assert m["math_ok"] is True and m["problems"] == [] and "INR (REAL)" in m["math"]
    assert m["calibration"]["product_code"] == "FG00849" and m["calibration"]["target_share"] == 0.7


def test_a_wrong_margin_row_is_shown_not_hidden(client, user, mysql_copy):
    def change(data):
        row = next(m for m in data["sim_order_margins"] if m["invoice_line_id"] == 202)
        row["calibrated_cost_inr"] += 5.0
    mysql_copy(change)
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_order", line="11")
    line = next(x for x in body["invoice_lines"] if x["invoice_line_id"] == 202)
    assert line["margin"]["math_ok"] is False and "calibrated cost is not simulated cost x factor" in line["margin"]["problems"]
    assert body["margin"]["math_ok"] is False and _step(body, 12)["gate_ok"] is False


def test_the_chain_of_one_order_for_a_timeline(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    chain = _ok(client, "api_order_to_sale_order", line="11")["chain"]
    assert [c["step_no"] for c in chain] == list(range(1, 15))
    assert all(set(c) >= {"role", "role_code", "record_ids", "at", "gate", "gate_ok", "check", "data_basis"}
               for c in chain)
    ok = {c["step_no"]: c["gate_ok"] for c in chain}
    assert ok[1] is ok[2] is ok[4] is ok[5] is ok[6] is ok[7] is ok[8] is ok[10] is ok[11] is ok[12] is True
    assert ok[3] is True and ok[13] is True and ok[14] is True    # TEST-RUN (over capacity) is not on this order
    assert chain[0]["record_ids"] == ["SO 1 (FY 2425) line 11"] and chain[0]["real"] is True
    assert "PO-SUP-00001/1" in chain[3]["record_ids"] and "OSP-00001" in chain[3]["record_ids"]
    assert chain[4]["record_ids"][:2] == ["GRN-00001", "IQC-00001"]
    assert "SHP-" in chain[10]["record_ids"][0] and chain[10]["at_end"]
    assert chain[12]["record_ids"][0] == "CN/1" and chain[13]["record_ids"] == ["MWO-00001"]
    assert chain[7]["role_code"] == "WAREHOUSE" and chain[11]["role_code"] == "FINANCE"


def test_a_pump_without_as_built_or_with_a_pending_deviation_fails_step_7(client, user, mysql_copy):
    def change(data):
        data["sim_as_built_lines"] = [a for a in data["sim_as_built_lines"] if a["serial_no"] != "SN-TP-0001-002"]
    mysql_copy(change)
    client.force_login(user)
    step = _step(_ok(client, "api_order_to_sale_order", line="11"), 7)
    assert step["gate_ok"] is False and "no as-built record: SN-TP-0001-002" in step["check"]

    def pending(data):
        data["sim_as_built_lines"][0]["deviation_no"] = "DEV-0001"
        data["sim_deviations"] = [{"deviation_no": "DEV-0001", "order_no": "PO-TP-0001", "kind": "Substitute",
                                   "status": "Pending"}]
    mysql_copy(pending)
    body = _ok(client, "api_order_to_sale_order", line="11")
    assert _step(body, 7)["gate_ok"] is False and "DEV-0001" in _step(body, 7)["check"]
    assert body["serials"][0]["as_built"][0]["deviation_status"] == "Pending"
    live = {c["step_no"]: c["live"] for c in _ok(client, "api_order_to_sale")["chain"]}
    assert live[7]["ok"] is False and live[7]["counts"]["pending_on_released_pumps"] == 1


def test_an_order_not_invoiced_and_an_over_capacity_order(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_order", line="18")
    assert body["invoice_lines"] == [] and body["serials"] == [] and body["margin"] is None
    assert body["production"]["available"] is False and body["production"]["note"]
    ok = {c["step_no"]: c["gate_ok"] for c in body["chain"]}
    assert ok[1] is True and all(ok[n] is None for n in range(3, 14))
    blocked = _ok(client, "api_order_to_sale_order", line="15")
    assert blocked["configuration"]["gate_ok"] is False and blocked["chain"][0]["gate_ok"] is False
    assert blocked["chain"][1]["gate_ok"] is False and blocked["bom"]["mbom"] is None
    over = _ok(client, "api_order_to_sale_order", line="13")                      # FG01241 made on TEST-RUN
    assert any(c["over_capacity"] for c in over["capacity"]) and over["chain"][2]["gate_ok"] is False


def test_an_order_by_so_number_or_invoice(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    two = _ok(client, "api_order_to_sale_order", so="1")
    assert two["order"] is None and sorted(c["sales_order_line_id"] for c in two["candidates"]) == [11, 18]
    assert _ok(client, "api_order_to_sale_order", so="1", line="18")["order"]["sales_order_line_id"] == 18
    assert _ok(client, "api_order_to_sale_order", so="2", fy="2425")["order"]["sales_order_line_id"] == 12
    assert _get(client, "api_order_to_sale_order", so="2", fy="2526").status_code == 404
    assert _ok(client, "api_order_to_sale_order", invoice="202")["order"]["sales_order_line_id"] == 11
    assert _ok(client, "api_order_to_sale_order", invoice="inv/3")["order"]["sales_order_line_id"] == 12


def test_without_the_production_and_supply_tables_an_order_still_shows(client, user, mysql_copy):
    mysql_copy(drop=("sim_as_built_lines", "sim_purchase_order_lines", "sim_goods_receipts",
                     "sim_incoming_inspections", "sim_outside_process_orders", "sim_supplier_invoices"))
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_order", line="11")
    assert body["production"]["available"] is False and body["production"]["note"] == ots.NO_PRODUCTION
    assert body["serials"][0]["as_built"] == [] and body["bought_parts"] == [] and body["outside_processing"] == []
    assert body["margin"]["math_ok"] is True and _step(body, 12)["gate_ok"] is True
    assert _step(body, 4)["gate_ok"] is None and _step(body, 8)["gate_ok"] is True


# ---------- the example, maintenance, capacity ----------

def test_the_example_order(client, user, mysql_copy):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_example")
    ex = body["example"]
    assert ex["found"] is True and ex["product_code"] == "FG00849" and ex["invoice_line_id"] == 202
    assert ex["sales_order_line_id"] == 11 and ex["has_motor_supply"] is True and ex["has_outside_processing"] is True
    assert body["invoice_lines"][0]["invoice_line_id"] == 202 and body["order"]["sales_order_line_id"] == 11
    assert body["outside_processing"][0]["osp_no"] == "OSP-00001" and len(body["chain"]) == 14


def test_the_example_without_supply_records_takes_the_first_complete_order(client, user, mysql_copy):
    mysql_copy(drop=("sim_purchase_order_lines", "sim_outside_process_orders"))
    client.force_login(user)
    ex = _ok(client, "api_order_to_sale_example")["example"]
    assert ex["found"] is True and ex["invoice_line_id"] == 202
    assert ex["has_motor_supply"] is False and ex["has_outside_processing"] is False


def test_maintenance_work_orders(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_maintenance")
    rows = tables["sim_maintenance_work_orders"]
    assert len(body["work_orders"]) == len(rows) == body["totals"]["work_orders"]
    assert body["totals"]["downtime_min"] == sum(r["downtime_min"] for r in rows)
    assert body["totals"]["spare_parts_cost_inr"] == pytest.approx(_sum(rows, "spare_parts_cost_inr"))
    first = body["work_orders"][0]
    assert first["wo_no"] == "MWO-00001" and first["in_production_routes"] is True and first["spare_parts"]
    assert first["affected_operations"] == len(first["affected_log_ids"]) >= 1
    assert {m["machine_id"] for m in body["by_machine"]} == {"MC01", "MC03"}
    mc03 = _ok(client, "api_order_to_sale_maintenance", machine="mc03")
    assert [w["machine_id"] for w in mc03["work_orders"]] == ["MC03"]
    assert mc03["work_orders"][0]["in_production_routes"] is False and mc03["work_orders"][0]["affected_operations"] == 0


def test_the_capacity_plan(client, user, mysql_copy, tables):
    mysql_copy()
    client.force_login(user)
    body = _ok(client, "api_order_to_sale_capacity")
    cap = tables["sim_capacity_plan"]
    assert len(body["rows"]) == len(cap) == body["totals"]["rows"]
    assert body["months"] == sorted({c["month"] for c in cap})
    assert {w["work_centre_code"] for w in body["work_centres"]} == {"ASSY-FIN", "CNC-MC01", "TEST-RUN"}
    may = _ok(client, "api_order_to_sale_capacity", month="2024-05")
    assert {r["work_centre_code"] for r in may["rows"]} == {"ASSY-FIN", "CNC-MC01", "TEST-RUN"}
    assert may["by_month"][0]["over_capacity_centres"] == ["TEST-RUN"] and may["by_month"][0]["max_work_centre"] == "TEST-RUN"
    run = next(r for r in may["rows"] if r["work_centre_code"] == "TEST-RUN")
    assert run["over_capacity"] is True and run["available_hours"] == pytest.approx(0.02 * 27)   # May 2024: 27 Monday - Saturday days
    one = _ok(client, "api_order_to_sale_capacity", work_centre="cnc-mc01")
    assert {r["work_centre_code"] for r in one["rows"]} == {"CNC-MC01"}
