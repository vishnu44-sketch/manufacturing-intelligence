"""22-Dec: the Cost Estimator's 2D drawing of a part - owner: "present a 2d diagram with the step file".

Two ways to draw, both give the same reply shape:
- from the STEP file: the mi-cad service (cad/service.py, header X-Views: 1) projects the solid with hidden lines and
  sends each view as SVG (CadQuery's SVG export): front, top, side and a 3D view. An upload gets them in the
  /api/cost/step reply; a stored part's file is sent again by part_drawing() (kept CACHE_SECONDS per file).
- from the part's recorded design sizes, when the reader is not running: the catalog parts (cost_demo.PARTS, the
  same sizes their STEP files were made from) are drawn here as simple outline views (front, top, side; visible lines
  dark, hidden lines grey dashed). Nothing is guessed for any other part - it then says the view is unavailable.

Reply (part_drawing, and the "views" of an upload):
  {"status": "ok" | "unavailable", "from": "step" | "recorded_sizes" | null, "reason": str,
   "views": [{"key": "front"|"top"|"side"|"iso", "label": "Front"|"Top"|"Side"|"3D", "svg": "<svg ...>"}]}
An SVG from the reader is checked (clean_views): only the known view keys, at most MAX_SVG_CHARS, and nothing that
could run (no script, event attribute, link or foreign object) - the page shows it as an <img> anyway.
Never raises: a reader that is down or a file that can't be read gives status "unavailable" with the reason.
"""
import logging
import re
import threading
import time

from . import cost, cost_demo

log = logging.getLogger(__name__)

CACHE_SECONDS = 600
VIEW_LABELS = {"front": "Front", "top": "Top", "side": "Side", "iso": "3D"}
MAX_SVG_CHARS = 1_500_000
UNSAFE = re.compile(r"<\s*script|<\s*foreignObject|\son[a-z]+\s*=|javascript:|xlink:href|\shref\s*=|<\s*iframe"
                    r"|<\s*image|<!ENTITY", re.I)
NO_STEP = "This part has no STEP file yet."
READER_DOWN = "The STEP reader is not running right now."
NOT_DRAWN = "The STEP file could not be drawn."
OLD_READER = "The STEP reader gives no 2D views yet."
STROKE, HIDDEN = "#222222", "#969696"

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def clean_views(raw):
    """The reader's views as the page may show them ([] when none is usable)."""
    out = []
    for view in raw if isinstance(raw, list) else []:
        if not isinstance(view, dict):
            continue
        key, svg = view.get("key"), view.get("svg")
        if key not in VIEW_LABELS or not isinstance(svg, str) or "<svg" not in svg or len(svg) > MAX_SVG_CHARS:
            continue
        if UNSAFE.search(svg):
            continue
        out.append({"key": key, "label": VIEW_LABELS[key], "svg": svg[svg.index("<svg"):]})
    return out


def reply(views, source, reason=""):
    if views:
        return {"status": "ok", "from": source, "reason": "", "views": views}
    return {"status": "unavailable", "from": None, "reason": reason or NOT_DRAWN, "views": []}


# ---------- an outline drawing from the recorded design sizes (the catalog parts) ----------

def _num(v):
    return f"{float(v):.3f}".rstrip("0").rstrip(".")


def _svg(width, height, shapes):
    """One view: shapes in mm with y up, in a box of width x height. shape = (kind, hidden, *numbers):
    ("rect", hidden, x, y, w, h), ("circle", hidden, cx, cy, r), ("line", hidden, x1, y1, x2, y2)."""
    pad = max(width, height) * 0.08
    body = []
    for kind, hidden, *n in shapes:
        look = (f'stroke="{HIDDEN}" stroke-dasharray="4 3"' if hidden else f'stroke="{STROKE}"')
        if kind == "rect":
            x, y, w, h = n
            body.append(f'<rect x="{_num(x)}" y="{_num(height - y - h)}" width="{_num(w)}" height="{_num(h)}" {look}/>')
        elif kind == "circle":
            cx, cy, r = n
            body.append(f'<circle cx="{_num(cx)}" cy="{_num(height - cy)}" r="{_num(r)}" {look}/>')
        else:
            x1, y1, x2, y2 = n
            body.append(f'<line x1="{_num(x1)}" y1="{_num(height - y1)}" x2="{_num(x2)}" y2="{_num(height - y2)}" {look}/>')
    box = f"{_num(-pad)} {_num(-pad)} {_num(width + 2 * pad)} {_num(height + 2 * pad)}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" width="320" height="320" '
            f'preserveAspectRatio="xMidYMid meet"><g fill="none" stroke-width="1.4" vector-effect="non-scaling-stroke" '
            f'stroke-linecap="round">{"".join(body)}</g></svg>').replace(
        "/>", ' vector-effect="non-scaling-stroke"/>')


