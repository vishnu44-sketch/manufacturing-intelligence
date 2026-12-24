// The Knowledge graph's data on the page (pure: no React, no ECharts): the nodes and edges drawn so far, how a
// new node's neighbourhood is merged in (no duplicates, at most MAX_NODES nodes), and the names and colours of the
// node and edge types. The node type colours have no red or yellow, and are the same in the light and the dark
// theme: middle tones that read on a white box and on a dark one.
// 09-Dec (the manager: "a product in the middle looks like a customer"): one colour per type, never reused - in the
// 2D tree, its legend and the 3D view; the node at the top keeps its own type's colour (never the brand blue).
// BAND_ORDER: the rows of the 2D tree under the top card, per type of that card; BROWSE_PARENTS: the lists the
// Browse page can open within a node ("See all").
// 10-Dec: the path as a filter - PATH_TYPES / FIXED_BY / pathLeft are the server's rules (knowledge_graph.py): a type
// already in the path, or fixed by one of its steps, is never offered again.
// 17-Dec (Vishnu: "bring raw materials, drill down, drill up, drill across - only what is related to what I
// select"): the simulated BOM in the same path - two more card types ('item', 'supplier') and five BOM bands keyed by
// their link (BOM_BANDS: Made of = down, Used in = up, Supplied by / Supplies, Shares parts with = across). A card in
// a BOM band always extends the path (the server only offers the bands its rules allow, and says no with a 400);
// the sales types keep their old rules within each run of sales steps (salesRun: a product reached by a BOM move
// starts a new run).
// 17-Dec (Vishnu: "customer, then RFQ, then sales person, product category and names, BOM, raw, pre-plan, actual
// plan, shipment, warranty and service - the same for all"): the customer lifecycle in the same path - six more card
// types ('rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim'; all simulated records) and nine lifecycle bands
// keyed by their link like the BOM's (LIFECYCLE_BANDS: RFQs, Planned builds, Shipped, Service tickets, Warranty
// claims, Built, Carried, Built by, Shipped in). A card of a lifecycle band, a lifecycle card, and any card under a
// lifecycle top card extends the path (the server decides, and says no with a 400); the lifecycle steps of a path are
// skipped by the sales rules (salesRun), so Customer -> RFQ -> Product still knows the customer.
import type {
  GraphEdge, GraphExplainReply, GraphLifecycleReply, GraphNode, GraphNodeReply, GraphNodeType, GraphPathState, GraphPeriod,
  GraphPlanFact, GraphSimilarReply,
} from '../types'

export const MAX_NODES = 150 // more than this is hard to read: the rest is left out with a message
export const NEIGHBOURS = 25 // the top neighbours of each edge type the API sends

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export const EMPTY_GRAPH: GraphData = { nodes: [], edges: [] }

export const TYPE_ORDER: GraphNodeType[] = ['customer', 'product', 'category', 'sales_person', 'state', 'sale_type', 'document',
  'item', 'supplier', 'rfq', 'plan', 'shipment', 'serial', 'visit', 'ticket', 'claim']

// 17-Dec: the lifecycle's six colours were picked with the dataviz validator (OKLab distance from the nine before
// and from each other, middle lightness for both themes); the icons and the legend's names tell them apart too
export const TYPE_COLOURS: Record<GraphNodeType, string> = {
  customer: '#2563EB', // blue
  product: '#16A34A', // green
  category: '#F97316', // orange
  sales_person: '#7C3AED', // purple
  state: '#0D9488', // teal
  sale_type: '#DB2777', // pink
  document: '#64748B', // slate grey
  item: '#78716C', // warm grey (23-Dec: an item whose kind is not known; each kind has its own colour: LOOK_COLOURS)
  supplier: '#0891B2', // cyan (17-Dec: suppliers and subcontractors)
  rfq: '#818CF8', // soft indigo (17-Dec: the lifecycle - an enquiry / quote)
  plan: '#D946EF', // fuchsia (a planned build: planned vs actual)
  shipment: '#4D7C0F', // olive
  serial: '#0369A1', // deep sky blue
  ticket: '#86198F', // plum (a service ticket)
  claim: '#C2410C', // rust (a warranty claim)
  visit: '#5F4B8B', // 18-Dec: muted violet, the service ticket's family (a service visit; OKLab distance 0.11 from the rest)
}

export const TYPE_NAMES: Record<GraphNodeType, string> = {
  customer: 'Customer', product: 'Product', category: 'Category', sales_person: 'Sales person',
  state: 'State / country', sale_type: 'Sale type', document: 'Document', item: 'Item', supplier: 'Supplier',
  rfq: 'RFQ', plan: 'Planned build', shipment: 'Shipment', serial: 'Serial', ticket: 'Service ticket', claim: 'Warranty claim',
  visit: 'Service visit',
}

