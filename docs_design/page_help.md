# Page chat assistant - design note

18-Dec-2026. The owner asked for "a small chatbot like websites have, that explains the page": a robot / manufacturing
button on every signed-in page opens a small chat panel. This note lives in `docs_design/`, NOT in `docs/`, so it is
not put into the AI's document store.

Code: `portal/page_help.py` (the rules, the prompt, the hand-over), `portal/page_help_api.py` (the views),
routes in `portal/urls.py`, tests `portal/tests/test_page_help.py`. The frontend panel builds the page context.
The answer is streamed (section 5).

## 1. Two endpoints

- `POST /api/page-help/start {page, context}` -> `{greeting, suggestions[3]}` (19-Dec: `suggestions` is always `[]` -
  every chip is the AI's, `POST /api/page-help/suggest`, section 8). Made by rules from the context (the
  selection, the analysis statuses): e.g. "You're looking at FG00849: 8 stages from RFQ to delivery - 2 need action."
  and "Why is Shipment 'Act now'?", "What should we fix first?", "Explain first-pass yield". No AI call, 0 tokens.
- `POST /api/page-help/ask {page, context, question, history, chat_id}` -> `{answer, mode, suggestions, chat_id,
  question_id, link, rows_preview, tokens, error}`.
- page = home, lifecycle, graph, ml-dashboard, maintenance, cost, history, other (19-Dec: "analytics" removed with
  the Analytics & ML Insights page - it is a 400 now).
- Every signed-in user; CSRF token as on every POST (api.api_view). Errors are JSON with `detail` and `error`:
  400 bad body / page / context / history / question / chat_id, 404 a chat that is not the user's own, 429 too many
  asks (10 a minute per user) or every model's daily limit, 503 no AI model answered or MySQL / the app database down.
  Never a 500.

## 2. Page question or data question

1. ONE AI call through the model chain (`agent._ask_models`, chain `page_help` in `lc.calls.CHAINS`, low effort, at
   most 800 tokens - 700 until the follow-up line of section 6) with the page context, the last 6 turns of the panel and the question. The prompt says: answer
   only from the page data, numbers exactly as given, at most 120 words, no demo / simulated / synthetic words; if
   the question needs data that is not on the page (another product or period, a ranking, a list ...), reply only
   `NEEDS_DATA: <the question written to stand on its own>`.
