// 22-Dec (owner, both machine types): the Machines flow of Machine Maintenance (/maintenance) - it replaces the Turning centre
// box, the "Two models" section and the Alarms tab. No long text: cards, counts and one chart.
// 23-Dec (owner): one page per step, each with its own address, a Back button and a path (Machines > Turning centre >
// L-01 > Heat dissipation); the new page slides in from the right (going back: from the left).
// 1. Machines (/maintenance): the two big type cards, Turning centre and Machining Centre (GET /api/maintenance/machines)
//    - big icon, name, status (a softly pulsing dot), a big health ring (the share of healthy runs = runs with nothing
//    flagged; thresholds in maintenanceVisuals.tsx), Machines / Runs / Flagged and the type's machines as chips (short
//    name, a dot in its health colour, its healthy-run %). A card opens its type's page, a chip that machine's page.
// 2. A type (?type=turning): its machines as big cards (name, status, health ring, Runs / Flagged and a sparkline of
//    its flagged runs per 14 days, the last 6 months, that draws itself in), then the failure forecast of the type
//    (24-Dec: 14-day steps, 6 months back and 8 weeks ahead; newer vs older, each machine's one-year average ahead
//    dashed; one usable machine: that one alone) with its description box when the page's details are shown.
// 3. A machine (?machine=MC01): its categories as cards - Normal and the fault types it has runs of, the fault types by
//    count - each with its icon, its run count and a small bar of its share of the machine's runs.
// 4. A category (?machine=MC01&category=power): its top 3 runs (a fault type: the most flagged readings / highest fault
//    probability first; Normal: the most recent first) sliding in one by one with a coloured left edge (green Normal,
//    orange a fault run with a fault probability of 80 % or more, amber the other fault runs) - the PART it made (not the
//    product), the run, the date and a small bar of the fault probability; "Show more" adds 5 a click (GET
//    /api/maintenance/machine/runs), hidden when none are left. A run opens the run page (?run=R0006&category=power).
// 23-Dec (owner): every health percentage explains itself - the big rings with an arrow and one short line, every ring and
// chip with how it is worked out on mouse over / focus / tap (HealthTip in maintenanceVisuals.tsx). A card with a ring is
// a box with its own button stretched under the content (OPEN_CARD), so the ring's button is not inside another button.
// Back: one step up - the browser's Back when the page before was that step (a forward click passes the page it came
// from along in the history state), else a new visit to it. On open the cards rise in one after the other and their
// numbers count up; the gear turns / the spindle spins on hover. Calm only - nothing flashes or bounces. Nothing moves
// for people who asked for less motion (prefers-reduced-motion): the pages change at once, no count-up, pulse or spin.
import { ArrowRight, ChevronDown, ChevronLeft, ChevronRight, Cog, Drill, Loader2, type LucideIcon } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import {
  type CSSProperties, Fragment, type ReactNode, Suspense, lazy, useCallback, useEffect, useId, useMemo, useRef, useState,
} from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { forecastAsk } from '../charts/chartAsk'
import { type Colours, readColours, wantsMotion } from '../charts/chartOption'
import { blockText, forecastLabel, forecastOption, machineColour, shortDay } from '../charts/maintenanceForecastOption'
import { faultColour } from '../charts/maintenanceOption'
import useThemeName from '../charts/useThemeName'
import { maintenanceApi } from '../maintenanceApi'
import type {
  CategoryKey, MachineCategory, MachineInfo, MachineRun, MachineTypeGroup, MachinesReply,
} from '../maintenanceTypes'
import { askAbout } from '../pageHelpClick'
import { Link, useRouter } from '../router'
import { CountText } from './MotionCard'
import { dayOf, maintenancePath } from './maintenanceData'
import { CAPTION, ChartWithNote, Empty, ErrorBox, PATH_LINK, Panel, TILE, count, pct } from './maintenanceParts'
import {
  CATEGORY_ICON, HEALTH_COLOUR, HealthCallout, HealthTip, RingTip, Sparkline, StatusDot, healthLevel, healthyShare,
} from './maintenanceVisuals'

const ForecastChart = lazy(() => import('../charts/MaintenanceForecastChart'))

/** Runs on screen first, and how many more each "Show more" adds. */
export const RUNS_FIRST = 3
export const RUNS_MORE = 5
/** A fault run with a fault probability at or above this has an orange left edge; below it amber. */
export const HIGH_PROBABILITY = 0.8
/** How long a page takes to slide in (seconds). */
export const SLIDE_SECONDS = 0.28

const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1]
const CARD_STAGGER = 0.14 // seconds between the cards rising in
const SHADOW = 'shadow-[0_6px_18px_-14px_rgba(17,16,16,.35)] dark:shadow-none'
const SHELL = `min-w-0 overflow-hidden rounded-xl border border-border border-l-4 bg-card text-card-foreground ${SHADOW} `
  + 'transition-[box-shadow,transform,border-color] duration-300 hover:shadow-[0_14px_30px_-18px_rgba(17,16,16,.45)]'