export const TYPE_PLURALS: Record<GraphNodeType, string> = {
  customer: 'customers', product: 'products', category: 'categories', sales_person: 'sales people',
  state: 'states / countries', sale_type: 'sale types', document: 'document pages', item: 'items', supplier: 'suppliers',
  rfq: 'RFQs', plan: 'planned builds', shipment: 'shipments', serial: 'serials', ticket: 'service tickets',
  claim: 'warranty claims', visit: 'service visits',
}

// ---------- 23-Dec (owner: a machined part was taken for a raw material): what a card is ----------
// Every BOM card is of the type 'item' (its id too), but it looks like and is named by its KIND - from its stored item
// type (item_kind, item_type), never read from its code. A look = a kind, or the node type of any other card; its
// colour, icon (graphLook.LOOK_ICONS), names and order are the same in every view. A subcontractor is not a supplier,
// and a production order as made not the one as planned. The colours were picked by their OKLab distance from the others
// and from each other, also as people with colour-blindness see them; the icon and the name always say it too.
export type GraphKind = 'raw_material' | 'machined_part' | 'purchased_part' | 'assembly' | 'consumable' | 'subcontractor' | 'actual_build'
export type GraphLook = GraphNodeType | GraphKind

const KIND_OF: Record<string, GraphKind> = {
  'raw stock': 'raw_material', 'machined component': 'machined_part', 'purchased part': 'purchased_part',
  subassembly: 'assembly', consumable: 'consumable', subcontractor: 'subcontractor',
}

export const LOOK_COLOURS: Record<GraphLook, string> = {
  ...TYPE_COLOURS,
  raw_material: '#A16207', // ochre brown
  machined_part: '#B30F50', // deep raspberry
  purchased_part: '#6A5CC1', // slate violet
  assembly: '#176D51', // dark green
  consumable: '#697949', // sage
  subcontractor: '#155E75', // dark cyan, the supplier's family
  actual_build: '#A21CAF', // dark fuchsia, the planned build's family
}

export const LOOK_NAMES: Record<GraphLook, string> = {
  ...TYPE_NAMES,
  raw_material: 'Raw material', machined_part: 'Machined part', purchased_part: 'Purchased part', assembly: 'Assembly',
  consumable: 'Consumable', subcontractor: 'Subcontractor', actual_build: 'Actual build',
}

/** The looks in the legend's order: the types, with the kinds in the place of 'item', 'supplier' and 'plan'. */
export const LOOK_ORDER: GraphLook[] = TYPE_ORDER.flatMap((type): GraphLook[] => (
  type === 'item' ? ['assembly', 'machined_part', 'purchased_part', 'raw_material', 'consumable', 'item']
    : type === 'supplier' ? ['supplier', 'subcontractor'] : type === 'plan' ? ['plan', 'actual_build'] : [type]))

/** What a card looks like: the kind of a BOM card, else its type. */
export function lookOf(node: Pick<GraphNode, 'type' | 'item_type' | 'item_kind' | 'view'>): GraphLook {
  if (node.type === 'plan') return node.view === 'actual' ? 'actual_build' : 'plan'
  if (node.type !== 'item' && node.type !== 'supplier') return node.type
  const kind = node.item_kind && node.item_kind in LOOK_NAMES ? node.item_kind as GraphLook : KIND_OF[(node.item_type ?? '').trim().toLowerCase()]
  return kind ?? node.type
}

/** What a card is, in words: 'Machined part', 'Customer'. */
export function nameOf(node: GraphNode): string {
  const look = lookOf(node)
  return look === node.type ? node.type_name || LOOK_NAMES[look] : LOOK_NAMES[look]
}

/** A card's second line where its name of the kind stands beside it: 'RM0006', not 'RM0006 · Raw material'. */
export function subOf(node: GraphNode): string {
  const name = nameOf(node)
  return (node.sub ?? '').split(' · ').filter((part) => part !== name).join(' · ')
}

const KIND_LINES: Partial<Record<GraphLook, string>> = {
  raw_material: 'Raw material - bought, then machined here into parts',
  machined_part: 'Machined part - made here from raw material',
  purchased_part: 'Purchased part - bought ready to fit',
  assembly: 'Assembly - put together here from parts',
  consumable: 'Consumable - bought, used up while building and packing',
  supplier: 'Supplier - sells us materials and parts',
  subcontractor: 'Subcontractor - does an outside process on our material',
  product: 'Product - sold to customers',
  plan: 'Planned build - a production order as it was planned',
  actual_build: 'Actual build - the same order as it was made',
}

/** One short line on what a BOM card is ('' for the types that say it themselves). */
export function kindLine(node: GraphNode): string {
  return KIND_LINES[lookOf(node)] ?? ''
}

