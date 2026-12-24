// 22-Dec (owner: "impress a manager") - the small drawn parts of the Machines flow of Machine Maintenance
// (MaintenanceMachines.tsx): the health ring, the status dot, the sparkline of flagged runs and the category icons.
// SVG + CSS only (maintenanceMachines.css): the ring fills, the sparkline draws itself (23-Dec: the dot is still) - each
// only inside a `.mm-moves` box (set when wantsMotion(), so nothing moves for people who asked for less motion).
// 23-Dec (owner: what does 48 % mean?): HealthTip, the small explanation of a health percentage with its own numbers
// (mouse over, keyboard focus, tap; Escape closes it), and HealthCallout, the arrow and short line next to a big ring.
import { CircleCheck, Dumbbell, Thermometer, Wrench, Zap, type LucideIcon } from 'lucide-react'
import {
  type CSSProperties, type MouseEvent, type PointerEvent, type ReactElement, useEffect, useId, useRef, useState,
} from 'react'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { cn } from '@/lib/utils'
import type { CategoryKey } from '../maintenanceTypes'
import { askAbout } from '../pageHelpClick'
import { CountText } from './MotionCard'
import './maintenanceMachines.css'

export type HealthLevel = 'good' | 'watch' | 'act'

/** The runs behind a health percentage: normal = runs with nothing flagged, share = normal ÷ runs as a whole percent
 *  (no runs: null). */
export function healthParts(runs: number, flagged: number): { runs: number; flagged: number; normal: number; share: number | null } {
  if (!Number.isFinite(runs) || runs <= 0) return { runs: 0, flagged: 0, normal: 0, share: null }
  const normal = Math.max(0, Math.min(runs, runs - (Number.isFinite(flagged) ? flagged : 0)))
  return { runs, flagged: runs - normal, normal, share: Math.round((100 * normal) / runs) }
}

/** The share of healthy runs (runs with nothing flagged) as a whole percent; no runs: null. */
export const healthyShare = (runs: number, flagged: number): number | null => healthParts(runs, flagged).share

/** From this share of healthy runs a card is good (green) / watch (amber); below: act (orange). */
export const GOOD_FROM = 75
export const WATCH_FROM = 50

/** The level of a healthy share - the thresholds the ring colour and the status dot use:
 *  75 % or more healthy runs (at most a quarter flagged) = good (green); 50 - 74 % = watch (amber);
 *  under 50 % (more than half the runs flagged) = act (orange: 24-Dec owner - no alarm red here). No runs: watch. */
export function healthLevel(share: number | null): HealthLevel {
  if (share === null) return 'watch'
  if (share >= GOOD_FROM) return 'good'
  if (share >= WATCH_FROM) return 'watch'
  return 'act'
}

export const HEALTH_COLOUR: Record<HealthLevel, string> = {
  good: 'var(--color-success)', watch: 'var(--color-warning)', act: 'var(--mm-act)',
}
export const HEALTH_TEXT: Record<HealthLevel, string> = { good: 'Healthy', watch: 'Watch', act: 'Needs care' }

/** A ring that fills to the share of healthy runs, the percent in its middle (counts up with the fill). */
export function HealthRing({ share, size = 64, stroke = 6, moves, delay = 0 }:
  { share: number | null; size?: number; stroke?: number; moves: boolean; delay?: number }) {
  const r = (size - stroke) / 2
  const full = 2 * Math.PI * r
  const value = share ?? 0
  const colour = share === null ? 'var(--color-border)' : HEALTH_COLOUR[healthLevel(share)]
  const text = share === null ? '-' : `${share}%`
  const style = { '--mm-full': `${full}`, animationDelay: `${delay}s` } as CSSProperties
  return (
    <span role="img" aria-label={share === null ? 'Healthy runs: data unavailable' : `Healthy runs ${share}%`}
      data-health-ring={share ?? ''} className="relative inline-flex flex-none items-center justify-center"
      style={{ width: size, height: size }}>
      <svg aria-hidden="true" width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--color-muted)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={colour} strokeWidth={stroke}
          strokeLinecap={value > 0 ? 'round' : 'butt'} strokeDasharray={full} strokeDashoffset={full * (1 - value / 100)}
          className={cn(moves && 'mm-ring-fill')} style={style} data-ring-fill="" />
      </svg>
      <span aria-hidden="true" className={cn('absolute font-semibold text-heading tabular-nums',
        size >= 140 ? 'text-[38px] tracking-tight' : size >= 64 ? 'text-[15px]' : 'text-[11.5px]')}>
        {share === null ? text : <CountText text={text} />}
      </span>
    </span>
  )
}

