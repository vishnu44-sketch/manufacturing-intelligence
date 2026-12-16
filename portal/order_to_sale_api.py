"""The JSON API of the customer-order-to-sale views (16-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in order_to_sale.py (its module text has every reply shape): fixed SQL on the
SIMULATED order-to-sale records (sim_* tables of ml/order_to_sale_demo.py) and the REAL sales order lines, invoice
lines, credit notes and customers they point at, as the read-only user - no AI call, nothing written.

GET /api/order-to-sale                          the handoff chain with a live gate check per step, roles, KPIs (revenue
                                                REAL, cost SIMULATED then CALIBRATED), the factor spread, real-data gaps
GET /api/order-to-sale/orders?product=&customer=&from=&to=&status=&q=   the real pump order lines (newest first,
                                                bounded) with configuration, invoicing, delivery, on time and margin
GET /api/order-to-sale/order?line=382           one customer order end to end (also ?so=125&fy=2425 or ?invoice=322 /
                                                ?invoice=<invoice number>), with a "chain" list for a timeline
GET /api/order-to-sale/example                  the FG00849 example order through the whole chain
GET /api/order-to-sale/maintenance?machine=     maintenance work orders: downtime, spares, affected operations
GET /api/order-to-sale/capacity?month=&work_centre=   the capacity plan by work centre and month

Before the records are generated: 200 with ready false and not_ready. 400 for a value that cannot be one, 404 for an
unknown order / month / work centre / machine, 503 with a friendly text in "error" when MySQL cannot be read now -
never a 500.
"""
from django.http import JsonResponse

from . import order_to_sale as ots
from .api import _error, api_view


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except ots.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except ots.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except ots.Unavailable:
        return _error(503, ots.MYSQL_DOWN, **{**empty, "error": ots.MYSQL_DOWN})


@api_view(["GET"])
def overview(request):
    """{common, "roles", "chain", "kpis", "calibration", "real_data", "real_data_gaps", "notes", "assumptions",
    "definitions"}."""
    return _answer(ots.overview, {**ots.empty(), "roles": [], "chain": [], "kpis": None, "calibration": None,
                                  "real_data": None, "real_data_gaps": [], "notes": [], "assumptions": [],
                                  "definitions": ots.DEFINITIONS})


@api_view(["GET"])
def orders(request):
    """{common, "filters", "choices", "definition", "rows", "total", "shown", "truncated", "limit", "totals"}."""
    p = request.GET
    return _answer(lambda: ots.orders(p.get("product", ""), p.get("customer", ""), p.get("from", ""), p.get("to", ""),
                                      p.get("status", ""), p.get("q", "")),
                   {**ots.empty(), "filters": None, "choices": None, "rows": [], "total": 0, "shown": 0,
                    "truncated": False, "limit": ots.LIST_LIMIT, "totals": None})


@api_view(["GET"])
def order(request):
    """{common, ORDER VIEW}; ?line= | ?so=[&fy=] | ?invoice=."""
    p = request.GET
    return _answer(lambda: ots.order(p.get("so", ""), p.get("line", ""), p.get("invoice", ""), p.get("fy", "")),
                   {**ots.empty(), **ots._empty_order()})


@api_view(["GET"])
def example(request):
    """{common, ORDER VIEW, "example"}."""
    return _answer(ots.example, {**ots.empty(), **ots._empty_order(), "example": None})


@api_view(["GET"])
def maintenance(request):
    """{common, "filters", "definition", "machines", "work_orders", "totals", "by_machine"}; ?machine=."""
    return _answer(lambda: ots.maintenance(request.GET.get("machine", "")),
                   {**ots.empty(), "filters": None, "machines": [], "work_orders": [], "totals": None,
                    "by_machine": []})


@api_view(["GET"])
def capacity(request):
    """{common, "filters", "definition", "months", "work_centres", "rows", "by_month", "totals"};
    ?month=YYYY-MM&work_centre=."""
    p = request.GET
    return _answer(lambda: ots.capacity(p.get("month", ""), p.get("work_centre", "")),
                   {**ots.empty(), "filters": None, "months": [], "work_centres": [], "rows": [], "by_month": [],
                    "totals": None})
