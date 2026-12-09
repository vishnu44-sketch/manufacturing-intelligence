"""Question notes: short facts the app works out BEFORE an AI call and adds to its request ("For this question:").

20-Nov-2026 (the company's local model, 95 golden questions): "this financial year" / "this year" questions were
answered for the PREVIOUS financial year (c.financial_year = '2526' on 20-Nov-2026, when FY 2026-27 = '2627' is
running) although the business rule says "this year" = the financial year of CURDATE() (docs/business_rules.md,
"Growth and comparisons") and the request says "Today is ...". The model does not do the step today -> FY -> code.
Now our code does it and gives the result as a fact line, only for the questions that need it:

- SQL request (the block goes right before "Question:", at the end of {earlier}):
  - "this year" / "this financial year" / "current year" / "last year" / "so far" / "YTD" -> the FY of today with its
    dates and code, and the FY before it; a split by month -> the sales_year code of that FY (business rule 6);
  - "last N months" / "past months" / "last month" / "this month" / "last quarter" / "this quarter" -> the sales months
    (quarter) meant, worked out from today and the invoice data end (MAX(invoice_date)): the last N COMPLETE sales
    months up to the data end; a period the data end cuts -> "has data only up to <data end> (incomplete)";
  - a sales month named with its year that the data end cuts (only today's sales month and the one before it are
    looked at - an older one needs no data query: agent.data_coverage_notes tells the answer its real dates);
  - (23-Nov) a quarter named with its year ("Q1 of FY 2025-26", "FY26 Q3", "Q2 of this year", "Q3 2026") -> its
    calendar dates and c.financial_year = '2526' AND c.fiscal_quarter = 1 (period_check.named_quarters), FY quarters;
  - a list or ranking of products -> select each product's code next to its name;
  - (23-Nov) stock held (stock / inventory / on hand, not "run out of stock") -> from a stock report, with its
    report_date selected (never dim_products.in_stock_qty); items that ran out / were out of stock / had zero stock in
    a past period or now -> the stock report(s) of that period (dates read from fact_stock_ledger), cumulative_qty <= 0,
    never the ML reorder plan (ml_reorder_plan / ml_material_forecast: the future; lc/graph.py check_sql sends such
    SQL back once: stock_out_problem);
  - (25-Nov) raw materials running out / to reorder / days of stock left / their use ahead (only with the ML help: a
    request with the ML_QUESTION rule lets the AI reply ML_QUESTION, then - 09-Dec - the question is asked again with
    the ML help) -> the ML raw-material reorder plan, counted from its report_date; it has no finished goods;
  - (23-Nov) a profit / margin of one period (not a profit % between two periods) -> not in ss_gold: NO_DATA when the
    question asks only for that;
  - (23-Nov) active customers -> dim_customers.is_active; items with no sales -> every item of the master;
    exact calendar dates named (01-May-2026) -> used as given, never widened to sales periods;
  - (23-Nov) two or more charts in one question -> ONE value column for all of them, a series column naming each
    chart, a different label on every row of a chart (the shape the page splits into one chart per series).
  - (23-Nov, 24-Nov) a forecast question asking what has no forecast (units per customer / place, a product for a
    customer / place, sales persons, an item code without forecast rows: agent.forecast_scope) -> the forecasts that
    exist (read from ml_sales_forecast, kept a while) and "say no such forecast exists, give the actual sales of the
    last 6 complete sales months, labelled as actual";
  - (24-Nov) a ranking of products / customers ahead ("top 2 products next 6 months") -> each one's ML forecast
    summed over the months asked, from its own level (products in units unless a value is asked).
- Answer request (the block goes at the very end, after the rows):
  - a forecast (forecast words, or SQL on ml_sales_forecast) -> forecast amounts rounded in Cr (the sentence of
    agent.ML_RESULTS_NOTE, with an example worked out from the result's own first row);
  - rows with a product_code column -> name each product with its code (the example: the result's first row);
  - (23-Nov) a split by period ("quarter by quarter", "each month") with 2-8 rows -> every period with its amount.
  - (23-Nov) the same forecast question with no forecast -> say so plainly; forecast rows are not that forecast,
    actual rows are actual.

No line applies -> nothing is added and the request is exactly as before (no tokens). Nothing here is fixed: every
date, code and month comes from today (agent.today()) and the data (agent.invoice_data_dates, kept a while).
lc.calls.LcRequest.inputs() is the one hook: every SQL / answer request goes through it, also the backup model's
cut requests (lc.calls.for_backup) and the retries. A failure here never stops a question: the request goes as it was.
"""
import datetime
import logging
import re
import threading
import time

from . import period_check
from .rag import agent, warehouse

log = logging.getLogger(__name__)

HEADING = "For this question (worked out by the app):"
ANSWER_HEADING = "For this answer (worked out by the app):"

# ------------------------------------------------------------------ the question's words
# ("this year" / "so far" / "last year" and a year the user names himself: period_check's, the same as its send-back)
# a split by month: the FY's sales months (business rule 6: c.sales_year)
_MONTH_SPLIT = re.compile(r"\b(?:each|every|per|by)\s+(?:sales\s+)?month\b|\bmonth(?:ly|[\s-]*wise|\s+by\s+month)\b"
                          r"|\bmonths?\s+of\s+(?:this|the)\b", re.I)
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "eleven": 11, "twelve": 12, "few": 3, "couple of": 2}
_LAST_MONTHS = re.compile(r"\b(?:last|past|previous|recent|latest|prior)\s+(?:(\d{1,2}|two|three|four|five|six|seven|eight|"
                          r"nine|ten|eleven|twelve|few|couple\s+of)\s+)?(?:complete\s+|full\s+)?(?:sales\s+)?months\b",
                          re.I)
_LAST_MONTH = re.compile(r"\b(?:last|previous|prior)\s+(?:sales\s+)?month\b(?!s)", re.I)
_THIS_MONTH = re.compile(r"\b(?:this|current)\s+(?:sales\s+)?month\b(?!s)", re.I)
_LAST_QUARTER = re.compile(r"\b(?:last|previous|prior)\s+quarter\b(?!s)", re.I)
_THIS_QUARTER = re.compile(r"\b(?:this|current)\s+quarter\b(?!s)", re.I)
MOST_MONTHS = 36

# a list / ranking of products (not of product categories / groups)
_PRODUCT_GROUPS = re.compile(r"\b(?:product|item)[\s-]*(?:categor\w*|groups?|types?|lines?|famil\w*|wise)\b", re.I)
_PRODUCTS = re.compile(r"\b(?:products?|items?|skus?)\b", re.I)
# products bought together / cross-sell suggestions: ml_cross_sell has its own code columns (product_code, suggested_code)
_PAIRS = re.compile(r"\b(?:together|pairs?|cross[- ]?sell\w*)\b", re.I)
_RANKING = re.compile(r"\b(?:top|which|list|show|rank\w*|most|least|best|worst|highest|lowest|biggest|smallest|"
                      r"each|every|bottom)\b|\bwhat\s+are\b", re.I)

