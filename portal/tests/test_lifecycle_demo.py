"""Customer lifecycle (17-Dec): the SYNTHETIC RFQs, payments, warranty terms, service tickets and warranty claims of
ml/lifecycle_demo.py.

- the generated data meets every rule of verify() (docs_design/lifecycle_model.md, section 5), and each rule's check
  finds a deliberately broken row
- the same rows on every run (fixed seed), whatever the order of the inputs
- RFQs: exactly one 'Won' line per real SO line (same customer, sales person, product, qty, price), the win rate,
  'Open' only near the newest order date, cost basis by the rule
- payments: one per real invoice, the terms rule, advance payments, outstanding only as of the as-of date
- tickets only on delivered pumps, after delivery; in_warranty by the terms; claims only from in-warranty fault
  tickets, with an item of the pump's as-built or pump head
- only its own sim_* tables inside ss_gold; --dry-run writes nothing; a failed check writes nothing

Small fake inputs (made up here). No MySQL. Run with:
    python -m pytest -q portal/tests/test_lifecycle_demo.py
"""
import copy
import datetime
import random
import re

import pytest

from ml import db, lifecycle_demo as demo

D = datetime.date
DT = datetime.datetime
TODAY = D(2026, 12, 17)
AS_OF = D(2026, 10, 31)
PRODUCTS = [(1, "FG00849", "Trochoid pumps", 24000.0), (2, "FG01241", "Trochoid pumps", 12000.0),
            (3, "CP00010", "Coolant pumps", 8000.0), (4, "GC00020", "GCI", 3000.0), (5, "GC00021", "GCI", 3500.0)]
TERMS = ["Net-45", "Net-30", "100% ADVANCE", "Immediate Against Supply", "Net-60", None]


def _so_lines():
    rows, line_id = [], 1000
    rng = random.Random(3)
    day = D(2024, 4, 3)
    for so in range(1, 61):
        customer, person = 100 + so % 7, 1 + so % 4
        terms = TERMS[so % len(TERMS)]
        for _ in range(1 + so % 3):
            pid, code, cat, price = PRODUCTS[rng.randrange(len(PRODUCTS))]
            line_id += 1
            rows.append({"sales_order_line_id": line_id, "so_number": so, "order_date": day, "customer_id": customer,
                         "product_id": pid, "product_code": code, "category": cat, "sales_person_id": person,
                         "quantity": float(1 + rng.randrange(5)), "unit_price": price * rng.uniform(0.9, 1.1),
                         "payment_terms": terms, "status": "Closed"})
            rows[-1]["unit_price"] = round(rows[-1]["unit_price"], 2)
        day += datetime.timedelta(days=15)
    return rows


