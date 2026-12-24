// The Knowledge graph in 3D, 17-Dec: a graph that holds the simulated BOM (any MADE_OF / USED_IN / SUPPLIED_BY /
// SUPPLIES / SHARES_PARTS link) is drawn in horizontal LAYERS by BOM level, top to bottom: the customers and the
// other sales cards, the finished products, the subassemblies, the machined and purchased parts, the raw materials
// and consumables, the suppliers and subcontractors. Only the layers that have cards take room. A graph with no
// BOM link is not layered (bomLayers gives null): Graph3D keeps its own ring layout for it.
// Pure (no React, no three.js): bomLayers sorts the cards into their layers; layerPlan places them for the first
// picture - each layer one row (or a few) across the drawing, wide enough that no card covers another, the row
// bowed back at its ends (an arc facing the camera, so turning the graph shows its depth), the layers one under
// the other, flat in the graph; the camera looks slightly down on them (LAYER_TILT), so they read top to bottom.
// Each place is worked out for the tilted camera (a card's distance across is exact); the gaps between the rows
// grow until no card covers another in that picture. The node in the middle sits at the graph's centre.
// 17-Dec (the customer lifecycle): a graph with a lifecycle card (an RFQ, planned build, shipment, serial, service
// ticket or warranty claim - by its type, else by node.stage) is layered in the lifecycle's order instead, top to
// bottom: customers & sales people, RFQs, categories & products, the BOM's own layers (subassemblies, parts, raw
// materials, suppliers at the bottom of the BOM), planned builds, shipments, serials, service tickets, warranty
// claims (lifecycleLayers). A sales-only graph is still not layered, a BOM-only one keeps the BOM layers (layersOf).
import type { GraphEdge, GraphNode, GraphNodeType, GraphStage } from '../types'

/** The links of the simulated BOM: one of these in the graph and it is drawn in layers. */
export const BOM_LINKS = ['MADE_OF', 'USED_IN', 'SUPPLIED_BY', 'SUPPLIES', 'SHARES_PARTS']

export type BomLayerKey = 'sales' | 'finished' | 'subassembly' | 'parts' | 'raw' | 'supplier'
/** 17-Dec: the lifecycle's layers (the BOM's middle ones with them; its finished products go with the products). */
export type LifecycleLayerKey = 'sales' | 'rfq' | 'product' | 'subassembly' | 'parts' | 'raw' | 'supplier' | 'plan' | 'shipment'
  | 'serial' | 'service' | 'warranty'
export type LayerKey = BomLayerKey | LifecycleLayerKey

/** The layers, top to bottom. */
export const LAYER_KEYS: BomLayerKey[] = ['sales', 'finished', 'subassembly', 'parts', 'raw', 'supplier']

/** A layer's caption, at its left. */
export const LAYER_CAPTIONS: Record<BomLayerKey, string> = {
  sales: 'Customers & sales',
  finished: 'Finished product',
  subassembly: 'Subassemblies',
  parts: 'Machined & purchased parts',
  raw: 'Raw materials & consumables',
  supplier: 'Suppliers & subcontractors',
}

/** The backend's item types (node.item_type), by layer. */
const ITEM_TYPES: Record<string, BomLayerKey> = {
  'finished product': 'finished',
  subassembly: 'subassembly',
  'machined component': 'parts',
  'purchased part': 'parts',
  'raw stock': 'raw',
  consumable: 'raw',
  supplier: 'supplier',
  subcontractor: 'supplier',
}

/** No item_type: the words of an item's second line ('SA-TPH-123L · Subassembly'). */
const SUB_WORDS: [RegExp, BomLayerKey][] = [
  [/finished product/, 'finished'],
  [/assembl/, 'subassembly'],
  [/machined (component|part)|purchased part/, 'parts'],
  [/raw stock|raw material|consumable/, 'raw'],
]

/** The layer of one card. Not a BOM card (a customer, category, sales person, state, sale type, document): the
 *  sales layer. A BOM card: by its item type; without one a supplier is in the suppliers' layer, a product in the
 *  finished products', an item by the item type words in its second line - else in the middle (parts) layer. */
export function layerOf(node: GraphNode): BomLayerKey {
  if (node.type !== 'item' && node.type !== 'supplier' && node.type !== 'product') return 'sales'
  const known = ITEM_TYPES[(node.item_type ?? '').trim().toLowerCase()]
  if (known) return known
  if (node.type === 'supplier') return 'supplier'
  if (node.type === 'product') return 'finished'
  const sub = (node.sub ?? '').toLowerCase()
  return SUB_WORDS.find(([words]) => words.test(sub))?.[1] ?? 'parts'
}

export interface BomLayer {
  key: LayerKey
  caption: string
  ids: string[] // its cards, in the graph's order
}

