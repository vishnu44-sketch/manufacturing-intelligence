// 19-Dec: the Product Lifecycle page's pure helpers (no React): the stage keys and their order, the address (the scope,
// the open stage and the drill level are all in it), the words of the bases and statuses, how a value is written and
// the guard on drill-through links. cleanText stays here for the other pages (Cost Estimator, Machine Maintenance): they keep
// the 18-Dec no-demo-words rule; the Lifecycle page itself shows its data-basis badges (owner decision 19-Dec).
//
// THE ADDRESS: /lifecycle[?product=FG00849][&line=<sales order line id> | &so=<number>[&fy=2425]]
//              [&order_no=<production order>][&serial=<serial no>][&lot=<lot no>][&from=YYYY-MM-DD][&to=YYYY-MM-DD]
//              [&stage=<key>]  - stage opens that stage's analysis popup.
// 23-Dec (owner: one pump at a time): with no product / order in the address the page shows its default pump
// (portal/lifecycle_pumps.py); /lifecycle?scope=all is the company-wide view.
import type {
  LifecycleBasis, LifecycleCoverage, LifecycleKpi, LifecycleLevel, LifecycleMainKey, LifecycleParams, LifecyclePostKey,
  LifecycleStageKey, LifecycleStatus,
} from '../lifecycleTypes'

export const LIFECYCLE_PATH = '/lifecycle'

export const MAIN_KEYS: LifecycleMainKey[] = ['rfq', 'costing', 'order', 'procurement', 'planning', 'production', 'shipment', 'delivery']
export const POST_KEYS: LifecyclePostKey[] = ['invoice', 'support', 'warranty']
export const STAGE_KEYS: LifecycleStageKey[] = [...MAIN_KEYS, ...POST_KEYS]

export const STAGE_TITLE: Record<LifecycleStageKey, string> = {
  rfq: 'RFQ', costing: 'To Be Costing', order: 'Order', procurement: 'Procurement', planning: 'Planning',
  production: 'Production', shipment: 'Shipment', delivery: 'Delivery', invoice: 'Invoice', support: 'Support',
  warranty: 'Warranty',
}

/** A stage= value of the address, if it is one of the 11 stage keys ('' otherwise). */
export function stageOf(value: string | null | undefined): LifecycleStageKey | '' {
  const key = (value ?? '').trim().toLowerCase()
  return (STAGE_KEYS as string[]).includes(key) ? key as LifecycleStageKey : ''
}

/** The scope in the address ('' = not set). */
export interface LifecycleScope {
  scope: string // 23-Dec: 'all' = the company-wide view, asked for; '' with nothing else = the default pump
  product: string
  line: string
  so: string
  fy: string
  order_no: string
  serial: string
  lot: string
  from: string
  to: string
}

export const EMPTY_SCOPE: LifecycleScope = { scope: '', product: '', line: '', so: '', fy: '', order_no: '', serial: '', lot: '', from: '', to: '' }
export const SCOPE_KEYS = Object.keys(EMPTY_SCOPE) as (keyof LifecycleScope)[]

const DATE = /^\d{4}-\d{2}-\d{2}$/
const NUMBER = /^\d{1,10}$/
const CODE = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$/

/** Whether a scope names a product, an order or a record below it. */
export const isScoped = (s: Partial<LifecycleScope>) => !!(s.product || s.line || s.so || s.order_no || s.serial || s.lot)

/** The scope of an address (a value that cannot be one is dropped). */
export function parseLifecycle(params: URLSearchParams): LifecycleScope & { stage: LifecycleStageKey | '' } {
  const pick = (name: string) => (params.get(name) ?? '').trim()
  const fits = (value: string, rule: RegExp) => (rule.test(value) ? value : '')
  const found = {
    scope: '',
    product: fits(pick('product').toUpperCase(), CODE),
    line: fits(pick('line'), NUMBER),
    so: fits(pick('so'), NUMBER),
    fy: fits(pick('fy'), /^\d{4}$/),
    order_no: fits(pick('order_no'), CODE),
    serial: fits(pick('serial'), CODE),
    lot: fits(pick('lot'), CODE),
    from: fits(pick('from'), DATE),
    to: fits(pick('to'), DATE),
    stage: stageOf(pick('stage')),
  }
  return pick('scope').toLowerCase() === 'all' && !isScoped(found) ? { ...found, scope: 'all' } : found
}

