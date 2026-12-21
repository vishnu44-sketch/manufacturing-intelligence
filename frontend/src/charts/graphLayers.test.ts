// The 3D Knowledge graph's BOM layers (17-Dec): which layer each card goes in (by its item type, else by its type
// and second line), only the layers with cards, none at all for a graph without a BOM link; and the first
// picture's places - the layers top to bottom, the node in the middle at the centre, the camera a little above
// looking down, the captions at the left, no card over another as that camera sees them.
import { describe, expect, it } from 'vitest'
import type { GraphEdge, GraphNode } from '../types'
import {
  LAYER_CAPTIONS, LAYER_KEYS, LIFECYCLE_CAPTIONS, LIFECYCLE_LAYER_KEYS, type LayerPlan, type LayerRoom, type Point3, bomLayers,
  captionWidth, isLifecycleCard, layerOf, layerPlan, layersOf, lifecycleLayerOf, lifecycleLayers,
} from './graphLayers'

function node(type: GraphNode['type'], key: string, extra: Partial<GraphNode> = {}): GraphNode {
  return { id: `${type}:${key}`, type, type_name: type, key, label: key, sub: '', amount: null, amount_text: '', ...extra }
}

const edge = (source: string, target: string, type: string): GraphEdge => ({ id: `${source}|${type}|${target}`, source, target, type })

const PUMP = node('product', '849', { item_type: 'Finished product' })
const SAKURA = node('customer', '16')
const PRIYA = node('sales_person', '4')
const SA = node('item', 'SA-TPH-123L', { item_type: 'Subassembly' })
const MC = node('item', 'MC-CPSH-RM0002', { item_type: 'Machined component' })
const PP = node('item', 'PP-MOT-0750', { item_type: 'Purchased part' })
const RM = node('item', 'RM0002', { item_type: 'Raw stock' })
const CO = node('item', 'CO00132', { item_type: 'Consumable' })
const SUP = node('supplier', 'SUP01', { item_type: 'Supplier' })
const SUB = node('supplier', 'SUB01', { item_type: 'Subcontractor' })

const MAKEUP = {
  nodes: [PUMP, SAKURA, PRIYA, SA, MC, PP, RM, CO, SUP, SUB],
  edges: [edge(SAKURA.id, PUMP.id, 'BOUGHT'), edge(PUMP.id, PRIYA.id, 'HANDLED_BY'), edge(PUMP.id, SA.id, 'MADE_OF'),
    edge(PUMP.id, MC.id, 'MADE_OF'), edge(PUMP.id, PP.id, 'MADE_OF'), edge(PUMP.id, RM.id, 'MADE_OF'),
    edge(PUMP.id, CO.id, 'MADE_OF'), edge(PUMP.id, SUP.id, 'SUPPLIED_BY'), edge(PUMP.id, SUB.id, 'SUPPLIED_BY')],
}