export interface BomLayers {
  layerOf: Record<string, number> // each card's layer: its index in `layers` (0 = the top one)
  layers: BomLayer[] // only the layers with cards, top to bottom
}

/** The cards in their layers: only the layers with cards, in the order of `keys`. */
function sortInto<K extends LayerKey>(nodes: GraphNode[], keys: K[], captions: Record<K, string>,
  of: (node: GraphNode) => K): BomLayers {
  const found = new Map<K, string[]>()
  for (const node of nodes) {
    const key = of(node)
    found.set(key, [...(found.get(key) ?? []), node.id])
  }
  const layers = keys.filter((key) => found.has(key))
    .map((key) => ({ key, caption: captions[key], ids: found.get(key) as string[] }))
  const index: Record<string, number> = {}
  layers.forEach((layer, i) => layer.ids.forEach((id) => { index[id] = i }))
  return { layerOf: index, layers }
}

/** The graph's layers, or null when it has no BOM link (then it is not layered). */
export function bomLayers(data: { nodes: GraphNode[]; edges: GraphEdge[] }): BomLayers | null {
  if (!data.edges.some((edge) => BOM_LINKS.includes(edge.type))) return null
  return sortInto(data.nodes, LAYER_KEYS, LAYER_CAPTIONS, layerOf)
}

// ------------------------------------------------------------------ 17-Dec: the customer lifecycle's layers

/** The lifecycle's layers, top to bottom. */
export const LIFECYCLE_LAYER_KEYS: LifecycleLayerKey[] = ['sales', 'rfq', 'product', 'subassembly', 'parts', 'raw', 'supplier',
  'plan', 'shipment', 'serial', 'service', 'warranty']

export const LIFECYCLE_CAPTIONS: Record<LifecycleLayerKey, string> = {
  sales: 'Customers & sales people',
  rfq: 'RFQs',
  product: 'Categories & products',
  subassembly: 'Subassemblies',
  parts: 'Machined & purchased parts',
  raw: 'Raw materials & consumables',
  supplier: 'Suppliers & subcontractors',
  plan: 'Planned builds',
  shipment: 'Shipments',
  serial: 'Serials',
  service: 'Service tickets',
  warranty: 'Warranty claims',
}

/** The lifecycle's own card types, by layer. */
const LIFECYCLE_TYPE_LAYERS: Partial<Record<GraphNodeType, LifecycleLayerKey>> = {
  rfq: 'rfq', plan: 'plan', shipment: 'shipment', serial: 'serial', ticket: 'service', claim: 'warranty',
}

/** The stages that are the lifecycle's own cards (one of them in a graph and it is layered by the lifecycle). */
const LIFECYCLE_STAGES: GraphStage[] = ['rfq', 'plan', 'shipment', 'serial', 'service', 'warranty']

/** A stage's layer (for a card of a type this view does not know). */
const STAGE_LAYERS: Record<GraphStage, LifecycleLayerKey> = {
  customer: 'sales', sales: 'sales', rfq: 'rfq', product: 'product', bom: 'parts', plan: 'plan', shipment: 'shipment',
  serial: 'serial', service: 'service', warranty: 'warranty',
}

/** The lifecycle layer of one card: by its type (a customer, sales person, state, sale type: the top layer; a
 *  category, product, document page: categories & products; a BOM card: its BOM layer - a finished product with the
 *  products; the six lifecycle cards: their own), else by its stage, else the top layer. */
export function lifecycleLayerOf(node: GraphNode): LifecycleLayerKey {
  const own = LIFECYCLE_TYPE_LAYERS[node.type]
  if (own) return own
  switch (node.type) {
    case 'customer': case 'sales_person': case 'state': case 'sale_type': return 'sales'
    case 'category': case 'document': return 'product'
    case 'product': case 'item': case 'supplier': {
      const bom = layerOf(node)
      return bom === 'finished' || bom === 'sales' ? 'product' : bom
    }
    default: return (node.stage && STAGE_LAYERS[node.stage]) || 'sales'
  }
}

/** Is this one of the lifecycle's own cards (by its type, else by its stage)? */
export function isLifecycleCard(node: GraphNode): boolean {
  return Boolean(LIFECYCLE_TYPE_LAYERS[node.type]) || Boolean(node.stage && LIFECYCLE_STAGES.includes(node.stage))
}

/** The graph's lifecycle layers, or null when it has no lifecycle card (a sales or a BOM graph). */
export function lifecycleLayers(data: { nodes: GraphNode[]; edges: GraphEdge[] }): BomLayers | null {
  if (!data.nodes.some(isLifecycleCard)) return null
  return sortInto(data.nodes, LIFECYCLE_LAYER_KEYS, LIFECYCLE_CAPTIONS, lifecycleLayerOf)
}

