// 21-Dec: the Data Catalog page's pure helpers (no React): the words of a rule status and a layer, the dates as the
// page writes them, the default lineage start, the places of the lineage flow chart (files -> bronze -> silver ->
// gold -> Power BI, one column each) and what the page tells its robot.
import type {
  CatalogLayer, CatalogLineage, CatalogOverview, CatalogTableSummary, LineageLayer, LineageNode, RuleStatus,
} from '../catalogTypes'
import type { PageHelpContext } from '../pageHelpApi'

export const STATUS_TEXT: Record<RuleStatus, string> = {
  passed: 'Passed', failed: 'Failed', aborted: 'Aborted', queued: 'Queued', not_run: 'Not run yet',
}
export type BadgeVariant = 'success' | 'destructive' | 'warning' | 'info' | 'secondary'
export const STATUS_VARIANT: Record<RuleStatus, BadgeVariant> = {
  passed: 'success', failed: 'destructive', aborted: 'warning', queued: 'info', not_run: 'secondary',
}

/** A table's layer as the page names it. */
export const LAYER_TEXT: Record<CatalogLayer, string> = { bronze: 'Bronze', silver: 'Silver', gold: 'Gold', other: 'Other' }

/** The columns of the lineage flow chart, left to right, with their names. */
export const FLOW: { layer: LineageLayer; name: string }[] = [
  { layer: 'files', name: 'Files' },
  { layer: 'bronze', name: 'Bronze' },
  { layer: 'silver', name: 'Silver' },
  { layer: 'gold', name: 'Gold' },
  { layer: 'report', name: 'Power BI' },
]
const COLUMN_OF: Partial<Record<LineageLayer, number>> = { files: 0, bronze: 1, silver: 2, gold: 3, report: 4 }

/** "Catalog not connected" and its friends: the sentence of a state. */
export const STATE_TITLE: Record<string, string> = {
  not_connected: 'The data catalog is not connected yet',
  unreachable: 'The data catalog cannot be reached',
  token_refused: 'The data catalog refused the access token',
  forbidden: 'The catalog token may not read this',
  error: 'The data catalog could not be read',
}

/** An ISO time in India time: "20 Dec 2025, 1:30 pm"; '-' for none. */
export function whenText(iso: string | null | undefined): string {
  if (!iso) return '-'
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return '-'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(at)
}

/** "Successful" -> "Successful", "Failed" ... ; '' -> "No run yet". */
export function runText(status: string | null | undefined): string {
  return status ? status.charAt(0).toUpperCase() + status.slice(1) : 'No run yet'
}

/** The lineage start when nothing was picked: a clean silver table (the middle of the flow), else the first table. */
export function defaultLineageStart(tables: CatalogTableSummary[]): string {
  const silver = tables.filter((t) => t.layer === 'silver')
  const clean = silver.find((t) => !/reject/i.test(t.name)) ?? silver[0]
  return (clean ?? tables.find((t) => t.layer === 'bronze') ?? tables[0])?.fqn ?? ''
}

export interface FlowCard {
  id: string // the node's fqn
  node: LineageNode
  column: number
  x: number
  y: number
  center: boolean
}

export interface FlowLayout {
  cards: FlowCard[]
  heads: { name: string; x: number; y: number; column: number }[]
  links: { source: string; target: string; columns: number; pipeline: string | null }[]
  width: number
  height: number
}

export const CARD_W = 170
export const CARD_H = 46
const GAP_X = 70
const GAP_Y = 18
const HEAD_H = 34

/** The places of the flow chart: one column per layer (files, bronze, silver, gold, Power BI); a pipeline or another
 *  entity goes in the column between its neighbours (the middle when it has none). Inside a column the cards are in
 *  name order, the centre first among equals. */
