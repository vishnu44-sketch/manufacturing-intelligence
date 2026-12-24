"""22-Dec: the Cost Estimator's 3D design view (cost_mesh.py, /api/cost/mesh, cad/service.py POST /mesh).

- the reader's mesh is checked (numbers, indices in range, the caps) before the page gets it;
- a stored part: through the reader (kept), else - reader down / older - the model kept with the catalog's own STEP
  file (cost_kept.py), else "unavailable" with the reason; never a 500;
- an upload: sent again to the reader; a bad file is a 400, the reader down is a 503 with the reason unless the file is
  a catalog part's own;
- the kept results belong to the files in portal/cost_samples: closed models of the stored size and volume;
- cad/service.py: the pure helpers (packing, the fine-to-coarse pick under the caps) and the /mesh route on a local test
  server - CadQuery itself is never called (it is not installed on the laptop).
The STEP reader is always a fake here (never the real mi-cad). Run with:
  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_mesh.py -q -p no:cacheprovider
"""
import datetime
import importlib.util
import json
import re
import threading
from collections import Counter
from pathlib import Path

import httpx
import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from portal import cost, cost_demo, cost_drawing, cost_kept, cost_mesh
from portal.models import CadPart, CostRoute

D = datetime.date
STEP_TEXT = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
CATALOG = Path(cost_kept.RESULTS).parent
CUBE = {"vertices": [0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 5.5561],
        "indices": [0, 1, 2, 0, 2, 3], "faces": {"total": 6, "planar": 6, "cylindrical": 0, "other": 0}}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """A test data folder, the STEP reader down and no network, no kept models."""
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})

    def no_network(*args, **kwargs):
        raise httpx.ConnectError("no mi-cad in tests")
    monkeypatch.setattr(cost.httpx, "get", no_network)
    monkeypatch.setattr(cost.httpx, "post", no_network)
    cost_mesh.clear_cache()
    yield
    cost_mesh.clear_cache()


@pytest.fixture
def parts(db):
    route = CostRoute.objects.create(name="Shaft route", part_family="Shaft", source="test")
    return {
        "RM0002": CadPart.objects.create(product_code="RM0002", description="Shaft FC200 type 2", drawing_no="SIM-RM0002",
                                         revision="A", material_grade="FC200", route=route, length_mm=250, width_mm=30,
                                         height_mm=30),
        "OTHER": CadPart.objects.create(product_code="FG01484", description="Pump shaft", drawing_no="DRG-1484",
                                        revision="B", material_grade="EN8", length_mm=250, width_mm=30, height_mm=30),
    }


def signed_in(client, user):
    client.force_login(user)
    return client


def reader_up(monkeypatch, post):
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(cost.httpx, "post", post)


# ---------- the reader's mesh is checked ----------

def test_a_good_mesh_is_kept_rounded_with_its_box():
    mesh = cost_mesh.clean_mesh(CUBE)
    assert mesh["triangles"] == 2 and mesh["indices"] == CUBE["indices"]
    assert mesh["vertices"][-1] == 5.56
    assert mesh["bbox"] == {"min": [0.0, 0.0, 0.0], "max": [10.0, 10.0, 5.56], "size": [10.0, 10.0, 5.56]}
    assert cost_mesh.clean_faces(CUBE["faces"]) == CUBE["faces"]


@pytest.mark.parametrize("bad", [
    None, "mesh", {}, {"vertices": [0, 0], "indices": [0, 0, 0]},
    {**CUBE, "indices": [0, 1, 9]},                       # an index past the last vertex
    {**CUBE, "indices": [0, 1]},                          # not whole triangles
    {**CUBE, "vertices": [0, 0, "x"] + CUBE["vertices"][3:]},
    {**CUBE, "vertices": [0, 0, float("nan")] + CUBE["vertices"][3:]},
    {**CUBE, "vertices": [True, 0, 0] + CUBE["vertices"][3:]},
    {**CUBE, "indices": [0, 1, 2.5]},
])
def test_a_bad_mesh_is_never_shown(bad):
    assert cost_mesh.clean_mesh(bad) is None


