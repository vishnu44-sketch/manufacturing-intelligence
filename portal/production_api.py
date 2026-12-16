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
                                         material lot backwards (where used, and "affected": the counts of the
                                         finished pumps it reached); 404 for an unknown lot
15-Dec (docs_design/production_thread_data_model.md section 12):
GET /api/production/order?order=PO-TP-0015      one order's frozen BOM (requirement lines) with the issued quantity
                                                per line, the variance, deviations, the BOM revision used and the
                                                revisions NOT used, parent and child orders; 404 for an unknown order
GET /api/production/orders?product=&level=finished|subassembly|machined&q=   (16-Dec) the production orders of
                                                every level to pick (at most 500, each tree together; counts of all)
GET /api/production/serials?product=&order=&status=released|held|scrapped&q=   the pumps to pick (at most 500)
GET /api/production/serial?serial=SN-TP-0015-001  one pump: as-built, backward lot trace (with the supply records when
                                                there), inspections, instruments and calibration, NCs, deviations and
                                                the release gate (checks AND required documents in the registry)
GET /api/production/affected?lot=LOT-RM0008-003  forwards: the made lots, finished lots and pumps (serials) the lot
                                                reached (at most 500 pumps listed, counts of all)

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


@api_view(["GET"])
def order(request):
    """{..., "definition", "order", "bom", "other_revisions", "requirements", "unplanned_issues", "totals",
    "deviations", "ncs", "parent", "children", "serials"}; ?order=PO-TP-0015."""
    return _answer(request, lambda: production.order(request.GET.get("order", "")),
                   {**production.empty(), "order": None, "bom": None, "other_revisions": [], "requirements": [],
                    "unplanned_issues": [], "totals": None, "deviations": [], "ncs": [], "parent": None,
                    "children": [], "serials": None})


@api_view(["GET"])
def orders(request):
    """{..., "query", "levels", "orders", "total", "shown", "truncated", "limit", "counts"}; ?product=&level=&q=.
    An order row: {"order_no", "order_level", "level", "item_code", "description", "planned_qty", "good_qty",
    "order_date", "status", "top_order_no"}."""
    params = request.GET
    return _answer(request, lambda: production.orders(params.get("product", ""), params.get("level", ""),
                                                      params.get("q", "")),
                   {**production.empty(), "orders": [], "total": 0, "shown": 0, "truncated": False, "counts": None})


@api_view(["GET"])
def serials(request):
    """{..., "query", "statuses", "serials", "total", "shown", "truncated", "limit", "counts", "documents_problem"};
    ?product=&order=&status=released|held|scrapped&q=."""
    params = request.GET
    return _answer(request, lambda: production.serials(params.get("product", ""), params.get("order", ""),
                                                       params.get("status", ""), params.get("q", "")),
                   {**production.empty(), "serials": [], "total": 0, "shown": 0, "truncated": False, "counts": None})


@api_view(["GET"])
def serial(request):
    """{..., "definition", "serial", "order", "pump_head_order", "release", "checks", "documents_check", "as_built",
    "backward_trace", "trace_note", "supply_available", "inspections", "order_inspections", "instruments", "ncs",
    "deviations", "documents", "documents_problem", "documents_note"}; ?serial=SN-TP-0015-001."""
    return _answer(request, lambda: production.serial(request.GET.get("serial", "")),
                   {**production.empty(), "serial": None, "release": None, "checks": [], "documents_check": [],
                    "as_built": [], "backward_trace": [], "inspections": [], "documents": []})


@api_view(["GET"])
def affected(request):
    """{..., "lot", "made_lots", "finished_lots", "serials", "counts", "truncated", "limit", "note"};
    ?lot=LOT-RM0008-003."""
    return _answer(request, lambda: production.affected(request.GET.get("lot", "")),
                   {**production.empty(), "lot": None, "made_lots": [], "finished_lots": [], "serials": [],
                    "counts": None, "truncated": False})