export const EDGE_NAMES: Record<string, string> = {
  BOUGHT: 'Bought', IN_CATEGORY: 'In category', HANDLED_BY: 'Handled by', IN_STATE: 'In state / country',
  BUYS_AS: 'Buys as', COVERED_BY: 'Covered by', BUYS_LIKE: 'Buys like',
  MADE_OF: 'Made of', USED_IN: 'Used in', SUPPLIED_BY: 'Supplied by', SUPPLIES: 'Supplies', SHARES_PARTS: 'Shares parts',
  RFQS: 'RFQs', PLANNED_BUILDS: 'Planned builds', SHIPPED: 'Shipped', SERVICE: 'Service', WARRANTY: 'Warranty',
  BUILT: 'Built', CARRIED: 'Carried', BUILT_BY: 'Built by', SHIPPED_IN: 'Shipped in',
  RFQ_FROM: 'RFQ from', QUOTED_BY: 'Quoted by', QUOTED: 'Quoted', SHIPPED_TO: 'Shipped to', FOR_SERIAL: 'For serial',
  SUSPECTED_ITEM: 'Suspected part', FOR_PRODUCT: 'For product',
  // 17-Dec: the guided Lifecycle mode's own bands (GUIDED_BANDS)
  CATEGORIES: 'Categories', PRODUCTS: 'Products', BOM_PARTS: 'BOM parts', RAW_MATERIAL: 'Raw material', SUPPLIER: 'Supplier',
  PRE_PLAN: 'Pre-plan', ACTUAL: 'Actual', SHIPMENTS: 'Shipments', SERVICE_WARRANTY: 'After-sale service', CUSTOMERS: 'Customers',
  VISITED: 'Visited', // 18-Dec: a shipment -> a service visit on its pumps (installation, maintenance ...)
}

/** 17-Dec: the guided Lifecycle mode's bands that Explore does not have (RFQS, QUOTED_BY and SERVICE it shares). */
export const GUIDED_BANDS = ['CUSTOMERS', 'CATEGORIES', 'PRODUCTS', 'BOM_PARTS', 'RAW_MATERIAL', 'SUPPLIER', 'PRE_PLAN', 'ACTUAL', 'SHIPMENTS',
  'SERVICE_WARRANTY']

/** 17-Dec: the lifecycle bands under a top card, in the lifecycle's order (keyed by the link, like the BOM's). */
export const LIFECYCLE_BANDS = ['RFQ_FROM', 'QUOTED_BY', 'QUOTED', 'RFQS', 'PLANNED_BUILDS', 'BUILT_BY', 'BUILT', 'SHIPPED',
  'SHIPPED_IN', 'CARRIED', 'SHIPPED_TO', 'FOR_SERIAL', 'SERVICE', 'WARRANTY', 'SUSPECTED_ITEM', ...GUIDED_BANDS]

/** 17-Dec: a lifecycle band's caption. */
export const LIFECYCLE_BAND_NAMES: Record<string, string> = {
  RFQS: 'RFQs', PLANNED_BUILDS: 'Planned builds', SHIPPED: 'Shipments', SERVICE: 'Service tickets', WARRANTY: 'Warranty claims',
  // (23-Dec: each says what its cards are)
  BUILT: 'Serials built', CARRIED: 'Serials shipped', BUILT_BY: 'Build order', SHIPPED_IN: 'Shipment',
  RFQ_FROM: 'Customer', QUOTED_BY: 'Sales person', QUOTED: 'Products quoted', SHIPPED_TO: 'Customer',
  FOR_SERIAL: 'Serial', SUSPECTED_ITEM: 'Suspected part',
  CATEGORIES: 'Categories', PRODUCTS: 'Products', BOM_PARTS: 'BOM parts', RAW_MATERIAL: 'Raw material', SUPPLIER: 'Supplier',
  PRE_PLAN: 'Pre-plan (planned)', ACTUAL: 'Actual', SHIPMENTS: 'Shipments', SERVICE_WARRANTY: 'After-sale service',
  CUSTOMERS: 'Customers',
}

/** The card types of the customer lifecycle (all simulated records, no sales of their own; 18-Dec: + the service
 *  visit). */
export const LIFECYCLE_TYPES: GraphNodeType[] = ['rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim', 'visit']

/** Is this band / link one of the customer lifecycle's? */
export function isLifecycleBand(key: string | undefined): boolean {
  return Boolean(key && LIFECYCLE_BANDS.includes(key))
}

/** 17-Dec: a lifecycle card (rfq, plan, shipment, serial, ticket, claim). */
export function isLifecycleType(type: GraphNodeType): boolean {
  return LIFECYCLE_TYPES.includes(type)
}

