"""The TRACE set (evals/trace_questions.py), its grading (evals/trace_grading.py) and the command run_trace_eval.
No Groq, no MySQL: the warehouse reads and the page chatbot (page_help.ask) are fakes."""
import json
import re
from datetime import datetime
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from portal import page_help
from portal.evals import trace_grading
from portal.evals.trace_questions import ITEMS, KINDS, TABLES
from portal.lc import calls as lc_calls
from portal.lc.calls import LcRequest
from portal.management.commands import run_eval, run_trace_eval
from portal.rag import agent, sql_guard
from portal.tests.test_agent import use_fake_ai

IDS = [item["id"] for item in ITEMS]


def inline(sql, params):
    """The SQL with its driver parameters written in (as the driver sends it), for the guard."""
    return sql % tuple(f"'{p}'" for p in params)


# ---------- the question set ----------

def test_20_questions_with_id_kind_text_sql_and_grading():
    assert IDS == [f"TR{n:02d}" for n in range(1, 21)]
    for item in ITEMS:
        assert set(item) == {"id", "kind", "question", "truth", "facts", "pick"}, item["id"]
        assert item["kind"] in KINDS and len(item["question"]) > 30 and item["pick"]
        assert item["truth"] and item["facts"]
        for fact in item["facts"]:
            assert fact.get("q", "main") in item["truth"], item["id"]
            assert fact["label"] and fact["col"]


def test_7_backward_7_forward_6_ranking():
    kinds = [item["kind"] for item in ITEMS]
    assert (kinds.count("backward"), kinds.count("forward"), kinds.count("ranking")) == (7, 7, 6)


def test_claim_to_lot_to_other_pumps_to_customers_is_in_the_forward_set():
    forward = [item for item in ITEMS if item["kind"] == "forward" and item["question"].lower().startswith(("warranty claim", "claim"))]
    assert len(forward) == 2
    for item in forward:
        assert any("sim_warranty_claims" in sql and "pumps" in sql for sql, _ in item["truth"].values())


def test_every_truth_sql_is_a_parameterised_read_only_select_that_passes_the_guard():
    for item in ITEMS:
        for name, (sql, params) in item["truth"].items():
            assert isinstance(params, tuple), (item["id"], name)
            assert sql.count("%s") == len(params), (item["id"], name)
            assert not re.search(r"\b(insert|update|delete|drop|alter|create|replace)\b", sql, re.I), item["id"]
            sql_guard.check_sql(inline(sql, params), TABLES)   # raises GuardError when not allowed


def test_no_truth_sql_scans_the_inspection_results_without_an_index():
    for item in ITEMS:
        for sql, _ in item["truth"].values():
            if "sim_inspection_results" in sql:
                assert "serial_no = %s" in sql, item["id"]   # ix_sim_inspection_results_serial_no


# ---------- the grading ----------

ITEM = {"id": "TX", "kind": "backward", "question": "?",
        "truth": {"main": ("SELECT 1", ()), "count": ("SELECT 2", ())},
        "facts": [{"col": "serial_no", "label": "pump serial"}, {"col": ["supplier_id", "supplier_name"], "label": "supplier"},
                  {"q": "count", "col": "n", "label": "pumps", "number": True}]}
TRUTH = {"main": {"columns": ["serial_no", "supplier_id", "supplier_name"],
                  "rows": [["SN-TP-1351-001", "SUP04", "Synthetic Supplier 04 - bearings and seals"]]},
         "count": {"columns": ["n"], "rows": [[1234]]}}


def grade(answer, **saved):
    return trace_grading.grade(ITEM, {"answer": answer, **saved}, TRUTH)


def test_grade_pass_partial_and_fail():
    assert grade("Pump SN-TP-1351-001 has material from SUP04; 1,234 pumps.")[:2] == ("PASS", [])
    verdict, reasons, hits, total = grade("Pump SN-TP-1351-001 from SUP04.")
    assert (verdict, hits, total) == ("PARTIAL", 2, 3) and reasons == ["missing pumps 1234"]
    verdict, reasons, *_ = grade("I could not find that pump.")
    assert verdict == "FAIL" and len(reasons) == 3
    assert grade("", error="The AI model's daily limit is used up")[0] == "FAIL"
    assert grade("SN-TP-1351-001 SUP04 1234", error="busy")[1] == ["no answer: busy"]


