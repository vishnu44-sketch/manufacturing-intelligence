# Trace test set - design note

19-Dec-2026. Step 1 of the owner's traceability plan: (1) 20 trace questions and the "before" score, (2) a backend
trace module, (3) trace search on the Knowledge graph page, (4) the page chatbot answers trace questions, (5) the
"after" score. This note lives in `docs_design/`, NOT in `docs/`, so it is not put into the AI's document store.

Code: `portal/evals/trace_questions.py` (the 20 questions, their truth SQL, facts and how the ids were picked),
`portal/evals/trace_grading.py` (the grading), `portal/management/commands/run_trace_eval.py` (asking and the report),
tests `portal/tests/test_trace_eval.py`. A SEPARATE set: the golden set (`portal/evals/questions.py`), the
Assistant's routing and prompts are not changed. No data change: the machine level is the WORK CENTRE.

## 1. The chain the questions follow

supplier (`sim_suppliers`, `sim_material_lots.supplier_id`) -> material lot (`sim_material_lots`) -> production order
(`sim_material_issues.lot_no / order_no`; a sub-assembly or machined-part order makes a lot, `source_order_no`, that
is issued to the next order up) -> work centre (`sim_operation_logs.work_centre_code`; only CNC-MC01 / CNC-MC02 have a
`machine_id`, MC01 / MC02) -> inspection result (`sim_inspection_results`, by `serial_no`) -> nonconformance
(`sim_nonconformances`: order, operation, lot, defect code) -> pump serial (`sim_serials`, `sim_as_built_lines`) ->
shipment / customer (`sim_serial_allocations`, `dim_customers`) -> service ticket / warranty claim
(`sim_service_tickets`, `sim_warranty_claims.suspected_lot_no`).

