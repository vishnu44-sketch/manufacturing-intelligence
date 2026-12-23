# Product Lifecycle page v2 - KPI map, API and rules

19-Dec-2026. Design note for the redesigned Product Lifecycle page (/lifecycle) from the owner's brief of 19-Dec. It
lives in `docs_design/`, NOT in `docs/`, so it is not put into the AI's document store.

Code: `portal/lifecycle_v2.py` (stage builders, decision summary, popup, AI context), `portal/lifecycle_v2_sql.py`
(every fixed SQL), `portal/lifecycle_v2_ml.py` (the ML blocks), `portal/lifecycle_v2_drill.py` (drill up / down /
across / through), views in `portal/lifecycle_api.py` (`v2_overview`, `v2_stage`, `v2_drill`), routes in
`portal/urls.py` (`api_lifecycle_v2_*`). Tests: `portal/tests/test_lifecycle_v2.py`. The old `/api/lifecycle` and
`/api/lifecycle/search` stay unchanged (search is reused for the pickers) until the frontend has switched.

## Owner's decisions (19-Dec) - they override the brief where the two disagree

1. **Data labels: the brief wins on this page only.** Every KPI, visual, chart, chart series, statement, evidence item
   and ML block carries `basis` = real | simulated | estimated | predicted | missing, and the page shows the badge
   (Real / Simulated / Estimated / Predicted / Missing). The other pages keep the 18-Dec rule (no demo / simulated
   words). `stage_analysis.clean` is therefore NOT applied to v2 replies; only the generator tags in record names
   ("(synthetic item)", "Synthetic ...") are removed (`stage_analysis.plain`).
2. **Drill through only to pages that exist:** Knowledge graph (`/graph?step=kind:id`), Cost Estimator (`/cost`),
   Machine Health (`/maintenance?product=..`), ML Dashboard (`/ml-dashboard`) and the Assistant (`/new?q=..`, box
   filled, not asked). The removed Production, BOM, Supply, Order to sale, Insights, Document registry and Materials
   pages never come back (`REMOVED_PATHS`; a test walks every href of every popup). 19-Dec (later): the Analytics &
   ML Insights page is removed too (`/analytics` in `REMOVED_PATHS`; an old address opens `/lifecycle`); its numbers
   moved into these popups (section 3).
3. **Generated records are shown, labelled Simulated:** RFQs, procurement, production, serials, shipments, deliveries,
   tickets, visits and claims (`sim_*`). What no record holds (real proof of delivery, real accepted quotations, a
   real support case register) is `missing` with the specific fields - never 0.

## Trust rules of the brief (each has a test)

- RFQs are never made from sales orders: no sim_rfqs rows -> the RFQ KPI is missing even when orders exist.
- An assumed cost ("Assumed margin by category") is an estimate, never an actual supplier quotation.
- Simulated operation minutes are not factory cycle times; the word "cycle time" is not used.
- Simulated on-time delivery is labelled "(simulated)"; the only real delivery-side number is "invoiced by the
  promised date" (first real invoice vs promised date - an invoice timing, not a delivery); verified delivery is
  missing (real dispatch date, carrier, delivery date, proof of delivery).
- Machine-maintenance work orders are not support cases (machine health is not read for Support).
- Real credit notes linked to serials (sim_returns_warranty) are a separate real count, never warranty failures.
- No supplier-delay, production-delay, lead-time or warranty-risk prediction anywhere (`ML_AT`).
- Sales = SUM(net_taxable_value) incl. credit notes, never a line after today; the data end (`as_of`) = the newest
  real invoice date <= today.
- An alert only fires on at least 3 records (`MIN_BASE`); no rule firing = no alert.

## Decision summary ranking (`lifecycle_v2.rank`)

Candidates are the signals of every stage rule that fires. Order: severity (act before watch), then impact in INR
(bigger first), then a valued signal before one without a value, then stage order. The first is `happening`; the
first three become `next` (ACTION with a drill TARGET to the stage). Impacts:
- shortage (procurement, predicted): value of the overdue orders of the plant-wide material plan (only the orders
  whose order-by date passed, `materials.overview` items[].orders[].value_inr);
- bottleneck (planning, simulated): hours over capacity in the newest month x the work centre's hourly rate;
- quality (production, simulated): scrap material cost; delivery / order (real): value of open order lines past
  their promised date; commercial (rfq, simulated): value of open RFQ lines; service (warranty): accepted claim cost.

## 0. Common vocabulary

- `basis`: `"real"` | `"simulated"` | `"estimated"` | `"predicted"` | `"missing"`. Every KPI, visual, chart, chart
  series, statement, evidence item and ML block has one. Badge text the frontend shows (Lifecycle page only, owner
  decision 1): Real / Simulated / Estimated / Predicted / Missing. `BASIS_LABELS` is also sent in every reply.
- A value that is not available is `value: null` with `basis: "missing"` and `missing: {"reason", "fields": [str]}`.
  Never 0. (`fields` = the specific missing records / columns, e.g. ["real dispatch date", "carrier",
  "delivery date", "proof of delivery"].)
