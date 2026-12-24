// 19-Dec: the analysis popup of one lifecycle stage (a large dialog that fits the window - no long scroll on a desktop):
//   header  the stage name, its status, its basis badge, the scope as a breadcrumb (each crumb drills up to it),
//           the previous / next stage (also the Left / Right arrow keys) and Close (also Esc; the focus stays inside);
//   left    at most 3 KPI tiles and the ONE primary chart (its basis, its series' bases, a missing chart's fields);
//   right   the ML insight of this stage (run date, horizon, input basis, validation, Forecast vs Pattern), the customer
//           popups' buttons and, with "Show details", We have / We see / Next action, each with its basis. A stage with
//           none of these has no right column: the figures and the chart take the whole width;
//   footer  Zoom out (drill up), the source tables and the "data as of" date, "Ask AI about this".
// 23-Dec (owner: "remove this all, no need"): no tabs and no "KPIs and charts" box - the Details, Next stages and
// Go to page views are gone. "Ask AI" in the header shows the quick questions in the right column, "Back" returns.
// The drill up and the breadcrumb change the address (the page's onGo), so a reload and Back keep the context.
// The page assistant (robot) is drawn inside the dialog while it is open (usePageHelpHost), so it can be used here.
// 22-Dec (owner: numbers, not text): "Show details" in the header (one choice for every stage and the second dialogs,
// lifecycleDetails.tsx) shows the statements, ML headlines / run details, KPI sub lines and the source; the
// rule notes are never drawn (the page assistant still gets them); one badge per basis in the chart title row.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { ArrowLeft, ArrowUpToLine, Bot, ChevronLeft, ChevronRight, Database, Sparkles, X } from 'lucide-react'
import { type KeyboardEvent, type ReactNode, Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { lifecycleApi } from '../lifecycleApi'
import type {
  LifecycleBasis, LifecycleChart, LifecycleDrillReply, LifecycleMl, LifecycleNode, LifecycleStageKey, LifecycleStageReply,
  LifecycleStatement,
} from '../lifecycleTypes'
import { usePageHelpHost } from '../pageHelp'
import { askAbout } from '../pageHelpClick'
import { FallbackNote } from './LifecycleFallback'
import { BasisBadge, CAPTION, KpiTile, MissingNote, NOTE, StatusChip, chartBases } from './LifecycleParts'
import { CustomerMlLaunch } from './LifecycleCustomerMl'
import { Details, PopupDetailsToggle, useDetails } from './lifecycleDetails'
import {
  LEVEL_LABEL, type LifecycleScope, STAGE_KEYS, STAGE_TITLE, VIEW_HINT, VIEW_NAME, dayOf, kpiText, plainText, scopeWith,
} from './lifecycleData'

const LifecycleChartBox = lazy(() => import('../charts/LifecycleChart'))
const RfqCostPopup = lazy(() => import('./RfqCostPopup')) // 22-Dec: the RFQ stage's cost estimate from STEP files

type Labels = Partial<Record<LifecycleBasis, string>>

/** The quick questions of "Ask AI" when the server sends none. */
export const DEFAULT_ACTIONS = ['Explain this KPI', 'Why did this value change?', 'What should we check next?']

const ML_KIND: Record<LifecycleMl['kind'], string> = {
  forecast: 'Forecast', classification: 'Prediction', estimate: 'Estimate', pattern: 'Pattern', anomaly: 'Pattern - investigate',
}

export interface StagePopupProps {
  stageKey: LifecycleStageKey
  scope: LifecycleScope
  product?: { code: string; name: string } | null // 23-Dec: the pump shown, named in the header
  node: LifecycleNode | null // the main screen's node (the header while the stage loads)
  reply: LifecycleStageReply | null
  error: string
  labels?: Labels
  onRetry: () => void
  onClose: () => void
  onGo: (scope: LifecycleScope, stage: LifecycleStageKey | '') => void
  onAsk: (question: string | null) => void
}

// ------------------------------------------------------------------------------------------------ the parts

// 22-Dec (owner: numbers, not text): the KPI tiles, numbers and charts are shown; every sentence (the statements, the ML
// headlines and run details, notes, sources) only with "Show details" (lifecycleDetails.tsx).

export function Statement({ label, statement, labels }: { label: string; statement: LifecycleStatement | undefined; labels?: Labels }) {
  if (!statement) return null
  const ids = statement.record_ids ?? []
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" data-statement={label}>
      <span className="flex items-center gap-1.5"><span className={CAPTION}>{label}</span><BasisBadge basis={statement.basis} labels={labels} /></span>
      <p className="m-0 line-clamp-3 text-[12.5px] leading-snug text-foreground" title={plainText(statement.text)}>{plainText(statement.text)}</p>
      {!!ids.length && (
        <span className="truncate text-[10.5px] text-muted-foreground" title={ids.join(', ')} data-record-ids={ids.join('|')}>
          Records: {ids.slice(0, 4).join(', ')}{ids.length > 4 ? ` +${ids.length - 4}` : ''}
        </span>
      )}
    </div>
  )
}

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1 text-[11px] text-muted-foreground">
      {label}: <span className="min-w-0 truncate font-medium text-foreground">{children}</span>
    </span>
  )
}