def _inputs():
    so_lines = _so_lines()
    first_fg = next(s for s in so_lines if s["product_code"] == "FG00849")
    covered = [{"so_number": first_fg["so_number"], "so_date": first_fg["order_date"], "product_code": "FG00849",
                "calibrated_cost_inr": 33600.0, "serial_units": 2}]
    invoices = []
    for i, so in enumerate(sorted({(s["so_number"], s["order_date"], s["customer_id"]) for s in so_lines})):
        if i % 5 == 4:          # not every order is invoiced
            continue
        number, day, customer = so
        invoices.append({"invoice_number": f"INV/{number}", "invoice_date": day + datetime.timedelta(days=5),
                         "customer_id": customer, "so_number": number, "so_date": day,
                         "amount_inr": 10000.0 + 1000 * number, "lines": 1})
    invoices.append({"invoice_number": "INV/X", "invoice_date": D(2026, 1, 5), "customer_id": 999, "so_number": 999,
                     "so_date": D(2026, 1, 1), "amount_inr": 5000.0, "lines": 2})     # its order is not found
    allocations, as_built, head_parts = [], [], []
    start = DT(2024, 4, 20, 15, 0)
    for n in range(940):
        code = "FG00849" if n % 3 else "FG01241"
        serial = f"SN-TP-{n // 10 + 1:04d}-{n % 10 + 1:03d}"
        delivered = start + datetime.timedelta(days=n)       # 20-Apr-2024 ... after the as-of date (in transit)
        status = "Delivered" if delivered.date() <= AS_OF else "In transit"
        allocations.append({"serial_no": serial, "order_no": f"PO-TP-{n // 10 + 1:04d}", "product_code": code,
                            "customer_id": 100 + n % 7, "shipment_no": f"SHP-{n // 2 + 1:05d}",
                            "invoice_number": f"INV/{(n // 2) % 60 + 1}", "shipment_status": status,
                            "delivered_at": delivered if status == "Delivered" else None})
        head = f"FL-TP-{n // 10 + 1:04d}-SA"
        as_built += [{"serial_no": serial, "role": "Motor", "component_item_code": "PP-MOT-0750",
                      "lot_no": f"LOT-PP-MOT-0750-{n // 50 + 1:03d}"},
                     {"serial_no": serial, "role": "Coupling", "component_item_code": "PP-CPL-L",
                      "lot_no": "LOT-PP-CPL-L-001"},
                     {"serial_no": serial, "role": "Pump head", "component_item_code": "SA-TPH-123L", "lot_no": head}]
        if n % 10 == 0:
            head_parts += [{"finished_lot_no": head, "role": "Seal", "item_code": "PP-SEAL-01",
                            "lot_no": f"LOT-PP-SEAL-01-{n // 10 + 1:03d}"},
                           {"finished_lot_no": head, "role": "Bearing", "item_code": "PP-BRG-01",
                            "lot_no": "LOT-PP-BRG-01-001"},
                           {"finished_lot_no": head, "role": "Bearing", "item_code": "PP-BRG-01",
                            "lot_no": "LOT-PP-BRG-01-002"},
                           {"finished_lot_no": head, "role": "Rotor set", "item_code": "MC-TPRT-RM0008",
                            "lot_no": f"FL-TP-{n // 10 + 1:04d}-RT"}]
    returns = [{"return_id": "RET-00001", "serial_no": "SN-TP-0003-002", "note_date": D(2024, 9, 1),
                "customer_id": 100 + 21 % 7},
               {"return_id": "RET-00002", "serial_no": None, "note_date": D(2024, 9, 2), "customer_id": 101}]
    families = [{"family_code": "TP", "family_name": "Trochoid pump", "product_category": "Trochoid pumps"},
                {"family_code": "CP", "family_name": "Coolant pump", "product_category": "Coolant pumps"},
                {"family_code": "HM", "family_name": "Hydraulic motor", "product_category": "Hydraulic motors"}]
    items = {"PP-MOT-0750", "PP-CPL-L", "SA-TPH-123L", "PP-SEAL-01", "PP-BRG-01", "MC-TPRT-RM0008"}
    return {"so_lines": so_lines, "covered": covered, "invoices": invoices, "allocations": allocations,
            "returns": returns, "as_built": as_built, "pump_head_parts": head_parts, "families": families,
            "product_family": {"FG00849": "TP", "FG01241": "TP", "CP00010": "CP"},
            "unit_costs": {"FG00849": 16800.0}, "items": items, "today": TODAY, "data_start": D(2024, 4, 1),
            "data_end": max(s["order_date"] for s in so_lines), "as_of": AS_OF}


@pytest.fixture
def inputs():
    return _inputs()


@pytest.fixture
def dataset(inputs):
    return demo.build(inputs)


def _first(rows, **match):
    return next(r for r in rows if all(r[k] == v for k, v in match.items()))


# ---------- the rules ----------

def test_every_rule_holds_on_the_generated_data(dataset, inputs):
    assert demo.verify(dataset, inputs) == []
    assert all(len(dataset[t.name]) for t in demo.TABLES)
    statuses = {r["status"] for r in dataset["sim_rfqs"]}
    assert {"Won", "Lost", "No quote"} <= statuses
    decisions = {c["decision"] for c in dataset["sim_warranty_claims"]}
    assert {"Accepted", "Rejected"} <= decisions


def _break_synthetic(t, i):
    t["sim_rfqs"][0]["synthetic"] = "N"


def _break_missing_won(t, i):
    t["sim_rfqs"].remove(_first(t["sim_rfqs"], status="Won"))


def _break_won_price(t, i):
    _first(t["sim_rfqs"], status="Won")["quoted_unit_price_inr"] += 10


def _break_enquiry(t, i):
    for r in t["sim_rfqs"]:
        if r["rfq_no"] == _first(t["sim_rfqs"], status="Won")["rfq_no"]:
            r["enquiry_date"] -= datetime.timedelta(days=60)


def _break_lost_reason(t, i):
    _first(t["sim_rfqs"], status="Won")["lost_reason"] = "Price"


def _break_open(t, i):
    r = _first(t["sim_rfqs"], status="Lost")
    r.update(status="Open", decision_date=None, lost_reason=None)


