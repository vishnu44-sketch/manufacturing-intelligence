"""09-Dec: the STEP reader - a tiny HTTP service (Python standard library + CadQuery / OpenCascade), the docker-compose
service mi-cad. Only the website (mi-web) calls it, inside Docker's network (no host port).

    GET  /health     {"ok": true, "cadquery": "<version>"}
    POST /geometry   the STEP file's bytes as the body (Content-Type: application/octet-stream,
                     X-File-Name: part.step) -> {"volume_mm3", "surface_area_mm2", "length_mm", "width_mm",
                     "height_mm", "solids", "warnings", "features"}; 400 {"detail": ...} for a file it will not read.
                     22-Dec: "features" = the face counts that tell how the part is machined (planar faces, outer
                     cylinders = turned, holes = drilled, bores = bored; null when they could not be counted).
                     With the header X-Views: 1 the reply also has "views": [{"key": "front"|"top"|"side"|"iso",
                     "label", "svg"}] - the part's 2D drawing (hidden-line projections, CadQuery's SVG export), worked
                     out in a second child process after the geometry: a view that fails or takes too long gives
                     "views": [] and never loses the geometry. Without the header the reply is as before.
    POST /mesh       22-Dec: the same body and checks as /geometry -> the part's 3D model as triangles for the page's
                     design view: {"vertices": [x, y, z, ...] (mm, 0.01 mm steps), "indices": [i, j, k, ...] (3 per
                     triangle, each face with its own vertices so edges stay sharp), "triangles", "bbox": {"min",
                     "max", "size"}, "faces": {"total", "planar", "cylindrical", "other"}, "tolerance"}; 400 {"detail"}
                     for a file it will not read or a part too detailed to send. CadQuery's tessellate() is tried from
                     fine to coarse (MESH_STEPS) until the model fits MAX_TRIANGLES / MAX_VERTICES (a reply < ~1.5 MB).
    POST /assembly   23-Dec: a whole pump - one STEP file with many bodies, or several part files sent together (their
                     bytes one after the other; X-Files: a JSON list [{"name", "size"}] in the same order) ->
                     {"source": "assembly" | "files", "bodies", "volume_mm3", "size": [l, w, h],
                      "parts": [{"name" ("" = the file gives none), "file", "quantity", "geometry" (as /geometry),
                                 "features", "faces", "mesh" (as /mesh, fine), "views" (as X-Views)}],
                      "meshes": [{"vertices", "indices"}], "placements": [{"part", "mesh", "matrix": [12 numbers, the
                      rows of a 3 x 4 matrix]}], "views": the whole pump's, "warnings"}
                     Names come from the STEP product structure. Identical bodies (same name, volume, area, faces and
                     moments of inertia) are one part with a quantity. Several files say nothing about where a part
                     sits: they are laid out side by side. One child process, ASSEMBLY_TIMEOUT_SECS: the parts first,
                     then the drawings one by one - drawings that are not ready in time are left out.

Safety: at most 20 MB, .step / .stp only, an ISO-10303-21 header; the file is written to a new temporary folder and
read by OpenCascade's STEP reader in a child process with a time limit (a hang or a crash in the reader never takes
the service down). A STEP file is data: nothing in it is ever executed. The folder is removed after each file.
Units: the STEP file's own length unit is converted by OpenCascade to mm (mm, mm2, mm3).

Run (inside the image):  python service.py --host 0.0.0.0 --port 8000
Measure one file by hand: python service.py --measure part.step   (its 2D views: python service.py --views part.step;
its 3D model: python service.py --mesh part.step)
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BYTES = 20 * 1024 * 1024
SUFFIXES = (".step", ".stp")
PARSE_TIMEOUT_SECS = int(os.getenv("CAD_PARSE_TIMEOUT", "60"))
VIEWS_TIMEOUT_SECS = int(os.getenv("CAD_VIEWS_TIMEOUT", "30"))
HOLE_MAX_DIAMETER_MM = 25.0     # 22-Dec: an inner cylinder up to this diameter is a drilled hole, a bigger one a bore
VIEW_SIZE = 320                 # px of one SVG view (the page scales it)
MAX_SVG_CHARS = 1_500_000       # a bigger view (a very detailed part) is left out
# 22-Dec: the 2D views. CadQuery projects along projectionDir; the front and side views first turn the part so that
# looking down Z shows it as a drawing does (front: X right, Z up, seen from -Y; side: Y right, Z up, seen from +X).
# (key, label, turn = (axis, degrees) or None, projection direction)
VIEWS = (("front", "Front", ((1, 0, 0), -90), (0, 0, 1)),
         ("top", "Top", None, (0, 0, 1)),
         ("side", "Side", ((1, 1, 1), -120), (0, 0, 1)),
         ("iso", "3D", None, (1, -1, 1)))


def _solids(path):
    import cadquery as cq

    shape = cq.importers.importStep(path)
    return [solid for obj in shape.vals() for solid in (obj.Solids() if hasattr(obj, "Solids") else [])]


def features(solids):
    """22-Dec: the faces that tell how the part is machined: planar faces; each distinct cylinder once (a cylinder cut
    in two faces by its seam is one), outer (turned) or inner (a hole up to HOLE_MAX_DIAMETER_MM, else a bore); the
    biggest outer diameter. Inner / outer = the face's normal points to / away from its axis."""
    import cadquery as cq
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    planar = other = 0
    cylinders = {}
    for solid in solids:
        for face in solid.Faces():
            kind = face.geomType()
            if kind == "PLANE":
                planar += 1
                continue
            if kind != "CYLINDER":
                other += 1
                continue
            surface = BRepAdaptor_Surface(face.wrapped)
            cylinder = surface.Cylinder()
            axis, radius = cylinder.Axis(), cylinder.Radius()
            loc, d = axis.Location(), axis.Direction()
            point = surface.Value((surface.FirstUParameter() + surface.LastUParameter()) / 2,
                                  (surface.FirstVParameter() + surface.LastVParameter()) / 2)
            normal = face.normalAt(cq.Vector(point.X(), point.Y(), point.Z()))
            rel = (point.X() - loc.X(), point.Y() - loc.Y(), point.Z() - loc.Z())
            along = rel[0] * d.X() + rel[1] * d.Y() + rel[2] * d.Z()
            radial = (rel[0] - along * d.X(), rel[1] - along * d.Y(), rel[2] - along * d.Z())
            inner = normal.x * radial[0] + normal.y * radial[1] + normal.z * radial[2] < 0
            # the axis line as one key: its point nearest the origin and its direction (sign made the same)
            t = loc.X() * d.X() + loc.Y() * d.Y() + loc.Z() * d.Z()
            base = (loc.X() - t * d.X(), loc.Y() - t * d.Y(), loc.Z() - t * d.Z())
            sign = -1 if (d.X(), d.Y(), d.Z()) < (0, 0, 0) else 1
            key = (round(radius, 2), inner, tuple(round(v, 1) + 0.0 for v in base),
                   tuple(round(sign * v, 3) + 0.0 for v in (d.X(), d.Y(), d.Z())))
            cylinders[key] = (inner, 2 * radius)
    outer = [dia for inner, dia in cylinders.values() if not inner]
    holes = sum(1 for inner, dia in cylinders.values() if inner and dia <= HOLE_MAX_DIAMETER_MM)
    bores = sum(1 for inner, dia in cylinders.values() if inner and dia > HOLE_MAX_DIAMETER_MM)
    return {"planar_faces": planar, "cylinders": len(cylinders), "outer_cylinders": len(outer), "holes": holes,
            "bores": bores, "other_faces": other, "max_outer_diameter_mm": round(max(outer), 3) if outer else None}


