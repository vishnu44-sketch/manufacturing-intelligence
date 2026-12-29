"""09-Dec: the Cost Estimator page's JSON API (/api/cost/...), in the style of api.py (api_view: a sign-in, JSON
errors, a CSRF token on every POST). Every signed-in user may estimate; the records (parts, rates, routes) are
read-only here. The costing rule and the STEP reader client are in cost.py, the model in cost_model.py.

GET  /api/cost/parts      the parts (item + drawing revision + geometry + stock) and what each still misses; 10-Dec:
                          + each part's item master row and the finished products that use it ("Used in", from the
                          SYNTHETIC demo BOM - marked simulated; see cost_links.py)
GET  /api/cost/options    the material rates, the routes with their operations, the model's metrics, the STEP reader
POST /api/cost/estimate   the rule's estimate (+ the model's machining prediction when a model exists); saved.
                          23-Dec: "inr_per_kg" = the person's own material price, for this estimate only; the reply's
                          material["price"] says where the price is from (cost_prices.py); 28-Dec: each operation
                          (also of /options) has "rate_status" / "rate_label" / "rate_list" (cost_prices.machine_rate)
POST /api/cost/step       a STEP file -> its geometry (the mi-cad service), or 503 when the reader is not running;
                          16-Dec: a file named after a catalog part (RM0002_revA.step) -> matched_product_code;
                          22-Dec: + "drawing" (its 2D views, cost_drawing.py), "features" (the face counts) and
                          "operations" (what it needs, cost_operations.py); 23-Dec: a file with many bodies is a
                          whole pump: it is read and kept (cost_pump.py), the reply is only {"pump": {"id", ...}};
                          + "item" {"code", "name", "make_or_buy", "price"} | null and "make_or_buy" ('make' | 'buy' |
                          '' not a known item): the item is the chosen one, else the one named in the file name or the
                          file's part name. A bought part has no operations; "suggested" = what its shape would need,
                          shown only when the person switches it to Make; "price" = what a bought (or not yet known)
                          part costs: the market price or estimate, else the recorded price (cost_prices.info) | null;
                          "pole_prices" {"2", "4"} for a motor whose poles are not recorded | null
GET  /api/cost/history    the user's own estimates, newest first (50)
GET  /api/cost/drawing    22-Dec: ?part_id=N -> a stored part's 2D drawing (cost_drawing.part_drawing); 404 no part
GET  /api/cost/operations 22-Dec: every part's operations and machines + the summary (cost_operations.for_parts)
GET  /api/cost/mesh       22-Dec: ?part_id=N -> a stored part's 3D model for the design view (cost_mesh.part_mesh;
                          200 with status 'unavailable' and the reason when it can't be built); 404 no part
POST /api/cost/mesh       22-Dec: a STEP file -> its 3D model (cost_mesh.upload_mesh); 400 a bad
                          file; 503 + the reason when the reader is not running and nothing can be shown

22-Dec: each part of /api/cost/parts also has "raw_material": {"name" (the grade's name and the stock form, e.g.
"Grey cast iron · Round bar 35 mm x 256 mm"), "grade", "grade_name", "stock_form", "usable"}; usable = the part goes
into a product's manufacturing BOM (or the BOM can't be read right now and it has a material grade) - the page offers
only usable raw materials.
"""
import math
import os
import re

from django.http import JsonResponse
from django.utils import timezone

from . import cost, cost_drawing, cost_links, cost_mesh, cost_operations, cost_prices, cost_pump
from .api import _body, _error, api_view
from .models import CadPart, CostEstimate, CostModelRun, CostRoute, MaterialRate
from .page_help import no_demo_words

HISTORY_SIZE = 50
FILE_CODE = re.compile(r"([A-Za-z]{2}\d{4})(?![0-9])")   # 16-Dec: RM0002 in RM0002_revA.step
STEP_WARNING_TOLERANCE = 0.02   # 2 %: the uploaded solid vs the part's stored volume
# 18-Dec owner rule: the stored sources of the seeded records (cost_demo) as the page shows them - no demo words
SHOWN_PHRASES = {"Simulated demo rate": "Reference rate", "Simulated demo times and rates": "Reference times and rates"}
REFERENCE_NOTE = ("Machine rates per hour, times and drawings used here are reference values - confirm them with the "
                  "company's approved ones.")


def _num(value):
    return None if value is None else round(float(value), 4)


