"""Customer order to sale (16-Dec): the SYNTHETIC order-to-sale chain of ml/order_to_sale_demo.py.

- the generated data meets every rule of verify() (docs_design/order_to_sale_model.md, section 6), and each rule's
  check finds a deliberately broken row
- the same rows on every run (fixed seed), whatever the order of the inputs
- configuration gate: only an APPROVED MBOM effective on the order date (a proposed revision is never used)
- allocation: released serials only, first released first allocated, never twice; no serial is invented
- shipments: invoice day + 0 - 2 days, delivered after shipped, in transit near the stock date, on time vs promised
- returns only from real credit notes; the kind rule; field feedback and the ECR repeat rule
- maintenance work orders from the fault events; capacity per work centre and month; margins = revenue - cost
- one complete example order through the chain
- only its own sim_* tables inside ss_gold; --dry-run writes nothing; a failed check writes nothing

Small fake inputs (two pumps, a few orders, invoices and credit notes made up here). No MySQL. Run with:
    python -m pytest -q portal/tests/test_order_to_sale_demo.py
"""
import copy
import datetime
import random
import re

import pytest

from ml import db, order_to_sale_demo as demo

D = datetime.date
DT = datetime.datetime
STOCK_DATE = D(2026, 10, 31)
REAL_TABLES = {"fact_sales_order_lines", "fact_invoice_lines", "dim_products", "dim_customers", "fact_stock_ledger",
               "ml_reorder_plan"}


def _known_tables():
    from ml import bom_demo, maintenance, production_demo, supply_demo
    names = set(REAL_TABLES)
    for module in (bom_demo, maintenance, production_demo, supply_demo):
        names |= {t.name for t in module.TABLES}
    return names


def _bom(product, kind, rev, start, end, approval="Approved", status="Released"):
    return {"bom_id": f"{kind}-{product}-{rev}", "bom_type": kind, "parent_item_code": product, "revision": rev,
            "effective_from": start, "effective_to": end, "status": status, "approval_status": approval,
            "approved_by": None if approval != "Approved" else
            ("Design engineer (synthetic)" if kind == "EBOM" else "Manufacturing engineer (synthetic)"),
            "approved_at": None if approval != "Approved" else start - datetime.timedelta(days=7)}


def _serial(no, order, item, status, released=None):
    return {"serial_no": no, "order_no": order, "item_code": item, "status": status, "released_at": released,
            "location_code": "03" if status != "Scrapped" else None}


def _so(line_id, so, day, promised, customer, product, qty, status="Closed"):
    desc = {"FG00849": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
            "FG01241": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)"}.get(product, "Coolant pump")
    return {"sales_order_line_id": line_id, "so_number": so, "order_date": day, "delivery_date": promised,
            "customer_id": customer, "product_id": 1, "product_code": product, "quantity": float(qty),
            "status": status, "item_description": desc}


def _inv(line_id, number, day, so, so_day, customer, product, qty, value, sale_type="Domestic"):
    return {"invoice_line_id": line_id, "document_type": "INVOICE", "invoice_number": number, "invoice_date": day,
            "so_number": so, "so_date": so_day, "customer_id": customer, "product_id": 1, "product_code": product,
            "net_quantity": float(qty), "net_taxable_value": float(value), "sale_type": sale_type,
            "note_number": None, "note_date": None, "original_invoice_number": None, "issue_reason": None}


def _note(line_id, original, day, customer, product, qty, value, reason, note_no):
    return {"invoice_line_id": line_id, "document_type": "CREDIT_NOTE", "invoice_number": original,
            "invoice_date": day, "so_number": None, "so_date": None, "customer_id": customer, "product_id": 1,
            "product_code": product, "net_quantity": -float(qty), "net_taxable_value": -float(value),
            "sale_type": "Domestic", "note_number": note_no, "note_date": day, "original_invoice_number": original,
            "issue_reason": reason}


def _log(log_id, order, op, centre, start, planned=(30, 120), actual=(35, 130, 10), good=4, scrap=0):
    machine = {"CNC-MC01": "MC01"}.get(centre)
    return {"log_id": log_id, "order_no": order, "op_no": op, "work_centre_code": centre, "machine_id": machine,
            "setup_start": start, "run_start": start + datetime.timedelta(minutes=planned[0]),
            "run_end": start + datetime.timedelta(minutes=sum(planned)), "planned_setup_min": float(planned[0]),
            "planned_run_min": float(planned[1]), "actual_setup_min": float(actual[0]),
            "actual_run_min": float(actual[1]), "downtime_min": float(actual[2]), "good_qty": float(good),
            "scrap_qty": float(scrap)}


