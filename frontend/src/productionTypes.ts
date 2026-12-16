// 14-Dec: the Production page (/production) - what GET /api/production/... answers (portal/production.py). The
// production records are SIMULATED for the pilot (two trochoid pumps): orders, routes, operations, material lots and
// issues, inspections, non-conformances and receipts. Only each finished-product order's quantity and date are real
// (a finished-goods receipt line 'SI' of the stock ledger). The real-data check of the material view is marked real.
// Amounts are INR; percentages are already percents (12.5 = 12.5 %); dates 'YYYY-MM-DD', stamps 'YYYY-MM-DDTHH:MM:SS'.
import type { RegistryTargetDocument, RegistryTargetKind } from './registryTypes'

export type ProductionLevel = 'finished' | 'subassembly' | 'machined'

export interface ProductionFilters {
  product: string
  from: string | null
  to: string | null
  level: ProductionLevel | ''
}

/** ready false: the sim_ tables are missing - the command that makes them. */
export interface ProductionNotReady {
  text: string
  command: string
  bom_command?: string | null
  missing_tables: string[]
}

/** What every reply has. error: MySQL down (with a 503) or a part that cannot be read. */
export interface ProductionBase {
  ready: boolean
  synthetic: boolean
  error: string | null
  simulated_note: string
  filters?: ProductionFilters
  not_ready: ProductionNotReady | null
}

export interface ProductionLevelRow {
  level: ProductionLevel
  label: string
  orders: number
  planned_qty: number
  started_qty: number
  good_qty: number
  scrap_qty: number
  rework_qty: number
  scrap_pct: number | null
  yield_pct: number | null
  first_pass_yield_pct: number | null
}

export interface ProductionCheck {
  key: string
  label: string
  ok: boolean
  checked: number
  problems: number
  detail: string
}

export interface ProductionTiles {
  orders: number
  finished_orders: number
  finished_units: number
  first_order_date: string | null
  last_order_date: string | null
  scrap_qty: number
  rework_qty: number
  scrap_pct: number | null
  material_lots_used: number
  planned_material_inr: number
  actual_material_inr: number
  material_variance_inr: number
  material_variance_pct: number | null
  planned_operation_inr: number
  actual_operation_inr: number
  operation_variance_pct: number | null
  scrap_material_inr: number
  inspection_results: number
  first_pass_acceptance_pct: number | null
  ncs: number
  open_ncs: number
  wip_orders: number
}

export interface ProductionChoices {
  products: { product_code: string; description: string; orders: number; units: number }[]
  levels: { level: ProductionLevel; label: string }[]
  date_from: string | null
  date_to: string | null
}

export interface ProductionOverview extends ProductionBase {
  choices?: ProductionChoices
  stock_date?: string | null
  tiles?: ProductionTiles
  levels?: ProductionLevelRow[]
  checks?: ProductionCheck[]
  machines?: { machine_id: string; operations: number }[]
  wip_note?: string | null
}

// ---------------------------------------------------------------- material variance

export interface RealCheckMonth {
  month: string // 'May 2024'
  month_start: string
  raw_material_issue_inr: number
  consumables_issue_inr: number
  other_issue_inr: number
  issue_inr: number
  receipt_inr: number
  receipt_qty: number
  issue_lines: number
  receipt_lines: number
  issue_to_receipt_pct: number | null
}

/** REAL data (fact_stock_ledger): MR issues against SI receipts per month - shown apart from the simulated records. */
export interface RealCheck {
  real: true
  note: string
  months: RealCheckMonth[]
  totals: {
    raw_material_issue_inr: number
    consumables_issue_inr: number
    issue_inr: number
    receipt_inr: number
    issue_to_receipt_pct: number | null
  } | null
  error?: string | null
}

export interface VarianceTotals {
  orders: number
  planned_inr: number
  actual_inr: number
  variance_inr: number
  variance_pct: number | null
  quantity_variance_inr: number
  price_variance_inr: number
}

export interface ComponentVariance {
  product_code: string
  level: ProductionLevel
  item_code: string
  item_description: string
  line_no: number
  component_code: string
  component_description: string
  role: string | null
  uom: string
  gross_qty_per: number
  scrap_pct_planned: number | null
  std_price_inr: number | null
  orders: number
  good_output: number
  planned_qty: number
  issued_qty: number
  substitute_qty: number
  issued_by_reason: Record<string, number>
  variance_qty: number
  variance_pct: number | null
  planned_inr: number
  actual_inr: number
  variance_inr: number
  quantity_variance_inr: number
  price_variance_inr: number
}

