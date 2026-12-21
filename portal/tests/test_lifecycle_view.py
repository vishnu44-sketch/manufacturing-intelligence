"""The Product Lifecycle page (18-Dec): the read-only API of portal/lifecycle.py + lifecycle_api.py.

Fakes only (the real MySQL is never used; the page tests fake the journey reads too): the product, its real sales order lines and invoice
lines, the demo RFQs, the simulated thread summary (lifecycle._thread) and the demo allocations / shipments are given
here.

- the 8 stages always there, in order (RFQ -> To Be Costing -> Order -> Procurement -> Planning -> Production ->
  Shipment -> Delivery), the 5 flow steps; each stage's status and sources; at most 3 KPIs; every KPI / point says
  its source (real / demo / estimated / predicted / unavailable)
- coverage gaps -> "unavailable" with the reason; no stage is marked done without records
- the date rule: a demo shipment dated before its real invoice is a date conflict, never counted as dispatched or
  delivered; a pump built before the order was built for stock (said so)
- a sales order line (line= / so= [fy=]) scope; the search; 400 / 404 / 503; 401 / 405
- 18-Dec (speed): journey reads ONE product (its allocations and only the shipments they name, the sold
  count; an order / serial scope reads its product's records only); a line follows its allocated pumps
- 18-Dec (analysis): every stage / flow step with data carries its Past / Present / Future analysis (the product's
  quarterly numbers, stage_analysis.py - faked with test_stage_analysis.make_facts), the analysed KPI its trend and
  status; unavailable stages and unreadable numbers -> null; no user-visible text says demo / simulated / synthetic

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_view.py -q -p no:cacheprovider
"""
import datetime

import pytest

from portal import journey, lifecycle, production, stage_analysis
from portal.rag import warehouse
from portal.tests.test_stage_analysis import WORDS, demo_words, make_facts, shape_ok
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
SOURCES = set(lifecycle.SOURCES)
PUMP = {"product_id": 1, "product_code": "FG00849", "description": "Trochoid pump PR-123-2C 7.5kW",
        "category": "Trochoid pumps"}
OTHER = {"product_id": 2, "product_code": "FG00002", "description": "Gear pump", "category": "Gear pumps"}


def _line(lid, so, day, qty, status="Closed", product=PUMP, promised=None):
    return {"sales_order_line_id": lid, "so_number": so, "order_date": day, "promised_date": promised or day + datetime.timedelta(days=10),
            "status": status, "quantity": qty, "unit_price": 26000, "total_amount": 26000 * qty,
            "product_id": product["product_id"], "product_code": product["product_code"], "customer_code": "C0014",
            "customer_name": "Customer 14"}


LINES = [_line(11, 5, D(2026, 10, 21), 2), _line(12, 6, D(2026, 11, 2), 1, "Open"),
         _line(13, 7, D(2026, 11, 3), 1, "Canceled")]


def _inv(iid, number, day, qty, so, so_date, kind="INVOICE"):
    return {"invoice_line_id": iid, "invoice_number": number, "invoice_date": day, "document_type": kind,
            "net_quantity": qty if kind == "INVOICE" else -qty, "net_taxable_value": 26000 * qty, "so_number": so,
            "so_date": so_date}


INVOICES = [_inv(900, "INV/1", D(2026, 10, 26), 2, 5, D(2026, 10, 21))]


def _rfq(no, status, line=None, cost=17000, price=26000, enquiry=D(2026, 10, 3)):
    return {"rfq_no": no, "rfq_line_no": 1, "qty": 1, "enquiry_date": enquiry,
            "quote_no": None if status == "No quote" else no.replace("RFQ", "QT"),
            "quote_date": None if status == "No quote" else enquiry + datetime.timedelta(days=2),
            "quoted_unit_price_inr": None if status == "No quote" else price,
            "estimated_unit_cost_inr": None if status == "No quote" else cost,
            "cost_basis": None if status == "No quote" else "Simulated order cost",
            "quoted_margin_pct": None if status == "No quote" else round((price - cost) / price * 100, 2),
            "status": status, "lost_reason": "Price" if status == "Lost" else None, "decision_date": None,
            "so_number": None, "sales_order_line_id": line}


RFQS = [_rfq("RFQ-1", "Won", 11), _rfq("RFQ-2", "Won", 12), _rfq("RFQ-3", "Lost"), _rfq("RFQ-4", "Open"),
        _rfq("RFQ-5", "No quote")]

SUMMARY = {"lots": 4, "raw_lots": 2, "suppliers": 3, "supply_ready": True, "pos": 4, "grns": 4, "iqc": 4, "iqc_ok": 3,
           "osp": 1, "osp_open": 0, "orders": 6, "finished_orders": 1, "open_orders": 0, "planned_qty": 10,
           "judged": 6, "late": 2, "planned_hours": 80.0, "actual_hours": 90.5, "built_before_order": 0,
           "started": 100, "good": 95, "scrap": 5, "rework": 2, "measured": 50, "passed": 49, "ncs": 3, "open_ncs": 0,
           "operations": 20, "work_centres": 5, "serials": 10, "released": 9, "held": 0, "scrapped": 1,
           "reports_ok": 9, "traced": 10, "first_serial": "SN-TP-0001-001"}
