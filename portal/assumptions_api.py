"""The JSON API of the assumptions register (16-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The read is in assumptions.py (its module text has the reply shape): one fixed SELECT of sim_assumptions (made
by ml/assumptions_register.py), as the read-only user - no AI call, nothing written.

GET /api/thread/assumptions?area=&status=&q=     the project assumptions of the synthetic production digital thread
                                                 (BOM, production, supply, order to sale), with counts per area,
                                                 status and module

Before the register is made: 200 with ready false and not_ready (the command). 400 for a filter that cannot be one,
503 with a friendly text in "error" when MySQL cannot be read now - never a 500.
"""
from django.http import JsonResponse

from . import assumptions
from .api import _error, api_view


@api_view(["GET"])
def register(request):
    """{"ready", "synthetic", "error", "note", "not_ready", "filters", "recorded_at", "total", "shown", "assumptions",
    "areas", "statuses", "modules", "allowed_statuses"}; ?area=&status=&q=."""
    params = request.GET
    try:
        return JsonResponse(assumptions.register(params.get("area", ""), params.get("status", ""),
                                                 params.get("q", "")))
    except assumptions.BadRequest as exc:
        return _error(400, str(exc), **{**assumptions.empty(), "error": str(exc)})
    except assumptions.Unavailable:
        return _error(503, assumptions.MYSQL_DOWN, **{**assumptions.empty(), "error": assumptions.MYSQL_DOWN})
