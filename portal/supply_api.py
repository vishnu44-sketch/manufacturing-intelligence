"""The JSON API of the supply-path views (15-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in supply.py (its module text has every reply shape): fixed SQL on the SIMULATED
purchasing and subcontracting records (sim_* tables of ml/supply_demo.py), as the read-only user - no AI call,
nothing written.

GET /api/supply                                   per path: counts, quantities, rejections, losses; vendor-held stock;
                                                  invoice totals and three-way-match differences; the checks
GET /api/supply/orders?path=&status=&q=           PO lines and outside-processing orders (newest first, bounded)
GET /api/supply/lot?lot=LOT-RM0011-004            the whole chain of one supplier lot (PO line -> receipt ->
GET /api/supply/lot?osp=OSP-00012                 inspection -> outside processing -> moves -> return -> invoices),
                                                  owner and location at each step; also an open OSP order
GET /api/supply/examples                          one complete transaction per path (+ one open OSP order per path)

Before the records are generated: 200 with ready false and not_ready. 400 for a value that cannot be one, 404 for an
unknown lot / order, 503 with a friendly text in "error" when MySQL cannot be read now - never a 500.
"""
from django.http import JsonResponse

from . import supply
from .api import _error, api_view


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except supply.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except supply.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except supply.Unavailable:
        return _error(503, supply.MYSQL_DOWN, **{**empty, "error": supply.MYSQL_DOWN})


@api_view(["GET"])
def overview(request):
    """{"ready", "synthetic", "error", "note", "not_ready", "lots_table", "as_of", "totals", "paths", "vendor_held",
    "invoices", "match_exceptions", "checks"}."""
    return _answer(supply.overview, {**supply.empty(), "as_of": None, "totals": None, "paths": [], "vendor_held": [],
                                     "invoices": None, "match_exceptions": {"count": 0, "shown": 0, "rows": []},
                                     "checks": []})


@api_view(["GET"])
def orders(request):
    """{..., "filters", "po_lines", "osp_orders"}; ?path=buy|outside_process|direct&status=open|closed&q=."""
    params = request.GET
    nothing = {"total": 0, "shown": 0, "truncated": False, "rows": []}
    return _answer(lambda: supply.orders(params.get("path", ""), params.get("status", ""), params.get("q", "")),
                   {**supply.empty(), "filters": None, "po_lines": nothing, "osp_orders": nothing})


@api_view(["GET"])
def lot(request):
    """{..., "request", "path", "path_key", "open", "lot", "item", "po_line", "purchase_order", "receipts",
    "inspections", "osp", "service_po_line", "moves", "invoices", "steps", "current", "checks"}; ?lot= or ?osp=."""
    return _answer(lambda: supply.lot(request.GET.get("lot", ""), request.GET.get("osp", "")),
                   {**supply.empty(), **supply._empty_chain()})


@api_view(["GET"])
def examples(request):
    """{..., "examples", "open_examples"}."""
    return _answer(supply.examples, {**supply.empty(), "examples": [], "open_examples": []})
