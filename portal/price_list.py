"""28-Dec: the Part prices page (staff): every price the Cost Estimator uses, in one list, all from the app's database.

One row per price a cost uses, never two for one thing:
  bought         a bought part: PriceListEntry (cost_prices.bought finds it by name and size)
  material_rate  a material per kg in one stock form: the MaterialRate the cost takes (cost_prices.Rates). The market
                 reading of the same material (PriceListEntry <grade>_<form>) is shown inside this row
  machine_rate   a machine rate per hour: CostOperation, with the market rate (PriceListEntry rate_*) inside for comparison
  material       a market material price without a MaterialRate: no cost uses it, so the page leaves it out (listing())
plain_name, plain_note = what the page shows (price_names.py); name, specification = the stored ones, its technical details.
price = what the cost uses; market_price, low, high and sources = the market reading, which a change never touches.

status: market (still the price read from good sources) | confirmed (staff said so, or a rate entered for real) | to_confirm.
A material rate that staff change or confirm becomes one entered for real (simulated=False, "Company rate" on the pump
pages); back at the market price and not confirmed it is the market's again. save() locks the row, compares updated_at,
changes it and writes its PriceChange in one transaction; a value that is the same as now writes nothing.

listing(q, group) = {"groups": [{"key", "name", "count"}], "rows": [row], "counts": {"all", "market", "confirmed", "to_confirm"}}
detail(group, id) = {"row", "history": [{"id", "changed_at", "by", "old_price", "new_price", "old_status", "old_status_name",
  "new_status", "new_status_name", "note"}]}
row = {"id", "group", "plain_name", "plain_note", "name", "specification", "unit", "price", "market_price", "low", "high", "status", "status_name",
  "price_date", "read_on", "source" (of the price in use) | null, "sources", "hint", "note", "updated_by", "updated_at",
  "changed", "used_in": parts of all saved pumps costed with this price now | null (not known)}
"""
import re
from collections import Counter
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import cost_prices, cost_pump, price_names
from .cost_api import _current_rates, _positive_number, _shown
from .models import CostOperation, CostPump, CostRoute, MaterialRate, PriceChange, PriceListEntry

GROUPS = {"bought": "Parts we buy", "material_rate": "Materials (per kg)", "machine_rate": "Machine work (per hour)",
          "material": "Other prices"}
SHOWN = [key for key in GROUPS if key != "material"]        # the groups on the page: no cost uses the last one
STATUSES = {"market": "Market price", "confirmed": "Confirmed price", "to_confirm": "To be confirmed"}
CHANGE_KIND = {"bought": PriceChange.ENTRY, "material": PriceChange.ENTRY, "material_rate": PriceChange.MATERIAL_RATE,
               "machine_rate": PriceChange.MACHINE_RATE}
TOP_PRICE, TOP_RATE = cost_pump.MAX_PRICE, 1_000_000        # INR a piece; INR per kg / per hour
HISTORY = 100
COMPARE = "The cost uses this price. The one found on the web, below, is only for comparison."
NOT_USED = "For comparison only: no cost uses this price."
RATE_SOURCE = "Price list, set by the company"
RATE_SOURCE_CONFIRMED = "Price list, confirmed by the company"
# the market rate per hour an operation is compared with
MACHINES = [(re.compile(words, re.I), key) for words, key in (
    (r"\bgrinding\b", "rate_cyl_grinding"), (r"\bsawing\b", "rate_bandsaw"), (r"\bboring\b", "rate_hbm"),
    (r"\bdrilling\b", "rate_drilling"), (r"\bmilling\b", "rate_vmc"), (r"\bturning\b", "rate_cnc_turning"))]


class BadRequest(ValueError):
    pass


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    pass


# ---------- the rows ----------

def _number(value):
    return None if value is None else round(float(value), 2)


def _changes():
    """{(kind, row id): its PriceChanges, oldest first}."""
    found = {}
    for change in PriceChange.objects.order_by("changed_at", "pk"):
        found.setdefault((change.kind, change.row_id), []).append(change)
    return found


def _material_entries(entries):
    """{(GRADE, form): PriceListEntry} of the market prices per kg that can price a stock form."""
    found = {}
    for entry in entries:
        match = cost_prices.MATERIAL_KEY.fullmatch(entry.key)
        if match and entry.unit == "INR/kg" and entry.price is not None:
            found[match.group(1).upper(), cost_prices.FORMS[match.group(2)]] = entry
    return found