def test_a_name_is_found_without_the_hidden_word_and_an_id_only_as_a_whole_word():
    assert grade("SN-TP-1351-001, Supplier 04 - Bearings and Seals, 1234")[0] == "PASS"   # "Synthetic" hidden
    assert grade("SN-TP-1351-001, supplier 04, 1234")[0] == "PASS"                        # the name before " - "
    assert grade("SN-TP-1351-0012, SUP04, 1234")[0] == "PARTIAL"                          # another serial
    assert grade("SN-TP-1351-001-A, SUP04, 1234")[0] == "PARTIAL"


def test_a_number_is_found_within_its_tolerance_and_never_inside_an_id():
    assert grade("SN-TP-1351-001 SUP04 about 1,240 pumps")[0] == "PASS"       # 0.5 % off (tolerance 1 %)
    assert grade("SN-TP-1351-001 SUP04 about 1,300 pumps")[0] == "PARTIAL"
    small = {**TRUTH, "count": {"columns": ["n"], "rows": [[4]]}}
    assert trace_grading.grade(ITEM, {"answer": "SN-TP-1351-001 SUP04 5 pumps"}, small)[0] == "PARTIAL"   # exact
    assert trace_grading.grade(ITEM, {"answer": "SN-TP-1351-004 SUP04 LOT-RM0004"}, small)[0] == "FAIL"


def test_the_rows_preview_counts_as_shown_text():
    preview = {"headers": ["serial_no", "pumps"], "rows": [["SN-TP-1351-001", "1,234"]]}
    assert grade("Supplier 04 delivered it.", rows_preview=preview)[0] == "PASS"


def test_a_date_and_a_company_name_may_be_written_in_several_ways():
    item = {"facts": [{"col": "released_at", "label": "release"}, {"col": "customer_name", "label": "customer"}],
            "truth": {"main": ("SELECT 1", ())}}
    truth = {"main": {"columns": ["released_at", "customer_name"],
                      "rows": [[datetime(2024, 4, 20, 13, 46), "Tejas Metal Works Private Limited"]]}}
    for answer in ("released 20-Apr-2024 to Tejas Metal Works", "on 20 April 2024 - Tejas Metal Works Pvt. Ltd.",
                   "2024-04-20, Tejas Metal Works Private Limited"):
        assert trace_grading.grade(item, {"answer": answer}, truth)[0] == "PASS", answer


def test_a_work_centre_may_be_named_by_its_code_or_its_name():
    item = {"facts": [{"col": ["work_centre_code", "work_centre_name"], "label": "work centre"}],
            "truth": {"main": ("SELECT 1", ())}}
    truth = {"main": {"columns": ["work_centre_code", "work_centre_name"],
                      "rows": [["INSP-DIM", "Dimensional inspection (gauges)"], ["SAW-01", "Bandsaw - cut blanks and risers"]]}}
    assert trace_grading.grade(item, {"answer": "Dimensional inspection: 5,772; Bandsaw: 1,805"}, truth)[0] == "PASS"
    assert trace_grading.grade(item, {"answer": "INSP-DIM 5,772 and SAW-01"}, truth)[0] == "PASS"


def test_a_ranking_row_tied_with_the_next_one_is_not_graded():
    item = {"facts": [{"col": "code", "label": "code", "rows": 2, "tie": "n"}], "truth": {"main": ("SELECT 1", ())}}
    truth = {"main": {"columns": ["code", "n"], "rows": [["A-01", 9], ["B-02", 5], ["C-03", 5]]}}
    facts = trace_grading.expected_facts(item, truth)
    assert [f["values"] for f in facts] == [["A-01"]]               # B-02 and C-03 are tied at the cut
    assert trace_grading.grade(item, {"answer": "A-01 then C-03"}, truth)[0] == "PASS"


