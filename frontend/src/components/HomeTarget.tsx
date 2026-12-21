// 21-Dec: the FY target card on Home (an idea borrowed from a dashboard template's "close the quarter" card, in our own
// blue look). There is NO sales target table, so nothing is invented: the big number is this FY's net sales so far
// (/api/home fy_progress: SUM(net_taxable_value), FY via dim_calendar, never a line after today, up to the data end),
// the chip compares it with the SAME DATES of last FY, and the bar runs to LAST FY'S FULL YEAR, labelled as exactly that
// ("Last FY full year (FY 2025-26) INR 517.0 Cr"); a thin mark on the bar shows where last FY stood on the same dates.
// Under it 3 small tiles from the headline numbers (the welcome banner no longer repeats them): the last complete sales
// month, the open sales orders and the ML forecast of the next month (dashed, "Predicted (ML)"). A tile opens the
// Assistant with its question (the forecast: the ML Dashboard) and lifts a little on hover (the shared "mi-lift").
// Missing data: "Data unavailable" with the reason - never a 0. An older server without fy_progress: the FY number
// from the headline and the bar says why it is missing.
import { Sparkles, Target, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { motion } from 'motion/react'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import { Link, ML_DASHBOARD_PATH } from '../router'
import type { HomeHeadline, HomeKpi, HomeProgress } from '../types'
import { changeText } from './HomeHero'
import { CountText } from './MotionCard'

export const UNAVAILABLE = 'Data unavailable'
const CAPTION = 'text-[11px] font-semibold tracking-[.06em] uppercase text-muted-foreground'
/** The headline numbers the card's small tiles show, in this order. */
export const TILE_KEYS = ['last_month', 'open_orders', 'next_forecast'] as const
/** The KPI cards whose number the target card already shows (Home leaves them out of "Key numbers"). */
export const SHOWN_IN_TARGET = new Set(['fy_sales', 'month_sales', 'open_orders'])
// the KPI card whose question a tile asks on the Assistant
const TILE_ASK: Record<string, string> = { last_month: 'month_sales', open_orders: 'open_orders' }

/** Up / down / flat of a change in tenths (null: no change to show). */
function direction(pct: number | null | undefined): 'up' | 'down' | 'flat' | null {
  if (typeof pct !== 'number' || !Number.isFinite(pct)) return null
  const tenths = Math.round(pct * 10)
  return tenths > 0 ? 'up' : tenths < 0 ? 'down' : 'flat'
}

function ChangeChip({ pct, note }: { pct: number | null | undefined; note: string }) {
  const way = direction(pct)
  if (!way || pct == null) return null
  const Arrow = way === 'down' ? TrendingDown : TrendingUp
  return (
    <Badge variant={way === 'up' ? 'success' : way === 'down' ? 'destructive' : 'secondary'} data-change={way}
      className="h-auto max-w-full justify-start py-0.5 text-left text-[12px] whitespace-normal">
      {way !== 'flat' && <Arrow aria-hidden="true" />}
      <span><span className="font-semibold tabular-nums">{changeText(pct)}</span>{note ? ` ${note}` : ''}</span>
    </Badge>
  )
}

function Unavailable({ reason, className }: { reason: string; className?: string }) {
  return (
    <p data-unavailable="" className={cn('m-0 rounded-lg border border-dashed border-border bg-muted px-3 py-2 text-[12.5px] leading-snug text-muted-foreground', className)}>
      <span className="font-semibold text-heading">{UNAVAILABLE}</span>{reason ? ` - ${reason}` : ''}
    </p>
  )
}

/** The bar: this FY so far against last FY's full year, with last FY's same-dates mark. */
function ProgressBar({ progress }: { progress: HomeProgress }) {
  const [motionOk] = useState(wantsMotion)
  const pct = progress.pct_of_last_fy ?? 0
  const width = `${Math.max(1, Math.min(100, pct)).toFixed(1)}%`
  const mark = progress.same_dates_pct
  const passed = pct >= 100
  return (
    <div className="flex flex-col gap-1.5" data-slot="target-bar">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-[12.5px]">
        <span className="font-semibold text-heading tabular-nums" data-slot="target-pct">
          {passed ? `Passed ${progress.last_fy_label}'s full year (${pct.toFixed(1)}%)` : `${pct.toFixed(1)}% of ${progress.last_fy_label}'s full year`}
        </span>
        <span className="text-muted-foreground" data-slot="target-end" title={progress.last_fy_note}>
          Last FY full year ({progress.last_fy_label}) <b className="font-semibold text-heading tabular-nums">INR {progress.last_fy_total_text}</b>
        </span>
      </div>
      <div role="progressbar" aria-label={`${progress.fy_label} so far against ${progress.last_fy_label}'s full year`}
        aria-valuemin={0} aria-valuemax={Math.max(100, Math.ceil(pct))} aria-valuenow={pct} aria-valuetext={`${pct.toFixed(1)}%`}
        className="relative h-3 w-full overflow-visible rounded-full bg-primary-soft">
        <motion.span data-slot="target-fill" className="block h-full rounded-full bg-primary" style={{ width }}
          initial={motionOk ? { width: 0 } : false} animate={{ width }}
          transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1], delay: motionOk ? 0.15 : 0 }} />
        {mark != null && mark > 0 && mark < 100 && (
          <span data-slot="target-mark" aria-hidden="true" title={`${progress.last_fy_label} on the same dates`}
            className="absolute -top-1 -bottom-1 w-0.5 rounded-full bg-heading/70" style={{ left: `${mark.toFixed(1)}%` }} />
        )}
      </div>
      {mark != null && progress.same_dates != null && (
        <span className="flex items-center gap-1.5 text-[11.5px] text-muted-foreground" data-slot="target-mark-note">
          <span aria-hidden="true" className="inline-block h-3 w-0.5 rounded-full bg-heading/70" />
          {progress.last_fy_label} on the same dates ({progress.same_dates_note}): INR {progress.same_dates_text} ({mark.toFixed(1)}% of its year)
        </span>
      )}
    </div>
  )
}