// a card that is a button (a machine, a category): a coloured left edge, lifts a little on hover
const CARD = `group flex w-full min-w-0 rounded-xl border border-border border-l-4 bg-card text-left text-card-foreground ${SHADOW} `
  + 'outline-none transition-[box-shadow,background-color,transform] duration-300 '
  + 'hover:shadow-[0_14px_30px_-18px_rgba(17,16,16,.45)] focus-visible:ring-3 focus-visible:ring-ring/40 dark:hover:bg-accent'
// the button of a card with a ring: it covers the whole card, under the content (which lets the clicks through)
const OPEN_CARD = 'absolute inset-0 cursor-pointer rounded-[inherit] outline-none focus-visible:ring-3 focus-visible:ring-ring/40 focus-visible:ring-inset'
const NORMAL_COLOUR = 'var(--color-success)'

const ICONS: Record<string, LucideIcon> = { turning: Cog, machining: Drill }
const ICON_MOTION: Record<string, string> = { turning: 'mm-gear', machining: 'mm-spindle' } // maintenanceMachines.css

type Step = 'types' | 'type' | 'machine' | 'category'
const DEPTH: Record<Step, number> = { types: 0, type: 1, machine: 2, category: 3 }

/** GET /api/maintenance/machines (the flow; the run page reads it for its path). */
export function useMachines() {
  const [reply, setReply] = useState<MachinesReply | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let gone = false
    setError('')
    maintenanceApi.machines()
      .then((value) => { if (!gone) setReply(value) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The machines can't be read right now.")) })
    return () => { gone = true }
  }, [tries])
  return { reply, error, retry: () => setTries((n) => n + 1) }
}

function categoryColour(c: Pick<MachineCategory, 'key' | 'failure_type'>, colours: Colours): string {
  return c.key === 'normal' ? NORMAL_COLOUR : faultColour(c.failure_type, colours)
}

/** A machine's short name: the name without its type ('Turning centre L-01' -> 'L-01'); a name that does not start
 *  with its type: the machine id. */
export function machineShortName(machine: Pick<MachineInfo, 'machine_id' | 'machine_name' | 'machine_type'>, typeName: string): string {
  const name = (machine.machine_name ?? '').trim()
  for (const prefix of [typeName, machine.machine_type]) {
    const p = (prefix ?? '').trim()
    if (p && name.toLowerCase().startsWith(`${p.toLowerCase()} `)) return name.slice(p.length).trim()
  }
  return machine.machine_id
}

// ------------------------------------------------------------------------------------------------ Back and the path

const here = () => window.location.pathname + window.location.search
/** The history state a step's forward click passes along: the page it came from (the Back button reads it). */
export const cameFrom = () => ({ mhFrom: here() })

/** The same page, whatever the order of its address's parts. */
function samePlace(a: string, b: string): boolean {
  const norm = (path: string) => {
    const url = new URL(path, 'http://x')
    url.searchParams.sort()
    return url.pathname + url.search
  }
  return norm(a) === norm(b)
}

export interface Crumb { label: string; to?: string }

/** The bar on top of a step's page: Back (one step up) and the path, each step a link; `action` at its right. Back is
 *  the browser's Back when the page before was `parent` (or one of `also`), else a new visit to `parent`. */
export function StepBar({ crumbs, parent, also = [], action }:
  { crumbs: Crumb[]; parent: string; also?: string[]; action?: ReactNode }) {
  const { navigate, state } = useRouter()
  const from = (state as { mhFrom?: unknown } | null)?.mhFrom
  const back = () => {
    if (typeof from === 'string' && [parent, ...also].some((p) => samePlace(p, from))) window.history.back()
    else navigate(parent, { state: cameFrom() })
  }
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2" data-step-bar="">
      <Button type="button" variant="outline" size="sm" onClick={back} data-back={parent}>
        <ChevronLeft aria-hidden="true" />Back
      </Button>
      <nav aria-label="Machine Maintenance path" className="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-[13px]">
        {crumbs.map((c, i) => (
          <Fragment key={`${i}|${c.label}`}>
            {i > 0 && <ChevronRight aria-hidden="true" className="size-3.5 text-faint" />}
            {c.to ? <Link to={c.to} state={cameFrom()} className={PATH_LINK}>{c.label}</Link>
              : <span aria-current="page" className="font-medium text-heading">{c.label}</span>}
          </Fragment>
        ))}
      </nav>
      {action}
    </div>
  )
}

/** The run page's path and its Back step: Machines > the type > the machine > the category it was opened from > the
 *  run, as far as the machines reply knows them (no reply: Machines > the machine's name > the run). */
export function runSteps(reply: MachinesReply | null, run: { machine_id: string; machine_name: string } | undefined,
  category: string, id: string): { crumbs: Crumb[]; parent: string } {
  const crumbs: Crumb[] = [{ label: 'Machines', to: maintenancePath() }]
  let parent = maintenancePath()
  if (run) {
    const types = reply?.ready ? reply.types : []
    const machine = types.flatMap((g) => g.machines).find((m) => m.machine_id === run.machine_id)
    const group = machine ? types.find((g) => g.key === machine.type_key) : undefined
    if (group) crumbs.push({ label: group.name, to: maintenancePath({ type: group.key }) })
    parent = maintenancePath({ machine: run.machine_id })
    crumbs.push({ label: machine && group ? machineShortName(machine, group.name) : run.machine_name, to: parent })
    const picked = machine?.categories?.find((c) => c.key === category)
    if (picked) {
      parent = maintenancePath({ machine: run.machine_id, category: picked.key })
      crumbs.push({ label: picked.name, to: parent })
    }
  }
  crumbs.push({ label: `Run ${id}` })
  return { crumbs, parent }
}