def _inputs():
    r1, r2, r3 = DT(2024, 4, 5, 18, 0), DT(2024, 5, 10, 18, 0), DT(2026, 10, 30, 18, 0)
    serials = [_serial("SN-TP-0001-001", "PO-TP-0001", "FG00849", "Released", r1),
               _serial("SN-TP-0001-002", "PO-TP-0001", "FG00849", "Released", r1),
               _serial("SN-TP-0001-003", "PO-TP-0001", "FG00849", "Released", r1),
               _serial("SN-TP-0001-004", "PO-TP-0001", "FG00849", "Held"),
               _serial("SN-TP-0001-005", "PO-TP-0001", "FG00849", "Scrapped"),
               _serial("SN-TP-0002-001", "PO-TP-0002", "FG01241", "Released", r2),
               _serial("SN-TP-0002-002", "PO-TP-0002", "FG01241", "Released", r2),
               _serial("SN-TP-0002-003", "PO-TP-0002", "FG01241", "Released", r3)]
    so_lines = [_so(11, 1, D(2024, 4, 2), D(2024, 4, 12), 101, "FG00849", 3),
                _so(12, 2, D(2024, 4, 3), D(2024, 4, 10), 102, "FG00849", 2),
                _so(13, 3, D(2024, 5, 1), D(2024, 5, 15), 103, "FG01241", 2),
                _so(14, 4, D(2024, 5, 2), D(2024, 5, 20), 103, "FG01241", 1, "Canceled"),
                _so(15, 5, D(2024, 3, 25), D(2024, 4, 5), 104, "FG00849", 1, "Canceled"),   # before revision A
                _so(16, 6, D(2026, 10, 20), D(2026, 11, 3), 101, "FG01241", 2),
                _so(17, 7, D(2024, 4, 2), D(2024, 4, 12), 101, "FG09999", 1)]               # not in scope
    invoice_lines = [
        _inv(201, "INV/1", D(2024, 4, 4), 1, D(2024, 4, 2), 101, "FG00849", 1, 30000),     # before any release
        _inv(202, "INV/2", D(2024, 4, 6), 1, D(2024, 4, 2), 101, "FG00849", 2, 60000),
        _inv(203, "INV/3", D(2024, 4, 20), 2, D(2024, 4, 3), 102, "FG00849", 2, 60000),
        _inv(204, "INV/4", D(2024, 5, 12), 3, D(2024, 5, 1), 103, "FG01241", 2, 24000, "Export"),
        _inv(205, "INV/5", D(2026, 10, 31), 6, D(2026, 10, 20), 101, "FG01241", 2, 24000),
        _inv(206, "INV/6", D(2024, 4, 6), 7, D(2024, 4, 2), 101, "FG09999", 1, 5000),      # not in scope
        _note(301, "INV/2", D(2024, 5, 20), 101, "FG00849", 1, 30000, "Rate difference / return - INV/2", "CN/1"),
        _note(302, "INV/3", D(2024, 6, 1), 102, "FG00849", 1, 1500, "Rate difference / return - INV/3", "CN/2"),
        _note(303, "INV/4", D(2024, 6, 10), 103, "FG01241", 1, 600, "Pump leak at the seal - warranty claim", "CN/3"),
        _note(304, "INV/4", D(2024, 8, 1), 103, "FG01241", 1, 600, "Leak again - warranty claim", "CN/4"),
    ]
    variants = [{"product_code": "FG00849", "product_description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
                 "family_code": "TP", "series": "PR", "frame_no": 123, "suffix": "2C", "power_kw": 7.5,
                 "size_class": "L"},
                {"product_code": "FG01241", "product_description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
                 "family_code": "TP", "series": "VT", "frame_no": 368, "suffix": "2C", "power_kw": 0.75,
                 "size_class": "S"}]
    boms = []
    for product in ("FG00849", "FG01241"):
        for kind in ("EBOM", "MBOM"):
            boms.append(_bom(product, kind, "A", D(2024, 4, 1), D(2026, 12, 31), status="Superseded"))
            boms.append(_bom(product, kind, "B", D(2027, 1, 1), None))
    boms.append(_bom("FG00849", "MBOM", "C", D(2024, 1, 1), None, approval="Proposed", status="Proposed"))
    orders = [
        {"order_no": "PO-TP-0001", "order_level": "Finished product", "item_code": "FG00849", "parent_order_no": None,
         "top_order_no": "PO-TP-0001", "bom_id": "MBOM-FG00849-A", "planned_qty": 4, "good_qty": 4.0,
         "order_date": D(2024, 4, 4), "released_at": DT(2024, 4, 3, 6), "actual_material_cost_inr": 80000.0,
         "actual_operation_cost_inr": 2000.0},
        {"order_no": "PO-TP-0001-SA", "order_level": "Subassembly", "item_code": "SA-TPH-123L",
         "parent_order_no": "PO-TP-0001", "top_order_no": "PO-TP-0001", "bom_id": "MBOM-SA-TPH-123L-A",
         "planned_qty": 4, "good_qty": 4.0, "order_date": D(2024, 4, 4), "released_at": DT(2024, 4, 2, 6),
         "actual_material_cost_inr": 40000.0, "actual_operation_cost_inr": 1000.0},
        {"order_no": "PO-TP-0001-CS", "order_level": "Machined component", "item_code": "MC-TPCS-RM0011",
         "parent_order_no": "PO-TP-0001-SA", "top_order_no": "PO-TP-0001", "bom_id": "MBOM-MC-TPCS-RM0011-A",
         "planned_qty": 4, "good_qty": 4.0, "order_date": D(2024, 4, 4), "released_at": DT(2024, 4, 1, 6),
         "actual_material_cost_inr": 4000.0, "actual_operation_cost_inr": 1000.0},
        {"order_no": "PO-TP-0002", "order_level": "Finished product", "item_code": "FG01241", "parent_order_no": None,
         "top_order_no": "PO-TP-0002", "bom_id": "MBOM-FG01241-A", "planned_qty": 3, "good_qty": 3.0,
         "order_date": D(2024, 5, 9), "released_at": DT(2024, 5, 7, 6), "actual_material_cost_inr": 24000.0,
         "actual_operation_cost_inr": 3000.0},
    ]
    op_logs = [_log("OL-000001", "PO-TP-0001-CS", 20, "CNC-MC01", DT(2024, 4, 2, 8)),
               _log("OL-000002", "PO-TP-0001", 10, "ASSY-FIN", DT(2024, 4, 4, 8), planned=(20, 100)),
               _log("OL-000003", "PO-TP-0002", 20, "TEST-RUN", DT(2024, 5, 8, 8), planned=(10, 60)),
               _log("OL-000004", "PO-TP-0002", 30, "CNC-MC01", DT(2024, 4, 10, 8))]
    work_centres = [{"work_centre_code": "CNC-MC01", "machine_id": "MC01", "hours_per_day": 16.0},
                    {"work_centre_code": "ASSY-FIN", "machine_id": None, "hours_per_day": 16.0},
                    {"work_centre_code": "TEST-RUN", "machine_id": None, "hours_per_day": 0.02}]   # over capacity
    machines = [{"machine_id": "MC01", "machine_name": "CNC Lathe L-01"},
                {"machine_id": "MC03", "machine_name": "Machining Centre VMC-03"}]
    events = [{"event_id": 1, "run_id": "R0001", "machine_id": "MC01", "event_time": DT(2024, 4, 1, 10),
               "event_type": "Fault flagged", "outcome": "Operator alarm: tool wear 205 min"},
              {"event_id": 2, "run_id": "R0001", "machine_id": "MC01", "event_time": DT(2024, 4, 1, 11),
               "event_type": "Tool replacement", "outcome": "Tool replaced"},
              {"event_id": 3, "run_id": "R0002", "machine_id": "MC03", "event_time": DT(2024, 5, 1, 9),
               "event_type": "Fault flagged", "outcome": "Operator alarm: spindle power 10 kW"},
              {"event_id": 4, "run_id": "R0002", "machine_id": "MC03", "event_time": DT(2024, 5, 1, 9, 40),
               "event_type": "Drive service", "outcome": "Drive checked"}]
    runs = [{"run_id": "R0001", "machine_id": "MC01", "product_code": "FG00006"},
            {"run_id": "R0002", "machine_id": "MC03", "product_code": "FG01484"}]
    as_built = []
    for serial, head, motor in (("SN-TP-0001-001", "FL-TP-0001-SA", "LOT-PP-MOT-0750-001"),
                                ("SN-TP-0002-001", "FL-TP-0002-SA", "LOT-PP-MOT-0075-001"),
                                ("SN-TP-0002-002", "FL-TP-0002-SA", "LOT-PP-MOT-0075-001")):
        head_item = "SA-TPH-123L" if "0001" in head else "SA-TPH-368S"
        as_built += [{"serial_no": serial, "line": 1, "role": "Pump head", "component_item_code": head_item,
                      "lot_no": head, "qty": 1.0, "component_serial": None},
                     {"serial_no": serial, "line": 2, "role": "Motor", "component_item_code": "PP-MOT",
                      "lot_no": motor, "qty": 1.0, "component_serial": f"{motor}-{serial[-3:]}"}]
    trace = {
        "as_built": as_built,
        "lots": [{"lot_no": "FL-TP-0001-SA", "item_code": "SA-TPH-123L", "source_order_no": "PO-TP-0001-SA"},
                 {"lot_no": "FL-TP-0001-CS", "item_code": "MC-TPCS-RM0011", "source_order_no": "PO-TP-0001-CS"},
                 {"lot_no": "LOT-RM0011-001", "item_code": "RM0011", "source_order_no": None},
                 {"lot_no": "LOT-PP-MOT-0750-001", "item_code": "PP-MOT-0750", "source_order_no": None}],
        "issues": [{"order_no": "PO-TP-0001-SA", "item_code": "MC-TPCS-RM0011", "lot_no": "FL-TP-0001-CS"},
                   {"order_no": "PO-TP-0001-CS", "item_code": "RM0011", "lot_no": "LOT-RM0011-001"}],
        "requirements": [{"order_no": "PO-TP-0001", "line_no": 1, "component_item_code": "SA-TPH-123L",
                          "required_qty": 4.0}],
        "osp": [{"osp_no": "OSP-00001", "lot_no": "LOT-RM0011-001", "item_code": "RM0011", "vendor_id": "SUB01",
                 "operation": "Stress relieving", "dispatch_doc": "DC-00001", "dispatched_at": DT(2024, 3, 10, 9),
                 "return_doc": "RDC-00001", "returned_at": DT(2024, 3, 16, 9)}],
        "po_lines": [{"po_no": "PO-SUP-00001", "line_no": 1, "po_kind": "Material", "vendor_id": "SUP03",
                      "lot_no": "LOT-PP-MOT-0750-001", "order_date": D(2024, 2, 15)}],
        "grns": [{"grn_no": "GRN-00001", "lot_no": "LOT-PP-MOT-0750-001", "creates_lot": "Y",
                  "received_at": DT(2024, 3, 30, 10), "accepted_qty": 40.0}],
        "iqcs": [{"inspection_no": "IQC-00001", "grn_no": "GRN-00001", "result": "Accepted"}],
        "supplier_invoices": [{"invoice_no": "SINV-00001", "invoice_kind": "Material", "lot_no": "LOT-PP-MOT-0750-001",
                               "amount_inr": 208000.0, "match_status": "Matched"}],
    }
    return {"stock_date": STOCK_DATE, "serials": serials, "so_lines": so_lines, "invoice_lines": invoice_lines,
            "variants": variants, "boms": boms, "orders": orders, "op_logs": op_logs, "work_centres": work_centres,
            "machines": machines, "events": events, "runs": runs,
            "role_texts": {"Design engineer (synthetic)": "sim_bom_headers.approved_by",
                           "Quality manager (synthetic role)": "sim_deviations.approved_by",
                           "Incoming quality inspector": "sim_incoming_inspections.inspector_role",
                           "OPR-": "sim_operation_logs.operator_code", "QC-": "sim_operation_logs.operator_code"},
            "known_tables": _known_tables(), "as_built": as_built, "trace": trace}


