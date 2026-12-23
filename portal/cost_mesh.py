"""22-Dec: the Cost Estimator's 3D design view of a part - owner: "show that STEP file as the design (the design comes
from the STEP file, so show it back)". The page turns, zooms and pans it (three.js); this module only gives triangles.

Two ways to build it, both give the same reply shape:
- from the STEP file: the mi-cad service's POST /mesh (cad/service.py) tessellates the solid (CadQuery) from fine to
  coarse until it fits MAX_TRIANGLES / MAX_VERTICES. An upload sends its file again (POST /api/cost/mesh); a stored
  part's file is sent by part_mesh() (kept CACHE_SECONDS per file).
- from the part's recorded design sizes, when the reader is not running (or is older, without /mesh): the catalog parts
  (cost_demo.PARTS, the same sizes their STEP files were made from, the same orientation) are built here from
  cylinders, discs, rings and boxes. Nothing is guessed for any other part - it then says the view is unavailable (the
  page shows the 2D drawing instead when it has one).

Reply (part_mesh, upload_mesh):
  {"status": "ok" | "unavailable", "from": "step" | "recorded_sizes" | null, "reason": str,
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

from . import cost, cost_demo
from .cost_drawing import NO_STEP, READER_DOWN

log = logging.getLogger(__name__)

CACHE_SECONDS = 600
CACHE_ITEMS = 24                 # a mesh is up to ~1.5 MB: only the last few are kept
MAX_TRIANGLES = 30_000           # the same caps as cad/service.py
MAX_VERTICES = 30_000
SEGMENTS = 64                    # points around a circle of a recorded-size model
OLD_READER = "The STEP reader gives no 3D model yet."
NOT_BUILT = "The 3D model could not be built from the STEP file."
NOT_CATALOG = "No STEP file or design sizes are recorded for this part."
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


# ---------- a model from the recorded design sizes (the catalog parts) ----------

class _Builder:
    """Faces of triangles; each face has its own vertices."""

    def __init__(self):
        self.vertices, self.triangles = [], []

    def face(self, points, triangles):
        start = len(self.vertices)
        self.vertices.extend(points)
        self.triangles.extend((a + start, b + start, c + start) for a, b, c in triangles)

    def flat(self, points2d, triangles, z, up=True):
        """A flat face lying at height z, its triangles turned to face up (+Z) or down."""
        tris = []
        for a, b, c in triangles:
            (ax, ay), (bx, by), (cx, cy) = points2d[a], points2d[b], points2d[c]
            ccw = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0
            tris.append((a, b, c) if ccw == up else (a, c, b))
        self.face([(x, y, z) for x, y in points2d], tris)

    def wall(self, loop, z0, z1, outward=True, smooth=True):
        """The side of a closed counter-clockwise loop from z0 to z1 (one face when smooth, else one per side)."""
        n = len(loop)
        if smooth:
            points = [(x, y, z0) for x, y in loop] + [(x, y, z1) for x, y in loop]
            tris = []
            for i in range(n):
                j = (i + 1) % n
                quad = ((i, j, n + j), (i, n + j, n + i))
                tris.extend(quad if outward else tuple((a, c, b) for a, b, c in quad))
            self.face(points, tris)
            return
        for i in range(n):
            (px, py), (qx, qy) = loop[i], loop[(i + 1) % n]
            quad = ((0, 1, 2), (0, 2, 3))
            self.face([(px, py, z0), (qx, qy, z0), (qx, qy, z1), (px, py, z1)],
                      quad if outward else tuple((a, c, b) for a, b, c in quad))

    def mesh(self, turn=None):
        points = self.vertices if turn is None else [turn(p) for p in self.vertices]
        flat = [round(float(v), 2) + 0.0 for p in points for v in p]
        indices = [i for tri in self.triangles for i in tri]
        return {"vertices": flat, "indices": indices, "triangles": len(self.triangles), "bbox": _bbox(flat)}


def _circle(cx, cy, r, n=SEGMENTS):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def _band(outer, inner):
    """The flat ring between two loops of the same length (point k of one faces point k of the other)."""
    n = len(outer)
    tris = []
    for i in range(n):
        j = (i + 1) % n
        tris.extend(((i, j, n + j), (i, n + j, n + i)))
    return outer + inner, tris


def _disc(cx, cy, r):
    ring = _circle(cx, cy, r)
    n = len(ring)
    return [(cx, cy)] + ring, [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rect_face(x0, y0, x1, y1):
    return _rect(x0, y0, x1, y1), [(0, 1, 2), (0, 2, 3)]


def _rect_with_hole(x0, y0, x1, y1, cx, cy, r):
    """A rectangle with a round hole: the band between the hole and the rectangle, matched along rays from the
    hole's centre (the rectangle's corners are rays too, so each outer step runs along one side)."""
    corners = [math.atan2(y - cy, x - cx) % (2 * math.pi) for x, y in _rect(x0, y0, x1, y1)]
    angles = sorted(set([round(2 * math.pi * k / SEGMENTS, 9) for k in range(SEGMENTS)] + [round(a, 9) for a in corners]))
    outer, inner = [], []
    for a in angles:
        dx, dy = math.cos(a), math.sin(a)
        reach = min((x1 - cx) / dx if dx > 1e-12 else (x0 - cx) / dx if dx < -1e-12 else math.inf,
                    (y1 - cy) / dy if dy > 1e-12 else (y0 - cy) / dy if dy < -1e-12 else math.inf)
        outer.append((cx + reach * dx, cy + reach * dy))
        inner.append((cx + r * dx, cy + r * dy))
    return _band(outer, inner)


def _holed_plate_face(length, width, holes):
    """The face of a length x width plate (centred) with round holes [(cx, cy, r)]: a grid of cells, one per hole
    column / row, each cell a plain rectangle or a rectangle with its hole."""
    def edges(centres, size):
        centres = sorted(set(centres))
        return [-size / 2] + [(a + b) / 2 for a, b in zip(centres, centres[1:])] + [size / 2]
    xs, ys = edges([h[0] for h in holes], length), edges([h[1] for h in holes], width)
    points, tris = [], []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            hole = next((h for h in holes if x0 < h[0] < x1 and y0 < h[1] < y1), None)
            cell = _rect_with_hole(x0, y0, x1, y1, *hole) if hole else _rect_face(x0, y0, x1, y1)
            start = len(points)
            points.extend(cell[0])
            tris.extend((a + start, b + start, c + start) for a, b, c in cell[1])
    return points, tris


def recorded_mesh(kind, s):
    """(mesh, faces) of a POC solid of cost_demo, in the reader's orientation (cost_demo.make_solid): a shaft along X
    from x = 0, a rotor / casing standing on z = 0, a plate centred on the origin."""
    b = _Builder()
    if kind == "shaft":
        d1, l1, d2, l2 = s["d1"], s["l1"], s["d2"], s["l2"]
        b.flat(*_disc(0, 0, d1 / 2), 0, up=False)
        b.wall(_circle(0, 0, d1 / 2), 0, l1)
        b.flat(*_band(_circle(0, 0, d1 / 2), _circle(0, 0, d2 / 2)), l1)
        b.wall(_circle(0, 0, d2 / 2), l1, l1 + l2)
        b.flat(*_disc(0, 0, d2 / 2), l1 + l2)
        # built along Z, turned so the axis runs along X ((a, b, c) -> (c, a, b) keeps the faces' sides)
        return b.mesh(turn=lambda p: (p[2], p[0], p[1])), {"total": 5, "planar": 3, "cylindrical": 2, "other": 0}
    if kind == "rotor":
        d, t, bore = s["d"], s["t"], s["bore"]
        ring = _band(_circle(0, 0, d / 2), _circle(0, 0, bore / 2))
        b.flat(*ring, 0, up=False)
        b.flat(*ring, t)
        b.wall(_circle(0, 0, d / 2), 0, t)
        b.wall(_circle(0, 0, bore / 2), 0, t, outward=False)
        return b.mesh(), {"total": 4, "planar": 2, "cylindrical": 2, "other": 0}
    if kind == "plate":
        length, w, t, hole, bolt, px, py = (s[k] for k in ("l", "w", "t", "hole", "bolt", "px", "py"))
        holes = [(0.0, 0.0, hole / 2)] + [(dx, dy, bolt / 2) for dx in (-px, px) for dy in (-py, py)]
        face = _holed_plate_face(length, w, holes)
        b.flat(*face, -t / 2, up=False)
        b.flat(*face, t / 2)
        b.wall(_rect(-length / 2, -w / 2, length / 2, w / 2), -t / 2, t / 2, smooth=False)
        for cx, cy, r in holes:
            b.wall(_circle(cx, cy, r), -t / 2, t / 2, outward=False)
        return b.mesh(), {"total": 11, "planar": 6, "cylindrical": 5, "other": 0}
    if kind == "casing":
        length, w, h, wall = s["l"], s["w"], s["h"], s["wall"]
        outer = _rect(-length / 2, -w / 2, length / 2, w / 2)
        inner = _rect(-length / 2 + wall, -w / 2 + wall, length / 2 - wall, w / 2 - wall)
        b.flat(*_rect_face(-length / 2, -w / 2, length / 2, w / 2), 0, up=False)
        b.wall(outer, 0, h, smooth=False)
        b.flat(*_band(outer, inner), h)                       # the rim on top
        b.wall(inner, wall, h, outward=False, smooth=False)
        b.flat(*_rect_face(-length / 2 + wall, -w / 2 + wall, length / 2 - wall, w / 2 - wall), wall)
        return b.mesh(), {"total": 11, "planar": 11, "cylindrical": 0, "other": 0}
    return None, None


def catalog_design(part):
    """(kind, sizes) of a catalog part (the same check as cost_drawing.recorded_views), else None."""
    if part is None:
        return None
    for code, _description, kind, _grade, _route, sizes, *_ in cost_demo.PARTS:
        if code == (part.product_code or "").upper() and (part.drawing_no or "") == f"SIM-{code}":
            return kind, sizes
    return None


def recorded_reply(part, reason):
    found = catalog_design(part)
    if found:
        mesh, faces = recorded_mesh(*found)
        if mesh:
            return reply(mesh, faces, "recorded_sizes")
    return reply(None, None, None, reason)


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


def upload_mesh(name, data, part=None):
    """An uploaded STEP file's 3D model; the reader down or older -> the catalog part's recorded sizes (part = the
    item the file is for), else unavailable with the reason. cost.StepRejected passes through (the view: 400)."""
    try:
        mesh, faces = read_mesh(name, data)
    except (cost.StepReaderDown, OldReader) as exc:
        return recorded_reply(part, str(exc))
    if mesh:
        return reply(mesh, faces, "step")
    return recorded_reply(part, NOT_BUILT)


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
        found = recorded_reply(part, reason if part.step_file or catalog_design(part) else NOT_CATALOG)
    if found["status"] == "ok":
        with _lock:
            _cache[key] = (now, found)
            while len(_cache) > CACHE_ITEMS:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
    return found