/** An ML block: its title, kind, basis and numbers; 22-Dec: the headline, the run details and the caution only with
 *  "Show details". */
export function MlBlock({ ml, labels }: { ml: LifecycleMl; labels?: Labels }) {
  const { shown } = useDetails()
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-info/30 bg-info-soft/40 px-3 py-2" data-ml={ml.key} data-ml-kind={ml.kind}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <Sparkles aria-hidden="true" className="size-3.5 text-info" />
        <span className="min-w-0 truncate text-[12.5px] font-semibold text-heading">{plainText(ml.title)}</span>
        <span className="rounded-full border border-info/40 px-1.5 text-[10.5px] font-semibold text-info" data-ml-label="">{ML_KIND[ml.kind] ?? ml.kind}</span>
        <BasisBadge basis={ml.basis} labels={labels} className="ml-auto" />
      </span>
      {!!ml.values?.length && (
        <span className="flex min-w-0 flex-wrap gap-x-3 gap-y-0.5">
          {ml.values.slice(0, 3).map((v) => (
            <span key={v.key} className="inline-flex min-w-0 items-center gap-1 text-[11.5px]"
              {...askAbout({ name: `${plainText(ml.title)}, ${plainText(v.label)}`, value: kpiText(v) })}>
              <span className="text-muted-foreground">{plainText(v.label)}</span><b className="font-semibold text-heading">{kpiText(v)}</b>
              <BasisBadge basis={v.basis} labels={labels} />
            </span>
          ))}
        </span>
      )}
      {shown && (
        <>
          {ml.headline && <p className="m-0 line-clamp-2 text-[12px] leading-snug text-foreground" title={plainText(ml.headline)} data-ml-headline="">{plainText(ml.headline)}</p>}
          <span className="flex min-w-0 flex-wrap gap-x-3 gap-y-0.5" data-ml-meta="">
            <Meta label="Model">{ml.supervised ? 'supervised' : 'unsupervised'}</Meta>
            <Meta label="Model run">{dayOf(ml.run_at) || 'not run'}</Meta>
            <Meta label="Horizon">{ml.horizon || 'none'}</Meta>
            <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">Input: <BasisBadge basis={ml.input_basis} labels={labels} /></span>
            <Meta label="Validation">{ml.validation ? `${ml.validation.label} ${ml.validation.text}` : 'none available'}</Meta>
          </span>
          {ml.caution && <p className="m-0 line-clamp-2 text-[11px] leading-snug text-muted-foreground italic" data-ml-caution="">{plainText(ml.caution)}</p>}
          <MissingNote missing={ml.missing} />
        </>
      )}
    </div>
  )
}

/** The chart with plain series names (no "(simulated)" in its legend - the badges say it). */
export function plainChart(chart: LifecycleChart): LifecycleChart {
  if (chart.type !== 'bars' && chart.type !== 'trend') return { ...chart, title: plainText(chart.title) }
  const series = chart.series.map((s) => ({ ...s, name: plainText(s.name) || s.name }))
  if (chart.type === 'trend') return { ...chart, title: plainText(chart.title), series, band: chart.band ? { ...chart.band, name: plainText(chart.band.name) || chart.band.name } : null }
  return { ...chart, title: plainText(chart.title), series }
}

