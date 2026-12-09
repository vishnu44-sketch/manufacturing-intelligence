"""A "this year" / "last year" question whose SQL filters a CALENDAR year is sent back once.

19-Nov-2026: "What is our total sales to Sakura Pump Japan this year, and which products do they buy?" got a query
with YEAR(invoice_date) = 2026 and the answer "In calendar year 2026 ... 18.0 Cr", while the business rule
(docs/business_rules.md, "Growth and comparisons") says "this year" / "last year" = the current financial year
(dim_calendar.financial_year of CURDATE(), 01-Apr to 31-Mar) and the one before it, unless the user names the
years, months or dates. The AI still writes the SQL; this check only finds the mix-up and gives the AI a clear
problem text (lc/graph.check_sql sends it back once, like the other SQL checks).

Kept conservative - a false send-back costs a whole extra AI call. It fires only when ALL of these hold:
- the question says "this year" / "current year" / "last year" / "previous year" / "prior year" (also "this year's");
- the question does not say "calendar", names no year (2026, FY 2025-26, '26), no month, no date and no shorter
  period (this month / quarter / week, today, YTD) - those may rightly use calendar dates;
- the SQL reads no ml_ table (the ML results have their own periods);
- the SQL shows no financial-year sign: financial_year / fiscal_* / sales_year / sales_period_no columns, an
  01-Apr or 31-Mar date, MONTH(...) compared with 3 / 4, INTERVAL 3 / 9 MONTH, a sales month 'Apr 2026';
- the SQL does filter by a calendar year: YEAR(...) / EXTRACT(YEAR ...) / DATE_FORMAT(..., '%Y') / LEFT(..., 4)
  compared with something, calendar_year compared with something, an 01-Jan or 31-Dec date ('2026-01-01',
  '%Y-01-01', CONCAT(YEAR(...), '-01-01')), MAKEDATE(..., 1), DAYOFYEAR(...), or LIKE '2026%'.

20-Nov-2026 (the company's local model): "this financial year" / "this year" / "so far" questions got
c.financial_year = '2526' (FY 2025-26, LAST year) while FY 2026-27 ('2627') was running - no calendar year at all, so
the check above stayed quiet. past_fy_problem() sends such a query back once too (the same fy_check_used: at most one
send-back for either mix-up). It fires only when ALL of these hold:
- the question says this year / this financial year / current year / this FY, or (with no shorter period such as this
  month, a month name, last 3 months, today) "so far" / YTD / year to date / till date;
- the question names no year itself (2026, '26, FY 2025-26, FY26, a date, "calendar");
- the SQL reads no ml_ table;
- the SQL's financial_year / sales_year filters (= '2526', IN ('2526', ...), and financial_year_label = 'FY 2025-26')
  name only financial years BEFORE the one of today - none of today's or a later one;
- a question that also says last year / previous year (a comparison) is sent back only when the SQL shows no sign of
  the current year either (no date from its 01-Apr on, no CURDATE() / NOW()).
The FY of today comes from today (agent.today()), never a fixed year.

23-Nov-2026 (the local model): "what were our sales in Q1 of FY 2025-26?" was filtered 01-Jan-2026 to 31-Mar-2026 (the
calendar Q1 = Q4 of FY 2025-26). quarter_problem() sends such a query back once too (the same fy_check_used) when ALL
of these hold: the question names a quarter with its FY (Q1 of FY 2025-26, FY26 Q3, Q2 of this year - not "Q3 2026" or
"calendar"); the SQL reads no ml_ table; it shows another period (another fiscal_quarter or FY code, calendar_quarter,
two or more dates) and not that quarter (a date inside it, dates around it, fiscal_quarter = N of its FY).
"""
import datetime
import re

# the question: "this year" (this / current / present) and "last year" (last / previous / prior)
_THIS_YEAR = re.compile(r"\b(?:this|current|present)\s+(?:year|yr)\b", re.I)
_LAST_YEAR = re.compile(r"\b(?:last|previous|prior)\s+(?:year|yr)\b", re.I)

_MONTHS = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sep(?:t|tember)?"
           r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