BOM = {"ebom": "A", "mbom": "A", "lines": 19, "made": 5, "bought": 14, "material_cost_inr": 1102.5, "qty": 1.0,
       "raw_items": ["RM0011", "RM0008"]}


def _jstage(key, rows=1):
    return {"key": key, "status": "done", "status_text": "ok", "source": "simulated",
            "facts": [{"label": f"{key} fact", "value": "1", "source": "simulated"}],
            "details": [{"label": f"{key} detail", "value": "2", "source": "planned"}],
            "records": {"title": f"{key} records", "columns": [{"key": "a", "label": "A"}],
                        "rows": [{"a": n} for n in range(rows)], "total": rows, "source": "simulated"}}


def thread(summary=None, ready=True, bom=BOM, missing=None):
    if not ready:
        return {"ready": False, "missing": missing or lifecycle.NO_THREAD.format(code="FG00002"), "ctx": None,
                "stages": {}, "kpis": {}, "charts": None, "summary": None, "bom": bom}
    stages = {k: _jstage(k, 30 if k == "released" else 2) for k in
              ("design_bom", "raw_material", "sourcing", "final_assembly", "quality", "released")}
    charts = {"production": {"source": "simulated", "points": [{"month": "2026-10", "good": 9, "scrap": 1}]},
              "cost": {"source": "simulated", "elements": [{"element": "Material per pump", "planned_inr": 10.0,
                                                            "actual_inr": 11.0}]}}
    return {"ready": True, "missing": None, "ctx": None, "stages": stages, "kpis": {}, "charts": charts,
            "summary": {**SUMMARY, **(summary or {})}, "bom": bom}


ALLOC = {"ready": True,
         "rows": [{"allocation_id": "ALC-1", "invoice_line_id": 900, "invoice_number": "INV/1", "serial_no": "SN-1",
                   "qty": 1, "shipment_no": "SHP-1", "product_code": "FG00849"},
                  {"allocation_id": "ALC-2", "invoice_line_id": 900, "invoice_number": "INV/1", "serial_no": None,
                   "qty": 1, "shipment_no": "SHP-1", "product_code": "FG00849"}],
         "shipment": {"SHP-1": {"shipment_no": "SHP-1", "invoice_number": "INV/1", "invoice_date": D(2026, 10, 26),
                                "shipped_at": DT(2026, 10, 27, 14), "delivered_at": DT(2026, 10, 29, 10),
                                "promised_date": D(2026, 10, 31), "on_time": "Y", "days_late": 0,
                                "status": "Delivered"}}}


@pytest.fixture(autouse=True)
def fresh_cache():
    lifecycle.clear_cache()
    yield
    lifecycle.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    """install(...) - the real rows, RFQs, thread and shipments given here; anything else read is an error."""
    def install(products=(PUMP, OTHER), lines=LINES, invoices=INVOICES, rfqs=RFQS, rfq_missing=None,
                threads=None, alloc=ALLOC, analysis=None):
        by_code = {p["product_code"]: p for p in products}
        threads = threads or {}
        seen = []

        def no_sql(*args, **kwargs):
            raise AssertionError("no SQL expected")
        monkeypatch.setattr(warehouse, "run_select_params", no_sql)
        monkeypatch.setattr(lifecycle, "_product", lambda code: by_code.get(code))
        monkeypatch.setattr(lifecycle, "_lines", lambda pid: [r for r in lines if r["product_id"] == pid])
        monkeypatch.setattr(lifecycle, "_line", lambda lid: next((r for r in lines if r["sales_order_line_id"] == lid), None))
        monkeypatch.setattr(lifecycle, "_so_lines", lambda so: [r for r in lines if r["so_number"] == so])
        monkeypatch.setattr(lifecycle, "_invoices", lambda pid: invoices if pid == PUMP["product_id"] else [])
        monkeypatch.setattr(lifecycle, "_rfqs", lambda code: (rfqs if code == "FG00849" else [], rfq_missing))
        monkeypatch.setattr(lifecycle, "_allocations",
                            lambda product: {**alloc, "rows": [a for a in alloc["rows"] if a["product_code"] == product]})

        def fake_thread(code, invoice_line_ids=None, order_day=None):
            seen.append((code, invoice_line_ids, order_day))
            made = threads.get((code, "line" if invoice_line_ids is not None else "product"))
            if made is not None:
                return made
            return thread() if code == "FG00849" else thread(ready=False, bom=None)
        monkeypatch.setattr(lifecycle, "_thread", fake_thread)
        numbers = analysis if analysis is not None else {"FG00849": make_facts()}

        def fake_numbers(code):
            seen.append(("analysis", code))
            return numbers.get(code)
        monkeypatch.setattr(lifecycle, "_analysis_facts", fake_numbers)
        return seen
    return install


def _get(client, **data):
    return api_get(client, "api_lifecycle", data=data)


def _ok(client, **data):
    r = _get(client, **data)
    assert r.status_code == 200, r.json()
    return r.json()


def _stage(body, key):
    return next(s for s in body["stages"] if s["key"] == key)


