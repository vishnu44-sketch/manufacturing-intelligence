// The look the 2D and the 3D Knowledge graph share (pure: no React, no ECharts, no three.js): the white icon inside
// each node's circle, the plain words on a link's pill, and the texts of a node's label card (its name, cut when
// long, and one small fact line under it). 09-Dec: the fact line adds the invoices when the node has them
// ('INR 2.9 Cr · 61 invoices'); linkFact gives a card of the 2D tree the numbers of its link to the top card.
// The icons are SVG path `d` strings on a 24 x 24 box, drawn as filled shapes (the holes - windows, the pin's eye -
// are sub-paths that run the other way round, so the usual "nonzero" fill leaves them open). They work as an
// ECharts symbol ('path://' + d) and on a canvas (new Path2D(d), then fill).
// 17-Dec: the simulated BOM - an item is a stack of boxes (lucide's Boxes), a supplier a lorry (lucide's Truck); a
// BOM link's pill and fact line say how many go in ('2 per') or how many parts two products share ('3 shared parts').
// 17-Dec, the customer lifecycle: an RFQ is a page (FileText), a planned build a calendar with a clock, a shipment a
// crate with a tick (PackageCheck - the lorry is the supplier's), a serial a barcode, a service ticket a headset, a
// warranty claim a shield with "!" - lucide's shapes, redrawn as filled paths. 18-Dec: a service visit is a wrench.
import type { GraphEdge, GraphNode } from '../types'
import type { GraphKind, GraphLook } from '../components/graphData'
import { shortIndian } from './pickChart'

/** The text with a full stop after it - none after a name that ends in one ("Co., Ltd."). */
export const fullStop = (text: string) => (/[.!?…]$/.test(text) ? text : `${text}.`)

export const ICON_BOX = 24 // the icons are drawn on a 24 x 24 box