# the user named the period himself (or a shorter one): the SQL may rightly use calendar dates
_NAMED_PERIOD = re.compile(
    r"calendar"
    r"|\b(?:19|20)\d\d\b|\bFY\s*'?\d|\b\d{2}\s*[-/]\s*\d{2}\b|'\d\d\b"                    # 2026, FY 2025-26, '26
    r"|\b\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4}\b"                                     # 19/11/26
    rf"|\b(?:{_MONTHS})\b"
    r"|\b(?:in|of|since|from|until|till|to|for|during)\s+may\b|\bmay\s+(?:this|last|20\d\d|')"   # May, not "may"
    r"|\b(?:months?|quarters?|weeks?|days?|today|yesterday|tomorrow|q[1-4]|mtd|qtd|ytd)\b", re.I)

_ML_TABLE = re.compile(r"\bml_\w+", re.I)

_FY_SIGNS = re.compile(
    r"\b(?:financial_year(?:_label)?|fiscal_quarter|fiscal_period|sales_year|sales_period_no)\b"
    r"|-0?4-01\b|-03-31\b"                                                   # '2026-04-01', '%Y-04-01', 31-Mar
    r"|\bMONTH\s*\((?:[^()]|\([^()]*\))*\)\s*(?:>=|<=|<|>|=)\s*[34]\b"
    r"|\b[34]\s*(?:>=|<=|<|>|=)\s*MONTH\s*\("
    r"|\bINTERVAL\s+'?[39]'?\s+MONTH\b"
    r"|'Apr\s+20\d\d'", re.I)

_COMPARED_AFTER = re.compile(r"\s*(?:=|<>|!=|>=|<=|>|<|NOT\s+IN\s*\(|IN\s*\(|BETWEEN\b)", re.I)
_COMPARED_BEFORE = re.compile(r"(?:=|<>|!=|>=|<=|>|<)\s*$")
# a calendar-year function call whose result is compared: YEAR(x) = 2026, EXTRACT(YEAR FROM x) = ...,
# DATE_FORMAT(x, '%Y') = '2026', LEFT(x, 4) = '2026'; and MAKEDATE(..., 1) = 01-Jan of a year
_YEAR_CALL = re.compile(r"\b(?:YEAR|EXTRACT|DATE_FORMAT|LEFT|SUBSTR|SUBSTRING|MAKEDATE)\s*\(", re.I)
# what the call is compared with, for the problem text (up to the next AND / OR / end of the line)
_COMPARED_WITH = re.compile(r"[^\n]*?(?=\s+(?:AND|OR|GROUP|ORDER|LIMIT|THEN|HAVING)\b|\n|$)", re.I)
_CALENDAR_SIGNS = re.compile(
    r"\bcalendar_year\b\s*(?:=|<>|!=|>=|<=|>|<|NOT\s+IN\b|IN\b|BETWEEN\b)"
    r"|(?:=|<>|!=|>=|<=|>|<)\s*(?:\w+\.)?calendar_year\b"
    r"|'(?:\d{4}|%Y)?-01-01(?:\s+00:00:00)?'|'(?:\d{4}|%Y)?-12-31(?:\s+23:59:59)?'"          # 01-Jan / 31-Dec
    r"|\bDAYOFYEAR\s*\("
    r"|\bLIKE\s+'(?:19|20)\d\d-?%'", re.I)


def year_words(question):
    """Which of "this year" / "last year" the question says, in that order ([] = neither, or the user named the
    period himself: a calendar year, a year number, a month, a date, a shorter period)."""
    text = question or ""
    found = [word for word, pattern in (("this year", _THIS_YEAR), ("last year", _LAST_YEAR)) if pattern.search(text)]
    if not found or _NAMED_PERIOD.search(text):
        return []
    return found


