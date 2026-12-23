// 19-Dec: the Product Lifecycle page (/lifecycle) - the owner's analysis-first redesign (his brief of 19-Dec): a client
// answers "What do we have? What is happening now? What should we do next?" on ONE desktop screen, no tables:
//   the scope row (find a product / customer order, the scope chips, the date range, the basis legend, the data date);
//   the lifecycle flow: RFQ -> To Be Costing -> Order -> Procurement -> Planning -> Production -> Shipment -> Delivery
//     and the post-sale loop Invoice -> Support -> Warranty (LifecycleFlow.tsx) - each node one KPI with its basis;
//   the decision summary: What we have / What is happening / What to do next (LifecycleSummary.tsx).
// A click on a stage opens its analysis popup (LifecycleStagePopup.tsx): <= 3 KPIs, one chart, We have / We see / Next
// action, the ML of that stage, Zoom out and "Ask AI". Owner decisions 19-Dec: every KPI and chart
// shows its basis badge Real / Simulated / Estimated / Predicted / Missing (this page only); a missing value reads
// "No verified data" / "Not connected", never 0; drill through goes only to the existing pages.
// The scope, the drill level and the open stage are all in the address (lifecycleData.ts), so a reload and Back keep
// the context. The page assistant gets what is on screen (lifecycleHelpContext) and can be asked from the popup.
// 22-Dec (the owner's "numbers, not text" brief, for a manager demo): the Simple | Detailed switch is gone - the page
// is this one view. The cards show numbers (LifecycleFlow.tsx); the decision summary and every sentence inside the
// popups sit behind "Show details" (hidden at first; lifecycleDetails.tsx). The main screen has its own toggle; the
// popups share one (DetailsProvider), so Next / Previous stage and the second dialogs keep the choice.
// 23-Dec (owner): ONE pump at a time. With no scope in the address the page shows the default pump of the server's short
// list (portal/lifecycle_pumps.py); its name is the heading of the cards and "Select product" (LifecycleProductPicker.tsx,
// the right end of the top bar) changes the whole page. ?scope=all is the company-wide view. A reply is kept under its
// own scope, so a late one never shows under another pump's name. One product's first reply may come without the
// material plan ("partial"): the page shows it and puts the full one in its place when it is there.
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { AuthError, problemText } from '../api'
import { lifecycleApi } from '../lifecycleApi'
import type { LifecycleAction, LifecycleOverview, LifecyclePumpsReply, LifecycleStageKey, LifecycleStageReply } from '../lifecycleTypes'
import { usePageHelpAsk, usePageHelpContext } from '../pageHelp'
import type { PageHelpAnalysis, PageHelpContext } from '../pageHelpApi'
import { useRouter } from '../router'
import { chartPoints } from '../charts/lifecycleOption'
import LifecycleFlow from './LifecycleFlow'
import LifecycleProductPicker from './LifecycleProductPicker'
import LifecycleScopeBar from './LifecycleScopeBar'
import LifecycleStagePopup from './LifecycleStagePopup'
import LifecycleSummary from './LifecycleSummary'
import {
  BASIS_LABEL, EMPTY_SCOPE, type LifecycleScope, SCOPE_KEYS, STAGE_TITLE, dayOf, isScoped, kpiText, levelOf, lifecyclePath,
  overviewQuery, scopeWith, stageOf, stageQuery, statusLabel, VIEWS_LINE,
} from './lifecycleData'
import { DetailsProvider, DetailsToggle } from './lifecycleDetails'
import './lifecycle.css'

export type LifecyclePageProps = Partial<LifecycleScope> & { stage?: string }

/** The product the page shows. */
type ShownProduct = { code: string; name: string }

const PUMPS_ERROR = "The products can't be read right now."

const basisWord = (b: string | null | undefined) => (b ? BASIS_LABEL[b as keyof typeof BASIS_LABEL] ?? b : '')

// ------------------------------------------------------------------------------------------------ the page assistant

/** 19-Dec: what the page shows, for the page assistant (pageHelp.tsx): the scope and the open stage with the record
 *  ids (selection), the visible KPI values with their basis, the chart's values, the sources and the trust rules
 *  (summary), the stage's We have / We see / Next action (analysis). With no stage open: the decision summary and every
 *  stage's KPI. */
