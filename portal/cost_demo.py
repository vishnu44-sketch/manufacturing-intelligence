"""09-Dec: the SIMULATED demo records of the Cost Estimator (manage.py seed_cost_demo) - every value here is a labelled
demo value, not an approved company rate, time or drawing.

- Materials: the grades in the item names (FC200 grey cast iron, ADC12 aluminium die-cast alloy, SUS304 stainless
  steel, SPCC cold-rolled steel) with handbook densities and simulated INR/kg.
- Routes: three part-family routes (shaft, rotor / cover plate, casing) with simulated minutes and hourly rates.
- Parts: the pump components of the item master (dim_products, item_group 'Raw material', RM0001-RM0014; the seal
  kits are left out - not one machined solid) as simple POC solids made from the item name: a stepped shaft, a disc
  rotor with a bore, a plate with holes, an open box casing. Their geometry is worked out exactly here (no CadQuery
  needed); make_solid() builds the same solid with CadQuery for the STEP files in portal/cost_samples/.
No Django import at the top: the STEP files are made by a script that loads only this file.
"""
import math

DEMO_RATE_DATE = "2026-12-01"
SIMULATED_RATE = "Simulated demo rate (09-Dec-2026) - not an approved company rate"
SIMULATED_ROUTE = "Simulated demo times and rates (09-Dec-2026) - not a verified route"
SIMULATED_PART = ("Simulated POC solid (09-Dec-2026): a simple shape from the item name - not an engineering drawing; "
                  "stock weight simulated")
KEPT_BACK = "RM0011"   # the design kept out of training: the demo's fresh STEP upload

# grade: (description, density g/cm3, simulated INR/kg)
MATERIALS = {
    "FC200": ("Grey cast iron", 7.2, 95.0),
    "ADC12": ("Aluminium die-cast alloy", 2.7, 260.0),
    "SUS304": ("Stainless steel", 7.93, 310.0),
    "SPCC": ("Cold-rolled steel sheet", 7.85, 85.0),
}

# route key: (name, part family, [(seq, operation, work centre, setup min / batch, run min / part, INR / hour)])
ROUTES = {
    "shaft": ("Shaft: saw, CNC turning, grinding", "Shaft", [
        (10, "Bar sawing", "Bandsaw BS-1", 15, 3, 450),
        (20, "CNC turning", "CNC lathe L-2", 45, 8, 700),
        (30, "Cylindrical grinding", "Grinder G-1", 30, 6, 800),
    ]),
    "rotor": ("Rotor / cover: CNC turning, milling, drilling", "Rotor / cover plate", [
        (10, "CNC turning", "CNC lathe L-1", 40, 7, 700),
        (20, "Milling", "VMC-1", 50, 6, 900),
        (30, "Drilling", "Drill D-1", 20, 3, 500),
    ]),
    "casing": ("Casing: milling, boring, drilling", "Casing", [
        (10, "Face milling", "VMC-2", 60, 12, 900),
        (20, "Boring", "Horizontal borer HB-1", 45, 10, 1000),
        (30, "Drilling and tapping", "Drill D-2", 25, 5, 500),
    ]),
}

# product code, description (as in dim_products), kind, grade, route key, sizes (mm), stock form, stock rule
PARTS = [
    ("RM0001", "Rotor FC200 type 1", "rotor", "FC200", "rotor", {"d": 160, "t": 30, "bore": 30}, "Casting", 1.18),
    ("RM0002", "Shaft FC200 type 2", "shaft", "FC200", "shaft", {"d1": 30, "l1": 190, "d2": 24, "l2": 60},
     "Round bar 35 mm x 256 mm", ("bar", 35, 256)),
    ("RM0003", "Cover plate SUS304 type 3", "plate", "SUS304", "rotor",
     {"l": 200, "w": 150, "t": 12, "hole": 40, "bolt": 12, "px": 80, "py": 55}, "Plate 210 x 160 x 15 mm",
     ("plate", 210, 160, 15)),
    ("RM0004", "Rotor ADC12 type 4", "rotor", "ADC12", "rotor", {"d": 140, "t": 25, "bore": 25}, "Die casting", 1.10),
    ("RM0005", "Rotor ADC12 type 5", "rotor", "ADC12", "rotor", {"d": 180, "t": 35, "bore": 35}, "Die casting", 1.10),
    ("RM0006", "Casing FC200 type 6", "casing", "FC200", "casing", {"l": 220, "w": 180, "h": 150, "wall": 12},
     "Casting", 1.18),
    ("RM0007", "Cover plate ADC12 type 7", "plate", "ADC12", "rotor",
     {"l": 180, "w": 180, "t": 10, "hole": 50, "bolt": 10, "px": 70, "py": 70}, "Die casting", 1.10),
    ("RM0008", "Rotor SPCC type 8", "rotor", "SPCC", "rotor", {"d": 120, "t": 4, "bore": 20},
     "Sheet blank 130 x 130 x 4 mm", ("plate", 130, 130, 4)),
    ("RM0009", "Cover plate SUS304 type 9", "plate", "SUS304", "rotor",
     {"l": 250, "w": 200, "t": 15, "hole": 60, "bolt": 14, "px": 105, "py": 80}, "Plate 260 x 210 x 18 mm",
     ("plate", 260, 210, 18)),
    ("RM0010", "Casing ADC12 type 10", "casing", "ADC12", "casing", {"l": 180, "w": 150, "h": 120, "wall": 8},
     "Die casting", 1.10),
    ("RM0011", "Casing FC200 type 11", "casing", "FC200", "casing", {"l": 260, "w": 220, "h": 180, "wall": 15},
     "Casting", 1.18),
    ("RM0012", "Rotor ADC12 type 12", "rotor", "ADC12", "rotor", {"d": 200, "t": 40, "bore": 40}, "Die casting", 1.10),
    ("RM0014", "Shaft FC200 type 14", "shaft", "FC200", "shaft", {"d1": 40, "l1": 240, "d2": 32, "l2": 80},
     "Round bar 45 mm x 326 mm", ("bar", 45, 326)),
]


