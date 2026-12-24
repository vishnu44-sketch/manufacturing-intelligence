// 23-Dec: a whole pump's replies for the tests of the Cost Estimator's pump pages: GX pump (id 5) with a made shaft, two
// bought bearings and a part nobody chose yet; WHOLE = the same with every part costed.
import type { CostMeshReply, CostPrice, CostPump, CostPumpModel, CostPumpPart, CostPumpPartReply } from '../costTypes'
import type { Replies } from './fakeFetch'
import { ASHA } from './render'

export const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0,0 L10,10"/></svg>'
export const VIEWS = (['front', 'top', 'side', 'iso'] as const).map((key) => ({ key, label: { front: 'Front', top: 'Top', side: 'Side', iso: '3D' }[key], svg: SVG }))
export const DRAWING = { status: 'ok' as const, from: 'step' as const, reason: '', views: VIEWS }
export const GEOMETRY = { volume_mm3: 200000, surface_area_mm2: 9000, length_mm: 180, width_mm: 32, height_mm: 32, finished_weight_kg: 1.4, stock_weight_kg: 2 }

export const part = (over: Partial<CostPumpPart>): CostPumpPart => ({
  seq: 1, name: 'Drive shaft', file: '', quantity: 1, item: { code: 'RM0002', name: 'Shaft FC200 type 2' }, make_or_buy: 'make',
  material_grade: 'FC200', route_id: 7, own_material: 'FC200', own_route_id: 7, stock_weight_kg: null, unit_price: null,
  recorded_price: null, unit_weight_kg: null, geometry: GEOMETRY, weight_kg: 1.4, batch: 10, unit_cost: 320, line_cost: 320, needs: [], ...over,
})
export const SOURCE = { title: 'Bearing shop: 6206', url: 'https://example.com/6206', price: 'INR 421', note: '' }
export const MARKET: CostPrice = {
  kind: 'market', label: 'Market price', inr: 421, notes: [], name: 'Deep-groove ball bearing 6206', specification: '30 x 62 x 16 mm', unit: 'INR/piece',
  low: 390, high: 640, gst: 'Before GST', read_on: '2026-12-23', basis: 'Median of 3 shop prices.', sources: [SOURCE, { ...SOURCE, title: 'Maker list', url: 'https://example.com/list' }],
}
export const IRON: CostPrice = { ...MARKET, kind: 'estimate', label: 'Estimate, to be confirmed', inr: 80, unit: 'INR/kg', name: 'Grey cast iron casting', notes: ['no price for FC200 bar: casting price used'] }
export const plain = (kind: CostPrice['kind'], label: string, inr: number): CostPrice => ({ kind, label, inr, notes: [], sources: [] })
export const USED = { read_on: '2026-12-23', market: 9, estimate: 3, own: 0, ours: 0, company: 0, recorded: 0, offered: 0 }
export const SHAFT = part({ price: IRON, auto_price: IRON, own_price: false, form: 'bar' })
export const BEARING = part({
  seq: 2, name: 'Ball bearing', quantity: 2, item: { code: 'PP-BRG-L', name: 'Ball bearing, large frame' }, make_or_buy: 'buy', material_grade: '',
  route_id: null, own_material: '', own_route_id: null, recorded_price: 420, weight_kg: null, batch: 20, unit_cost: null, line_cost: null, needs: ['unit price'], price: null, auto_price: MARKET,
})
export const COVER = part({
  seq: 3, name: 'Part 3', quantity: 1, item: null, make_or_buy: '', material_grade: '', route_id: null, own_material: '', own_route_id: null,
  weight_kg: null, unit_cost: null, line_cost: null, needs: ['Make or Buy'],
})
export const PUMP: CostPump = {
  id: 5, name: 'GX pump', created_at: '2026-12-23T10:00:00', source: 'assembly', files: ['GX_pump.step'], bodies: 4, size_mm: [548, 240, 254],
  batch_qty: 10, warnings: [], parts: [SHAFT, BEARING, COVER],
  items: [{ code: 'PP-BRG-L', name: 'Ball bearing, large frame', make_or_buy: 'buy', price: 420 }, { code: 'RM0002', name: 'Shaft FC200 type 2', make_or_buy: 'make', price: null }],
  totals: {
    parts: 3, costed: 1, complete: false, per_pump: 320, batch_total: 3200, material: 200, machining: 120, bought: 0,
    missing: [{ seq: 2, name: 'Ball bearing', needs: ['unit price'] }, { seq: 3, name: 'Part 3', needs: ['Make or Buy'] }],
    weight_kg: 1.4, weight_known: 1, prices: { ...USED, market: 0, estimate: 1, offered: 1 },
  },
}
export const WHOLE: CostPump = {
  ...PUMP, parts: [SHAFT, { ...BEARING, unit_price: 421, unit_cost: 421, line_cost: 842, needs: [], price: MARKET }, { ...COVER, make_or_buy: 'buy', unit_price: 40, unit_cost: 40, line_cost: 40, needs: [] }],
  totals: { ...PUMP.totals, costed: 3, complete: true, per_pump: 1200, batch_total: 12000, bought: 880, missing: [], prices: USED },
}
export const MODEL: CostPumpModel = {
  status: 'ok', reason: '', meshes: [{ vertices: [0, 0, 0, 10, 0, 0, 0, 10, 0], indices: [0, 1, 2] }],
  placements: [{ part: 1, mesh: 0, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0] }, { part: 2, mesh: 0, matrix: [0, -1, 0, 100, 1, 0, 0, 0, 0, 0, 1, 5] }],
}
export const MESH: CostMeshReply = {
  status: 'ok', from: 'step', reason: '', faces: { total: 5, planar: 3, cylindrical: 2, other: 0 },
  mesh: { vertices: [0, 0, 0, 10, 0, 0, 0, 10, 0], indices: [0, 1, 2], triangles: 1, bbox: { min: [0, 0, 0], max: [10, 10, 1], size: [10, 10, 1] } },
}
export const OPTIONS = {
  materials: [{ grade: 'FC200', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: null, source: '', simulated: true, description: 'Grey cast iron' }],
  routes: [{ route_id: 7, name: 'Shaft: turning', simulated: true, operations: [] }], model: null, step_reader: true,
}
export const ESTIMATE = {
  ok: true, missing: [], inputs: {}, material: { grade: 'FC200', weight_kg: 2, weight_from: 'stock weight', inr_per_kg: 100, cost_per_part: 200 },
  operations: [{ seq: 10, operation: 'Turning', work_centre: '', setup_min_per_batch: 60, run_min_per_part: 6, hourly_rate_inr: 600, setup_share_per_part: 60, cost_per_part: 120 }],
  machining_per_part: 120, total_per_part: 320, batch_qty: 10, batch_total: 3200, model: null, assumptions: [], simulated: true,
}
export const partReply = (pump: CostPump, seq: number): CostPumpPartReply => ({
  pump, part: pump.parts[seq - 1], estimate: pump.parts[seq - 1].make_or_buy === 'make' ? ESTIMATE : null, operations: [], drawing: DRAWING,
})

export function replies(extra: Replies = {}): Replies {
  return {
    '/api/me': { body: ASHA }, '/api/chats': { body: { chats: [] } },
    '/api/cost/options': { body: OPTIONS }, '/api/cost/parts': { body: { parts: [] } }, '/api/cost/history': { body: { estimates: [] } },
    '/api/cost/pumps': { body: { pumps: [], kept: 10 } },
    '/api/cost/pumps/5': { body: PUMP }, '/api/cost/pumps/5/drawing': { body: DRAWING }, '/api/cost/pumps/5/model': { body: MODEL },
    '/api/cost/pumps/5/pictures': { body: { pictures: { 1: SVG, 2: SVG } } },
    '/api/cost/pumps/5/parts/1': { body: partReply(PUMP, 1) }, '/api/cost/pumps/5/parts/2': { body: partReply(PUMP, 2) },
    '/api/cost/pumps/5/parts/1/mesh': { body: MESH }, ...extra,
  }
}