/** The layers the 3D view draws: the lifecycle's when the graph has a lifecycle card, else the BOM's when it has a
 *  BOM link, else null (the ring layout, as before). The stage every card carries does not layer a sales graph. */
export function layersOf(data: { nodes: GraphNode[]; edges: GraphEdge[] }): BomLayers | null {
  return lifecycleLayers(data) ?? bomLayers(data)
}

/** 17-Dec: the guided Lifecycle mode (GraphGuided) - the top card and its one next band are always drawn in the
 *  lifecycle's layers (a sales person over its categories too, which layersOf leaves unlayered); null: no cards. */
export function guidedLayers(data: { nodes: GraphNode[]; edges: GraphEdge[] }): BomLayers | null {
  if (!data.nodes.length) return null
  return sortInto(data.nodes, LIFECYCLE_LAYER_KEYS, LIFECYCLE_CAPTIONS, lifecycleLayerOf)
}

// ------------------------------------------------------------------ where the cards go in the first picture

/** What one card takes in the first picture, in px around its middle (y up): as Graph3D's Room. */
export interface LayerRoom {
  side: number
  up: number
  down: number
}

export interface Point3 {
  x: number
  y: number
  z: number
}

/** A card's place in the graph; scale = graph units per px of the first picture there (its disc's size). */
export interface LayerSpot extends Point3 {
  scale: number
}

/** A layer's caption: its place in the graph (its left end, on the layer's first row) and the px it may take. */
export interface LayerCaption extends Point3 {
  key: LayerKey
  caption: string
  width: number
}

export interface LayerPlan {
  spots: Map<string, LayerSpot>
  captions: LayerCaption[]
  target: Point3 // where the camera looks
  camera: Point3 // where it stands: in front, a little above (LAYER_TILT)
  overflow: number // px the layers are too big for the drawing (0: they fit; the camera stands back that much)
}

export const LAYER_TILT = 10 // degrees: the camera looks this much down on the layers
export const LAYER_ARC = 0.16 // the ends of a row lie this share of the camera's distance further back
export const LAYER_PAD = 24 // px kept free around the drawing
const GAP_X = 10 // px between two cards side by side (at least)
const SPREAD = 56 // px: a row with room to spare spreads its cards up to this much more apart
const ROW_GAP = 8 // px between two rows of one layer ...
const LAYER_GAP = 26 // ... and between two layers
const MORE_GAP = 12 // px more between the rows each time a card still covers another
const TRIES = 6
const LABEL_TALL = 32 // px: a label under its disc, with the gap above it

/** The px at the left of the drawing kept for the layers' captions. */
export function captionWidth(width: number): number {
  return width < 600 ? 84 : 124
}

interface Row {
  layer: number
  ids: string[]
  xs: number[]
  up: number
  down: number
}

/** The places of the first picture (a drawing width x height px; 1 px is `unit` graph units at the camera's first
 *  distance, fov its view angle): the layers' cards in rows across the drawing (the captions' column kept free at
 *  the left), the node in the middle in the middle of its layer's first row and at the graph's centre. least (24-Dec):
 *  the drawing may get this narrow (the details panel opens) - no more cards in a row than fit there side by side. */