/** A step page's title: an icon tile, the name and what follows it (a status, a count). */
function PageTitle({ icon: Icon, colour, title, children }:
  { icon?: LucideIcon; colour?: string; title: string; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
      {Icon && (
        <span aria-hidden="true" className={cn('flex size-11 flex-none items-center justify-center rounded-xl',
          !colour && 'bg-primary-soft text-primary')}
          style={colour ? { color: colour, background: `color-mix(in srgb, ${colour} 14%, transparent)` } : undefined}>
          <Icon className="size-6" />
        </span>
      )}
      <h2 className="m-0 min-w-0 text-[20px] leading-tight font-semibold text-heading">{title}</h2>
      {children}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ 1. Machines

/** Numbers in small grey tiles, each counting up. */
function Kpis({ items, big }: { items: [string, number][]; big?: boolean }) {
  return (
    <span className={cn('grid w-full gap-2.5', items.length === 3 ? 'grid-cols-3' : 'grid-cols-2', big && 'max-w-[26rem]')}>
      {items.map(([label, n]) => (
        <span key={label} data-kpi={label.toLowerCase()} {...askAbout({ name: label === 'Flagged' ? 'Flagged runs' : label, value: count(n) })}
          className={cn('flex min-w-0 flex-col rounded-lg bg-muted', big ? 'items-center gap-0.5 px-3 py-2.5' : 'px-3 py-2')}>
          <span className={CAPTION}>{label}</span>
          <CountText text={count(n)} className={cn('leading-tight font-semibold tabular-nums', big ? 'text-[24px]' : 'text-[20px]',
            label === 'Flagged' && n > 0 ? 'text-warning' : 'text-heading')} />
        </span>
      ))}
    </span>
  )
}

/** The share of normal runs of a ring or a chip, for a question. */
const normalRuns = (share: number | null) => ({ name: 'Share of normal runs', value: share === null ? '' : `${share}%`, missing: share === null })

/** A machine on its type card: a small chip with its short name, a dot in its health colour and its share of healthy
 *  runs; a click opens that machine's page. */
function MachineChip({ machine, typeName, index, moves, delay, onOpen }:
  { machine: MachineInfo; typeName: string; index: number; moves: boolean; delay: number; onOpen: () => void }) {
  const share = healthyShare(machine.runs, machine.flagged_runs)
  const level = healthLevel(share)
  const short = machineShortName(machine, typeName)
  const text = share === null ? '-' : `${share}%`
  return (
    <motion.li className="min-w-0"
      initial={moves ? { opacity: 0, y: 8 } : false} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: EASE, delay: moves ? delay + index * 0.07 : 0 }}>
      <HealthTip runs={machine.runs} flagged={machine.flagged_runs} name={machine.machine_name}>
        <button type="button" onClick={onOpen} aria-label={`${short} ${text}`} data-machine-chip={machine.machine_id} data-level={level}
          {...askAbout({ item: machine.machine_name, ...normalRuns(share) })}
          className={cn('inline-flex items-center gap-2 rounded-full border border-border bg-card px-3.5 py-1.5 text-[13px] font-semibold',
            'text-heading outline-none transition-[box-shadow,background-color,transform] duration-300 hover:bg-accent',
            'hover:shadow-[0_8px_18px_-12px_rgba(17,16,16,.45)] focus-visible:ring-3 focus-visible:ring-ring/40', moves && 'hover:-translate-y-px')}>
          <span>{short}</span>
          <span aria-hidden="true" className="inline-block size-2 flex-none rounded-full"
            style={{ background: share === null ? 'var(--color-border)' : HEALTH_COLOUR[level] }} />
          <span className="tabular-nums text-muted-foreground">{text}</span>
        </button>
      </HealthTip>
    </motion.li>
  )
}

/** One machine type: a tall card that rises in - big icon, name and status, a big health ring, its three numbers
 *  counting up and its machines as chips. The card opens the type's page, a chip the machine's page. */