/** A band keyed by its link (the BOM's or the lifecycle's): a simulated record, never "See all". */
export function isLinkBand(key: string | undefined): boolean {
  return isBomBand(key) || isLifecycleBand(key)
}

/** A card with no sales numbers of its own: the BOM's and the lifecycle's (they are simulated records). */
export function isSimulatedType(type: GraphNodeType): boolean {
  return isBomType(type) || isLifecycleType(type)
}

/** 17-Dec: a planned build's planned vs actual, rows of [what, planned, actual]: the reply's plan_facts, else read
 *  from its second line ('planned 120 · made 118 · planned finish 10-Nov-2026 · actual finish 12-Nov-2026';
 *  'planned start' / 'actual start' too). [] when neither says anything. */
export function planVsActual(node: GraphNode): GraphPlanFact[] {
  if (node.plan_facts?.length) return node.plan_facts
  const parts = (node.sub ?? '').split('·').map((part) => part.trim()).filter(Boolean)
  const find = (pattern: RegExp) => {
    for (const part of parts) {
      const found = pattern.exec(part)
      if (found) return found[1].trim()
    }
    return ''
  }
  const rows: GraphPlanFact[] = [
    { label: 'Quantity', planned: find(/^planned\s+(?!start|finish)(.+)$/i), actual: find(/^(?:made|actual|built)\s+(?!start|finish)(.+)$/i) },
    { label: 'Start', planned: find(/^planned start\s+(.+)$/i), actual: find(/^actual start\s+(.+)$/i) },
    { label: 'Finish', planned: find(/^planned finish\s+(.+)$/i), actual: find(/^actual finish\s+(.+)$/i) },
  ]
  return rows.filter((row) => row.planned || row.actual).map((row) => ({ ...row, planned: row.planned || '-', actual: row.actual || '-' }))
}

/** 17-Dec: the BOM bands under a top card, in their order (keyed by the link, not by the cards' type). */
export const BOM_BANDS = ['MADE_OF', 'USED_IN', 'SUPPLIED_BY', 'SUPPLIES', 'SHARES_PARTS']

/** 17-Dec: a BOM band's caption. */
export const BOM_BAND_NAMES: Record<string, string> = {
  MADE_OF: 'Made of', USED_IN: 'Used in', SUPPLIED_BY: 'Supplied by', SUPPLIES: 'Supplies', SHARES_PARTS: 'Shares parts with',
}

/** Is this band / link one of the simulated BOM's? */
export function isBomBand(key: string | undefined): boolean {
  return Boolean(key && BOM_BANDS.includes(key))
}

/** 17-Dec: the BOM's card types (no sales of their own). */
export function isBomType(type: GraphNodeType): boolean {
  return type === 'item' || type === 'supplier'
}


/** The bands of the 2D tree under the top card, top to bottom, per type of the top card. A band is the
 *  neighbours of one type ('similar' = the "buys like" customers, 'other' = nodes linked to another card only;
 *  17-Dec: a BOM band is keyed by its link - BOM_BANDS - after the sales bands); a band not named here comes after
 *  these, in TYPE_ORDER. */
export const BAND_ORDER: Record<GraphNodeType, string[]> = {
  customer: ['product', 'sales_person', 'state', 'sale_type', 'similar', 'category', 'RFQS', 'document'],
  product: ['category', 'customer', 'sales_person', 'state', 'sale_type', 'RFQS', ...BOM_BANDS, 'PLANNED_BUILDS', 'SHIPPED',
    'SERVICE', 'WARRANTY', 'document'],
  category: ['product', 'RFQS', 'document', 'customer'],
  sales_person: ['customer', 'RFQS'],
  state: ['customer', 'RFQS'],
  sale_type: ['customer', 'RFQS'],
  document: ['category', 'product'],
  item: BOM_BANDS,
  supplier: BOM_BANDS,
  // 17-Dec: the lifecycle's cards, in the lifecycle's order
  rfq: ['customer', 'sales_person', 'category', 'product'],
  plan: ['BUILT', 'MADE_OF', 'SHIPPED', 'product'],
  shipment: ['CARRIED', 'customer', 'product'],
  serial: ['BUILT_BY', 'SHIPPED_IN', 'SERVICE', 'WARRANTY', 'plan', 'shipment', 'ticket', 'claim'],
  ticket: ['serial', 'claim'],
  claim: ['serial', 'ticket', 'item'],
  visit: ['serial', 'ticket'],
}

