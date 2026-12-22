"""Quality at every stage of the Product Lifecycle page (22-Dec, owner's item 6): portal/lifecycle_quality.py and its
view (GET /api/lifecycle/v2/quality).

Fakes only - the real MySQL is never used: lifecycle_v2_sql.rows / tables / as_of and the product lookup of
lifecycle.py are given here; every fixed SQL is checked for as many driver parameters as placeholders.

- the five quality stages (procurement, production, shipment, support, warranty): KPI tiles with a basis, a Pareto
  (cumulative to 100 %, bars clickable down to the code), drill down stage -> code -> record, up, across, through to
  the Knowledge graph trace (allowed paths only), the record's stage on this page
- the six other stages show their RELATED data (owner feedback 22-Dec) with a note on what is missing, and
  "Data unavailable" with the reason only when nothing exists for the scope
- a product scope filters every read; the date range is sent; bad values -> 400, unknown records -> 404,
  MySQL down -> 503; no demo / synthetic / simulated word in a text shown (only as basis values)

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_quality.py -q -p no:cacheprovider
"""
import copy
import datetime

import pytest

from portal import lifecycle, lifecycle_quality as lq, lifecycle_v2
from portal import lifecycle_v2_sql as q
from portal.tests.test_views_ask import api_get, api_post

D = datetime.date
DT = datetime.datetime
BASES = {"real", "simulated", "estimated", "predicted", "missing"}
PUMP = {"product_id": 1, "product_code": "FG00849", "description": "Trochoid pump", "category": "Trochoid pumps"}
TABLES = {"sim_incoming_inspections", "sim_goods_receipts", "sim_suppliers", "sim_subcontractors", "sim_material_issues",
          "sim_nonconformances", "sim_production_orders", "sim_inspection_results", "sim_operation_logs", "sim_serials",
          "sim_inspection_plans", "sim_service_tickets", "sim_warranty_claims", "sim_items", "sim_rfqs",
          "sim_purchase_order_lines", "sim_returns_warranty", "sim_shipments", "fact_invoice_lines",
          "sim_serial_allocations"}

