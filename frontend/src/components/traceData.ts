// 19-Dec (trace step 3, the owner's plan): the pure part of the Knowledge graph's TRACE search - no React.
//  - The address (/graph?trace=claim:CLM-00683&dir=forward&open=other_pumps&from=2026-10&to=2026-10; /graph?trace=
//    alone = the trace start page with the ranking, ?rank=supplier&measure=claim&from=2026): reload and Back keep the
//    start, the direction, the groups opened and the period.
//  - The start: an id typed or picked ('claim:CLM-00683', or 'CLM-00683' - its type read from its head: SN- serial,
//    LOT- lot, SUP supplier, a work centre code, PO- production order, CLM- claim, TKT- ticket, NC- nonconformance);
//    the direction a start type begins with (where it came from / where it went).
//  - The drawing (traceLayout): one column per depth of the hops (the start on the left; a hop hangs under the hop it
//    starts from), each hop ONE card - its group ("84 pumps") or, for a hop of one record, that record. A group opens
//    under its card: the first page (the reply's own items, more with Show more); a hop of at most AUTO_OPEN records
//    is drawn open. Never more than VISIBLE_CAP cards: what does not fit stays in its group ("+N more").
//  - The path (pathSteps): the hops in order with their counts - Claim CLM-00683 › Lot LOT-… › Supplier … › 84 pumps.
//  - The facts of a record (its data as KPI tiles) and what the page assistant is told (traceHelpContext).
// The words shown never say demo / simulated / synthetic (18-Dec owner decision: plain()).
import type { PageHelpContext } from '../pageHelpApi'
import type {
  TraceDirection, TraceHop, TraceMeasure, TraceNode, TraceRankKind, TraceReply, TraceStartType,
} from '../traceTypes'
import { type GraphLook, LOOK_COLOURS, TYPE_COLOURS } from './graphData'

export const TRACE_START_TYPES: TraceStartType[] = ['serial', 'lot', 'supplier', 'work_centre', 'plan', 'claim', 'ticket', 'nc']
const ALIASES: Record<string, TraceStartType> = {
  order: 'plan', production_order: 'plan', wc: 'work_centre', workcentre: 'work_centre', 'work-centre': 'work_centre',
  ncr: 'nc', warranty_claim: 'claim', service_ticket: 'ticket',
}
export const START_NAMES: Record<TraceStartType, string> = {
  serial: 'Pump serial', lot: 'Material lot', supplier: 'Supplier', work_centre: 'Work centre', plan: 'Production order',
  claim: 'Warranty claim', ticket: 'Service ticket', nc: 'Nonconformance',
}
export const TRACE_HINT = 'Ids look like SN-… · LOT-… · SUP… · CNC-MC01 · PO-… · CLM-… · TKT-… · NC-…'
export const TRACE_PLACEHOLDER = 'A serial, lot, supplier, work centre, order, claim, ticket or NC - e.g. CLM-00683'
export const KEY = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$/
export const BAD_KEY = 'An id is letters, digits and - . _ / (at most 40) - e.g. SN-TP-1442-005, LOT-PP-BRG-L-001, CLM-00683.'
export const VISIBLE_CAP = 60 // cards drawn at most (the rest stay in their group)
export const AUTO_OPEN = 3 // a hop of at most this many records is drawn open
const FORWARD_FIRST = new Set<string>(['lot', 'supplier', 'work_centre'])
const PERIOD_TYPES = new Set<string>(['supplier', 'work_centre'])
export const DAY_PATTERN = /^\d{4}(?:-\d{2}(?:-\d{2})?)?$/ // a period's day: YYYY, YYYY-MM or YYYY-MM-DD
const HOP_NAME = /^[a-z_]{1,30}$/

export const RANK_KINDS: TraceRankKind[] = ['supplier', 'work_centre', 'lot', 'defect', 'item']
export const RANK_NAMES: Record<TraceRankKind, string> = {
  supplier: 'Suppliers', work_centre: 'Work centres', lot: 'Lots', defect: 'Defect codes', item: 'Items',
}
export const MEASURE_NAMES: Record<TraceMeasure, string> = { nc: 'Nonconformances', claim: 'Warranty claims' }
export const DIRECTION_WORDS: Record<TraceDirection, { name: string; hint: string }> = {
  backward: { name: 'Backward', hint: 'where it came from' },
  forward: { name: 'Forward', hint: 'where it went' },
}

