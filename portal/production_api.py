"""The JSON API of the Production page (production digital thread, stage 4, 14-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in production.py: fixed SQL with driver parameters on the SIMULATED production
records (sim_* tables of ml/production_demo.py) and the REAL stock ledger (the real-data check), as the read-only user;
the traceability view also reads the document registry (app database). No AI call, nothing written.

The views take the same filters: ?product=FG00849&from=2026-01-01&to=2026-10-31&level=finished|subassembly|machined
(all optional; the dates are the order date = the real SI date of the order tree).

GET /api/production                      the tiles, the levels, the filter choices and the reconciliation checks
GET /api/production/material-variance    planned versus issued per component and order (qty and INR, quantity / price
                                         split) + real_check: real MR issues versus real SI receipts per month
GET /api/production/yield                yield and scrap per operation and item, the top scrap / rework reasons
GET /api/production/time                 planned versus actual time per operation, slowest operations and runs, work
                                         centres, order lead times, work in progress
GET /api/production/quality              first-pass acceptance per characteristic and operation, defect codes, open NCs
GET /api/production/cost                 planned versus actual cost per order and per finished unit
GET /api/production/lots?kind=&q=        the finished lots and the supplier lots to pick (kind finished | material)
GET /api/production/trace?lot=FL-TP-0001 a finished lot's order tree with its documents; ?lot=LOT-RM0008-003 a
                                         material lot backwards (where used); 404 for an unknown lot

Before the records are generated: 200 with ready false and not_ready (the missing tables and the command). 400 for a
filter / lot that cannot be one; 503 with a friendly text in "error" when MySQL cannot be read now - never a 500.
"""
from django.http import JsonResponse

from . import production
from .api import _error, api_view


def _answer(request, make, empty):
    """make() as JSON, or the reply's own shape with the problem: 400 bad value, 404 unknown lot, 503 MySQL down."""
    try:
        return JsonResponse(make())
    except production.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except production.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except production.Unavailable:
        return _error(503, production.MYSQL_DOWN, **{**empty, "error": production.MYSQL_DOWN})


def _filtered(request, view, extra):
    params = request.GET
    return _answer(request, lambda: view(params.get("product", ""), params.get("from", ""), params.get("to", ""),
                                         params.get("level", "")),
                   {**production.empty(), "ready": False, **extra})


@api_view(["GET"])
def overview(request):
    """{"ready", "synthetic", "error", "not_ready", "simulated_note", "filters", "choices", "stock_date", "tiles",
    "levels", "checks", "machines", "wip_note"}."""
    return _filtered(request, production.overview, {"choices": None, "tiles": None, "levels": [], "checks": [],
                                                    "machines": []})


@api_view(["GET"])
def material_variance(request):
    """{..., "definition", "totals", "components", "orders", "real_check"}."""
    return _filtered(request, production.material_variance, {"totals": None, "components": [], "orders": [],
                                                             "real_check": None})


@api_view(["GET"])
def yields(request):
    """{..., "definition", "by_operation", "by_item", "levels", "reasons"}."""
    return _filtered(request, production.yields, {"by_operation": [], "by_item": [], "levels": [], "reasons": []})


@api_view(["GET"])
def times(request):
    """{..., "definition", "by_operation", "slowest_operations", "slowest_runs", "work_centres", "lead_times", "wip"}."""
    return _filtered(request, production.times, {"by_operation": [], "slowest_operations": [], "slowest_runs": [],
                                                 "work_centres": [], "lead_times": [], "wip": None})


@api_view(["GET"])
def quality(request):
    """{..., "definition", "totals", "by_characteristic", "by_operation", "defects", "open_ncs"}."""
    return _filtered(request, production.quality, {"totals": None, "by_characteristic": [], "by_operation": [],
                                                   "defects": [], "open_ncs": []})


@api_view(["GET"])
def cost(request):
    """{..., "definition", "totals", "orders", "per_unit"}."""
    return _filtered(request, production.cost, {"totals": None, "orders": [], "per_unit": []})


@api_view(["GET"])
def lots(request):
    """{..., "finished_lots", "material_lots", "truncated"}; ?kind=finished|material, ?q= a part of the lot number."""
    return _answer(request, lambda: production.lots(request.GET.get("kind", ""), request.GET.get("q", "")),
                   {**production.empty(), "finished_lots": [], "material_lots": [], "truncated": False})


@api_view(["GET"])
def trace(request):
    """{..., "lot", "direction", "tree", "where_used", "lot_ncs", "documents", "documents_problem"}; ?lot=..."""
    return _answer(request, lambda: production.trace(request.GET.get("lot", "")),
                   {**production.empty(), "lot": None, "direction": None, "tree": None, "where_used": [],
                    "lot_ncs": [], "documents": [], "documents_problem": None})
