// 15-Dec: the shapes of the bill-of-materials replies (/api/bom/..., portal/bom_api.py). Every key is in the module
// text of portal/bom.py; every reply is SYNTHETIC demo data ("synthetic": true, the note says so).

export interface BomNotReady {
  text: string
  command: string
  missing_tables: string[]
  missing_columns?: string[]
}

/** What every BOM reply has. error: MySQL down (with a 503) or a value that cannot be one (400 / 404). */
export interface BomBase {
  ready: boolean
  synthetic: boolean
  error: string | null
  note: string
  not_ready: BomNotReady | null
}

export type BomLevel = 'finished' | 'subassembly' | 'machined'

export interface BomFamily {
  family_code: string
  family_name: string
  product_category: string | null
  subassembly_name: string | null
  products: number
}

export interface BomProductFields {
  product_code: string
  description: string
  family_code: string
  family_name: string
  series: string | null
  frame_no: number | null
  suffix: string | null
  power_kw: number | null
  size_class: string | null
  subassembly_code: string | null
  pilot: boolean
}

export interface BomProductRow extends BomProductFields {
  revisions: { ebom: number; mbom: number; approved: number; proposed: number; letters: string[] }
  released_revision: string | null
  has_proposed: boolean
}

export interface BomProducts extends BomBase {
  q: string
  total: number
  shown: number
  truncated: boolean
  families: BomFamily[]
  products: BomProductRow[]
}

export interface BomStructureLevel {
  level: BomLevel
  label: string
  items: number
  total: number
  ebom: number
  mbom: number
  approved: number
  proposed: number
}

export type StageViewKey =
  | 'design_bom' | 'raw_material_requirements' | 'sourcing_requirements' | 'manufacturing_bom'
  | 'production_order_bom' | 'as_built_bom'

export interface BomStageView {
  key: StageViewKey
  name: string
  kind: 'Defined' | 'Calculated' | 'Recorded'
  source: string
  has_data: boolean
  rows: number
  note: string
}

export interface BomInstances {
  production_orders: number
  orders_by_level: Record<BomLevel, number>
  orders_by_bom: { bom_id: string; revision: string; level: BomLevel; orders: number; planned_qty: number }[]
  first_order_date: string | null
  last_order_date: string | null
  requirement_lines: number
  serials: number
  serials_by_status: Record<string, number>
  as_built_lines: number
  missing_tables: string[]
  note: string
}

export interface BomCounts {
  bom_structures: {
    total: number
    ebom: number
    mbom: number
    approved: number
    proposed: number
    by_level: BomStructureLevel[]
    note: string
  }
  stage_views: BomStageView[]
  instances: BomInstances
}

export interface BomTreeLine {
  bom_id: string
  line_no: number
  role: string | null
  qty_per: number
  uom: string
  unit_factor: number | null
  scrap_pct: number | null
  gross_qty_per: number | null
  has_substitute?: boolean | string | null
  substitutes: { item_code: string; ratio: number }[]
}

export interface BomHeaderRef {
  bom_id: string
  bom_type: string
  revision: string
  status: string
  approval_status: string
  effective_from: string | null
  effective_to: string | null
  change_no: string | null
}

export interface BomNode {
  item_code: string
  description: string | null
  item_type: string | null
  make_or_buy: string | null
  supply_policy: string | null
  uom: string | null
  std_cost_inr: number | null
  line: BomTreeLine | null
  qty_per_product: number | null
  qty: number | null
  bom: BomHeaderRef | null
  note: string | null
  children: BomNode[]
}

export interface BomTree {
  bom_id: string | null
  revision: string | null
  tree: BomNode | null
}

export interface BomRevision {
  parent_item_code: string
  description: string | null
  level: BomLevel
  bom_type: string
  bom_id: string
  revision: string
  effective_from: string | null
  effective_to: string | null
  status: string
  approval_status: string
  approved_by: string | null
  approved_at: string | null
  change_no: string | null
  change_title: string | null
  change_note: string | null
  used: boolean
  use_note: string
}

export interface BomMapRow {
  mbom_bom_id: string
  mbom_line_no: number
  ebom_bom_id: string | null
  ebom_line_no: number | null
  parent_item_code: string
  revision: string
  component_item_code: string
  relation: 'Same item' | 'Manufacturing only' | string
  note: string | null
}

