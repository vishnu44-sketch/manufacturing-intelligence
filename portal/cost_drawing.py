"""22-Dec: the Cost Estimator's 2D drawing of a part - owner: "present a 2d diagram with the step file".

Two ways to draw, both give the same reply shape:
- from the STEP file: the mi-cad service (cad/service.py, header X-Views: 1) projects the solid with hidden lines and
  sends each view as SVG (CadQuery's SVG export): front, top, side and a 3D view. An upload gets them in the
  /api/cost/step reply; a stored part's file is sent again by part_drawing() (kept CACHE_SECONDS per file).
- when the reader is not running: a catalog part's drawing as the reader made it from the same STEP file, kept next to
  the file (cost_kept.py). Nothing is guessed for any other part - it then says the view is unavailable.

Reply (part_drawing, and the "views" of an upload):
  {"status": "ok" | "unavailable", "from": "step" | null, "reason": str,
   "views": [{"key": "front"|"top"|"side"|"iso", "label": "Front"|"Top"|"Side"|"3D", "svg": "<svg ...>"}]}
An SVG from the reader is checked (clean_views): only the known view keys, at most MAX_SVG_CHARS, and nothing that
could run (no script, event attribute, link or foreign object) - the page shows it as an <img> anyway.
Never raises: a reader that is down or a file that can't be read gives status "unavailable" with the reason.
"""
import logging
import re
import threading
import time

from . import cost, cost_kept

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
        kept = cost_kept.of_part(part)
        found = reply(clean_views(kept["views"]), "step") if kept else reply([], None, reason)
    if found["status"] == "ok":
        with _lock:
            _cache[key] = (now, found)
    return found
