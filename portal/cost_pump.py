"""23-Dec: the Cost Estimator on a whole pump - owner: "we manufacture the whole pump, so a collection of STEP files is
the pump; the estimate must be built on that".

A pump comes from one assembly STEP (many bodies) or from several part files chosen together. The STEP reader
(cad/service.py POST /assembly) names its parts, groups identical bodies with a quantity and draws them; create() keeps
the result for the person (CostPump + CostPumpPart; files in <cad_files>/pumps/<user>/<random>), so every page of it has
its own address and a refresh reads nothing again. A person keeps the newest KEEP_PUMPS pumps.

The cost of a pump = the sum over its parts of unit cost x quantity (paise, exact):
- a made part: the Cost Estimator's own estimate (cost_api.make_estimate: costing rule + ML) with its material, route and
  raw stock; the batch of a part = pumps x its quantity;
- a bought part: the price the person typed, else the market price or estimate found by its name and size, else its
  item's recorded price per piece (cost_prices.py). A made part's material price can be typed too; both belong to that
  part of that pump. A pump of before the market prices keeps the price it was filled with until take_prices().
Make or Buy comes from the records: an item of the type 'Purchased part' is bought (also when it is set up for costing),
a part set up for costing is made; a bought part never has operations.
Nothing is guessed: a part whose name holds an item code gets that item, with the item's own make / buy, material and
route; every other choice is the person's. A part that still misses something has no cost, is listed, and the total
says it is not complete. The item's recorded stock weight is used only when the body is the item's own shape (its
volume within STOCK_TOLERANCE); else the material is volume x density.

reply(pump) = {"id", "name", "created_at", "source", "files", "bodies", "size_mm", "batch_qty", "warnings",
  "parts": [row], "items": [{"code", "name", "make_or_buy", "price"}],
  "totals": {"parts", "costed", "complete", "per_pump", "batch_total", "material", "machining", "bought",
             "missing": [{"seq", "name", "needs": [str]}], "weight_kg", "weight_known",
             "prices": cost_prices.summary + "offered": bought parts that could take a market price}}
row = {"seq", "name", "file", "quantity", "item": {"code", "name"} | null, "make_or_buy", "material_grade", "route_id",
  "own_material", "own_route_id", "stock_weight_kg", "unit_price" (the one used), "recorded_price", "unit_weight_kg",
  "form" (of the raw stock), "price": cost_prices.info of the price used (a bought part's, a made part's material per kg)
  | null, "own_price": it was typed, "auto_price": the one a reset brings back | null,
  "motor_poles": 2 | 4 chosen | null, "pole_choice": a motor whose records do not say its poles, "geometry",
  "weight_kg" (each) | null, "batch", "unit_cost" | null, "line_cost" | null, "needs": [str]}

28-Dec: trial() = the same reply worked out with prices the person only tries. They are put on the rows in memory and
never kept: no save, no estimate row, no log. It adds "trial": {"seqs": [int], "saved_per_pump" | null,
"saved_batch_total" | null} and, in a tried row only, "trial": true, "saved_unit_cost" | null, "saved_line_cost" | null; its
price has the kind "own" with the label "Trial price".
"""
import itertools
import json
import logging
import math
import os
import re
import shutil
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path

import httpx
from django.db import transaction
from django.utils import timezone

from . import cost, cost_drawing, cost_mesh, cost_operations, cost_prices
from .models import CadFileStorage, CadPart, CostPump, CostPumpPart, CostRoute
from .rag import warehouse

log = logging.getLogger(__name__)

KEEP_PUMPS = 10                             # per person; the oldest goes when a new one comes
MAX_FILES = 40                              # the same limits as cad/service.py
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_PUMPS_IN_BATCH = 10_000
MAX_QUANTITY = 1_000
MAX_PRICE = 1_000_000_000
READ_TIMEOUT_SECS = 220                     # the reader's own limit is 180 s
STOCK_TOLERANCE = 0.02                      # a body within 2 % of the item's volume is the item's own shape
OLD_READER = ("This file holds several parts, but the STEP reader on the server is an older one that reads one part at "
              "a time - ask an admin to update it.")
