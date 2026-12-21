"""Grade one answer of the TRACE set (trace_questions.py): PASS, PARTIAL or FAIL, with the reasons.

The truth is the item's own fixed SQL, run NOW on ss_gold (warehouse.run_select_params - read-only, parameters), never
the AI being tested. Its rows give the key facts (facts of the item): ids, names, dates and counts.
  PASS     every fact is written in the answer
  PARTIAL  at least half of them
  FAIL     fewer than half, no answer (an error), or the truth SQL returned nothing (the question must be fixed)
The graded text is what the page chatbot's panel shows: the answer and its rows preview (the first rows of the table).
Matching: an id as a whole word (PO-TP-1351 is not found inside PO-TP-1351-SA), a name without its "Synthetic" word
(the app hides it: page_help.no_demo_words) and with or without "Pvt Ltd" / "Limited" / the text after " - " or " (", a date
as 12-Apr-2024 / 12 April 2024 / 2024-04-12, a number within the fact's tolerance (1,234 = 1234; 1 % by default, so a
small count must be exact).
"""
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal

from ..rag import warehouse
from .grading import spellings

MAX_FACT_ROWS = 8            # a fact over a long list is graded on its first rows only
TOLERANCE = 0.01
VERDICTS = ("PASS", "PARTIAL", "FAIL")
_NUMBER = re.compile(r"(?<![\w.\-])\d[\d,]*(?:\.\d+)?(?![\w\-])")
_SYNTHETIC = re.compile(r"\(\s*synthetic\s*\)|\bsynthetic\b", re.I)
_COMPANY_END = re.compile(r"\s+(?:(?:pvt|private)\s+)?(?:ltd|limited|llp|inc|co)$")
_ID_LIKE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_/\-]*\d[A-Za-z0-9_/\-]*$|^[A-Z]{2,}-[A-Z0-9-]+$")


def run_truth(item, run=None):
    """{name: {"columns", "rows"}} of the item's truth queries (run = warehouse.run_select_params, or a fake)."""
    run = run or warehouse.run_select_params
    return {name: run(sql, params, 200) for name, (sql, params) in item["truth"].items()}


def _columns(fact):
    return fact["col"] if isinstance(fact["col"], (list, tuple)) else [fact["col"]]


def _graded_rows(fact, result):
    """The truth rows a fact is graded on: the first `rows` rows; with "tie", a row tied with the first row past
    them is left out (it could be listed in its place)."""
    rows = [dict(zip(result["columns"], row)) for row in result["rows"]]
    most = min(fact.get("rows") or MAX_FACT_ROWS, MAX_FACT_ROWS)
    kept = rows[:most]
    if fact.get("tie") and len(rows) > most:
        cut = rows[most][fact["tie"]]
        kept = [row for row in kept if row[fact["tie"]] != cut]
    return kept


def expected_facts(item, truth):
    """[{"label", "values": [alternatives], "number", "tol"}] - one per graded row of every fact (a None value and a
    repeated one are skipped)."""
    facts, seen = [], set()
    for fact in item["facts"]:
        result = truth.get(fact.get("q", "main")) or {"columns": [], "rows": []}
        for row in _graded_rows(fact, result):
            values = [row.get(col) for col in _columns(fact) if row.get(col) not in (None, "")]
            if not values:
                continue
            key = (fact["label"], tuple(str(v) for v in values))
            if key in seen:
                continue
            seen.add(key)
            facts.append({"label": fact["label"], "values": values, "number": bool(fact.get("number")),
                          "tol": fact.get("tol", TOLERANCE)})
    return facts


def _plain(text):
    """Lower case, no "Synthetic" word, no . , ( ) ' " (an id keeps its dashes), single spaces."""
    text = _SYNTHETIC.sub(" ", str(text)).lower().replace("&", " and ")
    return " ".join(re.sub(r"[.,()'\"]", " ", text).split())


