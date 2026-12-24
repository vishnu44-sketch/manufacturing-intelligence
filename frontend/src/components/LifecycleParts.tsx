// 19-Dec: the small pieces of the Product Lifecycle page: the data-basis badge (Real / Simulated / Estimated / Predicted /
// Missing - owner decision 19-Dec, on every KPI and chart of this page), the stage status chip, the status words of a card, the count-up number, a KPI's
// value (a missing value reads "No verified data" / "Not connected", never 0), the missing fields, and the tiny visual
// of a stage node (22-Dec: a smooth area sparkline or a rounded variance bar - plain SVG, no chart
// library; their look is lifecycle.css). Theme colour names only
// (light + dark); a colour always has its word or an icon beside it.
import {
  BadgeCheck, CircleAlert, CircleCheck, CircleDashed, CircleSlash, Eye, FlaskConical, Hourglass, type LucideIcon, Sparkles,
  Target,
} from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import type { LifecycleAlert, LifecycleBasis, LifecycleKpi, LifecycleMissing, LifecycleStatus, LifecycleVisual } from '../lifecycleTypes'
import { askAbout } from '../pageHelpClick'
import { useDetails } from './lifecycleDetails'
import { BASIS_HINT, BASIS_LABEL, NO_DATA, countText, kpiText, plainText, statusLabel, unitText } from './lifecycleData'

export const CAPTION = 'text-[10.5px] font-semibold tracking-[.08em] uppercase text-muted-foreground'
export const NOTE = 'text-[11.5px] leading-snug text-muted-foreground'

const BASIS_LOOK: Record<LifecycleBasis, { icon: LucideIcon; className: string }> = {
  real: { icon: BadgeCheck, className: 'border-success/30 bg-success-soft text-success' },
  simulated: { icon: FlaskConical, className: 'border-warning/35 bg-warning-soft text-warning' },
  estimated: { icon: Target, className: 'border-border bg-muted text-foreground' },
  predicted: { icon: Sparkles, className: 'border-info/35 bg-info-soft text-info' },
  missing: { icon: CircleSlash, className: 'border-dashed border-muted-foreground/50 bg-card text-muted-foreground' },
}

/** The basis of a number or a chart, as a small badge with its icon and word. */
export function BasisBadge({ basis, labels, className }:
  { basis: LifecycleBasis | 'mixed' | string; labels?: Partial<Record<LifecycleBasis, string>>; className?: string }) {
  const known = basis in BASIS_LOOK ? basis as LifecycleBasis : null
  const look = known ? BASIS_LOOK[known] : { icon: CircleDashed, className: 'border-border bg-muted text-foreground' }
  const label = known ? (labels?.[known] || BASIS_LABEL[known]) : basis === 'mixed' ? 'Mixed' : String(basis)
  const Icon = look.icon
  return (
    <span className={cn('inline-flex w-fit flex-none items-center gap-0.5 rounded-md border px-1 py-px text-[10.5px] leading-tight font-semibold whitespace-nowrap', look.className, className)}
      data-basis={basis} title={known ? BASIS_HINT[known] : 'Real and simulated records together'}>
      <Icon aria-hidden="true" className="size-3" />{label}
    </span>
  )
}

/** 22-Dec: the badges of a chart's title row - its own basis and each other basis of its series once, without the series
 *  names (a "mixed" chart: its series' bases only). */
export function chartBases(basis: string, series: { basis: string }[]): string[] {
  const own = [...new Set(series.map((s) => s.basis))]
  if (basis === 'mixed' && own.length) return own
  return [basis, ...own.filter((b) => b !== basis)]
}

/** The legend of the badges (one row). */
export function BasisLegend({ labels }: { labels?: Partial<Record<LifecycleBasis, string>> }) {
  return (
    <span className="flex flex-wrap items-center gap-1" aria-label="Data basis" role="group" data-basis-legend="">
      {(Object.keys(BASIS_LOOK) as LifecycleBasis[]).map((b) => <BasisBadge key={b} basis={b} labels={labels} />)}
    </span>
  )
}