LONG_NUMBER = re.compile(r"-?\d+\.\d+(?:e[+-]?\d+)?", re.I)


def short_number(found):
    """A drawing's coordinate to 0.01 mm: '12.3456789' -> '12.35', '-1e-15' -> '0'. Pure."""
    value = round(float(found[0]), 2)
    return f"{value:.2f}".rstrip("0").rstrip(".") if value else "0"


def draw(compound, key, hidden=True):
    """One view of a shape as {"key", "label", "svg"}, or None when it can't be drawn."""
    import cadquery as cq
    try:
        from cadquery.occ_impl.exporters.svg import getSVG
    except ImportError:     # an older layout of the package
        from cadquery.occ_impl.exporters import getSVG

    label, turn, direction = next(view[1:] for view in VIEWS if view[0] == key)
    shown = compound if turn is None else compound.rotate(cq.Vector(0, 0, 0), cq.Vector(*turn[0]), turn[1])
    box = shown.BoundingBox()       # 23-Dec: a long part's image is as flat as the part, not a square with white space
    width = VIEW_SIZE if key == "iso" or box.xlen >= box.ylen else None
    height = VIEW_SIZE if key == "iso" or box.xlen < box.ylen else None
    try:
        svg = getSVG(shown, {"width": width, "height": height, "marginLeft": 30, "marginTop": 30,
                             "projectionDir": direction, "showAxes": False, "showHidden": hidden,
                             "strokeColor": (34, 34, 34), "hiddenColor": (150, 150, 150)})
    except Exception:   # noqa: BLE001 - one view that fails is left out, the others are still drawn
        return None
    if not isinstance(svg, str) or "<svg" not in svg:
        return None
    svg = re.sub(r'(?<= d=")[^"]*', lambda path: LONG_NUMBER.sub(short_number, path[0]), svg)   # a third of the size
    return {"key": key, "label": label, "svg": svg} if len(svg) <= MAX_SVG_CHARS else None