ITEMS_SQL = ("SELECT item_code, description, make_or_buy, uom, std_cost_inr FROM sim_items "
             "WHERE item_type = 'Purchased part' ORDER BY item_code")
PRODUCT_NAME = re.compile(rb"\bPRODUCT\s*\(\s*'((?:[^']|''){0,300})'\s*,\s*'((?:[^']|''){0,300})'")
CACHE_SECONDS, FAILURE_SECONDS = 600, 60

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


# ---------- the files ----------

def _root():
    return Path(CadFileStorage().location)


def _folder(pump):
    return _root() / pump.folder


def remove_folder(folder):
    """Deletes a pump's files; only ever a folder inside pumps/."""
    home = (_root() / "pumps").resolve()
    path = (_root() / str(folder or "")).resolve()
    if home in path.parents and path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def _write(path, data):
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ---------- names and items ----------

def clean_text(text, length=120):
    """A name from a file as one short line of printable text (it is untrusted; the page shows it as text only)."""
    text = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    return " ".join(text.split())[:length].strip()


def file_name(name):
    return clean_text(os.path.basename(str(name or "").replace("\\", "/")))


def _stem(name):
    return " ".join(re.sub(r"_+", " ", os.path.splitext(file_name(name))[0]).split())


def _read_purchased():
    try:
        found = warehouse.run_select_params(ITEMS_SQL, (), 2_000)
    except Exception as exc:        # noqa: BLE001 - without ss_gold the page still costs the pump by hand
        log.warning("Cost Estimator: the bought items could not be read: %s", exc)
        return False, []
    rows = [dict(zip(found["columns"], row)) for row in found["rows"]]
    # a price per set is no price per piece: only an item bought by the piece has one here
    return True, [{"code": str(r["item_code"]), "name": cost_operations.component_name(r["description"]),
                   "make_or_buy": "buy" if str(r["make_or_buy"] or "").lower() == "buy" else "make",
                   "price": round(float(r["std_cost_inr"]), 2)
                   if str(r["uom"] or "").upper() == "EA" and r["std_cost_inr"] else None} for r in rows]


def _purchased():
    now = time.monotonic()
    with _lock:
        hit = _cache.get("items")
    if hit and now - hit[0] < (CACHE_SECONDS if hit[1][0] else FAILURE_SECONDS):
        return hit[1][1]
    value = _read_purchased()
    with _lock:
        _cache["items"] = (now, value)
    return value[1]


def bought_codes():
    """The codes (upper case) of the items recorded as purchased parts; empty when they can't be read."""
    return {item["code"].upper() for item in _purchased() if item["make_or_buy"] == "buy"}


def _cad_parts():
    """{CODE: the newest CadPart of the item}."""
    found = {}
    for part in CadPart.objects.select_related("route").prefetch_related("route__operations").order_by("revision", "pk"):
        found[part.product_code.upper()] = part
    return found


def items(cad=None):
    """{CODE: item} a part can be: the made parts set up for costing and the bought items (recorded as purchased wins)."""
    from .cost_api import _shown
    found = {item["code"].upper(): item for item in _purchased()}
    for code, part in (cad if cad is not None else _cad_parts()).items():
        if found.get(code, {}).get("make_or_buy") == "buy":
            continue
        found[code] = {"code": part.product_code, "name": _shown(part.description) or part.description,
                       "make_or_buy": "make", "price": None}
    return found


def match_item(texts, codes):
    """The item code written in the first of the texts that holds one (the longest wins), or ''."""
    for text in texts:
        for code in sorted(codes, key=len, reverse=True):
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(code)}(?![A-Za-z0-9])", text or "", re.I):
                return code
    return ""


def part_names(data):
    """The part names written in a STEP file (its PRODUCT id and name), at most 20."""
    found = []
    for match in itertools.islice(PRODUCT_NAME.finditer(data), 20):
        found += [clean_text(text.decode("ascii", "replace")) for text in match.groups()]
    return [text for text in found if text]