# 23-Nov: stock held (not "run out of stock soon": the ML reorder plan) and profit / margin (not in ss_gold)
_STOCK = re.compile(r"\b(?:stocks?|inventor(?:y|ies)|on[\s-]hand)\b", re.I)
_RUN_OUT = re.compile(r"\brun(?:s|ning)?[\s-]*out\b|\brunout\b", re.I)
# the last N stock reports (23-Nov: "between the last two stock reports" took ORDER BY report_date LIMIT 2 of the
# ledger rows - the same newest date twice)
_LAST_REPORTS = re.compile(r"\b(?:last|latest|recent|newest|previous|past|two|three|four|\d+)\s+(?:(?:two|three|four|"
                           r"five|\d+)\s+)?(?:stock\s+|inventory\s+)?reports\b", re.I)
# 23-Nov: items that ran out / were out of stock in a past period or now - an actual stock report, never the ML run-out
# estimate (25-Nov: ml_reorder_plan: the future, "will run out", "days left", "run-out date"). "no stock movement" / "no stock
# report" are not out of stock; "ran out of <something else>" is not about stock
_STOCK_OUT = re.compile(r"\bran\s+out\b(?!\s+of\s+(?!stock|inventor)\w)|\b(?:has|have|had)\s+(?:already\s+)?run\s+out\b"
                        r"|\bout\s+of\s+stock\b|\bstock[\s-]?outs?\b|\b(?:zero|no|nil|0|negative|empty)\s+(?:closing\s+)?"
                        r"(?:stock|inventory|balance)\b(?!\s+(?:movements?|transactions?|transfers?|purchases?|reports?|"
                        r"ledger|entr\w*|changes?|value\s+change))", re.I)
_STOCK_FUTURE = re.compile(r"\bwill\b|\bwould\b|\bgoing\s+to\b|\bgonna\b|\bsoon\w*|\bnext\b|\bupcoming\b|\bfuture\b"
                           r"|\bcoming\b|\bwithin\b|\bdays?\s+(?:of\s+\w+\s+)?left\b|\bdays\s+of\s+(?:stock|cover|"
                           r"inventory|supply)\b|\brun[\s-]*out\s+dates?\b|\brunout\b|\brunning\s+(?:out|low|short)\b"
                           r"|\babout\s+to\b|\blikely\b|\brisk\w*|\bexpect\w*|\bestimat\w*|\bforecast\w*|\bpredict\w*"
                           r"|\bproject\w*|\bre-?order\w*|\bhow\s+long\b|\bml\b|\bmachine\s+learning\b|\bmodels?\b"
                           r"|\bwhen\s+(?:will|would|do|does|should|might|could|can|is|are)\b", re.I)
_RUNS_OUT = re.compile(r"\bruns?[\s-]*out\b", re.I)               # "which items run out first": the future
_PAST_WORDS = re.compile(r"\b(?:did|didn'?t|has|have|had|hasn'?t|haven'?t|was|were)\b", re.I)
_YEAR = re.compile(r"\b(?:in|during|of|for|through|throughout)\s+(?:the\s+)?(?:year\s+)?((?:19|20)\d\d)\b", re.I)
_PROFIT = re.compile(r"\bprofit\w*|\bproft\w*|\bmargins?\b|\bmark[\s-]?ups?\b", re.I)
# 23-Nov: "active customers" = the master's is_active flag (not "customers with invoices")
_ACTIVE = re.compile(r"\b(?:in)?active\s+(?:customers?|clients?|buyers?|accounts?)\b", re.I)
# 23-Nov: items with no sales (not "in stock but no sales"): every item of the master, not only the ones in stock
_NO_SALES = re.compile(r"\b(?:no|zero|without)\s+(?:sales|invoices?|orders?)\b|\b(?:not|never)\s+(?:been\s+)?"
                       r"(?:sold|invoiced|ordered)\b|\b(?:did\s+not|didn'?t|have\s+not|haven'?t|has\s+not|hasn'?t)\s+"
                       r"(?:sell|sold|been\s+sold)\b|\bunsold\b|\bnon[\s-]?moving\b", re.I)
_ITEMS = re.compile(r"\b(?:products?|items?|skus?|finished\s+goods?|raw\s+materials?|materials?|parts?)\b", re.I)
# 23-Nov: a split by period ("quarter by quarter") - the answer gives each period, not only the highest and lowest
_EACH_PERIOD = re.compile(r"\b(quarter|month|year)s?[\s-]*(?:by|on|to)[\s-]*(?:quarter|month|year)\b"
                          r"|\b(?:each|every|per)\s+(?:sales\s+|fiscal\s+|financial\s+|calendar\s+)?(quarter|month|year)\b"
                          r"|\b(quarter|month)(?:ly|[\s-]*wise)\b", re.I)
# 23-Nov: exact calendar dates named in the question (01-May-2026, 1 May 2026, 2026-05-01)
_DAY_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[-\s/.]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
                       r"[-\s/.,]*(\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b", re.I)
# 23-Nov: two or more charts / graphs in one question ("2 line charts", "two graphs", "another chart", "one chart for
# ... and another for ...", typos like "chsrt" / "chrt" / "chat"); only a kind word may stand between the number and
# the chart ("2 line charts"; "the last 3 months chart" is one chart), and a number needs the plural ("top 5 bar chart")
_CHART = r"(?:ch[a-z]?r?ts?|gra?pha?s?|grpahs?|plots?|diagrams?|visuals?)\b"
_CHARTS = r"(?:ch[a-z]?r?ts|gra?pha?s|grpahs|plots|diagrams|visuals)\b"
_KINDS = (r"(?:(?:line|bar|pie|column|area|donut|scatter|stacked|grouped|horizontal|vertical|separate|different|"
          r"individual)[\s-]+){0,2}")
_MANY_CHARTS = re.compile(r"\b(?:[2-6]|two|three|four|five|six|multiple|several|separate|couple\s+of)\s+" + _KINDS
                          + _CHARTS + r"|\b(?:another|second|2nd)\s+" + _KINDS + _CHART, re.I)
_ONE_AND_ANOTHER = re.compile(r"\bone\b.{0,80}?\banother\b", re.I | re.S)
_ANY_CHART = re.compile(r"\b" + _CHART, re.I)
MOST_PERIOD_ROWS = 8    # more rows than this: the highest and the lowest (the answer rule), the rest in the table

_FORECAST_WORDS = re.compile(r"\b(?:fore?ca?st\w*|predict\w*|projection\w*|outlook)\b", re.I)
_FORECAST_TABLE = re.compile(r"\bml_sales_forecast\b", re.I)
# the sentence of agent.ML_RESULTS_NOTE about Cr (kept there; its example is swapped for one from the rows)
_CR_SENTENCE = re.compile(r"Write forecast amounts rounded in Cr.*?the exact numbers are in the table\.")
_CR_EXAMPLE = re.compile(r"\(e\.g\.[^)]*\)")
_FORECAST_COLUMN = re.compile(r"^(?:\w+_)?forecast_inr$", re.I)   # forecast_inr, total_forecast_inr ...
CRORE = 10 ** 7


# ------------------------------------------------------------------ dates
def fy_text(first):
    """2026 -> ('FY 2026-27', '2627', first day, last day)."""
    label, code, _, _ = period_check._fy(first)
    return label, code, datetime.date(first, 4, 1), datetime.date(first + 1, 3, 31)


def _day(value):
    return f"{value:%d-%b-%Y}"


def sales_month_of(day):
    """The sales month a date belongs to (the 21st of the previous month to the 20th, named after the month it ends
    in) -> (year, month)."""
    if day.day <= 20:
        return day.year, day.month
    return (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)


