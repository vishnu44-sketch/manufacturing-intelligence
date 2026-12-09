// ML Dashboard (/ml-dashboard, every user): what the 5 machine-learning models found in the sales data. The models
// run on the server (run_ml, after each data load) and save their results; the cards only read them (one read-only
// call, /api/insights, no AI call). 18-Nov: the cards moved here from ML Insights, which kept only the ML chat
// (until 09-Dec: that chat is the Assistant's now).
// At the top: which data the estimates are made from and when they ran; then the cards, each with a small
// "Ask about this" button - it opens the Assistant and asks the card's question there once, in a new chat
// (/new?ask=<question>; 09-Dec: the ML Insights chat page is gone, the Assistant answers the ML questions):
// 1. Sales forecast - the last 12 sales months and the next 6 (a dashed line over a soft low-high band), the first 3
//    forecast numbers in INR Cr with their range, the model's error on the last 6 months, and (24-Nov) the top-10
//    products by forecast units and the top-10 customers by forecast INR (tables that open on a click);
// 2. Customers at risk - how many High / Medium / Low, and the customers most likely to stop buying;
// 3. Customer groups - a donut of the customers in each group, and a short line per group;
// 4. Cross-sell suggestions (25-Nov, replaces "Bought together") - the market-basket analysis of the invoices: how many
//    products have suggestions, the backtest against the best sellers, the strongest rules and a product-code lookup
//    of one product's top 5 (/api/insights?cross_sell=<code>);
// 5. Raw-material reorder plan (25-Nov, replaces "Stock running out") - what to reorder in all, the ML use forecast of
//    the next 3 months, the materials / units / INR per priority, the most urgent materials and the model line.
// Before the models have run (ready: false) a calm note says so; a failed call shows the usual red box.
// Drawn with Tailwind + shadcn/ui in the theme's colour names only (bg-card, text-heading, success / warning /
// destructive ...), so the page follows the light and the dark theme. The charts (ECharts) load lazily.
import {
  ArrowRight, Boxes, ChevronDown, CircleAlert, Combine, Info, type LucideIcon, Search, Sparkles,
  TrendingDown, TrendingUp, UserRoundX, UsersRound,
} from 'lucide-react'
import { type FormEvent, type ReactNode, Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import { readColours, shortValue } from '../charts/chartOption'
import useThemeName from '../charts/useThemeName'
import { askPath, useRouter } from '../router'
import type {
  CrossSellLookup, InsightsCrossSell, InsightsData, InsightsForecast, InsightsReorder, InsightsReorderItem, InsightsRiskCustomer, InsightsSegment,
} from '../types'

const InsightsChart = lazy(() => import('../charts/InsightsChart'))

// the questions of the cards' "Ask about this" buttons - also the ML questions on the Assistant's start screen
// (ML_QUESTIONS, AskStart.tsx; 09-Dec)
export const ASK = {
  forecast: 'What will our sales be in the next 6 months?',
  risk: 'Which customers might stop buying?',
  segments: 'What customer groups do we have?',
  // 25-Nov: the cross-sell question (the key stays 'pairs', as it was)
  pairs: 'What should we suggest to customers who buy FG00006?',
  // 25-Nov: the reorder plan's question (the key stays 'stock', as it was)
  stock: 'Which raw materials should we reorder first?',
}

/** 09-Dec: the 5 cards' questions in the cards' order - the ML questions on the Assistant's start screen. */
export const ML_QUESTIONS = [ASK.forecast, ASK.risk, ASK.segments, ASK.pairs, ASK.stock]

// the small type styles the page repeats
const CAPTION = 'text-[11px] font-semibold tracking-[.06em] uppercase text-muted-foreground'
const NOTE = 'text-xs leading-relaxed text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
const NUM = 'text-right tabular-nums whitespace-nowrap'
const ROWS_FIRST = 8 // rows a table shows before "Show all"

type Variant = 'success' | 'warning' | 'info' | 'destructive' | 'secondary'

// the soft colour circles of the card icons (text colour = the icon); tokens only
const TONES = {
  brand: 'bg-primary-soft text-primary',
  red: 'bg-danger-soft text-destructive',
  blue: 'bg-info-soft text-info',
  green: 'bg-success-soft text-success',
  amber: 'bg-warning-soft text-warning',
  grey: 'bg-secondary text-heading',
}

// ------------------------------------------------------------------------------------------------ formats

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** A date as the app writes it: '2026-10-31' -> '31-Oct-2026' (read as written, no time zone); '-' when none. */
export function dayText(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? '')
  if (!m) return iso || '-'
  return `${m[3]}-${MONTHS[Number(m[2]) - 1] ?? m[2]}-${m[1]}`
}

/** When the models ran: '2026-11-17T16:00:00' -> '17-Nov-2026, 4:00 PM' (the server's own clock, India time). */
export function runText(iso: string | null | undefined): string {
  const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})/.exec(iso ?? '')
  if (!m) return dayText(iso)
  const hour = Number(m[2])
  return `${dayText(m[1])}, ${hour % 12 || 12}:${m[3]} ${hour < 12 ? 'AM' : 'PM'}`
}

/** Money short in Indian units: 63648019 -> 'INR 6.36 Cr', 2462000 -> 'INR 24.6 L'. */
export const inr = (n: number | null | undefined) => (Number.isFinite(n) ? `INR ${shortValue(n as number)}` : '-')

/** Money in full, Indian grouping (for a hover title): 'INR 6,36,48,019'. */
const inrFull = (n: number) => `INR ${Math.round(n).toLocaleString('en-IN')}`

