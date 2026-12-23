// 22-Dec: the fake replies of the Knowledge graph's Drill across tests (GraphAcross.test.tsx): a product's guided
// chain (GET /api/graph/lifecycle) and what is across its cards (GET /api/graph/node) - never a real server.
import { GUIDED_STAGES, TYPE_NAMES } from '../components/graphData'
import type { GraphEdge, GraphLifecycleReply, GraphNode, GraphNodeReply } from '../types'
import type { Replies } from './fakeFetch'

export function node(type: GraphNode['type'], key: string, label: string, extra: Partial<GraphNode> = {}): GraphNode {
  return { id: `${type}:${key}`, type, type_name: TYPE_NAMES[type], key, label, sub: '', amount: null, amount_text: '', ...extra }
}

export const PERIOD = { fy: '', label: 'All data up to today', from: '01-Apr-2024', to: '17-Dec-2026', so_far: true, text: 'All data' }

export const PUMP = node('product', '879', 'TP-120 trochoid pump', { sub: 'FG00849', stage: 'product' })
export const ROTOR = node('item', 'MC-TPRT-RM0008', 'MC-TPRT-RM0008', { sub: 'Machined component · 1 per pump', stage: 'bom',
  item_type: 'Machined component' })
export const SEAL = node('item', 'PP-SEAL-22', 'PP-SEAL-22', { sub: 'Purchased part · 2 per pump', stage: 'bom', item_type: 'Purchased part' })
export const BAR = node('item', 'RM0008', 'RM0008', { sub: 'Raw stock · steel bar', stage: 'bom', item_type: 'Raw stock' })
// across the pump: the customers who bought it, its category, the catalogue page that names it
export const SAKURA = node('customer', '14', 'Sakura Pumps', { sub: 'Pune, Maharashtra', amount: 2500000, amount_text: '25,00,000.00' })
export const OTHER = node('customer', '15', 'Other Hydraulics', { sub: 'Chennai, Tamil Nadu', amount: 900000, amount_text: '9,00,000.00' })
export const TROCHOID = node('category', 'Trochoid pumps', 'Trochoid pumps', { amount: 62000000, amount_text: '6,20,00,000.00' })
export const PAGE = node('document', 'product_catalogue.pdf#2', 'Product Catalogue, page 2')
// across the rotor (a BOM card: its one-step bands): the products it is used in, its supplier
export const MOTOR = node('product', '45', 'Hydraulic motor HM-346-1B')
export const MILL = node('supplier', 'SUP01', 'Precision Mills')

const stagesAt = (at: number) => GUIDED_STAGES.map((title, i) => ({ key: `s${i + 1}`, title, done: i < at - 1, current: i === at - 1 }))

/** A guided reply: the top card (the last of path) and the cards of its next band. */
export function reply(path: GraphNode[], band: string | null, cards: GraphNode[], extra: Partial<GraphLifecycleReply> = {}): GraphLifecycleReply {
  const top = path[path.length - 1]
  const edges: GraphEdge[] = cards.map((card) => ({ id: `${top.id}|${band}|${card.id}`, source: top.id, target: card.id, type: band ?? '' }))
  return {
    mode: 'lifecycle', node: top, path, period: PERIOD, neighbours: cards, edges, notes: [], state: 'open',
    groups: band ? [{ edge: band, band, type: cards[0]?.type ?? 'item', shown: cards.length, total: cards.length }] : [],
    stage_index: path.length + 4, stages: stagesAt(path.length + 4), next_band: band, reason: null, top_facts: [], ...extra,
  }
}

export function lifecycleUrl(steps: GraphNode[]): string {
  const search = new URLSearchParams()
  for (const step of steps) search.append('step', step.id)
  return `/api/graph/lifecycle?${search.toString()}`
}

export const nodeUrl = (card: GraphNode) => `/api/graph/node?type=${card.type}&id=${encodeURIComponent(card.key).replace(/%20/g, '+')}&limit=25&connections=1`

const edge = (source: string, target: string, type: string, extra: Partial<GraphEdge> = {}): GraphEdge =>
  ({ id: `${source}|${type}|${target}`, source, target, type, ...extra })

/** GET /api/graph/node for the pump: 2 of its 14 customers (with what each bought), its category, a catalogue page. */
export const PUMP_ACROSS: GraphNodeReply = {
  node: PUMP, period: PERIOD, neighbours: [SAKURA, OTHER, TROCHOID, PAGE],
  edges: [
    edge(SAKURA.id, PUMP.id, 'BOUGHT', { amount: 420000, amount_text: '4,20,000.00', invoices: 3, invoices_text: '3' }),
    edge(OTHER.id, PUMP.id, 'BOUGHT', { amount: 180000, amount_text: '1,80,000.00', invoices: 1, invoices_text: '1' }),
    edge(PUMP.id, TROCHOID.id, 'IN_CATEGORY', { amount: 600000, amount_text: '6,00,000.00' }),
    edge(PUMP.id, PAGE.id, 'COVERED_BY', { mentions: 2 }),
  ],
  groups: [
    { edge: 'BOUGHT', type: 'customer', shown: 2, total: 14 },
    { edge: 'IN_CATEGORY', type: 'category', shown: 1, total: 1 },
    { edge: 'COVERED_BY', type: 'document', shown: 1, total: 1 },
  ],
  notes: [],
}

