// 19-Dec: the analysis popup of one lifecycle stage (a large dialog that fits the window - no long scroll on a desktop):
//   header  the stage name, its status, its basis badge, the scope as a breadcrumb (each crumb drills up to it),
//           the previous / next stage (also the Left / Right arrow keys) and Close (also Esc; the focus stays inside);
//   left    at most 3 KPI tiles and the ONE primary chart (its basis, its series' bases, a missing chart's fields);
//   right   focused tabs instead of long text: Overview (We have / We see / Next action, each with its basis, and the ML
//           insight of this stage: run date, horizon, input basis, validation, Forecast vs Pattern) | Details (drill down) |
//           Next stages (drill across: the other stages with the same product / order) | Go to page (drill through,
//           existing pages only) | Ask AI; under the tabs one muted line says what the open tab does;
//   footer  Zoom out (drill up), the source tables and the "data as of" date, "Ask AI about this".
// 21-Dec owner decision ("Set B"): the business names and one-line descriptions are VIEW_NAME / VIEW_HINT
// (lifecycleData.ts) - each tab / the footer button has the description as its tooltip (title) and aria-description.
// The code keys stay the drill directions of the API (down | up | across | through).
// Every drill changes the address (the page's onGo), so a reload and Back keep the context.
// The page assistant (robot) is drawn inside the dialog while it is open (usePageHelpHost), so it can be used here.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import {
  ArrowDownToLine, ArrowLeftRight, ArrowUpToLine, Bot, ChevronLeft, ChevronRight, Database, ExternalLink, Sparkles, X,
} from 'lucide-react'
import { type KeyboardEvent, type ReactNode, Suspense, lazy, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { lifecycleApi } from '../lifecycleApi'
import type {
  LifecycleBasis, LifecycleChart, LifecycleDrill, LifecycleMl, LifecycleNode, LifecycleStageKey, LifecycleStageReply,
  LifecycleStatement, LifecycleTarget,
} from '../lifecycleTypes'
import { usePageHelpHost } from '../pageHelp'
import { Link } from '../router'
import { FallbackNote } from './LifecycleFallback'
import { BasisBadge, CAPTION, KpiTile, MissingNote, NOTE, StatusChip } from './LifecycleParts'
import { CustomerMlLaunch } from './LifecycleCustomerMl'
import { InsightLaunch } from './LifecycleInsightLaunch'
import {
  LEVEL_LABEL, type LifecycleScope, STAGE_KEYS, STAGE_TITLE, VIEW_HINT, VIEW_NAME, dayOf, kpiText, levelOf, safeThrough,
  scopeKeep, scopeWith,
} from './lifecycleData'

const LifecycleChartBox = lazy(() => import('../charts/LifecycleChart'))
const RfqCostPopup = lazy(() => import('./RfqCostPopup')) // 22-Dec: the RFQ stage's cost estimate from STEP files

type Labels = Partial<Record<LifecycleBasis, string>>
export type PopupTab = 'analysis' | 'down' | 'across' | 'through' | 'ask'

/** The quick questions of "Ask AI" when the server sends none. */
export const DEFAULT_ACTIONS = ['Explain this KPI', 'Why did this value change?', 'What should we check next?']

const ML_KIND: Record<LifecycleMl['kind'], string> = {
  forecast: 'Forecast', classification: 'Prediction', estimate: 'Estimate', pattern: 'Pattern', anomaly: 'Pattern - investigate',
}

export interface StagePopupProps {
  stageKey: LifecycleStageKey
  scope: LifecycleScope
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

function Statement({ label, statement, labels }: { label: string; statement: LifecycleStatement | undefined; labels?: Labels }) {
  if (!statement) return null
  const ids = statement.record_ids ?? []
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" data-statement={label}>
      <span className="flex items-center gap-1.5"><span className={CAPTION}>{label}</span><BasisBadge basis={statement.basis} labels={labels} /></span>
      <p className="m-0 line-clamp-3 text-[12.5px] leading-snug text-foreground" title={statement.text}>{statement.text}</p>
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

function MlBlock({ ml, labels }: { ml: LifecycleMl; labels?: Labels }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-info/30 bg-info-soft/40 px-3 py-2" data-ml={ml.key} data-ml-kind={ml.kind}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <Sparkles aria-hidden="true" className="size-3.5 text-info" />
        <span className="min-w-0 truncate text-[12.5px] font-semibold text-heading">{ml.title}</span>
        <span className="rounded-full border border-info/40 px-1.5 text-[10.5px] font-semibold text-info" data-ml-label="">{ML_KIND[ml.kind] ?? ml.kind}</span>
        <span className="text-[10.5px] text-muted-foreground">{ml.supervised ? 'supervised' : 'unsupervised'}</span>
        <BasisBadge basis={ml.basis} labels={labels} className="ml-auto" />
      </span>
      {ml.headline && <p className="m-0 line-clamp-2 text-[12px] leading-snug text-foreground" title={ml.headline}>{ml.headline}</p>}
      <span className="flex min-w-0 flex-wrap gap-x-3 gap-y-0.5" data-ml-meta="">
        <Meta label="Model run">{dayOf(ml.run_at) || 'not run'}</Meta>
        <Meta label="Horizon">{ml.horizon || 'none'}</Meta>
        <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">Input: <BasisBadge basis={ml.input_basis} labels={labels} /></span>
        <Meta label="Validation">{ml.validation ? `${ml.validation.label} ${ml.validation.text}` : 'none available'}</Meta>
      </span>
      {!!ml.values?.length && (
        <span className="flex min-w-0 flex-wrap gap-x-3 gap-y-0.5">
          {ml.values.slice(0, 3).map((v) => (
            <span key={v.key} className="inline-flex min-w-0 items-center gap-1 text-[11.5px]">
              <span className="text-muted-foreground">{v.label}</span><b className="font-semibold text-heading">{kpiText(v)}</b>
              <BasisBadge basis={v.basis} labels={labels} />
            </span>
          ))}
        </span>
      )}
      {ml.caution && <p className="m-0 line-clamp-2 text-[11px] leading-snug text-muted-foreground italic" data-ml-caution="">{ml.caution}</p>}
      <MissingNote missing={ml.missing} />
    </div>
  )
}

function ChartCard({ chart, notes, labels }: { chart: LifecycleChart; notes: string[]; labels?: Labels }) {
  const series = chart.type === 'bars' || chart.type === 'trend' ? chart.series : []
  return (
    <section aria-label="Primary chart" className="flex min-h-0 min-w-0 flex-1 flex-col gap-1.5 rounded-lg border border-border px-3 py-2" data-primary-chart={chart.type}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <h3 className="m-0 min-w-0 truncate text-[13px] font-semibold text-heading">{chart.title}</h3>
        <BasisBadge basis={chart.basis} labels={labels} />
        {series.length > 1 && series.map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground" data-series-basis={s.basis}>
            {s.name}<BasisBadge basis={s.basis} labels={labels} />
          </span>
        ))}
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
      {chart.type === 'funnel' && !!chart.losses.length && (
        <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground" data-chart-losses="">
          {chart.losses.map((l) => (
            <span key={`${l.after}-${l.label}`} className="inline-flex items-center gap-1">
              {l.label}: <b className="font-semibold text-destructive">{kpiText({ value: l.value, text: l.value == null ? '' : l.value.toLocaleString('en-IN'), basis: l.basis })}</b>
              <BasisBadge basis={l.basis} labels={labels} />
            </span>
          ))}
        </span>
      )}
      {chart.type === 'composition' && (
        <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground" data-chart-totals="">
          <span>Total cost: <b className="font-semibold text-foreground">{chart.total == null ? 'No verified data' : `INR ${chart.total.toLocaleString('en-IN')}`}</b></span>
          <span>Quoted price: <b className="font-semibold text-foreground">{chart.price == null ? 'No verified data' : `INR ${chart.price.toLocaleString('en-IN')}`}</b></span>
          <span>Margin: <b className="font-semibold text-foreground">{chart.margin_pct == null ? 'No verified data' : `${chart.margin_pct.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %`}</b></span>
          {/* 19-Dec (from the removed Analytics cost card): the planned cost of the same orders, actual against it */}
          {chart.plan_total !== undefined && (
            <span data-chart-plan="">Planned cost: <b className="font-semibold text-foreground">{chart.plan_total == null ? 'No verified data' : `INR ${chart.plan_total.toLocaleString('en-IN')}`}</b>
              {chart.vs_plan_pct != null && ` (${chart.vs_plan_pct > 0 ? '+' : ''}${chart.vs_plan_pct.toLocaleString('en-IN', { maximumFractionDigits: 1 })} % vs plan)`}
            </span>
          )}
        </span>
      )}
      {/* 22-Dec: what the composition still misses - a short note under the chart, never instead of it */}
      {chart.type === 'composition' && chart.missing && <MissingNote missing={chart.missing} className="line-clamp-2" />}
      {!!notes.length && (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="Rules" data-stage-notes="">
          {notes.slice(0, 3).map((n) => <li key={n} className={cn(NOTE, 'line-clamp-1')} title={n}>{n}</li>)}
        </ul>
      )}
    </section>
  )
}