def _rates_used(rates):
    """The MaterialRates a cost can take now: an older rate that is only history is not one."""
    picked = (rates.pick(grade, form)[0] for grade in rates for form in ("", *cost_prices.DEFAULT_FORMS))
    return {rate.pk: rate for rate in picked if rate}.values()


def _status(price, entry, confirmed):
    """confirmed, else market while it is the price read from good sources, else to_confirm."""
    if confirmed:
        return "confirmed"
    read = entry and entry.confidence in cost_prices.GOOD and price == _number(entry.market_price)
    return "market" if read else "to_confirm"


def _row(group, pk, name, specification, unit, price, entry, status, changes, day=None, plain=None):
    """entry = its market reading or None; plain = its plain name and line; day = the date of a price that is not the market's (ISO)."""
    market = _number(entry.market_price) if entry else None
    from_market = group != "machine_rate" and price == market
    first = market if group != "machine_rate" and market is not None else changes[0].old_price if changes else price
    last = changes[-1] if changes else None
    dates = [change.changed_at for change in changes if change.old_price != change.new_price]
    sources = [{key: s.get(key) or "" for key in cost_prices.SOURCE_KEYS} for s in entry.sources] if market else []
    hint = NOT_USED if group == "material" else COMPARE if market is not None and not from_market else ""
    plain = plain or (name, "")
    return {"id": pk, "group": group, "plain_name": plain[0], "plain_note": plain[1], "name": name, "specification": specification, "unit": unit, "price": price,
            "market_price": market, "low": _number(entry.low) if entry else None,
            "high": _number(entry.high) if entry else None, "status": status, "status_name": STATUSES[status],
            "price_date": entry.price_date if from_market else
            timezone.localtime(dates[-1]).date().isoformat() if dates else day,
            "read_on": entry.read_on.isoformat() if market is not None else None,
            "source": {key: sources[0][key] for key in ("title", "url")} if from_market and sources else None,
            "sources": sources, "hint": hint, "note": last.note if last else "",
            "updated_by": last.changed_by_name if last else "",
            "updated_at": timezone.localtime(last.changed_at).isoformat() if last else None,
            "changed": price != _number(first), "used_in": None}


def _by_size(name):
    """A name to sort by, its numbers as numbers: M6 before M10, 1/2 inch before 1 inch."""
    name = re.sub(r"(\d+)/(\d+)", lambda m: str(int(m[1]) / int(m[2])), name)
    return [float(part) if at % 2 else part for at, part in enumerate(re.split(r"(\d+(?:\.\d+)?)", name))]


def _rows():
    """Every row, in the order of the page."""
    entries, changes = list(PriceListEntry.objects.all()), _changes()
    by_key = {entry.key: entry for entry in entries}
    of_material, rates = _material_entries(entries), _rates_used(_current_rates())
    rated = {(rate.grade.upper(), rate.form) for rate in rates}
    inside = {entry.pk for pair, entry in of_material.items() if pair in rated}
    rows = []
    for entry in entries:
        if entry.kind == PriceListEntry.MACHINE or entry.price is None or entry.pk in inside:
            continue
        price = _number(entry.price)
        rows.append(_row("bought" if entry.kind == PriceListEntry.BOUGHT else "material", entry.pk, entry.name,
                         entry.specification, entry.unit, price, entry,
                         _status(price, entry, entry.status == PriceListEntry.CONFIRMED),
                         changes.get((PriceChange.ENTRY, entry.pk), []), plain=price_names.plain(entry.key)))
    for rate in rates:
        entry, price = of_material.get((rate.grade.upper(), rate.form)), _number(rate.inr_per_kg)
        made = changes.get((PriceChange.MATERIAL_RATE, rate.pk), [])
        confirmed = made[-1].new_status == "confirmed" if made else not rate.simulated
        form = cost_prices.FORM_WORDS.get(rate.form, "any stock form")
        rows.append(_row("material_rate", rate.pk, entry.name if entry else f"{_shown(rate.description) or rate.grade}, {form}",
                         entry.specification if entry else rate.grade, "INR/kg", price, entry,
                         _status(price, entry, confirmed), made, rate.rate_date.isoformat(),
                         price_names.plain(entry.key) if entry else None))
    for op in CostOperation.objects.select_related("route"):
        made = changes.get((PriceChange.MACHINE_RATE, op.pk), [])
        confirmed = bool(made) and made[-1].new_status == "confirmed"
        key = next((key for words, key in MACHINES if words.search(op.operation)), None)
        entry = by_key.get(key)
        rows.append(_row("machine_rate", op.pk, op.operation, " \u00b7 ".join(x for x in (op.work_centre, _shown(op.route.name)) if x),
                         "INR/hour", _number(op.hourly_rate_inr), entry, _status(None, None, confirmed), made,
                         plain=price_names.machine(op.operation, key, op.route.part_family)))
    order = list(GROUPS)
    return sorted(rows, key=lambda row: (order.index(row["group"]), _by_size(row["plain_name"]), row["plain_note"], row["id"]))


