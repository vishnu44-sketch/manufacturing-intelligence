// 19-Dec: the small pieces of the Product Lifecycle page: the data-basis badge (Real / Simulated / Estimated / Predicted /
// Missing - owner decision 19-Dec, on every KPI and chart of this page), the stage status chip, the alert dot, a KPI's
// value (a missing value reads "No verified data" / "Not connected", never 0), the missing fields, and the tiny visual
// of a stage node (an SVG sparkline, a progress bar or a variance bar - no chart library). Theme colour names only
// (light + dark); a colour always has its word or an icon beside it.
import {
  BadgeCheck, CircleAlert, CircleCheck, CircleDashed, CircleSlash, Eye, FlaskConical, Hourglass, type LucideIcon, Sparkles,
  Target,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { LifecycleAlert, LifecycleBasis, LifecycleKpi, LifecycleMissing, LifecycleStatus, LifecycleVisual } from '../lifecycleTypes'
import { BASIS_HINT, BASIS_LABEL, NO_DATA, kpiText, statusLabel, unitText } from './lifecycleData'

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

/** The alert of a stage: a dot (the words for screen readers and the tooltip) - only when the API sends one. */
export function AlertDot({ alert }: { alert: LifecycleAlert | null | undefined }) {
  if (!alert) return null
  const text = `${alert.level === 'act' ? 'Alert' : 'Watch'}: ${alert.text} (rule: ${alert.rule}; ${BASIS_LABEL[alert.basis] ?? alert.basis})`
  return (
    <span className="relative inline-flex size-2.5 flex-none" title={text} data-alert={alert.level}>
      <span aria-hidden="true" className={cn('absolute inset-0 rounded-full', alert.level === 'act' ? 'bg-destructive' : 'bg-warning')} />
      <span aria-hidden="true" className={cn('absolute -inset-0.5 rounded-full opacity-40 motion-safe:animate-ping', alert.level === 'act' ? 'bg-destructive' : 'bg-warning')} />
      <span className="sr-only">{text}</span>
    </span>
  )
}

/** The missing records of a value, in one short line. */
export function MissingNote({ missing, className }: { missing: LifecycleMissing | null | undefined; className?: string }) {
  if (!missing) return null
  const fields = (missing.fields ?? []).filter(Boolean)
  return (
    <p className={cn(NOTE, 'm-0', className)} data-missing-fields={fields.join('|')}>
      {missing.reason}{fields.length ? <> Missing: <span className="font-medium text-foreground">{fields.join(', ')}</span>.</> : null}
    </p>
  )
}

/** A KPI tile of the popup: its label, value, basis badge, one sub line and the missing fields. */
export function KpiTile({ kpi, labels }: { kpi: LifecycleKpi; labels?: Partial<Record<LifecycleBasis, string>> }) {
  const missing = kpi.value == null || kpi.basis === 'missing'
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-muted/40 px-3 py-2" data-kpi={kpi.key}>
      <span className="truncate text-[11.5px] font-medium text-muted-foreground" title={kpi.label}>{kpi.label}</span>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <span className={cn('min-w-0 truncate font-semibold text-heading', missing ? 'text-[14px] text-muted-foreground' : 'text-[19px] leading-tight')}
          data-kpi-value="">{kpiText(kpi)}</span>
        <BasisBadge basis={kpi.basis} labels={labels} />
      </span>
      {kpi.sub && <span className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">{kpi.sub}</span>}
      {missing && <MissingNote missing={kpi.missing} className="line-clamp-3" />}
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

/** The tiny visual of a stage node. */
export function TinyVisual({ visual, className }: { visual: LifecycleVisual | null; className?: string }) {
  if (!visual) return null
  const label = visualLabel(visual)
  if (visual.kind === 'trend') {
    const pieces = sparkPieces(visual.points)
    if (!pieces.length) return null
    const last = pieces[pieces.length - 1].split(' ').pop()!.split(',')
    return (
      <svg viewBox="0 0 100 28" preserveAspectRatio="none" role="img" aria-label={label} data-visual="trend"
        className={cn('h-6 w-full overflow-visible text-primary', className)}>
        {pieces.map((p) => (
          <polyline key={p} points={p} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round"
            strokeLinecap="round" vectorEffect="non-scaling-stroke" strokeDasharray={visual.basis === 'predicted' ? '3 2' : undefined} />
        ))}
        <circle cx={last[0]} cy={last[1]} r="2" fill="currentColor" vectorEffect="non-scaling-stroke" />
      </svg>
    )
  }
  if (visual.kind === 'progress') {
    const share = SHARE(visual.done, visual.total)
    return (
      <div className={cn('flex min-w-0 flex-col gap-0.5', className)} role="img" aria-label={label} data-visual="progress">
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-primary" style={{ width: `${share}%` }} />
        </div>
        <span className="truncate text-[10.5px] text-muted-foreground" aria-hidden="true">{visual.label}</span>
      </div>
    )
  }
  const most = Math.max(visual.actual, visual.plan, 0)
  const actual = SHARE(visual.actual, most)
  const plan = SHARE(visual.plan, most)
  const over = visual.actual > visual.plan
  return (
    <div className={cn('flex min-w-0 flex-col gap-0.5', className)} role="img" aria-label={label} data-visual="variance">
      <div className="relative h-1.5 w-full rounded-full bg-muted">
        <div className={cn('h-full rounded-full', over ? 'bg-warning' : 'bg-primary')} style={{ width: `${actual}%` }} />
        <span aria-hidden="true" className="absolute -top-0.5 h-2.5 w-0.5 rounded bg-heading" style={{ left: `calc(${plan}% - 1px)` }} />
      </div>
      <span className="truncate text-[10.5px] text-muted-foreground" aria-hidden="true">{visual.label}</span>
    </div>
  )
}