def views(path):
    """22-Dec: the part's 2D drawing - front, top, side and a 3D view as SVG (visible lines dark, hidden lines grey)."""
    import cadquery as cq

    compound = cq.Compound.makeCompound(_solids(path))
    return {"views": [view for view in (draw(compound, key) for key, *_ in VIEWS) if view]}


MESH_TIMEOUT_SECS = int(os.getenv("CAD_MESH_TIMEOUT", "45"))
MAX_TRIANGLES = 30_000          # 22-Dec: the design view's cap (with MAX_VERTICES: a JSON reply < ~1.5 MB)
MAX_VERTICES = 30_000
# (linear tolerance as a share of the part's diagonal, angular tolerance in radians): fine first, coarser until it fits
MESH_STEPS = ((0.0005, 0.15), (0.0015, 0.25), (0.004, 0.4), (0.01, 0.6), (0.025, 0.9), (0.06, 1.3))
TOO_DETAILED = "The part is too detailed to show as a 3D model."


def pack_mesh(vertices, triangles):
    """22-Dec: the page's mesh from [(x, y, z)] and [(i, j, k)]: flat lists, mm rounded to 0.01, the triangles that
    point at a missing vertex or repeat one left out, and the bounding box. Pure (no CadQuery)."""
    flat = []
    for x, y, z in vertices:
        flat.extend((round(float(x), 2) + 0.0, round(float(y), 2) + 0.0, round(float(z), 2) + 0.0))
    count = len(flat) // 3
    indices = []
    for tri in triangles:
        i, j, k = (int(v) for v in tri)
        if 0 <= i < count and 0 <= j < count and 0 <= k < count and i != j and j != k and i != k:
            indices.extend((i, j, k))
    if count:
        low = [min(flat[axis::3]) for axis in range(3)]
        high = [max(flat[axis::3]) for axis in range(3)]
    else:
        low = high = [0.0, 0.0, 0.0]
    return {"vertices": flat, "indices": indices, "triangles": len(indices) // 3,
            "bbox": {"min": low, "max": high, "size": [round(h - lo, 2) for lo, h in zip(low, high)]}}


def fits(vertex_count, triangle_count):
    return 0 < triangle_count <= MAX_TRIANGLES and vertex_count <= MAX_VERTICES


def pick_mesh(tessellate, diagonal):
    """22-Dec: the finest MESH_STEPS step whose triangles fit the caps. tessellate(tolerance, angular) ->
    (vertices, triangles). (packed mesh with its "tolerance", None when even the coarsest is too big). Pure."""
    diagonal = max(float(diagonal or 0), 1.0)
    for share, angular in MESH_STEPS:
        tolerance = round(diagonal * share, 4)
        vertices, triangles = tessellate(tolerance, angular)
        if fits(len(vertices), len(triangles)):
            mesh = pack_mesh(vertices, triangles)
            if mesh["triangles"]:
                return {**mesh, "tolerance": tolerance}
    return None


def face_counts(solids):
    planar = cylindrical = other = 0
    for solid in solids:
        for face in solid.Faces():
            kind = face.geomType()
            if kind == "PLANE":
                planar += 1
            elif kind == "CYLINDER":
                cylindrical += 1
            else:
                other += 1
    return {"total": planar + cylindrical + other, "planar": planar, "cylindrical": cylindrical, "other": other}


def mesh(path):
    """22-Dec: the part's 3D model for the design view (see /mesh). Runs in the child process."""
    import cadquery as cq

    solids = _solids(path)
    if not solids:
        raise ValueError("The STEP file holds no solid (only surfaces or wires) - export a solid body.")
    return solid_mesh(solids)


def tessellator(shape):
    def tessellate(tolerance, angular):
        try:    # a shape keeps its first triangulation: clear it, or a coarser step would give the same triangles
            from OCP.BRepTools import BRepTools
            BRepTools.Clean_s(shape.wrapped)
        except Exception:   # noqa: BLE001 - an older OCP: the first step's triangles are used
            pass
        vertices, triangles = shape.tessellate(tolerance, angular)
        return [(v.x, v.y, v.z) for v in vertices], triangles
    return tessellate


def solid_mesh(solids):
    import cadquery as cq

    compound = cq.Compound.makeCompound(solids)
    box = compound.BoundingBox()
    found = pick_mesh(tessellator(compound), (box.xlen ** 2 + box.ylen ** 2 + box.zlen ** 2) ** 0.5)
    if found is None:
        raise ValueError(TOO_DETAILED)
    return {**found, "faces": face_counts(solids)}


