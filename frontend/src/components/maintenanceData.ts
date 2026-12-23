// 09-Dec: the pure helpers of the Machine Maintenance page (no React, so the tests can check them): the page's
// addresses, the times as the app writes them, the model's result and the simulated condition in plain words,
// whether the model caught / missed a reading, and the spans of readings the model flags (shaded on the charts).
// 10-Dec: 4 fault types (Power Failure and Overstrain Failure added) - the 5 conditions a run list can be filtered by.
// 15-Dec: the Isolation Forest's parts in words: a reading's status, the input furthest from normal ('Torque 40.2 %
// above normal'), the alarm stretches (shaded on the charts), a share 'x of y' and a review in plain words.
import type {
  AnomalyStatus, FailureType, MaintenanceAlarmReview, MaintenanceFlagType, MaintenanceReading, MaintenanceRun,
} from '../maintenanceTypes'

export const MAINTENANCE_PATH = '/maintenance'

/** The page's address: the start page, a machine type's page (22-Dec), a machine (and one of its categories),
 *  a product's runs, or one run (23-Dec: with the category page it was opened from, for the run page's path). */
export function maintenancePath(at: { machine?: string; product?: string; run?: string; type?: string; category?: string } = {}): string {
  const search = new URLSearchParams()
  if (at.run) {
    search.set('run', at.run)
    if (at.category) search.set('category', at.category)
  } else if (at.machine) {
    search.set('machine', at.machine)
    if (at.category) search.set('category', at.category)
  } else if (at.type) search.set('type', at.type)
  else if (at.product) search.set('product', at.product)
  const text = search.toString()
  return text ? `${MAINTENANCE_PATH}?${text}` : MAINTENANCE_PATH
}

export const NO_FAILURE = 'No Failure'
/** The model's fault types, in the order of the model card, the legend and the run filter. */
export const FAULT_TYPES: FailureType[] = ['Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure', 'Overstrain Failure']
/** The 5 conditions the model can see in a reading: normal operation first, then the faults. */
export const CONDITIONS: FailureType[] = [NO_FAILURE, ...FAULT_TYPES]

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const STAMP = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/

/** '2026-09-14T08:30:00' -> '14-Sep-2026' ('-' when none). */
export function dayOf(iso: string | null | undefined): string {
  const m = STAMP.exec(iso ?? '')
  if (!m) return iso || '-'
  return `${m[3]}-${MONTHS[Number(m[2]) - 1] ?? m[2]}-${m[1]}`
}

/** '2026-09-14T08:30:00' -> '8:30 AM' ('' when the stamp has no time). */
export function clockOf(iso: string | null | undefined): string {
  const m = STAMP.exec(iso ?? '')
  if (!m || m[4] === undefined) return ''
  const hour = Number(m[4])
  return `${hour % 12 || 12}:${m[5]} ${hour < 12 ? 'AM' : 'PM'}`
}

/** '2026-09-14T08:30:00' -> '14-Sep-2026, 8:30 AM'. */
export function timeText(iso: string | null | undefined): string {
  const clock = clockOf(iso)
  return clock ? `${dayOf(iso)}, ${clock}` : dayOf(iso)
}

/** A run's period: '14-Sep-2026, 8:00 AM – 4:00 PM' (one day) or both stamps in full. */
export function periodText(start: string, end: string): string {
  if (dayOf(start) === dayOf(end) && clockOf(end)) return `${timeText(start)} – ${clockOf(end)}`
  return `${timeText(start)} – ${timeText(end)}`
}

/** A time on a chart's axis: '08:30' (with the day when the readings cross midnight: '14-Sep 08:30'). */
export function axisTime(iso: string, withDay: boolean): string {
  const m = STAMP.exec(iso)
  if (!m || m[4] === undefined) return iso
  const clock = `${m[4]}:${m[5]}`
  return withDay ? `${m[3]}-${MONTHS[Number(m[2]) - 1] ?? m[2]} ${clock}` : clock
}

/** A fault probability as a share 0..100 (the API sends 0..1; a value above 1 is taken as a percent already). */
export function probabilityPct(p: number | null | undefined): number {
  if (!Number.isFinite(p)) return 0
  const value = p as number
  return Math.max(0, Math.min(100, value <= 1 ? value * 100 : value))
}

