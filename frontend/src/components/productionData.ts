// 14-Dec: the Production page's small helpers: its tabs and addresses, how an amount, a variance and a duration are
// written, and the documents of a traced lot by target (the registry's links).
import type { MaterialScenario } from '../materialsTypes'
import type { ProductionQuery } from '../productionApi'
import type { ProductionLevel, TraceDocuments } from '../productionTypes'
import type { RegistryTargetDocument, RegistryTargetKind, RegistryVersion } from '../registryTypes'
import { num } from './costShared'

export type ProductionTab = 'overview' | 'material' | 'yield' | 'time' | 'quality' | 'cost' | 'trace' | 'materials'

/** The tabs in their order. filtered: the product / level / date filters apply. */
export const TABS: { value: ProductionTab; name: string; filtered: boolean }[] = [
  { value: 'overview', name: 'Overview', filtered: true },
  { value: 'material', name: 'Material variance', filtered: true },
  { value: 'yield', name: 'Yield & scrap', filtered: true },
  { value: 'time', name: 'Production time', filtered: true },
  { value: 'quality', name: 'Quality', filtered: true },
  { value: 'cost', name: 'Cost variance', filtered: true },
  { value: 'trace', name: 'Traceability', filtered: false },
  { value: 'materials', name: 'Material plan', filtered: false },
]

/** ?tab= of the address: one of the tabs, anything else the overview. */
export function tabOf(text: string | null | undefined): ProductionTab {
  const value = (text ?? '').trim().toLowerCase()
  return TABS.some((t) => t.value === value) ? (value as ProductionTab) : 'overview'
}

export const LEVELS: { value: ProductionLevel; name: string }[] = [
  { value: 'finished', name: 'Finished product' },
  { value: 'subassembly', name: 'Subassembly' },
  { value: 'machined', name: 'Machined component' },
]

export const levelName = (level: string | null | undefined) => LEVELS.find((l) => l.value === level)?.name ?? (level || '-')

export interface ProductionTo extends ProductionQuery {
  tab?: ProductionTab
  lot?: string
  item?: string
  scenario?: MaterialScenario
}

/** The page's address: /production[?tab=..][&product=..&level=..&from=..&to=..][&lot=..][&item=..&scenario=..]. The
 *  overview tab and the expected demand are not written. */
export function productionPath(to: ProductionTo = {}): string {
  const search = new URLSearchParams()
  if (to.tab && to.tab !== 'overview') search.set('tab', to.tab)
  for (const key of ['product', 'level', 'from', 'to', 'lot', 'item'] as const) {
    const value = (to[key] ?? '').trim()
    if (value) search.set(key, value)
  }
  if (to.scenario && to.scenario !== 'expected') search.set('scenario', to.scenario)
  const text = search.toString()
  return text ? `/production?${text}` : '/production'
}

/** The filters of an address that the API takes. */
export const queryOf = (f: ProductionQuery): ProductionQuery =>
  ({ product: f.product || '', from: f.from || '', to: f.to || '', level: f.level || '' })

export const hasFilters = (f: ProductionQuery) => !!(f.product || f.from || f.to || f.level)

/** INR with Indian grouping, whole rupees above 1,000 (the tables): 89365721.36 -> 'INR 8,93,65,721'. */
export function inr(n: number | null | undefined): string {
  if (!Number.isFinite(n)) return '-'
  const value = n as number
  return `INR ${value.toLocaleString('en-IN', { maximumFractionDigits: Math.abs(value) >= 1000 ? 0 : 2 })}`
}

/** A variance with its sign: +904,840 / -2,959,888 ('-' when none). */
export function signed(n: number | null | undefined, places = 0): string {
  if (!Number.isFinite(n)) return '-'
  const value = n as number
  const text = Math.abs(value).toLocaleString('en-IN', { maximumFractionDigits: places })
  return value > 0 ? `+${text}` : value < 0 ? `-${text}` : '0'
}

/** A percentage: 12.345 -> '12.3 %' (signed: '+12.3 %'); '-' when none. */
export function percent(n: number | null | undefined, isSigned = false): string {
  if (!Number.isFinite(n)) return '-'
  const value = n as number
  return `${isSigned && value > 0 ? '+' : ''}${num(value, 1)} %`
}

/** Minutes as hours and minutes: 75 -> '1 h 15 min', 40 -> '40 min'. */
export function minutes(n: number | null | undefined): string {
  if (!Number.isFinite(n)) return '-'
  const total = Math.round(n as number)
  const hours = Math.floor(Math.abs(total) / 60)
  const rest = Math.abs(total) % 60
  const sign = total < 0 ? '-' : ''
  return hours ? `${sign}${hours} h${rest ? ` ${rest} min` : ''}` : `${sign}${rest} min`
}

/** Tone of a variance: more than planned is bad (cost, time, quantity), less is good. */
export function toneOf(n: number | null | undefined): 'over' | 'under' | 'even' {
  if (!Number.isFinite(n) || Math.abs(n as number) < 1e-9) return 'even'
  return (n as number) > 0 ? 'over' : 'under'
}

// ---------------------------------------------------------------- documents of a traced lot

const keyOf = (kind: RegistryTargetKind, key: string) => `${kind}|${key}`

/** The documents of a trace reply by target: docs('item', 'FG00849'); a route operation's: docs('route_operation',
 *  'RT-..', 20) - the links of that operation and those of the whole route (op_no null). */
export function documentIndex(targets: TraceDocuments[] | null | undefined) {
  const found = new Map<string, RegistryTargetDocument[]>()
  for (const t of targets ?? []) {
    const list = found.get(keyOf(t.kind, t.key)) ?? []
    for (const d of t.documents) if (!list.some((x) => x.id === d.id)) list.push(d)
    found.set(keyOf(t.kind, t.key), list)
  }
  return (kind: RegistryTargetKind, key: string | null | undefined, opNo?: number | null): RegistryTargetDocument[] => {
    if (!key) return []
    const list = found.get(keyOf(kind, key)) ?? []
    if (kind !== 'route_operation') return list
    return list.filter((d) => (opNo == null ? d.op_no == null : d.op_no === opNo))
  }
}

/** The version a link opens: the pinned one, else the latest approved, else the latest. */
export function versionOf(d: RegistryTargetDocument): RegistryVersion | null {
  return d.version ?? d.document.approved_version ?? d.document.latest_version ?? null
}

/** 'Finished lot FL-TP-0001' | 'Material lot LOT-RM0008-003' from what was typed: the lot kinds the server traces. */
export const LOT_PATTERN = /^(?:FL|LOT)-[A-Z0-9][A-Z0-9._-]{0,39}$/
