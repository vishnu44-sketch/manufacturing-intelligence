"""The product demand forecast for material planning (ml/demand_forecast.py) - on small made-up raw rows, never MySQL.

- the target: invoiced units per finished product and CALENDAR month (an invoice of the 25th belongs to its own
  calendar month, never to the 21st-20th sales month after it; dim_calendar is not read at all); only complete months
- returns / credit and debit notes, negative lines, lines without a product, services: left out and counted
- explicit zero months from a product's first invoice on, none before it
- the classes (new, dormant, high-volume, intermittent), a product that is not sold yet, the fallback rule
- NO LEAK: everything made at a cutoff (classes, features, training rows, every method's forecast, the quantile
  models, the widths of the ranges) is the same when the raw rows after the cutoff are cut away, and the same when
  they are replaced by other rows (other quantities, prices, zero months, order statuses, new products) - the panel
  is rebuilt from the raw rows each time
- the backtest scores a forecast of cutoff t and h months ahead against month t + h, counted here straight from
  the raw rows
- the method is chosen on the SELECTION rows only; the tested widths read no error of the final test
- MAE / WAPE / bias without a division by zero
- the ranges: each side has its own factor; months that sold are counted apart; a factor of exactly 1 is not
  called calibrated; no percentage for a small sample
- the run: three tables, 6 calendar months per product, 0 <= low_95 <= low <= forecast <= high <= high_95, an
  inactive product gets 0, the runner knows the scenario and can run it alone
"""
import datetime

import numpy as np
import pandas as pd
import pytest

from ml import db, demand_forecast as demand, run_ml

DATA_FROM, DATA_TO = datetime.date(2024, 4, 2), datetime.date(2026, 10, 31)
MONTHS = demand.calendar_months(DATA_FROM, DATA_TO)           # Apr 2024 .. Oct 2026 = 31 months
FEW_ROUNDS = 15                                               # boosting rounds on the tiny data (200 in the real run)


def _products(n):
    """n finished products in 2 families (+ one without), product 4 marked inactive; and one raw material."""
    frame = pd.DataFrame({
        "product_id": range(1, n + 1), "product_code": [f"FG{i:05d}" for i in range(1, n + 1)],
        "product_description": [f"Pump {i}" for i in range(1, n + 1)], "item_group": "Finished goods",
        "product_category": [None if i % 7 == 0 else "Coolant pumps" if i % 2 else "GCI" for i in range(1, n + 1)],
        "is_active": ["N" if i == 4 else "Y" for i in range(1, n + 1)]})
    material = pd.DataFrame({"product_id": [900], "product_code": ["RM0001"], "product_description": ["Shaft 1"],
                             "item_group": ["Raw material"], "product_category": [None], "is_active": ["Y"]})
    return pd.concat([frame, material], ignore_index=True)


def _raw(n=24, seed=5, months=MONTHS, first_line_id=1, so_start=1):
    """Raw rows like ss_gold: invoice lines (each from a sales order 7 days before; some days after the 20th) and
    the order lines. Product i sells in a month with its own chance (1 = every month ... rarely), product 2 only
    in the first 8 months (dormant later), products 21..24 start in the last months (new)."""
    rng = np.random.default_rng(seed)
    rows, orders, line_id, so = [], [], first_line_id, so_start
    for month in months:
        m = MONTHS.get_loc(month)
        for product in range(1, n + 1):
            chance = 1.0 if product <= 6 or product > 20 else 0.6 if product <= 12 else 0.2
            if product == 2 and m >= 8:
                continue
            if 20 < product <= 24 and m < len(MONTHS) - (25 - product):    # 21: last 4 months ... 24: the last one
                continue
            if rng.random() > chance:
                continue
            for _ in range(int(rng.integers(1, 3))):
                day = month.start_time + pd.Timedelta(days=int(rng.integers(0, month.days_in_month)))
                quantity = float(rng.poisson(3 + product % 5) + 1)
                rows.append({"invoice_line_id": line_id, "document_type": "INVOICE", "invoice_number": f"I{line_id}",
                             "invoice_date": day, "customer_id": int(rng.integers(1, 6)), "product_id": product,
                             "so_number": so, "so_date": day - pd.Timedelta(days=7), "quantity": quantity,
                             "unit_price": 1000.0 * product, "taxable_value": quantity * 1000.0 * product,
                             "net_quantity": quantity})
                orders.append({"so_number": so, "order_date": day - pd.Timedelta(days=7), "customer_id": 1,
                               "product_id": product, "status": "Closed", "quantity": quantity})
                line_id, so = line_id + 1, so + 1
    lines, orders = pd.DataFrame(rows), pd.DataFrame(orders)
    lines["invoice_date"] = pd.to_datetime(lines["invoice_date"]).dt.normalize()
    lines["so_date"] = pd.to_datetime(lines["so_date"]).dt.normalize()
    orders["order_date"] = pd.to_datetime(orders["order_date"]).dt.normalize()
    return lines, orders


def _inputs(lines, orders, n=24):
    return {"lines": lines, "orders": orders, "products": _products(n), "data_from": DATA_FROM, "data_to": DATA_TO}


def _as_of(lines, orders, cutoff):
    """The raw rows as they were on the cutoff day: nothing dated after it."""
    return lines[lines["invoice_date"] <= cutoff], orders[orders["order_date"] <= cutoff]


@pytest.fixture(scope="module")
def raw():
    return _raw()


@pytest.fixture()
def few_rounds(monkeypatch):
    monkeypatch.setattr(demand, "MAX_ITER", FEW_ROUNDS)


# ------------------------------------------------------------------ the target: calendar months
def test_only_complete_calendar_months_are_used():
    assert str(MONTHS[0]) == "2024-04" and str(MONTHS[-1]) == "2026-10" and len(MONTHS) == 31
    # data to the 20th (the end of a SALES month) leaves the calendar month open: Oct 2026 is not complete
    assert str(demand.calendar_months(DATA_FROM, datetime.date(2026, 10, 20))[-1]) == "2026-09"
    assert str(demand.calendar_months(DATA_FROM, datetime.date(2026, 11, 30))[-1]) == "2026-11"
    # a first month that starts late is not complete
    assert str(demand.calendar_months(datetime.date(2024, 4, 15), DATA_TO)[0]) == "2024-05"
    assert demand.cutoff_date(MONTHS, 30) == pd.Timestamp("2026-10-31")


