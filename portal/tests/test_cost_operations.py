"""22-Dec: the Cost Estimator's raw material names, the 2D drawing of a part and the operations each part needs.

- cost_operations.py: operation names -> shop operations, the machined components' routings (one fixed read for all
  parts, kept; a failure keeps the cost route and shape operations), the shape rules (STEP face counts / the size),
  the merge order (routing, then cost route, then shape) and the summary; /api/cost/operations.
- cost_drawing.py: the reader's SVG views are checked (unsafe ones dropped), a stored part is drawn through the reader
  or - reader down - shown as kept with the catalog's own STEP file (cost_kept.py), else "unavailable" with the reason;
  /api/cost/drawing and the "drawing" of /api/cost/step.
- /api/cost/parts: each part's raw material name and whether it is used to make our parts.
- cad/service.py: the X-Views header adds the views, without it the reply is as before (a local test server, the
  CAD work itself faked - no CadQuery in the tests).
The warehouse and the STEP reader are always fakes here (never the real ss_gold or mi-cad).
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_cost_operations.py -q -p no:cacheprovider
"""
import datetime
import importlib.util
import json
import threading
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from portal import cost, cost_drawing, cost_kept, cost_links, cost_operations, materials
from portal.models import CadPart, CostOperation, CostRoute, MaterialRate
from portal.rag import warehouse

D = datetime.date
STEP_TEXT = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
GEOMETRY = {"volume_mm3": 150000.0, "surface_area_mm2": 20000.0, "length_mm": 250.0, "width_mm": 30.0,
            "height_mm": 30.0, "solids": 1, "warnings": []}
SVG = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="320" '
       'height="320"><g stroke="rgb(34,34,34)"><path d="M0,0 L10,10"/></g></svg>')
ROUTING_COLUMNS = ["raw_code", "item_code", "description", "routing_id", "effective_from", "op_no", "operation",
                   "work_centre_code", "kind", "setup_min", "run_min_per_unit"]
# RM0002 makes two machined shafts (two routings each the same four steps, on two lathes); an older routing of
# MC-A-RM0002 is not used; RM0001 has no machined component (only its cost route and shape)
ROUTING_ROWS = [
    ("RM0002", "MC-A-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-OLD", D(2023, 1, 1),
     20, "CNC turning", "CNC-X9", "cnc", Decimal("99"), Decimal("99")),
    ("RM0002", "MC-A-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-A", D(2024, 4, 1),
     10, "Saw / cut blank", "SAW-01", "manual", Decimal("15"), Decimal("2")),
    ("RM0002", "MC-A-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-A", D(2024, 4, 1),
     20, "CNC turning", "CNC-CP01", "cnc", Decimal("45"), Decimal("5")),
    ("RM0002", "MC-A-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-A", D(2024, 4, 1),
     30, "Deburr and wash", "DEBURR-01", "manual", Decimal("5"), Decimal("1")),
    ("RM0002", "MC-B-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-B", D(2024, 4, 1),
     20, "CNC turning", "CNC-GC01", "cnc", Decimal("45"), Decimal("7")),
    ("RM0002", "MC-B-RM0002", "Ground pump shaft from Shaft FC200 type 2 (synthetic item)", "R-B", D(2024, 4, 1),
     40, "Dimensional inspection", "INSP-DIM", "inspection", Decimal("5"), Decimal("1.5")),
]
FAKE_MASTER = [("RM0001", "Rotor FC200 type 1", "Raw material", None, "84139190"),
               ("RM0002", "Shaft FC200 type 2", "Raw material", None, "84139190"),
               ("RM0003", "Casing FC200 type 3", "Raw material", None, "84139190")]
FAKE_BOM = [("FG00001", "A", D(2024, 4, 1), None, "MC-A-RM0002", 1, 0, "EA"),
            ("MC-A-RM0002", "A", D(2024, 4, 1), None, "RM0002", 1, 2, "EA")]
FAKE_PRODUCTS = [("FG00001", "Coolant pump CP-1 0.4kW", "Coolant pump", "Coolant pumps")]