/** /lifecycle?... in a fixed order (scope first, stage last). */
export function lifecyclePath(scope: Partial<LifecycleScope> & { stage?: string } = {}): string {
  const search = new URLSearchParams()
  for (const key of SCOPE_KEYS) {
    const value = (scope[key] ?? '').trim()
    if (value) search.set(key, key === 'product' ? value.toUpperCase() : value)
  }
  const stage = stageOf(scope.stage)
  if (stage) search.set('stage', stage)
  const text = search.toString()
  return text ? `${LIFECYCLE_PATH}?${text}` : LIFECYCLE_PATH
}

/** A drill target's params on top of the scope: the date range stays unless the target sets its own; the levels the
 *  target does not name are dropped (a target names its whole scope; one that names nothing is all products). */
export function scopeWith(scope: LifecycleScope, params: LifecycleParams): LifecycleScope {
  const next: LifecycleScope = { ...EMPTY_SCOPE, from: scope.from, to: scope.to }
  for (const key of SCOPE_KEYS) {
    const value = key === 'scope' ? '' : params[key]
    if (typeof value === 'string' && value.trim()) next[key] = value.trim()
  }
  return isScoped(next) ? next : { ...next, scope: 'all' }
}

/** The values sent to the overview (it reads the nearest of all / product / order). */
export function overviewQuery(scope: LifecycleScope): Record<string, string> {
  const { product, line, so, fy, from, to } = scope
  return { product, line, so, fy, from, to }
}

/** The values sent to the stage and drill endpoints (every level). */
export function stageQuery(scope: LifecycleScope): Record<string, string> {
  return Object.fromEntries(SCOPE_KEYS.filter((k) => k !== 'scope').map((k) => [k, scope[k]]))
}

/** The level the address is at. */
export function levelOf(scope: LifecycleScope): LifecycleLevel {
  if (scope.lot) return 'lot'
  if (scope.serial) return 'serial'
  if (scope.order_no) return 'production_order'
  if (scope.line || scope.so) return 'order'
  if (scope.product) return 'product'
  return 'all'
}

export const LEVEL_LABEL: Record<LifecycleLevel, string> = {
  all: 'All products', product: 'Product', order: 'Customer order', production_order: 'Production order', serial: 'Serial', lot: 'Lot',
}

// ------------------------------------------------------------------------------------------------ words

/** Owner decision 19-Dec: the badge of every KPI and chart on this page. The server sends its own labels too. */
export const BASIS_LABEL: Record<LifecycleBasis, string> = {
  real: 'Real', simulated: 'Simulated', estimated: 'Estimated', predicted: 'Predicted', missing: 'Missing',
}

export const BASIS_HINT: Record<LifecycleBasis, string> = {
  real: 'Real records of the company: sales orders, invoices, credit notes, the stock ledger.',
  simulated: 'Generated records that fill the chain where the plant records are not connected - not factory facts.',
  estimated: 'An estimate (a quoted cost, an assumed margin, the Cost Estimator) - not a booked cost.',
  predicted: 'Worked out by a machine-learning model - a prediction or a pattern, not a recorded fact.',
  missing: 'No verified records - the value is not shown as zero.',
}

export const STATUS_LABEL: Record<LifecycleStatus, string> = {
  ok: 'On track', watch: 'Watch', act: 'Act now', no_data: 'No verified data', open: 'Not reached yet',
}

export const statusLabel = (s: string | null | undefined) =>
  (s && s in STATUS_LABEL ? STATUS_LABEL[s as LifecycleStatus] : 'No verified data')

export const COVERAGE_LABEL: Record<LifecycleCoverage, string> = {
  full: 'Full lifecycle', bom: 'BOM and sales', sales: 'Sales only',
}

/** The text a missing value shows - never a number. */
export const NO_DATA = 'No verified data'

/** A KPI as shown: its text, or "No verified data" / "Not connected" when the value is not there (a text with a
 *  digit in it is not trusted then: a missing value must never read as 0). */