export interface OrderVariance {
  order_no: string
  level: ProductionLevel
  item_code: string
  product_code: string
  order_date: string
  good_qty: number
  planned_inr: number
  actual_inr: number
  variance_inr: number
  variance_pct: number | null
  quantity_variance_inr: number
  price_variance_inr: number
}

export interface ProductionMaterial extends ProductionBase {
  definition?: string
  real_check?: RealCheck | null
  totals?: VarianceTotals
  components?: ComponentVariance[]
  orders?: OrderVariance[]
}

// ---------------------------------------------------------------- yield & scrap

export interface DefectReason {
  defect_code: string
  description: string
  disposition: string
  qty: number
  ncs: number
  orders: number
}

export interface OperationRow {
  product_code: string
  level: ProductionLevel
  item_code: string
  item_description: string
  routing_id: string
  op_no: number
  description: string
  work_centre_code: string
  planned_scrap_pct: number | null
  orders: number
}

export interface OperationYield extends OperationRow {
  input_qty: number
  good_qty: number
  scrap_qty: number
  rework_qty: number
  scrap_pct: number | null
  rework_pct: number | null
  first_pass_yield_pct: number | null
  top_reasons: DefectReason[]
}

export interface ItemYield extends ProductionLevelRow {
  product_code: string
  item_code: string
  item_description: string
}

export interface ProductionYield extends ProductionBase {
  definition?: string
  by_operation?: OperationYield[]
  by_item?: ItemYield[]
  levels?: ProductionLevelRow[]
  reasons?: DefectReason[]
}

// ---------------------------------------------------------------- production time

export interface OperationTime extends OperationRow {
  operations: number
  planned_setup_min: number
  actual_setup_min: number
  planned_run_min: number
  actual_run_min: number
  downtime_min: number
  planned_min: number
  actual_min: number
  variance_min: number
  variance_pct: number | null
  efficiency_pct: number | null
}

export interface SlowRun {
  log_id: string
  order_no: string
  item_code: string
  product_code: string
  op_no: number
  description: string
  work_centre_code: string
  machine_id: string | null
  run_end: string
  planned_min: number
  actual_min: number
  ratio: number | null
  downtime_min: number
  downtime_reason: string | null
}

export interface WorkCentreTime {
  work_centre_code: string
  name: string
  kind: string
  machine_id: string | null
  hourly_rate_inr: number | null
  operations: number
  planned_hours: number
  actual_hours: number
  downtime_hours: number
  efficiency_pct: number | null
}

export interface LeadTime {
  level: ProductionLevel
  label: string
  orders: number
  planned_avg_hours: number | null
  actual_avg_hours: number | null
  actual_max_hours: number | null
}

export interface WipOrder {
  order_no: string
  item_code: string
  status: string
  released_at: string
  age_days: number | null
}

export interface ProductionTime extends ProductionBase {
  definition?: string
  by_operation?: OperationTime[]
  slowest_operations?: OperationTime[]
  slowest_runs?: SlowRun[]
  work_centres?: WorkCentreTime[]
  lead_times?: LeadTime[]
  wip?: { orders: WipOrder[]; note: string | null }
}

// ---------------------------------------------------------------- quality

export interface CharacteristicQuality {
  plan_id: string
  item_code: string
  item_description: string
  product_codes: string[]
  op_no: number
  op_description: string
  characteristic: string
  unit: string
  nominal: number | null
  lower_limit: number | null
  upper_limit: number | null
  sampling: string
  sample_size: number | null
  orders: number
  measured: number
  passed: number
  failed: number
  first_pass_pct: number | null
  retests: number
  retest_passed: number
  min_value: number | null
  max_value: number | null
}

export interface OperationQuality {
  item_code: string
  item_description: string
  op_no: number
  op_description: string
  characteristics: number
  measured: number
  passed: number
  failed: number
  first_pass_pct: number | null
}

export interface DefectCode {
  defect_code: string
  description: string
  dispositions: string[]
  ncs: number
  qty: number
  orders: number
  items: string[]
  ops: number[]
  open: number
  recurring: boolean
  first_detected: string | null
  last_detected: string | null
}

export interface OpenNc {
  nc_no: string
  order_no: string
  item_code: string
  product_code: string
  op_no: number
  lot_no: string | null
  defect_code: string
  defect_description: string
  qty_affected: number
  disposition: string
  detected_at: string
  days_open: number | null
}

