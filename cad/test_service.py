"""23-Dec: the STEP reader on real STEP files made here with CadQuery: a pump's names, grouping, quantities, places and
limits, and that the catalog's files (portal/cost_samples) measure what cost_demo works out. CadQuery is only in the
reader's own Python (not in the website's venv: there these tests are skipped). Run with that Python, from cad/:
  python -m pytest test_service.py -q -c /dev/null -p no:cacheprovider
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

cq = pytest.importorskip("cadquery")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import service  # noqa: E402

SAMPLES = HERE.parent / "portal" / "cost_samples"
PUMPS = HERE.parent / "data" / "pump_step_files"   # the pumps to upload by hand: on the laptop only, not in git
PUMP = PUMPS / "trochoid_pump_GX-280-1B.step"


def box(*size):
    return cq.Workplane("XY").box(*size)


def step(path, *items):
    """A STEP file with a product per item (name, shape, [places])."""
    pump = cq.Assembly(name="Test pump")
    for name, shape, places in items:
        for i, place in enumerate(places):
            pump.add(shape, name=f"{name}:{i + 1}", loc=cq.Location(cq.Vector(*place)))
    pump.export(str(path))
    return path


def read(tmp_path, *files, draw=False, monkeypatch=None):
    folder = tmp_path / "in"
    folder.mkdir(exist_ok=True)
    listed = []
    for i, file in enumerate(files):
        (folder / f"upload{i}.step").write_bytes(Path(file).read_bytes())
        listed.append({"name": Path(file).name, "stored": f"upload{i}.step"})
    (folder / "files.json").write_text(json.dumps(listed))
    if monkeypatch is not None and not draw:
        monkeypatch.setattr(service, "draw", lambda *a, **k: None)
    service.assembly(str(folder))
    status, reply = service.read_assembly(str(folder))
    assert status == 200
    return reply


def test_names_quantities_and_places_come_from_the_assembly(tmp_path, monkeypatch):
    pump = step(tmp_path / "pump.step", ("Housing", box(100, 80, 40), [(0, 0, 0)]),
                ("RM0002 Shaft", box(200, 20, 20), [(0, 0, 50)]),
                ("Screw M8", box(8, 8, 30), [(40, 30, 35), (-40, 30, 35), (40, -30, 35)]))
    reply = read(tmp_path, pump, monkeypatch=monkeypatch)
    assert [(p["name"], p["quantity"]) for p in reply["parts"]] == [("Housing", 1), ("RM0002 Shaft", 1), ("Screw M8", 3)]
    assert reply["source"] == "assembly" and reply["bodies"] == 5
    assert reply["volume_mm3"] == pytest.approx(320000 + 80000 + 3 * 1920)
    assert reply["volume_mm3"] == pytest.approx(sum(p["geometry"]["volume_mm3"] * p["quantity"] for p in reply["parts"]))
    screw = reply["parts"][2]["geometry"]
    assert (screw["length_mm"], screw["width_mm"], screw["height_mm"]) == (8, 8, 30)
    places = [p["matrix"] for p in reply["placements"] if p["part"] == 2]
    assert sorted((m[3], m[7], m[11]) for m in places) == [(-40, 30, 35), (40, -30, 35), (40, 30, 35)]


def test_the_same_shape_with_two_names_stays_two_parts(tmp_path, monkeypatch):
    pump = step(tmp_path / "pump.step", ("Left foot", box(30, 20, 5), [(0, 0, 0)]), ("Right foot", box(30, 20, 5), [(60, 0, 0)]))
    assert [(p["name"], p["quantity"]) for p in read(tmp_path, pump, monkeypatch=monkeypatch)["parts"]] == \
        [("Left foot", 1), ("Right foot", 1)]


def test_bodies_without_names_are_grouped_by_shape_also_when_turned(tmp_path, monkeypatch):
    turned = box(10, 20, 30).rotate((0, 0, 0), (1, 1, 0), 40).translate((100, 0, 0))
    both = cq.Compound.makeCompound([box(10, 20, 30).val(), turned.val(), box(50, 50, 5).translate((0, 100, 0)).val()])
    cq.exporters.export(cq.Workplane(both), str(tmp_path / "plain.step"))
    reply = read(tmp_path, tmp_path / "plain.step", monkeypatch=monkeypatch)
    assert sorted(p["quantity"] for p in reply["parts"]) == [1, 2] and all(p["name"] == "" for p in reply["parts"])


def test_one_body_is_one_part_and_several_files_lie_side_by_side(tmp_path, monkeypatch):
    a = step(tmp_path / "a.step", ("Cover", box(100, 100, 10), [(0, 0, 0)]))
    b = step(tmp_path / "b.step", ("Ring", box(40, 40, 10), [(0, 0, 0)]))
    one = read(tmp_path, a, monkeypatch=monkeypatch)
    assert one["source"] == "assembly" and [(p["name"], p["quantity"]) for p in one["parts"]] == [("Cover", 1)]
    (tmp_path / "in" / "pump.json").unlink()
    two = read(tmp_path, a, b, b, monkeypatch=monkeypatch)
    assert two["source"] == "files" and [(p["name"], p["file"], p["quantity"]) for p in two["parts"]] == \
        [("Cover", "a.step", 1), ("Ring", "b.step", 2)]
    spots = {(round(p["matrix"][3], 1), round(p["matrix"][7], 1)) for p in two["placements"]}
    assert len(spots) == 3      # never on top of each other


def test_a_file_in_metres_is_read_in_millimetres(tmp_path, monkeypatch):
    path = step(tmp_path / "m.step", ("Block", box(100, 80, 40), [(0, 0, 0)]))
    text = path.read_text()
    assert "SI_UNIT(.MILLI.,.METRE.)" in text
    path.write_text(text.replace("SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)"))
    part = read(tmp_path, path, monkeypatch=monkeypatch)["parts"][0]["geometry"]
    assert part["length_mm"] == pytest.approx(100_000) and part["volume_mm3"] == pytest.approx(320_000e9, rel=1e-6)


def test_a_broken_file_and_too_many_bodies_are_clear_messages(tmp_path, monkeypatch):
    good = step(tmp_path / "good.step", ("Screw", box(5, 5, 5), [(i * 10, 0, 0) for i in range(6)]))
    broken = tmp_path / "broken.step"
    broken.write_bytes(good.read_bytes()[:3000])
    with pytest.raises(ValueError, match="broken.step"):
        read(tmp_path, good, broken)
    monkeypatch.setattr(service, "MAX_BODIES", 5)
    with pytest.raises(ValueError, match="more than 5 bodies"):
        read(tmp_path, good)
    monkeypatch.setattr(service, "MAX_BODIES", 400)
    monkeypatch.setattr(service, "MAX_PARTS", 1)
    many = step(tmp_path / "many.step", ("A", box(5, 5, 5), [(0, 0, 0)]), ("B", box(6, 5, 5), [(20, 0, 0)]))
    with pytest.raises(ValueError, match="more than 1 different parts"):
        read(tmp_path, many)


@pytest.mark.skipif(not PUMP.exists(), reason="the pump files are kept on the laptop only, not in git")
def test_the_pump_of_the_catalog_has_its_parts_and_the_part_files_add_up_to_it(tmp_path, monkeypatch):
    pump = read(tmp_path, PUMP, monkeypatch=monkeypatch)
    quantity = {p["name"]: p["quantity"] for p in pump["parts"]}
    assert len(quantity) == 12 and pump["bodies"] == 23
    assert quantity["PP-BRG-L Ball bearing"] == 2 and quantity["RM0006 Pump casing"] == 1
    (tmp_path / "in" / "pump.json").unlink()
    files = read(tmp_path, *sorted((PUMPS / "pump_parts_GX-280-1B").glob("*.step")), monkeypatch=monkeypatch)
    assert {p["name"] for p in files["parts"]} == set(quantity)
    total = sum(p["geometry"]["volume_mm3"] * quantity[p["name"]] for p in files["parts"])
    assert total == pytest.approx(pump["volume_mm3"], rel=1e-6)


def test_the_catalog_files_measure_what_the_records_say():
    spec = importlib.util.spec_from_file_location("cost_demo", SAMPLES.parent / "cost_demo.py")
    cost_demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cost_demo)
    for record in cost_demo.part_records():
        found = service.measure(str(SAMPLES / cost_demo.step_file_name(record["product_code"])))
        assert found["solids"] == 1
        for key in ("volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm"):
            assert found[key] == pytest.approx(record[key], rel=2e-6), (record["product_code"], key)
        solid = cost_demo.make_solid(record["kind"], record["sizes"]).val()
        assert solid.Volume() == pytest.approx(record["volume_mm3"], rel=2e-6)
