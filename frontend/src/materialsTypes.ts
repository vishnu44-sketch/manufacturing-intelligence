// 10-Dec: Material planning (/materials) - what GET /api/materials answers. The plan: product demand forecast (units
// per CALENDAR month) -> minus finished-goods stock and scheduled receipts = planned production -> component
// requirements through a multi-level bill of materials (revision by date, units checked, scrap) -> minus usable stock
// and incoming supply -> shortages -> one suggested order per month with its order-by date. The bill of materials is
// SYNTHETIC demonstration data (project assumptions, not real engineering data); the scenario changes only the demand.
// Fields marked "?" were added after the first contract: the page reads them defensively.

/** Which demand is planned: every product at its forecast, or ALL products at their lower / upper bound at once
 *  (a planning case - not an 80 % range of a component's requirement). */
export type MaterialScenario = 'expected' | 'low' | 'high'

/** 'Input missing' = a required input is not there: no order is suggested for the item. */
export type MaterialStatus = 'Input missing' | 'Shortage' | 'Order now' | 'OK'

/** 'Raw stock' | 'Purchased part' | 'Consumable' | 'Machined component' | 'Subassembly' (the server may add more). */
export type MaterialItemType = string

/** One calendar month of the plan's horizon. */
export interface MaterialMonth {
  month: string // 'Nov 2026'
  period_start: string
  period_end: string
}

/** A missing or doubtful input, as the server words it. */
export interface MaterialIssue {
  code: string // 'missing_forecast', 'stale_stock', 'product_missing_bom', 'missing_item', ...
  text: string
  severity?: 'blocking' | 'warning' | 'info'
  items?: string[]
  products?: string[]
}

/** A finished product's month: the forecast row and its range -> finished stock -> planned production. */
export interface MaterialProductMonth {
  month: string
  forecast_id: number | null
  forecast_units: number | null
  low_units: number | null // the 80 % range of this product and month
  high_units: number | null
  low_units_95?: number | null
  high_units_95?: number | null
  method?: string | null
  demand: number // the units planned in the chosen scenario
  scheduled_receipts: number
  stock_used: number
  planned_production: number
  bom_revision: string | null
}

/** A finished product of the plan. forecast_units = the demand of the chosen scenario over the plan's months. */
export interface MaterialProduct {
  product_code: string
  description: string
  family: string
  forecast_units: number
  expected_units?: number | null // the expected forecast over the plan's months (the same in every scenario)
  finished_stock?: number | null // null = unknown
  finished_stock_in_report?: boolean
  finished_reserved?: number
  finished_incoming?: number
  stock_used?: number
  planned_production?: number
  method?: string | null
  volume_class?: string | null
  is_fallback?: boolean
  model_version?: string | null
  issues?: MaterialIssue[]
  per_month?: MaterialProductMonth[]
}

/** A component's month: what the plan needs, the stock left after it and what is short (without a new order),
 *  and the order suggested for the month. */
export interface MaterialItemMonth {
  month: string
  requirement: number
  projected_stock: number
  shortage: number
  incoming?: number
  net_requirement?: number
  planned_order?: number
  stock_after_orders?: number
  make_qty?: number
}

/** One suggested order (one per month that needs one). */
export interface MaterialOrder {
  month: string
  qty: number
  need_by_date: string
  order_by_date: string
  overdue: boolean
  value_inr: number
}

/** An allowed substitute with what it could spare. The plan never switches to it by itself. */
export interface MaterialSubstitute {
  item_code: string
  description: string
  on_hand: number
  ratio?: number
  spare_qty?: number
  can_cover_qty?: number
}

/** One component of the plan. */
export interface MaterialItem {
  item_code: string
  description: string
  item_type: MaterialItemType
  uom: string
  supplier: string | null
  lead_time_days: number | null
  safety_stock: number
  on_hand: number
  incoming: number
  requirement: number
  per_month: MaterialItemMonth[]
  shortage_qty: number
  suggested_order_qty: number
  order_by_date: string | null
  need_by_date: string | null
  order_value_inr: number
  status: MaterialStatus
  synthetic: boolean // true: generated for the pilot; false: an existing stock item
  action?: 'Buy' | 'Make'
  make_qty?: number
  unit_cost_inr?: number
  reserved?: number
  usable?: number
  order_overdue?: boolean
  offset_days?: number
  blocked?: MaterialIssue[] // why no order is suggested
  orders?: MaterialOrder[]
  substitutes?: MaterialSubstitute[]
}