def measure(path):
    """The geometry of every solid in the STEP file (mm units). Runs in the child process."""
    import cadquery as cq

    solids = _solids(path)
    if not solids:
        raise ValueError("The STEP file holds no solid (only surfaces or wires) - export a solid body.")
    compound = cq.Compound.makeCompound(solids)
    box = compound.BoundingBox()
    warnings = []
    volume = sum(solid.Volume() for solid in solids)
    if volume <= 0:
        raise ValueError("The solid has no volume - it may not be closed.")
    if len(solids) > 1:
        warnings.append(f"{len(solids)} solids in the file - volume and area are their sum, the size is the box "
                        "around all of them.")
    return {"volume_mm3": round(volume, 3), "surface_area_mm2": round(sum(s.Area() for s in solids), 3),
            "length_mm": round(box.xlen, 3), "width_mm": round(box.ylen, 3), "height_mm": round(box.zlen, 3),
            "solids": len(solids), "warnings": warnings, "features": _features_or_none(solids)}


def _features_or_none(solids):
    try:
        return features(solids)
    except Exception:   # noqa: BLE001 - the face counts are extra: the geometry is still given
        return None


# ---------- 23-Dec: a whole pump (an assembly STEP, or several part files) ----------

ASSEMBLY_TIMEOUT_SECS = int(os.getenv("CAD_ASSEMBLY_TIMEOUT", "180"))
MAX_FILES = 40
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_BODIES = 400                # bodies in one pump (every screw counts)
MAX_PARTS = 80                  # different parts in one pump
MAX_DEPTH = 20                  # assemblies inside assemblies
MODEL_TRIANGLES = 45_000        # the whole pump's 3D model: the different bodies together ...
MODEL_VERTICES = 60_000
DRAWN_TRIANGLES = 200_000       # ... and with every copy of a body
MODEL_STEPS = ((0.0006, 0.3), (0.0015, 0.45), (0.004, 0.7), (0.01, 1.0), (0.03, 1.5))
SAME = 1e-4                     # two bodies whose volume and area differ by less than this share are the same part
NAME_LENGTH = 80
NOT_READ = "The STEP reader could not read this file."
# names a CAD program or OpenCascade puts in by itself: not a part's name
NO_NAME = re.compile(r"(open cascade step translator.*|=>\[.*|(manifold_)?solid(_brep)?|compound|compsolid|assembly|part|body"
                     r"|none|unnamed|untitled|unknown|no[_ ]?name|product|[\d\s:._-]*"
                     r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22,})\s*\d*", re.I)
COPY_MARK = re.compile(r"\s*(:\d+|<\d+>|\(\d+\)|\.\d{3})$")      # Screw:3, Screw<3>, Screw (3), Screw.003


def clean_name(raw):
    """A part's name from the STEP file as one short line of text ('' when it is no real name). Pure."""
    text = "".join(ch if ch.isprintable() else " " for ch in str(raw or ""))
    text = COPY_MARK.sub("", " ".join(text.split())).strip()[:NAME_LENGTH].strip()
    return "" if NO_NAME.fullmatch(text) else text


def same_part(a, b):
    """Two bodies ({"name", "volume", "area", "faces", "moments"}) are the same part. Different names stay different
    parts, also with the same shape (a left and a right one, two kinds of screw). Pure."""
    if a["name"] and b["name"] and a["name"].lower() != b["name"].lower():
        return False
    close = lambda x, y, share: abs(x - y) <= share * max(abs(x), abs(y), 1e-9)
    return (a["faces"] == b["faces"] and close(a["volume"], b["volume"], SAME) and close(a["area"], b["area"], SAME)
            and all(close(x, y, 20 * SAME) for x, y in zip(a["moments"], b["moments"])))


def group(bodies):
    """The different parts of the bodies: [[index of each copy]], in the order they come. Pure."""
    groups = []
    for i, body in enumerate(bodies):
        for members in groups:
            if same_part(bodies[members[0]], body):
                members.append(i)
                break
        else:
            groups.append([i])
    return groups


def shelves(sizes, gap):
    """Where to put boxes of (length, width) side by side on a sheet, the biggest first: [(x, y)] in the given order.
    Pure."""
    order = sorted(range(len(sizes)), key=lambda i: -sizes[i][1])
    row = max(max((s[0] for s in sizes), default=0), math.sqrt(sum((s[0] + gap) * (s[1] + gap) for s in sizes)) * 1.25)
    places, x, y, deep = [(0.0, 0.0)] * len(sizes), 0.0, 0.0, 0.0
    for i in order:
        length, width = sizes[i]
        if x and x + length > row:
            x, y, deep = 0.0, y - deep - gap, 0.0
        places[i] = (x, y - width)
        x, deep = x + length + gap, max(deep, width)
    return places


