"""19-Dec (traceability plan step 4): the page assistant answers TRACE questions (page_trace.py + page_help.py, mode
"trace"). Detection by fixed rules per question type and id type, the periods, the ranking, the start from the page's
own trace or an earlier turn, an unknown id (the trace's 404 text, no AI call), a question that is no trace question
(unchanged), the path stated, the trace block with its Knowledge graph link, the streamed path, the Lifecycle basis
rule and MySQL down (answered as before).

The AI is a FAKE (test_agent.FakeAI) and the trace reads a small SQLite copy of the trace tables
(test_graph_trace.TraceWarehouse) - no Groq call, no MySQL.
Run with:  python -m pytest -q portal/tests/test_page_help_trace.py
"""
import datetime
import json

import pytest
from django.urls import reverse

from portal import graph_trace, page_help, page_trace
from portal import knowledge_graph as kg
from portal.models import Question
from portal.rag import agent, warehouse
from portal.tests.test_agent import BACKUP, MAIN, daily_limit_error, use_fake_ai
from portal.tests.test_graph_trace import TraceWarehouse
from portal.tests.test_views_ask import ANSWER, fake_ask, mysql  # noqa: F401

pytestmark = pytest.mark.django_db

ANSWERED = ("Claim CLM-1's suspected lot LOT-MOT-1 from Supplier 03 went into 4 other pumps, shipped to 3 customers: "
            "Aurora Hydraulics, Borealis Pumps and Cosmos Fluid. Check those pumps' motors first.\n"
            "Path: Warranty claim CLM-1 › lot LOT-MOT-1 › supplier SUP03 › 4 other pumps › 3 customers\n"
            "FOLLOW_UPS: Where did lot LOT-MOT-1 come from? | Which customers have SN-2-001? | "
            "Which supplier has the most warranty claims?")
GRAPH = {"title": "Knowledge graph"}


@pytest.fixture(autouse=True)
def fresh():
    page_help.clear_cache()
    yield
    page_help.clear_cache()


@pytest.fixture
def wh(monkeypatch):
    fake = TraceWarehouse()
    monkeypatch.setattr(warehouse, "run_select_params", fake)
    kg.clear_cache()
    yield fake
    kg.clear_cache()


