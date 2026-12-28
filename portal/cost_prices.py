"""23-Dec: market prices for the Cost Estimator (owner: "it should be a price people can trust").

The prices are DATA: portal/market_prices.json, one list of entries read from the web on one day, each with low / typical /
high, specification, unit, GST, confidence, how it was chosen and its sources (title, link, price, note, read on).
Nothing here fetches a price. To refresh them: replace that file (same shape and kind of keys), then run
seed_cost_demo (the material prices go into MaterialRate). check() says what is wrong with a file.

What an entry is comes from its key, so a new size only needs its entry:
  <grade>_<form>  a material per kg: fc200_casting, adc12_die_casting, sus304_bar, sus304_plate, spcc_sheet
  bearing_6206 · motor_7k5_4p · coupling_7k5 · hex_m12x40 · shcs_m10x30 · relief_valve_20mm · oil_seal · mech_seal ·
  carbon_vane · nameplate;  rate_* (machine hours) are kept for reference only: the rates stay the company's own.

Which price a part gets: the size is read from its name, its item's text and its measured shape. The typical price is used
as it is. An exact match of a well-sourced entry is a "Market price"; a weak entry, another size or form, or a size that is
not known is an "Estimate, to be confirmed", and the note says what was used. No close size: no market price.

info() = the price as the page shows it: {"kind", "label", "inr", "notes": [str], "name", "specification", "unit", "low",
  "high", "quantity", "gst", "price_date", "read_on", "basis", "sources": [{"title", "url", "price", "note"}]}
kinds: market, estimate, own (typed; 28-Dec: a price only tried has the label TRIAL_LABEL), ours (the company's rate), company (a rate entered for real), recorded (the item's).
"""
import datetime
import json
import re
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("market_prices.json")
LABELS = {"market": "Market price", "estimate": "Estimate, to be confirmed", "own": "Your price",
          "ours": "Our rate, to be confirmed", "company": "Company rate", "recorded": "Recorded price"}
TRIAL_LABEL = "Trial price"             # an "own" price that is tried and never kept (cost_pump.trial)
GOOD = ("high", "medium")               # a "low" one is an estimate; anything else has no usable price
SOURCE_KEYS = ("title", "url", "price", "note")
DETAIL_KEYS = ("name", "specification", "unit", "low", "high", "quantity", "price_date", "read_on", "basis")

MATERIAL_KEY = re.compile(r"([a-z]+\d*)_(casting|die_casting|bar|plate|sheet)")
FORMS = {"casting": "casting", "die_casting": "casting", "bar": "bar", "plate": "plate", "sheet": "plate"}
FORM_WORDS = {"casting": "casting", "bar": "bar", "plate": "sheet / plate"}
DEFAULT_FORMS = ("casting", "bar", "plate")     # a part whose stock form is not known: most pump parts are cast

# bore, outside diameter, width (mm) of the deep-groove ball bearings (ISO 15) a pump of this size has
BEARINGS = {"6203": (17, 40, 12), "6204": (20, 47, 14), "6205": (25, 52, 15), "6206": (30, 62, 16), "6207": (35, 72, 17),
            "6208": (40, 80, 18), "6303": (17, 47, 14), "6304": (20, 52, 15), "6305": (25, 62, 17), "6306": (30, 72, 19),
            "6307": (35, 80, 21), "6308": (40, 90, 23)}
HEX_HEAD = {6: 4.0, 8: 5.3, 10: 6.4, 12: 7.5, 16: 10.0}      # head height by thread (ISO 4017); a cap screw's = its thread


# ---------- the file ----------

def check(entries):
    """What is wrong with a price list, in words ([] = nothing)."""
    wrong, seen = [], set()

    def day(text):
        try:
            return bool(datetime.date.fromisoformat(text))
        except (TypeError, ValueError):
            return False
    if not isinstance(entries, list) or not entries:
        return ["the price list is empty"]
    for entry in entries:
        key = entry.get("key") or "?"
        if key == "?" or key in seen:
            wrong.append(f"{key}: a key is missing or there twice")
        seen.add(key)
        if not entry.get("name") or not entry.get("unit") or not day(entry.get("read_on")):
            wrong.append(f"{key}: name, unit or read-on date is missing")
        sources = entry.get("sources") or []
        if not sources or any(not s.get("title") or not re.match(r"https?://\S+$", s.get("url") or "")
                              or not day(s.get("read_on")) for s in sources):
            wrong.append(f"{key}: every price needs a source with a title, a web link and the day it was read")
        prices = [entry.get(k) for k in ("low", "typical", "high")]
        if entry.get("confidence") in (*GOOD, "low"):
            if not all(isinstance(p, (int, float)) and p > 0 for p in prices) or not prices[0] <= prices[1] <= prices[2]:
                wrong.append(f"{key}: low, typical and high must be numbers in this order")
        elif prices != [None] * 3:
            wrong.append(f"{key}: a price without a known confidence")
    return wrong