def shown_name(name, file, code, number, item_name=""):
    """The part's name for the page: the STEP file's own (its item code taken out - the item is shown next to it),
    else a part file's name, else its item's name ('RM0002_revA.step' says no more than the item), else 'Part <n>'."""
    text = clean_text(name) or _stem(file)
    if code:
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(code)}(?![A-Za-z0-9])", " ", text, flags=re.I)
    text = " ".join(text.split()).strip(" -_.,:;/")
    if re.fullmatch(r"(rev(ision)?[ ._-]?\w{0,3})?", text, re.I):
        text = item_name
    return text or f"Part {number}"


# ---------- reading a pump ----------

def check_files(files):
    """[(name, bytes)] checked before they leave the website; StepRejected with a message for the user."""
    if not files:
        raise cost.StepRejected("Choose a STEP file (.step or .stp).")
    if len(files) > MAX_FILES:
        raise cost.StepRejected(f"Choose at most {MAX_FILES} STEP files at once.")
    for name, data in files:
        try:
            cost.check_step_upload(name, len(data), data[:2048])
        except cost.StepRejected as exc:
            raise cost.StepRejected(f"{file_name(name)}: {exc}" if len(files) > 1 else str(exc)) from None
    if sum(len(data) for _, data in files) > MAX_TOTAL_BYTES:
        raise cost.StepRejected(f"The STEP files are larger than {MAX_TOTAL_BYTES // 1024 // 1024} MB together.")


def read_pump(files):
    """The reader's reply for a pump's files. cost.StepReaderDown / cost.StepRejected as cost.read_step."""
    listed = json.dumps([{"name": file_name(name), "size": len(data)} for name, data in files])   # ASCII only
    headers = {"Content-Type": "application/octet-stream", "X-Files": listed}
    try:
        answer = httpx.post(f"{cost.service_url()}/assembly", content=b"".join(data for _, data in files),
                            timeout=READ_TIMEOUT_SECS, headers=headers)
    except httpx.TimeoutException as exc:
        raise cost.StepRejected("The pump took too long to read.") from exc
    except httpx.HTTPError as exc:
        cost._health.update(at=time.monotonic(), up=False)
        raise cost.StepReaderDown(cost.STEP_READER_DOWN) from exc
    if answer.status_code == 404:
        raise cost.StepRejected(OLD_READER)
    try:
        found = answer.json()
    except ValueError:
        found = {}
    if answer.status_code in (400, 413, 422):
        raise cost.StepRejected(clean_text(found.get("detail"), 300) or "The STEP reader could not read this file.")
    if answer.status_code != 200:
        raise cost.StepReaderDown(cost.STEP_READER_DOWN)
    cost._health.update(at=time.monotonic(), up=True)
    return found


def _numbers(values, count):
    return isinstance(values, list) and len(values) == count and all(cost_mesh._number(v) for v in values)


def clean_model(raw):
    """The pump's 3D model as the page may draw it: {"meshes": [...], "placements": [...]} (both empty when unusable)."""
    meshes = [cost_mesh.clean_mesh(mesh) for mesh in raw.get("meshes") or []]
    placements = raw.get("placements") or []
    parts = len(raw["parts"])
    good = bool(meshes) and all(meshes) and all(
        isinstance(p, dict) and p.get("part") in range(parts) and p.get("mesh") in range(len(meshes))
        and _numbers(p.get("matrix"), 12) for p in placements)
    if not good:
        return {"meshes": [], "placements": []}
    return {"meshes": [{"vertices": m["vertices"], "indices": m["indices"]} for m in meshes],
            "placements": [{"part": p["part"] + 1, "mesh": p["mesh"], "matrix": p["matrix"]} for p in placements]}


def _geometry(raw):
    found = {key: (raw or {}).get(key) for key in cost.SHAPE_KEYS}
    if not all(cost_mesh._number(v) and v >= 0 for v in found.values()) or not found["volume_mm3"]:
        raise cost.StepRejected("The STEP reader could not measure every part of this pump.")
    return {key: round(float(v), 4) for key, v in found.items()}