export interface ProductionQuality extends ProductionBase {
  definition?: string
  stock_date?: string | null
  totals?: {
    results: number
    first_tests: number
    first_passed: number
    first_pass_pct: number | null
    failed: number
    ncs: number
    open_ncs: number
    recurring_codes: number
  }
  by_characteristic?: CharacteristicQuality[]
  by_operation?: OperationQuality[]
  defects?: DefectCode[]
  open_ncs?: OpenNc[]
}

// ---------------------------------------------------------------- cost variance

export interface OrderCost {
  order_no: string
  level: ProductionLevel
  item_code: string
  product_code: string
  order_date: string
  good_qty: number
  planned_material_inr: number
  actual_material_inr: number
  material_variance_inr: number
  quantity_variance_inr: number
  price_variance_inr: number
  planned_operation_inr: number
  actual_operation_inr: number
  operation_variance_inr: number
  scrap_material_inr: number
  planned_total_inr: number
  actual_total_inr: number
  variance_inr: number
  variance_pct: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
}

export interface UnitCost {
  product_code: string
  description: string
  orders: number
  units: number
  planned_material_per_unit_inr: number | null
  actual_material_per_unit_inr: number | null
  planned_operation_per_unit_inr: number | null
  actual_operation_per_unit_inr: number | null
  scrap_material_per_unit_inr: number | null
  planned_per_unit_inr: number | null
  actual_per_unit_inr: number | null
  variance_pct: number | null
}

export interface ProductionCost extends ProductionBase {
  definition?: string
  totals?: {
    orders: number
    planned_material_inr: number
    actual_material_inr: number
    quantity_variance_inr: number
    price_variance_inr: number
    material_variance_inr: number
    planned_operation_inr: number
    actual_operation_inr: number
    operation_variance_inr: number
    scrap_material_inr: number
    planned_total_inr: number
    actual_total_inr: number
    variance_inr: number
    variance_pct: number | null
  }
  orders?: OrderCost[]
  per_unit?: UnitCost[]
}

// ---------------------------------------------------------------- lots and traceability

export type LotKind = 'finished' | 'material'

export interface FinishedLotChoice {
  lot_no: string
  order_no: string
  item_code: string
  description: string
  qty: number
  received_at: string
  receipt_doc_no: string
}

export interface MaterialLotChoice {
  lot_no: string
  item_code: string
  description: string
  supplier_id: string | null
  supplier_name: string | null
  qty: number
  received_at: string
  used_in_orders: number
}

export interface ProductionLots extends ProductionBase {
  finished_lots?: FinishedLotChoice[]
  material_lots?: MaterialLotChoice[]
  truncated?: boolean
}

export interface TraceOperation {
  log_id: string
  op_no: number
  description: string
  work_centre_code: string
  work_centre_name: string | null
  machine_id: string | null
  operator_code: string | null
  setup_start: string
  run_start: string
  run_end: string
  planned_setup_min: number
  actual_setup_min: number
  planned_run_min: number
  actual_run_min: number
  downtime_min: number
  planned_min: number
  actual_min: number
  variance_min: number
  variance_pct: number | null
  efficiency_pct: number | null
  downtime_reason: string | null
  input_qty: number
  good_qty: number
  scrap_qty: number
  rework_qty: number
  scrap_reason: string | null
  work_instruction_doc: string | null
}

export interface TraceMaterial {
  issue_id: string
  item_code: string
  description: string
  lot_no: string
  lot_kind: string | null
  qty: number
  uom: string
  reason: string
  substitute_used: boolean
  nc_no: string | null
  op_no: number
  issued_at: string
  unit_cost_inr: number
  cost_inr: number
  supplier_id: string | null
  supplier_name: string | null
  supplier_batch: string | null
  lot_received_at: string | null
  certificate_doc: string | null
  source_order_no: string | null
}

export interface TraceInspection {
  plan_id: string
  op_no: number
  characteristic: string
  unit: string
  lower_limit: number | null
  upper_limit: number | null
  sampling: string
  measured: number
  passed: number
  failed: number
  retests: number
  retest_passed: number
  min_value: number | null
  max_value: number | null
  measured_at: string | null
}

export interface TraceNc {
  nc_no: string
  order_no: string
  op_no: number
  item_code: string
  lot_no: string | null
  defect_code: string
  defect_description: string
  qty_affected: number
  disposition: string
  status: string
  detected_at: string
  closed_at: string | null
}

