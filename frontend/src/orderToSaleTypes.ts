// 16-Dec: the replies of the order-to-sale API (portal/order_to_sale.py has every key in its module text). Revenue,
// order lines, invoices and credit notes are REAL; configurations, allocations, shipments, returns handling,
// maintenance work orders, the capacity plan and the cost are SIMULATED (the cost then CALIBRATED).
import type { SupplyRow } from './productionTypes'

export interface OtsNotReady {
  text: string
  command: string
  missing_tables: string[]
}

/** What every reply has. */
export interface OtsBase {
  ready: boolean
  synthetic: boolean
  error: string | null
  not_ready: OtsNotReady | null
  simulated_note: string
  real_note: string
  calibration_note: string
  stock_date: string | null
}

export interface OtsRole {
  role_code: string
  role_name: string
  owns: string
  owned_tables: string[]
  maps_from_role_texts: string[]
  hands_over_at: number[]
  takes_over_at: number[]
}

export interface OtsLive {
  label: string
  counts: Partial<Record<string, number | null>>
  ok: boolean | null
  detail: string
}

export type DataBasis = 'Real' | 'Simulated' | 'Real + simulated'

export interface OtsChainStep {
  step_no: number
  step_name: string
  from_role: string
  from_role_code: string
  to_role: string
  to_role_code: string
  next_role: string | null
  next_role_code: string | null
  trigger_event: string
  input_records: string[]
  output_records: string[]
  gate: string
  gate_check: string
  data_basis: DataBasis | string
  real_data_gap: string
  live: OtsLive
}

export interface OtsHighest {
  work_centre_code: string
  month: string
  utilisation_pct: number | null
  actual_utilisation_pct: number | null
}

export interface OtsKpis {
  orders: {
    so_lines: number; sales_orders: number; by_status: Record<string, number>; pumps: number; customers: number
    first_order_date: string | null; last_order_date: string | null; gate_passed: number; gate_blocked: number
  }
  invoicing: {
    invoice_lines: number; invoices: number; units: number; serial_units: number; no_serial_units: number
    serial_share_pct: number | null; lines_with_no_serial_units: number
  }
  delivery: {
    shipments: number; delivered: number; in_transit: number; on_time: number; late: number; on_time_pct: number | null
    invoiced_by_promised_pct: number | null; avg_days_late: number | null
  }
  money: {
    revenue_inr: number; covered_revenue_inr: number; simulated_cost_inr: number; calibrated_cost_inr: number
    margin_inr: number; margin_pct: number | null; simulated_margin_inr: number; simulated_margin_pct: number | null
    cost_coverage_pct: number | null; credit_notes_inr: number
  }
  returns: {
    credit_note_lines: number; units: number; linked_to_serial: number; by_kind: Record<string, number>
    quality_claims: number; field_feedback: number
  }
  maintenance: {
    work_orders: number; on_production_machines: number; downtime_min: number; spare_parts_cost_inr: number
    affected_operations: number
  }
  capacity: { work_centre_months: number; over_capacity: number; highest: OtsHighest | null }
}

export interface OtsPumpCalibration {
  product_code: string
  invoiced_units: number
  avg_real_price_inr: number | null
  costed_units: number
  costed_avg_price_inr: number | null
  simulated_cost_per_unit_inr: number | null
  target_share?: number
  calibration_factor: number | null
  calibrated_cost_per_unit_inr: number | null
  note: string
}

export interface OtsFactor {
  product_code: string
  factor: number
}

export interface OtsCalibration {
  target_share: number
  pumps: number
  with_factor: number
  min: OtsFactor | null
  median: number | null
  max: OtsFactor | null
  below_one: number
  above_one: number
  flag_limits: number[]
  low_flag: OtsFactor[]
  high_flag: OtsFactor[]
  note: string
  by_pump: OtsPumpCalibration[]
}

export interface OtsRealData {
  real: boolean
  sale_lines: number
  linked_to_so_line: number
  so_lines_over_invoiced: number
  credit_note_lines: number
  credit_notes_with_original: number
  invoiced_by_promised_pct: number | null
}

export interface OtsNote {
  kind: 'real' | 'simulated' | 'calibrated' | 'gap' | 'delivery' | string
  text: string
}