// one colour per record type: the Knowledge graph's own (graphData.TYPE_COLOURS) for the types it has; the trace's own
// types take the colours of the sales types a trace never draws (product, category, state ...) - a card always says
// its type in words too, so a colour is never the only sign
export const TRACE_COLOURS: Record<string, string> = {
  serial: TYPE_COLOURS.serial, supplier: TYPE_COLOURS.supplier, plan: TYPE_COLOURS.plan, claim: TYPE_COLOURS.claim,
  ticket: TYPE_COLOURS.ticket, shipment: TYPE_COLOURS.shipment, customer: TYPE_COLOURS.customer, item: TYPE_COLOURS.item,
  lot: TYPE_COLOURS.product, work_centre: TYPE_COLOURS.category, nc: TYPE_COLOURS.sale_type,
  inspection: TYPE_COLOURS.state, receipt: TYPE_COLOURS.document, incoming: TYPE_COLOURS.rfq,
  subcontractor: LOOK_COLOURS.subcontractor, machine: TYPE_COLOURS.sales_person, defect: '#BE123C',
}
export const colourOf = (type: string) => TRACE_COLOURS[type] ?? LOOK_COLOURS[type as GraphLook] ?? TYPE_COLOURS.document

/** A text as the page shows it: no demo / simulated / synthetic words (the same rule as lib/cleanText.ts). */
export function plain(text: unknown): string {
  if (text === null || text === undefined) return ''
  return String(text)
    .replace(/\s*\((?:[^()]*\b(?:demo|simulated|synthetic)\b[^()]*)\)/gi, '')
    .replace(/\b(?:demo|simulated|synthetic)\s+(?:data\s+)?/gi, '')
    .replace(/\b(?:demo|simulated|synthetic)\b/gi, '')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim()
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
/** '2026-10-31' -> '31-Oct-2026'; '2024-12-07 18:00:00' -> '07-Dec-2024 18:00'; anything else as it is. */
export function dayText(value: string | null | undefined): string {
  if (!value) return ''
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(value)
  if (!m) return value
  const day = `${m[3]}-${MONTHS[Number(m[2]) - 1] ?? m[2]}-${m[1]}`
  return m[4] && `${m[4]}:${m[5]}` !== '00:00' ? `${day} ${m[4]}:${m[5]}` : day
}

// ------------------------------------------------------------------ the start and its direction
export function startType(id: string): TraceStartType | null {
  const at = id.indexOf(':')
  if (at <= 0) return null
  const head = id.slice(0, at).trim().toLowerCase()
  const type = (ALIASES[head] ?? head) as TraceStartType
  return TRACE_START_TYPES.includes(type) ? type : null
}

export const canTrace = (type: string): type is TraceStartType => TRACE_START_TYPES.includes(type as TraceStartType)
export const defaultDirection = (type: string): TraceDirection => (FORWARD_FIRST.has(type) ? 'forward' : 'backward')
export const usesPeriod = (type: string) => PERIOD_TYPES.has(type)

const GUESSES: [RegExp, TraceStartType][] = [
  [/^SN-/, 'serial'], [/^LOT-/, 'lot'], [/^CLM-/, 'claim'], [/^TKT-/, 'ticket'], [/^NCR?-/, 'nc'], [/^PO-/, 'plan'],
  [/^SUP\d/, 'supplier'], [/^(?:CNC|ASSY|INSP|TEST|SAW|DEBURR|PACK)-/, 'work_centre'],
]

/** What the search box's text starts: 'claim:CLM-00683' (a type head, or the type read from the id's own head), or
 *  why it cannot (in plain words). */
export function guessStart(text: string): { start: string } | { error: string } {
  const typed = text.trim()
  if (!typed) return { error: 'Type an id first - e.g. CLM-00683, SN-TP-1442-005 or LOT-PP-BRG-L-001.' }
  const at = typed.indexOf(':')
  if (at > 0) {
    const type = startType(typed)
    const key = typed.slice(at + 1).trim()
    if (!type) return { error: `"${typed.slice(0, at)}" is not a record the trace starts from: use serial, lot, supplier, work_centre, plan, claim, ticket or nc.` }
    if (!KEY.test(key)) return { error: BAD_KEY }
    return { start: `${type}:${key.toUpperCase()}` }
  }
  if (!KEY.test(typed)) return { error: BAD_KEY }
  const key = typed.toUpperCase()
  const found = GUESSES.find(([head]) => head.test(key))
  if (!found) return { error: `Not sure what "${typed}" is - pick a suggestion, or start it with SN-, LOT-, SUP, PO-, CLM-, TKT-, NC- or a work centre code (CNC-MC01).` }
  return { start: `${found[1]}:${key}` }
}

// ------------------------------------------------------------------ the address
export interface TraceAddress {
  start: string // 'claim:CLM-00683' ('' = the trace start page: the ranking)
  dir: TraceDirection | '' // '' = the start type's own first direction
  open: string[] // the hops whose group is opened in the drawing
  from: string // the period of a supplier / work centre start, and of the ranking (YYYY, YYYY-MM or YYYY-MM-DD)
  to: string
  rank: TraceRankKind
  measure: TraceMeasure
}

export const NO_TRACE: TraceAddress = { start: '', dir: '', open: [], from: '', to: '', rank: 'supplier', measure: 'nc' }

export function parseTraceAddress(params: URLSearchParams): TraceAddress {
  const raw = (params.get('trace') ?? '').trim()
  const type = startType(raw)
  const key = type ? raw.slice(raw.indexOf(':') + 1).trim() : ''
  const start = type && KEY.test(key) ? `${type}:${key.toUpperCase()}` : ''
  const dir = params.get('dir')
  const day = (name: string) => {
    const value = (params.get(name) ?? '').trim()
    return DAY_PATTERN.test(value) ? value : ''
  }
  const rank = params.get('rank') as TraceRankKind
  const measure = params.get('measure') as TraceMeasure
  return {
    start, dir: dir === 'backward' || dir === 'forward' ? dir : '',
    open: [...new Set(params.getAll('open').filter((hop) => HOP_NAME.test(hop)))],
    from: day('from'), to: day('to'),
    rank: RANK_KINDS.includes(rank) ? rank : 'supplier', measure: measure === 'claim' ? 'claim' : 'nc',
  }
}

export function directionOf(address: TraceAddress): TraceDirection {
  return address.dir || defaultDirection(startType(address.start) ?? '')
}

/** /graph?trace=... for an address (a start: its direction, opened groups and period; none: the ranking's choice). */
export function traceAddressPath(address: TraceAddress): string {
  const search = new URLSearchParams()
  search.set('trace', address.start)
  const type = startType(address.start)
  if (type) {
    search.set('dir', directionOf(address))
    for (const hop of address.open) search.append('open', hop)
  } else {
    search.set('rank', address.rank)
    search.set('measure', address.measure)
  }
  if (!type || usesPeriod(type)) {
    if (address.from) search.set('from', address.from)
    if (address.to) search.set('to', address.to)
  }
  return `/graph?${search.toString()}`
}

/** One trace's key (the replies kept, the drawing's state): start, direction and - for a period start - the period. */
export function traceKey(address: TraceAddress): string {
  const type = startType(address.start) ?? ''
  return [address.start, directionOf(address), usesPeriod(type) ? address.from : '', usesPeriod(type) ? address.to : ''].join('|')
}

// ------------------------------------------------------------------ the drawing
export interface TraceCard {
  id: string // the chart's id: s:<start id> · g:<hop> · i:<hop>:<record id> · m:<hop>
  kind: 'start' | 'group' | 'item' | 'more'
  hop: string // '' for the start
  node: TraceNode | null // the record (the start, an item, the one record of a hop of one)
  type: string
  label: string // '84 pumps', 'SN-YP-1132-001', '+74 more'
  caption: string // the small line above it: the type's name or the hop's title
  x: number // the middle of the card (px at scale 1)
  y: number
  w: number
  h: number
  open?: boolean // a group drawn open
  empty?: boolean // a hop that found nothing
  hidden?: number // a "+N more" card: how many are not drawn
}

export interface TraceLayout {
  cards: TraceCard[]
  links: [string, string][]
  width: number
  height: number
  hubs: Record<string, string> // hop -> the id of its card
  shown: Record<string, number> // hop -> records drawn under its card
  capped: Record<string, boolean> // hop -> records read but not drawn (the cap)
}

export const SIZES = {
  start: { w: 214, h: 58 }, group: { w: 200, h: 52 }, item: { w: 184, h: 32 }, more: { w: 184, h: 28 },
}
export const COLUMN = 252 // px from one column's left to the next one's
const BLOCK_GAP = 18
const ITEM_GAP = 6
const INDENT = 16

/** A hop of one record is that record's own card (no group around one). */
export const hubIsItem = (hop: TraceHop) => hop.count === 1 && hop.items.length > 0
/** Is this hop's group drawn open? (Always for a hop of at most AUTO_OPEN; else when the user opened it.) */
export const isOpen = (hop: TraceHop, open: string[]) => !hubIsItem(hop) && hop.count > 0
  && (hop.count <= AUTO_OPEN || open.includes(hop.hop))

/** The records of a hop read so far: its first page and the pages Show more read (each once). */
export function hopItems(hop: TraceHop, extra: TraceNode[] = []): TraceNode[] {
  const seen = new Set<string>()
  return [...hop.items, ...extra].filter((node) => !seen.has(node.id) && Boolean(seen.add(node.id)))
}

export const startCardId = (reply: TraceReply) => `s:${reply.start.id}`
const parentHop = (hop: TraceHop) => (hop.from.startsWith('hop:') ? hop.from.slice(4) : '')

/** Where every card of the trace is drawn (see the file note); pages = the records Show more read, per hop. */
export function traceLayout(reply: TraceReply, open: string[], pages: Record<string, TraceNode[]> = {},
  cap = VISIBLE_CAP): TraceLayout {
  const hops = [...reply.hops].sort((a, b) => a.step - b.step)
  const names = new Set(hops.map((hop) => hop.hop))
  const depth: Record<string, number> = {}
  for (const hop of hops) {
    const parent = parentHop(hop)
    depth[hop.hop] = parent && names.has(parent) ? (depth[parent] ?? 0) + 1 : 1
  }

  // the cap: the start and one card per hop first, then the records of the open groups - the small ones, then the
  // last group opened first (what the user just clicked always shows)
  let left = Math.max(0, cap - 1 - hops.length)
  const shown: Record<string, number> = {}
  const capped: Record<string, boolean> = {}
  const more: Record<string, boolean> = {}
  const small = hops.filter((hop) => isOpen(hop, open) && hop.count <= AUTO_OPEN)
  const opened = [...open].reverse().map((name) => hops.find((hop) => hop.hop === name))
    .filter((hop): hop is TraceHop => Boolean(hop) && isOpen(hop as TraceHop, open) && (hop as TraceHop).count > AUTO_OPEN)
  for (const hop of [...small, ...opened]) {
    const items = hopItems(hop, pages[hop.hop])
    let n = Math.min(items.length, left)
    if (n < hop.count && n + 1 > left) n = Math.max(0, left - 1)
    more[hop.hop] = n < hop.count && left - n >= 1
    shown[hop.hop] = n
    capped[hop.hop] = n < items.length
    left -= n + (more[hop.hop] ? 1 : 0)
  }

  const cards: TraceCard[] = []
  const links: [string, string][] = []
  const hubs: Record<string, string> = {}
  const tops: Record<string, number> = {}
  const cursor: number[] = []
  const startId = startCardId(reply)
  cards.push({
    id: startId, kind: 'start', hop: '', node: reply.start, type: reply.start.type, label: plain(reply.start.label),
    caption: plain(reply.start.type_name), x: SIZES.start.w / 2, y: SIZES.start.h / 2, ...SIZES.start,
  })
  cursor[0] = SIZES.start.h + BLOCK_GAP
  tops[''] = 0

  for (const hop of hops) {
    const col = depth[hop.hop]
    const parent = parentHop(hop)
    const anchor = parent && hubs[parent] ? hubs[parent] : startId
    const top = Math.max(cursor[col] ?? 0, tops[parent && hubs[parent] ? parent : ''] ?? 0)
    const left0 = col * COLUMN
    tops[hop.hop] = top
    const single = hubIsItem(hop)
    const node = single ? hop.items[0] : null
    const hubId = single && node ? `i:${hop.hop}:${node.id}` : `g:${hop.hop}`
    hubs[hop.hop] = hubId
    const drawnOpen = isOpen(hop, open)
    cards.push({
      id: hubId, kind: single ? 'item' : 'group', hop: hop.hop, node, type: hop.to || hop.group.type,
      label: plain(single && node ? node.label : hop.group.label), caption: plain(hop.title),
      x: left0 + SIZES.group.w / 2, y: top + SIZES.group.h / 2, ...SIZES.group,
      ...(drawnOpen ? { open: true } : {}), ...(hop.count === 0 ? { empty: true } : {}),
    })
    links.push([anchor, hubId])
    let y = top + SIZES.group.h + ITEM_GAP
    if (drawnOpen) {
      const items = hopItems(hop, pages[hop.hop]).slice(0, shown[hop.hop] ?? 0)
      for (const item of items) {
        const id = `i:${hop.hop}:${item.id}`
        cards.push({
          id, kind: 'item', hop: hop.hop, node: item, type: item.type, label: plain(item.label), caption: plain(item.type_name),
          x: left0 + INDENT + SIZES.item.w / 2, y: y + SIZES.item.h / 2, ...SIZES.item,
        })
        links.push([hubId, id])
        y += SIZES.item.h + ITEM_GAP
      }
      if (more[hop.hop]) {
        const hidden = hop.count - (shown[hop.hop] ?? 0)
        const id = `m:${hop.hop}`
        cards.push({
          id, kind: 'more', hop: hop.hop, node: null, type: hop.to, label: `+${hidden.toLocaleString('en-IN')} more`,
          caption: '', x: left0 + INDENT + SIZES.more.w / 2, y: y + SIZES.more.h / 2, ...SIZES.more, hidden,
        })
        links.push([hubId, id])
        y += SIZES.more.h + ITEM_GAP
      }
    }
    cursor[col] = y - ITEM_GAP + BLOCK_GAP
  }
  const width = Math.max(...cards.map((card) => card.x + card.w / 2))
  const height = Math.max(...cards.map((card) => card.y + card.h / 2))
  return { cards, links, width, height, hubs, shown, capped }
}

// ------------------------------------------------------------------ the path
export interface TracePathChip {
  hop: string
  step: number
  label: string // 'Material lot LOT-PP-MOT-0150-151', '84 pumps', '0 warranty claims'
  title: string // the hop's own words ('other pumps built with the same lot')
  count: number
  type: string
  single: boolean
}

/** The path the answer followed: every hop in order, with its count (a hop of one record by that record's name). */
export function pathSteps(reply: TraceReply): TracePathChip[] {
  return [...reply.hops].sort((a, b) => a.step - b.step).map((hop) => {
    const single = hubIsItem(hop)
    const one = hop.items[0]
    return {
      hop: hop.hop, step: hop.step, count: hop.count, type: hop.to, single, title: plain(hop.title),
      label: plain(single && one ? `${one.type_name} ${one.label}` : hop.group.label),
    }
  })
}

/** The path as one line ('Warranty claim CLM-00683 › Material lot LOT-… › 84 pumps › …'). */
export function pathLine(reply: TraceReply): string {
  return [`${plain(reply.start.type_name)} ${plain(reply.start.label)}`, ...pathSteps(reply).map((chip) => chip.label)].join(' › ')
}

// ------------------------------------------------------------------ a record's facts
const FACT_NAMES: Record<string, string> = {
  serial_no: 'Serial', order_no: 'Production order', item_code: 'Item', status: 'Status', released_at: 'Released',
  claim_no: 'Claim', claim_date: 'Claim date', failure_mode: 'Failure mode', decision: 'Decision',
  suspected_item_code: 'Suspected item', suspected_lot_no: 'Suspected lot', customer_id: 'Customer no.',
  ticket_no: 'Service ticket', lot_no: 'Lot', lot_kind: 'Lot kind', supplier_id: 'Supplier no.', supplier_name: 'Supplier',
  source_order_no: 'Made by order', received_at: 'Received', nc_no: 'Nonconformance', op_no: 'Operation',
  defect_code: 'Defect code', defect_description: 'Defect', detected_at: 'Detected', work_centre_code: 'Work centre',
  work_centre_name: 'Work centre name', machine_id: 'Machine', machine_name: 'Machine name', machine_type: 'Machine type',
  shipment_no: 'Shipment', shipped_at: 'Shipped', customer_name: 'Customer', pumps: 'Pumps', shipments: 'Shipments',
  city: 'City', state: 'State', opened_at: 'Opened', category: 'Category', severity: 'Severity', order_level: 'Order level',
  parent_order_no: 'Parent order', top_order_no: 'Top order', actual_finish: 'Finished', result_id: 'Result',
  plan_id: 'Check plan', characteristic: 'Characteristic', measured_value: 'Measured', result: 'Result', measured_at: 'Measured at',
  role: 'Role', component_serial: 'Component serial', grn_no: 'Goods receipt', grn_kind: 'Receipt kind', vendor_id: 'Vendor',
  vendor_name: 'Vendor name', inspection_no: 'Incoming inspection', inspected_at: 'Inspected', reason: 'Reason',
  disposition: 'Disposition', rejected_qty: 'Rejected qty', operations: 'Operations', orders: 'Orders', lots: 'Lots',
  description: 'Description', operation: 'Operation',
}

/** A record's data as tiles: {label, value} in plain words (its id itself left out - it is the card's name). */
export function factsOf(node: TraceNode | null, most = 12): { label: string; value: string }[] {
  if (!node?.data) return []
  const facts: { label: string; value: string }[] = []
  for (const [name, raw] of Object.entries(node.data)) {
    if (raw === null || raw === undefined || raw === '' || typeof raw === 'boolean' || typeof raw === 'object') continue
    const value = typeof raw === 'number' ? raw.toLocaleString('en-IN') : plain(dayText(String(raw)))
    if (!value || value === node.label || value === node.key) continue
    facts.push({ label: FACT_NAMES[name] ?? plain(name.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())), value })
    if (facts.length >= most) break
  }
  return facts
}