@lru_cache(maxsize=1)
def entries():
    """{key: entry} of the prices that can be used."""
    found = json.loads(FILE.read_text(encoding="utf-8"))
    return {entry["key"]: entry for entry in found if entry.get("typical") is not None}


def read_on():
    """The newest day a price of the file was read (ISO)."""
    return max((entry["read_on"] for entry in entries().values()), default=None)


def info(kind, inr, notes=(), entry=None):
    entry = entry or {}
    gst = {True: "Includes GST", False: "Before GST"}.get(entry.get("gst_included"), "GST not stated by every source")
    return {"kind": kind, "label": LABELS[kind], "inr": inr, "notes": [note for note in notes if note],
            **{key: entry.get(key) for key in DETAIL_KEYS}, "gst": gst if entry else None,
            "sources": [{key: s.get(key) or "" for key in SOURCE_KEYS} for s in entry.get("sources") or []]}


def from_entry(entry, notes=(), exact=True):
    good = exact and entry["confidence"] in GOOD
    return info("market" if good else "estimate", entry["typical"], notes, entry)


# ---------- materials ----------

def stock_form(*texts):
    """'casting' | 'bar' | 'plate' | '' as a stock form or a name says it ("Cover plate" is a part, not a form)."""
    for text in texts:
        text = str(text or "").lower()
        if re.search(r"\bcast(ing)?\b", text):
            return "casting"
        if re.search(r"\b(bar|rod)\b", text):
            return "bar"
        if re.search(r"\bsheet\b|\bplate (blank|stock)\b|\bcoil\b", text):
            return "plate"
    return ""


def materials():
    """[(GRADE, form, entry)] of the material prices per kg."""
    found = []
    for key, entry in entries().items():
        match = MATERIAL_KEY.fullmatch(key)
        if match and entry["unit"] == "INR/kg":
            found.append((match.group(1).upper(), FORMS[match.group(2)], entry))
    return found


def source_text(entry):
    """The short source of a material price for MaterialRate.source (200 letters)."""
    more = len(entry["sources"]) - 1
    return f"Market price: {entry['sources'][0]['title']}"[:170] + (f" and {more} more" if more else "")


class Rates(dict):
    """{GRADE: MaterialRate}: the rate of each grade when a part's stock form is not known, and pick() for a known one.
    A rate entered for real (simulated=False) always wins over a seeded one; then the newest date counts."""

    def __init__(self, rows):
        super().__init__()
        self.by_form = {}
        for row in sorted(rows, key=lambda r: (not r.simulated, r.rate_date), reverse=True):
            self.by_form.setdefault(row.grade.upper(), {}).setdefault(row.form, row)
        for grade in self.by_form:
            self[grade] = self.pick(grade, "")[0]

    def pick(self, grade, form):
        """(the MaterialRate for a grade in a stock form, its form is the asked one); (None, False) without a rate."""
        forms = self.by_form.get((grade or "").upper(), {})
        real = {key: row for key, row in forms.items() if not row.simulated}
        market = {key: row for key, row in forms.items() if row.simulated and key}
        for rows, keys in ((real, (form, "")), (market, (form,)), (real, DEFAULT_FORMS), (market, DEFAULT_FORMS)):
            for key in keys:
                if key in rows:
                    return rows[key], bool(form) and key in (form, "")
        return forms.get(""), bool(form) and "" in forms

    def price(self, grade, form, thickness=None):
        """info() of the rate a grade has in a stock form. thickness = (recorded sheet, this part) in mm when a part
        recorded as sheet is clearly thicker than that sheet."""
        rate, exact = self.pick(grade, form)
        if rate is None:
            return None
        entry = next((e for g, f, e in materials() if (g, f) == (rate.grade.upper(), rate.form)
                      and e["typical"] == rate.inr_per_kg and rate.source.startswith("Market price")), None)
        if entry is None:
            details = {"name": rate.description, "unit": "INR/kg", "read_on": rate.rate_date.isoformat(), "sources": []}
            return {**info("ours" if rate.simulated else "company", rate.inr_per_kg, (), details), "gst": None}
        used = FORM_WORDS[rate.form]
        notes = []
        if not form:
            notes.append(f"stock form not stated: {used} price used")
        elif not exact:
            notes.append(f"no price for {rate.grade} {FORM_WORDS[form]}: {used} price used")
        elif thickness:
            notes.append(f"recorded as {thickness[0]:g} mm sheet, this part is {thickness[1]:g} mm thick")
        return from_entry(entry, notes, exact=not notes)