@pytest.fixture
def inputs():
    return _inputs()


@pytest.fixture
def dataset(inputs):
    return demo.build(inputs)


def _by(rows, key):
    return {r[key]: r for r in rows}


# ---------- the rules ----------

def test_every_rule_holds_on_the_generated_data(dataset, inputs):
    assert demo.verify(dataset, inputs) == []
    assert all(len(dataset[t.name]) for t in demo.TABLES)


def _first(rows, **match):
    return next(r for r in rows if all(r[k] == v for k, v in match.items()))


def _break_synthetic(t, i):
    t["sim_shipments"][0]["synthetic"] = "N"


def _break_handoff_table(t, i):
    t["sim_process_handoffs"][3]["output_records"] += ", sim_no_such_table"


def _break_role_text(t, i):
    i["role_texts"]["Chief of everything (synthetic)"] = "sim_bom_headers.approved_by"


def _break_handoff_role(t, i):
    t["sim_process_handoffs"][0]["to_role"] = "Purchasing department"


def _break_gate(t, i):
    _first(t["sim_order_configurations"], sales_order_line_id=15)["gate_status"] = "Passed"


def _break_revision(t, i):
    _first(t["sim_order_configurations"], sales_order_line_id=11)["bom_revision"] = "MBOM-FG00849-C"