export interface MaterialSummary {
  products: number
  components: number
  shortages: number
  order_now: number
  purchase_value_inr: number
  overdue?: number
  blocked?: number
  forecast_units?: number
  planned_production?: number
}

/** The demand forecast behind the plan. */
export interface MaterialDemand {
  source: string
  month_definition: string
  model_version: string | null
  train_cutoff: string | null
  data_to: string | null
  run_at: string | null
  methods: { method: string; rows: number }[]
  fallback_rows: number
  forecast_products: number
  products_in_plan: number
}

/** A row of the ML step's evaluation tables, as it is (read by name). */
export type MaterialMetricRow = Record<string, string | number | null>

export interface MaterialInputs {
  ok: boolean
  issues: MaterialIssue[]
  stock: {
    as_of: string | null; from_stock_report: boolean; forecast_date: string | null
    days_older_than_forecast: number | null; stale: boolean; stale_after_days: number; age_days_today: number | null
  } | null
  finished_stock: { known: boolean; products_in_report: number; products: number; text: string } | null
}

/** GET /api/materials?scenario=... - the plan. ready false (with empty lists): a required input is missing
 *  (inputs.issues says which). */
export interface MaterialPlan {
  ready: boolean
  synthetic: boolean
  error: string | null
  scenario: MaterialScenario
  as_of: string | null // the stock date
  forecast_to: string | null
  months: MaterialMonth[]
  summary: MaterialSummary | null
  products: MaterialProduct[]
  items: MaterialItem[] // most urgent first
  scenario_label?: string
  scenario_meaning?: string
  scenario_note?: string
  today?: string
  month_definition?: string
  months_skipped?: string[]
  demand?: MaterialDemand | null
  model_performance?: { accuracy: MaterialMetricRow[]; coverage: MaterialMetricRow[] } | null
  inputs?: MaterialInputs | null
  rules?: string[]
}

/** A finished product that drives a component's requirement, with the way down the bill of materials. */
export interface MaterialUsedIn {
  product_code: string
  description: string
  qty_per_unit: number | null
  forecast_units: number
  requirement: number
  path: string[] // ['FG...', 'SA-...', 'MC-...']
  planned_production?: number
  qty_change?: string | null // '2.02 per unit from Jan 2027' when a later BOM revision changes the quantity
}

export interface MaterialBomLevel {
  parent: string
  component: string
  revision: string
  qty_per: number
  scrap_pct: number | null
  gross_qty_per: number
}

/** The recommendation of one component step by step; every step's numbers lead to the next. */
export interface MaterialDrilldown {
  demand: {
    product_code: string; description: string; method: string | null; volume_class?: string | null
    model_version: string | null; is_fallback: boolean; finished_stock: number | null; finished_reserved: number
    finished_incoming: number
    per_month: Pick<MaterialProductMonth, 'month' | 'forecast_id' | 'forecast_units' | 'low_units' | 'high_units'
      | 'demand' | 'scheduled_receipts' | 'stock_used' | 'planned_production' | 'bom_revision'>[]
  }[]
  bom: {
    product_code: string; path: string[]; levels: MaterialBomLevel[]; qty_per_unit: number | null
    qty_change: string | null; planned_production: number; requirement: number
    per_month: {
      month: string; planned_production: number; revisions: string[] | null; qty_per_unit: number | null
      gross: number; covered_by_made_stock: number; requirement: number
    }[]
  }[]
  stock: {
    as_of: string | null; on_hand: number; reserved: number; usable: number; incoming: number; safety_stock: number
    min_order_qty: number; order_multiple: number; lead_time_days: number | null; offset_days: number
  }
  netting: {
    month: string; stock_start: number; incoming: number; available: number; requirement: number
    safety_stock: number; net_requirement: number; planned_order: number; stock_end: number
    shortage_without_order: number
  }[]
  orders: MaterialOrder[]
  checks: { text: string; ok: boolean | null }[]
}

/** GET /api/materials?item=<item_code>&scenario=... - one component and the finished products it is used in. */
export interface MaterialItemDetail {
  item: MaterialItem | null
  used_in: MaterialUsedIn[]
  error: string | null
  drilldown?: MaterialDrilldown | null
  demand?: MaterialDemand | null
  as_of?: string | null
}