def create(user, files):
    """Reads [(name, bytes)] and keeps the pump for the user -> CostPump."""
    check_files(files)
    found = read_pump(files)
    if not isinstance(found.get("parts"), list) or not found["parts"]:
        raise cost.StepRejected("The STEP reader found no part in this file.")
    known = items()
    names = [file_name(name) for name, _ in files]
    rows = []
    for number, raw in enumerate(found["parts"], start=1):
        name, file = clean_text(raw.get("name")), file_name(raw.get("file")) if len(files) > 1 else ""
        code = match_item([name, file], [item["code"] for item in known.values()])
        item = known.get(code.upper(), {})
        rows.append((raw, CostPumpPart(
            seq=number, name=shown_name(name, file, code, number, item.get("name", "")), file_name=file, item_code=code,
            quantity=max(1, int(raw.get("quantity") or 1)), geometry=_geometry(raw.get("geometry")),
            features=cost_operations.clean_features(raw.get("features")), make_or_buy=item.get("make_or_buy", ""))))
    title = _stem(names[0]) if len(files) == 1 else f"Pump of {len(files)} files"
    pump = CostPump(user=user, source="files" if len(files) > 1 else "assembly", file_names=names,
                    name=title[:1].upper() + title[1:] or "Pump",
                    folder=f"pumps/{user.pk}/{uuid.uuid4().hex}", bodies=int(found.get("bodies") or 0),
                    volume_mm3=float(found.get("volume_mm3") or 0),
                    size_mm=[round(v, 2) for v in found["size"]] if _numbers(found.get("size"), 3) else [],
                    warnings=[clean_text(w, 200) for w in found.get("warnings") or []][:10])
    folder = _folder(pump)
    try:
        folder.mkdir(parents=True)
        for number, (name, data) in enumerate(files, start=1):
            (folder / f"file_{number:02d}.step").write_bytes(data)
        _write(folder / "pump.json", {**clean_model(found), "views": cost_drawing.clean_views(found.get("views"))})
        for raw, row in rows:
            _write(folder / f"part_{row.seq}.json", {
                "views": cost_drawing.clean_views(raw.get("views")), "mesh": cost_mesh.clean_mesh(raw.get("mesh")),
                "faces": cost_mesh.clean_faces(raw.get("faces"))})
        with transaction.atomic():
            pump.save()
            for _, row in rows:
                row.pump = pump
            CostPumpPart.objects.bulk_create([row for _, row in rows])
    except Exception:
        remove_folder(pump.folder)
        raise
    for old in CostPump.objects.filter(user=user)[KEEP_PUMPS:]:
        old.delete()
    return pump


# ---------- the pictures ----------

NO_DRAWING = "The drawing of this pump could not be made."


def drawing(pump):
    return cost_drawing.reply(_read(_folder(pump) / "pump.json").get("views") or [], "step", NO_DRAWING)


def model(pump):
    found = _read(_folder(pump) / "pump.json")
    ok = bool(found.get("meshes"))
    return {"status": "ok" if ok else "unavailable", "reason": "" if ok else "The pump is too detailed for one 3D model.",
            "meshes": found.get("meshes") or [], "placements": found.get("placements") or []}


def _part_file(row):
    return _read(_folder(row.pump) / f"part_{row.seq}.json")


def pictures(pump):
    """{seq: svg} - the 3D line picture of every part, for the cards."""
    out = {}
    for row in pump.parts.all():
        views = {view["key"]: view["svg"] for view in _part_file(row).get("views") or []}
        picture = views.get("iso") or views.get("front")
        if picture:
            out[str(row.seq)] = picture
    return out


def part_mesh(row):
    found = _part_file(row)
    return cost_mesh.reply(found.get("mesh"), found.get("faces"), "step", "The part is too detailed for a 3D model.")


# ---------- the prices ----------

def recorded_price(price):
    return cost_prices.info("recorded", price, (), {"unit": "INR/piece"}) | {"gst": None}


