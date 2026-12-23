"""The JSON API of the Machine Health page (Predictive Maintenance, 09-Dec) - every signed-in user.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, a CSRF token on a POST, JSON
errors, never an HTML page). The reads are in maintenance.py: fixed SQL with driver parameters on the SIMULATED machine
data (sim_* tables) and the models' results (ml_maintenance_*), as the read-only user - no AI call.

GET  /api/maintenance                     the machines, products, the model's held-out result and (15-Dec) the
                                          Isolation Forest's result, its alarm levels and the reviews (ready false
                                          before the first ML run)
GET  /api/maintenance/runs?machine=MC01   the runs (both filters optional; &product=FG01484), each with the part it made
GET  /api/maintenance/run?id=R0001        one run with its part, readings, events and alarms (404 unknown run)
GET  /api/maintenance/alarms?status=open  (15-Dec) the alarms with their reviews: status open (default) / reviewed /
                                          all, &machine=MC01; the newest 300 at most, and the causes named so far
GET  /api/maintenance/machines          (22-Dec) the machine types (Turning centre, Machining Centre), their
                                          machines with their categories (Normal and the fault types with runs) and
                                          the newer vs older failure forecast per type (maintenance_machines.py)
GET  /api/maintenance/machine/runs?id=MC03&category=power&offset=0&limit=3  (22-Dec) one machine's runs of one
                                          category, ranked, a page at a time, each as the part it made (404: no such
                                          machine)
POST /api/maintenance/review              (15-Dec, every signed-in user) {alarm_id, verdict: confirmed | false_alarm,
                                          cause (confirmed), note}: the only write - into the APP database (the
                                          ss_gold login is read-only); the next run_ml passes the reviews to the ML

400 for a value that cannot be a machine id / product code / run id / alarm id / verdict, a confirmed fault without
a cause or a cause over 80 characters; 404 for an unknown run or alarm; 503 with a friendly text when MySQL cannot be
read now - never a 500.
"""
from django.http import JsonResponse

from . import audit, maintenance, maintenance_machines
from .api import _body, _error, api_view


def _down(reply):
    """503: MySQL cannot be read now - the reply's own shape with the text in error (and detail, as api._error)."""
    return JsonResponse({**reply, "error": maintenance.MYSQL_DOWN, "detail": maintenance.MYSQL_DOWN}, status=503)


@api_view(["GET"])
def overview(request):
    """The Machine Health page: {"ready", "simulated": true, "run_at", "machines", "products", "model", "anomaly",
    "alarm_levels", "reviews", "error"}."""
    try:
        return JsonResponse(maintenance.overview())
    except maintenance.Unavailable:
        return _down(maintenance.empty())


@api_view(["GET"])
def runs(request):
    """The runs, oldest first: {"runs": [...], "error": null}; ?machine=MC01 and / or ?product=FG01484."""
    try:
        return JsonResponse(maintenance_machines.runs(request.GET.get("machine", ""), request.GET.get("product", "")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), runs=[], error=str(exc))
    except maintenance.Unavailable:
        return _down({"runs": []})


@api_view(["GET"])
def run(request):
    """One run: {"run", "readings", "events", "alarms", "error": null}; ?id=R0001."""
    try:
        return JsonResponse(maintenance_machines.run_detail(request.GET.get("id", "")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), error=str(exc))
    except maintenance.NotFound as exc:
        return _error(404, str(exc), error=str(exc))
    except maintenance.Unavailable:
        return _down({"run": None, "readings": [], "events": [], "alarms": []})


@api_view(["GET"])
def alarms(request):
    """The alarms, newest first: {"alarms": [...], "causes": [...], "error": null}; ?status=open|reviewed|all
    (default open = no review yet) and ?machine=MC01."""
    try:
        return JsonResponse(maintenance.alarms(request.GET.get("status", "open"), request.GET.get("machine", "")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), alarms=[], causes=[], error=str(exc))
    except maintenance.Unavailable:
        return _down({"alarms": [], "causes": []})


@api_view(["POST"])
def review(request):
    """A technician's review of one alarm: {"alarm_id", "verdict", "cause", "note"} -> {"review": {...},
    "error": null}. A new review of the same alarm replaces the old one."""
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.", review=None, error="Send a JSON object.")
    try:
        saved = maintenance.save_review(data.get("alarm_id"), data.get("verdict"), data.get("cause"),
                                        data.get("note"), user=request.user)
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), review=None, error=str(exc))
    except maintenance.NotFound as exc:
        return _error(404, str(exc), review=None, error=str(exc))
    except maintenance.Unavailable:
        return _down({"review": None})
    audit.record(request, "maintenance_reviewed", saved.alarm_id, verdict=saved.verdict, cause=saved.cause,
                 run=saved.run_id)
    return JsonResponse({"review": maintenance.review_reply(saved), "error": None})


@api_view(["GET"])
def machines(request):
    """22-Dec: {"ready", "types", "error"} - the machine types, their machines and categories, the forecasts."""
    try:
        return JsonResponse(maintenance_machines.machines())
    except maintenance.Unavailable:
        return _down({"ready": False, "types": []})


@api_view(["GET"])
def machine_runs(request):
    """22-Dec: {"machine", "category", "runs", "offset", "limit", "total", "error"} - one machine's runs of one
    category; ?id=MC03&category=power&offset=0&limit=3."""
    empty = {"machine": None, "category": None, "runs": [], "offset": 0, "limit": 0, "total": 0}
    get = request.GET
    try:
        return JsonResponse(maintenance_machines.machine_runs(get.get("id", ""), get.get("category", ""),
                                                              get.get("offset"), get.get("limit")))
    except maintenance.BadRequest as exc:
        return _error(400, str(exc), **empty, error=str(exc))
    except maintenance.NotFound as exc:
        return _error(404, str(exc), **empty, error=str(exc))
    except maintenance.Unavailable:
        return _down(empty)
