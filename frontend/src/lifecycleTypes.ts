// 19-Dec: the shapes of the Product Lifecycle replies - /api/lifecycle/v2/overview | stage | drill (portal/lifecycle_v2.py,
// the contract of the backend: every KPI, visual, chart, series, statement, evidence and ML block carries its basis;
// a value that is not there is null with basis "missing" and the missing fields - never 0) and the picker's search
// (/api/lifecycle/search, unchanged).

/** Where a number comes from. Owner decision 19-Dec: the Lifecycle page shows it as a badge. */
export type LifecycleBasis = 'real' | 'simulated' | 'estimated' | 'predicted' | 'missing'
// 22-Dec: 'open' = a stage the open order line has not reached yet (it shows the product's history, lifecycle_fallback.py)
export type LifecycleStatus = 'ok' | 'watch' | 'act' | 'no_data' | 'open'
export type LifecycleAvailability = 'real' | 'simulated' | 'mixed' | 'missing'
export type LifecycleUnit = 'count' | 'qty' | 'inr' | 'pct' | 'days' | 'hours' | 'months'
export type LifecycleMainKey = 'rfq' | 'costing' | 'order' | 'procurement' | 'planning' | 'production' | 'shipment' | 'delivery'
export type LifecyclePostKey = 'invoice' | 'support' | 'warranty'
export type LifecycleStageKey = LifecycleMainKey | LifecyclePostKey
export type LifecycleLevel = 'all' | 'product' | 'order' | 'production_order' | 'serial' | 'lot'
export type LifecycleCoverage = 'full' | 'bom' | 'sales'

export interface LifecycleMissing {
  reason: string
  fields: string[]
}

export interface LifecycleKpi {
  key: string
  label: string
  value: number | null
  unit: LifecycleUnit | string
  basis: LifecycleBasis
  text: string // the value as shown ("64.2 %", "No verified data")
  sub: string | null
  target: number | null
  missing: LifecycleMissing | null
}

export type LifecycleVisual =
  | { kind: 'trend'; basis: LifecycleBasis; unit: string; points: { period: string; value: number | null }[] }
  | { kind: 'progress'; basis: LifecycleBasis; unit: string; done: number; total: number; label: string }
  | { kind: 'variance'; basis: LifecycleBasis; unit: string; actual: number; plan: number; label: string }

export interface LifecycleAlert {
  level: 'watch' | 'act'
  text: string
  rule: string
  basis: LifecycleBasis
  // 22-Dec (additive): the number that sets the status - the reason, not the head KPI - and its words (<= 6 words);
  // the Simple view's stage card shows them (null / absent from an older server)
  value?: number | null
  unit?: string | null
  short?: string | null
}

/** The URL values of a scope (also a drill target's params). */
export type LifecycleParams = Partial<Record<'product' | 'line' | 'so' | 'fy' | 'order_no' | 'serial' | 'lot' | 'stage' | 'from' | 'to', string>>

export interface LifecycleLine {
  line_id: number
  so_number: number
  fy: string | null
  order_date: string | null
  promised_date: string | null
  qty: number | null
  status: string | null
  customer_code: string | null
  customer_name: string | null
  product_code: string | null
  /** 22-Dec (search only): full = Closed (invoiced, the full chain), open = still in progress, canceled */
  progress?: 'full' | 'open' | 'canceled'
}

/** 22-Dec: an order line's stage without records of its own shows its product's history for that stage. */
export interface LifecycleFallback {
  level: 'product'
  product: string
  reason: string // why the line itself has no records here
  note: string // "This order is open (ordered 29 Oct 2026, promised 31 Oct 2026) - showing FG01484's past orders."
  line_status: string | null
  ordered: string | null
  promised: string | null
  late: boolean
  product_alert: LifecycleAlert | null
}

export interface LifecycleScopeReply {
  level: LifecycleLevel
  title: string
  product: { code: string; description: string; category: string | null } | null
  order: LifecycleLine | null
  order_no: string | null
  serial: string | null
  lot: string | null
  from: string | null
  to: string | null
  params: LifecycleParams
}

export interface LifecycleSource {
  tables: string[]
  as_of: string | null
  refreshed: { sales: string | null; plant_records: string | null; ml: string | null }
}

export interface LifecycleNode {
  key: LifecycleStageKey
  title: string
  group: 'main' | 'post_sale'
  status: LifecycleStatus
  availability: LifecycleAvailability
  status_text: string
  kpi: LifecycleKpi
  visual: LifecycleVisual | null
  alert: LifecycleAlert | null
  bases: LifecycleBasis[]
  fallback?: LifecycleFallback | null
}

export interface LifecycleEvidence {
  key: string
  label: string
  value: number | null
  unit: string
  text: string
  basis: LifecycleBasis
  stage: LifecycleStageKey
}

export interface LifecycleImpact {
  value: number | null
  unit: string
  text: string
}

export interface LifecycleTarget {
  label: string
  sub: string | null
  level: LifecycleLevel
  params: LifecycleParams
  kpi: LifecycleKpi | null
  record_id: string | null
}

export interface LifecycleSignal {
  kind: 'shortage' | 'bottleneck' | 'quality' | 'delivery' | 'commercial' | 'service'
  stage: LifecycleStageKey
  headline: string
  text: string
  basis: LifecycleBasis
  severity: 'act' | 'watch'
  impact: LifecycleImpact
  evidence: LifecycleEvidence[]
  record_ids: string[]
}

export interface LifecycleAction {
  rank: number
  stage: LifecycleStageKey
  text: string
  why: string
  basis: LifecycleBasis
  impact: LifecycleImpact
  evidence: LifecycleEvidence[]
  record_ids: string[]
  drill: LifecycleTarget | null
}

