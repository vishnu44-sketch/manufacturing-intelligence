// 16-Dec: the Order to sale page's small helpers: its tabs and addresses, the gate states and the links into the
// Production and Supply pages. No React here (the router imports it).
import { query } from '../api'
import { serialPath } from './productionData'

export type OtsTab = 'overview' | 'orders' | 'maintenance' | 'capacity'

/** The tabs in their order. */
export const OTS_TABS: { value: OtsTab; name: string }[] = [
  { value: 'overview', name: 'Overview' },
  { value: 'orders', name: 'Orders' },
  { value: 'maintenance', name: 'Maintenance work orders' },
  { value: 'capacity', name: 'Capacity plan' },
]

export function otsTabOf(text: string | null | undefined): OtsTab {
  const tab = (text ?? '').trim().toLowerCase()
  return OTS_TABS.some((t) => t.value === tab) ? (tab as OtsTab) : 'overview'
}

/** Everything the address can hold. */
export interface OtsTo {
  tab?: OtsTab
  // the orders list's filters
  product?: string
  customer?: string
  from?: string
  to?: string
  status?: string
  q?: string
  // one order: a sales order line, an SO number (+ financial year), an invoice, or the example order
  line?: string
  so?: string
  fy?: string
  invoice?: string
  example?: boolean
  // the maintenance and capacity tabs
  machine?: string
  month?: string
  work_centre?: string
}

const KEYS = ['product', 'customer', 'from', 'to', 'status', 'q', 'line', 'so', 'fy', 'invoice', 'machine', 'month', 'work_centre'] as const

/** The page's address: /order-to-sale[?tab=..][&product=..&customer=..&from=..&to=..&status=..&q=..]
 *  [&line=..|&so=..&fy=..|&invoice=..|&example=1][&machine=..][&month=..&work_centre=..]. The overview is not written. */
export function otsPath(to: OtsTo = {}): string {
  const search = new URLSearchParams()
  if (to.tab && to.tab !== 'overview') search.set('tab', to.tab)
  for (const key of KEYS) {
    const value = (to[key] ?? '').trim()
    if (value) search.set(key, value)
  }
  if (to.example) search.set('example', '1')
  const text = search.toString()
  return text ? `/order-to-sale?${text}` : '/order-to-sale'
}

/** One order line's view. */
export const orderLinePath = (line: number | string) => otsPath({ tab: 'orders', line: String(line) })
/** The example order (GET /api/order-to-sale/example). */
export const EXAMPLE_PATH = otsPath({ tab: 'orders', example: true })

/** The pump on the Production page's Serials tab. */
export const pumpPath = (serial: string) => serialPath(serial)
/** A bought lot / an outside-processing order on the Supply page. */
export const supplyLotPath = (lot: string) => `/supply${query({ lot })}`
export const supplyOspPath = (osp: string) => `/supply${query({ osp })}`

export type GateState = 'ok' | 'failed' | 'not_checked'

/** ok true = the gate holds, false = it failed, null = not reached / nothing to check here. */
export function gateState(ok: boolean | null | undefined): GateState {
  return ok === true ? 'ok' : ok === false ? 'failed' : 'not_checked'
}

export const GATE_TEXT: Record<GateState, string> = { ok: 'Gate ok', failed: 'Gate failed', not_checked: 'Not checked' }

/** A financial year as the data writes it ('2425') shown as '2024-25'. */
export function fyText(fy: string | null | undefined): string {
  const m = /^(\d{2})(\d{2})$/.exec(fy ?? '')
  return m ? `20${m[1]}-${m[2]}` : fy || '-'
}

/** A quantity without needless decimals: 3.0 -> '3'. */
export function units(n: number | null | undefined): string {
  return Number.isFinite(n) ? (n as number).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '-'
}

/** The steps a role hands over or takes over at: [10, 12] -> 'step 10, step 12'. */
export const stepsText = (steps: number[]) => (steps.length ? steps.map((s) => `step ${s}`).join(', ') : '-')
