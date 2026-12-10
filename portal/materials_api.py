"""The JSON API of the Material planning page (10-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in materials.py: fixed SQL with driver parameters on the SYNTHETIC bill-of-materials
demo (sim_* tables of ml/bom_demo.py), the product forecast and the stock, as the read-only user - no AI call,
nothing written.

GET /api/materials?scenario=expected|low|high        the plan: the calendar months, the pilot products (demand forecast
                                                     with its range, finished stock, planned production), every
                                                     component most urgent first, the demand model (version, training
                                                     cutoff, run time, performance) and the input checks. ready false
                                                     with empty lists and inputs.issues when a required input of the
                                                     whole plan is missing (no demand forecast, no BOM data, months
                                                     that are not calendar months, a loop in the BOM)
GET /api/materials?item=RM0001&scenario=...          one component, the finished products that drive it and the
                                                     drilldown: demand -> finished stock -> planned production -> BOM
                                                     (revision, path, scrap) -> stock, reserved, incoming -> net
                                                     requirement -> suggested orders (404 when it is no component)

The scenarios are planning cases: 'low' / 'high' = ALL products at the lower / upper bound of their own forecast
range at once - never an 80 % range of a component's requirement (scenario_note in every reply says so).

400 for a scenario / item code that cannot be one; 503 with a friendly text in "error" when MySQL cannot be read
now - never a 500.
"""
from django.http import JsonResponse

from . import materials
from .api import _error, api_view


@api_view(["GET"])
def plan(request):
    """{"ready", "synthetic": true, "error", "scenario", "scenario_label", "scenario_meaning", "scenario_note",
    "scenarios", "as_of", "forecast_to", "today", "month_definition", "months", "months_skipped", "summary", "demand",
    "model_performance", "inputs", "rules", "products", "items"} - or, with ?item=, {"item", "used_in", "drilldown",
    "demand", "months", "as_of", "error", ...}."""
    scenario, item = request.GET.get("scenario", ""), request.GET.get("item")
    if item is not None:
        try:
            return JsonResponse(materials.detail(item, scenario))
        except materials.BadRequest as exc:
            return _error(400, str(exc), item=None, used_in=[], error=str(exc))
        except materials.NotFound as exc:
            return _error(404, str(exc), item=None, used_in=[], error=str(exc))
        except materials.Unavailable:
            return _error(503, materials.MYSQL_DOWN, item=None, used_in=[], error=materials.MYSQL_DOWN)
    try:
        return JsonResponse(materials.overview(scenario))
    except materials.BadRequest as exc:
        return _error(400, str(exc), **{**materials.empty(), "error": str(exc)})
    except materials.Unavailable:
        return _error(503, materials.MYSQL_DOWN, **{**materials.empty(), "error": materials.MYSQL_DOWN})