- `status` of a stage: `"ok"` | `"watch"` | `"act"` | `"no_data"`. `availability`: `"real"` | `"simulated"` |
  `"mixed"` | `"missing"` (what the stage's records are).
- Stage keys (fixed order): main line `rfq, costing, order, procurement, planning, production, shipment, delivery`;
  post-sale loop `invoice, support, warranty`. `group`: `"main"` | `"post_sale"`.
- Units: `"count" | "qty" | "inr" | "pct" | "days" | "hours" | "months"`.
- Dates ISO `YYYY-MM-DD`; months `YYYY-MM`.

KPI = {"key": str, "label": str, "value": number|null, "unit": UNIT, "basis": BASIS, "text": str (value as
       shown, e.g. "64.2 %", "INR 3.4 Cr", "No verified data"), "sub": str|null (one short line),
       "target": number|null, "missing": MISSING|null}
MISSING = {"reason": str, "fields": [str]}
VISUAL (the tiny visual of a stage node) =
       {"kind": "trend", "basis", "unit", "points": [{"period": "YYYY-MM", "value": number|null}]}   (<= 12 points)
     | {"kind": "progress", "basis", "unit", "done": number, "total": number, "label": str}
     | {"kind": "variance", "basis", "unit", "actual": number, "plan": number, "label": str}
     | null (no data: the node shows its missing text)
ALERT = {"level": "watch"|"act", "text": str, "rule": str (the rule in words, e.g. "scrap > 2 % target"),
         "basis": BASIS,
         "value": number|null, "unit": UNIT|null, "short": str|null} | null - only when the rule fires on at least 3
         records. 22-Dec (additive, the Simple view's stage card): value / unit = the number that sets the status (the
         reason: e.g. 12 open lines past their date, 5 components short - not the head KPI), short = its words in at
         most 6 words ("Open lines past promised date"). The order-line lateness alert (lifecycle_fallback) sends the
         days past the promised date (unit "days").
SCOPE (request parameters, all optional; the frontend keeps them in the URL):
  product=FG00849                       one finished product
  line=<sales_order_line_id> | so=<n>[&fy=2425]   one customer order line (sets the product)
  from=YYYY-MM-DD & to=YYYY-MM-DD       date range (event dates of each table: enquiry, order, invoice, production
                                        order, PO, shipment invoice date, ticket opened, claim date); default = all
                                        records up to the data end (as_of)
  order_no=<production order>  serial=<serial no>  lot=<lot no>   drill levels below the customer order
                                        (drill endpoint only; overview / stage use the nearest of all/product/order)
SCOPE (reply) = {"level": "all"|"product"|"order"|"production_order"|"serial"|"lot", "title": str,
  "product": {"code", "description", "category"}|null, "order": LINE|null, "order_no": str|null,
  "serial": str|null, "lot": str|null, "from": date|null, "to": date|null, "params": {query params to rebuild it}}
LINE = the old lifecycle LINE {"line_id", "so_number", "fy", "order_date", "promised_date", "qty", "status",
  "customer_code", "customer_name", "product_code"}
SOURCE = {"tables": [str], "as_of": date (newest real invoice date, <= today, like graph_guided._as_of),
          "refreshed": {"sales": date, "plant_records": date|null, "ml": datetime|null}}

## 1. Endpoints

### GET /api/lifecycle/v2/overview?{SCOPE}
{"ready": bool, "error": str|null, "scope": SCOPE, "as_of": date, "basis_labels": {basis: label},
 "stages": [NODE x 11 in order],
 "summary": {
   "have": [EVIDENCE] (3-6 items: verified orders, invoices, materials, production, fulfilment),
   "happening": SIGNAL|null (the single most important shortage / bottleneck / quality / delivery signal),
   "next": [ACTION] (1-3, ranked by impact)},
 "source": SOURCE, "timing_ms": int}
NODE = {"key", "title", "group": "main"|"post_sale", "status", "availability", "status_text": str (<= 40 chars),
        "kpi": KPI (the ONE decisive KPI), "visual": VISUAL|null, "alert": ALERT|null,
        "bases": [BASIS] (all bases used in its popup)}
EVIDENCE = {"key", "label", "value": number|null, "unit", "text", "basis", "stage": key}
SIGNAL = {"kind": "shortage"|"bottleneck"|"quality"|"delivery"|"commercial"|"service", "stage": key,
          "headline": str (<= 90 chars), "text": str (one sentence with numbers), "basis", "severity": "act"|"watch",
          "impact": {"value": number|null, "unit", "text"}, "evidence": [EVIDENCE], "record_ids": [str]}
ACTION = {"rank": 1..3, "stage": key, "text": str (imperative, one line), "why": str, "basis",
          "impact": {"value": number|null, "unit", "text"}, "evidence": [EVIDENCE], "record_ids": [str],
          "drill": TARGET|null (where to look)}
Ranking (see the section above): candidates from every stage rule that fires; order by
severity (act before watch), then impact in INR (shortage = value of overdue plan orders; quality = scrap material
cost; delivery = value of open real order lines past their promised date; bottleneck = hours over capacity x the
work-centre rate; service = cost of accepted claims), then stage order. The top one is `happening`; the top 3 = `next`.

### GET /api/lifecycle/v2/stage?stage=<key>&{SCOPE}
{"ready", "error", "scope": SCOPE, "as_of",
 "stage": {"key", "title", "group", "status", "availability", "status_text", "bases": [BASIS],
           "badge": BASIS (the main basis of the stage: the decisive KPI's)},
 "kpis": [KPI] (<= 3; the first is the node's decisive KPI),
 "chart": CHART (exactly one; a no-data chart is {"type": "missing", "basis": "missing", "missing": MISSING}),
 "statements": {"have": STATEMENT, "see": STATEMENT, "next": STATEMENT},
 "ml": [ML] (0-2, only the models placed at this stage),
 "drill": DRILL,
 "source": SOURCE,
 "ai_context": AI_CONTEXT,
 "notes": [str] (<= 3 rule notes, e.g. "Simulated operation minutes are not factory cycle times.")}
STATEMENT = {"text": str (one or two short sentences), "basis": BASIS, "record_ids": [str] (<= 10, e.g.
             "rfq:RFQ-2526-000123", "so_line:382", "order:PO-...", "serial:...", "lot:...", "shipment:SH-...",
             "ticket:TKT-00001", "claim:CLM-00001", "item:PP-MOT-0075", "invoice:INV..")}
CHART =
   {"type": "bars", "title", "unit", "basis", "categories": [str], "series": [{"name", "basis", "values": [num|null]}],
    "horizontal": bool, "stacked": bool}
 | {"type": "trend", "title", "unit", "basis", "categories": [YYYY-MM], "series": [{"name", "basis",
    "values": [num|null], "dashed": bool}], "band": {"name", "low": [..], "high": [..]}|null}
    (used for history real + forecast predicted: the forecast series has basis "predicted", dashed true)
 | {"type": "funnel", "title", "unit", "basis", "steps": [{"key", "label", "value": num|null, "basis"}],
    "losses": [{"after": step key, "label", "value", "basis"}]}          (procurement, shipment)
 | {"type": "flow", "title", "unit", "basis", "nodes": [{"key", "label", "value": num|null, "basis"}],
    "links": [{"from", "to", "value", "kind": "good"|"scrap"|"rework"}]} (production: lot -> issue -> operation ->
    assembly -> test -> serial, scrap / rework branch away; sankey-ready)
 | {"type": "composition", "title", "unit", "basis", "parts": [{"label", "value", "basis"}], "total": num|null,
    "price": num|null, "margin_pct": num|null}                           (costing)
 | {"type": "missing", "title", "basis": "missing", "missing": MISSING}
ML = {"key": "demand_forecast"|"material_reorder"|"segments"|"cross_sell"|"cost_model"|"machine_health"|
             "machine_anomaly",
      "title", "kind": "forecast"|"classification"|"estimate"|"pattern"|"anomaly",
      "supervised": bool (forecast / classification / estimate = true; pattern / anomaly = false),
      "basis": "predicted" (cost model: "estimated"), "input_basis": "real"|"simulated"|"mixed",
      "run_at": datetime|null, "data_to": date|null, "horizon": str|null (e.g. "6 calendar months"),
      "trained_on": str|null, "validation": {"label", "value": num|null, "unit", "text"}|null,
      "headline": str, "values": [KPI] (<= 3), "caution": str (e.g. "An anomaly is a reason to inspect, not a
      confirmed failure."), "missing": MISSING|null}
DRILL = {"up": TARGET|null, "down": {"level", "title", "items": [TARGET] (<= 8), "total": int, "missing": str|null},
         "across": [ACROSS] (the other stages with the same scope, in the brief's chain order for this stage),
         "through": [LINK]}
TARGET = {"label", "sub": str|null, "level", "params": {URL params: product / line / so / fy / order_no / serial /
          lot / stage / from / to}, "kpi": KPI|null, "record_id": str|null}
ACROSS = {"stage": key, "title", "text": str (the impact line: e.g. "3 of 12 production orders wait for PP-MOT-0075"),
          "basis", "params": {...}}
LINK = {"label", "href", "page": "graph"|"cost"|"maintenance"|"ml_dashboard"|"assistant", "record_id"}
   Only these pages. Never /production, /bom, /supply, /order-to-sale, /insights, /documents, /materials, /analytics.
   graph: /graph?step=<kind>:<id> (kinds: customer, rfq, product, item, supplier, plan (production order), shipment,
   ticket, claim, visit); assistant: /new?q=<question> (box filled, not asked);
   maintenance: /maintenance?product=.. | ?machine=..; cost: /cost; ml_dashboard: /ml-dashboard.
AI_CONTEXT (publish as the page context of the page chat, <= 8000 chars):
 {"page": "lifecycle", "title": str, "selection": {"stage", "product", "line", "so", "fy", "order_no", "serial",
  "lot", "from", "to"}, "kpis": [{"label", "text", "basis"}], "chart": {"title", "basis", "points": [{"label",
  "value"}] (<= 20)}, "statements": {"have", "see", "next"}, "bases": [BASIS], "record_ids": [str] (<= 20),
  "sources": [table], "as_of": date, "rules": [str] (the trust rules that apply: "simulated records are not factory
  facts" ...), "actions": ["Explain this KPI", "Why did this value change?", "What is causing this bottleneck?",
  "Which material lots went into this finished serial?" (serial scope only), "What should we check next?"]}

### GET /api/lifecycle/v2/drill?stage=<key>&dir=down|up|across|through&{SCOPE}[&limit=25]
{"ready", "error", "scope": SCOPE, "stage": key, "dir", "drill": DRILL (only the asked direction filled; down with
 up to `limit` items, max 50)}
Levels: all -> product -> order (customer order line) -> production_order -> serial / lot. Up = the reverse
(lot -> production order that used it). Joins: product -> its sales order lines (real); order line -> the production
orders that built the serials allocated to its real invoice lines (sim_serial_allocations by so_number + so_date +
product -> sim_serials.order_no); production order -> its serials (sim_serials) and the lots issued to its order tree
(sim_material_issues); serial -> its as-built lots (sim_as_built_lines). Where a join is not supported, `down.missing`
says why (e.g. units sold from stock made before the production records have no serial).

Errors: 400 a value that cannot be one (bad stage / dir / dates / codes; from > to), 404 unknown product / line / order
/ serial / lot, 503 MySQL down (friendly text in "error") - never a 500. GET only, every signed-in user.

## 2. Stage map (decisive KPI / visual / alert / popup KPIs / chart / statements / ML / drill)

RFQ (sim_rfqs, basis simulated - owner decision 3; RFQs are never made from sales orders by this page)
- Node KPI: win rate % = Won / decided (decided = status <> 'Open'), target 40 % (stage_analysis TARGETS); visual trend
  of win rate per month (<= 12); alert act when < 40 % on >= 3 decided lines.
- Popup KPIs: win rate %; enquiries (RFQ lines) with quoted value INR = SUM(qty x quoted_unit_price_inr) of quoted
  lines; open RFQ lines with average age days (as_of - enquiry_date).
- Chart: bars by month, stacked Won / Lost / Open / No quote.
- Have: enquiry count + value. See: top lost reason and its share. Next: follow up the oldest open RFQs (record ids).
- ML: segments (pattern) + cross-sell (pattern; product scope: top suggestions with lift / confidence, ml_cross_sell;
  run log cross_sell Hit Rate@5). Missing: "real RFQ / accepted quotation records" listed in notes.
- Drill down: products by RFQ lines; product -> its order lines (Won RFQ line = real SO line); through: graph rfq /
  customer / product, assistant.

TO BE COSTING (sim_rfqs estimated cost + sim_order_margins / sim_cost_calibration + Cost Estimator model)
- Node KPI: average quoted margin % of quoted lines (estimated); visual trend per month; alert watch when < 10 % on
  >= 3 quotes (rule stated).
- Popup KPIs: quoted margin %; estimated unit cost (average, estimated); share of quotes whose cost basis is
  'Assumed margin by category' (estimated) - an assumed cost, never an actual supplier quotation.
- Chart: composition of the average production-order cost per finished unit from sim_production_orders (material,
  operations, scrap material) with the average quoted price and margin; basis simulated (cost) / real (price of Won).
  Elements not recorded (machining vs labour split, outside processing, quality, freight) listed in missing.fields.
- ML: cost_model (kind estimate, basis estimated, input_basis simulated: trained on simulated job records; validation =
  held-out MAE % from CostModelRun; caution: rule-based / simulated labels).
- Drill through: /cost, graph product, assistant.

ORDER (fact_sales_order_lines + fact_invoice_lines, REAL)
- Node KPI: invoiced share % = invoiced qty / ordered qty of non-canceled lines (real); visual progress (done =
  invoiced, total = ordered); alert watch when open lines past their promised date >= 3.
- Popup KPIs: ordered qty (value INR before GST); invoiced qty; remaining qty (ordered - invoiced, never < 0) with
  open lines past promised date.
- Chart: trend: ordered units per month (real) + ml_demand_forecast units for the next months (predicted, dashed,
  80 % band) - product scope; all products = sum of all products' forecast.
- ML: demand_forecast (forecast, supervised, input real invoiced units; validation WAPE from ml_demand_models chosen /
  ml_run_log demand_forecast; horizon 6 calendar months); segments (pattern) at order scope: the customer's segment.
- Drill down: all -> products by ordered value; product -> order lines; order line -> production orders.

PROCUREMENT (sim_purchase_order_lines, sim_goods_receipts, sim_incoming_inspections, sim_order_requirements - simulated;
material plan / ml_reorder_plan - predicted)
- Node KPI: accepted share % = accepted qty value / received value (simulated); visual funnel-progress; alert act
  when the material plan has items with an overdue order-by date (predicted) or rejection > 2 %.
- Popup KPIs: received on time % (first GRN <= due date, simulated); rejected value INR (simulated); items short in
  the plan (materials.overview shortages, predicted, plant-wide).
- Chart: funnel in INR: Required (frozen order requirements x standard cost) -> Ordered (PO value) -> Received
  (delivered qty x PO price) -> Accepted; loss = Rejected.
- ML: material_reorder (forecast: ml_material_forecast + ml_reorder_plan, input real stock ledger use; validation
  ml_material_models chosen WAPE; horizon 3 months).
- Across: shortage item -> planning (orders needing it) -> production -> delivery exposure.
- No supplier-delay prediction (rule).

PLANNING (sim_production_orders plan dates, sim_capacity_plan - simulated; ml_demand_forecast, materials plan -
predicted)
- Node KPI: production orders finished by the planned date % (simulated); visual trend; alert act when the newest
  month has over-capacity work-centre months (sim_capacity_plan.over_capacity = 'Y').
- Popup KPIs: on plan %; work-centre months over capacity (latest 3 months, simulated); material readiness % = plan
  components without shortage (predicted).
- Chart: bars per work centre, latest month: available hours vs planned load hours (simulated); the forecast demand
  next month (predicted) in the sub text.
- ML: demand_forecast + material_reorder. "Constraint first" = the one with the bigger rule gap (stated).

PRODUCTION (sim_production_orders, sim_operation_logs, sim_material_issues, sim_serials, sim_nonconformances -
simulated; ml_maintenance_* - predicted on simulated machine data)
- Node KPI: first-pass yield % = (good - rework) / started (simulated), target 97 %; visual trend; alert act when
  scrap > 2 % or yield < 97 % on >= 3 orders.
- Popup KPIs: first-pass yield %; scrap % (units); limiting operation = the work centre with the highest scrap +
  rework share (simulated; operation minutes are recorded simulated minutes, never "actual cycle time").
- Chart: flow: raw-material lots issued -> material issues -> operations -> assembly (finished-product orders) ->
  test (serials tested) -> released serials; scrap and rework branch off.
- ML: machine_health (classification, supervised, input simulated machine readings; validation fault recall %),
  machine_anomaly (anomaly, unsupervised; open alarms to review). Both labelled simulated inputs.
- Drill down to production orders / serials / lots; through: graph plan:<order>, /maintenance.

SHIPMENT (sim_serials, sim_serial_allocations, sim_shipments - simulated; invoices real)
- Node KPI: dispatched units / released units % (simulated); visual progress; alert act when shipments are dated
  before their real invoice (date conflict).
- Popup KPIs: released units; allocated units (with a serial / from older stock); dispatched units.
- Chart: funnel released -> allocated -> packed -> dispatched (units).

DELIVERY (sim_shipments simulated; real invoice timing; real delivery evidence missing)
- Node KPI: on time % of delivered shipments (SIMULATED - never shown as a real customer-service KPI); alert watch
  when < 95 % on >= 3 shipments, text says simulated.
- Popup KPIs: on time % (simulated); invoiced by the real promised date % (REAL: first real invoice date <= promised
  date per order line - an invoice timing, not a delivery); verified actual delivery = missing (fields: real
  dispatch date, carrier, delivery date, proof of delivery).
- Chart: trend per month: on time % (simulated) and invoiced by promised % (real).

INVOICE (fact_invoice_lines + fact_sales_order_lines, REAL; revenue kept apart from costs)
- Node KPI: net sales INR = SUM(net_taxable_value), invoice_date <= today (real); visual trend per month; alert watch
  when over-invoiced or unmatched lines exist.
- Popup KPIs: net sales INR; credit notes INR (negative values) and count; reconciliation: order lines over-invoiced
  + invoice lines with no matching sales order.
- Chart: bars per month: invoices vs credit notes (real).

SUPPORT (sim_service_tickets, simulated; machine-maintenance work orders are never counted here)
- Node KPI: open tickets (simulated); visual trend tickets opened per month; alert watch when open High severity >= 3.
- Popup KPIs: open tickets (with average age days); product-fault share % (Noise, Leak, Low flow, Motor trip,
  Overheating); average first response hours (simulated timestamps - not a real service KPI).
- Chart: bars by category (open / closed).

WARRANTY (sim_warranty_claims, simulated; sim_returns_warranty real credit notes)
- Node KPI: accepted claims (simulated); visual trend; alert watch when claims under review >= 3.
- Popup KPIs: claims by decision (accepted / rejected / under review); traceable to one lot % (suspected_lot_no);
  accepted claim cost INR (simulated, assumed prices).
- Real credit notes linked to serials (sim_returns_warranty) are shown as a separate real count and are NEVER counted
  as warranty failures (their reasons are generic).
- Chart: bars by failure mode (top 6).
- Assistant link for policy questions: /new?q=What does our warranty policy say ...

No supplier-delay, production-delay, actual lead-time or warranty-risk predictions anywhere.

## 3. Fields added after contract v1 (only additions, nothing renamed)

- Stage reply: `gaps` = [{"reason", "fields", "connected"}] (what is not connected for the stage, e.g. no real support
  case register); `notes` keep the rule notes.
- ML block: `record_ids` (the run / model ids it rests on).
- Chart: `missing` and `note` on composition / funnel (elements that no record holds); flow nodes carry `unit`.
- 19-Dec, the Analytics & ML Insights page removed - its numbers that were nowhere else, moved here (additions only):
  - Costing composition: `plan_total` (planned material + operation cost per finished unit of the same orders) and
    `vs_plan_pct` ((total - plan_total) / plan_total, %); null when no plan is recorded (the popup: "No verified data").
  - Procurement "have": the recorded lead time (average days from the PO date to the first receipt; `po_m.lead_days`)
    - descriptive, no lead-time prediction. "see": the outside-processing orders past their expected return date at
    the data end and the material value they hold (plant-wide read `osp`, sim_outside_process_orders).
  - Production "have": the open production orders (work in progress, `orders_m.open_orders`) and the open / all
    non-conformances (popup-only read `ncs`, sim_nonconformances of the scope's orders). "see": the scrapped material
    cost (`orders_m.scrap_cost`).
  - ML block material_reorder: the sub line of "BOM components short (plan)" names the value of all the plan's
    suggested purchases (`materials.overview` summary.purchase_value_inr).
  - Drill through: the "Analytics & ML Insights" link is gone; Invoice now links to the ML Dashboard (sales forecast).
  - Dropped as duplicates or by the one-chart rule: orders booked / open lines (Order), sales forecast and reorder plan
    (ML Dashboard), first-pass inspection (Production first-pass yield), customer returns (Invoice credit notes),
    machine health (Production ML blocks, Machine Health), and the Analytics cards' own charts.
- 22-Dec (owner decision), the product history of an order line (`portal/lifecycle_fallback.py`): an open, new line
  (e.g. SO 7899 line 99389, ordered 29-Oct-2026, data to 31-Oct-2026) has no production / shipment / invoice ...
  records. Its stages costing, procurement, planning, production, shipment, delivery, invoice, support and warranty
  whose decisive KPI has no value then show the SAME product's part for that stage (`_build` at level product, same
  date range; the popup's lazy reads too) - KPIs, chart, statements and their bases unchanged; "have" starts with
  "<code>'s past orders: ". RFQ and Order always show the line itself; the line's own records always come first; the
  product with nothing either keeps "No verified data" + the reason.
  - Overview node and stage reply: `fallback` = {"level": "product", "product", "reason" (the line's own missing
    reason), "note" ("This order is open (ordered 29 Oct 2026, promised 31 Oct 2026) - showing FG01484's past
    orders." / "This order line has no <stage> records - showing <code>'s past orders."), "line_status", "ordered",
    "promised", "late", "product_alert"} or null; `notes[0]` = the note; `status_text` = "<code> history: ...".
  - Status: a new value `open` ("Not reached yet") for a stage the open line has not reached - the product's alert
    moves to `fallback.product_alert`, its signals and evidence never feed the line's decision summary. Only a real
    lateness rule raises an alert: promised date before the data date and no record -> Delivery `act` ("Promised
    <date> has passed - not delivered yet"), Invoice `watch` (basis real). A Closed line without records: `no_data`.
  - The order-line picker (`/api/lifecycle/search`) and the product drill down (`LINES_SQL`): Closed lines (the full
    chain) first, then Open, then Canceled, newest first within each; the search orders carry `progress` = full | open
    | canceled and the picker / drill marks an open line "Open - in progress".

### Popup view names (owner decision 21-Dec, "Set B")

The popup shows business words instead of the BI terms; the API keys and URL values stay the drill directions
(`dir=down|up|across|through`, `drill.up/down/across/through`). Names and one-line descriptions live in
`frontend/src/components/lifecycleData.ts` (`VIEW_NAME`, `VIEW_HINT`); each tab / the footer button has its
description as the tooltip (`title`) and `aria-description`, and one muted, truncated line under the tab bar repeats it
for the open tab. The page assistant's stage context carries `VIEWS_LINE`, so its suggestions use the same names.
- Overview (was Analysis): What the numbers show, what it means, and the next action.
- Details (was Drill down): Split this number into smaller parts: product › customer order › production order ›
  lot / serial.
- Zoom out (was Drill up; footer "Zoom out: <label>", also the scope breadcrumb): Return to the wider view, e.g. from
  one order back to all products.
- Next stages (was Drill across): Keep the same product or order and see its effect on the next stages, e.g. a material
  shortage › planning › production › delivery.
- Go to page (was Drill through): Open this record on another page: Knowledge graph, Cost Estimator, Machine Health or
  ML Dashboard.
- Ask AI (unchanged): Ask a question about these numbers. The answer uses only this stage's records.
- No backend reply text carried the drill words, so `portal/lifecycle_v2*.py` is unchanged.

### RFQ cost estimate popup (22-Dec, owner's request item 1) - `portal/lifecycle_rfq_cost.py`

`GET /api/lifecycle/v2/rfq-cost?{SCOPE}[&status=Won|Lost|Open|No quote][&rfq=RFQ-..[&rfq_line=N]]` (view
`lifecycle_api.v2_rfq_cost`; the reply shape is the module docstring). The RFQ stage popup has a button "Cost estimate of
these RFQs from STEP files" that opens a second dialog (`RfqCostPopup.tsx`, `rfqCostApi.ts`, `rfqCostTypes.ts`,
`charts/RfqCostChart.tsx` + `rfqCostOption.ts`).
- Data: `sim_rfqs` (product, qty, quoted price) + the Cost Estimator's parts (`CadPart`, newest revision per code, with
  a STEP file) + their "Used in" BOM link (`cost_links.links`, qty per finished unit with scrap). Per RFQ line and STEP
  part: batch = ceil(RFQ qty x qty per unit), `cost.estimate` with the part's rate / route / geometry - the same
  numbers as `/api/cost/estimate`; at the RFQ / line level also `cost.model_prediction` (machining +/- held-out MAE).
  Basis: estimates "estimated", the ML range "predicted", RFQ counts / quotes "simulated". A product with no STEP part
  (or no manufacturing BOM) = "Data unavailable - <reason>", never 0.
- Covers only the machined STEP parts (direct material + machining); bought-out parts, assembly, overheads, margin are
  not in it (`notes`). 13 STEP parts (RM0001 - RM0014, no RM0013) reach ~2,800 of ~4,000 products (~70 % of lines).
- KPIs: RFQs, lines with a STEP estimate, coverage %, estimated STEP-part cost, cost per unit, cost / quoted value;
  charts: cost-heads donut, estimate by product (click = drill down to the product), by RFQ result (click = filter), by
  STEP part (click = drill through to `/cost?part=<code>`, which picks that part); RFQ rows -> one RFQ (lines stacked
  material / machining, cost share of the quoted price) -> one line (heads per part, costing rule vs ML). Zoom out =
  the breadcrumb / footer; Next stages = the product's other RFQs, To Be Costing.
- To Be Costing, no production-order cost (owner feedback 22-Dec): `stage()` replaces the "missing" Cost composition
  by `lifecycle_rfq_cost.costing_chart` - the BOM's bought items by type (`bom.explosion`, standard costs, simulated) +
  the STEP parts' machining (estimated) + the rest of the quote's estimated cost, with `missing` (a short note under
  the chart); the quote's own cost when no product is in scope; "missing" only when nothing exists.

### Customer ML popups (22-Dec, owner's request items 2, 4, 5) - `portal/lifecycle_customers_ml.py`

`GET /api/lifecycle/v2/ml/<segments|buyers|basket>?{SCOPE}[&segment=..][&item=<code>][&rule=<A>~<B>][&customer=<code>]`
(view `lifecycle_api.v2_customer_ml`; the reply shape is the module docstring). Under the ML blocks of a stage popup
(ML_AT: segments at RFQ / Order, demand forecast at Order / Planning, cross-sell at RFQ) "Explore the customers" has a
button per model and a chip per segment; each opens a second dialog (`LifecycleCustomerMl.tsx`, `customerMlApi.ts`,
`customerMlTypes.ts`, `charts/CustomerMlChart.tsx` + `customerMlOption.ts`). No new table, no ML run, no AI call.
- Customers by segment (`ml_customer_segments` + `dim_customers`): 5 groups (share of customers vs sales, sales,
  profile bubbles) -> a segment's customers (top by sales, the model's features recency x invoices x sales, by state)
  -> a customer (sales per sales month + the ML sales forecast `ml_sales_forecast` CUSTOMER rows, products, invoices).
- Who will buy what next: the ML demand forecast (`ml_demand_forecast`, its 80 % band only for one product - never
  added over products) vs invoiced units; likely buyers = customer-product pairs with >= 3 purchase dates whose next
  purchase (last + average days between purchases) falls in the 3 months after the data end, or is less than one
  cycle overdue (a rule, basis "predicted", the method in one line, no probability claimed); customer x product
  heatmap; products most likely bought; the ML sales forecast per customer -> a product -> a customer.
- Buy-together offers (`ml_cross_sell`): the 12 best rules (strong evidence; with a product: the rules from / to it):
  lift bars, support x confidence bubbles, a network (arrows A -> B), customers to offer per rule (bought A, never B,
  from `fact_invoice_lines`); expected value = customers x B's value per invoice x confidence ("estimated") -> a rule
  -> a customer (the rules where it bought A but not B).
- Drills: down = a bar / bubble / matrix row / arrow / list row; up = the crumbs and Back; across = the other segments /
  products / rules and the tabs (the same customer in the other two popups); through = Knowledge graph
  (`customer:<id>`, `product:<code>`), ML Dashboard, Assistant. An order line offers "This order's customer".
- A customer with no invoice in the last 12 months shows its older sales months with a one-line note.

### Machine health and quality popups (22-Dec, owner's request items 3 and 6) - `portal/lifecycle_machines.py`, `portal/lifecycle_quality.py`

Every stage popup's Overview has "KPIs and charts" (`LifecycleInsightLaunch.tsx`): "Quality at this stage" (all 11
stages) and, at Production, "Machine health and failures". Each opens a second dialog (`LifecycleMachinesPopup.tsx`,
`LifecycleQualityPopup.tsx`, shared parts `LifecycleInsightParts.tsx`, `lifecycleInsightApi.ts`,
`lifecycleInsightTypes.ts`, `charts/LifecycleInsightChart.tsx` + `lifecycleInsightOption.ts` + `echartsInsight.ts`).
The drill state of these dialogs is local (Back / crumbs), not in the address. No new table, no ML run, no AI call.
- `GET /api/lifecycle/v2/machines?[machine=MC01][&run=R0001][&alarm=A-R0001-123][&from][&to]` (view
  `lifecycle_api.v2_machines`; reply shape = module docstring): reuses `maintenance.py` (overview, runs, run_detail,
  alarms) + grouped reads of `ml_maintenance_scores` / `ml_maintenance_anomaly_scores`. Levels all -> machine -> run
  -> anomaly: KPIs (machines, running, at risk, anomalies, most likely failure, health score), health per machine,
  what may fail (donut), readings mix, alarms per month, run-by-run fault probability + anomaly score, the readings
  with anomaly / fault points, the anomaly window and the normal value. Across = other machines and the work centre's
  production orders (MC01 / MC02 only: MC03 / MC04 are not work centres); through = Machine Health, Knowledge graph
  `work_centre:`. Plant-wide (machines are not split per product).
- `GET /api/lifecycle/v2/quality?stage=<key>&{SCOPE}[&code=..][&record=..]` (view `lifecycle_api.v2_quality`):
  Procurement = incoming inspection (acceptance, rejected PPM, reasons Pareto, PPM by supplier); Production = first
  pass acceptance (`sim_inspection_results` attempt 1, index only) + nonconformances (Pareto of defect codes, by work
  centre, per month by disposition); Shipment = final checks of every unit (final inspection, run test, insulation,
  leak test, concession, held) and a serial's measured values against its limits; Support = product-fault tickets;
  Warranty = claims by failure mode, suspected item, traced lot, cost. Down = stage -> code -> record; across = the
  stage chips and the record's stage on this page; through = `/graph?trace=nc|lot|serial|supplier|work_centre|plan|
  ticket|claim:<key>`. The other stages show the related data (owner feedback 22-Dec) with a "Missing:" line: RFQ lost
  on specification, cost of poor quality (estimated), credit notes traced to serials, inspection plans, early-life
  faults after delivery, real credit notes per month. "Data unavailable - <reason>" only when nothing exists.
- Speed (laptop, cold, all products): machines 2.2 s; quality 0.2-2.7 s per stage (Production 2-2.7 s, Shipment 2-6 s:
  the grouped `sim_serials` read), product / order scope under 1 s; kept `CACHE_SECONDS`.

## 4. Speed (live, laptop MySQL, full simulated data, 19-Dec)

- Overview, all products: cold about 9-10 s, warm 0 ms (reply kept). One product: cold about 2 s. One order line:
  about 1.5 s. A date range (all products, 6 months): about 3.5 s.
- Popups: most 0.1-1.5 s; Production about 5-8 s cold for all products (its operation logs, material issues and
  serials are popup-only reads, `lifecycle_v2_sql.LAZY`), Shipment / Delivery 2-3.5 s cold for all products; product
  or order scope 0.1-0.4 s. The drill reads run beside the stage's own reads.
- How: one GROUP BY per read family in MySQL, run in parallel (`production.together`); the slow all-products reads wait
  for a heavy slot (`production.heavy`, 2 at a time); `GROUP BY CONCAT(col, '')` makes MySQL scan the table instead of
  walking a secondary index row by row (ops 7 s -> 2 s, RFQ products 15 s -> under 1 s); popup-only reads are not done
  for the overview; everything is kept `CACHE_SECONDS`; `clear_cache()` forgets replies and reads. 30 s per SELECT
  unchanged.

## 5. Open points

- The material plan is plant-wide (materials.overview): in a product / order scope the shortage signal and the
  readiness KPI still speak about the whole plant (the texts say "plant-wide").
- ASSY-FIN shows about 575 % load (2,053 h over) in the newest month: the generated capacity has one final assembly
  bench; to be checked in the generator before it is shown to customers.
- Done 19-Dec (owner yes): `page_help` keeps the basis labels for page "lifecycle" only (context, earlier turns,
  answer, chips) and its prompt asks the AI to name the basis of every number, never to present a simulated value
  as a real fact and to say "No verified data" for a missing one. Other pages keep the scrub. See `page_help.md` 9.
