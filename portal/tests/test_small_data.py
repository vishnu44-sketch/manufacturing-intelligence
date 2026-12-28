"""ml/small_data.py (28-Dec): the reduced demo data set - which orders are kept and how the stock ledger follows them.
Pure logic only: no database."""
from collections import Counter
from datetime import date

import pytest

from ml import small_data as sd


def _order(n, month=(2025, 5), customer=1, products=(10,), lines=2, cover=()):
    return {"key": (n, 2025), "month": month, "customer": customer, "products": set(products), "lines": lines,
            "cover": set(cover), "status": "Closed"}


def test_an_order_number_belongs_to_its_financial_year():
    assert sd.order_key(7, date(2025, 3, 31)) == (7, 2024)
    assert sd.order_key(7, date(2025, 4, 1)) == (7, 2025)


def test_month_quotas_keep_the_shape_and_the_exact_sum():
    lines = {(2025, 1): 1000, (2025, 2): 2000, (2025, 3): 3001}
    quotas = sd.month_quotas(lines, 3000)
    assert sum(quotas.values()) == 3000
    assert all(abs(quotas[m] - lines[m] * 3000 / 6001) < 1 for m in lines)
    assert sd.month_quotas(lines, 9999) == lines


def test_products_are_the_most_sold_and_the_forced_ones():
    assert sd.choose_products({1: 5, 2: 9, 3: 5, 4: 1}, {4}, 2) == {2, 1, 4}


def test_customers_head_by_lines_and_tail_with_enough_orders():
    orders = [_order(i, customer=1, lines=9) for i in range(4)] + [_order(i + 10, customer=2) for i in range(3)]
    orders += [_order(20, customer=3), _order(21, customer=-1)]
    assert sd.choose_customers(orders, 1) == ([1], [2])


def test_no_month_goes_over_its_quota_and_the_choice_repeats():
    orders = [_order(i, month=(2025, 1 + i % 3), customer=i % 7, lines=1 + i % 4) for i in range(400)]
    lines = Counter()
    for o in orders:
        lines[o["month"]] += o["lines"]
    quotas = sd.month_quotas(lines, 300)
    kept = sd.choose_orders(orders, quotas, head=[0, 1, 2], tail=[3, 4])
    assert kept == sd.choose_orders(list(reversed(orders)), quotas, head=[0, 1, 2], tail=[3, 4])
    used = Counter()
    for o in orders:
        if o["key"] in kept:
            used[o["month"]] += o["lines"]
    assert all(used[m] <= quotas[m] for m in quotas)
    assert sum(used.values()) >= 295


def test_forced_products_and_covered_values_keep_orders():
    orders = [_order(i, customer=1, products=(10,)) for i in range(200)]
    orders += [_order(900 + i, customer=50 + i, products=(77,)) for i in range(3)]
    orders += [_order(950, customer=99, cover={("state", "GA")})]
    kept = sd.choose_orders(orders, {(2025, 5): 60}, head=[1], tail=[], forced={77})
    assert {(900, 2025), (901, 2025), (902, 2025), (950, 2025)} <= kept


def test_a_named_customer_keeps_every_order():
    orders = [_order(i, customer=1) for i in range(100)] + [_order(500 + i, customer=8) for i in range(6)]
    kept = sd.choose_orders(orders, {(2025, 5): 40}, head=[1], tail=[], always={8})
    assert {(500 + i, 2025) for i in range(6)} <= kept


def test_uninvoiced_orders_only_of_kept_customers_and_products():
    orders = [{**_order(i, customer=i % 2, products=(10 + i % 2,)), "status": "Open"} for i in range(40)]
    kept = sd.choose_uninvoiced(orders, customers={0}, products={10}, share=0.25)
    assert len(kept) == 10 and all(key[0] % 2 == 0 for key in kept)


# ---------- the stock ledger ----------
Q1, Q2 = date(2025, 6, 30), date(2025, 9, 30)


def _row(kind, qty, cum, doc=None, day=None, report=Q1, cost=10.0):
    return {"product_id": 6, "report_date": report, "movement_type_id": kind, "document_no": doc, "posting_date": day,
            "quantity": qty, "unit_cost": cost, "transaction_value": (qty or 0) * cost, "cumulative_qty": cum,
            "cumulative_value": cum * cost}


def _ledger():
    return [_row(2, None, 30.0), _row(1, None, 20.0, "Opening Balance"),
            _row(7, 50.0, 70.0, "SI 1", date(2025, 4, 10)), _row(5, -40.0, 30.0, "IN 2", date(2025, 4, 30)),
            _row(2, None, 25.0, report=Q2), _row(1, None, 30.0, "Opening Balance", report=Q2),
            _row(6, -4.0, 26.0, "IM 3", date(2025, 7, 1), Q2), _row(6, 4.0, 30.0, "IM 3", date(2025, 7, 1), Q2),
            _row(5, -25.0, 5.0, "IN 4", date(2025, 7, 31), Q2), _row(7, 20.0, 25.0, "SI 5", date(2025, 8, 2), Q2)]


@pytest.mark.parametrize("kept", [{(2025, 4): 16, (2025, 7): 10}, {(2025, 4): 40, (2025, 7): 0}, {(2025, 7): 25}])
def test_finished_goods_ledger_follows_the_kept_invoices(kept):
    sold = {(2025, 4): 40, (2025, 7): 25}
    old = _ledger()
    new = sd.rebuild_item(old, sum(kept.values()) / 65, Counter(kept), Counter(sold))
    assert sd.ledger_problems(new, Counter(kept), Counter(sold), sold) == []
    issued = {r["document_no"]: -r["quantity"] for r in new if (r["document_no"] or "").startswith("IN")}
    assert issued == {doc: kept[m] for doc, m in (("IN 2", (2025, 4)), ("IN 4", (2025, 7))) if kept.get(m)}
    assert all(r["quantity"] > 0 for r in new if (r["document_no"] or "").startswith("SI"))
    assert old == _ledger()                                      # the input is not changed


def test_materials_go_down_by_the_share_and_still_add_up():
    new = sd.rebuild_item(_ledger(), 0.5)
    assert sd.ledger_problems(new) == []
    assert [r["cumulative_qty"] for r in new if r["movement_type_id"] == 2] == [15, 13]


def test_the_whole_share_changes_nothing():
    sold = {(2025, 4): 40, (2025, 7): 25}
    assert sd.rebuild_item(_ledger(), 1.0, Counter(sold), Counter(sold)) == _ledger()
    assert sd.rebuild_item(_ledger(), 1.0) == _ledger()


def test_a_wrong_balance_is_reported():
    rows = _ledger()
    rows[3]["cumulative_qty"] = 31.0
    assert sd.ledger_problems(rows)


# ---------- safety ----------

def test_a_second_run_and_a_small_data_set_are_refused():
    assert "already reduced" in sd.refuse_reason({"FULL", "REDUCED"}, 68206, 30000)
    assert "nothing to do" in sd.refuse_reason({"FULL"}, 30000, 30000)
    assert sd.refuse_reason({"FULL"}, 68206, 30000) is None


def test_only_its_own_tables_can_be_dropped():
    assert sd._check("fact_invoice_lines__new") == "`ss_gold`.`fact_invoice_lines__new`"
    assert sd._check("sim_rfqs") and sd._check("ml_customer_risk")
    for name in ("dim_calendar", "ml_run_log", "auth_user", "dim_fx_rates__old"):
        with pytest.raises(SystemExit):
            sd._check(name)