def _break_capacity(t, i):
    row = _first(t["sim_capacity_plan"], work_centre_code="CNC-MC01", month="2024-04")
    row["planned_load_min"] = float(row["planned_load_min"]) + 60
    row["planned_load_hours"] = round(float(row["planned_load_min"]) / 60, 2)


def _break_held(t, i):
    _first(t["sim_serial_allocations"], serial_no="SN-TP-0001-003")["serial_no"] = "SN-TP-0001-004"


def _break_twice(t, i):
    _first(t["sim_serial_allocations"], serial_no="SN-TP-0001-003")["serial_no"] = "SN-TP-0001-001"


def _break_qty(t, i):
    _first(t["sim_serial_allocations"], invoice_line_id=201)["qty"] = 2.0


def _break_skipped_serial(t, i):     # a serial was free, but the line got 'no serial'
    rows = t["sim_serial_allocations"]
    row = _first(rows, serial_no="SN-TP-0001-003")
    row.update(serial_no=None, allocation_kind=demo.NO_SERIAL, serial_released_at=None)


def _break_delivery(t, i):
    s = _first(t["sim_shipments"], status="Delivered")
    s["delivered_at"] = s["shipped_at"] - datetime.timedelta(hours=1)


def _break_ship_late(t, i):
    s = t["sim_shipments"][1]
    s["shipped_at"] = datetime.datetime.combine(s["invoice_date"] + datetime.timedelta(days=3), datetime.time(10))


def _break_return_serial(t, i):
    _first(t["sim_returns_warranty"], credit_note_line_id=301)["serial_no"] = "SN-TP-0002-003"


def _break_kind(t, i):
    _first(t["sim_returns_warranty"], credit_note_line_id=302)["kind"] = "Warranty / quality claim"


def _break_feedback(t, i):
    t["sim_field_feedback"].pop()


def _break_downtime(t, i):
    t["sim_maintenance_work_orders"][0]["downtime_min"] += 5


def _break_margin(t, i):
    t["sim_order_margins"][1]["margin_inr"] = float(t["sim_order_margins"][1]["margin_inr"]) + 100


def _break_calibrated_cost(t, i):
    m = _first(t["sim_order_margins"], invoice_line_id=204)
    m["calibrated_cost_inr"] += 50
    m["margin_inr"] -= 50


