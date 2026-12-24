"""09-Dec: the SIMULATED demo records of the Cost Estimator (manage.py seed_cost_demo) - every value here is a labelled
demo value, not an approved company rate, time or drawing.

- Materials: the grades in the item names (FC200 grey cast iron, ADC12 aluminium die-cast alloy, SUS304 stainless
  steel, SPCC cold-rolled steel) and EN8 bar, with handbook densities. 23-Dec: their INR/kg are researched market prices
  with sources (cost_prices.py, market_prices.json), one per stock form - the only values here that are not demo values.
- Routes: three part-family routes (shaft, rotor / cover plate, casing) with simulated minutes and hourly rates.
- Parts: the pump components of the item master (dim_products, item_group 'Raw material', RM0001-RM0014; the seal
  kits are left out - not one machined solid) as parametric solids made from the item name. 23-Dec: better-shaped ones:
  ring    a trochoid pump's outer rotor: a ring with round lobes inside
  rotor   a disc with a hub, a bore, straight vanes and lightening holes (a sheet rotor has no hub and no vanes)
  shaft   a stepped shaft with chamfered ends and a keyway
  plate   a cover with round corners, a boss with a bearing seat, a shaft hole and four bolt holes
  casing  a pump housing: a rotor pocket, a bearing seat, a shaft hole, two side ports, a foot flange and bolt holes
  Their geometry is worked out exactly here (no CadQuery needed); make_solid() builds the same solid with CadQuery for
  the STEP files in portal/cost_samples/ (test_cost_model.py checks that both agree).
No Django import at the top: the STEP files are made by a script that loads only this file.
"""
import math

SIMULATED_ROUTE = "Simulated demo times and rates (09-Dec-2026) - not a verified route"
SIMULATED_PART = ("Simulated solid (23-Dec-2026): a parametric shape from the item name - not an engineering drawing; "
                  "stock weight simulated")
KEPT_BACK = "RM0011"   # the design kept out of training: the demo's fresh STEP upload

