"""19-Dec (owner's traceability plan, step 4): the page assistant answers TRACE questions. A question on any page that
names a record of the digital thread (a pump serial, a lot, a claim ...) and asks where it came from or where it went,
or that asks which supplier / work centre / lot / defect / item has the most nonconformances or claims, is detected
here by FIXED RULES (no AI), answered by graph_trace.py (fixed parameterised SQL, read-only - never AI-written SQL),
and only the COMPACT trace result goes to the AI (page_help.py: one page call, streamed like the others) to write a
short answer that states the path it followed. Design note: docs_design/page_help.md section 10.

detect(question, context, turns) -> dict | None
    {"kind": "trace", "start": "claim:CLM-00683", "type", "key", "direction", "date_from", "date_to", "wanted" {types},
     "source": "question" | "context" | "history"}
    {"kind": "rank", "rank": supplier | work_centre | lot | defect | item, "measure": nc | claim, "date_from",
     "date_to", "top"}
    None = not a trace question (page_help keeps today's behaviour: the page answer or the hand-over).
  - The start: the first id of the question by regex (ID_PATTERNS: SN-, LOT- / FL-, CLM-, TKT-, NC-, PO- (not PO-SUP-),
    SUP.., a work centre CNC- / ASSY- / INSP- / TEST- / SAW- / DEBURR- / PACK-; another code next to the words "work
    centre" is looked up with graph_trace.find). Without one: a ranking (RANK_WORDS + a kind + a measure); else, when
    the question has trace words (a hop noun or a direction phrase), the page's own trace start (selection.selected_card
    name, selection.trace_start - the Knowledge graph's trace view publishes them) or - when the question refers back
    ("it", "them", "the same lot" ...) - the newest id of an earlier user turn.
  - The direction: the hop types the question names (NOUNS) counted against the types each direction of that start
    reaches (DIRECTION_TYPES - only the types one direction has count), direction phrases ("came from" / "where did it
    go" ...) count twice; a tie = the start type's usual direction (graph_trace's page: lot, supplier, work centre
    forward, the rest backward). A claim / ticket goes forward only for the owner's rule words (other pumps, the same
    lot, pumps, customers, shipments, affected ...) - "to which customer did it go" is the claimed pump's own.
  - The period (parse_period): a day (8-Sep-2026, 2026-09-08), a month range (July to September 2026, Jul-Sep 2026), a
    month (September 2026, 2026-09), FY 2025-26, years (2026, 2025 to 2026), and relative to the trace's as_of day
    (graph_trace.as_of_day: last N days / weeks / months, last / this month / quarter / year). Used by a supplier /
    work centre start and by the ranking; other starts have none.
run(found, page, context) -> dict | None
    {"text": the compact trace result for the AI, "block": the reply's `trace` block, "ids": the ids it names,
     "not_found": the trace's 404 text or None}
    None = keep today's behaviour (a bad period, MySQL down, or an unknown id that the page itself shows).
    block = {"kind": "trace" | "rank", "start", "start_label", "direction", "rank", "measure", "period" {from, to} |
             None, "path": [{step, hop, title, to, count}], "path_text": "Warranty claim CLM-00683 › lot LOT-... ›
             supplier SUP03 › 84 other pumps › 19 customers", "link": /graph?trace=<start>&dir=<dir> (the ranking:
             /graph?trace=&rank=&measure=&from=&to=) | None, "found": bool, "as_of"}
The texts never say demo / simulated / synthetic (page_help.no_demo_words; the Lifecycle keeps its basis words).
"""
import calendar
import datetime
import json
import logging
import re
from urllib.parse import urlencode

from . import graph_trace
from . import knowledge_graph as kg
from .rag import warehouse

log = logging.getLogger(__name__)

TRACE_LIMIT = 15          # the first page of every hop read for the AI (graph_trace MAX_PAGE 50)
FOCUS_ITEMS = 12          # records listed of a hop the question asks about
OTHER_ITEMS = 3           # records listed of another hop
RANK_ITEMS = 10
MAX_TEXT = 6000           # the compact trace result in the prompt (characters)
SUB_CHARS = 90            # the line under a record