def _closing(sql, start):
    """The index of the bracket that closes the one at sql[start] (-1 when it is never closed)."""
    depth, quote = 0, ""
    for index in range(start, len(sql)):
        char = sql[index]
        if quote:
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _compared_year_call(sql):
    """The first calendar-year function call that is compared with something ('' = none)."""
    for match in _YEAR_CALL.finditer(sql):
        name = match.group(0).split("(")[0].strip().upper()
        end = _closing(sql, match.end() - 1)
        if end < 0:
            continue
        call = sql[match.start():end + 1]
        inside = sql[match.end():end]
        if name == "EXTRACT" and not re.match(r"\s*YEAR\s+FROM\b", inside, re.I):
            continue
        if name == "DATE_FORMAT" and not re.search(r",\s*'%Y'\s*$", inside):
            continue
        if name in ("LEFT", "SUBSTR", "SUBSTRING") and not (re.search(r",\s*(?:1\s*,\s*)?4\s*$", inside)
                                                         and re.search(r"date", inside, re.I)):
            continue
        if name == "MAKEDATE":
            if re.search(r",\s*'?1'?\s*$", inside):
                return " ".join(call.split())
            continue
        if _COMPARED_AFTER.match(sql, end + 1):
            return " ".join((call + _COMPARED_WITH.match(sql, end + 1).group(0))[:120].split())
        if _COMPARED_BEFORE.search(sql[:match.start()]):
            return " ".join(call.split())
    return ""


def calendar_year_filter(sql):
    """The part of the SQL that filters by a calendar year ('' = none; also '' when the SQL shows a financial-year
    sign or reads an ml_ table - then nothing is sent back)."""
    sql = sql or ""
    if not sql.strip() or _ML_TABLE.search(sql) or _FY_SIGNS.search(sql):
        return ""
    found = _compared_year_call(sql)
    if found:
        return found
    match = _CALENDAR_SIGNS.search(sql)
    return " ".join(match.group(0).split()) if match else ""


def financial_year(day):
    """The financial year (01-Apr to 31-Mar) of a date -> (its first calendar year, e.g. 2026 for FY 2026-27)."""
    return day.year if day.month >= 4 else day.year - 1


def _fy(first):
    """2026 -> ('FY 2026-27', '2627', '01-Apr-2026', '31-Mar-2027')."""
    return (f"FY {first}-{(first + 1) % 100:02d}", f"{first % 100:02d}{(first + 1) % 100:02d}",
            f"01-Apr-{first}", f"31-Mar-{first + 1}")


def problem(question, sql, today):
    """The text that sends the query back ('' = nothing wrong): the question says "this year" / "last year", and
    the SQL filters by a calendar year instead of the financial year - or (20-Nov) the question says this year /
    this financial year / so far, and the SQL filters only past financial years - or (23-Nov) the question names a
    quarter with its FY and the SQL shows another period (quarter_problem). today = the app's date (agent.today())."""
    return (calendar_year_problem(question, sql, today) or past_fy_problem(question, sql, today)
            or quarter_problem(question, sql, today))


def calendar_year_problem(question, sql, today):
    """The calendar-year send-back text of problem() ('' = none)."""
    words = year_words(question)
    if not words:
        return ""
    found = calendar_year_filter(sql)
    if not found:
        return ""
    first = financial_year(today)
    label, code, start, end = _fy(first)
    last_label, last_code, last_start, last_end = _fy(first - 1)
    said = " / ".join(f'"{word}"' for word in words)
    parts = [f"the question says {said}, but your query filters by a calendar year ({found}). Per the business "
             f"rules \"this year\" means the current financial year {label} ({start} to {end}; "
             f"dim_calendar.financial_year = '{code}'), not calendar year {today.year}"]
    if "last year" in words:
        parts.append(f"\"last year\" means the financial year before it, {last_label} ({last_start} to {last_end}; "
                     f"financial_year = '{last_code}'), not calendar year {today.year - 1}")
    only_last = words == ["last year"]
    use_code, use_first = (last_code, first - 1) if only_last else (code, first)
    parts.append(f"Filter by the financial year: JOIN dim_calendar c ON c.date_id = <fact>.<x>_date_id WHERE "
                 f"c.financial_year = '{use_code}' (or the dates from '{use_first}-04-01'), as in the example \"What "
                 f"were total net sales this year and last year, and how much did they grow?\"."
                 + ("" if only_last else f" {label} is not over yet: count only up to today (CURDATE()).")
                 + " Use calendar_year only when the user says \"calendar year\".")
    return "; ".join(parts[:-1]) + ". " + parts[-1]


# ------------------------------------------------------------------ 20-Nov: "this year" filtered as a PAST financial year
_THIS_FY = re.compile(r"\b(?:this|current|present)\s+(?:financial\s+|fiscal\s+)?(?:year|yr)\b|\b(?:this|current)\s+fy\b",
                      re.I)