export function lifecycleHelpContext(overview: LifecycleOverview | null, stageReply: LifecycleStageReply | null,
  scope: LifecycleScope, stage: LifecycleStageKey | '', product: ShownProduct | null = null): PageHelpContext {
  const ai = stage && stageReply?.ai_context ? stageReply.ai_context : null
  const raw: [string, unknown][] = [
    ['stage', stage], ['product_name', product?.name ?? ''], ...SCOPE_KEYS.map((k) => [k, scope[k]] as [string, unknown]),
    ['level', overview?.scope?.level ?? levelOf(scope)], ['scope', overview?.scope?.title ?? ''],
  ]
  if (stage && stageReply) {
    raw.push(['record_ids', (ai?.record_ids ?? []).slice(0, 20)], ['bases', (ai?.bases ?? stageReply.stage?.bases ?? []).map(basisWord).join(', ')])
  }
  raw.push(['as_of', dayOf(stageReply?.source?.as_of ?? overview?.as_of ?? '')])
  const selection = Object.fromEntries(raw.filter(([, v]) => v !== '' && v != null && !(Array.isArray(v) && !v.length)))
  const title = stage ? `Product Lifecycle - ${STAGE_TITLE[stage]}` : 'Product Lifecycle'
  if (!overview) return { title, selection }

  if (stage && stageReply?.stage) {
    const s = stageReply.stage
    const points = ai?.chart?.points ?? chartPoints(stageReply.chart, 20)
    const pointText = points.map((p) => `${p.label} ${p.value == null ? 'no data' : p.value.toLocaleString('en-IN')}`)
    const head = [
      `Stage: ${s.title} - ${statusLabel(s.status)}${s.status_text ? ` (${s.status_text})` : ''}; badge ${basisWord(s.badge)}`,
      ...stageReply.kpis.slice(0, 3).map((k) => `KPI - ${k.label}: ${kpiText(k)} (${basisWord(k.basis)})${k.missing?.fields?.length ? `; missing: ${k.missing.fields.join(', ')}` : ''}`),
      `Chart - ${stageReply.chart.title} (${basisWord(stageReply.chart.basis)}): ${pointText.slice(0, 10).join('; ') || 'no values'}`,
      ...(pointText.length > 10 ? [`Chart (more) - ${pointText.slice(10, 20).join('; ')}`] : []),
      ...(stageReply.ml ?? []).slice(0, 2).map((m) => `ML - ${m.title} (${m.supervised ? 'forecast' : 'pattern'}, input ${basisWord(m.input_basis)}, run ${dayOf(m.run_at) || 'none'}, horizon ${m.horizon || 'none'}): ${m.headline}`),
      `Sources: ${(ai?.sources ?? stageReply.source?.tables ?? []).join(', ')}; data as of ${dayOf(stageReply.source?.as_of ?? stageReply.as_of) || 'unknown'}`,
      VIEWS_LINE, // 21-Dec: the popup's own words, so the assistant's suggestions use them (never "drill")
    ]
    // at most 12 lines are sent (trimContext): the rules fill what is left, up to 3
    const rules = (ai?.rules ?? stageReply.notes ?? []).slice(0, Math.max(0, Math.min(3, 12 - head.length))).map((r) => `Rule: ${r}`)
    const summary = [...head, ...rules]
    const st = stageReply.statements
    const analysis: PageHelpAnalysis[] = [{
      name: s.title, status: s.status,
      past: st?.have ? `${st.have.text} (${basisWord(st.have.basis)})` : '',
      present: st?.see ? `${st.see.text} (${basisWord(st.see.basis)})` : '',
      future: st?.next ? [`${st.next.text} (${basisWord(st.next.basis)})`] : [],
    }]
    return { title, selection, summary, analysis }
  }

  const { have, happening, next } = overview.summary ?? { have: [], happening: null, next: [] }
  const nodes = overview.stages ?? []
  const nodeText = (i: number) => {
    const n = nodes[i]
    return `${n.title}: ${statusLabel(n.status)}, ${n.kpi.label} ${kpiText(n.kpi)} (${basisWord(n.kpi.basis)})${n.alert ? ` - alert: ${n.alert.text}` : ''}`
  }
  const pairs: string[] = []
  for (let i = 0; i < nodes.length; i += 2) pairs.push([nodeText(i), ...(nodes[i + 1] ? [nodeText(i + 1)] : [])].join(' | '))
  const summary = [
    `Showing: ${overview.scope?.title ?? 'All products'}; data as of ${dayOf(overview.as_of) || 'unknown'}`,
    ...(happening ? [`Happening: ${happening.headline} - ${happening.text} (${basisWord(happening.basis)})`] : []),
    ...next.slice(0, 3).map((a) => `Next ${a.rank}: ${a.text} (${basisWord(a.basis)})`),
    ...pairs,
  ]
  const analysis: PageHelpAnalysis[] = [{
    name: 'Decision summary', status: happening?.severity ?? 'ok',
    past: have.map((e) => `${e.label} ${kpiText(e)} (${basisWord(e.basis)})`).join('; '),
    present: happening ? `${happening.headline}. ${happening.text}` : 'No stage rule fires in this scope.',
    future: next.slice(0, 3).map((a) => a.text),
  }]
  return { title, selection, summary, analysis }
}