# ------------------------------------------------------------------ ids (the order a tie at one place is read in)
_EDGE_L, _EDGE_R = r"(?<![A-Za-z0-9-])", r"(?![A-Za-z0-9])"
ID_PATTERNS = [
    ("serial", r"SN-[A-Z0-9]+(?:-[A-Z0-9]+)*"),
    ("lot", r"(?:LOT|FL)-[A-Z0-9]+(?:-[A-Z0-9]+)*"),
    ("claim", r"CLM-\d+"),
    ("ticket", r"TKT-\d+"),
    ("nc", r"NCR?-\d+"),
    ("plan", r"PO-(?!SUP-)[A-Z0-9]+(?:-[A-Z0-9]+)*"),
    ("supplier", r"SUP\d{2,}"),
    ("work_centre", r"(?:CNC|ASSY|INSP|TEST|SAW|DEBURR|PACK)-[A-Z0-9]+"),
]
_IDS = [(kind, re.compile(_EDGE_L + pattern + _EDGE_R, re.I)) for kind, pattern in ID_PATTERNS]
_OTHER_CODE = re.compile(_EDGE_L + r"[A-Za-z]{2,8}-[A-Za-z0-9]{1,8}" + _EDGE_R)
_WORK_CENTRE_WORD = re.compile(r"\bwork ?cent(?:re|er)s?\b", re.I)

# ------------------------------------------------------------------ what a question asks for
NOUNS = [
    ("supplier", r"suppliers?|vendors?|supplied|delivered|delivers"),
    ("lot", r"lots?|batch(?:es)?|materials?|parts?|components?|as-built|motors?|bearings?"),
    ("plan", r"production orders?|work orders?|orders?|built (?:it|that|this|the pump)|made (?:it|that|this)"),
    ("work_centre", r"work ?cent(?:re|er)s?|machines?|machined|cnc|stations?|touched"),
    ("machine", r"machines?"),
    ("inspection", r"inspections?|checks?|tests?|tested|failed|inspected"),
    ("nc", r"nonconformances?|non-conformances?|ncs?|ncrs?|defects?|defect codes?|quality issues?"),
    ("serial", r"pumps?|serials?|units?|serial numbers?"),
    ("shipment", r"shipments?|shipped|dispatch(?:ed|es)?|left (?:our|the) factory"),
    ("customer", r"customers?|clients?|who (?:has|have|got) them|received"),
    ("ticket", r"tickets?|service"),
    ("claim", r"claims?|warranty"),
    ("receipt", r"goods receipts?|receipts?|grns?"),
    ("incoming", r"incoming"),
    ("subcontractor", r"subcontract\w*|outside process\w*|heat treat\w*"),
]
_NOUNS = [(kind, re.compile(rf"\b(?:{words})\b", re.I)) for kind, words in NOUNS]
FORWARD_WORDS = re.compile(r"\b(?:where (?:did|do|does|have|has) .{0,60}\bgo\b|went to|go to|downstream|which pumps|"
                           r"affected|same (?:lot|batch)|other pumps?|spread)\b", re.I)
BACKWARD_WORDS = re.compile(r"\b(?:came from|come from|comes from|where .{0,60}\bfrom\b|origin|sources?|sourced|"
                            r"upstream|who supplied|supplied by|made of|went into|go into|goes into)\b", re.I)
# a claim / ticket goes forward only for the owner's rule (claim -> suspected lot -> the other pumps -> customers)
CLAIM_FORWARD = re.compile(r"\b(?:other pumps?|same (?:lot|batch)|shares?|shared|affected|spread|pumps|customers|"
                           r"shipments)\b", re.I)
TRACE_WORDS = re.compile(r"\b(?:trace|traced|came from|come from|where|went|go|suppliers?|supplied|lots?|batch|pumps?|"
                         r"serials?|shipments?|shipped|customers?|received|work ?cent(?:re|er)s?|machines?|machined|"
                         r"orders?|built|made|inspections?|checks?|nonconformances?|ncs?|defects?|claims?|tickets?|"
                         r"affected|parts?|materials?|upstream|downstream)\b", re.I)