/** '87%', '<1%', '0%'. */
export function probabilityText(p: number | null | undefined): string {
  const pct = probabilityPct(p)
  if (pct > 0 && pct < 1) return '<1%'
  return `${Math.round(pct)}%`
}

export const isFault = (type: FailureType | null | undefined) => Boolean(type) && type !== NO_FAILURE

/** The model's result in plain words. */
export function resultText(type: FailureType): string {
  if (!isFault(type)) return 'Consistent with normal operation'
  if (type === 'Tool Wear Failure') return 'Possible tool wear issue'
  if (type === 'Heat Dissipation Failure') return 'Possible heat dissipation issue'
  if (type === 'Power Failure') return 'Possible power issue'
  if (type === 'Overstrain Failure') return 'Possible overstrain issue'
  return `Possible ${String(type).replace(/ failure$/i, '').toLowerCase()} issue`
}

/** A condition (a fault type) in plain words: 'Normal operation', 'Tool wear failure'. */
export function conditionText(type: FailureType): string {
  if (!isFault(type)) return 'Normal operation'
  const text = String(type).toLowerCase()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** A fault type's short name (the model card, the chart legend): 'Tool wear', 'Heat dissipation'; 'Normal'. */
export function faultName(type: FailureType): string {
  if (!isFault(type)) return 'Normal'
  return conditionText(type).replace(/ failure$/i, '')
}

/** A reading's power in kW (AI4I: torque Nm x speed rad/s; a power failure is outside 3.5 - 9 kW). */
export const powerKw = (r: Pick<MaintenanceReading, 'torque_nm' | 'rotational_speed_rpm'>) =>
  (r.torque_nm * r.rotational_speed_rpm * 2 * Math.PI) / 60 / 1000

/** A reading's strain in minNm (AI4I: tool wear min x torque Nm; an overstrain failure is above 11,000). */
export const strainOf = (r: Pick<MaintenanceReading, 'tool_wear_min' | 'torque_nm'>) => r.tool_wear_min * r.torque_nm

/** Does the model see this condition in the run? 'No Failure' = a run without a flagged reading. */
export function runShows(run: Pick<MaintenanceRun, 'flagged_readings' | 'flagged_types'>, condition: FailureType): boolean {
  if (!isFault(condition)) return run.flagged_readings === 0
  return (run.flagged_types ?? []).some((t) => t.failure_type === condition && t.readings > 0)
}

/** A run's flagged readings per fault type in words: 'Tool wear 3 · Power 2' ('' when none). */
export function flaggedTypesText(types: MaintenanceFlagType[] | null | undefined): string {
  return (types ?? []).filter((t) => t.readings > 0).map((t) => `${faultName(t.failure_type)} ${t.readings}`).join(' · ')
}

export type Verdict = 'normal' | 'caught' | 'missed' | 'false-alarm' | 'other-fault'

/** How the model did on one reading, against the simulated condition. */
export function verdictOf(reading: Pick<MaintenanceReading, 'predicted_failure_type' | 'actual_failure_type'>): Verdict {
  const said = isFault(reading.predicted_failure_type)
  const was = isFault(reading.actual_failure_type)
  if (!said && !was) return 'normal'
  if (said && !was) return 'false-alarm'
  if (!said && was) return 'missed'
  return reading.predicted_failure_type === reading.actual_failure_type ? 'caught' : 'other-fault'
}

export const VERDICT_TEXT: Record<Verdict, string> = {
  normal: 'Correct - both normal',
  caught: 'Caught - the model found this fault',
  missed: 'Missed - the model did not flag this fault',
  'false-alarm': 'False alarm - flagged, but the machine was normal',
  'other-fault': 'Flagged, but as another fault type',
}

export interface FlagSpan { from: number; to: number; type: FailureType }

/** The runs of consecutive readings the model flags with the same fault type (index from..to, both included). */
export function flaggedSpans(readings: Pick<MaintenanceReading, 'predicted_failure_type'>[]): FlagSpan[] {
  const spans: FlagSpan[] = []
  readings.forEach((r, i) => {
    if (!isFault(r.predicted_failure_type)) return
    const last = spans[spans.length - 1]
    if (last && last.to === i - 1 && last.type === r.predicted_failure_type) last.to = i
    else spans.push({ from: i, to: i, type: r.predicted_failure_type })
  })
  return spans
}

const stampMs = (iso: string) => {
  const m = STAMP.exec(iso)
  if (!m) return NaN
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] ?? 0), Number(m[5] ?? 0), Number(m[6] ?? 0))
}