def _kpi(stage, label):
    return next(k for k in stage["kpis"] if k["label"] == label)


def _shape_ok(body):
    assert [s["key"] for s in body["stages"]] == list(lifecycle.STAGE_KEYS)
    assert [s["title"] for s in body["stages"]] == ["RFQ", "To Be Costing", "Order", "Procurement", "Planning",
                                                     "Production", "Shipment", "Delivery"]
    assert [f["key"] for f in body["flow"]] == list(lifecycle.FLOW_KEYS)
    for s in body["stages"]:
        assert s["status"] in lifecycle.STATUSES
        assert len(s["kpis"]) <= 3
        assert s["sources"] and set(s["sources"]) <= SOURCES
        assert all(k["source"] in SOURCES for k in s["kpis"])
        for f in s["detail"]["facts"]:
            assert f["source"] in SOURCES
        for lst in s["detail"]["lists"]:
            assert lst["source"] in SOURCES and len(lst["rows"]) <= lifecycle.LIST_ROWS
        if s["visual"]:
            assert s["visual"]["kind"] in ("bar", "steps")
            assert all(x["tone"] in lifecycle.TONES for x in s["visual"].get("segments", []))
        if s["status"] == "unavailable":
            assert "unavailable" in s["sources"] and s["note"]
        if s["detail"]["tool"]:
            assert s["detail"]["tool"]["href"] == "/cost"   # the only page link left: the Cost Estimator
    for f in body["flow"]:
        assert set(f["sources"]) <= SOURCES and all(p["source"] in SOURCES for p in f["points"])
    for part in body["stages"] + body["flow"]:
        assert "analysis" in part
        if part["analysis"] is not None:
            shape_ok(part["analysis"])
            assert part.get("status") != "unavailable" and part["sources"] != ["unavailable"]
    assert body["sources"] == lifecycle.SOURCES
    assert demo_words(body) == []                     # 18-Dec: no demo / simulated / synthetic word on the page


# ---------- sign-in, errors ----------

def test_a_stranger_must_sign_in_and_only_get_is_allowed(client, user, fake):
    fake()
    for name in ("api_lifecycle", "api_lifecycle_search"):
        assert api_get(client, name).status_code == 401
    client.force_login(user)
    for name in ("api_lifecycle", "api_lifecycle_search"):
        assert api_post(client, name, {}).status_code == 405


@pytest.mark.parametrize("data", [{}, {"product": "FG 00849"}, {"product": "' OR '1'='1"}, {"line": "x1"},
                                  {"line": "11", "so": "5"}, {"so": "5; DROP"}, {"so": "5", "fy": "24-25"},
                                  {"fy": "2627"}, {"product": "FG00849", "fy": "2627"}])
def test_a_bad_value_is_a_400(client, user, fake, data):
    fake()
    client.force_login(user)
    r = _get(client, **data)
    assert r.status_code == 400
    body = r.json()
    assert body["error"] and body["ready"] is False and len(body["stages"]) == 8


@pytest.mark.parametrize("data", [{"product": "FG99999"}, {"line": "999"}, {"so": "404"}, {"so": "5", "fy": "2425"}])
def test_an_unknown_product_or_order_is_a_404(client, user, fake, data):
    fake()
    client.force_login(user)
    r = _get(client, **data)
    assert r.status_code == 404
    assert r.json()["error"]


def test_mysql_down_is_a_503_with_a_friendly_text(client, user, fake, monkeypatch):
    fake()

    def down(code):
        raise lifecycle.Unavailable(lifecycle.MYSQL_DOWN)
    monkeypatch.setattr(lifecycle, "_product", down)
    client.force_login(user)
    r = _get(client, product="FG00849")
    assert r.status_code == 503
    assert r.json()["error"] == lifecycle.MYSQL_DOWN


def test_journey_unavailable_becomes_ours(monkeypatch):
    def down():
        raise journey.Unavailable("x")
    with pytest.raises(lifecycle.Unavailable):
        lifecycle._call(down)


# ---------- a product with the full demo thread ----------