def test_no_truth_rows_is_a_fail_that_says_so():
    empty = {"main": {"columns": ["serial_no"], "rows": []}, "count": {"columns": ["n"], "rows": []}}
    assert trace_grading.grade(ITEM, {"answer": "x"}, empty)[1] == ["the truth SQL returned no rows - fix the question"]


def test_failure_kinds():
    kind = trace_grading.failure_kind
    assert kind({"error": "limit"}, "FAIL") == "no answer (error / limit)"
    assert "too large" in kind({"error": "x", "log": ["the question was too large for Groq"]}, "FAIL")
    assert kind({"mode": "page"}, "FAIL").startswith("answered from the page only")
    assert kind({"mode": "data", "status": "nodata"}, "FAIL") == "the Assistant gave no data answer (status nodata)"
    assert kind({"mode": "data", "status": "ok", "sql": "SELECT 1"}, "PARTIAL").startswith("the SQL ran")
    assert kind({"mode": "data"}, "PASS") == ""
    # 19-Dec, step 4 (--via page): the page assistant's trace path
    assert kind({"mode": "not_trace"}, "FAIL").startswith("not detected as a trace question")
    assert kind({"mode": "trace", "trace": {"found": False}}, "FAIL").startswith("the trace did not find the record")
    assert kind({"mode": "trace", "trace": {"found": True}, "trace_verdict": "PARTIAL"}, "FAIL").startswith(
        "the trace data given to the AI did not hold")
    assert kind({"mode": "trace", "trace": {"found": True}, "trace_verdict": "PASS"}, "PARTIAL").startswith(
        "the trace data held the facts but the AI")


# ---------- the command ----------

NUMBER_COLUMNS = {f["col"] for item in ITEMS for f in item["facts"] if f.get("number")}


def fake_value(column):
    return 7 if column in NUMBER_COLUMNS or column in ("n", "pumps") else f"V-{column.upper()}"


def every_column():
    columns = {"n", "pumps"}
    for item in ITEMS:
        for fact in item["facts"]:
            columns.update(fact["col"] if isinstance(fact["col"], list) else [fact["col"]])
    return sorted(columns)


@pytest.fixture
def fake_warehouse(monkeypatch):
    """Every truth query returns one row with every fact column (V-<COLUMN>, numbers 7)."""
    columns, sent = every_column(), []

    def run(sql, params=(), max_rows=500):
        sent.append((sql, params))
        return {"columns": columns, "rows": [[fake_value(c) for c in columns]], "truncated": False}
    monkeypatch.setattr(trace_grading.warehouse, "run_select_params", run)
    return sent


FULL_ANSWER = " ".join(str(fake_value(c)) for c in every_column())


@pytest.fixture
def asked(monkeypatch):
    """page_help.ask replaced: TR02 answers nothing useful, TR03 is answered from the page, the rest in full."""
    seen = []

    def fake_ask(user, page, context, question, history=None, chat_id=None):
        seen.append((page, context, question))
        if "SN-TP-1351-001" in question:
            return {**page_help.empty_reply(), "mode": "data", "answer": "No data found."}
        if "SN-TP-1442-005" in question:
            return {**page_help.empty_reply(), "mode": "page", "answer": "This page shows the chain."}
        return {**page_help.empty_reply(), "mode": "data", "answer": FULL_ANSWER}
    monkeypatch.setattr(page_help, "ask", fake_ask)
    return seen


@pytest.fixture
def results_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)
    return tmp_path


@pytest.mark.django_db
def test_a_run_asks_the_page_chatbot_grades_and_writes_the_report(results_dir, fake_warehouse, asked, staff):
    out = results_dir / "trace.json"
    call_command("run_trace_eval", "--cap", "1000000", "--out", str(out))

    assert len(asked) == 20 and {page for page, _, _ in asked} == {"graph"}
    assert asked[0][1] == {"title": "Knowledge graph"} and asked[0][2] == ITEMS[0]["question"]
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert list(saved) == IDS
    assert saved["TR01"]["verdict"] == "PASS" and saved["TR01"]["mode"] == "data"
    assert saved["TR02"]["verdict"] == "FAIL" and saved["TR03"]["failure"].startswith("answered from the page only")
    assert all(key in saved["TR01"] for key in ("question", "answer", "calls", "tokens", "asked_at", "expected"))
    report = out.with_suffix(".txt").read_text(encoding="utf-8")
    assert "SCORE: 18 / 20 PASS (PARTIAL 0, FAIL 2)" in report
    assert "backward: PASS 5 / 7" in report and "forward : PASS 7 / 7" in report and "ranking : PASS 6 / 6" in report
    assert "TR03 backward FAIL" in report and "most common reasons" in report

    call_command("run_trace_eval", "--cap", "1000000", "--out", str(out))
    assert len(asked) == 20                                    # all answered: nothing asked again


