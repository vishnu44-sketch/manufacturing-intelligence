"""22-Dec: the product-history fallback of the Product Lifecycle page (portal/lifecycle_fallback.py) and the order-line
picker order (lifecycle.search, lifecycle_v2_sql.LINES_SQL).

An open, new order line has no production / shipment / invoice ... records: its empty stages show the same product's
history with a note line; the line's own records stay first; a stage the open line has not reached is "open" (not
reached yet), never "act" for the product's history - only a real lateness rule (promised date passed) raises an alert.
Fakes only (the fixtures of test_lifecycle_v2.py) - the real MySQL is never used.

Run with:
    APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_lifecycle_fallback.py -q -p no:cacheprovider
"""
import copy
import datetime
import json

import pytest

from portal import journey, lifecycle, lifecycle_fallback, lifecycle_v2
from portal import lifecycle_v2_drill as dr
from portal import lifecycle_v2_sql as q
from portal.tests.test_lifecycle_v2 import LINE, fake, fresh  # noqa: F401 - the fixtures

D = datetime.date
OPEN_LINE = {**LINE, "sales_order_line_id": 99, "so_number": 7899, "order_date": D(2026, 10, 29),
             "promised_date": D(2026, 10, 31), "status": "Open", "quantity": 1}
# what an open, new line has: its RFQ and its sales order line, nothing further down the chain
LINE_HAS = ("rfq_m", "rfq_open", "rfq_ids", "so_m", "so_late", "recon_m", "demand", "segments")
FALLBACK_KEYS = ("planning", "production", "shipment", "delivery", "invoice", "support", "warranty")


@pytest.fixture
def open_line(fake, monkeypatch):
    """Line 99 is open and has no records past the order; the product (FG00849) has the full history."""
    state = {"line": dict(OPEN_LINE), "product_has": None}

    def one(name, scope, day, today):
        fake["reads"].append((name, scope["level"]))
        if scope["level"] == "order" and name not in LINE_HAS:
            return []
        if scope["level"] == "product" and state["product_has"] is not None and name not in state["product_has"]:
            return []
        return copy.deepcopy(fake["facts"].get(name, []))
    monkeypatch.setattr(q, "_one", one)
    monkeypatch.setattr(lifecycle, "_line", lambda lid: dict(state["line"]) if lid == 99 else
                        dict(LINE) if lid == 11 else None)
    return state


def _stage(body, key):
    return next(s for s in body["stages"] if s["key"] == key)


def test_an_open_line_with_no_records_shows_the_products_history_with_a_note(open_line, fake):
    body = lifecycle_v2.overview({"line": "99"})
    note = "This order is open (ordered 29 Oct 2026, promised 31 Oct 2026) - showing FG00849's past orders."
    for key in FALLBACK_KEYS:
        node = _stage(body, key)
        assert node["fallback"]["level"] == "product" and node["fallback"]["product"] == "FG00849", key
        assert node["fallback"]["note"] == note
        assert node["fallback"]["reason"]                     # the line's own reason stays in the reply
        assert node["fallback"]["ordered"] == "2026-10-29" and node["fallback"]["promised"] == "2026-10-31"
        assert node["kpi"]["value"] is not None and node["kpi"]["basis"] != "missing", key
        assert node["status"] == "open" and node["alert"] is None, key       # not reached yet - never "act"
        assert node["status_text"].startswith("FG00849 history")
    prod = _stage(body, "production")
    assert prod["kpi"]["key"] == "first_pass_yield" and prod["kpi"]["basis"] == "simulated"
    assert _stage(body, "invoice")["kpi"]["basis"] == "real"                   # the basis badges stay correct
    # the line's own stages keep the line's records
    assert _stage(body, "order")["fallback"] is None and _stage(body, "rfq")["fallback"] is None
    assert ("orders_m", "order") in fake["reads"] and ("orders_m", "product") in fake["reads"]
    # the product's history never feeds the line's decision summary
    assert all(a["stage"] not in FALLBACK_KEYS for a in body["summary"]["next"])
    assert all(e["stage"] not in FALLBACK_KEYS for e in body["summary"]["have"])


def test_the_popup_of_a_fallback_stage_shows_the_products_kpis_chart_and_note(open_line, fake):
    reply = lifecycle_v2.stage({"line": "99", "stage": "production"})
    assert reply["fallback"]["product"] == "FG00849"
    assert reply["stage"]["status"] == "open"
    assert reply["notes"][0].startswith("This order is open")
    assert all(k["value"] is not None for k in reply["kpis"][:2])
    assert reply["chart"]["type"] == "flow"
    assert reply["statements"]["have"]["text"].startswith("FG00849's past orders: ")
    assert reply["fallback"]["product_alert"] is not None           # the product's own alert, kept aside
    assert ("ops", "product") in fake["reads"] and ("ops", "order") not in fake["reads"]   # popup reads: product
    support = lifecycle_v2.stage({"line": "99", "stage": "support"})
    assert support["fallback"]["product"] == "FG00849" and support["chart"]["type"] == "bars"
    assert json.dumps(reply["fallback"]).lower().count("demo") == 0


