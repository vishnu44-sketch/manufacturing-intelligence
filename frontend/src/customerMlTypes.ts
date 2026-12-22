// 22-Dec: the shapes of the Product Lifecycle page's customer ML popups - /api/lifecycle/v2/ml/<model>
// (portal/lifecycle_customers_ml.py, its module text is the contract): customer segments, future buyers (the time
// series forecast + each customer's repeat interval) and the market basket (cross-sell rules -> customers to offer).
// Every KPI and chart carries its basis (Real / Predicted / Estimated / Missing badge on this page).
import type { LifecycleBasis, LifecycleKpi, LifecycleScopeReply } from './lifecycleTypes'

export type CustomerMlModel = 'segments' | 'buyers' | 'basket'
export type CustomerMlLevel = 'overview' | 'segment' | 'item' | 'rule' | 'customer'

/** The popup's own query values (a drill target): segment / item / rule / customer. */
export type CustomerMlParams = Partial<Record<'segment' | 'item' | 'rule' | 'customer', string>>

export interface CustomerMlSeries { name: string; basis: LifecycleBasis; values: (number | null)[]; dashed?: boolean }

interface ChartBase { key: string; title: string; unit: string; basis: LifecycleBasis; note?: string }

export type CustomerMlChart =
  | (ChartBase & { type: 'bars'; categories: string[]; series: CustomerMlSeries[]; horizontal: boolean; targets: (CustomerMlParams | null)[] })
  | (ChartBase & { type: 'trend'; categories: string[]; series: CustomerMlSeries[]; band: { low: (number | null)[]; high: (number | null)[] } | null })
  | (ChartBase & {
    type: 'scatter'; x: { label: string; unit: string }; y: { label: string; unit: string }
    points: { x: number | null; y: number | null; size: number | null; label: string; group: string; params: CustomerMlParams | null }[]
  })
  | (ChartBase & {
    type: 'heatmap'; rows: string[]; cols: string[]; row_targets: CustomerMlParams[]; col_targets: CustomerMlParams[]
    cells: [number, number, number][]
  })
  | (ChartBase & {
    type: 'network'; nodes: { id: string; label: string; rules: number }[]
    links: { source: string; target: string; lift: number | null; confidence: number | null; params: CustomerMlParams }[]
  })

export interface CustomerMlRow {
  key: string
  label: string
  sub: string
  kpi: LifecycleKpi | null
  params: CustomerMlParams | null
  badges: string[]
}

export interface CustomerMlAcross {
  label: string
  params: CustomerMlParams
  model?: CustomerMlModel
  kpi: LifecycleKpi | null
  current: boolean
}

export interface CustomerMlReply {
  ready: boolean
  error?: string | null
  model: CustomerMlModel
  scope: LifecycleScopeReply | null
  as_of?: string | null
  basis_labels?: Partial<Record<LifecycleBasis, string>>
  view: { level: CustomerMlLevel; key: string | null; title: string; crumbs: { label: string; params: CustomerMlParams }[] } | null
  run?: { run_at: string | null; data_to: string | null; validation: string | null; method: string } | null
  kpis: LifecycleKpi[]
  charts: CustomerMlChart[]
  items: { title: string; kind: string; total: number; rows: CustomerMlRow[] } | null
  across: CustomerMlAcross[]
  through: { label: string; href: string; page: string }[]
  notes?: string[]
  missing?: string[]
  focus?: { label: string; params: CustomerMlParams } | null
  customer?: { code: string; name: string; id: number; place: string; segment: string | null } | null
  source?: { tables: string[] }
}