def _shift(year, month, months):
    """(year, month) moved by a number of months."""
    index = year * 12 + month - 1 + months
    return index // 12, index % 12 + 1


def sales_month_dates(year, month):
    """(first day, last day) of sales month (year, month): 21st of the previous month to the 20th."""
    before = _shift(year, month, -1)
    return datetime.date(before[0], before[1], 21), datetime.date(year, month, 20)


def month_name(year, month):
    return f"{datetime.date(year, month, 1):%b %Y}"


def last_complete_sales_month(limit):
    """The newest sales month that is over on `limit` (its 20th is on or before it) -> (year, month)."""
    year, month = sales_month_of(limit)
    return (year, month) if limit >= sales_month_dates(year, month)[1] else _shift(year, month, -1)


def fiscal_quarter(day):
    """(first year of the FY, quarter 1-4, first day, last day) of the FY quarter (calendar dates) a date is in."""
    first = period_check.financial_year(day)
    quarter = (day.month - 4) % 12 // 3 + 1
    start_month = (quarter - 1) * 3 + 4
    start = datetime.date(first + (start_month > 12), (start_month - 1) % 12 + 1, 1)
    after = _shift(start.year, start.month, 3)
    return first, quarter, start, datetime.date(after[0], after[1], 1) - datetime.timedelta(days=1)


# ------------------------------------------------------------------ the data end (kept a while)
DATA_END_SECONDS = 600       # like the Home page's numbers (home.CACHE_SECONDS): a new data load shows within 10 min
_kept = {}
_kept_lock = threading.Lock()


def data_end(today):
    """The newest invoice date (MAX(invoice_date), agent.invoice_data_dates) - kept DATA_END_SECONDS per day; None when
    MySQL cannot say (then nothing is kept and it is asked again next time). A test that sets its own data dates (another
    agent.invoice_data_dates) never gets another test's value."""
    source = agent.invoice_data_dates
    key = (today, id(source))
    now = time.monotonic()
    with _kept_lock:
        hit = _kept.get(key)
    if hit and now - hit[0] < DATA_END_SECONDS:
        return hit[1]
    dates = source()
    last = dates[1] if dates else None
    if last is not None:
        with _kept_lock:
            _kept.clear()
            _kept[key] = (now, last)
    return last


def clear_cache():
    """Forget the kept data end and the kept forecast levels / product groups (tests; a new data load)."""
    with _kept_lock:
        _kept.clear()
    agent.clear_kept_reads()


# ------------------------------------------------------------------ the SQL request's notes
def fy_line(question, today):
    """The FY line for "this year" / "last year" / "so far" questions ('' = none)."""
    text = question or ""
    if not (period_check.this_year_words(text) or period_check.last_year_said(text)):
        return ""  # also "this month so far" (the month's), "calendar year", "sales in 2026"
    first = period_check.financial_year(today)
    label, code, start, end = fy_text(first)
    last_label, last_code, last_start, last_end = fy_text(first - 1)
    line = (f"- this year / this financial year = {label} ({_day(start)} to {_day(end)}; so far = up to today, "
            f"CURDATE()): c.financial_year = '{code}'. Last year = {last_label} ({_day(last_start)} to "
            f"{_day(last_end)}): c.financial_year = '{last_code}' - never use '{last_code}' for this year.")
    if _MONTH_SPLIT.search(text):
        line += (f" Split by sales month: c.sales_year = '{code}' (sales months Apr {first} to Mar {first + 1}), "
                 f"ORDER BY c.sales_period_no.")
    return line


def _cut(name, start, end, last):
    """' - it has data only up to 31-Oct-2026 (incomplete)' when the data end cuts the period, ' - no invoice data
    yet (the data ends ...)' when it ends before it, '' otherwise (or when the data end is not known)."""
    if last is None or last >= end:
        return ""
    if last < start:
        return f"; {name} has no invoice data yet (the invoice data ends {_day(last)})"
    return f"; {name} has data only up to {_day(last)} (incomplete)"


def month_lines(question, today, end_of_data):
    """The lines for "last N months", "last / this month", "last / this quarter" and named months the data end cuts.
    end_of_data = a function giving the newest invoice date (asked only when a line needs it)."""
    text = question or ""
    lines = []
    wants_months = _LAST_MONTHS.search(text)
    this_year, this_month = sales_month_of(today)
    # a named month: only today's sales month and the one before it (the months a data load can still be cutting) -
    # an older month needs no data query here (the answer is told its real dates by agent.data_coverage_notes)
    recent = {month_name(this_year, this_month), month_name(*_shift(this_year, this_month, -1))}
    named = [] if re.search(r"calendar", text, re.I) else [
        name for name in agent.forecast_months_asked(text)[:3] if name in recent]
    if not (wants_months or _LAST_MONTH.search(text) or _THIS_MONTH.search(text) or _LAST_QUARTER.search(text)
            or _THIS_QUARTER.search(text) or named):
        return lines
    last = end_of_data()
    if wants_months:
        word = (wants_months.group(1) or "").lower()
        count = int(word) if word.isdigit() else _NUMBERS.get(re.sub(r"\s+", " ", word), 3)
        if 1 <= count <= MOST_MONTHS:
            limit = min(today, last) if last else today
            year, month = last_complete_sales_month(limit)
            first_year, first_month = _shift(year, month, -(count - 1))
            start, end = sales_month_dates(first_year, first_month)[0], sales_month_dates(year, month)[1]
            names = [month_name(*_shift(first_year, first_month, n)) for n in range(count)]
            span = names[0] if count == 1 else f"{names[0]} to {names[-1]}"
            data = f"; the invoice data ends {_day(last)}" if last else ""
            line = (f"- the last {count} months = the last {count} complete sales months up to "
                    f"{'the data end' if last and last < today else 'today'}: {span} ({_day(start)} to {_day(end)}"
                    f"{data})")
            if count <= 6:
                line += ": c.sales_month IN (" + ", ".join(f"'{n}'" for n in names) + ")"
            lines.append(line + ".")
    if _THIS_MONTH.search(text):
        start, end = sales_month_dates(this_year, this_month)
        name = month_name(this_year, this_month)
        lines.append(f"- this month = sales month {name} ({_day(start)} to {_day(end)}), so far = up to today"
                     f"{_cut(name, start, end, last)}.")
    if _LAST_MONTH.search(text):
        year, month = _shift(this_year, this_month, -1)
        start, end = sales_month_dates(year, month)
        name = month_name(year, month)
        lines.append(f"- last month = sales month {name} ({_day(start)} to {_day(end)}){_cut(name, start, end, last)}.")
    first, quarter, start, end = fiscal_quarter(today)
    if _THIS_QUARTER.search(text):
        label = f"Q{quarter} of {fy_text(first)[0]}"
        lines.append(f"- this quarter = {label} ({_day(start)} to {_day(end)}; calendar dates): c.financial_year = "
                     f"'{fy_text(first)[1]}' AND c.fiscal_quarter = {quarter}, so far = up to today"
                     f"{_cut(label, start, end, last)}.")
    if _LAST_QUARTER.search(text):
        first, quarter, start, end = fiscal_quarter(start - datetime.timedelta(days=1))
        label = f"Q{quarter} of {fy_text(first)[0]}"
        lines.append(f"- last quarter = {label} ({_day(start)} to {_day(end)}; calendar dates): c.financial_year = "
                     f"'{fy_text(first)[1]}' AND c.fiscal_quarter = {quarter}{_cut(label, start, end, last)}.")
    for name in named:
        try:
            month = datetime.datetime.strptime(name, "%b %Y").date()
        except ValueError:
            continue
        start, end = sales_month_dates(month.year, month.month)
        if last and start <= last < end:  # only a month the data end cuts
            lines.append(f"- {name} = sales month {_day(start)} to {_day(end)}{_cut(name, start, end, last)}.")
    return lines


