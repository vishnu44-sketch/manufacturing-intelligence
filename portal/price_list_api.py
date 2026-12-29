"""28-Dec: the Part prices page's JSON API (/api/cost/price-list...), staff only, in the style of cost_api.py. The rules
and the reply shapes are in price_list.py.

GET  /api/cost/price-list?q=&group=         every price the Cost Estimator uses (group: bought | material_rate |
                                            machine_rate; q = words of the plain or stored name)
GET  /api/cost/price-list/<group>/<id>      {"row", "history"}
POST /api/cost/price-list/<group>/<id>      {"updated_at" (as read, needed), "price", "confirmed", "note"} -> the same
                                            reply; 400 a wrong value, 404 no such price, 409 somebody else changed it
"""
from django.http import JsonResponse

from . import price_list
from .api import _body, _error, api_view


def _answer(make):
    try:
        return JsonResponse(make())
    except price_list.BadRequest as exc:
        return _error(400, str(exc))
    except price_list.NotFound as exc:
        return _error(404, str(exc))
    except price_list.Conflict as exc:
        return _error(409, str(exc))


@api_view(["GET"], staff_only=True)
def prices(request):
    return _answer(lambda: price_list.listing(request.GET.get("q", ""), request.GET.get("group", "")))


@api_view(["GET", "POST"], staff_only=True)
def price(request, group, pk):
    if request.method == "GET":
        return _answer(lambda: price_list.detail(group, pk))
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")
    return _answer(lambda: price_list.save(request.user, group, pk, data))