def test_an_invoice_belongs_to_its_calendar_month_never_to_the_sales_month():
    """25-Sep-2026 is in the SALES month Oct 2026 (21-Sep .. 20-Oct) but in the CALENDAR month Sep 2026; the panel
    is built without dim_calendar (the inputs have no calendar at all)."""
    lines = pd.DataFrame({"invoice_line_id": [1, 2, 3], "document_type": "INVOICE",
                          "invoice_date": pd.to_datetime(["2026-09-25", "2026-10-20", "2026-10-21"]),
                          "product_id": [1, 1, 1], "customer_id": [1, 1, 1], "quantity": [5.0, 7.0, 11.0]})
    inputs = {"lines": lines, "orders": None, "products": _products(2), "data_from": DATA_FROM, "data_to": DATA_TO}
    assert "calendar" not in inputs
    panel, audit = demand.build_panel(inputs, MONTHS)
    assert list(panel["ids"]) == [1]
    assert panel["y"][0, 29] == 5.0 and panel["y"][0, 30] == 18.0          # Sep 2026: 5; Oct 2026: 7 + 11
    assert audit["units_in_months"] == 23.0
    # the forecast months are calendar months too
    future = [MONTHS[-1] + h for h in range(1, 7)]
    assert [demand.month_name(m) for m in future] == ["Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027", "Mar 2027",
                                                      "Apr 2027"]
    assert future[0].start_time.day == 1 and future[0].end_time.day == 30


def test_a_line_outside_the_complete_months_is_in_no_month():
    lines = pd.DataFrame({"invoice_line_id": [1, 2], "document_type": "INVOICE",
                          "invoice_date": pd.to_datetime(["2026-10-05", "2026-11-03"]),
                          "product_id": [1, 1], "customer_id": [1, 1], "quantity": [5.0, 99.0]})
    panel, audit = demand.build_panel({"lines": lines, "orders": None, "products": _products(2)}, MONTHS)
    assert panel["y"].sum() == 5.0 and audit["lines_outside_months"] == 1


# ------------------------------------------------------------------ returns, negatives, missing codes
def test_notes_services_and_lines_without_a_product_are_left_out_and_counted():
    lines = pd.DataFrame({
        "invoice_line_id": range(1, 10),
        "document_type": ["INVOICE", "INVOICE", "CREDIT_NOTE", "DEBIT_NOTE", "INVOICE", "INVOICE", "INVOICE",
                          "INVOICE", "INVOICE"],
        "invoice_date": pd.to_datetime(["2026-10-05"] * 9),
        "product_id": [1, 1, 1, 1, -1, -1, 900, 2, 2],
        "customer_id": 1,
        "quantity": [10.0, 4.0, 3.0, 2.0, 6.0, 0.0, 50.0, 5.0, -8.0]})
    panel, audit = demand.build_panel({"lines": lines, "orders": None, "products": _products(3)}, MONTHS)
    # product 1: its two invoices; the credit note (a return) and the debit note are no demand
    assert list(panel["ids"]) == [1] and panel["y"][0, 30] == 14.0
    assert (audit["credit_note_lines"], audit["credit_note_units"]) == (1, 3.0)
    assert (audit["debit_note_lines"], audit["debit_note_units"]) == (1, 2.0)
    # product_id -1: the goods line is counted, the service line has no units
    assert (audit["no_product_lines"], audit["no_product_units"], audit["no_unit_lines"]) == (1, 6.0, 1)
    assert audit["not_finished_lines"] == 1                               # the raw material is not a finished product
    # product 2: 5 - 8 = -3 in the month -> a negative month is set to 0, and a product without units is not there
    assert audit["negative_invoice_lines"] == 1 and audit["negative_months"] == 1
    assert 2 not in panel["ids"] and (panel["y"] >= 0).all()


def test_a_line_loaded_twice_counts_once_and_look_alikes_are_kept():
    line = {"document_type": "INVOICE", "invoice_number": "I1", "invoice_date": pd.Timestamp("2026-10-05"),
            "product_id": 1, "customer_id": 1, "quantity": 5.0, "unit_price": 10.0, "so_number": 1}
    lines = pd.DataFrame([{**line, "invoice_line_id": 1}, {**line, "invoice_line_id": 1},
                          {**line, "invoice_line_id": 2}])
    panel, audit = demand.build_panel({"lines": lines, "orders": None, "products": _products(2)}, MONTHS)
    assert audit["repeated_line_ids"] == 1 and audit["look_alike_lines"] == 1 and panel["y"][0, 30] == 10.0


# ------------------------------------------------------------------ explicit zeros, classes, fallback
def _panel_of(units_by_product):
    """A panel from {product_id: {month index: units}} (one invoice line on the 10th of each month)."""
    rows = [{"invoice_line_id": i, "document_type": "INVOICE", "invoice_date": MONTHS[m].start_time + pd.Timedelta(days=9),
             "product_id": p, "customer_id": 1, "quantity": float(q)}
            for i, (p, m, q) in enumerate((p, m, q) for p, months in units_by_product.items()
                                          for m, q in months.items())]
    return demand.build_panel({"lines": pd.DataFrame(rows), "orders": None,
                               "products": _products(max(units_by_product))}, MONTHS)[0]


def test_every_month_from_the_first_invoice_on_is_a_row_with_explicit_zeros():
    panel = _panel_of({1: {3: 5, 6: 2}, 2: {29: 4}})
    data = demand.dataset_csv(panel)
    one = data[data["product_id"] == 1]
    assert list(one["month"])[0] == "2024-07" and len(one) == 28           # Jul 2024 .. Oct 2026, none before
    assert one["units"].sum() == 7 and (one["zero_month"] == "Y").sum() == 26
    assert str(one["month_start"].iloc[0]) == "2024-07-01" and str(one["month_end"].iloc[0]) == "2024-07-31"
    assert len(data[data["product_id"] == 2]) == 2                         # Sep and Oct 2026
    # the training rows: a zero month is a target like any other, and a row carries its cutoff date
    rows = demand.training_csv(panel, 30)
    assert set(rows.columns) == {"product_id", "cutoff_date", "months_ahead", "target_month", "target_units"}
    row = rows[(rows["product_id"] == 1) & (rows["cutoff_date"] == datetime.date(2024, 10, 31))
               & (rows["months_ahead"] == 1)]
    assert list(row["target_month"]) == ["2024-11"] and list(row["target_units"]) == [0.0]
    # no row of a product before its first invoice (product 2: first invoice Sep 2026 = month 29)
    assert rows[rows["product_id"] == 2]["cutoff_date"].min() == datetime.date(2026, 9, 30)


def test_the_classes_of_a_product_at_a_cutoff():
    every = {m: 5 for m in range(31)}
    panel = _panel_of({1: every, 2: {m: 3 for m in range(0, 8)}, 3: {m: 2 for m in range(0, 31, 4)},
                       4: {27: 6, 28: 1}, 5: {30: 9}})
    name = lambda t: [demand.CLASSES[c] if c >= 0 else None for c in demand.volume_class(panel, t)]   # noqa: E731
    assert name(30) == ["high-volume", "dormant", "intermittent", "new", "new"]
    # at month 19: product 2 sold last in month 7 = exactly 12 months without units -> dormant; 4 and 5 not sold yet
    assert name(19) == ["high-volume", "dormant", "intermittent", None, None]
    assert name(18)[1] == "intermittent"
    assert name(5) == ["high-volume", "high-volume", "intermittent", None, None]
    assert name(4)[0] == "new"                                             # 5 months since its first invoice


