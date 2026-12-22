// 22-Dec owner: the Data Catalog lineage for the shared diagram (flow/LineageFlow.tsx) - the column lineage reply
// (/api/catalog/column-lineage/<fqn>) as stages, cards and links. Stages in the order the data flows: Files -> Bronze ->
// Silver -> Gold -> Power BI (a pipeline / other item just after the items it reads). Item links are OpenMetadata's
// own (solid); column links are drawn when a card is opened - solid when OpenMetadata has them, dashed when they were
// only matched by column name. A card counts its failed rules in red; one that only gets data from a failed item is
// amber ("Affected"). A card 3 steps out whose chain goes on has "more": mergeLineage adds the next steps.
import { ChartColumn, FileSpreadsheet, Table2, Workflow } from 'lucide-react'
import type { CatalogColumnLineage, ColumnLineageNode } from '../catalogTypes'
import type { FlowGraph, FlowItem, FlowLink, FlowStatus } from './flow/flowModel'
import type { FlowType } from './flow/LineageFlow'

export const CATALOG_TYPES: Record<string, FlowType> = {
  table: { label: 'Table', icon: Table2, colour: '--blue' },
  file: { label: 'File', icon: FileSpreadsheet, colour: '--green' },
  powerbi: { label: 'Power BI', icon: ChartColumn, colour: '--purple' },
  pipeline: { label: 'Pipeline / other', icon: Workflow, colour: '--muted' },
}

export const CATALOG_LINE_LEGEND = [
  { dashed: false, label: 'OpenMetadata link' },
  { dashed: true, label: 'Matched by column name only' },
]

/** 22-Dec owner: the red rows / lines - a column that failed a rule, followed downstream through every table. */
export const CATALOG_RED_TEXT = 'Red: carries a column that failed a rule'

const RANK: Record<string, number> = { files: 0, bronze: 1, silver: 2, gold: 3, report: 4 }
const STAGE_LABEL: Record<string, string> = { files: 'Files', bronze: 'Bronze', silver: 'Silver', gold: 'Gold', report: 'Power BI', pipeline: 'Pipelines', other: 'Other' }

export function typeKey(n: ColumnLineageNode): string {
  const kind = n.type.toLowerCase()
  if (kind === 'table') return n.layer === 'files' ? 'file' : 'table'
  if (kind === 'container' || n.layer === 'files') return 'file'
  if (n.layer === 'report' || ['dashboarddatamodel', 'chart', 'dashboard'].includes(kind)) return 'powerbi'
  return 'pipeline'
}

function fact(n: ColumnLineageNode): string {
  const kind = n.type.toLowerCase()
  const cols = n.columns.length ? `${n.columns.length} column${n.columns.length === 1 ? '' : 's'}` : ''
  const what = kind === 'container' || n.layer === 'files' ? 'Excel file'
    : kind === 'dashboarddatamodel' ? 'Power BI table'
      : kind === 'chart' ? 'Power BI chart'
        : kind === 'dashboard' ? 'Report page'
          : kind === 'pipeline' ? 'Pipeline'
            : kind === 'table' ? '' : n.type
  return [what, cols].filter(Boolean).join(' · ') || 'No columns in the catalog'
}

/** The failed rules on an item (on the whole table and on its columns), each once. */
export function failedRules(n: ColumnLineageNode) {
  const seen = new Map<string, { fqn: string; code: string; title: string; column: string | null }>()
  for (const r of n.table_rules) if (!seen.has(r.fqn)) seen.set(r.fqn, { fqn: r.fqn, code: r.code, title: r.title, column: null })
  for (const c of n.columns) for (const r of c.rules) if (!seen.has(r.fqn)) seen.set(r.fqn, { fqn: r.fqn, code: r.code, title: r.title, column: c.name })
  return [...seen.values()]
}

/** The stage of each node: its layer's place; a pipeline / other item just after the items that feed it. */
function ranks(reply: CatalogColumnLineage): Map<string, number> {
  const out = new Map<string, number>()
  for (const n of reply.nodes) if (n.layer in RANK) out.set(n.fqn, RANK[n.layer])
  for (const n of reply.nodes) {
    if (out.has(n.fqn)) continue
    const before = reply.node_edges.filter((e) => e.to === n.fqn).map((e) => out.get(e.from)).filter((r): r is number => r !== undefined)
    out.set(n.fqn, before.length ? Math.max(...before) + 0.5 : 5)
  }
  return out
}