/** 23-Dec: the "Select product" list (GET /api/lifecycle/v2/pumps). */
export interface LifecyclePump { code: string; name: string }
export interface LifecyclePumpsReply { ready: boolean; error: string | null; default: string | null; pumps: LifecyclePump[] }

export interface LifecycleOverview {
  ready: boolean
  error: string | null
  scope: LifecycleScopeReply | null
  as_of: string | null
  basis_labels?: Partial<Record<LifecycleBasis, string>>
  stages: LifecycleNode[]
  summary: { have: LifecycleEvidence[]; happening: LifecycleSignal | null; next: LifecycleAction[] }
  /** 23-Dec: one product's reply without the material plan yet (full=1 waits for it) */
  partial?: boolean
  source: LifecycleSource | null
  timing_ms?: number
}

export interface LifecycleSeries {
  name: string
  basis: LifecycleBasis
  values: (number | null)[]
  dashed?: boolean
}

export type LifecycleChart =
  | { type: 'bars'; title: string; unit: string; basis: LifecycleBasis; categories: string[]; series: LifecycleSeries[]; horizontal: boolean; stacked: boolean }
  | {
    type: 'trend'; title: string; unit: string; basis: LifecycleBasis; categories: string[]; series: LifecycleSeries[]
    band: { name: string; low: (number | null)[]; high: (number | null)[] } | null
  }
  | {
    type: 'funnel'; title: string; unit: string; basis: LifecycleBasis
    steps: { key: string; label: string; value: number | null; basis: LifecycleBasis }[]
    losses: { after: string; label: string; value: number | null; basis: LifecycleBasis }[]
  }
  | {
    type: 'flow'; title: string; unit: string; basis: LifecycleBasis
    nodes: { key: string; label: string; value: number | null; basis: LifecycleBasis }[]
    links: { from: string; to: string; value: number | null; kind: 'good' | 'scrap' | 'rework' }[]
  }
  | {
    type: 'composition'; title: string; unit: string; basis: LifecycleBasis
    parts: { label: string; value: number | null; basis: LifecycleBasis }[]
    total: number | null; price: number | null; margin_pct: number | null
    // 19-Dec (from the removed Analytics cost card): the planned cost per finished unit and the actual against it
    plan_total?: number | null; vs_plan_pct?: number | null
    // 22-Dec: what the composition still misses (a short note under the chart)
    missing?: LifecycleMissing | null
  }
  | { type: 'missing'; title: string; basis: 'missing'; missing: LifecycleMissing }

export interface LifecycleStatement {
  text: string
  basis: LifecycleBasis
  record_ids: string[]
}

export interface LifecycleMl {
  key: string
  title: string
  kind: 'forecast' | 'classification' | 'estimate' | 'pattern' | 'anomaly'
  supervised: boolean
  basis: LifecycleBasis
  input_basis: 'real' | 'simulated' | 'mixed'
  run_at: string | null
  data_to: string | null
  horizon: string | null
  trained_on: string | null
  validation: { label: string; value: number | null; unit: string; text: string } | null
  headline: string
  values: LifecycleKpi[]
  caution: string
  missing: LifecycleMissing | null
}

export interface LifecycleAcross {
  stage: LifecycleStageKey
  title: string
  text: string
  basis: LifecycleBasis
  params: LifecycleParams
}

export interface LifecycleLink {
  label: string
  href: string
  page: 'graph' | 'cost' | 'maintenance' | 'ml_dashboard' | 'assistant'
  record_id: string | null
}

export interface LifecycleDrill {
  up: LifecycleTarget | null
  down: { level: LifecycleLevel; title: string; items: LifecycleTarget[]; total: number; missing: string | null } | null
  across: LifecycleAcross[]
  through: LifecycleLink[]
}

export interface LifecycleAiContext {
  page: 'lifecycle'
  title: string
  selection: Record<string, string | null | undefined>
  kpis: { label: string; text: string; basis: LifecycleBasis }[]
  chart: { title: string; basis: LifecycleBasis; points: { label: string; value: number | null }[] } | null
  statements: { have: string; see: string; next: string }
  bases: LifecycleBasis[]
  record_ids: string[]
  sources: string[]
  as_of: string | null
  rules: string[]
  actions: string[]
}

export interface LifecycleStageReply {
  ready: boolean
  error: string | null
  scope: LifecycleScopeReply | null
  as_of: string | null
  stage: {
    key: LifecycleStageKey
    title: string
    group: 'main' | 'post_sale'
    status: LifecycleStatus
    availability: LifecycleAvailability
    status_text: string
    bases: LifecycleBasis[]
    badge: LifecycleBasis
  }
  kpis: LifecycleKpi[]
  chart: LifecycleChart
  statements: { have: LifecycleStatement; see: LifecycleStatement; next: LifecycleStatement }
  ml: LifecycleMl[]
  drill: LifecycleDrill
  source: LifecycleSource | null
  ai_context: LifecycleAiContext | null
  notes: string[]
  fallback?: LifecycleFallback | null
}

export interface LifecycleDrillReply {
  ready: boolean
  error: string | null
  scope: LifecycleScopeReply | null
  stage: LifecycleStageKey
  dir: 'down' | 'up' | 'across' | 'through'
  drill: LifecycleDrill
}

export interface LifecycleSearch {
  products: { code: string; description: string; coverage: LifecycleCoverage }[]
  orders: LifecycleLine[]
  example: { kind: 'product'; value: string } | null
  error: string | null
}
