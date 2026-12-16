// 16-Dec: the replies of the thread metrics API (portal/thread_metrics.py - its module text documents every key) and the
// assumptions register (portal/assumptions.py), as the Manufacturing insights page (/insights) reads them. Every
// reply has ready, synthetic, error, note and not_ready; lists may be empty; money in INR.

export interface InsightsNotReady {
  text: string
  command: string
  missing_tables: string[]
}

/** What every reply has. */
export interface InsightsBase {
  ready: boolean
  synthetic: boolean
  error: string | null
  note: string
  not_ready: InsightsNotReady | null
}

/** What every thread-metrics reply has besides (not the assumptions register). */
export interface ThreadCommon extends InsightsBase {
  sources: Record<string, boolean> | null
  missing_optional: string[]
  cost_version: string | null
  cost_version_parts: Record<string, string | null> | null
  as_of: string | null
}

/** 'synthetic' | 'real' | 'real + synthetic' */
export type RealOrSynthetic = string

/** One formula: how a number is worked out. */
export interface ThreadDefinition {
  key?: string
  label: string
  unit: string
  formula: string
  source_tables: string[]
  refresh_point: string
  real_or_synthetic: RealOrSynthetic
}

// ------------------------------------------------------------------------------------------ GET /api/thread/metrics

export type MetricSection = 'supply' | 'production' | 'quality' | 'delivery' | 'cost' | string

export type BreakdownRow = Record<string, string | number | boolean | null | string[]>

export interface ThreadMetric {
  key: string
  label: string
  section: MetricSection
  value: number | null
  unit: string
  values: Record<string, number | string | null>
  formula: string
  source_tables: string[]
  refresh_point: string
  real_or_synthetic: RealOrSynthetic
  note: string | null
  breakdown: BreakdownRow[]
}

export interface ThreadMetrics extends ThreadCommon {
  filters: { product: string | null; from: string | null; to: string | null } | null
  metrics: ThreadMetric[]
}

// --------------------------------------------------------------------------------------------- GET /api/thread/cost

export interface CostElement {
  key: string
  label: string
  planned_inr: number | null
  actual_inr: number | null
  variance_inr: number | null
  variance_pct: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
  note: string | null
}

export interface CostTotals {
  planned_inr: number | null
  actual_inr: number | null
  variance_inr: number | null
  variance_pct: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
  freight_per_unit_inr: number | null
  actual_with_freight_per_unit_inr: number | null
}

export interface CostCalibration {
  factor: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
  calibrated_planned_per_unit_inr: number | null
  calibrated_actual_per_unit_inr: number | null
  stored_simulated_cost_per_unit_inr: number | null
  stored_calibrated_cost_per_unit_inr: number | null
  target_share: number | null
  calibrated_on: string | null
  note: string | null
}

export interface CostFreight {
  known: boolean
  per_unit_inr: number | null
  total_inr: number | null
  units_allocated: number | null
  units_with_freight: number | null
  invoice_lines: number | null
  coverage_pct: number | null
  note: string | null
}

export interface CostPerOrder {
  order_no: string
  order_date: string | null
  good_qty: number | null
  planned_inr: number | null
  actual_inr: number | null
  variance_inr: number | null
  variance_pct: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
}

export interface CostTreeRow {
  order_no: string
  order_level: string
  item_code: string
  parent_order_no: string | null
  good_qty: number | null
  scrap_qty: number | null
  rework_qty: number | null
  planned_material_inr: number | null
  actual_material_inr: number | null
  planned_operation_inr: number | null
  actual_operation_inr: number | null
}

export interface CostSerial {
  serial_no: string
  order_no: string
  status: string | null
  released_at: string | null
  own_lots: { lot_no: string; item_code: string; qty: number | null; actual_inr: number | null; order_average_inr: number | null; difference_inr: number | null }[]
  note: string | null
  invoice_line_id?: number | null
  shipment_no?: string | null
}

export interface CostProduct {
  product_code: string
  description: string | null
  orders: number | null
  units: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
  variance_pct: number | null
  calibration_factor: number | null
}

export type LotMatchStatus = 'matched' | 'matched_explained' | 'no_purchase_order' | 'no_receipt' | 'no_invoice' | 'mismatch'

export interface LotMatchRow {
  lot_no: string
  item_code: string
  supplier_id: string | null
  supply_policy: string | null
  po_no: string | null
  po_line_no: number | null
  ordered_qty: number | null
  delivered_qty: number | null
  accepted_qty: number | null
  lot_qty: number | null
  billed_qty: number | null
  material_invoice_inr: number | null
  service_invoice_inr: number | null
  osp_no: string | null
  invoices: string[]
  status: LotMatchStatus | string
  note: string | null
}