/** 'Customers', 'Similar customers', 'Other links': a band's caption (without its count). */
export function bandName(band: string): string {
  if (band === 'similar') return 'Similar customers'
  if (band === 'other') return 'Other links'
  if (BOM_BAND_NAMES[band]) return BOM_BAND_NAMES[band]
  if (LIFECYCLE_BAND_NAMES[band]) return LIFECYCLE_BAND_NAMES[band]
  const plural = TYPE_PLURALS[band as GraphNodeType] ?? band
  return plural.charAt(0).toUpperCase() + plural.slice(1)
}

/** The Browse lists that may be opened within a node (the server's BROWSE_PARENTS): a category's or a customer's
 *  products; a sales person's, state's, sale type's or product's customers. */
export const BROWSE_PARENTS: Partial<Record<GraphNodeType, GraphNodeType[]>> = {
  product: ['category', 'customer'],
  customer: ['sales_person', 'state', 'sale_type', 'product'],
}

/** Whether the Browse page can list this type within a node of that type ("See all"). */
export function canBrowseWithin(type: string, parent: GraphNodeType): boolean {
  return Boolean(BROWSE_PARENTS[type as GraphNodeType]?.includes(parent))
}

/** 10-Dec: the types a path step can be (not a document page). */
export const PATH_TYPES: GraphNodeType[] = ['customer', 'product', 'category', 'sales_person', 'state', 'sale_type']

/** 10-Dec: the types a step fixes - one value for all of its lines, so never offered after it: a customer has one
 *  bill-to state (or country), a product is in one category. */
export const FIXED_BY: Partial<Record<GraphNodeType, GraphNodeType[]>> = { customer: ['state'], product: ['category'] }

/** The types the next level of a path offers: not in the path and not fixed by one of its steps (PATH_TYPES order).
 *  A path with a document page offers none. */
export function pathLeft(types: GraphNodeType[]): GraphNodeType[] {
  if (types.some((type) => !PATH_TYPES.includes(type))) return []
  const fixed = new Set(types.flatMap((type) => FIXED_BY[type] ?? []))
  return PATH_TYPES.filter((type) => !types.includes(type) && !fixed.has(type))
}

/** 17-Dec: the last run of sales steps of a path - the sales types keep their old rules within it. A product
 *  reached by a BOM move (after an item / supplier, or a product after a product: "shares parts") starts a new run;
 *  null when the path ends in an item or a supplier (they have no sales: no sales step can follow). */
export function salesRun(types: GraphNodeType[]): GraphNodeType[] | null {
  if (types.length && isLifecycleType(types[types.length - 1])) return null // 17-Dec: a lifecycle card has no sales
  let from = 0
  types.forEach((type, i) => {
    if (isBomType(type)) from = i + 1
    else if (type === 'product' && i > 0 && (isBomType(types[i - 1]) || types[i - 1] === 'product')) from = i
  })
  // 17-Dec: the lifecycle steps are skipped (Customer -> RFQ -> Product: the customer still counts)
  const run = types.slice(from).filter((type) => !isLifecycleType(type))
  return run.length ? run : null
}

/** Whether this node can be the next step of the path (a double-click / Open): the path has not ended, and the card
 *  is in a BOM band of the top card (17-Dec: link = its link's type - the server offers only the BOM bands its
 *  rules allow) or its type is still offered by the last run of sales steps. Otherwise it opens on its own (a new
 *  path). 17-Dec: a card of a lifecycle band, a lifecycle card, or any card under a lifecycle top card goes on too
 *  (the server follows the lifecycle forward and says no with a 400). */
export function canExtendPath(path: GraphNode[], node: GraphNode, state?: GraphPathState, link?: string): boolean {
  if (!path.length || state === 'end' || state === 'empty') return false
  if (isLinkBand(link)) return true
  if (isLifecycleType(node.type) || isLifecycleType(path[path.length - 1].type)) return true
  const run = salesRun(path.map((step) => step.type))
  return run !== null && pathLeft(run).includes(node.type)
}

/** 17-Dec: the type of the link between the top card and this card ('' when none is drawn). */
export function linkToTop(edges: GraphEdge[], top: string | null, id: string): string {
  if (!top) return ''
  return edges.find((edge) => (edge.source === top && edge.target === id) || (edge.target === top && edge.source === id))?.type ?? ''
}

/** Whether the Browse page can list this type within the path ("See all" of a band): any type the path offers. */
export function canBrowseInPath(type: string, pathTypes: GraphNodeType[]): boolean {
  return pathTypes.length > 0 && pathLeft(pathTypes).includes(type as GraphNodeType)
}

/** The key of a path's reply in graphReplies ('2627|path|customer:16|sales_person:5'). */
export function pathKey(fy: string, ids: string[]): string {
  return `${fy}|path|${ids.join('|')}`
}

/** 'Bought · products (25 of 453)': the heading of one group of links in the side panel; 17-Dec: a BOM (or lifecycle) band's
 *  'Made of (4)'. */
