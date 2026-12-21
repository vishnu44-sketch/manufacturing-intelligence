// Home (/, every user): the first page after signing in. From the top:
// - the welcome banner (HomeHero.tsx): the greeting, the India-time clock, the sales month we are in and the
//   FY and a quick start with example questions;
// - 21-Dec: the FY target card (HomeTarget.tsx): this FY's net sales so far with a bar to last FY's full year (no
//   invented target) and the same-dates change, then last month, open orders and the ML forecast as small tiles - the
//   4 headline numbers live here now, and the KPI cards with the same numbers (fy_sales, month_sales, open_orders)
//   are left out of "Key numbers", so every number shows once;
// - the KPI cards (HomeKpiCards.tsx, each with its own look: net sales, customers, products, open orders,
//   stock, the top customer and product - never after today): the number counting up the first time it
//   shows, a small picture of the last sales months (or a few short facts as chips), the change; a click opens
//   the Ask page with a question about that number filled in (nothing is asked until Ask is pressed);
// - the user's last questions (a click opens the saved answer - no AI call).
// 23-Nov: what the app is connected to, the main tables and "How it works" moved to the System page (SystemPage.tsx,
// staff only); the card grids, section titles, error box and icon circles below are shared with it.
// Everything comes from one read-only call (/api/home, no AI call). A part that cannot be read shows its own small
// message and the rest of the page still works (e.g. MySQL down: the KPI cards say so, the rest stays). An older
// server without "headline", "trend", "ask", "facts", "name" or "recent" still works: those parts just do not show.
// The card grids choose their columns from how many cards there are (8 KPI cards: 4 a row, 6: 3 a row), so the
// last row is never left half empty, and every card in a row is as tall as the tallest.
// Drawn with Tailwind + shadcn/ui (Card, Badge, Skeleton); the page's root has the
// class "ui-scope" (see src/tailwind.css). app.css colours every <a> outside a cascade layer: the links' own
// colours are marked (!). app.css also stops every animation when the person asked for less motion.
import { ArrowRight, ChevronRight, CircleAlert, History, type LucideIcon, Sparkles } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import { Link, questionPath } from '../router'
import HomeFeatures from './HomeFeatures'
import HomeHero from './HomeHero'
import HomeTarget, { SHOWN_IN_TARGET } from './HomeTarget'
import { KpiCard, KpiSkeleton } from './HomeKpiCards'
import type { HomeData, HomeRecent, Me } from '../types'
import { usePageHelpContext } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'

// the small type styles the page repeats
export const CAPTION = 'text-[11px] font-semibold tracking-[.06em] uppercase text-muted-foreground'
export const TITLE = 'm-0 text-[15px] font-semibold text-heading'
export const NOTE = 'text-xs leading-relaxed text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-destructive/10 px-3.5 py-2.5 text-[13px] leading-snug text-destructive'

// The card grids. A grid measures the room it has (a container query: its wrapper has the class "@container"),
// not the window: the left menu (236 px, 72 px when slim) and the page's padding leave the content much
// narrower than the window. 1 column on a phone, 2 from 440 px, and the wide count of columns from where
// its cards are still wide enough. The class names are written out in full so Tailwind finds them.
const STEPS: Record<number, string> = {
  1: '',
  2: '@min-[440px]:grid-cols-2',
  3: '@min-[440px]:grid-cols-2 @min-[720px]:grid-cols-3',
  4: '@min-[440px]:grid-cols-2 @min-[900px]:grid-cols-4',
  5: '@min-[440px]:grid-cols-2 @min-[1100px]:grid-cols-5',
}
// an odd number of cards at 2 columns: the last one would stand alone, so it takes the whole row (until the
// wide step)
const ODD_LAST: Record<number, string> = {
  3: '@min-[440px]:[&>*:last-child]:col-span-2 @min-[720px]:[&>*:last-child]:col-span-1',
  4: '@min-[440px]:[&>*:last-child]:col-span-2 @min-[900px]:[&>*:last-child]:col-span-1',
  5: '@min-[440px]:[&>*:last-child]:col-span-2 @min-[1100px]:[&>*:last-child]:col-span-1',
}
// exactly 5 cards (the connections), between 2 columns and 5 in a row: 3 on the first row and 2 wider ones
// below it (a grid of 6 narrow columns: the first 3 cards take 2 each, the last 2 take 3 each)
const FIVE_MIDDLE = '@min-[720px]:grid-cols-6 @min-[720px]:[&>*]:col-span-2 @min-[720px]:[&>*:nth-child(n+4)]:col-span-3 '
  + '@min-[1100px]:[&>*]:col-span-1 @min-[1100px]:[&>*:nth-child(n+4)]:col-span-1'