def test_the_fallback_rule_for_new_and_dormant_products():
    every = {m: 6 for m in range(31)}
    panel = _panel_of({1: every, 3: every, 5: {29: 9, 30: 3},              # 1, 3, 5: family 'Coolant pumps'
                       2: {m: 3 for m in range(0, 8)}, 4: {0: 2, 14: 4, 22: 1}})
    simple = demand.simple_methods(panel, 30)
    fallback = simple[demand.FALLBACK]
    row = {int(p): i for i, p in enumerate(panel["ids"])}
    # new product 5: 2 months of its own (12 units) + 3 months of its family's usual product
    usual = (6 + 6 + (9 + 3) / 2) / 3                                      # the family's average of the last 12 months
    assert fallback[row[5], 0] == pytest.approx((12 + demand.NEW_SHRINK * usual) / (2 + demand.NEW_SHRINK))
    assert (fallback[row[5]] == fallback[row[5], 0]).all()
    # dormant product 2: the usual restart rate of dormant products (months up to the cutoff only), per months ahead
    assert fallback[row[2], 0] == pytest.approx(demand.restart_rate(panel, 30, 1))
    # product 4 was dormant at months 12 and 13 and sold 4 in month 14: that is in the rate of 1 and 2 months ahead
    assert demand.restart_rate(panel, 30, 1) > 0 and demand.restart_rate(panel, 13, 1) == 0.0
    # the others: the 12-month average
    assert fallback[row[1], 3] == 6.0 and simple[demand.MA12][row[4], 0] == pytest.approx(1 / 12)
    # a moving average of a young product is over its own months only (2 months, not 6)
    assert simple[demand.MA6][row[5], 0] == 6.0 and simple[demand.LAST][row[5], 0] == 3.0
    # same month last year; a product without a year of history: its own average
    assert simple[demand.SEASONAL][row[4], 1] == 0.0 and simple[demand.SEASONAL][row[5], 0] == 6.0
    panel_b = _panel_of({1: {**every, 19: 40}})
    assert demand.simple_methods(panel_b, 30)[demand.SEASONAL][0, 0] == 40.0   # Nov 2026 <- Nov 2025 (month 19)


def test_a_product_not_sold_yet_is_in_no_row_of_an_earlier_cutoff(few_rounds):
    panel = _panel_of({**{p: {m: 4 + p for m in range(31)} for p in range(1, 9)}, 9: {26: 5, 30: 2}})
    assert demand.volume_class(panel, 20)[-1] == -1
    _, _, keys = demand.training_rows(panel, 30)
    nine = keys["row"] == 8
    assert keys["cutoff"][nine].min() == 26                                # from its first invoice month on
    frame = demand.backtest(panel, origins=[20, 27])
    assert 8 not in set(frame[frame["cutoff"] == 20]["row"]) and 8 in set(frame[frame["cutoff"] == 27]["row"])
    assert set(frame[(frame["cutoff"] == 27) & (frame["row"] == 8)]["class"]) == {demand.CLASSES.index("new")}


# ------------------------------------------------------------------ open orders as of a cutoff
def test_open_orders_are_what_was_ordered_and_not_invoiced_on_the_cutoff_day():
    """40 ordered on 20-Oct: 15 invoiced on 28-Oct, 25 on 03-Nov -> 25 open at the end of October, whatever the
    order's status is today; an order nobody invoiced within 31 days is not open any more."""
    invoice = lambda i, day, qty: {"invoice_line_id": i, "document_type": "INVOICE", "invoice_date": pd.Timestamp(day),  # noqa: E731
                                   "product_id": 1, "customer_id": 1, "quantity": qty, "so_number": 7,
                                   "so_date": pd.Timestamp("2026-10-20")}
    lines = pd.DataFrame([invoice(1, "2026-10-28", 15.0), invoice(2, "2026-11-03", 25.0),
                          {**invoice(3, "2026-08-10", 1.0), "so_number": 1, "so_date": pd.Timestamp("2026-08-03")}])
    orders = pd.DataFrame({"so_number": [7, 8, 1, 9], "product_id": [1, 1, 1, 1], "quantity": [40.0, 12.0, 1.0, 5.0],
                           "order_date": pd.to_datetime(["2026-10-20", "2026-09-05", "2026-08-03", "2026-11-02"]),
                           "status": ["Closed", "Open", "Closed", "Open"]})
    months = demand.calendar_months(DATA_FROM, datetime.date(2026, 11, 30))
    inputs = {"lines": lines, "orders": orders, "products": _products(2)}
    panel, _ = demand.build_panel(inputs, months)
    assert panel["open"][0, 30] == 25.0                                    # end of Oct: 40 - 15; the Sep order is too old
    assert panel["open"][0, 29] == 12.0                                    # end of Sep: the order of 05-Sep, 25 days old
    assert panel["open"][0, 31] == 5.0                                     # end of Nov: order 7 is done, 9 is open
    # the same number from the raw rows as they were on 31-Oct, and with every status turned around
    cut = _as_of(lines, orders, pd.Timestamp("2026-10-31"))
    then, _ = demand.build_panel({**inputs, "lines": cut[0], "orders": cut[1]}, months[:31])
    assert then["open"][0, 30] == 25.0
    flipped = orders.assign(status=["Canceled", "Closed", "Open", "Canceled"])
    assert (demand.build_panel({**inputs, "orders": flipped}, months)[0]["open"] == panel["open"]).all()
    assert panel["intake"][0, 30] == 40.0 and panel["intake"][0, 29] == 12.0


# ------------------------------------------------------------------ no leak: the raw rows after a cutoff change nothing
def _changed_after(lines, orders, cutoff, seed=99):
    """Other raw rows after the cutoff: the later invoice lines and orders are thrown away and made new with another
    seed (other quantities, other zero months, other prices), each later product sells in other months, a product
    that was not there appears, and the status of every order - also the old ones - is turned around."""
    months_after = MONTHS[MONTHS.end_time.normalize() > cutoff]
    new_lines, new_orders = _raw(n=26, seed=seed, months=months_after, first_line_id=10 ** 6, so_start=10 ** 6)
    new_orders = new_orders[new_orders["order_date"] > cutoff]     # an order dated before the cutoff was known then
    new_lines["unit_price"] *= 3.7
    new_lines["taxable_value"] *= 3.7
    kept_lines, kept_orders = _as_of(lines, orders, cutoff)
    # an old order that is invoiced after the cutoff after all (it was open on the cutoff day in both worlds)
    kept_orders = kept_orders.assign(status="Canceled")
    return (pd.concat([kept_lines, new_lines], ignore_index=True),
            pd.concat([kept_orders, new_orders.assign(status="Open")], ignore_index=True))


def _by_product(panel, values, t):
    """{product id: its row of `values`} for the products in the data at cutoff t."""
    known = panel["first"] <= t
    return {int(pid): values[i] for i, pid in enumerate(panel["ids"]) if known[i]}


