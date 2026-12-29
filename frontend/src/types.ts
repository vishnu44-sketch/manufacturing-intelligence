// The shapes the Django JSON API (portal/api.py) sends.

export interface Me {
  username: string
  name: string
  is_staff: boolean
  examples: string[]
  max_question_chars: number
}

export interface ChatSummary {
  id: number
  title: string
  archived: boolean
  created_at: string
  created_text: string // '03 Nov 2026 10:15 AM' (India time)
  updated_at: string
  updated_text: string // '03 Nov, 10:15 AM' (the chat menu: "last one ...")
  group?: string // Today / Yesterday / Previous 7 days / Older (only in the list)
  questions?: number // only in the list
  // 09-Dec: no "mode" any more - every chat (also an old ML Insights chat) opens on the Assistant
}

/** One AI model an administrator can choose for a question (GET /api/models, staff only). "auto" = the server
 *  picks (the main model first, the others when it is busy or its daily limit is reached). */
export interface ModelOption {
  id: string // 'auto' | 'groq-main' | 'groq-main-2' | 'groq-backup' | 'local' (never part of Auto)
  label: string
  available: boolean // false: shown greyed out, with the note saying why
  note?: string
  // a slow model (e.g. 'local', the company's own model on a CPU server): "Runs on the company's CPU server - an
  // answer can take a few minutes" - shown in the dropdown and while its answer is awaited
  hint?: string
}

export interface ModelList {
  models: ModelOption[]
}

export interface TimeStep {
  label: string
  secs: number
  note: string
}

export interface Source {
  kind: string // table / rule / example / pdf
  heading: string
}

// 'general' = a question not about the company ("what is GST?"): the AI answers it itself - no SQL, rows or Excel
// 'memory' = only old "Remember that ..." answers (the user memory was removed 19-Nov; nothing new gets it)
// 'to_ml' = an ML question asked in the Assistant (23-Nov): no SQL or rows. 09-Dec: no new answer gets it (the
// Assistant answers ML questions itself); old saved ones show with an "Ask again here" button
export type Status = 'ok' | 'docs' | 'nodata' | 'refused' | 'error' | 'memory' | 'general' | 'to_ml'

// one saved question as the answer card shows it
export interface Card {
  id: number
  text: string
  status: Status
  answer: string
  understood_as: string
  backup_model: string // '' = the main model answered (older answers; newer ones use model_label / model_note)
  model_label?: string // 18-Nov: the human name of the model that answered (e.g. "Groq gpt-oss-120b (2nd key)")
  model_note?: string // why that model answered: '' when the first model of the chain did; else e.g. "chosen by you"
  token_notice: string // only right after asking
  time_steps: TimeStep[]
  sql: string // '' when the card has no rows (docs, nodata, refused, error, memory, general)
  sources: Source[]
  secs: number
  tries: number
  row_count: number | null
  has_rows: boolean
  rows_url: string
  excel_url: string
  created_at: string
  created_text: string
  edited: boolean
  // the chart kind the AI named when it wrote the SQL (asked for, or its own choice): 'bar', 'column', 'hbar', 'line',
  // 'area', 'stackedArea', 'stacked', 'grouped', 'pie', 'scatter', 'heatmap', 'treemap', 'waterfall', 'funnel',
  // 'radar'; 'none' = the AI said no chart helps (the table first); '' = no line / unknown (an older answer, missing
  // on an older server). Read it with chartWish, which checks it and falls back to the question's words.
  chart_kind?: string
  // 19-Nov: the result columns the AI named to draw ("CHART: bar | value: stock_qty | label: product_code"); only
  // used when the rows have them (pickChart checks), else pickChart picks the columns itself. {} / missing = none.
  chart_columns?: ChartColumns
  // 09-Dec: an answer from the company forecast (ml_sales_forecast, level 'TOTAL'): its chart gets the breakdown
  // buttons, a click on a month and the top categories on hover
  forecast?: boolean
  sales_trend?: boolean // 10-Dec: actual net sales by sales month: its chart shows the top categories on hover
  followups?: string[] // 10-Dec: the AI's questions to ask next, kept with the answer ([] = none asked for yet)
}

/** The columns of the answer rows the AI named for its chart: the number, the names on the axis, the split. */
export interface ChartColumns {
  value?: string
  label?: string
  series?: string
}

export interface ChatDetail {
  chat: ChatSummary
  total: number
  earlier: number // older questions of the chat that are not sent (they are in History)
  cards: Card[]
}

export interface Header {
  name: string
  num: boolean
}

export interface Cell {
  text: string
  num: boolean
}

