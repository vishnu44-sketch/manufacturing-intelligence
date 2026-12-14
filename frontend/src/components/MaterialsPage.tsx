// 10-Dec: Material planning (/materials, every user). What must be bought, and by when, to build what the product
// demand forecast expects? The server takes the demand forecast (units per CALENDAR month) of the finished products
// with a BOM (about 1,100 since 14-Dec), takes off the finished-goods stock and scheduled receipts (= planned
// production), works the component requirements out through a multi-level bill of materials (revision by date,
// units checked, scrap), takes off the usable stock and the incoming supply, and gives the shortages with one
// suggested order per month and its order-by date. Read-only, no AI call (materialsApi.ts). From top to bottom:
//   the SYNTHETIC BOM note - the bill of materials is demonstration data: project assumptions, not real engineering data;
//   the demand scenario (Lower demand | Expected | Higher demand) - it changes only the demand. Lower / Higher put ALL
//     products at their lower / upper bound at once: planning cases, never an 80 % range of a component's requirement;
//   the missing-input states - no demand forecast, no BOM, a stale stock report ...: said in the server's words, and
//     no purchase recommendation is shown for an item whose required input is missing;
//   the plan (/materials): the summary tiles, the input checks, the product demand forecast with its range, the
//     planned production, how the demand model did in past tests, and the components, most urgent first (Buy / Make,
//     reserved stock, overdue orders, substitutes), with a filter by status and by item type;
//   one component (?item=RM0001): MaterialsItem.tsx - its numbers and the drilldown step by step.
// The address keeps the component and the scenario (?scenario=low|high), so Back / Forward and a shared link work.
// Tailwind + shadcn/ui in the theme's colour names only, so the page follows the light and the dark theme.
import { BookOpen, CircleCheck, ClipboardList, FlaskConical, Gauge, Info, ListChecks, PackageSearch, SlidersHorizontal, TrendingUp } from 'lucide-react'
import { Fragment, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { materialsApi } from '../materialsApi'
import type {
  MaterialDemand, MaterialInputs, MaterialIssue, MaterialItem, MaterialMetricRow, MaterialPlan, MaterialProduct,
  MaterialScenario, MaterialStatus, MaterialSummary,
} from '../materialsTypes'
import { Link, useRouter } from '../router'
import { CAPTION, ErrorBox, NOTE, NUM, SELECT, Section, money, num } from './costShared'
import { dayOf } from './maintenanceData'
import {
  BOM_NOTE, SCENARIOS, SCENARIO_NOTE, accuracyRows, filterItems, itemTypes, materialsPath, pct, qty, rangeText,
  scenarioName, segmentText, stampText, statusesOf,
} from './materialsData'
import { Empty, FRAME, IssueList, ItemView, OrderBy, PATH_LINK, StatusBadge, SyntheticMark, leadTime } from './MaterialsItem'
import { CountText } from './MotionCard'

const units = (n: number | null | undefined) => num(n, 1)

// ------------------------------------------------------------------------------------------------ small parts

/** The note on top of every view: the bill of materials is synthetic demonstration data. */
function SyntheticNotice() {
  return (
    <div role="note" aria-label="Synthetic data" data-synthetic-notice=""
      className="flex items-start gap-3 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 max-[760px]:px-3.5">
      <FlaskConical aria-hidden="true" className="mt-0.5 size-5 flex-none text-warning" />
      <div className="min-w-0 text-[13px] leading-relaxed text-foreground">
        <span className="mr-2 inline-flex rounded-md border border-warning/60 bg-card px-1.5 py-px text-[11px] font-bold tracking-[.08em] text-warning">
          SYNTHETIC BOM
        </span>
        The bill of materials on this page is synthetic demonstration data. Its components and quantities are project
        assumptions, not any real company's engineering data. Items marked Synthetic were generated for this demo;
        items without the mark are existing stock items.
      </div>
    </div>
  )
}

/** The demand switch, with what Lower / Higher demand are (planning cases) and what the switch does not change (the BOM). */
function ScenarioCard({ scenario, plan, busy, onScenario }:
  { scenario: MaterialScenario; plan: MaterialPlan | null; busy: boolean; onScenario: (s: MaterialScenario) => void }) {
  const months = plan?.months ?? []
  const horizon = plan?.ready ? [
    plan.as_of ? `Stock as of ${dayOf(plan.as_of)}` : '',
    plan.forecast_to ? `demand forecast from data to ${dayOf(plan.forecast_to)}` : '',
    months.length ? `${months.length} calendar month${months.length === 1 ? '' : 's'} (${months[0].month}${months.length > 1 ? ` – ${months[months.length - 1].month}` : ''})` : '',
  ].filter(Boolean).join(' · ') : ''
  const now = SCENARIOS.find((s) => s.value === scenario)
  return (
    <Section id="scenario" icon={SlidersHorizontal} title="Demand scenario"
      note={horizon ? <span data-materials-horizon="">{horizon}</span> : undefined}
      aside={(
        <Segmented aria-label="Demand scenario" aria-busy={busy || undefined} className="h-auto flex-wrap">
          {SCENARIOS.map((s) => (
            <SegmentedItem key={s.value} pressed={s.value === scenario} title={s.hint} onClick={() => onScenario(s.value)}>
              {s.name}
            </SegmentedItem>
          ))}
        </Segmented>
      )}>
      <div className="flex min-w-0 flex-col gap-2 text-[13px] leading-relaxed text-foreground">
        {now && (
          <p className="m-0" data-materials-scenario-now="">
            <span className="font-semibold text-heading">{now.label}:</span> {(plan?.scenario === scenario && plan.scenario_meaning) || `${now.hint}.`}
          </p>
        )}
        <p className="m-0 flex items-start gap-2" data-materials-scenario-note="">
          <Info aria-hidden="true" className="mt-0.5 size-4 flex-none text-info" />
          <span>{plan?.scenario_note || SCENARIO_NOTE}</span>
        </p>
        <p className="m-0 flex items-start gap-2" data-materials-bom-note="">
          <Info aria-hidden="true" className="mt-0.5 size-4 flex-none text-info" />
          <span>{BOM_NOTE}</span>
        </p>
      </div>
    </Section>
  )
}

// ------------------------------------------------------------------------------------------------ the plan

function Tile({ label, value, sub, tone }: { label: string; value: string; sub: string; tone?: 'danger' | 'warning' }) {
  return (
    <li className={cn('flex min-w-0 flex-col gap-0.5 rounded-lg border px-3.5 py-3',
      tone === 'danger' ? 'border-destructive/25 bg-danger-soft' : tone === 'warning' ? 'border-warning/30 bg-warning-soft' : 'border-border bg-muted')}
      data-tile={label}>
      <span className={CAPTION}>{label}</span>
      <CountText text={value} className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums" />
      <span className="text-xs text-muted-foreground">{sub}</span>
    </li>
  )
}

function SummaryTiles({ summary }: { summary: MaterialSummary }) {
  return (
    <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0 @min-[760px]:grid-cols-3 @min-[1100px]:grid-cols-4 max-[420px]:grid-cols-1"
      aria-label="Plan summary">
      <Tile label="Products planned" value={num(summary.products, 0)} sub="finished products with a BOM" />
      {summary.planned_production != null && (
        <Tile label="Planned production" value={units(summary.planned_production)}
          sub={`units to build, of ${units(summary.forecast_units)} units of demand (after finished stock)`} />
      )}
      <Tile label="Components" value={num(summary.components, 0)} sub="in the bill of materials" />
      <Tile label="Shortages" value={num(summary.shortages, 0)} sub="components short of the requirement"
        tone={summary.shortages > 0 ? 'danger' : undefined} />
      <Tile label="To order now" value={num(summary.order_now, 0)} sub="covered, but under the safety stock"
        tone={summary.order_now > 0 ? 'warning' : undefined} />
      {summary.overdue != null && (
        <Tile label="Overdue orders" value={num(summary.overdue, 0)} sub="order-by date before the stock date"
          tone={summary.overdue > 0 ? 'danger' : undefined} />
      )}
      {!!summary.blocked && (
        <Tile label="Input missing" value={num(summary.blocked, 0)} sub="components with no recommendation shown" tone="warning" />
      )}
      <Tile label="Suggested purchase value" value={money(summary.purchase_value_inr)} sub="for the suggested orders" />
    </ul>
  )
}

/** What is known about the inputs: every missing or doubtful one, the stock date and the finished-goods stock. */
function InputChecks({ inputs, skipped }: { inputs: MaterialInputs; skipped: string[] }) {
  const stock = inputs.stock
  const blocking = inputs.issues.some((i) => (i.severity ?? 'blocking') === 'blocking')
  return (
    <Section id="inputs" icon={ListChecks} title="Input checks"
      note="The plan needs the demand forecast, a bill of materials, planning data and a current stock report. An item whose required input is missing gets no purchase recommendation.">
      {!inputs.issues.length ? (
        <p className="m-0 flex items-start gap-2 text-[13px] leading-relaxed text-foreground" data-materials-inputs-ok="">
          <CircleCheck aria-hidden="true" className="mt-0.5 size-4 flex-none text-success" />
          Every required input is there.
        </p>
      ) : (
        <>
          {blocking && (
            <p className="m-0 text-[13px] font-semibold text-heading" data-materials-inputs-blocking="">
              A required input is missing. No purchase recommendation is shown where it is needed.
            </p>
          )}
          <IssueList issues={inputs.issues} />
        </>
      )}
      <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px] leading-relaxed text-muted-foreground" aria-label="Stock inputs">
        {stock?.as_of && (
          <li data-materials-stock-age="">
            Stock date {dayOf(stock.as_of)}{stock.from_stock_report ? ' (the newest stock report)' : ' (synthetic stock only - no stock report)'}
            {stock.days_older_than_forecast != null && stock.forecast_date
              ? `: ${num(Math.max(0, stock.days_older_than_forecast), 0)} days older than the data of the demand forecast (${dayOf(stock.forecast_date)}).` : '.'}
            {' '}A stock report more than {num(stock.stale_after_days, 0)} days older is treated as out of date.
          </li>
        )}
        {inputs.finished_stock?.text && <li data-materials-finished-stock="">{inputs.finished_stock.text}</li>}
        {skipped.length > 0 && (
          <li data-materials-skipped="">Not planned again, because the month ended on or before the stock date: {skipped.join(', ')}.</li>
        )}
      </ul>
    </Section>
  )
}