const STATUS_LOOK: Record<LifecycleStatus, { icon: LucideIcon; className: string }> = {
  ok: { icon: CircleCheck, className: 'border-transparent bg-success-soft text-success' },
  watch: { icon: Eye, className: 'border-transparent bg-warning-soft text-warning' },
  act: { icon: CircleAlert, className: 'border-transparent bg-danger-soft text-destructive' },
  no_data: { icon: CircleDashed, className: 'border-dashed border-border bg-card text-muted-foreground' },
  open: { icon: Hourglass, className: 'border-dashed border-primary/40 bg-primary-soft text-primary' }, // 22-Dec: not reached yet
}

export function StatusChip({ status, className }: { status: LifecycleStatus | string; className?: string }) {
  const look = STATUS_LOOK[status as LifecycleStatus] ?? STATUS_LOOK.no_data
  const Icon = look.icon
  return (
    <span className={cn('inline-flex w-fit flex-none items-center gap-1 rounded-full border px-1.5 py-px text-[11px] font-medium whitespace-nowrap', look.className, className)}
      data-status={status}>
      <Icon aria-hidden="true" className="size-3" />{statusLabel(status)}
    </span>
  )
}

/** The status of a stage card in words, for its tooltip and screen readers: the status, its text and the alert.
 *  23-Dec (owner): the card has no status dot; its colour is the strip on top. */
export function statusWords(status: LifecycleStatus | string, text?: string | null, alert?: LifecycleAlert | null): string {
  return [
    `Status: ${statusLabel(status)}`, plainText(text),
    alert ? `${alert.level === 'act' ? 'Alert' : 'Watch'}: ${plainText(alert.text)}` : '',
  ].filter(Boolean).join('. ')
}

/** 0 -> 1 over ms when it appears (1 at once with reduced motion or no animation frames). */
function useGrow(active: boolean, ms: number): number {
  const [share, setShare] = useState(() => (active && wantsMotion() ? 0 : 1))
  useEffect(() => {
    if (!active || !wantsMotion() || typeof window.requestAnimationFrame !== 'function') { setShare(1); return }
    let frame = 0
    let start: number | null = null
    const step = (now: number) => {
      if (start == null) start = now
      const t = Math.min(1, Math.max(0, (now - start) / ms))
      setShare(1 - (1 - t) ** 3)
      if (t < 1) frame = window.requestAnimationFrame(step)
    }
    frame = window.requestAnimationFrame(step)
    return () => window.cancelAnimationFrame(frame)
  }, [active, ms])
  return share
}

/** 22-Dec: a number that counts up to its text when it appears (the text as it is with reduced motion); screen readers
 *  get the final text only. */
export function CountUp({ text, className, ms = 700 }: { text: string; className?: string; ms?: number }) {
  const counts = countText(text, 0) != null
  const share = useGrow(counts, ms)
  if (!counts || share >= 1) return <span className={className} data-kpi-value="">{text}</span>
  return (
    <span className={className} data-kpi-value="" data-counting="">
      <span aria-hidden="true">{countText(text, share)}</span><span className="sr-only">{text}</span>
    </span>
  )
}

/** The missing records of a value, in one short line. */
export function MissingNote({ missing, className }: { missing: LifecycleMissing | null | undefined; className?: string }) {
  if (!missing) return null
  const fields = (missing.fields ?? []).filter(Boolean)
  return (
    <p className={cn(NOTE, 'm-0', className)} data-missing-fields={fields.join('|')}>
      {plainText(missing.reason)}{fields.length ? <> Missing: <span className="font-medium text-foreground">{fields.join(', ')}</span>.</> : null}
    </p>
  )
}

/** A KPI tile of a popup: its label, value and basis badge; 22-Dec: the sub line and the missing fields only with
 *  "Show details" (lifecycleDetails). */
