"""22-Dec: the Cost Estimator's 3D design view of a part - owner: "show that STEP file as the design (the design comes
from the STEP file, so show it back)". The page turns, zooms and pans it (three.js); this module only gives triangles.

Two ways to build it, both give the same reply shape:
- from the STEP file: the mi-cad service's POST /mesh (cad/service.py) tessellates the solid (CadQuery) from fine to
  coarse until it fits MAX_TRIANGLES / MAX_VERTICES. An upload sends its file again (POST /api/cost/mesh); a stored
  part's file is sent by part_mesh() (kept CACHE_SECONDS per file).
- when the reader is not running (or is older, without /mesh): a catalog part's model as the reader built it from the
  same STEP file, kept next to the file (cost_kept.py). Nothing is guessed for any other part or file - it then says the
  view is unavailable (the page shows the 2D drawing instead when it has one).

Reply (part_mesh, upload_mesh):
  {"status": "ok" | "unavailable", "from": "step" | null, "reason": str,
   "mesh": {"vertices": [x, y, z, ...] (mm), "indices": [i, j, k, ...], "triangles": n,
            "bbox": {"min": [x, y, z], "max": [x, y, z], "size": [l, w, h]}} | null,
   "faces": {"total", "planar", "cylindrical", "other"} | null}
Each face has its own vertices (sharp edges between faces, smooth round faces). A reader's mesh is checked
(clean_mesh): numbers only, indices in range, at most MAX_TRIANGLES / MAX_VERTICES - else it is not shown.
A stored part never raises; an upload raises cost.StepRejected for a file the reader will not read (the view: 400).
"""
import logging
import math
import threading
import time

import httpx

from . import cost, cost_kept
from .cost_drawing import NO_STEP, READER_DOWN

log = logging.getLogger(__name__)

CACHE_SECONDS = 600
CACHE_ITEMS = 24                 # a mesh is up to ~1.5 MB: only the last few are kept
MAX_TRIANGLES = 30_000           # the same caps as cad/service.py
MAX_VERTICES = 30_000
OLD_READER = "The STEP reader gives no 3D model yet."
NOT_BUILT = "The 3D model could not be built from the STEP file."
FACE_KEYS = ("total", "planar", "cylindrical", "other")

_cache = {}
_lock = threading.Lock()


class OldReader(Exception):
    """The mi-cad service answers but has no /mesh (an image built before 22-Dec)."""


def clear_cache():
    with _lock:
        _cache.clear()


def reply(mesh, faces, source, reason=""):
    if mesh:
        return {"status": "ok", "from": source, "reason": "", "mesh": mesh, "faces": faces}
    return {"status": "unavailable", "from": None, "reason": reason or NOT_BUILT, "mesh": None, "faces": None}


def _bbox(flat):
    if not flat:
        return {"min": [0.0, 0.0, 0.0], "max": [0.0, 0.0, 0.0], "size": [0.0, 0.0, 0.0]}
    low = [min(flat[axis::3]) for axis in range(3)]
    high = [max(flat[axis::3]) for axis in range(3)]
    return {"min": low, "max": high, "size": [round(h - lo, 2) for lo, h in zip(low, high)]}


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clean_mesh(raw):
    """The reader's mesh as the page may draw it, or None (not a mesh, too big, a bad number or index)."""
    if not isinstance(raw, dict):
        return None
    vertices, indices = raw.get("vertices"), raw.get("indices")
    if not isinstance(vertices, list) or not isinstance(indices, list):
        return None
    if not vertices or not indices or len(vertices) % 3 or len(indices) % 3:
        return None
    count = len(vertices) // 3
    if count > MAX_VERTICES or len(indices) // 3 > MAX_TRIANGLES:
        return None
    if not all(_number(v) for v in vertices):
        return None
    if not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < count for i in indices):
        return None
    flat = [round(float(v), 2) + 0.0 for v in vertices]
    return {"vertices": flat, "indices": list(indices), "triangles": len(indices) // 3, "bbox": _bbox(flat)}


def clean_faces(raw):
    """The face counts ({total, planar, cylindrical, other}, whole numbers >= 0), or None."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in FACE_KEYS:
        v = raw.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            return None
        out[key] = v
    return out


def kept_reply(kept, reason):
    """The kept model of a catalog STEP file (cost_kept.py), else unavailable with the reason."""
    mesh = clean_mesh(kept["mesh"]) if kept else None
    return reply(mesh, clean_faces(kept["faces"]), "step") if mesh else reply(None, None, None, reason)


# ---------- the reader ----------

def read_mesh(name, data):
    """The reader's (mesh, faces) of a STEP file's bytes. cost.StepReaderDown when it is not reachable, OldReader
    without /mesh, cost.StepRejected for a file it will not read (or a part too detailed); (None, None) for a mesh
    that fails clean_mesh."""
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": name.replace("\\", "/").rsplit("/", 1)[-1]}
    try:
        answer = httpx.post(f"{cost.service_url()}/mesh", content=data, timeout=cost.STEP_TIMEOUT_SECS, headers=headers)
    except httpx.HTTPError as exc:
        cost._health.update(at=time.monotonic(), up=False)
        raise cost.StepReaderDown(READER_DOWN) from exc
    if answer.status_code == 404:
        raise OldReader(OLD_READER)
    if answer.status_code in (400, 413, 422):
        try:
            detail = answer.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise cost.StepRejected(detail or NOT_BUILT)
    if answer.status_code != 200:
        raise cost.StepReaderDown(READER_DOWN)
    cost._health.update(at=time.monotonic(), up=True)
    try:
        found = answer.json()
    except ValueError:
        return None, None
    mesh = clean_mesh(found)
    return mesh, clean_faces(found.get("faces")) if mesh else None


def upload_mesh(name, data):
    """An uploaded STEP file's 3D model; the reader down or older -> the kept model when it is a catalog part's own file,
    else unavailable with the reason. cost.StepRejected passes through (the view: 400)."""
    try:
        mesh, faces = read_mesh(name, data)
    except (cost.StepReaderDown, OldReader) as exc:
        return kept_reply(cost_kept.of_file(data), str(exc))
    if mesh:
        return reply(mesh, faces, "step")
    return kept_reply(cost_kept.of_file(data), NOT_BUILT)


def _from_reader(part):
    if not part.step_file:
        return None, None, NO_STEP
    if not cost.step_reader_up():
        return None, None, READER_DOWN
    try:
        with part.step_file.open("rb") as handle:
            data = handle.read()
        mesh, faces = read_mesh(part.step_file.name, data)
    except (cost.StepReaderDown, OldReader) as exc:
        return None, None, str(exc)
    except (cost.StepRejected, OSError, ValueError) as exc:
        log.warning("Cost Estimator: no 3D model of %s: %s", part.product_code, exc)
        return None, None, str(exc) if isinstance(exc, cost.StepRejected) and str(exc) else NOT_BUILT
    return mesh, faces, NOT_BUILT


def part_mesh(part):
    """A stored part's 3D model (see the module docstring); kept CACHE_SECONDS when built. Never raises."""
    key = (part.pk, part.step_file.name if part.step_file else "", str(part.updated_at))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    mesh, faces, reason = _from_reader(part)
    if mesh:
        found = reply(mesh, faces, "step")
    else:
        found = kept_reply(cost_kept.of_part(part), reason)
    if found["status"] == "ok":
        with _lock:
            _cache[key] = (now, found)
            while len(_cache) > CACHE_ITEMS:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
    return found
