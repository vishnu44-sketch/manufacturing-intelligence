// Machine Maintenance (/maintenance, every user) - 09-Dec: Predictive Maintenance. A shop-floor question: which machine
// shows signs of a problem, and what was it making at the time? Read-only, no AI call (maintenanceApi.ts).
// - 22-Dec (owner, both machine types) the start page: "Machines" - the Turning centre and Machining Centre cards, a
//   type's machines, a machine's categories and a category's top runs as the parts they made, with the failure
//   forecast of the machine's type (MaintenanceMachines.tsx); 23-Dec: one page per step, each with Back and its path. The "Two models" section, the limits and the Alarms tab
//   are gone (their backend stays, nothing shows it). 22-Dec (owner): the "Or start from a product" section (product
//   cards + search) is gone too.
// - 23-Dec (owner): no finished product name / SAP code on this page (nor in what the page assistant is told): a run
//   shows the PART it made, the same on its row and on its own page (run.part from the API); its
//   own page has the name only, no part code.
// - A list of runs (?product=FG01484) - opened from the Product Lifecycle page (production stage "Machine Maintenance"
//   link): one card per run - the part, the machine, the period, readings, flagged
//   readings (per fault type) and a "Held-out test run" badge; a filter by the model's result (all 5 conditions).
// - One run (?run=R0001[&category=power]): Back and its path (Machines > the type > the machine > the category it was
//   opened from > the run); the machine, the part and the period; the reading selector (a slider, previous / next and
//   "next flagged" - keyboard friendly) with the reading's values, the model's result with the fault probability and
//   the actual condition next to it; and line charts over the reading times (fault probability; temperatures; speed;
//   torque; tool wear) with the flagged spans shaded in the fault type's colour, the events as dashed lines and the
//   selected reading as a solid line - a click on a chart picks the reading there. The events are listed under them.
// 22-Dec owner rule: no long text on the page. One "Show details" toggle at the top of the page (hidden by default)
// shows a short description box to the right of every chart, an arrow from the chart to it (ChartWithNote); hidden,
// the charts take the full width.
// The address keeps where the user is, so Back / Forward and a shared link work. Drawn with Tailwind + shadcn/ui in
// the theme's colour names only, so the page follows the light and the dark theme; ECharts loads lazily.
import {
  Activity, ArrowRight, ChevronLeft, ChevronRight, ChevronsRight, CircleCheck, FlaskConical, Info, TriangleAlert, Wrench,
} from 'lucide-react'
import { type ReactNode, Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { MotionCard } from './MotionCard'
import { MachinesFlow, StepBar, cameFrom, machinesSummary, runSteps, useMachines } from './MaintenanceMachines' // 22-Dec
import { cleanText } from './lifecycleData'
import {
  CAPTION, ChartWithNote, DetailsShownProvider, DetailsToggle, Empty, ErrorBox, GRID, NOTE, PATH_LINK, Panel, count,
  useDetailsShown,
} from './maintenanceParts'
import { AuthError, problemText } from '../api'
import { readColours } from '../charts/chartOption'
import { READING_CHARTS, faultColour } from '../charts/maintenanceOption'
import useThemeName from '../charts/useThemeName'
import { maintenanceApi } from '../maintenanceApi'
import type {
  FailureType, MaintenanceEvent, MaintenanceOverview, MaintenanceReading, MaintenanceRun,
  MachinesReply, MaintenanceRunDetail, MaintenanceRuns,
} from '../maintenanceTypes'
import { usePageHelpContext } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { askAbout } from '../pageHelpClick'
import { Link } from '../router'
import {
  CONDITIONS, FAULT_TYPES, VERDICT_TEXT, type Verdict, clockOf, conditionText, faultName, flaggedTypesText,
  isFault, maintenancePath, nearestReading, periodText, powerKw, probabilityText, resultText, runShows, strainOf,
  timeText, verdictOf,
} from './maintenanceData'

const MaintenanceChart = lazy(() => import('../charts/MaintenanceChart'))

// a card that is a link (as the Knowledge graph's Browse cards): a coloured strip on its left
const CARD_LINK = 'mi-shell-link group flex h-full min-w-0 items-start gap-3 rounded-xl border border-border border-l-4 bg-card p-4 '
  + 'text-left text-card-foreground no-underline shadow-[0_6px_18px_-14px_rgba(17,16,16,.35)] transition-[box-shadow,transform] '
  + 'outline-none hover:-translate-y-px hover:shadow-[0_12px_26px_-16px_rgba(17,16,16,.45)] focus-visible:ring-3 '
  + 'focus-visible:ring-ring/40 dark:shadow-none dark:hover:bg-accent'

// ------------------------------------------------------------------------------------------------ small parts

/** The path above a list or a run: Machines › Machine › Run ("Machines" = the start page); `action` at its right. */
function Path({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <nav aria-label="Machine Maintenance path" className="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-[13px]">
        <Link to={maintenancePath()} className={PATH_LINK}>Machines</Link>
        {children}
      </nav>
      {action}
    </div>
  )
}

const Sep = () => <ChevronRight aria-hidden="true" className="size-3.5 text-faint" />

// ------------------------------------------------------------------------------------------------ a list of runs

function RunCard({ run }: { run: MaintenanceRun }) {
  return (
    <Link to={maintenancePath({ run: run.run_id })} state={cameFrom()} data-run={run.run_id}
      {...askAbout({ item: run.machine_name, card: `run ${run.run_id}${run.part ? `, ${run.part.name}` : ''}`, value: `${count(run.flagged_readings)} of ${count(run.readings)} readings flagged` })}
      className={cn(CARD_LINK, 'flex-col gap-1.5', run.flagged_readings > 0 ? 'border-l-warning' : 'border-l-success')}>
      <span className="flex w-full flex-wrap items-center gap-1.5">
        <span className="text-[15px] font-semibold text-heading">Run {run.run_id}</span>
        {run.in_test && <Badge variant="info" data-held-out="">Held-out test run</Badge>}
        <ArrowRight aria-hidden="true" className="ml-auto size-4 flex-none text-faint transition-transform group-hover:translate-x-0.5" />
      </span>
      {run.part && <span className="block text-[13.5px] font-medium text-foreground">{run.part.name}</span>}
      <span className="block text-[12px] text-muted-foreground">{run.machine_name}</span>
      <span className="block text-[12px] text-muted-foreground">{periodText(run.run_start, run.run_end)}</span>
      <span className="mt-1 flex flex-wrap gap-1.5">
        <Badge variant="secondary" className="tabular-nums">{count(run.readings)} readings</Badge>
        <Badge variant={run.flagged_readings > 0 ? 'warning' : 'success'} className="tabular-nums">
          {run.flagged_readings > 0 ? `${count(run.flagged_readings)} flagged` : 'None flagged'}
        </Badge>
        {(run.flagged_types ?? []).map((t) => (
          <Badge key={t.failure_type} variant="outline" className="tabular-nums" data-flag-type={t.failure_type}>
            {faultName(t.failure_type)} {count(t.readings)}
          </Badge>
        ))}
      </span>
    </Link>
  )
}

/** The runs by the model's result: every run, or the runs where it sees one of the 5 conditions (normal = nothing
 *  flagged), each with its count - a condition with no run stays listed (0), so all 5 are always seen. */
function RunFilter({ runs, show, onShow }: { runs: MaintenanceRun[]; show: FailureType | ''; onShow: (c: FailureType | '') => void }) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const choices: { value: FailureType | ''; label: string; runs: number }[] = [
    { value: '', label: 'All runs', runs: runs.length },
    ...CONDITIONS.map((c) => ({ value: c, label: faultName(c), runs: runs.filter((run) => runShows(run, c)).length })),
  ]
  return (
    <div role="group" aria-label="Show runs by the model's result" className="flex flex-wrap items-center gap-1.5">
      <span className={cn(CAPTION, 'mr-1')}>Model result</span>
      {choices.map((c) => (
        <Button key={c.value || 'all'} type="button" size="xs" variant={show === c.value ? 'default' : 'outline'}
          aria-pressed={show === c.value} data-filter={c.value || 'all'} onClick={() => onShow(c.value)}>
          {c.value && (
            <span aria-hidden="true" className="size-2 rounded-full border border-border"
              style={{ background: isFault(c.value) ? faultColour(c.value, colours) : 'transparent' }} />
          )}
          {c.label} <span className="tabular-nums">({count(c.runs)})</span>
        </Button>
      ))}
    </div>
  )
}