def split_files(listed, size):
    """The X-Files list checked against the body's size: [(name, start, end)]; ValueError for a wrong one. Pure."""
    if not isinstance(listed, list) or not listed:
        raise ValueError("No STEP file was sent.")
    if len(listed) > MAX_FILES:
        raise ValueError(f"At most {MAX_FILES} STEP files can be read together.")
    out, at = [], 0
    for item in listed:
        name, length = (item.get("name"), item.get("size")) if isinstance(item, dict) else (None, None)
        if not isinstance(name, str) or not isinstance(length, int) or isinstance(length, bool) or length <= 0:
            raise ValueError("A STEP file is empty.")
        name = os.path.basename(name.replace("\\", "/"))
        if not name.lower().endswith(SUFFIXES):
            raise ValueError("Only STEP files (.step or .stp) can be read.")
        if length > MAX_BYTES:
            raise ValueError(f"{name} is larger than 20 MB.")
        out.append((name, at, at + length))
        at += length
    if at != size:
        raise ValueError("The STEP files did not arrive completely.")
    return out


def named_solids(path):
    """[(name, solid placed in the file)] of a STEP file, the names from its product structure (OpenCascade's XCAF).
    A file whose structure can't be followed is read as plain solids without names."""
    import cadquery as cq
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_Label, TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

    document = TDocStd_Document(TCollection_ExtendedString("mi-cad"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise ValueError(NOT_READ)
    out = []

    def name_of(label):
        attribute = TDataStd_Name()
        return attribute.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attribute) else ""

    def walk(label, place, depth):
        if depth > MAX_DEPTH:
            raise ValueError("The assembly is nested too deeply to read.")
        if XCAFDoc_ShapeTool.IsAssembly_s(label):
            parts = TDF_LabelSequence()
            XCAFDoc_ShapeTool.GetComponents_s(label, parts, False)
            for i in range(1, parts.Length() + 1):
                part, referred = parts.Value(i), TDF_Label()
                if XCAFDoc_ShapeTool.GetReferredShape_s(part, referred):
                    walk(referred, place.Multiplied(XCAFDoc_ShapeTool.GetLocation_s(part)), depth + 1)
            return
        shape = XCAFDoc_ShapeTool.GetShape_s(label)
        if shape is None or shape.IsNull():
            return
        for solid in cq.Shape.cast(shape.Moved(place)).Solids():
            out.append((clean_name(name_of(label)), solid))
            if len(out) > MAX_BODIES:
                raise ValueError(f"The pump has more than {MAX_BODIES} bodies - export it without its small parts.")

    if reader.Transfer(document):
        free = TDF_LabelSequence()
        XCAFDoc_DocumentTool.ShapeTool_s(document.Main()).GetFreeShapes(free)
        for i in range(1, free.Length() + 1):
            walk(free.Value(i), TopLoc_Location(), 0)
    if not out:
        out = [("", solid) for solid in _solids(path)]
    if len(out) > MAX_BODIES:
        raise ValueError(f"The pump has more than {MAX_BODIES} bodies - export it without its small parts.")
    return out


def _body(name, solid, file):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid.wrapped, props)
    moments = props.PrincipalProperties().Moments()
    return {"name": name, "file": file, "solid": solid, "volume": solid.Volume(), "area": solid.Area(),
            "faces": len(solid.Faces()), "moments": sorted(moments)}


def _matrix(solid):
    """Where a body sits: the 3 x 4 matrix of its place, row by row."""
    transform = solid.wrapped.Location().Transformation()
    return [round(transform.Value(row, column), 6) + 0.0 for row in (1, 2, 3) for column in (1, 2, 3, 4)]


def _at_home(solid):
    """The body as it was drawn, without its place in the pump."""
    import cadquery as cq
    from OCP.TopLoc import TopLoc_Location

    return cq.Shape.cast(solid.wrapped.Located(TopLoc_Location()))


def _pump_model(shapes, copies, diagonal):
    """The pump's 3D model: one coarse mesh per different body, from fine to coarse until it fits. shapes = the bodies
    at home, copies = how often each is drawn."""
    for share, angular in MODEL_STEPS:
        meshes, corners, unique, drawn = [], 0, 0, 0
        for shape, count in zip(shapes, copies):
            packed = pack_mesh(*tessellator(shape)(round(max(diagonal, 1.0) * share, 4), angular))
            meshes.append({"vertices": packed["vertices"], "indices": packed["indices"]})
            corners, unique = corners + len(packed["vertices"]) // 3, unique + packed["triangles"]
            drawn += packed["triangles"] * count
            if corners > MODEL_VERTICES or unique > MODEL_TRIANGLES or drawn > DRAWN_TRIANGLES:
                break
        else:
            return meshes
    return []


