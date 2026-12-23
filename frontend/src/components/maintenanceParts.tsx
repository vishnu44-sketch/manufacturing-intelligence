// 15-Dec: the small parts the Machine Maintenance page shares (MaintenancePage.tsx, MaintenanceMachines.tsx; the Data
// Catalog reuses a few): the type styles, the numbers as the page writes them, the titled card, the red box and the
// empty note. 22-Dec: the "> Details" links are gone - one "Show details" toggle at the top of the page shows a short
// description box next to every chart (DetailsToggle, ChartWithNote).
import { ArrowDown, ArrowRight, CircleAlert, Eye, EyeOff } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { createContext, useContext, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { wantsMotion } from '@/charts/chartOption'
import { cn } from '@/lib/utils'

// the small type styles the page repeats
export const CAPTION = 'text-[11px] font-semibold tracking-[.06em] uppercase text-muted-foreground'
export const NOTE = 'text-[13px] leading-relaxed text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
export const GRID = 'm-0 grid list-none grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3 p-0 max-[520px]:grid-cols-1'
// a quiet tile with a caption, a big number and a line under it
export const TILE = 'flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3.5 py-3'
export const PATH_LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'

export const count = (n: number | null | undefined) => (Number.isFinite(n) ? (n as number).toLocaleString('en-IN') : '-')
export const pct = (n: number | null | undefined) =>
  (Number.isFinite(n) ? `${(n as number).toLocaleString('en-IN', { maximumFractionDigits: 1 })}%` : '-')

export function ErrorBox({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  return (
    <div className={ERROR_BOX} role="alert">
      <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
      <span className="flex-1">{children}</span>
      {onRetry && <Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">{children}</div>
}

const NOTE_BOX = 'flex min-w-0 flex-col gap-1 rounded-lg border border-primary/25 bg-primary-soft px-3 py-2.5 text-[12.5px] leading-snug text-foreground'

/** 22-Dec: whether the page shows the description box next to every chart (one toggle at the top of the page). */
const DetailsShown = createContext(false)
export const DetailsShownProvider = DetailsShown.Provider
export const useDetailsShown = () => useContext(DetailsShown)

/** 22-Dec: the one "Show details" / "Hide details" button at the top of the page (hidden by default). */
export function DetailsToggle({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  return (
    <Button type="button" variant="outline" size="sm" aria-pressed={shown} onClick={onToggle} data-details-toggle="">
      {shown ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
      {shown ? 'Hide details' : 'Show details'}
    </Button>
  )
}

/**
 * 22-Dec (owner): a chart on the left and, when the page's details are shown, a short description box on its right
 * (2-3 short lines: what the chart means) with an arrow from the chart to the box; on a narrow page the box goes under
 * the chart (the arrow points down). Hidden: the chart takes the full width. `title` sits above the chart.
 */
export function ChartWithNote({ title, lines, name, children }:
  { title?: ReactNode; lines: string[]; name: string; children: ReactNode }) {
  const shown = useDetailsShown()
  const moves = wantsMotion()
  const box = (
    <div role="note" aria-label={typeof title === 'string' ? `About ${title}` : 'About this chart'} className={NOTE_BOX}>
      {lines.map((line) => <p key={line} className="m-0">{line}</p>)}
    </div>
  )
  return (
    <div data-chart-note={name} className={cn('grid min-w-0 items-center gap-x-2 gap-y-1.5',
      shown && 'grid-cols-1 @min-[720px]:grid-cols-[minmax(0,1fr)_28px_minmax(180px,250px)]')}>
      <div className="flex min-w-0 flex-col gap-1">
        {title && <h3 className="m-0 min-w-0 text-[13px] font-semibold text-heading">{title}</h3>}
        {children}
      </div>
      {moves ? (
        <AnimatePresence initial={false}>
          {shown && <motion.span key="arrow" aria-hidden="true" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0 }} transition={{ duration: 0.2 }} className="flex justify-center text-primary">
            <ArrowRight className="hidden size-5 @min-[720px]:block" /><ArrowDown className="size-5 @min-[720px]:hidden" />
          </motion.span>}
          {shown && <motion.div key="box" className="min-w-0" initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0 }} transition={{ duration: 0.22 }}>{box}</motion.div>}
        </AnimatePresence>
      ) : shown && (
        <>
          <span aria-hidden="true" className="flex justify-center text-primary">
            <ArrowRight className="hidden size-5 @min-[720px]:block" /><ArrowDown className="size-5 @min-[720px]:hidden" />
          </span>
          <div className="min-w-0">{box}</div>
        </>
      )}
    </div>
  )
}

/** A titled card of the page. */
export function Panel({ title, note, label, action, children, className }:
  { title: string; note?: ReactNode; label?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Card className={cn('flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5', className)}>
      <section aria-label={label ?? title} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-[15px] leading-snug font-semibold text-heading">{title}</h2>
            {note && <p className={cn(NOTE, 'm-0 mt-0.5')}>{note}</p>}
          </div>
          {action}
        </div>
        {children}
      </section>
    </Card>
  )
}