def _break_line_factor(t, i):
    _first(t["sim_order_margins"], invoice_line_id=204)["calibration_factor"] = 0.5


def _break_share(t, i):              # a factor that is consistent everywhere, but not 70 % of the price
    _first(t["sim_cost_calibration"], product_code="FG01241")["calibration_factor"] = 0.8
    for m in t["sim_order_margins"]:
        if m["product_code"] == "FG01241":
            m["calibration_factor"] = 0.8
            m["calibrated_cost_inr"] = round(m["simulated_cost_inr"] * 0.8, 2) if m["serial_units"] else 0.0
            m["margin_inr"] = round(m["covered_revenue_inr"] - m["calibrated_cost_inr"], 2)


@pytest.mark.parametrize("change, rule, words", [
    (_break_synthetic, 0, "not marked synthetic"),
    (_break_handoff_table, 1, "sim_no_such_table does not exist"),
    (_break_role_text, 1, "maps to no role"),
    (_break_handoff_role, 1, "is not a role"),
    (_break_gate, 2, "does not fit the BOM revisions"),
    (_break_revision, 2, "!= MBOM-FG00849-A"),
    (_break_capacity, 3, "!= operation logs"),
    (_break_held, 4, "is not a released serial"),
    (_break_twice, 4, "allocated twice"),
    (_break_qty, 4, "!= allocated"),
    (_break_skipped_serial, 4, "were free on"),
    (_break_delivery, 5, "not after shipped"),
    (_break_ship_late, 5, "outside the invoice day"),
    (_break_return_serial, 6, "was not shipped to that customer"),
    (_break_kind, 6, "!= the rule's"),
    (_break_feedback, 7, "field feedback rows"),
    (_break_downtime, 8, "does not fit"),
    (_break_margin, 9, "margin != covered revenue - calibrated cost"),
    (_break_calibrated_cost, 9, "!= simulated x factor"),
    (_break_line_factor, 9, "is not its pump's"),
    (_break_share, 9, "% of the covered revenue, not 70 %"),
])
def test_each_check_finds_a_broken_row(dataset, inputs, change, rule, words):
    tables, given = copy.deepcopy(dataset), copy.deepcopy(inputs)
    change(tables, given)
    problems = demo.verify(tables, given)
    assert any(p.startswith(f"rule {rule}:") and words in p for p in problems), problems


def test_the_same_rows_on_every_run_whatever_the_input_order(inputs, dataset):
    shuffled = copy.deepcopy(inputs)
    rng = random.Random(7)
    for key in ("serials", "so_lines", "invoice_lines", "op_logs", "events", "orders"):
        rng.shuffle(shuffled[key])
    again = demo.build(shuffled)
    for table in demo.TABLES:
        assert again[table.name] == dataset[table.name], table.name


# ---------- the chain ----------

def test_roles_and_handoffs(dataset):
    roles = dataset["sim_roles"]
    assert [r["role_name"] for r in roles] == [
        "Sales / customer team", "Product engineering", "Manufacturing engineering", "Planning", "Procurement",
        "Warehouse", "Production", "Maintenance", "Quality", "Finance", "Logistics", "Service"]
    texts = {t for r in roles for t in re.findall(r"'([^']+)' \(", r["maps_from_role_texts"] or "")}
    for text_ in ("Design engineer (synthetic)", "Manufacturing engineer (synthetic)", "Engineering manager (synthetic)",
                  "Production engineer (synthetic role)", "Quality manager (synthetic role)",
                  "Incoming quality inspector", "Subcontractor receiving check (for SS Manufacturing)"):
        assert text_ in texts
    steps = dataset["sim_process_handoffs"]
    assert [s["step_no"] for s in steps] == list(range(1, 15))
    assert steps[0]["step_name"].startswith("Customer order") and steps[12]["step_name"].startswith("Returns")
    assert all(s["gate"] and s["gate_check"] and s["real_data_gap"] for s in steps)
    assert {s["data_basis"] for s in steps} <= {"Real", "Simulated", "Real + simulated"}


def test_configuration_gate_uses_only_an_approved_revision(dataset):
    configs = _by(dataset["sim_order_configurations"], "sales_order_line_id")
    assert set(configs) == {11, 12, 13, 14, 15, 16}                     # the out-of-scope pump is left out
    c = configs[11]
    assert (c["gate_status"], c["bom_revision"], c["ebom_revision"]) == ("Passed", "MBOM-FG00849-A", "EBOM-FG00849-A")
    assert c["configuration"] == "PR-123-2C, 7.5 kW, 415V 50Hz, size L" and c["so_financial_year"] == "2425"
    assert c["bom_approved_by"] == "Manufacturing engineer (synthetic)"
    blocked = configs[15]                                               # before revision A; C is only proposed
    assert blocked["gate_status"] == "Blocked" and blocked["bom_revision"] is None


