// 22-Dec (owner's request item 6): quality at every stage of the Product Lifecycle page - a second dialog on top of the
// stage popup (GET /api/lifecycle/v2/quality, portal/lifecycle_quality.py), for the page's scope:
//   stage   KPI tiles (acceptance / first-pass / pass rates, PPM, counts, top defect ...), a Pareto of the defect codes
//           (reasons / checks / categories / failure modes) with the cumulative %, by work centre / supplier, the trend;
//   code    one defect code: its KPIs, where it happens, its trend and the records (newest first);
//   record  one NC / incoming inspection / serial / ticket / claim: its facts, measured values, the order / serial /
//           lot it belongs to.
// Stages without inspection records show the related data that exists (with one line on what is missing); "Data
// unavailable" with the reason only when nothing exists for the scope.
// Drills: DOWN = a Pareto bar or a row; UP = a crumb or Back; ACROSS = another stage's quality (the chips) or the
// record's stage on this page; THROUGH = the Knowledge graph trace of the record (safeThrough).
import { ArrowLeftRight, ShieldCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { lifecycleInsightApi } from '../lifecycleInsightApi'
import type { InsightChart, QualityReply } from '../lifecycleInsightTypes'
import type { LifecycleStageKey } from '../lifecycleTypes'
import { useRouter } from '../router'
import { CAPTION, KpiTile, NOTE } from './LifecycleParts'
import { type Crumb, CHIP, InsightChartCard, InsightDialog, type Labels, ListRow, ListSection, ThroughLinks } from './LifecycleInsightParts'
import { type LifecycleScope, STAGE_KEYS, STAGE_TITLE, dayOf, safeThrough, scopeWith } from './lifecycleData'

interface At {
  stage: LifecycleStageKey
  code: string
  record: string
}

export interface QualityPopupProps {
  stage: LifecycleStageKey
  scope: LifecycleScope
  labels?: Labels
  onClose: () => void
  onStage: (scope: LifecycleScope, stage: LifecycleStageKey) => void // drill across to the record's stage on this page
}

const THROUGH_KIND: Record<string, string> = { through_supplier: 'supplier', through_wc: 'work_centre' }

export default function LifecycleQualityPopup({ stage, scope, labels, onClose, onStage }: QualityPopupProps) {
  const { navigate } = useRouter()
  const [at, setAt] = useState<At>({ stage, code: '', record: '' })
  const [back, setBack] = useState<At[]>([])
  const [reply, setReply] = useState<QualityReply | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const key = JSON.stringify([at, scope, tries])

  useEffect(() => {
    let gone = false
    setReply(null)
    setError('')
    lifecycleInsightApi.quality(at.stage, scope, at.code, at.record)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The quality data cannot be read right now.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key holds the drill, the scope and the retries
  }, [key])

  function go(next: At) {
    setBack((b) => [...b, at])
    setAt(next)
  }
  function goBack() {
    const prev = back[back.length - 1]
    if (!prev) return
    setBack(back.slice(0, -1))
    setAt(prev)
  }

  const ready = !!reply && reply.ready !== false && !!reply.level
  const shownLabels = reply?.basis_labels ?? labels
  const stageName = `${STAGE_TITLE[at.stage]} quality`
  const codeName = reply?.up?.code && at.record ? reply.up.label : at.code
  const crumbs: Crumb[] = [{ label: stageName, go: at.code || at.record ? () => go({ stage: at.stage, code: '', record: '' }) : null }]
  if (at.code) crumbs.push({ label: codeName || at.code, go: at.record ? () => go({ ...at, record: '' }) : null })
  if (at.record) crumbs.push({ label: at.record, go: null })

  function pick(chart: InsightChart, k: string) {
    const drill = 'drill' in chart ? chart.drill : null
    if (drill === 'code') go({ stage: at.stage, code: k, record: '' })
    else if (drill && THROUGH_KIND[drill]) {
      const href = safeThrough(`/graph?trace=${encodeURIComponent(`${THROUGH_KIND[drill]}:${k}`)}`)
      if (href) { onClose(); navigate(href) }
    }
  }
  const hint = (chart: InsightChart) => {
    const drill = 'drill' in chart ? chart.drill : null
    if (drill === 'code') return 'Click a bar to drill down.'
    if (drill && THROUGH_KIND[drill]) return 'Click a bar to trace it in the Knowledge graph.'
    return undefined
  }
  const pickItem = (level: string, k: string) => {
    if (level === 'code') go({ stage: at.stage, code: k, record: '' })
    else if (level === 'record') go({ ...at, record: k })
  }

  const stages = (
    <div className="flex min-w-0 flex-wrap items-center gap-1" role="group" aria-label="Quality of another stage" data-quality-stages="">
      <ArrowLeftRight aria-hidden="true" className="size-3.5 text-muted-foreground" />
      {STAGE_KEYS.map((k) => (
        <button key={k} type="button" data-quality-stage={k} aria-pressed={k === at.stage}
          className={cn(CHIP, k === at.stage && 'border-primary bg-primary text-primary-foreground hover:bg-primary')}
          title={reply?.across?.find((a) => a.stage === k)?.text ?? STAGE_TITLE[k]}
          onClick={() => { if (k !== at.stage) go({ stage: k, code: '', record: '' }) }}>
          {STAGE_TITLE[k]}
        </button>
      ))}
    </div>
  )

  let body = null
  if (ready && reply) {
    const charts = reply.charts ?? []
    body = (
      <div className="grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]" data-quality-level={reply.level}>
        <div className="flex min-w-0 flex-col gap-3">
          {reply.subtitle && (
            <p className="m-0 flex items-center gap-1.5 text-[12.5px] text-muted-foreground" data-quality-subtitle="">
              <ShieldCheck aria-hidden="true" className="size-3.5 text-primary" />{reply.subtitle}
            </p>
          )}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5" role="group" aria-label="Key figures">
            {reply.kpis.slice(0, 5).map((k) => <KpiTile key={k.key} kpi={k} labels={shownLabels} />)}
          </div>
          {reply.items_note && <p className={cn(NOTE, 'm-0')} data-quality-related="">{reply.items_note}</p>}
          {reply.available === false ? (
            <div className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-[13px] text-muted-foreground" data-quality-unavailable="">
              Data unavailable - {reply.missing?.reason ?? 'no records for this scope.'}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
              {charts.map((c, i) => (
                <InsightChartCard key={c.key} chart={c} labels={shownLabels} hint={hint(c)} onPick={(k) => pick(c, k)}
                  wide={charts.length % 2 === 1 && i === charts.length - 1} />
              ))}
            </div>
          )}
          {(reply.notes ?? []).map((n) => <p key={n} className={cn(NOTE, 'm-0')} data-quality-note="">{n}</p>)}
        </div>
        <div className="flex min-w-0 flex-col gap-3">
          {!!reply.detail?.length && (
            <section className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" aria-label="The record" data-quality-detail="">
              <span className={CAPTION}>{at.record}</span>
              <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-[12px]">
                {reply.detail.map((d) => (
                  <div key={d.label} className="contents">
                    <dt className="text-muted-foreground">{d.label}</dt>
                    <dd className="m-0 min-w-0 break-words text-foreground">{d.value.replace(/T(\d\d:\d\d):\d\d$/, ' $1')}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {!!reply.items.length && (
            <ListSection title={reply.items_title || 'Details'} name="items">
              {reply.items.map((it) => {
                const drills = it.level === 'code' || it.level === 'record'
                return (
                  <ListRow key={it.key} name={`item-${it.key}`} label={it.label} sub={it.sub}
                    value={it.value != null ? it.text : it.text && it.text !== '-' ? it.text : null}
                    onPick={drills ? () => pickItem(it.level, it.key) : undefined} />
                )
              })}
            </ListSection>
          )}
          {!!reply.lifecycle?.length && (
            <ListSection title="Drill across: on this page" name="lifecycle">
              {reply.lifecycle.map((l) => (
                <ListRow key={l.label} name={`lifecycle-${l.params.stage}`} label={l.label}
                  onPick={() => { onClose(); onStage(scopeWith(scope, l.params), (l.params.stage as LifecycleStageKey) || at.stage) }} />
              ))}
            </ListSection>
          )}
          <ThroughLinks links={reply.through} onLeave={onClose} />
        </div>
      </div>
    )
  }

  return (
    <InsightDialog name="quality" title={reply?.title && reply.stage === at.stage ? reply.title : stageName} crumbs={crumbs}
      canBack={!!back.length} onBack={goBack} onClose={onClose} error={error} onRetry={() => setTries((n) => n + 1)}
      ready={ready} tools={stages} asOf={dayOf(reply?.source?.as_of)}>
      {body}
    </InsightDialog>
  )
}