def text_variants(value):
    """How a name or id may be written in a correct answer."""
    if isinstance(value, (date, datetime)):
        day = value.date() if isinstance(value, datetime) else value
        return [s.lower() for s in spellings(day)] + [day.isoformat()]
    plain = _plain(value)
    found = {plain}
    if " - " in str(value):                                  # "Supplier 04 - bearings and seals" -> "supplier 04"
        found.add(_plain(str(value).split(" - ")[0]))
    if " (" in str(value):                                   # "Dimensional inspection (gauges)" -> "dimensional inspection"
        found.add(_plain(str(value).split(" (")[0]))
    found.add(_COMPANY_END.sub("", plain))
    return sorted((v for v in found if v), key=len, reverse=True)


def _numbers(text):
    return [Decimal(n.replace(",", "")) for n in _NUMBER.findall(text)]


def found(fact, text):
    """True when the answer text writes the fact (any of its alternative values)."""
    if fact["number"]:
        numbers = _numbers(text)
        for value in fact["values"]:
            target = Decimal(str(value))
            if any(abs(n - target) <= abs(target) * Decimal(str(fact["tol"])) for n in numbers):
                return True
        return False
    plain = _plain(text)
    for value in fact["values"]:
        for variant in text_variants(value):
            if _ID_LIKE.match(str(value)) and not isinstance(value, (date, datetime)):
                if re.search(r"(?<![a-z0-9])" + re.escape(variant) + r"(?![a-z0-9])(?!-[a-z0-9])", plain):
                    return True
            elif variant in plain:
                return True
    return False


def shown_text(saved):
    """What the panel shows: the answer and the rows preview (its headers and rows)."""
    parts = [saved.get("answer") or ""]
    preview = saved.get("rows_preview") or {}
    if preview:
        parts.append(" | ".join(str(h) for h in preview.get("headers", [])))
        parts += [" | ".join(str(cell) for cell in row) for row in preview.get("rows", [])]
    return "\n".join(parts).replace("\u00a0", " ")


def grade(item, saved, truth):
    """(verdict, [reasons], found count, fact count) for one item, its saved answer and its truth rows."""
    facts = expected_facts(item, truth)
    if not facts:
        return "FAIL", ["the truth SQL returned no rows - fix the question"], 0, 0
    if saved.get("error") or not (saved.get("answer") or "").strip():
        return "FAIL", [f"no answer: {saved.get('error') or 'empty'}"[:200]], 0, len(facts)
    text = shown_text(saved)
    missing = [f for f in facts if not found(f, text)]
    hits = len(facts) - len(missing)
    reasons = [f"missing {f['label']} {f['values'][0]}" for f in missing]
    if not missing:
        return "PASS", [], hits, len(facts)
    return ("PARTIAL" if hits * 2 >= len(facts) else "FAIL"), reasons, hits, len(facts)


def failure_kind(saved, verdict):
    """One short class of why an answer did not pass (for the report's most common reasons)."""
    if verdict == "PASS":
        return ""
    if saved.get("error"):
        if any("too large" in line for line in saved.get("log") or []):
            return "no answer: the SQL request was too large for the main model (Groq 413, no other model allowed)"
        return "no answer (error / limit)"
    if saved.get("mode") == "not_trace":
        return "not detected as a trace question (--via page: nothing else was asked)"
    if saved.get("mode") == "trace":
        if saved.get("trace", {}) and saved["trace"].get("found") is False:
            return "the trace did not find the record (an unknown id)"
        if saved.get("trace_verdict") not in (None, "PASS"):
            return "the trace data given to the AI did not hold every fact"
        return "the trace data held the facts but the AI's answer left some out"
    if saved.get("mode") == "page":
        return "answered from the page only - not handed to the Assistant"
    status = saved.get("status")
    if status in ("nodata", "general", "refused"):
        return f"the Assistant gave no data answer (status {status})"
    if not saved.get("sql"):
        return "no SQL ran"
    return "the SQL ran but the trace facts are wrong or missing"


def common_failures(graded, most=3):
    """[(reason, count)] of the most common failure kinds; graded = [(item, saved, verdict, ...)]."""
    return Counter(failure_kind(saved, verdict) for _, saved, verdict, *_ in graded if verdict != "PASS").most_common(most)