def quarter_lines(question, today, end_of_data):
    """The lines for a quarter named with its year: "Q1 of FY 2025-26", "FY26 Q3", "Q2 of this year", "Q3 2026"
    (period_check.named_quarters; "this / last quarter" are month_lines'). 23-Nov (local model): "what were our sales
    in Q1 of FY 2025-26?" was filtered 01-Jan-2026 to 31-Mar-2026 (the calendar Q1 = Q4 of FY 2025-26). The data end
    is asked only for a quarter from the last one on (one a data load can still be cutting)."""
    text = question or ""
    first, quarter, start, _ = fiscal_quarter(today)
    before = fiscal_quarter(start - datetime.timedelta(days=1))
    said = ({(first, quarter)} if _THIS_QUARTER.search(text) else set()) | (
        {before[:2]} if _LAST_QUARTER.search(text) else set())
    quarters = [q for q in period_check.named_quarters(text, today) if q[:2] not in said]
    if not quarters:
        return []
    last = end_of_data() if any(end >= before[2] for _, _, _, end, _ in quarters) else None
    lines = []
    for first, number, start, end, as_fy in quarters:
        label = f"Q{number} of {fy_text(first)[0]}"
        head = label if as_fy else f"Q{number} {start.year} = {label}"
        so_far = ", so far = up to today" if start <= today <= end else ""
        lines.append(f"- {head} ({_day(start)} to {_day(end)}; calendar dates): c.financial_year = "
                     f"'{fy_text(first)[1]}' AND c.fiscal_quarter = {number}{so_far}{_cut(label, start, end, last)}.")
    return lines + ["- quarters are FY quarters: Q1 = Apr-Jun, Q2 = Jul-Sep, Q3 = Oct-Dec, Q4 = Jan-Mar (never "
                    "calendar_quarter unless the question says \"calendar\"). A quarter's total = one SUM over that "
                    "filter with MIN / MAX(c.full_date) as its dates - no split by month or by anything the question "
                    "does not ask for."]


def product_line(question):
    """The product-code line for a list / ranking of products ('' = none)."""
    text = _PRODUCT_GROUPS.sub(" ", question or "")
    if _PRODUCTS.search(text) and _RANKING.search(text) and not _PAIRS.search(text):
        return ("- a list of products: SELECT p.product_code next to p.product_description, so the answer can give "
                "each product's code with its name.")
    return ""


def stock_line(question, today=None, report_dates=None, ml_question_rule=False):
    """The stock-report line for a question about stock held ('' = none). 23-Nov (local model): "how much stock do we
    have of each?" and "how much of FG00542 do we have in stock?" gave the right quantities but never said which stock
    report they are from - one read dim_products.in_stock_qty (the item master export), the other selected no
    report_date (so answer_verify check 4 could not ask for it).
    23-Nov: a question about items that ran out / were out of stock in a past period or now (past_stock_out) also gets
    the stock report(s) of that period and how to count them (stock_out_text; report_dates = a function giving the
    stock reports' dates, asked only for such a question)."""
    text = question or ""
    out = past_stock_out(text)
    if not out and (not _STOCK.search(text) or _RUN_OUT.search(text) or _REORDER.search(text)):
        return ""
    line = ("- stock numbers come from a stock report (fact_stock_ledger; right now / current = the newest report_date), "
            "never from dim_products.in_stock_qty (an old item master export): SELECT sl.report_date with them, so the "
            "answer can say which stock report they are from.")
    if _LAST_REPORTS.search(text):
        line += (" The last N stock reports = SELECT DISTINCT report_date FROM fact_stock_ledger ORDER BY report_date "
                 "DESC LIMIT N (without DISTINCT the ledger's rows give the newest date N times); select each "
                 "report's date as a column (e.g. older_report_date, newer_report_date) so the answer names them.")
    if out:
        line += " " + stock_out_text(text, today or agent.today(), report_dates, ml_question_rule)
    return line


# ------------------------------------------------------------------ 23-Nov: out of stock in the past / now
# (local model, 23-Nov-2026: "which items ran out of stock in October 2026?" was answered from ml_stock_runout - the ML
# estimate of when items WILL run out - while the stock report of 31-Oct-2026 has no item with stock 0 or less;
# 25-Nov: that table is replaced by the raw-material reorder plan, the same trap)
STOCK_REPORTS_SQL = "SELECT DISTINCT report_date FROM fact_stock_ledger ORDER BY report_date"
MOST_NAMED_PERIODS = 4
_RUNOUT_TABLE = re.compile(r"\bml_(?:reorder_plan|material_forecast)\b", re.I)


def past_stock_out(question):
    """True when the question asks which items ran out / were out of stock / had zero stock in a past period or now
    (an actual stock report); False for the future ("will run out", "days left", "run-out date", "running out", an ML
    estimate), for a question that asks both, and for stock movements / stock held."""
    text = question or ""
    if not _STOCK_OUT.search(text) or _STOCK_FUTURE.search(text):
        return False
    return not (_RUNS_OUT.search(text) and not _PAST_WORDS.search(text))


def stock_report_dates():
    """The stock reports' dates (DISTINCT fact_stock_ledger.report_date, oldest first), read from MySQL and kept a
    while (agent._kept_read; qn.clear_cache forgets them); [] when MySQL cannot say."""
    def read():
        try:
            rows = warehouse.run_select(agent.check_sql(STOCK_REPORTS_SQL, warehouse.allowed_tables()))["rows"]
        except Exception:  # noqa: BLE001 - a note is a help: without the dates it names none
            log.warning("stock report dates not read", exc_info=True)
            return []
        return [row[0] for row in rows if row and isinstance(row[0], datetime.date)]
    return agent._kept_read("stock_reports", warehouse.run_select, read)


def _named_days(text):
    """The calendar days the question names (01-May-2026, 1 May 2026, 2026-05-01), each once, in order."""
    days = []
    for found in _DAY_DATE.finditer(text or ""):
        try:
            if found.group(1):
                day = datetime.datetime.strptime(f"{found.group(1)} {found.group(2)[:3]} {found.group(3)}",
                                                 "%d %b %Y").date()
            else:
                day = datetime.date(int(found.group(4)), int(found.group(5)), int(found.group(6)))
        except ValueError:
            continue
        if day not in days:
            days.append(day)
    return days


def _calendar_month(year, month):
    """(label 'Oct 2026', first day, last day) of a calendar month."""
    after = _shift(year, month, 1)
    return month_name(year, month), datetime.date(year, month, 1), datetime.date(*after, 1) - datetime.timedelta(days=1)