export function groupTitle(edge: string, type: GraphNodeType, shown: number, total: number, band?: string): string {
  const count = shown < total ? `top ${shown} of ${total}` : String(total)
  if (isLinkBand(band)) return `${bandName(band as string)} (${count})`
  return `${EDGE_NAMES[edge] ?? edge} · ${TYPE_PLURALS[type]} (${count})`
}

/** 'customer:16' -> ['customer', '16']; 'category:Trochoid pumps' -> ['category', 'Trochoid pumps']. */
export function splitId(id: string): [GraphNodeType, string] {
  const at = id.indexOf(':')
  return [id.slice(0, at) as GraphNodeType, id.slice(at + 1)]
}

/** The graph with these nodes and edges added: a node already drawn keeps its place (its numbers are updated
 *  when the new copy has them), a new one is added while there is room (MAX_NODES), an edge only when both of
 *  its ends are drawn. left = how many new nodes did not fit. */
export function mergeGraph(graph: GraphData, nodes: GraphNode[], edges: GraphEdge[], most = MAX_NODES):
  { graph: GraphData; left: number } {
  const byId = new Map(graph.nodes.map((node) => [node.id, node]))
  let left = 0
  for (const node of nodes) {
    const old = byId.get(node.id)
    if (old) {
      byId.set(node.id, node.amount === null && old.amount !== null ? { ...node, ...old } : { ...old, ...node })
    } else if (byId.size < most) {
      byId.set(node.id, node)
    } else {
      left += 1
    }
  }
  const seen = new Set(graph.edges.map((edge) => edge.id))
  const added = edges.filter((edge) => {
    if (seen.has(edge.id) || !byId.has(edge.source) || !byId.has(edge.target)) return false
    seen.add(edge.id)
    return true
  })
  return { graph: { nodes: [...byId.values()], edges: [...graph.edges, ...added] }, left }
}

// ---------- 17-Dec: the guided Lifecycle mode (GraphGuided; Vishnu: "click a customer -> only its RFQs; click an RFQ
// -> only its sales person; ... -> shipment -> service / warranty - only what is related to all the steps before")
// The address keeps the steps (/graph?mode=lifecycle&step=customer:14&step=rfq:...); every click asks the server for
// the whole chain again (GET /api/graph/lifecycle) and only its ONE next band is drawn under the top card.

/** The 10 stages, in order (the stepper's words when a reply has none - the server sends its own). */
export const GUIDED_STAGES = ['Customer', 'RFQ', 'Sales person', 'Category', 'Product', 'BOM part', 'Raw material', 'Pre-plan',
  'Actual', 'Shipment / Service']

/** The drawn band of a reply's next band: SERVICE holds the service visits, tickets AND warranty claims here (one
 *  row: "After-sale service"). */
export function guidedBandKey(band: string | null | undefined): string | null {
  if (!band) return null
  return band === 'SERVICE' ? 'SERVICE_WARRANTY' : band
}

/** The address of the guided Lifecycle mode with these steps (none: the customer search to start). */
export function guidedAddress(steps: string[]): string {
  if (!steps.length) return '/graph'
  const search = new URLSearchParams()
  for (const step of steps) search.append('step', step)
  return `/graph?${search.toString()}`
}

/** A chain that starts with a document page: no chain - the page's own links, as before (GET /api/graph/path). */
export function isDocumentStart(steps: string[]): boolean {
  return steps.length > 0 && steps[0].startsWith('document:')
}

/** A document page's reply (GET /api/graph/path) in the guided page's shape: no stages, no next band - its own
 *  links (categories, products) are drawn as they come (guidedGraph), each one a new chain. */
export function documentReply(reply: GraphNodeReply): GraphLifecycleReply {
  return { ...reply, mode: 'document', stage_index: 0, stages: [], next_band: null, reason: null, top_facts: [] }
}

/** 17-Dec (Vishnu: "only where a BOM is available - if not, don't add"): may this search hit / Browse card start a
 *  chain? Only when the server does not mark it has_bom: false (no field: kept). */
export function hasBom(card: { has_bom?: boolean }): boolean {
  return card.has_bom !== false
}

/** The card types the has_bom check is asked for (the others start a chain or end it without a BOM question). */
export const BOM_CHECKED: GraphNodeType[] = ['product', 'category', 'customer', 'sales_person']
// the server's answers (GET /api/graph/lifecycle/has_bom), by card id - not asked twice while the app is open
export const bomAnswers = new Map<string, boolean>()

/** 17-Dec: a ticket / claim (18-Dec: a service visit too) is the end of a chain: a click shows its details, it never
 *  becomes a step. */
export function isEndCard(node: GraphNode): boolean {
  return node.type === 'visit' || node.type === 'ticket' || node.type === 'claim'
}

