"""23-Dec: the Cost Estimator's whole pumps as JSON (/api/cost/pumps...), in the style of cost_api.py. A pump is the
person's own: anyone else's (also for staff) is a 404. The rules and the reply shapes are in cost_pump.py.

GET    /api/cost/pumps                      the person's pumps, newest first (the last cost_pump.KEEP_PUMPS are kept)
POST   /api/cost/pumps                      several STEP files ("files") as one pump -> 201 {"pump": {"id", ...}};
                                            400 with the file's name, 503 when the STEP reader is not running
                                            (one assembly file: POST /api/cost/step answers with the pump)
GET    /api/cost/pumps/<id>                 the pump with its parts and totals; POST {"batch_qty"}; DELETE
GET    /api/cost/pumps/<id>/drawing         its front, top, side and 3D line drawings
GET    /api/cost/pumps/<id>/model           its 3D model: the meshes and where each body sits
GET    /api/cost/pumps/<id>/pictures        {"pictures": {seq: svg}} for the part cards
POST   /api/cost/pumps/<id>/prices          the market prices on the bought parts of an older pump that
                                            still have the recorded price; typed prices stay
POST   /api/cost/pumps/<id>/trial           28-Dec: {"prices": [{"seq", "unit_price" (a bought part, INR a piece) |
                                            "own_rate_inr_kg" (a made part, INR per kg)}], "part": seq (optional)} -> the
                                            pump worked out with these prices + "trial", and "part" as the GET of that
                                            part; nothing is stored (cost_pump.trial); 400 for a wrong price or part
GET    /api/cost/pumps/<id>/parts/<seq>     one part with its estimate, drawing and operations; POST its choices
                                            (item_code, make_or_buy, material_grade, route_id, stock_weight_kg,
                                            unit_price, own_rate_inr_kg, motor_poles, unit_weight_kg, quantity);
                                            null for a price = back to the market price
GET    /api/cost/pumps/<id>/parts/<seq>/mesh    its 3D model (as /api/cost/mesh)
"""
from django.http import Http404, JsonResponse
from django.utils import timezone

from . import cost, cost_pump
from .api import _body, _error, api_view
from .cost_api import BadInput
from .models import CostPump


def _own(request, pk):
    pump = CostPump.objects.filter(pk=pk, user=request.user).prefetch_related("parts").first()
    if pump is None:
        raise Http404
    return pump


def _own_part(request, pk, seq):
    row = next((row for row in _own(request, pk).parts.all() if row.seq == seq), None)
    if row is None:
        raise Http404
    return row


def _short(pump):
    return {"id": pump.pk, "name": pump.name, "bodies": pump.bodies, "parts": len(pump.parts.all()),
            "source": pump.source, "created_at": timezone.localtime(pump.created_at).isoformat()}


@api_view(["GET", "POST"])
def pumps(request):
    if request.method == "GET":
        rows = CostPump.objects.filter(user=request.user).prefetch_related("parts")
        return JsonResponse({"pumps": [_short(pump) for pump in rows], "kept": cost_pump.KEEP_PUMPS})
    uploads = request.FILES.getlist("files")
    if len(uploads) > cost_pump.MAX_FILES or sum(upload.size for upload in uploads) > cost_pump.MAX_TOTAL_BYTES:
        return _error(400, f"Choose at most {cost_pump.MAX_FILES} STEP files, together at most "
                           f"{cost_pump.MAX_TOTAL_BYTES // 1024 // 1024} MB.")
    try:
        pump = cost_pump.create(request.user, [(upload.name, upload.read()) for upload in uploads])
    except cost.StepReaderDown as exc:
        return _error(503, str(exc))
    except cost.StepRejected as exc:
        return _error(400, str(exc))
    return JsonResponse({"pump": _short(pump)}, status=201)


@api_view(["GET", "POST", "DELETE"])
def pump(request, pk):
    found = _own(request, pk)
    if request.method == "DELETE":
        found.delete()
        return JsonResponse({"deleted": True})
    if request.method == "POST":
        data = _body(request)
        if data is None:
            return _error(400, "Send a JSON object.")
        try:
            cost_pump.set_batch(found, data.get("batch_qty"))
        except BadInput as exc:
            return _error(400, str(exc))
    return JsonResponse(cost_pump.reply(found))


@api_view(["GET"])
def drawing(request, pk):
    return JsonResponse(cost_pump.drawing(_own(request, pk)))


@api_view(["GET"])
def model(request, pk):
    return JsonResponse(cost_pump.model(_own(request, pk)))


@api_view(["GET"])
def pictures(request, pk):
    return JsonResponse({"pictures": cost_pump.pictures(_own(request, pk))})


@api_view(["POST"])
def prices(request, pk):
    cost_pump.take_prices(_own(request, pk))
    return JsonResponse(cost_pump.reply(_own(request, pk)))


@api_view(["POST"])
def trial(request, pk):
    found = _own(request, pk)
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")
    try:
        return JsonResponse(cost_pump.trial(found, data.get("prices"), data.get("part")))
    except BadInput as exc:
        return _error(400, str(exc))
    except OverflowError:       # a whole number of hundreds of digits
        return _error(400, "The price is too large.")


@api_view(["GET", "POST"])
def part(request, pk, seq):
    row = _own_part(request, pk, seq)
    if request.method == "POST":
        data = _body(request)
        if data is None:
            return _error(400, "Send a JSON object.")
        try:
            cost_pump.choose(row, data)
        except BadInput as exc:
            return _error(400, str(exc))
    return JsonResponse(cost_pump.part_reply(_own(request, pk), seq))


@api_view(["GET"])
def part_mesh(request, pk, seq):
    return JsonResponse(cost_pump.part_mesh(_own_part(request, pk, seq)))