# ---------- where a price is used ----------

def _usage():
    """({(group, id): parts of the saved pumps costed with it now}, the bought items could be read). A part with a price
    typed for its pump uses none; the choice is the one of cost_pump.part_row()."""
    ids = {entry.name: entry.pk for entry in PriceListEntry.objects.filter(kind=PriceListEntry.BOUGHT)}
    rates, cad = _current_rates(), cost_pump._cad_parts()
    known = cost_pump.items(cad)
    operations = {route.pk: [op.pk for op in route.operations.all()]
                  for route in CostRoute.objects.prefetch_related("operations")}
    used = Counter()
    for pump in CostPump.objects.prefetch_related("parts"):
        motor_kw = cost_pump.motor_power(pump, known)
        for row in pump.parts.all():
            item, part = known.get(row.item_code.upper()) or {}, cad.get(row.item_code.upper())
            if row.make_or_buy == "buy" and row.unit_price is None:
                price = cost_prices.bought(row.name, item.get("name"), item.get("code"), row.geometry, motor_kw)
                poles = cost_pump.motor_prices(row, item) if row.motor_poles else None
                price = poles[str(row.motor_poles)] if poles else price
                if price:
                    used["bought", ids.get(price["name"])] += 1
            elif row.make_or_buy == "make":
                form = cost_prices.stock_form(part.stock_form if part else "") or cost_prices.stock_form(row.name)
                rate = rates.pick(row.material_grade or (part.material_grade if part else ""), form)[0]
                if rate and row.own_rate_inr_kg is None:
                    used["material_rate", rate.pk] += 1
                for op in operations.get(row.route_id or (part.route_id if part else None), []):
                    used["machine_rate", op] += 1
    return used, bool(cost_pump._purchased())


def _with_usage(rows):
    used, items_read = _usage()
    for row in rows:        # without the bought items a part's size may not be known: say so, not a wrong number
        row["used_in"] = used[row["group"], row["id"]] if items_read or row["group"] != "bought" else None
    return rows


# ---------- the replies ----------

def listing(q="", group=""):
    if group and group not in SHOWN:
        raise BadRequest("No such group of prices.")
    words = q.lower().split()
    rows = [row for row in _rows() if row["group"] in SHOWN and all(word in " ".join(
        row[key] for key in ("plain_name", "plain_note", "name", "specification")).lower() for word in words)]
    per_group = Counter(row["group"] for row in rows)
    rows = _with_usage([row for row in rows if group in ("", row["group"])])
    counts = Counter(row["status"] for row in rows)
    return {"groups": [{"key": key, "name": GROUPS[key], "count": per_group[key]} for key in SHOWN],
            "rows": rows, "counts": {"all": len(rows), **{status: counts[status] for status in STATUSES}}}


def _find(group, pk):
    row = next((row for row in _rows() if (row["group"], row["id"]) == (group, pk)), None)
    if row is None:
        raise NotFound("No such price.")
    return row


def detail(group, pk):
    [row] = _with_usage([_find(group, pk)])
    history = PriceChange.objects.filter(kind=CHANGE_KIND[group], row_id=pk)[:HISTORY]
    return {"row": row, "history": [{
        "id": change.pk, "changed_at": timezone.localtime(change.changed_at).isoformat(), "by": change.changed_by_name,
        "old_price": _number(change.old_price), "new_price": _number(change.new_price),
        "old_status": change.old_status, "old_status_name": STATUSES[change.old_status],
        "new_status": change.new_status, "new_status_name": STATUSES[change.new_status], "note": change.note}
        for change in history]}


# ---------- a change ----------

