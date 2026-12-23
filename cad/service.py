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
import os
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


def views(path):
    """22-Dec: the part's 2D drawing - front, top, side and a 3D view as SVG (visible lines dark, hidden lines grey)."""
    import cadquery as cq
    try:
        from cadquery.occ_impl.exporters.svg import getSVG
    except ImportError:     # an older layout of the package
        from cadquery.occ_impl.exporters import getSVG

    compound = cq.Compound.makeCompound(_solids(path))
    out = []
    for key, label, turn, direction in VIEWS:
        shown = compound if turn is None else compound.rotate(cq.Vector(0, 0, 0), cq.Vector(*turn[0]), turn[1])
        try:
            svg = getSVG(shown, {"width": VIEW_SIZE, "height": VIEW_SIZE, "marginLeft": 30, "marginTop": 30,
                                 "projectionDir": direction, "showAxes": False, "showHidden": True,
                                 "strokeColor": (34, 34, 34), "hiddenColor": (150, 150, 150)})
        except Exception:   # noqa: BLE001 - one view that fails is left out, the others are still drawn
            continue
        if isinstance(svg, str) and "<svg" in svg and len(svg) <= MAX_SVG_CHARS:
            out.append({"key": key, "label": label, "svg": svg})
    return {"views": out}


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
    compound = cq.Compound.makeCompound(solids)
    box = compound.BoundingBox()

    def tessellate(tolerance, angular):
        try:    # a shape keeps its first triangulation: clear it, or a coarser step would give the same triangles
            from OCP.BRepTools import BRepTools
            BRepTools.Clean_s(compound.wrapped)
        except Exception:   # noqa: BLE001 - an older OCP: the first step's triangles are used
            pass
        vertices, triangles = compound.tessellate(tolerance, angular)
        return [(v.x, v.y, v.z) for v in vertices], triangles

    found = pick_mesh(tessellate, (box.xlen ** 2 + box.ylen ** 2 + box.zlen ** 2) ** 0.5)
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
            if status == 200 and self.headers.get("X-Views", "").strip() == "1":
                reply["views"] = views_in_child(path)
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
    args = parser.parse_args()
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