export function flowLayout(lineage: CatalogLineage): FlowLayout {
  const known = new Set(lineage.nodes.map((n) => n.fqn))
  const links = lineage.edges.filter((e) => known.has(e.from) && known.has(e.to))
  const columnOf = new Map<string, number>()
  for (const n of lineage.nodes) {
    const column = COLUMN_OF[n.layer]
    if (column !== undefined) columnOf.set(n.fqn, column)
  }
  for (const n of lineage.nodes) {
    if (columnOf.has(n.fqn)) continue
    const near = links.flatMap((e) => (e.from === n.fqn ? [e.to] : e.to === n.fqn ? [e.from] : []))
      .map((f) => columnOf.get(f)).filter((c): c is number => c !== undefined)
    columnOf.set(n.fqn, near.length ? Math.round(near.reduce((a, b) => a + b, 0) / near.length) : 2)
  }
  const used = [...new Set(columnOf.values())].sort((a, b) => a - b)
  const place = new Map(used.map((column, i) => [column, i]))
  const byColumn = new Map<number, LineageNode[]>()
  for (const n of lineage.nodes) {
    const column = columnOf.get(n.fqn) ?? 2
    byColumn.set(column, [...(byColumn.get(column) ?? []), n])
  }
  const cards: FlowCard[] = []
  let tallest = 0
  for (const [column, nodes] of byColumn) {
    nodes.sort((a, b) => a.title.localeCompare(b.title))
    tallest = Math.max(tallest, nodes.length)
    nodes.forEach((node, row) => {
      cards.push({
        id: node.fqn, node, column, center: node.fqn === lineage.center,
        x: (place.get(column) ?? 0) * (CARD_W + GAP_X) + CARD_W / 2,
        y: HEAD_H + row * (CARD_H + GAP_Y) + CARD_H / 2,
      })
    })
  }
  const heads = used.map((column) => ({
    column, name: FLOW.find((f) => COLUMN_OF[f.layer] === column)?.name ?? 'Other',
    x: (place.get(column) ?? 0) * (CARD_W + GAP_X) + CARD_W / 2, y: 10,
  }))
  return {
    cards, heads,
    links: links.map((e) => ({ source: e.from, target: e.to, columns: e.columns.length, pipeline: e.pipeline })),
    width: Math.max(1, used.length) * (CARD_W + GAP_X) - GAP_X,
    height: HEAD_H + Math.max(1, tallest) * (CARD_H + GAP_Y),
  }
}

/** The column links of the edges into and out of one node: "BRZ_SALES.ORDER_ID -> ORDER_ID". */
export function columnLinks(lineage: CatalogLineage, fqn: string): { from: string; to: string; text: string }[] {
  const names = new Map(lineage.nodes.map((n) => [n.fqn, n.name]))
  const found: { from: string; to: string; text: string }[] = []
  for (const e of lineage.edges) {
    if (e.from !== fqn && e.to !== fqn) continue
    for (const c of e.columns) {
      found.push({
        from: names.get(e.from) ?? e.from, to: names.get(e.to) ?? e.to,
        text: `${names.get(e.from) ?? e.from}.${c.from.join(', ') || '?'} → ${names.get(e.to) ?? e.to}.${c.to}`,
      })
    }
  }
  return found
}

/** What the page tells its robot: the title, the table open in a drawer and the lineage start (the server reads the
 *  catalog itself for the answer - these are only the names the user is looking at) and the KPI lines on screen. */
export function catalogHelpContext(overview: CatalogOverview | null, open: { table?: string; lineage?: string }): PageHelpContext {
  const selection: Record<string, unknown> = {}
  if (open.table) selection.table = open.table
  if (open.lineage) selection.lineage = open.lineage
  const summary: string[] = []
  if (overview?.connected && overview.tables && overview.rules) {
    summary.push(`Tables: ${overview.tables.total}`, `Rules passed: ${overview.rules.passed}`, `Rules failed: ${overview.rules.failed}`)
    if (overview.last_run) summary.push(`Last pipeline run: ${runText(overview.last_run.status)} ${whenText(overview.last_run.at)}`)
  } else if (overview && !overview.connected) {
    summary.push('The data catalog is not connected yet')
  }
  return { title: 'Data Catalog', selection, summary }
}