def stock_out_periods(question, today):
    """[(label, first day, last day)] of the past period(s) a stock-out question names - calendar days, else calendar
    months with their year ('end of September 2026' = Sep 2026), else last / this month (calendar, from today), else
    years ('in 2025'); [] = none named: now, the newest stock report."""
    text = question or ""
    days = _named_days(text)
    if days:
        return [(_day(day), day, day) for day in days[:MOST_NAMED_PERIODS]]
    periods = []
    for name in agent.forecast_months_asked(text)[:MOST_NAMED_PERIODS]:
        month = datetime.datetime.strptime(name, "%b %Y").date()
        periods.append(_calendar_month(month.year, month.month))
    if periods:
        return periods
    if _LAST_MONTH.search(text):
        periods.append(_calendar_month(*_shift(today.year, today.month, -1)))
    if _THIS_MONTH.search(text):
        periods.append(_calendar_month(today.year, today.month))
    if periods:
        return periods
    years = []
    for year in _YEAR.findall(text):
        if int(year) not in years:
            years.append(int(year))
    return [(str(year), datetime.date(year, 1, 1), datetime.date(year, 12, 31)) for year in years[:MOST_NAMED_PERIODS]]


def _report_list(dates):
    return "report_date IN (" + ", ".join(f"'{day:%Y-%m-%d}'" for day in dates) + ")"


def stock_out_text(question, today, report_dates=None, ml_question_rule=False):
    """The stock-out instruction: the stock report(s) of the period the question names (from the data: report_dates()
    or stock_report_dates()), cumulative_qty <= 0 of their 'Closing balance' rows, one row per report, never
    the ML reorder plan. Shared by the note (stock_line) and the SQL check's send-back (stock_out_problem)."""
    periods = stock_out_periods(question, today)
    dates = sorted((report_dates or stock_report_dates)() or [])
    when = "now" if not periods else " and ".join(f"{'on' if first == last else 'in'} {label}"
                                                  for label, first, last in periods)
    if not dates:  # MySQL could not say: the instruction without the dates
        reports = ("the newest stock report (MAX(report_date))" if not periods
                   else "the stock report(s) dated in that period (SELECT DISTINCT report_date FROM fact_stock_ledger)")
    elif not periods:
        reports = f"the newest stock report, {_day(dates[-1])}: {_report_list(dates[-1:])}"
    else:
        picked = sorted({day for day in dates for _, first, last in periods if first <= day <= last})
        if picked:
            reports = (f"the stock report{'s' if len(picked) > 1 else ''} of that period, "
                       f"{', '.join(_day(day) for day in picked)}: {_report_list(picked)}")
        else:
            start, end = min(first for _, first, _ in periods), max(last for _, _, last in periods)
            near = [day for day in (max((d for d in dates if d < start), default=None),
                                    min((d for d in dates if d > end), default=None)) if day]
            reports = (f"no stock report is dated {when} - say so; the nearest report"
                       f"{'s' if len(near) > 1 else ''}: {', '.join(_day(day) for day in near)}: {_report_list(near)}")
    text = (f"Out of stock {when} = what already happened, from the stock report (never the ML run-out estimate): "
            f"{reports}. Read the 'Closing balance' rows (dim_stock_movement_types.movement_type) of fact_stock_ledger "
            "of that report_date: out of stock = cumulative_qty <= 0. One row per report, also when no item is out: "
            "SELECT sl.report_date, SUM(sl.cumulative_qty <= 0) AS out_of_stock_items, COUNT(*) AS items_in_report, "
            "GROUP_CONCAT(CASE WHEN sl.cumulative_qty <= 0 THEN p.product_code END) AS out_of_stock_codes ... GROUP BY "
            "sl.report_date - the answer names the report date and says plainly when no item was out of stock. Never "
            "ml_reorder_plan / ml_material_forecast (ML estimates of the future) for this question.")
    if ml_question_rule:
        text += " It is past data: answer it here with SQL, never ML_QUESTION."
    return text


def stock_out_problem(question, sql, today, report_dates=None, ml_question_rule=False):
    """The send-back of lc/graph.py check_sql ('' = none): a past / present stock-out question (past_stock_out) whose
    SQL reads the ML reorder plan (ml_reorder_plan / ml_material_forecast). Never for a future question or one that
    asks both."""
    found = _RUNOUT_TABLE.search(sql or "")
    if not found or not past_stock_out(question):
        return ""
    return (f"the query reads {found.group(0).lower()} - an ML estimate of when raw materials WILL run out - but the "
            "question asks which items were out of stock, an actual stock report. "
            + stock_out_text(question, today, report_dates, ml_question_rule))


# ------------------------------------------------------------------ 25-Nov: the raw-material reorder plan
# ml/reorder_plan.py replaced the stock run-out of finished goods (ml_stock_runout) by a reorder plan of the RAW
# MATERIALS (ml_reorder_plan) and their use forecast (ml_material_forecast). Its dates count from the stock report
# (31-Oct-2026), so many run-out / order-by dates are already past on today's date; finished goods have no estimate.
_REORDER = re.compile(r"\bre-?order\w*|\bsafety\s+stock\b|\border[\s-]?by\s+dates?\b|\bstock\s+cover\b|\brunout\b"
                      r"|\bdays?\s+(?:of\s+(?:stock|cover|inventory|supply)|(?:of\s+\w+\s+)?left)\b"
                      r"|\brun(?:s|ning)?[\s-]*(?:out|low|short)\b|\bout\s+of\s+stock\s+(?:soon|next|by|in|within)\b"
                      r"|\b(?:be|go|goes|going|get|getting)\s+out\s+of\s+stock\b|\bhow\s+long\b.*\b(?:stock|inventory)\b",
                      re.I | re.S)
_MATERIALS = re.compile(r"\b(?:raw[\s-]*)?materials?\b|\brm\d", re.I)
_AHEAD = re.compile(r"\b(?:will|next|coming|upcoming|future)\b", re.I)
_FINISHED = re.compile(r"\bfinished[\s-]*goods?\b|\bfg\d|\bproducts?\b|\bpumps?\b", re.I)


def reorder_line(question):
    """The reorder-plan line for raw materials running out / to reorder / days of stock left / their use ahead
    ('' = none; never for items out of stock in the past / now: past_stock_out, the stock report's)."""
    text = question or ""
    if past_stock_out(text):
        return ""
    reorder = _REORDER.search(text)
    use_ahead = _MATERIALS.search(text) and (_FORECAST_WORDS.search(text) or _AHEAD.search(text))
    if not (reorder or use_ahead):
        return ""
    line = ("- the ML reorder plan is of RAW MATERIALS only: ml_reorder_plan (one row per material: risk_priority - "
            "ORDER BY priority_rank, stock_cover_days for the most urgent -, reorder_qty > 0 = to reorder, "
            "reorder_value INR, runout_date, order_by_date) and ml_material_forecast (use per material and month). "
            "SELECT report_date: its dates count from that stock report, not today - a runout_date / order_by_date "
            "before today = already run out unless new stock arrived / the order is late.")
    if _FINISHED.search(text) and not _MATERIALS.search(text):
        line += (" It has no finished goods: for finished goods say no run-out estimate exists and give their stock "
                 "of the newest stock report (fact_stock_ledger).")
    return line


def profit_line(question):
    """The 'profit is not in the data' line for a profit / margin of ONE period ('' = none; a profit % between two
    periods is answered with the revenue growth, agent.profit_comparison). 23-Nov (local model): "what is our profit
    margin this year" got a revenue query (status ok) instead of the NO_DATA reply the SQL rules ask for."""
    text = question or ""
    if not _PROFIT.search(text) or agent.profit_comparison(text):
        return ""
    return ("- profit / margin is not in ss_gold (selling prices only, not the cost of the items sold): if the question "
            "asks only for a profit or margin, reply with the NO_DATA line (and a TRY line) - never a revenue query; "
            "anything else it asks for gets its SQL and the MISSING line for profit.")


