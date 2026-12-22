// 21-Dec: the pure helpers of the end-to-end column lineage (ColumnLineage.tsx; no React, no DOM): the layer columns
// left to right (Files, Bronze, Silver, Gold, Power BI; a pipeline or another item between its neighbours), which
// columns a card shows before "Show all", the lines (column to column, a hidden column's line from / to its card's
// header, a card-to-card line where the catalog has no column links; a line the server matched by column name is
// "inferred", drawn dashed), the whole upstream + downstream path of one
// column, and the curve of a line.
import type {
  CatalogColumnLineage, ColumnLineageColumn, ColumnLineageNode, ColumnRuleRef, LineageLayer,
} from '../catalogTypes'

/** The layer columns, left to right, and their names. */
const LAYER_PLACE: Partial<Record<LineageLayer, number>> = { files: 0, bronze: 1, silver: 2, gold: 3, report: 4 }
const LAYER_NAME: Record<LineageLayer, string> = {
  files: 'Files', bronze: 'Bronze', silver: 'Silver', gold: 'Gold', report: 'Power BI', pipeline: 'Pipelines', other: 'Other',
}
export const layerName = (layer: LineageLayer) => LAYER_NAME[layer] ?? 'Other'

/** A card shows this many columns before "Show all N columns". */
export const ROW_LIMIT = 12

/** The key of one column of one item ("<fqn>|<column>") and of an item's header ("<fqn>|"). */
export const colKey = (node: string, column: string) => `${node}|${column}`
export const headKey = (node: string) => `${node}|`

export interface LayerColumn {
  place: number // 0 files ... 4 Power BI; a pipeline between two layers gets a half place (1.5)
  name: string
  nodes: ColumnLineageNode[]
}

/** Finds an item by its fqn or its id (the lines may use either). */
export function nodeResolver(lineage: CatalogColumnLineage): (idOrFqn: string) => string | null {
  const byFqn = new Set(lineage.nodes.map((n) => n.fqn))
  const byId = new Map(lineage.nodes.map((n) => [n.id, n.fqn]))
  return (x) => (byFqn.has(x) ? x : byId.get(x) ?? null)
}

/** The layer columns: one per layer in flow order; a pipeline or another item goes between its neighbours (the
 *  middle when it has none). In a column: the centre first, then the items with a failed rule, then by name. */
export function layerColumns(lineage: CatalogColumnLineage): LayerColumn[] {
  const find = nodeResolver(lineage)
  const links = [
    ...lineage.node_edges.map((e) => [find(e.from), find(e.to)]),
    ...lineage.column_edges.map((e) => [find(e.from_node), find(e.to_node)]),
  ].filter((p): p is [string, string] => Boolean(p[0] && p[1]))
  const place = new Map<string, number>()
  for (const n of lineage.nodes) {
    const at = LAYER_PLACE[n.layer]
    if (at !== undefined) place.set(n.fqn, at)
  }
  for (const n of lineage.nodes) {
    if (place.has(n.fqn)) continue
    const near = links.flatMap(([a, b]) => (a === n.fqn ? [b] : b === n.fqn ? [a] : []))
      .map((f) => place.get(f)).filter((p): p is number => p !== undefined)
    const ups = links.filter(([, b]) => b === n.fqn).map(([a]) => place.get(a)).filter((p): p is number => p !== undefined)
    const downs = links.filter(([a]) => a === n.fqn).map(([, b]) => place.get(b)).filter((p): p is number => p !== undefined)
    let at = 2
    if (ups.length && downs.length) at = (Math.max(...ups) + Math.min(...downs)) / 2
    else if (ups.length) at = Math.max(...ups) + 0.5
    else if (downs.length) at = Math.min(...downs) - 0.5
    else if (near.length) at = near.reduce((a, b) => a + b, 0) / near.length
    place.set(n.fqn, at)
  }
  const columns = new Map<number, LayerColumn>()
  for (const n of lineage.nodes) {
    const at = place.get(n.fqn) ?? 2
    const known = Number.isInteger(at) ? Object.entries(LAYER_PLACE).find(([, p]) => p === at)?.[0] as LineageLayer | undefined : undefined
    const column = columns.get(at) ?? { place: at, name: known ? layerName(known) : layerName(n.layer), nodes: [] }
    column.nodes.push(n)
    columns.set(at, column)
  }
  const rank = (n: ColumnLineageNode) => (n.fqn === lineage.center ? 0 : n.failed ? 1 : 2)
  return [...columns.values()].sort((a, b) => a.place - b.place).map((c) => ({
    ...c, nodes: [...c.nodes].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)),
  }))
}

/** The columns that have a line (in or out) per item. */
export function linkedColumns(lineage: CatalogColumnLineage): Map<string, Set<string>> {
  const find = nodeResolver(lineage)
  const linked = new Map<string, Set<string>>()
  const add = (node: string | null, column: string) => {
    if (!node) return
    linked.set(node, (linked.get(node) ?? new Set()).add(column))
  }
  for (const e of lineage.column_edges) {
    add(find(e.from_node), e.from_column)
    add(find(e.to_node), e.to_column)
  }
  return linked
}

/** The columns a card shows: all when open or few; else the failed, affected and linked ones first, filled up to
 *  the limit with the others - always in the table's own column order. */
export function shownColumns(node: ColumnLineageNode, linked: Set<string> | undefined, open: boolean, limit = ROW_LIMIT): ColumnLineageColumn[] {
  if (open || node.columns.length <= limit) return node.columns
  const keep = new Set(node.columns.filter((c) => c.failed || c.affected || linked?.has(c.name)).map((c) => c.name))
  for (const c of node.columns) {
    if (keep.size >= limit) break
    keep.add(c.name)
  }
  return node.columns.filter((c) => keep.has(c.name))
}