export interface OtsOverview extends OtsBase {
  roles: OtsRole[]
  chain: OtsChainStep[]
  kpis: OtsKpis | null
  calibration: OtsCalibration | null
  real_data: OtsRealData | null
  real_data_gaps: { step_no: number; step_name: string; data_basis: string; real_data_gap: string }[]
  notes: OtsNote[]
  assumptions: { id: string; area: string; statement: string }[]
  definitions: Record<string, string>
}

export interface OtsOrderRow {
  sales_order_line_id: number
  so_number: number | string
  so_financial_year: string
  order_date: string
  promised_date: string | null
  customer_id: number
  customer_code: string
  customer_name: string
  product_code: string
  description: string
  so_line_status: string
  ordered_qty: number
  unit_price_inr: number | null
  configuration: string | null
  bom_revision: string | null
  gate_status: string | null
  invoice_lines: number
  invoice_numbers: string[]
  invoiced_qty: number
  first_invoice_date: string | null
  shipments: string[]
  shipped_at: string | null
  delivered_at: string | null
  delivery_status: 'Not invoiced' | 'In transit' | 'Delivered' | string
  on_time: boolean | null
  days_late: number | null
  serial_units: number
  no_serial_units: number
  revenue_inr: number
  covered_revenue_inr: number
  simulated_cost_inr: number
  calibrated_cost_inr: number
  margin_inr: number
  margin_pct: number | null
  credit_notes_inr: number
  returned_units: number
}

export interface OtsOrdersFilters {
  product: string
  customer: string
  from: string | null
  to: string | null
  status: string
  q: string
}

export interface OtsOrders extends OtsBase {
  filters: OtsOrdersFilters | null
  choices: { products: { product_code: string; description: string; lines: number }[]; statuses: { key: string; label: string }[] } | null
  definition?: string
  rows: OtsOrderRow[]
  total: number
  shown: number
  truncated: boolean
  limit: number
  totals: {
    lines: number; ordered_qty: number; invoiced_qty: number; serial_units: number; no_serial_units: number
    revenue_inr: number; covered_revenue_inr: number; calibrated_cost_inr: number; margin_inr: number
    margin_pct: number | null; delivered_lines: number; on_time_lines: number; late_lines: number; on_time_pct: number | null
  } | null
}

export interface OtsRevision {
  bom_id: string
  bom_type: string
  revision: string
  effective_from: string | null
  effective_to: string | null
  status: string
  approval_status: string
  approved_by: string | null
  approved_at: string | null
  used: boolean
  relation: 'used' | 'proposed' | 'later' | 'earlier' | 'other' | 'production' | string
  note: string
}

export interface OtsMarginLine {
  qty: number
  serial_units: number
  no_serial_units: number
  revenue_inr: number
  covered_revenue_inr: number
  simulated_cost_inr: number
  calibration_factor: number | null
  calibrated_cost_inr: number
  margin_inr: number
  margin_pct: number | null
  simulated_margin_inr: number
  simulated_margin_pct: number | null
  cost_coverage_pct: number | null
  credit_notes_inr: number
  math_ok: boolean | null
  problems: string[]
}

export interface OtsMargin extends OtsMarginLine {
  lines: number
  math: string
  calibration: OtsPumpCalibration | null
}

export interface OtsSerial {
  serial_no: string
  order_no: string
  finished_lot_no: string | null
  item_code: string
  status: string
  assembled_at: string | null
  released_at: string | null
  location_code: string | null
  release_note: string | null
  checks_passed: boolean
  allocation_id: string | null
  invoice_line_id: number | null
  invoice_number: string | null
  shipment_no: string | null
  allocated_at: string | null
  pump_head_lot_no: string | null
  motor_lot_no: string | null
  motor_serial: string | null
  as_built: {
    line: number; role: string; component_item_code: string; description: string | null; lot_no: string | null; qty: number
    uom: string | null; component_serial: string | null; deviation_no: string | null; deviation_status: string | null
  }[]
}

export interface OtsTreeOrder {
  order_no: string
  level: string
  item_code: string
  description: string | null
  parent_order_no: string | null
  status: string
  good_qty: number
  scrap_qty: number
  bom_id: string | null
  lot_no: string | null
  actual_start: string | null
  actual_finish: string | null
  open_ncs: number
}