function TypeCard({ group, index, moves, onOpen, onMachine }:
  { group: MachineTypeGroup; index: number; moves: boolean; onOpen: () => void; onMachine: (id: string) => void }) {
  const Icon = ICONS[group.key] ?? Cog
  const nameId = useId()
  const share = healthyShare(group.runs, group.flagged_runs)
  const level = healthLevel(share)
  const delay = index * CARD_STAGGER
  return (
    <motion.li data-type-tile={group.key} className="min-w-0"
      initial={moves ? { opacity: 0, y: 26 } : false} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: EASE, delay: moves ? delay : 0 }}>
      <div data-ask-item={group.name} className={cn(SHELL, 'mm-big flex h-full flex-col', moves && 'hover:-translate-y-0.5')}
        style={{ borderLeftColor: HEALTH_COLOUR[level] }}>
        <div data-type-card={group.key}
          className="mm-ring-card relative flex w-full min-w-0 flex-1 flex-col rounded-t-xl">
          <button type="button" onClick={onOpen} aria-labelledby={nameId} data-card-open="" {...askAbout(normalRuns(share))} className={OPEN_CARD} />
          <div className="pointer-events-none relative flex w-full flex-1 flex-col items-center justify-center gap-4 px-8 pt-6 pb-5 text-center max-[520px]:px-5">
            <ChevronRight aria-hidden="true" className="absolute top-5 right-5 size-5 text-faint" />
            <span className="flex flex-col items-center gap-2">
              <span aria-hidden="true" className="flex size-14 flex-none items-center justify-center rounded-2xl bg-primary-soft text-primary">
                <Icon className={cn('size-7', moves && ICON_MOTION[group.key])} data-type-icon={group.key} />
              </span>
              <span id={nameId} className="text-[21px] leading-tight font-semibold text-heading">{group.name}</span>
              <StatusDot level={level} />
            </span>
            <span className="mm-ring-row">
              <RingTip runs={group.runs} flagged={group.flagged_runs} name={group.name} onOpen={onOpen} size={140} stroke={11}
                moves={moves} delay={delay + 0.25} />
              <HealthCallout share={share} moves={moves} delay={delay + 0.8} />
            </span>
            <Kpis big items={[['Machines', group.machines.length], ['Runs', group.runs], ['Flagged', group.flagged_runs]]} />
          </div>
        </div>
        {group.machines.length > 0 && (
          <ul className="m-0 flex list-none flex-wrap justify-center gap-2 border-t border-border px-6 py-3.5"
            aria-label={`${group.name} machine maintenance`}>
            {group.machines.map((m, j) => (
              <MachineChip key={m.machine_id} machine={m} typeName={group.name} index={j} moves={moves} delay={delay + 0.5}
                onOpen={() => onMachine(m.machine_id)} />
            ))}
          </ul>
        )}
      </div>
    </motion.li>
  )
}

function TypesPage({ reply, moves, go }: { reply: MachinesReply; moves: boolean; go: (path: string) => void }) {
  return (
    <section aria-label="Machines" className="flex min-w-0 flex-col gap-3">
      <h2 className="m-0 text-[15px] leading-snug font-semibold text-heading">Machines</h2>
      <ul className="m-0 grid list-none grid-cols-1 gap-4 p-0 @min-[640px]:grid-cols-2" aria-label="Machine types">
        {reply.types.map((g, i) => (
          <TypeCard key={g.key} group={g} index={i} moves={moves}
            onOpen={() => go(maintenancePath({ type: g.key }))} onMachine={(id) => go(maintenancePath({ machine: id }))} />
        ))}
      </ul>
    </section>
  )
}

// ------------------------------------------------------------------------------------------------ 2. a type

/** A machine of the type: a big card - its name, status, health ring, Runs / Flagged and a sparkline of its flagged runs
 *  per 14 days (the same scale for every machine of the type). */
function MachineCard({ machine, index, moves, sparkMax, onOpen }:
  { machine: MachineInfo; index: number; moves: boolean; sparkMax: number; onOpen: () => void }) {
  const nameId = useId()
  const level = healthLevel(healthyShare(machine.runs, machine.flagged_runs))
  const colour = HEALTH_COLOUR[level]
  const blocks = machine.blocks ?? []
  const delay = 0.1 + index * 0.09
  return (
    <motion.li className="min-w-0"
      initial={moves ? { opacity: 0, y: 18 } : false} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: EASE, delay: moves ? delay : 0 }}>
      <div data-machine-card={machine.machine_id} data-ask-item={machine.machine_name} className={cn(CARD, 'relative h-full', moves && 'hover:-translate-y-0.5')}
        style={{ borderLeftColor: colour }}>
        <button type="button" onClick={onOpen} aria-labelledby={nameId} data-card-open="" className={OPEN_CARD}
          {...askAbout(normalRuns(healthyShare(machine.runs, machine.flagged_runs)))} />
        <div className="pointer-events-none relative flex w-full min-w-0 flex-col gap-4 p-5 max-[520px]:p-4">
          <span className="flex w-full min-w-0 items-start gap-3">
            <span className="min-w-0 flex-1">
              <span id={nameId} className="block truncate text-[17px] font-semibold text-heading">{machine.machine_name}</span>
              <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
                <StatusDot level={level} />
                <Badge variant={machine.age === 'newer' ? 'info' : 'secondary'} data-age={machine.age ?? ''}>{machine.label}</Badge>
              </span>
            </span>
            <ChevronRight aria-hidden="true" className="size-5 flex-none text-faint transition-transform group-hover:translate-x-0.5" />
          </span>
          <span className="flex w-full min-w-0 items-center gap-5 max-[520px]:flex-col max-[520px]:items-stretch">
            <span className="flex flex-none justify-center">
              <RingTip runs={machine.runs} flagged={machine.flagged_runs} name={machine.machine_name} onOpen={onOpen} size={112} stroke={9}
                moves={moves} delay={delay + 0.2} />
            </span>
            <span className="flex min-w-0 flex-1 flex-col gap-3">
              <Kpis items={[['Runs', machine.runs], ['Flagged', machine.flagged_runs]]} />
              {blocks.length > 1 && (
                <span className="flex min-w-0 flex-col gap-1">
                  <Sparkline periods={blocks.map((b) => shortDay(b.period))} values={blocks.map((b) => b.flagged_runs)} max={sparkMax}
                    colour={colour} moves={moves} delay={delay + 0.3} width={240} />
                  <span className="text-[11px] text-muted-foreground">Flagged runs per 14 days, last 6 months</span>
                </span>
              )}
            </span>
          </span>
        </div>
      </div>
    </motion.li>
  )
}