/** 18-Dec: an RFQ card whose chain goes all the way to delivery and an after-sale record (the server's full_chain);
 *  false or missing (an older reply): no mark. */
export const FULL_CHAIN = 'Full chain'
export const FULL_CHAIN_TITLE = 'This RFQ goes all the way to delivery and after-sale service'
export function isFullChain(node: GraphNode): boolean {
  return node.type === 'rfq' && node.full_chain === true
}

/** The drawn id of a band card that is the top card itself: the pre-plan's ACTUAL band holds the same production
 *  order (plan:<order_no>) - one id may not be drawn twice, so the band's copy gets this ending. */
export const GUIDED_AGAIN = '#again'

/** The step a drawn card stands for (without GUIDED_AGAIN). */
export function guidedStepId(id: string): string {
  return id.endsWith(GUIDED_AGAIN) ? id.slice(0, -GUIDED_AGAIN.length) : id
}

/** What the 2D tree (and the 3D view) draws in the guided mode: the top card and ONLY its next band - every card
 *  of the reply that is not an earlier step of the path, each linked to the top card by the band (a card the reply
 *  sent without a link gets one; the top card itself in its band - pre-plan -> actual - is drawn as a copy,
 *  GUIDED_AGAIN). A reason (or no next band): the top card alone. */
export function guidedGraph(reply: Pick<GraphLifecycleReply, 'node' | 'neighbours' | 'edges' | 'path' | 'next_band' | 'reason'>
  & { mode?: GraphLifecycleReply['mode'] }): GraphData {
  const top = reply.node
  if (reply.mode === 'document') return mergeGraph(EMPTY_GRAPH, [top, ...(reply.neighbours ?? [])], reply.edges ?? []).graph
  const band = guidedBandKey(reply.next_band)
  if (!band || reply.reason) return { nodes: [top], edges: [] }
  const steps = new Set((reply.path ?? []).map((step) => step.id))
  const cards: GraphNode[] = []
  const seen = new Set<string>([top.id])
  for (const node of reply.neighbours ?? []) {
    const card = node.id === top.id ? { ...node, id: `${node.id}${GUIDED_AGAIN}` } : node
    if (seen.has(card.id) || (card.id === node.id && steps.has(node.id))) continue
    seen.add(card.id)
    cards.push(card)
  }
  const shown = cards.slice(0, MAX_NODES - 1)
  const ids = new Set(shown.map((node) => node.id))
  const linked = new Set<string>()
  const edges: GraphEdge[] = []
  for (const edge of reply.edges ?? []) {
    // a link of the top card to itself is the link to its copy in the band
    const self = edge.source === top.id && edge.target === top.id
    const other = self ? `${top.id}${GUIDED_AGAIN}` : edge.source === top.id ? edge.target : edge.target === top.id ? edge.source : ''
    if (!other || !ids.has(other) || linked.has(other)) continue
    linked.add(other)
    edges.push({ ...edge, source: top.id, target: other, type: band })
  }
  for (const node of shown) {
    if (!linked.has(node.id)) edges.push({ id: `${top.id}|${band}|${node.id}`, source: top.id, target: node.id, type: band, simulated: true })
  }
  return { nodes: [top, ...shown], edges }
}

/** How many cards the next band has in all (its group's total; the cards drawn when there is no group). */
export function guidedTotals(reply: Pick<GraphLifecycleReply, 'groups' | 'next_band' | 'reason'>, drawn: number): Record<string, number> {
  const band = guidedBandKey(reply.next_band)
  if (!band || reply.reason) return {}
  const total = (reply.groups ?? []).reduce((sum, group) => sum + (group.total ?? 0), 0)
  return { [band]: Math.max(total, drawn) }
}

/** One pill of the stepper: done (a step before - a click goes back to it), current (the top card), next (the band
 *  drawn) or later. */
export interface GuidedPill {
  title: string
  state: 'done' | 'current' | 'next' | 'later'
}

/** The stepper's pills for a reply: the reply's own stages (from the stage the chain started at; a state / sale type
 *  start has a "Customers" pill first), else the 10 stages. Pill i stands for step i of the address. steps: how
 *  many steps the address has. */
export function guidedPills(reply: Pick<GraphLifecycleReply, 'stages' | 'stage_index' | 'next_band' | 'reason'> | null, steps: number): GuidedPill[] {
  const titles = reply?.stages?.length ? reply.stages.map((stage) => stage.title) : GUIDED_STAGES
  const marked = reply?.stages?.findIndex((stage) => stage.current) ?? -1
  const at = marked >= 0 ? marked : Math.max(0, (reply?.stage_index || steps || 1) - 1) // 0-based: the top card's stage
  const hasNext = Boolean(reply && guidedBandKey(reply.next_band) && !reply.reason)
  return titles.map((title, i) => {
    const stage = reply?.stages?.[i]
    const current = stage ? stage.current : i === at
    const done = stage ? stage.done && !stage.current : i < at
    const state: GuidedPill['state'] = current ? 'current' : done ? 'done' : hasNext && i === at + 1 ? 'next' : 'later'
    return { title, state }
  })
}