@pytest.fixture
def main_model(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", MAIN)
    monkeypatch.setenv("GROQ_FALLBACK_MODEL", BACKUP)


@pytest.fixture
def signed_in(client, user):
    client.force_login(user)
    return client


def ask(client, question, page="graph", context=None, **more):
    return client.post(reverse("api_page_help_ask"), content_type="application/json",
                       data=json.dumps({"page": page, "context": GRAPH if context is None else context,
                                        "question": question, **more}))


def stream(client, question, page="graph", context=None):
    response = client.post(reverse("api_page_help_ask_stream"), content_type="application/json",
                           data=json.dumps({"page": page, "context": GRAPH if context is None else context,
                                            "question": question}))
    body = b"".join(response.streaming_content).decode("utf-8")
    return [json.loads(block[len("data: "):]) for block in body.split("\n\n") if block.startswith("data: ")]


def human(fake, call=0):
    return next(m["content"] for m in fake.calls[call] if m["role"] == "user")


def system(fake, call=0):
    return next(m["content"] for m in fake.calls[call] if m["role"] == "system")


def trace_data(fake, call=0):
    return human(fake, call).split("<trace_data>\n")[1].split("\n</trace_data>")[0]


# ---------- detection: id types, question types, directions ----------

@pytest.mark.parametrize("question, start, direction", [
    ("Which customers got pumps built with the lot of claim CLM-00683?", "claim:CLM-00683", "forward"),
    ("Warranty claim CLM-00013: which order built the pump and to which customer did it go?", "claim:CLM-00013",
     "backward"),
    ("Claim CLM-01933 suspects a lot. How many other pumps share that lot?", "claim:CLM-01933", "forward"),
    ("Where did the parts of SN-TP-1442-005 come from?", "serial:SN-TP-1442-005", "backward"),
    ("Which CNC work centres machined the parts of pump sn-tp-1442-005?", "serial:SN-TP-1442-005", "backward"),
    ("Where did SN-TP-1442-005 go after it was built?", "serial:SN-TP-1442-005", "forward"),
    ("Which work centres touched order PO-TP-1442?", "plan:PO-TP-1442", "backward"),
    ("Which customers got pumps from production order PO-TP-1442?", "plan:PO-TP-1442", "forward"),
    ("How many pumps were built with lot LOT-PP-BRG-L-001 and to how many customers?", "lot:LOT-PP-BRG-L-001",
     "forward"),
    ("Where did lot FL-TP-1442-SA come from?", "lot:FL-TP-1442-SA", "backward"),
    ("Service ticket TKT-00004: which supplier delivered its motor lot?", "ticket:TKT-00004", "backward"),
    ("Which work centre and lot caused NC-21802?", "nc:NC-21802", "backward"),
    ("How many nonconformances were raised on material from supplier SUP07?", "supplier:SUP07", "forward"),
    ("Which goods receipts and incoming inspections did SUP07 have?", "supplier:SUP07", "backward"),
    ("How many orders ran on CNC-MC01 and how many NCs were raised there?", "work_centre:CNC-MC01", "forward"),
    ("Which suppliers delivered the material used on work centre SAW-01?", "work_centre:SAW-01", "backward"),
])
def test_a_trace_question_is_detected_by_its_id_and_words(question, start, direction):
    found = page_trace.detect(question)
    assert found["kind"] == "trace" and found["start"] == start and found["direction"] == direction
    assert found["source"] == "question"


def test_an_id_inside_a_longer_one_and_a_purchase_order_are_no_start():
    assert page_trace.find_ids("PO-TP-1351-SA and PO-SUP-00001") == [(0, "plan", "PO-TP-1351-SA")]
    assert page_trace.find_ids("lots LOT-PP-MOT-0220-153, FL-CP-0001-CS.") == [
        (5, "lot", "LOT-PP-MOT-0220-153"), (26, "lot", "FL-CP-0001-CS")]


def test_another_work_centre_code_is_looked_up_only_next_to_the_words_work_centre(wh):
    assert page_trace.detect("Which orders ran on work centre ASSY-FIN?")["start"] == "work_centre:ASSY-FIN"
    assert page_trace.detect("Which orders ran on work centre ABC-12?") is None          # not in sim_work_centres
    calls = len(wh.calls)
    assert page_trace.detect("Why is RFQ-2627-024464 lost?") is None                   # no lookup at all
    assert len(wh.calls) == calls


@pytest.mark.parametrize("question, rank, measure, first, last", [
    ("Which supplier has the most warranty claims in 2026?", "supplier", "claim", "2026-01-01", "2026-12-31"),
    ("Rank our suppliers by the number of nonconformances raised on their lots in FY 2025-26", "supplier", "nc",
     "2025-04-01", "2026-03-31"),
    ("Which 5 work centres had the most NCs in 2026?", "work_centre", "nc", "2026-01-01", "2026-12-31"),
    ("Which supplier lots are linked to the most warranty claims?", "lot", "claim", None, None),
    ("Top 3 defect codes by number of nonconformances from July to September 2026", "defect", "nc", "2026-07-01",
     "2026-09-30"),
    ("Which part was the suspected item in the most claims in 2026?", "item", "claim", "2026-01-01", "2026-12-31"),
    ("Which machine has the most defects?", "work_centre", "nc", None, None),
])
def test_a_ranking_question_is_detected(question, rank, measure, first, last):
    found = page_trace.detect(question)
    assert (found["kind"], found["rank"], found["measure"], found["date_from"], found["date_to"]) == \
        ("rank", rank, measure, first, last)


@pytest.mark.parametrize("question", [
    "Why is Delivery 'Act now'?", "Top 5 customers by sales last quarter", "Which products have the most warranty "
    "claims?", "Show monthly sales of FG00849 this year", "Explain this card", "What does this page show?",
    "Which customers have the most claims in 2026?",
])
def test_a_question_that_is_no_trace_question_is_not_detected(question):
    assert page_trace.detect(question, {"title": "Product Lifecycle"}) is None


# ---------- periods ----------

AS_OF = datetime.date(2026, 10, 31)


@pytest.mark.parametrize("text, first, last", [
    ("on 8-Sep-2026", "2026-09-08", "2026-09-08"), ("on 2026-09-08", "2026-09-08", "2026-09-08"),
    ("on 8th September 2026", "2026-09-08", "2026-09-08"),
    ("in September 2026", "2026-09-01", "2026-09-30"), ("in 2026-02", "2026-02-01", "2026-02-28"),
    ("from July to September 2026", "2026-07-01", "2026-09-30"), ("Jul-Sep 2026", "2026-07-01", "2026-09-30"),
    ("from November to February 2026", "2025-11-01", "2026-02-28"),
    ("in FY 2025-26", "2025-04-01", "2026-03-31"), ("in FY 25-26", "2025-04-01", "2026-03-31"),
    ("FY 2526", "2025-04-01", "2026-03-31"), ("FY 2026", "2025-04-01", "2026-03-31"),
    ("in 2026", "2026-01-01", "2026-12-31"), ("from 2025 to 2026", "2025-01-01", "2026-12-31"),
    ("in the last 3 months", "2026-08-01", "2026-10-31"), ("last 30 days", "2026-10-02", "2026-10-31"),
    ("last 2 weeks", "2026-10-18", "2026-10-31"), ("last month", "2026-09-01", "2026-09-30"),
    ("this year", "2026-01-01", "2026-10-31"), ("last quarter", "2026-07-01", "2026-09-30"),
    ("last year", "2025-01-01", "2025-12-31"), ("this month", "2026-10-01", "2026-10-31"),
])
def test_periods_are_read_and_relative_ones_count_back_from_the_trace_as_of_day(text, first, last):
    got = page_trace.parse_period(text, lambda: AS_OF)
    assert (got[0].isoformat(), got[1].isoformat()) == (first, last)


def test_no_period_and_a_relative_period_without_records():
    assert page_trace.parse_period("Which suppliers?", lambda: AS_OF) == (None, None, "")
    assert page_trace.parse_period("last 3 months", lambda: None)[:2] == (None, None)


def test_a_period_is_given_to_a_supplier_or_work_centre_start_and_a_ranking_only(monkeypatch):
    monkeypatch.setattr(graph_trace, "as_of_day", lambda: AS_OF)
    supplier = page_trace.detect("How many NCs did SUP07 have in the last 3 months?")
    assert (supplier["date_from"], supplier["date_to"]) == ("2026-08-01", "2026-10-31")
    ranked = page_trace.detect("Which supplier had the most NCs last quarter?")
    assert (ranked["date_from"], ranked["date_to"]) == ("2026-07-01", "2026-09-30")
    serial = page_trace.detect("Where did SN-TP-1351-001 come from in 2026?")
    assert serial["date_from"] is None and serial["date_to"] is None


# ---------- the start from the page or from an earlier turn ----------

def test_the_pages_own_trace_start_is_used_when_the_question_names_no_id():
    context = {"title": "Knowledge graph - trace",
               "selection": {"trace_start": "Warranty claim CLM-1", "direction": "forward (where it went)"}}
    found = page_trace.detect("Which customers have the other pumps?", context)
    assert (found["start"], found["direction"], found["source"]) == ("claim:CLM-1", "forward", "context")
    picked = {**context, "selection": {**context["selection"], "selected_card": {"type": "Pump serial",
                                                                                   "name": "SN-2-001"}}}
    assert page_trace.detect("Where did it go?", picked)["start"] == "serial:SN-2-001"
    assert page_trace.detect("Explain this card", context) is None                    # no trace word: the page answer


def test_a_supplier_start_named_by_its_name_is_found(wh):
    context = {"selection": {"trace_start": "Supplier Supplier 03 - motors and couplings"}}
    assert page_trace.detect("Which pumps were built with its lots?", context)["start"] == "supplier:SUP03"


def test_an_earlier_turns_id_is_used_only_when_the_question_refers_back():
    turns = [("user", "Where did SN-1-001 come from?"), ("assistant", "From lot LOT-MOT-1 ...")]
    found = page_trace.detect("And where did it go?", {}, turns)
    assert (found["start"], found["direction"], found["source"]) == ("serial:SN-1-001", "forward", "history")
    assert page_trace.detect("Which customers ordered most?", {}, turns) is None


# ---------- ask: the trace answer ----------

def test_a_trace_question_is_answered_from_the_trace_with_the_path_and_a_trace_block(signed_in, wh, monkeypatch,
                                                                                      main_model):
    fake = use_fake_ai(monkeypatch, [(ANSWERED, 1500)])

    r = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-1?")

    body = r.json()
    assert r.status_code == 200 and body["mode"] == "trace" and body["error"] is None and body["tokens"] == 1500
    assert body["answer"].startswith("Claim CLM-1's suspected lot LOT-MOT-1")
    assert "Path: Warranty claim CLM-1 › lot LOT-MOT-1" in body["answer"] and "FOLLOW_UPS" not in body["answer"]
    assert body["suggestions"] == ["Where did lot LOT-MOT-1 come from?", "Which customers have SN-2-001?",
                                   "Which supplier has the most warranty claims?"]
    trace = body["trace"]
    assert trace["kind"] == "trace" and trace["start"] == "claim:CLM-1" and trace["direction"] == "forward"
    assert trace["found"] is True and trace["link"] == "/graph?trace=claim:CLM-1&dir=forward"
    # the steps it asks about (pumps, lot, customers) and the steps they hang from - not the supplier it did not ask for
    assert trace["path_text"] == ("Warranty claim CLM-1 › pump SN-1-001 › lot LOT-MOT-1 › 2 production orders › "
                                  "4 other pumps › 3 shipments › 3 customers")
    assert [step["hop"] for step in trace["path"]][-1] == "customers"
    assert len(fake.calls) == 1 and fake.models == [MAIN]                          # ONE AI call, the main model
    assert fake.max_tokens == [page_help.TRACE_MAX_TOKENS]
    data = trace_data(fake)
    assert "Path: Warranty claim CLM-1 › pump SN-1-001 › lot LOT-MOT-1" in data
    assert "customers who received them (customers): 3 - Aurora Hydraulics Private Limited" in data
    assert "other pumps built with the same lot (other pumps): 4" in data
    assert "Supplier 03 - motors and couplings (SUP03)" in data and "ynthetic" not in data   # no demo words
    assert "Question: Which customers got pumps built with the lot of claim CLM-1?" in human(fake)
    assert "Knowledge graph" in human(fake) and "<page_data>" not in human(fake)   # only the trace, not the page
    assert "Path:" in system(fake) and "never guess" in system(fake) and "simulated or synthetic" in system(fake)
    assert Question.objects.count() == 0                                           # nothing saved in History


def test_the_question_text_never_becomes_sql(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [(ANSWERED, 900)])
    question = "Where did the parts of SN-1-001 come from? ' OR 1=1 --"

    assert ask(signed_in, question).json()["mode"] == "trace"

    for sql, params in wh.calls:
        assert "OR 1=1" not in sql and "SN-1-001" not in sql                       # fixed SQL, the id a parameter
        assert all("OR 1=1" not in str(p) for p in params)
    assert any("SN-1-001" in params for _, params in wh.calls)


def test_a_long_answer_is_cut_but_its_path_line_always_stays_last(signed_in, wh, monkeypatch, main_model):
    # live 19-Dec: a long list pushed the Path line past the word cap
    names = "\n".join(f"- Customer number {i} of the trace (City {i} · State · {i} pumps)" for i in range(40))
    use_fake_ai(monkeypatch, [(f"Lot LOT-MOT-1 went into 4 other pumps.\n{names}\n"
                               "Path: Warranty claim CLM-1 › lot LOT-MOT-1 › 4 other pumps\nFOLLOW_UPS: a? | b?", 900)])

    answer = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-1?").json()["answer"]

    body, path = answer.rsplit("\n", 1)
    assert path == "Path: Warranty claim CLM-1 › lot LOT-MOT-1 › 4 other pumps"
    assert len(body.split()) <= page_help.TRACE_MAX_WORDS and answer.count("Path:") == 1


def test_an_answer_without_a_path_line_gets_the_traces_own_path(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [("Lot LOT-MOT-1 went into 4 other pumps at 3 customers.", 700)])

    body = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-1?").json()

    assert body["answer"] == ("Lot LOT-MOT-1 went into 4 other pumps at 3 customers.\nPath: "
                              + body["trace"]["path_text"])
    assert page_help.split_path("A.\n- Path: x › y\nB.") == ("A.\n\nB.", "x › y")


def test_where_did_it_come_from_also_asks_for_the_suppliers():
    assert "supplier" in page_trace.detect("Where did the parts of SN-TP-1442-005 come from?")["wanted"]
    assert "customer" in page_trace.detect("Where did SN-TP-1442-005 go?")["wanted"]


def test_a_ranking_question_is_answered_from_the_ranking(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [("Supplier 03 has the most: 2 claims.\nPath: 2 warranty claims › suspected lot "
                                      "(a supplier delivery) › supplier › 1 suppliers ranked", 800)])

    body = ask(signed_in, "Which supplier has the most warranty claims in 2026?", page="home").json()

    assert body["mode"] == "trace" and body["trace"]["kind"] == "rank"
    assert body["trace"]["rank"] == "supplier" and body["trace"]["measure"] == "claim"
    assert body["trace"]["period"] == {"from": "2026-01-01", "to": "2026-12-31"}
    assert body["trace"]["link"] == "/graph?trace=&rank=supplier&measure=claim&from=2026-01-01&to=2026-12-31"
    data = trace_data(fake)
    assert "Ranking: suppliers by warranty claims" in data and "Period: 01-Jan-2026 to 31-Dec-2026" in data
    assert "1. Supplier 03 - motors and couplings (SUP03): 2 warranty claims" in data
    assert "1 of them have no link to a supplier" in data


def test_a_supplier_trace_reads_the_asked_period(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [("SUP03 had 1 NC.\nPath: Supplier SUP03 › 1 lot", 700)])

    body = ask(signed_in, "How many nonconformances did supplier SUP03 have in September 2026?").json()

    assert body["trace"]["start"] == "supplier:SUP03" and body["trace"]["direction"] == "forward"
    assert body["trace"]["period"] == {"from": "2026-09-01", "to": "2026-09-30"}
    assert body["trace"]["link"] == "/graph?trace=supplier:SUP03&dir=forward&from=2026-09-01&to=2026-09-30"
    assert "Period: 01-Sep-2026 to 30-Sep-2026" in trace_data(fake)
    assert "nonconformances on its material (nonconformances): 1" in trace_data(fake)


def test_an_unknown_id_gets_the_traces_404_text_and_no_ai_call(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [])

    body = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-404?").json()

    assert body["mode"] == "trace" and body["tokens"] == 0 and fake.calls == []
    assert body["answer"].startswith("No warranty claim CLM-404 in the production and service records.")
    assert "will not guess" in body["answer"]
    assert body["trace"]["found"] is False and body["trace"]["link"] is None and body["suggestions"] == []


def test_an_unknown_id_that_the_page_itself_shows_is_answered_from_the_page_as_before(signed_in, wh, monkeypatch,
                                                                                      main_model):
    fake = use_fake_ai(monkeypatch, [("PO-777 is a purchase order of this product.", 500)])
    context = {"title": "Product Lifecycle", "summary": ["Open purchase order: PO-777"]}

    body = ask(signed_in, "Where did PO-777 come from?", page="lifecycle", context=context).json()

    assert body["mode"] == "page" and body["trace"] is None
    assert body["answer"] == "PO-777 is a purchase order of this product."
    assert "<page_data>" in human(fake)                                            # the page call, as before


def test_a_question_that_is_no_trace_question_is_answered_as_before(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [("Delivery is 'Act now' at 81 %.", 600)])

    body = ask(signed_in, "Why is Delivery 'Act now'?", page="lifecycle",
               context={"title": "Product Lifecycle", "summary": ["On-time delivery: 81 %"]}).json()

    assert body["mode"] == "page" and body["trace"] is None and body["answer"] == "Delivery is 'Act now' at 81 %."
    assert "<page_data>" in human(fake) and "<trace_data>" not in human(fake)
    assert wh.calls == []                                                          # nothing read for it


def test_mysql_down_during_a_trace_keeps_todays_way(signed_in, monkeypatch, main_model, fake_ask, mysql):
    def down(sql, params=(), max_rows=500):
        raise warehouse.WarehouseUnavailable("MySQL is down")
    monkeypatch.setattr(warehouse, "run_select_params", down)
    kg.clear_cache()
    use_fake_ai(monkeypatch, [("NEEDS_DATA: Where did the parts of SN-1-001 come from?", 400)])

    body = ask(signed_in, "Where did the parts of SN-1-001 come from?").json()

    assert body["mode"] == "data" and body["answer"] == ANSWER and body["trace"] is None   # the hand-over, as before
    assert fake_ask == ["Where did the parts of SN-1-001 come from?"]


def test_a_trace_without_an_ai_model_is_a_503_and_at_the_daily_limit_a_429(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [daily_limit_error(MAIN), daily_limit_error(MAIN), daily_limit_error(BACKUP)])
    assert ask(signed_in, "Where did the parts of SN-1-001 come from?").status_code == 429
    monkeypatch.setattr(agent, "_ask_models", lambda *a, **k: (_ for _ in ()).throw(agent.AIUnavailable("down")))
    r = ask(signed_in, "Where did the parts of SN-1-001 come from?")
    assert r.status_code == 503 and r.json()["error"] == "down"


def test_a_follow_up_refers_back_to_the_earlier_id(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [("SN-1-001 went to Aurora Hydraulics.\nPath: Pump serial SN-1-001 › customer "
                                      "Aurora Hydraulics Private Limited", 700)])
    history = [{"role": "user", "text": "Where did the parts of SN-1-001 come from?"},
               {"role": "assistant", "text": "From LOT-MOT-1 and FL-1-SA."}]

    body = ask(signed_in, "And where did it go?", history=history).json()

    assert body["trace"]["start"] == "serial:SN-1-001" and body["trace"]["direction"] == "forward"
    assert "User: Where did the parts of SN-1-001 come from?" in human(fake)      # the earlier turns, as today


def test_trace_ask_is_only_the_trace_path(signed_in, user, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [(ANSWERED, 900)])
    assert page_help.trace_ask(user, "graph", {}, "Why is Delivery late?") is None and fake.calls == []
    reply = page_help.trace_ask(user, "graph", {}, "Which customers got pumps built with the lot of claim CLM-1?")
    assert reply["mode"] == "trace" and reply["trace"]["start"] == "claim:CLM-1" and len(fake.calls) == 1


# ---------- the streamed ask ----------

def test_a_streamed_trace_answer_comes_piece_by_piece_with_the_trace_block(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [(ANSWERED, 1200)])

    events = stream(signed_in, "Which customers got pumps built with the lot of claim CLM-1?")

    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert tokens.startswith("Claim CLM-1's suspected lot") and "Path: Warranty claim CLM-1" in tokens
    assert "FOLLOW" not in json.dumps(events[:-1])                                 # the line is never streamed
    done = events[-1]
    assert done["type"] == "done" and done["mode"] == "trace" and done["tokens"] == 1200
    assert done["trace"]["link"] == "/graph?trace=claim:CLM-1&dir=forward" and len(done["suggestions"]) == 3
    assert not [e for e in events if e["type"] == "status"]                        # no database hand-over


def test_a_streamed_unknown_id_is_the_404_text(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [])
    events = stream(signed_in, "Where did SN-404 come from?")
    assert [e["type"] for e in events] == ["done"] and fake.calls == []
    assert events[0]["answer"].startswith("No pump serial SN-404") and events[0]["trace"]["found"] is False


def test_a_streamed_trace_at_the_daily_limit_is_a_429_event(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [daily_limit_error(MAIN), daily_limit_error(MAIN), daily_limit_error(BACKUP)])
    events = stream(signed_in, "Where did the parts of SN-1-001 come from?")
    assert events[-1]["type"] == "error" and events[-1]["status"] == 429


# ---------- no demo words; the Lifecycle keeps its basis ----------

def test_a_trace_answer_on_another_page_has_no_demo_words(signed_in, wh, monkeypatch, main_model):
    use_fake_ai(monkeypatch, [("This is simulated data. Lot LOT-MOT-1 went into 4 other pumps.\n"
                               "Path: Warranty claim CLM-1 › lot LOT-MOT-1 › 4 other pumps", 700)])

    body = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-1?", page="maintenance").json()

    assert "simulated" not in body["answer"].lower() and body["answer"].startswith("Lot LOT-MOT-1 went into")


def test_on_the_lifecycle_the_trace_keeps_its_basis(signed_in, wh, monkeypatch, main_model):
    fake = use_fake_ai(monkeypatch, [("Lot LOT-MOT-1 went into 4 other pumps (simulated records).\n"
                                      "Path: Warranty claim CLM-1 › lot LOT-MOT-1 › 4 other pumps", 700)])

    body = ask(signed_in, "Which customers got pumps built with the lot of claim CLM-1?", page="lifecycle",
               context={"title": "Product Lifecycle"}).json()

    assert body["mode"] == "trace" and "(simulated records)" in body["answer"]
    assert "Basis: the trace records are Simulated" in trace_data(fake)
    assert "Name that basis" in system(fake) and "never the words demo or synthetic" in system(fake).lower()
    assert page_help.keeps_basis("lifecycle") and not page_help.keeps_basis("graph")
    assert page_help.TRACE_BASIS_SYSTEM_PROMPT != page_help.TRACE_SYSTEM_PROMPT


def test_the_trace_prompts_are_registered_and_every_other_reply_has_no_trace_block():
    from portal.lc import calls
    assert {"page_help_trace", "page_help_trace_lifecycle"} <= set(calls.CHAINS)
    assert page_help.empty_reply()["trace"] is None