ROWS = [   # (a piece of the SQL, the rows) - the first match answers
    ("ii.inspection_no = %s", [{"inspection_no": "IQC-00001", "grn_no": "GRN-00001", "item_code": "RM0008",
                                "item_name": "Bar stock (synthetic item)", "lot_no": "LOT-RM0008-003",
                                "inspected_at": DT(2026, 9, 1, 10), "inspection_location": "Stores", "sample_size": 20,
                                "checks": "Diameter", "result": "Accepted, part rejected", "rejected_qty": 4,
                                "reason": "Surface damage", "disposition": "Returned to supplier",
                                "return_doc": "RTV-00001", "vendor_id": "SUP04", "delivered_qty": 200,
                                "accepted_qty": 196, "po_no": "PO-1", "supplier_batch": "H1"}]),
    ("WHERE ii.reason = %s", [{"inspection_no": "IQC-00001", "item_code": "RM0008", "lot_no": "LOT-RM0008-003",
                               "vendor_id": "SUP04", "inspected_at": DT(2026, 9, 1), "rejected_qty": 4,
                               "delivered_qty": 200, "disposition": "Returned to supplier"}]),
    ("ii.reason AS code", [{"code": "Surface damage", "n": 3, "rejected": 12},
                           {"code": "Dimension out of tolerance", "n": 1, "rejected": 2}]),
    ("g.vendor_id AS code", [{"code": "SUP04", "name": "Synthetic Castings 04", "n": 40, "rejected_n": 3,
                              "rejected": 12, "delivered": 4000},
                             {"code": "SUP01", "name": "Bars 01", "n": 60, "rejected_n": 1, "rejected": 2,
                              "delivered": 6000}]),
    ("FROM sim_incoming_inspections", [{"month": "2026-09", "n": 60, "rejected_n": 3, "rejected": 12,
                                        "delivered": 6000},
                                       {"month": "2026-10", "n": 40, "rejected_n": 1, "rejected": 2,
                                        "delivered": 4000}]),
    ("FROM sim_material_issues i JOIN sim_production_orders o ON o.order_no = i.order_no WHERE i.lot_no",
     [{"order_no": "PO-TP-0001-SA", "top_order_no": "PO-TP-0001", "item_code": "SA-1", "qty": 4}]),
    ("n.nc_no = %s", [{"nc_no": "NC-00001", "order_no": "PO-TP-0001-RT", "op_no": 10, "item_code": "MC-RT",
                       "item_name": "Rotor (synthetic item)", "lot_no": "LOT-RM0008-003", "defect_code": "TRN-01",
                       "defect_description": "Oversize bore", "qty_affected": 2, "disposition": "Scrap",
                       "detected_at": DT(2026, 9, 2), "closed_at": None, "status": "Open",
                       "top_order_no": "PO-TP-0001", "order_level": "Machined component",
                       "work_centre": "CNC-MC01"}]),
    ("AND n.defect_code = %s ORDER BY", [{"nc_no": "NC-00001", "order_no": "PO-TP-0001-RT", "item_code": "MC-RT",
                                          "lot_no": "LOT-RM0008-003", "op_no": 10, "qty_affected": 2,
                                          "disposition": "Scrap", "status": "Open", "detected_at": DT(2026, 9, 2),
                                          "top_order_no": "PO-TP-0001"}]),
    ("n.defect_code AS code", [{"code": "TRN-01", "name": "Oversize bore", "n": 6, "qty": 8, "scrap_n": 6, "open_n": 1},
                               {"code": "LKT-01", "name": "Seal leak", "n": 3, "qty": 3, "scrap_n": 0, "open_n": 0},
                               {"code": "RUN-01", "name": "Low flow", "n": 1, "qty": 1, "scrap_n": 0, "open_n": 0}]),
    ("JOIN sim_operation_logs g", [{"code": "CNC-MC01", "n": 6, "qty": 8}, {"code": "TEST-LEAK", "n": 3, "qty": 3}]),
    ("FROM sim_nonconformances", [{"month": "2026-09", "disposition": "Scrap", "n": 6, "qty": 8, "open_n": 1},
                                  {"month": "2026-09", "disposition": "Rework", "n": 4, "qty": 4, "open_n": 0}]),
    ("FROM sim_inspection_results r WHERE r.attempt = 1", [{"n": 1000, "passed": 984}]),
    ("SUM(o.started_qty) AS started", [{"orders": 10, "started": 400, "scrap": 6, "rework": 4}]),
    ("sr.serial_no = %s", [{"serial_no": "SN-TP-0001-001", "order_no": "PO-TP-0001", "item_code": "FG00849",
                            "status": "Scrapped", "assembled_at": DT(2026, 9, 3), "released_at": None,
                            "nc_no": "NC-00002", "run_test_result": "Fail", "insulation_result": "Pass",
                            "final_inspection_result": "Not reached", "leak_test_result": "Pass",
                            "release_note": "Scrapped at the run test", "location_code": None}]),
    ("WHERE r.serial_no = %s", [{"result_id": "IR-1", "plan_id": "IP-1", "characteristic": "Flow at rated speed",
                                 "unit": "L/min", "measured_value": 18.2, "nominal": 20, "lower_limit": 19,
                                 "upper_limit": 21, "result": "Fail", "attempt": 1, "measured_at": DT(2026, 9, 3),
                                 "nc_no": "NC-00002"}]),
    ("FROM sim_serials sr WHERE sr.", [{"serial_no": "SN-TP-0001-001", "order_no": "PO-TP-0001", "item_code": "FG00849",
                                        "status": "Scrapped", "final_inspection_result": "Not reached",
                                        "run_test_result": "Fail", "insulation_result": "Pass",
                                        "leak_test_result": "Pass", "nc_no": "NC-00002",
                                        "assembled_at": DT(2026, 9, 3)}]),
    ("FROM sim_serials sr WHERE", [
        {"month": "2026-09", "status": "Released", "fin": "Pass", "run": "Pass", "ins": "Pass", "leak": "Pass", "n": 95},
        {"month": "2026-09", "status": "Released", "fin": "Pass by concession", "run": "Pass", "ins": "Pass",
         "leak": "Pass", "n": 2},
        {"month": "2026-09", "status": "Scrapped", "fin": "Not reached", "run": "Fail", "ins": "Pass", "leak": "Pass",
         "n": 2},
        {"month": "2026-09", "status": "Held", "fin": "Pass", "run": "Pass", "ins": "Pass", "leak": "Pass", "n": 1}]),
    ("t.ticket_no = %s", [{"ticket_no": "TKT-00001", "serial_no": "SN-TP-0001-002", "product_code": "FG00849",
                           "category": "Leak", "severity": "High", "channel": "Phone", "opened_at": DT(2026, 10, 1),
                           "first_response_hours": 2.5, "visit_required": "Y", "closed_at": None, "resolution": None,
                           "in_warranty": "Y", "claim_no": "CLM-00001", "shipment_no": "SHP-1"}]),
    ("WHERE t.category = %s", [{"ticket_no": "TKT-00001", "serial_no": "SN-TP-0001-002", "product_code": "FG00849",
                                "severity": "High", "opened_at": DT(2026, 10, 1), "closed_at": None,
                                "in_warranty": "Y", "claim_no": "CLM-00001"}]),
    ("DATEDIFF(t.opened_at, sh.delivered_at)", [{"days": 10, "code": "Leak", "n": 3}, {"days": 200, "code": "Noise",
                                                                                      "n": 2},
                                                {"days": 5, "code": "Installation query", "n": 4}]),
    ("FROM sim_service_tickets t WHERE", [
        {"month": "2026-10", "code": "Leak", "severity": "High", "in_warranty": "Y", "n": 4, "open_n": 2},
        {"month": "2026-10", "code": "Installation query", "severity": "Low", "in_warranty": "N", "n": 2,
         "open_n": 0}]),
    ("FROM sim_shipments sh WHERE sh.status = 'Delivered'", [{"shipments": 10, "units": 400}]),
    ("c.claim_no = %s", [{"claim_no": "CLM-00001", "ticket_no": "TKT-00001", "serial_no": "SN-TP-0001-002",
                          "product_code": "FG00849", "claim_date": D(2026, 10, 2), "failure_mode": "Shaft seal leak",
                          "suspected_item_code": "RM0013", "item_name": "Seal (synthetic item)",
                          "suspected_lot_no": "LOT-RM0013-001", "decision": "Accepted", "reject_reason": None,
                          "repair_action": "Replace part", "claim_cost_inr": 2356}]),
    ("WHERE c.failure_mode = %s", [{"claim_no": "CLM-00001", "serial_no": "SN-TP-0001-002", "product_code": "FG00849",
                                    "suspected_item_code": "RM0013", "suspected_lot_no": "LOT-RM0013-001",
                                    "decision": "Accepted", "claim_date": D(2026, 10, 2), "claim_cost_inr": 2356}]),
    ("c.suspected_item_code AS code", [{"code": "RM0013", "name": "Seal (synthetic item)", "n": 3}]),
    ("c.decision = 'Accepted' AND", [{"month": "2026-10", "value": 5000}]),
    ("FROM sim_warranty_claims c WHERE", [
        {"month": "2026-10", "code": "Shaft seal leak", "decision": "Accepted", "n": 2, "traced": 2, "cost": 5000},
        {"month": "2026-10", "code": "Bearing noise", "decision": "Under review", "n": 1, "traced": 0, "cost": None}]),
    ("FROM sim_rfqs r", [{"month": "2026-09", "status": "Lost", "code": "Specification", "n": 3, "value": 300000},
                         {"month": "2026-09", "status": "Lost", "code": "Price", "n": 5, "value": 500000},
                         {"month": "2026-09", "status": "Won", "code": None, "n": 4, "value": 400000}]),
    ("SUM(o.scrap_material_cost_inr)", [{"month": "2026-09", "scrap_cost": 12000, "scrap": 6}]),
    ("FROM sim_goods_receipts g JOIN sim_purchase_order_lines", [{"month": "2026-09", "value": 800}]),
    ("FROM sim_returns_warranty w", [{"month": "2026-09", "code": "Unclassified", "n": 3, "qty": 3}]),
    ("FROM sim_inspection_plans p", [
        {"sampling": "Every unit", "unit": "L/min", "approval": "Unverified", "n": 6, "items": 2},
        {"sampling": "Sample", "unit": "mm", "approval": "Unverified", "n": 2, "items": 2}]),
    ("f.document_type = 'CREDIT_NOTE'", [{"month": "2026-09", "n": 2, "value": -26000, "qty": -1}]),
    ("f.document_type = 'INVOICE'", [{"n": 50, "value": 2600000}]),
]