describe('bomLayers', () => {
  it('a graph without a BOM link is not layered', () => {
    expect(bomLayers({ nodes: [PUMP, SAKURA, PRIYA], edges: [edge(SAKURA.id, PUMP.id, 'BOUGHT'), edge(PUMP.id, PRIYA.id, 'HANDLED_BY')] }))
      .toBeNull()
    expect(bomLayers({ nodes: [], edges: [] })).toBeNull()
  })

  it('puts every card in its layer, top to bottom: sales, finished, subassemblies, parts, raw, suppliers', () => {
    const found = bomLayers(MAKEUP)!
    expect(found.layers.map((layer) => layer.key)).toEqual(LAYER_KEYS)
    expect(found.layers.map((layer) => layer.caption)).toEqual(['Customers & sales', 'Finished product', 'Subassemblies',
      'Machined & purchased parts', 'Raw materials & consumables', 'Suppliers & subcontractors'])
    expect(found.layers.map((layer) => layer.ids)).toEqual([[SAKURA.id, PRIYA.id], [PUMP.id], [SA.id], [MC.id, PP.id],
      [RM.id, CO.id], [SUP.id, SUB.id]])
    expect(found.layerOf).toMatchObject({ [SAKURA.id]: 0, [PUMP.id]: 1, [SA.id]: 2, [PP.id]: 3, [CO.id]: 4, [SUB.id]: 5 })
  })

  it('without an item type: suppliers, products, the item type words of an item\'s second line, else the middle', () => {
    expect(layerOf(node('supplier', 'SUP02'))).toBe('supplier')
    expect(layerOf(node('product', '850'))).toBe('finished')
    expect(layerOf(node('item', 'SA-1', { sub: 'SA-1 · Subassembly' }))).toBe('subassembly')
    expect(layerOf(node('item', 'SA-2', { sub: 'Pump housing sub-assembly' }))).toBe('subassembly')
    expect(layerOf(node('item', 'PP-1', { sub: 'PP-1 · Purchased part' }))).toBe('parts')
    expect(layerOf(node('item', 'RM-1', { sub: 'RM-1 · Raw stock' }))).toBe('raw')
    expect(layerOf(node('item', 'CO-1', { sub: 'CO-1 · Consumable' }))).toBe('raw')
    expect(layerOf(node('item', 'X-1', { sub: 'Cover plate' }))).toBe('parts')            // nothing known: the middle
    expect(layerOf(node('item', 'X-2'))).toBe('parts')
    expect(layerOf(node('item', 'X-3', { item_type: 'Something new' , sub: 'X-3 · Raw stock' }))).toBe('raw')
    // the item type wins over the card's type and second line; a sales card is always in the sales layer
    expect(layerOf(node('item', 'FG-1', { item_type: 'Finished product', sub: 'Raw stock' }))).toBe('finished')
    expect(layerOf(node('customer', '1', { item_type: 'Raw stock' }))).toBe('sales')
    for (const type of ['customer', 'category', 'sales_person', 'state', 'sale_type', 'document'] as const) {
      expect(layerOf(node(type, 'x'))).toBe('sales')
    }
    expect(Object.keys(LAYER_CAPTIONS)).toEqual(LAYER_KEYS)
  })

  it('only the layers with cards take part: a raw material drilled up to its product, no sales', () => {
    const graph = { nodes: [RM, MC, SA, PUMP, SUP],
      edges: [edge(RM.id, MC.id, 'USED_IN'), edge(MC.id, SA.id, 'USED_IN'), edge(SA.id, PUMP.id, 'USED_IN'), edge(RM.id, SUP.id, 'SUPPLIED_BY')] }
    const found = bomLayers(graph)!
    expect(found.layers.map((layer) => layer.key)).toEqual(['finished', 'subassembly', 'parts', 'raw', 'supplier'])
    expect(found.layerOf).toEqual({ [PUMP.id]: 0, [SA.id]: 1, [MC.id]: 2, [RM.id]: 3, [SUP.id]: 4 })
    // shares parts only: two layers
    const across = bomLayers({ nodes: [PUMP, node('product', '850'), SAKURA], edges: [edge(PUMP.id, 'product:850', 'SHARES_PARTS')] })!
    expect(across.layers.map((layer) => [layer.key, layer.ids.length])).toEqual([['sales', 1], ['finished', 2]])
  })
})

const WIDTH = 800
const HEIGHT = 552 // a laptop's drawing
const TALL = 900 // a full screen's
const UNIT = 0.3
const focal = (height: number) => height / (2 * Math.tan((50 * Math.PI) / 360))

const room = (side: number, middle = false): LayerRoom => (middle ? { side: 101, up: 34, down: 84 } : { side, up: 16, down: 16 + 5 + 40 })

/** Where the plan's camera sees a point on a drawing `height` px high: px from its middle (y up). */
function screen(plan: LayerPlan, p: Point3, height: number) {
  const sub = (a: Point3, b: Point3) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z })
  const dot = (a: Point3, b: Point3) => a.x * b.x + a.y * b.y + a.z * b.z
  const norm = (a: Point3) => {
    const n = Math.hypot(a.x, a.y, a.z)
    return { x: a.x / n, y: a.y / n, z: a.z / n }
  }
  const forward = norm(sub(plan.target, plan.camera))
  const right = norm({ x: -forward.z, y: 0, z: forward.x }) // forward x (0, 1, 0)
  const up = { x: right.y * forward.z - right.z * forward.y, y: right.z * forward.x - right.x * forward.z, z: right.x * forward.y - right.y * forward.x }
  const rel = sub(p, plan.camera)
  const depth = dot(rel, forward)
  return { x: (dot(rel, right) * focal(height)) / depth, y: (dot(rel, up) * focal(height)) / depth }
}