_SO_FAR = re.compile(r"\b(?:so\s+far|ytd|year[\s-]+to[\s-]+date|till\s+date)\b", re.I)
# a year the user names himself: a calendar year (2026, '26, "calendar"), a FY (FY 2025-26, FY26) or a date
_YEAR_NAMED = re.compile(r"calendar|\b(?:19|20)\d\d\b|'\d\d\b|\bFY\s*'?\d{2,4}\b"
                         r"|\b\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4}\b", re.I)
# a shorter period: then "so far" belongs to it ("this month so far"), not to the year
_SHORTER = re.compile(
    rf"\b(?:{_MONTHS})\b|\b(?:in|of|since|from|until|till|to|for|during)\s+may\b"
    r"|\b(?:this|current|last|previous|past|prior|recent|next)\s+(?:\d+\s+)?(?:sales\s+)?(?:months?|quarters?|weeks?|days?)\b"
    r"|\b\d+\s+(?:months?|weeks?|days?)\b|\b(?:today|yesterday|tomorrow|mtd|qtd|q[1-4])\b", re.I)
_LAST_FY = re.compile(r"\b(?:last|previous|prior)\s+(?:financial\s+|fiscal\s+)?(?:year|yr|fy)\b", re.I)
# the FY codes a query filters by: financial_year / sales_year = '2526' or IN ('2526', ...), either side of the =
_FY_FILTER = re.compile(r"\b(financial_year|sales_year)\s*(?:=\s*'(\d{4})'|IN\s*\(([^)]*)\))", re.I)
_FY_FILTER_BEFORE = re.compile(r"'(\d{4})'\s*=\s*(?:\w+\.)?(financial_year|sales_year)\b", re.I)
_FY_LABEL_FILTER = re.compile(r"\bfinancial_year_label\s*(?:=|IN\s*\()([^)\n]*)", re.I)
_TODAY_SIGN = re.compile(r"\b(?:CURDATE|CURRENT_DATE|NOW|SYSDATE|CURRENT_TIMESTAMP|UTC_DATE)\b", re.I)
_DATE_VALUE = re.compile(r"'((?:19|20)\d\d)-(\d\d)-(\d\d)")


def names_a_year(question):
    """True when the question names a year itself: a calendar year (2026, '26, "calendar"), a FY (FY 2025-26) or a
    date - then "so far" / "this year" may belong to that year: no FY note and no send-back."""
    return bool(_YEAR_NAMED.search(question or ""))


def last_year_said(question):
    """True when the question says last / previous / prior (financial) year and names no year itself."""
    return bool(_LAST_FY.search(question or "")) and not names_a_year(question)


def this_year_words(question):
    """The words of the question that mean the current financial year ('' = none, or the user named a year or a
    shorter period himself): "this financial year", "this year", "current year", "so far", "YTD" ..."""
    text = question or ""
    said = _THIS_FY.search(text)
    so_far = _SO_FAR.search(text)
    if not (said or so_far) or names_a_year(text):
        return ""
    if not said and _SHORTER.search(text):
        return ""
    return " ".join((said or so_far).group(0).split())


def _fy_code(code):
    """'2526' -> 2025 (its first year); None for a value that is not a FY code ('2530', '2026')."""
    if not re.fullmatch(r"\d{4}", code or ""):
        return None
    first, second = int(code[:2]), int(code[2:])
    return 2000 + first if second == (first + 1) % 100 else None


def fy_filters(sql):
    """[(column, code, first year)] of the FY codes the SQL filters by (financial_year / sales_year = or IN, and
    financial_year_label = 'FY 2025-26'), in order, each once."""
    found = []
    for match in _FY_FILTER.finditer(sql or ""):
        codes = [match.group(2)] if match.group(2) else re.findall(r"'(\d{4})'", match.group(3) or "")
        found += [(match.group(1).lower(), code) for code in codes]
    found += [(m.group(2).lower(), m.group(1)) for m in _FY_FILTER_BEFORE.finditer(sql or "")]
    for match in _FY_LABEL_FILTER.finditer(sql or ""):
        found += [("financial_year_label", f"{a[-2:]}{b[-2:]}")
                  for a, b in re.findall(r"'FY\s*(\d{2,4})\s*-\s*(\d{2,4})'", match.group(1), flags=re.I)]
    result = []
    for column, code in found:
        first = _fy_code(code)
        if first is not None and (column, code, first) not in result:
            result.append((column, code, first))
    return result