def test_the_pump_has_8_stages_each_with_its_source(client, user, fake):
    fake()
    client.force_login(user)
    body = _ok(client, product="fg00849")
    _shape_ok(body)
    assert body["scope"]["kind"] == "product" and body["scope"]["coverage"] == "full"
    assert body["scope"]["product_code"] == "FG00849" and body["scope"]["line"] is None
    rfq = _stage(body, "rfq")
    assert rfq["sources"] == ["demo"] and rfq["status"] == "in_progress"      # one RFQ still open
    assert _kpi(rfq, "Win rate")["value"] == "50.0 % of 4 decided"          # 2 won; 'No quote' is decided too
    cost = _stage(body, "costing")
    assert cost["sources"] == ["estimated"] and _kpi(cost, "Quoted margin")["source"] == "estimated"
    assert cost["detail"]["tool"]["href"] == "/cost" and cost["detail"]["chart"]["source"] == "demo"
    order = _stage(body, "order")
    assert order["sources"] == ["real"] and order["status"] == "in_progress"  # line 12 is open
    assert _kpi(order, "Invoiced")["value"] == "2 of 3 units"                 # the canceled line is left out
    proc = _stage(body, "procurement")
    assert proc["sources"] == ["demo"] and proc["status"] == "done"
    assert [s["value"] for s in proc["visual"]["segments"]] == [3, 1]
    plan = _stage(body, "planning")
    assert _kpi(plan, "Finished by the planned date")["value"] == "4 of 6 orders"
    prod = _stage(body, "production")
    assert _kpi(prod, "First-pass yield")["value"] == "93.0 %"
    assert prod["detail"]["chart"]["rows"][0]["label"] == "2026-10"
    ship = _stage(body, "shipment")
    assert set(ship["sources"]) == {"demo", "real"} and ship["status"] == "done"
    deliv = _stage(body, "delivery")
    assert deliv["status"] == "done" and _kpi(deliv, "Invoiced by the promised date")["source"] == "real"
    flow = {f["key"]: f for f in body["flow"]}
    assert [p["key"] for p in flow["bom"]["points"]] == ["design_bom", "manufacturing_bom"]
    assert [p["key"] for p in flow["operations"]["points"]] == ["quality", "scrap"]
    assert [p["key"] for p in flow["finished_goods"]["points"]] == ["as_built", "test_reports"]
    assert [o["line_id"] for o in body["orders"]] == [11, 12, 13]
    assert body["gaps"] == []


def test_every_stage_with_data_has_its_analysis(client, user, fake):
    seen = fake()
    client.force_login(user)
    body = _ok(client, product="FG00849")
    for part in body["stages"] + body["flow"]:
        assert part["analysis"] is not None, part["key"]
    rfq = _stage(body, "rfq")
    assert rfq["analysis"]["past"]["trend"]["metric"] == "Win rate"
    assert rfq["analysis"]["present"]["status"] == "act" and "'Price'" in rfq["analysis"]["future"]["decisions"][0]
    win = _kpi(rfq, "Win rate")
    assert win["trend"] == [p["value"] for p in rfq["analysis"]["past"]["trend"]["points"]]
    assert win["status"] == "act" and "trend" not in _kpi(rfq, "Quoted value")
    assert _kpi(_stage(body, "production"), "First-pass yield")["status"] in stage_analysis.STATUSES
    assert next(f for f in body["flow"] if f["key"] == "operations")["analysis"]["future"]["decisions"][0].startswith(
        "CNC-01")
    assert ("analysis", "FG00849") in seen


def test_an_order_line_shows_its_products_analysis(client, user, fake):
    seen = fake()
    client.force_login(user)
    body = _ok(client, line="11")
    assert _stage(body, "rfq")["analysis"]["past"]["trend"]["metric"] == "Win rate"
    assert ("analysis", "FG00849") in seen


def test_no_analysis_without_data_or_numbers(client, user, fake):
    lines = LINES + [_line(21, 8, D(2026, 9, 1), 3, product=OTHER)]
    fake(lines=lines, analysis={"FG00002": make_facts("FG00002")})
    client.force_login(user)
    body = _ok(client, product="FG00002")
    for part in body["stages"] + body["flow"]:
        if part.get("status") == "unavailable" or part["sources"] == ["unavailable"]:
            assert part["analysis"] is None, part["key"]
    assert _stage(body, "order")["analysis"] is not None                  # its real orders are there
    lifecycle.clear_cache()
    fake(analysis={})                                                     # the numbers can't be read
    body = _ok(client, product="FG00849")
    assert all(part["analysis"] is None for part in body["stages"] + body["flow"])
    assert "trend" not in _kpi(_stage(body, "rfq"), "Win rate")


def test_the_numbers_down_never_break_the_page(monkeypatch):
    def down(code):
        raise stage_analysis.Unavailable("down")
    monkeypatch.setattr(stage_analysis, "read", down)
    assert lifecycle._analysis_facts("FG00849") is None
    monkeypatch.setattr(stage_analysis, "read", lambda code: 1 / 0)
    assert lifecycle._analysis_facts("FG00849") is None


def test_no_demo_word_anywhere(client, user, fake):
    tagged = thread()
    tagged["stages"]["raw_material"]["facts"].append({"label": "Item", "value": "Gear blank (synthetic item)",
                                                      "source": "simulated"})
    tagged["stages"]["sourcing"]["records"]["rows"] = [{"a": "Synthetic Supplier 01 - castings"}]
    fake(threads={("FG00849", "product"): tagged})
    client.force_login(user)
    body = _ok(client, product="FG00849")
    assert demo_words(body) == []
    cost = _stage(body, "costing")
    assert _kpi(cost, "Quoted margin")["source"] == "estimated"                 # kind fields stay
    assert any(f["label"] == "Cost basis: Cost of past production orders" for f in cost["detail"]["facts"])
    raw = next(f for f in body["flow"] if f["key"] == "raw_material")
    assert any(f["value"] == "Gear blank" for f in raw["detail"]["facts"])
    assert _stage(body, "rfq")["sources"] == ["demo"]
    for scope in ({"line": "11"}, {"line": "12"}):
        assert demo_words(_ok(client, **scope)) == []
    lifecycle.clear_cache()
    fake(rfqs=[], rfq_missing=None, alloc={"ready": False, "rows": [], "shipment": {}},
         threads={("FG00849", "product"): thread(ready=False, missing=lifecycle.NO_THREAD.format(code="FG00849"))})
    assert demo_words(_ok(client, product="FG00849")) == []
    assert all(not WORDS.search(t) for t in (*lifecycle.COVERAGE_TEXT.values(), lifecycle.NO_THREAD,
                                                              lifecycle.NO_SHIPMENT, *lifecycle.SOURCES.values()))