def active_line(question):
    """The 'active = is_active' line for active / inactive customers ('' = none). 23-Nov (local model): "How many of
    our active customers have not bought anything from us this financial year?" counted every customer with an
    invoice ever (4,074) instead of the customer master's active customers (4,885) - and counted credit notes as
    buying."""
    if not _ACTIVE.search(question or ""):
        return ""
    return ("- active customers = dim_customers.is_active = 'Y' (the customer master: every active customer, bought or "
            "not; CHAR 'Y' / 'N'), never 'customers with invoices'; bought = document_type = 'INVOICE' rows (a credit "
            "note is no purchase); the Unknown customer (-1) is no customer.")


def no_sales_line(question):
    """The 'every item of the master' line for items with no sales ('' = none; not when the question is about stock
    held - "in stock but no sales" starts from the stock report). 23-Nov (local model): "Which finished goods had no
    sales between 01-May-2026 and 31-Oct-2026?" counted only the finished goods in stock (12) instead of all of the
    product master's (730)."""
    text = question or ""
    if not (_NO_SALES.search(text) and _ITEMS.search(text)) or _STOCK.search(text):
        return ""
    return ("- items with no sales = every item of the product master (dim_products, its item_group when one is named) "
            "with NOT EXISTS an invoice line in the period - not only the items in stock (the question does not ask "
            "about stock); give their count with COUNT(*) OVER () (a list stops at 500 rows).")


def exact_dates_line(question):
    """The 'use the dates as given' line when the question names calendar days ('' = none). 23-Nov (local model):
    "... between 01-May-2026 and 31-Oct-2026?" was widened to the sales periods around those days (21-Apr-2026 to
    20-Nov-2026: 697 finished goods instead of 730)."""
    days = []
    for found in _DAY_DATE.finditer(question or ""):
        try:
            if found.group(1):
                day = datetime.datetime.strptime(f"{found.group(1)} {found.group(2)[:3]} {found.group(3)}",
                                                 "%d %b %Y").date()
            else:
                day = datetime.date(int(found.group(4)), int(found.group(5)), int(found.group(6)))
        except ValueError:
            continue
        if day not in days:
            days.append(day)
    if not days:
        return ""
    named = " and ".join(_day(day) for day in days[:4])
    given = ", ".join(f"'{day:%Y-%m-%d}'" for day in days[:4])
    one = len(days) == 1
    return (f"- {named} {'is an exact calendar date' if one else 'are exact calendar dates'}: use "
            f"{'it' if one else 'them'} as given ({given} on invoice_date / report_date / order_date) - never "
            f"widen {'it to the sales period around it' if one else 'them to the sales periods around them'} "
            "(sales_period_start / sales_period_end).")


def charts_line(question):
    """The 'one value column, a series per chart' line when the question asks for two or more charts ('' = none).
    23-Nov (local model): "Create 2 line charts: one for last 6 months sales and another for last month day-wise
    sales" came back as label | period_start | period_end | net_sales_inr | daily_sales_inr - one value column per
    chart (each half empty) and the month name repeated as the label of every daily row, so the page could not split
    it into two charts."""
    text = question or ""
    if not (_MANY_CHARTS.search(text) or (_ANY_CHART.search(text) and _ONE_AND_ANOTHER.search(text))):
        return ""
    return ("- several charts: ONE value column for all (UNION ALL), each chart's name in a series column, a different "
            "label on every row of a chart (e.g. month or date); CHART line: value / label / series = these.")


SCOPE_MONTHS = 6   # the actual sales given instead of a forecast that does not exist: the last 6 complete sales months


def _forecast_scope(question):
    """(scope, levels) of a forecast question that asks what ml_sales_forecast has no forecast of (agent.forecast_scope:
    units per customer / place, a product for a customer / place, sales persons, an item code without forecast rows) -
    ({}, {}) for any other question (no read at all unless it is a future question with such a word)."""
    text = question or ""
    if not (agent.future_asked(text) and agent.may_ask_beyond_forecast(text)):
        return {}, {}
    levels = agent.kept_forecast_levels()
    return agent.forecast_scope(text, levels), levels


def _span(months):
    return months[0] if len(months) == 1 else f"{months[0]} to {months[-1]}"


def forecasts_text(levels, codes=False):
    """The forecasts that exist, all three levels (agent.forecasts_text)."""
    return agent.forecasts_text(levels)


def forecast_scope_line(question, today, end_of_data):
    """23-Nov (demo, local model): "how many coolant pumps will be sold in next 6 months" got the company's TOTAL
    forecast called "the forecast for coolant pump sales". 24-Nov: the multivariate forecast has units per product (so
    coolant pumps = the SUM of their products' rows); for a forecast question that asks what still has no forecast
    (units per customer / place, a product for a customer / place, sales persons, an item code without forecast rows):
    which forecasts exist and what to answer instead - the actual sales of the last 6 complete sales months up to the
    data end ('' = none)."""
    scope, levels = _forecast_scope(question)
    if not scope:
        return ""
    asked = agent.scope_text(scope)
    if agent.actuals_asked(question):
        actual = "the actual sales the question asks"
    else:
        last = end_of_data()
        year, month = last_complete_sales_month(min(today, last) if last else today)
        first = _shift(year, month, -(SCOPE_MONTHS - 1))
        actual = (f"the actual sales of {agent.scope_subject(scope)} of the last {SCOPE_MONTHS} complete sales "
                  f"months ({month_name(*first)} to {month_name(year, month)})")
    return (f"- forecasts (ml_sales_forecast): {forecasts_text(levels)}. No forecast of {asked}: say so and give "
            f"{actual}, labelled as actual - never another level's or item's forecast as that.")