/** One small tile under the bar (a headline number). */
function Tile({ item, ask }: { item: HomeHeadline; ask?: string }) {
  const estimate = item.key === 'next_forecast'
  const known = item.value != null && item.text !== '-' && item.text !== ''
  const to = estimate ? ML_DASHBOARD_PATH : ask ? `/new?q=${encodeURIComponent(ask)}` : ''
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <span className={cn(CAPTION, 'min-w-0 leading-snug')} data-slot="headline-label">{item.label}</span>
        {estimate && (
          <span data-slot="estimate-tag"
            className="inline-flex flex-none items-center gap-1 rounded-full border border-primary/25 bg-card px-1.5 py-px text-[10px] font-semibold whitespace-nowrap text-primary">
            <Sparkles aria-hidden="true" className="size-3" />Predicted (ML)
          </span>
        )}
      </div>
      {known ? (
        <span data-slot="headline-value" className="text-[20px] leading-tight font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">{item.text}</span>
      ) : (
        <span data-slot="headline-value" data-unavailable="" className="text-[14px] leading-tight font-semibold text-muted-foreground">{UNAVAILABLE}</span>
      )}
      {known && <ChangeChip pct={item.change_pct} note={item.change_note} />}
      {item.note && <span className="text-[11.5px] leading-snug text-muted-foreground">{item.note}</span>}
    </>
  )
  const shape = cn('flex h-full min-w-0 flex-col gap-1.5 rounded-xl border px-3.5 py-3',
    estimate ? 'border-dashed border-primary/45 bg-primary-soft/60' : 'border-border bg-card')
  if (!to) return <li data-headline={item.key} className="min-w-0"><div className={shape}>{body}</div></li>
  return (
    <li data-headline={item.key} data-estimate={estimate ? '' : undefined} className="min-w-0">
      <Link to={to} title={estimate ? 'Open the ML Dashboard' : `Ask the Assistant: ${ask}`}
        className={cn(shape, 'mi-lift text-card-foreground! outline-none hover:border-primary/35 hover:text-card-foreground! focus-visible:ring-3 focus-visible:ring-ring/40')}>
        {body}
      </Link>
    </li>
  )
}