// ------------------------------------------------------------------------------------------------ the page

export default function LifecyclePage(props: LifecyclePageProps) {
  const { navigate } = useRouter()
  const [pumps, setPumps] = useState<LifecyclePumpsReply | null>(null)
  const [pumpsError, setPumpsError] = useState('')
  const [pumpTries, setPumpTries] = useState(0)
  useEffect(() => {
    let gone = false
    lifecycleApi.pumps()
      .then((reply) => { if (!gone) { if (reply.ready === false) setPumpsError(reply.error || PUMPS_ERROR); else setPumps(reply) } })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setPumpsError(problemText(err, PUMPS_ERROR)) })
    return () => { gone = true }
  }, [pumpTries])
  const retryPumps = () => { setPumpsError(''); setPumpTries((n) => n + 1) }

  const scope: LifecycleScope = { ...EMPTY_SCOPE }
  for (const key of SCOPE_KEYS) scope[key] = (props[key] ?? '').trim()
  // no scope in the address: the default pump (none in the list at all: the company-wide view)
  const choosing = !isScoped(scope) && scope.scope !== 'all'
  if (choosing && pumps) {
    if (pumps.default) scope.product = pumps.default
    else scope.scope = 'all'
  }
  const settled = !choosing || !!pumps // false: the default pump is not known yet - nothing else is read
  const stage = stageOf(props.stage)
  const [details, setDetails] = useState(false) // the main screen's decision summary (hidden at first)
  const [popupDetails, setPopupDetails] = useState(false) // the sentences inside the popups (one choice for all)

  const overviewKey = JSON.stringify(overviewQuery(scope))
  const [view, setView] = useState<{ key: string; reply: LifecycleOverview | null; error: string }>({ key: '', reply: null, error: '' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!settled) return
    let gone = false
    lifecycleApi.overview(scope)
      .then((reply) => {
        if (gone) return
        setView({ key: overviewKey, reply, error: reply.ready === false ? reply.error || "The lifecycle can't be read right now." : '' })
        if (reply.ready === false || !reply.partial) return
        lifecycleApi.overview(scope, true) // the same with the material plan; when it fails, the first reply stays
          .then((full) => { if (!gone && full.ready !== false) setView({ key: overviewKey, reply: full, error: '' }) })
          .catch(() => {})
      })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setView({ key: overviewKey, reply: null, error: problemText(err, "The lifecycle can't be read right now.") })
      })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- overviewKey holds the scope
  }, [overviewKey, tries, settled])

  const stageKey = stage ? `${stage}|${JSON.stringify(stageQuery(scope))}` : ''
  const [popup, setPopup] = useState<{ key: string; reply: LifecycleStageReply | null; error: string }>({ key: '', reply: null, error: '' })
  const [stageTries, setStageTries] = useState(0)
  useEffect(() => {
    if (!stage || !settled) return
    let gone = false
    lifecycleApi.stage(stage, scope)
      .then((reply) => { if (!gone) setPopup({ key: stageKey, reply, error: reply.ready === false ? reply.error || "This stage can't be read right now." : '' }) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setPopup({ key: stageKey, reply: null, error: problemText(err, "This stage can't be read right now.") })
      })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- stageKey holds the stage and the scope
  }, [stageKey, stageTries, settled])

  const overview = settled && view.key === overviewKey ? view.reply : null
  const overviewError = !settled ? pumpsError : view.key === overviewKey ? view.error : ''
  const stageReply = settled && popup.key === stageKey ? popup.reply : null
  const stageError = popup.key === stageKey ? popup.error : ''

  // the product shown: its name comes with the list at once, for any other product with the overview
  const code = scope.product || overview?.scope?.product?.code || ''
  const listed = pumps?.pumps.find((p) => p.code === code)
  const read = overview?.scope?.product
  const product: ShownProduct | null = code ? { code, name: listed?.name ?? (read?.code === code ? read.description : '') } : null
  const heading = product?.name || (product ? (overview || overviewError ? product.code : '')
    : scope.scope === 'all' ? 'All products' : overview?.scope?.title ?? '')

  usePageHelpContext('lifecycle', lifecycleHelpContext(overview && !overviewError ? overview : null, stageReply, scope, stage, product))
  const askHelper = usePageHelpAsk()

  const go = (next: LifecycleScope, nextStage: LifecycleStageKey | '' = '', replace = false) =>
    navigate(lifecyclePath({ ...next, stage: nextStage }), { replace })
  const open = (key: LifecycleStageKey) => go(scope, key)
  const onAction = (action: LifecycleAction) => {
    if (action.drill) go(scopeWith(scope, action.drill.params), stageOf(action.drill.params.stage) || action.stage)
    else open(action.stage)
  }
  const onAsk = (question: string | null) => {
    if (askHelper) askHelper(question)
    else navigate(`/new?q=${encodeURIComponent(question ?? `Explain the ${stage ? STAGE_TITLE[stage] : 'lifecycle'} figures`)}`)
  }

  const labels = overview?.basis_labels
  const retry = () => { if (!settled) { retryPumps(); return } setView({ key: '', reply: null, error: '' }); setTries((n) => n + 1) }
  const popupProps = stage ? {
    stageKey: stage, scope, product: product?.name ? product : null, reply: stageReply, error: stageError, labels,
    node: overview?.stages?.find((n) => n.key === stage) ?? null,
    onRetry: () => { setPopup({ key: '', reply: null, error: '' }); setStageTries((n) => n + 1) },
    onClose: () => go(scope), onGo: (next: LifecycleScope, nextStage: LifecycleStageKey | '') => go(next, nextStage), onAsk,
  } : null

  const grid = details
    ? 'grid min-h-0 grid-cols-1 gap-3 @min-[940px]:grid-cols-[minmax(0,1fr)_300px] @min-[1300px]:grid-cols-[minmax(0,1fr)_340px] @min-[940px]:grid-rows-1'
    : 'grid min-h-0 grid-cols-1 gap-3 @min-[940px]:grid-rows-1'
  let body
  if (overviewError) {
    body = (
      <Card className="flex flex-wrap items-center gap-2 px-5 py-4 text-[13px] text-destructive" role="alert" data-lifecycle-error="">
        {overviewError}
        <Button type="button" variant="outline" size="xs" onClick={retry}>Try again</Button>
      </Card>
    )
  } else if (!overview) {
    body = (
      <div className="min-h-0 flex-1" data-lifecycle-loading="">
        <span className="sr-only" role="status">Loading the lifecycle…</span>
        <div className="grid h-full grid-cols-2 gap-x-6 gap-y-5 @min-[600px]:auto-rows-fr @min-[600px]:grid-cols-4" aria-hidden="true">
          {Array.from({ length: 12 }, (_, i) => (i === 8 ? <span key={i} className="max-[600px]:hidden" />
            : <Skeleton key={i} className="h-full min-h-28 w-full animate-none rounded-2xl" />))}
        </div>
      </div>
    )
  } else {
    body = (
      <div className={grid} data-lifecycle-body="" data-details={details ? 'shown' : 'hidden'}>
        <LifecycleFlow stages={overview.stages ?? []} labels={labels} onOpen={open} />
        {details && <LifecycleSummary overview={overview} onOpen={open} onAction={onAction} />}
      </div>
    )
  }

  return (
    <DetailsProvider value={{ shown: popupDetails, setShown: setPopupDetails }}>
      <div className="@container flex min-w-0 flex-col gap-3" data-lifecycle-page="" data-lifecycle-fit="">
        <LifecycleScopeBar scope={scope} listed={!!listed || (!pumps && !pumpsError)} labels={labels} onScope={(next, replace) => go(next, '', replace)}
          end={(
            <>
              <DetailsToggle shown={details} onToggle={() => setDetails(!details)} controls="lifecycle-summary" />
              <LifecycleProductPicker pumps={pumps?.pumps ?? null} current={code} all={scope.scope === 'all'} error={pumpsError} onRetry={retryPumps}
                onPick={(picked) => go({ ...EMPTY_SCOPE, product: picked, from: scope.from, to: scope.to })}
                onAll={() => go({ ...EMPTY_SCOPE, scope: 'all', from: scope.from, to: scope.to })} />
            </>
          )} />
        <div className="flex min-w-0 flex-none flex-wrap items-baseline gap-x-3 gap-y-0.5" data-lifecycle-heading="">
          {heading
            ? <h2 className="m-0 min-w-0 truncate text-[21px] leading-7 font-semibold text-heading" title={heading} aria-live="polite">{heading}</h2>
            : <Skeleton className="h-7 w-80 max-w-full animate-none" aria-hidden="true" />}
          {product && product.code !== heading && <span className="flex-none text-[12.5px] text-muted-foreground" data-product-code="">{product.code}</span>}
          {overview?.as_of && <span className="ml-auto flex-none text-[11.5px] text-muted-foreground" data-as-of={dayOf(overview.as_of)}>Data as of <b className="font-semibold text-foreground">{dayOf(overview.as_of)}</b></span>}
        </div>
        {body}
        {popupProps && <LifecycleStagePopup {...popupProps} />}
      </div>
    </DetailsProvider>
  )
}