def _same(a, b):
    assert a.keys() == b.keys()
    for key in a:
        np.testing.assert_array_equal(np.asarray(a[key], dtype=float), np.asarray(b[key], dtype=float))


@pytest.mark.parametrize("t", [13, 20, 24])
def test_nothing_made_at_a_cutoff_reads_a_raw_row_after_it(raw, few_rounds, t):
    lines, orders = raw
    cutoff = demand.cutoff_date(MONTHS, t)
    full, _ = demand.build_panel(_inputs(lines, orders), MONTHS)
    cut_lines, cut_orders = _as_of(lines, orders, cutoff)
    then, _ = demand.build_panel(_inputs(cut_lines, cut_orders), MONTHS[: t + 1])       # the raw rows as of the cutoff
    other_lines, other_orders = _changed_after(lines, orders, cutoff)
    other, _ = demand.build_panel(_inputs(other_lines, other_orders, n=26), MONTHS)     # another future
    # the later rows really are different: other quantities, other zero months, other prices
    later = slice(t + 1, None)
    ids = [p for p in full["ids"] if p in set(other["ids"])]
    pick = lambda panel: panel["y"][[list(panel["ids"]).index(p) for p in ids]][:, later]   # noqa: E731
    assert ((pick(full) == 0) != (pick(other) == 0)).any() and (pick(full) != pick(other)).mean() > 0.3
    assert len(other["ids"]) > len(then["ids"])

    for panel in (then, other):
        _same(_by_product(full, demand.volume_class(full, t), t), _by_product(panel, demand.volume_class(panel, t), t))
        for h in range(1, demand.HORIZON + 1):
            _same(_by_product(full, demand.features(full, t, h), t), _by_product(panel, demand.features(panel, t, h), t))
        # the training rows of the model made at t: the same rows, features and targets
        (xa, ya, ka), (xb, yb, kb) = demand.training_rows(full, t), demand.training_rows(panel, t)
        np.testing.assert_array_equal(full["ids"][ka["row"]], panel["ids"][kb["row"]])
        np.testing.assert_array_equal(ka["cutoff"], kb["cutoff"])
        np.testing.assert_array_equal(ka["h"], kb["h"])
        np.testing.assert_array_equal(xa, xb)
        np.testing.assert_array_equal(ya, yb)
        assert (ka["cutoff"] + ka["h"]).max() == t                         # no target month after the cutoff
    # every method's forecast and the quantile models, made at t
    got_full, got_then, got_other = (demand.forecast_at(p, t) for p in (full, then, other))
    for got, panel in ((got_then, then), (got_other, other)):
        for method in demand.METHODS:
            _same(_by_product(full, got_full["methods"][method], t), _by_product(panel, got["methods"][method], t))
        for key in ("q10", "q90"):
            _same(_by_product(full, got_full[key], t), _by_product(panel, got[key], t))
    # and the forecast that would have been written at t (chosen methods and widths given)
    chosen = {name: demand.GLOBAL for name in demand.CLASSES}
    widths = {name: {pct: {h: (1.3, 2.1) for h in range(1, 7)} for pct in demand.LEVELS} for name in demand.CLASSES}
    a, b = demand.final_forecast(full, chosen, widths, t), demand.final_forecast(other, chosen, widths, t)
    for key in ("forecast", "low", "high", "low95", "high95"):
        _same(_by_product(full, a[key], t), _by_product(other, b[key], t))


def test_the_features_change_when_a_row_before_the_cutoff_changes(raw):
    """The no-leak test above would also pass for features that read nothing: they do read the months up to t."""
    lines, orders = raw
    full, _ = demand.build_panel(_inputs(lines, orders), MONTHS)
    changed = lines.copy()
    changed.loc[changed["invoice_date"] <= demand.cutoff_date(MONTHS, 20), "quantity"] *= 2
    other, _ = demand.build_panel(_inputs(changed, orders), MONTHS)
    assert not np.array_equal(demand.features(full, 20, 1), demand.features(other, 20, 1))
    last_month = demand.FEATURES.index("units_last_month")
    np.testing.assert_array_equal(demand.features(full, 20, 1)[:, last_month], full["y"][:, 20])
    # the same month last year of the TARGET month: cutoff 20 (Dec 2025), 2 months ahead = Feb 2026 <- Feb 2025
    year_ago = demand.FEATURES.index("same_month_last_year")
    np.testing.assert_array_equal(demand.features(full, 20, 2)[:, year_ago], full["y"][:, 10])
    assert demand.features(full, 20, 2)[0, demand.FEATURES.index("month_of_year")] == 2


def test_the_backtest_scores_a_forecast_against_the_month_it_was_made_for(raw, few_rounds):
    """A forecast of cutoff t, h months ahead is compared with month t + h - counted here straight from the raw
    invoice lines, not from the panel."""
    lines, orders = raw
    panel, _ = demand.build_panel(_inputs(lines, orders), MONTHS)
    frame = demand.backtest(panel, origins=[22, 28])
    assert sorted(frame["cutoff"].unique()) == [22, 28] and frame["h"].max() == 6
    assert sorted(frame[frame["cutoff"] == 28]["h"].unique()) == [1, 2]    # months 29 and 30 are there, 31 is not
    month_of_line = lines["invoice_date"].dt.to_period("M")
    for (cutoff, h), rows in frame.groupby(["cutoff", "h"]):
        target = MONTHS[cutoff + h]
        counted = lines[month_of_line == target].groupby("product_id")["quantity"].sum()
        ids = panel["ids"][rows["row"].to_numpy()]
        np.testing.assert_array_equal(rows["actual"].to_numpy(), counted.reindex(ids).fillna(0.0).to_numpy())
        assert (rows["target"] == cutoff + h).all()
        # the simple rule 'last month' is the cutoff month itself
        last = lines[month_of_line == MONTHS[cutoff]].groupby("product_id")["quantity"].sum()
        np.testing.assert_array_equal(rows[demand.LAST].to_numpy(), last.reindex(ids).fillna(0.0).to_numpy())
    # the periods: a target month among the last 6 (25 .. 30) is the final test
    assert set(frame[frame["target"] >= 25]["period"]) == {"FINAL_TEST"}
    assert set(frame[frame["target"] < 25]["period"]) == {"SELECTION"}


# ------------------------------------------------------------------ metrics and the choice
def test_the_metrics_and_their_zero_denominators():
    got = demand.metrics([10, 0, 5], [8, 1, 9])
    assert got["n_values"] == 3 and got["mae"] == pytest.approx(7 / 3)
    assert got["wape_pct"] == pytest.approx(7 / 15 * 100)
    assert got["bias_units"] == pytest.approx(1.0) and got["bias_pct"] == pytest.approx(3 / 15 * 100)
    assert demand.metrics([10, 10], [7, 7])["bias_pct"] == pytest.approx(-30.0)      # signed: too low
    nothing_sold = demand.metrics([0, 0], [1, 3])
    assert nothing_sold["wape_pct"] is None and nothing_sold["bias_pct"] is None      # no division by zero
    assert nothing_sold["mae"] == 2.0 and nothing_sold["bias_units"] == 2.0
    empty = demand.metrics([], [])
    assert empty == {"n_values": 0, "actual_units": 0.0, "forecast_units": 0.0, "mae": None, "wape_pct": None,
                     "bias_units": None, "bias_pct": None}