def _break_cost(t, i):
    _first(t["sim_rfqs"], cost_basis="Simulated order cost")["cost_basis"] = "Assumed margin by category"


def _break_margin(t, i):
    _first(t["sim_rfqs"], status="Lost")["quoted_margin_pct"] += 3


def _break_payment_amount(t, i):
    t["sim_customer_payments"][0]["invoice_amount_inr"] += 100


def _break_payment_missing(t, i):
    t["sim_customer_payments"].pop()


def _break_due(t, i):
    p = _first(t["sim_customer_payments"], payment_terms="Net-45")
    p["due_date"] += datetime.timedelta(days=5)


def _break_payment_status(t, i):
    _first(t["sim_customer_payments"], status="Paid late")["status"] = "Paid on time"


def _break_terms(t, i):
    t["sim_warranty_terms"] = [r for r in t["sim_warranty_terms"] if r["family_code"] != "TP"]


def _break_ticket_serial(t, i):
    t["sim_service_tickets"][0]["serial_no"] = "SN-TP-0094-006"        # in transit, never delivered


def _break_ticket_time(t, i):
    tk = t["sim_service_tickets"][0]
    a = next(a for a in i["allocations"] if a["serial_no"] == tk["serial_no"])
    tk["opened_at"] = a["delivered_at"] - datetime.timedelta(hours=3)


def _break_in_warranty(t, i):
    tk = _first(t["sim_service_tickets"], in_warranty="N")
    tk["in_warranty"] = "Y"


def _break_claim_out_of_warranty(t, i):
    c = t["sim_warranty_claims"][0]
    _first(t["sim_service_tickets"], ticket_no=c["ticket_no"])["category"] = "Spare parts request"


def _break_claim_date(t, i):
    c = t["sim_warranty_claims"][0]
    tk = _first(t["sim_service_tickets"], ticket_no=c["ticket_no"])
    c["claim_date"] = tk["opened_at"].date() - datetime.timedelta(days=2)


def _break_claim_item(t, i):
    t["sim_warranty_claims"][0]["suspected_item_code"] = "PP-NOT-IN-PUMP"


def _break_decision(t, i):
    _first(t["sim_warranty_claims"], decision="Rejected")["reject_reason"] = None


def _break_return(t, i):
    _first(t["sim_warranty_claims"], return_id=None)["return_id"] = "RET-00001"


def _break_future(t, i):
    p = _first(t["sim_customer_payments"], status="Paid on time")
    p["paid_date"] = TODAY + datetime.timedelta(days=3)


@pytest.mark.parametrize("change, rule, words", [
    (_break_synthetic, 0, "not marked synthetic"),
    (_break_missing_won, 1, "have no won RFQ line"),
    (_break_won_price, 1, "won qty / price"),
    (_break_enquiry, 1, "not 3 - 30 days before"),
    (_break_lost_reason, 1, "does not fit status"),
    (_break_open, 1, "more than 60 days"),
    (_break_cost, 1, "cost Assumed margin by category"),
    (_break_margin, 1, "!= (price - cost) / price"),
    (_break_payment_amount, 2, "!= the real invoice"),
    (_break_payment_missing, 2, "payment rows for"),
    (_break_due, 2, "does not follow the terms"),
    (_break_payment_status, 2, "does not fit paid"),
    (_break_terms, 3, "one row per product family"),
    (_break_ticket_serial, 4, "is not a delivered pump"),
    (_break_ticket_time, 4, "not after the delivery"),
    (_break_in_warranty, 4, "but the warranty ends"),
    (_break_claim_out_of_warranty, 5, "out of warranty or without a product fault"),
    (_break_claim_date, 5, "before the ticket"),
    (_break_claim_item, 5, "is not in the pump's as-built"),
    (_break_decision, 5, "does not fit reason"),
    (_break_return, 5, "is not a return of serial"),
    (_break_future, 6, "dates after"),
])
def test_each_check_finds_a_broken_row(dataset, inputs, change, rule, words):
    tables, given = copy.deepcopy(dataset), copy.deepcopy(inputs)
    change(tables, given)
    problems = demo.verify(tables, given)
    assert any(p.startswith(f"rule {rule}:") and words in p for p in problems), problems


