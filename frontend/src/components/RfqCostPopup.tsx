// 22-Dec (owner's request, item 1): the RFQ cost estimate popup, opened from the RFQ stage popup of the Product
// Lifecycle page (a second dialog on top of it, the same page). It reads /api/lifecycle/v2/rfq-cost (rfqCostApi.ts):
// the RFQs of the stage's scope costed from the STEP files of their products' parts with the Cost Estimator's rule and
// STEP-based ML model (the same numbers as the Cost Estimator page). Power-BI-like: KPI tiles, charts, short rows:
//   level scope    6 KPI tiles (RFQs, lines with a STEP estimate, coverage, estimated cost, cost per unit, share of the
//                  quote), the cost-heads donut, estimate by product / by RFQ result / by STEP part, the newest RFQs;
//   level rfq      one RFQ: its lines (material vs machining stacked, cost share of the quoted price), the heads;
//   level rfq_line one line: its STEP parts (heads per part stacked, costing rule vs ML), each part's batch and range.
// Drill DOWN: a product / result bar, an RFQ row, a line bar or row; drill UP: the breadcrumb and "Zoom out"; drill
// ACROSS: the product's other RFQs, the To Be Costing stage; drill THROUGH: a part bar / row -> the Cost Estimator with
// that part (safeThrough). Every KPI / chart shows its basis badge (the page's 19-Dec exception); a product without a
// STEP part reads "Data unavailable - <reason>", never 0. The drill level lives in this popup (closing it forgets it).
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { ArrowLeftRight, ArrowUpToLine, ChevronRight, Database, ExternalLink, FileBox, Sparkles, X } from 'lucide-react'
import { type ReactNode, Suspense, lazy, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import type { LifecycleBasis, LifecycleStageKey } from '../lifecycleTypes'
import { Link, useRouter } from '../router'
import { rfqCostApi, type RfqCostView } from '../rfqCostApi'
import type { RfqCostChart, RfqCostLine, RfqCostPart, RfqCostReply } from '../rfqCostTypes'
import { BasisBadge, CAPTION, KpiTile, NOTE, chartBases } from './LifecycleParts'
import { type LifecycleScope, VIEW_HINT, VIEW_NAME, dayOf, numText, plainText, safeThrough, scopeWith, unitText } from './lifecycleData'
import { DetailsProvider, PopupDetailsToggle, useDetails } from './lifecycleDetails'

const RfqCostChartBox = lazy(() => import('../charts/RfqCostChart'))

type Labels = Partial<Record<LifecycleBasis, string>>
export const RFQ_STATUSES = ['Won', 'Lost', 'Open', 'No quote'] as const
const ROW = 'flex w-full min-w-0 items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'
const STATUS_TONE: Record<string, string> = {
  Won: 'bg-success-soft text-success', Lost: 'bg-danger-soft text-destructive', Open: 'bg-info-soft text-info',
  'No quote': 'bg-muted text-muted-foreground',
}

export interface RfqCostPopupProps {
  scope: LifecycleScope // the RFQ stage's scope - where the popup starts
  labels?: Labels
  onClose: () => void
  onStage: (scope: LifecycleScope, stage: LifecycleStageKey) => void // drill across to another stage of the page
}

interface View extends RfqCostView { scope: LifecycleScope }

const inr = (v: number | null | undefined) => unitText(v, 'inr')

function StatusTag({ status }: { status: string }) {
  return <span className={cn('inline-flex flex-none items-center rounded-full px-1.5 py-px text-[10.5px] font-semibold', STATUS_TONE[status] ?? 'bg-muted text-foreground')} data-rfq-status={status}>{status}</span>
}

function Unavailable({ reason }: { reason: string }) {
  return <span className="truncate text-[11px] text-muted-foreground" data-unavailable={reason}>Data unavailable - {reason}</span>
}

/** One chart card: its title, basis badge, the series' bases and the chart (a bar click drills). */
function ChartBox({ chart, labels, onPick }: { chart: RfqCostChart; labels?: Labels; onPick: (chart: RfqCostChart, key: string) => void }) {
  const series = chart.type === 'bars' ? chart.series : []
  return (
    <section className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" aria-label={chart.title} data-rfq-chart={chart.key}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <h3 className="m-0 min-w-0 truncate text-[12.5px] font-semibold text-heading" title={plainText(chart.title)}>{plainText(chart.title)}</h3>
        {chartBases(chart.basis, series).map((b) => <BasisBadge key={b} basis={b} labels={labels} />)}
      </span>
      <Suspense fallback={<Skeleton className="h-[200px] w-full rounded-lg" />}>
        <RfqCostChartBox chart={chart} height={200} onPick={(key) => onPick(chart, key)} />
      </Suspense>
    </section>
  )
}

function PartRow({ part, labels }: { part: RfqCostPart; labels?: Labels }) {
  const href = safeThrough(`/cost?part=${encodeURIComponent(part.code)}`)
  return (
    <Link to={href} className={cn(ROW, 'text-foreground! no-underline')} data-rfq-part={part.code}
      title={`${VIEW_NAME.through}: ${part.code} in the Cost Estimator`}>
      <FileBox aria-hidden="true" className="size-3.5 flex-none text-primary" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[12.5px] font-semibold text-heading">{part.code} · {part.description}</span>
        <span className="truncate text-[11px] text-muted-foreground">
          {part.step_file ?? 'no STEP file'} · {part.material_grade} · {numText(part.qty_per_unit)} per unit · batch {numText(part.batch)}
          {part.ml?.machining_per_part != null && ` · ML machining ${inr(part.ml.low)} - ${inr(part.ml.high)} per part`}
        </span>
        {!!part.missing.length && part.batch_total == null && <Unavailable reason={part.missing.join(', ')} />}
      </span>
      {part.batch_total != null && (
        <span className="flex flex-none flex-col items-end">
          <span className="flex items-center gap-1 text-[12px] font-semibold text-heading">{inr(part.batch_total)}<BasisBadge basis="estimated" labels={labels} /></span>
          <span className="text-[10.5px] text-muted-foreground">{inr(part.per_part)} per part</span>
        </span>
      )}
      <ExternalLink aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
    </Link>
  )
}

function LineRow({ line, labels, onPick }: { line: RfqCostLine; labels?: Labels; onPick: () => void }) {
  const est = line.estimate
  return (
    <button type="button" className={ROW} onClick={onPick} data-rfq-line={line.line_no}>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[12.5px] font-semibold text-heading">Line {line.line_no} · {line.product_code} {line.description}</span>
        <span className="truncate text-[11px] text-muted-foreground">
          {numText(line.qty)} units · quoted {line.quoted_unit_price == null ? 'not quoted' : `${inr(line.quoted_unit_price)} per unit`}
        </span>
        {!est.ok && est.unavailable && <Unavailable reason={est.unavailable} />}
      </span>
      {est.ok && (
        <span className="flex flex-none flex-col items-end">
          <span className="flex items-center gap-1 text-[12px] font-semibold text-heading">{inr(est.total)}<BasisBadge basis="estimated" labels={labels} /></span>
          <span className="text-[10.5px] text-muted-foreground">{inr(est.per_unit)} per unit</span>
        </span>
      )}
      <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
    </button>
  )
}

/** The breadcrumb of the popup's level (each crumb is a drill up to it). */
function crumbs(start: LifecycleScope, view: View): { label: string; view: View }[] {
  const base: View = { scope: view.scope, status: '', rfq: '', line: null }
  const out: { label: string; view: View }[] = []
  if (view.scope.product && !start.product && !start.line) out.push({ label: 'All products', view: { ...base, scope: scopeWith(view.scope, {}) } })
  out.push({ label: view.scope.line ? `Order line ${view.scope.line}` : view.scope.product || 'All products', view: base })
  if (view.status) out.push({ label: view.status, view: { ...base, status: view.status } })
  if (view.rfq) out.push({ label: view.rfq, view: { ...base, status: view.status, rfq: view.rfq } })
  if (view.rfq && view.line != null) out.push({ label: `Line ${view.line}`, view })
  return out
}

export default function RfqCostPopup({ scope, labels, onClose, onStage }: RfqCostPopupProps) {
  const { navigate } = useRouter()
  const detailsState = useDetails() // 22-Dec: the sentences only with "Show details" (shared with the page's popups)
  const details = detailsState.shown
  const [view, setView] = useState<View>({ scope, status: '', rfq: '', line: null })
  const [reply, setReply] = useState<{ key: string; data: RfqCostReply } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const key = JSON.stringify(view)
  useEffect(() => {
    let gone = false
    setError('')
    rfqCostApi.rfqCost(view.scope, view)
      .then((data) => { if (!gone) setReply({ key, data }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The RFQ cost estimate cannot be read right now.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key holds the view
  }, [key, tries])
  const data = reply?.key === key ? reply.data : null
  const go = (next: Partial<View>) => setView((now) => ({ ...now, ...next }))
  const down = (scopeNext: LifecycleScope) => setView({ scope: scopeNext, status: '', rfq: '', line: null })

  function pick(chart: RfqCostChart, value: string) {
    if (chart.key === 'products') down(scopeWith(view.scope, { product: value }))
    else if (chart.key === 'status') go({ status: value, rfq: '', line: null })
    else if (chart.key === 'lines' || chart.key === 'share') go({ line: Number(value) })
    else if (chart.key === 'parts' || chart.key === 'part_heads') {
      const href = safeThrough(`/cost?part=${encodeURIComponent(value)}`)
      if (href) navigate(href)
    }
  }

  function up() {
    if (view.rfq && view.line != null) go({ line: null })
    else if (view.rfq) go({ rfq: '', line: null })
    else if (view.status) go({ status: '' })
    else if (data?.drill.up) down(scopeWith(view.scope, data.drill.up.params))
  }
  const canUp = !!(view.rfq || view.status || data?.drill.up)

  let list: ReactNode = null
  if (data?.level === 'scope') {
    list = (
      <div className="flex min-w-0 flex-col gap-1.5" data-rfq-list="">
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="RFQ result">
          {(['', ...RFQ_STATUSES] as string[]).map((s) => (
            <button key={s || 'all'} type="button" aria-pressed={view.status === s} data-status-filter={s || 'all'}
              onClick={() => go({ status: s, rfq: '', line: null })}
              className={cn('h-6 rounded-full border px-2 text-[11px] font-medium', view.status === s ? 'border-primary bg-primary text-primary-foreground' : 'border-border text-muted-foreground hover:bg-accent')}>
              {s || 'All results'}
            </button>
          ))}
        </div>
        {details && <p className={cn(NOTE, 'm-0')}>Newest RFQs - click one for its lines and STEP parts.</p>}
        {data.rfqs.map((r) => (
          <button key={r.rfq_no} type="button" className={ROW} onClick={() => go({ rfq: r.rfq_no, line: null })} data-rfq={r.rfq_no}>
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="flex min-w-0 items-center gap-1.5 text-[12.5px] font-semibold text-heading">
                <span className="truncate">{r.rfq_no}</span><StatusTag status={r.status} />
              </span>
              <span className="truncate text-[11px] text-muted-foreground">
                {dayOf(r.enquiry_date)} · {r.customer.name || r.customer.code || 'customer'} · {r.products.join(', ')} · {numText(r.qty)} units
              </span>
              {r.estimate == null && r.unavailable && <Unavailable reason={r.unavailable} />}
            </span>
            {r.estimate != null && (
              <span className="flex flex-none items-center gap-1 text-[12px] font-semibold text-heading">{inr(r.estimate)}<BasisBadge basis={r.basis} labels={labels} /></span>
            )}
            <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
          </button>
        ))}
        {!data.rfqs.length && <p className={cn(NOTE, 'm-0')}>No RFQ in this scope.</p>}
      </div>
    )
  } else if (data?.level === 'rfq' && data.rfq) {
    const r = data.rfq
    list = (
      <div className="flex min-w-0 flex-col gap-1.5" data-rfq-lines="">
        <p className="m-0 flex flex-wrap items-center gap-1.5 text-[12px] text-foreground">
          <StatusTag status={r.status} />{r.quote_no ? `Quote ${r.quote_no} (${dayOf(r.quote_date)})` : 'Not quoted'}
          {r.lost_reason ? ` · lost on ${r.lost_reason}` : ''} · {r.customer.name || r.customer.code || ''} · asked {dayOf(r.enquiry_date)}
        </p>
        {r.lines.map((ln) => <LineRow key={ln.line_no} line={ln} labels={labels} onPick={() => go({ line: ln.line_no })} />)}
      </div>
    )
  } else if (data?.level === 'rfq_line' && data.line) {
    const ln = data.line
    list = (
      <div className="flex min-w-0 flex-col gap-1.5" data-rfq-parts="">
        <p className={cn(NOTE, 'm-0')}>Line {ln.line_no}: {ln.product_code} {ln.description} · {numText(ln.qty)} units</p>
        {ln.estimate.parts.map((p) => <PartRow key={p.code} part={p} labels={labels} />)}
        {!ln.estimate.ok && ln.estimate.unavailable && <Unavailable reason={ln.estimate.unavailable} />}
      </div>
    )
  }

  return (
    <DetailsProvider value={detailsState}>
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[90] bg-overlay" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-rfq-cost-popup={data?.level ?? 'loading'}
          onKeyDown={(e) => e.stopPropagation()} // the stage popup's arrow keys stay there
          onClick={(e) => { e.stopPropagation(); if (e.target === e.currentTarget) onClose() }}
          className="ui-scope fixed inset-0 z-[91] flex items-center justify-center p-2 sm:p-4">
          <div className="relative grid h-[min(820px,100%)] w-[min(1320px,100%)] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground shadow-xl" data-rfq-cost-box="">
            <header className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-4 py-2.5">
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <AlertDialogPrimitive.Title className="m-0 text-[17px] leading-tight font-semibold text-heading">RFQ cost estimate from STEP files</AlertDialogPrimitive.Title>
                  <BasisBadge basis="estimated" labels={labels} />
                  {data?.model && <BasisBadge basis="predicted" labels={labels} />}
                </div>
                <nav aria-label="RFQ cost level">
                  <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[11.5px] text-muted-foreground" data-rfq-crumbs="">
                    {crumbs(scope, view).map((c, i, all) => (
                      <li key={`${i}-${c.label}`} className="flex items-center gap-1">
                        {i > 0 && <ChevronRight aria-hidden="true" className="size-3" />}
                        {i === all.length - 1
                          ? <span aria-current="location" className="font-semibold text-foreground">{c.label}</span>
                          : <button type="button" className="rounded hover:text-primary hover:underline" title={`${VIEW_NAME.up}: ${c.label}`} data-rfq-crumb=""
                            onClick={() => setView(c.view)}>{c.label}</button>}
                      </li>
                    ))}
                    {(view.scope.from || view.scope.to) && <li className="ml-1">· {view.scope.from || 'start'} to {view.scope.to || 'today'}</li>}
                  </ol>
                </nav>
              </div>
              <PopupDetailsToggle />
              <AlertDialogPrimitive.Cancel asChild>
                <button type="button" aria-label="Close the cost estimate" title="Close (Esc)"
                  className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                  <X aria-hidden="true" className="size-4" />
                </button>
              </AlertDialogPrimitive.Cancel>
            </header>

            {error ? (
              <div className="flex flex-col items-start gap-2 p-5 text-[13px] text-destructive" role="alert" data-rfq-error="">
                {error}
                <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
              </div>
            ) : !data ? (
              <div className="grid min-h-0 grid-cols-1 gap-3 p-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                <span className="sr-only" role="status">Costing the RFQs from the STEP files…</span>
                <div className="flex flex-col gap-3" aria-hidden="true"><Skeleton className="h-24 w-full rounded-lg" /><Skeleton className="h-64 w-full rounded-lg" /></div>
                <div className="flex flex-col gap-2" aria-hidden="true"><Skeleton className="h-16 w-full rounded-lg" /><Skeleton className="h-16 w-full rounded-lg" /></div>
              </div>
            ) : (
              <div className="grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]" data-rfq-body="">
                <div className="flex min-w-0 flex-col gap-3">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3" role="group" aria-label="Key figures">
                    {data.kpis.map((k) => <KpiTile key={k.key} kpi={k} labels={labels} />)}
                  </div>
                  <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                    {data.charts.map((c) => <ChartBox key={c.key} chart={c} labels={labels} onPick={pick} />)}
                  </div>
                  {!data.charts.length && (
                    <div className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-[13px] text-muted-foreground" data-rfq-no-chart="">
                      Data unavailable - no RFQ line here has a product with a STEP part.
                    </div>
                  )}
                </div>
                <div className="flex min-w-0 flex-col gap-3">
                  {list}
                  {details && !!data.unavailable.length && (
                    <section className="flex flex-col gap-1 rounded-lg border border-dashed border-border px-3 py-2" aria-label="Not estimated" data-rfq-unavailable="">
                      <span className="flex items-center gap-1.5"><span className={CAPTION}>Not estimated</span><BasisBadge basis="missing" labels={labels} /></span>
                      {data.unavailable.map((u) => (
                        <span key={`${u.reason}-${u.line_no ?? ''}`} className="text-[11.5px] text-foreground">
                          Data unavailable - {u.reason}: <b>{numText(u.lines)}</b> line{u.lines === 1 ? '' : 's'}
                          {u.product_code ? ` (${u.product_code})` : `, ${numText(u.products)} product${u.products === 1 ? '' : 's'}`}
                        </span>
                      ))}
                    </section>
                  )}
                  <section className="flex flex-col gap-1.5" aria-label={VIEW_NAME.across} data-rfq-across="">
                    <span className={CAPTION} title={VIEW_HINT.across}>{VIEW_NAME.across}</span>
                    {data.drill.across.map((a) => (
                      <button key={a.label} type="button" className={ROW} data-rfq-across-target={a.stage ?? a.params.product ?? ''}
                        onClick={() => (a.stage ? onStage(scopeWith(view.scope, a.params), a.stage) : down(scopeWith(view.scope, a.params)))}>
                        <ArrowLeftRight aria-hidden="true" className="size-3.5 flex-none text-primary" />
                        <span className="flex min-w-0 flex-1 flex-col">
                          <span className="truncate text-[12.5px] font-semibold text-heading">{a.label}</span>
                          {details && <span className="truncate text-[11px] text-muted-foreground">{plainText(a.sub)}</span>}
                        </span>
                        <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
                      </button>
                    ))}
                  </section>
                  <section className="flex flex-col gap-1.5" aria-label={VIEW_NAME.through} data-rfq-through="">
                    <span className={CAPTION} title={VIEW_HINT.through}>{VIEW_NAME.through}</span>
                    {data.drill.through.filter((t) => safeThrough(t.href)).map((t) => (
                      <Link key={t.href} to={safeThrough(t.href)} className={cn(ROW, 'text-foreground! no-underline')} data-rfq-through-link={t.page}>
                        <span className="min-w-0 flex-1 truncate text-[12.5px] font-semibold text-heading">{t.label}</span>
                        <ExternalLink aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
                      </Link>
                    ))}
                  </section>
                </div>
              </div>
            )}

            <footer className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-border px-4 py-2">
              <Button type="button" variant="outline" size="xs" disabled={!canUp} onClick={up} data-rfq-up="" title={VIEW_HINT.up}>
                <ArrowUpToLine aria-hidden="true" />{VIEW_NAME.up}
              </Button>
              {details && data?.model && (
                <span className="inline-flex min-w-0 items-center gap-1 text-[11.5px] text-muted-foreground" data-rfq-model="">
                  <Sparkles aria-hidden="true" className="size-3.5 flex-none text-info" />
                  <span className="truncate">{data.model.label}: trained {dayOf(data.model.trained_at) || 'unknown'}
                    {data.model.mae_inr_per_part != null && ` · held-out error ±${inr(data.model.mae_inr_per_part)} per part`}</span>
                </span>
              )}
              <span className="inline-flex min-w-0 flex-1 items-center gap-1.5 text-[11.5px] text-muted-foreground" data-rfq-notes="">
                <Database aria-hidden="true" className="size-3.5 flex-none" />
                {details && <span className="min-w-0 truncate" title={plainText((data?.notes ?? []).join(' '))}>{plainText(data?.notes?.[0])}</span>}
                {data?.as_of && <span className="flex-none">· Data as of {dayOf(data.as_of)}</span>}
              </span>
            </footer>
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
    </DetailsProvider>
  )
}