def _shows_current_year(sql, first):
    """True when the SQL has any sign of the FY that starts in `first`: today (CURDATE() ...) or a date from its
    01-Apr on."""
    if _TODAY_SIGN.search(sql or ""):
        return True
    for year, month, day in _DATE_VALUE.findall(sql or ""):
        try:
            if datetime.date(int(year), int(month), int(day)) >= datetime.date(first, 4, 1):
                return True
        except ValueError:
            continue
    return False


def past_fy_problem(question, sql, today):
    """The send-back text when a "this year" question's SQL filters only financial years before today's ('' = none)."""
    words = this_year_words(question)
    if not words or not (sql or "").strip() or _ML_TABLE.search(sql):
        return ""
    filters = fy_filters(sql)
    first = financial_year(today)
    if not filters or any(year >= first for _, _, year in filters):
        return ""
    if _LAST_FY.search(question or "") and _shows_current_year(sql, first):  # a comparison: this year may be in dates
        return ""
    label, code, start, end = _fy(first)
    last_label, last_code, _, _ = _fy(first - 1)
    used = ", ".join(f"{column} = '{used_code}' = {_fy(year)[0]}" for column, used_code, year in filters)
    return (f"the question says \"{words}\", but your query filters only a past financial year ({used}). Per the "
            f"business rules \"this year\" / \"this financial year\" / \"so far\" means the current financial year "
            f"{label} ({start} to {end}; dim_calendar.financial_year = '{code}', the financial_year of CURDATE()); "
            f"'{last_code}' ({last_label}) is last year. Filter c.financial_year = '{code}' (split by sales month: "
            f"c.sales_year = '{code}'), counted only up to today (CURDATE()); keep last year only where the question "
            f"also asks for it.")


# ------------------------------------------------------------------ 23-Nov: a quarter named with its year
# "what were our sales in Q1 of FY 2025-26?" was filtered 01-Jan-2026 to 31-Mar-2026 by the local model (calendar Q1
# of 2026 = Q4 of FY 2025-26: 1,493,625,468.30 instead of 1,188,876,440.05). SS Manufacturing's quarters are FY
# quarters: dim_calendar.fiscal_quarter 1 = Apr-Jun ... 4 = Jan-Mar (docs/business_rules.md). named_quarters() reads
# the quarters a question names with their year - question_notes.quarter_lines gives their dates and filter BEFORE the
# AI call; quarter_problem() sends a query back once when it shows none of a quarter named with its FY.
_QUARTER_NO = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
_QUARTER = re.compile(r"\bq([1-4])(?:\b|(?=fy))|\b(first|1st|second|2nd|third|3rd|fourth|4th)\s+(?:fiscal\s+|financial\s+)?"
                      r"quarter\b|\bquarter\s+([1-4])\b", re.I)
_FY_WORD = r"(?:fy|financial\s+year|fiscal\s+year|fiscal)"
_QUARTER_YEAR = (rf"(?:{_FY_WORD}\s*'?)?(?P<a>(?:19|20)?\d\d)\s*[-/]\s*'?(?P<b>(?:19|20)?\d\d)\b"   # FY 2025-26, 25-26
                 rf"|{_FY_WORD}\s*'?(?P<fy>(?:19|20)?\d\d)\b"                                    # FY26, FY 2026
                 r"|(?P<this>this|current|present)\s+(?:financial\s+|fiscal\s+)?(?:year|yr|fy)\b"
                 r"|(?P<last>last|previous|prior)\s+(?:financial\s+|fiscal\s+)?(?:year|yr|fy)\b"
                 r"|(?P<cal>(?:19|20)\d\d)\b(?!\s*[-/]\s*\d)")                                   # 2026
