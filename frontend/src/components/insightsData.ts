// 16-Dec: the Manufacturing insights page's small helpers: its tabs and addresses, the metric sections, the names of
// the three-way match states and a readable name for a key the server sends. No React here (the router imports it).

export type InsightsTab = 'metrics' | 'cost' | 'make-or-buy' | 'assumptions'

/** The tabs in their order. */
export const INSIGHTS_TABS: { value: InsightsTab; name: string }[] = [
  { value: 'metrics', name: 'Metrics' },
  { value: 'cost', name: 'Cost' },
  { value: 'make-or-buy', name: 'Make or buy' },
  { value: 'assumptions', name: 'Assumptions' },
]

export function insightsTabOf(text: string | null | undefined): InsightsTab {
  const tab = (text ?? '').trim().toLowerCase()
  return INSIGHTS_TABS.some((t) => t.value === tab) ? (tab as InsightsTab) : 'metrics'
}

/** Everything the address can hold. */
export interface InsightsTo {
  tab?: InsightsTab
  product?: string // metrics, cost and make or buy
  from?: string // metrics
  to?: string
  order?: string // cost
  serial?: string
  item?: string // make or buy
  area?: string // assumptions
  status?: string
  module?: string
  q?: string
}

const KEYS = ['product', 'from', 'to', 'order', 'serial', 'item', 'area', 'status', 'module', 'q'] as const

export const INSIGHTS_PATH = '/insights'

/** The page's address: /insights?tab=..[&product=..&from=..&to=..][&order=..|&serial=..][&item=..]
 *  [&area=..&status=..&module=..&q=..]. The tab is always written (so an old /insights link is told apart). */
export function insightsPath(to: InsightsTo = {}): string {
  const search = new URLSearchParams()
  search.set('tab', to.tab ?? 'metrics')
  for (const key of KEYS) {
    const value = (to[key] ?? '').trim()
    if (value) search.set(key, value)
  }
  return `${INSIGHTS_PATH}?${search.toString()}`
}

/** The metric sections in the order the page shows them. */
export const SECTIONS: { key: string; name: string }[] = [
  { key: 'supply', name: 'Supply' },
  { key: 'production', name: 'Production' },
  { key: 'quality', name: 'Quality' },
  { key: 'delivery', name: 'Delivery' },
  { key: 'cost', name: 'Cost' },
]

export const sectionName = (key: string) => SECTIONS.find((s) => s.key === key)?.name ?? nameOf(key)

/** The ranked lists: shown on their own under the cards. */
export const RANKED_KEYS = ['top_delays_product', 'top_delays_operation', 'top_overruns_product', 'top_overruns_operation']

/** The three-way match states of a bought lot in plain words, with how they look. */
export const MATCH_STATES: { key: string; name: string; tone: 'success' | 'info' | 'warning' | 'destructive' }[] = [
  { key: 'matched', name: 'Matched', tone: 'success' },
  { key: 'matched_explained', name: 'Matched, difference explained', tone: 'info' },
  { key: 'no_purchase_order', name: 'No purchase order', tone: 'warning' },
  { key: 'no_receipt', name: 'No goods receipt', tone: 'warning' },
  { key: 'no_invoice', name: 'No invoice yet', tone: 'warning' },
  { key: 'mismatch', name: 'Mismatch', tone: 'destructive' },
]

export const matchName = (status: string) => MATCH_STATES.find((s) => s.key === status)?.name ?? nameOf(status)

/** The material usage states of a work-order line. */
export const USAGE_NAMES: Record<string, string> = { as_required: 'As required', over: 'Over', under: 'Under' }

const WORDS: Record<string, string> = {
  inr: 'INR', pct: '%', qty: 'qty', avg: 'average', p90: 'p90', cnc: 'CNC', osp: 'OSP', po: 'PO', id: 'ID', no: 'no.',
  min: 'min', max: 'max',
}

/** A key the server sends as a readable name: 'avg_delay_hours_of_late' -> 'Average delay hours of late',
 *  'value_inr' -> 'Value INR', 'scrap_pct' -> 'Scrap %'. */
export function nameOf(key: string): string {
  const words = key.split('_').filter(Boolean).map((w) => WORDS[w] ?? w)
  const text = words.join(' ')
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : key
}

/** Is this key money, a percentage or a count by its name? */
export function kindOf(key: string): 'inr' | 'pct' | 'other' {
  if (/(^|_)inr$/.test(key)) return 'inr'
  if (/(^|_)pct$/.test(key)) return 'pct'
  return 'other'
}
