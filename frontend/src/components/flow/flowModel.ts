// 22-Dec owner: the shared lineage diagram (LineageFlow.tsx) - its data model and the pure parts: which items a
// direction shows, the path through an item, grouping big stages (never more than about 60 cards) and the layout in
// fixed stage columns, left to right in the order the data flows. Used by the Data Catalog lineage (catalogFlow.ts)
// and later the product trace. No React here, so all of it is unit-tested.

export type FlowStatus = 'failed' | 'warning' | 'normal'
export type FlowDirection = 'backward' | 'forward' | 'both'

/** A row inside a card (a table's column), shown when the card is opened. */
export interface FlowPort {
  id: string
  label: string
  sub?: string
  status: FlowStatus
  badges?: string[] // e.g. the rule codes (R003)
}

export interface FlowItem {
  id: string
  type: string // a key of the diagram's types (its icon and colour)
  label: string
  fact?: string // the one key fact under the name
  stage: number // the column (rank): the order the data flows
  status: FlowStatus
  statusText?: string // e.g. "Affected"
  count?: { n: number; text: string } // a red count, e.g. "2 failed rules"
  ports?: FlowPort[]
  more?: { before?: boolean; after?: boolean } // the chain goes on past the drawn steps
  centrable?: boolean
  meta?: Record<string, string>
  group?: string[] // a group card: the ids it stands for
}

export interface FlowLink {
  id: string
  from: string
  to: string
  status: FlowStatus
  dashed?: boolean
  fromPort?: string
  toPort?: string
}

export interface FlowStage { rank: number; label: string }

export interface FlowGraph {
  start: string
  items: FlowItem[]
  links: FlowLink[] // item to item
  portLinks: FlowLink[] // port to port (shown only for an opened card)
  stages: FlowStage[]
}

export const MOST_CARDS = 60
export const CARD_W = 232
export const CARD_H = 84
export const PORT_H = 26
export const PORTS_SHOWN = 12
export const GAP_X = 120
export const GAP_Y = 18

const RANK: Record<FlowStatus, number> = { failed: 0, warning: 1, normal: 2 }
export const worst = (a: FlowStatus, b: FlowStatus): FlowStatus => (RANK[a] <= RANK[b] ? a : b)

function neighbours(links: FlowLink[], way: 'before' | 'after') {
  const out = new Map<string, string[]>()
  for (const l of links) {
    const [a, b] = way === 'before' ? [l.to, l.from] : [l.from, l.to]
    out.set(a, [...(out.get(a) ?? []), b])
  }
  return out
}

/** Every id reached from the start going backward (where it came from) or forward (where it went). */
export function reach(start: string, links: FlowLink[], way: 'before' | 'after'): Set<string> {
  const next = neighbours(links, way)
  const seen = new Set<string>()
  const todo = [start]
  while (todo.length) {
    for (const n of next.get(todo.pop()!) ?? []) {
      if (!seen.has(n) && n !== start) { seen.add(n); todo.push(n) }
    }
  }
  return seen
}

/** The part of the graph a direction shows: Backward = the start and where it came from, Forward = the start and
 *  where it went, Both = everything read. */
export function byDirection(graph: FlowGraph, direction: FlowDirection): FlowGraph {
  if (direction === 'both') return graph
  const keep = reach(graph.start, graph.links, direction === 'backward' ? 'before' : 'after')
  keep.add(graph.start)
  const items = graph.items.filter((i) => keep.has(i.id))
  const both = (l: FlowLink) => keep.has(l.from) && keep.has(l.to)
  return { ...graph, items, links: graph.links.filter(both), portLinks: graph.portLinks.filter(both) }
}

/** The full path through an item (where it came from and where it went): its ids and the links on it. */
export function pathThrough(id: string, links: FlowLink[]): { ids: Set<string>; links: Set<string> } {
  const before = reach(id, links, 'before')
  const after = reach(id, links, 'after')
  const up = new Set([...before, id])
  const down = new Set([...after, id])
  const on = links.filter((l) => (up.has(l.from) && up.has(l.to)) || (down.has(l.from) && down.has(l.to)))
  return { ids: new Set([...up, ...down]), links: new Set(on.map((l) => l.id)) }
}

/** The order of the cards in a stage: the start, then problems, then by name. */
export function cardOrder(start: string) {
  return (a: FlowItem, b: FlowItem) =>
    Number(b.id === start) - Number(a.id === start) || RANK[a.status] - RANK[b.status] || a.label.localeCompare(b.label)
}