export interface Rows {
  headers: Header[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  rows_error: string
}

/** POST /api/questions/<id>/chart: a chart the AI made from the rows, as an ECharts option (plain JSON, checked
 *  by the server). recorded = its tokens were added to the question's own token count. */
export interface AiChartReply {
  option: Record<string, unknown>
  tokens: number | null
  model: string
  recorded: boolean
}

export interface AskResponse {
  chat: ChatSummary
  card: Card
}

/** One line of /api/ask/stream: a step starts, a piece of the answer, the finished card, or a failure.
 *  'reset': the app's answer check found the streamed answer wrong - its text is cleared, the rewrite streams next. */
export type StreamEvent =
  | { type: 'step'; label: string }
  | { type: 'token'; text: string }
  | { type: 'reset' }
  | { type: 'done'; chat: ChatSummary; card: Card }
  | { type: 'error'; message: string }

export interface ChatList {
  chats: ChatSummary[]
  removed: ChatSummary[] // removed (archived) chats, newest first
}

export interface EditResponse {
  chat: ChatSummary | null
  card: Card
  replaced: number // the id of the card the new one replaces
}

export interface SavedAnswer {
  card: Card
  chat: ChatSummary | null // its chat when it is the user's own
}

export interface UsageRow {
  model: string
  tokens: string // '18,240'
  limit: string
  pct: number
  questions_left: number
  rolling: string // Groq's real count, the last 24 hours
  week_tokens: string
  week_questions: number
}

export interface Usage {
  rows: UsageRow[]
  period_start: string // 'Thu 08-Oct 10:05 AM'; '' = no daily period is running
  period_end: string
  week_start: string
  week_end: string
}

export interface HistoryLine {
  id: number
  created_text: string
  text: string
  understood_as: string
  edited: boolean // replaced by a newer version
  answer: string // cut at 140 characters
  rows_count: number | null
  secs_text: string
  tokens_text: string
  status: Status
  model: string
  backup: boolean
  ask_again: string
  excel_url: string
}

// 09-Dec: History has one list of all the questions (no Assistant / ML Insights switch, no ?mode=, no counts)
export interface HistoryPage {
  questions: HistoryLine[]
  page: number
  pages: number
  count: number
  has_previous: boolean
  has_next: boolean
  usage: Usage
}

export interface Piece {
  no: number
  id: string
  source: string
  kind: string
  heading: string
  text: string
}

export interface Hit {
  kind: string
  score: number | null
  heading: string
  source: string
  text: string
}

export interface DocumentsData {
  total: number
  counts: { source: string; count: number }[]
  pieces: Piece[]
  hits: Hit[]
  tables: { all: boolean; names: string[] } | null
  search_error: string
  store_empty: string
  store_error: string
  vector_db: string
  source: string
  find: string
  question: string
}

export interface TableCount {
  name: string
  note: string
  kind: string // Main data / Lookup / Load history / Other
  rows: number
  rows_text: string
}

export interface DataTables {
  database: string
  mysql_error: string
  tables: TableCount[]
  table_count: number
  total: string
  invoices_from: string
  invoices_to: string
  last_load: string
}

// the SQL page (staff): the tables of ss_gold with their columns, and the rows of one read-only query
export interface SqlColumn {
  name: string
  type: string // the MySQL type, e.g. 'int', 'varchar(100)'
}

export interface SqlTable {
  name: string
  rows: number | null // the row count (null when it could not be counted)
  columns: SqlColumn[]
}

export interface SqlSchema {
  database: string
  tables: SqlTable[]
}

export type SqlCell = string | number | boolean | null

export interface SqlResult {
  sql: string // the query that was run
  columns: string[]
  rows: SqlCell[][]
  row_count: number
  truncated: boolean // true: there were more rows than the limit (only the first ones came back)
  secs: number
}

// a saved query of the SQL page (like a saved script in MySQL Workbench): private, or shared with all admins
export interface SqlSavedQuery {
  id: number
  name: string
  sql: string
  shared: boolean // true: every administrator sees it (only its owner can change it)
  owner: string // the owner's username
  owner_name: string
  updated_at: string // ISO time of the last change
  updated_text: string // e.g. "2 hours ago"
  mine: boolean // true: the signed-in user owns it
}

export interface SqlSavedList {
  mine: SqlSavedQuery[]
  shared: SqlSavedQuery[] // the queries other administrators shared
}

export interface Person {
  id: number
  username: string
  name: string
  first_name: string
  last_name: string
  email: string
  is_staff: boolean
  is_superuser: boolean
  is_active: boolean
  last_login: string // '' = never
  is_me: boolean
}

export interface PeopleList {
  people: Person[]
  can_add: boolean
  can_change: boolean
  can_set_roles: boolean
  admin_url: string
}

export interface PersonReply {
  person: Person
  message: string
}

// one line of the audit log (staff): who did what and when
export interface AuditLine {
  id: number
  created_at: string
  created_text: string // '03 Nov 2026 10:15:07 AM' (India time)
  username: string // '' = no user (an MCP call)
  user_id: number | null // null = no user, or the person was deleted later
  action: string // the code, e.g. chat_deleted
  action_text: string // in plain words, e.g. Chat deleted
  target: string // e.g. 'chat 12', 'user 5', 'memory 3'
  details: Record<string, unknown> // never a password
  summary: string // the details in one short line
  questions: number[] // the saved answers it is about (staff open them, also of a deleted chat)
  ip: string
  user_agent: string
}

export interface AuditFilters {
  user: string
  action: string
  from: string // YYYY-MM-DD
  to: string
  q: string
}

export interface AuditData {
  lines: AuditLine[] // newest first, 50 per page
  page: number
  pages: number
  count: number
  has_previous: boolean
  has_next: boolean
  actions: { code: string; text: string }[]
  filters: AuditFilters
}

// ------------------------------------------------------------------ the Knowledge graph (/api/graph/...)
// 17-Dec: 'item' (a BOM item that is not a finished product: sub-assembly, machined part, raw material, bought part)
// and 'supplier' (a supplier or an outside-process subcontractor) - the simulated BOM's cards
// 17-Dec (the customer lifecycle): 'rfq' (an enquiry / quote), 'plan' (a planned build - a production order, planned vs
// actual), 'shipment', 'serial' (one built unit), 'ticket' (a service ticket) and 'claim' (a warranty claim) - simulated
// 18-Dec: 'visit' (a service visit after delivery: installation, preventive maintenance, warranty inspection or a
// complaint visit) - the guided chain's last stage with the tickets and claims
export type GraphNodeType = 'customer' | 'product' | 'category' | 'sales_person' | 'state' | 'sale_type' | 'document'
  | 'item' | 'supplier' | 'rfq' | 'plan' | 'shipment' | 'serial' | 'ticket' | 'claim' | 'visit'

/** 17-Dec: where a card stands in the customer's lifecycle (the 3D view layers the graph by it). */
export type GraphStage = 'customer' | 'rfq' | 'sales' | 'product' | 'bom' | 'plan' | 'shipment' | 'serial' | 'service' | 'warranty'

/** 17-Dec: one line of a top card's Lifecycle block ('Win rate' / '38 %'); source 'real' (the company's own data)
 *  or 'simulated' (a generated record). */
export interface GraphLifecycleFact {
  label: string
  value: string
  source: 'real' | 'simulated' | string
}

/** 17-Dec: one row of a planned build's planned vs actual ('Quantity': '120' / '118'). */
export interface GraphPlanFact {
  label: string
  planned: string
  actual: string
}

/** 17-Dec: one line of a BOM card's facts ('Make or buy' / 'Buy'). */
export interface GraphFact {
  label: string
  value: string
}

export interface GraphNode {
  id: string // 'customer:16' - the same on every call
  type: GraphNodeType
  type_name: string // 'Customer', 'State / country' ...
  key: string // '16', 'Trochoid pumps'
  label: string
  sub: string // a short second line: the place, the product code ...
  amount: number | null // net sales in the period (null: none, e.g. a document page)
  amount_text: string // the same with Indian commas
  quantity?: number
  quantity_text?: string
  invoices?: number
  invoices_text?: string
  lines?: number
  data_from?: string
  data_to?: string
  ask?: string // a question for the Ask page about this node
  text?: string // a document page: its first words
  line?: string // made by the page: what the panel says of a card around the middle one (graphAcrossData.groupCard) ...
  box?: { small: string; count?: string } // ... and its box in the picture: the small line, and how many a list has
  about?: { text: string; full: string } // made by the page: what the middle card's numbers are for; full: all the names, when text shortens them
  // a similar customer
  shared_products?: number
  products?: number
  score?: number
  score_text?: string
  shared_amount_text?: string
  category?: string // 23-Dec: a product found by Show connections' search: the category it is in
  // a search hit
  fuzzy?: boolean // a close spelling of what was typed ("Did you mean ...?")
  // 10-Dec: the top card of a path (GET /api/graph/path): its numbers are those of the whole combination
  path_state?: GraphPathState
  last_invoice?: string // the last INVOICE line's date ('' for none)
  within?: string // the steps before it: 'Aurora Hydraulics Private Limited › Rekha Pillai' ('' for a first step)
  // 17-Dec: the simulated BOM - an item / supplier card (and the BOM of a product) is a simulated record; the top
  // card of an item / supplier / product with a BOM carries its facts (item type, make or buy, BOM in force ...)
  simulated?: boolean
  bom_facts?: GraphFact[]
  // 17-Dec: a BOM card's item type ('Finished product', 'Subassembly', 'Machined component', 'Purchased part',
  // 'Raw stock', 'Consumable'; 'Supplier' / 'Subcontractor' on a supplier card) - its layer in the 3D view
  item_type?: string
  item_kind?: string // 23-Dec: what it is, from that type (graphData.lookOf): 'raw_material', 'machined_part' ... 'subcontractor'
  view?: string // 23-Dec: a production order in the guided chain: 'pre_plan' (as planned) or 'actual' (as made)
  // 17-Dec: the customer lifecycle - the card's stage (sent on every card of a reply), the top card's Lifecycle
  // facts (a customer / product / sales person: RFQs, payments, shipments, service, warranty) and a planned build's
  // planned vs actual (else read from its second line 'planned 120 · made 118 · planned finish d · actual finish d')
  stage?: GraphStage
  // 17-Dec: false = a product / category / customer / sales person with no record that reaches a bill of materials
  // (the page leaves it out of the search and the Browse lists); missing = unknown (kept)
  has_bom?: boolean
  lifecycle_facts?: GraphLifecycleFact[]
  plan_facts?: GraphPlanFact[]
  // 18-Dec: an RFQ card of GET /api/graph/lifecycle - true = at least one of its lines reached a delivered pump with
  // an after-sale record, so its chain goes all the way to delivery and service (the page marks it "Full chain");
  // missing = an older reply
  full_chain?: boolean
  // 18-Dec: a card of the guided chain's last band (a service visit, ticket or claim): its own record, shown as tiles
  // when it is clicked (the end of the chain)
  facts?: GraphLifecycleFact[]
  visit_type?: string
}

/** 10-Dec: a path's top card: 'open' (bands follow), 'end' (a product reached, or no type left: "End of this
 *  path") or 'empty' ("No sales for this combination"). */
export type GraphPathState = 'open' | 'end' | 'empty'

export interface GraphEdge {
  id: string
  source: string
  target: string
  type: string // BOUGHT, IN_CATEGORY, HANDLED_BY, IN_STATE, BUYS_AS, COVERED_BY, BUYS_LIKE
  amount?: number
  amount_text?: string
  quantity?: number
  quantity_text?: string
  invoices?: number
  invoices_text?: string
  mentions?: number // COVERED_BY: how often the page names the category / series
  model?: string // COVERED_BY: the model code the page lists
  through?: string // COVERED_BY of a product: through its category
  shared_products?: number // BUYS_LIKE
  score_text?: string
  // 17-Dec: the simulated BOM's links (MADE_OF, USED_IN, SUPPLIED_BY, SUPPLIES, SHARES_PARTS)
  simulated?: boolean
  qty_per?: number // MADE_OF / USED_IN: how many go into one parent
  qty_text?: string // '2 per'
  shared?: number // SHARES_PARTS: how many direct components the two products share
  shared_text?: string // '3 shared parts'
}

export interface GraphPeriod {
  fy: string // '' = all data
  label: string // 'FY 2026-27 so far'
  from: string
  to: string
  so_far: boolean
  text: string // 'FY 2026-27 so far (01-Apr-2026 to 04-Nov-2026)'
}

/** 23-Dec: Show connections - one category of a card's many products: how many of them, and what the card has with them. */
export interface GraphCategorySum {
  key: string
  label: string
  products: number
  count?: number // 28-Dec: a list of any group (RFQs: Won, Lost, Open ...): how many cards it holds (the same as products)
  amount: number | null // null: the link has no sales (a part used in many products)
  amount_text: string
  quantity?: number
  quantity_text?: string
  invoices?: number
  invoices_text?: string
}

export interface GraphGroup {
  edge: string
  type: GraphNodeType
  shown: number
  total: number
  // 17-Dec: a BOM band (its edge name: MADE_OF, USED_IN, SUPPLIED_BY, SUPPLIES, SHARES_PARTS) - its cards are
  // grouped by the band and the link's type, not by their node type (a USED_IN band can mix items and products)
  band?: string
  title?: string // 23-Dec: a BOM band's heading: what its cards are ('Used in assemblies')
  kinds?: Record<string, number> // 23-Dec: ... and how many of each kind it has in all (item_kind)
  simulated?: boolean
  categories?: GraphCategorySum[] // 23-Dec: more than 25 products (Show connections): all of them by category, the biggest first
  same_for_all?: boolean // 28-Dec: inside a path - its cards are the same for everyone (a pump's parts)
  offset?: number // 17-Dec: the guided chain's band - where this page of it starts (shown cards from here, of total)
  // 17-Dec: a lifecycle band is keyed the same way (RFQS, PLANNED_BUILDS, SHIPPED, SERVICE, WARRANTY, BUILT, CARRIED,
  // BUILT_BY, SHIPPED_IN)
}

export interface GraphNodeReply {
  node: GraphNode
  period: GraphPeriod
  neighbours: GraphNode[]
  edges: GraphEdge[]
  groups: GraphGroup[]
  notes: string[]
  // 10-Dec: a path's reply (GET /api/graph/path) - the steps, its state, the types the next level offers, and the
  // types left out because the path fixes them (a customer's state, a product's category)
  path?: GraphNode[]
  state?: GraphPathState
  left?: GraphNodeType[]
  fixed?: { type: GraphNodeType; by: GraphNodeType }[]
  // 17-Dec: the direction of each BOM move of the path, and the BOM bands offered at the top card
  bom_moves?: string[]
  bom_left?: string[]
  lifecycle_left?: string[] // 17-Dec: the lifecycle bands offered at the top card
  // 28-Dec, inside a path (&only=...): the cards these connections are narrowed to, how many the whole card has (null: not
  // counted), and the groups that cannot be narrowed to them, with the reason
  only?: Pick<GraphNode, 'id' | 'type' | 'type_name' | 'key' | 'label'>[]
  whole?: { total: number | null }
  left_out?: { type: string; name: string; why: string }[]
}

/** 17-Dec: one stage of the guided Lifecycle mode's stepper (GET /api/graph/lifecycle): the 10 stages in order. */
export interface GraphLifecycleStage {
  key: string // 'customer', 'rfq', 'sales_person', ...
  title: string // 'Customer', 'RFQ', 'Sales person', ..., 'Shipment / Service' ('Customers': a state / sale type start)
  index?: number // 0..10 (0: the Customers filter pill of a state / sale type start)
  done: boolean // a step of the path before the top card
  current: boolean // the top card's stage
}

/** 17-Dec: why the guided Lifecycle mode has no next band ('No BOM for this product' and the server's own words). */
export interface GraphLifecycleReason {
  title: string
  text: string
}

/** 17-Dec: the guided Lifecycle mode's reply (GET /api/graph/lifecycle?step=customer:14&step=rfq:...): the shape of a
 *  path's reply (node = the top card, path = the steps, neighbours / edges / groups = ONLY the next band) plus the
 *  stage the top card is at, the stepper, the next band's name (null: none - the reason says why) and the top
 *  card's facts with their source (real / simulated / planned). A plan card carries plan_facts. */
export interface GraphLifecycleReply extends GraphNodeReply {
  mode: 'lifecycle' | 'document' // document: a document page's own links (no chain; made on the page)
  stage_index: number // 0-10: the top card's stage (0: a state / sale type - the Customers filter)
  start_stage?: number // the stage the chain started at
  stages: GraphLifecycleStage[]
  next_band: string | null // CUSTOMERS, RFQS, QUOTED_BY, CATEGORIES, PRODUCTS, BOM_PARTS, RAW_MATERIAL, SUPPLIER, PRE_PLAN, ACTUAL, SHIPMENTS, SERVICE
  reason: GraphLifecycleReason | null
  top_facts?: GraphLifecycleFact[] // source 'real' | 'simulated' | 'planned'
}

export interface GraphSearchReply {
  q: string
  results: GraphNode[]
  match?: 'name' | 'top' | 'type' // name holds the text / a type word ("customers") / a type word and text
  match_type?: GraphNodeType | ''
  note?: string // a line for under the search box ('Top 10 customers by net sales ...')
  fuzzy?: boolean // some hits are close spellings
  total?: number // how many nodes the search finds in all (none for close spellings: no "Show more")
}

// "Explain this" on the Knowledge graph (POST /api/graph/explain): sentences the AI wrote from the server's facts
export interface GraphExplainReply {
  text: string
  model: string
  model_label: string // e.g. 'Groq gpt-oss-120b'
  model_note: string // why it was not the chain's first model ('' when it was)
  tokens: number | null
  cached: boolean // the server's kept reply (no tokens used this time)
  node: string // the node id it is about
  period: string // e.g. 'FY 2026-27 so far'
}

// 09-Dec: the Browse start page (GET /api/graph/types): one big card per list
export interface GraphTypeCount {
  type: GraphNodeType
  name: string // 'Customers'
  count: number // how many have sales in the period
  sales: number | null
  sales_text: string // 'INR 32.8 Cr'
}

export interface GraphTypesReply {
  period: GraphPeriod
  types: GraphTypeCount[]
}

// one page of a Browse list (GET /api/graph/browse), the biggest by net sales first
export interface GraphBrowseItem {
  id: string // 'customer:16'
  type: GraphNodeType
  label: string
  sub: string // the place, the product code and category, '12 products' ...
  sales: number | null
  sales_text: string // 'INR 32.8 L'
  invoices: number | null
  has_bom?: boolean // 17-Dec: false = no bill of materials to reach (left out of the list)
}

export interface GraphBrowseReply {
  type: GraphNodeType
  name: string // 'Customers'
  total: number // how many there are in all (with q and parent)
  offset: number
  limit: number
  parent: { id: string; type: GraphNodeType; label: string } | null
  path?: { id: string; type: GraphNodeType; label: string }[] // 10-Dec: the path the list is opened within
  period: GraphPeriod
  items: GraphBrowseItem[]
}

export interface GraphSimilarReply {
  customer: GraphNode
  period: GraphPeriod
  products: number // how many products this customer bought
  similar: GraphNode[]
  edges: GraphEdge[]
}

// the Home page (/api/home): every part comes with its own error text ('' = fine)
export interface HomeChange {
  pct: number
  direction: 'up' | 'down' | 'flat'
  text: string // '20.0% vs Sep 2026'
}

export interface HomeKpi {
  key: string // month_sales, fy_sales, customers, products, open_orders, stock, top_customer, top_product
  label: string
  name?: string // top_customer / top_product: the customer's or product's name ('' when nothing was sold)
  money: boolean // an amount in INR (value is the number, text the full amount as the Ask page writes it)
  value: number
  text: string // 'INR 1,200,000.00' / '2,063'
  note: string // the dates or what it counts
  change: HomeChange | null // against the previous period, where that makes sense
  trend?: HomeTrendPoint[] | null // up to 6 sales months, oldest first (null / missing: no small line)
  ask?: string // a question about this number for the Ask page (missing on an older server)
  facts?: string[] | null // 1-3 short facts shown as chips where there is no small line ('10 orders', '14 lines')
}

export interface HomeTrendPoint {
  label: string // 'May 2026'
  value: number
}

/** One of the user's own last questions on Home (opens its saved answer, no AI call). */
export interface HomeRecent {
  id: number
  text: string
  status: Status | string
  when: string // '05-Nov 2:04 PM'
  url: string // '/q/<id>'
}

export interface HomeCalendar {
  today: string // '05-Nov-2026'
  month: string // the sales month we are in: 'Nov 2026'
  month_from: string // '21-Oct-2026'
  month_to: string // '20-Nov-2026'
  fy: string
  fy_label: string // 'FY 2026-27'
}

export interface HomeTable {
  table: string // fact_invoice_lines
  name: string // 'Sales invoices'
  note: string
  rows: number
  rows_text: string
  from: string // '' for a table without dates
  to: string
  after_today: boolean // the data also has test rows dated after today
}

export interface HomeConnection {
  key: string // ss_gold, app_db, docs, pdfs, groq
  name: string // 'MySQL ss_gold' - names only, never a host, a port or a key
  what: string
  ok: boolean
  note: string // 'Reachable', '91 pieces', 'Key set' ...
}

export interface HomeUsage {
  questions_today: number // this user's own questions today
  my_tokens_today: number
  my_tokens_text: string
  model: string
  tokens_24h: string // the whole app, the last 24 hours: what Groq's daily limit counts
  limit: string
  pct: number
  period_tokens: string // the app's daily period (as on History)
  period_pct: number
  questions_left: number
  period_end: string // '' when no period is running
}

/** One of the 4 headline numbers in the Home welcome banner (23-Nov: what a manager sees first). */
export interface HomeHeadline {
  key: 'fy_so_far' | 'last_month' | 'open_orders' | 'next_forecast' | string
  label: string // 'Net sales FY 2026-27 so far'
  value: number | null
  text: string // '336.0 Cr', or '-' when there is no number
  change_pct: number | null // against the comparison period (null: no change chip)
  change_note: string // 'vs same dates last year'
  note: string // the dates or what it counts
}

/** 21-Dec: the FY target card on Home - this FY's net sales so far against comparisons that REALLY exist (no sales
 *  target table): the same dates of last FY and last FY's full year. A comparison the data does not cover is null
 *  with its reason (compare_reason / last_fy_reason) - never 0. ok false: nothing could be read (reason). */
export interface HomeProgress {
  ok: boolean
  reason: string
  fy_label: string // 'FY 2026-27'
  as_of: string // the data end: '31-Oct-2026'
  so_far: number | null
  so_far_text: string // '336.0 Cr'
  last_fy_label: string // 'FY 2025-26'
  same_dates: number | null // last FY on the same dates
  same_dates_text: string
  same_dates_note: string // '01-Apr-2025 to 31-Oct-2025'
  change_pct: number | null
  compare_reason: string
  last_fy_total: number | null // last FY's full year - the bar's end
  last_fy_total_text: string
  last_fy_note: string // '01-Apr-2025 to 31-Mar-2026'
  last_fy_reason: string
  pct_of_last_fy: number | null // so_far of last_fy_total (can pass 100)
  same_dates_pct: number | null // where last FY stood on the same dates, of its full year (the bar's marker)
}

// 23-Nov: the connections, the tables and the "How it works" model moved from Home to the System page (/api/system)
export interface HomeData {
  first_name: string
  today: string
  calendar: HomeCalendar | null
  headline?: HomeHeadline[] // exactly 4, in order: fy_so_far, last_month, open_orders, next_forecast (missing: none shown)
  fy_progress?: HomeProgress // 21-Dec: the FY target card (missing on an older server: the card says so)
  kpis: HomeKpi[]
  kpi_error: string
  usage: HomeUsage | null
  usage_error: string
  recent?: HomeRecent[] // the user's last 5 questions, newest first (missing on an older server)
  recent_error?: string
}

/** The System page (/api/system, staff only): what the app is connected to, the main tables and the AI model. */
export interface SystemData {
  connections: HomeConnection[]
  connections_error?: string | null
  tables: HomeTable[]
  tables_error?: string | null
  model: string // the AI model "How it works" names
  checked_at: string // ISO time of the check
}

// ------------------------------------------------------------------------------------------------ Insights (/api/insights)
// The results of the 5 machine-learning models (run_ml writes them after each data load; the page only reads them).

export interface InsightsHistoryMonth {
  month: string // 'Nov 2025' (a sales month: the 21st to the 20th)
  actual: number // net sales, INR
  // 19-Dec: the real net sales of the same sales month one year earlier ('Oct 2025' for 'Oct 2026'); null / missing
  // when that month is not in the data (never 0 for missing)
  last_year?: number | null
}

export interface InsightsForecastMonth {
  month: string // 'Nov 2026'
  period_start: string // '2026-10-21'
  period_end: string // '2026-11-20'
  forecast: number
  low: number // the 80 % range (the target level)
  high: number
  low_wide?: number | null // 10-Dec: the wider 95 % range; null / missing when the ML run has none
  high_wide?: number | null
  last_year?: number | null // 19-Dec: the real net sales of the same sales month one year earlier; null = not in the data
}

export interface InsightsProductForecast {
  product_code: string
  product_description: string
  month: string
  units: number // forecast units (24-Nov: the multivariate forecast)
  low_units: number
  high_units: number
  low_units_wide?: number | null // 10-Dec: the wider 95 % range of the units
  high_units_wide?: number | null
  forecast: number // forecast INR
  low?: number | null // 10-Dec: the 80 % range of the INR
  high?: number | null
}

export interface InsightsCustomerForecast {
  customer_code: string | null
  customer_name: string
  month: string
  forecast: number // forecast INR
  low: number
  high: number
  low_wide?: number | null // 10-Dec: the wider 95 % range
  high_wide?: number | null
}

// 10-Dec: how often the ranges of past backtests really held the actual value (ml_forecast_coverage), one row per
// level, measure, interval level and months ahead. interval_pct is the TARGET level of the range; hits of tested
// is what was OBSERVED - two different numbers, neither a promise for one forecast.
export interface InsightsCoverage {
  level: 'TOTAL' | 'PRODUCT' | 'CUSTOMER' | string
  measure: 'INR' | 'UNITS' | string
  interval_pct: number // 80 or 95
  horizon: number // 0 = all horizons together, 1..6 = months ahead
  hits: number // tested values that fell inside their range
  tested: number // months (TOTAL) or item-months (PRODUCT / CUSTOMER)
  tested_months: number
  coverage_pct: number | null // null when too few were tested (enough false): the counts are shown, no percentage
  enough: boolean
}

export interface InsightsInterval {
  target_pct: number // 80: the level low / high are made for
  wide_pct: number | null // 95 when the forecast has the wider range
  calibrated: boolean
  tested_from: string | null // 'Nov 2025' (a sales month)
  tested_to: string | null
  coverage: InsightsCoverage[]
}

export interface InsightsForecast {
  model: string
  mape_pct: number // the point forecast's average backtest error on the last 6 months, % (not the range's coverage)
  interval?: InsightsInterval | null // 10-Dec: null / missing for an ML run from before the coverage backtest
  history: InsightsHistoryMonth[] // the last 12 complete sales months
  months: InsightsForecastMonth[] // the next 6
  products: InsightsProductForecast[] // the top 10 products by forecast units, one row per month
  customers?: InsightsCustomerForecast[] // the top 10 customers by forecast INR, one row per month
}

export interface InsightsRiskCustomer {
  customer_name: string
  risk_score: number // 0 to 100
  risk_level: string // 'High' | 'Medium' | 'Low'
  reason: string
  last_invoice_date: string | null // '2026-07-14'
  sales_last_3m: number
  sales_prev_3m: number
  change_pct: number | null
}

export interface InsightsSegment {
  segment_name: string
  customers: number
  sales_inr: number
  avg_recency_days: number
  avg_invoices: number
}

// 25-Nov: the cross-sell suggestions (ml_cross_sell, market-basket analysis of invoices) replace the product pairs
export interface InsightsCrossSellRule {
  product_code: string // the product bought, 'FG00006'
  product_description: string | null
  suggested_code: string // the product to suggest with it
  suggested_description: string | null
  pair_invoices: number // invoices that had both
  product_invoices: number // invoices that had the product bought
  confidence_pct: number // of those invoices, the % that also had the suggestion (already a %)
  lift: number // how many times more often than by chance
  rule_score: number
  evidence: string // 'strong' (5+ invoices) | 'weak' (2-4)
}

export interface InsightsCrossSellMethod {
  method: string // 'Cross-sell rules (top 5)' | 'Best sellers (top 5)'
  used: string // 'Y' = the rules used for the suggestions, 'N' = the comparison
  cases: number
  hit_rate_pct: number | null // Hit Rate@5 %
  precision_pct: number | null
  recall_pct: number | null
}

export interface InsightsCrossSell {
  products: number // products that have suggestions
  suggestions: number
  strong: number // suggestions seen on 5+ invoices
  strong_products: number
  stock_report_date: string | null
  data_to: string | null
  rules: InsightsCrossSellRule[] // the 10 strongest, one per two products
  backtest: { train_period: string; test_period: string; products_with_rules: number; methods: InsightsCrossSellMethod[] } | null
}

/** One suggestion of /api/insights?cross_sell=<product code> (rank 1 = the best). */
export interface CrossSellSuggestion {
  suggestion_rank: number
  suggested_code: string
  suggested_description: string | null
  suggested_category: string | null
  pair_invoices: number
  product_invoices: number
  support_pct: number
  confidence_pct: number
  lift: number
  evidence: string
  suggested_stock: number | null
  suggested_incoming: number | null
  stock_report_date: string | null
}

export interface CrossSellLookup {
  product_code: string
  product: { product_code: string; product_description: string | null; product_category: string | null } | null // null: no such product
  suggestions: CrossSellSuggestion[]
  error: string | null
}

// 25-Nov: the raw-material reorder plan (ml_reorder_plan) replaces the finished-goods stock run-out
export interface InsightsReorderItem {
  material_code: string // 'RM0033'
  material_description: string
  material_type: string | null
  risk_priority: string // 'Critical' | 'High' | 'Medium' | 'Low' | 'Adequate'
  current_stock: number // on the stock report date
  incoming_qty: number // ordered from the supplier, not received yet
  stock_position: number // current_stock + incoming_qty - reserved
  lead_time_days: number
  stock_cover_days: number | null // days the stock position lasts at the forecast use; null: no use forecast
  runout_date: string | null // '2026-11-11'
  order_by_date: string | null // runout_date - lead time
  reorder_qty: number
  reorder_value: number // INR
}

export interface InsightsReorderPriority {
  priority: string
  materials: number
  reorder_materials: number // of them, how many to reorder
  reorder_qty: number
  reorder_value: number // INR
}

export interface InsightsReorder {
  report_date: string | null // the stock report the plan is made from
  materials: number // raw materials in the plan
  counts: Record<string, number> // materials per priority
  priorities: InsightsReorderPriority[] // Critical .. Adequate, most urgent first
  total: { materials: number; reorder_qty: number; reorder_value: number }
  items: InsightsReorderItem[] // the 10 most urgent
  model: { name: string; wape_pct: number; test_months: string; models: number; compared?: { model: string; wape_pct: number }[] } | null
  months: { month: string; month_start: string; forecast_qty: number }[] // use forecast of all raw materials
}

export interface InsightsData {
  ready: boolean // false: run_ml has not run yet (everything below may be missing)
  run_at: string | null // '2026-11-17T16:00:00'
  data_to: string | null // '2026-10-31'
  forecast?: InsightsForecast | null
  risk?: { counts: Record<string, number>; customers: InsightsRiskCustomer[] } | null
  segments?: InsightsSegment[] | null
  cross_sell?: InsightsCrossSell | null
  reorder?: InsightsReorder | null
}

/** 09-Dec: /api/insights?forecast_categories=1 - per forecast sales month the top product categories (the hover
 *  lines of a forecast chart in the Assistant). */
export interface ForecastCategoryMonth {
  sales_month: string
  top: { category: string; forecast_inr: number }[]
  not_classified: number
  products_inr: number
}
export interface ForecastCategories {
  months: ForecastCategoryMonth[]
  error: string | null
}

// 10-Dec: per sales month of the actual sales the top product categories (GET /api/insights?sales_categories=1)
export interface SalesCategoryMonth {
  sales_month: string
  top: { category: string; net_sales_inr: number }[]
  not_classified: number
  total_inr: number
}
// 10-Dec: the AI's questions of the day (GET /api/suggestions) - none is written in the code
export interface Suggestions {
  day: string | null
  fresh: boolean // made today
  making: boolean // today's are being made in the background
  starters: Partial<Record<'sales' | 'customers' | 'orders' | 'stock', string>>
  ml: Partial<Record<'forecast' | 'risk' | 'segments' | 'cross_sell' | 'reorder', string>>
  examples: string[]
}

export interface SalesCategories {
  months: SalesCategoryMonth[]
  error: string | null
}
