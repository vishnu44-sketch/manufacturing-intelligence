// 16-Dec: the pieces the Order to sale tabs share: the real-vs-simulated banner, the gate badge, the REAL /
// SIMULATED / CALIBRATED marks, the "not generated yet" card and the states of a reply (loading, failed, not ready).
// Theme colour names only (light + dark).
import { CircleCheck, CircleDashed, CircleX, Database, FlaskConical, Scale, SquareTerminal } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { OtsBase, OtsNotReady } from '../orderToSaleTypes'
import { ErrorBox, NOTE } from './costShared'
import { GATE_TEXT, gateState } from './orderToSaleData'
import { RealMark, SimulatedMark } from './productionParts'

const SIMULATED_TEXT = 'Configurations, capacity plan, allocations, packing, shipments, deliveries, returns handling, '
  + 'maintenance work orders and costs are generated demo records - not real records of any company.'
const REAL_TEXT = 'The sales order lines, invoice lines, credit notes and customers are real data, read and never changed.'

/** The banner on every tab: what is real and what is simulated, in the server's words when it sent them. */
export function RealSimulatedBanner({ reply }: { reply?: OtsBase | null }) {
  return (
    <div role="note" aria-label="Real and simulated data" data-ots-banner=""
      className="flex flex-col gap-2 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 text-[13px] leading-relaxed text-foreground max-[760px]:px-3.5">
      <div className="flex items-start gap-3">
        <FlaskConical aria-hidden="true" className="mt-0.5 size-5 flex-none text-warning" />
        <div className="flex min-w-0 flex-col gap-1">
          <span className="text-[15px] font-semibold text-heading">Real orders, simulated handoffs (demo)</span>
          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1" data-ots-note="real">
            <RealMark /><span className="min-w-0 flex-1">{reply?.real_note || REAL_TEXT}</span>
          </span>
          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1" data-ots-note="simulated">
            <SimulatedMark /><span className="min-w-0 flex-1">{reply?.simulated_note || SIMULATED_TEXT}</span>
          </span>
          {reply?.stock_date && <span className={NOTE}>Real data up to {reply.stock_date}.</span>}
        </div>
      </div>
    </div>
  )
}

/** The mark of a calibrated figure: a project assumption, not a business number. */
export function CalibratedMark() {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-info/50 bg-info-soft px-1.5 py-px text-[11px] font-bold tracking-[.08em] text-info"
      data-calibrated-mark="">
      <Scale aria-hidden="true" className="size-3" />CALIBRATED - ASSUMPTION
    </span>
  )
}

/** REAL or SIMULATED by a step's data basis ('Real', 'Simulated', 'Real + simulated'). */
export function BasisMark({ basis }: { basis: string }) {
  const text = basis.toLowerCase()
  if (text === 'real') return <RealMark />
  if (text === 'simulated') return <SimulatedMark />
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-basis-mark="mixed" title={basis}>
      <RealMark /><SimulatedMark />
    </span>
  )
}

/** The state of a gate: ok (green), failed (red), not checked (grey) - the word says it too, not only the colour. */
export function GateBadge({ ok, okText, failedText, noneText }:
  { ok: boolean | null | undefined; okText?: string; failedText?: string; noneText?: string }) {
  const state = gateState(ok)
  if (state === 'ok') {
    return <Badge variant="success" data-gate="ok"><CircleCheck aria-hidden="true" />{okText ?? GATE_TEXT.ok}</Badge>
  }
  if (state === 'failed') {
    return <Badge variant="destructive" data-gate="failed"><CircleX aria-hidden="true" />{failedText ?? GATE_TEXT.failed}</Badge>
  }
  return <Badge variant="outline" data-gate="not_checked"><CircleDashed aria-hidden="true" />{noneText ?? GATE_TEXT.not_checked}</Badge>
}

/** ready false: the records are not generated yet - what is missing and the command that makes them. */
export function OtsNotReadyCard({ notReady }: { notReady: OtsNotReady | null }) {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-ots-not-ready="">
      <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
        <SquareTerminal className="size-5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <h2 className="m-0 text-[15px] font-semibold text-heading">The order-to-sale records are not generated yet</h2>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
          {notReady?.text || 'The simulated order-to-sale tables are not in the database yet, so there is nothing to show.'}
        </p>
        {notReady?.command && (
          <p className="m-0 text-[13px] text-foreground">
            An admin makes them with <code className="rounded bg-muted px-1.5 py-0.5 text-[12.5px]" data-command="">{notReady.command}</code>.
          </p>
        )}
        {!!notReady?.missing_tables?.length && <p className={NOTE}>Missing tables: {notReady.missing_tables.join(', ')}</p>}
      </div>
    </Card>
  )
}

/** The states every tab goes through before its numbers: loading, a failure (with Try again), not generated yet, the
 *  server's own error. The real-vs-simulated banner, then children, for a ready reply. */
export function OtsState<T extends OtsBase>({ state, label, children }:
  { state: { value: T | null; last: T | null; busy: boolean; error: string; retry: () => void }; label: string; children: (reply: T) => ReactNode }) {
  if (state.error) {
    return (
      <>
        <RealSimulatedBanner />
        <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={state.retry}>Try again</Button>}>{state.error}</ErrorBox>
      </>
    )
  }
  const reply = state.value ?? state.last
  if (!reply) {
    return (
      <>
        <span className="sr-only" role="status">Loading {label}…</span>
        <div className="flex flex-col gap-4" aria-hidden="true">
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-64 w-full rounded-xl" />
        </div>
      </>
    )
  }
  if (!reply.ready) {
    return (
      <>
        <RealSimulatedBanner reply={reply} />
        {reply.error ? <ErrorBox>{reply.error}</ErrorBox> : <OtsNotReadyCard notReady={reply.not_ready} />}
      </>
    )
  }
  return (
    <div className={cn('flex min-w-0 flex-col gap-4 transition-opacity', state.busy && 'opacity-60')} aria-busy={state.busy || undefined}>
      <RealSimulatedBanner reply={reply} />
      {reply.error && <ErrorBox>{reply.error}</ErrorBox>}
      {children(reply)}
    </div>
  )
}

/** Record ids as small chips (the records a step made or used). */
export function Chips({ items, label }: { items: string[]; label?: string }) {
  if (!items.length) return <span className="text-muted-foreground">-</span>
  return (
    <ul className="m-0 flex list-none flex-wrap gap-1 p-0" aria-label={label}>
      {items.map((id) => (
        <li key={id}><code className="rounded bg-muted px-1.5 py-0.5 text-[11.5px] text-foreground">{id}</code></li>
      ))}
    </ul>
  )
}

/** A small "the real data is" line with its mark. */
export function RealLine({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 flex flex-wrap items-baseline gap-2 text-[12.5px] leading-relaxed text-foreground">
      <Database aria-hidden="true" className="size-3.5 flex-none self-center text-success" />{children}
    </p>
  )
}
