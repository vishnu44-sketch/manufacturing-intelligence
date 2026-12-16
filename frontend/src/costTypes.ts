// 09-Dec: the shapes of the Cost Estimator's API (/api/cost/...): the parts with their drawing and geometry, the
// material rates and operation routes, one estimate (material + each operation = the total per part and per batch),
// the geometry read from a STEP file and the recent estimates. Units: mm, mm², mm³, kg, minutes, INR.

/** The size and weight of a part (from its STEP file, or typed in). null = not known. */
export interface CostGeometry {
  volume_mm3: number | null
  surface_area_mm2: number | null
  length_mm: number | null
  width_mm: number | null
  height_mm: number | null
  finished_weight_kg: number | null
  stock_weight_kg: number | null
}

export interface CostPart {
  part_id: number
  product_code: string // the SAP item code
  description: string
  drawing_no: string
  revision: string
  material_grade: string
  has_step: boolean
  geometry: CostGeometry | null
  route_id: number | null
  engineering_confirmed: boolean
  simulated: boolean
  missing: string[] // the costing inputs this part has not got yet (e.g. "route", "material rate")
  item_master?: CostItemMaster | null // 10-Dec: its row in the item master (null: not there, or not readable)
  item_master_read?: boolean // false: the item master could not be read right now
  used_in?: CostUsedIn // 10-Dec: the finished products that use it - SIMULATED (the synthetic demo BOM)
}

/** The part's row in the item master (dim_products). */
export interface CostItemMaster {
  description: string
  item_group: string // e.g. "Raw material"
  category: string | null // the product category (a raw material has none)
  hsn_code: string | null
}

/** One finished product whose (synthetic demo) BOM contains the part. */
export interface CostUsedInProduct {
  product_code: string
  description: string // e.g. "Coolant pump CP-166-3A 7.5kW (415V 50Hz)"
  family: string | null // e.g. "Coolant pump"
  category: string | null // e.g. "Coolant pumps"
  qty_per_unit: number // per product unit, with scrap, all BOM paths added
  uom: string | null
  path: string[] // the made items between the product and the part (sub-assembly, machined item)
  from_date: string | null // null: today; else the later BOM revision date from which the product uses it
}

/** "Used in": linked (products), not_in_bom, unavailable (the demo BOM can't be read) or none (no item code). */
export interface CostUsedIn {
  status: 'linked' | 'not_in_bom' | 'unavailable' | 'none'
  simulated: boolean // always true: the demo BOM is a project assumption, not engineering data
  source: string // "Synthetic demo BOM"
  text: string // the sentence to show (what it is / why there is nothing)
  products: CostUsedInProduct[]
}

export interface CostPartsReply { parts: CostPart[] }

export interface CostMaterial {
  grade: string
  density_g_cm3: number
  inr_per_kg: number
  rate_date: string | null
  source: string
  simulated: boolean
}

export interface CostRouteOperation {
  seq: number
  operation: string
  work_centre: string
  setup_min_per_batch: number
  run_min_per_part: number
  hourly_rate_inr: number
}

export interface CostRoute {
  route_id: number
  name: string
  part_family?: string // Shaft / Rotor / cover plate / Casing - the route category the STEP-based model uses
  simulated: boolean
  operations: CostRouteOperation[]
}

/** The machining-cost model (null: none trained yet). 16-Dec: the STEP-based model - its inputs are the STEP geometry,
 * the material, the route category and the batch size; its labels are simulated job records. */
export interface CostModelInfo {
  trained_at: string | null
  cases: number
  designs?: number
  test_designs: number
  mae_inr_per_part: number | null // the held-out designs' mean absolute error (null when retrain_needed)
  note: string
  label?: string // 'STEP-Based ML Estimate'
  retrain_needed?: boolean // the saved model is of an older kind - an admin must retrain it
  mae_pct?: number | null // the error as % of the average machining cost
  baseline_mae_inr_per_part?: number | null // the error without the geometry (material + route + batch only)
  inputs?: string | null // the inputs in words
  simulated_labels?: boolean | null
}

export interface CostOptions {
  materials: CostMaterial[]
  routes: CostRoute[]
  model: CostModelInfo | null
  step_reader: boolean // false: the STEP reader is not running (type the geometry instead)
}

/** One estimate: a saved part (part_id), or an uploaded / typed geometry (with its SAP code when known). */
export interface CostEstimateRequest {
  part_id?: number
  product_code?: string
  geometry?: CostGeometry
  material_grade: string
  route_id: number
  batch_qty: number
  stock_weight_kg?: number
}

export interface CostEstimateOperation extends CostRouteOperation {
  setup_share_per_part: number // the setup cost shared over the batch, per part (INR)
  cost_per_part: number
}

export interface CostEstimate {
  ok: boolean
  missing: string[] // what stops an estimate when ok is false
  inputs: Record<string, unknown>
  material: {
    grade: string
    weight_kg: number
    weight_from: string // e.g. "raw stock weight" / "finished weight" / "volume x density"
    inr_per_kg: number
    cost_per_part: number
  } | null
  operations: CostEstimateOperation[]
  machining_per_part: number | null
  total_per_part: number | null
  batch_qty: number
  batch_total: number | null
  model: { label?: string; machining_per_part: number | null; mae_inr_per_part: number | null; note: string } | null
  assumptions: string[]
  simulated: boolean
}

export interface CostStepReply {
  geometry: CostGeometry
  warnings: string[]
  matched_product_code?: string | null // 16-Dec: the catalog part the file name names (RM0002_revA.step), else null
}

export interface CostHistoryItem {
  id: number
  created_at: string
  product_code: string
  material_grade: string
  batch_qty: number
  total_per_part: number
  batch_total: number
}

export interface CostHistoryReply { estimates: CostHistoryItem[] }