def test_a_mesh_over_the_caps_is_never_shown(monkeypatch):
    monkeypatch.setattr(cost_mesh, "MAX_TRIANGLES", 1)
    assert cost_mesh.clean_mesh(CUBE) is None
    monkeypatch.setattr(cost_mesh, "MAX_TRIANGLES", 10)
    monkeypatch.setattr(cost_mesh, "MAX_VERTICES", 3)
    assert cost_mesh.clean_mesh(CUBE) is None


@pytest.mark.parametrize("bad", [None, [], {"total": 1}, {"total": -1, "planar": 0, "cylindrical": 0, "other": 0},
                                 {"total": "6", "planar": 6, "cylindrical": 0, "other": 0}])
def test_bad_face_counts_are_left_out(bad):
    assert cost_mesh.clean_faces(bad) is None


def test_a_full_size_mesh_stays_under_2_mb():
    # the worst case the caps allow: every vertex a big number with decimals, every index a big one
    n = cost_mesh.MAX_VERTICES
    vertices = [-1234.56 - (i % 1000) / 100 for i in range(n * 3)]
    indices = [(n - 1 - i) % n for i in range(cost_mesh.MAX_TRIANGLES * 3)]
    found = cost_mesh.reply(cost_mesh.clean_mesh({"vertices": vertices, "indices": indices}), None, "step")
    assert len(json.dumps(found)) < 2_000_000


# ---------- the results kept with the catalog's STEP files ----------

def _edges(mesh):
    """How often each edge between two positions is used (a closed solid: every edge twice)."""
    v = mesh["vertices"]
    at = [tuple(v[i:i + 3]) for i in range(0, len(v), 3)]
    seen = Counter()
    idx = mesh["indices"]
    for t in range(0, len(idx), 3):
        a, b, c = (at[i] for i in idx[t:t + 3])
        for p, q in ((a, b), (b, c), (c, a)):
            seen[tuple(sorted((p, q)))] += 1
    return seen


def _volume(mesh):
    """The volume a closed mesh encloses (positive when every triangle faces outwards)."""
    v, idx, total = mesh["vertices"], mesh["indices"], 0.0
    for t in range(0, len(idx), 3):
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (v[3 * i:3 * i + 3] for i in idx[t:t + 3])
        total += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
    return total / 6