def sheet_thickness(form_text, geometry):
    """(recorded sheet, this part) in mm when a part recorded as cut from sheet is clearly thicker than it, else None."""
    if stock_form(form_text) != "plate":
        return None
    sizes = re.findall(r"\d+(?:\.\d+)?", form_text or "")
    part = min((geometry or {}).get(key) or 0 for key in ("length_mm", "width_mm", "height_mm"))
    return (float(sizes[-1]), round(part, 1)) if sizes and part > 1.5 * float(sizes[-1]) else None


# ---------- bought parts ----------

def _sizes(geometry):
    """The box of a part, smallest side first, or None."""
    sides = [(geometry or {}).get(key) for key in ("length_mm", "width_mm", "height_mm")]
    return sorted(float(side) for side in sides) if all(sides) else None


def motor_kw(*texts):
    """The power of an electric motor named in a text or in its item code (PP-MOT-0750 = 7.5 kW), or None."""
    text = " ".join(str(t or "") for t in texts)
    if not re.search(r"\b(electric|induction) motor\b|\bMOT-\d{4}\b", text, re.I):
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*kW\b", text, re.I)
    if match:
        return float(match.group(1))
    match = re.search(r"\bMOT-(\d{4})\b", text, re.I)
    return int(match.group(1)) / 100 if match else None


def motor_poles(text):
    """The number of poles a text says, or None (a STEP file never says it)."""
    match = re.search(r"\b(\d)[ -]?poles?\b", text or "", re.I)
    return int(match.group(1)) if match else None


def _motor_entry(kw, poles):
    return entries().get(f"motor_{kw:g}_{poles}p".replace(".", "k"))


def _motor(text, sizes, kw):
    kw, poles = motor_kw(text), motor_poles(text)
    entry = kw and _motor_entry(kw, poles or 4)
    return from_entry(entry, [] if poles else ["4-pole assumed"]) if entry else None


def pole_prices(*texts):
    """{"2": info, "4": info} for a motor whose records do not say its poles and that has a price for both, else None:
    the person may choose."""
    text = " ".join(str(t or "") for t in texts)
    kw = motor_kw(text)
    found = {poles: kw and _motor_entry(kw, poles) for poles in (2, 4)}
    if motor_poles(text) or not all(found.values()):
        return None
    return {str(poles): from_entry(entry, [f"{poles}-pole, as chosen"]) for poles, entry in found.items()}


def _bearing(text, sizes, kw):
    match = re.search(r"\b(6[0-4]\d{2})(?!\d)", text)
    measured = next((name for name, (_, outer, width) in BEARINGS.items() if sizes and
                     all(abs(a - b) <= 0.3 for a, b in zip(sizes, (width, outer, outer)))), None)
    number = measured or (match.group(1) if match else None)        # one item code covers several sizes: the body counts
    if number is None:
        return None
    entry = entries().get(f"bearing_{number}")
    if entry:
        return from_entry(entry)
    listed = [key[8:] for key in entries() if key.startswith("bearing_") and key[8:] in BEARINGS]
    if number not in BEARINGS or not listed:
        return None
    bore = BEARINGS[number][0]
    near = min(listed, key=lambda n: (abs(BEARINGS[n][0] - bore), n[:2] != number[:2], -BEARINGS[n][0]))
    if abs(BEARINGS[near][0] - bore) > 5:
        return None
    return from_entry(entries()[f"bearing_{near}"], [f"nearest size: {near} (this one is {number})"], exact=False)


def _screw(text, sizes, kw):
    thread = re.search(r"\bM(\d{1,2})(?:\s*[xX×]\s*(\d{1,3}))?(?!\d)", text)
    if not thread or re.search(r"\b(grub|set|stud|nut|washer|countersunk|csk|pan|machine|tapping)\b", text, re.I):
        return None
    kind = "hex" if re.search(r"\b(hex|bolt)", text, re.I) and not re.search(r"\bsocket\b", text, re.I) else "shcs"
    size = int(thread.group(1))
    length = int(thread.group(2)) if thread.group(2) else None
    if length is None and sizes:       # the box holds the head too
        length = round(sizes[2] - (HEX_HEAD.get(size, 0.65 * size) if kind == "hex" else size))
    listed = {int(key.rsplit("x", 1)[1]): entry for key, entry in entries().items() if key.startswith(f"{kind}_m{size}x")}
    if not listed:
        return None
    if length in listed:
        return from_entry(listed[length])
    near = min(listed, key=lambda n: (abs(n - (length or 0)), -n))
    if length and max(near, length) > 2 * min(near, length):
        return None
    return from_entry(listed[near], [f"nearest size: M{size} x {near}" + (f" (this one is {length} mm long)" if length else
                                     " (length not known)")], exact=False)