/** How many columns a grid of `count` cards gets on a wide screen: of 2 to `most` columns, the one that leaves
 *  the fewest empty places in the last row (the most columns when two leave as few). 8 cards, up to 4: 4 a
 *  row; 6 cards: 3 a row; 5 cards, up to 5: all 5 in a row. */
export function wideColumns(count: number, most: number): number {
  if (count <= 1) return 1
  let best = 1
  let fewest = Infinity
  for (let cols = Math.min(most, count, 5); cols >= 2; cols--) {
    const empty = (cols - (count % cols)) % cols
    if (empty < fewest) { best = cols; fewest = empty }
  }
  return best
}

/** The classes of a grid of `count` cards with up to `most` columns on a wide screen. */
export function gridClass(count: number, most: number): string {
  const cols = wideColumns(count, most)
  return ['grid', STEPS[cols],
    count % 2 === 1 && cols > 2 ? ODD_LAST[cols] : '',
    count === 5 && cols === 5 ? FIVE_MIDDLE : '',
  ].filter(Boolean).join(' ')
}

/** A grid of cards in its own measuring box (see STEPS). The cards in a row stretch to the same height. */
export function CardGrid({ count, most, className, label, list, grid, children }:
  { count: number; most: number; className?: string; label?: string; list?: boolean; grid?: string; children: ReactNode }) {
  const Tag = list ? 'ul' : 'div'
  return (
    <div className="@container min-w-0">
      <Tag className={`${gridClass(count, most)} ${className ?? ''}`.trim()} data-columns={wideColumns(count, most)}
        data-grid={grid} aria-label={list ? label : undefined}>
        {children}
      </Tag>
    </div>
  )
}

// the soft colour circles of the icons (text colour = the icon). "brand" is the blue brand tint; "danger" is
// real red, only for something that is down. Every tone is a token or a light / dark pair.
const TONES = {
  brand: 'bg-primary-soft text-primary',
  danger: 'bg-destructive/10 text-destructive',
  blue: 'bg-info-soft text-info',
  green: 'bg-success-soft text-success',
  amber: 'bg-warning-soft text-warning',
  purple: 'bg-violet-500/12 text-violet-700 dark:bg-violet-400/15 dark:text-violet-300',
  grey: 'bg-secondary text-heading',
}
type Tone = keyof typeof TONES

// the label and look of a recent question's status
const STATUS: Record<string, [string, 'success' | 'info' | 'secondary' | 'warning' | 'destructive']> = {
  ok: ['Answered', 'success'],
  docs: ['From documents', 'info'],
  memory: ['From memory', 'info'],
  nodata: ['No data', 'secondary'],
  refused: ['Refused', 'warning'],
  general: ['General answer', 'info'], // not about the company: the AI's own answer
  to_ml: ['ML question', 'info'], // an ML question once sent to ML Insights (23-Nov; none since 09-Dec)
  error: ['Failed', 'destructive'],
}

export { greeting } from './HomeHero'

/** A token count written short: '143,064' -> '143k', '1,250,000' -> '1.3M', '950' -> '950'. Text that is not a
 *  number comes back as it is. */
export function shortTokens(text: string): string {
  const n = Number(String(text).replace(/,/g, '').trim())
  if (!String(text).trim() || !Number.isFinite(n)) return text
  const one = (x: number) => x.toLocaleString('en-US', { maximumFractionDigits: 1 })
  if (Math.abs(n) >= 1e6) return `${one(n / 1e6)}M`
  if (Math.abs(n) >= 1e4) return `${Math.round(n / 1e3)}k`
  if (Math.abs(n) >= 1e3) return `${one(n / 1e3)}k`
  return String(n)
}