def assembly(folder):
    """Reads the pump in a folder (files.json + the files) and writes pump.json, then a line per drawing to
    drawings.jsonl ({"part": index or null, "view"}). Runs in the child process."""
    import cadquery as cq

    with open(os.path.join(folder, "files.json"), encoding="utf-8") as handle:
        listed = json.load(handle)
    many = len(listed) > 1
    warnings, bodies, sheets = [], [], []
    for item in listed:
        try:
            found = named_solids(os.path.join(folder, item["stored"]))
        except ValueError as exc:
            raise ValueError(f"{item['name']}: {exc}" if many else str(exc)) from None
        except Exception:   # noqa: BLE001 - say which file it was
            raise ValueError(f"{item['name']}: {NOT_READ}" if many else NOT_READ) from None
        read = [_body(name, solid, item["name"]) for name, solid in found]
        good = [body for body in read if body["volume"] > 0]
        if not good:
            words = "it holds no solid (only surfaces or wires) - export a solid body."
            raise ValueError(f"{item['name']}: {words}" if many else f"The STEP file can't be used: {words}")
        if len(good) < len(read):
            warnings.append(f"{len(read) - len(good)} bodies without a volume were left out.")
        sheets.append(good)
        bodies.extend(good)
        if len(bodies) > MAX_BODIES:
            raise ValueError(f"The pump has more than {MAX_BODIES} bodies - export it without its small parts.")
    if many:                    # the files say nothing about where a part sits: side by side
        boxes = [cq.Compound.makeCompound([body["solid"] for body in good]).BoundingBox() for good in sheets]
        gap = 0.06 * max(max(box.xlen, box.ylen) for box in boxes)
        for good, box, (x, y) in zip(sheets, boxes, shelves([(box.xlen, box.ylen) for box in boxes], gap)):
            move = cq.Location(cq.Vector(x - box.xmin, y - box.ymin, -box.zmin))
            for body in good:
                body["solid"] = body["solid"].moved(move)
    groups = group(bodies)
    if len(groups) > MAX_PARTS:
        raise ValueError(f"The pump has more than {MAX_PARTS} different parts - export it without its small parts.")

    parts, homes, taken = [], [], set()
    for members in groups:
        first = bodies[members[0]]
        name = next((bodies[i]["name"] for i in members if bodies[i]["name"]), "")
        shown, number = name, 1
        while shown and shown.lower() in taken:     # two different shapes of one name: Motor, Motor (2)
            number += 1
            shown = f"{name} ({number})"
        taken.add(shown.lower())
        home = _at_home(first["solid"])
        box = home.BoundingBox()
        try:
            fine = {**solid_mesh([home]), "faces": None}
        except Exception:   # noqa: BLE001 - a part too detailed for a 3D model is still costed
            fine = None
        homes.append(home)
        parts.append({"name": shown, "file": first["file"], "quantity": len(members),
                      "geometry": {"volume_mm3": round(first["volume"], 3), "surface_area_mm2": round(first["area"], 3),
                                   "length_mm": round(box.xlen, 3), "width_mm": round(box.ylen, 3),
                                   "height_mm": round(box.zlen, 3)},
                      "features": _features_or_none([home]), "faces": face_counts([home]), "mesh": fine})

    compound = cq.Compound.makeCompound([body["solid"] for body in bodies])
    box = compound.BoundingBox()
    # copies that share one shape in the file share one mesh; a copy with its own coordinates brings its own
    shapes, copies, placements = [], [], []
    for number, members in enumerate(groups):
        for i in members:
            solid = bodies[i]["solid"]
            found = next((k for k, shape in enumerate(shapes) if shape.wrapped.IsPartner(solid.wrapped)), None)
            if found is None:
                found = len(shapes)
                shapes.append(_at_home(solid))
                copies.append(0)
            copies[found] += 1
            placements.append({"part": number, "mesh": found, "matrix": _matrix(solid)})
    meshes = _pump_model(shapes, copies, math.sqrt(box.xlen ** 2 + box.ylen ** 2 + box.zlen ** 2))
    if not meshes:
        warnings.append("The pump is too detailed to show as one 3D model.")
    reply = {"source": "files" if many else "assembly", "bodies": len(bodies),
             "volume_mm3": round(sum(body["volume"] for body in bodies), 3),
             "size": [round(v, 3) for v in (box.xlen, box.ylen, box.zlen)], "parts": parts, "meshes": meshes,
             "placements": placements if meshes else [], "warnings": warnings}
    ready = os.path.join(folder, "pump.part")
    with open(ready, "w", encoding="utf-8") as handle:
        json.dump(reply, handle, separators=(",", ":"))
    os.replace(ready, os.path.join(folder, "pump.json"))

    # the drawings, the cheap and most needed first; the time limit may cut the rest off
    wanted = [(i, "iso") for i in range(len(homes))] + [(None, key) for key in ("front", "top", "side", "iso")]
    wanted += [(i, key) for i in range(len(homes)) for key in ("front", "top", "side")]
    with open(os.path.join(folder, "drawings.jsonl"), "w", encoding="utf-8") as handle:
        for part, key in wanted:
            view = draw(compound if part is None else homes[part], key, hidden=part is not None and key != "iso")
            if view:
                handle.write(json.dumps({"part": part, "view": view}) + "\n")
                handle.flush()