@pytest.fixture
def traced(monkeypatch):
    """--via page: page_help.trace_ask replaced - TR02 is not detected (None), TR03 answers only part; the compact trace
    text (Command.trace_text) holds every fact except for TR02. The panel (page_help.ask) must never be asked."""
    seen = []

    def fake_trace_ask(user, page, context, question, history=None, chat_id=None):
        seen.append((page, context, question))
        if "SN-TP-1351-001" in question:
            return None
        answer = "Only part." if "SN-TP-1442-005" in question else FULL_ANSWER
        return {**page_help.empty_reply(), "mode": "trace", "answer": answer, "trace": {"kind": "trace", "found": True}}
    monkeypatch.setattr(page_help, "trace_ask", fake_trace_ask)
    monkeypatch.setattr(run_trace_eval.Command, "trace_text",
                        staticmethod(lambda question: None if "SN-TP-1351-001" in question else FULL_ANSWER))
    monkeypatch.setattr(page_help, "ask", lambda *a, **k: pytest.fail("--via page never asks the panel"))
    return seen


@pytest.mark.django_db
def test_via_page_asks_only_the_trace_path_with_an_empty_context(results_dir, fake_warehouse, traced, staff):
    out = results_dir / "page.json"
    call_command("run_trace_eval", "--via", "page", "--cap", "1000000", "--out", str(out))

    assert len(traced) == 20 and {(page, json.dumps(context)) for page, context, _ in traced} == {("graph", "{}")}
    saved = json.loads(out.read_text(encoding="utf-8"))
    first = saved["TR01"]
    assert first["verdict"] == "PASS" and first["mode"] == "trace" and first["status"] == "trace"
    assert first["via"] == "page" and first["trace_verdict"] == "PASS" and first["trace"]["found"] is True
    assert saved["TR02"]["verdict"] == "FAIL" and saved["TR02"]["mode"] == "not_trace"
    assert saved["TR02"]["failure"].startswith("not detected") and saved["TR02"]["trace_verdict"] == "FAIL"
    assert saved["TR03"]["failure"] == "the trace data held the facts but the AI's answer left some out"
    report = out.with_suffix(".txt").read_text(encoding="utf-8")
    assert "the page assistant's trace path only (--via page)" in report
    assert "SCORE: 18 / 20 PASS" in report and "trace data given to the AI held every fact: 19 / 20" in report


@pytest.mark.django_db
def test_via_page_has_its_own_answers_file_and_a_smaller_estimate(results_dir, fake_warehouse, traced, staff):
    call_command("run_trace_eval", "--via", "page", "--ids", "TR13", "--cap", "1000000")
    assert [p.name.startswith("trace_page_") for p in results_dir.glob("*.json")] == [True]
    assert run_trace_eval.TRACE_ESTIMATE < run_trace_eval.ESTIMATE


@pytest.mark.django_db
def test_ids_and_a_regrade_without_ai(results_dir, fake_warehouse, asked, staff):
    out = results_dir / "some.json"
    call_command("run_trace_eval", "--ids", "TR05", "TR13", "--cap", "1000000", "--out", str(out))
    assert [q for _, _, q in asked] == [ITEMS[4]["question"], ITEMS[12]["question"]]
    saved = json.loads(out.read_text(encoding="utf-8"))
    saved["TR05"]["answer"] = "nothing"
    out.write_text(json.dumps(saved), encoding="utf-8")
    call_command("run_trace_eval", "grade", str(out), "--ids", "TR05", "TR13")
    assert len(asked) == 2
    assert json.loads(out.read_text(encoding="utf-8"))["TR05"]["verdict"] == "FAIL"
    with pytest.raises(CommandError, match="Not in the trace set"):
        call_command("run_trace_eval", "--ids", "TR99")