export interface OtsProductionOrder {
  order_no: string
  item_code: string
  status: string
  order_date: string | null
  released_at: string | null
  actual_start: string | null
  actual_finish: string | null
  planned_qty: number
  good_qty: number
  scrap_qty: number
  bom_id: string | null
  routing_id: string | null
  source_document_no: string | null
  source_doc_row: number | null
  serials: string[]
  tree: OtsTreeOrder[]
  ncs: number
  open_ncs: string[]
  work_centres: string[]
}

export interface OtsMadePart {
  order_no: string
  item_code: string
  description: string | null
  level: string
  lot_no: string | null
  top_order_no: string
  featured: boolean
  raw_lots: {
    lot_no: string; item_code: string; description: string | null; supplier_id: string | null; supplier_name: string | null
    po_nos: string[]; grn_nos: string[]; osp_nos: string[]
  }[]
  operations: {
    log_id: string; op_no: number; work_centre_code: string; machine_id: string | null; setup_start: string | null
    run_end: string | null; input_qty: number; good_qty: number; scrap_qty: number; downtime_min: number | null
  }[]
}

export interface OtsBoughtPart {
  role: string
  item_code: string
  description: string | null
  lot_no: string
  supplier_id: string | null
  supplier_name: string | null
  supplier_batch: string | null
  received_at: string | null
  certificate_doc: string | null
  serials: number
  component_serials: string[]
  supply: {
    purchase_order_lines: SupplyRow[]; goods_receipts: SupplyRow[]; incoming_inspections: SupplyRow[]; invoices: SupplyRow[]
  } | null
}

export interface OtsOutsideProcess {
  osp_no: string
  lot_no: string | null
  item_code: string | null
  operation: string | null
  vendor_id: string | null
  vendor_name: string | null
  status: string | null
  dispatched_at: string | null
  returned_at: string | null
  dispatch_doc: string | null
  return_doc: string | null
  used_in_lots: string[]
  used_in_orders: string[]
  [key: string]: unknown
}

export interface OtsCapacityRow {
  work_centre_code: string
  month: string
  available_hours: number
  planned_load_hours: number
  actual_load_hours: number | null
  utilisation_pct: number | null
  actual_utilisation_pct: number | null
  over_capacity: boolean
  operations: number
  this_order_operations?: number
  month_start?: string
  month_end?: string
  working_days?: number
  hours_per_day?: number
  planned_load_min?: number
}

export interface OtsShipment {
  shipment_no: string
  invoice_number: string
  invoice_date: string
  sale_type: string | null
  invoice_lines: number
  serial_units: number
  no_serial_units: number
  total_units: number
  packed_at: string | null
  shipped_at: string | null
  carrier: string | null
  transport_mode: string | null
  packing_list_doc: string | null
  delivery_proof_doc: string | null
  delivered_at: string | null
  promised_date: string | null
  invoiced_by_promised: boolean | null
  on_time: boolean | null
  days_late: number | null
  status: string
  line_promised_date: string | null
  on_time_for_this_line: boolean | null
}

export interface OtsInvoiceLine {
  real: boolean
  invoice_line_id: number
  invoice_number: string
  invoice_date: string
  so_number: number | string
  so_date: string
  qty: number
  revenue_inr: number
  sale_type: string | null
  shipment_no: string | null
  margin: OtsMarginLine | null
}

export interface OtsCreditNote {
  real: boolean
  invoice_line_id: number
  note_number: string
  note_date: string
  original_invoice_number: string | null
  qty: number
  value_inr: number
  reason: string | null
}

export interface OtsReturn {
  return_id: string
  note_number: string
  note_date: string
  original_invoice_number: string | null
  serial_no: string | null
  qty: number
  shipment_no: string | null
  reason: string | null
  credit_share_of_price_pct: number | null
  kind: string
  kind_rule: string
  link_basis: string
}

export interface OtsOrderMaintenance {
  wo_no: string
  machine_id: string
  machine_name: string
  work_centre_code: string | null
  fault: string
  action: string
  started_at: string
  finished_at: string
  downtime_min: number
  spare_parts_cost_inr: number
  this_order_operations: number
}

export interface OtsTimelineStep {
  step_no: number
  step_name: string
  from_role: string
  to_role: string
  role: string
  role_code: string
  record_ids: string[]
  at: string | null
  at_end: string | null
  gate: string
  gate_ok: boolean | null
  check: string
  data_basis: string
  real: boolean
}

