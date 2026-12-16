// 15-Dec: the shapes of the supply-path replies (/api/supply/..., portal/supply_api.py). Every key is in the module
// text of portal/supply.py; every reply is SIMULATED demo data ("synthetic": true, the note says so).
import type { SupplyPathKey } from './bomTypes'

export type { SupplyPathKey }

export interface SupplyNotReady {
  text: string
  command: string
  missing_tables: string[]
}

/** What every supply reply has. lots_table: the supplier lots table (sim_material_lots) is there. */
export interface SupplyBase {
  ready: boolean
  synthetic: boolean
  error: string | null
  note: string
  not_ready: SupplyNotReady | null
  lots_table?: boolean
}

export interface SupplyTotals {
  lots: number
  po_lines: number
  purchase_orders: number
  receipts: number
  inspections: number
  osp_orders: number
  open_osp_orders: number
  moves: number
  invoices: number
  invoice_amount_inr: number
  suppliers: number
  subcontractors: number
  supplier_parts: number
}

export interface SupplyPathSummary {
  key: SupplyPathKey
  path: string
  description: string
  lots: number
  open_material_lines: number
  material_po_lines: number
  material_pos: number
  service_po_lines: number
  items: number
  suppliers: string[]
  subcontractor: {
    vendor_id: string
    vendor_name: string
    service: string
    turnaround_days_min: number | null
    turnaround_days_max: number | null
  } | null
  ordered_qty: number
  delivered_qty: number
  accepted_qty: number
  lot_qty: number
  receipts: number
  returns: number
  rejections: { receipts: number; qty: number; pct_of_receipts: number | null }
  osp: {
    orders: number
    returned: number
    open: number
    sent_qty: number
    returned_qty: number
    loss_qty: number
    held_qty: number
    loss_pct: number | null
  }
  invoices: {
    material: number
    service: number
    material_amount_inr: number
    service_amount_inr: number
    amount_inr: number
    explained_differences: number
  }
}

export interface VendorHeld {
  vendor_id: string
  vendor_name: string
  item_code: string
  description: string | null
  held_from_moves: number
  held_on_orders: number
  agrees: boolean
  open_orders: { osp_no: string; held_qty: number; dispatched_at: string | null; expected_return_at: string | null; overdue: boolean }[]
}

export interface MatchException {
  invoice_no: string
  vendor_invoice_ref: string | null
  invoice_kind: string
  vendor_id: string
  po_no: string
  po_line_no: number
  item_code: string
  lot_no: string | null
  osp_no: string | null
  invoice_date: string | null
  po_qty: number | null
  received_qty: number | null
  accepted_qty: number | null
  billed_qty: number | null
  unit_price_inr: number | null
  amount_inr: number | null
  match_status: string
  match_note: string | null
}

export interface SupplyCheck {
  key: string
  label: string
  ok: boolean | null
  checked?: number
  problems?: number
  detail: string | null
}

export interface SupplyOverview extends SupplyBase {
  as_of: string | null
  totals: SupplyTotals | null
  paths: SupplyPathSummary[]
  vendor_held: VendorHeld[]
  invoices: {
    count: number
    material: number
    service: number
    amount_inr: number
    matched: number
    explained: number
    by_vendor: { vendor_id: string; vendor_name: string; vendor_kind: string; invoices: number; amount_inr: number }[]
  } | null
  match_exceptions: { count: number; shown: number; rows: MatchException[] }
  checks: SupplyCheck[]
}

export interface PoLineRow {
  po_no: string
  line_no: number
  po_kind: string
  vendor_id: string
  vendor_name: string | null
  item_code: string
  description: string | null
  supply_policy: string | null
  path_key: SupplyPathKey | null
  ordered_qty: number
  uom: string | null
  unit_price_inr: number | null
  line_amount_inr: number | null
  order_date: string | null
  due_date: string | null
  ship_to: string | null
  lot_no: string | null
  osp_no: string | null
  received_qty: number | null
  invoiced_qty: number | null
  line_status: string
  osp_status: string | null
  held_qty: number | null
}

export interface OspOrderRow {
  osp_no: string
  osp_path: string | null
  path_key: SupplyPathKey | null
  vendor_id: string
  vendor_name: string | null
  item_code: string
  description: string | null
  operation: string | null
  lot_no: string | null
  sent_qty: number
  returned_qty: number
  loss_qty: number
  held_qty: number
  loss_reason: string | null
  status: string
  owner: string | null
  current_location: string | null
  dispatched_at: string | null
  expected_return_at: string | null
  returned_at: string | null
  dispatch_doc: string | null
  return_doc: string | null
  material_po_no: string | null
  material_po_line_no: number | null
  service_po_no: string | null
  service_po_line_no: number | null
  cost_per_good_unit_inr: number | null
}

export interface Bounded<R> {
  total: number
  shown: number
  truncated: boolean
  rows: R[]
}

export interface SupplyOrders extends SupplyBase {
  filters: { path: string; status: string; q: string } | null
  po_lines: Bounded<PoLineRow>
  osp_orders: Bounded<OspOrderRow>
}

export interface SupplyStep {
  step: string
  document: string | null
  at: string | null
  qty: number | null
  uom: string | null
  from_location: string | null
  to_location: string | null
  owner_before: string | null
  owner: string | null
  location: string | null
  note: string | null
}

/** A table row as it is (receipts, inspections, moves, invoices, the OSP order ...): shown by its known keys. */
export type SupplyRecord = Record<string, string | number | boolean | null>

/** The whole chain of one supplier lot or one outside-processing order. */
export interface SupplyChain {
  request: { lot: string | null; osp: string | null } | null
  path: string | null
  path_key: SupplyPathKey | null
  open: boolean
  lot: {
    lot_no: string
    item_code: string
    lot_kind: string | null
    supplier_id: string | null
    received_at: string | null
    received_qty: number | null
    unit_price_inr: number | null
    owner: string | null
    location_code: string | null
  } | null
  item: { item_code: string; description: string | null; item_type: string | null; material: string | null; uom: string | null } | null
  po_line: SupplyRecord | null
  purchase_order: SupplyRecord | null
  receipts: SupplyRecord[]
  inspections: SupplyRecord[]
  osp: SupplyRecord | null
  service_po_line: SupplyRecord | null
  moves: SupplyRecord[]
  invoices: SupplyRecord[]
  steps: SupplyStep[]
  current: { owner: string | null; location: string | null; qty: number | null; status: string | null } | null
  checks: SupplyCheck[]
  receipt_numbers?: string[]
}

export interface SupplyLot extends SupplyBase, SupplyChain {}

export interface SupplyExample {
  key: SupplyPathKey
  path: string
  why: string
  chain: SupplyChain
}

export interface SupplyExamples extends SupplyBase {
  examples: SupplyExample[]
  open_examples: SupplyExample[]
}
