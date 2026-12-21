// Machine Health (/maintenance, every user) - 09-Dec: Predictive Maintenance. A shop-floor question: which machine
// shows signs of a problem, and what was it producing at the time? Read-only, no AI call (maintenanceApi.ts).
// - A note on top (18-Dec owner rule: no demo / simulated words anywhere on the page): the model judges the condition
//   of a reading at its time - it does not forecast when a breakdown will happen.
// - The start page (/maintenance): the model card (accuracy, false alarms and, per fault type, the fault readings
//   caught / missed on the held-out runs), the machines as Browse-like cards (runs, flagged runs) and the products with
//   runs (a filter by SAP code or name: the demo starts from a familiar product).
// - A machine's or a product's runs (?machine=MC01 / ?product=FG01484): one card per run - the product (name + SAP
//   code), the machine, the period, readings, flagged readings (per fault type) and a "Held-out test run" badge; a
//   filter by the model's result (10-Dec: all 5 conditions - normal, tool wear, heat dissipation, power, overstrain -
//   each with its count of runs).
// - One run (?run=R0001): the machine, the product and the period; the reading selector (a slider, previous / next and
//   "next flagged" - keyboard friendly) with the reading's 5 values (and its power and strain, the measures of the
//   power and overstrain rules), the model's result in plain words with the fault
//   probability, and the simulated actual condition next to it (so the demo shows caught / missed honestly); and small
//   line charts over the reading times (fault probability; temperatures; speed; torque; tool wear) with the flagged
//   spans shaded in the fault type's colour (a legend names the 4 colours), the simulated events as dashed lines and
//   the selected reading as a solid line - a click on a chart picks the reading there. The simulated events are listed
//   under the charts.
// The address keeps where the user is, so Back / Forward and a shared link work. Not linked to the Knowledge graph:
// the graph page has no address that opens a product node (the SAP code is shown as text). Drawn with Tailwind +
// shadcn/ui in the theme's colour names only, so the page follows the light and the dark theme; ECharts loads lazily.
// 15-Dec: the Isolation Forest (learns normal, flags unusual - no labels needed), only when the reply carries it (an
// older ML run: the page as before). The start page shows "Two models, side by side" (MaintenanceAnomaly.tsx), the
// machines' readings by status and their alarms, "Limits and how we handle them" (MaintenanceLimits.tsx) and an
// Alarms tab with the technician's review (MaintenanceAlarms.tsx). A run: its unusual readings (ringed dots) and alarm
// stretches on the charts, the selected reading's status and the input furthest from normal, and its alarms with the
// review buttons. The shared small parts are in maintenanceParts.tsx.
import {
  Activity, ArrowRight, ChevronLeft, ChevronRight, ChevronsRight, CircleCheck, Cog, FlaskConical, Info, Package,
  Search, Siren, TriangleAlert, Wrench,
} from 'lucide-react'
import { type ReactNode, Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ICON_POP, MotionCard } from './MotionCard'
import { AlarmsView, RunAlarms } from './MaintenanceAlarms'
import { MachineAnomalyCounts, ReadingAnomaly, TwoModels } from './MaintenanceAnomaly'
import { LimitsSection } from './MaintenanceLimits'
import { cleanText } from './lifecycleData'
import { CAPTION, Empty, ErrorBox, GRID, NOTE, PATH_LINK, Panel, count, pct } from './maintenanceParts'
import { AuthError, problemText } from '../api'
import { readColours } from '../charts/chartOption'
import { READING_CHARTS, faultColour } from '../charts/maintenanceOption'
import useThemeName from '../charts/useThemeName'
import { maintenanceApi } from '../maintenanceApi'
import type {
  FailureType, MaintenanceEvent, MaintenanceMachine, MaintenanceModel, MaintenanceOverview, MaintenanceProduct, MaintenanceReading,
  MaintenanceRun, MaintenanceRunDetail, MaintenanceRuns,
} from '../maintenanceTypes'
import { usePageHelpContext } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { Link } from '../router'
import {
  CONDITIONS, FAULT_TYPES, VERDICT_TEXT, type Verdict, alarmSpans, clockOf, conditionText, faultName, flaggedSpans,
  flaggedTypesText, hasAnomaly, isFault, maintenancePath, nearestReading, periodText, powerKw, probabilityText, resultText,
  runShows, strainOf, timeText, verdictOf,
} from './maintenanceData'

