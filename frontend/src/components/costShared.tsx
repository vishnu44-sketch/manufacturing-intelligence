// 09-Dec: small pieces the Cost Estimator's parts share: the type styles, money in INR with Indian grouping, the
// numbers of a geometry, a section card and the red / amber message boxes. Theme colour names only (light + dark).
// 22-Dec: the KPI tile (value or "Data unavailable - <reason>"), a chart card (ECharts, loaded lazily) and the
// "Show ..." / "Hide ..." toggle that folds the details away.
import { ChevronDown, CircleAlert, type LucideIcon, TriangleAlert } from 'lucide-react'
import { type ReactNode, Suspense, lazy } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { CostGeometry } from '../costTypes'
import type { RfqCostChart } from '../rfqCostTypes'

// the RFQ cost estimate popup's chart box draws the same two kinds (bars, the cost-heads donut)
const ChartImage = lazy(() => import('../charts/RfqCostChart'))

/** 22-Dec: one chart of the Cost Estimator: bars (grouped / stacked) or a donut, in the same shape as the RFQ popup's. */
export type CostChartSpec = RfqCostChart

export const CAPTION = 'text-[11px] font-semibold tracking-[.06em] uppercase text-muted-foreground'
export const NOTE = 'text-xs leading-relaxed text-muted-foreground'
export const NUM = 'text-right tabular-nums whitespace-nowrap'
export const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
export const WARN_BOX = 'flex items-start gap-2 rounded-lg border border-warning/25 bg-warning-soft px-3.5 py-2.5 text-[13px] leading-snug text-foreground'
// app.css styles every <select> outside a cascade layer: the properties it sets are marked important (!)
export const SELECT = 'h-9 w-full min-w-0 cursor-pointer rounded-md! border! border-input! bg-card! px-2.5! py-0! text-[13px]! '
  + 'text-foreground! shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-primary! '
  + 'focus-visible:ring-3 focus-visible:ring-primary/15 disabled:cursor-not-allowed disabled:opacity-50'
export const LABEL = 'flex min-w-0 flex-col gap-1 text-[12.5px] font-medium text-heading'

/** Money in INR with Indian grouping, up to 2 decimals: 4520 -> 'INR 4,520', 96.5 -> 'INR 96.5'; '-' when none. */
export function money(n: number | null | undefined): string {
  return Number.isFinite(n) ? `INR ${(n as number).toLocaleString('en-IN', { maximumFractionDigits: 2 })}` : '-'
}

