// 22-Dec: the shared parts of the Product Lifecycle page's machine and quality popups (LifecycleMachinesPopup.tsx,
// LifecycleQualityPopup.tsx): the second dialog on top of the stage popup (Back, title, drill path, close; loading /
// error), a chart card (title, badge per series, the chart with its click drill), a list row and the drill-through
// links (safeThrough: Knowledge graph / Machine Health only). Key presses stay inside the dialog (the stage popup's
// Left / Right arrows do not switch the stage under it).
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { ArrowLeft, ChevronRight, ExternalLink, X } from 'lucide-react'
import { type ReactNode, Suspense, lazy, useRef } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { InsightChart, InsightLink } from '../lifecycleInsightTypes'
import type { LifecycleBasis } from '../lifecycleTypes'
import { Link } from '../router'
import { BasisBadge, CAPTION, NOTE } from './LifecycleParts'
import { safeThrough } from './lifecycleData'

const InsightChartBox = lazy(() => import('../charts/LifecycleInsightChart'))

export type Labels = Partial<Record<LifecycleBasis, string>>

export interface Crumb {
  label: string
  go: (() => void) | null // null: where we are
}

export const ROW = 'flex w-full min-w-0 items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'
export const CHIP = 'inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5 text-[11.5px] transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

export interface InsightDialogProps {
  name: string // data-insight-popup
  title: string
  crumbs: Crumb[]
  canBack: boolean
  onBack: () => void
  onClose: () => void
  error: string
  onRetry: () => void
  ready: boolean
  tools?: ReactNode // beside the title (the stage chips of the quality popup)
  asOf?: string
  children: ReactNode
}

/** The dialog frame. */
export function InsightDialog(props: InsightDialogProps) {
  const { name, title, crumbs, canBack, onBack, onClose, error, onRetry, ready, tools, asOf, children } = props
  const closeButton = useRef<HTMLButtonElement>(null)
  return (
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[90] bg-overlay" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-insight-popup={name}
          onOpenAutoFocus={(e) => { e.preventDefault(); closeButton.current?.focus() }}
          onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
          onKeyDown={(e) => e.stopPropagation()}
          className="ui-scope fixed inset-0 z-[91] flex items-center justify-center p-2 sm:p-4">
          <div className="relative grid h-[min(860px,100%)] w-[min(1320px,100%)] grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)]">
            <header className="flex min-w-0 flex-col gap-1.5 border-b border-border px-4 py-2.5">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <Button type="button" variant="ghost" size="xs" disabled={!canBack} onClick={onBack} aria-label="Back" data-insight-back="">
                  <ArrowLeft aria-hidden="true" />Back
                </Button>
                <AlertDialogPrimitive.Title className="m-0 min-w-0 flex-1 truncate text-[16px] leading-tight font-semibold text-heading">
                  {title}
                </AlertDialogPrimitive.Title>
                <AlertDialogPrimitive.Cancel asChild>
                  <button ref={closeButton} type="button" aria-label="Close" title="Close (Esc)"
                    className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                    <X aria-hidden="true" className="size-4" />
                  </button>
                </AlertDialogPrimitive.Cancel>
              </div>
              {tools}
              <nav aria-label="Drill path" className="min-w-0">
                <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[11.5px] text-muted-foreground" data-insight-crumbs="">
                  {crumbs.map((c, i) => (
                    <li key={`${i}-${c.label}`} className="flex items-center gap-1">
                      {i > 0 && <ChevronRight aria-hidden="true" className="size-3" />}
                      {c.go
                        ? <button type="button" className="rounded hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                          title={`Zoom out to ${c.label}`} data-crumb="" onClick={c.go}>{c.label}</button>
                        : <span aria-current="location" className="font-semibold text-foreground">{c.label}</span>}
                    </li>
                  ))}
                  {asOf && <li className="ml-1">· Data to {asOf}</li>}
                </ol>
              </nav>
            </header>
            {error ? (
              <div className="flex flex-col items-start gap-2 p-5 text-[13px] text-destructive" role="alert" data-insight-error="">
                {error}
                <Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>
              </div>
            ) : !ready ? (
              <div className="flex flex-col gap-3 p-4">
                <span className="sr-only" role="status">Loading…</span>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-5" aria-hidden="true">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-16 rounded-lg" />)}</div>
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2" aria-hidden="true"><Skeleton className="h-60 rounded-lg" /><Skeleton className="h-60 rounded-lg" /></div>
              </div>
            ) : children}
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}