def _frame(rows=400, seed=2):
    """Backtest rows by hand: cutoffs 12 .. 29, the class by product; the models are good in the selection period."""
    rng = np.random.default_rng(seed)
    parts = []
    for t in range(12, 30):
        for h in range(1, min(6, 30 - t) + 1):
            n = rows // 20
            actual = rng.poisson(8, n).astype(float)
            part = {"cutoff": t, "h": h, "target": t + h, "row": np.arange(n), "class": np.arange(n) % 4,
                    "actual": actual, "q10": np.clip(actual - 4, 0, None), "q90": actual + 4, "family": "GCI"}
            for i, method in enumerate(demand.METHODS):
                part[method] = np.clip(actual + rng.normal(0, 1 + i % 4, n), 0, None)
            part[demand.LAST] = actual * 0.5                               # biased: too low by half
            parts.append(pd.DataFrame(part))
    frame = pd.concat(parts, ignore_index=True)
    frame["period"] = np.where(frame["target"] >= 25, "FINAL_TEST", "SELECTION")
    return frame


def test_the_choice_follows_the_written_criteria():
    frame = _frame()
    selection = frame["period"] == "SELECTION"
    intermittent, new, dormant = (frame["class"] == demand.CLASSES.index(c) for c in ("intermittent", "new", "dormant"))
    # high-volume: the direct model is exact, every simple method is far off -> the model
    frame.loc[frame["class"] == 0, demand.DIRECT] = frame.loc[frame["class"] == 0, "actual"]
    # intermittent: the model is only 0.5 point better than the 6-month average -> the simple method
    frame.loc[intermittent, demand.MA6] = frame.loc[intermittent, "actual"] + np.where(np.arange(intermittent.sum()) % 2, 0.8, -0.8)
    frame.loc[intermittent, demand.GLOBAL] = frame.loc[intermittent, "actual"] + np.where(np.arange(intermittent.sum()) % 2, 0.76, -0.76)
    for method in set(demand.METHODS) - {demand.MA6, demand.GLOBAL}:
        frame.loc[intermittent, method] = frame.loc[intermittent, "actual"] + 3
    # new: the lowest WAPE is a method that is 30 % too low -> not eligible; the next one wins
    frame.loc[new, demand.MA3] = frame.loc[new, "actual"] * 0.7
    for method in set(demand.METHODS) - {demand.MA3, demand.FALLBACK}:
        frame.loc[new, method] = frame.loc[new, "actual"] * 0.4
    frame.loc[new, demand.FALLBACK] = frame.loc[new, "actual"] + np.where(np.arange(new.sum()) % 2, 4.0, -4.0)
    # dormant: nothing sold at all -> no WAPE; the simple method with the lowest MAE
    frame.loc[dormant, "actual"] = 0.0
    for method in demand.METHODS:
        frame.loc[dormant, method] = 2.0
    frame.loc[dormant, demand.MA12] = 0.1
    frame.loc[dormant, demand.GLOBAL] = 0.0
    chosen, why = demand.choose(frame)
    assert chosen == {"high-volume": demand.DIRECT, "intermittent": demand.MA6, "new": demand.FALLBACK,
                      "dormant": demand.MA12}
    assert "not more than 1 point better" in why["intermittent"] and "no units sold" in why["dormant"]
    assert selection.any()


def test_the_final_test_takes_no_part_in_the_choice_or_the_tested_widths():
    frame = _frame()
    chosen, _ = demand.choose(frame)
    other = frame.copy()
    final = other["period"] == "FINAL_TEST"
    rng = np.random.default_rng(0)
    other.loc[final, "actual"] = rng.poisson(40, final.sum()) * rng.integers(0, 2, final.sum())   # other sizes, zeros
    for method in demand.METHODS:
        other.loc[final, method] = rng.random(final.sum()) * 100
    other.loc[final, ["q10", "q90"]] = 0.0
    assert demand.choose(other)[0] == chosen
    # the widths that are tested: set at the last month of the selection period (24), from errors known then
    a, b = demand.add_system(frame, chosen), demand.add_system(other, chosen)
    scores_a, scores_b = demand.range_scores(a)[0], demand.range_scores(b)[0]
    assert demand.widths_at(scores_a, 24) == demand.widths_at(scores_b, 24)
    assert demand.widths_at(scores_a, 30) != demand.widths_at(scores_b, 30)      # the later errors do count later
    # a width for month t reads only scores of forecasts whose target month is <= t
    late = {name: {side: {key: values * 50 if key[0] + key[1] > 20 else values for key, values in per.items()}
                   for side, per in sides.items()} for name, sides in scores_a.items()}
    assert demand.widths_at(late, 20) == demand.widths_at(scores_a, 20)
    assert demand.widths_at(late, 21) != demand.widths_at(scores_a, 21)
    # the selected system: per row the forecast of the method chosen for its class
    for index, name in enumerate(demand.CLASSES):
        rows = a[a["class"] == index]
        np.testing.assert_array_equal(rows["system"].to_numpy(), rows[chosen[name]].to_numpy())


# ------------------------------------------------------------------ the ranges
def test_each_side_of_a_range_has_its_own_score():
    low, high = demand.base_range(np.array([10.0, 10.0, 0.2, 100.0]), np.array([6.0, 12.0, 0.0, 95.0]),
                                  np.array([18.0, 9.0, 0.0, 104.0]))
    # the quantile models as they are, but each side at least the square root of the forecast (never under 0)
    np.testing.assert_allclose(low, [6.0, 10 - 10 ** 0.5, 0.0, 90.0])
    np.testing.assert_allclose(high, [18.0, 10 + 10 ** 0.5, 0.2 + 0.2 ** 0.5, 110.0])
    down, up = demand.side_scores(np.array([8.0, 14.0, 10.0, 26.0]), np.full(4, 10.0), np.full(4, 6.0), np.full(4, 18.0))
    np.testing.assert_allclose(down, [0.5, 0.0, 0.0, 0.0])                 # 2 of the 4 down to the low end
    np.testing.assert_allclose(up, [0.0, 0.5, 0.0, 2.0])                   # 26 = twice as far as the high end
    lo, hi = demand.stretch(np.array([10.0]), np.array([6.0]), np.array([18.0]), (4.0, 2.0))
    assert lo[0] == 0.0 and hi[0] == 26.0                                  # never below 0; the sides move alone
    # a month that sold nothing has a down score of exactly 1 with a low end of 0 and no up score at all
    down, up = demand.side_scores(np.array([0.0]), np.array([0.4]), np.array([0.0]), np.array([1.5]))
    assert (down[0], up[0]) == (1.0, 0.0)
    assert demand.side_share(80) == 90 and demand.side_share(95) == 97.5


