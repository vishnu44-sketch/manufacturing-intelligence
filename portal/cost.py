"""09-Dec: CAD Cost Estimation - the costing rule, the STEP reader client and the machining-cost model's use.

The rule (the plan's "repeatable costing rule"), pure functions with no database:
- material cost per part = raw stock weight per part (kg) x INR/kg; without a stock weight: volume x density
  (the finished part, no stock allowance - the assumptions say which one was used)
- each operation: setup minutes / batch + run minutes per part, to hours, x the hourly rate (INR)
- machining = the sum of the operations; per part = material + machining; batch = per part x batch quantity
Worked check (the plan): 0.8 kg x 120 = 96; 60 min setup + 10 min run at 600/h for 20 parts = 130 (30 setup);
226 per part, 4,520 per batch; at 100 parts 202 per part.

The STEP reader is a separate small service (cad/service.py, the docker-compose service mi-cad): this module only
sends it the file (CAD_SERVICE_URL, default http://mi-cad:8000). When it is not running the page can still
estimate from typed geometry.

Every number here is a direct cost of the listed material and operations only - no overheads, no margin.
16-Dec: each shown INR amount is rounded to the paise once and the totals add up the shown amounts (per part x
batch = batch total exactly); the STEP-based model (model_features) sees only the geometry, the material, the
route category and the batch size - never the route's minutes or rates.
"""
import os
import time
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import httpx
from django.conf import settings

GEOMETRY_KEYS = ("volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm",
                 "finished_weight_kg", "stock_weight_kg")
STEP_SUFFIXES = (".step", ".stp")
STEP_MAX_BYTES = 20 * 1024 * 1024          # 20 MB
STEP_READER_DOWN = "The STEP reader is not running - enter the geometry by hand."
STEP_TIMEOUT_SECS = 90                     # one big STEP file can take a while in OpenCascade
HEALTH_TIMEOUT_SECS = 2
HEALTH_CACHE_SECS = 30          # an "up" answer is kept this long
DOWN_CACHE_SECS = 120           # 09-Dec: a "down" answer longer: on the laptop (no mi-cad) one check takes ~3 s
MODEL_FILE_NAME = "cost_model.joblib"

_health = {"at": 0.0, "up": False}


class StepReaderDown(Exception):
    """The mi-cad service could not be reached (not running, wrong address, timed out)."""


class StepRejected(Exception):
    """The file is not a STEP file the reader accepts (its message is for the user)."""


# ---------- the app's data folder (the STEP files and the model file) ----------

def app_data_dir():
    """09-Dec: the app's own data folder: APP_DATA_DIR, else the folder of SQLITE_PATH (Docker: /app/data, the
    app_data volume), else <repo>/data (the laptop; not in git). Read on every call so a test can point it elsewhere."""
    named = os.getenv("APP_DATA_DIR", "").strip()
    if named:
        return Path(named)
    sqlite_path = os.getenv("SQLITE_PATH", "").strip()
    if sqlite_path:
        return Path(sqlite_path).parent
    return Path(settings.BASE_DIR) / "data"


def model_path():
    return app_data_dir() / "cost_model" / MODEL_FILE_NAME


# ---------- the costing rule ----------

def _r(value, places=2):
    return None if value is None else round(float(value), places)


PAISE = Decimal("0.01")
RATE_KEYS = ("rate_status", "rate_label", "rate_list")     # 28-Dec: who set an hourly rate; shown, never calculated with
WEIGHT_PLACES = 6       # 16-Dec: a weight is kept to the milligram (kg, 6 decimals) - the material line uses it as shown


def _paise(value):
    """An INR amount rounded to the paise once (half up), as a Decimal - the shown amounts are built from these."""
    return Decimal(repr(float(value))).quantize(PAISE, rounding=ROUND_HALF_UP)


def material_weight(stock_weight_kg=None, volume_mm3=None, density_g_cm3=None):
    """(weight in kg, 'stock weight' | 'volume x density') - or (None, None) when neither can be worked out.
    volume mm3 / 1000 = cm3; x g/cm3 = grams; / 1000 = kg."""
    if stock_weight_kg is not None and stock_weight_kg > 0:
        return float(stock_weight_kg), "stock weight"
    if volume_mm3 and density_g_cm3:
        return volume_mm3 / 1000.0 * density_g_cm3 / 1000.0, "volume x density"
    return None, None


def operation_cost(op, batch_qty):
    """(setup share per part, cost per part) in INR for one operation dict."""
    rate_per_min = float(op["hourly_rate_inr"]) / 60.0
    setup_share = float(op["setup_min_per_batch"]) / batch_qty * rate_per_min
    return setup_share, setup_share + float(op["run_min_per_part"]) * rate_per_min


def machining_per_part(operations, batch_qty):
    """The rule's machining cost per part (INR) of a list of operation dicts."""
    return sum(operation_cost(op, batch_qty)[1] for op in operations)