export interface UsageOrderRow {
  order_no: string
  order_level: string
  item_code: string
  lines: number
  lines_over: number
  lines_under: number
  required_qty: number | null
  issued_qty: number | null
}

export interface UsageLineRow {
  order_no: string
  line_no: number
  component_item_code: string
  role: string | null
  uom: string | null
  required_qty: number | null
  issued_qty: number | null
  assembly_loss_qty: number | null
  rework_qty: number | null
  variance_qty: number | null
  variance_pct: number | null
  status: 'as_required' | 'over' | 'under' | string
}

export interface CostReconciliation {
  lots: null | {
    checked: boolean
    total: number
    matched: number
    explained: number
    problems: number
    shown: number
    rows: LotMatchRow[]
    note?: string | null
  }
  material_usage: null | {
    checked: boolean
    orders: number
    lines: number
    lines_over: number
    lines_under: number
    shown: number
    orders_rows: UsageOrderRow[]
    lines_rows?: UsageLineRow[]
    note?: string | null
  }
}

export interface ThreadCost extends ThreadCommon {
  request: { product: string | null; order: string | null; serial: string | null } | null
  scope: 'all' | 'product' | 'order' | 'serial' | null
  product_code: string | null
  description: string | null
  item_code: string | null
  orders: number | null
  units: number | null
  elements: CostElement[]
  totals: CostTotals | null
  calibration: CostCalibration | null
  freight: CostFreight | null
  per_order: CostPerOrder[]
  per_order_total: number
  tree: CostTreeRow[]
  serial: CostSerial | null
  products: CostProduct[]
  reconciliation: CostReconciliation | null
  notes: string[]
  definitions: Record<string, ThreadDefinition>
}

// --------------------------------------------------------------------------------------- GET /api/thread/make-or-buy

export interface MobInHouse {
  material_per_piece_inr: number | null
  operation_per_piece_inr: number | null
  cost_per_piece_inr: number | null
  elements_per_piece: Record<string, number | null>
  scrap_pct: number | null
  rework_pct: number | null
  lead_time_route_days: number | null
  lead_time_actual_days: number | null
  cnc_hours_per_month: number | null
  cnc_share_pct: number | null
  cnc_peak_utilisation_pct: number | null
}

export interface MobBuy {
  assumption: boolean
  label: string
  supplier_id: string | null
  supplier_name: string | null
  quote_factor: number | null
  quote_per_piece_inr: number | null
  freight_per_piece_inr: number | null
  incoming_inspection_per_piece_inr: number | null
  total_per_piece_inr: number | null
  lead_time_days: number | null
  incoming_rejection_pct: number | null
  rejection_basis: string | null
}

export interface MobItem {
  item_code: string
  description: string | null
  role: string | null
  raw_item_code: string | null
  products: string[]
  orders: number | null
  good_qty: number | null
  started_qty: number | null
  annual_good_qty: number | null
  in_house: MobInHouse
  buy: MobBuy
  comparison: {
    cost_difference_per_piece_inr: number | null
    cost_difference_pct: number | null
    annual_cost_difference_inr: number | null
    lead_time_difference_days: number | null
    quality: string | null
    capacity: string | null
  }
  recommendation: { decision: string; text: string; reasons: string[] }
}

export interface MobCapacity {
  work_centres: {
    work_centre_code: string
    months: number
    avg_utilisation_pct: number | null
    max_utilisation_pct: number | null
    avg_actual_utilisation_pct: number | null
    max_actual_utilisation_pct: number | null
  }[]
  peak_utilisation_pct: number | null
  window: { from: string | null; to: string | null } | null
  note?: string | null
}

export interface ThreadMakeOrBuy extends ThreadCommon {
  request: { item: string | null; product: string | null } | null
  assumptions: { key: string; statement: string; value: string }[]
  assumption_note?: string
  capacity: MobCapacity | null
  total: number
  shown: number
  truncated: boolean
  items: MobItem[]
  definitions?: Record<string, ThreadDefinition>
}

// ------------------------------------------------------------------------------------- GET /api/thread/assumptions

export interface Assumption {
  assumption_id: string
  area: string
  statement: string
  source: string
  approval_status: string
  module: string
  recorded_at: string | null
}

export interface AssumptionsRegister extends InsightsBase {
  filters: { area: string; status: string; q: string } | null
  recorded_at: string | null
  total: number
  shown: number
  assumptions: Assumption[]
  areas: { area: string; count: number }[]
  statuses: { status: string; count: number }[]
  modules: { module: string; count: number }[]
  allowed_statuses: string[]
}