The truth SQL follows the material issues with `WITH RECURSIVE`: UP from a serial to every order that built it (a
sub-assembly lot can come from another finished order's sub-assembly order), DOWN from a lot to every pump that used
it. Every step is on an index; no truth query scans `sim_inspection_results` (2.15 M rows) - all run in under 1 s.

## 2. The 20 questions

Backward (7)
- TR01 claim CLM-00002 -> pump serial, suspected lot, its supplier
- TR02 serial SN-TP-1351-001 -> the suppliers of all its material (sub-assemblies included), number of supplier lots
- TR03 serial SN-TP-1442-005 -> the CNC work centres that machined its parts, the machines (MC01 / MC02)
- TR04 serial SN-CP-0023-008 (claimed) -> the nonconformances of its orders, defect codes
- TR05 serial SN-HM-0043-013 -> inspection checks, failed checks, the NC of the failure
- TR06 rejected claim CLM-00013 -> production order, release date, shipment, customer
- TR07 service ticket TKT-00004 -> pump, motor lot, motor supplier

Forward (7)
- TR08 bearing lot LOT-PP-BRG-L-001 -> pumps built, shipped, customers (counts)
- TR09 raw-material lot LOT-RM0001-081 -> the shipments of its pumps
- TR10 supplier SUP07, Sep 2026 -> NCs on its material, the commonest defect code
- TR11 work centre CNC-MC01 (machine MC01), Oct 2026 -> orders run, NCs raised there
- TR12 work centre CNC-MC02 on 8-Sep-2026 -> pumps built / shipped, their customers
- TR13 claim CLM-00683 -> suspected lot -> the other pumps of that lot -> their customers (owner's rule)
- TR14 claim CLM-01933 -> suspected lot -> other pumps, customers, other claims on those pumps (owner's rule)

Ranking (6)
- TR15 suppliers by warranty claims in 2026 (via the suspected lot)
- TR16 top 3 suppliers by NCs on their lots, FY 2025-26
- TR17 top 5 work centres by NCs in 2026
- TR18 top 3 supplier lots by warranty claims, with the top lot's supplier
- TR19 top 3 defect codes, Jul-Sep 2026
- TR20 the part named most often as suspected item in 2026, its claims and supplier

The ids were chosen by fixed rules on the 19-Dec data (each item's `pick` has the selection SQL); the generators use
fixed SEEDs, so the same rows come back after a rebuild. The expected answer is NOT stored: every grading run reads
the truth SQL again, so it follows the data.

## 3. Grading

- The key facts (ids, names, dates, counts) come from the truth rows (`facts` of each item).
- PASS = every fact is in what the panel shows (the answer + its rows preview); PARTIAL = at least half; FAIL = fewer,
  no answer, or the truth SQL returned nothing.
- An id is matched as a whole word (PO-TP-1351 is not found inside PO-TP-1351-SA); a name without the hidden
  "Synthetic" word and with or without "Pvt Ltd" / "Limited" / the text after " - " or " ("; a work centre by its code
  or its name; a date as 20-Apr-2024 / 20 April 2024 / 2024-04-20; a number within 1 % (small counts exact,
  1,234 = 1234).
- Ranking facts: a row tied with the first row past the graded ones is not graded (it could be listed in its place).

## 4. How to run

From the repo root (Git Bash), with MySQL up:

    venv/Scripts/python.exe manage.py run_trace_eval truth                   # the expected facts, no AI
    venv/Scripts/python.exe manage.py run_trace_eval --model groq-main       # ask + grade (Qdrant running)
    venv/Scripts/python.exe manage.py run_trace_eval --model groq-main --memory-store   # Qdrant not running
    venv/Scripts/python.exe manage.py run_trace_eval grade <file>.json       # grade a saved run again, no AI
    options: --ids TR01 TR13   --cap auto|N   --out <file>.json

- Each question goes to `page_help.ask` with page "graph" and the context `{"title": "Knowledge graph"}` (what the
  page sends before a card is picked), as the first superuser (as run_eval). The page call decides; a data question is
  handed to the Assistant, whose History rows stay.
- Only the main Groq model (groq-main): calls of the second key or the backup are refused (run_eval.OneModel).
- Budget: about 9,000 tokens a question (one page call + one Assistant question), ~180,000 for 20 - more than the 70 %
  test share (140,000 of 200,000) in one day. `--cap auto` stops before the share is passed; run the same command
  with the same `--out` file the next day and it goes on where it stopped.
- A service that is down (Qdrant, MySQL, the daily limit) stops the run and the question is not kept - it is not a score.
- Output: the JSON answers file (default `eval_results/trace_main_<date>_<time>.json`, not in git) and the text report
  next to it (`.txt`): SCORE X / 20 PASS, per kind, per question with the missing facts, tokens, commonest reasons.

## 5. The before score (19-Dec-2026, laptop, live ss_gold, groq-main only, `--memory-store`)

- SCORE: 5 / 20 PASS (PARTIAL 1, FAIL 14).
- backward 0 / 7, forward 0 / 7, ranking 5 / 6 (TR16 PARTIAL: the answer put the lots without a supplier - production
  receipts - in 3rd place).
- The page call handed every one of the 20 questions to the Assistant (NEEDS_DATA) - the routing is right.
- Why the others failed:
  - 13 x no answer: the Assistant's SQL request for a question naming one claim / serial / lot / work centre was
    larger than the main model accepts in one request (Groq 413, free tier tokens per minute). In the app the chain
    would then try the second key (same limit) and the backup model; the trace run allows only the main model.
  - 1 x (TR03) the SQL read only the finished order's operations, not the sub-assembly / machined-part orders, and
    found no CNC work centre (the multi-level trace is missing).
  - 1 x (TR16) a ranking that kept the lots without a supplier.
- Tokens: 93,792 for the scored run, plus 15,906 (page calls only) for a first run while Qdrant was down - every
  answer was "Qdrant is not reachable"; that run is not the score, and since then such a run stops at once.
- Files (laptop scratchpad): trace_before.json / trace_before.txt.

## 6. The after score (step 4: the page chatbot's trace path) - how to run

Not run yet (19-Dec: the day's Groq budget). The main session runs it another day:

    venv/Scripts/python.exe manage.py run_trace_eval --via page --model groq-main            # ask + grade
    venv/Scripts/python.exe manage.py run_trace_eval --via page --model groq-main --ids TR13 TR15   # a few first
    venv/Scripts/python.exe manage.py run_trace_eval grade <file>.json                         # grade again, no AI

- `--via page`: each question goes to `page_help.trace_ask(user, "graph", {}, question)` - ONLY the page assistant's
  trace path (`page_trace.detect` + `graph_trace`, 0 tokens, then ONE AI call with the compact trace result). A
  question it does not detect is not asked anywhere (mode `not_trace`, FAIL "not detected as a trace question") - no
  hand-over to the Assistant, no Qdrant needed. `--via panel` (the default) is the whole panel as the before score
  (`page_help.ask`; a trace question now also goes the trace path first).
- Grading as before: the answer the panel shows (`trace_grading.grade`). Extra for `--via page`: `trace_verdict` grades
  the compact trace result the AI was given (`trace_text` in the answers file), and the report says "trace data given
  to the AI held every fact: X / 20" - so a miss tells whether the trace or the AI lost the fact (failure kinds: not
  detected / the trace did not find the record / the trace data did not hold every fact / the AI's answer left some out).
- Budget: about 4,000 tokens a question (`TRACE_ESTIMATE`; the live check used 1,080 - 2,498), ~50,000-80,000 for 20 -
  fits the 70 % test share in one day; `--cap auto` stops before it is passed. Answers file default
  `eval_results/trace_page_<date>_<time>.json` (+ `.txt` report).
- Offline (no AI, 19-Dec): 20 / 20 detected with the right start / direction / ranking / period and 20 / 20 trace
  results hold every graded fact (scratchpad script: detection + `page_trace.run` + `trace_grading.grade` on the text).