export interface TraceOrder {
  order_no: string
  level: ProductionLevel
  level_label: string
  item_code: string
  description: string
  parent_order_no: string | null
  top_order_no: string
  status: string
  planned_qty: number
  started_qty: number
  good_qty: number
  scrap_qty: number
  rework_qty: number
  order_date: string
  released_at: string
  planned_start: string
  planned_finish: string
  actual_start: string
  actual_finish: string
  source_document_no: string | null
  source_doc_row: number | null
  bom: {
    bom_id: string
    revision: string
    effective_from: string | null
    effective_to: string | null
    status: string | null
    later_revisions: { bom_id: string; revision: string; effective_from: string | null; status: string | null; change_note: string | null }[]
  } | null
  route: { routing_id: string; revision: string; effective_from: string | null; status: string | null; description: string | null } | null
  costs: {
    planned_material_inr: number
    actual_material_inr: number
    planned_operation_inr: number
    actual_operation_inr: number
    scrap_material_inr: number
  }
  receipt: {
    finished_lot_no: string
    qty_received: number
    received_at: string
    receipt_doc_no: string
    receipt_doc_row: number
    warehouse_code: string
    unit_material_cost_inr: number
  } | null
  operations: TraceOperation[]
  materials: TraceMaterial[]
  inspections: TraceInspection[]
  ncs: TraceNc[]
  children: TraceOrder[]
}

/** The lot traced: a finished / made lot (forwards: its order tree) or a supplier lot (backwards: where used). */
export interface TraceLot {
  lot_no: string
  kind: 'finished' | 'made' | 'material'
  order_no?: string
  item_code: string
  description: string
  level?: ProductionLevel
  qty?: number
  received_at?: string
  receipt_doc_no?: string
  receipt_doc_row?: number
  warehouse_code?: string
  real_anchor?: boolean // the receipt is a real SI line (a finished product)
  lot_kind?: string
  uom?: string
  supplier_id?: string | null
  supplier_name?: string | null
  supplier_batch?: string | null
  source_order_no?: string | null
  received_qty?: number
  unit_price_inr?: number
  certificate_doc?: string | null
  material?: Partial<TraceLot> | null
}

export interface WhereUsed {
  issue_id: string
  order_no: string
  level: ProductionLevel
  item_code: string
  qty: number
  uom: string
  reason: string
  op_no: number
  issued_at: string
  chain: { order_no: string; level: ProductionLevel; item_code: string; finished_lot_no: string | null }[]
  product_code: string
  product_description: string
  top_order_no: string
  finished_lot_no: string | null
  finished_received_at: string | null
  finished_qty: number | null
}

export interface TraceDocuments {
  kind: RegistryTargetKind
  key: string
  op_no: number | null
  documents: RegistryTargetDocument[]
}

export interface ProductionTrace extends ProductionBase {
  lot?: TraceLot | null
  direction?: 'forwards' | 'backwards'
  tree?: TraceOrder | null
  where_used?: WhereUsed[]
  lot_ncs?: TraceNc[]
  documents?: TraceDocuments[]
  documents_problem?: string | null
  affected?: AffectedCounts | null // 15-Dec: a material lot - the finished pumps it reached (details: /affected)
}

// ------------------------------------------------------------------------------------------------ 15-Dec
// GET /api/production/order, /serials, /serial, /affected (portal/production.py, section 12 of the design).

/** An order in short: the parent / child orders, the order of a pump and of its pump head. */
export interface OrderBrief {
  order_no: string
  level: ProductionLevel
  level_label: string
  item_code: string
  description: string
  status: string
  planned_qty: number
  good_qty: number
  scrap_qty: number
  finished_lot_no: string | null
  received_at: string | null
}

export interface OrderHeader extends OrderBrief {
  product_code: string
  parent_order_no: string | null
  top_order_no: string
  started_qty: number
  rework_qty: number
  order_date: string | null
  released_at: string | null
  actual_start: string | null
  actual_finish: string | null
  routing_id: string | null
  source_document_no: string | null // the real SI receipt (finished-product orders)
  source_doc_row: number | null
  actual_material_inr: number | null
}

export interface BomRevision {
  bom_id: string
  revision: string | null
  effective_from: string | null
  effective_to: string | null
  status: string | null
  approval_status: string | null
  approved_by: string | null
  approved_at: string | null
  change_no: string | null
  change_note: string | null
}

/** The revision the order was released with (its lines were copied: frozen). */
export interface OrderBomUsed extends BomRevision {
  used_by_this_order: true
  approved_for_production: boolean
  frozen_at: string | null
}