def test_detail_lists_are_short(client, user, fake):
    fake()
    client.force_login(user)
    body = _ok(client, product="FG00849")
    released = next(x for x in _stage(body, "production")["detail"]["lists"] if x["title"] == "released records")
    assert len(released["rows"]) == lifecycle.LIST_ROWS and released["total"] == 30


def test_open_nc_and_open_outside_processing_are_never_done(client, user, fake):
    fake(threads={("FG00849", "product"): thread({"open_ncs": 2, "osp_open": 1, "open_orders": 1})})
    client.force_login(user)
    body = _ok(client, product="FG00849")
    assert _stage(body, "production")["status"] == "attention"
    assert _stage(body, "procurement")["status"] == "in_progress"
    assert _stage(body, "planning")["status"] == "in_progress"


# ---------- coverage gaps ----------

def test_a_product_outside_the_coverage_shows_data_unavailable(client, user, fake):
    lines = LINES + [_line(21, 8, D(2026, 9, 1), 3, product=OTHER)]
    fake(lines=lines)
    client.force_login(user)
    body = _ok(client, product="FG00002")
    _shape_ok(body)
    assert body["scope"]["coverage"] == "sales"
    for key in ("rfq", "procurement", "planning", "production", "shipment", "delivery", "costing"):
        s = _stage(body, key)
        assert s["status"] == "unavailable", key
        assert s["visual"] is None
    assert _stage(body, "order")["sources"] == ["real"]
    assert all(f["sources"] == ["unavailable"] for f in body["flow"])
    assert body["gaps"][0] == lifecycle.COVERAGE_TEXT["sales"]
    assert any(g.startswith("Production: ") for g in body["gaps"])


def test_a_bom_only_product_lists_its_raw_materials_but_no_procurement(client, user, fake):
    fake(threads={("FG00849", "product"): thread(ready=False, missing="No production orders.")})
    client.force_login(user)
    body = _ok(client, product="FG00849")
    assert body["scope"]["coverage"] == "bom"
    proc = _stage(body, "procurement")
    assert proc["status"] == "unavailable" and set(proc["sources"]) == {"unavailable", "demo"}
    assert proc["kpis"][0]["label"] == "Raw materials in the BOM"
    assert _stage(body, "costing")["kpis"][-1]["label"] == "BOM standard material cost"
    assert next(f for f in body["flow"] if f["key"] == "bom")["sources"] == ["demo"]


def test_rfqs_not_generated_say_so(client, user, fake):
    fake(rfqs=[], rfq_missing="RFQs are not generated yet.")
    client.force_login(user)
    rfq = _stage(_ok(client, product="FG00849"), "rfq")
    assert rfq["status"] == "unavailable" and rfq["note"] == "RFQs are not generated yet."


def test_no_shipment_records_keep_the_real_invoice_but_no_delivery(client, user, fake):
    fake(alloc={"ready": False, "rows": [], "shipment": {}})
    client.force_login(user)
    body = _ok(client, product="FG00849")
    ship, deliv = _stage(body, "shipment"), _stage(body, "delivery")
    assert ship["status"] == deliv["status"] == "unavailable"
    assert _kpi(ship, "Invoiced")["source"] == "real"
    assert _kpi(deliv, "Invoiced by the promised date")["value"] == "1 of 1 line"


# ---------- the date rule ----------

def test_a_shipment_before_its_real_invoice_is_never_dispatched_or_delivered(client, user, fake):
    early = {**ALLOC, "shipment": {"SHP-1": {**ALLOC["shipment"]["SHP-1"], "shipped_at": DT(2026, 10, 24, 9)}}}
    fake(alloc=early)
    client.force_login(user)
    body = _ok(client, product="FG00849")
    ship, deliv = _stage(body, "shipment"), _stage(body, "delivery")
    assert ship["status"] == "attention" and "before the real invoice" in ship["status_text"]
    assert "shown as recorded" in ship["note"]
    assert _kpi(ship, "Shipped on or after the real invoice")["value"] == "0 of 1"
    row = ship["detail"]["lists"][0]["rows"][0]
    assert row["invoice_date"] == "2026-10-26" and row["shipped_at"] == "2026-10-24"   # both dates as recorded
    assert deliv["status"] == "attention" and deliv["status"] != "done"


def test_pumps_built_before_the_order_are_said_to_be_for_stock(client, user, fake):
    seen = fake(threads={("FG00849", "line"): thread({"built_before_order": 1})})
    client.force_login(user)
    body = _ok(client, line="11")
    plan = _stage(body, "planning")
    assert "built for stock" in plan["note"]
    assert ("FG00849", {900}, D(2026, 10, 21)) in seen


# ---------- one sales order line ----------

