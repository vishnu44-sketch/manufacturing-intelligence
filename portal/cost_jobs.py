"""16-Dec: SIMULATED machining job records for the Cost Estimator's STEP-based model (portal/cost_model.py).

Why: the costing rule (cost.py) uses one fixed setup / run time per route operation, whatever the part's size - so a
cost labelled by the rule does not depend on the geometry at all, and a model trained on it could only learn route x
batch size (a lookup table). There are no completed job records yet, so this module SIMULATES them: a job's machining
minutes depend on the part's shape and material, as on a real shop floor. Every value here is a labelled simulation,
not a measured time; the model's error measures how well it learns this simulated shape -> time relation.

Designs: the demo catalog parts (cost_demo.PARTS, RM0001 - RM0014) plus VARIANTS_PER_KIND parametric variants of each
of the 5 shapes (stepped shaft, lobed ring, hub rotor, cover plate, pump casing; 23-Dec: better-shaped than the first
ones), each with its own design id (SIM-D0001 ...), exact geometry (cost_demo.geometry) and raw stock (bar / plate / casting allowance).

Simulated minutes of one operation of the part family's route (the route's work centres and hourly rates are the
recorded ones; its standard minutes are the starting point):
- run min / part = standard run min x (RUN_FIXED + (1 - RUN_FIXED) x driver / reference driver)
                   x the material's machining factor x noise
  driver by operation: sawing - the cut cross-section (width x height); turning, milling, boring - the material
  removed (stock volume - finished volume); grinding - the surface area; drilling / tapping - the part's size
  (length + width). The reference driver = the median over the catalog parts of that family, so a typical catalog
  part takes about the standard time.
- setup min / batch = standard setup min x (SETUP_FIXED + (1 - SETUP_FIXED) x length / reference length) x noise
- machining cost per part = sum over operations of (setup min / batch + run min) / 60 x the hourly rate.
Noise: log-normal (RUN_NOISE, SETUP_NOISE), fixed seed SEED - the same records on every run.
"""
import math

import numpy as np

from . import cost_demo

SEED = 20261216
VARIANTS_PER_KIND = 90
RUN_FIXED = 0.35            # part of the standard run time that does not depend on the shape (handling, approach)
SETUP_FIXED = 0.75          # part of the setup time that does not depend on the part's size
RUN_NOISE = 0.08            # log-normal sigma of a simulated run time
SETUP_NOISE = 0.05
CASTING_ALLOWANCE = 1.15    # a variant cast / die-cast blank: finished volume x this
# how long a material takes to cut, relative to grey cast iron (simulated, from the usual machinability ranking)
MACHINING_FACTOR = {"FC200": 1.0, "SPCC": 0.85, "ADC12": 0.55, "SUS304": 1.7}
# a shape kind -> the route part family it is made on (CostRoute.part_family)
KINDS = ("shaft", "ring", "rotor", "plate", "casing")
FAMILY_OF_KIND = {"shaft": "Shaft", "ring": "Rotor / cover plate", "rotor": "Rotor / cover plate", 
                  "plate": "Rotor / cover plate", "casing": "Casing"}
SIMULATED_NOTE = ("Simulated job records (16-Dec-2026): machining minutes worked out from the part's geometry and "
                  "material - not measured shop-floor times.")


def driver_kind(operation):
    """What drives an operation's run time, from its name."""
    name = (operation or "").lower()
    if "saw" in name:
        return "cut"
    if "grind" in name:
        return "area"
    if "drill" in name or "tap" in name:
        return "size"
    return "removed"        # turning, milling, boring and anything else that cuts material away


def drivers(geometry, stock_volume_mm3):
    """The run-time drivers of one design (units: cm2, cm3, cm2, cm)."""
    removed = max(stock_volume_mm3 - geometry["volume_mm3"], 0.0) / 1000.0
    return {"cut": geometry["width_mm"] * geometry["height_mm"] / 100.0, "removed": removed,
            "area": geometry["surface_area_mm2"] / 100.0, "size": (geometry["length_mm"] + geometry["width_mm"]) / 10.0}


def _catalog_stock_volume(record):
    """The raw stock volume (mm3) of a catalog part: its stock weight in its own material's density."""
    density = cost_demo.MATERIALS[record["material_grade"]][1]
    return record["stock_weight_kg"] / density * 1e6