@pytest.mark.parametrize("record", cost_demo.part_records(), ids=lambda r: r["product_code"])
def test_every_catalog_file_has_its_kept_result_with_a_closed_model_of_the_stored_size(record):
    file = (CATALOG / cost_demo.step_file_name(record["product_code"])).read_bytes()
    kept = cost_kept.of_file(file)
    assert kept is cost_kept.results()[record["product_code"]]
    assert cost_kept.of_file(file.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")) is kept     # git's line ends
    for key, value in kept["geometry"].items():             # the file measures what the record says
        assert value == pytest.approx(record[key], rel=2e-6), key
    mesh = cost_mesh.clean_mesh(kept["mesh"])
    assert sorted(mesh["bbox"]["size"], reverse=True) == pytest.approx(
        sorted((record[k] for k in ("length_mm", "width_mm", "height_mm")), reverse=True), rel=0.01)
    assert _volume(mesh) == pytest.approx(record["volume_mm3"], rel=0.01)
    assert set(_edges(mesh).values()) <= {2}, "the model has a gap or an overlap"
    assert cost_mesh.clean_faces(kept["faces"])
    assert [v["key"] for v in cost_drawing.clean_views(kept["views"])] == ["front", "top", "side", "iso"]


# ---------- a stored part: GET /api/cost/mesh?part_id= ----------

def catalog_file(part):
    name = f"{part.product_code}_revA.step"
    part.step_file.save(name, ContentFile((CATALOG / name).read_bytes()), save=True)


def test_reader_down_shows_the_model_kept_with_the_catalog_file(client, user, parts):
    catalog_file(parts["RM0002"])
    body = signed_in(client, user).get(reverse("api_cost_mesh"), {"part_id": parts["RM0002"].pk}).json()
    assert body["status"] == "ok" and body["from"] == "step" and body["reason"] == ""
    assert body["mesh"]["triangles"] == len(cost_kept.results()["RM0002"]["mesh"]["indices"]) // 3


def test_reader_down_and_any_other_file_is_unavailable_with_the_reason(client, user, parts):
    part = parts["OTHER"]
    body = signed_in(client, user).get(reverse("api_cost_mesh"), {"part_id": part.pk}).json()
    assert body == {"status": "unavailable", "from": None, "reason": cost_mesh.NO_STEP, "mesh": None, "faces": None}
    for other in parts.values():        # also a catalog item whose stored file is not the catalog's
        other.step_file.save("other.step", ContentFile(STEP_TEXT), save=True)
        body = client.get(reverse("api_cost_mesh"), {"part_id": other.pk}).json()
        assert body["status"] == "unavailable" and body["reason"] == cost_mesh.READER_DOWN


def test_a_stored_step_file_is_built_by_the_reader_and_kept(client, user, parts, monkeypatch):
    part = parts["OTHER"]
    part.step_file.save("FG01484.step", ContentFile(STEP_TEXT), save=True)
    sent = []

    def fake_post(url, content, timeout, headers):
        sent.append(url)
        assert content == STEP_TEXT and headers["X-File-Name"].endswith(".step")
        return httpx.Response(200, json=CUBE)
    reader_up(monkeypatch, fake_post)
    signed_in(client, user)
    for _ in range(2):
        body = client.get(reverse("api_cost_mesh"), {"part_id": part.pk}).json()
        assert body["status"] == "ok" and body["from"] == "step" and body["mesh"]["triangles"] == 2
        assert body["faces"]["planar"] == 6
    assert len(sent) == 1 and sent[0].endswith("/mesh")


def test_an_older_reader_without_mesh_falls_back_or_says_so(client, user, parts, monkeypatch):
    reader_up(monkeypatch, lambda *a, **k: httpx.Response(404, json={"detail": "Not found."}))
    catalog_file(parts["RM0002"])
    parts["OTHER"].step_file.save("FG01484.step", ContentFile(STEP_TEXT), save=True)
    signed_in(client, user)
    body = client.get(reverse("api_cost_mesh"), {"part_id": parts["RM0002"].pk}).json()
    assert body["status"] == "ok" and body["from"] == "step"
    body = client.get(reverse("api_cost_mesh"), {"part_id": parts["OTHER"].pk}).json()
    assert body["status"] == "unavailable" and body["reason"] == cost_mesh.OLD_READER


def test_a_reader_error_or_a_broken_mesh_is_never_a_500(client, user, parts, monkeypatch):
    part = parts["OTHER"]
    part.step_file.save("FG01484.step", ContentFile(STEP_TEXT), save=True)
    signed_in(client, user)
    for answer, reason in ((httpx.Response(400, json={"detail": "The part is too detailed to show as a 3D model."}),
                            "The part is too detailed to show as a 3D model."),
                           (httpx.Response(200, json={"vertices": [1, 2], "indices": []}), cost_mesh.NOT_BUILT),
                           (httpx.Response(200, content=b"not json"), cost_mesh.NOT_BUILT),
                           (httpx.Response(500, content=b"oops"), cost_mesh.READER_DOWN)):
        cost_mesh.clear_cache()
        reader_up(monkeypatch, lambda *a, _r=answer, **k: _r)
        response = client.get(reverse("api_cost_mesh"), {"part_id": part.pk})
        assert response.status_code == 200
        assert response.json()["status"] == "unavailable" and response.json()["reason"] == reason


@pytest.mark.parametrize("value, status", [("abc", 400), ("", 400), ("99999", 404)])
def test_a_bad_part_id_is_a_json_error(client, user, parts, value, status):
    response = signed_in(client, user).get(reverse("api_cost_mesh"), {"part_id": value})
    assert response.status_code == status and "detail" in response.json()


def test_the_mesh_needs_a_sign_in(client, parts):
    assert client.get(reverse("api_cost_mesh"), {"part_id": parts["RM0002"].pk}).status_code == 401


# ---------- an upload: POST /api/cost/mesh ----------

def upload(client, name="part.step", content=STEP_TEXT, **extra):
    return client.post(reverse("api_cost_mesh"), {"file": SimpleUploadedFile(name, content), **extra})


def test_an_upload_is_built_by_the_reader(client, user, db, monkeypatch):
    reader_up(monkeypatch, lambda url, content, timeout, headers: httpx.Response(200, json=CUBE))
    response = upload(signed_in(client, user), "new_bracket.step")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["from"] == "step" and body["mesh"]["indices"] == CUBE["indices"]


def test_a_bad_upload_is_a_400(client, user, db, monkeypatch):
    signed_in(client, user)
    assert client.post(reverse("api_cost_mesh"), {}).status_code == 400
    assert upload(client, "drawing.pdf").status_code == 400
    assert upload(client, "part.step", b"not a step file").status_code == 400
    reader_up(monkeypatch, lambda *a, **k: httpx.Response(400, json={"detail": "no solid"}))
    response = upload(client)
    assert response.status_code == 400 and response.json()["detail"] == "no solid"


def test_reader_down_an_upload_is_a_503_with_the_reason(client, user, parts):
    response = upload(signed_in(client, user), "new_bracket.step")
    assert response.status_code == 503
    body = response.json()
    assert body["detail"] == cost_mesh.READER_DOWN and body["status"] == "unavailable" and body["mesh"] is None


def test_reader_down_a_catalog_parts_own_file_shows_its_model(client, user, db):
    body = upload(signed_in(client, user), "any name.step", (CATALOG / "RM0002_revA.step").read_bytes()).json()
    assert body["status"] == "ok" and body["from"] == "step"
    assert upload(client, "RM0002_revA.step").status_code == 503       # the name alone proves nothing


def test_no_shown_text_says_where_the_data_comes_from():
    for text in (cost_mesh.OLD_READER, cost_mesh.NOT_BUILT, cost_mesh.READER_DOWN,
                 cost_mesh.NO_STEP):
        assert not any(w in text.lower() for w in ("demo", "simulat", "synthetic", "sample", "generated"))


# ---------- cad/service.py: POST /mesh and its pure helpers ----------

def _cad_service():
    path = Path(__file__).resolve().parents[2] / "cad" / "service.py"
    spec = importlib.util.spec_from_file_location("mi_cad_service_mesh_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_service_packs_a_mesh_rounded_without_broken_triangles():
    service = _cad_service()
    packed = service.pack_mesh([(0, 0, 0), (1.23456, 0, 0), (0, 2, -0.004)], [(0, 1, 2), (0, 0, 1), (0, 1, 7)])
    assert packed["vertices"] == [0.0, 0.0, 0.0, 1.23, 0.0, 0.0, 0.0, 2.0, -0.0]
    assert packed["indices"] == [0, 1, 2] and packed["triangles"] == 1
    assert packed["bbox"] == {"min": [0.0, 0.0, -0.0], "max": [1.23, 2.0, 0.0], "size": [1.23, 2.0, 0.0]}
    assert cost_mesh.clean_mesh(packed) is not None       # what the service sends, the website takes


def test_the_service_picks_the_finest_step_under_the_caps(monkeypatch):
    service = _cad_service()
    monkeypatch.setattr(service, "MAX_TRIANGLES", 100)
    asked = []

    def tessellate(tolerance, angular):
        asked.append(tolerance)
        n = int(200 / tolerance)               # finer tolerance -> more triangles
        return [(i, 0, i % 2) for i in range(n + 2)], [(i, i + 1, i + 2) for i in range(n)]
    found = service.pick_mesh(tessellate, 1000)
    assert found["triangles"] <= 100 and found["tolerance"] == asked[-1]
    assert asked == sorted(asked) and len(asked) > 1             # fine first, then coarser
    assert service.pick_mesh(lambda t, a: ([(0, 0, 0)] * 5, [(0, 1, 2)] * 500), 10) is None   # never fits


@pytest.fixture
def cad_server(monkeypatch):
    service = _cad_service()
    built = []

    def mesh_in_child(path):
        built.append(path)
        return 200, {**service.pack_mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)]), "faces": CUBE["faces"]}
    monkeypatch.setattr(service, "mesh_in_child", mesh_in_child)
    monkeypatch.setattr(service, "measure_in_child", lambda path: (200, {"volume_mm3": 1.0, "features": None}))
    monkeypatch.setattr(service.Handler, "log_message", lambda *a: None)
    server = service.ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", built
    server.shutdown()
    server.server_close()