/** At most `most` cards: the biggest stages (not opened ones) fold their ordinary items into one group card
 *  ("152 items") until it fits; the start and items with a problem always stay. Links to folded items go to the group. */
export function groupItems(graph: FlowGraph, opened: Set<number>, most = MOST_CARDS): FlowGraph {
  if (graph.items.length <= most) return graph
  const byStage = new Map<number, FlowItem[]>()
  for (const i of graph.items) byStage.set(i.stage, [...(byStage.get(i.stage) ?? []), i])
  let total = graph.items.length
  const folded = new Map<string, string>() // item id -> group id
  const groups: FlowItem[] = []
  const stages = [...byStage.entries()].filter(([rank]) => !opened.has(rank)).sort((a, b) => b[1].length - a[1].length)
  for (const [rank, items] of stages) {
    if (total <= most) break
    const sorted = [...items].sort(cardOrder(graph.start))
    const special = (i: FlowItem) => i.id === graph.start || i.status !== 'normal'
    const others = sorted.filter((i) => !special(i)).slice(0, 3)
    const keep = sorted.filter((i) => special(i) || others.includes(i))
    const fold = sorted.filter((i) => !keep.includes(i))
    if (fold.length < 2) continue
    const id = `group:${rank}`
    for (const i of fold) folded.set(i.id, id)
    groups.push({ id, type: 'group', label: `${fold.length} items`, fact: 'Click to show them', stage: rank,
      status: 'normal', group: fold.map((i) => i.id) })
    total -= fold.length - 1
  }
  if (!groups.length) return graph
  const to = (id: string) => folded.get(id) ?? id
  const fold = (links: FlowLink[], ports: boolean) => {
    const out = new Map<string, FlowLink>()
    for (const l of links) {
      const [a, b] = [to(l.from), to(l.to)]
      if (a === b) continue
      if (ports && (a !== l.from || b !== l.to)) continue // a column link of a folded item is not drawn
      const key = ports ? l.id : `${a}>${b}`
      const had = out.get(key)
      out.set(key, had ? { ...had, status: worst(had.status, l.status), dashed: had.dashed && l.dashed }
        : { ...l, id: ports ? l.id : `${a}>${b}`, from: a, to: b })
    }
    return [...out.values()]
  }
  return { ...graph, items: [...graph.items.filter((i) => !folded.has(i.id)), ...groups],
    links: fold(graph.links, false), portLinks: fold(graph.portLinks, true) }
}

// 22-Dec owner: column paths - the lineage of one row (a table's column) through every card. A row is
// portKey(item, port); the column links are walked with a PortIndex built once per graph, so a hover only walks
// its own path.
const SEP = '\u0001'
export const portKey = (item: string, port: string) => `${item}${SEP}${port}`
export const splitPortKey = (key: string): [string, string] => {
  const at = key.indexOf(SEP)
  return [key.slice(0, at), key.slice(at + 1)]
}

/** The column links by their two ends (for walking a column's path). */
export interface PortIndex { next: Map<string, FlowLink[]>; prev: Map<string, FlowLink[]> }

export function portIndex(portLinks: FlowLink[]): PortIndex {
  const next = new Map<string, FlowLink[]>()
  const prev = new Map<string, FlowLink[]>()
  for (const l of portLinks) {
    if (!l.fromPort || !l.toPort) continue
    const a = portKey(l.from, l.fromPort)
    const b = portKey(l.to, l.toPort)
    next.set(a, [...(next.get(a) ?? []), l])
    prev.set(b, [...(prev.get(b) ?? []), l])
  }
  return { next, prev }
}

/** A column path: its rows (portKey), its column links (ids), the cards it touches and the card pairs
 *  ("from>to") its links join - so a folded card's line can be marked too. */
export interface PortPath { ports: Set<string>; links: Set<string>; items: Set<string>; pairs: Set<string> }

function walk(starts: string[], index: PortIndex, way: 'before' | 'after', out: PortPath) {
  const seen = new Set<string>(starts)
  const todo = [...starts]
  while (todo.length) {
    const key = todo.pop()!
    for (const l of (way === 'after' ? index.next : index.prev).get(key) ?? []) {
      out.links.add(l.id)
      out.pairs.add(`${l.from}>${l.to}`)
      const other = way === 'after' ? portKey(l.to, l.toPort!) : portKey(l.from, l.fromPort!)
      if (!seen.has(other)) { seen.add(other); todo.push(other) }
    }
  }
  for (const key of seen) { out.ports.add(key); out.items.add(splitPortKey(key)[0]) }
}