/** The runs behind the Product Lifecycle page's link (?product=): the product itself is not named (23-Dec, owner). */
function RunsView({ product }: { product: string }) {
  const key = product
  const [reply, setReply] = useState<{ key: string; runs: MaintenanceRuns } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [show, setShow] = useState<FailureType | ''>('') // '' = every run

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.runs({ product })
      .then((runs) => { if (!gone) setReply({ key, runs }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The runs could not be read - please try again.')) })
    return () => { gone = true }
  }, [key, product, tries])

  const fresh = reply?.key === key ? reply.runs : null
  const shown = !fresh ? [] : show ? fresh.runs.filter((run) => runShows(run, show)) : fresh.runs
  return (
    <>
      <Path><Sep /><span aria-current="page" className="font-medium text-heading">Runs</span></Path>
      <Panel title="Runs">
        {error ? <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
          : !fresh ? (
            <div className={GRID} aria-hidden="true">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[140px] rounded-xl" />)}</div>
          ) : fresh.error ? <ErrorBox>{fresh.error}</ErrorBox>
          : !fresh.runs.length ? <Empty>No runs here.</Empty> : (
            <>
              <RunFilter runs={fresh.runs} show={show} onShow={setShow} />
              {!shown.length ? <Empty>No run here where the model sees {faultName(show).toLowerCase()} readings.</Empty> : (
                <ul className={GRID} aria-label="Runs">
                  {shown.map((run, i) => (
                    <li key={run.run_id} className="min-w-0">
                      <MotionCard colour={run.flagged_readings > 0 ? 'var(--color-warning)' : 'var(--color-success)'} index={i}>
                        <RunCard run={run} />
                      </MotionCard>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
      </Panel>
    </>
  )
}

// ------------------------------------------------------------------------------------------------ one run

const VERDICT_VARIANT: Record<Verdict, 'success' | 'warning'> = {
  normal: 'success', caught: 'success', missed: 'warning', 'false-alarm': 'warning', 'other-fault': 'warning',
}

const VALUES: { name: string; unit: string; value: (r: MaintenanceReading) => number }[] = [
  { name: 'Air temperature', unit: 'K', value: (r) => r.air_temp_k },
  { name: 'Process temperature', unit: 'K', value: (r) => r.process_temp_k },
  { name: 'Rotational speed', unit: 'rpm', value: (r) => r.rotational_speed_rpm },
  { name: 'Torque', unit: 'Nm', value: (r) => r.torque_nm },
  { name: 'Tool wear', unit: 'min', value: (r) => r.tool_wear_min },
  { name: 'Power', unit: 'kW', value: (r) => powerKw(r) }, // a power failure: outside 3.5 - 9 kW
  { name: 'Wear x torque', unit: 'minNm', value: (r) => strainOf(r) }, // an overstrain failure: above 11,000
]

/** 22-Dec: the description box of each reading chart (by its kind in READING_CHARTS): 2-3 short lines. */
const CHART_NOTES: Record<string, string[]> = {
  probability: [
    "The model's chance that a reading is a fault.",
    'Shaded: a flagged fault, in its type\'s colour. Dashed line: an event.',
    'Solid line: the selected reading. Click a chart to pick one.',
  ],
  temperatures: ['Air and process temperature over the run.', 'A small gap between them at low speed points to a heat dissipation fault.'],
  speed: ['Spindle speed over the run.', 'With the torque it gives the power: outside 3.5 - 9 kW is a power fault.'],
  torque: ['Torque on the spindle over the run.', 'High torque on a worn tool (wear x torque above 11,000) is an overstrain fault.'],
  wear: ['Minutes the tool has cut.', 'High wear points to a tool wear fault; a drop means the tool was replaced.'],
}

const reading1 = (n: number) => (Number.isFinite(n) ? n.toLocaleString('en-IN', { maximumFractionDigits: 1 }) : '-')

/** The reading selector and the selected reading: its values, the model's result and the actual condition. */
function ReadingPanel({ readings, selected, onSelect }:
  { readings: MaintenanceReading[]; selected: number; onSelect: (index: number) => void }) {
  const r = readings[selected]
  const flagged = useMemo(() => readings.map((x, i) => (isFault(x.predicted_failure_type) ? i : -1)).filter((i) => i >= 0), [readings])
  const nextFlag = flagged.find((i) => i > selected) ?? flagged[0]
  const last = readings.length - 1
  if (!r) return null
  const fault = isFault(r.predicted_failure_type)
  const verdict = verdictOf(r)
  return (
    <Card className="flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5">
      <section aria-label="Selected reading" className="flex min-w-0 flex-col gap-4" data-reading={r.reading_id}>
        <div>
          <h2 className="m-0 text-[15px] font-semibold text-heading">Reading {selected + 1} of {readings.length}</h2>
          <p className={cn(NOTE, 'm-0 mt-0.5')} data-reading-time="">{timeText(r.reading_time)}</p>
        </div>

        <div className="flex flex-col gap-2">
          <input type="range" min={0} max={Math.max(0, last)} step={1} value={selected}
            onChange={(e) => onSelect(Number(e.target.value))}
            aria-label="Reading" aria-valuetext={`Reading ${selected + 1} of ${readings.length}, ${timeText(r.reading_time)}`}
            className="h-2 w-full cursor-pointer accent-primary" />
          <div className="flex flex-wrap items-center gap-1.5">
            <Button type="button" variant="outline" size="sm" onClick={() => onSelect(selected - 1)} disabled={selected <= 0}
              aria-label="Previous reading">
              <ChevronLeft aria-hidden="true" />Previous
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => onSelect(selected + 1)} disabled={selected >= last}
              aria-label="Next reading">
              Next<ChevronRight aria-hidden="true" />
            </Button>
            {flagged.length > 0 && (
              <Button type="button" variant="ghost" size="sm" onClick={() => onSelect(nextFlag)} disabled={flagged.length === 1 && nextFlag === selected}>
                <ChevronsRight aria-hidden="true" />Next flagged
              </Button>
            )}
          </div>
        </div>

        {/* the model's result and the actual condition: read out when the reading changes */}
        <div aria-live="polite" className="flex flex-col gap-3">
          <div data-model-result="" {...askAbout({ name: `Model result of reading ${selected + 1}`, value: `${resultText(r.predicted_failure_type)} (fault probability ${probabilityText(r.fault_probability)})` })} className={cn('flex items-start gap-2.5 rounded-lg px-3.5 py-3',
            fault ? 'bg-warning-soft text-warning' : 'bg-success-soft text-success')}>
            {fault
              ? <TriangleAlert aria-hidden="true" className="mt-0.5 size-[18px] flex-none" />
              : <CircleCheck aria-hidden="true" className="mt-0.5 size-[18px] flex-none" />}
            <div className="min-w-0">
              <div className={CAPTION}>Model result</div>
              <div className="text-[15px] font-semibold">{resultText(r.predicted_failure_type)}</div>
              <div className="text-[12.5px] text-foreground tabular-nums">Fault probability {probabilityText(r.fault_probability)}</div>
            </div>
          </div>
          <div data-actual="" {...askAbout({ name: `Actual condition of reading ${selected + 1}`, value: conditionText(r.actual_failure_type) })} className="flex items-start gap-2.5 rounded-lg border border-border px-3.5 py-3">
            <FlaskConical aria-hidden="true" className="mt-0.5 size-[18px] flex-none text-muted-foreground" />
            <div className="min-w-0">
              <div className={CAPTION}>Actual condition</div>
              <div className="text-[14px] font-semibold text-heading">{conditionText(r.actual_failure_type)}</div>
              <Badge variant={VERDICT_VARIANT[verdict]} className="mt-1.5 whitespace-normal" data-verdict={verdict}>{VERDICT_TEXT[verdict]}</Badge>
            </div>
          </div>
        </div>

        <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2.5" aria-label="Readings">
          {VALUES.map((v) => (
            <div key={v.name} className="min-w-0" {...askAbout({ name: `${v.name} of reading ${selected + 1}`, value: `${reading1(v.value(r))} ${v.unit}` })}>
              <dt className={CAPTION}>{v.name}</dt>
              <dd className="m-0 text-[15px] font-semibold text-heading tabular-nums">
                {reading1(v.value(r))} <span className="text-[12px] font-normal text-muted-foreground">{v.unit}</span>
              </dd>
            </div>
          ))}
        </dl>
      </section>
    </Card>
  )
}

/** The run's readings without the unusual-reading / alarm marks (22-Dec: the alarms are not shown on the page). */
function plainReadings(readings: MaintenanceReading[]): MaintenanceReading[] {
  return readings.map((r) => ({ ...r, unusual: undefined, alarm: undefined, status: undefined }))
}

function ChartsCard({ detail, selected, onSelect }:
  { detail: MaintenanceRunDetail; selected: number; onSelect: (index: number) => void }) {
  const readings = useMemo(() => plainReadings(detail.readings), [detail.readings])
  const shown = useDetailsShown()
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [first, ...rest] = READING_CHARTS
  const chart = (c: typeof first, height?: number) => (
    <div key={c.kind} className="min-w-0" data-chart-box={c.kind}>
      <ChartWithNote name={c.kind} title={`${c.title}${c.unit !== '%' ? ` (${c.unit})` : ''}`} lines={CHART_NOTES[c.kind] ?? []}>
        <Suspense fallback={<Skeleton className="h-[190px] w-full rounded-lg" />}>
          <MaintenanceChart chart={c} readings={readings} events={detail.events} selected={selected} onPick={onSelect} height={height} />
        </Suspense>
      </ChartWithNote>
    </div>
  )
  return (
    <Panel title="Readings over the run" label="Readings over the run">
      <ul aria-label="Shading" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[12px] text-muted-foreground">
        <li className="flex items-center gap-1.5" data-legend="No Failure">
          <span aria-hidden="true" className="size-2.5 rounded-sm border border-border" />Normal: no shade
        </li>
        {FAULT_TYPES.map((t) => (
          <li key={t} className="flex items-center gap-1.5" data-legend={t}>
            <span aria-hidden="true" className="size-2.5 rounded-sm" style={{ background: faultColour(t, colours) }} />{faultName(t)}
          </li>
        ))}
      </ul>
      {chart(first, 200)}
      {/* details shown: one chart a row (the box needs the room); hidden: two a row */}
      <div className={cn('grid grid-cols-1 gap-4', !shown && '@min-[700px]:grid-cols-2')}>{rest.map((c) => chart(c))}</div>
    </Panel>
  )
}

function EventsCard({ events, readings, onSelect }:
  { events: MaintenanceEvent[]; readings: MaintenanceReading[]; onSelect: (index: number) => void }) {
  const times = readings.map((r) => r.reading_time)
  return (
    <Panel title="Events during the run">
      {!events.length ? <Empty>No events in this run.</Empty> : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Events">
          {events.map((e) => {
            const at = nearestReading(times, e.event_time)
            return (
              <li key={e.event_id} data-event={e.event_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-border px-3.5 py-2.5">
                <Wrench aria-hidden="true" className="size-4 flex-none text-muted-foreground" />
                <span className="min-w-0 flex-1">
                  <span className="font-medium text-heading">{e.event_type}</span>
                  <span className="text-[12.5px] text-muted-foreground"> · {timeText(e.event_time)}{cleanText(e.outcome) ? ` · ${cleanText(e.outcome)}` : ''}</span>
                </span>
                {at >= 0 && (
                  <Button type="button" variant="ghost" size="xs" onClick={() => onSelect(at)}>
                    Go to the reading at {clockOf(readings[at].reading_time) || readings[at].reading_time}
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}

function RunView({ id, category, details }: { id: string; category: string; details: ReactNode }) {
  const machines = useMachines().reply // 23-Dec: for the path (the type and the category); none: the machine's name
  const [reply, setReply] = useState<{ id: string; detail: MaintenanceRunDetail } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [selected, setSelected] = useState(0)

  useEffect(() => {
    setSelected(0) // a new run starts at its first reading (usually an early, normal one)
  }, [id, tries])

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.run(id)
      .then((detail) => { if (!gone) setReply({ id, detail }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The run could not be read - please try again.')) })
    return () => { gone = true }
  }, [id, tries])

  const detail = reply?.id === id ? reply.detail : null
  const run = detail?.run
  const readings = detail?.readings ?? []
  const select = (index: number) => setSelected(Math.max(0, Math.min(readings.length - 1, index)))
  const steps = runSteps(machines, run, category, id)

  return (
    <>
      <StepBar crumbs={steps.crumbs} parent={steps.parent} action={details}
        also={run ? [maintenancePath({ product: run.product_code })] : []} />
      {error ? <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
        : !detail ? (
          <div className="flex flex-col gap-4" aria-hidden="true">
            <Skeleton className="h-28 w-full rounded-xl" />
            <Skeleton className="h-80 w-full rounded-xl" />
          </div>
        ) : detail.error || !run ? <ErrorBox>{detail.error || 'This run could not be read.'}</ErrorBox> : (
          <>
            <Card className="flex min-w-0 flex-col gap-3 px-5 py-4.5 max-[760px]:px-3.5">
              <section aria-label="Run" className="flex min-w-0 flex-col gap-3" data-run-header={run.run_id}>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="m-0 text-[17px] font-semibold text-heading">Run {run.run_id}</h2>
                  {run.in_test
                    ? <Badge variant="info" data-held-out="">Held-out test run</Badge>
                    : <Badge variant="secondary">Training run</Badge>}
                </div>
                <dl className={cn('m-0 grid grid-cols-1 gap-x-6 gap-y-3', run.part ? '@min-[640px]:grid-cols-3' : '@min-[640px]:grid-cols-2')}>
                  <div className="min-w-0">
                    <dt className={CAPTION}>Machine</dt>
                    <dd className="m-0 text-[14px] font-semibold text-heading">{run.machine_name}</dd>
                    <dd className="m-0 text-[12.5px] text-muted-foreground">{run.machine_id}</dd>
                  </div>
                  {run.part && (
                    <div className="min-w-0">
                      <dt className={CAPTION}>Part</dt>
                      <dd className="m-0 text-[14px] font-semibold text-heading">{run.part.name}</dd>
                    </div>
                  )}
                  <div className="min-w-0">
                    <dt className={CAPTION}>Run period</dt>
                    <dd className="m-0 text-[14px] font-semibold text-heading">{periodText(run.run_start, run.run_end)}</dd>
                    <dd className="m-0 text-[12.5px] text-muted-foreground tabular-nums">
                      {count(run.readings)} readings · {count(run.flagged_readings)} flagged
                      {flaggedTypesText(run.flagged_types) ? ` (${flaggedTypesText(run.flagged_types)})` : ''}
                      {run.first_flag_time ? ` · first flag ${clockOf(run.first_flag_time) || timeText(run.first_flag_time)}` : ''}
                    </dd>
                  </div>
                </dl>
              </section>
            </Card>
            {!readings.length ? <Empty>This run has no readings.</Empty> : (
              <div className="grid grid-cols-1 gap-4 @min-[1100px]:grid-cols-[minmax(0,1fr)_340px]">
                <div className="flex min-w-0 flex-col gap-4 @min-[1100px]:order-1">
                  <ChartsCard detail={detail} selected={selected} onSelect={select} />
                  <EventsCard events={detail.events} readings={readings} onSelect={select} />
                </div>
                <div className="min-w-0 @min-[1100px]:sticky @min-[1100px]:top-4 @min-[1100px]:order-2 @min-[1100px]:self-start">
                  <ReadingPanel readings={readings} selected={selected} onSelect={select} />
                </div>
              </div>
            )}
          </>
        )}
    </>
  )
}

// ------------------------------------------------------------------------------------------------ the page

function NotReady({ message }: { message: string | null }) {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-maintenance-empty="">
      <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
        <Activity className="size-5" />
      </span>
      <div className="flex min-w-0 flex-col gap-1">
        <h2 className="m-0 text-[15px] font-semibold text-heading">No machine maintenance results yet</h2>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">Run the ML step first.</p>
        {message && <p className="m-0 text-[12.5px] text-muted-foreground">{message}</p>}
      </div>
    </Card>
  )
}

/** 18-Dec: what this page shows, for the page assistant (pageHelp.tsx): the machine / run picked, the
 *  model's accuracy and false alarms, each machine's runs and flagged runs and (24-Dec) its forecast. */
export function maintenanceHelpContext(overview: MaintenanceOverview | null, pick: { machine: string; run: string },
  machinesReply: MachinesReply | null = null): PageHelpContext {
  const title = 'Machine Maintenance'
  const selection = { machine: pick.machine, run: pick.run }
  if (!overview) return { title, selection }
  if (!overview.ready) return { title, selection, summary: ['The machine maintenance results are not ready yet'] }
  const summary: string[] = []
  const m = overview.model
  if (m) summary.push(`Fault model ${m.model}: accuracy ${m.accuracy_pct}%, false alarms ${m.false_flag_pct}% on ${m.test_runs} held-out runs`)
  const machines = overview.machines ?? []
  summary.push(`Machines: ${machines.length}, runs ${machines.reduce((n, x) => n + x.runs, 0)}, flagged runs ${machines.reduce((n, x) => n + x.flagged_runs, 0)}`)
  for (const x of [...machines].sort((p, q) => q.flagged_runs - p.flagged_runs).slice(0, 8)) {
    summary.push(`${x.machine_id} ${x.machine_name} (${x.machine_type}): ${x.runs} runs, ${x.flagged_runs} flagged`)
  }
  summary.push(...machinesSummary(machinesReply))
  return { title, selection, summary }
}

export default function MaintenancePage({ machine = '', product = '', run = '', type = '', category = '' }:
  { machine?: string; product?: string; run?: string; type?: string; category?: string }) {
  const [overview, setOverview] = useState<MaintenanceOverview | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [flow, setFlow] = useState<MachinesReply | null>(null) // 24-Dec: for the page assistant
  const [details, setDetails] = useState(false) // 22-Dec: the charts' description boxes, hidden by default

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.overview()
      .then((reply) => { if (!gone) setOverview(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The machine maintenance data can't be read right now.")) })
    return () => { gone = true }
  }, [tries])
  usePageHelpContext('maintenance', maintenanceHelpContext(overview, { machine, run }, flow)) // 18-Dec: the page assistant
  const toggle = <DetailsToggle shown={details} onToggle={() => setDetails((d) => !d)} />

  return (
    <section aria-label="Machine maintenance" className="ui-scope @container flex min-w-0 flex-col gap-4" data-maintenance="">
      <DetailsShownProvider value={details}>
        {error ? <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
          : !overview ? (
            <>
              <span className="sr-only" role="status">Loading…</span>
              <div className="flex flex-col gap-4" aria-hidden="true">
                <Skeleton className="h-44 w-full rounded-xl" />
                <Skeleton className="h-56 w-full rounded-xl" />
              </div>
            </>
          ) : !overview.ready ? <NotReady message={overview.error} /> : (
            <>
              {overview.error && (
                <p className="m-0 flex items-start gap-2 text-[13px] text-muted-foreground"><Info aria-hidden="true" className="mt-0.5 size-4 flex-none" />{overview.error}</p>
              )}
              {run ? <RunView key={run} id={run} category={category} details={toggle} />
                : product && !machine ? <RunsView key={product} product={product} />
                // the one toggle: only where a chart is on screen (a type's forecast), in that page's bar
                : <MachinesFlow type={type} machine={machine} category={category} details={toggle} onReply={setFlow} />}
            </>
          )}
      </DetailsShownProvider>
    </section>
  )
}