export const TYPE_ICONS: Record<GraphNode['type'], string> = {
  // a building with windows
  customer: 'M4 21V4a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v5h4a1 1 0 0 1 1 1v11Z' +
    'M7 6v2h2V6ZM10 6v2h2V6ZM7 10v2h2v-2ZM10 10v2h2v-2ZM7 14v2h2v-2ZM10 14v2h2v-2ZM16 12v2h2v-2ZM16 16v2h2v-2Z',
  // a box seen from a corner: its lid and its two sides
  product: 'M12 2l9 5-9 5-9-5ZM3 9.2l8 4.5V22l-8-4.5ZM21 9.2v8.3L13 22v-8.3Z',
  // a price tag with its hole
  category: 'M3 4a1 1 0 0 1 1-1h7.6a1 1 0 0 1 .7.3l8.4 8.4a1 1 0 0 1 0 1.4l-7.6 7.6a1 1 0 0 1-1.4 0L3.3 12.3a1 1 0 0 1-.3-.7Z' +
    'M7.5 6a1.5 1.5 0 0 0 0 3a1.5 1.5 0 0 0 0-3Z',
  // a person: head and shoulders
  sales_person: 'M12 3a4 4 0 0 1 0 8a4 4 0 0 1 0-8ZM4 21a8 8 0 0 1 16 0Z',
  // a map pin
  state: 'M12 2a7 7 0 0 1 7 7c0 5-7 13-7 13S5 14 5 9a7 7 0 0 1 7-7ZM12 6.5a2.5 2.5 0 0 0 0 5a2.5 2.5 0 0 0 0-5Z',
  // two arrows, one each way (goods out, money in)
  sale_type: 'M3 7h12V4l6 4.5-6 4.5v-3H3ZM21 17H9v3l-6-4.5L9 11v3h12Z',
  // a page with lines of text
  document: 'M6 2h8l5 5v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1ZM8 11v1.5h8V11ZM8 14.5V16h8v-1.5ZM8 18v1.5h5V18Z',
  // three boxes stacked: one on top of two
  item: 'M7.5 2.5h9v8h-9ZM2 12.5h9.2v9H2ZM12.8 12.5H22v9h-9.2Z',
  // a lorry: its box, its cab and two wheels
  supplier: 'M1.5 5h13v10.5h-13ZM15.5 8.5h3.8l3.2 4V15.5h-7ZM6 16a2.5 2.5 0 0 1 0 5a2.5 2.5 0 0 1 0-5ZM18 16a2.5 2.5 0 0 1 0 5a2.5 2.5 0 0 1 0-5Z',
  // 17-Dec, the customer lifecycle (lucide's shapes, filled):
  // an RFQ: a page with its corner folded and lines of text (FileText)
  rfq: 'M5 2h9l5 5v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1ZM13.5 3.5V8h4.5ZM8 8v1.5h3V8ZM8 12v1.5h8V12ZM8 16v1.5h8V16Z',
  // a planned build: a calendar with a clock on it (CalendarClock)
  plan: 'M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM7 2h2v3H7ZM15 2h2v3h-2ZM5 9v10h14V9Z' +
    'M12 10a4 4 0 0 1 0 8a4 4 0 0 1 0-8ZM11.3 11.5v3.2h3v-1.4h-1.6v-1.8Z',
  // a shipment: a crate with its lid and a tick in a circle (PackageCheck)
  shipment: 'M1 3h16v3H1ZM2 7h14v12H2ZM18 12a5 5 0 0 1 0 10a5 5 0 0 1 0-10ZM16.3 17l1.5 1.5l3.2-3.2l-1-1l-2.2 2.2l-0.6-0.6Z',
  // a serial: the bars of a barcode (Barcode)
  serial: 'M3 5h2v14H3ZM7 5h1v14H7ZM10 5h2v14h-2ZM14 5h1v14h-1ZM17 5h1v14h-1ZM20 5h1.5v14H20Z',
  // a service ticket: a headset with its microphone (Headset)
  ticket: 'M3 13a9 9 0 0 1 18 0h-2a7 7 0 0 0-14 0ZM3 13h4v7H4a1 1 0 0 1-1-1ZM17 13h4v6a1 1 0 0 1-1 1h-3Z' +
    'M18 20h1v1.5a1.5 1.5 0 0 1-1.5 1.5H13v-1h4.5a0.5 0.5 0 0 0 0.5-0.5Z',
  // a warranty claim: a shield with an exclamation mark (ShieldAlert)
  claim: 'M12 2l8 3v6c0 5-3.5 9-8 11c-4.5-2-8-6-8-11V5ZM11 7v7h2V7ZM11 16v2h2v-2Z',
  // 18-Dec: a service visit: a wrench (its open jaw at the top right, the handle down to the bottom left)
  visit: 'M15.5 2a6 6 0 0 0-5.6 8.1L2.6 17.4a2 2 0 0 0 0 2.8l1.2 1.2a2 2 0 0 0 2.8 0l7.3-7.3A6 6 0 0 0 21.8 8.4' +
    'l-3.6 3.6-3.4-.6-.6-3.4 3.6-3.6A6 6 0 0 0 15.5 2Z',
}