const emptyPath = (): PortPath => ({ ports: new Set(), links: new Set(), items: new Set(), pairs: new Set() })

/** Red: from every row that failed a rule, every column link downstream through every card to the end - the rows
 *  that carry a failed column and the links between them. */
export function failedPath(graph: FlowGraph, index: PortIndex = portIndex(graph.portLinks)): PortPath {
  const starts = graph.items.flatMap((i) => (i.ports ?? []).filter((p) => p.status === 'failed').map((p) => portKey(i.id, p.id)))
  const out = emptyPath()
  if (starts.length) walk(starts, index, 'after', out)
  return out
}

/** One row's full lineage: where it came from and where it went (not side branches), through every card. */
export function columnPath(item: string, port: string, index: PortIndex): PortPath {
  const out = emptyPath()
  const start = portKey(item, port)
  walk([start], index, 'before', out)
  walk([start], index, 'after', out)
  return out
}

/** A path's rows by card: item id -> its port ids. */
export function portsByItem(path: PortPath): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>()
  for (const key of path.ports) {
    const [item, port] = splitPortKey(key)
    const had = out.get(item)
    if (had) had.add(port)
    else out.set(item, new Set([port]))
  }
  return out
}

/** A path's card pairs as the drawn (maybe folded) cards join them: a folded item stands for its group card. */
export function shownPairs(pairs: Set<string>, items: FlowItem[]): Set<string> {
  const groupOf = new Map<string, string>()
  for (const i of items) for (const member of i.group ?? []) groupOf.set(member, i.id)
  if (!groupOf.size) return pairs
  const out = new Set<string>()
  for (const p of pairs) {
    const [a, b] = p.split('>')
    const [x, y] = [groupOf.get(a) ?? a, groupOf.get(b) ?? b]
    if (x !== y) out.add(`${x}>${y}`)
  }
  return out
}

/** The rows an opened card shows: failed rows first, then rows that carry a failed column (red), other problems,
 *  then the ones with a link, then the rest (at most PORTS_SHOWN). */
export function shownPorts(item: FlowItem, linked: Set<string>, red: Set<string> = new Set(), all = false): FlowPort[] {
  const ports = item.ports ?? []
  const level = (p: FlowPort) => (p.status === 'failed' ? 0 : red.has(p.id) ? 1 : p.status === 'warning' ? 2 : 3)
  const score = (p: FlowPort) => level(p) * 2 + (linked.has(p.id) ? 0 : 1)
  const sorted = [...ports].sort((a, b) => score(a) - score(b))
  return all ? sorted : sorted.slice(0, PORTS_SHOWN)  // all: "+ N more columns" clicked
}

export function cardHeight(item: FlowItem, open: boolean, shown: number): number {
  if (!open || !item.ports?.length) return CARD_H
  return CARD_H + 8 + shown * PORT_H + (item.ports.length > Math.min(shown, PORTS_SHOWN) ? PORT_H : 0)
}

export interface Placed { x: number; y: number; h: number; column: number }

/** Fixed stage columns left to right; in a column the cards in cardOrder, the column centred on the middle line. */
export function layout(graph: FlowGraph, heights: (item: FlowItem) => number): { at: Map<string, Placed>; columns: { rank: number; x: number; top: number }[] } {
  const ranks = [...new Set(graph.items.map((i) => i.stage))].sort((a, b) => a - b)
  const at = new Map<string, Placed>()
  const columns: { rank: number; x: number; top: number }[] = []
  ranks.forEach((rank, column) => {
    const items = graph.items.filter((i) => i.stage === rank).sort(cardOrder(graph.start))
    const hs = items.map(heights)
    const total = hs.reduce((a, b) => a + b, 0) + GAP_Y * Math.max(0, items.length - 1)
    let y = -total / 2
    const x = column * (CARD_W + GAP_X)
    items.forEach((item, n) => {
      at.set(item.id, { x, y, h: hs[n], column })
      y += hs[n] + GAP_Y
    })
    columns.push({ rank, x, top: -total / 2 })
  })
  return { at, columns }
}