REFERS = re.compile(r"\b(?:it|its|them|they|their|this|that|those|these|same|there)\b", re.I)
_SERIAL_B = {"plan", "lot", "inspection", "supplier", "work_centre", "machine", "nc"}
DIRECTION_TYPES = {   # start type: (the types its backward hops reach, its forward hops) - graph_trace._plan
    "serial": (_SERIAL_B, {"shipment", "customer", "ticket", "claim"}),
    "claim": (_SERIAL_B | {"serial", "ticket", "shipment", "customer"},
              {"serial", "ticket", "lot", "supplier", "plan", "shipment", "customer", "claim"}),
    "ticket": (_SERIAL_B | {"serial", "claim", "shipment", "customer"},
               {"serial", "claim", "lot", "supplier", "plan", "shipment", "customer", "ticket"}),
    "lot": ({"supplier", "plan", "receipt", "incoming", "subcontractor"},
            {"supplier", "plan", "nc", "claim", "serial", "shipment", "customer", "ticket"}),
    "plan": ({"plan", "lot", "supplier", "work_centre", "machine", "inspection", "nc"},
             {"plan", "serial", "shipment", "customer", "ticket", "claim"}),
    "nc": ({"plan", "work_centre", "machine", "inspection", "lot", "supplier", "nc"},
           {"plan", "serial", "shipment", "customer", "ticket", "claim"}),
    "supplier": ({"lot", "receipt", "incoming", "inspection"},
                 {"lot", "nc", "claim", "plan", "serial", "shipment", "customer", "ticket"}),
    "work_centre": ({"machine", "plan", "lot", "supplier"},
                    {"machine", "plan", "nc", "serial", "shipment", "customer", "ticket", "claim"}),
}
FORWARD_FIRST = {"lot", "supplier", "work_centre"}     # the Knowledge graph page's usual direction (traceData.ts)
PERIOD_STARTS = {"supplier", "work_centre"}

# ------------------------------------------------------------------ ranking
RANK_WORDS = re.compile(r"\b(?:most|top|rank\w*|highest|worst|biggest|largest|leading|greatest)\b", re.I)
RANK_KIND = re.compile(r"\b(supplier lots?|material lots?|defect codes?|failure modes?|work ?cent(?:re|er)s?|machines?|"
                       r"suppliers?|vendors?|lots?|batch(?:es)?|defects?|parts?|items?|components?)\b", re.I)
NOT_A_KIND = re.compile(r"\b(?:customers?|clients?|products?|states?|regions?|cities|city|sales ?(?:persons?|people|"
                        r"reps?)|models?|families|family)\b", re.I)
CLAIM_MEASURE = re.compile(r"\b(?:warranty claims?|claims?|warranty)\b", re.I)
NC_MEASURE = re.compile(r"\b(?:nonconformances?|non-conformances?|ncs?|ncrs?|defects?|defect codes?|quality issues?|"
                        r"rejects?|rejections?)\b", re.I)
BY_MEASURE = re.compile(r"\bby (?:the )?(?:number|count) of\s+(?:\w+\s+){0,2}?(warranty claims?|claims?|"
                        r"nonconformances?|non-conformances?|ncs?|defects?)\b", re.I)
TOP_N = re.compile(r"\b(?:top|which|the)\s+(\d{1,2})\b", re.I)


def _rank_kind(word):
    word = word.lower()
    if word.startswith(("supplier lot", "material lot", "lot", "batch")):
        return "lot"
    if word.startswith(("defect", "failure")):
        return "defect"
    if word.startswith(("work", "machine")):
        return "work_centre"
    if word.startswith(("supplier", "vendor")):
        return "supplier"
    return "item"


# ------------------------------------------------------------------ periods
_MON = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
        r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
MONTHS = {name: i for i, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                            "dec"), 1)}
_ISO_DAY = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_DAY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s-]+{_MON}[\s,-]+(20\d\d)\b", re.I)
_MONTH_RANGE = re.compile(rf"\b{_MON}(?:\s+(20\d\d))?\s*(?:to|-|until|through|and)\s*{_MON}[\s,-]+(20\d\d)\b", re.I)
_MONTH = re.compile(rf"\b{_MON}[\s,-]+(20\d\d)\b", re.I)
_ISO_MONTH = re.compile(r"\b(20\d\d)-(\d\d)\b(?!-\d)")
_FY = re.compile(r"\bfy\s*'?(\d{4}|\d{2})(?:\s*[-/]\s*(\d{4}|\d{2}))?\b", re.I)
_YEARS = re.compile(r"\b(20\d\d)\s*(?:to|-|until|through|and)\s*(20\d\d)\b")
_YEAR = re.compile(r"\b(20\d\d)\b")
_LAST_N = re.compile(r"\b(?:last|past|previous)\s+(\d{1,3})\s+(days?|weeks?|months?|years?)\b", re.I)
_LAST_ONE = re.compile(r"\b(last|past|previous|this)\s+(month|quarter|year)\b", re.I)