/** Money in crore, 2 places: 63648019 -> '6.36' (the forecast tiles write 'INR 6.36 Cr'). */
export const crore = (n: number) => (n / 1e7).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** A quantity: whole numbers with Indian grouping, small ones with 1 decimal. */
const qty = (n: number | null | undefined, places = 0) =>
  (Number.isFinite(n) ? (n as number).toLocaleString('en-IN', { maximumFractionDigits: places }) : '-')

const RISK_VARIANT: Record<string, Variant> = { High: 'destructive', Medium: 'warning', Low: 'success' }
const PRIORITY_VARIANT: Record<string, Variant> = {
  Critical: 'destructive', High: 'warning', Medium: 'info', Low: 'secondary', Adequate: 'success',
}
const PRIORITY_ORDER = ['Critical', 'High', 'Medium', 'Low', 'Adequate']
// what each priority means (ml_reorder_plan.risk_priority), for the hover title of its row
const PRIORITY_MEANING: Record<string, string> = {
  Critical: 'No stock left',
  High: 'Runs out within the supplier lead time, before a new order can arrive',
  Medium: 'At or below the reorder point - order now',
  Low: 'Runs out within the lead time + 30 days - order at the next review',
  Adequate: 'Enough stock',
}

// ------------------------------------------------------------------------------------------------ small parts

/** The small button of a card: opens the Assistant and asks its question there once, in a new chat (09-Dec). */
function AskLink({ question }: { question: string }) {
  const { navigate } = useRouter()
  return (
    <button type="button" onClick={() => navigate(askPath(question))} title={`Ask: ${question}`} data-ask=""
      className="group inline-flex flex-none cursor-pointer items-center gap-1 rounded-md text-[12px] font-medium text-primary outline-none hover:text-primary-hover hover:underline focus-visible:ring-3 focus-visible:ring-ring/40">
      Ask about this<span className="sr-only">: {question}</span>
      <ArrowRight aria-hidden="true" className="size-3.5 transition-transform group-hover:translate-x-0.5" />
    </button>
  )
}

/** A card of the page: an icon in a soft circle, the title and a short line under it, the Ask link at the right. */
function InsightCard({ id, icon: Icon, tone, title, note, ask, wide, children }:
  { id: string; icon: LucideIcon; tone: keyof typeof TONES; title: string; note: string; ask: string; wide?: boolean; children: ReactNode }) {
  return (
    <Card className={cn('flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5', wide && '@min-[980px]:col-span-2')}>
      <section aria-label={title} data-insight={id} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <span aria-hidden="true" className={cn('flex size-9 flex-none items-center justify-center rounded-full', TONES[tone])}>
            <Icon className="size-[18px]" />
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="m-0 text-[15px] leading-snug font-semibold text-heading">{title}</h3>
            <div className={NOTE}>{note}</div>
          </div>
          <AskLink question={ask} />
        </div>
        {children}
      </section>
    </Card>
  )
}

/** The counts of a card as small pills: 'High 12', 'Medium 30' ... in the given order (others after them). */
function CountPills({ counts, order, variants, label }:
  { counts: Record<string, number> | undefined; order: string[]; variants: Record<string, Variant>; label: string }) {
  const names = [...order.filter((name) => counts && name in counts), ...Object.keys(counts ?? {}).filter((name) => !order.includes(name))]
  if (!names.length) return null
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label={label}>
      {names.map((name) => (
        <li key={name}>
          <Badge variant={variants[name] ?? 'secondary'} data-count={name} className="h-7 gap-1.5 px-2.5 text-[12px]">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />
            {name}<span className="font-semibold tabular-nums">{qty(counts?.[name])}</span>
          </Badge>
        </li>
      ))}
    </ul>
  )
}

function Chip({ text, variants }: { text: string; variants: Record<string, Variant> }) {
  return <Badge variant={variants[text] ?? 'secondary'} className="text-[11.5px]">{text || '-'}</Badge>
}