const LEVELS: { level: HealthLevel; range: string; colour: string }[] = [
  { level: 'good', range: `${GOOD_FROM}% and above`, colour: 'green' },
  { level: 'watch', range: `${WATCH_FROM}-${GOOD_FROM - 1}%`, colour: 'amber' },
  { level: 'act', range: `Below ${WATCH_FROM}%`, colour: 'orange' },
]
const NO_RUNS = 'No runs yet, so there is no percentage.'
const whole = (n: number) => n.toLocaleString('en-IN')

/** How a health percentage is worked out: the rule, then the card's own numbers (no runs: that alone). */
export function healthSteps(runs: number, flagged: number): string[] {
  const p = healthParts(runs, flagged)
  if (p.share === null) return [NO_RUNS]
  return [
    'Normal runs ÷ all runs',
    `${whole(p.runs)} run${p.runs === 1 ? '' : 's'} − ${whole(p.flagged)} flagged = ${whole(p.normal)} normal`,
    `${whole(p.normal)} ÷ ${whole(p.runs)} = ${p.share}%`,
  ]
}

const OPEN_MS = 120 // the mouse rests this long before the explanation opens
const CLOSE_MS = 120 // time to move from the number onto the explanation

/** The explanation of a health percentage around its trigger, one button (`children`): it opens on mouse over and on
 *  keyboard focus, and closes on leaving or Escape. `onMouseClick` (a ring inside a clickable card): a tap or Enter
 *  opens / closes it and a mouse click does what the card does; without it the button keeps its own click (a chip).
 *  Screen readers get the same words as the button's description. */
export function HealthTip({ runs, flagged, name, onMouseClick, children }:
  { runs: number; flagged: number; name: string; onMouseClick?: () => void; children: ReactElement }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const timer = useRef<number | undefined>(undefined)
  const pressed = useRef('') // the pointer that pressed the button ('' = the keyboard)
  const later = (value: boolean, ms: number) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setOpen(value), ms)
  }
  const now = (value: boolean) => { window.clearTimeout(timer.current); setOpen(value) }
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const steps = healthSteps(runs, flagged)
  const share = healthyShare(runs, flagged)
  const level = healthLevel(share)
  const spoken = [...steps, ...(share === null ? [] : LEVELS.map((l) => `${l.range}: ${l.colour}, ${HEALTH_TEXT[l.level]}`))]
  return (
    <Popover open={open} onOpenChange={now}>
      <PopoverAnchor asChild ref={trigger as never} aria-describedby={id}
        onPointerEnter={(e: PointerEvent) => { if (e.pointerType !== 'touch') later(true, OPEN_MS) }}
        onPointerLeave={(e: PointerEvent) => { if (e.pointerType !== 'touch') later(false, CLOSE_MS) }}
        onPointerDown={(e: PointerEvent) => { pressed.current = e.pointerType || 'mouse' }}
        onFocus={() => { if (!pressed.current) now(true) }}
        onBlur={() => { pressed.current = ''; now(false) }}
        onClick={onMouseClick && ((e: MouseEvent) => {
          const by = e.detail === 0 ? '' : pressed.current
          pressed.current = ''
          if (by === 'mouse') onMouseClick()
          else now(!open)
        })}>
        {children}
      </PopoverAnchor>
      <span id={id} hidden>{`${spoken.join('. ')}.`.replace('..', '.')}</span>
      <PopoverContent role="tooltip" id={`${id}-tip`} side="top" sideOffset={8} collisionPadding={12} data-health-tip=""
        className="ui-scope w-auto max-w-[min(17rem,calc(100vw-1.5rem))] px-3.5 py-3 text-left motion-reduce:animate-none"
        onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={(e) => e.preventDefault()}
        onInteractOutside={(e) => { if (trigger.current?.contains(e.target as Node)) e.preventDefault() }}
        onPointerEnter={() => window.clearTimeout(timer.current)} onPointerLeave={() => later(false, CLOSE_MS)}>
        <span className="block text-[11.5px] text-muted-foreground">{name}</span>
        {steps.map((line, i) => (
          <span key={line} className={cn('block text-[13px] leading-relaxed tabular-nums',
            i === 0 || i === steps.length - 1 ? 'font-semibold text-heading' : 'text-foreground')}>{line}</span>
        ))}
        {share !== null && (
          <span className="mt-2 flex flex-col gap-1 border-t border-border pt-2 text-[12px]">
            {LEVELS.map((l) => (
              <span key={l.level} data-rule={l.level} data-now={l.level === level ? '' : undefined}
                className={cn('flex items-center gap-2', l.level === level ? 'font-semibold text-heading' : 'text-muted-foreground')}>
                <span aria-hidden="true" className="size-2 flex-none rounded-full" style={{ background: HEALTH_COLOUR[l.level] }} />
                <span className="flex-1 tabular-nums">{l.range}</span>
                <span>{HEALTH_TEXT[l.level]}</span>
              </span>
            ))}
          </span>
        )}
      </PopoverContent>
    </Popover>
  )
}

