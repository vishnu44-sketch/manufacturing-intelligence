# Trace of the digital thread - design note

19-Dec-2026. Step 2 of the owner's traceability plan: (1) 20 trace questions and the before score (5 / 20, see
`trace_eval.md`), (2) THIS: the backend trace, (3) trace search on the Knowledge graph page, (4) the page chatbot answers
trace questions, (5) the after score. This note lives in `docs_design/` (not embedded into the AI's document store).

Code: `portal/graph_trace.py` (the reads; its docstring has the reply shapes), `portal/graph_trace_api.py` (the two
views), routes in `portal/urls.py`, tests `portal/tests/test_graph_trace.py`. Read-only fixed SQL with driver parameters
(`warehouse.run_select_params`), no AI call, nothing written, no data change.

## 1. The chain

supplier (`sim_suppliers`, `sim_material_lots.supplier_id`) -> material lot (`sim_material_lots`; goods receipts
`sim_goods_receipts`, incoming inspections `sim_incoming_inspections`, outside processes `sim_outside_process_orders` ->
`sim_subcontractors`) -> production order (`sim_material_issues.lot_no -> order_no`; a sub-assembly / machined-part
order makes a lot, `source_order_no`, issued to the next order up) -> work centre (`sim_operation_logs.work_centre_code`;
the machine = the work centre; the Machine Health machine only where `sim_work_centres.machine_id` is set: CNC-MC01 ->
MC01, CNC-MC02 -> MC02) -> inspection result (`sim_inspection_results` by `serial_no` / `order_no`, index lookups only)
-> nonconformance (`sim_nonconformances`) -> pump serial (`sim_serials.order_no`, `sim_as_built_lines`) -> shipment ->
customer (`sim_serial_allocations`, `sim_shipments`, `dim_customers` - the real customers, kind "real") -> service ticket
/ warranty claim (`.serial_no`; a claim names a suspected item and lot).

UP (backward) follows the material issues upward with `WITH RECURSIVE` from a serial's / an order's order: every order
that built it, including a sub-assembly of ANOTHER order tree (a sub-assembly lot can be issued to two finished orders).
DOWN (forward) follows them downward from lots: every lot made from them, every order that used one, every pump of
those orders. The same rules as the truth SQL of `portal/evals/trace_questions.py`.

## 2. API (every signed-in user, GET; 400 / 404 / 503 JSON, never 500)

    GET /api/graph/trace?start=<type:key>&direction=backward|forward[&hop=<name>&offset=N][&limit=1..50]
                         [&from=YYYY[-MM[-DD]]&to=YYYY[-MM[-DD]]]
    GET /api/graph/trace/rank?kind=supplier|work_centre|lot|defect|item&measure=nc|claim[&from=&to=&offset=&limit=]

Starts: `serial:`, `lot:`, `supplier:`, `work_centre:` (also `wc:`), `plan:` (a production order, any level; also
`order:`), `claim:`, `ticket:`, `nc:`. New node types next to the Knowledge graph's: lot, work_centre, inspection, nc,
receipt, incoming, subcontractor, machine, defect (plus its serial, shipment, customer, ticket, claim, plan, supplier,
item). Every node: `{id, type, type_name, key, label, sub, stage, simulated, kind, data}`.

## 3. The hops

- serial backward: order, as_built (component lots, role, component serial, supplier), inspections (failed first, with
  the failed count), orders (UP), supplier_lots, suppliers, work_centres (with the machine), failed_checks, ncs.
- serial forward: shipment, customer, tickets, claims.
- claim backward: serial, ticket, suspected_lot, lot_supplier, shipment, customer, then the serial's backward hops.
- claim forward (the owner's rule): serial, ticket, suspected_lot, lot_supplier, used_in, other_pumps (the claim's own
  pump left out), shipments, customers, tickets, claims (the other claims on those pumps).
- ticket: serial, claim (+ the claim's suspected lot / supplier), then as a claim (backward: the serial's hops;
  forward: shipment, customer, and the suspected lot's other pumps when the claim names one).
- lot backward: supplier (or made_by: the order that made it), receipts, incoming, subcontractors; a made lot adds the
  UP hops of its order. lot forward: supplier / made_by, ncs (on the lot), suspected_in (claims), used_in, pumps,
  shipments, customers, tickets, claims.
- plan backward: parent, the UP hops. plan forward: parent, used_in (the order itself + every order that used what it
  made), pumps, shipments, customers, tickets, claims.
- nc backward: order, work_centre (of its operation), checks (the failed check that raised it), lot, lot_supplier,
  orders / supplier_lots / suppliers / ncs (UP from its order). nc forward: order, then the order's DOWN hops.
- supplier (in a period): lots (received); backward: receipts, incoming; forward: ncs (detected, any of its lots, with
  the top defect codes), suspected_in (claims dated), used_in / pumps / shipments / customers / tickets / claims DOWN
  from the lots received in the period.
- work_centre (in a period): machine (only CNC-MC01 / CNC-MC02), orders (run); backward: supplier_lots, suppliers (the
  material issued to those orders); forward: ncs (detected there), pumps / shipments / customers / tickets / claims DOWN
  from what those orders made (+ the pumps of a finished order run there).
- Period of a supplier / work centre start: `from` / `to`, default the 30 days up to its newest record (said in a note).

## 4. Grouping, expanding, the path

- A hop never lists thousands of rows: `count` + ONE page (`limit`, default 10, at most 50) + `has_more`.
- `group` = what the page draws as one node: `{id: group:<direction>:<start>:<hop>, type, label: "152 pumps", count}`.
- `expand` = what opens it: `{start, direction, hop, offset (next page; None at the end), limit, from, to, parent
  (the node id or hop:<name> it hangs under), parent_ids, filter, url}`; `?hop=<name>&offset=N` gives that hop only.
- `path` = the "why": one step per hop `{step, hop, from, to, link, via (tables.columns), sql (step name), count, ids}`.
- `summary` = `{counts: {hop: count}, text}`; `notes`; `as_of` (the newest NC / claim / shipment day).

## 5. Ranking

supplier (an NC's lot / a claim's suspected lot that is a supplier delivery), work_centre (an NC's operation; a claim's
pump -> its order tree by `top_order_no` -> the work centres that ran it, distinct claims), lot (with its supplier),
defect (NC defect code; for claims the failure mode - a claim has no defect code), item (NC item / suspected item, with
the suppliers that deliver it). Each row: rank, node, count, share of the period's records; plus `measured` and
`unlinked` (records without that link, e.g. an NC on a made lot has no supplier).

## 6. Caches and a new data load

- The replies are kept in `knowledge_graph._cache` (CACHE_SECONDS, key `("trace", ...)`); `graph_trace.clear_cache()`
  forgets only those.
- The loads run in other processes (loader, `ml/` generators - each DROPs and re-CREATEs its tables). At most once a
  minute (`knowledge_graph.DATA_CHECK_SECONDS`) `_cached()` reads `COUNT(*), MAX(create_time), MAX(update_time)` of
  `information_schema.tables` for ss_gold (readable by the read-only login, ~0.06 s). CREATE_TIME comes from the data
  dictionary and is always current (MySQL 8 caches UPDATE_TIME for `information_schema_stats_expiry` = 24 h, so it may
  lag - a later change only clears once more). A changed version clears every graph cache: knowledge_graph (also the
  graph_lifecycle, graph_guided and graph_trace entries) and graph_bom's index. MySQL down = no check, no clear.
  The tests switch it off in `conftest.py` (`no_graph_data_check`); `test_graph_trace.py` tests it.
- Audit fix: an expired entry was never removed (every key of every day stayed for the life of the process). Now a
  store past CACHE_PRUNE_AT (200) entries removes the expired ones, and never more than CACHE_MAX (2,000) are kept.

## 7. The Actual fix (graph_guided.py)

The ACTUAL band showed the picked pre-plan order with the pre-plan's own id, so the chain drew `plan:PO-x -> plan:PO-x`
(a self-link; the page treated a click on it as a click on the top card). An ACTUAL card is now its own node
`actual:<order_no>` (type plan, view actual): the link is `plan:PO-x -ACTUAL-> actual:PO-x`. A stage-9 step is
`actual:<order_no>`; `plan:<order_no>` there is still read. `actual:<order_no>` as a first step = that order as a
pre-plan start. The page needs no change (it sends the card id it was given).

## 8. Speed (laptop, live ss_gold, each hop on its own after a cache clear)

- serial / claim / ticket / lot / order / nc hops: 0.1 - 0.4 s each (a whole reply 0.4 - 1.2 s).
- supplier (30 days): 0.2 - 0.4 s a hop (1.3 - 1.7 s a reply); CNC-MC01 (30 days): 0.2 - 0.4 s a hop.
- The busiest work centre SAW-01 (~3,400 orders a month): 2 - 4.3 s a hop, ~20 s a whole forward reply - the only
  starts over 2 s a hop. Cause: `sim_operation_logs` has an index on `work_centre_code` but not on
  `(work_centre_code, run_start)`, so a period reads all ~90,000 rows of the work centre.
- EXPLAIN of every trace SQL: no full scan of a large table except `sim_material_lots` (120k rows, no index on
  `supplier_id`) in the supplier hops (0.1 - 0.5 s).
- Indexes that would help (NOT created - the app login is read-only; the owner decides):
  - `CREATE INDEX ix_sim_operation_logs_work_centre_code_run_start_order_no ON sim_operation_logs (work_centre_code,
    run_start, order_no);` - declare in `ml/production_demo.py` (the operation logs MlTable `indexes=[...]`:
    `("work_centre_code", "run_start", "order_no")`).
  - `CREATE INDEX ix_sim_material_lots_supplier_id_received_at ON sim_material_lots (supplier_id, received_at);` -
    declare in `ml/production_demo.py` (the material lots MlTable: `("supplier_id", "received_at")`). Optional.

## 9. The 20 trace questions answered by the trace module (its own correctness, not the chatbot score)

A read-only scratchpad script answers each question of `portal/evals/trace_questions.py` with `graph_trace.trace()` /
`rank()` (only the hops that answer it go into the graded text) and grades it with `trace_grading.grade()` against the
live truth SQL: 20 / 20 PASS on 19-Dec; the counts were also compared one by one with the truth rows (all equal).

## 10. Step 3: the trace search on the Knowledge graph page (19-Dec)

- `GET /api/graph/trace/find?q=<text>[&limit=1..10]` (`graph_trace.find`, view `graph_trace_api.find`): the ids that START
  with the text, at most 10 per start type, an exact id first - serial_no, lot_no, supplier_id, work_centre_code,
  order_no, claim_no, ticket_no, nc_no (each a primary key: an index range read); the 7 suppliers and 39 work centres also
  by a part of their name. `claim:CLM-006` looks only at claims. ONE fixed SQL (a UNION ALL of the chosen types' parts),
  the text a driver parameter; under 2 characters nothing is read; a text with a LIKE wildcard (`%`, `_`) or another
  sign is a 400. ~0.05 s live. Reply `{q, type, results [node], counts {type: n}, hint}`.
- `_join` fix: a missing count ("lots", "pumps") made a line end in "· False" (a supplier / shipment / customer node);
  a False part is now left out (the reply shape is unchanged).
- The page (`frontend/src/components/GraphTrace.tsx`, `traceData.ts`, `charts/TraceChart.tsx` + `traceOption.ts`,
  `traceApi.ts`): "Trace" next to Browse; the address `/graph?trace=<start>&dir=backward|forward&open=<hop>...&from=&to=`
  (`/graph?trace=` = the ranking, `&rank=&measure=&from=&to=`). A hop is one card (its group, or its one record), a group
  opens on a click (its first page; "+N more" / Show more read `PAGE_MORE` = 25 more with the hop's expand values),
  at most 60 cards drawn (`VISIBLE_CAP`); the path bar lists every hop with its count; a slow trace can be cancelled
  (AbortController, also when another trace starts). The page assistant gets the start, direction, period, the path
  (a list) and the records drawn per hop (`traceData.traceHelpContext`) - step 4 makes it answer trace questions.

## 11. Step 4: the page chatbot answers trace questions (19-Dec)

- `portal/page_trace.py`: a question on any page is checked by fixed rules (ids by regex, direction words, ranking
  words, periods - `page_help.md` section 10); a trace question is answered by THIS module (`trace()` with `limit=15`,
  or `rank()`) - fixed parameterised SQL, never AI-written - and only the compact result (path with counts, the first
  records, totals, as_of) goes to the page assistant's one AI call. The Assistant's routing is unchanged.
- With no id in the question the chatbot uses this page's trace start (`selection.selected_card.name`, then
  `selection.trace_start` of `traceHelpContext`) when the question has a trace word.
- The answer carries `trace.link` = this page's address (`/graph?trace=<start>&dir=<dir>[&from=&to=]`, the ranking
  `/graph?trace=&rank=&measure=&from=&to=`); the panel shows "Open in Knowledge graph ›".
- `NotFound` of a typed id = the answer (plain words, no AI call); `BadRequest` / MySQL errors = the chatbot answers
  as before.