def test_a_sales_order_line(client, user, fake):
    fake()
    client.force_login(user)
    body = _ok(client, line="11")
    _shape_ok(body)
    assert body["scope"]["kind"] == "order"
    assert body["scope"]["line"]["line_id"] == 11 and body["scope"]["line"]["fy"] == "2627"
    assert body["scope"]["title"].startswith("Sales order 5 (FY 2627), line 11")
    rfq = _stage(body, "rfq")
    assert rfq["status"] == "done" and _kpi(rfq, "RFQ")["value"] == "RFQ-1"
    assert rfq["visual"]["kind"] == "steps" and all(s["done"] for s in rfq["visual"]["steps"])
    order = _stage(body, "order")
    assert order["status"] == "done" and _kpi(order, "Promised delivery")["value"] == "2026-10-31"
    ship = _stage(body, "shipment")
    assert _kpi(ship, "Invoice")["source"] == "real" and _kpi(ship, "Shipment")["source"] == "demo"
    assert _kpi(ship, "Pumps")["value"] == "1 with a serial, 1 from older stock"
    deliv = _stage(body, "delivery")
    assert _kpi(deliv, "On time")["value"] == "Yes" and _kpi(deliv, "Promised")["source"] == "real"


def test_an_open_line_without_invoice_is_not_shipped(client, user, fake):
    fake()
    client.force_login(user)
    body = _ok(client, line="12")
    assert _stage(body, "order")["status"] == "in_progress"
    assert _stage(body, "shipment")["status"] == "unavailable"
    assert _stage(body, "delivery")["status"] == "unavailable"
    assert _stage(body, "rfq")["kpis"][0]["value"] == "RFQ-2"


def test_a_canceled_line_is_not_applicable(client, user, fake):
    fake()
    client.force_login(user)
    assert _stage(_ok(client, line="13"), "order")["status"] == "not_applicable"


def test_so_picks_the_line_and_offers_the_others(client, user, fake):
    lines = LINES + [_line(14, 5, D(2026, 10, 21), 3, product=OTHER), _line(15, 5, D(2025, 5, 1), 1)]
    fake(lines=lines)
    client.force_login(user)
    body = _ok(client, so="5")                                   # the newest FY 2627: lines 11 and 14
    assert body["scope"]["line"]["line_id"] == 11
    assert [o["line_id"] for o in body["orders"]] == [14]
    body = _ok(client, so="5", product="FG00002")
    assert body["scope"]["line"]["line_id"] == 14 and body["scope"]["product_code"] == "FG00002"
    body = _ok(client, so="5", fy="2526")
    assert body["scope"]["line"]["line_id"] == 15 and body["orders"] == []


# ---------- the helpers ----------

def test_invoices_link_to_the_first_line_of_their_order():
    lines = [_line(31, 9, D(2026, 1, 5), 1), _line(30, 9, D(2026, 1, 5), 1), _line(32, 9, D(2025, 1, 5), 1)]
    invs = [_inv(1, "I1", D(2026, 1, 9), 1, 9, D(2026, 1, 5)), _inv(2, "I2", D(2025, 1, 9), 1, 9, D(2025, 1, 5)),
            _inv(3, "I3", D(2026, 1, 9), 1, 9, D(2024, 1, 5)), _inv(4, "I4", D(2026, 1, 9), 1, None, None)]
    linked = lifecycle._link_invoices(lines, invs)
    assert [i["invoice_line_id"] for i in linked[30]] == [1] and [i["invoice_line_id"] for i in linked[32]] == [2]
    assert 31 not in linked


def test_financial_year():
    assert lifecycle._fy(D(2026, 3, 31)) == "2526" and lifecycle._fy(D(2026, 4, 1)) == "2627"
    assert lifecycle._fy(None) is None


# ---------- the search ----------

def test_the_search(client, user, fake, monkeypatch):
    fake()
    calls = []

    def rows(sql, params=()):
        calls.append((sql, params))
        if sql == lifecycle.SEARCH_PRODUCTS_SQL:
            return [{"product_code": "FG00002", "description": "Gear pump"},
                    {"product_code": "FG00849", "description": "Trochoid pump"}]
        return [LINES[0]]
    monkeypatch.setattr(lifecycle, "_rows", rows)

    def no_records(product):
        raise AssertionError("the search never reads a product's production records")
    monkeypatch.setattr(journey, "_production", no_records)
    monkeypatch.setattr(lifecycle.production, "_missing", lambda: [])
    monkeypatch.setattr(lifecycle.production, "_products", lambda: [{"product_code": "FG00849",
                                                                     "description": "Trochoid pump"}])
    monkeypatch.setattr(journey, "_bom_products", lambda q: [{"product_code": "FG00801", "description": "Coolant pump"}])
    client.force_login(user)
    body = api_get(client, "api_lifecycle_search").json()
    assert body["example"] == {"kind": "product", "value": "FG00849"}
    assert body["products"] == [{"code": "FG00849", "description": "Trochoid pump", "coverage": "full"}]
    body = api_get(client, "api_lifecycle_search", data={"q": "pump"}).json()
    assert [(p["code"], p["coverage"]) for p in body["products"]] == [("FG00849", "full"), ("FG00801", "bom"),
                                                                      ("FG00002", "sales")]
    assert body["orders"] == []
    body = api_get(client, "api_lifecycle_search", data={"q": "5"}).json()
    assert body["orders"][0]["line_id"] == 11 and calls[-1] == (lifecycle.SEARCH_LINES_SQL, (5, 5))
    assert api_get(client, "api_lifecycle_search", data={"q": "x' OR 1=1"}).status_code == 400