const ROW = 'flex w-full min-w-0 items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

function TargetButton({ target, onPick, labels }: { target: LifecycleTarget; onPick: () => void; labels?: Labels }) {
  return (
    <button type="button" className={ROW} onClick={onPick} data-drill-target={target.record_id ?? target.label}>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[12.5px] font-semibold text-heading">{target.label}</span>
        {target.sub && <span className="truncate text-[11px] text-muted-foreground">{target.sub}</span>}
      </span>
      {target.kpi && (
        <span className="flex flex-none items-center gap-1 text-[12px] font-semibold text-heading">
          {kpiText(target.kpi)}<BasisBadge basis={target.kpi.basis} labels={labels} />
        </span>
      )}
      <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
    </button>
  )
}

/** The breadcrumb of the scope (each crumb a "Zoom out" - drill up - to it). */
function crumbs(scope: LifecycleScope): { label: string; scope: LifecycleScope }[] {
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

// ------------------------------------------------------------------------------------------------ the popup

export default function LifecycleStagePopup(props: StagePopupProps) {
  const { stageKey, scope, node, reply, error, labels, onRetry, onClose, onGo, onAsk } = props
  const host = useRef<HTMLDivElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  usePageHelpHost(host, true) // the robot stays usable over the dialog
  const [tab, setTab] = useState<PopupTab>('analysis')
  useEffect(() => setTab('analysis'), [stageKey])
  const [costOpen, setCostOpen] = useState(false) // 22-Dec: the RFQ cost estimate popup (RFQ stage only)
  useEffect(() => setCostOpen(false), [stageKey])

  // below the customer order the drill endpoint has the levels (the stage reply stops at the order)
  const deep = !!(scope.order_no || scope.serial || scope.lot)
  const scopeKey = JSON.stringify(scope)
  const [extra, setExtra] = useState<{ key: string; drill: Partial<LifecycleDrill> }>({ key: '', drill: {} })
  const [moreBusy, setMoreBusy] = useState(false)
  const [moreError, setMoreError] = useState('')
  const extraKey = `${stageKey}|${scopeKey}`
  useEffect(() => {
    setMoreError('')
    if (!deep) return
    let gone = false
    Promise.all([lifecycleApi.drill(stageKey, 'down', scope), lifecycleApi.drill(stageKey, 'up', scope)])
      .then(([down, up]) => { if (!gone) setExtra({ key: extraKey, drill: { down: down.drill?.down ?? null, up: up.drill?.up ?? null } }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setMoreError(problemText(err, 'The details cannot be read right now.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- extraKey holds the stage and the scope
  }, [extraKey, deep])
  const own = extra.key === extraKey ? extra.drill : {}
  const drill: LifecycleDrill = {
    up: 'up' in own ? own.up ?? null : reply?.drill?.up ?? null,
    down: 'down' in own ? own.down ?? null : reply?.drill?.down ?? null,
    across: reply?.drill?.across ?? [],
    through: (reply?.drill?.through ?? []).filter((l) => safeThrough(l.href)),
  }

  function showMore() {
    setMoreBusy(true)
    setMoreError('')
    lifecycleApi.drill(stageKey, 'down', scope, 25)
      .then((r) => setExtra((now) => ({ key: extraKey, drill: { ...(now.key === extraKey ? now.drill : {}), down: r.drill?.down ?? null } })))
      .catch((err) => { if (!(err instanceof AuthError)) setMoreError(problemText(err, 'More records cannot be read right now.')) })
      .finally(() => setMoreBusy(false))
  }

  const index = STAGE_KEYS.indexOf(stageKey)
  const prev = index > 0 ? STAGE_KEYS[index - 1] : null
  const next = index < STAGE_KEYS.length - 1 ? STAGE_KEYS[index + 1] : null
  const goStage = (key: LifecycleStageKey | null) => { if (key) onGo(scope, key) }

  function onKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    const target = event.target as HTMLElement
    if (target.closest('input, textarea, select, [role="tablist"], [data-page-help], [data-lifecycle-chart]')) return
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
  const level = levelOf(scope)

  const TABS: { key: PopupTab; icon: ReactNode }[] = [
    { key: 'analysis', icon: <Sparkles aria-hidden="true" className="size-3.5" /> },
    { key: 'down', icon: <ArrowDownToLine aria-hidden="true" className="size-3.5" /> },
    { key: 'across', icon: <ArrowLeftRight aria-hidden="true" className="size-3.5" /> },
    { key: 'through', icon: <ExternalLink aria-hidden="true" className="size-3.5" /> },
    { key: 'ask', icon: <Bot aria-hidden="true" className="size-3.5" /> },
  ]
  const upName = drill.up ? `${VIEW_NAME.up}: ${drill.up.label}` : VIEW_NAME.up

  let panel: ReactNode = null
  if (ready && reply) {
    if (tab === 'analysis') {
      panel = (
        <div className="flex min-w-0 flex-col gap-2">
          <Statement label="We have" statement={reply.statements?.have} labels={labels} />
          <Statement label="We see" statement={reply.statements?.see} labels={labels} />
          <Statement label="Next action" statement={reply.statements?.next} labels={labels} />
          {(reply.ml ?? []).slice(0, 2).map((m) => <MlBlock key={m.key} ml={m} labels={labels} />)}
          {/* 22-Dec: the customer ML popups (segments, future buyers, buy-together offers) - LifecycleCustomerMl.tsx */}
          <CustomerMlLaunch ml={(reply.ml ?? []).slice(0, 2)} scope={scope} labels={labels} />
          {/* 22-Dec: quality at every stage + machine health and failures (Production) - LifecycleInsightLaunch.tsx */}
          <InsightLaunch stageKey={stageKey} ml={reply.ml ?? []} scope={scope} labels={labels} onStage={onGo} />
        </div>
      )
    } else if (tab === 'down') {
      const down = drill.down
      panel = (
        <div className="flex min-w-0 flex-col gap-1.5" data-drill-panel="down">
          <p className={cn(NOTE, 'm-0')}>
            {down ? <>{down.title} · {down.items.length} of {down.total.toLocaleString('en-IN')}</> : 'No smaller parts below this one.'}
          </p>
          {down?.missing && <p className={cn(NOTE, 'm-0')} data-drill-missing="">{down.missing}</p>}
          {down?.items.map((t) => (
            <TargetButton key={`${t.level}-${t.record_id ?? t.label}`} target={t} labels={labels}
              onPick={() => onGo(scopeWith(scope, t.params), (t.params.stage as LifecycleStageKey) || stageKey)} />
          ))}
          {down && down.total > down.items.length && (
            <Button type="button" variant="outline" size="xs" className="self-start" disabled={moreBusy} onClick={showMore}>Show more</Button>
          )}
          {moreError && <p className="m-0 text-[12px] text-destructive" role="alert">{moreError}</p>}
        </div>
      )
    } else if (tab === 'across') {
      panel = (
        <div className="flex min-w-0 flex-col gap-1.5" data-drill-panel="across">
          <p className={cn(NOTE, 'm-0')}>The same {LEVEL_LABEL[level].toLowerCase()} in the other stages.</p>
          {drill.across.map((a) => (
            <button key={a.stage} type="button" className={ROW} data-drill-across={a.stage}
              onClick={() => onGo(scopeKeep(scope, a.params), a.stage)}>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[12.5px] font-semibold text-heading">{a.title}</span>
                <span className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">{a.text}</span>
              </span>
              <BasisBadge basis={a.basis} labels={labels} />
              <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
            </button>
          ))}
          {!drill.across.length && <p className={cn(NOTE, 'm-0')}>No other stage has records for this scope.</p>}
        </div>
      )
    } else if (tab === 'through') {
      panel = (
        <div className="flex min-w-0 flex-col gap-1.5" data-drill-panel="through">
          <p className={cn(NOTE, 'm-0')}>Open the record on another page.</p>
          {drill.through.map((l) => (
            <Link key={`${l.page}-${l.href}`} to={safeThrough(l.href)} className={cn(ROW, 'text-foreground! no-underline')} data-drill-through={l.page}>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[12.5px] font-semibold text-heading">{l.label}</span>
                {l.record_id && <span className="truncate text-[11px] text-muted-foreground">{l.record_id}</span>}
              </span>
              <ExternalLink aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
            </Link>
          ))}
          {!drill.through.length && <p className={cn(NOTE, 'm-0')}>No other page has this record.</p>}
        </div>
      )
    } else {
      panel = (
        <div className="flex min-w-0 flex-col gap-1.5" data-drill-panel="ask">
          <p className={cn(NOTE, 'm-0')}>The assistant gets this stage's KPIs, chart values, basis labels and record ids, and says when the data cannot answer.</p>
          {actions.map((q) => (
            <button key={q} type="button" className={ROW} onClick={() => onAsk(q)} data-ask-action="">
              <Bot aria-hidden="true" className="size-3.5 flex-none text-primary" />
              <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-heading">{q}</span>
            </button>
          ))}
        </div>
      )
    }
  }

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
                  {head?.status_text && <span className="min-w-0 truncate text-[12px] text-muted-foreground">{head.status_text}</span>}
                </div>
                <FallbackNote fallback={reply ? reply.fallback : node?.fallback} className="text-[12px]" />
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
              <div className="grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:overflow-hidden" data-popup-body="">
                <div className="flex min-h-0 min-w-0 flex-col gap-3">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3" role="group" aria-label="Key figures">
                    {reply!.kpis.slice(0, 3).map((k) => <KpiTile key={k.key} kpi={k} labels={labels} />)}
                  </div>
                  {stageKey === 'rfq' && (
                    <button type="button" onClick={() => setCostOpen(true)} data-rfq-cost-open=""
                      className="flex w-full min-w-0 items-center gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3 py-2 text-left transition-colors hover:bg-primary/10 focus-visible:outline-2 focus-visible:outline-ring">
                      <Sparkles aria-hidden="true" className="size-4 flex-none text-primary" />
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate text-[13px] font-semibold text-heading">Cost estimate of these RFQs from STEP files</span>
                        <span className="truncate text-[11px] text-muted-foreground">Material and machining of each RFQ's parts by the Cost Estimator - KPIs, charts, drill to an RFQ and its parts</span>
                      </span>
                      <BasisBadge basis="estimated" labels={labels} />
                      <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
                    </button>
                  )}
                  <ChartCard chart={reply!.chart} notes={reply!.notes ?? []} labels={labels} />
                </div>
                <div className="flex min-h-0 min-w-0 flex-col gap-2">
                  <div role="tablist" aria-label="Stage views" className="flex min-w-0 flex-wrap gap-1 border-b border-border pb-1.5">
                    {TABS.map((t) => (
                      <button key={t.key} type="button" role="tab" id={`lc-tab-${t.key}`} aria-selected={tab === t.key} aria-controls="lc-tab-panel"
                        aria-label={VIEW_NAME[t.key]} aria-description={VIEW_HINT[t.key]} title={VIEW_HINT[t.key]}
                        onClick={() => setTab(t.key)}
                        className={cn('inline-flex h-7 items-center gap-1 rounded-md px-2 text-[12px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring',
                          tab === t.key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:bg-accent hover:text-foreground')}>
                        {t.icon}{VIEW_NAME[t.key]}
                      </button>
                    ))}
                  </div>
                  <p id="lc-tab-hint" className="m-0 truncate text-[11px] leading-snug text-muted-foreground" title={VIEW_HINT[tab]} data-view-hint={tab}>
                    {VIEW_HINT[tab]}
                  </p>
                  <div id="lc-tab-panel" role="tabpanel" aria-labelledby={`lc-tab-${tab}`} aria-describedby="lc-tab-hint" className="min-h-0 flex-1 overflow-y-auto pr-0.5" data-tab={tab}>
                    {panel}
                  </div>
                </div>
              </div>
            )}

            <footer className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-border px-4 py-2">
              <Button type="button" variant="outline" size="xs" disabled={!drill.up} data-drill-up=""
                aria-label={upName} aria-description={VIEW_HINT.up} title={VIEW_HINT.up}
                onClick={() => drill.up && onGo(scopeWith(scope, drill.up.params), (drill.up.params.stage as LifecycleStageKey) || stageKey)}>
                <ArrowUpToLine aria-hidden="true" />{upName}
              </Button>
              <span className="inline-flex min-w-0 flex-1 items-center gap-1.5 text-[11.5px] text-muted-foreground" data-source="">
                <Database aria-hidden="true" className="size-3.5 flex-none" />
                <span className="min-w-0 truncate" title={(source?.tables ?? []).join(', ')}>
                  Source: {source?.tables?.length ? source.tables.join(', ') : 'not given'}
                </span>
                <span className="flex-none" data-as-of={asOf}>· Data as of {asOf || 'unknown'}</span>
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