/** Another MBOM revision of the item: never used by this order (note says why). */
export interface OrderBomOther extends BomRevision {
  relation: 'proposed' | 'later' | 'earlier' | 'other'
  used_by_this_order: false
  note: string
}

/** One frozen requirement line against what was issued on it. */
export interface OrderRequirement {
  line_no: number
  component_item_code: string
  description: string
  role: string | null
  uom: string | null
  op_no: number | null
  qty_per: number | null
  scrap_pct: number | null
  gross_qty_per: number | null
  planned_qty: number
  required_qty: number
  frozen_at: string | null
  substitute_allowed: boolean
  substitute_item_code: string | null
  substitute_ratio: number | null
  issued_qty: number
  issued_by_reason: Record<string, number>
  substitute_issued_qty: number
  variance_qty: number
  variance_pct: number | null
  issued_cost_inr: number
  issues: number
  lots: string[]
  deviation_nos: string[]
}

export interface UnplannedIssue {
  issue_id: string
  bom_line_no: number
  item_code: string
  lot_no: string
  qty: number
  reason: string
}

export interface Deviation {
  deviation_no: string
  order_no: string
  kind: string
  item_code: string
  bom_line_no: number | null
  lot_no: string | null
  nc_no: string | null
  reason: string | null
  status: string
  requested_at: string | null
  approved_by: string | null
  approved_at: string | null
  on_this_pump?: boolean
}

export interface SerialCounts {
  total: number
  released: number
  held: number
  scrapped: number
}

export interface ProductionOrderBom extends ProductionBase {
  definition?: string
  order?: OrderHeader | null
  bom?: OrderBomUsed | null
  other_revisions?: OrderBomOther[]
  requirements?: OrderRequirement[]
  unplanned_issues?: UnplannedIssue[]
  totals?: {
    lines: number
    issued_lines: number
    over_lines: number
    under_lines: number
    substitute_lines: number
    issued_cost_inr: number
  } | null
  deviations?: Deviation[]
  ncs?: TraceNc[]
  parent?: OrderBrief | null
  children?: OrderBrief[]
  serials?: SerialCounts | null // finished-product orders only
}

export type SerialStatusKey = 'released' | 'held' | 'scrapped'

export interface SerialRow {
  serial_no: string
  order_no: string
  finished_lot_no: string
  item_code: string
  description: string
  unit_no: number
  status: string // Released | Held | Scrapped
  assembled_at: string | null
  released_at: string | null
  location_code: string | null
  nc_no: string | null
  checks_passed: boolean
  test_report_doc: string | null
  test_report_in_registry: boolean | null // null: no test report needed, or the registry not readable
}

export interface ProductionSerials extends ProductionBase {
  query?: { product: string; order: string; status: string; q: string }
  statuses?: { status: SerialStatusKey; label: string }[]
  serials?: SerialRow[]
  total?: number
  shown?: number
  truncated?: boolean
  limit?: number
  counts?: Record<SerialStatusKey, number> | null
  documents_problem?: string | null
}

export interface SerialInfo {
  serial_no: string
  order_no: string
  finished_lot_no: string
  item_code: string
  description: string
  unit_no: number
  status: string
  assembled_at: string | null
  released_at: string | null
  scrap_op_no: number | null
  nc_no: string | null
  release_note: string | null
  location_code: string | null
  test_report_doc: string | null
  required_documents: string[]
  pump_head_lot_no: string | null
  motor_serial: string | null
}

/** The release gate: the record's checks AND the required documents in the registry. */
export interface SerialRelease {
  generator_status: string
  release_note: string | null
  released_at: string | null
  location_code: string | null
  checks_ok: boolean
  documents_ok: boolean | null // null: the registry could not be read
  documents_required: number
  documents_present: number | null
  documents_missing: string[]
  releasable: boolean
  agrees_with_generator: boolean
  reasons: string[]
}

export interface ReleaseCheck {
  key: string
  label: string
  level: string
  value: string | null
  ok: boolean
}

export interface RequiredDocument {
  doc_no: string
  kind: string | null
  present: boolean
  status: string // approved | not approved | missing
  document_id: number | null
  title: string | null
  approved_version_no: number | null
  effective_from: string | null
  download_url: string | null
}