def test_like_escapes_the_wildcards():
    assert lifecycle._like("50%_a") == "%50\\%\\_a%"


# ---------- 18-Dec (speed): the journey reads of ONE product (never a whole sim_ table) ----------

ALLOC_ROWS = [
    {"allocation_id": "ALC-1", "invoice_line_id": 900, "invoice_number": "INV/1", "invoice_date": D(2026, 10, 26),
     "product_code": "FG00849", "allocation_kind": "Serial", "serial_no": "SN-1", "qty": 1, "shipment_no": "SHP-1"},
    {"allocation_id": "ALC-2", "invoice_line_id": 900, "invoice_number": "INV/1", "invoice_date": D(2026, 10, 26),
     "product_code": "FG00849", "allocation_kind": "Older stock", "serial_no": None, "qty": 1, "shipment_no": "SHP-1"},
    {"allocation_id": "ALC-3", "invoice_line_id": 901, "invoice_number": "INV/2", "invoice_date": D(2026, 11, 3),
     "product_code": "FG00002", "allocation_kind": "Serial", "serial_no": "SN-9", "qty": 1, "shipment_no": "SHP-2"}]
SHIP_ROWS = [{"shipment_no": s, "invoice_number": i, "invoice_date": D(2026, 10, 26), "shipped_at": DT(2026, 10, 27),
              "delivered_at": DT(2026, 10, 29), "promised_date": D(2026, 10, 31), "on_time": "Y", "days_late": 0,
              "status": "Delivered"} for s, i in (("SHP-1", "INV/1"), ("SHP-2", "INV/2"))]


@pytest.fixture
def journey_reads(monkeypatch):
    """A fake warehouse for journey's own reads: the allocations of a product, the shipments by number, the sold
    check. Any other SQL is an error. Returns the calls [(sql, params)]."""
    journey.clear_cache()
    calls = []

    def answer(sql, params=(), max_rows=0):
        calls.append((sql, tuple(params)))
        if sql == journey.ALLOCATIONS_SQL:
            rows = [r for r in ALLOC_ROWS if r["product_code"] == params[0]]
        elif sql.startswith("SELECT shipment_no, invoice_number") and "IN (" in sql:
            rows = [r for r in SHIP_ROWS if r["shipment_no"] in params]
        elif sql == journey.SOLD_SQL:
            rows = [{"n": 2 if params[0] == "FG00849" else 0}]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")
        columns = list(rows[0]) if rows else ["x"]
        return {"columns": columns, "rows": [[r[c] for c in columns] for r in rows], "truncated": False}
    monkeypatch.setattr(warehouse, "run_select_params", answer)
    monkeypatch.setattr(journey, "_found", lambda: {"sim_serial_allocations", "sim_shipments",
                                                    "sim_order_configurations"})
    yield calls
    journey.clear_cache()


def test_the_allocations_of_one_product_and_only_the_shipments_they_name(journey_reads):
    alloc = journey._allocations("FG00849")
    assert alloc["ready"] is True and [a["allocation_id"] for a in alloc["rows"]] == ["ALC-1", "ALC-2"]
    assert set(alloc["shipment"]) == {"SHP-1"}                           # SHP-2 is the other product's
    assert journey_reads[0] == (journey.ALLOCATIONS_SQL, ("FG00849",))
    assert journey_reads[1][1] == ("SHP-1",) and "WHERE shipment_no IN (%s)" in journey_reads[1][0]
    assert all("WHERE" in sql for sql, _ in journey_reads)              # never a whole table
    journey._allocations("FG00849")
    assert len(journey_reads) == 2                                       # kept a while, per product
    assert set(journey._allocations("FG00002")["shipment"]) == {"SHP-2"} and len(journey_reads) == 4


def test_the_allocations_without_the_tables_are_not_ready(journey_reads, monkeypatch):
    monkeypatch.setattr(journey, "_found", lambda: {"sim_serial_allocations"})
    assert journey._allocations("FG00849") == {"ready": False, "rows": [], "shipment": {}}
    assert journey_reads == []


def test_sold_is_one_count_for_one_product(journey_reads, monkeypatch):
    assert journey._sales("FG00849") == {"ready": True, "sold": True}
    assert journey._sales("FG00002") == {"ready": True, "sold": False}
    assert journey_reads == [(journey.SOLD_SQL, ("FG00849",)), (journey.SOLD_SQL, ("FG00002",))]
    journey.clear_cache()
    monkeypatch.setattr(journey, "_found", lambda: set())
    assert journey._sales("FG00849") == {"ready": False, "sold": False}


def test_lifecycle_passes_the_product_to_the_allocations(monkeypatch):
    asked = []
    monkeypatch.setattr(journey, "_allocations", lambda product: asked.append(product) or {"ready": True,
                                                                                           "rows": [], "shipment": {}})
    lifecycle._allocations("FG00849")
    assert asked == ["FG00849"]