_YEAR_AFTER = re.compile(r"\s*(?:'s\s*)?(?:,|-|of|in|for|during)?\s*(?:the\s+)?(?:" + _QUARTER_YEAR + ")", re.I)
_YEAR_BEFORE = re.compile(r"(?:" + _QUARTER_YEAR + r")\s*(?:'s)?\s*(?:,|-)?\s*(?:the\s+)?$", re.I)
# what may stand between two quarters that share one year ("Q1 and Q2 of FY 2025-26", "Q1 FY 2025-26 vs Q2")
_JOINED = re.compile(r"[\s,&/-]*(?:(?:and|or|vs\.?|versus|to|through|till|until)[\s,&/-]*)?", re.I)
_QUARTER_ENDS = {1: (4, 6, 30), 2: (7, 9, 30), 3: (10, 12, 31), 4: (1, 3, 31)}
MOST_QUARTERS = 4


def _quarter_fy(year, number, today):
    """(first year of the FY, named as a FY) of a quarter's year match; None when it is no FY (FY 2025-27).
    FY26 / FY 2026 = the FY that ends in 2026 (FY 2025-26); a calendar year (Q3 2026) = the FY quarter that lies in it
    (Q1-Q3 2026: FY 2026-27, Q4 2026 = Jan-Mar 2026: FY 2025-26)."""
    found = year.groupdict()
    if found["a"]:
        first = int(found["a"]) + (2000 if len(found["a"]) == 2 else 0)
        return (first, True) if int(found["b"]) % 100 == (first + 1) % 100 else None
    if found["fy"]:
        return int(found["fy"]) + (2000 if len(found["fy"]) == 2 else 0) - 1, True
    if found["this"] or found["last"]:
        return financial_year(today) - (1 if found["last"] else 0), True
    return int(found["cal"]) - (number == 4), False


def quarter_dates(first, number):
    """(first day, last day) of quarter `number` (1-4) of the FY that starts in `first` (calendar dates)."""
    start_month, end_month, end_day = _QUARTER_ENDS[number]
    year = first + (number == 4)
    return datetime.date(year, start_month, 1), datetime.date(year, end_month, end_day)


def named_quarters(question, today):
    """[(first year of the FY, quarter 1-4, first day, last day, named as a FY)] of the quarters the question names
    with their year ("Q1 of FY 2025-26", "FY26 Q3", "second quarter of this year", "Q3 2026"; "Q1 and Q2 of FY
    2025-26" share the year), each once, at most MOST_QUARTERS. A quarter without a year is not one of them ("this /
    last quarter" have their own note); "calendar" in the question leaves out the calendar-year ones."""
    text = question or ""
    found = []   # [quarter match, number, year match or None, where its year ends]
    for match in _QUARTER.finditer(text):
        number = int(match.group(1) or match.group(3) or _QUARTER_NO[match.group(2).lower()])
        year = _YEAR_AFTER.match(text, match.end())
        if year and _quarter_fy(year, number, today):
            found.append([match, number, year, year.end()])
            continue
        year = _YEAR_BEFORE.search(text[max(0, match.start() - 40):match.start()])
        found.append([match, number, year if year and _quarter_fy(year, number, today) else None, match.end()])
    for i in reversed(range(len(found) - 1)):          # "Q1 and Q2 of FY 2025-26": Q1 takes Q2's year
        if found[i][2] is None and found[i + 1][2] is not None and _JOINED.fullmatch(
                text[found[i][0].end():found[i + 1][0].start()]):
            found[i][2] = found[i + 1][2]
    for i in range(1, len(found)):                     # "Q1 of FY 2025-26 and Q2": Q2 takes Q1's year
        if found[i][2] is None and found[i - 1][2] is not None and _JOINED.fullmatch(
                text[found[i - 1][3]:found[i][0].start()]):
            found[i][2] = found[i - 1][2]
    calendar = re.search(r"\bcalendar\b", text, re.I)
    quarters = []
    for _, number, year, _ in found:
        fy = _quarter_fy(year, number, today) if year else None
        if not fy or (calendar and not fy[1]) or any(q[:2] == (fy[0], number) for q in quarters):
            continue
        quarters.append((fy[0], number, *quarter_dates(fy[0], number), fy[1]))
    return quarters[:MOST_QUARTERS]