class FakeWarehouse:
    """run_select_params for the routings read and cost_links' three reads. .fail: 'all' = MySQL down,
    'routing' = only the routing tables can't be read."""

    def __init__(self):
        self.calls, self.fail = [], None

    def __call__(self, sql, params=(), max_rows=500):
        self.calls.append(sql)
        if self.fail == "all":
            raise warehouse.WarehouseUnavailable("Cannot connect to MySQL")
        if sql.startswith(cost_operations.ROUTING_SQL.split("{marks}")[0]):
            if self.fail == "routing":
                raise warehouse.QueryError("(1146) Table 'ss_gold.sim_routings' doesn't exist")
            return {"columns": ROUTING_COLUMNS, "rows": [list(r) for r in ROUTING_ROWS if r[0] in params],
                    "truncated": False}
        if sql.startswith("SELECT product_code, product_description, item_group"):
            return {"columns": ["product_code", "product_description", "item_group", "product_category", "hsn_code"],
                    "rows": [list(r) for r in FAKE_MASTER if r[0] in params], "truncated": False}
        if sql == cost_links.BOM_SQL:
            return {"columns": ["parent_item_code", "revision", "effective_from", "effective_to", "component_item_code",
                                "qty_per", "scrap_pct", "uom"], "rows": [list(r) for r in FAKE_BOM], "truncated": False}
        if sql == cost_links.PRODUCTS_SQL:
            return {"columns": ["product_code", "product_description", "family_name", "category"],
                    "rows": [list(r) for r in FAKE_PRODUCTS], "truncated": False}
        raise AssertionError(f"unexpected SQL: {sql}")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """A test data folder, the STEP reader down and no network, a fake ss_gold, no kept reads."""
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cost, "_health", {"at": 0.0, "up": False})

    def no_network(*args, **kwargs):
        raise httpx.ConnectError("no mi-cad in tests")
    monkeypatch.setattr(cost.httpx, "get", no_network)
    monkeypatch.setattr(cost.httpx, "post", no_network)
    fake = FakeWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    monkeypatch.setattr(materials, "today", lambda: D(2026, 12, 10))
    for module in (cost_operations, cost_drawing, cost_links):
        module.clear_cache()
    yield fake
    for module in (cost_operations, cost_drawing, cost_links):
        module.clear_cache()


@pytest.fixture
def parts(db):
    MaterialRate.objects.create(grade="FC200", description="Grey cast iron", density_g_cm3=7.2, inr_per_kg=95,
                                rate_date=D(2026, 12, 1), source="test")
    shaft = CostRoute.objects.create(name="Shaft route", part_family="Shaft", source="test")
    for seq, name, setup, run in ((10, "Bar sawing", 15, 3), (20, "CNC turning", 45, 8), (30, "Cylindrical grinding", 30, 6)):
        CostOperation.objects.create(route=shaft, seq=seq, operation=name, work_centre="WC", setup_min_per_batch=setup,
                                     run_min_per_part=run, hourly_rate_inr=700)
    rotor = CostRoute.objects.create(name="Rotor route", part_family="Rotor", source="test")
    for seq, name in ((10, "CNC turning"), (20, "Milling"), (30, "Drilling and tapping")):
        CostOperation.objects.create(route=rotor, seq=seq, operation=name, work_centre="WC", setup_min_per_batch=20,
                                     run_min_per_part=4, hourly_rate_inr=700)
    made = {
        "RM0001": CadPart.objects.create(product_code="RM0001", description="Rotor FC200 type 1", drawing_no="SIM-RM0001",
                                         revision="A", material_grade="FC200", route=rotor, length_mm=160, width_mm=160,
                                         height_mm=30, stock_form="Casting"),
        "RM0002": CadPart.objects.create(product_code="RM0002", description="Shaft FC200 type 2", drawing_no="SIM-RM0002",
                                         revision="A", material_grade="FC200", route=shaft, length_mm=250, width_mm=30,
                                         height_mm=30, stock_form="Round bar 35 mm x 256 mm"),
        "RM0003": CadPart.objects.create(product_code="RM0003", description="Casing FC200 type 3", drawing_no="DRG-77",
                                         revision="A", material_grade="FC200", length_mm=220, width_mm=180,
                                         height_mm=150),
    }
    return made