/** A guided fact's tag: 'Planned' for a planned value, else '' - no tag (18-Dec / 21-Dec owner: the UI never says
 *  where the data comes from - no real / source / simulated / demo words). */
export function guidedSourceTag(source: string): string {
  return String(source).toLowerCase() === 'planned' ? 'Planned' : ''
}

const GUIDED_KEY = 'mi.graphGuided' // the steps of the last Lifecycle chain (Explore -> Lifecycle opens it again)
let guidedSteps: string[] | undefined // undefined = not read from sessionStorage yet
// the replies of GET /api/graph/lifecycle by their steps (going back a step asks nothing again)
export const guidedReplies = new Map<string, GraphLifecycleReply>()

/** The steps of the last Lifecycle chain in this tab ([] none). */
export function lastGuidedSteps(): string[] {
  if (guidedSteps === undefined) {
    try {
      const raw = window.sessionStorage.getItem(GUIDED_KEY)
      const parsed: unknown = raw ? JSON.parse(raw) : []
      guidedSteps = Array.isArray(parsed) ? parsed.filter((step): step is string => typeof step === 'string') : []
    } catch {
      guidedSteps = []
    }
  }
  return guidedSteps
}

/** Keeps the steps of the Lifecycle chain shown now. */
export function keepGuidedSteps(steps: string[]): void {
  guidedSteps = steps
  try {
    if (steps.length) window.sessionStorage.setItem(GUIDED_KEY, JSON.stringify(steps))
    else window.sessionStorage.removeItem(GUIDED_KEY)
  } catch {
    // storage blocked: kept in memory while the app is open
  }
}

// ---------- the page as the user left it (04-Nov, Vishnu: "if I move to another page it is gone") ----------
// Kept while the user moves around the app, and in this browser tab's sessionStorage so a page refresh keeps it
// too. Reset, sign-out and a lost sign-in forget it - another person signing in in the same tab never sees it.

/** Where a path started on the Browse page: the list of a type (within a node, when "See all" opened it). */
export interface BrowseOrigin {
  type: GraphNodeType
  parent: { id: string; type: GraphNodeType; label: string } | null
}

export interface SavedGraphPage {
  fy: string
  graph: GraphData
  trail: GraphNode[] // the nodes gone into (double-click): the last one is in the middle
  selected: GraphNode | null
  detail: GraphNodeReply | null
  similar: GraphSimilarReply | null
  period: GraphPeriod | null
  message: string
  origin?: BrowseOrigin | null // 09-Dec: the Browse list the path started from (null: a search hit)
  totals?: Record<string, number> // 09-Dec: how many links each band of the top node has in all
}

const SAVE_KEY = 'mi.graphPage.v2' // v2: the path (a v1 page, saved before it, is not read)
let saved: SavedGraphPage | null | undefined // undefined = not read from sessionStorage yet
// the API's node replies (`${fy}|${id}`) and path replies (pathKey): coming back to the page does not ask again
export const graphReplies = new Map<string, GraphNodeReply>()
// "Explain this" replies (`${fy}|${id}`): a node explained once is not asked again while the app is open (AI tokens)
export const graphExplanations = new Map<string, GraphExplainReply>()

/** The page as the user left it, or null. */
export function loadGraphPage(): SavedGraphPage | null {
  if (saved === undefined) {
    try {
      const raw = window.sessionStorage.getItem(SAVE_KEY)
      saved = raw ? (JSON.parse(raw) as SavedGraphPage) : null
    } catch {
      saved = null // storage blocked or a broken value: start empty
    }
  }
  return saved
}

/** Keeps the page as it is now (null = nothing to keep). */
export function saveGraphPage(page: SavedGraphPage | null): void {
  saved = page
  try {
    if (page) window.sessionStorage.setItem(SAVE_KEY, JSON.stringify(page))
    else window.sessionStorage.removeItem(SAVE_KEY)
  } catch {
    // storage full or blocked: still kept in memory while the app is open
  }
}

/** Forgets the page and its cached replies and explanations (Reset, sign-out, a lost sign-in, tests). */
export function forgetGraphPage(): void {
  saveGraphPage(null)
  keepGuidedSteps([])
  guidedReplies.clear()
  bomAnswers.clear()
  graphReplies.clear()
  graphExplanations.clear()
}