def read_assembly(folder):
    """The child's pump.json with its drawings put in: (status, reply dict)."""
    path = os.path.join(folder, "pump.json")
    if not os.path.exists(path):
        return 400, {"detail": NOT_READ}
    with open(path, encoding="utf-8") as handle:
        reply = json.load(handle)
    if "detail" in reply:
        return 400, reply
    drawings = {}
    try:
        with open(os.path.join(folder, "drawings.jsonl"), encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:      # the last line, cut off by the time limit
                    continue
                drawings.setdefault(row["part"], []).append(row["view"])
    except OSError:
        pass
    order = [key for key, *_ in VIEWS]
    for number, part in enumerate(reply["parts"]):
        part["views"] = sorted(drawings.get(number, []), key=lambda view: order.index(view["key"]))
    reply["views"] = sorted(drawings.get(None, []), key=lambda view: order.index(view["key"]))
    if len(reply["views"]) < 3 or any(len(part["views"]) < 4 for part in reply["parts"]):
        reply["warnings"].append("Some drawings could not be made in time.")
    return 200, reply


def assembly_in_child(folder):
    """23-Dec: assembly() in its own child process with its own time limit: (status, reply dict)."""
    late = False
    try:
        subprocess.run([sys.executable, os.path.abspath(__file__), "--assembly", folder], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=ASSEMBLY_TIMEOUT_SECS, cwd=folder)
    except subprocess.TimeoutExpired:
        late = True
    status, reply = read_assembly(folder)
    if status != 200 and late:
        reply = {"detail": f"The pump took longer than {ASSEMBLY_TIMEOUT_SECS} s to read."}
    return status, reply


def measure_in_child(path):
    """measure() in a child process with a time limit: (status, reply dict)."""
    try:
        done = subprocess.run([sys.executable, os.path.abspath(__file__), "--measure", path], capture_output=True,
                              timeout=PARSE_TIMEOUT_SECS, text=True, cwd=os.path.dirname(path))
    except subprocess.TimeoutExpired:
        return 400, {"detail": f"The STEP file took longer than {PARSE_TIMEOUT_SECS} s to read."}
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if done.returncode != 0 or not lines:
        return 400, {"detail": "The STEP reader could not read this file."}
    reply = json.loads(lines[-1])
    if "detail" in reply:
        return 400, reply
    return 200, reply


def views_in_child(path):
    """22-Dec: views() in its own child process with its own time limit: the list of views ([] when it fails)."""
    try:
        done = subprocess.run([sys.executable, os.path.abspath(__file__), "--views", path], capture_output=True,
                              timeout=VIEWS_TIMEOUT_SECS, text=True, cwd=os.path.dirname(path))
    except subprocess.TimeoutExpired:
        return []
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if done.returncode != 0 or not lines:
        return []
    try:
        found = json.loads(lines[-1]).get("views")
    except ValueError:
        return []
    return found if isinstance(found, list) else []


def mesh_in_child(path):
    """22-Dec: mesh() in its own child process with its own time limit: (status, reply dict)."""
    try:
        done = subprocess.run([sys.executable, os.path.abspath(__file__), "--mesh", path], capture_output=True,
                              timeout=MESH_TIMEOUT_SECS, text=True, cwd=os.path.dirname(path))
    except subprocess.TimeoutExpired:
        return 400, {"detail": f"The 3D model took longer than {MESH_TIMEOUT_SECS} s to build."}
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if done.returncode != 0 or not lines:
        return 400, {"detail": "The STEP reader could not build a 3D model of this file."}
    try:
        reply = json.loads(lines[-1])
    except ValueError:
        return 400, {"detail": "The STEP reader could not build a 3D model of this file."}
    return (400 if "detail" in reply else 200), reply


class Handler(BaseHTTPRequestHandler):
    server_version = "mi-cad/1"

    def _send(self, status, data):
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            try:
                import cadquery
                version = getattr(cadquery, "__version__", "")
            except ImportError:
                return self._send(500, {"ok": False, "detail": "cadquery is not installed"})
            return self._send(200, {"ok": True, "cadquery": version})
        return self._send(404, {"detail": "Not found."})

    def do_POST(self):
        route = self.path.rstrip("/")
        if route == "/assembly":
            return self._assembly()
        if route not in ("/geometry", "/mesh"):
            return self._send(404, {"detail": "Not found."})
        name = os.path.basename(self.headers.get("X-File-Name", "") or "part.step")
        if not name.lower().endswith(SUFFIXES):
            return self._send(400, {"detail": "Only a STEP file (.step or .stp) can be read."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size <= 0:
            return self._send(400, {"detail": "The file is empty."})
        if size > MAX_BYTES:
            return self._send(413, {"detail": "The STEP file is larger than 20 MB."})
        data = self.rfile.read(size)
        if b"ISO-10303-21" not in data[:2048]:
            return self._send(400, {"detail": "This file is not a STEP file (no ISO-10303-21 header)."})
        folder = tempfile.mkdtemp(prefix="mi-cad-")
        try:
            path = os.path.join(folder, "upload" + os.path.splitext(name)[1].lower())
            with open(path, "wb") as handle:
                handle.write(data)
            if route == "/mesh":
                status, reply = mesh_in_child(path)
                return self._send(status, reply)
            status, reply = measure_in_child(path)
            # a file with several bodies is a pump (/assembly): its drawing is made there
            if status == 200 and self.headers.get("X-Views", "").strip() == "1" and reply.get("solids") == 1:
                reply["views"] = views_in_child(path)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return self._send(status, reply)

    def _assembly(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size > MAX_TOTAL_BYTES:
            return self._send(413, {"detail": f"The STEP files are larger than {MAX_TOTAL_BYTES // 1024 // 1024} MB together."})
        try:
            files = split_files(json.loads(self.headers.get("X-Files", "[]")), max(size, 0))
        except ValueError as exc:       # json's error is a ValueError too: its text is not for the user
            message = "The list of STEP files can't be read." if isinstance(exc, json.JSONDecodeError) else str(exc)
            return self._send(400, {"detail": message})
        data = self.rfile.read(size)
        folder = tempfile.mkdtemp(prefix="mi-cad-")
        try:
            listed = []
            for number, (name, start, end) in enumerate(files):
                if b"ISO-10303-21" not in data[start:start + 2048]:
                    return self._send(400, {"detail": f"{name} is not a STEP file (no ISO-10303-21 header)."})
                stored = f"upload{number}{os.path.splitext(name)[1].lower()}"
                with open(os.path.join(folder, stored), "wb") as handle:
                    handle.write(data[start:end])
                listed.append({"name": name, "stored": stored})
            with open(os.path.join(folder, "files.json"), "w", encoding="utf-8") as handle:
                json.dump(listed, handle)
            status, reply = assembly_in_child(folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return self._send(status, reply)

    def log_message(self, fmt, *args):  # one short line per request on stdout (no file names)
        sys.stdout.write("%s %s\n" % (self.command, fmt % args))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--measure", help="measure one STEP file and print its geometry as JSON")
    parser.add_argument("--views", help="draw one STEP file's 2D views and print them as JSON")
    parser.add_argument("--mesh", help="build one STEP file's 3D model (triangles) and print it as JSON")
    parser.add_argument("--assembly", help="read the pump in this folder (files.json and its STEP files)")
    args = parser.parse_args()
    if args.assembly:
        try:
            assembly(args.assembly)
        except Exception as exc:  # noqa: BLE001 - any reader error becomes a message for the user
            path = os.path.join(args.assembly, "pump.json")
            if not os.path.exists(path):    # after pump.json only a drawing failed: the parts stay
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump({"detail": str(exc) if isinstance(exc, ValueError) else NOT_READ}, handle)
        return
    if args.mesh:
        try:
            print(json.dumps(mesh(args.mesh), separators=(",", ":")))
        except Exception as exc:  # noqa: BLE001 - any reader error becomes a message for the user
            message = str(exc) if isinstance(exc, ValueError) else "The STEP reader could not build a 3D model of this file."
            print(json.dumps({"detail": message}))
        return
    if args.views:
        try:
            print(json.dumps(views(args.views)))
        except Exception:  # noqa: BLE001 - no drawing is not an error for the page
            print(json.dumps({"views": []}))
        return
    if args.measure:
        try:
            print(json.dumps(measure(args.measure)))
        except Exception as exc:  # noqa: BLE001 - any reader error becomes a message for the user
            message = str(exc) if isinstance(exc, ValueError) else "The STEP reader could not read this file."
            print(json.dumps({"detail": message}))
        return
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"mi-cad STEP reader on {args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