def test_a_width_needs_enough_earlier_errors():
    rng = np.random.default_rng(1)
    scores = {(s, h): rng.random(30) * 2 for s in range(12, 24) for h in range(1, 7)}
    assert demand.held_width(scores, 12, 90) == {h: None for h in range(1, 7)}     # nothing known yet
    # month 15: cutoffs 12, 13, 14 are known for 1 month ahead - 3 is under the 4 needed, also all together
    assert demand.held_width(scores, 15, 90)[1] is None
    # month 17: 5 cutoffs for 1 month ahead (its own factor); 6 months ahead has none of its own -> all together
    got = demand.held_width(scores, 17, 90)
    own = np.sort(np.concatenate([scores[(s, 1)] for s in range(12, 17)]))
    assert got[1] == own[int(np.ceil((len(own) + 1) * 0.9)) - 1]
    assert got[6] is not None and got[6] != got[1]
    # too few scores for the 97.5 % side: no factor - so no 95 % range
    few = {(s, 1): np.array([0.5]) for s in range(12, 20)}
    assert demand.held_width(few, 30, 97.5)[1] is None and demand.held_width(few, 30, 80)[1] == 0.5


def test_coverage_counts_the_months_that_sold_apart_and_a_factor_of_1_is_not_calibrated():
    """8 of 10 product-months sell nothing and are held by any range from 0; of the 2 that sold, 1 is above the
    high end: 90 % of all, 50 % of those that sold."""
    rows = []
    for target in range(25, 31):
        for i in range(10):
            actual = 0.0 if i < 8 else 3.0 if i == 8 else 9.0
            rows.append({"cutoff": target - 1, "h": 1, "target": target, "row": i, "class": 1, "actual": actual,
                         "system": 1.0, "q10": 0.0, "q90": 4.0, "period": "FINAL_TEST"})
    frame = pd.DataFrame(rows)
    scores, down, up = demand.range_scores(frame)
    unchanged = {name: {pct: {h: (1.0, 1.0) for h in range(1, 7)} for pct in demand.LEVELS} for name in demand.CLASSES}
    cells = demand.coverage_cells(frame, down, up, unchanged)
    cell = cells[("VOLUME_CLASS", "intermittent", 80, 1)]
    assert (cell["hits"], cell["tested"], cell["hits_sold"], cell["tested_sold"]) == (54, 60, 6, 12)
    assert (cell["above"], cell["below"], len(cell["months"])) == (6, 0, 6) and not cell["changed"]
    table = demand.coverage_rows(cells, unchanged, MONTHS, 24, DATA_TO, None)
    row = next(r for r in table if r["segment"] == "intermittent" and r["interval_pct"] == 80 and r["months_ahead"] == 1)
    assert (row["coverage_pct"], row["coverage_sold_pct"]) == (90, None)   # 12 sold values: too few for a %
    assert row["calibrated"] == "N" and row["enough_data"] == "Y" and row["tested_months"] == 6
    assert (row["low_factor"], row["high_factor"], row["avg_width_units"]) == (1.0, 1.0, 4.0)
    assert (row["tested_from_month"], row["tested_to_month"], row["widths_from_errors_to"]) == (
        "May 2026", "Oct 2026", "Apr 2026")
    # a wider high side holds the 9 too: calibrated, 100 %
    wider = {name: {pct: {h: (1.0, 3.0) for h in range(1, 7)} for pct in demand.LEVELS} for name in demand.CLASSES}
    cell = demand.coverage_cells(frame, down, up, wider)[("OVERALL", "all products", 80, 0)]
    assert (cell["hits"], cell["hits_sold"], cell["changed"]) == (60, 12, True)
    # no widths (too few earlier errors): nothing is tested, no percentage
    none = {name: {pct: {h: None for h in range(1, 7)} for pct in demand.LEVELS} for name in demand.CLASSES}
    empty = demand.coverage_rows(demand.coverage_cells(frame, down, up, none), none, MONTHS, 24, DATA_TO, None)
    assert all(r["tested"] == 0 and r["coverage_pct"] is None and r["calibrated"] == "N" for r in empty)
    # few months: hits and tested, but no percentage
    short = frame[frame["target"] <= 27]
    _, down, up = demand.range_scores(short)
    cell_rows = demand.coverage_rows(demand.coverage_cells(short, down, up, wider), wider, MONTHS, 24, DATA_TO, None)
    row = next(r for r in cell_rows if r["segment"] == "all products" and r["interval_pct"] == 80 and r["months_ahead"] == 0)
    assert (row["tested"], row["tested_months"], row["coverage_pct"], row["enough_data"]) == (30, 3, None, "N")


def test_the_bounds_are_rounded_and_in_order():
    nan = np.nan
    f, lo, hi, lo95, hi95 = demand.ordered_bounds(
        np.array([2.04, 0.0, 5.0, 3.0, -1.0]), np.array([2.06, 0.0, 7.0, -2.0, 0.0]), np.array([2.01, 0.0, 4.0, 9.0, 0.0]),
        np.array([2.5, 0.0, nan, 1.0, 0.0]), np.array([1.0, 0.0, nan, 8.0, 0.0]))
    assert list(f) == [2.0, 0.0, 5.0, 3.0, 0.0]
    assert (lo <= f).all() and (f <= hi).all() and (lo >= 0).all()
    assert np.isnan(lo95[2]) and np.isnan(hi95[2])                         # no 95 % range stays none
    keep = ~np.isnan(lo95)
    assert (lo95[keep] <= lo[keep]).all() and (hi95[keep] >= hi[keep]).all() and (lo95[keep] >= 0).all()
    assert (lo[3], hi95[3]) == (0.0, 9.0)


# ------------------------------------------------------------------ the run
SAVED = {}


@pytest.fixture(scope="module")
def demand_run(raw):
    lines, orders = raw
    notes = lines.head(6).assign(document_type="CREDIT_NOTE", invoice_line_id=range(10 ** 7, 10 ** 7 + 6))
    no_code = lines.head(3).assign(product_id=-1, invoice_line_id=range(2 * 10 ** 7, 2 * 10 ** 7 + 3))
    inputs = _inputs(pd.concat([lines, notes, no_code], ignore_index=True), orders)
    rounds, demand.MAX_ITER = demand.MAX_ITER, FEW_ROUNDS
    try:
        run_at = datetime.datetime(2026, 12, 10, 12, 0)
        tables, metric, summary = demand.run(inputs, DATA_TO, run_at, lambda frame, name: SAVED.update({name: frame}))
    finally:
        demand.MAX_ITER = rounds
    return tables, metric, summary, inputs