export function kpiText(kpi: Pick<LifecycleKpi, 'value' | 'text' | 'basis'> | null | undefined): string {
  if (!kpi) return NO_DATA
  if (kpi.value == null || kpi.basis === 'missing') {
    const text = (kpi.text ?? '').trim()
    return text && !/\d/.test(text) ? text : NO_DATA
  }
  return kpi.text || numText(kpi.value)
}

/** A number in Indian grouping; '-' for nothing. */
export function numText(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '-'
  return value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

/** A value with its unit, short ("INR 3.4 Cr", "64.2 %", "12 days"). */
export function unitText(value: number | null | undefined, unit: string): string {
  if (value == null || !Number.isFinite(value)) return NO_DATA
  if (unit === 'pct') return `${value.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %`
  if (unit === 'inr') {
    const abs = Math.abs(value)
    if (abs >= 1e7) return `INR ${(value / 1e7).toLocaleString('en-IN', { maximumFractionDigits: 2 })} Cr`
    if (abs >= 1e5) return `INR ${(value / 1e5).toLocaleString('en-IN', { maximumFractionDigits: 1 })} L`
    return `INR ${numText(value)}`
  }
  const word: Record<string, string> = { days: 'days', hours: 'h', months: 'months' }
  return word[unit] ? `${numText(value)} ${word[unit]}` : numText(value)
}

/** A date / time from the server as a date ("2026-12-18"). */
export function dayOf(value: string | null | undefined): string {
  return value ? value.slice(0, 10) : ''
}

// ------------------------------------------------------------------------------------------------ the popup's view names

/** The words of the stage popup (Zoom out, Ask AI) and of the RFQ cost popup (Zoom out, Next stages, Go to page). The
 *  keys are the drill directions of the API. */
export type LifecycleView = 'up' | 'across' | 'through' | 'ask'

/** Owner decision 21-Dec ("Set B"): business words instead of Drill up / across / through. */
export const VIEW_NAME: Record<LifecycleView, string> = {
  up: 'Zoom out', across: 'Next stages', through: 'Go to page', ask: 'Ask AI',
}

/** One line per word: the tooltip and the screen-reader description. */
export const VIEW_HINT: Record<LifecycleView, string> = {
  up: 'Return to the wider view, e.g. from one order back to all products.',
  across: 'Keep the same product or order and see its effect on the next stages, e.g. a material shortage › planning › production › delivery.',
  through: 'Open this record on another page: Knowledge graph, Cost Estimator, Machine Maintenance or ML Dashboard.',
  ask: "Ask a question about these numbers. The answer uses only this stage's records.",
}

/** The popup's controls in a few words, for the page assistant's context (so its suggestions use the same names). */
export const VIEWS_LINE = 'Popup controls: Show details (the next action), Zoom out (wider view), Previous / Next stage, Ask AI'

// ------------------------------------------------------------------------------------------------ drill through

/** Owner decision 19-Dec: drill through goes only to the existing pages. */
const THROUGH_OK = /^\/(graph|cost|maintenance|ml-dashboard|new)(\/|\?|$)/
/** 18-Dec: removed pages - never a link target (19-Dec: Analytics & ML Insights too). */
const REMOVED = /^\/(production|bom|supply|order-to-sale|insights|documents|materials|registry|analytics)(\/|\?|$)/

export function safeThrough(href: string | null | undefined): string {
  const h = (href ?? '').trim()
  if (!h.startsWith('/') || h.startsWith('//') || REMOVED.test(h) || !THROUGH_OK.test(h)) return ''
  return h
}

// ------------------------------------------------------------------------------------------------ no demo words (other pages)

const DEMO_WORD = /\b(?:demo|simulated|synthetic)\b/i

/** 18-Dec owner rule for the OTHER pages (Cost Estimator, Machine Maintenance): no demo / simulated / synthetic words. Takes
 *  "(demo)", "(synthetic item)" out and the word itself ("the demo records" -> "the records"), then tidies the spaces
 *  and the first capital. The Lifecycle page uses it through plainText (22-Dec); its badges stay (owner exception 19-Dec). */
export function cleanText(text: string | null | undefined): string {
  if (!text) return ''
  if (!DEMO_WORD.test(text)) return text
  const capital = /^[A-Z]/.test(text.trim())
  let out = text
    .replace(/\s*\((?:[^()]*\b(?:demo|simulated|synthetic)\b[^()]*)\)/gi, '')
    .replace(/\b(?:demo|simulated|synthetic)(?:\s+data)?\b[\s-]*/gi, '')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([.,;:)])/g, '$1')
    .replace(/\(\s+/g, '(')
    .trim()
  if (capital && out) out = out[0].toUpperCase() + out.slice(1)
  return out
}