# 23-Nov / 24-Nov: a ranking ahead (agent.products_ranked_ahead / customers_ranked_ahead) - the top N asked, the months
# asked, a value word
_TOP_N = re.compile(r"\btop[\s-]*(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
_NEXT_PERIOD = re.compile(r"\b(?:next|coming|upcoming)\s+(?:(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|"
                          r"eleven|twelve)\s+)?(?:sales\s+)?(months?|quarters?|years?)\b", re.I)
_VALUE_WORDS = re.compile(r"\b(?:inr|rupees?|revenue|values?|amounts?|turnover|crores?|cr|lakhs?|worth)\b", re.I)


def _number(word):
    return int(word) if word.isdigit() else {"one": 1, **_NUMBERS}.get(word.lower())


def _months_ahead(question):
    """The months a question asks ahead ("next 6 months" 6, "next quarter" 3, "next year" 12), None when it names
    none."""
    found = _NEXT_PERIOD.search(question or "")
    if not found:
        return None
    count = _number(found.group(1)) if found.group(1) else 1
    return (count or 1) * {"m": 1, "q": 3, "y": 12}[found.group(2)[0].lower()]


def _ranked_ahead(question, today=None):
    """(levels, level, the forecast months that answer it, the 'covers only' words) of a ranking of products
    ('PRODUCT') or customers ('CUSTOMER') ahead, (None, '', [], '') for any other question."""
    if agent.products_ranked_ahead(question):
        level = "PRODUCT"
    elif agent.customers_ranked_ahead(question):
        level = "CUSTOMER"
    else:
        return None, "", [], ""
    levels = agent.kept_forecast_levels()
    months, asked = levels.get(level) or [], _months_ahead(question)
    if not months:
        return None, "", [], ""
    # 09-Dec: the months ahead count from today's sales month (forecast_months_line)
    found = asked_forecast_months(question, today or agent.today())
    if found:
        (year, month), count, _how = found
        wanted = [month_name(*_shift(year, month, i)) for i in range(count)]
        kept = [m for m in wanted if m in months]
        if kept:
            only = f" - it covers only these months, not the {count} asked" if len(kept) < count else ""
            return levels, level, kept, only
    if asked and asked < len(months):
        return levels, level, months[:asked], ""
    only = f" - it covers only these months, not the {asked} asked" if asked and asked > len(months) else ""
    return levels, level, months, only


def top_products_line(question, today, end_of_data):
    """24-Nov: "how many will our top products sell in the next 6 months" - a ranking ahead (products or customers):
    each one's ML forecast summed over the months asked, from its own level of ml_sales_forecast ('' = none).
    Products: units (SUM(forecast_units)) unless the question asks a value; customers: INR."""
    levels, level, months, only = _ranked_ahead(question, today)
    if levels is None:
        return ""
    thing = "product" if level == "PRODUCT" else "customer"
    found = _TOP_N.search(question or "")
    count = _number(found.group(1)) if found else None
    top = f"top {count} {thing}{'' if count == 1 else 's'}" if count else f"top {thing}s"
    if level == "PRODUCT" and not _VALUE_WORDS.search(question or ""):
        measure = "units: SUM(forecast_units), SUM(low_units), SUM(high_units), and SUM(forecast_inr)"
    else:
        measure = "INR: SUM(forecast_inr), SUM(low_inr), SUM(high_inr)"
    key = "product_code, product_description" if level == "PRODUCT" else "customer_id, customer_name"
    limit = f" LIMIT {count}" if count else ""
    return (f"- {top} ahead: ml_sales_forecast level = '{level}', each {thing}'s forecast summed over "
            f"{_span(months)} ({measure}), GROUP BY {key}, ORDER BY the summed forecast DESC{limit}; labelled ML "
            f"forecast, naming those months{only}.")


# 09-Dec: the months of a forecast question count from TODAY's sales month, not from the first forecast month (the data
# ends 31-Oct, so the forecast starts Nov 2026 - already over on 09-Dec). "current month to next 4 months sales" got
# only Dec 2026 (the "this month so far" line and no forecast months); the user's rule: "next 6 months" = this sales
# month and the 5 after it (Dec 2026 ...), "this month to the next 4" = 5 months, "next month" = the one after this.
# The line names the exact months (sales_month IN (...)) and what the forecast does not cover.
_CURRENT = r"(?:this|current|curr?e?n?t|crnt|present)"
_COUNT = r"(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_THIS_TO_NEXT = re.compile(rf"\b{_CURRENT}\s+(?:sales\s+)?month\s*(?:to|till|until|through|thru|and|plus|\+|-|&)\s*"
                           rf"(?:the\s+)?(?:next|coming|upcoming)\s+{_COUNT}\s+(?:sales\s+)?months?\b", re.I)
_NEXT_MONTHS = re.compile(rf"\b(?:next|coming|upcoming)\s+(?:{_COUNT}\s+)?(?:sales\s+)?(months?|quarters?)\b", re.I)
_THIS_ONLY = re.compile(rf"\b{_CURRENT}\s+(?:sales\s+)?month\b(?!s)", re.I)


def asked_forecast_months(question, today):
    """(first (year, month), how many, how it was asked) of the months a forecast question asks, counted from today's
    sales month; None when it names none. "next 6 months" = this month + 5; "this month to the next 4" = this + 4;
    "next quarter" = this month + 2; "next month" = the month after this one; "this month" = this one."""
    text = question or ""
    current = sales_month_of(today)
    found = _THIS_TO_NEXT.search(text)
    if found:
        n = _number(found.group(1)) or 1
        return current, n + 1, f"this sales month and the next {n}"
    found = _NEXT_MONTHS.search(text)
    if found:
        number, unit = found.group(1), found.group(2)[0].lower()
        if unit == "m" and not number:
            return _shift(*current, 1), 1, "next month = the one after this sales month"
        count = (_number(number) if number else 1) * (3 if unit == "q" else 1)
        return current, count, f"the next {count} months, counted from this sales month"
    if _THIS_ONLY.search(text):
        return current, 1, "this sales month"
    return None


def forecast_months_line(question, today):
    """09-Dec: the exact forecast months of a future question ('' = none or not a sales forecast question): from
    today's sales month (asked_forecast_months), only the months ml_sales_forecast has, and what it does not cover."""
    text = question or ""
    if not agent.future_asked(text) or _MATERIALS.search(text) or _REORDER.search(text):
        return ""
    asked = asked_forecast_months(text, today)
    if not asked:
        return ""
    (year, month), count, how = asked
    have = (agent.kept_forecast_levels() or {}).get("TOTAL") or []
    if not have:
        return ""
    wanted = [month_name(*_shift(year, month, i)) for i in range(count)]
    used = [m for m in wanted if m in have]
    missing = [m for m in wanted if m not in have]
    now = month_name(*sales_month_of(today))
    line = (f"- forecast months asked ({how}; today {_day(today)} is in sales month {now}): {_span(wanted)}. ")
    if not used:
        return line + (f"None of them is forecast (ml_sales_forecast covers {_span(have)}): say so plainly, naming "
                       "the months that are forecast.")
    listed = ", ".join(f"'{m}'" for m in used)
    line += (f"Use exactly f.sales_month IN ({listed}) - not horizon_months, not LIMIT from the first forecast month "
             "- one row per month, the months added up, named in the answer")
    if missing:
        line += f"; {_span(missing)} {'is' if len(missing) == 1 else 'are'} not forecast - say so"
    over = [m for m in have if m not in wanted and have.index(m) < have.index(used[0])]
    if over:
        line += f"; {_span(over)} is already over (not asked)"
    return line + "."


def sql_notes(question, today, end_of_data=None, ml_question_rule=False, report_dates=None):
    """The lines of the SQL request's "For this question:" block ([] = none).
    ml_question_rule: the request has the ML_QUESTION rule (agent.ML_QUESTION_NOTE: a question without the ML help) -
    the AI replies ML_QUESTION to a forecast / reorder question, which is then (09-Dec) asked again with the ML help,
    so this request gets no reorder_line, forecast_scope_line ("give the actual sales instead" would answer it here)
    or top_products_line; the ML help's request gets them.

    report_dates: a function giving the stock reports' dates (stock_report_dates when None; asked only for a question
    about items out of stock in the past / now)."""
    end_of_data = end_of_data or (lambda: data_end(today))
    lines = ([fy_line(question, today)] + month_lines(question, today, end_of_data)
             + quarter_lines(question, today, end_of_data)
             + [product_line(question), stock_line(question, today, report_dates, ml_question_rule),
                profit_line(question), active_line(question),
                no_sales_line(question), exact_dates_line(question), charts_line(question),
                "" if ml_question_rule else reorder_line(question),
                "" if ml_question_rule else forecast_scope_line(question, today, end_of_data),
                "" if ml_question_rule else top_products_line(question, today, end_of_data),
                "" if ml_question_rule else forecast_months_line(question, today)])
    if lines[-1]:  # 09-Dec: a forecast question's months replace the "this month so far" (actual sales) line
        lines = [line for line in lines if not line.startswith("- this month = ")]
    return [line for line in lines if line]