const MaintenanceChart = lazy(() => import('../charts/MaintenanceChart'))

// a card that is a link (as the Knowledge graph's Browse cards): a coloured strip on its left
const CARD_LINK = 'mi-shell-link group flex h-full min-w-0 items-start gap-3 rounded-xl border border-border border-l-4 bg-card p-4 '
  + 'text-left text-card-foreground no-underline shadow-[0_6px_18px_-14px_rgba(17,16,16,.35)] transition-[box-shadow,transform] '
  + 'outline-none hover:-translate-y-px hover:shadow-[0_12px_26px_-16px_rgba(17,16,16,.45)] focus-visible:ring-3 '
  + 'focus-visible:ring-ring/40 dark:shadow-none dark:hover:bg-accent'

// ------------------------------------------------------------------------------------------------ small parts

/** The note on top of every view: what the model does (and does not). 18-Dec owner rule: no demo words. */
function AboutNote() {
  return (
    <div role="note" aria-label="About this page" data-about=""
      className="flex items-start gap-3 rounded-xl border border-info/30 bg-info-soft px-4 py-3 max-[760px]:px-3.5">
      <Activity aria-hidden="true" className="mt-0.5 size-5 flex-none text-info" />
      <div className="min-w-0 text-[13px] leading-relaxed text-foreground">
        Machines, production runs, sensor readings and events, with the products by their SAP item codes. The model
        judges the condition of a reading at its time - it does not forecast when a breakdown will happen.
      </div>
    </div>
  )
}

/** The path above a list or a run: Machine Health › Machine › Run. */
function Path({ children }: { children: ReactNode }) {
  return (
    <nav aria-label="Machine Health path" className="flex flex-wrap items-center gap-1 text-[13px]">
      <Link to={maintenancePath()} className={PATH_LINK}>Machines</Link>
      {children}
    </nav>
  )
}

const Sep = () => <ChevronRight aria-hidden="true" className="size-3.5 text-faint" />

// ------------------------------------------------------------------------------------------------ the start page