def signed_in(client, user):
    client.force_login(user)
    return client


# ---------- the shop operations ----------

@pytest.mark.parametrize("text, keys", [
    ("Saw / cut blank", ["sawing"]), ("Bar sawing", ["sawing"]), ("CNC turning", ["turning"]),
    ("Face milling", ["milling"]), ("Boring", ["boring"]), ("Drilling and tapping", ["drilling", "threading"]),
    ("Cylindrical grinding", ["grinding"]), ("Deburr and wash", ["deburring"]),
    ("Dimensional inspection", ["inspection"]), ("Kit the parts", []), ("Pack", []),
])
def test_operation_texts_become_shop_operations(text, keys):
    assert cost_operations.operation_keys(text) == keys


def test_a_machined_components_name_has_no_tag_and_no_raw_stock():
    assert cost_operations.component_name("Ground pump shaft from Shaft FC200 type 2 (synthetic item)") == "Ground pump shaft"
    assert cost_operations.component_name("Machined pump body") == "Machined pump body"


@pytest.mark.parametrize("sides, keys", [
    ((250, 30, 30), ["turning", "facing", "grinding", "deburring", "inspection"]),      # a long shaft
    ((160, 160, 30), ["turning", "facing", "deburring", "inspection"]),                 # a disc / rotor
    ((200, 150, 12), ["milling", "drilling", "deburring", "inspection"]),               # a plate
    ((None, 30, 30), []),                                                                # no size: nothing guessed
])
def test_the_size_alone_says_turned_or_milled(sides, keys):
    geometry = dict(zip(("length_mm", "width_mm", "height_mm"), sides))
    assert cost_operations.shape_keys(geometry) == keys


def test_the_step_face_counts_say_what_is_machined():
    turned = {"planar_faces": 3, "outer_cylinders": 2, "holes": 4, "bores": 0, "max_outer_diameter_mm": 30.0}
    assert cost_operations.shape_keys({"length_mm": 250, "width_mm": 30, "height_mm": 30}, turned) == \
        ["turning", "facing", "drilling", "grinding", "deburring", "inspection"]
    box = {"planar_faces": 11, "outer_cylinders": 0, "holes": 0, "bores": 1, "max_outer_diameter_mm": None}
    assert cost_operations.shape_keys({"length_mm": 220, "width_mm": 180, "height_mm": 150}, box) == \
        ["milling", "boring", "deburring", "inspection"]


def test_the_readers_face_counts_are_cleaned():
    assert cost_operations.clean_features(None) is None
    assert cost_operations.clean_features({"holes": 3, "bores": -1, "planar_faces": True, "max_outer_diameter_mm": 0}) == {
        "planar_faces": 0, "cylinders": 0, "outer_cylinders": 0, "holes": 3, "bores": 0, "other_faces": 0,
        "max_outer_diameter_mm": None}


# ---------- the routings and /api/cost/operations ----------

def test_routing_minutes_are_averaged_over_the_newest_routings(isolated):
    ok, found = cost_operations.routings(["RM0002"])
    assert ok
    rm2 = found["RM0002"]
    assert rm2["makes"] == ["Ground pump shaft"] and rm2["items"] == 2
    turning = rm2["ops"]["turning"]
    # R-A 45 / 5 and R-B 45 / 7 (the older R-OLD 99 / 99 is not used), on two lathes
    assert (turning["setup_min"], turning["run_min"], turning["work_centres"]) == (45.0, 6.0, 2)
    assert turning["machine"] == "Turning centre" and turning["source"] == "routing"
    assert set(rm2["ops"]) == {"sawing", "turning", "deburring", "inspection"}


def test_the_routings_are_read_once_and_kept(isolated):
    cost_operations.routings(["RM0002", "RM0001"])
    cost_operations.routings(["rm0001", "RM0002"])
    assert len([sql for sql in isolated.calls if "sim_routings" in sql]) == 1