def _shown(text):
    """A stored text (a rate's / route's source, a model note) as the page shows it: no demo / simulated / synthetic."""
    text = str(text or "")
    for phrase, words in SHOWN_PHRASES.items():
        text = text.replace(phrase, words)
    return no_demo_words(text)


def _rate_source(rate):
    """A material rate's source in an estimate's assumptions: where it was found or who set it, without the price
    list's status words (28-Dec owner rule: the pages show none)."""
    text = _shown(rate.source)
    if text.startswith("Price list, "):
        return "set by the company"
    return text.removeprefix("Market price: ")


def _material(rate, rates):
    """A grade for the page: its rate when the stock form is not known, and "prices": what it costs in each form."""
    return {"prices": {form: rates.price(rate.grade, form) for form in ("", *cost_prices.DEFAULT_FORMS)},
            "grade": rate.grade, "density_g_cm3": rate.density_g_cm3, "inr_per_kg": rate.inr_per_kg,
            "rate_date": rate.rate_date.isoformat(), "source": _shown(rate.source), "simulated": rate.simulated,
            "description": _shown(rate.description)}


def _current_rates():
    """{grade: its MaterialRate} (cost_prices.Rates: also per stock form)."""
    return cost_prices.Rates(MaterialRate.objects.all())


def _operation(op):
    return {"seq": op.seq, "operation": op.operation, "work_centre": op.work_centre,
            "setup_min_per_batch": op.setup_min_per_batch, "run_min_per_part": op.run_min_per_part,
            "hourly_rate_inr": op.hourly_rate_inr, **cost_prices.machine_rate(op.pk)}


def _geometry(part):
    return {key: _num(getattr(part, key)) for key in cost.GEOMETRY_KEYS}


def _raw_material(part, rates, link):
    """22-Dec: the raw material's name (its grade's name and stock form) and whether it is used to make our parts."""
    grade = (part.material_grade or "").strip()
    rate = rates.get(grade.upper()) if grade else None
    grade_name = _shown(rate.description) if rate and rate.description else ""
    stock = (part.stock_form or "").strip()
    status = ((link or {}).get("used_in") or {}).get("status")
    usable = status == "linked" or (status == "unavailable" and bool(grade))
    return {"grade": grade, "grade_name": grade_name, "stock_form": stock,
            "form": cost_prices.stock_form(stock),
            "name": " · ".join(x for x in (grade_name or grade, stock) if x), "usable": usable}


def _part_missing(part, rates):
    missing = []
    if not part.step_file:
        missing.append("STEP file")
    if not part.engineering_confirmed:
        missing.append("engineering confirmation of the drawing / STEP link")
    if not part.material_grade:
        missing.append("material grade")
    elif part.material_grade.upper() not in rates:
        missing.append(f"material rate for {part.material_grade}")
    if part.route_id is None:
        missing.append("manufacturing route")
    if not part.stock_weight_kg and not part.volume_mm3:
        missing.append("geometry or raw stock weight")
    return missing


@api_view(["GET"])
def parts(request):
    rates = _current_rates()
    rows = list(CadPart.objects.all())
    found = cost_links.links([part.product_code for part in rows])     # one read for all parts (cached)
    for link in found.values():   # 18-Dec: the BOM's product names and families without the generators' tags
        for product in (link.get("used_in") or {}).get("products") or []:
            for key in ("description", "family", "category"):
                if product.get(key):
                    product[key] = _shown(product[key]) or product[key]
    out = []
    for part in rows:
        link = cost_links.link_of(part.product_code, found)
        out.append({
            "part_id": part.pk, "product_code": part.product_code,
            "description": _shown(part.description) or part.description,
            "drawing_no": part.drawing_no, "revision": part.revision, "material_grade": part.material_grade,
            "has_step": bool(part.step_file), "geometry": _geometry(part), "route_id": part.route_id,
            "engineering_confirmed": part.engineering_confirmed, "simulated": part.simulated,
            "stock_form": part.stock_form, "missing": _part_missing(part, rates),
            "raw_material": _raw_material(part, rates, link), **link,
        })
    return JsonResponse({"parts": out})