def test_the_same_rows_on_every_run_whatever_the_input_order(inputs, dataset):
    shuffled = copy.deepcopy(inputs)
    rng = random.Random(7)
    for key in ("so_lines", "covered", "invoices", "allocations", "returns", "as_built", "pump_head_parts",
                "families"):
        rng.shuffle(shuffled[key])
    again = demo.build(shuffled)
    for table in demo.TABLES:
        assert again[table.name] == dataset[table.name], table.name


# ---------- RFQs ----------

def test_one_won_rfq_line_per_real_so_line(dataset, inputs):
    won = [r for r in dataset["sim_rfqs"] if r["status"] == "Won"]
    assert sorted(r["sales_order_line_id"] for r in won) == sorted(s["sales_order_line_id"] for s in inputs["so_lines"])
    by_line = {s["sales_order_line_id"]: s for s in inputs["so_lines"]}
    for r in won:
        s = by_line[r["sales_order_line_id"]]
        assert (r["customer_id"], r["sales_person_id"], r["product_id"], r["qty"], r["quoted_unit_price_inr"]) == \
            (s["customer_id"], s["sales_person_id"], s["product_id"], s["quantity"], s["unit_price"])
        assert r["decision_date"] == s["order_date"] and 3 <= (s["order_date"] - r["enquiry_date"]).days <= 30
    per_rfq = {}
    for r in won:
        per_rfq.setdefault(r["rfq_no"], set()).add(r["so_number"])
    assert all(len(sos) == 1 for sos in per_rfq.values())
    assert len(per_rfq) == len({s["so_number"] for s in inputs["so_lines"]})
    assert all(re.fullmatch(r"RFQ-\d{4}-\d{6}", r["rfq_no"]) for r in dataset["sim_rfqs"])


def test_win_rate_and_open_enquiries(dataset, inputs):
    rate = demo.win_rate(dataset["sim_rfqs"])
    assert 25 < rate < 50
    for r in dataset["sim_rfqs"]:
        if r["status"] == "Open":
            assert (inputs["data_end"] - r["enquiry_date"]).days <= 60 and r["decision_date"] is None
        if r["status"] == "No quote":
            assert r["quote_no"] is None and r["quoted_unit_price_inr"] is None
        if r["status"] != "Won":
            assert r["sales_order_line_id"] is None
    assert 0.22 <= demo.win_rate_target("GCI", 3) <= 0.60


def test_cost_basis_simulated_where_covered(dataset, inputs):
    covered = _first(dataset["sim_rfqs"], cost_basis="Simulated order cost")
    assert covered["estimated_unit_cost_inr"] == 16800.0 and covered["product_code"] == "FG00849"
    assumed = [r for r in dataset["sim_rfqs"] if r["cost_basis"] == "Assumed margin by category"]
    assert assumed and all(r["estimated_unit_cost_inr"] > 0 for r in assumed)


# ---------- payments ----------

def test_terms_days():
    assert demo.terms_days("Net-45") == 45 and demo.terms_days("Net 60") == 60
    assert demo.terms_days("100% ADVANCE") == 0 and demo.terms_days("Immediate Against Supply") == 0
    assert demo.terms_days(None) == 30 and demo.terms_days("as agreed") == 30


def test_payments(dataset, inputs):
    pays = {p["invoice_number"]: p for p in dataset["sim_customer_payments"]}
    assert set(pays) == {i["invoice_number"] for i in inputs["invoices"]}
    assert pays["INV/X"]["payment_terms"] is None and pays["INV/X"]["terms_days"] == 30
    for p in pays.values():
        if p["payment_terms"] == "100% ADVANCE":
            assert p["status"] == "Paid on time" and p["paid_date"] <= p["invoice_date"]
        if p["paid_date"] is not None:
            assert p["paid_date"] <= AS_OF
    assert {p["status"] for p in pays.values()} >= {"Paid on time", "Paid late"}


# ---------- service and warranty ----------