/** How well the model does on the runs held out of the training, in plain words. */
function ModelCard({ model, runAt, side = false }: { model: MaintenanceModel | null; runAt: string | null; side?: boolean }) {
  return (
    <Panel title={side ? 'Random Forest: names the 4 known faults' : 'The model'} label="The model"
      note={model ? `Checked on ${count(model.test_runs)} whole runs held out of the training - the model never saw them.${runAt ? ` Last run ${timeText(runAt)}.` : ''}` : undefined}>
      {!model ? <Empty>No model results yet.</Empty> : (
        <>
          <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[560px]:grid-cols-3" aria-label="Model summary">
            <li className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3" data-model-name="">
              <span className={CAPTION}>Model</span>
              <span className="mt-1 text-[15px] leading-tight font-semibold text-heading">{model.model}</span>
              <span className="text-xs text-muted-foreground">Judges one reading at a time</span>
            </li>
            <li className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3" data-model-accuracy="">
              <span className={CAPTION}>Accuracy</span>
              <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{pct(model.accuracy_pct)}</span>
              <span className="text-xs text-muted-foreground">of the held-out readings judged right</span>
            </li>
            <li className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3" data-model-false-flags="">
              <span className={CAPTION}>False alarms</span>
              <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{pct(model.false_flag_pct)}</span>
              <span className="text-xs text-muted-foreground">of the normal readings flagged as a fault</span>
            </li>
          </ul>
          {model.faults.length > 0 && (
            <ul className={cn('m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[720px]:grid-cols-2', !side && '@min-[1180px]:grid-cols-4')} aria-label="Fault types">
              {model.faults.map((f) => {
                const total = f.caught + f.missed
                return (
                  <li key={f.failure_type} data-fault={f.failure_type} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3.5 py-3">
                    <div className="flex items-baseline gap-2">
                      <span className="font-semibold text-heading">{faultName(f.failure_type)}</span>
                      <span className="ml-auto text-[13px] font-semibold text-heading tabular-nums">{pct(f.recall_pct)} caught</span>
                    </div>
                    <Progress value={f.recall_pct} aria-label={`${faultName(f.failure_type)}: share of fault readings caught`}
                      indicatorClassName="bg-success" />
                    <span className="text-[12.5px] text-muted-foreground">
                      Caught {count(f.caught)} of {count(total)} fault readings · missed {count(f.missed)}
                    </span>
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}
    </Panel>
  )
}

function MachineCards({ machines, anomaly = false }: { machines: MaintenanceMachine[]; anomaly?: boolean }) {
  return (
    <Panel title="Machines" note="Pick a machine to see its production runs.">
      {!machines.length ? <Empty>No machines yet.</Empty> : (
        <ul className={GRID} aria-label="Machines">
          {machines.map((m, i) => (
            <li key={m.machine_id} className="min-w-0">
              <MotionCard colour={m.flagged_runs > 0 ? 'var(--color-warning)' : 'var(--color-primary)'} index={i}>
              <Link to={maintenancePath({ machine: m.machine_id })} data-machine={m.machine_id}
                className={cn(CARD_LINK, m.flagged_runs > 0 ? 'border-l-warning' : 'border-l-primary')}>
                <span aria-hidden="true" className={cn('flex size-11 flex-none items-center justify-center rounded-xl bg-primary-soft text-primary', ICON_POP)}>
                  <Cog className="size-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-semibold text-heading">{m.machine_name}</span>
                  <span className="mt-0.5 block text-[12.5px] text-muted-foreground">
                    {m.machine_id}{m.machine_type ? ` · ${m.machine_type}` : ''}
                  </span>
                  <span className="mt-2 flex flex-wrap gap-1.5">
                    <Badge variant="secondary" className="tabular-nums">{count(m.runs)} runs</Badge>
                    <Badge variant={m.flagged_runs > 0 ? 'warning' : 'success'} className="tabular-nums">
                      {m.flagged_runs > 0 ? `${count(m.flagged_runs)} flagged` : 'None flagged'}
                    </Badge>
                  </span>
                  {m.last_run_end && <span className="mt-1.5 block text-[11.5px] text-muted-foreground">Last run ended {timeText(m.last_run_end)}</span>}
                  {anomaly && <MachineAnomalyCounts machine={m} />}
                </span>
                <ChevronRight aria-hidden="true" className="mt-1 size-4 flex-none text-faint transition-transform duration-300 group-hover/mc:translate-x-1" />
              </Link>
              </MotionCard>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

function ProductCards({ products }: { products: MaintenanceProduct[] }) {
  const [filter, setFilter] = useState('')
  const words = filter.trim().toLowerCase()
  const shown = words
    ? products.filter((p) => p.product_code.toLowerCase().includes(words) || p.product_description.toLowerCase().includes(words))
    : products
  return (
    <Panel title="Or start from a product"
      note="Open a familiar finished product - the same SAP item code as in the item master - to find its runs."
      action={products.length > 0 ? (
        <label className="relative w-full max-w-[260px] max-[520px]:max-w-none">
          <span className="sr-only">Filter the products by SAP code or name</span>
          <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="SAP code or name, e.g. FG0"
            className="pl-8!" />
        </label>
      ) : undefined}>
      {!products.length ? <Empty>No products with runs yet.</Empty> : !shown.length ? <Empty>No product matches "{filter.trim()}".</Empty> : (
        <ul className={GRID} aria-label="Products">
          {shown.map((p, i) => (
            <li key={p.product_code} className="min-w-0">
              <MotionCard colour="var(--color-info)" index={i}>
              <Link to={maintenancePath({ product: p.product_code })} data-product={p.product_code} className={cn(CARD_LINK, 'border-l-info')}>
                <span aria-hidden="true" className={cn('flex size-11 flex-none items-center justify-center rounded-xl bg-info-soft text-info', ICON_POP)}>
                  <Package className="size-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[14.5px] font-semibold text-heading">{p.product_description || p.product_code}</span>
                  <span className="mt-0.5 block text-[12.5px] text-muted-foreground">SAP code {p.product_code}</span>
                  <Badge variant="secondary" className="mt-2 tabular-nums">{count(p.runs)} runs</Badge>
                </span>
                <ChevronRight aria-hidden="true" className="mt-1 size-4 flex-none text-faint transition-transform duration-300 group-hover/mc:translate-x-1" />
              </Link>
              </MotionCard>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ a list of runs

function RunCard({ run }: { run: MaintenanceRun }) {
  return (
    <Link to={maintenancePath({ run: run.run_id })} data-run={run.run_id}
      className={cn(CARD_LINK, 'flex-col gap-1.5', run.flagged_readings > 0 ? 'border-l-warning' : 'border-l-success')}>
      <span className="flex w-full flex-wrap items-center gap-1.5">
        <span className="text-[15px] font-semibold text-heading">Run {run.run_id}</span>
        {run.in_test && <Badge variant="info" data-held-out="">Held-out test run</Badge>}
        <ArrowRight aria-hidden="true" className="ml-auto size-4 flex-none text-faint transition-transform group-hover:translate-x-0.5" />
      </span>
      <span className="block text-[13.5px] font-medium text-foreground">{run.product_description || run.product_code}</span>
      <span className="block text-[12px] text-muted-foreground">SAP code {run.product_code} · {run.machine_name} ({run.machine_id})</span>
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
        {typeof run.unusual_readings === 'number' && run.unusual_readings > 0 && (
          <Badge variant="outline" className="tabular-nums" data-run-unusual="">{count(run.unusual_readings)} unusual</Badge>
        )}
        {typeof run.alarms === 'number' && run.alarms > 0 && (
          <Badge variant="destructive" className="tabular-nums" data-run-alarms="">
            <Siren aria-hidden="true" />{count(run.alarms)} alarm{run.alarms === 1 ? '' : 's'}
          </Badge>
        )}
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

function RunsView({ machine, product, overview }: { machine: string; product: string; overview: MaintenanceOverview }) {
  const key = `${machine}|${product}`
  const [reply, setReply] = useState<{ key: string; runs: MaintenanceRuns } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [show, setShow] = useState<FailureType | ''>('') // '' = every run

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.runs(machine ? { machine } : { product })
      .then((runs) => { if (!gone) setReply({ key, runs }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The runs could not be read - please try again.')) })
    return () => { gone = true }
  }, [key, machine, product, tries])

  const fresh = reply?.key === key ? reply.runs : null
  const shown = !fresh ? [] : show ? fresh.runs.filter((run) => runShows(run, show)) : fresh.runs
  const m = machine ? overview.machines.find((x) => x.machine_id === machine) : undefined
  const p = product ? overview.products.find((x) => x.product_code === product) : undefined
  const title = machine ? (m ? `${m.machine_name} (${machine})` : `Machine ${machine}`) : (p?.product_description || `Product ${product}`)
  const note = machine
    ? `Production runs on this machine${m?.machine_type ? ` (${m.machine_type})` : ''}. Pick a run to see its readings.`
    : `Runs of SAP item code ${product} on any machine. Pick a run to see its readings.`
  return (
    <>
      <Path><Sep /><span aria-current="page" className="font-medium text-heading">{machine ? (m?.machine_name ?? machine) : product}</span></Path>
      <Panel title={machine ? title : `${title} · ${product}`} label="Runs" note={note}>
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

const VERDICT_VARIANT: Record<Verdict, 'success' | 'destructive' | 'warning' | 'secondary'> = {
  normal: 'success', caught: 'success', missed: 'destructive', 'false-alarm': 'warning', 'other-fault': 'warning',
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

const reading1 = (n: number) => (Number.isFinite(n) ? n.toLocaleString('en-IN', { maximumFractionDigits: 1 }) : '-')

/** The reading selector and the selected reading: its values, the model's result and the simulated condition. */
function ReadingPanel({ readings, selected, onSelect }:
  { readings: MaintenanceReading[]; selected: number; onSelect: (index: number) => void }) {
  const r = readings[selected]
  const flagged = useMemo(() => readings.map((x, i) => (isFault(x.predicted_failure_type) ? i : -1)).filter((i) => i >= 0), [readings])
  const nextFlag = flagged.find((i) => i > selected) ?? flagged[0]
  const unusual = useMemo(() => readings.map((x, i) => (x.unusual ? i : -1)).filter((i) => i >= 0), [readings])
  const nextUnusual = unusual.find((i) => i > selected) ?? unusual[0]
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
            {unusual.length > 0 && (
              <Button type="button" variant="ghost" size="sm" onClick={() => onSelect(nextUnusual)} disabled={unusual.length === 1 && nextUnusual === selected}>
                <ChevronsRight aria-hidden="true" />Next unusual
              </Button>
            )}
          </div>
        </div>

        {/* the model's result and the simulated condition: read out when the reading changes */}
        <div aria-live="polite" className="flex flex-col gap-3">
          <div data-model-result="" className={cn('flex items-start gap-2.5 rounded-lg px-3.5 py-3',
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
          <div data-actual="" className="flex items-start gap-2.5 rounded-lg border border-border px-3.5 py-3">
            <FlaskConical aria-hidden="true" className="mt-0.5 size-[18px] flex-none text-muted-foreground" />
            <div className="min-w-0">
              <div className={CAPTION}>Actual condition</div>
              <div className="text-[14px] font-semibold text-heading">{conditionText(r.actual_failure_type)}</div>
              <Badge variant={VERDICT_VARIANT[verdict]} className="mt-1.5 whitespace-normal" data-verdict={verdict}>{VERDICT_TEXT[verdict]}</Badge>
            </div>
          </div>
          <ReadingAnomaly reading={r} />
        </div>

        <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2.5" aria-label="Readings">
          {VALUES.map((v) => (
            <div key={v.name} className="min-w-0">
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

function ChartsCard({ detail, selected, onSelect }:
  { detail: MaintenanceRunDetail; selected: number; onSelect: (index: number) => void }) {
  const spans = flaggedSpans(detail.readings)
  const anomaly = hasAnomaly(detail.readings)
  const alarms = anomaly ? alarmSpans(detail.readings).length : 0
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [first, ...rest] = READING_CHARTS
  const chart = (c: typeof first, height?: number) => (
    <div key={c.kind} className="flex min-w-0 flex-col gap-1">
      <h3 className="m-0 text-[13px] font-semibold text-heading">{c.title}{c.unit !== '%' ? ` (${c.unit})` : ''}</h3>
      <Suspense fallback={<Skeleton className="h-[190px] w-full rounded-lg" />}>
        <MaintenanceChart chart={c} readings={detail.readings} events={detail.events} selected={selected} onPick={onSelect} height={height} />
      </Suspense>
    </div>
  )
  return (
    <Panel title="Readings over the run" label="Readings over the run"
      note={<>
        Shaded: the model flags a fault ({spans.length ? `${spans.length} span${spans.length === 1 ? '' : 's'}` : 'none in this run'})
        · dashed line: an event · solid line: the selected reading. Click a chart to pick the reading there.
        {anomaly && <> Ringed dot: a reading the Isolation Forest finds unusual · dashed box: an alarm ({alarms ? `${alarms} in this run` : 'none in this run'}).</>}
      </>}>
      <ul aria-label="Shading" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[12px] text-muted-foreground">
        <li className="flex items-center gap-1.5" data-legend="No Failure">
          <span aria-hidden="true" className="size-2.5 rounded-sm border border-border" />Normal: no shade
        </li>
        {FAULT_TYPES.map((t) => (
          <li key={t} className="flex items-center gap-1.5" data-legend={t}>
            <span aria-hidden="true" className="size-2.5 rounded-sm" style={{ background: faultColour(t, colours) }} />{faultName(t)}
          </li>
        ))}
        {anomaly && (
          <>
            <li className="flex items-center gap-1.5" data-legend="unusual">
              <span aria-hidden="true" className="size-2.5 rounded-full border-2 border-foreground bg-card" />Unusual reading
            </li>
            <li className="flex items-center gap-1.5" data-legend="alarm">
              <span aria-hidden="true" className="size-2.5 rounded-sm border border-dashed border-foreground/60 bg-foreground/5" />Alarm
            </li>
          </>
        )}
      </ul>
      {chart(first, 200)}
      <div className="grid grid-cols-1 gap-4 @min-[700px]:grid-cols-2">{rest.map((c) => chart(c))}</div>
    </Panel>
  )
}

function EventsCard({ events, readings, onSelect }:
  { events: MaintenanceEvent[]; readings: MaintenanceReading[]; onSelect: (index: number) => void }) {
  const times = readings.map((r) => r.reading_time)
  return (
    <Panel title="Events during the run" note="What happened on the machine during the run.">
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

function RunView({ id, causes = [], onReviewed }: { id: string; causes?: string[]; onReviewed?: () => void }) {
  const [reply, setReply] = useState<{ id: string; detail: MaintenanceRunDetail } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [reload, setReload] = useState(0) // 15-Dec: read again after a review (the selected reading stays)
  const [selected, setSelected] = useState(0)

  useEffect(() => {
    setSelected(0) // a new run starts at its first reading (the demo: an early, normal one)
  }, [id, tries])

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.run(id)
      .then((detail) => { if (!gone) setReply({ id, detail }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The run could not be read - please try again.')) })
    return () => { gone = true }
  }, [id, tries, reload])

  const detail = reply?.id === id ? reply.detail : null
  const run = detail?.run
  const readings = detail?.readings ?? []
  const select = (index: number) => setSelected(Math.max(0, Math.min(readings.length - 1, index)))

  return (
    <>
      <Path>
        {run && <><Sep /><Link to={maintenancePath({ machine: run.machine_id })} className={PATH_LINK}>{run.machine_name}</Link></>}
        <Sep /><span aria-current="page" className="font-medium text-heading">Run {id}</span>
      </Path>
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
                <dl className="m-0 grid grid-cols-1 gap-3 @min-[640px]:grid-cols-3">
                  <div className="min-w-0">
                    <dt className={CAPTION}>Machine</dt>
                    <dd className="m-0 text-[14px] font-semibold text-heading">{run.machine_name}</dd>
                    <dd className="m-0 text-[12.5px] text-muted-foreground">{run.machine_id}</dd>
                  </div>
                  <div className="min-w-0">
                    <dt className={CAPTION}>Product</dt>
                    <dd className="m-0 text-[14px] font-semibold text-heading">{run.product_description || run.product_code}</dd>
                    <dd className="m-0 text-[12.5px] text-muted-foreground">
                      SAP code <Link to={maintenancePath({ product: run.product_code })} className={PATH_LINK}
                        title="Every run of this product">{run.product_code}</Link>
                    </dd>
                  </div>
                  <div className="min-w-0">
                    <dt className={CAPTION}>Run period</dt>
                    <dd className="m-0 text-[14px] font-semibold text-heading">{periodText(run.run_start, run.run_end)}</dd>
                    <dd className="m-0 text-[12.5px] text-muted-foreground tabular-nums">
                      {count(run.readings)} readings · {count(run.flagged_readings)} flagged
                      {flaggedTypesText(run.flagged_types) ? ` (${flaggedTypesText(run.flagged_types)})` : ''}
                      {run.first_flag_time ? ` · first flag ${clockOf(run.first_flag_time) || timeText(run.first_flag_time)}` : ''}
                    </dd>
                    {(typeof run.unusual_readings === 'number' || typeof run.alarms === 'number') && (
                      <dd className="m-0 text-[12.5px] text-muted-foreground tabular-nums" data-run-anomaly="">
                        Isolation Forest: {count(run.unusual_readings ?? 0)} unusual · {count(run.alarms ?? 0)} alarm{run.alarms === 1 ? '' : 's'}
                        {typeof run.unknown_problem_readings === 'number' ? ` · ${count(run.unknown_problem_readings)} unknown problem` : ''}
                      </dd>
                    )}
                  </div>
                </dl>
              </section>
            </Card>
            {!readings.length ? <Empty>This run has no readings.</Empty> : (
              <div className="grid grid-cols-1 gap-4 @min-[1100px]:grid-cols-[minmax(0,1fr)_340px]">
                <div className="flex min-w-0 flex-col gap-4 @min-[1100px]:order-1">
                  <ChartsCard detail={detail} selected={selected} onSelect={select} />
                  {Array.isArray(detail.alarms) && (
                    <RunAlarms alarms={detail.alarms} causes={causes} onSaved={() => { setReload((n) => n + 1); onReviewed?.() }} />
                  )}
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
        <h2 className="m-0 text-[15px] font-semibold text-heading">No machine health results yet</h2>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
          Run the ML step first - an admin runs it after each data load; it reads the machine data and trains the
          model.
        </p>
        {message && <p className="m-0 text-[12.5px] text-muted-foreground">{message}</p>}
      </div>
    </Card>
  )
}

/** 15-Dec: the start page with the Isolation Forest: the two models, the machines, the products and the limits - or
 *  the alarms (a tab; the overview's open alarms on its label). */
function AnomalyStart({ overview, onReviewed }: { overview: MaintenanceOverview; onReviewed: () => void }) {
  const [tab, setTab] = useState<'overview' | 'alarms'>('overview')
  const anomaly = overview.anomaly!
  const open = overview.reviews?.open_alarms
  return (
    <>
      <Segmented aria-label="Machine Health view" className="self-start">
        <SegmentedItem pressed={tab === 'overview'} onClick={() => setTab('overview')} data-tab="overview">
          <Activity aria-hidden="true" />Models and machines
        </SegmentedItem>
        <SegmentedItem pressed={tab === 'alarms'} onClick={() => setTab('alarms')} data-tab="alarms">
          <Siren aria-hidden="true" />Alarms{typeof open === 'number' ? ` (${count(open)} open)` : ''}
        </SegmentedItem>
      </Segmented>
      {tab === 'alarms' ? <AlarmsView machines={overview.machines} onReviewed={onReviewed} /> : (
        <>
          <TwoModels anomaly={anomaly}>
            <ModelCard model={overview.model} runAt={overview.run_at} side />
          </TwoModels>
          <MachineCards machines={overview.machines} anomaly />
          <ProductCards products={overview.products} />
          <LimitsSection anomaly={anomaly} levels={overview.alarm_levels ?? []} reviews={overview.reviews} />
        </>
      )}
    </>
  )
}

/** 18-Dec: what this page shows, for the page assistant (pageHelp.tsx): the machine / product / run picked, the
 *  model's accuracy and false alarms, the alarm reviews and each machine's runs and flagged runs. */
export function maintenanceHelpContext(overview: MaintenanceOverview | null, pick: { machine: string; product: string; run: string }): PageHelpContext {
  const title = 'Machine Health'
  const selection = { machine: pick.machine, product: pick.product, run: pick.run }
  if (!overview) return { title, selection }
  if (!overview.ready) return { title, selection, summary: ['The machine health results are not ready yet'] }
  const summary: string[] = []
  const m = overview.model
  if (m) summary.push(`Fault model ${m.model}: accuracy ${m.accuracy_pct}%, false alarms ${m.false_flag_pct}% on ${m.test_runs} held-out runs`)
  const a = overview.anomaly
  if (a) summary.push(`Unusual-reading model ${a.model}: alarm level ${a.level.level}, ${a.repeat_needed} unusual readings in a row make an alarm`)
  const r = overview.reviews
  if (r) summary.push(`Alarm reviews: ${r.total} reviewed, ${r.confirmed} confirmed, ${r.false_alarms} false alarms, ${r.open_alarms} open`)
  const machines = overview.machines ?? []
  summary.push(`Machines: ${machines.length}, runs ${machines.reduce((n, x) => n + x.runs, 0)}, flagged runs ${machines.reduce((n, x) => n + x.flagged_runs, 0)}`)
  for (const x of [...machines].sort((p, q) => q.flagged_runs - p.flagged_runs).slice(0, 8)) {
    summary.push(`${x.machine_id} ${x.machine_name}: ${x.runs} runs, ${x.flagged_runs} flagged${x.alarms ? `, ${x.alarms} alarms` : ''}`)
  }
  return { title, selection, summary }
}

export default function MaintenancePage({ machine = '', product = '', run = '' }: { machine?: string; product?: string; run?: string }) {
  const [overview, setOverview] = useState<MaintenanceOverview | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)

  /** 15-Dec: after a review the overview's counts are read again, quietly (a failure keeps the old ones). */
  function refreshOverview() {
    maintenanceApi.overview().then(setOverview).catch(() => undefined)
  }

  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.overview()
      .then((reply) => { if (!gone) setOverview(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The machine health data can't be read right now.")) })
    return () => { gone = true }
  }, [tries])
  usePageHelpContext('maintenance', maintenanceHelpContext(overview, { machine, product, run })) // 18-Dec: the page assistant

  return (
    <section aria-label="Machine health" className="ui-scope @container flex min-w-0 flex-col gap-4" data-maintenance="">
      <AboutNote />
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
            {run ? (
              <RunView key={run} id={run} causes={(overview.reviews?.causes ?? []).map((c) => c.cause)} onReviewed={refreshOverview} />
            ) : machine || product ? <RunsView key={`${machine}|${product}`} machine={machine} product={product} overview={overview} />
              : overview.anomaly ? <AnomalyStart overview={overview} onReviewed={refreshOverview} />
              : (
                <>
                  <ModelCard model={overview.model} runAt={overview.run_at} />
                  <MachineCards machines={overview.machines} />
                  <ProductCards products={overview.products} />
                </>
              )}
          </>
        )}
    </section>
  )
}
