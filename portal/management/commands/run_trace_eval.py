"""Ask the 20 TRACE questions (evals/trace_questions.py) the way a user asks them TODAY in the page chatbot of the
Knowledge graph, grade the answers (evals/trace_grading.py) and write the score. Design note: docs_design/trace_eval.md.

python manage.py run_trace_eval                 ask the questions not answered yet in the --out file, grade, report
python manage.py run_trace_eval truth           the expected facts from our own SQL (no AI, 0 tokens)
python manage.py run_trace_eval grade FILE      grade a saved run again (no AI)
options: --ids TR01 TR13  --model main|groq-main (the only choice: the main Groq model)  --cap auto|N  --out FILE
         --memory-store (Qdrant off: the docs/ notes in a store in memory, as run_eval)
         --via panel|page  (19-Dec, step 4) panel = the whole panel (page_help.ask: a trace question goes the trace
         path, anything else the page call / the Assistant); page = ONLY the page assistant's trace path
         (page_help.trace_ask, page "graph", empty context): a question it does not detect is not asked anywhere
         (FAIL "not detected"), no Assistant hand-over - the "after" score of the traceability plan.

- Each question goes to page_help.ask(page "graph", context {"title": "Knowledge graph"} - what the page sends before
  a card is picked) under the same user run_eval uses (the first superuser). The page call decides; a data question is
  handed to the Assistant (text-to-SQL, its guard, History) - so the History rows of the hand-overs stay (as on the page).
- --via page: page_help.trace_ask(page "graph", context {}) - the trace (fixed SQL, 0 tokens) + ONE AI call. The answer
  is graded as before (what the panel shows); "trace_verdict" also grades the compact trace result the AI was given
  (page_trace.run: did the trace data hold the facts at all), so a miss says whether the trace or the AI lost the fact.
- Only the main Groq model is asked (run_eval.OneModel: a call of the second key or the backup is refused, no backup
  during the run). Token cap 'auto': 70 % of the model's daily Groq tokens (agent.daily_token_limit) minus what the app
  and the eval runs used in the last 24 hours (run_eval.tokens_last_24h) minus a safety margin; before each question
  about ESTIMATE tokens (one page call + one Assistant question) must still fit, else the run stops - run the same
  command again later (the same --out file): it goes on where it stopped.
- --out (default eval_results/trace_main_<date>_<time>.json): {id: the saved answer, its calls, tokens, verdict ...};
  the text report goes next to it (.txt): score X / 20 (PASS), per kind, per question, tokens, the commonest reasons.
"""
import json
import logging
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from ... import page_help, page_trace
from ...evals import trace_grading
from ...evals.trace_questions import ITEMS, KINDS
from ...models import Question
from ...rag import agent, store
from . import run_eval

log = logging.getLogger(__name__)

PAGE = "graph"
CONTEXT = {"title": "Knowledge graph"}
MODELS = {"main": "groq-main", "groq-main": "groq-main"}
TEST_SHARE = 0.70                     # Vishnu's rule: tests use at most 70 % of a model's daily Groq tokens
SAFETY = run_eval.SAFETY
PAGE_ESTIMATE = 2_000                 # the page call (prompt + a short reply)
ESTIMATE = PAGE_ESTIMATE + run_eval.ESTIMATE   # + one Assistant question when it is handed over
VIAS = ("panel", "page")
TRACE_CONTEXT = {}                    # --via page: the page assistant with an empty page context
TRACE_ESTIMATE = 4_000                # --via page: one trace call (system ~800 + trace data ~1,500 + a reply ~600)
# the app itself could not answer (a service down, the daily limit): not a score - the run stops, the question is not
# kept, and the same command asks it again later (19-Dec: Qdrant was down on the laptop, every answer was this text)
SETUP_ERRORS = (store.QDRANT_DOWN, agent.DB_DOWN, agent.STORE_EMPTY, agent.AI_DAILY_LIMIT, agent.AI_BUSY, agent.AI_DOWN,
                page_help.DAILY_LIMIT, page_help.TOO_FAST)


