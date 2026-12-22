// 19-Dec: the Product Lifecycle page's pure helpers (no React): the stage keys and their order, the address (the scope,
// the open stage and the drill level are all in it), the words of the bases and statuses, how a value is written and
// the guard on drill-through links. cleanText stays here for the other pages (Cost Estimator, Machine Health): they keep
// the 18-Dec no-demo-words rule; the Lifecycle page itself shows its data-basis badges (owner decision 19-Dec).
//
// THE ADDRESS: /lifecycle[?product=FG00849][&line=<sales order line id> | &so=<number>[&fy=2425]]
//              [&order_no=<production order>][&serial=<serial no>][&lot=<lot no>][&from=YYYY-MM-DD][&to=YYYY-MM-DD]
//              [&stage=<key>]  - stage opens that stage's analysis popup. Nothing: all records up to the data end.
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

export const EMPTY_SCOPE: LifecycleScope = { product: '', line: '', so: '', fy: '', order_no: '', serial: '', lot: '', from: '', to: '' }
export const SCOPE_KEYS = Object.keys(EMPTY_SCOPE) as (keyof LifecycleScope)[]

const DATE = /^\d{4}-\d{2}-\d{2}$/
const NUMBER = /^\d{1,10}$/
const CODE = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$/

/** The scope of an address (a value that cannot be one is dropped). */
export function parseLifecycle(params: URLSearchParams): LifecycleScope & { stage: LifecycleStageKey | '' } {
  const pick = (name: string) => (params.get(name) ?? '').trim()
  const fits = (value: string, rule: RegExp) => (rule.test(value) ? value : '')
  return {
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
 *  target does not name are dropped (a target names its whole scope). */
export function scopeWith(scope: LifecycleScope, params: LifecycleParams): LifecycleScope {
  const next: LifecycleScope = { ...EMPTY_SCOPE, from: scope.from, to: scope.to }
  for (const key of SCOPE_KEYS) {
    const value = params[key]
    if (typeof value === 'string' && value.trim()) next[key] = value.trim()
  }
  return next
}

/** Drill across: the same scope in another stage - the scope stays, the params given change it. */
export function scopeKeep(scope: LifecycleScope, params: LifecycleParams): LifecycleScope {
  const next = { ...scope }
  for (const key of SCOPE_KEYS) {
    const value = params[key]
    if (typeof value === 'string' && value.trim()) next[key] = value.trim()
  }
  return next
}

/** The values sent to the overview (it reads the nearest of all / product / order). */
export function overviewQuery(scope: LifecycleScope): Record<string, string> {
  const { product, line, so, fy, from, to } = scope
  return { product, line, so, fy, from, to }
}

/** The values sent to the stage and drill endpoints (every level). */
export function stageQuery(scope: LifecycleScope): Record<string, string> {
  return Object.fromEntries(SCOPE_KEYS.map((k) => [k, scope[k]]))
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

/** The stage popup's views (its tabs and the footer's way up). The keys stay the drill directions of the API
 *  (dir=down|up|across|through); only the words shown change. */
export type LifecycleView = 'analysis' | 'down' | 'up' | 'across' | 'through' | 'ask'

/** Owner decision 21-Dec ("Set B"): business words instead of Analysis / Drill down / up / across / through. */
export const VIEW_NAME: Record<LifecycleView, string> = {
  analysis: 'Overview', down: 'Details', up: 'Zoom out', across: 'Next stages', through: 'Go to page', ask: 'Ask AI',
}

/** One line per view: the tooltip, the screen-reader description and the line under the open tab. */
export const VIEW_HINT: Record<LifecycleView, string> = {
  analysis: 'What the numbers show, what it means, and the next action.',
  down: 'Split this number into smaller parts: product › customer order › production order › lot / serial.',
  up: 'Return to the wider view, e.g. from one order back to all products.',
  across: 'Keep the same product or order and see its effect on the next stages, e.g. a material shortage › planning › production › delivery.',
  through: 'Open this record on another page: Knowledge graph, Cost Estimator, Machine Health or ML Dashboard.',
  ask: "Ask a question about these numbers. The answer uses only this stage's records.",
}

/** The views in a few words, for the page assistant's context (so its suggestions use the same names). */
export const VIEWS_LINE = 'Popup views: Overview (the next action), Details (smaller parts), Zoom out (wider view), '
  + 'Next stages (same product, next stages), Go to page (other pages), Ask AI'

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

/** 18-Dec owner rule for the OTHER pages (Cost Estimator, Machine Health): no demo / simulated / synthetic words. Takes
 *  "(demo)", "(synthetic item)" out and the word itself ("the demo records" -> "the records"), then tidies the spaces
 *  and the first capital. The Lifecycle page does not use it (its badges are the owner's 19-Dec exception). */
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
