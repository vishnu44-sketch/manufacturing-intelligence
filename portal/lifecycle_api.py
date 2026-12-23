"""The JSON API of the Product Lifecycle page (18-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads are in lifecycle.py (its module text has the reply shapes) - no AI call, nothing written.

GET /api/lifecycle?product=FG00849 | ?line=<sales order line id> | ?so=<so number>[&fy=2425][&product=CODE]
        the 8 stages (RFQ -> To Be Costing -> Order -> Procurement -> Planning -> Production -> Shipment -> Delivery),
        the raw material flow, the sales orders to switch to and the data gaps - each with its source
GET /api/lifecycle/search?q=TEXT   the products and sales order lines to pick (and the example)

400 for a value that cannot be one, 404 for an unknown product / sales order line, 503 with a friendly text in
"error" when MySQL cannot be read now - never a 500.
"""
from django.http import JsonResponse

from . import lifecycle
from .api import _error, api_view


def _answer(make, empty):
    try:
        return JsonResponse(make())
    except lifecycle.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except lifecycle.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except lifecycle.Unavailable:
        return _error(503, lifecycle.MYSQL_DOWN, **{**empty, "error": lifecycle.MYSQL_DOWN})


@api_view(["GET"])
def view(request):
    """{"ready", "error", "scope", "stages", "flow", "orders", "gaps", "sources"}."""
    p = request.GET
    return _answer(lambda: lifecycle.view(p.get("product", ""), p.get("line", ""), p.get("so", ""), p.get("fy", "")),
                   lifecycle.empty())


@api_view(["GET"])
def search(request):
    """{"products", "orders", "example", "error"}; ?q=."""
    return _answer(lambda: lifecycle.search(request.GET.get("q", "")),
                   {"products": [], "orders": [], "example": dict(lifecycle.EXAMPLE), "error": None})


# ---------- 19-Dec: the Lifecycle page v2 (lifecycle_v2.py; shapes in docs_design/lifecycle_v2.md) ----------
# GET /api/lifecycle/v2/overview | /stage?stage=<key> | /drill?stage=<key>&dir=down|up|across|through
#     [&product=CODE | &line=<id> | &so=<n>[&fy=2425]][&from=YYYY-MM-DD][&to=YYYY-MM-DD][&order_no=..][&serial=..][&lot=..]
# The /api/lifecycle routes above stay as they are until the page switches.

def _v2_empty():
    from . import lifecycle_v2
    return {"ready": False, "scope": None, "basis_labels": dict(lifecycle_v2.BASIS_LABELS)}


@api_view(["GET"])
def v2_pumps(request):
    """{"ready", "error", "default", "pumps": [{"code", "name"}]} - the "Select product" list (lifecycle_pumps.py)."""
    from . import lifecycle_pumps
    return _answer(lifecycle_pumps.pumps, {"ready": False, "default": None, "pumps": []})


@api_view(["GET"])
def v2_overview(request):
    """{"ready", "error", "scope", "as_of", "basis_labels", "stages" (11), "summary", "partial", "source", "timing_ms"};
    partial = one product's reply without the material plan yet (&full=1 waits for it)."""
    from . import lifecycle_v2
    return _answer(lambda: lifecycle_v2.overview(request.GET), {**_v2_empty(), "stages": [], "summary": None})


@api_view(["GET"])
def v2_stage(request):
    """{"ready", "error", "scope", "as_of", "stage", "kpis" (<= 3), "chart", "statements", "ml", "drill", "source",
    "ai_context", "notes", "gaps"}."""
    from . import lifecycle_v2
    return _answer(lambda: lifecycle_v2.stage(request.GET), {**_v2_empty(), "stage": None, "kpis": [], "chart": None})


@api_view(["GET"])
def v2_drill(request):
    """{"ready", "error", "scope", "stage", "dir", "drill"}."""
    from . import lifecycle_v2
    return _answer(lambda: lifecycle_v2.drill(request.GET), {**_v2_empty(), "drill": None})


# 22-Dec: the RFQ stage's cost estimate popup (STEP files + the Cost Estimator's rule and model) - lifecycle_rfq_cost.py
@api_view(["GET"])
def v2_rfq_cost(request):
    """{"ready", "error", "level", "scope", "kpis", "charts", "rfqs", "rfq", "line", "unavailable", "drill", ...}."""
    from . import lifecycle_rfq_cost
    return _answer(lambda: lifecycle_rfq_cost.rfq_cost(request.GET),
                   {**_v2_empty(), "level": None, "kpis": [], "charts": [], "rfqs": [], "rfq": None, "line": None})


# 22-Dec: the customer ML popups (segments, future buyers, market basket) - lifecycle_customers_ml.py
@api_view(["GET"])
def v2_customer_ml(request, model):
    """{"ready", "error", "model", "scope", "view", "run", "kpis", "charts", "items", "across", "through", ...}."""
    from . import lifecycle_customers_ml
    return _answer(lambda: lifecycle_customers_ml.view(model, request.GET), lifecycle_customers_ml.empty(model))


# 22-Dec: machine maintenance prediction (machines, runs, anomalies, failure types) - lifecycle_machines.py
@api_view(["GET"])
def v2_machines(request):
    """{"ready", "error", "level", "title", "kpis", "charts", "machines", "runs", "alarms", "readings", ...}."""
    from . import lifecycle_machines
    return _answer(lambda: lifecycle_machines.machines(request.GET),
                   {**_v2_empty(), "level": None, "kpis": [], "charts": [], "machines": []})


# 22-Dec: quality at every stage (KPIs, Pareto, drill to the NC / inspection / serial / claim) - lifecycle_quality.py
@api_view(["GET"])
def v2_quality(request):
    """{"ready", "error", "stage", "level", "code", "record", "available", "kpis", "charts", "items", ...}."""
    from . import lifecycle_quality
    return _answer(lambda: lifecycle_quality.quality(request.GET),
                   {**_v2_empty(), "stage": None, "level": None, "kpis": [], "charts": [], "items": []})
