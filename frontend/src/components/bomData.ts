// 15-Dec: the Bill of materials and Supply pages' addresses, and the links they make to the Production page (by
// address only: /production?tab=orders&order= and ?tab=serials&product=).
import type { BomNode } from '../bomTypes'

export interface BomTo {
  product?: string
  date?: string
  qty?: string
  order?: string
}

/** /bom[?product=FG00849][&date=YYYY-MM-DD][&qty=N][&order=PO-..] - empty values are not written. */
export function bomPath(to: BomTo = {}): string {
  const search = new URLSearchParams()
  for (const key of ['product', 'date', 'qty', 'order'] as const) {
    const value = (to[key] ?? '').trim()
    if (value) search.set(key, value)
  }
  const text = search.toString()
  return text ? `/bom?${text}` : '/bom'
}

export interface SupplyTo {
  path?: string
  status?: string
  q?: string
  lot?: string
  osp?: string
}

/** /supply[?path=buy|outside_process|direct][&status=open|closed][&q=..][&lot=LOT-..|&osp=OSP-..]. */
export function supplyPath(to: SupplyTo = {}): string {
  const search = new URLSearchParams()
  for (const key of ['path', 'status', 'q', 'lot', 'osp'] as const) {
    const value = (to[key] ?? '').trim()
    if (value) search.set(key, value)
  }
  const text = search.toString()
  return text ? `/supply?${text}` : '/supply'
}

/** The Production page's Orders tab (one order's frozen BOM when an order is named). */
export const productionOrdersLink = (order?: string | null) =>
  (order ? `/production?tab=orders&order=${encodeURIComponent(order)}` : '/production?tab=orders')

/** The Production page's Serials tab (the pumps of one product when a product is named). */
export const productionSerialsLink = (product?: string | null) =>
  (product ? `/production?tab=serials&product=${encodeURIComponent(product)}` : '/production?tab=serials')

/** A tree node's key: the item codes from the top down to it (an item can sit under two parents). */
export const nodeKey = (path: string[]) => path.join('>')

/** Every key of a tree whose node has children, down to depth `upTo` (0 = the top only; Infinity = all). */
export function openKeys(node: BomNode | null, upTo = Infinity): Set<string> {
  const keys = new Set<string>()
  const walk = (n: BomNode, path: string[], depth: number) => {
    const here = [...path, n.item_code]
    if (n.children.length && depth <= upTo) keys.add(nodeKey(here))
    n.children.forEach((c) => walk(c, here, depth + 1))
  }
  if (node) walk(node, [], 0)
  return keys
}

export interface FlatNode {
  node: BomNode
  key: string
  depth: number
}

/** The rows of a tree as they show: a node's children only when its key is open. */
export function visibleRows(node: BomNode | null, open: Set<string>): FlatNode[] {
  const rows: FlatNode[] = []
  const walk = (n: BomNode, path: string[], depth: number) => {
    const here = [...path, n.item_code]
    const key = nodeKey(here)
    rows.push({ node: n, key, depth })
    if (open.has(key)) n.children.forEach((c) => walk(c, here, depth + 1))
  }
  if (node) walk(node, [], 0)
  return rows
}
