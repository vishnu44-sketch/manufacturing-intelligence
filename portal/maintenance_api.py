"""The JSON API of the Machine Health page (Predictive Maintenance, 09-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads are in maintenance.py: fixed SQL with driver parameters on the SIMULATED machine data (sim_* tables)
and the model's results (ml_maintenance_*), as the read-only user - no AI call, nothing written.

GET /api/maintenance                     the machines, products and the model's held-out result (ready false before
                                         the first ML run)
GET /api/maintenance/runs?machine=MC01   the runs (both filters optional; &product=FG01484)
GET /api/maintenance/run?id=R0001        one run with its readings and events (404 unknown run)

400 for a value that cannot be a machine id / product code / run id; 503 with a friendly text when MySQL cannot be
read now - never a 500.
"""
from django.http import JsonResponse

from . import maintenance
from .api import _error, api_view


def _down(reply):
    """503: MySQL cannot be read now - the reply's own shape with the text in error (and detail, as api._error)."""
    return JsonResponse({**reply, "error": maintenance.MYSQL_DOWN, "detail": maintenance.MYSQL_DOWN}, status=503)


@api_view(["GET"])
def overview(request):
    """The Machine Health page: {"ready", "simulated": true, "run_at", "machines", "products", "model", "error"}."""
    try:
        return JsonResponse(maintenance.overview())
    except maintenance.Unavailable:
        return _down(maintenance.empty())


@api_view(["GET"])
def runs(request):
    """The runs, oldest first: {"runs": [...], "error": null}; ?machine=MC01 and / or ?product=FG01484."""
    try:
        return JsonResponse(maintenance.runs(request.GET.get("machine", ""), request.GET.get("product", "")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), runs=[], error=str(exc))
    except maintenance.Unavailable:
        return _down({"runs": []})


@api_view(["GET"])
def run(request):
    """One run: {"run", "readings", "events", "error": null}; ?id=R0001."""
    try:
        return JsonResponse(maintenance.run_detail(request.GET.get("id", "")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), error=str(exc))
    except maintenance.NotFound as exc:
        return _error(404, str(exc), error=str(exc))
    except maintenance.Unavailable:
        return _down({"run": None, "readings": [], "events": []})