export function KpiTile({ kpi, labels }: { kpi: LifecycleKpi; labels?: Partial<Record<LifecycleBasis, string>> }) {
  const missing = kpi.value == null || kpi.basis === 'missing'
  const { shown } = useDetails()
  const label = plainText(kpi.label)
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-muted/40 px-3 py-2" data-kpi={kpi.key}
      {...askAbout({ name: label, value: kpiText(kpi), missing })}>
      <span className="truncate text-[11.5px] font-medium text-muted-foreground" title={label}>{label}</span>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <span className={cn('min-w-0 truncate font-semibold text-heading', missing ? 'text-[14px] text-muted-foreground' : 'text-[19px] leading-tight')}
          data-kpi-value="">{kpiText(kpi)}</span>
        <BasisBadge basis={kpi.basis} labels={labels} />
      </span>
      {shown && kpi.sub && <span className="line-clamp-2 text-[11px] leading-snug text-muted-foreground" data-kpi-sub="">{plainText(kpi.sub)}</span>}
      {shown && missing && <MissingNote missing={kpi.missing} className="line-clamp-3" />}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the tiny visuals

/** The sentence a tiny visual is read as. */
export function visualLabel(visual: LifecycleVisual): string {
  const basis = BASIS_LABEL[visual.basis] ?? visual.basis
  if (visual.kind === 'trend') {
    const shown = visual.points.filter((p) => p.value != null)
    if (!shown.length) return `Trend: ${NO_DATA} (${basis})`
    const first = shown[0]
    const last = shown[shown.length - 1]
    return `Trend from ${unitText(first.value, visual.unit)} in ${first.period} to ${unitText(last.value, visual.unit)} in ${last.period} (${basis})`
  }
  if (visual.kind === 'progress') {
    return `${visual.label}: ${unitText(visual.done, visual.unit)} of ${unitText(visual.total, visual.unit)} (${basis})`
  }
  return `${visual.label}: actual ${unitText(visual.actual, visual.unit)} against plan ${unitText(visual.plan, visual.unit)} (${basis})`
}

/** The points of a sparkline in a 100 x 28 box (a gap where a value is missing: a new piece of the line). */
export function sparkPieces(points: { value: number | null }[]): string[] {
  const values = points.map((p) => p.value)
  const known = values.filter((v): v is number => v != null && Number.isFinite(v))
  if (known.length < 2) return []
  const low = Math.min(...known)
  const high = Math.max(...known)
  const span = high - low || 1
  const step = values.length > 1 ? 100 / (values.length - 1) : 0
  const pieces: string[] = []
  let now: string[] = []
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      if (now.length > 1) pieces.push(now.join(' '))
      now = []
      return
    }
    now.push(`${(i * step).toFixed(1)},${(25 - ((v - low) / span) * 22).toFixed(1)}`)
  })
  if (now.length > 1) pieces.push(now.join(' '))
  return pieces
}

const SHARE = (done: number, total: number) => (total > 0 ? Math.max(0, Math.min(100, (done / total) * 100)) : 0)
const r1 = (v: number) => String(Math.round(v * 10) / 10)

/** 22-Dec: a smooth line through the points (monotone cubic: it never swings above or below the values it joins). */
export function smoothPath(points: [number, number][]): string {
  const n = points.length
  if (n < 2) return ''
  const slope: number[] = []
  for (let i = 0; i < n - 1; i++) slope.push((points[i + 1][1] - points[i][1]) / ((points[i + 1][0] - points[i][0]) || 1))
  const tan = points.map((_, i) => {
    if (i === 0) return slope[0]
    if (i === n - 1) return slope[n - 2]
    return slope[i - 1] * slope[i] <= 0 ? 0 : (slope[i - 1] + slope[i]) / 2
  })
  for (let i = 0; i < n - 1; i++) {
    if (slope[i] === 0) { tan[i] = 0; tan[i + 1] = 0; continue }
    const a = tan[i] / slope[i]
    const b = tan[i + 1] / slope[i]
    const s = a * a + b * b
    if (s > 9) { const k = 3 / Math.sqrt(s); tan[i] = k * a * slope[i]; tan[i + 1] = k * b * slope[i] }
  }
  let d = `M${r1(points[0][0])},${r1(points[0][1])}`
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = points[i]
    const [x1, y1] = points[i + 1]
    const third = (x1 - x0) / 3
    d += ` C${r1(x0 + third)},${r1(y0 + tan[i] * third)} ${r1(x1 - third)},${r1(y1 - tan[i + 1] * third)} ${r1(x1)},${r1(y1)}`
  }
  return d
}