def _month_end(year, month):
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _months_back(day, months):
    month0 = day.year * 12 + day.month - 1 - months
    year, month = divmod(month0, 12)
    return datetime.date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _fy_start(a, b):
    """The first calendar year of a financial year written FY 2025-26, FY 25-26, FY 2526 or FY 2026 (= ends 2026)."""
    if b:
        return int(a) if len(a) == 4 else 2000 + int(a)
    if len(a) == 4 and int(a[2:]) == (int(a[:2]) + 1) % 100:   # "2526": dim_calendar's code (FY 2021 = 2020-21 too)
        return 2000 + int(a[:2])
    year = int(a) if len(a) == 4 else 2000 + int(a)
    return year - 1                                             # FY 2026 / FY 26 = the year that ends in 2026


def parse_period(text, as_of=None):
    """(first day, last day, how it was written) of the period a question names, or (None, None, ''). as_of = a
    function giving the newest record day (only called for a relative period)."""
    if m := _ISO_DAY.search(text):
        day = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return day, day, m.group(0)
    if m := _DAY.search(text):
        day = datetime.date(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1)))
        return day, day, m.group(0)
    if m := _MONTH_RANGE.search(text):
        first_month, last_month, last_year = MONTHS[m.group(1)[:3].lower()], MONTHS[m.group(3)[:3].lower()], int(m.group(4))
        first_year = int(m.group(2)) if m.group(2) else (last_year if first_month <= last_month else last_year - 1)
        return datetime.date(first_year, first_month, 1), _month_end(last_year, last_month), m.group(0)
    if m := _MONTH.search(text):
        year, month = int(m.group(2)), MONTHS[m.group(1)[:3].lower()]
        return datetime.date(year, month, 1), _month_end(year, month), m.group(0)
    if m := _ISO_MONTH.search(text):
        year, month = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12:
            return datetime.date(year, month, 1), _month_end(year, month), m.group(0)
    if m := _FY.search(text):
        start = _fy_start(m.group(1), m.group(2))
        return datetime.date(start, 4, 1), datetime.date(start + 1, 3, 31), m.group(0)
    relative = _LAST_N.search(text) or _LAST_ONE.search(text)
    if relative:
        end = as_of() if as_of else None
        if end:
            return (*_relative(relative, end), relative.group(0))
    if m := _YEARS.search(text):
        first, last = sorted((int(m.group(1)), int(m.group(2))))
        return datetime.date(first, 1, 1), datetime.date(last, 12, 31), m.group(0)
    if m := _YEAR.search(text):
        year = int(m.group(1))
        return datetime.date(year, 1, 1), datetime.date(year, 12, 31), m.group(0)
    return None, None, ""


