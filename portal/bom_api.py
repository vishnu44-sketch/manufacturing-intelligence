"""The JSON API of the bill-of-materials views (15-Dec) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page). The reads and the sums are in bom.py (its module text has every reply shape): fixed SQL with driver parameters
on the SYNTHETIC BOM demo (sim_* tables of ml/bom_demo.py) and the simulated production records, as the read-only
user - no AI call, nothing written.

GET /api/bom/products?q=                       the finished products with their family and revision counts
GET /api/bom?product=FG00849&date=&qty=        one product: the three counts (BOM structures, the six stage views,
                                               production instances), the design and production BOM trees, every
                                               revision (a proposed one marked not used), the EBOM -> MBOM map, the
                                               explosion for qty, the raw-material and sourcing requirements and the
                                               checks that the numbers reconcile
GET /api/bom?order=PO-TP-0001                  the same for a finished-product order (its product, planned qty and
                                               order date) + its frozen requirement lines against the explosion
GET /api/bom/changes?change=                   the engineering changes with the BOM revisions they release / propose

Before the BOM demo is generated: 200 with ready false and not_ready. 400 for a value that cannot be one, 404 for an
unknown product / order / change, 503 with a friendly text in "error" when MySQL cannot be read now - never a 500.
"""
from django.http import JsonResponse

from . import bom
from .api import _error, api_view


def _answer(make, empty):
    """make() as JSON, or the reply's own shape with the problem: 400 bad value, 404 unknown, 503 MySQL down."""
    try:
        return JsonResponse(make())
    except bom.BadRequest as exc:
        return _error(400, str(exc), **{**empty, "error": str(exc)})
    except bom.NotFound as exc:
        return _error(404, str(exc), **{**empty, "error": str(exc)})
    except bom.Unavailable:
        return _error(503, bom.MYSQL_DOWN, **{**empty, "error": bom.MYSQL_DOWN})


@api_view(["GET"])
def products(request):
    """{"ready", "synthetic", "error", "note", "not_ready", "q", "total", "shown", "truncated", "families",
    "products"}."""
    return _answer(lambda: bom.products(request.GET.get("q", "")),
                   {**bom.empty(), "q": "", "total": 0, "shown": 0, "truncated": False, "families": [],
                    "products": []})


@api_view(["GET"])
def explosion(request):
    """{..., "request", "product", "counts", "ebom", "mbom", "revisions", "map", "explosion", "raw_materials",
    "sourcing", "order", "issues", "checks", "definitions"}."""
    params = request.GET
    return _answer(lambda: bom.explosion(params.get("product", ""), params.get("date", ""), params.get("qty", ""),
                                         params.get("order", "")),
                   {**bom.empty(), "request": None, "product": None, "counts": None, "ebom": None, "mbom": None,
                    "revisions": [], "map": [], "explosion": None, "raw_materials": None, "sourcing": None,
                    "order": None, "issues": [], "checks": [], "definitions": bom.DEFINITIONS})


@api_view(["GET"])
def changes(request):
    """{..., "change", "changes"}."""
    return _answer(lambda: bom.changes(request.GET.get("change", "")), {**bom.empty(), "change": "", "changes": []})