def _model_summary():
    run = CostModelRun.objects.first()
    if not run or not cost.model_path().exists():
        return None
    metrics = run.metrics or {}
    current = metrics.get("schema") == cost.MODEL_SCHEMA
    return {"trained_at": timezone.localtime(run.trained_at).isoformat(), "cases": run.cases,
            "designs": run.designs, "test_designs": run.test_designs,
            "mae_inr_per_part": run.mae_inr_per_part if current else None, "note": _shown(run.note),
            # 16-Dec: the STEP-based model's own words and its held-out result (retrain_needed: an older model file)
            "label": cost.ML_LABEL, "retrain_needed": not current,
            "mae_pct": metrics.get("mae_pct_of_label") if current else None,
            "baseline_mae_inr_per_part": metrics.get("baseline_mae_inr_per_part") if current else None,
            "inputs": metrics.get("inputs_in_words") if current else None,
            "simulated_labels": bool(metrics.get("simulated_labels")) if current else None}


@api_view(["GET"])
def options(request):
    routes = CostRoute.objects.prefetch_related("operations")
    rates = _current_rates()
    return JsonResponse({
        "materials": [_material(rate, rates) for rate in sorted(rates.values(), key=lambda r: r.grade)],
        "routes": [{"route_id": route.pk, "name": route.name, "part_family": route.part_family,
                    "simulated": route.simulated, "operations": [_operation(op) for op in route.operations.all()]}
                   for route in routes],
        "model": _model_summary(),
        "step_reader": cost.step_reader_up(),
    })


class BadInput(ValueError):
    pass


