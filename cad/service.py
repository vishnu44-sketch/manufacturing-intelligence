"""09-Dec: the STEP reader - a tiny HTTP service (Python standard library + CadQuery / OpenCascade), the docker-compose
service mi-cad. Only the website (mi-web) calls it, inside Docker's network (no host port).

    GET  /health     {"ok": true, "cadquery": "<version>"}
    POST /geometry   the STEP file's bytes as the body (Content-Type: application/octet-stream,
                     X-File-Name: part.step) -> {"volume_mm3", "surface_area_mm2", "length_mm", "width_mm",
                     "height_mm", "solids", "warnings"}; 400 {"detail": ...} for a file it will not read.

Safety: at most 20 MB, .step / .stp only, an ISO-10303-21 header; the file is written to a new temporary folder and
read by OpenCascade's STEP reader in a child process with a time limit (a hang or a crash in the reader never takes
the service down). A STEP file is data: nothing in it is ever executed. The folder is removed after each file.
Units: the STEP file's own length unit is converted by OpenCascade to mm (mm, mm2, mm3).

Run (inside the image):  python service.py --host 0.0.0.0 --port 8000
Measure one file by hand: python service.py --measure part.step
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


def measure(path):
    """The geometry of every solid in the STEP file (mm units). Runs in the child process."""
    import cadquery as cq

    shape = cq.importers.importStep(path)
    solids = [solid for obj in shape.vals() for solid in (obj.Solids() if hasattr(obj, "Solids") else [])]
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
            "solids": len(solids), "warnings": warnings}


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


class Handler(BaseHTTPRequestHandler):
    server_version = "mi-cad/1"

    def _send(self, status, data):
        body = json.dumps(data).encode("utf-8")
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
        if self.path.rstrip("/") != "/geometry":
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
            status, reply = measure_in_child(path)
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
    args = parser.parse_args()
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
