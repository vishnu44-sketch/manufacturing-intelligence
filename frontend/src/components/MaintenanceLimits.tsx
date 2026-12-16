// 15-Dec: "Limits and how we handle them" on the Machine Health page (/maintenance) - the 4 limits of the Isolation
// Forest in plain words, each with what the page does about it (only shown when the reply carries the anomaly results).
// 1. It says "unusual", not why -> the input furthest from normal ('Torque 40.2 % above normal').
// 2. False alarms -> an alarm needs 3 unusual readings in a row, and the alarm level is a choice: the table of the 5
//    levels with their held-out results (the chosen one highlighted), with small bars as a chart.
// 3. A new fault has no name -> the technician's reviews: counts, the causes and whether they are learned, and the
//    'Random Forest + reviews' model's result once there is one.
// 4. The data is simulated -> what the plant would need to give (MaintenanceRealData.tsx).
import { BellRing, Database, ScanSearch, Tag } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import type {
  MaintenanceAlarmLevel, MaintenanceAnomaly, MaintenanceReviews, MaintenanceReviewsModel,
} from '../maintenanceTypes'
import { faultName } from './maintenanceData'
import { CAPTION, Empty, NOTE, Panel, SimulatedTag, TILE, count, pct } from './maintenanceParts'
import MaintenanceRealData from './MaintenanceRealData'

/** The fewest reviewed readings a cause needs to be learned (the ML's rule). */
const LEARN_AT = 8

function Limit({ n, icon: Icon, title, how, children }:
  { n: number; icon: typeof Tag; title: string; how: string; children: ReactNode }) {
  return (
    <section aria-label={`Limit ${n}: ${title}`} data-limit={n} className="flex min-w-0 flex-col gap-3 border-t border-border pt-4 first:border-t-0 first:pt-0">
      <div className="flex items-start gap-3">
        <span aria-hidden="true" className="flex size-9 flex-none items-center justify-center rounded-xl bg-primary-soft text-primary">
          <Icon className="size-[18px]" />
        </span>
        <div className="min-w-0">
          <h3 className="m-0 text-[14.5px] font-semibold text-heading">{n}. {title}</h3>
          <p className="m-0 mt-0.5 text-[13px] leading-relaxed text-foreground"><b>How we handle it:</b> {how}</p>
        </div>
      </div>
      {children}
    </section>
  )
}

/** A share 0..100 as a thin bar with its number (the small chart of the alarm-level table). */
function Bar({ value, tone }: { value: number | null | undefined; tone: 'bad' | 'good' }) {
  const width = Number.isFinite(value) ? Math.max(0, Math.min(100, value as number)) : 0
  return (
    <span className="flex min-w-[110px] items-center gap-2">
      <span aria-hidden="true" className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary">
        <span className={cn('block h-full rounded-full', tone === 'bad' ? 'bg-warning' : 'bg-success')} style={{ width: `${width}%` }} />
      </span>
      <span className="w-12 text-right tabular-nums">{pct(value)}</span>
    </span>
  )
}

const ofRuns = (part: number | null | undefined, whole: number | null | undefined) => `${count(part)} of ${count(whole)}`