# grade: (description, density g/cm3)
MATERIALS = {
    "FC200": ("Grey cast iron", 7.2),
    "ADC12": ("Aluminium die-cast alloy", 2.7),
    "SUS304": ("Stainless steel", 7.93),
    "SPCC": ("Cold-rolled steel sheet", 7.85),
    "EN8": ("Medium-carbon steel", 7.85),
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

# product code, description (as in dim_products), kind, grade, route key, sizes (mm), stock form, stock rule.
# RM0001 / 0002 / 0003 / 0006 fit together in one trochoid pump, RM0014 / 0009 / 0011 in the next size up.
PARTS = [
    ("RM0001", "Rotor FC200 type 1", "ring", "FC200", "rotor", {"d": 140, "t": 30, "lobes": 7, "pitch_r": 56,
     "lobe_r": 14, "root_r": 52.1}, "Casting", 1.18),
    ("RM0002", "Shaft FC200 type 2", "shaft", "FC200", "shaft", {"steps": ((30, 40), (32, 44), (30, 32), (28, 64)),
     "chamfer": 1, "key_b": 8, "key_t": 4, "key_l": 45}, "Round bar 35 mm x 186 mm", ("bar", 35, 186)),
    ("RM0003", "Cover plate SUS304 type 3", "plate", "SUS304", "rotor",
     {"l": 180, "w": 170, "t": 14, "r": 25, "boss": 84, "boss_h": 26, "hole": 34, "seat": 62, "seat_d": 26, "bolt": 11,
      "px": 72, "py": 67, "ecc": 5}, "Casting", 1.15),
    ("RM0004", "Rotor ADC12 type 4", "rotor", "ADC12", "rotor", {"d": 140, "t": 10, "hub": 48, "hub_h": 18, "bore": 25,
     "vanes": 6, "vane_r": 30, "vane_l": 34, "vane_b": 5, "vane_h": 14, "hole": 10, "hole_r": 48}, "Die casting", 1.10),
    ("RM0005", "Rotor ADC12 type 5", "rotor", "ADC12", "rotor", {"d": 180, "t": 14, "hub": 62, "hub_h": 24, "bore": 35,
     "vanes": 7, "vane_r": 38, "vane_l": 46, "vane_b": 6, "vane_h": 18, "hole": 12, "hole_r": 62}, "Die casting", 1.10),
    ("RM0006", "Casing FC200 type 6", "casing", "FC200", "casing",
     {"l": 180, "w": 170, "h": 75, "r": 25, "foot_l": 240, "foot_t": 22, "foot_hole": 13, "foot_px": 105, "foot_pz": 17.5,
      "pocket": 140.2, "pocket_d": 30.1, "seat": 62, "seat_d": 20, "bore": 34, "port": 26, "port_z": 60, "bolt": 10,
      "bolt_d": 20, "px": 72, "py": 67, "ecc": 5}, "Casting", 1.18),
    ("RM0007", "Cover plate ADC12 type 7", "plate", "ADC12", "rotor",
     {"l": 150, "w": 140, "t": 10, "r": 20, "boss": 68, "boss_h": 18, "hole": 28, "seat": 52, "seat_d": 18, "bolt": 9.5,
      "px": 60, "py": 55, "ecc": 4}, "Die casting", 1.10),
    ("RM0008", "Rotor SPCC type 8", "rotor", "SPCC", "rotor", {"d": 120, "t": 4, "hub": 0, "hub_h": 0, "bore": 20,
     "vanes": 6, "vane_r": 0, "vane_l": 0, "vane_b": 0, "vane_h": 0, "hole": 14, "hole_r": 40},
     "Sheet blank 130 x 130 x 4 mm", ("plate", 130, 130, 4)),
    ("RM0009", "Cover plate SUS304 type 9", "plate", "SUS304", "rotor",
     {"l": 216, "w": 204, "t": 16, "r": 30, "boss": 96, "boss_h": 30, "hole": 40, "seat": 72, "seat_d": 28, "bolt": 13,
      "px": 86, "py": 80, "ecc": 6}, "Casting", 1.15),
    ("RM0010", "Casing ADC12 type 10", "casing", "ADC12", "casing",
     {"l": 150, "w": 140, "h": 64, "r": 20, "foot_l": 200, "foot_t": 18, "foot_hole": 11, "foot_px": 88, "foot_pz": 14,
      "pocket": 112.2, "pocket_d": 25.1, "seat": 52, "seat_d": 16, "bore": 28, "port": 21, "port_z": 51.5, "bolt": 8.5,
      "bolt_d": 16, "px": 60, "py": 55, "ecc": 4}, "Die casting", 1.10),
    ("RM0011", "Casing FC200 type 11", "casing", "FC200", "casing",
     {"l": 216, "w": 204, "h": 90, "r": 30, "foot_l": 288, "foot_t": 26, "foot_hole": 15, "foot_px": 126, "foot_pz": 21,
      "pocket": 168.2, "pocket_d": 36.1, "seat": 72, "seat_d": 24, "bore": 40, "port": 31, "port_z": 72, "bolt": 12,
      "bolt_d": 24, "px": 86, "py": 80, "ecc": 6}, "Casting", 1.18),
    ("RM0012", "Rotor ADC12 type 12", "rotor", "ADC12", "rotor", {"d": 200, "t": 16, "hub": 70, "hub_h": 28, "bore": 40,
     "vanes": 8, "vane_r": 42, "vane_l": 52, "vane_b": 6, "vane_h": 20, "hole": 14, "hole_r": 70}, "Die casting", 1.10),
    ("RM0014", "Shaft FC200 type 14", "shaft", "FC200", "shaft", {"steps": ((35, 46), (38, 52), (35, 38), (32, 74)),
     "chamfer": 1.5, "key_b": 10, "key_t": 5, "key_l": 50}, "Round bar 45 mm x 216 mm", ("bar", 45, 216)),
]


def disc(d):
    return math.pi * d * d / 4


def _round_mean(f, n=720):
    """The mean of a smooth function over a full turn (the trapezoid rule: exact to rounding for these curves)."""
    return sum(f(2 * math.pi * k / n) for k in range(n)) / n


def _side_port(wall, radius, port_r):
    """A round port drilled from a flat side (at distance wall from the pocket's axis) into the pocket (radius), its
    axis through the pocket's axis: (volume cut, the port's own wall area, the patch cut out of the pocket's wall)."""
    depth = lambda a: math.sqrt(radius ** 2 - (port_r * math.sin(a)) ** 2)
    chord = lambda a: 2 * (port_r * math.cos(a)) ** 2      # width x dx of the port's disc at x = port_r sin a
    volume = _round_mean(lambda a: (wall - depth(a)) * chord(a)) * math.pi
    side = _round_mean(lambda a: wall - depth(a)) * 2 * math.pi * port_r
    patch = _round_mean(lambda a: chord(a) * radius / depth(a)) * math.pi
    return volume, side, patch


def _shaft(s):
    steps, c = s["steps"], s["chamfer"]
    volume = sum(disc(d) * length for d, length in steps)
    area = sum(math.pi * d * length for d, length in steps) + disc(steps[0][0]) + disc(steps[-1][0])
    area += sum(abs(disc(a[0]) - disc(b[0])) for a, b in zip(steps, steps[1:]))
    for d in (steps[0][0], steps[-1][0]):       # a 45 degree chamfer on both ends
        r = d / 2
        volume -= math.pi * c * (r * r - (r * r + r * (r - c) + (r - c) ** 2) / 3)
        area += math.pi * (2 * r - c) * c * math.sqrt(2) - math.pi * d * c - math.pi * (r * r - (r - c) ** 2)
    r, half, key_l = steps[-1][0] / 2, s["key_b"] / 2, s["key_l"]      # a square-ended keyway on the last step
    floor = r - s["key_t"]
    section = half * math.sqrt(r * r - half * half) + r * r * math.asin(half / r) - 2 * half * floor
    volume -= section * key_l
    area += (2 * half + 2 * (math.sqrt(r * r - half * half) - floor) - 2 * r * math.asin(half / r)) * key_l + 2 * section
    top = max(d for d, _ in steps)
    return volume, area, (sum(length for _, length in steps), top, top)


def _ring(s):
    root, lobe, pitch = s["root_r"], s["lobe_r"], s["pitch_r"]
    a = math.acos((pitch ** 2 + root ** 2 - lobe ** 2) / (2 * pitch * root))       # half angle seen from the centre
    b = math.acos((pitch ** 2 + lobe ** 2 - root ** 2) / (2 * pitch * lobe))       # ... from the lobe's centre
    lens = root ** 2 * (a - math.sin(2 * a) / 2) + lobe ** 2 * (b - math.sin(2 * b) / 2)
    face = disc(s["d"]) - (math.pi * root ** 2 - s["lobes"] * lens)
    inside = 2 * math.pi * root + s["lobes"] * (2 * b * lobe - 2 * a * root)
    return face * s["t"], 2 * face + (math.pi * s["d"] + inside) * s["t"], (s["d"], s["d"], s["t"])


def _rotor(s):
    n, t, hub_h = s["vanes"], s["t"], s["hub_h"]
    volume = (disc(s["d"]) - n * disc(s["hole"])) * t + disc(s["hub"]) * hub_h - disc(s["bore"]) * (t + hub_h)
    volume += n * s["vane_l"] * s["vane_b"] * s["vane_h"]
    area = 2 * (disc(s["d"]) - disc(s["bore"]) - n * disc(s["hole"])) + math.pi * s["d"] * t
    area += math.pi * (s["hub"] * hub_h + s["bore"] * (t + hub_h) + n * s["hole"] * t)
    area += n * 2 * (s["vane_l"] + s["vane_b"]) * s["vane_h"]
    return volume, area, (s["d"], s["d"], t + max(hub_h, s["vane_h"]))


def _plate(s):
    t, boss_h, seat_d = s["t"], s["boss_h"], s["seat_d"]
    face = s["l"] * s["w"] - (4 - math.pi) * s["r"] ** 2 - 4 * disc(s["bolt"])
    through = t + boss_h - seat_d
    volume = face * t + disc(s["boss"]) * boss_h - disc(s["seat"]) * seat_d - disc(s["hole"]) * through
    area = 2 * (face - disc(s["hole"])) + (2 * (s["l"] + s["w"]) - (8 - 2 * math.pi) * s["r"]) * t
    area += math.pi * (s["boss"] * boss_h + s["seat"] * seat_d + s["hole"] * through + 4 * s["bolt"] * t)
    return volume, area, (s["l"], s["w"], t + boss_h)


def _casing(s):
    length, w, h, r, foot_l, foot_t = (s[k] for k in ("l", "w", "h", "r", "foot_l", "foot_t"))
    top = length * w - 2 * (1 - math.pi / 4) * r * r + foot_l * foot_t                  # seen from above, with the foot
    through = h - s["pocket_d"] - s["seat_d"]
    port_v, port_side, patch = _side_port(length / 2, s["pocket"] / 2, s["port"] / 2)
    volume = top * h - disc(s["pocket"]) * s["pocket_d"] - disc(s["seat"]) * s["seat_d"] - disc(s["bore"]) * through
    volume -= 2 * port_v + 4 * disc(s["bolt"]) * s["bolt_d"] + 4 * disc(s["foot_hole"]) * foot_t
    area = 2 * (top - disc(s["bore"]))
    area += (2 * (length + w) - (4 - math.pi) * r + 2 * (foot_l + foot_t) - 2 * length) * h
    area += math.pi * (s["pocket"] * s["pocket_d"] + s["seat"] * s["seat_d"] + s["bore"] * through)
    area += 2 * (port_side - patch - disc(s["port"])) + 4 * math.pi * s["bolt"] * s["bolt_d"]
    area += 4 * (math.pi * s["foot_hole"] * foot_t - 2 * disc(s["foot_hole"]))
    return volume, area, (foot_l, w + foot_t, h)


SHAPES = {"shaft": _shaft, "ring": _ring, "rotor": _rotor, "plate": _plate, "casing": _casing}


def geometry(kind, s):
    """Exact volume (mm3), surface area (mm2) and the bounding box (length, width, height, mm) of a demo solid."""
    if kind not in SHAPES:
        raise ValueError(kind)
    volume, area, box = SHAPES[kind](s)
    return {"volume_mm3": round(volume, 3), "surface_area_mm2": round(area, 3),
            "length_mm": round(float(box[0]), 3), "width_mm": round(float(box[1]), 3), "height_mm": round(float(box[2]), 3)}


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
    """The same solid built with CadQuery (only the STEP-making script and the reader's tests call this). A shaft lies
    along X from x = 0; the others stand on z = 0, their axis along Z (a casing's foot points to -Y)."""
    import cadquery as cq
    base = cq.Workplane("XY")

    def cylinder(d, z0, z1, x=0.0, y=0.0):
        return cq.Workplane("XY", origin=(x, y, z0)).circle(d / 2).extrude(z1 - z0)

    corners = [(x, y) for x in (-1, 1) for y in (-1, 1)]
    if kind == "shaft":
        body, x = None, 0.0
        for d, length in s["steps"]:
            step = cq.Workplane("YZ", origin=(x, 0, 0)).circle(d / 2).extrude(length)
            body, x = step if body is None else body.union(step), x + length
        body = body.faces("<X or >X").edges().chamfer(s["chamfer"])
        d, length = s["steps"][-1]
        slot = base.box(s["key_l"], s["key_b"], d, centered=(True, True, False))
        return body.cut(slot.translate((x - length / 2, 0, d / 2 - s["key_t"])))
    if kind == "ring":
        lobes = base.polarArray(s["pitch_r"], 0, 360, s["lobes"]).circle(s["lobe_r"]).extrude(s["t"])
        inside = cylinder(2 * s["root_r"], 0, s["t"]).cut(lobes)
        return cylinder(s["d"], 0, s["t"]).cut(inside)
    if kind == "rotor":
        t, n = s["t"], s["vanes"]
        body = cylinder(s["d"], 0, t)
        if s["hub"]:
            body = body.union(cylinder(s["hub"], 0, t + s["hub_h"]))
        for k in range(n if s["vane_l"] else 0):
            vane = base.box(s["vane_l"], s["vane_b"], t / 2 + s["vane_h"], centered=(False, True, False))
            body = body.union(vane.translate((s["vane_r"], 0, t / 2)).rotate((0, 0, 0), (0, 0, 1), 360 * k / n))
        body = body.cut(cylinder(s["bore"], 0, t + s["hub_h"]))
        for k in range(n):
            a = 2 * math.pi * (k + 0.5) / n
            body = body.cut(cylinder(s["hole"], 0, t, s["hole_r"] * math.cos(a), s["hole_r"] * math.sin(a)))
        return body
    if kind == "plate":
        t, top, y = s["t"], s["t"] + s["boss_h"], s["ecc"]
        body = base.box(s["l"], s["w"], t, centered=(True, True, False)).edges("|Z").fillet(s["r"])
        body = body.union(cylinder(s["boss"], 0, top, 0, y))
        body = body.cut(cylinder(s["hole"], 0, top, 0, y)).cut(cylinder(s["seat"], top - s["seat_d"], top, 0, y))
        for i, j in corners:
            body = body.cut(cylinder(s["bolt"], 0, t, i * s["px"], j * s["py"]))
        return body
    if kind == "casing":
        length, w, h, y = s["l"], s["w"], s["h"], s["ecc"]
        body = base.box(length, w, h, centered=(True, True, False)).edges("|Z and >Y").fillet(s["r"])
        foot = base.box(s["foot_l"], s["foot_t"], h, centered=(True, True, False))
        body = body.union(foot.translate((0, -(w + s["foot_t"]) / 2, 0)))
        body = body.cut(cylinder(s["pocket"], h - s["pocket_d"], h))
        body = body.cut(cylinder(s["seat"], 0, s["seat_d"], 0, y)).cut(cylinder(s["bore"], 0, h, 0, y))
        port = cq.Workplane("YZ", origin=(-length / 2, 0, s["port_z"])).circle(s["port"] / 2).extrude(length)
        body = body.cut(port)
        for i, j in corners:
            body = body.cut(cylinder(s["bolt"], h - s["bolt_d"], h, i * s["px"], j * s["py"]))
            hole = cq.Workplane("XZ", origin=(i * s["foot_px"], -w / 2, h / 2 + j * s["foot_pz"]))
            body = body.cut(hole.circle(s["foot_hole"] / 2).extrude(s["foot_t"]))
        return body
    raise ValueError(kind)