_FISCAL_QUARTER = re.compile(r"\bfiscal_quarter\s*(?:=\s*'?([1-4])'?|IN\s*\(([^)]*)\)|BETWEEN\s+'?([1-4])'?\s+AND\s+"
                             r"'?([1-4])'?)", re.I)
_FISCAL_QUARTER_BEFORE = re.compile(r"'?\b([1-4])'?\s*=\s*(?:\w+\.)?fiscal_quarter\b", re.I)
_CALENDAR_QUARTER = re.compile(r"\bcalendar_quarter\b", re.I)


def _fiscal_quarters(sql):
    """The fiscal_quarter numbers the SQL filters by (= 1, IN (1, 2), BETWEEN 1 AND 2, 1 = fiscal_quarter)."""
    numbers = set()
    for match in _FISCAL_QUARTER.finditer(sql):
        if match.group(1):
            numbers.add(int(match.group(1)))
        elif match.group(3):
            numbers.update(range(int(match.group(3)), int(match.group(4)) + 1))
        else:
            numbers.update(int(n) for n in re.findall(r"\b([1-4])\b", match.group(2)))
    return numbers | {int(n) for n in _FISCAL_QUARTER_BEFORE.findall(sql)}


def _sql_dates(sql):
    days = []
    for year, month, day in _DATE_VALUE.findall(sql):
        try:
            days.append(datetime.date(int(year), int(month), int(day)))
        except ValueError:
            continue
    return days


def quarter_problem(question, sql, today):
    """The send-back text when a question names a quarter with its FY ("Q1 of FY 2025-26", "Q2 of this year") and the
    SQL shows another period and not that quarter ('' = none). Shown = a date inside the quarter, dates around it,
    fiscal_quarter = N (with no other FY code), or only the FY's code (its quarters may be grouped). Another period =
    another fiscal_quarter / FY code, calendar_quarter, or two or more dates. Quiet for a calendar-year quarter (Q3
    2026), "calendar" in the question and the ml_ tables."""
    sql = sql or ""
    if not sql.strip() or _ML_TABLE.search(sql) or re.search(r"\bcalendar\b", question or "", re.I):
        return ""
    named = [quarter for quarter in named_quarters(question, today) if quarter[4]]
    if not named:
        return ""
    numbers, days = _fiscal_quarters(sql), _sql_dates(sql)
    codes = {code for _, code, _ in fy_filters(sql)}
    calendar = bool(_CALENDAR_QUARTER.search(sql))
    if not (numbers or codes or calendar or len(days) >= 2):
        return ""
    missed = []
    for first, number, start, end, _ in named:
        code = _fy(first)[1]
        shown = (any(start <= day <= end for day in days)
                 or (len(days) >= 2 and min(days) <= start and max(days) >= end)
                 or (number in numbers and (not codes or code in codes))
                 or (not numbers and not calendar and code in codes))
        if not shown:
            missed.append((first, number, start, end, code))
    if not missed:
        return ""
    used = ([f"fiscal_quarter {', '.join(str(n) for n in sorted(numbers))}"] if numbers else []) + (
        [f"financial_year {', '.join(sorted(codes))}"] if codes else []) + (["calendar_quarter"] if calendar else []) + (
        [f"dates {min(days):%d-%b-%Y} to {max(days):%d-%b-%Y}"] if len(days) >= 2 else [])
    asked = " and ".join(f"Q{number} of {_fy(first)[0]}" for first, number, _, _, _ in missed)
    exact = "; ".join(f"Q{number} of {_fy(first)[0]} = {start:%d-%b-%Y} to {end:%d-%b-%Y}: c.financial_year = '{code}' "
                      f"AND c.fiscal_quarter = {number}" for first, number, start, end, code in missed)
    return (f"the question asks for {asked}, but your query shows another period ({'; '.join(used)}). SS "
            f"Manufacturing's quarters are financial-year quarters (dim_calendar.fiscal_quarter: 1 = Apr-Jun, 2 = Jul-Sep, "
            f"3 = Oct-Dec, 4 = Jan-Mar; calendar_quarter only when the user says \"calendar\"): {exact}. JOIN "
            f"dim_calendar c ON c.date_id = <fact>.<x>_date_id with that filter, and select the quarter's dates.")