export interface Wire {
  id: string
  from: string // an anchor: a column row (colKey) or a card header (headKey)
  to: string
  fromNode: string // the two items (their headers take the line when a row is scrolled out of sight)
  toNode: string
  failed: boolean
  inferred: boolean // every column link it draws was matched by column name (drawn dashed)
  pairs: [string, string][] // the column links it draws (colKey -> colKey); none for a card-to-card line
}

/** The lines to draw: each column link from its row to its row (a hidden row: its card's header; the same two ends
 *  are drawn once), and a card-to-card line for each item link without a column link. */
export function wiresOf(lineage: CatalogColumnLineage, shown: (node: string) => Set<string>): Wire[] {
  const find = nodeResolver(lineage)
  const wires = new Map<string, Wire>()
  const withColumns = new Set<string>()
  for (const e of lineage.column_edges) {
    const a = find(e.from_node)
    const b = find(e.to_node)
    if (!a || !b) continue
    withColumns.add(`${a}>${b}`)
    const from = shown(a).has(e.from_column) ? colKey(a, e.from_column) : headKey(a)
    const to = shown(b).has(e.to_column) ? colKey(b, e.to_column) : headKey(b)
    const id = `${from}>${to}`
    const wire = wires.get(id) ?? { id, from, to, fromNode: a, toNode: b, failed: false, inferred: true, pairs: [] }
    wire.failed ||= Boolean(e.failed)
    wire.inferred &&= Boolean(e.inferred)
    wire.pairs.push([colKey(a, e.from_column), colKey(b, e.to_column)])
    wires.set(id, wire)
  }
  for (const e of lineage.node_edges) {
    const a = find(e.from)
    const b = find(e.to)
    if (!a || !b || withColumns.has(`${a}>${b}`)) continue
    const id = `${headKey(a)}>${headKey(b)}`
    const wire = wires.get(id) ?? { id, from: headKey(a), to: headKey(b), fromNode: a, toNode: b, failed: false, inferred: false, pairs: [] }
    wire.failed ||= Boolean(e.failed)
    wires.set(id, wire)
  }
  return [...wires.values()]
}

/** One column's whole path: the columns it comes from (all the way up) and the ones it feeds (all the way down). */
export function pathOf(lineage: CatalogColumnLineage, start: string): Set<string> {
  const find = nodeResolver(lineage)
  const down = new Map<string, string[]>()
  const up = new Map<string, string[]>()
  for (const e of lineage.column_edges) {
    const a = find(e.from_node)
    const b = find(e.to_node)
    if (!a || !b) continue
    const from = colKey(a, e.from_column)
    const to = colKey(b, e.to_column)
    down.set(from, [...(down.get(from) ?? []), to])
    up.set(to, [...(up.get(to) ?? []), from])
  }
  const seen = new Set([start])
  for (const step of [down, up]) {
    const todo = [start]
    const walked = new Set([start])
    while (todo.length) {
      const at = todo.pop()!
      for (const next of step.get(at) ?? []) {
        if (walked.has(next)) continue
        walked.add(next)
        seen.add(next)
        todo.push(next)
      }
    }
  }
  return seen
}

/** Whether a row is out of sight in its scrolled card body (its line then goes to the card's header). */
export function outOfSight(row: Box, body: Box | null): boolean {
  if (!body || body.bottom - body.top <= 0) return false
  const middle = (row.top + row.bottom) / 2
  return middle < body.top || middle > body.bottom
}

/** Whether a line is part of a highlighted path. */
export const wireLit = (wire: Wire, path: Set<string>) => wire.pairs.some(([a, b]) => path.has(a) && path.has(b))

export interface Box { left: number; right: number; top: number; bottom: number }

/** A box measured on screen, relative to the drawing (zero sizes are fine). */
export function boxIn(rect: Box, base: { left: number; top: number }): Box {
  return { left: rect.left - base.left, right: rect.right - base.left, top: rect.top - base.top, bottom: rect.bottom - base.top }
}

/** The curve of a line: from the right edge middle of one box to the left edge middle of the other, flat at both
 *  ends (a smooth S); a line that goes back to the left bends further out. */
export function curve(from: Box, to: Box): string {
  const x1 = from.right
  const y1 = (from.top + from.bottom) / 2
  const x2 = to.left
  const y2 = (to.top + to.bottom) / 2
  const bend = Math.max(32, Math.abs(x2 - x1) / 2)
  const r = (n: number) => Math.round(n * 10) / 10
  return `M ${r(x1)} ${r(y1)} C ${r(x1 + bend)} ${r(y1)}, ${r(x2 - bend)} ${r(y2)}, ${r(x2)} ${r(y2)}`
}

/** The rule a failed column opens: its first failed rule, else its first rule. */
export function mainRule(rules: ColumnRuleRef[]): ColumnRuleRef | null {
  return rules.find((r) => r.status === 'failed') ?? rules[0] ?? null
}

/** The short label of a rule ("R003"), its title when it has no code. */
export const ruleLabel = (rule: ColumnRuleRef) => rule.code || rule.title

/** The numbers above the drawing: failed columns, the items with a failed rule, the columns fed by a failed one. */
export function lineageCounts(lineage: CatalogColumnLineage): { failedColumns: number; failedItems: number; affected: number } {
  return {
    failedColumns: lineage.nodes.reduce((n, node) => n + node.columns.filter((c) => c.failed).length, 0),
    failedItems: lineage.nodes.filter((n) => n.failed || n.table_rules.some((r) => r.status === 'failed') || n.columns.some((c) => c.failed)).length,
    affected: lineage.nodes.reduce((n, node) => n + node.columns.filter((c) => c.affected && !c.failed).length, 0),
  }
}