def _hidden_bands(length, height, edges):
    """Hidden vertical lines (a hole or bore seen from the side) at the given x positions."""
    return [("line", True, x, 0, x, height) for x in edges]


def outline_views(kind, s):
    """[(key, svg)] of a POC solid of cost_demo (the same orientation as the reader: shaft along X, rotor / plate /
    casing lying in XY with Z up)."""
    if kind == "shaft":
        d1, l1, d2, l2 = s["d1"], s["l1"], s["d2"], s["l2"]
        length = l1 + l2
        side = [("rect", False, 0, 0, l1, d1), ("rect", False, l1, (d1 - d2) / 2, l2, d2)]
        return [("front", _svg(length, d1, side)), ("top", _svg(length, d1, side)),
                ("side", _svg(d1, d1, [("circle", False, d1 / 2, d1 / 2, d1 / 2), ("circle", False, d1 / 2, d1 / 2, d2 / 2)]))]
    if kind == "rotor":
        d, t, bore = s["d"], s["t"], s["bore"]
        edge = [("rect", False, 0, 0, d, t), *_hidden_bands(d, t, ((d - bore) / 2, (d + bore) / 2))]
        return [("front", _svg(d, t, edge)),
                ("top", _svg(d, d, [("circle", False, d / 2, d / 2, d / 2), ("circle", False, d / 2, d / 2, bore / 2)])),
                ("side", _svg(d, t, edge))]
    if kind == "plate":
        length, w, t, hole, bolt, px, py = (s[k] for k in ("l", "w", "t", "hole", "bolt", "px", "py"))
        top = [("rect", False, 0, 0, length, w), ("circle", False, length / 2, w / 2, hole / 2)]
        top += [("circle", False, length / 2 + dx, w / 2 + dy, bolt / 2) for dx in (-px, px) for dy in (-py, py)]

        def edges(size, offset):
            return (size / 2 - hole / 2, size / 2 + hole / 2, *(size / 2 + o + b for o in (-offset, offset)
                                                                for b in (-bolt / 2, bolt / 2)))
        return [("front", _svg(length, t, [("rect", False, 0, 0, length, t), *_hidden_bands(length, t, edges(length, px))])),
                ("top", _svg(length, w, top)),
                ("side", _svg(w, t, [("rect", False, 0, 0, w, t), *_hidden_bands(w, t, edges(w, py))]))]
    if kind == "casing":
        length, w, h, wall = s["l"], s["w"], s["h"], s["wall"]

        def cut(size):
            return [("rect", False, 0, 0, size, h), ("line", True, wall, wall, wall, h),
                    ("line", True, size - wall, wall, size - wall, h), ("line", True, wall, wall, size - wall, wall)]
        return [("front", _svg(length, h, cut(length))),
                ("top", _svg(length, w, [("rect", False, 0, 0, length, w),
                                         ("rect", False, wall, wall, length - 2 * wall, w - 2 * wall)])),
                ("side", _svg(w, h, cut(w)))]
    return []


def recorded_views(part):
    """The outline views of a catalog part from its recorded design sizes ([] for any other part)."""
    for code, _description, kind, _grade, _route, sizes, *_ in cost_demo.PARTS:
        if code == (part.product_code or "").upper() and (part.drawing_no or "") == f"SIM-{code}":
            return [{"key": key, "label": VIEW_LABELS[key], "svg": svg} for key, svg in outline_views(kind, sizes)]
    return []


# ---------- a stored part ----------

def _from_reader(part):
    """(views, reason) through the reader for the part's stored STEP file."""
    if not part.step_file:
        return [], NO_STEP
    if not cost.step_reader_up():
        return [], READER_DOWN
    try:
        with part.step_file.open("rb") as handle:
            data = handle.read()
        found = cost.read_step(part.step_file.name, data, views=True)
    except cost.StepReaderDown:
        return [], READER_DOWN
    except (cost.StepRejected, OSError, ValueError) as exc:
        log.warning("Cost Estimator: the STEP file of %s could not be drawn: %s", part.product_code, exc)
        return [], NOT_DRAWN
    if "views" not in found:
        return [], OLD_READER
    return clean_views(found.get("views")), NOT_DRAWN


def part_drawing(part):
    """The stored part's 2D drawing (see the module docstring for the reply); kept CACHE_SECONDS when drawn."""
    key = (part.pk, part.step_file.name if part.step_file else "", str(part.updated_at))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    views, reason = _from_reader(part)
    if views:
        found = reply(views, "step")
    else:
        recorded = recorded_views(part)
        found = reply(recorded, "recorded_sizes") if recorded else reply([], None, reason)
    if found["status"] == "ok":
        with _lock:
            _cache[key] = (now, found)
    return found
