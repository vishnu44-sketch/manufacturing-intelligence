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
  simulated: boolean
  operations: CostRouteOperation[]
}

/** The machining-cost model trained on the team's own costing cases (null: none trained yet). */
export interface CostModelInfo {
  trained_at: string | null
  cases: number
  test_designs: number
  mae_inr_per_part: number | null
  note: string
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
  model: { machining_per_part: number | null; mae_inr_per_part: number | null; note: string } | null
  assumptions: string[]
  simulated: boolean
}

export interface CostStepReply {
  geometry: CostGeometry
  warnings: string[]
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