def test_production_unavailable_becomes_ours():
    def down():
        raise production.Unavailable("x")
    with pytest.raises(lifecycle.Unavailable):
        lifecycle._call(down)


def _records(orders, serials=()):
    """One product's production records as production._data_for gives them (production._index on these rows)."""
    data = {"ready": True, "missing": [], "orders": [dict(o) for o in orders], "receipts": [], "lots": [],
            "items": [], "boms": [], "issues": [], "logs": [], "ncs": [], "results": [], "serials": list(serials),
            "stock_date": None}
    production._index(data)
    return data


def _po(no, item, top, level="Finished product"):
    return {"order_no": no, "item_code": item, "top_order_no": top, "order_level": level, "product_code": None}


@pytest.fixture
def one_product(monkeypatch):
    """journey reads one product's records: production._data_for / _order_product / _serial are faked and every
    product asked for is recorded; any warehouse read is an error."""
    journey.clear_cache()
    asked = []
    trees = {"FG00849": _records([_po("PO-TP-0001", "FG00849", "PO-TP-0001"),
                                  _po("PO-TP-0001-SA", "SA-1", "PO-TP-0001", "Subassembly"),
                                  _po("PO-TP-0002", "FG00849", "PO-TP-0002")],
                                 [{"serial_no": "SN-TP-0001-001", "order_no": "PO-TP-0001", "item_code": "FG00849"}])}

    def no_sql(*args, **kwargs):
        raise AssertionError("no SQL expected")
    monkeypatch.setattr(warehouse, "run_select_params", no_sql)
    monkeypatch.setattr(production, "_suppliers", lambda: {})
    monkeypatch.setattr(production, "_missing", lambda: [])
    monkeypatch.setattr(production, "_data_for", lambda product: asked.append(product) or trees[product])
    monkeypatch.setattr(production, "_order_product",
                        lambda order_no: "FG00849" if order_no.startswith("PO-TP-0001") else None)
    monkeypatch.setattr(production, "_serial", lambda serial_no: {"serial_no": serial_no, "order_no": "PO-TP-0001",
                                                                  "item_code": "FG00849"}
                        if serial_no == "SN-TP-0001-001" else None)
    monkeypatch.setattr(journey, "_found", lambda: {"sim_serials"})
    monkeypatch.setattr(journey, "_bom_reply", lambda product="", order_no="": (None, "no BOM"))
    monkeypatch.setattr(journey, "_sales", lambda product: {"ready": True, "sold": True})
    yield asked
    journey.clear_cache()


def test_an_order_scope_reads_only_the_records_of_its_product(one_product):
    ctx = journey._scope("", "po-tp-0001-sa", "")
    assert one_product == ["FG00849"]
    assert ctx["kind"] == "order" and ctx["product"] == "FG00849" and ctx["top"]["order_no"] == "PO-TP-0001"
    assert [o["order_no"] for o in ctx["orders"]] == ["PO-TP-0001", "PO-TP-0001-SA"]     # its tree, not PO-TP-0002
    assert [s["serial_no"] for s in ctx["serials"]] == ["SN-TP-0001-001"]
    with pytest.raises(journey.NotFound):
        journey._scope("", "PO-TP-0099", "")
    assert one_product == ["FG00849"]                                    # an unknown order reads no records


def test_a_serial_and_a_product_scope_read_only_that_product(one_product):
    ctx = journey._scope("", "", "SN-TP-0001-001")
    assert ctx["kind"] == "serial" and ctx["product"] == "FG00849"
    assert [o["order_no"] for o in ctx["orders"]] == ["PO-TP-0001", "PO-TP-0001-SA"]     # no as-built: the tree
    ctx = journey._scope("FG00849", "", "")
    assert [o["order_no"] for o in ctx["orders"]] == ["PO-TP-0001", "PO-TP-0001-SA", "PO-TP-0002"]
    assert one_product == ["FG00849", "FG00849"]
    with pytest.raises(journey.NotFound):
        journey._scope("", "", "SN-TP-0999-001")


def test_a_line_scope_follows_the_pumps_allocated_to_its_invoice_lines(one_product, monkeypatch):
    alloc = {"ready": True, "shipment": {},
             "rows": [{"invoice_line_id": 900, "serial_no": "SN-TP-0001-001", "product_code": "FG00849"},
                      {"invoice_line_id": 901, "serial_no": "SN-TP-0002-001", "product_code": "FG00849"}]}
    seen = []
    monkeypatch.setattr(lifecycle, "_allocations", lambda product: seen.append(product) or alloc)
    ctx = lifecycle._line_ctx("FG00849", {900})
    assert seen == ["FG00849"] and one_product == ["FG00849"]
    assert ctx["order_no"] == "PO-TP-0001" and [o["order_no"] for o in ctx["orders"]] == ["PO-TP-0001",
                                                                                         "PO-TP-0001-SA"]
    none = lifecycle._line_ctx("FG00849", {999})
    assert none["orders"] == [] and "No pump with a serial number" in none["no_serials"]