export interface OtsOrderView extends OtsBase {
  request: { so: string; line: string; invoice: string; fy: string } | null
  candidates: OtsOrderRow[]
  definitions: Record<string, string>
  order: OtsOrderRow | null
  so_line: {
    real: boolean; sales_order_line_id: number; so_number: number | string; so_financial_year: string; order_date: string
    promised_date: string | null; customer_ref_no: string | null; product_code: string; description: string; quantity: number
    unit_price_inr: number | null; discount_pct: number | null; total_amount_inr: number | null; status: string
  } | null
  customer: { customer_id: number; customer_code: string; customer_name: string } | null
  configuration: {
    series: string; frame_no: string; suffix: string; power_kw: number | null; voltage: string | null; frequency: string | null
    size_class: string | null; configuration: string; ebom_revision: string | null; bom_revision: string | null
    bom_approved_by: string | null; bom_approved_at: string | null; gate_status: string; gate_note: string | null; gate_ok: boolean
  } | null
  bom: {
    available: boolean; mbom: OtsRevision | null; ebom: OtsRevision | null; other_revisions: OtsRevision[]
    production_boms: OtsRevision[]
  } | null
  invoice_lines: OtsInvoiceLine[]
  allocations: {
    allocation_id: string; invoice_line_id: number; invoice_number: string; invoice_date: string; allocation_kind: string
    serial_no: string | null; qty: number; serial_released_at: string | null; allocated_at: string | null; shipment_no: string | null
  }[]
  serials: OtsSerial[]
  serials_total: number
  serials_truncated: boolean
  no_serial_units: number
  no_serial_note: string | null
  release: { serials: number; released: number; held: number; scrapped: number; all_released: boolean | null } | null
  production: { available: boolean; note: string | null; orders: OtsProductionOrder[] } | null
  made_parts: OtsMadePart[]
  featured_part: string | null
  bought_parts: OtsBoughtPart[]
  outside_processing: OtsOutsideProcess[]
  capacity: OtsCapacityRow[]
  shipments: OtsShipment[]
  credit_notes: OtsCreditNote[]
  returns: OtsReturn[]
  field_feedback: Record<string, unknown>[]
  margin: OtsMargin | null
  maintenance: OtsOrderMaintenance[]
  chain: OtsTimelineStep[]
  example?: {
    found: boolean; product_code: string | null; invoice_line_id: number | null; sales_order_line_id: number | null
    has_motor_supply: boolean; has_outside_processing: boolean; rule: string
  } | null
}

export interface OtsWorkOrder {
  wo_no: string
  machine_id: string
  machine_name: string
  work_centre_code: string | null
  run_id: string | null
  run_product_code: string | null
  fault: string
  action: string
  action_outcome: string | null
  started_at: string
  finished_at: string
  downtime_min: number
  spare_parts: string[]
  spare_parts_cost_inr: number
  affected_window_end: string | null
  affected_operations: number
  affected_orders: number
  affected_good_qty: number
  affected_scrap_qty: number
  affected_downtime_min: number
  affected_log_ids: string[]
  production_note: string
  in_production_routes: boolean
}

export interface OtsMaintenance extends OtsBase {
  filters: { machine: string } | null
  definition?: string
  machines: { machine_id: string; machine_name: string }[]
  work_orders: OtsWorkOrder[]
  totals: {
    work_orders: number; machines: number; on_production_machines: number; downtime_min: number
    spare_parts_cost_inr: number; affected_operations: number; affected_orders: number
  } | null
  by_machine: {
    machine_id: string; machine_name: string; work_centre_code: string | null; in_production_routes: boolean
    work_orders: number; downtime_min: number; spare_parts_cost_inr: number; affected_operations: number
  }[]
}

export interface OtsCapacity extends OtsBase {
  filters: { month: string; work_centre: string } | null
  definition?: string
  months: string[]
  work_centres: { work_centre_code: string; hours_per_day: number }[]
  rows: OtsCapacityRow[]
  by_month: {
    month: string; operations: number; planned_load_hours: number; available_hours: number
    max_utilisation_pct: number | null; max_work_centre: string | null; over_capacity_centres: string[]
  }[]
  totals: { rows: number; over_capacity: number; highest: OtsHighest | null } | null
}
