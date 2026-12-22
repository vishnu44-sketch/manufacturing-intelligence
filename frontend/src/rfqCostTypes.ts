// 22-Dec: the shapes of /api/lifecycle/v2/rfq-cost (portal/lifecycle_rfq_cost.py) - the RFQ stage's cost estimate popup:
// the RFQs of a Lifecycle scope costed from the STEP files of their products' parts with the Cost Estimator's rule (the
// same numbers as the Cost Estimator page) and its STEP-based ML model. Every KPI / chart carries its basis (this page's
// 19-Dec exception); a product without a STEP part is "Data unavailable" with the reason, never 0.
import type { LifecycleBasis, LifecycleKpi, LifecycleParams, LifecycleScopeReply, LifecycleStageKey } from './lifecycleTypes'

export type RfqCostLevel = 'scope' | 'rfq' | 'rfq_line'
export type RfqStatus = 'Won' | 'Lost' | 'Open' | 'No quote'

export interface RfqCostSeries {
  name: string
  basis: LifecycleBasis
  values: (number | null)[]
}

export type RfqCostChart =
  | {
    key: string; type: 'bars'; title: string; unit: string; basis: LifecycleBasis | 'mixed'; categories: string[]
    series: RfqCostSeries[]; stacked: boolean; horizontal: boolean; keys: string[]
  }
  | {
    key: string; type: 'donut'; title: string; unit: string; basis: LifecycleBasis
    slices: { label: string; value: number; basis: LifecycleBasis }[]; total: number | null
  }

export interface RfqCustomer {
  id: number | null
  code: string | null
  name: string | null
}

export interface RfqCostPartMl {
  label: string
  machining_per_part: number | null
  mae_inr_per_part: number | null
  low: number | null
  high: number | null
  note: string
}

export interface RfqCostPart {
  code: string
  description: string
  drawing_no: string
  revision: string
  step_file: string | null
  material_grade: string
  route: string
  qty_per_unit: number
  batch: number
  per_part: number | null
  batch_total: number | null
  material: number | null
  machining: number | null
  heads: { label: string; value: number | null }[]
  missing: string[]
  ml: RfqCostPartMl | null
}

export interface RfqCostEstimate {
  ok: boolean
  basis: LifecycleBasis
  unavailable: string | null
  total: number | null
  per_unit: number | null
  material: number | null
  machining: number | null
  heads: { label: string; value: number }[]
  parts: RfqCostPart[]
  ml: { basis: 'predicted'; machining: number | null; low: number | null; high: number | null; total: number | null } | null
}

export interface RfqCostLine {
  line_no: number
  product_code: string
  description: string
  qty: number
  quoted_unit_price: number | null
  quoted_value: number | null
  assumed_unit_cost: number | null
  estimate: RfqCostEstimate
}

export interface RfqCostItem {
  rfq_no: string
  enquiry_date: string | null
  status: RfqStatus | string
  customer: RfqCustomer
  lines: number
  products: string[]
  qty: number
  quoted_value: number | null
  estimate: number | null
  covered_lines: number
  basis: LifecycleBasis
  unavailable: string | null
}

export interface RfqCostRfq {
  rfq_no: string
  enquiry_date: string | null
  quote_no: string | null
  quote_date: string | null
  status: string
  lost_reason: string | null
  decision_date: string | null
  so_number: number | null
  customer: RfqCustomer
  lines: RfqCostLine[]
}

export interface RfqCostReply {
  ready: boolean
  error: string | null
  level: RfqCostLevel
  scope: LifecycleScopeReply | null
  as_of: string | null
  status: RfqStatus | null
  basis_labels?: Partial<Record<LifecycleBasis, string>>
  model: { label: string; trained_at: string | null; mae_inr_per_part: number | null; mae_pct: number | null; retrain_needed: boolean; basis: 'predicted' } | null
  kpis: LifecycleKpi[]
  charts: RfqCostChart[]
  rfqs: RfqCostItem[]
  rfq: RfqCostRfq | null
  line: RfqCostLine | null
  unavailable: { reason: string; lines: number; products: number; line_no?: number; product_code?: string }[]
  drill: {
    up: { label: string; params: LifecycleParams & { rfq?: string } } | null
    across: { label: string; sub: string; stage: LifecycleStageKey | null; params: LifecycleParams }[]
    through: { label: string; href: string; page: string; record_id: string | null }[]
  }
  notes: string[]
  source: { tables: string[]; as_of: string | null } | null
}