def auto_price(item, name, geometry, pump_kw=None):
    """cost_prices.info() of a bought part nobody typed a price for: the market's, else its item's recorded one | None."""
    item = item or {}
    found = cost_prices.bought(name, item.get("name"), item.get("code"), geometry, pump_kw)
    return found or (recorded_price(item["price"]) if item.get("price") is not None else None)


def motor_prices(row, item):
    """cost_prices.pole_prices() of a part that is a motor, else None."""
    return cost_prices.pole_prices(row.name, (item or {}).get("name"), row.item_code)


def used_price(row, auto, recorded):
    """The price a bought part is costed with: the typed one, one filled in before the market prices, else auto."""
    if row.unit_price is None:
        return auto
    if not row.price_typed and row.unit_price == recorded:
        return recorded_price(recorded)
    return cost_prices.info("own", row.unit_price)


# ---------- the cost ----------

def motor_power(pump, known):
    """The power (kW) of the motor among a pump's parts, or None; known = items()."""
    powers = (cost_prices.motor_kw(row.name, known.get(row.item_code.upper(), {}).get("name"), row.item_code)
              for row in pump.parts.all())
    return next((power for power in powers if power), None)


class Book:
    """The records a pump's cost needs, read once: material rates, routes, the parts set up for costing, the items and
    the power of the pump's motor (it says the size of the coupling)."""

    def __init__(self, pump):
        from .cost_api import _current_rates
        self.rates = _current_rates()
        self.routes = {route.pk: route for route in CostRoute.objects.prefetch_related("operations")}
        self.cad = _cad_parts()
        self.items = items(self.cad)
        self.motor_kw = motor_power(pump, self.items)


def estimate(row, pumps, book):
    """The Cost Estimator's estimate of a made part of a pump, for its batch (pumps x quantity)."""
    from .cost_api import make_estimate
    part = book.cad.get(row.item_code.upper())
    geometry = {**{key: None for key in cost.GEOMETRY_KEYS}, **row.geometry}
    typed = row.stock_weight_kg is not None
    if typed:
        geometry["stock_weight_kg"] = row.stock_weight_kg
    elif part and part.volume_mm3 and part.stock_weight_kg \
            and abs(geometry["volume_mm3"] - part.volume_mm3) <= STOCK_TOLERANCE * part.volume_mm3:
        geometry["stock_weight_kg"] = part.stock_weight_kg
    grade = row.material_grade or (part.material_grade if part else "")
    route = book.routes.get(row.route_id or (part.route_id if part else None))
    return make_estimate(part, row.item_code, geometry, grade, route, pumps * row.quantity, typed, book.rates,
                         row.own_rate_inr_kg, cost_prices.stock_form(row.name))