function ChartCard({ chart: raw, labels }: { chart: LifecycleChart; labels?: Labels }) {
  const chart = useMemo(() => plainChart(raw), [raw])
  const series = chart.type === 'bars' || chart.type === 'trend' ? chart.series : []
  return (
    <section aria-label="Primary chart" className="flex min-h-0 min-w-0 flex-1 flex-col gap-1.5 rounded-lg border border-border px-3 py-2" data-primary-chart={chart.type}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <h3 className="m-0 min-w-0 truncate text-[13px] font-semibold text-heading">{plainText(chart.title)}</h3>
        {chartBases(chart.basis, series).map((b) => <BasisBadge key={b} basis={b} labels={labels} />)}
      </span>
      {chart.type === 'missing' ? (
        <div className="flex min-h-[120px] flex-1 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-border bg-muted/30 px-4 text-center" data-chart-missing="">
          <span className="text-[14px] font-semibold text-muted-foreground">No verified data</span>
          <MissingNote missing={chart.missing} className="max-w-[460px]" />
        </div>
      ) : (
        <div className="min-h-[160px] flex-1">
          <Suspense fallback={<Skeleton className="h-full min-h-[160px] w-full rounded-lg" />}>
            <LifecycleChartBox chart={chart} />
          </Suspense>
        </div>
      )}
      {/* 22-Dec: the stage's rule notes are not shown (the page assistant still gets them) */}
      <ChartFacts chart={chart} labels={labels} />
    </section>
  )
}

/** The numbers written beside a chart: a funnel's losses, a composition's totals and what it still misses. */
export function ChartFacts({ chart, labels }: { chart: LifecycleChart; labels?: Labels }) {
  return (
    <>
      {chart.type === 'funnel' && !!chart.losses.length && (
        <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground" data-chart-losses="">
          {chart.losses.map((l) => (
            <span key={`${l.after}-${l.label}`} className="inline-flex items-center gap-1"
              {...askAbout({ name: plainText(l.label), value: l.value == null ? '' : l.value.toLocaleString('en-IN') })}>
              {l.label}: <b className="font-semibold text-destructive">{kpiText({ value: l.value, text: l.value == null ? '' : l.value.toLocaleString('en-IN'), basis: l.basis })}</b>
              <BasisBadge basis={l.basis} labels={labels} />
            </span>
          ))}
        </span>
      )}
      {chart.type === 'composition' && (
        <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground" data-chart-totals="">
          <span {...askAbout({ name: 'Total cost', value: chart.total == null ? '' : `INR ${chart.total.toLocaleString('en-IN')}` })}>Total cost: <b className="font-semibold text-foreground">{chart.total == null ? 'No verified data' : `INR ${chart.total.toLocaleString('en-IN')}`}</b></span>
          <span {...askAbout({ name: 'Quoted price', value: chart.price == null ? '' : `INR ${chart.price.toLocaleString('en-IN')}` })}>Quoted price: <b className="font-semibold text-foreground">{chart.price == null ? 'No verified data' : `INR ${chart.price.toLocaleString('en-IN')}`}</b></span>
          <span {...askAbout({ name: 'Margin', value: chart.margin_pct == null ? '' : `${chart.margin_pct.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %` })}>Margin: <b className="font-semibold text-foreground">{chart.margin_pct == null ? 'No verified data' : `${chart.margin_pct.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %`}</b></span>
          {/* 19-Dec (from the removed Analytics cost card): the planned cost of the same orders, actual against it */}
          {chart.plan_total !== undefined && (
            <span data-chart-plan="">Planned cost: <b className="font-semibold text-foreground">{chart.plan_total == null ? 'No verified data' : `INR ${chart.plan_total.toLocaleString('en-IN')}`}</b>
              {chart.vs_plan_pct != null && ` (${chart.vs_plan_pct > 0 ? '+' : ''}${chart.vs_plan_pct.toLocaleString('en-IN', { maximumFractionDigits: 1 })} % vs plan)`}
            </span>
          )}
        </span>
      )}
      {/* 22-Dec: what the composition still misses - a short note under the chart, never instead of it */}
      {chart.type === 'composition' && chart.missing && <Details><MissingNote missing={chart.missing} className="line-clamp-2" /></Details>}
    </>
  )
}

const ROW = 'flex w-full min-w-0 items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

/** The breadcrumb of the scope (each crumb a "Zoom out" - drill up - to it). */
export function crumbs(scope: LifecycleScope): { label: string; scope: LifecycleScope }[] {
  const keep = (params: Partial<LifecycleScope>) => scopeWith(scope, params)
  const out = [{ label: LEVEL_LABEL.all, scope: keep({}) }]
  const product = scope.product
  if (product) out.push({ label: product, scope: keep({ product }) })
  const order = { product, line: scope.line, so: scope.so, fy: scope.fy }
  if (scope.line || scope.so) out.push({ label: scope.line ? `Order line ${scope.line}` : `SO ${scope.so}${scope.fy ? ` · FY ${scope.fy}` : ''}`, scope: keep(order) })
  if (scope.order_no) out.push({ label: scope.order_no, scope: keep({ ...order, order_no: scope.order_no }) })
  if (scope.serial) out.push({ label: `Serial ${scope.serial}`, scope: keep({ ...order, order_no: scope.order_no, serial: scope.serial }) })
  if (scope.lot) out.push({ label: `Lot ${scope.lot}`, scope: keep({ ...order, order_no: scope.order_no, serial: scope.serial, lot: scope.lot }) })
  return out
}