def test_a_line_with_its_own_records_keeps_them(fake):
    body = lifecycle_v2.overview({"line": "11"})
    assert all(s["fallback"] is None for s in body["stages"])
    assert all(s["status"] in ("ok", "watch", "act", "no_data") for s in body["stages"])
    assert not any(level == "product" for _name, level in fake["reads"])     # no product read is needed
    assert lifecycle_v2.stage({"line": "11", "stage": "production"})["fallback"] is None


def test_a_passed_promised_date_is_a_real_lateness_alert(open_line):
    open_line["line"]["promised_date"] = D(2026, 10, 15)          # before the data date (31 Oct 2026)
    body = lifecycle_v2.overview({"line": "99"})
    delivery, invoice = _stage(body, "delivery"), _stage(body, "invoice")
    assert delivery["status"] == "act" and delivery["alert"]["basis"] == "real"
    assert delivery["alert"]["text"] == "Promised 15 Oct 2026 has passed - not delivered yet"
    assert invoice["status"] == "watch" and "not invoiced yet" in invoice["alert"]["text"]
    assert delivery["fallback"]["late"] is True
    assert _stage(body, "production")["status"] == "open"         # no lateness rule at production


def test_the_product_with_nothing_either_keeps_data_unavailable(open_line):
    open_line["product_has"] = ("rfq_m", "so_m", "recon_m", "inv_m")    # the product: orders and invoices only
    body = lifecycle_v2.overview({"line": "99"})
    support = _stage(body, "support")
    assert support["fallback"] is None and support["status"] == "no_data"
    assert support["kpi"]["value"] is None and support["kpi"]["missing"]["reason"]
    assert _stage(body, "invoice")["fallback"]["product"] == "FG00849"


def test_a_closed_line_without_records_says_so_and_stays_neutral(open_line):
    open_line["line"]["status"] = "Closed"
    body = lifecycle_v2.overview({"line": "99"})
    node = _stage(body, "production")
    assert node["fallback"]["note"] == "This order line has no production records - showing FG00849's past orders."
    assert node["status"] == "no_data" and node["alert"] is None


def test_other_scopes_are_unchanged(fake):
    for params in ({}, {"product": "FG00849"}):
        body = lifecycle_v2.overview(params)
        assert all(s["fallback"] is None for s in body["stages"])
    assert lifecycle_fallback.apply({"level": "product"}, {"x": 1}, {}) == {"x": 1}


# ---------- the order-line picker ----------

def test_the_picker_lists_the_full_chain_first_and_marks_the_open_lines(monkeypatch):
    lines = [{**OPEN_LINE, "promised_date": D(2026, 10, 31)}, {**LINE}, {**LINE, "sales_order_line_id": 12,
                                                                        "status": "Canceled"}]
    calls = []

    def rows(sql, params=()):
        calls.append(sql)
        return [] if sql == lifecycle.SEARCH_PRODUCTS_SQL else copy.deepcopy(lines)
    monkeypatch.setattr(lifecycle, "_rows", rows)
    monkeypatch.setattr(lifecycle.production, "_missing", lambda: [])
    monkeypatch.setattr(lifecycle.production, "_products", lambda: [])
    monkeypatch.setattr(journey, "_bom_products", lambda text: [])
    body = lifecycle.search("7899")
    assert calls[-1] == lifecycle.SEARCH_LINES_SQL
    assert [o["progress"] for o in body["orders"]] == ["open", "full", "canceled"]
    for sql in (lifecycle.SEARCH_LINES_SQL, lifecycle.SEARCH_PRODUCT_LINES_SQL, q.LINES_SQL):
        order_by = sql.split("ORDER BY", 1)[1]
        assert order_by.strip().startswith("CASE s.status WHEN 'Closed' THEN 0 WHEN 'Open' THEN 1 ELSE 2 END")
        assert order_by.index("CASE") < order_by.index("s.order_date DESC")


def test_the_drill_down_to_order_lines_marks_an_open_line(fake, monkeypatch):
    real_rows = q.rows

    def rows(sql, params=()):
        if sql.startswith(q.LINES_SQL.split("{dates}")[0]):
            return [{**OPEN_LINE}, {**LINE}]
        return real_rows(sql, params)
    monkeypatch.setattr(q, "rows", rows)
    down = lifecycle_v2.drill({"product": "FG00849", "stage": "production", "dir": "down"})["drill"]["down"]
    assert down["items"][0]["sub"].endswith(dr.OPEN_LINE) and dr.OPEN_LINE == "Open - in progress"
    assert down["items"][1]["sub"].endswith("Closed")


def test_the_lateness_alert_sends_the_days_past_the_promised_date(open_line):
    open_line["line"]["promised_date"] = D(2026, 10, 15)          # 16 days before the data date (31 Oct 2026)
    body = lifecycle_v2.overview({"line": "99"})
    a = _stage(body, "delivery")["alert"]
    assert a["value"] == 16 and a["unit"] == "days" and a["short"] == "Past promised date, not delivered"
    assert _stage(body, "invoice")["alert"]["short"] == "Past promised date, not invoiced"