describe('layerPlan', () => {
  const found = bomLayers(MAKEUP)!
  const rooms = new Map(MAKEUP.nodes.map((n, i) => [n.id, room(50 + (i % 3) * 12, n.id === PUMP.id)]))

  it('the layers top to bottom, flat; the middle node at the centre; the camera a little above, looking down', () => {
    const plan = layerPlan(found, rooms, PUMP.id, { width: WIDTH, height: TALL, unit: UNIT })
    expect(plan.spots.get(PUMP.id)).toMatchObject({ x: 0, y: 0, z: 0 })
    const heights = found.layers.map((layer) => layer.ids.map((id) => plan.spots.get(id)!.y))
    for (const row of heights) for (const y of row) expect(y).toBeCloseTo(row[0], 9) // one layer: one height
    for (let i = 1; i < heights.length; i++) expect(heights[i][0]).toBeLessThan(heights[i - 1][0])
    expect(plan.camera.y).toBeGreaterThan(plan.target.y)                             // above, looking down
    expect(plan.camera.z).toBeGreaterThan(plan.target.z + 50)
    expect(plan.overflow).toBe(0)
    // the ends of a row lie further back: turning the graph shows its depth
    const [left, right] = [plan.spots.get(MC.id)!, plan.spots.get(PP.id)!]
    expect(left.x).toBeLessThan(right.x)
    expect(Math.min(left.z, right.z)).toBeLessThan(0)
    // a caption for each layer, at its height, left of its cards
    expect(plan.captions.map((one) => one.caption)).toEqual(found.layers.map((layer) => layer.caption))
    plan.captions.forEach((one, i) => {
      expect(one.y).toBeCloseTo(heights[i][0], 9)
      for (const id of found.layers[i].ids) expect(one.x).toBeLessThan(plan.spots.get(id)!.x)
    })
  })

  it('as the tilted camera sees them, no card covers another and all are inside the drawing', () => {
    const many = { nodes: [...MAKEUP.nodes, ...Array.from({ length: 6 }, (_, i) => node('customer', `c${i}`)),
      ...Array.from({ length: 5 }, (_, i) => node('item', `MC-${i}`, { item_type: 'Machined component' }))], edges: MAKEUP.edges }
    const layers = bomLayers(many)!
    const all = new Map(many.nodes.map((n, i) => [n.id, room(48 + (i % 4) * 10, n.id === PUMP.id)]))
    const high = 1100 // 8 rows: 2 of customers, 2 of parts
    const plan = layerPlan(layers, all, PUMP.id, { width: WIDTH, height: high, unit: UNIT })
    expect(plan.overflow).toBe(0)
    const boxes = many.nodes.map((n) => ({ ...screen(plan, plan.spots.get(n.id)!, high), r: all.get(n.id)! }))
    // the middle node in the middle of the room the captions leave
    expect(boxes[0].x).toBeCloseTo((captionWidth(WIDTH) + 8) / 2, 6)
    for (const [i, a] of boxes.entries()) {
      expect(Math.abs(a.x) + a.r.side).toBeLessThanOrEqual(WIDTH / 2 + 0.5)
      expect(Math.abs(a.y) + Math.max(a.r.up, a.r.down)).toBeLessThanOrEqual(high / 2 + 0.5)
      for (const b of boxes.slice(i + 1)) {
        const apart = Math.abs(a.x - b.x) >= a.r.side + b.r.side - 0.5
          || a.y - a.r.down >= b.y + b.r.up - 0.5 || b.y - b.r.down >= a.y + a.r.up - 0.5
        expect(apart).toBe(true)
      }
    }
  })

  it('too many cards for the drawing: it says by how much and the camera stands further back', () => {
    const many = { nodes: [PUMP, ...Array.from({ length: 60 }, (_, i) => node('item', `PP-${i}`, { item_type: 'Purchased part' }))],
      edges: [edge(PUMP.id, 'item:PP-0', 'MADE_OF')] }
    const all = new Map(many.nodes.map((n) => [n.id, room(60, n.id === PUMP.id)]))
    const fits = layerPlan(bomLayers({ nodes: [PUMP, SA, RM], edges: MAKEUP.edges })!, rooms, PUMP.id, { width: WIDTH, height: HEIGHT, unit: UNIT })
    expect(fits.overflow).toBe(0)
    const plan = layerPlan(bomLayers(many)!, all, PUMP.id, { width: WIDTH, height: HEIGHT, unit: UNIT })
    expect(plan.overflow).toBeGreaterThan(0)
    const far = (p: LayerPlan) => Math.hypot(p.camera.x - p.target.x, p.camera.y - p.target.y, p.camera.z - p.target.z)
    expect(far(plan)).toBeGreaterThan(far(fits))
  })

  it('no node in the middle: the places still follow the layers', () => {
    const plan = layerPlan(found, rooms, null, { width: WIDTH, height: HEIGHT, unit: UNIT })
    expect(plan.target).toEqual({ x: 0, y: 0, z: 0 })
    expect(plan.spots.get(SAKURA.id)!.y).toBeGreaterThan(plan.spots.get(SUP.id)!.y)
  })
})