def test_allocation_is_first_released_first_allocated_and_never_invents_a_serial(dataset):
    rows = dataset["sim_serial_allocations"]
    of = {}
    for a in rows:
        of.setdefault(a["invoice_line_id"], []).append((a["serial_no"], a["qty"]))
    assert of[201] == [(None, 1.0)]                                     # invoiced before any pump was released
    assert of[202] == [("SN-TP-0001-001", 1.0), ("SN-TP-0001-002", 1.0)]
    assert of[203] == [("SN-TP-0001-003", 1.0), (None, 1.0)]            # the held pump is never shipped
    assert of[204] == [("SN-TP-0002-001", 1.0), ("SN-TP-0002-002", 1.0)]
    assert of[205] == [("SN-TP-0002-003", 1.0), (None, 1.0)]
    used = [a["serial_no"] for a in rows if a["serial_no"]]
    assert "SN-TP-0001-004" not in used and "SN-TP-0001-005" not in used and len(used) == len(set(used))
    assert 206 not in of                                                # not an in-scope pump
    assert all(a["allocation_kind"] == demo.NO_SERIAL for a in rows if a["serial_no"] is None)


def test_shipments(dataset):
    ships = _by(dataset["sim_shipments"], "invoice_number")
    assert set(ships) == {"INV/1", "INV/2", "INV/3", "INV/4", "INV/5"}
    assert [ships[i]["shipment_no"] for i in ("INV/1", "INV/2", "INV/3", "INV/4", "INV/5")] == \
        ["SHP-00001", "SHP-00002", "SHP-00003", "SHP-00004", "SHP-00005"]
    for s in ships.values():
        assert s["invoice_date"] <= s["shipped_at"].date() <= s["invoice_date"] + datetime.timedelta(days=2)
        assert s["packing_list_doc"] == "PKL-" + s["shipment_no"][4:]
    last = ships["INV/5"]                                               # invoiced on the stock date
    assert last["status"] == "In transit" and last["delivered_at"] is None and last["on_time"] is None
    assert last["shipped_at"].date() == STOCK_DATE
    s = ships["INV/2"]
    assert s["status"] == "Delivered" and s["delivered_at"] > s["shipped_at"] and s["delivery_proof_doc"] == "POD-00002"
    assert s["promised_date"] == D(2024, 4, 12) and s["on_time"] == ("Y" if s["delivered_at"].date() <= D(2024, 4, 12)
                                                                      else "N")
    assert ships["INV/4"]["transport_mode"].startswith("Road to port") and ships["INV/4"]["carrier"] == demo.FORWARDER
    assert s["packed_at"] >= DT(2024, 4, 5, 18, 0)                       # never before the pumps were released


def test_returns_only_from_real_credit_notes_and_the_kind_rule(dataset):
    rows = dataset["sim_returns_warranty"]
    assert {r["credit_note_line_id"] for r in rows} == {301, 302, 303, 304}
    first = _first(rows, credit_note_line_id=301)
    assert (first["serial_no"], first["kind"]) == ("SN-TP-0001-001", "Commercial return")     # credited in full
    second = _first(rows, credit_note_line_id=302)
    assert (second["serial_no"], second["kind"]) == ("SN-TP-0001-003", "Unclassified")        # 5 % of the price
    assert second["credit_share_of_price_pct"] == 5.0 and "not known" in second["link_basis"]
    claims = [r for r in rows if r["kind"] == "Warranty / quality claim"]
    assert [r["serial_no"] for r in claims] == ["SN-TP-0002-001", "SN-TP-0002-002"]


def test_classify_reason():
    assert demo.classify_reason("Rate difference / return - X", 100.0)[0] == "Commercial return"
    assert demo.classify_reason("Rate difference / return - X", 5.0)[0] == "Unclassified"
    assert demo.classify_reason("Motor burnt - warranty", 100.0)[0] == "Warranty / quality claim"
    assert demo.classify_reason("Freight correction", 100.0)[0] == "Unclassified"
    assert demo.classify_reason(None, None)[0] == "Unclassified"


def test_field_feedback_and_the_ecr_repeat_rule(dataset):
    fb = dataset["sim_field_feedback"]
    assert [f["feedback_no"] for f in fb] == ["FFB-00001", "FFB-00002"]
    assert all(f["suspected_role"] == "Pump head" and f["suspected_lot_no"] == "FL-TP-0002-SA" for f in fb)
    assert fb[0]["action"] == "Quality review" and fb[0]["ecr_no"] is None
    assert fb[1]["action"] == "Engineering change request ECR-0001" and fb[1]["ecr_no"] == "ECR-0001"
    assert "FL-TP-0002-SA" in fb[0]["as_built_lots"] and fb[0]["order_no"] == "PO-TP-0002"


def test_no_credit_notes_means_an_empty_but_defined_returns_table(inputs):
    inputs["invoice_lines"] = [line for line in inputs["invoice_lines"] if line["document_type"] == "INVOICE"]
    tables = demo.build(inputs)
    assert tables["sim_returns_warranty"] == [] and tables["sim_field_feedback"] == []
    assert demo.verify(tables, inputs) == []