def missing_inputs(material, operations, batch_qty, weight_kg, grade=""):
    """What stops an estimate, in words for the page ([] = nothing)."""
    missing = []
    if not material:
        missing.append(f"material rate for {grade} (no INR/kg rate recorded)" if grade else "material grade")
    if not operations:
        missing.append("manufacturing route (no operations)")
    if material and weight_kg is None:
        missing.append("geometry or raw stock weight (a volume or a stock weight per part)")
    if batch_qty is None or batch_qty < 1:
        missing.append("batch quantity of at least 1")
    return missing


def estimate(material, operations, batch_qty, stock_weight_kg=None, volume_mm3=None, grade=""):
    """The rule on resolved inputs. material = {"grade","density_g_cm3","inr_per_kg"} or None; operations = a list of
    {"seq","operation","work_centre","setup_min_per_batch","run_min_per_part","hourly_rate_inr"} (may be empty).
    Reply: the contract's cost keys (ok, missing, material, operations, machining_per_part, total_per_part,
    batch_qty, batch_total, assumptions)."""
    operations = sorted(operations or [], key=lambda op: op.get("seq") or 0)
    weight, weight_from = material_weight(stock_weight_kg, volume_mm3, (material or {}).get("density_g_cm3"))
    missing = missing_inputs(material, operations, batch_qty, weight, grade or (material or {}).get("grade", ""))
    reply = {"ok": not missing, "missing": missing, "material": None, "operations": [],
             "machining_per_part": None, "total_per_part": None, "batch_qty": batch_qty, "batch_total": None,
             "assumptions": []}
    if missing:
        return reply
    # 16-Dec: every step in full precision; each shown INR amount is rounded to the paise ONCE and the totals are
    # added up from those shown amounts, so material + machining = per part and per part x batch = batch total exactly
    weight = round(weight, WEIGHT_PLACES)
    material_cost = _paise(weight * float(material["inr_per_kg"]))
    rows, machining = [], Decimal("0.00")
    for op in operations:
        setup_share, cost = operation_cost(op, batch_qty)
        cost = _paise(cost)
        machining += cost
        rows.append({"seq": op.get("seq"), "operation": op.get("operation", ""),
                     "work_centre": op.get("work_centre", ""),
                     "setup_min_per_batch": op["setup_min_per_batch"], "run_min_per_part": op["run_min_per_part"],
                     "hourly_rate_inr": op["hourly_rate_inr"], "setup_share_per_part": float(_paise(setup_share)),
                     "cost_per_part": float(cost), **{key: op[key] for key in RATE_KEYS if key in op}})
    total = material_cost + machining
    assumptions = [
        f"Material: {weight:.{WEIGHT_PLACES}f} kg per part x {material['inr_per_kg']:g} INR/kg ({material['grade']})."
        + (" Weight = the raw stock weight per part." if weight_from == "stock weight" else
           f" Weight = finished volume x density {material['density_g_cm3']:g} g/cm3 - no stock allowance; "
           "enter the raw stock weight for a truer material cost."),
        f"Machining: each operation's setup minutes are shared over the batch of {batch_qty}, plus its run minutes "
        "per part, in hours x the hourly rate.",
        "Direct cost of the listed material and operations only - no overheads, scrap, inspection or margin.",
        "Rounding: worked out in full precision; each amount is rounded to the paise once, and the totals add up "
        "the amounts shown (per part x batch size = the batch total).",
    ]
    reply.update({
        "material": {"grade": material["grade"], "weight_kg": weight, "weight_from": weight_from,
                     "inr_per_kg": material["inr_per_kg"], "cost_per_part": float(material_cost)},
        "operations": rows, "machining_per_part": float(machining), "total_per_part": float(total),
        "batch_total": float(total * batch_qty), "assumptions": assumptions,
    })
    return reply


# ---------- the STEP reader (the mi-cad service) ----------

def service_url():
    return (os.getenv("CAD_SERVICE_URL", "").strip() or "http://mi-cad:8000").rstrip("/")


def step_reader_up(force=False):
    """True when the mi-cad service answers /health (2 s timeout; an answer is kept 30 s when up, 2 minutes when
    down - a STEP upload always tries the reader and updates it)."""
    now = time.monotonic()
    if not force and now - _health["at"] < (HEALTH_CACHE_SECS if _health["up"] else DOWN_CACHE_SECS):
        return _health["up"]
    try:
        up = httpx.get(f"{service_url()}/health", timeout=HEALTH_TIMEOUT_SECS).status_code == 200
    except httpx.HTTPError:
        up = False
    _health.update(at=time.monotonic(), up=up)
    return up


def check_step_upload(name, size, head):
    """The checks made before the file leaves the website: .step / .stp, at most 20 MB, a STEP header. Raises
    StepRejected with a message for the user."""
    if not name or not name.lower().endswith(STEP_SUFFIXES):
        raise StepRejected("Only a STEP file (.step or .stp) can be read.")
    if size > STEP_MAX_BYTES:
        raise StepRejected("The STEP file is larger than 20 MB.")
    if size == 0 or b"ISO-10303-21" not in head[:2048]:
        raise StepRejected("This file is not a STEP file (no ISO-10303-21 header).")


