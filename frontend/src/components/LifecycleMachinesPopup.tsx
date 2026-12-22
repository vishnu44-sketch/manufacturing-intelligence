// 22-Dec (owner's request item 3): machine maintenance prediction on the Product Lifecycle page - a second dialog on top
// of the Production stage popup (GET /api/lifecycle/v2/machines, portal/lifecycle_machines.py):
//   all machines  KPI tiles (machines, running, at risk, anomalies, most likely failure, plant health), health per
//                 machine, what may fail (donut), the readings mix, alarms per month; one card per machine;
//   machine       its runs (fault probability and anomaly score run by run), the failure types, run hours per month,
//                 the runs / anomalies lists and the production orders its work centre ran;
//   run           the readings while running with the anomaly / fault points, the model scores, the failure types,
//                 the anomalies and the service events;
//   anomaly       the same run with the anomaly window shaded and the normal value, the score, deviation and review.
// Drills: DOWN = a bar / point / card / row; UP = a crumb or Back; ACROSS = another machine, or a production order of
// the work centre (the Lifecycle page's Production stage for that order); THROUGH = Machine Health / Knowledge graph.
import { Activity, Gauge } from 'lucide-react'
import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { lifecycleInsightApi } from '../lifecycleInsightApi'
import type { MachineCard, MachineParams, MachinesReply } from '../lifecycleInsightTypes'
import type { LifecycleStageKey } from '../lifecycleTypes'
import { KpiTile, NOTE } from './LifecycleParts'
import { type Crumb, CHIP, InsightChartCard, InsightDialog, type Labels, ListRow, ListSection, ThroughLinks } from './LifecycleInsightParts'
import { type LifecycleScope, dayOf, scopeWith } from './lifecycleData'

const STATUS_TONE: Record<MachineCard['status'], 'act' | 'watch' | 'ok' | null> = { act: 'act', watch: 'watch', ok: 'ok', no_data: null }
const pct = (v: number | null | undefined) => (v == null ? '-' : `${v.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %`)
const when = (v: string | null | undefined) => (v ?? '').replace('T', ' ').slice(0, 16)

export interface MachinesPopupProps {
  scope: LifecycleScope
  start?: MachineParams
  labels?: Labels
  onClose: () => void
  onStage: (scope: LifecycleScope, stage: LifecycleStageKey) => void // drill across to a production order on this page
}

