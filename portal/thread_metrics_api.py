"""The JSON API of the thread metrics (16-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in thread_metrics.py (its module text has every reply shape and METRIC_DEFINITIONS
every formula): fixed SQL on the SIMULATED production thread (sim_* tables) and the REAL invoice freight and stock
date, as the read-only user - no AI call, nothing written.

GET /api/thread/cost?product=FG00849            planned (standard) and actual cost per finished pump by element,
GET /api/thread/cost?order=PO-TP-0015           calibration beside it, REAL freight, three-way match of the lots used
GET /api/thread/cost?serial=SN-TP-0015-001      and work-order material usage (none of the three: every product)
GET /api/thread/metrics?product=&from=&to=      the dashboard metrics, each with formula, source tables, refresh
                                                point, real or synthetic and a breakdown; top delays and overruns
GET /api/thread/make-or-buy?item= | ?product=   in-house against an ASSUMED buy option per machined component
GET /api/thread/definitions                     every formula (no database read)

Before the records are generated: 200 with ready false and not_ready. 400 for a value that cannot be one, 404 for an
unknown product / order / serial / item, 503 with a friendly text in "error" when MySQL cannot be read now - never a
500.
"""
from django.http import JsonResponse

from . import thread_metrics as tm
from .api import _error, api_view


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except tm.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except tm.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except tm.Unavailable:
        return _error(503, tm.MYSQL_DOWN, **{**empty, "error": tm.MYSQL_DOWN})


@api_view(["GET"])
def cost(request):
    """{common, "request", "scope", "elements", "totals", "calibration", "freight", "per_order", "tree", "serial",
    "products", "reconciliation", "notes", "definitions"}; ?product= | ?order= | ?serial=."""
    p = request.GET
    return _answer(lambda: tm.cost(p.get("product", ""), p.get("order", ""), p.get("serial", "")),
                   {**tm.empty(), **tm._empty_cost(p.get("product", ""), p.get("order", ""), p.get("serial", ""))})


@api_view(["GET"])
def metrics(request):
    """{common, "filters", "metrics"}; ?product=&from=&to=."""
    p = request.GET
    return _answer(lambda: tm.metrics(p.get("product", ""), p.get("from", ""), p.get("to", "")),
                   {**tm.empty(), "filters": None, "metrics": []})


@api_view(["GET"])
def make_or_buy(request):
    """{common, "request", "assumptions", "capacity", "total", "shown", "truncated", "items"}; ?item= | ?product=."""
    p = request.GET
    return _answer(lambda: tm.make_or_buy(p.get("item", ""), p.get("product", "")),
                   {**tm.empty(), "request": None, "assumptions": [], "capacity": None, "total": 0, "shown": 0,
                    "truncated": False, "items": []})


@api_view(["GET"])
def definitions(request):
    """{"ready", "synthetic", "error", "elements", "definitions"}."""
    return JsonResponse(tm.definitions())
