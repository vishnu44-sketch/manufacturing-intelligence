// 15-Dec: the Isolation Forest on the Machine Health page (/maintenance), in plain words - only when the reply carries it
// (an older ML run sends no 'anomaly' key and the page looks as before). SIMULATED demo data, as the rest of the page.
// - "Two models, side by side": the Random Forest card (the page's model card: it names the 4 known faults) next to
//   the Isolation Forest card: it learns what normal readings look like and flags the unusual ones - no fault labels
//   needed - with its held-out result at the chosen alarm level (unknown-fault readings caught, known-fault readings
//   caught, false alarms, alarms on normal runs) and the key message: on the new fault the Random Forest was never
//   taught, it called most readings normal; the Isolation Forest caught them.
// - A machine's reading counts by status (Normal / Known fault / Unknown problem) and its alarms (the machine cards).
// - The selected reading's status, score and the input furthest from normal (the run's reading panel).
import { Radar, ScanSearch, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import type { MaintenanceAnomaly, MaintenanceMachine, MaintenanceReading } from '../maintenanceTypes'
import {
  STATUS_KNOWN, STATUS_NORMAL, STATUS_UNKNOWN, deviationText, shareText, statusText, statusVariant,
} from './maintenanceData'
import { CAPTION, NOTE, Panel, SimulatedTag, TILE, count, pct } from './maintenanceParts'

const share = (part: number | null | undefined, whole: number | null | undefined) =>
  (Number.isFinite(part) && Number.isFinite(whole) && (whole as number) > 0 ? ((part as number) / (whole as number)) * 100 : null)

function Tile({ label, value, sub, data }: { label: string; value: string; sub: ReactNode; data: string }) {
  return (
    <li className={TILE} data-if-tile={data}>
      <span className={CAPTION}>{label}</span>
      <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{sub}</span>
    </li>
  )
}

/** The Isolation Forest's held-out result at the chosen alarm level. */
export function IsolationForestCard({ anomaly }: { anomaly: MaintenanceAnomaly }) {
  const t = anomaly.test
  const level = anomaly.level
  return (
    <Panel title={`${anomaly.model || 'Isolation Forest'}: spots the unusual`} label="Isolation Forest"
      note={<>
        Learns what normal readings look like - from {count(anomaly.trained_on_readings)} readings the maintenance log
        calls normal - and flags a reading that does not fit. It needs no fault labels, so it can also catch a fault
        nobody has named yet. It does not say which fault it is.
      </>}>
      <p className="m-0 flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground" data-if-level="">
        <Radar aria-hidden="true" className="size-4 flex-none" />
        Alarm level <Badge variant="info">{level?.level ?? '-'}</Badge>{' '}
        {Number.isFinite(level?.percentile) && <span>(flags what is above {level.percentile}% of the normal training readings)</span>}
        {' '}<span>· an alarm needs {count(anomaly.repeat_needed)} unusual readings in a row</span>
      </p>
      {!t ? <p className={cn(NOTE, 'm-0')}>No held-out result yet.</p> : (
        <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[560px]:grid-cols-2" aria-label="Isolation Forest result">
          <Tile data="unknown" label="Unknown-fault readings caught" value={pct(share(t.unknown_readings_unusual, t.unknown_readings))}
            sub={`${shareText(t.unknown_readings_unusual, t.unknown_readings)} - the new fault, never named in training`} />
          <Tile data="known" label="Known-fault readings caught" value={pct(share(t.fault_readings_unusual, t.fault_readings))}
            sub={`${shareText(t.fault_readings_unusual, t.fault_readings)} - the 4 faults the Random Forest knows`} />
          <Tile data="false-alarms" label="False alarms" value={pct(t.false_alarm_pct)}
            sub={`of the normal readings flagged as unusual (${shareText(t.normal_readings_unusual, t.normal_readings)})`} />
          <Tile data="normal-runs" label="Alarms on normal runs" value={`${count(t.normal_runs_alarmed)} of ${count(t.normal_runs)}`}
            sub={`normal held-out runs that raised an alarm (${anomaly.repeat_needed} in a row)`} />
        </ul>
      )}
    </Panel>
  )
}

/** The message of the two cards: on the new fault the Random Forest is blind, the Isolation Forest is not. */
function KeyMessage({ anomaly }: { anomaly: MaintenanceAnomaly }) {
  const rf = anomaly.rf_on_unknown
  if (!rf || !Number.isFinite(rf.readings) || rf.readings <= 0) return null
  const caught = anomaly.test?.unknown_readings_unusual
  return (
    <p role="note" aria-label="Key message" data-key-message=""
      className="m-0 flex items-start gap-2.5 rounded-lg border border-info/30 bg-info-soft px-3.5 py-3 text-[13.5px] leading-relaxed text-foreground">
      <Sparkles aria-hidden="true" className="mt-0.5 size-[18px] flex-none text-info" />
      <span>
        On the held-out runs with a new, simulated spindle-bearing fault, <b>the Random Forest called
        {' '}{count(rf.called_normal)} of {count(rf.readings)} unknown-fault readings normal</b> - it only knows the 4 faults
        it was taught{Number.isFinite(caught) ? <>; <b>the Isolation Forest caught {count(caught)}</b></> : null}.
        Together: the Random Forest names a known fault, the Isolation Forest raises a hand when something new is going on.
      </span>
    </p>
  )
}

/** The Random Forest card (the page's model card, given as children) next to the Isolation Forest card. */
export function TwoModels({ anomaly, children }: { anomaly: MaintenanceAnomaly; children: ReactNode }) {
  return (
    <section aria-label="Two models, side by side" className="flex min-w-0 flex-col gap-3" data-two-models="">
      <div className="flex flex-wrap items-center gap-2">
        <ScanSearch aria-hidden="true" className="size-5 text-primary" />
        <h2 className="m-0 text-[16px] font-semibold text-heading">Two models, side by side</h2>
        <SimulatedTag />
      </div>
      <p className={cn(NOTE, 'm-0')}>
        The Random Forest learned the 4 known faults from labelled examples and names them. The Isolation Forest learned
        only what normal looks like and flags anything unusual - including a fault the Random Forest has never seen.
      </p>
      <KeyMessage anomaly={anomaly} />
      <div className="grid grid-cols-1 gap-4 @min-[1100px]:grid-cols-2">
        {children}
        <IsolationForestCard anomaly={anomaly} />
      </div>
    </section>
  )
}

/** A machine's readings by status and its alarms (nothing when the reply has no counts). */
export function MachineAnomalyCounts({ machine }: { machine: MaintenanceMachine }) {
  const keys = [machine.normal_readings, machine.known_fault_readings, machine.unknown_problem_readings, machine.alarms]
  if (!keys.some((n) => typeof n === 'number')) return null
  const unknown = machine.unknown_problem_readings ?? 0
  const alarms = machine.alarms ?? 0
  return (
    <span className="mt-1.5 flex flex-col gap-1" data-machine-anomaly="">
      <span className="text-[11.5px] text-muted-foreground tabular-nums" data-machine-statuses="">
        Readings: {STATUS_NORMAL} {count(machine.normal_readings ?? 0)} · {STATUS_KNOWN} {count(machine.known_fault_readings ?? 0)}
        {' '}· {STATUS_UNKNOWN} {count(unknown)}
      </span>
      <span className="flex flex-wrap gap-1.5">
        <Badge variant={alarms > 0 ? 'destructive' : 'secondary'} className="tabular-nums" data-machine-alarms="">
          {alarms > 0 ? `${count(alarms)} alarm${alarms === 1 ? '' : 's'}` : 'No alarms'}
        </Badge>
      </span>
    </span>
  )
}

const value1 = (n: number | null | undefined) =>
  (Number.isFinite(n) ? (n as number).toLocaleString('en-IN', { maximumFractionDigits: 1 }) : '-')

/** The Isolation Forest's view of the selected reading: its status, score and the input furthest from normal. */
export function ReadingAnomaly({ reading }: { reading: MaintenanceReading }) {
  if (!reading.status) return null
  const why = deviationText(reading.top_input_label, reading.deviation_pct)
  return (
    <div data-reading-anomaly="" className="flex flex-col gap-1.5 rounded-lg border border-border px-3.5 py-3">
      <div className={CAPTION}>Isolation Forest + Random Forest</div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant={statusVariant(reading.status)} data-reading-status={reading.status}>{statusText(reading.status, reading.named_fault)}</Badge>
        {reading.unusual && <Badge variant="outline" data-reading-unusual="">Unusual</Badge>}
        {reading.alarm && <Badge variant="destructive" data-reading-alarm="">Part of an alarm</Badge>}
      </div>
      <div className="text-[12.5px] text-muted-foreground tabular-nums">Anomaly score {value1(reading.anomaly_score)} (higher = more unusual)</div>
      {why && (
        <div className="text-[13px] text-foreground" data-reading-top-input="">
          Furthest from normal: <b>{why}</b>
          {Number.isFinite(reading.top_input_value) && Number.isFinite(reading.normal_value) && (
            <span className="text-muted-foreground"> ({value1(reading.top_input_value)} against a normal {value1(reading.normal_value)})</span>
          )}
        </div>
      )}
    </div>
  )
}
