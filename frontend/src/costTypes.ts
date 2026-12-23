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
  raw_material?: CostRawMaterial // 22-Dec: its raw material's name and whether it is used to make our parts
}

/** 22-Dec: the part's raw material by name: "Grey cast iron · Round bar 35 mm x 256 mm". */
export interface CostRawMaterial {
  grade: string
  grade_name: string // e.g. "Grey cast iron" ('' when the grade has no rate)
  stock_form: string
  name: string
  usable: boolean // it goes into a product's manufacturing BOM: the page offers only these
}

/** 22-Dec: one view of the part's 2D drawing (an SVG, shown as an image). */
export interface CostView { key: 'front' | 'top' | 'side' | 'iso'; label: string; svg: string }

/** 22-Dec: the part's 2D drawing - from its STEP file; else unavailable. */
export interface CostDrawing {
  status: 'ok' | 'unavailable'
  from: 'step' | null
  reason: string
  views: CostView[]
}

/** 22-Dec: the part's 3D model for the design view: triangles (3 numbers per vertex in mm, 3 indices per triangle). */
export interface CostMesh {
  vertices: number[]
  indices: number[]
  triangles: number
  bbox: { min: [number, number, number]; max: [number, number, number]; size: [number, number, number] }
}

/** 22-Dec: the part's faces by kind (flat, cylindrical, other). */
export interface CostFaces { total: number; planar: number; cylindrical: number; other: number }

/** 22-Dec: /api/cost/mesh - the 3D model from the STEP file; else unavailable. */
export interface CostMeshReply {
  status: 'ok' | 'unavailable'
  from: 'step' | null
  reason: string
  mesh: CostMesh | null
  faces: CostFaces | null
}

/** 22-Dec: one operation a part needs, on its machine (minutes null when not known). */
export interface CostPartOperation {
  key: string // sawing, turning, facing, milling, boring, drilling, threading, grinding, deburring, inspection
  name: string
  machine: string // e.g. "Turning centre"
  setup_min: number | null
  run_min: number | null
  work_centres: number
  source: 'routing' | 'cost_route' | 'shape'
}

export interface CostPartOperations {
  product_code: string
  description: string
  makes: string[] // the machined components made from it (never shown: a raw material shows only its own name)
  machined_items: number
  operations: CostPartOperation[]
  sources: string[]
}

export interface CostOperationsSummary {
  parts: number
  with_operations: number
  from_routing: number
  turning_centre_parts: number
  by_operation: { key: string; name: string; machine: string; parts: number; run_min_avg: number | null }[]
}

export interface CostOperationsReply {
  status: 'ok' | 'partial'
  parts: CostPartOperations[]
  summary: CostOperationsSummary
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
  description?: string // 22-Dec: the grade's name, e.g. "Grey cast iron"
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
  pump?: CostPumpShort // 23-Dec: the file holds many bodies: it was read as a whole pump (then nothing else is here)
  geometry: CostGeometry
  warnings: string[]
  matched_product_code?: string | null // 16-Dec: the catalog part the file name names (RM0002_revA.step), else null
  drawing?: CostDrawing // 22-Dec: its 2D views (an older server sends none)
  operations?: { operations: CostPartOperation[]; sources: string[]; makes: string[] }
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

// ------------------------------------------------------------------------------------------ 23-Dec: a whole pump

/** A pump in the person's own list. */
export interface CostPumpShort {
  id: number
  name: string
  bodies: number
  parts: number
  source?: 'assembly' | 'files'
  created_at?: string
}

/** An item a part can be: a part set up for costing, or a bought item (price = its recorded price per piece). */
export interface CostPumpItem { code: string; name: string; make_or_buy: 'make' | 'buy'; price: number | null }

/** One different part of a pump. '' / null = not chosen or not known yet; needs = what its cost still misses. */
export interface CostPumpPart {
  seq: number
  name: string
  file: string
  quantity: number
  item: { code: string; name: string } | null
  make_or_buy: 'make' | 'buy' | ''
  material_grade: string
  route_id: number | null
  own_material: string // its item's own material and route
  own_route_id: number | null
  stock_weight_kg: number | null // typed
  unit_price: number | null
  recorded_price: number | null
  unit_weight_kg: number | null // typed (a bought part)
  geometry: CostGeometry
  weight_kg: number | null // of one
  batch: number // pumps x quantity
  unit_cost: number | null
  line_cost: number | null
  needs: string[]
}

export interface CostPumpTotals {
  parts: number
  costed: number
  complete: boolean
  per_pump: number | null
  batch_total: number | null
  material: number
  machining: number
  bought: number
  missing: { seq: number; name: string; needs: string[] }[]
  weight_kg: number | null
  weight_known: number
  recorded_prices: number // bought parts without a price whose item has a recorded one
}

export interface CostPump {
  id: number
  name: string
  created_at: string
  source: 'assembly' | 'files'
  files: string[]
  bodies: number
  size_mm: number[]
  batch_qty: number
  warnings: string[]
  parts: CostPumpPart[]
  items: CostPumpItem[]
  totals: CostPumpTotals
}

export interface CostPumpPartReply {
  pump: CostPump
  part: CostPumpPart
  estimate: CostEstimate | null
  operations: CostPartOperation[]
  drawing: CostDrawing
}

/** What a person can choose for a part (only what is sent changes). */
export interface CostPumpChoice {
  item_code?: string
  make_or_buy?: 'make' | 'buy'
  material_grade?: string
  route_id?: number | null
  stock_weight_kg?: number | null
  unit_price?: number | null
  unit_weight_kg?: number | null
  quantity?: number
}

/** The pump's 3D model: the meshes and where each body sits (matrix = 3 rows of 4; part = the part's number). */
export interface CostPumpModel {
  status: 'ok' | 'unavailable'
  reason: string
  meshes: { vertices: number[]; indices: number[] }[]
  placements: { part: number; mesh: number; matrix: number[] }[]
}