export default function LifecycleMachinesPopup({ scope, start, labels, onClose, onStage }: MachinesPopupProps) {
  const [at, setAt] = useState<MachineParams>(start ?? {})
  const [back, setBack] = useState<MachineParams[]>([])
  const [reply, setReply] = useState<MachinesReply | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const key = JSON.stringify([at, scope.from, scope.to, tries])

  useEffect(() => {
    let gone = false
    setReply(null)
    setError('')
    lifecycleInsightApi.machines(at, scope)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The machine data cannot be read right now.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key holds the drill, the dates and the retries
  }, [key])

  function go(next: MachineParams) {
    setBack((b) => [...b, at])
    setAt(next)
  }
  function goBack() {
    const prev = back[back.length - 1]
    if (!prev) return
    setBack(back.slice(0, -1))
    setAt(prev)
  }

  const level = reply?.level ?? (at.alarm ? 'alarm' : at.run ? 'run' : at.machine ? 'machine' : 'all')
  const machine = at.machine || reply?.focus?.machine_id || reply?.runs?.[0]?.machine_id || ''
  const run = at.run || reply?.focus?.run_id || ''
  const crumbs: Crumb[] = [{ label: 'All machines', go: level === 'all' ? null : () => go({}) }]
  if (machine && level !== 'all') crumbs.push({ label: machine, go: level === 'machine' ? null : () => go({ machine }) })
  if (run && (level === 'run' || level === 'alarm')) crumbs.push({ label: `Run ${run}`, go: level === 'run' ? null : () => go({ machine, run }) })
  if (level === 'alarm' && at.alarm) crumbs.push({ label: `Anomaly ${at.alarm}`, go: null })

  const drill = (kind: string | null, k: string) => {
    if (kind === 'machine') go({ machine: k })
    else if (kind === 'run') go({ machine, run: k })
    else if (kind === 'alarm') go({ machine, run, alarm: k })
  }
  const shownLabels = reply?.basis_labels ?? labels
  const ready = !!reply && reply.ready !== false && !!reply.level

  let side = null
  if (ready && reply) {
    const others = reply.machines.filter((m) => m.machine_id !== machine)
    side = (
      <div className="flex min-w-0 flex-col gap-3">
        {level === 'all' && (
          <ListSection title="Machines (click one)" name="machines">
            {reply.machines.map((m) => (
              <ListRow key={m.machine_id} name={`machine-${m.machine_id}`} tone={STATUS_TONE[m.status]}
                label={`${m.machine_id} ${m.machine_name}`}
                sub={`${m.status_text} · ${m.runs} runs, ${m.run_hours.toLocaleString('en-IN')} h · ${m.alarms} anomalies (${m.open_alarms} open)`
                  + (m.likely_failure ? ` · may fail: ${m.likely_failure.failure_type}` : '')}
                value={pct(m.health_score)} onPick={() => go({ machine: m.machine_id })} />
            ))}
          </ListSection>
        )}
        {level !== 'all' && !!others.length && (
          <section className="flex min-w-0 flex-col gap-1" aria-label="Other machines" data-insight-across="machines">
            <span className={cn(NOTE, 'm-0 font-semibold')}>Drill across: other machines</span>
            <div className="flex flex-wrap gap-1">
              {others.map((m) => (
                <button key={m.machine_id} type="button" className={CHIP} data-across-machine={m.machine_id}
                  title={m.status_text} onClick={() => go({ machine: m.machine_id })}>
                  <Gauge aria-hidden="true" className="size-3" />{m.machine_id}<b className="font-semibold text-heading">{pct(m.health_score)}</b>
                </button>
              ))}
            </div>
          </section>
        )}
        {level === 'alarm' && reply.focus && (
          <ListSection title="This anomaly" name="focus">
            <ListRow name="focus" label={`${when(reply.focus.start_time)} to ${when(reply.focus.end_time).slice(11)}`}
              sub={`${reply.focus.readings} readings · ${reply.focus.top_input_label ?? 'reading'} ${pct(reply.focus.deviation_pct)} from normal · `
                + `${reply.focus.status}${reply.focus.review?.verdict ? ` · review: ${reply.focus.review.verdict}` : ' · not reviewed yet'}`}
              value={reply.focus.max_anomaly_score?.toFixed(3)} />
          </ListSection>
        )}
        {!!reply.failures?.length && level !== 'all' && (
          <ListSection title="What may fail" name="failures">
            {reply.failures.slice(0, 6).map((f) => (
              <ListRow key={f.failure_type} name={`failure-${f.failure_type}`} label={f.failure_type}
                sub={`${f.source} · ${f.readings} readings${f.avg_probability_pct != null ? ` · average ${pct(f.avg_probability_pct)}` : ''}`}
                value={f.max_probability_pct != null ? pct(f.max_probability_pct) : null} />
            ))}
          </ListSection>
        )}
        {(level === 'machine' || level === 'run') && !!reply.alarms?.length && (
          <ListSection title={`Anomalies (${reply.alarms.length})`} name="alarms">
            {reply.alarms.slice(0, 12).map((a) => (
              <ListRow key={a.alarm_id} name={`alarm-${a.alarm_id}`} tone={a.review ? 'ok' : 'act'}
                label={`${a.alarm_id} · ${when(a.start_time)}`}
                sub={`${a.top_input_label ?? 'reading'} ${pct(a.deviation_pct)} from normal · ${a.status}${a.review?.verdict ? ` · ${a.review.verdict}` : ' · open'}`}
                value={a.max_anomaly_score?.toFixed(3)} onPick={() => go({ machine: a.machine_id, run: a.run_id, alarm: a.alarm_id })} />
            ))}
          </ListSection>
        )}
        {level === 'machine' && !!reply.runs?.length && (
          <ListSection title={`Runs (${reply.runs.length}, newest first)`} name="runs">
            {reply.runs.slice(0, 12).map((r) => (
              <ListRow key={r.run_id} name={`run-${r.run_id}`} tone={r.flagged_readings || r.alarms ? 'act' : r.unusual_readings ? 'watch' : 'ok'}
                label={`${r.run_id} · ${when(r.run_start)}`}
                sub={`${r.product_code ?? '-'} · ${r.readings} readings · ${r.flagged_readings} fault flags · ${r.unusual_readings} unusual`}
                value={r.max_fault_probability != null ? pct(r.max_fault_probability * 100) : null}
                onPick={() => go({ machine: r.machine_id, run: r.run_id })} />
            ))}
          </ListSection>
        )}
        {(level === 'run' || level === 'alarm') && !!reply.events?.length && (
          <ListSection title="Service events in the run" name="events">
            {reply.events.slice(0, 8).map((e) => (
              <ListRow key={e.event_id} name={`event-${e.event_id}`} label={`${when(e.event_time)} · ${e.event_type}`} sub={e.outcome} />
            ))}
          </ListSection>
        )}
        {level === 'machine' && reply.orders && (
          <ListSection title={reply.orders.work_centre ? `Drill across: production orders on ${reply.orders.work_centre.code}` : 'Production orders'} name="orders">
            {reply.orders.missing && <p className={cn(NOTE, 'm-0')} data-orders-missing="">{reply.orders.missing}</p>}
            {reply.orders.items.map((o) => (
              <ListRow key={`${o.order_no}-${o.run_start}`} name={`order-${o.order_no}`} label={`${o.order_no} · ${o.item_code}`}
                sub={`${o.order_level} · ${when(o.run_start)} · good ${o.good_qty ?? '-'} of ${o.input_qty ?? '-'}, scrap ${o.scrap_qty ?? 0}`}
                onPick={() => { onClose(); onStage(scopeWith(scope, { order_no: o.order_no }), 'production') }} />
            ))}
          </ListSection>
        )}
        <ThroughLinks links={reply.through} onLeave={onClose} />
      </div>
    )
  }

  const hint = (kind: string | null) => (kind === 'machine' ? 'Click a machine to drill down.' : kind === 'run' ? 'Click a run to see its readings.'
    : kind === 'alarm' ? 'Click a marked point to open the anomaly.' : undefined)

  return (
    <InsightDialog name="machines" title={`Machine health and failure prediction${reply?.title && level !== 'all' ? ` · ${reply.title}` : ''}`}
      crumbs={crumbs} canBack={!!back.length} onBack={goBack} onClose={onClose} error={error} onRetry={() => setTries((n) => n + 1)}
      ready={ready} asOf={dayOf(reply?.as_of)}>
      <div className="grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]" data-machines-level={level}>
        <div className="flex min-w-0 flex-col gap-3">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6" role="group" aria-label="Key figures">
            {(reply?.kpis ?? []).slice(0, 6).map((k) => <KpiTile key={k.key} kpi={k} labels={shownLabels} />)}
          </div>
          {reply?.missing && <p className={cn(NOTE, 'm-0')} data-machines-missing="">Data unavailable - {reply.missing.reason}</p>}
          <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            {(reply?.charts ?? []).map((c) => (
              <InsightChartCard key={c.key} chart={c} labels={shownLabels} wide={c.type === 'readings'}
                hint={'drill' in c ? hint(c.drill) : undefined} onPick={(k) => drill('drill' in c ? c.drill : null, k)} />
            ))}
          </div>
          {(reply?.notes ?? []).map((n) => (
            <p key={n} className={cn(NOTE, 'm-0 flex items-start gap-1.5')} data-machines-note=""><Activity aria-hidden="true" className="mt-0.5 size-3 flex-none" />{n}</p>
          ))}
        </div>
        {side}
      </div>
    </InsightDialog>
  )
}