export function catalogGraph(reply: CatalogColumnLineage): FlowGraph {
  const rank = ranks(reply)
  const byFqn = new Map(reply.nodes.map((n) => [n.fqn, n]))
  const items: FlowItem[] = reply.nodes.map((n) => {
    const rules = failedRules(n)
    const status: FlowStatus = n.failed || rules.length ? 'failed' : n.affected ? 'warning' : 'normal'
    return {
      id: n.fqn, type: typeKey(n), label: n.title || n.name, fact: fact(n), stage: rank.get(n.fqn) ?? 5, status,
      statusText: status === 'warning' ? 'Affected' : undefined,
      count: rules.length ? { n: rules.length, text: `${rules.length} failed rule${rules.length === 1 ? '' : 's'}` } : undefined,
      ports: n.columns.map((c) => ({
        id: c.name, label: c.name, sub: c.data_type || undefined,
        status: c.failed ? 'failed' : c.affected ? 'warning' : 'normal', badges: c.rules.map((r) => r.code),
      })),
      more: n.more_upstream || n.more_downstream ? { before: !!n.more_upstream, after: !!n.more_downstream } : undefined,
      centrable: n.centrable, meta: { type: n.type, name: n.name, service: n.service, layer: n.layer },
    }
  })
  const nodeStatus = (fqn: string): FlowStatus => {
    const n = byFqn.get(fqn)
    return !n ? 'normal' : n.failed ? 'failed' : n.affected ? 'warning' : 'normal'
  }
  const links: FlowLink[] = reply.node_edges.map((e) => ({ id: `${e.from}>${e.to}`, from: e.from, to: e.to, status: nodeStatus(e.from) }))
  const portLinks: FlowLink[] = reply.column_edges.map((e) => {
    const col = byFqn.get(e.from_node)?.columns.find((c) => c.name === e.from_column)
    return {
      id: `${e.from_node}|${e.from_column}>${e.to_node}|${e.to_column}`, from: e.from_node, to: e.to_node,
      fromPort: e.from_column, toPort: e.to_column, dashed: !!e.inferred,
      status: col?.failed ? 'failed' : col?.affected ? 'warning' : 'normal',
    }
  })
  const stages = [...new Map(reply.nodes.map((n) => [rank.get(n.fqn) ?? 5, STAGE_LABEL[n.layer] ?? 'Other'])).entries()]
    .map(([r, label]) => ({ rank: r, label }))
  return { start: reply.center ?? reply.nodes[0]?.fqn ?? '', items, links, portLinks, stages }
}

/** The next steps of an edge card (its own column lineage) added to what is drawn: new items and links; the card's
 *  "more" that way is done; an item in both keeps "more" only when both say so; "affected" is worked out again. */
export function mergeLineage(base: CatalogColumnLineage, extra: CatalogColumnLineage, from: string, way: 'before' | 'after'): CatalogColumnLineage {
  const extraBy = new Map(extra.nodes.map((n) => [n.fqn, n]))
  const known = new Set(base.nodes.map((n) => n.fqn))
  const nodes: ColumnLineageNode[] = base.nodes.map((n) => {
    const e = extraBy.get(n.fqn)
    const up = e ? !!n.more_upstream && !!e.more_upstream : !!n.more_upstream
    const down = e ? !!n.more_downstream && !!e.more_downstream : !!n.more_downstream
    return {
      ...n, failed: n.failed || !!e?.failed,
      more_upstream: n.fqn === from && way === 'before' ? false : up,
      more_downstream: n.fqn === from && way === 'after' ? false : down,
    }
  })
  for (const n of extra.nodes) if (!known.has(n.fqn)) nodes.push({ ...n })
  const pair = new Set(base.node_edges.map((e) => `${e.from}>${e.to}`))
  const node_edges = [...base.node_edges, ...extra.node_edges.filter((e) => !pair.has(`${e.from}>${e.to}`))]
  const colKey = (e: CatalogColumnLineage['column_edges'][number]) => `${e.from_node}|${e.from_column}>${e.to_node}|${e.to_column}`
  const cols = new Set(base.column_edges.map(colKey))
  const column_edges = [...base.column_edges, ...extra.column_edges.filter((e) => !cols.has(colKey(e)))]
  // affected again over the whole drawing: every item reached from a failed one
  const after = new Map<string, string[]>()
  for (const e of node_edges) after.set(e.from, [...(after.get(e.from) ?? []), e.to])
  const affected = new Set<string>()
  const todo = nodes.filter((n) => n.failed).map((n) => n.fqn)
  while (todo.length) for (const t of after.get(todo.pop()!) ?? []) if (!affected.has(t)) { affected.add(t); todo.push(t) }
  const merged = nodes.map((n) => ({ ...n, affected: affected.has(n.fqn) || !!n.affected }))
  const bad = new Set(merged.filter((n) => n.failed || n.affected).map((n) => n.fqn))
  return {
    ...base, nodes: merged, node_edges: node_edges.map((e) => ({ ...e, failed: bad.has(e.from) })), column_edges,
    notes: [...new Set([...(base.notes ?? []), ...(extra.notes ?? [])])],
  }
}