/** Nothing from this model (it did not run, or found nothing). */
function NoResults({ children = 'No results from this model yet.' }: { children?: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">{children}</div>
}

/** The first rows of a list, and a button that shows all of them (and fewer again). */
function useFirstRows<T>(items: T[], first = ROWS_FIRST): [T[], ReactNode] {
  const [all, setAll] = useState(false)
  const shown = all ? items : items.slice(0, first)
  const button = items.length > first ? (
    <Button type="button" variant="ghost" size="sm" className="self-start" onClick={() => setAll(!all)} aria-expanded={all}>
      <ChevronDown aria-hidden="true" className={cn('size-4 transition-transform', all && 'rotate-180')} />
      {all ? 'Show fewer' : `Show all ${items.length}`}
    </Button>
  ) : null
  return [shown, button]
}

/** A table in a soft rounded frame (scrolls sideways on a phone). */
function Frame({ children, label }: { children: ReactNode; label: string }) {
  return (
    <div className="overflow-hidden rounded-lg border border-border">
      <Table aria-label={label} className="text-[12.5px]">{children}</Table>
    </div>
  )
}

const ChartWait = ({ height }: { height: number }) => <Skeleton className="w-full rounded-lg" style={{ height }} />

// ------------------------------------------------------------------------------------------------ 1. sales forecast

type ForecastCell = { main: string; sub: string }
type ForecastRow = { key: string; name: string; code: string; total: number; cells: Map<string, ForecastCell> }

/** Rows of a forecast table: one per product / customer, a cell per forecast month, sorted by their total. */
function forecastRows<T extends { month: string }>(items: T[] | undefined, months: string[],
  key: (item: T) => string, name: (item: T) => string, value: (item: T) => number, cell: (item: T) => ForecastCell) {
  const byKey = new Map<string, ForecastRow>()
  for (const item of items ?? []) {
    const k = key(item)
    const row = byKey.get(k) ?? { key: k, name: name(item), code: k, total: 0, cells: new Map() }
    row.cells.set(item.month, cell(item))
    row.total += value(item) || 0
    byKey.set(k, row)
    if (!months.includes(item.month)) months.push(item.month)
  }
  return [...byKey.values()].sort((a, b) => b.total - a.total).slice(0, 10)
}

/** 24-Nov: the top products by forecast units (units, their range and INR per month) and the top customers by
 *  forecast INR - the multivariate forecast has every product and customer; the server sends the top 10 of each. */
function forecastTables(forecast: InsightsForecast) {
  const months = (forecast.months ?? []).map((m) => m.month)
  const products = forecastRows(forecast.products, months, (p) => p.product_code, (p) => p.product_description,
    (p) => p.units, (p) => ({ main: `${qty(p.units)} units`, sub: `${qty(p.low_units)} – ${qty(p.high_units)} · ${inr(p.forecast)}` }))
  const customers = forecastRows(forecast.customers, months, (c) => c.customer_code || c.customer_name,
    (c) => c.customer_name, (c) => c.forecast, (c) => ({ main: inr(c.forecast), sub: `${shortValue(c.low)} – ${shortValue(c.high)}` }))
  return { months, products, customers }
}

/** One forecast table behind a button: a row per product / customer, a column per month and the total. */
function ForecastTable({ id, what, rows, months, total }: {
  id: string; what: string; rows: ForecastRow[]; months: string[]; total: (n: number) => string
}) {
  const [open, setOpen] = useState(false)
  if (!rows.length) return null
  return (
    <div className="flex flex-col gap-2.5">
      <Button type="button" variant="outline" size="sm" className="self-start" aria-expanded={open}
        aria-controls={id} onClick={() => setOpen(!open)}>
        <ChevronDown aria-hidden="true" className={cn('size-4 transition-transform', open && 'rotate-180')} />
        {open ? 'Hide' : 'Show'} the top {rows.length} {what} forecasts
      </Button>
      {open && (
        <div id={id}>
          <Frame label={`Top ${what} forecasts`}>
            <TableHeader>
              <TableRow>
                <TableHead>{what === 'product' ? 'Product' : 'Customer'}</TableHead>
                {months.map((month) => <TableHead key={month} className="text-right">{month}</TableHead>)}
                <TableHead className="text-right">All {months.length} months</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.key}>
                  <TableCell className="min-w-[180px]">
                    <div className="font-medium text-heading">{row.name || row.code}</div>
                    {row.code !== row.name && <div className="text-[11px] text-muted-foreground">{row.code}</div>}
                  </TableCell>
                  {months.map((month) => {
                    const v = row.cells.get(month)
                    return (
                      <TableCell key={month} className={NUM}>
                        {v ? (
                          <>
                            <div className="font-medium text-heading">{v.main}</div>
                            <div className="text-[11px] text-muted-foreground">{v.sub}</div>
                          </>
                        ) : '-'}
                      </TableCell>
                    )
                  })}
                  <TableCell className={cn(NUM, 'font-semibold text-heading')}>{total(row.total)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Frame>
        </div>
      )}
    </div>
  )
}

/** Every forecast month (12 since 18-Nov) in a small table behind a button: month, its dates, the forecast and
 *  the likely range (it widens further ahead). */
function AllMonths({ months }: { months: InsightsForecast['months'] }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="flex flex-col gap-2.5">
      <Button type="button" variant="outline" size="sm" className="self-start" aria-expanded={open}
        aria-controls="insights-all-months" onClick={() => setOpen(!open)}>
        <ChevronDown aria-hidden="true" className={cn('size-4 transition-transform', open && 'rotate-180')} />
        {open ? 'Hide' : 'Show'} all {months.length} forecast months
      </Button>
      {open && (
        <div id="insights-all-months">
          <Frame label="All forecast months">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Sales month</TableHead>
                  <TableHead>Dates</TableHead>
                  <TableHead className="text-right">Forecast</TableHead>
                  <TableHead className="text-right">Likely range</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {months.map((m) => (
                  <TableRow key={m.month} data-all-month={m.month}>
                    <TableCell className="font-medium text-heading">{m.month}</TableCell>
                    <TableCell className="whitespace-nowrap text-muted-foreground">{dayText(m.period_start)} to {dayText(m.period_end)}</TableCell>
                    <TableCell className="text-right tabular-nums" title={inrFull(m.forecast)}>INR {crore(m.forecast)} Cr</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{crore(m.low)} – {crore(m.high)} Cr</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Frame>
        </div>
      )}
    </div>
  )
}

function ForecastCard({ forecast }: { forecast: InsightsForecast | null | undefined }) {
  const tables = useMemo(() => (forecast ? forecastTables(forecast)
    : { months: [] as string[], products: [] as ForecastRow[], customers: [] as ForecastRow[] }), [forecast])
  const months = forecast?.months ?? []
  const history = forecast?.history ?? []
  const label = forecast
    ? `Net sales of the last ${history.length} sales months and the forecast for the next ${months.length}: `
      + months.map((m) => `${m.month} INR ${crore(m.forecast)} Cr (between ${crore(m.low)} and ${crore(m.high)} Cr)`).join(', ')
    : ''
  return (
    <InsightCard id="forecast" icon={TrendingUp} tone="brand" title="Sales forecast" wide ask={ASK.forecast}
      note={`Net sales of the last 12 sales months (21st to 20th) and the expected next ${months.length || 3}, with a likely range`}>
      {!forecast || !months.length ? <NoResults /> : (
        <>
          <Suspense fallback={<ChartWait height={280} />}>
            <InsightsChart kind="forecast" forecast={forecast} label={label} />
          </Suspense>
          {/* the next 3 months as tiles; all the forecast months (12 since 18-Nov) in the table below */}
          <ul className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-3" aria-label="The next 3 sales months">
            {months.slice(0, 3).map((m) => (
              <li key={m.month} data-forecast-month={m.month}
                className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3">
                <span className={CAPTION}>{m.month}</span>
                <span className="text-[11.5px] text-muted-foreground">{dayText(m.period_start)} to {dayText(m.period_end)}</span>
                <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums" title={inrFull(m.forecast)}>
                  INR {crore(m.forecast)} Cr
                </span>
                <span className="text-xs text-muted-foreground tabular-nums">Likely {crore(m.low)} – {crore(m.high)} Cr</span>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            {Number.isFinite(forecast.mape_pct) && (
              <span className="inline-flex items-center gap-1.5 text-[13px] text-heading" data-mape="">
                <Info aria-hidden="true" className="size-4 flex-none text-muted-foreground" />
                Model accuracy: about {Math.round(forecast.mape_pct * 10) / 10}% error (MAPE) on the last 6 months, company total
              </span>
            )}
            {forecast.model && <span className={NOTE}>Model: {forecast.model}</span>}
          </div>
          {months.length > 3 && <AllMonths months={months} />}
          <ForecastTable id="insights-products" what="product" rows={tables.products} months={tables.months}
            total={(n) => `${qty(n)} units`} />
          <ForecastTable id="insights-customers" what="customer" rows={tables.customers} months={tables.months}
            total={(n) => inr(n)} />
        </>
      )}
    </InsightCard>
  )
}

// ------------------------------------------------------------------------------------------------ 2. customers at risk

function ScoreBar({ score, level }: { score: number; level: string }) {
  const value = Math.max(0, Math.min(100, Math.round(score || 0)))
  const fill = level === 'High' ? 'bg-destructive' : level === 'Medium' ? 'bg-warning' : 'bg-success'
  return (
    <div className="flex items-center gap-2" title={`Risk score ${value} of 100 (${level})`}>
      <div className="h-1.5 w-16 flex-none overflow-hidden rounded-full bg-secondary" aria-hidden="true">
        <div className={cn('h-full rounded-full', fill)} style={{ width: `${value}%` }} />
      </div>
      <span className="text-[12px] font-semibold text-heading tabular-nums">{value}</span>
      <span className="sr-only">of 100, {level}</span>
    </div>
  )
}

function Change({ pct }: { pct: number | null }) {
  if (pct === null || !Number.isFinite(pct)) return <span className="text-muted-foreground">-</span>
  const rounded = Math.round(pct)
  const down = rounded < 0
  const Icon = down ? TrendingDown : TrendingUp
  return (
    <span className={cn('inline-flex items-center gap-1 font-semibold tabular-nums', down ? 'text-destructive' : rounded > 0 ? 'text-success' : 'text-muted-foreground')}>
      {rounded !== 0 && <Icon aria-hidden="true" className="size-3.5" />}
      {rounded > 0 ? '+' : ''}{rounded}%
    </span>
  )
}

function RiskCard({ risk }: { risk: InsightsData['risk'] }) {
  const customers: InsightsRiskCustomer[] = risk?.customers ?? []
  const [shown, more] = useFirstRows(customers)
  return (
    <InsightCard id="risk" icon={UserRoundX} tone="red" title="Customers at risk" wide ask={ASK.risk}
      note="Customers who buy less or less often than before, and might stop buying">
      <CountPills counts={risk?.counts} order={['High', 'Medium', 'Low']} variants={RISK_VARIANT} label="Customers by risk" />
      {!customers.length ? <NoResults /> : (
        <>
          <Frame label="Customers at risk">
            <TableHeader>
              <TableRow>
                <TableHead>Customer</TableHead>
                <TableHead>Risk score</TableHead>
                <TableHead>Why</TableHead>
                <TableHead>Last invoice</TableHead>
                <TableHead className="text-right">Last 3 months</TableHead>
                <TableHead className="text-right">3 months before</TableHead>
                <TableHead className="text-right">Change</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((c) => (
                <TableRow key={c.customer_name} data-risk={c.risk_level}>
                  <TableCell className="min-w-[170px] font-medium text-heading">{c.customer_name}</TableCell>
                  <TableCell><ScoreBar score={c.risk_score} level={c.risk_level} /></TableCell>
                  <TableCell className="min-w-[200px] text-[12px]">{c.reason}</TableCell>
                  <TableCell className="whitespace-nowrap">{dayText(c.last_invoice_date)}</TableCell>
                  <TableCell className={NUM} title={inrFull(c.sales_last_3m)}>{inr(c.sales_last_3m)}</TableCell>
                  <TableCell className={NUM} title={inrFull(c.sales_prev_3m)}>{inr(c.sales_prev_3m)}</TableCell>
                  <TableCell className={NUM}><Change pct={c.change_pct} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Frame>
          {more}
        </>
      )}
    </InsightCard>
  )
}

// ------------------------------------------------------------------------------------------------ 3. customer groups

function SegmentsCard({ segments }: { segments: InsightsSegment[] }) {
  // the dots of the list take the donut's colours (the theme's chart palette, in the same order)
  const palette = readColours(useThemeName()).series
  const total = segments.reduce((sum, s) => sum + (s.customers || 0), 0)
  const label = `Customers in each group: ${segments.map((s) => `${s.segment_name} ${s.customers}`).join(', ')}`
  return (
    <InsightCard id="segments" icon={UsersRound} tone="blue" title="Customer groups" ask={ASK.segments}
      note="Customers grouped by how recently, how often and how much they buy">
      {!segments.length ? <NoResults /> : (
        <div className="flex flex-col gap-4">
          <Suspense fallback={<ChartWait height={210} />}>
            <InsightsChart kind="segments" segments={segments} label={label} centre={total.toLocaleString('en-IN')} />
          </Suspense>
          <ul className="flex flex-col divide-y divide-border" aria-label="Customer groups">
            {segments.map((s, i) => (
              <li key={s.segment_name} data-segment={s.segment_name} className="flex flex-col gap-0.5 py-2.5 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="inline-flex items-center gap-2 text-[13.5px] font-semibold text-heading">
                    <span aria-hidden="true" className="size-2.5 flex-none rounded-full" style={{ background: palette[i % palette.length] }} />
                    {s.segment_name}
                  </span>
                  <span className="text-[13px] font-semibold text-heading tabular-nums" title={inrFull(s.sales_inr)}>{inr(s.sales_inr)}</span>
                </div>
                <div className={NOTE}>
                  {qty(s.customers)} customers{total > 0 ? ` (${Math.round((s.customers / total) * 100)}%)` : ''} · last bought about{' '}
                  {qty(s.avg_recency_days)} days ago · {qty(s.avg_invoices, 1)} invoices each on average
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </InsightCard>
  )
}

// ------------------------------------------------------------------------------------------------ 4. cross-sell suggestions

const EVIDENCE_VARIANT: Record<string, Variant> = { strong: 'success', weak: 'warning' }
const EVIDENCE_MEANING: Record<string, string> = {
  strong: 'Seen together on 5 or more invoices',
  weak: 'Seen together on only 2 to 4 invoices',
}

/** '01-May-2026 - 31-Oct-2026' -> 'May–Oct 2026' (anything else as it is). */
export function daySpan(text: string | null | undefined): string {
  const m = /^\d{1,2}-([A-Za-z]{3})-(\d{4})\s*-\s*\d{1,2}-([A-Za-z]{3})-(\d{4})$/.exec((text ?? '').trim())
  return m ? monthSpan(`${m[1]} ${m[2]} - ${m[3]} ${m[4]}`) : text ?? ''
}

const pct2 = (n: number | null | undefined) => (Number.isFinite(n) ? `${(n as number).toFixed(2)} %` : '-')

/** The backtest line: 'Hit Rate@5 19.38 % vs 16.23 % for best sellers, May–Oct 2026'. */
export function crossSellBacktestText(backtest: InsightsCrossSell['backtest'] | undefined): string {
  const rules = backtest?.methods.find((m) => m.used === 'Y')
  if (!backtest || !rules || !Number.isFinite(rules.hit_rate_pct)) return ''
  const other = backtest.methods.find((m) => m.used !== 'Y')
  let text = `Hit Rate@5 ${pct2(rules.hit_rate_pct)}`
  if (other && Number.isFinite(other.hit_rate_pct)) text += ` vs ${pct2(other.hit_rate_pct)} for best sellers`
  const period = daySpan(backtest.test_period)
  return period ? `${text}, ${period}` : text
}

/** A product as two lines: its description, and its code under it. */
function ProductName({ code, description }: { code: string; description: string | null }) {
  return (
    <>
      <div className="font-medium text-heading">{description || code}</div>
      {description && <div className="text-[11px] text-muted-foreground">{code}</div>}
    </>
  )
}

function Evidence({ evidence }: { evidence: string }) {
  return <span title={EVIDENCE_MEANING[evidence]}><Chip text={evidence} variants={EVIDENCE_VARIANT} /></span>
}

/** One product code -> its top 5 suggestions (/api/insights?cross_sell=<code>). */
function CrossSellLookupBox() {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [reply, setReply] = useState<CrossSellLookup | null>(null)
  const [error, setError] = useState('')

  async function look(event: FormEvent) {
    event.preventDefault()
    const wanted = code.trim().toUpperCase()
    if (!wanted || busy) return
    setBusy(true)
    setError('')
    try {
      const found = await api.crossSell(wanted)
      setReply(found)
      if (found.error) setError(found.error)
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, "The cross-sell suggestions can't be read right now."))
      setReply(null)
    } finally {
      setBusy(false)
    }
  }

  const product = reply?.product
  const suggestions = reply?.suggestions ?? []
  return (
    <div className="flex flex-col gap-2.5" data-cross-sell-lookup="">
      <form className="flex flex-wrap items-end gap-2" onSubmit={look} role="search" aria-label="Suggestions for one product">
        <label className="flex min-w-[160px] flex-1 flex-col gap-1">
          <span className={CAPTION}>Product code</span>
          <Input type="text" value={code} maxLength={30} placeholder="e.g. FG00006" autoComplete="off"
            onChange={(event) => setCode(event.target.value)} />
        </label>
        <Button type="submit" size="sm" disabled={busy || !code.trim()}>
          <Search aria-hidden="true" className="size-4" />
          Show suggestions
        </Button>
      </form>
      {busy && <span className="sr-only" role="status">Loading…</span>}
      {error ? (
        <div className={ERROR_BOX} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span>{error}</span>
        </div>
      ) : reply && !product ? (
        <NoResults>No product {reply.product_code} found.</NoResults>
      ) : reply && product && !suggestions.length ? (
        <NoResults>
          No cross-sell suggestions for {product.product_code}{product.product_description ? ` (${product.product_description})` : ''}.
        </NoResults>
      ) : reply && product ? (
        <Frame label={`Top ${suggestions.length} suggestions for ${product.product_code}`}>
          <caption className="caption-top px-3.5 py-2 text-left text-[12px] text-muted-foreground">
            With <span className="font-medium text-heading">{product.product_description || product.product_code}</span>
            {product.product_description ? ` (${product.product_code})` : ''}, customers also bought:
          </caption>
          <TableHeader>
            <TableRow>
              <TableHead>#</TableHead>
              <TableHead>Suggested product</TableHead>
              <TableHead className="text-right">Invoices</TableHead>
              <TableHead className="text-right" title="Of the invoices with this product, the % that also had the suggestion">Confidence</TableHead>
              <TableHead className="text-right" title="How many times more often than by chance">Lift</TableHead>
              <TableHead className="text-right">Stock</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {suggestions.map((s) => (
              <TableRow key={s.suggestion_rank} data-suggestion={s.suggestion_rank}>
                <TableCell className="tabular-nums">{s.suggestion_rank}</TableCell>
                <TableCell className="min-w-[170px]">
                  <ProductName code={s.suggested_code} description={s.suggested_description} />
                  <div className="mt-1"><Evidence evidence={s.evidence} /></div>
                </TableCell>
                <TableCell className={NUM} title={`On ${qty(s.pair_invoices)} of the ${qty(s.product_invoices)} invoices with this product`}>
                  {qty(s.pair_invoices)}
                </TableCell>
                <TableCell className={NUM}>{qty(s.confidence_pct, 2)}%</TableCell>
                <TableCell className={NUM}>{qty(s.lift, 2)}×</TableCell>
                <TableCell className={NUM}>
                  <div>{qty(s.suggested_stock)}</div>
                  {(s.suggested_incoming ?? 0) > 0 && <div className="text-[11px] text-muted-foreground">+{qty(s.suggested_incoming)} on order</div>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Frame>
      ) : null}
    </div>
  )
}

function CrossSellCard({ crossSell }: { crossSell: InsightsData['cross_sell'] }) {
  const rules = crossSell?.rules ?? []
  const [shown, more] = useFirstRows(rules)
  const backtest = crossSellBacktestText(crossSell?.backtest)
  const methods = crossSell?.backtest?.methods ?? []
  const used = methods.find((m) => m.used === 'Y')
  const other = methods.find((m) => m.used !== 'Y')
  return (
    <InsightCard id="cross-sell" icon={Combine} tone="green" title="Cross-sell suggestions" ask={ASK.pairs}
      note="Products customers bought on the same invoices - what to suggest with a product">
      {!crossSell || !crossSell.products ? <NoResults /> : (
        <>
          <ul className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2" aria-label="Cross-sell in numbers">
            <li data-cross-sell-count="products" className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3">
              <span className={CAPTION}>Products with suggestions</span>
              <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{qty(crossSell.products)}</span>
              <span className="text-xs text-muted-foreground tabular-nums">up to 5 suggestions each</span>
            </li>
            <li data-cross-sell-count="strong" className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3">
              <span className={CAPTION}>Strong suggestions</span>
              <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{qty(crossSell.strong)}</span>
              <span className="text-xs text-muted-foreground tabular-nums">of {qty(crossSell.suggestions)} · seen on 5+ invoices</span>
            </li>
          </ul>
          {backtest && (
            <div className="flex flex-col gap-0.5" data-cross-sell-backtest="">
              <span className="inline-flex items-start gap-1.5 text-[13px] text-heading">
                <Info aria-hidden="true" className="mt-0.5 size-4 flex-none text-muted-foreground" />
                <span>Backtest: {backtest}</span>
              </span>
              {used && (
                <span className={cn(NOTE, 'pl-[22px]')}>
                  At least one of a product's 5 suggestions was on the same invoice in {pct2(used.hit_rate_pct)} of {qty(used.cases)} cases ·
                  Precision@5 {pct2(used.precision_pct)}{other ? ` (best sellers ${pct2(other.precision_pct)})` : ''} ·
                  Recall@5 {pct2(used.recall_pct)}{other ? ` (best sellers ${pct2(other.recall_pct)})` : ''}
                </span>
              )}
            </div>
          )}
          {!rules.length ? <NoResults>No strong suggestions yet.</NoResults> : (
            <>
              <Frame label="Strongest cross-sell suggestions">
                <TableHeader>
                  <TableRow>
                    <TableHead>Product → suggest</TableHead>
                    <TableHead className="text-right">Invoices</TableHead>
                    <TableHead className="text-right" title="Of the invoices with the first product, the % that also had the second">Confidence</TableHead>
                    <TableHead className="text-right" title="How many times more often than by chance">Lift</TableHead>
                    <TableHead>Evidence</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((r) => (
                    <TableRow key={`${r.product_code}>${r.suggested_code}`} data-rule="">
                      <TableCell className="min-w-[190px]">
                        <div className="font-medium text-heading" title={r.product_code}>{r.product_description || r.product_code}</div>
                        <div className="text-[12px] text-muted-foreground">
                          <span aria-hidden="true" className="font-semibold text-primary">→ </span>
                          <span className="sr-only">suggest </span>
                          <span title={r.suggested_code}>{r.suggested_description || r.suggested_code}</span>
                        </div>
                      </TableCell>
                      <TableCell className={NUM} title={`On ${qty(r.pair_invoices)} of the ${qty(r.product_invoices)} invoices with the first product`}>
                        {qty(r.pair_invoices)}
                      </TableCell>
                      <TableCell className={NUM}>{qty(r.confidence_pct, 2)}%</TableCell>
                      <TableCell className={NUM}>{qty(r.lift, 2)}×</TableCell>
                      <TableCell><Evidence evidence={r.evidence} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Frame>
              {more}
            </>
          )}
          <CrossSellLookupBox />
          <p className={cn(NOTE, 'm-0')} data-cross-sell-note="">
            Suggestions show what customers bought on the same invoices - a purchase association, not proven
            compatibility. Only products in stock or on order are suggested
            {crossSell.stock_report_date ? ` (stock report of ${dayText(crossSell.stock_report_date)})` : ''}.
          </p>
        </>
      )}
    </InsightCard>
  )
}

// ------------------------------------------------------------------------------------------------ 5. raw-material reorder plan

/** 'Aug 2026 - Oct 2026' -> 'Aug–Oct 2026'; 'Nov 2026 - Jan 2027' -> 'Nov 2026–Jan 2027' (anything else as it is). */
export function monthSpan(text: string | null | undefined): string {
  const m = /^([A-Za-z]{3}) (\d{4})\s*-\s*([A-Za-z]{3}) (\d{4})$/.exec((text ?? '').trim())
  if (!m) return text ?? ''
  return m[2] === m[4] ? `${m[1]}–${m[3]} ${m[4]}` : `${m[1]} ${m[2]}–${m[3]} ${m[4]}`
}

/** The model line of the reorder plan: 'Gradient Boosting, WAPE 10.49 % on Aug–Oct 2026, best of 4'. */
export function reorderModelText(model: InsightsReorder['model'] | undefined): string {
  if (!model?.name) return ''
  const parts = [model.name]
  if (Number.isFinite(model.wape_pct)) {
    parts.push(`WAPE ${model.wape_pct.toFixed(2)} %${model.test_months ? ` on ${monthSpan(model.test_months)}` : ''}`)
  }
  if (model.models > 1) parts.push(`best of ${model.models}`)
  return parts.join(', ')
}

/** The most urgent raw materials first: by priority (Critical .. Adequate), then the fewest days of stock left. */
export function mostUrgent(items: InsightsReorderItem[]): InsightsReorderItem[] {
  const rank = (p: string) => { const i = PRIORITY_ORDER.indexOf(p); return i < 0 ? PRIORITY_ORDER.length : i }
  return [...items].sort((a, b) => rank(a.risk_priority) - rank(b.risk_priority)
    || (a.stock_cover_days ?? Infinity) - (b.stock_cover_days ?? Infinity)
    || a.material_code.localeCompare(b.material_code))
}

/** Materials, units and INR to reorder per priority, and all of them together. */
function PrioritySummary({ reorder }: { reorder: InsightsReorder }) {
  const rows = [...reorder.priorities].sort((a, b) => PRIORITY_ORDER.indexOf(a.priority) - PRIORITY_ORDER.indexOf(b.priority))
  return (
    <Frame label="Reorder by priority">
      <TableHeader>
        <TableRow>
          <TableHead>Priority</TableHead>
          <TableHead className="text-right">Raw materials</TableHead>
          <TableHead className="text-right">To reorder</TableHead>
          <TableHead className="text-right">Units</TableHead>
          <TableHead className="text-right">Value</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((p) => (
          <TableRow key={p.priority} data-priority={p.priority} title={PRIORITY_MEANING[p.priority]}>
            <TableCell><Chip text={p.priority} variants={PRIORITY_VARIANT} /></TableCell>
            <TableCell className={NUM}>{qty(p.materials)}</TableCell>
            <TableCell className={NUM}>{qty(p.reorder_materials)}</TableCell>
            <TableCell className={NUM}>{qty(p.reorder_qty)}</TableCell>
            <TableCell className={NUM} title={inrFull(p.reorder_value)}>{p.reorder_value ? inr(p.reorder_value) : '-'}</TableCell>
          </TableRow>
        ))}
        <TableRow data-priority="all" className="font-semibold text-heading">
          <TableCell>All</TableCell>
          <TableCell className={NUM}>{qty(reorder.materials)}</TableCell>
          <TableCell className={NUM}>{qty(reorder.total.materials)}</TableCell>
          <TableCell className={NUM}>{qty(reorder.total.reorder_qty)}</TableCell>
          <TableCell className={NUM} title={inrFull(reorder.total.reorder_value)}>{inr(reorder.total.reorder_value)}</TableCell>
        </TableRow>
      </TableBody>
    </Frame>
  )
}

function ReorderCard({ reorder }: { reorder: InsightsData['reorder'] }) {
  const items = useMemo(() => mostUrgent(reorder?.items ?? []), [reorder])
  const [shown, more] = useFirstRows(items)
  const months = reorder?.months ?? []
  const model = reorderModelText(reorder?.model)
  const report = reorder?.report_date ?? null
  return (
    <InsightCard id="reorder" icon={Boxes} tone="amber" title="Raw-material reorder plan" wide ask={ASK.stock}
      note={`What to order, from the ML forecast of each raw material's use in the next ${months.length || 3} months and the stock report of ${dayText(report)}`}>
      {!reorder || !reorder.materials ? <NoResults /> : (
        <>
          {/* what to reorder in all, and the use forecast of every raw material together per month */}
          <ul className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[860px]:grid-cols-4" aria-label="To reorder and the use forecast">
            <li data-reorder-total="" className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3">
              <span className={CAPTION}>To reorder</span>
              <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">
                {qty(reorder.total.materials)} materials
              </span>
              <span className="text-xs text-muted-foreground tabular-nums" title={inrFull(reorder.total.reorder_value)}>
                {qty(reorder.total.reorder_qty)} units · {inr(reorder.total.reorder_value)}
              </span>
            </li>
            {months.map((m) => (
              <li key={m.month} data-use-month={m.month}
                className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3">
                <span className={CAPTION}>{m.month}</span>
                <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{qty(m.forecast_qty)} units</span>
                <span className="text-xs text-muted-foreground">Forecast use, all raw materials</span>
              </li>
            ))}
          </ul>
          <PrioritySummary reorder={reorder} />
          {!items.length ? <NoResults>No raw material to reorder.</NoResults> : (
            <>
              <Frame label="Most urgent raw materials">
                <TableHeader>
                  <TableRow>
                    <TableHead>Raw material</TableHead>
                    <TableHead>Priority</TableHead>
                    <TableHead className="text-right">In stock</TableHead>
                    <TableHead className="text-right">Days left</TableHead>
                    <TableHead>Runs out</TableHead>
                    <TableHead>Order by</TableHead>
                    <TableHead className="text-right">Reorder qty</TableHead>
                    <TableHead className="text-right">Reorder value</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((r) => {
                    // an order-by date before the stock report: it should have been ordered already
                    const late = Boolean(r.order_by_date && report && r.order_by_date < report)
                    return (
                      <TableRow key={r.material_code} data-reorder={r.risk_priority}>
                        <TableCell className="min-w-[190px]">
                          <div className="font-medium text-heading">{r.material_description || r.material_code}</div>
                          <div className="text-[11px] text-muted-foreground">{r.material_code}</div>
                        </TableCell>
                        <TableCell title={PRIORITY_MEANING[r.risk_priority]}><Chip text={r.risk_priority} variants={PRIORITY_VARIANT} /></TableCell>
                        <TableCell className={NUM}>
                          <div>{qty(r.current_stock)}</div>
                          {r.incoming_qty > 0 && <div className="text-[11px] text-muted-foreground">+{qty(r.incoming_qty)} on order</div>}
                        </TableCell>
                        <TableCell className={cn(NUM, 'font-semibold text-heading')}>
                          {r.stock_cover_days === null ? '-' : qty(r.stock_cover_days)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap">{dayText(r.runout_date)}</TableCell>
                        <TableCell className={cn('whitespace-nowrap', late && 'font-medium text-destructive')}
                          title={late ? `Before the stock report of ${dayText(report)} - order now` : undefined}>
                          {dayText(r.order_by_date)}{late && <span className="sr-only"> (already past)</span>}
                        </TableCell>
                        <TableCell className={NUM}>{r.reorder_qty ? qty(r.reorder_qty) : '-'}</TableCell>
                        <TableCell className={NUM} title={inrFull(r.reorder_value)}>{r.reorder_value ? inr(r.reorder_value) : '-'}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Frame>
              {more}
            </>
          )}
          {model && (
            <span className="inline-flex items-start gap-1.5 text-[13px] text-heading" data-reorder-model=""
              title={reorder.model?.compared?.map((m) => `${m.model}: WAPE ${m.wape_pct.toFixed(2)} %`).join('\n')}>
              <Info aria-hidden="true" className="mt-0.5 size-4 flex-none text-muted-foreground" />
              <span>Use forecast model: {model}</span>
            </span>
          )}
        </>
      )}
    </InsightCard>
  )
}

// ------------------------------------------------------------------------------------------------ before the results

function NotReady() {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-insights-empty="">
      <span aria-hidden="true" className={cn('flex size-10 flex-none items-center justify-center rounded-full', TONES.brand)}>
        <Sparkles className="size-5" />
      </span>
      <div className="flex min-w-0 flex-col gap-1">
        <h3 className="m-0 text-[15px] font-semibold text-heading">No insights yet</h3>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
          The ML results are not ready yet - an admin runs run_ml after each data load.
        </p>
      </div>
    </Card>
  )
}

function PageSkeleton() {
  return (
    <div className="grid grid-cols-1 gap-4 @min-[980px]:grid-cols-2" aria-hidden="true">
      <Skeleton className="h-80 w-full rounded-xl @min-[980px]:col-span-2" />
      <Skeleton className="h-64 w-full rounded-xl" />
      <Skeleton className="h-64 w-full rounded-xl" />
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the page

export default function MlDashboard() {
  const [data, setData] = useState<InsightsData | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let gone = false
    api.insights()
      .then((reply) => { if (!gone) setData(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The insights can't be read right now.")) })
    return () => { gone = true }
  }, [])

  return (
    <section aria-label="ML results" className="ui-scope @container flex min-w-0 flex-col gap-4" data-ml-dashboard="">
      {data?.ready && (
        <p className="m-0 flex items-start gap-2 text-[13px] leading-relaxed text-muted-foreground" data-insights-about="">
          <Sparkles aria-hidden="true" className="mt-0.5 size-4 flex-none text-primary" />
          <span>
            Estimates by machine-learning models on the data up to {dayText(data.data_to)} · last run {runText(data.run_at)}
          </span>
        </p>
      )}
      {error ? (
        <div className={ERROR_BOX} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span>{error}</span>
        </div>
      ) : !data ? (
        <><span className="sr-only" role="status">Loading…</span><PageSkeleton /></>
      ) : !data.ready ? <NotReady /> : (
        <div className="grid grid-cols-1 gap-4 @min-[980px]:grid-cols-2">
          <ForecastCard forecast={data.forecast} />
          <RiskCard risk={data.risk} />
          <SegmentsCard segments={data.segments ?? []} />
          <CrossSellCard crossSell={data.cross_sell} />
          <ReorderCard reorder={data.reorder} />
        </div>
      )}
    </section>
  )
}