/** 23-Dec: the icon of every look (graphData.lookOf): the types' own, and one for each kind of item. */
const KIND_ICONS: Record<GraphKind, string> = {
  // raw material: three round bars stacked, seen from their ends
  raw_material: 'M12 2.5a4.6 4.6 0 0 1 0 9.2a4.6 4.6 0 0 1 0-9.2ZM6.8 12.3a4.6 4.6 0 0 1 0 9.2a4.6 4.6 0 0 1 0-9.2Z' +
    'M17.2 12.3a4.6 4.6 0 0 1 0 9.2a4.6 4.6 0 0 1 0-9.2Z',
  // a machined part: a gear with its bore
  machined_part: 'M10 2h4l.6 2.8 1.8.8L18.8 4l2.8 2.8-1.6 2.4.8 1.8L23 11.6v3l-2.4.6-.8 1.8 1.4 2.2-2.6 2.6-2.4-1.6-1.8.8L14 23h-4' +
    'l-.6-2.2-1.8-.8-2.4 1.6-2.6-2.6L4 16.8 3.2 15 1 14.6v-3L3.2 11 4 9.2 2.4 6.8 5.2 4l2.4 1.6 1.8-.8ZM12 8.5a4 4 0 0 0 0 8a4 4 0 0 0 0-8Z',
  // a purchased part: a shopping bag with its handle
  purchased_part: 'M4 8h3V7a5 5 0 0 1 10 0v1h3l1 14H3ZM9 8h6V7a3 3 0 0 0-6 0Z',
  // an assembly: a puzzle piece
  assembly: 'M3 7h5.2a3 3 0 1 1 5.6 0H19v5.2a3 3 0 1 1 0 5.6V22h-5.4a2.7 2.7 0 1 0-5.2 0H3Z',
  // a consumable: a drop
  consumable: 'M12 2c4 5 7 8.6 7 12.5a7 7 0 0 1-14 0C5 10.6 8 7 12 2Z',
  // a subcontractor: a factory with its chimney
  subcontractor: 'M2 21V11l6 3.5V11l6 3.5V3h4l1 9h3v9ZM6 17v2h2v-2ZM11 17v2h2v-2ZM16 17v2h2v-2Z',
  // a build as made: a calendar with a tick on it
  actual_build: 'M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM7 2h2v3H7ZM15 2h2v3h-2ZM5 9v10h14V9Z' +
    'M8 13.5l1.4-1.4 2 2 4-4 1.4 1.4-5.4 5.4Z',
}
export const LOOK_ICONS: Record<GraphLook, string> = { ...TYPE_ICONS, ...KIND_ICONS }

/** A link's type in plain words (the pill on the line). */
export const LINK_WORDS: Record<string, string> = {
  BOUGHT: 'Bought',
  HANDLED_BY: 'Handled by',
  IN_STATE: 'In state',
  IN_CATEGORY: 'In category',
  BUYS_AS: 'Buys as', // customer -> sale type (Domestic / Export / Service)
  COVERED_BY: 'Covered by', // category / product -> a PDF page
  BUYS_LIKE: 'Buys like', // customer -> a similar customer
  MADE_OF: 'Made of', // 17-Dec: a part -> its components (down the BOM)
  USED_IN: 'Used in', // a part -> the parts / products it goes into (up the BOM)
  SUPPLIED_BY: 'Supplied by', // a part -> its supplier / subcontractor
  SUPPLIES: 'Supplies', // a supplier -> the parts it supplies
  SHARES_PARTS: 'Shares parts', // a product -> another product with a component in common (across)
  RFQS: 'RFQ', // 17-Dec, the lifecycle: a customer / sales person / product ... -> its enquiries and quotes
  PLANNED_BUILDS: 'Planned build', // a product -> its production orders (planned vs actual)
  SHIPPED: 'Shipped', // a product / planned build -> its shipments
  SERVICE: 'Service', // a product / serial -> its service tickets
  WARRANTY: 'Warranty', // a product / serial -> its warranty claims
  BUILT: 'Built', // a planned build -> the serials it made
  CARRIED: 'Carried', // a shipment -> the serials it carried
  BUILT_BY: 'Built by', // a serial -> its planned build
  SHIPPED_IN: 'Shipped in', // a serial -> its shipment
  RFQ_FROM: 'RFQ from', // an RFQ -> its customer
  // 17-Dec, the guided Lifecycle mode's own bands (graphData.GUIDED_BANDS)
  CUSTOMERS: 'Customer', // a state / sale type -> its customers (the chain goes on from one)
  CATEGORIES: 'Category', // a sales person (of an RFQ) -> the categories on its lines
  PRODUCTS: 'Product', // a category -> the RFQ's products in it
  BOM_PARTS: 'BOM part', // a product -> its machined components and purchased parts
  RAW_MATERIAL: 'Raw material', // a machined component -> its raw stock
  SUPPLIER: 'Supplier', // a bought part -> its supplier / subcontractor
  PRE_PLAN: 'Pre-plan', // a part / raw material -> the planned production order for this customer's order
  ACTUAL: 'Actual', // a pre-plan -> the same order's actual
  SHIPMENTS: 'Shipment', // an actual -> the shipments to this customer
  SERVICE_WARRANTY: 'After-sale service', // a shipment -> the service visits, tickets and warranty claims on its serials
  VISITED: 'Visited', // 18-Dec: a shipment -> a service visit on one of its pumps (installation, maintenance ...)
  QUOTED_BY: 'Quoted by', // an RFQ -> its sales person
  QUOTED: 'Quoted', // an RFQ -> the products on its lines
  SHIPPED_TO: 'Shipped to', // a shipment -> its customer
  FOR_SERIAL: 'For serial', // a ticket / claim -> its serial
  SUSPECTED_ITEM: 'Suspected part', // a warranty claim -> the BOM item suspected
}