/** The newer vs older failure forecast of a machine type (one usable machine: that one alone). */
function ForecastPanel({ group }: { group: MachineTypeGroup }) {
  const series = useMemo(() => group.forecast?.series ?? [], [group.forecast])
  const make = useCallback((colours: Colours) => forecastOption({ series, colours }), [series])
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const title = series.length > 1 ? 'Failure forecast: newer vs older' : 'Failure forecast'
  return (
    <Panel title={`${group.name} · ${title}`} label="Failure forecast">
      {!series.length ? <Empty>Data unavailable: no runs per 14 days yet.</Empty> : (
        <>
          <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[560px]:grid-cols-2" aria-label="Next 14 days">
            {series.map((s, i) => (
              <li key={s.machine_id} className={TILE} data-forecast-tile={s.machine_id}
                {...askAbout({ name: `Usual share of flagged runs for the next 14 days of ${s.label}`, value: pct(s.forecast[0]?.rate_pct) })}>
                <span className={cn(CAPTION, 'flex items-center gap-1.5')}>
                  <span aria-hidden="true" className="size-2 rounded-full" style={{ background: machineColour(i, colours) }} />
                  {s.label} · Next 14 days
                </span>
                <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{pct(s.forecast[0]?.rate_pct)}</span>
                <span className="block text-[11.5px] text-muted-foreground tabular-nums">of runs flagged{s.forecast[0] ? ` · ${blockText(s.forecast[0])}` : ''}</span>
              </li>
            ))}
          </ul>
          <ChartWithNote name="forecast" lines={[
            'Share of runs flagged, per 14 days. No point = no run in those days.',
            'Same count as the machine card: flagged runs out of all runs.',
            'A machine has only a few runs in 14 days, so its line jumps.',
            "Dashed: the machine's average of the last year, its usual level - not the day a fault comes.",
            ...(series.length > 1 ? ['Higher dashed line = the machine that needs care first.'] : []),
            ...(group.forecast?.as_of ? [`Readings up to ${dayOf(group.forecast.as_of)}.`] : []),
          ]} title="Runs flagged per 14 days (%)">
            <Suspense fallback={<Skeleton className="h-[240px] w-full rounded-lg" />}>
              <ForecastChart name="forecast" make={make} height={240} label={forecastLabel(series)}
                onAsk={(click) => forecastAsk('Runs flagged per 14 days', series, click)} />
            </Suspense>
          </ChartWithNote>
        </>
      )}
    </Panel>
  )
}

function TypePage({ group, moves, go, details }:
  { group: MachineTypeGroup; moves: boolean; go: (path: string) => void; details?: ReactNode }) {
  const level = healthLevel(healthyShare(group.runs, group.flagged_runs))
  const sparkMax = Math.max(1, ...group.machines.flatMap((m) => (m.blocks ?? []).map((b) => b.flagged_runs)))
  return (
    <>
      <StepBar crumbs={[{ label: 'Machines', to: maintenancePath() }, { label: group.name }]} parent={maintenancePath()}
        action={group.forecast?.series?.length ? details : undefined} />
      <PageTitle icon={ICONS[group.key] ?? Cog} title={group.name}><StatusDot level={level} /></PageTitle>
      {!group.machines.length ? <Empty>Data unavailable: no machines of this type yet.</Empty> : (
        <ul className="m-0 grid list-none grid-cols-1 gap-4 p-0 @min-[760px]:grid-cols-2" aria-label={`${group.name} machines`}>
          {group.machines.map((m, j) => (
            <MachineCard key={m.machine_id} machine={m} index={j} moves={moves} sparkMax={sparkMax}
              onOpen={() => go(maintenancePath({ machine: m.machine_id }))} />
          ))}
        </ul>
      )}
      <ForecastPanel group={group} />
    </>
  )
}

// ------------------------------------------------------------------------------------------------ 3. a machine

/** A category of the machine: a card with its icon, its run count (counting up) and a bar of its share of the
 *  machine's runs that grows from 0. */