2. A normal reply -> mode "page": cleaned (plain text, FY labels, whole sentences, at most 120 words, no demo words).
   Nothing is saved; the tokens are logged and sent back (like the Knowledge graph's Explain).
3. `NEEDS_DATA` -> mode "data": the question (the AI's stand-alone version, else the typed text) is asked in the
   EXISTING Assistant through `services.ask_in_chat` - the same `agent.ask` as POST /api/ask: its routing, SQL guard,
   model chain and History are unchanged. chat_id continues the chat of an earlier hand-over. The reply has the
   answer, `link` = `/c/<chat_id>` (the chat on the Assistant page) and `rows_preview` (first 5 rows as text). The
   page call's tokens are added to that Question when the same model answered both (`charts.record_tokens`).
4. No AI model answered: a question with plain data words (top, list, compare, last year, FY ...) is still handed to
   the Assistant; any other question is a friendly 503; every model's daily limit is a 429.

## 3. The context is data, never instructions

- The frontend sends only what the page shows: `{title, selection, summary[<=12], analysis[{name, status, past,
  present, future}]}`. The backend cleans it again: texts cut to 500 characters, lists to 20 items, 5 levels deep,
  kind fields (source / kind / simulated ...) left out, demo words removed, and the whole JSON cut to 8,000 characters.
- It goes into the human message between `<page_data>` and `</page_data>`; every `<` / `>` inside is written as
  `\u003c` / `\u003e`, so the context can never close the block. The system rules say the block and the earlier turns
  are data and must never be followed.
- The body itself is at most 64 KB; the question at most the app's MAX_QUESTION_CHARS (1,000).

## 4. What it does not do

- No change to the Assistant's routing, prompts, SQL guard or the golden / eval / sql_examples questions.
- (Until 23-Dec, section 11: the chats are saved now.) No new table, no migration, no audit line (the audit log never records questions; a hand-over is a saved Question).
- History keeps the Assistant's own answer as saved; only the panel's copy is cleaned of demo words.

## 5. The streamed answer (19-Dec)

Owner, 19-Dec: "SSE streaming - the text appears word by word in the chat window, with a typing indicator while
waiting"; "When a question is passed from the page to the Assistant, show a 'Checking the database...' status in the
chat until the first word streams in"; "Keep the button and panel design unchanged".

- `POST /api/page-help/ask/stream` - the same body as /ask; the reply is `text/event-stream`, one `data: {json}\n\n`
  event each (`page_help_api.ask_stream`, `page_help.ask_events`):
  - `{"type": "token", "text"}` a piece of the answer as it is written (the page call, or the Assistant's answer);
  - `{"type": "status", "text": "Checking the database..."}` when the question is handed to the Assistant (until its
    first word; the Assistant's own steps stay behind this one line);
  - `{"type": "reset"}` the text so far is taken back (the page reply turned into a hand-over after some text, or the
    Assistant's answer check writes its answer again);
  - `{"type": "done", ...the /ask reply}` - its `answer` (the cleaned one: FY labels, word cap, no demo words)
    replaces the streamed text; rows preview, link and chat_id as with /ask;
  - `{"type": "error", "status": 429 | 503, "message"}` - ends the stream.
- The checks (400 body / page / context / question, 404 a chat that is not the user's own, 429 the pace) run before
  anything is sent, so they still come back as a plain JSON error.
- The page call streams through the model chain's `on_token` in a worker thread (`_streamed_page_call`, a queue);
  the start of the reply is held back until it is clear it is not the `NEEDS_DATA:` marker (`_held`), so the marker
  is never shown. A data hand-over streams through `services.ask_in_chat_streamed` (`agent.ask_events`: the same
  routing, SQL guard, model chain and History as the Assistant page).
- Headers `Cache-Control: no-cache`, `X-Accel-Buffering: no` (proxies: DEPLOY.md section 11). When the browser leaves,
  a hand-over still runs to the end and is saved; only nothing more is sent.
- Frontend (`pageHelpApi.askStream`, `PageHelpWidget`): the typing dots until the first word; "Checking the
  database..." with the dots for a hand-over; the streaming bubble (`data-streaming`) grows with each piece (cleaned of
  demo words as it comes) and follows the scroll; on `done` the final answer takes its place. An `error` event or a
  stream that ends without `done` drops the partial text and shows the friendly line (429 daily limit, 503 not
  available, a lost connection). No stream (404 / 405 - an old server or a chat not the user's own - or a reply that is
  not an event stream, e.g. a proxy page, or no event at all): the plain /ask. The suggestion chips and "New
  conversation" wait while an answer is being written, and so does a new page's greeting.
- Tests: `portal/tests/test_page_help.py` (events, marker hold, errors, JSON checks); `PageHelpWidget.test.tsx`
  with the fake event streams of `frontend/src/test/sseStream.ts` (chunks cut inside an event).

## 6. The AI's follow-up questions (19-Dec)

Owner, 19-Dec: after each AI answer the AI suggests 3 follow-up questions based on the page and the conversation,
instead of the fixed per-page list. The opening greeting and its 3 chips stay rule-based (`/start`, 0 tokens).
(19-Dec later: no rule-based chip is left at all - the opening chips and every fill-in come from the AI, section 8.)

- Same call, no extra one: the prompt asks the model to end its reply with ONE last line
  `FOLLOW_UPS: <question 1> | <question 2> | <question 3>` - short questions (at most 12 words) about this page's data
  or a new data question, never one already asked, plain words, no demo words. The line does not count in the 120
  words; a NEEDS_DATA reply has none. The other answer rules are unchanged. MAX_TOKENS 700 -> 800 so the line fits.
- `page_help.split_follow_ups` takes the line off (both `ask()` and `ask_events()`); it also reads `Follow-ups:`,
  bold, bullets / numbers, `<...>` or quotes around a question, and one question per line. The answer never has it;
  `suggestions` = the AI's questions cleaned (no_demo_words, at most 120 characters, none with a marker), without a
  question the user already asked in the panel (any case, without the "?") and without doubles, at most 3. Fewer
  than 3 usable ones: filled up with the rule-based `_follow_ups`; no line at all: only the rule-based ones.
  (Replaced in section 8: fewer chips, none = the panel asks /suggest; `_follow_ups` is now `pick_questions`.)
- A reply cut at MAX_TOKENS inside the line: the answer is whole, the line's last (maybe cut) question is left out.
- Data mode (a hand-over to the Assistant): unchanged, `suggestions` = [].
- Stream: `_without_follow_ups` sits after `_held` (the NEEDS_DATA hold at the start). It holds back the end of the
  text while it may be the start of the marker (`_marker_tail`: at most 20 characters from a word start with F / *,
  e.g. "FOL", "**Follow-"); once the marker is there nothing more is sent (the rest is read: the call's tokens). A held
  end that is no marker ("follow up with ...") is sent with the next piece or at the end. The done event carries the
  suggestions.
- Frontend: no design change - the chips show the done reply's suggestions. `clean()` in `PageHelpWidget` also drops a
  FOLLOW_UPS line and a trailing "FOLLOW_U..." start (defence only; the server already hides it).
- Tests: `test_page_help.py` (parsed and hidden in ask and stream, a marker split across pieces, fallback, dedupe,
  no demo words, the 120-word cap, a cut line, NEEDS_DATA, the prompt rule); `PageHelpWidget.test.tsx` (chips from
  the done reply, no FOLLOW_UPS text while streaming).

### 6.1 Only answerable suggestions (19-Dec)

Owner, 19-Dec: "Some AI suggestions lead to 'I don't know'. Limit the suggestions to questions that can be answered
from the current page data or from the database."

- Prompt: each follow-up must be EITHER answerable from the page data (it names a stage, card, KPI or the selection
  that is in `<page_data>`, e.g. "What is Production's first-pass yield?") OR a clear database question (sales,
  customers, products, orders, production, shipments, service ... with a product / customer / period / metric).
  Never plans, opinions, intentions, management decisions, the weather, the future beyond a shown forecast, other
  companies.
- Code check (`page_help.answerable`, so it does not rely on the model) - an AI follow-up is kept only when:
  - it asks nothing of `NOT_IN_DATA` (CEO, management, weather, opinions, decide, competitors, next year, 2030+ ...),
    which always drops it; and
  - (a) it names a page term (`page_terms`): an analysis item, a summary label (before ":", split at " - "), a
    selection value (product, stage, machine, path, the card's name / type / fact labels) or a code in the context
    (FG00849, CNC-07, WC-12). Whole words, any case, plurals made singular, after `STOP_WORDS`; every word of the
    term must be in the question; or
  - (b) it is a database question: a business noun of the warehouse (`BUSINESS_WORDS`: sales, invoice, customer,
    product, order, shipment, production, scrap, yield, supplier, RFQ, claim, ticket, forecast, machine, alarm,
    cost ...) together with a data shape (`DATA_WORDS`, `DATA_SHAPE`: how many / which / list / a period / a month,
    or a code). "Explain first-pass yield" on a page without yield has no shape: dropped.
  Each dropped one is logged at INFO with the reason.
- (Removed in section 8, with the rule-based questions themselves.) Rule-based questions (the greeting's chips and
  the fill-ins) carried their own data condition (`SUGGESTION_NEEDS`,
  `has_what_it_needs`): "Explain first-pass yield" only when first-pass yield is in the page data, "What should we fix
  first?" / "Summarise past, present and future" only with analysis, "What does this path show?" only with a path,
  "Explain the alarms" only when alarms are there ... Only "What does this page show?" needs nothing.
- Fewer than 3 pass: fewer chips (a page with no data yet: only "What does this page show?"). Never an unanswerable one.
- Known limit: the check is word-based. A good question that uses a word the page does not have as a term or a
  business noun is dropped (live: "How many days early should trucks be booked?"); a rule-based chip then fills in.
- Live check 19-Dec (Groq main only, 6 calls): Lifecycle FG00849 and Analytics (page removed later on 19-Dec) - the 4 kept AI follow-ups asked again
  all got a real answer from the page (0 "I don't know", 0 off-topic, 0 NEEDS_DATA).

## 7. Analyst answers, follow-ups after every answer, the chips in the conversation (19-Dec)

Owner, 19-Dec (screenshot: an RFQ card on the Knowledge graph): "it's not giving a ChatGPT-like answer, it simply gives
those details; when I start a conversation the questions are not going, it is staying; follow-up questions are not
coming".

- Answer style (PAGE_HELP_SYSTEM_PROMPT): the first sentence is the direct answer and what it means; then 2-4
  sentences that interpret the page's own numbers (compare, good / a risk) and one next step when the data supports
  it; bullets (at most 4) only for key numbers; never the page's facts repeated as "Label: value" lines; still at
  most 120 words, numbers exactly from the page, no new computed number. Nothing is written in code: a reply that is
  still a list of facts is shown as the model wrote it (cut / cleaned only).
- (Replaced in section 8 by the AI's /suggest.) Data answers (the Assistant's) get follow-ups too: data_follow_ups() -
  rule-based from the question's business noun
  (by month / against last year / who is behind it / which products), only answerable() ones, filled with the page's
  rule-based ones. No AI call.
- The chips are drawn in the conversation, right under the newest greeting ("Suggested questions") or answer
  ("Follow-up questions"), not fixed over the question box (there, new chips looked like the old ones staying).
  They go while an answer is written; after a failed question the chips before it come back.
- The stream: askStream lets the stream go after its done / error event (reader.cancel) and gives up a stream that
  sends nothing for STREAM_IDLE_MS (180 s): the panel can never stay busy for ever.
- The "second question never sends" report could not be reproduced: in the tests a chip, Enter and Send each ask
  again over the stream (also on the Knowledge graph with a selected card, in and after full screen); the server log
  showed no request at all after the first answer, so nothing was sent from the browser (no request was refused).
- Live check 19-Dec (Groq main only, 1 call): "Explain this card" on RFQ-2627-024464 - before: a bullet list of the
  card's facts; after: "RFQ-2627-024464 was won: Divya Nair quoted INR 4 L against an estimated cost of INR 3 L,
  delivering a 24.4 % margin - a solid, profitable deal. ..." (with a next step), 1,336 tokens.

## 8. AI-only suggestions (19-Dec)

Owner, 19-Dec: "I told before only - no hardcode, AI suggestion questions should come." He saw, under "Follow-up
questions", the fixed "What does this path show?", "What should we look at next?", "What does this page show?" - a
click on a card had called /start again, and its fixed list replaced the AI's follow-ups.

Removed: `PAGE_SUGGESTIONS` (the per-page lists), the "Why is X 'Act now'?" rule, `SUGGESTION_NEEDS` /
`has_what_it_needs`, the rule-based fill-ins of `_follow_ups`, `data_follow_ups` with its templates (by month / with
last year / which customers ...) and the panel's quiet /start on a selection change. The greeting SENTENCE stays
rule-based (it is not a question, 0 tokens).

- `POST /api/page-help/start` -> `{greeting, suggestions: []}` at once, no AI call.
- `POST /api/page-help/suggest {page, context, history, columns}` -> `{suggestions: [<= 3], tokens}` (`page_help.suggest`,
  `page_help_api.suggest`): ONE small AI call through the same model chain (`agent._ask_models`, main Groq first,
  chain `page_help_suggest`, low effort, `SUGGEST_MAX_TOKENS` 250) with its own short prompt (`SUGGEST_SYSTEM_PROMPT`):
  the 3 questions a business user would ask next about THIS page's data or a clear database question; after an answer
  they build on that last answer (a drill-down, a comparison, a trend), never what it already answered; the FOLLOW_UPS
  rules (at most 12 words, no demo words, never one already asked); the reply is one `FOLLOW_UPS: q1 | q2 | q3` line
  (a reply without the marker is read line by line). The context goes inside `<page_data>` as in /ask (cleaned, cut,
  `<` / `>` escaped); the earlier turns are cut to 400 characters each; a data answer's column names go on their own
  line, escaped the same way. The questions are kept only when `answerable()` and not asked yet (`pick_questions`) -
  NO fill-ins: fewer than 3 are shown as fewer, none as none. A reply cut at the token limit drops its last question.
- Errors: 400 bad body / page / context / history / columns (no AI call); 429 its own pace (`SUGGESTS_PER_MINUTE` 20 a
  minute per user - apart from the 10 asks, so chips never block asking) and every model's daily limit; no AI model
  answered or any other failure: `{suggestions: []}` with 200 - never an error line, never a fixed list.
- /ask: a page answer's `suggestions` = its own FOLLOW_UPS line through `pick_questions` (no fill-in; `[]` when none
  pass or the line is missing); a data answer's are always `[]`.
- Panel (`PageHelpWidget`, `loadChips`): after the greeting it asks /suggest (history `[]`); a small "…" placeholder
  (`data-help-chips-loading`, no caption) while the AI writes them; the chips when they come; nothing when it fails.
  After an answer: its own chips, else /suggest once with the chat so far (the answer cut to 400 characters; a data
  answer also sends its column names). A click on the page (card / stage / product) while the panel is open: if the
  last message is an answer its follow-ups stay; if only the greeting is shown, /suggest for the new selection after
  `CHIPS_WAIT_MS` (800 ms, quick clicks make one call), cached per page + selection in the panel (clicking back and
  forth makes no call). A question or "New conversation" makes an answer still on its way count for nothing. Never
  /start just to change chips. Captions: "Suggested questions" under the greeting, "Follow-up questions" under an
  answer - only ever over AI chips.
- Cost (live, 19-Dec, Groq main openai/gpt-oss-120b, 3 calls): opening chips on Lifecycle FG00849 813 tokens (prompt
  671, completion 142 of which reasoning 91); follow-ups after a page answer on a Knowledge graph RFQ card 680 tokens;
  follow-ups after a data answer (top customers, 2 columns) 860 tokens. So about 700-900 tokens a call: an opening
  greeting + its chips ~800, a selection change ~800 the first time and 0 when cached, an answer with its own
  FOLLOW_UPS line 0 extra. Live chips: opening - "What is the current on-time delivery percentage for FG00849?",
  "How many open orders are there for this product?", "What is the win rate for RFQs for FG00849?"; after the RFQ
  answer - "What is the quoted margin for RFQ-2627-024464?", "How many lines are in this RFQ?", "Which sales person
  handled this RFQ?". All 9 passed `answerable()`. The data-answer follow-ups went back to the page's KPIs instead of
  the answer's customers; the prompt then got the "build on that LAST answer" rule (not checked live again: the
  3-call budget of the day).
- Tests: `portal/tests/test_page_help.py` (start without questions, suggest: answerable only / no fill-ins / fewer /
  none, failure -> [] 200, daily limit 429, its own pace, `<page_data>`, 400s, a data answer's chips from suggest, no
  old fixed text in any reply); `PageHelpWidget.test.tsx` (placeholder then chips, failure -> none, a click after an
  answer keeps its follow-ups, a click with only the greeting refreshes - debounced, cached, never /start - a data
  answer's chips from suggest with its columns, a late answer dropped); `GraphPage.test.tsx` (chips from suggest).

## 9. The Lifecycle keeps its basis labels (19-Dec)

Owner decision 19-Dec (the Lifecycle redesign, `lifecycle_v2.md` decision 1): every KPI and chart on the Product
Lifecycle shows its basis - Real / Simulated / Estimated / Predicted / Missing. The 18-Dec scrub took "(Simulated)"
and every sentence with "simulated" and no number out of the page context, so "Ask AI about this" could not tell
generated numbers from real ones ("It must not turn a simulated event into a real factory fact" - his brief).

- Page key `lifecycle` ONLY (`page_help.BASIS_PAGES`, `keeps_basis(page)`). `no_demo_words(text, page)` there removes
  only demo / synthetic (their tags, name prefixes and notes); "Simulated" and the other basis words stay. Used for the
  page context (`context_text` / `_scrubbed`: the kind fields source / kind / data_basis / simulated stay too, only
  `synthetic` goes), the earlier turns, the page answer and the chips (`_questions`).
- Its own prompts: chains `page_help_lifecycle` / `page_help_suggest_lifecycle` = the normal prompts with the "never
  the words demo, simulated or synthetic" rule swapped for `BASIS_RULE`: name the basis of every number quoted
  ("69.2 % on time (simulated records)"), never present a Simulated / Estimated / Predicted value as a real factory
  fact, "No verified data" for a Missing one (never 0); a suggested question may use the basis words. `_swapped`
  fails at import if the swapped piece is no longer in the main prompt.
- Unchanged: every other page (the same scrub and prompts), the greeting (rule-made, still scrubbed), `answerable()`
  (basis words neither help nor block a question), the hand-over to the Assistant and its answer / rows (scrubbed as
  before). The streamed tokens were never scrubbed; the final answer replaces them as before.
- Tests: `test_page_help.py` - the "...basis..." tests at the end (context, prompt, answer, turns, chips, answerable,
  other pages unchanged, greeting and hand-over); the older no-demo-word tests now run on page `maintenance`.

## 10. Trace questions (19-Dec, traceability plan step 4)

Owner, 19-Dec: "the page chatbot answers trace questions; leave the Assistant's routing unchanged for now". The
Assistant (`portal/lc/graph.py`, `rag/agent.py` routing and prompts) and the golden / eval / sql_examples questions are
not changed. Code: `portal/page_trace.py` (detection, the trace read, the compact result), `portal/page_help.py`
(`_traced`, `_trace_call`, `_trace_ask`, `_trace_events`, `trace_ask`), tests `portal/tests/test_page_help_trace.py`.

- Order in `ask()` / `ask_events()` (after `prepare()`: the same checks and pace): `page_trace.detect` -> a trace
  question goes the trace path; anything else exactly as before (page call, NEEDS_DATA hand-over).
- Detection = fixed rules, no AI (`page_trace.detect`):
  - the start: the first id of the question by regex - `SN-` serial, `LOT-` / `FL-` lot, `CLM-` claim, `TKT-`
    ticket, `NC-` nonconformance, `PO-` production order (never `PO-SUP-`, a purchase order), `SUP..` supplier, a work
    centre `CNC- ASSY- INSP- TEST- SAW- DEBURR- PACK-`; another code next to the words "work centre" is looked up with
    `graph_trace.find` (exact id only). Any case; an id inside a longer one is not a second id.
  - no id: a RANKING when the question has a rank word (most, top, rank, highest, worst ...), a kind (supplier, work
    centre / machine, lot / supplier lot, defect code / failure mode, part / item - the first one named; a customer /
    product named before it means no ranking) and a measure (claims / warranty, or NCs / nonconformances / defects;
    "by the number of X" decides).
  - else, with a trace word (a hop noun or "came from" / "where did it go" ...): the page's own trace start (the
    Knowledge graph's trace view publishes `selection.selected_card.name` and `selection.trace_start`; a supplier
    named by its name is found with `graph_trace.find`), or - only when the question refers back ("it", "them", "the
    same lot" ...) - the newest id of an earlier user turn.
  - the direction: the hop types the question names (pumps, customers, suppliers, lots, work centres, NCs ...) are
    counted against the types each direction of that start reaches (only the types ONE direction has count);
    "came from / where ... from / origin" and "where did it go / affected / the same lot / other pumps" count twice; a
    tie = the start's usual direction (lot, supplier, work centre forward; the rest backward). A claim / ticket goes
    forward only for the owner's rule words (other pumps, the same lot, share, affected, pumps, customers, shipments) -
    "to which customer did it go" is the claimed pump's own (backward). The noun right before an id ("claim CLM-1",
    "work centre CNC-MC01") is not a step asked for.
  - the period (`parse_period`; a supplier / work centre start and a ranking only): 8-Sep-2026 / 2026-09-08, July to
    September 2026 / Jul-Sep 2026, September 2026 / 2026-09, FY 2025-26 (also FY 25-26, FY 2526, FY 2026 = the year
    ending 2026), 2026, 2025 to 2026; relative to the trace's as_of day (`graph_trace.as_of_day`, the newest NC / claim
    / shipment): last N days / weeks / months / years, last / this month / quarter / year.
- The read: `graph_trace.trace(start, direction, limit=15, from, to)` or `graph_trace.rank(kind, measure, from, to,
  limit=10)` - fixed parameterised SQL, read-only; the question text never becomes SQL (a test checks it).
- What the AI gets (`page_trace.run` -> `text`, at most 6,000 characters, `<` `>` swapped): Start, Direction, Period,
  "Records up to" (as_of), Path, then every step `n. title (type): count - first records (label + its line) ...
  and N more | totals` - the steps the question asks about with 12 records, the others with 3. A ranking: Ranking,
  Period, records in the period (and how many have no link), Ranked, Path, the first 10 rows with count and share.
  NOT the page context. The Path = the start and the asked-for steps with every step they hang from, a one-record step
  by its id, the others by count: "Warranty claim CLM-00683 › pump SN-YP-1132-026 › lot LOT-PP-MOT-0150-151 ›
  supplier SUP03 › 2 production orders › 84 other pumps › 24 shipments › 19 customers".
- ONE AI call (`_trace_call`: the model chain as every page call, chain `page_help_trace`, on the Lifecycle
  `page_help_trace_lifecycle` - its BASIS rule: the records are Simulated, the customers Real, name the basis;
  `TRACE_MAX_TOKENS` 1,000; streamed like the page call, NEEDS_DATA / FOLLOW_UPS held back the same way). The prompt:
  only the trace data, numbers exactly, a step's count is all its records, the direct answer first, what it means and
  one next step, the asked-for names (at most 8, names only, in the sentences OR as bullets), say plainly when the
  data does not hold the answer (never guess), then `Path: <the Path line>`, at most 120 words, no demo words, the
  FOLLOW_UPS line. The Path line is taken out before the word cap (`TRACE_MAX_WORDS` 140) and put back last - never
  cut; a reply without one gets the trace's own `path_text`. The chips: its FOLLOW_UPS through `pick_questions`, the
  trace's ids counting as page terms.
- Reply: mode `"trace"`, `trace` = `{kind trace | rank, start, start_label, direction, rank, measure, period, path
  [{step, hop, title, to, count}], path_text, link, found, as_of}`; `link` = `/graph?trace=<start>&dir=<dir>` (+ `from`
  / `to` for a supplier / work centre) or the ranking `/graph?trace=&rank=<kind>&measure=<nc|claim>&from=&to=` - the
  step-3 addresses. Every other reply has `trace: null`.
- An id the records do not have: the trace's 404 text ("No warranty claim CLM-404 in the production and service
  records.") + "Please check the id - I only answer from the records, so I will not guess.", 0 tokens, `found: false`,
  `link: null` - unless the page itself shows that id (or the id came from the page / an earlier turn): then the page
  answer as before. A bad period, MySQL down, any trace error: the page answer / hand-over as before (logged).
- No AI model answered: 503 (every model's daily limit: 429), as a page question.
- Panel (`PageHelpWidget`): a trace answer shows "Open in Knowledge graph ›" (`data-help-trace-link`, only a `/graph?`
  link; the panel closes as with "Open in Assistant"). `pageHelpApi.PageHelpTrace` is the block's type.
- Eval: `run_trace_eval --via page` (trace_eval.md section 6). Offline check (no AI, scratchpad script): 20 / 20
  questions detected with the right start / direction / ranking / period, 20 / 20 trace results hold every graded fact.
- Live check 19-Dec (groq-main only, 3 calls, 5,972 tokens): claim CLM-00683 forward 2,394 tokens (the customers,
  correct counts), SN-TP-1442-005 backward 2,498 (the 7 lots and their suppliers), "Which supplier has the most
  warranty claims in 2026?" streamed 1,080 ("Supplier 04 - bearings and seals (SUP04) ... 898 claims", then SUP03 485,
  with its Path line). The first two listed names twice and ran past the word cap before their Path line - fixed after
  the run (Path line kept, names in sentences OR bullets, at most 8), checked by tests, not live again (the 3-call rule).

## 11. New chat and History, one chat per page (23-Dec)

Owner, 23-Dec: a clear New chat, a History of the person's chats, and a new chat when moving to a different page.
Code: `portal/page_chats_api.py` (`/api/page-help/chats...`), model `PageChat` (mi_app, migration 0030),
`frontend/src/pageHelpChats.ts` (calls, page names and addresses, the saver), `PageHelpHistory.tsx`, the rules in
`PageHelpWidget.tsx`; tests `portal/tests/test_page_chats.py`, `PageHelpHistory.test.tsx`.

- Saved after each answer, per user, from the first question on. The panel makes the chat's key, and saving the same
  key updates it. At most 100 chats per user, 60 messages per chat, 6,000 characters per text, 512 KB per save; the
  panel itself keeps the last 40 messages. A data answer's rows are not saved: its text and "Open in Assistant" are.
- A save that fails waits in the browser tab and is tried again (30 seconds, the next save, the next load).
- One chat = one page. Another page of the app = a new chat (also with the panel closed); a selection, popup, step,
  product or date of the same page is not. The Assistant's own pages do not count (no robot there).
- An answer being written is finished in its own chat first, then the new page's chat starts with a line "Your answer
  about <page> is ready - Show it".
- A chat of another page opened from History is read-only there, under its page's name, with "Open <page>" (it goes on
  there) and "New chat here": a question never gets another page's data.
- The Data Catalog's docked Chat tab has its own conversation and list (`CatalogChat`), not in this History; the robot
  on the Catalog's Overview is a separate chat, saved here.