def disc(d):
    return math.pi * d * d / 4


def geometry(kind, s):
    """Exact volume (mm3), surface area (mm2) and the bounding box (length >= width >= height, mm) of a demo solid."""
    if kind == "shaft":     # two coaxial cylinders along x
        volume = disc(s["d1"]) * s["l1"] + disc(s["d2"]) * s["l2"]
        area = math.pi * s["d1"] * s["l1"] + math.pi * s["d2"] * s["l2"] + 2 * disc(s["d1"])
        box = (s["l1"] + s["l2"], s["d1"], s["d1"])
    elif kind == "rotor":   # a disc with a centre bore, its axis along z
        ring = disc(s["d"]) - disc(s["bore"])
        volume = ring * s["t"]
        area = 2 * ring + math.pi * (s["d"] + s["bore"]) * s["t"]
        box = (s["d"], s["d"], s["t"])
    elif kind == "plate":   # a plate with a centre hole and four bolt holes
        holes = disc(s["hole"]) + 4 * disc(s["bolt"])
        face = s["l"] * s["w"] - holes
        volume = face * s["t"]
        area = 2 * face + 2 * (s["l"] + s["w"]) * s["t"] + math.pi * (s["hole"] + 4 * s["bolt"]) * s["t"]
        box = (s["l"], s["w"], s["t"])
    elif kind == "casing":  # an open-top box with one wall thickness (also the floor)
        il, iw, ih = s["l"] - 2 * s["wall"], s["w"] - 2 * s["wall"], s["h"] - s["wall"]
        volume = s["l"] * s["w"] * s["h"] - il * iw * ih
        area = (s["l"] * s["w"] + 2 * (s["l"] + s["w"]) * s["h"]          # outside: floor and sides
                + (s["l"] * s["w"] - il * iw)                             # the rim on top
                + il * iw + 2 * (il + iw) * ih)                           # inside: floor and walls
        box = (s["l"], s["w"], s["h"])
    else:
        raise ValueError(kind)
    return {"volume_mm3": round(volume, 3), "surface_area_mm2": round(area, 3),
            "length_mm": float(box[0]), "width_mm": float(box[1]), "height_mm": float(box[2])}


def stock_weight(rule, finished_kg, density):
    """Raw stock weight per part (kg): a factor on the finished weight (castings) or the bar / plate it is cut from."""
    if isinstance(rule, (int, float)):
        return round(finished_kg * rule, 4)
    if rule[0] == "bar":
        return round(disc(rule[1]) * rule[2] / 1e6 * density, 4)
    if rule[0] == "plate":
        return round(rule[1] * rule[2] * rule[3] / 1e6 * density, 4)
    raise ValueError(rule)


def part_records():
    """The demo parts as dicts (the CadPart fields + 'route' key + 'kind' + 'sizes')."""
    records = []
    for code, description, kind, grade, route, sizes, stock_form, stock_rule in PARTS:
        geo = geometry(kind, sizes)
        density = MATERIALS[grade][1]
        finished = round(geo["volume_mm3"] / 1e6 * density, 4)
        records.append({"product_code": code, "description": description, "kind": kind, "sizes": sizes,
                        "material_grade": grade, "route": route, "drawing_no": f"SIM-{code}", "revision": "A",
                        **geo, "finished_weight_kg": finished, "stock_form": stock_form,
                        "stock_weight_kg": stock_weight(stock_rule, finished, density)})
    return records


def step_file_name(code, revision="A"):
    return f"{code}_rev{revision}.step"


def make_solid(kind, s):
    """The same solid built with CadQuery (only the STEP-making script calls this)."""
    import cadquery as cq
    if kind == "shaft":
        body = cq.Workplane("YZ").circle(s["d1"] / 2).extrude(s["l1"])
        return body.faces(">X").workplane().circle(s["d2"] / 2).extrude(s["l2"])
    if kind == "rotor":
        return cq.Workplane("XY").circle(s["d"] / 2).circle(s["bore"] / 2).extrude(s["t"])
    if kind == "plate":
        plate = cq.Workplane("XY").box(s["l"], s["w"], s["t"]).faces(">Z").workplane().hole(s["hole"])
        points = [(x, y) for x in (-s["px"], s["px"]) for y in (-s["py"], s["py"])]
        return plate.faces(">Z").workplane().pushPoints(points).hole(s["bolt"])
    if kind == "casing":
        outer = cq.Workplane("XY").box(s["l"], s["w"], s["h"], centered=(True, True, False))
        inner = cq.Workplane("XY").workplane(offset=s["wall"]).box(
            s["l"] - 2 * s["wall"], s["w"] - 2 * s["wall"], s["h"], centered=(True, True, False))
        return outer.cut(inner)
    raise ValueError(kind)
