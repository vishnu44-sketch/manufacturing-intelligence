"""28-Dec (owner: "I am not able to understand what it is"): the plain names of the Part prices page (price_list.py).

plain(key) = (name, one short line) of a PriceListEntry by its key, machine(...) the same for a machine rate, or None:
the page then shows the stored name. The stored name and specification stay as they are - a price is found by them
(cost_prices.py) - and are under "Technical details". The use of a material is only what the CAD parts say
(cost_demo.py); a new size of a bearing, bolt, screw, motor, coupling or valve needs nothing here.
"""
import re

NAMES = {
    "carbon_vane": ("Carbon vane", "Sliding blade inside a vane pump"),
    "mech_seal": ("Shaft seal, for 20-40 mm shaft", "Stops liquid leaking along the shaft"),
    "oil_seal": ("Oil seal, for 28-40 mm shaft", "Keeps the oil in"),
    "nameplate": ("Nameplate", "Metal plate with the pump's details"),
    "fc200_casting": ("Grey cast iron (FC200)", "Casings and rotors"),
    "adc12_die_casting": ("Aluminium, die cast (ADC12)", "Casings, rotors and covers"),
    "adc12_ingot": ("Aluminium ingot (ADC12)", "The raw metal, before it is cast"),
    "en8_bar": ("Steel bar (EN8)", "Shafts"),
    "spcc_sheet": ("Steel sheet (SPCC)", "Rotors"),
    "sus304_bar": ("Stainless steel bar (SUS304)", ""),
    "sus304_plate": ("Stainless steel plate (SUS304)", ""),
    "sus304_casting": ("Stainless steel casting (SUS304)", "Covers"),
    "rate_bandsaw": ("Cutting the bar (saw)", ""),
    "rate_cnc_turning": ("Turning (CNC lathe)", ""),
    "rate_cyl_grinding": ("Grinding", ""),
    "rate_drilling": ("Drilling", ""),
    "rate_hbm": ("Boring", ""),
    "rate_vmc": ("Milling (CNC)", ""),
}
VALVE_INCHES = {"15": "1/2", "20": "3/4", "25": "1"}
MOTOR_TURNS = {"2": "About 2,900 turns a minute", "4": "About 1,450 turns a minute"}       # at 50 Hz
FAMILIES = {"casing": "For casings", "shaft": "For shafts", "rotor / cover plate": "For rotors and covers"}


def _kw(text):
    return text.replace("k", ".")


PATTERNS = [(re.compile(pattern), make) for pattern, make in (
    (r"bearing_(\w+)", lambda m: (f"Ball bearing {m[1]}", "Lets the shaft turn smoothly")),
    (r"coupling_(\d+(?:k\d+)?)", lambda m: (f"Shaft coupling, for {_kw(m[1])} kW motor", "Joins the motor to the pump")),
    (r"hex_m(\d+)x(\d+)", lambda m: (f"Bolt M{m[1]} x {m[2]} mm", "Hexagon head")),
    (r"shcs_m(\d+)x(\d+)", lambda m: (f"Screw M{m[1]} x {m[2]} mm", "Allen key head")),
    (r"motor_(\d+(?:k\d+)?)_(\d)p", lambda m: (f"Electric motor {_kw(m[1])} kW, {m[2]}-pole", MOTOR_TURNS.get(m[2], ""))),
    (r"relief_valve_(\d+)mm", lambda m: (
        f"Pressure relief valve, {VALVE_INCHES[m[1]]} inch" if m[1] in VALVE_INCHES else f"Pressure relief valve, {m[1]} mm",
        "Opens when the pressure is too high")))]


def plain(key):
    if key in NAMES:
        return NAMES[key]
    return next((make(match) for pattern, make in PATTERNS if (match := pattern.fullmatch(key or ""))), None)


def machine(operation, rate_key, family):
    """An operation by the kind of its machine (its rate_* key) and the parts its route is for."""
    name = plain(rate_key)[0] if plain(rate_key) else operation
    if re.search(r"\btapping\b", operation, re.I):
        name = f"{name} and cutting threads"
    return name, FAMILIES.get((family or "").lower(), "")