/** GET /api/graph/node for the rotor (its one-step path, as drill sends it): used in two products, one supplier. */
export const ROTOR_ACROSS: GraphNodeReply = {
  node: ROTOR, period: PERIOD, path: [ROTOR], neighbours: [PUMP, MOTOR, MILL],
  edges: [edge(ROTOR.id, PUMP.id, 'USED_IN', { qty_per: 1, qty_text: '1 per' }), edge(ROTOR.id, MOTOR.id, 'USED_IN'),
    edge(ROTOR.id, MILL.id, 'SUPPLIED_BY')],
  groups: [
    { edge: 'USED_IN', band: 'USED_IN', type: 'product', shown: 2, total: 2 },
    { edge: 'SUPPLIED_BY', band: 'SUPPLIED_BY', type: 'supplier', shown: 1, total: 1 },
  ],
  notes: [],
}

/** 23-Dec: a product with many connections: 27 customers (the first 25 in the reply, 2 on the next page), 7 sales
 *  people, 5 states, its category. Every card also has its own total (10 times its link's), never shown on it. */
const many = (type: GraphNode['type'], name: string, count: number, from = 0) => Array.from({ length: count }, (_, i) => {
  const at = from + i + 1
  return node(type, String(100 + at), `${name} ${String(at).padStart(2, '0')}`, { amount: (60 - at) * 1000000, amount_text: `${60 - at}0,00,000.00` })
})
const sold = (cards: GraphNode[], type: string) => cards.map((card) => edge(...(type === 'BOUGHT' ? [card.id, PUMP.id] : [PUMP.id, card.id]) as [string, string],
  type, { amount: (card.amount ?? 0) / 10, amount_text: `link ${card.label}`, invoices: 2, invoices_text: '2' }))
export const BUYERS = many('customer', 'Buyer', 27)
export const SELLERS = many('sales_person', 'Seller', 7)
export const STATES = many('state', 'State', 5)
export const MANY_ACROSS: GraphNodeReply = {
  node: PUMP, period: PERIOD, neighbours: [...BUYERS.slice(0, 25), ...SELLERS, ...STATES, TROCHOID],
  edges: [...sold(BUYERS.slice(0, 25), 'BOUGHT'), ...sold(SELLERS, 'HANDLED_BY'), ...sold(STATES, 'IN_STATE'), ...sold([TROCHOID], 'IN_CATEGORY')],
  groups: [
    { edge: 'BOUGHT', type: 'customer', shown: 25, total: 27 }, { edge: 'HANDLED_BY', type: 'sales_person', shown: 7, total: 7 },
    { edge: 'IN_STATE', type: 'state', shown: 5, total: 5 }, { edge: 'IN_CATEGORY', type: 'category', shown: 1, total: 1 },
  ],
  notes: [],
}
/** A search's reply for these customers. */
export const foundReply = (cards: GraphNode[]): GraphNodeReply => ({ ...MANY_ACROSS, neighbours: cards, edges: sold(cards, 'BOUGHT'),
  groups: cards.length ? [{ edge: 'BOUGHT', type: 'customer', shown: cards.length, total: cards.length }] : [] })

/** 23-Dec: a customer with 280 products of 3 categories, and the products of one of them (its first 25). */
export const CATEGORIES = [['Trochoid pumps', 210, 80000000], ['Hydraulic motors', 60, 20000000], ['GCI', 10, 500000]].map(([label, products, amount]) => ({
  key: String(label), label: String(label), products: Number(products), amount: Number(amount), amount_text: Number(amount).toLocaleString('en-IN') }))
export const PUMPS = many('product', 'Pump', 25)
export const MOTORS = many('product', 'Motor', 25, 25)
const boughtBy = (cards: GraphNode[]) => cards.map((card) => edge(SAKURA.id, card.id, 'BOUGHT', { amount: card.amount ?? 1000, amount_text: card.amount_text }))
export const productsReply = (cards: GraphNode[], total: number): GraphNodeReply => ({ node: SAKURA, period: PERIOD, neighbours: cards,
  edges: boughtBy(cards), groups: [{ edge: 'BOUGHT', type: 'product', shown: cards.length, total }], notes: [] })
const PERSON = node('sales_person', '5', 'Rekha')
export const SAKURA_ACROSS: GraphNodeReply = { ...productsReply(PUMPS, 280), neighbours: [...PUMPS, PERSON],
  edges: [...boughtBy(PUMPS), edge(SAKURA.id, PERSON.id, 'HANDLED_BY', { amount: 100500000, amount_text: '10,05,00,000.00' })],
  groups: [{ edge: 'BOUGHT', type: 'product', shown: 25, total: 280, categories: CATEGORIES }, { edge: 'HANDLED_BY', type: 'sales_person', shown: 1, total: 1 }] }
/** The customer's own chain with a next step (Show connections needs one). */
export const SAKURA_CHAIN = reply([SAKURA], 'RFQS', [node('rfq', 'RFQ-1', 'RFQ-1', { stage: 'rfq' })], { stage_index: 1, stages: stagesAt(1) })

export const R = {
  pump: reply([PUMP], 'BOM_PARTS', [ROTOR, SEAL]),
  rotor: reply([PUMP, ROTOR], 'RAW_MATERIAL', [BAR]),
  sakura: reply([SAKURA], 'RFQS', [], { stage_index: 1, stages: stagesAt(1) }),
}

export function acrossReplies(extra: Replies = {}): Replies {
  return {
    '/api/graph/types': { body: { period: PERIOD, types: [] } },
    [lifecycleUrl([PUMP])]: { body: R.pump },
    [lifecycleUrl([PUMP, ROTOR])]: { body: R.rotor },
    [lifecycleUrl([SAKURA])]: { body: R.sakura },
    [nodeUrl(PUMP)]: { body: PUMP_ACROSS },
    [nodeUrl(ROTOR)]: { body: ROTOR_ACROSS },
    ...extra,
  }
}