def part_row(row, pumps, book):
    """(the part's row of the reply, its estimate or None)."""
    part = book.cad.get(row.item_code.upper())
    item = book.items.get(row.item_code.upper())
    grade = row.material_grade or (part.material_grade if part else "")
    form = cost_prices.stock_form(part.stock_form if part else "", row.name)
    recorded = item["price"] if item else None
    found, unit, needs, weight, price, auto, own, poles = None, None, [], None, None, None, False, None
    if row.make_or_buy == "make":
        found = estimate(row, pumps, book)
        rate = book.rates.get(grade.upper()) if grade else None
        if rate:
            weight = row.geometry["volume_mm3"] / 1e6 * rate.density_g_cm3
            auto = book.rates.price(grade, form, cost_prices.sheet_thickness(part.stock_form if part else "", row.geometry))
            own = row.own_rate_inr_kg is not None
            price = cost_prices.info("own", row.own_rate_inr_kg) if own else auto
        unit = found["total_per_part"]
        needs = list(found["missing"])
    elif row.make_or_buy == "buy":
        auto = auto_price(item, row.name, row.geometry, book.motor_kw)
        poles = motor_prices(row, item)
        if poles and row.motor_poles:
            auto = poles[str(row.motor_poles)]
        price = used_price(row, auto, recorded)
        own = bool(price) and price["kind"] == "own"
        unit, weight = price["inr"] if price else None, row.unit_weight_kg
        needs = [] if unit is not None else ["unit price"]
    else:
        needs = ["Make or Buy"]
    line = None if unit is None else float(Decimal(repr(unit)) * row.quantity)
    tried = getattr(row, "trial", {})       # set by trial() only, never a field of the record
    if tried:
        for typed in (price, ((found or {}).get("material") or {}).get("price")):
            if typed:
                typed["label"] = cost_prices.TRIAL_LABEL
    return {"seq": row.seq, "name": row.name, "file": row.file_name, "quantity": row.quantity,
            "item": ({"code": row.item_code, "name": item["name"] if item else ""} if row.item_code else None),
            "make_or_buy": row.make_or_buy, "material_grade": grade,
            "route_id": row.route_id or (part.route_id if part else None),
            "own_material": part.material_grade if part else "", "own_route_id": part.route_id if part else None,
            "stock_weight_kg": row.stock_weight_kg, "unit_price": unit if row.make_or_buy == "buy" else None,
            "form": form, "price": price, "own_price": own, "auto_price": auto,
            "motor_poles": row.motor_poles, "pole_choice": bool(poles),
            "recorded_price": recorded, "unit_weight_kg": row.unit_weight_kg,
            "geometry": {**{key: None for key in cost.GEOMETRY_KEYS}, **row.geometry,
                         "finished_weight_kg": None if weight is None else round(weight, 4),
                         "stock_weight_kg": found["material"]["weight_kg"]
                         if found and found["material"] and found["material"]["weight_from"] == "stock weight" else None},
            "weight_kg": None if weight is None else round(weight, 4), "batch": pumps * row.quantity,
            "unit_cost": unit, "line_cost": line, "needs": needs, **tried}, found


def totals(rows, found, pumps):
    """The pump's totals from its rows and their estimates ({seq: estimate})."""
    money = {"material": Decimal(0), "machining": Decimal(0), "bought": Decimal(0)}
    weight, known = 0.0, 0
    for row in rows:
        if row["weight_kg"] is not None:
            weight, known = weight + row["weight_kg"] * row["quantity"], known + 1
        if row["unit_cost"] is None:
            continue
        if row["make_or_buy"] == "buy":
            money["bought"] += Decimal(repr(row["line_cost"]))
        else:
            made = found[row["seq"]]
            money["material"] += Decimal(repr(made["material"]["cost_per_part"])) * row["quantity"]
            money["machining"] += Decimal(repr(made["machining_per_part"])) * row["quantity"]
    missing = [{"seq": row["seq"], "name": row["name"], "needs": row["needs"]} for row in rows if row["unit_cost"] is None]
    costed = len(rows) - len(missing)
    per_pump = sum(money.values())
    return {"parts": len(rows), "costed": costed, "complete": not missing,
            "per_pump": float(per_pump) if costed else None, "batch_total": float(per_pump * pumps) if costed else None,
            **{key: float(value) for key, value in money.items()}, "missing": missing,
            "weight_kg": round(weight, 3) if known else None, "weight_known": known,
            "prices": {**cost_prices.summary([row["price"] for row in rows]), "offered": sum(map(offered, rows))}}


def pair_totals(pairs, pumps):
    return totals([row for row, _ in pairs], {row["seq"]: found for row, found in pairs}, pumps)


def offered(row):
    """A bought part that still has the price filled in from its record while there is a market price for it."""
    return bool(row["make_or_buy"] == "buy" and row["price"] and row["price"]["kind"] == "recorded"
                and row["auto_price"]["kind"] != "recorded")


def part_rows(pump, book):
    return [part_row(row, pump.batch_qty, book) for row in pump.parts.all()]


def reply(pump, book=None, pairs=None):
    """pairs = the part_rows() when they are worked out already."""
    book = book or Book(pump)
    pairs = pairs or part_rows(pump, book)
    rows = [row for row, _ in pairs]
    return {"id": pump.pk, "name": pump.name, "created_at": timezone.localtime(pump.created_at).isoformat(),
            "source": pump.source, "files": pump.file_names, "bodies": sum(row["quantity"] for row in rows),
            "size_mm": pump.size_mm, "batch_qty": pump.batch_qty, "warnings": pump.warnings, "parts": rows,
            "items": sorted(book.items.values(), key=lambda item: item["code"]),
            "totals": pair_totals(pairs, pump.batch_qty)}


