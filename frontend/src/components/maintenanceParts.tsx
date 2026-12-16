// 15-Dec: the small parts the Machine Health page and its new sections share (MaintenancePage.tsx,
// MaintenanceAnomaly.tsx, MaintenanceLimits.tsx, MaintenanceAlarms.tsx, MaintenanceRealData.tsx): the type styles, the
// numbers as the page writes them, the titled card, the red box and the empty note. Moved out of MaintenancePage.tsx
// unchanged.
import { CircleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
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

/** A small 'Simulated' mark for a section's title row. */
export function SimulatedTag() {
  return <span className="inline-flex rounded-md border border-warning/60 bg-card px-1.5 py-px text-[10.5px] font-bold tracking-[.08em] text-warning" data-simulated-tag="">SIMULATED</span>
}
