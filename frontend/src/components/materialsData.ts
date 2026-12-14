// 10-Dec: Material planning - the page's small helpers: its addresses, the three demand scenarios and their wording,
// the statuses, how a quantity is written and which rows of the model's track record are shown.
import type { MaterialItem, MaterialMetricRow, MaterialScenario, MaterialStatus } from '../materialsTypes'
import { num } from './costShared'

// 'Lower demand' / 'Higher demand' put ALL products at their lower / upper bound at once. That is a planning case:
// it is NOT an 80 % range of a component's requirement (the sum of the products' bounds is not calibrated).
export const SCENARIOS: { value: MaterialScenario; name: string; label: string; hint: string }[] = [
  { value: 'low', name: 'Lower demand', label: 'Lower demand', hint: 'Every product at the lower bound of its own 80 % forecast range, all at the same time' },
  { value: 'expected', name: 'Expected', label: 'Expected demand', hint: 'Every product at its forecast' },
  { value: 'high', name: 'Higher demand', label: 'Higher demand', hint: 'Every product at the upper bound of its own 80 % forecast range, all at the same time' },
]

/** What the scenarios are, and what they are not (the same sentence as the server's scenario_note). */
export const SCENARIO_NOTE = "Lower demand and Higher demand are planning cases: all products at their lower / upper bound at the same time. "
  + "They are not an 80 % range of a component's requirement - products do not all miss their forecast in the same direction, "
  + "so the sum of the products' bounds is not a calibrated range for a component."

/** The BOM is the same in every scenario: the switch is about the forecast, not about the BOM assumptions. */
export const BOM_NOTE = "The scenario changes only the demand. The BOM quantities are the same assumptions in all three, "
  + "so the switch shows the demand forecast's uncertainty, not how sure the BOM is."

/** ?scenario= of the address: 'low' / 'high', anything else is the expected demand. */
export function scenarioOf(text: string | null | undefined): MaterialScenario {
  const value = (text ?? '').trim().toLowerCase()
  return value === 'low' || value === 'high' ? value : 'expected'
}

/** 'Lower demand' | 'Expected demand' | 'Higher demand'. */
export const scenarioName = (scenario: MaterialScenario) => SCENARIOS.find((s) => s.value === scenario)?.label ?? 'Expected demand'

/** The plan's address: 14-Dec the Production page's Material plan tab -
 *  /production?tab=materials[&item=RM-0001][&scenario=low|high] (the expected demand is not written). */
export function materialsPath(to: { item?: string; scenario?: MaterialScenario } = {}): string {
  const search = new URLSearchParams({ tab: 'materials' })
  if (to.item) search.set('item', to.item)
  if (to.scenario && to.scenario !== 'expected') search.set('scenario', to.scenario)
  return `/production?${search.toString()}`
}

export const STATUSES: MaterialStatus[] = ['Input missing', 'Shortage', 'Order now', 'OK']

export const STATUS_VARIANT: Record<MaterialStatus, 'destructive' | 'warning' | 'success' | 'outline'> = {
  'Input missing': 'outline', Shortage: 'destructive', 'Order now': 'warning', OK: 'success',
}

/** The statuses the filter offers: 'Input missing' only when an item has it. */
export function statusesOf(items: MaterialItem[]): MaterialStatus[] {
  return STATUSES.filter((s) => s !== 'Input missing' || items.some((i) => i.status === s))
}

/** A quantity with its unit: 1250.5, 'kg' -> '1,250.5 kg'; '-' when none. */
export function qty(n: number | null | undefined, uom?: string | null): string {
  const text = num(n, 2)
  return text === '-' || !uom ? text : `${text} ${uom}`
}

/** A range: 10, 30 -> '10 – 30'; '-' when an end is missing. */
export function rangeText(low: number | null | undefined, high: number | null | undefined): string {
  return Number.isFinite(low) && Number.isFinite(high) ? `${num(low, 1)} – ${num(high, 1)}` : '-'
}

/** The item types in the list, in the order they first come. */
export function itemTypes(items: MaterialItem[]): string[] {
  return [...new Set(items.map((i) => i.item_type).filter(Boolean))]
}

/** The components of one status and / or one item type ('' = all), in the order given (most urgent first). */
export function filterItems(items: MaterialItem[], status: MaterialStatus | '', type: string): MaterialItem[] {
  return items.filter((i) => (!status || i.status === status) && (!type || i.item_type === type))
}

const SEGMENT_ORDER = ['OVERALL', 'TOTAL', 'VOLUME_CLASS', 'HORIZON', 'FAMILY']
const SEGMENT_NAME: Record<string, string> = {
  OVERALL: 'All products', TOTAL: 'Company total per month', VOLUME_CLASS: 'Class', HORIZON: 'Months ahead', FAMILY: 'Family',
}

/** The accuracy rows to show: the final test (the months that took no part in choosing the method) when the table
 *  has it, in a fixed order of segments; the families only of the products planned. */
export function accuracyRows(rows: MaterialMetricRow[] | null | undefined, families: string[] = []): MaterialMetricRow[] {
  const all = rows ?? []
  const final = all.filter((r) => r.period === 'FINAL_TEST')
  const kept = (final.length ? final : all).filter((r) => r.segment_type !== 'FAMILY' || families.includes(String(r.segment)))
  const rank = (r: MaterialMetricRow) => { const n = SEGMENT_ORDER.indexOf(String(r.segment_type)); return n < 0 ? 99 : n }
  return [...kept].sort((a, b) => rank(a) - rank(b) || String(a.segment).localeCompare(String(b.segment), 'en', { numeric: true }))
}

/** 'Class: high-volume', 'Months ahead: 3', 'All products'. */
export function segmentText(row: MaterialMetricRow): string {
  const type = String(row.segment_type ?? '')
  const name = SEGMENT_NAME[type] ?? type
  if (type === 'OVERALL' || type === 'TOTAL' || !row.segment) return name || String(row.segment ?? '-')
  return `${name}: ${row.segment}`
}

/** A percentage that is already a percent: 31.5 -> '31.5 %'; '-' when none. */
export function pct(value: string | number | null | undefined, signed = false): string {
  const n = typeof value === 'number' ? value : value == null || value === '' ? NaN : Number(value)
  if (!Number.isFinite(n)) return '-'
  return `${signed && n > 0 ? '+' : ''}${num(n, 1)} %`
}

/** A quantity per product unit keeps 4 decimals (0.0315 kg): 2 would hide a small BOM quantity. */
export function perUnit(n: number | null | undefined, uom?: string | null): string {
  const text = num(n, 4)
  return text === '-' || !uom ? text : `${text} ${uom}`
}

/** The BOM path down to the item itself: the server sends the parents above it (older replies: the item too). */
export function fullPath(path: string[] | null | undefined, item: string): string[] {
  const way = path ?? []
  return way.length && way[way.length - 1] === item ? way : [...way, item]
}

/** A stamp of the server ('2026-12-10 12:05:00' or with a T) as '10-Dec-2026 12:05'; '-' when none. */
export function stampText(stamp: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(stamp ?? '')
  if (!m) return stamp || '-'
  const month = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(m[2]) - 1] ?? m[2]
  return `${m[3]}-${month}-${m[1]}${m[4] ? ` ${m[4]}:${m[5]}` : ''}`
}