def read_step(name, data, views=False):
    """Send the STEP file's bytes to the mi-cad service; its geometry dict back (volume_mm3, surface_area_mm2,
    length_mm, width_mm, height_mm, solids; 22-Dec: + "features", and "views" - the 2D drawing - when views=True
    and the service is new enough; an older service leaves them out). StepReaderDown when it is not reachable,
    StepRejected for a 400."""
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": os.path.basename(name)}
    if views:
        headers["X-Views"] = "1"
    try:
        reply = httpx.post(f"{service_url()}/geometry", content=data, timeout=STEP_TIMEOUT_SECS, headers=headers)
    except httpx.HTTPError as exc:
        _health.update(at=time.monotonic(), up=False)
        raise StepReaderDown(STEP_READER_DOWN) from exc
    if reply.status_code in (400, 413, 422):
        try:
            detail = reply.json().get("detail")
        except ValueError:
            detail = None
        raise StepRejected(detail or "The STEP reader could not read this file.")
    if reply.status_code != 200:
        raise StepReaderDown(STEP_READER_DOWN)
    _health.update(at=time.monotonic(), up=True)
    return reply.json()


# ---------- the machining-cost model (portal/cost_model.py trains it) ----------

_model_cache = {}


def load_model():
    """The trained model bundle (our own joblib file in the app's data folder), or None."""
    path = model_path()
    if not path.exists():
        return None
    key = (str(path), path.stat().st_mtime)
    if key not in _model_cache:
        import joblib
        _model_cache.clear()
        _model_cache[key] = joblib.load(path)
    return _model_cache[key]


MODEL_SCHEMA = 2        # 16-Dec: the STEP-based model (geometry + material + route category + batch size)
ML_LABEL = "STEP-Based ML Estimate"
ML_NOTE = ("Machining cost predicted directly from STEP geometry, material, route category, and batch size "
           "(evaluated on held-out designs; shown alongside the costing rule for comparison).")
RETRAIN_NOTE = ("The saved machining model is of an older kind - an admin must retrain it "
                "(python manage.py train_cost_model).")
SHAPE_KEYS = ("volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm")
GEOMETRY_FEATURES = ["volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm", "bbox_volume_mm3",
                     "compactness", "surface_to_volume", "aspect_ratio"]


def shape_features(geometry):
    """The STEP geometry and its derived ratios, or None when a size is missing or not above 0.
    bbox_volume = L x W x H; compactness = volume / bbox_volume; surface_to_volume = area / volume (1/mm);
    aspect_ratio = the longest side / the shortest side."""
    values = {key: geometry.get(key) for key in SHAPE_KEYS}
    if any(v is None or float(v) <= 0 for v in values.values()):
        return None
    values = {key: float(v) for key, v in values.items()}
    sides = (values["length_mm"], values["width_mm"], values["height_mm"])
    box = sides[0] * sides[1] * sides[2]
    values.update({"bbox_volume_mm3": box, "compactness": values["volume_mm3"] / box,
                   "surface_to_volume": values["surface_area_mm2"] / values["volume_mm3"],
                   "aspect_ratio": max(sides) / min(sides)})
    return values


def model_features(geometry, grade, family, batch_qty):
    """The inputs of one case - known when a STEP file is uploaded (the same in training and at estimate time):
    the geometry features, the material grade, the route category (its part family) and the batch size.
    No route minutes or hourly rates. None when the geometry is incomplete."""
    shape = shape_features(geometry)
    if shape is None or not grade or not family or not batch_qty:
        return None
    return {**shape, "material": str(grade).upper(), "route_category": str(family), "batch_qty": int(batch_qty)}


def model_matrix(rows, materials, families):
    """The model's numeric table: the geometry features, batch size and one column per material / route category."""
    import pandas as pd
    frame = pd.DataFrame(rows)
    table = frame[GEOMETRY_FEATURES + ["batch_qty"]].astype(float)
    for grade in materials:
        table[f"material={grade}"] = (frame["material"] == grade).astype(float)
    for family in families:
        table[f"route={family}"] = (frame["route_category"] == family).astype(float)
    return table


def model_prediction(features, grade="", family=""):
    """{"label","machining_per_part","mae_inr_per_part","note"} from the trained model, or None when none is trained."""
    from .models import CostModelRun
    run = CostModelRun.objects.first()
    bundle = load_model() if run else None
    if not bundle:
        return None
    reply = {"label": ML_LABEL, "machining_per_part": None, "mae_inr_per_part": run.mae_inr_per_part, "note": ML_NOTE}
    if bundle.get("schema") != MODEL_SCHEMA:
        return {**reply, "mae_inr_per_part": None, "note": RETRAIN_NOTE}
    if features is None:
        return {**reply, "note": "The STEP-based model needs the full geometry (volume, surface area, length, width, "
                                 "height above 0)."}
    if features["material"] not in bundle["materials"]:
        return {**reply, "note": f"The STEP-based model was not trained for the material {grade or features['material']}."}
    if features["route_category"] not in bundle["families"]:
        return {**reply, "note": f"The STEP-based model was not trained for the route category {family}."}
    frame = model_matrix([features], bundle["materials"], bundle["families"])[bundle["features"]]
    value = float(bundle["model"].predict(frame)[0])
    return {**reply, "machining_per_part": float(_paise(max(value, 0.0)))}