def test_the_run_gives_six_calendar_months_per_product(demand_run):
    tables, metric, summary, inputs = demand_run
    rows = tables[demand.TABLE]
    assert set(tables) == {demand.TABLE, demand.MODELS_TABLE, demand.COVERAGE_TABLE}
    for table, table_rows in tables.items():
        assert table_rows and all(set(row) <= set(table.column_names) for row in table_rows), table.name
    frame = pd.DataFrame(rows)
    assert len(frame) == 24 * 6 and frame["product_id"].nunique() == 24    # every product that ever sold; no -1, no RM
    assert -1 not in set(frame["product_id"]) and 900 not in set(frame["product_id"])
    assert list(frame["forecast_id"]) == list(range(1, len(frame) + 1))
    one = frame[frame["product_id"] == 1]
    assert list(one["forecast_month"]) == ["Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027", "Mar 2027", "Apr 2027"]
    assert list(one["months_ahead"]) == [1, 2, 3, 4, 5, 6]
    assert [str(d) for d in one["month_start"]][:2] == ["2026-11-01", "2026-12-01"]      # never the 21st
    assert [str(d) for d in one["month_end"]][:2] == ["2026-11-30", "2026-12-31"]
    assert set(frame["train_cutoff"]) == {datetime.date(2026, 10, 31)} and set(frame["data_to"]) == {DATA_TO}
    assert set(frame["model_version"]) == {"demand-1.0/2026-10"}
    assert one["product_code"].iloc[0] == "FG00001" and one["product_family"].iloc[0] == "Coolant pumps"
    assert frame[frame["product_id"] == 7]["product_family"].isna().all()   # no category in the item master
    # the classes at the cutoff
    classes = frame.drop_duplicates("product_id").set_index("product_id")["volume_class"]
    assert classes[1] == "high-volume" and classes[2] == "dormant" and classes[24] == "new" and classes[21] == "new"
    assert "intermittent" in set(classes)
    assert metric[0].startswith("final test WAPE %") and metric[1] is not None
    assert set(SAVED) == {"demand_monthly_units.csv", "demand_training_rows.csv", "demand_model_comparison.csv"}
    assert demand.trained_on(inputs, DATA_TO, rows) == (
        "31 complete calendar months Apr 2024 - Oct 2026 (invoiced units per finished product and calendar month, "
        "sales orders)")
    text = "\n".join(summary)
    assert "credit notes 6 lines" in text and "goods lines without a product 3" in text
    assert "SELECTION = target months May 2025 .. Apr 2026" in text and "FINAL TEST = target months May 2026 .. Oct 2026" in text
    assert "rolling cutoffs Apr 2025 .. Sep 2026 (18 cutoffs" in text and "no guarantee" in text


def test_the_bounds_of_every_row_are_in_order(demand_run):
    frame = pd.DataFrame(demand_run[0][demand.TABLE])
    assert (frame["forecast_units"] >= 0).all() and (frame["low_units"] >= 0).all()
    assert (frame["low_units"] <= frame["forecast_units"]).all()
    assert (frame["forecast_units"] <= frame["high_units"]).all()
    wide = frame[frame["low_units_95"].notna()]
    assert len(wide) and wide["high_units_95"].notna().all()
    assert (wide["low_units_95"] <= wide["low_units"]).all() and (wide["low_units_95"] >= 0).all()
    assert (wide["high_units"] <= wide["high_units_95"]).all()
    assert frame[frame["low_units_95"].isna()]["high_units_95"].isna().all()
    assert (frame["forecast_units"].round(1) == frame["forecast_units"]).all()


def test_an_inactive_product_gets_zero_and_fallbacks_are_marked(demand_run):
    frame = pd.DataFrame(demand_run[0][demand.TABLE])
    inactive = frame[frame["product_id"] == 4]                              # is_active 'N' in the item master
    assert (inactive[["forecast_units", "low_units", "high_units"]] == 0).all().all()
    assert set(inactive["method"]) == {demand.INACTIVE_METHOD} and set(inactive["is_fallback"]) == {"Y"}
    assert inactive["low_units_95"].isna().all()
    rest = frame[frame["product_id"] != 4]
    assert set(rest["method"]) <= set(demand.METHODS)
    assert ((rest["method"] == demand.FALLBACK) == (rest["is_fallback"] == "Y")).all()
    # one method per class
    assert (rest.groupby("volume_class")["method"].nunique() == 1).all()


def test_the_models_table_of_the_run(demand_run):
    frame = pd.DataFrame(demand_run[0][demand.MODELS_TABLE])
    assert set(frame["period"]) == {"SELECTION", "FINAL_TEST"}
    assert set(frame["method"]) == set(demand.METHODS) | {demand.SYSTEM}
    assert set(frame["segment_type"]) == {"OVERALL", "HORIZON", "FAMILY", "VOLUME_CLASS", "TOTAL"}
    assert set(frame[frame["segment_type"] == "HORIZON"]["segment"]) == {"1", "2", "3", "4", "5", "6"}
    assert set(frame[frame["segment_type"] == "FAMILY"]["segment"]) == {"Coolant pumps", "GCI", "(no category)"}
    selection = frame[frame["period"] == "SELECTION"].iloc[0]
    assert (selection["period_from_month"], selection["period_to_month"]) == ("May 2025", "Apr 2026")
    assert (str(selection["first_cutoff"]), str(selection["last_cutoff"])) == ("2025-04-30", "2026-03-31")
    final = frame[frame["period"] == "FINAL_TEST"].iloc[0]
    assert (final["period_from_month"], final["period_to_month"]) == ("May 2026", "Oct 2026")
    assert (str(final["first_cutoff"]), str(final["last_cutoff"])) == ("2025-11-30", "2026-09-30")
    # the same product-months for every method; the number of different months next to them
    overall = frame[(frame["segment_type"] == "OVERALL")]
    assert overall.groupby("period")["n_values"].nunique().eq(1).all()
    assert dict(overall.groupby("period")["n_months"].first()) == {"SELECTION": 12, "FINAL_TEST": 6}
    assert set(frame[(frame["segment_type"] == "HORIZON") & (frame["period"] == "FINAL_TEST")]["n_months"]) == {6}
    # chosen: one method per class and period; elsewhere the selected system
    classes = frame[frame["segment_type"] == "VOLUME_CLASS"]
    assert (classes[classes["chosen"] == "Y"].groupby(["period", "segment"]).size() == 1).all()
    rest = frame[frame["segment_type"] != "VOLUME_CLASS"]
    assert set(rest[rest["chosen"] == "Y"]["method"]) == {demand.SYSTEM}
    # the forecast rows use the chosen method of their class
    used = pd.DataFrame(demand_run[0][demand.TABLE]).query("product_id != 4").groupby("volume_class")["method"].first()
    picked = classes[(classes["chosen"] == "Y") & (classes["period"] == "SELECTION")].set_index("segment")["method"]
    assert all(picked[name] == method for name, method in used.items())
    # no percentage where nothing sold; MAE is still there
    blank = frame[frame["actual_units"] == 0]
    assert blank["wape_pct"].isna().all() and blank["bias_pct"].isna().all()
    assert frame[frame["n_values"] > 0]["mae"].notna().all()