function CategoryCard({ category, index, moves, colour, total, onOpen }:
  { category: MachineCategory; index: number; moves: boolean; colour: string; total: number; onOpen: () => void }) {
  const Icon = CATEGORY_ICON[category.key]
  const share = total > 0 ? Math.min(100, (100 * category.runs) / total) : 0
  return (
    <motion.li className="min-w-0"
      initial={moves ? { opacity: 0, y: 14 } : false} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: EASE, delay: moves ? 0.05 + index * 0.07 : 0 }}>
      <button type="button" onClick={onOpen} data-category={category.key}
        {...askAbout({ name: `${category.name} runs`, value: `${count(category.runs)} (${Math.round(share)}% of the machine's runs)` })}
        className={cn(CARD, 'h-full flex-col gap-3 p-4', moves && 'hover:-translate-y-0.5')} style={{ borderLeftColor: colour }}>
        <span className="flex w-full min-w-0 items-center gap-3">
          <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-lg"
            style={{ color: colour, background: `color-mix(in srgb, ${colour} 14%, transparent)` }} data-category-icon={category.key}>
            {Icon && <Icon className="size-5" />}
          </span>
          <span className="min-w-0 flex-1 text-[15px] leading-snug font-semibold text-heading">{category.name}</span>
          <ChevronRight aria-hidden="true" className="size-4 flex-none text-faint transition-transform group-hover:translate-x-0.5" />
        </span>
        <span className="flex items-baseline gap-1.5" data-category-runs-count="">
          <CountText text={count(category.runs)} className="text-[26px] leading-none font-semibold text-heading tabular-nums" />
          <span className="text-[12.5px] text-muted-foreground">run{category.runs === 1 ? '' : 's'}</span>
        </span>
        <span aria-hidden="true" className="flex w-full min-w-0 items-center gap-2">
          <span className="block h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-muted">
            <motion.span className="block h-full rounded-full" style={{ background: colour } as CSSProperties}
              data-category-bar={share.toFixed(1)} initial={moves ? { width: 0 } : false} animate={{ width: `${Math.max(2, share).toFixed(1)}%` }}
              transition={{ duration: 0.8, ease: EASE, delay: moves ? 0.15 + index * 0.07 : 0 }} />
          </span>
          <span className="text-[11.5px] text-muted-foreground tabular-nums">{Math.round(share)}%</span>
        </span>
      </button>
    </motion.li>
  )
}

function MachinePage({ group, machine, moves, colours, go }:
  { group: MachineTypeGroup; machine: MachineInfo; moves: boolean; colours: Colours; go: (path: string) => void }) {
  const categories = machine.categories ?? []
  const total = Math.max(machine.runs, ...categories.map((c) => c.runs), 0)
  return (
    <>
      <StepBar parent={maintenancePath({ type: group.key })} crumbs={[
        { label: 'Machines', to: maintenancePath() }, { label: group.name, to: maintenancePath({ type: group.key }) },
        { label: machineShortName(machine, group.name) }]} />
      <PageTitle icon={ICONS[group.key] ?? Cog} title={machine.machine_name}>
        <StatusDot level={healthLevel(healthyShare(machine.runs, machine.flagged_runs))} />
      </PageTitle>
      {!categories.length ? <Empty>Data unavailable: no scored runs on this machine yet.</Empty> : (
        <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(250px,1fr))] gap-3 p-0" aria-label="Categories"
          data-machine-view={machine.machine_id}>
          {categories.map((c, i) => (
            <CategoryCard key={c.key} category={c} index={i} moves={moves} colour={categoryColour(c, colours)} total={total}
              onOpen={() => go(maintenancePath({ machine: machine.machine_id, category: c.key }))} />
          ))}
        </ul>
      )}
    </>
  )
}

// ------------------------------------------------------------------------------------------------ 4. a category

/** The small indicator of a run: a bar of its highest fault probability in the category's colour. */
function RunIndicator({ run, normal, colour }: { run: MachineRun; normal: boolean; colour: string }) {
  const share = run.max_probability === null ? null : run.max_probability * 100
  return (
    <span className="flex min-w-0 flex-col items-end gap-1" data-run-indicator="">
      <span className="text-[12px] font-semibold text-heading tabular-nums">
        {normal ? 'No flags' : `${count(run.flagged)} flagged`}
      </span>
      <span className="block h-1.5 w-16 overflow-hidden rounded-full bg-muted" title={`Highest fault probability ${pct(share)}`}>
        <span className="block h-full rounded-full" style={{ width: `${Math.max(3, Math.min(100, share ?? 0))}%`, background: colour }} />
      </span>
      <span className="text-[11px] text-muted-foreground tabular-nums">{pct(share)}</span>
    </span>
  )
}

/** The left edge of a run: green Normal; a fault run orange at a high fault probability, else amber. */
export function runEdge(run: Pick<MachineRun, 'max_probability'>, normal: boolean): 'green' | 'orange' | 'amber' {
  if (normal) return 'green'
  return (run.max_probability ?? 0) >= HIGH_PROBABILITY ? 'orange' : 'amber'
}
const EDGE_COLOUR = { green: 'var(--color-success)', orange: 'var(--mm-act)', amber: 'var(--color-warning)' }

/** A run's place in its batch (the first 3, then each 5 of "Show more"): each batch slides in from its first row. */
const inBatch = (index: number) => (index < RUNS_FIRST ? index : (index - RUNS_FIRST) % RUNS_MORE)

