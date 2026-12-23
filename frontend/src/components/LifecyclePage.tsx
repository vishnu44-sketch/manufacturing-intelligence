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
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { AuthError, problemText } from '../api'
import { lifecycleApi } from '../lifecycleApi'
import type { LifecycleAction, LifecycleOverview, LifecycleStageKey, LifecycleStageReply } from '../lifecycleTypes'
import { usePageHelpAsk, usePageHelpContext } from '../pageHelp'
import type { PageHelpAnalysis, PageHelpContext } from '../pageHelpApi'
import { useRouter } from '../router'
import { chartPoints } from '../charts/lifecycleOption'
import LifecycleFlow from './LifecycleFlow'
import LifecycleScopeBar from './LifecycleScopeBar'
import LifecycleStagePopup from './LifecycleStagePopup'
import LifecycleSummary from './LifecycleSummary'
import {
  BASIS_LABEL, EMPTY_SCOPE, type LifecycleScope, SCOPE_KEYS, STAGE_TITLE, dayOf, kpiText, levelOf, lifecyclePath,
  overviewQuery, scopeWith, stageOf, stageQuery, statusLabel, VIEWS_LINE,
} from './lifecycleData'
import { DetailsProvider, DetailsToggle } from './lifecycleDetails'
import './lifecycle.css'

export type LifecyclePageProps = Partial<LifecycleScope> & { stage?: string }

const basisWord = (b: string | null | undefined) => (b ? BASIS_LABEL[b as keyof typeof BASIS_LABEL] ?? b : '')

// ------------------------------------------------------------------------------------------------ the page assistant

/** 19-Dec: what the page shows, for the page assistant (pageHelp.tsx): the scope and the open stage with the record
 *  ids (selection), the visible KPI values with their basis, the chart's values, the sources and the trust rules
 *  (summary), the stage's We have / We see / Next action (analysis). With no stage open: the decision summary and every
 *  stage's KPI. */
export function lifecycleHelpContext(overview: LifecycleOverview | null, stageReply: LifecycleStageReply | null,
  scope: LifecycleScope, stage: LifecycleStageKey | ''): PageHelpContext {
  const ai = stage && stageReply?.ai_context ? stageReply.ai_context : null
  const raw: [string, unknown][] = [
    ['stage', stage], ...SCOPE_KEYS.map((k) => [k, scope[k]] as [string, unknown]),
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
  const scope: LifecycleScope = { ...EMPTY_SCOPE }
  for (const key of SCOPE_KEYS) scope[key] = (props[key] ?? '').trim()
  const stage = stageOf(props.stage)
  const [details, setDetails] = useState(false) // the main screen's decision summary (hidden at first)
  const [popupDetails, setPopupDetails] = useState(false) // the sentences inside the popups (one choice for all)

  const overviewKey = JSON.stringify(overviewQuery(scope))
  const [view, setView] = useState<{ key: string; reply: LifecycleOverview | null; error: string }>({ key: '', reply: null, error: '' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let gone = false
    lifecycleApi.overview(scope)
      .then((reply) => { if (!gone) setView({ key: overviewKey, reply, error: reply.ready === false ? reply.error || "The lifecycle can't be read right now." : '' }) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setView({ key: overviewKey, reply: null, error: problemText(err, "The lifecycle can't be read right now.") })
      })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- overviewKey holds the scope
  }, [overviewKey, tries])

  const stageKey = stage ? `${stage}|${JSON.stringify(stageQuery(scope))}` : ''
  const [popup, setPopup] = useState<{ key: string; reply: LifecycleStageReply | null; error: string }>({ key: '', reply: null, error: '' })
  const [stageTries, setStageTries] = useState(0)
  useEffect(() => {
    if (!stage) return
    let gone = false
    lifecycleApi.stage(stage, scope)
      .then((reply) => { if (!gone) setPopup({ key: stageKey, reply, error: reply.ready === false ? reply.error || "This stage can't be read right now." : '' }) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setPopup({ key: stageKey, reply: null, error: problemText(err, "This stage can't be read right now.") })
      })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- stageKey holds the stage and the scope
  }, [stageKey, stageTries])

  const overview = view.key === overviewKey ? view.reply : null
  const overviewError = view.key === overviewKey ? view.error : ''
  const stageReply = popup.key === stageKey ? popup.reply : null
  const stageError = popup.key === stageKey ? popup.error : ''

  usePageHelpContext('lifecycle', lifecycleHelpContext(overview && !overviewError ? overview : null, stageReply, scope, stage))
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
  const retry = () => { setView({ key: '', reply: null, error: '' }); setTries((n) => n + 1) }
  const popupProps = stage ? {
    stageKey: stage, scope, reply: stageReply, error: stageError, labels,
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
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 @min-[940px]:grid-cols-[minmax(0,1fr)_300px] @min-[1300px]:grid-cols-[minmax(0,1fr)_340px]">
        <span className="sr-only" role="status">Loading the lifecycle…</span>
        <div className="grid grid-cols-2 gap-3 @min-[700px]:grid-cols-4" aria-hidden="true">
          {Array.from({ length: 11 }, (_, i) => <Skeleton key={i} className="h-28 w-full rounded-xl" />)}
        </div>
        <Skeleton className="h-72 w-full rounded-xl" aria-hidden="true" />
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
        <LifecycleScopeBar scope={scope} title={overview?.scope?.title ?? ''} asOf={dayOf(overview?.as_of)} labels={labels}
          onScope={(next, replace) => go(next, '', replace)}
          end={<DetailsToggle shown={details} onToggle={() => setDetails(!details)} controls="lifecycle-summary" />} />
        {body}
        {popupProps && <LifecycleStagePopup {...popupProps} />}
      </div>
    </DetailsProvider>
  )
}
