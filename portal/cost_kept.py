"""23-Dec: what the STEP reader made of the catalog parts' own STEP files (portal/cost_samples/*.step), kept in
portal/cost_samples/reader_results.json.gz: {code: {"sha256", "geometry", "features", "views", "mesh", "faces"}} - the same
views and triangles as cad/service.py gives. The Cost Estimator shows them when the reader is not running; they are
used only for exactly that file (the sha256 of its text with plain line ends), never for another drawing.
"""
import functools
import gzip
import hashlib
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

RESULTS = Path(__file__).resolve().parent / "cost_samples" / "reader_results.json.gz"


def fingerprint(data):
    """The sha256 of a STEP file's text; git may give it other line ends on another PC."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


@functools.lru_cache(maxsize=1)
def results():
    try:
        with gzip.open(RESULTS, "rt", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        log.warning("Cost Estimator: the kept drawings could not be read: %s", exc)
        return {}


def of_file(data):
    """The kept result of exactly this STEP file, or None."""
    wanted = fingerprint(data)
    return next((kept for kept in results().values() if kept["sha256"] == wanted), None)


def of_part(part):
    """The kept result of a catalog part whose stored STEP file is still the catalog's own, or None."""
    if not part.step_file or (part.product_code or "").upper() not in results():
        return None
    try:
        with part.step_file.open("rb") as handle:
            return of_file(handle.read())
    except (OSError, ValueError):
        return None