def test_the_coverage_table_of_the_run(demand_run):
    frame = pd.DataFrame(demand_run[0][demand.COVERAGE_TABLE])
    assert len(frame) == 5 * 2 * 7                                          # all + 4 classes, 80 / 95, 0 .. 6 months
    assert set(frame["interval_pct"]) == {80, 95} and set(frame["months_ahead"]) == set(range(7))
    assert (frame["hits"] <= frame["tested"]).all() and (frame["hits_sold"] <= frame["tested_sold"]).all()
    assert (frame["tested_sold"] <= frame["tested"]).all() and (frame["hits_sold"] <= frame["hits"]).all()
    assert (frame["hits"] + frame["below_low"] + frame["above_high"] == frame["tested"]).all()
    assert (frame[frame["coverage_pct"].isna()]["enough_data"] == "N").all()
    assert (frame[frame["coverage_pct"].notna()]["enough_data"] == "Y").all()
    everyone = frame[(frame["segment"] == "all products") & (frame["months_ahead"] == 0)].set_index("interval_pct")
    assert everyone.loc[80, "tested"] > 0 and everyone.loc[80, "tested_months"] == 6
    assert everyone.loc[95, "hits"] >= everyone.loc[80, "hits"]             # the wider range holds at least as many
    assert set(frame[frame["tested"] > 0]["widths_from_errors_to"]) == {"Apr 2026"}
    assert set(frame[frame["tested"] > 0]["tested_to_month"]) == {"Oct 2026"}
    # the classes add up to all products
    parts = frame[(frame["segment_type"] == "VOLUME_CLASS") & (frame["months_ahead"] == 0) & (frame["interval_pct"] == 80)]
    assert parts["tested"].sum() == everyone.loc[80, "tested"] and parts["hits"].sum() == everyone.loc[80, "hits"]


def test_too_short_a_history_is_refused():
    lines, orders = _raw(n=6, months=MONTHS[:20])
    inputs = {**_inputs(lines, orders), "data_to": datetime.date(2025, 11, 30)}
    with pytest.raises(ValueError, match="at least 25 complete calendar months"):
        demand.run(inputs, inputs["data_to"], None, lambda *a: None)


# ------------------------------------------------------------------ the runner
def test_the_runner_knows_the_scenario_and_can_run_it_alone(monkeypatch):
    assert demand in run_ml.SCENARIOS and demand.SCENARIO == "demand_forecast"
    assert [t.name for t in demand.TABLES] == ["ml_demand_forecast", "ml_demand_models", "ml_demand_coverage"]
    for table in demand.TABLES:
        db.check_target(db.GOLD_DB, table.name)
        assert table.comment and all(comment for _, _, comment in table.columns)
        assert "COMMENT=" in table.create_sql()
    contract = ["forecast_id", "product_id", "product_code", "product_description", "product_family", "forecast_month",
                "month_start", "month_end", "months_ahead", "forecast_units", "low_units", "high_units", "low_units_95",
                "high_units_95", "method", "is_fallback", "model_version", "train_cutoff", "data_to", "run_at"]
    assert set(contract) <= set(demand.TABLE.column_names)                  # the names the material plan reads
    ran, written = [], {}
    fake = lambda name, table: type(name, (), {                             # noqa: E731
        "SCENARIO": name, "TABLE": table,
        "run": staticmethod(lambda *a: (ran.append(name) or [{"forecast_id": 1}], ("m", 1.0), []))})
    monkeypatch.setattr(run_ml, "SCENARIOS", [fake("sales_forecast", run_ml.forecast.TABLE),
                                              fake("demand_forecast", demand.TABLE)])
    monkeypatch.setattr(db, "gold_engine", lambda: type("E", (), {"dispose": lambda self: None})())
    monkeypatch.setattr(run_ml, "read_inputs", lambda e: {"data_to": DATA_TO, "data_from": DATA_FROM, "lines": [],
                                                          "orders": []})
    monkeypatch.setattr(db, "write_results", lambda results, log_rows, e, **more: (
        written.update(tables=[t.name for t, _ in results], log=[r["scenario"] for r in log_rows], more=more)
        or ({}, 3)))
    run_ml.run(out=lambda line: None, only=["demand_forecast"])
    # alone: its line replaces the scenario's line in the latest run, so the latest run still lists every scenario
    assert ran == ["demand_forecast"] and written == {"tables": ["ml_demand_forecast"], "log": ["demand_forecast"],
                                                      "more": {"same_run": True}}
    run_ml.run(out=lambda line: None)
    assert written["more"] == {} and written["log"] == ["sales_forecast", "demand_forecast"]   # a whole run: a new run
    ran.clear()
    with pytest.raises(SystemExit, match="No such scenario: nonsense"):
        run_ml.run(out=lambda line: None, only=["nonsense"])
    ran.clear()
    run_ml.run(out=lambda line: None, dry_run=True)
    assert ran == ["sales_forecast", "demand_forecast"]


class _LogEngine:
    """An engine that records the statements; MAX(run_id) answers `latest`."""

    def __init__(self, latest):
        self.latest, self.statements, self.inserted = latest, [], []

    def begin(self):
        import contextlib
        engine = self

        class Cursor:
            def execute(self, statement):
                engine.statements.append(statement)

            def close(self):
                pass

        class Conn:
            connection = type("Raw", (), {"cursor": lambda self: Cursor()})()

            def execute(self, statement, *args):
                engine.statements.append((str(statement), *args))
                answer = "ss_gold" if "DATABASE()" in str(statement) else engine.latest
                return type("R", (), {"scalar": lambda self: answer, "fetchall": lambda self: []})()

            def exec_driver_sql(self, statement, data):
                engine.inserted.append((statement, data))

        return contextlib.nullcontext(Conn())


def test_a_scenario_run_alone_replaces_its_line_in_the_latest_run():
    """run_ml.py --only: no new run_id (the latest run would list one scenario only - the Insights page and the
    AI read 'the latest run'); the first run ever is run 1; a whole run is always a new run."""
    row = {"scenario": "demand_forecast", "result_table": "ml_demand_forecast", "rows_written": 6}
    run_id_of = lambda engine: engine.inserted[-1][1][0][0]                 # noqa: E731
    deletes = lambda engine: [s for s in engine.statements if isinstance(s, tuple) and "DELETE" in s[0]]  # noqa: E731
    alone = _LogEngine(latest=10)
    assert db.write_results([], [row], alone, same_run=True)[1] == 10 and run_id_of(alone) == 10
    assert [(s[0].split("WHERE")[1].strip(), s[1]) for s in deletes(alone)] == [
        ("run_id = :run_id AND scenario = :scenario", {"run_id": 10, "scenario": "demand_forecast"})]
    assert "`ss_gold`.`ml_run_log`" in deletes(alone)[0][0]
    whole = _LogEngine(latest=10)
    assert db.write_results([], [row], whole)[1] == 11 and not deletes(whole)
    first = _LogEngine(latest=None)
    assert db.write_results([], [row], first, same_run=True)[1] == 1 and not deletes(first)