/** One chart with its title, badge (and one per series when there are several) and a hint when it drills. */
export function InsightChartCard({ chart, labels, onPick, hint, wide }:
  { chart: InsightChart; labels?: Labels; onPick?: (key: string) => void; hint?: string; wide?: boolean }) {
  const series = 'series' in chart ? chart.series : []
  const bases = [...new Set(series.map((s) => s.basis))]
  const tall = chart.type === 'readings' || (chart.type === 'measures' && chart.points.length > 6)
  return (
    <section className={cn('flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2', wide && 'xl:col-span-2')}
      aria-label={chart.title} data-chart-card={chart.key}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <h3 className="m-0 min-w-0 text-[12.5px] leading-snug font-semibold text-heading">{chart.title}</h3>
        <BasisBadge basis={chart.basis} labels={labels} />
        {bases.length > 1 && series.map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground" data-series-basis={s.basis}>
            {s.name}<BasisBadge basis={s.basis} labels={labels} />
          </span>
        ))}
      </span>
      <Suspense fallback={<Skeleton className="h-[220px] w-full rounded-lg" />}>
        <InsightChartBox chart={chart} height={tall ? 280 : 220} onPick={onPick} />
      </Suspense>
      {hint && <p className={cn(NOTE, 'm-0')} data-chart-hint="">{hint}</p>}
    </section>
  )
}

/** The drill-through links (only the allowed pages). */
export function ThroughLinks({ links, onLeave }: { links: InsightLink[] | undefined; onLeave?: () => void }) {
  const shown = (links ?? []).map((l) => ({ ...l, href: safeThrough(l.href) })).filter((l) => l.href)
  if (!shown.length) return null
  return (
    <section className="flex min-w-0 flex-col gap-1.5" aria-label="Open elsewhere" data-insight-through="">
      <span className={CAPTION}>Drill through</span>
      {shown.map((l) => (
        <Link key={l.href} to={l.href} className={cn(ROW, 'text-[12.5px] text-foreground!')} data-through={l.page} onClick={onLeave}>
          <ExternalLink aria-hidden="true" className="size-3.5 flex-none text-primary" />
          <span className="min-w-0 flex-1 truncate">{l.label}</span>
        </Link>
      ))}
    </section>
  )
}

/** A list section: a caption and clickable rows. */
export function ListSection({ title, name, children }: { title: string; name: string; children: ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-1.5" aria-label={title} data-insight-list={name}>
      <span className={CAPTION}>{title}</span>
      {children}
    </section>
  )
}

/** One row of a list: a label, a sub line, the value; a chevron when it drills. */
export function ListRow({ label, sub, value, onPick, name, tone }:
  { label: string; sub?: string | null; value?: ReactNode; onPick?: () => void; name: string; tone?: 'act' | 'watch' | 'ok' | null }) {
  const body = (
    <>
      {tone && <span aria-hidden="true" className={cn('size-2 flex-none rounded-full', tone === 'act' ? 'bg-destructive' : tone === 'watch' ? 'bg-warning' : 'bg-success')} />}
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[12.5px] font-medium text-foreground">{label}</span>
        {sub && <span className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">{sub}</span>}
      </span>
      {value != null && <span className="flex-none text-[12.5px] font-semibold text-heading">{value}</span>}
      {onPick && <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />}
    </>
  )
  return onPick
    ? <button type="button" className={ROW} data-insight-row={name} onClick={onPick}>{body}</button>
    : <div className={cn(ROW, 'hover:bg-transparent')} data-insight-row={name}>{body}</div>
}