def _positive_number(value, name, allow_none=True):
    """A number >= 0 from the posted JSON (None stays None); BadInput otherwise."""
    if value is None or value == "":
        if allow_none:
            return None
        raise BadInput(f"{name} is needed.")
    if isinstance(value, bool):
        raise BadInput(f"{name} must be a number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BadInput(f"{name} must be a number.") from None
    if not math.isfinite(number) or number < 0:
        raise BadInput(f"{name} must be a number of 0 or more.")
    return number


def own_rate(value):
    """A typed material price (INR per kg): above 0 and to the paise, or None = the rate on record."""
    number = _positive_number(value, "The material price per kg")
    if number is None:
        return None
    if not 0.01 <= number <= 1_000_000:
        raise BadInput("The material price per kg must be above 0 and at most 1,000,000.")
    return round(number, 2)


def _batch_qty(value):
    if value is None or value == "":
        raise BadInput("batch_qty is needed (a whole number of parts).")
    if isinstance(value, bool):
        raise BadInput("batch_qty must be a whole number.")
    if isinstance(value, str):
        value = value.strip()
        if not value.lstrip("-").isdigit():
            raise BadInput("batch_qty must be a whole number.")
        value = int(value)
    if isinstance(value, float):
        if not value.is_integer():
            raise BadInput("batch_qty must be a whole number.")
        value = int(value)
    if not isinstance(value, int):
        raise BadInput("batch_qty must be a whole number.")
    if value > 1_000_000:
        raise BadInput("batch_qty must be at most 1,000,000.")
    return value


def _resolve(data):
    """The posted body -> (part or None, product_code, geometry dict, grade, route or None, batch_qty).
    BadInput for anything malformed (400)."""
    part = None
    part_id = data.get("part_id")
    if part_id not in (None, ""):
        if isinstance(part_id, bool) or not str(part_id).isdigit():
            raise BadInput("part_id must be a whole number.")
        part = CadPart.objects.filter(pk=int(part_id)).select_related("route").first()
        if part is None:
            raise BadInput("No such part.")
    product_code = data.get("product_code")
    if product_code is not None and not isinstance(product_code, str):
        raise BadInput("product_code must be text.")
    product_code = (product_code or "").strip()[:30]
    if part is None and product_code:
        part = CadPart.objects.filter(product_code__iexact=product_code).select_related("route") \
            .order_by("-revision", "-pk").first()
    if part is not None:
        product_code = part.product_code

    typed = data.get("geometry") or {}
    if not isinstance(typed, dict):
        raise BadInput("geometry must be an object.")
    geometry = _geometry(part) if part else {key: None for key in cost.GEOMETRY_KEYS}
    for key in cost.GEOMETRY_KEYS:
        if typed.get(key) not in (None, ""):
            geometry[key] = _positive_number(typed[key], key)
    if data.get("stock_weight_kg") not in (None, ""):
        geometry["stock_weight_kg"] = _positive_number(data["stock_weight_kg"], "stock_weight_kg")

    grade = data.get("material_grade")
    if grade is not None and not isinstance(grade, str):
        raise BadInput("material_grade must be text.")
    grade = (grade or "").strip() or (part.material_grade if part else "")

    route = None
    route_id = data.get("route_id")
    if route_id not in (None, ""):
        if isinstance(route_id, bool) or not str(route_id).isdigit():
            raise BadInput("route_id must be a whole number.")
        route = CostRoute.objects.filter(pk=int(route_id)).first()
        if route is None:
            raise BadInput("No such route.")
    elif part is not None:
        route = part.route
    stock_typed = typed.get("stock_weight_kg") not in (None, "") or data.get("stock_weight_kg") not in (None, "")
    return part, product_code, geometry, grade, route, _batch_qty(data.get("batch_qty")), stock_typed


def _stock_for_other_material(part, rate, rates, geometry, stock_typed):
    """09-Dec: a what-if with another material than the part's own: the part's raw stock weight is in kg of ITS grade,
    so the same stock volume is weighed again with the new density (geometry changed in place). Returns the
    assumption line, or '' when nothing was changed (a typed stock weight is always used as it is)."""
    if not part or stock_typed or not rate or not geometry.get("stock_weight_kg"):
        return ""
    own = rates.get((part.material_grade or "").upper())
    if own is None or own.grade.upper() == rate.grade.upper():
        if own is None and (part.material_grade or "").upper() != rate.grade.upper():
            geometry["stock_weight_kg"] = None   # no density of its own grade: fall back to volume x density
            return f"The stock weight recorded for {part.material_grade} is not used for {rate.grade}."
        return ""
    weight = geometry["stock_weight_kg"] * rate.density_g_cm3 / own.density_g_cm3
    geometry["stock_weight_kg"] = round(weight, 4)
    return (f"Stock weight for {rate.grade}: the recorded {part.material_grade} stock "
            f"({part.stock_weight_kg:g} kg) x density {rate.density_g_cm3:g} / {own.density_g_cm3:g} = {weight:.3f} kg.")


def make_estimate(part, product_code, geometry, grade, route, batch_qty, stock_typed, rates, own_inr=None, form=""):
    """The page's estimate of one part: the costing rule + the model's machining prediction, with everything that went
    in ("inputs"). 23-Dec: also a pump's made parts (cost_pump.py). geometry may be changed in place (stock weight).
    The INR/kg = own_inr (typed for this estimate), else the grade's rate for the part's stock form (form = the one its
    name says, for a part without a record); "material" says which in "price" (cost_prices.info)."""
    form = cost_prices.stock_form(part.stock_form if part else "") or form
    rate = rates.pick(grade, form)[0] if grade else None
    price = rates.price(grade, form, cost_prices.sheet_thickness(part.stock_form if part else "", geometry)) if rate else None
    if rate and own_inr is not None:
        price = cost_prices.info("own", own_inr)
    material = ({"grade": rate.grade, "density_g_cm3": rate.density_g_cm3, "inr_per_kg": price["inr"]} if rate else None)
    rescaled = _stock_for_other_material(part, rate, rates, geometry, stock_typed)
    operations = [_operation(op) for op in route.operations.all()] if route else []
    result = cost.estimate(material, operations, batch_qty, geometry.get("stock_weight_kg"), geometry.get("volume_mm3"),
                           grade=grade)

    simulated = bool((part and part.simulated) or (rate and rate.simulated) or (route and route.simulated))
    inputs = {"part_id": part.pk if part else None, "product_code": product_code,
              "description": part.description if part else "",
              "drawing_no": part.drawing_no if part else "", "revision": part.revision if part else "",
              "geometry": geometry, "material_grade": grade, "route_id": route.pk if route else None,
              "route_name": route.name if route else "", "batch_qty": batch_qty,
              "rate_date": rate.rate_date.isoformat() if rate else None, "own_inr_per_kg": own_inr if rate else None}
    model = None
    if result["ok"]:
        # 16-Dec: the STEP-based model sees only the geometry, the material, the route category and the batch size
        family = route.part_family if route else ""
        model = cost.model_prediction(cost.model_features(geometry, grade, family, batch_qty), grade, family)
        if rescaled:
            result["assumptions"].append(rescaled)
        if price["kind"] == "own":
            result["assumptions"].append(f"Material price {rate.grade}: {own_inr:g} INR/kg, typed for this estimate.")
        else:
            result["assumptions"].append(f"Material rate {rate.grade}: {rate.inr_per_kg:g} INR/kg dated "
                                         f"{rate.rate_date:%d-%b-%Y} ({_rate_source(rate) or 'no source given'}).")
            if price["notes"]:
                result["assumptions"].append(f"Material price: {'; '.join(price['notes'])}.")
        if route:
            result["assumptions"].append(f"Route: {route.name} ({_shown(route.source) or 'no source given'}).")
        if simulated:
            result["assumptions"].append(REFERENCE_NOTE)
        result["material"]["price"] = price
    return {"ok": result["ok"], "missing": result["missing"],
            "message": "" if result["ok"] else "No estimate yet - missing: " + "; ".join(result["missing"]) + ".",
            "inputs": inputs, "material": result["material"], "operations": result["operations"],
            "machining_per_part": result["machining_per_part"], "total_per_part": result["total_per_part"],
            "batch_qty": batch_qty, "batch_total": result["batch_total"], "model": model,
            "assumptions": result["assumptions"], "simulated": simulated}


@api_view(["POST"])
def estimate(request):
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")
    try:
        part, product_code, geometry, grade, route, batch_qty, stock_typed = _resolve(data)
        own_inr = own_rate(data.get("inr_per_kg"))
    except BadInput as exc:
        return _error(400, str(exc))
    reply = make_estimate(part, product_code, geometry, grade, route, batch_qty, stock_typed, _current_rates(),
                          own_inr)
    if reply["ok"]:
        CostEstimate.objects.create(user=request.user, part=part, product_code=product_code, material_grade=grade,
                                    batch_qty=batch_qty, total_per_part=reply["total_per_part"],
                                    batch_total=reply["batch_total"], inputs=reply["inputs"], result=reply,
                                    simulated=reply["simulated"])
    return JsonResponse(reply)


def _stem_text(name):
    return os.path.splitext(os.path.basename(name or ""))[0].replace("_", " ")


def _named_item(name, data, known):
    """(the item whose code the file name - else a part name in the file - holds, or None; it was the file name)."""
    codes = [item["code"] for item in known.values()]
    file = os.path.basename(name or "")
    code = cost_pump.match_item([file], codes)
    if not code:
        found = FILE_CODE.match(file)       # RM0002revA.step
        code = found.group(1) if found and found.group(1).upper() in known else ""
    if code:
        return known[code.upper()], True
    code = cost_pump.match_item(cost_pump.part_names(data), codes)
    return (known[code.upper()] if code else None), False


@api_view(["POST"])
def step(request):
    upload = request.FILES.get("file")
    if upload is None:
        return _error(400, "Choose a STEP file (.step or .stp).")
    head = upload.read(2048)
    upload.seek(0)
    try:
        cost.check_step_upload(upload.name, upload.size, head)
    except cost.StepRejected as exc:
        return _error(400, str(exc))
    try:
        data = upload.read()
        found = cost.read_step(upload.name, data, views=True)
        if (found.get("solids") or 0) > 1:      # 23-Dec: many bodies = a whole pump, never one merged block
            pump = cost_pump.create(request.user, [(upload.name, data)])
            return JsonResponse({"pump": {"id": pump.pk, "name": pump.name, "bodies": pump.bodies,
                                          "parts": pump.parts.count()}})
    except cost.StepReaderDown as exc:
        return _error(503, str(exc))
    except cost.StepRejected as exc:
        return _error(400, str(exc))

    geometry = {key: _num(found.get(key)) for key in cost.GEOMETRY_KEYS}
    warnings = list(found.get("warnings") or [])
    product_code = (request.POST.get("product_code") or "").strip()
    known = cost_pump.items()
    named, from_file = _named_item(upload.name, data, known)
    item = known.get(product_code.upper())
    matched = ""
    if named and (not product_code or (named["make_or_buy"] == "buy" and item != named)):
        # 23-Dec: a file that names a bought part is that part, whatever item was still chosen on the page
        if product_code:
            warnings.append(f"The {'file' if from_file else 'part'} name says {named['code']}, a bought part, so "
                            f"{product_code} is not used.")
        item = named
        # 16-Dec: a file named after a catalog part (RM0002_revA.step, rm0002.stp) is that part's drawing
        product_code = matched = named["code"] if named["make_or_buy"] == "make" else ""
    make_or_buy = item["make_or_buy"] if item else ""
    bought = make_or_buy == "buy"
    if bought:
        product_code = ""
    part = None
    if product_code:
        part = CadPart.objects.filter(product_code__iexact=product_code).select_related("route") \
            .order_by("-revision", "-pk").first()
        if part is None:
            warnings.append(f"No drawing revision is recorded for {product_code} - check the item code.")
        elif part.volume_mm3 and geometry["volume_mm3"]:
            diff = abs(geometry["volume_mm3"] - part.volume_mm3) / part.volume_mm3
            if diff > STEP_WARNING_TOLERANCE:
                warnings.append(f"The volume differs by {diff:.0%} from the recorded geometry of {part.product_code} "
                                f"rev {part.revision} - check the drawing revision with engineering.")
    if not bought:
        warnings.append("The finished weight needs a material: it is worked out from volume x density in the estimate.")
    if matched:
        warnings.insert(0, f"Matched to {matched} from the {'file' if from_file else 'part'} name - its material and route are pre-selected; "
                           "change them if this drawing is different.")
    # 22-Dec: its 2D drawing (an older reader sends no views), its face counts and the operations it needs
    views = cost_drawing.clean_views(found.get("views"))
    drawing = cost_drawing.reply(views, "step", "" if "views" in found else cost_drawing.OLD_READER)
    features = cost_operations.clean_features(found.get("features"))
    operations = cost_operations.for_upload(part, geometry, features)
    price = poles = None
    if make_or_buy != "make":
        name = " ".join([_stem_text(upload.name), *cost_pump.part_names(data)[:1]])
        price = cost_pump.auto_price(item, name, geometry)
        poles = cost_prices.pole_prices(name, (item or {}).get("name"), (item or {}).get("code"))
    suggested = []
    if bought:
        operations, suggested = {"operations": [], "sources": [], "makes": []}, operations["operations"]
    return JsonResponse({"geometry": geometry, "solids": found.get("solids"), "warnings": warnings,
                         "matched_product_code": matched or None, "item": item, "make_or_buy": make_or_buy,
                         "drawing": drawing, "features": features, "operations": operations, "suggested": suggested, "price": price, "pole_prices": poles})


@api_view(["GET"])
def drawing(request):
    """22-Dec: a stored part's 2D drawing (200 with status 'unavailable' and the reason when it can't be drawn)."""
    part_id = (request.GET.get("part_id") or "").strip()
    if not part_id.isdigit():
        return _error(400, "part_id must be a whole number.")
    part = CadPart.objects.filter(pk=int(part_id)).first()
    if part is None:
        return _error(404, "No such part.")
    return JsonResponse(cost_drawing.part_drawing(part))


@api_view(["GET", "POST"])
def mesh(request):
    """22-Dec: the design view's 3D model - GET ?part_id=N for a stored part, POST a STEP file for an upload."""
    if request.method == "GET":
        part_id = (request.GET.get("part_id") or "").strip()
        if not part_id.isdigit():
            return _error(400, "part_id must be a whole number.")
        part = CadPart.objects.filter(pk=int(part_id)).first()
        if part is None:
            return _error(404, "No such part.")
        return JsonResponse(cost_mesh.part_mesh(part))
    upload = request.FILES.get("file")
    if upload is None:
        return _error(400, "Choose a STEP file (.step or .stp).")
    head = upload.read(2048)
    upload.seek(0)
    try:
        cost.check_step_upload(upload.name, upload.size, head)
    except cost.StepRejected as exc:
        return _error(400, str(exc))
    try:
        found = cost_mesh.upload_mesh(upload.name, upload.read())
    except cost.StepRejected as exc:
        return _error(400, str(exc) or cost_mesh.NOT_BUILT)
    if found["status"] != "ok" and found["reason"] == cost_mesh.READER_DOWN:
        return JsonResponse({"detail": found["reason"], **found}, status=503)
    return JsonResponse(found)


@api_view(["GET"])
def operations(request):
    """22-Dec: every costed part's operations and machines, and how many parts need each operation (23-Dec: an item
    recorded as a purchased part is bought, so it is not here)."""
    bought = cost_pump.bought_codes()
    rows = CadPart.objects.select_related("route").prefetch_related("route__operations")
    return JsonResponse(cost_operations.for_parts([p for p in rows if p.product_code.upper() not in bought]))


@api_view(["GET"])
def history(request):
    rows = CostEstimate.objects.filter(user=request.user)[:HISTORY_SIZE]
    return JsonResponse({"estimates": [{
        "id": row.pk, "created_at": timezone.localtime(row.created_at).isoformat(), "product_code": row.product_code,
        "material_grade": row.material_grade, "batch_qty": row.batch_qty, "total_per_part": row.total_per_part,
        "batch_total": row.batch_total,
    } for row in rows]})