def _posted(group, data):
    """(price or None, confirmed or None, note or None, updated_at or None) of the posted body; BadRequest for a wrong one."""
    if "updated_at" not in data:
        raise BadRequest("Send updated_at as it was read.")
    if not any(key in data for key in ("price", "confirmed", "note")):
        raise BadRequest("Send a price, a confirmation or a note.")
    price = None
    if "price" in data:
        top = TOP_PRICE if group == "bought" else TOP_RATE
        try:
            price = _positive_number(data["price"], "The price", allow_none=False)
        except OverflowError:       # a whole number of hundreds of digits
            raise BadRequest("The price is too large.") from None
        except ValueError as exc:
            raise BadRequest(str(exc)) from None
        price = round(price, 2)
        if not 0.01 <= price <= top:
            raise BadRequest(f"The price must be above 0 and at most {top:,}.")
    confirmed, note, seen = data.get("confirmed"), data.get("note"), data["updated_at"]
    if "confirmed" in data and not isinstance(confirmed, bool):
        raise BadRequest("confirmed must be true or false.")
    if "note" in data:
        if not isinstance(note, str):
            raise BadRequest("The note must be text.")
        note = cost_pump.clean_text(note, len(note))
        if len(note) > PriceChange.MAX_NOTE_CHARS:
            raise BadRequest(f"The note can have at most {PriceChange.MAX_NOTE_CHARS} characters.")
    if seen is not None:
        try:
            seen = parse_datetime(seen) if isinstance(seen, str) else None
        except ValueError:
            seen = None
        if seen is None or timezone.is_naive(seen):
            raise BadRequest("updated_at must be the time that was read, or null.")
    return price, confirmed, note, seen


def _set_rate(rate, price, status, entry):
    """A MaterialRate staff changed or confirmed is one entered for real; at the market price again it is the market's."""
    day = timezone.localdate() if price != _number(rate.inr_per_kg) else rate.rate_date
    rate.inr_per_kg, rate.simulated = price, status == "market"
    rate.source = RATE_SOURCE_CONFIRMED if status == "confirmed" else RATE_SOURCE
    if status == "market":
        rate.source, day = cost_prices.source_text({"sources": entry.sources}), entry.read_on
    taken = MaterialRate.objects.filter(grade=rate.grade, form=rate.form, rate_date=day).exclude(pk=rate.pk).exists()
    if not taken:       # one rate per grade, form and day
        rate.rate_date = day
    rate.save()


def save(user, group, pk, data):
    """Changes the price, its confirmation and / or its note -> detail()."""
    if group not in GROUPS:
        raise NotFound("No such price.")
    price, confirmed, note, seen = _posted(group, data)
    model = {"material_rate": MaterialRate, "machine_rate": CostOperation}.get(group, PriceListEntry)
    with transaction.atomic():
        record = model.objects.select_for_update().filter(pk=pk).first()        # one change of a price at a time
        old = _find(group, pk)
        if (parse_datetime(old["updated_at"]) if old["updated_at"] else None) != seen:
            raise Conflict("Somebody else changed this price. Reload it and try again.")
        price = old["price"] if price is None else price
        if confirmed is None:       # another price is not the confirmed one
            confirmed = old["status"] == "confirmed" and price == old["price"]
        entry = record if model is PriceListEntry else None
        if group == "material_rate":
            entry = _material_entries(PriceListEntry.objects.all()).get((record.grade.upper(), record.form))
        status = _status(price, entry, confirmed)
        same = (price, status) == (old["price"], old["status"])
        if not same or note not in (None, old["note"]):
            now, name = timezone.now(), (user.get_full_name() or user.get_username())[:150]
            if model is PriceListEntry:
                record.price, record.updated_by, record.updated_by_name = Decimal(str(price)), user, name
                record.updated_at = now
                record.status = PriceListEntry.CONFIRMED if confirmed else PriceListEntry.MARKET
                record.save()
            elif group == "material_rate" and not same:
                _set_rate(record, price, status, entry)
            elif not same:
                record.hourly_rate_inr = price
                record.save(update_fields=["hourly_rate_inr"])
            PriceChange.objects.create(
                kind=CHANGE_KIND[group], row_id=pk, name=old["name"], old_price=Decimal(str(old["price"])),
                new_price=Decimal(str(price)), old_status=old["status"], new_status=status, note=note or "",
                changed_by=user, changed_by_name=name, changed_at=now)
    cost_prices.clear_cache()
    return detail(group, pk)