function DemandMeta({ demand }: { demand: MaterialDemand }) {
  const fact = (label: string, value: string) => (
    <div className="min-w-0" data-demand-fact={label}>
      <dt className={CAPTION}>{label}</dt>
      <dd className="m-0 text-[13px] font-semibold break-words text-heading">{value}</dd>
    </div>
  )
  return (
    <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3 @min-[760px]:grid-cols-3 @min-[1100px]:grid-cols-6" aria-label="Demand forecast run">
      {fact('Source', `${demand.source} (${demand.month_definition} months)`)}
      {fact('Model version', demand.model_version || '-')}
      {fact('Trained on data to', demand.train_cutoff ? dayOf(demand.train_cutoff) : '-')}
      {fact('Newest data', demand.data_to ? dayOf(demand.data_to) : '-')}
      {fact('Forecast run', stampText(demand.run_at))}
      {fact('Fallback rows', `${num(demand.fallback_rows, 0)} of ${num((demand.methods ?? []).reduce((n, m) => n + m.rows, 0), 0)}`)}
    </dl>
  )
}

// 14-Dec: the BOM demo covers about 1,100 products and 1,800 components - a long list shows a search box and the
// first rows, with a button for more
const PRODUCT_PAGE = 50
const COMPONENT_PAGE = 100
const matches = (q: string, ...texts: (string | null | undefined)[]) => {
  const t = q.trim().toLowerCase()
  return !t || texts.some((x) => (x ?? '').toLowerCase().includes(t))
}