export default function HomeTarget({ progress, headline, kpis, loading }:
  { progress?: HomeProgress | null; headline?: HomeHeadline[] | null; kpis?: HomeKpi[]; loading: boolean }) {
  if (loading) {
    return (
      <section aria-label="Sales this financial year" aria-busy="true" className="rounded-2xl border border-border bg-card px-6 py-5">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="mt-3 h-9 w-64 max-w-full" />
        <Skeleton className="mt-4 h-3 w-full rounded-full" />
        <div className="mt-4 grid grid-cols-1 gap-2.5 min-[560px]:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-[92px] rounded-xl" />)}
        </div>
      </section>
    )
  }
  if (!progress && !headline?.length) return null // an older server: nothing to show

  const fy = headline?.find((item) => item.key === 'fy_so_far')
  const tiles = TILE_KEYS.map((key) => headline?.find((item) => item.key === key)).filter((item): item is HomeHeadline => Boolean(item))
  const askOf = (key: string) => kpis?.find((kpi) => kpi.key === TILE_ASK[key])?.ask?.trim() || undefined

  // the big number: the card's own (fy_progress), else the headline's (an older server)
  const ok = progress ? progress.ok && progress.so_far != null : Boolean(fy && fy.value != null && fy.text !== '-')
  const value = progress ? progress.so_far_text : fy?.text ?? ''
  const fyLabel = progress?.fy_label || ''
  const reason = progress ? progress.reason : fy?.note ?? ''

  return (
    <section aria-label="Sales this financial year" data-home-target=""
      className="mi-target @container relative overflow-hidden rounded-2xl border border-border bg-card px-6 pt-5 pb-5 shadow-[0_1px_2px_color-mix(in_srgb,var(--shadow-c)_5%,transparent),0_14px_32px_-26px_color-mix(in_srgb,var(--brand)_45%,transparent)] max-[760px]:px-4">
      {/* a soft brand glow in the corner, only for the eye */}
      <div aria-hidden="true" className="pointer-events-none absolute -top-28 -right-20 size-72 rounded-full bg-primary/8 blur-2xl dark:bg-primary/12" />
      <div className="relative flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <div className="flex min-w-0 items-start gap-3">
            <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-xl bg-primary-soft text-primary">
              <Target className="size-5" />
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className={CAPTION}>{fyLabel ? `${fyLabel} · net sales so far` : 'Net sales this FY so far'}</span>
              <h2 className="m-0 text-[18px] leading-tight font-semibold text-heading">Sales this financial year</h2>
            </div>
          </div>
          {progress?.as_of && (
            <Badge variant="outline" className="border-primary/20 py-1 text-primary" data-slot="target-as-of">up to {progress.as_of}</Badge>
          )}
        </div>

        {ok ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <CountText text={`INR ${value}`} className="text-[34px] leading-none font-bold tracking-tight text-heading tabular-nums max-[760px]:text-[28px]" />
            {progress ? (
              progress.change_pct != null
                ? <ChangeChip pct={progress.change_pct} note={`vs same dates of ${progress.last_fy_label || 'last FY'} (INR ${progress.same_dates_text})`} />
                : progress.compare_reason && <span className="text-[12px] text-muted-foreground" data-slot="target-no-compare">No comparison with last FY: {progress.compare_reason}</span>
            ) : fy && <ChangeChip pct={fy.change_pct} note={fy.change_note} />}
          </div>
        ) : (
          <Unavailable reason={reason || "This FY's sales can't be read right now"} />
        )}

        {ok && (progress
          ? (progress.last_fy_total != null && progress.pct_of_last_fy != null
              ? <ProgressBar progress={progress} />
              : <Unavailable reason={`no full-year comparison: ${progress.last_fy_reason || "last FY's total can't be read"}`} />)
          : <Unavailable reason="no full-year comparison: this server does not send last FY's total yet" />)}

        {tiles.length > 0 && (
          <ul aria-label="This FY at a glance" data-slot="target-tiles" className="grid grid-cols-1 gap-2.5 @min-[520px]:grid-cols-3">
            {tiles.map((item) => <Tile key={item.key} item={item} ask={askOf(item.key)} />)}
          </ul>
        )}
      </div>
    </section>
  )
}