@pytest.mark.django_db
def test_a_run_counts_the_main_models_tokens_and_stops_before_the_cap(results_dir, fake_warehouse, monkeypatch, staff):
    use_fake_ai(monkeypatch, [("NEEDS_DATA: q", 4_000)] * 5)

    def ask_one_call(user, page, context, question, history=None, chat_id=None):
        lc_calls.chat(LcRequest("rewrite", {"earlier": "1. Q (latest)", "question": question}), 100, "low")
        return {**page_help.empty_reply(), "mode": "data", "answer": FULL_ANSWER}
    monkeypatch.setattr(page_help, "ask", ask_one_call)
    out = results_dir / "cap.json"
    call_command("run_trace_eval", "--cap", str(2 * run_trace_eval.ESTIMATE + 100), "--out", str(out))
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert list(saved) == ["TR01", "TR02", "TR03"]   # 4,000 a question: the 4th would pass the cap
    assert saved["TR01"]["calls"] == [{"model": agent.model_name(), "total": 4_000, "finish": "stop"}]
    assert "not asked yet 17" in out.with_suffix(".txt").read_text(encoding="utf-8")


@pytest.mark.django_db
def test_a_service_that_is_down_stops_the_run_and_is_not_a_score(results_dir, fake_warehouse, monkeypatch, staff):
    from portal.rag import store
    seen = []

    def qdrant_down(user, page, context, question, history=None, chat_id=None):
        seen.append(question)
        raise page_help.Unavailable(store.QDRANT_DOWN)
    monkeypatch.setattr(page_help, "ask", qdrant_down)
    out = results_dir / "down.json"
    call_command("run_trace_eval", "--cap", "1000000", "--out", str(out))
    assert len(seen) == 1 and not out.exists()               # nothing kept: the same command asks TR01 again later
    assert "not asked yet 20" in out.with_suffix(".txt").read_text(encoding="utf-8")


@pytest.mark.django_db
def test_memory_store_is_passed_to_the_one_model_run(results_dir, fake_warehouse, asked, monkeypatch, staff):
    seen = []

    class Recorder(run_eval.OneModel):
        def __init__(self, *args):
            seen.append(args[4])
            super().__init__(args[0], args[1], args[2], args[3], False, args[5])
    monkeypatch.setattr(run_eval, "OneModel", Recorder)
    call_command("run_trace_eval", "--ids", "TR01", "--cap", "1000000", "--memory-store",
                 "--out", str(results_dir / "m.json"))
    assert seen == [True] and len(asked) == 1


def test_the_auto_cap_keeps_30_percent_for_the_people(monkeypatch):
    monkeypatch.setattr(run_eval, "tokens_last_24h", lambda model: (50_000, 10_000))
    monkeypatch.setattr(agent, "daily_token_limit", lambda: 200_000)
    cap, line = run_trace_eval.Command().budget("m", "auto", used=0)
    assert cap == 140_000 - 60_000 - run_eval.SAFETY and "70 %" in line


def test_only_the_main_model_may_be_chosen():
    with pytest.raises(CommandError):
        call_command("run_trace_eval", "--model", "backup")


@pytest.mark.django_db
def test_truth_prints_the_expected_facts_without_ai(fake_warehouse, monkeypatch, capsys):
    monkeypatch.setattr(page_help, "ask", lambda *a, **k: pytest.fail("no question may be asked"))
    call_command("run_trace_eval", "truth", "--ids", "TR01")
    assert "TR01 backward pump serial: V-SERIAL_NO" in capsys.readouterr().out
    assert fake_warehouse and all(isinstance(params, tuple) for _, params in fake_warehouse)


def test_numbers_are_read_with_thousands_separators():
    assert trace_grading._numbers("13,501 NCs and 1,23,456 rows, 4.5 h, CNC-MC01") == [
        Decimal("13501"), Decimal("123456"), Decimal("4.5")]