export interface BomExplosionLine {
  level: number
  path: string[]
  parent_item_code: string
  component_item_code: string
  description: string | null
  item_type: string | null
  make_or_buy: string | null
  supply_policy: string | null
  bom_id: string
  revision: string
  line_no: number
  role: string | null
  qty_per: number
  line_uom: string
  item_uom: string | null
  unit_factor: number | null
  scrap_pct: number | null
  gross_qty_per: number | null
  parent_qty: number
  net_qty: number | null
  scrap_qty: number | null
  gross_qty: number | null
  std_cost_inr: number | null
  value_inr: number | null
}

export interface BomComponent {
  item_code: string
  description: string | null
  item_type: string | null
  make_or_buy: string | null
  supply_policy: string | null
  uom: string | null
  levels: number[]
  lines: number
  net_qty: number
  gross_qty: number
  std_cost_inr: number | null
  value_inr: number | null
}

export interface BomExplosion {
  qty: number
  date: string
  lines: BomExplosionLine[]
  components: BomComponent[]
  by_level: { level: number; lines: number; items: number; gross_qty: number }[]
  totals: {
    lines: number
    components: number
    made_items: number
    bought_items: number
    material_cost_inr: number | null
    material_cost_per_unit_inr: number | null
  }
}

export interface RawMaterialLine {
  machined_item_code: string
  machined_description: string | null
  machined_qty: number
  raw_item_code: string
  raw_description: string | null
  material: string | null
  bom_id: string
  revision: string
  qty_per: number
  uom: string
  scrap_pct: number | null
  gross_qty_per: number | null
  required_qty: number
  whole_pieces: number
  supply_policy: string | null
}

export interface RawMaterialItem {
  raw_item_code: string
  raw_description: string | null
  material: string | null
  uom: string | null
  supply_policy: string | null
  required_qty: number
  whole_pieces: number
  machined_items: string[]
}

export type SupplyPathKey = 'buy' | 'outside_process' | 'direct'

export interface SourcingLine {
  item_code: string
  description: string | null
  item_type: string | null
  material: string | null
  uom: string | null
  qty: number
  supplier_id: string | null
  supplier_name: string | null
  lead_time_days: number | null
  lead_time_source: string | null
  min_order_qty: number | null
  order_multiple: number | null
  subcontractor_id: string | null
  subcontractor_name: string | null
  operation: string | null
  turnaround_days_max: number | null
  total_lead_days: number | null
  std_cost_inr: number | null
  value_inr: number | null
  used_in: string[]
}

export interface SourcingPath {
  key: SupplyPathKey
  path: string
  description: string
  items: number
  total_qty: number
  value_inr: number | null
  lines: SourcingLine[]
}

export interface BomOrder {
  order_no: string
  order_level: string
  item_code: string
  bom_id: string
  revision: string
  planned_qty: number
  good_qty: number | null
  order_date: string | null
  frozen_lines: {
    line_no: number
    component_item_code: string
    qty_per: number
    scrap_pct: number | null
    gross_qty_per: number | null
    uom: string
    required_qty: number
    explosion_qty: number | null
    difference: number | null
  }[]
}

export interface BomCheck {
  key: string
  label: string
  ok: boolean | null
  checked: number
  problems: number
  detail: string
}

export interface BomReply extends BomBase {
  request: { product: string; date: string; qty: number; order: string | null } | null
  product: BomProductFields | null
  counts: BomCounts | null
  ebom: BomTree | null
  mbom: BomTree | null
  revisions: BomRevision[]
  map: BomMapRow[]
  explosion: BomExplosion | null
  raw_materials: { lines: RawMaterialLine[]; by_item: RawMaterialItem[]; note: string } | null
  sourcing: { paths: SourcingPath[]; totals: { items: number; qty: number; value_inr: number | null } } | null
  order: BomOrder | null
  issues: { code: string; item_code: string | null; text: string }[]
  checks: BomCheck[]
  definitions: Record<string, string>
}

export interface BomChange {
  change_no: string
  title: string
  reason: string | null
  change_type: string | null
  approval_status: string
  approved_by: string | null
  approved_at: string | null
  effective_from: string | null
  source: string | null
  used: boolean
  affected_bom_count: number | null
  boms_found: number
  count_matches: boolean
  by_type: { EBOM: number; MBOM: number }
  by_level: Record<BomLevel, number>
  products: number
  boms: {
    bom_id: string
    bom_type: string
    parent_item_code: string
    revision: string
    effective_from: string | null
    effective_to: string | null
    status: string
    approval_status: string
  }[]
  boms_truncated: boolean
}

export interface BomChanges extends BomBase {
  change: string
  changes: BomChange[]
}