def test_tickets_and_claims(dataset, inputs):
    tickets, claims = dataset["sim_service_tickets"], dataset["sim_warranty_claims"]
    delivered = {a["serial_no"]: a for a in demo.delivered_serials(inputs["allocations"], AS_OF)}
    share = len({t["serial_no"] for t in tickets}) / len(delivered)
    assert 0.02 < share < 0.12
    for t in tickets:
        assert t["serial_no"] in delivered and t["opened_at"] > delivered[t["serial_no"]]["delivered_at"]
        end = demo.add_months(delivered[t["serial_no"]]["delivered_at"].date(), 18)
        assert t["in_warranty"] == ("Y" if t["opened_at"].date() <= end else "N")
    by_ticket = {t["ticket_no"]: t for t in tickets}
    for c in claims:
        t = by_ticket[c["ticket_no"]]
        assert t["claim_no"] == c["claim_no"] and t["in_warranty"] == "Y" and t["category"] in demo.FAULTS
    seal = [c for c in claims if c["suspected_item_code"] == "PP-SEAL-01"]
    bearing = [c for c in claims if c["suspected_item_code"] == "PP-BRG-01"]
    assert all(c["suspected_lot_no"] for c in seal) and all(c["suspected_lot_no"] is None for c in bearing)
    returned = [c for c in claims if c["serial_no"] == "SN-TP-0003-002"]
    assert all(c["return_id"] == "RET-00001" for c in returned)


def test_warranty_terms(dataset):
    terms = {t["family_code"]: t for t in dataset["sim_warranty_terms"]}
    assert terms["TP"]["warranty_months"] == 18 and terms["CP"]["warranty_months"] == 12
    assert all(t["starts_from"] == "Delivery date" for t in terms.values())


def test_add_months():
    assert demo.add_months(D(2024, 8, 31), 18) == D(2026, 2, 28)
    assert demo.add_months(D(2024, 1, 15), 12) == D(2025, 1, 15)


def test_one_example_from_rfq_to_claim(dataset, inputs):
    ex = demo.example(dataset, inputs)
    assert ex is not None and ex["claim"]["product_code"] == "FG00849"
    text_ = "\n".join(demo.example_lines(ex))
    assert ex["claim"]["claim_no"] in text_ and ex["ticket"]["ticket_no"] in text_


# ---------- tables and documentation ----------

def test_table_definitions_for_the_documentation():
    definitions = demo.table_definitions()
    assert [d["name"] for d in definitions] == ["sim_rfqs", "sim_customer_payments", "sim_warranty_terms",
                                                "sim_service_tickets", "sim_warranty_claims", "sim_service_visits"]
    for d in definitions:
        names = [c[0] for c in d["columns"]]
        assert d["event_time"] is None or d["event_time"] in names
        assert "synthetic" in names and "source" in names and "SYNTHETIC" in d["comment"]
        assert all(c[2] for c in d["columns"])