/** 'BOUGHT' -> 'Bought'; a type not in the list is tidied: 'SHIPS_TO' -> 'Ships to'. */
export function linkWords(type: string): string {
  const known = LINK_WORDS[type]
  if (known) return known
  const words = (type ?? '').trim().toLowerCase().split(/[_\s]+/).filter(Boolean).join(' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** 17-Dec: a BOM link's own words ('2 per', '3 shared parts'; '' for any other link). */
export function bomWords(link?: GraphEdge): string {
  return link?.qty_text || link?.shared_text || ''
}

/** The words on a link's pill (3D): its type, and a BOM link's '2 per' / '3 shared parts'. */
export function linkPill(link: GraphEdge): string {
  return [linkWords(link.type), bomWords(link)].filter(Boolean).join(' · ')
}

/** A name short enough for a label card: 'Aurora Hydraulics Private Limited' -> 'Aurora Hydraulics Private…'. */
export function cutName(name: string, max = 26): string {
  const text = (name ?? '').trim().replace(/\s+/g, ' ')
  return text.length > max ? `${text.slice(0, Math.max(1, max - 1)).trimEnd()}…` : text
}

/** '1 invoice', '61 invoices' ('' for none). */
export function invoiceWords(count: number | undefined, text?: string): string {
  if (typeof count !== 'number' || !Number.isFinite(count) || count <= 0) return ''
  return `${text || count.toLocaleString('en-IN')} invoice${count === 1 ? '' : 's'}`
}

/** The small line under a node's name: its net sales short ('INR 6.4 Cr', with its invoices when it has them:
 *  'INR 2.9 Cr · 61 invoices') when it has an amount; else what a similar customer shares ('40 shared · 38%'),
 *  else its second line (the place, the product code, a page's file), else a document page's first words; ''
 *  when the node carries none of these. */
export function factLine(node: GraphNode): string {
  if (typeof node.amount === 'number' && Number.isFinite(node.amount) && node.amount !== 0) {
    return [`INR ${shortIndian(node.amount)}`, invoiceWords(node.invoices, node.invoices_text)].filter(Boolean).join(' · ')
  }
  const shared = [node.shared_products === undefined ? '' : `${node.shared_products} shared`, node.score_text ?? ''].filter(Boolean)
  if (shared.length) return shared.join(' · ')
  if (node.sub) return cutName(node.sub, 30)
  if (node.text) return cutName(node.text, 30)
  return ''
}

/** The fact line of a card in the 2D tree: the numbers of its link to the top card when the link has an amount
 *  (what that customer bought of this product: 'INR 12.5 L · 3 invoices'), what a similar customer shares, else
 *  the node's own fact line. */
export function linkFact(node: GraphNode, link?: GraphEdge): string {
  if (link && typeof link.amount === 'number' && Number.isFinite(link.amount) && link.amount !== 0) {
    return [`INR ${shortIndian(link.amount)}`, invoiceWords(link.invoices, link.invoices_text)].filter(Boolean).join(' · ')
  }
  if (link?.type === 'BUYS_LIKE') {
    const shared = [link.shared_products ?? node.shared_products, link.score_text ?? node.score_text]
    if (shared[0] !== undefined || shared[1]) {
      return [shared[0] === undefined ? '' : `${shared[0]} shared`, shared[1] ?? ''].filter(Boolean).join(' · ')
    }
  }
  const bom = bomWords(link)
  if (bom) return [bom, factLine(node)].filter(Boolean).join(' · ')
  if (link?.type === 'COVERED_BY' && link.mentions) {
    return [node.sub ? cutName(node.sub, 22) : '', `${link.mentions} mention${link.mentions === 1 ? '' : 's'}`].filter(Boolean).join(' · ')
  }
  return factLine(node)
}
