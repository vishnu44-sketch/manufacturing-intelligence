"""The product-history fallback of the Product Lifecycle page v2 (22-Dec owner decision, lifecycle_v2.py).

A customer order line that is open and new (e.g. ordered two days before the data ends) has no production / shipment /
invoice / ticket / claim records yet, so every stage from Planning on would say "No verified data". The PRODUCT has
plenty of history, so such a stage shows the SAME product's history for that stage instead (its KPIs, chart and
statements, read with the product scope - lifecycle_v2._build at level "product"), with a note line saying so.

Rules:
- the line's OWN records come first: a stage whose decisive KPI has a value keeps the line's part untouched;
- only FALLBACK_STAGES (RFQ and Order always describe the line itself);
- the product has nothing either -> the line's own "No verified data - <reason>" part stays;
- a stage the open line has not reached is NOT "Act now" because of the product's history: its alert and signals are
  dropped (the product's alert is kept as fallback.product_alert), the status becomes "open" ("Not reached yet");
  only a real lateness rule raises an alert: the line's promised date is before the data date and the line has no
  delivery (act) / invoice (watch) record yet (basis real, from the real sales order line);
- the product history's evidence and signals never feed the line's decision summary.

part["fallback"] (also in the overview node and the stage reply, see the lifecycle_v2 docstring):
    {"level": "product", "product": "FG01484", "reason": the line's own missing reason, "note": the note line,
     "line_status": "Open", "ordered": "2026-10-29", "promised": "2026-10-31", "late": bool,
     "product_alert": the product history's alert | None}
Read-only, fixed SQL (the product scope's reads of lifecycle_v2_sql), no AI call; the product build is cached by
lifecycle_v2._build (clear_cache there).
"""
import copy
import logging

from . import lifecycle_v2 as v2
from .lifecycle import Unavailable

log = logging.getLogger(__name__)

FALLBACK_STAGES = ("costing", "procurement", "planning", "production", "shipment", "delivery", "invoice", "support",
                   "warranty")
LATE_LEVEL = {"delivery": "act", "invoice": "watch"}
LATE_WHAT = {"delivery": "delivered", "invoice": "invoiced"}
WHAT = {"costing": "cost", "procurement": "procurement", "planning": "planning", "production": "production",
        "shipment": "shipment", "delivery": "delivery", "invoice": "invoice", "support": "service ticket",
        "warranty": "warranty claim"}
OPEN = "Open"
STATUS_OPEN = "open"


def _day_text(value):
    day = v2._day(value)
    return f"{day.day} {day:%b %Y}" if day else None


def product_scope(sc):
    """The order line's scope one level up: its product, the same date range."""
    psc = {**sc, "level": "product", "line": None, "order_no": None, "serial": None, "lot": None,
           "keys": {"code": sc["keys"]["code"], "pid": sc["keys"]["pid"]}}
    psc["words"] = v2._words(psc)
    psc["title"] = v2._title(psc)
    psc["params"] = v2._params(psc)
    return psc


def _empty(part):
    head = part["kpis"][0] if part.get("kpis") else None
    return head is None or head["basis"] == "missing" or head["value"] is None


def _note(sc, key):
    ln, code = sc["line"], sc["product"]["code"]
    dates = ", ".join(x for x in (f"ordered {_day_text(ln.get('order_date'))}" if ln.get("order_date") else None,
                                  f"promised {_day_text(ln.get('promised_date'))}" if ln.get("promised_date") else None)
                      if x)
    if ln.get("status") == OPEN:
        return f"This order is open{f' ({dates})' if dates else ''} - showing {code}'s past orders."
    return f"This order line has no {WHAT[key]} records - showing {code}'s past orders."


def _late(sc, key, as_of):
    """The real lateness alert of an open line at delivery / invoice, or None."""
    ln = sc["line"]
    promised, end = v2._day(ln.get("promised_date")), v2._day(as_of)
    if key not in LATE_LEVEL or ln.get("status") != OPEN or not promised or not end or promised >= end:
        return None
    return v2._alert(LATE_LEVEL[key], f"Promised {_day_text(promised)} has passed - not {LATE_WHAT[key]} yet",
                     f"open order line, promised date before the data date ({_day_text(end)}), no "
                     f"{WHAT[key]} record", "real",
                     (end - promised).days, "days", f"Past promised date, not {LATE_WHAT[key]}")


def _own_reason(key, sc, own):
    head = own["kpis"][0] if own.get("kpis") else {}
    return (head.get("missing") or {}).get("reason") or f"No {WHAT[key]} records for {sc['words']}."


def decorate(key, sc, reason, prod, as_of):
    """The product's part for this stage, marked as the product history of the order line (prod is not changed)."""
    part = copy.deepcopy(prod)
    code = sc["product"]["code"]
    note = _note(sc, key)
    late = _late(sc, key, as_of)
    part["fallback"] = {"level": "product", "product": code, "reason": reason, "note": note, "line_status": sc["line"].get("status"),
                        "ordered": v2._iso(sc["line"].get("order_date")),
                        "promised": v2._iso(sc["line"].get("promised_date")), "late": bool(late),
                        "product_alert": prod.get("alert")}
    part["alert"] = late
    part["signals"], part["evidence"] = [], []
    part["notes"] = [note] + [n for n in part.get("notes", []) if n != note]
    part["status_text"] = f"{code} history: {prod.get('status_text') or ''}".strip()
    st = part.get("statements")
    if st and st.get("have"):
        st["have"] = {**st["have"], "text": f"{code}'s past orders: {st['have']['text']}"}
    return part


def apply(sc, parts, facts):
    """parts with the product history in the empty stages of an order line (other scopes: parts unchanged)."""
    if sc.get("level") != "order" or not sc.get("product"):
        return parts
    empty = [k for k in FALLBACK_STAGES if k in parts and _empty(parts[k])]
    if not empty:
        return parts
    try:
        prod = v2._build(product_scope(sc))["parts"]
    except Unavailable:
        raise
    except Exception:          # the line's own parts still show
        log.exception("Lifecycle v2: the product history of %s failed", sc["words"])
        return parts
    out = dict(parts)
    for key in empty:
        if key in prod and not _empty(prod[key]):
            out[key] = decorate(key, sc, _own_reason(key, sc, parts[key]), prod[key], facts.get("as_of"))
    return out


def full_part(key, sc, built):
    """(part, facts) of a fallback stage's popup: the product's full part (its popup-only reads), marked again."""
    psc = product_scope(sc)
    pbuilt = v2._build(psc)
    prod, facts = v2._full_part(key, psc, pbuilt)
    reason = built["parts"][key]["fallback"]["reason"]
    return decorate(key, sc, reason, prod, built["facts"].get("as_of")), facts