# ------------------------------------------------------------------ the answer request's notes
def _table(text):
    """(columns, first row) of the answer request's table text ('a | b' lines); ([], []) when there is none."""
    lines = (text or "").split("\n")
    if len(lines) < 2 or not lines[1].strip():
        return [], []
    columns = [c.strip() for c in lines[0].split(" | ")]
    row = [v.strip() for v in lines[1].split(" | ")]
    return (columns, row) if len(row) == len(columns) else (columns, [])


def _crore(value):
    """'534,887,655.19' -> '53.5' (Cr), None when it is not a number."""
    try:
        return f"{float(value.replace(',', '')) / CRORE:,.1f}"
    except (AttributeError, ValueError):
        return None


def forecast_line(question, sql, columns, row):
    """The Cr line of a forecast answer ('' = none): agent.ML_RESULTS_NOTE's sentence, its example from the rows."""
    if not (_FORECAST_WORDS.search(question or "") or _FORECAST_TABLE.search(sql or "")):
        return ""
    found = _CR_SENTENCE.search(agent.ML_RESULTS_NOTE)
    sentence = found.group(0) if found else "Write forecast amounts rounded in Cr - the exact numbers are in the table."
    values = dict(zip(columns, row))
    # 23-Nov: the forecast column may be named otherwise (total_forecast_inr in the "top customer in a future month"
    # example) - without it the rule's own example amount was copied into the answer ("about INR 53.5 Cr" for 53.7)
    column = next((c for c in ("forecast_inr", *columns) if _FORECAST_COLUMN.search(c or "") and values.get(c)), None)
    amount = _crore(values.get(column)) if column else None
    if amount:
        low = _crore(next((values[c] for c in columns if c.endswith("low_inr") and values.get(c)), None))
        high = _crore(next((values[c] for c in columns if c.endswith("high_inr") and values.get(c)), None))
        example = f"(e.g. {values[column]} = about INR {amount} Cr" + (f", range {low} - {high} Cr)"
                                                                      if low and high else ")")
        sentence = _CR_EXAMPLE.sub(lambda _: example, sentence, count=1)
    return "- " + sentence


def product_answer_line(columns, row):
    """The 'name each product with its code' line when the rows have product codes ('' = none)."""
    if "product_code" not in columns:
        return ""
    values = dict(zip(columns, row))
    name = next((values[c] for c in ("product_description", "product_name", "product") if values.get(c)), "")
    example = f", e.g. {name} ({values['product_code']})" if name and values.get("product_code") else ""
    return f"- name each product with its code{example}."


def _row_count(note, table):
    """The number of rows of the result: the answer request's note ("7 row(s)"), else the table's lines."""
    found = re.match(r"\s*(\d+) row", note or "")
    if found:
        return int(found.group(1))
    lines = (table or "").split("\n\n")[0].split("\n")
    return max(0, len([line for line in lines if line.strip()]) - 1)


def each_period_line(question, count):
    """The 'give every period' line when the question asks for a split by period and the rows are few ('' = none).
    23-Nov (local model): "How did our sales grow quarter by quarter over the last two financial years?" got the
    highest and the lowest quarter only (the rule for more than 4 rows), not the 7 quarters asked for."""
    found = _EACH_PERIOD.search(question or "")
    if not found or not 2 <= count <= MOST_PERIOD_ROWS:
        return ""
    period = next(word for word in found.groups() if word).lower()
    return (f"- the question asks for each {period}: give every row's {period} with its amount as in the rows (all "
            f"{count} rows, short) - not only the highest and the lowest; this replaces the 'more than 4 rows' rule.")


def no_forecast_line(question, sql):
    """23-Nov: the answer of a forecast question that asks what has no forecast (forecast_scope_line): say so plainly,
    and never call forecast rows of another level / item, or actual rows, the forecast asked ('' = none)."""
    scope, levels = _forecast_scope(question)
    if not scope:
        return ""
    asked = agent.scope_text(scope)
    rows = ("these ml_sales_forecast rows are not that forecast - never call them so" if _FORECAST_TABLE.search(sql or "")
            else "the rows are actual sales - call them actual, never a forecast")
    return (f"- there is no forecast of {asked} (forecasts: {forecasts_text(levels)}): say so plainly first; "
            f"{rows}.")


def top_products_answer_line(question, sql):
    """The answer of a ranking ahead (top_products_line): each one's ML forecast summed over its months, with the
    range, naming the months ('' = none)."""
    levels, level, months, only = _ranked_ahead(question)
    if levels is None:
        return ""
    thing = "product" if level == "PRODUCT" else "customer"
    if not _FORECAST_TABLE.search(sql or ""):
        return "- the rows are actual sales - call them actual; the ML forecast is not in these rows."
    units = " in units" if level == "PRODUCT" and not _VALUE_WORDS.search(question or "") else ""
    return (f"- give each {thing}'s ML forecast{units} summed over {_span(months)} with its range (low - high), and "
            f"say these months{only}.")


def answer_notes(question, sql, table, note=""):
    """The lines of the answer request's "For this answer:" block ([] = none)."""
    columns, row = _table(table)
    lines = [no_forecast_line(question, sql), top_products_answer_line(question, sql),
             forecast_line(question, sql, columns, row),
             product_answer_line(columns, row), each_period_line(question, _row_count(note, table))]
    return [line for line in lines if line]


# ------------------------------------------------------------------ the hook (lc.calls.LcRequest.inputs)
_WRITTEN_OUT = re.compile(r"^Written out in full: (.*)\)\s*$", re.S)


def asked_text(question_value):
    """The user's question (and the full one it was written out as) from the SQL request's {question} value: graph
    pick_schema adds the app's own notes after it, each starting with "\\n(" - those are not the user's words."""
    parts = str(question_value or "").split("\n(")
    asked = [parts[0]]
    for part in parts[1:]:
        found = _WRITTEN_OUT.match(part)
        if found:
            asked.append(found.group(1))
    return " ".join(asked)


def with_notes(chain, values):
    """The values of an SQL / answer request with this question's notes added ('earlier' ends with the SQL block,
    right before "Question:"; 'documents' ends with the answer block). Other requests, or no note: as they are."""
    try:
        if chain == "sql" and "question" in values and "earlier" in values:
            lines = sql_notes(asked_text(values["question"]), agent.today(),
                              ml_question_rule=agent.ML_QUESTION_NOTE in str(values["question"]))
            if lines:
                return {**values, "earlier": f"{values['earlier']}{HEADING}\n" + "\n".join(lines) + "\n"}
        elif chain == "answer" and "question" in values and "documents" in values:
            question = f"{values['question']} {values.get('understood') or ''}"
            lines = answer_notes(question, values.get("sql"), values.get("table"), values.get("note"))
            if lines:
                return {**values, "documents": f"{values['documents']}\n\n{ANSWER_HEADING}\n" + "\n".join(lines)}
    except Exception:  # a note is a help, never a reason to fail the question
        log.warning("Question notes could not be worked out - the request goes without them", exc_info=True)
    return values
