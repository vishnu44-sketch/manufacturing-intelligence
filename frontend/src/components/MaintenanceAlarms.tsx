// 15-Dec: the Isolation Forest's alarms on the Machine Health page (/maintenance) and the technician's review of one.
// An alarm = 3 or more unusual readings in a row in one run. A technician looks at it and says what it was: "Confirm
// fault" with a cause (the causes known so far are offered), or "False alarm" - POST /api/maintenance/review (any
// signed-in user; a new review replaces the old one). The confirmed causes are learned at the next ML run (the
// "Random Forest + reviews" model), the false alarms teach the Isolation Forest more of normal. SIMULATED demo data;
// the reviews made by the demo seed are marked "demo".
// - AlarmsView: the list (open / reviewed / all, and one machine or every machine), newest first.
// - RunAlarms: the alarms of one run (the run view), with the same review buttons.
import { CircleCheck, Siren, ThumbsDown, X } from 'lucide-react'
import { type FormEvent, useEffect, useId, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { maintenanceApi } from '../maintenanceApi'
import type {
  AlarmFilter, MaintenanceAlarm, MaintenanceAlarms, MaintenanceMachine, ReviewVerdict,
} from '../maintenanceTypes'
import { Link } from '../router'
import {
  CAUSE_MAX, STATUS_UNKNOWN, deviationText, faultName, isFault, maintenancePath, periodText, reviewText, statusText,
  statusVariant, timeText,
} from './maintenanceData'
import { CAPTION, Empty, ErrorBox, NOTE, PATH_LINK, Panel, count } from './maintenanceParts'

const LABEL = 'flex min-w-0 flex-col gap-1 text-[12px] font-medium text-heading'
const SELECT = 'h-8 rounded-md border border-input bg-card px-2 text-[13px] text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring/40'
const NOTE_MAX = 500

// ------------------------------------------------------------------------------------------------ the review form

/** The review of one alarm: the verdict chosen with the buttons, the cause (confirmed only) and a note. */
function ReviewForm({ alarm, verdict, causes, onCancel, onSaved }: {
  alarm: MaintenanceAlarm; verdict: ReviewVerdict; causes: string[]; onCancel: () => void; onSaved: (message: string) => void
}) {
  const [cause, setCause] = useState(alarm.review?.verdict === 'confirmed' ? alarm.review.cause : '')
  const [note, setNote] = useState(alarm.review?.note ?? '')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const listId = useId()
  const confirmed = verdict === 'confirmed'
  const suggestions = [...new Set(causes.map((c) => c.trim()).filter(Boolean))]

  function submit(event: FormEvent) {
    event.preventDefault()
    setProblem('')
    const text = cause.trim()
    if (confirmed && !text) return setProblem('Write the cause the technician found (or pick one of the known causes).')
    if (confirmed && text.length > CAUSE_MAX) return setProblem(`The cause can be at most ${CAUSE_MAX} characters.`)
    setBusy(true)
    maintenanceApi.review({ alarm_id: alarm.alarm_id, verdict, cause: confirmed ? text : '', note: note.trim() })
      .then((reply) => {
        if (reply.error) return setProblem(reply.error)
        onSaved(confirmed ? `Saved: alarm ${alarm.alarm_id} confirmed as "${text}".` : `Saved: alarm ${alarm.alarm_id} marked as a false alarm.`)
      })
      .catch((err) => { if (!(err instanceof AuthError)) setProblem(problemText(err, "The review can't be saved right now.")) })
      .finally(() => setBusy(false))
  }

  return (
    <form onSubmit={submit} aria-label={confirmed ? `Confirm fault ${alarm.alarm_id}` : `False alarm ${alarm.alarm_id}`}
      className="flex min-w-0 flex-col gap-2.5 rounded-lg border border-border bg-muted px-3.5 py-3" data-review-form={verdict}>
      <p className={cn(NOTE, 'm-0')}>
        {confirmed
          ? 'What did the technician find? The cause is learned at the next ML run once it has enough reviewed readings.'
          : 'Nothing was wrong with the machine: these readings are added to what the Isolation Forest learns as normal at the next ML run.'}
      </p>
      {confirmed && (
        <>
          <label className={LABEL}>
            Cause
            <Input className="h-9" value={cause} onChange={(e) => setCause(e.target.value)} list={listId} maxLength={CAUSE_MAX}
              placeholder="e.g. Bearing wear" />
          </label>
          <datalist id={listId}>{suggestions.map((c) => <option key={c} value={c} />)}</datalist>
          {suggestions.length > 0 && (
            <div role="group" aria-label="Known causes" className="flex flex-wrap items-center gap-1.5">
              <span className={CAPTION}>Known causes</span>
              {suggestions.slice(0, 8).map((c) => (
                <Button key={c} type="button" size="xs" variant={cause.trim() === c ? 'default' : 'outline'} onClick={() => setCause(c)}>{c}</Button>
              ))}
            </div>
          )}
        </>
      )}
      <label className={LABEL}>
        Note (optional)
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={NOTE_MAX} rows={2}
          placeholder={confirmed ? 'e.g. Spindle bearing noisy, replaced' : 'e.g. Operator changed the coolant, readings fine'} />
      </label>
      {problem && <p className="m-0 text-[12.5px] text-destructive" role="alert">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={busy}>{busy ? 'Saving…' : 'Save review'}</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}><X aria-hidden="true" />Cancel</Button>
      </div>
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ one alarm

/** One alarm: where and when, what is off, its status and review, and the review buttons. */
export function AlarmItem({ alarm, causes, onSaved, showRun = true }: {
  alarm: MaintenanceAlarm; causes: string[]; onSaved: (message: string) => void; showRun?: boolean
}) {
  const [verdict, setVerdict] = useState<ReviewVerdict | null>(null)
  const why = deviationText(alarm.top_input_label, alarm.deviation_pct)
  const review = alarm.review
  return (
    <li data-alarm={alarm.alarm_id} className={cn('flex min-w-0 flex-col gap-2 rounded-lg border border-border border-l-4 px-3.5 py-3',
      review ? 'border-l-border' : alarm.status === STATUS_UNKNOWN ? 'border-l-destructive' : 'border-l-warning')}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Siren aria-hidden="true" className="size-4 flex-none text-muted-foreground" />
        <span className="font-semibold text-heading">Alarm {alarm.alarm_id}</span>
        <Badge variant={statusVariant(alarm.status)} data-alarm-status={alarm.status}>{statusText(alarm.status, alarm.named_fault)}</Badge>
        {alarm.in_test && <Badge variant="info">Held-out test run</Badge>}
        {review
          ? <Badge variant={review.verdict === 'confirmed' ? 'success' : 'secondary'} data-alarm-review={review.verdict}>{reviewText(review)}</Badge>
          : <Badge variant="outline" data-alarm-open="">Open - not reviewed</Badge>}
        {review?.demo && <Badge variant="warning" data-alarm-demo="">demo</Badge>}
      </div>
      <div className="text-[12.5px] text-muted-foreground">
        {showRun && <>Run <Link to={maintenancePath({ run: alarm.run_id })} className={PATH_LINK}>{alarm.run_id}</Link> · </>}
        {alarm.machine_name ? `${alarm.machine_name} (${alarm.machine_id})` : alarm.machine_id}
        {alarm.product_code ? ` · SAP code ${alarm.product_code}` : ''}
        {' '}· {periodText(alarm.start_time, alarm.end_time)} · {count(alarm.readings)} readings
      </div>
      {why && <div className="text-[13.5px] font-medium text-foreground" data-alarm-why="">{why}</div>}
      {alarm.named_fault && isFault(alarm.named_fault) && (
        <div className="text-[12.5px] text-muted-foreground">The Random Forest names it: {faultName(alarm.named_fault).toLowerCase()}</div>
      )}
      {review && (
        <div className="text-[12px] text-muted-foreground" data-alarm-reviewed="">
          Reviewed{review.reviewed_by ? ` by ${review.reviewed_by}` : ''}{review.reviewed_at ? ` · ${timeText(review.reviewed_at)}` : ''}
          {review.note ? ` · "${review.note}"` : ''}
        </div>
      )}
      {verdict ? (
        <ReviewForm alarm={alarm} verdict={verdict} causes={causes} onCancel={() => setVerdict(null)}
          onSaved={(message) => { setVerdict(null); onSaved(message) }} />
      ) : (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={`Review alarm ${alarm.alarm_id}`}>
          {review && <span className={cn(CAPTION, 'mr-1')}>Change the review</span>}
          <Button type="button" size="xs" variant="outline" onClick={() => setVerdict('confirmed')}>
            <CircleCheck aria-hidden="true" />Confirm fault
          </Button>
          <Button type="button" size="xs" variant="outline" onClick={() => setVerdict('false_alarm')}>
            <ThumbsDown aria-hidden="true" />False alarm
          </Button>
        </div>
      )}
    </li>
  )
}

/** The 'Saved ...' line after a review. */
function Saved({ text }: { text: string }) {
  return text ? <p role="status" className="m-0 text-[12.5px] font-medium text-success" data-review-saved="">{text}</p> : null
}

// ------------------------------------------------------------------------------------------------ the list

const FILTERS: { value: AlarmFilter; label: string }[] = [
  { value: 'open', label: 'Open' }, { value: 'reviewed', label: 'Reviewed' }, { value: 'all', label: 'All' },
]

/** Every alarm: open (no review yet) / reviewed / all, of every machine or of one. */
export function AlarmsView({ machines, onReviewed }: { machines: MaintenanceMachine[]; onReviewed?: () => void }) {
  const [status, setStatus] = useState<AlarmFilter>('open')
  const [machine, setMachine] = useState('')
  const [reply, setReply] = useState<{ key: string; alarms: MaintenanceAlarms } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [saved, setSaved] = useState('')
  const key = `${status}|${machine}`

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.alarms({ status, machine: machine || undefined })
      .then((alarms) => { if (!gone) setReply({ key, alarms }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The alarms could not be read - please try again.')) })
    return () => { gone = true }
  }, [key, status, machine, tries])

  // after a save the list stays on screen while it is read again (same filter: no flicker)
  const shown = reply?.key === key ? reply.alarms : null
  return (
    <Panel title="Alarms" label="Alarms"
      note={<>An alarm: 3 or more unusual readings in a row in one run (simulated). A technician reviews it - a confirmed
        fault with its cause, or a false alarm - and the next ML run learns from the reviews.</>}>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <span className={CAPTION}>Show</span>
          <Segmented aria-label="Show alarms">
            {FILTERS.map((f) => (
              <SegmentedItem key={f.value} pressed={status === f.value} onClick={() => setStatus(f.value)} data-alarm-filter={f.value}>
                {f.label}
              </SegmentedItem>
            ))}
          </Segmented>
        </div>
        <label className={LABEL}>
          Machine
          <select className={SELECT} value={machine} onChange={(e) => setMachine(e.target.value)}>
            <option value="">Every machine</option>
            {machines.map((m) => <option key={m.machine_id} value={m.machine_id}>{m.machine_name} ({m.machine_id})</option>)}
          </select>
        </label>
      </div>
      <Saved text={saved} />
      {error ? <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
        : !shown ? (
          <div className="flex flex-col gap-2" aria-hidden="true">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-24 rounded-lg" />)}</div>
        ) : shown.error ? <ErrorBox>{shown.error}</ErrorBox>
        : !shown.alarms.length ? (
          <Empty>{status === 'open' ? 'No open alarms - every alarm here has a review.' : status === 'reviewed' ? 'No reviewed alarms yet.' : 'No alarms.'}</Empty>
        ) : (
          <>
            <p className={cn(NOTE, 'm-0')} aria-live="polite">
              {count(shown.alarms.length)} alarm{shown.alarms.length === 1 ? '' : 's'}{shown.alarms.length >= 300 ? ' (the newest 300)' : ''}
            </p>
            <ul className="m-0 flex list-none flex-col gap-2.5 p-0" aria-label="Alarm list">
              {shown.alarms.map((a) => (
                <AlarmItem key={a.alarm_id} alarm={a} causes={shown.causes ?? []}
                  onSaved={(message) => { setSaved(message); setTries((n) => n + 1); onReviewed?.() }} />
              ))}
            </ul>
          </>
        )}
    </Panel>
  )
}

/** The alarms of one run (the run view), with the review buttons; after a save the run is read again. */
export function RunAlarms({ alarms, causes, onSaved }: { alarms: MaintenanceAlarm[]; causes: string[]; onSaved: () => void }) {
  const [saved, setSaved] = useState('')
  return (
    <Panel title="Alarms in this run" label="Alarms in this run"
      note="3 or more unusual readings in a row (simulated). Review them as a technician would.">
      <Saved text={saved} />
      {!alarms.length ? <Empty>No alarm in this run.</Empty> : (
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0" aria-label="Run alarms">
          {alarms.map((a) => (
            <AlarmItem key={a.alarm_id} alarm={a} causes={causes} showRun={false}
              onSaved={(message) => { setSaved(message); onSaved() }} />
          ))}
        </ul>
      )}
    </Panel>
  )
}