def test_the_docs_describe_every_lifecycle_table():
    from pathlib import Path

    from portal.lc.docs import load_docs
    chunks = load_docs(Path(__file__).resolve().parents[2] / "docs")
    for table in demo.table_definitions():
        found = [c["text"] for c in chunks if c["kind"] == "table" and c["heading"].startswith(table["name"] + " - ")]
        assert found, table["name"]
        for column, _type, _comment in table["columns"]:
            assert f"`{column}`" in found[0], (table["name"], column)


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
    assert all(name.startswith("sim_") for name in names) and len(set(names)) == 5
    assert not set(names) & set(demo.READS) and "sim_field_feedback" not in names
    assert "sim_returns_warranty" not in names
    engine = _Engine()
    counts = demo.write_tables(dataset, engine)
    assert set(counts) == set(names)
    changed = [s for s in engine.conn.statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT"))]
    targets = [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO) `ss_gold`\.`(\w+)`", s) for s in changed]
    assert all(targets) and {t.group(1) for t in targets} == set(names)
    create = next(s for s in changed if "CREATE TABLE `ss_gold`.`sim_rfqs`" in s)
    assert "KEY `ix_sim_rfqs_customer_id`" in create and "KEY `ix_sim_rfqs_sales_order_line_id`" in create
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
    assert "rules 0-6 hold" in text_ and "nothing written" in text_ and engine.disposed
    assert "rule 7 holds" in text_ and "sim_service_visits" in text_ and not engine.conn.statements
    assert "example (FG00849" in text_ and "win rate" in text_
    monkeypatch.setattr(demo, "verify", lambda *a: ["rule 1: 3 real SO lines have no won RFQ line"])
    said.clear()
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    assert any("rule 1" in line for line in said)


def test_the_suspect_of_every_family():
    """18-Dec: the subassembly of each family, a part built right into the unit, a unit without motor or coupling."""
    rng = random.Random(1)
    heads = {("FL-CP-0001-SA", "Seal"): {"CP-SEA-01": {"LOT-SEA-1"}}}
    built = {"SN-CP-0001-001": {"Pump end": ("CP-PE-01", "FL-CP-0001-SA"), "Motor": ("CP-MOT", "LOT-MOT-1")},
             "SN-HM-0001-001": {"Rotating group": ("HM-RG-01", "FL-HM-0001-SA"), "Seal": ("HM-SEA", "LOT-SEA-9")},
             "SN-YP-0001-001": {"Bearing": ("YP-BRG", "LOT-BRG-3")}}
    assert demo._suspect(rng, "Leak", "SN-CP-0001-001", built, heads) == \
        ("Shaft seal leak", "Seal", "CP-SEA-01", "LOT-SEA-1")
    assert demo._suspect(rng, "Leak", "SN-HM-0001-001", built, heads) == \
        ("Shaft seal leak", "Seal", "HM-SEA", "LOT-SEA-9")
    assert demo._suspect(rng, "Low flow", "SN-HM-0001-001", built, heads) == \
        ("Rotor set wear (low flow)", "Rotating group", "HM-RG-01", "FL-HM-0001-SA")
    assert demo._suspect(rng, "Motor trip", "SN-HM-0001-001", built, heads) is None
    assert demo._suspect(rng, "Leak", "SN-YP-0001-001", built, heads) is None
    terms = {f: demo.WARRANTY_MONTHS[f] for f in ("TP", "GC", "PP", "CP", "HM", "CU", "YP")}
    assert terms == {"TP": 18, "GC": 18, "PP": 18, "CP": 12, "HM": 12, "CU": 12, "YP": 6}


# ---------- after-sale visits (18-Dec) ----------

@pytest.fixture
def visits(inputs, dataset):
    return demo.build_visits(inputs, dataset)


def _with_visits(dataset, visits):
    return {**dataset, demo.VISITS_TABLE.name: visits}


def test_every_visit_rule_holds(dataset, inputs, visits):
    assert demo.verify(_with_visits(dataset, visits), inputs) == []
    kinds = {(v["visit_type"], v["status"]) for v in visits}
    assert {("Installation and commissioning", "Done"), ("Preventive maintenance", "Done"),
            ("Preventive maintenance", "Scheduled"), ("Warranty inspection", "Done"),
            ("Complaint visit", "Done")} <= kinds
    assert all(v["synthetic"] == "Y" and v["source"] for v in visits)
    assert [v["visit_no"] for v in visits] == [f"SV-{n:07d}" for n in range(1, len(visits) + 1)]


def test_every_delivered_unit_has_a_visit_and_units_in_transit_none(inputs, visits):
    delivered = {a["serial_no"]: a for a in inputs["allocations"] if a["delivered_at"] is not None}
    in_transit = {a["serial_no"] for a in inputs["allocations"] if a["delivered_at"] is None}
    assert in_transit and not in_transit & {v["serial_no"] for v in visits}
    installs = [v for v in visits if v["visit_type"] == "Installation and commissioning"]
    assert sorted(v["serial_no"] for v in installs) == sorted(delivered)
    for v in installs:
        assert 1 <= (v["visit_date"] - delivered[v["serial_no"]]["delivered_at"].date()).days <= 10
        assert v["status"] == ("Done" if v["visit_date"] <= AS_OF else "Scheduled")
    assert any(v["status"] == "Scheduled" for v in installs)        # delivered just before the data end


def test_maintenance_every_6_months_and_the_next_one_scheduled(inputs, visits):
    by_serial = {}
    for v in visits:
        by_serial.setdefault(v["serial_no"], []).append(v)
    for serial, rows in by_serial.items():
        install = rows[0]
        assert install["visit_type"] == "Installation and commissioning" or install["visit_type"] == "Complaint visit"
        pm = [v for v in rows if v["visit_type"] == "Preventive maintenance"]
        scheduled = [v for v in pm if v["status"] == "Scheduled"]
        if any(v["visit_type"] == "Installation and commissioning" and v["status"] == "Done" for v in rows):
            assert len(scheduled) == 1 and scheduled[0]["visit_date"] > AS_OF
            assert all(v["visit_date"] <= AS_OF for v in pm if v["status"] == "Done")
        for v in rows:
            if v["status"] == "Done":
                assert v["visit_date"] <= AS_OF and v["result"] in demo.VISIT_RESULTS and v["running_hours"] >= 0
            else:
                assert v["visit_date"] > AS_OF and v["result"] is None and v["running_hours"] is None
            assert v["next_due_date"] is None or v["next_due_date"] > v["visit_date"]


def test_warranty_inspection_before_an_ended_warranty(inputs, visits):
    delivered = {a["serial_no"]: a for a in inputs["allocations"] if a["delivered_at"] is not None}
    checks = [v for v in visits if v["visit_type"] == "Warranty inspection"]
    assert checks
    for v in checks:
        end = demo.add_months(delivered[v["serial_no"]]["delivered_at"].date(), 18)       # TP: 18 months
        assert end <= AS_OF and 7 <= (end - v["visit_date"]).days <= 21 and v["in_warranty"] == "Y"
    ended = {s for s, a in delivered.items() if demo.add_months(a["delivered_at"].date(), 18) <= AS_OF}
    assert {v["serial_no"] for v in checks} == ended


def test_one_complaint_visit_per_ticket_with_a_visit(dataset, visits):
    tickets = {t["ticket_no"]: t for t in dataset["sim_service_tickets"] if t["visit_required"] == "Y"}
    complaints = [v for v in visits if v["visit_type"] == "Complaint visit"]
    assert sorted(v["ticket_no"] for v in complaints) == sorted(tickets)
    for v in complaints:
        t = tickets[v["ticket_no"]]
        assert v["serial_no"] == t["serial_no"]
        if t["visit_date"] is not None:
            assert v["status"] == "Done" and v["visit_date"] == t["visit_date"]
        else:
            assert v["status"] == "Scheduled" and v["visit_date"] > AS_OF
    assert all(v["ticket_no"] is None for v in visits if v["visit_type"] != "Complaint visit")


def test_routine_results_are_mostly_ok(visits):
    done = [v for v in visits if v["status"] == "Done" and v["visit_type"] != "Complaint visit"]
    ok = sum(1 for v in done if v["result"] == "OK") / len(done)
    assert 0.78 < ok < 0.92
    assert {v["result"] for v in done} == {"OK", "Adjusted", "Part replaced"}
    assert all(re.fullmatch(r"Service engineer \d{2}", v["engineer"]) for v in visits)


def test_spare_parts_get_only_the_fitment_check(inputs, dataset):
    given = copy.deepcopy(inputs)
    given["families"].append({"family_code": "YP", "family_name": "Spare part", "product_category": "YTH-PARTS"})
    given["product_family"]["FG01241"] = "YP"
    tables = demo.build(given)
    rows = demo.build_visits(given, tables)
    spare = [v for v in rows if v["product_code"] == "FG01241"]
    assert spare and {v["visit_type"] for v in spare} <= {"Installation and commissioning", "Complaint visit"}
    assert all(v["next_due_date"] is None for v in spare)
    assert demo.verify(_with_visits(tables, rows), given) == []


def test_the_same_visits_whatever_the_input_order_and_chunk_size(inputs, dataset, visits):
    shuffled = copy.deepcopy(inputs)
    random.Random(5).shuffle(shuffled["allocations"])
    again = demo.build(shuffled)
    assert demo.build_visits(shuffled, again) == visits
    chunks = list(demo.iter_visit_chunks(inputs, dataset, chunk=100))
    assert len(chunks) > 3 and [r for c in chunks for r in c] == visits


def _v_before_delivery(t, i):
    v = _first(t["sim_service_visits"], visit_type="Preventive maintenance", status="Done")
    a = next(a for a in i["allocations"] if a["serial_no"] == v["serial_no"])
    v["visit_date"] = a["delivered_at"].date()


def _v_done_after_end(t, i):
    _first(t["sim_service_visits"], status="Scheduled", visit_type="Preventive maintenance").update(
        status="Done", result="OK", running_hours=10.0)


def _v_scheduled_before_end(t, i):
    _first(t["sim_service_visits"], status="Done", visit_type="Preventive maintenance").update(
        status="Scheduled", result=None, running_hours=None)


def _v_unit_without_visit(t, i):
    serial = t["sim_service_visits"][0]["serial_no"]
    t["sim_service_visits"] = [v for v in t["sim_service_visits"] if v["serial_no"] != serial]


def _v_in_transit(t, i):
    t["sim_service_visits"][0]["serial_no"] = "SN-TP-0094-006"


def _v_complaint_date(t, i):
    _first(t["sim_service_visits"], visit_type="Complaint visit", status="Done")["visit_date"] += \
        datetime.timedelta(days=1)


def _v_complaint_missing(t, i):
    v = _first(t["sim_service_visits"], visit_type="Complaint visit")
    t["sim_service_visits"].remove(v)


def _v_duplicate_key(t, i):
    t["sim_service_visits"][1]["visit_no"] = t["sim_service_visits"][0]["visit_no"]


def _v_synthetic(t, i):
    t["sim_service_visits"][0]["synthetic"] = "N"


def _v_in_warranty(t, i):
    v = _first(t["sim_service_visits"], in_warranty="N")
    v["in_warranty"] = "Y"


def _v_two_installs(t, i):
    v = _first(t["sim_service_visits"], visit_type="Preventive maintenance", status="Done")
    v["visit_type"] = "Installation and commissioning"


@pytest.mark.parametrize("change, rule, words", [
    (_v_before_delivery, 7, "is not after the delivery"),
    (_v_done_after_end, 7, "a Done visit on"),
    (_v_scheduled_before_end, 7, "a Scheduled visit on"),
    (_v_unit_without_visit, 7, "delivered units have no visit"),
    (_v_in_transit, 7, "is not a delivered unit"),
    (_v_complaint_date, 7, "!= the ticket's visit"),
    (_v_complaint_missing, 7, "have no complaint visit"),
    (_v_duplicate_key, 0, "duplicate or unordered key"),
    (_v_synthetic, 0, "not marked synthetic"),
    (_v_in_warranty, 7, "but the warranty ends"),
    (_v_two_installs, 7, "more than one installation visit"),
])
def test_each_visit_check_finds_a_broken_row(dataset, inputs, visits, change, rule, words):
    tables, given = copy.deepcopy(_with_visits(dataset, visits)), copy.deepcopy(inputs)
    change(tables, given)
    problems = demo.verify(tables, given)
    assert any(p.startswith(f"rule {rule}:") and words in p for p in problems), problems


def test_the_visit_indexes_are_declared():
    from ml import order_to_sale_demo
    names = [name for name, _ in demo.VISITS_TABLE.index_defs()]
    assert names == ["ix_sim_service_visits_serial_no", "ix_sim_service_visits_shipment_no",
                     "ix_sim_service_visits_customer_id", "ix_sim_service_visits_product_code"]
    create = demo.VISITS_TABLE.create_sql()
    assert all(f"KEY `{n}`" in create for n in names) and "PRIMARY KEY (`visit_no`)" in create
    assert all(comment for _n, _t, comment in demo.VISITS_TABLE.columns)
    allocations = order_to_sale_demo.ALLOCATIONS_TABLE.index_defs()
    assert ("ix_sim_serial_allocations_customer_id", ["customer_id"]) in allocations


def test_visits_are_staged_then_renamed_and_a_problem_drops_the_build(dataset, inputs, monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(demo, "gold_engine", lambda: engine)
    monkeypatch.setattr(demo, "read_inputs", lambda e: _inputs())
    said = []
    demo.run(dry_run=False, out=said.append)
    statements = engine.conn.statements
    changed = [s for s in statements if s.lstrip().upper().startswith(("DROP", "CREATE", "INSERT", "RENAME"))]
    targets = {m.group(1) for s in changed
               for m in [re.match(r"\s*(?:DROP TABLE IF EXISTS|CREATE TABLE|INSERT INTO|RENAME TABLE) "
                                  r"`ss_gold`\.`(\w+)`", s)] if m}
    assert targets == {t.name for t in demo.TABLES} | {"sim_service_visits", "sim_service_visits_build"}
    assert any(s.startswith("RENAME TABLE `ss_gold`.`sim_service_visits_build` TO `ss_gold`.`sim_service_visits`")
               for s in statements)
    build = next(s for s in statements if s.startswith("CREATE TABLE `ss_gold`.`sim_service_visits_build`"))
    assert "KEY `ix_sim_service_visits_serial_no`" in build
    assert "rule 7 holds" in "\n".join(said)
    # a broken visit: the build table is dropped, the live table and the other 5 tables are not touched
    engine2 = _Engine()
    monkeypatch.setattr(demo, "gold_engine", lambda: engine2)
    real_unit_visits = demo._unit_visits
    monkeypatch.setattr(demo, "_unit_visits", lambda a, ctx: [
        {**r, "synthetic": "N"} for r in real_unit_visits(a, ctx)])
    with pytest.raises(SystemExit, match="nothing written"):
        demo.run(dry_run=False, out=said.append)
    names = " ".join(engine2.conn.statements)
    assert "RENAME" not in names and "`sim_rfqs`" not in names
    assert engine2.conn.statements[-1] == "DROP TABLE IF EXISTS `ss_gold`.`sim_service_visits_build`"