def test_operations_of_every_part_merge_routing_cost_route_and_shape(client, user, parts):
    body = signed_in(client, user).get(reverse("api_cost_operations")).json()
    assert body["status"] == "ok"
    rows = {row["product_code"]: row for row in body["parts"]}
    shaft = rows["RM0002"]
    assert [op["name"] for op in shaft["operations"]] == \
        ["Sawing", "Turning", "Facing", "Grinding", "Deburring", "Inspection"]
    by_key = {op["key"]: op for op in shaft["operations"]}
    assert by_key["turning"]["source"] == "routing" and by_key["turning"]["run_min"] == 6.0   # the routing wins
    assert by_key["grinding"]["source"] == "cost_route" and by_key["grinding"]["run_min"] == 6.0
    assert by_key["facing"]["source"] == "shape" and by_key["facing"]["run_min"] is None
    assert shaft["makes"] == ["Ground pump shaft"] and shaft["sources"] == ["routing", "cost_route", "shape"]
    rotor = rows["RM0001"]                      # no machined component: its cost route and its shape
    assert [op["key"] for op in rotor["operations"]] == \
        ["turning", "facing", "milling", "drilling", "threading", "deburring", "inspection"]
    casing = rows["RM0003"]                     # no route, no routing: the shape still gives its operations
    assert [op["key"] for op in casing["operations"]] == ["milling", "drilling", "deburring", "inspection"]
    summary = body["summary"]
    assert summary["parts"] == 3 and summary["with_operations"] == 3 and summary["from_routing"] == 1
    assert summary["turning_centre_parts"] == 2
    turning = next(x for x in summary["by_operation"] if x["key"] == "turning")
    assert turning["parts"] == 2 and turning["run_min_avg"] == 5.0          # (6 routing + 4 cost route) / 2
    assert [x["key"] for x in summary["by_operation"]][0] == "sawing"