function RunRow({ run, category, colour, index, moves }:
  { run: MachineRun; category: CategoryKey; colour: string; index: number; moves: boolean }) {
  const normal = category === 'normal'
  const edge = runEdge(run, normal)
  return (
    <motion.li className="min-w-0" initial={moves ? { opacity: 0, x: -24 } : false} animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.4, ease: EASE, delay: moves ? 0.1 + inBatch(index) * 0.07 : 0 }}>
      <Link to={maintenancePath({ run: run.run_id, category })} state={cameFrom()} data-run={run.run_id} data-edge={edge}
        {...askAbout({ card: `run ${run.run_id}${run.part ? `, ${run.part.name}` : ''}`,
          value: `${count(run.flagged)} flagged readings, highest fault probability ${pct(run.max_probability === null ? null : run.max_probability * 100)}` })}
        className={cn('mi-shell-link group grid min-w-0 grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 rounded-xl border border-border',
          'border-l-4 bg-card px-4 py-3 text-card-foreground no-underline outline-none transition-[box-shadow,background-color]',
          'hover:bg-accent hover:shadow-[0_12px_26px_-18px_rgba(17,16,16,.45)] focus-visible:ring-3 focus-visible:ring-ring/40')}
        style={{ borderLeftColor: EDGE_COLOUR[edge] }}>
        <span className="min-w-0">
          <span className="block text-[14.5px] font-semibold text-heading">{run.part ? run.part.name : 'Part unavailable'}</span>
          <span className="block truncate text-[12px] text-muted-foreground">
            Run {run.run_id}{run.part ? ` · ${run.part.code}` : ''} · {dayOf(run.run_start)}
          </span>
        </span>
        <RunIndicator run={run} normal={normal} colour={colour} />
        <ArrowRight aria-hidden="true" className="size-4 flex-none text-faint transition-transform group-hover:translate-x-0.5" />
      </Link>
    </motion.li>
  )
}

/** A category's runs: the top 3, then 5 more a click. */
function CategoryRuns({ machine, category, colour, moves }:
  { machine: MachineInfo; category: MachineCategory; colour: string; moves: boolean }) {
  const [runs, setRuns] = useState<MachineRun[]>([])
  const [total, setTotal] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback((offset: number, limit: number) => {
    let gone = false
    setLoading(true)
    setError('')
    maintenanceApi.machineRuns(machine.machine_id, category.key, offset, limit)
      .then((reply) => {
        if (gone) return
        setRuns((old) => [...old.slice(0, offset), ...reply.runs])
        setTotal(reply.total)
        setLoading(false)
      })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setError(problemText(err, "These runs can't be read right now."))
        setLoading(false)
      })
    return () => { gone = true }
  }, [machine.machine_id, category.key])

  useEffect(() => load(0, RUNS_FIRST), [load])

  const left = total === null ? 0 : total - runs.length
  return (
    <section aria-label={`${category.name} runs`} className="flex min-w-0 flex-col gap-2.5" data-category-runs={category.key}>
      {error && <ErrorBox onRetry={() => load(runs.length, runs.length ? RUNS_MORE : RUNS_FIRST)}>{error}</ErrorBox>}
      {total === null && loading ? (
        <div className="flex flex-col gap-2" aria-hidden="true">
          {Array.from({ length: RUNS_FIRST }, (_, i) => <Skeleton key={i} className="h-16 w-full rounded-xl" />)}
        </div>
      ) : total === 0 ? <Empty>Data unavailable: no {category.name.toLowerCase()} runs on this machine.</Empty> : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Runs">
          {runs.map((run, i) => <RunRow key={run.run_id} run={run} category={category.key} colour={colour} index={i} moves={moves} />)}
        </ul>
      )}
      {left > 0 && (
        <Button type="button" variant="outline" size="sm" className="self-start" disabled={loading}
          onClick={() => load(runs.length, RUNS_MORE)} data-show-more="">
          {loading ? <Loader2 aria-hidden="true" className="animate-spin" /> : <ChevronDown aria-hidden="true" />}
          Show more ({count(Math.min(RUNS_MORE, left))} of {count(left)})
        </Button>
      )}
    </section>
  )
}

function CategoryPage({ group, machine, category, moves, colours }:
  { group: MachineTypeGroup; machine: MachineInfo; category: MachineCategory; moves: boolean; colours: Colours }) {
  const colour = categoryColour(category, colours)
  const machineTo = maintenancePath({ machine: machine.machine_id })
  return (
    <>
      <StepBar parent={machineTo} crumbs={[
        { label: 'Machines', to: maintenancePath() }, { label: group.name, to: maintenancePath({ type: group.key }) },
        { label: machineShortName(machine, group.name), to: machineTo }, { label: category.name }]} />
      <PageTitle icon={CATEGORY_ICON[category.key]} colour={colour} title={category.name}>
        <span className="rounded-full bg-muted px-2.5 py-0.5 text-[12px] font-semibold text-heading tabular-nums">
          {count(category.runs)} run{category.runs === 1 ? '' : 's'}
        </span>
        <span className="text-[12.5px] text-muted-foreground">{category.key === 'normal' ? 'Most recent first' : 'Most flagged first'}</span>
      </PageTitle>
      <CategoryRuns machine={machine} category={category} colour={colour} moves={moves} />
    </>
  )
}

// ------------------------------------------------------------------------------------------------ the flow