def test_the_cad_service_builds_a_mesh_and_keeps_geometry_as_before(cad_server):
    url, built = cad_server
    web = httpx.Client(timeout=10)      # a client of its own: the module's httpx.post is the no-network fake here
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": "part.step"}
    reply = web.post(f"{url}/mesh", content=STEP_TEXT, headers=headers)
    assert reply.status_code == 200 and reply.json()["triangles"] == 1 and len(built) == 1
    assert cost_mesh.clean_mesh(reply.json()) is not None
    plain = web.post(f"{url}/geometry", content=STEP_TEXT, headers=headers)
    assert plain.status_code == 200 and plain.json() == {"volume_mm3": 1.0, "features": None} and len(built) == 1
    bad = web.post(f"{url}/mesh", content=b"not a step", headers=headers)
    assert bad.status_code == 400 and len(built) == 1
    assert web.post(f"{url}/other", content=STEP_TEXT, headers=headers).status_code == 404


# ---------- 24-Dec: the sizes on the 2D drawings (frontend/src/components/costDims.ts reads them from the SVG) ----------

@pytest.mark.parametrize("record", cost_demo.part_records(), ids=lambda r: r["product_code"])
def test_a_kept_drawing_holds_the_parts_own_size_on_the_right_axis_of_each_view(record):
    """The page needs no new read for its sizes: each view is drawn in mm under one scale / translate, its box is the
    part's L, W or H, and the picture's own margins lie outside that box."""
    size = [record[key] for key in ("length_mm", "width_mm", "height_mm")]
    kept = cost_kept.results()[record["product_code"]]
    views = {view["key"]: view["svg"] for view in cost_drawing.clean_views(kept["views"])}
    for key, (right, up) in {"front": (0, 2), "top": (0, 1), "side": (1, 2)}.items():
        svg = views[key]
        paths = re.findall(r'<path d="([^"]*)"', svg)
        assert paths and not re.search(r"[^\d\s.,eE+\-ML]", "".join(paths)), "only straight strokes"
        points = [tuple(map(float, point.split(","))) for path in paths for point in re.findall(r"[ML](\S+)", path)]
        xs, ys = zip(*points)
        assert (max(xs) - min(xs), max(ys) - min(ys)) == pytest.approx((size[right], size[up]), abs=0.05), key
        width, height = map(float, re.search(r'<svg[^>]*?\swidth="([\d.]+)"\s+height="([\d.]+)"', svg).groups())
        scale, flipped, x, y = map(float, re.search(
            r'<g transform="scale\(([^,\s]+),\s*-([^)\s]+)\)\s*translate\(([^,\s]+),\s*([^)\s]+)\)"', svg).groups())
        assert scale == flipped
        assert ((min(xs) + x) * scale, -(max(ys) + y) * scale) == pytest.approx((30, 30), abs=0.1)
        assert ((max(xs) + x) * scale, -(min(ys) + y) * scale) == pytest.approx((width - 30, height - 30), abs=0.1)