def _relative(match, end):
    """(first, last) of "last 3 months" / "last month" / "this year" ... counted back from the as_of day."""
    if match.re is _LAST_N:
        n, unit = int(match.group(1)), match.group(2).lower().rstrip("s")
        if unit == "day":
            return end - datetime.timedelta(days=n - 1), end
        if unit == "week":
            return end - datetime.timedelta(days=7 * n - 1), end
        months = n if unit == "month" else 12 * n
        return _months_back(end, months) + datetime.timedelta(days=1), end
    which, unit = match.group(1).lower(), match.group(2).lower()
    if unit == "month":
        if which == "this":
            return end.replace(day=1), end
        before = end.replace(day=1) - datetime.timedelta(days=1)
        return before.replace(day=1), before
    if unit == "quarter":
        q_first = datetime.date(end.year, 3 * ((end.month - 1) // 3) + 1, 1)
        if which == "this":
            return q_first, end
        before = q_first - datetime.timedelta(days=1)
        return datetime.date(before.year, 3 * ((before.month - 1) // 3) + 1, 1), before
    if which == "this":
        return datetime.date(end.year, 1, 1), end
    return datetime.date(end.year - 1, 1, 1), datetime.date(end.year - 1, 12, 31)


# ------------------------------------------------------------------ detection
def find_ids(text):
    """[(position, type, key)] of the trace ids in a text, in their order (the longest id at one place)."""
    found = {}
    for kind, pattern in _IDS:
        for m in pattern.finditer(str(text or "")):
            if m.start() not in found or len(m.group(0)) > len(found[m.start()][1]):
                found[m.start()] = (kind, m.group(0).upper(), m.end())
    # an id inside a longer one (NC-1 in PO-1-NC-1 ...) is not a second id
    out, reach = [], -1
    for start in sorted(found):
        kind, key, end = found[start]
        if start >= reach:
            out.append((start, kind, key))
            reach = end
    return out


def _work_centre_codes(question):
    """Other codes of a question that names a work centre - looked up in sim_work_centres (graph_trace.find)."""
    if not _WORK_CENTRE_WORD.search(question):
        return []
    found = []
    for m in _OTHER_CODE.finditer(question):
        code = m.group(0).upper()
        try:
            results = graph_trace.find(f"work_centre:{code}")["results"]
        except Exception:  # noqa: BLE001 - a lookup that fails is no id
            log.warning("Page trace: the work centre lookup of %s failed", code)
            continue
        if any(node["key"].upper() == code for node in results):
            found.append((m.start(), "work_centre", code))
    return found


def _question_start(question):
    ids = find_ids(question)
    taken = {pos for pos, _, _ in ids}
    ids += [one for one in _work_centre_codes(question) if not any(abs(one[0] - pos) < 3 for pos in taken)
            and not any(pos <= one[0] < pos + len(key) for pos, _, key in ids)]
    return min(ids)[1:] if ids else None


def _supplier_by_name(text):
    """A supplier named by its name in the page's trace start ("Supplier Supplier 03 - motors ...") -> its id."""
    name = re.split(r"[^A-Za-z0-9 .\-/]", re.sub(r"^\s*supplier\s+", "", text, flags=re.I))[0].strip()[:40].strip()
    if len(name) < 3:
        return None
    try:
        results = graph_trace.find(f"supplier:{name}")["results"]
    except Exception:  # noqa: BLE001
        return None
    return ("supplier", results[0]["key"]) if len(results) == 1 else None


def _context_start(context):
    """The trace start the page shows (the Knowledge graph's trace view): the selected record, else the start."""
    selection = context.get("selection") if isinstance(context, dict) else None
    if not isinstance(selection, dict):
        return None
    card = selection.get("selected_card") if isinstance(selection.get("selected_card"), dict) else {}
    for text in (card.get("name"), selection.get("trace_start")):
        if isinstance(text, str) and text.strip():
            ids = find_ids(text)
            if ids:
                return ids[0][1:]
    start = selection.get("trace_start")
    if isinstance(start, str) and start.lower().startswith("supplier "):
        return _supplier_by_name(start)
    return None


def _history_start(turns):
    for role, text in reversed(list(turns or [])):
        if role == "user":
            ids = find_ids(text)
            if ids:
                return ids[0][1:]
    return None


def wanted_types(text):
    return {kind for kind, pattern in _NOUNS if pattern.search(text)}


def direction_for(kind, text, wanted=None):
    """'backward' | 'forward' for a start type and the question (module text)."""
    wanted = (wanted_types(text) if wanted is None else set(wanted)) - {kind}
    if kind in ("claim", "ticket"):
        return "forward" if CLAIM_FORWARD.search(text) or FORWARD_WORDS.search(text) else "backward"
    back, fwd = DIRECTION_TYPES[kind]
    backward_score = len(wanted & (back - fwd)) + (2 if BACKWARD_WORDS.search(text) else 0)
    forward_score = len(wanted & (fwd - back)) + (2 if FORWARD_WORDS.search(text) else 0)
    if forward_score != backward_score:
        return "forward" if forward_score > backward_score else "backward"
    return "forward" if kind in FORWARD_FIRST else "backward"


# the noun that only names an id ("claim CLM-00683", "work centre CNC-MC01") is not a step the question asks for
_ID_NOUN = (r"(?:\b(?:(?:warranty|service|material|raw material|bearing|motor|production|pump|work)\s+)?"
            r"(?:claims?|tickets?|lots?|serial(?:\s+numbers?)?|serials|pumps?|suppliers?|cent(?:re|er)s?|orders?|ncs?|"
            r"nonconformances?)\s+)?")
_IDS_WITH_NOUN = [re.compile(_ID_NOUN + _EDGE_L + pattern + _EDGE_R, re.I) for _, pattern in ID_PATTERNS]


def _without_ids(text):
    """The question without its ids and the noun right before each one."""
    for pattern in _IDS_WITH_NOUN:
        text = pattern.sub(" ", text)
    return text


def _ranking(question):
    if not RANK_WORDS.search(question):
        return None
    kind_match, other = RANK_KIND.search(question), NOT_A_KIND.search(question)
    if not kind_match or (other and other.start() < kind_match.start()):
        return None
    by = BY_MEASURE.search(question)
    if by:
        measure = "claim" if CLAIM_MEASURE.search(by.group(1)) else "nc"
    else:
        claim, nc = CLAIM_MEASURE.search(question), NC_MEASURE.search(question)
        if not claim and not nc:
            return None
        measure = "claim" if claim and (not nc or claim.start() < nc.start()) else "nc"
    top = TOP_N.search(question)
    return {"kind": "rank", "rank": _rank_kind(kind_match.group(1)), "measure": measure,
            "top": int(top.group(1)) if top else None}


def detect(question, context=None, turns=()):
    """The trace question in a question, or None (module text). Reads nothing but a work centre / supplier name lookup
    and, for a relative period, the as_of day."""
    question = str(question or "")
    plain = _without_ids(question)
    start, source = _question_start(question), "question"
    if not start:
        ranked = _ranking(plain)
        if ranked:
            first, last, words = parse_period(plain, graph_trace.as_of_day)
            return {**ranked, "date_from": _iso(first), "date_to": _iso(last), "period_words": words}
        if not TRACE_WORDS.search(plain):
            return None
        start, source = _context_start(context or {}), "context"
        if not start and REFERS.search(plain):
            start, source = _history_start(turns), "history"
        if not start:
            return None
    kind, key = start
    wanted = wanted_types(plain)
    direction = direction_for(kind, plain, wanted)
    # "where did it come from" asks for the suppliers too; "where did it go" for the customers (live 19-Dec)
    if BACKWARD_WORDS.search(plain):
        wanted |= {"supplier"}
    if FORWARD_WORDS.search(plain):
        wanted |= {"customer"}
    first = last = None
    words = ""
    if kind in PERIOD_STARTS:
        first, last, words = parse_period(plain, graph_trace.as_of_day)
    return {"kind": "trace", "start": f"{kind}:{key}", "type": kind, "key": key, "direction": direction,
            "date_from": _iso(first), "date_to": _iso(last), "period_words": words, "wanted": sorted(wanted),
            "source": source}


def _iso(day):
    return day.isoformat() if day else None


# ------------------------------------------------------------------ running it and the compact result
class Skip(Exception):
    """Keep today's behaviour (the reason in str())."""


SHORT = {"serial": "pump", "lot": "lot", "supplier": "supplier", "work_centre": "work centre", "plan": "order",
         "claim": "claim", "ticket": "ticket", "nc": "NC", "inspection": "inspection", "shipment": "shipment",
         "customer": "customer", "receipt": "goods receipt", "incoming": "incoming inspection",
         "subcontractor": "subcontractor", "machine": "machine", "defect": "defect code", "item": "item"}
TOTAL_NAMES = {"pumps_shipped": "pumps shipped", "supplier_lots": "supplier lots (all of them)",
               "failed": "failed", "not_accepted": "not accepted", "with_machine": "with a Machine Maintenance machine",
               "top_defects": "commonest defect codes"}
RANK_LINKS = {("supplier", "nc"): "its lot (a supplier delivery) › supplier",
              ("supplier", "claim"): "suspected lot (a supplier delivery) › supplier",
              ("work_centre", "nc"): "its operation › work centre",
              ("work_centre", "claim"): "the pump › its production orders › the work centres that ran them",
              ("lot", "nc"): "its lot", ("lot", "claim"): "suspected lot",
              ("defect", "nc"): "defect code", ("defect", "claim"): "failure mode",
              ("item", "nc"): "item", ("item", "claim"): "suspected item"}
MEASURE_WORDS = {"nc": "nonconformances", "claim": "warranty claims"}


def _day(value):
    if not value:
        return ""
    try:
        return datetime.date.fromisoformat(str(value)[:10]).strftime("%d-%b-%Y")
    except ValueError:
        return str(value)


def _node_text(node):
    label, sub = str(node.get("label") or node.get("key")), str(node.get("sub") or "")
    if node.get("type") == "supplier" and node.get("key") and node["key"] not in label + sub:
        sub = f"{node['key']} · {sub}" if sub else node["key"]
    sub =sub if len(sub) <= SUB_CHARS else sub[:SUB_CHARS - 3] + "..."
    return f"{label} ({sub})" if sub and sub != label else label


def _totals_text(totals):
    parts = []
    for name, value in (totals or {}).items():
        if value in (None, [], {}, ""):
            continue
        if name == "top_defects":
            value = ", ".join(f"{d['defect_code']} {d['count']:,}" for d in value)
        elif isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        elif isinstance(value, int):
            value = f"{value:,}"
        parts.append(f"{TOTAL_NAMES.get(name, name.replace('_', ' '))}: {value}")
    return "; ".join(parts)


def _hop_noun(hop):
    plural = graph_trace.PLURALS.get(hop["to"], hop["to"])
    if hop["hop"].startswith("other_"):
        return f"other {plural}"
    if hop["hop"] == "supplier_lots":
        return "supplier lots"
    return plural


def _piece(hop):
    count = hop["count"]
    if count == 1 and hop["items"]:
        node = hop["items"][0]
        name = node["label"] if hop["to"] == "customer" else node["key"]
        return f"{SHORT.get(hop['to'], hop['to'])} {name}"
    return f"{count:,} {_hop_noun(hop) if count != 1 else SHORT.get(hop['to'], hop['to'])}"


def focus_hops(reply, wanted):
    """The hops the question asks about (their type is wanted; a machine also counts as a work centre)."""
    types = set(wanted) | ({"work_centre"} if "machine" in wanted else set())
    return [h["hop"] for h in reply["hops"] if h["to"] in types]


def chain(reply, focus):
    """The hops of the path: the focus hops and every hop they hang from, in step order (all hops without a focus)."""
    by_name = {h["hop"]: h for h in reply["hops"]}
    names = set()
    for name in focus or [h["hop"] for h in reply["hops"]]:
        while name in by_name and name not in names:
            names.add(name)
            parent = by_name[name]["from"]
            name = parent[4:] if parent.startswith("hop:") else ""
    return [h for h in reply["hops"] if h["hop"] in names]


def path_text(reply, focus):
    start = reply["start"]
    head = f"{start['type_name']} {start['key']}"
    return " › ".join([head, *(_piece(h) for h in chain(reply, focus))])


def trace_link(start, direction, period=None):
    params = {"trace": start, "dir": direction}
    if period:
        params.update({"from": period.get("from"), "to": period.get("to")})
    return "/graph?" + urlencode({k: v for k, v in params.items() if v}, safe=":")


def rank_link(rank, measure, date_from, date_to):
    params = {"trace": "", "rank": rank, "measure": measure, "from": date_from or "", "to": date_to or ""}
    return "/graph?" + urlencode({k: v for k, v in params.items() if v or k == "trace"}, safe=":")


def _trace_text(reply, focus, basis):
    start = reply["start"]
    backward = reply["direction"] == "backward"
    named = {**start, "label": f"{start['type_name']} {start['label']}"}
    lines = [f"Start: {_node_text(named)}",
             f"Direction: {reply['direction']} ({'where it came from' if backward else 'where it went'})"]
    period = reply.get("period")
    if period:
        lines.append(f"Period: {_day(period['from'])} to {_day(period['to'])}"
                     + (" (none was asked: the 30 days up to its newest record)" if period.get("default") else ""))
    if reply.get("as_of"):
        lines.append(f"Records up to: {_day(reply['as_of'])}")
    if basis:
        lines.append("Basis: the trace records are Simulated (generated records that fill the chain where the plant "
                     "records are not connected); the customers are Real.")
    lines.append(f"Path: {path_text(reply, focus)}")
    lines.append("Steps (count = ALL the records of the step; only the first ones are listed):")
    for hop in sorted(reply["hops"], key=lambda h: h["step"]):
        most = FOCUS_ITEMS if hop["hop"] in focus or not focus else OTHER_ITEMS
        listed = hop["items"][:most]
        line = f"{hop['step']}. {hop['title']} ({_hop_noun(hop)}): {hop['count']:,}"
        if hop.get("filter"):
            line += f" [{hop['filter']}]"
        if listed:
            line += " - " + "; ".join(_node_text(n) for n in listed)
            if hop["count"] > len(listed):
                line += f"; ... and {hop['count'] - len(listed):,} more"
        totals = _totals_text(hop.get("totals"))
        if totals:
            line += f" | {totals}"
        lines.append(line)
    lines += [f"Note: {note}" for note in reply.get("notes", [])[1:]]
    return "\n".join(lines)


def _rank_text(reply, found, basis):
    what = MEASURE_WORDS[reply["measure"]]
    period = reply["period"]
    when = (f"{_day(period['from']) or 'the start'} to {_day(period['to']) or 'now'}"
            if period["from"] or period["to"] else "all records (no period asked)")
    plural = graph_trace.PLURALS[reply["kind"]]
    lines = [f"Ranking: {plural} by {what}", f"Period: {when}",
             f"Records in the period: {reply['measured']:,} {what}"
             + (f" ({reply['unlinked']:,} of them have no link to a {SHORT[reply['kind']]})" if reply["unlinked"] else ""),
             f"Ranked: {reply['count']:,} {plural}"]
    if reply.get("as_of"):
        lines.append(f"Records up to: {_day(reply['as_of'])}")
    if basis:
        lines.append("Basis: the records are Simulated (generated records that fill the chain where the plant records "
                     "are not connected).")
    lines.append(f"Path: {rank_path_text(reply)}")
    for item in reply["items"][:RANK_ITEMS]:
        lines.append(f"{item['rank']}. {_node_text(item['node'])}: {item['count']:,} {what} ({item['share']} %)")
    if not reply["items"]:
        lines.append(f"No {what} in this period.")
    return "\n".join(lines)


def rank_path_text(reply):
    what = MEASURE_WORDS[reply["measure"]]
    plural = graph_trace.PLURALS[reply["kind"]]
    return f"{reply['measured']:,} {what} › {RANK_LINKS[(reply['kind'], reply['measure'])]} › {reply['count']:,} {plural} ranked"


def _ids_of(reply):
    nodes = [reply["start"], *(n for h in reply.get("hops", []) for n in h["items"])] if "hops" in reply else \
        [it["node"] for it in reply.get("items", [])]
    return list(dict.fromkeys(n["key"] for n in nodes if n.get("key")))[:40]


def _cut(text):
    text = text.replace("<", "\u2039").replace(">", "\u203a")   # nothing inside can close the <trace_data> block
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n...(cut)"


def _shows(context, key):
    try:
        return key.upper() in json.dumps(context or {}, ensure_ascii=False).upper()
    except (TypeError, ValueError):
        return False


def run(found, page="other", context=None, basis=False):
    """The trace / ranking of a detected question -> {"text", "block", "ids", "not_found"} or None (module text)."""
    try:
        if found["kind"] == "rank":
            reply = graph_trace.rank(found["rank"], found["measure"], found["date_from"], found["date_to"],
                                     limit=RANK_ITEMS)
            block = {"kind": "rank", "start": None, "start_label": "", "direction": None, "rank": reply["kind"],
                     "measure": reply["measure"], "period": reply["period"],
                     "path": [{"step": 1, "hop": "rank", "title": f"{graph_trace.PLURALS[reply['kind']]} by "
                               f"{MEASURE_WORDS[reply['measure']]}", "to": reply["kind"], "count": reply["count"]}],
                     "path_text": rank_path_text(reply),
                     "link": rank_link(reply["kind"], reply["measure"], reply["period"]["from"], reply["period"]["to"]),
                     "found": True, "as_of": reply.get("as_of")}
            return {"text": _cut(_rank_text(reply, found, basis)), "block": block, "ids": _ids_of(reply),
                    "not_found": None, "reply": reply}
        reply = graph_trace.trace(found["start"], found["direction"], limit=TRACE_LIMIT, date_from=found["date_from"],
                                  date_to=found["date_to"])
    except kg.NotFound as exc:
        if found["kind"] == "trace" and (found.get("source") != "question" or _shows(context, found["key"])):
            raise Skip(f"{found['start']} is not a trace record, but the page shows it") from None
        block = {"kind": "trace", "start": found["start"], "start_label": found["key"], "direction": found["direction"],
                 "rank": None, "measure": None, "period": None, "path": [], "path_text": "", "link": None,
                 "found": False, "as_of": None}
        return {"text": "", "block": block, "ids": [found["key"]], "reply": None,
                "not_found": f"{exc} Please check the id - I only answer from the records, so I will not guess."}
    except kg.BadRequest as exc:
        raise Skip(f"the trace refused it: {exc}") from None
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        raise Skip(f"the trace could not be read: {exc}") from None
    focus = focus_hops(reply, found.get("wanted") or [])
    by_name = {h["hop"]: h for h in reply["hops"]}
    block = {"kind": "trace", "start": reply["start"]["id"],
             "start_label": f"{reply['start']['type_name']} {reply['start']['label']}",
             "direction": reply["direction"], "rank": None, "measure": None,
             "period": {"from": reply["period"]["from"], "to": reply["period"]["to"]} if reply.get("period") else None,
             "path": [{"step": h["step"], "hop": h["hop"], "title": h["title"], "to": h["to"], "count": h["count"]}
                      for h in chain(reply, focus)],
             "path_text": path_text(reply, focus),
             "link": trace_link(reply["start"]["id"], reply["direction"], reply.get("period")),
             "found": True, "as_of": reply.get("as_of"), "focus": [n for n in focus if n in by_name]}
    return {"text": _cut(_trace_text(reply, focus, basis)), "block": block, "ids": _ids_of(reply), "not_found": None,
            "reply": reply}
