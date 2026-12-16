// 16-Dec: the Metrics tab of the Manufacturing insights page (GET /api/thread/metrics?product=&from=&to=): the
// dashboard metrics as cards grouped by section (supply, production, quality, delivery, cost). Every card shows its
// value, its REAL / SYNTHETIC badge and "How it is worked out" (formula, source tables, refresh point); its breakdown
// opens below it (the first rows only). The top delays and the top cost overruns are ranked lists, by product and by
// operation. The filters are in the address (?tab=metrics&product=&from=&to=).
import { Search, Timer, TrendingUp } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { insightsApi } from '../insightsApi'
import type { ThreadMetric, ThreadMetrics } from '../insightsTypes'
import { useRouter } from '../router'
import { CAPTION, LABEL, NOTE, num } from './costShared'
import { RANKED_KEYS, SECTIONS, insightsPath, sectionName } from './insightsData'
import { AnyRowsTable, BasisBadge, HowWorkedOut, InsightsState, valueText } from './insightsParts'
import { inr, percent } from './productionData'
import { Panel, useReply } from './productionParts'

export interface MetricsFilter {
  product: string
  from: string
  to: string
}

/** A metric's value with its unit: 'INR 4,480', '66.7 %', '121.8 % of plan', '20 days'. */
export function metricValue(m: Pick<ThreadMetric, 'value' | 'unit'>): string {
  if (m.value === null || m.value === undefined || !Number.isFinite(m.value)) return '-'
  if (m.unit === 'INR') return inr(m.value)
  if (m.unit === '%') return percent(m.value)
  return `${num(m.value, 1)} ${m.unit}`.trim()
}