def test_routings_that_cant_be_read_keep_the_other_operations(client, user, parts, isolated):
    isolated.fail = "routing"
    response = signed_in(client, user).get(reverse("api_cost_operations"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    shaft = next(row for row in body["parts"] if row["product_code"] == "RM0002")
    assert [op["source"] for op in shaft["operations"]] == ["cost_route", "cost_route", "shape", "cost_route",
                                                            "shape", "shape"]


def test_the_new_endpoints_need_a_sign_in_and_a_get(client, db):
    for name in ("api_cost_operations", "api_cost_drawing"):
        assert client.get(reverse(name)).status_code == 401
        assert client.post(reverse(name)).status_code in (401, 405)


# ---------- the raw material names (/api/cost/parts) ----------

def test_each_part_names_its_raw_material_and_says_if_it_makes_our_parts(client, user, parts, isolated):
    found = {p["product_code"]: p for p in signed_in(client, user).get(reverse("api_cost_parts")).json()["parts"]}
    assert found["RM0002"]["raw_material"] == {"grade": "FC200", "grade_name": "Grey cast iron",
                                               "stock_form": "Round bar 35 mm x 256 mm",
                                               "form": "bar",
                                                   "name": "Grey cast iron · Round bar 35 mm x 256 mm", "usable": True}
    assert found["RM0001"]["raw_material"]["usable"] is False          # in no product's BOM
    assert found["RM0003"]["raw_material"]["name"] == "Grey cast iron"
    isolated.fail = "all"
    cost_links.clear_cache()
    found = {p["product_code"]: p for p in client.get(reverse("api_cost_parts")).json()["parts"]}
    assert found["RM0001"]["raw_material"]["usable"] is True           # BOM unreadable: a part with a grade is kept


# ---------- the drawing ----------

@pytest.mark.parametrize("code", ["RM0001", "RM0002", "RM0003", "RM0006"])
def test_the_kept_catalog_drawings_are_well_formed_safe_svg(code):
    views = cost_drawing.clean_views(cost_kept.results()[code]["views"])
    assert [v["key"] for v in views] == ["front", "top", "side", "iso"]
    for view in views:
        root = ET.fromstring(view["svg"])
        assert root.tag.endswith("svg") and len(list(root.iter())) > 2


def test_unsafe_or_unknown_views_are_dropped():
    views = cost_drawing.clean_views([
        {"key": "front", "label": "x", "svg": SVG},
        {"key": "top", "svg": '<svg onload="alert(1)"></svg>'},
        {"key": "side", "svg": "<svg><script>alert(1)</script></svg>"},
        {"key": "back", "svg": SVG},
        {"key": "iso", "svg": "<svg>" + "x" * cost_drawing.MAX_SVG_CHARS + "</svg>"},
        "not a view",
    ])
    assert [v["key"] for v in views] == ["front"]
    assert views[0]["label"] == "Front" and views[0]["svg"].startswith("<svg")     # the XML line is dropped


def test_reader_down_draws_a_catalog_part_as_kept_with_its_file(client, user, parts):
    sample = Path(cost_kept.RESULTS).parent / "RM0002_revA.step"
    parts["RM0002"].step_file.save(sample.name, ContentFile(sample.read_bytes()), save=True)
    body = signed_in(client, user).get(reverse("api_cost_drawing"), {"part_id": parts["RM0002"].pk}).json()
    assert body["status"] == "ok" and body["from"] == "step"
    assert [v["label"] for v in body["views"]] == ["Front", "Top", "Side", "3D"]


def test_reader_down_and_not_a_catalog_part_is_unavailable_with_the_reason(client, user, parts):
    body = signed_in(client, user).get(reverse("api_cost_drawing"), {"part_id": parts["RM0003"].pk}).json()
    assert body == {"status": "unavailable", "from": None, "reason": cost_drawing.NO_STEP, "views": []}
    part = parts["RM0003"]
    part.step_file.save("RM0003.step", ContentFile(STEP_TEXT), save=True)
    cost_drawing.clear_cache()
    body = client.get(reverse("api_cost_drawing"), {"part_id": part.pk}).json()
    assert body["status"] == "unavailable" and body["reason"] == cost_drawing.READER_DOWN


def test_a_stored_step_file_is_drawn_by_the_reader_and_kept(client, user, parts, monkeypatch):
    part = parts["RM0003"]
    part.step_file.save("RM0003.step", ContentFile(STEP_TEXT), save=True)
    sent = []

    def fake_post(url, content, timeout, headers):
        sent.append(headers)
        assert content == STEP_TEXT
        return httpx.Response(200, json={**GEOMETRY, "views": [{"key": "front", "svg": SVG}, {"key": "top", "svg": SVG}]})
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(cost.httpx, "post", fake_post)
    signed_in(client, user)
    for _ in range(2):
        body = client.get(reverse("api_cost_drawing"), {"part_id": part.pk}).json()
        assert body["status"] == "ok" and body["from"] == "step" and [v["key"] for v in body["views"]] == ["front", "top"]
    assert len(sent) == 1 and sent[0]["X-Views"] == "1"


def test_an_older_reader_without_views_says_so(client, user, parts, monkeypatch):
    part = parts["RM0003"]
    part.step_file.save("RM0003.step", ContentFile(STEP_TEXT), save=True)
    monkeypatch.setattr(cost.httpx, "get", lambda *a, **k: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(cost.httpx, "post", lambda *a, **k: httpx.Response(200, json=GEOMETRY))
    body = signed_in(client, user).get(reverse("api_cost_drawing"), {"part_id": part.pk}).json()
    assert body["status"] == "unavailable" and body["reason"] == cost_drawing.OLD_READER


@pytest.mark.parametrize("value, status", [("abc", 400), ("", 400), ("99999", 404)])
def test_a_bad_part_id_is_a_json_error(client, user, parts, value, status):
    response = signed_in(client, user).get(reverse("api_cost_drawing"), {"part_id": value})
    assert response.status_code == status and "detail" in response.json()


# ---------- an uploaded STEP file ----------

def upload(client, name="part.step", **extra):
    return client.post(reverse("api_cost_step"), {"file": SimpleUploadedFile(name, STEP_TEXT), **extra})


def test_an_upload_gets_its_drawing_face_counts_and_operations(client, user, parts, monkeypatch):
    sent = {}
    features = {"planar_faces": 3, "cylinders": 2, "outer_cylinders": 2, "holes": 2, "bores": 0, "other_faces": 0,
                "max_outer_diameter_mm": 30.0}

    def fake_post(url, content, timeout, headers):
        sent.update(headers)
        return httpx.Response(200, json={**GEOMETRY, "features": features,
                                         "views": [{"key": "front", "svg": SVG}, {"key": "x", "svg": SVG}]})
    monkeypatch.setattr(cost.httpx, "post", fake_post)
    body = upload(signed_in(client, user), "new_bracket.step").json()
    assert sent["X-Views"] == "1"
    assert body["drawing"]["status"] == "ok" and [v["key"] for v in body["drawing"]["views"]] == ["front"]
    assert body["features"] == features
    assert [op["key"] for op in body["operations"]["operations"]] == \
        ["turning", "facing", "drilling", "grinding", "deburring", "inspection"]
    assert body["operations"]["sources"] == ["shape"]
    # a file of a catalog part: its routing and cost route come first, the shape fills the rest
    body = upload(client, "RM0002_revA.step").json()
    assert body["matched_product_code"] == "RM0002"
    ops = {op["key"]: op["source"] for op in body["operations"]["operations"]}
    assert ops["sawing"] == "routing" and ops["grinding"] == "cost_route" and ops["drilling"] == "shape"
    assert body["operations"]["makes"] == ["Ground pump shaft"]


def test_an_upload_to_an_older_reader_has_no_drawing_but_still_operations(client, user, db, monkeypatch):
    monkeypatch.setattr(cost.httpx, "post", lambda *a, **k: httpx.Response(200, json=GEOMETRY))
    body = upload(signed_in(client, user)).json()
    assert body["drawing"] == {"status": "unavailable", "from": None, "reason": cost_drawing.OLD_READER, "views": []}
    assert body["features"] is None
    assert [op["key"] for op in body["operations"]["operations"]][:3] == ["turning", "facing", "grinding"]


def test_no_shown_text_says_where_the_data_comes_from():
    words = (cost_drawing.NO_STEP, cost_drawing.READER_DOWN, cost_drawing.NOT_DRAWN, cost_drawing.OLD_READER,
             *[name for pair in cost_operations.OPERATIONS.values() for name in pair])
    for text in words:
        assert not any(w in text.lower() for w in ("demo", "simulat", "synthetic", "sample", "generated"))
    assert "CNC lathe" not in json.dumps(cost_operations.OPERATIONS)


# ---------- cad/service.py: the X-Views header ----------

def _cad_service():
    path = Path(__file__).resolve().parents[2] / "cad" / "service.py"
    spec = importlib.util.spec_from_file_location("mi_cad_service_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def cad_server(monkeypatch):
    service = _cad_service()
    drawn = []
    monkeypatch.setattr(service, "measure_in_child", lambda path: (200, {**GEOMETRY, "features": None}))

    def views(path):
        drawn.append(path)
        return [{"key": "front", "label": "Front", "svg": SVG}]
    monkeypatch.setattr(service, "views_in_child", views)
    monkeypatch.setattr(service.Handler, "log_message", lambda *a: None)
    server = service.ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", drawn, service
    server.shutdown()
    server.server_close()


def test_the_cad_service_adds_views_only_when_asked(cad_server):
    url, drawn, _ = cad_server
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": "part.step"}
    web = httpx.Client(timeout=10)      # a client of its own: the module's httpx.post is the no-network fake here
    plain = web.post(f"{url}/geometry", content=STEP_TEXT, headers=headers)
    assert plain.status_code == 200 and "views" not in plain.json() and drawn == []
    asked = web.post(f"{url}/geometry", content=STEP_TEXT, headers={**headers, "X-Views": "1"})
    assert asked.status_code == 200 and asked.json()["views"][0]["key"] == "front" and len(drawn) == 1
    assert asked.json()["volume_mm3"] == GEOMETRY["volume_mm3"]


def test_the_cad_service_draws_nothing_for_a_file_it_could_not_read(cad_server, monkeypatch):
    url, drawn, service = cad_server
    monkeypatch.setattr(service, "measure_in_child", lambda path: (400, {"detail": "no solid"}))
    reply = httpx.Client(timeout=10).post(f"{url}/geometry", content=STEP_TEXT, headers={
        "Content-Type": "application/octet-stream", "X-File-Name": "a.step", "X-Views": "1"})
    assert reply.status_code == 400 and reply.json() == {"detail": "no solid"} and drawn == []