def test_maintenance_work_orders(dataset):
    wos = _by(dataset["sim_maintenance_work_orders"], "wo_no")
    lathe, vmc = wos["MWO-00001"], wos["MWO-00002"]
    assert (lathe["machine_id"], lathe["action"], lathe["downtime_min"]) == ("MC01", "Tool replacement", 60)
    assert lathe["work_centre_code"] == "CNC-MC01" and lathe["affected_log_ids"] == "OL-000001"   # OL-000004 is later
    assert lathe["spare_parts_used"].startswith("SP-INS-01") and lathe["run_id"] == "R0001"
    assert vmc["work_centre_code"] is None and vmc["affected_operations"] == 0 and vmc["downtime_min"] == 40


def test_work_orders_only_makes_the_same_rows_and_writes_only_its_table(dataset, inputs, monkeypatch):
    """24-Dec: --work-orders-only after new machine runs: the rows of a full run, one table written, none on a dry run."""
    tables = {"sim_machine_events": "events", "sim_machines": "machines", "sim_production_runs": "runs",
              "sim_work_centres": "work_centres", "sim_operation_logs": "op_logs"}

    class Engine:
        def dispose(self):
            pass

    monkeypatch.setattr(demo, "gold_engine", Engine)
    monkeypatch.setattr(demo, "read_frame", lambda engine, sql: inputs[tables[sql.split(" FROM ")[1].split()[0]]])
    monkeypatch.setattr(demo, "_records", lambda rows: [dict(r) for r in rows])
    written = []
    monkeypatch.setattr(demo, "write_tables", lambda rows, engine, only=None: written.append((rows, only)) or {})
    full = dataset["sim_maintenance_work_orders"]
    assert demo.run_work_orders(dry_run=True, out=lambda line: None) == full and written == []
    demo.run_work_orders(out=lambda line: None)
    assert written == [({"sim_maintenance_work_orders": full}, [demo.MWO_TABLE])]


def test_capacity_plan(dataset):
    assert demo.working_days(2026, 10) == 27 and demo.working_days(2024, 4) == 26
    rows = {(r["work_centre_code"], r["month"]): r for r in dataset["sim_capacity_plan"]}
    cnc = rows[("CNC-MC01", "2024-04")]
    assert cnc["operations"] == 2 and cnc["planned_load_min"] == 300.0 and cnc["available_hours"] == 16 * 26
    assert cnc["over_capacity"] == "N"
    assert rows[("TEST-RUN", "2024-05")]["over_capacity"] == "Y"
    assert rows[("ASSY-FIN", "2024-05")]["operations"] == 0          # every month of the span, also without load


def test_margins_real_revenue_calibrated_cost(dataset):
    m = _by(dataset["sim_order_margins"], "invoice_line_id")
    assert demo.serial_costs(_inputs()["orders"]) == {"PO-TP-0001": 21000.0, "PO-TP-0002": 9000.0}
    two = m[202]                     # FG00849: 0.70 x 30,000 / 21,000 = factor 1.0
    assert (two["revenue_inr"], two["simulated_cost_inr"], two["calibration_factor"], two["calibrated_cost_inr"],
            two["margin_inr"], two["simulated_margin_inr"], two["cost_coverage_pct"]) == \
        (60000.0, 42000.0, 1.0, 42000.0, 18000.0, 18000.0, 100.0)
    assert two["credit_notes_inr"] == -30000.0
    half = m[203]
    assert (half["covered_revenue_inr"], half["simulated_cost_inr"], half["margin_inr"]) == (30000.0, 21000.0, 9000.0)
    export = m[204]                  # FG01241: 0.70 x 12,000 / 9,000 = factor 0.933333
    assert export["calibration_factor"] == 0.933333 and export["simulated_cost_inr"] == 18000.0
    assert export["calibrated_cost_inr"] == 16799.99 and export["margin_inr"] == 7200.01
    assert export["simulated_margin_inr"] == 6000.0 and export["simulated_margin_pct"] == 25.0
    none = m[201]
    assert none["serial_units"] == 0 and none["margin_pct"] is None and none["calibrated_cost_inr"] == 0.0
    assert all(r["revenue_basis"].startswith("REAL") and r["cost_basis"].startswith("CALIBRATED") for r in m.values())


def test_cost_calibration(dataset):
    rows = _by(dataset["sim_cost_calibration"], "product_code")
    assert set(rows) == {"FG00849", "FG01241"} and demo.COST_SHARE_OF_PRICE == 0.70
    big, small = rows["FG00849"], rows["FG01241"]
    assert (big["invoiced_units"], big["avg_real_price_inr"], big["costed_units"], big["costed_avg_price_inr"],
            big["simulated_cost_per_unit_inr"], big["calibration_factor"], big["calibrated_cost_per_unit_inr"]) == \
        (5.0, 30000.0, 3, 30000.0, 21000.0, 1.0, 21000.0)
    assert (small["avg_real_price_inr"], small["calibration_factor"], small["calibrated_cost_per_unit_inr"]) == \
        (12000.0, 0.933333, 8400.0)
    assert all(r["target_share"] == 0.70 and r["calibrated_on"] == STOCK_DATE for r in rows.values())
    for code, row in rows.items():   # calibrated cost = 70 % of the revenue of the costed units
        lines = [m for m in dataset["sim_order_margins"] if m["product_code"] == code]
        share = sum(m["calibrated_cost_inr"] for m in lines) / sum(m["covered_revenue_inr"] for m in lines)
        assert abs(share - 0.70) < 0.0001