function Filters({ filter }: { filter: MetricsFilter }) {
  const { navigate } = useRouter()
  const [product, setProduct] = useState(filter.product)
  const go = (change: Partial<MetricsFilter>) => navigate(insightsPath({ tab: 'metrics', ...filter, ...change }), { replace: true })
  const any = !!(filter.product || filter.from || filter.to)

  function submit(event: FormEvent) {
    event.preventDefault()
    go({ product: product.trim().toUpperCase() })
  }

  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Metric filters" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[170px]')}>
        Product
        <Input className="h-9" value={product} onChange={(e) => setProduct(e.target.value)} placeholder="All, or FG00849" maxLength={40} />
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        From
        <Input type="date" className="h-9" value={filter.from} onChange={(e) => go({ from: e.target.value })} />
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        To
        <Input type="date" className="h-9" value={filter.to} onChange={(e) => go({ to: e.target.value })} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Show</Button>
      {any && (
        <Button type="button" variant="ghost" size="sm"
          onClick={() => { setProduct(''); navigate(insightsPath({ tab: 'metrics' }), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

/** One metric: label, value, REAL / SYNTHETIC, the numbers beside it, the note, how it is worked out, the breakdown. */
function MetricCard({ metric }: { metric: ThreadMetric }) {
  const extra = Object.entries(metric.values ?? {})
  return (
    <li className="flex min-w-0 flex-col gap-2.5 rounded-xl border border-border bg-card px-4 py-3.5" data-metric={metric.key}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="m-0 text-[13.5px] leading-snug font-semibold text-heading">{metric.label}</h3>
        <BasisBadge basis={metric.real_or_synthetic} />
      </div>
      <span className="text-[22px] leading-tight font-semibold text-heading tabular-nums" data-metric-value="">{metricValue(metric)}</span>
      {extra.length > 0 && (
        <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[12px]">
          {extra.map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="text-muted-foreground">{nameOfValue(key)}</dt>
              <dd className="m-0 text-foreground tabular-nums">{valueText(key, value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {metric.note && <p className={cn(NOTE, 'm-0')} data-metric-note="">{metric.note}</p>}
      <HowWorkedOut formula={metric.formula} sourceTables={metric.source_tables} refreshPoint={metric.refresh_point}
        basis={metric.real_or_synthetic} />
      {metric.breakdown.length > 0 && (
        <details className="rounded-lg border border-border px-3 py-2 text-[12.5px]" data-breakdown="">
          <summary className="cursor-pointer font-medium text-primary select-none focus-visible:outline-2 focus-visible:outline-ring">
            Breakdown ({metric.breakdown.length} {metric.breakdown.length === 1 ? 'row' : 'rows'})
          </summary>
          <div className="mt-2">
            <AnyRowsTable label={`${metric.label} breakdown`} rows={metric.breakdown} limit={8} />
          </div>
        </details>
      )}
    </li>
  )
}

function nameOfValue(key: string): string {
  // the few keys of "values" that read better in their own words
  const own: Record<string, string> = {
    value_inr: 'Value', p90_days: 'p90 (days)', plan_as_of: 'Plan as of', as_of: 'As of', oldest_days: 'Oldest (days)',
    avg_age_days: 'Average age (days)', avg_days_late_of_late: 'Average days late (late ones)',
  }
  return own[key] ?? key.split('_').join(' ').replace(/^./, (c) => c.toUpperCase()).replace(/\binr\b/g, 'INR').replace(/\bpct\b/g, '%')
}

// ------------------------------------------------------------------------------------------------ the ranked lists

interface RankedLook {
  name: (row: Record<string, unknown>) => string
  main: (row: Record<string, unknown>) => string
  sub: (row: Record<string, unknown>) => string
}

const text = (v: unknown) => (v === null || v === undefined ? '' : String(v))
const n = (v: unknown) => (typeof v === 'number' ? v : null)

const RANKED: Record<string, RankedLook> = {
  top_delays_product: {
    name: (r) => `${text(r.product_code)}${r.description ? ` - ${text(r.description)}` : ''}`,
    main: (r) => `${num(n(r.total_delay_hours), 1)} h late in total`,
    sub: (r) => `${num(n(r.late_orders), 0)} of ${num(n(r.orders), 0)} orders late · longest ${num(n(r.max_delay_hours), 1)} h`,
  },
  top_delays_operation: {
    name: (r) => text(r.operation),
    main: (r) => `${num(n(r.excess_min), 0)} min over plan`,
    sub: (r) => `${num(n(r.late_logs), 0)} of ${num(n(r.logs), 0)} runs over · downtime ${num(n(r.downtime_min), 0)} min`,
  },
  top_overruns_product: {
    name: (r) => `${text(r.product_code)}${r.description ? ` - ${text(r.description)}` : ''}`,
    main: (r) => `${inr(n(r.overrun_inr))} over plan`,
    sub: (r) => `${percent(n(r.overrun_pct), true)} · ${inr(n(r.overrun_per_unit_inr))} a unit`
      + `${r.largest_element ? ` · most in ${text(r.largest_element).replace(/_/g, ' ')}` : ''}`,
  },
  top_overruns_operation: {
    name: (r) => text(r.operation),
    main: (r) => `${inr(n(r.overrun_inr))} over plan`,
    sub: (r) => `${percent(n(r.overrun_pct), true)} · planned ${inr(n(r.planned_inr))}, actual ${inr(n(r.actual_inr))}`,
  },
}

function RankedList({ metric }: { metric: ThreadMetric }) {
  const look = RANKED[metric.key]
  const rows = metric.breakdown.slice(0, 10)
  return (
    <div className="flex min-w-0 flex-col gap-2.5 rounded-xl border border-border bg-card px-4 py-3.5" data-ranked={metric.key}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="m-0 text-[13.5px] font-semibold text-heading">{metric.label}</h3>
        <BasisBadge basis={metric.real_or_synthetic} />
      </div>
      <span className={CAPTION}>Total: {metricValue(metric)}</span>
      {rows.length ? (
        <ol className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label={metric.label}>
          {rows.map((row, i) => (
            <li key={i} className="flex min-w-0 items-start gap-2.5 rounded-lg border border-border px-3 py-2 text-[12.5px]">
              <span className="flex size-6 flex-none items-center justify-center rounded-full bg-primary-soft text-[11.5px] font-semibold text-primary tabular-nums">
                {num(n(row.rank) ?? i + 1, 0)}
              </span>
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate font-medium text-heading" title={look ? look.name(row) : ''}>{look ? look.name(row) : JSON.stringify(row)}</span>
                {look && <span className="text-muted-foreground">{look.sub(row)}</span>}
              </span>
              {look && <span className="flex-none text-right font-semibold whitespace-nowrap text-warning tabular-nums">{look.main(row)}</span>}
            </li>
          ))}
        </ol>
      ) : (
        <p className={cn(NOTE, 'm-0')}>Nothing over plan here.</p>
      )}
      {metric.note && <p className={cn(NOTE, 'm-0')}>{metric.note}</p>}
      <HowWorkedOut formula={metric.formula} sourceTables={metric.source_tables} refreshPoint={metric.refresh_point}
        basis={metric.real_or_synthetic} />
    </div>
  )
}

function Ranked({ metrics }: { metrics: ThreadMetric[] }) {
  const byKey = (key: string) => metrics.find((m) => m.key === key)
  const groups = [
    { id: 'delays', icon: Timer, title: 'Top delays', note: 'Late finished-product orders by product, and operations that took longer than planned.', keys: ['top_delays_product', 'top_delays_operation'] },
    { id: 'overruns', icon: TrendingUp, title: 'Top cost overruns', note: 'Actual against planned production cost, by product and by operation.', keys: ['top_overruns_product', 'top_overruns_operation'] },
  ]
  return (
    <>
      {groups.map((g) => {
        const found = g.keys.map(byKey).filter((m): m is ThreadMetric => !!m)
        if (!found.length) return null
        return (
          <Panel key={g.id} id={`insights-${g.id}`} icon={g.icon} title={g.title} note={g.note}>
            <div className="grid min-w-0 grid-cols-1 gap-3 @min-[900px]:grid-cols-2">
              {found.map((m) => <RankedList key={m.key} metric={m} />)}
            </div>
          </Panel>
        )
      })}
    </>
  )
}

function MetricsBody({ reply }: { reply: ThreadMetrics }) {
  const cards = reply.metrics.filter((m) => !RANKED_KEYS.includes(m.key))
  const known = SECTIONS.map((s) => s.key)
  const order = [...known, ...Array.from(new Set(cards.map((m) => m.section))).filter((s) => !known.includes(s))]
  return (
    <>
      <p className={cn(NOTE, 'm-0')} data-as-of="">
        {reply.as_of ? `Stock date (real): ${reply.as_of}. ` : ''}
        {reply.cost_version ? <>Cost version: <code className="text-[11.5px]" data-cost-version="">{reply.cost_version}</code></> : null}
      </p>
      {reply.missing_optional.length > 0 && (
        <p className={cn(NOTE, 'm-0')} data-missing-optional="">
          Not generated yet, so not counted: {reply.missing_optional.join(', ')}.
        </p>
      )}
      {!reply.metrics.length && <p className={cn(NOTE, 'm-0')}>No metrics in this reply.</p>}
      {order.map((section) => {
        const inSection = cards.filter((m) => m.section === section)
        if (!inSection.length) return null
        return (
          <Card key={section} className="flex min-w-0 flex-col gap-3 px-5 py-4.5 max-[760px]:px-3.5">
            <section aria-labelledby={`insights-section-${section}`} data-section={section} className="flex min-w-0 flex-col gap-3">
              <h2 id={`insights-section-${section}`} className="m-0 text-[15px] font-semibold text-heading">{sectionName(section)}</h2>
              <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[760px]:grid-cols-2 @min-[1200px]:grid-cols-3">
                {inSection.map((m) => <MetricCard key={m.key} metric={m} />)}
              </ul>
            </section>
          </Card>
        )
      })}
      <Ranked metrics={reply.metrics} />
    </>
  )
}

export function MetricsTab({ filter }: { filter: MetricsFilter }) {
  const key = `metrics|${filter.product}|${filter.from}|${filter.to}`
  const state = useReply(() => insightsApi.metrics(filter.product, filter.from, filter.to), key, "The metrics can't be read right now.")
  return (
    <>
      <Filters key={filter.product} filter={filter} />
      <InsightsState state={state} label="the metrics" notReadyTitle="The production records are not generated yet">
        {(reply) => <MetricsBody reply={reply} />}
      </InsightsState>
    </>
  )
}
