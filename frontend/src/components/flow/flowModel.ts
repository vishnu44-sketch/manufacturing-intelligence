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

/** The rows an opened card shows: problems first, then the ones with a link, then the rest (at most PORTS_SHOWN). */
export function shownPorts(item: FlowItem, linked: Set<string>): FlowPort[] {
  const ports = item.ports ?? []
  const score = (p: FlowPort) => RANK[p.status] * 2 + (linked.has(p.id) ? 0 : 1)
  return [...ports].sort((a, b) => score(a) - score(b)).slice(0, PORTS_SHOWN)
}

export function cardHeight(item: FlowItem, open: boolean, shown: number): number {
  if (!open || !item.ports?.length) return CARD_H
  return CARD_H + 8 + shown * PORT_H + (item.ports.length > shown ? PORT_H : 0)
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