// ------------------------------------------------------------------ the selection and the page assistant
export type TraceSelection = { kind: 'start' } | { kind: 'hop'; hop: string } | { kind: 'item'; hop: string; id: string }

/** What a click on a card selects (a "+N more" card: its hop). */
export function selectionOf(card: TraceCard): TraceSelection {
  if (card.kind === 'start') return { kind: 'start' }
  if (card.kind === 'item' && card.node) return { kind: 'item', hop: card.hop, id: card.node.id }
  return { kind: 'hop', hop: card.hop }
}

/** The card of a selection (an item not drawn: its hop's card). */
export function cardOfSelection(selection: TraceSelection, layout: TraceLayout, reply: TraceReply): string {
  if (selection.kind === 'start') return startCardId(reply)
  if (selection.kind === 'hop') return layout.hubs[selection.hop] ?? startCardId(reply)
  const id = `i:${selection.hop}:${selection.id}`
  return layout.cards.some((card) => card.id === id) ? id : layout.hubs[selection.hop] ?? startCardId(reply)
}

/** What the page assistant reads about the trace on the screen: the start, the direction, the period, the path with
 *  its counts, the records drawn per hop and the card selected (step 4 makes it answer trace questions). */
export function traceHelpContext(reply: TraceReply | null, layout: TraceLayout | null, selection: TraceSelection,
  selectedNode: TraceNode | null): PageHelpContext {
  const title = 'Knowledge graph - trace'
  if (!reply || !layout) return { title }
  const direction = `${reply.direction} (${DIRECTION_WORDS[reply.direction].hint})`
  const period = reply.period ? `${dayText(reply.period.from)} to ${dayText(reply.period.to)}${reply.period.default ? ' (the 30 days up to its newest record)' : ''}` : ''
  const hop = selection.kind === 'start' ? null : reply.hops.find((one) => one.hop === selection.hop) ?? null
  const shownIn = (one: TraceHop) => layout.cards.filter((card) => card.hop === one.hop && card.node).map((card) => plain(card.label))
  const selected = selection.kind === 'start'
    ? { type: plain(reply.start.type_name), name: plain(reply.start.label), sub: plain(reply.start.sub), facts: factsOf(reply.start, 8).map((f) => `${f.label}: ${f.value}`) }
    : selection.kind === 'hop' && hop
      ? { type: 'group of records', name: plain(hop.group.label), step: hop.step, hop: plain(hop.title), count: hop.count, shown: shownIn(hop).slice(0, 10) }
      : selectedNode
        ? { type: plain(selectedNode.type_name), name: plain(selectedNode.label), sub: plain(selectedNode.sub), hop: hop ? plain(hop.title) : '',
          facts: factsOf(selectedNode, 8).map((f) => `${f.label}: ${f.value}`) }
        : null
  return {
    title,
    selection: {
      trace_start: `${plain(reply.start.type_name)} ${plain(reply.start.label)}`,
      direction,
      ...(period ? { period } : {}),
      // the path as its steps (a list: the assistant's context cuts one long text short)
      path: [`${plain(reply.start.type_name)} ${plain(reply.start.label)}`, ...pathSteps(reply).map((chip) => chip.label)],
      ...(selected ? { selected_card: selected } : {}),
      ...(reply.as_of ? { records_up_to: dayText(reply.as_of) } : {}),
    },
    summary: [...reply.hops].sort((a, b) => a.step - b.step).map((one) => {
      const names = shownIn(one)
      return `Step ${one.step} · ${plain(one.title)}: ${one.count.toLocaleString('en-IN')}${names.length ? ` (shown: ${names.slice(0, 6).join(', ')}${names.length > 6 ? ', …' : ''})` : ''}`
    }),
  }
}