type DrillUp = NonNullable<LifecycleDrillReply['drill']>['up']

/** Where "Zoom out" goes: the stage reply's target, or below the customer order the drill endpoint's (the stage reply
 *  stops at the order). */
function useDrillUp(stageKey: LifecycleStageKey, scope: LifecycleScope, reply: LifecycleStageReply | null) {
  const deep = !!(scope.order_no || scope.serial || scope.lot)
  const key = `${stageKey}|${JSON.stringify(scope)}`
  const [own, setOwn] = useState<{ key: string; up: DrillUp | null }>({ key: '', up: null })
  useEffect(() => {
    if (!deep) return
    let gone = false
    lifecycleApi.drill(stageKey, 'up', scope)
      .then((r) => { if (!gone) setOwn({ key, up: r.drill?.up ?? null }) })
      .catch(() => {}) // the stage reply's target stays; the breadcrumb always works
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key holds the stage and the scope
  }, [key, deep])
  return own.key === key ? own.up : reply?.drill?.up ?? null
}

/** The quick questions for the page assistant (the header's "Ask AI"). */
function AskPanel({ actions, onAsk }: { actions: string[]; onAsk: (question: string) => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5" data-ask-panel="">
      <Details><p className={cn(NOTE, 'm-0')}>The assistant gets this stage's KPIs, chart values, basis labels and record ids, and says when the data cannot answer.</p></Details>
      {actions.map((q) => (
        <button key={q} type="button" className={ROW} onClick={() => onAsk(q)} data-ask-action="">
          <Bot aria-hidden="true" className="size-3.5 flex-none text-primary" />
          <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-heading">{q}</span>
        </button>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the popup

export default function LifecycleStagePopup(props: StagePopupProps) {
  const { stageKey, scope, product, node, reply, error, labels, onRetry, onClose, onGo, onAsk } = props
  const host = useRef<HTMLDivElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  usePageHelpHost(host, true) // the robot stays usable over the dialog
  const askButton = useRef<HTMLButtonElement>(null)
  const backButton = useRef<HTMLButtonElement>(null)
  const [ask, setAsk] = useState(false) // 23-Dec: the quick questions instead of the stage's insights
  useEffect(() => setAsk(false), [stageKey])
  useEffect(() => { if (ask) backButton.current?.focus() }, [ask])
  const closeAsk = () => { setAsk(false); askButton.current?.focus() }
  const [costOpen, setCostOpen] = useState(false) // 22-Dec: the RFQ cost estimate popup (RFQ stage only)
  useEffect(() => setCostOpen(false), [stageKey])

  const up = useDrillUp(stageKey, scope, reply)
  const { shown: details } = useDetails() // 22-Dec: one choice for every stage (Next / Previous keep it)

  const index = STAGE_KEYS.indexOf(stageKey)
  const prev = index > 0 ? STAGE_KEYS[index - 1] : null
  const next = index < STAGE_KEYS.length - 1 ? STAGE_KEYS[index + 1] : null
  const goStage = (key: LifecycleStageKey | null) => { if (key) onGo(scope, key) }

  function onKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    const target = event.target as HTMLElement
    if (target.closest('input, textarea, select, [data-page-help], [data-lifecycle-chart]')) return
    event.preventDefault()
    goStage(event.key === 'ArrowLeft' ? prev : next)
  }

  const head = reply?.stage ?? null
  const title = head?.title ?? node?.title ?? STAGE_TITLE[stageKey]
  const status = head?.status ?? node?.status ?? 'no_data'
  const badge: LifecycleBasis = head?.badge ?? node?.kpi.basis ?? 'missing'
  const ready = !!reply && reply.ready !== false && !!reply.stage
  const actions = reply?.ai_context?.actions?.length ? reply.ai_context.actions : DEFAULT_ACTIONS
  const source = reply?.source ?? null
  const asOf = dayOf(source?.as_of ?? reply?.as_of)

  const upName = up ? `${VIEW_NAME.up}: ${up.label}` : VIEW_NAME.up

  // the right column: only what this stage has (nothing -> no column)
  const ml = (reply?.ml ?? []).slice(0, 2)
  const statements = details ? reply?.statements : null
  const hasSide = ask || !!ml.length || !!(statements?.have || statements?.see || statements?.next)

  return (
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[80] bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <AlertDialogPrimitive.Content ref={host} role="dialog" aria-describedby={undefined} data-lifecycle-popup={stageKey}
          onOpenAutoFocus={(e) => { e.preventDefault(); closeButton.current?.focus() }}
          onEscapeKeyDown={(e) => { if ((e.target as HTMLElement | null)?.closest?.('[data-page-help-panel]')) e.preventDefault() }}
          onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
          onKeyDown={onKeys}
          className="ui-scope fixed inset-0 z-[81] flex items-center justify-center p-2 sm:p-4">
          <div className={cn(
            'relative grid h-[min(760px,100%)] w-[min(1240px,100%)] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground',
            'shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)] motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95')}
            data-popup-box="">
            <header className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-4 py-2.5">
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <AlertDialogPrimitive.Title className="m-0 text-[17px] leading-tight font-semibold text-heading">{title}</AlertDialogPrimitive.Title>
                  <StatusChip status={status} />
                  <BasisBadge basis={badge} labels={labels} />
                  {(head?.bases ?? []).filter((b) => b !== badge).map((b) => <BasisBadge key={b} basis={b} labels={labels} className="opacity-80" />)}
                  {details && head?.status_text && <span className="min-w-0 truncate text-[12px] text-muted-foreground" data-status-text="">{plainText(head.status_text)}</span>}
                </div>
                {product && (
                  <span className="min-w-0 truncate text-[13px] font-medium text-foreground" data-popup-product={product.code}>
                    {product.name} <span className="text-[11.5px] font-normal text-muted-foreground">{product.code}</span>
                  </span>
                )}
                <FallbackNote fallback={reply ? reply.fallback : node?.fallback} compact={!details} className="text-[12px]" />
                <nav aria-label="Scope" className="min-w-0">
                  <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[11.5px] text-muted-foreground" data-scope-crumbs="">
                    {crumbs(scope).map((c, i, all) => (
                      <li key={c.label} className="flex items-center gap-1">
                        {i > 0 && <ChevronRight aria-hidden="true" className="size-3" />}
                        {i === all.length - 1
                          ? <span aria-current="location" className="font-semibold text-foreground">{c.label}</span>
                          : <button type="button" className="rounded hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                            title={`${VIEW_NAME.up}: ${c.label}. ${VIEW_HINT.up}`} aria-description={`${VIEW_NAME.up}. ${VIEW_HINT.up}`} data-zoom-out=""
                            onClick={() => onGo(c.scope, stageKey)}>{c.label}</button>}
                      </li>
                    ))}
                    {(scope.from || scope.to) && <li className="ml-1">· {scope.from || 'start'} to {scope.to || asOf || 'today'}</li>}
                  </ol>
                </nav>
              </div>
              <div className="flex flex-none items-center gap-1">
                <PopupDetailsToggle />
                <Button ref={askButton} type="button" variant="outline" size="xs" className="mr-1" disabled={!ready || !!error} aria-expanded={ask}
                  title={VIEW_HINT.ask} aria-description={VIEW_HINT.ask} onClick={() => (ask ? closeAsk() : setAsk(true))} data-ask-open="">
                  <Bot aria-hidden="true" />{VIEW_NAME.ask}
                </Button>
                <Button type="button" variant="ghost" size="xs" disabled={!prev} onClick={() => goStage(prev)} aria-label={prev ? `Previous stage: ${STAGE_TITLE[prev]}` : 'Previous stage'}>
                  <ChevronLeft aria-hidden="true" />{prev ? STAGE_TITLE[prev] : ''}
                </Button>
                <Button type="button" variant="ghost" size="xs" disabled={!next} onClick={() => goStage(next)} aria-label={next ? `Next stage: ${STAGE_TITLE[next]}` : 'Next stage'}>
                  {next ? STAGE_TITLE[next] : ''}<ChevronRight aria-hidden="true" />
                </Button>
                <AlertDialogPrimitive.Cancel asChild>
                  <button ref={closeButton} type="button" aria-label="Close" title="Close (Esc)"
                    className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                    <X aria-hidden="true" className="size-4" />
                  </button>
                </AlertDialogPrimitive.Cancel>
              </div>
            </header>

            {error ? (
              <div className="flex flex-col items-start gap-2 p-5 text-[13px] text-destructive" role="alert" data-popup-error="">
                {error}
                <Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>
              </div>
            ) : !ready ? (
              <div className="grid min-h-0 grid-cols-1 gap-4 p-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
                <span className="sr-only" role="status">Loading the stage…</span>
                <div className="flex flex-col gap-3" aria-hidden="true"><Skeleton className="h-20 w-full rounded-lg" /><Skeleton className="h-64 w-full rounded-lg" /></div>
                <div className="flex flex-col gap-2" aria-hidden="true"><Skeleton className="h-16 w-full rounded-lg" /><Skeleton className="h-16 w-full rounded-lg" /><Skeleton className="h-16 w-full rounded-lg" /></div>
              </div>
            ) : (
              <div className={cn('grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:overflow-hidden', hasSide && 'lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]')}
                data-popup-body={hasSide ? 'two' : 'one'}>
                <div className="flex min-h-0 min-w-0 flex-col gap-3">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3" role="group" aria-label="Key figures">
                    {reply!.kpis.slice(0, 3).map((k) => <KpiTile key={k.key} kpi={k} labels={labels} />)}
                  </div>
                  {stageKey === 'rfq' && (
                    <button type="button" onClick={() => setCostOpen(true)} data-rfq-cost-open=""
                      className="flex w-full min-w-0 items-center gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3 py-2 text-left transition-colors hover:bg-primary/10 focus-visible:outline-2 focus-visible:outline-ring">
                      <Sparkles aria-hidden="true" className="size-4 flex-none text-primary" />
                      <span className="min-w-0 flex-1 truncate text-[13px] font-semibold text-heading">Cost estimate of these RFQs from STEP files</span>
                      <BasisBadge basis="estimated" labels={labels} />
                      <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
                    </button>
                  )}
                  <ChartCard chart={reply!.chart} labels={labels} />
                </div>
                {hasSide && (
                  <div className="flex min-h-0 min-w-0 flex-col gap-2 overflow-y-auto pr-0.5" data-popup-side={ask ? 'ask' : 'insights'}>
                    {ask ? (
                      <>
                        <Button ref={backButton} type="button" variant="ghost" size="xs" className="self-start" onClick={closeAsk} data-ask-back="">
                          <ArrowLeft aria-hidden="true" />Back
                        </Button>
                        <AskPanel actions={actions} onAsk={onAsk} />
                      </>
                    ) : (
                      <>
                        <Statement label="We have" statement={statements?.have} labels={labels} />
                        <Statement label="We see" statement={statements?.see} labels={labels} />
                        <Statement label="Next action" statement={statements?.next} labels={labels} />
                        {ml.map((m) => <MlBlock key={m.key} ml={m} labels={labels} />)}
                        {/* 22-Dec: the customer ML popups (segments, future buyers, buy-together offers) - LifecycleCustomerMl.tsx */}
                        <CustomerMlLaunch ml={ml} scope={scope} labels={labels} />
                      </>
                    )}
                  </div>
                )}
              </div>
            )}

            <footer className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-border px-4 py-2">
              <Button type="button" variant="outline" size="xs" disabled={!up} data-drill-up=""
                aria-label={upName} aria-description={VIEW_HINT.up} title={VIEW_HINT.up}
                onClick={() => up && onGo(scopeWith(scope, up.params), (up.params.stage as LifecycleStageKey) || stageKey)}>
                <ArrowUpToLine aria-hidden="true" />{upName}
              </Button>
              <span className="inline-flex min-w-0 flex-1 items-center gap-1.5 text-[11.5px] text-muted-foreground" data-source="">
                <Database aria-hidden="true" className="size-3.5 flex-none" />
                {details && (
                  <span className="min-w-0 truncate" title={(source?.tables ?? []).join(', ')} data-source-tables="">
                    Source: {source?.tables?.length ? source.tables.join(', ') : 'not given'} ·
                  </span>
                )}
                <span className="flex-none" data-as-of={asOf}>Data as of {asOf || 'unknown'}</span>
              </span>
              <Button type="button" size="xs" onClick={() => onAsk(null)} data-ask-ai="">
                <Bot aria-hidden="true" />Ask AI about this
              </Button>
            </footer>
          </div>
          {stageKey === 'rfq' && costOpen && (
            <Suspense fallback={null}>
              <RfqCostPopup scope={scope} labels={labels} onClose={() => setCostOpen(false)}
                onStage={(next, nextStage) => { setCostOpen(false); onGo(next, nextStage) }} />
            </Suspense>
          )}
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}