def pick_items(ids=()):
    wanted = set(ids)
    unknown = wanted - {item["id"] for item in ITEMS}
    if unknown:
        raise CommandError(f"Not in the trace set: {', '.join(sorted(unknown))}")
    return [item for item in ITEMS if not wanted or item["id"] in wanted]


def plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value) if isinstance(value, Decimal) else value


def facts_text(facts):
    return [f"{f['label']}: {' / '.join(str(plain(v)) for v in f['values'])}" for f in facts]


class Command(BaseCommand):
    help = "Ask the 20 trace questions in the page chatbot (Knowledge graph) and grade them (run | truth | grade FILE)."

    def add_arguments(self, parser):
        parser.add_argument("action", nargs="?", default="run", choices=["run", "truth", "grade"])
        parser.add_argument("file", nargs="?", help="grade: the saved run (.json)")
        parser.add_argument("--model", choices=list(MODELS), default="main",
                            help="the main Groq model only (groq-main); no backup model in a trace run")
        parser.add_argument("--cap", default="auto", help="token cap of this run: auto (70%% rule) or a number")
        parser.add_argument("--ids", nargs="+", default=[], help="only these questions, e.g. TR01 TR13")
        parser.add_argument("--out", help="the answers file (default eval_results/trace_main_<date>_<time>.json)")
        parser.add_argument("--memory-store", action="store_true",
                            help="Qdrant not running: build the same docs/ pieces in a store in memory (as run_eval)")
        parser.add_argument("--via", choices=VIAS, default="panel",
                            help="panel = page_help.ask (as the panel); page = only the page assistant's trace path")

    def handle(self, *args, **opts):
        items = pick_items(opts["ids"])
        if opts["action"] == "truth":
            for item in items:
                facts = trace_grading.expected_facts(item, trace_grading.run_truth(item))
                self.stdout.write(f"{item['id']} {item['kind']:8} {'; '.join(facts_text(facts)) or 'NO ROWS'}")
            return
        if opts["action"] == "grade":
            if not opts["file"]:
                raise CommandError("Give the saved run: run_trace_eval grade <file>.json")
            out = Path(opts["file"])
            results = json.loads(out.read_text(encoding="utf-8"))
            self.grade_all(items, results)
            out.write_text(json.dumps(results, indent=1, ensure_ascii=False, default=plain), encoding="utf-8")
            self.report(items, results, out)
            return
        self.run(items, opts)

    # ------------------------------------------------------------------ asking
    def budget(self, model, cap_option, used):
        """The token cap of this run (the 70 % rule) and the line that explains it."""
        if cap_option != "auto":
            return int(cap_option), f"cap {int(cap_option):,} (given)"
        app, evals = run_eval.tokens_last_24h(model)
        share = int(agent.daily_token_limit() * TEST_SHARE)
        cap = share - app - evals - SAFETY + used
        return cap, (f"budget {model}: 70 % of {agent.daily_token_limit():,} = {share:,}; app {app:,} + eval runs "
                     f"{evals:,} in the last 24 h, safety {SAFETY:,} -> cap {cap:,}")

    def run(self, items, opts):
        entry = run_eval.chosen_model(MODELS[opts["model"]])
        via = opts.get("via") or "panel"
        estimate = TRACE_ESTIMATE if via == "page" else ESTIMATE
        stamp = time.strftime("%Y-%m-%d_%H%M")
        name = "trace_page" if via == "page" else "trace_main"
        out = Path(opts["out"] or run_eval.RESULTS_DIR / f"{name}_{stamp}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        results = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        used = sum(saved.get("tokens") or 0 for saved in results.values() if isinstance(saved, dict))
        cap, line = self.budget(entry.model, opts["cap"], used)
        todo = [item for item in items if item["id"] not in results]
        self.stdout.write(line)
        self.stdout.write(f"trace set via {via}: {len(todo)} to ask of {len(items)}, about {estimate:,} tokens each "
                          f"(~{estimate * len(todo):,}), already used {used:,}; model {entry.model} ({entry.id})")
        self.stdout.write(f"answers file: {out}")
        user = get_user_model().objects.filter(is_superuser=True).first() or get_user_model().objects.first()
        if user is None:
            raise CommandError("No user yet: make one with  python manage.py createsuperuser")

        calls, logs = [], []
        with run_eval.OneModel(entry.model, False, calls, logs, opts["memory_store"], entry.key_env):
            for item in todo:
                qid = item["id"]
                if used + estimate > cap:
                    self.stdout.write(f"STOP before {qid}: {used:,} used + about {estimate:,} would pass the cap "
                                      f"{cap:,} - run the same command again later; it goes on from here")
                    break
                saved = self.ask_one(item, user, calls, logs, via)
                used += saved["tokens"]
                if saved["error"] in SETUP_ERRORS:
                    self.stdout.write(f"STOP at {qid} ({saved['tokens']:,} tokens): the app could not answer - "
                                      f"{saved['error']} Fix it and run the same command again (--memory-store when "
                                      "Qdrant is not running); this question is not kept")
                    break
                results[qid] = saved
                self.grade_all([item], results)
                out.write_text(json.dumps(results, indent=1, ensure_ascii=False, default=plain), encoding="utf-8")
                self.stdout.write(f"{qid}: {saved['verdict']} | {saved['mode']} | {saved['status']} | {saved['secs']} s"
                                  f" | {saved['tokens']:,} tokens | total {used:,} | {'; '.join(saved['reasons'])}")
                if saved.get("stop"):
                    self.stdout.write(f"STOP after {qid}: {saved['error']}")
                    break
        self.report(items, results, out)

    def ask_one(self, item, user, calls, logs=(), via="panel"):
        """One question in the page chatbot -> the saved answer (what the panel showed, the Assistant's SQL ...).
        via "page": only the trace path (page_help.trace_ask); the compact trace result is kept too (trace_text)."""
        page_help.clear_cache()                      # the per-user pace: a test run asks faster than a person
        c0, l0, started = len(calls), len(logs), time.perf_counter()
        reply, error, stop, trace_text = {}, "", False, None
        try:
            if via == "page":
                trace_text = self.trace_text(item["question"])
                reply = page_help.trace_ask(user, PAGE, dict(TRACE_CONTEXT), item["question"])
                if reply is None:
                    reply = {**page_help.empty_reply(), "mode": "not_trace"}
            else:
                reply = page_help.ask(user, PAGE, dict(CONTEXT), item["question"])
        except page_help.Limited as exc:
            error, stop = str(exc), True
        except page_help.Unavailable as exc:
            error, reply = str(exc), dict(exc.extra or {})
        except page_help.BadRequest as exc:
            error = str(exc)
        saved_question = Question.objects.filter(pk=reply.get("question_id")).first() if reply.get("question_id") else None
        return {
            "question": item["question"], "kind": item["kind"], "mode": reply.get("mode") or ("error" if error else ""),
            "answer": "" if error else reply.get("answer", ""), "rows_preview": reply.get("rows_preview"),
            "error": error, "stop": stop, "chat_id": reply.get("chat_id"), "question_id": reply.get("question_id"),
            "status": saved_question.status if saved_question else ("error" if error else reply.get("mode")
                                                                    if reply.get("mode") in ("page", "trace",
                                                                                             "not_trace") else ""),
            "sql": saved_question.sql if saved_question else "", "tries": saved_question.tries if saved_question else 0,
            "model": saved_question.model if saved_question else "",
            "calls": calls[c0:], "tokens": sum(call["total"] or 0 for call in calls[c0:]),
            "log": [m for m in list(logs)[l0:] if not m.startswith(("AI tokens", "Groq tokens"))][:30],
            "secs": round(time.perf_counter() - started, 1), "asked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            **({"via": via, "trace": reply.get("trace"), "trace_text": trace_text} if via == "page" else {}),
        }

    @staticmethod
    def trace_text(question):
        """The compact trace result the page assistant gives the AI for this question (no AI call), or None."""
        found = page_trace.detect(question, dict(TRACE_CONTEXT), [])
        if not found:
            return None
        try:
            result = page_trace.run(found, PAGE, dict(TRACE_CONTEXT))
        except page_trace.Skip:
            return None
        return result["not_found"] or result["text"]

    # ------------------------------------------------------------------ grading and the report
    def grade_all(self, items, results):
        """Grade every answered item with its truth read now; the verdict, reasons and expected facts are saved."""
        for item in items:
            saved = results.get(item["id"])
            if not isinstance(saved, dict):
                continue
            truth = trace_grading.run_truth(item)
            verdict, reasons, hits, total = trace_grading.grade(item, saved, truth)
            saved.update(verdict=verdict, reasons=reasons, facts_found=hits, facts_total=total,
                         expected=facts_text(trace_grading.expected_facts(item, truth)),
                         failure=trace_grading.failure_kind(saved, verdict))
            if "trace_text" in saved:   # --via page: did the trace data the AI got hold the facts at all
                saved["trace_verdict"] = (trace_grading.grade(item, {"answer": saved["trace_text"]}, truth)[0]
                                          if saved["trace_text"] else "FAIL")

    def report(self, items, results, out):
        """The text report (printed and written next to the answers file, .txt)."""
        graded = [(item, results[item["id"]], results[item["id"]].get("verdict", "FAIL"))
                  for item in items if isinstance(results.get(item["id"]), dict)]
        counts = {v: sum(1 for _, _, verdict in graded if verdict == v) for v in trace_grading.VERDICTS}
        tokens = sum(saved.get("tokens") or 0 for _, saved, _ in graded)
        via_page = any(saved.get("via") == "page" for _, saved, _ in graded)
        how = "the page assistant's trace path only (--via page)" if via_page else "page chatbot"
        lines = [f"Trace eval - {time.strftime('%d-%b-%Y %H:%M')} - {how} (page '{PAGE}'), main Groq model",
                 f"SCORE: {counts['PASS']} / {len(items)} PASS (PARTIAL {counts['PARTIAL']}, FAIL {counts['FAIL']}"
                 + (f", not asked yet {len(items) - len(graded)}" if len(graded) < len(items) else "") + ")",
                 f"tokens used: {tokens:,}", ""]
        if via_page:
            held = sum(1 for _, saved, _ in graded if saved.get("trace_verdict") == "PASS")
            lines[-1:-1] = [f"trace data given to the AI held every fact: {held} / {len(graded)}"]
        for kind in KINDS:
            mine = [verdict for item, _, verdict in graded if item["kind"] == kind]
            of = sum(1 for item in items if item["kind"] == kind)
            lines.append(f"{kind:8}: PASS {mine.count('PASS')} / {of}, PARTIAL {mine.count('PARTIAL')}, "
                         f"FAIL {mine.count('FAIL')}" + (f", not asked {of - len(mine)}" if len(mine) < of else ""))
        lines.append("")
        for item, saved, verdict in graded:
            lines.append(f"{item['id']} {item['kind']:8} {verdict:7} {saved.get('mode', ''):5} "
                         f"{saved.get('facts_found', 0)}/{saved.get('facts_total', 0)} facts {saved.get('tokens', 0):6,} tok "
                         f"{saved.get('secs', 0):6.1f} s | {item['question'][:70]}")
            if saved.get("reasons"):
                lines.append(f"      {'; '.join(saved['reasons'])[:300]}")
        lines += ["", "most common reasons (not PASS):"]
        lines += [f"  {count} x {reason}" for reason, count in
                  trace_grading.common_failures([(i, s, v) for i, s, v in graded])] or ["  (none)"]
        text = "\n".join(lines) + "\n"
        out.with_suffix(".txt").write_text(text, encoding="utf-8")
        self.stdout.write(text)
        self.stdout.write(f"report: {out.with_suffix('.txt')}")
        return counts