def part_reply(pump, seq, book=None, pairs=None):
    """{"pump": reply, "part": row, "estimate": as /api/cost/estimate | null, "drawing", "operations"} or None."""
    row = next((row for row in pump.parts.all() if row.seq == seq), None)
    if row is None:
        return None
    book = book or Book(pump)
    pairs = pairs or part_rows(pump, book)
    shown, found = next(pair for pair in pairs if pair[0]["seq"] == seq)
    operations = (cost_operations.for_upload(book.cad.get(row.item_code.upper()), row.geometry, row.features)["operations"]
                  if row.make_or_buy != "buy" else [])
    return {"pump": reply(pump, book, pairs), "part": shown, "estimate": found, "operations": operations,
            "drawing": cost_drawing.reply(_part_file(row).get("views") or [], "step", "This part could not be drawn.")}


# ---------- the choices ----------

def _number(value, name, top):
    from .cost_api import BadInput, _positive_number
    number = _positive_number(value, name)
    if number is not None and number > top:
        raise BadInput(f"{name} is too large.")
    return number


def _whole(value, name, top):
    from .cost_api import BadInput
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or value != int(value) or not 1 <= value <= top:
        raise BadInput(f"{name} must be a whole number from 1 to {top:,}.")
    return int(value)


def set_batch(pump, value):
    pump.batch_qty = _whole(value, "The number of pumps", MAX_PUMPS_IN_BATCH)
    pump.save(update_fields=["batch_qty"])


def choose(row, data):
    """Puts the posted choices on a part (only the keys that were sent) and saves it; BadInput for a wrong one."""
    from .cost_api import BadInput, _current_rates, own_rate
    texts = {key: data[key] for key in ("item_code", "make_or_buy", "material_grade") if key in data}
    if any(not isinstance(value, (str, type(None))) for value in texts.values()):
        raise BadInput("The item, Make / Buy and the material must be text.")
    texts = {key: (value or "").strip() for key, value in texts.items()}
    if "item_code" in texts and texts["item_code"].upper() != row.item_code.upper():
        item = items().get(texts["item_code"].upper()) if texts["item_code"] else None
        if texts["item_code"] and item is None:
            raise BadInput("No such item.")
        # another item: its own make / buy, material and route count, not what was chosen for the old one
        row.item_code = item["code"] if item else ""
        row.make_or_buy = item["make_or_buy"] if item else row.make_or_buy
        row.material_grade, row.route, row.stock_weight_kg, row.own_rate_inr_kg = "", None, None, None
        row.unit_price, row.price_typed, row.motor_poles = None, False, None
    if "make_or_buy" in texts:
        if texts["make_or_buy"] not in ("make", "buy", ""):
            raise BadInput("Choose Make or Buy.")
        row.make_or_buy = texts["make_or_buy"]
    if "material_grade" in texts:
        rate = _current_rates().get(texts["material_grade"].upper())
        if texts["material_grade"] and rate is None:
            raise BadInput("No such material.")
        grade = rate.grade if rate else ""
        if grade != row.material_grade:     # a price typed for the old material is not the new one's
            row.own_rate_inr_kg = None
        row.material_grade = grade
    if "route_id" in data:
        route = None
        if data["route_id"] not in (None, ""):
            if isinstance(data["route_id"], bool) or not str(data["route_id"]).isdigit():
                raise BadInput("route_id must be a whole number.")
            route = CostRoute.objects.filter(pk=int(data["route_id"])).first()
            if route is None:
                raise BadInput("No such route.")
        row.route = route
    if "stock_weight_kg" in data:
        row.stock_weight_kg = _number(data["stock_weight_kg"], "The raw stock weight", 100_000) or None
    if "unit_weight_kg" in data:
        row.unit_weight_kg = _number(data["unit_weight_kg"], "The weight", 100_000) or None
    if "unit_price" in data:
        price = _number(data["unit_price"], "The unit price", MAX_PRICE)
        row.unit_price, row.price_typed = None if price is None else round(price, 2), price is not None
    if "motor_poles" in data:
        if data["motor_poles"] not in (2, 4, None) or isinstance(data["motor_poles"], bool):
            raise BadInput("Choose 2-pole or 4-pole.")
        row.motor_poles = data["motor_poles"]
    if "own_rate_inr_kg" in data:           # null = back to the market price
        row.own_rate_inr_kg = own_rate(data["own_rate_inr_kg"])
    if "quantity" in data:
        if row.pump.source != "files":
            raise BadInput("The quantity comes from the pump's STEP file.")
        row.quantity = _whole(data["quantity"], "The quantity", MAX_QUANTITY)
    row.save()