def _coupling(text, sizes, kw):
    match = re.search(r"(\d+(?:\.\d+)?)\s*kW\b", text, re.I)
    kw = float(match.group(1)) if match else kw
    if kw is None or re.search(r"\bspacer\b", text, re.I):
        return None
    listed = {float(key[9:].replace("k", ".")): entry for key, entry in entries().items() if key.startswith("coupling_")}
    if kw in listed:
        return from_entry(listed[kw])
    bigger = [power for power in listed if power > kw]     # a coupling must carry the motor: never a smaller one
    if not bigger:
        return None
    return from_entry(listed[min(bigger)], [f"nearest size: for {min(bigger):g} kW (the motor is {kw:g} kW)"], exact=False)


def _valve(text, sizes, kw):
    listed = {int(re.search(r"\d+", key).group()): entry for key, entry in entries().items() if key.startswith("relief_valve_")}
    inches = {"1/2": 15, "3/4": 20, "1": 25}
    match = re.search(r"\b(?:DN\s*)?(\d{2})\s*mm\b|\bDN\s*(\d{2})\b", text, re.I)
    inch = re.search(r"(?<![\d/])(1/2|3/4|1)\s*(?:\"|inch\b|in\b)|\bG\s*(1/2|3/4|1)(?![\d/])", text, re.I)
    size = int(match.group(1) or match.group(2)) if match else inches[inch.group(1) or inch.group(2)] if inch else None
    if size in listed:
        return from_entry(listed[size])
    if size is not None or 20 not in listed:
        return None
    if sizes:       # the hexagon it is screwed in with: about 27 mm for 1/2 inch, 32-36 for 3/4 inch, 41 for 1 inch
        side = sizes[0]
        size = next((size for size, low, high in ((15, 24, 30), (20, 30, 38), (25, 38, 46)) if low <= side < high), None)
        inch = {number: text for text, number in inches.items()}
        return from_entry(listed[size], [f"{inch[size]} inch, read from its {side:g} mm hexagon"], exact=False) \
            if size in listed else None
    return from_entry(listed[20], ["size not stated: 3/4 inch price used"], exact=False)


def _seal(text, sizes, kw):
    if re.search(r"\b(oil|lip|rotary shaft) seal\b", text, re.I):
        entry, shaft = entries().get("oil_seal"), re.search(r"\b(\d{2})\s*[xX×]\s*\d{2,3}\s*[xX×]", text)
        known = bool(shaft) and 28 <= int(shaft.group(1)) <= 40
        return entry and from_entry(entry, [] if known else ["priced for a 28-40 mm shaft"], exact=known)
    shaft = re.search(r"\b(\d+)\s*mm\b", text, re.I)
    if shaft and not 20 <= int(shaft.group(1)) <= 40:
        return None
    entry = entries().get("mech_seal")
    stated = re.search(r"\bmechanical\b", text, re.I)
    return entry and from_entry(entry, [] if stated else ["seal type not stated: mechanical seal price used"])


def _plain(key):
    return lambda text, sizes, kw: entries().get(key) and from_entry(entries()[key])


KINDS = [(re.compile(words, re.I), find) for words, find in (
    (r"\b(electric|induction) motor\b|\bMOT-\d{4}\b", _motor), (r"\bbearing\b", _bearing),
    (r"\b(screw|bolt)\b", _screw), (r"\b(shaft|jaw|spider|flexible) coupling\b", _coupling),
    (r"\brelief valve\b", _valve), (r"\b(shaft|mechanical|oil|lip) seal\b|\bseal kit\b", _seal),
    (r"\bcarbon vane\b", _plain("carbon_vane")), (r"\bname ?plate\b", _plain("nameplate")))]


def bought(name, item_name="", item_code="", geometry=None, pump_kw=None):
    """info() of a bought part's market price or estimate, or None. The part's own name counts before its item's; the
    size comes from the names, else from its measured shape. pump_kw = the power of the motor in the same pump."""
    sizes, code = _sizes(geometry), str(item_code or "").replace("_", "-")
    own = str(name or "").replace("_", " ")
    for text in (own, f"{own} {item_name or ''} {code}"):
        for words, find in KINDS:
            if words.search(text):
                found = find(f"{own} {item_name or ''} {code}" if find in (_motor, _coupling, _valve) else text, sizes, pump_kw)
                if found:
                    return found
                break
    return None


def summary(prices):
    """{"read_on", "market", "estimate", "own", "company", "ours", "recorded"}: how many parts have which kind of price."""
    counts = {kind: sum(1 for price in prices if price and price["kind"] == kind) for kind in LABELS}
    days = [price["read_on"] for price in prices if price and price["kind"] in ("market", "estimate")]
    return {"read_on": max(days) if days else None, **counts}