@pytest.fixture(autouse=True)
def fresh():
    lq.clear_cache()
    lifecycle_v2.clear_cache()
    lifecycle.clear_cache()
    yield
    lq.clear_cache()


@pytest.fixture
def fake(monkeypatch):
    state = {"sql": [], "tables": set(TABLES), "empty": set(), "down": False}

    def rows(sql, params=()):
        if state["down"]:
            raise lifecycle.Unavailable(q.MYSQL_DOWN)
        params = list(params)
        assert sql.count("%s") == len(params), sql
        assert "{" not in sql, sql
        state["sql"].append((sql, params))
        for piece, answer in ROWS:
            if piece in sql:
                return [] if piece in state["empty"] else copy.deepcopy(answer)
        raise AssertionError(sql)
    monkeypatch.setattr(q, "rows", rows)
    monkeypatch.setattr(q, "tables", lambda: state["tables"])
    monkeypatch.setattr(q, "as_of", lambda: D(2026, 10, 31))
    monkeypatch.setattr(lifecycle, "_product", lambda code: dict(PUMP) if code == "FG00849" else None)
    return state


def _bases(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "basis":
                found.append(v)
            else:
                _bases(v, found)
    elif isinstance(value, list):
        for v in value:
            _bases(v, found)
    return found


def _texts(value, out=None):
    out = [] if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            if k not in ("basis", "basis_labels", "source", "href"):
                _texts(v, out)
    elif isinstance(value, list):
        for v in value:
            _texts(v, out)
    elif isinstance(value, str):
        out.append(value)
    return out


def _ok(reply):
    assert set(_bases(reply)) <= BASES
    for k in reply["kpis"]:
        if k["value"] is None:
            assert k["basis"] == "missing" and k["missing"]["reason"]
    assert len(reply["kpis"]) <= 5
    for link in reply["through"]:
        assert link["href"].startswith("/graph?trace=") and link["page"] == "graph"
        assert not any(link["href"].startswith(p) for p in lifecycle_v2.REMOVED_PATHS)


@pytest.mark.parametrize("stage", lq.QUALITY_STAGES)
def test_every_quality_stage_has_kpis_a_pareto_and_codes_to_drill_into(fake, stage):
    r = lq.quality({"stage": stage})
    assert r["available"] is True and r["related"] is False and r["level"] == "stage"
    assert len(r["kpis"]) >= 3 and all(k["value"] is not None for k in r["kpis"][:2])
    pareto = next(c for c in r["charts"] if c["type"] == "pareto")
    assert pareto["drill"] == "code" and pareto["cumulative"][-1] == 100.0
    assert pareto["values"] == sorted(pareto["values"], reverse=True) and len(pareto["keys"]) == len(pareto["values"])
    assert r["items"] and all(i["level"] == "code" for i in r["items"])
    assert [a["stage"] for a in r["across"]] == [k for k in lifecycle_v2.STAGE_KEYS if k != stage]
    _ok(r)


def test_production_drills_down_to_a_defect_code_then_to_one_nc_and_up_again(fake):
    top = lq.quality({"stage": "production"})
    by = {k["key"]: k for k in top["kpis"]}
    assert by["first_pass"]["value"] == 98.4 and by["ncs"]["value"] == 10 and by["ppm"]["value"] == 30000
    assert by["top_defect"]["label"] == "Top defect: TRN-01"
    assert top["items"][0]["key"] == "TRN-01"
    code = lq.quality({"stage": "production", "code": "TRN-01"})
    assert code["level"] == "code" and code["up"] == {"label": "Production quality", "code": None, "record": None}
    assert code["items"][0]["key"] == "NC-00001" and code["items"][0]["level"] == "record"
    rec = lq.quality({"stage": "production", "code": "TRN-01", "record": "NC-00001"})
    assert rec["level"] == "record" and rec["up"] == {"label": "TRN-01", "code": "TRN-01", "record": None}
    assert {d["label"] for d in rec["detail"]} >= {"Defect", "Order", "Work centre", "Material lot"}
    hrefs = [link["href"] for link in rec["through"]]
    assert "/graph?trace=nc%3ANC-00001" in hrefs and "/graph?trace=lot%3ALOT-RM0008-003" in hrefs
    assert "/graph?trace=work_centre%3ACNC-MC01" in hrefs
    assert {"order_no": "PO-TP-0001", "stage": "production"} in [x["params"] for x in rec["lifecycle"]]
    assert "Rotor" in next(d["value"] for d in rec["detail"] if d["label"] == "Item")
    _ok(rec)


def test_procurement_shows_incoming_inspection_by_reason_and_supplier(fake):
    r = lq.quality({"stage": "procurement"})
    by = {k["key"]: k for k in r["kpis"]}
    assert by["acceptance"]["value"] == 96.0 and by["ppm"]["value"] == 1400 and by["rejected_receipts"]["value"] == 4
    suppliers = next(c for c in r["charts"] if c["key"] == "suppliers")
    assert suppliers["categories"][0] == "SUP04 Castings 04"           # the generator's tag is not shown
    rec = lq.quality({"stage": "procurement", "code": "Surface damage", "record": "IQC-00001"})
    assert rec["items"][0]["key"] == "PO-TP-0001-SA"
    assert {"lot": "LOT-RM0008-003", "stage": "procurement"} in [x["params"] for x in rec["lifecycle"]]
    assert "/graph?trace=supplier%3ASUP04" in [x["href"] for x in rec["through"]]


def test_shipment_shows_the_final_checks_and_a_serials_measured_values(fake):
    r = lq.quality({"stage": "shipment"})
    by = {k["key"]: k for k in r["kpis"]}
    assert by["run_pass"]["value"] == 98.0 and by["concession"]["value"] == 2
    assert {i["key"] for i in r["items"]} == {"run_fail", "concession", "held"}
    code = lq.quality({"stage": "shipment", "code": "run_fail"})
    assert code["items"][0]["key"] == "SN-TP-0001-001"
    rec = lq.quality({"stage": "shipment", "code": "run_fail", "record": "SN-TP-0001-001"})
    measures = rec["charts"][0]
    assert measures["type"] == "measures" and measures["points"][0]["result"] == "Fail"
    assert measures["points"][0]["low"] == 19 and measures["points"][0]["high"] == 21
    assert "/graph?trace=serial%3ASN-TP-0001-001" in [x["href"] for x in rec["through"]]
    with pytest.raises(lifecycle.BadRequest):
        lq.quality({"stage": "shipment", "code": "anything"})


def test_support_and_warranty_drill_to_tickets_and_claims(fake):
    t = lq.quality({"stage": "support", "code": "Leak", "record": "TKT-00001"})
    assert "/graph?trace=ticket%3ATKT-00001" in [x["href"] for x in t["through"]]
    assert "/graph?trace=claim%3ACLM-00001" in [x["href"] for x in t["through"]]
    w = lq.quality({"stage": "warranty"})
    by = {k["key"]: k for k in w["kpis"]}
    assert by["claims"]["value"] == 3 and by["accepted"]["value"] == 100.0 and by["cost"]["value"] == 5000
    assert by["top_item"]["sub"] == "Seal"
    c = lq.quality({"stage": "warranty", "code": "Shaft seal leak", "record": "CLM-00001"})
    assert {"lot": "LOT-RM0013-001", "stage": "procurement"} in [x["params"] for x in c["lifecycle"]]


@pytest.mark.parametrize("stage", lq.RELATED_STAGES)
def test_the_other_stages_show_the_related_data_with_a_note_on_what_is_missing(fake, stage):
    r = lq.quality({"stage": stage, "code": "x", "record": "y"})    # one level only: code / record are ignored
    assert r["related"] is True and r["available"] is True and r["level"] == "stage"
    assert r["charts"] and r["kpis"] and r["kpis"][0]["value"] is not None
    assert r["items_note"].startswith("No inspection records at this stage") and "Missing:" in r["items_note"]
    assert r["notes"]
    _ok(r)


def test_related_values(fake):
    by = {k["key"]: k for k in lq.quality({"stage": "costing"})["kpis"]}
    assert by["copq"]["value"] == 17800 and by["copq"]["basis"] == "estimated"
    by = {k["key"]: k for k in lq.quality({"stage": "rfq"})["kpis"]}
    assert by["spec_lost"]["value"] == 3 and "37.5 %" in by["spec_lost"]["sub"]
    by = {k["key"]: k for k in lq.quality({"stage": "delivery"})["kpis"]}
    assert by["early"]["value"] == 3 and by["per_1000"]["value"] == 7.5
    by = {k["key"]: k for k in lq.quality({"stage": "invoice"})["kpis"]}
    assert by["cn_value"]["value"] == 26000 and by["cn_value"]["basis"] == "real"
    by = {k["key"]: k for k in lq.quality({"stage": "planning"})["kpis"]}
    assert by["approved"]["value"] == 0.0 and by["every_unit"]["value"] == 75.0


def test_data_unavailable_only_when_nothing_exists(fake):
    fake["empty"] |= {"FROM sim_service_tickets t WHERE"}
    r = lq.quality({"stage": "support"})
    assert r["available"] is False and r["missing"]["reason"] == "No service ticket in this scope."
    assert r["kpis"][0]["value"] is None and r["charts"] == []
    fake["tables"].discard("sim_warranty_claims")
    r = lq.quality({"stage": "warranty"})
    assert r["available"] is False and "sim_warranty_claims" in r["missing"]["reason"]


def test_a_product_scope_filters_every_read_and_the_dates_are_sent(fake):
    lq.quality({"stage": "production", "product": "FG00849", "from": "2026-04-01", "to": "2026-06-30"})
    reads = [(sql, p) for sql, p in fake["sql"]]
    assert reads and all("FG00849" in p for _sql, p in reads)
    assert all(D(2026, 4, 1) in p and D(2026, 7, 1) in p for _sql, p in reads)
    fake["sql"].clear()
    lq.quality({"stage": "production"})
    assert not any("JOIN sim_production_orders o ON o.order_no = n.order_no" in sql
                   for sql, _p in fake["sql"] if "FROM sim_nonconformances n" in sql)   # all products: no join
    assert any(sql == lq.INSP_ALL for sql, _p in fake["sql"])                            # the index-only count


@pytest.mark.parametrize("stage", lifecycle_v2.STAGE_KEYS)
def test_no_demo_word_in_a_text_shown(fake, stage):
    for params in ({"stage": stage}, {"stage": stage, "product": "FG00849"}):
        for text in _texts(lq.quality(params)):
            assert not any(w in text.lower() for w in ("demo", "synthetic", "simulated")), text


def test_bad_and_unknown_values(fake):
    for params in ({"stage": "nope"}, {"stage": "production", "code": "<script>"},
                   {"stage": "production", "record": "a b"}, {"stage": "production", "from": "2026-1-1"}):
        with pytest.raises(lifecycle.BadRequest):
            lq.quality(params)
    fake["empty"] |= {"n.nc_no = %s"}
    with pytest.raises(lifecycle.NotFound):
        lq.quality({"stage": "production", "code": "TRN-01", "record": "NC-99999"})
    with pytest.raises(lifecycle.NotFound):
        lq.quality({"stage": "production", "product": "FG99999"})


def test_the_reply_is_kept_and_clear_cache_forgets_it(fake):
    lq.quality({"stage": "warranty"})
    n = len(fake["sql"])
    lq.quality({"stage": "warranty"})
    assert len(fake["sql"]) == n
    lq.clear_cache()
    lq.quality({"stage": "warranty"})
    assert len(fake["sql"]) > n


def test_the_api(client, user, fake):
    assert api_get(client, "api_lifecycle_v2_quality", data={"stage": "production"}).status_code == 401
    client.force_login(user)
    assert api_post(client, "api_lifecycle_v2_quality", {}).status_code == 405
    r = api_get(client, "api_lifecycle_v2_quality", data={"stage": "production"})
    assert r.status_code == 200 and r.json()["stage"] == "production"
    r = api_get(client, "api_lifecycle_v2_quality", data={"stage": "nope"})
    assert r.status_code == 400 and r.json()["error"] and r.json()["ready"] is False
    fake["empty"] |= {"t.ticket_no = %s"}
    assert api_get(client, "api_lifecycle_v2_quality",
                   data={"stage": "support", "code": "Leak", "record": "TKT-9"}).status_code == 404
    lq.clear_cache()
    fake["down"] = True
    r = api_get(client, "api_lifecycle_v2_quality", data={"stage": "warranty"})
    assert r.status_code == 503 and r.json()["error"] == lifecycle.MYSQL_DOWN