function ListSearch({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Input type="search" aria-label={label} placeholder={label} value={value} maxLength={60}
      className="h-8 w-[260px] max-[520px]:w-full" onChange={(e) => onChange(e.target.value)} />
  )
}

function ShowMore({ shown, total, step, noun, onMore }:
  { shown: number; total: number; step: number; noun: string; onMore: () => void }) {
  if (shown >= total) return null
  return (
    <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground" data-show-more={noun}>
      <span className="tabular-nums">Showing {num(shown, 0)} of {num(total, 0)} {noun}.</span>
      <Button type="button" variant="outline" size="xs" onClick={onMore}>
        Show {num(Math.min(step, total - shown), 0)} more
      </Button>
    </div>
  )
}

/** The product demand forecast with each product's own range, the finished stock and the planned production. */
function Products({ products, scenario, demand }: { products: MaterialProduct[]; scenario: MaterialScenario; demand: MaterialDemand | null | undefined }) {
  const [open, setOpen] = useState<string>('')
  const [q, setQ] = useState('')
  const [limit, setLimit] = useState(PRODUCT_PAGE)
  const found = products.filter((p) => matches(q, p.product_code, p.description, p.family))
  const shownProducts = found.slice(0, limit)
  return (
    <Section id="products" icon={TrendingUp} title="Product demand and planned production"
      note={`Units per calendar month from the product demand forecast (${scenarioName(scenario)}). Planned production = demand - finished stock - scheduled receipts.`}>
      {demand && <DemandMeta demand={demand} />}
      {!!demand?.methods?.length && (
        <p className={cn(NOTE, 'm-0')} data-materials-methods="">
          Forecast methods of the rows used: {demand.methods.map((m) => `${m.method} (${num(m.rows, 0)} rows)`).join('; ')}.
        </p>
      )}
      {products.length > PRODUCT_PAGE && (
        <ListSearch label="Search products (code or name)" value={q} onChange={(v) => { setQ(v); setLimit(PRODUCT_PAGE) }} />
      )}
      {!products.length ? <Empty>No products.</Empty> : !found.length ? <Empty>No product matches this search.</Empty> : (
        <div className={FRAME}>
          <Table aria-label="Products planned" className="text-[12.5px]">
            <TableHeader>
              <TableRow>
                <TableHead>Finished product</TableHead>
                <TableHead>Forecast method</TableHead>
                <TableHead className="text-right">Expected forecast</TableHead>
                <TableHead className="text-right">Demand planned</TableHead>
                <TableHead className="text-right">Finished stock</TableHead>
                <TableHead className="text-right">Scheduled receipts</TableHead>
                <TableHead className="text-right">Stock used</TableHead>
                <TableHead className="text-right">Planned production</TableHead>
                <TableHead><span className="sr-only">Months</span></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shownProducts.map((p) => {
                const months = p.per_month ?? []
                const shown = open === p.product_code
                return (
                  <Fragment key={p.product_code}>
                    <TableRow data-product={p.product_code}>
                      <TableCell className="min-w-[220px]">
                        <span className="block font-medium text-heading">{p.description || p.product_code}</span>
                        <span className="block text-[11.5px] text-muted-foreground">SAP code {p.product_code}{p.family ? ` · ${p.family}` : ''}</span>
                        {(p.issues ?? []).map((issue) => (
                          <span key={issue.code} data-product-issue={issue.code}
                            className={cn('mt-1 block text-[11.5px] leading-snug', issue.code === 'product_never_sold' ? 'text-muted-foreground' : 'text-warning')}>
                            {issue.text}
                          </span>
                        ))}
                      </TableCell>
                      <TableCell className="max-w-[240px]">
                        {p.method || '-'}
                        {p.is_fallback && <Badge variant="warning" className="ml-1.5" data-fallback="">Fallback rule</Badge>}
                        {p.volume_class && <span className="block text-[11.5px] text-muted-foreground">Class: {p.volume_class}</span>}
                      </TableCell>
                      <TableCell className={NUM}>{units(p.expected_units)}</TableCell>
                      <TableCell className={cn(NUM, 'font-semibold text-heading')}>{units(p.forecast_units)}</TableCell>
                      <TableCell className={NUM}>{p.finished_stock === undefined ? '-' : p.finished_stock === null ? 'Unknown' : units(p.finished_stock)}</TableCell>
                      <TableCell className={NUM}>{units(p.finished_incoming)}</TableCell>
                      <TableCell className={NUM}>{units(p.stock_used)}</TableCell>
                      <TableCell className={cn(NUM, 'font-semibold text-heading')}>{units(p.planned_production)}</TableCell>
                      <TableCell className="text-right">
                        {months.length > 0 && (
                          <Button type="button" variant="outline" size="xs" aria-expanded={shown}
                            aria-label={`${shown ? 'Hide' : 'Show'} the months of ${p.product_code}`}
                            onClick={() => setOpen(shown ? '' : p.product_code)}>
                            {shown ? 'Hide months' : 'Months'}
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                    {shown && (
                      <TableRow data-product-months={p.product_code}>
                        <TableCell colSpan={9} className="bg-muted p-3">
                          <div className={cn(FRAME, 'bg-card')}>
                            <Table aria-label={`Months of ${p.product_code}`} className="text-[12.5px]">
                              <TableHeader>
                                <TableRow>
                                  <TableHead>Month</TableHead>
                                  <TableHead className="text-right">Forecast</TableHead>
                                  <TableHead className="text-right">80 % range</TableHead>
                                  <TableHead className="text-right">95 % range</TableHead>
                                  <TableHead className="text-right">Demand planned</TableHead>
                                  <TableHead className="text-right">Scheduled receipts</TableHead>
                                  <TableHead className="text-right">Stock used</TableHead>
                                  <TableHead className="text-right">Planned production</TableHead>
                                  <TableHead>BOM revision</TableHead>
                                </TableRow>
                              </TableHeader>
                              <TableBody>
                                {months.map((m) => (
                                  <TableRow key={m.month}>
                                    <TableCell className="font-medium whitespace-nowrap text-heading">{m.month}</TableCell>
                                    <TableCell className={NUM}>{units(m.forecast_units)}</TableCell>
                                    <TableCell className={NUM}>{rangeText(m.low_units, m.high_units)}</TableCell>
                                    <TableCell className={NUM}>{rangeText(m.low_units_95, m.high_units_95)}</TableCell>
                                    <TableCell className={NUM}>{units(m.demand)}</TableCell>
                                    <TableCell className={NUM}>{units(m.scheduled_receipts)}</TableCell>
                                    <TableCell className={NUM}>{units(m.stock_used)}</TableCell>
                                    <TableCell className={cn(NUM, 'font-semibold text-heading')}>{units(m.planned_production)}</TableCell>
                                    <TableCell>{m.bom_revision ?? '-'}</TableCell>
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          </div>
                          <p className={cn(NOTE, 'm-0 mt-2')}>
                            The ranges are this product's own forecast ranges for one month. They are targets, not guarantees, and
                            they are never added up over products or months.
                          </p>
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
      <ShowMore shown={shownProducts.length} total={found.length} step={PRODUCT_PAGE} noun="products"
        onMore={() => setLimit((n) => n + PRODUCT_PAGE)} />
    </Section>
  )
}

const cell = (row: MaterialMetricRow, name: string) => {
  const value = row[name]
  return value == null || value === '' ? '-' : typeof value === 'number' ? num(value, 2) : String(value)
}

/** The demand model's track record: point accuracy in the final test and how often its ranges held. */
function Performance({ performance, families }:
  { performance: MaterialPlan['model_performance']; families: string[] }) {
  const accuracy = accuracyRows(performance?.accuracy, families)
  const coverage = performance?.coverage ?? []
  const period = accuracy.find((r) => r.period_from_month && r.period_to_month)
  const final = accuracy.some((r) => r.period === 'FINAL_TEST')
  return (
    <Section id="performance" icon={Gauge} title="How the demand model did in past tests"
      note="A track record of past months, never a guarantee for a future month. It is about the product forecast, not about a component's requirement.">
      {!performance || (!accuracy.length && !coverage.length) ? (
        <Empty>
          <span data-materials-no-performance="">No evaluation of the demand model is available, so its past accuracy cannot be shown here.</span>
        </Empty>
      ) : (
        <>
          {accuracy.length > 0 && (
            <>
              <p className={cn(NOTE, 'm-0')} data-materials-accuracy-note="">
                {final ? 'Final test: months that took no part in choosing the method' : 'Backtest'}
                {period ? ` (${period.period_from_month} – ${period.period_to_month})` : ''}. WAPE = the sum of the absolute
                errors as a share of the actual units (lower is better); bias above zero = forecasts too high.
              </p>
              <div className={FRAME}>
                <Table aria-label="Forecast accuracy" className="text-[12.5px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Segment</TableHead>
                      <TableHead>Method</TableHead>
                      <TableHead className="text-right">Values compared</TableHead>
                      <TableHead className="text-right">Months</TableHead>
                      <TableHead className="text-right">WAPE</TableHead>
                      <TableHead className="text-right">Bias</TableHead>
                      <TableHead className="text-right">MAE (units)</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {accuracy.map((r, i) => (
                      <TableRow key={`${r.segment_type}-${r.segment}-${r.method}-${i}`} data-accuracy={`${r.segment_type}:${r.segment}`}>
                        <TableCell className="font-medium text-heading">{segmentText(r)}</TableCell>
                        <TableCell className="max-w-[280px]">{cell(r, 'method')}</TableCell>
                        <TableCell className={NUM}>{cell(r, 'n_values')}</TableCell>
                        <TableCell className={NUM}>{cell(r, 'n_months')}</TableCell>
                        <TableCell className={NUM}>{pct(r.wape_pct)}</TableCell>
                        <TableCell className={NUM}>{pct(r.bias_pct, true)}</TableCell>
                        <TableCell className={NUM}>{cell(r, 'mae')}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </>
          )}
          {coverage.length > 0 && (
            <>
              <p className={cn(NOTE, 'm-0')} data-materials-coverage-note="">
                How often each product's own forecast range held the actual units in the final test (observed coverage, all
                months ahead together). The range target is what the range aims at, not what it achieved.
              </p>
              <div className={FRAME}>
                <Table aria-label="Range coverage" className="text-[12.5px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Segment</TableHead>
                      <TableHead className="text-right">Range target</TableHead>
                      <TableHead className="text-right">Observed coverage</TableHead>
                      <TableHead className="text-right">Where something sold</TableHead>
                      <TableHead className="text-right">Tested</TableHead>
                      <TableHead className="text-right">Months</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {coverage.map((r, i) => (
                      <TableRow key={`${r.segment_type}-${r.segment}-${r.interval_pct}-${i}`} data-coverage={`${r.segment}:${r.interval_pct}`}>
                        <TableCell className="font-medium text-heading">{segmentText(r)}</TableCell>
                        <TableCell className={NUM}>{pct(r.interval_pct)}</TableCell>
                        <TableCell className={NUM}>{r.coverage_pct == null ? 'Too few tested' : pct(r.coverage_pct)}</TableCell>
                        <TableCell className={NUM}>{pct(r.coverage_sold_pct)}</TableCell>
                        <TableCell className={NUM}>{cell(r, 'tested')}</TableCell>
                        <TableCell className={NUM}>{cell(r, 'tested_months')}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </>
          )}
        </>
      )}
    </Section>
  )
}

interface Filters { status: MaterialStatus | ''; type: string }

function Components({ items, scenario, filters, onFilters }:
  { items: MaterialItem[]; scenario: MaterialScenario; filters: Filters; onFilters: (f: Filters) => void }) {
  const types = itemTypes(items)
  const type = types.includes(filters.type) ? filters.type : '' // a type this scenario's list does not have: all
  const [q, setQ] = useState('')
  const [limit, setLimit] = useState(COMPONENT_PAGE)
  const shown = filterItems(items, filters.status, type).filter((i) => matches(q, i.item_code, i.description))
  const listed = shown.slice(0, limit)
  const countOf = (status: MaterialStatus | '') => filterItems(items, status, type).length
  return (
    <Section id="components" icon={ClipboardList} title="Components"
      note="Most urgent first. Open a component to see its recommendation step by step and the finished products it is used in.">
      {!items.length ? <Empty>No components in the plan.</Empty> : (
        <>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Segmented aria-label="Filter by status" className="h-auto flex-wrap">
              {(['', ...statusesOf(items)] as const).map((s) => (
                <SegmentedItem key={s || 'all'} pressed={filters.status === s} onClick={() => onFilters({ status: s, type })}>
                  {s || 'All'} <span className="tabular-nums opacity-70">({countOf(s)})</span>
                </SegmentedItem>
              ))}
            </Segmented>
            <label className="flex items-center gap-2 text-[12.5px] font-medium text-heading">
              <span>Item type</span>
              <select aria-label="Filter by item type" value={type} className={cn(SELECT, 'h-8 w-auto')}
                onChange={(e) => onFilters({ status: filters.status, type: e.target.value })}>
                <option value="">All item types</option>
                {types.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </label>
            {items.length > COMPONENT_PAGE && (
              <ListSearch label="Search components (code or name)" value={q} onChange={(v) => { setQ(v); setLimit(COMPONENT_PAGE) }} />
            )}
            <span className="ml-auto text-xs text-muted-foreground tabular-nums" data-materials-count="">
              {shown.length === items.length ? `${num(items.length, 0)} components` : `${num(shown.length, 0)} of ${num(items.length, 0)} components`}
            </span>
          </div>
          {!shown.length ? (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">
              <span className="flex-1">No component matches these filters.</span>
              <Button type="button" variant="outline" size="xs" onClick={() => { setQ(''); onFilters({ status: '', type: '' }) }}>Clear filters</Button>
            </div>
          ) : (
            <div className={FRAME}>
              <Table aria-label="Components" className="text-[12.5px]">
                <TableHeader>
                  <TableRow>
                    <TableHead>Component</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Buy / Make</TableHead>
                    <TableHead className="text-right">On hand</TableHead>
                    <TableHead className="text-right">Reserved</TableHead>
                    <TableHead className="text-right">Incoming</TableHead>
                    <TableHead className="text-right">Requirement</TableHead>
                    <TableHead className="text-right">Shortage</TableHead>
                    <TableHead className="text-right">Suggested order</TableHead>
                    <TableHead>Order by</TableHead>
                    <TableHead>Supplier</TableHead>
                    <TableHead className="text-right">Lead time</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {listed.map((i) => {
                    const made = i.action === 'Make'
                    const blocked = i.blocked ?? []
                    return (
                      <TableRow key={i.item_code} data-item={i.item_code}>
                        <TableCell className="min-w-[220px]">
                          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <Link to={materialsPath({ item: i.item_code, scenario })} className={PATH_LINK}
                              aria-label={`${i.item_code} ${i.description}`}>
                              {i.item_code}
                            </Link>
                            {i.synthetic && <SyntheticMark />}
                          </span>
                          <span className="block text-foreground">{i.description}</span>
                          <span className="block text-[11.5px] text-muted-foreground">{i.item_type}</span>
                          {!!i.substitutes?.length && (
                            <span className="block text-[11.5px] text-muted-foreground" data-substitutes="">
                              Substitute{i.substitutes.length === 1 ? '' : 's'}: {i.substitutes.map((s) => s.item_code).join(', ')}
                            </span>
                          )}
                        </TableCell>
                        <TableCell className={blocked.length ? 'min-w-[200px]' : undefined}>
                          <StatusBadge status={i.status} />
                          {blocked.map((b) => (
                            <span key={b.code} className="mt-1 block text-[11.5px] leading-snug text-muted-foreground" data-blocked={b.code}>{b.text}</span>
                          ))}
                        </TableCell>
                        <TableCell>{i.action ? <Badge variant={made ? 'info' : 'secondary'} data-action={i.action}>{i.action}</Badge> : '-'}</TableCell>
                        <TableCell className={NUM}>{qty(i.on_hand, i.uom)}</TableCell>
                        <TableCell className={NUM}>{i.reserved ? qty(i.reserved, i.uom) : '-'}</TableCell>
                        <TableCell className={NUM}>{qty(i.incoming, i.uom)}</TableCell>
                        <TableCell className={NUM}>{qty(i.requirement, i.uom)}</TableCell>
                        <TableCell className={cn(NUM, i.shortage_qty > 0 && 'font-semibold text-destructive')}>
                          {i.shortage_qty > 0 ? qty(i.shortage_qty, i.uom) : '-'}
                        </TableCell>
                        <TableCell className={cn(NUM, i.suggested_order_qty > 0 && 'font-semibold text-heading')} data-suggested="">
                          {blocked.length ? 'None - input missing'
                            : made ? ((i.make_qty ?? 0) > 0 ? `Make ${qty(i.make_qty, i.uom)}` : '-')
                              : i.suggested_order_qty > 0 ? qty(i.suggested_order_qty, i.uom) : '-'}
                        </TableCell>
                        <TableCell><OrderBy date={i.order_by_date} overdue={i.order_overdue} /></TableCell>
                        <TableCell>{i.supplier || '-'}</TableCell>
                        <TableCell className={NUM}>{leadTime(i.lead_time_days)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          )}
          <ShowMore shown={listed.length} total={shown.length} step={COMPONENT_PAGE} noun="components"
            onMore={() => setLimit((n) => n + COMPONENT_PAGE)} />
        </>
      )}
    </Section>
  )
}

function Rules({ rules }: { rules: string[] }) {
  return (
    <Section id="rules" icon={BookOpen} title="How the plan is worked out" note="The rules of the calculation, as the server applies them.">
      <ol className="m-0 flex list-decimal flex-col gap-1 pl-5 text-[12.5px] leading-relaxed text-foreground" aria-label="Planning rules">
        {rules.map((rule) => <li key={rule}>{rule}</li>)}
      </ol>
    </Section>
  )
}

// ------------------------------------------------------------------------------------------------ the page

/** ready false: a required input of the whole plan is missing. Says which, in the server's words - and shows no numbers of a plan. */
function NotReady({ issues }: { issues: MaterialIssue[] }) {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-materials-empty="">
      <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
        <PackageSearch className="size-5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <h2 className="m-0 text-[15px] font-semibold text-heading">No material plan yet</h2>
        {!issues.length ? (
          <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
            The pilot data has not been generated yet, so there is no plan to show. No numbers are shown until it is.
          </p>
        ) : (
          <>
            <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
              A required input is missing, so no requirement and no purchase recommendation is shown.
            </p>
            <IssueList issues={issues} label="Missing inputs" />
          </>
        )}
      </div>
    </Card>
  )
}

export default function MaterialsPage({ item = '', scenario = 'expected' }: { item?: string; scenario?: MaterialScenario }) {
  const { navigate } = useRouter()
  const [reply, setReply] = useState<{ scenario: MaterialScenario; plan: MaterialPlan } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [filters, setFilters] = useState<Filters>({ status: '', type: '' })

  useEffect(() => {
    let gone = false
    setError('')
    materialsApi.plan(scenario)
      .then((plan) => { if (!gone) setReply({ scenario, plan }) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setReply(null)
        setError(problemText(err, "The material plan can't be read right now."))
      })
    return () => { gone = true }
  }, [scenario, tries])

  const plan = reply?.plan ?? null
  const shownScenario = reply?.scenario ?? scenario
  const busy = !error && (!reply || shownScenario !== scenario) // the first read, or the plan shown is still the last scenario's
  const items = plan?.items ?? []
  const products = plan?.products ?? []
  const noShortage = !!plan?.ready && !plan.error && items.length > 0 && !plan.summary?.shortages
    && !items.some((i) => i.status === 'Shortage' || i.status === 'Input missing') && plan.inputs?.ok !== false
  return (
    <section aria-label="Material planning" className="ui-scope @container flex min-w-0 flex-col gap-4" data-materials="">
      <SyntheticNotice />
      <ScenarioCard scenario={scenario} plan={plan} busy={busy}
        onScenario={(s) => { if (s !== scenario) navigate(materialsPath({ item, scenario: s }), { replace: true }) }} />
      {error ? (
        <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>
          {error}
        </ErrorBox>
      ) : !plan ? (
        <>
          <span className="sr-only" role="status">Loading…</span>
          <div className="flex flex-col gap-4" aria-hidden="true">
            <Skeleton className="h-24 w-full rounded-xl" />
            <Skeleton className="h-64 w-full rounded-xl" />
          </div>
        </>
      ) : !plan.ready ? (plan.error ? <ErrorBox>{plan.error}</ErrorBox> : <NotReady issues={plan.inputs?.issues ?? []} />)
      : item ? <ItemView key={item} code={item} scenario={scenario} /> : (
        // while another scenario is read the last plan stays, dimmed (aria-busy), so the page does not jump
        <div className={cn('flex min-w-0 flex-col gap-4 transition-opacity', busy && 'opacity-60')} aria-busy={busy || undefined}
          data-materials-plan={shownScenario}>
          {plan.error && <ErrorBox>{plan.error}</ErrorBox>}
          {plan.summary && <SummaryTiles summary={plan.summary} />}
          {plan.inputs && <InputChecks inputs={plan.inputs} skipped={plan.months_skipped ?? []} />}
          {noShortage && (
            <p className="m-0 flex items-start gap-2 rounded-lg border border-success/25 bg-success-soft px-3.5 py-2.5 text-[13px] leading-snug text-foreground"
              role="status" data-materials-no-shortage="">
              <CircleCheck aria-hidden="true" className="mt-px size-4 flex-none text-success" />
              No shortages in the {scenarioName(shownScenario)} case: the usable stock and the incoming supply cover every component's requirement.
            </p>
          )}
          <Products products={products} scenario={shownScenario} demand={plan.demand} />
          {plan.model_performance !== undefined && (
            <Performance performance={plan.model_performance} families={products.map((p) => p.family).filter(Boolean)} />
          )}
          <Components items={items} scenario={scenario} filters={filters} onFilters={setFilters} />
          {!!plan.rules?.length && <Rules rules={plan.rules} />}
        </div>
      )}
    </section>
  )
}