export interface AsBuiltLine {
  line: number
  bom_line_no: number
  role: string | null
  component_item_code: string
  description: string
  lot_no: string
  qty: number
  uom: string | null
  issue_id: string | null
  component_serial: string | null
  deviation_no: string | null
  consumed_at: string | null
  lot_kind: string | null
  source_order_no: string | null
  supplier_id: string | null
  supplier_name: string | null
  supplier_batch: string | null
  certificate_doc: string | null
}

/** A supply record row (purchase order line, goods receipt, ...): the table's own columns. */
export type SupplyRow = Record<string, string | number | null>

export interface LotSupply {
  purchase_order_lines: SupplyRow[]
  goods_receipts: SupplyRow[]
  incoming_inspections: SupplyRow[]
  outside_processing: SupplyRow[]
  invoices: SupplyRow[]
}

/** One lot of a pump's backward trace: a made lot with the lots its order used, a supplier lot with its supply. */
export interface LotNode {
  lot_no: string
  item_code: string | null
  description: string
  lot_kind: string | null
  source: 'made' | 'supplier' | 'unknown'
  order_no: string | null
  received_at: string | null
  received_qty: number | null
  supplier_id: string | null
  supplier_name: string | null
  supplier_batch: string | null
  certificate_doc: string | null
  owner: string | null
  location_code: string | null
  supply: LotSupply | null
  children: LotNode[]
}

export interface PlanInfo {
  plan_id: string
  characteristic: string | null
  unit: string | null
  lower_limit: number | null
  upper_limit: number | null
  sampling: string | null
  limit_source: string | null
  plan_approval_status: string | null
  spec_doc: string | null
  test_procedure_doc: string | null
}

export interface SerialInspection extends PlanInfo {
  result_id: string
  order_no: string
  op_no: number
  sample_no: number
  attempt: number
  measured_value: number | null
  result: string
  measured_at: string | null
  nc_no: string | null
  instrument_id: string | null
}

export interface OrderInspection extends PlanInfo {
  order_no: string
  level: ProductionLevel | null
  op_no: number
  measured: number
  passed: number
  failed: number
  retests: number
  retest_passed: number
  instruments: string[]
  first_at: string | null
  last_at: string | null
}

export interface InstrumentUse {
  instrument_id: string
  instrument_name: string | null
  kind: string | null
  work_centre_code: string | null
  status: string | null
  used_from: string | null
  used_to: string | null
  calibrations: { calibration_id: string; calibrated_on: string | null; valid_until: string | null; result: string | null; certificate_doc: string | null }[]
  calibrated_on_result_dates: boolean
  uncovered_dates: string[]
}

export interface SerialNc extends TraceNc {
  scope: string // order | pump head order | lot
  this_pump: boolean
}

export interface ProductionSerial extends ProductionBase {
  definition?: string
  serial?: SerialInfo | null
  order?: OrderBrief | null
  pump_head_order?: OrderBrief | null
  release?: SerialRelease | null
  checks?: ReleaseCheck[]
  documents_check?: RequiredDocument[]
  as_built?: AsBuiltLine[]
  backward_trace?: LotNode[]
  trace_note?: string
  supply_available?: boolean
  inspections?: SerialInspection[]
  order_inspections?: OrderInspection[]
  instruments?: InstrumentUse[]
  ncs?: SerialNc[]
  deviations?: Deviation[]
  documents?: TraceDocuments[]
  documents_problem?: string | null
  documents_note?: string
}

export interface AffectedCounts {
  made_lots: number
  finished_orders: number
  finished_lots_with_serials: number
  serials: number
  released: number
  held: number
  scrapped: number
  products: number
}

export interface AffectedMadeLot {
  lot_no: string
  item_code: string
  description: string
  level: ProductionLevel
  order_no: string
  via_lot_no: string
  depth: number
  product_code: string
}

export interface AffectedFinishedLot {
  finished_lot_no: string | null
  order_no: string
  item_code: string | null
  description: string
  order_date: string | null
  qty_received: number | null
  received_at: string | null
  serials: number
  released: number
  held: number
  scrapped: number
}

export interface AffectedSerial {
  serial_no: string
  order_no: string
  finished_lot_no: string
  item_code: string
  status: string
  via_lot_no: string
  via_role: string | null
}

export interface ProductionAffected extends ProductionBase {
  lot?: (Partial<TraceLot> & { lot_no: string; kind: 'material' | 'made' | 'finished' }) | null
  made_lots?: AffectedMadeLot[]
  finished_lots?: AffectedFinishedLot[]
  serials?: AffectedSerial[]
  counts?: AffectedCounts | null
  truncated?: boolean
  limit?: number
  note?: string
}