def _variant_sizes(kind, rng):
    """Random but sensible sizes of one variant (mm)."""
    u = rng.uniform
    if kind == "shaft":
        d = round(u(20, 60))
        last = round(d * u(0.75, 0.95))
        steps = ((round(d * 0.93), round(u(30, 80))), (d, round(u(40, 130))), (round(d * 0.93), round(u(25, 70))),
                 (min(last, round(d * 0.93)), round(u(40, 100))))
        return {"steps": steps, "chamfer": 1, "key_b": max(4, round(last / 3.5)), "key_t": max(2, round(last / 7)),
                "key_l": round(steps[-1][1] * u(0.5, 0.75))}
    if kind == "ring":
        d = round(u(80, 240))
        pitch = d * 0.4
        return {"d": d, "t": round(u(10, 60)), "lobes": int(rng.integers(5, 10)), "pitch_r": round(pitch, 1),
                "lobe_r": round(pitch * u(0.18, 0.25), 1), "root_r": round(pitch * u(0.9, 0.96), 1)}
    if kind == "rotor":
        d = round(u(90, 240))
        hub = round(d * u(0.3, 0.38))
        sheet = u(0, 1) < 0.2            # a sheet rotor: no hub, no vanes
        n = int(rng.integers(5, 9))
        t = round(u(3, 6)) if sheet else round(u(8, 20))
        return {"d": d, "t": t, "hub": 0 if sheet else hub, "hub_h": 0 if sheet else round(u(12, 34)),
                "bore": round(hub * u(0.45, 0.6)), "vanes": n, "vane_r": round(hub / 2 + 5),
                "vane_l": 0 if sheet else round(d * u(0.2, 0.24)), "vane_b": 0 if sheet else round(u(4, 7)),
                "vane_h": 0 if sheet else round(u(8, 24)), "hole": round(d * u(0.05, 0.08)), "hole_r": round(d * 0.35)}
    if kind == "plate":
        length = round(u(120, 300))
        width = round(length * u(0.75, 1.0))
        boss = round(width * u(0.4, 0.55))
        seat, bolt = round(boss * 0.74), round(u(8, 16))
        boss_h = round(u(10, 34))
        return {"l": length, "w": width, "t": round(u(8, 22)), "r": round(width * u(0.08, 0.15)), "boss": boss,
                "boss_h": boss_h, "hole": round(seat * 0.55), "seat": seat, "seat_d": round(boss_h * u(0.6, 1.0)),
                "bolt": bolt, "px": round(length / 2 - bolt - 6), "py": round(width / 2 - bolt - 6), "ecc": 0}
    if kind == "casing":
        length = round(u(130, 300))
        width = round(length * u(0.88, 1.0))
        h = round(length * u(0.36, 0.5))
        pocket = round(width * u(0.72, 0.82), 1)
        pocket_d = round(h * u(0.38, 0.45), 1)
        seat, bolt = round(pocket * 0.44), round(length * 0.055)
        foot_l = round(length * u(1.28, 1.4))
        return {"l": length, "w": width, "h": h, "r": round(width * 0.14), "foot_l": foot_l,
                "foot_t": round(length * u(0.09, 0.14)), "foot_hole": round(length * 0.07),
                "foot_px": round((foot_l + length) / 4), "foot_pz": round(h * 0.23), "pocket": pocket, "pocket_d": pocket_d,
                "seat": seat, "seat_d": round(h * 0.26), "bore": round(seat * 0.55), "port": round(pocket_d * 0.8, 1),
                "port_z": round(h - pocket_d / 2, 1), "bolt": bolt, "bolt_d": round(h * 0.27),
                "px": round(length / 2 - bolt - 8), "py": round(width / 2 - bolt - 8), "ecc": 0}
    raise ValueError(kind)


def _variant_stock_volume(kind, sizes, geometry):
    """A variant's raw stock (mm3): a bar for a shaft, a sheet blank for a sheet rotor, a casting allowance otherwise."""
    if kind == "shaft":
        bar = math.ceil((geometry["width_mm"] + 3) / 5) * 5
        return cost_demo.disc(bar) * (geometry["length_mm"] + 6)
    if kind == "rotor" and not sizes["hub"]:
        return (sizes["d"] + 10) ** 2 * sizes["t"]
    return geometry["volume_mm3"] * CASTING_ALLOWANCE


def designs(variants_per_kind=VARIANTS_PER_KIND, seed=SEED):
    """Every design: {"design", "kind", "family", "catalog" (bool), geometry keys, "stock_volume_mm3"}."""
    rows = []
    for record in cost_demo.part_records():
        geo = {key: record[key] for key in ("volume_mm3", "surface_area_mm2", "length_mm", "width_mm", "height_mm")}
        rows.append({"design": record["product_code"], "kind": record["kind"], "family": FAMILY_OF_KIND[record["kind"]],
                     "catalog": True, **geo, "stock_volume_mm3": _catalog_stock_volume(record)})
    rng = np.random.default_rng(seed)
    number = 0
    for kind in KINDS:
        for _ in range(variants_per_kind):
            number += 1
            sizes = _variant_sizes(kind, rng)
            geo = cost_demo.geometry(kind, sizes)
            rows.append({"design": f"SIM-D{number:04d}", "kind": kind, "family": FAMILY_OF_KIND[kind],
                         "catalog": False, **geo, "stock_volume_mm3": _variant_stock_volume(kind, sizes, geo)})
    return rows


def references(rows):
    """{family: {"length": median length, driver kind: median driver}} over the catalog designs of each family."""
    refs = {}
    for family in sorted({row["family"] for row in rows}):
        catalog = [row for row in rows if row["family"] == family and row["catalog"]] \
            or [row for row in rows if row["family"] == family]
        values = [drivers(row, row["stock_volume_mm3"]) for row in catalog]
        refs[family] = {"length": float(np.median([row["length_mm"] for row in catalog])),
                        **{key: float(np.median([v[key] for v in values])) or 1.0 for key in values[0]}}
    return refs


def job_minutes(row, operations, grade, refs, rng):
    """[(setup min / batch, run min / part)] of one design in one material on its family's route operations."""
    ref = refs[row["family"]]
    found = drivers(row, row["stock_volume_mm3"])
    factor = MACHINING_FACTOR.get((grade or "").upper(), 1.0)
    size = row["length_mm"] / ref["length"]
    minutes = []
    for op in operations:
        kind = driver_kind(op.get("operation"))
        shape = found[kind] / ref[kind] if ref[kind] else 1.0
        run = float(op["run_min_per_part"]) * (RUN_FIXED + (1 - RUN_FIXED) * shape) * factor \
            * rng.lognormal(0.0, RUN_NOISE)
        setup = float(op["setup_min_per_batch"]) * (SETUP_FIXED + (1 - SETUP_FIXED) * size) \
            * rng.lognormal(0.0, SETUP_NOISE)
        minutes.append((setup, run))
    return minutes


def machining_cost(operations, minutes, batch_qty):
    """The simulated job's machining cost per part (INR) for a batch."""
    return sum((setup / batch_qty + run) * float(op["hourly_rate_inr"]) / 60.0
               for op, (setup, run) in zip(operations, minutes))
