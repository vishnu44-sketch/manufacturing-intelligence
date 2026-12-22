// 21-Dec: the Data Catalog page's replies (/api/catalog/..., portal/catalog_om.py - the office OpenMetadata server,
// read-only). Every reply says whether the catalog is connected; "state" names why not.

export type CatalogState = 'connected' | 'not_connected' | 'unreachable' | 'token_refused' | 'forbidden' | 'error'
export type CatalogLayer = 'bronze' | 'silver' | 'gold' | 'other'
export type LineageLayer = 'files' | 'bronze' | 'silver' | 'gold' | 'report' | 'pipeline' | 'other'
export type RuleStatus = 'passed' | 'failed' | 'aborted' | 'queued' | 'not_run'
export type RuleFilter = 'all' | 'failed' | 'passed'

export interface CatalogReply {
  connected: boolean
  state: CatalogState
  error: string | null
}

export interface LayerCounts { total: number; bronze: number; silver: number; gold: number; other: number }
export interface RuleCounts { total: number; passed: number; failed: number; other: number }

export interface CatalogService {
  name: string
  kind: 'database' | 'pipeline' | 'storage' | 'dashboard'
  service_type: string
  description: string
  assets: number | null
}

export interface CatalogPipeline { fqn: string; name: string; service: string; status: string; at: string | null; tasks: number }
export interface CatalogDashboard { fqn: string; name: string; service: string; charts: number }

export interface CatalogOverview extends CatalogReply {
  services: CatalogService[]
  tables: LayerCounts | null
  rules: RuleCounts | null
  last_run: { pipeline: string; status: string; at: string | null } | null
  pipelines: CatalogPipeline[]
  dashboards: CatalogDashboard[]
  notes: string[]
  as_of?: string
}

export interface CatalogRule {
  id: string
  fqn: string
  name: string
  title: string
  description: string
  table: string
  table_name: string
  column: string
  test_type: string
  status: RuleStatus
  last_run: string | null
  message: string
  failed_rows: number | null
  passed_rows: number | null
  failed_pct: number | null
}

export interface CatalogQuality extends CatalogReply {
  status: string
  rules: CatalogRule[]
  counts: RuleCounts | null
}

export interface CatalogRuleRun {
  at: string | null
  status: RuleStatus
  message: string
  failed_rows: number | null
  passed_rows: number | null
}

export interface CatalogRuleDetail extends CatalogReply {
  rule: CatalogRule | null
  history: CatalogRuleRun[]
  failed_records: { columns: string[]; rows: string[][]; note: string | null }
}

export interface CatalogTableSummary {
  fqn: string
  name: string
  title: string
  layer: CatalogLayer
  description: string
  service: string
  schema: string
  columns: number
  column_names?: string[]
  table_type: string
  rules: { passed: number; failed: number }
}

export interface CatalogTables extends CatalogReply {
  q: string
  layer: string
  tables: CatalogTableSummary[]
  counts: LayerCounts | null
}

export interface CatalogColumn { name: string; data_type: string; description: string; tags: string[]; constraint: string }

export interface CatalogTable {
  fqn: string
  name: string
  title: string
  layer: CatalogLayer
  description: string
  service: string
  database: string
  schema: string
  table_type: string
  owners: string[]
  tags: string[]
  columns: CatalogColumn[]
  sql: { model_type: string; sql: string; raw_sql: string; path: string } | null
  rules: CatalogRule[]
}

export interface CatalogTableDetail extends CatalogReply {
  table: CatalogTable | null
}

export interface LineageNode {
  id: string
  fqn: string
  name: string
  title: string
  type: string
  layer: LineageLayer
  service: string
  centrable: boolean
}

export interface LineageEdge {
  from: string
  to: string
  columns: { from: string[]; to: string }[]
  pipeline: string | null
}

export interface CatalogLineage extends CatalogReply {
  center: string | null
  nodes: LineageNode[]
  edges: LineageEdge[]
}

// 21-Dec: the catalog connection an admin sets on the page (/api/catalog/connection; never the token itself)
export interface CatalogConnectionState {
  source: 'page' | 'settings' | 'none'
  connected: boolean
  can_edit: boolean
  url: string | null          // admins only
  token_hint: string | null   // admins only: "••••" + the last 4 characters
  updated_at: string | null
  updated_by: string | null
  problem: string | null
}

export interface CatalogConnectionCheck { ok: boolean; state: string; message: string; tables: number | null }

// 21-Dec: the Chat tab's saved chats (/api/catalog/chats; each person's own)
export interface CatalogChatSummary { id: number; title: string; updated_at: string; questions: number }
export interface CatalogChatMessage {
  role: 'user' | 'assistant'; kind: 'greeting' | 'question' | 'answer'; text: string
  lineage?: { fqn: string; name: string } // 22-Dec: an answer's lineage drawing
}
export interface CatalogChatDetail extends CatalogChatSummary { messages: CatalogChatMessage[]; suggestions: string[] }

// 21-Dec: the end-to-end column lineage of one table (/api/catalog/column-lineage/<fqn>?type=table): every item from
// the files to the Power BI pages with its columns, which columns a data quality rule failed on ("failed") and which
// get their data from a failed column ("affected"). The lines link a column to the column it feeds.
export interface ColumnRuleRef { fqn: string; code: string; title: string; status: RuleStatus }

export interface ColumnLineageColumn {
  name: string
  data_type: string
  failed: boolean
  affected: boolean
  rules: ColumnRuleRef[]
}

export interface ColumnLineageNode {
  id: string
  fqn: string
  name: string
  title?: string // the display name (a Power BI chart's own name)
  type: string
  layer: LineageLayer
  service: string
  centrable: boolean
  failed: boolean
  more_upstream?: boolean // 22-Dec: 3 steps out and the chain goes on before it (load with its own column lineage)
  more_downstream?: boolean // ... after it
  affected?: boolean // gets data from an item with a failed rule (its columns stay blue unless they failed)
  table_rules: ColumnRuleRef[]
  columns: ColumnLineageColumn[]
}

export interface ColumnLineageNodeEdge { from: string; to: string; failed: boolean }
export interface ColumnLineageColumnEdge {
  from_node: string; from_column: string; to_node: string; to_column: string; failed: boolean
  inferred?: boolean // the catalog had no column link for this item link: the server matched same-named columns
}

export interface CatalogColumnLineage extends CatalogReply {
  center: string | null
  nodes: ColumnLineageNode[]
  node_edges: ColumnLineageNodeEdge[]
  column_edges: ColumnLineageColumnEdge[]
  notes?: string[] // short lines for the people reading it (e.g. which links were matched by column name)
}