/** 16-Dec: money always to the paise (the Cost Estimator's amounts): 4520 -> 'INR 4,520.00'; '-' when none. */
export function paise(n: number | null | undefined): string {
  return Number.isFinite(n) ? `INR ${(n as number).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '-'
}

/** A number with Indian grouping (places decimals at most); '-' when none. */
export function num(n: number | null | undefined, places = 2): string {
  return Number.isFinite(n) ? (n as number).toLocaleString('en-IN', { maximumFractionDigits: places }) : '-'
}

/** The geometry as label / value lines (the tiles of the part, the hover of a card). */
export function geometryLines(g: CostGeometry | null | undefined): [string, string][] {
  if (!g) return []
  const size = [g.length_mm, g.width_mm, g.height_mm]
  return [
    ['Volume', g.volume_mm3 == null ? '-' : `${num(g.volume_mm3, 0)} mm³`],
    ['Surface area', g.surface_area_mm2 == null ? '-' : `${num(g.surface_area_mm2, 0)} mm²`],
    ['L × W × H', size.every((v) => v == null) ? '-' : `${size.map((v) => num(v, 1)).join(' × ')} mm`],
    ['Finished weight', g.finished_weight_kg == null ? '-' : `${num(g.finished_weight_kg, 3)} kg`],
    ['Raw stock weight', g.stock_weight_kg == null ? '-' : `${num(g.stock_weight_kg, 3)} kg`],
  ]
}

/** A step of the page: a numbered card with its title and a short line under it. */
export function Section({ id, step, icon: Icon, title, note, children, aside }:
  { id: string; step?: number; icon: LucideIcon; title: string; note?: ReactNode; children: ReactNode; aside?: ReactNode }) {
  return (
    <Card className="flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5">
      <section aria-labelledby={`cost-${id}-title`} data-cost-section={id} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <span aria-hidden="true" className="flex size-9 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
            <Icon className="size-[18px]" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id={`cost-${id}-title`} className="m-0 text-[15px] leading-snug font-semibold text-heading">
              {step != null && <span className="text-muted-foreground">{step}. </span>}{title}
            </h2>
            {note && <div className={NOTE}>{note}</div>}
          </div>
          {aside}
        </div>
        {children}
      </section>
    </Card>
  )
}

/** The red box of a failed call, with an optional "Try again". */
export function ErrorBox({ children, action, className }: { children: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn(ERROR_BOX, className)} role="alert">
      <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
      <span className="min-w-0 flex-1">{children}</span>
      {action}
    </div>
  )
}

/** "These inputs are missing": an amber box with the list. */
export function MissingBox({ title, missing, children }: { title: string; missing: string[]; children?: ReactNode }) {
  return (
    <div className={WARN_BOX} role="alert" data-cost-missing="">
      <TriangleAlert aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
      <div className="min-w-0 flex-1">
        <div className="font-semibold text-heading">{title}</div>
        {missing.length > 0 && (
          <ul className="m-0 mt-1 list-disc pl-5" aria-label="Missing inputs">
            {missing.map((m) => <li key={m}>{m}</li>)}
          </ul>
        )}
        {children}
      </div>
    </div>
  )
}

/** 22-Dec: a KPI tile: the label, the value big, a short line under it. missing = "Data unavailable" with the reason. */
export function KpiTile({ label, value, sub, strong, missing, ...rest }:
  { label: string; value?: string; sub?: ReactNode; strong?: boolean; missing?: string } & Record<`data-${string}`, string | undefined>) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-0.5 rounded-lg border px-3.5 py-3',
      strong && !missing ? 'border-primary/30 bg-primary-soft' : 'border-border bg-muted')} data-tile={label}
      data-missing={missing ? '' : undefined} {...rest}>
      <span className={CAPTION}>{label}</span>
      {missing ? (
        <>
          <span className="mt-1 text-[15px] leading-tight font-semibold text-muted-foreground">Data unavailable</span>
          <span className="text-xs text-muted-foreground">{missing}</span>
        </>
      ) : (
        <>
          <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">{value}</span>
          {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
        </>
      )}
    </div>
  )
}

export const TILE_GRID = 'grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-4'

/** 22-Dec: a chart in a bordered card with its title; null chart = "Data unavailable - <reason>". */
export function ChartCard({ title, chart, missing, height = 220, onPick, className }: {
  title: string; chart: CostChartSpec | null; missing?: string; height?: number; onPick?: (key: string) => void; className?: string
}) {
  return (
    <figure className={cn('m-0 flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3.5 py-3', className)}
      data-cost-chart={chart?.key ?? 'missing'}>
      <figcaption className="text-[13px] font-semibold text-heading">{title}</figcaption>
      {chart ? (
        <Suspense fallback={<Skeleton className="w-full rounded-lg" style={{ height }} />}>
          <ChartImage chart={chart} height={height} onPick={onPick} />
        </Suspense>
      ) : (
        <div className="flex items-center rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground"
          style={{ minHeight: 80 }}>
          Data unavailable - {missing || 'nothing to draw'}
        </div>
      )}
    </figure>
  )
}

/** 22-Dec: "Show <what>" / "Hide <what>": folds a detail (a table, the calculation) away by default. */
export function FoldButton({ open, what, onToggle, controls }: { open: boolean; what: string; onToggle: () => void; controls?: string }) {
  return (
    <Button type="button" variant="outline" size="sm" className="self-start" aria-expanded={open} aria-controls={controls}
      onClick={onToggle}>
      <ChevronDown aria-hidden="true" className={cn('transition-transform', open && 'rotate-180')} />
      {open ? 'Hide' : 'Show'} {what}
    </Button>
  )
}
