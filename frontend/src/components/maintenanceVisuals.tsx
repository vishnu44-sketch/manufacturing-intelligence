// 22-Dec (owner: "impress a manager") - the small drawn parts of the Machines flow of Machine Maintenance
// (MaintenanceMachines.tsx): the health ring, the status dot, the sparkline of flagged runs and the category icons.
// SVG + CSS only (maintenanceMachines.css): the ring fills, the sparkline draws itself (23-Dec: the dot is still) - each
// only inside a `.mm-moves` box (set when wantsMotion(), so nothing moves for people who asked for less motion).
import { CircleCheck, Dumbbell, Thermometer, Wrench, Zap, type LucideIcon } from 'lucide-react'
import type { CSSProperties } from 'react'
import { cn } from '@/lib/utils'
import type { CategoryKey } from '../maintenanceTypes'
import { CountText } from './MotionCard'
import './maintenanceMachines.css'

export type HealthLevel = 'good' | 'watch' | 'act'

/** The share of healthy runs (runs with nothing flagged) as a whole percent; no runs: null. */
export function healthyShare(runs: number, flagged: number): number | null {
  if (!Number.isFinite(runs) || runs <= 0) return null
  const healthy = Math.max(0, Math.min(runs, runs - (Number.isFinite(flagged) ? flagged : 0)))
  return Math.round((100 * healthy) / runs)
}

/** The level of a healthy share - the thresholds the ring colour and the status dot use:
 *  75 % or more healthy runs (at most a quarter flagged) = good (green); 50 - 74 % = watch (amber);
 *  under 50 % (more than half the runs flagged) = act (red). No runs: watch. */
export function healthLevel(share: number | null): HealthLevel {
  if (share === null) return 'watch'
  if (share >= 75) return 'good'
  if (share >= 50) return 'watch'
  return 'act'
}

export const HEALTH_COLOUR: Record<HealthLevel, string> = {
  good: 'var(--color-success)', watch: 'var(--color-warning)', act: 'var(--color-destructive)',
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

/** A small line of a machine's flagged runs per quarter that draws itself in; under 2 quarters: nothing. */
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
  const label = `Flagged runs per quarter, ${periods[0]} to ${periods[periods.length - 1]}: ${values.join(', ')}`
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