/** 22-Dec (owner): the Product Lifecycle page's plain texts (titles, labels, sentences) carry no demo / simulated /
 *  synthetic words either - only its basis badges say Real / Simulated / Estimated / Predicted / Missing. cleanText, and
 *  a "(real)" note goes too (the badge says it). The page assistant still gets the server's own words. */
export function plainText(text: string | null | undefined): string {
  return cleanText(text).replace(/\s*\(real\)/gi, '').replace(/\s{2,}/g, ' ').trim()
}

/** A number in a text counted up: the text with its first number at `share` (0..1) of its value, in the same style
 *  ("INR 3.4 Cr" -> "INR 1.7 Cr", "67,462" -> "33,731", "96.2 %" -> "48.1 %"); null when the text has no number. */
export function countText(text: string, share: number): string | null {
  const m = /-?\d[\d,]*(?:\.\d+)?/.exec(text)
  if (!m) return null
  const raw = m[0]
  const value = Number(raw.replace(/,/g, ''))
  if (!Number.isFinite(value)) return null
  const digits = raw.includes('.') ? raw.split('.')[1].length : 0
  const now = value * Math.max(0, Math.min(1, share))
  const shown = raw.includes(',')
    ? now.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
    : now.toFixed(digits)
  return text.slice(0, m.index) + shown + text.slice(m.index + raw.length)
}

/** 22-Dec: the short label of a stage card (2-3 words; the full label is its tooltip). */
export const SHORT_LABEL: Record<string, string> = {
  win_rate: 'Win rate', quoted_value: 'Quoted', open_rfqs: 'Open RFQs', quoted_margin: 'Margin', unit_cost: 'Unit cost',
  assumed_share: 'Assumed cost', invoiced_share: 'Invoiced', ordered: 'Ordered', remaining: 'To invoice',
  accepted: 'Accepted', accepted_share: 'Accepted', received_on_time: 'On time', plan_shortages: 'Short parts',
  on_plan: 'On plan', over_capacity: 'Over capacity', material_ready: 'Material ready', first_pass_yield: 'First pass',
  fpy: 'First pass', scrap: 'Scrap', limiting_operation: 'Bottleneck', dispatched: 'Dispatched', dispatched_share: 'Dispatched',
  released: 'Released', allocated: 'Allocated', verified_delivery: 'Delivered', invoiced_by_promised: 'On time',
  on_time_simulated: 'On time', on_time: 'On time', net_sales: 'Net sales', credit_notes: 'Credit notes',
  reconciliation: 'To reconcile', open_tickets: 'Open tickets', product_faults: 'Product faults', first_response: 'First response',
  accepted_claims: 'Claims', traced: 'Traced', claim_cost: 'Claim cost',
}

/** 24-Dec: a stage card's number by its whole name for a question: "RFQ" + "Win rate" -> "RFQ win rate"; a label that
 *  names the stage already stays. */
export function askName(stage: string, label: string): string {
  const own = stage.toLowerCase().replace(/s$/, '')
  return label.toLowerCase().includes(own) ? label : `${stage} ${/^[A-Z][a-z]/.test(label) ? label[0].toLowerCase() + label.slice(1) : label}`
}

export function shortLabel(kpi: { key: string; label: string }): string {
  if (SHORT_LABEL[kpi.key]) return SHORT_LABEL[kpi.key]
  const words = plainText(kpi.label).split(/\s+/).filter(Boolean)
  return words.slice(0, 3).join(' ')
}