def test_a_pump_without_a_costed_unit_has_no_factor(inputs):
    for s in inputs["serials"]:
        if s["item_code"] == "FG01241":
            s.update(status="Held", released_at=None)
    tables = demo.build(inputs)
    row = _by(tables["sim_cost_calibration"], "product_code")["FG01241"]
    assert row["calibration_factor"] is None and row["costed_units"] == 0 and "released serial" in row["note"]
    assert all(m["calibration_factor"] is None and m["calibrated_cost_inr"] == 0.0
               for m in tables["sim_order_margins"] if m["product_code"] == "FG01241")
    assert demo.verify(tables, inputs) == []


def test_one_complete_example_through_the_chain(dataset, inputs):
    ex = demo.examples(dataset, inputs)
    assert ex["invoice_line"]["invoice_line_id"] == 202 and ex["serial"]["serial_no"] == "SN-TP-0001-001"
    assert ex["osp"]["osp_no"] == "OSP-00001" and ex["motor_po_line"]["po_no"] == "PO-SUP-00001"
    assert ex["machined"]["order_no"] == "PO-TP-0001-CS" and ex["tree"]["raw_lots"] == ["LOT-RM0011-001"]
    text_ = "\n".join(demo.example_lines(ex))
    for words in ("real SO 1", "MBOM-FG00849-A", "PO-TP-0001-CS", "GRN-00001", "OSP-00001 Stress relieving",
                  "SN-TP-0001-001", "SHP-00002", "INV/2", "SIMULATED"):
        assert words in text_


def test_real_data_checks(inputs):
    real = demo.real_data_checks(inputs)
    assert real == {"sale_lines": 5, "linked_to_so_line": 5, "so_lines_over_invoiced": 0, "credit_notes": 4,
                    "credit_notes_with_original": 4}


def test_assumptions_are_listed_and_unverified():
    ids = [a["id"] for a in demo.ASSUMPTIONS]
    assert ids == [f"OTS-{n:02d}" for n in range(1, len(ids) + 1)] and len(ids) >= 10
    assert all(a["approval_status"] == "Unverified" and a["statement"] and a["source"] and a["area"]
               for a in demo.ASSUMPTIONS)


def test_table_definitions_for_the_documentation():
    definitions = demo.table_definitions()
    assert [d["name"] for d in definitions] == [t.name for t in demo.TABLES]
    for d in definitions:
        names = [c[0] for c in d["columns"]]
        assert d["event_time"] in names and "synthetic" in names and "source" in names
        assert d["comment"].startswith("SYNTHETIC") or "SYNTHETIC" in d["comment"]
        assert all(c[2] for c in d["columns"])


# ---------- writing ----------

class _Conn:
    def __init__(self, database):
        self.database, self.statements = database, []

    def execute(self, statement):
        self.statements.append(str(statement))
        return type("R", (), {"scalar": lambda s: self.database if "DATABASE()" in str(statement) else 1})()

    def exec_driver_sql(self, statement, data):
        self.statements.append(statement)

    @property
    def connection(self):
        conn = self
        return type("Raw", (), {"cursor": lambda s: type("C", (), {
            "execute": lambda c, sql: conn.statements.append(sql), "close": lambda c: None})()})()


class _Engine:
    def __init__(self, database="ss_gold"):
        self.conn = _Conn(database)
        self.disposed = False

    def begin(self):
        engine = self
        return type("Tx", (), {"__enter__": lambda s: engine.conn, "__exit__": lambda s, *a: False})()

    def dispose(self):
        self.disposed = True


def test_only_its_own_sim_tables_inside_ss_gold(dataset):
    names = [t.name for t in demo.TABLES]
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == len(names) == 11
    assert not set(names) & (_known_tables() - REAL_TABLES) and not set(names) & set(demo.READS)
    engine = _Engine()
    counts = demo.write_tables(dataset, engine)
    assert set(counts) == set(names)
    changed = [s for s in engine.conn.statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT"))]
    targets = [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO) `ss_gold`\.`(\w+)`", s) for s in changed]
    assert all(targets) and {t.group(1) for t in targets} == set(names)
    with pytest.raises(db.WriteRefused):
        demo.write_tables(dataset, _Engine("mi_app"))


def test_dry_run_writes_nothing_and_a_failed_check_stops_the_run(monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(demo, "gold_engine", lambda: engine)
    monkeypatch.setattr(demo, "read_inputs", lambda e: _inputs())
    monkeypatch.setattr(demo, "write_tables", lambda *a: pytest.fail("a dry run must not write"))
    said = []
    demo.run(dry_run=True, out=said.append)
    text_ = "\n".join(said)
    assert "rules 0-9 hold" in text_ and "nothing written" in text_ and engine.disposed
    assert "example (FG00849" in text_ and "shipments: 5" in text_
    monkeypatch.setattr(demo, "verify", lambda *a: ["rule 4: serial SN-TP-0001-001 allocated twice"])
    said.clear()
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    assert any("rule 4" in line for line in said)