def _trial_prices(rows, prices):
    """[(row, field, price)] of the posted trial prices ({seq: row}); BadInput for a wrong one, in choose()'s words."""
    from .cost_api import BadInput, own_rate
    if not isinstance(prices, list) or not prices:
        raise BadInput("Send at least one price to try.")
    found = {}
    for entry in prices:
        seq = entry.get("seq") if isinstance(entry, dict) else None
        if isinstance(seq, bool) or not isinstance(seq, int) or seq not in rows:
            raise BadInput("No such part in this pump.")
        row = rows[seq]
        if seq in found:
            raise BadInput(f"{row.name}: send one price for a part.")
        if row.make_or_buy not in ("make", "buy"):
            raise BadInput(f"{row.name}: choose Make or Buy first.")
        field, other = ("unit_price", "own_rate_inr_kg")[::1 if row.make_or_buy == "buy" else -1]
        if other in entry:
            raise BadInput(f"{row.name} is a bought part: try its price per piece." if row.make_or_buy == "buy" else
                           f"{row.name} is a made part: try its material price per kg.")
        price = _number(entry.get(field), "The unit price", MAX_PRICE) if field == "unit_price" else own_rate(entry.get(field))
        if price is None:
            raise BadInput(f"{row.name}: type a price to try.")
        found[seq] = (row, field, round(price, 2))
    return list(found.values())


def trial(pump, prices, part=None):
    """The reply() of a pump (its parts prefetched) with prices that are only tried, see the top of the file; with
    part = a seq also "part": its part_reply(). The saved costs are worked out once, then only the tried parts again."""
    from .cost_api import BadInput
    rows = {row.seq: row for row in pump.parts.all()}
    tried = _trial_prices(rows, prices)
    if part is not None and (isinstance(part, bool) or not isinstance(part, int) or part not in rows):
        raise BadInput("No such part in this pump.")
    book = Book(pump)
    pairs = part_rows(pump, book)
    saved = pair_totals(pairs, pump.batch_qty)
    before = {row["seq"]: row for row, _ in pairs}
    for row, field, price in tried:         # in memory only: never save() these rows
        setattr(row, field, price)
        row.price_typed = row.price_typed or field == "unit_price"
        row.trial = {"trial": True, "saved_unit_cost": before[row.seq]["unit_cost"],
                     "saved_line_cost": before[row.seq]["line_cost"]}
    changed = {row.seq: part_row(row, pump.batch_qty, book) for row, _, _ in tried}
    pairs = [changed.get(pair[0]["seq"], pair) for pair in pairs]
    summary = {"seqs": [row.seq for row, _, _ in tried], "saved_per_pump": saved["per_pump"],
               "saved_batch_total": saved["batch_total"]}
    if part is None:
        return {**reply(pump, book, pairs), "trial": summary}
    found = part_reply(pump, part, book, pairs)
    found["pump"]["trial"] = summary
    return {**found["pump"], "part": found}


def take_prices(pump):
    """The market prices on every bought part that still has the price filled in from its record (offered()); a typed
    price stays. How many it was."""
    book, taken = Book(pump), 0
    for row in pump.parts.all():
        if offered(part_row(row, pump.batch_qty, book)[0]):
            row.unit_price = None
            row.save(update_fields=["unit_price"])
            taken += 1
    return taken