export function layerPlan(layers: BomLayers, rooms: Map<string, LayerRoom>, center: string | null,
  view: { width: number; height: number; unit: number; fov?: number; least?: number }): LayerPlan {
  const { width, height, unit } = view
  const focal = height / (2 * Math.tan(((view.fov || 50) * Math.PI) / 360)) // px per graph unit at a distance of 1
  const distance = unit * focal // the camera's, in the first picture
  const tilt = (LAYER_TILT * Math.PI) / 180
  const [sin, cos] = [Math.sin(tilt), Math.cos(tilt)]
  const capW = captionWidth(width)
  const left = -width / 2 + LAYER_PAD + capW + 8
  const right = width / 2 - LAYER_PAD
  const wide = Math.max(1, right - left)
  const rowWide = Math.max(1, Math.min(wide, wide - (width - (view.least ?? width))))
  const mid = (left + right) / 2
  const roomOf = (id: string) => rooms.get(id) ?? { side: 10, up: 10, down: 10 }
  const across = (id: string) => 2 * roomOf(id).side + GAP_X

  // the rows: each layer as few rows as its cards need, about as many cards in each
  const rows: Row[] = []
  let widest = 0
  layers.layers.forEach((layer, index) => {
    const ids = center && layer.ids.includes(center) ? [center, ...layer.ids.filter((id) => id !== center)] : [...layer.ids]
    const count = Math.max(1, Math.ceil(ids.reduce((sum, id) => sum + across(id), 0) / rowWide))
    const most = Math.ceil(ids.length / count)
    for (let at = 0; at < ids.length;) {
      const row: string[] = []
      let taken = 0
      while (at < ids.length && row.length < most && (!row.length || taken + across(ids[at]) <= rowWide)) {
        taken += across(ids[at])
        row.push(ids[at++])
      }
      if (center && row[0] === center) row.splice(Math.floor(row.length / 2), 0, row.shift() as string) // in the middle
      widest = Math.max(widest, taken - GAP_X)
      const extra = Math.max(0, Math.min(SPREAD, (wide - taken) / row.length))
      const slots = row.map((id) => across(id) + extra)
      let x = mid - slots.reduce((sum, w) => sum + w, 0) / 2
      const xs = slots.map((w) => {
        x += w
        return x - w / 2
      })
      rows.push({ layer: index, ids: row, xs, up: Math.max(...row.map((id) => roomOf(id).up)),
        down: Math.max(...row.map((id) => roomOf(id).down)) })
    }
  })

  // the rows one under the other (px, y up), the stack in the middle of the drawing; each card's place in the
  // graph for the camera tilted down: x exact on the screen, the row flat (one y) - the gaps grow until the
  // tilted picture has no card over another
  let made: { spots: Map<string, LayerSpot>; deltas: number[]; tall: number } | null = null
  // (24-Dec, least: the camera steps back when the drawing gets that narrow - the gaps shrink then, a label does not: so
  // much more room between the rows, when the drawing is tall enough for it)
  const spare = LABEL_TALL * Math.max(0, width / Math.max(1, view.least ?? width) - 1)
  const needs = rows.reduce((sum, row, i) => sum + row.up + row.down + (i ? (row.layer === rows[i - 1].layer ? ROW_GAP : LAYER_GAP) + spare : 0), 0)
  for (let attempt = 0, gap = needs <= height - 2 * LAYER_PAD ? spare : 0; attempt < TRIES; attempt++, gap += MORE_GAP) {
    const ys: number[] = []
    let cursor = 0
    rows.forEach((row, i) => {
      if (i > 0) cursor -= (row.layer === rows[i - 1].layer ? ROW_GAP : LAYER_GAP) + gap
      ys.push(cursor - row.up)
      cursor -= row.up + row.down
    })
    const tall = -cursor
    const rowY = ys.map((y) => y + tall / 2)
    // the row's height in the graph: a card at the front of the arc (z 0) is seen exactly at its row's y
    const deltas = rowY.map((y) => (y * distance) / (cos * focal + y * sin))
    const spots = new Map<string, LayerSpot>()
    const seen: { row: number; x: number; y: number; room: LayerRoom }[] = []
    rows.forEach((row, i) => {
      const dy = deltas[i]
      row.ids.forEach((id, j) => {
        const t = Math.max(-1, Math.min(1, (row.xs[j] - mid) / (wide / 2)))
        const z = -LAYER_ARC * distance * t * t
        const depth = distance - dy * sin - z * cos // how far in front of the camera
        spots.set(id, { x: (row.xs[j] * depth) / focal, y: dy, z, scale: depth / focal })
        seen.push({ row: i, x: row.xs[j], y: ((dy * cos - z * sin) * focal) / depth, room: roomOf(id) })
      })
    })
    made = { spots, deltas, tall }
    const covers = seen.some((a, i) => seen.slice(i + 1).some((b) => a.row !== b.row
      && Math.abs(a.x - b.x) < a.room.side + b.room.side
      && a.y - a.room.down < b.y + b.room.up && b.y - b.room.down < a.y + a.room.up))
    if (!covers) break
  }
  const { spots, deltas, tall } = made as NonNullable<typeof made>

  // the captions: at the left of each layer, on its first row
  const captions: LayerCaption[] = layers.layers.map((layer, index) => {
    const i = rows.findIndex((row) => row.layer === index)
    const depth = distance - deltas[i] * sin
    const x = -width / 2 + LAYER_PAD
    return { key: layer.key, caption: layer.caption, width: capW, x: (x * depth) / focal, y: deltas[i], z: 0 }
  })

  // too big for the drawing: the camera stands further back (the cards keep their size on the screen)
  const overflow = Math.max(0, tall - (height - 2 * LAYER_PAD), widest - wide)
  const back = Math.max(1, tall / Math.max(1, height - 2 * LAYER_PAD), widest / wide)
  let target: Point3 = { x: 0, y: 0, z: 0 }
  let camera: Point3 = { x: 0, y: distance * back * sin, z: distance * back * cos }
  // the node in the middle at the graph's centre: everything moves with it
  const origin = center ? spots.get(center) : undefined
  if (origin) {
    const move = <T extends Point3>(p: T): T => ({ ...p, x: p.x - origin.x, y: p.y - origin.y, z: p.z - origin.z })
    for (const [id, spot] of spots) spots.set(id, move(spot))
    captions.forEach((one, i) => { captions[i] = move(one) })
    target = move(target)
    camera = move(camera)
  }
  return { spots, captions, target, camera, overflow }
}