/** The colour of the usage bar: green, amber above 70%, real red (not the brand) above 90%. */
export function usageColour(pct: number): string {
  return pct > 90 ? 'bg-destructive' : pct > 70 ? 'bg-warning' : 'bg-success'
}

/** A section of the page: a title (and an optional line or link beside it) above its content. */
export function Section({ title, aside, children, label, className }:
  { title: string; aside?: ReactNode; children: ReactNode; label?: string; className?: string }) {
  return (
    <section aria-label={label ?? title} className={cn('flex min-w-0 flex-col gap-2.5', className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h2 className={TITLE}>{title}</h2>
        {aside && <span className={NOTE}>{aside}</span>}
      </div>
      {children}
    </section>
  )
}

export function PartError({ children }: { children: ReactNode }) {
  return (
    <div className={ERROR_BOX} role="alert">
      <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
      <span>{children}</span>
    </div>
  )
}

/** An icon in a soft coloured circle. */
export function IconCircle({ icon: Icon, tone, className }: { icon: LucideIcon; tone: Tone; className?: string }) {
  return (
    <span aria-hidden="true" className={cn('flex size-9 flex-none items-center justify-center rounded-full', TONES[tone], className)}>
      <Icon className="size-[18px]" />
    </span>
  )
}

// ------------------------------------------------------------------------------------------------ recent questions

function RecentRow({ item }: { item: HomeRecent }) {
  const [label, variant] = STATUS[item.status] ?? [item.status || 'Asked', 'secondary']
  return (
    <li data-recent={item.id}>
      <Link to={item.url || questionPath(item.id)} title={item.text}
        className="group flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-heading! outline-none transition-colors hover:bg-muted hover:text-heading! focus-visible:bg-muted focus-visible:ring-3 focus-visible:ring-ring/40 focus-visible:ring-inset max-[760px]:px-3.5">
        <span className="min-w-0 basis-full truncate text-[13.5px] font-medium group-hover:text-primary min-[560px]:basis-0 min-[560px]:flex-1">{item.text}</span>
        <Badge variant={variant} data-status={item.status}>
          <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />{label}
        </Badge>
        <span className="text-xs whitespace-nowrap text-muted-foreground">{item.when}</span>
        <ChevronRight aria-hidden="true" className="size-4 flex-none text-faint group-hover:text-primary max-[559px]:ml-auto" />
      </Link>
    </li>
  )
}

function Recent({ data, examples }: { data: HomeData; examples: string[] }) {
  if (data.recent_error) return <PartError>Your recent questions can't be read right now. {data.recent_error}</PartError>
  // an older server sends no "recent": point to History instead
  if (!data.recent) {
    return (
      <Card className="flex items-center gap-3 px-5 py-4 max-[760px]:px-3.5">
        <IconCircle icon={History} tone="grey" />
        <span className="text-[13px] text-muted-foreground">Your earlier questions and their answers are in <Link to="/history" className="font-medium text-primary! hover:underline">History</Link>.</span>
      </Card>
    )
  }
  if (!data.recent.length) {
    return (
      <Card className="flex flex-col gap-3 px-5 py-4.5 max-[760px]:px-3.5" data-recent-empty="">
        <div className="flex items-center gap-3">
          <IconCircle icon={Sparkles} tone="brand" />
          <div>
            <div className="text-[14px] font-semibold text-heading">No questions yet - try one of these</div>
            <div className={NOTE}>The Assistant opens with the question filled in; nothing is asked until you press Ask.</div>
          </div>
        </div>
        {examples.length > 0 && (
          <ul className="flex flex-col gap-1.5" aria-label="Example questions">
            {examples.map((example) => (
              <li key={example}>
                <Link to={`/new?q=${encodeURIComponent(example)}`}
                  className="flex items-center gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-[13px] text-heading! outline-none transition-colors hover:border-primary/40 hover:text-primary! focus-visible:ring-3 focus-visible:ring-ring/40">
                  <ArrowRight aria-hidden="true" className="size-3.5 flex-none text-primary" />
                  <span className="min-w-0 [overflow-wrap:anywhere]">{example}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    )
  }
  return (
    <Card className="overflow-hidden">
      <ul className="divide-y divide-border" aria-label="Your recent questions">
        {data.recent.slice(0, 5).map((item) => <RecentRow key={item.id} item={item} />)}
      </ul>
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ the page

/** 18-Dec: what Home shows, for the page assistant (pageHelp.tsx): the headline numbers and the key number cards. */
export function homeHelpContext(data: HomeData | null): PageHelpContext {
  const title = 'Home'
  if (!data) return { title }
  const summary = [
    ...(data.headline ?? []).map((h) => `${h.label}: ${h.text}${h.change_pct != null ? ` (${h.change_pct > 0 ? '+' : ''}${h.change_pct}% ${h.change_note})` : ''}`),
    // 21-Dec: the FY target card - only the comparisons the data really has
    ...(data.fy_progress?.ok && data.fy_progress.last_fy_total != null
      ? [`${data.fy_progress.fy_label} so far: ${data.fy_progress.pct_of_last_fy}% of ${data.fy_progress.last_fy_label}'s full year (${data.fy_progress.last_fy_total_text})`]
      : []),
    ...(data.kpi_error ? [] : data.kpis.map((k) => `${k.label}: ${k.text}${k.name ? ` - ${k.name}` : ''}${k.note ? ` (${k.note})` : ''}`)),
  ]
  return { title, selection: { today: data.today }, summary }
}

export default function HomePage({ me }: { me: Me }) {
  const [data, setData] = useState<HomeData | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let gone = false
    api.home()
      .then((reply) => { if (!gone) setData(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The Home page can't be read right now.")) })
    return () => { gone = true }
  }, [])
  usePageHelpContext('home', homeHelpContext(data)) // 18-Dec: the page assistant

  const loading = !data && !error
  const name = data?.first_name || me.name.split(' ')[0] || me.username
  const examples = me.examples.slice(0, 3)
  // 21-Dec: the numbers the target card shows are not repeated as KPI cards (only when the card can show them)
  const kpis = (data?.kpis ?? []).filter((kpi) => !(data?.headline?.length && SHOWN_IN_TARGET.has(kpi.key)))

  return (
    <div className="mi-home ui-scope flex min-w-0 flex-col gap-7">
      {/* 1. welcome: the greeting, the clock, the month / FY and the quick start */}
      <HomeHero name={name} calendar={data?.calendar} loading={loading} examples={examples} />

      {/* 21-Dec: the FY target card - FY so far against last FY (same dates, full year), then 3 small tiles */}
      {!error && <HomeTarget progress={data?.fy_progress} headline={data?.headline} kpis={data?.kpis} loading={loading} />}

      {/* the two big feature cards: the Assistant and the Knowledge graph (no data needed, so always shown) */}
      <HomeFeatures />

      {error && <PartError>{error}</PartError>}

      {/* 2. the KPI cards */}
      {!error && (
        <Section title="Key numbers" aside="Up to today · net sales = invoices minus credit notes, before GST">
          {loading ? (
            <CardGrid count={5} most={5} className="gap-3.5">{Array.from({ length: 5 }, (_, i) => <KpiSkeleton key={i} />)}</CardGrid>
          ) : data?.kpi_error ? (
            <PartError>The key numbers can't be read right now. {data.kpi_error}</PartError>
          ) : (
            <CardGrid count={kpis.length} most={kpis.length === 5 ? 5 : 4} className="gap-3.5" grid="kpis">
              {kpis.map((kpi) => <KpiCard key={kpi.key} kpi={kpi} />)}
            </CardGrid>
          )}
        </Section>
      )}

      {/* 3. recent questions, full width (18-Nov: the "Your usage" card is gone - its token count was the app's own
          estimate, not the Groq account's real numbers) */}
      {!error && (
        <div>
          <Section title="Your recent questions"
            aside={<Link to="/history" className="inline-flex items-center gap-1 font-medium text-primary! hover:text-primary! hover:underline">See all in History<ArrowRight aria-hidden="true" className="size-3.5" /></Link>}>
            {loading ? (
              <Card className="flex flex-col gap-3 px-4 py-4">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-5 w-full" />)}</Card>
            ) : data ? <Recent data={data} examples={examples} /> : null}
          </Section>
        </div>
      )}
    </div>
  )
}
