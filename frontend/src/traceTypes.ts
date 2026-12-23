// 19-Dec (trace step 3): the replies of the trace of the digital thread (portal/graph_trace.py - its docstring has
// the shapes; docs_design/graph_trace.md). Read-only, no AI call.

export type TraceDirection = 'backward' | 'forward'
export type TraceStartType = 'serial' | 'lot' | 'supplier' | 'work_centre' | 'plan' | 'claim' | 'ticket' | 'nc'
export type TraceRankKind = 'supplier' | 'work_centre' | 'lot' | 'defect' | 'item'
export type TraceMeasure = 'nc' | 'claim'

/** A record of the trace: 'serial:SN-TP-1442-005', 'lot:LOT-…', 'customer:69' (a real customer) … */
export interface TraceNode {
  id: string
  type: string // serial, lot, supplier, work_centre, plan, claim, ticket, nc, inspection, shipment, customer, ...
  type_name: string // 'Pump serial', 'Material lot' ...
  key: string
  label: string
  sub: string
  stage?: string
  simulated?: boolean // kept by the API; the page never says so (18-Dec owner decision)
  kind?: string
  item_kind?: string // 23-Dec: a ranked item: what it is ('machined_part': graphData.lookOf)
  data?: Record<string, unknown>
}

/** What opens a hop's group: the next page (offset null at the end). */
export interface TraceExpand {
  start: string
  direction: TraceDirection
  hop: string
  offset: number | null
  limit: number
  from: string | null
  to: string | null
  parent: string // the start's id or 'hop:<name>'
  parent_ids: string[]
  filter: string
  url: string
}

export interface TraceHop {
  hop: string // its name: 'other_pumps'
  step: number
  title: string // 'other pumps built with the same lot'
  from: string // the start's id or 'hop:<name>' (the group of an earlier hop)
  from_ids: string[]
  to: string // the type it reaches
  link: string
  via: string // tables and columns (never shown: the API's "why")
  sql: string
  filter: string // in words ('run 01-Oct-2026 to 31-Oct-2026')
  count: number
  offset: number
  limit: number
  shown: number
  has_more: boolean
  items: TraceNode[] // ONE page
  totals: Record<string, unknown> // e.g. {pumps_shipped: 84}, the top defect codes, the failed checks
  group: { id: string; type: string; label: string; count: number; simulated?: boolean }
  expand: TraceExpand
}

export interface TracePathStep {
  step: number
  hop: string
  from: string
  to: string
  link: string
  via: string
  sql: string
  count: number
  ids: string[]
}

export interface TracePeriod {
  from: string
  to: string
  default: boolean // the 30 days up to the newest record (no from / to given)
}

export interface TraceReply {
  start: TraceNode
  direction: TraceDirection
  period: TracePeriod | null // only a supplier / work centre start
  hops: TraceHop[]
  path: TracePathStep[]
  summary: { counts: Record<string, number>; text: string }
  notes: string[]
  as_of: string | null
}

export interface TraceRankItem {
  rank: number
  node: TraceNode
  count: number
  share: number // % of the period's records
}

export interface TraceRankReply {
  kind: TraceRankKind
  measure: TraceMeasure
  period: { from: string | null; to: string | null }
  items: TraceRankItem[]
  count: number // how many ranked in all
  measured: number // records in the period
  unlinked: number // records without that link
  offset: number
  limit: number
  has_more: boolean
  path: TracePathStep[]
  summary: { text: string }
  as_of: string | null
}

export interface TraceFindReply {
  q: string
  type: string // '' or the one type looked at ('claim:CLM-0' -> 'claim')
  results: TraceNode[]
  counts: Record<string, number>
  hint: string
}