/** The reading nearest a time (an event drawn on the charts' reading axis); -1 when there is none. */
export function nearestReading(times: string[], at: string): number {
  const target = stampMs(at)
  let best = -1
  let gap = Infinity
  times.forEach((t, i) => {
    const d = Math.abs(stampMs(t) - target)
    if (d < gap) { gap = d; best = i }
  })
  return best
}

/** Do the readings cross midnight (the axis then shows the day too)? */
export function crossesDays(times: string[]): boolean {
  return times.length > 1 && dayOf(times[0]) !== dayOf(times[times.length - 1])
}


// ------------------------------------------------------------------------------------------------ 15-Dec: anomalies

export const STATUS_NORMAL = 'Normal'
export const STATUS_KNOWN = 'Known fault'
export const STATUS_UNKNOWN = 'Unknown problem'
/** The 3 statuses of a reading, in the order the page lists them. */
export const STATUSES: AnomalyStatus[] = [STATUS_NORMAL, STATUS_KNOWN, STATUS_UNKNOWN]

/** The badge colour of a status. */
export function statusVariant(status: AnomalyStatus | null | undefined): 'success' | 'warning' | 'destructive' | 'secondary' {
  if (status === STATUS_NORMAL) return 'success'
  if (status === STATUS_KNOWN) return 'warning'
  if (status === STATUS_UNKNOWN) return 'destructive'
  return 'secondary'
}

/** A status in plain words: 'Normal', 'Known fault: tool wear', 'Unknown problem'. */
export function statusText(status: AnomalyStatus | null | undefined, named?: FailureType | null): string {
  if (!status) return '-'
  if (status === STATUS_KNOWN && named && isFault(named)) return `${STATUS_KNOWN}: ${faultName(named).toLowerCase()}`
  return String(status)
}

const decimal1 = (n: number) => Math.abs(n).toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

/** The input furthest from normal in words: 'Torque 40.2 % above normal', 'Speed 3.0 % below normal'
 *  ('Torque is furthest from normal' without a deviation; '' without an input). */
export function deviationText(label: string | null | undefined, deviation: number | null | undefined): string {
  const name = (label ?? '').trim()
  if (!name) return ''
  if (!Number.isFinite(deviation)) return `${name} is furthest from normal`
  const d = deviation as number
  if (d === 0) return `${name} at its normal value`
  return `${name} ${decimal1(d)} % ${d > 0 ? 'above' : 'below'} normal`
}

/** Does a run's reply carry the Isolation Forest's results (an older ML run: no)? */
export function hasAnomaly(readings: Pick<MaintenanceReading, 'status' | 'unusual'>[]): boolean {
  return readings.some((r) => (r.status !== undefined && r.status !== null) || typeof r.unusual === 'boolean')
}

export interface AlarmSpan { from: number; to: number }

/** The stretches of consecutive readings that are part of an alarm (index from..to, both included). */
export function alarmSpans(readings: Pick<MaintenanceReading, 'alarm'>[]): AlarmSpan[] {
  const spans: AlarmSpan[] = []
  readings.forEach((r, i) => {
    if (!r.alarm) return
    const last = spans[spans.length - 1]
    if (last && last.to === i - 1) last.to = i
    else spans.push({ from: i, to: i })
  })
  return spans
}

const isCount = (n: number | null | undefined): n is number => typeof n === 'number' && Number.isFinite(n)

/** 'x of y (z%)' - '12 of 40 (30%)'; '-' when either is missing; no share when y is 0. */
export function shareText(part: number | null | undefined, whole: number | null | undefined): string {
  if (!isCount(part) || !isCount(whole)) return '-'
  const text = `${part.toLocaleString('en-IN')} of ${whole.toLocaleString('en-IN')}`
  if (whole <= 0) return text
  return `${text} (${Math.round((part / whole) * 1000) / 10}%)`
}

/** A review in words: 'Confirmed: Bearing wear' or 'False alarm'. */
export function reviewText(review: Pick<MaintenanceAlarmReview, 'verdict' | 'cause'>): string {
  return review.verdict === 'confirmed' ? `Confirmed: ${review.cause || 'cause not given'}` : 'False alarm'
}

/** The longest cause the server takes. */
export const CAUSE_MAX = 80