function LevelTable({ levels }: { levels: MaintenanceAlarmLevel[] }) {
  const rows = [...levels].sort((a, b) => (a.percentile ?? 0) - (b.percentile ?? 0))
  return (
    <Table aria-label="Alarm levels" containerClassName="rounded-lg border border-border">
      <TableHeader>
        <TableRow>
          <TableHead>Alarm level</TableHead>
          <TableHead>False alarms (normal readings)</TableHead>
          <TableHead>Unusual caught (fault readings)</TableHead>
          <TableHead>Fault runs alarmed</TableHead>
          <TableHead>Unknown-fault runs alarmed</TableHead>
          <TableHead>Normal runs alarmed</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((l) => (
          <TableRow key={l.level} data-level={l.level} data-chosen={l.chosen ? '' : undefined} aria-current={l.chosen ? 'true' : undefined}
            className={cn(l.chosen && 'bg-primary-soft! font-semibold')}>
            <TableCell>
              <span className="flex flex-wrap items-center gap-1.5">
                {l.level}
                <span className="font-normal text-muted-foreground">({l.percentile}%)</span>
                {l.chosen && <Badge variant="default">Chosen</Badge>}
              </span>
            </TableCell>
            <TableCell><Bar value={l.false_alarm_pct} tone="bad" /></TableCell>
            <TableCell><Bar value={l.unusual_caught_pct} tone="good" /></TableCell>
            <TableCell className="tabular-nums">{ofRuns(l.fault_runs_alarmed, l.fault_runs)}</TableCell>
            <TableCell className="tabular-nums">{ofRuns(l.unknown_runs_alarmed, l.unknown_runs)}</TableCell>
            <TableCell className="tabular-nums">{ofRuns(l.normal_runs_alarmed, l.normal_runs)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function Stat({ label, value, data }: { label: string; value: ReactNode; data: string }) {
  return (
    <li className={TILE} data-review-stat={data}>
      <span className={CAPTION}>{label}</span>
      <span className="mt-1 text-[20px] leading-tight font-semibold text-heading tabular-nums">{value}</span>
    </li>
  )
}

function ReviewsModel({ model }: { model: MaintenanceReviewsModel | null }) {
  if (!model) {
    return (
      <Empty>
        No "Random Forest + reviews" model yet. It is trained at the next ML run once a confirmed cause has at least
        {' '}{LEARN_AT} reviewed readings.
      </Empty>
    )
  }
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3.5 py-3" data-reviews-model="">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-heading">{model.model || 'Random Forest + reviews'}</span>
        <Badge variant="secondary">Not the chosen model - shown for comparison</Badge>
      </div>
      <p className="m-0 text-[13px] text-foreground">
        Trained on the Random Forest's training readings plus the confirmed reviews; checked on {count(model.test_runs)} held-out
        runs: accuracy {pct(model.accuracy_pct)}, false alarms {pct(model.false_flag_pct)}
        {Number.isFinite(model.unknown_named_pct) ? <>, and it now <b>names {pct(model.unknown_named_pct)} of the unknown-fault readings</b></> : null}.
      </p>
      {(model.learned_causes ?? []).length > 0 && (
        <p className="m-0 text-[12.5px] text-muted-foreground">Learned causes: {model.learned_causes.join(', ')}</p>
      )}
      {(model.faults ?? []).length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label="Reviews model faults">
          {model.faults.map((f) => (
            <li key={f.failure_type}><Badge variant="outline" className="tabular-nums">{faultName(f.failure_type)} {pct(f.recall_pct)} caught</Badge></li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ReviewLoop({ reviews }: { reviews: MaintenanceReviews | null | undefined }) {
  if (!reviews) return <Empty>No reviews yet.</Empty>
  return (
    <>
      <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0 @min-[760px]:grid-cols-5" aria-label="Reviews">
        <Stat data="total" label="Reviews" value={count(reviews.total)} />
        <Stat data="confirmed" label="Confirmed faults" value={count(reviews.confirmed)} />
        <Stat data="false-alarms" label="False alarms" value={count(reviews.false_alarms)} />
        <Stat data="open" label="Open alarms" value={count(reviews.open_alarms)} />
        <Stat data="waiting" label="Waiting for the next training" value={count(reviews.waiting_for_training)} />
      </ul>
      {(reviews.causes ?? []).length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className={CAPTION}>Causes the technicians named</span>
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Causes">
            {reviews.causes.map((c) => (
              <li key={c.cause} data-cause={c.cause} className="flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12.5px]">
                <span className="font-semibold text-heading">{c.cause}</span>
                <span className="text-muted-foreground tabular-nums">{count(c.readings)} readings</span>
                {c.learned
                  ? <Badge variant="success">Learned</Badge>
                  : <Badge variant="secondary">{c.readings >= LEARN_AT ? 'Learned at the next training' : `Needs ${LEARN_AT} readings`}</Badge>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <ReviewsModel model={reviews.reviews_model} />
    </>
  )
}

export function LimitsSection({ anomaly, levels, reviews }: {
  anomaly: MaintenanceAnomaly; levels: MaintenanceAlarmLevel[]; reviews: MaintenanceReviews | null | undefined
}) {
  const repeat = anomaly.repeat_needed || 3
  return (
    <Panel title="Limits and how we handle them" label="Limits and how we handle them"
      action={<SimulatedTag />}
      note="No model is perfect. These are the four limits of the Isolation Forest that matter on the shop floor, and what this page does about each.">
      <div className="flex min-w-0 flex-col gap-5">
        <Limit n={1} icon={ScanSearch} title="It says a reading is unusual, not why"
          how="for every unusual reading we show the input that is furthest from its normal value - e.g. 'Torque 40.2 % above normal' - so the technician knows where to look first.">
          <p className={cn(NOTE, 'm-0')}>
            "Normal" is the middle value of the readings the maintenance log calls normal. The input with the biggest
            step away from it (measured against its usual spread) is named, with how far it is above or below normal.
            It points to the symptom, not the root cause.
          </p>
        </Limit>

        <Limit n={2} icon={BellRing} title="It can raise false alarms"
          how={`one odd reading is not an alarm: an alarm needs ${repeat} unusual readings in a row in one run. And the alarm level is a choice: more sensitive catches more, but cries wolf more often.`}>
          {!levels.length ? <Empty>No alarm levels yet.</Empty> : (
            <>
              <LevelTable levels={levels} />
              <p className={cn(NOTE, 'm-0')}>
                Held-out readings and runs (never used in training). False alarms: normal readings flagged as unusual.
                Unusual caught: fault readings flagged. A run is alarmed when it has {repeat} or more unusual readings in a row.
              </p>
            </>
          )}
        </Limit>

        <Limit n={3} icon={Tag} title="A new fault has no name"
          how="a technician reviews each alarm and records the cause, or marks it a false alarm. At the next ML run the confirmed causes become new classes of a second model, 'Random Forest + reviews', and the false alarms teach the Isolation Forest more of normal.">
          <ReviewLoop reviews={reviews} />
        </Limit>

        <Limit n={4} icon={Database} title="The data here is simulated"
          how="the machines, readings, faults and reviews are made up to show the method. For real use the plant needs to give its own data.">
          <MaintenanceRealData />
        </Limit>
      </div>
    </Panel>
  )
}