/** An id for an SVG gradient (useId's characters are not all allowed inside url(#...)). */
function useSvgId(prefix: string): string {
  return `${prefix}${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
}

// the sparkline's box: 100 x 28, the line between y 5 and 19 so the soft fill under it has body; it ends a little
// before the right edge so its end dot is never cut by the card
const SPARK_W = 95
const sparkPoint = (p: string): [number, number] => {
  const [x, y] = p.split(',').map(Number)
  return [(x / 100) * SPARK_W, 5 + ((y - 3) / 22) * 14]
}

/** 22-Dec: the trend of a stage card: a smooth line with a soft fill fading down to the card's bottom edge and a dot
 *  at the latest value (an ML forecast's line is dashed). One hue: the brand blue. */
function SparkArea({ visual, label, className }:
  { visual: Extract<LifecycleVisual, { kind: 'trend' }>; label: string; className?: string }) {
  const fill = useSvgId('lc-spark-')
  const pieces = sparkPieces(visual.points).map((p) => p.split(' ').map(sparkPoint))
  if (!pieces.length) return null
  const last = pieces[pieces.length - 1][pieces[pieces.length - 1].length - 1]
  return (
    <span className={cn('lc-spark relative block', className)} role="img" aria-label={label} data-visual="trend">
      <svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true" className="absolute inset-0 block h-full w-full overflow-visible">
        <defs>
          <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="currentColor" stopOpacity="0.24" />
            <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
          </linearGradient>
        </defs>
        {pieces.map((pts, i) => {
          const line = smoothPath(pts)
          const end = pts[pts.length - 1]
          // the last piece's fill runs on flat to the card's edge (the line stops at its dot)
          const edge = i === pieces.length - 1 ? ` L100,${r1(end[1])} L100,28` : ` L${r1(end[0])},28`
          return (
            <g key={line}>
              <path d={`${line}${edge} L${r1(pts[0][0])},28 Z`} fill={`url(#${fill})`} stroke="none" data-spark-area="" />
              <path d={line} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
                vectorEffect="non-scaling-stroke" strokeDasharray={visual.basis === 'predicted' ? '4 3' : undefined} data-spark-line="" />
            </g>
          )
        })}
      </svg>
      {/* the end dot in page pixels (a circle in the stretched box would be an oval) */}
      <span aria-hidden="true" className="lc-spark-dot" style={{ left: `${last[0]}%`, top: `${(last[1] / 28) * 100}%` }} />
    </span>
  )
}

/** The tiny visual of a stage card: a trend as a soft area sparkline, actual against plan as a rounded bar with the
 *  plan mark (amber when over plan); a share has no graphic. bare: no words under a bar (22-Dec, the cards show numbers
 *  only). */
export function TinyVisual({ visual, className, bare = false }: { visual: LifecycleVisual | null; className?: string; bare?: boolean }) {
  if (!visual || visual.kind === 'progress') return null
  const label = plainText(visualLabel(visual))
  if (visual.kind === 'trend') return <SparkArea visual={visual} label={label} className={className} />
  const most = Math.max(visual.actual, visual.plan, 0)
  const actual = SHARE(visual.actual, most)
  const plan = SHARE(visual.plan, most)
  const over = visual.actual > visual.plan
  return (
    <span className={cn('flex min-w-0 flex-col gap-1', className)} role="img" aria-label={label} data-visual="variance">
      <span className="lc-bar relative block h-2 w-full rounded-full">
        <span className={cn('lc-bar-fill block h-full rounded-full', over && 'lc-bar-over')} style={{ width: `${actual}%` }} data-over={over || undefined} />
        <span aria-hidden="true" className="lc-bar-plan absolute -top-1 h-4 w-[3px] rounded-full" style={{ left: `calc(${plan}% - 1.5px)` }} />
      </span>
      {!bare && <span className="truncate text-[10.5px] text-muted-foreground" aria-hidden="true">{plainText(visual.label)}</span>}
    </span>
  )
}