// 17-Dec: the customer lifecycle - a graph with an RFQ, planned build, shipment, serial, service ticket or warranty
// claim is layered in the lifecycle's order; the stage every card carries does not layer a sales graph, and a
// BOM-only graph keeps its BOM layers
describe('lifecycle layers', () => {
  const CAT = node('category', 'Trochoid pumps', { stage: 'product' })
  const RFQ = node('rfq', 'RFQ-1', { stage: 'rfq' })
  const PLAN = node('plan', 'PO-1', { stage: 'plan' })
  const SHIP = node('shipment', 'SHP-1', { stage: 'shipment' })
  const SN = node('serial', 'SN-1', { stage: 'serial' })
  const TKT = node('ticket', 'TKT-1', { stage: 'service' })
  const WC = node('claim', 'WC-1', { stage: 'warranty' })
  const staged = (n: GraphNode, stage: GraphNode['stage']) => ({ ...n, stage })
  const WHOLE = {
    nodes: [WC, TKT, SN, SHIP, PLAN, SUP, RM, MC, SA, staged(PUMP, 'product'), CAT, RFQ, staged(PRIYA, 'sales'), staged(SAKURA, 'customer')],
    edges: [edge(SAKURA.id, RFQ.id, 'RFQS'), edge(RFQ.id, PUMP.id, 'QUOTED'), edge(PUMP.id, SA.id, 'MADE_OF'),
      edge(PUMP.id, PLAN.id, 'PLANNED_BUILDS'), edge(PLAN.id, SN.id, 'BUILT'), edge(SHIP.id, SN.id, 'CARRIED'),
      edge(SN.id, TKT.id, 'SERVICE'), edge(SN.id, WC.id, 'WARRANTY'), edge(WC.id, MC.id, 'SUSPECTED')],
  }

  it('top to bottom: customers & sales people, RFQs, categories & products, the BOM, plans, shipments, serials, service, warranty', () => {
    const found = lifecycleLayers(WHOLE)!
    expect(found.layers.map((layer) => layer.key)).toEqual(LIFECYCLE_LAYER_KEYS)
    expect(found.layers.map((layer) => layer.caption)).toEqual(['Customers & sales people', 'RFQs', 'Categories & products',
      'Subassemblies', 'Machined & purchased parts', 'Raw materials & consumables', 'Suppliers & subcontractors',
      'Planned builds', 'Shipments', 'Serials', 'Service tickets', 'Warranty claims'])
    expect(found.layers.map((layer) => layer.ids)).toEqual([[PRIYA.id, SAKURA.id], [RFQ.id], [PUMP.id, CAT.id], [SA.id], [MC.id],
      [RM.id], [SUP.id], [PLAN.id], [SHIP.id], [SN.id], [TKT.id], [WC.id]])
    expect(Object.keys(LIFECYCLE_CAPTIONS)).toEqual(LIFECYCLE_LAYER_KEYS)
    expect(layersOf(WHOLE)).toEqual(found)                                          // the 3D view's choice
  })

  it('the layer of one card: by its type (a finished product with the products), else its stage', () => {
    expect([RFQ, PLAN, SHIP, SN, TKT, WC].map(lifecycleLayerOf)).toEqual(['rfq', 'plan', 'shipment', 'serial', 'service', 'warranty'])
    for (const type of ['customer', 'sales_person', 'state', 'sale_type'] as const) expect(lifecycleLayerOf(node(type, 'x'))).toBe('sales')
    expect(lifecycleLayerOf(node('category', 'x'))).toBe('product')
    expect(lifecycleLayerOf(node('document', 'x'))).toBe('product')
    expect(lifecycleLayerOf(PUMP)).toBe('product')
    expect(lifecycleLayerOf(node('item', 'FG-1', { item_type: 'Finished product' }))).toBe('product')
    expect(lifecycleLayerOf(CO)).toBe('raw')
    expect(lifecycleLayerOf(SUB)).toBe('supplier')
    // a card type this view does not know: its stage
    expect(lifecycleLayerOf(node('new_kind' as GraphNode['type'], 'x', { stage: 'shipment' }))).toBe('shipment')
    expect(lifecycleLayerOf(node('new_kind' as GraphNode['type'], 'y'))).toBe('sales')
    expect(isLifecycleCard(node('new_kind' as GraphNode['type'], 'z', { stage: 'warranty' }))).toBe(true)
    expect(isLifecycleCard(staged(SAKURA, 'customer'))).toBe(false)
  })

  it('a sales graph with stages is not layered; a BOM graph with stages keeps the BOM layers exactly', () => {
    const sales = { nodes: [staged(PUMP, 'product'), staged(SAKURA, 'customer'), staged(PRIYA, 'sales')],
      edges: [edge(SAKURA.id, PUMP.id, 'BOUGHT'), edge(PUMP.id, PRIYA.id, 'HANDLED_BY')] }
    expect(lifecycleLayers(sales)).toBeNull()
    expect(layersOf(sales)).toBeNull()
    const bom = { nodes: MAKEUP.nodes.map((n) => staged(n, n.type === 'item' || n.type === 'supplier' ? 'bom' : n.type === 'product' ? 'product' : 'customer')),
      edges: MAKEUP.edges }
    expect(lifecycleLayers(bom)).toBeNull()
    expect(layersOf(bom)).toEqual(bomLayers(MAKEUP))
    expect(layersOf(MAKEUP)!.layers.map((layer) => layer.key)).toEqual(LAYER_KEYS)
  })

  it('only the layers with cards: a serial with its own chain around it', () => {
    const chain = { nodes: [SN, PLAN, SHIP, TKT, WC], edges: [edge(SN.id, PLAN.id, 'BUILT_BY'), edge(SN.id, SHIP.id, 'SHIPPED_IN'),
      edge(SN.id, TKT.id, 'SERVICE'), edge(SN.id, WC.id, 'WARRANTY')] }
    const found = layersOf(chain)!
    expect(found.layers.map((layer) => layer.key)).toEqual(['plan', 'shipment', 'serial', 'service', 'warranty'])
    expect(found.layerOf).toEqual({ [PLAN.id]: 0, [SHIP.id]: 1, [SN.id]: 2, [TKT.id]: 3, [WC.id]: 4 })
    // the plan places them like the BOM's: one height per layer, top to bottom, the middle node at the centre
    const rooms = new Map(chain.nodes.map((n) => [n.id, room(56, n.id === SN.id)]))
    const plan = layerPlan(found, rooms, SN.id, { width: WIDTH, height: TALL, unit: UNIT })
    expect(plan.spots.get(SN.id)).toMatchObject({ x: 0, y: 0, z: 0 })
    const ys = found.layers.map((layer) => plan.spots.get(layer.ids[0])!.y)
    for (let i = 1; i < ys.length; i++) expect(ys[i]).toBeLessThan(ys[i - 1])
    expect(plan.captions.map((one) => one.caption)).toEqual(['Planned builds', 'Shipments', 'Serials', 'Service tickets', 'Warranty claims'])
    expect(plan.overflow).toBe(0)
  })
})