/** Which way the pages slide: forward (a deeper step) or back; kept per page so a re-render does not flip it. */
function useDirection(key: string, depth: number): 1 | -1 {
  const [seen, setSeen] = useState<{ key: string; depth: number; dir: 1 | -1 }>({ key, depth, dir: 1 })
  if (seen.key !== key) {
    const next = { key, depth, dir: (depth >= seen.depth ? 1 : -1) as 1 | -1 }
    setSeen(next)
    return next.dir
  }
  return seen.dir
}

const SLIDE = {
  enter: (dir: number) => ({ x: dir > 0 ? '100%' : '-100%', opacity: 0 }),
  center: { x: 0, opacity: 1 },
  exit: (dir: number) => ({ x: dir > 0 ? '-100%' : '100%', opacity: 0 }),
}

/** The Machines flow (see the file text): `type`, `machine` and `category` come from the address; `details` is the
 *  page's "Show details" toggle (on the type page, next to its forecast chart); `onReply` gets the machines reply
 *  (the page assistant is told the forecast). */
export function MachinesFlow({ type, machine, category, details, onReply }:
  { type: string; machine: string; category: string; details?: ReactNode; onReply?: (reply: MachinesReply) => void }) {
  const { reply, error, retry } = useMachines()
  useEffect(() => { if (reply) onReply?.(reply) }, [reply, onReply])
  const { navigate } = useRouter()
  const [moves] = useState(wantsMotion)
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const go = useCallback((path: string) => navigate(path, { state: cameFrom() }), [navigate])

  const ready = reply && !reply.error && reply.ready ? reply : null
  const wanted = machine.toUpperCase()
  const picked = ready?.types.flatMap((g) => g.machines).find((m) => m.machine_id === wanted) ?? null
  const group = ready?.types.find((g) => (picked ? g.key === picked.type_key : g.key === type)) ?? null
  const pickedCategory = (picked && picked.categories?.find((c) => c.key === category)) ?? null
  const step: Step = wanted ? (pickedCategory ? 'category' : 'machine') : group ? 'type' : 'types'
  const pageKey = `${step}|${group?.key ?? ''}|${wanted}|${pickedCategory?.key ?? ''}`
  const dir = useDirection(pageKey, DEPTH[step])

  // a new page starts at its top (also after the browser's Back / Forward)
  const firstPage = useRef(true)
  useEffect(() => {
    if (firstPage.current) { firstPage.current = false; return }
    window.scrollTo?.(0, 0)
  }, [pageKey])

  if (error) return <ErrorBox onRetry={retry}>{error}</ErrorBox>
  if (!reply) return <Skeleton className="h-56 w-full rounded-xl" aria-hidden="true" />
  if (!ready) {
    return <Panel title="Machines"><Empty>Data unavailable: {reply.error || 'no machine results yet.'}</Empty></Panel>
  }

  let page: ReactNode
  if (step === 'types') page = <TypesPage reply={ready} moves={moves} go={go} />
  else if (step === 'type' && group) page = <TypePage group={group} moves={moves} go={go} details={details} />
  else if (picked && group && pickedCategory) {
    page = <CategoryPage group={group} machine={picked} category={pickedCategory} moves={moves} colours={colours} />
  } else if (picked && group) page = <MachinePage group={group} machine={picked} moves={moves} colours={colours} go={go} />
  else {
    page = (
      <>
        <StepBar crumbs={[{ label: 'Machines', to: maintenancePath() }, { label: wanted }]} parent={maintenancePath()} />
        <Empty>Data unavailable: there is no machine {wanted}.</Empty>
      </>
    )
  }

  const body = 'flex min-w-0 flex-col gap-4'
  const about = picked?.machine_name ?? group?.name ?? '' // 24-Dec: what the page's numbers belong to (pageHelpClick.tsx)
  return (
    <div className={cn('relative -mx-1 min-w-0 overflow-x-clip px-1 pb-1', moves && 'mm-moves')} data-machines-flow=""
      data-dir={dir > 0 ? 'forward' : 'back'}>
      {moves ? (
        <AnimatePresence mode="popLayout" initial={false} custom={dir}>
          <motion.div key={pageKey} custom={dir} variants={SLIDE} initial="enter" animate="center" exit="exit"
            transition={{ duration: SLIDE_SECONDS, ease: EASE }} className={body} data-mh-page={step} data-ask-item={about}>
            {page}
          </motion.div>
        </AnimatePresence>
      ) : (
        <div key={pageKey} className={body} data-mh-page={step} data-ask-item={about}>{page}</div>
      )}
    </div>
  )
}

/** The page assistant's lines about the failure forecast of the Machines flow (MaintenancePage's help context). */
export function machinesSummary(reply: MachinesReply | null): string[] {
  if (!reply?.ready) return []
  return reply.types.flatMap((g) => (g.forecast?.series ?? []).map((s) => {
    const last = [...s.history].reverse().find((h) => h.rate_pct !== null)
    const next = s.forecast[0]
    return `${g.name} ${s.label}, share of runs flagged per 14 days: ${last ? `${pct(last.rate_pct)} (${last.flagged_runs} of ${last.runs} runs) in ${blockText(last)}, ` : ''}`
      + `usual level next 14 days${next ? ` (${blockText(next)})` : ''} ${pct(next?.rate_pct)} (average of the last year, not the day of a fault)`
  }))
}