/** What a percentage means, in one short line. */
export const shareLine = (share: number | null) => (share === null ? 'No runs yet' : `${share}% of runs were normal`)

/** A health ring that explains itself (HealthTip); it sits above its card's own button, so a mouse click on it opens
 *  the card's page (`onOpen`) like the rest of the card. */
export function RingTip({ runs, flagged, name, onOpen, size, stroke, moves, delay }:
  { runs: number; flagged: number; name: string; onOpen: () => void; size: number; stroke: number; moves: boolean; delay: number }) {
  const share = healthyShare(runs, flagged)
  return (
    <HealthTip runs={runs} flagged={flagged} name={name} onMouseClick={onOpen}>
      <button type="button" aria-label={`${name}: ${shareLine(share)}`} data-health-explain=""
        {...askAbout({ item: name, name: 'Share of normal runs', value: share === null ? '' : `${share}%`, missing: share === null })}
        className="pointer-events-auto relative inline-flex flex-none rounded-full outline-none focus-visible:ring-3 focus-visible:ring-ring/40">
        <HealthRing share={share} size={size} stroke={stroke} moves={moves} delay={delay} />
      </button>
    </HealthTip>
  )
}

/** The thin arrow from a big ring to one short line that says what its number means: at the ring's right, on a narrow
 *  card under the ring (maintenanceMachines.css). */
export function HealthCallout({ share, moves, delay = 0 }: { share: number | null; moves: boolean; delay?: number }) {
  return (
    <span className={cn('mm-callout text-muted-foreground', moves && 'mm-fade')} style={{ animationDelay: `${delay}s` }} data-health-callout="">
      <svg aria-hidden="true" width="40" height="12" viewBox="0 0 40 12" fill="none" stroke="currentColor" strokeWidth={1.25}
        strokeLinecap="round" strokeLinejoin="round" className="flex-none" data-callout-arrow="">
        <path d="M1 6H38M33 1.5L38 6L33 10.5" />
      </svg>
      <span className="text-[13px] leading-snug font-medium text-heading">{shareLine(share)}</span>
    </span>
  )
}

/** The status of a card in words with a small dot in its colour (23-Dec, owner: it never blinks). */
export function StatusDot({ level }: { level: HealthLevel }) {
  const colour = HEALTH_COLOUR[level]
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2 py-0.5 text-[11.5px] font-semibold text-heading"
      data-status={level}>
      <span aria-hidden="true" className="inline-block size-2 flex-none rounded-full" style={{ background: colour }} />
      {HEALTH_TEXT[level]}
    </span>
  )
}

const SPARK_W = 132
const SPARK_H = 34
const PAD = 3

/** A small line of a machine's flagged runs per 14 days that draws itself in; under 2 blocks: nothing. */
export function Sparkline({ periods, values, max, colour, moves, delay = 0, width = SPARK_W }:
  { periods: string[]; values: number[]; max: number; colour: string; moves: boolean; delay?: number; width?: number }) {
  if (values.length < 2) return null
  const top = Math.max(1, max)
  const pts = values.map((v, i) => [
    (i / (values.length - 1)) * (width - 2 * PAD) + PAD,
    SPARK_H - PAD - (Math.max(0, v) / top) * (SPARK_H - 2 * PAD),
  ])
  const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${line} L${pts[pts.length - 1][0].toFixed(1)},${SPARK_H - PAD} L${pts[0][0].toFixed(1)},${SPARK_H - PAD} Z`
  const [lastX, lastY] = pts[pts.length - 1]
  const label = `Flagged runs per 14 days, ${periods[0]} to ${periods[periods.length - 1]}: ${values.join(', ')}`
  const timing = { animationDelay: `${delay}s` }
  return (
    <svg role="img" aria-label={label} width={width} height={SPARK_H} viewBox={`0 0 ${width} ${SPARK_H}`}
      className="block max-w-full flex-none" data-sparkline="">
      <path d={area} fill={colour} opacity={0.12} className={cn(moves && 'mm-fade')} style={timing} />
      <path d={line} fill="none" stroke={colour} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round"
        pathLength={1} className={cn(moves && 'mm-draw')} style={timing} data-spark-line="" />
      <circle cx={lastX} cy={lastY} r={2.6} fill={colour} className={cn(moves && 'mm-fade')}
        style={{ animationDelay: `${delay + 0.8}s` }} />
    </svg>
  )
}

/** The icon of a category: thermometer heat dissipation, lightning power, wrench tool wear, dumbbell overstrain,
 *  check Normal. */
export const CATEGORY_ICON: Record<CategoryKey, LucideIcon> = {
  normal: CircleCheck, heat_dissipation: Thermometer, power: Zap, tool_wear: Wrench, overstrain: Dumbbell,
}
