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
import type {
  GraphEdge, GraphExplainReply, GraphNode, GraphNodeReply, GraphNodeType, GraphPathState, GraphPeriod, GraphSimilarReply,
} from '../types'

export const MAX_NODES = 150 // more than this is hard to read: the rest is left out with a message
export const NEIGHBOURS = 25 // the top neighbours of each edge type the API sends

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export const EMPTY_GRAPH: GraphData = { nodes: [], edges: [] }

export const TYPE_ORDER: GraphNodeType[] = ['customer', 'product', 'category', 'sales_person', 'state', 'sale_type', 'document']

export const TYPE_COLOURS: Record<GraphNodeType, string> = {
  customer: '#2563EB', // blue
  product: '#16A34A', // green
  category: '#F97316', // orange
  sales_person: '#7C3AED', // purple
  state: '#0D9488', // teal
  sale_type: '#DB2777', // pink
  document: '#64748B', // slate grey
}

export const TYPE_NAMES: Record<GraphNodeType, string> = {
  customer: 'Customer', product: 'Product', category: 'Category', sales_person: 'Sales person',
  state: 'State / country', sale_type: 'Sale type', document: 'Document',
}

export const TYPE_PLURALS: Record<GraphNodeType, string> = {
  customer: 'customers', product: 'products', category: 'categories', sales_person: 'sales people',
  state: 'states / countries', sale_type: 'sale types', document: 'document pages',
}

export const EDGE_NAMES: Record<string, string> = {
  BOUGHT: 'Bought', IN_CATEGORY: 'In category', HANDLED_BY: 'Handled by', IN_STATE: 'In state / country',
  BUYS_AS: 'Buys as', COVERED_BY: 'Covered by', BUYS_LIKE: 'Buys like',
}

/** The bands of the 2D tree under the top card, top to bottom, per type of the top card. A band is the
 *  neighbours of one type ('similar' = the "buys like" customers, 'other' = nodes linked to another card only);
 *  a band not named here comes after these, in TYPE_ORDER. */
export const BAND_ORDER: Record<GraphNodeType, string[]> = {
  customer: ['product', 'sales_person', 'state', 'sale_type', 'similar', 'category', 'document'],
  product: ['category', 'customer', 'document'],
  category: ['product', 'document', 'customer'],
  sales_person: ['customer'],
  state: ['customer'],
  sale_type: ['customer'],
  document: ['category', 'product'],
}

/** 'Customers', 'Similar customers', 'Other links': a band's caption (without its count). */
export function bandName(band: string): string {
  if (band === 'similar') return 'Similar customers'
  if (band === 'other') return 'Other links'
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

/** Whether this node can be the next step of the path (a double-click / Open): its type is still offered and the
 *  path has not ended. Otherwise it opens on its own (a new path). */
export function canExtendPath(path: GraphNode[], node: GraphNode, state?: GraphPathState): boolean {
  if (!path.length || state === 'end' || state === 'empty') return false
  return pathLeft(path.map((step) => step.type)).includes(node.type)
}

/** Whether the Browse page can list this type within the path ("See all" of a band): any type the path offers. */
export function canBrowseInPath(type: string, pathTypes: GraphNodeType[]): boolean {
  return pathTypes.length > 0 && pathLeft(pathTypes).includes(type as GraphNodeType)
}

/** The key of a path's reply in graphReplies ('2627|path|customer:16|sales_person:5'). */
export function pathKey(fy: string, ids: string[]): string {
  return `${fy}|path|${ids.join('|')}`
}

/** 'Bought · products (25 of 453)': the heading of one group of links in the side panel. */
export function groupTitle(edge: string, type: GraphNodeType, shown: number, total: number): string {
  const count = shown < total ? `top ${shown} of ${total}` : String(total)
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
  graphReplies.clear()
  graphExplanations.clear()
}
